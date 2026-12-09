"""Plan v14 runtime and independent exact-schedule verification gates."""
from collections import Counter
from dataclasses import replace
from math import isclose
from pathlib import Path

import pytest

from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload, make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.integrated_model import (
    BOGIE_BLOCKS, NESTED_WORK_S, PROFILES, IntegratedScheduleConfig, RepairClass,
)
from amr_sched.unified_runtime.models import ContractStage
from amr_sched.unified_runtime.presets import MODEL_PRESETS, resolve_preset
from amr_sched.unified_runtime.session import UnifiedSession
from experiments.v260_integrated_prod_logistics.exact_joint_cpsat import (
    Slot, make_instance, verify_joint_schedule,
)
from experiments.v260_integrated_prod_logistics.joint_schedulers import Shop

ROOT = Path(__file__).resolve().parents[1]


def session(preset='M2-Ext', *, workload=None, fleet=24, horizon=36000, **kwargs):
    return UnifiedSession.from_preset(
        'v260-gate', preset=preset, workload=workload or make_workload(10001, waves=1, wagons_per_wave=4),
        config=RunConfig(seed=10001, fleet_size=fleet, horizon_s=horizon),
        frame_retention=1, tick_s=horizon, **kwargs,
    )


@pytest.mark.parametrize('preset,topology,inventory,asrs', [
    ('M2-Lite', 'flat_4branch', 'legacy_accounting', False),
    ('M2-Std', 'flat_4branch', 'strict_causal', True),
    ('M2-Ext', 'nested_blocks', 'strict_causal', True),
])
def test_legacy_presets(preset, topology, inventory, asrs):
    s = session(preset)
    p = s.latest_frame.source_provenance
    assert (p['model_preset'], p['process_topology_mode'], p['wms_inventory_mode'], p['asrs_physical_dispatch']) == (
        preset, topology, inventory, asrs)
    assert not s._engine.integrated_config.class_enabled
    assert s._engine.integrated_config.station_priority_mode == 'fifo'
    assert s._engine.machine_work_scale == 1
    assert set(MODEL_PRESETS) == {'M2-Lite', 'M2-Std', 'M2-Ext'}
    assert 'wheelset-1' not in (ROOT / 'web/server.py').read_text(encoding='utf-8')


def test_repair_assignment_and_runtime_due_date_and_context():
    mix = IntegratedScheduleConfig(repair_class_mix='balanced')
    classes = {i: mix.repair_class(10001, i) for i in range(80)}
    assert classes == {i: mix.repair_class(10001, i) for i in reversed(range(80))}
    assert set(classes.values()) == set(RepairClass)
    assert classes != {i: mix.repair_class(10002, i) for i in range(80)}
    wl = Workload((WagonSpec(0, 0, 180, (1100, 800, 600, 600), 220),))
    durations = []
    for cls in (RepairClass.LIGHT, RepairClass.HEAVY):
        s = session(workload=wl, repair_class_mix={cls.value: 1.})
        s.step_to(240)
        engine = s._engine
        wagon = engine.wagons[0]
        assert engine._repair_classes == {0: cls}
        job = next(j for j in engine.jobs if j.wagon == 0 and j.component == 'bogie')
        ctx = engine._job_context(job)
        assert job.due_s == PROFILES[cls].due_window_s
        assert ctx['repair_class'] == cls.value and ctx['tardiness_weight'] == PROFILES[cls].tardiness_weight
        assert ctx['nested_parent_child_criticality']['pending_child']
        assert ctx['nested_parent_child_criticality']['parent'] == 'bogie'
        assert ctx['nested_parent_child_criticality']['child'] == 'wheelset'
        assert ctx['nested_parent_child_criticality']['bogie_path_s'] > 0
        assert ctx['downstream_bottleneck_slack_s'] <= ctx['due_date_slack_s'] < job.due_s
        durations.append(engine._duration(wagon, 'bogie_core'))
    assert durations[0] < durations[1]


