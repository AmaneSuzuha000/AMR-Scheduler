"""Incremental RF-MARS production and drainable, guarded fleet execution."""

from bisect import bisect_left, insort
from collections import defaultdict
from copy import deepcopy
from dataclasses import asdict, dataclass, replace
from heapq import heappush
from math import ceil, dist, isfinite
from typing import Any

from amr_sched.algorithms.ca_sg_ladp import RollingHorizon, TourProposal
from amr_sched.algorithms.deta import DETA
from amr_sched.algorithms.headway_cbf import HeadwayCBF, ResourceState
from amr_sched.cvcr.snapshot import TaskSnapshot
from amr_sched.reservation import Interval, ReservationTable
from amr_sched.rf_mars.hetero_fleet import CLASSES, PAYLOAD_UNITS
from amr_sched.rf_mars.kitting_dag import (
    KITTING_PREDECESSORS, TURNAROUND_TARGET_S, Workload, calendar_kpis, make_workload,
)
from amr_sched.rf_mars.schema import BRANCHES, STAGES, Arc, Capacity, Node, Topology, Zone
from amr_sched.rf_mars.simulator import RunConfig, Simulator
from amr_sched.rf_mars.topologies import SCENARIOS, build_topology
from amr_sched.rust_reservation import RustReservationTable, is_rust_core_available

from .clock import ClockCheckpoint, VirtualClock
from .models import AlgorithmProvenance, freeze
from .scenario_loader import ScenarioSpec, _RAILWAY03_DOCKS, load_scenario
from .shift_takt import BayQueue, ShiftCalendar, critical_path, wagon_slack


@dataclass(frozen=True)
class _Claim:
    """A half-open lease on one exclusive resource in a guarded tour."""

    resource: str
    start: int
    end: int
    owner: str


class _GuardedCalendar:
    """Book complete tours from a reserved home berth to the same berth."""

    def __init__(self, closures, locks, table_type):
        self.locks = locks
        self.table_type = table_type
        self.table = table_type()
        self.bookings = defaultdict(list)
        self.closures = defaultdict(list)
        for closure in closures:
            self.closures[closure.resource].append((closure.start_s, closure.end_s))

    def resources(self, resource):
        """Return the segment or holding resource and its shared safety locks."""
        default = 1 if resource.startswith('lane:') else 0
        return ((resource, default), *self.locks.get(resource, ()))

    def _next_conflict(self, resource, start, end):
        """Find the first blocking lease using disjoint, sorted canonical ranges."""
        entries = self.bookings.get(resource, ())
        i = bisect_left(entries, (start,))
        if i and entries[i - 1][1] > start:
            return entries[i - 1][1]
        if i < len(entries) and entries[i][0] < end:
            return entries[i][1]

    def plan(self, steps, ready, owner):
        """Find a contiguous tour with a vacant exit at each timed step."""
        offset = 0
        needs = []
        for step in steps:
            if step.seconds:
                end = offset + step.seconds
                needs.extend((key, offset, end, end + gap) for key, gap in self.resources(step.resource))
                offset = end
        depart = ceil(ready)
        first_conflict = None
        while True:
            for resource, offset, end, padded in needs:
                start = depart + offset
                blocked_until = next((b for a, b in self.closures.get(resource, ())
                                      if a < depart + end and start < b), None)
                if blocked_until is None:
                    blocked_until = self._next_conflict(resource, start, depart + padded)
                if blocked_until is not None:
                    first_conflict = first_conflict or resource
                    depart = blocked_until - offset
                    break
            else:
                # Repeated uses of a shared lock on this tour may overlap its
                # own padding. Coalesce them before indexing or publishing.
                claims = []
                for key, a, _, b in sorted(needs):
                    if claims and claims[-1].resource == key and depart + a <= claims[-1].end:
                        claims[-1] = replace(claims[-1], end=max(claims[-1].end, depart + b))
                    else:
                        claims.append(_Claim(key, depart + a, depart + b, owner))
                return depart, first_conflict, tuple(claims)

    def commit(self, claims):
        """Publish all leases together after checking them against existing tours."""
        for claim in claims:
            if not self.table.is_node_free(claim.resource, Interval(claim.start, claim.end), 1):
                raise RuntimeError('Guarded tour changed before reservation commit')
        try:
            for claim in claims:
                self.table.reserve_node(claim.resource, Interval(claim.start, claim.end), claim.owner)
        except Exception:
            self.table.release_all(claims[0].owner)
            raise
        for claim in claims:
            insort(self.bookings[claim.resource], (claim.start, claim.end, claim.owner))

    def prune(self, now):
        """Remove only expired claims, including elapsed headway padding."""
        for resource, entries in self.bookings.items():
            self.bookings[resource] = [entry for entry in entries if entry[1] > now]
        self.table.purge_before(ceil(now))

    def restore(self, bookings):
        """Rebuild the selected backend from the same canonical lease records."""
        self.table = self.table_type()
        self.bookings = defaultdict(list, {key: list(values) for key, values in bookings.items()})
        for key, entries in self.bookings.items():
            for a, b, owner in entries:
                self.table.reserve_node(key, Interval(a, b), owner)


