"""Strict MV5 geometry, material cycles, parking and live core-map regressions."""

import json
from collections import Counter, defaultdict
from dataclasses import replace
from hashlib import sha256
from math import dist, isfinite
from pathlib import Path

import pytest

from amr_sched.rf_mars.kitting_dag import make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import UnifiedSession, map_maturity
from amr_sched.unified_runtime.map_maturity import (
    BLIND_SAFETY_KEYS,
    MapMaturityLevel,
    capacity_slots,
    certify_map_maturity,
    dock_ids,
)
from amr_sched.unified_runtime.models import plain
from amr_sched.unified_runtime.mv5_bundle_builder import build_mv5_bundle
from amr_sched.unified_runtime.scenario_loader import (
    DIAGNOSTIC_SCENARIOS,
    PRIMARY_SCENARIOS,
    load_scenario,
)
from amr_sched.unified_runtime.shift_takt import ShiftCalendar
from amr_sched.unified_runtime.six_graph_validator import _reachable, validate_scenario
from tools.wheelset_scene.light_material_network import segment_box
from tools.wheelset_scene.workshop_v2_layout import (
    audit_v2_clearances,
    build_improved_scene,
    build_v2_nav_graph,
    static_collision_aabbs,
)

SLOTS = {'railway03_slp': 24, 'Workshop-F': 128, 'MAP01_v2': 145, 'wheelset_workshop_v2': 16}
TRAFFIC_PLANNERS = ('T0_contiguous', 'T3_ea_cpsipp', 'T6_sgm_memir')
REQUIRED_ZONES = {'bogie_sub_line', 'wheelset_sub_line', 'coupler_sub_line',
                  'brake_valve_sub_line', 'asrs_warehouse'}


@pytest.fixture(scope='module', params=PRIMARY_SCENARIOS)
def core_spec(request):
    return load_scenario(request.param)


def test_all_core_maps_have_strict_mv5_certification(core_spec):
    audit = validate_scenario(core_spec)
    assert audit.valid is True
    assert audit.errors == ()
    report = certify_map_maturity(core_spec)
    assert report.level == MapMaturityLevel.MV5
    assert report.blockers == ()
    assert report.parking_slots == SLOTS[core_spec.scenario_id]
    assert report.parking_slots >= 16
    assert report.unreachable_od_pairs == ()
    assert report.connected_components == 1
    flagged = certify_map_maturity(core_spec, blind_confirmed=True)
    assert flagged == report
    assert not report.blind_confirmed and report.hardware_boundary is None


def test_formal_navigation_matches_runtime_and_has_no_obstacle_overlaps(core_spec):
    g1, g2 = (core_spec.runtime_bundle[key] for key in ('G1', 'G2'))
    assert {n['id'] for n in core_spec.nodes} == {n['id'] for n in g2['nodes']}
    assert len(core_spec.nodes) == len(g2['nodes'])
    assert Counter((e['source'], e['target']) for e in core_spec.edges) == Counter(
        (e['source'], e['target']) for e in g2['edges'])
    assert len(core_spec.edges) == len(g2['edges'])
    assert g1['clearance_each_side_m'] > 0
    assert g1['obstacles']
    assert REQUIRED_ZONES <= {z['id'] for z in g1['zones']}
    bounds = g1['bounds']
    xy_by_id = {node['id']: node['xy_m'] for node in g2['nodes']}
    for node in g2['nodes']:
        x, y = node.get('xy_m', (node.get('x'), node.get('y')))
        assert bounds['x_min_m'] <= x <= bounds['x_max_m']
        assert bounds['y_min_m'] <= y <= bounds['y_max_m']
        for obstacle in g1['obstacles']:
            b = obstacle['bounds']
            assert not (b['x_min_m'] < x < b['x_max_m'] and b['y_min_m'] < y < b['y_max_m']), (
                node['id'], obstacle['id'])
    classes = {c['id']: c for c in g2['vehicle_classes']}
    assert {'Heavy_Bogie_AGV', 'Heavy_Wheelset_AGV', 'Medium_Coupler_AGV',
            'Light_Valve_Consumable_AGV'} <= classes.keys()
    if core_spec.scenario_id != 'railway03_slp':
        assert 'Universal_Heavy_AGV' in classes
    adjacency = defaultdict(set)
    for edge in g2['edges']:
        adjacency[edge['source']].add(edge['target'])
        line = edge['centerline_m']
        assert len(line) >= 2 and all(len(point) == 2 and all(map(isfinite, point)) for point in line)
        assert line[0] == xy_by_id[edge['source']] and line[-1] == xy_by_id[edge['target']]
        assert edge.get('length_m', edge['s1_m'] - edge['s0_m']) > 0
        assert edge.get('speed_limit_mps', edge.get('v_max_mps')) > 0
        assert edge['compatible_classes']
        for cid in edge['compatible_classes']:
            assert edge['width_m'] + 1e-8 >= classes[cid]['width_m'] + 2 * g1['clearance_each_side_m']
    expected = {n['id'] for n in g2['nodes']}
    for node in expected:
        assert _reachable(adjacency, node) == expected