def test_equal_budget_matches_flat_reference_including_coupled_recipe():
    matched = resolve_preset('M2-Ext-Matched', {'repair_class_mix': 'balanced'})
    assert matched['work_budget_matched'] is True and matched['repair_class_mix'] == 'balanced'
    wl = make_workload(10001, waves=1, wagons_per_wave=50)
    engines = [session(p, workload=wl, repair_class_mix='balanced')._engine
               for p in ('M2-Std', 'M2-Ext', 'M2-Ext-Matched')]
    flat, raw, normalized = engines
    assert 0 < normalized.machine_work_scale < 1
    assert raw.expected_machine_work_s > flat.expected_machine_work_s
    assert abs(normalized.expected_machine_work_s / flat.expected_machine_work_s - 1.) <= .02
    assert raw._repair_classes == normalized._repair_classes == flat._repair_classes
    assert raw._rework == normalized._rework == flat._rework
    mean_extra_per_wagon = sum(prob * sum(extra * PROFILES[cls].multipliers[index] for extra, index in
                                          [(NESTED_WORK_S['bogie'], 1), (NESTED_WORK_S['wheelset'], 2)])
                               for cls, prob in zip(RepairClass, IntegratedScheduleConfig(repair_class_mix='balanced').probabilities))
    assert isclose(raw.expected_machine_work_s - flat.expected_machine_work_s, len(wl.wagons) * mean_extra_per_wagon)
    w_raw, w_norm = raw.wagons[0], normalized.wagons[0]
    assert isclose(sum(normalized._duration(w_norm, s) for s in BOGIE_BLOCKS),
                   raw._duration(w_raw, 'bogie') * normalized.machine_work_scale)
    for engine in engines:
        w = engine.wagons[0]
        mid = 300
        assert isclose(engine._duration(w, 'wheelset'), engine.wheelset_device_time(0, mid, magnetic=True)
                       + engine.wheelset_device_time(0, engine._coupled_wheelset_work_s - mid))


@pytest.mark.parametrize('kwargs', [
    {'bay_capacities_override': {'assembly': 0}}, {'bay_capacities_override': {'bad': 2}},
    {'fleet_mix_override': {'Light_Flat_AGV': 10}}, {'fleet_mix_override': {'Heavy': -1}},
    {'station_priority_mode': 'random'}, {'repair_class_mix': 'bad'},
    {'repair_class_mix': {'LIGHT': 0}}, {'repair_class_mix': {'LIGHT': float('nan')}},
    {'work_budget_matched': 1},
])
def test_invalid_integrated_config(kwargs):
    with pytest.raises(ValueError):
        IntegratedScheduleConfig(**kwargs)


def test_bay_override_is_used_by_actual_parallel_station():
    wl = Workload(tuple(WagonSpec(i, 0, 500, (680,) * 4, 500) for i in range(4)))
    for bays in (1, 3):
        s = session(workload=wl, bay_capacities_override={'disassembly': bays, 'bogie': 1, 'wheelset': bays})
        s.step_to(80)
        engine = s._engine
        assert sum(w.disassembly_start_s == 0 for w in engine.wagons.values()) == bays
        assert all(engine._bay_capacities[block] == 1 for block in BOGIE_BLOCKS)
        assert all(place.capacity == bays for place in s._whole_line.runtime.places)


def test_fleet_override_enforces_actual_carrier_inventory():
    chosen = {'Frame_AGV': 4, 'Wheelset_AGV': 3, 'Flex_Medium_AGV': 5, 'Light_Flat_AGV': 12}
    s = session(fleet_mix_override=chosen)
    assert Counter(a.vehicle.name for a in s._engine.agents) == chosen
    assert {v.name for v in s._engine._planning_classes} == set(chosen)
    with pytest.raises(ValueError, match='fleet_size'):
        session(fleet=25, fleet_mix_override=chosen)


