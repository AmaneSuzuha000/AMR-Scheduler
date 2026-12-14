"""Shortest paths, capacity calendars and graph-level liveness diagnostics."""

from bisect import insort
from collections import defaultdict
from dataclasses import dataclass
import heapq
import random

from .hetero_fleet import VehicleClass
from .schema import Arc, Topology, node_resource


@dataclass(frozen=True)
class Closure:
    resource: str
    start_s: int
    end_s: int
    kind: str


def sample_closures(topology: Topology, seed: int, horizon_s: int) -> tuple[Closure, ...]:
    model = topology.blockages
    if model is None:
        return ()
    rng = random.Random(f"RF-MARS closures {seed}")
    junctions = sorted(node_resource(n.id) for n in topology.nodes.values()
                       if n.kind == "junction" and n.id not in topology.staging)
    obstacles = []
    for i in range(model.count):
        lower = i * horizon_s // model.count
        upper = (i + 1) * horizon_s // model.count
        start = rng.randrange(lower, max(lower + 1, upper))
        end = min(horizon_s, start + rng.randint(*model.duration_s))
        options = junctions if i % 3 == 0 else model.resources
        if not options:
            raise ValueError("The blockage model requires junction resources for moving obstacles")
        if end > start:
            obstacles.append(Closure(rng.choice(options), start, end,
                                     "moving_obstacle" if i % 3 == 0 else "corridor_blockage"))
    return tuple(sorted(obstacles, key=lambda item: (item.start_s, item.resource)))


class RoadRouter:
    def __init__(self, topology: Topology, *, arc_filter=None):
        self.topology = topology
        self.arc_filter = arc_filter
        self.trees = {}
        self.travel_times = {}

    def arc_time(self, vehicle: VehicleClass, arc: Arc) -> int:
        key = (vehicle, arc.length_m, arc.speed_limit_mps)
        if key not in self.travel_times:
            self.travel_times[key] = vehicle.travel_s(arc)
        return self.travel_times[key]

    def _tree(self, vehicle, origin, banned, state):
        key = (vehicle, origin, state if self.arc_filter else None)
        if banned is None and key in self.trees:
            return self.trees[key]
        previous = {}
        distance = {origin: 0}
        queue = [(0, origin)]
        while queue:
            cost, node = heapq.heappop(queue)
            if cost != distance[node]:
                continue
            for arc in self.topology.outgoing[node]:
                if (arc.resource == banned or arc.max_vehicle_units < vehicle.footprint
                        or self.topology.nodes[arc.target].capacity.units < vehicle.footprint
                        or (self.arc_filter is not None and not self.arc_filter(vehicle, arc, state))):
                    continue
                candidate = cost + self.arc_time(vehicle, arc) + 1
                if candidate < distance.get(arc.target, float("inf")):
                    distance[arc.target] = candidate
                    previous[arc.target] = arc
                    heapq.heappush(queue, (candidate, arc.target))
        if banned is None:
            self.trees[key] = distance, previous
        return distance, previous

    def distance(self, vehicle: VehicleClass, source: str, target: str, *, state="empty") -> int | None:
        distance, _ = self._tree(vehicle, source, None, state)
        return distance.get(target)

    def path(self, vehicle: VehicleClass, source: str, target: str, banned: str | None = None, *, state="empty"):
        if source == target:
            return ()
        _, previous = self._tree(vehicle, source, banned, state)
        if target not in previous:
            return None
        arcs = []
        while target != source:
            arc = previous[target]
            arcs.append(arc)
            target = arc.source
        return tuple(reversed(arcs))


@dataclass(frozen=True)
class Step:
    resource: str
    seconds: int
    milestone: str = ""
    # R2 P0.4 reverse-evacuation markers.  Defaults keep every existing
    # construction byte-identical; ``direction`` of 0 means "derive from the
    # calendar's authored follow directions".
    evacuation_reverse: bool = False
    direction: int = 0


