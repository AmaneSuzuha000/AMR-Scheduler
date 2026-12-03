"""Exact integer audit of additive piecewise-constant fields on a finite time grid."""

from collections import Counter
from heapq import heappop, heappush
import random

INF = 10**12


def instance(rng, kind):
    horizon, vertices = rng.randrange(8, 19), rng.randrange(4, 9)
    free = [[True] * (horizon + 1) for _ in range(vertices)]
    wait = [[rng.randrange(5) for _ in range(horizon)] for _ in free]
    for v in range(1, vertices - 1):
        for t in range(2, horizon):
            free[v][t] = rng.random() >= 0.17
    edges = [[] for _ in free]
    for u in range(vertices - 1):
        for v in range(1, vertices):
            if u == v or (v != u + 1 and rng.random() > 0.43):
                continue
            duration = rng.randrange(1, 4)
            motion = rng.randrange(1, 6)
            if kind == 'decay':
                slot = sorted((rng.randrange(14) for _ in range(horizon)), reverse=True)
                execution = sorted((rng.randrange(12) for _ in range(horizon)), reverse=True)
            else:
                slot = [rng.randrange(12) for _ in range(horizon)]
                execution = [rng.randrange(9) for _ in range(horizon)]
            allowed = [rng.random() >= 0.13 for _ in range(horizon)]
            edges[u].append((v, duration, motion, slot, execution, allowed))
    return horizon, free, wait, edges


def witness(expensive=8, terminal=3, cheap=0):
    # The same s-v edge is cheap after the first slot; v-g opens late.
    horizon = terminal + 1
    free = [[True] * (horizon + 1) for _ in range(3)]
    wait = [[1] * horizon for _ in free]
    clear = [0] * horizon
    anytime = [True] * horizon
    late = [False] * terminal + [True]
    edges = [
        [(1, 1, 1, [expensive] + [cheap] * terminal, clear, anytime)],
        [(2, 1, 1, clear, clear, late)],
        [],
    ]
    return horizon, free, wait, edges


def exact_dp(problem):
    horizon, free, wait, edges = problem
    costs = [[INF] * len(free) for _ in range(horizon + 1)]
    costs[0][0] = 0
    for t in range(horizon):
        for u, base in enumerate(costs[t]):
            if base == INF:
                continue
            if free[u][t + 1]:
                costs[t + 1][u] = min(costs[t + 1][u], base + wait[u][t])
            for v, duration, motion, slot, execution, allowed in edges[u]:
                arrival = t + duration
                if arrival <= horizon and allowed[t] and free[v][arrival]:
                    cost = base + motion + sum(slot[t:arrival]) + sum(execution[t:arrival])
                    costs[arrival][v] = min(costs[arrival][v], cost)
    return min(row[-1] for row in costs)


def prefix(row):
    values = [0]
    for value in row:
        values.append(values[-1] + value)
    return values


def optimal_suffix(problem):
    horizon, free, wait, edges = problem
    finish = [[INF] * len(free) for _ in range(horizon + 1)]
    for t in range(horizon, -1, -1):
        finish[t][-1] = 0
        for u in range(len(free) - 1):
            if not free[u][t] or t == horizon:
                continue
            best = wait[u][t] + finish[t + 1][u] if free[u][t + 1] else INF
            for v, dt, motion, slot, execution, allowed in edges[u]:
                arrival = t + dt
                if arrival <= horizon and allowed[t] and free[v][arrival]:
                    cost = motion + sum(slot[t:arrival]) + sum(execution[t:arrival])
                    best = min(best, cost + finish[arrival][v])
            finish[t][u] = min(best, INF)
    return finish


def interval_search(problem, rule, finish):
    horizon, free, wait, graph = problem
    goal = len(free) - 1
    bounds = [[-1] * (horizon + 1) for _ in free]
    for v, row in enumerate(free):
        for t in range(horizon, -1, -1):
            if row[t]:
                bounds[v][t] = max(t, bounds[v][t + 1] if t < horizon else t)
    waiting = [prefix(row) for row in wait]
    rates = [max(row) for row in wait]
    edges = [[(v, dt, m, prefix([a + b for a, b in zip(s, e)]), a)
              for v, dt, m, s, e, a in row] for row in graph]
    labels, queue = {}, []
    checks = prunes = unsafe = 0

    def dominates(v, first, second):
        nonlocal checks, unsafe
        checks += 1
        t1, g1 = first
        t2, g2 = second
        if t1 > t2:
            return False
        bridge = waiting[v][t2] - waiting[v][t1]
        if rule == 'naive':
            accepted = t1 < t2 or g1 <= g2
        else:
            accepted = g1 + (rates[v] * (t2 - t1) if rule == 'bound' else bridge) <= g2
        if accepted:
            a = min(INF, g1 + finish[t1][v])
            b = min(INF, g2 + finish[t2][v])
            unsafe += a > b
        return accepted

    def insert(v, t, g):
        nonlocal prunes
        key = (v, bounds[v][t])
        front = labels.setdefault(key, set())
        if any(dominates(v, old, (t, g)) for old in front):
            prunes += 1
            return
        obsolete = {old for old in front if dominates(v, (t, g), old)}
        prunes += len(obsolete)
        front.difference_update(obsolete)
        front.add((t, g))
        heappush(queue, (t if rule == 'naive' else g, g, t, v))

    insert(0, 0, 0)
    best = INF
    while queue:
        _, g, t, u = heappop(queue)
        end = bounds[u][t]
        if (t, g) not in labels[u, end]:
            continue
        if u == goal:
            best = min(best, g)
            continue
        for v, length, motion, field, allowed in edges[u]:
            for depart in range(t, min(end, horizon - length) + 1):
                arrival = depart + length
                if allowed[depart] and free[v][arrival]:
                    cost = g + waiting[u][depart] - waiting[u][t]
                    insert(v, arrival, cost + motion + field[arrival] - field[depart])
    return best, checks, prunes, unsafe


def run_audit():
    rng = random.Random(256021)
    cases = [('explicit', witness())]
    cases += [('worst_case', witness(rng.randrange(8, 40), rng.randrange(3, 11), rng.randrange(3)))
              for _ in range(600)]
    cases += [(kind, instance(rng, kind)) for kind in ('decay', 'nonmonotone') for _ in range(1200)]
    summary = {}
    example_finish = optimal_suffix(cases[0][1])
    example = {rule: interval_search(cases[0][1], rule, example_finish)[0]
               for rule in ('exact', 'bound', 'naive')}
    assert exact_dp(cases[0][1]) == example['exact'] == example['bound'] == 4
    assert example['naive'] == 12
    for kind, problem in cases:
        counts = summary.setdefault(kind, Counter())
        expected = exact_dp(problem)
        finish = optimal_suffix(problem)
        assert expected == finish[0][0]
        counts['cases'] += 1
        counts['feasible'] += expected != INF
        for rule in ('exact', 'bound', 'naive'):
            found, checks, prunes, unsafe = interval_search(problem, rule, finish)
            assert found >= expected
            if rule != 'naive':
                assert unsafe == 0
            counts[rule + '_unsafe_prunes'] += unsafe
            counts[rule + '_checks'] += checks
            counts[rule + '_prunes'] += prunes
            counts[rule + '_violations'] += found != expected
            counts[rule + '_lost_feasible'] += found == INF and expected != INF
        assert counts['exact_violations'] == counts['bound_violations'] == 0, counts
    totals = sum(summary.values(), Counter())
    return {'groups': summary, 'totals': totals, 'witness': {'dp': 4, **example},
            'naive_case_failure_rate': totals['naive_violations'] / totals['cases']}
