"""Certified bounds and single-thread search on the common joint wagon shop."""
from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass
from heapq import heapify, heappop, heappush
from itertools import pairwise
from math import ceil
from random import Random
from time import perf_counter
from types import FunctionType

import numpy as np
from ortools.sat.python import cp_model as cp
from scipy.optimize import linear_sum_assignment, linprog
from scipy.sparse import csr_matrix

from amr_sched.baselines.spga_cor2026 import SPGAConfig, SPGASolver
from experiments.v260_integrated_prod_logistics.exact_joint_cpsat import (
    Slot, Task, _color_bays, verify_joint_schedule,
)
from experiments.v260_integrated_prod_logistics.joint_schedulers import local_search, two_stage
from experiments.v270_commitment_dynamic_opt.crc_lns_solver import Shop, sequences, warm_start
from experiments.v280_high_concurrency_traffic.crc_lns_v280 import (
    SequenceInsertion as SequenceInsertionV280, objective,
)
from experiments.v290_world_sota.crc_lns_v290 import (
    _destroy_cone, _dual_certified_lp_lb, _earliest_and_wagon_tails, bounds_v290,
    search_v290,
)


def exact_assignment_deadhead_lb(shop: Shop) -> int:
    """Relax the fleet's paths to a minimum-cost assignment, allowing cycles.

    Every real trip consumes a unique previous-trip column or its vehicle's home
    column. There are exactly V unused columns regardless of the active fleet
    size. Pair them with the V zero-cost dummy rows. A predecessor edge costs at
    most the travel on the actual shared vehicle. Dropping predecessor and home
    column uniqueness while keeping at most V homes gives the v2.9.0 bound.
    """
    keys = tuple(shop.eligible)
    n = len(keys)
    if not n:
        return 0
    fleet = shop.instance.vehicles
    big_m = n * max(shop.empty.values()) + 1
    costs = np.full((n + len(fleet), n + len(fleet)), big_m, dtype=np.int64)
    costs[n:, :] = 0
    for offset, vehicle in enumerate(fleet):
        vid = vehicle.id
        eligible = [i for i, key in enumerate(keys) if vid in shop.eligible[key]]
        for i in eligible:
            key = keys[i]
            costs[i, n + offset] = shop.empty[key, vid, vehicle.home]
            for j in eligible:
                if i != j:
                    travel = shop.empty[key, vid, shop.jobs[keys[j]].dropoff]
                    costs[i, j] = min(costs[i, j], travel)
    rows, columns = linear_sum_assignment(costs)
    selected = costs[rows, columns]
    if np.any(selected == big_m):
        raise ValueError('No eligible predecessor assignment')
    return int(selected.sum())


def _precedence_lags(shop):
    """Longest technological start-to-start paths, using minimum durations."""
    lags = {}
    for key in _topological_order(shop):
        incoming = {}
        for parent in shop.jobs[key].predecessors:
            duration = shop.duration[parent]
            incoming[parent] = max(incoming.get(parent, 0), duration)
            for ancestor, lag in lags[parent].items():
                incoming[ancestor] = max(incoming.get(ancestor, 0), lag + duration)
        lags[key] = incoming
    return lags


def _topological_order(shop):
    unmet = {key: len(task.predecessors) for key, task in shop.jobs.items()}
    order = [key for key, degree in unmet.items() if degree == 0]
    for key in order:
        for child in shop.children[key]:
            unmet[child] -= 1
            if unmet[child] == 0:
                order.append(child)
    return order


class _Rows:
    def __init__(self):
        self.columns = []
        self.coefficients = []
        self.offsets = [0]
        self.rhs = []

    def add(self, terms, rhs):
        for column, value in terms:
            self.columns.append(column)
            self.coefficients.append(value)
        self.offsets.append(len(self.columns))
        self.rhs.append(rhs)

    def matrix(self, columns):
        return csr_matrix((self.coefficients, self.columns, self.offsets),
                          shape=(len(self.rhs), columns), dtype=float)


