"""Verify v2.13.0 decisions, guided console workflows, and blind custody."""

from collections import Counter
import json
from hashlib import sha256
from pathlib import Path
import subprocess
import sys

import pytest

from Tests.test_unified_console_ui import PlaywrightError, console_server, expect, sync_playwright
from Tests.test_unified_web_api import advance, client, launch  # noqa: F401
from amr_sched.unified_runtime import ie_workbench
from amr_sched.unified_runtime.authority import ThreeLayerFingerprint
from amr_sched.unified_runtime.ie_workbench import SCHEMA, analyze_ie_decision, canonical_sha256, render_ie_decision_markdown
from amr_sched.unified_runtime.map_maturity import HIL_BOUNDARY
from amr_sched.unified_runtime.scenario_loader import load_scenario
from experiments.v2130_core_sched_ie import finalize_v2130 as finalizer
from experiments.v2130_core_sched_ie import run_wp2_blind_v2130 as blind
from web import server


@pytest.mark.parametrize(('name', 'maturity', 'slots', 'cap', 'candidates'), [
    ('railway03_slp', 'MV5', 24, 24, [12, 19, 20, 24, 25]),
    ('railway01', 'MV3', 2, 2, [1, 2, 19]),
    ('railway02', 'MV2', 0, 0, [1, 24]),
    ('Workshop-F', 'MV4', 128, 116, [100, 116, 117]),
])
def test_ie_map_decisions(name, maturity, slots, cap, candidates):
    """Use immutable authored maps and retain the strict-A0 fleet limits."""
    spec = load_scenario(name)
    fingerprint = ThreeLayerFingerprint.from_scenario(spec)
    report = analyze_ie_decision(spec, fleet_candidates=candidates)
    assert report['schema'] == SCHEMA
    assert report['maturity']['level'] == maturity
    assert report['maturity']['authored_parking_slots'] == slots
    assert report['maturity']['authored_fleet_cap'] == cap
    assert report['maturity']['production_ready'] == (maturity == 'MV5')
    assert report['hardware_boundary'] == HIL_BOUNDARY and report['actuation_enabled'] is False
    assert report['legal_fleet_candidates'] == [n for n in candidates if n <= cap]
    assert report['attribution_scope'] == 'diagnostic' and len(report['bottlenecks']) == 5
    assert report['recommendation_scope'] == 'stationary_transport_upper_bound_screening'
    assert all(0 <= row['score'] <= 1 for row in report['bottlenecks'])
    assert report['primary_bottleneck'] == report['bottlenecks'][0]['id']
    assert report['capacity']['u1_jph'] >= report['capacity']['u2_jph'] >= 0
    assert ThreeLayerFingerprint.from_scenario(spec) == fingerprint
    if name == 'railway02':
        assert report['recommendations'][0]['code'] == 'SITE_PARKING_REQUIRED'
        assert report['ranked_configurations'] == [] and report['recommended_configuration'] is None
    if name == 'railway03_slp':
        assert report['recommended_configuration']['policy']['enable_core_sched_joint']
        assert any(row['id'] == 'fleet_oversaturation' and row['evidence']['exceeds_knee'] for row in report['bottlenecks'])
        assert report == analyze_ie_decision(name, fleet_candidates=reversed(candidates))
        markdown = render_ie_decision_markdown(report)
        assert report['content_sha256'] == canonical_sha256({k: v for k, v in report.items() if k != 'content_sha256'})
        assert markdown == render_ie_decision_markdown(json.loads(json.dumps(report)))
        selected_fleet = report['recommended_configuration']['fleet_size']
        assert (f'Recommended configuration rank **1** (N = {selected_fleet})\n\n'
                f"{report['screening_disclaimer']}") in markdown
        assert 'N in {19, 20, 24}' in report['screening_disclaimer']
        assert HIL_BOUNDARY in markdown and 'actuation_enabled=false' in markdown
    if name == 'Workshop-F':
        assert report['capacity']['u_tight_jph'] > 0
        assert len(report['ranked_configurations'][0]['class_mix']) == 5


