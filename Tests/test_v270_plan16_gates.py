"""Plan v16 evidence gates. Scientific hold is not an engineering failure."""
from dataclasses import asdict
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re

import pytest

from amr_sched.algorithms.hj_coopt import HJCoOptConfig
from amr_sched.cvcr.evaluator import ReservationSequenceDiff
from amr_sched.cvcr.snapshot import NativeSnapshot
from amr_sched.unified_runtime.cvcr_bridge import executor_replay, export_native_snapshot
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine
from amr_sched.rf_mars.traffic import Step
from experiments.v260_integrated_prod_logistics.exact_joint_cpsat import Slot, make_instance, verify_joint_schedule
from experiments.v260_integrated_prod_logistics.runtime_study import cohort_metrics
from experiments.v270_commitment_dynamic_opt import run_p7_blind_confirmation as p7
from experiments.v270_commitment_dynamic_opt.crc_lns_solver import SequenceInsertion, Shop, sequences, warm_start
from experiments.v270_commitment_dynamic_opt.run_p3_p5_audits import negative_controls, rc6, staged_swap
from experiments.v270_commitment_dynamic_opt.run_p4_combinatorial_benchmark import ARMS, CASES
from experiments.v270_commitment_dynamic_opt.runtime_study import AGV_MODES, OPTIONS, SWITCHES, safety_summary

HERE = p7.HERE
ROOT = p7.ROOT


def load(name):
    return json.loads((HERE / (name + '.json')).read_text(encoding='utf8'))


def test_native_snapshot_read_set_and_live_commit():
    e, a, old, new, session = staged_swap(10021, with_session=True, qualify=True)
    snapshot = export_native_snapshot(e)
    assert isinstance(snapshot, NativeSnapshot) and len(snapshot.tasks) == 2 and snapshot.reservations
    signature = snapshot.compute_digest()
    with pytest.raises(AttributeError):
        snapshot.tick = 1
    with pytest.raises(TypeError):
        snapshot.version['reservation'] = 0
    with pytest.raises(AttributeError):
        snapshot.tasks[0].status = 'completed'
    evaluated = e._cvcr.evaluate_preempt_swap(e, a, old, new)
    assert evaluated.accepted and evaluated.net_gain > 0 and evaluated.restricted_turnaround_delta_s <= 0
    assert export_native_snapshot(e).compute_digest() == signature
    assert e.try_preempt_unpicked(a, new)
    assert e.pending[old.id] is old and a.job is new and e.commitment_guard.audit.hard_tier_preempt_violations == 0
    session.step_to(2400)
    assert old.delivered_s is not None and new.delivered_s is not None and new.delivered_s < old.delivered_s
    assert snapshot.compute_digest() == signature and e._cvcr.telemetry()['shadow_parity_mismatches'] == 0


def test_seq_diff_calendar_invalidation_and_fallback(monkeypatch):
    e, a, old, new, _ = staged_swap(10021, qualify=True)
    cal = e.calendar
    seq = ReservationSequenceDiff()
    steps = (Step('test:exclusive', 5, None),)
    initial = seq.plan(cal, cal.plan, steps, 0, 'new', a.home)
    assert seq.plan(cal, cal.plan, steps, 0, 'new', a.home) == initial and seq.hits == 1
    other = cal.plan(steps, 0, 'blocker')[2]
    cal.commit(other)
    assert seq.plan(cal, cal.plan, steps, 0, 'new', a.home)[0] == 5
    cal.release_owner('blocker')
    assert seq.plan(cal, cal.plan, steps, 0, 'new', a.home) == initial

    def fail_cache(*args):
        raise RuntimeError('force invalid incremental cache')

    monkeypatch.setattr(ReservationSequenceDiff, 'plan', fail_cache)
    # Use a pending-only frontier so the cache is exercised in executor dispatch.
    from amr_sched.rf_mars.kitting_dag import Workload
    from amr_sched.rf_mars.simulator import RunConfig
    fresh = RFMarsEngine('railway03_slp', Workload(()), RunConfig(fleet_size=1, horizon_s=2400))
    fresh._create_job('brake_valve', fresh.topology.facilities['disassembly'][0],
                      fresh.topology.facilities['brake_valve'][0], 'urgent')
    assert e._cvcr.predict(fresh) == executor_replay(fresh)
    assert e._cvcr.telemetry()['seq_diff_fallbacks'] == 1


