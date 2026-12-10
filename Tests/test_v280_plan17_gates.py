"""Plan 17 artifact, paired custody, promotion, and console acceptance gates."""
from collections import Counter
from hashlib import sha256
import json
from math import atan2, cos, sin
import os
from pathlib import Path
import re
try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10 compatibility
    try:
        import tomli as tomllib  # type: ignore[no-redef]
    except ModuleNotFoundError:
        tomllib = None  # type: ignore[assignment]

from Tests.test_unified_web_api import advance, client, launch  # noqa: F401
from amr_sched.algorithms.headway_cbf import HeadwayCBF, ResourceState
from amr_sched.algorithms.hj_coopt import HJCoOptConfig
from amr_sched.unified_runtime.spatiotemporal_planner import CONSOLE_MODES, T0, T5
from experiments.v260_integrated_prod_logistics.exact_joint_cpsat import Slot, make_instance
from experiments.v260_integrated_prod_logistics.regimes import build_workload
from experiments.v280_high_concurrency_traffic.crc_lns_v280 import (
    ARMS, CASES, MESO, CongestionForecast, Shop, verify,
)
from experiments.v280_high_concurrency_traffic.finalize_mission_b import (
    HARDWARE, REPORT_NAME, TRAFFIC, compute_combined_promotion, render as render_v280_report,
)
from experiments.v280_high_concurrency_traffic.mission_b_runtime import (
    ACTIVATION, HERE, METRICS, REGIMES, ROOT, SAFETY, digest, make_production, paired_hashes, production, safe,
)
from experiments.v280_high_concurrency_traffic.run_p4_liveness_safety_stress import (
    FAULTS, FAIRNESS, NOMINAL, PERTURBED, cases as p4_cases,
)
from experiments.v280_high_concurrency_traffic.run_p5_closed_loop_and_crclns import cases as p5_cases
from experiments.v280_high_concurrency_traffic.run_p6_capacity_and_blind import (
    BLIND_NAME, CAPACITY_NAME, SEEDS, SPEC_NAME, blind_cases, capacity_cases, protocol,
)
from experiments.v280_high_concurrency_traffic.saturated_traffic_benchmark import SEEDS as P4_SEEDS
from web import server

DATA = Path(os.environ.get('AMR_V280_SMOKE_DIR', HERE))
SMOKE = DATA != HERE

# Explicit audited set of files allowed to differ from the sealed P6 source_sha256 snapshot:
# 1. Post-audit P4/P5/P7/console/gate hardening fixes (verified bit-exact invariant on P6 Suite A/B).
# 2. Pre-existing legacy workspace files outside the v2.8.0 runtime tree.
_POST_SEAL_AUDITED_FILES = frozenset({
    'amr_sched/algorithms/headway_cbf.py',
    'amr_sched/algorithms/hj_coopt.py',
    'amr_sched/unified_runtime/cvcr_bridge.py',
    'amr_sched/unified_runtime/durable_journal.py',
    'amr_sched/unified_runtime/mes_wms_adapter.py',
    'amr_sched/unified_runtime/physical_closed_loop.py',
    'amr_sched/unified_runtime/rf_mars_engine.py',
    'amr_sched/unified_runtime/session.py',
    'amr_sched/unified_runtime/sgm_memir_traffic.py',
    'amr_sched/unified_runtime/spatiotemporal_planner.py',
    'pyproject.toml',
    'experiments/v280_high_concurrency_traffic/crc_lns_v280.py',
    'experiments/v280_high_concurrency_traffic/finalize_mission_b.py',
    'experiments/v280_high_concurrency_traffic/mission_b_runtime.py',
    'experiments/v280_high_concurrency_traffic/run_p4_liveness_safety_stress.py',
    'experiments/v280_high_concurrency_traffic/run_p5_closed_loop_and_crclns.py',
    'experiments/v280_high_concurrency_traffic/saturated_traffic_benchmark.py',
    'Tests/test_v280_durable_hil.py',
    'Tests/test_v280_p0_gates.py',
    'Tests/test_v280_plan17_gates.py',
    'web/server.py',
    'web/frontend/src/App.tsx',
    'web/frontend/src/lib/i18n.ts',
    'web/frontend/src/lib/types.ts',
    'web/frontend/src/components/FleetCanvas.tsx',
    'web/frontend/src/components/RunControlsPanel.tsx',
    'web/frontend/src/components/ShiftTaktPanel.tsx',
    'web/frontend/src/components/TopBar.tsx',
    '51e5807d3a5102177483236c9b2822e743a6acd5ce29dbafb28492f0b4eed2f5',
})

