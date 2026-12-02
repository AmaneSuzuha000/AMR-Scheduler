"""Step 2 (`IF-CPSA-CORE-REINTEGRATION-01` Tasks 1 & 2): Runtime Call-Chain Audit & Mechanism Preservation.

1. Audits exact planner backends, Gaussian congestion field radius `(L, T)`, turn cost (`beta`),
   and dynamic priority settings actually executed across past Track A & CARE-RL modules.
2. Implements `UnifiedPlannerBackendMixin` supporting compiled Rust:
   - `C0_Rust_CAStar` (`gamma=0, L=0, T=0`)
   - `C1_Point_CPSAStar_L0T0` (`gamma=4, L=0, T=0` — collapsed Gaussian radius)
   - `C1_Rust_CPSAStar_L1T1` (full CPS-A*: Gaussian `L=1, T=1, sigma=2.0`, `beta=0.5`, `gamma=4.0`, dynamic priority)
   - `S0_Rust_SIPP` (`use_sipp=True`, interval search)
   - `H0_CPS_Guided_SIPP` (`use_sipp=True` + CPS Gaussian field projected via `sync_traffic_weights` into `sipp.rs` `edge_penalty_q3` + turn-calibrated weights!)
3. Verifies mechanism preservation across discrete (`Official_Map_B`, `ScaleA_Warehouse_80x60`)
   and continuous (`Unseen_CrossDock_28x28`, `MovingAI_Warehouse_40x40`) under Step 1 frozen safety.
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
from amr_sched.planners.rust_spacetime_astar import RustSlotField, RustSpaceTimeAStarPlanner
from amr_sched.reservation import Interval
from amr_sched.rust_reservation import RustReservationTable
from experiments.care_rl_scale.collision_broadphase import SpatialEdgeSnapper, SpatialPairBroadphase
from experiments.care_unified_cpsa import UNIFIED_OUT_DIR, assert_unified_non_blind, get_peak_rss_mb
from experiments.care_unified_cpsa.unified_safety import install_unified_safety
from experiments.carl_decision_value.minimal_recovery_learning import Task3RecoverySim
from experiments.carl_decision_value.unseen_topologies import (
    build_scale_a_warehouse_80x60,
    build_unseen_carl_scenario,
)
from experiments.cpsa_scientific_attribution.external_benchmark_pilot import lift_movingai_to_metric_map
from experiments.res_guided_avoidance.geometry_and_shield import CircleState, DT_MICRO
from experiments.stp_research_reset.audit_env import _reserve_exact_span
from experiments.track_r_cpsa.cpsa_pure_runner import (
    enforce_step_mutex_and_sync,
    expand_planned_to_step_positions,
    verify_mapf_trace_safety,
)
from experiments.track_r_cpsa.maps_and_workloads import (
    GridMapSpec,
    build_map_warehouse_40x40,
    build_official_trc_map,
    generate_lifelong_requests,
)
from experiments.track_r_cpsa.rust_sipp_accel import _rust_hold_or_evade


def build_cpsa_runtime_callchain_audit() -> list[dict[str, Any]]:
    """Explicit factual audit of which planners actually ran in previous scripts."""
    return [
        {
            "module": "experiments/cpsa_scientific_attribution/planners_pluggable.py",
            "runtime_planner": "RustCPSAStarGraphPlanner (use_sipp=False) when sub_tick_div=1, OR Python plan_kinodynamic_spacetime_astar",
            "gaussian_L_T": "L=1,T=1 for RustCPSAStarGraphPlanner; point _build_occupancy_counts for PythonKino",
            "turn_cost": "beta=0.5 / turn_cost_s=0.5",
            "dynamic_priority": "Discrete request queue only in Scale A; continuous sim dispatches nearest-idle",
            "gap_note": "Continuous Attribution uses PythonKino (turn/eta faithful, slow >1s/call at N=100)",
        },
        {
            "module": "experiments/cpsa_physical_migration/p3_1_recovery_executor.py & closed_loop_confirmation.py",
            "runtime_planner": "Python plan_kinodynamic_spacetime_astar (since use_kinodynamic_planner=True)",
            "gaussian_L_T": "Point _slot_pressure(occ) ONLY — Rust Gaussian L=1,T=1 field NOT queried by PythonKino",
            "turn_cost": "Yes (turn_cost_s=0.5 in PythonKino)",
            "dynamic_priority": "Partial (wait penalty + ROW rank override)",
            "gap_note": "self.planner (RustCPSAStarGraphPlanner) existed on MultiRobotUnicycleSim but was bypassed by use_kinodynamic_planner=True",
        },
        {
            "module": "experiments/carl_decision_value/dual_track_scalability.py (Scale A)",
            "runtime_planner": "RustSpaceTimeAStarPlanner(use_sipp=False) for CA*/CPS-A*; use_sipp=True for SIPP_Slot & SIPP_PartialCone",
            "gaussian_L_T": "L=0, T=0 (point slot only — Gaussian radius disabled!)",
            "turn_cost": "beta=0.5 for CPS-A*, beta=0.0 for SIPP",
            "dynamic_priority": "Yes (-3.0*slot_Phi - 0.25*age for CPS-A*/SIPP; 0 for CA*)",
            "gap_note": "L=0,T=0 dropped spatial-temporal Gaussian spreading; unequal max_expansions (1500 vs 3500) before Task 1 fix",
        },
        {
            "module": "experiments/care_rl_scale/physical_partial_cone.py",
            "runtime_planner": "Python plan_kinodynamic_spacetime_astar (via P3_1)",
            "gaussian_L_T": "Point _slot_pressure ONLY",
            "turn_cost": "turn_cost_s=0.5",
            "dynamic_priority": "Locked vs unlocked PDG yield priority inside PartialCone",
            "gap_note": "Cone repair used pure Python 12k-expansion A*, causing 250-295s wall time at N=100",
        },
        {
            "module": "experiments/care_rl_scale/collision_broadphase.py (FastPhysicalScaleSim)",
            "runtime_planner": "RustSpaceTimeAStarPlanner(use_sipp=True) for _plan_robot; PythonKino inside PartialCone fallback",
            "gaussian_L_T": "L=0, T=0 AND sipp.rs ignores field on moving edge transitions (wait_steps>0 only)",
            "turn_cost": "0.0 in sipp.rs",
            "dynamic_priority": "PDG lock/wait priority in PartialCone only",
            "gap_note": "Fastest backend used SIPP(L=0,T=0) rather than CPS-A* or CPS-guided SIPP",
        },
    ]


BACKEND_SPECS: dict[str, dict[str, Any]] = {
    "C0_Rust_CAStar": {"use_sipp": False, "L": 0, "T": 0, "alpha": 1.0, "beta": 0.5, "gamma": 0.0, "cps_guide": False, "dyn_prio": False},
    "C1_Point_CPSAStar_L0T0": {"use_sipp": False, "L": 0, "T": 0, "alpha": 1.0, "beta": 0.5, "gamma": 4.0, "cps_guide": False, "dyn_prio": True},
    "C1_Rust_CPSAStar_L1T1": {"use_sipp": False, "L": 1, "T": 1, "alpha": 1.0, "beta": 0.5, "gamma": 4.0, "cps_guide": False, "dyn_prio": True},
    "S0_Rust_SIPP": {"use_sipp": True, "L": 0, "T": 0, "alpha": 1.0, "beta": 0.0, "gamma": 2.5, "cps_guide": False, "dyn_prio": True},
    "H0_CPS_Guided_SIPP": {"use_sipp": True, "L": 1, "T": 1, "alpha": 1.0, "beta": 0.0, "gamma": 3.0, "cps_guide": True, "dyn_prio": True},
}


class UnifiedCPSABackendSim(Task3RecoverySim):
    """Unified Physical Sim executing true compiled Rust CPS-A*, Point CPS-A*, CA*, SIPP, or CPS-Guided Hybrid SIPP."""

    def __init__(
        self,
        mmap: Any,
        backend_name: str,
        *,
        policy_name: str = "Causal_Proactive_P31_Det",
        max_expansions: int = 4500,
        fast_telemetry: bool = True,
        **sim_kw: Any,
    ) -> None:
        self.backend_name = backend_name
        self.spec_b = dict(BACKEND_SPECS[backend_name])
        self.max_expansions_b = int(max_expansions)
        self._rust_backend: RustSpaceTimeAStarPlanner | None = None
        self._rust_field_b: RustSlotField | None = None
        self._pair_bp = SpatialPairBroadphase(cell_m=4.5)
        self._bp_stamp = -999
        self._bp_idx: dict[str, int] = {}
        self.exec_late_density: dict[str, float] = {}
        self.expansions_total = 0
        self.plan_calls_total = 0
        self.search_ns_total = 0
        super().__init__(mmap, policy_name, bundle=None, **sim_kw)
        install_unified_safety(self, install_snapper=True, fast_telemetry=fast_telemetry)
        self._init_rust_backend()

    def _init_rust_backend(self) -> None:
        self._rust_backend = RustSpaceTimeAStarPlanner(
            max_speed=0.85,
            dt=self.plan_dt_s,
            max_expansions=self.max_expansions_b,
            use_sipp=bool(self.spec_b["use_sipp"]),
        )
        self._rust_field_b = self._rust_backend.create_slot_field(
            self.mmap.network,
            spatial_radius_L=int(self.spec_b["L"]),
            temporal_radius_T=int(self.spec_b["T"]),
            sigma_l=2.0,
            sigma_t=2.0,
            lookahead_ks=1,
            lookahead_kt=3,
            slot_delta=3,
            max_track_horizon=self.plan_horizon_ticks * self._sub_tick_div + 40,
            t_start=0,
            time_aware=True,
        )
        for rid, pts in self._active_pts.items():
            self._rust_field_b.add_agv_path(rid, pts, horizon=self.plan_horizon_ticks * self._sub_tick_div)

    def reset(self) -> None:
        self._bp_stamp = -999
        self.exec_late_density = {}
        self.expansions_total = 0
        self.plan_calls_total = 0
        self.search_ns_total = 0
        super().reset()
        if getattr(self, "_rust_backend", None) is not None:
            self._init_rust_backend()

    def _sync_cps_guided_weights(self, t_sub: int) -> None:
        """Project Gaussian `slot_Phi` + execution spillover onto native edge penalties (`sipp.rs L511`)."""
        if not self.spec_b["cps_guide"] or self._rust_backend is None or self._rust_field_b is None:
            return
        w_q3: dict[tuple[str, str], int] = {}
        fld = self._rust_field_b
        late = self.exec_late_density
        for (u, v), _e in self.mmap.network.edges.items():
            phi_v = 0.6 * fld.slot_Phi(v, t_sub) + 0.4 * fld.slot_Phi(v, t_sub + 4)
            ex_v = late.get(v, 0.0)
            score = phi_v + ex_v
            if score > 0.15:
                w_q3[(u, v)] = min(48, int(round(4.0 * score)))
        self._rust_backend.sync_traffic_weights(self.mmap.network, w_q3, cutoff_step=t_sub + 24)

    def _ensure_bp(self) -> None:
        if self._bp_stamp != self.micro_step:
            poses = [(self.robots[r].x, self.robots[r].y, self.robots[r].theta) for r in self.robot_ids]
            self._pair_bp.build(poses)
            self._bp_idx = {r: i for i, r in enumerate(self.robot_ids)}
            self._bp_stamp = self.micro_step

    def get_perceived_circles(self, rid: str, *, clean: bool = False) -> list[CircleState]:
        use_clean = bool(clean or self._force_clean_obs)
        ego = self.robots[rid]
        self._ensure_bp()
        nbrs = self._pair_bp.query_neighbors(ego.x, ego.y, 9.0, exclude_idx=self._bp_idx[rid])
        out: list[CircleState] = []
        for oi in nbrs:
            o = self.robots[self.robot_ids[oi]]
            if self.occluded_los and not self.mmap.has_line_of_sight(ego.x, ego.y, o.x, o.y):
                continue
            nx = float(self.rng.normal(0.0, self.obs_noise_pos_m)) if (self.obs_noise_pos_m > 0 and not use_clean) else 0.0
            ny = float(self.rng.normal(0.0, self.obs_noise_pos_m)) if (self.obs_noise_pos_m > 0 and not use_clean) else 0.0
            nvx = float(self.rng.normal(0.0, self.obs_noise_vel_mps)) if (self.obs_noise_vel_mps > 0 and not use_clean) else 0.0
            nvy = float(self.rng.normal(0.0, self.obs_noise_vel_mps)) if (self.obs_noise_vel_mps > 0 and not use_clean) else 0.0
            ox_hat, oy_hat = o.x + nx, o.y + ny
            ovx_hat, ovy_hat = o.v * math.cos(o.theta) + nvx, o.v * math.sin(o.theta) + nvy
            if self.robust_safety and self.fp.mode == "capsule":
                spd_hat = math.hypot(ovx_hat, ovy_hat)
                if spd_hat > 0.35 and self.obs_noise_vel_mps <= 0.05:
                    ux_h, uy_h = ovx_hat / spd_hat, ovy_hat / spd_hat
                    out.append(CircleState(x=ox_hat + self.fp.half_offset_m * ux_h, y=oy_hat + self.fp.half_offset_m * uy_h, vx=ovx_hat, vy=ovy_hat, radius=self.fp.radius_m))
                    out.append(CircleState(x=ox_hat - self.fp.half_offset_m * ux_h, y=oy_hat - self.fp.half_offset_m * uy_h, vx=ovx_hat, vy=ovy_hat, radius=self.fp.radius_m))
                else:
                    out.append(CircleState(x=ox_hat, y=oy_hat, vx=ovx_hat, vy=ovy_hat, radius=self.fp.max_extent_m))
            else:
                out.append(CircleState(x=ox_hat, y=oy_hat, vx=ovx_hat, vy=ovy_hat, radius=self.fp.radius_m + 0.05))
        for intr in self.intruders:
            if math.hypot(intr.x - ego.x, intr.y - ego.y) <= 9.0:
                if not self.occluded_los or self.mmap.has_line_of_sight(ego.x, ego.y, intr.x, intr.y):
                    out.append(CircleState(intr.x, intr.y, intr.vx, intr.vy, intr.radius))
        return out

    def _plan_robot(self, rid: str, goal_node: str, t_tick: int) -> bool:
        if self._rust_backend is None or self._rust_field_b is None:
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
        self.field.remove_agv(rid)
        self._rust_field_b.remove_agv(rid)
        self._active_pts.pop(rid, None)
        self._active_leg_plans.pop(rid, None)
        lock_len = 2 * div
        plan_rt.reserve_node(start_node, Interval(t_plan_tick, t_plan_tick + lock_len), rid)
        if div > 1:
            self._sub_phys_locks[rid] = (start_node, t_plan_tick, t_plan_tick + lock_len)
        else:
            self._phys_locks[rid] = (start_node, t_plan_tick, t_plan_tick + lock_len)

        self._sync_cps_guided_weights(t_plan_tick)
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
            pl, _ = self._rust_backend.plan_leg(
                self.mmap.network,
                start_node,
                goal_node,
                dep_t,
                plan_rt,
                self._rust_field_b,
                rid,
                min(h_limit, dep_t + 160 * div),
                goal_park_steps=1,
                alpha=float(self.spec_b["alpha"]),
                beta=float(self.spec_b["beta"]),
                gamma=float(self.spec_b["gamma"]),
                collect_blockers=False,
            )
            self.replans += 1
            self.plan_calls_total += 1
            self.expansions_total += int(getattr(self._rust_backend, "last_expansions", 0))
            if pl is not None and pl.nodes:
                dep_used = dep_t
                break
        self.search_ns_total += time.perf_counter_ns() - ts0

        if pl is None or not pl.nodes:
            self.safe_hold_fallbacks += 1
            plan_rt.reserve_node(start_node, Interval(t_plan_tick, t_plan_tick + 3 * div), rid)
            rb.route_nodes = [start_node]
            rb.route_times = [t_tick]
            rb.route_idx = 0
            rb.last_plan_fail_tick = t_tick
            rb.prev_rem_dist_m = 0.0
            self._route_times_sec[rid] = [float(t_plan_tick) * self.plan_dt_s]
            self._active_buf_s[rid] = 0.0
            self.init_plan_failures += 1
            return False

        pts = _reserve_exact_span(
            plan_rt, self.mmap, rid, start_node, dep_used, pl, buffer_ticks=0, sub_tick_div=div, park_until=None
        )
        if self.p3_cfg.use_bay_spur_lock and goal_stem is not None and start_node not in self._spur_nodes[goal_stem]:
            r_stem_node = f"R_{goal_stem}"
            enter_t = next((t_s for n_s, t_s in pts if n_s == r_stem_node), None)
            if enter_t is not None:
                arr_end = int(pl.arrival_steps[-1])
                hold_exit_sub = int(math.ceil(14.0 / self.plan_dt_s))
                plan_rt.reserve_node(r_stem_node, Interval(enter_t, arr_end + hold_exit_sub), rid)

        self.field.add_agv_path(rid, pts)
        self._rust_field_b.add_agv_path(rid, pts, horizon=h_limit)
        self._active_pts[rid] = list(pts)
        self._active_leg_plans[rid] = (start_node, dep_used, pl, 0)
        self._active_buf_s[rid] = 0.0

        w_nodes: list[str] = [start_node]
        w_times_sub: list[int] = [dep_used]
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


def _discrete_backend_worker(args: tuple[str, str, int, int, int]) -> dict[str, Any]:
    bname, map_name, n_agvs, horizon, sd = args
    sd = assert_unified_non_blind(sd)
    spec = BACKEND_SPECS[bname]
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

    planner = RustSpaceTimeAStarPlanner(max_speed=1.0, dt=1.0, max_expansions=3500, use_sipp=bool(spec["use_sipp"]))
    res_table = RustReservationTable.fast()
    plan_h = int(horizon) + 220
    rust_field: RustSlotField = planner.create_slot_field(
        grid.network,
        spatial_radius_L=int(spec["L"]),
        temporal_radius_T=int(spec["T"]),
        sigma_l=2.0,
        sigma_t=2.0,
        lookahead_ks=1,
        lookahead_kt=3,
        slot_delta=3,
        max_track_horizon=plan_h + 10,
        t_start=0,
        time_aware=True,
    )
    plan_steps: dict[str, dict[int, str]] = {a: {0: pos[a]} for a in agv_ids}
    plan_end_t: dict[str, int] = {a: 0 for a in agv_ids}
    for aid in agv_ids:
        res_table.reserve_node(pos[aid], Interval(0, plan_h), aid)

    completed = 0
    total_exp = 0
    plan_calls = 0

    for t in range(horizon):
        if t > 0 and (t % 25 == 0):
            res_table.purge_before(t)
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
            if spec["cps_guide"]:
                w_q3: dict[tuple[str, str], int] = {}
                for (u, v) in grid.network.edges:
                    pv = rust_field.slot_Phi(v, t + 3)
                    if pv > 0.25:
                        w_q3[(u, v)] = min(36, int(round(3.5 * pv)))
                planner.sync_traffic_weights(grid.network, w_q3, cutoff_step=t + 25)
            for aid, _ in need_plan:
                res_table.release_all(aid)
                res_table.reserve_node(pos[aid], Interval(t, min(plan_h, t + 1)), aid)
                rust_field.remove_agv(aid)
            goal_map = dict(need_plan)
            if spec["dyn_prio"]:
                order = sorted(
                    goal_map.keys(),
                    key=lambda a: (
                        abs(GridMapSpec.parse_cell_id(pos[a])[0] - GridMapSpec.parse_cell_id(goal_map[a])[0])
                        + abs(GridMapSpec.parse_cell_id(pos[a])[1] - GridMapSpec.parse_cell_id(goal_map[a])[1])
                        - 0.25 * (t - cur_req[a][3] if cur_req[a] else 0)
                        - 4.0 * rust_field.slot_Phi(pos[a], t),
                        a,
                    ),
                )
            else:
                order = sorted(goal_map.keys())

            for aid in order:
                gl = goal_map[aid]
                p1, _ = planner.plan_leg(
                    grid.network, pos[aid], gl, t, res_table, rust_field, aid, min(plan_h, t + 180),
                    goal_park_steps=2, alpha=float(spec["alpha"]), beta=float(spec["beta"]),
                    gamma=float(spec["gamma"]), collect_blockers=False,
                )
                plan_calls += 1
                total_exp += int(getattr(planner, "last_expansions", 0))
                if p1 is not None:
                    pts1 = expand_planned_to_step_positions(pos[aid], t, p1)
                    pe1 = min(plan_h, pts1[-1][1] + 2)
                    planner.reserve_step_points_indexed(grid.network, res_table, aid, pts1, park_until=pe1)
                    for ns, ss in pts1:
                        plan_steps[aid][ss] = ns
                    plan_end_t[aid] = pts1[-1][1]
                    rust_field.add_agv_path(aid, pts1, horizon=plan_h)
                else:
                    _rust_hold_or_evade(aid, pos[aid], t, plan_h, res_table, grid.network, plan_steps, plan_end_t)

        if t + 1 < horizon:
            enforce_step_mutex_and_sync(agv_ids, pos, grid.network, res_table, plan_steps, plan_end_t, t, plan_h)

    safe_ok, _ = verify_mapf_trace_safety(grid.network, traces)
    return {
        "track": "Discrete",
        "map_name": map_name,
        "n_agvs": n_agvs,
        "backend": bname,
        "seed": sd,
        "completed_tasks": completed,
        "zero_conflicts": bool(safe_ok),
        "exp_per_call": round(float(total_exp) / max(1, plan_calls), 1),
        "cpu_s": round(time.process_time() - c0, 2),
        "wall_s": round(time.perf_counter() - t0, 2),
        "peak_rss_mb": get_peak_rss_mb(),
    }


def _cont_backend_worker(args: tuple[str, str, int]) -> dict[str, Any]:
    bname, sc_name, sd = args
    sd = assert_unified_non_blind(sd)
    if sc_name == "MovingAI_Warehouse_40x40":
        mp = lift_movingai_to_metric_map(build_map_warehouse_40x40(), cell_m=2.6, half_width_m=1.40)
        nr, nt, hz, ekw = 14, 28, 220.0, dict(n_intruders=2, occluded_los=True, disturb_slow_prob=0.16, obs_noise_pos_m=0.06, reservation_lag_s=0.4)
    else:
        mp, nr, nt, hz, ekw = build_unseen_carl_scenario(sc_name)

    t0 = time.perf_counter()
    c0 = time.process_time()
    sim = UnifiedCPSABackendSim(mp, bname, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    res = sim.run_episode(sim.build_controller(), controller_name=f"Preserv_{bname}_{sc_name}")
    min_cl = min(sim._min_clear_samples) if sim._min_clear_samples else res.mean_min_clear_m
    return {
        "track": "Continuous",
        "map_name": sc_name,
        "n_robots": nr,
        "backend": bname,
        "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "zero_collisions": bool(res.zero_collisions),
        "min_clear_m": round(float(min_cl), 4),
        "search_ms_total": round(sim.search_ns_total / 1e6, 2),
        "exp_per_call": round(float(sim.expansions_total) / max(1, sim.plan_calls_total), 1),
        "wall_s": round(time.perf_counter() - t0, 2),
        "cpu_s": round(time.process_time() - c0, 2),
        "peak_rss_mb": get_peak_rss_mb(),
    }


def main() -> None:
    UNIFIED_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()
    audit_rows = build_cpsa_runtime_callchain_audit()

    print("=== [Reintegration Tasks 1 & 2] Discrete & Continuous CPS-A* Mechanism Preservation ===", flush=True)
    backends = tuple(BACKEND_SPECS.keys())
    d_jobs = [
        (b, "Official_Map_B", 80, 300, sd) for b in backends for sd in (6001, 6002)
    ] + [
        (b, "ScaleA_Warehouse_80x60", 400, 300, 6001) for b in backends
    ]
    c_jobs = [
        (b, sc, sd) for sc in ("Unseen_CrossDock_28x28", "MovingAI_Warehouse_40x40") for b in backends for sd in (6301, 6302)
    ]
    d_rows, c_rows = [], []
    with ProcessPoolExecutor(max_workers=6) as pool:
        fd = {pool.submit(_discrete_backend_worker, j): "d" for j in d_jobs}
        fc = {pool.submit(_cont_backend_worker, j): "c" for j in c_jobs}
        for f in as_completed(list(fd.keys()) + list(fc.keys())):
            r = f.result()
            if f in fd:
                d_rows.append(r)
            else:
                c_rows.append(r)

    payload = {
        "wall_s": round(time.perf_counter() - t_all, 2),
        "runtime_callchain_audit": audit_rows,
        "discrete_preservation": d_rows,
        "continuous_preservation": c_rows,
    }
    (UNIFIED_OUT_DIR / "cpsa_runtime_audit_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Reintegration Tasks 1 & 2: CPS-A* Runtime Call-Chain Audit & Mechanism Preservation",
        "",
        f"> 严格执行于统一冻结护盾（`unified_safety_manifest.json`） · 总耗时 `{payload['wall_s']:.1f} s`",
        "",
        "## 一、代码级实际规划器调用链审计（Empirical Call-Chain Audit）",
        "| 历史模块 | 实际运行规划器 | 高斯拥堵场 `(L, T)` | 转弯惩罚 | 动态优先级 | 关键发现 |",
        "|---|---|---|---|---|---|",
    ]
    for a in audit_rows:
        md.append(f"| `{a['module'].split('/')[-1]}` | `{a['runtime_planner']}` | {a['gaussian_L_T']} | {a['turn_cost']} | {a['dynamic_priority']} | {a['gap_note']} |")

    md.extend([
        "",
        "## 二、CPS-A* 四大机制独立保留对照（离散图 `Official_Map_B` 80车 / `ScaleA_80x60` 400车）",
        "| 地图 (AGVs) | 后端机制 | 完单均值 | 扩展/次 | CPU (s) | ZeroConf |",
        "|---|---|---:|---:|---:|:---:|",
    ])
    for m_n, ag in (("Official_Map_B", 80), ("ScaleA_Warehouse_80x60", 400)):
        for b in backends:
            sub = [r for r in d_rows if r["map_name"] == m_n and r["backend"] == b]
            md.append(
                f"| `{m_n}` ({ag}) | `{b}` | **{sum(r['completed_tasks'] for r in sub)/len(sub):.1f}** | "
                f"{sum(r['exp_per_call'] for r in sub)/len(sub):.1f} | {sum(r['cpu_s'] for r in sub)/len(sub):.2f} | `{all(r['zero_conflicts'] for r in sub)}` |"
            )

    md.extend([
        "",
        "## 三、CPS-A* 四大机制连续物理执行对照（统一最终扫掠护盾）",
        "| 连续场景 | 后端机制 | 均完工率 | 均停滞 (s) | 搜索耗时 (ms) | 扩展/次 | ZeroCol |",
        "|---|---|---:|---:|---:|---:|:---:|",
    ])
    for sc in ("Unseen_CrossDock_28x28", "MovingAI_Warehouse_40x40"):
        for b in backends:
            sub = [r for r in c_rows if r["map_name"] == sc and r["backend"] == b]
            md.append(
                f"| `{sc}` | `{b}` | **{100*sum(r['comp_rate'] for r in sub)/len(sub):.2f}%** | "
                f"{sum(r['stalled_s'] for r in sub)/len(sub):.1f} | {sum(r['search_ms_total'] for r in sub)/len(sub):.1f} | "
                f"{sum(r['exp_per_call'] for r in sub)/len(sub):.1f} | `{all(r['zero_collisions'] for r in sub)}` |"
            )
    (UNIFIED_OUT_DIR / "cpsa_runtime_audit_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Step 2 CPS-A* Runtime Audit -> {UNIFIED_OUT_DIR / 'cpsa_runtime_audit_report.md'}", flush=True)


if __name__ == "__main__":
    main()
