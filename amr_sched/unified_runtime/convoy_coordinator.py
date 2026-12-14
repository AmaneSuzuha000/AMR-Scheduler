"""Causal directional admission ahead of the unchanged G3 safety calendar."""

from collections import Counter, defaultdict
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Gate:
    corridor: str
    direction: int
    lane: str
    exit: str
    enter: int
    leave: int
    exit_s: int


class ConvoyCoordinator:
    max_consecutive_after_reverse = 3
    max_reverse_wait_s = 60.0

    def __init__(self, topology, calendar, *, phase_lanes=(), batch=True):
        self.batch = batch
        self.phase_lanes = frozenset(phase_lanes)
        self.lanes = {}
        self.modes = {}
        self.phase = {}
        self.waiters = {}
        self._waiting_jobs = defaultdict(set)
        self._exclusive_directions = {}
        self._nodes = dict(topology.nodes)
        self.counts = Counter(dict.fromkeys((
            'batches_formed', 'same_dir_follows', 'reverse_starvation_flips',
            'downstream_drain_blocks', 'exclusive_violations', 'clearance_phase_flips',
            'max_reverse_priority_wait_s', 'max_reverse_drain_s',
        ), 0))
        for arc in topology.arcs:
            if not batch and arc.resource not in self.phase_lanes:
                continue
            source, target = arc.source, arc.target
            meta = calendar.follow_meta.get(arc.resource)
            corridor = f"corridor:{meta['group_id']}" if meta else next(
                (k for k, _ in calendar.locks.get(arc.resource, ()) if k.startswith('opposing:')), arc.resource)
            direction = calendar.follow_directions.get((arc.resource, source, target), 1 if source < target else -1)
            self.lanes[arc.resource, source] = corridor, direction, target
            self.modes[corridor] = 'FOLLOW' if meta else 'EXCLUSIVE'

    def gates(self, steps, node, *, loaded_only=False):
        """Timed ingress and drain windows, stopping before the return tail."""
        elapsed = 0
        loaded = not loaded_only
        for i, step in enumerate(steps or ()):
            if step.resource.startswith('node:'):
                node = step.resource[5:]
                if step.milestone == 'picked':
                    loaded = True
                if step.milestone == 'delivered':
                    break
            elif loaded and (lane := self.lanes.get((step.resource, node))):
                corridor, direct, target = lane
                yield Gate(corridor, direct, step.resource, target, elapsed, elapsed + step.seconds,
                           steps[i + 1].seconds if i + 1 < len(steps) else 1)
                node = target
            elapsed += step.seconds

    def gate(self, steps, node):
        gates = tuple(self.gates(steps, node))
        # Coordinate the meaningful shared wave rather than the parking spur.
        return next((g for g in gates if self.modes[g.corridor] == 'FOLLOW'), None) or next(
            self.gates(steps, node, loaded_only=True), gates[0] if gates else None)

    def active_direction(self, gate, calendar, now):
        # Keep only directions backed by a live/future exclusive calendar lease.
        live = set()
        for resource, owner, start in self._exclusive_directions:
            if any(s == start and o == owner and end > now
                   for s, end, o in calendar.bookings.get(resource, ())):
                live.add((resource, owner, start))
        self._exclusive_directions = {k: v for k, v in self._exclusive_directions.items() if k in live}
        key = gate.corridor
        if self.modes[key] == 'FOLLOW':
            active = [(d, e) for s, e, d, _ in calendar.follow_bookings.get(key, ()) if s <= now < e]
        else:
            active = [(self._exclusive_directions.get((key, owner, s)), e)
                      for s, e, owner in calendar.bookings.get(key, ()) if s <= now < e]
        return (active[0][0], len(active), max(e for _, e in active)) if active else (None, 0, now)

    def _needs_reverse(self, key, now):
        waiter = self.waiters.get(key)
        return bool(waiter and (self.phase[key][1] >= self.max_consecutive_after_reverse
                                or now - waiter[1] >= self.max_reverse_wait_s or not self.batch))

    def forget(self, live_jobs):
        for key, jobs in list(self._waiting_jobs.items()):
            jobs.intersection_update(live_jobs)
            if not jobs:
                self._waiting_jobs.pop(key, None)
                self.waiters.pop(key, None)
                self.phase[key] = self.phase[key][0], 0

    def observe(self, gate, jid, calendar, now):
        if gate is None:
            return
        key, direction = gate.corridor, gate.direction
        if key not in self.phase:
            active, _, _ = self.active_direction(gate, calendar, now)
            self.phase[key] = active or direction, 0
        if direction != self.phase[key][0]:
            self.waiters.setdefault(key, (direction, now))
            self._waiting_jobs[key].add(jid)

    def _drain_blocked(self, gate, calendar, start, duration, footprint, occupants, owner):
        resource = f'node:{gate.exit}'
        actual = occupants.get(resource, {})
        # Live occupants with a timed exit are represented by the calendar;
        # those still present at the proposed arrival also consume capacity.
        leases = calendar.bookings.get(resource, ())
        occupants_at_exit = [size for aid, size in actual.items() if aid != owner]
        active_leases = sum(a <= start < b for a, b, _ in leases)
        capacity = self._nodes[gate.exit].capacity
        if not capacity.fits(max(active_leases, len(occupants_at_exit)) + 1,
                             sum(occupants_at_exit) + footprint):
            return True
        # The guarded writer reserves one exclusive node lease, even at a
        # multi-slot node; preview that same (possibly stricter) drain rule.
        return calendar._next_conflict(resource, start, start + max(1, duration)) is not None

    def preference(self, gate, calendar, now, footprint, occupants, aid):
        if gate is None:
            return 0.
        key, direction = gate.corridor, gate.direction
        if self._needs_reverse(key, now):
            return -45. if self.waiters[key][0] == direction else 45.
        active, count, _ = self.active_direction(gate, calendar, now)
        if not self.batch or not count or active != direction:
            return 0.
        if self.modes[key] == 'EXCLUSIVE':
            return -2.
        start, end = now + gate.enter, now + gate.leave
        lane = gate.lane
        if (calendar._next_follow_conflict(calendar.follow_meta[lane], lane, direction, start, end, footprint) is None
                and not self._drain_blocked(gate, calendar, end, gate.exit_s, footprint, occupants, aid)):
            return -12.
        return 0.

    def order(self, items, now):
        """Give the earned reverse turn precedence without relaxing any lease."""
        def rank(row):
            _, gate = row
            if gate is None:
                return 1
            waiter = self.waiters.get(gate.corridor)
            if self._needs_reverse(gate.corridor, now):
                return 0 if waiter[0] == gate.direction else 2
            return 1
        return [item for item, _ in sorted(items, key=rank)]

    def admit(self, gate, steps, source, calendar, now, depart, jid, footprint, occupants, aid, *, ready=None):
        self.observe(gate, jid, calendar, now)
        if gate and self._needs_reverse(gate.corridor, now) and self.waiters[gate.corridor][0] != gate.direction:
            return False
        for ingress in self.gates(steps, source):
            key, direction = ingress.corridor, ingress.direction
            if self.modes[key] != 'FOLLOW':
                continue
            start, end = depart + ingress.enter, depart + ingress.leave
            # First examine the requested ingress: if the guarded calendar
            # moved it to protect the exit, count the drain-induced deferral.
            requested = depart if ready is None else ready
            for t in dict.fromkeys((requested, depart)):
                a, b = t + ingress.enter, t + ingress.leave
                if any(d == direction and owner != str(jid) and s < b and a < e
                       for s, e, d, owner, *_ in calendar.follow_bookings.get(ingress.lane, ())):
                    occupied = occupants if t == now else {}
                    if self._drain_blocked(ingress, calendar, b, ingress.exit_s, footprint, occupied, aid):
                        self.counts['downstream_drain_blocks'] += 1
                        if (a, b) == (start, end):
                            return False
        return True

    def committed(self, gate, plan, calendar, *, now, source, jid):
        for ingress in self.gates(plan.steps, source):
            key = ingress.corridor
            if self.modes[key] == 'EXCLUSIVE':
                start = plan.depart_s + ingress.enter
                self._exclusive_directions[key, str(jid), start] = ingress.direction
        if not gate:
            return
        key, direction = gate.corridor, gate.direction
        phase, count = self.phase.get(key, (direction, 0))
        if direction != phase:
            waiter = self.waiters.pop(key, None)
            self._waiting_jobs.pop(key, None)
            if waiter and self._needs_reverse_at_commit(waiter, count, now):
                self.counts['reverse_starvation_flips'] += 1
                wait = now - waiter[1]
                self.counts['max_reverse_priority_wait_s'] = max(self.counts['max_reverse_priority_wait_s'], wait)
                self.counts['max_reverse_drain_s'] = max(self.counts['max_reverse_drain_s'], plan.depart_s - now)
            if not self.batch or gate.lane in self.phase_lanes:
                self.counts['clearance_phase_flips'] += 1
            count = 0
        if self.batch and direction == phase and count == 1:
            self.counts['batches_formed'] += 1
        self.phase[key] = direction, count + 1 if key in self.waiters else 0
        for lane, _, direct, _, start, _, owner, *_ in plan.claims[1]:
            if any(s <= start < e and d == direct and other != owner
                   for s, e, d, other, *_ in calendar.follow_bookings[lane]):
                self.counts['same_dir_follows'] += 1
                break

    def _needs_reverse_at_commit(self, waiter, count, now):
        return count >= self.max_consecutive_after_reverse or now - waiter[1] >= self.max_reverse_wait_s

    def audit(self):
        return dict(self.counts)
