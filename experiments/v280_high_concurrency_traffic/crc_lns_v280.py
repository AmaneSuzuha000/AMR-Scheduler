"""Single-thread matched-budget CRC-LNS and independently verified congestion timing."""
from collections import defaultdict
from dataclasses import asdict
from math import ceil
from random import Random
from statistics import mean
from time import perf_counter
from types import SimpleNamespace

from ortools.sat.python import cp_model as cp

from amr_sched.unified_runtime.meso_traffic_bridge import MesoTrafficBridge
from experiments.v260_integrated_prod_logistics.exact_joint_cpsat import Slot, _color_bays, loaded_time, make_instance, verify_joint_schedule
from experiments.v270_commitment_dynamic_opt.crc_lns_solver import (
    Shop, SequenceInsertion as FullReplay, cone, local_freeze, percentile99, sequences,
)

WIDTHS = (3, 4, 5, 6, 8, 10, 12)
CASES = [(10051 + i * 5 + j, width) for i, width in enumerate(WIDTHS) for j in range(5)]
FULL, REPLAY, MESO = 'CRC_LNS_v280_Full', 'CRC_LNS_v280_FullReplay', 'CRC_LNS_MesoCongestion'
ARMS = (FULL, REPLAY, MESO)


class SequenceInsertion:
    """Flat integer indices, static precedence, and recomputation of the dirty dependency suffix."""
    def __init__(self, shop, congestion=None):
        self.keys = list(shop.jobs)
        self.index = {key: i for i, key in enumerate(self.keys)}
        self.units = sorted({u for options in (*shop.eligible.values(), *shop.units.values()) for u in options})
        self.unit_index = {unit: i for i, unit in enumerate(self.units)}
        self.locations = {point: i for i, point in enumerate(shop.instance.points)}
        self.homes = {v.id: self.locations[v.home] for v in shop.instance.vehicles}
        self.tasks = [shop.jobs[key] for key in self.keys]
        self.dropoff = [self.locations.get(t.dropoff, 0) for t in self.tasks]
        self.release = [shop.instance.wagons[t.wagon].release for t in self.tasks]
        self.parents = [tuple(self.index[key] for key in t.predecessors) for t in self.tasks]
        self.children = [tuple(self.index[key] for key in shop.children[t.id]) for t in self.tasks]
        self.count = len(self.keys)
        n_units = len(self.units)
        n_locations = len(self.locations)
        self.duration = [0] * (self.count * n_units)
        self.travel = [0] * (self.count * n_units * n_locations)
        for i, task in enumerate(self.tasks):
            for unit in shop.eligible.get(task.id, shop.units.get(task.id, ())):
                off = i * n_units + self.unit_index[unit]
                self.duration[off] = shop.loaded.get((task.id, unit), task.duration)
                if unit in self.homes:
                    for loc, k in self.locations.items():
                        self.travel[off * n_locations + k] = shop.empty[task.id, unit, loc]
        self.congestion = congestion
        self.cached_fields = None
        self.cached_slots = None
        self.calls = self.hits = self.reused = self.fallbacks = 0
        self.latencies = []

    def evaluate(self, order, fixed, incremental=True):
        start = perf_counter()
        self.calls += 1
        try:
            return self._evaluate(order, fixed, incremental)
        finally:
            self.latencies.append((perf_counter() - start) * 1000)

    def _evaluate(self, order, fixed, incremental):
        count = self.count
        unit_of = [-1] * count
        previous = [-1] * count
        successor = [-1] * count
        ingress = [0] * count
        locks = [-1] * count
        unmet = [len(parents) for parents in self.parents]
        n_units, n_locations = len(self.units), len(self.locations)
        for unit, keys in order.items():
            u = self.unit_index[unit]
            location = self.homes.get(unit, 0)
            prev = -1
            for key in keys:
                i = self.index[key]
                unit_of[i], previous[i] = u, prev
                ingress[i] = self.travel[(i * n_units + u) * n_locations + location]
                if prev >= 0 and prev not in self.parents[i]:
                    successor[prev] = i
                    unmet[i] += 1
                prev, location = i, self.dropoff[i]
        for key, slot in fixed.items():
            i = self.index[key]
            if self.unit_index[slot.unit] != unit_of[i]:
                return None
            locks[i] = slot.start
        ready = [i for i in range(count) if unmet[i] == 0]
        dirty = bytearray([1]) * count
        if incremental and self.cached_fields is not None:
            old_unit, old_prev, old_locks = self.cached_fields
            dirty = bytearray(count)
            work = [i for i in range(count) if unit_of[i] != old_unit[i] or previous[i] != old_prev[i]
                    or locks[i] != old_locks[i]]
            for i in work:
                dirty[i] = 1
            for i in work:
                for child in self.children[i]:
                    if not dirty[child]:
                        dirty[child] = 1
                        work.append(child)
                child = successor[i]
                if child >= 0 and not dirty[child]:
                    dirty[child] = 1
                    work.append(child)
            self.hits += len(work) < count
            self.reused += count - len(work)
            self.fallbacks += len(work) == count
        elif incremental:
            self.fallbacks += 1
        slots = [None] * count
        for i in ready:
            if not dirty[i]:
                slots[i] = self.cached_slots[i]
            else:
                prev = previous[i]
                at = max(self.release[i], (slots[prev].end if prev >= 0 else 0) + ingress[i])
                for parent in self.parents[i]:
                    at = max(at, slots[parent].end)
                if locks[i] >= 0:
                    if at > locks[i]:
                        return None
                    at = locks[i]
                unit = unit_of[i]
                duration = self.duration[i * n_units + unit]
                if self.congestion is not None and self.tasks[i].resource == 'AGV':
                    duration += self.congestion.delay(self.tasks[i], at)
                slots[i] = Slot(at, at + duration, self.units[unit])
            for child in self.children[i]:
                unmet[child] -= 1
                if unmet[child] == 0:
                    ready.append(child)
            child = successor[i]
            if child >= 0:
                unmet[child] -= 1
                if unmet[child] == 0:
                    ready.append(child)
        if len(ready) != count:
            return None
        if incremental:
            self.cached_fields, self.cached_slots = (unit_of, previous, locks), slots
        return dict(zip(self.keys, slots))


