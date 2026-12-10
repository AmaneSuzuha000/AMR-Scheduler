"""Verification gates for Plan v18 (v2.9.0 World-SOTA Convergence), including adversarial regression tests."""
from __future__ import annotations

from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import re
from statistics import mean

import numpy as np
import pytest
from scipy.optimize import linprog
from scipy.sparse import csr_matrix

from amr_sched.algorithms.headway_cbf import ShieldResult
from amr_sched.algorithms.hj_coopt import HJCoOpt, HJCoOptConfig
from amr_sched.rf_mars.kitting_dag import Workload
from amr_sched.rf_mars.simulator import RunConfig, Step
from amr_sched.unified_runtime.cvcr_bridge import _fork
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine, _Claim
from amr_sched.unified_runtime.scenario_loader import load_scenario
from amr_sched.unified_runtime.sgm_memir_traffic import (
    SGMMemirTrafficController, compute_haul_betweenness_prior,
)
from amr_sched.unified_runtime.spatiotemporal_planner import (
    CONSOLE_MODES, MAX_DOCK_HOLD_S, MODES, T0, T3, T6,
)
from experiments.v260_integrated_prod_logistics.exact_joint_cpsat import (
    Instance, Slot, Task, Wagon, make_instance, verify_joint_schedule,
)
from experiments.v270_commitment_dynamic_opt.crc_lns_solver import Shop
from experiments.v280_high_concurrency_traffic.mission_b_runtime import digest
from experiments.v290_world_sota.crc_lns_v290 import (
    ARM_V280, ARM_V290, WIDTHS_V290, _dual_certified_lp_lb, _earliest_and_wagon_tails, bounds_v290,
    deadhead_lower_bound, objective, time_indexed_pool_lp_lb,
)
from experiments.v290_world_sota.finalize_v290 import (
    MANIFEST_FILE, REG_FILE, REPORT_FILE, W2_FILE, W3_FILE, W3_SPEC, render_report,
)
from experiments.v290_world_sota import run_w3_blind_confirmation_v290 as v290_runner
from experiments.v290_world_sota.run_w3_blind_confirmation_v290 import (
    SEEDS, blind_cases, blind_summary, freeze, protocol, run_production_v290,
    run_saturated_v290, safe_v290, wilcoxon_pairs, worker,
)

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'experiments' / 'v290_world_sota'


# Pin the reviewed v2.15.0 successor sources while preserving the historical seal.
_V2150_AUDITED_SOURCES = {
        'amr_sched/algorithms/adaptive_servo_dock.py':
            'a1bf7378e1c09725b757beceaa20e4c48ecdb5063b79eeb9ef13182656a73ed2',
        'amr_sched/algorithms/bottleneck_capex.py':
            '741a8886f56357b8725381f3dfa4737a3f1db1a514bd024e9c59db5163917904',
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
        'amr_sched/rf_mars/traffic.py':
            'f2bd915c0d4d82285e5864c3aabeeb1dbb9ad412db63f6e3bde931554859dd98',
        'amr_sched/rust_reservation.py':
            '0668dc05c8c6e61a179cdab7557043ec880845e960cc3fa071e10dde30eaddf8',
        'amr_sched/unified_runtime/_adaptive_traffic_native.py':
            '8af6e87ecf127e07b4ee749cbd2a5f755393da20240d6ac905cb7b594c7c3651',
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
        'amr_sched/unified_runtime/physical_closed_loop.py':
            'bcddef31dc7513f232cc180b671610ac2ff8ad53cee35e832a3f47e7abd91220',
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
}


def _assert_historical_protocol(sealed, live):
    assert {k: v for k, v in sealed.items() if k != 'source_sha256'} == {
        k: v for k, v in live.items() if k != 'source_sha256'
    }
    sealed_sources, live_sources = sealed['source_sha256'], live['source_sha256']
    drift = {path: live_sources.get(path) for path in sealed_sources.keys() | live_sources.keys()
             if sealed_sources.get(path) != live_sources.get(path)}
    assert drift == _V2150_AUDITED_SOURCES


def _read_version() -> str:
    raw = (ROOT / 'pyproject.toml').read_text(encoding='utf-8')
    m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', raw)
    assert m is not None
    return m.group(1)