class ReservationCalendar:
    """Schedule contiguous tours with any waiting placed in an off-road home berth."""

    def __init__(self, topology: Topology, closures: tuple[Closure, ...]):
        self.capacities = topology.resources
        self.bookings = defaultdict(list)
        self.closures = defaultdict(list)
        self.closure_conflicts = 0
        for item in sorted(closures, key=lambda closure: closure.start_s):
            self.closures[item.resource].append(item)

    def prune(self, now):
        for key in self.bookings:
            self.bookings[key] = [entry for entry in self.bookings[key] if entry[1] > now]

    def _conflict(self, resource, start, end, footprint):
        for closure in self.closures[resource]:
            if closure.start_s > start:
                break
            if start < closure.end_s:
                self.closure_conflicts += 1
                return closure.end_s
        capacity = self.capacities[resource]
        if footprint > capacity.units:
            raise ValueError(f"Vehicle cannot fit in {resource}")
        changes = defaultdict(lambda: [0, 0])
        for other_start, other_end, units in self.bookings[resource]:
            if other_start >= end:
                break
            if other_end <= start:
                continue
            first = max(start, other_start)
            changes[first][0] += 1
            changes[first][1] += units
            changes[other_end][0] -= 1
            changes[other_end][1] -= units
        slots, units = 1, footprint
        for timestamp in sorted(changes):
            if timestamp >= end:
                break
            delta_slots, delta_units = changes[timestamp]
            slots += delta_slots
            units += delta_units
            if not capacity.fits(slots, units):
                return min(e[1] for e in self.bookings[resource] if e[0] <= timestamp < e[1])
        return None

    def earliest(self, steps: tuple[Step, ...], now: int, footprint: int) -> tuple[int, str | None]:
        departure = now
        first_conflict = None
        while True:
            offset = 0
            for step in steps:
                if step.seconds == 0:
                    continue
                conflict = self._conflict(step.resource, departure + offset,
                                          departure + offset + step.seconds, footprint)
                if conflict is not None:
                    first_conflict = first_conflict or step.resource
                    departure = conflict - offset
                    break
                offset += step.seconds
            else:
                return departure, first_conflict

    def add(self, steps: tuple[Step, ...], departure: int, footprint: int) -> None:
        now = departure
        for step in steps:
            if step.seconds:
                insort(self.bookings[step.resource], (now, now + step.seconds, footprint))
                now += step.seconds


def wait_for_components(graph: dict[int, set[int]]) -> list[tuple[int, ...]]:
    """Tarjan strongly connected components, returning cyclic components only."""
    indices = {}
    low = {}
    stack = []
    stacked = set()
    cycles = []

    def visit(node):
        indices[node] = low[node] = len(indices)
        stack.append(node)
        stacked.add(node)
        for neighbor in sorted(graph.get(node, ())):
            if neighbor not in indices:
                visit(neighbor)
                low[node] = min(low[node], low[neighbor])
            elif neighbor in stacked:
                low[node] = min(low[node], indices[neighbor])
        if indices[node] == low[node]:
            component = []
            while True:
                member = stack.pop()
                stacked.remove(member)
                component.append(member)
                if member == node:
                    break
            if len(component) > 1 or node in graph.get(node, ()):
                cycles.append(tuple(sorted(component)))

    for node in sorted(graph):
        if node not in indices:
            visit(node)
    return sorted(cycles)


class LivenessMonitor:
    def __init__(self, starvation_s: int):
        self.threshold_s = starvation_s
        self.cycles = set()
        self.cycle_episodes = 0
        self.closed = {}
        self.deadlocks = []
        self.max_wait_s = 0
        self.starvation_episodes = 0
        self.open_wait = {}
        self.open_livelock = set()
        self.livelock_episodes = 0

    def observe(self, now, *, graph, waiting, livelocked=(), requests=None):
        cycles = set(wait_for_components(graph))
        self.cycle_episodes += len(cycles - self.cycles)
        self.cycles = cycles
        # All current resource blockers must be in the SCC. A closure or timed dwell is not a blocker AGV.
        closed = {group for group in cycles if all(graph[a].issubset(group) for a in group)}
        for group in sorted(closed - self.closed.keys()):
            event = {"start_s": now, "end_s": None, "agents": list(group)}
            if requests is not None:
                event["witness"] = [
                    {"agent": agent, "holds": requests[agent][0], "requests": requests[agent][1],
                     "blockers": sorted(graph[agent])}
                    for agent in group
                ]
            self.deadlocks.append(event)
            self.closed[group] = event
        for group in sorted(self.closed.keys() - closed):
            self.closed.pop(group)["end_s"] = now
        for agent, since in self.open_wait.items():
            if waiting.get(agent) != since:
                self._wait_ended(now - since)
        self.open_wait = dict(waiting)
        livelocked = set(livelocked)
        self.livelock_episodes += len(livelocked - self.open_livelock)
        self.open_livelock = livelocked

    def _wait_ended(self, duration):
        self.max_wait_s = max(self.max_wait_s, duration)
        self.starvation_episodes += int(duration >= self.threshold_s)

    def report(self, horizon):
        open_waits = [horizon - start for start in self.open_wait.values()]
        return {
            "wait_for_cycle_episodes": self.cycle_episodes,
            "deadlock_cycles": len(self.deadlocks), "deadlock_cycles_at_horizon": len(self.closed),
            "deadlock_episodes": self.deadlocks,
            "livelock_episodes": self.livelock_episodes,
            "starvation_threshold_s": self.threshold_s,
            "max_starvation_wait_s": max([self.max_wait_s, *open_waits]),
            "starvation_episodes": self.starvation_episodes + sum(s >= self.threshold_s for s in open_waits),
        }
