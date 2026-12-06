"""Common v2.7.0 cohort, safety, shocks, and event-time accounting contract."""
from collections import Counter
from dataclasses import replace
from time import perf_counter
from math import isclose

from amr_sched.algorithms.hj_coopt import HJCoOptConfig
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.integrated_model import PROFILES
from amr_sched.unified_runtime.session import UnifiedSession
from amr_sched.unified_runtime.shift_takt import ShiftCalendar
from experiments.v260_integrated_prod_logistics.regimes import GreedyRegistry, build_workload
from experiments.v260_integrated_prod_logistics.runtime_study import cohort_metrics, digest
from experiments.v260_integrated_prod_logistics.run_p6_dynamic_shocks import prepare_shock, install_shock, recovery

POLICIES = ('BMF_FJ_Coupled', 'HJ_CoOpt_v260', 'V270_NoPDG', 'V270_NoPreempt', 'V270_Full')
SWITCHES = ('enable_kit_3h_wip_control', 'enable_cvcr_preempt_gate', 'enable_pdg_recovery',
            'enable_bottleneck_intervention')
OPTIONS = dict(zip(POLICIES[1:], ((False, False, False, False), (True, True, False, True),
    (True, False, True, True), (True, True, True, True))))
OPTIONS.update(V270_KitOnly=(True, False, False, False), V270_PreventiveOnly=(False, False, False, True))
AGV_MODES = ('moving_loaded_s', 'moving_deadhead_s', 'docking_loading_s', 'waiting_reservation_s', 'idle_s')


def make_session(seed, regime, policy, *, workload=None, followup_s=0, **overrides):
    bmf = policy == POLICIES[0]
    horizon = regime.shift_hours * 3600 + followup_s
    hj = None if bmf else HJCoOptConfig(**dict(zip(SWITCHES, OPTIONS[policy])))
    s = UnifiedSession.from_preset(f'{regime.id}-{policy}-{seed}', 'railway03_slp', preset=regime.preset,
        workload=workload if workload is not None else build_workload(seed, regime),
        config=RunConfig(seed=seed, fleet_size=regime.agvs, horizon_s=horizon),
        tick_s=horizon, frame_retention=1, shift_calendar=ShiftCalendar.preset(regime.shift_hours),
        algorithm_registry=None if bmf else GreedyRegistry(), dispatch_chaining=bmf,
        repair_class_mix=regime.class_mix, bay_capacities_override=regime.bays,
        fleet_mix_override=regime.fleet, station_priority_mode='coupled_lookahead' if bmf else 'spt',
        hj_coopt=hj, due_allowance_multiplier=regime.due_multiplier, **overrides)
    s._engine._observe_pdg = True  # identical observer in all experimental arms, even with recovery disabled
    return s


