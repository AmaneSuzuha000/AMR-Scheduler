"""Opt-in G3 traffic treatments; the calendar, not a routing score, authorizes motion."""
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass
from heapq import heappop, heappush
from itertools import count
from math import ceil, inf

from amr_sched.rf_mars.schema import node_resource
from amr_sched.rf_mars.traffic import Step

T0 = 'T0_contiguous'
T1A, T1B, T1 = 'T1a_multipath', 'T1b_berth', 'T1_path_berth'
T2, T3 = 'T2_segmented_buffer', 'T3_ea_cpsipp'
T4A, T4B, T4 = 'T4a_meso_routing', 'T4b_meso_dispatch', 'T4_meso_cpsipp'
T4_BATCHED = 'T4_batched'
T5 = 'T5_closed_loop'
T6 = 'T6_sgm_memir'
CONSOLE_MODES = (T0, T1, T2, T3, T4, T5, T6)
PRICED_DISPATCH = (T4B, T4, T4_BATCHED, T5)
PRICED_ROUTING = (T4A, T4, T4_BATCHED, T5)
MODES = (T0, T1A, T1B, T1, T2, T3, T4A, T4B, T4, T4_BATCHED, T5, T6)
WAIT = 'reserved_wait'
MAX_DOCK_HOLD_S = 30


@dataclass(frozen=True)
class Claim:
    resource: str
    start: int
    end: int
    owner: str


class TrajectoryRejected(ValueError):
    pass


class StaleTrajectory(TrajectoryRejected):
    pass


_SAFE_WAIT_CACHE: dict[int, tuple[object, frozenset[str]]] = {}


def safe_wait(topology, node):
    tid = id(topology)
    entry = _SAFE_WAIT_CACHE.get(tid)
    if entry is not None and entry[0] is topology:
        return node in entry[1]
    safe_kinds = {'safe_haven', 'staging', 'buffer', 'dock', 'parking'}
    safe_nodes = set(topology.staging)
    for nid, nobj in topology.nodes.items():
        if nobj.kind in safe_kinds:
            safe_nodes.add(nid)
    for docks in topology.facilities.values():
        safe_nodes.update(docks)
    frozen = frozenset(safe_nodes)
    if len(_SAFE_WAIT_CACHE) >= 32:
        _SAFE_WAIT_CACHE.clear()
    _SAFE_WAIT_CACHE[tid] = (topology, frozen)
    return node in frozen


def _overlap(entries, start, end):
    """Exclusive bookings are disjoint, unlike closure and FOLLOW intervals."""
    i = bisect_left(entries, (start,))
    return ((i > 0 and entries[i - 1][1] > start)
            or (i < len(entries) and entries[i][0] < end))


def _closure(calendar, key, start, end):
    return any(a < end and start < b for a, b in calendar.closures.get(key, ()))


def follow_capacity_conflict(entries, start, end, footprint, slots, units):
    """Find the first over-capacity boundary of a half-open traversal."""
    overlapping = []
    total_units = footprint
    for a, b, _, _, _, *size in entries:
        if a >= end:
            break
        if b > start:
            occupied = size[0] if size else 3
            overlapping.append((max(a, start), b, occupied))
            total_units += occupied
    if len(overlapping) + 1 <= slots and total_units <= units:
        return None
    active = []
    used = footprint
    for at, leave, occupied in overlapping:
        while active and active[0][0] <= at:
            used -= heappop(active)[1]
        heappush(active, (leave, occupied))
        used += occupied
        if len(active) + 1 > slots or used > units:
            return active[0][0]
    return None


def _follow_violation(calendar, row, arc_capacity, extra_lanes, extra_corridor):
    lane, group, direction, headway, start, end, _, footprint = row
    for entries in (calendar.follow_bookings.get(f'corridor:{group}', ()), extra_corridor):
        for a, b, d, *_ in entries:
            if a >= end + 1:
                break
            if direction != d and start < b + 1:
                return True
    lane_entries = calendar.follow_bookings.get(lane, ())
    for entries in (lane_entries, extra_lanes):
        for a, b, d, _, h, *_ in entries:
            sep = max(h, headway)
            if direction != d:
                if a < end + 1 and start < b + 1:
                    return True
            elif abs(a - start) < sep or (a <= start and end < b + sep) or (start < a and b < end + sep):
                return True
    meta = calendar.follow_meta[lane]
    slots = min(meta['capacity'], arc_capacity.slots)
    units = min(meta.get('max_units', arc_capacity.units), arc_capacity.units)
    if slots < 1 or footprint > units:
        return True
    entries = sorted((*lane_entries, *extra_lanes)) if extra_lanes else lane_entries
    return follow_capacity_conflict(entries, start, end, footprint, slots, units) is not None