def test_generated_bundle_is_deterministic_and_explicit_docks_are_valid(core_spec):
    if core_spec.scenario_id == 'railway03_slp':
        return
    g4 = core_spec.runtime_bundle['G4']
    assert set(g4['stage_docks']) == {'disassembly', 'assembly', 'bogie', 'wheelset', 'coupler', 'brake_valve', 'asrs'}
    assert set(g4['stage_docks'].values()) <= set(dock_ids(core_spec))
    obstacles = core_spec.runtime_bundle['G1']['obstacles']
    first = build_mv5_bundle(core_spec, stage_docks=g4['stage_docks'], obstacles=obstacles)
    second = build_mv5_bundle(core_spec, stage_docks=g4['stage_docks'], obstacles=obstacles)
    assert first == second
    assert {r['stage'] for r in first['G2']['required_routes']} == set(g4['stage_docks'])
    broken = plain(core_spec.runtime_bundle)
    broken['G4']['stage_docks']['wheelset'] = 'missing_dock'
    assert certify_map_maturity(replace(core_spec, runtime_bundle=broken)).level < MapMaturityLevel.MV5
    broken = plain(core_spec.runtime_bundle)
    node = broken['G2']['nodes'][0]
    x, y = node['xy_m']
    broken['G1']['obstacles'].append(dict(id='regression_obstruction', bounds=dict(
        x_min_m=x - .1, x_max_m=x + .1, y_min_m=y - .1, y_max_m=y + .1)))
    assert validate_scenario(replace(core_spec, runtime_bundle=broken)).valid is False


def test_wheelset_authored_bays_clear_all_static_collision_boxes():
    scene = build_improved_scene()
    boxes = static_collision_aabbs(scene)
    assert len(boxes) == 632
    graph = build_v2_nav_graph(scene)
    nodes = {n['id']: n for n in graph['nodes']}
    parking = [n for n in nodes.values() if n['id'].startswith('standby_charging_')]
    assert len(parking) == 16
    assert len({(n['x'], n['y']) for n in parking}) == 16
    for node in parking:
        xy = (node['x'], node['y'])
        assert min(segment_box(xy, xy, box) for _, _, box in boxes) > 1.75
        lanes = [lane for lane in graph['lanes'] if node['id'] in (lane['from'], lane['to'])]
        assert len(lanes) == 1
        assert lanes[0]['two_way'] is True
        assert lanes[0]['static_clearance_m'] > 1.75
    assert min(dist((a['x'], a['y']), (b['x'], b['y'])) for a in parking for b in parking if a != b) >= 4.0
    audit = audit_v2_clearances(scene, graph)
    assert audit['passed'] and audit['connected_components'] == 1 and audit['failed'] == []


@pytest.mark.parametrize('scenario,level,slots', [('railway01', MapMaturityLevel.MV3, 2),
                                                ('railway02', MapMaturityLevel.MV2, 0)])
def test_diagnostic_maturity_is_preserved(scenario, level, slots):
    assert DIAGNOSTIC_SCENARIOS == ('railway01', 'railway02')
    spec = load_scenario(scenario)
    assert validate_scenario(spec).errors == ()
    report = certify_map_maturity(spec)
    assert report.level == level and report.parking_slots == slots