def test_w1_sgm_memir_causality_fork_isolation_and_order_independent_tolls():
    assert T6 == 'T6_sgm_memir'
    assert T6 in MODES and T6 in CONSOLE_MODES
    cfg = HJCoOptConfig()
    assert cfg.enable_traffic_production_feedback is False
    assert cfg.enable_regime_gated_feedback is False

    spec = load_scenario('railway01')
    eng = RFMarsEngine(
        spec, Workload(()), RunConfig(seed=10021, fleet_size=20, horizon_s=600),
        traffic_planner_mode=T6, traffic_audit=True,
    )
    ctrl = eng._traffic_treatment.sgm_memir
    assert isinstance(ctrl, SGMMemirTrafficController)
    prior = compute_haul_betweenness_prior(eng.router)
    assert len(prior) == len(eng.topology.nodes)
    assert all(0.0 <= v <= 1.0 + 1e-9 for v in prior.values())
    assert ctrl.allows_candidate(100, 100, finish_gain_s=0) is True
    assert ctrl.allows_candidate(100, 95, finish_gain_s=0) is True
    assert ctrl.allows_candidate(100, 105, finish_gain_s=50) is False

    # Shadow _fork must never leak future demand into the live controller
    first_node = next(iter(eng.topology.nodes))
    shadow, _ = _fork(eng, {})
    shadow.now = 60.0
    shadow._create_job('bogie', first_node, first_node, 'outbound')
    assert ctrl.demand_distribution(0.0) == {}

    # Process-internal returns and saturated offers must not deposit into exogenous demand
    eng._create_job('bogie', first_node, first_node, 'return')
    eng._create_job('bogie', first_node, first_node, 'nested_return')
    eng._create_job('bogie', first_node, first_node, 'saturated')
    assert ctrl.demand_distribution(0.0) == {}

    # Explicit exogenous deposit updates dual-timescale distribution causally
    ctrl.observe_release(10.0, first_node)
    dist = ctrl.demand_distribution(10.0)
    assert abs(sum(dist.values()) - 1.0) < 1e-9 and dist[first_node] == pytest.approx(1.0)

    # Directional toll cache must be 100% call-order independent within the same epoch
    lane = next(iter(eng.calendar.follow_meta))
    meta = eng.calendar.follow_meta[lane]
    eng.calendar.follow_bookings[f"corridor:{meta['group_id']}"].append((5, 35, 1, 'x'))
    eng.calendar.epoch += 1
    v0a = ctrl.directional_toll(eng.calendar, lane, 0, direction=-1)
    v10a = ctrl.directional_toll(eng.calendar, lane, 10, direction=-1)
    ctrl._toll_cache.clear()
    v10b = ctrl.directional_toll(eng.calendar, lane, 10, direction=-1)
    v0b = ctrl.directional_toll(eng.calendar, lane, 0, direction=-1)
    assert (v0a, v10a) == (v0b, v10b)
    assert ctrl.diagnostics()['telemetry'].get('sgm_nonzero_directional_tolls', 0) > 0

    # Delay cache must remain order-independent even AFTER the 256-entry ring buffer saturates
    for k in range(260):
        ctrl.observe_delay(float(k), 'lane:other_dummy_lane', 30.0)
    t_before = ctrl.directional_toll(eng.calendar, 'lane:probe_res', 100.0, direction=1)
    ctrl.observe_delay(100.0, 'lane:probe_res', 30.0)
    t_cached = ctrl.directional_toll(eng.calendar, 'lane:probe_res', 100.0, direction=1)
    ctrl._toll_cache.clear()
    t_fresh = ctrl.directional_toll(eng.calendar, 'lane:probe_res', 100.0, direction=1)
    assert t_before == 0.0 and t_cached == pytest.approx(t_fresh) and t_cached > 0.0


