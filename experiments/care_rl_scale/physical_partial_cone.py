"""Task 3: Continuous Physical Dependency Graph (`PhysicalPDG`) & Bounded `PartialCone` Repair.

Migrates CVCR-IR causal incremental repair (`PartialCone`) natively into continuous physics:
  1. `PhysicalPDG` strictly distinguishes:
     - `physical_occupancy` (immutable current footprint & braking-horizon lock)
     - `active_commitments` (`locked` inside narrow bay spurs, servicing, or inside intersection < 0.9m)
     - `future_reservations` (active trajectories from `active_res_table` / `_active_pts`)
     - `wait_edges` (`r_a -> r_b` local conflict/blocking dependencies in O(N) spatial hash)
     - `legal_exits` (verified free adjacent nodes outside occupied/spur-locked zones)
  2. `PhysicalPartialConeSim` performs bounded-hop (`hop in {0, 1, 2}`) atomic cone repair:
     - Preserves and reuses 100% of non-cone fleet reservations.
     - NEVER revokes `locked` or servicing vehicles.
     - Coordinates lower-committed yielders first onto free exits, then replans blocked ego.
     - Rolls back atomically to exact prior reservations if any step fails.
  3. Compares `Scope0_EgoOnly`, `Fixed_1Hop_Cone`, `Deterministic_PartialCone`,
     `Adaptive_PartialCone`, and `Full_Fleet_Replan` across N=16, 32, 64 continuous scenes.
"""

from __future__ import annotations

from collections import deque
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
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
from experiments.care_rl_scale import CARE_OUT_DIR, assert_care_non_blind, get_peak_rss_mb
from experiments.carl_decision_value.causal_features import extract_causal_feature_dict
from experiments.carl_decision_value.causal_integrity import (
    _pct,
    detect_causal_blocked_targets,
)
from experiments.carl_decision_value.closed_loop_confirmation import LearnedClosedLoopSim
from experiments.carl_decision_value.minimal_recovery_learning import Task3RecoverySim
from experiments.carl_decision_value.unseen_topologies import (
    build_scale_b_continuous_map,
    build_unseen_carl_scenario,
)
from experiments.cpsa_scientific_attribution.recovery_headroom_audit import apply_legal_recovery_action
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO, MAX_DV_DT
from experiments.stp_research_reset.audit_env import _reserve_exact_span
from experiments.stp_research_reset.upper_planners import plan_kinodynamic_spacetime_astar


@dataclass
class PhysicalPDG:
    """Rich traffic & physical commitment dependency graph constructed in O(N)."""

    locked: dict[str, bool]
    occupied_nodes: dict[str, str]
    future_nodes: dict[str, tuple[str, ...]]
    wait_edges: dict[str, list[str]]
    in_cycle: dict[str, bool]
    cycle_len: dict[str, int]
    chain_depth: dict[str, int]
    legal_exits: dict[str, list[str]]


