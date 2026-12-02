"""Task 2 (`IF-CPSA-CARE-ADAPTIVE-TRAFFIC-01` & Paper A C2): EA-CPSIPP Mechanism Attribution.

Compares exact planning & congestion-guidance mechanisms under unified invariant
execution & safety (`ReproducibleUncMixin` + `AdaptiveTrafficShieldProxy`):
  1. `C1_CPSAStar_L1T1`          : Original full CPS-A* (Gaussian L=1,T=1, beta=0.5, subtick step search)
  2. `C1_Point_CPSAStar_L0T0`    : Degenerate point congestion CPS-A* (L=0, T=0)
  3. `S0_Orig_SIPP`              : Standard earliest-departure SIPP (wait-only Phi, beta=0)
  4. `H0_StaticLTM_SIPP`         : Planning-time static edge snapshot `edge_penalty_q3`
  5. `H2_TV_SIPP_Single`         : Time-varying cumulative integral `J(e, t_d)` + turn `beta=0.5` (k=1, pareto=1)
  6. `H3_TV_SIPP_Pareto`         : `J(e, t_d)` + slot-aware multi-departure (`k=4`) + Pareto `(t_arr, J)` labels (`L=3`)
  7. `H4_EA_CPSIPP`              : Full `EA-CPSIPP` = `H3` + Rust `ExecDensityField` (`Delta_Phi_exec`) + `PartialCone`
"""

from __future__ import annotations

from collections import deque
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import math
import pathlib
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.planners.base import PlannedPath
from amr_sched.reservation import Interval
from experiments.care_rl_scale.physical_partial_cone import PhysicalPDG, build_physical_pdg, find_legal_exits
from experiments.care_unified_cpsa.unseen_statistical_confirmation import build_step6_scenario
from experiments.carl_decision_value.causal_features import extract_causal_feature_dict
from experiments.carl_decision_value.causal_integrity import _paired_stats, detect_causal_blocked_targets
from experiments.carl_decision_value.uncertainty_suite import UncertaintySpec
from experiments.carl_decision_value.unseen_topologies import build_scale_a_warehouse_80x60
from experiments.cpsa_adaptive_traffic import (
    ADAPTIVE_OUT_DIR,
    assert_adaptive_non_blind,
    get_peak_rss_mb,
)
from experiments.cpsa_adaptive_traffic.reproducibility_and_safety import (
    ExogenousTrajectory,
    ReproPartialConeSim,
    build_exogenous_trajectory,
)
from experiments.cpsa_adaptive_traffic.rust_engine import RustAdaptiveContext, install_native_rust_physics
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO
from experiments.stp_research_reset.audit_env import _reserve_exact_span
from experiments.track_r_cpsa.cpsa_pure_runner import (
    enforce_step_mutex_and_sync,
    expand_planned_to_step_positions,
    verify_mapf_trace_safety,
)
from experiments.track_r_cpsa.maps_and_workloads import (
    GridMapSpec,
    build_official_trc_map,
    generate_lifelong_requests,
)


