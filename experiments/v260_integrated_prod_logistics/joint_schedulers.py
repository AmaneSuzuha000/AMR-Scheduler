"""Constructive OR policies and bounded deterministic neighborhood improvement."""
from collections import defaultdict
from random import Random

from .exact_joint_cpsat import Slot, compatible, empty_time, loaded_time, verify_joint_schedule

NAMES = ('B0_FIFO_NearestAGV', 'B1_EDD_UrgencyDispatch', 'B2_CR_BottleneckAware',
         'B3_TwoStage_IteratedDecomp', 'B4_Coupled_PriorityLocalSearch')


class Shop:
    def __init__(self, instance):
        self.instance = instance
        self.jobs = {t.id: t for t in instance.tasks}
        self.children = defaultdict(list)
        self.eligible, self.loaded, self.empty, self.units, self.duration = {}, {}, {}, {}, {}
        for t in instance.tasks:
            for p in t.predecessors:
                self.children[p].append(t.id)
            if t.resource == 'AGV':
                choices = [v for v in instance.vehicles if compatible(t, v)]
                self.eligible[t.id] = tuple(v.id for v in choices)
                for v in choices:
                    self.loaded[t.id, v.id] = loaded_time(instance, v, t)
                    for p in instance.points:
                        self.empty[t.id, v.id, p] = empty_time(instance, v, p, t.pickup)
                self.duration[t.id] = min(self.loaded[t.id, v.id] for v in choices)
            else:
                self.units[t.id] = tuple(f'{t.resource}:{i}' for i in range(1, instance.bays[t.resource] + 1))
                self.duration[t.id] = t.duration
        self.path = {}
        for t in reversed(instance.tasks):
            self.path[t.id] = self.duration[t.id] + max((self.path[c] for c in self.children[t.id]), default=0)

    def build(self, mode, *, feedback=None, biases=None, preferred=None, shadow=False):
        """Serial schedule generation: always commit one ready operation to a feasible slot.

        Machine and vehicle calendars advance independently. Ready means all predecessor
        slots are known, not necessarily already elapsed. Shadow mode relaxes AGV contention
        to establish the production plan used by the decomposition.
        """
        feedback, biases, preferred = feedback or {}, biases or {}, preferred or {}
        wagons = self.instance.wagons
        free = {unit: 0 for options in self.units.values() for unit in options}
        free.update({v.id: 0 for v in self.instance.vehicles})
        location = {v.id: v.home for v in self.instance.vehicles}
        unmet = {k: len(t.predecessors) for k, t in self.jobs.items()}
        ready_at = {k: wagons[t.wagon].release for k, t in self.jobs.items()}
        ready = [k for k in self.jobs if not unmet[k]]
        unscheduled = set(self.jobs)
        schedule = {}
        while ready:
            pressure = defaultdict(float)
            if mode in ('cr', 'coupled'):
                for key in unscheduled:
                    task = self.jobs[key]
                    if task.resource != 'AGV':
                        pressure[task.resource] += task.duration / self.instance.bays[task.resource]
            candidates = []
            for key in ready:
                t = self.jobs[key]
                w = wagons[t.wagon]
                at = ready_at[key]
                path = self.path[key]
                if t.resource == 'AGV':
                    pairs = []
                    for v in self.eligible[key]:
                        travel = 0 if shadow else self.empty[key, v, location[v]]
                        s = at if shadow else max(at, free[v] + travel)
                        e = s + self.loaded[key, v]
                        scarcity = sum(v in self.eligible.get(k, ()) and len(self.eligible[k]) == 1
                                       for k in ready if k != key)
                        if mode == 'fifo':
                            score = (travel, e)
                        else:
                            slack = w.due - (e + path - self.duration[key])
                            score = (e + .35 * travel + (.9 * scarcity if mode in ('cr', 'coupled') else 0)
                                     + .25 * max(0, -slack) + (0 if preferred.get(key) in (None, v) else 8),)
                        pairs.append((score, v, s, e))
                    # FIFO uses nearest among vehicles available by earliest ready service;
                    # it does not queue for a nearer busy vehicle if another can start first.
                    if mode == 'fifo':
                        _, unit, start, end = min(pairs, key=lambda x: (x[2], x[0], x[1]))
                    else:
                        _, unit, start, end = min(pairs)
                else:
                    unit = min(self.units[key], key=lambda u: (free[u], u))
                    start = max(at, free[unit])
                    end = start + t.duration
                if mode == 'fifo':
                    priority = (start, at)
                elif mode == 'edd':
                    priority = (start // 8, w.due - .4 * path, start)
                elif mode == 'decomp':
                    priority = (start // 12, feedback.get(key, at), start)
                elif mode == 'cr':
                    capacity_slack = w.due - start - path - .35 * pressure[t.resource]
                    priority = (start // 9, capacity_slack / max(1, path), -w.weight, start)
                else:
                    tail = path - self.duration[key]
                    projected_finish = end + tail
                    slack = w.due - projected_finish - .24 * pressure[t.resource]
                    priority = (start + .15 * slack / w.weight - .19 * tail - 1.6 * w.weight
                                + biases.get(key, 0), end)
                candidates.append((priority, key, unit, start, end))
            _, key, unit, start, end = min(candidates)
            t = self.jobs[key]
            schedule[key] = Slot(start, end, unit)
            if not (shadow and t.resource == 'AGV'):
                free[unit] = end
                if t.resource == 'AGV':
                    location[unit] = t.dropoff
            ready.remove(key)
            unscheduled.remove(key)
            for child in self.children[key]:
                ready_at[child] = max(ready_at[child], end)
                unmet[child] -= 1
                if not unmet[child]:
                    ready.append(child)
        assert len(schedule) == len(self.jobs)
        return schedule

    def objective(self, schedule):
        audit = verify_joint_schedule(self.instance, schedule)
        if not audit['valid']:
            raise AssertionError(audit['errors'])
        return audit['objective']


def two_stage(shop, iterations=12):
    plan = shop.build('coupled', shadow=True)
    target = {k: s.start for k, s in plan.items()}
    best, best_value = None, float('inf')
    for i in range(iterations):
        actual = shop.build('decomp', feedback=target)
        value = shop.objective(actual)
        if value < best_value:
            best, best_value = actual, value
        bias = {}
        for key, t in shop.jobs.items():
            route_lag = max((actual[p].end - plan[p].end for p in t.predecessors), default=0)
            slack = shop.instance.wagons[t.wagon].due - actual[key].start - shop.path[key]
            bias[key] = -min(22, max(0, route_lag) * (.21 + .045 * i) + max(0, -slack) * .12)
        plan = shop.build('coupled', biases=bias, shadow=True)
        target = {k: s.start + bias[k] for k, s in plan.items()}
    return best


def local_search(shop, warm_starts, iterations=180, *, checkpoint=None, strategy="b4", return_state=False):
    rng = Random(f'v260/b4/{shop.instance.seed}')
    if checkpoint is None:
        current = shop.build('coupled')
        best = min([current, *warm_starts], key=shop.objective)
        best_value, current_value = shop.objective(best), shop.objective(current)
        biases, preferred, offset = {}, {}, 0
    else:
        best, best_value, current, current_value, biases, preferred, state, offset = checkpoint
        rng.setstate(state)
        if strategy == 'hj':
            current, current_value = best, best_value
            biases, preferred = {}, {}
    keys = tuple(shop.jobs)
    moves = tuple(k for k, vs in shop.eligible.items() if len(vs) > 1)
    for i in range(offset, offset + iterations):
        bias, pref = dict(biases), dict(preferred)
        key = rng.choice(keys)
        if strategy == 'hj' and i % 4 != 0:
            # Reinsert a late wagon's join-critical tasks as a group. Keep a
            # single feasible reconstruction and verifier call per iteration.
            wagons = dict(enumerate(shop.instance.wagons))
            late = sorted(wagons, key=lambda wid: (
                -wagons[wid].weight * max(0, current[wagons[wid].completion].end - wagons[wid].due), wid))
            wid = rng.choice(late[:max(1, len(late) // 2)])
            chain = sorted((k for k in keys if shop.jobs[k].wagon == wid), key=lambda k: -shop.path[k])
            for k in chain[:rng.randint(2, min(8, len(chain)))]:
                bias[k] = bias.get(k, 0) - rng.choice((4, 10, 20))
                if k in moves and i % 3 == 0:
                    pref[k] = rng.choice(shop.eligible[k])
        elif i % 5 == 0 and moves:
            key = rng.choice(moves)
            pref[key] = rng.choice(shop.eligible[key])
        elif i % 3 == 0:
            # Swap priorities of nearby operations; they can change order only if both are ready.
            nearby = [k for k in keys if k != key and abs(current[k].start - current[key].start) <= 24]
            if nearby:
                other = rng.choice(nearby)
                step = rng.choice((-16, -9, 9, 16))
                bias[key], bias[other] = bias.get(key, 0) + step, bias.get(other, 0) - step
        else:
            # Reinsert one operation earlier/later in the priority list.
            bias[key] = bias.get(key, 0) + rng.choice((-25, -12, 12, 25))
        candidate = shop.build('coupled', biases=bias, preferred=pref)
        value = shop.objective(candidate)
        if value < best_value:
            best, best_value = candidate, value
        if value < current_value or (value == current_value and rng.random() < .2):
            current, current_value, biases, preferred = candidate, value, bias, pref
    if return_state:
        return best, best_value, current, current_value, biases, preferred, rng.getstate(), offset + iterations
    return best


EXACT_WARM_ITERATIONS = 180
EXACT_EXTENSION_ITERATIONS = 180


def HJ_CoOpt_Exact(shop, baselines, *, checkpoint=None, iterations=EXACT_EXTENSION_ITERATIONS):
    if checkpoint is None:
        checkpoint = local_search(shop, baselines, EXACT_WARM_ITERATIONS, return_state=True)
    return local_search(shop, (), iterations, checkpoint=checkpoint, strategy='hj')


def B4_BudgetMatched(shop, baselines, *, checkpoint=None, iterations=EXACT_EXTENSION_ITERATIONS):
    if checkpoint is None:
        checkpoint = local_search(shop, baselines, EXACT_WARM_ITERATIONS, return_state=True)
    return local_search(shop, (), iterations, checkpoint=checkpoint)


def solve_exact_comparators(instance):
    shop = Shop(instance)
    schedules = [shop.build(mode) for mode in ('fifo', 'edd', 'cr')]
    schedules.append(two_stage(shop))
    checkpoint = local_search(shop, schedules, EXACT_WARM_ITERATIONS, return_state=True)
    return {**dict(zip(NAMES, [*schedules, checkpoint[0]])),
            'B4_BudgetMatched': B4_BudgetMatched(shop, schedules, checkpoint=checkpoint),
            'HJ_CoOpt_Exact': HJ_CoOpt_Exact(shop, schedules, checkpoint=checkpoint)}


def solve_baselines(instance):
    shop = Shop(instance)
    schedules = [shop.build(mode) for mode in ('fifo', 'edd', 'cr')]
    schedules.append(two_stage(shop))
    schedules.append(local_search(shop, schedules))
    return dict(zip(NAMES, schedules))