def _scenario_topology(scenario: ScenarioSpec, fleet_size: int):
    """Adapt scenario graphs and optional B7 conflict groups to RF-MARS facilities."""
    nodes = {r['id']: Node(r['id'], r['x'], r['y'], 'traffic', 'junction', Capacity(1, 3))
             for r in scenario.nodes}
    wheelset_docks = ('D_TEARDOWN_1', 'D_INSPECTION_0', 'D_PREP_IN', 'D_PRESS_IN', 'D_FINISHING_0', 'D_STORAGE')
    facilities = {
        'railway01': ('D_DISASSEMBLY', 'D_BOGIE', 'D_WHEELSET', 'D_COUPLER', 'D_BRAKE', 'D_ASSEMBLY'),
        **dict.fromkeys(('railway02', 'wheelset_workshop_v2', 'MAP-02 v2'), wheelset_docks),
    }
    # Railway-02 is a wheelset layout; its named docks are proxy RF-MARS facilities.
    fallback_stops = (*_RAILWAY03_DOCKS[:5], _RAILWAY03_DOCKS[0])
    if scenario.scenario_id in {'ring', 'grid', 'hub'}:
        # These traffic benchmarks have no authored service bays. Use stable
        # proxy stops on their own graph rather than silently running MAP01.
        endpoints = tuple(sorted(nodes)[:len(STAGES)])
    else:
        endpoints = facilities.get(scenario.scenario_id, fallback_stops)
        if not set(endpoints).issubset(nodes):
            endpoints = fallback_stops
    if len(endpoints) != len(STAGES):
        raise ValueError(f'{scenario.scenario_id} does not expose the required RF-MARS facilities')
    stops = dict(zip(STAGES, endpoints))
    if not set(stops.values()).issubset(nodes):
        raise ValueError(f'{scenario.scenario_id} does not expose the six RF-MARS facilities')
    arcs, paths = [], defaultdict(set)
    for edge in scenario.edges:
        source, target = edge['source'], edge['target']
        pair = sorted((source, target))
        physical = edge.get('physical_path_id', edge['id'])
        resource = f'lane:{physical}:{pair[0]}:{pair[1]}'
        length = edge.get('s1_m', 0) - edge.get('s0_m', 0)
        if length <= 0:
            a, b = nodes[source], nodes[target]
            length = max(0.1, dist((a.x, a.y), (b.x, b.y)))
        arcs.append(Arc(source, target, resource, length, edge.get('v_max_mps', 1), Capacity(1, 3)))
        paths[physical].add(resource)
        if edge['two_way']:
            arcs.append(replace(arcs[-1], source=target, target=source))

    locks = defaultdict(dict)
    groups = scenario.runtime_bundle.get('G3', {})
    for group in (*groups.get('exclusive_lock', ()), *groups.get('headway_following', ())):
        locks[group['id']].update({resource: ceil(group['headway_s'])
                                  for path in group['physical_path_ids'] for resource in paths[path]})
    by_lane = defaultdict(list)
    for group, resources in locks.items():
        for resource, gap in resources.items():
            by_lane[resource].append((f'group:{group}', gap))
    for first, second in groups.get('conflict_pairs', ()):
        key = f'conflict:{first}:{second}'
        for resource in locks[first].keys() | locks[second].keys():
            by_lane[resource].append((key, 0))

    anchors = [name for name in nodes if name.startswith('parking_charging_row_') and '__' not in name]
    if not anchors:
        anchors = sorted(stops.values())
    homes = []
    for i, anchor in enumerate(sorted(set(anchors))):
        parent = nodes[anchor]
        home = f'rf-mars-parking-{i}'
        count = ceil(fleet_size / len(set(anchors)))
        nodes[home] = Node(home, parent.x, parent.y, 'traffic', 'staging', Capacity(count, 3 * count))
        lane = f'lane:{home}'
        arc = Arc(anchor, home, lane, 2, 1, Capacity(1, 3))
        arcs.extend((arc, replace(arc, source=home, target=anchor)))
        homes.append(home)
    topology = Topology(scenario.scenario_id, (Zone('traffic', 'Traffic', 'traffic', ()),),
                        nodes, tuple(arcs), {key: (value,) for key, value in stops.items()}, tuple(homes))
    return topology, {key: tuple(sorted(values)) for key, values in by_lane.items()}


