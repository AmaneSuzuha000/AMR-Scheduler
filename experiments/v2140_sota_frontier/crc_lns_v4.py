"""Causal repair and incremental disjunctive-graph replay for full-shift shops."""
from bisect import bisect_left
from dataclasses import dataclass
from itertools import pairwise
from math import ceil
from random import Random
from time import perf_counter

from experiments.v2100_codesign_sota.crc_lns_v3 import (
    Shop, _cp_search, _structure, _earliest_and_wagon_tails, coupled_multi_pool_ti_lp_lb,
    exact_assignment_deadhead_lb, sequences,
)
from experiments.v260_integrated_prod_logistics.exact_joint_cpsat import Slot, verify_joint_schedule


@dataclass
class Trial:
    queues: dict
    arcs: dict
    slots: dict
    objective: int
    deadhead: int
    tardiness: int


class IncrementalShopEvaluator:
    """Replay only descendants of changed ingress arcs, with transactional trials.

    Queue replacements contain the entire affected unit queue. All jobs must
    retain exactly one compatible unit. A cyclic trial returns None.
    """

    def __init__(self, shop: Shop, schedule):
        self.shop = shop
        self.homes = {v.id: v.home for v in shop.instance.vehicles}
        self.options = shop.units | shop.eligible
        self.release = {key: shop.instance.wagons[t.wagon].release for key, t in shop.jobs.items()}
        self.completions = {w.completion: w for w in shop.instance.wagons}
        self.queues = {unit: [] for units in self.options.values() for unit in units}
        self.queues.update(sequences(schedule))
        self.arcs = {key: self._arc(key, unit, prev) for unit, queue in self.queues.items()
                     for prev, key in pairwise([None, *queue])}
        self.next = {prev: key for key, (_, prev, _, _) in self.arcs.items() if prev is not None}
        # Canonicalize even when the initial solution contains deliberate idle time.
        self.slots = {}
        self.deadhead = self.tardiness = 0
        self.commit(self._replay(self.queues, self.arcs, dict.fromkeys(self.arcs)))

    def _arc(self, key, unit, prev):
        shop = self.shop
        travel = (shop.empty[key, unit, shop.jobs[prev].dropoff if prev else self.homes[unit]]
                  if unit in self.homes else 0)
        return unit, prev, travel, shop.loaded.get((key, unit), shop.duration[key])

    def relocate(self, key, unit, before=None):
        source = self.slots[key].unit
        queues = {source: self.queues[source].copy(), unit: self.queues[unit].copy()}
        if before == key:
            return {}
        queues[source].remove(key)
        target = queues[unit]
        target.insert(len(target) if before is None else target.index(before), key)
        return queues

    def swap(self, left, right):
        a, b = self.slots[left].unit, self.slots[right].unit
        queues = {a: self.queues[a].copy(), b: self.queues[b].copy()}
        i, j = queues[a].index(left), queues[b].index(right)
        queues[a][i], queues[b][j] = right, left
        return queues

    def evaluate(self, queues):
        """Evaluate replacements without changing the incumbent."""
        prior = {key for unit in queues for key in self.queues[unit]}
        updated = {}
        for unit, queue in queues.items():
            for prev, key in pairwise([None, *queue]):
                if key in updated or key not in prior or unit not in self.options[key]:
                    raise ValueError('Duplicate job or incompatible queue')
                updated[key] = (unit, prev)
        if updated.keys() != prior:
            raise ValueError('Queue replacements must preserve all jobs')
        arcs = {key: self._arc(key, unit, prev) for key, (unit, prev) in updated.items()
                if (unit, prev) != self.arcs[key][:2]}
        return self._replay(queues, arcs, dict.fromkeys(arcs))

    def _replay(self, queues, arcs, dirty):
        shop = self.shop
        successor = {self.arcs[key][1]: None for key in arcs}
        successor.update({prev: key for key, (_, prev, _, _) in arcs.items() if prev is not None})
        work = list(dirty)
        for key in work:
            child = successor.get(key, self.next.get(key))
            for peer in (*shop.children[key], child):
                if peer is not None and peer not in dirty:
                    dirty[peer] = None
                    work.append(peer)
        unmet = {}
        ready = []
        for key in work:
            prev = arcs.get(key, self.arcs[key])[1]
            parents = shop.jobs[key].predecessors
            count = sum(parent in dirty for parent in parents) + (prev in dirty and prev not in parents)
            unmet[key] = count
            if count == 0:
                ready.append(key)
        slots = {}
        for key in ready:
            unit, prev, travel, duration = arcs.get(key, self.arcs[key])
            at = max(self.release[key], (slots.get(prev) or self.slots[prev]).end + travel if prev else travel)
            for parent in shop.jobs[key].predecessors:
                at = max(at, (slots.get(parent) or self.slots[parent]).end)
            slots[key] = Slot(at, at + duration, unit)
            child = successor.get(key, self.next.get(key))
            for peer in shop.children[key]:
                unmet[peer] -= 1
                if unmet[peer] == 0:
                    ready.append(peer)
            if child is not None and key not in shop.jobs[child].predecessors:
                unmet[child] -= 1
                if unmet[child] == 0:
                    ready.append(child)
        if len(slots) != len(work):
            return None
        deadhead = self.deadhead + sum(arc[2] - (self.arcs[key][2] if self.slots else 0)
                                       for key, arc in arcs.items())
        tardiness = self.tardiness
        for key in slots.keys() & self.completions.keys():
            wagon = self.completions[key]
            old = max(0, self.slots[key].end - wagon.due) if self.slots else 0
            tardiness += wagon.weight * (max(0, slots[key].end - wagon.due) - old)
        span = max((slots.get(key) or self.slots[key]).end for key in self.completions)
        a, b, c = shop.instance.weights
        return Trial(queues, arcs, slots, a * span + b * tardiness + c * deadhead, deadhead, tardiness)

    def commit(self, trial):
        for key in trial.arcs:
            self.next.pop(self.arcs[key][1], None)
        self.next.update({prev: key for key, (_, prev, _, _) in trial.arcs.items() if prev is not None})
        self.queues.update(trial.queues)
        self.arcs.update(trial.arcs)
        self.slots.update(trial.slots)
        self.value, self.deadhead, self.tardiness = trial.objective, trial.deadhead, trial.tardiness

    def schedule(self, trial=None):
        return self.slots.copy() if trial is None else self.slots | trial.slots