@pytest.mark.parametrize('preset', ['M2-Std', 'M2-Ext'])
@pytest.mark.parametrize('planner', TRAFFIC_PLANNERS)
def test_live_core_maps_advance_with_motion_and_zero_collisions_or_deadlocks(core_spec, preset, planner):
    session = UnifiedSession.from_preset(
        f'r1-c1-{core_spec.scenario_id}-{preset}-{planner}', core_spec, preset=preset,
        workload=make_workload(300, waves=1, wagons_per_wave=6, release_jitter_s=0),
        config=RunConfig(seed=300, fleet_size=12, horizon_s=8 * 3600),
        shift_calendar=ShiftCalendar.preset(8), traffic_planner_mode=planner,
        tick_s=60, frame_retention=1, wall_clock=lambda: 0.0,
    )
    assert sum(c['id'].startswith('rf-agv-') for c in session.latest_frame.carriers) == 12
    assert len(session.latest_frame.state['rf_mars']['wagons']) == 6
    previous = session.latest_frame
    moved = False
    for target in range(60, 1801, 60):
        frame = session.step_to(target)
        assert frame.frame_seq > previous.frame_seq
        assert frame.state_revision > previous.state_revision
        assert frame.sim_time_s == target and isfinite(frame.sim_time_s)
        assert frame.source_provenance['scenario_id'] == core_spec.scenario_id
        assert frame.mode.value == 'SIMULATION_LIVE'
        assert frame.source_provenance['model_preset'] == preset
        json.dumps(frame.to_dict(), allow_nan=False)
        runtime = frame.state['rf_mars']
        assert runtime['safety']['conflicting_occupancy'] == 0
        assert runtime['safety']['headway_violations'] == 0
        assert runtime['liveness']['unresolved_internal_deadlocks'] == 0
        moved = moved or any(a.get('resource') != b.get('resource') or a.get('xy') != b.get('xy')
                             for a, b in zip(previous.carriers, frame.carriers))
        previous = frame
    assert moved
    assert session._engine.collisions == 0
    assert session._engine.cbf_evaluations > 0
    assert session._engine._lane_travel_s[0] + session._engine._lane_travel_s[1] > 0


@pytest.mark.parametrize('scenario_id', PRIMARY_SCENARIOS)
def test_mid_lane_obstacle_rejected_by_validator_and_mv5(scenario_id):
    """Placing an obstacle midway along any authored lane must fail validation and MV5."""
    spec = load_scenario(scenario_id)
    bundle = plain(spec.runtime_bundle)
    nodes = {n['id']: n['xy_m'] for n in bundle['G2']['nodes']}
    edge = bundle['G2']['edges'][0]
    a, b = nodes[edge['source']], nodes[edge['target']]
    mx, my = 0.5 * (float(a[0]) + float(b[0])), 0.5 * (float(a[1]) + float(b[1]))
    bundle['G1']['obstacles'].append(dict(
        id='mid_lane_blocker', kind='wall',
        bounds=dict(x_min_m=mx - 0.1, y_min_m=my - 0.1, x_max_m=mx + 0.1, y_max_m=my + 0.1),
    ))
    tampered = replace(spec, runtime_bundle=bundle)
    audit = validate_scenario(tampered)
    assert not audit.valid
    assert any('centerline intersects obstacle mid_lane_blocker' in err for err in audit.errors)
    cert = certify_map_maturity(tampered)
    assert cert.level < MapMaturityLevel.MV5


@pytest.mark.parametrize('direction', ['f', 'r'])
@pytest.mark.parametrize(('defect', 'diagnostic'), [
    ('one-point', 'requires at least two finite XY points'),
    ('swapped', 'does not meet directed source/target coordinates'),
    ('non-finite', 'requires at least two finite XY points'),
])
def test_malformed_directed_centerline_stops_maturity(direction, defect, diagnostic):
    spec = load_scenario('railway03_slp')
    bundle = plain(spec.runtime_bundle)
    edge_id = f'main_arterial__000:{direction}'
    edge = next(row for row in bundle['G2']['edges'] if row['id'] == edge_id)
    a, b = edge['centerline_m']
    edge['centerline_m'] = {
        'one-point': [a], 'swapped': [b, a], 'non-finite': [a, [float('nan'), a[1]], b],
    }[defect]
    broken = replace(spec, runtime_bundle=bundle)
    expected = (f'G2 {edge_id}: centerline_m {diagnostic}',)
    assert validate_scenario(broken).errors == expected
    report = certify_map_maturity(broken)
    assert report.level is MapMaturityLevel.MV0 and report.blockers == expected


