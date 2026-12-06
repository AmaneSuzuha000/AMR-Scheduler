"""Run iteration-matched exact comparisons and development-seed runtime ablations."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from itertools import product
from statistics import mean

from amr_sched.algorithms import HJCoOptConfig

from .exact_joint_cpsat import Slot, make_instance, solve_exact, verify_joint_schedule
from .joint_schedulers import EXACT_EXTENSION_ITERATIONS, EXACT_WARM_ITERATIONS, NAMES, solve_exact_comparators
from .regimes import ABLATION_SWITCHES, CALIBRATED_REGIME_SPECS, CONFIRMATION_POLICIES
from .runtime_study import ENDPOINTS, HERE, assert_safe, dump, run_cases, safety_summary

DEV_SEEDS = tuple(range(10021, 10026))
EXACT_CASES = tuple((seed, 3 + i // 5) for i, seed in enumerate(range(10051, 10071)))
ARMS = (*CONFIRMATION_POLICIES, *ABLATION_SWITCHES)


def exact_case(case):
    seed, count, limit = case
    instance = make_instance(seed, count)
    schedules = solve_exact_comparators(instance)
    hint = min(schedules.values(), key=lambda s: verify_joint_schedule(instance, s)['objective'])
    exact = solve_exact(instance, time_limit=limit, workers=2, hint=hint)
    incumbent, bound = exact['objective'], exact['best_bound']
    assert incumbent > 0 and bound > 0
    schedules['CP-SAT'] = {k: Slot(**v) for k, v in exact['schedule'].items()}
    comparisons = {}
    for name, schedule in schedules.items():
        audit = verify_joint_schedule(instance, schedule)
        assert not audit['errors'] and audit['objective'] >= bound - 1e-6, (name, audit, bound)
        obj = audit['objective']
        comparisons[name] = dict(**audit, gap_to_incumbent=(obj - incumbent) / incumbent,
                                 certified_bound_gap=(obj - bound) / bound,
                                 schedule={k: asdict(v) for k, v in schedule.items()})
    return dict(seed=seed, wagons=count, cpsat_incumbent=incumbent, cpsat_lb=bound,
                cpsat_status=exact['status'], algorithms=comparisons)


def exact_summary(rows):
    summary = {}
    for name in ('B4_BudgetMatched', *NAMES[:4]):
        delta = [r['algorithms']['HJ_CoOpt_Exact']['objective'] - r['algorithms'][name]['objective'] for r in rows]
        summary[name] = dict(wins=sum(x < 0 for x in delta), ties=delta.count(0), losses=sum(x > 0 for x in delta))
    return summary


def runtime_summary(rows):
    summary = {}
    interaction_pairs = [('Abl_NoRelease', 'Abl_NoAdmission', 'Abl_NoReleaseAdmission'),
                         ('Abl_NoStationPrio', 'Abl_NoChainDispatch', 'Abl_NoStationDispatch')]
    for regime in CALIBRATED_REGIME_SPECS:
        by_policy = {policy: {r['seed']: r for r in rows if r['regime'] == regime.id and r['policy'] == policy}
                     for policy in ARMS}
        full = by_policy['HJ_CoOpt_Full']
        summary[regime.id] = dict(
            means={policy: {m: mean(r[m] for r in group.values()) for m in ENDPOINTS}
                   for policy, group in by_policy.items()},
            full_minus_comparator={policy: {m: mean(full[s][m] - group[s][m] for s in DEV_SEEDS) for m in ENDPOINTS}
                                   for policy, group in by_policy.items() if policy != 'HJ_CoOpt_Full'},
            interactions={both: {m: mean(full[s][m] + by_policy[both][s][m] - by_policy[a][s][m] - by_policy[b][s][m]
                                         for s in DEV_SEEDS) for m in ENDPOINTS} for a, b, both in interaction_pairs})
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers', default=16, type=int)
    parser.add_argument('--limit', default=60, type=float, help='Seconds per CP-SAT instance')
    args = parser.parse_args()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        exact = list(pool.map(exact_case, [(s, w, args.limit) for s, w in EXACT_CASES]))
    print('Exact verified schedules', sum(len(r['algorithms']) for r in exact), flush=True)
    rows = run_cases(product(DEV_SEEDS, CALIBRATED_REGIME_SPECS, ARMS), args.workers)
    assert_safe(rows)
    write_result(exact, rows, args.workers, args.limit)
    print(f'{len(rows)} ablation runs', flush=True)


def write_result(exact, rows, workers, limit):
    dump(HERE / 'p5_hj_coopt_and_ablation.json', dict(run_id='v260_p5_p7', dev_seeds=DEV_SEEDS, arms=ARMS,
        workers=workers, regime_specs=[asdict(r) for r in CALIBRATED_REGIME_SPECS], hj_config=asdict(HJCoOptConfig()),
        ablation_switches=ABLATION_SWITCHES,
        exact=dict(rows=exact, win_tie_loss=exact_summary(exact), cpsat_time_limit_s=limit,
                   warm_start_iterations=EXACT_WARM_ITERATIONS, extension_iterations=EXACT_EXTENSION_ITERATIONS,
                   negative_bound_gaps=sum(a['certified_bound_gap'] < 0 for r in exact for a in r['algorithms'].values()),
                   violation_count=sum(len(a['errors']) for r in exact for a in r['algorithms'].values())),
        runtime=dict(rows=rows, summary=runtime_summary(rows), safety=safety_summary(rows))))


if __name__ == '__main__':
    main()