def verify_guarded_trajectory(calendar, topology, steps, *, depart, ready, owner, start_node, vehicle,
                              planned_epoch, claims=None, end_node=None, router=None, arc_index=None,
                              transfer_nodes=None, expected_dock_s=None,
                              allow_partial_tail=False, allow_initial_cbf_stop=False, initial_load_state='empty',
                              finite_window=False, evacuation_reverse=False, evacuation_lanes=(),
                              evacuation_corridors=()):
    """Independently reconstruct and check a complete bundle, without calling plan().

    The caller holds the runtime's single writer from epoch check through commit.
    Legacy leases may coalesce touching headway padding owned by the same tour.

    ``evacuation_reverse`` marks a controlled corridor evacuation tail (R2 P0.4):
    only such a tail may legally re-enter a one-way corridor that has just been
    blocked by ``immobilize_carrier()``, and only along ``evacuation_lanes`` /
    ``evacuation_corridors``.  Ordinary dispatch tails keep the closure, direction
    and ``safe_wait`` / ``MAX_DOCK_HOLD_S`` contract untouched.
    """
    if evacuation_reverse and not (evacuation_lanes or evacuation_corridors):
        raise TrajectoryRejected('reverse evacuation without an exempt corridor')
    exempt_lanes = frozenset(evacuation_lanes)
    exempt_corridors = frozenset(f'corridor:{group}' for group in evacuation_corridors)
    # Only steps that are themselves marked ``evacuation_reverse`` may ignore a
    # closure, so a mixed tail (reverse retreat + ordinary forward run-out) never
    # buys closure immunity for its forward part.
    marker = {'reverse': False}

    def closed(key, start, end):
        if evacuation_reverse and marker['reverse'] and (key in exempt_lanes or key in exempt_corridors):
            return False
        return _closure(calendar, key, start, end)

    if calendar.epoch != planned_epoch:
        raise StaleTrajectory('calendar epoch changed')
    if type(depart) is not int or depart < ceil(ready) or start_node not in topology.nodes:
        raise TrajectoryRejected('invalid clock or origin')
    if depart > ceil(ready) and not safe_wait(topology, start_node):
        raise TrajectoryRejected('unsafe delayed departure')
    if transfer_nodes is not None:
        actions = [(s.milestone, s.resource) for s in steps if s.milestone in ('picked', 'delivered', 'home')]
        if actions != list(zip(('picked', 'delivered', 'home'), map(node_resource, transfer_nodes))):
            raise TrajectoryRejected('trajectory does not serve the assigned transfer')
    footprint = vehicle.footprint
    dock_s = vehicle.dock_s if expected_dock_s is None else expected_dock_s
    node, t = start_node, depart
    raw, follows = [], []
    follow_lanes, follow_corridors = defaultdict(list), defaultdict(list)
    if not topology.nodes[node].capacity.fits(1, footprint):
        raise TrajectoryRejected('origin footprint')
    previous = None
    milestones = []
    state = initial_load_state
    for i, step in enumerate(steps):
        resource, length, milestone = step.resource, step.seconds, step.milestone
        marked_reverse = bool(getattr(step, 'evacuation_reverse', False))
        if marked_reverse and not evacuation_reverse:
            raise TrajectoryRejected('reverse step outside a controlled evacuation tail')
        marker['reverse'] = marked_reverse and evacuation_reverse
        if type(length) is not int or length < 0:
            raise TrajectoryRejected('non-integer step duration')
        end = t + length
        meta = calendar.follow_meta.get(resource)
        if resource.startswith('lane:'):
            if not length or milestone or i + 1 == len(steps) or not steps[i + 1].resource.startswith('node:'):
                raise TrajectoryRejected('lane must end in explicit node transition')
            target = steps[i + 1].resource.removeprefix('node:')
            arc = (arc_index.get((node, target, resource)) if arc_index is not None else next((
                a for a in topology.outgoing[node] if a.target == target and a.resource == resource), None))
            if target in topology.staging and (i + 2 != len(steps) or (
                    steps[i + 1].milestone != 'home' and target != end_node)):
                raise TrajectoryRejected(f'parking berth is not a transit buffer: {target}')
            if arc is None or arc.max_vehicle_units < footprint or not arc.capacity.fits(1, footprint):
                raise TrajectoryRejected(f'lane continuity or clearance: {resource}')
            if router and getattr(router, 'arc_filter', None) is not None and not router.arc_filter(vehicle, arc, state):
                raise TrajectoryRejected(f'authored class/load-state clearance: {resource}')
            nominal = router.arc_time(vehicle, arc) if router else vehicle.travel_s(arc)
            if marker['reverse']:
                # Controlled low-speed reverse of a sealed corridor: never faster
                # than the integer motion clock, slower is the whole point.
                if length < ceil(nominal):
                    raise TrajectoryRejected('reverse lane duration below integer motion clock')
            elif allow_partial_tail and i in (0, 1):
                if length < ceil(nominal):
                    raise TrajectoryRejected('CBF partial-tail lane duration below integer motion clock')
            elif length != ceil(nominal):
                raise TrajectoryRejected('lane duration inconsistent with integer motion clock')
            if meta is not None:
                group, h = meta['group_id'], meta['headway_s']
                direction = (getattr(step, 'direction', 0)
                             or calendar.follow_directions.get((resource, node, target), 1))
                row = (resource, group, direction, h, t, end, owner, footprint)
                if (closed(resource, t, end) or closed(f'corridor:{group}', t, end)
                        or _follow_violation(calendar, row, arc.capacity, follow_lanes[resource], follow_corridors[group])):
                    raise TrajectoryRejected(f'FOLLOW conflict: {resource}')
                follows.append(row)
                follow_lanes[resource].append((t, end, direction, owner, h, footprint))
                follow_corridors[group].append((t, end, direction, owner))
            node = target
        elif resource == node_resource(node):
            if not topology.nodes[node].capacity.fits(1, footprint):
                raise TrajectoryRejected(f'node clearance: {node}')
            if milestone in {'picked', 'delivered', 'home'}:
                milestones.append(milestone)
                if milestone in {'picked', 'delivered'} and length != dock_s:
                    raise TrajectoryRejected(f'invalid {milestone} docking duration')
                if milestone == 'home' and (length or i != len(steps) - 1):
                    raise TrajectoryRejected('home must be the final instantaneous transition')
            elif milestone not in {'', WAIT}:
                raise TrajectoryRejected('unknown node milestone')
            if i == 0 and not milestone:
                raise TrajectoryRejected('unmarked initial dwell')
            if (milestone == WAIT or (not milestone and (length > 1 or previous == resource))):
                cbf_stop_ok = allow_initial_cbf_stop and i == 0 and milestone == WAIT
                terminal_hold = finite_window and i + 1 == len(steps) and milestone == WAIT
                if (not cbf_stop_ok and not safe_wait(topology, node)) or not (
                        length > 0 and (terminal_hold or length <= MAX_DOCK_HOLD_S)):
                    raise TrajectoryRejected(f'illegal hold: {node}')
                next_step = steps[i + 1] if i + 1 < len(steps) else None
                if not terminal_hold and (next_step is None or not (next_step.resource.startswith('lane:') or
                        (finite_window and next_step.resource == resource and
                         next_step.milestone in {'picked', 'delivered'}))):
                    raise TrajectoryRejected('wait must have a reserved exit')
            if not length and milestone != 'home':
                raise TrajectoryRejected('zero duration node transition')
        else:
            raise TrajectoryRejected(f'disconnected step: {resource}')
        if length:
            if meta is None:
                resources = [(resource, 1 if resource.startswith('lane:') else 0, end)]
                resources.extend((key, gap, end) for key, gap in calendar.locks.get(resource, ()))
            else:
                h = meta['headway_s']
                resources = [(f"follow_gate:{meta['group_id']}:{resource}", 0, t + h)]
                resources.extend((key, gap, end) for key, gap in calendar.locks.get(resource, ())
                                 if key.startswith('conflict:'))
            for key, gap, occupied_end in resources:
                if (closed(key, t, occupied_end)
                        or _overlap(calendar.bookings.get(key, ()), t, occupied_end + gap)):
                    raise TrajectoryRejected(f'exclusive resource conflict: {key}')
                raw.append((key, t, occupied_end + gap))
        if milestone in ('picked', 'delivered'):
            state = 'loaded' if milestone == 'picked' else 'empty'
        previous, t = resource, end
    if end_node is not None and node != end_node:
        raise TrajectoryRejected('unexpected final node')
    legal_milestones = (
        (['picked', 'delivered', 'home'], ['delivered', 'home'], ['home'], ['picked'], ['delivered'])
        if allow_partial_tail
        else (['picked', 'delivered', 'home'], ['home'], ['picked'], ['delivered'])
    )
    if finite_window:
        legal_milestones = (*legal_milestones, ['picked', 'delivered'])
    if milestones and milestones not in legal_milestones:
        raise TrajectoryRejected('invalid milestone sequence')
    exclusive = []
    for key, start, end in sorted(raw):
        if exclusive and exclusive[-1].resource == key and start <= exclusive[-1].end:
            old = exclusive[-1]
            exclusive[-1] = Claim(key, old.start, max(old.end, end), owner)
        else:
            exclusive.append(Claim(key, start, end, owner))
    if claims is not None:
        signature = lambda rows: tuple((r.resource, r.start, r.end, r.owner) for r in rows)
        provided_follow = tuple((*row, 3) if len(row) == 7 else row for row in claims[1])
        if signature(claims[0]) != signature(exclusive) or provided_follow != tuple(follows):
            raise TrajectoryRejected('supplied leases do not match trajectory')
    return tuple(exclusive), tuple(follows)