class CongestionForecast:
    """Meso shadow prices of a known opposing-service timetable in shop minutes."""
    def __init__(self, shop):
        rng = Random(f'v280/meso-shop/{shop.instance.seed}')
        corridors = sorted({self.resource(t) for t in shop.instance.tasks if t.resource == 'AGV'})
        periods = {}
        for i, resource in enumerate(corridors):
            phase = 12 + rng.randrange(12) + i
            periods[resource] = [(60 * start, 60 * (start + 8), 'registered_external_service')
                                 for start in range(phase, 240, 24)]
        self.periods = periods
        bridge = MesoTrafficBridge()
        calendar = SimpleNamespace(bookings=periods, follow_bookings={}, epoch=0)
        # The timetable is fixed and published at time zero. Forecast updates use
        # only the committed external reservations that intersect the rolling window.
        tables = defaultdict(list)
        for minute in range(241):
            bridge.update(calendar, 60 * minute)
            bucket = 60 * minute // bridge.parameters.bucket_width
            for resource in corridors:
                raw = ceil(bridge.prices.get((resource, bucket), 0.))
                old = tables[resource][-1] if tables[resource] else 0
                tables[resource].append(max(raw, old - 1))  # FIFO travel-time profile.
        self.tables = dict(tables)

    @staticmethod
    def resource(task):
        return 'corridor:' + '-'.join(sorted((task.pickup, task.dropoff)))

    def delay(self, task, start):
        data = self.tables[self.resource(task)]
        return data[start] if start < len(data) else max(0, data[-1] - start + len(data) - 1)