def test_p3_shadow_parity_and_event_integrals():
    d = load('p3_cvcr_shadow_parity')
    assert d['shadow_parity_checks'] == len(d['epochs']) == 50
    assert d['shadow_parity_mismatches'] == 0 and d['seq_diff_cache_hits'] > 0
    assert {r['kind'] for r in d['epochs']} == {'live_nested_and_dispatch', 'rollback_then_replay', 'depart_boundary_rejection'}
    assert d['beneficial_swap']['accepted'] and not d['nonbeneficial_swap']['accepted']
    e, a, old, new, _ = staged_swap(10021)
    e.step_to(100)
    sums = e.event_time_accounting()
    assert sums['waiting_reservation_s'] == 100 and sums['ready_unassigned_queue_time_s'] == 100
    assert sums['peak_traveling_agvs'] == 0 and sums['peak_busy_agvs'] == 1
    e.step_to(2400)
    fully = e.event_time_accounting()
    assert sum(fully[m] for m in AGV_MODES) == fully['fleet_seconds'] == 2400
    assert fully['moving_loaded_s'] + fully['moving_deadhead_s'] == e.lane_agv_seconds > 0
    assert fully['top_lock_waits'] and fully['peak_traveling_agvs'] == 1


def test_p4_independent_schedule_validation_and_factorial():
    d = load('p4_combinatorial_benchmark')
    assert d['verifier_violations'] == d['negative_bound_gaps'] == 0
    assert (d['search_budget_s'], d['reference_budget_s'], d['solver_threads']) == (15, 60, 1)
    assert {(r['seed'], r['W']) for r in d['instances']} == set(CASES)
    for case in d['instances']:
        ins = make_instance(case['seed'], case['W'])
        lb = case['reference']['lower_bound']
        assert set(case['arms']) == set(ARMS)
        for result in (case['warm_start'], case['reference'], *case['arms'].values()):
            info = verify_joint_schedule(ins, {key: Slot(**value) for key, value in result['schedule'].items()})
            assert info['valid'] and not info['errors'] and lb <= info['objective'] == result['objective']
        for result in case['arms'].values():
            assert result['objective'] <= case['warm_start']['objective']
            assert result['certified_gap_percent'] == pytest.approx(100 * (result['objective'] - lb) / result['objective'])
            assert result['gap_to_reference_incumbent_percent'] == pytest.approx(
                100 * (result['objective'] - case['reference']['objective']) / case['reference']['objective'])
        assert case['arms']['CRC_LNS_Full']['seq_diff_cache_hits'] > 0
        assert case['arms']['CRC_LNS_FullReplay']['seq_diff_cache_hits'] == 0
    shop = Shop(make_instance(10051, 3))
    warm = warm_start(shop)
    assert warm[0] is warm[2] and warm[1] == warm[3] == shop.objective(warm[0])
    seq = SequenceInsertion(shop)
    order = sequences(warm[0])
    assert seq.evaluate(order, {}, True) == seq.evaluate(order, {}, False)
    assert seq.evaluate(order, {}, True) == seq.evaluate(order, {}, False) and seq.hits


def test_p5_pdg_controls_and_rc6():
    d = load('p5_pdg_and_rc6_audit')
    assert d['negative_controls'] == negative_controls()
    assert d['negative_controls']['false_escapes'] == 0
    assert len(d['negative_controls']['exit_free_nested_scc']) == 2
    assert d['rc6'] == rc6() and d['rc6']['duplicate_stock_mutations'] == 0
    assert d['rc6']['receipt_required'] and d['rc6']['conservation_ok']
    assert {row['seed'] for row in d['attribution']} == set(range(10041, 10061))
    assert d['signature_matches'] == sum(r['signature_match'] for r in d['attribution']) == 20
    assert d['direction_matches'] == sum(r['direction_match'] for r in d['attribution']) == 20


