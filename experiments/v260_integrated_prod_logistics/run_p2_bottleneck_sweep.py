"""Paired full-factorial model sweep and live R1--R5 calibration."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
from itertools import product
import json
import os
from pathlib import Path
from statistics import mean
import sys
from time import perf_counter

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.v260_integrated_prod_logistics.regimes import POLICIES, REGIMES, Regime, make_session
from amr_sched.unified_runtime.integrated_model import PROFILES

SEEDS = (10001, 10002, 10003)
MODELS = ('M2-Std', 'M2-Ext', 'M2-Ext-Matched')
WAGONS = (50, 75, 100)
AGVS = (40, 70, 100)
SHIFT = (16, 24)


def evaluate(seed, regime, policy):
    start = perf_counter()
    session = make_session(seed, regime, policy)
    horizon = regime.shift_hours * 3600
    frame = session.run(horizon)
    engine = session._engine
    fleet = engine.agents
    wagons = tuple(engine.wagons.values())
    complete = [w for w in wagons if w.completed_s is not None and w.completed_s <= horizon]
    finished = {w.spec.id for w in complete}
    turns = [w.completed_s - w.spec.release_s for w in complete]
    on_time = sum(w.completed_s <= engine._wagon_due(w) for w in complete)
    rf = frame.state['rf_mars']
    bom = frame.state['subline_kitting']
    expected = engine.expected_machine_work_s
    assert expected > 0 and len(fleet) == regime.agvs and len(wagons) == regime.wagons
    assert (rf['safety']['conflicting_occupancy'], rf['liveness']['unresolved_internal_deadlocks']) == (0, 0)
    if complete:
        assert bom['completed_wagon_bom_coverage_ratio'] == 1.0
    return dict(seed=seed, regime=regime.id, preset=regime.preset, policy=policy, wagons=len(wagons),
                agvs=len(fleet), fleet_mix=dict(Counter(a.vehicle.name for a in fleet)), shift_hours=regime.shift_hours,
                complete=len(complete), completion_ratio=len(complete) / len(wagons), within_3h=sum(t <= 10800 for t in turns),
                mean_turnaround_s=mean(turns) if turns else None, on_time=on_time, on_time_ratio=on_time / len(wagons),
                weighted_tardiness_lower_bound_s=sum(PROFILES[engine._repair_classes[w.spec.id]].tardiness_weight *
                    max(0, (w.completed_s if w.spec.id in finished else horizon) - engine._wagon_due(w)) for w in wagons),
                class_counts=dict(Counter(c.value for c in engine._repair_classes.values())),
                class_rework_draws=dict(Counter(c for (_, c), outcome in engine._rework.items() if outcome)),
                horizon_censored_mean_flow_s=mean((w.completed_s if w.spec.id in finished else horizon) - w.spec.release_s for w in wagons),
                expected_machine_work_s=expected, expected_flat_machine_work_s=engine.expected_flat_machine_work_s,
                machine_work_scale=engine.machine_work_scale, completed_wagon_bom_coverage_ratio=bom['completed_wagon_bom_coverage_ratio'],
                unreleased_expected_cross_line_transfers=bom['unreleased_expected_cross_line_transfers'],
                rf_safety_conflicts=rf['safety']['conflicting_occupancy'], elapsed_s=perf_counter() - start)


def grid_cases():
    for seed, model, w, a, h in product(SEEDS, MODELS, WAGONS, AGVS, SHIFT):
        yield seed, Regime('grid', 'Paired factorial', w, a, h, model, 'standard', .8 * h, 5), POLICIES[-1]


def calibration_cases():
    return product(SEEDS, REGIMES, POLICIES)


def run_pool(cases, workers):
    rows = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        pending = [pool.submit(evaluate, seed, regime, policy) for seed, regime, policy in cases]
        for future in as_completed(pending):
            row = future.result()
            rows.append(row)
            if row['regime'] != 'grid' or len(rows) % 12 == 0:
                print(f"{len(rows)}/{len(pending)} {row['regime']} {row['seed']} {row['preset']} {row['policy']}: "
                      f"{row['complete']}/{row['wagons']}, on-time={row['on_time']}, "
                      f"mean={row['mean_turnaround_s']}, worker={row['elapsed_s']:.2f}s", flush=True)
    return sorted(rows, key=lambda r: (r['regime'], r['preset'], r['wagons'], r['agvs'], r['shift_hours'], r['policy'], r['seed']))


def summary(rows, group_key):
    result = {}
    for group in sorted({r[group_key] for r in rows}):
        subset = [r for r in rows if r[group_key] == group]
        result[group] = {}
        for policy in sorted({r['policy'] for r in subset}):
            group_rows = [r for r in subset if r['policy'] == policy]
            result[group][policy] = dict(
                runs=len(group_rows), completion_ratio=mean(r['completion_ratio'] for r in group_rows),
                complete=mean(r['complete'] for r in group_rows), on_time_ratio=mean(r['on_time_ratio'] for r in group_rows),
                within_3h=mean(r['within_3h'] for r in group_rows),
                mean_turnaround_s=mean(r['mean_turnaround_s'] for r in group_rows if r['mean_turnaround_s'] is not None)
                    if any(r['mean_turnaround_s'] is not None for r in group_rows) else None,
                mean_work_ratio=mean(r['expected_machine_work_s'] / r['expected_flat_machine_work_s'] for r in group_rows),
            )
    return result


def check_calibration(rows):
    assert len(rows) == len(SEEDS) * len(REGIMES) * len(POLICIES)
    for r in rows:
        if r['regime'] == 'R1' and r['policy'] == POLICIES[-1]:
            assert r['complete'] == 50 and r['mean_turnaround_s'] <= 10800, r
        elif r['regime'] != 'R1' and r['policy'] != POLICIES[-1]:
            assert r['completion_ratio'] < 1 and r['on_time_ratio'] < 1, r
    findings = summary(rows, 'regime')
    strong = findings['R1'][POLICIES[-1]]
    for policy in POLICIES[:-1]:
        naive = findings['R1'][policy]
        assert (naive['complete'] < 50 or naive['within_3h'] < strong['within_3h']
                or naive['mean_turnaround_s'] > strong['mean_turnaround_s'] + 60), (policy, naive, strong)
    return findings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, choices=range(1, 17), default=min(16, os.cpu_count() or 1))
    parser.add_argument('--calibration-only', action='store_true', help='Print trial calibration without writing the full artifact')
    args = parser.parse_args()
    start = perf_counter()
    if args.calibration_only:
        calibration = run_pool(calibration_cases(), args.workers)
        print(json.dumps(summary(calibration, 'regime'), indent=2))
        check_calibration(calibration)
        return
    rows = run_pool([*grid_cases(), *calibration_cases()], args.workers)
    grid = [r for r in rows if r['regime'] == 'grid']
    calibration = [r for r in rows if r['regime'] != 'grid']
    assert len(grid) == len(SEEDS) * len(MODELS) * len(WAGONS) * len(AGVS) * len(SHIFT)
    assert len({(r['seed'], r['preset'], r['wagons'], r['agvs'], r['shift_hours']) for r in grid}) == len(grid)
    matched = [r for r in grid if r['preset'] == 'M2-Ext-Matched']
    flat = {(r['seed'], r['wagons'], r['agvs'], r['shift_hours']): r for r in grid if r['preset'] == 'M2-Std'}
    mismatch = max(abs(r['expected_machine_work_s'] / flat[r['seed'], r['wagons'], r['agvs'], r['shift_hours']]
                       ['expected_machine_work_s'] - 1) for r in matched)
    assert mismatch <= .02
    assert all(r['expected_machine_work_s'] > r['expected_flat_machine_work_s'] for r in grid if r['preset'] == 'M2-Ext')
    calibrated = check_calibration(calibration)
    payload = dict(schema='v260_p2', workers=args.workers, elapsed_s=perf_counter() - start, seeds=SEEDS,
                   grid_axes=dict(wagons=WAGONS, agvs=AGVS, hours=SHIFT, models=MODELS),
                   grid_summary=summary(grid, 'preset'), matched_max_relative_work_error=mismatch,
                   regimes=[asdict(r) for r in REGIMES], calibration_summary=calibrated, grid=grid, calibration=calibration)
    Path(__file__).with_name('p2_bottleneck_sweep.json').write_text(
        json.dumps(payload, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    print(f'{len(grid)} grid + {len(calibration)} calibration runs, max work error {mismatch:.3g}, {payload["elapsed_s"]:.2f}s')


if __name__ == '__main__':
    main()