def build_physical_pdg(sim: Any, *, cell_m: float = 5.0) -> PhysicalPDG:
    """Construct continuous-state PhysicalPDG using spatial bucketing (no O(N^2) scan)."""
    rids = sim.robot_ids
    buckets: dict[tuple[int, int], list[str]] = {}
    node_owners: dict[str, list[str]] = {}
    locked: dict[str, bool] = {}
    occupied_nodes: dict[str, str] = {}
    future_nodes: dict[str, tuple[str, ...]] = {}
    net = sim.mmap.network

    for rid in rids:
        rb = sim.robots[rid]
        nd_id = rb.cur_node or sim._nearest_node(rb.x, rb.y)
        occupied_nodes[rid] = nd_id
        node_owners.setdefault(nd_id, []).append(rid)
        gx, gy = int(math.floor(rb.x / cell_m)), int(math.floor(rb.y / cell_m))
        buckets.setdefault((gx, gy), []).append(rid)

        rem = tuple(rb.route_nodes[rb.route_idx : rb.route_idx + 4]) if rb.route_nodes else (nd_id,)
        future_nodes[rid] = rem

        # Commitment lock: servicing, idle-parked, inside bay spur, or close inside next node entry
        in_spur = nd_id in getattr(sim, "_node_to_spur", {})
        d_nxt = 9.0
        if rb.route_nodes and rb.route_idx + 1 < len(rb.route_nodes):
            nxt_nd = net.node(rb.route_nodes[rb.route_idx + 1])
            d_nxt = math.hypot(nxt_nd.x - rb.x, nxt_nd.y - rb.y)
        d_brake = (rb.v * rb.v) / (2.0 * MAX_DV_DT)
        locked[rid] = bool(
            rb.service_rem_s > 0.0
            or rb.phase == "idle"
            or in_spur
            or (rb.v > 0.35 and d_nxt <= max(1.05, d_brake + 0.55))
        )

    wait_edges: dict[str, list[str]] = {r: [] for r in rids}
    for rid in rids:
        rb = sim.robots[rid]
        if rb.phase == "idle" or rb.service_rem_s > 0.0:
            continue
        cands: set[str] = set()
        # 1. Path lookahead overlap on next 3 hops
        for fn in future_nodes[rid][1:]:
            for o in node_owners.get(fn, ()):
                if o != rid:
                    cands.add(o)
        # 2. Local 3x3 spatial buckets forward-cone blockers (< 4.5m)
        gx, gy = int(math.floor(rb.x / cell_m)), int(math.floor(rb.y / cell_m))
        fx, fy = math.cos(rb.theta), math.sin(rb.theta)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for oid in buckets.get((gx + dx, gy + dy), ()):
                    if oid == rid or oid in cands:
                        continue
                    ob = sim.robots[oid]
                    rx, ry = ob.x - rb.x, ob.y - rb.y
                    dist = math.hypot(rx, ry)
                    if dist <= 4.5 and (dist <= 2.2 or ((rx * fx + ry * fy) / max(1e-6, dist)) > 0.25):
                        cands.add(oid)
        # Deterministic ordering: prefer unlocked, closer, stalled blockers first
        wait_edges[rid] = sorted(
            cands,
            key=lambda o: (
                1 if locked[o] else 0,
                0 if sim.robots[o].v < 0.25 else 1,
                math.hypot(sim.robots[o].x - rb.x, sim.robots[o].y - rb.y),
                o,
            ),
        )

    # Detect local cycle & chain depth up to depth 3
    in_cycle: dict[str, bool] = {}
    cycle_len: dict[str, int] = {}
    chain_depth: dict[str, int] = {}
    for rid in rids:
        seen = {rid}
        q: deque[tuple[str, int]] = deque((nb, 1) for nb in wait_edges[rid])
        cyc = 0
        max_d = 0
        while q:
            cur, dp = q.popleft()
            max_d = max(max_d, dp)
            if dp >= 3:
                continue
            for nxt in wait_edges.get(cur, ()):
                if nxt == rid and cyc == 0:
                    cyc = dp + 1
                elif nxt not in seen:
                    seen.add(nxt)
                    q.append((nxt, dp + 1))
        in_cycle[rid] = cyc > 0
        cycle_len[rid] = cyc
        chain_depth[rid] = max_d

    return PhysicalPDG(
        locked=locked,
        occupied_nodes=occupied_nodes,
        future_nodes=future_nodes,
        wait_edges=wait_edges,
        in_cycle=in_cycle,
        cycle_len=cycle_len,
        chain_depth=chain_depth,
        legal_exits={},
    )


def find_legal_exits(sim: Any, rid: str, pdg: PhysicalPDG, t_sub: int) -> list[str]:
    """Return physically free adjacent yield exits respecting locks & spur occupancy."""
    net = sim.mmap.network
    div = sim._sub_tick_div
    plan_rt = sim.active_res_table
    rb = sim.robots[rid]
    start_node = rb.cur_node or sim._nearest_node(rb.x, rb.y)
    blk_nxt = rb.route_nodes[rb.route_idx + 1] if (rb.route_nodes and rb.route_idx + 1 < len(rb.route_nodes)) else None
    occ_other = {nd for o, nd in pdg.occupied_nodes.items() if o != rid}
    fwd_other = {fn for b in pdg.wait_edges.get(rid, ()) for fn in pdg.future_nodes.get(b, ())[:2]}

    cands: list[tuple[tuple[int, float], str]] = []
    for e in net.out_edges(start_node):
        if e.dst in occ_other or e.dst == blk_nxt:
            continue
        dst_stem = getattr(sim, "_node_to_spur", {}).get(e.dst)
        if dst_stem is not None:
            if e.dst.startswith(("D_", "W_")) or sim._active_spur_occupants(dst_stem, exclude_rid=rid):
                continue
        vcap = net.node(e.dst).capacity
        n_span = Interval(t_sub + 1, t_sub + 5 * div)
        e_span = Interval(t_sub, t_sub + 4 * div)
        if (
            plan_rt.is_node_free(e.dst, n_span, vcap, exclude_agv=rid)
            and plan_rt.is_edge_free(start_node, e.dst, e_span, e.capacity, exclude_agv=rid)
            and plan_rt.is_opposing_edge_free(start_node, e.dst, e_span, exclude_agv=rid)
        ):
            score = (0 if e.dst not in fwd_other else 1, e.length)
            cands.append((score, e.dst))
    cands.sort(key=lambda x: x[0])
    return [dst for _, dst in cands]


