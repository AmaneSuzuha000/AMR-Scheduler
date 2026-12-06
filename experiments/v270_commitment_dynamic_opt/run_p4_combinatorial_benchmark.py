"""Equal elapsed-budget, single-thread exact shop benchmark with verified incumbents."""
from concurrent.futures import ProcessPoolExecutor
from math import sqrt
from statistics import mean, stdev
from time import perf_counter

from scipy.stats import t
from experiments.v260_integrated_prod_logistics.exact_joint_cpsat import make_instance
from experiments.v260_integrated_prod_logistics.runtime_study import dump
from .crc_lns_solver import Shop, alns, b4, cpsat, crc_lns, verified, warm_start
from pathlib import Path

HERE = Path(__file__).parent
ARMS = {'B4_BudgetMatched': b4, 'ALNS_Standalone': alns, 'CPSAT_SameBudget': None,
        'CRC_LNS_Full': (True, True), 'CRC_LNS_NoLRHO': (True, False),
        'CRC_LNS_FullReplay': (False, True), 'CRC_LNS_BothOff': (False, False)}
SEARCH_S, REFERENCE_S = 15., 60.
CASES = [(10051 + i * 5 + j, w) for i, w in enumerate((3, 4, 5, 6, 8)) for j in range(5)]


def case(pair):
    seed, w = pair
    shop = Shop(make_instance(seed, w))
    warm = warm_start(shop)
    start = perf_counter()
    schedule, lb, status = cpsat(shop, warm[0], {}, start + REFERENCE_S)
    reference = {**verified(shop, schedule), 'lower_bound': lb, 'status': status, 'elapsed_s': perf_counter() - start}
    rows = {}
    # Rotate treatment ordering without changing seeds, initialization or budget.
    names = list(ARMS)
    offset = seed % len(names)
    for name in names[offset:] + names[:offset]:
        fn = ARMS[name]
        start = perf_counter()
        deadline = start + SEARCH_S
        if fn is None:
            schedule, bound, status = cpsat(shop, warm[0], {}, deadline)
            telemetry = {'lower_bound': bound, 'status': status}
        elif isinstance(fn, tuple):
            schedule, telemetry = crc_lns(shop, warm, deadline, incremental=fn[0], lrho=fn[1])
        else:
            schedule, telemetry = fn(shop, warm, deadline)
        elapsed = perf_counter() - start
        result = verified(shop, schedule)
        obj, ref = result['objective'], reference['objective']
        assert lb <= obj and obj <= warm[1] and lb <= ref
        rows[name] = {**result, **telemetry, 'elapsed_s': elapsed,
                      'gap_to_reference_incumbent_percent': 100 * (obj - ref) / max(1, ref),
                      'certified_gap_percent': 100 * (obj - lb) / max(1, obj)}
    return dict(seed=seed, W=w, warm_start=verified(shop, warm[0]), reference=reference, arms=rows)


def lower95(values):
    return mean(values) - t.ppf(.95, len(values)-1) * stdev(values) / sqrt(len(values))


def summarize(rows):
    full = 'CRC_LNS_Full'
    return {name: {'objective_mean': mean(r['arms'][name]['objective'] for r in rows),
                   'certified_gap_mean_percent': mean(r['arms'][name]['certified_gap_percent'] for r in rows),
                   'reference_incumbent_gap_mean_percent': mean(r['arms'][name]['gap_to_reference_incumbent_percent'] for r in rows),
                   'paired_saving_full_mean': mean(r['arms'][name]['objective'] - r['arms'][full]['objective'] for r in rows),
                   'paired_saving_full_lower95': lower95([r['arms'][name]['objective'] - r['arms'][full]['objective'] for r in rows]),
                   'p99_latency_ms_mean': mean(r['arms'][name].get('eval_latency_ms_p99', 0) for r in rows) if isinstance(ARMS[name], tuple) else None}
            for name in ARMS}


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(case, CASES))
    ratios = [r['arms']['CRC_LNS_FullReplay']['eval_latency_ms_p99'] / r['arms']['CRC_LNS_Full']['eval_latency_ms_p99'] for r in rows]
    dump(HERE / 'p4_combinatorial_benchmark.json', dict(run_id='v270_mission_b', instances=rows,
         search_budget_s=SEARCH_S, reference_budget_s=REFERENCE_S, solver_threads=1,
         verifier_violations=0, negative_bound_gaps=0, summary=summarize(rows),
         by_W={w: summarize([r for r in rows if r['W'] == w]) for w in (3, 4, 5, 6, 8)},
         seq_diff_speedup_p99_mean=mean(ratios), seq_diff_speedup_p99_lower95=lower95(ratios)))
    print(f'P4: {len(rows)} instances, {len(ARMS)} arms; all incumbents verified', flush=True)


if __name__ == '__main__':
    main()
