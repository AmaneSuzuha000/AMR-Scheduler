"""Fail-honest tier, A→B calendar, and offline SCOUT Mini acceptance tests."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from amr_sched.unified_runtime.custom_map_registry import (
    CustomMapRegistry, CustomMapTier, compare_ab_planners, inspect_custom_map,
)
from amr_sched.unified_runtime.map_maturity import MapMaturityLevel, certify_map_maturity
from amr_sched.unified_runtime.scenario_loader import load_scenario
from amr_sched.unified_runtime.six_graph_validator import validate_runtime_bundle
from tools import scout_mini_ab_commissioning as scout

ROOT = Path(__file__).resolve().parents[1]
TIER = 'HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT'
MODES = ('T0_contiguous', 'T3_ea_cpsipp', 'T6_sgm_memir')
STATIONS = ('disassembly', 'bogie', 'wheelset', 'coupler', 'brake_valve', 'assembly')


@pytest.fixture
def templates():
    return CustomMapRegistry.get_sample_templates()


def test_navigation_exact_tier_diagnostics_and_no_invented_assets(tmp_path, templates):
    payload = templates['sample_navigation_bay']
    inspection = inspect_custom_map(payload)
    assert inspection.accepted and inspection.tier is CustomMapTier.NAVIGATION_MAP
    assert inspection.maturity == 'MV1'
    fleet_missing = [f'edges[{edge["id"]}].{key}' for edge in payload['edges']
                     for key in ('width_m', 'traffic_rule', 'two_way')]
    fleet_missing += ['vehicle_profiles', 'parking_nodes (reachable authored parking/staging berth)', 'conflict_locks']
    production_missing = fleet_missing + [f'stations[{stage}]' for stage in STATIONS] + [
        'heterogeneous_vehicle_compatibility', 'process_dag', 'bom', 'runtime_bundle.G1-G6',
    ]
    assert inspection.missing_for_fleet == fleet_missing
    assert inspection.missing_for_production == production_missing
    assert inspection.validation_errors == []
    assert inspection.spec.asset_origin == 'CUSTOM_UPLOAD'
    assert not inspection.spec.stations and not inspection.spec.bays
    assert len(inspection.spec.nodes) == len(payload['nodes'])
    for edge in inspection.spec.edges:
        assert edge['length_m'] > 0
        assert {'width_m', 'traffic_rule', 'two_way'}.isdisjoint(edge)
    assert {'parking_nodes', 'safe_wait_nodes', 'conflict_locks', 'vehicle_profiles'}.isdisjoint(
        inspection.spec.runtime_bundle)

    registry = CustomMapRegistry(tmp_path)
    for requested, missing in [('FLEET_MAP', fleet_missing), ('PRODUCTION_MAP', production_missing)]:
        result = registry.register(payload, declared_tier=requested)
        assert not result.accepted and result.spec is None and result.tier is CustomMapTier.NAVIGATION_MAP
        assert result.validation_errors == [f'{requested} requires {field}' for field in missing]
    assert registry.list_maps() == [] and not list(tmp_path.iterdir())


@pytest.mark.parametrize(('field', 'value'), [('length_m', 0), ('speed_mps', False), ('target', 'nowhere')])
def test_invalid_navigation_fields_do_not_compile(templates, field, value):
    payload = templates['sample_navigation_bay']
    payload['edges'][0][field] = value
    result = inspect_custom_map(payload)
    assert not result.accepted and result.tier is None and result.spec is None
    assert any('approach' in error and field in error for error in result.validation_errors)


def test_fleet_register_reload_collision_safety_and_delete(tmp_path, templates):
    payload = templates['sample_fleet_depot']
    registry = CustomMapRegistry(tmp_path)
    result = registry.register(payload)
    assert result.accepted and result.tier is CustomMapTier.FLEET_MAP and result.maturity == 'MV3'
    assert result.missing_for_fleet == [] and result.validation_errors == []
    assert result.map_id == 'custom:sample-fleet-depot'
    assert result.spec.scenario_id == result.map_id
    assert sorted(path.name for path in tmp_path.iterdir()) == ['sample-fleet-depot.json']
    payload['nodes'][0]['x'] = 923  # disk snapshot is detached
    fresh = CustomMapRegistry(tmp_path)
    assert fresh.get(result.map_id).to_dict() == result.to_dict()
    assert fresh.get_spec(result.map_id).to_dict() == result.spec.to_dict()
    assert [row.map_id for row in fresh.list_maps()] == [result.map_id]
    clean_payload = CustomMapRegistry.get_sample_templates()['sample_fleet_depot']
    with pytest.raises(ValueError, match='already registered'):
        fresh.register(clean_payload)
    assert fresh.register(clean_payload, overwrite=True).map_id == result.map_id
    with pytest.raises(ValueError, match='collides'):
        registry.register(dict(clean_payload, scenario_id='Railway03-SLP'))
    with pytest.raises(ValueError, match='path components'):
        registry.register(dict(clean_payload, scenario_id='../wrong'))
    with pytest.raises(ValueError):
        registry.delete('custom:../wrong')
    with pytest.raises(ValueError, match='inside scenes'):
        CustomMapRegistry(ROOT / 'scenes' / 'never-created-here')
    assert fresh.delete(result.map_id) and not registry.delete(result.map_id)
    assert not list(tmp_path.iterdir())
    with pytest.raises(KeyError):
        registry.get(result.map_id)


def test_concurrent_register_has_single_winner(tmp_path, templates):
    payload = templates['sample_fleet_depot']

    def try_register(_):
        try:
            return CustomMapRegistry(tmp_path).register(payload).map_id
        except ValueError as exc:
            assert 'already registered' in str(exc)
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(try_register, range(12)))
    assert [result for result in results if result] == ['custom:sample-fleet-depot']
    assert len(CustomMapRegistry(tmp_path).list_maps()) == 1


def test_missing_junction_lock_and_bad_parking_capacity_are_not_fleet(templates):
    fleet = templates['sample_fleet_depot']
    fleet['conflict_locks'] = [row for row in fleet['conflict_locks'] if row['node_id'] != 'A']
    fleet['parking_nodes'][0]['capacity'] = True
    result = inspect_custom_map(fleet)
    assert not result.accepted and result.tier is CustomMapTier.NAVIGATION_MAP
    assert 'conflict_locks' in result.missing_for_fleet
    assert any(error.startswith('parking_nodes:') for error in result.validation_errors)


def test_separated_planar_lanes_do_not_need_synthetic_locks(templates):
    payload = templates['sample_fleet_depot']
    payload['nodes'] = payload['nodes'][:2]
    payload['edges'] = [payload['edges'][0]]
    payload['parking_nodes'] = {'A': 2}
    payload['safe_wait_nodes'] = []
    del payload['conflict_locks']
    result = inspect_custom_map(payload)
    assert result.accepted and result.maturity == 'MV3'
    assert 'conflict_locks' not in result.spec.runtime_bundle
    assert result.unreachable_od_pairs == []


def test_clone_canonical_six_graph_bundle_production(tmp_path):
    bundle = json.loads((ROOT / 'scenes/benchmarks/v1/railway03/rf_mars_runtime_bundle.json').read_text(encoding='utf-8'))
    assert validate_runtime_bundle(bundle).valid
    bundle['scenario_id'] = 'railway03_slp clone'
    registry = CustomMapRegistry(tmp_path)
    result = registry.register(bundle, declared_tier='PRODUCTION_MAP')
    assert result.accepted and result.tier is CustomMapTier.PRODUCTION_MAP and result.maturity == 'MV5'
    assert result.missing_for_production == result.validation_errors == []
    spec = registry.get_spec(result.map_id)
    assert spec.asset_origin == 'CUSTOM_UPLOAD' and validate_runtime_bundle(spec.runtime_bundle).valid
    assert len(spec.nodes) == len(bundle['G2']['nodes'])
    assert len(spec.bays) == len(bundle['G1']['bays'])
    assert spec.runtime_bundle['stage_map']['assembly'] == ('dock_mainline',)
    assert not spec.runtime_bundle.get('parking_nodes')  # no overflow or synthetic graph berths

    bad = deepcopy(bundle)
    bad['G4']['precedence'].append(['induction', 'induction'])
    rejection = inspect_custom_map(bad, declared_tier='PRODUCTION_MAP')
    assert not rejection.accepted and rejection.tier is CustomMapTier.NAVIGATION_MAP
    assert any('precedence graph contains a cycle' in row for row in rejection.validation_errors)


def test_disconnected_upload_cannot_earn_fleet_tier(templates):
    payload = templates['sample_fleet_depot']
    payload.pop('declared_tier')
    payload['nodes'].append(dict(id='isolated-dock', x=25, y=25, kind='dock'))
    payload['nodes'][0]['kind'] = 'dock'
    result = inspect_custom_map(payload)
    assert result.accepted and result.tier is CustomMapTier.NAVIGATION_MAP and result.maturity == 'MV1'
    report = certify_map_maturity(result.spec)
    assert report.level is MapMaturityLevel.MV1 and report.connected_components == 2
    assert ('A', 'isolated-dock') in result.unreachable_od_pairs
    assert not inspect_custom_map(payload, declared_tier='FLEET_MAP').accepted


def test_obstacle_stripped_formal_upload_cannot_earn_production_tier(tmp_path):
    path = ROOT / 'scenes/benchmarks/v1/railway03/rf_mars_runtime_bundle.json'
    bundle = json.loads(path.read_text(encoding='utf-8'))
    bundle['scenario_id'] = 'obstacles removed'
    bundle['G1']['obstacles'] = []
    registry = CustomMapRegistry(tmp_path)
    result = registry.register(bundle)
    assert result.accepted and result.tier is CustomMapTier.FLEET_MAP and result.maturity == 'MV4'
    assert certify_map_maturity(result.spec).level is MapMaturityLevel.MV4
    assert any('obstacle' in gap for gap in result.missing_for_production)
    assert not registry.register(bundle, declared_tier='PRODUCTION_MAP').accepted


def test_directed_unreachable_pairs_reported_without_silent_linking(templates):
    payload = templates['sample_navigation_bay']
    payload['od_pairs'] = [['B', 'A'], ['P', 'B'], ['A', 'P'], ['A', 'B']]
    report = inspect_custom_map(payload)
    assert report.accepted and report.unreachable_od_pairs == [('A', 'P'), ('B', 'A')]
    comparison = compare_ab_planners(report.spec, 'B', 'A')
    assert not comparison['reachable'] and not any(row['g3_verified'] for row in comparison['results'])
    with pytest.raises(ValueError, match='start_node'):
        compare_ab_planners(report.spec, 'invalid', 'A')


def _verified(result):
    assert result['reachable'] and result['simulation_only']
    assert result['actuation_enabled'] is False and result['validation_tier'] == TIER
    assert tuple(row['planner'] for row in result['results']) == MODES
    for row in result['results']:
        assert row['feasible'] and row['g3_verified'], row['reason']
        assert row['route_nodes'][0] == result['start_node']
        assert row['route_nodes'][-1] == result['goal_node']
        assert len(row['route_edges']) == len(row['route_nodes']) - 1
        assert row['polyline_xy'] and row['distance_m'] > 0
        assert row['timeline_steps'][-1]['end_s'] == row['total_time_s']
        for first, second in zip(row['timeline_steps'], row['timeline_steps'][1:]):
            assert first['end_s'] == second['start_s']
        assert row['wait_time_s'] == sum(step['end_s'] - step['start_s'] for step in row['timeline_steps']
                                         if step['kind'] == 'wait')
        assert row['travel_time_s'] + row['wait_time_s'] <= row['total_time_s']
    assert result == json.loads(json.dumps(result, allow_nan=False))
    return result['results']


@pytest.mark.parametrize(('scenario', 'start', 'goal'), [
    ('railway01', 'D_DISASSEMBLY', 'D_BOGIE'),
    ('railway03_slp', 'dock_mainline', 'dock_bogie_sub_line'),
])
def test_compare_formal_builtin_paths_and_class_eligibility(scenario, start, goal):
    spec = load_scenario(scenario)
    comparison = compare_ab_planners(spec, start, goal)
    results = _verified(comparison)
    by_id = {edge['id']: edge for edge in spec.edges}
    for result in results:
        for edge_id in result['route_edges']:
            assert comparison['resolved_vehicle_class'] in by_id[edge_id]['compatible_classes']
    with pytest.raises(ValueError, match='Unknown vehicle class'):
        compare_ab_planners(spec, start, goal, vehicle_class='not_a_class')
    path = results[0]['route_edges']
    clipped = compare_ab_planners(spec, start, goal, blocked_edges=[by_id[path[0]]['physical_path_id']])
    assert all(path[0] not in row['route_edges'] for row in clipped['results'])


def test_registered_planners_route_wait_and_congestion_differences(tmp_path, templates):
    registry = CustomMapRegistry(tmp_path)
    nav = registry.register(templates['sample_navigation_bay'])
    _verified(compare_ab_planners(registry.get_spec(nav.map_id), 'A', 'B'))
    payload = templates['sample_fleet_depot']
    fleet = registry.register(payload)
    spec = registry.get_spec(fleet.map_id)
    crossing = [dict(edge_id='shared', start_s=0, end_s=14)]
    result = compare_ab_planners(spec, 'A', 'B', background_reservations=crossing)
    a, b, c = _verified(result)
    assert a['route_edges'] == ['approach', 'shared'] and a['wait_time_s'] > 0
    assert b['route_edges'] == c['route_edges'] == ['detour_in', 'detour_out']
    assert b['total_time_s'] < a['total_time_s']
    assert result == compare_ab_planners(spec, 'A', 'B', background_reservations=crossing)

    blocked = _verified(compare_ab_planners(spec, 'A', 'B', background_reservations=crossing,
                                            blocked_edges=['detour_in']))
    assert all(row['route_edges'] == ['approach', 'shared'] and row['wait_time_s'] > 0 for row in blocked)

    next(node for node in payload['nodes'] if node['id'] == 'D')['y'] = 2
    fleet = registry.register(payload, overwrite=True)
    a, b, c = _verified(compare_ab_planners(fleet.spec, 'A', 'B',
                                           background_reservations=[dict(edge_id='shared', start_s=11, end_s=51)]))
    assert a['route_edges'] == b['route_edges'] == ['approach', 'shared']
    assert c['route_edges'] == ['detour_in', 'detour_out'] and c['congestion_cost_s'] > 0
    assert c['total_time_s'] > b['total_time_s']  # priced routing is not mislabeled as earliest arrival


def test_follow_reservation_uses_direction_and_blocks_unsafe_origin_wait(templates):
    payload = templates['sample_fleet_depot']
    payload['nodes'] = [dict(id='A', x=0, y=0), dict(id='B', x=10, y=0)]
    payload['edges'] = [dict(id='lane', source='A', target='B', width_m=2, traffic_rule='FOLLOW',
                             two_way=True, headway_s=2, capacity=2)]
    payload['parking_nodes'] = []
    payload['safe_wait_nodes'] = {'A': 1}
    payload['declared_tier'] = 'NAVIGATION_MAP'
    payload['conflict_locks'] = []
    spec = inspect_custom_map(payload).spec
    row = dict(edge_id='lane', start_s=0, end_s=10)
    same = _verified(compare_ab_planners(spec, 'A', 'B', background_reservations=[row]))
    reverse = _verified(compare_ab_planners(spec, 'A', 'B',
                                            background_reservations=[dict(row, source='B', target='A')]))
    assert all(result['wait_time_s'] == 2 for result in same[:2])
    assert all(result['wait_time_s'] >= 11 for result in reverse)
    occupied = compare_ab_planners(spec, 'A', 'B', background_reservations=[row, dict(node_id='A', start_s=0, end_s=1)])
    assert occupied['reachable'] and not any(row['g3_verified'] for row in occupied['results'])
    with pytest.raises(ValueError, match='Unknown background edge'):
        compare_ab_planners(spec, 'A', 'B', background_reservations=[dict(row, edge_id='typo')])


def _cli(*args):
    run = subprocess.run([sys.executable, '-B', str(ROOT / 'tools/scout_mini_ab_commissioning.py'), *map(str, args)],
                         cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding='utf-8',
                         timeout=45, env=os.environ | dict(PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1',
                                                          OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1',
                                                          MKL_NUM_THREADS='1'))
    assert run.stdout, run.stderr
    audit = json.loads(run.stdout)
    assert audit['actuation_enabled'] is False and audit['validation_tier'] == TIER
    assert audit['physical_validation'] is False
    return run.returncode, audit


def test_scout_twin_tcp_cli_delivers_receipt_with_separate_worker(tmp_path):
    path = tmp_path / 'audit.json'
    code, audit = _cli('--mode', 'twin_loopback', '--json-out', path)
    assert code == 0 and audit['passed'] and audit['simulation_only']
    assert audit == json.loads(path.read_text(encoding='utf-8'))
    assert audit['transport'] == 'local_tcp_jsonlines' and audit['worker_pid'] != audit['bridge_pid']
    assert audit['se2_residual_m'] <= .05 and audit['wire_schema_validation_rate'] == 1
    assert audit['vda_orders_sent'] == audit['nav2_goals_sent'] == 2
    assert audit['vda_states_received'] == audit['nav2_feedback_received'] > 20
    assert audit['arrival_verified'] and audit['arrival_receipt']['wms_status'] == 'RECEIVED'
    assert audit['hold_reason'] is None and max(audit['dock_alignment_m'].values()) <= .15


@pytest.fixture
def manifest():
    return dict(command_interface='ros2', calibration=dict(map_frame='site_graph', world_frame='map', landmarks=[
        dict(map_xy_m=[0, 0], world_xy_m=[10, 20]),
        dict(map_xy_m=[4, 0], world_xy_m=[10, 24]),
        dict(map_xy_m=[0, 4], world_xy_m=[6, 20]),
    ], check_landmark=dict(map_xy_m=[4, 4], world_xy_m=[6, 24])), waypoints={
        'A': dict(node_id='start_bay', map_xy_m=[1, 1], map_yaw_rad=0),
        'B': dict(node_id='arrival_bay', map_xy_m=[3, 1], map_yaw_rad=0),
    }, ros2=dict(namespace='/scout_mini', domain_id=21, frame_id='map'))


def test_scout_dry_manifest_and_explicit_flag_refusal(tmp_path, manifest):
    path = tmp_path / 'preflight.json'
    path.write_text(json.dumps(manifest), encoding='utf8')
    code, audit = _cli('--mode', 'dry_run_manifest', '--manifest', path)
    assert code == 0 and audit['passed'] and not audit['dispatch_attempted'] and not audit['network_checked']
    assert not audit['arrival_verified']
    assert audit['waypoints']['B']['world_xy_m'] == pytest.approx([9, 23])
    assert audit['waypoints']['B']['world_yaw_rad'] == pytest.approx(1.57079632679)
    assert audit['calibration']['check_landmark_residual_m'] <= .05
    assert audit['config']['ros2']['action'] == '/scout_mini/navigate_through_poses'
    code, audit = _cli('--mode', 'dry_run_manifest', '--manifest', path, '--i-confirm-onsite-estop-and-safety-signoff')
    assert code != 0 and not audit['passed'] and 'Live actuation refused' in audit['error']
    manifest['calibration']['check_landmark']['world_xy_m'] = [6, 25]
    path.write_text(json.dumps(manifest), encoding='utf8')
    code, audit = _cli('--mode', 'dry_run_manifest', '--manifest', path)
    assert code != 0 and not audit['passed'] and 'check_landmark' in audit['error']


def test_scout_mqtt_validates_local_config_without_contacting_broker(tmp_path, manifest, monkeypatch):
    manifest['command_interface'] = 'mqtt'
    manifest['mqtt'] = dict(host='192.0.2.9', port=8883, tls=True, ca_file='root.pem', map_id='map',
                            manufacturer='SCOUT', serial_number='mini1',
                            username_env='SITE_MQTT_USER', password_env='SITE_MQTT_PASSWORD')
    path = tmp_path / 'mqtt.json'
    path.write_text(json.dumps(manifest), encoding='utf8')
    with pytest.raises(ValueError, match='ca_file'):
        scout.dry_run_manifest(path)
    calls = []
    monkeypatch.setattr(scout.ssl, 'create_default_context', lambda *, cafile: calls.append(Path(cafile)))
    audit = scout.dry_run_manifest(path)
    assert calls == [tmp_path / 'root.pem']
    assert audit['config']['mqtt']['order_topic'] == 'uagv/v2/SCOUT/mini1/order'
    assert not audit['config']['mqtt']['credential_values_checked'] and not audit['network_checked']
    assert audit['actuation_enabled'] is False and audit['validation_tier'] == TIER


def test_opposed_exclusive_follow_upload_is_rejected(templates):
    from dataclasses import replace
    from amr_sched.unified_runtime.custom_map_registry import _ab_graph

    payload = templates['sample_fleet_depot']
    spec = inspect_custom_map(payload).spec
    e = dict(id='A-J', source='A', target='J', two_way=False, width_m=2, physical_path_id='common',
             traffic_rule='EXCLUSIVE')
    opposite = dict(e, id='J-A', source='J', target='A', traffic_rule='FOLLOW', headway_s=1, capacity=2)
    payload['edges'] = [e, opposite]
    payload.pop('conflict_locks')
    rejected = inspect_custom_map(payload)
    assert not rejected.accepted and rejected.spec is None and rejected.maturity is None
    assert any('contradictory EXCLUSIVE and FOLLOW' in error for error in rejected.validation_errors)
    with pytest.raises(ValueError, match='Contradictory EXCLUSIVE and FOLLOW'):
        _ab_graph(replace(spec, edges=(e, opposite)), 'standard', None, set())


def test_canonical_crossing_requires_pairwise_lock():
    nodes = [dict(id=k, x=x, y=y) for k, x, y in [('a', 0, 0), ('b', 8, 8), ('c', 0, 8), ('d', 8, 0)]]
    paths = [('ab', 'a', 'b'), ('cd', 'c', 'd'), ('ac', 'a', 'c')]
    edges = [dict(id=p, physical_path_id=p, source=a, target=b, two_way=True, width_m=2) for p, a, b in paths]
    groups = [dict(id=p, physical_path_ids=[p], lock_mode='exclusive_lock') for p, _, _ in paths]
    payload = dict(scenario_id='crossing-test', declared_tier='FLEET_MAP', parking_nodes={'a': 1},
                   G2=dict(nodes=nodes, edges=edges, vehicle_classes=[dict(id='v', width_m=1, speed_mps=1)]),
                   G3=dict(resources=groups))
    inspected = inspect_custom_map(payload)
    assert not inspected.accepted and 'conflict_locks' in inspected.missing_for_fleet
    payload['G3']['conflict_pairs'] = [['ab', 'cd']]
    assert inspect_custom_map(payload).maturity == 'MV3' and inspect_custom_map(payload).accepted


def test_safe_wait_without_resident_parking_cannot_earn_mv3(templates):
    payload = templates['sample_fleet_depot']
    payload['parking_nodes'] = []
    inspected = inspect_custom_map(payload)
    assert not inspected.accepted and inspected.maturity == 'MV2'
    assert any('reachable authored parking' in text for text in inspected.validation_errors)