EA_MECH_SPECS: dict[str, dict[str, Any]] = {
    "C1_CPSAStar_L1T1": {"mode": 0, "L": 1, "T": 1, "beta": 0.5, "gamma": 4.0, "gamma_exec": 0.0, "tv": False, "exec": False, "k": 1, "pareto": 1, "static_ltm": False, "cone": True},
    "C1_Point_CPSAStar_L0T0": {"mode": 0, "L": 0, "T": 0, "beta": 0.5, "gamma": 4.0, "gamma_exec": 0.0, "tv": False, "exec": False, "k": 1, "pareto": 1, "static_ltm": False, "cone": True},
    "S0_Orig_SIPP": {"mode": 1, "L": 0, "T": 0, "beta": 0.0, "gamma": 2.5, "gamma_exec": 0.0, "tv": False, "exec": False, "k": 1, "pareto": 1, "static_ltm": False, "cone": True},
    "H0_StaticLTM_SIPP": {"mode": 1, "L": 1, "T": 1, "beta": 0.0, "gamma": 3.0, "gamma_exec": 0.0, "tv": False, "exec": False, "k": 1, "pareto": 1, "static_ltm": True, "cone": True},
    "H2_TV_SIPP_Single": {"mode": 2, "L": 1, "T": 1, "beta": 0.5, "gamma": 3.0, "gamma_exec": 0.0, "tv": True, "exec": False, "k": 1, "pareto": 1, "static_ltm": False, "cone": True},
    "H3_TV_SIPP_Pareto": {"mode": 2, "L": 1, "T": 1, "beta": 0.5, "gamma": 3.0, "gamma_exec": 0.0, "tv": True, "exec": False, "k": 4, "pareto": 3, "static_ltm": False, "cone": True},
    "H4_EA_CPSIPP_Full": {"mode": 2, "L": 1, "T": 1, "beta": 0.5, "gamma": 3.0, "gamma_exec": 2.4, "tv": True, "exec": True, "k": 4, "pareto": 3, "static_ltm": False, "cone": True},
    "H4_EA_CPSIPP_NoCone": {"mode": 2, "L": 1, "T": 1, "beta": 0.5, "gamma": 3.0, "gamma_exec": 2.4, "tv": True, "exec": True, "k": 4, "pareto": 3, "static_ltm": False, "cone": False},
}


