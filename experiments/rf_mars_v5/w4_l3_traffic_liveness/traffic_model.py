"""W4 event-driven RF-MARS road controller using the W2 process and dispatch model."""

from collections import Counter, defaultdict, deque
from copy import deepcopy
from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import count
import random
from time import perf_counter_ns

import numpy as np

from amr_sched.rf_mars.hetero_fleet import CLASSES
from amr_sched.rf_mars.kitting_dag import DAY_S, BackgroundMove, Workload, make_workload
from amr_sched.rf_mars.schema import Arc, BRANCHES, Capacity, node_resource
from amr_sched.rf_mars.simulator import RunConfig, Simulator
from amr_sched.rf_mars.topologies import build_topology
from amr_sched.rf_mars.traffic import wait_for_components

EPOCH = 60
AGE_CAP = 180
DEADLOCK_S = 60
LIVEL_TICK = 30
CONTROLLED = ('PDG_Tarjan_DeadlockGuard', 'Oracle_Joint', 'Oracle_OneGate',
              'CMAES_OnlineGuidance', 'SharedField_Supervised', 'SharedField_RL03',
              'RL03_GatesOnly', 'RL03_PriorityOnly', 'Guard_FIFO', 'Guard_Unmetered')
FEATURES = 15


@dataclass(frozen=True)
class RoadStep:
    resource: str
    seconds: int
    milestone: str = ''
    arc: object = None
    escape: bool = False

    def __deepcopy__(self, memo):
        return self


@lru_cache(maxsize=128)
def layout(workshop, fleet, regime, variant):
    topo = build_topology(workshop, staging_slots=28 if workshop == 'Workshop-B' else None)
    pairs = sorted({tuple(sorted((a.source, a.target))) for a in topo.arcs
                    if a.source.startswith('aisle_') and a.target.startswith('aisle_')})
    if workshop == 'Workshop-B':
        narrow = pairs if regime == 'coupled' else [pairs[2]]
    else:
        narrow = [pair for pair in pairs if (pair[0].startswith('aisle_0_') and
                  pair[1].startswith('aisle_0_')) or pair in
                  [('aisle_0_2', 'aisle_1_2'), ('aisle_1_2', 'aisle_2_2')]]
        if regime == 'single':
            narrow = [('aisle_0_2', 'aisle_0_3')]
    wide_shared = set()
    if variant:
        # Two orientations of an unseen static capacity perturbation.
        wide_shared = {pair for i, pair in enumerate(narrow) if (i + variant) % 2 == 0}
        if workshop == 'Workshop-F' and regime == 'coupled':
            narrow = sorted(set(narrow) | {('aisle_1_3', 'aisle_1_4'), ('aisle_0_3', 'aisle_1_3')})
    arcs = []
    for arc in topo.arcs:
        pair = tuple(sorted((arc.source, arc.target)))
        if pair in pairs:
            name = 'lane:' + '--'.join(pair)
            if pair not in narrow:
                name += ':+' if arc.source == pair[0] else ':-'
            slots = 2 if pair in wide_shared else 1
            arc = replace(arc, resource=name, capacity=Capacity(slots, 3 * slots))
        arcs.append(arc)
    nodes = dict(topo.nodes)
    if variant and workshop == 'Workshop-F':
        for name in ('aisle_0_2', 'aisle_1_3') if variant == 1 else ('aisle_0_3', 'aisle_1_2'):
            nodes[name] = replace(nodes[name], capacity=Capacity(2, 5))
    if workshop == 'Workshop-B':
        for name in [key for key in nodes if key.startswith('aisle_')]:
            nodes[name] = replace(nodes[name], capacity=Capacity(2, 5) if variant and name ==
                                  ('aisle_0_2' if variant == 1 else 'aisle_0_3') else Capacity(2, 6))
    # Physical emergency waiting berths are common to every arm. Ordinary shortest
    # paths never use these degree-one leaves.
    for name, node in tuple(nodes.items()):
        if node.kind == 'staging':
            continue
        refuge = 'refuge:' + name
        nodes[refuge] = replace(node, id=refuge, x=node.x + 3, y=node.y - 3, kind='emergency_refuge',
                                capacity=Capacity(4, 12))
        arcs.append(Arc(name, refuge, 'lane:refuge_out:' + name, 4.3, 0.8, Capacity(1, 3)))
        arcs.append(Arc(refuge, name, 'lane:refuge_in:' + name, 4.3, 0.8, Capacity(1, 3)))
    return replace(topo, arcs=tuple(arcs), nodes=nodes), tuple(narrow)


@lru_cache(maxsize=64)
def workload(seed):
    base = make_workload(seed)
    rng = random.Random(f'W4 demand {seed}')
    burst = []
    for wave in range(6):
        for i in range(84):
            start = wave * 10800 + (0 if i < 54 else 3600)
            offset = rng.randrange(800 if i < 54 else 1350)
            bias = (0.76 if wave % 2 == 0 else 0.29) if i < 54 else 0.50
            component = rng.choices(BRANCHES, weights=(3, 2, 2, 3))[0]
            burst.append(BackgroundMove(84 * wave + i, start + offset, component,
                                        rng.random() < bias, rng.randrange(12)))
    return Workload(base.wagons, tuple(burst))


