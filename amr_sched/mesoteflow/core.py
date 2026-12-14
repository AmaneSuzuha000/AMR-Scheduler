"""MesoTE-Flow dispatch, online forecasts and VDA Base/Horizon policy.

The simulator owns execution, telemetry delivery and hard admission. Dispatch takes
observed robot/task state and fixed claims, and returns a feasible matching plus
corridor preferences and nonnegative routing tolls. No workload generator is used.
"""
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from functools import lru_cache
import math
import time

import numpy as np
from scipy.optimize import linear_sum_assignment


@dataclass(frozen=True)
class Parameters:
    bucket_width: int = 3
    bucket_offsets: tuple = (0, 1)
    curvature: float = 3.0
    corridor_count: int = 2
    bypass_probes: int = 2
    bypass_extra_moves: int = 4
    bypass_overlap_max: float = 0.8
    bypass_overlap_early_stop: float = 0.5
    forecast: int = 22
    damping: float = 0.5
    passes: int = 2
    dropoff_load: float = 0.55
    flow_interval: int = 2
    docking_distance: int = 1
    route_window: int = 12
    route_gain: float = 0.45
    kappa_min: float = 12.0
    kappa_progress: float = 25.0
    nominal_service: float = 1.0
    service_window: int = 8
    service_min_samples: int = 4
    transit_window: int = 16
    discrete_transit_prior: float = 32.0
    physical_transit_prior_cells: int = 4
    physical_transit_prior_legs: int = 2
    physical_stretch_cap: float = 3.0
    density_weight: float = 1.8
    discrete_delay_cap: float = 0.35
    dropoff_density_discount: float = 0.6
    ack_window: int = 32
    ack_prior_samples: int = 4
    ack_prior_seconds: float = 1.0
    pitch: float = 1.5
    max_speed: float = 1.5
    acceleration: float = 1.0
    substep: float = 0.1
    base_span: int = 4
    max_base: int = 5
    fixed_base_extra: int = 1
    base_shadow_gain: float = 2.0
    horizon_claim_weight: float = 0.5
    slack_bias: float = -0.5
    slack_scale: float = 3.0
    urgency_weight: float = 55.0
    urgency_center: float = 2.5
    urgency_width: float = 5.0
    task_value: float = 150.0
    on_time_value: float = 210.0
    tardiness_weight: float = 0.5
    tardiness_cap: float = 30.0
    pickup_move_cost: float = 3.75
    dropoff_move_cost: float = 1.25
    epoch_budget_ms: float = 25.0
    discrete_assignment_reserve_ms: float = 5.0
    continuous_cutoff_ms: float = 15.0
    tree_cache: int = 4096
    path_cache: int = 24000
    footprint_cache: int = 20000
    comparison_tolerance: float = 1e-9
    audit_tolerance: float = 1e-7


P = Parameters()
FULL = 'MesoTE_Flow_Full'
NO_SHADOW = 'Drop_MesoShadowPrice'
NO_DISCRETE_ETA = 'Drop_CalibETA'
NO_DISCRETE_HYST = 'Drop_Hysteresis'
NO_BASE = 'Drop_AdaptiveBase'
NO_PHYS_HYST = 'Drop_CompositeHyst'
NO_KINEMATIC_ETA = 'Drop_KinematicETA'
NO_ROUTE_HYST = 'Drop_RouteHysteresis'
DISCRETE_POLICIES = (FULL, NO_DISCRETE_ETA, NO_SHADOW, NO_DISCRETE_HYST)
CONTINUOUS_POLICIES = (FULL, NO_SHADOW, NO_BASE, NO_PHYS_HYST, NO_KINEMATIC_ETA, NO_ROUTE_HYST)
PICK, DROP = 'TO_PICKUP', 'TO_DROPOFF'


def phase_distance(moves, tick, period):
    return (-tick) % period + 1 + period * (moves - 1) if moves else 0


def heading(a, b):
    return b[0] - a[0], b[1] - a[1]


def braking_distance(speed):
    return speed * speed / (2 * P.acceleration)


def rounded_time(seconds):
    return math.ceil((seconds - P.comparison_tolerance) / P.substep) * P.substep


