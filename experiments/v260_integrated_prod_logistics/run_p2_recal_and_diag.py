"""Run offered-load calibration and paired fleet-capacity interventions."""
import argparse
from dataclasses import asdict, replace
from itertools import product
import json
from statistics import mean

from .regimes import EXTREME_REGIMES, REGIMES, build_workload
from .runtime_study import HERE, assert_safe, cohort_metrics, dump, run_cases

CAL_SEEDS = tuple(range(10011, 10016))
DIAG_SEEDS = (10001, 10002, 10003)
CANDIDATES = ((24, 32, 40), (18, 25, 32), (45, 47, 49, 51, 53), (12, 18, 25))


def inherited_contrasts():
    grid = json.loads((HERE / 'p2_bottleneck_sweep.json').read_text(encoding='utf8'))['grid']
    cells = {}
    for row in grid:
        key = (row['seed'], row['preset'], row['wagons'], row['shift_hours'])
        cells.setdefault(key, {})[row['agvs']] = row
    return [dict(seed=seed, preset=preset, N_offered=w, shift_hours=h,
                 completion_ratios={str(a): by_a[a]['completion_ratio'] for a in (40, 70, 100)},
                 delta_40_to_70=by_a[70]['completion_ratio'] - by_a[40]['completion_ratio'],
                 delta_70_to_100=by_a[100]['completion_ratio'] - by_a[70]['completion_ratio'])
            for (seed, preset, w, h), by_a in sorted(cells.items())]


def choose_due(rows):
    horizon = rows[0]['shift_hours'] * 3600
    candidates = []
    for step in range(5, 251):
        k = step / 100
        scores = []
        for row in rows:
            cohort = [{**w, 'due_s': w['arrival_s'] + k * (w['due_s'] - w['arrival_s'])} for w in row['cohort']]
            scores.append(cohort_metrics(cohort, horizon)['on_time_ratio'])
        candidates.append((abs(mean(scores) - .25), abs(1 - k), k))
    return min(candidates)[2]


def calibrate(workers):
    levels = {r.id: set(levels) for r, levels in zip(REGIMES[1:], CANDIDATES)}
    history = []
    selected = [(REGIMES[0], None)]
    for attempt in range(5):
        cases = [(seed, replace(r, id=r.id + '_Cal', wagons=count), 'SPT_Nearest')
                 for r in REGIMES[1:] for count in sorted(levels[r.id]) for seed in CAL_SEEDS]
        if attempt == 0:
            cases.extend((seed, REGIMES[0], 'SPT_Nearest') for seed in CAL_SEEDS)
        rows = run_cases(cases, workers)
        assert_safe(rows)
        history.extend(rows)
        print('Calibration screen', attempt + 1, flush=True)
        if attempt == 0:
            selected[0] = (REGIMES[0], [r for r in rows if r['regime'] == 'R1'])
        for r in REGIMES[1:]:
            if not levels[r.id]:
                continue
            screen = []
            for count in sorted(levels[r.id]):
                group = [x for x in rows if x['regime'] == r.id + '_Cal' and x['N_offered'] == count]
                rate = mean(x['completion_ratio'] for x in group)
                screen.append((count, rate, group))
            print(r.id, [(n, round(rate, 4)) for n, rate, _ in screen], flush=True)
            viable = [x for x in screen if .30 <= x[1] <= .65]
            if viable:
                count, _, group = min(viable, key=lambda x: (-sum(.30 <= y['completion_ratio'] <= .65 for y in x[2]), abs(x[1] - .475)))
                selected.append((replace(r, id=r.id + '_Cal', wagons=count), group))
                levels[r.id].clear()
            else:
                count, rate, _ = min(screen, key=lambda x: abs(x[1] - .475))
                # Scale about the current point while keeping class, fleet, equipment and wave settings fixed.
                factor = .67 if rate < .30 else 1.4
                levels[r.id] = {max(3, round(count * factor)), max(3, round(count * (factor + .12)))}
        if len(selected) == 5:
            break
    assert len(selected) == 5, levels
    regimes = sorted([replace(regime, due_multiplier=choose_due(group)) for regime, group in selected], key=lambda r: r.id)
    confirmed = run_cases(product(CAL_SEEDS, regimes, ('SPT_Nearest',)), workers)
    assert_safe(confirmed)
    summaries = {}
    for regime in regimes:
        group = [r for r in confirmed if r['regime'] == regime.id]
        completion = mean(r['completion_ratio'] for r in group)
        on_time = mean(r['on_time_ratio'] for r in group)
        assert regime.id == 'R1' or .30 <= completion <= .65, (regime, completion)
        assert .15 <= on_time <= .35, (regime, on_time)
        summaries[regime.id] = dict(completion_ratio=completion, on_time_ratio=on_time,
                                    completion_in_target_seeds=sum(.30 <= r['completion_ratio'] <= .65 for r in group))
    return regimes, history, confirmed, summaries


def diagnostic(workers):
    cases = [(seed, replace(REGIMES[0], id='Fleet_Diag', wagons=w, agvs=a, wave_size=5, release_span_hours=19.2),
              'BMF_FJ_Coupled', {'corridor_capacity_factor': cap, 'corridor_lock_padding_factor': padding,
                                 'parking_design_fleet_size': parking})
             for (seed, w, a), (cap, padding, parking) in product(product(DIAG_SEEDS, (50, 75), (40, 70, 100)),
                                                          ((1, 1., None), (2, 1., None), (1, 0., None), (1, 1., 100)))]
    rows = run_cases(cases, workers)
    assert_safe(rows)
    for row, case in zip(rows, cases):
        row.update(case[3])
    metrics = ('completion_ratio', 'restricted_turnaround_s', 'reservation_wait_s', 'deadhead_ratio')
    contrasts = []
    for seed, w, a in product(DIAG_SEEDS, (50, 75), (40, 70, 100)):
        normal, higher_occupancy, reduced_padding, expanded_parking = [r for r in rows if (r['seed'], r['N_offered'], r['agvs']) == (seed, w, a)]
        contrasts.append(dict(seed=seed, N_offered=w, agvs=a,
                              higher_occupancy_minus_normal={m: higher_occupancy[m] - normal[m] for m in metrics},
                              reduced_padding_minus_normal={m: reduced_padding[m] - normal[m] for m in metrics},
                              expanded_parking_minus_normal={m: expanded_parking[m] - normal[m] for m in metrics}))
    return rows, contrasts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers', default=16, type=int)
    args = parser.parse_args()
    regimes, screens, confirmed, summaries = calibrate(args.workers)
    print('Calibration confirmed', summaries, flush=True)
    rows, contrasts = diagnostic(args.workers)
    dump(HERE / 'p2_recalibration_and_fleet_diag.json', dict(
        run_id='v260_p5_p7', calibration_seeds=CAL_SEEDS, diagnostic_seeds=DIAG_SEEDS,
        calibrated_regimes=[asdict(r) for r in regimes], extreme_reference=[asdict(r) for r in EXTREME_REGIMES],
        calibration_screens=screens, calibration_runs=confirmed, calibration_summary=summaries,
        original_grid_within_cell=inherited_contrasts(), diagnostic_runs=rows, diagnostic_paired=contrasts))
    print(f'{len(screens)} screening, {len(confirmed)} confirmed calibration, {len(rows)} diagnostics', flush=True)


if __name__ == '__main__':
    main()
