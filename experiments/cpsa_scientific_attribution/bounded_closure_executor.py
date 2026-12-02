"""Task 2: Bounded Physical Foundation Closure (`Workshop` & `topo4 narrow_spine`).

Strictly bounded to the 3 authorized fixes extending `P3_1_PhysicalRecoverySim`:
  1. Occupancy-based swept-envelope `BayLock` release (replacing fixed `arr_end + 14.0 s` over-hold
     and over-broad outer-trunk ROW freezing, while strictly keeping spur mutual exclusion).
  2. Narrow-corridor spillover & feeder-throat liveness protection (keeping wider upstream
     staging rather than choking `cap=1` narrow feeder mouths, plus safe `pickup == dropoff` finish).
  3. Physical-occupancy-protected replanning & monotonic ETA synchronization (protecting ego's
     real swept footprint and active corridor reservations on failed replan searches).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import pathlib
import sys
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.planners.base import PlannedPath
from amr_sched.reservation import Interval
from experiments.cpsa_physical_migration.p3_1_recovery_executor import (
    P3_1Config,
    P3_1_PhysicalRecoverySim,
)
from experiments.cpsa_physical_migration.unified_cpsa_executor import UnifiedCPSAPhysicalSim
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO
from experiments.res_guided_avoidance.metric_world import MetricMap, MultiRobotUnicycleSim
from experiments.stp_research_reset.audit_env import _reserve_exact_span


@dataclass(frozen=True)
class BoundedClosureConfig:
    """Ablatable switches isolating each of the 3 bounded Task 2 fixes."""

    use_occupancy_bay_release: bool = True
    use_narrow_spillover_guard: bool = True
    use_occupancy_protected_eta: bool = True
    # Base P3.1 parameters held fixed
    use_bay_spur_lock: bool = True
    rq_force_cap1: bool = False
    dw_force_cap1: bool = True
    bay_clear_margin_m: float = 0.55


class BoundedClosureSim(P3_1_PhysicalRecoverySim):
    """P3.1 extension implementing strictly bounded Task 2 physical closure fixes."""

    def __init__(
        self,
        mmap: MetricMap,
        closure_cfg: BoundedClosureConfig = BoundedClosureConfig(),
        **sim_kw: Any,
    ) -> None:
        self.closure_cfg = closure_cfg
        rec_cfg = P3_1Config(
            use_bay_spur_lock=closure_cfg.use_bay_spur_lock,
            rq_force_cap1=closure_cfg.rq_force_cap1,
            dw_force_cap1=closure_cfg.dw_force_cap1,
            enable_l2_local_repair=True,
            enable_l3_coop_recovery=True,
        )
        self._bay_hold_windows: dict[str, tuple[str, str, int, int]] = {}
        self.bay_early_releases: int = 0
        self.spillover_holds: int = 0
        self.eta_occ_protections: int = 0
        self.failure_event_counts: dict[str, int] = {}
        super().__init__(mmap, rec_cfg, **sim_kw)

    def reset(self) -> None:
        self._bay_hold_windows = {}
        self.bay_early_releases = 0
        self.spillover_holds = 0
        self.eta_occ_protections = 0
        self.failure_event_counts = {
            "dynamic_intruder": 0,
            "mutual_wait": 0,
            "station_service_exit_conflict": 0,
            "queue_spillover": 0,
            "physical_infeasible": 0,
        }
        super().reset()

    def _is_robot_physically_outside_spur(self, rid: str, stem: str) -> bool:
        """Check swept-envelope clearance outside `R_stem` + uncertainty margin."""
        rb = self.robots[rid]
        if rb.service_rem_s > 0.0:
            return False
        if rb.cur_node in self._spur_nodes.get(stem, set()) and rb.cur_node != f"R_{stem}":
            return False
        r_nd = self.mmap.network.node(f"R_{stem}")
        j_id = self._spur_junction.get(stem)
        clear_thresh = 1.25 + float(getattr(self, "obs_noise_pos_m", 0.0)) + self.closure_cfg.bay_clear_margin_m
        dist_r = math.hypot(rb.x - r_nd.x, rb.y - r_nd.y)
        if dist_r < clear_thresh:
            return False
        if j_id is not None:
            j_nd = self.mmap.network.node(j_id)
            if math.hypot(rb.x - j_nd.x, rb.y - j_nd.y) <= math.hypot(r_nd.x - j_nd.x, r_nd.y - j_nd.y):
                return True
        return rb.cur_node not in self._spur_nodes.get(stem, set())

    def _release_cleared_bay_holds(self) -> None:
        """Release remaining `R_stem` reservation tail once robot physically clears spur envelope."""
        if not self.closure_cfg.use_occupancy_bay_release or not self._bay_hold_windows:
            return
        plan_rt = self.active_res_table
        now_sub = int(math.floor(self.t_s / self.plan_dt_s))
        for rid in list(self._bay_hold_windows):
            r_node, stem, enter_sub, hold_end_sub = self._bay_hold_windows[rid]
            if now_sub >= hold_end_sub:
                del self._bay_hold_windows[rid]
                continue
            rb = self.robots[rid]
            if rb.phase != "to_dropoff" and rb.phase != "idle":
                # Still heading to pickup or servicing spur
                continue
            # Also confirm ego is NOT targeting a dropoff back inside that same stem
            if rb.cur_task is not None and rb.phase == "to_dropoff" and rb.cur_task.dropoff in self._spur_nodes.get(stem, set()):
                continue
            if self._is_robot_physically_outside_spur(rid, stem):
                rel_from = max(enter_sub, now_sub + 1)
                if rel_from < hold_end_sub:
                    plan_rt.release_node(r_node, Interval(rel_from, hold_end_sub), rid)
                    self.bay_early_releases += 1
                del self._bay_hold_windows[rid]

    def _plan_robot(self, rid: str, goal_node: str, t_tick: int) -> bool:
        """Override with Fix 1 (tracked BayLock release), Fix 2 (same-node guard), Fix 3 (snapshot restore)."""
        rb = self.robots[rid]
        start_node = self._nearest_node(rb.x, rb.y)
        rb.cur_node = start_node

        # Fix 2a: clean completion transition if dropoff == pickup upon idle/service completion
        if self.closure_cfg.use_narrow_spillover_guard and start_node == goal_node and rb.service_rem_s <= 0.0:
            pl_stay = PlannedPath(nodes=[goal_node], arrival_steps=[int(t_tick) * self._sub_tick_div + 1], wait_steps=1)
            plan_rt = self.active_res_table
            div = self._sub_tick_div
            t_sub = int(t_tick) * div
            plan_rt.release_all(rid)
            self.field.remove_agv(rid)
            pts = _reserve_exact_span(plan_rt, self.mmap, rid, start_node, t_sub, pl_stay, buffer_ticks=0, sub_tick_div=div, park_until=None)
            self.field.add_agv_path(rid, pts)
            self._active_pts[rid] = list(pts)
            rb.route_nodes = [start_node]
            rb.route_times = [t_tick]
            rb.route_idx = 0
            self._route_times_sec[rid] = [float(t_sub) * self.plan_dt_s]
            return True

        # Fix 3: snapshot prior valid reservations before release so failed search never strips protection
        plan_rt = self.active_res_table
        old_pts = list(self._active_pts.get(rid, ()))
        old_route = list(rb.route_nodes)
        old_times = list(rb.route_times)
        old_times_s = list(self._route_times_sec.get(rid, ()))
        old_idx = rb.route_idx

        # Track whether a spur lock is about to be created
        goal_stem = self._node_to_spur.get(goal_node)
        ok = super()._plan_robot(rid, goal_node, t_tick)

        if not ok and self.closure_cfg.use_occupancy_protected_eta and old_pts:
            # Restore surviving future reservations + current swept footprint node lock cleanly
            now_sub = int(t_tick) * self._sub_tick_div
            kept = [(n, ts) for (n, ts) in old_pts if ts >= now_sub]
            if kept:
                self.planner.reserve_step_points_indexed(plan_rt, rid, kept, park_until=None)
                self.field.add_agv_path(rid, kept)
                self._active_pts[rid] = kept
                self.eta_occ_protections += 1
                rb.route_nodes = old_route
                rb.route_times = old_times
                rb.route_idx = min(old_idx, max(0, len(old_route) - 1))
                self._route_times_sec[rid] = old_times_s
        elif ok and self.closure_cfg.use_occupancy_bay_release and self.p3_cfg.use_bay_spur_lock:
            if goal_stem is not None and start_node not in self._spur_nodes[goal_stem]:
                r_node = f"R_{goal_stem}"
                pts = self._active_pts.get(rid, ())
                enter_t = next((ts for ns, ts in pts if ns == r_node), None)
                pl_info = self._active_leg_plans.get(rid)
                if enter_t is not None and pl_info is not None:
                    arr_end = int(pl_info[2].arrival_steps[-1])
                    hold_exit_sub = int(math.ceil(14.0 / self.plan_dt_s))
                    self._bay_hold_windows[rid] = (r_node, goal_stem, int(enter_t), int(arr_end + hold_exit_sub))
        return ok

    def apply_right_of_way_gate(self, rid: str, v_req: float, w_req: float) -> tuple[float, float]:
        """Fix 1b + Fix 2b: enforce bay mutual exclusion WITHOUT choking upstream trunks unnecessarily."""
        if not self.closure_cfg.use_occupancy_bay_release and not self.closure_cfg.use_narrow_spillover_guard:
            return super().apply_right_of_way_gate(rid, v_req, w_req)

        # Call base ExecutionAuditSim ROW gate (skipping UnifiedCPSAPhysicalSim's rigid 3.8-6.2m spur gate)
        v_out, w_out = super(UnifiedCPSAPhysicalSim, self).apply_right_of_way_gate(rid, v_req, w_req)
        if not self.p3_cfg.use_bay_spur_lock or not self._node_to_spur:
            return v_out, w_out
        rb = self.robots[rid]
        if rb.phase == "idle" or not rb.route_nodes:
            return v_out, w_out
        rem = rb.route_nodes[rb.route_idx :]
        # Inspect ONLY spurs whose entry is within the immediate next 3 hops (avoids freezing trunk traffic far upstream)
        near_rem = rem[:3]
        for stem, members in self._spur_nodes.items():
            if rb.cur_node in members:
                continue
            if any(nd in members for nd in near_rem):
                occ = self._active_spur_occupants(stem, exclude_rid=rid)
                if occ:
                    r_nd = self.mmap.network.node(f"R_{stem}")
                    dist_r = math.hypot(rb.x - r_nd.x, rb.y - r_nd.y)
                    # Wait strictly just outside junction mouth (2.4..3.8 m) rather than 6.2 m out in main trunk
                    if 2.4 <= dist_r <= 3.85:
                        self.spur_gate_holds += 1
                        self.failure_event_counts["station_service_exit_conflict"] += 1
                        return 0.0, 0.0
                    if self.closure_cfg.use_narrow_spillover_guard and dist_r < 2.4:
                        # Never enter an occupied spur past mouth
                        self.spur_gate_holds += 1
                        return 0.0, 0.0
        return v_out, w_out

    def step(self, controller_fn, *, controller_name: str = "controller") -> bool:
        done = super().step(controller_fn, controller_name=controller_name)
        self._release_cleared_bay_holds()
        # Lightweight causal stall attribution for Task 2 failure taxonomy
        stall_req = int(round(self.rec_cfg.stall_trigger_s / DT_MICRO))
        for rid in self.robot_ids:
            rb = self.robots[rid]
            if rb.phase == "idle" or rb.service_rem_s > 0.0:
                continue
            if self._stall_ticks.get(rid, 0) == stall_req:
                blk_nd, peers, intr_near = self._detect_local_blocked_targets(rid)
                if intr_near:
                    self.failure_event_counts["dynamic_intruder"] += 1
                elif rb.cur_node in self._node_to_spur or (blk_nd and blk_nd in self._node_to_spur):
                    self.failure_event_counts["station_service_exit_conflict"] += 1
                elif peers:
                    if len(peers) >= 2:
                        self.failure_event_counts["queue_spillover"] += 1
                    else:
                        self.failure_event_counts["mutual_wait"] += 1
                else:
                    self.failure_event_counts["physical_infeasible"] += 1
        return done
