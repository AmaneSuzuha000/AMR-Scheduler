"""Paired Mission B workload construction, measured outcomes, and checkpoint transport."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from statistics import mean
from time import perf_counter

from amr_sched.algorithms.hj_coopt import HJCoOptConfig
from amr_sched.rf_mars.kitting_dag import Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.integrated_model import PROFILES
from amr_sched.unified_runtime.session import UnifiedSession
from amr_sched.unified_runtime.shift_takt import ShiftCalendar
from amr_sched.unified_runtime.spatiotemporal_planner import T0, T1, T2, T3, T4, T5
from experiments.v260_integrated_prod_logistics.regimes import (
    CALIBRATED_REGIME_SPECS, GreedyRegistry, build_workload,
)
from experiments.v260_integrated_prod_logistics.run_p6_dynamic_shocks import (
    SHOCK_REGIMES, install_shock, prepare_shock, recovery,
)
from .saturated_traffic_benchmark import metrics

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
RUN_ID = 'v280_mission_b'
REGIMES = {r.id: r for r in CALIBRATED_REGIME_SPECS}
STEADY = dict(zip(('HJ_CoOpt_v260', 'T2_Segmented', 'T3_EACPSIPP', 'T4_MesoEACPSIPP', 'T5_ClosedLoop'),
                  (T0, T2, T3, T4, T5)))
ARMS = {**STEADY, 'T4_meso_cpsipp': T4, 'T5_closed_loop': T5, 'T5_NoPreempt': T5,
        'T5_NoPDG': T5, 'T5_NoPacing': T5, **{mode: mode for mode in (T0, T1, T2, T3, T4)}}
DYNAMIC = ('D1_BurstyRushCongestion', 'D2_StockoutCorridorDegradation')
ACTIVATION = ('cvcr_evaluations', 'cvcr_accepted_swaps', 'pdg_episodes_detected', 'pdg_escapes', 'rc5_preventive_defers')
SAFETY = ('collisions', 'deadlocks', 'livelocks', 'headway_violations', 'cbf_violations', 'infeasible_blocks',
          'g3_verifier_rejections', 'stale_epoch_rejections', 'hard_tier_preempt_violations', 'stranded_tours')
METRICS = ('jobs_per_hour', 'wagon_completions', 'within_3h_from_disassembly_ratio', 'within_3h_from_arrival_ratio',
           'restricted_turnaround_from_arrival_s', 'mean_turnaround_from_disassembly_s', 'deadhead_per_completed_wagon_s',
           'deadhead_per_completed_transport_s', 'reservation_wait_share', 'reservation_wait_s', 'peak_traveling',
           'mean_traveling', 'peak_busy', 'eligible_job_max_wait_s', 'max_bypass_count', 'planner_p50_ms',
           'planner_p99_ms', 'spatial_reroutes', 'retiming_changes', 'cbf_interventions', *ACTIVATION)


def digest(data):
    return sha256(json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n',
                   encoding='utf-8', newline='\n')
    tmp.replace(path)


def run_cases(worker, cases, directory, custody):
    """One persistent pool per invocation, atomic cell checkpoints, stable output order."""
    keys = [digest(case) for case in cases]
    if len(set(keys)) != len(keys):
        raise ValueError('Duplicate experiment case')
    run_dir = directory / custody
    rows, errors = {}, []
    with ProcessPoolExecutor(max_workers=16) as pool:
        tasks = {}
        for key, case in zip(keys, cases):
            path = run_dir / case['cell'] / f'{key}.json'
            if path.exists():
                checkpoint = json.loads(path.read_bytes())
                if checkpoint['custody'] != custody or checkpoint['case'] != case:
                    raise ValueError('Checkpoint does not match the frozen case')
                rows[key] = checkpoint['row']
            else:
                tasks[pool.submit(worker, case)] = key, path, case
        for future in as_completed(tasks):
            key, path, case = tasks[future]
            try:
                row = future.result()
            except Exception as exc:
                errors.append((case, exc))
                print(f'Case failed {case}: {exc!r}', flush=True)
                continue
            dump(path, dict(custody=custody, case=case, row=row))
            rows[key] = row
            print(f'{len(rows)}/{len(cases)} {case} ({row["wall_s"]:.2f} s)', flush=True)
    if errors:
        raise RuntimeError(f'{len(errors)} failed cases; first case {errors[0][0]}') from errors[0][1]
    return [rows[key] for key in keys]


def source_hashes():
    patterns = ('amr_sched/**/*.py', 'scenes/benchmarks/v1/**/*.json', 'scenes/rail_freight_workshop_v1.json',
                'experiments/v260_integrated_prod_logistics/*.py', 'experiments/v270_commitment_dynamic_opt/*.py',
                'experiments/v280_high_concurrency_traffic/*.py', 'crates/adaptive_traffic_core/**/*.rs',
                'crates/adaptive_traffic_core/Cargo.*', 'crates/reservation_core/**/*.rs',
                'crates/spacetime_planner/**/*.rs', 'crates/reservation_core/Cargo.*', 'crates/spacetime_planner/Cargo.*',
                'tools/wheelset_scene/*.py', 'web/server.py', 'web/frontend/src/**/*.*',
                'web/frontend/package*.json', 'web/frontend/tsconfig.json', 'web/frontend/vite.config.ts',
                'web/static/index.html', 'web/static/assets/*', 'Tests/test_v280*.py', 'Tests/test_v260_plan14_gates.py',
                'Tests/test_v270_plan16_gates.py', 'pyproject.toml', 'requirements.txt')
    return {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes().replace(b'\r\n', b'\n')).hexdigest()
            for p in sorted({p for glob in patterns for p in ROOT.glob(glob) if p.is_file()})}


def cell_means(rows, fields=METRICS):
    groups = {}
    for row in rows:
        groups.setdefault((row['cell'], row['arm']), []).append(row)
    return [dict(cell=cell, arm=arm, n=len(group), **{
        key: mean(vals) if (vals := [r[key] for r in group if r.get(key) is not None]) else None for key in fields})
        for (cell, arm), group in groups.items()]


def safe(row):
    return (all(row[key] == 0 for key in SAFETY) and row['strict_conservation_ok'] and row['event_time_balance_ok']
            and (row['wagon_completions'] is None or row['wagon_completions'] == 0 or row['completed_wagon_bom_coverage'] == 1.))


def paired_hashes(rows):
    groups = {}
    for row in rows:
        values = [row[key] for key in ('demand_sha256', 'shock_trace_sha256', 'cohort_sha256')]
        prior = groups.setdefault(f'{row["cell"]}/{row["seed"]}', values)
        if prior != values:
            raise ValueError(f'Paired inputs differ for {row["cell"]}/{row["seed"]}')
    return groups


def common_metrics(row, engine=None):
    row = {k: v for k, v in row.items() if k != 'search_funnel'}
    row['spatial_reroutes'] = row['distinct_spatial_reroutes']
    if engine is not None:
        cvcr = engine._cvcr.telemetry() if engine._cvcr else {}
        pdg = engine._pdg.snapshot()
        hw_audit = engine._headway.audit_summary() if hasattr(engine._headway, 'audit_summary') else {}
        row.update(livelocks=engine.monitor.livelock_episodes,
                   cbf_native_shield_attached=bool(hw_audit.get('native_shield_attached', False)),
                   cbf_native_calls=int(hw_audit.get('native_calls', 0)),
                   cbf_interventions=int(hw_audit.get('native_interventions', 0)),
                   cbf_infeasible_blocks=int(hw_audit.get('native_infeasible_blocks', 0)),
                   cbf_safe_stops=int(getattr(engine, '_cbf_safe_stops', 0)),
                   cbf_speed_interventions=int(getattr(engine, '_cbf_speed_interventions', 0)),
                   cbf_denials=int(hw_audit.get('denials', 0)),
                   cbf_min_clearance_m=hw_audit.get('min_clearance_m'),
                   cbf_added_delay_s=engine._cbf_added_delay_s,
                   cbf_violations=engine.headway_violations if engine.physical_feedback else 0,
                   hard_tier_preempt_violations=engine.commitment_guard.audit.hard_tier_preempt_violations,
                   cvcr_evaluations=cvcr.get('gate_accepted', 0) + cvcr.get('gate_rejected', 0),
                   cvcr_accepted_swaps=engine.commitment_guard.audit.preempt_accepted,
                   pdg_episodes_detected=pdg['recurrent_cross_domain_stalls'], pdg_escapes=pdg['escapes'],
                   pdg=pdg, cvcr=cvcr, rc5_preventive_defers=engine.hj_coopt.actions['preventive_deferrals']
                   if engine.hj_coopt else 0)
    for key in (*SAFETY, *METRICS):
        row.setdefault(key, None)
    return row


def make_production(case, regime, workload, options, horizon):
    arm = case['arm']
    mode = ARMS[arm]
    feedback = mode == T5
    # PDG recovery and urgent CVCR are separately controlled in the T5 ablations.
    hj = HJCoOptConfig(enable_traffic_production_feedback=feedback, enable_kit_3h_wip_control=feedback,
                      enable_cvcr_preempt_gate=feedback and arm != 'T5_NoPreempt',
                      enable_pdg_recovery=feedback and arm != 'T5_NoPDG',
                      enable_bottleneck_intervention=feedback and arm != 'T5_NoPacing')
    settings = dict(traffic_audit=True, preserve_legacy_t0_timing=False, **options)
    fleet = regime.fleet
    if fleet and sum(fleet.values()) != regime.agvs:
        counts = {key: value * regime.agvs / sum(fleet.values()) for key, value in fleet.items()}
        fleet = {key: int(value) for key, value in counts.items()}
        for key in sorted(fleet, key=lambda key: (fleet[key] - counts[key], key))[:regime.agvs - sum(fleet.values())]:
            fleet[key] += 1
    return UnifiedSession.from_preset(
        f'{case["cell"]}-{arm}-{case["seed"]}', 'railway03_slp', preset=regime.preset, workload=workload,
        config=RunConfig(seed=case['seed'], fleet_size=regime.agvs, horizon_s=horizon), tick_s=horizon,
        frame_retention=1, shift_calendar=ShiftCalendar.preset(regime.shift_hours),
        algorithm_registry=GreedyRegistry(), dispatch_chaining=False, repair_class_mix=regime.class_mix,
        bay_capacities_override=regime.bays, fleet_mix_override=fleet, station_priority_mode='spt',
        hj_coopt=hj, traffic_planner_mode=mode, due_allowance_multiplier=regime.due_multiplier, **settings)


def prepare_dynamic(seed, cell):
    rng = Random(f'v280/{cell}/{seed}')
    base = REGIMES['R4_Cal' if cell == DYNAMIC[1] else 'R5_Cal']
    regime = replace(base, wagons=54, wave_size=9, release_span_hours=8, agvs=40,
                     fleet={'Frame_AGV': 3, 'Wheelset_AGV': 4, 'Flex_Medium_AGV': 4, 'Light_Flat_AGV': 29})
    if cell == DYNAMIC[1]:
        regime = replace(regime, fleet={'Frame_AGV': 3, 'Wheelset_AGV': 4, 'Flex_Medium_AGV': 2, 'Light_Flat_AGV': 31})
    workload = build_workload(seed, regime)
    # Delivery waves begin with a five-wagon consist. Its four trailing wagons
    # arrive in a second scheduled yard movement, ahead of the next consist.
    workload = Workload(tuple(replace(w, release_s=w.release_s + (3000 if 5 <= i % 9 else 0))
                              for i, w in enumerate(workload.wagons)), workload.background)
    if cell == DYNAMIC[0]:
        # Rush orders arrive according to a fixed clock with seed-specific arrival jitter.
        components = ('bogie', 'wheelset', 'bogie', 'wheelset')
        rush = [dict(time_s=at + wave * 5760 + rng.randrange(-15, 16), component=components[i % 4],
                     due_slack_s=240, allow_preempt_unpicked=True)
                for wave in (0, 1, 2) for i, at in enumerate((2400, 2760, 3120, 3480, 3840, 4200))]
        return regime, workload, {}, dict(kind=cell, rush=rush)
    initial = {'seal': 0, 'bearing': 0, 'brake_shoe': 0}
    options = dict(initial_inventory=initial, safety_stock=dict.fromkeys(initial, 1),
                   reorder_qty=dict.fromkeys(initial, 12), wms_inventory_mode='strict_causal', asrs_physical_dispatch=True)
    return regime, workload, options, dict(kind=cell, start_s=2700, end_s=5400, stage='bogie_core', initial=initial)


def install_dynamic(session, trace, allow_rush_preempt):
    from functools import partial

    engine = session._engine
    if trace['kind'] == DYNAMIC[0]:
        for ix, rush in enumerate(trace['rush']):
            component = rush['component']
            source = engine.topology.facilities[component][0]
            destination = engine.topology.facilities['assembly'][0]
            engine._at(rush['time_s'], partial(engine.inject_urgent, source, destination, component=component,
                       due_slack_s=rush['due_slack_s'], allow_preempt_unpicked=allow_rush_preempt,
                       message_id=f'D1-rush-{ix}'))
        return
    stage = trace['stage']
    bay = engine.topology.facilities['bogie'][0]
    trace['bay'] = bay
    lane = sorted(engine.calendar.follow_meta)[len(engine.calendar.follow_meta) // 2]
    trace['lane'] = lane
    engine._at(trace['start_s'], engine._begin_bay_outage, stage, bay, trace['end_s'])
    engine._at(trace['start_s'], partial(engine.inject_fault, 'lane_closure', target=lane,
                                         duration_s=trace['end_s'] - trace['start_s']))


def production(case):
    start = perf_counter()
    seed, cell, arm = (case[k] for k in ('seed', 'cell', 'arm'))
    regime = REGIMES[case.get('regime', SHOCK_REGIMES.get(cell, cell))] if cell not in DYNAMIC else None
    settings, trace = {}, dict(kind='steady')
    followup = 7200 if cell == 'S3_HeavyReworkSurge' else 0
    if cell in DYNAMIC:
        regime, workload, settings, trace = prepare_dynamic(seed, cell)
    else:
        regime = replace(regime, **case.get('regime_changes', {}))
        if cell in SHOCK_REGIMES:
            workload, settings, trace = prepare_shock(seed, regime, cell)
        else:
            workload = build_workload(seed, regime)
    settings.update(case.get('settings', {}))
    horizon = case.get('horizon_s', regime.shift_hours * 3600)
    if 'horizon_s' in case:
        workload = Workload(tuple(w for w in workload.wagons if w.release_s < horizon), workload.background)
    session = make_production(case, regime, workload, settings, horizon + followup)
    engine = session._engine
    engine._observe_pdg = cell in DYNAMIC or cell in SHOCK_REGIMES or case.get('observe_pdg', False)
    if cell in DYNAMIC:
        install_dynamic(session, trace, arm != 'T5_NoPreempt')
    if cell in SHOCK_REGIMES:
        install_shock(session, trace)
    frame = session.run(horizon)
    cohort = [dict(id=w.id, arrival_s=w.release_s, due_s=engine._wagon_due(engine.wagons[w.id]),
                   repair_class=engine._repair_classes[w.id].value) for w in workload.wagons]
    outcomes = [dict(id=w.spec.id, disassembly_start_s=w.disassembly_start_s, completion_s=w.completed_s)
                for w in engine.wagons.values()]
    demand = [asdict(w) for w in workload.wagons]
    kpi = engine.research_kpis()
    row = common_metrics(metrics(engine), engine)
    finished = sum(w['completion_s'] is not None for w in outcomes)
    row.update(cell=cell, seed=seed, arm=arm, mode=ARMS[arm], regime=regime.id, fleet=regime.agvs,
               horizon_s=horizon, followup_s=followup, demand_sha256=digest(demand), cohort_sha256=digest(cohort),
               shock_trace_sha256=digest(trace), shock_trace=trace, cohort=cohort, outcomes=outcomes,
               wagon_completions=finished, completion_ratio=finished / len(cohort), offered_wagons=len(cohort),
               deadhead_per_completed_wagon_s=row['deadhead_s'] / finished if finished else None,
               max_head_deferral_observed=engine._dispatch_policy.audit_summary().get('max_head_deferral_observed')
               if hasattr(engine._dispatch_policy, 'audit_summary') else None,
               max_bypass_count=None,
               stranded_tours=sum(a.job is not None and not any(event[3] and event[3][0] is a for event in engine.events)
                                  for a in engine.agents),
               **{key: kpi[key] for key in ('within_3h_from_disassembly_ratio', 'within_3h_from_arrival_ratio',
                                           'restricted_turnaround_from_arrival_s', 'mean_turnaround_from_disassembly_s')})
    if followup:
        frame = session.run(horizon + followup)
    row['completed_at_common_followup'] = sum(w.completed_s is not None for w in engine.wagons.values())
    if cell in SHOCK_REGIMES:
        row.update(recovery(engine, trace, horizon + followup))
    rf = frame.state['rf_mars']
    row.update(collisions=max(engine.collisions, rf['safety']['conflicting_occupancy']),
               deadlocks=len(engine.monitor.deadlocks), livelocks=engine.monitor.livelock_episodes,
               headway_violations=engine.headway_violations,
               strict_conservation_ok=frame.state['mes_wms']['summary']['conservation_ok'],
               completed_wagon_bom_coverage=frame.state['subline_kitting']['completed_wagon_bom_coverage_ratio'],
               wms_stockout_holds=len(session.mes_wms._stockout_holds),
               wall_s=perf_counter() - start)
    row['infeasible_blocks'] += rf['traffic_audit']['clearance_audit']['stalled_route_count']
    return row


def saturated(case):
    from .run_p4_liveness_safety_stress import saturated_stress

    return saturated_stress(dict(case, stress='standalone'))
