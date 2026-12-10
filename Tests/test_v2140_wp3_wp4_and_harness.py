"""Stage B differential, physical evidence, and sealed harness checks."""
from collections import Counter
from copy import deepcopy
from dataclasses import asdict
import json
import os
from random import Random
import subprocess
import sys
from time import perf_counter
from types import SimpleNamespace

import pytest
from scipy.stats import beta

from amr_sched.unified_runtime import ie_workbench as ie
from amr_sched.algorithms.bmf_fj import non_nested_rf_fleet

from amr_sched.unified_runtime.map_maturity import HIL_BOUNDARY
from experiments.v260_integrated_prod_logistics.exact_joint_cpsat import make_instance, verify_joint_schedule
from experiments.v270_commitment_dynamic_opt.crc_lns_solver import SequenceInsertion
from experiments.v280_high_concurrency_traffic.crc_lns_v280 import objective
from experiments.v2130_core_sched_ie.run_wp2_blind_v2130 import _read, _write, digest
from experiments.v2140_sota_frontier import finalize_v2140 as report
from experiments.v2140_sota_frontier import run_wp2_blind_v2140 as wp2
from experiments.v2140_sota_frontier import run_wp3_crclns_v4 as wp3
from experiments.v2140_sota_frontier import run_wp4_physical_closed_loop as wp4
from experiments.v2140_sota_frontier.crc_lns_v4 import CRC_LNS_v4, IncrementalShopEvaluator, Shop, bounds_v4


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


def _cli(module, directory):
    if module in (wp2, report):
        natives_repr = repr(_unified_workspace_natives())
        code = (
            "from experiments.v2140_sota_frontier import run_wp2_blind_v2140 as b; "
            f"b.VERSION='2.15.0'; b.NATIVES={natives_repr}; "
            f"import {module.__name__} as m; m.main()"
        )
        cmd = [sys.executable, '-B', '-c', code, '--smoke', '--out-dir', str(directory)]
    else:
        cmd = [sys.executable, '-B', '-m', module.__name__, '--smoke', '--out-dir', str(directory)]
    completed = subprocess.run(
        cmd,
        cwd=wp2.ROOT, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding='utf-8', timeout=60,
        env=os.environ | wp3.THREADS)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    return completed.stdout.strip()


@pytest.mark.parametrize('width,edits', [(8, 175), (25, 175), (50, 175)])
def test_incremental_differential(width, edits):
    shop = Shop(make_instance(21401, width))
    evaluator = IncrementalShopEvaluator(shop, shop.build('fifo'))
    reference = SequenceInsertion(shop)
    rng = Random(width)
    keys = sorted(shop.jobs)
    bound = bounds_v4(shop)
    assert bound['elapsed_s'] < 2.0
    accepted = invalid = reassignments = 0
    for i in range(edits):
        key = rng.choice(keys)
        source = evaluator.slots[key].unit
        unit = rng.choice(evaluator.options[key])
        swap_candidates = [other for other in evaluator.queues[unit]
                           if other != key and source in evaluator.options[other]]
        if i % 2 and swap_candidates:
            queues = evaluator.swap(key, rng.choice(swap_candidates))
        else:
            before = rng.choice([None, *evaluator.queues[unit]])
            queues = evaluator.relocate(key, unit, before)
        before = evaluator.schedule()
        trial = evaluator.evaluate(queues)
        full = reference.evaluate(evaluator.queues | queues, {}, incremental=False)
        assert evaluator.schedule() == before
        assert (trial is None) == (full is None)
        if full is None:
            invalid += 1
            continue
        checked = verify_joint_schedule(shop.instance, full)
        assert evaluator.schedule(trial) == full
        assert checked['valid']
        assert trial.objective == checked['objective'] == objective(shop, full)
        assert trial.deadhead == checked['deadhead'] and trial.tardiness == checked['weighted_tardiness']
        assert trial.objective >= bound['lower_bound']
        if i % 3 != 0:
            evaluator.commit(trial)
            assert evaluator.value == trial.objective and evaluator.schedule() == full
            accepted += 1
            reassignments += full[key].unit != source
    assert invalid > 0 and accepted > 30 and reassignments > 0


