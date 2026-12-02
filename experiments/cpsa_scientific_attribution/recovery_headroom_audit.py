"""Task 5: Spatiotemporal Blockage Propagation (`H1`) & Recovery Decision Headroom (`H2`).

Conditional on Task 4 (`Gate N`), evaluates strictly over DEV seeds `[6001, 6002, 6003]`
with ZERO new RL training and 100% isolation of blind seeds `8001-8010`:
  - H1: Compares `F_local` vs `F_prop` (reservation dependency cone + detour slack) in
    out-of-sample (Leave-One-Seed-Out) prediction of downstream stall cascade & recovery gain.
  - H2: Evaluates `{KEEP, SHIFT, REORDER, REROUTE, COOPERATE}` cleanly while protecting
    irreversible conflict-zone occupancy across:
      (a) Matched-snapshot Common-Random-Number (CRN) multi-horizon rollouts (`+30 s`, `+60 s`),
      (b) Full-episode closed-loop sequential comparison of strong deterministic baselines
          (`Keep_Only`, `Always_REROUTE`, `P3_1_Default`, `Strong_Det_Hierarchy`),
          an out-of-sample `LOO_Prop_Selector`, and a full-episode `CRN_Lookahead_Policy`.

Usage:
    python -B -m experiments.cpsa_scientific_attribution.recovery_headroom_audit
"""

from __future__ import annotations

import copy
import json
import math
import pathlib
import random
import sys
import time
from typing import Any

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.reservation import Interval
from amr_sched.rust_reservation import RustReservationTable
from experiments.cpsa_physical_migration.p3_1_recovery_executor import (
    P3_1Config,
    P3_1_PhysicalRecoverySim,
)
from experiments.cpsa_scientific_attribution.foundation_manifest import (
    DEV_SEEDS,
    OUT_DIR,
    assert_seeds_isolated,
)
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO
from experiments.res_guided_avoidance.metric_world import (
    MetricMap,
    RobotContinuousState,
    build_grid_metric_map,
    build_occluded_junction_map,
    build_workshop_metric_map,
)
from experiments.stp_research_reset.audit_env import ExecutionAuditSim, PlannedPath, _reserve_exact_span
from experiments.stp_research_reset.upper_planners import plan_kinodynamic_spacetime_astar

ACTIONS: tuple[str, ...] = ("KEEP", "SHIFT", "REORDER", "REROUTE", "COOPERATE")