def test_ie_routes_and_registered_map(client):
    """Preserve one response schema and identical export bytes for a registered upload."""
    payload = next(row for row in server.CustomMapRegistry.get_sample_templates().values() if row['declared_tier'] == 'FLEET_MAP')
    register = client.post('/api/maps/register', json={'payload': payload, 'declared_tier': 'FLEET_MAP'})
    assert register.status_code == 200, register.text
    options = {'scenario_id': register.json()['map_id'], 'target_wagons_per_day': 42, 'target_turnaround_min': 120.,
               'shift_hours': 16, 'fleet_candidates': [1, 2]}
    analyzed = client.post('/api/ie/analyze', json=options)
    assert analyzed.status_code == 200, analyzed.text
    report = analyzed.json()
    assert report['maturity']['level'] == 'MV3' and report['maturity']['authored_parking_slots'] == 1
    assert report['legal_fleet_candidates'] == [1]
    assert report['ranked_configurations'][0]['class_mix'] == {'standard': 1}
    for format_name in ('json', 'markdown'):
        exported = client.post('/api/ie/report', json={**options, 'format': format_name}).json()
        assert exported == dict(report=report, markdown=render_ie_decision_markdown(report), content_sha256=report['content_sha256'])
    assert client.post('/api/ie/analyze', json={'scenario_id': 'unknown'}).status_code == 404
    assert client.post('/api/ie/analyze', json={'scenario_id': 'custom:unknown'}).status_code == 404
    overflow = client.post('/api/ie/analyze', content='{"scenario_id":"railway02","target_turnaround_min":1e999}',
                           headers={'Content-Type': 'application/json'})
    assert overflow.status_code == 422
    for invalid in ({'target_wagons_per_day': 0}, {'target_turnaround_min': -1}, {'target_turnaround_min': True},
                    {'shift_hours': 12}, {'fleet_candidates': [False]}, {'fleet_candidates': [0]}):
        assert client.post('/api/ie/analyze', json=options | invalid).status_code == 422


def test_showcase_and_joint_telemetry(client):
    """Verify opt-in variants and the same live, saved and replayed telemetry."""
    manifest = client.get('/api/demos').json()
    demos = {row['id']: row for row in manifest['demos']}
    assert list(demos) == ['demo_onboarding_ab', 'demo_ie_sizing', 'demo_railway03_core_sched',
                           'demo_100agv_concurrency', 'demo_hil_recovery']
    assert {row['workbench'] for row in demos.values()} == {'workshop', 'engineering', 'production', 'fleet', 'analytics'}
    assert all(row['actuation_enabled'] is False and row['hardware_boundary'] == HIL_BOUNDARY for row in demos.values())
    assert demos['demo_100agv_concurrency']['preset']['n_agvs'] == 100
    body = dict(layout='railway03_slp', n_agvs=19, n_tasks=2, model_preset='M2-Ext', speed=0)
    for extra in ({}, {'enable_core_sched_joint': False}, {'enable_core_sched_joint': True},
                  {'enable_core_sched_joint': True, 'core_sched_variant': 'S3_M1_M2_M3_Kitting'}):
        run = launch(client, **body, **extra)
        sid = run['session_id']
        frame = advance(run, 60)
        assert frame['actuation_enabled'] is False and frame['hil_boundary'] == HIL_BOUNDARY
        audit = frame['core_sched_joint']
        assert bool(audit) == extra.get('enable_core_sched_joint', False)
        if audit:
            assert audit['variant'] == extra.get('core_sched_variant', 'S1_M1_Governor')
            assert audit['home_dispatch_deferrals'] >= 0 and 0 <= audit['wait_share'] <= 1
        status = client.get('/api/status', params={'session_id': sid}).json()
        assert status['core_sched_joint'] == audit
        frames = client.get(f'/api/runs/{sid}/replay').json()['frames']
        assert frames[-1]['core_sched_joint'] == audit and frames[-1]['actuation_enabled'] is False
        replay = client.post('/api/run', json={'mode': 'OFFLINE_REPLAY', 'replay_run_id': sid}).json()
        assert replay['frame']['core_sched_joint'] == run['frame']['core_sched_joint']
    assert client.post('/api/run', json=body | {'core_sched_variant': 'unknown'}).status_code == 422


@pytest.mark.parametrize('route', ['/api/run', '/api/sessions'])
@pytest.mark.parametrize(('options', 'error'), [
    (dict(layout='railway02', n_agvs=4), 'fleet sessions require MV3'),
    (dict(layout='railway03_slp', n_agvs=25, model_preset='M2-Ext'), '24 slots available'),
    (dict(layout='railway03_slp', n_agvs=19, model_preset='M2-Ext'), None),
    (dict(layout='railway03_slp', n_agvs=19, authority_level='A1_FIXED_TRAFFIC_ORG'), 'requires A0_FIXED_STRICT'),
    (dict(layout='railway03_slp', n_agvs=19, authority_level='A2_LAYOUT_CODESIGN'),
     'CoRe-Sched joint optimization requires strict A0 fixed-layout authority, not A2 co-design'),
])
def test_live_joint_requires_strict_a0_authored_fleet(client, route, options, error):
    response = client.post(route, json=dict(enable_core_sched_joint=True, speed=0, n_tasks=2, **options))
    assert response.status_code == (422 if error else 200), response.text
    if error:
        assert error in response.json()['detail']
    else:
        frame = response.json()['frame']
        assert frame['authority_level'] == 'A0_FIXED_STRICT'
        assert frame['core_sched_joint']['enabled']


