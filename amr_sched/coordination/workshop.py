"""Budgeted transport dispatch and recovery over staged time-space reservations."""
from __future__ import annotations

from dataclasses import dataclass
import math
from time import perf_counter_ns
from typing import Callable

from amr_sched.network import Network
from amr_sched.reservation import Interval


@dataclass(frozen=True)
class Delivery:
    id: str
    pickup: str
    delivery: str
    release: int
    due: int
    pickup_service: int
    delivery_service: int
    urgent: bool = False


@dataclass(frozen=True)
class Route:
    task: Delivery
    points: tuple[tuple[str, int], ...]
    pickup_done: int | None
    delivered: int


@dataclass(frozen=True)
class Vehicle:
    id: str
    node: str
    task: Delivery | None = None
    loaded: bool = False
    locked: bool = False
    route: Route | None = None
    ready: int | None = None
    previous_route: Route | None = None
    in_flight: tuple[str, str, int] | None = None


@dataclass(frozen=True)
class Decision:
    routes: tuple[tuple[str, Route], ...]
    elapsed_ms: float
    trials: int
    timed_out: bool
    affected: tuple[str, ...]
    changed: tuple[str, ...] = ()
    keep_score: float | None = None
    chosen_score: float | None = None


class WorkshopCoordinator:
    """Plans transport without changing live state or transferring cargo ownership."""

    def __init__(
        self,
        network: Network,
        context_factory: Callable,
        *,
        horizon: int,
        max_speed: float = 1.0,
        dt: float = 1.0,
    ) -> None:
        self.network = network
        self.horizon = horizon + 120
        self.max_speed = max_speed
        self.dt = dt
        self.context = context_factory(network, max_speed=max_speed, dt=dt, max_horizon=self.horizon + 1)
        self.travel = {
            n: network.shortest_travel_times(n, max_speed) for n in network.nodes
        }

    def _intervals(self, points: tuple[tuple[str, int], ...]):
        for (src, start), (dst, stop) in zip(points, points[1:]):
            if stop <= start:
                continue
            if src == dst:
                yield ('node', src), Interval(start, stop + 1)
            else:
                yield ('node', src), Interval(start, start + 1)
                yield ('edge', *sorted((src, dst))), Interval(start, stop)
        node, tick = points[-1]
        yield ('node', node), Interval(tick, tick + 1)

    def _stage(self, routes, vehicles, closed, now):
        context = self.context
        context.clear()
        for vehicle in vehicles.values():
            # Departures are prospective. The executor still checks actual occupancy.
            route = routes.get(vehicle.id)
            if vehicle.in_flight is not None:
                src, dst, arrival = vehicle.in_flight
                if arrival > now:
                    context.reserve_edge(src, dst, Interval(now, arrival), vehicle.id)
                    context.reserve_node(dst, Interval(arrival, arrival + 1), vehicle.id)
            if route is not None:
                if route.points[0][1] > now:
                    context.reserve_node(vehicle.node, Interval(now, route.points[0][1]), vehicle.id)
                points = list(route.points)
                context.reserve_step_points_indexed(vehicle.id, points)
                context.add_agv_path(vehicle.id, points, horizon=self.horizon)
            elif vehicle.in_flight is None:
                end = self.horizon + 1 if vehicle.task is None or vehicle.locked else max(now + 1, vehicle.ready or now)
                context.reserve_node(vehicle.node, Interval(now, end), vehicle.id)
        for (src, dst), until in closed.items():
            if until <= now:
                continue
            tag = f'blocked:{src}:{dst}'
            for u, v in ((src, dst), (dst, src)):
                if not self.network.has_edge(u, v):
                    continue
                for lane in range(self.network.edge(u, v).capacity):
                    context.reserve_edge(u, v, Interval(now, until), f'{tag}:{u}:{lane}')

    def _path(self, vehicle, task, tick, deadline, planner_mode, feedback):
        points = ((vehicle.node, tick),)
        pickup_done = None
        stops = [(task.delivery, task.delivery_service)]
        if not vehicle.loaded:
            stops.insert(0, (task.pickup, task.pickup_service))
        for index, (goal, service) in enumerate(stops):
            left = (deadline - perf_counter_ns()) // 1000
            if left <= 0:
                return None
            node, start = points[-1]
            path = self.context.plan_leg(
                node, goal, start, vehicle.id, self.horizon,
                mode=planner_mode, use_exec=feedback, max_expansions=4500,
                goal_park_steps=max(1, service + 1), deadline_us=left,
            )
            if path is None:
                return None
            tail = tuple(zip(path.nodes, path.arrival_steps))
            if (tail and tail[-1][0] != goal) or (not tail and node != goal):
                return None
            for next_node, arrival in tail:
                current_node, current_time = points[-1]
                if next_node != current_node:
                    travel = max(1, math.ceil(self.network.edge(current_node, next_node).length / self.max_speed / self.dt - 1e-9))
                    departure = arrival - travel
                    if departure < current_time:
                        return None
                    if departure > current_time:
                        points += ((current_node, departure),)
                if arrival > points[-1][1]:
                    points += ((next_node, arrival),)
            end = points[-1][1] + service
            if service:
                points += ((goal, end),)
            if index == 0 and not vehicle.loaded:
                pickup_done = end
        return Route(task, points, pickup_done, points[-1][1])

    def _affected(self, routes, roots, until, now, limit):
        """Expand across near-time shared reservations, stopping after `limit` vehicles."""
        spans = {
            robot: [(key, iv) for key, iv in self._intervals(route.points) if now < iv.end and iv.start < until]
            for robot, route in routes.items()
        }
        chosen = set(sorted(roots)[:limit])
        queue = list(sorted(chosen))
        for robot in queue:
            signatures = spans.get(robot, ())
            for other in sorted(spans):
                if len(chosen) >= limit:
                    return tuple(sorted(chosen))
                if other in chosen:
                    continue
                if any(a == b and x.start <= y.end + 2 and y.start <= x.end + 2 for a, x in signatures for b, y in spans[other]):
                    chosen.add(other)
                    queue.append(other)
        return tuple(sorted(chosen))

    @staticmethod
    def _cost(route: Route, now: int) -> float:
        late = max(0, route.delivered - route.task.due)
        return 60.0 * bool(late) + 2.0 * late + 0.1 * (route.delivered - now)

    def _eta(self, src: str, dst: str) -> float:
        return self.travel[src].get(dst, math.inf) / self.dt

    def decide(
        self, vehicles: dict[str, Vehicle], pending: tuple[Delivery, ...],
        closed: dict[tuple[str, str], int], now: int, *, budget_ms: float,
        dispatch: str = 'joint', recovery: str = 'joint', planner_mode: int = 2,
        feedback: bool = True, trial_limit: int = 24,
    ) -> Decision:
        started = perf_counter_ns()
        deadline = started + int(budget_ms * 1_000_000)
        routes = {robot: v.route for robot, v in vehicles.items() if v.route is not None}
        trials = 0
        roots = {robot for robot, v in vehicles.items() if v.task is not None and v.route is None and not v.locked}
        eligible = tuple(t for t in pending if t.release <= now)
        idle = tuple(v for v in vehicles.values() if v.task is None and not v.locked)
        dependency_routes = dict(routes)
        for vehicle in vehicles.values():
            if vehicle.previous_route is not None:
                dependency_routes.setdefault(vehicle.id, vehicle.previous_route)
        scope = self._affected(dependency_routes, roots, now + 80, now, 4) if roots and recovery == 'joint' else ()
        pressure = {v.id for v in vehicles.values() if v.id in scope and v.id not in roots and v.task is not None and not v.locked}
        chosen = {}

        def plan(vehicle: Vehicle, task: Delivery, start: int, staged) -> Route | None:
            nonlocal trials
            if trials >= trial_limit or perf_counter_ns() >= deadline:
                return None
            trials += 1
            self._stage({r: p for r, p in staged.items() if r != vehicle.id}, vehicles, closed, now)
            self.context.release_agv(vehicle.id)
            if feedback and closed:
                # Closures are enforced as reservations in every arm. Feedback adds
                # a short-lived density cost around the observed bottleneck.
                for (u, v), until in closed.items():
                    if until > now:
                        self.context.exec_add(u, now, 1.0, 2)
                        self.context.exec_add(v, now, 1.0, 2)
            try:
                return self._path(vehicle, task, start, deadline, planner_mode, feedback)
            finally:
                if feedback and closed:
                    self.context.exec_decay(0.0)

        def stage_order(order, incumbents, seed_routes, start_offset=0, reassigned=None):
            staged = dict(incumbents)
            proposed = dict(seed_routes)
            reassigned = reassigned or {}
            for rank, robot in enumerate(order):
                vehicle = vehicles[robot]
                task = reassigned.get(robot, vehicle.task)
                if task is None:
                    return None
                staged.pop(robot, None)
                route = plan(vehicle, task, max(now + start_offset * bool(rank), vehicle.ready or now), staged)
                if route is None:
                    return None
                proposed[robot] = staged[robot] = route
            return proposed

        by_due = lambda robot: (vehicles[robot].task.due, not vehicles[robot].loaded, robot)
        best_score = None
        keep_score = None
        if roots:
            group = sorted(roots, key=by_due)
            for robot in group:
                try_routes = stage_order([robot], {**routes, **chosen}, {})
                if try_routes is not None:
                    chosen.update(try_routes)
            if pressure and len(pressure) <= 4:
                scope_order = sorted(pressure | roots, key=by_due)
                scope_order = scope_order if len(scope_order) <= 4 else group[:4]
                incumbent = {r: route for r, route in {**routes, **chosen}.items() if r not in scope_order}
                prev = {r: {**routes, **chosen}.get(r) for r in scope_order}
                penalty = 300.0
                keep_score = sum(self._cost(route, now) if route else penalty for route in prev.values())
                best_score = keep_score
                alternatives = [(scope_order, 0, {}), (list(reversed(scope_order)), 0, {}), (scope_order, 2, {})]
                soft = [r for r in scope_order if not vehicles[r].loaded and vehicles[r].task is not None]
                if len(soft) >= 2:
                    a, b = soft[:2]
                    alternatives.append((scope_order, 0, {a: vehicles[b].task, b: vehicles[a].task}))
                for order, shift, reassigned in alternatives:
                    candidate = stage_order(order, incumbent, {}, shift, reassigned)
                    if candidate is None:
                        continue
                    score = sum(self._cost(route, now) for route in candidate.values()) + 2.0 * len(reassigned)
                    if score < best_score:
                        best_score = score
                        chosen.update(candidate)

        # The placement search sees repairs chosen above and allocates each task once.
        remaining_vehicles = list(idle)
        if dispatch == 'fifo':
            tasks = sorted(eligible, key=lambda t: (t.release, t.id))
        elif dispatch == 'wu_priority':
            tasks = sorted(eligible, key=lambda t: (not t.urgent, t.due - self._eta(t.pickup, t.delivery), t.release, t.id))
        else:
            tasks = sorted(eligible, key=lambda t: (t.due, t.release, t.id))
        for task in tasks:
            if not remaining_vehicles or trials >= trial_limit or perf_counter_ns() >= deadline:
                break
            ordered = sorted(remaining_vehicles, key=lambda v: (self._eta(v.node, task.pickup), v.id))
            staged = {**routes, **chosen}
            best = None
            target = None
            score_best = math.inf
            for vehicle in ordered[:4] if dispatch in ('joint', 'route') else ordered:
                route = plan(vehicle, task, now, staged)
                if route is None:
                    continue
                score = self._cost(route, now)
                if dispatch == 'joint':
                    with_candidate = {**staged, vehicle.id: route}
                    touch = self._affected(with_candidate, {vehicle.id}, now + 80, now, 4)
                    for other in touch:
                        peer = vehicles[other]
                        if other not in staged or peer.locked or peer.task is None:
                            continue
                        reference = plan(peer, peer.task, now, staged)
                        challenger = plan(peer, peer.task, now, with_candidate) if reference is not None else None
                        if reference is not None and challenger is not None:
                            score += max(0.0, self._cost(challenger, now) - self._cost(reference, now))
                        elif reference is not None and perf_counter_ns() < deadline and trials < trial_limit:
                            score += 300.0
                if score < score_best:
                    target, best, score_best = vehicle, route, score
                if dispatch not in ('joint', 'route'):
                    break
            if target is not None and best is not None:
                chosen[target.id] = best
                remaining_vehicles.remove(target)
        elapsed = (perf_counter_ns() - started) / 1_000_000
        changed = tuple(sorted(r for r, route in chosen.items() if vehicles[r].task is not None and vehicles[r].task != route.task))
        return Decision(tuple(sorted(chosen.items())), elapsed, trials, elapsed > budget_ms, scope, changed, keep_score, best_score)
