"""Task 2 (`IF-EA-CPSIPP-PREBLIND-CLOSURE-01`): Formal EA-CPSIPP Attribution, Theory & Literature SoK.

1. Evaluates a unified 9-arm comparison under invariant safety and exogenous trajectories:
   - `C0_CAStar`, `C1_CPSAStar_L1T1`, `S0_Orig_SIPP`, `H0_StaticLTM_SIPP`,
     `H2_TV_SIPP_Single`, `H3_TV_SIPP_Pareto` (with `exact_wait_dom=True`),
     `H4_EA_CPSIPP_Full` (raw ExecDensityField), `H4b_FilteredExec` (intruder + persistent stall >=1.5s),
     and `H4b_NoCone` (PartialCone ablation).
2. Directly tests why `H3` beat raw `H4` under delayed coupled uncertainty `U5_Coupled` (raw instantaneous
   `v < 0.20` feedback double-counts planned waits & amplifies stale `0.8s` detours vs filtered `H4b`).
3. Grounds theoretical limits cleanly (wait-cost Pareto dominance, turn-penalty approximation caveats,
   no unproved optimality/completeness) against verified local bibliography metadata (`AMR_LITERATURE_DB`).
"""

from __future__ import annotations

from collections import deque
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import math
import os
import pathlib
import sqlite3
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.planners.base import PlannedPath
from amr_sched.reservation import Interval
from experiments.care_unified_cpsa.unseen_statistical_confirmation import build_step6_scenario
from experiments.carl_decision_value.causal_integrity import _paired_stats
from experiments.carl_decision_value.uncertainty_suite import UncertaintySpec
from experiments.carl_decision_value.unseen_topologies import build_scale_a_warehouse_80x60
from experiments.cpsa_adaptive_traffic.ea_cpsipp_attribution import EA_MECH_SPECS, EACPSIPPSim
from experiments.cpsa_adaptive_traffic.native_scale_benchmark import NativeFastScaleSim
from experiments.cpsa_adaptive_traffic.reproducibility_and_safety import build_exogenous_trajectory
from experiments.cpsa_adaptive_traffic.rust_engine import RustAdaptiveContext
from experiments.ea_cpsipp_closure import CLOSURE_OUT_DIR, assert_adaptive_non_blind, get_peak_rss_mb
from experiments.track_r_cpsa.cpsa_pure_runner import (
    enforce_step_mutex_and_sync,
    expand_planned_to_step_positions,
    verify_mapf_trace_safety,
)
from experiments.track_r_cpsa.maps_and_workloads import GridMapSpec, build_official_trc_map, generate_lifelong_requests


CLOSURE_MECHS: dict[str, dict[str, Any]] = {
    "C0_CAStar": {"mode": 0, "L": 0, "T": 0, "beta": 0.0, "gamma": 0.0, "gamma_exec": 0.0, "tv": False, "exec": False, "filtered_exec": False, "k": 1, "pareto": 1, "static_ltm": False, "cone": True, "exact_wait": False},
    "C1_CPSAStar_L1T1": {**EA_MECH_SPECS["C1_CPSAStar_L1T1"], "filtered_exec": False, "exact_wait": False},
    "S0_Orig_SIPP": {**EA_MECH_SPECS["S0_Orig_SIPP"], "filtered_exec": False, "exact_wait": False},
    "H0_StaticLTM_SIPP": {**EA_MECH_SPECS["H0_StaticLTM_SIPP"], "filtered_exec": False, "exact_wait": False},
    "H2_TV_SIPP_Single": {**EA_MECH_SPECS["H2_TV_SIPP_Single"], "filtered_exec": False, "exact_wait": True},
    "H3_TV_SIPP_Pareto": {**EA_MECH_SPECS["H3_TV_SIPP_Pareto"], "filtered_exec": False, "exact_wait": True},
    "H4_EA_CPSIPP_Full": {**EA_MECH_SPECS["H4_EA_CPSIPP_Full"], "filtered_exec": False, "exact_wait": True},
    "H4b_FilteredExec": {"mode": 2, "L": 1, "T": 1, "beta": 0.5, "gamma": 3.0, "gamma_exec": 1.2, "tv": True, "exec": True, "filtered_exec": True, "k": 4, "pareto": 3, "static_ltm": False, "cone": True, "exact_wait": True},
    "H4b_NoCone": {"mode": 2, "L": 1, "T": 1, "beta": 0.5, "gamma": 3.0, "gamma_exec": 1.2, "tv": True, "exec": True, "filtered_exec": True, "k": 4, "pareto": 3, "static_ltm": False, "cone": False, "exact_wait": True},
}


