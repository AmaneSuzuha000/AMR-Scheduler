"""Layered change control for fixed-facility traffic and layout experiments."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields, is_dataclass
from enum import Enum
from hashlib import sha256
import json
from math import isfinite

from .map_maturity import directed_adjacency, dock_ids, edge_speed
from .scenario_loader import ScenarioSpec
from .six_graph_validator import _reachable, validate_scenario


class OptimizationAuthority(str, Enum):
    A0_FIXED_STRICT = 'A0_FIXED_STRICT'
    A1_FIXED_TRAFFIC_ORG = 'A1_FIXED_TRAFFIC_ORG'
    A2_LAYOUT_CODESIGN = 'A2_LAYOUT_CODESIGN'


_PHYSICAL = {'x', 'y', 'xy_m', 'centerline', 'centerline_m', 'length_m', 'width_m', 's0_m', 's1_m',
             'physical_path_id', 'aisle_id', 'bounds', 'polygon', 'geometry', 'footprint_m',
             'turning_radius_m', 'coordinates', 'coordinate_m', 'parking_footprint', 'wall', 'exclusion'}
_EDGE_TRAFFIC = {
    'id', 'edge_id', 'source', 'target', 'forward', 'two_way', 'one_way', 'direction', 'traffic_mode',
    'mode', 'lock_mode', 'resource', 'resources', 'capacity', 'lane_count', 'headway_s', 'min_lock_clear_s',
    'speed_limit_mps', 'v_max_mps', 'a_max_mps2', 'compatible_classes', 'max_vehicle_units',
    'conflict_pairs', 'lock', 'locks', 'conflict_locks', 'min_node_transit_s', 'min_lock_clearance_s',
    'follow_capacity', 'min_separation_m',
}
_NODE_TRAFFIC = {'capacity', 'agv_capacity', 'safe_wait', 'queue_slots', 'min_transit_s'}
_ID = {'id', 'node_id', 'zone_id', 'kind', 'type', 'node_kind'}


def _wire(value):
    if is_dataclass(value):
        return {f.name: _wire(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, Enum):
        return _wire(value.value)
    if isinstance(value, Mapping):
        return {key: _wire(item) for key, item in value.items()}
    if isinstance(value, (set, frozenset)):
        return sorted(map(_wire, value), key=_json)
    if isinstance(value, (list, tuple)):
        return list(map(_wire, value))
    return value


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def _hash(value):
    return sha256(_json(_wire(value)).encode('utf-8')).hexdigest()


def _rows(rows, keys=None):
    return sorted((_wire(r if keys is None else {k: v for k, v in r.items() if k in keys})
                   for r in rows), key=_json)


def _paths(edges):
    # Canonicalize reversal so adding/removing a reverse rule does not move a centerline.
    paths = {}
    for e in edges:
        data = {k: v for k, v in e.items() if k not in _EDGE_TRAFFIC}
        data['ends'] = sorted((e['source'], e['target']))
        for key in ('centerline', 'centerline_m'):
            if key in data:
                data[key] = min(data[key], tuple(reversed(data[key])))
        item = _wire(data)
        paths[_json(item)] = item
    return [paths[key] for key in sorted(paths)]


def _traffic_graph(edges):
    return _rows((dict(e, facility_path=e.get('physical_path_id', e.get('resource', e.get('id'))))
                  for e in edges), _EDGE_TRAFFIC | {'facility_path'})


@dataclass(frozen=True, slots=True)
class ThreeLayerFingerprint:
    physical_facility_sha256: str
    traffic_rule_sha256: str
    fleet_process_sha256: str
    scenario: ScenarioSpec

    @classmethod
    def from_scenario(cls, spec, *, vehicle_profiles=None, process_params=None):
        bundle = spec.runtime_bundle
        g1, g2 = (bundle.get(key, {}) for key in ('G1', 'G2'))
        geometry = {k: v for k, v in g1.items() if k != 'clearance_each_side_m'}
        # Protect unknown keys conservatively. Known operational fields belong to
        # the traffic or process layer, not to the geometry of a berth or dock.
        node_keys = (set().union(*(n.keys() for n in spec.nodes)) - _NODE_TRAFFIC -
                     {'service_capacity', 'service_time_s', 'stock_capacity'})
        physical = dict(bounds=spec.bounds_m, g1=geometry, nodes=_rows(spec.nodes, node_keys),
                        g2_nodes=_rows(g2.get('nodes', ()), _ID | _PHYSICAL),
                        edges=_paths(spec.edges), g2_edges=_paths(g2.get('edges', ())),
                        areas=_rows(spec.areas), docks=_rows(spec.stations, _ID | _PHYSICAL),
                        bays=_rows(spec.bays, _ID | _PHYSICAL))
        traffic = dict(edges=_traffic_graph(spec.edges), g2_edges=_traffic_graph(g2.get('edges', ())),
                       nodes=_rows(spec.nodes, _NODE_TRAFFIC | {'id'}),
                       g2_nodes=_rows(g2.get('nodes', ()), _NODE_TRAFFIC | {'id'}),
                       g3=bundle.get('G3', {}),
                       traffic_metadata={k: v for k, v in bundle.items() if k in ('traffic', 'traffic_rules', 'fixed_layout_a1')})
        process = dict(classes=g2.get('vehicle_classes', ()), profiles=vehicle_profiles,
                       clearance=g1.get('clearance_each_side_m'), params=process_params,
                       nodes=_rows(spec.nodes, {'id', 'service_capacity', 'service_time_s', 'stock_capacity'}),
                       stations=_rows(spec.stations, set().union(*(n.keys() for n in spec.stations)) - _PHYSICAL),
                       bays=_rows(spec.bays, set().union(*(n.keys() for n in spec.bays)) - _PHYSICAL - _NODE_TRAFFIC),
                       bay_capacities=_rows(spec.bays, _NODE_TRAFFIC | {'id'}), lines=_rows(spec.lines),
                       bundle={k: v for k, v in bundle.items()
                               if k not in ('G1', 'G2', 'G3', 'traffic', 'traffic_rules', 'fixed_layout_a1', 'provenance')},
                       g2_process={k: v for k, v in g2.items() if k not in ('nodes', 'edges', 'vehicle_classes')},
                       shifts=spec.shift_presets)
        return cls(_hash(physical), _hash(traffic), _hash(process), spec)


def compute_dynamic_safety_margin(ego_footprint, obs_footprint, localization_err_m,
                                  control_latency_s, max_speed_mps, decel_mps2):
    """Conservative center-to-center stop distance against a stationary obstacle.

    A scalar footprint is a circumscribed radius in metres. A two-tuple is
    (length, width) of a rectangular footprint, converted to its corner radius.
    Localization uncertainty is charged independently to both bodies.
    """
    from math import hypot

    def radius(shape):
        if isinstance(shape, (tuple, list)):
            if len(shape) != 2 or any(not isfinite(x) or x <= 0 for x in shape):
                raise ValueError('Footprint dimensions must be finite and positive')
            return hypot(*shape) / 2
        if not isfinite(shape) or shape <= 0:
            raise ValueError('Footprint radius must be finite and positive')
        return shape

    values = (localization_err_m, control_latency_s, max_speed_mps, decel_mps2)
    if any(not isfinite(x) or x < 0 for x in values) or decel_mps2 == 0:
        raise ValueError('Invalid localization or stopping model')
    return (radius(ego_footprint) + radius(obs_footprint) + 2 * localization_err_m +
            max_speed_mps * control_latency_s + max_speed_mps ** 2 / (2 * decel_mps2))


@dataclass(frozen=True, slots=True)
class A1ClearanceProof:
    """Independent evidence for an enforced longitudinal separation on one path."""

    physical_path_id: str
    min_separation_m: float
    evidence_ref: str


@dataclass(frozen=True, slots=True)
class A1SafetyCertificate:
    """Digest-bound evidence for a conservative, monotone traffic reorganization.

    Parameters describe worst-case vehicle envelopes and stopping dynamics under
    the unchanged fleet contract. Existing exclusive corridors retain their locks.
    """
    baseline_traffic_sha256: str
    candidate_traffic_sha256: str
    ego_footprint: tuple[float, float]
    obs_footprint: tuple[float, float]
    localization_err_m: float
    control_latency_s: float
    decel_mps2: float
    evidence_ref: str
    clearance_proofs: tuple[A1ClearanceProof, ...] = ()


@dataclass(frozen=True, slots=True)
class AuthorityAudit:
    authority_level: OptimizationAuthority
    allowed: bool
    changed_layers: tuple[str, ...]
    safety_evidence_ref: str | None = None
    dynamic_clearance_m: float | None = None


def _path_id(edge):
    return edge.get('physical_path_id', edge.get('resource', edge.get('id', edge.get('edge_id'))))


def _margin(cert, edge):
    try:
        margin = compute_dynamic_safety_margin(cert.ego_footprint, cert.obs_footprint,
                                               cert.localization_err_m, cert.control_latency_s,
                                               edge_speed(edge), cert.decel_mps2)
    except (ValueError, TypeError) as exc:
        raise PermissionError(f'Invalid A1 dynamic margin: {exc}') from exc
    width = edge.get('width_m', 0)
    if not width or not isfinite(width) or width < margin:
        raise PermissionError(f'A1: {_path_id(edge)} width {width:g} m is below dynamic margin {margin:g} m')
    return margin


_EXCLUSIVE = {'EXCLUSIVE', 'exclusive_lock'}
_FOLLOW = {'FOLLOW', 'headway_following'}
_PROTECTIVE = {'headway_s', 'min_lock_clear_s', 'min_lock_clearance_s', 'min_separation_m'}


def _group_rules(spec):
    g3 = spec.runtime_bundle.get('G3', {})
    all_rows = g3.get('resources') or (*g3.get('headway_following', ()), *g3.get('exclusive_lock', ()))
    rows = {r['id']: r for r in all_rows}
    # Both projections may be consumed by a runtime. If present they must
    # agree with the primary records before a change can be certified.
    for key in ('exclusive_lock', 'headway_following'):
        if key in g3 or 'headway_following' in g3 or 'exclusive_lock' in g3:
            projection = {r['id']: r for r in g3.get(key, ())}
            expected = {rid: r for rid, r in rows.items() if r['lock_mode'] == key}
            if projection != expected:
                raise PermissionError('A1 G3 lock projections disagree')
    return rows


def _group_changes(old, new, paths, cert):
    before, after = _group_rules(old), _group_rules(new)
    if before.keys() - after.keys():
        raise PermissionError('A1 cannot remove existing conflict or occupancy locks')
    old_g3, new_g3 = (s.runtime_bundle.get('G3', {}) for s in (old, new))
    projections = {'exclusive_lock', 'headway_following'}
    if (old_g3.keys() & projections) - new_g3.keys():
        raise PermissionError('A1 cannot drop a runtime lock projection')
    supported = {'resources', 'conflict_pairs'} | projections
    if any(old_g3.get(k) != new_g3.get(k) for k in (old_g3.keys() | new_g3.keys()) - supported):
        raise PermissionError('A1 certificate does not cover the changed G3 metadata')
    pairs = [{tuple(sorted(pair)) for pair in g3.get('conflict_pairs', ())} for g3 in (old_g3, new_g3)]
    if pairs[0] - pairs[1]:
        raise PermissionError('A1 cannot remove existing conflict pairs')
    margins = []
    for key, row in after.items():
        previous = before.get(key)
        if previous == row:
            continue
        path_ids = set(row.get('physical_path_ids', ()))
        mode = row.get('lock_mode')
        if not path_ids or path_ids - paths.keys():
            raise PermissionError(f'A1 lock {key} references missing geometry')
        if previous is None:
            if mode not in _EXCLUSIVE:
                raise PermissionError(f'A1 cannot add unverified FOLLOW lock {key}')
        else:
            changed = {k for k in row.keys() | previous.keys() if row.get(k) != previous.get(k)}
            old_mode = previous.get('lock_mode')
            if changed - (_PROTECTIVE | {'lock_mode', 'physical_path_ids'}):
                raise PermissionError(f'A1 cannot certify changed lock metadata on {key}')
            if not set(previous['physical_path_ids']) <= path_ids:
                raise PermissionError(f'A1 cannot remove physical paths from lock {key}')
            if old_mode in _EXCLUSIVE and mode in _FOLLOW:
                raise PermissionError(f'A1 forbids EXCLUSIVE-to-FOLLOW conversion on {key}')
            if not (mode == old_mode or (mode in _EXCLUSIVE and old_mode in _FOLLOW)) or any(
                    row.get(k, 0) < previous.get(k, 0) for k in _PROTECTIVE):
                raise PermissionError(f'A1 lacks physical clearance proof for changed lock {key}')
        margins.extend(_margin(cert, e) for path in path_ids for e in paths[path])
    for a, b in pairs[1] - pairs[0]:
        if a == b or a not in after or b not in after:
            raise PermissionError('A1 conflict pair references an invalid lock')
        margins.extend(_margin(cert, e) for key in (a, b) for path in after[key]['physical_path_ids'] for e in paths[path])
    return margins


def _verify_a1(baseline, candidate, cert):
    if not isinstance(cert, A1SafetyCertificate) or not cert.evidence_ref.strip() or (
        cert.baseline_traffic_sha256, cert.candidate_traffic_sha256
    ) != (baseline.traffic_rule_sha256, candidate.traffic_rule_sha256):
        raise PermissionError('A1 requires a safety certificate bound to the specific traffic digests')
    old, new = baseline.scenario, candidate.scenario
    docks = set(dock_ids(old))
    if not docks or docks != set(dock_ids(new)):
        raise PermissionError('A1 requires the same nonempty set of authored docks')
    for spec in (old, new):
        adj = directed_adjacency(spec)
        if any(not docks <= _reachable(adj, dock) for dock in docks):
            raise PermissionError('A1 requires strong connectivity among all docks')
    if (any(old.runtime_bundle.get(k) != new.runtime_bundle.get(k) for k in ('traffic', 'traffic_rules')) or
            _rows(old.nodes, _NODE_TRAFFIC | {'id'}) != _rows(new.nodes, _NODE_TRAFFIC | {'id'})):
        raise PermissionError('A1 cannot certify changed node capacities or wait semantics')
    old_g2, new_g2 = (s.runtime_bundle.get('G2', {}) for s in (old, new))
    if _rows(old_g2.get('nodes', ()), _NODE_TRAFFIC | {'id'}) != _rows(new_g2.get('nodes', ()), _NODE_TRAFFIC | {'id'}):
        raise PermissionError('A1 cannot certify changed G2 node capacities or wait semantics')
    paths = {}
    for e in new.edges:
        paths.setdefault(_path_id(e), []).append(e)
    margins = _group_changes(old, new, paths, cert)
    overlay = new.runtime_bundle.get('fixed_layout_a1')
    if overlay != old.runtime_bundle.get('fixed_layout_a1'):
        from .traffic_org_a1 import verify_overlay
        if overlay is None or old.runtime_bundle.get('fixed_layout_a1') is not None:
            raise PermissionError('A1 requires an overlay on an authored baseline')
        margin = verify_overlay(new, overlay, cert)
        if margin is not None:
            margins.append(margin)
    for old_edges, new_edges in ((old.edges, new.edges), (old_g2.get('edges', ()), new_g2.get('edges', ()))):
        before = {e.get('id', e.get('edge_id')): e for e in old_edges}
        after = {e.get('id', e.get('edge_id')): e for e in new_edges}
        if before.keys() != after.keys() or len(before) != len(old_edges) or len(after) != len(new_edges):
            raise PermissionError('A1 lacks evidence for added, removed, or unidentified traffic arcs')
        for key, e in after.items():
            prev = before[key]
            changed = {k for k in e.keys() | prev.keys() if e.get(k) != prev.get(k)}
            if not changed:
                continue
            mode_keys = {'lock_mode', 'traffic_mode', 'mode'}
            if (changed - (_PROTECTIVE | mode_keys | {'v_max_mps', 'speed_limit_mps', 'two_way', 'one_way'}) or
                    bool(e.get('two_way')) > bool(prev.get('two_way')) or bool(e.get('one_way')) < bool(prev.get('one_way')) or
                    not 0 < edge_speed(e) <= edge_speed(prev)):
                raise PermissionError(f'A1 cannot certify non-monotone traffic change on {key}')
            for field in changed & mode_keys:
                if prev.get(field) in _EXCLUSIVE and e.get(field) in _FOLLOW:
                    raise PermissionError(f'A1 forbids EXCLUSIVE-to-FOLLOW conversion on {key}')
                elif not (prev.get(field) in _FOLLOW and e.get(field) in _EXCLUSIVE):
                    raise PermissionError(f'A1 lacks evidence for changed traffic mode on {key}')
            if not (changed & mode_keys) and any(e.get(k, 0) < prev.get(k, 0) for k in _PROTECTIVE):
                raise PermissionError(f'A1 cannot reduce clearance or separation requirements on {key}')
            margins.append(_margin(cert, e))
    if not margins:
        raise PermissionError('A1 certificate does not cover the changed traffic metadata')
    return max(margins)


class AuthorityGuard:
    @staticmethod
    def require_traffic_organization(authority, enabled):
        if authority is not None:
            authority = OptimizationAuthority(authority)
        if enabled and authority != OptimizationAuthority.A1_FIXED_TRAFFIC_ORG:
            raise PermissionError('Fixed-layout traffic organization requires A1_FIXED_TRAFFIC_ORG')
        return authority

    @staticmethod
    def verify_runtime(authority, spec, *, fixed, track_a, baseline=None):
        from .traffic_org_a1 import OVERLAY

        if authority == OptimizationAuthority.A2_LAYOUT_CODESIGN:
            if track_a:
                raise PermissionError('A2 forbids Track A fixed-layout mechanisms')
            if fixed:
                from .layout_codesign import build_codesign_layout
                from .scenario_loader import load_scenario

                variant = spec.runtime_bundle.get('codesign', {}) if isinstance(spec, ScenarioSpec) else {}
                if not variant.get('base_scenario_id') or not variant.get('level'):
                    raise PermissionError('A2 requires an authored baseline and a verified scenario clone')
                try:
                    authored = load_scenario(variant['base_scenario_id'])
                    expected = build_codesign_layout(authored, variant['level'])
                except (ValueError, KeyError, TypeError) as exc:
                    raise PermissionError('A2 requires a registered layout variant') from exc
                if (baseline is not None and baseline != authored) or spec != expected:
                    raise PermissionError('A2 variant does not match its authored baseline and registered clone')
                AuthorityGuard.verify(authority, ThreeLayerFingerprint.from_scenario(authored),
                                      ThreeLayerFingerprint.from_scenario(spec))
        if (fixed or authority == OptimizationAuthority.A0_FIXED_STRICT) and isinstance(spec, ScenarioSpec) and OVERLAY in spec.runtime_bundle:
            raise PermissionError('Pre-populated fixed-layout traffic overlays are forbidden at runtime entry')

    @staticmethod
    def verify(authority=OptimizationAuthority.A0_FIXED_STRICT, baseline_fp=None, candidate_fp=None,
               *, a1_safety_certificate=None):
        authority = OptimizationAuthority(authority)
        if not isinstance(baseline_fp, ThreeLayerFingerprint) or not isinstance(candidate_fp, ThreeLayerFingerprint):
            raise TypeError('Both baseline and candidate must have scenario fingerprints')
        old, new = baseline_fp, candidate_fp
        changed = tuple(layer for layer in ('physical_facility', 'traffic_rule', 'fleet_process')
                        if getattr(old, f'{layer}_sha256') != getattr(new, f'{layer}_sha256'))
        if authority == OptimizationAuthority.A0_FIXED_STRICT and changed:
            raise PermissionError(f'A0 forbids changes to {", ".join(changed)}')
        if authority == OptimizationAuthority.A1_FIXED_TRAFFIC_ORG:
            if set(changed) - {'traffic_rule'}:
                raise PermissionError('A1 fixes physical facility and fleet/process')
            if changed:
                try:
                    margin = _verify_a1(old, new, a1_safety_certificate)
                except (KeyError, TypeError, ValueError) as exc:
                    raise PermissionError(f'Invalid A1 safety evidence: {exc}') from exc
                return AuthorityAudit(authority, True, changed, a1_safety_certificate.evidence_ref, margin)
        if authority == OptimizationAuthority.A2_LAYOUT_CODESIGN:
            spec = new.scenario
            if spec is old.scenario or spec.asset_origin == 'FORMAL_B7_PACK':
                raise PermissionError('A2 requires a non-frozen scenario clone')
            try:
                formal = all(isinstance(spec.runtime_bundle.get(f'G{i}'), Mapping) for i in range(1, 7))
                audit = validate_scenario(spec)
                g2 = spec.runtime_bundle.get('G2', {})
                synchronized = (_paths(spec.edges) == _paths(g2.get('edges', ())) and
                                {(n['id'], n['x'], n['y']) for n in spec.nodes} ==
                                {(n['id'], *n['xy_m']) for n in g2.get('nodes', ())} and
                                _rows(({k: v for k, v in e.items() if k != 'two_way'} for e in spec.edges)) ==
                                _rows(g2.get('edges', ())) and not any(e.get('two_way') for e in spec.edges))
            except (TypeError, KeyError, ValueError) as exc:
                raise PermissionError(f'Invalid A2 bundle: {exc}') from exc
            if not formal or audit.errors or not synchronized:
                raise PermissionError(f'A2 requires a synchronized six-graph clone with zero errors: {audit.errors}')
        return AuthorityAudit(authority, True, changed)
