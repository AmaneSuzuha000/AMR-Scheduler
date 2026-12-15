"""Bounded LNS2 priority-based repair with safe-interval low-level planning.

Reservations are exclusive, half-open, guarded resource intervals. Callers expand
multi-capacity resources to exclusive lanes before constructing this snapshot.
The CAS helper returns (version, state) and must run under the owner's writer lock.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from heapq import heappop, heappush
from itertools import count
from math import inf, isfinite
from time import perf_counter_ns
from types import MappingProxyType

from .v400_control import ResourceLease


@dataclass(frozen=True)
class RepairConfig:
    max_agents: int = 8
    max_nodes: int = 64
    budget_ns: int = 8_000_000
    delay_trigger_s: float = 30.0
    detour_ratio_trigger: float = 1.30
    deterministic_budget: bool = False
    max_steps: int = 16384

    def __post_init__(self):
        if (not 1 <= self.max_agents <= 8 or not 1 <= self.max_nodes <= 64
                or self.budget_ns < 0 or self.max_steps < 1 or not isfinite(self.delay_trigger_s)
                or self.delay_trigger_s < 0 or not isfinite(self.detour_ratio_trigger)
                or self.detour_ratio_trigger <= 0):
            raise ValueError('invalid repair bounds')


@dataclass(frozen=True, slots=True)
class RouteArc:
    source: str
    target: str
    resource_id: str
    duration_s: float
    distance: float

    def __post_init__(self):
        if (not all(isfinite(v) for v in (self.duration_s, self.distance))
                or self.duration_s <= 0 or self.distance < 0):
            raise ValueError('invalid route arc')


@dataclass(frozen=True)
class AgentRouteSpec:
    agent_id: str
    trajectory: tuple[ResourceLease, ...]
    delay_s: float = 0.0
    route_len: float = 0.0
    free_flow_len: float = 0.0
    blocked_s: float = 0.0
    blockers: Mapping[str, float] = field(default_factory=dict)
    executed_prefix: int = 0
    irrevocable_leases: tuple[ResourceLease, ...] = ()
    ready_s: float = 0.0
    due_s: float = 0.0
    protected: bool = False
    latest_arrival_s: float = inf
    arcs: tuple[RouteArc, ...] = ()
    start_node: str | None = None
    goal_node: str | None = None
    node_dwell_s: float = 1.0

    def __post_init__(self):
        object.__setattr__(self, 'trajectory', tuple(self.trajectory))
        object.__setattr__(self, 'irrevocable_leases', tuple(self.irrevocable_leases))
        object.__setattr__(self, 'arcs', tuple(self.arcs))
        object.__setattr__(self, 'blockers', MappingProxyType(dict(self.blockers)))
        if (not 0 <= self.executed_prefix <= len(self.trajectory)
                or not all(isfinite(v) and v >= 0 for v in
                           (self.delay_s, self.route_len, self.free_flow_len, self.blocked_s, self.node_dwell_s))):
            raise ValueError('invalid agent route')


@dataclass(frozen=True)
class FleetSnapshot:
    snapshot_version: int
    agents: Mapping[str, AgentRouteSpec]
    frozen_reservations: tuple[ResourceLease, ...] = ()
    now_s: float = 0.0

    def __post_init__(self):
        object.__setattr__(self, 'agents', MappingProxyType(dict(self.agents)))
        object.__setattr__(self, 'frozen_reservations', tuple(self.frozen_reservations))
        if any(key != agent.agent_id for key, agent in self.agents.items()):
            raise ValueError('agent identity mismatch')


@dataclass(frozen=True)
class PlanPatch:
    expected_version: int
    trajectories: Mapping[str, tuple[ResourceLease, ...]]
    shadow_reservations: tuple[ResourceLease, ...]
    priority_dag: frozenset[tuple[str, str]]
    objective: tuple[float, float, float]
    distances: Mapping[str, float] = field(default_factory=dict)
    delays: Mapping[str, float] = field(default_factory=dict)
    search_nodes: int = 0

    def __post_init__(self):
        object.__setattr__(self, 'trajectories', MappingProxyType(
            {a: tuple(t) for a, t in self.trajectories.items()}))
        object.__setattr__(self, 'shadow_reservations', tuple(self.shadow_reservations))
        object.__setattr__(self, 'priority_dag', frozenset(self.priority_dag))
        object.__setattr__(self, 'distances', MappingProxyType(dict(self.distances)))
        object.__setattr__(self, 'delays', MappingProxyType(dict(self.delays)))


def should_trigger_repair(delay_s, route_len, free_flow_len, cfg) -> bool:
    return (delay_s >= cfg.delay_trigger_s or
            (free_flow_len > 0 and route_len > cfg.detour_ratio_trigger * free_flow_len))


def _order(agents, priorities):
    successors = {a: [] for a in agents}
    degrees = dict.fromkeys(agents, 0)
    for high, low in sorted(priorities):
        if high not in degrees or low not in degrees:
            return None
        successors[high].append(low)
        degrees[low] += 1
    heap = sorted(a for a, d in degrees.items() if not d)
    result = []
    while heap:
        a = heappop(heap)
        result.append(a)
        for b in successors[a]:
            degrees[b] -= 1
            if degrees[b] == 0:
                heappush(heap, b)
    return tuple(result) if len(result) == len(agents) else None


def _ancestors(agent, priorities):
    result = set()
    pending = [agent]
    while pending:
        low = pending.pop()
        for high, child in sorted(priorities):
            if child == low and high not in result:
                result.add(high)
                pending.append(high)
    return result


def _conflict(trajectories, deadline=inf, exhausted=None):
    exhausted = exhausted or (lambda: perf_counter_ns() > deadline)
    rows = sorted((lease.start_s, a, lease.resource_id, lease.end_s)
                  for a, route in trajectories.items() for lease in route if lease.end_s > lease.start_s)
    active = {}
    for start, agent, resource, end in rows:
        if exhausted():
            raise TimeoutError
        bucket = [row for row in active.get(resource, ()) if row[0] > start]
        for _, other in bucket:
            if other != agent:
                return tuple(sorted((agent, other)))
        bucket.append((end, agent))
        active[resource] = bucket
    return None


def _safe_intervals(resource, reservations, owner):
    intervals = []
    cursor = 0.0
    for lease in sorted((lease for lease in reservations if lease.resource_id == resource and lease.owner != owner),
                        key=lambda lease: (lease.start_s, lease.end_s)):
        if lease.end_s <= cursor or lease.weight == 0:
            continue
        if lease.start_s > cursor:
            intervals.append((cursor, lease.start_s))
        cursor = max(cursor, lease.end_s)
    intervals.append((cursor, inf))
    return intervals


def _sipp(agent, reservations, deadline_ns, exhausted=None):
    exhausted = exhausted or (lambda: perf_counter_ns() > deadline_ns)
    """Complete safe-interval Dijkstra on the supplied graph or layered incumbent route.

    Each safe interval is a distinct state. Waiting occupies the source resource,
    and edge travel occupies its guarded resource. Every reachable successor safe
    interval is considered, including intervals reached by waiting past a blockage.
    """
    prefix = agent.trajectory[:agent.executed_prefix]
    ready = max(agent.ready_s, max((lease.end_s for lease in prefix), default=0.0))
    if agent.arcs:
        if agent.start_node is None or agent.goal_node is None:
            return None
        start, goal = agent.start_node, agent.goal_node
        resources = {n: n for arc in agent.arcs for n in (arc.source, arc.target)}
        dwell = dict.fromkeys(resources, agent.node_dwell_s)
        outgoing = {n: [] for n in resources}
        for arc in agent.arcs:
            outgoing[arc.source].append((arc.target, arc.resource_id, arc.duration_s, arc.distance))
    else:
        tail = agent.trajectory[agent.executed_prefix:]
        if not tail:
            return prefix, agent.route_len
        start, goal = '-1', str(len(tail) - 1)
        resources = {str(i): lease.resource_id for i, lease in enumerate(tail)}
        resources[start] = ''
        dwell = {str(i): lease.end_s - lease.start_s for i, lease in enumerate(tail)}
        dwell[start] = 0.0
        outgoing = {str(i - 1): [(str(i), '', 0.0, 0.0)] for i in range(len(tail))}
        outgoing[goal] = []
    safe = {n: _safe_intervals(r, reservations, agent.agent_id) for n, r in resources.items()}
    sequence = count()
    queue = []
    best = {}
    for i, (a, b) in enumerate(safe[start]):
        arrival = max(ready, a)
        if arrival + dwell[start] <= b:
            key = start, i
            best[key] = arrival, 0.0
            heappush(queue, (arrival, 0.0, next(sequence), start, i, prefix))
            break
    while queue:
        if exhausted():
            raise TimeoutError
        arrival, distance, _, node, index, path = heappop(queue)
        if best.get((node, index)) != (arrival, distance):
            continue
        if node == goal:
            finish = arrival + dwell[node]
            result = path + (ResourceLease(resources[node], arrival, finish, owner=agent.agent_id),)
            if finish > agent.latest_arrival_s:
                return None
            return result, (distance if agent.arcs else agent.route_len)
        upper = safe[node][index][1]
        for target, edge_resource, duration, length in sorted(outgoing[node]):
            for target_index, (lower, target_upper) in enumerate(safe[target]):
                if exhausted():
                    raise TimeoutError
                depart = max(arrival + dwell[node], lower - duration)
                if edge_resource:
                    for edge_lower, edge_upper in _safe_intervals(edge_resource, reservations, agent.agent_id):
                        candidate = max(depart, edge_lower)
                        if candidate + duration <= edge_upper:
                            depart = candidate
                            break
                    else:
                        continue
                at = depart + duration
                if depart > upper or at + dwell[target] > target_upper:
                    continue
                score = at, distance + length
                key = target, target_index
                if score >= best.get(key, (inf, inf)):
                    continue
                pieces = ()
                if resources[node] and depart > arrival:
                    pieces += (ResourceLease(resources[node], arrival, depart, owner=agent.agent_id),)
                if edge_resource:
                    pieces += (ResourceLease(edge_resource, depart, at, owner=agent.agent_id),)
                best[key] = score
                heappush(queue, (*score, next(sequence), target, target_index, path + pieces))
    return None


def _delay(agent, trajectory):
    incumbent_end = max((lease.end_s for lease in agent.trajectory), default=agent.ready_s)
    finish = max((lease.end_s for lease in trajectory), default=agent.ready_s)
    # The recorded delay pins the incumbent free-flow reference, including legacy data.
    return max(0.0, agent.delay_s + finish - incumbent_end)


def _objective(agents, trajectories, distances):
    delays = [_delay(agents[a], trajectories[a]) for a in sorted(agents)]
    return max(delays, default=0.0), sum(delays), sum(distances.values())


def _valid(snapshot, trajectories, shadow, priorities, distances, exhausted=None):
    if not trajectories or set(trajectories) - snapshot.agents.keys():
        return False
    if _order(trajectories, priorities) is None:
        return False
    expected = tuple(lease for a in sorted(trajectories) for lease in trajectories[a])
    if expected != tuple(shadow) or set(distances) != set(trajectories):
        return False
    external = list(snapshot.frozen_reservations)
    for a, agent in snapshot.agents.items():
        if a not in trajectories:
            external.extend(agent.trajectory)
    all_routes = {a: tuple(route) for a, route in trajectories.items()}
    for index, lease in enumerate(external):
        all_routes[f'\x00frozen:{index}'] = (lease,)
    # Same-owner overlap with the frozen prefix is allowed, cross-owner overlap fails closed.
    owned = {}
    for a, route in all_routes.items():
        for lease in route:
            owned.setdefault(lease.owner or a, []).append(lease)
    if _conflict(owned, exhausted=exhausted) is not None:
        return False
    for a, route in trajectories.items():
        agent = snapshot.agents[a]
        required = (*agent.trajectory[:agent.executed_prefix], *agent.irrevocable_leases,
                    *(lease for lease in agent.trajectory if lease.irrevocable))
        if (any(lease not in route for lease in required)
                or any(lease.owner != a for lease in route)
                or any(route[i].start_s < route[i - 1].start_s for i in range(1, len(route)))
                or (agent.protected and _delay(agent, route) > agent.delay_s)
                or max((lease.end_s for lease in route), default=0) > agent.latest_arrival_s
                or not isfinite(distances[a]) or distances[a] < 0):
            return False
    return True


def repair(snapshot: FleetSnapshot, config: RepairConfig, *, planner_fn=None) -> PlanPatch | None:
    """Run bounded PBS on a delayed agent and its largest deterministic blocker neighborhood.

    A custom planner accepts (AgentRouteSpec, frozen_and_ancestor_leases,
    deadline_ns) and returns (trajectory, distance) or None. Its output undergoes
    the same independent conflict, prefix and starvation validation as SIPP output.
    """
    deadline = inf if config.deterministic_budget else perf_counter_ns() + config.budget_ns
    steps = count()
    exhausted = ((lambda: next(steps) >= config.max_steps) if config.deterministic_budget
                 else (lambda: perf_counter_ns() > deadline))
    if not config.deterministic_budget and config.budget_ns <= 0:
        return None
    candidates = [a for a in snapshot.agents.values() if should_trigger_repair(
        a.delay_s, a.route_len, a.free_flow_len, config)]
    if not candidates or exhausted():
        return None
    delayed = min(candidates, key=lambda a: (-a.delay_s, -a.blocked_s, a.agent_id))
    blockers = sorted((a for a in snapshot.agents if a != delayed.agent_id),
                      key=lambda a: (-delayed.blockers.get(a, snapshot.agents[a].blocked_s), a))
    cohort = (delayed.agent_id, *blockers[:config.max_agents - 1])
    agents = {a: snapshot.agents[a] for a in sorted(cohort)}
    frozen = list(snapshot.frozen_reservations)
    for a, agent in snapshot.agents.items():
        frozen.extend(agent.trajectory if a not in agents else (
            *agent.trajectory[:agent.executed_prefix], *agent.irrevocable_leases,
            *(lease for lease in agent.trajectory if lease.irrevocable)))
    incumbent = {a: agent.trajectory for a, agent in agents.items()}
    distances = {a: agent.route_len for a, agent in agents.items()}
    incumbent_objective = _objective(agents, incumbent, distances)
    planner = planner_fn or _sipp
    pending = [(frozenset(), incumbent, distances, frozenset(agents))]
    seen = set()
    nodes = 0
    try:
        while pending and nodes < config.max_nodes:
            if exhausted():
                return None
            priorities, routes, lengths, affected = pending.pop()
            if priorities in seen:
                continue
            seen.add(priorities)
            order = _order(agents, priorities)
            if order is None:
                continue
            nodes += 1
            routes, lengths = dict(routes), dict(lengths)
            feasible = True
            for a in order:
                if a not in affected:
                    continue
                reservations = (*frozen, *(lease for p in sorted(_ancestors(a, priorities)) for lease in routes[p]))
                result = (_sipp(agents[a], reservations, deadline, exhausted) if planner_fn is None
                          else planner(agents[a], reservations, deadline))
                if exhausted():
                    return None
                if result is None:
                    feasible = False
                    break
                trajectory, distance = result
                routes[a], lengths[a] = tuple(trajectory), float(distance)
            if not feasible:
                continue
            conflict = _conflict(routes, deadline, exhausted)
            if conflict is None:
                objective = _objective(agents, routes, lengths)
                shadow = tuple(lease for a in sorted(routes) for lease in routes[a])
                if (objective < incumbent_objective and
                        _valid(snapshot, routes, shadow, priorities, lengths,
                               exhausted if config.deterministic_budget else None) and not exhausted()):
                    return PlanPatch(snapshot.snapshot_version, routes, shadow, priorities, objective,
                                     lengths, {a: _delay(agents[a], routes[a]) for a in agents}, nodes)
                continue
            i, j = conflict
            # Push in reverse order so the deterministic i-before-j branch is explored first.
            for high, low in ((j, i), (i, j)):
                branch = priorities | {(high, low)}
                if _order(agents, branch) is not None:
                    descendants = frozenset(a for a in agents if a == low or low in _ancestors(a, branch))
                    pending.append((branch, routes, lengths, descendants))
    except (TimeoutError, ValueError, TypeError, OverflowError):
        return None
    return None


def apply_plan_patch_cas(current_version, current_state, patch):
    """Return a new immutable fleet only after version and independent patch validation.

    Failed CAS returns the identical incumbent object. The owner serializes this
    read/replace operation together with its version assignment under its writer lock.
    """
    if (patch is None or current_version != patch.expected_version
            or current_state.snapshot_version != current_version):
        return current_version, current_state
    try:
        if not _valid(current_state, patch.trajectories, patch.shadow_reservations,
                      patch.priority_dag, patch.distances):
            return current_version, current_state
        agents = {a: current_state.agents[a] for a in patch.trajectories}
        baseline = _objective(agents, {a: v.trajectory for a, v in agents.items()},
                              {a: v.route_len for a, v in agents.items()})
        objective = _objective(agents, patch.trajectories, patch.distances)
        if objective != patch.objective or objective >= baseline:
            return current_version, current_state
        updated = dict(current_state.agents)
        for a, trajectory in patch.trajectories.items():
            updated[a] = replace(updated[a], trajectory=trajectory,
                                 delay_s=_delay(updated[a], trajectory), route_len=patch.distances[a])
        return current_version + 1, replace(current_state, snapshot_version=current_version + 1, agents=updated)
    except (ValueError, KeyError, TypeError, OverflowError):
        return current_version, current_state