def test_blind_manifest_canonical_and_mutation_rejection(tmp_path):
    """Seal executable sources and native DLLs while allowing post-run doc/test updates."""
    root = tmp_path / 'repo'
    root.mkdir()
    subprocess.run(['git', 'init', '-q', str(root)], check=True, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    project = root / 'pyproject.toml'
    project.write_bytes(b'[project]\nversion = "2.13.0"\n')
    source = root / 'amr_sched' / 'logic.py'
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(b'"""Example."""\nvalue = 1\n')
    notes = root / 'docs' / 'notes.md'
    notes.parent.mkdir(parents=True, exist_ok=True)
    notes.write_bytes(b'# Notes\n')
    helper = root / 'tools' / 'helper.py'
    helper.parent.mkdir()
    helper.write_bytes(b'value = 1\n')
    web_source = root / 'web' / 'server.py'
    web_source.parent.mkdir()
    web_source.write_bytes(b'value = 1\n')
    subprocess.run(
        ['git', '-C', str(root), 'add', 'pyproject.toml', 'amr_sched', 'docs', 'tools', 'web'],
        check=True, capture_output=True, stdin=subprocess.DEVNULL,
    )
    for native in blind.NATIVES:
        path = root / native
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'dummy\r\nrelease')
    ignored = root / 'crates' / 'target' / 'release' / 'deps' / 'copy.dll'
    ignored.parent.mkdir()
    ignored.write_bytes(b'ignored')
    frozen = blind._seal(tmp_path / blind.FREEZE, blind.algorithm_manifest(root))
    assert frozen['files']['amr_sched/logic.py']['encoding'] == 'lf_canonical_utf8'
    assert frozen['files']['tools/helper.py']['encoding'] == 'lf_canonical_utf8'
    assert 'docs/notes.md' not in frozen['files'] and 'web/server.py' not in frozen['files']
    assert all(frozen['files'][name]['encoding'] == 'raw_bytes' for name in blind.NATIVES)
    notes.write_bytes(b'# Updated post-run release notes\n')
    web_source.write_bytes(b'value = 2\n')
    assert blind._verified_freeze(tmp_path, root) == frozen
    helper.write_bytes(b'value = 2\n')
    with pytest.raises(ValueError, match='changed after freeze'):
        blind._verified_freeze(tmp_path, root)
    helper.write_bytes(b'value = 1\n')
    source.write_bytes(source.read_bytes().replace(b'\n', b'\r\n'))
    assert blind._verified_freeze(tmp_path, root) == frozen
    source.write_bytes(b'"""Example."""\nvalue = 2\n')
    with pytest.raises(ValueError, match='changed after freeze'):
        blind._verified_freeze(tmp_path, root)
    source.write_bytes(b'"""Example."""\nvalue = 1\n')
    (root / blind.NATIVES[0]).write_bytes(b'dummy\nrelease')
    with pytest.raises(ValueError, match='changed after freeze'):
        blind._verified_freeze(tmp_path, root)


def _unified_workspace_natives() -> tuple[str, ...]:
    if sys.platform == 'win32':
        return (
            'crates/target/release/adaptive_traffic_core.dll',
            'crates/target/release/reservation_core.dll',
            'crates/target/release/spacetime_planner.dll',
        )
    if sys.platform == 'darwin':
        return (
            'crates/target/release/libadaptive_traffic_core.dylib',
            'crates/target/release/libreservation_core.dylib',
            'crates/target/release/libspacetime_planner.dylib',
        )
    return (
        'crates/target/release/libadaptive_traffic_core.so',
        'crates/target/release/libreservation_core.so',
        'crates/target/release/libspacetime_planner.so',
    )