def test_p6_switches_and_development_evidence():
    assert all(asdict(HJCoOptConfig())[key] is False for key in SWITCHES)
    assert OPTIONS['V270_Full'] == (True, True, True, True)
    d = load('p6_dev_ablation_and_event_accounting')
    assert d['seeds'] == list(range(10021, 10026))
    assert d['accounting_reconciled_runs'] == len(d['runs']) == d['safety']['n_safe'] == 100
    assert d['safety'] == safety_summary(d['runs'])
    v260 = ROOT / 'experiments/v260_integrated_prod_logistics/p5_hj_coopt_and_ablation.json'
    historical = {(r['regime'], r['seed']): r for r in json.loads(v260.read_text(encoding='utf8'))['runtime']['rows']
                  if r['policy'] == 'HJ_CoOpt_Full'}
    for row in d['runs']:
        audit = row['event_time_accounting']
        assert sum(audit[k] for k in AGV_MODES) == pytest.approx(audit['fleet_seconds'])
        assert audit['peak_traveling_agvs'] <= audit['peak_busy_agvs'] <= row['agvs']
        if row['policy'] == 'HJ_CoOpt_v260':
            assert row['cvcr'] is None and not row['pdg']['enabled']
            reference = historical[row['regime'], row['seed']]
            for endpoint in ('completion_ratio', 'restricted_turnaround_s', 'weighted_tardiness_s',
                             'within_3h_ratio', 'on_time_ratio'):
                assert row[endpoint] == reference[endpoint]