class EACPSIPPSim(ReproPartialConeSim):
    """Continuous simulation backed by unified native Rust `RustAdaptiveContext` & `RustWorldBridge`."""

    def __init__(
        self,
        mp: Any,
        mech_name: str,
        spec: UncertaintySpec,
        exo: ExogenousTrajectory,
        *,
        use_rust_physics: bool = True,
        max_expansions: int = 4500,
        **kw: Any,
    ) -> None:
        self.mech_name = mech_name
        self.mspec = dict(EA_MECH_SPECS[mech_name])
        self._atc_ctx: RustAdaptiveContext | None = None
        self._use_rust_physics = bool(use_rust_physics)
        cone_sc = "pdg_adaptive" if self.mspec["cone"] else "scope0"
        # Initialize parent with SIPP/CPS fallback metadata cleanly, then swap planner ctx onto RustAdaptiveContext
        bk_base = "C1_Rust_CPSAStar_L1T1" if self.mspec["mode"] == 0 else "S0_Rust_SIPP"
        super().__init__(
            mp, bk_base, cone_sc, True, spec, exo,
            hardened_shield=True, max_expansions=max_expansions, fast_telemetry=True, **kw
        )
        if self._use_rust_physics:
            install_native_rust_physics(self, hardened_proxy=True, info_delay_s=spec.info_delay_s)
        self._init_atc_ctx()

    def _init_atc_ctx(self) -> None:
        h_tot = self.plan_horizon_ticks * self._sub_tick_div + 80
        self._atc_ctx = RustAdaptiveContext(
            self.mmap.network,
            max_speed=0.85,
            dt=self.plan_dt_s,
            spatial_radius_l=int(self.mspec["L"]),
            temporal_radius_t=int(self.mspec["T"]),
            slot_delta=3,
            max_horizon=h_tot,
        )
        for rid, pts in self._active_pts.items():
            self._atc_ctx.reserve_step_points_indexed(rid, pts)
            self._atc_ctx.add_agv_path(rid, pts, horizon=h_tot)

    def reset(self) -> None:
        super().reset()
        if hasattr(self, "mspec") and self._use_rust_physics:
            install_native_rust_physics(self, hardened_proxy=True, info_delay_s=self.spec.info_delay_s)
        if hasattr(self, "mspec"):
            self._init_atc_ctx()

    def _sync_exec_and_static_weights(self, t_sub: int) -> None:
        assert self._atc_ctx is not None
        if self.mspec["exec"]:
            self._atc_ctx.exec_decay(0.88)
            for rid in self.robot_ids:
                rb = self.robots[rid]
                if rb.phase != "idle" and rb.v < 0.20 and rb.service_rem_s <= 0.0:
                    nd = rb.cur_node or self._nearest_node(rb.x, rb.y)
                    self._atc_ctx.exec_add(nd, t_sub, 0.75, horizon_slots=5)
            for intr in self.intruders:
                ind = self._nearest_node(intr.x, intr.y)
                self._atc_ctx.exec_add(ind, t_sub, 1.25, horizon_slots=6)
        elif self.mspec["static_ltm"]:
            w_list: list[tuple[str, str, int]] = []
            for u, v in self.mmap.network.edges:
                sc = 0.6 * self._atc_ctx.slot_phi(v, t_sub) + 0.4 * self._atc_ctx.slot_phi(v, t_sub + 4)
                if sc > 0.15:
                    w_list.append((u, v, min(48, int(round(4.0 * sc)))))
            self._atc_ctx.set_traffic_weights_indexed(w_list, cutoff_step=t_sub + 24)

    def _plan_robot(self, rid: str, goal_node: str, t_tick: int) -> bool:
        if self._atc_ctx is None:
            return super()._plan_robot(rid, goal_node, t_tick)
        rb = self.robots[rid]
        start_node = self._nearest_node(rb.x, rb.y)
        rb.cur_node = start_node
        div = self._sub_tick_div
        plan_rt = self.active_res_table
        if div > 1 and t_tick > self.macro_tick and rb.service_rem_s > 0.0:
            t_plan_tick = self.macro_tick * div + int(math.ceil(rb.service_rem_s / self.plan_dt_s - 1e-9))
        else:
            t_plan_tick = int(t_tick) * div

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
        delay_candidates = [0, 2 * div, 4 * div]
        if self.p3_cfg.use_bay_spur_lock and goal_stem is not None and start_node not in self._spur_nodes[goal_stem]:
            if self._active_spur_occupants(goal_stem, exclude_rid=rid):
                delay_candidates = [0, 3 * div, 6 * div]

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
            )
            self.replans += 1
            self.plan_calls_total += 1
            self.expansions_total += self._atc_ctx.last_expansions
            if pl is not None and pl.nodes:
                dep_used = dep_t
                break
        self.search_ns_total += time.perf_counter_ns() - ts0

        if pl is None or not pl.nodes:
            self.safe_hold_fallbacks += 1
            iv_fb = Interval(t_plan_tick, t_plan_tick + 3 * div)
            plan_rt.reserve_node(start_node, iv_fb, rid)
            self._atc_ctx.reserve_node(start_node, iv_fb, rid)
            rb.route_nodes = [start_node]
            rb.route_times = [t_tick]
            rb.route_idx = 0
            rb.last_plan_fail_tick = t_tick
            rb.prev_rem_dist_m = 0.0
            self._route_times_sec[rid] = [float(t_plan_tick) * self.plan_dt_s]
            self._active_buf_s[rid] = 0.0
            self.init_plan_failures += 1
            return False

        pts = _reserve_exact_span(plan_rt, self.mmap, rid, start_node, dep_used, pl, buffer_ticks=0, sub_tick_div=div, park_until=None)
        self._atc_ctx.reserve_step_points_indexed(rid, pts)
        if self.p3_cfg.use_bay_spur_lock and goal_stem is not None and start_node not in self._spur_nodes[goal_stem]:
            r_stem_node = f"R_{goal_stem}"
            enter_t = next((t_s for n_s, t_s in pts if n_s == r_stem_node), None)
            if enter_t is not None:
                arr_end = int(pl.arrival_steps[-1])
                hold_exit_sub = int(math.ceil(14.0 / self.plan_dt_s))
                iv_sp = Interval(enter_t, arr_end + hold_exit_sub)
                plan_rt.reserve_node(r_stem_node, iv_sp, rid)
                self._atc_ctx.reserve_node(r_stem_node, iv_sp, rid)

        self.field.add_agv_path(rid, pts)
        self._atc_ctx.add_agv_path(rid, pts, horizon=h_limit)
        self._active_pts[rid] = list(pts)
        self._active_leg_plans[rid] = (start_node, dep_used, pl, 0)
        self._active_buf_s[rid] = 0.0

        w_nodes, w_times_sub = [start_node], [dep_used]
        for nd_id, step_t in zip(pl.nodes, pl.arrival_steps):
            if w_nodes[-1] != nd_id:
                w_nodes.append(nd_id)
                w_times_sub.append(int(step_t))
        plan_s_list = [float(tk) * self.plan_dt_s for tk in w_times_sub]
        rb.route_nodes = w_nodes
        rb.route_times = [int(math.ceil(s / self.mmap.macro_step_s - 1e-9)) for s in plan_s_list]
        rb.route_idx = 0
        rb.prev_rem_dist_m = self.remaining_route_dist_m(rb)
        self._route_times_sec[rid] = plan_s_list
        self._poly_cache.pop(rid, None)
        return True

    def _rust_search_leg(self, rid: str, start_node: str, goal_node: str, t_sub: int) -> tuple[PlannedPath | None, dict[str, int]]:
        assert self._atc_ctx is not None
        h_limit = max(self.plan_horizon_ticks * self._sub_tick_div, t_sub + 160 * self._sub_tick_div)
        ts0 = time.perf_counter_ns()
        pl = self._atc_ctx.plan_leg(
            start_node, goal_node, t_sub, rid, min(h_limit, t_sub + 140 * self._sub_tick_div),
            mode=int(self.mspec["mode"]), alpha=1.0, beta=float(self.mspec["beta"]),
            gamma_cps=float(self.mspec["gamma"]), gamma_exec=float(self.mspec["gamma_exec"]),
            time_varying=bool(self.mspec["tv"]), use_exec=bool(self.mspec["exec"]),
            multi_dep_k=int(self.mspec["k"]), pareto_labels=int(self.mspec["pareto"]),
            bottleneck_boost=1.25 if self.mspec["tv"] else 1.0,
            goal_park_steps=1, max_expansions=self.max_expansions_b,
        )
        self.search_ns_total += time.perf_counter_ns() - ts0
        self.replans += 1
        self.plan_calls_total += 1
        self.expansions_total += self._atc_ctx.last_expansions
        return pl, {}

    def _commit_route_pts(self, rid: str, start_node: str, t_sub: int, pl: PlannedPath, pts: list[tuple[str, int]]) -> None:
        super()._commit_route_pts(rid, start_node, t_sub, pl, pts)
        if self._atc_ctx is not None:
            self._atc_ctx.release_agv(rid)
            self._atc_ctx.reserve_step_points_indexed(rid, pts)
            self._atc_ctx.add_agv_path(rid, pts, horizon=max(self.plan_horizon_ticks * self._sub_tick_div, t_sub + 160 * self._sub_tick_div))

    def _restore_snap(self, snap: dict[str, dict[str, Any]]) -> None:
        super()._restore_snap(snap)
        if self._atc_ctx is not None:
            for r, st in snap.items():
                self._atc_ctx.release_agv(r)
                if st["pts"]:
                    self._atc_ctx.reserve_step_points_indexed(r, st["pts"])
                    self._atc_ctx.add_agv_path(r, st["pts"], horizon=self.plan_horizon_ticks * self._sub_tick_div)

    def _sync_cps_guided_weights(self, t_sub: int) -> None:
        if self._atc_ctx is not None:
            self._sync_exec_and_static_weights(t_sub)