@dataclass(frozen=True)
class EngineCheckpoint:
    """In-process snapshot of the event frontier, mutable model and reservations."""

    clock: ClockCheckpoint
    model: dict[str, Any]
    bookings: dict
    owner: object


class RFMarsEngine(Simulator):
    """Run the existing four-branch RF-MARS model on a virtual clock."""

    def __init__(self, topology: str | Topology | ScenarioSpec = 'MAP01_v2',
                 workload: Workload | None = None, config: RunConfig = RunConfig(), *,
                 clock: VirtualClock | None = None, shift_calendar: ShiftCalendar | None = None,
                 reservation_backend: str = 'auto', headway=None, dispatch_policy=None, rolling_policy=None):
        """Resolve one guarded topology, shift calendar and reservation backend."""
        if config.policy != 'guarded':
            raise ValueError('The unified engine requires guarded execution')
        if reservation_backend not in {'auto', 'native', 'python_fallback'}:
            raise ValueError('Unknown reservation backend')
        native = reservation_backend != 'python_fallback' and is_rust_core_available()
        if reservation_backend == 'native' and not native:
            raise RuntimeError('Rust reservation core is unavailable')
        self.backend = 'native' if native else 'python_fallback'
        self.fallback_reason = (None if native else 'forced by configuration' if reservation_backend ==
                                'python_fallback' else 'Rust reservation core is unavailable')
        locks = {}
        if isinstance(topology, str):
            topology = load_scenario(topology)
        if isinstance(topology, ScenarioSpec):
            if topology.scenario_id in SCENARIOS or topology.scenario_id == 'workshop':
                name = 'MAP01_v2' if topology.scenario_id == 'workshop' else topology.scenario_id
                graph = build_topology(name)
                if sum(graph.nodes[n].capacity.slots for n in graph.staging) < config.fleet_size:
                    graph = build_topology(name, staging_slots=ceil(config.fleet_size / len(graph.staging)))
                topology = graph
            else:
                topology, locks = _scenario_topology(topology, config.fleet_size)
        # A topology may name each direction separately. Keep opposing traffic
        # exclusive even in that case, independent of the lane IDs supplied.
        directions = defaultdict(set)
        for arc in topology.arcs:
            directions[arc.source, arc.target].add(arc.resource)
        for (source, target), forward in sorted(directions.items()):
            reverse = directions.get((target, source))
            if source < target and reverse and forward != reverse:
                for lane in sorted(forward | reverse):
                    locks[lane] = (*locks.get(lane, ()), (f'opposing:{source}:{target}', 1))
        self._arc_endpoints = {(arc.resource, arc.source): arc.target for arc in topology.arcs}
        self.clock = clock or VirtualClock()
        if self.clock.now_s != 0:
            raise ValueError('Engine clock must start at zero')
        self.shift_calendar = shift_calendar or ShiftCalendar.preset(24)
        workload = workload if workload is not None else make_workload(config.seed)
        workload = replace(workload, wagons=tuple(replace(w, release_s=self.shift_calendar.next_open(w.release_s))
                                                  for w in workload.wagons))
        self._headway = HeadwayCBF() if headway is None else headway
        self._dispatch_policy = DETA() if dispatch_policy is None else dispatch_policy
        self._rolling_policy = RollingHorizon() if rolling_policy is None else rolling_policy
        self._checkpoint_owner = object()
        self._active_resources = {}
        self._entry_history = {}
        self.headway_violations = 0
        self.tour_departures = {}
        self.tour_returns = {}
        self.process_intervals = []
        self.event_log = []
        self._event_sequence = 0
        super().__init__(topology, workload, config)
        self.calendar = _GuardedCalendar(self.closures, locks, RustReservationTable if native else ReservationTable)

    @property
    def provenance(self):
        """Identify the backend that actually checked the reservations."""
        return AlgorithmProvenance('L2', 'rf_mars_guarded_reservations', '1', self.backend,
                                   self.fallback_reason, seed=self.config.seed)

    @property
    def next_event_s(self):
        """Return the next production or transport event timestamp."""
        return self.events[0][0] if self.events else None

    def step(self, dt_s):
        """Advance by a logical duration and return the current state."""
        if not isfinite(dt_s) or dt_s <= 0:
            raise ValueError('Tick duration must be finite and positive')
        return self.step_to(self.clock.now_s + dt_s)

    def step_to(self, target_s):
        """Process all model events through the target in stable order."""
        self._advance_to(target_s)
        return self.snapshot()

    def _advance_to(self, target_s):
        self.clock.validate_target(target_s)
        if target_s > self.config.horizon_s:
            raise ValueError('Target exceeds the engine horizon')
        while self.events and self.events[0][0] <= target_s:
            now = self.events[0][0]
            self._advance_clock(now)
            self._settle()
        self._advance_clock(target_s)

    def _advance_clock(self, target_s):
        elapsed = target_s - self.now
        self.lane_agv_seconds += self.moving * elapsed
        self.wagon_seconds += self.active_wagons * elapsed
        self.now = target_s
        self.clock.advance_to(target_s)

    def run(self, until_s=None):
        """Advance through the same event path used by step and return the committed view."""
        return self.step_to(self.config.horizon_s if until_s is None else until_s)

    def checkpoint(self):
        """Capture model callbacks, occupancy, and canonical lease data in process."""
        state = {key: value for key, value in vars(self).items() if key not in self._shared_state()}
        return EngineCheckpoint(self.clock.checkpoint(), deepcopy(state, {id(self): self}),
                                deepcopy(dict(self.calendar.bookings)), self._checkpoint_owner)

    def restore(self, checkpoint):
        """Restore the model and logical frontier without switching providers."""
        if checkpoint.owner is not self._checkpoint_owner:
            raise ValueError('Checkpoint belongs to a different engine')
        self.calendar.restore(checkpoint.bookings)
        vars(self).update(deepcopy(checkpoint.model, {id(self): self}))
        self.clock.restore(checkpoint.clock)

    @staticmethod
    def _shared_state():
        return {'topology', 'router', 'clock', 'calendar', 'sequence', '_checkpoint_owner',
                '_headway', '_dispatch_policy', '_rolling_policy', '_arc_endpoints'}

    def _at(self, time, callback, *args):
        heappush(self.events, (time, self._event_sequence, callback, args))
        self._event_sequence += 1

    def _start_process(self, stage, facility):
        key = stage, facility
        queue = self.facility_queues[key]
        if key in self.facility_busy or not queue:
            return
        now = self.shift_calendar.next_open(self.now)
        if now > self.now:
            self._at(now, self._start_process, stage, facility)
            return
        wagon = queue.popleft()
        self.facility_busy.add(key)
        if stage == 'disassembly':
            wagon.disassembly_start_s = self.now
            duration = wagon.spec.disassembly_s
        elif stage == 'assembly':
            wagon.start_assembly(self.now)
            duration = wagon.spec.assembly_s
        else:
            wagon.branches[stage].service_start_s = self.now
            duration = wagon.spec.service_s[BRANCHES.index(stage)]
        finish = self.shift_calendar.add_work(self.now, duration)
        self.process_intervals.append((wagon.spec.id, stage, facility, self.now, finish))
        self.event_log.append((self.now, 'process_start', wagon.spec.id, stage, facility))
        self._at(finish, self._end_process, wagon, stage, facility)

    def _end_process(self, wagon, stage, facility):
        self.event_log.append((self.now, 'process_end', wagon.spec.id, stage, facility))
        super()._end_process(wagon, stage, facility)

    def _dispatch(self):
        self.dirty = False
        if not self.idle or not self.pending:
            return
        self.dispatch_events += 1
        jobs = sorted(self.pending.values(), key=lambda job: (job.released_s, job.due_s, job.id))
        agents = [self.agents[i] for i in sorted(self.idle)]
        estimates = {}
        costs = {(agent.id, job.id): cost for agent in agents for job in jobs
                 if (cost := self._cost(agent, job, estimates)) is not None}
        requests = self._dispatch_policy.propose(self.now, jobs, agents, costs)
        if requests:
            self.calendar.prune(self.now)
        for request in requests:
            self._assign(self.agents[request.carrier_id], self.pending[request.job_id])

    def _assign(self, agent, job):
        steps = self._route(agent, job)
        owner = str(job.id)
        depart, conflict, claims = self.calendar.plan(steps, self.now, owner)
        primary = TourProposal(tuple(steps), depart, conflict, claims)
        alternate = None
        if depart > self.now and self.config.route_alternatives and conflict and conflict.startswith('lane:'):
            alternative = self._route(agent, job, banned=conflict)
            if alternative and alternative != steps:
                other, other_conflict, alternative_claims = self.calendar.plan(alternative, self.now, owner)
                alternate = TourProposal(tuple(alternative), other, other_conflict, alternative_claims)
        task = TaskSnapshot(owner, job.origin, job.destination, job.released_s, job.due_s, 'pending',
                            pickup_step=job.picked_s, complete_step=job.delivered_s)
        selected = self._rolling_policy.propose(primary, alternate, task=task, now_s=self.now)
        if selected is not primary and (alternate is None or selected is not alternate):
            raise ValueError('Rolling policy proposed an uncertified tour')
        self.route_alternates_selected += int(selected != primary)
        depart, steps = selected.depart_s, selected.steps
        self.calendar.commit(selected.claims)
        self.idle.remove(agent.id)
        del self.pending[job.id]
        self.max_dispatch_wait = max(self.max_dispatch_wait, self.now - job.released_s)
        job.assigned_s, job.agent = self.now, agent.id
        agent.job, agent.steps, agent.index = job, steps, -1
        agent.waiting_since, agent.visited, agent.repeated = self.now, set(), False
        self.guard_delayed += int(depart > self.now)
        self._at(depart, self._depart, agent)
        self.event_log.append((self.now, 'assigned', job.id, agent.id))

    def _depart(self, agent):
        self.tour_departures[agent.job.id] = self.now
        self.event_log.append((self.now, 'departure', agent.job.id, agent.id))
        self._guarded_next(agent)

    def _begin_step(self, agent, step):
        if step.milestone == 'home':
            self.tour_returns[agent.job.id] = self.now
            self.event_log.append((self.now, 'home', agent.job.id, agent.id))
        elif step.seconds:
            states = []
            for resource, gap in self.calendar.resources(step.resource):
                cleared, last = self._entry_history.get(resource, (None, None))
                leased = any(start <= self.now and self.now + step.seconds + gap <= end and owner == str(agent.job.id)
                             for start, end, owner in self.calendar.bookings[resource])
                states.append(ResourceState(resource, self._active_resources.get(resource), cleared, last,
                                            gap, leased and not self.active_closures[step.resource]))
            if not self._headway.allows(agent.id, self.now, states):
                # Every intermediate stop is covered by the complete tour. Abort the
                # transaction if its invariant fails rather than entering unleased space.
                raise AssertionError(f'Headway gate denied guarded entry to {step.resource}')
            for state in states:
                self._active_resources[state.resource] = agent.id
            self.event_log.append((self.now, 'MotionGrant', agent.job.id, agent.id, step.resource))
        super()._begin_step(agent, step)

    def _exit(self, agent):
        if agent.index >= 0 and agent.steps and agent.steps[agent.index].seconds:
            for resource, _ in self.calendar.resources(agent.resource):
                assert self._active_resources.pop(resource) == agent.id
                self._entry_history[resource] = self.now, agent.id
        super()._exit(agent)

    def _finish_step(self, agent, step):
        if step.milestone:
            self.event_log.append((self.now, step.milestone, agent.job.id, agent.id))
        super()._finish_step(agent, step)

    def _duration(self, wagon, stage):
        if stage in BRANCHES:
            return wagon.spec.service_s[BRANCHES.index(stage)]
        return getattr(wagon.spec, stage + '_s')

    def _dag_durations(self, wagon):
        durations = {stage: self._duration(wagon, stage) for stage in STAGES}
        for branch in BRANCHES:
            durations[f'{branch}.service'] = durations.pop(branch)
            for phase, origin, target in (('outbound', 'disassembly', branch), ('return', branch, 'assembly')):
                a, b = self._wagon_facility(origin, wagon), self._wagon_facility(target, wagon)
                options = [distance + 2 * c.dock_s for c in CLASSES
                           if c.permits(branch, PAYLOAD_UNITS[branch])
                           and (distance := self.router.distance(c, a, b)) is not None]
                durations[f'{branch}.{phase}'] = min(options, default=float('inf'))
        return durations

    def _carrier_view(self, agent):
        """Publish the occupied node or the endpoints of the active road segment."""
        node_id = agent.resource.removeprefix('node:')
        view = dict(id=f'rf-agv-{agent.id}', vehicle_class=agent.vehicle.name, resource=agent.resource,
                    transport_id=agent.job.id if agent.job else None)
        if agent.resource.startswith('node:'):
            node = self.topology.nodes[node_id]
            return dict(view, node_id=node.id, xy=(node.x, node.y))
        previous = agent.steps[agent.index - 1].resource.removeprefix('node:')
        target = self._arc_endpoints[agent.resource, previous]
        return dict(view, source_node_id=previous, target_node_id=target)

    def snapshot(self):
        """Build a detached immutable observation of the current engine frontier."""
        now = self.now
        stations = []
        slack = []
        active = {(stage, bay): end for _, stage, bay, _, end in self.process_intervals if now < end}
        paths = {w.spec.id: self._dag_durations(w) for w in self.wagons.values() if w.spec.release_s <= now}
        critical = {w: critical_path(KITTING_PREDECESSORS, d) for w, d in paths.items()
                    if all(isfinite(value) for value in d.values())}
        for stage in STAGES:
            for bay in self.topology.facilities[stage]:
                queue = self.facility_queues.get((stage, bay), ())
                stations.append(dict(id=bay, stage=stage, queue=tuple(w.spec.id for w in queue),
                                     busy_until_s=active.get((stage, bay))))
                queued = 0
                for wagon in queue:
                    durations = paths[wagon.spec.id]
                    if stage == 'disassembly':
                        downstream = critical[wagon.spec.id].lower_bound_s - durations[stage] if wagon.spec.id in critical else None
                    elif stage == 'assembly':
                        downstream = 0
                    else:
                        downstream = durations[f'{stage}.return'] + durations['assembly']
                    work = self._duration(wagon, stage)
                    if downstream is not None and isfinite(downstream):
                        slack.append(wagon_slack(self.shift_calendar, str(wagon.spec.id), stage,
                                                due_s=wagon.spec.release_s + TURNAROUND_TARGET_S, arrival_s=now,
                                                bays=(BayQueue(bay, active.get((stage, bay), now), queued),),
                                                service_s=work, downstream_s=downstream, now_s=now))
                    queued += work
        delivered = {branch: sum(job.component == branch and job.delivered_s is not None for job in self.jobs)
                     for branch in BRANCHES}
        shift = calendar_kpis(self.wagons.values(), self.shift_calendar, 0, now,
                              busy_intervals=((a, b) for _, _, _, a, b in self.process_intervals),
                              capacity=len(stations))
        unfinished = [job.id for job in self.pending.values()
                      if not any(self._cost(agent, job, {}) is not None for agent in self.agents)]
        return freeze(dict(
            sim_time_s=now, next_event_s=self.next_event_s, fleet_size=len(self.agents),
            safety=dict(conflicting_occupancy=self.collisions, headway_violations=self.headway_violations),
            liveness=dict(unresolved_internal_deadlocks=len(self.monitor.closed),
                          stalled_routes=unfinished, pending_transports=len(self.pending),
                          active_tours=len(self.agents) - len(self.idle)),
            lines=tuple(dict(id=branch, delivered=delivered[branch],
                             queued=sum(j.component == branch for j in self.pending.values())) for branch in BRANCHES),
            carriers=tuple(self._carrier_view(a) for a in self.agents),
             #
                                
            stations=stations, wagons=[asdict(w) for w in self.wagons.values() if w.spec.release_s <= now],
            transports=[dict(asdict(j), departed_s=self.tour_departures.get(j.id),
                             returned_home_s=self.tour_returns.get(j.id)) for j in self.jobs],
            process_intervals=self.process_intervals, events=self.event_log,
            reservations={key: [e for e in values if e[1] > now] for key, values in self.calendar.bookings.items()
                          if any(e[1] > now for e in values)},
            shift=asdict(shift), shift_calendar=asdict(self.shift_calendar),
            critical_paths={str(key): asdict(value) for key, value in critical.items()},
            queue_slack=[asdict(s) for s in slack],
            minimum_slack=asdict(min(slack, key=lambda s: (s.slack_s, s.wagon_id, s.station_id))) if slack else None,
        ))