def test_p7_portable_protocol_and_complete_manifest(tmp_path):
    protocol = json.loads(p7.SPEC.read_text(encoding='utf8'))
    sealed_payload = {k: v for k, v in protocol.items() if k != 'frozen_protocol_sha256'}
    assert p7.digest(sealed_payload) == protocol['frozen_protocol_sha256']
    live_payload = p7.protocol()
    assert {k: v for k, v in sealed_payload.items() if k != 'source_sha256'} == {
        k: v for k, v in live_payload.items() if k != 'source_sha256'
    }
    # Allowlist only pre-existing legacy branch-divergence files outside v2.7.0 scope
    # so fresh origin/main checkouts still verify every v2.7.0 runtime/experiment digest strictly.
    preexisting_legacy_drift = {
        'amr_sched/cvcr/lrho.py',
        'amr_sched/cvcr/transaction.py',
        'amr_sched/cvcr/v12_proactive_guard.py',
        'amr_sched/cvcr/v17_e0_audit.py',
        'amr_sched/cvcr/v17_window_protection.py',
        'amr_sched/cvcr/v18_frontier_synthesis.py',
        'amr_sched/reservation.py',
        'tools/wheelset_scene/launch_wheelset_v2_e2e.py',
        'tools/wheelset_scene/light_material_scheduler.py',
        'tools/wheelset_scene/navigation_fleet.py',
        'tools/wheelset_scene/run_wheelset_v2_full_chain.py',
    }
    post_v280_sources = {
        'pyproject.toml',
        'web/server.py',
        'amr_sched/unified_runtime/rf_mars_engine.py',
        'amr_sched/unified_runtime/session.py',
        'amr_sched/unified_runtime/spatiotemporal_planner.py',
        'amr_sched/unified_runtime/_adaptive_traffic_native.py',
        'amr_sched/unified_runtime/meso_traffic_bridge.py',
        'amr_sched/unified_runtime/durable_journal.py',
        'amr_sched/unified_runtime/mes_wms_adapter.py',
        'amr_sched/unified_runtime/physical_closed_loop.py',
        'amr_sched/unified_runtime/pdg_bridge.py',
        'amr_sched/algorithms/hj_coopt.py',
        'amr_sched/algorithms/headway_cbf.py',
        # Mission A-Fix passes the footprint through the forecast cache key.
        'amr_sched/unified_runtime/cvcr_bridge.py',
        'amr_sched/cvcr/evaluator.py',
        # v2.9.0 opt-in SGM-MEMIR controller (T6_sgm_memir).
        'amr_sched/unified_runtime/sgm_memir_traffic.py',
    }
    sealed_src = sealed_payload['source_sha256']
    live_src = live_payload['source_sha256']
    diff_keys = {k for k in set(sealed_src) | set(live_src) if sealed_src.get(k) != live_src.get(k)}
    # Pin the reviewed v2.15.0 successor sources while preserving the historical seal.
    v2150_audited_sources = {
        'amr_sched/algorithms/adaptive_servo_dock.py':
            'a1bf7378e1c09725b757beceaa20e4c48ecdb5063b79eeb9ef13182656a73ed2',
        'amr_sched/algorithms/bottleneck_capex.py':
            '741a8886f56357b8725381f3dfa4737a3f1db1a514bd024e9c59db5163917904',
        'amr_sched/algorithms/core_sched_joint.py':
            'b1c8a8d50b5c149813ac4bc306c04d7d893059d4c048342090c1ecd191560902',
        'amr_sched/algorithms/fixed_layout_dispatch.py':
            '20772e4db450f7ec0088b8c7254a18519887b6934b9d6616ff16f46efd1f85d8',
        'amr_sched/algorithms/deta.py':
            'af89ccf1d0d4660a2c31e4af836bcf6fdbb8b07949f4b44f2be44f9ad9c5702f',
        'amr_sched/algorithms/headway_cbf.py':
            'f4c84fd7d5545557a2badfcf65ce7381f515d936c4b9c3d328c21811b08e9879',
        'amr_sched/algorithms/hj_coopt.py':
            '8dd0d720401227110bf883484a16c29446a4f0e891a7a7ac02494fcb9fadd746',
        'amr_sched/algorithms/online_crc_lns.py':
            '653adb076c585186e397a351e4bc991f4732662fb2bec1d6447921cda536feb4',
        'amr_sched/rf_mars/traffic.py':
            'f2bd915c0d4d82285e5864c3aabeeb1dbb9ad412db63f6e3bde931554859dd98',
        'amr_sched/rust_reservation.py':
            '0668dc05c8c6e61a179cdab7557043ec880845e960cc3fa071e10dde30eaddf8',
        'amr_sched/unified_runtime/authority.py':
            '5bcb74c1bee43dcbebe1071801abaffbd2e79a179a89b20c581e11a27b950d5b',
        'amr_sched/unified_runtime/convoy_coordinator.py':
            '9ee67b520a29e3bbe24470b36fd8108c12cd5678e9b2ef2c7f6263c060f110b7',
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
        'amr_sched/unified_runtime/fixed_layout_disturbances.py':
            '1fd2af5100bb174eef13d618d9ff7489a0d2fa55e0e3a04bf3da582bbc8920ae',
        'amr_sched/unified_runtime/hil_transport.py':
            '0b1d7c918ebc8ed061f071c5752ace513d7c8a52f242dd335f5b85fea6d6ea7d',
        'amr_sched/unified_runtime/ie_workbench.py':
            'a9da16fdfc77a5a7eb521bc75372dcb2570f61125fb6914758a7adbe5e986e3f',
        'amr_sched/unified_runtime/layout_codesign.py':
            'abc04081fdf7b91cb4cc93f6fd613cb2f795bcefa774cd0c7270e52ead43cb59',
        'amr_sched/unified_runtime/map_maturity.py':
            'b8c52a9ee3172a1950c13c129be6f27202634ea8d3990547bcbee5ac23df9c98',
        'amr_sched/unified_runtime/mes_wms_adapter.py':
            '8469729c8ec6a7aa532d90f1bc6a0ed7ab3fe1a9b5b89218783c1d4a668542e8',
        'amr_sched/unified_runtime/pdg_bridge.py':
            'b5824412ccb09adf81038b707b1763c6e48b8c5a5b4870aa204b78dbfd4cd21f',
        'amr_sched/unified_runtime/production_ceiling.py':
            '87bad5d12dea6b8f82ac98e96fdafc48b73b770b6c668191a669603cd3470313',
        'amr_sched/unified_runtime/rf_mars_engine.py':
            'f2eb961b86abe95f87e6b4b3e1f1991f5193beadbc0797760f63634a69e760a9',
        'amr_sched/unified_runtime/scenario_loader.py':
            'd21904411a91cb95940d275b223cf54a39384abd3330c732e225aa50986b31c7',
        'amr_sched/unified_runtime/session.py':
            'e459b10d6415b7d48d1a9ee45b09546337b339ba28c644cd6a82e774d10e9c7c',
        'amr_sched/unified_runtime/spatiotemporal_planner.py':
            'acc1b44243003fe3f1b00c9cb5d50d2c0aade4bea21b6cf9679f14549482c81b',
        'amr_sched/unified_runtime/topology_policy_selector.py':
            'a7da46eb0264f87eb9cb34e57613d101231e8952da72e445423b930a94eeeb48',
        'amr_sched/unified_runtime/traffic_org_a1.py':
            '5de68675faaaaaa1bd8889c354602c41a2a6763016da965835feaed1453fe9bc',
        'pyproject.toml':
            '0b51934fce479f3c1baf0e4d1730633f597130acdf6b917a2e4143d0a9982e52',
        'web/server.py':
            'd094abbdd05881831989c9d70f763cb74757bff4daa252a14865560ba242d2b4',
    }
    assert {path: live_src.get(path) for path in v2150_audited_sources} == v2150_audited_sources
    reviewed = v2150_audited_sources.keys()
    allowed = preexisting_legacy_drift | post_v280_sources | reviewed
    assert diff_keys <= allowed, sorted(diff_keys - allowed)
    if not diff_keys:
        assert p7.verify_frozen() == protocol['frozen_protocol_sha256']
    assert protocol['workers'] == 16 and not p7.CHECKPOINTS.exists()
    path = tmp_path / 'lines.txt'
    path.write_bytes(b'alpha\r\nbeta\r\n')
    assert p7.normalized_sha256(path) == sha256(b'alpha\nbeta\n').hexdigest()
    hashes = {name: h for h, name in (line.split() for line in (HERE / 'manifest.sha256').read_text().splitlines())}
    assert set(hashes) == {p.name for p in HERE.glob('*.json')}
    for name, digest in hashes.items():
        raw = (HERE / name).read_bytes()
        assert digest in {sha256(raw).hexdigest(), sha256(raw.replace(b'\r\n', b'\n')).hexdigest()}
    assert 'wheelset-1' not in (ROOT / 'web/server.py').read_text(encoding='utf8')
    m = re.search(r'(?m)^version\s*=\s*"(\d+)\.(\d+)\.(\d+)"', (ROOT / 'pyproject.toml').read_text(encoding='utf8'))
    assert m is not None and tuple(int(x) for x in m.groups()) >= (2, 8, 0)
    hosts = re.compile(r'(?i)\b(?:[a-z]:[/\\](?:remote|users)[/\\])')
    for path in (p7.SPEC, *(HERE / name for name in hashes), *HERE.glob('*.py'),
                 ROOT / 'amr_sched/unified_runtime/cvcr_bridge.py', ROOT / 'amr_sched/unified_runtime/pdg_bridge.py'):
        assert not hosts.search(path.read_text(encoding='utf8')), path.name