@pytest.mark.parametrize('width,limit', [(15, .1), (50, 1.)])
def test_verified_first_feasible(width, limit):
    shop = Shop(make_instance(21401, width))
    started = perf_counter()
    schedule, evidence = CRC_LNS_v4(shop, started + max(.25, limit), 0)
    assert verify_joint_schedule(shop.instance, schedule)['valid']
    assert evidence['time_to_first_feasible_s'] < limit
    assert perf_counter() - started < max(.25, limit) + .075


@pytest.fixture(scope='module')
def wp3_smoke(tmp_path_factory):
    directory = tmp_path_factory.mktemp('v2140_wp3')
    _cli(wp3, directory)
    return directory


def test_wp3_freeze_run_verify_and_reject_forged_schedule(wp3_smoke, tmp_path):
    freeze, holdout = wp3.verify_holdout(wp3_smoke, smoke=True)
    assert freeze['mode'] == 'SMOKE'
    assert freeze['instances'] == [dict(seed=21401, W=8, budget_s=2.)]
    assert holdout['execution_count'] == len(wp3.ARMS) == 6
    assert all(r['feasible'] and r['objective'] >= r['lower_bound'] for r in holdout['rows'])
    _write(tmp_path / wp3.FREEZE, freeze)
    slot = next(iter(holdout['rows'][0]['schedule'].values()))
    slot['start'] = -1
    payload = wp3.holdout_artifact(freeze, holdout['rows'])
    _write(tmp_path / wp3.HOLDOUT, dict(payload, content_sha256=digest(payload)))
    with pytest.raises(ValueError, match='Inconsistent WP3 schedule'):
        wp3.verify_holdout(tmp_path, smoke=True)


def test_wp4_physical_custody_and_four_scenarios():
    raw = wp4.OUTPUT.read_bytes()
    artifact = wp4.verify_artifact(json.loads(raw))
    assert raw == (json.dumps(artifact, sort_keys=True, indent=2, ensure_ascii=False) + '\n').encode()
    assert artifact['all_scenarios_passed'] is True
    assert artifact['hardware_boundary'] == HIL_BOUNDARY
    assert artifact['actuation_enabled'] is False
    assert artifact['execution_scope'] == 'continuous_physical_and_hil_twin_simulation'
    assert artifact['BridgeCompatibilityCheck']['passed'] is True
    p1, p2, p3, p4 = (artifact['scenarios'][name] for name in wp4.SCENARIOS)
    for row in (p1, p2, p3, p4):
        assert row['passed'] is True and row['min_continuous_clearance_m'] > 0
        assert all(row['safety'][metric] == 0 for metric in (
            'collisions', 'cbf_violations', 'commitment_violations', 'custody_violations', 'deadlocks'))
    assert p2['guard_mediations'] >= 1 and p2['opposing_segments']
    assert set(p2['spawn_docks'].values()) == set(wp4.HOMES)
    assert p3['accepted_feedback_steps'] == p3['nav2_feedback_received']
    assert p3['stopped_feedback_steps'] > 0 and p3['recovery']['applied_decisions'] >= 1
    assert p4['docking_ok'] is True and p4['conservation_ok'] is True
    assert [row['wms_status'] for row in p4['handover_records']] == ['IN_TRANSIT', 'RECEIVED']
    artifact['scenarios'][wp4.SCENARIOS[0]]['min_continuous_clearance_m'] += 1
    with pytest.raises(ValueError, match='WP4 custody'):
        wp4.verify_artifact(artifact)