def bounds(shop):
    """Precedence, energetic workload and unary disjunction cuts in the relaxed shop."""
    instance, earliest = shop.instance, {}
    groups = defaultdict(list)
    for task in instance.tasks:
        key = task.id
        earliest[key] = max(instance.wagons[task.wagon].release,
                            max((earliest[p] + shop.duration[p] for p in task.predecessors), default=0))
        groups[task.resource if task.resource != 'AGV' else 'AGV'].append(key)
    completion = [earliest[w.completion] + shop.duration[w.completion] for w in instance.wagons]
    a, b, _ = instance.weights
    late = b * sum(w.weight * max(0, end - w.due) for w, end in zip(instance.wagons, completion))
    chain = a * max(completion) + late
    tails = {key: shop.path[key] - shop.duration[key] for key in shop.jobs}
    workload = disjunction = max(completion)
    pools = [(keys, instance.bays.get(pool, len(instance.vehicles))) for pool, keys in groups.items()]
    for option in sorted(set(shop.eligible.values())):
        keys = [key for key, allowed in shop.eligible.items() if set(allowed) <= set(option)]
        pools.append((keys, len(option)))
    for keys, capacity in pools:
        for release in sorted({earliest[key] for key in keys}):
            eligible = [key for key in keys if earliest[key] >= release]
            for tail in sorted({tails[key] for key in eligible}):
                work = sum(shop.duration[key] for key in eligible if tails[key] >= tail)
                workload = max(workload, release + ceil(work / capacity) + tail)
        if capacity != 1:
            continue
        for i, left in enumerate(keys):
            for right in keys[i+1:]:
                def ordered(first, second):
                    end = earliest[first] + shop.duration[first]
                    after = max(end, earliest[second]) + shop.duration[second]
                    return max(end + tails[first], after + tails[second])
                disjunction = max(disjunction, min(ordered(left, right), ordered(right, left)))
    return dict(critical_chain=chain, cumulative_workload=a * workload + late,
                unary_disjunctive=a * disjunction + late, tight=a * max(workload, disjunction) + late)


def verify(shop, schedule, forecast=None):
    base = schedule
    if forecast is not None:
        vehicles = {v.id: v for v in shop.instance.vehicles}
        base = dict(schedule)
        for task in shop.instance.tasks:
            if task.resource != 'AGV':
                continue
            slot = schedule[task.id]
            base_end = slot.start + loaded_time(shop.instance, vehicles[slot.unit], task)
            if slot.end != base_end + forecast.delay(task, slot.start):
                raise AssertionError('Congestion-adjusted travel duration mismatch')
            base[task.id] = Slot(slot.start, base_end, slot.unit)
        for task in shop.instance.tasks:
            if any(schedule[p].end > schedule[task.id].start for p in task.predecessors):
                raise AssertionError('Congestion-adjusted precedence violation')
        schedules = defaultdict(list)
        for key, slot in schedule.items():
            schedules[slot.unit].append((slot.start, key))
        for unit, orders in schedules.items():
            if unit not in vehicles:
                continue
            prev, source = 0, vehicles[unit].home
            for start, key in sorted(orders):
                if prev + shop.empty[key, unit, source] > start:
                    raise AssertionError('Congestion-adjusted vehicle overlap')
                prev, source = schedule[key].end, shop.jobs[key].dropoff
    audit = verify_joint_schedule(shop.instance, base)
    if not audit['valid']:
        raise AssertionError(audit['errors'])
    return dict(**audit, schedule={key: asdict(slot) for key, slot in schedule.items()},
                congestion_travel_minutes=sum(schedule[k].end - base[k].end for k in schedule))