def clone_p31_snapshot(sim: P3_1_PhysicalRecoverySim) -> P3_1_PhysicalRecoverySim:
    """Exact bit-consistent clone preserving `MetricWorld`, `P3_1`, polyline, stall, hazard, and CRN RNG state."""
    # Reuse base MultiRobotUnicycleSim.clone_snapshot() so np.random.Generator & delayed buffers copy intact
    base_cl = super(ExecutionAuditSim, sim).clone_snapshot()
    cl = P3_1_PhysicalRecoverySim.__new__(P3_1_PhysicalRecoverySim)
    cl.__dict__.update(base_cl.__dict__)

    # Configuration & immutable geometry references
    cl.p3_cfg = sim.p3_cfg
    cl.rec_cfg = sim.rec_cfg
    cl._centerlines = sim._centerlines
    cl._node_to_spur = sim._node_to_spur
    cl._spur_nodes = sim._spur_nodes
    cl._spur_junction = sim._spur_junction
    cl.upper_mode = sim.upper_mode
    cl._sub_tick_div = sim._sub_tick_div
    cl.fixed_buffer_s = sim.fixed_buffer_s
    cl.custom_plan_fn = sim.custom_plan_fn
    cl.record_telemetry = False

    # ExecutionAuditSim & UnifiedCPSAPhysicalSim runtime state
    cl._poly_cache = {k: (list(v[0]), list(v[1]), v[2]) for k, v in sim._poly_cache.items()}
    cl._last_drift_replan_tick = dict(sim._last_drift_replan_tick)
    cl.drift_absorbed_count = sim.drift_absorbed_count
    cl.spur_gate_holds = sim.spur_gate_holds
    cl.safe_hold_fallbacks = sim.safe_hold_fallbacks
    cl._progress_anchor = dict(sim._progress_anchor)
    cl._stall_ticks = dict(sim._stall_ticks)
    cl._last_recovery_t_s = dict(sim._last_recovery_t_s)
    cl._yield_until_s = dict(sim._yield_until_s)
    cl._hazard_edges_until = dict(sim._hazard_edges_until)
    cl.l2_local_repairs = sim.l2_local_repairs
    cl.l3_coop_sidesteps = sim.l3_coop_sidesteps
    cl.physical_blocked_reports = sim.physical_blocked_reports
    cl.total_stalled_micro_steps = sim.total_stalled_micro_steps
    cl.plan_recovery_ms = []
    cl._route_times_sec = copy.deepcopy(sim._route_times_sec)
    cl._active_buf_s = dict(sim._active_buf_s)
    cl._phys_locks = dict(sim._phys_locks)
    cl._sub_phys_locks = dict(sim._sub_phys_locks)
    cl._active_pts = {k: list(v) for k, v in sim._active_pts.items()}
    cl._active_leg_plans = {
        rid: (sn, st, PlannedPath(list(pl.nodes), list(pl.arrival_steps), pl.wait_steps), bt)
        for rid, (sn, st, pl, bt) in sim._active_leg_plans.items()
    }
    cl._leg_seq = sim._leg_seq
    cl.active_legs = {}
    cl.closed_legs = []
    cl.eta_drift_replans = sim.eta_drift_replans
    cl.init_plan_failures = sim.init_plan_failures
    cl.row_pause_steps_total = sim.row_pause_steps_total
    cl.row_gate_events = sim.row_gate_events
    cl.shield_wall_events = sim.shield_wall_events
    cl.shield_peer_events = sim.shield_peer_events
    cl.shield_intr_events = sim.shield_intr_events
    cl.shield_other_events = sim.shield_other_events
    cl.spillover_peer_waits = sim.spillover_peer_waits
    cl.spillover_peer_replans = sim.spillover_peer_replans
    cl._recent_late_nodes = dict(sim._recent_late_nodes)
    cl._step_row_blocked = set(sim._step_row_blocked)
    cl._next_replan_reason_drift = set(sim._next_replan_reason_drift)
    cl._plan_wall_ms_samples = []

    # Rebuild active reservation tables & traffic field deterministically
    cl.res_table = RustReservationTable.fast()
    cl._sub_res_table = RustReservationTable.fast()
    cl.field = cl.planner.create_field()
    div = cl._sub_tick_div
    plan_rt = cl._sub_res_table if div > 1 else cl.res_table
    for rid_a, pts in cl._active_pts.items():
        if pts:
            cl.planner.reserve_step_points_indexed(plan_rt, rid_a, pts, park_until=None)
            cl.field.add_agv_path(rid_a, pts)
    locks = cl._sub_phys_locks if div > 1 else cl._phys_locks
    for rid_l, (nd_l, t0_l, t1_l) in locks.items():
        plan_rt.reserve_node(nd_l, Interval(t0_l, t1_l), rid_l)
    return cl