@pytest.mark.parametrize(('obstruction', 'diagnostic'), [
    (None, None), ('direct', 'runtime segment'), ('authored', 'centerline'),
])
def test_multisegment_centerlines_and_simulator_geometry(obstruction, diagnostic):
    spec = load_scenario('railway03_slp')
    bundle = plain(spec.runtime_bundle)
    edges = [row for row in bundle['G2']['edges'] if row['id'].startswith('main_arterial__000:')]
    assert len(edges) == 2
    for edge in edges:
        a, b = edge['centerline_m']
        midpoint = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]
        waypoint = [midpoint[0], midpoint[1] + 1]
        edge['centerline_m'] = [a, waypoint, b]
    if obstruction:
        x, y = midpoint if obstruction == 'direct' else waypoint
        bundle['G1']['obstacles'].append(dict(id='polyline_probe', bounds=dict(
            x_min_m=x - .1, x_max_m=x + .1, y_min_m=y - .1, y_max_m=y + .1)))
    lines = {edge['id']: edge['centerline_m'] for edge in edges}
    projected = tuple(dict(edge, centerline_m=lines[edge['id']]) if edge['id'] in lines else edge for edge in spec.edges)
    altered = replace(spec, runtime_bundle=bundle, edges=projected)
    report = certify_map_maturity(altered)
    if obstruction:
        expected = tuple(f"G2 {edge['id']}: {diagnostic} intersects obstacle polyline_probe" for edge in edges)
        assert validate_scenario(altered).errors == expected
        assert report.level is MapMaturityLevel.MV0 and report.blockers == expected
    else:
        assert validate_scenario(altered).valid
        assert report.level is MapMaturityLevel.MV5
        assert lines[edges[0]['id']] == list(reversed(lines[edges[1]['id']]))
        assert next(edge['centerline_m'] for edge in altered.edges if edge['id'] == edges[0]['id']) == tuple(
            map(tuple, lines[edges[0]['id']]))


def test_projected_runtime_geometry_cannot_diverge_from_valid_g2():
    spec = load_scenario('railway03_slp')
    node, *remaining = spec.nodes
    moved = dict(node, x=node['x'] + 1)
    report = certify_map_maturity(replace(spec, nodes=(moved, *remaining)))
    assert report.level is MapMaturityLevel.MV0
    assert report.blockers == (f"G2 {node['id']}: runtime coordinates differ from formal xy_m",)

    edge, *remaining = spec.edges
    report = certify_map_maturity(replace(spec, edges=(dict(edge, centerline_m=edge['centerline_m'][:1]), *remaining)))
    assert report.level is MapMaturityLevel.MV0
    assert report.blockers == (f"G2 {edge['id']}: centerline_m requires at least two finite XY points",)


def test_inflated_parking_capacity_rejected_by_mv5():
    """Declared parking slots cannot exceed physical bay footprint area."""
    spec = load_scenario('Workshop-F')
    bays = [plain(b) for b in spec.bays]
    for bay in bays:
        if 'standby' in bay['id'].lower() or 'park' in bay['id'].lower():
            bay['bounds'] = dict(x_min_m=0.0, y_min_m=0.0, x_max_m=3.5, y_max_m=3.5)
            bay['capacity'] = dict(slots=1_000_000, units=3_000_000)
            break
    tampered = replace(spec, bays=tuple(bays))
    cert = certify_map_maturity(tampered)
    assert cert.level is MapMaturityLevel.MV2
    assert cert.authored_parking_slots == 118
    assert any('exceeding physical berth footprint' in b for b in cert.blockers)


@pytest.mark.parametrize('missing', ['x_min_m', 'bounds'])
def test_multi_slot_parking_missing_bounds_rejected_on_all_core_maps(core_spec, missing):
    bays = plain(core_spec.bays)
    bay = next(b for b in bays if b['id'].startswith(('staging_buffer_', 'standby_charging_bay_')))
    remaining = SLOTS[core_spec.scenario_id] - capacity_slots(bay, 1)
    bay['capacity'] = dict(slots=1_000_000)
    if missing == 'bounds':
        del bay['bounds']
    else:
        del bay['bounds'][missing]
    report = certify_map_maturity(replace(core_spec, bays=tuple(bays)))
    assert report.level is MapMaturityLevel.MV2
    assert report.parking_slots == remaining
    assert report.blockers == (f"Parking bay {bay['id']} requires complete finite ordered bounds with positive dimensions",)


