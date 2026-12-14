"""Integer-clock scheduling and raw-trajectory replay for the guarded A0 calendar.

An execution slot reserves one pickup, delivery and optional parking return as
one guarded bundle. A direct handoff keeps the vehicle at the delivered dock
until the next bundle begins. Paths, slot limits and the bundle grammar are
explicit parts of the solver scope. A finite offer ceiling can independently
prove the unrestricted delivery objective when every offer is served.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from heapq import heappop, heappush
from itertools import count, product
from math import floor, isfinite
from time import perf_counter

from ortools.sat.python import cp_model

from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS, VehicleClass
from amr_sched.rf_mars.kitting_dag import Workload
from amr_sched.rf_mars.schema import node_resource
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.rf_mars.traffic import Step

from .authority import OptimizationAuthority
from .fixed_layout_capacity import CHAIN, RETURN, ODDemand
from .map_maturity import dock_ids
from .rf_mars_engine import RFMarsEngine, _Claim
from .scenario_loader import ScenarioSpec
from .spatiotemporal_planner import (
    MAX_DOCK_HOLD_S, WAIT, TrajectoryRejected, materialize, safe_wait, verify_guarded_trajectory,
)

A0 = OptimizationAuthority.A0_FIXED_STRICT
REPLAY_SCOPE = 'nominal_guarded_calendar_replay_with_synthesized_terminal_holds'


@dataclass(frozen=True, slots=True)
class ExactVehicle:
    vehicle_class: VehicleClass
    start_node: str
    parking_node: str | None = None

    @property
    def home(self):
        return self.parking_node or self.start_node


@dataclass(frozen=True, slots=True)
class ExactFixedLayoutProblem:
    spec: ScenarioSpec
    fleet: tuple[ExactVehicle, ...]
    horizon_s: int
    od_demands: tuple[ODDemand, ...]
    chaining_mode: str = CHAIN
    authority_level: OptimizationAuthority = A0
    k_paths: int = 1
    all_simple_paths: bool = False
    time_step_s: int = 1
    job_limits: tuple[int, ...] | None = None
    max_jobs_per_vehicle: int | None = None
    event_compressed: bool = False
    physical_feedback: bool = False

    def __post_init__(self):
        if self.authority_level != A0 or type(self.time_step_s) is not int or self.time_step_s != 1:
            raise ValueError('The reference model requires A0 and the one-second motion clock')
        if type(self.horizon_s) is not int or self.horizon_s < 1 or not self.fleet:
            raise ValueError('Supply a positive integer horizon and a resident fleet')
        if self.chaining_mode not in (CHAIN, RETURN) or type(self.k_paths) is not int or self.k_paths < 1:
            raise ValueError('Invalid chaining mode or path count')
        if self.chaining_mode == RETURN and any(v.start_node != v.home for v in self.fleet):
            raise ValueError('RETURN requires every carrier to start at its home berth')
        if not self.od_demands or any(not isfinite(d.weight) or d.weight < 1 or int(d.weight) != d.weight
                                     or not d.sources or not d.targets for d in self.od_demands):
            raise ValueError('Specify positive integer OD recipe counts and valid endpoints')
        if self.job_limits is not None and (len(self.job_limits) != len(self.od_demands) or any(
                type(n) is not int or n < 0 for n in self.job_limits)):
            raise ValueError('Invalid finite offer counts')
        if self.max_jobs_per_vehicle is not None and (type(self.max_jobs_per_vehicle) is not int or
                                                      self.max_jobs_per_vehicle < 1):
            raise ValueError('Invalid execution slot cap')
        if any(type(v.vehicle_class.dock_s) is not int or v.vehicle_class.dock_s < 1 for v in self.fleet):
            raise ValueError('Dock service must take a positive integer number of seconds')

    @property
    def ratios(self):
        return tuple(int(d.weight) for d in self.od_demands)


@dataclass(frozen=True, slots=True)
class JobEvent:
    job_id: int
    od_index: int
    milestone: str
    node: str
    time_s: int


@dataclass(frozen=True, slots=True)
class TimedTour:
    departure_s: int
    steps: tuple[Step, ...]
    events: tuple[JobEvent, ...]


@dataclass(frozen=True, slots=True)
class VehicleTrajectory:
    vehicle_id: int
    tours: tuple[TimedTour, ...] = ()


@dataclass(frozen=True, slots=True)
class ReplayResult:
    deliveries_by_od: tuple[int, ...]
    closed_deliveries_by_od: tuple[int, ...]
    batches: int
    closed_batches: int
    l2_kit_jph: float
    l2_closed_jph: float
    peak_follow_slots: int
    direction_reversals: int
    direct_chains: int
    peak_buffer_slots: int


@dataclass(frozen=True, slots=True)
class ExactFixedLayoutResult:
    status: str
    solver_ub: float | None
    solver_bound_scope: str
    residual_gap: float | None
    trajectories: tuple[VehicleTrajectory, ...] | None
    replay: ReplayResult | None
    wall_s: float
    solver_wall_s: float
    execution_slots: tuple[int, ...]
    global_offer_ceiling_attained: bool
    finite_offer_ub: float | None


class _CalendarEngine(RFMarsEngine):
    def __init__(self, spec, horizon, fleet, physical_feedback):
        self._exact_fleet = fleet
        super().__init__(spec, Workload(()), RunConfig(fleet_size=len(fleet), horizon_s=horizon),
                         authority_level=A0, reservation_backend='python_fallback',
                         physical_feedback=physical_feedback)

    def _fleet_mix(self, size):
        return tuple(v.vehicle_class for v in self._exact_fleet)


def _runtime(problem):
    engine = _CalendarEngine(problem.spec, problem.horizon_s, problem.fleet, problem.physical_feedback)
    nodes = engine.topology.nodes
    if engine._custom_vehicle is not None and any(v.vehicle_class != engine._custom_vehicle for v in problem.fleet):
        raise ValueError('The custom-map runtime uses one authored carrier profile')
    homes, starts = defaultdict(list), defaultdict(list)
    for vehicle in problem.fleet:
        if (vehicle.home not in engine.topology.staging or vehicle.start_node not in nodes or
                not safe_wait(engine.topology, vehicle.start_node) or
                (vehicle.start_node in engine.topology.staging and vehicle.start_node != vehicle.home)):
            raise ValueError('Require a dedicated authored home and a legal initial waiting node')
        homes[vehicle.home].append(vehicle.vehicle_class.footprint)
        starts[vehicle.start_node].append(vehicle.vehicle_class.footprint)
    for inventory in (homes, starts):
        for node, units in inventory.items():
            if not nodes[node].capacity.fits(len(units), sum(units)):
                raise ValueError(f'Initial or home fleet exceeds node capacity at {node}')
    docks = set(dock_ids(problem.spec)) | {n for group in engine.topology.facilities.values() for n in group}
    docks -= set(engine.topology.staging)
    if any((set(d.sources) | set(d.targets)) - docks for d in problem.od_demands):
        raise ValueError('All demand endpoints must be authored non-parking docks')
    return engine


def _eligible(vehicle, demand):
    return ((demand.vehicle_class_id is None or vehicle.name == demand.vehicle_class_id) and
            (demand.component is None or vehicle.permits(demand.component, PAYLOAD_UNITS.get(demand.component, 1))))


def _dock_time(engine, agent):
    # Nominal physical-feedback docking uses only the vehicle class and offset.
    return engine._approved_dock_s(agent, None)


def _batch_count(counts, ratios):
    return min(n // ratio for n, ratio in zip(counts, ratios, strict=True))


def _jph(problem, batches):
    return batches * sum(problem.ratios) * 3600 / problem.horizon_s


def replay_and_verify_schedule(problem: ExactFixedLayoutProblem,
                               trajectories: tuple[VehicleTrajectory, ...]) -> ReplayResult:
    """Rebuild the calendar from raw steps and check custody, time and objective."""
    engine = _runtime(problem)
    calendar, topology = engine.calendar, engine.topology
    if (not all(type(t.vehicle_id) is int for t in trajectories) or
            sorted(t.vehicle_id for t in trajectories) != list(range(len(problem.fleet)))):
        raise TrajectoryRejected('Exactly one raw trajectory is required for each fleet member')
    deliveries, closed = Counter(), Counter()
    delivered_ids = set()
    direct_chains = 0
    buffer_bookings = defaultdict(list)
    for trajectory in sorted(trajectories, key=lambda t: t.vehicle_id):
        vid = trajectory.vehicle_id
        member = problem.fleet[vid]
        vehicle = member.vehicle_class
        node, ready = member.start_node, 0
        pending_closed = []
        bundles = trajectory.tours or ((TimedTour(0, (), ()),) if node != member.home else ())
        for index, tour in enumerate(bundles):
            if (type(tour.departure_s) is not int or tour.departure_s < ready or
                    tour.departure_s > problem.horizon_s or (not tour.steps and trajectory.tours)):
                raise TrajectoryRejected('Invalid tour departure or empty tour')
            if node != member.home and tour.departure_s != ready:
                raise TrajectoryRejected('Non-parking idle time must be reserved by a raw wait step')
            cursor = tour.departure_s
            observed = []
            end_node = node
            for step in tour.steps:
                if type(step.seconds) is not int or step.seconds < 0:
                    raise TrajectoryRejected('Invalid raw step duration')
                start = cursor
                cursor += step.seconds
                if step.resource.startswith('node:'):
                    end_node = step.resource.removeprefix('node:')
                    if end_node not in topology.nodes:
                        raise TrajectoryRejected(f'Unknown node: {end_node}')
                    if step.milestone == WAIT or topology.nodes[end_node].kind == 'buffer':
                        buffer_bookings[end_node].append((start, cursor))
                    if step.milestone in {'picked', 'delivered'}:
                        observed.append((step.milestone, end_node, cursor))
            if cursor > problem.horizon_s:
                raise TrajectoryRejected('Raw step extends past the observation window')
            if tour.steps:
                if (len(tour.events) != 2 or len(observed) != 2 or
                        tuple((e.milestone, e.node, e.time_s) for e in tour.events) != tuple(observed)):
                    raise TrajectoryRejected('Pickup/delivery events must match the replayed timed steps')
                pickup, delivery = tour.events
                if (type(pickup.job_id) is not int or pickup.job_id < 0 or pickup.job_id in delivered_ids or
                        any(type(e.time_s) is not int or type(e.od_index) is not int for e in tour.events) or
                        pickup.job_id != delivery.job_id or pickup.od_index != delivery.od_index or
                        not 0 <= pickup.od_index < len(problem.od_demands) or
                        (pickup.milestone, delivery.milestone) != ('picked', 'delivered')):
                    raise TrajectoryRejected('Invalid custody or duplicate delivery')
                demand = problem.od_demands[pickup.od_index]
                if (pickup.node not in demand.sources or delivery.node not in demand.targets or
                        not _eligible(vehicle, demand)):
                    raise TrajectoryRejected('Delivery does not match the declared OD or vehicle class')
                returned = tour.steps[-1].milestone == 'home'
                if (returned and end_node != member.home or
                        not returned and (problem.chaining_mode == RETURN or end_node != delivery.node or
                                          tour.steps[-1].milestone != 'delivered')):
                    raise TrajectoryRejected('Tour ends outside the declared chaining contract')
                if problem.chaining_mode == RETURN and node != member.home:
                    raise TrajectoryRejected('A return-mode tour must start from its home berth')
                direct_chains += int(index > 0 and node != member.home)
                delivered_ids.add(pickup.job_id)
                deliveries[pickup.od_index] += 1
                pending_closed.append(pickup.od_index)
                if returned:
                    closed.update(pending_closed)
                    pending_closed.clear()
            steps = tour.steps
            if index == len(bundles) - 1 and end_node != member.home and cursor < problem.horizon_s:
                steps = (*steps, Step(node_resource(end_node), problem.horizon_s - cursor, WAIT))
            if steps:
                bundle = verify_guarded_trajectory(
                    calendar, topology, steps, depart=tour.departure_s, ready=ready, owner=f'{vid}:{index}',
                    start_node=node, end_node=end_node, vehicle=vehicle, planned_epoch=calendar.epoch,
                    router=engine.router, expected_dock_s=_dock_time(engine, engine.agents[vid]), finite_window=True,
                )
                calendar.commit(materialize(bundle, _Claim))
            node, ready = end_node, cursor
    counts = tuple(deliveries[i] for i in range(len(problem.od_demands)))
    closed_counts = tuple(closed[i] for i in range(len(problem.od_demands)))
    if problem.job_limits is not None and any(n > cap for n, cap in zip(counts, problem.job_limits, strict=True)):
        raise TrajectoryRejected('Trajectory exceeds the finite offer counts')
    batches, closed_batches = _batch_count(counts, problem.ratios), _batch_count(closed_counts, problem.ratios)

    def peak(entries):
        events = sorted(event for a, b, *_ in entries if a < b for event in ((a, 1), (b, -1)))
        active = maximum = 0
        for _, change in events:
            active += change
            maximum = max(maximum, active)
        return maximum

    peak_follow = max((peak(calendar.follow_bookings[lane]) for lane in calendar.follow_meta), default=0)
    reversals = sum(sum(a[2] != b[2] for a, b in zip(rows, rows[1:]))
                    for key, rows in calendar.follow_bookings.items() if key.startswith('corridor:'))
    # Count reversals on bidirectional exclusive lanes from raw arc directions.
    exclusive = defaultdict(list)
    for trajectory in trajectories:
        node = problem.fleet[trajectory.vehicle_id].start_node
        for tour in trajectory.tours:
            at = tour.departure_s
            for i, step in enumerate(tour.steps):
                if step.resource.startswith('lane:') and step.resource not in calendar.follow_meta:
                    target = tour.steps[i + 1].resource.removeprefix('node:')
                    exclusive[step.resource].append((at, node, target))
                if step.resource.startswith('node:'):
                    node = step.resource.removeprefix('node:')
                at += step.seconds
    for rows in exclusive.values():
        rows.sort()
        reversals += sum(a[1:] == b[1:][::-1] for a, b in zip(rows, rows[1:]))
    return ReplayResult(counts, closed_counts, batches, closed_batches, _jph(problem, batches),
                        _jph(problem, closed_batches), peak_follow, reversals, direct_chains,
                        max(map(peak, buffer_bookings.values()), default=0))


@dataclass(frozen=True, slots=True)
class _Action:
    resource: str
    seconds: int
    milestone: str = ''
    arc: object = None
    extra_wait_s: int = 0


@dataclass(frozen=True, slots=True)
class _Route:
    origin: str
    finish: str
    od: int
    actions: tuple[_Action, ...]

    @property
    def duration(self):
        return sum(a.seconds for a in self.actions)


def _paths(engine, vehicle, start, finish, state, k):
    """Enumerate loopless paths in increasing integer motion time."""
    order = count()
    queue = [(0, next(order), start, frozenset({start}), ())]
    result = []
    filter_arc = engine.router.arc_filter
    while queue and (k is None or len(result) < k):
        cost, _, node, visited, path = heappop(queue)
        if node == finish:
            result.append(path)
            continue
        for arc in engine.topology.outgoing[node]:
            if (arc.target in visited or (arc.target in engine.topology.staging and arc.target != finish) or
                    arc.max_vehicle_units < vehicle.footprint or not arc.capacity.fits(1, vehicle.footprint) or
                    not engine.topology.nodes[arc.target].capacity.fits(1, vehicle.footprint) or
                    filter_arc is not None and not filter_arc(vehicle, arc, state)):
                continue
            heappush(queue, (cost + engine.router.arc_time(vehicle, arc) + 1, next(order), arc.target,
                             visited | {arc.target}, (*path, arc)))
    return tuple(result)


def _routes(problem, engine, vid):
    member = problem.fleet[vid]
    vehicle = member.vehicle_class
    dock_s = _dock_time(engine, engine.agents[vid])
    path_cache = {}
    cap = None if problem.all_simple_paths else problem.k_paths
    wait = 0 if problem.event_compressed else MAX_DOCK_HOLD_S

    def paths(start, finish, state='empty'):
        key = start, finish, state
        if key not in path_cache:
            path_cache[key] = _paths(engine, vehicle, start, finish, state, cap)
        return path_cache[key]

    def leg(path, service):
        actions = []
        for i, arc in enumerate(path):
            actions.append(_Action(arc.resource, engine.router.arc_time(vehicle, arc), arc=arc))
            if i + 1 < len(path):
                upper = wait - 1 if wait and safe_wait(engine.topology, arc.target) else 0
                actions.append(_Action(node_resource(arc.target), 1, extra_wait_s=upper))
        return (*actions, service)

    previous = {member.start_node, member.home}
    if problem.chaining_mode == CHAIN:
        previous.update(n for demand in problem.od_demands for n in demand.targets)
    routes = []
    for od, demand in enumerate(problem.od_demands):
        if not _eligible(vehicle, demand):
            continue
        for origin, pickup, delivery in product(sorted(previous), demand.sources, demand.targets):
            endings = [(member.home, path) for path in paths(delivery, member.home)]
            if problem.chaining_mode == CHAIN:
                endings.append((delivery, None))
            for empty, loaded, (finish, back) in product(paths(origin, pickup), paths(pickup, delivery, 'loaded'), endings):
                actions = (*leg(empty, _Action(node_resource(pickup), dock_s, 'picked')),
                           *leg(loaded, _Action(node_resource(delivery), dock_s, 'delivered')))
                if origin != member.home and wait:
                    actions = (_Action(node_resource(origin), 0, WAIT, extra_wait_s=wait), *actions)
                if back is not None:
                    actions = (*actions, *leg(back, _Action(node_resource(member.home), 0, 'home')))
                route = _Route(origin, finish, od, actions)
                if route.duration <= problem.horizon_s:
                    routes.append(route)
    return tuple(routes)


@dataclass(slots=True)
class _Use:
    start: object
    end: object
    padded: object
    present: object
    bundle: tuple[int, int]
    choice: object
    interval: object
    offsets: tuple[int, int] | None = None


class _CalendarConstraints:
    def __init__(self, model, engine):
        self.model, self.calendar = model, engine.calendar
        self.exclusive = defaultdict(list)
        self.follow = defaultdict(list)
        self.corridors = defaultdict(list)
        self.padded_resources = set()

    def _closure(self, key, start, end, present):
        for a, b in self.calendar.closures.get(key, ()):
            before = self.model.new_bool_var('before_closure')
            self.model.add(end <= a).only_enforce_if(present, before)
            self.model.add(start >= b).only_enforce_if(present, ~before)

    def add(self, action, start, size, end, present, bundle, choice, vehicle, offset=None):
        resource = action.resource
        meta = self.calendar.follow_meta.get(resource)
        if meta is None:
            claims = [(key, end, size, gap) for key, gap in self.calendar.resources(resource)]
        else:
            arc = action.arc
            group, headway = meta['group_id'], meta['headway_s']
            direction = self.calendar.follow_directions.get((resource, arc.source, arc.target), 1)
            interval = self.model.new_optional_interval_var(start, size, end, present, resource)
            use = _Use(start, end, end + 1, present, bundle, choice, interval)
            self.follow[resource].append((use, direction, vehicle.footprint, arc.capacity.slots, arc.capacity.units))
            self.corridors[group].append((use, direction, resource))
            self._closure(resource, start, end, present)
            self._closure(f'corridor:{group}', start, end, present)
            claims = [(key, end, size, gap) for key, gap in self.calendar.resources(resource) if key != resource]
            # FIFO entry headway and opposing clearance imply the gate unless
            # the latter starts before the prior gate expires.
            claims.append((f'follow_gate:{group}:{resource}', start + headway, headway, 0))
        for key, occupied_end, occupied_size, gap in claims:
            self._closure(key, start, occupied_end, present)
            if gap or key.startswith('follow_gate:'):
                self.padded_resources.add(key)
            padded = occupied_end + gap
            interval = self.model.new_optional_interval_var(start, occupied_size + gap, padded, present, key)
            offsets = (offset, offset + occupied_size + gap) if offset is not None else None
            self.exclusive[key].append(_Use(start, occupied_end, padded, present, bundle, choice, interval, offsets))

    def _disjoin(self, a, b, gap=0, *, fifo=False):
        if a.bundle[0] == b.bundle[0] and a.bundle[1] != b.bundle[1]:
            first, second = (a, b) if a.bundle[1] < b.bundle[1] else (b, a)
            if fifo:
                self.model.add(first.start + gap <= second.start).only_enforce_if(first.present, second.present)
                self.model.add(first.end + gap <= second.end).only_enforce_if(first.present, second.present)
            else:
                self.model.add(first.padded + gap <= second.start).only_enforce_if(first.present, second.present)
            return
        ab = self.model.new_bool_var('resource_order')
        if fifo:
            self.model.add(a.end + gap <= b.end).only_enforce_if(a.present, b.present, ab)
            self.model.add(b.end + gap <= a.end).only_enforce_if(a.present, b.present, ~ab)
            self.model.add(a.start + gap <= b.start).only_enforce_if(a.present, b.present, ab)
            self.model.add(b.start + gap <= a.start).only_enforce_if(a.present, b.present, ~ab)
        else:
            self.model.add(a.padded + gap <= b.start).only_enforce_if(a.present, b.present, ab)
            self.model.add(b.padded + gap <= a.start).only_enforce_if(a.present, b.present, ~ab)

    def finish(self):
        for key, uses in self.exclusive.items():
            identity = Counter((u.bundle, u.choice) for u in uses)
            if (max(identity.values()) == 1 or key.startswith('lane:') or
                    key not in self.padded_resources):
                self.model.add_no_overlap([u.interval for u in uses])
                continue
            if all(use.offsets is not None for use in uses):
                choices = defaultdict(list)
                for use in uses:
                    choices[use.choice].append(use)
                merged = []
                for entries in choices.values():
                    entries.sort(key=lambda use: use.offsets)
                    first = last = entries[0]
                    for use in entries[1:]:
                        if use.offsets[0] > last.offsets[1]:
                            merged.append((first, last))
                            first = last = use
                        elif use.offsets[1] > last.offsets[1]:
                            last = use
                    merged.append((first, last))
                self.model.add_no_overlap([
                    self.model.new_optional_interval_var(first.start, last.offsets[1] - first.offsets[0],
                                                         last.padded, first.present, key)
                    for first, last in merged
                ])
                continue
            # Raw padding from one bundle can overlap and is merged by the
            # calendar. Separating every raw cross-bundle pair is equivalent
            # to separating their unions, including touching claim boundaries.
            groups = defaultdict(list)
            for use in uses:
                groups[use.bundle].append(use)
            bundles = list(groups.values())
            for i, before in enumerate(bundles):
                for after in bundles[i + 1:]:
                    for a, b in product(before, after):
                        self._disjoin(a, b)
        for key, rows in self.follow.items():
            meta = self.calendar.follow_meta[key]
            intervals = [u.interval for u, *_ in rows]
            self.model.add_cumulative(intervals, [1] * len(rows), min(meta['capacity'], *(r[3] for r in rows)))
            self.model.add_cumulative(intervals, [r[2] for r in rows], min(meta['max_units'], *(r[4] for r in rows)))
            for i, (a, d, *_) in enumerate(rows):
                for b, e, *_ in rows[i + 1:]:
                    if d == e and (a.bundle != b.bundle or a.choice == b.choice):
                        self._disjoin(a, b, meta['headway_s'], fifo=True)
        for rows in self.corridors.values():
            for i, (a, d, _) in enumerate(rows):
                for b, e, _ in rows[i + 1:]:
                    if d != e and (a.bundle != b.bundle or a.choice == b.choice):
                        self._disjoin(a, b)


@dataclass(slots=True)
class _Execution:
    route: _Route
    chosen: object
    departure: object
    times: tuple
    finish: object


def _model(problem, engine, routes_by_vehicle, slots):
    model = cp_model.CpModel()
    calendar = _CalendarConstraints(model, engine)
    horizon = problem.horizon_s
    deliveries = [[] for _ in problem.od_demands]
    executions = []
    for vid, (member, routes, slot_count) in enumerate(zip(problem.fleet, routes_by_vehicle, slots, strict=True)):
        per_vehicle = []
        previous_by_finish = defaultdict(list)
        previous_end = 0
        previous_active = 1
        previous_next = 1
        for j in range(slot_count):
            choices = []
            by_finish = defaultdict(list)
            start = model.new_int_var(0, horizon, f'start_{vid}_{j}')
            finish = model.new_int_var(0, horizon, f'end_{vid}_{j}')
            active = model.new_bool_var(f'active_{vid}_{j}')
            model.add(active <= previous_active)
            model.add(start >= previous_end).only_enforce_if(active)
            model.add(start == 0).only_enforce_if(~active)
            model.add(finish == 0).only_enforce_if(~active)
            next_active = model.new_bool_var(f'next_{vid}_{j}') if j + 1 < slot_count else 0
            for route in routes:
                if (j == 0 and route.origin != member.start_node or
                        j > 0 and route.origin not in previous_by_finish):
                    continue
                selected = model.new_bool_var(f'route_{vid}_{j}_{len(choices)}')
                if j:
                    model.add(selected <= sum(previous_by_finish[route.origin]))
                if route.origin != member.home:
                    model.add(start == previous_end).only_enforce_if(selected)
                times = []
                clock = start
                offset = 0
                for action in route.actions:
                    if action.extra_wait_s:
                        size = model.new_int_var(action.seconds, action.seconds + action.extra_wait_s, 'wait')
                        end = model.new_int_var(0, horizon, 'after_wait')
                        model.add(end == clock + size).only_enforce_if(selected)
                        if action.seconds == 0:
                            occupied = model.new_bool_var('positive_wait')
                            model.add(occupied <= selected)
                            model.add(size >= 1).only_enforce_if(occupied)
                            model.add(size == 0).only_enforce_if(~occupied)
                        else:
                            occupied = selected
                    else:
                        size, end, occupied = action.seconds, clock + action.seconds, selected
                    if action.seconds or action.extra_wait_s:
                        calendar.add(action, clock, size, end, occupied, (vid, j), selected.index, member.vehicle_class,
                                     offset=offset if problem.event_compressed else None)
                    times.append((clock, end))
                    clock = end
                    offset += action.seconds
                model.add(clock == finish).only_enforce_if(selected)
                if route.finish != member.home:
                    hold = model.new_bool_var('terminal_hold')
                    model.add_implication(hold, selected)
                    if j + 1 < slot_count:
                        model.add_implication(hold, ~next_active)
                        model.add(finish == horizon).only_enforce_if(selected, ~hold, ~next_active)
                    else:
                        model.add(finish == horizon).only_enforce_if(selected, ~hold)
                    model.add(finish < horizon).only_enforce_if(hold)
                    action = _Action(node_resource(route.finish), 0, WAIT)
                    calendar.add(action, finish, horizon - finish, horizon, hold, (vid, j), selected.index,
                                 member.vehicle_class)
                choices.append(_Execution(route, selected, start, tuple(times), finish))
                deliveries[route.od].append(selected)
                by_finish[route.finish].append(selected)
            model.add(sum(c.chosen for c in choices) == active)
            if j:
                model.add(previous_next == active)
            elif member.start_node != member.home:
                idle = _Action(node_resource(member.start_node), horizon, WAIT)
                calendar.add(idle, 0, horizon, horizon, ~active, (vid, -1), -1, member.vehicle_class)
            per_vehicle.append(choices)
            previous_by_finish, previous_end, previous_active, previous_next = by_finish, finish, active, next_active
        if not slot_count and member.start_node != member.home:
            idle = _Action(node_resource(member.start_node), horizon, WAIT)
            calendar.add(idle, 0, horizon, horizon, model.new_constant(1), (vid, -1), -1, member.vehicle_class)
        executions.append(per_vehicle)
    calendar.finish()
    upper = min(sum(slots), sum(problem.job_limits) if problem.job_limits is not None else sum(slots))
    batches = model.new_int_var(0, upper // sum(problem.ratios), 'balanced_batches')
    recipe_quotients = []
    delivery_counts = []
    for i, terms in enumerate(deliveries):
        cap = min(upper, problem.job_limits[i]) if problem.job_limits is not None else upper
        delivered = model.new_int_var(0, cap, f'delivered_{i}')
        model.add(delivered == sum(terms))
        ratio = problem.ratios[i]
        quotient = model.new_int_var(0, cap // ratio, f'whole_recipes_{i}')
        model.add_division_equality(quotient, delivered, ratio)
        recipe_quotients.append(quotient)
        delivery_counts.append(delivered)
    model.add_min_equality(batches, recipe_quotients)
    multiplier = upper + 1
    objective = multiplier * batches + sum(delivery_counts)
    model.maximize(objective)
    return model, executions, multiplier, objective


def _decode(executions, solver):
    trajectories = []
    job_id = 0
    for vid, runs in enumerate(executions):
        tours = []
        for choices in runs:
            for execution in choices:
                if not solver.boolean_value(execution.chosen):
                    continue
                steps, events = [], []
                for action, (start, end) in zip(execution.route.actions, execution.times, strict=True):
                    duration = solver.value(end) - solver.value(start)
                    if duration or action.milestone == 'home':
                        milestone = WAIT if action.extra_wait_s and duration > 1 and not action.milestone else action.milestone
                        steps.append(Step(action.resource, duration, milestone))
                    if action.milestone in {'picked', 'delivered'}:
                        events.append(JobEvent(job_id, execution.route.od, action.milestone,
                                               action.resource.removeprefix('node:'), solver.value(end)))
                tours.append(TimedTour(solver.value(execution.departure), tuple(steps), tuple(events)))
                job_id += 1
        trajectories.append(VehicleTrajectory(vid, tuple(tours)))
    return tuple(trajectories)


def _warm_start(problem, model, executions):
    """Build a feasible closed-tour seed using a separate guarded calendar."""
    engine = _runtime(problem)
    calendar = engine.calendar
    ready = [0] * len(problem.fleet)
    tours = [[] for _ in problem.fleet]
    counts = Counter()
    selected_choices = set()
    cached_steps = {}
    limits = problem.job_limits or (sum(map(len, executions)),) * len(problem.od_demands)
    while True:
        eligible = sorted((i for i, cap in enumerate(limits) if counts[i] < cap),
                          key=lambda i: (counts[i] / problem.ratios[i], i))
        best = None
        for od in eligible:
            for vid, (member, runs) in enumerate(zip(problem.fleet, executions, strict=True)):
                j = len(tours[vid])
                if j == len(runs) or member.start_node != member.home:
                    continue
                for execution in runs[j]:
                    route = execution.route
                    if route.od != od or route.origin != member.home or route.finish != member.home:
                        continue
                    if route not in cached_steps:
                        cached_steps[route] = tuple(Step(a.resource, a.seconds, a.milestone) for a in route.actions
                                                    if a.seconds or a.milestone == 'home')
                    steps = cached_steps[route]
                    departure, _, bundle = calendar.plan(steps, ready[vid], f'{vid}:{j}', start_node=member.home,
                                                         latest_departure=problem.horizon_s - route.duration,
                                                         footprint=member.vehicle_class.footprint)
                    if bundle is None:
                        continue
                    finish = departure + route.duration
                    if best is None or (finish, vid, departure) < best[:3]:
                        try:
                            verify_guarded_trajectory(calendar, engine.topology, steps, depart=departure,
                                ready=ready[vid], owner=f'{vid}:{j}', start_node=member.home, end_node=member.home,
                                vehicle=member.vehicle_class, planned_epoch=calendar.epoch, claims=bundle,
                                router=engine.router, expected_dock_s=_dock_time(engine, engine.agents[vid]))
                        except TrajectoryRejected:
                            continue
                        best = finish, vid, departure, execution, bundle, steps
            if best is not None:
                break
        if best is None:
            break
        finish, vid, departure, execution, bundle, steps = best
        calendar.commit(bundle)
        selected_choices.add(execution.chosen.index)
        model.add_hint(execution.departure, departure)
        model.add_hint(execution.finish, finish)
        at, job_id = departure, sum(counts.values())
        events = []
        for step in steps:
            at += step.seconds
            if step.milestone in {'picked', 'delivered'}:
                events.append(JobEvent(job_id, execution.route.od, step.milestone,
                                       step.resource.removeprefix('node:'), at))
        tours[vid].append(TimedTour(departure, steps, tuple(events)))
        ready[vid] = finish
        counts[execution.route.od] += 1
    trajectories = tuple(VehicleTrajectory(vid, tuple(runs)) for vid, runs in enumerate(tours))
    replay = replay_and_verify_schedule(problem, trajectories)
    for runs in executions:
        for choices in runs:
            for execution in choices:
                model.add_hint(execution.chosen, int(execution.chosen.index in selected_choices))
    return trajectories, replay


def solve_exact_fixed_layout(problem: ExactFixedLayoutProblem, *, time_limit_s: float = 60) -> ExactFixedLayoutResult:
    """Maximize balanced batches, then unique deliveries, on one CP-SAT worker."""
    if not isfinite(time_limit_s) or time_limit_s <= 0:
        raise ValueError('The CP-SAT time budget must be positive and finite')
    started = perf_counter()
    engine = _runtime(problem)
    routes = tuple(_routes(problem, engine, vid) for vid in range(len(problem.fleet)))
    slots = tuple(min(problem.horizon_s // min((r.duration for r in options), default=problem.horizon_s + 1),
                      sum(problem.job_limits) if problem.job_limits is not None else problem.horizon_s,
                      problem.max_jobs_per_vehicle or problem.horizon_s) for options in routes)
    model, executions, multiplier, objective = _model(problem, engine, routes, slots)
    seed = seed_replay = None
    if all(member.start_node == member.home for member in problem.fleet):
        seed, seed_replay = _warm_start(problem, model, executions)
        model.add(objective >= seed_replay.batches * multiplier + sum(seed_replay.deliveries_by_od))
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    solver.parameters.max_time_in_seconds = float(time_limit_s)
    status = solver.solve(model)
    state = solver.status_name(status)
    if status == cp_model.MODEL_INVALID:
        raise ValueError(f'Invalid exact CP-SAT model: {model.validate()}')
    trajectories, replay = seed, seed_replay
    if status in (cp_model.FEASIBLE, cp_model.OPTIMAL):
        trajectories = _decode(executions, solver)
        replay = replay_and_verify_schedule(problem, trajectories)
        if round(solver.objective_value) != replay.batches * multiplier + sum(replay.deliveries_by_od):
            raise AssertionError('CP-SAT objective differs from independent replay')
    if seed_replay is not None and replay is not None and (
            seed_replay.batches, sum(seed_replay.deliveries_by_od)) > (replay.batches, sum(replay.deliveries_by_od)):
        raise AssertionError('CP-SAT returned an objective below its verified seed constraint')
    ceiling = replay is not None and problem.job_limits is not None and replay.deliveries_by_od == problem.job_limits
    # Even all simple paths omit walks that use a loop as a timed refuge.
    # The finite offer ceiling is independent of that path restriction.
    scope = 'restricted_problem_ub'
    trivial_batches = sum(slots) // sum(problem.ratios)
    offered_batches = _batch_count(problem.job_limits, problem.ratios) if problem.job_limits is not None else None
    if offered_batches is not None:
        trivial_batches = min(trivial_batches, offered_batches)
    cp_upper = floor(max(0, solver.best_objective_bound) / multiplier)
    upper = _jph(problem, min(trivial_batches, cp_upper) if status in (cp_model.FEASIBLE, cp_model.OPTIMAL)
                 else trivial_batches)
    gap = None if replay is None else ((upper - replay.l2_kit_jph) / upper if upper else 0.0)
    offer_ub = None if offered_batches is None else _jph(problem, offered_batches)
    return ExactFixedLayoutResult(state, upper, scope, gap, trajectories, replay, perf_counter() - started,
                                  solver.wall_time, slots, ceiling, offer_ub)
