"""Inspect custom layouts, persist accepted uploads, and compare simulated A-to-B routes."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, replace
from enum import Enum
from hashlib import sha256
from itertools import combinations
import json
from math import ceil, dist, floor, isfinite, sqrt
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile, gettempdir
from threading import RLock

from amr_sched.rf_mars.schema import STAGES

from .map_maturity import MapMaturityLevel, certify_map_maturity
from .models import plain
from .scenario_loader import ScenarioSpec, list_scenarios
from .six_graph_validator import validate_runtime_bundle


class CustomMapTier(str, Enum):
    NAVIGATION_MAP = 'NAVIGATION_MAP'
    FLEET_MAP = 'FLEET_MAP'
    PRODUCTION_MAP = 'PRODUCTION_MAP'

    @property
    def maturity(self) -> str:
        return _MATURITY[self]


_NAV, _FLEET, _PRODUCTION = CustomMapTier
_MATURITY = {_NAV: 'MV2', _FLEET: 'MV3', _PRODUCTION: 'MV5'}
_SECTIONS = tuple(f'G{i}' for i in range(1, 7))
_ROOT = Path(__file__).resolve().parents[2]
_RESERVED_FILES = re.compile(r'con|prn|aux|nul|com[0-9]|lpt[0-9]')


@dataclass(frozen=True)
class CustomMapInspection:
    accepted: bool
    tier: CustomMapTier | None
    declared_tier: CustomMapTier | None
    missing_for_fleet: list[str]
    missing_for_production: list[str]
    unreachable_od_pairs: list[tuple[str, str]]
    validation_errors: list[str]
    spec: ScenarioSpec | None = None
    map_id: str | None = None
    assessed_maturity: MapMaturityLevel | None = None

    @property
    def maturity(self) -> str | None:
        return self.assessed_maturity.name if self.assessed_maturity is not None else None

    @property
    def highest_supported_tier(self) -> CustomMapTier | None:
        return self.tier

    def to_dict(self) -> dict:
        return dict(accepted=self.accepted, tier=self.tier, declared_tier=self.declared_tier,
                    maturity=self.maturity, map_id=self.map_id,
                    scenario_id=self.spec.scenario_id if self.spec else None,
                    missing_for_fleet=list(self.missing_for_fleet),
                    missing_for_production=list(self.missing_for_production),
                    unreachable_od_pairs=[list(pair) for pair in self.unreachable_od_pairs],
                    validation_errors=list(self.validation_errors))


def _number(value, *, positive=False) -> bool:
    try:
        return (type(value) in (int, float) and isfinite(value)
                and (not positive or value > 0))
    except OverflowError:
        return False


def _identity(value) -> bool:
    return isinstance(value, str) and bool(value.strip()) and value == value.strip()


def _sequence(value) -> bool:
    return isinstance(value, (list, tuple))


def _xy(value) -> bool:
    return _sequence(value) and len(value) == 2 and all(_number(item) for item in value)


def _section(bundle, key):
    section = bundle.get(key)
    return section if isinstance(section, Mapping) else {}


def _records(value):
    if _sequence(value):
        return [row for row in value if isinstance(row, Mapping)]
    return []


def _indexed_records(value, name, errors):
    if not _sequence(value):
        errors.append(f'{name}: expected an array')
        return {}
    result = {}
    for index, row in enumerate(value):
        key = row.get('id', row.get('edge_id') if name == 'edges' else None) if isinstance(row, Mapping) else None
        if not _identity(key) or key in result:
            errors.append(f'{name}[{index}].id: missing, invalid, or duplicate ID')
        else:
            result[key] = dict(row, id=key)
    return result


def _edge_length(edge, nodes):
    if 'length_m' in edge:
        return edge['length_m']
    if 's0_m' in edge or 's1_m' in edge:
        start, end = edge.get('s0_m'), edge.get('s1_m')
        return end - start if _number(start) and _number(end) else None
    source, target = (nodes[edge[key]] for key in ('source', 'target'))
    return dist((source['x'], source['y']), (target['x'], target['y']))


def _navigation(graph, errors):
    nodes = _indexed_records(graph.get('nodes'), 'nodes', errors)
    edges = _indexed_records(graph.get('edges'), 'edges', errors)
    if not nodes:
        errors.append('nodes: at least one node is required')
    if not edges:
        errors.append('edges: at least one edge is required')
    for key, node in nodes.items():
        xy = node.get('xy_m', (node.get('x'), node.get('y')))
        if not _xy(xy):
            errors.append(f'nodes[{key}].x/y: expected finite metre coordinates')
        else:
            node.update(x=xy[0], y=xy[1])
    if errors:
        return nodes, edges
    arc_directions, path_endpoints = set(), {}
    for key, edge in edges.items():
        source, target = edge.get('source'), edge.get('target')
        if not all(_identity(node) and node in nodes for node in (source, target)) or source == target:
            errors.append(f'edges[{key}].source/target: expected distinct existing node IDs')
            continue
        length = _edge_length(edge, nodes)
        if not _number(length, positive=True):
            errors.append(f'edges[{key}].length_m: expected a positive length or distinct coordinates')
        else:
            edge['length_m'] = length
        for field in ('speed_mps', 'v_max_mps'):
            if field in edge and not _number(edge[field], positive=True):
                errors.append(f'edges[{key}].{field}: expected a finite positive speed')
        if 'two_way' in edge and type(edge['two_way']) is not bool:
            errors.append(f'edges[{key}].two_way: expected a boolean')
        for field in ('centerline', 'centerline_m'):
            if field in edge:
                line = edge[field]
                if not _sequence(line) or len(line) < 2 or not all(_xy(point) for point in line):
                    errors.append(f'edges[{key}].{field}: expected at least two finite XY points')
                elif any(dist(point, (nodes[node]['x'], nodes[node]['y'])) > 1e-6
                         for point, node in ((line[0], source), (line[-1], target))):
                    errors.append(f'edges[{key}].{field}: does not meet the directed source/target coordinates')
        if 'physical_path_id' in edge and not _identity(edge['physical_path_id']):
            errors.append(f'edges[{key}].physical_path_id: expected a nonempty ID')
        physical = edge.get('physical_path_id', key)
        if _identity(physical):
            endpoints = frozenset((source, target))
            if path_endpoints.setdefault(physical, endpoints) != endpoints:
                errors.append(f'edges[{key}].physical_path_id: must identify one lane between the same endpoints')
            for a, b in ((source, target), (target, source)) if edge.get('two_way') else ((source, target),):
                arc = (physical, a, b)
                if arc in arc_directions:
                    errors.append(f'edges[{key}]: duplicate directed arc on physical path {physical}')
                arc_directions.add(arc)
        if 'compatible_classes' in edge:
            classes = edge['compatible_classes']
            if not _sequence(classes) or not all(_identity(item) for item in classes):
                errors.append(f'edges[{key}].compatible_classes: expected an array of class IDs')
    return nodes, edges


def _od_failures(nodes, edges, requested, errors):
    adjacency = defaultdict(set)
    for edge in edges.values():
        source, target = edge['source'], edge['target']
        adjacency[source].add(target)
        if edge.get('two_way'):
            adjacency[target].add(source)
    if requested is None:
        pairs = ((a, b) for a in sorted(nodes) for b in sorted(nodes) if a != b)
    elif _sequence(requested):
        pairs = []
        for index, pair in enumerate(requested):
            if isinstance(pair, Mapping):
                pair = (pair.get('source'), pair.get('target'))
            if not _sequence(pair) or len(pair) != 2 or not all(_identity(n) and n in nodes for n in pair):
                errors.append(f'od_pairs[{index}]: expected two existing node IDs')
            else:
                pairs.append(tuple(pair))
    else:
        errors.append('od_pairs: expected an array')
        return []
    reached = {}
    for source in nodes:
        seen, pending = {source}, [source]
        while pending:
            neighbors = adjacency[pending.pop()] - seen
            seen.update(neighbors)
            pending.extend(neighbors)
        reached[source] = seen
    return sorted({(a, b) for a, b in pairs if b not in reached[a]})


def _physical_id(edge):
    return edge.get('physical_path_id', edge['id'])


def _edge_width(edge):
    geometry = edge.get('geometry')
    geometric_width = geometry.get('clearance_m') if isinstance(geometry, Mapping) else None
    return edge.get('width_m', edge.get('clearance_m', geometric_width))


def _profile_width(profile):
    return profile.get('width_m', 2 * profile['radius_m'] if _number(profile.get('radius_m'), positive=True) else None)


def _profile_speed(profile):
    return profile.get('speed_mps', profile.get('v_max_mps', profile.get('max_speed_mps')))


def _profiles(data, g2):
    return (data['vehicle_profiles'] if 'vehicle_profiles' in data else
            g2.get('vehicle_classes'))


def _parking(data, nodes):
    """Return only explicitly identified graph berths and their capacities."""
    result = {}
    for key in ('parking_nodes', 'safe_wait_nodes'):
        rows = data.get(key, ())
        if isinstance(rows, Mapping):
            rows = [{'node_id': node, 'capacity': value} for node, value in rows.items()]
        for row in _records(rows):
            node = row.get('node_id', row.get('id'))
            capacity = row.get('capacity')
            if _identity(node) and node in nodes and type(capacity) is int and capacity > 0:
                # One location can be listed for both uses. Use its tighter bound.
                result[node] = min(capacity, result.get(node, capacity))
    return result


def _resident_berths(data, nodes):
    berths = _parking({'parking_nodes': data.get('parking_nodes')}, nodes)
    for key, node in nodes.items():
        if node.get('node_kind', node.get('kind', node.get('type'))) in {'parking', 'staging', 'standby'}:
            capacity = node.get('capacity', 1)
            if isinstance(capacity, Mapping):
                capacity = capacity.get('slots', 0)
            if type(capacity) is int and capacity > 0:
                berths.setdefault(key, capacity)
    return berths


def _traffic_resources(g3):
    groups = g3.get('resources')
    if not groups:
        groups = [*_records(g3.get('headway_following')), *_records(g3.get('exclusive_lock'))]
    return _records(groups)


def _valid_resource(group, paths):
    members = group.get('physical_path_ids')
    mode = group.get('lock_mode')
    gap = group.get('headway_s', 0)
    return (_identity(group.get('id')) and _sequence(members) and bool(members)
            and all(_identity(path) and path in paths for path in members)
            and mode in ('headway_following', 'exclusive_lock')
            and type(group.get('capacity', 1)) is int and group.get('capacity', 1) > 0
            and _number(gap, positive=mode == 'headway_following') and gap >= 0)


def _conflict_members(data, edges, nodes):
    """Resolve lightweight locks from edge IDs or all lanes at an authored junction."""
    raw = data.get('conflict_locks', data.get('junction_locks'))
    locks, errors = {}, []
    if raw is None:
        return locks, errors
    for key, row in _indexed_records(raw, 'conflict_locks', errors).items():
        edge_ids = row.get('edge_ids', ())
        node = row.get('node_id')
        if not _sequence(edge_ids) or not all(_identity(e) and e in edges for e in edge_ids):
            errors.append(f'conflict_locks[{key}].edge_ids: expected existing edge IDs')
            continue
        if node is not None and (not _identity(node) or node not in nodes):
            errors.append(f'conflict_locks[{key}].node_id: expected an existing node ID')
            continue
        members = {_physical_id(edges[e]) for e in edge_ids}
        members.update(_physical_id(e) for e in edges.values() if node in (e['source'], e['target']))
        if not members:
            errors.append(f'conflict_locks[{key}]: expected at least one member lane')
        else:
            locks[key] = members
    return locks, errors


def _centerline(edge, nodes):
    line = edge.get('centerline_m', edge.get('centerline'))
    if line is not None:
        return tuple(tuple(point) for point in line)
    return tuple((nodes[key]['x'], nodes[key]['y']) for key in (edge['source'], edge['target']))


def _segments_intersect(a, b, c, d):
    def side(p, q, r):
        value = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return (value > 1e-9) - (value < -1e-9)

    if any(max(min(a[i], b[i]), min(c[i], d[i])) > min(max(a[i], b[i]), max(c[i], d[i]))
           for i in (0, 1)):
        return False
    return side(a, b, c) * side(a, b, d) <= 0 and side(c, d, a) * side(c, d, b) <= 0


def _unprotected_intersections(nodes, edges, locks, *, adjacent=False):
    protected = {frozenset((a, b)) for group in locks.values() for a, b in combinations(group, 2)}
    corridors = {}
    for edge in edges.values():
        corridors.setdefault(_physical_id(edge), []).append(edge)
    for (left_id, left), (right_id, right) in combinations(corridors.items(), 2):
        if frozenset((left_id, right_id)) in protected:
            continue
        for a in left:
            for b in right:
                if not adjacent and {a['source'], a['target']} & {b['source'], b['target']}:
                    continue
                line_a, line_b = _centerline(a, nodes), _centerline(b, nodes)
                for p, q in zip(line_a, line_a[1:]):
                    for r, s in zip(line_b, line_b[1:]):
                        if _segments_intersect(p, q, r, s):
                            return left_id, right_id
    return None


def _contradictory_traffic_paths(edges, groups):
    modes = defaultdict(set)
    aliases = {'exclusive_lock': 'EXCLUSIVE', 'headway_following': 'FOLLOW'}
    for edge in edges:
        for key in ('traffic_rule', 'traffic_mode', 'lock_mode', 'mode'):
            value = edge.get(key)
            if isinstance(value, str):
                modes[_physical_id(edge)].add(aliases.get(value, value))
    # G3 exclusive groups may legitimately protect junctions shared by authored
    # FOLLOW lanes. Only compare explicit lane rules against a FOLLOW projection.
    for group in groups:
        if group.get('lock_mode') == 'headway_following' and _sequence(group.get('physical_path_ids')):
            for path in group['physical_path_ids']:
                if isinstance(path, str):
                    modes[path].add('FOLLOW')
    return sorted(path for path, values in modes.items() if {'EXCLUSIVE', 'FOLLOW'} <= values)


def _fleet_requirements(data, bundle, nodes, edges):
    g1, g2, g3 = (_section(bundle, key) for key in ('G1', 'G2', 'G3'))
    canonical = 'G2' in bundle
    missing, errors = [], []
    paths = {_physical_id(edge) for edge in edges.values()}
    groups = _traffic_resources(g3)
    errors.extend(f'{path}: contradictory EXCLUSIVE and FOLLOW rules on a shared physical path'
                  for path in _contradictory_traffic_paths(edges.values(), groups))
    for field in ('resources', 'headway_following', 'exclusive_lock'):
        if field in g3 and (not _sequence(g3[field]) or len(_records(g3[field])) != len(g3[field])):
            errors.append(f'G3.{field}: expected an array of resource objects')
    coverage = {path for group in groups if _valid_resource(group, paths) for path in group['physical_path_ids']}
    for key, edge in edges.items():
        if not _number(_edge_width(edge), positive=True):
            missing.append(f'edges[{key}].width_m')
        if canonical:
            if _physical_id(edge) not in coverage:
                missing.append(f'edges[{key}].traffic_rule')
        else:
            mode = edge.get('traffic_rule')
            if mode not in ('FOLLOW', 'EXCLUSIVE'):
                missing.append(f'edges[{key}].traffic_rule')
                if 'traffic_rule' in edge:
                    errors.append(f'edges[{key}].traffic_rule: expected FOLLOW or EXCLUSIVE')
            elif mode == 'FOLLOW':
                if not _number(edge.get('headway_s'), positive=True):
                    missing.append(f'edges[{key}].headway_s')
                    errors.append(f'edges[{key}].headway_s: FOLLOW requires a finite positive headway')
                if type(edge.get('capacity', 1)) is not int or edge.get('capacity', 1) < 1:
                    errors.append(f'edges[{key}].capacity: expected a positive integer')
            if 'two_way' not in edge:
                missing.append(f'edges[{key}].two_way')

    raw_profiles = _profiles(data, g2)
    profiles = _indexed_records(raw_profiles, 'vehicle_profiles', errors) if raw_profiles is not None else {}
    if not profiles:
        missing.append('vehicle_profiles')
    for key, profile in profiles.items():
        if not _number(_profile_width(profile), positive=True):
            missing.append(f'vehicle_profiles[{key}].width_m/radius_m')
        if not _number(_profile_speed(profile), positive=True):
            missing.append(f'vehicle_profiles[{key}].speed_mps')
        if 'a_max_mps2' in profile and not _number(profile['a_max_mps2'], positive=True):
            errors.append(f'vehicle_profiles[{key}].a_max_mps2: expected a finite positive acceleration')

    side_clearance = g1.get('clearance_each_side_m', 0)
    if not _number(side_clearance) or side_clearance < 0:
        errors.append('G1.clearance_each_side_m: expected a finite nonnegative clearance')
    else:
        for key, edge in edges.items():
            width = _edge_width(edge)
            compat = edge.get('compatible_classes')
            if profiles and compat is not None and (not compat or not set(compat) <= profiles.keys()):
                errors.append(f'edges[{key}].compatible_classes: expected existing vehicle profile IDs')
            fitting = [cid for cid, row in profiles.items() if _number(_profile_width(row), positive=True)
                       and _number(width, positive=True) and width + 1e-8 >= _profile_width(row) + 2 * side_clearance]
            if _number(width, positive=True) and profiles and (
                    (compat is None and not fitting) or (compat is not None and not set(compat) <= set(fitting))):
                errors.append(f'edges[{key}].width_m: does not clear declared vehicle profiles')
            if width is not None and not _number(width, positive=True):
                errors.append(f'edges[{key}].width_m: expected a finite positive width or clearance')

    # The canonical format uses named, individually drawn G1 parking berths.
    # Their capacities count individual bays and do not create navigation nodes.
    bays = [row for row in _records(g1.get('bays')) if _identity(row.get('id'))
            and any(token in row['id'].lower() for token in ('park', 'standby', 'charging'))]
    centers = {_bay_center(row) for row in bays}
    authored_bays = bool(bays) and None not in centers and len(centers) == len(bays)
    parking = set(_resident_berths(data, nodes))
    if authored_bays:
        parking.update(key for key in nodes if key.startswith('parking_charging_approach_'))
    outgoing, incoming = defaultdict(set), defaultdict(set)
    for e in edges.values():
        a, b = e['source'], e['target']
        outgoing[a].add(b)
        incoming[b].add(a)
        if e.get('two_way') and not e.get('one_way'):
            outgoing[b].add(a)
            incoming[a].add(b)
    if not any((outgoing[n] - {n}) and (incoming[n] - {n}) for n in parking):
        missing.append('parking_nodes (reachable authored parking/staging berth)')
    for field in ('parking_nodes', 'safe_wait_nodes'):
        if field in data:
            rows = data[field]
            if isinstance(rows, Mapping):
                rows = [{'node_id': n, 'capacity': v} for n, v in rows.items()]
            if not _sequence(rows) or any(not isinstance(row, Mapping)
                    or not _identity(row.get('node_id', row.get('id')))
                    or row.get('node_id', row.get('id')) not in nodes
                    or type(row.get('capacity')) is not int or row['capacity'] <= 0 for row in rows):
                errors.append(f'{field}: expected existing node IDs with positive integer capacities')

    locks, lock_errors = _conflict_members(data, edges, nodes)
    errors.extend(lock_errors)
    if canonical:
        follow_paths = [path for group in groups if _valid_resource(group, paths)
                        and group['lock_mode'] == 'headway_following' for path in group['physical_path_ids']]
        if len(set(follow_paths)) != len(follow_paths):
            errors.append('G3: a physical path cannot belong to multiple FOLLOW resources')
        ids = {group['id'] for group in groups if _valid_resource(group, paths)}
        pairs = g3.get('conflict_pairs', ())
        if len(ids) != len(groups) or not _sequence(pairs) or any(
                not _sequence(pair) or len(pair) != 2 or pair[0] == pair[1]
                or not all(_identity(key) and key in ids for key in pair) for pair in pairs):
            errors.append('G3: invalid traffic resources or conflict pairs')
        members = {group['id']: set(group['physical_path_ids']) for group in groups if _valid_resource(group, paths)}
        locks.update({('exclusive', group['id']): members[group['id']] for group in groups
                      if _valid_resource(group, paths) and group['lock_mode'] == 'exclusive_lock'})
        locks.update({('pair', a, b): members[a] | members[b] for a, b in pairs}
                     if not any(error.startswith('G3: invalid') for error in errors) else {})
    if _unprotected_intersections(nodes, edges, locks, adjacent=not canonical):
        missing.append('conflict_locks')
    return missing, errors, profiles


def _bay_center(row):
    bounds = row.get('bounds')
    if not isinstance(bounds, Mapping):
        return None
    values = [bounds.get(key) for key in ('x_min_m', 'x_max_m', 'y_min_m', 'y_max_m')]
    if all(_number(value) for value in values):
        x0, x1, y0, y1 = values
        if x0 < x1 and y0 < y1:
            return (x0 / 2 + x1 / 2, y0 / 2 + y1 / 2)
    return None


def _stage_docks(data, bundle, nodes):
    process = _section(bundle, 'G4')
    if 'stage_map' in data or 'stage_map' in process:
        explicit = data.get('stage_map', process.get('stage_map'))
        # A declared map may use site-specific stage names.
        return ({key: (value,) if isinstance(value, str) else value for key, value in explicit.items()}
                if isinstance(explicit, Mapping) else {})
    stations = _records(data.get('stations', data.get('docks')))
    declared = defaultdict(list)
    for station in stations:
        stage = station.get('stage', station.get('id'))
        if _identity(stage):
            declared[stage].append(station.get('node_id', station.get('dock_id', station.get('id'))))
    if declared:
        return declared
    # Canonical G4 station IDs and G6 handoff nodes name the shared mainline
    # dock and the dedicated sub-lines. Require evidence of both.
    station_ids = {row['id'] for row in _records(_section(bundle, 'G4').get('stations')) if _identity(row.get('id'))}
    handoffs = {row['node_id'] for row in _records(_section(bundle, 'G6').get('points'))
                if _identity(row.get('node_id'))}
    canonical = {
        'disassembly': ('mainline_teardown', 'dock_mainline', 'D_DISASSEMBLY'),
        'bogie': ('bogie_disassembly', 'dock_bogie_sub_line', 'D_BOGIE'),
        'wheelset': ('wheelset_identify_open', 'dock_wheelset_sub_line', 'D_WHEELSET'),
        'coupler': ('coupler_inspect_overhaul', 'dock_coupler_sub_line', 'D_COUPLER'),
        'brake_valve': ('valve_overhaul_test', 'dock_brake_valve_sub_line', 'D_BRAKE'),
        'assembly': ('mainline_assembly', 'dock_mainline', 'D_ASSEMBLY'),
    }
    return {stage: tuple(dock for dock in docks if dock in handoffs and dock in nodes)
            for stage, (station, *docks) in canonical.items() if station in station_ids}


def _production_requirements(data, bundle, nodes, edges, profiles, scenario_id):
    missing, errors = [], []
    stage_docks = _stage_docks(data, bundle, nodes)
    explicit = data.get('stage_map', _section(bundle, 'G4').get('stage_map'))
    required_stages = explicit if isinstance(explicit, Mapping) and explicit else STAGES
    for stage in required_stages:
        docks = stage_docks.get(stage)
        if not _identity(stage) or not _sequence(docks) or not docks or not all(
                _identity(dock) and dock in nodes for dock in docks):
            missing.append(f'stations[{stage}]')
    if len(profiles) < 2 or not edges or any(not edge.get('compatible_classes') or
             not set(edge['compatible_classes']) <= profiles.keys() for edge in edges.values()):
        missing.append('heterogeneous_vehicle_compatibility')
    g4, g5 = (_section(bundle, key) for key in ('G4', 'G5'))
    if not g4.get('operations') or not _sequence(g4.get('precedence')):
        missing.append('process_dag')
    else:
        operations = _indexed_records(g4['operations'], 'G4.operations', errors)
        for key, row in operations.items():
            if not _number(row.get('duration_s')) or row['duration_s'] < 0:
                errors.append(f'G4.operations[{key}].duration_s: expected a finite nonnegative duration')
    if not g5.get('bom'):
        missing.append('bom')
    elif not _sequence(g5['bom']) or any(
            not isinstance(row, Mapping) or not _identity(row.get('item_id'))
            or not _identity(row.get('operation_id')) or not _number(row.get('quantity'), positive=True)
            for row in g5['bom']):
        errors.append('G5.bom: expected operation-linked material items with positive quantities')
    elif g4.get('operations') and _sequence(g4.get('precedence')):
        items = _indexed_records(g5.get('items'), 'G5.items', errors)
        if any(row['operation_id'] not in operations or row['item_id'] not in items for row in g5['bom']):
            errors.append('G5.bom: references an unknown item or process operation')
    if not all(isinstance(bundle.get(key), Mapping) for key in _SECTIONS):
        missing.append('runtime_bundle.G1-G6')
    else:
        try:
            audit = validate_runtime_bundle(bundle, scenario_id=scenario_id)
            errors.extend(audit.errors)
            if not audit.valid and not audit.errors:
                errors.append('runtime_bundle: six-graph validator rejected the bundle')
        except (TypeError, ValueError, KeyError, AttributeError, OverflowError) as exc:
            errors.append(f'runtime_bundle: malformed six-graph data ({exc})')
    return missing, errors, stage_docks


def _compile_spec(data, bundle, nodes, edges, scenario_id, digest, stage_docks):
    xs, ys = zip(*((row['x'], row['y']) for row in nodes.values()))
    g1, g4 = (_section(bundle, key) for key in ('G1', 'G4'))
    geometry = g1.get('bounds')
    bounds = (max(xs) - min(xs), max(ys) - min(ys))
    if _bay_center({'bounds': geometry}) is not None:
        bounds = (geometry['x_max_m'] - geometry['x_min_m'], geometry['y_max_m'] - geometry['y_min_m'])
    stations = _records(data.get('stations', data.get('docks'))) or _records(g4.get('stations'))
    metadata = dict(bundle)
    for key in ('vehicle_profiles', 'parking_nodes', 'safe_wait_nodes', 'conflict_locks', 'junction_locks'):
        if key in data:
            metadata[key] = data[key]
    if (od_pairs := data.get('od_pairs', data.get('required_od_pairs'))) is not None:
        metadata['od_pairs'] = [(pair['source'], pair['target']) if isinstance(pair, Mapping) else tuple(pair)
                                for pair in od_pairs]
    stage_map = {key: tuple(docks) for key, docks in stage_docks.items() if _identity(key) and _sequence(docks)
                 and docks and all(_identity(dock) and dock in nodes for dock in docks)}
    if stage_map:
        metadata['stage_map'] = stage_map
    areas = _records(data.get('areas'))
    for row in _records(g1.get('obstacles')):
        if _bay_center(row) is not None:
            box = row['bounds']
            x0, x1, y0, y1 = (box[key] for key in ('x_min_m', 'x_max_m', 'y_min_m', 'y_max_m'))
            areas.append(dict(id=row.get('id'), kind='obstacle', polygon=((x0, y0), (x1, y0), (x1, y1), (x0, y1))))
    return ScenarioSpec(scenario_id=scenario_id, asset_sha256=digest, asset_origin='CUSTOM_UPLOAD',
                        bounds_m=bounds, nodes=tuple(nodes.values()), edges=tuple(edges.values()),
                        stations=tuple(stations), bays=tuple(_records(g1.get('bays', data.get('bays')))),
                        lines=tuple(_records(bundle.get('material_routes', data.get('lines')))),
                        areas=tuple(areas), runtime_bundle=metadata)


def inspect_custom_map(payload: dict, *, declared_tier: str | None = None) -> CustomMapInspection:
    """Validate a lightweight map or a canonical G1-G6 bundle and report its earned tier.

    Field paths address records by ID. An upload can declare a tier in the JSON
    or in the call. A rejected upload never returns a ScenarioSpec.
    """
    errors = []
    if not isinstance(payload, Mapping):
        return CustomMapInspection(False, None, None, [], [], [], ['payload: expected a JSON object'])
    try:
        data = plain(payload)
        digest = sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode('utf-8')).hexdigest()
    except (TypeError, ValueError, OverflowError, RecursionError) as exc:
        return CustomMapInspection(False, None, None, [], [], [], [f'payload: invalid JSON ({exc})'])
    request = declared_tier if declared_tier is not None else data.get('declared_tier')
    try:
        declared = CustomMapTier(request) if request is not None else None
    except (ValueError, TypeError):
        declared = None
        errors.append(f'declared_tier: unsupported tier {request!r}')
    bundle = data.get('runtime_bundle', data if any(key in data for key in _SECTIONS) else {})
    if not isinstance(bundle, Mapping):
        errors.append('runtime_bundle: expected an object')
        bundle = {}
    scenario_id = data.get('scenario_id', bundle.get('scenario_id'))
    if not _identity(scenario_id):
        errors.append('scenario_id: expected a nonempty string')
    navigation_errors = []
    graph = _section(bundle, 'G2') if 'G2' in bundle else data
    nodes, edges = _navigation(graph, navigation_errors)
    if navigation_errors:
        return CustomMapInspection(False, None, declared, [], [], [], errors + navigation_errors)
    unreachable = _od_failures(nodes, edges, data.get('od_pairs', data.get('required_od_pairs')), errors)
    fleet_missing, fleet_errors, profiles = _fleet_requirements(data, bundle, nodes, edges)
    prod_missing, prod_errors, docks = _production_requirements(data, bundle, nodes, edges, profiles, scenario_id)
    prod_missing = [*fleet_missing, *prod_missing]
    errors.extend(fleet_errors)
    tier = _NAV
    if not fleet_missing and not fleet_errors and not (unreachable and ('od_pairs' in data or 'required_od_pairs' in data)):
        tier = _FLEET
        if not prod_missing and not prod_errors:
            tier = _PRODUCTION
    spec = _compile_spec(data, bundle, nodes, edges, scenario_id, digest, docks) if not errors else None
    maturity = certify_map_maturity(spec) if spec is not None else None
    if maturity is not None:
        unreachable = sorted(set(unreachable) | set(maturity.unreachable_od_pairs))
        level = maturity.level
        if tier != _NAV and (level is None or level < MapMaturityLevel.MV3):
            tier = _NAV
            fleet_missing = [*fleet_missing, *maturity.blockers_for_next_level]
            prod_missing = [*prod_missing, *maturity.blockers_for_next_level]
        elif tier == _PRODUCTION and level < MapMaturityLevel.MV5:
            tier = _FLEET
            prod_missing = [*prod_missing, *maturity.blockers_for_next_level]
    if declared and tuple(CustomMapTier).index(declared) > tuple(CustomMapTier).index(tier):
        missing = prod_missing if declared == _PRODUCTION else fleet_missing
        errors.extend(f'{declared.value} requires {field}' for field in missing)
        errors.extend(fleet_errors)
        if declared == _PRODUCTION:
            errors.extend(prod_errors)
        if unreachable and ('od_pairs' in data or 'required_od_pairs' in data):
            errors.extend(f'required OD pair unreachable: {a} -> {b}' for a, b in unreachable)
    diagnostics = list(dict.fromkeys([*errors, *fleet_errors, *prod_errors]))
    return CustomMapInspection(not errors, tier, declared, fleet_missing, prod_missing, unreachable, diagnostics,
                               spec if not errors else None, assessed_maturity=maturity.level if maturity else None)


def _slug(value):
    if not _identity(value) or any(ch in value for ch in '/\\:') or '..' in value:
        raise ValueError('scenario_id must be a name without path components')
    slug = re.sub(r'[^a-z0-9]+', '-', value.lower()).strip('-')
    if not slug or len(slug) > 100 or _RESERVED_FILES.fullmatch(slug):
        raise ValueError('scenario_id must produce a usable custom map slug')
    return slug


class CustomMapRegistry:
    """Thread-safe disk registry with atomic file replacement and no stale in-memory index."""

    _lock = RLock()

    def __init__(self, directory: str | Path | None = None):
        configured = (directory if directory is not None
                      else os.environ.get('AMR_CUSTOM_MAPS_DIR') or os.environ.get('AMR_CUSTOM_MAP_DIR'))
        self.directory = Path(configured if configured is not None else Path(gettempdir()) / 'amr-custom-maps').resolve()
        self._check_directory()

    def _check_directory(self):
        if self.directory.resolve().is_relative_to((_ROOT / 'scenes').resolve()):
            raise ValueError('Custom map storage cannot be inside scenes')

    def _path(self, map_id):
        if not isinstance(map_id, str) or not map_id.startswith('custom:'):
            raise ValueError('Expected a custom:<slug> map ID')
        slug = map_id.removeprefix('custom:')
        if _slug(slug) != slug:
            raise ValueError('Expected a sanitized custom map ID')
        self._check_directory()
        path = self.directory / f'{slug}.json'
        if path.is_symlink() or path.resolve().parent != self.directory:
            raise ValueError('Custom map record must be a regular registry file')
        return path

    def register(self, payload, *, declared_tier=None, overwrite=False) -> CustomMapInspection:
        """Save a detached upload. Tier rejections return structured diagnostics."""
        try:
            snapshot = plain(payload)
        except RecursionError:
            return inspect_custom_map(payload, declared_tier=declared_tier)
        inspection = inspect_custom_map(snapshot, declared_tier=declared_tier)
        if not inspection.accepted:
            return inspection
        slug = _slug(inspection.spec.scenario_id)
        if slug in {_slug(value) for value in list_scenarios()}:
            raise ValueError(f'Custom map ID collides with a built-in scenario: {slug}')
        map_id = f'custom:{slug}'
        with self._lock:
            path = self._path(map_id)
            if path.exists() and not overwrite:
                raise ValueError(f'Custom map already registered: {map_id}')
            self.directory.mkdir(parents=True, exist_ok=True)
            temp = None
            try:
                with NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.directory, delete=False) as stream:
                    temp = Path(stream.name)
                    json.dump(dict(payload=snapshot, declared_tier=inspection.declared_tier),
                              stream, ensure_ascii=False, allow_nan=False)
                    stream.flush()
                    os.fsync(stream.fileno())
                temp.replace(path)
            finally:
                if temp is not None:
                    temp.unlink(missing_ok=True)
        return self._registered(inspection, map_id)

    @staticmethod
    def _registered(inspection, map_id):
        return replace(inspection, map_id=map_id,
                       spec=replace(inspection.spec, scenario_id=map_id, asset_id=map_id))

    def get(self, map_id: str) -> CustomMapInspection:
        with self._lock:
            try:
                record = json.loads(self._path(map_id).read_text(encoding='utf-8'))
            except FileNotFoundError:
                raise KeyError(map_id) from None
            inspection = inspect_custom_map(record['payload'], declared_tier=record['declared_tier'])
            if not inspection.accepted or f'custom:{_slug(inspection.spec.scenario_id)}' != map_id:
                raise ValueError(f'Invalid persisted custom map: {map_id}')
            return self._registered(inspection, map_id)

    def get_spec(self, map_id: str) -> ScenarioSpec:
        return self.get(map_id).spec

    def list_maps(self) -> list[CustomMapInspection]:
        with self._lock:
            self._check_directory()
            return [self.get(f'custom:{path.stem}') for path in sorted(self.directory.glob('*.json'))]

    def delete(self, map_id: str) -> bool:
        with self._lock:
            try:
                self._path(map_id).unlink()
            except FileNotFoundError:
                return False
            return True

    @staticmethod
    def get_sample_templates() -> dict[str, dict]:
        """Return fresh upload payloads for the map-picker examples."""
        nodes = [dict(id=key, x=x, y=y) for key, x, y in (
            ('A', 0, 0), ('J', 4, 0), ('B', 8, 0), ('D', 4, 5), ('P', 0, -3))]
        edges = [dict(id=key, source=a, target=b, speed_mps=1) for key, a, b in (
            ('approach', 'A', 'J'), ('shared', 'J', 'B'), ('detour_in', 'A', 'D'),
            ('detour_out', 'D', 'B'), ('parking_spur', 'P', 'A'))]
        nav = dict(scenario_id='sample_navigation_bay', declared_tier=_NAV.value,
                   nodes=[dict(node) for node in nodes], edges=[dict(edge) for edge in edges], od_pairs=[['A', 'B']])
        fleet = dict(scenario_id='sample_fleet_depot', declared_tier=_FLEET.value,
                     nodes=nodes, edges=[dict(edge, width_m=2.0, traffic_rule='EXCLUSIVE', two_way=True) for edge in edges],
                     vehicle_profiles=[dict(id='standard', radius_m=.35, speed_mps=1.0)],
                     parking_nodes=[dict(node_id='P', capacity=1)],
                     safe_wait_nodes=[dict(node_id=node, capacity=1) for node in ('A', 'J', 'D')],
                     conflict_locks=[dict(id='entry', node_id='A'), dict(id='merge', node_id='B'),
                                     dict(id='junction', node_id='J'), dict(id='detour', node_id='D')])
        return {row['scenario_id']: row for row in (nav, fleet)}

# A standalone navigation graph has no required production stages. Provide the
# structural interface consumed by RoadRouter and the G3 trajectory verifier
# without routing via the factory topology builder (which creates overflow berths).
@dataclass
class _ABTopology:
    nodes: dict
    arcs: tuple
    outgoing: dict
    facilities: dict
    staging: tuple


@dataclass(frozen=True)
class _ABVehicle:
    speed: float
    acceleration: float | None
    footprint: int = 1
    dock_s: int = 1

    def travel_s(self, arc):
        speed = min(self.speed, arc.speed_limit_mps)
        duration = arc.length_m / speed
        if self.acceleration is not None:
            ramp = speed * speed / self.acceleration
            duration = (2 * sqrt(arc.length_m / self.acceleration) if arc.length_m <= ramp
                        else duration + speed / self.acceleration)
        if not isfinite(duration):
            raise ValueError('A->B motion duration is not finite')
        return max(1, ceil(duration))


def _profile_for_comparison(bundle, requested):
    raw = _profiles(bundle, _section(bundle, 'G2'))
    errors = []
    profiles = _indexed_records(raw, 'vehicle_profiles', errors) if raw is not None else {}
    if errors or any(not _number(_profile_speed(row), positive=True) or
                     not _number(_profile_width(row), positive=True) for row in profiles.values()):
        raise ValueError('Invalid authored vehicle profiles')
    if requested in profiles:
        return requested, profiles[requested]
    if requested == 'standard':
        if profiles:
            # The selector's default means the narrowest authored vehicle if
            # there is no profile named standard; it never bypasses eligibility.
            key = min(profiles, key=lambda ident: (_profile_width(profiles[ident]), ident))
            return key, profiles[key]
        return requested, None
    if profiles:
        raise ValueError(f'Unknown vehicle class: {requested}')
    return requested, None


def _ab_graph(spec, vehicle_class, goal, blocked):
    from amr_sched.rf_mars.schema import Arc, Capacity, Node
    from amr_sched.rf_mars.traffic import RoadRouter

    bundle = spec.runtime_bundle
    by_node = {row['id']: row for row in spec.nodes}
    by_edge = {row['id']: row for row in spec.edges}
    selected, profile = _profile_for_comparison(bundle, vehicle_class)
    acceleration = profile.get('a_max_mps2') if profile else None
    if acceleration is not None and not _number(acceleration, positive=True):
        raise ValueError('Invalid vehicle acceleration limit')
    vehicle = _ABVehicle(_profile_speed(profile) if profile else 1.0, acceleration)
    wait_nodes = _parking(bundle, by_node)
    park_only = _resident_berths(bundle, by_node) if spec.asset_origin == 'CUSTOM_UPLOAD' else {}
    wait_nodes.update(park_only)
    facilities = {stage: docks for stage, docks in _stage_docks(bundle, bundle, by_node).items()
                  if _sequence(docks) and all(_identity(dock) and dock in by_node for dock in docks)}
    handoffs = {p['node_id'] for p in _records(_section(bundle, 'G6').get('points'))
                if _identity(p.get('node_id')) and p['node_id'] in by_node}
    docks = handoffs | {dock for locations in facilities.values() for dock in locations}
    nodes = {}
    for key, row in by_node.items():
        kind = row.get('node_kind', row.get('kind', row.get('type')))
        if key in wait_nodes:
            kind = 'safe_haven'
        elif key in docks or (spec.asset_origin != 'CUSTOM_UPLOAD' and kind == 'service_dock'):
            kind = 'dock'
        elif spec.asset_origin == 'CUSTOM_UPLOAD' or kind not in ('parking', 'buffer', 'staging', 'safe_haven', 'dock'):
            kind = 'junction'
        slots = wait_nodes.get(key, 1)
        nodes[key] = Node(key, row['x'], row['y'], 'map', kind, Capacity(slots, slots))

    physical_edges = defaultdict(list)
    for edge in spec.edges:
        physical_edges[_physical_id(edge)].append(edge)
    if blocked - (by_edge.keys() | physical_edges.keys()):
        raise ValueError(f'Unknown blocked edge or physical path: {sorted(blocked - (by_edge.keys() | physical_edges.keys()))}')
    groups = _traffic_resources(_section(bundle, 'G3'))
    contradictions = _contradictory_traffic_paths(spec.edges, groups)
    if contradictions:
        raise ValueError(f'Contradictory EXCLUSIVE and FOLLOW rules on shared paths: {contradictions}')
    follow = {}
    locks = defaultdict(list)
    reverse_index = defaultdict(set)
    for group in groups:
        if not _valid_resource(group, physical_edges):
            raise ValueError('Invalid authored G3 resource')
        for physical in group['physical_path_ids']:
            if group['lock_mode'] == 'headway_following':
                if physical in follow:
                    raise ValueError(f'Overlapping FOLLOW groups for {physical}')
                follow[physical] = group['id'], ceil(group['headway_s']), group.get('capacity', 1)
            else:
                locks[physical].append((f"conflict:group:{group['id']}", ceil(group.get('headway_s', 0))))
            reverse_index[group['id']].add(physical)
    for a, b in _section(bundle, 'G3').get('conflict_pairs', ()):
        for physical in sorted(reverse_index[a] | reverse_index[b]):
            locks[physical].append((f'conflict:pair:{json.dumps(sorted((a, b)))}', 0))
    junctions, lock_errors = _conflict_members(bundle, by_edge, by_node)
    if lock_errors:
        raise ValueError('; '.join(lock_errors))
    for key, members in junctions.items():
        for physical in members:
            locks[physical].append((f'conflict:junction:{key}', 0))

    all_arcs, active, arc_edges, by_id = [], [], {}, defaultdict(list)
    lane_locks, follow_meta, directions = {}, {}, {}
    clearance = _section(bundle, 'G1').get('clearance_each_side_m', 0)
    for key, edge in sorted(by_edge.items()):
        source, target = edge['source'], edge['target']
        p = _physical_id(edge)
        ends = sorted((source, target))
        lane = 'lane:' + json.dumps((p, *ends), separators=(',', ':'), ensure_ascii=False)
        opposite = ((source, target), (target, source)) if edge.get('two_way') else ((source, target),)
        follow_rule = follow.get(p)
        if follow_rule is None and edge.get('traffic_rule') == 'FOLLOW':
            if not _number(edge.get('headway_s'), positive=True):
                raise ValueError(f'Invalid headway for {key}')
            follow_rule = p, ceil(edge['headway_s']), edge.get('capacity', 1)
        slots = follow_rule[2] if follow_rule else 1
        if type(slots) is not int or slots < 1:
            raise ValueError(f'Invalid traffic capacity for {key}')
        if follow_rule:
            group, headway, _ = follow_rule
            follow_meta[lane] = dict(group_id=group, headway_s=headway, capacity=slots, max_units=slots)
        lane_locks[lane] = tuple(locks[p])
        if edge.get('physical_path_id') is None and _identity(edge.get('resource')):
            # Legacy RF-MARS specs provide a directed resource label rather than
            # a physical path ID. Opposite directions share its base resource.
            base = edge['resource'].removesuffix(':forward').removesuffix(':reverse')
            lane_locks[lane] += ((f'conflict:legacy:{base}:{json.dumps(ends)}', 0),)
        width = _edge_width(edge)
        allowed = edge.get('compatible_classes')
        eligible = (allowed is None or selected in allowed) and (
            not profile or width is None or (_number(width, positive=True)
                and width + 1e-8 >= _profile_width(profile) + 2 * clearance))
        speed = edge.get('speed_mps', edge.get('v_max_mps', edge.get('speed_limit_mps', vehicle.speed)))
        for index, (a, b) in enumerate(opposite):
            arc_key = (a, b, lane)
            if arc_key in arc_edges:
                raise ValueError(f'Ambiguous parallel arcs sharing the same physical path: {key}')
            arc = Arc(a, b, lane, _edge_length(edge, by_node), speed, Capacity(slots, slots))
            arc_edges[arc_key] = edge
            all_arcs.append(arc)
            by_id[key].append(arc)
            if follow_rule:
                direction = (1 if edge['forward'] else -1) if 'forward' in edge else (1 if source == ends[0] else -1)
                directions[lane, a, b] = direction * (-1 if index else 1)
            if eligible and key not in blocked and p not in blocked and (b not in park_only or b == goal):
                active.append(arc)
    outgoing = {key: [] for key in nodes}
    for arc in active:
        outgoing[arc.source].append(arc)
    topology = _ABTopology(nodes, tuple(active), outgoing, facilities, tuple(sorted(park_only)))
    return (RoadRouter(topology), selected, vehicle, arc_edges, by_id, physical_edges, all_arcs,
            lane_locks, follow_meta, directions)


def _background_calendar(rows, nodes, by_id, physical_edges, all_arcs, locks, follow, directions):
    from amr_sched.reservation import ReservationTable
    from amr_sched.rf_mars.schema import node_resource
    from amr_sched.rf_mars.traffic import Step

    from .rf_mars_engine import _Claim, _GuardedCalendar

    calendar = _GuardedCalendar((), locks, ReservationTable, follow, directions)
    if rows is None:
        return calendar, 0
    if not _sequence(rows):
        raise ValueError('background_reservations must be an array')
    valid_resources = ({arc.resource for arc in all_arcs} | {node_resource(node) for node in nodes}
                       | {key for values in locks.values() for key, _ in values}
                       | {f"corridor:{row['group_id']}" for row in follow.values()})
    intervals = []
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise ValueError(f'background_reservations[{index}]: expected an object')
        a, b = row.get('start_s'), row.get('end_s')
        if not _number(a) or not _number(b) or not 0 <= a < b:
            raise ValueError(f'background_reservations[{index}]: expected 0 <= start_s < end_s')
        selectors = [key for key in ('edge_id', 'physical_path_id', 'node_id', 'resource') if key in row]
        if len(selectors) != 1 or not _identity(row[selectors[0]]):
            raise ValueError(f'background_reservations[{index}]: select one edge_id, physical_path_id, node_id or resource')
        intervals.append((floor(a), ceil(b), index, selectors[0], row))
    for start, end, index, selector, row in sorted(intervals):
        key = row[selector]
        owner = f'background:{index}'
        arcs = []
        if selector == 'edge_id':
            if key not in by_id:
                raise ValueError(f'Unknown background edge: {key}')
            arcs = by_id[key]
        elif selector == 'physical_path_id':
            if key not in physical_edges:
                raise ValueError(f'Unknown background physical path: {key}')
            arcs = [arc for edge in physical_edges[key] for arc in by_id[edge['id']]]
        elif selector == 'resource' and key.startswith('lane:'):
            arcs = [arc for arc in all_arcs if arc.resource == key]
        elif selector == 'node_id':
            key = node_resource(key)
        if arcs:
            if 'source' in row or 'target' in row:
                arcs = [arc for arc in arcs if (row.get('source'), row.get('target')) == (arc.source, arc.target)]
            elif selector == 'edge_id':
                arcs = arcs[:1]  # the authored direction, unless explicitly reversed
            if len(arcs) != 1:
                raise ValueError(f'Background traversal {index} needs a unique source and target')
            arc = arcs[0]
            steps = (Step(arc.resource, end - start), Step(node_resource(arc.target), 0, 'home'))
            _, _, claims = calendar.plan(steps, start, owner, start_node=arc.source,
                                         latest_departure=start, footprint=1)
            if claims is None:
                raise ValueError(f'Background traversal {index} conflicts with another reservation')
        else:
            if key not in valid_resources or 'source' in row or 'target' in row:
                raise ValueError(f'Unknown or invalid background resource: {key}')
            if key.startswith('corridor:'):
                # A corridor-wide outage is a closure, not a directed vehicle traversal.
                group = key.removeprefix('corridor:')
                if any(a < end and start < b for a, b, *_ in calendar.follow_bookings[key]):
                    raise ValueError(f'Background corridor closure {index} conflicts with a reservation')
                calendar.closures[key].append((start, end))
                for lane, meta in follow.items():
                    if meta['group_id'] == group:
                        calendar.closures[lane].append((start, end))
                continue
            claims = ((_Claim(key, start, end, owner),), ())
        try:
            calendar.commit(claims)
        except RuntimeError as exc:
            raise ValueError(f'Overlapping background reservation {index}') from exc
    end = max((end for _, end, *_ in intervals), default=0)
    padded = max((b for leases in calendar.bookings.values() for _, b, *_ in leases), default=0)
    return calendar, max(end + 1, padded)


def _ab_result(mode, router, nodes, arc_edges, calendar, start, goal, steps, depart, vehicle, price, reason):
    from amr_sched.rf_mars.schema import node_resource
    from amr_sched.rf_mars.traffic import Step

    from .spatiotemporal_planner import WAIT, TrajectoryRejected, verify_guarded_trajectory

    result = dict(planner=mode, feasible=False, route_nodes=[], route_edges=[], polyline_xy=[],
                  distance_m=None, travel_time_s=None, wait_time_s=None, total_time_s=None,
                  g3_verified=False, timeline_steps=[], congestion_cost_s=None, reason=reason)
    if steps is None:
        return result
    try:
        verify_guarded_trajectory(calendar, router.topology, steps, depart=depart, ready=0, owner='ab',
                                  start_node=start, end_node=goal, vehicle=vehicle, planned_epoch=calendar.epoch,
                                  router=router)
        if depart:
            # Delayed T0 admission also needs an exclusive, conflict-free origin interval.
            at, _, hold = calendar.plan((Step(node_resource(start), depart, WAIT),), 0, 'ab', start_node=start,
                                        latest_departure=0, footprint=vehicle.footprint)
            if at or hold is None:
                raise TrajectoryRejected('origin occupied during departure delay')
    except TrajectoryRejected as exc:
        result['reason'] = str(exc)
        return result

    route = [start]
    edges, timeline = [], []
    xy = [(nodes[start]['x'], nodes[start]['y'])]
    travel = wait = distance = toll = 0
    now = depart
    if depart:
        timeline.append(dict(kind='wait', node_id=start, resource=node_resource(start), start_s=0, end_s=depart))
        wait = depart
    for i, step in enumerate(steps):
        record = dict(resource=step.resource, start_s=now, end_s=now + step.seconds)
        if step.resource.startswith('lane:'):
            source, target = route[-1], steps[i + 1].resource.removeprefix('node:')
            edge = arc_edges[source, target, step.resource]
            line = _centerline(edge, nodes)
            if source != edge['source']:
                line = line[::-1]
            if xy[-1] != line[0]:
                xy.append(line[0])
            xy.extend(line[1:])
            endpoint = (nodes[target]['x'], nodes[target]['y'])
            if xy[-1] != endpoint:
                xy.append(endpoint)
            route.append(target)
            edges.append(edge['id'])
            record.update(kind='travel', edge_id=edge['id'], source=source, target=target)
            travel += step.seconds
            distance += _edge_length(edge, nodes)
            toll += price(step.resource, now) if price else 0
        else:
            record.update(kind='wait' if step.milestone == WAIT else 'node_transition', node_id=route[-1])
            if step.milestone == WAIT:
                wait += step.seconds
                toll += sum(price(step.resource, t) for t in range(now, now + step.seconds)) if price else 0
        timeline.append(record)
        now += step.seconds
    return dict(result, feasible=True, route_nodes=route, route_edges=edges,
                polyline_xy=[list(point) for point in xy], distance_m=distance, travel_time_s=travel,
                wait_time_s=wait, total_time_s=now, g3_verified=True, timeline_steps=timeline,
                congestion_cost_s=round(toll, 6), reason=None)


def custom_capacity_view(spec):
    """Translate authored custom parking, speed, width and junction locks to analyzer fields."""
    bundle = spec.to_dict()['runtime_bundle']
    profiles = bundle.get('vehicle_profiles', bundle.get('G2', {}).get('vehicle_classes', []))
    normalized_profiles = [dict(row, speed_mps=row.get('speed_mps', row.get('v_max_mps', row.get('max_speed_mps'))),
                                width_m=row['width_m'] if 'width_m' in row else 2 * row['radius_m']) for row in profiles]
    router, _, _, arc_edges, _, _, arcs, locks, _, _ = _ab_graph(spec, 'standard', None, set())
    homes = set(router.topology.staging)
    by_edge = {(arc_edges[a.source, a.target, a.resource]['id']): a.resource for a in arcs}
    edges = []
    for edge in spec.to_dict()['edges']:
        raw_locks = locks[by_edge[edge['id']]]
        # Authored G3 groups are already read by the analyzer; only add lightweight junction locks.
        edge['conflict_locks'] = [key for key, _ in raw_locks if key.startswith('conflict:junction:')]
        if 'clearance_m' in edge and 'width_m' not in edge:
            edge['width_m'] = edge['clearance_m']
        if 'speed_mps' in edge:
            edge['v_max_mps'] = edge['speed_mps']
        if edge.get('traffic_rule') == 'FOLLOW':
            edge['traffic_mode'] = 'FOLLOW'
        edges.append(edge)
    nodes = tuple(dict(n, kind='parking', capacity=router.topology.nodes[n['id']].capacity.slots)
                  if n['id'] in homes else n for n in spec.nodes)
    return replace(spec, nodes=nodes, edges=tuple(edges)), normalized_profiles or None


def compare_ab_planners(spec: ScenarioSpec, start_node: str, goal_node: str, *, vehicle_class: str = 'standard',
                        planners: tuple[str, ...] = ('T0_contiguous', 'T3_ea_cpsipp', 'T6_sgm_memir'),
                        background_reservations: list[dict] | None = None,
                        blocked_edges: list[str] | None = None) -> dict:
    """Compare proposals against the same fresh, read-only G3 traffic snapshot.

    Background rows use half-open ``start_s``/``end_s`` intervals and one of
    ``edge_id``, ``physical_path_id``, ``node_id`` or ``resource``. Edge rows
    represent an authored-direction traversal unless ``source`` and ``target``
    are supplied. ``blocked_edges`` accepts edge IDs or physical path IDs.
    Travel time counts lane motion; total time also counts explicit node
    transitions. T6 uses SGM tolls on this one leg, not MEMIR berth selection.
    """
    from amr_sched.rf_mars.schema import node_resource
    from amr_sched.rf_mars.traffic import Step

    from .physical_closed_loop import VALIDATION_TIER
    from .sgm_memir_traffic import SGMMemirTrafficController
    from .spatiotemporal_planner import (T0, T3, T6, UnifiedEACPSIPPPlanner, path_steps, safe_wait)

    nodes = {row['id']: row for row in spec.nodes}
    for endpoint, key in (('start_node', start_node), ('goal_node', goal_node)):
        if not _identity(key) or key not in nodes:
            raise ValueError(f'Unknown {endpoint}: {key!r}')
    if not _identity(vehicle_class):
        raise ValueError('vehicle_class must be a nonempty ID')
    if not _sequence(planners) or not planners or any(mode not in (T0, T3, T6) for mode in planners):
        raise ValueError('planners must select T0_contiguous, T3_ea_cpsipp or T6_sgm_memir')
    if blocked_edges is not None and (not _sequence(blocked_edges) or not all(_identity(e) for e in blocked_edges)):
        raise ValueError('blocked_edges must be an array of IDs')
    (router, resolved, vehicle, arc_edges, by_id, physical, all_arcs, locks, follow, directions) = _ab_graph(
        spec, vehicle_class, goal_node, set(blocked_edges or ()))
    calendar, last_reservation = _background_calendar(background_reservations, nodes, by_id, physical,
                                                      all_arcs, locks, follow, directions)
    path = router.path(vehicle, start_node, goal_node)
    origin = Step(node_resource(start_node), 1)
    _, _, origin_claims = calendar.plan((origin,), 0, 'ab', start_node=start_node, latest_departure=0,
                                        footprint=vehicle.footprint)
    output = dict(scenario_id=spec.scenario_id, start_node=start_node, goal_node=goal_node,
                  vehicle_class=vehicle_class, resolved_vehicle_class=resolved, reachable=path is not None,
                  simulation_only=True, actuation_enabled=False, validation_tier=VALIDATION_TIER,
                  g3_verification_scope='authored_resources_and_simulated_reservations', results=[])
    sipp = UnifiedEACPSIPPPlanner(router, native=False, max_expansions=6000)
    final = Step(node_resource(goal_node), 1, 'delivered')
    for mode in planners:
        price, chosen, depart = None, None, 0
        reason = 'no eligible route' if path is None else 'no conflict-free trajectory found within the planner bounds'
        if path is not None and origin_claims is None:
            reason = 'origin occupied at the start of the comparison'
        elif path is not None:
            contiguous = path_steps(router, vehicle, path, final) if path else (final,)
            limit = last_reservation + sum(step.seconds for step in contiguous) + 60
            if mode == T0 or not path:
                at, _, leases = calendar.plan(contiguous, 0, 'ab', start_node=start_node, footprint=vehicle.footprint,
                                              latest_departure=limit if path and safe_wait(router.topology, start_node) else 0,
                                              preserve_legacy_fifo=True)
                if leases is not None:
                    chosen, depart = contiguous, at
            else:
                if mode == T6:
                    guidance = SGMMemirTrafficController(router)
                    price = lambda resource, at: guidance.directional_toll(calendar, resource, at)
                chosen = sipp.plan_leg(calendar, vehicle, start_node, final, 0, limit, 'ab', price=price)
        output['results'].append(_ab_result(mode, router, nodes, arc_edges, calendar, start_node,
                                            goal_node, chosen, depart, vehicle, price, reason))
    return output