def bounds_v4(shop: Shop):
    """Add disjoint deadhead and timing bounds, retaining only certified LP values."""
    started = perf_counter()
    earliest, tails, ancestors = _earliest_and_wagon_tails(shop)
    finish = [earliest[w.completion] + shop.duration[w.completion] for w in shop.instance.wagons]
    a, b, c = shop.instance.weights
    tardiness = sum(w.weight * max(0, end - w.due) for w, end in zip(shop.instance.wagons, finish))
    pools = [([t for t in shop.jobs.values() if t.resource == pool], cap)
             for pool, cap in shop.instance.bays.items()]
    for options in sorted(set(shop.eligible.values())):
        eligible = set(options)
        pools.append(([shop.jobs[k] for k, choices in shop.eligible.items() if eligible.issuperset(choices)],
                      len(eligible)))
    pools = [pool for pool in pools if pool[0]]

    def work_cut(pool):
        tasks, capacity = pool
        # Every represented operation ends before its wagon's completion.
        return min(earliest[t.id] for t in tasks) + ceil(sum(shop.duration[t.id] for t in tasks) / capacity)

    capacity_span = max(map(work_cut, pools))
    precedence_capacity = a * max(max(finish), capacity_span) + b * tardiness
    width = len(finish)
    stride = 8 if width >= 50 else 6 if width >= 35 else 3
    selected = sorted(pools, key=work_cut, reverse=True)[:3]
    # Overflow keeps the LP valid at any horizon. Bound the start-column count
    # separately from stride, which only thins precedence prefix cuts.
    horizon = min(max(finish), min(earliest[t.id] for tasks, _ in selected for t in tasks) + 36)
    coupled, certified = coupled_multi_pool_ti_lp_lb(
        shop, selected, earliest, tails, horizon, ancestors, stride=stride)
    assignment = exact_assignment_deadhead_lb(shop)
    tight = max(precedence_capacity, coupled if certified else 0) + c * assignment
    return dict(tight=tight, lower_bound=tight, precedence_capacity_lb=precedence_capacity,
                exact_assignment_deadhead_lb=assignment, coupled_multi_pool_ti_lp_lb=coupled,
                dual_certified=certified, lp_horizon=horizon, stride=stride, elapsed_s=perf_counter() - started)


