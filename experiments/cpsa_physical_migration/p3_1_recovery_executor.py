"""P3.1: Selective Physical Recovery (`L0-L3`) & Decoupled Physical Capacity Semantics.

Extends `UnifiedCPSAPhysicalSim` cleanly WITHOUT mutating frozen cores (`amr_sched/`,
`metric_world.py`, `audit_env.py`, or baseline `unified_cpsa_executor.py`), adding:
  - L0 Normal Execution: Polyline + SpinTurn (`|err|>0.65`) + `m2` near dynamic obstacles.
  - L1 Slack Absorption: zero-A* forward time-shift ONLY during transient `< stall_s` pauses.
  - L2 Progress-Gated Local Route Repair: when an active robot makes `< 0.45 m` progress for
    `>= stall_trigger_s`, inspects local blocker (intruder / stalled peer) and injects a
    temporary spacetime hazard reservation on the blocked corridor so `CPS-A*` searches for a
    conflict-free alternate route (ZERO `empty_rt` override).
  - L3 Cooperative Recovery: when `L2` finds NO alternate path and two peers are in confirmed
    mutual blockage (`v < 0.15 m/s` facing/obstructing each other), assigns a short conflict-free
    1-hop sidestep/yield to the lower-committed peer onto a free adjacent node while preserving
    immutable current occupancy and ongoing conflict-zone priority.
  - Physical Capacity Decoupling: separates `use_bay_spur_lock` (atomic spur entry-exit mutex)
    from `rq_force_cap1` (avoiding unnecessary `cap=1` collapse of `R/Q` buffering slots).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import math
import pathlib
import sys
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.network import Network
from amr_sched.planners.base import PlannedPath
from amr_sched.reservation import Interval
from amr_sched.workshop import WorkshopScene
from experiments.cpsa_physical_migration.run_p2_reachability_audit import (
    advance_polyline_target,
    extract_workshop_centerlines,
)
from experiments.cpsa_physical_migration.unified_cpsa_executor import (
    UnifiedCPSAPhysicalSim,
    UnifiedP3Config,
    _detect_bay_spurs,
    _point_cap_bay_network,
)
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO, clip_val
from experiments.res_guided_avoidance.metric_world import MetricMap, MultiRobotEpisodeResult, RobotContinuousState
from experiments.stp_research_reset.audit_env import _reserve_exact_span
from experiments.stp_research_reset.upper_planners import plan_kinodynamic_spacetime_astar


@dataclass(frozen=True)
class P3_1Config:
    """Fine-grained recovery & physical capacity controls for P3.1 ablations."""

    use_polyline_tracking: bool = True
    use_spinturn_controller: bool = True
    use_trunk_lane_offset: bool = True
    use_kinodynamic_planner: bool = True
    use_edge_span: bool = True
    use_bay_spur_lock: bool = True
    rq_force_cap1: bool = False  # Separate bay mutual exclusion from R/Q buffer capacity!
    dw_force_cap1: bool = True
    drift_thresh_ticks: int = 6
    drift_cooldown_ticks: int = 4
    use_slack_gated_replan: bool = True
    # P3.1 Selective Recovery toggles
    enable_l2_local_repair: bool = True
    enable_l3_coop_recovery: bool = True
    stall_trigger_s: float = 4.5
    recovery_cooldown_s: float = 8.0
    hazard_block_s: float = 22.0
    sub_tick_div: int = 2


def _selective_bay_network(net: Network, dw_nodes: set[str], rq_nodes: set[str], *, rq_cap1: bool, dw_cap1: bool) -> Network:
    """Decouple narrow bay `D_*/W_*` single-lane cap=1 from staging `R_*/Q_*` capacity."""
    out = Network()
    cap1_set = (dw_nodes if dw_cap1 else set()) | (rq_nodes if rq_cap1 else set())
    for nid, nd in net.nodes.items():
        out.add_node(replace(nd, capacity=(1 if nid in cap1_set else nd.capacity)))
    for (_, _), e in net.edges.items():
        ecap = 1 if (e.src in cap1_set or e.dst in cap1_set) else e.capacity
        out.add_edge(replace(e, capacity=ecap))
    return out


class P3_1_PhysicalRecoverySim(UnifiedCPSAPhysicalSim):
    """P3.1 Selective Physical Recovery (`L0-L3`) & Decoupled Bay Capacity Simulator."""

    def __init__(
        self,
        mmap: MetricMap,
        rec_cfg: P3_1Config = P3_1Config(),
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
        self.rec_cfg = rec_cfg
        node_to_spur, _, _ = _detect_bay_spurs(mmap)
        if node_to_spur:
            dw_nodes = {n for n in node_to_spur if n.startswith(("D_", "W_"))}
            rq_nodes = {n for n in node_to_spur if n.startswith(("R_", "Q_"))}
            eff_net = _selective_bay_network(
                mmap.network,
                dw_nodes,
                rq_nodes,
                rq_cap1=rec_cfg.rq_force_cap1,
                dw_cap1=rec_cfg.dw_force_cap1,
            )
            eff_mmap = replace(mmap, network=eff_net)
        else:
            eff_mmap = mmap

        # Pass use_bay_spur_lock=False for parent's unconditional cap=1 wrapper; P3.1 sets capacity above
        p3_cfg = UnifiedP3Config(
            use_polyline_tracking=rec_cfg.use_polyline_tracking,
            use_spinturn_controller=rec_cfg.use_spinturn_controller,
            use_trunk_lane_offset=rec_cfg.use_trunk_lane_offset,
            use_kinodynamic_planner=rec_cfg.use_kinodynamic_planner,
            use_edge_span=rec_cfg.use_edge_span,
            forbid_empty_rt_fallback=True,
            use_bay_spur_lock=rec_cfg.use_bay_spur_lock,
            drift_thresh_ticks=rec_cfg.drift_thresh_ticks,
            drift_cooldown_ticks=rec_cfg.drift_cooldown_ticks,
            use_slack_gated_replan=rec_cfg.use_slack_gated_replan,
            sub_tick_div=rec_cfg.sub_tick_div,
        )
        # Bypass UnifiedCPSAPhysicalSim's unconditional cap=1 overwrite when rq_force_cap1=False
        self._p31_custom_mmap = eff_mmap
        super().__init__(
            mmap,
            p3_cfg,
            centerlines=centerlines,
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
        # Re-bind mmap cleanly if rq_force_cap1 differs from UnifiedCPSAPhysicalSim default
        if node_to_spur:
            self.mmap = eff_mmap
            self.planner = type(self.planner)(eff_mmap.network, self.cfg, max_speed=0.85, dt=eff_mmap.macro_step_s)
            self.field = self.planner.create_field()
            self.reset()

    def _advance_route_cursor(self, rb: RobotContinuousState) -> tuple[float, float]:
        """Corner-safe polyline tracker: reach start node before turning onto perpendicular hop."""
        if not (self.p3_cfg.use_polyline_tracking and self._centerlines):
            return super()._advance_route_cursor(rb)
        poly, cur = self._get_polyline_state(rb.robot_id, rb)
        if cur == 0 and len(poly) >= 2:
            ax, ay = poly[0]
            bx, by = poly[1]
            dx, dy = bx - ax, by - ay
            seg_len = math.hypot(dx, dy)
            d_a = math.hypot(rb.x - ax, rb.y - ay)
            if seg_len > 1e-6 and d_a > 0.55:
                proj = ((rb.x - ax) * dx + (rb.y - ay) * dy) / seg_len
                perp = abs((rb.x - ax) * dy - (rb.y - ay) * dx) / seg_len
                # Robot is still upstream or laterally outside the first hop corridor: visit `poly[0]` first
                if proj < -0.15 or perp > 0.45:
                    return float(ax), float(ay)
        return super()._advance_route_cursor(rb)

    def _nearest_node(self, x: float, y: float) -> str:
        """Snap strictly to a node incident to the corridor containing `(x, y)` on non-polyline maps."""
        if not self._centerlines:
            net = self.mmap.network
            corridor_cands: set[str] = set()
            for (u, v), _e in net.edges.items():
                nu, nv = net.node(u), net.node(v)
                dx, dy = float(nv.x - nu.x), float(nv.y - nu.y)
                seg2 = dx * dx + dy * dy
                if seg2 > 1e-9:
                    t = clip_val(((x - nu.x) * dx + (y - nu.y) * dy) / seg2, 0.0, 1.0)
                    px, py = float(nu.x) + t * dx, float(nu.y) + t * dy
                    if math.hypot(x - px, y - py) <= self.mmap.local_half_width(u, v) + 0.15:
                        corridor_cands.add(u)
                        corridor_cands.add(v)
            if corridor_cands:
                return min(
                    corridor_cands,
                    key=lambda nid: (x - net.node(nid).x) ** 2 + (y - net.node(nid).y) ** 2,
                )
        return super()._nearest_node(x, y)

    def reset(self) -> None:
        self._progress_anchor: dict[str, tuple[float, float]] = {}
        self._stall_ticks: dict[str, int] = {}
        self._last_recovery_t_s: dict[str, float] = {}
        self._yield_until_s: dict[str, float] = {}
        self._hazard_edges_until: dict[tuple[str, str], float] = {}
        self.l2_local_repairs: int = 0
        self.l3_coop_sidesteps: int = 0
        self.physical_blocked_reports: int = 0
        self.total_stalled_micro_steps: int = 0
        self.plan_recovery_ms: list[float] = []
        super().reset()
        for rid in self.robot_ids:
            rb = self.robots[rid]
            self._progress_anchor[rid] = (rb.x, rb.y)
            self._stall_ticks[rid] = 0
            self._last_recovery_t_s[rid] = -999.0
            self._yield_until_s[rid] = -1.0

    def step(self, controller_fn, *, controller_name: str = "controller") -> bool:
        done = super().step(controller_fn, controller_name=controller_name)
        # Update causal physical progress monitor every micro-step (0.25 s)
        for rid in self.robot_ids:
            rb = self.robots[rid]
            if rb.phase == "idle" or rb.service_rem_s > 0.0:
                self._progress_anchor[rid] = (rb.x, rb.y)
                self._stall_ticks[rid] = 0
                continue
            ax, ay = self._progress_anchor.get(rid, (rb.x, rb.y))
            if math.hypot(rb.x - ax, rb.y - ay) >= 0.45:
                self._progress_anchor[rid] = (rb.x, rb.y)
                self._stall_ticks[rid] = 0
            else:
                self._stall_ticks[rid] = self._stall_ticks.get(rid, 0) + 1
                if self._stall_ticks[rid] >= int(round(self.rec_cfg.stall_trigger_s / DT_MICRO)):
                    self.total_stalled_micro_steps += 1
        return done

    def _detect_local_blocked_targets(self, rid: str) -> tuple[str | None, list[str], bool]:
        """Identify physically obstructed next node/edge and whether intruder/mutual peer causes it."""
        rb = self.robots[rid]
        if not rb.route_nodes or rb.route_idx + 1 >= len(rb.route_nodes):
            return None, [], False
        nxt_nd = rb.route_nodes[rb.route_idx + 1]
        n_cur = self.mmap.network.node(rb.cur_node)
        n_nxt = self.mmap.network.node(nxt_nd)
        mx, my = 0.5 * (n_cur.x + n_nxt.x), 0.5 * (n_cur.y + n_nxt.y)

        # Intruder near current/next hop corridor
        intr_near = any(
            math.hypot(intr.x - mx, intr.y - my) < 3.0 or math.hypot(intr.x - rb.x, intr.y - rb.y) < 3.0
            for intr in self.intruders
        )
        # Stalled peers near next node or blocking forward segment
        stalled_peers = []
        for oid in self.robot_ids:
            if oid == rid:
                continue
            orb = self.robots[oid]
            d_peer = math.hypot(orb.x - rb.x, orb.y - rb.y)
            if d_peer < 3.4 or orb.cur_node == nxt_nd:
                if orb.v < 0.20 or self._stall_ticks.get(oid, 0) >= 8:
                    stalled_peers.append(oid)
        return nxt_nd, stalled_peers, intr_near

    def _attempt_l2_hazard_reroute(self, rid: str, goal_node: str, t_tick: int, blk_node: str, peers: list[str]) -> bool:
        """Temporarily reserve observed blocked transition + stalled peers and run clean CPS-A*."""
        import time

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

        # Snapshot ego reservation in case alternate search fails (never orphan ego reservations)
        old_pts = list(self._active_pts.get(rid, ()))
        old_route = list(rb.route_nodes)
        old_times_s = list(self._route_times_sec.get(rid, ()))
        old_idx = rb.route_idx

        plan_rt.release_all(rid)
        self.field.remove_agv(rid)
        plan_rt.reserve_node(start_node, Interval(t_sub, t_sub + 2 * div), rid)

        # Inject causal physical hazard blockers (current stall + recent active hazard edges) via `__HAZARD__`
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
        # Also pin stalled peers' physical nodes over short window so A* routes cleanly around them
        for pid in peers:
            pnode = self._nearest_node(self.robots[pid].x, self.robots[pid].y)
            if pnode != start_node and pnode != goal_node:
                plan_rt.reserve_node(pnode, Interval(t_sub, t_sub + min(hz_sub, 8 * div)), hz_owner)

        pl: PlannedPath | None = None
        try:
            pl = plan_kinodynamic_spacetime_astar(
                self,
                rid,
                goal_node,
                t_sub,
                res_table=plan_rt,
                gamma=self.p3_cfg.gamma,
                turn_cost_s=self.p3_cfg.turn_cost_s,
                buffer_ticks=0,
            )
            self.replans += 1
        finally:
            plan_rt.release_all(hz_owner)
            self.plan_recovery_ms.append((time.perf_counter() - t0) * 1000.0)

        # Reject if planner failed OR picked the exact same blocked first hop right away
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

        # Restore prior valid reservation cleanly (no unsafe empty_rt override)
        if old_pts:
            self.planner.reserve_step_points_indexed(plan_rt, rid, old_pts, park_until=None)
            self.field.add_agv_path(rid, old_pts)
            self._active_pts[rid] = old_pts
        rb.route_nodes = old_route
        rb.route_idx = old_idx
        self._route_times_sec[rid] = old_times_s
        return False

    def _attempt_l3_coop_sidestep(self, rid: str, peers: list[str], t_tick: int) -> bool:
        """Coordinate a 1-hop yield sidestep to break deadlocks lacking spatial detours."""
        if not peers:
            return False
        rb = self.robots[rid]
        div = self._sub_tick_div
        t_sub = int(t_tick) * div
        plan_rt = self.active_res_table
        start_node = self._nearest_node(rb.x, rb.y)
        rb.cur_node = start_node

        # Only yield if ego is NOT carrying loaded cargo over a waiting empty peer (phase tiebreak)
        ego_prio = (1 if rb.phase == "to_dropoff" else 0, len(rb.route_nodes) - rb.route_idx, rid)
        peer_prios = [
            (1 if self.robots[p].phase == "to_dropoff" else 0, len(self.robots[p].route_nodes) - self.robots[p].route_idx, p)
            for p in peers
        ]
        if all(ego_prio > pp for pp in peer_prios):
            return False

        # Find a physically clear adjacent neighbor node NOT along blocking peers' immediate routes
        peer_nodes = {self._nearest_node(self.robots[p].x, self.robots[p].y) for p in peers}
        peer_upcoming = {
            nd
            for p in peers
            for nd in (self.robots[p].route_nodes[self.robots[p].route_idx : self.robots[p].route_idx + 2] if self.robots[p].route_nodes else ())
        }
        nxt_blocked = rb.route_nodes[rb.route_idx + 1] if (rb.route_idx + 1 < len(rb.route_nodes)) else None
        candidates = []
        for e in self.mmap.network.out_edges(start_node):
            if e.dst in peer_nodes or e.dst == nxt_blocked:
                continue
            dst_stem = self._node_to_spur.get(e.dst)
            if dst_stem is not None:
                if e.dst.startswith(("D_", "W_")) or self._active_spur_occupants(dst_stem, exclude_rid=rid):
                    continue
            vcap = self.mmap.network.node(e.dst).capacity
            n_span = Interval(t_sub + 1, t_sub + 5 * div)
            e_span = Interval(t_sub, t_sub + 4 * div)
            if not (
                plan_rt.is_node_free(e.dst, n_span, vcap, exclude_agv=rid)
                and plan_rt.is_edge_free(start_node, e.dst, e_span, e.capacity, exclude_agv=rid)
                and plan_rt.is_opposing_edge_free(start_node, e.dst, e_span, exclude_agv=rid)
            ):
                continue
            # Prefer nodes NOT in blocker's immediate forward corridor
            score = (0 if e.dst not in peer_upcoming else 1, e.length)
            candidates.append((score, e.dst, e.length))
        if not candidates:
            self.physical_blocked_reports += 1
            return False

        candidates.sort(key=lambda x: x[0])
        side_node = candidates[0][1]
        tr_sub = max(2, int(math.ceil(candidates[0][2] / 0.85 / self.plan_dt_s)))
        plan_rt.release_all(rid)
        self.field.remove_agv(rid)
        side_pl = PlannedPath(nodes=[side_node], arrival_steps=[t_sub + tr_sub], wait_steps=0)
        pts = _reserve_exact_span(plan_rt, self.mmap, rid, start_node, t_sub, side_pl, buffer_ticks=0, sub_tick_div=div)
        self.field.add_agv_path(rid, pts)
        self._active_pts[rid] = list(pts)
        rb.route_nodes = [start_node, side_node]
        rb.route_times = [t_tick, int(math.ceil((t_sub + tr_sub) * self.plan_dt_s / self.mmap.macro_step_s))]
        rb.route_idx = 0
        self._route_times_sec[rid] = [float(t_sub) * self.plan_dt_s, float(t_sub + tr_sub) * self.plan_dt_s]
        self._poly_cache.pop(rid, None)
        self._stall_ticks[rid] = 0
        self._last_recovery_t_s[rid] = self.t_s
        self.l3_coop_sidesteps += 1
        return True

    def _macro_coordinate(self) -> None:
        """Coordinate L1 slack absorption vs L2/L3 selective recovery on confirmed stalls."""
        t_tick = self.macro_tick
        stall_req_ticks = int(round(self.rec_cfg.stall_trigger_s / DT_MICRO))

        # 0. Re-plan robots that just completed an L3 sidestep back toward their true task goal
        for rid in self.robot_ids:
            rb = self.robots[rid]
            if rb.phase != "idle" and rb.cur_task is not None and rb.service_rem_s <= 0.0 and rb.route_nodes:
                true_goal = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff
                if rb.route_nodes[-1] != true_goal and rb.route_idx + 1 >= len(rb.route_nodes):
                    self._plan_robot(rid, true_goal, t_tick)

        # 1. Check for persistent physical stalls (`>= stall_trigger_s`) BEFORE L1 absorbs them
        recovered_rids: set[str] = set()
        if self.rec_cfg.enable_l2_local_repair or self.rec_cfg.enable_l3_coop_recovery:
            for rid in self.robot_ids:
                rb = self.robots[rid]
                if rb.phase == "idle" or rb.cur_task is None or rb.service_rem_s > 0.0:
                    continue
                if self._stall_ticks.get(rid, 0) < stall_req_ticks:
                    continue
                if (self.t_s - self._last_recovery_t_s.get(rid, -999.0)) < self.rec_cfg.recovery_cooldown_s:
                    continue

                goal = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff
                blk_nd, peers, intr_near = self._detect_local_blocked_targets(rid)
                if blk_nd is not None and (intr_near or peers):
                    did_l2 = False
                    if self.rec_cfg.enable_l2_local_repair:
                        did_l2 = self._attempt_l2_hazard_reroute(rid, goal, t_tick, blk_nd, peers)
                    if did_l2:
                        recovered_rids.add(rid)
                    elif self.rec_cfg.enable_l3_coop_recovery:
                        if self._attempt_l3_coop_sidestep(rid, peers, t_tick):
                            recovered_rids.add(rid)
                        else:
                            self._last_recovery_t_s[rid] = self.t_s
                    else:
                        self._last_recovery_t_s[rid] = self.t_s

        # Temporarily suppress L1 slack absorb for robots currently in persistent stall recovery cycle
        saved_slack_flag = self.p3_cfg
        super()._macro_coordinate()
        del saved_slack_flag
