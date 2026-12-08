"""Evidence-based map maturity, independent of six-graph section names."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from enum import IntEnum
import json
from math import dist, isfinite
from pathlib import Path
import re

from amr_sched.rf_mars.hetero_fleet import CLASSES, PAYLOAD_UNITS
from amr_sched.rf_mars.schema import BRANCHES, STAGES

from .layout_codesign import CODESIGN_LEVELS, _graph_structure
from .models import plain
from .presets import MODEL_PRESETS
from .scenario_loader import ScenarioSpec
from .six_graph_validator import _reachable, validate_scenario

HIL_BOUNDARY = 'HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT'
BLIND_SAFETY_KEYS = ('collisions', 'deadlocks', 'cbf_violations', 'commitment_violations',
                     'capability_violations', 'exclusive_violations')
_SHA256 = re.compile(r'[0-9a-fA-F]{64}')
_PARKING = ('park', 'charg', 'standby', 'staging_buffer')
_WAIT_KINDS = {'parking', 'staging', 'wait_area', 'safe_wait', 'standby'}


class MapMaturityLevel(IntEnum):
    MV0 = 0
    MV1 = 1
    MV2 = 2
    MV3 = 3
    MV4 = 4
    MV5 = 5
    MV6 = 6


@dataclass(frozen=True, slots=True)
class MapMaturityReport:
    scenario_id: str
    level: MapMaturityLevel | None
    connected_components: int
    unreachable_od_pairs: tuple[tuple[str, str], ...]
    blockers_for_next_level: tuple[str, ...]
    authored_parking_slots: int
    physical_feedback: bool
    blind_confirmed: bool
    hardware_boundary: str | None

    def to_dict(self):
        result = plain(self)
        result['level'] = self.level.name if self.level is not None else None
        return result


def edge_length(edge, nodes):
    if 'length_m' in edge:
        return float(edge['length_m'])
    if 's0_m' in edge and 's1_m' in edge:
        return float(edge['s1_m']) - float(edge['s0_m'])
    line = edge.get('centerline_m', edge.get('centerline'))
    if line is not None:
        return sum(dist(a, b) for a, b in zip(line, line[1:]))
    return dist(*((nodes[n]['x'], nodes[n]['y']) for n in (edge['source'], edge['target'])))


def edge_speed(edge):
    # The existing navigation adapter uses 1 m/s for geometry-only exports.
    return float(edge.get('speed_mps', edge.get('v_max_mps', edge.get('speed_limit_mps', 1.0))))


def capacity_slots(record, default=0):
    capacity = record.get('capacity', record.get('agv_capacity', default))
    return capacity.get('slots', default) if isinstance(capacity, Mapping) else capacity


def authored_wait_nodes(spec):
    return tuple(n for n in spec.nodes if n.get('safe_wait') or
                 n.get('kind', n.get('type')) in _WAIT_KINDS or n['id'] == 'D_PARK')


def authored_parking_slots(spec):
    custom_parking = spec.runtime_bundle.get('parking_nodes', ())
    if isinstance(custom_parking, Mapping):
        return sum(custom_parking.values())
    if custom_parking:
        return sum(capacity_slots(row, 1) for row in custom_parking)
    bays = tuple(b for b in spec.bays if 'bounds' in b and any(t in b['id'].lower() for t in _PARKING))
    if bays:
        return sum(capacity_slots(b, 1) for b in bays)
    return sum(capacity_slots(n) for n in authored_wait_nodes(spec)
               if n.get('kind', n.get('type')) in {'staging', 'parking', 'standby'} or n['id'] == 'D_PARK')


def dock_ids(spec):
    nodes = {n['id'] for n in spec.nodes}
    docks = {n['id'] for n in spec.nodes if n.get('kind', n.get('type')) in {'dock', 'service_dock'}}
    docks.update(p['node_id'] for p in spec.runtime_bundle.get('G6', {}).get('points', ()) if p.get('node_id'))
    for station in spec.stations:
        docks.update(station.get('bay_ids', ()))
        if station.get('node_id', station.get('id')) in nodes:
            docks.add(station.get('node_id', station.get('id')))
    return tuple(sorted(docks))


def directed_adjacency(spec, admits=lambda edge: True):
    adjacency = defaultdict(set)
    for e in spec.edges:
        if admits(e):
            adjacency[e['source']].add(e['target'])
            if e.get('two_way') and not e.get('one_way'):
                adjacency[e['target']].add(e['source'])
    return adjacency


def business_routes(spec):
    return (*spec.runtime_bundle.get('material_routes', ()),
            *spec.runtime_bundle.get('G2', {}).get('required_routes', ()),
            *(row for row in spec.lines if row.get('source') and row.get('target')))


def edge_eligible(edge, profile, state, *, side_clearance=0):
    """Apply authored class, load-state and envelope limits conjunctively."""
    cid = profile['id']
    return (all(cid in edge.get(key, (cid,)) for key in ('compatible_classes', f'{state}_compatible_classes'))
            and state in edge.get('load_states', ('empty', 'loaded'))
            and profile.get('footprint', 0) <= edge.get('max_vehicle_units', float('inf'))
            and ('width_m' not in profile or 'width_m' not in edge or
                 profile['width_m'] + 2 * side_clearance <= edge['width_m'] + 1e-8))


def _unreachable(spec, nodes, accepts):
    docks = dock_ids(spec)
    pairs = {(a, b, None) for a in docks for b in docks if a != b}
    pairs.update((r['source'], r['target'], r.get('vehicle_class_id')) for r in business_routes(spec))
    missing = set()
    for vehicle_class in {c for _, _, c in pairs}:
        adjacency = directed_adjacency(spec, lambda e: accepts(e) and (
            vehicle_class is None or edge_eligible(e, {'id': vehicle_class}, 'loaded')))
        reached = {a: _reachable(adjacency, a) for a in {a for a, _, c in pairs if c == vehicle_class}}
        missing.update((a, b) for a, b, c in pairs if c == vehicle_class
                       and (a not in nodes or b not in nodes or b not in reached[a]))
    return tuple(sorted(missing))


def _codesign_level(spec):
    contract = spec.runtime_bundle.get('codesign')
    if not isinstance(contract, Mapping):
        return None
    level = contract.get('level')
    facilities = contract.get('facilities', {})
    if (contract.get('base_scenario_id') == 'railway03_slp' and level in CODESIGN_LEVELS[1:]
            and spec.asset_origin == f'CODESIGN_{level.upper()}' and isinstance(facilities, Mapping)
            and all(facilities.get(stage) in dock_ids(spec) for stage in STAGES)):
        return level
    return None


def _formal_stage_docks(spec):
    docks = {d.lower(): d for d in dock_ids(spec)}
    # Co-design clones retain the canonical G2/G6 business routes alongside
    # the additional dock approaches used by the railway01 dispatch adapter.
    codesign = _codesign_level(spec)
    return {stage: next((docks[key] for key in (options[::-1] if codesign else options) if key in docks), None)
            for stage, options in {
        'disassembly': ('d_disassembly', 'dock_mainline'), 'assembly': ('d_assembly', 'dock_mainline'),
        'bogie': ('d_bogie', 'dock_bogie_sub_line'), 'wheelset': ('d_wheelset', 'dock_wheelset_sub_line'),
        'coupler': ('d_coupler', 'dock_coupler_sub_line'), 'brake_valve': ('d_brake', 'dock_brake_valve_sub_line'),
        'asrs': ('dock_asrs_warehouse', 'd_store'),
    }.items()}


def _fleet_blockers(spec, formal, parking, fleet_size):
    blockers = []
    if not parking and (spec.asset_origin == 'CUSTOM_UPLOAD' or not authored_wait_nodes(spec)):
        blockers.append('Missing authored parking, staging, or safe-wait nodes')
    if fleet_size is not None and parking < fleet_size:
        blockers.append(f'Authored parking provides {parking} slots for {fleet_size} vehicles')
    canonical = formal or (spec.asset_origin == 'CUSTOM_UPLOAD' and 'G2' in spec.runtime_bundle)
    if canonical:
        groups = spec.runtime_bundle.get('G3', {})
        resources = groups.get('resources') or (*groups.get('exclusive_lock', ()), *groups.get('headway_following', ()))
        if not resources or any(r.get('lock_mode') not in {'exclusive_lock', 'headway_following'} for r in resources):
            blockers.append('Missing or invalid authored traffic resource semantics')
        if not spec.runtime_bundle['G2'].get('vehicle_classes') or any(
                not e.get('width_m') or (formal and not e.get('compatible_classes')) for e in spec.edges):
            blockers.append('Missing authored geometric widths or class clearances')
    elif spec.asset_origin == 'CUSTOM_UPLOAD':
        if any(e.get('traffic_rule') not in {'EXCLUSIVE', 'FOLLOW'} for e in spec.edges):
            blockers.append('Missing authored traffic resource capacities and conflict semantics')
        if not spec.runtime_bundle.get('vehicle_profiles') or any(
                not (e.get('width_m') or e.get('clearance_m')) for e in spec.edges):
            blockers.append('Missing authored geometric widths or class clearances')
    else:
        if any(not e.get('resource') or capacity_slots(e) <= 0 for e in spec.edges):
            blockers.append('Missing authored traffic resource capacities and conflict semantics')
        if any(not e.get('max_vehicle_units', 0) > 0 for e in spec.edges):
            blockers.append('Missing authored edge class-clearance limits')
    return blockers


def _tooling_blockers(spec, formal):
    if formal:
        stages = _formal_stage_docks(spec)
        if any(not stages[s] for s in STAGES):
            return ['Missing handoff bindings for one or more required production stages']
        classes = {c['id'] for c in spec.runtime_bundle['G2']['vehicle_classes']}
        # Railway03's nested BOM routes connect wheelsets through the bogie sub-line.
        routes = [r for r in business_routes(spec) if r.get('vehicle_class_id') in classes]
        covered = {endpoint for r in routes for endpoint in (r['source'], r['target'])}
        missing = sorted(s for s in STAGES if stages[s] not in covered)
        blockers = [f'Missing class-qualified business route evidence for {", ".join(missing)}'] if missing else []
        requirements = dict(bogie='Heavy_Bogie_AGV', wheelset='Heavy_Wheelset_AGV',
                            coupler='Medium_Coupler_AGV', brake_valve='Light_Valve_Consumable_AGV')
        for stage, cid in requirements.items():
            # A nested wheelset line is fed from the bogie dock.
            origin = stages['bogie'] if stage == 'wheelset' and any(
                r['source'] == stages['bogie'] and r['target'] == stages[stage] for r in routes
            ) else stages['disassembly']
            dest = origin if origin == stages['bogie'] else stages['assembly']
            adj = directed_adjacency(spec, lambda e: edge_eligible(e, {'id': cid}, 'loaded'))
            if cid not in classes or stages[stage] not in _reachable(adj, origin) or dest not in _reachable(adj, stages[stage]):
                blockers.append(f'{stage} lacks a complete {cid} work cycle between authored docks')
        return blockers
    facilities = {s['id']: s.get('bay_ids', ()) for s in spec.stations}
    if any(not facilities.get(stage) for stage in STAGES):
        return ['Missing authored stage-to-dock bindings']
    blockers = []
    for stage in BRANCHES:
        for source_stage, target_stage in (('disassembly', stage), (stage, 'assembly')):
            pairs = {(a, b) for a in facilities[source_stage] for b in facilities[target_stage]}
            for cls in CLASSES:
                if cls.permits(stage, PAYLOAD_UNITS[stage]):
                    adj = directed_adjacency(spec, lambda e: cls.footprint <= e.get('max_vehicle_units', 0))
                    reached = {a: _reachable(adj, a) for a in facilities[source_stage]}
                    pairs = {(a, b) for a, b in pairs if b not in reached[a]}
            if pairs:
                blockers.append(f'{source_stage} -> {target_stage}: {len(pairs)} OD pairs lack a payload-compatible route')
    return blockers


def require_m2_ext_map(spec, fleet_size):
    report = certify_map_maturity(spec)
    if report.level is None or report.level < MapMaturityLevel.MV5 or report.authored_parking_slots < fleet_size:
        level = report.level.name if report.level is not None else 'unclassified'
        raise ValueError(f'{spec.scenario_id} ({level}): M2-Ext requires MV5 and authored parking for '
                         f'{fleet_size} vehicles ({report.authored_parking_slots} slots available)')
    return report


def _sha256(value):
    return isinstance(value, str) and _SHA256.fullmatch(value) is not None


def _safe_blind_row(safety):
    return (isinstance(safety, Mapping) and set(safety) == set(BLIND_SAFETY_KEYS)
            and all(type(count) is int and count == 0 for count in safety.values()))


def _verified_blind_evidence(spec, evidence):
    if not (isinstance(evidence, Mapping) and evidence.get('scenario_id') == spec.scenario_id
            and _sha256(spec.asset_sha256) and evidence.get('asset_sha256') == spec.asset_sha256
            and evidence.get('schema') == 'amr.v2110.p7.v1' and evidence.get('status') == 'complete'
            and evidence.get('safety_pass') is True and _safe_blind_row(evidence.get('safety'))
            and type(evidence.get('blind_runs')) is int and evidence['blind_runs'] > 0
            and _sha256(evidence.get('spec_sha256'))):
        return False
    if not evidence.get('confirmation_path') or not evidence.get('spec_path'):
        return False
    if any(key in evidence and not _sha256(evidence[key]) for key in ('algo_freeze_sha256', 'row_sha256')):
        return False

    from experiments.v2110_fixed_layout_cross_topo.run_p7_cross_topo_blind_v2110 import file_hash, validate_confirmation

    try:
        spec_path = Path(evidence['spec_path'])
        if file_hash(spec_path) != evidence['spec_sha256']:
            return False
        confirmation = json.loads(Path(evidence['confirmation_path']).read_text(encoding='utf-8'))
        frozen = validate_confirmation(confirmation, spec_path)
        # Built-in map assets are covered by the verified protocol's source
        # manifest. Unseen assets have their own registered content hashes.
        if spec.scenario_id in frozen['unseen_asset_sha256']:
            from experiments.v2110_fixed_layout_cross_topo.run_p2_p3_fleet_sizing_and_ablation import scenario
            if scenario(spec.scenario_id) != spec:
                return False
        else:
            from .scenario_loader import load_scenario
            if load_scenario(spec.scenario_id) != spec:
                return False
        rows = [row for row in confirmation['runs'] if row['case']['scenario_id'] == spec.scenario_id]
        return (len(rows) == evidence['blind_runs'] and all(_safe_blind_row(row['safety']) for row in rows)
                and ('algo_freeze_sha256' not in evidence or
                     frozen['algorithm_freeze_sha256'] == evidence['algo_freeze_sha256'])
                and ('row_sha256' not in evidence or any(row['row_sha256'] == evidence['row_sha256'] for row in rows)))
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        return False


def certify_map_maturity(spec: ScenarioSpec, *, fleet_size: int | None = None,
                         blind_confirmed: bool = False, blind_evidence: Mapping | None = None) -> MapMaturityReport:
    """Advance only through checks supported by the supplied graph and authored evidence."""
    if fleet_size is not None and (type(fleet_size) is not int or fleet_size < 1):
        raise ValueError('fleet_size must be a positive integer')
    nodes = {n['id']: n for n in spec.nodes}
    edges = [e for e in spec.edges if e.get('source') in nodes and e.get('target') in nodes]
    _, _, components = _graph_structure(spec.nodes, edges)
    parking = authored_parking_slots(spec)
    physical = False
    scenario_id = spec.asset_id if _codesign_level(spec) else spec.scenario_id
    formal = all(isinstance(spec.runtime_bundle.get(f'G{i}'), Mapping) for i in range(1, 7))

    invalid_edges = []
    for e in spec.edges:
        try:
            values = edge_length(e, nodes), edge_speed(e)
            valid = all(isfinite(v) and v > 0 for v in values)
        except (KeyError, TypeError, ValueError):
            valid = False
        if not valid:
            invalid_edges.append(e)
    invalid_ids = {id(e) for e in invalid_edges}

    def navigable(edge):
        return id(edge) not in invalid_ids

    missing = _unreachable(spec, nodes, navigable)

    def report(level, blockers=()):
        confirmed = level == MapMaturityLevel.MV6
        return MapMaturityReport(scenario_id, level, components, missing, tuple(blockers), parking,
                                 physical, confirmed, HIL_BOUNDARY if confirmed else None)

    if not nodes or not spec.edges:
        return report(None, ('MV0 requires non-empty nodes and edges',))
    try:
        audit = validate_scenario(spec, fleet_size=fleet_size)
        errors = list(audit.errors)
    except (KeyError, TypeError, ValueError) as exc:
        errors = [f'Malformed scenario metadata ({exc})']
    if len(nodes) != len(spec.nodes) or any(e['source'] == e['target'] for e in edges):
        errors.append('Duplicate node IDs or self-loop edges')
    if formal and ({n['id'] for n in spec.runtime_bundle['G2'].get('nodes', ())} != nodes.keys() or
                   {(e['source'], e['target']) for e in spec.runtime_bundle['G2'].get('edges', ())} !=
                   {(e['source'], e['target']) for e in edges}):
        errors.append('Projected navigation graph differs from the formal G2 graph')
    if errors:
        return report(MapMaturityLevel.MV0, errors)
    adjacency = directed_adjacency(spec, navigable)
    reverse = defaultdict(set)
    for a, targets in adjacency.items():
        for b in targets:
            reverse[b].add(a)
    root = next(iter(nodes))
    blockers = [f'Invalid navigation dimensions on {e.get("id", "unnamed edge")}' for e in invalid_edges]
    if components != 1 or _reachable(adjacency, root) & _reachable(reverse, root) != nodes.keys():
        blockers.append('Navigation graph does not connect every node pair in both directions')
    if missing:
        blockers.append(f'{len(missing)} required directed business or dock OD pairs are unreachable')
    if blockers:
        return report(MapMaturityLevel.MV1, blockers)
    if blockers := _fleet_blockers(spec, formal, parking, fleet_size):
        return report(MapMaturityLevel.MV2, blockers)
    if blockers := _tooling_blockers(spec, formal):
        return report(MapMaturityLevel.MV3, blockers)
    if not formal:
        return report(MapMaturityLevel.MV4, ('Missing authored formal six-graph runtime bundle',))
    g1, g2 = (spec.runtime_bundle[key] for key in ('G1', 'G2'))
    if not g1.get('obstacles') or not g1.get('clearance_each_side_m', 0) > 0:
        return report(MapMaturityLevel.MV4, ('Missing physical obstacle or side-clearance geometry',))
    zones = {z['id'] for z in g1.get('zones', ())}
    sublines = {f'{s}_sub_line' for s in BRANCHES}
    if not sublines | {'asrs_warehouse'} <= zones or not _formal_stage_docks(spec)['asrs']:
        return report(MapMaturityLevel.MV4, ('Missing authored four-subline and ASRS geometry bindings',))
    # M2-Ext uses the authored metric geometry for its physical-feedback runtime.
    physical = (bool(g2.get('required_routes')) and MODEL_PRESETS['M2-Ext']['physical_feedback'] is True
                and spec.runtime_bundle.get('physical_feedback') is not False)
    if not physical:
        return report(MapMaturityLevel.MV4, ('Missing physical-feedback route evidence',))
    if not _verified_blind_evidence(spec, blind_evidence):
        return report(MapMaturityLevel.MV5, ('Independent blind confirmation has not been supplied',))
    return report(MapMaturityLevel.MV6)
