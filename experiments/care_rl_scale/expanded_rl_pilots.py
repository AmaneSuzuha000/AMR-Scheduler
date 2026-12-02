"""Task 5: SMDP-DQN Audit & Decoupled When-Who-How Layer 2-3 RL Exploration Pilots.

1. Audits `SMDP_DQN_Recovery` (`minimal_recovery_learning.py`):
   - Isolates temporal overlap double-counting (`C20` added onto `(0.96^dt) * Q(s_next)`),
   - Compares Double-DQN non-overlapping step returns (`r_step = C20 * min(1, dt/20)`) and
     CQL counterfactual regularization weights `cf_w in {0.35, 0.10, 0.00}`.
2. Evaluates cleanly decoupled `When - Who - How` Layer 3 RL/Bandit pilots WITHOUT joint action explosion:
   - `When`: `KeepHazardGate` (learned logistic/MLP gate triggering proactive intervention when KEEP regret > 0)
   - `Who`: `ConeScopeLinUCB` (contextual bandit selecting `PartialCone` depth `hop in {0, 1, 2}` from `PhysicalPDG`)
   - `How`: `SMDP_DDQN_Recovery_V2` (`r_step` non-overlapping Double-DQN + `F2W` features)
   - Combined `CARE_WhenWhoHow` vs `Deterministic_PartialCone` vs standalone baselines.
Strictly evaluates `Gate Explore` on unseen pre-blind topologies (`[6301, 6302]`); keeps `8001-8010` untouched.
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

from experiments.care_rl_scale import CARE_OUT_DIR, assert_care_non_blind, get_peak_rss_mb
from experiments.care_rl_scale.physical_partial_cone import (
    PhysicalPDG,
    PhysicalPartialConeSim,
    build_physical_pdg,
)
from experiments.carl_decision_value.causal_features import (
    FEATURE_GROUPS,
    extract_causal_feature_dict,
    vectorize_features,
)
from experiments.carl_decision_value.closed_loop_confirmation import LearnedClosedLoopSim
from experiments.carl_decision_value.unseen_topologies import build_unseen_carl_scenario
from experiments.cpsa_scientific_attribution.recovery_headroom_audit import (
    ACTIONS,
    apply_legal_recovery_action,
)
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO


def _pct_loc(vals: list[float], q: float) -> float:
    if not vals:
        return 0.0
    s = sorted(float(v) for v in vals)
    idx = min(len(s) - 1, max(0, int(round(float(q) * (len(s) - 1)))))
    return round(float(s[idx]), 2)


class _LinearLinUCB3:
    """Pure NumPy 3-arm contextual bandit (`hop in {0, 1, 2}`) for cone scope (`Who`)."""

    def __init__(self, n_arms: int = 3, dim: int = 6, alpha: float = 0.75) -> None:
        self.n_arms = n_arms
        self.dim = dim
        self.alpha = alpha
        self.A = [np.eye(dim, dtype=float) for _ in range(n_arms)]
        self.b = [np.zeros(dim, dtype=float) for _ in range(n_arms)]

    def select(self, x: np.ndarray, *, explore: bool = True) -> int:
        scores = []
        for a in range(self.n_arms):
            A_inv = np.linalg.inv(self.A[a])
            th = A_inv @ self.b[a]
            mean = float(th @ x)
            bonus = (self.alpha * math.sqrt(max(0.0, float(x @ A_inv @ x)))) if explore else 0.0
            scores.append(mean + bonus)
        return int(np.argmax(scores))

    def update(self, arm: int, x: np.ndarray, reward: float) -> None:
        self.A[arm] += np.outer(x, x)
        self.b[arm] += reward * x


def train_task5_models() -> pathlib.Path:
    """Train audited SMDP-DQN ablations, `When` KeepHazardGate & `Who` ConeScopeLinUCB cleanly."""
    import torch
    from experiments.carl_decision_value.cost_sensitive_pilots import _TorchScorer
    from experiments.carl_decision_value.feature_information_audit import load_recovery_dataset
    from experiments.carl_decision_value.minimal_recovery_learning import _extract_smdp_transitions

    CARE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    events = load_recovery_dataset()
    _fl, X_all, C40, C20, M, meta = _extract_smdp_transitions(events)

    idx_tr = np.asarray([i for i, e in enumerate(events) if e["split"] == "train" and np.any(M[i])], dtype=int)
    idx_va = np.asarray([i for i, e in enumerate(events) if e["split"] == "val" and np.any(M[i])], dtype=int)
    mu = np.mean(X_all[idx_tr], axis=0)
    sd = np.where(np.std(X_all[idx_tr], axis=0) > 1e-6, np.std(X_all[idx_tr], axis=0), 1.0)
    Xn = (X_all - mu) / sd

    id_to_idx = {id(ev): idx for idx, ev in enumerate(events)}
    nxt_idx: list[int] = []
    dts: list[float] = []
    has_nxt: list[float] = []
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

    x_tr_t = torch.tensor(Xn[idx_tr], dtype=torch.float32)
    m_tr_t = torch.tensor(M[idx_tr], dtype=torch.bool)
    Xn_t = torch.tensor(Xn, dtype=torch.float32)
    M_all_t = torch.tensor(M, dtype=torch.bool)
    nxt_idx_t = torch.tensor(nxt_idx, dtype=torch.long)
    cont_mask_t = torch.tensor(has_nxt, dtype=torch.float32)
    beh_act_t = torch.tensor([meta[i]["behavior_idx"] for i in idx_tr], dtype=torch.long)

    # Immediate values: original overlap C20 vs non-overlapping fractional C20 * min(1, dt/20)
    dt_t = torch.tensor(dts, dtype=torch.float32)
    imm_full = torch.tensor(-0.02 * np.clip(C20[idx_tr], -400.0, 400.0), dtype=torch.float32)
    term_val_tr = torch.tensor(-0.02 * np.clip(C40[idx_tr], -400.0, 400.0), dtype=torch.float32)
    scale_step = torch.clamp(dt_t / 20.0, min=0.10, max=1.0).unsqueeze(1)
    imm_nonov = imm_full * scale_step

    def _fit_smdp_variant(name: str, *, double_dqn: bool, non_overlap: bool, cf_weight: float, tau: float = 1.0, seed: int = 2027) -> dict[str, Any]:
        torch.manual_seed(seed)
        q_net = _TorchScorer(len(FEATURE_GROUPS["F2W"]))
        tgt_net = _TorchScorer(len(FEATURE_GROUPS["F2W"]))
        tgt_net.load_state_dict(q_net.state_dict())
        opt = torch.optim.AdamW(q_net.parameters(), lr=2.5e-3, weight_decay=2e-3)
        disc_t = torch.tensor([0.96 ** (dt / max(0.5, tau)) for dt in dts], dtype=torch.float32)
        imm_mat = imm_nonov if non_overlap else imm_full
        beh_r = imm_mat[torch.arange(len(idx_tr)), beh_act_t]
        term_r = term_val_tr[torch.arange(len(idx_tr)), beh_act_t]

        for ep in range(420):
            with torch.no_grad():
                if double_dqn:
                    q_on_nx = q_net(Xn_t[nxt_idx_t]).masked_fill(~M_all_t[nxt_idx_t], -1e9)
                    best_a = q_on_nx.argmax(dim=1)
                    q_nx = tgt_net(Xn_t[nxt_idx_t]).gather(1, best_a.unsqueeze(1)).squeeze(1)
                else:
                    q_nx = tgt_net(Xn_t[nxt_idx_t]).masked_fill(~M_all_t[nxt_idx_t], -1e9).max(dim=1).values
                target_beh = torch.where(cont_mask_t > 0.5, beh_r + disc_t * q_nx, term_r)
            q_pred = q_net(x_tr_t)
            q_taken = q_pred[torch.arange(len(idx_tr)), beh_act_t]
            td_loss = ((q_taken - target_beh) ** 2).mean()
            cf_loss = ((q_pred[m_tr_t] - term_val_tr[m_tr_t]) ** 2).mean() if cf_weight > 0.0 else torch.tensor(0.0)
            loss = td_loss + cf_weight * cf_loss
            opt.zero_grad()
            loss.backward()
            opt.step()
            if (ep + 1) % 35 == 0:
                tgt_net.load_state_dict(q_net.state_dict())

        q_net.eval()
        sd_q = q_net.state_dict()
        np_q = [(sd_q[f"net.{j}.weight"].detach().cpu().numpy().astype(float), sd_q[f"net.{j}.bias"].detach().cpu().numpy().astype(float)) for j in (0, 2, 4)]
        with torch.no_grad():
            va_sc = q_net(torch.tensor(Xn[idx_va], dtype=torch.float32)).numpy()
        regs = []
        keep_picks = 0
        for k, row_i in enumerate(idx_va):
            leg = np.where(M[row_i])[0]
            best_c = float(np.min(C40[row_i, leg]))
            pick = int(leg[int(np.argmax(va_sc[k, leg]))])
            regs.append(float(C40[row_i, pick] - best_c))
            if pick == 0:
                keep_picks += 1
        return {
            "name": name,
            "layers": np_q,
            "mu": mu,
            "sd": sd,
            "tier": "F2W",
            "val_regret": round(float(np.mean(regs)), 3),
            "val_keep_rate": round(float(keep_picks) / max(1, len(idx_va)), 3),
        }

    smdp_orig = _fit_smdp_variant("SMDP_DQN_Orig_CF035", double_dqn=False, non_overlap=False, cf_weight=0.35)
    smdp_v2 = _fit_smdp_variant("SMDP_DDQN_NonOv_CF010", double_dqn=True, non_overlap=True, cf_weight=0.10)
    smdp_td0 = _fit_smdp_variant("SMDP_DDQN_PureTD_CF000", double_dqn=True, non_overlap=True, cf_weight=0.00)

    # 2. Train `When` Gate (binary classifier estimating P(best non-KEEP beats KEEP by >= 1.5s C40))
    torch.manual_seed(2028)
    when_net = torch.nn.Sequential(
        torch.nn.Linear(len(FEATURE_GROUPS["F2W"]), 32),
        torch.nn.ReLU(),
        torch.nn.Linear(32, 1),
    )
    y_when_list = []
    for row_i in idx_tr:
        c_keep = float(C40[row_i, 0]) if M[row_i, 0] else 999.0
        leg_nk = [a for a in range(1, len(ACTIONS)) if M[row_i, a]]
        best_nk = min((float(C40[row_i, a]) for a in leg_nk), default=999.0)
        y_when_list.append(1.0 if (c_keep - best_nk) >= 1.5 else 0.0)
    y_when_t = torch.tensor(y_when_list, dtype=torch.float32).unsqueeze(1)
    opt_w = torch.optim.AdamW(when_net.parameters(), lr=4e-3, weight_decay=2e-3)
    bce = torch.nn.BCEWithLogitsLoss()
    for _ in range(300):
        opt_w.zero_grad()
        loss_w = bce(when_net(x_tr_t), y_when_t)
        loss_w.backward()
        opt_w.step()
    when_net.eval()
    sd_w = when_net.state_dict()
    when_layers = [(sd_w[f"{j}.weight"].detach().cpu().numpy().astype(float), sd_w[f"{j}.bias"].detach().cpu().numpy().astype(float)) for j in (0, 2)]

    # 3. Train `Who` ConeScopeLinUCB on Train seeds [6001..6003] under `Unseen`-free Map_A
    who_bandit = _LinearLinUCB3(n_arms=3, dim=6, alpha=0.7)
    mp_t, nr_t, nt_t, _hz_t, ekw_t = build_unseen_carl_scenario("Map_A_Clean")
    for sd_tr in (6001, 6002, 6003):
        sim_w = CAREWhenWhoHowSim(
            mp_t,
            "Train_WhoBandit",
            bundle={"when_layers": when_layers, "mu": mu, "sd": sd, "who_bandit": who_bandit, "how_layers": smdp_v2["layers"]},
            train_who=True,
            n_robots=nr_t,
            n_tasks=nt_t,
            horizon_s=130.0,
            seed=sd_tr,
            robust_safety=True,
            **ekw_t,
        )
        sim_w.run_episode(sim_w.build_controller(), controller_name="train_who")

    # Save also Round 2 DFL weights if present for side-by-side eval
    dfl_path = ROOT / "out" / "carl_decision_value" / "models" / "task3_eval_numpy_bundle.pkl"
    dfl_layers = None
    if dfl_path.exists():
        with dfl_path.open("rb") as f:
            b_prev = pickle.load(f)
            dfl_layers = b_prev.get("ActionWindow_DFL_Policy", {}).get("layers")

    bundle = {
        "mu": mu,
        "sd": sd,
        "tier": "F2W",
        "smdp_orig": smdp_orig,
        "smdp_v2": smdp_v2,
        "smdp_td0": smdp_td0,
        "when_layers": when_layers,
        "who_bandit": {
            "n_arms": who_bandit.n_arms,
            "dim": who_bandit.dim,
            "alpha": who_bandit.alpha,
            "A": who_bandit.A,
            "b": who_bandit.b,
        },
        "ActionWindow_DFL_Layers": dfl_layers,
    }
    out_p = CARE_OUT_DIR / "models" / "task5_rl_bundle.pkl"
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with out_p.open("wb") as f:
        pickle.dump(bundle, f)
    return out_p


def _run_mlp(layers: list[tuple[np.ndarray, np.ndarray]], x_norm: np.ndarray) -> np.ndarray:
    h = x_norm[None, :]
    for i, (w, b) in enumerate(layers):
        h = h @ w.T + b
        if i < len(layers) - 1:
            h = np.maximum(0.0, h)
    return h[0]


class CAREWhenWhoHowSim(PhysicalPartialConeSim):
    """Decoupled Layer 3 exploration harness (`When`, `Who`, `How`) over continuous `PartialCone`."""

    PILOT_POLICIES = (
        "Det_Scope0_EgoOnly",
        "Det_Physical_PartialCone",
        "SMDP_DQN_Orig_CF035",
        "SMDP_DDQN_V2_CF010",
        "SMDP_DDQN_PureTD_CF000",
        "Pilot_WhenHazardGate",
        "Pilot_WhoConeBandit",
        "CARE_WhenWhoHow",
    )

    def __init__(
        self,
        mmap: Any,
        pilot_policy: str,
        *,
        bundle: dict[str, Any] | None = None,
        train_who: bool = False,
        **sim_kw: Any,
    ) -> None:
        self.pilot_policy = pilot_policy
        if bundle and isinstance(bundle.get("who_bandit"), dict):
            wb_d = bundle["who_bandit"]
            wb = _LinearLinUCB3(n_arms=int(wb_d["n_arms"]), dim=int(wb_d["dim"]), alpha=float(wb_d["alpha"]))
            wb.A = [np.array(m, dtype=float) for m in wb_d["A"]]
            wb.b = [np.array(v, dtype=float) for v in wb_d["b"]]
            bundle = dict(bundle)
            bundle["who_bandit"] = wb
        self.rl_bundle = bundle
        self.train_who = bool(train_who)
        self.who_arm_counts: dict[int, int] = {0: 0, 1: 0, 2: 0}
        self.when_fire_count = 0
        self.how_latencies_ms: list[float] = []
        super().__init__(mmap, "Deterministic_PartialCone", **sim_kw)

    def reset(self) -> None:
        self.who_arm_counts = {0: 0, 1: 0, 2: 0}
        self.when_fire_count = 0
        self.how_latencies_ms = []
        super().reset()

    def _macro_coordinate(self) -> None:
        t_tick = self.macro_tick
        for rid in self.robot_ids:
            rb = self.robots[rid]
            if rb.phase != "idle" and rb.cur_task is not None and rb.service_rem_s <= 0.0 and rb.route_nodes:
                true_goal = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff
                if rb.route_nodes[-1] != true_goal and rb.route_idx + 1 >= len(rb.route_nodes):
                    self._plan_robot(rid, true_goal, t_tick)

        from experiments.carl_decision_value.causal_integrity import detect_causal_blocked_targets

        pdg: PhysicalPDG | None = None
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
            if blk_nd is None:
                continue
            feats = extract_causal_feature_dict(self, rid, blk_nd, peers, intr_near, tracker=self.tracker, include_action_windows=True)
            x_raw = np.asarray(vectorize_features(feats, "F2W"), dtype=float)
            x_n = ((x_raw - self.rl_bundle["mu"]) / self.rl_bundle["sd"]) if self.rl_bundle else x_raw

            # 1. `WHEN` decision: learned KeepHazardGate vs deterministic proactive trigger
            if self.pilot_policy in ("Pilot_WhenHazardGate", "CARE_WhenWhoHow") and self.rl_bundle and "when_layers" in self.rl_bundle:
                logit_w = float(_run_mlp(self.rl_bundle["when_layers"], x_n)[0])
                prob_intervene = 1.0 / (1.0 + math.exp(-max(-20.0, min(20.0, logit_w))))
                fire = stalled_now or (not stalled_now and feats["ego_in_bay_spur"] < 0.5 and prob_intervene >= 0.55 and feats["braking_headway_s"] <= 3.5)
                if fire and not stalled_now:
                    self.when_fire_count += 1
            else:
                proactive_fire = (
                    not stalled_now
                    and feats["ego_in_bay_spur"] < 0.5
                    and feats["cone_conflicts_15s"] >= 2.0
                    and (feats["ego_eta_slack_s"] <= 6.0 or len(peers) >= 1)
                    and feats["detour_alt_deg"] >= 1.0
                )
                fire = (stalled_now and bool(intr_near or peers)) or proactive_fire
            if not fire:
                continue

            t0 = time.perf_counter()
            if pdg is None:
                pdg = build_physical_pdg(self)

            # 2. `WHO` decision (Repair cone scope k in {0, 1, 2})
            unlocked_direct = [p for p in pdg.wait_edges.get(rid, []) if not pdg.locked.get(p, True)]
            if not unlocked_direct:
                unlocked_direct = [p for p in peers if not pdg.locked.get(p, True)]
            if self.pilot_policy == "Det_Scope0_EgoOnly":
                hop_k = 0
            elif self.pilot_policy in ("Train_WhoBandit", "Pilot_WhoConeBandit", "CARE_WhenWhoHow") and self.rl_bundle and "who_bandit" in self.rl_bundle:
                x_who = np.asarray([
                    1.0,
                    1.0 if pdg.in_cycle.get(rid, False) else 0.0,
                    min(1.0, pdg.chain_depth.get(rid, 0) / 3.0),
                    min(1.0, len(unlocked_direct) / 3.0),
                    min(1.0, feats["cone_conflicts_15s"] / 4.0),
                    max(-1.0, min(1.0, feats["cap_norm_slack"])),
                ], dtype=float)
                hop_k = self.rl_bundle["who_bandit"].select(x_who, explore=self.train_who)
            elif self.pilot_policy == "Det_Physical_PartialCone":
                hop_k = 1 if unlocked_direct else 0
            else:
                hop_k = 1 if unlocked_direct else 0
            self.who_arm_counts[hop_k] = self.who_arm_counts.get(hop_k, 0) + 1

            cone_peers: list[str] = []
            if hop_k >= 1 and unlocked_direct:
                cone_peers = unlocked_direct[:1]
                if hop_k >= 2:
                    hop2 = [q for q in pdg.wait_edges.get(cone_peers[0], []) if q != rid and q not in cone_peers and not pdg.locked.get(q, True)]
                    cone_peers = (cone_peers + hop2[:1])[:2]

            # 3. `HOW` decision (Action selector vs Atomic Cone Repair)
            if cone_peers and self.pilot_policy in ("Det_Physical_PartialCone", "Train_WhoBandit", "Pilot_WhoConeBandit"):
                ok = self._execute_atomic_cone_repair(rid, cone_peers, pdg, blk_nd, t_tick)
                if self.train_who and self.rl_bundle:
                    rew = (0.45 if ok else -0.25) - 0.08 * hop_k + (0.20 if (hop_k >= 1 and pdg.in_cycle.get(rid, False)) else 0.0)
                    self.rl_bundle["who_bandit"].update(hop_k, x_who, rew)
                chosen = "REROUTE" if ok else "KEEP"
            elif self.pilot_policy in ("SMDP_DQN_Orig_CF035", "SMDP_DDQN_V2_CF010", "SMDP_DDQN_PureTD_CF000", "CARE_WhenWhoHow") and self.rl_bundle:
                key_map = {
                    "SMDP_DQN_Orig_CF035": self.rl_bundle["smdp_orig"]["layers"],
                    "SMDP_DDQN_V2_CF010": self.rl_bundle["smdp_v2"]["layers"],
                    "SMDP_DDQN_PureTD_CF000": self.rl_bundle["smdp_td0"]["layers"],
                    "CARE_WhenWhoHow": self.rl_bundle["smdp_v2"]["layers"],
                }
                logits = _run_mlp(key_map[self.pilot_policy], x_n)
                scores = {a: float(logits[i]) for i, a in enumerate(ACTIONS)}
                if cone_peers and scores.get("REROUTE", -1e9) >= scores.get("KEEP", -1e9):
                    ok = self._execute_atomic_cone_repair(rid, cone_peers, pdg, blk_nd, t_tick)
                    chosen = "REROUTE" if ok else "KEEP"
                else:
                    chosen = "KEEP"
                    for cand in sorted(ACTIONS, key=lambda a: scores[a], reverse=True):
                        if apply_legal_recovery_action(self, rid, cand, blk_nd, peers, t_tick):
                            chosen = cand
                            break
            else:
                apply_legal_recovery_action(self, rid, "REROUTE", blk_nd, peers, t_tick)
                chosen = "REROUTE"

            self._last_recovery_t_s[rid] = self.t_s
            self.tracker.record_decision(rid, chosen, rem_now, int(feats["n_legal_non_keep"]))
            self.how_latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        super(LearnedClosedLoopSim, self)._macro_coordinate()


def _task5_eval_worker(args: tuple[str, str, int, str]) -> dict[str, Any]:
    sc, pol, sd, bpath = args
    sd = assert_care_non_blind(sd)
    with pathlib.Path(bpath).open("rb") as f:
        bundle = pickle.load(f)
    mp, nr, nt, hz, ekw = build_unseen_carl_scenario(sc)
    sim = CAREWhenWhoHowSim(mp, pol, bundle=bundle, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    res = sim.run_episode(sim.build_controller(), controller_name=f"T5_{pol}_{sc}")
    return {
        "scenario": sc,
        "policy": pol,
        "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "zero_collisions": bool(res.zero_collisions),
        "p95_ms": _pct_loc(sim.how_latencies_ms, 0.95),
        "when_proactive_fires": sim.when_fire_count,
        "who_arms": sim.who_arm_counts,
        "peak_rss_mb": get_peak_rss_mb(),
    }


def main() -> None:
    CARE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    print("=== [Task 5.1] Auditing SMDP-DQN Formulations & Training Decoupled When/Who/How Pilots ===", flush=True)
    bpath = train_task5_models()
    with bpath.open("rb") as f:
        b = pickle.load(f)
    smdp_audit = {
        k: {"val_regret": b[k]["val_regret"], "val_keep_rate": b[k]["val_keep_rate"]}
        for k in ("smdp_orig", "smdp_v2", "smdp_td0")
    }
    print(f"  [SMDP Audit Val] {smdp_audit}", flush=True)

    print("=== [Task 5.2] Evaluating Decoupled Pilots across Unseen Topologies ([6301, 6302]) ===", flush=True)
    scs = ("Unseen_CrossDock_28x28", "Unseen_MergeLoop_24x24", "Unseen_Chicane_18x18")
    pols = CAREWhenWhoHowSim.PILOT_POLICIES
    jobs = [(sc, p, sd, str(bpath)) for sc in scs for p in pols for sd in (6301, 6302)]
    rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=6) as pool:
        for f in as_completed([pool.submit(_task5_eval_worker, j) for j in jobs]):
            rows.append(f.result())

    summary: dict[str, Any] = {}
    for p in pols:
        sub = [r for r in rows if r["policy"] == p]
        summary[p] = {
            "comp_rate_mean": round(sum(r["comp_rate"] for r in sub) / len(sub), 4),
            "stalled_s_mean": round(sum(r["stalled_s"] for r in sub) / len(sub), 1),
            "all_zero_col": all(r["zero_collisions"] for r in sub),
            "p95_ms": _pct_loc([r["p95_ms"] for r in sub], 0.95),
            "peak_rss_mb": max(r["peak_rss_mb"] for r in sub),
        }
        print(f"  [Pilot] {p:25s} comp={100*summary[p]['comp_rate_mean']:5.2f}% stall={summary[p]['stalled_s_mean']:5.1f}s P95={summary[p]['p95_ms']:.2f}ms ZeroCol={summary[p]['all_zero_col']}", flush=True)

    payload = {"wall_s": round(time.perf_counter() - t0, 2), "smdp_val_audit": smdp_audit, "summary": summary, "rows": rows}
    (CARE_OUT_DIR / "expanded_rl_pilots_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 5: SMDP-DQN Audit & Decoupled `When-Who-How` RL Pilots (`Gate Explore`)",
        "",
        f"> 总耗时 `{payload['wall_s']:.1f} s` · 盲测 `8001–8010` 严格零触碰 · SMDP-DQN 验证集遗憾 `{smdp_audit}`",
        "",
        "| 策略 / 探针 | 角色 | 未见均完工率 | 未见均停滞 (s) | 决策 P95 (ms) | ZeroCol | PeakRSS |",
        "|---|---|---:|---:|---:|:---:|---:|",
    ]
    for p in pols:
        s = summary[p]
        md.append(f"| `{p}` | Explore | **{100*s['comp_rate_mean']:.2f}%** | {s['stalled_s_mean']:.1f} | {s['p95_ms']:.2f} | `{s['all_zero_col']}` | {s['peak_rss_mb']:.1f}MB |")
    (CARE_OUT_DIR / "expanded_rl_pilots_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 5 Expanded RL Report -> {CARE_OUT_DIR / 'expanded_rl_pilots_report.md'}", flush=True)


if __name__ == "__main__":
    main()