def extract_anomaly_features(sim: P3_1_PhysicalRecoverySim, rid: str, blk_nd: str, peers: list[str], intr_near: bool) -> dict[str, Any]:
    """Extract matched `F_local` (ego only) vs `F_prop` (reservation cone propagation) features."""
    rb = sim.robots[rid]
    n_blk = sim.mmap.network.node(blk_nd)
    d_blk = float(math.hypot(n_blk.x - rb.x, n_blk.y - rb.y))
    rem_m = float(sim.remaining_route_dist_m(rb))
    stall_s = float(sim._stall_ticks.get(rid, 0)) * DT_MICRO
    in_bay = 1.0 if rb.cur_node in sim._node_to_spur else 0.0
    loaded = 1.0 if rb.phase == "to_dropoff" else 0.0

    # F_prop: query active reservation cone on blk_nd and current ego corridor over next 30s
    plan_rt = sim.active_res_table
    div = sim._sub_tick_div
    now_sub = int(sim.macro_tick) * div
    cone_30 = Interval(now_sub, now_sub + max(2, int(round(30.0 / sim.plan_dt_s))))
    cone_15 = Interval(now_sub, now_sub + max(2, int(round(15.0 / sim.plan_dt_s))))

    upstream_corridor = tuple(rb.route_nodes[rb.route_idx : rb.route_idx + 4]) if rb.route_nodes else (rb.cur_node,)
    affected_peers_30: set[str] = set()
    conflicts_15 = 0
    for cnd in upstream_corridor:
        owners15 = [o for o in plan_rt.node_conflicts(cnd, cone_15, exclude_agv=rid) if o != "__HAZARD__"]
        owners30 = [o for o in plan_rt.node_conflicts(cnd, cone_30, exclude_agv=rid) if o != "__HAZARD__"]
        conflicts_15 += len(owners15)
        affected_peers_30.update(owners30)

    # Check if blocked edge has an alternative detour right now via dry-run hazard reserve (no mutation)
    detour_slack = 0.0
    alt_exists = 0.0
    if sim.mmap.network.has_edge(rb.cur_node, blk_nd) and rb.cur_task is not None:
        goal = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff
        deg_cur = len(sim.mmap.network.out_edges(rb.cur_node))
        # Quick heuristic connectivity check across non-blocked out_edges
        alt_edges = [e for e in sim.mmap.network.out_edges(rb.cur_node) if e.dst != blk_nd]
        if alt_edges and deg_cur >= 2:
            alt_exists = 1.0
            detour_slack = float(sum(1 for pid in peers if sim.robots[pid].phase == "to_dropoff"))
    peer_loaded_ratio = (
        float(sum(1 for pid in peers if sim.robots[pid].phase == "to_dropoff")) / max(1.0, float(len(peers)))
    )

    f_local = [rb.v, stall_s, d_blk, 1.0 if intr_near else 0.0, float(len(peers)), rem_m]
    f_prop = f_local + [
        float(conflicts_15),
        float(len(affected_peers_30)),
        alt_exists,
        in_bay,
        loaded,
        peer_loaded_ratio,
    ]
    return {
        "f_local": f_local,
        "f_prop": f_prop,
        "alt_exists": bool(alt_exists > 0.5),
        "n_affected_peers_30": len(affected_peers_30),
        "conflicts_15": conflicts_15,
        "in_bay": bool(in_bay > 0.5),
    }


def apply_legal_recovery_action(
    sim: P3_1_PhysicalRecoverySim,
    rid: str,
    action: str,
    blk_nd: str,
    peers: list[str],
    t_tick: int,
) -> bool:
    """Apply a legal recovery action while strictly respecting safety & commitment locks."""
    rb = sim.robots[rid]
    if rb.cur_task is None or rb.service_rem_s > 0.0:
        return False
    goal = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff

    if action == "KEEP":
        sim._last_recovery_t_s[rid] = sim.t_s
        return True

    if action == "SHIFT":
        # Try clean conflict-free forward reservation shift (+2.6s or +5.2s)
        for sh_s in (sim.mmap.macro_step_s, 2.0 * sim.mmap.macro_step_s):
            if sim._try_slack_absorb_drift(rid, sh_s):
                sim._stall_ticks[rid] = 0
                sim._last_recovery_t_s[rid] = sim.t_s
                return True
        return False

    if action == "REORDER":
        # Local uncommitted order swap: yield ego 1 macro-tick ONLY if peer is uncommitted / non-bay conflict
        if not peers:
            return False
        pid = peers[0]
        prb = sim.robots[pid]
        if prb.cur_node in sim._node_to_spur or rb.cur_node in sim._node_to_spur:
            # Never break spur mutual-exclusion commitment
            return False
        # Shift lower-priority agent's reservation by +1 macro_step so higher-priority crosses first
        sim._try_slack_absorb_drift(rid, 2.0 * sim.mmap.macro_step_s)
        sim._yield_until_s[rid] = sim.t_s + 2.5
        sim._stall_ticks[rid] = 0
        sim._last_recovery_t_s[rid] = sim.t_s
        return True

    if action == "REROUTE":
        return sim._attempt_l2_hazard_reroute(rid, goal, t_tick, blk_nd, peers)

    if action == "COOPERATE":
        return sim._attempt_l3_coop_sidestep(rid, peers, t_tick)

    raise ValueError(f"Unknown action: {action}")