def test_wp2_manifest_canonical_closure_and_mutation(tmp_path, monkeypatch):
    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)

    def write(relative, data):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    for key in wp2.NATIVE_OVERRIDES:
        monkeypatch.delenv(key, raising=False)
    write('pyproject.toml', f'[project]\nversion = "{wp2.VERSION}"\n'.encode())
    tool = 'tools/wheelset_scene/whole_line_runtime.py'
    assert (wp2.ROOT / tool).is_file()
    for name in (tool, 'tools/not_a_release.dll', 'web/client.py', 'Tests/test_other.py', 'docs/example.py', *wp2.NATIVES):
        write(name, b'original\n')
    first = wp2.algorithm_manifest(tmp_path)
    assert first['files'].keys() == {tool, 'pyproject.toml', *wp2.NATIVES}
    assert {name for name in first['files'] if name.endswith('.dll')} == set(wp2.NATIVES)
    write(tool, b'original\r\n')
    assert first == wp2.algorithm_manifest(tmp_path)
    _write(tmp_path / wp2.FREEZE, first)
    manifest = wp2.algorithm_manifest
    monkeypatch.setattr(wp2, 'algorithm_manifest', lambda: manifest(tmp_path))
    assert wp2._verified_freeze(tmp_path) == first
    write(tool, b'changed\n')
    with pytest.raises(ValueError, match='changed after freeze'):
        wp2._verified_freeze(tmp_path)


def test_wp2_production_registration_only():
    rows = wp2._panel(False)
    assert Counter(row['panel'] for row in rows) == {'primary': 360, 'parity': 30, 'shock': 45}
    assert {row['seed'] for row in rows} == set(range(14101, 14121))
    assert len({digest(row) for row in rows}) == len(rows) == 435
    assert {row['seed'] for row in rows}.isdisjoint({row['seed'] for row in wp2._panel(True)})


@pytest.fixture(scope='module')
def wp2_smoke(tmp_path_factory):
    directory = tmp_path_factory.mktemp('v2140_wp2')
    _cli(wp2, directory)
    return directory


@pytest.mark.parametrize('field,value', [
    ('completed_wagons', -1), ('within_3h_from_arrival_rate', 1.5), ('demand_sha256', '0' * 64),
    ('shield_sha256', 'unverified'), ('overflow_berths', 9), ('replan_count', 1), ('replan_count', -1),
])
def test_wp2_confirmation_rejects_invalid_evidence(wp2_smoke, monkeypatch, field, value):
    monkeypatch.setattr(wp2, 'VERSION', '2.15.0')
    monkeypatch.setattr(wp2, 'NATIVES', _unified_workspace_natives())
    protocol = _read(wp2_smoke / wp2.PROTOCOL)
    evidence = _read(wp2_smoke / wp2.BLIND)
    rows = deepcopy(evidence['runs'])
    rows[-1][field] = value
    with pytest.raises(ValueError, match='Invalid production evidence'):
        wp2.confirmation_artifact(protocol, rows)


def test_wp2_checkpoint_resume_and_finalizer_lf_parity(wp2_smoke, wp3_smoke, tmp_path):
    blind = wp2_smoke / wp2.BLIND
    wire = blind.read_bytes()
    checkpoints = wp2_smoke / wp2.CHECKPOINTS
    assert len(list(checkpoints.glob('*.json'))) == 3
    # Recreate the output solely from the saved assignment checkpoints.
    blind.unlink()
    resumed = _cli(wp2, wp2_smoke)
    assert resumed == f"{json.loads(wire)['content_sha256']} 3"
    assert blind.read_bytes() == wire
    for source, names in ((wp2_smoke, (wp2.FREEZE, wp2.PROTOCOL, wp2.BLIND)),
                          (wp3_smoke, (wp3.FREEZE, wp3.HOLDOUT))):
        for name in names:
            (tmp_path / name).write_bytes((source / name).read_bytes())
    assert _cli(report, tmp_path) == report.REPORT
    path = tmp_path / report.REPORT
    first = path.read_bytes()
    assert b'\r' not in first and first.endswith(b'\n')
    for text in (HIL_BOUNDARY, 'actuation_enabled=False', 'G5_CoRe_v2', '435 runs', '36 Family A',
                 'Clopper–Pearson', 'production gates unevaluated', 'P4_DockingAndHandover'):
        assert text.encode('utf-8') in first
    assert _cli(report, tmp_path) == report.REPORT
    assert first == path.read_bytes()

@pytest.mark.parametrize('scenario_id,shift_hours', [('railway02', 24), ('Workshop-F', 24), ('railway03_slp', 8),
                                                    ('railway03_slp', 16)])