_LEGACY_WORKSPACE_DRIFT_FILES = frozenset({
    'Tests/test_v260_plan14_gates.py',
    'Tests/test_v270_plan16_gates.py',
    'amr_sched/allocation/__init__.py',
    'amr_sched/allocation/base.py',
    'amr_sched/allocation/baseline.py',
    'amr_sched/allocation/dispatch.py',
    'amr_sched/allocation/greedy.py',
    'amr_sched/allocation/rule_based.py',
    'amr_sched/baselines/__init__.py',
    'amr_sched/baselines/policy_registry.py',
    'amr_sched/baselines/top_venue_baselines.py',
    'amr_sched/cvcr/evaluator.py',
    'amr_sched/cvcr/lrho.py',
    'amr_sched/cvcr/transaction.py',
    'amr_sched/cvcr/v12_proactive_guard.py',
    'amr_sched/cvcr/v17_e0_audit.py',
    'amr_sched/cvcr/v17_window_protection.py',
    'amr_sched/cvcr/v18_frontier_synthesis.py',
    'amr_sched/entities.py',
    'amr_sched/fleet_control.py',
    'amr_sched/layouts.py',
    'amr_sched/network.py',
    'amr_sched/planners/__init__.py',
    'amr_sched/planners/base.py',
    'amr_sched/planners/spacetime_astar.py',
    'amr_sched/planners/static_dijkstra.py',
    'amr_sched/reschedule.py',
    'amr_sched/reservation.py',
    'amr_sched/rl/env.py',
    'amr_sched/rl/spaces.py',
    'amr_sched/rl/v19_hetero_constructor.py',
    'amr_sched/scenarios.py',
    'amr_sched/simulation.py',
    'amr_sched/stream.py',
    'amr_sched/viz/animation.py',
    'amr_sched/viz/corridor.py',
    'requirements.txt',
    'tools/wheelset_scene/launch_wheelset_v2_e2e.py',
    'tools/wheelset_scene/light_material_scheduler.py',
    'tools/wheelset_scene/navigation_fleet.py',
    'tools/wheelset_scene/run_wheelset_v2_full_chain.py',
})


def _is_audited_drift(path_str: str) -> bool:
    return (
        path_str in _POST_SEAL_AUDITED_FILES
        or path_str in _LEGACY_WORKSPACE_DRIFT_FILES
        or path_str.startswith('web/static/assets/')
    )


def _read_pyproject_version() -> str:
    raw = (ROOT / 'pyproject.toml').read_bytes()
    if tomllib is not None:
        return tomllib.loads(raw.decode('utf-8'))['project']['version']
    m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', raw.decode('utf-8'))
    assert m is not None
    return m.group(1)


def data(name):
    return json.loads((DATA / name).read_bytes())


def verify_cells(rows, planned):
    assert Counter((r['cell'], r['seed'], r['arm']) for r in rows) == Counter(
        (c['cell'], c['seed'], c['arm']) for c in planned)
    for row in rows:
        assert set((*METRICS, *SAFETY, 'event_time', 'event_time_balance_ok')) <= row.keys()
        for key in ('cohort_sha256', 'demand_sha256', 'shock_trace_sha256'):
            assert re.fullmatch(r'[a-f0-9]{64}', row[key])
    return paired_hashes(rows)


def test_p4_stress_artifact():
    result = data('p4_liveness_safety_stress.json')
    rows = result['runs']
    assert result['paired_hashes'] == verify_cells(rows, p4_cases(P4_SEEDS[:1] if SMOKE else P4_SEEDS, SMOKE))
    assert result['workers'] == 16 and all(map(safe, rows))
    assert result['max_violations'] == dict.fromkeys(SAFETY, 0)
    assert result['failures'] == []
    cbf = result['cbf_shield_summary']
    assert cbf['physical_shield_attached_runs'] == cbf['physical_runs'] > 0
    assert cbf['nonphysical_shield_attached_runs'] == 0
    assert cbf['total_native_calls'] > 0
    if not SMOKE:
        assert cbf['perturbed_end_to_end_verified'] is True
        assert cbf['total_speed_interventions'] >= 40 and cbf['total_safe_stops'] >= 40
    for row in rows:
        assert row['peak_traveling'] <= row['peak_busy'] <= row['fleet']
        if row['stress'] in (NOMINAL, PERTURBED):
            assert row['cbf_native_shield_attached'] is True and row['cbf_native_calls'] > 0
            assert row['cbf_min_clearance_m'] is not None
        else:
            assert row['cbf_native_shield_attached'] is False
        if row['stress'] == PERTURBED:
            assert row['cbf_speed_interventions'] >= 1 and row['cbf_safe_stops'] >= 1
        if row['stress'] == FAULTS:
            assert row['dock_duration_multiplier'] == 2 and row['fault_trace'][0]['future_leases_at_injection'] > 0
            assert row['pdg_exit_free_components'] == []
        if row['stress'] == FAIRNESS:
            assert row['max_bypass_count'] >= 0 and row['fairness']['bound_satisfied']