def coupled_multi_pool_ti_lp_lb(
    shop: Shop, pool_specs: list[tuple[list[Task], int]], earliest: dict[str, int],
    wagon_tail: dict[str, int], horizon: int, ancestors: set[str],
    *, stride: int = 1,
) -> tuple[int, bool]:
    """Dual-certified bound on weighted makespan and tardiness, for any H >= 0.

    A task finishing after H maps to its overflow column. If v starts by a
    sampled time tau <= H - p_v, every technological ancestor u starts by
    tau - lag(u,v) <= H - p_u. Thus the prefix cuts also hold for overflow.
    Finishing u after H forces v to overflow as well. Pool specs may overlap
    (e.g. nested vehicle eligibility sets), using a single copy of each task.
    """
    if horizon < 0 or stride < 1:
        raise ValueError('Invalid horizon or stride')
    tasks = {task.id: task for pool, _ in pool_specs for task in pool}
    if not tasks:
        return 0, True
    wagons = shop.instance.wagons
    a, b, _ = shop.instance.weights
    lags = _precedence_lags(shop)
    pairs = [(u, v, lag) for v in tasks for u, lag in lags[v].items() if u in tasks]
    linked = {key for u, v, _ in pairs for key in (u, v)}
    c = [float(a), *(float(b * w.weight) for w in wagons)]
    lower = [max(earliest[w.completion] + shop.duration[w.completion] for w in wagons),
             *(max(0, earliest[w.completion] + shop.duration[w.completion] - w.due)
               for w in wagons)]
    # The objective variables are unbounded above, including for H = 0.
    upper = [np.inf] * len(c)
    eq, ub = _Rows(), _Rows()
    starts, prefixes, overflow = {}, {}, {}
    for key, task in tasks.items():
        r, p = earliest[key], shop.duration[key]
        times = range(r, horizon - p + 1)
        first = len(c)
        cols = starts[key] = range(first, first + len(times))
        y = overflow[key] = cols.stop
        c.extend([0.0] * (len(times) + 1))
        eq.add(((col, 1) for col in (*cols, y)), 1)
        if key in linked:
            # A recurrence replaces dense repeated prefix sums with two-column cuts.
            prefix = prefixes[key] = range(len(c), len(c) + len(times))
            c.extend([0.0] * len(times))
            for i, (x, cumulative) in enumerate(zip(cols, prefix)):
                row = [(cumulative, 1), (x, -1)]
                if i:
                    row.append((cumulative - 1, -1))
                eq.add(row, 0)
        if key in ancestors:
            tail = wagon_tail[key]
            finish = list(zip(cols, (t + p + tail for t in times)))
            finish.append((y, max(r + p, horizon + 1) + tail))
            ub.add([*finish, (0, -1)], 0)
            # Convex tardiness of every represented completion path. A common
            # wagon epigraph takes their maximum without counting a wagon twice.
            due = wagons[task.wagon].due
            lateness = [(col, end - due) for col, end in finish if end > due]
            if lateness:
                ub.add([*lateness, (1 + task.wagon, -1)], 0)
    for pool, cap in pool_specs:
        occupancy = [[] for _ in range(horizon)]
        for task in pool:
            key = task.id
            p = shop.duration[key]
            for t, col in enumerate(starts[key], earliest[key]):
                for instant in range(t, t + p):
                    occupancy[instant].append((col, 1))
        for row in occupancy:
            if len(row) > cap:
                ub.add(row, cap)
    for u, v, lag in pairs:
        ub.add([(overflow[u], 1), (overflow[v], -1)], 0)
        u_prefix, v_prefix = prefixes[u], prefixes[v]
        cuts = range(0, len(v_prefix), stride)
        for offset in cuts:
            latest_u = min(earliest[v] + offset - lag - earliest[u], len(u_prefix) - 1)
            row = [(v_prefix[offset], 1)]
            if latest_u >= 0:
                row.append((u_prefix[latest_u], -1))
            ub.add(row, 0)
    count = len(c)
    lower.extend([0.0] * (count - len(lower)))
    upper.extend([1.0] * (count - len(upper)))
    obj, lo, hi = map(np.asarray, (c, lower, upper))
    ae, au = eq.matrix(count), ub.matrix(count)
    be, bu = np.asarray(eq.rhs), np.asarray(ub.rhs)
    result = linprog(obj, A_ub=au, b_ub=bu, A_eq=ae, b_eq=be,
                     bounds=np.column_stack((lo, hi)), method='highs-ipm')
    bound, certified = _dual_certified_lp_lb(obj, au, bu, ae, be, lo, hi, result)
    if not certified and result.success:
        # Create slack in objective columns by moving the inequality duals
        # toward zero. Re-certify the entire modified dual, without clipping
        # any reduced cost on an unbounded variable.
        result.ineqlin.marginals = result.ineqlin.marginals * (1.0 - 1e-8)
        bound, certified = _dual_certified_lp_lb(obj, au, bu, ae, be, lo, hi, result)
    return bound, certified


def bounds_v3(shop: Shop) -> dict:
    prior = bounds_v290(shop)
    earliest, tails, ancestors = _earliest_and_wagon_tails(shop)
    pools = {name: ([task for task in shop.jobs.values() if task.resource == name], cap)
             for name, cap in shop.instance.bays.items()}
    for options in sorted(set(shop.eligible.values())):
        pool = set(options)
        pools['AGV:' + ','.join(options)] = (
            [shop.jobs[key] for key, choices in shop.eligible.items() if pool.issuperset(choices)], len(pool),
        )
    most_loaded = sorted((name for name, (tasks, _) in pools.items() if tasks),
                         key=lambda name: (-sum(shop.duration[t.id] for t in pools[name][0]) / pools[name][1], name))
    # Take the important resource in the single-pool relaxation and couple it
    # to downstream stages. A second group follows the bogie/wheelset join.
    primary = prior['time_indexed_pool']
    if primary not in pools:
        primary = most_loaded[0] if most_loaded else None
    groups = [(primary, 'main_assembly', 'AGV:Flat'), ('bogie_core', 'wheelset_ndt', 'main_assembly')]
    if primary == 'AGV:Flat':
        groups[0] = (primary, 'valve', 'main_assembly')
    groups = list(dict.fromkeys(tuple(dict.fromkeys(name for name in group if name in pools))
                                for group in groups))
    horizon = max(earliest[w.completion] + shop.duration[w.completion] for w in shop.instance.wagons)
    coupling = {}
    for group in groups:
        if not group:
            continue
        # Extend beyond release critical paths through the work on the busiest
        # pool. Limiting H only weakens the relaxation, including on wide shops.
        loaded = [(sum(shop.duration[t.id] for t in pools[name][0]), pools[name][1]) for name in group]
        span = max((ceil(work / cap) for work, cap in loaded), default=0)
        h = max(horizon, span + 80)
        coupling[' + '.join(group)] = coupled_multi_pool_ti_lp_lb(
            shop, [pools[name] for name in group], earliest, tails, h, ancestors,
            stride=2 if len(shop.instance.wagons) <= 12 else 4,
        )
    coupled = max((value for value, certified in coupling.values() if certified), default=0)
    assignment = exact_assignment_deadhead_lb(shop)
    return dict(
        tight_v290=prior['tight'], time_indexed_lp=prior['time_indexed_lp'],
        time_indexed_pool=prior['time_indexed_pool'], tight_v280=prior['tight_v280'],
        deadhead_lb_v290=prior['deadhead_lb'], exact_assignment_deadhead_lb=assignment,
        coupled_multi_pool_ti_lp=coupled,
        coupled_pools={name: dict(lower_bound=value, dual_certified=certified)
                       for name, (value, certified) in coupling.items()},
        dual_certified=prior['dual_certified'] and all(cert for _, cert in coupling.values()),
        tight=max(prior['tight_v280'], prior['time_indexed_lp'], coupled) + shop.instance.weights[2] * assignment,
    )


def _deadline_warm_start(shop, cutoff):
    """The frozen warm-start trajectory, interruptible between reconstructions."""
    seeds = [shop.build(mode) for mode in ('fifo', 'edd', 'cr')]
    if perf_counter() + 0.15 < cutoff:
        seeds.append(two_stage(shop))
    state = local_search(shop, seeds, 0, return_state=True)
    while state[-1] < 180 and perf_counter() < cutoff:
        tick = perf_counter()
        state = local_search(shop, (), 1, checkpoint=state, return_state=True)
        if perf_counter() + 1.5 * (perf_counter() - tick) >= cutoff:
            break
    best, value, _, _, bias, preferred, rng, offset = state
    return best, value, best, value, bias, preferred, rng, offset