def test_ie_unvalidated_scenario_or_shift_is_screening_only(scenario_id, shift_hours):
    decision = ie.analyze_ie_decision(scenario_id, shift_hours=shift_hours, fleet_candidates=(12, 19))
    assert decision['verified_pareto_envelope'] == []
    statuses = [row['evidence_status'] for row in decision['ranked_configurations']]
    assert statuses == ([] if scenario_id == 'railway02' else ['screening_only', 'screening_only'])


@pytest.fixture
def r1_confirmation(tmp_path):
    rows = [dict(panel='primary', shock='steady', regime='R1', fleet=fleet, seed=seed, arm=wp2.CANDIDATE,
                 eligible_wagons=50, completed_wagons=50 if seed < successes else 49,
                 within_3h_from_arrival_rate=.96, restricted_turnaround_from_arrival_s=8400, reservation_wait_share=.1)
            for fleet, successes in ((12, 20), (14, 19), (19, 0)) for seed in range(20)]
    rows.extend([dict(rows[0], arm=wp2.STRONG, completed_wagons=48), dict(rows[0], arm=wp2.M1),
                 dict(rows[0], arm=wp2.M1, seed=20, completed_wagons=42), dict(rows[0], fleet=16, regime='R1_Mix'),
                 dict(rows[0], fleet=16, shock='S1')])
    payload = dict(mode='BLIND', scenario='railway03_slp', authority='A0_FIXED_STRICT', preset='M2-Ext',
                   safety_totals=dict.fromkeys(wp2.SAFETY, 0), bound_inversions=[], runs=rows)
    path = tmp_path / wp2.BLIND
    _write(path, dict(payload, content_sha256=digest(payload)))
    return path, payload


def test_ie_verified_r1_pareto_envelope(r1_confirmation, monkeypatch):
    path, payload = r1_confirmation
    load = ie._load_verified_pareto_envelope
    envelope = load('railway03_slp', 24, artifact_path=path)
    assert [row['fleet_size'] for row in envelope] == [12, 14, 19]
    n12, n14, n19 = envelope
    assert n12['seed_count'] == n12['full_completion_seeds'] == 20
    assert n12['clopper_pearson_95_lb'] == 0.05 ** (1 / 20)
    assert n14['clopper_pearson_95_lb'] == beta.ppf(.05, 19, 2)
    assert n19['clopper_pearson_95_lb'] == 0.0
    assert n12['vehicle_count_delta_vs_n19_pct'] == -36.84
    assert n12['parameterized_cost_index'] == 15.2 and n19['parameterized_cost_index'] == 24.1
    assert n12['parameterized_cost_delta_vs_n19_pct'] == -36.93
    assert n12['mean_completed_wagons'] == 50 and n12['mean_within_3h_rate'] == .96
    assert n12['mean_turnaround_min'] == 140 and n12['mean_wait_share'] == .1
    assert n12['paired_arm_means'][wp2.STRONG]['mean_completed_wagons'] == 48
    assert n12['paired_arm_means'][wp2.M1]['mean_completed_wagons'] == 50
    assert n12['paired_arm_means'][wp2.M1]['seed_count'] == 1
    assert n12['source_sha256'] == digest(payload)
    assert n12['source_artifact'] == 'experiments/v2140_sota_frontier/' + wp2.BLIND
    monkeypatch.setattr(ie, '_load_verified_pareto_envelope', lambda scenario, hours: load(scenario, hours, artifact_path=path))
    decision = ie.analyze_ie_decision('railway03_slp', fleet_candidates=(12, 14, 16, 19))
    assert decision['verified_pareto_envelope'] == envelope
    assert {row['fleet_size']: row['evidence_status'] for row in decision['ranked_configurations']} == {
        12: 'timed_simulation_verified', 14: 'timed_simulation_verified', 16: 'screening_only', 19: 'timed_simulation_verified',
    }
    markdown = ie.render_ie_decision_markdown(decision)
    assert '### Verified Timed Production Pareto Envelope' in markdown
    assert '| Evidence |' in markdown and '| screening_only |' in markdown
    assert '86.09%' in markdown and '-36.84%' in markdown and digest(payload) in markdown
    _write(path, dict(payload, content_sha256='0' * 64))
    assert load('railway03_slp', 24, artifact_path=path) == []


