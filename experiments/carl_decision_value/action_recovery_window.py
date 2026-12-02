"""Task 2: Action-Dependent Recoverable Window W_k(a) & Physical Dependency Graph (PDG 2.0).

Replaces monolithic latency-subtracted window definitions with per-action physical
feasibility, braking-normalized headroom, RCDR-style KEEP progress erosion, and a
lightweight traffic-layer Physical Dependency Graph (wait cycles + legal exit degree).

Strictly validates W_k(a) non-tautologically against future action infeasibility
(+2.5 s / +5.0 s) and counterfactual KEEP regret on episode-clustered samples.
"""

from __future__ import annotations

from collections import deque
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
import hashlib
import json
import math
import pathlib
import random
import sys
import time
from typing import Any

import numpy as np
from sklearn.metrics import roc_auc_score

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.carl_decision_value import CARL_OUT_DIR, assert_carl_non_blind
from experiments.carl_decision_value.causal_features import extract_causal_feature_dict
from experiments.carl_decision_value.causal_integrity import (
    build_carl_scenario,
    detect_causal_blocked_targets,
    fork_causal_stochastic_snapshot,
    rollout_action_outcome,
)
from experiments.cpsa_scientific_attribution.recovery_headroom_audit import (
    ACTIONS,
    apply_legal_recovery_action,
)
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO, MAX_DV_DT, MAX_V_MPS


@dataclass
class KeepProgressTracker:
    """Tracks per-robot consecutive KEEP persistence and actual remaining-arc progress (RCDR lens)."""

    consec_keep: dict[str, int] = field(default_factory=dict)
    consec_keep_no_prog: dict[str, int] = field(default_factory=dict)
    last_keep_rem_m: dict[str, float] = field(default_factory=dict)
    last_progress_m: dict[str, float] = field(default_factory=dict)
    last_legal_alt_count: dict[str, int] = field(default_factory=dict)
    opportunity_erosion: dict[str, int] = field(default_factory=dict)

    def record_decision(self, rid: str, action: str, rem_dist_m: float, n_legal_alt: int) -> None:
        prev_rem = self.last_keep_rem_m.get(rid, rem_dist_m)
        prog = float(prev_rem - rem_dist_m)
        prev_alt = self.last_legal_alt_count.get(rid, n_legal_alt)
        if action == "KEEP":
            self.consec_keep[rid] = self.consec_keep.get(rid, 0) + 1
            if prog < 0.35:
                self.consec_keep_no_prog[rid] = self.consec_keep_no_prog.get(rid, 0) + 1
            else:
                self.consec_keep_no_prog[rid] = 0
            self.last_keep_rem_m[rid] = rem_dist_m
            self.last_progress_m[rid] = prog
            self.opportunity_erosion[rid] = max(0, prev_alt - n_legal_alt)
        else:
            self.consec_keep[rid] = 0
            self.consec_keep_no_prog[rid] = 0
            self.last_keep_rem_m[rid] = rem_dist_m
            self.last_progress_m[rid] = prog
            self.opportunity_erosion[rid] = 0
        self.last_legal_alt_count[rid] = n_legal_alt

    def notify_motion_progress(self, rid: str, rem_dist_m: float) -> None:
        prev_rem = self.last_keep_rem_m.get(rid)
        if prev_rem is not None and (prev_rem - rem_dist_m) >= 0.75:
            self.consec_keep_no_prog[rid] = 0
            self.last_keep_rem_m[rid] = rem_dist_m