class ClosureAttrSim(NativeFastScaleSim):
    """Extends NativeFastScaleSim with `C0_CAStar`, `H4b_FilteredExec`, and `exact_wait_dom` flags."""

    def __init__(self, mp: Any, mech_name: str, spec: UncertaintySpec, exo: Any, **kw: Any) -> None:
        self._c_spec = dict(CLOSURE_MECHS[mech_name])
        # Temporarily map onto EA_MECH_SPECS during parent __init__
        parent_key = mech_name if mech_name in EA_MECH_SPECS else ("H4_EA_CPSIPP_Full" if self._c_spec["cone"] else "H4_EA_CPSIPP_NoCone")
        super().__init__(mp, parent_key, spec, exo, **kw)
        self.mech_name = mech_name
        self.mspec = dict(self._c_spec)

    def _sync_exec_and_static_weights(self, t_sub: int) -> None:
        assert self._atc_ctx is not None
        if self.mspec["exec"]:
            if self.mspec.get("filtered_exec"):
                # Faster decay (0.78) + persist-filtered (>=1.5s / 6 micro ticks) stall + intruders ONLY
                self._atc_ctx.exec_decay(0.78)
                for rid in self.robot_ids:
                    rb = self.robots[rid]
                    if rb.phase != "idle" and rb.service_rem_s <= 0.0 and self._stall_ticks.get(rid, 0) >= 6:
                        nd = rb.cur_node or self._nearest_node(rb.x, rb.y)
                        self._atc_ctx.exec_add(nd, t_sub, 0.55, horizon_slots=3)
                for intr in self.intruders:
                    ind = self._nearest_node(intr.x, intr.y)
                    self._atc_ctx.exec_add(ind, t_sub, 1.15, horizon_slots=4)
            else:
                super()._sync_exec_and_static_weights(t_sub)
        else:
            super()._sync_exec_and_static_weights(t_sub)

    def _plan_robot(self, rid: str, goal_node: str, t_tick: int) -> bool:
        if self._atc_ctx is None:
            return super()._plan_robot(rid, goal_node, t_tick)
        rb = self.robots[rid]
        start_node = self._nearest_node(rb.x, rb.y)
        rb.cur_node = start_node
        div = self._sub_tick_div
        plan_rt = self.active_res_table
        t_plan_tick = (self.macro_tick * div + int(math.ceil(rb.service_rem_s / self.plan_dt_s - 1e-9))) if (div > 1 and t_tick > self.macro_tick and rb.service_rem_s > 0.0) else (int(t_tick) * div)

        plan_rt.release_all(rid)
        self._atc_ctx.release_agv(rid)
        self.field.remove_agv(rid)
        self._active_pts.pop(rid, None)
        self._active_leg_plans.pop(rid, None)

        lock_len = 2 * div
        iv_lock = Interval(t_plan_tick, t_plan_tick + lock_len)
        plan_rt.reserve_node(start_node, iv_lock, rid)
        self._atc_ctx.reserve_node(start_node, iv_lock, rid)
        if div > 1:
            self._sub_phys_locks[rid] = (start_node, t_plan_tick, t_plan_tick + lock_len)
        else:
            self._phys_locks[rid] = (start_node, t_plan_tick, t_plan_tick + lock_len)

        self._sync_exec_and_static_weights(t_plan_tick)
        goal_stem = self._node_to_spur.get(goal_node)
        delay_candidates = [0, 3 * div, 6 * div] if (self.p3_cfg.use_bay_spur_lock and goal_stem and start_node not in self._spur_nodes[goal_stem] and self._active_spur_occupants(goal_stem, exclude_rid=rid)) else [0, 2 * div, 4 * div]

        pl: PlannedPath | None = None
        dep_used = t_plan_tick
        h_limit = max(self.plan_horizon_ticks * div, t_plan_tick + 180 * div)
        ts0 = time.perf_counter_ns()
        for delay_ticks in delay_candidates:
            dep_t = t_plan_tick + delay_ticks
            pl = self._atc_ctx.plan_leg(
                start_node, goal_node, dep_t, rid, min(h_limit, dep_t + 160 * div),
                mode=int(self.mspec["mode"]), alpha=1.0, beta=float(self.mspec["beta"]),
                gamma_cps=float(self.mspec["gamma"]), gamma_exec=float(self.mspec["gamma_exec"]),
                time_varying=bool(self.mspec["tv"]), use_exec=bool(self.mspec["exec"]),
                multi_dep_k=int(self.mspec["k"]), pareto_labels=int(self.mspec["pareto"]),
                bottleneck_boost=1.25 if self.mspec["tv"] else 1.0,
                goal_park_steps=1, max_expansions=self.max_expansions_b,
                exact_wait_dom=bool(self.mspec.get("exact_wait", False)),
                event_driven_dep=True, adaptive_k=False, deadline_us=0,
            )
            self.replans += 1
            self.plan_calls_total += 1
            self.expansions_total += self._atc_ctx.last_expansions
            if pl is not None and pl.nodes:
                dep_used = dep_t
                break
        self.search_ns_total += time.perf_counter_ns() - ts0

        from experiments.stp_research_reset.audit_env import _reserve_exact_span
        if pl is None or not pl.nodes:
            self.safe_hold_fallbacks += 1
            iv_fb = Interval(t_plan_tick, t_plan_tick + 3 * div)
            plan_rt.reserve_node(start_node, iv_fb, rid)
            self._atc_ctx.reserve_node(start_node, iv_fb, rid)
            rb.route_nodes, rb.route_times, rb.route_idx = [start_node], [t_tick], 0
            rb.last_plan_fail_tick = t_tick
            self._route_times_sec[rid] = [float(t_plan_tick) * self.plan_dt_s]
            self.init_plan_failures += 1
            return False

        pts = _reserve_exact_span(plan_rt, self.mmap, rid, start_node, dep_used, pl, buffer_ticks=0, sub_tick_div=div, park_until=None)
        self._atc_ctx.reserve_step_points_indexed(rid, pts)
        if self.p3_cfg.use_bay_spur_lock and goal_stem is not None and start_node not in self._spur_nodes[goal_stem]:
            r_stem_node = f"R_{goal_stem}"
            enter_t = next((t_s for n_s, t_s in pts if n_s == r_stem_node), None)
            if enter_t is not None:
                arr_end = int(pl.arrival_steps[-1])
                iv_sp = Interval(enter_t, arr_end + int(math.ceil(14.0 / self.plan_dt_s)))
                plan_rt.reserve_node(r_stem_node, iv_sp, rid)
                self._atc_ctx.reserve_node(r_stem_node, iv_sp, rid)
        self.field.add_agv_path(rid, pts)
        self._atc_ctx.add_agv_path(rid, pts, horizon=h_limit)
        self._active_pts[rid] = list(pts)
        self._active_leg_plans[rid] = (start_node, dep_used, pl, 0)
        w_n, w_s = [start_node], [dep_used]
        for nd_id, step_t in zip(pl.nodes, pl.arrival_steps):
            if w_n[-1] != nd_id:
                w_n.append(nd_id)
                w_s.append(int(step_t))
        sec_e = [float(tk) * self.plan_dt_s for tk in w_s]
        rb.route_nodes, rb.route_times, rb.route_idx = w_n, [int(math.ceil(s / self.mmap.macro_step_s - 1e-9)) for s in sec_e], 0
        rb.prev_rem_dist_m = self.remaining_route_dist_m(rb)
        self._route_times_sec[rid] = sec_e
        self._poly_cache.pop(rid, None)
        return True


