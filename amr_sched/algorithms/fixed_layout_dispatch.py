"""Causal empty-leg matching and bounded dwell for fixed-layout dispatch."""

from bisect import bisect_right
from collections import Counter
from math import isfinite

from amr_sched.algorithms.bmf_fj import tour_end_times


class FixedLayoutDispatch:
    def __init__(self, safe_nodes=()):
        self.safe_nodes = tuple(sorted(set(safe_nodes)))
        self.approaches = {}
        self.dwells = {}
        self.counts = Counter(dict.fromkeys((
            'chains_accepted', 'parking_roundtrips_avoided', 'safe_dwell_holds',
            'safe_dwell_evictions', 'safe_dwell_chains', 'lock_crossings_avoided',
        ), 0))

    @staticmethod
    def binding_locks(engine, arc):
        return (key for key, _ in engine.calendar.resources(arc.resource)
                if key.startswith(('opposing:', 'group:', 'conflict:')))

    def empty_leg(self, engine, agent, source, target, cache):
        key = agent.vehicle, source, target
        if key not in cache:
            path = engine.router.path(agent.vehicle, source, target)
            if path is None:
                return float('inf'), 0., 0
            elapsed = wait = crossings = 0
            previous = set()
            for arc in path:
                locks = set(self.binding_locks(engine, arc))
                conflict = 0
                for resource in locks - previous:
                    # Exclusive entries are ordered and disjoint. No future
                    # bookings, nor multiple charges within the same lock.
                    entries = engine.calendar.bookings.get(resource, ())
                    i = bisect_right(entries, (engine.now, float('inf')))
                    if i:
                        conflict = max(conflict, entries[i - 1][1] - engine.now - elapsed - wait)
                    crossings += 1
                wait += conflict
                elapsed += engine.router.arc_time(agent.vehicle, arc) + 1
                previous = locks
            cache[key] = elapsed, wait, crossings
        return cache[key]

    def dispatch_penalty(self, engine, agent, job, cache):
        _, wait, crossings = self.empty_leg(engine, agent, agent.home, job.origin, cache)
        return min(30, wait) * .25 + 2 * crossings

    def chain_score(self, engine, agent, job, source, home, earliest_due, cache):
        empty, wait, crossings = self.empty_leg(engine, agent, source, job.origin, cache)
        loaded = engine.router.distance(agent.vehicle, job.origin, job.destination)
        tail = engine.router.distance(agent.vehicle, job.destination, home)
        home_leg = engine.router.distance(agent.vehicle, source, home)
        # Incremental work over closing the current tour now. Charge the
        # replacement return (not a fictitious trip from the old dock).
        skip = max(0., job.due_s - earliest_due) if job.wagon is not None and isfinite(job.due_s) else 0.
        return empty + wait + 2 * crossings + loaded + tail - home_leg + 2 * skip

    def saves_home_roundtrip(self, engine, agent, job, direct, home, return_tail, home_ready):
        """Compare timing and empty travel/lock use on the live guarded calendar."""
        from amr_sched.unified_runtime.spatiotemporal_planner import TrajectoryRejected, verify_guarded_trajectory

        via_home = engine._route(agent, job, start_node=home, home=home)
        if via_home is None:
            return False
        owner, vehicle = str(job.id), agent.vehicle
        depart, _, claims = engine._plan_contiguous(via_home, home_ready, owner, start_node=home,
                                                    footprint=vehicle.footprint)
        if claims is None:
            return False
        try:
            verify_guarded_trajectory(engine.calendar, engine.topology, via_home,
                                      depart=depart, ready=home_ready, owner=owner, start_node=home,
                                      vehicle=vehicle, planned_epoch=engine.calendar.epoch,
                                      claims=claims, router=engine.router, arc_index=engine._traffic_arc_index,
                                      expected_dock_s=engine._approved_dock_s(agent, job))
        except TrajectoryRejected:
            return False

        def empty_cost(steps):
            seconds = 0
            locks, previous = 0, set()
            for step in steps:
                if step.milestone == 'picked':
                    break
                if step.resource.startswith('lane:'):
                    seconds += step.seconds
                    current = {key for key, _ in engine.calendar.resources(step.resource)
                               if key.startswith(('opposing:', 'group:', 'conflict:', 'follow_gate:'))}
                    locks += len(current - previous)
                    previous = current
            return seconds, locks

        direct_cost = empty_cost(direct.steps)
        home_cost = empty_cost((*return_tail, *via_home))
        direct_delivery, direct_return = tour_end_times(direct)
        home_return = depart + sum(s.seconds for s in via_home)
        home_delivery = depart
        for step in via_home:
            home_delivery += step.seconds
            if step.milestone == 'delivered':
                break
        return (direct_delivery <= home_delivery and direct_return <= home_return
                and all(a <= b for a, b in zip(direct_cost, home_cost)) and direct_cost != home_cost)

    def chained(self, engine, agent, source, job):
        def crossings(a, b):
            return Counter(key for arc in (engine.router.path(agent.vehicle, a, b) or ())
                           for key in self.binding_locks(engine, arc))

        self.counts['chains_accepted'] += 1
        self.counts['parking_roundtrips_avoided'] += 1
        via_home = crossings(source, agent.home) + crossings(agent.home, job.origin)
        self.counts['lock_crossings_avoided'] += sum((via_home - crossings(source, job.origin)).values())
        if self.dwells.pop(agent.id, None) is not None:
            self.counts['safe_dwell_chains'] += 1

    def eligible_dwell(self, engine, agent, node):
        if node not in self.safe_nodes or node == agent.home:
            return False
        resource = f'node:{node}'
        return (not engine.calendar.locks.get(resource)
                and not any(node in bays for bays in engine.topology.facilities.values())
                and not any(node in (other.home, engine._berth_pending.get(other.id)) for other in engine.agents)
                and engine._has_room(resource, agent.id, agent.vehicle.footprint))

    def register(self, agent, node, departure):
        self.dwells[agent.id] = node, departure
        self.counts['safe_dwell_holds'] += 1

    def evict(self, agent):
        if self.dwells.pop(agent.id, None) is not None:
            self.counts['safe_dwell_evictions'] += 1

    def audit(self):
        return dict(self.counts)
