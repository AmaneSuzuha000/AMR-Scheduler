"""Shared offered-cohort accounting and guarded runtime experiment harness."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean
from time import perf_counter

from amr_sched.unified_runtime.integrated_model import PROFILES
from .regimes import make_session

HERE = Path(__file__).parent
ENDPOINTS = ('restricted_turnaround_s', 'completion_ratio', 'on_time_ratio', 'weighted_tardiness_s')


def digest(payload):
    return sha256(json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def dump(path, payload):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(payload, indent=2, allow_nan=False) + '\n', encoding='utf8', newline='\n')
    temporary.replace(path)


def cohort_metrics(cohort, horizon):
    finished = [w for w in cohort if w['completion_s'] is not None and w['completion_s'] <= horizon]
    finished_turns = [w['completion_s'] - w['arrival_s'] for w in finished]
    ends = [min(w['completion_s'] if w['completion_s'] is not None else horizon, horizon) for w in cohort]
    count = len(cohort)
    return dict(N_offered=count, N_completed=len(finished), completion_ratio=len(finished) / count,
                on_time_ratio=sum(w['completion_s'] <= w['due_s'] for w in finished) / count,
                within_3h_ratio=sum(t <= 10800 for t in finished_turns) / count,
                restricted_turnaround_s=mean(end - w['arrival_s'] for end, w in zip(ends, cohort)),
                weighted_tardiness_s=mean(w['weight'] * max(0, end - w['due_s']) for end, w in zip(ends, cohort)),
                unfinished_tardiness_count=sum((w['completion_s'] is None or w['completion_s'] > horizon)
                                               and horizon > w['due_s'] for w in cohort),
                completed_turnaround_s=mean(finished_turns) if finished_turns else None)


def safety_summary(rows):
    return dict(max_collisions=max(r['collisions'] for r in rows), max_deadlocks=max(r['deadlocks'] for r in rows),
                max_infeasible=max(r['infeasible_blocks'] for r in rows),
                strict_conservation_all_ok=all(r['strict_conservation_ok'] for r in rows),
                min_completed_wagon_bom_coverage=min(r['completed_wagon_bom_coverage_ratio'] for r in rows))


def assert_safe(rows):
    assert safety_summary(rows) == dict(max_collisions=0, max_deadlocks=0, max_infeasible=0,
                                       strict_conservation_all_ok=True, min_completed_wagon_bom_coverage=1.0)


def runtime_case(seed, regime, policy, options=None, shock=None):
    start = perf_counter()
    if shock:
        from .run_p6_dynamic_shocks import prepare_shock, install_shock, recovery
        workload, overrides, trace = prepare_shock(seed, regime, shock)
        session = make_session(seed, regime, policy, workload=workload, **overrides)
        install_shock(session, trace)
    else:
        session = make_session(seed, regime, policy, **(options or {}))
    horizon = regime.shift_hours * 3600
    frame = session.run(horizon)
    engine = session._engine
    cohort = []
    for wagon_id, arrival in sorted(engine._exogenous_arrivals.items()):
        if arrival > horizon:
            continue
        wagon = engine.wagons.get(wagon_id)
        profile = engine._repair_classes[wagon_id]
        nominal_due = arrival + regime.due_multiplier * PROFILES[profile].due_window_s
        due = engine._wagon_due(wagon) if wagon is not None else engine._wagon_due_overrides.get(wagon_id, nominal_due)
        cohort.append(dict(id=wagon_id, arrival_s=arrival, completion_s=wagon.completed_s if wagon else None,
                           due_s=due, repair_class=profile.value, weight=PROFILES[profile].tardiness_weight))
    assert cohort and all(0 <= w['arrival_s'] <= horizon for w in cohort)
    metrics = cohort_metrics(cohort, horizon)
    classes = {c: cohort_metrics([w for w in cohort if w['repair_class'] == c], horizon)
               for c in sorted({w['repair_class'] for w in cohort})}
    rf, bom = frame.state['rf_mars'], frame.state['subline_kitting']
    mes = frame.state['mes_wms']['summary']
    headway = rf['traffic_audit']['headway_cbf_audit'] or {}
    empty, loaded = engine._lane_travel_s
    coverage = bom['completed_wagon_bom_coverage_ratio']
    row = dict(seed=seed, regime=regime.id, policy=policy, agvs=regime.agvs, preset=regime.preset,
               shift_hours=regime.shift_hours, due_multiplier=regime.due_multiplier, **metrics,
               cohort=cohort, class_metrics=classes,
               class_rework_draws=dict(Counter(c for (_, c), outcome in engine._rework.items() if outcome)),
               collisions=max(engine.collisions, rf['safety']['conflicting_occupancy']), deadlocks=len(engine.monitor.deadlocks),
               infeasible_blocks=headway.get('native_infeasible_blocks', 0) + rf['traffic_audit']['clearance_audit']['stalled_route_count'],
               strict_conservation_ok=mes['conservation_ok'], completed_wagon_bom_coverage_ratio=1.0 if coverage is None else coverage,
               bom_coverage_vacuous=metrics['N_completed'] == 0,
               unreleased_expected_cross_line_transfers=bom['unreleased_expected_cross_line_transfers'],
               reservation_wait_s=sum(engine._guard_waits_s), reservation_wait_count=len(engine._guard_waits_s),
               deadhead_lane_s=empty, loaded_lane_s=loaded, deadhead_ratio=empty / (empty + loaded) if empty + loaded else None,
               fleet_inventory=dict(Counter(a.vehicle.name for a in engine.agents)),
               allocated_parking=engine._parking_audit.get('allocated_berths'),
               first_conflict_primary_plan_wait_s=dict(engine._first_conflict_wait_s),
               chained_dispatches=engine._chained_dispatches,
               hj_actions=dict(engine.hj_coopt.actions) if engine.hj_coopt else {}, elapsed_s=perf_counter() - start)
    if shock:
        row.update(shock=shock, shock_trace=trace, shock_trace_sha256=digest(trace), **recovery(engine, trace, horizon))
    return row


def _worker(case):
    return runtime_case(*case)


def run_cases(cases, workers=16):
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(_worker, cases))