def _crn_rollout_score(
    sim: P3_1_PhysicalRecoverySim,
    rid: str,
    action: str,
    blk_nd: str,
    peers: list[str],
    *,
    rollout_s: float = 40.0,
) -> tuple[float, float, int, bool]:
    """Run exact CRN counterfactual rollout over `rollout_s` seconds."""
    cl = clone_p31_snapshot(sim)
    # Disable autonomous L2/L3 inside short counterfactual branch so we isolate the chosen intervention
    cl.rec_cfg = P3_1Config(
        use_bay_spur_lock=cl.rec_cfg.use_bay_spur_lock,
        rq_force_cap1=cl.rec_cfg.rq_force_cap1,
        dw_force_cap1=cl.rec_cfg.dw_force_cap1,
        enable_l2_local_repair=False,
        enable_l3_coop_recovery=False,
    )
    ok = apply_legal_recovery_action(cl, rid, action, blk_nd, peers, cl.macro_tick)
    if not ok:
        return -1e9, 0.0, 0, False

    base_comp = cl.completed_tasks
    base_col = cl.wall_collisions + cl.peer_collisions + cl.intruder_collisions
    base_stall = cl.total_stalled_micro_steps
    ctrl = cl.build_controller()
    n_micro = int(round(rollout_s / DT_MICRO))
    for _ in range(n_micro):
        # Honor active yield hold cleanly during REORDER
        if cl.step(ctrl, controller_name=f"CF_{action}"):
            break

    d_col = (cl.wall_collisions + cl.peer_collisions + cl.intruder_collisions) - base_col
    d_comp = cl.completed_tasks - base_comp
    d_stall_s = (cl.total_stalled_micro_steps - base_stall) * DT_MICRO
    rem_sum = sum(cl.remaining_route_dist_m(cl.robots[r]) for r in cl.robot_ids)
    # Weighted fleet continuation score (throughput primary + minus stall cascade - remaining distance)
    score = 100.0 * float(d_comp) - 0.5 * float(d_stall_s) - 0.1 * float(rem_sum) - 10000.0 * float(d_col)
    return float(score), float(d_stall_s), int(d_comp), (d_col == 0)