def test_ie_reads_scope_from_linked_wp2_protocol(r1_confirmation):
    path, payload = r1_confirmation
    protocol = {key: payload.pop(key) for key in ('authority', 'preset')}
    protocol.update(mode='BLIND', scenario='railway03_slp', algorithm_sha256='a' * 64)
    payload.update(algorithm_sha256=protocol['algorithm_sha256'], protocol_sha256=digest(protocol))
    _write(path, dict(payload, content_sha256=digest(payload)))
    assert ie._load_verified_pareto_envelope('railway03_slp', 24, artifact_path=path) == []
    _write(path.with_name(wp2.PROTOCOL), dict(protocol, protocol_sha256=digest(protocol)))
    assert len(ie._load_verified_pareto_envelope('railway03_slp', 24, artifact_path=path)) == 3
    _write(path.with_name(wp2.PROTOCOL), dict(protocol, preset='other', protocol_sha256=digest(protocol)))
    assert ie._load_verified_pareto_envelope('railway03_slp', 24, artifact_path=path) == []


@pytest.mark.parametrize('override', [dict(mode='SMOKE'), dict(scenario='railway02'), dict(authority='A1_FIXED_TRAFFIC_ORG'),
                                     dict(preset='other'), dict(safety_totals={}), dict(bound_inversions=[12]),
                                     dict(safety_totals=dict.fromkeys(wp2.SAFETY, 0) | {'collisions': 1}), dict(runs=[{}])])
def test_ie_rejects_invalid_evidence_even_with_matching_digest(r1_confirmation, override):
    path, payload = r1_confirmation
    payload.update(override)
    _write(path, dict(payload, content_sha256=digest(payload)))
    assert ie._load_verified_pareto_envelope('railway03_slp', 24, artifact_path=path) == []