class PhysicalPartialConeSim(Task3RecoverySim):
    """Continuous-physics PartialCone causal incremental repair & scope comparison simulator."""

    CONE_MODES = (
        "Scope0_EgoOnly",
        "Fixed_1Hop_Cone",
        "Deterministic_PartialCone",
        "Adaptive_PartialCone",
        "Full_Fleet_Replan",
    )

    def __init__(self, mmap: Any, cone_mode: str, **sim_kw: Any) -> None:
        self.cone_mode = cone_mode
        self.cone_triggers = 0
        self.cone_commits = 0
        self.cone_rollbacks = 0
        self.cone_robots_touched_total = 0
        self.repair_latencies_ms: list[float] = []
        super().__init__(mmap, "Causal_Proactive_P31_Det", bundle=None, **sim_kw)

    def reset(self) -> None:
        self.cone_triggers = 0
        self.cone_commits = 0
        self.cone_rollbacks = 0
        self.cone_robots_touched_total = 0
        self.repair_latencies_ms = []
        super().reset()

    def _snapshot_robots(self, rids: list[str]) -> dict[str, dict[str, Any]]:
        snap: dict[str, dict[str, Any]] = {}
        for r in rids:
            rb = self.robots[r]
            snap[r] = {
                "pts": list(self._active_pts.get(r, ())),
                "route_nodes": list(rb.route_nodes),
                "route_times": list(rb.route_times),
                "route_times_sec": list(self._route_times_sec.get(r, ())),
                "route_idx": int(rb.route_idx),
                "stall_ticks": int(self._stall_ticks.get(r, 0)),
                "leg_plan": self._active_leg_plans.get(r),
                "cur_node": rb.cur_node,
            }
        return snap

    def _rollback_robots(self, snap: dict[str, dict[str, Any]]) -> None:
        plan_rt = self.active_res_table
        for r, st in snap.items():
            plan_rt.release_all(r)
            self.field.remove_agv(r)
            if st["pts"]:
                self.planner.reserve_step_points_indexed(plan_rt, r, st["pts"], park_until=None)
                self.field.add_agv_path(r, st["pts"])
                self._active_pts[r] = st["pts"]
            else:
                self._active_pts.pop(r, None)
            rb = self.robots[r]
            rb.route_nodes = st["route_nodes"]
            rb.route_times = st["route_times"]
            rb.route_idx = st["route_idx"]
            rb.cur_node = st["cur_node"]
            self._route_times_sec[r] = st["route_times_sec"]
            self._stall_ticks[r] = st["stall_ticks"]
            self._poly_cache.pop(r, None)
            if st["leg_plan"] is not None:
                self._active_leg_plans[r] = st["leg_plan"]
            else:
                self._active_leg_plans.pop(r, None)

    def _execute_atomic_cone_repair(
        self,
        ego_rid: str,
        cone_peers: list[str],
        pdg: PhysicalPDG,
        blk_nd: str,
        t_tick: int,
    ) -> bool:
        """Atomic joint cone repair: lower-committed yielders move off corridor; ego replans."""
        div = self._sub_tick_div
        t_sub = int(t_tick) * div
        plan_rt = self.active_res_table
        # Filter out strictly locked robots from revocation
        unlocked_peers = [p for p in cone_peers if not pdg.locked.get(p, True)]
        if not unlocked_peers:
            return apply_legal_recovery_action(self, ego_rid, "REROUTE", blk_nd, cone_peers, t_tick)

        cone_all = [ego_rid] + unlocked_peers
        snap = self._snapshot_robots(cone_all)
        self.cone_robots_touched_total += len(cone_all)

        # Release uncommitted futures while strictly retaining immutable braking locks on start_node
        for r in cone_all:
            rb = self.robots[r]
            sn = self._nearest_node(rb.x, rb.y)
            rb.cur_node = sn
            plan_rt.release_all(r)
            self.field.remove_agv(r)
            plan_rt.reserve_node(sn, Interval(t_sub, t_sub + 2 * div), r)

        # Step 1: Assign clean 1-hop yield sidestep or fresh path to unlocked lower-priority blockers
        moved_any = False
        for pr in unlocked_peers:
            exits = find_legal_exits(self, pr, pdg, t_sub)
            if exits:
                side_nd = exits[0]
                pr_start = self.robots[pr].cur_node
                edge_len = self.mmap.network.edge(pr_start, side_nd).length if self.mmap.network.has_edge(pr_start, side_nd) else 2.6
                tr_sub = max(2, int(math.ceil(edge_len / 0.85 / self.plan_dt_s)))
                side_pl = PlannedPath(nodes=[side_nd], arrival_steps=[t_sub + tr_sub], wait_steps=0)
                pts_p = _reserve_exact_span(plan_rt, self.mmap, pr, pr_start, t_sub, side_pl, buffer_ticks=0, sub_tick_div=div)
                self.field.add_agv_path(pr, pts_p)
                self._active_pts[pr] = list(pts_p)
                rb_p = self.robots[pr]
                rb_p.route_nodes = [pr_start, side_nd]
                rb_p.route_times = [t_tick, int(math.ceil((t_sub + tr_sub) * self.plan_dt_s / self.mmap.macro_step_s))]
                rb_p.route_idx = 0
                self._route_times_sec[pr] = [float(t_sub) * self.plan_dt_s, float(t_sub + tr_sub) * self.plan_dt_s]
                self._poly_cache.pop(pr, None)
                self._stall_ticks[pr] = 0
                moved_any = True
            else:
                # Re-reserve blocker cleanly in place over horizon lock if no sidestep exit exists
                pr_start = self.robots[pr].cur_node
                plan_rt.reserve_node(pr_start, Interval(t_sub, t_sub + 4 * div), pr)

        # Step 2: Replan higher-priority ego through newly cleared cone
        rb_e = self.robots[ego_rid]
        goal_e = rb_e.cur_task.pickup if (rb_e.cur_task and rb_e.phase == "to_pickup") else (rb_e.cur_task.dropoff if rb_e.cur_task else rb_e.cur_node)
        pl_e = plan_kinodynamic_spacetime_astar(
            self,
            ego_rid,
            goal_e,
            t_sub,
            res_table=plan_rt,
            gamma=self.p3_cfg.gamma,
            turn_cost_s=self.p3_cfg.turn_cost_s,
            buffer_ticks=0,
        )
        self.replans += 1
        if pl_e is not None and pl_e.nodes and moved_any:
            pts_e = _reserve_exact_span(plan_rt, self.mmap, ego_rid, rb_e.cur_node, t_sub, pl_e, buffer_ticks=0, sub_tick_div=div)
            self.field.add_agv_path(ego_rid, pts_e)
            self._active_pts[ego_rid] = list(pts_e)
            w_n = [rb_e.cur_node]
            w_s = [t_sub]
            for nd_id, step_t in zip(pl_e.nodes, pl_e.arrival_steps):
                if w_n[-1] != nd_id:
                    w_n.append(nd_id)
                    w_s.append(int(step_t))
            sec_e = [float(tk) * self.plan_dt_s for tk in w_s]
            rb_e.route_nodes = w_n
            rb_e.route_times = [int(math.ceil(s / self.mmap.macro_step_s - 1e-9)) for s in sec_e]
            rb_e.route_idx = 0
            self._route_times_sec[ego_rid] = sec_e
            self._poly_cache.pop(ego_rid, None)
            self._stall_ticks[ego_rid] = 0
            self._last_recovery_t_s[ego_rid] = self.t_s
            self.cone_commits += 1
            return True

        # Exact atomic rollback on failure (zero partial orphan state)
        self._rollback_robots(snap)
        self.cone_rollbacks += 1
        return apply_legal_recovery_action(self, ego_rid, "REROUTE", blk_nd, cone_peers, t_tick)

    def _select_cone_peers(self, rid: str, pdg: PhysicalPDG, blk_peers: list[str]) -> list[str]:
        """Select dependency cone peers under each scope policy."""
        direct = [p for p in pdg.wait_edges.get(rid, []) if not pdg.locked.get(p, True)]
        if not direct:
            direct = [p for p in blk_peers if not pdg.locked.get(p, True)]
        if self.cone_mode == "Scope0_EgoOnly":
            return []
        if self.cone_mode == "Fixed_1Hop_Cone":
            return direct[:1]
        if self.cone_mode == "Deterministic_PartialCone":
            if pdg.in_cycle.get(rid, False) or len(direct) >= 1:
                return direct[:1]
            return []
        if self.cone_mode == "Adaptive_PartialCone":
            hop1 = direct[:1]
            if not hop1:
                return []
            if pdg.in_cycle.get(rid, False) or pdg.chain_depth.get(rid, 0) >= 2:
                hop2 = [q for q in pdg.wait_edges.get(hop1[0], []) if q != rid and q not in hop1 and not pdg.locked.get(q, True)]
                return (hop1 + hop2[:1])[:2]
            return hop1
        if self.cone_mode == "Full_Fleet_Replan":
            return [o for o in self.robot_ids if o != rid and not pdg.locked.get(o, True)]
        return []

    def _macro_coordinate(self) -> None:
        t_tick = self.macro_tick
        # Advance goal legs post-sidestep cleanly
        for rid in self.robot_ids:
            rb = self.robots[rid]
            if rb.phase != "idle" and rb.cur_task is not None and rb.service_rem_s <= 0.0 and rb.route_nodes:
                true_goal = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff
                if rb.route_nodes[-1] != true_goal and rb.route_idx + 1 >= len(rb.route_nodes):
                    self._plan_robot(rid, true_goal, t_tick)

        pdg: PhysicalPDG | None = None
        stall_req = int(round(self.rec_cfg.stall_trigger_s / DT_MICRO))
        for rid in self.robot_ids:
            rb = self.robots[rid]
            if rb.phase == "idle" or rb.cur_task is None or rb.service_rem_s > 0.0 or not rb.route_nodes:
                continue
            if (self.t_s - self._last_recovery_t_s.get(rid, -999.0)) < self.rec_cfg.recovery_cooldown_s:
                continue

            stalled_now = self._stall_ticks.get(rid, 0) >= stall_req
            blk_nd, peers, intr_near = detect_causal_blocked_targets(self, rid)
            if blk_nd is None or not (stalled_now or peers or intr_near):
                continue

            feats = extract_causal_feature_dict(self, rid, blk_nd, peers, intr_near, include_action_windows=False)
            proactive_fire = (
                not stalled_now
                and feats["ego_in_bay_spur"] < 0.5
                and feats["cone_conflicts_15s"] >= 2.0
                and (feats["ego_eta_slack_s"] <= 6.0 or len(peers) >= 1)
                and feats["detour_alt_deg"] >= 1.0
            )
            reactive_fire = stalled_now and (intr_near or peers)
            if not reactive_fire and not proactive_fire:
                continue

            if pdg is None:
                pdg = build_physical_pdg(self)

            t0 = time.perf_counter()
            self.cone_triggers += 1
            cone_peers = self._select_cone_peers(rid, pdg, peers)
            if not cone_peers:
                apply_legal_recovery_action(self, rid, "REROUTE", blk_nd, peers, t_tick)
                self.cone_robots_touched_total += 1
            else:
                self._execute_atomic_cone_repair(rid, cone_peers, pdg, blk_nd, t_tick)
            self._last_recovery_t_s[rid] = self.t_s
            self.repair_latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        super(LearnedClosedLoopSim, self)._macro_coordinate()