def _disc_worker(args: tuple[str, str, int, int, int]) -> dict[str, Any]:
    mname, map_name, n_agvs, horizon, sd = args
    sd = assert_adaptive_non_blind(sd)
    sp = EA_MECH_SPECS[mname]
    grid = build_official_trc_map("B") if map_name == "Official_Map_B" else build_scale_a_warehouse_80x60()
    init_pos, reqs = generate_lifelong_requests(grid, n_agvs, n_requests=max(600, n_agvs * 8), seed=sd)

    t0 = time.perf_counter()
    c0 = time.process_time()
    agv_ids = sorted(init_pos.keys())
    pos = dict(init_pos)
    phase = {a: "idle" for a in agv_ids}
    cur_req: dict[str, tuple[str, str, str, int] | None] = {a: None for a in agv_ids}
    traces: dict[str, dict[int, str]] = {a: {0: pos[a]} for a in agv_ids}
    task_q: deque[tuple[str, str, str]] = deque(reqs)

    plan_h = int(horizon) + 220
    ctx = RustAdaptiveContext(
        grid.network, max_speed=1.0, dt=1.0,
        spatial_radius_l=int(sp["L"]), temporal_radius_t=int(sp["T"]),
        slot_delta=3, max_horizon=plan_h + 10,
    )
    from amr_sched.rust_reservation import RustReservationTable
    from experiments.track_r_cpsa.rust_sipp_accel import _rust_hold_or_evade
    res_mirror = RustReservationTable.fast()

    plan_steps: dict[str, dict[int, str]] = {a: {0: pos[a]} for a in agv_ids}
    plan_end_t: dict[str, int] = {a: 0 for a in agv_ids}
    for aid in agv_ids:
        iv0 = Interval(0, plan_h)
        ctx.reserve_node(pos[aid], iv0, aid)
        res_mirror.reserve_node(pos[aid], iv0, aid)

    completed = 0
    total_exp = 0
    plan_calls = 0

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
                wl = []
                for u, v in grid.network.edges:
                    pv = ctx.slot_phi(v, t + 3)
                    if pv > 0.25:
                        wl.append((u, v, min(36, int(round(3.5 * pv)))))
                ctx.set_traffic_weights_indexed(wl, cutoff_step=t + 25)
            for aid, _ in need_plan:
                ctx.release_agv(aid)
                res_mirror.release_all(aid)
                iv_h = Interval(t, min(plan_h, t + 1))
                ctx.reserve_node(pos[aid], iv_h, aid)
                res_mirror.reserve_node(pos[aid], iv_h, aid)

            goal_map = dict(need_plan)
            order = sorted(
                goal_map.keys(),
                key=lambda a: (
                    abs(GridMapSpec.parse_cell_id(pos[a])[0] - GridMapSpec.parse_cell_id(goal_map[a])[0])
                    + abs(GridMapSpec.parse_cell_id(pos[a])[1] - GridMapSpec.parse_cell_id(goal_map[a])[1])
                    - 0.25 * (t - cur_req[a][3] if cur_req[a] else 0)
                    - 4.0 * ctx.slot_phi(pos[a], t),
                    a,
                ),
            )
            for aid in order:
                gl = goal_map[aid]
                p1 = ctx.plan_leg(
                    pos[aid], gl, t, aid, min(plan_h, t + 180),
                    mode=int(sp["mode"]), alpha=1.0, beta=float(sp["beta"]),
                    gamma_cps=float(sp["gamma"]), gamma_exec=float(sp["gamma_exec"]),
                    time_varying=bool(sp["tv"]), use_exec=bool(sp["exec"]),
                    multi_dep_k=int(sp["k"]), pareto_labels=int(sp["pareto"]),
                    bottleneck_boost=1.0, goal_park_steps=2, max_expansions=3500,
                )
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
    return {
        "track": "Discrete",
        "map_name": map_name,
        "n_agvs": n_agvs,
        "mech": mname,
        "seed": sd,
        "completed_tasks": completed,
        "zero_conflicts": bool(safe_ok),
        "exp_per_call": round(float(total_exp) / max(1, plan_calls), 1),
        "cpu_s": round(time.process_time() - c0, 2),
        "wall_s": round(time.perf_counter() - t0, 2),
    }