def test_v2140_sealed_custody_and_report_reproducibility(monkeypatch):
    started = perf_counter()
    freeze = _read(wp2.HERE / wp2.FREEZE)
    assert freeze['algorithm_sha256'] == '70e6a8e6b93dd4a7009973257fc39d99203a98c7d1398f83b17649e119cd9c44'
    assert freeze['algorithm_sha256'] == digest({k: v for k, v in freeze.items() if k != 'algorithm_sha256'})
    unified_natives = _unified_workspace_natives()
    with monkeypatch.context() as patch:
        patch.setattr(wp2, 'VERSION', '2.15.0')
        patch.setattr(wp2, 'NATIVES', unified_natives)
        live = wp2.algorithm_manifest()
    v2150_audited_sources = {
        'amr_sched/algorithms/adaptive_servo_dock.py': 'a1bf7378e1c09725b757beceaa20e4c48ecdb5063b79eeb9ef13182656a73ed2',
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
        'amr_sched/unified_runtime/physical_closed_loop.py': 'bcddef31dc7513f232cc180b671610ac2ff8ad53cee35e832a3f47e7abd91220',
        'amr_sched/unified_runtime/rf_mars_engine.py': 'f2eb961b86abe95f87e6b4b3e1f1991f5193beadbc0797760f63634a69e760a9',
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
    non_native_freeze = {k: v for k, v in freeze['files'].items() if wp2.Path(k).suffix.lower() not in native_exts}
    non_native_live = {k: v for k, v in live['files'].items() if wp2.Path(k).suffix.lower() not in native_exts}
    assert non_native_freeze.keys() == non_native_live.keys()
    drift = {name: record for name, record in non_native_live.items() if non_native_freeze.get(name) != record}
    assert drift == {name: dict(encoding='lf_canonical_utf8', sha256=sha) for name, sha in v2150_audited_sources.items()}
    assert 'tools/wheelset_scene/whole_line_runtime.py' in freeze['files']
    assert not any(n.startswith(('web/', 'Tests/', 'docs/')) for n in freeze['files'])
    assert {n for n in freeze['files'] if n.endswith('.dll')} == set(wp2.NATIVES)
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
    protocol = wp2._verified_protocol(wp2.HERE, freeze, False)
    assert (protocol['mode'], protocol['assignment_count'], protocol['protocol_sha256']) == (
        'BLIND', 435, '357cc179acbb20bcb0c99ee8884b404095bf36fdf76464a94fcee223a0ec13ef')
    dev = wp2.validate_development(wp2.HERE / wp2.DEV, freeze)
    assert dev['content_sha256'] == '0aeb8a0e5defceaa1be24e3139792421bb72fa5a6d514868ae058a124385bfb9'
    assert len(dev['runs']) == 147 and dev['promotion']['variant'] == 'V2_M1_M3b'
    assert dev['promotion']['arm'] == 'G5_CoRe_v2'
    blind = _read(wp2.HERE / wp2.BLIND)
    assert blind['content_sha256'] == digest({k:v for k,v in blind.items() if k != 'content_sha256'})
    assert blind['content_sha256'] == '1f7f622f26658db0db7196ed9bd32b053b80c751481bf97f8bc4789a28ebd31c'
    assert blind['algorithm_sha256'] == freeze['algorithm_sha256'] and blind['protocol_sha256'] == protocol['protocol_sha256']
    assert blind['execution_count'] == 435 and blind['paired_cohort_count'] == 145
    assert blind['safety_totals'] == dict.fromkeys(wp2.SAFETY, 0)
    assert blind['bound_inversions'] == [] and blind['hardware_boundary'] == HIL_BOUNDARY
    assert blind['actuation_enabled'] is False and not (wp2.HERE / wp2.CHECKPOINTS).exists()
    assert not (wp2.HERE / 'execution.lock').exists()
    assert json.loads(json.dumps(wp2._inference(blind['runs']))) == blind['claims']
    assert json.loads(json.dumps(wp2.economic_pareto(blind['runs']))) == blind['economic_pareto']
    primary = [c for c in blind['claims'] if c['primary']]
    assert len(primary) == 36 and sum(c['passed'] for c in primary) == 16
    rows = blind['runs']
    historical_shield = freeze['files']['crates/adaptive_traffic_core/target/release/adaptive_traffic_core.dll']['sha256']
    if sys.platform == 'win32':
        assert wp2._registered_shield_sha256() == '93ee2da514c74faa325f012544ccfcc34153c24fa15f21633a061b23b9da554e'
    paired = {}
    for case, row in zip(protocol['assignments'], rows, strict=True):
        assert all(row.get(k) == v for k, v in (case | wp2.HARDWARE).items())
        assert row['shield_sha256'] == historical_shield
        assert row['overflow_berths'] == row['overflow_vehicles'] == row['replan_count'] == 0
        assert row['authored_berths'] == 24 and row['placed_vehicles'] == case['fleet']
        assert row['fleet_class_counts'] == Counter(v.name for v in non_nested_rf_fleet(case['fleet']))
        assert all(row['safety'][k] == 0 for k in wp2.SAFETY)
        assert row['event_time_balance_ok'] and row['strict_conservation_ok']
        assert 0 < row['eligible_planar_motion_steps'] <= row['cbf_evaluations']
        cohort_key = tuple(case[k] for k in ('panel', 'shock', 'regime', 'fleet', 'seed'))
        sig = digest([row[k] for k in ('demand_sha256', 'shock_trace', 'shield_sha256', 'ceiling_v2')])
        assert paired.setdefault(cohort_key, sig) == sig
        c2 = row['ceiling_v2']
        wagons, arrivals, admissions, rework = {}, {}, {}, set()
        for out in row['wagon_outcomes']:
            wid = out['wagon_id']
            arrivals[wid] = out['arrival_s']
            if out['admitted_s'] is not None:
                admissions[wid] = out['admitted_s']
            wagons[wid] = SimpleNamespace(disassembly_start_s=out['disassembly_start_s'], completed_s=out['completed_s'])
            if out['rework']:
                rework.add(wid)
        window = c2['shift_hours'] * 3600
        scored = wp2.score_production_run(wagons, arrivals, admissions, rework,
                                          window_end_s=window, observed_through_s=window + wp2.DEADLINE_S)
        assert digest(scored) == digest({k: row[k] for k in scored})
        assert row['completed_wagons'] <= c2['max_completed_wagons_ub']
        assert row['within_3h_from_arrival_count'] <= c2['max_within_3h_from_arrival_ub']
        assert all(w.completed_s is None or w.completed_s + 1e-7 >= c2['min_finish_s'][str(wid)]
                   for wid, w in wagons.items())
    assert len(paired) == 145
    target = next(r for r in rows if r['regime'] == 'R5_Cal' and r['fleet'] == 20 and r['seed'] == 14101 and r['shock'] == 'steady')
    live_ceiling = wp2._ceiling('R5_Cal', 20, 14101, 'steady', False)
    assert digest(asdict(live_ceiling)) == digest(target['ceiling_v2'])
    live_wp3_freeze = wp3.freeze_artifact(False)
    sealed_wp3_freeze = _read(wp2.HERE / wp3.FREEZE)
    wp3_drift = {k: v for k, v in live_wp3_freeze['files'].items() if sealed_wp3_freeze['files'].get(k) != v}
    assert wp3_drift == {
        'pyproject.toml': dict(encoding='lf_canonical_utf8',
                               sha256='0b51934fce479f3c1baf0e4d1730633f597130acdf6b917a2e4143d0a9982e52'),
    }
    with monkeypatch.context() as patch:
        patch.setattr(wp3, 'freeze_artifact', lambda smoke: sealed_wp3_freeze)
        wp3_freeze, holdout = wp3.verify_holdout(wp2.HERE, smoke=False)
    assert wp3_freeze['freeze_sha256'] == '02e14cf3342c1229fd7ec12ffc7389644db12ce67333d9e1543cf881aba8187e'
    assert holdout['content_sha256'] == 'de10bcb81db4dd859ee87ba008835802bb2ed9b27cc400ae11032604e274404f'
    assert holdout['execution_count'] == 96 and holdout['gates']['w50_feasibility_100pct']
    assert all(r['passed'] for panel in holdout['gates']['external_baseline_ge_3pct'].values() for r in panel.values())
    physical = wp4.verify_artifact(_read(wp4.OUTPUT))
    assert physical['content_sha256'] == 'c3134b047bebeaf18e3d8fd2b7870208ac7e034273a85f884e95a0220d916a7c'
    assert physical['all_scenarios_passed'] is True
    decision = ie.analyze_ie_decision('railway03_slp', fleet_candidates=(12,14,19,20,24))
    assert [r['fleet_size'] for r in decision['verified_pareto_envelope']] == [12,14,19,24]
    assert {r['fleet_size']:r['evidence_status'] for r in decision['ranked_configurations']} == {
        12:'timed_simulation_verified',14:'timed_simulation_verified',19:'timed_simulation_verified',
        20:'screening_only',24:'timed_simulation_verified'}
    assert all(r['source_sha256'] == blind['content_sha256'] for r in decision['verified_pareto_envelope'])
    lines = ['# V2140 Convergence Delivery Report', '', f"Mode `{protocol['mode']}`. Hardware boundary `{physical['hardware_boundary']}`. `actuation_enabled=False`.", '',
             'The custody chain uses local, stage-ordered SHA-256 content hashes. External third-party timestamp certification is absent.', '',
             f"- WP2 algorithm manifest `{freeze['algorithm_sha256']}`", f"- WP2 frozen protocol `{protocol['protocol_sha256']}`",
             f"- WP2 development ablation `{dev['content_sha256']}`", f"- WP2 row-level confirmation `{blind['content_sha256']}`",
             f"- WP3 CRC-LNS v4 freeze `{wp3_freeze['freeze_sha256']}`", f"- WP3 schedule holdout `{holdout['content_sha256']}`",
             f"- WP4 physical closed loop `{physical['content_sha256']}`", '']
    report._development(lines, dev); report._confirmation(lines, blind, protocol)
    report._economics(lines, blind['economic_pareto']); report._ie_workbench(lines)
    report._holdout(lines, holdout); report._physical(lines, physical)
    raw = (wp2.HERE / report.REPORT).read_bytes()
    assert b'\r' not in raw and raw == ('\n'.join(lines) + '\n').encode('utf-8')
    assert perf_counter() - started < 30