def analyze_physical_dependency_graph(
    sim: Any,
    rid: str,
    blk_nd: str | None,
    peers: list[str],
) -> dict[str, float]:
    """Lightweight traffic wait-graph (`PDG 2.0` adaptation): detects wait cycles & legal exit freedom."""
    wait_adj: dict[str, set[str]] = {r: set() for r in sim.robot_ids}
    node_owner: dict[str, list[str]] = {}
    for r in sim.robot_ids:
        nd = sim.robots[r].cur_node
        node_owner.setdefault(nd, []).append(r)

    for r in sim.robot_ids:
        rb = sim.robots[r]
        if rb.phase == "idle" or rb.v >= 0.30 or not rb.route_nodes:
            continue
        look_nodes = rb.route_nodes[rb.route_idx + 1 : rb.route_idx + 3]
        for ln in look_nodes:
            for o in node_owner.get(ln, ()):
                if o != r:
                    wait_adj[r].add(o)
        for o in sim.robot_ids:
            if o != r and math.hypot(sim.robots[o].x - rb.x, sim.robots[o].y - rb.y) < 2.2:
                wait_adj[r].add(o)

    if rid in wait_adj and peers:
        wait_adj[rid].update(peers)

    # Check directed reachability cycle back to rid
    in_cycle = 0.0
    cycle_len = 0.0
    q: deque[tuple[str, int]] = deque((nb, 1) for nb in wait_adj.get(rid, ()))
    seen: set[str] = set()
    while q:
        cur, dist = q.popleft()
        if cur == rid:
            in_cycle = 1.0
            cycle_len = float(dist)
            break
        if cur in seen or dist >= 6:
            continue
        seen.add(cur)
        for nxt in wait_adj.get(cur, ()):
            q.append((nxt, dist + 1))

    # Critical PDG 2.0 check: even if in a waiting cycle, count physical non-blocked exit edges
    net = sim.mmap.network
    rb_ego = sim.robots[rid]
    occ_nodes = {sim.robots[p].cur_node for p in peers}
    if blk_nd is not None:
        occ_nodes.add(blk_nd)
    exit_free_deg = 0
    for e in net.out_edges(rb_ego.cur_node):
        if e.dst not in occ_nodes and not (e.dst in sim._node_to_spur and e.dst.startswith(("D_", "W_"))):
            exit_free_deg += 1

    return {
        "pdg_in_wait_cycle": in_cycle,
        "pdg_cycle_len": cycle_len,
        "pdg_cycle_exit_free_deg": float(exit_free_deg),
    }


def _quick_action_legal_mask(sim: Any, rid: str, blk_nd: str | None, peers: list[str], feats: dict[str, float]) -> dict[str, bool]:
    """Check physical/commitment precondition legality without mutating sim state."""
    rb = sim.robots[rid]
    in_bay = rb.cur_node in sim._node_to_spur
    has_peer = bool(peers)
    peer_in_bay = any(sim.robots[p].cur_node in sim._node_to_spur for p in peers)
    shift_ok = feats.get("detour_alt_deg", 0.0) >= 0.0 and not in_bay
    reorder_ok = has_peer and (not in_bay) and (not peer_in_bay)
    reroute_ok = (blk_nd is not None) and (feats.get("detour_alt_deg", 0.0) >= 1.0)
    coop_ok = has_peer and (feats.get("sidestep_free_deg", 0.0) >= 1.0 or not in_bay)
    return {
        "KEEP": True,
        "SHIFT": bool(shift_ok),
        "REORDER": bool(reorder_ok),
        "REROUTE": bool(reroute_ok),
        "COOPERATE": bool(coop_ok),
    }


