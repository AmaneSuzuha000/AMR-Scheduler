"""Mission A paired bounds, fleet interventions, sizing grid and preemption pilot.

Run from the repository root with python -m experiments.v270_commitment_dynamic_opt.run_p1_failure_and_ie_diag.
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import replace
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from statistics import mean

from amr_sched.cvcr.commitment import TIER_SOFT
from amr_sched.unified_runtime.integrated_model import PROFILES
from amr_sched.unified_runtime.commitment_guard import CommitmentGuard, CommitmentPolicyConfig
from experiments.v260_integrated_prod_logistics.regimes import (
    CALIBRATED_REGIME_SPECS, REGIMES, make_session,
)
from experiments.v260_integrated_prod_logistics.run_p6_dynamic_shocks import prepare_shock, recovery
from experiments.v260_integrated_prod_logistics.runtime_study import cohort_metrics, digest, dump

from .p1_capacity_bounds import bounds_for_session

HERE = Path(__file__).parent
SHOCK = 'S3_HeavyReworkSurge'
RUSH = 'S4_UrgentRushInsertion'
PILOTS = ('HJ_CoOpt_Base', 'HJ_CoOpt_GenericPreempt', 'HJ_CoOpt_CommitmentPreempt')
PLACEMENTS = ('clustered_legacy', 'distributed_balanced')
IE_METRICS = ('completion_ratio', 'restricted_turnaround_s', 'reservation_wait_s')
FLEET_METRICS = ('completion_ratio', 'within_3h_from_disassembly_ratio', 'within_3h_from_arrival_ratio',
                 'active_concurrent_agvs', 'peak_concurrent_agvs', 'effective_transport_ratio')
PILOT_METRICS = (*IE_METRICS, 'within_3h_from_disassembly_ratio', 'within_3h_from_arrival_ratio',
                 'rush_completion_ratio', 'rush_restricted_turnaround_s', 'rush_on_time_ratio')
SWEEPS = {'baseline': (0, 0, 0), '+1 bogie_core': (1, 0, 0), '+1 wheelset': (0, 1, 0),
          '+1 both': (1, 1, 0), '+10 AGVs': (0, 0, 10)}
SCHEDULE_PROBES = {
    'tight_wip_8': {'static_wip': 8, 'reserve_rework_slots': 0},
    'relaxed_wip_24': {'static_wip': 24, 'enable_adaptive_admission': False, 'enable_release_pacing': False},
    'spt_wip_24': {'static_wip': 24, 'enable_adaptive_admission': False, 'enable_coupled_station_priority': False},
}


def configure_on_shock(e, options):
    e.hj_coopt.config = replace(e.hj_coopt.config, **options)
    e._admit_from_release_queue()


class GenericGuard(CommitmentGuard):
    """Identical hard safety and transaction; no RCDR or due/kit preference."""

    def urgency_gain_s(self, old, new):
        return 0.0


def probe_preemption(e, arm, rush):
    # Every arm is exposed to the same fixed decision epochs and the same pending
    # pool. The generic arm does not look at rush identity, due dates or kits.
    if arm == PILOTS[0]:
        return
    guard = e.commitment_guard
    available = [a for a in e.agents if a.job is not None and a.id not in e._fleet_unavailable
                 and guard.job_tier(e, a.job, a) == TIER_SOFT]
    if not available:
        return
    pairs = []
    for new in e.pending.values():
        if arm == PILOTS[2] and new.wagon not in rush:
            continue
        if e._has_compatible_idle(new):
            continue
        for agent in available:
            estimates = {}
            cost = e._tour_duration(agent, new, estimates)
            if cost is None:
                continue
            if arm == PILOTS[1]:
                old_cost = e._tour_duration(agent, agent.job, estimates)
                if old_cost is None or old_cost < cost:
                    continue
                key = (cost - old_cost, new.released_s, new.id, agent.id)
            else:
                key = (new.due_s - agent.job.due_s, new.id, agent.id)
            pairs.append((key, agent, new))
    for _, agent, new in sorted(pairs, key=lambda p: p[0]):
        if e.try_preempt_unpicked(agent, new, reason=arm):
            e.dirty = True
            break


def runtime_metrics(session, horizon):
    snapshot = session.run(horizon).state
    e = session._engine
    cohort = []
    for wid, arrival in sorted(e._exogenous_arrivals.items()):
        if arrival > horizon:
            continue
        w = e.wagons.get(wid)
        profile = e._repair_classes[wid]
        cohort.append(dict(id=wid, arrival_s=arrival, completion_s=w.completed_s if w else None,
                           due_s=e._wagon_due(w) if w else arrival + PROFILES[profile].due_window_s,
                           weight=PROFILES[profile].tardiness_weight))
    rf = snapshot['rf_mars']
    row = dict(**cohort_metrics(cohort, horizon), **e.research_kpis(),
               reservation_wait_s=sum(e._guard_waits_s), collisions=e.collisions,
               headway_violations=e.headway_violations, deadlocks=len(e.monitor.deadlocks),
               stalled_routes=len(rf['liveness']['stalled_routes']),
               strict_conservation_ok=snapshot['mes_wms']['summary']['conservation_ok'],
               completed_wagon_bom_coverage_ratio=snapshot['subline_kitting']['completed_wagon_bom_coverage_ratio'])
    assert row['collisions'] == row['headway_violations'] == row['deadlocks'] == 0, row
    assert row['strict_conservation_ok'] and row['completed_wagon_bom_coverage_ratio'] in (None, 1), row
    return row, cohort


def run_case(case):
    kind, seed, regime, variant = case
    options, workload, trace = {}, None, None
    if kind == 's3':
        bc, ws, agvs = SWEEPS[variant]
        regime = replace(regime, agvs=regime.agvs + agvs,
                         bays={**regime.bays, 'bogie_core': regime.bays['bogie_core'] + bc,
                               'wheelset': regime.bays['wheelset'] + ws})
        workload, options, trace = prepare_shock(seed, regime, SHOCK)
    elif kind == 's3_schedule':
        workload, options, trace = prepare_shock(seed, regime, SHOCK)
    elif kind == 'ie':
        options.update(parking_berth_count=variant[0], home_berth_placement=variant[1])
    elif kind == 'pilot':
        workload, options, trace = prepare_shock(seed, regime, RUSH)
        if variant == PILOTS[2]:
            options['enable_commitment_preemption'] = True
        elif variant == PILOTS[1]:
            options['commitment_policy'] = CommitmentPolicyConfig(True, 0, 0, 10**6, 0)
    policy = 'BMF_FJ_Coupled' if kind == 'ie' else 'HJ_CoOpt_Full'
    session = make_session(seed, regime, policy, workload=workload, **options)
    e = session._engine
    horizon = regime.shift_hours * 3600
    if kind == 's3_schedule':
        e._at(trace['start_s'], configure_on_shock, e, SCHEDULE_PROBES[variant])
    if kind == 'pilot':
        if variant == PILOTS[1]:
            e.commitment_guard = GenericGuard(e.commitment_guard.config)
        rush = frozenset(w['id'] for w in trace['added_wagons'])
        for t in range(trace['start_s'], trace['start_s'] + 10800, 60):
            e._at(t, probe_preemption, e, variant, rush)
    bound = bounds_for_session(session, horizon) if kind in {'bound', 's3'} else None
    row, cohort = runtime_metrics(session, horizon)
    row.update(seed=seed, regime=regime.id, shift_hours=regime.shift_hours, agvs=regime.agvs,
               offered_wagons=regime.wagons, arm=variant, configuration=dict(bays=e._bay_capacities,
                                                                            fleet=dict(Counter(a.vehicle.name for a in e.agents))))
    if bound:
        for key, C in (('shift', row['N_completed']), ('arrival_3h', round(row['N_offered'] * row['within_3h_from_arrival_ratio']))):
            D, U = row['N_offered'], bound[key]['U']
            assert 0 <= C <= U <= D, (seed, regime.id, variant, key, C, U, D)
            bound[key].update(D=D, C=C, unavoidable_deficit=D - U, remaining_headroom=U - C)
        bound['cp_infeasible_3h_count'] = sum(w['infeasible_3h'] for w in bound['wagons'])
        bound['cp_infeasible_3h_fraction'] = bound['cp_infeasible_3h_count'] / row['N_offered']
        bound['cp_potentially_recoverable_count'] = row['N_offered'] - bound['cp_infeasible_3h_count']
        row['bounds'] = bound
        row['policy'] = 'HJ_CoOpt_v260'
    if kind in {'s3', 's3_schedule'}:
        row.update(shock_trace_sha256=digest(trace), **recovery(e, trace, horizon))
    if kind == 'ie':
        homes = dict(Counter(a.home for a in e.agents))
        assert max(homes.values()) <= 4 and len(e.topology.staging) == variant[0]
        assert len({(e.topology.nodes[n].x, e.topology.nodes[n].y) for n in e.topology.staging}) == variant[0]
        row.update(berths=variant[0], placement=variant[1], occupied_berths=len(homes), home_assignments=homes)
    if kind == 'pilot':
        rush_metrics = cohort_metrics([w for w in cohort if w['id'] in rush], horizon)
        committed = {}
        violations = 0
        swaps = []
        for event in e.event_log:
            if event[1] in {'departure', 'chained_dispatch', 'picked', 'delivered'}:
                committed[event[3] if event[1] == 'chained_dispatch' else event[2]] = event[0]
            if event[1] == 'preempted_unpicked':
                swaps.append(list(event))
                violations += event[2] in committed
        assert violations == 0 and row['commitment_audit']['material_preemption_loss'] == 0
        assert len(swaps) == row['commitment_audit']['preempt_accepted']
        row.update(shock_trace_sha256=digest(trace), hard_tier_violations=violations, swaps=swaps,
                   **{f'rush_{k}': v for k, v in rush_metrics.items()})
    return row


def average(rows, fields):
    return {m: mean(vals) if (vals := [r[m] for r in rows if r[m] is not None]) else None for m in fields}


def decomposition(rows):
    out = {k: {m: sum(r['bounds'][k][m] for r in rows) for m in
               ('D', 'U', 'C', 'unavoidable_deficit', 'remaining_headroom')} for k in ('shift', 'arrival_3h')}
    count = sum(r['bounds']['cp_infeasible_3h_count'] for r in rows)
    return dict(**out, cp_infeasible_3h_count=count, cp_potentially_recoverable_count=out['shift']['D'] - count,
                cp_infeasible_3h_fraction=count / out['shift']['D'], **average(rows, FLEET_METRICS))


def factorial(rows):
    by_cell = {(r['seed'], r['offered_wagons'], r['agvs'], r['berths'], r['placement']): r for r in rows}
    contrasts = []
    for seed, offered, fleet in product(range(10001, 10006), (50, 75), (40, 70, 100)):
        ll, lh, hl, hh = [by_cell[seed, offered, fleet, b, p] for b, p in product((36, 43), PLACEMENTS)]
        effects = {}
        for m in IE_METRICS:
            a, b, c, d = (r[m] for r in (ll, lh, hl, hh))
            effects[m] = dict(capacity_at_clustered=c-a, placement_at_36=b-a,
                              capacity_main=((c-a)+(d-b))/2, placement_main=((b-a)+(d-c))/2,
                              interaction=(d-c)-(b-a))
        contrasts.append(dict(seed=seed, offered_wagons=offered, agvs=fleet, effects=effects))
    summary = []
    for offered, fleet in product((50, 75), (40, 70, 100)):
        group = [r for r in contrasts if (r['offered_wagons'], r['agvs']) == (offered, fleet)]
        summary.append(dict(offered_wagons=offered, agvs=fleet,
                            effects={m: average([r['effects'][m] for r in group], group[0]['effects'][m]) for m in IE_METRICS}))
    return contrasts, summary


def sizing(rows):
    output = []
    for offered, hours in product((50, 60, 80, 100), (8, 16, 24)):
        candidates = []
        for fleet in (40, 60, 80, 100):
            group = [r for r in rows if (r['offered_wagons'], r['shift_hours'], r['agvs']) == (offered, hours, fleet)]
            candidates.append(dict(agvs=fleet, bays=group[0]['configuration']['bays'],
                                   meets_shift_completion_in_all_seeds=all(r['completion_ratio'] == 1 for r in group),
                                   meets_all_seed_targets=all(r['completion_ratio'] == r['within_3h_from_disassembly_ratio'] == 1 for r in group),
                                   **average(group, FLEET_METRICS)))
        accepted = next((r for r in candidates if r['meets_all_seed_targets']), None)
        throughput = next((r for r in candidates if r['meets_shift_completion_in_all_seeds']), None)
        best = max(candidates, key=lambda r: (r['completion_ratio'], r['within_3h_from_disassembly_ratio'], -r['agvs']))
        output.append(dict(offered_wagons=offered, shift_hours=hours, candidates=candidates,
                           recommended_minimum=accepted, minimum_for_shift_completion_only=throughput,
                           best_tested_not_a_feasibility_certificate=best if not accepted else None))
    return output


def pilot_summary(rows):
    paired = []
    for seed, regime in sorted({(r['seed'], r['regime']) for r in rows}):
        by_arm = {r['arm']: r for r in rows if (r['seed'], r['regime']) == (seed, regime)}
        assert len({r['shock_trace_sha256'] for r in by_arm.values()}) == 1
        paired.append(dict(seed=seed, regime=regime, deltas={
            f'{arm}_minus_{ref}': {m: by_arm[arm][m] - by_arm[ref][m] for m in PILOT_METRICS}
            for arm, ref in ((PILOTS[1], PILOTS[0]), (PILOTS[2], PILOTS[0]), (PILOTS[2], PILOTS[1]))}))
    return paired, {name: average([r['deltas'][name] for r in paired], PILOT_METRICS) for name in paired[0]['deltas']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, choices=range(1, 17), default=16)
    parser.add_argument('--reuse-p1', action='store_true',
                        help='Reuse the completed bounds/IE/sizing JSON, and rerun pilot and scheduling probes')
    args = parser.parse_args()
    calibrated = CALIBRATED_REGIME_SPECS
    batches = dict(
        bound=[(s, r, 'baseline') for s, r in product(range(10011, 10016), calibrated)],
        s3=[(s, calibrated[3], arm) for s, arm in product(range(10031, 10036), SWEEPS)],
        ie=[(s, replace(REGIMES[0], id='Fleet_IE', agvs=a, wagons=w, wave_size=5, release_span_hours=19.2), (b, p))
            for s, w, a, b, p in product(range(10001, 10006), (50, 75), (40, 70, 100), (36, 43), PLACEMENTS)],
        sizing=[(s, replace(REGIMES[0], id='Fleet_Sizing', agvs=a, wagons=w, wave_size=1,
                            release_span_hours=.8*h, shift_hours=h), 'baseline')
                for s, w, h, a in product(range(10001, 10004), (50, 60, 80, 100), (8, 16, 24), (40, 60, 80, 100))],
        s3_schedule=[(s, calibrated[3], arm) for s, arm in product(range(10031, 10036), SCHEDULE_PROBES)],
        pilot=[(s, r, arm) for s, r, arm in product(range(10021, 10026), (calibrated[0], *calibrated[2:]), PILOTS)],
    )
    if args.reuse_p1:
        batches = {k: batches[k] for k in ('s3_schedule', 'pilot')}
    completed = {k: {} for k in batches}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        pending = {pool.submit(run_case, (k, *case)): (k, i) for k, batch in batches.items() for i, case in enumerate(batch)}
        for future in as_completed(pending):
            k, i = pending[future]
            completed[k][i] = future.result()
            count = len(completed[k])
            if count == len(batches[k]) or count % 10 == 0:
                print(f'{k}: {count}/{len(batches[k])}', flush=True)
    result = {k: [rows[i] for i in range(len(rows))] for k, rows in completed.items()}
    p1_path = HERE / 'p1_bounds_and_fleet_ie.json'
    if args.reuse_p1:
        p1 = json.loads(p1_path.read_bytes())
    else:
        p1 = primary_report(result, calibrated, args.workers)
    p1.update(s3_schedule_runs=result['s3_schedule'],
              s3_schedule_summary=s3_schedule_summary(result['s3_schedule'], p1['s3_resource_runs']))
    dump(p1_path, p1)
    write_pilot(result['pilot'], args.workers)
    paths = sorted(HERE.glob('*.json'))
    (HERE / 'manifest.sha256').write_text(''.join(f'{sha256(p.read_bytes()).hexdigest()}  {p.name}\n' for p in paths), encoding='ascii', newline='\n')
    print('Mission A diagnostics complete:', {k: len(v) for k, v in result.items()}, flush=True)


def s3_schedule_summary(schedule_rows, resource_rows):
    baseline = {r['seed']: r for r in resource_rows if r['arm'] == 'baseline'}
    summary = {}
    for arm, options in SCHEDULE_PROBES.items():
        group = [r for r in schedule_rows if r['arm'] == arm]
        for r in group:
            control = baseline[r['seed']]
            assert r['shock_trace_sha256'] == control['shock_trace_sha256']
            assert r['recovery_pre_shock_band'] == control['recovery_pre_shock_band']
            assert r['configuration'] == control['configuration']
        summary[arm] = dict(configuration_applied_at_surge=options,
                            completed=sum(r['N_completed'] for r in group),
                            delta_completed=sum(r['N_completed'] - baseline[r['seed']]['N_completed'] for r in group),
                            recovery_censored=sum(r['recovery_censored'] for r in group),
                            **average(group, FLEET_METRICS))
    return summary


def primary_report(result, calibrated, workers):
    ie_paired, ie_summary = factorial(result['ie'])
    s3 = {arm: [r for r in result['s3'] if r['arm'] == arm] for arm in SWEEPS}
    for seed in range(10031, 10036):
        assert len({r['shock_trace_sha256'] for r in result['s3'] if r['seed'] == seed}) == 1
    return dict(
        run_id='v270_mission_a', workers=workers,
        bound_contract='Realized-rework hindsight upper bounds; expected CP is a proxy, not a certificate. '
                       'Arrival deadlines are min(H, arrival+10800s). Wall clocks stop at H; unfinished work gets no success credit. '
                       'No queue, closure, dock, empty-return, ASRS competition or cross-job road contention is charged. '
                       'Empty ingress is the optimistic minimum over possible chained dropoffs and homes (zero when coincident).',
        berth_contract='Common berths and all main roads are unchanged; 4 slots/12 footprint units per berth. '
                      'Capacity changes only the number of off-road leaves. Clustered fills around the first authored hub; '
                      'distributed uses least occupied eligible berth, classes placed in descending footprint order.',
        sizing_contract='M2-Std, tested default bays only; recommend smallest tested fleet with full shift completion and '
                        'all started wagons within 3h from disassembly in each seed; report arrival-clock results separately.',
        bounds_runs=result['bound'], bounds_summary={r.id: decomposition([row for row in result['bound'] if row['regime'] == r.id]) for r in calibrated},
        s3_resource_runs=result['s3'], s3_resource_summary={arm: dict(**decomposition(rows), recovery_censored=sum(r['recovery_censored'] for r in rows)) for arm, rows in s3.items()},
        fleet_ie_runs=result['ie'], fleet_ie_paired=ie_paired, fleet_ie_effects=ie_summary,
        sizing_runs=result['sizing'], sizing_table=sizing(result['sizing']))


def write_pilot(rows, workers):
    pairs, summary = pilot_summary(rows)
    dump(HERE / 'p2_commitment_preemption_pilot.json', dict(
        run_id='v270_mission_a', workers=workers, runs=rows, paired_deltas=pairs, mean_paired_deltas=summary,
        protocol='Same v260 rush insertion and 60s probe cadence for 3h; at most one successful swap per epoch, '
                 'both active arms require no compatible idle carrier. Generic ranks non-worsening routes (ties by FIFO) without urgency or kit targeting; '
                 'commitment prioritizes rush-wagon legs by due gain and applies the default RCDR limits.'))


if __name__ == '__main__':
    main()