def runtime_case(seed, regime, policy, shock=None):
    start = perf_counter()
    horizon = regime.shift_hours * 3600
    followup = 7200 if shock == 'S3_HeavyReworkSurge' else 0
    if shock:
        workload, overrides, trace = prepare_shock(seed, regime, shock)
        session = make_session(seed, regime, policy, workload=workload, followup_s=followup, **overrides)
        install_shock(session, trace)
    else:
        session = make_session(seed, regime, policy)
    engine = session._engine
    frame = session.run(horizon)
    rf = frame.state['rf_mars']
    cohort = []
    for wid, arrival in sorted(engine._exogenous_arrivals.items()):
        wagon = engine.wagons[wid]
        profile = PROFILES[engine._repair_classes[wid]]
        cohort.append(dict(id=wid, arrival_s=arrival, completion_s=wagon.completed_s,
                           disassembly_start_s=wagon.disassembly_start_s, due_s=engine._wagon_due(wagon),
                           repair_class=engine._repair_classes[wid].value, weight=profile.tardiness_weight))
    accounting = engine.event_time_accounting()
    assert abs(sum(accounting[k] for k in AGV_MODES) - accounting['fleet_seconds']) < 1e-7
    assert isclose(accounting['moving_loaded_s'] + accounting['moving_deadhead_s'], engine.lane_agv_seconds, abs_tol=1e-7), (seed, regime.id, policy, accounting, engine.lane_agv_seconds)
    assert 0 <= accounting['peak_traveling_agvs'] <= accounting['peak_busy_agvs'] <= regime.agvs
    if not followup:
        assert isclose(accounting['moving_loaded_s'], engine._lane_travel_s[1], abs_tol=1e-7)
        assert isclose(accounting['moving_deadhead_s'], engine._lane_travel_s[0], abs_tol=1e-7)
    started = [w for w in cohort if w['disassembly_start_s'] is not None]
    dis = sum(w['completion_s'] is not None and w['completion_s'] - w['disassembly_start_s'] <= 10800 for w in started)
    row = dict(seed=seed, regime=regime.id, policy=policy, agvs=regime.agvs, horizon_s=horizon,
               **cohort_metrics(cohort, horizon), cohort=cohort, N_started=len(started),
               within_3h_from_arrival_ratio=rf['within_3h_from_arrival_ratio'],
               within_3h_from_disassembly_ratio=dis / len(started) if started else 0.,
               within_3h_from_disassembly_offered_ratio=dis / len(cohort),
               event_time_accounting=accounting, recurrent_cross_domain_stalls=engine._pdg.snapshot()['recurrent_cross_domain_stalls'],
               pdg=engine._pdg.snapshot(), cvcr=engine._cvcr.telemetry() if engine._cvcr else None,
               first_conflict_wait_s=dict(engine._first_conflict_wait_s),
               commitment=engine.commitment_guard.snapshot(), hj_actions=dict(engine.hj_coopt.actions) if engine.hj_coopt else {})
    row.update({k: accounting[k] for k in ('peak_traveling_agvs', 'peak_busy_agvs', 'effective_transport_ratio')})
    row['effective_transport_ratio'] = (accounting['moving_loaded_s'] + accounting['moving_deadhead_s']) / accounting['fleet_seconds']
    row['loaded_transport_ratio'] = accounting['effective_transport_ratio']
    if followup:
        frame = session.run(horizon + followup)
    rf = frame.state['rf_mars']
    safety_audit = rf['traffic_audit']['headway_cbf_audit'] or {}
    row.update(collisions=max(engine.collisions, engine.headway_violations, rf['safety']['conflicting_occupancy']),
               deadlocks=len(engine.monitor.deadlocks),
               infeasible=(safety_audit.get('native_infeasible_blocks', 0) +
                           rf['traffic_audit']['clearance_audit']['stalled_route_count']),
               hard_tier_preempt_violations=engine.commitment_guard.audit.hard_tier_preempt_violations,
               strict_conservation_ok=frame.state['mes_wms']['summary']['conservation_ok'],
               bom_coverage=frame.state['subline_kitting']['completed_wagon_bom_coverage_ratio'])
    if shock:
        row.update(shock=shock, shock_trace_sha256=digest(trace), shock_trace=trace,
                   **recovery(engine, trace, horizon + followup),
                   completed_at_common_followup=sum(w.completed_s is not None for w in engine.wagons.values()),
                   followup_s=followup)
        if followup and policy == 'HJ_CoOpt_v260':
            from .p1_capacity_bounds import bounds_for_session
            bound = bounds_for_session(session, horizon)
            row['p1_theoretical_bound'] = {key: bound[key] for key in ('shift', 'arrival_3h')}
    row['elapsed_s'] = perf_counter() - start
    return row


def safe(row):
    return (row['collisions'] == row['deadlocks'] == row['infeasible'] == row['hard_tier_preempt_violations'] == 0
            and row['strict_conservation_ok'] and row['bom_coverage'] == 1.)


def safety_summary(rows):
    return dict(n_runs=len(rows), n_safe=sum(safe(r) for r in rows), max_collisions=max(r['collisions'] for r in rows),
                max_deadlocks=max(r['deadlocks'] for r in rows), max_infeasible=max(r['infeasible'] for r in rows),
                max_hard_tier_preempt_violations=max(r['hard_tier_preempt_violations'] for r in rows),
                strict_conservation_all_ok=all(r['strict_conservation_ok'] for r in rows),
                min_bom_coverage=min((r['bom_coverage'] or 0.) for r in rows))


def worker(case):
    return runtime_case(*case)