def test_w1_regime_gating_instant_release_and_g3_cbf_invariants():
    class _DummyEngine:
        now = 110.0
        _guard_waits_s = [400.0] * 24
        _bay_outages = {}
        _material_held_wagons = set()
        _release_hold_queue = [None]
        pending = {}

    hj = HJCoOpt(HJCoOptConfig(
        enable_traffic_production_feedback=True,
        enable_regime_gated_feedback=True,
        enable_bottleneck_intervention=True,
    ))
    eng_d = _DummyEngine()
    assert hj.is_severe_regime(eng_d) is False
    # Even if clamp was set within the 180s review window during an outage, recovery clears it immediately
    hj._pacing_clamp = True
    hj._last_forecast = 100.0
    assert hj.preventive_pacing(eng_d, 0) is False and hj._pacing_clamp is False
    eng_d._bay_outages = {('bogie_core', 'b1'): 5400}
    assert hj.is_severe_regime(eng_d) is True
    eng_d._bay_outages = {}
    eng_d._material_held_wagons = {1}
    assert hj.is_severe_regime(eng_d) is True

    # Fixed-G3 rollback & follow_gate closure invariants
    spec = load_scenario('railway03_slp')
    eng = RFMarsEngine(
        spec, Workload(()), RunConfig(seed=10021, fleet_size=8, horizon_s=600),
        traffic_planner_mode=T6, traffic_audit=True,
    )
    saved = eng.calendar.release_tail('o1', 0)
    eng.calendar.commit(((_Claim('node:phantom_res', 0, 2, 'o1'),), ()))
    assert 'node:phantom_res' in eng.calendar.bookings
    # Default empty-token restore preserves v2.7.0 idempotence; transactional rollback passes purge_empty=True
    eng.calendar.restore_tail('o1', saved)
    assert 'node:phantom_res' in eng.calendar.bookings
    eng.calendar.restore_tail('o1', saved, purge_empty=True)
    assert 'node:phantom_res' not in eng.calendar.bookings
    # Non-empty saved rollback ALWAYS purges phantom bookings on other resources even with default purge_empty=False
    eng.calendar.commit(((_Claim('node:orig_res', 0, 2, 'o1'),), ()))
    saved_nonempty = eng.calendar.release_tail('o1', 0)
    eng.calendar.commit(((_Claim('node:phantom_res2', 0, 2, 'o1'),), ()))
    eng.calendar.restore_tail('o1', saved_nonempty)
    assert 'node:phantom_res2' not in eng.calendar.bookings and 'node:orig_res' in eng.calendar.bookings
    eng.calendar.release_owner('o1')

    lane = next(iter(eng.calendar.follow_meta))
    meta = eng.calendar.follow_meta[lane]
    gate = f"follow_gate:{meta['group_id']}:{lane}"
    eng.calendar.closures[gate] = [(0, 3)]
    src_n = next(n for l, n in eng._arc_endpoints if l == lane)
    c_end = eng._step_conflict_end(Step(lane, 5), src_n, 0, 1)
    assert c_end is not None and c_end >= 3

    # Verify _plan_sipp_tail never produces a non-home hold exceeding MAX_DOCK_HOLD_S
    eng.calendar.closures[lane] = [(0, MAX_DOCK_HOLD_S + 20)]
    tail_steps = (Step(lane, 5), Step(f'node:{eng._arc_endpoints[(lane, src_n)]}', 1))
    assert eng._plan_sipp_tail('o2', src_n, tail_steps, 0, 1, min_hold_s=0, home_start=False) is None