def test_v2130_sealed_blind_custody_and_report_reproducibility(monkeypatch):
    freeze = blind._read(blind.HERE / blind.FREEZE)
    unified_natives = _unified_workspace_natives()
    with monkeypatch.context() as patch:
        patch.setattr(blind, 'VERSION', '2.15.0')
        patch.setattr(blind, 'NATIVES', unified_natives)
        live = blind.algorithm_manifest()
    pinned = {
        'amr_sched/algorithms/adaptive_servo_dock.py': 'a1bf7378e1c09725b757beceaa20e4c48ecdb5063b79eeb9ef13182656a73ed2',
        'amr_sched/algorithms/core_sched_joint.py': 'b1c8a8d50b5c149813ac4bc306c04d7d893059d4c048342090c1ecd191560902',
        'amr_sched/algorithms/deta.py': 'af89ccf1d0d4660a2c31e4af836bcf6fdbb8b07949f4b44f2be44f9ad9c5702f',
        'amr_sched/algorithms/headway_cbf.py': 'f4c84fd7d5545557a2badfcf65ce7381f515d936c4b9c3d328c21811b08e9879',
        'amr_sched/algorithms/online_crc_lns.py': '653adb076c585186e397a351e4bc991f4732662fb2bec1d6447921cda536feb4',
        'amr_sched/cvcr/transaction.py': '0ce03fe48f6b327840c3550e89c7c15f576146645356a10cdaf1f85a07a1296d',
        'amr_sched/live.py': '0f5acf5e906cc6c97c5f6d596d7bcac5c9827e13be4673953e898a002da1c213',
        'amr_sched/planners/rust_sipp_planner.py': '8dfdcb58037da4469010059a2cfbaa8479caf59831ee290d7f2e912c049c90e8',
        'amr_sched/planners/rust_spacetime_astar.py': '10fb15670bbfb26e5be419bfb1ea8ef8ce28478e06997bfc307e1b2d4011c80e',
        'amr_sched/platform/contracts.py': '29a8584f1f4428bbfe78583bb2eef1baa4a87bf03f3bfcc7caed353e11e730a7',
        'amr_sched/platform/registry.py': 'ad36f55b892af86f457454ed02f7200edfc1ed9141df20d0bf6e4743d02f5d09',
        'amr_sched/rust_reservation.py': '0668dc05c8c6e61a179cdab7557043ec880845e960cc3fa071e10dde30eaddf8',
        'amr_sched/unified_runtime/_adaptive_traffic_native.py': '8af6e87ecf127e07b4ee749cbd2a5f755393da20240d6ac905cb7b594c7c3651',
        'amr_sched/unified_runtime/custody.py': '264fbf2eceb38a35eebcc2739f02856808515a6f920e43605b332ec850e8bb96',
        'amr_sched/unified_runtime/cvcr_bridge.py': 'a3e66be9b8a1dee9d9caeff538f3ce2da3ce6bb51ac4118e7762cc027932c202',
        'amr_sched/unified_runtime/dynamic_recovery.py': '88d92d15eadb3c73180e36499bb1a7da381143faf714a24b622448dc4fcc6736',
        'amr_sched/unified_runtime/hil_transport.py': '0b1d7c918ebc8ed061f071c5752ace513d7c8a52f242dd335f5b85fea6d6ea7d',
        'amr_sched/unified_runtime/ie_workbench.py': 'a9da16fdfc77a5a7eb521bc75372dcb2570f61125fb6914758a7adbe5e986e3f',
        'amr_sched/unified_runtime/physical_closed_loop.py': 'bcddef31dc7513f232cc180b671610ac2ff8ad53cee35e832a3f47e7abd91220',
        'amr_sched/unified_runtime/production_ceiling.py': '87bad5d12dea6b8f82ac98e96fdafc48b73b770b6c668191a669603cd3470313',
        'amr_sched/unified_runtime/rf_mars_engine.py': 'f2eb961b86abe95f87e6b4b3e1f1991f5193beadbc0797760f63634a69e760a9',
        'amr_sched/unified_runtime/session.py': 'e459b10d6415b7d48d1a9ee45b09546337b339ba28c644cd6a82e774d10e9c7c',
        'crates/Cargo.lock': 'e1312c8684a5c2aa7f7584fa3f8023f89766ba48032a8d7b8986d0a550542b74',
        'crates/Cargo.toml': 'c038df080a869901ab1ce69c03a7f9c91c3d19168f49f717549ea50e227b7843',
        'crates/adaptive_traffic_core/Cargo.toml': '7a8b941cfe188872ac1fe45a68fbceb23a69f1914cf3f6c5322fc6aaef6a8533',
        'crates/adaptive_traffic_core/src/ffi.rs': 'c9eeca3ace9101878bd5025cc2179ba437323d43777e8ff3585a0aaedde5b45a',
        'crates/adaptive_traffic_core/src/phys_shield.rs': 'dccea41e113e0add0b39ef260ecd635baed3ec92c59862975c1491728192a6a3',
        'crates/reservation_core/src/ffi.rs': 'a7173296ed7160233b86d674435faf0b20aac04379c0c1d82d59b0cfa8b6f4b8',
        'crates/spacetime_planner/src/ffi.rs': 'f1a8f99e9fc6297b04870025c1a421edb53c65fde2b89e61c580845afbd70935',
        'pyproject.toml': '0b51934fce479f3c1baf0e4d1730633f597130acdf6b917a2e4143d0a9982e52',
        'tools/live_bridge/live_bridge.py': '4d386984af93f7b5b41d2f721db3f044dbdb46f8277c788e4d2995b4d02fc123',
        'tools/verify_benchmark_assets.py': 'fc3a209223ef96e878e4d1f994c550a1f7eb663c03c797018be30850300a1bdb',
    }
    native_exts = {'.dll', '.so', '.dylib'}
    non_native_freeze = {k: v for k, v in freeze['files'].items() if Path(k).suffix.lower() not in native_exts}
    non_native_live = {k: v for k, v in live['files'].items() if Path(k).suffix.lower() not in native_exts}
    assert non_native_freeze.keys() == non_native_live.keys()
    drift = {name: record for name, record in non_native_live.items() if non_native_freeze.get(name) != record}
    assert drift == {name: dict(encoding='lf_canonical_utf8', sha256=sha) for name, sha in pinned.items()}
    assert {name for name in live['files'] if Path(name).suffix.lower() in native_exts} == set(unified_natives)
    if sys.platform == 'win32':
        v2150_dlls = {
            'crates/target/release/adaptive_traffic_core.dll':
                dict(encoding='raw_bytes', sha256='93ee2da514c74faa325f012544ccfcc34153c24fa15f21633a061b23b9da554e'),
            'crates/target/release/reservation_core.dll':
                dict(encoding='raw_bytes', sha256='68cee3048bacbb3da7028e3fbef9305e68a99795716777f39adb39520dfa1f7f'),
            'crates/target/release/spacetime_planner.dll':
                dict(encoding='raw_bytes', sha256='51da650602a10842ce4993ba3958f8792ea3496c842af7ab27fef1e35bddaeef'),
        }
        assert {name: live['files'][name] for name in unified_natives} == v2150_dlls
    assert 'tools/wheelset_scene/whole_line_runtime.py' in freeze['files']

    protocol = blind._read(blind.HERE / blind.PROTOCOL)
    assert protocol['protocol_sha256'] == blind.digest({k: v for k, v in protocol.items() if k != 'protocol_sha256'})
    live_protocol = blind._protocol(freeze, False)
    assert {k: v for k, v in protocol.items() if k not in ('controller_config', 'protocol_sha256')} == {
        k: v for k, v in live_protocol.items() if k not in ('controller_config', 'protocol_sha256')
    }
    v2140_default_off = {
        'enable_slack_station_v2': False,
        'enable_branch_dispatch_v2': False,
        'enable_residual_scarcity_v2': False,
        'enable_two_tier_trunk_v2': False,
        'noncritical_departure_wait_s': 30,
        'noncritical_slack_threshold_s': 2700,
        'noncritical_trunk_busy_cap': 4,
    }
    assert live_protocol['controller_config'] == (protocol['controller_config'] | v2140_default_off)
    assert protocol['mode'] == 'BLIND' and protocol['assignment_count'] == 620
    dev = blind.validate_development(blind.HERE / blind.DEV, freeze)
    stored = blind._read(blind.HERE / blind.BLIND)
    historical_shield = freeze['files']['crates/adaptive_traffic_core/target/release/adaptive_traffic_core.dll']['sha256']
    if sys.platform == 'win32':
        assert blind._registered_shield_sha256() == '93ee2da514c74faa325f012544ccfcc34153c24fa15f21633a061b23b9da554e'
    with monkeypatch.context() as patch:
        patch.setattr(blind, '_registered_shield_sha256', lambda: historical_shield)
        assert stored == json.loads(json.dumps(blind.confirmation_artifact(protocol, stored['runs'])))
    assert stored['execution_count'] == 620 and stored['paired_cohort_count'] == 155
    assert stored['safety_totals'] == dict.fromkeys(blind.SAFETY, 0) and stored['bound_inversions'] == []
    primary = [claim for claim in stored['claims'] if claim['primary']]
    assert len(primary) == 42 and sum(claim['passed'] for claim in primary) == 38
    raw = (blind.HERE / blind.REPORT).read_bytes()
    assert b'\r' not in raw
    historical_tail = raw.split(b'\n## IE Decision Workbench\n', 1)[1]
    rendered = finalizer._render(freeze, protocol, stored, dev).encode('utf-8')
    assert raw.split(b'\n## IE Decision Workbench\n', 1)[0] == rendered.split(b'\n## IE Decision Workbench\n', 1)[0]
    assert sha256(historical_tail).hexdigest() == '4ea4a0855e26b2e1689a82fa0c4e6153f5d5052d09107c244a337a473c70e219'
    assert rendered.split(b'\n## IE Decision Workbench\n', 1)[1] != historical_tail