def objective(shop, schedule):
    a, b, c = shop.instance.weights
    wagons = shop.instance.wagons
    ends = [schedule[w.completion].end for w in wagons]
    orders = defaultdict(list)
    for key in shop.eligible:
        slot = schedule[key]
        orders[slot.unit].append((slot.start, key))
    dead = 0
    for vehicle in shop.instance.vehicles:
        source = vehicle.home
        for _, key in sorted(orders[vehicle.id]):
            dead += shop.empty[key, vehicle.id, source]
            source = shop.jobs[key].dropoff
    return a * max(ends) + b * sum(w.weight * max(0, end - w.due) for w, end in zip(wagons, ends)) + c * dead


def cpsat(shop, incumbent, fixed, deadline, *, strict=False):
    """Bounded v2.7.0 cone formulation with integral objective decoding.

    Recompute the objective from the returned integer expression. In a bounded
    repair, response metadata can differ from its decoded expression.
    """
    inst = shop.instance
    best = shop.objective(incumbent)
    model = cp.CpModel()
    # Positive makespan weight and nonnegative other terms yield this exact upper domain.
    span = best // inst.weights[0]
    start, end = {}, {}
    for key, t in shop.jobs.items():
        s = fixed.get(key)
        start[key] = model.new_int_var(s.start if s else inst.wagons[t.wagon].release, s.start if s else span, f's:{key}')
        end[key] = model.new_int_var(s.end if s else 0, s.end if s else span, f'e:{key}')
        if not s:
            model.add_hint(start[key], incumbent[key].start)
            model.add_hint(end[key], incumbent[key].end)
    machine, bay_choice = defaultdict(list), defaultdict(list)
    for key, t in shop.jobs.items():
        for p in t.predecessors:
            model.add(start[key] >= end[p])
        if t.resource != 'AGV':
            iv = model.new_interval_var(start[key], t.duration, end[key], key)
            # Explicit bay units are needed when an exterior bay is committed.
            if fixed:
                choices = []
                for unit in shop.units[key]:
                    if key in fixed:
                        if unit == fixed[key].unit:
                            machine[unit].append(iv)
                        continue
                    lit = model.new_bool_var(f'{key}:{unit}')
                    model.add_hint(lit, incumbent[key].unit == unit)
                    choices.append(lit)
                    bay_choice[key].append((unit, lit))
                    machine[unit].append(model.new_optional_interval_var(start[key], t.duration, end[key], lit, unit))
                if choices:
                    model.add_exactly_one(choices)
            else:
                machine[t.resource].append(iv)
    for unit, intervals in machine.items():
        model.add_cumulative(intervals, [1] * len(intervals), 1 if fixed else inst.bays[unit])
    choice, charges = defaultdict(list), []
    prior = sequences(incumbent)
    transport_fixed = {k for k in fixed if k in shop.eligible}
    for vehicle in inst.vehicles:
        vid = vehicle.id
        items = [k for k, opts in shop.eligible.items() if vid in opts and (k not in fixed or fixed[k].unit == vid)]
        if not items:
            continue
        order = prior.get(vid, [])
        hint = set(zip([None, *order], [*order, None]))
        occupied = [k for k in order if k in transport_fixed]
        next_frozen = dict(zip([None, *occupied], [*occupied, None]))
        unused = model.new_bool_var(f'unused:{vid}')
        model.add_hint(unused, not order)
        arcs = [(0, 0, unused)]
        for i, k in enumerate(items, 1):
            use = model.new_bool_var(f'{vid}:{k}')
            model.add_hint(use, incumbent[k].unit == vid)
            choice[k].append((vid, use))
            model.add(end[k] == start[k] + shop.loaded[k, vid]).only_enforce_if(use)
            model.add_implication(use, unused.Not())
            arcs.append((i, i, use.Not()))
        for i, src in enumerate([None, *items]):
            for j, dst in enumerate([None, *items]):
                if i == j:
                    continue
                if src in next_frozen and (dst is None or dst in transport_fixed) and next_frozen[src] != dst:
                    continue
                lit = model.new_bool_var(f'arc:{vid}:{i}:{j}')
                arcs.append((i, j, lit))
                model.add_hint(lit, (src, dst) in hint)
                if dst is not None:
                    travel = shop.empty[dst, vid, shop.jobs[src].dropoff if src else vehicle.home]
                    model.add(start[dst] >= (end[src] if src else 0) + travel).only_enforce_if(lit)
                    charges.append(travel * lit)
        model.add_circuit(arcs)
    for options in choice.values():
        model.add_exactly_one(use for _, use in options)
    makespan = model.new_int_var(0, span, 'span')
    model.add_max_equality(makespan, [end[w.completion] for w in inst.wagons])
    model.add_hint(makespan, max(incumbent[w.completion].end for w in inst.wagons))
    tardy = []
    for w in inst.wagons:
        late = model.new_int_var(0, span, f'late:{w.completion}')
        model.add_max_equality(late, [0, end[w.completion] - w.due])
        model.add_hint(late, max(0, incumbent[w.completion].end - w.due))
        tardy.append(w.weight * late)
    a, b, c = inst.weights
    objective = a * makespan + b * sum(tardy) + c * sum(charges)
    model.add(objective <= best - int(strict))
    model.minimize(objective)
    remaining = deadline - perf_counter()
    if remaining <= 0:
        return incumbent, 0, 'BUILD_TIMEOUT'
    solver = cp.CpSolver()
    solver.parameters.max_time_in_seconds = remaining
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = inst.seed
    status = solver.solve(model)
    bound = solver.best_objective_bound if status in (cp.OPTIMAL, cp.FEASIBLE, cp.UNKNOWN) else 0
    if status not in (cp.OPTIMAL, cp.FEASIBLE):
        return incumbent, bound, solver.status_name(status)
    starts = {k: solver.value(v) for k, v in start.items()}
    ends = {k: solver.value(v) for k, v in end.items()}
    schedule = _color_bays(inst, starts, ends)
    if fixed:
        # Recover named bays without recoloring fixed commitments.
        for key, task in shop.jobs.items():
            if task.resource == 'AGV':
                continue
            if key in fixed:
                schedule[key] = fixed[key]
            else:
                unit, = [u for u, lit in bay_choice[key] if solver.boolean_value(lit)]
                schedule[key] = Slot(starts[key], ends[key], unit)
    for key, options in choice.items():
        vehicle, = [v for v, lit in options if solver.boolean_value(lit)]
        schedule[key] = Slot(starts[key], ends[key], vehicle)
    score = shop.objective(schedule)
    expression_value = solver.value(objective)
    if score != expression_value:
        raise ValueError(f'CP-SAT expression mismatch for {inst.seed}: {score} vs {expression_value}')
    return schedule, bound, solver.status_name(status)