def _disc_worker(args: tuple[str, str, int, int, int]) -> dict[str, Any]:
    mname, map_name, n_agvs, horizon, sd = args
    sd = assert_adaptive_non_blind(sd)
    sp = CLOSURE_MECHS[mname]
    grid = build_official_trc_map("B") if map_name == "Official_Map_B" else build_scale_a_warehouse_80x60()
    init_pos, reqs = generate_lifelong_requests(grid, n_agvs, n_requests=max(600, n_agvs * 8), seed=sd)
    t0, c0 = time.perf_counter(), time.process_time()
    agv_ids = sorted(init_pos.keys())
    pos = dict(init_pos)
    phase = {a: "idle" for a in agv_ids}
    cur_req: dict[str, tuple[str, str, str, int] | None] = {a: None for a in agv_ids}
    traces: dict[str, dict[int, str]] = {a: {0: pos[a]} for a in agv_ids}
    task_q: deque[tuple[str, str, str]] = deque(reqs)
    plan_h = int(horizon) + 220
    ctx = RustAdaptiveContext(grid.network, max_speed=1.0, dt=1.0, spatial_radius_l=int(sp["L"]), temporal_radius_t=int(sp["T"]), slot_delta=3, max_horizon=plan_h + 10)
    from amr_sched.rust_reservation import RustReservationTable
    from experiments.track_r_cpsa.rust_sipp_accel import _rust_hold_or_evade
    res_mirror = RustReservationTable.fast()
    plan_steps: dict[str, dict[int, str]] = {a: {0: pos[a]} for a in agv_ids}
    plan_end_t: dict[str, int] = {a: 0 for a in agv_ids}
    for aid in agv_ids:
        iv0 = Interval(0, plan_h)
        ctx.reserve_node(pos[aid], iv0, aid)
        res_mirror.reserve_node(pos[aid], iv0, aid)

    completed, total_exp, plan_calls = 0, 0, 0
    for t in range(horizon):
        if t > 0 and (t % 25 == 0):
            ctx.purge_before(t)
            res_mirror.purge_before(t)
        if t > 0:
            for aid in agv_ids:
                nxt = plan_steps[aid].get(t, pos[aid])
                pos[aid] = nxt
                traces[aid][t] = nxt
                req = cur_req[aid]
                if req is not None:
                    if phase[aid] == "to_pickup" and nxt == req[1] and t >= plan_end_t[aid]:
                        phase[aid] = "need_dropoff"
                    elif phase[aid] == "to_dropoff" and nxt == req[2] and t >= plan_end_t[aid]:
                        completed += 1
                        phase[aid] = "idle"
                        cur_req[aid] = None
        need_plan: list[tuple[str, str]] = []
        for aid in agv_ids:
            if phase[aid] == "need_dropoff" and cur_req[aid] is not None:
                need_plan.append((aid, cur_req[aid][2]))
                phase[aid] = "to_dropoff"
            elif phase[aid] in ("to_pickup", "to_dropoff") and cur_req[aid] is not None and t >= plan_end_t[aid]:
                need_plan.append((aid, cur_req[aid][1] if phase[aid] == "to_pickup" else cur_req[aid][2]))
            elif phase[aid] == "idle" and task_q:
                rq_id, pu, do = task_q.popleft()
                cur_req[aid] = (rq_id, pu, do, t)
                if pos[aid] == pu:
                    phase[aid] = "to_dropoff"
                    need_plan.append((aid, do))
                else:
                    phase[aid] = "to_pickup"
                    need_plan.append((aid, pu))
        if need_plan:
            if sp["static_ltm"]:
                w_list = [(u, v, min(48, int(round(4.0 * (0.6 * ctx.slot_phi(v, t) + 0.4 * ctx.slot_phi(v, t + 4)))))) for u, v in grid.network.edges if (0.6 * ctx.slot_phi(v, t) + 0.4 * ctx.slot_phi(v, t + 4)) > 0.15]
                ctx.set_traffic_weights_indexed(w_list, cutoff_step=t + 24)
            for aid, _ in need_plan:
                ctx.release_agv(aid)
                res_mirror.release_all(aid)
                iv_h = Interval(t, min(plan_h, t + 1))
                ctx.reserve_node(pos[aid], iv_h, aid)
                res_mirror.reserve_node(pos[aid], iv_h, aid)
            goal_map = dict(need_plan)
            order = sorted(goal_map.keys(), key=lambda a: (abs(GridMapSpec.parse_cell_id(pos[a])[0] - GridMapSpec.parse_cell_id(goal_map[a])[0]) + abs(GridMapSpec.parse_cell_id(pos[a])[1] - GridMapSpec.parse_cell_id(goal_map[a])[1]) - 0.25 * (t - cur_req[a][3] if cur_req[a] else 0) - 4.0 * ctx.slot_phi(pos[a], t), a))
            for aid in order:
                p1 = ctx.plan_leg(pos[aid], goal_map[aid], t, aid, min(plan_h, t + 180), mode=int(sp["mode"]), alpha=1.0, beta=float(sp["beta"]), gamma_cps=float(sp["gamma"]), gamma_exec=0.0, time_varying=bool(sp["tv"]), use_exec=False, multi_dep_k=int(sp["k"]), pareto_labels=int(sp["pareto"]), bottleneck_boost=1.0, goal_park_steps=2, max_expansions=3500, exact_wait_dom=bool(sp.get("exact_wait", False)), event_driven_dep=True, adaptive_k=False)
                plan_calls += 1
                total_exp += ctx.last_expansions
                if p1 is not None:
                    pts1 = expand_planned_to_step_positions(pos[aid], t, p1)
                    pe1 = min(plan_h, pts1[-1][1] + 2)
                    ctx.reserve_step_points_indexed(aid, pts1, park_until=pe1)
                    ctx.add_agv_path(aid, pts1, horizon=plan_h)
                    for i_p in range(len(pts1)):
                        nd, tk = pts1[i_p]
                        ek = pe1 if i_p + 1 == len(pts1) else (pts1[i_p + 1][1] + 1 if pts1[i_p + 1][0] == nd else tk + 1)
                        res_mirror.reserve_node(nd, Interval(tk, ek), aid)
                        if i_p + 1 < len(pts1) and pts1[i_p + 1][0] != nd:
                            res_mirror.reserve_edge(nd, pts1[i_p + 1][0], Interval(tk, pts1[i_p + 1][1]), aid)
                    for ns, ss in pts1:
                        plan_steps[aid][ss] = ns
                    plan_end_t[aid] = pts1[-1][1]
                else:
                    _rust_hold_or_evade(aid, pos[aid], t, plan_h, res_mirror, grid.network, plan_steps, plan_end_t)
                    ctx.reserve_node(pos[aid], Interval(t, min(plan_h, t + 2)), aid)
        if t + 1 < horizon:
            enforce_step_mutex_and_sync(agv_ids, pos, grid.network, res_mirror, plan_steps, plan_end_t, t, plan_h)

    safe_ok, _ = verify_mapf_trace_safety(grid.network, traces)
    return {"map_name": map_name, "mech": mname, "seed": sd, "completed": completed, "exp_per_call": round(total_exp / max(1, plan_calls), 1), "cpu_s": round(time.process_time() - c0, 2), "wall_s": round(time.perf_counter() - t0, 2), "zero_conflicts": bool(safe_ok)}


