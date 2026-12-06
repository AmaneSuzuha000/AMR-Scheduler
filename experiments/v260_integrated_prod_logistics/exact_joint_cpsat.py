"""Small nested M2-Ext job/vehicle shop, in integer minutes (not a road simulator)."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass
from math import ceil
from random import Random

from ortools.sat.python import cp_model

from amr_sched.unified_runtime.integrated_model import (
    PROFILES, IntegratedScheduleConfig, rework, stage_multiplier,
)


@dataclass(frozen=True)
class Task:
    id: str
    wagon: int
    predecessors: tuple[str, ...]
    resource: str  # 'AGV' for transport, otherwise a bay pool
    duration: int = 0
    pickup: str = ''
    dropoff: str = ''
    component: str = ''
    payload: int = 0


@dataclass(frozen=True)
class Vehicle:
    id: str
    home: str
    components: tuple[str, ...]
    capacity: int
    speed: int
    handling: int


@dataclass(frozen=True)
class Wagon:
    release: int
    due: int
    weight: int
    repair_class: str
    completion: str


@dataclass(frozen=True)
class Instance:
    seed: int
    wagons: tuple[Wagon, ...]
    tasks: tuple[Task, ...]
    bays: dict[str, int]
    vehicles: tuple[Vehicle, ...]
    points: dict[str, tuple[int, int]]
    weights: tuple[int, int, int] = (8, 4, 1)


@dataclass(frozen=True)
class Slot:
    start: int
    end: int
    unit: str  # vehicle id, or <bay pool>:<one-based slot>


def suite():
    return [(10051 + i, 3 + i // 5) for i in range(20)]


def make_instance(seed: int, count: int) -> Instance:
    rng = Random(seed)
    mix = IntegratedScheduleConfig(repair_class_mix='balanced')
    tasks, wagons = [], []
    points = {'D': (0, 0), 'A': (3, 1), 'B': (8, 0), 'W': (11, 3), 'C': (3, 6), 'V': (0, 7)}
    bays = {'main_disassembly': 2, 'bogie_open': 2, 'bogie_core': 1 + seed % 2,
            'wheelset_ndt': 1 + (seed // 2) % 2, 'wheelset_finish': 2,
            'bogie_close': 2, 'coupler': 2, 'valve': 1, 'main_assembly': 2}
    vehicles = (
        Vehicle('Frame', 'B', ('bogie',), 10, 3, 2),
        Vehicle('Wheelset', 'W', ('wheelset',), 5, 3, 1),
        Vehicle('Heavy', 'D', ('bogie', 'wheelset'), 10, 2, 2),
        Vehicle('Flex', 'A', ('wheelset', 'coupler'), 5, 4, 1),
        Vehicle('Flat', 'C', ('coupler', 'brake_valve'), 4, 3, 1),
    )
    for i in range(count):
        cls = mix.repair_class(seed, i)
        profile = PROFILES[cls]
        release = i * rng.randint(2, 5) if i < 2 else 4 + i * 2 + rng.randrange(5)

        def op(name, section, nominal, predecessors=(), extra=0):
            key = f'{i}.{name}'
            work = max(1, round((nominal + rng.randint(-2, 2)) * stage_multiplier(cls, section))) + extra
            tasks.append(Task(key, i, tuple(predecessors), name, work))
            return key

        def move(name, component, payload, source, target, predecessor):
            key = f'{i}.{name}'
            tasks.append(Task(key, i, (predecessor,), 'AGV', pickup=source, dropoff=target,
                              component=component, payload=payload))
            return key

        dis = op('main_disassembly', 'disassembly', 12)
        b_out = move('bogie_out', 'bogie', 10, 'D', 'B', dis)
        b_open = op('bogie_open', 'bogie', 7, (b_out,))
        b_core = op('bogie_core', 'bogie', 15, (b_open,), 6 * rework(cls, seed, i, 'bogie'))
        w_out = move('wheelset_out', 'wheelset', 5, 'B', 'W', b_open)
        w_ndt = op('wheelset_ndt', 'wheelset', 11, (w_out,), 8 * rework(cls, seed, i, 'wheelset'))
        w_finish = op('wheelset_finish', 'wheelset', 11, (w_ndt,))
        w_back = move('wheelset_return', 'wheelset', 5, 'W', 'B', w_finish)
        b_close = op('bogie_close', 'bogie', 9, (b_core, w_back))
        b_back = move('bogie_return', 'bogie', 10, 'B', 'A', b_close)
        c_out = move('coupler_out', 'coupler', 4, 'D', 'C', dis)
        c_work = op('coupler', 'coupler', 15, (c_out,))
        c_back = move('coupler_return', 'coupler', 4, 'C', 'A', c_work)
        v_out = move('valve_out', 'brake_valve', 1, 'D', 'V', dis)
        v_work = op('valve', 'brake_valve', 12, (v_out,))
        v_back = move('valve_return', 'brake_valve', 1, 'V', 'A', v_work)
        end = op('main_assembly', 'assembly', 13, (b_back, c_back, v_back))
        wagons.append(Wagon(release, release + profile.due_window_s // 60 + rng.randint(-8, 6),
                            profile.tardiness_weight, cls.value, end))
    return Instance(seed, tuple(wagons), tuple(tasks), bays, vehicles, points)


def compatible(task, vehicle):
    return task.component in vehicle.components and task.payload <= vehicle.capacity


def empty_time(instance, vehicle, source, target):
    a, b = instance.points[source], instance.points[target]
    return ceil((abs(a[0] - b[0]) + abs(a[1] - b[1])) / vehicle.speed)


def loaded_time(instance, vehicle, task):
    return empty_time(instance, vehicle, task.pickup, task.dropoff) + 2 * vehicle.handling


def verify_joint_schedule(instance: Instance, schedule: dict[str, Slot]):
    """Independent physical audit. Does not inspect any CP variables or heuristic data."""
    tasks = {t.id: t for t in instance.tasks}
    agvs = {v.id: v for v in instance.vehicles}
    bays = {f'{pool}:{i}': pool for pool, n in instance.bays.items() for i in range(1, n + 1)}
    errors = [f'Missing task: {key}' for key in sorted(tasks.keys() - schedule.keys())]
    errors += [f'Unknown task: {key}' for key in sorted(schedule.keys() - tasks.keys())]
    units = defaultdict(list)
    for key, task in tasks.items():
        slot = schedule.get(key)
        if key not in schedule:
            continue
        if (not isinstance(slot, Slot) or type(slot.start) is not int or type(slot.end) is not int
                or not isinstance(slot.unit, str)):
            errors.append(f'{key}: malformed interval')
            continue
        if slot.start < instance.wagons[task.wagon].release or slot.end <= slot.start:
            errors.append(f'{key}: release/interval violation')
        for pred in task.predecessors:
            prev = schedule.get(pred)
            if isinstance(prev, Slot) and type(prev.end) is int and prev.end > slot.start:
                errors.append(f'{pred} -> {key}: precedence violation')
        if task.resource == 'AGV':
            vehicle = agvs.get(slot.unit)
            if vehicle is None:
                errors.append(f'{key}: unknown AGV {slot.unit}')
                continue
            if task.component not in vehicle.components or task.payload > vehicle.capacity:
                errors.append(f'{key}: AGV incompatibility or payload violation')
            x, y = instance.points[task.pickup], instance.points[task.dropoff]
            distance = sum(abs(p - q) for p, q in zip(x, y))
            expected = (distance + vehicle.speed - 1) // vehicle.speed + 2 * vehicle.handling
        else:
            if bays.get(slot.unit) != task.resource:
                errors.append(f'{key}: wrong bay {slot.unit} for {task.resource}')
                continue
            expected = task.duration
        if slot.end - slot.start != expected:
            errors.append(f'{key}: duration {slot.end - slot.start} != {expected}')
        units[slot.unit].append((slot.start, slot.end, key))
    deadhead = 0
    for unit, intervals in sorted(units.items()):
        vehicle = agvs.get(unit)
        prev_end, prev_key = 0, '<home>'
        source = vehicle.home if vehicle else None
        for start, end, key in sorted(intervals):
            travel = 0
            if vehicle:
                x, y = instance.points[source], instance.points[tasks[key].pickup]
                distance = sum(abs(p - q) for p, q in zip(x, y))
                travel = (distance + vehicle.speed - 1) // vehicle.speed
                deadhead += travel
                source = tasks[key].dropoff
            if start < prev_end + travel:
                errors.append(f'{unit} {prev_key} -> {key}: overlap/deadhead violation')
            prev_end, prev_key = end, key
    result = {'valid': not errors, 'errors': errors, 'objective': None}
    if not errors:
        ends = [schedule[w.completion].end for w in instance.wagons]
        a, b, c = instance.weights
        makespan = max(ends)
        tardiness = sum(w.weight * max(0, end - w.due) for w, end in zip(instance.wagons, ends))
        result.update(objective=a * makespan + b * tardiness + c * deadhead,
                      makespan=makespan, weighted_tardiness=tardiness, deadhead=deadhead)
    return result


def _color_bays(instance, starts, ends):
    slots = {}
    for pool, cap in instance.bays.items():
        free = [(0, i) for i in range(1, cap + 1)]
        ops = sorted((t for t in instance.tasks if t.resource == pool), key=lambda t: (starts[t.id], t.id))
        for t in ops:
            at, bay = min(free)
            assert at <= starts[t.id], (pool, t.id)
            free.remove((at, bay))
            free.append((ends[t.id], bay))
            slots[t.id] = Slot(starts[t.id], ends[t.id], f'{pool}:{bay}')
    return slots


def solve_exact(instance: Instance, *, time_limit=60, workers=1, hint=None):
    model = cp_model.CpModel()
    jobs = instance.tasks
    transports = [t for t in jobs if t.resource == 'AGV']
    if hint is not None:
        audit = verify_joint_schedule(instance, hint)
        if not audit['valid']:
            raise ValueError(audit['errors'])
    horizon = max(w.release for w in instance.wagons) + sum(
        t.duration if t.resource != 'AGV' else max(loaded_time(instance, v, t) + max(
            empty_time(instance, v, p, t.pickup) for p in instance.points)
            for v in instance.vehicles if compatible(t, v)) for t in jobs)
    start = {t.id: model.NewIntVar(instance.wagons[t.wagon].release, horizon, f's:{t.id}') for t in jobs}
    end = {t.id: model.NewIntVar(0, horizon, f'e:{t.id}') for t in jobs}
    for t in jobs:
        for p in t.predecessors:
            model.Add(start[t.id] >= end[p])
        if hint is not None:
            model.AddHint(start[t.id], hint[t.id].start)
            model.AddHint(end[t.id], hint[t.id].end)
    for pool, cap in instance.bays.items():
        intervals = [model.NewIntervalVar(start[t.id], t.duration, end[t.id], t.id)
                     for t in jobs if t.resource == pool]
        model.AddCumulative(intervals, [1] * len(intervals), cap)
    chosen, deadhead = defaultdict(list), []
    for v in instance.vehicles:
        moves = [t for t in transports if compatible(t, v)]
        order = [] if hint is None else sorted((t.id for t in moves if hint[t.id].unit == v.id),
                                               key=lambda key: hint[key].start)
        active_arcs = set(zip([None, *order], [*order, None]))
        unused = model.NewBoolVar(f'unused:{v.id}')
        arcs = [(0, 0, unused)]
        if hint is not None:
            model.AddHint(unused, not order)
        intervals = []
        for j, t in enumerate(moves, 1):
            use = model.NewBoolVar(f'{v.id}:{t.id}')
            chosen[t.id].append((v.id, use))
            intervals.append(model.NewOptionalIntervalVar(start[t.id], loaded_time(instance, v, t), end[t.id],
                                                          use, f'loaded:{v.id}:{t.id}'))
            arcs.append((j, j, use.Not()))
            if hint is not None:
                model.AddHint(use, t.id in order)
            model.AddImplication(use, unused.Not())
        # The terminal edge has no cost or travel: vehicles are not required to return home.
        for i, source in enumerate([None, *moves]):
            for j, target in enumerate([None, *moves]):
                if i == j:
                    continue
                literal = model.NewBoolVar(f'arc:{v.id}:{i}:{j}')
                arcs.append((i, j, literal))
                if hint is not None:
                    model.AddHint(literal, (source.id if source else None, target.id if target else None) in active_arcs)
                if target:
                    cost = empty_time(instance, v, source.dropoff if source else v.home, target.pickup)
                    model.Add(start[target.id] >= (end[source.id] if source else 0) + cost).OnlyEnforceIf(literal)
                    if cost:
                        deadhead.append(cost * literal)
        model.AddCircuit(arcs)
        model.AddNoOverlap(intervals)
    for t in transports:
        model.AddExactlyOne(use for _, use in chosen[t.id])
    makespan = model.NewIntVar(0, horizon, 'makespan')
    model.AddMaxEquality(makespan, [end[w.completion] for w in instance.wagons])
    tard = []
    for w in instance.wagons:
        late = model.NewIntVar(0, horizon, f'tardiness:{w.completion}')
        model.AddMaxEquality(late, [end[w.completion] - w.due, 0])
        tard.append(w.weight * late)
        if hint is not None:
            model.AddHint(late, max(0, hint[w.completion].end - w.due))
    a, b, c = instance.weights
    objective = a * makespan + b * sum(tard) + c * sum(deadhead)
    if hint is not None:
        model.AddHint(makespan, audit['makespan'])
        model.Add(objective <= audit['objective'])
    model.Minimize(objective)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_search_workers = workers
    solver.parameters.random_seed = instance.seed
    status = solver.Solve(model)
    result = dict(status=solver.StatusName(status), best_bound=solver.BestObjectiveBound(),
                  solve_time_s=solver.WallTime(), time_limit_s=time_limit, search_workers=workers)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError(f'CP-SAT has no incumbent for seed {instance.seed}: {result}')
    starts = {k: solver.Value(var) for k, var in start.items()}
    ends = {k: solver.Value(var) for k, var in end.items()}
    schedule = _color_bays(instance, starts, ends)
    for t in transports:
        vehicle, = [v for v, literal in chosen[t.id] if solver.Value(literal)]
        schedule[t.id] = Slot(starts[t.id], ends[t.id], vehicle)
    verification = verify_joint_schedule(instance, schedule)
    if not verification['valid'] or verification['objective'] != solver.ObjectiveValue():
        raise AssertionError((instance.seed, verification, solver.ObjectiveValue()))
    obj = verification['objective']
    return dict(**result, objective=obj, gap_percent=100 * (obj - result['best_bound']) / max(1, obj),
                verification=verification, schedule={k: asdict(slot) for k, slot in sorted(schedule.items())})