def test_w1_cbf_safe_retreat_partial_tail_low_filtered_v_and_hj_recovery(monkeypatch):
    # 1. Immediate HJ pacing clamp release on final bay outage & material hold recovery
    spec = load_scenario('railway03_slp')
    eng_hj = RFMarsEngine(
        spec, Workload(()), RunConfig(seed=10021, fleet_size=8, horizon_s=600),
        traffic_planner_mode=T6,
        hj_coopt=HJCoOptConfig(
            enable_traffic_production_feedback=True,
            enable_regime_gated_feedback=True,
            enable_bottleneck_intervention=True,
        ),
    )
    eng_hj._bay_outages[('bogie', 'dock_bogie_sub_line')] = 110
    eng_hj.hj_coopt._pacing_clamp = True
    eng_hj.hj_coopt._last_forecast = 100.0
    eng_hj.now = 110.0
    eng_hj._end_bay_outage('bogie', 'dock_bogie_sub_line')
    assert eng_hj.hj_coopt.is_severe_regime(eng_hj) is False
    assert eng_hj.hj_coopt._pacing_clamp is False

    def book_tail(engine, carrier, source, remaining):
        start = int(engine.now)
        depart, _, claims = engine._plan_contiguous(
            remaining, start, str(carrier.job.id), start_node=source,
            footprint=carrier.vehicle.footprint, latest_departure=start,
        )
        assert depart == start and claims is not None
        engine.calendar.commit(claims)

    # 2. A blocked lane triggers a guarded hold and a retreat with a queued progress event.
    eng = RFMarsEngine(
        spec, Workload(()), RunConfig(seed=10601, fleet_size=8, horizon_s=600),
        traffic_planner_mode=T6, physical_feedback=True,
    )
    agent = eng.agents[0]
    eng._create_job('bogie', 'dock_mainline', 'dock_bogie_sub_line', 'outbound')
    job = eng.jobs[-1]
    route = eng._route(agent, job)
    assert route is not None
    approach_idx = next(i for i, s in enumerate(route) if s.resource == 'node:staging_buffers_approach_1_01')
    retreat_src = 'staging_buffers_approach_1_01'
    rem_unpicked = route[approach_idx + 1:]
    blocked_lane = rem_unpicked[0].resource
    eng.now = 10.0
    agent.job = job
    agent.resource = f'node:{retreat_src}'
    agent.steps = (Step(f'node:{retreat_src}', 1), *rem_unpicked)
    agent.index = 0
    agent.visited = set()
    book_tail(eng, agent, retreat_src, rem_unpicked)
    eng.calendar.closures[blocked_lane] = [(10, 10000)]

    monkeypatch.setattr(eng._headway.metric_shield, 'evaluate', lambda **_: ShieldResult(0., 0., 1, 1, 0.))
    eng._begin_step(agent, agent.steps[1])
    # Carrier must have logged CBFSafeRetreat AND queued an active motion event (zero stranding)
    assert any(ev[1] == 'CBFSafeRetreat' for ev in eng.event_log)
    assert any(ev[3] and ev[3][0] is agent for ev in eng.events), 'Retreating carrier was stranded!'
    assert eng._cbf_unapplied_interventions == 0

    # 3. Low filtered_v (0.10 m/s < legacy 0.25 floor) MUST be honored faithfully without floor override
    eng2 = RFMarsEngine(
        spec, Workload(()), RunConfig(seed=10601, fleet_size=8, horizon_s=600),
        traffic_planner_mode=T6, physical_feedback=True,
    )
    a2 = eng2.agents[0]
    eng2._create_job('bogie', 'dock_mainline', 'dock_bogie_sub_line', 'outbound')
    j2 = eng2.jobs[-1]
    r2 = eng2._route(a2, j2)
    app2 = next(i for i, s in enumerate(r2) if s.resource == 'node:staging_buffers_approach_1_01')
    rem2 = r2[app2 + 1:]
    eng2.now = 10.0
    a2.job = j2
    a2.resource = f'node:{retreat_src}'
    a2.steps = (Step(f'node:{retreat_src}', 1), *rem2)
    a2.index = 0
    a2.visited = set()
    orig_step = rem2[0]
    book_tail(eng2, a2, retreat_src, rem2)
    target = eng2._arc_endpoints[orig_step.resource, retreat_src]
    length = eng2._traffic_arc_index[retreat_src, target, orig_step.resource].length_m
    expected_slow = max(orig_step.seconds + 1, ceil(length / .10))
    shield = eng2._headway.metric_shield
    native = shield.evaluate

    def slow(**snapshot):
        if snapshot['command'][0] > .10:
            return ShieldResult(.10, 0., 1, 0, 0.)
        return native(**snapshot)

    monkeypatch.setattr(shield, 'evaluate', slow)
    eng2._begin_step(a2, a2.steps[1])
    assert a2.steps[1].seconds == expected_slow and a2.steps[1].seconds > orig_step.seconds * 3
    assert eng2._cbf_unapplied_interventions == 0

    # 3B. Zero filtered_v (0.0 m/s) MUST escalate cleanly to a verified G3-safe stop (never divide by zero / floor)
    eng2b = RFMarsEngine(
        spec, Workload(()), RunConfig(seed=10601, fleet_size=8, horizon_s=600),
        traffic_planner_mode=T6, physical_feedback=True,
    )
    a2b = eng2b.agents[0]
    eng2b._create_job('bogie', 'dock_mainline', 'dock_bogie_sub_line', 'outbound')
    j2b = eng2b.jobs[-1]
    r2b = eng2b._route(a2b, j2b)
    app2b = next(i for i, s in enumerate(r2b) if s.resource == 'node:staging_buffers_approach_1_01')
    rem2b = r2b[app2b + 1:]
    eng2b.now = 10.0
    a2b.job = j2b
    a2b.resource = f'node:{retreat_src}'
    a2b.steps = (Step(f'node:{retreat_src}', 1), *rem2b)
    a2b.index = 0
    a2b.visited = set()
    book_tail(eng2b, a2b, retreat_src, rem2b)
    monkeypatch.setattr(eng2b._headway.metric_shield, 'evaluate', lambda **_: ShieldResult(0., 0., 1, 0, 0.))
    eng2b._begin_step(a2b, a2b.steps[1])
    assert any(ev[1] == 'CBFSafeStop' for ev in eng2b.event_log)
    assert any(ev[3] and ev[3][0] is a2b for ev in eng2b.events)
    assert eng2b._cbf_unapplied_interventions == 0

    # 4. Partial 2-leg (delivered, home) & 1-leg (home) tails MUST rebook cleanly via _cbf_rebook_tail
    eng3 = RFMarsEngine(
        spec, Workload(()), RunConfig(seed=10601, fleet_size=8, horizon_s=600),
        traffic_planner_mode=T6, physical_feedback=True,
    )
    a3 = eng3.agents[0]
    eng3._create_job('bogie', 'dock_mainline', 'dock_bogie_sub_line', 'outbound')
    j3 = eng3.jobs[-1]
    r3 = eng3._route(a3, j3)
    picked_i = next(i for i, s in enumerate(r3) if s.milestone == 'picked')
    loaded_and_return = r3[picked_i + 1:]
    deliv_i = next(i for i, s in enumerate(loaded_and_return) if s.milestone == 'delivered')
    loaded_dur = sum(s.seconds for s in loaded_and_return[:deliv_i + 1])
    first_loaded_lane = loaded_and_return[0].resource
    first_ret_lane = loaded_and_return[deliv_i + 1].resource
    eng3.now = 10.0
    a3.job = j3
    j3.picked_s = 10.0
    a3.resource = 'node:dock_mainline'
    a3.steps = (Step('node:dock_mainline', 1), *loaded_and_return)
    a3.index = 0
    a3.visited = set()
    eng3.calendar.closures[first_loaded_lane] = [(12 + loaded_and_return[0].seconds, 10000)]
    eng3.calendar.closures[first_ret_lane] = [(12 + loaded_dur, 12 + loaded_dur + 10)]
    proceed, _, wait_added = eng3._cbf_rebook_tail(a3, 'dock_mainline', loaded_and_return, min_hold_s=2)
    assert proceed is False and wait_added >= 2


