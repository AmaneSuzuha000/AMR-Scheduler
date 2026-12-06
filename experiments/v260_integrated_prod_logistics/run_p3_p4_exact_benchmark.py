"""Run the 20 exact/heuristic comparisons in a spawn-safe worker pool."""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
import json
import os
from pathlib import Path
from statistics import mean
import sys
from time import perf_counter

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.v260_integrated_prod_logistics.exact_joint_cpsat import (
    Slot, make_instance, solve_exact, suite, verify_joint_schedule,
)
from experiments.v260_integrated_prod_logistics.joint_schedulers import NAMES, solve_baselines


def evaluate(case, limit=60, threads=2):
    seed, count = case
    instance = make_instance(seed, count)
    start = perf_counter()
    schedules = solve_baselines(instance)
    heuristic_time = perf_counter() - start
    hint = min(schedules.values(), key=lambda s: verify_joint_schedule(instance, s)['objective'])
    exact = solve_exact(instance, time_limit=limit, workers=threads, hint=hint)
    bound = exact['best_bound']
    schedules = {'CP-SAT': {k: Slot(**v) for k, v in exact['schedule'].items()}, **schedules}
    rows = {}
    for name, schedule in schedules.items():
        audit = verify_joint_schedule(instance, schedule)
        assert audit['valid'], (seed, name, audit['errors'])
        if name == 'CP-SAT':
            assert audit == exact['verification']
            continue
        obj = audit['objective']
        assert obj >= bound - 1e-6, (seed, name, obj, bound)
        rows[name] = dict(objective=obj, bound_gap_percent=100 * (obj - bound) / max(1, bound),
                          incumbent_gap_percent=100 * (obj - exact['objective']) / max(1, exact['objective']),
                          verification=audit, schedule={k: asdict(v) for k, v in sorted(schedule.items())})
    return dict(seed=seed, wagon_count=count, instance=asdict(instance), cpsat=exact, baselines=rows,
                baseline_total_time_s=heuristic_time)


def summarize(rows):
    result = {}
    for count in sorted({r['wagon_count'] for r in rows}):
        group = [r for r in rows if r['wagon_count'] == count]
        result[count] = dict(instances=len(group), optimal=sum(r['cpsat']['status'] == 'OPTIMAL' for r in group),
                             feasible_with_gap=sum(r['cpsat']['gap_percent'] > 1e-8 for r in group),
                             cpsat_mean_objective=mean(r['cpsat']['objective'] for r in group),
                             cpsat_mean_gap_percent=mean(r['cpsat']['gap_percent'] for r in group),
                             baselines={name: dict(mean_objective=mean(r['baselines'][name]['objective'] for r in group),
                                                   mean_bound_gap_percent=mean(r['baselines'][name]['bound_gap_percent'] for r in group))
                                        for name in NAMES})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, choices=range(1, 17), default=min(16, os.cpu_count() or 1))
    args = parser.parse_args()
    threads = max(1, min(4, (os.cpu_count() or 1) // args.workers))
    rows = []
    start = perf_counter()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        pending = [pool.submit(evaluate, case, 60, threads) for case in suite()]
        for future in as_completed(pending):
            row = future.result()
            rows.append(row)
            print(f"{row['seed']} W={row['wagon_count']} {row['cpsat']['status']} "
                  f"objective={row['cpsat']['objective']} bound={row['cpsat']['best_bound']}", flush=True)
    rows.sort(key=lambda r: r['seed'])
    verified = sum(r['cpsat']['verification']['valid'] + sum(b['verification']['valid'] for b in r['baselines'].values())
                   for r in rows)
    errors = sum(len(r['cpsat']['verification']['errors']) + sum(len(b['verification']['errors'])
                 for b in r['baselines'].values()) for r in rows)
    negative = sum(b['objective'] < r['cpsat']['best_bound'] - 1e-6
                   for r in rows for b in r['baselines'].values())
    assert (len(rows), verified, errors, negative) == (20, 120, 0, 0)
    payload = dict(schema='v260_p3_p4', workers=args.workers, solver_threads_per_worker=threads,
                   elapsed_s=perf_counter() - start, verified_schedules=verified, verifier_errors=errors,
                   negative_bound_gaps=negative, by_wagon_count=summarize(rows), instances=rows)
    Path(__file__).with_name('p3_p4_exact_benchmark.json').write_text(
        json.dumps(payload, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    print(f'{verified}/120 valid; verifier errors={errors}; negative gaps={negative}; {payload["elapsed_s"]:.2f}s')


if __name__ == '__main__':
    main()
