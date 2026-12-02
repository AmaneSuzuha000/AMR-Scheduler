"""Task 1: Pluggable Upper Planner Suite (`CA*`, `CPS-A*`, `KinoSIPP`, `RustSipp`) on Fixed P3.1 Execution.

Enforces clean scientific attribution without confounding:
  - Identical vehicle footprint, Shield, SpinTurn+Polyline tracking, BayLock, `_reserve_exact_span`,
    exogenous disturbances, and L2/L3 recovery switches across all compared planners.
  - `KinoCAStar` (`gamma=0.0`) vs `KinoCPSAStar` (`gamma=4.0`) isolates pure congestion-aware routing.
  - `plan_kinodynamic_sipp` (`KinoSIPP`) uses exact `_edge_kinodynamic_ticks` turn kinematics and
    safe-interval dominance without artificial turn-blind penalties.
  - `RustSippCompatAdapter` benchmarks native compiled Rust SIPP (`crates/spacetime_planner/src/sipp.rs`)
    compatibility and quantifies speed-vs-kinodynamic alignment trade-offs.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import heapq
import math
import pathlib
import sys
import time
from typing import Any, Optional

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.planners.base import PlannedPath
from amr_sched.planners.rust_sipp_planner import RustSippPlanner, is_rust_sipp_available
from amr_sched.reservation import Interval
from amr_sched.rust_reservation import RustReservationTable
from experiments.cpsa_physical_migration.p3_1_recovery_executor import (
    P3_1Config,
    P3_1_PhysicalRecoverySim,
)
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO
from experiments.res_guided_avoidance.metric_world import MetricMap
from experiments.stp_research_reset.audit_env import ExecutionAuditSim, _reserve_exact_span
from experiments.stp_research_reset.upper_planners import (
    _dir_bin,
    _edge_kinodynamic_ticks,
    _rev_dijkstra_dist,
    plan_kinodynamic_spacetime_astar,
)


@dataclass(frozen=True)
class AttributionConfig:
    """Configuration toggling strictly planner mode & recovery layers independently."""

    planner_mode: str = "cps_astar"  # "ca_star" | "cps_astar" | "kino_sipp" | "rust_sipp"
    enable_l2_local_repair: bool = True
    enable_l3_coop_recovery: bool = True
    gamma_cps: float = 4.0
    turn_cost_s: float = 0.5
    use_bay_spur_lock: bool = True
    rq_force_cap1: bool = False
    dw_force_cap1: bool = True
    stall_trigger_s: float = 4.5
    recovery_cooldown_s: float = 8.0
    hazard_block_s: float = 22.0


def _node_safe_intervals(
    rt: RustReservationTable,
    node_id: str,
    cap: int,
    t_lo: int,
    t_hi: int,
    exclude_agv: str,
) -> list[tuple[int, int]]:
    """Compute sorted `[s, e)` conflict-free intervals on `node_id` cleanly."""
    if not rt.node_conflicts(node_id, Interval(t_lo, t_hi), exclude_agv=exclude_agv):
        return [(t_lo, t_hi)]
    intervals: list[tuple[int, int]] = []
    cur_start: Optional[int] = None
    for t in range(t_lo, t_hi):
        if rt.is_node_free(node_id, Interval(t, t + 1), cap, exclude_agv=exclude_agv):
            if cur_start is None:
                cur_start = t
        else:
            if cur_start is not None:
                intervals.append((cur_start, t))
                cur_start = None
    if cur_start is not None:
        intervals.append((cur_start, t_hi))
    return intervals


def plan_kinodynamic_sipp(
    sim: ExecutionAuditSim,
    rid: str,
    goal_node: str,
    t_plan_start: int,
    *,
    res_table: RustReservationTable | None = None,
    turn_cost_s: float = 0.5,
    buffer_ticks: int = 0,
    max_expansions: int = 12_000,
) -> tuple[PlannedPath | None, int]:
    """Heading-aware Safe Interval Path Planning matching CPS-A* kinematics (`gamma=0.0`)."""
    mmap = sim.mmap
    net = mmap.network
    rb = sim.robots[rid]
    start_node = rb.cur_node
    dt_plan_s = sim.plan_dt_s
    div = sim._sub_tick_div
    rt = res_table if res_table is not None else sim.active_res_table

    if start_node == goal_node:
        return PlannedPath(nodes=[goal_node], arrival_steps=[t_plan_start + 1], wait_steps=1), 1

    h_dist = _rev_dijkstra_dist(net, goal_node)
    if start_node not in h_dist:
        return None, 0

    buf = max(0, int(buffer_ticks))
    hold_ticks = max(1, (div + 1) // 2)
    h_span_ticks = max(
        int(round(220.0 / dt_plan_s)),
        int(math.ceil(h_dist[start_node] / 0.35 / dt_plan_s)) + 60,
    )
    max_t = t_plan_start + h_span_ticks
    v_heur = 1.15

    iv_cache: dict[str, list[tuple[int, int]]] = {}

    def get_ivs(nid: str) -> list[tuple[int, int]]:
        cached = iv_cache.get(nid)
        if cached is None:
            cached = _node_safe_intervals(rt, nid, net.node(nid).capacity, t_plan_start, max_t + 1, rid)
            iv_cache[nid] = cached
        return cached

    s_ivs = get_ivs(start_node)
    start_iv_idx: Optional[int] = None
    for idx, (sa, sb) in enumerate(s_ivs):
        if sa <= t_plan_start < sb:
            start_iv_idx = idx
            break
    if start_iv_idx is None:
        return None, 0

    # Key: (node_id, dir_bin, iv_idx) -> (best_cost, arr_t)
    start_key = (start_node, -1, start_iv_idx)
    best_cost: dict[tuple[str, int, int], float] = {start_key: 0.0}
    parent: dict[tuple[str, int, int], tuple[tuple[str, int, int] | None, int, int, Optional[float]]] = {
        start_key: (None, t_plan_start, t_plan_start, None)
    }
    h0 = (h_dist[start_node] / v_heur) / dt_plan_s
    pq: list[tuple[float, float, int, str, int, int, Optional[float]]] = [
        (h0, 0.0, t_plan_start, start_node, -1, start_iv_idx, None)
    ]

    goal_state: Optional[tuple[str, int, int]] = None
    expansions = 0
    while pq and expansions < max_expansions:
        _f, g_cost, t_arr, u, d_bin, iv_u_idx, prev_ang = heapq.heappop(pq)
        st_key = (u, d_bin, iv_u_idx)
        if g_cost > best_cost.get(st_key, 1e18) + 1e-9:
            continue
        u_s, u_e = get_ivs(u)[iv_u_idx]
        if u == goal_node and t_arr + hold_ticks + buf <= u_e:
            goal_state = st_key
            break

        expansions += 1
        is_first = prev_ang is None
        u_cap = net.node(u).capacity
        for edge in net.out_edges(u):
            v = edge.dst
            if v not in h_dist:
                continue
            tr_ticks, e_ang, is_sharp = _edge_kinodynamic_ticks(
                mmap, edge, prev_ang, rb.theta, dt_plan_s, is_first_hop=is_first
            )
            turn_pen = (turn_cost_s / dt_plan_s) if is_sharp else 0.0
            v_cap = net.node(v).capacity
            nb = _dir_bin(e_ang)
            for v_iv_idx, (vs, ve) in enumerate(get_ivs(v)):
                earliest_dep = max(t_arr, vs - tr_ticks)
                latest_dep = min(u_e - 1, ve - tr_ticks - hold_ticks - buf)
                if earliest_dep > latest_dep:
                    continue
                chosen_dep: Optional[int] = None
                for dep in range(earliest_dep, latest_dep + 1):
                    arr_nxt = dep + tr_ticks
                    if arr_nxt + hold_ticks + buf > max_t:
                        break
                    e_span = Interval(dep, max(dep + 1, arr_nxt + buf))
                    if not rt.is_edge_free(u, v, e_span, edge.capacity, exclude_agv=rid):
                        continue
                    if not rt.is_opposing_edge_free(u, v, e_span, exclude_agv=rid):
                        continue
                    if not rt.is_node_free(v, Interval(arr_nxt, arr_nxt + hold_ticks + buf), v_cap, exclude_agv=rid):
                        continue
                    if dep > t_arr and not rt.is_node_free(u, Interval(t_arr, dep + 1), u_cap, exclude_agv=rid):
                        break
                    chosen_dep = dep
                    break
                if chosen_dep is None:
                    continue
                arr_nxt = chosen_dep + tr_ticks
                wait_c = 1.05 * float(chosen_dep - t_arr)
                nxt_cost = g_cost + wait_c + float(tr_ticks) + turn_pen
                nk = (v, nb, v_iv_idx)
                if nxt_cost < best_cost.get(nk, 1e18) - 1e-9:
                    best_cost[nk] = nxt_cost
                    parent[nk] = (st_key, chosen_dep, arr_nxt, e_ang)
                    hn = (h_dist[v] / v_heur) / dt_plan_s
                    heapq.heappush(pq, (nxt_cost + hn, nxt_cost, arr_nxt, v, nb, v_iv_idx, e_ang))

    if goal_state is None:
        return None, expansions

    hops_rev: list[tuple[str, int, int]] = []
    cur: Optional[tuple[str, int, int]] = goal_state
    while cur is not None:
        p_st, dep_t, arr_t, _ = parent[cur]
        if p_st is not None:
            hops_rev.append((cur[0], dep_t, arr_t))
        cur = p_st
    hops_rev.reverse()

    nodes: list[str] = []
    arrivals: list[int] = []
    waits = 0
    cur_t = t_plan_start
    for dst_nd, dep_t, arr_t in hops_rev:
        if dep_t > cur_t:
            prev_nd = nodes[-1] if nodes else start_node
            for wt in range(cur_t + 1, dep_t + 1):
                nodes.append(prev_nd)
                arrivals.append(wt)
                waits += 1
        nodes.append(dst_nd)
        arrivals.append(arr_t)
        cur_t = arr_t
    if not nodes:
        nodes = [goal_node]
        arrivals = [t_plan_start + 1]
    return PlannedPath(nodes=nodes, arrival_steps=arrivals, wait_steps=waits), expansions


class AttributionExecutorSim(P3_1_PhysicalRecoverySim):
    """Fixed P3.1 continuous executor with pluggable upper planner seam for Task 1."""

    def __init__(self, mmap: MetricMap, attr_cfg: AttributionConfig, **sim_kw: Any) -> None:
        self.attr_cfg = attr_cfg
        gamma_val = float(attr_cfg.gamma_cps) if attr_cfg.planner_mode == "cps_astar" else 0.0
        rec_cfg = P3_1Config(
            use_bay_spur_lock=attr_cfg.use_bay_spur_lock,
            rq_force_cap1=attr_cfg.rq_force_cap1,
            dw_force_cap1=attr_cfg.dw_force_cap1,
            enable_l2_local_repair=attr_cfg.enable_l2_local_repair,
            enable_l3_coop_recovery=attr_cfg.enable_l3_coop_recovery,
            stall_trigger_s=attr_cfg.stall_trigger_s,
            recovery_cooldown_s=attr_cfg.recovery_cooldown_s,
            hazard_block_s=attr_cfg.hazard_block_s,
        )
        self.planner_call_count: int = 0
        self.planner_search_ms: float = 0.0
        self.rust_sipp_fallback_nulls: int = 0
        self._rust_sipp: RustSippPlanner | None = None
        if attr_cfg.planner_mode == "rust_sipp" and is_rust_sipp_available():
            self._rust_sipp = RustSippPlanner(max_speed=0.95, dt=float(mmap.macro_step_s))

        super().__init__(mmap, rec_cfg, **sim_kw)
        # Align parent UnifiedP3Config gamma & turn_cost_s seamlessly for CA*/CPS-A* parity
        self.p3_cfg = replace(self.p3_cfg, gamma=gamma_val, turn_cost_s=float(attr_cfg.turn_cost_s))
        if self._rust_sipp is not None:
            self._rust_sipp = RustSippPlanner(max_speed=0.95, dt=float(self.plan_dt_s))

    def reset(self) -> None:
        self.planner_call_count = 0
        self.planner_search_ms = 0.0
        self.rust_sipp_fallback_nulls = 0
        super().reset()

    def _run_pluggable_search(
        self, rid: str, goal_node: str, dep_t: int, plan_rt: RustReservationTable
    ) -> PlannedPath | None:
        mode = self.attr_cfg.planner_mode
        t0 = time.perf_counter()
        pl: PlannedPath | None = None
        if mode == "ca_star":
            pl = plan_kinodynamic_spacetime_astar(
                self, rid, goal_node, dep_t, res_table=plan_rt, gamma=0.0, turn_cost_s=self.p3_cfg.turn_cost_s, buffer_ticks=0
            )
        elif mode == "cps_astar":
            pl = plan_kinodynamic_spacetime_astar(
                self, rid, goal_node, dep_t, res_table=plan_rt, gamma=self.p3_cfg.gamma, turn_cost_s=self.p3_cfg.turn_cost_s, buffer_ticks=0
            )
        elif mode == "kino_sipp":
            pl, _ = plan_kinodynamic_sipp(
                self, rid, goal_node, dep_t, res_table=plan_rt, turn_cost_s=self.p3_cfg.turn_cost_s, buffer_ticks=0
            )
        elif mode == "rust_sipp":
            assert self._rust_sipp is not None
            rb = self.robots[rid]
            if rb.cur_node == goal_node:
                pl = PlannedPath(nodes=[goal_node], arrival_steps=[dep_t + 1], wait_steps=1)
            else:
                pl = self._rust_sipp.plan(
                    self.mmap.network,
                    rb.cur_node,
                    goal_node,
                    dep_t,
                    plan_rt,
                    rid,
                    min(self.plan_horizon_ticks * self._sub_tick_div, dep_t + 140),
                )
                if pl is None:
                    self.rust_sipp_fallback_nulls += 1
        else:
            raise ValueError(f"Unknown planner_mode: {mode}")
        self.planner_call_count += 1
        self.planner_search_ms += (time.perf_counter() - t0) * 1000.0
        return pl

    def _plan_robot(self, rid: str, goal_node: str, t_tick: int) -> bool:
        """Route leg planning through configured pluggable upper planner while holding executor fixed."""
        if self.attr_cfg.planner_mode in ("ca_star", "cps_astar"):
            t0 = time.perf_counter()
            ok = super()._plan_robot(rid, goal_node, t_tick)
            self.planner_call_count += 1
            self.planner_search_ms += (time.perf_counter() - t0) * 1000.0
            return ok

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

        goal_stem = self._node_to_spur.get(goal_node)
        delay_candidates = [0, 2 * div, 4 * div]
        if self.p3_cfg.use_bay_spur_lock and goal_stem is not None and start_node not in self._spur_nodes[goal_stem]:
            if self._active_spur_occupants(goal_stem, exclude_rid=rid):
                delay_candidates = [0, 3 * div, 6 * div]

        pl: PlannedPath | None = None
        dep_used = t_plan_tick
        for delay_ticks in delay_candidates:
            dep_t = t_plan_tick + delay_ticks
            pl = self._run_pluggable_search(rid, goal_node, dep_t, plan_rt)
            self.replans += 1
            if pl is not None and pl.nodes:
                dep_used = dep_t
                break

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

    def _attempt_l2_hazard_reroute(
        self, rid: str, goal_node: str, t_tick: int, blk_node: str, peers: list[str]
    ) -> bool:
        """L2 local repair dispatching identically through configured pluggable upper planner."""
        if self.attr_cfg.planner_mode in ("ca_star", "cps_astar"):
            t0 = time.perf_counter()
            ok = super()._attempt_l2_hazard_reroute(rid, goal_node, t_tick, blk_node, peers)
            self.planner_call_count += 1
            self.planner_search_ms += (time.perf_counter() - t0) * 1000.0
            return ok

        t0 = time.perf_counter()
        rb = self.robots[rid]
        start_node = self._nearest_node(rb.x, rb.y)
        rb.cur_node = start_node
        if start_node == goal_node:
            return False

        div = self._sub_tick_div
        t_sub = int(t_tick) * div
        hz_sub = max(div * 2, int(round(self.rec_cfg.hazard_block_s / self.plan_dt_s)))
        plan_rt = self.active_res_table

        old_pts = list(self._active_pts.get(rid, ()))
        old_route = list(rb.route_nodes)
        old_times_s = list(self._route_times_sec.get(rid, ()))
        old_idx = rb.route_idx

        plan_rt.release_all(rid)
        self.field.remove_agv(rid)
        plan_rt.reserve_node(start_node, Interval(t_sub, t_sub + 2 * div), rid)

        hz_owner = "__HAZARD__"
        self._hazard_edges_until[(start_node, blk_node)] = max(
            self._hazard_edges_until.get((start_node, blk_node), 0.0),
            self.t_s + self.rec_cfg.hazard_block_s,
        )
        for (hu, hv), exp_t_s in list(self._hazard_edges_until.items()):
            if exp_t_s <= self.t_s:
                del self._hazard_edges_until[(hu, hv)]
                continue
            rem_sub = max(div * 2, int(math.ceil((exp_t_s - self.t_s) / self.plan_dt_s)))
            plan_rt.reserve_edge(hu, hv, Interval(t_sub, t_sub + rem_sub), hz_owner)
            if self.mmap.network.has_edge(hv, hu):
                plan_rt.reserve_edge(hv, hu, Interval(t_sub, t_sub + rem_sub), hz_owner)
        for pid in peers:
            pnode = self._nearest_node(self.robots[pid].x, self.robots[pid].y)
            if pnode != start_node and pnode != goal_node:
                plan_rt.reserve_node(pnode, Interval(t_sub, t_sub + min(hz_sub, 8 * div)), hz_owner)

        pl: PlannedPath | None = None
        try:
            pl = self._run_pluggable_search(rid, goal_node, t_sub, plan_rt)
            self.replans += 1
        finally:
            plan_rt.release_all(hz_owner)
            self.plan_recovery_ms.append((time.perf_counter() - t0) * 1000.0)

        first_hop = pl.nodes[0] if (pl and pl.nodes) else None
        if pl is not None and pl.nodes and first_hop != blk_node:
            pts = _reserve_exact_span(
                plan_rt, self.mmap, rid, start_node, t_sub, pl, buffer_ticks=0, sub_tick_div=div, park_until=None
            )
            self.field.add_agv_path(rid, pts)
            self._active_pts[rid] = list(pts)
            w_nodes = [start_node]
            w_sub = [t_sub]
            for nd_id, step_t in zip(pl.nodes, pl.arrival_steps):
                if w_nodes[-1] != nd_id:
                    w_nodes.append(nd_id)
                    w_sub.append(int(step_t))
            plan_s_list = [float(tk) * self.plan_dt_s for tk in w_sub]
            rb.route_nodes = w_nodes
            rb.route_times = [int(math.ceil(s / self.mmap.macro_step_s - 1e-9)) for s in plan_s_list]
            rb.route_idx = 0
            self._route_times_sec[rid] = plan_s_list
            self._poly_cache.pop(rid, None)
            self._stall_ticks[rid] = 0
            self._last_recovery_t_s[rid] = self.t_s
            self.l2_local_repairs += 1
            return True

        if old_pts:
            self.planner.reserve_step_points_indexed(plan_rt, rid, old_pts, park_until=None)
            self.field.add_agv_path(rid, old_pts)
            self._active_pts[rid] = old_pts
        rb.route_nodes = old_route
        rb.route_idx = old_idx
        self._route_times_sec[rid] = old_times_s
        return False