def test_station_queue_policy_changes_contended_start_order():
    mix = IntegratedScheduleConfig(repair_class_mix='balanced')
    ids = {c: next(i for i in range(50) if mix.repair_class(10001, i) == c) for c in RepairClass}
    # The long blocking job starts before either candidate is released. The light
    # candidate arrives after the heavy one, but has both lower work and earlier due date.
    wl = Workload((WagonSpec(ids[RepairClass.STANDARD], 0, 700, (700,) * 4, 500),
                   WagonSpec(ids[RepairClass.HEAVY], 1, 600, (700,) * 4, 500),
                   WagonSpec(ids[RepairClass.LIGHT], 2, 350, (700,) * 4, 500)))
    winners = {}
    for mode in ('fifo', 'edd', 'spt', 'cr', 'bottleneck_slack', 'coupled_lookahead'):
        s = session(workload=wl, repair_class_mix='balanced', station_priority_mode=mode,
                    bay_capacities_override={'disassembly': 1})
        s.step_to(700)
        winners[mode] = next(w.spec.id for w in s._engine.wagons.values() if w.disassembly_start_s == 700)
    assert winners['fifo'] == ids[RepairClass.HEAVY]
    assert winners['edd'] == winners['spt'] == ids[RepairClass.LIGHT]


def test_nested_custody_and_full_independent_bom_ledger():
    wl = make_workload(10001, waves=4, wagons_per_wave=1, wave_period_s=3000, release_jitter_s=0)
    s = session(workload=wl, fleet=40, repair_class_mix='heavy_peak', station_priority_mode='coupled_lookahead')
    frame = s.run(36000)
    assert all(w.completed_s is not None for w in s._engine.wagons.values())
    bom = frame.state['subline_kitting']
    assert bom['completed_wagon_bom_coverage_ratio'] == 1.0
    assert bom['unreleased_expected_cross_line_transfers'] == bom['unreleased_expected_asrs_transfers'] == 0
    assert bom['expected_bom_cross_line_transfers'] == 4 * 4 * 2
    state = s._custody.checkpoint()
    workpieces = state.workpieces
    assert all(key == piece.workpiece_id for key, piece in workpieces.items())
    receipt_ids = {r.id for r in state.receipts}
    assert len(receipt_ids) == len(state.receipts)
    by_id = {r.id: r for r in state.receipts}
    assert all(r.workpiece_id in workpieces for r in state.receipts)
    histories = {key: [piece.holder_history[0]] for key, piece in workpieces.items()}
    for r in state.receipts:
        if r.parent_id is not None:
            predecessor = by_id[r.parent_id]
            assert predecessor.workpiece_id == r.workpiece_id
            assert predecessor.time_s <= r.time_s
        if r.custody_change:
            history = histories[r.workpiece_id]
            assert history[-1] == r.custody_change.from_holder_id
            history.append(r.custody_change.to_holder_id)
    assert all(tuple(histories[key]) == p.holder_history and histories[key][-1] == p.current_holder
               for key, p in workpieces.items())
    rf_deliveries = [r for r in state.receipts if str(r.line_id) == 'rf-mars' and r.stage is ContractStage.DELIVERY_RECEIPT]
    assert len(rf_deliveries) == 32
    for wagon_id in s._engine.wagons:
        pieces = [workpieces[r.workpiece_id] for r in rf_deliveries if
                  str(r.job_id).startswith('rf-return-') and str(r.job_id).endswith(f'W{wagon_id}')]
        assert len({p.workpiece_id for p in pieces}) == 4
        assert Counter(str(p.current_holder) for p in pieces) == {
            s._engine.topology.facilities['bogie'][0]: 1, s._engine.topology.facilities['assembly'][0]: 3,
        }
    assert frame.state['mes_wms']['summary']['conservation_ok']


def test_verifier_rejects_nested_precedence_wagon_release_wrong_bay_and_agv():
    instance = make_instance(10051, 3)
    good = Shop(instance).build('fifo')
    assert verify_joint_schedule(instance, good)['valid']
    bad = dict(good, **{'0.bogie_close': replace(good['0.bogie_close'], start=0),
                        '0.main_disassembly': Slot(-1, good['0.main_disassembly'].end, 'valve:1'),
                        '0.bogie_out': replace(good['0.bogie_out'], unit='Flat')})
    result = verify_joint_schedule(instance, bad)
    assert not result['valid'] and result['objective'] is None
    assert any('wheelset_return -> 0.bogie_close' in e for e in result['errors'])
    for cause in ('release/interval', 'wrong bay', 'AGV incompatibility'):
        assert any(cause in e for e in result['errors'])