class TrafficSimulator(Simulator):
    def __init__(self, workshop, fleet, seed, regime='coupled', variant=0,
                 arm='PDG_Tarjan_DeadlockGuard', weights=None, train=False,
                 rng_seed=0, horizon=DAY_S, oracle_examples=False):
        topology, gates = layout(workshop, fleet, regime, variant)
        super().__init__(topology, workload(seed), RunConfig(fleet, 'local', horizon, seed))
        self.arm = arm
        self.guard = arm in CONTROLLED or arm == 'Guard_ResolveOnly'
        self.escrow = arm in CONTROLLED or arm == 'Guard_PreventOnly'
        self.road_limit = (10 if workshop == 'Workshop-B' else 60) if self.escrow and arm != 'Guard_Unmetered' else fleet
        self.on_road = set()
        self.crossed_leg = defaultdict(set)
        self.pibt = arm == 'PIBT_Baseline'
        self.gates = gates
        self.gate_ids = {'lane:' + '--'.join(pair): i for i, pair in enumerate(gates)}
        self.main = {a.resource for a in topology.arcs if a.source.startswith('aisle_') and
                     a.target.startswith('aisle_')}
        self.route_cache = {}
        self.ready_at = None
        self.lane_direction = {}
        self.tokens = defaultdict(dict)
        self.token_for = {}
        self.request = {}
        self.offer_history = defaultdict(deque)
        self.offer_counts = defaultdict(Counter)
        self.wait_max = Counter()
        self.telemetry = Counter()
        self.flow = Counter()
        self.escape_flow = Counter()
        self.escrow_blocks = set()
        self.active_cycles = {}
        self.ended_cycles = []
        self.dead_count = 0
        self.resolved_count = 0
        self.guard_resolved = 0
        self.escape_attempts = 0
        self.escape_successes = 0
        self.parked = {}
        self._res_ver = defaultdict(int)
        self._agent_ver = defaultdict(int)
        self._pibt_fail_cache = {}
        self._yield_cache = {}
        self._node_step_cache = {name: RoadStep(node_resource(name), 1) for name in topology.nodes}
        self._res_cap = {res: (cap.slots, cap.units) for res, cap in topology.resources.items()}
        self.pibt_attempted = {}
        self.recent_repair = {}
        self.repair_tries = {}
        self.last_credit = set()
        self.livelock_until = {}
        self.last_livetime = 0
        self.livelock_ticks = 0
        self.livelock_agent_ticks = 0
        self.next_tick = 0
        self.action = np.zeros(len(gates), dtype=int)
        self.priority_mode = 0
        self.field_score = None
        self.edge_cost = None
        self.recent_flow = np.zeros((len(gates), 2))
        self.last_flow = self.recent_flow.copy()
        self.weights = None if weights is None else np.asarray(weights, dtype=float)
        self.train = train
        self.rng = np.random.default_rng(rng_seed)
        self.examples = []
        self.trajectory = []
        self.epoch_summary = None
        self.last_reward = None
        self.last_oracle = -600
        self.oracle_examples = oracle_examples
        self.oracle_audit = Counter()
        self.branch = False
        self.branch_end = None
        self.latency = []
        self.road_epochs = 0
        self.latency_road = []
        self.max_ready = 0
        self.max_distinct_classes_active = 0
        self.names = tuple(topology.nodes)
        self.node_index = {name: i for i, name in enumerate(self.names)}
        self.gate_ends = np.array([[self.node_index[a], self.node_index[b]] for a, b in gates])
        neighbors = [sorted({self.node_index[arc.target] for arc in topology.outgoing[name]})
                     for name in self.names]
        degree = max(map(len, neighbors))
        self.neighbor_index = np.array([ns + [i] * (degree - len(ns)) for i, ns in enumerate(neighbors)])
        self.node_slots = np.array([topology.nodes[name].capacity.slots for name in self.names])
        self.out_arcs = {name: {arc.target: arc for arc in arcs} for name, arcs in topology.outgoing.items()}

    def _background(self, move):
        main = self._facility('disassembly' if move.outbound else 'assembly', move.facility_index)
        cross = 3 * (1 + move.id % 3) if self.topology.name == 'Workshop-F' and move.id % 5 != 0 else 0
        branch = self._facility(move.component, move.facility_index + cross)
        source, target = (main, branch) if move.outbound else (branch, main)
        self._create_job(move.component, source, target, 'background')

    def _cost(self, agent, job, estimate_cache):
        cost = super()._cost(agent, job, estimate_cache)
        return None if cost is None else max(1, cost - (30 if not agent.legs else 0))

    def _waypoint(self, agent):
        job = agent.job
        if job.picked_s is None:
            return job.origin, 'picked'
        if job.delivered_s is None:
            return job.destination, 'delivered'
        return agent.home, 'home'

    def _route_segment(self, vehicle, source, target, milestone):
        key = vehicle, source, target, milestone
        if key not in self.route_cache:
            path = self.router.path(vehicle, source, target)
            if path is None:
                raise AssertionError('Disconnected compatible road segment')
            plan = []
            for arc in path:
                plan.append(RoadStep(arc.resource, self.router.arc_time(vehicle, arc), arc=arc))
                last = arc.target == target
                plan.append(RoadStep(node_resource(arc.target),
                                     (0 if milestone == 'home' else vehicle.dock_s) if last else 1,
                                     milestone if last else ''))
            if not plan:
                plan.append(RoadStep(node_resource(target), 0 if milestone == 'home' else vehicle.dock_s,
                                     milestone))
            self.route_cache[key] = tuple(plan)
        return self.route_cache[key]

    def _route(self, agent, job, banned=None):
        return (self._route_segment(agent.vehicle, agent.home, job.origin, 'picked') +
                self._route_segment(agent.vehicle, job.origin, job.destination, 'delivered') +
                self._route_segment(agent.vehicle, job.destination, agent.home, 'home'))

    def _continuation(self, agent, source):
        job = agent.job
        if job.picked_s is None:
            return self._route_segment(agent.vehicle, source, job.origin, 'picked') + self._route_after_pick(agent)
        if job.delivered_s is None:
            return self._route_segment(agent.vehicle, source, job.destination, 'delivered') + self._route_home(agent)
        return self._route_segment(agent.vehicle, source, agent.home, 'home')

    def _route_after_pick(self, agent):
        return (self._route_segment(agent.vehicle, agent.job.origin, agent.job.destination, 'delivered') +
                self._route_home(agent))

    def _route_home(self, agent):
        return self._route_segment(agent.vehicle, agent.job.destination, agent.home, 'home')

    def _next(self, aid):
        a = self.agents[aid]
        return a.steps[a.index + 1]

    @staticmethod
    def _direction(arc):
        return int(arc.source > arc.target)

    def _cohort(self, resource, direction):
        history, counts = self.offer_history[resource], self.offer_counts[resource]
        while history and history[0][0] <= self.now - 600:
            _, old = history.popleft()
            counts[old] -= 1
        minority = counts[direction] < counts[1 - direction]
        history.append((self.now, direction))
        counts[direction] += 1
        return minority

    def _register(self):
        for aid in sorted(self.ready):
            step = self._next(aid)
            if step.resource in self.gate_ids and aid not in self.request:
                direction = self._direction(step.arc)
                minority = self._cohort(step.resource, direction)
                self.request[aid] = (step.resource, direction, self.now, minority)
                self.telemetry['gate_requests'] += 1
                self.telemetry['minority_requests'] += int(minority)

    def _close_request(self, aid, admitted):
        info = self.request.pop(aid, None)
        if info is not None:
            _, _, since, minority = info
            wait = self.now - since
            suffix = 'admitted' if admitted else 'detoured'
            self.telemetry['gate_' + suffix] += 1
            self.wait_max['gate'] = max(self.wait_max['gate'], wait)
            if minority:
                self.telemetry['minority_' + suffix] += 1
                self.telemetry['minority_over_cap'] += int(wait >= AGE_CAP)
                self.wait_max['minority'] = max(self.wait_max['minority'], wait)

    def _room(self, aid, step, virtual=None):
        footprint = self.agents[aid].vehicle.footprint
        resource = step.resource
        occupants = self.occupants[resource] if virtual is None else virtual.get(resource, self.occupants[resource])
        arc = step.arc
        if arc is not None:
            if footprint > arc.max_vehicle_units:
                return False
            if occupants:
                step_dir = 1 if arc.source > arc.target else 0
                directions = self.lane_direction.get(resource)
                for other in occupants:
                    if other == aid:
                        continue
                    if directions is not None and other in directions:
                        odir = directions[other]
                    elif virtual is not None and other in self.ready:
                        nxt_arc = self.agents[other].steps[self.agents[other].index + 1].arc
                        odir = (1 if nxt_arc.source > nxt_arc.target else 0) if nxt_arc is not None else step_dir
                    else:
                        odir = step_dir
                    if odir != step_dir:
                        return False
        if occupants:
            in_occ = aid in occupants
            slots = len(occupants) + (0 if in_occ else 1)
            units = sum(occupants.values()) - (occupants[aid] if in_occ else 0) + footprint
        else:
            slots = 1
            units = footprint
        tokens = self.tokens.get(resource)
        if tokens:
            for other, value in tokens.items():
                if other != aid and other not in occupants:
                    slots += 1
                    units += value
        cap_s, cap_u = self._res_cap[resource]
        return slots <= cap_s and units <= cap_u

    def _node_step(self, name):
        return self._node_step_cache[name]

    def _needs_token(self, step):
        return step.arc is not None and (step.escape or (self.escrow and
               len(self.arc_directions[step.resource]) > 1))

    @property
    def arc_directions(self):
        if not hasattr(self, '_arc_directions'):
            directions = defaultdict(set)
            for arc in self.topology.arcs:
                directions[arc.resource].add(arc.source)
            self._arc_directions = directions
        return self._arc_directions

    def _allow(self, aid, step):
        if aid not in self.on_road and step.arc is not None and len(self.on_road) >= self.road_limit:
            return False
        if not self._room(aid, step):
            return False
        if aid in self.parked and step.arc is not None and step.arc.source.startswith('refuge:'):
            onward = self.parked[aid]
            if not self._room(aid, onward):
                return False
            if self._needs_token(onward) and not self._room(aid, self._node_step(onward.arc.target)):
                return False
        if self._needs_token(step):
            return self._room(aid, self._node_step(step.arc.target))
        return True

    def _token(self, aid, node):
        self.token_for[aid] = node
        self.tokens[node][aid] = self.agents[aid].vehicle.footprint
        self._res_ver[node] += 1

    def _exit(self, agent):
        res = agent.resource
        super()._exit(agent)
        self._res_ver[res] += 1

    def _begin_step(self, agent, step):
        super()._begin_step(agent, step)
        self._res_ver[step.resource] += 1
        self._agent_ver[agent.id] += 1

    def _dispatch(self):
        before = set(self.ready)
        super()._dispatch()
        for aid in self.ready - before:
            self._agent_ver[aid] += 1
            self._res_ver[self.agents[aid].resource] += 1

    def _move(self, aid, step, new_steps=None):
        agent = self.agents[aid]
        normal = new_steps is None
        assert self._allow(aid, step), (self.now, aid, agent.resource, step)
        if normal and agent.resource.startswith('lane:'):
            prev = agent.steps[agent.index]
            if prev.resource in self.main:
                key = (prev.resource, self._direction(prev.arc))
                if prev.escape:
                    self.escape_flow[key] += 1
                elif key not in self.crossed_leg[aid]:
                    self.crossed_leg[aid].add(key)
                    self.flow[key] += 1
                    self.telemetry['loaded_crossings'] += int(agent.job.picked_s is not None and
                                                             agent.job.delivered_s is None)
        if step.arc is not None and self._needs_token(step):
            self._token(aid, node_resource(step.arc.target))
        if agent.resource.startswith('lane:'):
            del self.lane_direction[agent.resource][aid]
            if aid in self.token_for and step.arc is None:
                tok_node = self.token_for.pop(aid)
                del self.tokens[tok_node][aid]
                self._res_ver[tok_node] += 1
        if new_steps is not None:
            agent.steps, agent.index = new_steps, -1
        if aid in self.request:
            self._close_request(aid, normal and step.resource in self.gate_ids)
        self.ready.remove(aid)
        self._exit(agent)
        self._begin_step(agent, step)
        if step.arc is not None:
            signs = self.lane_direction.setdefault(step.resource, {})
            signs[aid] = self._direction(step.arc)
            if len(set(signs.values())) != 1:
                self.collisions += 1
                raise AssertionError('Opposing use of a shared lane envelope')
        self.telemetry['physical_transitions'] += 1
        if aid in self.parked and step == self.parked[aid] and new_steps is None:
            self.parked.pop(aid)
        self.last_credit.add(aid)
        if step.arc is not None:
            self.on_road.add(aid)
            self.telemetry['peak_on_road'] = max(self.telemetry['peak_on_road'], len(self.on_road))
        if step.milestone:
            if step.milestone == 'home':
                self.on_road.discard(aid)
            self.crossed_leg.pop(aid, None)
            self.livelock_until.pop(aid, None)
        if agent.repeated and step.arc is not None:
            self.livelock_until[aid] = self.now + 2 * LIVEL_TICK

    def _yield_options(self, aid, step, *, build_plan=True):
        agent = self.agents[aid]
        if not agent.resource.startswith('node:') or step.milestone:
            return ()
        source = agent.resource[5:]
        target = self._waypoint(agent)[0]
        if not build_plan:
            key = (agent.vehicle.name, source, target, step.arc)
            cached = self._yield_cache.get(key)
            if cached is not None:
                return cached
        options = []
        for arc in self.topology.outgoing[source]:
            if arc == step.arc or arc.target.startswith('refuge:'):
                continue
            distance = self.router.distance(agent.vehicle, arc.target, target)
            if distance is None:
                continue
            departure = RoadStep(arc.resource, self.router.arc_time(agent.vehicle, arc), arc=arc, escape=True)
            plan = ((departure, self._node_step(arc.target)) + self._continuation(agent, arc.target)) if build_plan else arc
            refuge = self.topology.nodes[arc.target].kind in {'staging', 'approach', 'service_dock'}
            options.append((not refuge, distance, arc.target, departure, plan))
        result = tuple((departure, plan) for _, _, _, departure, plan in sorted(options))
        if not build_plan:
            self._yield_cache[key] = result
        return result

    def _pibt_move(self, aid):
        cached = self._pibt_fail_cache.get(aid)
        if cached is not None:
            req_res, req_ag, bt_delta = cached
            if (all(self._res_ver[r] == v for r, v in req_res)
                    and all(self._agent_ver[a] == v for a, v in req_ag)):
                if bt_delta:
                    self.telemetry['pibt_backtracks'] += bt_delta
                return False
        desired_root = self._next(aid)
        if self._allow(aid, desired_root):
            self._move(aid, desired_root)
            return True
        bt_before = self.telemetry['pibt_backtracks']
        virtual = {}
        planned = {}
        directions = []
        budget = 20
        touched_res = {self.agents[aid].resource, desired_root.resource}
        if desired_root.arc is not None:
            touched_res.add(node_resource(desired_root.arc.target))
        touched_ag = {aid}

        def assign(child, parents):
            nonlocal budget
            budget -= 1
            if budget < 0 or len(parents) >= 6:
                return False
            agent = self.agents[child]
            touched_ag.add(child)
            touched_res.add(agent.resource)
            desired = self._next(child)
            options = ((desired, None),)
            if parents:
                options += self._yield_options(child, desired, build_plan=False)
            for step, reroute_arc in options:
                checkpoint = len(directions)
                target = step.resource
                touched_res.add(target)
                if step.arc is not None:
                    touched_res.add(node_resource(step.arc.target))
                for blocker in sorted(virtual.get(target, self.occupants[target])):
                    touched_ag.add(blocker)
                    if self._room(child, step, virtual):
                        break
                    if blocker in self.ready and blocker not in parents and blocker not in planned and blocker != child:
                        assign(blocker, parents | {child})
                # Inherited side moves reserve only their cell at the time of execution. Their
                # exit escrow is checked now and again when they are physically applied.
                exit_free = not self._needs_token(step) or self._room(child, self._node_step(step.arc.target), virtual)
                if self._room(child, step, virtual) and exit_free:
                    origin_map = virtual.setdefault(agent.resource, dict(self.occupants[agent.resource]))
                    target_map = virtual.setdefault(target, dict(self.occupants[target]))
                    if target == agent.resource:
                        return True
                    origin_map.pop(child)
                    target_map[child] = agent.vehicle.footprint
                    planned[child] = step, reroute_arc
                    directions.append(child)
                    return True
                while len(directions) > checkpoint:
                    other = directions.pop()
                    prev, _ = planned.pop(other)
                    occupant = self.agents[other]
                    virtual[prev.resource].pop(other)
                    virtual[occupant.resource][other] = occupant.vehicle.footprint
                    self.telemetry['pibt_backtracks'] += 1
            return False

        if assign(aid, set()):
            advanced = False
            for child in directions:
                step, reroute_arc = planned[child]
                if self._allow(child, step):
                    plan = None if reroute_arc is None else (
                        (step, self._node_step(reroute_arc.target)) + self._continuation(self.agents[child], reroute_arc.target)
                    )
                    self._move(child, step, plan)
                    advanced = True
                    self.telemetry['pibt_inherited_moves'] += int(child != aid)
            return advanced
        self._pibt_fail_cache[aid] = (
            tuple((r, self._res_ver[r]) for r in touched_res),
            tuple((a, self._agent_ver[a]) for a in touched_ag),
            self.telemetry['pibt_backtracks'] - bt_before,
        )
        return False

    def _base_priority(self, aid):
        a = self.agents[aid]
        lane_exit = a.resource.startswith('lane:')
        age = self.now - a.waiting_since
        return (10000 * lane_exit + 1000 * (age >= AGE_CAP) + min(age, AGE_CAP) * 1.4
                + 14 * (a.job.wagon is not None) + 10 * (a.job.delivered_s is None and a.job.picked_s is not None))

    def _priority_delta(self, aid, step):
        if not self.priority_mode:
            return 0.0
        a = self.agents[aid]
        if self.priority_mode == 1:
            bonus = 20 * (not a.resource[5:].startswith('staging_')) + 4 * a.vehicle.footprint
        else:
            bonus = 28 * (a.job.wagon is not None) + 18 * (a.job.picked_s is not None and a.job.delivered_s is None)
        if self.field_score is not None and step.arc is not None:
            u, v = self.node_index[step.arc.source], self.node_index[step.arc.target]
            bonus += 8 * float(np.clip(self.field_score[u, self.priority_mode - 1] -
                                       self.field_score[v, self.priority_mode - 1], -3, 3))
        if self.edge_cost is not None and step.arc is not None and step.resource in self.gate_ids:
            bonus -= 12 * self.edge_cost[self.gate_ids[step.resource], self._direction(step.arc)]
        return bonus

    def _queues(self):
        queues = defaultdict(lambda: ([], []))
        for aid, (resource, direction, since, _) in self.request.items():
            if aid in self.ready:
                queues[resource][direction].append((aid, self.now - since))
        return queues

    def _pressure(self, waiting, arc):
        destination = node_resource(arc.target)
        cap = self.topology.resources[destination]
        pressure = len(self.occupants[destination]) / cap.slots
        if arc.target.startswith('aisle_'):
            outgoing = [a for a in self.topology.outgoing[arc.target] if a.target.startswith('aisle_')
                        and a.target != arc.source]
            if outgoing:
                pressure += 0.5 * sum(len(self.occupants.get(a.resource, ())) / a.capacity.slots
                                      for a in outgoing) / len(outgoing)
        return len(waiting) + 0.35 * sum(self.agents[aid].vehicle.footprint for aid, _ in waiting) \
            + 0.006 * max(age for _, age in waiting) - 1.5 * pressure

    def _gate_permissions(self, options, queues):
        if self.pibt or self.arm == 'Guard_FIFO':
            return set()
        denied = set()
        for resource, both in queues.items():
            i = self.gate_ids[resource]
            if self.arm == 'Fixed_Phase_Batch':
                direction = (self.now // 90 + i) % 2
                denied.update(aid for aid, _ in both[1 - direction] if aid in options)
                continue
            feasible = [[(aid, age) for aid, age in waiting if aid in options] for waiting in both]
            if not all(feasible):
                if self.action[i] and all(both):
                    preferred = int(self.action[i]) - 1
                    other = 1 - preferred
                    if (not feasible[preferred] and feasible[other] and
                            max(age for _, age in feasible[other]) < 18):
                        denied.update(aid for aid, _ in feasible[other])
                        self.telemetry['brief_directional_holds'] += 1
                continue
            ages = [max(age for _, age in waiting) for waiting in feasible]
            scores = [self._pressure(waiting, options[eligible[0][0]].arc)
                      for waiting, eligible in zip(both, feasible)]
            base = max(range(2), key=lambda d: (scores[d], ages[d], -d))
            if max(ages) >= AGE_CAP:
                direction = max(range(2), key=lambda d: (ages[d], scores[d], -d))
                self.telemetry['age_cap_arbitrations'] += 1
            elif self.edge_cost is not None:
                direction = max(range(2), key=lambda d: (scores[d] - self.edge_cost[i, d], ages[d], -d))
            elif self.action[i]:
                direction = int(self.action[i]) - 1
            else:
                direction = base
            self.telemetry['contested_gate_arbitrations'] += 1
            self.telemetry['gate_overrides'] += int(max(ages) < AGE_CAP and direction != base)
            denied.update(aid for aid, _ in feasible[1 - direction])
        return denied

    def _traffic_pass(self):
        self._register()
        advanced = True
        while self.ready and advanced:
            advanced = False
            if self.pibt:
                ids = sorted(self.ready, key=lambda i: (-self._base_priority(i), i))
                signature = (tuple(ids), self.telemetry['physical_transitions'])
                for aid in ids:
                    if aid in self.ready and self.pibt_attempted.get(aid) != signature:
                        self.pibt_attempted[aid] = signature
                        advanced |= self._pibt_move(aid)
                continue
            options = {aid: self._next(aid) for aid in self.ready}
            options = {aid: step for aid, step in options.items() if self._allow(aid, step)}
            denied = self._gate_permissions(options, self._queues())
            candidates = [aid for aid in options if aid not in denied]
            base = sorted(candidates, key=lambda a: (-self._base_priority(a), a))
            order = base if self.priority_mode == 0 else sorted(candidates, key=lambda a: (
                -self._base_priority(a) - self._priority_delta(a, options[a]), a))
            self.telemetry['changed_first_priority'] += int(bool(base) and order[0] != base[0])
            for aid in order:
                step = options[aid]
                if self._allow(aid, step):
                    self._move(aid, step)
                    advanced = True

    def _resource_blockers(self, aid, step):
        if self._room(aid, step):
            return set()
        return (set(self.occupants[step.resource]) | set(self.tokens.get(step.resource, {}))) - {aid}

    def _wait_graph(self):
        graph = {}
        for aid in sorted(self.ready):
            step = self._next(aid)
            blockers = self._resource_blockers(aid, step)
            if self._needs_token(step):
                exit_step = self._node_step(step.arc.target)
                exit_blockers = self._resource_blockers(aid, exit_step)
                if exit_blockers:
                    if not self.branch:
                        self.escrow_blocks.add((aid, exit_step.resource))
                    blockers |= exit_blockers
            if blockers:
                graph[aid] = blockers
        return graph

    def _escape(self, group):
        ordered = sorted(group, key=lambda aid: (self._base_priority(aid), aid))
        for aid in ordered:
            if self.recent_repair.get(aid, -2 * EPOCH) + 2 * EPOCH > self.now:
                continue
            a = self.agents[aid]
            step = self._next(aid)
            source = a.resource[5:]
            refuge = 'refuge:' + source
            if a.resource.startswith('node:') and not step.milestone and refuge in self.out_arcs[source]:
                outward = self.out_arcs[source][refuge]
                inward = self.out_arcs[refuge][source]
                departure = RoadStep(outward.resource, self.router.arc_time(a.vehicle, outward), arc=outward, escape=True)
                if self._allow(aid, departure):
                    back = RoadStep(inward.resource, self.router.arc_time(a.vehicle, inward), arc=inward, escape=True)
                    plan = (departure, self._node_step(refuge), back, self._node_step(source)) + a.steps[a.index + 1:]
                    self._move(aid, departure, plan)
                    self.parked[aid] = step
                    self.recent_repair[aid] = self.now
                    return aid, 'reserved_offline_refuge'
            for departure, plan in self._yield_options(aid, step):
                if self._allow(aid, departure):
                    self._move(aid, departure, plan)
                    self.recent_repair[aid] = self.now
                    return aid, 'refuge_or_detour'
            if a.resource.startswith('lane:') and len(self.occupants[a.resource]) == 1:
                prev = a.steps[a.index]
                if prev.escape or aid in self.token_for:
                    continue
                reverse = self.out_arcs[prev.arc.target].get(prev.arc.source)
                if reverse is None or not self._room(aid, self._node_step(prev.arc.source)):
                    continue
                # Reverse on this held exclusive lane at zero forward velocity. The source
                # berth is reserved during the full reverse traversal.
                retreat = replace(reverse, resource=prev.resource, capacity=prev.arc.capacity)
                self._token(aid, node_resource(retreat.target))
                a.steps = (RoadStep(a.resource, prev.seconds, arc=retreat, escape=True),
                           self._node_step(retreat.target)) + self._continuation(a, retreat.target)
                a.index = 0
                self.ready.remove(aid)
                a.waiting_since = None
                self.lane_direction[a.resource][aid] = self._direction(retreat)
                self._at(self.now + prev.seconds, self._finish_step, a, a.steps[0])
                self.recent_repair[aid] = self.now
                self._close_request(aid, False)
                return aid, 'exclusive_lane_rollback'
        return None

    def _liveness(self):
        graph = self._wait_graph()
        groups = set(wait_for_components(graph))
        previous = set(self.active_cycles)
        for group in sorted(previous - groups):
            event = self.active_cycles.pop(group)
            self.repair_tries.pop(group, None)
            event['end_s'] = self.now
            event['member_advanced_at_resolution'] = bool(set(group) & self.last_credit)
            self.resolved_count += 1
            self.guard_resolved += int(event.get('intervention') is not None)
            if not self.branch:
                self.ended_cycles.append(event)
        for group in sorted(groups):
            closed = all(graph[aid].issubset(group) for aid in group)
            if group not in self.active_cycles:
                self.active_cycles[group] = {'start_s': self.now, 'end_s': None, 'agents': group,
                                             'closed_since_s': None, 'deadlock': False}
            event = self.active_cycles[group]
            if closed:
                if event['closed_since_s'] is None:
                    event['closed_since_s'] = self.now
                    event['witness'] = [(aid, self.agents[aid].resource, self._next(aid).resource,
                                         sorted(graph[aid])) for aid in group]
                if not event['deadlock'] and self.now - event['closed_since_s'] >= DEADLOCK_S:
                    event['deadlock'] = True
                    self.dead_count += 1
                if (self.guard and self.now - event['closed_since_s'] >= 1 and
                        self.repair_tries.get(group) != self.now):
                    self.repair_tries[group] = self.now
                    self.escape_attempts += 1
                    result = self._escape(group)
                    if result:
                        self.escape_successes += 1
                        event['intervention'] = {'time_s': self.now, 'agent': result[0], 'kind': result[1]}
                        return True
            else:
                event['closed_since_s'] = None
        return False

    def features(self):
        matrix = np.zeros((len(self.names), 7))
        for resource, occupancy in self.occupants.items():
            if occupancy and resource.startswith('node:'):
                i = self.node_index[resource[5:]]
                matrix[i, 0] = len(occupancy) / self.node_slots[i]
                matrix[i, 1] = sum(occupancy.values()) / self.topology.resources[resource].units
        for aid in self.ready:
            agent = self.agents[aid]
            step = self._next(aid)
            if step.arc is None:
                continue
            u, v = self.node_index[step.arc.source], self.node_index[step.arc.target]
            matrix[u, 2] += 1
            matrix[v, 3] += 1
            matrix[u, 4] = max(matrix[u, 4], (self.now - agent.waiting_since) / AGE_CAP)
            matrix[u, 5] += int(agent.job.wagon is not None)
        for i, (u, v) in enumerate(self.gate_ends):
            matrix[u, 6] += self.recent_flow[i, 0]
            matrix[v, 6] += self.recent_flow[i, 1]
        matrix[:, 2:] = np.tanh(matrix[:, 2:] / [2.0, 2.0, 1.0, 2.0, 4.0])
        return np.column_stack((np.ones(len(matrix)), matrix, matrix[self.neighbor_index].mean(axis=1)))

    def _readout(self, matrix, weights):
        field = matrix @ weights
        gate_logits = np.column_stack((np.zeros(len(self.gates)), field[self.gate_ends, 0]))
        priority_logits = np.r_[0., field[:, 1:].mean(axis=0)]
        return np.vstack((gate_logits, priority_logits)), field[:, 1:]

    def _sample(self, logits):
        if not self.train:
            return logits.argmax(axis=1)
        prob = np.exp(logits - logits.max(axis=1, keepdims=True))
        prob /= prob.sum(axis=1, keepdims=True)
        return (self.rng.random(len(prob))[:, None] > prob.cumsum(axis=1)[:, :2]).sum(axis=1)

    def _reward_state(self):
        return (sum(self.flow.values()), self.telemetry['delivered'], self.telemetry['wagon_completions'],
                self.telemetry['ready_seconds'], self.escape_successes)

    @staticmethod
    def _reward(before, after):
        crossings, delivered, wagons, waiting, escapes = (b - a for a, b in zip(before, after))
        return 0.16 * crossings + delivered + 0.5 * wagons - 0.0015 * waiting - 0.5 * escapes

    def _finish_epoch(self):
        if self.epoch_summary is not None:
            matrix, action, before = self.epoch_summary
            self.trajectory.append((matrix, self.gate_ends, action, self._reward(before, self._reward_state())))
            self.epoch_summary = None

    def _update_epoch(self):
        if self.branch:
            if self.now >= self.branch_end:
                self.action[:] = 0
                self.priority_mode = 0
            return
        if self.arm not in ('CMAES_OnlineGuidance', 'SharedField_RL03', 'SharedField_Supervised',
                            'RL03_GatesOnly', 'RL03_PriorityOnly', 'Oracle_Joint', 'Oracle_OneGate'):
            return
        flow = np.array([[self.flow[(resource, direction)] for direction in range(2)]
                         for resource in self.gate_ids])
        self.recent_flow = 0.55 * self.recent_flow + flow - self.last_flow
        self.last_flow = flow
        if self.arm.startswith('Oracle_'):
            self._oracle()
            return
        matrix = self.features()
        self.telemetry['guidance_epochs'] += 1
        if self.arm == 'CMAES_OnlineGuidance':
            x = matrix[self.gate_ends]
            inputs = np.stack((np.ones(x.shape[:2]), x[:, :, 3], x[:, ::-1, 1],
                               x[:, :, 5], x[:, :, 7], x[:, ::-1, 10]), axis=-1)
            # Cost = exp(linear score); clipping bounds the learned steering envelope.
            self.edge_cost = np.exp(np.clip(inputs @ self.weights[:6], -2, 2))
            self.priority_mode = 1 if self.weights[6] >= 0 else 2
            return
        self._finish_epoch()
        logits, self.field_score = self._readout(matrix, self.weights)
        action = self._sample(logits)
        self.action = action[:-1].copy()
        self.priority_mode = int(action[-1])
        if self.arm == 'RL03_GatesOnly':
            self.priority_mode = 0
        if self.arm == 'RL03_PriorityOnly':
            self.action[:] = 0
        if self.train:
            self.epoch_summary = (matrix, action, self._reward_state())

    def _fork(self):
        shared = (self.topology, self.router, self.route_cache, self.workload, self.config, self.calendar,
                  self.out_arcs, self.names, self.node_index, self.gate_ends,
                  self.node_slots, self.neighbor_index, self._node_step_cache, self._res_cap,
                  self._yield_cache, *CLASSES)
        empty = (self.examples, self.trajectory, self.ended_cycles, self.latency, self.latency_road,
                 self.escrow_blocks)
        memo = {id(obj): obj for obj in shared}
        memo.update({id(obj): type(obj)() for obj in empty})
        memo[id(self.sequence)] = count(1 + max((event[1] for event in self.events), default=0))
        memo.update({id(w.spec): w.spec for w in self.wagons.values()})
        memo.update({id(w): w for w in self.wagons.values() if w.completed_s is not None})
        memo.update({id(job): job for job in self.jobs if job.delivered_s is not None})
        child = deepcopy(self, memo)
        child.branch = True
        child.branch_end = self.now + EPOCH
        child.field_score = None
        child.last_credit = set()
        return child

    def _oracle(self):
        self.action[:] = 0
        self.priority_mode = 0
        # Triggers are known from the current state, shared across both oracle arms.
        if self.now - self.last_oracle < 300 or self.now + 3 * EPOCH > self.config.horizon_s:
            return
        queues = self._queues()
        active = [resource for resource, sides in queues.items() if sides[0] and sides[1]]
        if not active and (len(self.ready) < 3 or not any(len(a) + len(b) >= 2 for a, b in queues.values())):
            return
        self.last_oracle = self.now
        active.sort(key=lambda resource: (-sum(map(len, queues[resource])), resource))
        indices = [self.gate_ids[resource] for resource in active[:2]]
        zero = tuple(0 for _ in self.gates)
        candidates = {(zero, p) for p in range(3)}
        one = set(candidates)
        for index in indices:
            for d in (1, 2):
                vector = list(zero)
                vector[index] = d
                one.update(((tuple(vector), 0), (tuple(vector), 1)))
        candidates.update(one)
        if self.arm == 'Oracle_Joint' and len(indices) == 2:
            for a, b in ((1, 1), (2, 2), (1, 2), (2, 1)):
                vector = list(zero)
                vector[indices[0]], vector[indices[1]] = a, b
                candidates.update(((tuple(vector), 0), (tuple(vector), 1), (tuple(vector), 2)))
        start = self._reward_state()
        scores = {}
        for vector, priority in sorted(candidates):
            branch = self._fork()
            branch.action = np.array(vector)
            branch.priority_mode = priority
            branch._traffic_pass()
            while branch._liveness():
                branch._traffic_pass()
            branch._advance(self.now + 3 * EPOCH)
            scores[vector, priority] = self._reward(start, branch._reward_state())
        best = max(sorted(scores), key=scores.get)
        baseline = scores[zero, 0]
        best_one = max(scores[choice] for choice in one)
        self.oracle_audit.update({'decisions': 1, 'candidate_replays': len(scores),
                                  'two_contested_gates': int(len(indices) == 2),
                                  'gain_reward': scores[best] - baseline,
                                  'one_gate_gain_reward': best_one - baseline,
                                  'joint_extra_reward': scores[best] - best_one,
                                  'effective_reward_gain_decisions': int(scores[best] > baseline + 1e-9),
                                  'joint_extra_decisions': int(scores[best] > best_one + 1e-9),
                                  'gate_changes_selected': sum(bool(x) for x in best[0]),
                                  'priority_changes_selected': int(best[1] != 0)})
        self.action, self.priority_mode = np.array(best[0]), best[1]
        if self.oracle_examples:
            self.examples.append((self.features(), self.gate_ends, np.r_[self.action, self.priority_mode]))

    def _finish_step(self, agent, step):
        was_delivered = step.milestone == 'delivered'
        super()._finish_step(agent, step)
        self._agent_ver[agent.id] += 1
        self._res_ver[agent.resource] += 1
        self.telemetry['delivered'] += int(was_delivered)

    def _end_process(self, wagon, stage, facility):
        super()._end_process(wagon, stage, facility)
        self.telemetry['wagon_completions'] += int(stage == 'assembly')

    def _sample_livelock(self):
        active = sum(expiry >= self.now and aid not in self.ready and self.agents[aid].job is not None
                     for aid, expiry in self.livelock_until.items())
        self.livelock_ticks += int(active > 0)
        self.livelock_agent_ticks += active

    def _advance(self, end):
        from heapq import heappop

        while self.now < end or (self.events and self.events[0][0] == end):
            nxt = min(self.events[0][0] if self.events else end, self.next_tick, end)
            self.lane_agv_seconds += self.moving * (nxt - self.now)
            self.wagon_seconds += self.active_wagons * (nxt - self.now)
            self.telemetry['ready_seconds'] += len(self.ready) * (nxt - self.now)
            self.now = nxt
            due_tick = self.now == self.next_tick
            if due_tick:
                self.next_tick += LIVEL_TICK
            while self.events and self.events[0][0] == self.now:
                _, _, callback, args = heappop(self.events)
                callback(*args)
            if self.dirty:
                self._dispatch()
            if self.now == end:
                break
            self.last_credit = set()
            decision = bool(self.ready) or (due_tick and self.now % EPOCH == 0)
            if not decision:
                if due_tick and not self.branch:
                    self._sample_livelock()
                continue
            start = perf_counter_ns() if not self.branch else 0
            self._register()
            if due_tick and self.now % EPOCH == 0:
                self._update_epoch()
            if self.ready:
                if not self.branch:
                    self.max_ready = max(self.max_ready, len(self.ready))
                    self.road_epochs += 1
                self._traffic_pass()
                while self._liveness():
                    self._traffic_pass()
            elif self.active_cycles:
                self._liveness()
            if due_tick and not self.branch:
                self._sample_livelock()
                if self.moving:
                    self.max_distinct_classes_active = max(self.max_distinct_classes_active, len(
                        {a.vehicle for a in self.agents if a.job is not None}))
            if not self.branch:
                self.latency.append((perf_counter_ns() - start) / 1e6)
                if self.ready or self.last_credit:
                    self.latency_road.append(self.latency[-1])

    def run(self):
        if self.started:
            raise ValueError('Construct a fresh W4 simulator')
        self.started = True
        self._advance(self.config.horizon_s)
        self._finish_epoch()
        for _, _, since, minority in self.request.values():
            wait = self.config.horizon_s - since
            self.wait_max['gate'] = max(self.wait_max['gate'], wait)
            self.telemetry['gate_open_at_horizon'] += 1
            if minority:
                self.wait_max['minority'] = max(self.wait_max['minority'], wait)
                self.telemetry['minority_open_at_horizon'] += 1
                self.telemetry['minority_over_cap'] += int(wait >= AGE_CAP)
        data = super()._result()
        observed = self.ended_cycles + list(self.active_cycles.values())
        data['liveness'] = {'deadlock_episode_count': self.dead_count,
                           'cyclic_wait_for_scc_stalls': len(observed),
                           'cyclic_wait_for_scc_stalls_resolved': self.resolved_count,
                           'scc_resolved_with_guard_intervention': self.guard_resolved,
                           'open_scc_at_horizon': len(self.active_cycles),
                           'open_deadlock_at_horizon': sum(event['deadlock'] and event['closed_since_s'] is not None
                                                           for event in self.active_cycles.values()),
                           'livelock_ticks': self.livelock_ticks, 'livelock_agent_ticks': self.livelock_agent_ticks,
                           'minority_direction_max_starvation_wait_s': self.wait_max['minority'],
                           'all_direction_max_gate_wait_s': self.wait_max['gate'],
                           'minority_direction_request_count': self.telemetry['minority_requests'],
                           'minority_direction_right_censored_n': self.telemetry['minority_open_at_horizon'] +
                                                                 self.telemetry['minority_detoured'],
                           'escape_attempts': self.escape_attempts, 'escape_successes': self.escape_successes,
                           'cycle_witnesses': sorted(observed, key=lambda event: (
                               event['end_s'] is not None, not event['deadlock'], event['start_s']))[:8]}
        traffic = data['traffic']
        traffic.update({'productive_main_corridor_crossings': sum(self.flow.values()),
                        'corridor_net_throughput_per_h': sum(self.flow.values()) * 3600 / self.config.horizon_s,
                        'main_corridor_directional_balance': sum(n * (1 if d == 0 else -1)
                                                                 for (_, d), n in self.flow.items()),
                        'main_corridor_direction_crossings': {f'{r}|{d}': n for (r, d), n in self.flow.items()},
                        'nonproductive_main_corridor_escape_crossings': sum(self.escape_flow.values()),
                        'max_ready': self.max_ready, 'active_class_count_max': self.max_distinct_classes_active,
                        'distinct_escrow_agent_exit_blocks': len(self.escrow_blocks),
                        'decision_p95_ms': float(np.percentile(self.latency, 95)) if self.latency else None,
                        'active_road_decision_p95_ms': float(np.percentile(self.latency_road, 95)) if self.latency_road else None,
                        'n_decisions': len(self.latency), 'n_active_road_decisions': len(self.latency_road),
                        'oracle': dict(self.oracle_audit), 'telemetry': dict(self.telemetry)})
        if any(data['safety'].values()):
            raise AssertionError(data['safety'])
        return data