def materialize(bundle, factory):
    return tuple(factory(r.resource, r.start, r.end, r.owner) for r in bundle[0]), bundle[1]


def split_legs(steps):
    first = 0
    legs = []
    for i, step in enumerate(steps, 1):
        if step.milestone in ('picked', 'delivered', 'home'):
            legs.append(tuple(steps[first:i]))
            first = i
    if first != len(steps) or len(legs) != 3:
        raise ValueError('expected a complete three-leg tour')
    return legs


def path_steps(router, vehicle, path, final):
    return tuple(step for i, arc in enumerate(path) for step in (
        Step(arc.resource, router.arc_time(vehicle, arc)),
        final if i == len(path) - 1 else Step(node_resource(arc.target), 1),
    )) or (final,)


def penalty_paths(router, vehicle, source, target, k=6):
    """Deterministic penalty-based diverse shortest paths; no edits to the graph."""
    primary = router.path(vehicle, source, target)
    if not primary:
        return (primary,) if primary is not None else ()
    results = [primary]
    penalties = Counter()
    last = primary
    for _ in range(k - 1):
        penalties.update(a.resource for a in last)
        for scale in (4, 12, 32):
            heap, distances, prev = [(0, source)], {source: 0}, {}
            while heap:
                cost, u = heappop(heap)
                if cost != distances[u]:
                    continue
                if u == target:
                    break
                for a in router.topology.outgoing[u]:
                    if (a.max_vehicle_units < vehicle.footprint
                            or router.topology.nodes[a.target].capacity.units < vehicle.footprint):
                        continue
                    g = cost + router.arc_time(vehicle, a) + 1 + scale * penalties[a.resource]
                    if g < distances.get(a.target, inf):
                        distances[a.target], prev[a.target] = g, a
                        heappush(heap, (g, a.target))
            if target not in prev:
                break
            path, v = [], target
            while v != source:
                a = prev[v]
                path.append(a)
                v = a.source
            last = tuple(reversed(path))
            if last not in results:
                results.append(last)
                break
        else:
            continue
    return tuple(results)