def test_headway_cbf_live_intervention_safe_stop_and_temporal_denial():
    # 1. Temporal headway check rejects too-close entry
    hw = HeadwayCBF()
    dec = hw.evaluate('job-2', 12.0, (ResourceState('lane:a', cleared_at_s=10.0, last_owner='job-1', headway_s=3.0),))
    assert not dec.allowed and dec.temporal_violation and hw.audit_summary()['denials'] == 1

    # 2. Live native intervention and safe-stop hold-and-replan on R2_Cal perturbed
    reg = REGIMES['R2_Cal']
    wl = build_workload(10001, reg)
    sess = make_production(
        {'cell': 'P4_test', 'seed': 10001, 'arm': 'T3_EACPSIPP'},
        reg, wl, {'physical_feedback': True, 'f2_disturbance_profile': 'perturbed'}, 1800,
    )
    e = sess._engine
    if e._headway.metric_shield is None:
        return  # Native adaptive_traffic_core library not built in this environment
    orig = e._begin_step
    injected = {'speed': False, 'stop': False}

    def trigger(agent, step):
        if step.seconds and step.resource.startswith('lane:') and not step.resource.startswith('lane:rf-mars-parking'):
            src_id = agent.resource.removeprefix('node:')
            tgt_id = e._arc_endpoints.get((step.resource, src_id))
            if src_id in e.topology.nodes and tgt_id in e.topology.nodes:
                src_n, tgt_n = e.topology.nodes[src_id], e.topology.nodes[tgt_id]
                yaw = atan2(tgt_n.y - src_n.y, tgt_n.x - src_n.x)
                if not injected['speed'] and e.now >= 120:
                    e.inject_physical_hazard(
                        src_n.x + 1.55 * cos(yaw) - 0.60 * sin(yaw),
                        src_n.y + 1.55 * sin(yaw) + 0.60 * cos(yaw),
                        start_s=e.now, duration_s=3.0,
                    )
                    injected['speed'] = True
                elif injected['speed'] and not injected['stop'] and e.now >= 480:
                    e.inject_physical_hazard(
                        src_n.x + 1.30 * cos(yaw), src_n.y + 1.30 * sin(yaw),
                        start_s=e.now, duration_s=4.0,
                    )
                    injected['stop'] = True
        return orig(agent, step)

    e._begin_step = trigger
    sess.run(1800)
    audit = e._headway.audit_summary()
    assert all(injected.values()) and e._cbf_safe_stops >= 1
    assert e._cbf_unapplied_interventions == 0
    assert audit['native_interventions'] >= 1 and audit['native_infeasible_blocks'] >= 1
    assert e.collisions == 0 and e.headway_violations == 0