def test_verifier_rejects_agv_deadhead_and_parallel_bay_overlap():
    instance = make_instance(10051, 3)
    good = Shop(instance).build('fifo')
    bad = dict(good)
    bad['0.bogie_out'] = Slot(0, good['0.bogie_out'].end - good['0.bogie_out'].start, 'Frame')
    bad['1.main_disassembly'] = replace(good['1.main_disassembly'], unit=good['0.main_disassembly'].unit)
    errors = verify_joint_schedule(instance, bad)['errors']
    assert any('Frame <home> -> 0.bogie_out: overlap/deadhead' in e for e in errors)
    assert any('main_disassembly:1' in e and 'overlap/deadhead' in e for e in errors)


def test_hj_atomic_switches_use_shared_feasible_set(monkeypatch):
    from amr_sched.algorithms import HJCoOpt, HJCoOptConfig

    cfg = HJCoOptConfig()
    assert all(getattr(cfg, name) for name in ('enable_release_pacing', 'enable_adaptive_admission',
                                               'enable_coupled_station_priority', 'enable_chain_agv_dispatch'))
    s = session('M2-Std', hj_coopt=cfg, repair_class_mix='standard')
    e = s._engine
    a, b = list(e.wagons.values())[:2]
    e._release_hold_queue.extend((a, b))
    e.active_wagons = 4
    monkeypatch.setattr(e.hj_coopt, 'projection', lambda engine, wagon, stage: (1000 if wagon is a else -1000, 0, 100, 0))
    monkeypatch.setattr(e, '_duration', lambda wagon, stage: 300 if wagon is a else 305)
    assert e.hj_coopt.admission(e) == 1
    assert HJCoOpt(replace(cfg, enable_release_pacing=False)).admission(e) == 0

    e.active_wagons = cfg.min_wip + 1
    assert e.hj_coopt.admission(e) is None
    fixed = HJCoOpt(replace(cfg, enable_adaptive_admission=False, enable_release_pacing=False))
    assert fixed.admission(e) == 0

    assert e.hj_coopt.station_priority(e, b, 'disassembly', 305) < e.hj_coopt.station_priority(e, a, 'disassembly', 300)
    spt = HJCoOpt(replace(cfg, enable_coupled_station_priority=False))
    assert spt.station_priority(e, a, 'disassembly', 300) < spt.station_priority(e, b, 'disassembly', 305)

    from types import SimpleNamespace

    jobs = [SimpleNamespace(id=1, released_s=0), SimpleNamespace(id=2, released_s=10)]
    agents = [SimpleNamespace(id=0)]
    costs = {(0, 1): 100, (0, 2): 10}
    single = HJCoOpt(replace(cfg, enable_chain_agv_dispatch=False))
    assert e.hj_coopt.match(jobs, agents, costs, set())[0].job_id == 2
    assert single.match(jobs, agents, costs, set())[0].job_id == 1
    assert single.match(jobs, agents, costs, {1})[0].job_id == 2
    assert not session('M2-Std', hj_coopt=single.config)._engine.dispatch_chaining


def test_offered_cohort_counts_unfinished_and_uses_arrival_clock():
    from experiments.v260_integrated_prod_logistics.runtime_study import cohort_metrics

    rows = [dict(arrival_s=20, due_s=80, weight=1, completion_s=60),
            dict(arrival_s=30, due_s=60, weight=4, completion_s=None),
            dict(arrival_s=40, due_s=120, weight=2, completion_s=None)]
    assert cohort_metrics(rows, 100) == dict(N_offered=3, N_completed=1, completion_ratio=1/3,
        on_time_ratio=1/3, within_3h_ratio=1/3, restricted_turnaround_s=170/3,
        weighted_tardiness_s=160/3, unfinished_tardiness_count=1, completed_turnaround_s=40)