def _repair(evaluator, removed, focus, rng):
    """Reinsert the cone using regret and slack while preserving exterior queues."""
    shop = evaluator.shop
    exterior_prev = {key: prev for queue in evaluator.queues.values()
                     for prev, key in pairwise([None, *(k for k in queue if k not in removed)])}
    followers = {prev: key for key, prev in exterior_prev.items() if prev is not None}
    unmet = {key: len(t.predecessors) + (exterior_prev.get(key) is not None
                                        and exterior_prev[key] not in t.predecessors)
             for key, t in shop.jobs.items()}
    ready = [(evaluator.slots[k].start, k) for k, n in unmet.items() if n == 0 and k not in removed]
    from heapq import heapify, heappop, heappush
    heapify(ready)
    interior = {k for k in removed if unmet[k] == 0}
    queues = {unit: [] for unit in evaluator.queues}
    end = {}
    while ready or interior:
        candidates = []
        for key in sorted(interior):
            task = shop.jobs[key]
            wagon = shop.instance.wagons[task.wagon]
            at = max([wagon.release, *(end[p] for p in task.predecessors)])
            options = []
            for unit in evaluator.options[key]:
                prev = queues[unit][-1] if queues[unit] else None
                _, _, travel, duration = evaluator._arc(key, unit, prev)
                start = max(at, end.get(prev, 0) + travel)
                options.append((start + duration + .35 * travel, start, start + duration, unit))
            options.sort()
            cost, start, finish, unit = options[0]
            regret = options[1][0] - cost if len(options) > 1 else 0
            slack = wagon.due - start - shop.path[key]
            priority = start + .16 * slack / wagon.weight - .7 * regret - (task.wagon in focus) * 3
            candidates.append((priority + rng.uniform(-7, 7), key, unit, finish))
        if candidates and (not ready or min(candidates)[0] <= ready[0][0]):
            _, key, unit, finish = min(candidates)
            interior.remove(key)
        else:
            _, key = heappop(ready)
            unit = evaluator.slots[key].unit
            prev = queues[unit][-1] if queues[unit] else None
            _, _, travel, duration = evaluator._arc(key, unit, prev)
            finish = duration + max(evaluator.release[key], end.get(prev, 0) + travel,
                                    max((end[p] for p in shop.jobs[key].predecessors), default=0))
        queues[unit].append(key)
        end[key] = finish
        for child in dict.fromkeys((*shop.children[key], followers.get(key))):
            if child is not None:
                unmet[child] -= 1
                if not unmet[child]:
                    if child in removed:
                        interior.add(child)
                    else:
                        heappush(ready, (evaluator.slots[child].start, child))
    return evaluator.evaluate({unit: q for unit, q in queues.items() if q != evaluator.queues[unit]})




def _rank_wagons(evaluator, deadhead=False):
    charge = [0] * len(evaluator.completions)
    if deadhead:
        for key, arc in evaluator.arcs.items():
            charge[evaluator.shop.jobs[key].wagon] += arc[2]
    slots = evaluator.slots
    return sorted(evaluator.shop.instance.wagons, key=lambda w: (
        -charge[evaluator.shop.jobs[w.completion].wagon],
        -w.weight * max(0, slots[w.completion].end - w.due), -slots[w.completion].end, w.completion))


def _critical(evaluator, roots):
    slots = evaluator.slots
    path = list(dict.fromkeys(roots))
    seen = set(path)
    for key in path:
        _, prev, travel, _ = evaluator.arcs[key]
        binding = [p for p in evaluator.shop.jobs[key].predecessors if slots[p].end == slots[key].start]
        if prev and slots[prev].end + travel == slots[key].start:
            binding.append(prev)
        for parent in binding:
            if parent not in seen:
                path.append(parent)
                seen.add(parent)
    return path