def test_blind_registration_counts_and_margin_tests():
    """Check production registration without executing any registered blind case."""
    protocol = blind._protocol({'algorithm_sha256': '0' * 64}, False)
    cases = protocol['assignments']
    steady = [row for row in cases if row['shock'] == 'steady']
    assert len(cases) == 620 and len({blind.digest(row) for row in cases}) == 620
    assert set(row['seed'] for row in steady) == set(range(13101, 13121))
    assert Counter(row['arm'] for row in steady) == dict.fromkeys(blind.CORE_ARMS, 140) | dict.fromkeys((blind.CLASSIC, blind.FULL), 70)
    assert Counter(row['shock'] for row in cases if row['shock'] != 'steady') == dict.fromkeys(blind.SHOCKS, 20)
    assert set(blind.SMOKE_SEEDS).isdisjoint(blind.BLIND_SEEDS)
    with pytest.raises(ValueError, match='outside the registered panel'):
        blind._run_assignment(cases[0], True)
    stats = blind._comparison([(i, {'metric': 1}, {'metric': 0}) for i in range(4)], 'metric', 1, 0.)
    assert stats['exact_p'] == 1 / 16 and stats['wilcoxon']['exact_p'] == 2 / 16


@pytest.fixture(scope='module')
def governor_smoke_evidence():
    protocol = blind._protocol({'algorithm_sha256': '0' * 64}, True)
    case = next(case for case in protocol['assignments'] if case['arm'] == blind.GOVERNOR and case['shock'] == 'steady')
    row = blind._run_assignment(case, True)
    protocol = dict(protocol, assignments=[case], assignment_count=1)
    assert blind.confirmation_artifact(protocol, [row])['execution_count'] == 1
    return protocol, row


