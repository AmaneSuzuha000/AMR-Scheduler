"""Commitment-aware exact and sequence neighborhoods for the small joint shop."""
from collections import defaultdict
from dataclasses import asdict
from heapq import heappop, heappush
from random import Random
from time import perf_counter

from ortools.sat.python import cp_model as cp

from experiments.v260_integrated_prod_logistics.exact_joint_cpsat import (
    Slot, _color_bays, verify_joint_schedule,
)
from experiments.v260_integrated_prod_logistics.joint_schedulers import Shop, local_search, two_stage


def warm_start(shop):
    schedules = [shop.build(mode) for mode in ('fifo', 'edd', 'cr')] + [two_stage(shop)]
    state = local_search(shop, schedules, 180, return_state=True)
    best, value, _, _, bias, preferred, rng, offset = state
    # Preserve the priority maps AND start search from the executable best incumbent.
    return best, value, best, value, bias, preferred, rng, offset


def sequences(schedule):
    order = defaultdict(list)
    for key, slot in sorted(schedule.items(), key=lambda x: (x[1].start, x[0])):
        order[slot.unit].append(key)
    return dict(order)


class SequenceInsertion:
    """Exact earliest schedule for fixed machine/carrier sequences (no corridor model).

    Keep only the dependency-invariant prefix closure; recompute the descendants
    of all changed incoming resource arcs, including changes in empty ingress.
    """
    def __init__(self, shop):
        self.shop = shop
        self.homes = {v.id: v.home for v in shop.instance.vehicles}
        self.cached = None
        self.calls = self.hits = self.fallbacks = self.reused = 0
        self.latencies = []

    def evaluate(self, order, fixed, incremental):
        start = perf_counter()
        self.calls += 1
        try:
            return self._evaluate(order, fixed, incremental)
        finally:
            self.latencies.append((perf_counter() - start) * 1000)

    def _evaluate(self, order, fixed, incremental):
        jobs, shop = self.shop.jobs, self.shop
        deps, children = {}, defaultdict(list)
        for unit, keys in order.items():
            prev, location = None, self.homes.get(unit)
            for key in keys:
                task = jobs[key]
                travel = shop.empty[key, unit, location] if unit in self.homes else 0
                duration = shop.loaded[key, unit] if unit in self.homes else task.duration
                deps[key] = (unit, prev, travel, duration, fixed.get(key))
                prev, location = key, task.dropoff
        counts = {}
        for key, (_, prev, _, _, _) in deps.items():
            parents = set(jobs[key].predecessors) | ({prev} if prev is not None else set())
            counts[key] = len(parents)
            for p in parents:
                children[p].append(key)
        ready = [key for key in sorted(counts) if counts[key] == 0]
        result = {}
        invariant = set()
        if incremental and self.cached:
            previous, slots = self.cached
            dirty = {key for key in deps if deps[key] != previous.get(key)}
            queue = list(dirty)
            for key in queue:
                for child in children[key]:
                    if child not in dirty:
                        dirty.add(child)
                        queue.append(child)
            invariant = deps.keys() - dirty
            self.hits += bool(invariant)
            self.reused += len(invariant)
            self.fallbacks += not invariant
        elif incremental:
            self.fallbacks += 1
        while ready:
            key = heappop(ready)
            unit, prev, travel, duration, frozen = deps[key]
            if key in invariant:
                result[key] = slots[key]
            else:
                task = jobs[key]
                at = max(shop.instance.wagons[task.wagon].release, (result[prev].end if prev else 0) + travel,
                         max((result[p].end for p in task.predecessors), default=0))
                if frozen is not None:
                    if unit != frozen.unit or at > frozen.start:
                        return None
                    at = frozen.start
                result[key] = Slot(at, at + duration, unit)
            for child in children[key]:
                counts[child] -= 1
                if not counts[child]:
                    heappush(ready, child)
        if len(result) != len(jobs):
            return None
        if incremental:
            self.cached = deps, result
        return result


def cone(shop, incumbent, radius, phase):
    instance = shop.instance
    ranked = sorted(enumerate(instance.wagons), key=lambda pair: (
        -pair[1].weight * max(0, incumbent[pair[1].completion].end - pair[1].due),
        -incumbent[pair[1].completion].end, pair[0]))
    wid, wagon = ranked[phase % min(3, len(ranked))]
    # Kitting joins seed multiple parents; edges span precedence and adjacent resource queues.
    interior = {wagon.completion, *(k for k, t in shop.jobs.items() if t.wagon == wid)}
    neighbors = defaultdict(set)
    for key, task in shop.jobs.items():
        neighbors[key].update(task.predecessors)
        neighbors[key].update(shop.children[key])
    for items in sequences(incumbent).values():
        for left, right in zip(items, items[1:]):
            neighbors[left].add(right)
            neighbors[right].add(left)
    for _ in range(radius):
        interior |= {peer for key in interior for peer in neighbors[key]}
    return interior