def _destroy(evaluator, ranked, rng, count, limit):
    shop = evaluator.shop
    pool = ranked[:3 * count + 2]
    roots = [w.completion for w in rng.sample(pool, min(count, len(pool)))]
    focus = {shop.jobs[key].wagon for key in roots}
    own = [key for key, task in shop.jobs.items() if task.wagon in focus]
    rng.shuffle(own)
    cone = list(dict.fromkeys([*roots, *_critical(evaluator, roots)[:limit // 2], *own]))[:limit]
    seen = set(cone)
    for key in cone:
        if len(cone) >= limit:
            break
        _, prev, _, _ = evaluator.arcs[key]
        for peer in (*shop.jobs[key].predecessors, prev, evaluator.next.get(key), *shop.children[key]):
            if peer is not None and peer not in seen:
                seen.add(peer)
                cone.append(peer)
                if len(cone) >= limit:
                    break
    return cone, focus


def _construct(shop, weights, jitter=None):
    """Dispatch ready operations by projected slack, critical tail and unit regret."""
    options = shop.units | shop.eligible
    locations = {v.id: v.home for v in shop.instance.vehicles}
    free = dict.fromkeys((unit for choices in options.values() for unit in choices), 0)
    wagons = shop.instance.wagons
    unmet = {k: len(t.predecessors) for k, t in shop.jobs.items()}
    at = {k: wagons[t.wagon].release for k, t in shop.jobs.items()}
    ready = {k: None for k, n in unmet.items() if n == 0}
    schedule = {}
    jitter = jitter or {}
    slack_weight, tail_weight, regret_weight, empty_weight = weights
    while ready:
        best = (float('inf'),)
        for key in ready:
            wagon = wagons[shop.jobs[key].wagon]
            tail = shop.path[key] - shop.duration[key]
            first = second = (float('inf'),)
            release = at[key]
            for unit in options[key]:
                travel = shop.empty[key, unit, locations[unit]] if unit in locations else 0
                start = max(release, free[unit] + travel)
                end = start + shop.loaded.get((key, unit), shop.duration[key])
                option = (end + empty_weight * travel, start, end, unit)
                if option < first:
                    first, second = option, first
                elif option < second:
                    second = option
            cost, start, end, unit = first
            regret = second[0] - cost if len(options[key]) > 1 else 0
            slack = wagon.due - end - tail
            priority = (start + slack_weight * slack / wagon.weight - tail_weight * tail
                        - regret_weight * regret + jitter.get(key, 0))
            best = min(best, (priority, key, unit, start, end))
        _, key, unit, start, end = best
        del ready[key]
        free[unit] = end
        schedule[key] = Slot(start, end, unit)
        if unit in locations:
            locations[unit] = shop.jobs[key].dropoff
        for child in shop.children[key]:
            at[child] = max(at[child], end)
            unmet[child] -= 1
            if not unmet[child]:
                ready[child] = None
    return schedule


def _local(evaluator, keys, rng, deadline, limit):
    slots = evaluator.slots
    checked = 0
    best = None
    for key in keys:
        current = slots[key]
        units = list(evaluator.options[key])
        rng.shuffle(units)
        for unit in units:
            queue = evaluator.queues[unit]
            index = bisect_left(queue, current.start, key=lambda k: slots[k].start)
            offsets = (-2, -1, 1, 2) if unit == current.unit else (0, -1, 1, -2, 2)
            for offset in offsets:
                i = index + offset
                if not 0 <= i <= len(queue):
                    continue
                peer = queue[i] if i < len(queue) else None
                edits = [evaluator.relocate(key, unit, peer)]
                if peer and current.unit in evaluator.options[peer]:
                    edits.append(evaluator.swap(key, peer))
                for edit in edits:
                    if checked >= limit or perf_counter() >= deadline:
                        return best
                    checked += 1
                    trial = evaluator.evaluate(edit)
                    if trial and trial.objective < (best.objective if best else evaluator.value):
                        best = trial
    return best


def _shift(evaluator, shifts):
    slots, shop = evaluator.slots, evaluator.shop
    queues = {unit: sorted(queue, key=lambda k: (slots[k].start + shifts.get(shop.jobs[k].wagon, 0),
                                                 slots[k].start, k))
              for unit, queue in evaluator.queues.items()}
    return evaluator.evaluate({unit: q for unit, q in queues.items() if q != evaluator.queues[unit]})


def CRC_LNS_v4(shop: Shop, deadline: float, lower_bound: int):
    """Keep a verified best while descending and diversifying the disjunctive graph."""
    started = perf_counter()
    rng = Random(f'crc-lns-v4/{shop.instance.seed}')
    width = len(shop.instance.wagons)
    initial = _construct(shop, (.27, .24, .45, .35))
    audit = verify_joint_schedule(shop.instance, initial)
    if not audit['valid'] or audit['objective'] < lower_bound:
        raise ValueError((audit, lower_bound))
    first = perf_counter() - started
    if perf_counter() + .025 < deadline:
        fifo = shop.build('fifo')
        fifo_audit = verify_joint_schedule(shop.instance, fifo)
        if fifo_audit['valid'] and fifo_audit['objective'] < audit['objective']:
            initial, audit = fifo, fifo_audit
    best, value = initial, audit['objective']
    history = [value]
    evaluator = IncrementalShopEvaluator(shop, best)
    attempts = stagnant = repairs = 0
    max_repair = 0.
    last_cp = started
    structure = None

    def keep():
        nonlocal best, value
        if evaluator.value < value:
            schedule = evaluator.schedule()
            checked = verify_joint_schedule(shop.instance, schedule)
            if not checked['valid'] or checked['objective'] != evaluator.value or evaluator.value < lower_bound:
                raise ValueError((checked, evaluator.value, lower_bound))
            best, value = schedule, evaluator.value
            history.append(value)

    warm_until = started + min(1.0, .30 * max(0, deadline - started))
    for i in range(160 if width <= 15 else 22):
        if perf_counter() + .025 >= warm_until:
            break
        weights = (rng.uniform(-.20, .70), rng.uniform(-.28, .40), rng.uniform(-.3, .65), rng.uniform(.20, 1.3))
        urgency = rng.uniform(0, 85 if width > 15 else 14)
        jitter = {key: -urgency * (shop.instance.wagons[t.wagon].weight - 1) + rng.uniform(-4, 4)
                  for key, t in shop.jobs.items()} if i % 4 else None
        candidate = IncrementalShopEvaluator(shop, _construct(shop, weights, jitter))
        if candidate.value < evaluator.value:
            evaluator = candidate
            keep()

    cutoff = deadline - .012
    while perf_counter() < cutoff and value > lower_bound:
        previous = value
        ranked = _rank_wagons(evaluator, deadhead=attempts % 5 == 4)
        critical = _critical(evaluator, [w.completion for w in ranked[:min(6, 2 + width // 10)]])
        rng.shuffle(critical)
        if attempts % 3 == 1:
            extra = [k for k in shop.eligible if evaluator.arcs[k][2]]
            rng.shuffle(extra)
            critical = extra[:10] + critical
        trial = _local(evaluator, critical, rng, cutoff, 60 if width <= 15 else 40)
        if trial:
            evaluator.commit(trial)
            keep()
        if perf_counter() >= cutoff:
            break
        count = min(7, 2 + width // 15 + stagnant // 4)
        cone, focus = _destroy(evaluator, ranked, rng, count, max(16, 10 + width))
        trial = _repair(evaluator, set(cone), focus, rng)
        if trial and trial.objective < evaluator.value:
            evaluator.commit(trial)
            keep()
        if perf_counter() >= cutoff:
            break
        span = max(evaluator.slots[key].end for key in evaluator.completions)
        # Jump across blocks as well as polishing adjacent wagon positions.
        shift_options = (-span // 2, -span // 4, -span // 8, -27, -11, 13, span // 5, span // 2)
        best_shift = None
        focus_wagons = rng.sample(ranked[:min(16, width)], min(4, width))
        focus_wagons.append(rng.choice(ranked))
        for w in focus_wagons:
            for shift in rng.sample(shift_options, 4):
                if perf_counter() >= cutoff:
                    break
                trial = _shift(evaluator, {shop.jobs[w.completion].wagon: shift})
                if trial and trial.objective < (best_shift.objective if best_shift else evaluator.value):
                    best_shift = trial
        if best_shift:
            evaluator.commit(best_shift)
            keep()
        now = perf_counter()
        if stagnant >= 2 and now - last_cp >= (.55 if width <= 15 else 1.7) and cutoff - now >= .28:
            cp_deadline = min(cutoff, now + (.40 if width <= 15 else .85))
            structure = structure or _structure(shop)
            cp_cone, _ = _destroy(evaluator, ranked, rng, count, min(28, 14 + width))
            interior = set(cp_cone)
            fixed = {k: slot for k, slot in best.items() if k not in interior}
            repaired, _, _ = _cp_search(shop, best, lower_bound, cp_deadline, fixed=fixed,
                                       strict=True, structure=structure)
            last_cp = perf_counter()
            repairs += 1
            max_repair = max(max_repair, last_cp - now)
            if repaired is not best:
                evaluator = IncrementalShopEvaluator(shop, repaired)
                keep()
        stagnant = 0 if value < previous else stagnant + 1
        if stagnant and stagnant % 7 == 0 and perf_counter() + .025 < cutoff:
            if stagnant % 14 == 0:
                evaluator = IncrementalShopEvaluator(shop, best)
            else:
                trial = _repair(evaluator, set(cone), focus, rng)
                if trial and trial.objective <= value * 1.08 + 1:
                    evaluator.commit(trial)
                    keep()
        attempts += 1
    return best, dict(time_to_first_feasible_s=first, search_elapsed_s=perf_counter() - started,
                      repair_attempts=attempts, cp_repairs=repairs, max_repair_elapsed_s=max_repair,
                      incumbent_objectives=history)