def _cont_worker(args: tuple[str, str, UncertaintySpec, int]) -> dict[str, Any]:
    mname, sc, spec, sd = args
    sd = assert_adaptive_non_blind(sd)
    mp, nr, nt, hz, ekw = build_step6_scenario(sc)
    exo = build_exogenous_trajectory(sc, spec, sd, nr, nt, hz, ekw.get("disturb_slow_prob", 0.16))
    t0 = time.perf_counter()
    c0 = time.process_time()
    sim = EACPSIPPSim(mp, mname, spec, exo, use_rust_physics=True, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    res = sim.run_episode(sim.build_controller(), controller_name=f"EA_{mname}_{sc}")
    min_cl = min(sim._min_clear_samples) if sim._min_clear_samples else res.mean_min_clear_m
    return {
        "track": "Continuous",
        "regime": spec.name,
        "scenario": sc,
        "mech": mname,
        "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "zero_col": bool(res.zero_collisions),
        "min_clear_m": round(float(min_cl), 4),
        "search_ms": round(sim.search_ns_total / 1e6, 2),
        "exp_per_call": round(float(sim.expansions_total) / max(1, sim.plan_calls_total), 1),
        "wall_s": round(time.perf_counter() - t0, 2),
        "cpu_s": round(time.process_time() - c0, 2),
        "peak_rss_mb": get_peak_rss_mb(),
    }


def main() -> None:
    ADAPTIVE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()
    print("=== [Task 2] EA-CPSIPP Time-Varying Integral + Pareto Dominance + Execution Feedback Attribution ===", flush=True)

    d_mechs = ("C1_CPSAStar_L1T1", "C1_Point_CPSAStar_L0T0", "S0_Orig_SIPP", "H0_StaticLTM_SIPP", "H2_TV_SIPP_Single", "H3_TV_SIPP_Pareto")
    d_jobs = [(m, "Official_Map_B", 80, 300, sd) for m in d_mechs for sd in (6001, 6002)] + [
        (m, "ScaleA_Warehouse_80x60", 400, 300, 6001) for m in d_mechs
    ]

    c_mechs = ("S0_Orig_SIPP", "H0_StaticLTM_SIPP", "H2_TV_SIPP_Single", "H3_TV_SIPP_Pareto", "H4_EA_CPSIPP_Full", "H4_EA_CPSIPP_NoCone")
    regimes = (
        UncertaintySpec("U0_Clean", "U0"),
        UncertaintySpec("U5_Coupled", "U5", heterogeneous=True, info_delay_s=0.8, cmd_delay_s=0.4, service_mean_s=2.8, service_cv=0.6),
    )
    scs = ("Unseen_CrossDock_28x28", "Unseen_MergeLoop_24x24", "Unseen_BotNeckHub_32x28", "Unseen_AisleGrid_36x32")
    c_jobs = [(m, sc, sp, sd) for sp in regimes for sc in scs for m in c_mechs for sd in (6301, 6302, 6303)]

    d_rows, c_rows = [], []
    with ProcessPoolExecutor(max_workers=6) as pool:
        fd = {pool.submit(_disc_worker, j): "d" for j in d_jobs}
        fc = {pool.submit(_cont_worker, j): "c" for j in c_jobs}
        for f in as_completed(list(fd.keys()) + list(fc.keys())):
            r = f.result()
            (d_rows if f in fd else c_rows).append(r)

    stats = {}
    for sp in regimes:
        def _ps(m1: str, m0: str) -> dict[str, Any]:
            v1 = [r["comp_rate"] for r in sorted((x for x in c_rows if x["regime"] == sp.name and x["mech"] == m1), key=lambda z: (z["scenario"], z["seed"]))]
            v0 = [r["comp_rate"] for r in sorted((x for x in c_rows if x["regime"] == sp.name and x["mech"] == m0), key=lambda z: (z["scenario"], z["seed"]))]
            return _paired_stats(v1, v0)
        stats[sp.name] = {
            "H3_Pareto_vs_H0_Static": _ps("H3_TV_SIPP_Pareto", "H0_StaticLTM_SIPP"),
            "H3_Pareto_vs_S0_OrigSIPP": _ps("H3_TV_SIPP_Pareto", "S0_Orig_SIPP"),
            "H4_EA_CPSIPP_vs_H3": _ps("H4_EA_CPSIPP_Full", "H3_TV_SIPP_Pareto"),
            "H4_Full_vs_NoCone": _ps("H4_EA_CPSIPP_Full", "H4_EA_CPSIPP_NoCone"),
            "H4_EA_CPSIPP_vs_S0": _ps("H4_EA_CPSIPP_Full", "S0_Orig_SIPP"),
        }

    payload = {"wall_s": round(time.perf_counter() - t_all, 2), "discrete": d_rows, "continuous": c_rows, "paired_stats": stats}
    (ADAPTIVE_OUT_DIR / "task2_ea_cpsipp_attribution_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 2: `EA-CPSIPP` Time-Varying Integral & Pareto Dominance Mechanism Attribution",
        "",
        f"> 总耗时 `{payload['wall_s']:.1f} s` · 固定同源外生轨迹 · 全量 ZeroCol (`{all(r['zero_col'] for r in c_rows)}`)",
        "",
        "## 一、离散图机制消融（`Official_Map_B` 80 AGVs / `ScaleA_80x60` 400 AGVs）",
        "| 地图 | 机制变体 | 完单均值 | 扩展/次 | CPU (s) | ZeroConf |",
        "|---|---|---:|---:|---:|:---:|",
    ]
    for mn in ("Official_Map_B", "ScaleA_Warehouse_80x60"):
        for m in d_mechs:
            sub = [r for r in d_rows if r["map_name"] == mn and r["mech"] == m]
            md.append(f"| `{mn}` | `{m}` | **{sum(r['completed_tasks'] for r in sub)/len(sub):.1f}** | {sum(r['exp_per_call'] for r in sub)/len(sub):.1f} | {sum(r['cpu_s'] for r in sub)/len(sub):.2f} | `{all(r['zero_conflicts'] for r in sub)}` |")

    md.extend([
        "",
        "## 二、连续物理机制归因（4 未知拓扑 × `[6301..6303]`，`U0` & `U5`）",
        "| 工况 | 机制变体 | 均完工率 | 均停滞 (s) | 搜索 (ms) | 扩展/次 | 墙钟 (s) | ZeroCol |",
        "|---|---|---:|---:|---:|---:|---:|:---:|",
    ])
    for sp in regimes:
        for m in c_mechs:
            sub = [r for r in c_rows if r["regime"] == sp.name and r["mech"] == m]
            md.append(
                f"| `{sp.name}` | `{m}` | **{100*sum(r['comp_rate'] for r in sub)/len(sub):.2f}%** | "
                f"{sum(r['stalled_s'] for r in sub)/len(sub):.1f} | {sum(r['search_ms'] for r in sub)/len(sub):.1f} | "
                f"{sum(r['exp_per_call'] for r in sub)/len(sub):.1f} | {sum(r['wall_s'] for r in sub)/len(sub):.2f} | "
                f"`{all(r['zero_col'] for r in sub)}` |"
            )

    md.extend(["", "## 三、核心机理配对检验 (`mean_diff`, `95% CI`)"])
    for sp in regimes:
        md.append(f"- **`{sp.name}`**: " + " | ".join(f"`{k}`: `{v['mean_diff']:+.4f} {v['ci95']}`" for k, v in stats[sp.name].items()))

    (ADAPTIVE_OUT_DIR / "task2_ea_cpsipp_attribution_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 2 Report -> {ADAPTIVE_OUT_DIR / 'task2_ea_cpsipp_attribution_report.md'}", flush=True)


if __name__ == "__main__":
    main()