def _cont_worker(args: tuple[str, str, UncertaintySpec, int]) -> dict[str, Any]:
    sc, mech, spec, sd = args
    sd = assert_adaptive_non_blind(sd)
    mp, nr, nt, hz, ekw = build_step6_scenario(sc)
    exo = build_exogenous_trajectory(sc, spec, sd, nr, nt, hz, ekw.get("disturb_slow_prob", 0.16))
    t0 = time.perf_counter()
    sim = ClosureAttrSim(mp, mech, spec, exo, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, max_expansions=4500, **ekw)
    res = sim.run_episode(sim.build_controller(), controller_name=f"C2_{mech}")
    mc = min(sim._min_clear_samples) if sim._min_clear_samples else res.mean_min_clear_m
    return {
        "regime": spec.name, "scenario": sc, "mech": mech, "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "stalled_s": round(sim.total_stalled_micro_steps * 0.25, 1),
        "search_ms": round(sim.search_ns_total / 1e6, 1),
        "exp_per_call": round(sim.expansions_total / max(1, sim.plan_calls_total), 1),
        "zero_col": bool(res.zero_collisions),
        "min_clear_m": round(float(mc), 4),
        "wall_s": round(time.perf_counter() - t0, 2),
    }


def query_local_literature_records() -> list[dict[str, Any]]:
    """Query configured literature catalog SQLite (`AMR_LITERATURE_DB`) if available."""
    db_env = os.environ.get("AMR_LITERATURE_DB", "").strip()
    if not db_env:
        return []
    db_p = pathlib.Path(db_env)
    if not db_p.exists():
        return []
    con = sqlite3.connect(str(db_p))
    cur = con.cursor()
    pids = (9141, 8721, 9209, 14713, 8170, 8338, 15700, 9114, 8992, 8990, 8984, 10015)
    recs = []
    for pid in pids:
        row = cur.execute("SELECT id, year, doi, title, fulltext_status FROM papers WHERE id=?", (pid,)).fetchone()
        if row:
            recs.append({"id": row[0], "year": row[1], "doi": row[2], "title": row[3], "status": row[4]})
    con.close()
    return recs