def run_time(distance, speed=0.0):
    """Shortest straight traversal ending at rest, rounded onto the motion clock."""
    peak = min(P.max_speed, math.sqrt(P.acceleration * distance + speed * speed / 2))
    if not peak:
        return 0.0
    cruise = max(0.0, distance - (2 * peak * peak - speed * speed) / (2 * P.acceleration))
    return rounded_time((2 * peak - speed) / P.acceleration + cruise / peak)


def physical_switch_cost(speed, ack_seconds):
    brake_time = speed / P.acceleration
    turnaround = max(rounded_time(brake_time), ack_seconds) + brake_time
    return P.pickup_move_cost * P.max_speed / P.pitch * turnaround


def progress_switch_cost(progress):
    return P.kappa_min + P.kappa_progress * max(0.0, min(1.0, progress))


def horizon_score(path, distances, prices):
    """Unit-time routing objective with the same tail bound used by priced A*."""
    cell, end = path[-1]
    toll = sum(prices.get(slot) for slot in path[1:]) if prices else 0.0
    return end - path[0][1] + distances.get(cell, math.inf) + toll


def restore(parent, end):
    if end not in parent:
        return ()
    path = [end]
    while (prev := parent[path[-1]]) is not None:
        path.append(prev)
    return tuple(reversed(path))


def search(graph, start, blocked, avoid=None, limit=math.inf, goal=None):
    dist, parent = {start: 0}, {start: None}
    queue = deque([start])
    while queue:
        cell = queue.popleft()
        if cell == goal or dist[cell] == limit:
            break
        for nxt in graph[cell]:
            if nxt in parent or nxt in blocked or (cell, nxt) == avoid or (nxt, cell) == avoid:
                continue
            parent[nxt], dist[nxt] = cell, dist[cell] + 1
            queue.append(nxt)
    return dist, parent


