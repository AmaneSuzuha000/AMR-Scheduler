"""Replay paired dynamic disturbances against the four confirmation policies."""
import argparse
from collections import defaultdict
from dataclasses import replace
from itertools import product
from random import Random
from statistics import mean

from amr_sched.rf_mars.kitting_dag import Workload
from amr_sched.unified_runtime.integrated_model import RepairClass
from .regimes import CALIBRATED_REGIME_SPECS, CONFIRMATION_POLICIES, build_workload
from .runtime_study import ENDPOINTS, HERE, assert_safe, dump, run_cases, safety_summary

SHOCK_SEEDS = tuple(range(10031, 10036))
SHOCK_REGIMES = {'S1_BogieBayOutage': 'R4_Cal', 'S2_FleetAttrition20pct': 'R3_Cal',
                 'S3_HeavyReworkSurge': 'R4_Cal', 'S4_UrgentRushInsertion': 'R5_Cal'}


def prepare_shock(seed, regime, shock):
    workload = build_workload(seed, regime)
    start = 6 * 3600
    end = start + 7200
    trace = dict(kind=shock, start_s=start, end_s=end)
    overrides = {}
    rng = Random(f'v260/shock/{shock}/{seed}')
    if shock == 'S1_BogieBayOutage':
        trace['stage'] = 'bogie_core'
    elif shock == 'S2_FleetAttrition20pct':
        fleet = regime.fleet
        removals = {name: count // 5 for name, count in fleet.items()}
        remainder = regime.agvs // 5 - sum(removals.values())
        order = sorted(fleet, key=lambda name: (-(fleet[name] % 5), name))
        for name in order[:remainder]:
            removals[name] += 1
        trace['class_removals'] = removals
    elif shock in {'S3_HeavyReworkSurge', 'S4_UrgentRushInsertion'}:
        surge = shock == 'S3_HeavyReworkSurge'
        if not surge:
            trace['end_s'] = start
        times = [start + rng.randrange(0, 7200) for _ in range(8)] if surge else [start] * 4
        templates = rng.sample(workload.wagons, len(times))
        added = tuple(replace(w, id=regime.wagons + i, release_s=t)
                      for i, (w, t) in enumerate(zip(templates, sorted(times))))
        workload = Workload((*workload.wagons, *added), workload.background)
        if surge:
            overrides['wagon_class_overrides'] = dict.fromkeys((w.id for w in added), RepairClass.HEAVY)
            overrides['forced_wheelset_rework'] = tuple(w.id for w in added if rng.random() < .9)
        else:
            overrides['wagon_due_overrides'] = {w.id: w.release_s + 6000 for w in added}
        trace['added_wagons'] = [dict(id=w.id, arrival_s=w.release_s, due_s=overrides.get('wagon_due_overrides', {}).get(w.id),
                                      repair_class_override='HEAVY' if surge else None,
                                      forced_wheelset_rework=w.id in overrides.get('forced_wheelset_rework', ())) for w in added]
    else:
        raise ValueError(shock)
    return workload, overrides, trace


def install_shock(session, trace):
    engine = session._engine
    start, end = trace['start_s'], trace['end_s']
    if trace['kind'] == 'S1_BogieBayOutage':
        # The stage is an alias of the physical bogie bay. Interrupt only new core service.
        facility = engine.topology.facilities[engine._bogie_bay_aliases.get(trace['stage'], trace['stage'])][0]
        trace['facility'] = facility
        engine._at(start, engine._begin_bay_outage, trace['stage'], facility, end)
    elif trace['kind'] == 'S2_FleetAttrition20pct':
        groups = defaultdict(list)
        for agent in engine.agents:
            groups[agent.vehicle.name].append(agent.id)
        rng = Random(f"v260/fleet-outage/{engine.config.seed}")
        trace['carrier_ids'] = sorted(i for name, n in sorted(trace['class_removals'].items())
                                      for i in rng.sample(groups[name], n))
        engine.schedule_fleet_outage(start, end, trace['carrier_ids'])


def recovery(engine, trace, horizon):
    # Counts all offered work, including the external release queue. Sample every five minutes.
    # Require three consecutive post-shock observations within the one-hour pre-shock band.
    start, end = trace['start_s'], trace['end_s']

    def load(t):
        return sum(arrival <= t for arrival in engine._exogenous_arrivals.values()) - sum(
            w.completed_s is not None and w.completed_s <= t for w in engine.wagons.values())

    band_samples = [load(t) for t in range(start - 3600, start, 300)]
    band = [min(band_samples), max(band_samples)]
    series = [[t, load(t)] for t in range(end, horizon + 1, 300)]
    recovered = next((series[i][0] for i in range(len(series) - 2)
                      if all(band[0] <= n <= band[1] for _, n in series[i:i + 3])), None)
    events = [list(event) for event in engine.event_log
              if event[1] in {'fault_bay_outage', 'bay_restored', 'fleet_outage', 'fleet_recovered'}]
    return dict(recovery_time_s=None if recovered is None else recovered - end, recovery_censored=recovered is None,
                recovery_observed_through_s=horizon - end, recovery_pre_shock_band=band, recovery_series=series,
                shock_events=events)


def summarize(rows):
    out = {}
    for shock, policy in product(SHOCK_REGIMES, CONFIRMATION_POLICIES):
        group = [r for r in rows if r['shock'] == shock and r['policy'] == policy]
        observed = [r['recovery_time_s'] for r in group if not r['recovery_censored']]
        out.setdefault(shock, {})[policy] = {**{m: mean(r[m] for r in group) for m in ENDPOINTS},
            'recovery_mean_observed_s': mean(observed) if observed else None,
            'recovery_censored_count': len(group) - len(observed),
            'mean_worst_class_on_time_ratio': mean(r['worst_class_on_time']['value'] for r in group),
            'mean_worst_class_restricted_turnaround_s': mean(r['worst_class_restricted_turnaround']['value'] for r in group)}
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers', default=16, type=int)
    args = parser.parse_args()
    regimes = {r.id: r for r in CALIBRATED_REGIME_SPECS}
    cases = [(seed, regimes[SHOCK_REGIMES[shock]], policy, None, shock)
             for seed, shock, policy in product(SHOCK_SEEDS, SHOCK_REGIMES, CONFIRMATION_POLICIES)]
    rows = run_cases(cases, args.workers)
    assert_safe(rows)
    for seed, shock in product(SHOCK_SEEDS, SHOCK_REGIMES):
        group = [r for r in rows if r['seed'] == seed and r['shock'] == shock]
        assert len({r['shock_trace_sha256'] for r in group}) == 1
    for row in rows:
        classes = row['class_metrics']
        on_time = min(classes, key=lambda c: classes[c]['on_time_ratio'])
        turnover = max(classes, key=lambda c: classes[c]['restricted_turnaround_s'])
        row['worst_class_on_time'] = dict(repair_class=on_time, value=classes[on_time]['on_time_ratio'])
        row['worst_class_restricted_turnaround'] = dict(repair_class=turnover, value=classes[turnover]['restricted_turnaround_s'])
    dump(HERE / 'p6_dynamic_shocks.json', dict(run_id='v260_p5_p7', seeds=SHOCK_SEEDS,
         shock_regimes=SHOCK_REGIMES, runs=rows, summary=summarize(rows), safety=safety_summary(rows)))
    print(f'{len(rows)} shock runs, 20 paired traces', flush=True)


if __name__ == '__main__':
    main()