def test_hj_live_outages_drain_and_restore():
    from amr_sched.algorithms import HJCoOptConfig

    s = session('M2-Ext', hj_coopt=HJCoOptConfig(), repair_class_mix='heavy_peak')
    e = s._engine
    e.schedule_fleet_outage(0, 600, tuple(range(len(e.agents))))
    stage = 'bogie_core'
    facility = e.topology.facilities[e._bogie_bay_aliases[stage]][0]
    e._at(100, e._begin_bay_outage, stage, facility, 1100)
    frame = s.run(36000)
    events = [(event[0], event[1]) for event in e.event_log]
    assert all(pair in events for pair in [(0, 'fleet_outage'), (600, 'fleet_recovered'),
                                          (100, 'fault_bay_outage'), (1100, 'bay_restored')])
    assert not [t for t, name in events if name == 'assigned' and t < 600]
    assert not e._fleet_unavailable and not e._bay_outages
    assert frame.state['rf_mars']['safety']['conflicting_occupancy'] == 0
    assert frame.state['mes_wms']['summary']['conservation_ok']
    assert frame.state['subline_kitting']['completed_wagon_bom_coverage_ratio'] == 1.0


def test_p2_recal_and_p5_artifacts():
    import json
    from itertools import product

    from experiments.v260_integrated_prod_logistics.regimes import CALIBRATED_REGIME_SPECS
    from experiments.v260_integrated_prod_logistics.run_p5_hj_coopt import ARMS, DEV_SEEDS, EXACT_CASES
    from experiments.v260_integrated_prod_logistics.runtime_study import HERE, assert_safe, cohort_metrics
    from dataclasses import asdict
    from amr_sched.algorithms import HJCoOptConfig

    recal = json.loads((HERE / 'p2_recalibration_and_fleet_diag.json').read_text(encoding='utf8'))
    assert recal['calibrated_regimes'] == [asdict(r) for r in CALIBRATED_REGIME_SPECS]
    assert len(recal['original_grid_within_cell']) == 54 and len(recal['diagnostic_runs']) == 72
    assert len(recal['calibration_runs']) == 25 and len(recal['diagnostic_paired']) == 18
    assert {r['seed'] for r in recal['calibration_runs']} == set(range(10011, 10016))
    for rid, summary in recal['calibration_summary'].items():
        assert .15 <= summary['on_time_ratio'] <= .35
        if rid != 'R1':
            assert .30 <= summary['completion_ratio'] <= .65
    p5 = json.loads((HERE / 'p5_hj_coopt_and_ablation.json').read_text(encoding='utf8'))
    rows = p5['runtime']['rows']
    assert p5['regime_specs'] == recal['calibrated_regimes']
    from experiments.v270_commitment_dynamic_opt.runtime_study import SWITCHES
    cfg = asdict(HJCoOptConfig())
    assert all(cfg.pop(key) is False for key in SWITCHES)
    assert cfg.pop('enable_traffic_production_feedback') is False
    assert cfg.pop('enable_regime_gated_feedback') is False
    assert cfg.pop('enable_kitting_balanced_dispatch') is False
    assert cfg.pop('enable_mix_guarded_chaining') is False
    assert p5['hj_config'] == cfg
    assert len(rows) == 250 and {(r['seed'], r['regime'], r['policy']) for r in rows} == set(product(
        DEV_SEEDS, [r.id for r in CALIBRATED_REGIME_SPECS], ARMS))
    assert p5['exact']['violation_count'] == p5['exact']['negative_bound_gaps'] == 0
    assert [(r['seed'], r['wagons']) for r in p5['exact']['rows']] == list(EXACT_CASES)
    assert p5['exact']['warm_start_iterations'] == p5['exact']['extension_iterations'] == 180
    for row in p5['exact']['rows']:
        instance = make_instance(row['seed'], row['wagons'])
        assert len(row['algorithms']) == 8
        for result in row['algorithms'].values():
            audit = verify_joint_schedule(instance, {k: Slot(**v) for k, v in result['schedule'].items()})
            assert audit['objective'] == result['objective'] and not audit['errors']
            assert result['certified_bound_gap'] >= 0
            assert result['gap_to_incumbent'] == (audit['objective'] - row['cpsat_incumbent']) / row['cpsat_incumbent']
    for arm, switches in p5['ablation_switches'].items():
        for row in (r for r in rows if r['policy'] == arm):
            for disabled, counters in (('enable_release_pacing', ('paced_selection', 'pacing_defer')),
                                       ('enable_coupled_station_priority', ('coupled_station_score',)),
                                       ('enable_chain_agv_dispatch', ('chain_dispatch_score', 'chain_candidate_score'))):
                if disabled in switches:
                    assert not set(counters) & set(row['hj_actions'])
    for group in [recal['calibration_screens'], recal['calibration_runs'], recal['diagnostic_runs'], rows]:
        assert_safe(group)
        for row in group:
            assert {k: row[k] for k in cohort_metrics(row['cohort'], row['shift_hours'] * 3600)} == cohort_metrics(
                row['cohort'], row['shift_hours'] * 3600)