@pytest.mark.parametrize(('defect', 'diagnostic'), [
    ('non-finite', 'requires complete finite ordered bounds with positive dimensions'),
    ('zero-width', 'requires complete finite ordered bounds with positive dimensions'),
    ('inverted', 'requires complete finite ordered bounds with positive dimensions'),
    ('outside', 'is outside facility bounds or facility bounds are invalid'),
])
def test_multi_slot_parking_rejects_invalid_dimensions_or_containment(defect, diagnostic):
    spec = load_scenario('Workshop-F')
    bays = plain(spec.bays)
    bay = next(row for row in bays if row['kind'] == 'parking')
    bounds = bay['bounds']
    bounds['x_max_m'] = {
        'non-finite': float('inf'), 'zero-width': bounds['x_min_m'], 'inverted': bounds['x_min_m'] - 1,
        'outside': spec.runtime_bundle['G1']['bounds']['x_max_m'] + 1,
    }[defect]
    report = certify_map_maturity(replace(spec, bays=tuple(bays)))
    assert report.level is MapMaturityLevel.MV2
    assert report.parking_slots == SLOTS[spec.scenario_id] - capacity_slots(bay)
    assert report.blockers == (f"Parking bay {bay['id']} {diagnostic}",)


def test_invalid_g1_parking_bay_has_no_capacity_credit_from_projection():
    spec = load_scenario('Workshop-F')
    bundle = plain(spec.runtime_bundle)
    bay = next(row for row in bundle['G1']['bays'] if row['kind'] == 'parking')
    del bay['bounds']['x_min_m']
    report = certify_map_maturity(replace(spec, runtime_bundle=bundle))
    assert report.level is MapMaturityLevel.MV0
    assert report.parking_slots == SLOTS[spec.scenario_id] - capacity_slots(bay)
    assert report.blockers == (f"G1 {bay['id']}: requires complete finite ordered bounds with positive dimensions",)


def test_invalid_parking_bays_do_not_fall_back_to_staging_node_capacity():
    spec = load_scenario('Workshop-F')
    bays = plain(spec.bays)
    for bay in bays:
        if bay['kind'] == 'parking':
            del bay['bounds']
    report = certify_map_maturity(replace(spec, bays=tuple(bays)), fleet_size=1)
    assert report.level is MapMaturityLevel.MV2 and report.parking_slots == 0
    assert 'Authored parking provides 0 slots for 1 vehicles' in report.blockers


def test_mv5_bundle_builder_has_no_tools_dependency():
    """amr_sched wheel packaging must not depend on the excluded tools package."""
    src = Path(__file__).resolve().parents[1] / 'amr_sched/unified_runtime/mv5_bundle_builder.py'
    text = src.read_text(encoding='utf-8')
    assert 'from tools' not in text and 'import tools' not in text


def _digest(record):
    payload = json.dumps(record, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)
    return sha256(payload.encode('utf-8')).hexdigest()


@pytest.fixture
def blind_fixture(tmp_path):
    # Synthetic simulation records exercise certification only. Tests install the
    # trust pins independently of the claim sent to certify_map_maturity.
    spec = load_scenario('railway03_slp')
    header = dict(schema='amr.v2110.p7.v1', scenario_id=spec.scenario_id, asset_sha256=spec.asset_sha256)
    cases = [dict(scenario_id=spec.scenario_id, seed=seed) for seed in (1, 2)]
    frozen = dict(header, smoke=False, algorithm_freeze_sha256='a' * 64,
                  assignments=[dict(id=_digest(case), case=case) for case in cases])
    rows = [dict(case=dict(case), assignment_id=_digest(case), safety=dict.fromkeys(BLIND_SAFETY_KEYS, 0))
            for case in cases]
    confirmation = dict(header, smoke=False, status='complete', runs=rows)
    return spec, tmp_path, frozen, confirmation


