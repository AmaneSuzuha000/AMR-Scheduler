"""Event-driven coupling of process queues, compatible dispatch and audited road execution."""

from collections import Counter, defaultdict, deque
from dataclasses import asdict, dataclass
from hashlib import sha256
import heapq
import itertools
import json

import numpy as np
from scipy.optimize import linear_sum_assignment

from .hetero_fleet import CLASSES, PAYLOAD_UNITS, VehicleClass, fleet_mix
from .kitting_dag import DAY_S, TURNAROUND_TARGET_S, WagonState, Workload, kpis
from .schema import BRANCHES, EVIDENCE_LEVEL, STAGES, Topology, node_resource
from .traffic import LivenessMonitor, ReservationCalendar, RoadRouter, Step, sample_closures


@dataclass(frozen=True)
class RunConfig:
    fleet_size: int = 12
    policy: str = "guarded"
    horizon_s: int = DAY_S
    seed: int = 2001
    starvation_s: int = 1800
    route_alternatives: bool = True
    record_trace: bool = False

    def __post_init__(self):
        if min(self.fleet_size, self.horizon_s, self.starvation_s) < 1:
            raise ValueError("Positive fleet size, horizon and starvation threshold required")
        if self.policy not in {"local", "guarded"}:
            raise ValueError("Policy must be local or guarded")


@dataclass
class Transport:
    id: int
    component: str
    origin: str
    destination: str
    released_s: int
    due_s: int
    phase: str
    wagon: int | None = None
    assigned_s: int | None = None
    agent: int | None = None
    loading_started_s: int | None = None
    picked_s: int | None = None
    unloading_started_s: int | None = None
    delivered_s: int | None = None

    @property
    def payload(self):
        return PAYLOAD_UNITS[self.component]


@dataclass
class _Agent:
    id: int
    vehicle: VehicleClass
    home: str
    resource: str
    job: Transport | None = None
    steps: tuple[Step, ...] = ()
    index: int = -1
    waiting_since: int | None = None
    visited: set[str] | None = None
    repeated: bool = False
    legs: int = 0