def test_p6_and_p7_artifacts_and_frozen_protocol():
    from hashlib import sha256
    from itertools import product
    import json

    from experiments.v260_integrated_prod_logistics.regimes import CALIBRATED_REGIMES, CONFIRMATION_POLICIES
    from experiments.v260_integrated_prod_logistics.run_p6_dynamic_shocks import SHOCK_REGIMES, SHOCK_SEEDS
    from experiments.v260_integrated_prod_logistics.run_p7_blind_confirmation import BLIND_SEEDS, FROZEN, paired_statistics, protocol
    from experiments.v260_integrated_prod_logistics.runtime_study import HERE, assert_safe, cohort_metrics, digest, safety_summary

    shock = json.loads((HERE / 'p6_dynamic_shocks.json').read_text(encoding='utf8'))
    p7 = json.loads((HERE / 'p7_blind_confirmation.json').read_text(encoding='utf8'))
    assert len(shock['runs']) == 80 and len(p7['runs']) == 400
    for artifact in (shock, p7):
        assert_safe(artifact['runs'])
        assert artifact['safety'] == safety_summary(artifact['runs'])
        for row in artifact['runs']:
            assert not row['bom_coverage_vacuous']
            metrics = cohort_metrics(row['cohort'], row['shift_hours'] * 3600)
            assert metrics == {k: row[k] for k in metrics}
    for seed, trace_kind in product(SHOCK_SEEDS, SHOCK_REGIMES):
        group = [r for r in shock['runs'] if r['seed'] == seed and r['shock'] == trace_kind]
        assert {r['policy'] for r in group} == set(CONFIRMATION_POLICIES)
        assert {r['shock_trace_sha256'] for r in group} == {digest(group[0]['shock_trace'])}
        for row in group:
            assert row['recovery_censored'] == (row['recovery_time_s'] is None)
            trace = row['shock_trace']
            if trace_kind == 'S2_FleetAttrition20pct':
                assert len(trace['carrier_ids']) == row['agvs'] // 5 and len(row['shock_events']) == 2
            if trace_kind == 'S1_BogieBayOutage':
                assert [event[0] for event in row['shock_events']] == [trace['start_s'], trace['end_s']]
    current = protocol()
    from experiments.v270_commitment_dynamic_opt.runtime_study import SWITCHES
    for key in (*SWITCHES, 'enable_traffic_production_feedback', 'enable_regime_gated_feedback',
                'enable_kitting_balanced_dispatch', 'enable_mix_guarded_chaining'):
        assert current['hj_coopt'].pop(key) is False
    assert {k: v for k, v in p7['protocol'].items() if k != 'source_sha256'} == {
        k: v for k, v in current.items() if k != 'source_sha256'
    }
    sealed_sources = p7['protocol']['source_sha256']
    # The original seal must cover the v2.6 source perimeter, not later opt-in modules.
    post_v260_sources = {
        'amr_sched/unified_runtime/commitment_guard.py',
        'amr_sched/unified_runtime/physical_closed_loop.py',
        'amr_sched/unified_runtime/cvcr_bridge.py',
        'amr_sched/unified_runtime/pdg_bridge.py',
    }
    post_v280_sources = {
        'web/server.py',
        'amr_sched/unified_runtime/rf_mars_engine.py',
        'amr_sched/unified_runtime/session.py',
        'amr_sched/unified_runtime/spatiotemporal_planner.py',
        'amr_sched/unified_runtime/_adaptive_traffic_native.py',
        'amr_sched/unified_runtime/meso_traffic_bridge.py',
        'amr_sched/unified_runtime/durable_journal.py',
        'amr_sched/unified_runtime/mes_wms_adapter.py',
        'amr_sched/algorithms/hj_coopt.py',
        'amr_sched/unified_runtime/sgm_memir_traffic.py',
    }
    assert len(sealed_sources) >= 100
    # Never put sealed experiment entry points on the runtime drift allowlist.
    for key, expected in sealed_sources.items():
        if key.startswith('experiments/v260_integrated_prod_logistics/'):
            assert current['source_sha256'][key] == expected, key
    post_v290_sources = {
        'amr_sched/algorithms/online_crc_lns.py',
        'amr_sched/unified_runtime/dynamic_recovery.py',
        'amr_sched/unified_runtime/hil_transport.py',
        'amr_sched/unified_runtime/layout_codesign.py',
    }
    post_v2100_sources = {
        'amr_sched/algorithms/fixed_layout_dispatch.py',
        'amr_sched/unified_runtime/authority.py',
        'amr_sched/unified_runtime/convoy_coordinator.py',
        'amr_sched/unified_runtime/custom_map_registry.py',
        'amr_sched/unified_runtime/fixed_layout_capacity.py',
        'amr_sched/unified_runtime/fixed_layout_disturbances.py',
        'amr_sched/unified_runtime/map_maturity.py',
        'amr_sched/unified_runtime/traffic_org_a1.py',
    }
    post_v2110_sources = {
        'amr_sched/unified_runtime/exact_fixed_layout_cpsat.py',
        'amr_sched/unified_runtime/topology_policy_selector.py',
    }
    post_v2120_sources = {
        'amr_sched/algorithms/core_sched_joint.py',
        'amr_sched/unified_runtime/ie_workbench.py',
        'amr_sched/unified_runtime/production_ceiling.py',
    }
    assert set(current['source_sha256']) - set(sealed_sources) <= (
        post_v260_sources | post_v280_sources | post_v290_sources | post_v2100_sources
        | post_v2110_sources | post_v2120_sources | {'amr_sched/simulation.py'}
    )
    assert all(len(h) == 64 and all(c in '0123456789abcdef' for c in h) for h in sealed_sources.values())
    frozen = p7['frozen_protocol_sha256']
    assert json.loads(FROZEN.read_text(encoding='utf8')) == dict(frozen_protocol_sha256=frozen, protocol=p7['protocol'])
    assert len(frozen) == 64 and digest(p7['protocol']) == frozen
    assert all(r['frozen_protocol_sha256'] == frozen for r in p7['runs'])
    assert {(r['seed'], r['regime'], r['policy']) for r in p7['runs']} == set(product(
        BLIND_SEEDS, CALIBRATED_REGIMES, CONFIRMATION_POLICIES))
    for seed, regime in product(BLIND_SEEDS, CALIBRATED_REGIMES):
        group = [r for r in p7['runs'] if r['seed'] == seed and r['regime'] == regime]
        offered = lambda row: [{k: v for k, v in w.items() if k != 'completion_s'} for w in row['cohort']]
        assert all(offered(row) == offered(group[0]) for row in group)
    assert len(p7['paired_statistics']) == 60 and p7['paired_statistics'] == paired_statistics(p7['runs'])
    manifest = dict(line.split(maxsplit=1)[::-1] for line in (HERE / 'manifest.sha256').read_text().splitlines())
    assert len(manifest) == 6 and set(manifest) == {p.name for p in HERE.glob('*.json')}
    for name, hash_value in manifest.items():
        raw = (HERE / name).read_bytes()
        assert hash_value in {sha256(raw).hexdigest(), sha256(raw.replace(b'\r\n', b'\n')).hexdigest()}