def compute_action_recovery_windows(
    sim: Any,
    rid: str,
    blk_nd: str | None,
    peers: list[str],
    feats: dict[str, float],
    tracker: KeepProgressTracker | None = None,
    *,
    l_dec_s: float = 0.02,
) -> dict[str, float]:
    """Compute capability-normalized per-action windows W_k(a) and KEEP/PDG signals."""
    rb = sim.robots[rid]
    het_mult = float(getattr(sim, "_het_speed_mult", {}).get(rid, 1.0))
    v_cap = max(0.35, het_mult * MAX_V_MPS)
    d_brake = (rb.v * rb.v) / (2.0 * MAX_DV_DT)
    l_obs = float(getattr(sim, "reservation_lag_s", 0.0)) + float(getattr(getattr(sim, "spec", None), "cmd_delay_s", 0.0))

    d_blk = float(feats.get("d_blk_m", 2.0))
    d_intr = float(feats.get("vis_intr_min_dist", 10.0))
    d_peer = float(feats.get("min_vis_peer_dist", 10.0))
    min_hazard_d = min(d_blk, d_intr, d_peer)

    # Physical braking-normalized headway (makes 3m clearance scale cleanly across 0.65 vs 1.35 m/s)
    braking_headway_s = round((min_hazard_d - d_brake - 0.35) / v_cap, 3)
    rem_dist = float(feats.get("rem_dist_m", 0.0))
    rem_time_cap_s = max(0.5, rem_dist / v_cap)
    cap_norm_slack = round(float(feats.get("ego_eta_slack_s", 0.0)) / rem_time_cap_s, 4)

    legal = _quick_action_legal_mask(sim, rid, blk_nd, peers, feats)
    n_legal_non_keep = float(sum(1 for a in ACTIONS if a != "KEEP" and legal[a]))

    # Track consec KEEP & PDG wait cycle
    c_keep_np = float(tracker.consec_keep_no_prog.get(rid, 0)) if tracker is not None else 0.0
    net_prog_keep = float(tracker.last_progress_m.get(rid, 0.0)) if tracker is not None else 0.0
    pdg = analyze_physical_dependency_graph(sim, rid, blk_nd, peers)

    in_bay = feats.get("ego_in_bay_spur", 0.0) >= 0.5
    macro_s = float(getattr(sim.mmap, "macro_step_s", 2.0))

    # Estimate latest safe intervention time T_latest(a) and actuation L_act(a)
    l_act_base = d_brake / v_cap + 0.35
    if legal["REROUTE"]:
        t_latest_reroute = max(0.0, (d_blk - d_brake - 0.50) / v_cap) * (1.0 + 0.25 * min(2.0, feats.get("detour_alt_deg", 1.0) - 1.0))
        w_reroute = t_latest_reroute - l_obs - l_dec_s - l_act_base
    else:
        w_reroute = -5.0

    if legal["SHIFT"]:
        t_latest_shift = max(0.0, (min_hazard_d - d_brake - 0.35) / v_cap) + max(0.0, 2.0 - 0.35 * feats.get("cone_conflicts_15s", 0.0))
        w_shift = t_latest_shift - l_obs - l_dec_s - 0.4 * l_act_base
    else:
        w_shift = -5.0

    if legal["REORDER"]:
        # REORDER loses legality if robot or blocking peer approaches bay/commitment edge
        t_latest_reorder = max(0.0, (d_peer - d_brake - 0.40) / v_cap) + (1.5 if not in_bay else 0.0)
        w_reorder = t_latest_reorder - l_obs - l_dec_s - (l_act_base + 0.25)
    else:
        w_reorder = -5.0

    if legal["COOPERATE"]:
        t_latest_coop = max(0.0, (d_blk - 0.45) / v_cap) + 1.5 * feats.get("sidestep_free_deg", 0.0)
        w_coop = t_latest_coop - l_obs - l_dec_s - (l_act_base + 0.30)
    else:
        w_coop = -5.0

    # KEEP window decays strictly with consecutive stalled KEEP decisions + loss of alternative exit options
    keep_allowance_s = max(0.0, braking_headway_s) + 1.2 * n_legal_non_keep - c_keep_np * max(1.0, macro_s * 0.7)
    w_keep = keep_allowance_s - l_obs - 2.0 * pdg["pdg_in_wait_cycle"]

    return {
        "braking_headway_s": braking_headway_s,
        "cap_norm_slack": cap_norm_slack,
        "w_k_keep_s": round(w_keep, 3),
        "w_k_shift_s": round(w_shift, 3),
        "w_k_reorder_s": round(w_reorder, 3),
        "w_k_reroute_s": round(w_reroute, 3),
        "w_k_cooperate_s": round(w_coop, 3),
        "n_legal_non_keep": n_legal_non_keep,
        "consec_keep_no_progress": c_keep_np,
        "net_progress_per_keep_m": round(net_prog_keep, 3),
        "pdg_in_wait_cycle": pdg["pdg_in_wait_cycle"],
        "pdg_cycle_len": pdg["pdg_cycle_len"],
        "pdg_cycle_exit_free_deg": pdg["pdg_cycle_exit_free_deg"],
    }