def search(shop, arm, deadline):
    rng = Random(f'v280/crc/{shop.instance.seed}')
    forecast = CongestionForecast(shop) if arm == MESO else None
    evaluator = FullReplay(shop) if arm == REPLAY else SequenceInsertion(shop, forecast)
    seed = shop.build('coupled')
    incumbent = evaluator.evaluate(sequences(seed), {}, arm != REPLAY)
    value = objective(shop, incumbent)
    steps = repairs = improved_total = radius = 0
    while perf_counter() < deadline:
        interior = cone(shop, incumbent, radius, steps)
        fixed = local_freeze(shop, incumbent, interior)
        order = sequences(incumbent)
        evaluator.evaluate(order, fixed, arm != REPLAY)
        improved = False
        moves = sorted((interior - fixed.keys()) & shop.eligible.keys())
        for _ in range(36):
            if not moves or perf_counter() >= deadline:
                break
            key = rng.choice(moves)
            old, unit = incumbent[key].unit, rng.choice(shop.eligible[key])
            trial = order.copy()
            trial[old] = [k for k in order[old] if k != key]
            target = trial.get(unit, []).copy()
            at = min(range(len(target) + 1), key=lambda i: abs(incumbent[target[i]].start - incumbent[key].start)
                     if i < len(target) else 20)
            target.insert(max(0, min(len(target), at + rng.choice((-2, -1, 0, 1)))), key)
            trial[unit] = target
            candidate = evaluator.evaluate(trial, fixed, arm != REPLAY)
            if candidate is not None and (score := objective(shop, candidate)) < value:
                incumbent, value, improved = candidate, score, True
                order = sequences(incumbent)
                improved_total += 1
        if forecast is None and deadline - perf_counter() > .02:
            candidate, _, _ = cpsat(shop, incumbent, fixed, min(deadline, perf_counter() + .65), strict=True)
            repairs += 1
            if (score := objective(shop, candidate)) < value:
                incumbent, value, improved = candidate, score, True
                improved_total += 1
        steps += 1
        radius = 0 if improved else min(4, radius + 1)
    return incumbent, forecast, dict(steps=steps, cp_repairs=repairs, improvements=improved_total,
            eval_total_ms=sum(evaluator.latencies), eval_latency_ms_p99=percentile99(evaluator.latencies),
            eval_latency_ms_mean=mean(evaluator.latencies), seq_diff_calls=evaluator.calls,
            seq_diff_cache_hits=evaluator.hits, seq_diff_fallbacks=evaluator.fallbacks, dependency_slots_reused=evaluator.reused)