def _write_blind_fixture(fixture, *, bad_row_sha=False):
    spec, root, frozen, confirmation = fixture
    spec_path, confirmation_path = root / 'frozen.spec', root / 'confirmation.json'
    frozen_payload = json.dumps(frozen).encode('utf-8')
    spec_path.write_bytes(frozen_payload + b'\r\n')
    spec_sha = sha256(frozen_payload + b'\n').hexdigest()
    confirmation['spec_sha256'] = spec_sha
    for row in confirmation['runs']:
        row['spec_sha256'] = spec_sha
        row['row_sha256'] = '0' * 64 if bad_row_sha else _digest(row)
    payload = json.dumps(confirmation).encode('utf-8')
    confirmation_path.write_bytes(payload)
    pin = map_maturity._BlindEvidencePin(Path(spec_path.name), spec_sha, Path(confirmation_path.name),
                                        sha256(payload).hexdigest())
    claim = dict(schema='amr.v2110.p7.v1', scenario_id=spec.scenario_id, asset_sha256=spec.asset_sha256,
                 status='complete', safety_pass=True, safety=dict.fromkeys(BLIND_SAFETY_KEYS, 0), blind_runs=2,
                 spec_path=str(spec_path), confirmation_path=confirmation_path.name, spec_sha256=spec_sha,
                 confirmation_sha256=pin.confirmation_sha256)
    return claim, pin


def _install_test_pins(blind_fixture, monkeypatch, pin):
    spec, root, *_ = blind_fixture
    monkeypatch.setattr(map_maturity, '_BLIND_EVIDENCE_ROOT', root)
    monkeypatch.setattr(map_maturity, '_BLIND_EVIDENCE_PINS', {spec.scenario_id: pin})


def _assert_blind_rejected(spec, claim, blocker):
    report = certify_map_maturity(spec, blind_confirmed=True, blind_evidence=claim)
    assert report.level is MapMaturityLevel.MV5 and report.blockers == ()
    assert report.blockers_for_next_level == (blocker,)
    assert not report.blind_confirmed and report.hardware_boundary is None
    assert not map_maturity._verified_blind_evidence(spec, claim)


def test_correctly_hashed_caller_claims_require_independent_trust(blind_fixture):
    spec, root, *_ = blind_fixture
    claim, _ = _write_blind_fixture(blind_fixture)
    missing_pins = 'Trusted blind evidence pins are missing for this scenario'
    _assert_blind_rejected(spec, claim, missing_pins)

    (root / 'frozen.spec').write_bytes(b'{}')
    (root / 'confirmation.json').write_text(json.dumps(dict(runs=[dict(
        case=dict(scenario_id=spec.scenario_id), safety=claim['safety'])])), encoding='utf-8')
    claim.update(spec_sha256=sha256(b'{}').hexdigest(), blind_runs=1,
                 confirmation_path=str(root / 'confirmation.json'))
    del claim['confirmation_sha256']
    _assert_blind_rejected(spec, claim, missing_pins)


def test_independently_pinned_simulation_can_certify_mv6_without_hil(blind_fixture, monkeypatch):
    spec, *_ = blind_fixture
    claim, pin = _write_blind_fixture(blind_fixture)
    _install_test_pins(blind_fixture, monkeypatch, pin)
    report = certify_map_maturity(spec, blind_evidence=claim)
    assert report.level is MapMaturityLevel.MV6 and report.blind_confirmed
    assert report.parking_slots == SLOTS[spec.scenario_id] and report.blockers_for_next_level == ()
    assert report.hardware_boundary is None
    assert map_maturity._verified_blind_evidence(spec, claim)


@pytest.mark.parametrize(('artifact', 'diagnostic'), [
    ('spec_path', 'specification'), ('confirmation_path', 'confirmation'),
])
def test_pinned_blind_evidence_distinguishes_digest_mismatch_from_missing_file(
    blind_fixture, monkeypatch, artifact, diagnostic,
):
    spec, root, *_ = blind_fixture
    claim, pin = _write_blind_fixture(blind_fixture)
    _install_test_pins(blind_fixture, monkeypatch, pin)
    path = root / getattr(pin, artifact)
    path.write_bytes(b'{}')
    _assert_blind_rejected(spec, claim, f'Blind evidence {diagnostic} SHA-256 mismatch')
    path.unlink()
    _assert_blind_rejected(spec, claim, f'Trusted blind evidence {diagnostic} is missing or unreadable')