def test_w2_lp_dual_certificate_rejects_infeasible_unbounded_reduced_cost():
    # Exact adversarial LP probe: min x0 s.t. -x0 - 5e-10*x1 <= -100, x0,x1 >= 0.
    # Point (0, 2e11) is feasible with objective 0; HiGHS returns rc1 = -5e-10 on unbounded x1.
    # _dual_certified_lp_lb MUST NOT clip rc1 to 0 or certify 100!
    c = np.array([1.0, 0.0], dtype=np.float64)
    A_ub = csr_matrix(np.array([[-1.0, -5e-10]], dtype=np.float64))
    b_ub = np.array([-100.0], dtype=np.float64)
    res = linprog(c, A_ub=A_ub, b_ub=b_ub, bounds=[(0.0, None), (0.0, None)], method='highs')
    val, certified = _dual_certified_lp_lb(
        c, A_ub, b_ub, None, None,
        np.array([0.0, 0.0]), np.array([np.inf, np.inf]), res,
    )
    assert val == 0 and certified is False


def test_w2_dual_certified_bounds_and_non_ancestor_counterexample():
    # Adversarial synthetic instance accepted by verify_joint_schedule with a task outside completion ancestry:
    # Z* = 8 (0.done at [0,1), 0.extra at [1,11)); bounds_v290 and TI-LP must NEVER exceed Z* = 8 at any horizon!
    w0 = Wagon(release=0, due=100, weight=1, repair_class='STANDARD', completion='0.done')
    t0 = Task(id='0.done', wagon=0, predecessors=(), resource='bayA', duration=1)
    t1 = Task(id='0.extra', wagon=0, predecessors=(), resource='bayA', duration=10)
    inst = Instance(
        seed=1, wagons=(w0,), tasks=(t0, t1), bays={'bayA': 1}, vehicles=(), points=('p0',), weights=(8, 4, 1),
    )
    sched = {'0.done': Slot(0, 1, 'bayA:1'), '0.extra': Slot(1, 11, 'bayA:1')}
    ver = verify_joint_schedule(inst, sched)
    assert ver['valid'] and ver['objective'] == 8
    shop_adv = Shop(inst)
    lb_adv = bounds_v290(shop_adv)
    assert lb_adv['dual_certified'] is True
    assert lb_adv['all_tasks_completion_ancestors'] is False
    assert lb_adv['tight'] <= ver['objective']
    e, wt, anc = _earliest_and_wagon_tails(shop_adv)
    for horizon in (0, 1, 60):
        assert time_indexed_pool_lp_lb(shop_adv, list(inst.tasks), 1, e, wt, horizon, ancestors=anc) <= ver['objective']

    for seed, width in ((10051, 3), (10066, 6), (10076, 10)):
        shop = Shop(make_instance(seed, width))
        lb = bounds_v290(shop)
        ub = objective(shop, shop.build('coupled'))
        assert lb['dual_certified'] is True
        assert lb['all_tasks_completion_ancestors'] is True
        assert lb['deadhead_lb'] == deadhead_lower_bound(shop) >= 0
        assert lb['tight'] >= lb['tight_v280']
        assert lb['tight'] <= ub
        if width >= 10:
            assert lb['time_indexed_lp'] > lb['tight_v280']


def test_w2_crc_lns_v290_artifact_and_scaling():
    w2 = json.loads((DATA / W2_FILE).read_bytes())
    assert w2['smoke'] is False
    s = w2['summary']
    assert s['instances'] == 40 and s['widths'] == list(WIDTHS_V290)
    assert s['verifier_violations'] == 0
    assert s['negative_bound_gaps'] == 0
    assert s['exact_lb_soundness']['optimal_instances'] >= 10
    assert s['exact_lb_soundness']['all_ti_lp_le_exact_opt'] is True
    assert s['overall_v290_wins_vs_v280'] >= 25
    assert s['overall_v290_losses_vs_v280'] <= 2
    assert s['large_W8_15_mean_delta_vs_v280'] < -1000.0
    assert s['large_W8_15_mean_delta_vs_ref'] < -1500.0
    assert s['matched_trace_summary']['parity_mismatches'] == 0
    assert s['matched_trace_summary']['mean_ratio'] > 1.5
    assert w2['by_W']['12']['lb_gain_pct'] > 50.0
    assert w2['by_W']['15']['lb_gain_pct'] > 100.0
    for row in w2['instances']:
        assert row['negative_bound_gaps'] == 0
        assert row['lower_bounds']['dual_certified'] is True
        for arm in (ARM_V280, ARM_V290):
            assert 'search_elapsed_s' in row['arms'][arm] and 'verify_elapsed_s' in row['arms'][arm]