class Simulator:
    def __init__(self, topology: Topology, workload: Workload, config: RunConfig = RunConfig()):
        if config.policy == "guarded":
            neighbors = defaultdict(set)
            for arc in topology.arcs:
                neighbors[arc.source].add(arc.target)
                neighbors[arc.target].add(arc.source)
            facility_nodes = {dock for bays in topology.facilities.values() for dock in bays}
            if not topology.staging or any(len(neighbors[home]) != 1 or home in facility_nodes
                                            for home in topology.staging):
                raise ValueError("Guarded tours require dedicated off-road staging leaves")
        self.topology = topology
        self.workload = workload
        self.config = config
        self.now = 0
        self.sequence = itertools.count()
        self.events = []
        self.router = RoadRouter(topology)
        self.closures = sample_closures(topology, config.seed, config.horizon_s)
        self.calendar = ReservationCalendar(topology, self.closures)
        self.active_closures = Counter()
        self.crossing_started = {}
        self.pending_crossings = []
        self.occupancy_trace = [] if config.record_trace else None
        self.monitor = LivenessMonitor(config.starvation_s)
        self.occupants = defaultdict(dict)
        self.traffic_counts = Counter()
        self.blocked_count = Counter()
        self.blocked_pairs = set()
        self.footprint_blocks = set()
        self.dispatch_events = 0
        self.collisions = 0
        self.capability_violations = 0
        self.guard_delayed = 0
        self.route_alternates_selected = 0
        self.peak_moving = 0
        self.peak_committed = 0
        self.max_dispatch_wait = 0
        self.lane_agv_seconds = 0
        self.active_wagons = 0
        self.wagon_seconds = 0
        self.moving = 0
        self.ready = set()
        self.guarded_moves = []
        self.agents = self._place(self._fleet_mix(config.fleet_size))
        self.idle = set(range(config.fleet_size))
        self.initial_on_road = sum(a.home not in topology.staging for a in self.agents)
        self.wagons = {w.id: WagonState(w) for w in workload.wagons if w.release_s < config.horizon_s}
        ordered = sorted(self.wagons.values(), key=lambda w: (w.spec.release_s, w.spec.id))
        self.wagon_index = {w.spec.id: i for i, w in enumerate(ordered)}
        self.facility_queues = defaultdict(deque)
        self.facility_busy = set()
        self.jobs = []
        self.pending = {}
        self.dirty = False
        self.started = False
        for wagon in ordered:
            self._at(wagon.spec.release_s, self._enqueue_process, wagon, "disassembly")
        for move in sorted(workload.background, key=lambda m: (m.release_s, m.id)):
            if move.release_s < config.horizon_s:
                self._at(move.release_s, self._background, move)
        for item in self.closures:
            self._at(item.start_s, self._closure, item, 1)
            self._at(item.end_s, self._closure, item, -1)

    def _at(self, time, callback, *args):
        heapq.heappush(self.events, (time, next(self.sequence), callback, args))

    def _fleet_mix(self, size):
        return fleet_mix(size)

    def _place(self, classes):
        homes = self.topology.staging
        if not homes:
            order = {"wait_area": 0, "intersection": 1, "service_dock": 2, "station": 3}
            homes = tuple(n.id for n in sorted(self.topology.nodes.values(),
                                             key=lambda n: (order.get(n.kind, 4), n.id)))
        agents = [None] * len(classes)
        for i in sorted(range(len(classes)), key=lambda a: (-classes[a].footprint, a)):
            vehicle = classes[i]
            if self.topology.staging:
                # Pack large classes first and spread staging assignments across entrances.
                eligible = sorted(homes, key=lambda home: len(self.occupants[node_resource(home)]))
            else:
                eligible = homes
            for home in eligible:
                resource = node_resource(home)
                if self._has_room(resource, i, vehicle.footprint):
                    agents[i] = _Agent(i, vehicle, home, resource)
                    self._enter(agents[i], resource)
                    break
            else:
                raise ValueError(f"Fleet of {len(classes)} cannot be initialized with these berth capacities")
        return agents

    def _has_room(self, resource, agent_id, footprint):
        occupants = self.occupants[resource]
        current_footprint = occupants.get(agent_id, 0)
        count = len(occupants) + int(agent_id not in occupants)
        return self.topology.resources[resource].fits(count, sum(occupants.values()) - current_footprint + footprint)

    def _enter(self, agent, resource):
        # Authoritative occupancy audit, independent of the calendar and the dispatch score.
        occupancy = self.occupants[resource]
        if agent.id in occupancy or not self._has_room(resource, agent.id, agent.vehicle.footprint):
            self.collisions += 1
            raise AssertionError(f"Occupancy overlap at {resource}, t={self.now}")
        occupancy[agent.id] = agent.vehicle.footprint
        if self.occupancy_trace is not None:
            self.occupancy_trace.append((self.now, agent.id, resource, agent.vehicle.footprint))
        agent.resource = resource
        if resource.startswith("lane:"):
            self.moving += 1
            self.peak_moving = max(self.peak_moving, self.moving)
            self.traffic_counts[resource] += 1
            agent.legs += 1

    def _exit(self, agent):
        del self.occupants[agent.resource][agent.id]
        if self.occupancy_trace is not None:
            self.occupancy_trace.append((self.now, agent.id, agent.resource, 0))
        if agent.resource.startswith("lane:"):
            self.moving -= 1

    def _closure(self, closure, delta):
        self.active_closures[closure.resource] += delta
        if delta == 1 and closure.kind == "moving_obstacle":
            self.pending_crossings.append(closure)

    def _admit_crossings(self):
        for closure in self.pending_crossings[:]:
            if self.now >= closure.end_s:
                self.pending_crossings.remove(closure)
            elif not self.occupants[closure.resource] and not any(
                    other.resource == closure.resource and self.now < other.end_s for other in self.crossing_started):
                self.crossing_started[closure] = self.now
                self.pending_crossings.remove(closure)

    def _facility(self, stage, index):
        facilities = self.topology.facilities[stage]
        return facilities[index % len(facilities)]

    def _wagon_facility(self, stage, wagon):
        return self._facility(stage, self.wagon_index[wagon.spec.id])

    def _enqueue_process(self, wagon, stage):
        if stage == "disassembly":
            self.active_wagons += 1
        facility = self._wagon_facility(stage, wagon)
        self.facility_queues[stage, facility].append(wagon)
        self._start_process(stage, facility)

    def _start_process(self, stage, facility):
        key = stage, facility
        queue = self.facility_queues[key]
        if key in self.facility_busy or not queue:
            return
        wagon = queue.popleft()
        self.facility_busy.add(key)
        if stage == "disassembly":
            wagon.disassembly_start_s = self.now
            duration = wagon.spec.disassembly_s
        elif stage == "assembly":
            wagon.start_assembly(self.now)
            duration = wagon.spec.assembly_s
        else:
            wagon.branches[stage].service_start_s = self.now
            duration = wagon.spec.service_s[BRANCHES.index(stage)]
        self._at(self.now + duration, self._end_process, wagon, stage, facility)

    def _end_process(self, wagon, stage, facility):
        self.facility_busy.remove((stage, facility))
        self._start_process(stage, facility)
        if stage == "disassembly":
            wagon.disassembly_end_s = self.now
            for component in BRANCHES:
                self._create_job(component, facility, self._wagon_facility(component, wagon), "outbound", wagon)
        elif stage == "assembly":
            wagon.completed_s = self.now
            self.active_wagons -= 1
        else:
            wagon.branches[stage].service_end_s = self.now
            self._create_job(stage, facility, self._wagon_facility("assembly", wagon), "return", wagon)

    def _background(self, move):
        main = self._facility("disassembly" if move.outbound else "assembly", move.facility_index)
        branch = self._facility(move.component, move.facility_index)
        source, target = (main, branch) if move.outbound else (branch, main)
        self._create_job(move.component, source, target, "background")

    def _create_job(self, component, origin, destination, phase, wagon=None):
        wagon_id = wagon.spec.id if wagon else None
        deadline = (wagon.spec.release_s if wagon else self.now) + TURNAROUND_TARGET_S
        job = Transport(len(self.jobs), component, origin, destination, self.now, deadline, phase, wagon_id)
        self.pending[job.id] = job
        self.jobs.append(job)
        self.dirty = True

    def _route(self, agent, job, banned=None):
        stops = (agent.home, job.origin, job.destination, agent.home)
        steps = []
        for phase, (source, target) in enumerate(zip(stops, stops[1:])):
            path = self.router.path(agent.vehicle, source, target, banned)
            if path is None:
                return None
            for arc in path:
                steps.append(Step(arc.resource, self.router.arc_time(agent.vehicle, arc)))
                if arc.target != target:
                    steps.append(Step(node_resource(arc.target), 1))
            if phase < 2:
                stages = ("picked", "delivered")
                steps.append(Step(node_resource(target), agent.vehicle.dock_s, stages[phase]))
            else:
                steps.append(Step(node_resource(target), 0, "home"))
        return tuple(steps)

    def _tour_duration(self, agent, job, estimate_cache):
        vehicle = agent.vehicle
        if not vehicle.permits(job.component, job.payload):
            return None
        key = vehicle, agent.home, job.origin, job.destination
        if key not in estimate_cache:
            stops = agent.home, job.origin, job.destination, agent.home
            legs = [self.router.distance(vehicle, a, b) for a, b in zip(stops, stops[1:])]
            estimate_cache[key] = None if None in legs else sum(legs) + 2 * vehicle.dock_s
        return estimate_cache[key]

    def _cost(self, agent, job, estimate_cache):
        estimate = self._tour_duration(agent, job, estimate_cache)
        if estimate is None:
            return None
        smallest_cap = min(c.capacity for c in CLASSES if c.permits(job.component, job.payload))
        return estimate + 18 * (agent.vehicle.capacity - smallest_cap)

    def _dispatch(self):
        self.dirty = False
        if not self.idle or not self.pending:
            return
        self.dispatch_events += 1
        agents = [self.agents[i] for i in sorted(self.idle)]
        jobs = sorted(self.pending.values(), key=lambda j: (j.due_s, j.phase == "background", j.id))
        estimates = {}
        candidates = []
        for row, agent in enumerate(agents):
            for column, job in enumerate(jobs):
                estimate = self._cost(agent, job, estimates)
                if estimate is not None:
                    candidates.append((row, column, estimate + 10 * column))
        if not candidates:
            return
        # The dummy penalty dominates the entire finite assignment objective, maximizing cardinality first.
        penalty = (1 + max(cost for _, _, cost in candidates)) * (1 + len(agents))
        costs = np.full((len(agents), len(jobs) + len(agents)), 2 * penalty, dtype=np.int64)
        costs[:, len(jobs):] = penalty
        for row, column, cost in candidates:
            costs[row, column] = cost
        rows, columns = linear_sum_assignment(costs)
        matches = sorted((column, row) for row, column in zip(rows, columns) if costs[row, column] < penalty)
        if self.config.policy == "guarded":
            self.calendar.prune(self.now)
        for column, row in matches:
            self._assign(agents[row], jobs[column])

    def _assign(self, agent, job):
        if not agent.vehicle.permits(job.component, job.payload):
            self.capability_violations += 1
            raise AssertionError("Assignment violates the heterogeneous capability matrix")
        self.idle.remove(agent.id)
        del self.pending[job.id]
        self.max_dispatch_wait = max(self.max_dispatch_wait, self.now - job.released_s)
        job.assigned_s, job.agent = self.now, agent.id
        agent.job = job
        agent.steps = self._route(agent, job)
        agent.index = -1
        agent.waiting_since = self.now
        agent.visited = set()
        agent.repeated = False
        if self.config.policy == "local":
            self.ready.add(agent.id)
            return
        units = agent.vehicle.footprint
        depart, conflict = self.calendar.earliest(agent.steps, self.now, units)
        if (depart > self.now and self.config.route_alternatives and conflict and conflict.startswith("lane:")):
            alternative = self._route(agent, job, banned=conflict)
            if alternative and alternative != agent.steps:
                alternative_time, _ = self.calendar.earliest(alternative, self.now, units)
                eta = lambda t, steps: t + sum(step.seconds for step in steps)
                if eta(alternative_time, alternative) < eta(depart, agent.steps):
                    depart, agent.steps = alternative_time, alternative
                    self.route_alternates_selected += 1
        self.guard_delayed += int(depart > self.now)
        self.calendar.add(agent.steps, depart, units)
        self._at(depart, self._guarded_next, agent)

    def _guarded_next(self, agent):
        self._exit(agent)
        self.guarded_moves.append(agent)

    def _closure_admission_exempt(self, agent, step) -> bool:
        """R2 P0.4 hook: allow a controlled reverse-evacuation step to re-enter the
        corridor that was just sealed *for that carrier*.  Base runtime never exempts."""
        return False

    def _begin_step(self, agent, step):
        if self.active_closures[step.resource] and not self._closure_admission_exempt(agent, step):
            raise AssertionError(f"Admission during closure of {step.resource}")
        agent.index += 1
        self._enter(agent, step.resource)
        agent.waiting_since = None
        if step.milestone:
            if step.milestone == "home":
                agent.job = None
                agent.steps = ()
                self.idle.add(agent.id)
                self.dirty = True
                return
            if step.milestone == "picked":
                agent.job.loading_started_s = self.now
            elif step.milestone == "delivered":
                agent.job.unloading_started_s = self.now
        self._at(self.now + step.seconds, self._finish_step, agent, step)
        if step.resource in agent.visited:
            agent.repeated = True
        agent.visited.add(step.resource)

    def _finish_step(self, agent, step):
        if step.milestone:
            job = agent.job
            agent.visited.clear()
            agent.repeated = False
            if step.milestone == "picked":
                job.picked_s = self.now
            elif step.milestone == "delivered":
                job.delivered_s = self.now
                if job.wagon is not None:
                    wagon = self.wagons[job.wagon]
                    branch = wagon.branches[job.component]
                    if job.phase == "outbound":
                        branch.outbound_arrival_s = self.now
                        self._enqueue_process(wagon, job.component)
                    else:
                        branch.returned_s = self.now
                        if wagon.joined_s() is not None:
                            self._enqueue_process(wagon, "assembly")
        if self.config.policy == "guarded":
            self._guarded_next(agent)
        else:
            agent.waiting_since = self.now
            self.ready.add(agent.id)

    def _try_local_moves(self):
        while self.ready:
            advanced = False
            for aid in sorted(self.ready, key=lambda i: (self.agents[i].waiting_since, i)):
                agent = self.agents[aid]
                step = agent.steps[agent.index + 1]
                if not self._has_room(step.resource, aid, agent.vehicle.footprint) or self.active_closures[step.resource]:
                    continue
                self.ready.remove(aid)
                self._exit(agent)
                self._begin_step(agent, step)
                advanced = True
            if not advanced:
                return

    def _observe(self):
        waiting = {a.id: a.waiting_since for a in self.agents if a.waiting_since is not None}
        graph = {}
        active_blocks = set()
        active_unit_blocks = set()
        for aid in sorted(self.ready):
            agent = self.agents[aid]
            resource = agent.steps[agent.index + 1].resource
            if self.active_closures[resource]:
                active_blocks.add((aid, f"closure:{resource}"))
                continue
            occupancy = self.occupants[resource]
            graph[aid] = set(occupancy) - {aid}
            active_blocks.add((aid, resource))
            if len(graph[aid]) + 1 <= self.topology.resources[resource].slots:
                active_unit_blocks.add((aid, resource))
        for _, resource in active_blocks - self.blocked_pairs:
            self.blocked_count[resource] += 1
        self.blocked_pairs = active_blocks
        self.footprint_blocks.update(active_unit_blocks)
        self.monitor.observe(self.now, graph=graph, waiting=waiting,
                             requests={aid: (self.agents[aid].resource,
                                             self.agents[aid].steps[self.agents[aid].index + 1].resource)
                                       for aid in graph},
                             livelocked=(a.id for a in self.agents if a.job and a.repeated and a.id not in self.ready))
        self.peak_committed = max(self.peak_committed, len(self.agents) - len(self.idle))

    def _settle(self):
        while True:
            while self.events and self.events[0][0] == self.now:
                _, _, callback, args = heapq.heappop(self.events)
                callback(*args)
            moves, self.guarded_moves = self.guarded_moves, []
            for agent in sorted(moves, key=lambda a: a.id):
                self._begin_step(agent, agent.steps[agent.index + 1])
            if self.dirty:
                self._dispatch()
            if self.config.policy == "local":
                self._try_local_moves()
            if not self.dirty and (not self.events or self.events[0][0] != self.now):
                break
        self._admit_crossings()
        self._observe()

    def run(self):
        if self.started:
            raise ValueError("Construct a fresh Simulator for each run")
        self.started = True
        horizon = self.config.horizon_s
        while self.events and self.events[0][0] <= horizon:
            time = self.events[0][0]
            self.lane_agv_seconds += self.moving * (time - self.now)
            self.wagon_seconds += self.active_wagons * (time - self.now)
            self.now = time
            self._settle()
        self.lane_agv_seconds += self.moving * (horizon - self.now)
        self.wagon_seconds += self.active_wagons * (horizon - self.now)
        return self._result()

    def _result(self):
        horizon = self.config.horizon_s
        wagons = list(self.wagons.values())
        delivered = Counter(job.phase for job in self.jobs if job.delivered_s is not None)
        dock_duration_violations = sum(
            (job.picked_s is not None and job.picked_s - job.loading_started_s != self.agents[job.agent].vehicle.dock_s)
            + (job.delivered_s is not None and job.delivered_s - job.unloading_started_s != self.agents[job.agent].vehicle.dock_s)
            for job in self.jobs
        )
        per_class = {c.name: {"fleet": sum(a.vehicle == c for a in self.agents),
                             "drove": sum(a.vehicle == c and a.legs > 0 for a in self.agents)} for c in CLASSES}
        trace = {"wagons": [asdict(wagon) for wagon in wagons], "jobs": [asdict(job) for job in self.jobs]}
        trace_json = json.dumps(trace, sort_keys=True, separators=(",", ":"))
        system_kpis = kpis(wagons, horizon)
        law = system_kpis["little_law"]
        law["event_integrated_wagon_seconds"] = self.wagon_seconds
        if self.wagon_seconds != law["wagon_seconds"] or self.active_wagons != system_kpis["unfinished_wagons"]:
            raise AssertionError("Event-integrated WIP disagrees with per-wagon accounting")
        result = {
            "evidence_level": EVIDENCE_LEVEL, "topology": self.topology.name,
            "config": asdict(self.config), "classes": per_class,
            "safety": {"collisions": self.collisions, "capacity_violations": self.collisions,
                       "capability_violations": self.capability_violations,
                       "docking_duration_violations": dock_duration_violations,
                       "kitting_precedence_violations": sum(w.precedence_violations() for w in wagons)},
            "liveness": self.monitor.report(horizon),
            "system_kpis": system_kpis,
            "traffic": {
                "initial_on_road": self.initial_on_road,
                "initial_home_nodes": len({a.home for a in self.agents}),
                "peak_committed_agents": self.peak_committed, "peak_on_corridors": self.peak_moving,
                "lane_agv_seconds": self.lane_agv_seconds, "corridor_entries": sum(self.traffic_counts.values()),
                "corridor_entries_by_resource": dict(sorted(self.traffic_counts.items())),
                "distinct_agents_moved": sum(a.legs > 0 for a in self.agents),
                "dispatch_batches": self.dispatch_events, "reservation_delays": self.guard_delayed,
                "reservation_alternates": self.route_alternates_selected,
                "resource_wait_episodes": dict(sorted(self.blocked_count.items())),
                "distinct_agent_resource_footprint_blocks": len(self.footprint_blocks),
                "max_queue_wait_s": max([self.max_dispatch_wait, *(horizon - j.released_s for j in self.pending.values())]),
                "transports_released": len(self.jobs), "transports_assigned": sum(j.agent is not None for j in self.jobs),
                "transports_delivered": sum(delivered.values()), "delivered_by_phase": dict(delivered),
                "closures": [{**asdict(closure), **({"obstacle_admitted_s": self.crossing_started.get(closure)}
                              if closure.kind == "moving_obstacle" else {})} for closure in self.closures],
                "obstacle_crossings_admitted": len(self.crossing_started),
                "reservation_closure_conflicts": self.calendar.closure_conflicts,
                "closure_deferrals": sum(count for resource, count in self.blocked_count.items()
                                         if resource.startswith("closure:")),
            },
            "trace_sha256": sha256(trace_json.encode()).hexdigest(),
        }
        if self.config.record_trace:
            result["trace"] = {**trace, "occupancy_events": self.occupancy_trace}
        return result