class PolicyRecoverySim(P3_1_PhysicalRecoverySim):
    """Drives triggered anomalies using configurable deterministic or lookahead policy cleanly."""

    def __init__(self, mmap: MetricMap, policy_mode: str, selector_weights: dict[str, np.ndarray] | None = None, **sim_kw: Any) -> None:
        self.policy_mode = policy_mode
        self.selector_weights = selector_weights or {}
        rec_cfg = P3_1Config(
            use_bay_spur_lock=True,
            rq_force_cap1=False,
            dw_force_cap1=True,
            enable_l2_local_repair=False,  # governed explicitly by our hook below
            enable_l3_coop_recovery=False,
        )
        super().__init__(mmap, rec_cfg, **sim_kw)

    def _macro_coordinate(self) -> None:
        t_tick = self.macro_tick
        # Complete L3 sidesteps back to goal cleanly (from P3_1_PhysicalRecoverySim step 0)
        for rid in self.robot_ids:
            rb = self.robots[rid]
            if rb.phase != "idle" and rb.cur_task is not None and rb.service_rem_s <= 0.0 and rb.route_nodes:
                true_goal = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff
                if rb.route_nodes[-1] != true_goal and rb.route_idx + 1 >= len(rb.route_nodes):
                    self._plan_robot(rid, true_goal, t_tick)

        stall_req = int(round(self.rec_cfg.stall_trigger_s / DT_MICRO))
        if self.policy_mode != "Keep_Only":
            for rid in self.robot_ids:
                rb = self.robots[rid]
                if rb.phase == "idle" or rb.cur_task is None or rb.service_rem_s > 0.0:
                    continue
                if self._stall_ticks.get(rid, 0) < stall_req:
                    continue
                if (self.t_s - self._last_recovery_t_s.get(rid, -999.0)) < self.rec_cfg.recovery_cooldown_s:
                    continue
                blk_nd, peers, intr_near = self._detect_local_blocked_targets(rid)
                if blk_nd is None or not (intr_near or peers):
                    continue

                if self.policy_mode == "Always_REROUTE":
                    apply_legal_recovery_action(self, rid, "REROUTE", blk_nd, peers, t_tick)
                elif self.policy_mode == "P3_1_Default":
                    if not apply_legal_recovery_action(self, rid, "REROUTE", blk_nd, peers, t_tick):
                        if not apply_legal_recovery_action(self, rid, "COOPERATE", blk_nd, peers, t_tick):
                            self._last_recovery_t_s[rid] = self.t_s
                elif self.policy_mode == "Strong_Det_Hierarchy":
                    # Deterministic hierarchy grounded in literature (`BTPG/FlexSIPP` order+shift before reroute/cooperate):
                    #   1. Loaded-peer precedence REORDER at non-spur crossings if peer loaded and ego empty,
                    #   2. Non-routing SHIFT if downstream corridor free in +2.6s,
                    #   3. Hazard-aware CPS-A* REROUTE,
                    #   4. Cooperative 1-hop yield COOPERATE.
                    acted = False
                    if (rb.phase == "to_pickup") and any(self.robots[p].phase == "to_dropoff" for p in peers):
                        acted = apply_legal_recovery_action(self, rid, "REORDER", blk_nd, peers, t_tick)
                    if not acted:
                        acted = apply_legal_recovery_action(self, rid, "SHIFT", blk_nd, peers, t_tick)
                    if not acted:
                        acted = apply_legal_recovery_action(self, rid, "REROUTE", blk_nd, peers, t_tick)
                    if not acted:
                        acted = apply_legal_recovery_action(self, rid, "COOPERATE", blk_nd, peers, t_tick)
                    if not acted:
                        self._last_recovery_t_s[rid] = self.t_s
                elif self.policy_mode == "LOO_Prop_Selector":
                    feats = extract_anomaly_features(self, rid, blk_nd, peers, intr_near)
                    x_vec = np.asarray([1.0] + feats["f_prop"], dtype=float)
                    order = sorted(
                        ACTIONS,
                        key=lambda a: float(x_vec @ self.selector_weights[a]) if a in self.selector_weights else -1e6,
                        reverse=True,
                    )
                    for act in order:
                        if apply_legal_recovery_action(self, rid, act, blk_nd, peers, t_tick):
                            break
                    self._last_recovery_t_s[rid] = self.t_s
                elif self.policy_mode == "CRN_Lookahead_Policy":
                    best_act, best_sc = "KEEP", -1e18
                    for act in ACTIONS:
                        sc, _, _, safe = _crn_rollout_score(self, rid, act, blk_nd, peers, rollout_s=40.0)
                        if safe and sc > best_sc:
                            best_sc, best_act = sc, act
                    apply_legal_recovery_action(self, rid, best_act, blk_nd, peers, t_tick)
                    self._last_recovery_t_s[rid] = self.t_s

        # Call UnifiedCPSAPhysicalSim._macro_coordinate directly (skipping P3.1's fixed L2/L3 block)
        super(P3_1_PhysicalRecoverySim, self)._macro_coordinate()