def benchmark_matched_trace(shop, seed, *, n_moves=240):
    """Replay an identical move trace through FullReplay and incremental SequenceInsertion.

    Asserts bit-exact schedule and integer objective equality on every move, and reports
    like-for-like per-move and setup-inclusive timing.
    """
    rng = Random(f'v280/crc-matched-trace/{seed}')
    base_eval = SequenceInsertion(shop)
    incumbent = base_eval.evaluate(sequences(shop.build('coupled')), {}, True)
    val = objective(shop, incumbent)
    trace = []
    radius = 0
    step = 0
    while len(trace) < n_moves:
        interior = cone(shop, incumbent, radius, step)
        fixed = local_freeze(shop, incumbent, interior)
        order = sequences(incumbent)
        trace.append((order, fixed))
        moves = sorted((interior - fixed.keys()) & shop.eligible.keys())
        improved = False
        for _ in range(min(36, max(1, n_moves - len(trace)))):
            if not moves or len(trace) >= n_moves:
                break
            key = rng.choice(moves)
            old, unit = incumbent[key].unit, rng.choice(shop.eligible[key])
            trial = {u: list(seq) for u, seq in order.items()}
            trial[old] = [k for k in order[old] if k != key]
            target = trial.get(unit, []).copy()
            at = min(range(len(target) + 1), key=lambda i: abs(incumbent[target[i]].start - incumbent[key].start)
                     if i < len(target) else 20)
            target.insert(max(0, min(len(target), at + rng.choice((-2, -1, 0, 1)))), key)
            trial[unit] = target
            trace.append((trial, fixed))
            cand = base_eval.evaluate(trial, fixed, True)
            if cand is not None and (sc := objective(shop, cand)) < val:
                incumbent, val, improved = cand, sc, True
                order = sequences(incumbent)
        step += 1
        radius = 0 if improved else min(4, radius + 1)

    t0 = perf_counter()
    replay_eval = FullReplay(shop)
    replay_setup_ms = (perf_counter() - t0) * 1000.0
    t1 = perf_counter()
    inc_eval = SequenceInsertion(shop)
    inc_setup_ms = (perf_counter() - t1) * 1000.0

    feasible = infeasible = 0
    for trial, fixed in trace:
        r_out = replay_eval.evaluate(trial, fixed, False)
        i_out = inc_eval.evaluate(trial, fixed, True)
        if (r_out is None) != (i_out is None):
            raise AssertionError(f'Matched-trace feasibility mismatch on seed {seed}')
        if r_out is None:
            infeasible += 1
        else:
            feasible += 1
            if r_out != i_out or objective(shop, r_out) != objective(shop, i_out):
                raise AssertionError(f'Matched-trace schedule/objective mismatch on seed {seed}')

    r_mean = mean(replay_eval.latencies)
    i_mean = mean(inc_eval.latencies)
    r_p99 = percentile99(replay_eval.latencies)
    i_p99 = percentile99(inc_eval.latencies)
    r_total = replay_setup_ms + sum(replay_eval.latencies)
    i_total = inc_setup_ms + sum(inc_eval.latencies)
    return dict(
        moves_evaluated=len(trace),
        feasible_moves=feasible,
        infeasible_moves=infeasible,
        parity_mismatches=0,
        replay_setup_ms=replay_setup_ms,
        incremental_setup_ms=inc_setup_ms,
        replay_mean_ms=r_mean,
        incremental_mean_ms=i_mean,
        replay_p99_ms=r_p99,
        incremental_p99_ms=i_p99,
        matched_mean_ratio=r_mean / i_mean,
        matched_p99_ratio=r_p99 / i_p99,
        matched_total_with_setup_ratio=r_total / i_total,
        incremental_cache_hits=inc_eval.hits,
        incremental_fallbacks=inc_eval.fallbacks,
        incremental_slots_reused=inc_eval.reused,
    )