def test_w3_frozen_protocol_custody_scorecards_and_live_replay():
    spec_raw = (DATA / W3_SPEC).read_bytes()
    assert b'\r' not in spec_raw, 'Frozen protocol must preserve LF line endings'
    spec = json.loads(spec_raw)
    fp = spec['frozen_protocol_sha256']
    protocol_payload = {key: value for key, value in spec.items() if key != 'frozen_protocol_sha256'}
    assert digest(protocol_payload) == fp
    assert spec['seeds'] == list(SEEDS) == list(range(10901, 10921))
    live = protocol()
    _assert_historical_protocol(protocol_payload, live)

    w3 = json.loads((DATA / W3_FILE).read_bytes())
    assert w3['smoke'] is False
    assert w3['frozen_protocol_sha256'] == fp
    assert w3['case_plan_sha256'] == spec['case_plan_sha256']
    assert len(w3['runs']) == len(blind_cases()) == 610
    assert w3['panel_complete'] is True
    assert w3['missing_cases_count'] == w3['duplicate_cases_count'] == 0
    assert w3['safety_failures'] == []
    assert all(safe_v290(r) for r in w3['runs'])
    assert all(r.get('cbf_unapplied_interventions', 0) == 0 for r in w3['runs'])
    # Suite B rows explicitly record physical_shield_evaluated=False and bom_gate_applicable=False
    suite_b = [r for r in w3['runs'] if r['suite'] == 'B_saturated']
    assert len(suite_b) == 120
    suite_a = [r for r in w3['runs'] if r['suite'].startswith('A_')]
    assert len(suite_a) == 490 and all(r['physical_shield_evaluated'] is True for r in suite_a)
    assert all(r.get('physical_shield_evaluated') is False and r.get('bom_gate_applicable') is False for r in suite_b)
    # Recompute Wilcoxon + Holm inference deterministically and verify exact match
    assert w3['comparisons'] == wilcoxon_pairs(w3['runs'])

    # Live bit-exact replay check on one sealed Suite B cyclic T6 blind run
    sample = next(
        r for r in w3['runs']
        if r['suite'] == 'B_saturated' and r['cell'] == 'railway01' and r['arm'] == T6 and r['seed'] == SEEDS[0]
    )
    replayed = run_saturated_v290(
        dict(suite='B_saturated', cell='railway01', scenario='railway01', arm=T6, seed=SEEDS[0])
    )
    for k in (
        'completed_transports', 'jobs_per_hour', 'deadhead_per_completed_transport_s',
        'collisions', 'livelocks', 'stranded_tours', 'g3_verifier_rejections',
    ):
        assert replayed[k] == sample[k], f'Live replay mismatch on {k}'

    # Suite B undefined major endpoint MUST block combined I5_ELIGIBLE promotion
    corrupted = [dict(r) for r in w3['runs']]
    for r in corrupted:
        if r['suite'] == 'B_saturated' and r['arm'] == T6:
            r['deadhead_per_completed_transport_s'] = None
    corrupted_summary = blind_summary(corrupted, spec, smoke=False)
    for arm in ('T6_SGM_MEMIR', 'T6_ClosedLoop'):
        card = corrupted_summary['scorecards']['combined_promotion'][arm]
        assert card['decision'] == 'HOLD / INCONCLUSIVE'
        assert card['suite_B_undefined_major']

    # Strict custody: freeze(require_existing=True) rejects missing seal, worker rejects bogus protocol_sha256
    with pytest.raises(FileNotFoundError):
        freeze(DATA / 'nonexistent_protocol_seal.spec', require_existing=True)
    with pytest.raises(RuntimeError):
        worker(dict(suite='B_saturated', cell='railway01', scenario='railway01', arm=T6, seed=SEEDS[0], protocol_sha256='unregistered'))