def _task2_window_probe_worker(args: tuple[str, int, bool]) -> list[dict[str, Any]]:
    """Collect independent episode-level window collapse & KEEP regret pairs without tautology."""
    sc, sd, het_flag = args
    sd = assert_carl_non_blind(sd)
    mp, nr, nt, hz, ekw = build_carl_scenario(sc)
    from experiments.cpsa_physical_migration.p3_1_recovery_executor import P3_1Config, P3_1_PhysicalRecoverySim

    sim = P3_1_PhysicalRecoverySim(
        mp,
        P3_1Config(use_bay_spur_lock=True, rq_force_cap1=False, dw_force_cap1=True, enable_l2_local_repair=False, enable_l3_coop_recovery=False),
        n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw,
    )
    if het_flag:
        sim._het_speed_mult = {r: (1.0, 0.7037, 0.4815)[i % 3] for i, r in enumerate(sim.robot_ids)}
    else:
        sim._het_speed_mult = {r: 1.0 for r in sim.robot_ids}

    ctrl = sim.build_controller()
    sim.reset()
    tracker = KeepProgressTracker()
    ep_id = f"{sc}__s{sd}__het{int(het_flag)}"
    samples: list[dict[str, Any]] = []
    # Keep track of active decisions to verify future legality loss at +2.5s and +5.0s
    pending_checks: list[dict[str, Any]] = []
    sampled_cf_cnt = 0

    while sim.t_s < hz and sim.completed_tasks < nt:
        if sim.micro_step % sim.macro_steps_per_tick == 0:
            t_tick = sim.macro_tick
            for rid in sim.robot_ids:
                rb = sim.robots[rid]
                if rb.phase != "idle" and rb.cur_task is not None and rb.service_rem_s <= 0.0 and rb.route_nodes:
                    true_goal = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff
                    if rb.route_nodes[-1] != true_goal and rb.route_idx + 1 >= len(rb.route_nodes):
                        sim._plan_robot(rid, true_goal, t_tick)

            # Resolve +2.5s / +5.0s feasibility collapse labels cleanly
            for rec in pending_checks:
                rid_c = rec["rid"]
                dt = sim.t_s - rec["t0_s"]
                if not rec["chk25"] and dt >= 2.4:
                    rec["chk25"] = True
                    b_n, p_l, i_n = detect_causal_blocked_targets(sim, rid_c)
                    nx = b_n or (sim.robots[rid_c].route_nodes[sim.robots[rid_c].route_idx + 1] if sim.robots[rid_c].route_idx + 1 < len(sim.robots[rid_c].route_nodes) else sim.robots[rid_c].cur_node)
                    ft = extract_causal_feature_dict(sim, rid_c, nx, p_l, i_n)
                    rec["reroute_lost_25"] = 0 if _quick_action_legal_mask(sim, rid_c, b_n, p_l, ft)["REROUTE"] else 1
                if not rec["chk50"] and dt >= 4.9:
                    rec["chk50"] = True
                    b_n, p_l, i_n = detect_causal_blocked_targets(sim, rid_c)
                    nx = b_n or (sim.robots[rid_c].route_nodes[sim.robots[rid_c].route_idx + 1] if sim.robots[rid_c].route_idx + 1 < len(sim.robots[rid_c].route_nodes) else sim.robots[rid_c].cur_node)
                    ft = extract_causal_feature_dict(sim, rid_c, nx, p_l, i_n)
                    rec["reroute_lost_50"] = 0 if _quick_action_legal_mask(sim, rid_c, b_n, p_l, ft)["REROUTE"] else 1
                    samples.append(rec)
            pending_checks = [r for r in pending_checks if not r["chk50"]]

            for rid in sim.robot_ids:
                rb = sim.robots[rid]
                if rb.phase == "idle" or rb.cur_task is None or rb.service_rem_s > 0.0 or not rb.route_nodes:
                    continue
                tracker.notify_motion_progress(rid, float(sim.remaining_route_dist_m(rb)))
                if (sim.t_s - sim._last_recovery_t_s.get(rid, -999.0)) < sim.rec_cfg.recovery_cooldown_s:
                    continue
                blk_nd, peers, intr_near = detect_causal_blocked_targets(sim, rid)
                if blk_nd is None or not (peers or intr_near):
                    continue
                feats = extract_causal_feature_dict(sim, rid, blk_nd, peers, intr_near)
                win = compute_action_recovery_windows(sim, rid, blk_nd, peers, feats, tracker)
                legal_now = _quick_action_legal_mask(sim, rid, blk_nd, peers, feats)

                # Measure true KEEP regret on bounded sample (up to 6 per episode) cleanly
                keep_regret = None
                if sampled_cf_cnt < 6 and legal_now["REROUTE"] and (feats["cone_conflicts_15s"] >= 2.0 or sim._stall_ticks.get(rid, 0) >= 6):
                    sampled_cf_cnt += 1
                    bs = (sd * 1000003 + sim.micro_step * 97 + sampled_cf_cnt * 13) & 0x7FFFFFFF
                    out_k = rollout_action_outcome(sim, rid, "KEEP", blk_nd, peers, rollout_s=30.0, causal_mode=True, n_mc=1, branch_base_seed=bs)
                    out_s = rollout_action_outcome(sim, rid, "SHIFT", blk_nd, peers, rollout_s=30.0, causal_mode=True, n_mc=1, branch_base_seed=bs) if legal_now["SHIFT"] else None
                    out_r = rollout_action_outcome(sim, rid, "REROUTE", blk_nd, peers, rollout_s=30.0, causal_mode=True, n_mc=1, branch_base_seed=bs)
                    out_c = rollout_action_outcome(sim, rid, "COOPERATE", blk_nd, peers, rollout_s=30.0, causal_mode=True, n_mc=1, branch_base_seed=bs) if legal_now["COOPERATE"] else None
                    safe_alts = [x.cost for x in (out_s, out_r, out_c) if x is not None and x.safe]
                    if out_k.safe and safe_alts:
                        keep_regret = round(out_k.cost - min(safe_alts), 3)

                if legal_now["REROUTE"] and len(pending_checks) < 25:
                    pending_checks.append({
                        "episode_id": ep_id, "scenario": sc, "seed": sd, "het": het_flag,
                        "rid": rid, "t0_s": sim.t_s,
                        "f0_local_risk": (1.35 - feats["ego_v"]) + 0.35 * feats["stall_s"] + 0.5 / max(0.3, feats["vis_intr_min_dist"]),
                        "w_k_reroute_s": win["w_k_reroute_s"],
                        "w_k_keep_s": win["w_k_keep_s"],
                        "n_legal_non_keep": win["n_legal_non_keep"],
                        "pdg_in_wait_cycle": win["pdg_in_wait_cycle"],
                        "consec_keep_no_progress": win["consec_keep_no_progress"],
                        "keep_regret_vs_best": keep_regret,
                        "chk25": False, "chk50": False,
                        "reroute_lost_25": 0, "reroute_lost_50": 0,
                    })

                # Behavior mix: allow KEEP ~40%, else REROUTE/COOPERATE
                act_taken = "KEEP" if (sd + int(sim.t_s)) % 5 in (0, 1) else ("REROUTE" if legal_now["REROUTE"] else "COOPERATE")
                if not apply_legal_recovery_action(sim, rid, act_taken, blk_nd, peers, t_tick):
                    apply_legal_recovery_action(sim, rid, "KEEP", blk_nd, peers, t_tick)
                    act_taken = "KEEP"
                tracker.record_decision(rid, act_taken, float(feats["rem_dist_m"]), int(win["n_legal_non_keep"]))

        if sim.step(ctrl, controller_name="task2_probe"):
            break
        if het_flag:
            for r in sim.robot_ids:
                sim.robots[r].speed_factor = sim._het_speed_mult[r]
    return samples