@pytest.mark.parametrize(('field', 'value', 'error'), [
    ('demand_sha256', '0' * 64, 'Registered demand SHA-256 mismatch'),
    ('shield_sha256', 'unverified', 'Registered planar shield SHA-256 mismatch'),
    ('overflow_berths', 9, 'Invalid authored parking evidence'),
    ('replan_count', -1, 'Invalid M4 replan count'),
    ('replan_count', 1, 'Invalid M4 replan count'),
    ('replan_count', False, 'Invalid M4 replan count'),
])
def test_confirmation_rejects_forged_runtime_evidence(governor_smoke_evidence, field, value, error):
    protocol, row = governor_smoke_evidence
    invalid = dict(row, joint_at_shift=dict(row['joint_at_shift'], replan_count=value)) if field == 'replan_count' else {
        **row, field: value,
    }
    with pytest.raises(ValueError, match=error):
        blind.confirmation_artifact(protocol, [invalid])


def test_blind_cli_smoke_and_finalizer(tmp_path, monkeypatch):
    """Execute only disjoint temporary seeds, resume checkpoints, and verify byte parity."""
    natives_repr = repr(_unified_workspace_natives())
    code = f"import sys; from experiments.v2130_core_sched_ie import run_wp2_blind_v2130 as b; b.VERSION='2.15.0'; b.NATIVES={natives_repr}; b.main()"
    command = [sys.executable, '-c', code, '--smoke', '--out-dir', str(tmp_path)]
    first = subprocess.run(command, check=True, capture_output=True, text=True, timeout=360, stdin=subprocess.DEVNULL)
    assert len(first.stdout.splitlines()) == 18
    artifact = blind._read(tmp_path / blind.BLIND)
    assert artifact['mode'] == 'SMOKE' and artifact['execution_count'] == 17
    assert {row['seed'] for row in artifact['runs']} == set(blind.SMOKE_SEEDS)
    assert all(v == 0 for v in artifact['safety_totals'].values()) and artifact['bound_inversions'] == []
    assert len(list((tmp_path / blind.CHECKPOINTS).glob('*.json'))) == 17
    second = subprocess.run(command, check=True, capture_output=True, text=True, timeout=90, stdin=subprocess.DEVNULL)
    assert second.stdout.splitlines() == first.stdout.splitlines()[-1:]
    final_code = f"from experiments.v2130_core_sched_ie import run_wp2_blind_v2130 as b; from experiments.v2130_core_sched_ie import finalize_v2130 as f; b.VERSION='2.15.0'; b.NATIVES={natives_repr}; f.main()"
    finalize = [sys.executable, '-c', final_code, '--smoke', '--out-dir', str(tmp_path)]
    subprocess.run(finalize, check=True, capture_output=True, text=True, timeout=90, stdin=subprocess.DEVNULL)
    path = tmp_path / blind.REPORT
    markdown = path.read_bytes()
    assert b'Panel `SMOKE`' in markdown and b'actuation_enabled=false' in markdown and b'\r' not in markdown
    monkeypatch.setattr(blind, 'VERSION', '2.15.0')
    monkeypatch.setattr(blind, 'NATIVES', _unified_workspace_natives())
    assert finalizer.finalize(tmp_path, smoke=True).read_bytes() == markdown
    assert b'local, stage-ordered SHA-256 content custody' in markdown
    assert b'`arrival_compliance_noninferiority` (margin=-0.015, -1.5 pp)' in markdown
    assert b'recorded 0 M4 replans through shift end' in markdown and b'411.45 ms' in markdown
    assert b'screening outputs pending timed production validation' in markdown
    disclaimer = analyze_ie_decision('railway03_slp', fleet_candidates=(12, 19, 20, 24))['screening_disclaimer']
    ie_section = markdown.split(b'## IE Decision Workbench', 1)[1]
    assert disclaimer.encode('utf-8') in ie_section

    protocol = blind._read(tmp_path / blind.PROTOCOL)
    row, *remaining = artifact['runs']
    invalid = dict(row, completed_wagons=-1, within_3h_from_arrival_rate=1.5)
    with pytest.raises(ValueError, match='Production endpoints disagree with wagon outcomes'):
        blind.confirmation_artifact(protocol, [invalid, *remaining])
    invalid = dict(row, ceiling=dict(row['ceiling'], max_completed_wagons_ub=row['eligible_wagons'] + 1))
    with pytest.raises(ValueError, match='Physical ceiling bounds disagree with their cuts'):
        blind.confirmation_artifact(protocol, [invalid, *remaining])
    outcome, *other_outcomes = row['wagon_outcomes']
    invalid = dict(row, wagon_outcomes=[dict(outcome, completed_s=row['observed_through_s'] + 1), *other_outcomes])
    with pytest.raises(ValueError, match='timestamp outside the observation cut'):
        blind.confirmation_artifact(protocol, [invalid, *remaining])

    artifact['claims'][0]['exact_p'] = -1
    (tmp_path / blind.BLIND).write_text(json.dumps(artifact), encoding='utf-8')
    with pytest.raises(ValueError, match='custody or inference'):
        finalizer.finalize(tmp_path, smoke=True)
    assert path.read_bytes() == markdown