def CRC_LNS_v290(shop, deadline):
    """Run the frozen search with its warm-start trajectory capped on wide shops."""
    start = perf_counter()
    remaining = deadline - start
    width = len(shop.instance.wagons)
    if width <= 6 and remaining >= 10:
        return search_v290(shop, deadline - .035)
    # A private globals dictionary avoids modifying the frozen module and keeps
    # concurrent callers independent. The search body and its operators are the
    # imported implementation. Only the initializer's termination changes.
    def initialize(current_shop):
        return _deadline_warm_start(current_shop, start + .28 * remaining)

    from experiments.v290_world_sota.crc_lns_v290 import _multi_start_seed

    initializer = FunctionType(_multi_start_seed.__code__,
                               dict(_multi_start_seed.__globals__, warm_start=initialize))
    bounded = FunctionType(search_v290.__code__,
                           dict(search_v290.__globals__, _multi_start_seed=initializer))
    return bounded(shop, deadline - min(.25, .013 * remaining))


def _cp_search(shop, incumbent, lower_bound, deadline, *, fixed=None, strict=False, structure=None):
    """Exact circuit model, or the same model with absolute exterior commitments."""
    inst = shop.instance
    best = objective(shop, incumbent)
    fixed = fixed or {}
    a, b, c = inst.weights
    earliest, tail, ancestors, lags = structure or (*_earliest_and_wagon_tails(shop), _precedence_lags(shop))
    critical_end = {w.completion: earliest[w.completion] + shop.duration[w.completion] for w in inst.wagons}
    min_span = max(critical_end.values())
    min_tardy = sum(w.weight * max(0, critical_end[w.completion] - w.due) for w in inst.wagons)
    ceiling = best - int(strict)
    max_span = (ceiling - b * min_tardy) // a if a > 0 else max(s.end for s in incumbent.values())
    # Non-ancestor tasks may finish after the last objective sink. A serial
    # extension bounds the time needed for their machine and vehicle tails.
    extra = sum((max(shop.loaded[k, v] + max(shop.empty[k, v, loc] for loc in inst.points)
                     for v in shop.eligible[k]) if k in shop.eligible else p)
                for k, p in shop.duration.items()) if len(ancestors) != len(shop.jobs) else 0
    horizon = max(max_span + extra, max(s.end for s in incumbent.values()))
    model = cp.CpModel()
    start, end, start_lo, end_hi = {}, {}, {}, {}
    for key, task in shop.jobs.items():
        frozen = fixed.get(key)
        if frozen is not None:
            start_lo[key], end_hi[key] = frozen.start, frozen.end
            start[key] = model.new_constant(frozen.start)
            end[key] = model.new_constant(frozen.end)
            continue
        low = earliest[key]
        high = horizon
        if key in ancestors and a > 0:
            w = inst.wagons[task.wagon]
            minimum = max(0, critical_end[w.completion] - w.due)
            high = max_span
            if b * w.weight > 0:
                intercept = ceiling - b * (min_tardy - w.weight * minimum)
                high = min(high, max(critical_end[w.completion], w.due +
                                     (intercept - a * min_span) // (b * w.weight)))
            high -= tail[key]
        start_lo[key], end_hi[key] = low, high
        p = shop.duration[key]
        if low + p > high:
            return incumbent, lower_bound, 'INFEASIBLE'
        start[key] = model.new_int_var(low, high - p, f's:{key}')
        end[key] = model.new_int_var(low + p, high, f'e:{key}')
        if low <= incumbent[key].start <= high - p and incumbent[key].end <= high:
            model.add_hint(start[key], incumbent[key].start)
            model.add_hint(end[key], incumbent[key].end)
    bays, bay_choice = defaultdict(list), defaultdict(list)
    for key, task in shop.jobs.items():
        for parent in task.predecessors:
            model.add(start[key] >= end[parent])
        if key in shop.eligible:
            continue
        if not fixed or key in fixed:
            pool = fixed[key].unit if key in fixed else task.resource
            bays[pool].append(model.new_interval_var(start[key], task.duration, end[key], key))
            continue
        for unit in shop.units[key]:
            use = model.new_bool_var(f'{key}:{unit}')
            bay_choice[key].append((unit, use))
            model.add_hint(use, unit == incumbent[key].unit)
            bays[unit].append(model.new_optional_interval_var(start[key], task.duration, end[key], use, unit))
        model.add_exactly_one(use for _, use in bay_choice[key])
    for pool, intervals in bays.items():
        cap = 1 if fixed else inst.bays[pool]
        if cap == 1:
            model.add_no_overlap(intervals)
        else:
            model.add_cumulative(intervals, [1] * len(intervals), cap)
    choices, charges = defaultdict(list), []
    prior = sequences(incumbent)
    for vehicle in inst.vehicles:
        vid = vehicle.id
        items = [key for key, options in shop.eligible.items()
                 if vid in options and (key not in fixed or fixed[key].unit == vid)]
        if not items:
            continue
        order = prior.get(vid, [])
        active = set(zip([None, *order], [*order, None]))
        occupied = [key for key in order if key in fixed]
        frozen_successor = dict(zip([None, *occupied], [*occupied, None]))
        unused = model.new_bool_var(f'unused:{vid}')
        model.add_hint(unused, not order)
        arcs, intervals = [(0, 0, unused)], []
        for i, key in enumerate(items, 1):
            use = model.new_bool_var(f'{vid}:{key}')
            choices[key].append((vid, use))
            model.add_hint(use, incumbent[key].unit == vid)
            if key in fixed:
                model.add(use == 1)
            intervals.append(model.new_optional_interval_var(
                start[key], shop.loaded[key, vid], end[key], use, key))
            arcs.append((i, i, use.Not()))
            model.add_implication(use, unused.Not())
        nodes = [None, *items]
        for i, src in enumerate(nodes):
            if perf_counter() + .018 >= deadline:
                return incumbent, lower_bound, 'BUILD_TIMEOUT'
            earliest_end = start_lo[src] + shop.loaded[src, vid] if src else 0
            location = shop.jobs[src].dropoff if src else vehicle.home
            for j, dst in enumerate(nodes):
                if i == j:
                    continue
                if src in frozen_successor and (dst is None or dst in fixed) and frozen_successor[src] != dst:
                    continue
                if dst is not None:
                    travel = shop.empty[dst, vid, location]
                    if (dst in lags.get(src, ()) or
                            earliest_end + travel + shop.loaded[dst, vid] > end_hi[dst]):
                        continue
                arc = model.new_bool_var(f'{vid}:{i}>{j}')
                arcs.append((i, j, arc))
                model.add_hint(arc, (src, dst) in active)
                if dst is not None:
                    model.add(start[dst] >= (end[src] if src else 0) + travel).only_enforce_if(arc)
                    if travel:
                        charges.append(travel * arc)
        model.add_circuit(arcs)
        model.add_no_overlap(intervals)
    for options in choices.values():
        model.add_exactly_one(use for _, use in options)
    span = model.new_int_var(min_span, max(max_span, min_span), 'makespan')
    model.add_max_equality(span, [end[w.completion] for w in inst.wagons])
    incumbent_span = max(incumbent[w.completion].end for w in inst.wagons)
    if incumbent_span <= max_span:
        model.add_hint(span, incumbent_span)
    tardiness = []
    for w in inst.wagons:
        cap = max(0, end_hi[w.completion] - w.due)
        late = model.new_int_var(max(0, critical_end[w.completion] - w.due), cap, f'late:{w.completion}')
        model.add_max_equality(late, [0, end[w.completion] - w.due])
        hint = max(0, incumbent[w.completion].end - w.due)
        if hint <= cap:
            model.add_hint(late, hint)
        tardiness.append(w.weight * late)
    cost = a * span + b * sum(tardiness) + c * sum(charges)
    model.add(cost >= lower_bound)
    model.add(cost <= ceiling)
    model.minimize(cost)
    solver = cp.CpSolver()
    remaining = deadline - perf_counter() - .025
    if remaining <= 0:
        return incumbent, lower_bound, 'BUILD_TIMEOUT'
    solver.parameters.max_time_in_seconds = remaining
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = inst.seed
    # CP-SAT's bound for a restricted repair is local to that neighborhood.
    status = solver.solve(model)
    name = solver.status_name(status)
    if status == cp.MODEL_INVALID:
        raise ValueError(model.validate())
    bound = max(lower_bound, ceil(solver.best_objective_bound)) if not fixed else lower_bound
    if status not in (cp.OPTIMAL, cp.FEASIBLE):
        return incumbent, bound, name
    starts = {key: solver.value(var) for key, var in start.items()}
    ends = {key: solver.value(var) for key, var in end.items()}
    schedule = _color_bays(inst, starts, ends) if not fixed else dict(fixed)
    for key, assignments in (*bay_choice.items(), *choices.items()):
        unit, = [unit for unit, use in assignments if solver.boolean_value(use)]
        schedule[key] = Slot(starts[key], ends[key], unit)
    if objective(shop, schedule) != solver.value(cost):
        raise ValueError('CP-SAT integer objective differs from decoded schedule')
    return schedule, bound, name


def CPSAT_Warm15s(shop: Shop, deadline: float, lower_bound: int) -> tuple[dict[str, Slot], dict]:
    started = perf_counter()
    remaining = max(0.0, deadline - started)
    if remaining >= 10 and len(shop.instance.wagons) <= 6:
        incumbent = warm_start(shop)[0]
        iterations = 180
    else:
        incumbent, *_, iterations = _deadline_warm_start(shop, started + min(2.2, .18 * remaining))
    audit = verify_joint_schedule(shop.instance, incumbent)
    if not audit['valid'] or audit['objective'] < lower_bound:
        raise ValueError((audit, lower_bound))
    schedule, bound, status = _cp_search(shop, incumbent, lower_bound, deadline)
    return schedule, dict(status=status, cp_lower_bound=bound, warm_start_iterations=iterations)


def CPSAT_Ref60s(shop: Shop, deadline: float, lower_bound: int) -> tuple[dict[str, Slot], dict]:
    return CPSAT_Warm15s(shop, deadline, lower_bound)


@dataclass(frozen=True)
class _Move:
    key: str
    unit: str
    before: str | None
    swap: bool = False


class _CriticalGraph:
    """Disjunctive graph with loaded durations and sequence-dependent empty arcs."""

    def __init__(self, shop, schedule, structure):
        self.shop, self.schedule = shop, schedule
        self.earliest, self.tail, self.ancestors, self.lags = structure
        self.orders = sequences(schedule)
        self.homes = {v.id: v.home for v in shop.instance.vehicles}
        self.previous, self.next, self.index, self.times = {}, {}, {}, {}
        self.ingress, self.ends = {}, {}
        self.bits = {key: 1 << i for i, key in enumerate(shop.jobs)}
        for unit, queue in self.orders.items():
            self.times[unit] = [schedule[k].start for k in queue]
            self.previous.update(zip(queue, [None, *queue]))
            self.next.update(zip(queue, [*queue[1:], None]))
            self.index.update((k, i) for i, k in enumerate(queue))
            self.ends[unit] = queue[-1]
        binding = {}
        witnesses = {}
        for key in (k for k, _ in sorted(schedule.items(), key=lambda item: item[1].start)):
            slot = schedule[key]
            prev = self.previous[key]
            travel = self.travel(key, slot.unit, prev)
            self.ingress[key] = travel
            tight = [p for p in shop.jobs[key].predecessors if schedule[p].end == slot.start]
            if prev and schedule[prev].end + travel == slot.start:
                tight.append(prev)
            binding[key] = tight
            witnesses[key] = self.bits[key] | (witnesses[tight[-1]] if tight else 0)
        self.deadhead = sum(self.ingress.values())
        wagons = shop.instance.wagons
        self.disjunctive_tail = {w.completion: 0 for w in wagons}
        for key in sorted(schedule, key=lambda k: -schedule[k].start):
            child = self.next[key]
            tail = self.disjunctive_tail.get(key, -1)
            if child in self.disjunctive_tail:
                slot = schedule[child]
                tail = max(tail, self.ingress[child] + slot.end - slot.start + self.disjunctive_tail[child])
            for child in shop.children[key]:
                if child in self.disjunctive_tail:
                    slot = schedule[child]
                    tail = max(tail, slot.end - slot.start + self.disjunctive_tail[child])
            if tail >= 0:
                self.disjunctive_tail[key] = tail
        by_end = sorted(wagons, key=lambda w: -schedule[w.completion].end)
        by_tardy = sorted(wagons, key=lambda w: -w.weight * max(0, schedule[w.completion].end - w.due))
        self.span_witnesses = [(schedule[w.completion].end, witnesses[w.completion]) for w in by_end[:3]]
        self.tardy_witnesses = [(w, schedule[w.completion].end, witnesses[w.completion]) for w in by_tardy[:3]]
        self.min_finish = {w: self.earliest[w.completion] + shop.duration[w.completion] for w in wagons}
        self.min_span = max(self.min_finish.values())
        self.min_tardy = sum(w.weight * max(0, end - w.due) for w, end in self.min_finish.items())
        queue = list(dict.fromkeys([by_end[0].completion, *(w.completion for w in by_tardy[:3])]))
        self.critical = set(queue)
        for key in queue:
            for parent in binding[key]:
                if parent not in self.critical:
                    self.critical.add(parent)
                    queue.append(parent)
        blocks = set()
        for key in queue:
            for peer in (self.previous[key], self.next[key]):
                if peer is not None:
                    blocks.add(peer)
        # Arrival and pickup operations, and the adjacent bay/vehicle tasks
        # that can advance them, may lie outside the binding critical paths.
        transport = {k for k in self.critical | blocks if k in shop.eligible}
        coupled = {neighbor for k in transport for neighbor in
                   (*shop.jobs[k].predecessors, *shop.children[k], self.previous[k], self.next[k]) if neighbor}
        self.focus = self.critical | blocks | coupled

    def travel(self, key, unit, parent):
        if unit not in self.homes:
            return 0
        loc = self.shop.jobs[parent].dropoff if parent else self.homes[unit]
        return self.shop.empty[key, unit, loc]

    def edits(self, move):
        """Changed incoming arcs only, including both sides of a swap."""
        key, unit, before = move.key, move.unit, move.before
        old_unit = self.schedule[key].unit
        if move.swap:
            other = before
            mapping = {key: other, other: key}
            affected = (key, other, self.next[key], self.next[other])
            return {mapping.get(k, k): (self.schedule[k].unit, mapping.get(self.previous[k], self.previous[k]))
                    for k in affected if k is not None}
        left, right = self.previous[key], self.next[key]
        if unit == old_unit and before in (key, right):
            return {}
        target_left = self.previous[before] if before else self.ends.get(unit)
        result = {key: (unit, target_left)}
        if right is not None:
            result[right] = (old_unit, left)
        if before is not None:
            result[before] = (unit, key)
        return result

    def lower_bound(self, edits):
        """Constant-size bound using preserved paths, new arcs, and exact empty cost."""
        touched = 0
        for key in edits:
            touched |= self.bits[key]
        span = max((end for end, mask in self.span_witnesses if not mask & touched), default=self.min_span)
        span = max(span, self.min_span)
        tardiness = self.min_tardy
        finish = {w: end for w, end, mask in self.tardy_witnesses if not mask & touched}
        deadhead = self.deadhead
        for key, (unit, parent) in edits.items():
            if key in self.lags.get(parent, ()):
                return float('inf')
            travel = self.travel(key, unit, parent)
            deadhead += travel - self.ingress[key]
            earliest = self.earliest[key]
            if parent:
                parent_unit = edits[parent][0] if parent in edits else self.schedule[parent].unit
                length = self.shop.loaded.get((parent, parent_unit), self.shop.duration[parent])
                earliest = max(earliest, self.earliest[parent] + length + travel)
            else:
                earliest = max(earliest, travel)
            if key in self.ancestors:
                end = earliest + self.shop.loaded.get((key, unit), self.shop.duration[key]) + self.tail[key]
                w = self.shop.instance.wagons[self.shop.jobs[key].wagon]
                span = max(span, end)
                finish[w] = max(finish.get(w, 0), end)
        for w, end in finish.items():
            tardiness += w.weight * max(0, end - max(w.due, self.min_finish[w]))
        a, b, c = self.shop.instance.weights
        return a * span + b * tardiness + c * deadhead

    def apply(self, move):
        key, unit, anchor = move.key, move.unit, move.before
        old_unit = self.schedule[key].unit
        trial = self.orders.copy()
        trial[old_unit] = source = self.orders[old_unit].copy()
        if move.swap:
            if unit != old_unit:
                trial[unit] = self.orders[unit].copy()
            source[self.index[key]], trial[unit][self.index[anchor]] = anchor, key
        else:
            source.pop(self.index[key])
            if unit != old_unit:
                trial[unit] = self.orders.get(unit, []).copy()
            target = trial[unit]
            if anchor is None:
                target.append(key)
            else:
                index = self.index[anchor] - int(unit == old_unit and self.index[key] < self.index[anchor])
                target.insert(index, key)
        return trial

    def moves(self, rng, interior=None, radius=1):
        focus = self.focus if interior is None else (self.focus & interior) or interior
        keys = sorted(focus, key=lambda k: (k not in self.critical, self.schedule[k].start, k))
        # Shuffle within priority tiers, so the width of the search does not
        # deterministically favor the first wagons as W increases.
        rng.shuffle(keys)
        keys.sort(key=lambda k: k not in self.critical)
        for key in keys:
            slot = self.schedule[key]
            options = self.shop.eligible.get(key, self.shop.units.get(key, ()))
            for unit in options:
                queue = self.orders.get(unit, ())
                i = bisect_left(self.times.get(unit, ()), slot.start)
                indexes = dict.fromkeys((i - 1, i + 1, i - radius - 1, i + radius + 1, i))
                for at in indexes:
                    if 0 <= at <= len(queue):
                        other = queue[at] if at < len(queue) else None
                        if other != key:
                            yield _Move(key, unit, other)
                    if 0 <= at < len(queue):
                        other = queue[at]
                        if other != key and slot.unit in self.shop.eligible.get(other, self.shop.units.get(other, ())):
                            yield _Move(key, unit, other, True)


def _structure(shop):
    return (*_earliest_and_wagon_tails(shop), _precedence_lags(shop))


def _local_step(graph, evaluator, rng, deadline, *, limit, threshold=float('inf'), tabu=None, aspiration=0,
                interior=None, radius=1):
    best, value, best_edits = None, threshold, None
    screened = 0
    for i, move in enumerate(graph.moves(rng, interior, radius)):
        if i >= limit or perf_counter() >= deadline:
            break
        edits = graph.edits(move)
        if not edits:
            continue
        bound = graph.lower_bound(edits)
        forbidden = tabu is not None and any((k, unit, parent) in tabu for k, (unit, parent) in edits.items())
        if bound >= value or (forbidden and bound >= aspiration):
            screened += 1
            continue
        candidate = evaluator.evaluate(graph.apply(move), {}, True)
        if candidate is None:
            continue
        score = objective(graph.shop, candidate)
        if score < value and (not forbidden or score < aspiration):
            best, value, best_edits = candidate, score, edits
    return best, value, best_edits, screened


def _seed_schedules(shop):
    return [shop.build(mode) for mode in ('coupled', 'edd', 'fifo', 'cr')]


def _tabu(shop, evaluator, initial, deadline, rng, structure, *, max_steps=None, diversify=False):
    incumbent = current = initial
    best = objective(shop, initial)
    tabu = {}
    steps = stagnation = restarts = screened = 0
    while perf_counter() + .006 < deadline and (max_steps is None or steps < max_steps):
        graph = _CriticalGraph(shop, current, structure)
        choices = {arc for arc, expiry in tabu.items() if expiry > steps}
        candidate, score, edits, rejected = _local_step(
            graph, evaluator, rng, deadline - .004, limit=112, tabu=choices,
            aspiration=best, radius=1 + min(3, stagnation // 4),
        )
        screened += rejected
        steps += 1
        stagnation += 1
        if candidate is not None:
            current = candidate
            tenure = min(15, 7 + stagnation // 3 + rng.randrange(3))
            tabu.update({(key, graph.schedule[key].unit, graph.previous[key]): steps + tenure
                         for key in edits})
            if score < best:
                incumbent, best, stagnation = candidate, score, 0
        if candidate is None or stagnation >= 16:
            if not diversify or perf_counter() + .10 >= deadline:
                break
            keys = rng.sample(tuple(shop.jobs), min(22, len(shop.jobs)))
            current = shop.build('coupled', biases={k: rng.randint(-32, 32) for k in keys},
                                 preferred={k: rng.choice(shop.eligible[k]) for k in keys if k in shop.eligible})
            value = objective(shop, current)
            if value < best:
                incumbent, best = current, value
            tabu.clear()
            stagnation = 0
            restarts += 1
    return incumbent, dict(tabu_steps=steps, restarts=restarts, screened_moves=screened)


def TS_BDY23(shop: Shop, deadline: float) -> tuple[dict[str, Slot], dict]:
    """Berterottière, Dauzère-Pérès and Yugma's FJSPT neighborhood on the joint shop."""
    rng = Random(f'TS_BDY23/{shop.instance.seed}')
    evaluator = SequenceInsertionV280(shop)
    initial = min(_seed_schedules(shop), key=lambda schedule: objective(shop, schedule))
    result, metrics = _tabu(shop, evaluator, initial, deadline, rng, _structure(shop), diversify=True)
    return result, dict(**metrics, sequence_evaluations=evaluator.calls)


@dataclass(frozen=True)
class _Chromosome:
    os: tuple[int, ...]
    ms: tuple[int, ...]
    agv: tuple[int, ...]


class _GeneticShop:
    def __init__(self, shop, evaluator, rng):
        self.shop, self.evaluator, self.rng = shop, evaluator, rng
        self.keys = tuple(shop.jobs)
        self.index = {key: i for i, key in enumerate(self.keys)}
        self.wagons = [shop.jobs[k].wagon for k in self.keys]
        self.children = [tuple(self.index[j] for j in shop.children[k]) for k in self.keys]
        self.indegree = [len(shop.jobs[k].predecessors) for k in self.keys]
        self.bays = [(i, shop.units[k]) for i, k in enumerate(self.keys) if k in shop.units]
        self.vehicles = [(i, shop.eligible[k]) for i, k in enumerate(self.keys) if k in shop.eligible]
        self.flex_ms = [i for i, (_, opts) in enumerate(self.bays) if len(opts) > 1]
        self.flex_agv = [i for i, (_, opts) in enumerate(self.vehicles) if len(opts) > 1]

    def topo(self, priority):
        ranks = [0] * len(priority)
        for rank, i in enumerate(priority):
            ranks[i] = rank
        remaining = self.indegree.copy()
        ready = [(ranks[i], i) for i, n in enumerate(remaining) if not n]
        heapify(ready)
        order = []
        while ready:
            _, i = heappop(ready)
            order.append(i)
            for j in self.children[i]:
                remaining[j] -= 1
                if not remaining[j]:
                    heappush(ready, (ranks[j], j))
        return tuple(order)

    def encode(self, schedule):
        return _Chromosome(
            tuple(sorted(range(len(self.keys)), key=lambda i: (schedule[self.keys[i]].start, i))),
            tuple(opts.index(schedule[self.keys[i]].unit) for i, opts in self.bays),
            tuple(opts.index(schedule[self.keys[i]].unit) for i, opts in self.vehicles),
        )

    def decode(self, genes):
        unit = dict((i, opts[choice]) for (i, opts), choice in zip(self.bays, genes.ms))
        unit.update((i, opts[choice]) for (i, opts), choice in zip(self.vehicles, genes.agv))
        order = defaultdict(list)
        for i in genes.os:
            order[unit[i]].append(self.keys[i])
        schedule = self.evaluator.evaluate(order, {}, True)
        if schedule is None:
            raise ValueError('Topological chromosome must decode to an acyclic schedule')
        return objective(self.shop, schedule), schedule

    def random(self):
        order = self.rng.sample(range(len(self.keys)), len(self.keys))
        return _Chromosome(self.topo(order), tuple(self.rng.randrange(len(opts)) for _, opts in self.bays),
                           tuple(self.rng.randrange(len(opts)) for _, opts in self.vehicles))

    def pox(self, first, second, *, by_wagon):
        count = len(self.shop.instance.wagons) if by_wagon else len(self.keys)
        selected = set(self.rng.sample(range(count), self.rng.randint(1, max(1, count - 1))))
        keep = {i for i in range(len(self.keys)) if (self.wagons[i] if by_wagon else i) in selected}
        fill = (i for i in second.os if i not in keep)
        order = [i if i in keep else next(fill) for i in first.os]
        ms = tuple(x if i in keep else y for (i, _), x, y in zip(self.bays, first.ms, second.ms))
        agv = tuple(x if i in keep else y for (i, _), x, y in zip(self.vehicles, first.agv, second.agv))
        return _Chromosome(self.topo(order), ms, agv)

    def mutate(self, genes):
        order, ms, agv = list(genes.os), list(genes.ms), list(genes.agv)
        if len(order) > 1:
            i, j = self.rng.sample(range(len(order)), 2)
            order[i], order[j] = order[j], order[i]
        if self.flex_ms:
            i = self.rng.choice(self.flex_ms)
            ms[i] = self.rng.randrange(len(self.bays[i][1]))
        if self.flex_agv:
            i = self.rng.choice(self.flex_agv)
            agv[i] = self.rng.randrange(len(self.vehicles[i][1]))
        return _Chromosome(self.topo(order), tuple(ms), tuple(agv))


def _genetic(shop, deadline, *, spga):
    rng = Random(f'{"SPGA_JL26" if spga else "HGTS_XLG23"}/{shop.instance.seed}')
    evaluator = SequenceInsertionV280(shop)
    problem = _GeneticShop(shop, evaluator, rng)
    initial = _seed_schedules(shop)
    cfg = SPGAConfig()
    size = cfg.pop_size if spga else 32
    life_max = max(1, round(cfg.alpha * cfg.max_iters))
    life = lambda: rng.randint(1, life_max) if spga else 1
    population = [(objective(shop, schedule), problem.encode(schedule), schedule, life()) for schedule in initial]
    best = min(population, key=lambda individual: individual[0])
    structure = _structure(shop) if not spga else None
    generations = renewals = intensifications = 0
    while perf_counter() + .008 < deadline:
        while len(population) < size and perf_counter() + .008 < deadline:
            if generations == 0 and len(population) % 3:
                genes = problem.mutate(rng.choice(population[:len(initial)])[1])
            else:
                genes = problem.random()
            score, plan = problem.decode(genes)
            population.append((score, genes, plan, life()))
            renewals += int(generations > 0)
        population.sort(key=lambda item: item[0])
        if population[0][0] < best[0]:
            best = population[0]
        if spga:
            vectors = np.asarray([g.os + g.ms + g.agv for _, g, _, _ in population], dtype=float)
            matches = SPGASolver._cosine_sim_matrix(vectors)
            np.fill_diagonal(matches, np.inf)
            mating = [(population[i], population[j]) for i, j in
                      enumerate(matches[:len(population) // 2].argmin(axis=1))]
        else:
            def tournament():
                return min(rng.sample(population, min(3, len(population))), key=lambda item: item[0])

            mating = [(tournament(), tournament()) for _ in range(size // 2)]
        children = []
        for mother, father in mating:
            if perf_counter() + .008 >= deadline:
                break
            genes = mother[1]
            if rng.random() < cfg.p_cross:
                genes = problem.pox(genes, father[1], by_wagon=not spga)
            if rng.random() < (cfg.p_mut if spga else .32):
                genes = problem.mutate(genes)
            score, plan = problem.decode(genes)
            children.append((score, genes, plan, life()))
        if not spga and children and perf_counter() + .05 < deadline:
            score, genes, plan, _ = min(children, key=lambda item: item[0])
            improved, _ = _tabu(shop, evaluator, plan, min(deadline - .008, perf_counter() + .16),
                                rng, structure, max_steps=3)
            children.append((objective(shop, improved), problem.encode(improved), improved, 1))
            intensifications += 1
        combined = [(score, genes, plan, remaining - int(spga)) for score, genes, plan, remaining in population]
        combined.extend(children)
        combined.sort(key=lambda item: item[0])
        if combined[0][0] < best[0]:
            best = combined[0]
        population, seen = [], set()
        for i, (score, genes, plan, remaining) in enumerate(combined):
            if (i and remaining <= 0) or genes in seen:
                continue
            seen.add(genes)
            population.append((score, genes, plan, max(1, remaining)))
            if len(population) >= size:
                break
        generations += 1
    return best[2], dict(generations=generations, renewals=renewals, tabu_intensifications=intensifications,
                         sequence_evaluations=evaluator.calls)


def HGTS_XLG23(shop: Shop, deadline: float) -> tuple[dict[str, Slot], dict]:
    """Xie, Li, Gao and Gui-inspired HGTS on the shared DAG and objective."""
    return _genetic(shop, deadline, spga=False)


def SPGA_JL26(shop: Shop, deadline: float) -> tuple[dict[str, Slot], dict]:
    """Single-worker Jia Li et al. SPGA with synchronized OS/MS/AS genes."""
    return _genetic(shop, deadline, spga=True)


def _rins_disagreements(elites, graph):
    disagreements = set()
    for _, _, plan in elites:
        for unit, queue in sequences(plan).items():
            for parent, key in zip([None, *queue], queue):
                if unit != graph.schedule[key].unit or parent != graph.previous[key]:
                    disagreements.add(key)
                    if parent:
                        disagreements.add(parent)
                    if graph.previous[key]:
                        disagreements.add(graph.previous[key])
    return disagreements


def _wagon_queue_step(shop, graph, evaluator, rng, deadline, value, selected):
    """Reinsert a wagon across all its resource queues in one acyclic move."""
    wagons = shop.instance.wagons
    scores = [graph.schedule[w.completion].end for w in wagons]
    priority = sorted(range(len(wagons)), key=lambda i: (
        -wagons[i].weight * max(0, scores[i] - wagons[i].due), -scores[i], i))
    if selected:
        selected_wagons = sorted({shop.jobs[k].wagon for k in selected})
        priority = list(dict.fromkeys([*priority[:4], *selected_wagons, *priority[4:]]))
    cross_wagon = any(task.wagon != shop.jobs[parent].wagon
                      for task in shop.jobs.values() for parent in task.predecessors)
    if cross_wagon:
        return None, value
    moves = [(wagon, shift) for wagon in priority[:5] for shift in (-45, -23, -11, 12, 29)]
    rng.shuffle(moves)
    best = None
    for wagon, shift in moves:
        if perf_counter() + .008 >= deadline:
            break
        order = graph.orders.copy()
        for unit, queue in graph.orders.items():
            order[unit] = sorted(queue, key=lambda k: (
                graph.schedule[k].start + shift * (shop.jobs[k].wagon == wagon), graph.index[k]))
        if order == graph.orders:
            continue
        plan = evaluator.evaluate(order, {}, True)
        if plan is not None and (score := objective(shop, plan)) < value:
            best, value = plan, score
    return best, value


def CRC_LNS_v3(shop: Shop, deadline: float, lower_bound: int = 0) -> tuple[dict[str, Slot], dict]:
    started = perf_counter()
    budget = max(0, deadline - started)
    width = len(shop.instance.wagons)
    rng = Random(f'CRC_LNS_v3/{shop.instance.seed}')
    evaluator = SequenceInsertionV280(shop)
    structure = _structure(shop)
    elites = []

    def keep(schedule, value):
        signature = tuple((unit, tuple(keys)) for unit, keys in sorted(sequences(schedule).items()))
        if any(signature == known for _, known, _ in elites):
            return
        if len(elites) >= 5 and value >= elites[-1][0]:
            return
        audit = verify_joint_schedule(shop.instance, schedule)
        if not audit['valid'] or audit['objective'] != value:
            raise ValueError(audit)
        elites.append((value, signature, schedule))
        elites.sort(key=lambda item: item[0])
        del elites[5:]

    warm, warm_value, *_, warm_iterations = _deadline_warm_start(shop, started + min(4.2, .28 * budget))
    keep(warm, warm_value)
    if perf_counter() + .12 < deadline:
        for initial in _seed_schedules(shop):
            keep(initial, objective(shop, initial))
    current, value = warm, warm_value
    operators = ('D1_CriticalCone', 'D2_TardyWagonCluster', 'D3_BottleneckWindow', 'D4_AGVDeadheadChain')
    weights, uses, wins = [1.0] * len(operators), [0] * len(operators), [0] * len(operators)
    steps = repairs = rins_repairs = improvements = stagnation = screened = 0
    max_repair = 0.0
    previous_repair = started
    while (now := perf_counter()) + .018 < deadline:
        op = rng.choices(range(len(operators)), weights)[0]
        uses[op] += 1
        graph = _CriticalGraph(shop, current, structure)
        radius = 1 + min(3, stagnation // 3)
        if steps % 3:
            selected = _destroy_cone(shop, current, operators[op], radius, steps, rng)
        else:
            selected = None
        before = elites[0][0]
        candidate, score, _, rejected = _local_step(
            graph, evaluator, rng, deadline - .012, limit=155 if selected is None else 92,
            threshold=value, interior=selected, radius=radius,
        )
        screened += rejected
        if candidate is not None:
            current, value = candidate, score
            keep(current, value)
        if steps % 2 == 0 and perf_counter() + .055 < deadline:
            if candidate is not None:
                graph = _CriticalGraph(shop, current, structure)
            candidate, score = _wagon_queue_step(shop, graph, evaluator, rng,
                                                min(deadline - .024, perf_counter() + .055), value, selected)
            if candidate is not None:
                current, value = candidate, score
                keep(current, value)
        elapsed = perf_counter() - previous_repair
        if elapsed >= (.62 if width <= 8 else .90) and perf_counter() + .14 < deadline:
            anchor = elites[0][2]
            graph = _CriticalGraph(shop, anchor, structure)
            cone = _destroy_cone(shop, anchor, operators[op], 1, steps, rng)
            disagreement = _rins_disagreements(elites, graph)
            use_rins = len(elites) > 1 and bool(disagreement) and repairs % 2 == 1
            # RINS releases only disagreement tasks, ranked by the causal cone.
            # Fixing the exterior preserves its assignments and relative orders.
            options = disagreement if use_rins else cone
            focus = sorted(options, key=lambda k: (
                k not in cone, k not in graph.critical, -graph.disjunctive_tail.get(k, 0), anchor[k].start, k))
            limit = 42 if width <= 6 else 34 if width <= 15 else 25
            interior = set(focus[:limit])
            if width <= 4 and repairs % 5 == 0:
                interior = set(shop.jobs)
                use_rins = False
            fixed = {k: slot for k, slot in anchor.items() if k not in interior}
            cp_start = perf_counter()
            candidate, _, _ = _cp_search(shop, anchor, lower_bound,
                                         min(deadline - .014, cp_start + min(1.43, .22 * budget)),
                                         fixed=fixed, strict=True, structure=structure)
            max_repair = max(max_repair, perf_counter() - cp_start)
            repairs += 1
            rins_repairs += int(use_rins)
            previous_repair = perf_counter()
            if candidate is not anchor:
                # Left-shift the decoded disjunctive graph so binding paths have
                # no idle time that came solely from the previous fixed exterior.
                candidate = evaluator.evaluate(sequences(candidate), {}, True) or candidate
                current, value = candidate, objective(shop, candidate)
                keep(current, value)
        if elites[0][0] < before:
            wins[op] += 1
            weights[op] = min(6.0, .85 * weights[op] + .45)
            stagnation = 0
            improvements += 1
        else:
            weights[op] = max(.25, .94 * weights[op])
            stagnation += 1
        if stagnation >= 4 and perf_counter() + .12 < deadline:
            if stagnation % 4 == 0:
                # Diversification permits a non-improving disjunctive move, so
                # the next descent can traverse a different block order.
                current = elites[rng.randrange(len(elites))][2]
                step_graph = _CriticalGraph(shop, current, structure)
                candidate, score, _, rejected = _local_step(
                    step_graph, evaluator, rng, deadline - .015, limit=50, radius=radius,
                    threshold=elites[0][0] * 1.06 + 1,
                )
                screened += rejected
                if candidate is not None:
                    current, value = candidate, score
                    keep(current, value)
                else:
                    value = objective(shop, current)
            if stagnation % 13 == 0:
                interior = sorted(_destroy_cone(shop, current, operators[op], 1, steps, rng))
                biases = {k: rng.randint(-28, 22) for k in rng.sample(interior, min(12, len(interior)))}
                current = shop.build('coupled', biases=biases)
                value = objective(shop, current)
                keep(current, value)
        steps += 1
    return elites[0][2], dict(steps=steps, improvements=improvements, cp_repairs=repairs,
                              rins_repairs=rins_repairs, max_repair_elapsed_s=max_repair,
                              elite_count=len(elites), screened_moves=screened,
                              sequence_evaluations=evaluator.calls, warm_start_iterations=warm_iterations,
                              operator_uses=dict(zip(operators, uses)), operator_wins=dict(zip(operators, wins)))