class Geometry:
    """Static zones, deterministic shortest/bypass corridors and cached footprints."""

    def __init__(self, graph, chokes=()):
        self.graph = {p: tuple(q for q in adj if q != p) for p, adj in graph.items()}
        zones = {}
        for choke in chokes:
            for cell in (choke, *self.graph[choke]):
                zones.setdefault(cell, ('choke', choke))
        for cell, adj in self.graph.items():
            if len(adj) > 2 or cell in zones:
                continue
            zone, stack = ('aisle', cell), [cell]
            while stack:
                pt = stack.pop()
                if pt not in zones and len(self.graph[pt]) <= 2:
                    zones[pt] = zone
                    stack.extend(self.graph[pt])
        for x, y in self.graph:
            zones.setdefault((x, y), ('area', (x // 2, y // 2)))
        sizes = Counter(zones.values())
        first, beta = {}, []
        for zone, size in sizes.items():
            first[zone] = len(beta)
            capacity = math.sqrt(size) if zone[0] == 'area' else 1.0
            weight = P.curvature * (2 if zone[0] == 'choke' else 1)
            beta.extend([weight / (P.bucket_width * len(P.bucket_offsets) * capacity)] * len(P.bucket_offsets))
        self.zones = zones
        self.feature = {cell: first[zone] for cell, zone in zones.items()}
        self.stride = len(beta)
        self.beta = np.asarray(beta)
        self.L_meso = max(beta)
        extent = P.forecast + 2 * P.bucket_width + max(P.bucket_offsets)
        self.curvature = np.tile(self.beta, extent // P.bucket_width + 1)
        self.trees = lru_cache(maxsize=P.tree_cache)(lambda start, blocked: search(self.graph, start, blocked))
        self.paths = lru_cache(maxsize=P.path_cache)(self._paths)
        self.footprint = lru_cache(maxsize=P.footprint_cache)(self._footprint)

    @classmethod
    def from_layout(cls, layout):
        grid = layout['grid']
        cells = {(x, y) for y, row in enumerate(grid) for x, occupied in enumerate(row) if not occupied}
        graph = {(x, y): tuple(q for q in ((x+1, y), (x-1, y), (x, y+1), (x, y-1)) if q in cells)
                 for x, y in sorted(cells, key=lambda p: (p[1], p[0]))}
        return cls(graph, layout['chokes'])

    def keys(self, cell, tick):
        first = self.feature[cell]
        stride, width = self.stride, P.bucket_width
        off_a, off_b = P.bucket_offsets
        return (tick + off_a) // width * stride + first, (tick + off_b) // width * stride + first + 1

    def warm(self, pickups, dropoffs):
        for start in self.graph:
            for goal in pickups:
                self.paths(start, goal, frozenset())
        for start in pickups:
            for goal in dropoffs:
                self.paths(start, goal, frozenset())

    def _paths(self, start, goal, blocked):
        _, parent = self.trees(start, blocked)
        primary = restore(parent, goal)
        if len(primary) < 2:
            return primary, ()
        edges = list(zip(primary, primary[1:]))
        middle = (len(edges) - 1) // 2
        order = sorted(range(len(edges)), key=lambda i: (
            not any(self.zones[p][0] == 'choke' for p in edges[i]), abs(i - middle), i))
        primary_edges = set(edges)
        best, overlap = (), P.bypass_overlap_max
        for i in order[:P.bypass_probes]:
            _, parents = search(self.graph, start, blocked, edges[i], len(edges) + P.bypass_extra_moves, goal)
            alternate = restore(parents, goal)
            if alternate:
                ratio = sum((p, q) in primary_edges or (q, p) in primary_edges
                            for p, q in zip(alternate, alternate[1:])) / len(edges)
                if ratio <= overlap:
                    best, overlap = alternate, ratio
                if ratio <= P.bypass_overlap_early_stop:
                    break
        return primary, best

    def corridors(self, start, pickup, dropoff, blocked):
        pick, alt_pick = self.paths(start, pickup, blocked)
        drop, alt_drop = self.paths(pickup, dropoff, blocked)
        if pick and drop:
            yield pick, drop
            if alt_pick or alt_drop:
                yield alt_pick or pick, alt_drop or drop

    def _footprint(self, pick, drop, relative, prefix, period, dwell, physical):
        end, start = relative + P.forecast, relative + prefix
        load = defaultdict(float)
        for path, weight in ((pick, 1.0), (drop, P.dropoff_load)):
            arrivals = timed_arrivals(path, start, period, physical)
            ts, prev = start, path[0]
            for cell, arrival in zip(path[1:], arrivals):
                stop = min(arrival, end + 1)
                for slot in range(ts + 1, stop):
                    key_a, key_b = self.keys(prev, slot)
                    load[key_a] += weight
                    load[key_b] += weight
                if arrival <= end:
                    key_a, key_b = self.keys(cell, arrival)
                    load[key_a] += weight
                    load[key_b] += weight
                ts, prev = arrival, cell
                if ts >= end:
                    break
            for slot in range(ts + 1, min(end, ts + dwell) + 1):
                key_a, key_b = self.keys(prev, slot)
                load[key_a] += weight
                load[key_b] += weight
            start = ts + dwell
            if start >= end:
                break
        return np.fromiter(load, dtype=np.intp), np.fromiter(load.values(), dtype=float)


@lru_cache(maxsize=P.path_cache)
def physical_arrivals(path):
    """Continuous first-passage times with a full stop at each turn and at goal."""
    output, elapsed, left = [], 0.0, 0
    while left + 1 < len(path):
        direction = heading(path[left], path[left + 1])
        right = left + 1
        while right + 1 < len(path) and heading(path[right], path[right + 1]) == direction:
            right += 1
        length = (right - left) * P.pitch
        peak = min(P.max_speed, math.sqrt(P.acceleration * length))
        ramps = peak * peak / (2 * P.acceleration)
        total = 2 * peak / P.acceleration + (length - 2 * ramps) / peak
        for node in range(left + 1, right + 1):
            x = (node - left) * P.pitch
            if node == right:
                arrival = rounded_time(total)
            elif x <= ramps:
                arrival = rounded_time(math.sqrt(2 * x / P.acceleration))
            elif length - x < ramps:
                arrival = rounded_time(total - math.sqrt(2 * (length - x) / P.acceleration))
            else:
                arrival = rounded_time(peak / P.acceleration + (x - ramps) / peak)
            output.append(elapsed + arrival)
        elapsed = output[-1]
        left = right
    return tuple(output)


def timed_arrivals(path, start, period, physical):
    if physical:
        return tuple(start + math.ceil(t - P.comparison_tolerance) for t in physical_arrivals(path))
    first = start + (-start) % period + 1
    return range(first, first + period * (len(path) - 1), period)


def nominal_travel(path, tick, period, physical):
    if physical:
        times = physical_arrivals(path)
        return times[-1] if times else 0.0
    return phase_distance(len(path) - 1, tick, period)


class Online:
    """Updates consume observed completions only, with monotonically advancing time."""

    def __init__(self, physical=False):
        self.physical = physical
        self.now = -math.inf
        self.service = deque(maxlen=P.service_window)
        self.radio = deque(maxlen=P.ack_window)
        self.legs = {phase: deque(maxlen=P.transit_window) for phase in (PICK, DROP)}
        self.in_flight = {}
        self.started = {}
        self.counts = Counter()

    def advance(self, now):
        if now < self.now:
            raise ValueError('Observation clock moved backwards')
        self.now = now

    def observe_service(self, duration):
        self.service.append(duration)
        self.counts['service_observations'] += 1

    def issued(self, aid, now):
        self.in_flight.setdefault(aid, deque()).append(now)

    def acknowledge(self, aid, now, received_at):
        issued = self.in_flight[aid].popleft()
        if not issued <= received_at <= now:
            raise ValueError('ACK must have arrived before it is observed')
        self.radio.append(received_at - issued)
        self.counts['ack_observations'] += 1

    def ack_mean(self):
        return (P.ack_prior_samples * P.ack_prior_seconds + sum(self.radio)) / (P.ack_prior_samples + len(self.radio))

    def track_leg(self, aid, task, phase, now, nominal):
        self.started[aid] = task, phase, now, nominal

    def finish_leg(self, aid, task, phase, now):
        item = self.started.pop(aid, None)
        if item is None:
            return
        old_task, old_phase, started, nominal = item
        if (old_task, old_phase) != (task, phase) or started > now:
            raise ValueError('Transit completion does not match its observed start')
        if nominal > 0 and math.isfinite(nominal):
            self.legs[phase].append((now - started, nominal))
            self.counts['transit_observations_' + phase] += 1

    def service_mean(self):
        return sum(self.service) / len(self.service) if len(self.service) >= P.service_min_samples else P.nominal_service

    def remaining_service(self, elapsed):
        return max(1, math.ceil(self.service_mean() - elapsed))

    def estimates(self, active, cells):
        service = self.service_mean()
        prior = P.discrete_transit_prior
        cap = 1 + P.discrete_delay_cap
        density = min(P.discrete_delay_cap, P.density_weight * active / cells)
        if self.physical:
            prior = P.physical_transit_prior_legs * run_time(P.physical_transit_prior_cells * P.pitch)
            cap, density = P.physical_stretch_cap, 0.0
        stretch = []
        for phase, scale in ((PICK, 1.0), (DROP, P.dropoff_density_discount)):
            observed = self.legs[phase]
            estimate = (prior + sum(a for a, _ in observed)) / (prior + sum(n for _, n in observed))
            stretch.append(max(1.0 + density * scale, min(cap, estimate)))
        return service, *stretch, self.ack_mean()


@dataclass(frozen=True)
class Agent:
    aid: str
    cell: tuple
    binding: object = None
    period: int = 1
    progress: float = 0.0
    speed: float = 0.0
    prefix_seconds: float = 0.0
    pending_ack: float = 0.0


@dataclass
class Audit:
    counts: Counter = field(default_factory=Counter)
    first: float = 0.0
    last: float = 0.0
    drift: float = 0.0
    switching: float = 0.0
    lower: float = 0.0
    braking_distance: float = 0.0
    braking_cost: float = 0.0

    def accept(self, incumbent_value, accepted_value, charges, lower, braking, brake_cost):
        if self.counts['thm2_epochs']:
            self.drift += max(0.0, incumbent_value - self.last)
        else:
            self.first = incumbent_value
        self.last = accepted_value
        self.switching += charges
        self.lower += lower
        self.braking_distance += braking
        self.braking_cost += brake_cost
        self.counts['thm2_epochs'] += 1
        self.counts['thm2_step_violations'] += int(
            accepted_value + charges > incumbent_value + P.audit_tolerance or charges + P.audit_tolerance < lower)

    def summary(self):
        rhs = self.first - self.last + self.drift
        return dict(self.counts, thm2_switch_sum=self.switching, thm2_lhs=self.lower,
                    thm2_rhs=rhs, thm2_drift=self.drift, thm2_braking_distance_m=self.braking_distance,
                    thm2_physical_cost=self.braking_cost,
                    thm2_bound_holds=(not self.counts['thm2_step_violations']
                                      and self.lower <= self.switching + P.audit_tolerance
                                      and self.switching <= rhs + P.audit_tolerance
                                      and self.braking_cost + P.audit_tolerance >= self.braking_distance *
                                      (4 * P.pickup_move_cost / P.pitch)))


class RoutePrices:
    """A sparse query view of the accepted gradient with the querying robot removed."""

    def __init__(self, geo, prices, own, tick, relative):
        self.geo, self.prices, self.own = geo, prices, own
        self.tick, self.relative = tick, relative

    def get(self, slot, default=0.0):
        cell, tick = slot
        if not self.tick < tick <= self.tick + P.forecast:
            return default
        a, b = self.geo.keys(cell, tick - self.tick + self.relative)
        return P.route_gain * (max(0.0, self.prices[a] - self.own.get(a, 0.0)) +
                               max(0.0, self.prices[b] - self.own.get(b, 0.0)))


@dataclass(frozen=True)
class Decision:
    matching: dict
    prices: dict
    voluntary_breaks: int


def task_cost(task, pick_moves, drop_moves, eta):
    slack = task.due_tick - eta
    sigmoid_arg = (slack - P.slack_bias) / P.slack_scale
    on_time = (1 / (1 + math.exp(-min(700.0, sigmoid_arg))) if sigmoid_arg >= 0
               else (e := math.exp(sigmoid_arg)) / (1 + e))
    urgency = P.urgency_weight * math.exp(-0.5 * ((slack - P.urgency_center) / P.urgency_width) ** 2)
    return (-P.task_value - P.on_time_value * on_time - urgency + P.pickup_move_cost * pick_moves
            + P.dropoff_move_cost * drop_moves + P.tardiness_weight * min(P.tardiness_cap, max(0.0, -slack)))


class MesoTEFlow:
    def __init__(self, geometry, arm=FULL, *, continuous=False):
        if arm not in (CONTINUOUS_POLICIES if continuous else DISCRETE_POLICIES):
            raise ValueError(f'Unknown MesoTE-Flow arm {arm!r} for continuous={continuous}')
        self.geo, self.arm, self.continuous = geometry, arm, continuous
        self.online = Online(continuous)
        self.audit = Audit()
        self.preferences = {}
        self.shadow = arm != NO_SHADOW
        self.calibrate = arm not in (NO_DISCRETE_ETA, NO_KINEMATIC_ETA)
        self.progress_hysteresis = arm not in (NO_DISCRETE_HYST, NO_PHYS_HYST)
        self.physical_hysteresis = continuous and arm != NO_PHYS_HYST

    def _eta(self, agent, task, pick, drop, tick, service, stretches, ack):
        physical = self.continuous and self.calibrate
        empty = nominal_travel(pick, tick, agent.period, physical)
        if not self.calibrate:
            depart = tick + round(empty + P.nominal_service)
            loaded = nominal_travel(drop, depart, agent.period, physical)
            return tick + empty + loaded + 2 * P.nominal_service
        depart = tick + round(empty + service)
        loaded = nominal_travel(drop, depart, agent.period, physical)
        empty = (agent.prefix_seconds + empty) * stretches[0]
        if physical:
            empty = max(empty, ack if agent.binding != task.task_id else agent.pending_ack)
        return tick + empty + loaded * stretches[1] + 2 * service

    def match(self, tick, agents, tasks, blocked, claims, active, *, deadline=math.inf):
        """Solve one epoch. Claims yield (owner, cell, second/tick, vehicle-tick weight).

        Returns None on the compute cutoff, leaving bindings and preferences intact.
        Every accepted assignment belongs to the incumbent/two-oracle candidate set.
        """
        counted = self.audit.counts
        geo = self.geo
        service, empty_ratio, loaded_ratio, ack = self.online.estimates(active, len(geo.graph))
        relative = tick % math.lcm(P.bucket_width, *(agent.period for agent in agents))
        shift = tick - relative
        beta = geo.curvature
        required = (relative + P.forecast + max(P.bucket_offsets)) // P.bucket_width + 1
        if required * geo.stride > beta.size:
            beta = np.tile(geo.beta, required)
        n, m = len(agents), len(tasks)
        if not n or not m:
            raise ValueError('A matching epoch requires at least one agent and one released task')
        cost = np.full((P.corridor_count, n, n + m), np.inf)
        switch = np.zeros((n, n + m))
        physical_cost = np.zeros(n)
        incumbent_cols = np.arange(m, m + n)
        incumbent_k = np.zeros(n, dtype=np.intp)
        base = np.zeros_like(beta)
        own_base = defaultdict(Counter)
        if self.shadow:
            for aid, cell, ts, weight in claims:
                if tick < ts <= tick + P.forecast and cell in geo.feature:
                    a, b = geo.keys(cell, ts - shift)
                    base[a] += weight
                    base[b] += weight
                    own_base[aid][a] += weight
                    own_base[aid][b] += weight
        columns = {task.task_id: j for j, task in enumerate(tasks)}
        options, footprint, priced_options = {}, {}, []
        repairs = 0
        for i, agent in enumerate(agents):
            if time.perf_counter() >= deadline:
                counted['matching_cutoffs'] += 1
                return None
            cost[0, i, m + i] = 0.0
            prefix = math.ceil(agent.prefix_seconds - P.comparison_tolerance)
            dwell = max(1, round(service))
            for j, task in enumerate(tasks):
                for k, (pick, drop) in enumerate(geo.corridors(agent.cell, task.pickup, task.dropoff, blocked)):
                    counted['candidate_corridors'] += 1
                    counted['pairs_with_second'] += k == 1
                    eta = self._eta(agent, task, pick, drop, tick, service, (empty_ratio, loaded_ratio), ack)
                    cost[k, i, j] = task_cost(task, len(pick) - 1, len(drop) - 1, eta)
                    entry = k, i, j
                    options[entry] = pick, drop
                    if self.shadow:
                        ids, weights = geo.footprint(pick, drop, relative, prefix, agent.period, dwell, self.continuous)
                        footprint[entry] = ids, weights
                        if ids.size:
                            priced_options.append(entry)
            col = columns.get(agent.binding)
            if col is not None and (0, i, col) in options:
                incumbent_cols[i] = col
                expected = self.preferences.get(agent.aid)
                if expected and expected[0] == agent.binding and (1, i, col) in options:
                    path = expected[1]
                    if agent.cell in path and path[path.index(agent.cell):] == options[1, i, col][0]:
                        incumbent_k[i] = 1
                progress_cost = progress_switch_cost(agent.progress) if self.progress_hysteresis else 0.0
                physical_cost[i] = physical_switch_cost(agent.speed, ack) if self.physical_hysteresis else 0.0
                switch[i] = progress_cost + physical_cost[i]
                switch[i, col] = 0.0
            elif agent.binding is not None:
                repairs += 1

        rows = np.arange(n)
        if priced_options:
            indices = tuple(np.array(a) for a in zip(*priced_options))
            ids = np.concatenate([footprint[e][0] for e in priced_options])
            weights = np.concatenate([footprint[e][1] for e in priced_options])
            offsets = np.cumsum([0] + [len(footprint[e][0]) for e in priced_options[:-1]])

        def load(cols, corridors):
            z = base.copy()
            if self.shadow:
                for i, (j, k) in enumerate(zip(cols, corridors)):
                    option = footprint.get((k, i, j))
                    if option is not None:
                        z[option[0]] += option[1]
            return z

        def solve(gradient):
            linear = cost.copy()
            if priced_options:
                linear[indices] += np.add.reduceat(gradient[ids] * weights, offsets)
            corridors = linear.argmin(axis=0)
            _, cols = linear_sum_assignment(linear.min(axis=0) + switch)
            return cols, corridors[rows, cols]

        def potential(z):
            return 0.5 * float((beta * z) @ z) if self.shadow else 0.0

        def objective(cols, corridors, z):
            return float(cost[corridors, rows, cols].sum()) + potential(z)

        z0 = load(incumbent_cols, incumbent_k)
        f0 = objective(incumbent_cols, incumbent_k, z0)
        best = incumbent_cols, incumbent_k, z0, f0, 0.0
        ref = z0
        thm1_violations = 0
        for index in range(P.passes if self.shadow else 1):
            gradient = beta * ref
            cols, corridors = solve(gradient)
            z = load(cols, corridors)
            value = objective(cols, corridors, z)
            charge = float(switch[rows, cols].sum())
            if value + charge < best[3] + best[4] - P.comparison_tolerance:
                best = cols, corridors, z, value, charge
            if self.shadow:
                dz = z - ref
                remainder = potential(z) - potential(ref) - float(gradient @ dz)
                exact = 0.5 * float((beta * dz) @ dz)
                bound = 0.5 * geo.L_meso * float(dz @ dz)
                thm1_violations += int(abs(remainder - exact) > P.audit_tolerance or
                                       not -P.audit_tolerance <= exact <= bound + P.audit_tolerance)
            if index == 0:
                ref = (1 - P.damping) * z0 + P.damping * z
        if time.perf_counter() >= deadline:
            counted['matching_cutoffs'] += 1
            return None

        cols, corridors, z, f, charge = best
        broken = (incumbent_cols < m) & (cols != incumbent_cols)
        n_vol = int(broken.sum())
        physical_paid = float(physical_cost[broken].sum())
        distance = sum(braking_distance(agent.speed) for agent, br in zip(agents, broken)
                       if br and self.physical_hysteresis)
        lower = (P.kappa_min * n_vol if self.progress_hysteresis else 0.0) + physical_paid
        counted['mandatory_repairs'] += repairs
        counted['voluntary_breaks'] += n_vol
        counted['moving_voluntary_breaks'] += sum(1 for agent, br in zip(agents, broken)
                                                  if br and agent.speed > P.comparison_tolerance)
        if self.shadow:
            counted['thm1_checks'] += P.passes
            counted['thm1_violations'] += thm1_violations
        self.audit.accept(f0, f, charge, lower, distance, physical_paid)
        matching = {}
        for i, (agent, j, k) in enumerate(zip(agents, cols, corridors)):
            if j >= m:
                matching[agent.aid] = None
                self.preferences.pop(agent.aid, None)
                continue
            entry = k, i, j
            tid = tasks[j].task_id
            matching[agent.aid] = tid
            counted['assignments_selected'] += 1
            counted['second_corridor_selected'] += int(k == 1)
            if k:
                self.preferences[agent.aid] = tid, *options[entry]
            else:
                self.preferences.pop(agent.aid, None)
            if self.shadow:
                ids_, weights_ = footprint[entry]
                own_base[agent.aid].update(dict(zip(ids_, weights_)))
        prices = {}
        if self.shadow:
            gradient = (beta * z).tolist()
            for aid, own in own_base.items():
                own_prices = {key: value * beta[key] for key, value in own.items()}
                prices[aid] = RoutePrices(geo, gradient, own_prices, tick, relative)
        return Decision(matching, prices, n_vol)

    def route_horizon(self, robot, start, goal, tick, neighbors, distances, nr, er, aid,
                      candidate, prices, pack_path, *, binding_changed=False, admission_blocked=False):
        """Apply the route switching charge after replaying the incumbent in current slots."""
        if not self.continuous or self.arm == NO_ROUTE_HYST or not robot.horizon or binding_changed:
            return candidate

        counts = self.audit.counts
        counts['route_incumbents_checked'] += 1
        incumbent = [(start, tick)]
        cell = start
        valid = not admission_blocked and start != goal
        for nxt, wait in robot.horizon:
            if not valid or nxt == cell or nxt not in neighbors.get(cell, ()) or cell == goal:
                valid = False
                break
            for _ in range(wait):
                tick += 1
                if nr.get((cell, tick), aid) != aid:
                    valid = False
                    break
                incumbent.append((cell, tick))
            if not valid or nr.get((nxt, tick + 1), aid) != aid or er.get((nxt, cell, tick), aid) != aid:
                valid = False
                break
            tick += 1
            incumbent.append((nxt, tick))
            cell = nxt
        if not valid or cell not in distances or tick - incumbent[0][1] > P.route_window:
            counts['route_incumbents_infeasible'] += 1
            return candidate

        if candidate is None:
            counts['route_incumbents_retained'] += 1
            return incumbent
        horizon = pack_path(candidate)
        old_cells = tuple(cell for cell, _ in robot.horizon)
        new_cells = tuple(cell for cell, _ in horizon)
        if new_cells[:len(old_cells)] == old_cells:
            # VDA ordinary updates may extend the Horizon or change its timing.
            if len(new_cells) > len(old_cells) or horizon_score(candidate, distances, prices) < horizon_score(incumbent, distances, prices):
                return candidate
            counts['route_incumbents_retained'] += 1
            return incumbent

        # The dispatch charge is in pickup-cost units. The router charges one
        # unit per cruise cell (one second in this model), so divide out that weight.
        charge = physical_switch_cost(robot.speed, self.online.ack_mean()) / P.pickup_move_cost
        gain = horizon_score(incumbent, distances, prices) - horizon_score(candidate, distances, prices)
        if gain > charge + P.comparison_tolerance and new_cells:
            counts['route_diversions_approved'] += 1
            return candidate
        counts['route_diversions_vetoed'] += 1
        counts['route_incumbents_retained'] += 1
        return incumbent

    def base_targets(self, robots, tick):
        """Target depth from current cells, immutable Base and tentative Horizon.

        Hard admission may release fewer nodes. Shadow ablation removes the matching
        potential and routing toll while leaving this local Base feedback operative.
        """
        total, individual, lookahead = Counter(), {}, {}
        relative = tick % P.bucket_width
        for aid, robot in robots.items():
            own, probes = Counter(), []
            for key in self.geo.keys(robot.cell, relative):
                own[key] += 1.0
            slot = relative
            for node in robot.base:
                slot += 1 + math.ceil(node.wait_steps * P.substep)
                for key in self.geo.keys(node.cell, slot):
                    own[key] += 1.0
            for cell, wait in robot.horizon[:P.base_span]:
                slot += 1 + wait
                keys = self.geo.keys(cell, slot)
                probes.append(keys)
                for key in keys:
                    own[key] += P.horizon_claim_weight
            total.update(own)
            individual[aid], lookahead[aid] = own, probes
        return {aid: self.base_target(robot, total, individual[aid], lookahead[aid]) for aid, robot in robots.items()
                if robot.horizon and not robot.cancel_pending}

    def base_target(self, robot, load, own, probes):
        floor = math.ceil(braking_distance(robot.speed) / P.pitch) + 1
        if self.arm == NO_BASE:
            return floor + P.fixed_base_extra
        geo = self.geo
        shadow = max((sum(geo.beta[key % geo.stride] * (load[key] - own[key]) for key in keys)
                      for keys in probes), default=0.0)
        cruise = min(P.max_base, math.ceil((P.max_speed * (1 + self.online.ack_mean()) +
                                           braking_distance(P.max_speed)) / P.pitch))
        points = [(node.cell, node.wait_steps) for node in robot.base] + robot.horizon[:P.base_span]
        straight, cell = 0, robot.cell
        direction = heading(cell, points[0][0])
        for nxt, wait in points:
            if wait or heading(cell, nxt) != direction:
                break
            straight += 1
            cell = nxt
        extra = max(0, min(cruise, straight) - floor)
        depth = floor + math.floor(extra / (1 + P.base_shadow_gain * shadow / geo.L_meso) + P.comparison_tolerance)
        counted = self.audit.counts
        counted['base_requests'] += 1
        counted['base_at_floor'] += depth == floor
        counted['base_with_shadow'] += int(shadow > P.comparison_tolerance)
        counted['base_congestion_shortens'] += depth < floor + extra
        counted['base_targets_sum'] += depth
        return depth