def segmented_steps(calendar, topology, legs, starts, *, ready, owner, vehicle):
    """Forward scheduling of preselected legs. No partial leases are committed."""
    steps, t, depart, blocker = [], ready, None, None
    for i, (leg, origin) in enumerate(zip(legs, starts)):
        limit = None if i == 0 and origin in topology.staging else ceil(t) + MAX_DOCK_HOLD_S
        at, conflict, claims = calendar.plan(leg, t, owner, start_node=origin, latest_departure=limit,
                                             footprint=vehicle.footprint, build_claims=False)
        if claims is None:
            return None
        if depart is None:
            depart, blocker = at, conflict
        elif at > t:
            if at - t > MAX_DOCK_HOLD_S or not safe_wait(topology, origin):
                return None
            steps.append(Step(node_resource(origin), at - t, WAIT))
        steps.extend(leg)
        t = at + sum(s.seconds for s in leg)
    return tuple(steps), depart, blocker


class UnifiedEACPSIPPPlanner:
    """Bounded safe-interval search with exact G3 checks on all transitions.

    Non-haven arrival labels cannot dominate later arrivals. In a haven's
    safe interval, later departure labels are generated lazily; bounding
    their hold to 30 s preserves the anti-gridlock execution contract.
    """

    def __init__(self, router, *, native=True, max_expansions=900):
        self.router, self.topology = router, router.topology
        self.native = native
        self.max_expansions = max_expansions
        self.telemetry = Counter()
        self.native_contexts = {}
        self.lower_bounds = {}
        self.incoming = {}
        self._leg_cache = {}
        self._leg_cache_sig = None

    def __deepcopy__(self, memo):
        clone = type(self).__new__(type(self))
        memo[id(self)] = clone
        clone.router = self.router
        clone.topology = self.topology
        clone.native = self.native
        clone.max_expansions = self.max_expansions
        clone.telemetry = Counter(self.telemetry)
        clone.native_contexts = {}
        clone.lower_bounds = dict(self.lower_bounds)
        clone.incoming = dict(self.incoming)
        clone._leg_cache = {}
        clone._leg_cache_sig = None
        return clone

    def _lower_bound(self, vehicle, goal, dock):
        key = vehicle, goal, dock
        if key not in self.lower_bounds:
            if vehicle.footprint not in self.incoming:
                incoming = defaultdict(list)
                for a in self.topology.arcs:
                    if a.max_vehicle_units >= vehicle.footprint and self.topology.nodes[a.target].capacity.units >= vehicle.footprint:
                        incoming[a.target].append(a)
                self.incoming[vehicle.footprint] = incoming
            incoming = self.incoming[vehicle.footprint]
            d, heap = {goal: 0}, [(0, goal)]
            while heap:
                val, v = heappop(heap)
                if val != d[v]:
                    continue
                for a in incoming[v]:
                    n = val + self.router.arc_time(vehicle, a) + (dock if v == goal else 1)
                    if n < d.get(a.source, inf):
                        d[a.source] = n
                        heappush(heap, (n, a.source))
            self.lower_bounds[key] = d
        return self.lower_bounds[key]

    def _native(self, calendar, vehicle, start, final, ready, limit, observations):
        from ._adaptive_traffic_native import NativeCandidate
        if vehicle not in self.native_contexts:
            self.native_contexts[vehicle] = NativeCandidate.open(self.router, vehicle)
        native = self.native_contexts[vehicle]
        if native is None:
            self.telemetry['native_unavailable'] += 1
            return None
        self.telemetry['native_calls'] += 1
        result = native.plan(calendar, start, final, ready, limit, observations)
        self.telemetry['native_no_candidate'] += int(result is None)
        return result

    def plan_leg(self, calendar, vehicle, start, final, ready, limit, owner, *, price=None, observations=(),
                 price_sig=None, toll_counter=None):
        """Return steps beginning at ceil(ready), or None within this bounded search."""
        ready, limit = ceil(ready), int(limit)
        goal = final.resource.removeprefix('node:')
        if goal == start or ready >= limit:
            return None
        epoch = calendar.epoch
        can_cache = (price is None or price_sig is not None) and ready >= getattr(calendar, '_pruned_cutoff', -1)
        if can_cache:
            closures_dict = calendar.closures
            closures_count = sum(len(v) for v in closures_dict.values()) if closures_dict else 0
            sig = (id(calendar), epoch, closures_count, getattr(calendar, 'closure_exempt', frozenset()))
            if self._leg_cache_sig != sig:
                self._leg_cache.clear()
                self._leg_cache_sig = sig
            active_obs = tuple(
                (at, name, delay) for at, name, delay in observations
                if 0 <= ready - at <= 60 and delay > 0
            )
            lkey = (vehicle, start, final, ready, limit, price_sig, active_obs)
            hit = self._leg_cache.get(lkey)
            if hit is not None:
                cached_res, t_delta, toll_delta = hit
                for k, d in t_delta:
                    self.telemetry[k] += d
                if toll_delta and toll_counter is not None:
                    toll_counter['sgm_nonzero_directional_tolls'] += toll_delta
                return cached_res
            t_before = self.telemetry.copy()
            toll_before = toll_counter['sgm_nonzero_directional_tolls'] if toll_counter is not None else 0

        if self.native:
            native = self._native(calendar, vehicle, start, final, ready, limit, observations)
        else:
            self.telemetry['native_unavailable'] += 1
            native = None
        bound = None

        def cost(steps):
            t, total = ready, 0.
            for step in steps:
                if price and step.resource.startswith('lane:'):
                    total += price(step.resource, t)
                elif price and step.milestone == WAIT:
                    total += sum(price(step.resource, at) for at in range(t, t + step.seconds))
                t += step.seconds
            return t - ready + total

        chosen = None
        if native:
            try:
                nodes = [start, *(b.resource.removeprefix('node:') for a, b in zip(native, native[1:])
                                  if a.resource.startswith('lane:'))]
                if len(nodes) != len(set(nodes)):
                    raise TrajectoryRejected('SIPP leg revisits a node')
                verify_guarded_trajectory(calendar, self.topology, native, depart=ready, ready=ready, owner=owner,
                                          start_node=start, end_node=goal, vehicle=vehicle, planned_epoch=epoch,
                                          router=self.router, expected_dock_s=final.seconds)
            except TrajectoryRejected:
                self.telemetry['native_candidate_rejections'] += 1
                self.telemetry['native_rejected'] += 1
            else:
                self.telemetry['native_candidates_verified'] += 1
                bound = ready + cost(native)
                # Nonnegative tolls leave the unpriced static bound admissible.
                if bound == ready + self._lower_bound(vehicle, goal, final.seconds).get(start):
                    self.telemetry['native_selected'] += 1
                    chosen = native
                else:
                    limit = min(limit, ceil(bound) - 1 if not price else ceil(bound))
        if chosen is None:
            result = self._python(calendar, vehicle, start, goal, final, ready, limit, owner, price)
            if result is not None:
                try:
                    verify_guarded_trajectory(calendar, self.topology, result, depart=ready, ready=ready, owner=owner,
                                              start_node=start, end_node=goal, vehicle=vehicle, planned_epoch=epoch,
                                              router=self.router, expected_dock_s=final.seconds)
                except TrajectoryRejected:
                    self.telemetry['python_candidate_rejections'] += 1
                    result = None
            if native and bound is not None and (result is None or ready + cost(result) >= bound):
                self.telemetry['native_selected'] += 1
                chosen = native
            elif result is not None:
                self.telemetry['python_selected'] += 1
                chosen = result
        if can_cache:
            t_delta = tuple((k, v - t_before.get(k, 0)) for k, v in self.telemetry.items() if v != t_before.get(k, 0))
            toll_delta = (toll_counter['sgm_nonzero_directional_tolls'] - toll_before) if toll_counter is not None else 0
            if len(self._leg_cache) >= 2048:
                self._leg_cache.clear()
            self._leg_cache[lkey] = (chosen, t_delta, toll_delta)
        return chosen

    def tour_candidates(self, calendar, vehicle, starts, legs, ready, owner, bound, *, price=None, observations=(),
                        empty_legs_fixed=False, price_sig=None, toll_counter=None):
        """Carry up to three distinct service-completion times into each onward leg."""
        ready = ceil(ready)
        lower = [self._lower_bound(vehicle, leg[-1].resource.removeprefix('node:'), leg[-1].seconds).get(src, inf)
                 for src, leg in zip(starts, legs)]
        labels = [(ready, ready, ())]
        for i, (src, leg) in enumerate(zip(starts, legs)):
            limit = bound - sum(lower[i + 1:])
            found = {}
            home_departure = i == 0 and src in self.topology.staging
            last_dock = leg[-1]
            motion_s = sum(s.seconds for s in leg)
            for entered, depart, prefix in labels:
                latest = limit - lower[i]
                if not home_departure:
                    latest = min(latest, entered + MAX_DOCK_HOLD_S)
                if latest < entered:
                    continue

                def opening(steps, at, last=latest):
                    return calendar.plan(steps, at, owner, start_node=src, latest_departure=last,
                                         footprint=vehicle.footprint, build_claims=False)[0]

                def add(at, steps):
                    hold = at - entered
                    if hold and not home_departure:
                        if not safe_wait(self.topology, src) or not steps[0].resource.startswith('lane:'):
                            return
                        wait = (Step(node_resource(src), hold, WAIT),)
                        if opening(wait, entered, entered) != entered:
                            return
                    else:
                        wait = ()
                    finish = at + sum(s.seconds for s in steps)
                    if finish <= limit:
                        candidate = finish, at if home_departure else depart, (*prefix, *wait, *steps)
                        old = found.get(finish)
                        if old is None or (price and self._tour_cost(*candidate, price) < self._tour_cost(*old, price)):
                            found[finish] = candidate

                first = opening(leg, entered)
                if first <= latest:
                    add(first, leg)
                    if i < 2:
                        onward, _, _ = calendar.plan(legs[i + 1], first + motion_s, owner,
                                     start_node=starts[i + 1], footprint=vehicle.footprint,
                                     latest_departure=limit + MAX_DOCK_HOLD_S, build_claims=False)
                        for seed in sorted({first + 1, max(first + 1, onward - motion_s - MAX_DOCK_HOLD_S)}):
                            if seed <= latest:
                                at = opening(leg, seed)
                                if at <= latest:
                                    add(at, leg)

                # On empty legs under deadhead-bounded mode (T6), retain shortest empty path
                # with temporal safe-interval retiming only; spatial SIPP detours run on loaded leg 1.
                if empty_legs_fixed and i != 1:
                    continue

                # Seed the search at an actual exit opening. A busy access lane
                # can move this seed arbitrarily far past the dispatch clock.
                search_at = entered
                if home_departure:
                    goal = last_dock.resource.removeprefix('node:')
                    search_at = min((opening((Step(a.resource, self.router.arc_time(vehicle, a)),
                                              last_dock if a.target == goal else Step(node_resource(a.target), 1)), entered)
                                     for a in self.topology.outgoing[src] if a.max_vehicle_units >= vehicle.footprint
                                     and (a.target not in self.topology.staging or a.target == goal)), default=first)
                if (search_at <= latest and leg[0].resource.startswith('lane:')
                        and (price or first + motion_s > search_at + lower[i])):
                    result = self.plan_leg(calendar, vehicle, src, last_dock, search_at,
                                           min(limit, search_at + motion_s + 40), owner,
                                           price=price, observations=observations,
                                           price_sig=price_sig, toll_counter=toll_counter)
                    if result:
                        if result[0].milestone == WAIT:
                            search_at += result[0].seconds
                            result = result[1:]
                        if search_at <= latest:
                            add(search_at, result)
            if not found:
                self.telemetry[f'leg{i}'] += 1
                return ()
            ordered = sorted(found.values(), key=lambda label: self._tour_cost(*label, price))
            labels = ordered[:3]
        return labels

    @staticmethod
    def _tour_cost(finish, depart, steps, price):
        if not price:
            return finish, depart
        t, toll = depart, 0.
        for step in steps:
            if step.resource.startswith('lane:'):
                toll += price(step.resource, t)
            t += step.seconds
        return finish + toll, finish, depart

    def _python(self, calendar, vehicle, source, goal, final, start, limit, owner, price):
        self.telemetry['python_calls'] += 1
        lower = self._lower_bound(vehicle, goal, final.seconds)
        if start + lower.get(source, inf) > limit:
            return None
        serial = count()
        history = frozenset((source,))
        heap = [(lower[source], 0., next(serial), source, start, start, history, ())]
        best = {(source, start, start, history): 0.}
        interval_end = {}
        windows = {}
        expansions = 0
        while heap and expansions < self.max_expansions:
            _, g, _, node, t, entered, visited, path = heappop(heap)
            if g != best.get((node, t, entered, visited)):
                continue
            if node == goal:
                return path
            expansions += 1
            # Find the upper endpoint of this G3 node safe interval once.
            hold_key = node, entered
            if hold_key not in interval_end:
                nr = node_resource(node)
                blocked = (*calendar.bookings.get(nr, ()), *calendar.closures.get(nr, ()))
                interval_end[hold_key] = min((max(entered, row[0]) for row in blocked if row[1] > entered),
                                             default=limit)
            haven = safe_wait(self.topology, node)
            for arc in self.topology.outgoing[node]:
                v = arc.target
                if (v not in lower or arc.max_vehicle_units < vehicle.footprint or v in visited
                        or (v in self.topology.staging and v != goal)):
                    continue
                step = Step(arc.resource, self.router.arc_time(vehicle, arc))
                dwell = final if v == goal else Step(node_resource(v), 1)
                finish = t + step.seconds + dwell.seconds
                if finish + lower[v] > limit:
                    continue
                key = node, arc.resource, v, t
                if key not in windows:
                    windows[key] = calendar.can_depart_at((step, dwell), t, start_node=node,
                                                          footprint=vehicle.footprint)
                if not windows[key]:
                    continue
                wait = (Step(node_resource(node), t - entered, WAIT),) if t > entered else ()
                toll = price(arc.resource, t) if price else 0.
                cand = g + finish - t + toll
                state = (v, finish, finish, visited | {v})
                if cand < best.get(state, inf):
                    best[state] = cand
                    heappush(heap, (cand + lower[v], cand, next(serial), *state, (*path, *wait, step, dwell)))
            nxt = t + 1
            if (haven and nxt <= interval_end[hold_key] and nxt - entered <= MAX_DOCK_HOLD_S
                    and nxt + lower[node] <= limit):
                cand = g + 1 + (price(node_resource(node), t) if price else 0.)
                state = (node, nxt, entered, visited)
                if cand < best.get(state, inf):
                    best[state] = cand
                    heappush(heap, (cand + lower[node], cand, next(serial), *state, path))
        if heap:
            self.telemetry['python_expansion_cuts'] += 1
        return None