def _task3_cone_worker(args: tuple[str, int, str, int, float]) -> dict[str, Any]:
    scene_name, n_robots, mode, sd, hz = args
    sd = assert_care_non_blind(sd)
    if scene_name.startswith("ScaleB_"):
        mp = build_scale_b_continuous_map(n_robots)
        n_tasks = max(16, n_robots * 2)
        ekw = dict(disturb_slow_prob=0.16, obs_noise_pos_m=0.06, reservation_lag_s=0.4)
    else:
        mp, n_robots, n_tasks, hz_def, ekw = build_unseen_carl_scenario(scene_name)
        hz = min(hz, hz_def)

    t0 = time.perf_counter()
    c0 = time.process_time()
    sim = PhysicalPartialConeSim(mp, mode, n_robots=n_robots, n_tasks=n_tasks, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    res = sim.run_episode(sim.build_controller(), controller_name=f"Cone_{mode}_{scene_name}_{n_robots}")
    wall_s = time.perf_counter() - t0
    cpu_s = time.process_time() - c0
    min_cl = min(sim._min_clear_samples) if sim._min_clear_samples else res.mean_min_clear_m
    avg_touched = round(float(sim.cone_robots_touched_total) / max(1, sim.cone_triggers), 2) if sim.cone_triggers else 0.0
    return {
        "scene": scene_name,
        "n_robots": n_robots,
        "cone_mode": mode,
        "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "completed_tasks": int(res.completed_tasks),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "zero_collisions": bool(res.zero_collisions),
        "min_clearance_m": round(float(min_cl), 4),
        "cone_triggers": sim.cone_triggers,
        "cone_commits": sim.cone_commits,
        "cone_rollbacks": sim.cone_rollbacks,
        "avg_robots_touched": avg_touched,
        "repair_p95_ms": _pct(sim.repair_latencies_ms, 0.95),
        "wall_s": round(wall_s, 2),
        "cpu_s": round(cpu_s, 2),
        "peak_rss_mb": get_peak_rss_mb(),
    }


def main() -> None:
    CARE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    print("=== [Task 3] Physical PDG + PartialCone Repair Scope Ablation (N=16, 32, 64) ===", flush=True)
    scenes = [
        ("Unseen_CrossDock_28x28", 10, 180.0),
        ("Unseen_MergeLoop_24x24", 8, 180.0),
        ("ScaleB_16", 16, 120.0),
        ("ScaleB_32", 32, 120.0),
        ("ScaleB_64", 64, 120.0),
    ]
    modes = PhysicalPartialConeSim.CONE_MODES
    jobs = [(sc, nr, md, sd, hz) for sc, nr, hz in scenes for md in modes for sd in (6301, 6302)]
    rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=8) as pool:
        for f in as_completed([pool.submit(_task3_cone_worker, j) for j in jobs]):
            r = f.result()
            rows.append(r)
            print(
                f"  [{r['scene']:22s} N={r['n_robots']:2d}] {r['cone_mode']:25s} comp={100*r['comp_rate']:5.1f}% "
                f"stall={r['stalled_s']:5.1f}s touched={r['avg_robots_touched']:4.1f} "
                f"P95={r['repair_p95_ms']:5.2f}ms ZeroCol={r['zero_collisions']}",
                flush=True,
            )

    summary: list[dict[str, Any]] = []
    for sc, nr, _hz in scenes:
        for md in modes:
            sub = [r for r in rows if r["scene"] == sc and r["cone_mode"] == md]
            summary.append({
                "scene": sc,
                "n_robots": nr,
                "cone_mode": md,
                "comp_rate_mean": round(sum(r["comp_rate"] for r in sub) / len(sub), 4),
                "stalled_s_mean": round(sum(r["stalled_s"] for r in sub) / len(sub), 1),
                "all_zero_col": all(r["zero_collisions"] for r in sub),
                "min_clear_m": min(r["min_clearance_m"] for r in sub),
                "avg_touched": round(sum(r["avg_robots_touched"] for r in sub) / len(sub), 2),
                "repair_p95_ms": max(r["repair_p95_ms"] for r in sub),
                "wall_s_mean": round(sum(r["wall_s"] for r in sub) / len(sub), 2),
                "peak_rss_mb": max(r["peak_rss_mb"] for r in sub),
            })

    payload = {"wall_s": round(time.perf_counter() - t0, 2), "summary": summary, "rows": rows}
    (CARE_OUT_DIR / "physical_partial_cone_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 3: Continuous Physical `PDG` + `PartialCone` Incremental Repair Report",
        "",
        f"> 总耗时 `{payload['wall_s']:.1f} s` · 严格局部依赖截断、保护已承诺/锁止车体、原子 Commit/Rollback 验证",
        "",
        "| 场景 | AMRs | 策略范围 | 均完工率 | 均停滞 (s) | 均涉及车数 | 修复 P95 (ms) | Wall (s) | MinClear(m) | ZeroCol | PeakRSS |",
        "|---|---:|---|---:|---:|---:|---:|---:|---:|:---:|---:|",
    ]
    for s in summary:
        md.append(
            f"| `{s['scene']}` | {s['n_robots']} | `{s['cone_mode']}` | **{100*s['comp_rate_mean']:.2f}%** | "
            f"{s['stalled_s_mean']:.1f} | {s['avg_touched']:.2f} | {s['repair_p95_ms']:.2f} | "
            f"{s['wall_s_mean']:.2f} | {s['min_clear_m']:.3f} | `{s['all_zero_col']}` | {s['peak_rss_mb']:.1f}MB |"
        )
    (CARE_OUT_DIR / "physical_partial_cone_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 3 Physical PartialCone Report -> {CARE_OUT_DIR / 'physical_partial_cone_report.md'}", flush=True)


if __name__ == "__main__":
    main()