@pytest.mark.parametrize(('change', 'blocker'), [
    ({'schema': 'unexpected'}, 'Invalid blind evidence schema'),
    ({'scenario_id': 'Workshop-F'}, 'Blind evidence scenario or asset digest mismatch'),
    ({'asset_sha256': '0' * 64}, 'Blind evidence scenario or asset digest mismatch'),
    ({'spec_sha256': 'bad'}, 'Invalid blind evidence SHA-256 metadata'),
    ({'spec_sha256': '0' * 64}, 'Blind evidence specification SHA-256 mismatch'),
    ({'confirmation_sha256': '0' * 64}, 'Blind evidence confirmation SHA-256 mismatch'),
    ({'algo_freeze_sha256': '0' * 64}, 'Blind evidence algorithm freeze SHA-256 mismatch'),
    ({'row_sha256': '0' * 64}, 'Blind evidence run SHA-256 mismatch'),
    ({'spec_path': 'nested/../frozen.spec'}, 'Blind evidence spec_path does not match the trusted path'),
    ({'confirmation_path': '../confirmation.json'}, 'Blind evidence confirmation_path does not match the trusted path'),
])
def test_pinned_blind_evidence_rejects_invalid_claims(blind_fixture, monkeypatch, change, blocker):
    spec, *_ = blind_fixture
    claim, pin = _write_blind_fixture(blind_fixture)
    _install_test_pins(blind_fixture, monkeypatch, pin)
    _assert_blind_rejected(spec, dict(claim, **change), blocker)


@pytest.mark.parametrize(('part', 'change', 'blocker'), [
    ('frozen', {'schema': 'unexpected'}, 'Invalid blind evidence specification or confirmation schema'),
    ('frozen', {'scenario_id': 'Workshop-F'}, 'Blind evidence specification or confirmation scenario or asset digest mismatch'),
    ('confirmation', {'asset_sha256': '0' * 64}, 'Blind evidence specification or confirmation scenario or asset digest mismatch'),
    ('confirmation', {'smoke': True}, 'Invalid blind evidence specification or confirmation schema'),
    ('assignment', {'id': '0' * 64}, 'Invalid or duplicate blind evidence frozen run ID or scenario'),
    ('row', {'assignment_id': '0' * 64}, 'Blind evidence run does not match a frozen run ID, case or specification digest'),
    ('row', {'case': {'scenario_id': 'Workshop-F'}}, 'Blind evidence run does not match a frozen run ID, case or specification digest'),
    ('row', {'case': {'scenario_id': 'railway03_slp', 'seed': True}}, 'Blind evidence run does not match a frozen run ID, case or specification digest'),
    ('row', {'safety': dict.fromkeys(BLIND_SAFETY_KEYS, 1)}, 'Blind evidence run has invalid or nonzero safety counters'),
    ('row-digest', {}, 'Blind evidence run SHA-256 mismatch'),
])
def test_pinned_blind_evidence_validates_frozen_protocol_and_each_run(blind_fixture, monkeypatch, part, change, blocker):
    spec, _, frozen, confirmation = blind_fixture
    records = dict(frozen=frozen, confirmation=confirmation, assignment=frozen['assignments'][0],
                   row=confirmation['runs'][0])
    if part in records:
        records[part].update(change)
    claim, pin = _write_blind_fixture(blind_fixture, bad_row_sha=part == 'row-digest')
    _install_test_pins(blind_fixture, monkeypatch, pin)
    _assert_blind_rejected(spec, claim, blocker)


@pytest.mark.parametrize('section', ['assignments', 'runs'])
def test_pinned_blind_evidence_rejects_duplicate_recorded_run_ids(blind_fixture, monkeypatch, section):
    spec, _, frozen, confirmation = blind_fixture
    records = (frozen if section == 'assignments' else confirmation)[section]
    records[1] = dict(records[0])
    claim, pin = _write_blind_fixture(blind_fixture)
    _install_test_pins(blind_fixture, monkeypatch, pin)
    blocker = ('Invalid or duplicate blind evidence frozen run ID or scenario' if section == 'assignments' else
               'Blind evidence run does not match a frozen run ID, case or specification digest')
    _assert_blind_rejected(spec, claim, blocker)