def _mean(xs: list[float]) -> float:
    return float(sum(xs) / max(1, len(xs)))


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    seeds = list(DEV_SEEDS)
    assert_seeds_isolated(seeds)
    t_all = time.perf_counter()

    ma = build_grid_metric_map("Map_A", cell_m=2.6)
    om = build_occluded_junction_map(cell_m=2.6)
    wm = build_workshop_metric_map()

    headroom_suites = [
        ("Map_A_Perturbed", ma, 8, 16, 180.0, dict(disturb_slow_prob=0.18, obs_noise_pos_m=0.08, obs_noise_vel_mps=0.10, reservation_lag_s=0.5, reservation_dropout=0.10)),
        ("Occluded_Jct_Intr", om, 6, 12, 180.0, dict(n_intruders=2, occluded_los=True)),
        ("Workshop_Clean", wm, 8, 16, 300.0, {}),
    ]

    # ------------------------------------------------------------------
    # Step 1: Collect Snapshot Counterfactuals for H1 & Single-Decision H2
    # ------------------------------------------------------------------
    print("=== [Task 5.1] Collecting CRN Multi-Horizon Counterfactuals (H1 & H2) ===", flush=True)
    cf_events: list[dict[str, Any]] = []
    for sc, mp, nr, nt, hz, ekw in headroom_suites:
        for sd in seeds:
            sim = P3_1_PhysicalRecoverySim(mp, P3_1Config(), n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
            ctrl = sim.build_controller()
            sim.reset()
            captured = 0
            stall_req = int(round(sim.rec_cfg.stall_trigger_s / DT_MICRO))
            micro_step = 0
            while sim.t_s < hz:
                if sim.step(ctrl, controller_name="Capture"):
                    break
                micro_step += 1
                if micro_step % 4 != 0:
                    continue
                for rid in sim.robot_ids:
                    rb = sim.robots[rid]
                    if rb.phase != "idle" and rb.cur_task is not None and rb.service_rem_s <= 0.0 and sim._stall_ticks.get(rid, 0) == stall_req:
                        blk_nd, peers, intr_near = sim._detect_local_blocked_targets(rid)
                        if blk_nd is not None and (intr_near or peers):
                            feats = extract_anomaly_features(sim, rid, blk_nd, peers, intr_near)
                            outcomes30 = {}
                            outcomes60 = {}
                            for act in ACTIONS:
                                s30, st30, c30, ok30 = _crn_rollout_score(sim, rid, act, blk_nd, peers, rollout_s=30.0)
                                s60, st60, c60, ok60 = _crn_rollout_score(sim, rid, act, blk_nd, peers, rollout_s=60.0)
                                outcomes30[act] = {"score": round(s30, 3), "stall_s": round(st30, 1), "comp": c30, "safe": ok30}
                                outcomes60[act] = {"score": round(s60, 3), "stall_s": round(st60, 1), "comp": c60, "safe": ok60}
                            cf_events.append({
                                "scenario": sc,
                                "seed": sd,
                                "t_s": round(sim.t_s, 2),
                                "rid": rid,
                                **feats,
                                "r30": outcomes30,
                                "r60": outcomes60,
                            })
                            captured += 1
                            if captured >= 8:
                                break
                if captured >= 8:
                    break
        print(f"  Captured {sum(1 for e in cf_events if e['scenario'] == sc)} counterfactual anomaly snapshots on {sc}", flush=True)

    # ------------------------------------------------------------------
    # Step 2: H1 Prediction Audit (LOO seed split on `F_local` vs `F_prop`)
    # ------------------------------------------------------------------
    def _eval_h1_regression(feat_key: str) -> dict[str, float]:
        preds, trues = [], []
        for hold_sd in seeds:
            tr = [e for e in cf_events if e["seed"] != hold_sd and e["r60"]["KEEP"]["safe"]]
            te = [e for e in cf_events if e["seed"] == hold_sd and e["r60"]["KEEP"]["safe"]]
            if len(tr) < 5 or not te:
                continue
            X_tr = np.asarray([[1.0] + e[feat_key] for e in tr], dtype=float)
            y_tr = np.asarray([e["r60"]["KEEP"]["stall_s"] for e in tr], dtype=float)
            reg = np.eye(X_tr.shape[1]) * 1.0
            reg[0, 0] = 0.0
            w = np.linalg.solve(X_tr.T @ X_tr + reg, X_tr.T @ y_tr)
            X_te = np.asarray([[1.0] + e[feat_key] for e in te], dtype=float)
            y_hat = X_te @ w
            preds.extend(y_hat.tolist())
            trues.extend([e["r60"]["KEEP"]["stall_s"] for e in te])
        if not trues:
            return {"mae_s": 0.0, "r2": 0.0, "n": 0}
        p_arr, t_arr = np.asarray(preds), np.asarray(trues)
        mae = float(np.mean(np.abs(p_arr - t_arr)))
        denom = float(np.sum((t_arr - np.mean(t_arr)) ** 2))
        r2 = 1.0 - float(np.sum((t_arr - p_arr) ** 2)) / max(1e-6, denom)
        return {"mae_s": round(mae, 2), "r2": round(r2, 4), "n": len(trues)}

    h1_local = _eval_h1_regression("f_local")
    h1_prop = _eval_h1_regression("f_prop")

    # Fit per-seed LOO linear weights on +60s normalized value for `LOO_Prop_Selector`
    loo_weights: dict[int, dict[str, np.ndarray]] = {}
    for hold_sd in seeds:
        tr = [e for e in cf_events if e["seed"] != hold_sd]
        w_map: dict[str, np.ndarray] = {}
        for act in ACTIONS:
            rows_a = [e for e in tr if e["r60"][act]["safe"] and e["r60"][act]["score"] > -1e8]
            if len(rows_a) >= 4:
                X = np.asarray([[1.0] + e["f_prop"] for e in rows_a], dtype=float)
                y = np.asarray([e["r60"][act]["score"] - e["r60"]["KEEP"]["score"] for e in rows_a], dtype=float)
                reg = np.eye(X.shape[1]) * 2.0
                reg[0, 0] = 0.0
                w_map[act] = np.linalg.solve(X.T @ X + reg, X.T @ y)
        loo_weights[hold_sd] = w_map

    # Single-snapshot action win-rate summary (+60s)
    action_wins = {a: 0 for a in ACTIONS}
    gaps_vs_keep, gaps_vs_p31 = [], []
    for e in cf_events:
        valid = {a: v["score"] for a, v in e["r60"].items() if v["safe"] and v["score"] > -1e8}
        if not valid:
            continue
        best_a = max(valid, key=lambda k: valid[k])
        action_wins[best_a] += 1
        gaps_vs_keep.append(valid[best_a] - valid.get("KEEP", valid[best_a]))
        p31_sc = valid["REROUTE"] if "REROUTE" in valid else valid.get("COOPERATE", valid.get("KEEP", valid[best_a]))
        gaps_vs_p31.append(valid[best_a] - p31_sc)

    # ------------------------------------------------------------------
    # Step 3: H2 Full-Episode Closed-Loop Policy Ladder
    # ------------------------------------------------------------------
    print("=== [Task 5.2] Sequential Multi-Decision Policy Audit (Closed-Loop `Keep` -> `CRN_Lookahead`) ===", flush=True)
    policies = (
        "Keep_Only",
        "Always_REROUTE",
        "P3_1_Default",
        "Strong_Det_Hierarchy",
        "LOO_Prop_Selector",
        "CRN_Lookahead_Policy",
    )
    seq_raw: list[dict[str, Any]] = []
    seq_agg: list[dict[str, Any]] = []
    for sc, mp, nr, nt, hz, ekw in headroom_suites:
        for pol in policies:
            ep_rows = []
            for sd in seeds:
                w = loo_weights[sd] if pol == "LOO_Prop_Selector" else None
                sim = PolicyRecoverySim(mp, pol, selector_weights=w, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
                res = sim.run_episode(sim.build_controller(), controller_name=pol)
                ep_rows.append({
                    "scenario": sc,
                    "policy": pol,
                    "seed": sd,
                    "completed": int(res.completed_tasks),
                    "total_tasks": int(res.n_tasks),
                    "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
                    "wait_ratio": float(res.wait_ratio),
                    "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
                    "zero_col": bool(res.zero_collisions),
                })
            seq_raw.extend(ep_rows)
            ag = {
                "scenario": sc,
                "policy": pol,
                "comp_avg": round(_mean([r["completed"] for r in ep_rows]), 2),
                "total_tasks": ep_rows[0]["total_tasks"],
                "comp_rate": round(_mean([r["comp_rate"] for r in ep_rows]), 4),
                "wait_avg": round(_mean([r["wait_ratio"] for r in ep_rows]), 3),
                "stalled_s_avg": round(_mean([r["stalled_s"] for r in ep_rows]), 1),
                "zero_col": f"{sum(1 for r in ep_rows if r['zero_col'])}/{len(ep_rows)}",
            }
            seq_agg.append(ag)
            print(
                f"  [{sc:18s} | {pol:20s}] Comp={ag['comp_avg']:5.2f}/{ag['total_tasks']} ({100*ag['comp_rate']:4.1f}%) "
                f"Wait={ag['wait_avg']:.3f} Stall={ag['stalled_s_avg']:5.1f}s Safe={ag['zero_col']}",
                flush=True,
            )

    # Aggregate overall full-sample completion rate per sequential policy (for Gate H / RL check)
    overall_by_pol = {
        pol: round(_mean([r["comp_rate"] for r in seq_raw if r["policy"] == pol]), 4)
        for pol in policies
    }
    best_det = max(overall_by_pol[p] for p in ("Keep_Only", "Always_REROUTE", "P3_1_Default", "Strong_Det_Hierarchy"))
    loo_rel_gain = (overall_by_pol["LOO_Prop_Selector"] - best_det) / max(1e-6, best_det)
    lookahead_rel_gain = (overall_by_pol["CRN_Lookahead_Policy"] - best_det) / max(1e-6, best_det)

    payload = {
        "wall_s": round(time.perf_counter() - t_all, 2),
        "n_snapshots": len(cf_events),
        "h1_prediction": {"f_local": h1_local, "f_prop": h1_prop},
        "snapshot_60s_action_wins": action_wins,
        "snapshot_mean_score_gap_vs_keep": round(_mean(gaps_vs_keep), 2),
        "snapshot_mean_score_gap_vs_p31": round(_mean(gaps_vs_p31), 2),
        "sequential_agg": seq_agg,
        "sequential_raw": seq_raw,
        "overall_comp_rate_by_policy": overall_by_pol,
        "best_deterministic_comp_rate": round(best_det, 4),
        "loo_selector_rel_gain_pct": round(100.0 * loo_rel_gain, 2),
        "crn_lookahead_rel_gain_pct": round(100.0 * lookahead_rel_gain, 2),
        "all_zero_col": all(r["zero_col"] for r in seq_raw),
    }
    (OUT_DIR / "recovery_decision_headroom_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 5: 阻塞传播价值 (`H1`) 与反事实恢复决策空间 (`H2`) 审计报告",
        "",
        f"> 总耗时: `{payload['wall_s']:.2f} s` · 样本快照数: `{len(cf_events)}` · 全零碰撞: `{payload['all_zero_col']}`（ZERO RL 训练，严禁将短视 Oracle 当全局最优上界）。",
        "",
        "## 一、H1 假设检验：局部状态 vs 预约依赖传播特征 (`Leave-One-Seed-Out` 未来 `+60s` 级联停滞预测)",
        f"- **`F_local`** (仅局部状态): `MAE = {h1_local['mae_s']:.2f} s`, `R^2 = {h1_local['r2']:.4f}` (`n={h1_local['n']}`)",
        f"- **`F_prop`** (+预约冲突锥传播特征): `MAE = {h1_prop['mae_s']:.2f} s`, `R^2 = {h1_prop['r2']:.4f}` (`n={h1_prop['n']}`)",
        "",
        "## 二、H2(a) 匹配快照 CRN 多动作赢率 (`KEEP / SHIFT / REORDER / REROUTE / COOPERATE` @ `+60s`)",
        f"- 各合法动作获胜次数: `{action_wins}` | 均分提升 vs `KEEP` = `{payload['snapshot_mean_score_gap_vs_keep']:.2f}` | vs 固定 `P3.1` = `{payload['snapshot_mean_score_gap_vs_p31']:.2f}`",
        "",
        "## 三、H2(b) 全回合多决策顺序闭环基线 vs 学习代理与前瞻上限",
        "| 场景 | 策略 | 均完工 (完工率) | WaitRatio | StallS (s) | ZeroCol |",
        "|---|---|---:|---:|---:|:---:|",
    ]
    for ag in seq_agg:
        md.append(
            f"| `{ag['scenario']}` | `{ag['policy']}` | {ag['comp_avg']:.2f}/{ag['total_tasks']} ({100*ag['comp_rate']:.1f}%) | "
            f"{ag['wait_avg']:.3f} | {ag['stalled_s_avg']:.1f} | `{ag['zero_col']}` |"
        )
    md.extend([
        "",
        "## 四、全样本 Gate H / Gate B 量化判断",
        f"- 各闭环策略总完工率: `{overall_by_pol}`",
        f"- 最强确定性基线完工率: **`{100*best_det:.2f}%`**",
        f"- `LOO_Prop_Selector`（样本外线性代理）相对最强确定性基线增益: **`{payload['loo_selector_rel_gain_pct']:+.2f}%`**",
        f"- `CRN_Lookahead_Policy`（闭环实时 `+40s` 前瞻）相对最强确定性基线增益: **`{payload['crn_lookahead_rel_gain_pct']:+.2f}%`**",
    ])
    (OUT_DIR / "recovery_decision_headroom_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 5 headroom report -> {OUT_DIR / 'recovery_decision_headroom_report.md'}", flush=True)


if __name__ == "__main__":
    main()