def main() -> None:
    CARL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    print("=== [Task 2] Validating Action-Dependent Recoverable Window W_k(a) & PDG 2.0 ===", flush=True)
    jobs = [
        (sc, sd, het)
        for sc in ("Map_A_HeavyPert", "Occluded_Jct_PertIntr", "MovingAI_Room_24x24")
        for sd in (6001, 6002, 6003)
        for het in (False, True)
    ]
    rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=12) as pool:
        for res in as_completed([pool.submit(_task2_window_probe_worker, j) for j in jobs]):
            rows.extend(res.result())

    # Strictly episode-clustered AUROC evaluating whether W_k(REROUTE) & PDG predict UPCOMING feasibility loss
    by_ep: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_ep.setdefault(r["episode_id"], []).append(r)

    ep_auroc_f0_25, ep_auroc_wk_25 = [], []
    ep_auroc_f0_50, ep_auroc_wk_50 = [], []
    reg_high_keep_loss, reg_low_keep_loss = [], []
    for ep_id, evs in by_ep.items():
        y25 = [e["reroute_lost_25"] for e in evs]
        y50 = [e["reroute_lost_50"] for e in evs]
        s_f0 = [e["f0_local_risk"] for e in evs]
        s_wk = [-e["w_k_reroute_s"] + 0.5 * e["pdg_in_wait_cycle"] - 0.3 * e["n_legal_non_keep"] for e in evs]
        if len(set(y25)) >= 2:
            ep_auroc_f0_25.append(float(roc_auc_score(y25, s_f0)))
            ep_auroc_wk_25.append(float(roc_auc_score(y25, s_wk)))
        if len(set(y50)) >= 2:
            ep_auroc_f0_50.append(float(roc_auc_score(y50, s_f0)))
            ep_auroc_wk_50.append(float(roc_auc_score(y50, s_wk)))
        for e in evs:
            if e["keep_regret_vs_best"] is not None:
                if e["w_k_keep_s"] < 1.5 or e["consec_keep_no_progress"] >= 1.0:
                    reg_high_keep_loss.append(float(e["keep_regret_vs_best"]))
                else:
                    reg_low_keep_loss.append(float(e["keep_regret_vs_best"]))

    def _mci(vs: list[float]) -> dict[str, Any]:
        if not vs:
            return {"mean": 0.0, "ci95": [0.0, 0.0], "n": 0}
        arr = np.asarray(vs, dtype=float)
        rng = np.random.default_rng(77)
        boots = sorted(float(np.mean(arr[rng.integers(0, len(arr), size=len(arr))])) for _ in range(1000))
        return {"mean": round(float(np.mean(arr)), 4), "ci95": [round(boots[25], 4), round(boots[975], 4)], "n": len(vs)}

    payload = {
        "wall_s": round(time.perf_counter() - t0, 2),
        "total_samples": len(rows),
        "total_episodes": len(by_ep),
        "predict_reroute_collapse_2_5s": {"f0_local": _mci(ep_auroc_f0_25), "action_wk_pdg": _mci(ep_auroc_wk_25)},
        "predict_reroute_collapse_5_0s": {"f0_local": _mci(ep_auroc_f0_50), "action_wk_pdg": _mci(ep_auroc_wk_50)},
        "keep_counterfactual_regret_by_window": {
            "narrow_or_stalled_keep_window_mean_regret": _mci(reg_high_keep_loss),
            "wide_keep_window_mean_regret": _mci(reg_low_keep_loss),
        },
    }
    (CARL_OUT_DIR / "action_recovery_window_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 2: Action-Dependent Recoverable Window $W_k(a)$ & PDG 2.0 Validation",
        "",
        f"> 非同义反复独立验证（回合聚类）：样本 `{len(rows)}` 条 / 独立回合 `{len(by_ep)}` 局 · 含同构/异构对比 · 耗时 `{payload['wall_s']:.1f} s`",
        "",
        "## 一、独立预测未来动作可行性消失（`REROUTE` 于 `+2.5s / +5.0s` 失效）",
        "| 预测视野 | 局部运动基线 `AUROC(F0)` | 动作窗口 + `PDG` `AUROC` (95% CI, 回合数) |",
        "|---|---:|---|",
        f"| `+2.5 s` | {payload['predict_reroute_collapse_2_5s']['f0_local']['mean']:.3f} | **{payload['predict_reroute_collapse_2_5s']['action_wk_pdg']['mean']:.3f}** (`{payload['predict_reroute_collapse_2_5s']['action_wk_pdg']['ci95']}`, n={payload['predict_reroute_collapse_2_5s']['action_wk_pdg']['n']}) |",
        f"| `+5.0 s` | {payload['predict_reroute_collapse_5_0s']['f0_local']['mean']:.3f} | **{payload['predict_reroute_collapse_5_0s']['action_wk_pdg']['mean']:.3f}** (`{payload['predict_reroute_collapse_5_0s']['action_wk_pdg']['ci95']}`, n={payload['predict_reroute_collapse_5_0s']['action_wk_pdg']['n']}) |",
        "",
        "## 二、`KEEP` 反事实决策遗憾随动作窗口收窄的变化",
        f"- 窄恢复窗 / 连续无进展 `KEEP`（$W_k(\\text{{KEEP}}) < 1.5\\text{{ s}}$ 或连续原地 `KEEP`）平均遗憾: **`{payload['keep_counterfactual_regret_by_window']['narrow_or_stalled_keep_window_mean_regret']['mean']:.2f}`** (n={payload['keep_counterfactual_regret_by_window']['narrow_or_stalled_keep_window_mean_regret']['n']})",
        f"- 宽裕窗口 `KEEP` 平均遗憾: **`{payload['keep_counterfactual_regret_by_window']['wide_keep_window_mean_regret']['mean']:.2f}`** (n={payload['keep_counterfactual_regret_by_window']['wide_keep_window_mean_regret']['n']})",
    ]
    (CARL_OUT_DIR / "action_recovery_window_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 2 report -> {CARL_OUT_DIR / 'action_recovery_window_report.md'}", flush=True)


if __name__ == "__main__":
    main()