def test_w3_incomplete_or_duplicate_panel_blocks_both_t6_arms():
    spec = json.loads((DATA / W3_SPEC).read_bytes())
    rows = json.loads((DATA / W3_FILE).read_bytes())['runs']
    # Construct an eligible control by eliminating the cyclic T6 deadhead harm versus T0.
    baseline_deadhead = {
        r['seed']: r['deadhead_per_completed_transport_s'] for r in rows
        if r['suite'] == 'B_saturated' and r['cell'] == 'railway01' and r['arm'] == T0
    }
    for r in rows:
        if r['suite'] == 'B_saturated' and r['cell'] == 'railway01' and r['arm'] == T6:
            r['deadhead_per_completed_transport_s'] = baseline_deadhead[r['seed']]
    control = blind_summary(rows, spec)
    assert control['panel_complete'] is True
    t6_arms = ('T6_SGM_MEMIR', 'T6_ClosedLoop')
    for arm in t6_arms:
        card = control['scorecards']['combined_promotion'][arm]
        assert card['suite_A_decision'] == card['decision'] == 'I5_ELIGIBLE'

    remaining = [
        r for r in rows
        if (r['suite'], r['cell'], r['arm']) != ('B_saturated', 'railway03_slp', T6)
    ]
    assert len(remaining) == 590
    incomplete = blind_summary(remaining, spec)
    assert incomplete['panel_complete'] is False
    assert incomplete['missing_cases_count'] == 20
    assert incomplete['duplicate_cases_count'] == 0
    tree = incomplete['scorecards']['suite_B_saturated']['railway03_slp']
    assert tree['assigned_runs'] == 60 and tree['observed_runs'] == tree['safe_runs'] == 40
    for arm in t6_arms:
        card = incomplete['scorecards']['combined_promotion'][arm]
        assert card['suite_A_decision'] == card['decision'] == 'HOLD / INCONCLUSIVE'
        assert card['suite_B_safe'] is False

    duplicate = blind_summary([*rows[:-1], rows[-2]], spec)
    assert duplicate['panel_complete'] is False
    assert duplicate['missing_cases_count'] == duplicate['duplicate_cases_count'] == 1
    for arm in t6_arms:
        assert duplicate['scorecards']['combined_promotion'][arm]['decision'] == 'HOLD / INCONCLUSIVE'


def test_w3_worker_rejects_altered_case_and_tampered_seal(tmp_path, monkeypatch):
    spec = json.loads((DATA / W3_SPEC).read_bytes())
    historical = {key: value for key, value in spec.items() if key != 'frozen_protocol_sha256'}
    _assert_historical_protocol(historical, protocol())
    # Exercise case validation against the original sealed manifest after checking the successor pins.
    monkeypatch.setattr(v290_runner, 'v290_source_hashes', lambda: spec['source_sha256'])
    case = next(c for c in blind_cases() if c['suite'] == 'B_saturated' and c['seed'] == SEEDS[0])
    case = dict(case, protocol_sha256=spec['frozen_protocol_sha256'])
    with pytest.raises(RuntimeError, match='outside the canonical case plan'):
        worker(dict(case, horizon_s=120))

    spec_path = tmp_path / W3_SPEC
    spec['saturated_horizon_s'] = 120
    spec_path.write_text(json.dumps(spec), encoding='utf-8')
    with pytest.raises(RuntimeError, match='frozen protocol seal'):
        worker(dict(case, spec_path=spec_path))


def test_w3_worker_rejects_modified_seal_with_recomputed_digest(tmp_path):
    spec = dict(protocol(), saturated_horizon_s=120)
    forged_sha = digest(spec)
    spec_path = tmp_path / W3_SPEC
    spec_path.write_text(
        json.dumps(dict(spec, frozen_protocol_sha256=forged_sha)), encoding='utf-8', newline='\n',
    )
    case = next(c for c in blind_cases() if c['suite'] == 'B_saturated' and c['seed'] == SEEDS[0])
    with pytest.raises(RuntimeError, match='differs from live source'):
        worker(dict(case, spec_path=spec_path, protocol_sha256=forged_sha))


def test_w3_s3_followup_refreshes_event_time_balance_and_stale_epochs(monkeypatch):
    from amr_sched.unified_runtime.session import UnifiedSession

    run = UnifiedSession.run
    calls = []

    def inject_followup_violations(self, target_s):
        frame = run(self, target_s)
        calls.append(target_s)
        if len(calls) == 2:
            self._engine._event_agv_s['idle_s'] += 1.0
            self._engine._traffic_counts['stale_epoch_rejections'] += 1
        return frame

    monkeypatch.setattr(UnifiedSession, 'run', inject_followup_violations)
    row = run_production_v290(dict(
        suite='A_shocks', cell='S3_HeavyReworkSurge', arm='T6_ClosedLoop', seed=10021, horizon_s=1800,
    ))
    assert calls == [1800, 9000]
    assert row['event_time_balance_ok'] is False
    assert row['stale_epoch_rejections'] >= 1
    assert safe_v290(row) is False