def simulate(topology: Topology, workload: Workload, config: RunConfig = RunConfig()) -> dict:
    return Simulator(topology, workload, config).run()


def relaxed_wagon_oracle(topology: Topology, workload: Workload, config: RunConfig) -> dict:
    """Optimistic critical path with prepositioning, no interference and no facility queues."""
    classes = tuple(dict.fromkeys(fleet_mix(config.fleet_size)))
    router = RoadRouter(topology)
    observed = sorted((w for w in workload.wagons if w.release_s < config.horizon_s),
                      key=lambda w: (w.release_s, w.id))
    mature, on_time, completed = 0, 0, 0
    lower_bounds = []
    for i, wagon in enumerate(observed):
        facilities = {stage: topology.facilities[stage][i % len(topology.facilities[stage])] for stage in STAGES}

        def fastest(component, origin, dest):
            times = [router.distance(c, origin, dest) + 2 * c.dock_s - 1
                     for c in classes if c.permits(component, PAYLOAD_UNITS[component])
                     and router.distance(c, origin, dest) is not None]
            return min(times, default=float("inf"))

        critical = max(fastest(component, facilities["disassembly"], facilities[component])
                       + service + fastest(component, facilities[component], facilities["assembly"])
                       for component, service in zip(BRANCHES, wagon.service_s))
        bound = wagon.disassembly_s + critical + wagon.assembly_s
        lower_bounds.append(bound if bound != float("inf") else None)
        if wagon.release_s + TURNAROUND_TARGET_S <= config.horizon_s:
            mature += 1
            on_time += int(bound <= TURNAROUND_TARGET_S)
        completed += int(wagon.release_s + bound <= config.horizon_s)
    return {"deadline_eligible": mature, "within_3h_upper_bound": on_time,
            "completion_upper_bound": completed, "per_wagon_lower_bound_s": lower_bounds}