@pytest.mark.parametrize('language', ['en', 'zh'])
def test_flagship_ui(tmp_path, monkeypatch, language):
    """Exercise all workbenches, demo presets, exports and G4 on live Uvicorn."""
    if sync_playwright is None:
        pytest.skip('Playwright is unavailable')
    monkeypatch.setattr(server.app.state, 'custom_map_registry', server.CustomMapRegistry(tmp_path / 'maps'))
    monkeypatch.setattr(ie_workbench, 'ROOT', tmp_path)
    artifact = tmp_path / 'experiments/v2140_sota_frontier/p_v2140_blind_confirmation.json'
    artifact.parent.mkdir(parents=True)
    payload = dict(mode='BLIND', scenario='railway03_slp', authority='A0_FIXED_STRICT', preset='M2-Ext',
                   safety_totals=dict.fromkeys(blind.SAFETY, 0), bound_inversions=[], runs=[
                       dict(panel='primary', shock='steady', regime='R1', fleet=12, seed=seed, arm='G5_CoRe_v2',
                            eligible_wagons=50, completed_wagons=50, within_3h_from_arrival_rate=.96,
                            restricted_turnaround_from_arrival_s=8400, reservation_wait_share=.1)
                       for seed in range(20)])
    artifact.write_text(json.dumps(dict(payload, content_sha256=canonical_sha256(payload))), encoding='utf-8')
    with console_server(tmp_path / 'runs') as (url, _), sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
        except PlaywrightError:
            browser = playwright.chromium.launch(headless=True)
        with browser:
            page = browser.new_page(base_url=url, viewport={'width': 1550, 'height': 1010}, accept_downloads=True)
            page.add_init_script(f"localStorage.setItem('rf_mars_lang', '{language}')")
            console_errors, page_errors, http_errors, failures = [], [], [], []
            page.on('console', lambda msg: console_errors.append(msg.text) if msg.type == 'error' else None)
            page.on('pageerror', lambda error: page_errors.append(str(error)))
            page.on('response', lambda response: http_errors.append((response.status, response.url)) if response.status >= 400 else None)
            page.on('requestfailed', lambda request: failures.append((request.failure, request.url)))
            page.goto('/')
            expect(page.locator('html')).to_have_attribute('lang', 'en' if language == 'en' else 'zh-CN')
            workbenches = {'overview': '#fleet-map', 'workshop': '#map-onboarding', 'engineering': '#ie-workbench',
                           'production': '#enable-core-sched-joint', 'fleet': '[data-fleet-concurrency]', 'analytics': '#hil-loop'}
            for view, panel in workbenches.items():
                page.locator(f'[data-workbench-nav={view}]').click()
                expect(page.locator(f'main[data-workbench={view}] {panel}')).to_be_visible()
            page.locator('[data-workbench-nav=production]').click()
            expect(page.locator('#enable-core-sched-joint')).not_to_be_checked()
            for demo, view in [('demo_onboarding_ab', 'workshop'), ('demo_ie_sizing', 'engineering'),
                               ('demo_railway03_core_sched', 'production'), ('demo_100agv_concurrency', 'fleet'),
                               ('demo_hil_recovery', 'analytics')]:
                page.locator(f'[data-demo={demo}]').click()
                expect(page.locator(f'main[data-workbench={view}] {workbenches[view]}')).to_be_visible()
                if view == 'workshop':
                    expect(page.locator('#ab-metrics')).to_contain_text('T6_sgm_memir')
                if view == 'engineering':
                    expect(page.locator('[data-ie-maturity]')).to_have_text('MV5')
                    assert page.locator('#ie-workbench meter').count() == 5
                    disclaimer = page.locator('[data-ie-screening-disclaimer]')
                    expect(disclaimer).to_be_visible()
                    expect(disclaimer.locator('strong')).to_have_text('Screening scope' if language == 'en' else '初筛适用范围')
                    expect(disclaimer).to_contain_text('screening candidates')
                    expect(disclaimer).to_contain_text('N=12 and B4_Fair + CoRe-Sched')
                    expect(disclaimer).to_contain_text('N in {19, 20, 24} with S1_M1_Governor layered on G2_StrongB0')
                    verified = page.locator('[data-ie-evidence-status=timed_simulation_verified]')
                    screened = page.locator('[data-ie-evidence-status=screening_only]')
                    expect(verified).to_have_text('Timed Verified' if language == 'en' else '时序仿真已验证')
                    expect(screened).to_have_text(['Screening Only' if language == 'en' else '仅静态初筛'] * 3)
                    envelope = page.locator('[data-ie-verified-pareto]')
                    expect(envelope.get_by_role('heading')).to_have_text(
                        'Verified Timed Pareto Envelope' if language == 'en' else '已验证时序仿真 Pareto 曲线')
                    expect(envelope.locator('tbody tr').locator('th, td')).to_have_text(['12', '96%', '86.09%', '140', '-36.84%'])
                if view == 'production':
                    expect(page.locator('#enable-core-sched-joint')).to_be_checked()
                    page.locator('#enable-core-sched-joint').uncheck()
                    page.locator('#enable-core-sched-joint').check()
                    with page.expect_response(lambda response: response.url.endswith('/api/sessions')) as call:
                        page.get_by_role('button', name='Start' if language == 'en' else '启动仿真', exact=True).click()
                    assert call.value.ok, call.value.text()
                    assert call.value.json()['frame']['core_sched_joint']['enabled']
                    assert call.value.request.post_data_json['model_preset'] == 'M2-Ext'
                    expect(page.locator('[data-core-deferrals]')).to_be_visible()
                    expect(page.locator('[data-core-wait]')).to_contain_text('%')
                    page.get_by_role('button', name='Pause' if language == 'en' else '暂停', exact=True).click()
                if view == 'fleet':
                    expect(page.locator('#fLayout')).to_have_value('Workshop-F')
                    expect(page.get_by_role('spinbutton', name='AGVs' if language == 'en' else 'AGV 数量', exact=True)).to_have_value('100')
                if view == 'analytics':
                    expect(page.locator('#hil-loop select').first).to_have_value('comms_timeout')
                    expect(page.locator('#hil-loop')).to_contain_text(HIL_BOUNDARY)
            page.locator('[data-workbench-nav=engineering]').click()
            analyze = 'Analyze' if language == 'en' else '分析'
            export = 'Download Markdown' if language == 'en' else '下载 Markdown'
            page.locator('#ie-scenario').select_option('railway02')
            page.get_by_role('button', name=analyze, exact=True).click()
            expect(page.locator('[data-ie-maturity]')).to_have_text('MV2')
            expect(page.locator('[data-ie-berths]')).to_have_text('0')
            expect(page.locator('[data-ie-empty]')).to_contain_text('SITE_PARKING_REQUIRED')
            expect(page.locator('[data-ie-verified-pareto]')).to_have_count(0)
            with page.expect_download() as saved, page.expect_response(lambda response: response.url.endswith('/api/ie/report')) as reply:
                page.get_by_role('button', name=export, exact=True).click()
            exported = reply.value.json()
            assert saved.value.path().read_bytes() == exported['markdown'].encode('utf-8')
            assert exported['report']['maturity']['level'] == 'MV2'
            assert not (console_errors or page_errors or http_errors or failures), (console_errors, page_errors, http_errors, failures)
            print(f'{language}: 6 workbenches, 5 demos, 2 IE scenarios, Markdown byte parity, G4 telemetry, '
                  f'{len(console_errors)} console errors, {len(page_errors)} page errors, {len(http_errors)} HTTP errors')
