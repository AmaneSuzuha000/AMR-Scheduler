"""Fixed-layout authority, causal execution and custody regressions."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import pytest

from amr_sched.algorithms.headway_cbf import DLL
from amr_sched.rf_mars.kitting_dag import Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.convoy_coordinator import Gate
from amr_sched.unified_runtime.fixed_layout_disturbances import FixedLayoutDisturbance, install_fixed_layout_disturbances
from amr_sched.unified_runtime.pdg_bridge import build_wait_graph
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine
from amr_sched.unified_runtime.scenario_loader import load_scenario
from amr_sched.unified_runtime.session import UnifiedSession
from amr_sched.unified_runtime.traffic_org_a1 import connectivity, organize_traffic
from experiments.v2110_fixed_layout_cross_topo import finalize_v2110 as finalizer
from experiments.v2110_fixed_layout_cross_topo import run_p7_cross_topo_blind_v2110 as p7
from experiments.v2110_fixed_layout_cross_topo.run_p2_p3_fleet_sizing_and_ablation import (
    A0, A1, SHOCKS, FixedLayoutProbe, digest, disturbance_recipe, make_case, run_case,
    verify_shock_exposure, verify_stratum_recovery_exposure,
)


def test_authority_and_defaults():
    with pytest.raises(PermissionError):
        RFMarsEngine(enable_a1_traffic_org=True)
    with pytest.raises(PermissionError):
        UnifiedSession('denied', enable_a1_traffic_org=True)
    config = RunConfig(seed=10021, fleet_size=5, horizon_s=120)
    legacy = UnifiedSession('legacy', 'Workshop-E', workload=Workload(()), config=config)
    assert legacy._engine.authority_level is None
    assert legacy._engine.authority_scope == 'LEGACY_FOLLOW_PROJECTION'


def test_reverse_admissions_and_exclusive_claims():
    engine = RFMarsEngine('Workshop-B', Workload(()), RunConfig(fleet_size=5), enable_fixed_layout_convoy=True)
    convoy, calendar = engine._convoy, engine.calendar
    assert not calendar.follow_meta
    agent = engine.agents[0]
    source = engine.topology.facilities['disassembly'][0]
    target = engine.topology.facilities['brake_valve'][0]
    engine._create_job('brake_valve', source, target, 'test')
    job = engine.jobs[0]
    plan = engine._plan_assignment(agent, job)
    reverse = convoy.gate(plan.steps, agent.home)
    forward = Gate(reverse.corridor, -reverse.direction, reverse.lane, reverse.exit,
                   reverse.enter, reverse.leave, reverse.exit_s)
    convoy.observe(forward, 'forward', calendar, 0)
    convoy.observe(reverse, job.id, calendar, 0)
    convoy.phase[reverse.corridor] = forward.direction, convoy.max_consecutive_after_reverse
    assert convoy.order([('F', forward), ('R', reverse)], 1) == ['R', 'F']
    convoy.phase[reverse.corridor] = forward.direction, 0
    engine.dirty = False
    engine._at(convoy.max_reverse_wait_s, engine._retry_escrow_dispatch)
    engine.step_to(convoy.max_reverse_wait_s)
    assert job.assigned_s == convoy.max_reverse_wait_s
    assert engine.convoy_audit['reverse_starvation_flips'] == 1
    assert engine.convoy_audit['max_reverse_priority_wait_s'] <= convoy.max_reverse_wait_s
    assert engine.convoy_audit['exclusive_violations'] == 0
    for entries in calendar.bookings.values():
        assert all(b <= c or owner == next_owner
                   for (_, b, owner), (c, _, next_owner) in zip(entries, entries[1:]))


def test_live_authored_follow_and_downstream_drain():
    row = run_case(make_case('railway03_slp', 19, A0, 'B2', 10021, 'R1'))
    assert row['convoy_audit']['same_dir_follows'] > 0
    assert row['convoy_audit']['downstream_drain_blocks'] > 0
    assert all(count == 0 for count in row['safety'].values())


@pytest.mark.parametrize('sid', ('railway03_slp', 'MAP01_v2', 'Workshop-B', 'Workshop-E',
                                 'Workshop-F', 'railway01', 'railway02'))
def test_a1_rederived_bounds_and_reachability(sid):
    spec = load_scenario(sid)
    organized = organize_traffic(spec)
    assert organized.spec is not spec and organized.spec.nodes == spec.nodes
    assert organized.connectivity == connectivity(organized.spec,
        organized.spec.runtime_bundle.get('fixed_layout_a1', {}).get('disabled_arcs', ()))
    audit = organized.telemetry()
    assert audit['uniform_u2_after'] >= audit['uniform_u2_before'] - 1e-9
    assert audit['mean_dock_stretch'] <= 1.12 and audit['max_dock_stretch'] <= 2.5
    if audit['connectivity_ok']:
        assert audit['dynamic_clearance_m'] > 0
    else:
        assert audit['dynamic_clearance_m'] is None and audit['phase_bridge_count'] == audit['disabled_arc_count'] == 0


def test_a1_rejects_sub_per_mille_u2_loss(monkeypatch):
    from types import SimpleNamespace

    from amr_sched.unified_runtime.fixed_layout_capacity import FixedLayoutCapacityAnalyzer
    from amr_sched.unified_runtime.traffic_org_a1 import OVERLAY

    evaluated = []

    def estimate(self, spec, **kwargs):
        if spec.runtime_bundle.get(OVERLAY, {}).get('disabled_arcs'):
            evaluated.append(spec)
            return SimpleNamespace(u2_strengthened_math_ub_jph=99.95)
        return SimpleNamespace(u2_strengthened_math_ub_jph=100.)

    monkeypatch.setattr(FixedLayoutCapacityAnalyzer, 'analyze', estimate)
    audit = organize_traffic(load_scenario('Workshop-F')).telemetry()
    assert evaluated and audit['disabled_arc_count'] == 0
    assert audit['uniform_u2_after'] == audit['uniform_u2_before'] == 100.


@pytest.mark.parametrize('reassign', (False, True))
def test_live_dwell_scope_and_wait_graph(reassign):
    engine = RFMarsEngine('Workshop-E', Workload(()), RunConfig(fleet_size=1, horizon_s=2400),
                          dispatch_chaining=True, enable_smart_chaining=True)
    agent = engine.agents[0]
    source = engine.topology.facilities['disassembly'][0]
    dock = engine.topology.facilities['assembly'][0]
    engine._create_job('brake_valve', source, dock, 'test')
    engine.step_to(0)
    while not engine._smart_dispatch.dwells:
        assert engine.events and engine.events[0][0] < 900
        engine.step_to(engine.events[0][0])
    node, expiry = engine._smart_dispatch.dwells[agent.id]
    assert agent.resource == f'node:{node}' and node not in (dock, agent.home)
    graph = build_wait_graph(engine)
    assert f'AGV:{agent.id}' in graph.edges[f'DWELL:{node}'] and not graph.components()
    if reassign:
        engine._create_job('brake_valve', dock, source, 'test')
        engine.step_to(engine.now)
        assert agent.job.id == 1 and engine.smart_chaining_audit['safe_dwell_chains'] == 1
    else:
        engine.step_to(expiry)
        assert engine.smart_chaining_audit['safe_dwell_evictions'] == 1
    assert f'DWELL:{node}' not in build_wait_graph(engine).edges
    engine.step_to(2400)
    assert engine.smart_chaining_audit['safe_dwell_holds'] >= 1
    assert agent.job is None and agent.resource == f'node:{agent.home}'
    assert engine.collisions == len(engine.monitor.deadlocks) == 0


def test_shocks_not_published_until_observed():
    case = make_case('Workshop-E', 5, A0, 'B4', 10021, horizon=1800)
    engine = FixedLayoutProbe(load_scenario('Workshop-E'), case)
    events = tuple(FixedLayoutDisturbance(k, t, 90) for k, t in (
        ('rush_order_insertion', 120), ('corridor_blockage', 350), ('vehicle_delay', 700)))
    install_fixed_layout_disturbances(engine, events)
    engine.step_to(119)
    assert not any(j.phase == 'urgent' for j in engine.jobs)
    assert not engine.calendar.closures and not engine._fleet_unavailable
    engine.step_to(1800)
    trace = [event[3] for event in engine.event_log if event[1] == 'fixed_layout_disturbance']
    assert {e['kind'] for e in trace} == {e.kind for e in events}
    assert all(e['reveal_s'] < e['onset_s'] <= 1200 and e['affected_carriers'] for e in trace)
    assert engine.collisions == engine.headway_violations == engine.exclusive_violations == 0
    assert engine.dynamic_recovery_audit['commitment_violations'] == 0
    assert engine.dynamic_recovery_audit['causal_cone_repairs'] > 0
    assert engine.dynamic_recovery_audit['applied_decisions'] > 0


def test_workshop_e_vehicle_delay_withholds_a_live_dispatch():
    case = make_case('Workshop-E', 20, A0, 'B0', 10021, shock=SHOCKS[1])
    spec = load_scenario(case['scenario_id'])
    events = disturbance_recipe(case)
    with_delay, without_delay = (FixedLayoutProbe(spec, case) for _ in range(2))
    install_fixed_layout_disturbances(with_delay, events)
    install_fixed_layout_disturbances(without_delay, tuple(e for e in events if e.kind != 'vehicle_delay'))
    for engine in (with_delay, without_delay):
        engine.step_to(case['horizon_s'])
    trace = [e[3] for e in with_delay.event_log if e[1] == 'fixed_layout_disturbance']
    verify_shock_exposure({'disturbances': trace}, case)
    delay = next(e for e in trace if e['kind'] == 'vehicle_delay')
    onset, carrier, job = delay['onset_s'], delay['affected_carriers'][0], delay['withheld_job_id']
    operations = {'assigned', 'chained_dispatch', 'picked', 'delivered', 'home'}
    delayed_ops, control_ops = ([event for event in engine.event_log if event[1] in operations]
                               for engine in (with_delay, without_delay))
    assert delayed_ops != control_ops
    assert (onset, 'assigned', job, carrier) in control_ops
    assert not any(e[1] == 'assigned' and e[3] == carrier and onset <= e[0] < onset + delay['duration_s']
                   for e in delayed_ops)
    delay['withheld_dispatches'] = 0
    with pytest.raises(ValueError, match='withheld no dispatch'):
        verify_shock_exposure({'disturbances': trace}, case)


def test_b4_recovery_exposure_requires_applied_decisions():
    case = make_case('Workshop-E', 20, A0, 'B4', 10021, shock=SHOCKS[0])
    counts = dict(causal_cone_repairs=5, applied_decisions=0)
    evidence = dict(case=case, disturbances=[dict(recovery_actions=counts)])
    with pytest.raises(ValueError, match='Missing live B4 recovery decisions'):
        verify_stratum_recovery_exposure([evidence])
    counts['applied_decisions'] = 1
    verify_stratum_recovery_exposure([evidence])


@pytest.mark.skipif(not DLL.is_file(), reason='native planar shield not built')
def test_railway03_r1_b0_exercises_t6_and_completes_within_three_hours():
    row = run_case(make_case('railway03_slp', 19, A0, 'B0', 10021, 'R1'))
    assert row['traffic_search_audit']['propose_evaluations'] > 0
    assert row['traffic_search_audit']['sipp_evaluations'] > 0
    assert row['production']['completed'] == row['production']['within_3h_count'] == row['production']['offered'] == 50


@pytest.mark.skipif(not DLL.is_file(), reason='native planar shield not built')
def test_p7_smoke_and_custody(tmp_path, monkeypatch):
    subprocess.run([sys.executable, '-B', '-m', p7.__name__, '--smoke', '--out-dir', str(tmp_path)],
                   check=True, timeout=120)
    spec_path = tmp_path / 'p_v2110_smoke_protocol.spec'
    frozen = json.loads(spec_path.read_text(encoding='utf-8'))
    saved = json.loads((tmp_path / p7.SMOKE).read_text(encoding='utf-8'))
    assert frozen['seeds'] == [10021] and len(saved['runs']) == 8 and saved['status'] == 'complete'
    assert any('x_B3' in r['name'] for r in saved['statistics']['paired'])
    spec_hash = p7.file_hash(spec_path)
    assert len(saved['attempts']) == 8 and all(r['status'] == 'complete' for r in saved['attempts'])
    assert set(frozen['execution_environment']) >= {'python', 'dependencies', 'reservation_backend'}
    for field, value in [('demand_sha256', '0' * 64), ('disturbance_sha256', '0' * 64), ('convoy_audit', {})]:
        tampered = deepcopy(saved)
        row = next(r for r in tampered['runs'] if r['case']['arm'] == 'B4')
        row[field] = value
        row['row_sha256'] = digest({k: v for k, v in row.items() if k != 'row_sha256'})
        next(r for r in tampered['attempts'] if r['assignment_id'] == row['assignment_id'])['row_sha256'] = row['row_sha256']
        with pytest.raises(ValueError, match=field):
            p7._validated_rows(tampered, frozen, spec_hash, complete=True)

    rows = {r['assignment_id']: r for r in saved['runs']}
    failed = set(rows) - set(list(rows)[1:])

    def worker(assignment, _):
        if assignment['id'] in failed:
            raise RuntimeError('synthetic worker failure')
        return rows[assignment['id']]

    monkeypatch.setattr(p7, '_worker', worker)
    monkeypatch.setattr(p7, 'ProcessPoolExecutor', ThreadPoolExecutor)
    out = tmp_path / 'resume'
    with pytest.raises(RuntimeError, match='synthetic worker failure'):
        p7.run_panel(out, smoke=True, workers=frozen['workers'])
    partial = json.loads((out / p7.SMOKE).read_text(encoding='utf-8'))
    assert partial['status'] == 'partial' and len(partial['runs']) == 7 and len(partial['attempts']) == 8
    assert sum(r['status'] == 'failed' for r in partial['attempts']) == 1
    failed.clear()
    resumed = p7.run_panel(out, smoke=True, resume=True, workers=frozen['workers'])
    assert resumed['status'] == 'complete' and len(resumed['runs']) == 8 and len(resumed['attempts']) == 9


def test_finalize_zero_run_and_four_layer_columns(tmp_path):
    (tmp_path / p7.SPEC).write_text(json.dumps(dict(schema=p7.SCHEMA, smoke=False)), encoding='utf-8')
    (tmp_path / p7.BLIND).write_text(json.dumps(dict(runs=[])), encoding='utf-8')
    with pytest.raises(ValueError, match='0 runs'):
        finalizer.finalize(tmp_path)
    report = finalizer.table(finalizer.CAPACITY_COLUMNS, [tuple(range(len(finalizer.CAPACITY_COLUMNS)))])
    assert all(line.count('|') == len(finalizer.CAPACITY_COLUMNS) + 1 for line in report.splitlines())
    lf, crlf = tmp_path / 'lf.spec', tmp_path / 'crlf.spec'
    lf.write_bytes(b'x\ny\n')
    crlf.write_bytes(b'x\r\ny\r\n')
    assert p7.file_hash(lf) == p7.file_hash(crlf)
    assert p7.file_hash(lf, 'raw_bytes') != p7.file_hash(crlf, 'raw_bytes')


def test_engine_entry_rejects_overlays_and_unverified_a2_flags():
    from amr_sched.unified_runtime.layout_codesign import build_codesign_layout

    spec = load_scenario('railway01')
    config = RunConfig(fleet_size=2, horizon_s=900)
    overlay = dict(disabled_arcs=('CH_S_0__000:f',), phase_bridges=())
    unverified = replace(spec, runtime_bundle=dict(spec.runtime_bundle, fixed_layout_a1=overlay))
    with pytest.raises(PermissionError, match='Pre-populated'):
        RFMarsEngine(unverified, Workload(()), config, fixed_layout_contract=True)
    for flag in ('enable_smart_chaining', 'enable_fixed_layout_convoy', 'enable_a1_traffic_org'):
        with pytest.raises(PermissionError):
            RFMarsEngine('Workshop-E', Workload(()), config, authority_level='A2_LAYOUT_CODESIGN', **{flag: True})
    with pytest.raises(PermissionError, match='verified scenario clone'):
        RFMarsEngine('Workshop-E', Workload(()), config, authority_level='A2_LAYOUT_CODESIGN', fixed_layout_contract=True)
    baseline = load_scenario('railway03_slp')
    clone = build_codesign_layout(baseline, 'L1_dock_decoupled')
    from amr_sched.unified_runtime.authority import AuthorityGuard, OptimizationAuthority
    AuthorityGuard.verify_runtime(OptimizationAuthority.A2_LAYOUT_CODESIGN, clone, fixed=True, track_a=False)


@pytest.mark.parametrize('authority', (A0, pytest.param(None, id='enum')))
def test_explicit_a0_preserves_authored_exclusive_locks(authority):
    from amr_sched.unified_runtime.authority import OptimizationAuthority

    authority = authority if authority is not None else OptimizationAuthority.A0_FIXED_STRICT
    spec = load_scenario('railway03_slp')
    config = RunConfig(fleet_size=2, horizon_s=900)
    overlay = replace(spec, runtime_bundle=dict(spec.runtime_bundle, fixed_layout_a1={}))
    with pytest.raises(PermissionError, match='Pre-populated'):
        RFMarsEngine(overlay, Workload(()), config, authority_level=authority)
    strict = RFMarsEngine('railway03_slp', Workload(()), config, authority_level=authority)
    legacy = RFMarsEngine('railway03_slp', Workload(()), config)
    assert strict.calendar.audit_exclusive and strict.authority_scope == A0
    assert not strict._clearance_audit['decomposed_access_locks']
    assert legacy.authority_level is None and legacy.authority_scope == 'LEGACY_FOLLOW_PROJECTION'
    assert legacy._clearance_audit['decomposed_access_locks'] and not legacy.calendar.audit_exclusive
    groups = {lock for entries in strict.calendar.locks.values() for lock, _ in entries}
    assert all(f'group:{lock}' in groups for lock in legacy._clearance_audit['decomposed_access_locks'])


def test_railway01_phase_and_class_permissions_agree_with_runtime():
    from amr_sched.rf_mars.hetero_fleet import LIGHT, MEDIUM
    from amr_sched.unified_runtime.traffic_org_a1 import OVERLAY, verify_overlay

    spec = load_scenario('railway01')
    organization = organize_traffic(spec)
    assert organization.telemetry()['connectivity_ok'] is False and OVERLAY not in organization.spec.runtime_bundle
    assert organization.audit.allowed and not organization.audit.changed_layers
    with pytest.raises(PermissionError, match='class/load-state'):
        verify_overlay(spec, dict(disabled_arcs=(), phase_bridges=(('J_S_8', 'CH_S_0__tile_86'),)),
                       organization.certificate)
    engine = RFMarsEngine(spec, Workload(()), RunConfig(fleet_size=2), fixed_layout_contract=True)
    edge = next(e for e in spec.edges if e['id'] == 'CH_S_0__000:f')
    arc = next(a for a in engine.topology.arcs if (a.source, a.target) == (edge['source'], edge['target']))
    assert MEDIUM.footprint <= arc.max_vehicle_units and not engine.router.arc_filter(MEDIUM, arc, 'empty')
    assert not engine.router.arc_filter(MEDIUM, arc, 'loaded') and engine.router.arc_filter(LIGHT, arc, 'empty')
    forbidden_load = tuple(dict(e, loaded_compatible_classes=()) if e['id'] == edge['id'] else e for e in spec.edges)
    restricted = RFMarsEngine(replace(spec, edges=forbidden_load), Workload(()), RunConfig(fleet_size=2),
                              fixed_layout_contract=True)
    assert restricted.router.arc_filter(LIGHT, arc, 'empty') and not restricted.router.arc_filter(LIGHT, arc, 'loaded')


def test_fixed_layout_all_arms_monitor_exclusive_and_mv2_only_navigates():
    from experiments.v2110_fixed_layout_cross_topo.run_p2_p3_fleet_sizing_and_ablation import arm_options

    for authority, arm in [(A0, f'B{i}') for i in range(5)] + [(A1, 'B0')]:
        engine = RFMarsEngine('Workshop-E', Workload(()), RunConfig(fleet_size=5), **arm_options(authority, arm))
        assert engine.calendar.audit_exclusive and engine.exclusive_violations == 0
    with pytest.raises(ValueError, match='MV2 navigation'):
        make_case('railway02', 0, A0, 'B2', 10021, 'navigation')
    row = run_case(make_case('railway02', 0, A0, 'B0', 10021, 'navigation'))
    assert row['navigation']['verified_steps'] > 0 and not any(row['safety'].values())
    with pytest.raises(ValueError, match='MV2.*MV5.*parking'):
        UnifiedSession.from_preset('denied', 'railway02', preset='M2-Ext', fixed_layout_contract=True)


def test_full_p7_matrix_clears_exact_global_and_primary_holm():
    matrix = p7._matrix((*p7.MAPS, 'unseen-id-1', 'unseen-id-2'))
    comparisons = p7._contrasts(matrix)
    primary = [r for r in comparisons if r['primary_confirmatory']]
    assert 0 < len(primary) < len(comparisons) <= 350 and p7.BLIND_SEED_COUNT == 14
    assert p7.SATURATED_HORIZON_S == 3600
    p_min = 2 / 2 ** p7.BLIND_SEED_COUNT
    assert p7._wilcoxon(list(range(1, 15)))[1] == p_min < .05 / len(comparisons) < .05 / len(primary)
    assert matrix['railway02', 'navigation', 'steady', A0, 'B0'] == {'navigation_coverage'}


def test_algorithm_manifest_is_invariant_to_checkout_line_endings(tmp_path, monkeypatch):
    root = tmp_path / 'checkout'
    here = root / 'experiments' / 'v2110'
    here.mkdir(parents=True)
    source = here / 'runner.py'
    map_path = root / 'scenes' / 'map.json'
    map_path.parent.mkdir()
    manifest = root / 'results' / 'MANIFEST.json'
    manifest.parent.mkdir()
    for path in (manifest, root / 'pyproject.toml'):
        path.write_bytes(b'')
    native = tmp_path / 'shield.dll'
    native.write_bytes(b'\xff\r\n')
    monkeypatch.setattr(p7, 'ROOT', root)
    monkeypatch.setattr(p7, 'HERE', here)
    monkeypatch.setattr(p7, '_native_paths', lambda: {'metric_shield': native})
    text = {source: 'label = "?"\nprint(label)\n'.encode(), map_path: b'{\n  "nodes": []\n}\n'}
    for path, content in text.items():
        path.write_bytes(content)
    lf = p7.algorithm_manifest()
    for path, content in text.items():
        path.write_bytes(content.replace(b'\n', b'\r\n'))
        key = path.relative_to(root).as_posix()
        assert lf['source_sha256'][key] == dict(policy='lf_canonical_utf8', sha256=sha256(content).hexdigest())
    assert p7.algorithm_manifest() == lf
    assert lf['native_binaries']['metric_shield']['sha256'] == sha256(native.read_bytes()).hexdigest()


def test_blind_registration_checks_algorithm_manifest_before_unseen_assets(tmp_path, monkeypatch):
    path = tmp_path / p7.ALGO_SPEC
    manifest = {'source_sha256': {'algorithm': 'original'}, 'unseen_map_files': 0}
    monkeypatch.setattr(p7, 'algorithm_manifest', lambda: manifest)
    monkeypatch.setattr(p7, '_unseen_files', lambda: ())
    with pytest.raises(FileNotFoundError):
        p7.protocol(algo_path=path)
    p7.dump(path, manifest)
    with pytest.raises(ValueError, match='at least two'):
        p7.protocol(algo_path=path)
    manifest['source_sha256']['algorithm'] = 'changed'
    with pytest.raises(ValueError, match='differ from the seal'):
        p7.protocol(algo_path=path)
    monkeypatch.setattr(p7, '_unseen_files', lambda: (Path('placeholder.json'),))
    with pytest.raises(ValueError, match='zero files'):
        p7.algorithm_freeze(path)


def test_v2110_sealed_blind_custody_and_report_reproducibility():
    from experiments.v2110_fixed_layout_cross_topo import finalize_v2110 as fin

    here = fin.HERE
    spec_path = here / fin.SPEC
    algo_path = here / p7.ALGO_SPEC
    saved_algo = json.loads(algo_path.read_text(encoding='utf-8'))
    live_algo = p7.algorithm_manifest()
    assert saved_algo['schema'] == live_algo['schema']
    assert saved_algo['unseen_map_files'] == live_algo['unseen_map_files'] == 0
    v2150_audited_sources = {
        'amr_sched/algorithms/adaptive_servo_dock.py':
            'a1bf7378e1c09725b757beceaa20e4c48ecdb5063b79eeb9ef13182656a73ed2',
        'amr_sched/algorithms/core_sched_joint.py':
            'b1c8a8d50b5c149813ac4bc306c04d7d893059d4c048342090c1ecd191560902',
        'amr_sched/algorithms/deta.py':
            'af89ccf1d0d4660a2c31e4af836bcf6fdbb8b07949f4b44f2be44f9ad9c5702f',
        'amr_sched/algorithms/fixed_layout_dispatch.py':
            '20772e4db450f7ec0088b8c7254a18519887b6934b9d6616ff16f46efd1f85d8',
        'amr_sched/algorithms/headway_cbf.py':
            'f4c84fd7d5545557a2badfcf65ce7381f515d936c4b9c3d328c21811b08e9879',
        'amr_sched/algorithms/hj_coopt.py':
            '8dd0d720401227110bf883484a16c29446a4f0e891a7a7ac02494fcb9fadd746',
        'amr_sched/algorithms/online_crc_lns.py':
            '653adb076c585186e397a351e4bc991f4732662fb2bec1d6447921cda536feb4',
        'amr_sched/cvcr/transaction.py':
            '0ce03fe48f6b327840c3550e89c7c15f576146645356a10cdaf1f85a07a1296d',
        'amr_sched/live.py':
            '0f5acf5e906cc6c97c5f6d596d7bcac5c9827e13be4673953e898a002da1c213',
        'amr_sched/planners/rust_sipp_planner.py':
            '8dfdcb58037da4469010059a2cfbaa8479caf59831ee290d7f2e912c049c90e8',
        'amr_sched/planners/rust_spacetime_astar.py':
            '10fb15670bbfb26e5be419bfb1ea8ef8ce28478e06997bfc307e1b2d4011c80e',
        'amr_sched/platform/contracts.py':
            '29a8584f1f4428bbfe78583bb2eef1baa4a87bf03f3bfcc7caed353e11e730a7',
        'amr_sched/platform/registry.py':
            'ad36f55b892af86f457454ed02f7200edfc1ed9141df20d0bf6e4743d02f5d09',
        'amr_sched/rust_reservation.py':
            '0668dc05c8c6e61a179cdab7557043ec880845e960cc3fa071e10dde30eaddf8',
        'amr_sched/unified_runtime/_adaptive_traffic_native.py':
            '8af6e87ecf127e07b4ee749cbd2a5f755393da20240d6ac905cb7b594c7c3651',
        'amr_sched/unified_runtime/custody.py':
            '264fbf2eceb38a35eebcc2739f02856808515a6f920e43605b332ec850e8bb96',
        'amr_sched/unified_runtime/custom_map_registry.py':
            '2efb19db273c62734abc33923ddf80f05727d4ae9e5512879ef981b07b50088c',
        'amr_sched/unified_runtime/cvcr_bridge.py':
            'a3e66be9b8a1dee9d9caeff538f3ce2da3ce6bb51ac4118e7762cc027932c202',
        'amr_sched/unified_runtime/dynamic_recovery.py':
            '88d92d15eadb3c73180e36499bb1a7da381143faf714a24b622448dc4fcc6736',
        'amr_sched/unified_runtime/exact_fixed_layout_cpsat.py':
            '92bd63929f1b38fd805a8c0b7282c7bb28013caddaf63d0dc65228fadb5bf5bc',
        'amr_sched/unified_runtime/fixed_layout_capacity.py':
            '66241139c4a0fb7d76262e68abd0f74de7bc5fd8585a351077bbd5cc8c832511',
        'amr_sched/unified_runtime/hil_transport.py':
            '0b1d7c918ebc8ed061f071c5752ace513d7c8a52f242dd335f5b85fea6d6ea7d',
        'amr_sched/unified_runtime/ie_workbench.py':
            'a9da16fdfc77a5a7eb521bc75372dcb2570f61125fb6914758a7adbe5e986e3f',
        'amr_sched/unified_runtime/map_maturity.py':
            'b8c52a9ee3172a1950c13c129be6f27202634ea8d3990547bcbee5ac23df9c98',
        'amr_sched/unified_runtime/physical_closed_loop.py':
            'bcddef31dc7513f232cc180b671610ac2ff8ad53cee35e832a3f47e7abd91220',
        'amr_sched/unified_runtime/production_ceiling.py':
            '87bad5d12dea6b8f82ac98e96fdafc48b73b770b6c668191a669603cd3470313',
        'amr_sched/unified_runtime/rf_mars_engine.py':
            'f2eb961b86abe95f87e6b4b3e1f1991f5193beadbc0797760f63634a69e760a9',
        'amr_sched/unified_runtime/session.py':
            'e459b10d6415b7d48d1a9ee45b09546337b339ba28c644cd6a82e774d10e9c7c',
        'amr_sched/unified_runtime/spatiotemporal_planner.py':
            'acc1b44243003fe3f1b00c9cb5d50d2c0aade4bea21b6cf9679f14549482c81b',
        'amr_sched/unified_runtime/topology_policy_selector.py':
            'a7da46eb0264f87eb9cb34e57613d101231e8952da72e445423b930a94eeeb48',
        'amr_sched/unified_runtime/traffic_org_a1.py':
            '5de68675faaaaaa1bd8889c354602c41a2a6763016da965835feaed1453fe9bc',
        'crates/Cargo.lock':
            'e1312c8684a5c2aa7f7584fa3f8023f89766ba48032a8d7b8986d0a550542b74',
        'crates/Cargo.toml':
            'c038df080a869901ab1ce69c03a7f9c91c3d19168f49f717549ea50e227b7843',
        'crates/adaptive_traffic_core/Cargo.toml':
            '7a8b941cfe188872ac1fe45a68fbceb23a69f1914cf3f6c5322fc6aaef6a8533',
        'crates/adaptive_traffic_core/src/ffi.rs':
            'c9eeca3ace9101878bd5025cc2179ba437323d43777e8ff3585a0aaedde5b45a',
        'crates/adaptive_traffic_core/src/phys_shield.rs':
            'dccea41e113e0add0b39ef260ecd635baed3ec92c59862975c1491728192a6a3',
        'crates/reservation_core/src/ffi.rs':
            'a7173296ed7160233b86d674435faf0b20aac04379c0c1d82d59b0cfa8b6f4b8',
        'crates/spacetime_planner/src/ffi.rs':
            'f1a8f99e9fc6297b04870025c1a421edb53c65fde2b89e61c580845afbd70935',
        'pyproject.toml':
            '0b51934fce479f3c1baf0e4d1730633f597130acdf6b917a2e4143d0a9982e52',
        'web/server.py':
            'd094abbdd05881831989c9d70f763cb74757bff4daa252a14865560ba242d2b4',
    }
    sealed_src, live_src = saved_algo['source_sha256'], live_algo['source_sha256']
    drift = {k: live_src.get(k, {}).get('sha256') for k in set(sealed_src) | set(live_src)
             if sealed_src.get(k) != live_src.get(k)}
    assert drift == v2150_audited_sources
    # Historical protocol seal integrity, all 952 rows, and recomputed statistics stay verbatim.
    frozen = json.loads(spec_path.read_text(encoding='utf-8'))
    assert frozen['algorithm_freeze_sha256'] == fin.file_hash(algo_path)
    blind = json.loads((here / fin.BLIND).read_text(encoding='utf-8'))
    protocol_hash = fin.file_hash(spec_path)
    rows = p7._validated_rows(blind, frozen, protocol_hash, complete=True)
    ordered = [rows[a['id']] for a in frozen['assignments']]
    assert blind.get('statistics') == p7.statistics(ordered, frozen) and blind['status'] == 'complete'
    assert frozen['seeds'] == list(range(11401, 11415))
    assert frozen['unseen_maps'] == ['unseen_comb_yard', 'unseen_u_depot']
    assert len(blind['runs']) == 952
    assert all(sum(r['safety'][k] for r in blind['runs']) == 0 for k in fin.SAFETY)
    p4 = fin._verified_aux(here / fin.P4, 'amr.v2110.p4.baseline_capacity.v1', 'runs')
    p5 = json.loads((here / fin.P5).read_text(encoding='utf-8'))
    assert p5['schema'] == 'amr.v2110.p5.dev.v1' and p5['bound_inversions'] == 0
    assert p5['content_sha256'] == p7.digest({k: v for k, v in p5.items() if k != 'content_sha256'})
    assert p5['source_sha256'] == saved_algo['source_sha256']
    assert p5['native_binaries'] == saved_algo['native_binaries']
    assert p5['execution_environment'] == frozen['execution_environment']
    expected_md = fin.render_report(p4, p5, blind, frozen, protocol_hash)
    assert (here / fin.REPORT).read_text(encoding='utf-8') == expected_md
