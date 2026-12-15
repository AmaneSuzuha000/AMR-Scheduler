"""Static deterministic IS3AP common subproblem (Level-0) with exact CP-SAT reference.

This module isolates a deliberately small shared subproblem matching the EJOR
2026 IS3AP model: a fixed-order pull flow line with assembly operations,
homogeneous AGV product transport and continuous AMR material supply.  It is a
static, offline, single-AGV/single-AMR, collision-free, battery-free reference
problem.  CP-SAT returns an exact optimum for this restricted domain; the bound
scope does *not* extend to the full dynamic heterogeneous AMR-Scheduler problem.

An independent pure-Python replay verifier checks every timing/precedence/route
constraint and recomputes the makespan without relying on CP-SAT.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from time import perf_counter

from ortools.sat.python import cp_model


@dataclass(frozen=True, slots=True)
class IS3APInstance:
    """Small static deterministic IS3AP-style instance.

    Locations are ``loading`` (AGV start), stations ``0..S-1`` and ``finished``
    for AGV moves; ``warehouse`` is the AMR depot.  ``travel_s`` is a square
    symmetric integer matrix over all locations.  Jobs are processed in fixed
    permutation ``0..J-1`` at each station; no intermediate buffer is allowed
    (a job occupies its station until its outbound transport starts).
    """

    name: str
    processing_s: tuple[tuple[int, ...], ...]  # [job][station]
    travel_s: tuple[tuple[int, ...], ...]      # locations: [L, S0..S-1, W, F]
    agv_load_unload_s: int = 1
    amr_handle_s: int = 2
    num_agv: int = 1
    num_amr: int = 1
    supply_strategy: str = 'continuous'

    def __post_init__(self):
        jobs = len(self.processing_s)
        stations = len(self.processing_s[0]) if jobs else 0
        if jobs < 1 or stations < 1:
            raise ValueError('instance requires at least one job and one station')
        if any(len(row) != stations for row in self.processing_s):
            raise ValueError('processing_s must be rectangular')
        if any(type(value) is not int or value < 0 for row in self.processing_s for value in row):
            raise ValueError('processing times must be nonnegative integers')
        if type(self.agv_load_unload_s) is not int or self.agv_load_unload_s < 0:
            raise ValueError('agv_load_unload_s must be a nonnegative integer')
        if type(self.amr_handle_s) is not int or self.amr_handle_s < 0:
            raise ValueError('amr_handle_s must be a nonnegative integer')
        if self.num_agv != 1 or self.num_amr != 1:
            raise ValueError('Common Subproblem Level-0 supports one AGV and one AMR')
        if self.supply_strategy != 'continuous':
            raise ValueError('Common Subproblem Level-0 models continuous AMR replenishment only')
        expected = stations + 3  # loading + stations + warehouse + finished
        if len(self.travel_s) != expected or any(len(row) != expected for row in self.travel_s):
            raise ValueError(f'travel_s must be {expected}x{expected}')
        if any(type(v) is not int or v < 0 for row in self.travel_s for v in row):
            raise ValueError('travel_s entries must be nonnegative integers')

    @property
    def jobs(self) -> int:
        return len(self.processing_s)

    @property
    def stations(self) -> int:
        return len(self.processing_s[0])

    @property
    def loading(self) -> int:
        return 0

    def station_loc(self, station: int) -> int:
        return 1 + station

    @property
    def warehouse(self) -> int:
        return 1 + self.stations

    @property
    def finished(self) -> int:
        return 2 + self.stations

    def move_duration(self, job: int, move: int) -> int:
        pickup, dropoff = self.move_locations(job, move)
        return self.travel_s[pickup][dropoff] + self.agv_load_unload_s

    def move_locations(self, job: int, move: int) -> tuple[int, int]:
        # move 0: loading -> station 0; move s: station s-1 -> station s;
        # move S: station S-1 -> finished.
        if move == 0:
            return self.loading, self.station_loc(0)
        if move < self.stations:
            return self.station_loc(move - 1), self.station_loc(move)
        if move == self.stations:
            return self.station_loc(self.stations - 1), self.finished
        raise IndexError(move)

    def deadhead(self, previous_move: tuple[int, int] | None, next_move: tuple[int, int]) -> int:
        if previous_move is None:
            return self.travel_s[self.loading][self.move_locations(*next_move)[0]]
        _, previous_dropoff = self.move_locations(*previous_move)
        pickup, _ = self.move_locations(*next_move)
        return self.travel_s[previous_dropoff][pickup]

    def delivery_arrival_offset(self, station: int) -> int:
        return self.travel_s[self.warehouse][self.station_loc(station)] + self.amr_handle_s

    def delivery_duration(self, station: int) -> int:
        return 2 * self.travel_s[self.warehouse][self.station_loc(station)] + self.amr_handle_s


@dataclass(frozen=True, slots=True)
class IS3APSolution:
    status: str
    optimal: bool
    makespan_s: int | None
    op_start_s: tuple[tuple[int, ...], ...] = ()
    move_start_s: tuple[tuple[int, ...], ...] = ()
    delivery_start_s: tuple[tuple[int, ...], ...] = ()
    agv_order: tuple[tuple[int, int], ...] = ()
    wall_s: float = 0.0
    bound_scope: str = 'exact_optimum_within_level0_static_domain_not_full_problem_bound'


def _build_model(instance: IS3APInstance, *, supply_enabled: bool):
    jobs, stations = instance.jobs, instance.stations
    max_horizon = (sum(sum(row) for row in instance.processing_s)
                   + sum(instance.move_duration(j, m) for j in range(jobs)
                         for m in range(stations + 1))
                   + sum(instance.delivery_duration(s) for s in range(stations)) * jobs
                   + sum(max(row) for row in instance.travel_s) * (jobs * (stations + 1) + 1)
                   + 100)
    model = cp_model.CpModel()
    horizon = model.NewIntVar(0, max_horizon, 'horizon')

    op_start = [[model.NewIntVar(0, max_horizon, f'op_s_{j}_{s}') for s in range(stations)]
                for j in range(jobs)]
    op_end = [[model.NewIntVar(0, max_horizon, f'op_e_{j}_{s}') for s in range(stations)]
              for j in range(jobs)]
    for j in range(jobs):
        for s in range(stations):
            model.Add(op_end[j][s] == op_start[j][s] + instance.processing_s[j][s])

    move_start = [[model.NewIntVar(0, max_horizon, f'mv_s_{j}_{m}') for m in range(stations + 1)]
                  for j in range(jobs)]
    move_end = [[model.NewIntVar(0, max_horizon, f'mv_e_{j}_{m}') for m in range(stations + 1)]
                for j in range(jobs)]
    for j in range(jobs):
        for m in range(stations + 1):
            model.Add(move_end[j][m] == move_start[j][m] + instance.move_duration(j, m))

    # Precedence and pull/no-buffer constraints.
    for j in range(jobs):
        for s in range(stations):
            model.Add(op_start[j][s] >= move_end[j][s])
            model.Add(move_start[j][s + 1] >= op_end[j][s])
            if j > 0:
                # Downstream station s must be free: previous job has departed it.
                model.Add(move_start[j][s] >= move_start[j - 1][s + 1])

    # AGV single-vehicle route with sequence-dependent empty travel (AddCircuit).
    tasks = [(j, m) for j in range(jobs) for m in range(stations + 1)]
    task_index = {task: index + 1 for index, task in enumerate(tasks)}
    arcs = []
    arc_literals = {}
    empty_literal = model.NewBoolVar('agv_empty_route')
    model.Add(empty_literal == 0)
    arcs.append((0, 0, empty_literal))
    for task in tasks:
        node = task_index[task]
        literal = model.NewBoolVar(f'agv_depot_to_{node}')
        arcs.append((0, node, literal))
        arc_literals[(None, task)] = literal
    for first in tasks:
        first_node = task_index[first]
        for second in tasks:
            if first == second:
                continue
            second_node = task_index[second]
            literal = model.NewBoolVar(f'agv_arc_{first_node}_{second_node}')
            arcs.append((first_node, second_node, literal))
            arc_literals[(first, second)] = literal
        literal = model.NewBoolVar(f'agv_to_depot_{first_node}')
        arcs.append((first_node, 0, literal))
    model.AddCircuit(arcs)
    for (previous, task), literal in arc_literals.items():
        if previous is None:
            model.Add(move_start[task[0]][task[1]] >= instance.deadhead(None, task)).OnlyEnforceIf(literal)
        else:
            gap = instance.deadhead(previous, task)
            model.Add(move_start[task[0]][task[1]]
                      >= move_end[previous[0]][previous[1]] + gap).OnlyEnforceIf(literal)

    # AMR continuous replenishment: one delivery per operation, single AMR.
    delivery_start: list[list[cp_model.IntVar]] = []
    if supply_enabled:
        amr_intervals = []
        for j in range(jobs):
            row = []
            for s in range(stations):
                start = model.NewIntVar(0, max_horizon, f'del_s_{j}_{s}')
                row.append(start)
                duration = instance.delivery_duration(s)
                interval = model.NewIntervalVar(start, duration, model.NewIntVar(
                    0, max_horizon, f'del_e_{j}_{s}'), f'del_{j}_{s}')
                amr_intervals.append(interval)
                model.Add(start + instance.delivery_arrival_offset(s) <= op_start[j][s])
            delivery_start.append(row)
        model.AddNoOverlap(amr_intervals)

    final_moves = [move_end[j][stations] for j in range(jobs)]
    model.AddMaxEquality(horizon, final_moves)
    model.Minimize(horizon)
    return model, horizon, op_start, move_start, delivery_start, arc_literals, tasks, max_horizon


def solve_is3ap_common(instance: IS3APInstance, *, time_limit_s: float = 10.0,
                       supply_enabled: bool = True) -> IS3APSolution:
    """Solve the static common subproblem exactly (or return FEASIBLE/NOT_SOLVED)."""
    if not isfinite(float(time_limit_s)) or time_limit_s <= 0:
        raise ValueError('time_limit_s must be positive and finite')
    started = perf_counter()
    (model, horizon, op_start, move_start, delivery_start,
     arc_literals, tasks, _) = _build_model(instance, supply_enabled=supply_enabled)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit_s)
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    status = solver.Solve(model)
    wall_s = perf_counter() - started
    status_name = solver.StatusName(status)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return IS3APSolution(status=status_name, optimal=False, makespan_s=None, wall_s=wall_s)
    op_values = tuple(tuple(int(solver.Value(op_start[j][s])) for s in range(instance.stations))
                      for j in range(instance.jobs))
    move_values = tuple(tuple(int(solver.Value(move_start[j][m])) for m in range(instance.stations + 1))
                        for j in range(instance.jobs))
    if supply_enabled:
        delivery_values = tuple(
            tuple(int(solver.Value(delivery_start[j][s])) for s in range(instance.stations))
            for j in range(instance.jobs)
        )
    else:
        delivery_values = ()
    order_pairs = []
    for (previous, task), literal in arc_literals.items():
        if previous is not None and solver.Value(literal):
            order_pairs.append((previous, task))
    by_previous = {previous: task for previous, task in order_pairs}
    first_task = next(task for (previous, task), literal in arc_literals.items()
                      if previous is None and solver.Value(literal))
    route = [first_task]
    while route[-1] in by_previous:
        route.append(by_previous[route[-1]])
    if len(route) != len(tasks):
        raise RuntimeError('CP-SAT route reconstruction failed')
    return IS3APSolution(
        status=status_name, optimal=status == cp_model.OPTIMAL,
        makespan_s=int(solver.Value(horizon)),
        op_start_s=op_values, move_start_s=move_values,
        delivery_start_s=delivery_values, agv_order=tuple(route),
        wall_s=wall_s,
    )


def replay_is3ap_solution(instance: IS3APInstance, solution: IS3APSolution, *,
                          supply_enabled: bool = True) -> dict:
    """Independently verify a solution using only raw timing/route records."""
    errors: list[str] = []
    jobs, stations = instance.jobs, instance.stations
    if solution.makespan_s is None:
        return {'ok': False, 'errors': ['no solution'], 'replayed_makespan_s': None}
    if len(solution.op_start_s) != jobs or len(solution.move_start_s) != jobs:
        return {'ok': False, 'errors': ['schedule matrix shape mismatch'], 'replayed_makespan_s': None}
    if any(len(row) != stations for row in solution.op_start_s):
        errors.append('operation schedule shape mismatch')
    if any(len(row) != stations + 1 for row in solution.move_start_s):
        errors.append('move schedule shape mismatch')
    if errors:
        return {'ok': False, 'errors': errors, 'replayed_makespan_s': None}
    op_end = [[solution.op_start_s[j][s] + instance.processing_s[j][s] for s in range(stations)]
              for j in range(jobs)]
    move_end = [[solution.move_start_s[j][m] + instance.move_duration(j, m)
                 for m in range(stations + 1)] for j in range(jobs)]
    for j in range(jobs):
        if solution.move_start_s[j][stations] < 0:
            errors.append(f'negative final move time job={j}')
        if supply_enabled and (len(solution.delivery_start_s) > j and any(
                value < 0 for value in solution.delivery_start_s[j])):
            errors.append(f'negative delivery time job={j}')
        for s in range(stations):
            if solution.op_start_s[j][s] < 0 or solution.move_start_s[j][s] < 0:
                errors.append(f'negative time job={j} station={s}')
            if solution.op_start_s[j][s] < move_end[j][s]:
                errors.append(f'operation starts before inbound transport job={j} station={s}')
            if solution.move_start_s[j][s + 1] < op_end[j][s]:
                errors.append(f'outbound transport starts before operation end job={j} station={s}')
            if j > 0 and solution.move_start_s[j][s] < solution.move_start_s[j - 1][s + 1]:
                errors.append(f'pull/no-buffer violated job={j} station={s}')
    # Station non-overlap explicitly re-checked from occupied intervals.
    for s in range(stations):
        occupied = sorted((solution.op_start_s[j][s], solution.move_start_s[j][s + 1], j)
                          for j in range(jobs))
        for (start_a, end_a, job_a), (start_b, end_b, job_b) in zip(occupied, occupied[1:]):
            if start_b < end_a:
                errors.append(f'station overlap station={s} jobs={job_a},{job_b}')

    # AGV route check: permutation of all move tasks and continuous route timing.
    expected_tasks = {(j, m) for j in range(jobs) for m in range(stations + 1)}
    route = solution.agv_order
    if len(route) != len(expected_tasks) or set(route) != expected_tasks:
        errors.append('AGV route is not a permutation of all transportation tasks')
    else:
        previous = None
        previous_end = 0
        for task in route:
            gap = instance.deadhead(previous, task)
            if solution.move_start_s[task[0]][task[1]] < previous_end + gap:
                errors.append(f'AGV route timing infeasible between {previous} and {task}')
            previous = task
            previous_end = move_end[task[0]][task[1]]

    replayed_makespan = max(move_end[j][stations] for j in range(jobs))
    if replayed_makespan != solution.makespan_s:
        errors.append(f'makespan mismatch reported={solution.makespan_s} replayed={replayed_makespan}')

    if supply_enabled:
        if len(solution.delivery_start_s) != jobs or any(
                len(row) != stations for row in solution.delivery_start_s):
            errors.append('delivery schedule shape mismatch')
        else:
            deliveries = []
            for j in range(jobs):
                for s in range(stations):
                    start = solution.delivery_start_s[j][s]
                    end = start + instance.delivery_duration(s)
                    if start + instance.delivery_arrival_offset(s) > solution.op_start_s[j][s]:
                        errors.append(f'material arrives after operation start job={j} station={s}')
                    deliveries.append((start, end, j, s))
            deliveries.sort()
            for left, right in zip(deliveries, deliveries[1:]):
                if right[0] < left[1]:
                    errors.append(f'AMR delivery overlap jobs={left[2]},{right[2]}')
    return {
        'ok': not errors,
        'errors': errors,
        'replayed_makespan_s': replayed_makespan,
        'checked_tasks': len(expected_tasks),
    }


def canonical_is3ap_instances() -> tuple[IS3APInstance, ...]:
    """Small deterministic instances for exact-reference and replay verification."""
    # Locations: [L, S0, S1, W, F] for 2-station instances.
    two_station_travel = (
        (0, 1, 2, 2, 3),
        (1, 0, 1, 3, 2),
        (2, 1, 0, 2, 1),
        (2, 3, 2, 0, 3),
        (3, 2, 1, 3, 0),
    )
    # Three-station instance: [L, S0, S1, S2, W, F].
    three_station_travel = (
        (0, 1, 2, 3, 2, 4),
        (1, 0, 1, 2, 2, 3),
        (2, 1, 0, 1, 1, 2),
        (3, 2, 1, 0, 2, 1),
        (2, 2, 1, 2, 0, 3),
        (4, 3, 2, 1, 3, 0),
    )
    return (
        IS3APInstance('two_job_two_station', ((3, 4), (4, 3)), two_station_travel),
        IS3APInstance('two_job_two_station_supply_tight', ((1, 2), (2, 1)),
                      two_station_travel, amr_handle_s=1),
        IS3APInstance('three_job_two_station', ((3, 2), (2, 4), (4, 3)), two_station_travel),
        IS3APInstance('two_job_three_station', ((2, 3, 2), (3, 2, 3)),
                      three_station_travel),
    )