def test_p7_all_pairings_custody_and_scientific_hold():
    d = load('p7_v270_blind_confirmation')
    steady, shocks = d['steady_runs'], d['shock_runs']
    assert len(steady) == 500 and len(shocks) == 80
    assert d['engineering_accepted'] and d['safety'] == safety_summary(steady + shocks) == dict(
        n_runs=580, n_safe=580, max_collisions=0, max_deadlocks=0, max_infeasible=0,
        max_hard_tier_preempt_violations=0, strict_conservation_all_ok=True, min_bom_coverage=1.0)
    for name in p7.REGIMES:
        p7.verify_pairs([r for r in steady if r['regime'] == name], p7.SEEDS, p7.POLICIES, name, None)
    for key, name in p7.SHOCK_REGIMES.items():
        p7.verify_pairs([r for r in shocks if r['shock'] == key], p7.SHOCK_SEEDS, p7.SHOCK_POLICIES, name, key)
    for r in steady + shocks:
        assert r['frozen_protocol_sha256'] == d['frozen_protocol_sha256']
        metrics = cohort_metrics(r['cohort'], r['horizon_s'])
        assert all(r[k] == v for k, v in metrics.items())
        assert r['within_3h_from_arrival_ratio'] == metrics['within_3h_ratio']
    heavy = [r for r in shocks if r['shock'] == 'S3_HeavyReworkSurge']
    assert len(heavy) == 20 and all(r['followup_s'] == 7200 and r['recovery_censored'] for r in heavy)
    s3_bounds = {r['seed']: r['p1_theoretical_bound'] for r in heavy if r['policy'] == 'HJ_CoOpt_v260'}
    assert set(s3_bounds) == set(p7.SHOCK_SEEDS)
    for r in heavy:
        assert r['N_completed'] <= s3_bounds[r['seed']]['shift']['U'] <= r['N_offered']
        assert r['completed_at_common_followup'] >= r['N_completed']
    assert len(d['comparisons']) == 180 and all(r['n_pairs'] == 20 for r in d['comparisons'])
    assert d['comparisons'] == p7.stats(steady)
    scientific = d['scientific_confirmation']
    assert scientific == p7.acceptance(d['comparisons'])
    assert scientific['completion_NI_regimes'] == 5 and not scientific['confirmed']
    assert not scientific['adjusted_dual_clock_wins'] and not any(scientific['causal_attribution'].values())
    assert not any(a['current_level'] == 'I5' for a in load('track_h_registry')['assets'])