def main() -> None:
    CLOSURE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    print("=== [Closure Task 2] EA-CPSIPP Formal Theory, Literature SoK & 9-Arm Attribution ===", flush=True)
    lit_recs = query_local_literature_records()

    disc_mechs = ("C0_CAStar", "C1_CPSAStar_L1T1", "S0_Orig_SIPP", "H0_StaticLTM_SIPP", "H2_TV_SIPP_Single", "H3_TV_SIPP_Pareto")
    disc_jobs = [(m, "Official_Map_B", 80, 400, sd) for m in disc_mechs for sd in (6001, 6002)] + [(m, "ScaleA_Warehouse_80x60", 400, 400, 6001) for m in disc_mechs]
    disc_rows = []
    with ProcessPoolExecutor(max_workers=6) as pool:
        for f in as_completed([pool.submit(_disc_worker, j) for j in disc_jobs]):
            disc_rows.append(f.result())

    cont_mechs = ("C0_CAStar", "C1_CPSAStar_L1T1", "S0_Orig_SIPP", "H0_StaticLTM_SIPP", "H2_TV_SIPP_Single", "H3_TV_SIPP_Pareto", "H4_EA_CPSIPP_Full", "H4b_FilteredExec", "H4b_NoCone")
    regimes = (
        UncertaintySpec("U0_Clean", "U0"),
        UncertaintySpec("U3_ServiceCV0.8", "U3", service_mean_s=3.0, service_cv=0.8),
        UncertaintySpec("U5_Coupled", "U5", heterogeneous=True, info_delay_s=0.8, cmd_delay_s=0.4, service_mean_s=2.8, service_cv=0.6),
    )
    scs = ("Unseen_CrossDock_28x28", "Unseen_MergeLoop_24x24", "Unseen_BotNeckHub_32x28", "Unseen_AisleGrid_36x32")
    cont_jobs = [(sc, m, sp, sd) for sp in regimes for sc in scs for m in cont_mechs for sd in (6301, 6302, 6303)]
    cont_rows = []
    with ProcessPoolExecutor(max_workers=6) as pool:
        for f in as_completed([pool.submit(_cont_worker, j) for j in cont_jobs]):
            cont_rows.append(f.result())

    summary: dict[str, Any] = {}
    paired: dict[str, Any] = {}
    for sp in regimes:
        summary[sp.name] = {}
        for m in cont_mechs:
            sub = [r for r in cont_rows if r["regime"] == sp.name and r["mech"] == m]
            summary[sp.name][m] = {
                "comp_rate_mean": round(sum(r["comp_rate"] for r in sub) / len(sub), 4),
                "stalled_s_mean": round(sum(r["stalled_s"] for r in sub) / len(sub), 1),
                "search_ms_mean": round(sum(r["search_ms"] for r in sub) / len(sub), 1),
                "exp_mean": round(sum(r["exp_per_call"] for r in sub) / len(sub), 1),
                "all_zero_col": all(r["zero_col"] for r in sub),
            }
        def _pv(m1: str, m0: str) -> dict[str, Any]:
            v1 = [r["comp_rate"] for r in sorted((x for x in cont_rows if x["regime"] == sp.name and x["mech"] == m1), key=lambda z: (z["scenario"], z["seed"]))]
            v0 = [r["comp_rate"] for r in sorted((x for x in cont_rows if x["regime"] == sp.name and x["mech"] == m0), key=lambda z: (z["scenario"], z["seed"]))]
            return _paired_stats(v1, v0)
        paired[sp.name] = {
            "H3_vs_S0": _pv("H3_TV_SIPP_Pareto", "S0_Orig_SIPP"),
            "H3_vs_H0": _pv("H3_TV_SIPP_Pareto", "H0_StaticLTM_SIPP"),
            "H4b_vs_S0": _pv("H4b_FilteredExec", "S0_Orig_SIPP"),
            "H4b_vs_H4Raw": _pv("H4b_FilteredExec", "H4_EA_CPSIPP_Full"),
            "H4b_vs_NoCone": _pv("H4b_FilteredExec", "H4b_NoCone"),
            "H4b_vs_C1": _pv("H4b_FilteredExec", "C1_CPSAStar_L1T1"),
        }

    payload = {"wall_s": round(time.perf_counter() - t0, 2), "literature_records": lit_recs, "discrete": disc_rows, "summary": summary, "paired_stats": paired, "continuous": cont_rows, "peak_rss_mb": get_peak_rss_mb()}
    (CLOSURE_OUT_DIR / "task2_ea_cpsipp_attribution.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Closure Task 2: `EA-CPSIPP` Formal Attribution, Pareto Wait-Cost Soundness & Literature Matrix",
        "",
        f"> 总耗时 `{payload['wall_s']:.1f} s` · PeakRSS `{payload['peak_rss_mb']:.1f} MB` · 全量 ZeroCol (`{all(r['zero_col'] for r in cont_rows)}`)",
        "",
        "## 一、离散图机制消融（`Official_Map_B` 80 / `ScaleA_Warehouse_80x60` 400 AGVs）",
        "| 地图 | 算法 | 完单均值 | 扩展/次 | CPU (s) | ZeroConf |",
        "|---|---|---:|---:|---:|:---:|",
    ]
    for mp_n in ("Official_Map_B", "ScaleA_Warehouse_80x60"):
        for m in disc_mechs:
            sub = [r for r in disc_rows if r["map_name"] == mp_n and r["mech"] == m]
            if not sub:
                continue
            md.append(f"| `{mp_n}` | `{m}` | **{sum(r['completed'] for r in sub)/len(sub):.1f}** | {sum(r['exp_per_call'] for r in sub)/len(sub):.1f} | {sum(r['cpu_s'] for r in sub)/len(sub):.2f} | `{all(r['zero_conflicts'] for r in sub)}` |")
    md.extend(["", "## 二、连续物理统一 9 臂消融（4 未知拓扑 × `[6301..6303]`，`U0 / U3 / U5`）", "| 工况 | 算法 | 均完工率 (0-1) | 均停滞 (s) | 搜索 (ms) | 扩展/次 | ZeroCol |", "|---|---|---:|---:|---:|---:|:---:|"])
    for sp in regimes:
        for m in cont_mechs:
            s = summary[sp.name][m]
            md.append(f"| `{sp.name}` | `{m}` | **{s['comp_rate_mean']:.4f}** | {s['stalled_s_mean']:.1f} | {s['search_ms_mean']:.1f} | {s['exp_mean']:.1f} | `{s['all_zero_col']}` |")
    md.extend(["", "## 三、核心机理配对检验（绝对完工率比例差 `[-1..1]`，`95% CI`）"])
    for sp in regimes:
        md.append(f"- **`{sp.name}`**: " + " | ".join(f"`{k}`: `{v['mean_diff']:+.4f} {v['ci95']}`" for k, v in paired[sp.name].items()))
    md.extend([
        "",
        "## 四、理论边界与 Pareto 等待代价审查",
        "- **Pareto 支配与等待代价**：`exact_wait_dom=True` 显式计入同区间节点等待代价 $W(v, t_a \\to t_b)$；由于转向惩罚 $\\beta\\cdot\\text{turn\\_penalty}(\\text{prev}, u, v)$ 依赖前驱节点且 `pareto_labels=K` 实施上界裁剪（`deadline_us` 实施随时预算中断），本算法属于 **Bounded-Label Anytime Heuristic Search**，未建立正式 $\\varepsilon$-近似上界证明，亦不宣称全局最优性或完备性。",
        "- **本地文献库实证引用**：" + ("; ".join(f"`#{r['id']}` ({r['year']}) {r['title']} [{r['doi']}]" for r in lit_recs) if lit_recs else "（可通过 `AMR_LITERATURE_DB` 启用外部文献目录核验）"),
    ])
    (CLOSURE_OUT_DIR / "task2_ea_cpsipp_attribution.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Closure Task 2 -> {CLOSURE_OUT_DIR / 'task2_ea_cpsipp_attribution.md'}", flush=True)


if __name__ == "__main__":
    main()