def test_w3_s3_followup_safety_counters_measured_over_full_window(monkeypatch):
    from amr_sched.unified_runtime.session import UnifiedSession

    orig_run = UnifiedSession.run
    calls = []

    def _wrapped(self, target_s):
        res = orig_run(self, target_s)
        calls.append(target_s)
        if len(calls) == 2:
            self._engine._cbf_unapplied_interventions = 1
            self._engine._cbf_safe_retreats = 23
        return res

    monkeypatch.setattr(UnifiedSession, 'run', _wrapped)
    row = run_production_v290(dict(
        suite='A_shocks', cell='S3_HeavyReworkSurge', arm='T6_ClosedLoop', seed=10021, horizon_s=1800,
    ))
    assert calls == [1800, 9000]
    assert row['cbf_unapplied_interventions'] == 1
    assert row['cbf_safe_retreats'] == 23
    assert safe_v290(row) is False


def test_v290_report_registry_manifest_and_hygiene():
    assert _read_version() in {'2.9.0', '2.10.0', '2.11.0', '2.12.0', '2.13.0', '2.14.0', '2.15.0'}
    w2 = json.loads((DATA / W2_FILE).read_bytes())
    w3 = json.loads((DATA / W3_FILE).read_bytes())
    spec = json.loads((DATA / W3_SPEC).read_bytes())
    report = (DATA / REPORT_FILE).read_text(encoding='utf-8')
    assert report == render_report(w2, w3, spec)
    assert (
        "- **Runtime Defaults & HIL Status**: Live defaults remain `traffic_planner_mode='T0_contiguous'` "
        'and `enable_traffic_production_feedback=False`; hardware status remains '
        '`HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT`.'
    ) in report
    assert '490/490 Suite A production runs passed all safety, G3, conservation, BOM, and physical CBF shield gates (0 unapplied CBF interventions).' in report
    assert '120/120 Suite B saturated-traffic runs passed all applicable traffic, G3, and conservation invariants (`bom_gate_applicable=False`, `physical_shield_evaluated=False`).' in report
    assert '| TI-LP Only | Composite LB v2.9.0 |' in report
    assert '`max(v2.8.0 cuts, Sousa-Wolsey TI-LP) + c * deadhead_lower_bound`' in report
    for width, summary in w2['by_W'].items():
        bounds = [r['lower_bounds'] for r in w2['instances'] if r['W'] == int(width)]
        lp = mean(r['time_indexed_lp'] for r in bounds)
        composite = mean(r['tight'] for r in bounds)
        assert f'| `{width}` | {len(bounds)} | {summary["mean_lb_v280"]:.1f} | {lp:.1f} | **{composite:.1f}** |' in report
    means = {r['arm']: r['deadhead_per_completed_transport_s'] for r in w3['cell_means'] if r['cell'] == 'railway01'}
    pct = 100.0 * (means[T3] - means[T6]) / (means[T3] - means[T0])
    direct = next(c for c in w3['comparisons'] if (c['cell'], c['arm'], c['comparator'], c['endpoint'])
                  == ('railway01', T6, T3, 'deadhead_per_completed_transport_s'))
    assert f'by {pct:.1f}%' in report
    assert f'{direct["mean_delta"]:+.2f} s/transport, Holm `p={direct["p_holm"]}`' in report
    reg = json.loads((DATA / REG_FILE).read_bytes())
    assert reg['version'] == '2.9.0'
    assert reg['frozen_protocol_sha256'] == spec['frozen_protocol_sha256']
    assert reg['defaults']['traffic_planner_mode'] == 'T0_contiguous'
    assert reg['defaults']['enable_traffic_production_feedback'] is False
    assert reg['hil_status'] == 'HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT'
    for key in ('panel_complete', 'missing_cases_count', 'duplicate_cases_count'):
        assert reg[key] == w3[key]
    assert reg['combined_promotion'] == w3['scorecards']['combined_promotion']

    manifest_raw = (DATA / MANIFEST_FILE).read_bytes()
    assert b'\r' not in manifest_raw
    entries = dict(
        line.split(maxsplit=1)[::-1]
        for line in manifest_raw.decode('utf-8').splitlines() if line.strip()
    )
    assert set(entries) == {W2_FILE, W3_SPEC, W3_FILE, REG_FILE, REPORT_FILE}
    for fname, expected in entries.items():
        actual = sha256((DATA / fname).read_bytes()).hexdigest()
        assert actual == expected, f'Manifest SHA-256 mismatch for {fname}'

    assert list(DATA.glob('.*checkpoints')) == []
    host_path = re.compile(r'(?i)(?:e:[/\\]+remote|c:[/\\]+users)')
    for fname in (W2_FILE, W3_SPEC, W3_FILE, REG_FILE, REPORT_FILE):
        assert not host_path.search((DATA / fname).read_text(encoding='utf-8')), f'Host path leaked in {fname}'
