"""Incremental RF-MARS production and drainable, guarded fleet execution."""

from bisect import bisect_left, insort
from collections import defaultdict
from copy import deepcopy
from dataclasses import asdict, dataclass, replace
from heapq import heappush
from math import atan2, ceil, dist, isfinite
from typing import Any

from amr_sched.algorithms.ca_sg_ladp import RollingHorizon, TourProposal
from amr_sched.algorithms.deta import DETA
from amr_sched.algorithms.headway_cbf import Circle, HeadwayCBF, MetricShield, ResourceState, ShieldConfig
from amr_sched.cvcr.snapshot import TaskSnapshot
from amr_sched.reservation import Interval, ReservationTable
from amr_sched.rf_mars.hetero_fleet import CLASSES, PAYLOAD_UNITS
from amr_sched.rf_mars.kitting_dag import (
    KITTING_PREDECESSORS, TURNAROUND_TARGET_S, Workload, calendar_kpis, make_workload,
)
from amr_sched.rf_mars.schema import BRANCHES, STAGES, Arc, Capacity, Node, Topology, Zone
from amr_sched.rf_mars.simulator import RunConfig, Simulator
from amr_sched.rf_mars.topologies import SCENARIOS, build_topology
from amr_sched.rf_mars.traffic import Closure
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
    """Book complete tours from a reserved home berth to the same berth.

    Supports both exclusive locks (``G3.exclusive_lock``) and directional
    headway-following corridors (``G3.headway_following``) with FIFO headway
    separation, opposing-direction exclusion, and no-overtaking guarantees.
    """

    def __init__(self, closures, locks, table_type, follow_meta=None, follow_directions=None):
        self.locks = locks
        self.follow_meta = dict(follow_meta or {})
        self.follow_directions = dict(follow_directions or {})
        self.table_type = table_type
        self.table = table_type()
        self.bookings = defaultdict(list)
        self.follow_bookings = defaultdict(list)
        self.closures = defaultdict(list)
        for closure in closures:
            self.closures[closure.resource].append((closure.start_s, closure.end_s))

    def resources(self, resource):
        """Return the segment or holding resource and its shared safety locks."""
        meta = self.follow_meta.get(resource)
        if meta is not None:
            # Directional conflict locks remain exclusive via self.locks, while the lane itself uses follow_meta.
            conflict_only = tuple((k, g) for k, g in self.locks.get(resource, ()) if k.startswith('conflict:'))
            return ((resource, meta['headway_s']), *conflict_only)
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

    def _next_follow_conflict(self, meta, lane_resource, direction, start, end):
        """Enforce opposing-direction exclusion, corridor capacity, and FIFO headway separation."""
        group_id = meta['group_id']
        headway = meta['headway_s']
        cap = meta['capacity']
        # 1. Whole-corridor opposing-direction exclusion (sorted by start_s)
        for s2, e2, d2, _ in self.follow_bookings.get(f'corridor:{group_id}', ()):
            if s2 >= end + 1:
                break
            if d2 != direction and start < e2 + 1:
                return e2 + 1
        # 2. Same-segment FIFO headway + exit separation (no overtaking) + capacity (sorted by start_s)
        concurrent = 0
        earliest_end = None
        for s2, e2, d2, _, h2 in self.follow_bookings.get(lane_resource, ()):
            sep = max(headway, h2)
            if s2 >= end + sep + 1 and abs(start - s2) >= sep:
                break
            if d2 != direction:
                if s2 < end + 1 and start < e2 + 1:
                    return e2 + 1
                continue
            if abs(start - s2) < sep:
                return max(start + 1, s2 + sep)
            if s2 <= start and end < e2 + sep:
                return max(start + 1, start + (e2 + sep - end))
            if start < s2 and e2 < end + sep:
                return max(start + 1, e2 + sep)
            if s2 < end and start < e2:
                concurrent += 1
                earliest_end = e2 if earliest_end is None else min(earliest_end, e2)
        if concurrent >= cap and earliest_end is not None:
            return max(start + 1, earliest_end)
        return None

    def plan(self, steps, ready, owner, *, start_node=None):
        """Find a contiguous tour with a vacant exit at each timed step."""
        offset = 0
        needs = []
        follow_needs = []
        current_node = start_node
        for idx, step in enumerate(steps):
            next_node = (
                steps[idx + 1].resource.removeprefix('node:')
                if idx + 1 < len(steps) and steps[idx + 1].resource.startswith('node:')
                else None
            )
            if step.seconds:
                end = offset + step.seconds
                meta = self.follow_meta.get(step.resource)
                if meta is not None:
                    direction = self.follow_directions.get((step.resource, current_node, next_node), 1)
                    follow_needs.append((step.resource, meta, direction, offset, end))
                    gate_key = f"follow_gate:{meta['group_id']}:{step.resource}"
                    needs.append((gate_key, offset, offset + meta['headway_s'], offset + meta['headway_s'], False))
                    for k, gap in self.locks.get(step.resource, ()):
                        if k.startswith('conflict:'):
                            needs.append((k, offset, end, end + gap, True))
                else:
                    for key, gap in self.resources(step.resource):
                        needs.append((key, offset, end, end + gap, True))
                offset = end
            if step.resource.startswith('node:'):
                current_node = step.resource.removeprefix('node:')
            elif next_node is not None:
                current_node = next_node
        depart = ceil(ready)
        first_conflict = None
        items = (
            [(True, res, offset, end, padded) for res, offset, end, padded, _ in needs]
            + [(False, lane_res, meta, direction, offset, end) for lane_res, meta, direction, offset, end in follow_needs]
        )
        n_items = len(items)
        if n_items:
            idx = 0
            clean = 0
            while clean < n_items:
                item = items[idx]
                if item[0]:
                    _, resource, offset, end, padded = item
                    while True:
                        start = depart + offset
                        blocked_until = next((b for a, b in self.closures.get(resource, ())
                                              if a < depart + end and start < b), None)
                        if blocked_until is None:
                            blocked_until = self._next_conflict(resource, start, depart + padded)
                        if blocked_until is None:
                            break
                        first_conflict = first_conflict or resource
                        depart = max(depart + 1, blocked_until - offset)
                        clean = 0
                else:
                    _, lane_res, meta, direction, offset, end = item
                    while True:
                        start = depart + offset
                        seg_end = depart + end
                        blocked_until = next((b for a, b in self.closures.get(lane_res, ())
                                              if a < seg_end and start < b), None)
                        if blocked_until is None:
                            blocked_until = self._next_follow_conflict(meta, lane_res, direction, start, seg_end)
                        if blocked_until is None:
                            break
                        first_conflict = first_conflict or lane_res
                        depart = max(depart + 1, blocked_until - offset)
                        clean = 0
                clean += 1
                idx = (idx + 1) % n_items
        claims = []
        for key, a, _, b, _ in sorted(needs):
            if claims and claims[-1].resource == key and depart + a <= claims[-1].end:
                claims[-1] = replace(claims[-1], end=max(claims[-1].end, depart + b))
            else:
                claims.append(_Claim(key, depart + a, depart + b, owner))
        return depart, first_conflict, (tuple(claims), tuple(
            (lane_res, meta['group_id'], direction, meta['headway_s'], depart + a, depart + b, owner)
            for lane_res, meta, direction, a, b in follow_needs
        ))

    def commit(self, claim_bundle):
        """Publish all leases together after checking them against existing tours."""
        if isinstance(claim_bundle, tuple) and len(claim_bundle) == 2 and (
            not claim_bundle[0] or isinstance(claim_bundle[0][0], _Claim)
        ) and not (claim_bundle[1] and isinstance(claim_bundle[1][0], _Claim)):
            claims, follow_claims = claim_bundle
        else:
            claims, follow_claims = claim_bundle, ()
        for claim in claims:
            if not self.table.is_node_free(claim.resource, Interval(claim.start, claim.end), 1):
                raise RuntimeError('Guarded tour changed before reservation commit')
        try:
            for claim in claims:
                self.table.reserve_node(claim.resource, Interval(claim.start, claim.end), claim.owner)
        except Exception:
            if claims:
                self.table.release_all(claims[0].owner)
            raise
        for claim in claims:
            insort(self.bookings[claim.resource], (claim.start, claim.end, claim.owner))
        for lane_res, group_id, direction, headway_s, start, end, owner in follow_claims:
            insort(self.follow_bookings[lane_res], (start, end, direction, owner, headway_s))
            insort(self.follow_bookings[f'corridor:{group_id}'], (start, end, direction, owner))

    def prune(self, now):
        """Remove only expired claims, including elapsed headway padding."""
        for resource, entries in self.bookings.items():
            self.bookings[resource] = [entry for entry in entries if entry[1] > now]
        for key, entries in self.follow_bookings.items():
            self.follow_bookings[key] = [entry for entry in entries if entry[1] > now]
        self.table.purge_before(ceil(now))

    def restore(self, bookings, follow_bookings=None):
        """Rebuild the selected backend from the same canonical lease records."""
        self.table = self.table_type()
        self.bookings = defaultdict(list, {key: list(values) for key, values in bookings.items()})
        self.follow_bookings = defaultdict(list, {key: list(values) for key, values in (follow_bookings or {}).items()})
        for key, entries in self.bookings.items():
            for a, b, owner in entries:
                self.table.reserve_node(key, Interval(a, b), owner)


