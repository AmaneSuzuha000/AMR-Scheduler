"""Non-invasive runtime adapter for running official CPS-A* reference planners.

Allows running `official_cpsastar_ref/path_planner.py` (`IntegratedAGVPlanner`)
and `official_cpsastar_ref/lifelong_path_planner_lifelong.py` (`LifelongPlanner`)
without editing any file inside the frozen `official_cpsastar_ref/` directory.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
import heapq
import io
import math
import pathlib
import sys
import time
import types
from typing import Any, Optional

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.network import Network
from experiments.cps_astar_routing.cps_astar_graph import (
    CPSGraphFieldConfig,
    CPSAStarConfig,
    CPSAStarGraphPlanner,
    GraphCongestionField,
)
from experiments.track_r_cpsa.cpsa_pure_runner import (
    LifelongResult,
    OneShotResult,
    verify_mapf_trace_safety,
)
from experiments.track_r_cpsa.maps_and_workloads import (
    GridMapSpec,
    build_map_warehouse_40x40,
    build_official_trc_map,
)
from experiments.track_r_cpsa.official_cpsastar_ref import (
    Conflict_Field_Updater as _off_cfu,
    Segment_Planner as _off_sp,
    Ticket_Manager as _off_tm,
    map_config as _off_mc,
)

_SHIMS_INSTALLED = False


def install_official_ref_shims() -> None:
    """Register runtime `experiments.revision.*` aliases pointing to `official_cpsastar_ref`."""
    global _SHIMS_INSTALLED
    if _SHIMS_INSTALLED:
        return

    class LifelongSegmentPlannerAdapter(_off_sp.SegmentPlanner):
        """Non-invasive adapter supplying `agv_info`, wait/turn switches & expansion counters."""

        def __init__(
            self,
            grid: Any,
            ticket_manager: Any,
            conflict_updater: Any,
            use_lookahead_congestion: bool = True,
            *,
            max_wait: int | None = 2,
            default_turn_penalty: bool = True,
            track_expansions: bool = True,
        ) -> None:
            super().__init__(
                grid,
                ticket_manager,
                conflict_updater,
                use_lookahead_congestion=use_lookahead_congestion,
            )
            self.MAX_WAIT = 10_000 if max_wait is None else int(max_wait)
            self.default_turn_penalty = bool(default_turn_penalty)
            self.track_expansions = bool(track_expansions)
            self.last_expansions = 0
            self.total_expansions = 0

        def plan_agv(
            self,
            agv_id: str,
            waypoints: list[tuple[int, int]],
            priority: float,
            current_time: float,
            enable_turn_penalty: bool = True,
            agv_info: dict[str, Any] | None = None,
        ) -> tuple[list[tuple[int, int]] | None, list[float] | None]:
            del agv_info  # official discrete benchmarks use unit speed=1.0 step/tick
            self.enable_turn_penalty = bool(enable_turn_penalty and self.default_turn_penalty)
            full_path: list[tuple[int, int]] = []
            full_times: list[float] = []
            seg_start = float(current_time)

            for i in range(len(waypoints) - 1):
                start, end = waypoints[i], waypoints[i + 1]
                if start == end:
                    seg, seg_t = [start], [round(seg_start, 1)]
                else:
                    seg, seg_t = self._plan_segment_instrumented(
                        agv_id, start, end, seg_start, priority
                    )
                if not seg:
                    self.ticket_manager.release_all(agv_id)
                    return None, None
                if i == 0:
                    full_path.extend(seg)
                    full_times.extend(seg_t)
                else:
                    full_path.extend(seg[1:])
                    full_times.extend(seg_t[1:])
                seg_start = seg_t[-1]
            return (full_path if waypoints else []), (full_times if waypoints else [])

        def _plan_segment_instrumented(
            self,
            agv_id: str,
            start: tuple[int, int],
            end: tuple[int, int],
            start_time: float,
            priority: float,
        ) -> tuple[list[tuple[int, int]] | None, list[float] | None]:
            """Exact copy of official `SegmentPlanner._plan_segment` with expansion telemetry."""
            move_time = 1.0
            delta_t = self.conflict_updater.delta
            open_heap: list[tuple[float, float, float, float, tuple[int, int]]] = []
            initial_h = self._heuristic(start, end, start_time, priority)
            heapq.heappush(open_heap, (initial_h, initial_h, 0.0, start_time, start))
            g_score = {(start[0], start[1], start_time): 0.0}
            came_from: dict[tuple[int, int, float], tuple[int, int, float]] = {}
            exp = 0
            max_exp = 12_000

            while open_heap and exp < max_exp:
                _, _, _, current_time, current = heapq.heappop(open_heap)
                x, y = current
                if current == end:
                    self.last_expansions = exp
                    self.total_expansions += exp
                    path, times = self._reconstruct_path_with_time(came_from, (x, y, current_time))
                    if self._reserve_tickets(agv_id, path, times, priority):
                        return path, times
                    return None, None

                exp += 1
                neighbors: list[tuple[tuple[int, int], float, bool]] = []
                for dx, dy in ((0, 1), (1, 0), (0, -1), (-1, 0)):
                    nx, ny = x + dx, y + dy
                    npos = (nx, ny)
                    atime = round(current_time + move_time, 1)
                    if not self._is_valid_neighbor(npos):
                        continue
                    if self._has_node_conflict(npos, atime, agv_id, priority):
                        continue
                    if self._has_edge_conflict(nx, ny, x, y, current_time, agv_id, priority):
                        continue
                    neighbors.append((npos, atime, False))

                consecutive_waits = 0
                cur_state = (x, y, current_time)
                if cur_state in came_from:
                    px, py, pt = came_from[cur_state]
                    if (px, py) == (x, y):
                        temp_state = (px, py, pt)
                        consecutive_waits = 1
                        while temp_state in came_from:
                            p = came_from[temp_state]
                            if p[0] != temp_state[0] or p[1] != temp_state[1]:
                                break
                            consecutive_waits += 1
                            temp_state = p
                if consecutive_waits < self.MAX_WAIT:
                    wait_time = current_time + delta_t
                    if not self._has_node_conflict(current, wait_time, agv_id, priority):
                        neighbors.append((current, wait_time, True))

                for npos, atime, is_wait in neighbors:
                    nx, ny = npos
                    prev_g = g_score.get((x, y, current_time), float("inf"))
                    turn_pen = self._calculate_turn_penalty(
                        dir_at_node=current,
                        new_pos=npos,
                        prev_dir=self._get_direction(came_from, (x, y, current_time)),
                    )
                    move_cost = delta_t if is_wait else move_time
                    slot = int(atime // self.conflict_updater.delta)
                    cur_conf = self.congestion_dict.get((nx, ny, slot), 0.0)
                    tentative_g = prev_g + move_cost + turn_pen + (5.0 * cur_conf)
                    state = (nx, ny, atime)
                    if state in g_score and tentative_g >= g_score[state]:
                        continue
                    g_score[state] = tentative_g
                    came_from[state] = (x, y, current_time)
                    h_val = self._heuristic(npos, end, atime, priority)
                    heapq.heappush(open_heap, (tentative_g + h_val, h_val, tentative_g, atime, npos))

            self.last_expansions = exp
            self.total_expansions += exp
            self.ticket_manager.release_all(agv_id)
            return None, None

        def replan_agv_fixed(
            self,
            agv_id: str,
            agv_info: dict[str, Any],
            start_position: tuple[int, int],
            goal_position: tuple[int, int],
            start_time: float,
            priority: float,
            *,
            repair_g_bug: bool = False,
        ) -> tuple[list[tuple[int, int]] | None, list[float] | None, int]:
            """Expose official `replan_agv` alongside repaired `prev_g` accumulation."""
            speed = agv_info[agv_id]["speed"]
            move_time = 1.0 / speed
            delta_t = self.conflict_updater.delta
            open_heap: list[tuple[float, tuple[int, int], float]] = []
            heapq.heappush(
                open_heap,
                (self._heuristic(start_position, goal_position, start_time, priority), start_position, start_time),
            )
            g_score = {(start_position[0], start_position[1], start_time): 0.0}
            came_from: dict[tuple[int, int, float], tuple[int, int, float]] = {}
            exp = 0
            while open_heap and exp < 20_000:
                _, current, current_time = heapq.heappop(open_heap)
                if current == goal_position:
                    path, times = self._reconstruct_path_with_time(came_from, (*current, current_time))
                    if self._reserve_tickets(agv_id, path, times, priority):
                        return path, times, exp
                    return None, None, exp
                exp += 1
                neighbors: list[tuple[tuple[int, int], float, bool]] = []
                x, y = current
                for dx, dy in ((0, 1), (1, 0), (0, -1), (-1, 0)):
                    nx, ny = x + dx, y + dy
                    npos = (nx, ny)
                    atime = current_time + move_time
                    if (
                        self._is_valid_position(npos)
                        and not self._has_node_conflict(npos, atime, agv_id, priority)
                        and not self._has_edge_conflict(nx, ny, x, y, current_time, agv_id, priority)
                    ):
                        neighbors.append((npos, atime, False))
                wtime = current_time + delta_t
                if not self._has_node_conflict(current, wtime, agv_id, priority):
                    neighbors.append((current, wtime, True))

                prev_g = g_score[(x, y, current_time)]
                prev_dir = self._get_direction(came_from, (x, y, current_time))
                for npos, atime, is_wait in neighbors:
                    nx, ny = npos
                    state = (nx, ny, atime)
                    cost = delta_t if is_wait else move_time
                    if repair_g_bug:
                        turn_pen = self._calculate_turn_penalty(current, npos, prev_dir)
                        slot = int(atime // self.conflict_updater.delta)
                        cur_conf = self.congestion_dict.get((nx, ny, slot), 0.0)
                        tentative_g = prev_g + cost + turn_pen + (5.0 * cur_conf)
                    else:
                        # Exact buggy line 347 of official Segment_Planner.py: discards prev_g, turn & phi
                        tentative_g = current_time + cost
                    if state in g_score and tentative_g >= g_score[state]:
                        continue
                    g_score[state] = tentative_g
                    came_from[state] = (x, y, current_time)
                    h = self._heuristic(npos, goal_position, atime, priority)
                    heapq.heappush(open_heap, (tentative_g + h, npos, atime))
            return None, None, exp

    class LifelongConflictFieldUpdaterAdapter(_off_cfu.ConflictFieldUpdater):
        """Expose author Lifelong `cleanup_expired_slots(current_time)` cleanly."""

        def cleanup_expired_slots(self, current_time: float) -> None:
            cur_slot = int(current_time // self.delta)
            for k in [k for k in self.smoothed_dict if k[2] < cur_slot]:
                del self.smoothed_dict[k]
            for k in [k for k in self.path_conflict_dict if k[2] < cur_slot]:
                del self.path_conflict_dict[k]
            for k in [k for k in self.last_path_conflict_dict if k[2] < cur_slot]:
                del self.last_path_conflict_dict[k]

    def _pkg(name: str) -> types.ModuleType:
        mod = types.ModuleType(name)
        mod.__path__ = []
        return mod

    sp_shim = types.ModuleType("experiments.revision.R1_07_08_delta.CPS_A_lifelong.Segment_Planner")
    sp_shim.SegmentPlanner = LifelongSegmentPlannerAdapter
    cfu_shim = types.ModuleType("experiments.revision.R1_07_08_delta.CPS_A_lifelong.Conflict_Field_Updater")
    cfu_shim.ConflictFieldUpdater = LifelongConflictFieldUpdaterAdapter

    for name, mod in (
        ("experiments.revision", _pkg("experiments.revision")),
        ("experiments.revision.R1_05_06_gaussian", _pkg("experiments.revision.R1_05_06_gaussian")),
        ("experiments.revision.R1_05_06_gaussian.map_config", _off_mc),
        ("experiments.revision.R1_07_08_delta", _pkg("experiments.revision.R1_07_08_delta")),
        ("experiments.revision.R1_07_08_delta.CPS_A_lifelong", _pkg("experiments.revision.R1_07_08_delta.CPS_A_lifelong")),
        ("experiments.revision.R1_07_08_delta.CPS_A_lifelong.Conflict_Field_Updater", cfu_shim),
        ("experiments.revision.R1_07_08_delta.CPS_A_lifelong.Ticket_Manager", _off_tm),
        ("experiments.revision.R1_07_08_delta.CPS_A_lifelong.Segment_Planner", sp_shim),
    ):
        sys.modules.setdefault(name, mod)

    _SHIMS_INSTALLED = True


def grid_spec_to_official_gridmap(grid_spec: GridMapSpec) -> Any:
    """Convert `GridMapSpec` to official `path_planner.GridMap` preserving exact obstacles."""
    from experiments.track_r_cpsa.official_cpsastar_ref.path_planner import GridMap

    gm = GridMap(width=grid_spec.width, height=grid_spec.height, cell_size=1)
    for ox, oy in grid_spec.obstacles:
        gm.add_static_obstacle(ox, oy)
    return gm


def build_p0_grid_spec(code: str) -> GridMapSpec:
    """Build matched `GridMapSpec` for Official Map A/B/C or Warehouse_40x40."""
    norm = code.strip().upper()
    if norm in ("A", "B", "C"):
        return build_official_trc_map(norm)
    if norm in ("WAREHOUSE", "WAREHOUSE_40X40", "W40"):
        return build_map_warehouse_40x40()
    raise ValueError(f"Unsupported P0 map code: {code!r}")


@dataclass(frozen=True)
class OfficialOneShotOutcome:
    algo: str
    map_name: str
    seed: int
    n_agvs: int
    n_success: int
    success_rate: float
    apl: float
    avg_congestion: float
    total_expansions: int
    ticket_conflicts: int
    post_arrival_trace_safe: bool
    trace_issues: list[str]
    wall_ms: float


def _xy_to_nid(xy: tuple[int, int]) -> str:
    return GridMapSpec.cell_id(int(xy[0]), int(xy[1]))


def run_official_oneshot(
    grid_spec: GridMapSpec,
    waypoints_tasks: list[dict[str, Any]],
    *,
    use_lookahead: bool,
    seed: int,
    max_wait: int | None = 2,
    enable_turn_penalty: bool = True,
    algo_label: str = "Official_IntegratedAGVPlanner",
) -> OfficialOneShotOutcome:
    """Run author `IntegratedAGVPlanner` on 2- or 3-waypoint one-shot requests."""
    install_official_ref_shims()
    from experiments.track_r_cpsa.official_cpsastar_ref.path_planner import IntegratedAGVPlanner

    gm = grid_spec_to_official_gridmap(grid_spec)
    t0 = time.perf_counter()
    planner = IntegratedAGVPlanner(gm, use_lookahead_congestion=use_lookahead)
    sp_mod = sys.modules["experiments.revision.R1_07_08_delta.CPS_A_lifelong.Segment_Planner"]
    planner.segment_planner = sp_mod.SegmentPlanner(
        gm,
        planner.ticket_manager,
        planner.conflict_updater,
        use_lookahead_congestion=use_lookahead,
        max_wait=max_wait,
        default_turn_penalty=enable_turn_penalty,
    )

    parsed: dict[str, dict[str, Any]] = {}
    for row in waypoints_tasks:
        aid = str(row["agv_id"])
        pos = tuple(row["agv_position"])
        src = tuple(row["source"])
        dst = tuple(row["destination"])
        parsed[aid] = {
            "agv_position": pos,
            "source": src,
            "destination": dst,
            "waypoints": [pos, src, dst],
            "constraints": dict(row.get("constraints", {"priority": "normal", "time_limit": None})),
        }

    with contextlib.redirect_stdout(io.StringIO()):
        paths = planner.batch_plan(parsed)
    wall_ms = (time.perf_counter() - t0) * 1000.0

    # Check native TicketManager conflicts AND full horizon trace safety (including parked goals)
    tm = planner.ticket_manager
    tk_conf = sum(1 for d in tm.node_reservations.values() if len(d) > 1) + sum(
        1 for d in tm.edge_reservations.values() if len(d) > 1
    )

    n_ok = len(paths)
    apls: list[int] = []
    max_t = 1
    traces: dict[str, dict[int, str]] = {}
    for aid, info in planner.agv_tasks.items():
        p = info.get("path") or []
        ts = info.get("times") or []
        if p and ts:
            apls.append(max(0, len(p) - 1))
            max_t = max(max_t, int(round(ts[-1])))
            tr: dict[int, str] = {}
            for xy, tk in zip(p, ts):
                tr[int(round(tk))] = _xy_to_nid(xy)
            last_nid = _xy_to_nid(p[-1])
            traces[aid] = tr
            traces[aid]["__last_t__"] = int(round(ts[-1]))  # temp marker resolved below
            traces[aid]["__last_nid__"] = last_nid
    # Fill parked goal positions up to max_t to detect post-arrival collisions omitted by TicketManager
    for aid, tr in traces.items():
        lt = int(tr.pop("__last_t__"))
        ln = str(tr.pop("__last_nid__"))
        for tt in range(lt + 1, max_t + 1):
            tr[tt] = ln

    safe_ok, issues = verify_mapf_trace_safety(grid_spec.network, traces) if traces else (True, [])
    smoothed = planner.segment_planner.congestion_dict or {}
    cong_vals = [
        float(smoothed.get((xy[0], xy[1], int(tk // planner.conflict_updater.delta)), 0.0))
        for aid, info in planner.agv_tasks.items()
        if info.get("path")
        for xy, tk in zip(info["path"], info["times"])
    ]
    return OfficialOneShotOutcome(
        algo=algo_label,
        map_name=grid_spec.name,
        seed=int(seed),
        n_agvs=len(waypoints_tasks),
        n_success=n_ok,
        success_rate=round(n_ok / max(1, len(waypoints_tasks)), 4),
        apl=round(sum(apls) / max(1, len(apls)), 2),
        avg_congestion=round(sum(cong_vals) / max(1, len(cong_vals)), 4),
        total_expansions=int(planner.segment_planner.total_expansions),
        ticket_conflicts=int(tk_conf),
        post_arrival_trace_safe=bool(safe_ok),
        trace_issues=issues[:8],
        wall_ms=round(wall_ms, 2),
    )


def run_official_lifelong(
    grid_spec: GridMapSpec,
    init_positions_nid: dict[str, str],
    request_stream: list[tuple[str, str, str]],
    *,
    horizon: int = 300,
    seed: int = 0,
    use_priority_replan: bool = False,
    use_lookahead: bool = True,
    max_wait: int | None = 2,
    enable_turn_penalty: bool = True,
    algo_label: str = "Official_LifelongPlanner",
) -> dict[str, Any]:
    """Run author `LifelongPlanner` under silent capture + strict per-step trace verification."""
    install_official_ref_shims()
    from experiments.track_r_cpsa.official_cpsastar_ref.lifelong_path_planner_lifelong import (
        LifelongPlanner,
    )

    gm = grid_spec_to_official_gridmap(grid_spec)
    init_xy = {aid: GridMapSpec.parse_cell_id(nid) for aid, nid in sorted(init_positions_nid.items())}
    agv_info = {aid: {"speed": 1.0} for aid in init_xy}
    task_q = [
        (GridMapSpec.parse_cell_id(pu), GridMapSpec.parse_cell_id(do))
        for _, pu, do in request_stream
    ]

    lp = LifelongPlanner(
        gm,
        agv_info,
        init_xy,
        task_q,
        use_priority_replan=use_priority_replan,
    )
    sp_mod = sys.modules["experiments.revision.R1_07_08_delta.CPS_A_lifelong.Segment_Planner"]
    lp.segment_planner = sp_mod.SegmentPlanner(
        gm,
        lp.ticket_manager,
        lp.conflict_updater,
        use_lookahead_congestion=use_lookahead,
        max_wait=max_wait,
        default_turn_penalty=enable_turn_penalty,
    )

    # Record per-integer-step traces across exact author simulation loop
    traces: dict[str, dict[int, str]] = {aid: {0: _xy_to_nid(pos)} for aid, pos in init_xy.items()}
    t0 = time.perf_counter()
    with contextlib.redirect_stdout(io.StringIO()):
        cycle = 0
        while lp.current_time < horizon:
            lp._assign_new_tasks()
            if not lp.agv_tasks and not lp.task_queue:
                break
            lp._plan_one_batch()
            lp._simulate_one_step()
            t_cur = int(round(lp.current_time))
            if t_cur <= horizon:
                for aid in init_xy:
                    traces[aid][t_cur] = _xy_to_nid(lp.agv_positions[aid])
            lp.ticket_manager.release(lp.current_time)
            lp._clean_completed_tasks()
            lp.USE_CON = True
            if cycle % 50 == 0:
                lp.conflict_updater.cleanup_expired_slots(lp.current_time)
            cycle += 1
    wall_ms = (time.perf_counter() - t0) * 1000.0

    # Fill any gaps between jumped timestamps when all executing paths ended on discrete integer steps
    max_recorded = min(horizon, int(round(lp.current_time)))
    for aid in traces:
        last_n = traces[aid][0]
        for tt in range(max_recorded + 1):
            if tt in traces[aid]:
                last_n = traces[aid][tt]
            else:
                traces[aid][tt] = last_n

    safe_ok, issues = verify_mapf_trace_safety(grid_spec.network, traces)
    comp = len(lp.completed_tasks)
    eff_t = max(1.0, min(float(horizon), float(lp.current_time)))
    return {
        "algo": algo_label,
        "map_name": grid_spec.name,
        "seed": int(seed),
        "n_agvs": len(init_xy),
        "horizon": int(horizon),
        "sim_time_reached": round(float(lp.current_time), 2),
        "completed_tasks": int(comp),
        "throughput": round(comp / eff_t, 4),
        "total_assigned": int(lp.total_assigned_tasks),
        "total_expansions": int(lp.segment_planner.total_expansions),
        "zero_conflicts": bool(safe_ok),
        "n_trace_issues": len(issues),
        "trace_issues_sample": issues[:6],
        "wall_ms": round(wall_ms, 2),
    }


def make_author_oneshot_tasks_on_spec(
    grid_spec: GridMapSpec,
    n_tasks: int,
    *,
    seed: int,
    map_code: str,
) -> list[dict[str, Any]]:
    """Use author `task_generator.generate_test_tasks` directly on Map A/B/C layouts."""
    install_official_ref_shims()
    from experiments.track_r_cpsa.official_cpsastar_ref import task_generator as _tg

    code = map_code.strip().upper()
    shelf_map, outbound, _ = _off_mc.ALL_MAPS[code]
    return _tg.generate_test_tasks(
        n_tasks=n_tasks,
        shelf_map=shelf_map,
        outbound_zones=outbound,
        grid_width=grid_spec.width,
        grid_height=grid_spec.height,
        seed=seed,
    )