def local_freeze(shop, schedule, interior):
    """L-RHO feature transfer: preserve stable resource choices with positive slack.

    Outer operations always retain fixed slots; the one-hop boundary of the
    repair cone may be released when its incumbent is slack-critical.
    """
    fixed = {}
    for key, slot in schedule.items():
        if key in interior:
            continue
        task = shop.jobs[key]
        w = shop.instance.wagons[task.wagon]
        slack = w.due - slot.start - shop.path[key]
        adjacent = bool(interior.intersection((*task.predecessors, *shop.children[key])))
        if not adjacent or slack > 0:
            fixed[key] = slot
    return fixed


def cpsat(shop, incumbent, fixed, deadline, *, strict=False):
    """Exact cone repair; all warm times and vehicle sequence arcs are hinted."""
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
    assert shop.objective(schedule) == solver.objective_value
    return schedule, bound, solver.status_name(status)


def crc_lns(shop, warm, deadline, *, incremental, lrho):
    rng = Random(f'v270/crc/{shop.instance.seed}')
    incumbent, value = warm[:2]
    evaluator = SequenceInsertion(shop)
    phase = radius = steps = repairs = improvements = 0
    while perf_counter() < deadline:
        interior = cone(shop, incumbent, radius, phase)
        fixed = local_freeze(shop, incumbent, interior) if lrho else {}
        order = sequences(incumbent)
        evaluator.evaluate(order, fixed, incremental)
        improved = False
        moves = sorted(k for k in interior - fixed.keys() if k in shop.eligible)
        for _ in range(36):
            if not moves or perf_counter() >= deadline:
                break
            key = rng.choice(moves)
            old = incumbent[key].unit
            unit = rng.choice(shop.eligible[key])
            trial = {u: list(ids) for u, ids in order.items()}
            trial[old].remove(key)
            ids = trial.setdefault(unit, [])
            where = min(range(len(ids) + 1), key=lambda i: abs(incumbent[ids[i]].start - incumbent[key].start) if i < len(ids) else 20)
            ids.insert(max(0, min(len(ids), where + rng.choice((-2, -1, 0, 1)))), key)
            candidate = evaluator.evaluate(trial, fixed, incremental)
            if candidate is None:
                continue
            score = shop.objective(candidate)
            if score < value:
                incumbent, value, improved = candidate, score, True
                order = sequences(incumbent)
                improvements += 1
        if deadline - perf_counter() > .02:
            candidate, _, _ = cpsat(shop, incumbent, fixed, min(deadline, perf_counter() + .65), strict=True)
            repairs += 1
            score = shop.objective(candidate)
            if score < value:
                incumbent, value, improved = candidate, score, True
                improvements += 1
        radius = 0 if improved else min(4, radius + 1)
        phase += 1
        steps += 1
    return incumbent, dict(steps=steps, cp_repairs=repairs, improvements=improvements,
                           seq_diff_calls=evaluator.calls, seq_diff_cache_hits=evaluator.hits,
                           seq_diff_fallbacks=evaluator.fallbacks, dependency_slots_reused=evaluator.reused,
                           eval_latency_ms_p99=percentile99(evaluator.latencies))


def percentile99(values):
    return sorted(values)[int(.99 * (len(values) - 1))] if values else 0.


def b4(shop, warm, deadline):
    state = warm
    while perf_counter() < deadline:
        state = local_search(shop, (), 1, checkpoint=state, return_state=True)
    return state[0], {'iterations': state[-1] - warm[-1]}


def alns(shop, warm, deadline):
    rng = Random(f'v270/alns/{shop.instance.seed}')
    best, value, current, current_value, bias, pref = warm[:6]
    keys = sorted(shop.jobs)
    weights = [1.] * 4
    attempts = [0] * 4
    start = perf_counter()
    while (now := perf_counter()) < deadline:
        op = rng.choices(range(4), weights)[0]
        attempts[op] += 1
        seed = rng.choice(keys)
        if op == 0:
            destroy = rng.sample(keys, rng.randint(2, 12))
        elif op == 1:
            w = max(shop.instance.wagons, key=lambda w: w.weight * max(0, current[w.completion].end - w.due))
            destroy = [k for k in keys if shop.jobs[k].wagon == shop.jobs[w.completion].wagon]
        elif op == 2:
            destroy = [k for k in keys if current[k].unit == current[seed].unit]
        else:
            destroy = [seed, *shop.jobs[seed].predecessors, *shop.children[seed]]
        p, q = dict(bias), dict(pref)
        for key in destroy:
            p[key] = rng.choice((-30, -15, 0, 12, 24))
            if key in shop.eligible:
                q[key] = rng.choice(shop.eligible[key])
        candidate = shop.build('coupled', biases=p, preferred=q)
        score = shop.objective(candidate)
        reward = .15
        temperature = max(1, value * .005 * (deadline - now) / max(.001, deadline - start))
        if score <= current_value or rng.expovariate(1 / temperature) > score - current_value:
            current, current_value, bias, pref = candidate, score, p, q
            reward = 1.
        if score < value:
            best, value, reward = candidate, score, 5.
        weights[op] = .92 * weights[op] + .08 * reward
    return best, {'destroy_attempts': attempts, 'final_operator_weights': weights}


def verified(shop, schedule):
    audit = verify_joint_schedule(shop.instance, schedule)
    assert audit['valid'], audit
    return {**audit, 'schedule': {k: asdict(slot) for k, slot in sorted(schedule.items())}}