def _clearance_units(edge: dict[str, Any], enforce_clearance: bool) -> int:
    """Map B7 compatible_classes onto discrete footprint limits when clearance is enforced."""
    comp = edge.get('compatible_classes')
    if not enforce_clearance or not comp:
        return 3
    comp_set = set(comp)
    if 'Heavy_Bogie_AGV' in comp_set:
        return 3
    if 'Heavy_Wheelset_AGV' in comp_set or 'Medium_Coupler_AGV' in comp_set:
        return 2
    return 1


def _scenario_topology(
    scenario: ScenarioSpec, fleet_size: int, *, traffic_mode: str = 'FOLLOW', enforce_clearance: bool = True,
):
    """Adapt scenario graphs and B7 G3 traffic / parking / clearance contracts to RF-MARS."""
    nodes = {r['id']: Node(r['id'], r['x'], r['y'], 'traffic', 'junction', Capacity(1, 3))
             for r in scenario.nodes}
    wheelset_docks = ('D_TEARDOWN_1', 'D_INSPECTION_0', 'D_PREP_IN', 'D_PRESS_IN', 'D_FINISHING_0', 'D_STORAGE')
    facilities = {
        'railway01': ('D_DISASSEMBLY', 'D_BOGIE', 'D_WHEELSET', 'D_COUPLER', 'D_BRAKE', 'D_ASSEMBLY'),
        **dict.fromkeys(('railway02', 'wheelset_workshop_v2', 'MAP-02 v2'), wheelset_docks),
    }
    fallback_stops = (*_RAILWAY03_DOCKS[:5], _RAILWAY03_DOCKS[0])
    if scenario.scenario_id in {'ring', 'grid', 'hub'}:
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

    groups = scenario.runtime_bundle.get('G3', {})
    follow_paths: dict[str, dict[str, Any]] = {}
    if traffic_mode == 'FOLLOW':
        for group in groups.get('headway_following', ()):
            for path_id in group.get('physical_path_ids', ()):
                follow_paths[path_id] = {
                    'group_id': group['id'],
                    'headway_s': max(1, ceil(float(group.get('headway_s', 3.0)))),
                }

    arcs, paths = [], defaultdict(set)
    follow_meta: dict[str, dict[str, Any]] = {}
    follow_directions: dict[tuple[str, str, str], int] = {}
    corridor_lengths: dict[str, float] = defaultdict(float)
    restricted_edges = 0
    for edge in scenario.edges:
        source, target = edge['source'], edge['target']
        pair = sorted((source, target))
        physical = edge.get('physical_path_id', edge['id'])
        resource = f'lane:{physical}:{pair[0]}:{pair[1]}'
        length = edge.get('s1_m', 0) - edge.get('s0_m', 0)
        if length <= 0:
            a, b = nodes[source], nodes[target]
            length = max(0.1, dist((a.x, a.y), (b.x, b.y)))
        finfo = follow_paths.get(physical)
        cap_slots = 4 if finfo is not None else 1
        max_units = _clearance_units(edge, enforce_clearance)
        restricted_edges += int(max_units < 3)
        arcs.append(Arc(source, target, resource, length, edge.get('v_max_mps', 1),
                        Capacity(cap_slots, 3 * cap_slots), max_vehicle_units=max_units))
        paths[physical].add(resource)
        if finfo is not None:
            direction = 1 if edge.get('forward', True) else -1
            corridor_lengths[finfo['group_id']] += length
            follow_meta[resource] = {
                'group_id': finfo['group_id'],
                'headway_s': finfo['headway_s'],
                'capacity': max(2, min(16, int(max(12.0, length) // 3.0) + 1)),
            }
            follow_directions[(resource, source, target)] = direction
        if edge['two_way']:
            arcs.append(replace(arcs[-1], source=target, target=source))
            if finfo is not None:
                follow_directions[(resource, target, source)] = -1 if edge.get('forward', True) else 1

    locks = defaultdict(dict)
    exclusive_groups = list(groups.get('exclusive_lock', ()))
    if traffic_mode != 'FOLLOW':
        exclusive_groups.extend(groups.get('headway_following', ()))
    for group in exclusive_groups:
        locks[group['id']].update({resource: max(0, ceil(float(group['headway_s'])))
                                  for path in group['physical_path_ids'] for resource in paths[path]})
    if traffic_mode == 'FOLLOW':
        for group in groups.get('headway_following', ()):
            locks.setdefault(group['id'], {resource: max(1, ceil(float(group['headway_s'])))
                                           for path in group['physical_path_ids'] for resource in paths[path]})
    by_lane = defaultdict(list)
    for group_id, resources in locks.items():
        is_follow_only = traffic_mode == 'FOLLOW' and any(
            g['id'] == group_id for g in groups.get('headway_following', ())
        )
        if not is_follow_only:
            for resource, gap in resources.items():
                by_lane[resource].append((f'group:{group_id}', gap))
    for first, second in groups.get('conflict_pairs', ()):
        key = f'conflict:{first}:{second}'
        for resource in locks[first].keys() | locks[second].keys():
            by_lane[resource].append((key, 0))

    # Build distinct-coordinate staging berths anchored to G1 parking bays first, then overflow apron.
    obstacles = scenario.runtime_bundle.get('G1', {}).get('obstacles', ())

    def _in_obstacle(x: float, y: float) -> bool:
        return any(
            ob['bounds']['x_min_m'] < x < ob['bounds']['x_max_m']
            and ob['bounds']['y_min_m'] < y < ob['bounds']['y_max_m']
            for ob in obstacles
        )

    used_xy = {(round(n.x, 3), round(n.y, 3)) for n in nodes.values()}
    park_anchors = sorted(
        nid for nid in nodes
        if ('parking_charging_approach_' in nid or nid.endswith('_PARK') or 'park' in nid.lower())
        and nid not in stops.values()
    )
    if not park_anchors:
        park_anchors = sorted(stops.values())

    authored_bays = [
        b for b in scenario.bays
        if any(tok in str(b.get('id', '')).lower() for tok in ('park', 'charg', 'standby'))
    ]
    berth_specs: list[tuple[str, float, float, str, int]] = []
    for idx, bay in enumerate(authored_bays):
        b = bay['bounds']
        cx = round(0.5 * (float(b['x_min_m']) + float(b['x_max_m'])), 3)
        cy = round(0.5 * (float(b['y_min_m']) + float(b['y_max_m'])), 3)
        while (cx, cy) in used_xy:
            cy = round(cy + 0.5, 3)
        anchor = min(park_anchors, key=lambda nid: dist((nodes[nid].x, nodes[nid].y), (cx, cy)))
        berth_specs.append((f'rf-mars-parking-{idx}', cx, cy, anchor, idx == 0))
        used_xy.add((cx, cy))

    overflow_vehicles = max(0, fleet_size - len(berth_specs))
    overflow_berths = 0
    per_overflow_slots = 1
    if overflow_vehicles > 0:
        overflow_berths = min(overflow_vehicles, max(8, (overflow_vehicles + 3) // 4))
        per_overflow_slots = max(1, ceil(overflow_vehicles / overflow_berths))
        width_m = float(scenario.bounds_m[0] or 180.0)
        for k in range(overflow_berths):
            anchor = park_anchors[k % len(park_anchors)]
            base = nodes[anchor]
            col, row = divmod(k, 8)
            cx = round(min(max(2.0, base.x + (col + 1) * 4.2), max(4.0, width_m - 2.0)), 3)
            cy = round(max(2.0, base.y + (row - 3.5) * 4.2), 3)
            while (cx, cy) in used_xy or _in_obstacle(cx, cy):
                cy = round(cy + 2.1, 3)
                if cy > (scenario.bounds_m[1] or 110.0) - 1.5:
                    cy = 2.0
                    cx = round(cx + 2.1, 3)
            idx = len(authored_bays) + k
            berth_specs.append((f'rf-mars-parking-overflow-{k}', cx, cy, anchor, False))
            used_xy.add((cx, cy))
            overflow_vehicles = max(0, overflow_vehicles)

    # Distribute total capacity across authored + overflow berths so fleet fits without coordinate duplication.
    authored_cap = 1 if overflow_berths > 0 or len(berth_specs) >= fleet_size else max(1, ceil(fleet_size / max(1, len(berth_specs))))
    if authored_bays and overflow_berths == 0 and len(authored_bays) < fleet_size:
        authored_cap = ceil(fleet_size / len(authored_bays))
    homes = []
    for home, cx, cy, anchor, _ in berth_specs:
        is_overflow = 'overflow' in home
        cap = per_overflow_slots if is_overflow else authored_cap
        nodes[home] = Node(home, cx, cy, 'traffic', 'staging', Capacity(cap, 3 * cap))
        lane = f'lane:{home}'
        spur_len = max(1.0, dist((nodes[anchor].x, nodes[anchor].y), (cx, cy)))
        arc = Arc(anchor, home, lane, spur_len, 1.0, Capacity(cap, 3 * cap))
        arcs.extend((arc, replace(arc, source=home, target=anchor)))
        homes.append(home)

    staging_coords = [(nodes[h].x, nodes[h].y) for h in homes]
    parking_audit = dict(
        authored_berths=len(authored_bays),
        overflow_berths=overflow_berths,
        allocated_berths=len(homes),
        requested_fleet=fleet_size,
        overflow_vehicles=max(0, fleet_size - len(authored_bays)),
        adequate_authored_only=fleet_size <= len(authored_bays),
        duplicate_coordinates=len(staging_coords) - len(set(staging_coords)),
    )
    clearance_audit = dict(
        enforce_clearance=enforce_clearance,
        restricted_edges=restricted_edges,
        total_edges=len(scenario.edges),
    )
    topology = Topology(scenario.scenario_id, (Zone('traffic', 'Traffic', 'traffic', ()),),
                        nodes, tuple(arcs), {key: (value,) for key, value in stops.items()}, tuple(homes))
    return topology, {key: tuple(sorted(values)) for key, values in by_lane.items()}, follow_meta, follow_directions, parking_audit, clearance_audit


@dataclass(frozen=True)
class EngineCheckpoint:
    """In-process snapshot of the event frontier, mutable model and reservations."""

    clock: ClockCheckpoint
    model: dict[str, Any]
    bookings: dict
    owner: object
    follow_bookings: dict = None
    policy_audits: dict = None


class RFMarsEngine(Simulator):
    """Run the existing four-branch RF-MARS model on a virtual clock."""

    def __init__(self, topology: str | Topology | ScenarioSpec = 'MAP01_v2',
                 workload: Workload | None = None, config: RunConfig = RunConfig(), *,
                 clock: VirtualClock | None = None, shift_calendar: ShiftCalendar | None = None,
                 reservation_backend: str = 'auto', headway=None, dispatch_policy=None, rolling_policy=None,
                 traffic_mode: str = 'FOLLOW', enforce_clearance: bool = True,
                 couple_wheelset_line: bool = False,
                 on_wheelset_disassembled=None, on_wheelset_outbound_delivered=None,
                 on_wheelset_transport_event=None):
        """Resolve one guarded topology, shift calendar and reservation backend."""
        if config.policy != 'guarded':
            raise ValueError('The unified engine requires guarded execution')
        if reservation_backend not in {'auto', 'native', 'python_fallback'}:
            raise ValueError('Unknown reservation backend')
        if traffic_mode not in {'FOLLOW', 'PATH_LOCK'}:
            raise ValueError('traffic_mode must be FOLLOW or PATH_LOCK')
        native = reservation_backend != 'python_fallback' and is_rust_core_available()
        if reservation_backend == 'native' and not native:
            raise RuntimeError('Rust reservation core is unavailable')
        self.backend = 'native' if native else 'python_fallback'
        self.fallback_reason = (None if native else 'forced by configuration' if reservation_backend ==
                                'python_fallback' else 'Rust reservation core is unavailable')
        self.traffic_mode = traffic_mode
        self.enforce_clearance = enforce_clearance
        self._couple_wheelset_line = couple_wheelset_line
        self._on_wheelset_disassembled = on_wheelset_disassembled
        self._on_wheelset_outbound_delivered = on_wheelset_outbound_delivered
        self._on_wheelset_transport_event = on_wheelset_transport_event
        locks: dict[str, tuple] = {}
        follow_meta: dict[str, dict[str, Any]] = {}
        follow_directions: dict[tuple[str, str, str], int] = {}
        self._parking_audit = dict(
            authored_berths=0, overflow_berths=0, allocated_berths=0, requested_fleet=config.fleet_size,
            overflow_vehicles=0, adequate_authored_only=True, duplicate_coordinates=0,
        )
        self._clearance_audit = dict(enforce_clearance=enforce_clearance, restricted_edges=0, total_edges=0)
        self._scenario_bounds_m = (180.0, 110.0)
        if isinstance(topology, str):
            topology = load_scenario(topology)
        if isinstance(topology, ScenarioSpec):
            self._scenario_bounds_m = tuple(float(v) for v in topology.bounds_m) if all(topology.bounds_m) else (180.0, 110.0)
            if topology.scenario_id in SCENARIOS or topology.scenario_id == 'workshop':
                name = 'MAP01_v2' if topology.scenario_id == 'workshop' else topology.scenario_id
                graph = build_topology(name)
                authored_slots = sum(graph.nodes[n].capacity.slots for n in graph.staging)
                if authored_slots < config.fleet_size:
                    graph = build_topology(name, staging_slots=ceil(config.fleet_size / len(graph.staging)))
                self._parking_audit = dict(
                    authored_berths=len(graph.staging), overflow_berths=0, allocated_berths=len(graph.staging),
                    requested_fleet=config.fleet_size, overflow_vehicles=max(0, config.fleet_size - authored_slots),
                    adequate_authored_only=config.fleet_size <= authored_slots, duplicate_coordinates=0,
                )
                topology = graph
            else:
                topology, locks, follow_meta, follow_directions, self._parking_audit, self._clearance_audit = _scenario_topology(
                    topology, config.fleet_size, traffic_mode=traffic_mode, enforce_clearance=enforce_clearance,
                )
        # Keep non-FOLLOW opposing arcs mutually exclusive; FOLLOW groups already enforce opposing mutex in follow_bookings.
        directions = defaultdict(set)
        for arc in topology.arcs:
            directions[arc.source, arc.target].add(arc.resource)
        for (source, target), forward in sorted(directions.items()):
            reverse = directions.get((target, source))
            if source < target and reverse and forward != reverse:
                for lane in sorted(forward | reverse):
                    if lane not in follow_meta:
                        locks[lane] = (*locks.get(lane, ()), (f'opposing:{source}:{target}', 1))
        self._arc_endpoints = {(arc.resource, arc.source): arc.target for arc in topology.arcs}
        self._follow_meta = follow_meta
        self._follow_directions = follow_directions
        self._headway_corridor_count = len({m['group_id'] for m in follow_meta.values()})
        self._exclusive_lock_count = len({k for entries in locks.values() for k, _ in entries if k.startswith('group:')})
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
        self._follow_active = defaultdict(list)
        self._entry_history = {}
        self.headway_violations = 0
        self.tour_departures = {}
        self.tour_returns = {}
        self._guard_waits_s = []
        self._follow_corridor_entries = 0
        self._peak_follow_concurrency = 0
        self._job_deferrals = {}
        self._coupled_wheelsets = {}
        self._bay_outages = {}
        self.process_intervals = []
        self.event_log = []
        self._event_sequence = 0
        super().__init__(topology, workload, config)
        self.calendar = _GuardedCalendar(
            self.closures, locks, RustReservationTable if native else ReservationTable,
            follow_meta=follow_meta, follow_directions=follow_directions,
        )

    @property
    def provenance(self):
        """Identify the backend that actually checked the reservations."""
        return AlgorithmProvenance(
            'L2', 'rf_mars_guarded_reservations', '1', self.backend,
            self.fallback_reason, seed=self.config.seed,
            equivalence_tier=('NATIVE_RESEARCH_KERNEL' if self.backend == 'native' else 'FAITHFUL_ADAPTED_POLICY'),
            theorem_applicable=True,
            theorem_scope_note='Exact conflict-free spatiotemporal reservation calendar over active G3 resource graph.',
        )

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
        """Capture model callbacks, occupancy, policy audits, and canonical lease data in process."""
        state = {key: value for key, value in vars(self).items() if key not in self._shared_state()}
        audits = {}
        for name in ('_headway', '_dispatch_policy', '_rolling_policy'):
            policy = getattr(self, name, None)
            if hasattr(policy, '_audit'):
                audits[name] = deepcopy(policy._audit)
        return EngineCheckpoint(
            self.clock.checkpoint(), deepcopy(state, {id(self): self}),
            deepcopy(dict(self.calendar.bookings)), self._checkpoint_owner,
            deepcopy(dict(self.calendar.follow_bookings)), audits,
        )

    def restore(self, checkpoint):
        """Restore the model, policy audit telemetry, and logical frontier without switching providers."""
        if checkpoint.owner is not self._checkpoint_owner:
            raise ValueError('Checkpoint belongs to a different engine')
        self.calendar.restore(checkpoint.bookings, checkpoint.follow_bookings)
        vars(self).update(deepcopy(checkpoint.model, {id(self): self}))
        if checkpoint.policy_audits:
            for name, saved in checkpoint.policy_audits.items():
                policy = getattr(self, name, None)
                if hasattr(policy, '_audit'):
                    policy._audit.clear()
                    policy._audit.update(deepcopy(saved))
        self.clock.restore(checkpoint.clock)

    @staticmethod
    def _shared_state():
        return {
            'topology', 'router', 'clock', 'calendar', 'sequence', '_checkpoint_owner',
            '_headway', '_dispatch_policy', '_rolling_policy', '_arc_endpoints', '_follow_meta',
            '_follow_directions', '_on_wheelset_disassembled', '_on_wheelset_outbound_delivered',
            '_on_wheelset_transport_event',
        }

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
        if stage == 'disassembly' and self._couple_wheelset_line and self._on_wheelset_disassembled is not None:
            self._on_wheelset_disassembled(wagon, facility, self.now)

    def complete_coupled_wheelset(self, wagon_id: int, now_s: float):
        """Close WholeLine wheelset execution on RF-MARS and release the return transport leg."""
        if wagon_id not in self._coupled_wheelsets:
            return None
        wagon, facility, start_s = self._coupled_wheelsets.pop(wagon_id)
        self.process_intervals.append((wagon.spec.id, 'wheelset', facility, start_s, now_s))
        self.event_log.append((now_s, 'process_end', wagon.spec.id, 'wheelset', facility))
        wagon.branches['wheelset'].service_end_s = now_s
        assembly_bay = self._wagon_facility('assembly', wagon)
        before = len(self.jobs)
        self._create_job('wheelset', facility, assembly_bay, 'return', wagon)
        self.dirty = True
        return self.jobs[before] if len(self.jobs) > before else None

    def inject_order(self, station: str, *, due_slack_s: int = 600, urgent: bool = False) -> dict[str, Any]:
        """Inject a station delivery order into the live RF-MARS engine."""
        if station not in self.topology.nodes:
            raise ValueError(f'Unknown station node: {station!r}')
        disassembly = self.topology.facilities['disassembly'][0]
        assembly = self.topology.facilities['assembly'][0]
        component = 'brake_valve'
        clicked_role = 'dropoff'
        if station == disassembly:
            pickup = station
            dropoff = self.topology.facilities['brake_valve'][0]
            clicked_role = 'pickup'
        else:
            for branch in BRANCHES:
                if station in self.topology.facilities[branch]:
                    component = branch
                    break
            pickup = disassembly if station != assembly else self.topology.facilities['brake_valve'][0]
            dropoff = station
            if not any(self.router.path(a.vehicle, pickup, dropoff) is not None and a.vehicle.permits(component, PAYLOAD_UNITS[component])
                       for a in self.agents):
                component = 'brake_valve'
                if not any(self.router.path(a.vehicle, pickup, dropoff) is not None for a in self.agents):
                    pickup = assembly if pickup != assembly else disassembly
        before = len(self.jobs)
        self._create_job(component, pickup, dropoff, 'outbound' if not urgent else 'urgent')
        job = self.jobs[before]
        if urgent:
            job.released_s = max(0, int(self.now) - 180)
        job.due_s = int(self.now) + int(due_slack_s)
        self.dirty = True
        self._settle()
        return {
            'task_id': f'U{job.id:04d}' if urgent else f'O{job.id:04d}',
            'job_id': job.id,
            'pickup': pickup,
            'dropoff': dropoff,
            'clicked': station,
            'clicked_role': clicked_role,
            'component': component,
            'step': self.now,
            'due_step': job.due_s,
            'network_nodes': len(self.topology.nodes),
        }

    def inject_urgent(self, pickup: str, dropoff: str, *, due_slack_s: int = 300) -> dict[str, Any]:
        """Inject a point-to-point urgent transport job into the live RF-MARS engine."""
        if pickup not in self.topology.nodes or dropoff not in self.topology.nodes:
            raise ValueError(f'Unknown pickup or dropoff node: {pickup!r} -> {dropoff!r}')
        before = len(self.jobs)
        self._create_job('brake_valve', pickup, dropoff, 'urgent')
        job = self.jobs[before]
        job.released_s = max(0, int(self.now) - 180)
        job.due_s = int(self.now) + int(due_slack_s)
        self.dirty = True
        self._settle()
        return {
            'task_id': f'U{job.id:04d}',
            'job_id': job.id,
            'pickup': pickup,
            'dropoff': dropoff,
            'step': self.now,
            'due_step': job.due_s,
        }

    def _end_bay_outage(self, stage: str, facility: str) -> None:
        key = (stage, facility)
        self._bay_outages.pop(key, None)
        self.facility_busy.discard(key)
        self._start_process(stage, facility)
        self.dirty = True
        self.event_log.append((self.now, 'bay_restored', stage, facility))

    def inject_fault(self, kind: str, *, target: str | None = None, duration_s: float = 300.0) -> dict[str, Any]:
        """Inject a dynamic lane closure or bay outage into the live RF-MARS engine."""
        dur = max(1, ceil(float(duration_s)))
        if kind == 'lane_closure':
            lanes = sorted(r for r in self.topology.resources if r.startswith('lane:') and ':home' not in r and 'rf-mars-parking' not in r)
            res = target if target and target in self.topology.resources else (lanes[0] if lanes else next(iter(self.topology.resources)))
            latest_active = max(
                (end for _, end, *_ in (*self.calendar.bookings.get(res, ()), *self.calendar.follow_bookings.get(res, ()))
                 if end > self.now),
                default=self.now,
            )
            in_use_now = bool(self._active_resources.get(res) or self._follow_active.get(res))
            start = max(int(ceil(self.now)) + (1 if in_use_now else 0), int(ceil(latest_active)) if in_use_now else int(ceil(self.now)))
            end = min(int(self.config.horizon_s), start + dur)
            closure = Closure(res, start, max(start + 1, end), 'corridor_blockage')
            self.closures = (*self.closures, closure)
            self.calendar.closures[res].append((closure.start_s, closure.end_s))
            self._at(closure.start_s, self._closure, closure, 1)
            self._at(closure.end_s, self._closure, closure, -1)
            self.event_log.append((self.now, 'fault_lane_closure', res, closure.start_s, closure.end_s))
            return {'kind': kind, 'resource': res, 'start_s': closure.start_s, 'end_s': closure.end_s}
        if kind == 'bay_outage':
            stage = 'bogie'
            bay = target or self.topology.facilities[stage][0]
            for st_name, bays in self.topology.facilities.items():
                if bay in bays:
                    stage = st_name
                    break
            key = (stage, bay)
            end = min(float(self.config.horizon_s), self.now + dur)
            self._bay_outages[key] = end
            self.facility_busy.add(key)
            self._at(end, self._end_bay_outage, stage, bay)
            self.event_log.append((self.now, 'fault_bay_outage', stage, bay, end))
            return {'kind': kind, 'stage': stage, 'bay': bay, 'start_s': self.now, 'end_s': end}
        raise ValueError(f'Unsupported engine fault kind: {kind!r}')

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
        # Only the oldest aged head job can ever be deferred by DETA; probing other jobs is unused work.
        blocked = set()
        if self.idle:
            head_job = next((job for job in jobs if self.now - job.released_s >= 120), None)
            if head_job is not None:
                best_cid = min(
                    (cid for cid in self.idle if (cid, head_job.id) in costs),
                    key=lambda cid: (costs[cid, head_job.id], cid),
                    default=None,
                )
                if best_cid is not None:
                    steps = self._route(self.agents[best_cid], head_job)
                    if steps is None or self.calendar.plan(
                        steps, self.now, str(head_job.id), start_node=self.agents[best_cid].home
                    )[0] > self.now + 60:
                        blocked.add(head_job.id)
        try:
            requests = self._dispatch_policy.propose(
                self.now, jobs, agents, costs, blocked_jobs=blocked, deferrals=self._job_deferrals,
            )
        except TypeError:
            requests = self._dispatch_policy.propose(self.now, jobs, agents, costs)
        if requests:
            self.calendar.prune(self.now)
        for request in requests:
            self._job_deferrals.pop(request.job_id, None)
            self._assign(self.agents[request.carrier_id], self.pending[request.job_id])

    def _assign(self, agent, job):
        steps = self._route(agent, job)
        owner = str(job.id)
        depart, conflict, claims = self.calendar.plan(steps, self.now, owner, start_node=agent.home)
        primary = TourProposal(tuple(steps), depart, conflict, claims)
        alternate = None
        if depart > self.now and self.config.route_alternatives and conflict and conflict.startswith('lane:'):
            alternative = self._route(agent, job, banned=conflict)
            if alternative and alternative != steps:
                other, other_conflict, alternative_claims = self.calendar.plan(
                    alternative, self.now, owner, start_node=agent.home,
                )
                alternate = TourProposal(tuple(alternative), other, other_conflict, alternative_claims)
        task = TaskSnapshot(owner, job.origin, job.destination, job.released_s, job.due_s, 'pending',
                            pickup_step=job.picked_s, complete_step=job.delivered_s)
        siblings = None
        wagon_rel = job.released_s
        if job.wagon is not None and job.wagon in self.wagons:
            wstate = self.wagons[job.wagon]
            wagon_rel = wstate.spec.release_s
            siblings = {
                b: {'service_start_s': br.service_start_s, 'returned_s': br.returned_s}
                for b, br in wstate.branches.items()
            }
        context = {
            'bookings': self.calendar.bookings,
            'follow_bookings': self.calendar.follow_bookings,
            'corridors': self._follow_meta.keys(),
            'vehicle_footprint': agent.vehicle.footprint,
            'heavy_demand': any(j.component == 'bogie' for j in self.pending.values()),
            'component': job.component,
            'phase': job.phase,
            'wagon': job.wagon,
            'released_s': job.released_s,
            'due_s': job.due_s,
            'wagon_release_s': wagon_rel,
            'sibling_branches': siblings,
            'bg_backlog': sum(1 for j in self.pending.values() if j.wagon is None and j.component == job.component),
            'reverse_queue': sum(1 for j in self.pending.values() if j.component == job.component and j.phase != job.phase),
            'horizon_s': self.config.horizon_s,
        }
        try:
            selected = self._rolling_policy.propose(primary, alternate, task=task, now_s=self.now, context=context)
        except TypeError:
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
        self._guard_waits_s.append(float(max(0.0, depart - self.now)))
        self._at(depart, self._depart, agent)
        self.event_log.append((self.now, 'assigned', job.id, agent.id))
        if (self._couple_wheelset_line and job.component == 'wheelset' and job.wagon is not None
                and self._on_wheelset_transport_event is not None):
            self._on_wheelset_transport_event('assigned', job, agent, self.now)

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
            prev_res = agent.steps[agent.index].resource if agent.index >= 0 else None
            src_id = prev_res.removeprefix('node:') if prev_res and prev_res.startswith('node:') else agent.home
            tgt_id = self._arc_endpoints.get((step.resource, src_id))
            for resource, gap in self.calendar.resources(step.resource):
                cleared, last = self._entry_history.get(resource, (None, None))
                meta = self._follow_meta.get(resource)
                if meta is not None:
                    fentries = self._follow_active.get(resource, ())
                    dir_val = self._follow_directions.get((resource, src_id, tgt_id), 1)
                    active_dirs = frozenset(d for _, d, _ in fentries)
                    last_entry = max((t_in for _, _, t_in in fentries), default=None)
                    opposing_active = any(d != dir_val for _, d, _ in fentries)
                    leased = any(
                        start <= self.now and self.now + step.seconds <= end and owner == str(agent.job.id)
                        for start, end, d, owner, _ in self.calendar.follow_bookings.get(resource, ())
                        if d == dir_val
                    )
                    states.append(ResourceState(
                        resource, occupant=(f'opp:{resource}' if opposing_active else None),
                        cleared_at_s=cleared, last_owner=last, headway_s=gap,
                        reserved=leased and not self.active_closures[step.resource],
                        allow_following=True, direction=dir_val, active_directions=active_dirs,
                        last_entry_s=last_entry,
                    ))
                else:
                    occ = self._active_resources.get(resource)
                    occ_id = next(iter(occ)) if occ else None
                    leased = any(start <= self.now and self.now + step.seconds + gap <= end and owner == str(agent.job.id)
                                 for start, end, owner in self.calendar.bookings[resource])
                    states.append(ResourceState(resource, occ_id, cleared, last,
                                                gap, leased and not self.active_closures[step.resource]))
            planar_state = None
            if step.resource.startswith('lane:') and getattr(self._headway, 'metric_shield', None) is not None:
                if src_id in self.topology.nodes and tgt_id in self.topology.nodes:
                    src_n, tgt_n = self.topology.nodes[src_id], self.topology.nodes[tgt_id]
                    yaw = atan2(tgt_n.y - src_n.y, tgt_n.x - src_n.x)
                    speed = min(agent.vehicle.speed_mps, 1.0)
                    w, h = self._scenario_bounds_m
                    obstacles = []
                    for other in self.agents:
                        if other.id == agent.id:
                            continue
                        ores = other.resource
                        if ores.startswith('node:'):
                            onid = ores.removeprefix('node:')
                            if onid in self.topology.nodes:
                                on = self.topology.nodes[onid]
                                ox, oy = on.x, on.y
                            else:
                                continue
                        elif other.index >= 0 and other.steps:
                            oprev = other.steps[other.index - 1].resource.removeprefix('node:') if other.index > 0 else other.home
                            if oprev in self.topology.nodes:
                                on = self.topology.nodes[oprev]
                                ox, oy = on.x, on.y
                            else:
                                continue
                        else:
                            continue
                        d = dist((src_n.x, src_n.y), (ox, oy))
                        if 1.2 < d <= 25.0:
                            obstacles.append(Circle(ox, oy, 0.0, 0.0, 0.35))
                    planar_state = {
                        'bounds': (-30.0, -30.0, max(320.0, w + 30.0), max(240.0, h + 30.0)),
                        'config': ShieldConfig(0.35, 0.0, 0, 0.1, 0.1, 6, 0.1, 1.8, 1.5, 2.0, 2.0, 0.05, 0.05),
                        'pose': (src_n.x, src_n.y, yaw),
                        'velocity': (0.0, 0.0),
                        'command': (speed, 0.0),
                        'obstacles': tuple(obstacles),
                    }
            if planar_state is not None:
                try:
                    allowed = self._headway.allows(agent.id, self.now, states, planar_state=planar_state)
                except TypeError:
                    allowed = self._headway.allows(agent.id, self.now, states)
            else:
                allowed = self._headway.allows(agent.id, self.now, states)
            if not allowed:
                raise AssertionError(f'Headway gate denied guarded entry to {step.resource}')
            for state in states:
                if state.allow_following:
                    self._follow_active[state.resource].append((agent.id, state.direction, self.now))
                    self._follow_corridor_entries += 1
                    self._peak_follow_concurrency = max(self._peak_follow_concurrency, len(self._follow_active[state.resource]))
                else:
                    self._active_resources.setdefault(state.resource, set()).add(agent.id)
            self.event_log.append((self.now, 'MotionGrant', agent.job.id, agent.id, step.resource))
        super()._begin_step(agent, step)

    def _exit(self, agent):
        if agent.index >= 0 and agent.steps and agent.steps[agent.index].seconds:
            for resource, _ in self.calendar.resources(agent.resource):
                if resource in self._follow_meta:
                    entries = self._follow_active.get(resource, [])
                    idx = next((i for i, (aid, _, _) in enumerate(entries) if aid == agent.id), None)
                    assert idx is not None, f'Missing follow occupancy for {agent.id} on {resource}'
                    entries.pop(idx)
                    if not entries:
                        self._follow_active.pop(resource, None)
                    self._entry_history[resource] = self.now, agent.id
                else:
                    occ = self._active_resources.get(resource)
                    assert occ and agent.id in occ, f'Missing active occupancy for {agent.id} on {resource}'
                    occ.remove(agent.id)
                    if not occ:
                        self._active_resources.pop(resource, None)
                    self._entry_history[resource] = self.now, agent.id
        super()._exit(agent)

    def _finish_step(self, agent, step):
        if step.milestone:
            self.event_log.append((self.now, step.milestone, agent.job.id, agent.id))
            job = agent.job
            if (self._couple_wheelset_line and job.component == 'wheelset' and job.wagon is not None):
                if step.milestone in {'picked', 'delivered'} and self._on_wheelset_transport_event is not None:
                    self._on_wheelset_transport_event(step.milestone, job, agent, self.now)
                if step.milestone == 'delivered' and job.phase == 'outbound':
                    agent.visited.clear()
                    agent.repeated = False
                    job.delivered_s = self.now
                    wagon = self.wagons[job.wagon]
                    branch = wagon.branches['wheelset']
                    branch.outbound_arrival_s = self.now
                    branch.service_start_s = self.now
                    self._coupled_wheelsets[wagon.spec.id] = (wagon, job.destination, self.now)
                    if self._on_wheelset_outbound_delivered is not None:
                        self._on_wheelset_outbound_delivered(wagon, job, agent, self.now)
                    self._guarded_next(agent)
                    return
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
        waits = sorted(self._guard_waits_s)
        if waits:
            p50 = waits[len(waits) // 2]
            p95 = waits[min(len(waits) - 1, int(0.95 * (len(waits) - 1)))]
            wmax = waits[-1]
        else:
            p50 = p95 = wmax = 0.0
        traffic_audit = dict(
            traffic_mode=self.traffic_mode,
            enforce_clearance=self.enforce_clearance,
            guard_wait_s_p50=p50,
            guard_wait_s_p95=p95,
            guard_wait_s_max=wmax,
            guard_delayed_count=self.guard_delayed,
            follow_corridor_entries=self._follow_corridor_entries,
            peak_follow_concurrency=self._peak_follow_concurrency,
            headway_corridor_count=self._headway_corridor_count,
            exclusive_lock_count=self._exclusive_lock_count,
            clearance_audit=dict(self._clearance_audit, stalled_route_count=len(unfinished)),
            parking_capacity_audit=self._parking_audit,
            deta_audit=(
                self._dispatch_policy.audit_summary(now, self.pending.values())
                if hasattr(self._dispatch_policy, 'audit_summary') else None
            ),
            ca_sg_ladp_audit=(
                self._rolling_policy.audit_summary()
                if hasattr(self._rolling_policy, 'audit_summary') else None
            ),
            headway_cbf_audit=(
                self._headway.audit_summary()
                if hasattr(self._headway, 'audit_summary') else None
            ),
        )
        return freeze(dict(
            sim_time_s=now, next_event_s=self.next_event_s, fleet_size=len(self.agents),
            safety=dict(conflicting_occupancy=self.collisions, headway_violations=self.headway_violations),
            liveness=dict(unresolved_internal_deadlocks=len(self.monitor.closed),
                          stalled_routes=unfinished, pending_transports=len(self.pending),
                          active_tours=len(self.agents) - len(self.idle)),
            traffic_audit=traffic_audit,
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