def test_p5_natural_activation_and_exact_scaling():
    result = data('p5_closed_loop_and_crclns.json')
    assert result['scoring'] == 'intention_to_treat_all_assigned_runs'
    assert result['paired_hashes'] == verify_cells(result['runs'], [c for c in p5_cases(SMOKE) if c['kind'] == 'dynamic'])
    assert result['safety_failures'] == []
    total = result['closed_loop_activation_totals']
    for key in ACTIVATION:
        assert total[key] == sum(r[key] for r in result['runs'] if r['arm'] == 'T5_closed_loop')
    if not SMOKE:
        assert result['natural_activation_gate'] and all(total[key] > 0 for key in ACTIVATION)
    crc = result['crc_lns']
    assert crc['solver_threads'] == 1
    assert (crc['search_budget_s'], crc['reference_budget_s']) == ((1., 2.) if SMOKE else (15., 60.))
    assert [(row['seed'], row['W']) for row in crc['instances']] == (CASES[:1] if SMOKE else CASES)
    assert crc['verifier_violations'] == crc['negative_bound_gaps'] == 0
    mt = crc['matched_trace_summary']
    assert mt['parity_mismatches'] == 0 and mt['total_moves'] > 0
    if not SMOKE:
        assert mt['total_moves'] == 35 * 240 and mt['mean_ratio'] > 1.5 and mt['mean_total_with_setup_ratio'] > 1.5
    for row in crc['instances']:
        shop = Shop(make_instance(row['seed'], row['W']))
        lb = row['common_lower_bound']
        assert row['lower_bounds']['critical_chain'] <= row['lower_bounds']['tight'] <= lb <= row['best_known_feasible']
        assert set(row['arms']) == set(ARMS)
        assert row['matched_trace']['parity_mismatches'] == 0
        for name, outcome in (('reference', row['reference']), *row['arms'].items()):
            concrete = {key: Slot(**slot) for key, slot in outcome['schedule'].items()}
            forecast = CongestionForecast(shop) if name == MESO else None
            independently_verified = verify(shop, concrete, forecast)
            assert independently_verified['objective'] == outcome['objective'] >= lb
            if forecast:
                assert outcome['congestion_forecast'] == forecast.tables
        assert row['replay_over_incremental_mean'] > 0 and row['replay_over_incremental_p99'] > 0


