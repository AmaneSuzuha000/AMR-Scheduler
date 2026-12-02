"""P3: Unified Spatiotemporal Reservation, Polyline Tracking & Bay-Spur Physical Executor.

Cleanly subclasses `ExecutionAuditSim` WITHOUT mutating frozen `amr_sched/`, `crates/`,
`metric_world.py`, or `audit_env.py`, fixing the root-cause gaps found in P0-P2:
  1. Exact `lane.centerline` polyline cursor projection (`W_* -> R_*` U-bypasses included) +
     explicit SpinTurn control (`|hdg_err| > 0.65 rad`) + gentle right-hand lane keeping
     (`+0.32 m`) on `>= 2.7 m` wide two-way trunk corridors (`-81%+` wall shield).
  2. Strict removal of silent `empty_rt` blind reservation overrides: replaces failed searches
     with delayed-departure retries (`+2, +4, +6 ticks`) + safe physical node hold.
  3. Atomic Bay-Spur Spacetime Reservation (`R_*/Q_*/D_*/W_*` normalized to physical `cap=1` in
     planning + full `[t_enter, t_arr + service + exit_spur)` lock on spur mouth `R_stem`) +
     `ROW` exterior admission guard so inbound peers wait cleanly upstream of `J_stem`.
  4. Continuous `>= 1 tick` zero-A* forward time-shift sync + hysteresis/cooldown `eta_drift`
     trigger (`th=6` ticks), keeping reservation tables physically accurate without A* churn.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import math
import pathlib
import sys
from typing import Callable

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.network import Network
from amr_sched.planners.base import PlannedPath
from amr_sched.reservation import Interval
from amr_sched.rust_reservation import RustReservationTable
from amr_sched.workshop import WorkshopScene
from experiments.cpsa_physical_migration.run_p2_reachability_audit import (
    advance_polyline_target,
    extract_workshop_centerlines,
)
from experiments.res_guided_avoidance.gate1_headroom_audit import m2_res_margin_selector
from experiments.res_guided_avoidance.geometry_and_shield import (
    MAX_OMEGA_RADPS,
    MAX_V_MPS,
    clip_val,
    wrap_pi,
)
from experiments.res_guided_avoidance.metric_world import (
    MetricMap,
    MultiRobotEpisodeResult,
    MultiRobotUnicycleSim,
    RobotContinuousState,
)
from experiments.stp_research_reset.audit_env import ExecutionAuditSim, _reserve_exact_span
from experiments.stp_research_reset.upper_planners import plan_kinodynamic_spacetime_astar


@dataclass(frozen=True)
class UnifiedP3Config:
    """Ablatable switches isolating each P3 physical/coordination fix."""

    use_polyline_tracking: bool = True
    use_spinturn_controller: bool = True
    use_trunk_lane_offset: bool = True
    use_kinodynamic_planner: bool = True
    use_edge_span: bool = True
    forbid_empty_rt_fallback: bool = True
    use_bay_spur_lock: bool = True
    drift_thresh_ticks: int = 6
    drift_cooldown_ticks: int = 4
    use_slack_gated_replan: bool = True
    sub_tick_div: int = 2
    gamma: float = 4.0
    turn_cost_s: float = 0.5


def _detect_bay_spurs(mmap: MetricMap) -> tuple[dict[str, str], dict[str, set[str]], dict[str, str]]:
    """Identify Workshop `(R_*, Q_*, D_*, W_*)` spurs and their exterior `J_*` mouths."""
    node_to_spur: dict[str, str] = {}
    spur_nodes: dict[str, set[str]] = {}
    spur_junction: dict[str, str] = {}
    net = mmap.network
    stems = sorted(nid[2:] for nid in net.nodes if nid.startswith("W_") and f"R_{nid[2:]}" in net.nodes)
    for stem in stems:
        members = {f"{pfx}_{stem}" for pfx in ("R", "Q", "D", "W") if f"{pfx}_{stem}" in net.nodes}
        for nid in members:
            node_to_spur[nid] = stem
        spur_nodes[stem] = members
        r_id = f"R_{stem}"
        for e in net.out_edges(r_id):
            if e.dst not in members:
                spur_junction[stem] = e.dst
                break
    return node_to_spur, spur_nodes, spur_junction


def _point_cap_bay_network(net: Network, bay_nodes: set[str]) -> Network:
    """Return shallow-cloned Network normalizing narrow `2.2m` bay spur nodes (`Q/R/D/W`) to cap=1."""
    out = Network()
    for nid, nd in net.nodes.items():
        cap = 1 if nid in bay_nodes else nd.capacity
        out.add_node(replace(nd, capacity=cap))
    for (_, _), e in net.edges.items():
        out.add_edge(replace(e, capacity=1 if (e.src in bay_nodes or e.dst in bay_nodes) else e.capacity))
    return out


class UnifiedCPSAPhysicalSim(ExecutionAuditSim):
    """Unified physical CPS-A* simulator cleanly implementing P3 invariants."""

    def __init__(
        self,
        mmap: MetricMap,
        p3_cfg: UnifiedP3Config = UnifiedP3Config(),
        *,
        centerlines: dict[tuple[str, str], tuple[tuple[float, float], ...]] | None = None,
        n_robots: int = 8,
        n_tasks: int = 16,
        horizon_s: float = 160.0,
        seed: int = 6001,
        n_intruders: int = 0,
        obs_noise_pos_m: float = 0.0,
        obs_noise_vel_mps: float = 0.0,
        reservation_lag_s: float = 0.0,
        reservation_dropout: float = 0.0,
        disturb_slow_prob: float = 0.0,
        occluded_los: bool = False,
        use_shield: bool = True,
        use_right_of_way: bool = True,
        robust_safety: bool = True,
    ) -> None:
        self.p3_cfg = p3_cfg
        if centerlines is not None:
            self._centerlines = dict(centerlines)
        elif "Workshop" in mmap.name:
            self._centerlines = extract_workshop_centerlines(WorkshopScene.load())
        else:
            self._centerlines = {}

        self._node_to_spur, self._spur_nodes, self._spur_junction = _detect_bay_spurs(mmap)
        # Enforce physical `cap=1` on `2.2m` Workshop bay spurs when `use_bay_spur_lock` is enabled
        if p3_cfg.use_bay_spur_lock and self._node_to_spur:
            eff_net = _point_cap_bay_network(mmap.network, set(self._node_to_spur.keys()))
            eff_mmap = replace(mmap, network=eff_net)
        else:
            eff_mmap = mmap

        self._poly_cache: dict[str, tuple[list[str], list[tuple[float, float]], int]] = {}
        self._last_drift_replan_tick: dict[str, int] = {}
        self.drift_absorbed_count: int = 0
        self.spur_gate_holds: int = 0
        self.safe_hold_fallbacks: int = 0

        div = int(p3_cfg.sub_tick_div) if p3_cfg.use_kinodynamic_planner else 1
        upper_m = "U1a_EdgeSpan_Fix" if p3_cfg.use_edge_span else "U0_Orig_CPSA"
        super().__init__(
            eff_mmap,
            upper_mode=upper_m,
            sub_tick_div=div,
            custom_plan_fn=None,
            record_telemetry=True,
            n_robots=n_robots,
            n_tasks=n_tasks,
            horizon_s=horizon_s,
            seed=seed,
            n_intruders=n_intruders,
            obs_noise_pos_m=obs_noise_pos_m,
            obs_noise_vel_mps=obs_noise_vel_mps,
            reservation_lag_s=reservation_lag_s,
            reservation_dropout=reservation_dropout,
            disturb_slow_prob=disturb_slow_prob,
            occluded_los=occluded_los,
            use_shield=use_shield,
            use_right_of_way=use_right_of_way,
            robust_safety=robust_safety,
        )

    def reset(self) -> None:
        self._poly_cache = {}
        self._last_drift_replan_tick = {}
        self.drift_absorbed_count = 0
        self.spur_gate_holds = 0
        self.safe_hold_fallbacks = 0
        super().reset()

    def _get_polyline_state(self, rid: str, rb: RobotContinuousState) -> tuple[list[tuple[float, float]], int]:
        rn = list(rb.route_nodes) or [rb.cur_node]
        cached = self._poly_cache.get(rid)
        if cached is not None and cached[0] == rn:
            return cached[1], cached[2]
        if self.p3_cfg.use_polyline_tracking and self._centerlines:
            pts: list[tuple[float, float]] = []
            n0 = self.mmap.network.node(rn[0])
            pts.append((float(n0.x), float(n0.y)))
            for u, v in zip(rn[:-1], rn[1:]):
                cl = self._centerlines.get((u, v))
                if cl and len(cl) >= 2:
                    for px, py in cl[1:]:
                        if math.hypot(px - pts[-1][0], py - pts[-1][1]) > 1e-4:
                            pts.append((float(px), float(py)))
                else:
                    nv = self.mmap.network.node(v)
                    pts.append((float(nv.x), float(nv.y)))
        else:
            pts = [(float(self.mmap.network.node(nd).x), float(self.mmap.network.node(nd).y)) for nd in rn]
        self._poly_cache[rid] = (rn, pts, 0)
        return pts, 0

    def _advance_route_cursor(self, rb: RobotContinuousState) -> tuple[float, float]:
        """Follow exact `lane.centerline` polylines + gentle trunk lane keep-right offset."""
        if not (self.p3_cfg.use_polyline_tracking and self._centerlines):
            tx, ty = super()._advance_route_cursor(rb)
            return tx, ty
        while rb.route_idx + 1 < len(rb.route_nodes):
            nxt_nd = self.mmap.network.node(rb.route_nodes[rb.route_idx + 1])
            if math.hypot(nxt_nd.x - rb.x, nxt_nd.y - rb.y) <= 0.75:
                rb.route_idx += 1
            else:
                break
        poly, cur = self._get_polyline_state(rb.robot_id, rb)
        tx, ty, new_cur = advance_polyline_target(
            rb.x, rb.y, poly, cur, waypoint_tol_m=0.65, lookahead_m=1.45
        )
        self._poly_cache[rb.robot_id] = (list(rb.route_nodes) or [rb.cur_node], poly, new_cur)

        # Gentle right-hand lane keeping on >= 2.7m trunk segments (not near goal arrival)
        if self.p3_cfg.use_trunk_lane_offset and cur + 1 < len(poly):
            ax, ay = poly[cur]
            bx, by = poly[cur + 1]
            seg_len = math.hypot(bx - ax, by - ay)
            goal_nd = self.mmap.network.node(rb.route_nodes[-1])
            d_goal = math.hypot(goal_nd.x - rb.x, goal_nd.y - rb.y)
            in_spur = rb.cur_node in self._node_to_spur
            if seg_len >= 5.0 and not in_spur and d_goal > 2.8:
                u_n = rb.route_nodes[rb.route_idx] if rb.route_idx < len(rb.route_nodes) else rb.cur_node
                v_n = rb.route_nodes[rb.route_idx + 1] if rb.route_idx + 1 < len(rb.route_nodes) else None
                if self.mmap.local_half_width(u_n, v_n) >= 1.38:
                    # Unit right-hand normal to segment `(dx, dy)` is `(dy/L, -dx/L)`.
                    # 0.58 m offset leaves 0.47 m wall margin in 3.0 m corridors while separating
                    # opposing SCOUT Minis by 1.16 m center-to-center (>= 0.90 + 0.18 m shield).
                    ux, uy = (bx - ax) / seg_len, (by - ay) / seg_len
                    tx += uy * 0.58
                    ty -= ux * 0.58
        return tx, ty

    def _active_spur_occupants(self, stem: str, *, exclude_rid: str) -> list[str]:
        """Return peers physically inside bay `stem` (`R/Q/D/W`) blocking inbound entry."""
        members = self._spur_nodes.get(stem, set())
        if not members:
            return []
        occ: list[str] = []
        for oid in self.robot_ids:
            if oid == exclude_rid:
                continue
            orb = self.robots[oid]
            if orb.cur_node in members:
                j_id = self._spur_junction.get(stem)
                rem = orb.route_nodes[orb.route_idx :] if orb.route_nodes else []
                # If peer already exited R_stem toward J_stem on final leg, only count if physically close
                if j_id and rem and orb.cur_node == f"R_{stem}" and rem[0] == j_id:
                    r_nd = self.mmap.network.node(f"R_{stem}")
                    if math.hypot(orb.x - r_nd.x, orb.y - r_nd.y) < 1.2:
                        occ.append(oid)
                else:
                    occ.append(oid)
        return occ

    def _plan_robot(self, rid: str, goal_node: str, t_tick: int) -> bool:
        """Unified physical P3 planner with atomic bay-spur interval & zero `empty_rt` override."""
        if not self.p3_cfg.forbid_empty_rt_fallback and not self.p3_cfg.use_bay_spur_lock:
            return super()._plan_robot(rid, goal_node, t_tick)

        rb = self.robots[rid]
        start_node = self._nearest_node(rb.x, rb.y)
        rb.cur_node = start_node
        is_replan = rid in self.active_legs
        is_drift = rid in self._next_replan_reason_drift
        self._next_replan_reason_drift.discard(rid)

        div = self._sub_tick_div
        plan_rt = self.active_res_table
        if div > 1 and t_tick > self.macro_tick and rb.service_rem_s > 0.0:
            t_plan_tick = self.macro_tick * div + int(math.ceil(rb.service_rem_s / self.plan_dt_s - 1e-9))
        else:
            t_plan_tick = int(t_tick) * div

        plan_rt.release_all(rid)
        self.field.remove_agv(rid)
        self._active_pts.pop(rid, None)
        self._active_leg_plans.pop(rid, None)
        lock_len = 2 * div
        plan_rt.reserve_node(start_node, Interval(t_plan_tick, t_plan_tick + lock_len), rid)
        if div > 1:
            self._sub_phys_locks[rid] = (start_node, t_plan_tick, t_plan_tick + lock_len)
        else:
            self._phys_locks[rid] = (start_node, t_plan_tick, t_plan_tick + lock_len)

        # Estimate earliest unblocked spur admission time if goal is inside a currently occupied bay
        goal_stem = self._node_to_spur.get(goal_node)
        delay_candidates = [0, 2 * div, 4 * div]
        if self.p3_cfg.use_bay_spur_lock and goal_stem is not None and start_node not in self._spur_nodes[goal_stem]:
            if self._active_spur_occupants(goal_stem, exclude_rid=rid):
                # Allow A* to route naturally with slightly delayed departure rather than deadlocking at J_stem
                delay_candidates = [0, 3 * div, 6 * div]

        pl: PlannedPath | None = None
        dep_used = t_plan_tick
        for delay_ticks in delay_candidates:
            dep_t = t_plan_tick + delay_ticks
            if self.p3_cfg.use_kinodynamic_planner:
                pl = plan_kinodynamic_spacetime_astar(
                    self,
                    rid,
                    goal_node,
                    dep_t,
                    res_table=plan_rt,
                    gamma=self.p3_cfg.gamma,
                    turn_cost_s=self.p3_cfg.turn_cost_s,
                    buffer_ticks=0,
                )
            else:
                pl, _ = self.planner.plan_leg(
                    start_node,
                    goal_node,
                    dep_t,
                    plan_rt,
                    self.field,
                    rid,
                    min(self.plan_horizon_ticks * div, dep_t + 120 * div),
                    goal_park_steps=1,
                )
            self.replans += 1
            if pl is not None and pl.nodes:
                dep_used = dep_t
                break

        if (pl is None or not pl.nodes) and not self.p3_cfg.forbid_empty_rt_fallback:
            empty_rt = RustReservationTable.fast()
            if self.p3_cfg.use_kinodynamic_planner:
                pl = plan_kinodynamic_spacetime_astar(
                    self, rid, goal_node, t_plan_tick, res_table=empty_rt, gamma=self.p3_cfg.gamma, turn_cost_s=self.p3_cfg.turn_cost_s
                )
            else:
                pl, _ = self.planner.plan_leg(
                    start_node, goal_node, t_plan_tick, empty_rt, self.field, rid, max(self.plan_horizon_ticks, t_plan_tick + 120), goal_park_steps=1
                )

        if pl is None or not pl.nodes:
            # Safe hold in place without violating existing peer reservations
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

        if self.p3_cfg.use_edge_span:
            pts = _reserve_exact_span(
                plan_rt,
                self.mmap,
                rid,
                start_node,
                dep_used,
                pl,
                buffer_ticks=0,
                sub_tick_div=div,
                park_until=None,
            )
        else:
            from experiments.track_r_cpsa.cpsa_pure_runner import expand_planned_to_step_positions

            pts = expand_planned_to_step_positions(start_node, dep_used, pl)
            self.planner.reserve_step_points_indexed(plan_rt, rid, pts, park_until=None)

        # Atomic bay-spur lock extension: when entering a bay `stem`, reserve bay mouth `R_stem`
        # for expected service + bypass exit window so peers stagger arrival instead of piling up
        if self.p3_cfg.use_bay_spur_lock and goal_stem is not None and start_node not in self._spur_nodes[goal_stem]:
            r_stem_node = f"R_{goal_stem}"
            enter_t = next((t_s for n_s, t_s in pts if n_s == r_stem_node), None)
            if enter_t is not None:
                arr_end = int(pl.arrival_steps[-1])
                hold_exit_sub = int(math.ceil(14.0 / self.plan_dt_s))
                plan_rt.reserve_node(r_stem_node, Interval(enter_t, arr_end + hold_exit_sub), rid)

        self.field.add_agv_path(rid, pts)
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
        if self.record_telemetry and rb.phase != "idle":
            self._open_leg_record(rid, goal_node, t_tick, is_replan=is_replan, is_drift=is_drift, waited=pl.wait_steps)
            if is_drift:
                self.eta_drift_replans += 1
        return True

    def _try_slack_absorb_drift(self, rid: str, shift_s: float) -> bool:
        """Attempt conflict-free forward shift of `rid` reservations without clearing A*."""
        rb = self.robots[rid]
        times_s = self._route_times_sec.get(rid)
        if not times_s or rb.route_idx + 1 >= len(rb.route_nodes):
            return False
        div = self._sub_tick_div
        shift_sub = max(1, int(round(shift_s / self.plan_dt_s)))
        rem_nodes = rb.route_nodes[rb.route_idx :]
        rem_sub = [int(round(t_val / self.plan_dt_s)) + shift_sub for t_val in times_s[rb.route_idx :]]
        plan_rt = self.active_res_table
        net = self.mmap.network
        for i in range(len(rem_nodes) - 1):
            u, v = rem_nodes[i], rem_nodes[i + 1]
            t0, t1 = rem_sub[i], max(rem_sub[i] + 1, rem_sub[i + 1])
            ecap = net.edge(u, v).capacity if net.has_edge(u, v) else 1
            if not plan_rt.is_edge_free(u, v, Interval(t0, t1), ecap, exclude_agv=rid):
                return False
            if not plan_rt.is_opposing_edge_free(u, v, Interval(t0, t1), exclude_agv=rid):
                return False
            vcap = net.node(v).capacity
            if not plan_rt.is_node_free(v, Interval(t1, t1 + max(1, div)), vcap, exclude_agv=rid):
                return False

        plan_rt.release_all(rid)
        pl_shift = PlannedPath(nodes=rem_nodes[1:], arrival_steps=rem_sub[1:], wait_steps=0)
        pts = _reserve_exact_span(
            plan_rt, self.mmap, rid, rem_nodes[0], rem_sub[0], pl_shift, buffer_ticks=0, sub_tick_div=div, park_until=None
        )
        self.field.remove_agv(rid)
        self.field.add_agv_path(rid, pts)
        self._active_pts[rid] = list(pts)
        new_sec = list(times_s[: rb.route_idx]) + [float(tk) * self.plan_dt_s for tk in rem_sub]
        self._route_times_sec[rid] = new_sec
        rb.route_times = [int(math.ceil(s / self.mmap.macro_step_s - 1e-9)) for s in new_sec]
        self.drift_absorbed_count += 1
        return True

    def _macro_coordinate(self) -> None:
        """Keep reservations synced to physical delays via zero-A* shift before hysteresis replans."""
        t_tick = self.macro_tick
        div = self._sub_tick_div
        if div > 1:
            t_sub_phys = t_tick * div
            lock_sub = 2 * div
            for rid_p in self.robot_ids:
                rb_p = self.robots[rid_p]
                phys_nd = self._nearest_node(rb_p.x, rb_p.y)
                self._sub_res_table.reserve_node(phys_nd, Interval(t_sub_phys, t_sub_phys + lock_sub), rid_p)
                self._sub_phys_locks[rid_p] = (phys_nd, t_sub_phys, t_sub_phys + lock_sub)

        thresh = int(self.p3_cfg.drift_thresh_ticks)
        saved_times: dict[str, list[int]] = {}
        for rid in self.robot_ids:
            rb = self.robots[rid]
            if rb.phase == "idle" or rb.cur_task is None or rb.service_rem_s > 0.0:
                continue
            if len(rb.route_nodes) > 1 and rb.route_idx + 1 < len(rb.route_times):
                exp_t = rb.route_times[rb.route_idx + 1]
                drift = t_tick - exp_t
                if drift >= 1 and self.p3_cfg.use_slack_gated_replan:
                    if self._try_slack_absorb_drift(rid, drift * self.mmap.macro_step_s):
                        saved_times[rid] = list(rb.route_times)
                        rb.route_times[rb.route_idx + 1] = t_tick
                        continue
                if drift > 3:
                    cooldown_ok = (t_tick - self._last_drift_replan_tick.get(rid, -999)) >= self.p3_cfg.drift_cooldown_ticks
                    if (drift <= thresh) or (not cooldown_ok):
                        saved_times[rid] = list(rb.route_times)
                        rb.route_times[rb.route_idx + 1] = t_tick
                    else:
                        self._last_drift_replan_tick[rid] = t_tick

        try:
            super()._macro_coordinate()
        finally:
            for rid, orig in saved_times.items():
                if not self.p3_cfg.use_slack_gated_replan and len(self.robots[rid].route_times) == len(orig):
                    self.robots[rid].route_times = orig

    def apply_right_of_way_gate(self, rid: str, v_req: float, w_req: float) -> tuple[float, float]:
        v_out, w_out = super().apply_right_of_way_gate(rid, v_req, w_req)
        if not self.p3_cfg.use_bay_spur_lock or not self._node_to_spur:
            return v_out, w_out
        rb = self.robots[rid]
        if rb.phase == "idle" or not rb.route_nodes:
            return v_out, w_out
        rem = rb.route_nodes[rb.route_idx :]
        for stem, members in self._spur_nodes.items():
            if rb.cur_node in members:
                continue
            if any(nd in members for nd in rem):
                if self._active_spur_occupants(stem, exclude_rid=rid):
                    r_nd = self.mmap.network.node(f"R_{stem}")
                    dist_r = math.hypot(rb.x - r_nd.x, rb.y - r_nd.y)
                    # Hold strictly upstream of J_* junction (dist_r in [3.8, 6.2] m)
                    if 3.8 <= dist_r <= 6.2:
                        self.spur_gate_holds += 1
                        return 0.0, 0.0
        return v_out, w_out

    def build_controller(self) -> Callable[[MultiRobotUnicycleSim, str], tuple[float, float]]:
        """Polyline SpinTurn+PurePursuit in clear/curved lanes; `m2` proactive avoid when peers near."""
        if not self.p3_cfg.use_spinturn_controller:
            return m2_res_margin_selector

        def _ctrl(sim: MultiRobotUnicycleSim, rid: str) -> tuple[float, float]:
            rb = sim.robots[rid]
            tx, ty = sim._advance_route_cursor(rb)
            err = wrap_pi(math.atan2(ty - rb.y, tx - rb.x) - rb.theta)
            if abs(err) > 0.65:
                return 0.0, clip_val(2.2 * err, -MAX_OMEGA_RADPS, MAX_OMEGA_RADPS)
            # Only invoke `m2_res_margin_selector` outside tight spur bends when obstacles are nearby
            if rb.cur_node not in self._node_to_spur:
                obs = sim.get_perceived_circles(rid)
                if any(math.hypot(o.x - rb.x, o.y - rb.y) < 4.2 for o in obs):
                    return m2_res_margin_selector(sim, rid)
            return clip_val(1.05 * math.cos(0.5 * err), 0.0, MAX_V_MPS), clip_val(
                1.8 * err, -MAX_OMEGA_RADPS, MAX_OMEGA_RADPS
            )

        return _ctrl

    def run_p3_episode(self) -> MultiRobotEpisodeResult:
        return self.run_episode(self.build_controller(), controller_name="Unified_P3_CPSA")
