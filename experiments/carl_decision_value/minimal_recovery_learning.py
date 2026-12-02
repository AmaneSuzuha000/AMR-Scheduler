"""Task 3: Minimal Recovery Learning (`F2W` + `Progress_Aware_KEEP_Bound` + `ActionWindow_DFL` + `Gate Explore` Pilot A).

Compares strictly within identical legal recovery candidates & hard safety locks (`BrakingInvariantShield`):
  - `P3_1_Default`, `Causal_Proactive_P31_Det`, `Progress_Aware_KEEP_Bound` (general physical progress/window rule; NO scenario threshold hacks)
  - `L4_DFL_Policy`, `CARL_Proactive_L3_Ranker` (Round 2 baselines)
  - `ActionWindow_DFL_Policy` & `ActionWindow_DFL_ConfFallback` (`F2W` DFL + margin fallback)
  - `SMDP_DQN_Recovery` (`Gate Explore` Pilot A: multi-step Fitted-Q SMDP RL optimizing long-horizon KEEP opportunity cost & sequence continuity)

Evaluates separately across:
  1) Genuinely unseen pre-blind topologies (`Unseen_CrossDock_28x28`, `Unseen_MergeLoop_24x24`, `Unseen_Chicane_18x18`, seeds `[6301, 6302]`),
  2) Seen-Dev diagnostic suite (`Occluded_Jct_PertIntr`, `Map_A_HeavyPert`, `MovingAI_Room_24x24`, seeds `[6005-6007]`).
Blind holdout seeds `8001-8010` remain 100% untouched.
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import math
import pathlib
import pickle
import sys
import time
from typing import Any

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.carl_decision_value import CARL_OUT_DIR, assert_carl_non_blind
from experiments.carl_decision_value.action_recovery_window import (
    KeepProgressTracker,
    compute_action_recovery_windows,
)
from experiments.carl_decision_value.causal_features import FEATURE_GROUPS, extract_causal_feature_dict, vectorize_features
from experiments.carl_decision_value.causal_integrity import _pct, _paired_stats, detect_causal_blocked_targets
from experiments.carl_decision_value.closed_loop_confirmation import LearnedClosedLoopSim
from experiments.carl_decision_value.strong_recovery_baselines import choose_deterministic_action
from experiments.carl_decision_value.unseen_topologies import build_unseen_carl_scenario
from experiments.cpsa_scientific_attribution.recovery_headroom_audit import ACTIONS, apply_legal_recovery_action
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO, MAX_V_MPS


def _augment_event_f2w(ev: dict[str, Any], consec_keep_no_prog: int, prev_rem: float | None) -> dict[str, float]:
    """Derive deterministic capability-normalized & window features cleanly for offline dataset events."""
    ft = dict(ev["features"])
    if "braking_headway_s" in ft and "w_k_reroute_s" in ft:
        return ft
    v_cap = MAX_V_MPS
    v = float(ft.get("ego_v", 0.0))
    d_brake = (v * v) / (2.0 * 1.60)
    d_blk = float(ft.get("d_blk_m", 2.0))
    d_intr = float(ft.get("vis_intr_min_dist", 10.0))
    d_peer = float(ft.get("min_vis_peer_dist", 10.0))
    min_d = min(d_blk, d_intr, d_peer)
    in_bay = float(ft.get("ego_in_bay_spur", 0.0)) >= 0.5
    det_alt = float(ft.get("detour_alt_deg", 0.0))
    peers_cnt = float(ft.get("vis_stalled_peers", 0.0))
    ss_deg = float(ft.get("sidestep_free_deg", 0.0))
    rem_m = float(ft.get("rem_dist_m", 0.0))
    net_prog = 0.0 if prev_rem is None else float(prev_rem - rem_m)

    mask = ev["legal_mask"]
    n_legal_non_keep = float(sum(1 for a in ACTIONS if a != "KEEP" and mask.get(a, False)))
    l_act = d_brake / v_cap + 0.35
    brk_hw = round((min_d - d_brake - 0.35) / v_cap, 3)

    ft["braking_headway_s"] = brk_hw
    ft["cap_norm_slack"] = round(float(ft.get("ego_eta_slack_s", 0.0)) / max(0.5, rem_m / v_cap), 4)
    ft["w_k_reroute_s"] = round(max(0.0, (d_blk - d_brake - 0.5) / v_cap) * (1.0 + 0.25 * min(2.0, max(0.0, det_alt - 1.0))) - 0.02 - l_act, 3) if mask.get("REROUTE", False) else -5.0
    ft["w_k_shift_s"] = round(max(0.0, (min_d - d_brake - 0.35) / v_cap) + max(0.0, 2.0 - 0.35 * float(ft.get("cone_conflicts_15s", 0.0))) - 0.02 - 0.4 * l_act, 3) if mask.get("SHIFT", False) else -5.0
    ft["w_k_reorder_s"] = round(max(0.0, (d_peer - d_brake - 0.4) / v_cap) + (1.5 if not in_bay else 0.0) - 0.02 - (l_act + 0.25), 3) if mask.get("REORDER", False) else -5.0
    ft["w_k_cooperate_s"] = round(max(0.0, (d_blk - 0.45) / v_cap) + 1.5 * ss_deg - 0.02 - (l_act + 0.30), 3) if mask.get("COOPERATE", False) else -5.0
    ft["n_legal_non_keep"] = n_legal_non_keep
    ft["consec_keep_no_progress"] = float(consec_keep_no_prog)
    ft["net_progress_per_keep_m"] = round(net_prog, 3)
    in_cyc = 1.0 if (float(ft.get("block_chain_depth", 0.0)) >= 2.0 and peers_cnt >= 1.0) else 0.0
    ft["pdg_in_wait_cycle"] = in_cyc
    ft["pdg_cycle_exit_free_deg"] = float(det_alt)
    ft["w_k_keep_s"] = round(max(0.0, brk_hw) + 1.2 * n_legal_non_keep - float(consec_keep_no_prog) * 1.4 - 2.0 * in_cyc, 3)
    return ft


def _extract_smdp_transitions(events: list[dict[str, Any]]) -> tuple[list[dict[str, float]], np.ndarray, np.ndarray, np.ndarray, np.ndarray, list[dict[str, Any]]]:
    """Build per-event F2W dict PLUS sequential SMDP transitions `(s_t, a_t, step_cost, s_next, dt_s)` within episodes."""
    from experiments.carl_decision_value.feature_information_audit import event_cost_vector
    by_ep_rob: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for ev in events:
        key = (str(ev["episode_id"]), str(ev["rid"]))
        by_ep_rob.setdefault(key, []).append(ev)
    for lst in by_ep_rob.values():
        lst.sort(key=lambda e: float(e["t_s"]))

    enriched_feats: dict[int, dict[str, float]] = {}
    for key, seq in by_ep_rob.items():
        ck_np = 0
        prev_rem = None
        for idx, ev in enumerate(seq):
            ft = _augment_event_f2w(ev, ck_np, prev_rem)
            enriched_feats[id(ev)] = ft
            act_b = str(ev.get("behavior_chosen_action", "KEEP"))
            rem = float(ft.get("rem_dist_m", 0.0))
            if act_b == "KEEP":
                prog = 0.0 if prev_rem is None else (prev_rem - rem)
                ck_np = (ck_np + 1) if prog < 0.35 else 0
            else:
                ck_np = 0
            prev_rem = rem

    # Map successor pointer cleanly
    next_ptr: dict[int, dict[str, Any] | None] = {}
    for key, seq in by_ep_rob.items():
        for idx, ev in enumerate(seq):
            next_ptr[id(ev)] = seq[idx + 1] if idx + 1 < len(seq) else None

    feat_list = [enriched_feats[id(ev)] for ev in events]
    X = np.asarray([vectorize_features(enriched_feats[id(ev)], "F2W") for ev in events], dtype=float)
    pairs_40 = [event_cost_vector(ev, horizon_key="h40") for ev in events]
    pairs_20 = [event_cost_vector(ev, horizon_key="h20") for ev in events]
    C_40 = np.asarray([c for c, _m in pairs_40], dtype=float)
    M = np.asarray([m for _c, m in pairs_40], dtype=bool)
    C_20 = np.asarray([c for c, _m in pairs_20], dtype=float)
    meta = [{"split": e["split"], "next_ev": next_ptr[id(e)], "behavior_idx": ACTIONS.index(str(e["behavior_chosen_action"])) if e.get("behavior_chosen_action") in ACTIONS else 0} for e in events]
    return feat_list, X, C_40, C_20, M, meta


def train_task3_models() -> pathlib.Path:
    """Train `ActionWindow_DFL_Policy` & `Gate Explore` Pilot A `SMDP_DQN_Recovery` on Train/Val F2W."""
    import torch
    from experiments.carl_decision_value.cost_sensitive_pilots import _TorchScorer
    from experiments.carl_decision_value.feature_information_audit import event_cost_vector, load_recovery_dataset

    CARL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    events = load_recovery_dataset()
    _fl, X_all, C40, C20, M, meta = _extract_smdp_transitions(events)

    idx_tr = np.asarray([i for i, e in enumerate(events) if e["split"] == "train" and np.any(M[i])], dtype=int)
    idx_va = np.asarray([i for i, e in enumerate(events) if e["split"] == "val" and np.any(M[i])], dtype=int)
    mu = np.mean(X_all[idx_tr], axis=0)
    sd = np.where(np.std(X_all[idx_tr], axis=0) > 1e-6, np.std(X_all[idx_tr], axis=0), 1.0)
    Xn = (X_all - mu) / sd

    # Also keep Round 2 F2P bundle intact so L4_DFL_Policy & CARL_Proactive_L3_Ranker run in parallel cleanly
    r2_p = CARL_OUT_DIR / "models" / "carl_eval_numpy_bundle.pkl"
    with r2_p.open("rb") as f:
        eval_bundle = dict(pickle.load(f))

    # 1. ActionWindow_DFL_Policy (DFL over 31d F2W)
    torch.manual_seed(2026)
    dfl_net = _TorchScorer(len(FEATURE_GROUPS["F2W"]))
    x_tr_t = torch.tensor(Xn[idx_tr], dtype=torch.float32)
    c_tr_t = torch.tensor(C40[idx_tr], dtype=torch.float32)
    m_tr_t = torch.tensor(M[idx_tr], dtype=torch.bool)
    c_clip = torch.clamp(torch.where(m_tr_t, c_tr_t, torch.tensor(0.0)), min=-500.0, max=500.0)
    min_c = torch.where(m_tr_t, c_clip, torch.tensor(1e6)).min(dim=1, keepdim=True).values
    rel_c = torch.where(m_tr_t, c_clip - min_c, torch.tensor(0.0))

    opt = torch.optim.AdamW(dfl_net.parameters(), lr=3e-3, weight_decay=2e-3)
    for _ in range(350):
        opt.zero_grad()
        logits = dfl_net(x_tr_t).masked_fill(~m_tr_t, -1e9)
        probs = torch.softmax(logits, dim=1)
        loss = (probs * rel_c).sum(dim=1).mean() + 0.005 * (dfl_net(x_tr_t) ** 2).mean()
        loss.backward()
        opt.step()

    dfl_net.eval()
    sd_dfl = dfl_net.state_dict()
    np_dfl = [(sd_dfl[f"net.{j}.weight"].detach().cpu().numpy().astype(float), sd_dfl[f"net.{j}.bias"].detach().cpu().numpy().astype(float)) for j in (0, 2, 4)]

    # 2. Gate Explore Pilot A: SMDP Fitted-Q Recovery (`SMDP_DQN_Recovery`, multi-step Bellman Q-learning)
    # Combines short-term observed immediate reward (-0.01*C20) + discounted continuation max_a Q(s_next, a) for trajectory continuity,
    # anchored weakly to counterfactual costs so Bellman bootstrapping stays stable on 837 off-policy SMDP trajectories.
    id_to_idx = {id(ev): idx for idx, ev in enumerate(events)}
    smdp_q = _TorchScorer(len(FEATURE_GROUPS["F2W"]))
    smdp_tgt = _TorchScorer(len(FEATURE_GROUPS["F2W"]))
    smdp_tgt.load_state_dict(smdp_q.state_dict())

    gamma_per_sec = 0.96
    opt_q = torch.optim.AdamW(smdp_q.parameters(), lr=2.5e-3, weight_decay=2e-3)
    # Build vectorized training transitions
    nxt_idx = []
    dts = []
    has_nxt = []
    for i in idx_tr:
        nx = meta[i]["next_ev"]
        if nx is not None and id(nx) in id_to_idx and np.any(M[id_to_idx[id(nx)]]):
            j = id_to_idx[id(nx)]
            nxt_idx.append(j)
            dts.append(max(1.0, float(events[j]["t_s"] - events[i]["t_s"])))
            has_nxt.append(1.0)
        else:
            nxt_idx.append(int(i))
            dts.append(15.0)
            has_nxt.append(0.0)
    nxt_idx_t = torch.tensor(nxt_idx, dtype=torch.long)
    disc_t = torch.tensor([gamma_per_sec ** dt for dt in dts], dtype=torch.float32)
    cont_mask_t = torch.tensor(has_nxt, dtype=torch.float32)
    Xn_t = torch.tensor(Xn, dtype=torch.float32)
    M_all_t = torch.tensor(M, dtype=torch.bool)
    beh_act_t = torch.tensor([meta[i]["behavior_idx"] for i in idx_tr], dtype=torch.long)
    imm_val_tr = torch.tensor(-0.02 * np.clip(C20[idx_tr], -400.0, 400.0), dtype=torch.float32)
    term_val_tr = torch.tensor(-0.02 * np.clip(C40[idx_tr], -400.0, 400.0), dtype=torch.float32)

    for ep in range(420):
        with torch.no_grad():
            q_nx = smdp_tgt(Xn_t[nxt_idx_t]).masked_fill(~M_all_t[nxt_idx_t], -1e9).max(dim=1).values
            beh_v = imm_val_tr[torch.arange(len(idx_tr)), beh_act_t]
            # Multi-step SMDP Bellman return along observed transitions + counterfactual CQL anchoring across all legal actions
            bellman_beh = torch.where(cont_mask_t > 0.5, beh_v + disc_t * q_nx, term_val_tr[torch.arange(len(idx_tr)), beh_act_t])
        q_pred = smdp_q(x_tr_t)
        q_taken = q_pred[torch.arange(len(idx_tr)), beh_act_t]
        td_loss = ((q_taken - bellman_beh) ** 2).mean()
        # Counterfactual conservative regularization over legal actions (`-C40` baseline anchor + regret order)
        cf_loss = ((q_pred[m_tr_t] - term_val_tr[m_tr_t]) ** 2).mean()
        loss_q = td_loss + 0.35 * cf_loss
        opt_q.zero_grad()
        loss_q.backward()
        opt_q.step()
        if (ep + 1) % 35 == 0:
            smdp_tgt.load_state_dict(smdp_q.state_dict())

    smdp_q.eval()
    sd_q = smdp_q.state_dict()
    np_q = [(sd_q[f"net.{j}.weight"].detach().cpu().numpy().astype(float), sd_q[f"net.{j}.bias"].detach().cpu().numpy().astype(float)) for j in (0, 2, 4)]

    # Evaluate Val counterfactual regret of both new models cleanly
    with torch.no_grad():
        va_dfl = dfl_net(torch.tensor(Xn[idx_va], dtype=torch.float32)).numpy()
        va_q = smdp_q(torch.tensor(Xn[idx_va], dtype=torch.float32)).numpy()

    def _val_reg(sc_mat: np.ndarray) -> float:
        regs = []
        for k, row_i in enumerate(idx_va):
            leg = np.where(M[row_i])[0]
            best_c = float(np.min(C40[row_i, leg]))
            pick = int(leg[int(np.argmax(sc_mat[k, leg]))])
            regs.append(float(C40[row_i, pick] - best_c))
        return round(float(np.mean(regs)), 3)

    eval_bundle["ActionWindow_DFL_Policy"] = {
        "layers": np_dfl, "mu": mu, "sd": sd, "tier": "F2W", "val_regret": _val_reg(va_dfl),
    }
    eval_bundle["SMDP_DQN_Recovery"] = {
        "layers": np_q, "mu": mu, "sd": sd, "tier": "F2W", "val_regret": _val_reg(va_q),
    }
    out_p = CARL_OUT_DIR / "models" / "task3_eval_numpy_bundle.pkl"
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with out_p.open("wb") as f:
        pickle.dump(eval_bundle, f)
    return out_p


class Task3RecoverySim(LearnedClosedLoopSim):
    """Unified fair closed-loop runner supporting F2W models, Progress_Aware_KEEP_Bound, ConfFallback & SMDP_DQN_Recovery."""

    def __init__(self, mmap: Any, policy_name: str, bundle: dict[str, Any] | None = None, **sim_kw: Any) -> None:
        self.tracker = KeepProgressTracker()
        super().__init__(mmap, policy_name, bundle=bundle, **sim_kw)
        self.fallback_count = 0

    def reset(self) -> None:
        self.tracker = KeepProgressTracker()
        self.fallback_count = 0
        super().reset()

    def _score_f2w_layers(self, layers: list[tuple[np.ndarray, np.ndarray]], mu: np.ndarray, sd: np.ndarray, feats: dict[str, float]) -> dict[str, float]:
        x_raw = np.asarray(vectorize_features(feats, "F2W"), dtype=float)
        h = ((x_raw - mu) / sd)[None, :]
        for idx, (wm, bv) in enumerate(layers):
            h = h @ wm.T + bv
            if idx < len(layers) - 1:
                h = np.maximum(0.0, h)
        logits = h[0]
        return {a: float(logits[i]) for i, a in enumerate(ACTIONS)}

    def _progress_aware_deterministic(self, rid: str, blk_nd: str, peers: list[str], feats: dict[str, float], win: dict[str, float], t_tick: int, stalled_now: bool) -> str:
        """Generalizable physical progress/window selector (`RCDR + W_k(a)`) — ZERO map/threshold hacks."""
        # If ego is actively progressing outside a stall and w_k_reroute_s stays positive with zero cycle, hold WAIT/KEEP
        keep_stagnant = (win["consec_keep_no_progress"] >= 1.0) or (win["pdg_in_wait_cycle"] >= 0.5 and win["pdg_cycle_exit_free_deg"] >= 1.0) or (win["w_k_keep_s"] <= 0.25)
        if not stalled_now and not keep_stagnant:
            apply_legal_recovery_action(self, rid, "KEEP", blk_nd, peers, t_tick)
            return "KEEP"
        # Otherwise choose legal active intervention maximizing remaining recoverable margin (REROUTE -> COOPERATE -> SHIFT)
        for act in ("REROUTE", "COOPERATE", "SHIFT", "KEEP"):
            if apply_legal_recovery_action(self, rid, act, blk_nd, peers, t_tick):
                return act
        return "KEEP"

    def _macro_coordinate(self) -> None:
        if self.policy_name not in ("Progress_Aware_KEEP_Bound", "ActionWindow_DFL_Policy", "ActionWindow_DFL_ConfFallback", "SMDP_DQN_Recovery"):
            super()._macro_coordinate()
            return

        t_tick = self.macro_tick
        for rid in self.robot_ids:
            rb = self.robots[rid]
            if rb.phase != "idle" and rb.cur_task is not None and rb.service_rem_s <= 0.0 and rb.route_nodes:
                true_goal = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff
                if rb.route_nodes[-1] != true_goal and rb.route_idx + 1 >= len(rb.route_nodes):
                    self._plan_robot(rid, true_goal, t_tick)

        stall_req = int(round(self.rec_cfg.stall_trigger_s / DT_MICRO))
        for rid in self.robot_ids:
            rb = self.robots[rid]
            if rb.phase == "idle" or rb.cur_task is None or rb.service_rem_s > 0.0 or not rb.route_nodes:
                continue
            rem_now = float(self.remaining_route_dist_m(rb))
            self.tracker.notify_motion_progress(rid, rem_now)
            if (self.t_s - self._last_recovery_t_s.get(rid, -999.0)) < self.rec_cfg.recovery_cooldown_s:
                continue

            stalled_now = self._stall_ticks.get(rid, 0) >= stall_req
            blk_nd, peers, intr_near = detect_causal_blocked_targets(self, rid)
            nxt_nd = blk_nd or (rb.route_nodes[rb.route_idx + 1] if rb.route_idx + 1 < len(rb.route_nodes) else rb.cur_node)
            feats = extract_causal_feature_dict(self, rid, nxt_nd, peers, intr_near, tracker=self.tracker, include_action_windows=True)

            proactive_fire = (
                not stalled_now
                and feats["ego_in_bay_spur"] < 0.5
                and feats["braking_headway_s"] <= 3.2
                and (feats["cone_conflicts_15s"] >= 2.0 or feats["pdg_in_wait_cycle"] >= 0.5 or feats["w_k_keep_s"] <= 1.0)
                and feats["detour_alt_deg"] >= 1.0
            )
            reactive_fire = stalled_now and blk_nd is not None and (intr_near or peers)
            if not reactive_fire and not proactive_fire:
                continue
            if blk_nd is None:
                continue

            t0 = time.perf_counter()
            self.decision_count += 1
            prev_act, px, py = self._last_nonprogress_pose.get(rid, ("", -999.0, -999.0))
            stuck_same_pose = math.hypot(rb.x - px, rb.y - py) < 0.45 and prev_act in ("KEEP", "SHIFT", "REORDER")
            passive_set = {"KEEP", "SHIFT", "REORDER"}

            if self.policy_name == "Progress_Aware_KEEP_Bound":
                chosen = self._progress_aware_deterministic(rid, blk_nd, peers, feats, feats, t_tick, stalled_now)
                self.inference_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            else:
                b_key = "ActionWindow_DFL_Policy" if "ActionWindow_DFL" in self.policy_name else "SMDP_DQN_Recovery"
                spec_b = self.bundle[b_key]
                scores = self._score_f2w_layers(spec_b["layers"], spec_b["mu"], spec_b["sd"], feats)
                self.inference_latencies_ms.append((time.perf_counter() - t0) * 1000.0)

                raw_allowed = ACTIONS if reactive_fire else ("KEEP", "SHIFT", "REROUTE", "COOPERATE")
                allowed = tuple(a for a in raw_allowed if not (stuck_same_pose and a in passive_set)) or ("REROUTE", "COOPERATE")
                order = sorted(allowed, key=lambda a: scores[a], reverse=True)

                # Optional confidence margin fallback to physical Progress_Aware_KEEP_Bound (no threshold hacks)
                if self.policy_name == "ActionWindow_DFL_ConfFallback" and len(order) >= 2:
                    margin = scores[order[0]] - scores[order[1]]
                    if margin < 0.15 or (order[0] == "KEEP" and feats["consec_keep_no_progress"] >= 1.0):
                        self.fallback_count += 1
                        chosen = self._progress_aware_deterministic(rid, blk_nd, peers, feats, feats, t_tick, stalled_now)
                        order = ()
                chosen = "KEEP" if order else chosen
                for cand in order:
                    if apply_legal_recovery_action(self, rid, cand, blk_nd, peers, t_tick):
                        chosen = cand
                        break

            self._last_recovery_t_s[rid] = self.t_s
            self._last_nonprogress_pose[rid] = (chosen, rb.x, rb.y)
            self.action_counts[chosen] = self.action_counts.get(chosen, 0) + 1
            self.tracker.record_decision(rid, chosen, rem_now, int(feats["n_legal_non_keep"]))
            self.decision_latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        super(LearnedClosedLoopSim, self)._macro_coordinate()


def _task3_worker(args: tuple[str, str, str, int, str | None]) -> dict[str, Any]:
    split_tag, sc, pol, sd, bundle_path = args
    sd = assert_carl_non_blind(sd)
    bundle = None
    if bundle_path is not None:
        with pathlib.Path(bundle_path).open("rb") as f:
            bundle = pickle.load(f)
    mp, nr, nt, hz, ekw = build_unseen_carl_scenario(sc)
    sim = Task3RecoverySim(mp, pol, bundle=bundle, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    res = sim.run_episode(sim.build_controller(), controller_name=f"T3_{pol}_{sc}")
    return {
        "split_tag": split_tag, "scenario": sc, "policy": pol, "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "wait_ratio": round(float(res.wait_ratio), 4),
        "zero_col": bool(res.zero_collisions),
        "inf_p95_ms": _pct(sim.inference_latencies_ms, 0.95),
        "e2e_p95_ms": _pct(sim.decision_latencies_ms, 0.95),
        "action_counts": sim.action_counts,
        "fallback_count": getattr(sim, "fallback_count", 0),
    }


def main() -> None:
    CARL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    print("=== [Task 3] Training F2W ActionWindow DFL & Gate Explore Pilot A (SMDP_DQN_Recovery) ===", flush=True)
    bundle_p = str(train_task3_models())

    pols = (
        "P3_1_Default",
        "Causal_Proactive_P31_Det",
        "Progress_Aware_KEEP_Bound",
        "L4_DFL_Policy",
        "CARL_Proactive_L3_Ranker",
        "ActionWindow_DFL_Policy",
        "ActionWindow_DFL_ConfFallback",
        "SMDP_DQN_Recovery",
    )
    det_pols = ("P3_1_Default", "Causal_Proactive_P31_Det", "Progress_Aware_KEEP_Bound")
    learned_pols = ("L4_DFL_Policy", "CARL_Proactive_L3_Ranker", "ActionWindow_DFL_Policy", "ActionWindow_DFL_ConfFallback", "SMDP_DQN_Recovery")

    unseen_scs = ("Unseen_CrossDock_28x28", "Unseen_MergeLoop_24x24", "Unseen_Chicane_18x18")
    seen_scs = ("Occluded_Jct_PertIntr", "Map_A_HeavyPert", "MovingAI_Room_24x24")

    jobs = (
        [("unseen_preblind", sc, p, sd, (bundle_p if p in learned_pols else None)) for sc in unseen_scs for p in pols for sd in (6301, 6302)]
        + [("seen_dev_diag", sc, p, sd, (bundle_p if p in learned_pols else None)) for sc in seen_scs for p in pols for sd in (6005, 6006, 6007)]
    )
    rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=12) as pool:
        for f in as_completed([pool.submit(_task3_worker, j) for j in jobs]):
            rows.append(f.result())

    def _agg(tag: str) -> dict[str, Any]:
        sub_all = [r for r in rows if r["split_tag"] == tag]
        out: dict[str, Any] = {}
        for p in pols:
            s = [r for r in sub_all if r["policy"] == p]
            out[p] = {
                "comp_rate_mean": round(sum(r["comp_rate"] for r in s) / len(s), 4),
                "stalled_s_mean": round(sum(r["stalled_s"] for r in s) / len(s), 1),
                "all_zero_col": all(r["zero_col"] for r in s),
                "inf_p95_ms": _pct([r["inf_p95_ms"] for r in s], 0.95),
                "e2e_p95_ms": _pct([r["e2e_p95_ms"] for r in s], 0.95),
            }
        best_det = max(det_pols, key=lambda p: out[p]["comp_rate_mean"])
        best_lr = max(learned_pols, key=lambda p: out[p]["comp_rate_mean"])
        rel = round(100.0 * (out[best_lr]["comp_rate_mean"] - out[best_det]["comp_rate_mean"]) / max(1e-6, out[best_det]["comp_rate_mean"]), 2)
        paired = _paired_stats([r["comp_rate"] for r in sub_all if r["policy"] == best_lr], [r["comp_rate"] for r in sub_all if r["policy"] == best_det])
        return {"by_policy": out, "best_det": best_det, "best_learned": best_lr, "rel_gain_pct": rel, "paired": paired}

    agg_unseen = _agg("unseen_preblind")
    agg_seen = _agg("seen_dev_diag")

    with pathlib.Path(bundle_p).open("rb") as f:
        binfo = pickle.load(f)

    payload = {
        "wall_s": round(time.perf_counter() - t0, 2),
        "val_regret_f2w": {
            "ActionWindow_DFL_Policy": binfo["ActionWindow_DFL_Policy"]["val_regret"],
            "SMDP_DQN_Recovery": binfo["SMDP_DQN_Recovery"]["val_regret"],
        },
        "unseen_preblind_summary": agg_unseen,
        "seen_dev_diag_summary": agg_seen,
        "rows": rows,
    }
    (CARL_OUT_DIR / "minimal_recovery_comparison.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 3: Minimal Recovery Learning (`F2W` + Progress Bound + `Gate Explore` Pilot A)",
        "",
        f"> 盲测 `8001–8010` 严格零触碰 · 无单场景 `vis_intr_min_dist` 阈值补丁 · Validation 遗憾 (`F2W`): `ActionWindow_DFL={payload['val_regret_f2w']['ActionWindow_DFL_Policy']}`, `SMDP_DQN_Recovery={payload['val_regret_f2w']['SMDP_DQN_Recovery']}` · 耗时 `{payload['wall_s']:.1f} s`",
        "",
        "## 一、真正未见拓扑（`Unseen_CrossDock_28x28`, `Unseen_MergeLoop_24x24`, `Unseen_Chicane_18x18`, seeds `[6301, 6302]`）",
        f"> 最强确定性基线: **`{agg_unseen['best_det']}` ({100*agg_unseen['by_policy'][agg_unseen['best_det']]['comp_rate_mean']:.2f}%)** · 最优学习策略: **`{agg_unseen['best_learned']}` ({100*agg_unseen['by_policy'][agg_unseen['best_learned']]['comp_rate_mean']:.2f}%, 相对 `{agg_unseen['rel_gain_pct']:+.2f}%`)** · Paired CI `{agg_unseen['paired']['ci95']}`",
        "",
        "| 策略 | 类别 | 未见均完工率 | 未见均停滞 (s) | Seen-Dev均完工率 | Seen-Dev均停滞 (s) | E2E P95 (ms) | ZeroCol |",
        "|---|---|---:|---:|---:|---:|---:|:---:|",
    ]
    for p in pols:
        u = agg_unseen["by_policy"][p]
        s = agg_seen["by_policy"][p]
        k = "Deterministic" if p in det_pols else ("Pilot A RL" if p == "SMDP_DQN_Recovery" else "Learned DFL/Rank")
        md.append(
            f"| `{p}` | {k} | **{100*u['comp_rate_mean']:.2f}%** | {u['stalled_s_mean']:.1f} | "
            f"**{100*s['comp_rate_mean']:.2f}%** | {s['stalled_s_mean']:.1f} | {u['e2e_p95_ms']:.2f} | `{u['all_zero_col'] and s['all_zero_col']}` |"
        )
    (CARL_OUT_DIR / "minimal_recovery_comparison.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 3 minimal recovery comparison -> {CARL_OUT_DIR / 'minimal_recovery_comparison.md'}", flush=True)


if __name__ == "__main__":
    main()