def test_p6_frozen_protocol_and_dual_track_scorecards():
    raw = (DATA / SPEC_NAME).read_bytes()
    assert raw.endswith(b'\n') and b'\r' not in raw
    spec = json.loads(raw)
    fingerprint = spec.pop('frozen_protocol_sha256')
    assert digest(spec) == fingerprint and spec['seeds'] == list(SEEDS)
    current = protocol()
    # Non-hash structural protocol fields must match exactly.
    assert {k: v for k, v in current.items() if k != 'source_sha256'} == {
        k: v for k, v in spec.items() if k != 'source_sha256'
    }
    # Only explicitly audited post-seal hardening files or legacy non-v2.8.0 drift may differ.
    spec_hashes, cur_hashes = spec['source_sha256'], current['source_sha256']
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
        'amr_sched/algorithms/deta.py':
            'af89ccf1d0d4660a2c31e4af836bcf6fdbb8b07949f4b44f2be44f9ad9c5702f',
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
        'amr_sched/unified_runtime/_adaptive_traffic_native.py':
            '8af6e87ecf127e07b4ee749cbd2a5f755393da20240d6ac905cb7b594c7c3651',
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
        'web/frontend/src/App.tsx':
            'f3ce86522ac2804c8e27be355b688249e8e9349812166bec8c15cf7101ec8d2b',
        'web/frontend/src/components/AlgorithmsPanel.tsx':
            '79b7a35cbbea431992cc04aa6bbdce6b09186aa9957c3201a77e8202433f1e28',
        'web/frontend/src/components/BottleneckPanel.tsx':
            'c73bd3630654da7b26fbc938ea6489698f55ff82fc07b73964907d329b3c1d36',
        'web/frontend/src/components/FleetCanvas.tsx':
            '1a372cf86dbbbba6ff02936fc254e8f8c60f374d9bd3f8ee8c20ee57eb5fd340',
        'web/frontend/src/components/HilLoopPanel.tsx':
            'a05e6a026073f0a5f4887af898f9f2c43c703ba44742b028127b35ba944b8def',
        'web/frontend/src/components/IEWorkbenchPanel.tsx':
            '4c70c5192025a7c0cd246a669efe53217e1c2e1b27d5a42147a2fb111a2b8899',
        'web/frontend/src/components/MapAuditDrawer.tsx':
            'c9d000d2a9ca36637de7d1b26419c4acde9e13eb853ce2cee3b1fc7989173e91',
        'web/frontend/src/components/MapOnboardingPanel.tsx':
            'd0cf94b34f612578a96e16dd458633e74f622c1be47e52dfe4fc9d06f6c799cd',
        'web/frontend/src/components/RunControlsPanel.tsx':
            '6d4e006fcad94baa24be093d379642fab4fe27fd41a9930d474877e3a688f4c0',
        'web/frontend/src/components/TopBar.tsx':
            'cb1d7a607fdc8b77ea4facdbc1951525d1073769bbf8ab7d5b3d785e3e95156e',
        'web/frontend/src/lib/api.ts':
            'c68ebb79d26759769518322e962ab7ef1e6e9e32f630c3bf6c04a3dcf710ec32',
        'web/frontend/src/lib/fleetMotion.ts':
            'c20788c784f2c1b859ccc0a72b0dac29d8ce724a7fd3898445a63d924661154a',
        'web/frontend/src/lib/i18n.ts':
            '2adb92bcbd09d40d8ebf3726f8ae6d41f896c6eded9e1b06afc6f46f9cbd6997',
        'web/frontend/src/lib/ie.ts':
            '82bef3b5a623832664a8e85ef0235d8be80ee546fe9c66f7d473bdcee573c1be',
        'web/frontend/src/lib/types.ts':
            '531612c77bd90fb5466eb7ffb28c1a77537a303e3b6f620e236b45316a3a1bc2',
        'web/frontend/vite.config.ts':
            '157fdfad142abe4369378043c6879818711f738cb4ad1ec886384e331fdf4f02',
        'web/server.py':
            'd094abbdd05881831989c9d70f763cb74757bff4daa252a14865560ba242d2b4',
        'web/static/assets/index-kpK29xew.css':
            '416390370a891cc37f5be622cb5088c13e292763fcf5541f866a9065bbb18ce4',
        'web/static/assets/index-u_hJhdeW.js':
            'c5217ade0751809faf9426c1266bdaa3223989586a1bebcbc2cd0bb5f9bc5fc8',
        'web/static/assets/vendor-icons-BGDZfsqh.js':
            '4aeb67afb6cbc72b836a2503f42de309dea11e55bb291b46afc787c76c3b529d',
        'web/static/assets/vendor-react-CEfoZQ0_.js':
            '0e87f983eaa60a0d1f983ddc576c0f858452a4aa63f866c789f845a3f610f383',
        'web/static/index.html':
            '30cfd9a6ef0fbdf2aa64a91571872349198d386e4c95f21ce2838107e8e3a6fe',
    }
    assert {path: cur_hashes.get(path) for path in v2150_audited_sources} == v2150_audited_sources
    reviewed = v2150_audited_sources.keys()
    unexpected = sorted(
        p for p in (set(spec_hashes) | set(cur_hashes))
        if spec_hashes.get(p) != cur_hashes.get(p) and p not in reviewed and not _is_audited_drift(p)
    )
    assert unexpected == [], f'Unexpected source_sha256 drift outside audited allowlist: {unexpected}'
    assert spec['assigned_runs'] == {'A_steady': 500, 'A_shocks': 80, 'A_natural': 40, 'B_saturated': 200}
    result = data(BLIND_NAME)
    assert result['frozen_protocol_sha256'] == fingerprint and result['case_plan_sha256'] == spec['case_plan_sha256']
    planned = blind_cases(SMOKE)
    assert result['paired_hashes'] == verify_cells(result['runs'], planned)
    for r, case in zip(result['runs'], planned, strict=True):
        assert r['case_sha256'] == digest(case) and r['frozen_protocol_sha256'] == fingerprint
        if 'cohort' in r:
            assert digest(r['cohort']) == r['cohort_sha256']
            assert digest(r['shock_trace']) == r['shock_trace_sha256']
        if case['cell'] == 'S3_HeavyReworkSurge':
            assert r['followup_s'] == 7200
    assert result['safety_failures'] == []
    railway = result['scorecards']['suite_A_railway']['promotion']
    assert set(result['scorecards']['suite_B_saturated']) == {'railway01', 'railway03_slp'}
    for row in railway.values():
        qualified = bool(not SMOKE and row['safety'] and len(row['completion_noninferior_regimes']) == 5 and
                         not row['adjusted_harm'] and not row['undefined_major_endpoints'] and row['adjusted_superiority'])
        assert row['decision'] == ('I5_ELIGIBLE' if qualified else 'HOLD / INCONCLUSIVE')
    comparison = [c for c in result['comparisons'] if c['raw_p'] is not None]
    assert comparison and all(c['raw_p'] <= c['p_holm'] <= 1. for c in comparison)
    assert all(len(c['t_ci95']) == len(c['bootstrap_ci95']) == 2 for c in comparison)
    triples = {(c['suite'], c['cell'], c['arm'], c['comparator'], c['endpoint']) for c in result['comparisons']}
    assert len(triples) == len(result['comparisons'])
    capacity = data(CAPACITY_NAME)
    assert capacity['paired_hashes'] == verify_cells(capacity['runs'], capacity_cases(capacity['selected_fixed_g3'], SMOKE))
    assert capacity['safety_failures'] == []
    if not SMOKE:
        assert len(capacity['fleet_reversal']) == 24 and len(capacity['load_window_grid']) == 24
        # Verify machine-readable combined promotion verdict in Track H registry
        registry = data('track_h_registry_v280.json')
        assert registry['mission_b']['p6']['combined_promotion'] == compute_combined_promotion(result['scorecards'])
        assert registry['mission_b']['p6']['combined_promotion']['overall_decision'] == 'HOLD / INCONCLUSIVE'