def run_instance(case):
    start = perf_counter()
    seed, width = case['seed'], case['W']
    budget, ref_budget = case.get('search_s', 15.), case.get('reference_s', 60.)
    t0 = perf_counter()
    ref_shop = Shop(make_instance(seed, width))
    schedule, cp_bound, status = cpsat(ref_shop, ref_shop.build('coupled'), {}, t0 + ref_budget)
    elapsed = perf_counter() - t0
    reference = dict(**verify(ref_shop, schedule), cp_lower_bound=cp_bound, elapsed_s=elapsed, status=status)
    lb = bounds(ref_shop)
    arms = {}
    offset = seed % len(ARMS)
    for arm in ARMS[offset:] + ARMS[:offset]:
        begin = perf_counter()
        shop = Shop(make_instance(seed, width))
        schedule, forecast, telemetry = search(shop, arm, begin + budget)
        result = verify(shop, schedule, forecast)
        assert result['objective'] == objective(shop, schedule)
        arms[arm] = dict(**result, **telemetry, elapsed_s=perf_counter() - begin,
                         congestion_forecast=None if forecast is None else forecast.tables)
    matched_trace = benchmark_matched_trace(Shop(make_instance(seed, width)), seed)
    feasible = min(reference['objective'], *(arms[arm]['objective'] for arm in ARMS))
    # The uncongested CP-SAT bound also applies to every nonnegative congestion delay.
    tight = max(cp_bound, lb['tight'])
    for row in (reference, *arms.values()):
        row['certified_gap_percent'] = 100 * (row['objective'] - tight) / max(1, row['objective'])
    return dict(seed=seed, W=width, cell=case['cell'], wall_s=perf_counter() - start,
                search_budget_s=budget, reference_budget_s=ref_budget, solver_threads=1,
                reference=reference, arms=arms, lower_bounds=lb, common_lower_bound=tight,
                best_known_feasible=feasible, negative_bound_gaps=sum(r['objective'] < tight for r in (reference, *arms.values())),
                matched_trace=matched_trace,
                replay_over_incremental_mean=matched_trace['matched_mean_ratio'],
                replay_over_incremental_p99=matched_trace['matched_p99_ratio'],
                independent_search_replay_over_incremental_mean=arms[REPLAY]['eval_latency_ms_mean'] / arms[FULL]['eval_latency_ms_mean'],
                independent_search_replay_over_incremental_p99=arms[REPLAY]['eval_latency_ms_p99'] / arms[FULL]['eval_latency_ms_p99'])
