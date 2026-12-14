"""Paired, observer-only station forecasts on the nine declared M4 development tapes."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, deque
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if __package__:
    from . import benchmark_r2_m4_paired as paired
else:
    import benchmark_r2_m4_paired as paired

CADENCE = 60
HORIZONS = (900, 1800)
WARMUP = 900
SUSTAIN = 3
DEBOUNCE = 300
THRESHOLDS = {'apm_pressure': .72, 'queue': 1, 'utilization': .8}
PROTOCOL = {
    'sample_s': CADENCE, 'warmup_s': WARMUP, 'horizons_s': HORIZONS,
    'top_1_thresholds': THRESHOLDS, 'resource_cooldown_s': DEBOUNCE,
    'target': 'First of three consecutive samples with busy station and queue >= 1, after an observed negative.',
    'utilization': 'Fraction of last 15 samples through now with at least one busy slot at the station.',
    'alerts': 'At most one station per method and horizon per sample. Ties use resource ID. No replacement during cooldown.',
    'pairing': 'Chronological one-to-one, earliest unmatched same-station onset in (t,t+H].',
    'precision': 'Matched alerts / alerts during [warmup,shift end], all with full follow-up.',
    'false_alarm_fraction': 'Unmatched alerts / alerts. Zero denominators and empty lead distributions are null.',
    'miss_rate': 'Unmatched onsets / onsets in (warmup+H,shift end], with a full alert opportunity.',
    'lead_s': 'Pooled median over all hits. Outcomes scored offline after predictions are fixed.',
    'scope': 'Simulated development traces only. No intervention, tuning, blind validation or corridor accuracy claim.',
    'operations': 'Separate clocks for arrivals and disassembly starts in [0,shift end), 3 h follow-up. Unfinished fail.',
}


def observed_stations(engine):
    """Read current queue and occupied slots independently of predictor classification."""
    busy = {(stage, bay) for stage, bay, _slot in engine._busy_bay_slots}
    return {
        f'{stage}:{bay}': (
            (stage, bay) in busy and (stage, bay) not in engine._bay_outages,
            len(engine.facility_queues.get((stage, bay), ())),
        )
        for stage, bays in engine.topology.facilities.items() for bay in bays
    }


def top_alert(scores, threshold):
    eligible = [(value, resource) for resource, value in scores.items() if value >= threshold]
    return min(eligible, key=lambda item: (-item[0], item[1]))[1] if eligible else None


def detect_onsets(samples):
    runs = Counter()
    observed_negative = set()
    onsets = []
    for now, stations in samples:
        for resource, (busy, depth) in stations.items():
            if not busy or depth < 1:
                observed_negative.add(resource)
                runs[resource] = 0
            else:
                runs[resource] += 1
                if runs[resource] == SUSTAIN and resource in observed_negative:
                    onsets.append((now - (SUSTAIN - 1) * CADENCE, resource))
    return sorted(onsets)


def match_events(alerts, onsets, horizon, window):
    """Keep boundary hits for precision, and only fully exposed events for recall."""
    available = set(onsets)
    pairs = []
    for now, station in sorted(alerts):
        onset = min((event for event in available
                     if event[1] == station and now < event[0] <= now + horizon), default=None)
        if onset is not None:
            available.remove(onset)
            pairs.append((now, station, onset[0]))
    eligible = {event for event in onsets if WARMUP + horizon < event[0] <= window}
    return dict(alerts=len(alerts), hits=len(pairs), false_alarms=len(alerts) - len(pairs),
                eligible_onsets=len(eligible), misses=len(eligible & available), matches=pairs)


def summarize(results):
    totals = {key: sum(result[key] for result in results)
              for key in ('alerts', 'hits', 'false_alarms', 'eligible_onsets', 'misses')}
    leads = [onset - now for result in results for now, _station, onset in result['matches']]
    alerts, eligible = totals['alerts'], totals['eligible_onsets']
    return dict(**totals, precision_at_1=totals['hits'] / alerts if alerts else None,
                false_alarm_fraction=totals['false_alarms'] / alerts if alerts else None,
                miss_rate=totals['misses'] / eligible if eligible else None,
                median_lead_s=median(leads) if leads else None)


def clock_stats(rows, window):
    cohort = [(start, finish) for start, finish in rows if start is not None and 0 <= start < window]
    hits = sum(finish is not None and 0 <= finish - start <= 10800 for start, finish in cohort)
    return dict(eligible=len(cohort), within_3h=hits, unfinished=sum(finish is None for _, finish in cohort),
                within_3h_share=hits / len(cohort) if cohort else None)


def shift_snapshot(session):
    engine = session._engine
    coverage = session.subline_tracker.to_dict()
    traffic = engine.event_time_accounting()
    return dict(
        shift_end_s=engine.now,
        completed=sum(wagon.completed_s is not None and wagon.completed_s <= engine.now
                      for wagon in engine.wagons.values()),
        fleet_configured=len(engine.agents), vehicle_classes=sorted({agent.vehicle.name for agent in engine.agents}),
        distinct_moved=sum(agent.legs > 0 for agent in engine.agents),
        peak_traveling=traffic['peak_traveling_agvs'], peak_busy=traffic['peak_busy_agvs'],
        collisions=engine.collisions, headway_violations=engine.headway_violations,
        exclusive_violations=engine.exclusive_violations,
        observed_deadlock_cycles=engine.monitor.report(engine.now)['deadlock_cycles'],
        custody={key: coverage[key] for key in (
            'covered_sublines', 'expected_bom_cross_line_transfers', 'unreleased_expected_cross_line_transfers',
            'required_cross_line_transfers', 'verified_agv_deliveries', 'unverified_cross_line_transfers',
            'cross_line_coverage_ratio', 'completed_wagon_bom_coverage_ratio', 'cross_line_manual_transfers',
        )},
    )


def run_trace(case):
    recipe, seed = case
    spec = paired.RECIPES[recipe]
    workload, overrides, tape = paired.exogenous_tape(recipe, seed)
    window = spec['hours'] * 3600
    session = paired.UnifiedSession.from_preset(
        f'r2-shadow-{recipe}-{seed}', 'railway03_slp', preset='M2-Ext',
        workload=workload, config=paired.RunConfig(seed=seed, fleet_size=spec['fleet'], horizon_s=window + 10800),
        tick_s=window, frame_retention=1, shift_calendar=paired.ShiftCalendar.preset(spec['hours']),
        repair_class_mix=spec['mix'], station_priority_mode='spt', bay_capacities_override=spec['bays'],
        due_allowance_multiplier=spec['due'], fleet_model='non_nested_5class', physical_feedback=True,
        reservation_backend='native', causal_rework=True, enable_dynamic_recovery=True,
        enable_pdg_liveness=True, enable_core_sched_joint=True,
        core_sched_config=paired.CoReSchedJointConfig(enable_joint_cvcr_search=False, enable_online_m4=False,
                                                      enable_proactive_bottleneck_governor=False),
        **overrides,
    )
    engine = session._engine
    samples = []
    trailing = deque(maxlen=WARMUP // CADENCE)
    alerts = {(method, horizon): [] for method in THRESHOLDS for horizon in HORIZONS}
    last_alert = {}
    followup = window + max(HORIZONS) + (SUSTAIN - 1) * CADENCE
    for now in range(0, followup + 1, CADENCE):
        session._advance(now)
        if now == window:
            operations = shift_snapshot(session)
        stations = observed_stations(engine)
        samples.append((now, stations))
        trailing.append(stations)
        if not WARMUP <= now <= window:
            continue
        engine._refresh_bottleneck_predictor()
        forecast = engine._bottleneck_predictor.predict()
        if forecast.observed_at_s != now:
            raise RuntimeError('Stale observation at shadow scoring boundary')
        queue = {name: depth for name, (_busy, depth) in stations.items()}
        utilization = {name: sum(frame[name][0] for frame in trailing) / len(trailing) for name in stations}
        for horizon in HORIZONS:
            ranked = getattr(forecast, f'horizon_{horizon}s')
            pressure = {row['resource']: row['risk'] for row in ranked if row['kind'] == 'station'}
            for method, scores in (('apm_pressure', pressure), ('queue', queue), ('utilization', utilization)):
                station = top_alert(scores, THRESHOLDS[method])
                key = method, horizon, station
                if station is not None and now - last_alert.get(key, -DEBOUNCE) >= DEBOUNCE:
                    alerts[method, horizon].append((now, station))
                    last_alert[key] = now
    session._advance(window + 10800)
    operations['from_arrival'] = clock_stats(
        ((engine._exogenous_arrivals[wid], wagon.completed_s) for wid, wagon in engine.wagons.items()), window)
    operations['from_disassembly'] = clock_stats(
        ((wagon.disassembly_start_s, wagon.completed_s) for wagon in engine.wagons.values()), window)
    onsets = detect_onsets(samples)
    scores = []
    for (method, horizon), events in alerts.items():
        result = match_events(events, onsets, horizon, window)
        scores.append(dict(method=method, horizon_s=horizon, events=events, **result))
    print(f'{recipe} {seed} completed with {len(onsets)} onsets', flush=True)
    return dict(recipe=recipe, seed=seed, shift_s=window, followup_end_s=followup,
                exogenous_tape_sha256=paired.digest(tape), observations_sha256=paired.digest(samples),
                sample_count=len(samples), onsets=onsets, scores=scores,
                operations=operations, operations_followup_end_s=window + 10800)


def source_hashes():
    sources = ('tools/benchmark_r2_bottleneck_shadow.py', 'tools/benchmark_r2_m4_paired.py',
               'amr_sched/unified_runtime/rf_mars_engine.py', 'amr_sched/unified_runtime/bottleneck_predictor.py',
               'amr_sched/algorithms/core_sched_joint.py', 'amr_sched/unified_runtime/session.py')
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in sources}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--workers', type=int, default=3, choices=range(1, 9))
    args = parser.parse_args()
    hashes = source_hashes()
    cases = [(recipe, seed) for recipe in paired.RECIPES for seed in paired.DEV_SEEDS]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        traces = list(pool.map(run_trace, cases))
    if hashes != source_hashes():
        raise RuntimeError('Benchmark inputs changed during execution')
    summary = [
        dict(recipe=recipe, method=method, horizon_s=horizon, **summarize([
            score for trace in traces if recipe in ('all', trace['recipe']) for score in trace['scores']
            if (score['method'], score['horizon_s']) == (method, horizon)
        ]))
        for recipe in (*paired.RECIPES, 'all') for horizon in HORIZONS for method in THRESHOLDS
    ]
    report = dict(run_id='r2_p03_shadow', simulated_benchmark=True, development_seeds=paired.DEV_SEEDS,
                  protocol=PROTOCOL, protocol_sha256=paired.digest(PROTOCOL), source_sha256=hashes,
                  recipes=paired.RECIPES, traces=traces, summary=summary)
    args.out.parent.mkdir(exist_ok=True, parents=True)
    args.out.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