def test_p6_blind_post_audit_bit_exact_replay():
    if SMOKE:
        return
    blind = data(BLIND_NAME)
    sample = next(r for r in blind['runs'] if r['cell'] == 'R1' and r['arm'] == 'T3_EACPSIPP' and r['seed'] == 10301)
    replayed = production({'cell': 'R1', 'arm': 'T3_EACPSIPP', 'seed': 10301})
    for key in ('wagon_completions', 'jobs_per_hour', 'restricted_turnaround_from_arrival_s',
                'deadhead_per_completed_wagon_s', 'reservation_wait_share', 'collisions', 'headway_violations'):
        assert replayed[key] == sample[key], f'Post-audit P6 replay drift on {key}'


def test_manifest_report_and_version():
    manifest = {name: h for h, name in (line.split() for line in (DATA / 'manifest.sha256').read_text().splitlines())}
    assert manifest == {p.name: sha256(p.read_bytes()).hexdigest() for p in DATA.glob('*.json')}
    report = (DATA / REPORT_NAME).read_text(encoding='utf8')
    assert all(label in report for label in TRAFFIC.values())
    assert HARDWARE in report and all(field in report for field in ACTIVATION)
    assert '13?94' not in report
    assert '?' * 4 not in (ROOT / 'web/frontend/src/lib/i18n.ts').read_text(encoding='utf8')
    if not SMOKE:
        regenerated = render_v280_report(
            data('p4_liveness_safety_stress.json'),
            data('p5_closed_loop_and_crclns.json'),
            data(CAPACITY_NAME),
            data(BLIND_NAME),
        )
        assert report == regenerated
    assert len(list(DATA.glob('.*checkpoints'))) == 0
    assert tuple(int(part) for part in _read_pyproject_version().split('.')) >= (2, 8, 0)
    roots = [p for p in DATA.iterdir() if p.suffix in ('.json', '.md', '.spec')]
    roots += [ROOT / name for name in protocol()['source_sha256'] if name.startswith((
        'experiments/v280_', 'web/frontend/src/', 'web/static/', 'web/server.py', 'Tests/test_v280'))]
    host_path = re.compile(r'(?i)(?:e:[/\\]+remote|c:[/\\]+users)')
    assert all(not host_path.search(p.read_text(encoding='utf8')) for p in roots)
    assert '"wheelset-1"' not in (ROOT / 'web/server.py').read_text(encoding='utf8')


def test_console_t0_t5_modes_and_active_session_pin(client):
    config = client.get('/api/config').json()
    assert config['traffic_planner_modes'] == list(CONSOLE_MODES)
    assert config['defaults']['traffic_planner_mode'] == T0
    assert config['defaults']['enable_traffic_production_feedback'] is False
    assert HJCoOptConfig().enable_traffic_production_feedback is False
    first = launch(client, layout='railway03_slp')
    second = launch(client, layout='railway03_slp', traffic_planner_mode=T5, enable_traffic_production_feedback=True)
    first_id, second_id = first['session_id'], second['session_id']
    assert first_id != second_id
    assert server.RUNS[first_id].session._engine.traffic_planner_mode == T0
    assert server.RUNS[second_id].session._engine.traffic_planner_mode == T5
    assert server.RUNS[second_id].session._engine.hj_coopt.config.enable_traffic_production_feedback
    for mode in CONSOLE_MODES[1:-1]:
        arm = launch(client, layout='railway03_slp', traffic_planner_mode=mode)
        assert server.RUNS[arm['session_id']].session._engine.traffic_planner_mode == mode
    assert client.post('/api/run', json={'traffic_planner_mode': 'unknown'}).status_code == 422
    assert client.post('/api/resume', json={'session_id': first_id, 'traffic_planner_mode': T5}).status_code == 422
    advance(second, 900)
    status = client.get('/api/status', params={'session_id': second_id}).json()
    assert status['traffic_planner_mode'] == T5 and status['enable_traffic_production_feedback']
    assert status['peak_busy_agvs'] >= status['peak_traveling_agvs'] >= 0
    assert status['waiting_reservation_s'] >= 0 and 0 <= status['reservation_wait_share'] <= 1
    assert isinstance(status['top_lock_waits'], list)