class TrafficTreatment:
    """Evaluate opt-in policy increments against a fixed-G3 incumbent."""

    def __init__(self, router, mode, native):
        self.mode = mode
        self.paths = {}
        self._verify_cache = {}
        self._verify_cache_sig = None
        self.sipp = (UnifiedEACPSIPPPlanner(router, native=native, max_expansions=120)
                     if mode in (T3, T4A, *PRICED_DISPATCH, T6) else None)
        if mode == T6:
            from .sgm_memir_traffic import SGMMemirTrafficController
            self.sgm_memir = SGMMemirTrafficController(router)
        else:
            self.sgm_memir = None

    def checkpoint(self) -> dict:
        """Capture mutable traffic-treatment state without copying native locks/handles."""
        return {
            'paths': dict(self.paths),
            'sipp_telemetry': Counter(self.sipp.telemetry) if self.sipp is not None else None,
            'sgm_memir': self.sgm_memir.clone() if self.sgm_memir is not None else None,
        }

    def restore(self, saved: dict) -> None:
        """Restore mutable traffic-treatment state in place while retaining native contexts."""
        self.paths.clear()
        self.paths.update(saved['paths'])
        self._verify_cache.clear()
        self._verify_cache_sig = None
        if self.sipp is not None and saved['sipp_telemetry'] is not None:
            self.sipp.telemetry.clear()
            self.sipp.telemetry.update(saved['sipp_telemetry'])
            self.sipp._leg_cache.clear()
            self.sipp._leg_cache_sig = None
            for nc in self.sipp.native_contexts.values():
                if nc is not None and hasattr(nc, 'projection'):
                    nc.projection.clear()
        if saved['sgm_memir'] is not None:
            self.sgm_memir = saved['sgm_memir'].clone()
        elif self.sgm_memir is not None:
            self.sgm_memir = None

    @staticmethod
    def _berths(engine, agent, destination):
        occupied = defaultdict(list)
        for a in engine.agents:
            occupied[a.home].append(a.vehicle.footprint)
            if a.id in engine._berth_pending:
                occupied[engine._berth_pending[a.id]].append(a.vehicle.footprint)
        candidates = []
        for home in engine.topology.staging:
            if home == agent.home:
                continue
            units = occupied.get(home, ())
            if not engine.topology.nodes[home].capacity.fits(len(units) + 1, sum(units) + agent.vehicle.footprint):
                continue
            distance = engine.router.distance(agent.vehicle, destination, home)
            if distance is not None:
                candidates.append((distance, home))
        return [home for _, home in sorted(candidates)[:3]]

    def propose(self, engine, agent, job, baseline, epoch, claim_factory):
        mode, calendar, vehicle = self.mode, engine.calendar, agent.vehicle
        owner, now = str(job.id), engine.now
        best, best_shifts = baseline, engine._traffic_shifts
        price = None
        price_sig = None
        toll_counter = None
        if mode in PRICED_ROUTING:
            engine._meso.update(calendar, now)
            if engine._meso.prices:
                price = lambda resource, at: engine._meso.toll(calendar, resource, at)
                price_sig = ('meso', tuple(sorted(engine._meso.prices.items())))
        elif mode == T6 and self.sgm_memir is not None:
            price = lambda resource, at: self.sgm_memir.directional_toll(calendar, resource, at)
            price_sig = ('sgm', self.sgm_memir._delay_rev)
            toll_counter = self.sgm_memir.telemetry
        policy = type(baseline)

        closures_dict = calendar.closures
        closures_count = sum(len(v) for v in closures_dict.values()) if closures_dict else 0
        verify_sig = (id(calendar), epoch, closures_count, getattr(calendar, 'closure_exempt', frozenset()))
        if self._verify_cache_sig != verify_sig:
            self._verify_cache.clear()
            self._verify_cache_sig = verify_sig

        original = engine._route(agent, job)
        orig_empty_s = None
        if mode == T6 and self.sgm_memir is not None:
            from .sgm_memir_traffic import empty_and_loaded_lane_seconds
            orig_empty_s, _ = empty_and_loaded_lane_seconds(original)
        base_finish = baseline.depart_s + sum(s.seconds for s in baseline.steps)
        expected_dock_s = engine._approved_dock_s(agent, job)
        pruned_cutoff = getattr(calendar, '_pruned_cutoff', -1)

        def rank(steps, depart):
            finish = depart + sum(step.seconds for step in steps)
            if mode == T6 and self.sgm_memir is not None:
                cand_empty_s, _ = empty_and_loaded_lane_seconds(steps)
                sgm_toll = self.sgm_memir.loaded_leg_toll(calendar, engine._arc_endpoints, agent.home, steps, depart)
                return finish + sgm_toll + 0.25 * (cand_empty_s - orig_empty_s), finish, depart
            penalty = engine._meso.tour_penalty(calendar, steps, depart) if price else 0.
            return finish + penalty, finish, depart

        best_rank = rank(best.steps, best.depart_s)
        unpriced = baseline
        unpriced_rank = best_rank[1:]
        sipp_eligible = False

        def consider(steps, depart=None, conflict=None, audit=None, stage=None, lazy_audit=None):
            nonlocal best, best_rank, best_shifts, unpriced, unpriced_rank
            claims = None
            from_plan = False
            if depart is None:
                depart, conflict, _ = calendar.plan(steps, now, owner, start_node=agent.home, audit=None,
                                                    footprint=vehicle.footprint, build_claims=False)
                from_plan = True
            if mode == T6 and self.sgm_memir is not None:
                cand_empty_s, _ = empty_and_loaded_lane_seconds(steps)
                cand_finish = depart + sum(s.seconds for s in steps)
                if not self.sgm_memir.allows_candidate(orig_empty_s, cand_empty_s, finish_gain_s=base_finish - cand_finish):
                    engine._traffic_counts['sgm_deadhead_guard_rejects'] += 1
                    return
            score = rank(steps, depart)
            if score >= best_rank and score[1:] >= unpriced_rank:
                return
            if from_plan:
                _, _, claims = calendar.plan(steps, now, owner, start_node=agent.home, audit=None,
                                             footprint=vehicle.footprint, build_claims=True)
            materialized = None
            use_vcache = (calendar.epoch == epoch and isinstance(depart, int) and depart >= pruned_cutoff)
            if use_vcache:
                ready_ceil = ceil(now)
                if depart < ready_ceil or agent.home not in engine.topology.nodes or (
                    depart > ready_ceil and not safe_wait(engine.topology, agent.home)
                ):
                    engine._traffic_counts['candidate_bundle_rejections'] += 1
                    return
                vkey = (steps, depart, agent.home, vehicle, expected_dock_s)
                vhit = self._verify_cache.get(vkey)
                if vhit is False:
                    engine._traffic_counts['candidate_bundle_rejections'] += 1
                    return
                if vhit is not None:
                    excl_tpl, follow_tpl, c_owner, c_mat = vhit
                    if claims is not None:
                        c0_sig = tuple((r.resource, r.start, r.end) for r in claims[0])
                        c1_sig = tuple((*row[:6], row[7] if len(row) > 7 else 3) for row in claims[1])
                        if (c0_sig != excl_tpl or c1_sig != follow_tpl
                                or any(r.owner != owner for r in claims[0])
                                or any(row[6] != owner for row in claims[1])):
                            engine._traffic_counts['candidate_bundle_rejections'] += 1
                            return
                        materialized = claims
                    elif c_owner == owner and c_mat is not None:
                        materialized = c_mat
                    else:
                        materialized = (
                            tuple(claim_factory(res, s, e, owner) for res, s, e in excl_tpl),
                            tuple((lr, g, d, h, s, e, owner, fp) for lr, g, d, h, s, e, fp in follow_tpl),
                        )
                        self._verify_cache[vkey] = (excl_tpl, follow_tpl, owner, materialized)
            if materialized is None:
                try:
                    leases = verify_guarded_trajectory(calendar, engine.topology, steps, depart=depart, ready=now,
                             owner=owner, start_node=agent.home, vehicle=vehicle, planned_epoch=epoch,
                             claims=claims, router=engine.router, arc_index=engine._traffic_arc_index,
                              expected_dock_s=expected_dock_s)
                except TrajectoryRejected:
                    if use_vcache and claims is None:
                        if len(self._verify_cache) >= 4096:
                            self._verify_cache.clear()
                        self._verify_cache[vkey] = False
                    engine._traffic_counts['candidate_bundle_rejections'] += 1
                    return
                materialized = claims if claims is not None else materialize(leases, claim_factory)
                if use_vcache:
                    excl_tpl = tuple((r.resource, r.start, r.end) for r in leases[0])
                    follow_tpl = tuple((row[0], row[1], row[2], row[3], row[4], row[5], row[7]) for row in leases[1])
                    if len(self._verify_cache) >= 4096:
                        self._verify_cache.clear()
                    self._verify_cache[vkey] = (excl_tpl, follow_tpl, owner, materialized)
            # Only compute full conflict audit if this verified candidate actually wins best or needs conflict attribution
            if score < best_rank or (lazy_audit is not None and lazy_audit[2] and score[1:] < unpriced_rank):
                if from_plan:
                    audit = []
                    calendar.plan(steps, now, owner, start_node=agent.home, audit=audit,
                                  footprint=vehicle.footprint, build_claims=False)
                elif lazy_audit is not None:
                    a_steps, a_limit, a_set_conflict = lazy_audit
                    audit = []
                    calendar.plan(a_steps, now, owner, start_node=agent.home, audit=audit,
                                  footprint=vehicle.footprint, latest_departure=a_limit, build_claims=False)
                    if a_set_conflict:
                        conflict = audit[0][0] if audit else None
            candidate = policy(steps, depart, conflict, materialized)
            if score[1:] < unpriced_rank:
                unpriced, unpriced_rank = candidate, score[1:]
            if score < best_rank:
                if price:
                    engine._traffic_counts['accepted_priced_candidates'] += 1
                best, best_shifts, best_rank = candidate, tuple(audit or ()), score
                if stage:
                    engine._traffic_counts[stage] += 1

        bases = [original]
        if mode != T1A:
            berth_list = (self.sgm_memir.rank_berths(engine, agent, job.destination)
                          if (mode == T6 and self.sgm_memir is not None)
                          else self._berths(engine, agent, job.destination))
            for berth in berth_list:
                steps = engine._route(agent, job, home=berth)
                if steps:
                    bases.append(steps)
                    consider(steps)
        if mode != T1B and engine._traffic_has_cycles and (price or baseline.depart_s > ceil(now)):
            for base in bases[:2]:
                legs = split_legs(base)
                nodes = (agent.home, job.origin, job.destination, base[-1].resource.removeprefix('node:'))
                leg_indices = ((1,) if (mode == T6 and self.sgm_memir.empty_detour_cap_s <= 0) else (0, 1, 2))
                for i in leg_indices:
                    src, dst = nodes[i], nodes[i + 1]
                    key = vehicle, src, dst
                    if key not in self.paths:
                        self.paths[key] = penalty_paths(engine.router, vehicle, src, dst)
                    for path in self.paths[key][1:]:
                        test = legs.copy()
                        test[i] = path_steps(engine.router, vehicle, path, legs[i][-1])
                        consider(tuple(s for leg in test for s in leg))
        if mode in (T1A, T1B, T1):
            return best, best_shifts, unpriced, sipp_eligible
        starts = agent.home, job.origin, job.destination
        for path in dict.fromkeys((best.steps, original)):
            legs = split_legs(path)
            candidate = segmented_steps(calendar, engine.topology, legs, starts, ready=now, owner=owner, vehicle=vehicle)
            if candidate:
                lazy = (legs[0], None, False) if candidate[1] > ceil(now) else None
                consider(*candidate, audit=None, stage='segmented_tour_improvements', lazy_audit=lazy)
        if self.sipp is None:
            return best, best_shifts, unpriced, sipp_eligible
        target = best.steps[-1].resource.removeprefix('node:')
        paths = original if target == agent.home else engine._route(agent, job, home=target)
        legs = split_legs(paths)
        if not price and best_rank[1] <= ceil(now) + sum(s.seconds for s in paths):
            return best, best_shifts, unpriced, sipp_eligible
        sipp_eligible = True
        bound = min(ceil(best_rank[0]), best_rank[1] + 40) if price else int(best_rank[1])
        for _, depart, steps in self.sipp.tour_candidates(calendar, vehicle, starts, legs, now, owner, bound,
                         price=price, observations=tuple(engine._traffic_observations),
                         empty_legs_fixed=(mode == T6 and self.sgm_memir.empty_detour_cap_s <= 0),
                         price_sig=price_sig, toll_counter=toll_counter):
            lazy = (split_legs(steps)[0], depart, True) if depart > ceil(now) else None
            consider(steps, depart, None, audit=None, stage='sipp_tour_improvements', lazy_audit=lazy)
        return best, best_shifts, unpriced, sipp_eligible
