"""Run the v3 paired benchmark and write a replayable LF-only evidence artifact."""
from __future__ import annotations

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
import json
import os
from pathlib import Path
from statistics import mean
from time import perf_counter

for _name in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'PYTHONUTF8'):
    os.environ[_name] = '1'

import numpy as np
from scipy.stats import rankdata

from experiments.v260_integrated_prod_logistics.exact_joint_cpsat import Slot, make_instance, verify_joint_schedule
from experiments.v2100_codesign_sota.crc_lns_v3 import (
    CPSAT_Ref60s, CPSAT_Warm15s, CRC_LNS_v290, CRC_LNS_v3, HGTS_XLG23, SPGA_JL26, TS_BDY23,
    Shop, bounds_v3,
)

WIDTHS_V3 = (3, 4, 5, 6, 8, 10, 12, 15, 20, 25)
CASES_V3 = tuple((10051 + 5 * i + j, w) for i, w in enumerate(WIDTHS_V3) for j in range(5))
EQUAL_BUDGET = (CRC_LNS_v3, CRC_LNS_v290, TS_BDY23, HGTS_XLG23, SPGA_JL26, CPSAT_Warm15s)
COMPARATORS = tuple(solver.__name__ for solver in (*EQUAL_BUDGET[1:], CPSAT_Ref60s))
ARM_V3 = CRC_LNS_v3.__name__
REFERENCE = CPSAT_Ref60s.__name__
ARMS = (ARM_V3, *COMPARATORS)
HERE = Path(__file__).parent
OUTPUT = HERE / 'w2_crc_lns_v3.json'
PRIOR_OUTPUT = HERE.parent / 'v290_world_sota' / 'w2_crc_lns_v290.json'
RUN_ID = 'v2100_w2_crclns_v3'
SCHEMA = 'amr.v2100.w2_crc_lns.v3'
PUBLICATIONS = {
    'TS_BDY23': dict(doi='10.1016/j.ejor.2023.07.036', scope='FJSP with transportation resources',
                     adaptation='Finite critical-path insertion/swap candidates, weighted objective, tenure range and restart.'),
    'HGTS_XLG23': dict(doi='10.1016/j.jmsy.2023.09.002', scope='Distributed flexible job shop scheduling',
                       adaptation='Precedence-preserving crossover and tabu intensification with new AGV genes for this shop.'),
    'SPGA_JL26': dict(doi='10.1016/j.cor.2026.107524', scope='Dynamic FJSP with AGV failures',
                      adaptation='Repository adaptation with common joint decoder and single-worker population evolution.'),
}


def _wilcoxon(deltas):
    """Exact two-sided conditional signed-rank test with midranks, dropping zeros."""
    nonzero = np.asarray([d for d in deltas if d])
    if not len(nonzero):
        return 0.0, 1.0
    ranks = [int(2 * rank) for rank in rankdata(np.abs(nonzero))]
    positive = sum(rank for d, rank in zip(nonzero, ranks) if d > 0)
    statistic = min(positive, sum(ranks) - positive)
    ways = [1]
    for rank in ranks:
        convolution = ways + [0] * rank
        for index, count in enumerate(ways):
            convolution[index + rank] += count
        ways = convolution
    return statistic / 2, min(1.0, 2 * sum(ways[:statistic + 1]) / (2 ** len(ranks)))


def paired_statistics(rows):
    comparisons = {}
    for name in COMPARATORS:
        deltas = [r['arms'][ARM_V3]['objective'] - r['arms'][name]['objective'] for r in rows]
        signed_rank, p = _wilcoxon(deltas)
        rng = np.random.default_rng(20261208)
        pairs = np.asarray(deltas)
        resamples = rng.integers(0, len(rows), size=(20_000, len(rows)))
        ci = np.quantile(pairs[resamples].mean(axis=1), (.025, .975)).tolist()
        comparisons[name] = dict(wins=sum(d < 0 for d in deltas), ties=sum(d == 0 for d in deltas),
                                 losses=sum(d > 0 for d in deltas), mean_paired_delta=mean(deltas),
                                 mean_paired_delta_ci95=ci, wilcoxon_statistic=signed_rank, wilcoxon_p=p)
    running = 0.
    for i, name in enumerate(sorted(COMPARATORS, key=lambda k: comparisons[k]['wilcoxon_p'])):
        row = comparisons[name]
        running = min(1., max(running, (len(COMPARATORS) - i) * row['wilcoxon_p']))
        row['holm_p'] = running
    return comparisons


def _timed_arm(shop, solver, budget, lower_bound):
    started = perf_counter()
    if solver in (CRC_LNS_v3, CPSAT_Warm15s, CPSAT_Ref60s):
        schedule, metrics = solver(shop, started + budget, lower_bound)
    else:
        schedule, metrics = solver(shop, started + budget)
    elapsed = perf_counter() - started
    tick = perf_counter()
    verification = verify_joint_schedule(shop.instance, schedule)
    verify_elapsed = perf_counter() - tick
    if not verification['valid']:
        raise ValueError((shop.instance.seed, solver.__name__, verification))
    return dict(**verification, **metrics, budget_s=budget, search_elapsed_s=elapsed,
                verify_elapsed_s=verify_elapsed,
                schedule={key: asdict(slot) for key, slot in sorted(schedule.items())})


def _record_gaps(row):
    bound = row['lower_bounds']['tight']
    arms = row['arms']
    cp_bound = max(arms[name]['cp_lower_bound'] for name in (REFERENCE, CPSAT_Warm15s.__name__))
    common = row['common_lower_bound'] = max(bound, cp_bound)
    for arm in arms.values():
        value = arm['objective']
        arm['certified_gap_percent'] = 100. * (value - common) / max(1, value)
        arm['composite_gap_percent'] = 100. * (value - bound) / max(1, value)
    row['negative_bound_gaps'] = sum(arm['objective'] < common for arm in arms.values())


def _benchmark(seed, width, search_budget, reference_budget):
    begun = perf_counter()
    instance = make_instance(seed, width)
    shop = Shop(instance)
    start = perf_counter()
    bounds = bounds_v3(shop)
    bounds_elapsed = perf_counter() - start
    offset = (seed - CASES_V3[0][0]) % len(EQUAL_BUDGET)
    order = EQUAL_BUDGET[offset:] + EQUAL_BUDGET[:offset] + (CPSAT_Ref60s,)
    arms = {solver.__name__: _timed_arm(shop, solver, reference_budget if solver is CPSAT_Ref60s else search_budget,
                                        bounds['tight']) for solver in order}
    row = dict(seed=seed, W=width, lower_bounds=bounds, arm_execution_order=[solver.__name__ for solver in order],
               arms=arms, bounds_elapsed_s=bounds_elapsed, wall_s=perf_counter() - begun)
    _record_gaps(row)
    return row


def _historical_optima(rows):
    by_case = {(r['seed'], r['W']): r for r in rows}
    prior = json.loads(PRIOR_OUTPUT.read_bytes())
    proofs = []
    for row in prior['instances']:
        key = row['seed'], row['W']
        exact = row['reference']
        if key not in by_case or exact['status'] != 'OPTIMAL':
            continue
        instance = make_instance(*key)
        schedule = {k: Slot(**slot) for k, slot in exact['schedule'].items()}
        audit = verify_joint_schedule(instance, schedule)
        if not audit['valid'] or audit['objective'] != exact['objective'] or exact['cp_lower_bound'] != exact['objective']:
            raise ValueError(f'Historical exact result disagrees with verifier for {key}')
        bounds = by_case[key]['lower_bounds']
        proofs.append(dict(seed=key[0], W=key[1], objective=audit['objective'], deadhead=audit['deadhead'],
                           sound=(bounds['tight'] <= audit['objective'] and
                                  bounds['coupled_multi_pool_ti_lp'] <= audit['objective'] - audit['deadhead'] and
                                  bounds['deadhead_lb_v290'] <= bounds['exact_assignment_deadhead_lb'] <= audit['deadhead'])))
    return proofs


def _summaries(rows):
    by_width = {}
    for width in WIDTHS_V3:
        panel = [row for row in rows if row['W'] == width]
        if not panel:
            continue
        prior_gap = mean(100 * (r['arms']['CRC_LNS_v290']['objective'] - r['lower_bounds']['tight_v290']) /
                         max(1, r['arms']['CRC_LNS_v290']['objective']) for r in panel)
        new_gap = mean(r['arms'][ARM_V3]['composite_gap_percent'] for r in panel)
        by_width[str(width)] = dict(
            n=len(panel), mean_lb_v290=mean(r['lower_bounds']['tight_v290'] for r in panel),
            mean_ti_lp_only=mean(r['lower_bounds']['time_indexed_lp'] for r in panel),
            mean_coupled_multi_pool_ti_lp=mean(r['lower_bounds']['coupled_multi_pool_ti_lp'] for r in panel),
            mean_exact_assignment_deadhead=mean(r['lower_bounds']['exact_assignment_deadhead_lb'] for r in panel),
            mean_composite_lb_v3=mean(r['lower_bounds']['tight'] for r in panel),
            mean_composite_gap_v290_percent=prior_gap, mean_composite_gap_v3_percent=new_gap,
            composite_gap_reduction_pp=prior_gap - new_gap,
            mean_certified_gap_v3_percent=mean(r['arms'][ARM_V3]['certified_gap_percent'] for r in panel),
            mean_objectives={name: mean(r['arms'][name]['objective'] for r in panel) for name in ARMS},
            comparisons=paired_statistics(panel),
        )
    optima = _historical_optima(rows)
    current_optima = [(r, a) for r in rows for a in (r['arms'][REFERENCE], r['arms'][CPSAT_Warm15s.__name__])
                      if a['status'] == 'OPTIMAL']
    current_cases = {(r['seed'], r['W']) for r, _ in current_optima}
    exact_sound = all(p['sound'] for p in optima) and all(
        r['lower_bounds']['tight'] <= a['objective'] and r['common_lower_bound'] == a['objective'] and
        r['lower_bounds']['exact_assignment_deadhead_lb'] <= a['deadhead'] and
        r['lower_bounds']['coupled_multi_pool_ti_lp'] <= a['objective'] - a['deadhead']
        for r, a in current_optima)
    arms = [arm for r in rows for arm in r['arms'].values()]
    summary = dict(instances=len(rows), schedules=len(arms), widths=list(WIDTHS_V3), solver_threads=1,
                   verifier_violations=sum(not a['valid'] for a in arms),
                   negative_bound_gaps=sum(r['negative_bound_gaps'] for r in rows),
                   dual_certified_instances=sum(r['lower_bounds']['dual_certified'] for r in rows),
                   search_budget_overruns=sum(a['search_elapsed_s'] > a['budget_s'] for a in arms),
                   max_budget_overrun_s=max(0., *(a['search_elapsed_s'] - a['budget_s'] for a in arms)),
                   v3_search_budget_overruns=sum(r['arms'][ARM_V3]['search_elapsed_s'] >
                                                 r['arms'][ARM_V3]['budget_s'] for r in rows),
                   max_v3_cp_repair_s=max(r['arms'][ARM_V3]['max_repair_elapsed_s'] for r in rows),
                   exact_lb_soundness=dict(
                       exact_instances=len(current_cases | {(p['seed'], p['W']) for p in optima}),
                       current_cp_sat_exact_instances=len(current_cases),
                       historical_optimal_instances=len(optima), all_bounds_sound=exact_sound,
                       historical_proofs=optima))
    return dict(summary=summary, by_W=by_width, comparisons=paired_statistics(rows))


def _write(payload):
    text = json.dumps(payload, ensure_ascii=True, allow_nan=False, indent=2) + '\n'
    OUTPUT.write_text(text, encoding='utf-8', newline='\n')


def run_all(*, workers=14, smoke=False, resume=False):
    started = perf_counter()
    cases = ((10051, 3), (10096, 25)) if smoke else CASES_V3
    search, reference = (0.65, 1.3) if smoke else (15., 60.)
    rows = {}
    protocol = dict(run_id=RUN_ID, schema=SCHEMA, smoke=smoke, arms=list(ARMS),
                    search_budget_s=search, reference_budget_s=reference, workers=workers,
                    shared_preprocessing='instance, Shop and certified objective cuts; timed separately',
                    timed_search='arm-specific warm-start, model, decode, and search',
                    baseline_scope={
                        'TS_BDY23': 'Berterottiere, Dauzere-Peres and Yugma (EJOR 2023), adapted to the joint wagon DAG and objective',
                        'HGTS_XLG23': 'Xie, Li, Gao and Gui (JMS 2023), adapted to the joint wagon DAG and objective',
                        'SPGA_JL26': 'Jia Li et al. (COR 2026), common joint decoder and one worker',
                        'CRC_LNS_v290': 'frozen search with deadline-capped continuation of the existing warm-start at W >= 8',
                        'CPSAT_Warm15s': 'single-thread circuit model with valid objective cut and timed warm-start',
                        'CPSAT_Ref60s': 'same circuit model with a 60 second reference budget',
                    },
                    statistics=dict(wilcoxon='two-sided exact conditional signed ranks, midranks, zeros omitted',
                                    holm='six comparisons adjusted separately per panel and overall',
                                    ci='95% percentile paired bootstrap of mean objective delta, 20000 resamples',
                                    ci_seed=20261208))
    if resume and not smoke and OUTPUT.exists():
        partial = json.loads(OUTPUT.read_bytes())
        if any(partial.get(k) != protocol[k] for k in ('schema', 'run_id', 'search_budget_s', 'reference_budget_s')):
            raise ValueError('Saved artifact has a different protocol')
        rows.update({(row['seed'], row['W']): row for row in partial['instances']})
    if not smoke:
        _write(dict(**protocol, complete=False, instances=list(rows.values())))
    errors = []
    with ProcessPoolExecutor(max_workers=min(workers, len(cases))) as pool:
        jobs = {pool.submit(_benchmark, seed, width, search, reference): (seed, width)
                for seed, width in cases if (seed, width) not in rows}
        for future in as_completed(jobs):
            seed, width = jobs[future]
            try:
                row = future.result()
            except Exception as error:
                print(f'W{width} seed={seed}: {error!r}', flush=True)
                errors.append(dict(seed=seed, W=width, error_type=type(error).__name__))
            else:
                rows[seed, width] = row
                print(f'{len(rows)}/{len(cases)} W{width} seed={seed} '
                      f'LB={row["lower_bounds"]["tight"]} v3={row["arms"][ARM_V3]["objective"]} '
                      f'wall={row["wall_s"]:.1f}s', flush=True)
            if not smoke:
                _write(dict(**protocol, complete=False, instances=[rows[key] for key in cases if key in rows],
                            errors=errors))
    if errors:
        raise RuntimeError(f'{len(errors)} benchmark cases failed: {errors}')
    ordered = [rows[key] for key in cases]
    tables = _summaries(ordered)
    payload = dict(**protocol, **tables, complete=True, instances=ordered, wall_s=perf_counter() - started)
    if not smoke:
        _write(payload)
    return payload


def _rerun_v3(seed, width, budget, lower_bound):
    return _timed_arm(Shop(make_instance(seed, width)), CRC_LNS_v3, budget, lower_bound)


def refresh_v3(workers):
    """Repeat the whole v3 arm after a change to its search, retaining comparator outcomes."""
    payload = json.loads(OUTPUT.read_bytes())
    cases = [(row['seed'], row['W']) for row in payload['instances']]
    if payload['schema'] != SCHEMA or cases != list(CASES_V3) or payload['search_budget_s'] != 15:
        raise ValueError('Expected the full benchmark panel before refreshing its v3 arm')
    started = perf_counter()
    protocol = payload.setdefault('v3_development_iteration', dict(
        rationale='Initial paired results informed coordinated wagon insertion and small-shop intensification.',
        inference_scope='Development comparison on reused instances. All 50 final v3 runs have fresh 15 s budgets.',
        original_v3_objectives=[row['arms'][ARM_V3]['objective'] for row in payload['instances']],
        arm_workers=workers, refreshed_seeds=[], elapsed_s=0.,
    ))
    done = set(protocol['refreshed_seeds'])
    payload['publications'] = PUBLICATIONS
    payload['complete'] = False
    _write(payload)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        pending = {pool.submit(_rerun_v3, row['seed'], row['W'], payload['search_budget_s'],
                               row['lower_bounds']['tight']): row
                   for row in reversed(payload['instances']) if row['seed'] not in done}
        for future in as_completed(pending):
            row = pending[future]
            row['arms'][ARM_V3] = future.result()
            row['arm_execution_order'].remove(ARM_V3)
            row['arm_execution_order'].append(ARM_V3)
            _record_gaps(row)
            protocol['refreshed_seeds'].append(row['seed'])
            _write(payload)
            print(f'{len(protocol["refreshed_seeds"])}/50 refreshed W{row["W"]} seed={row["seed"]} '
                  f'v3={row["arms"][ARM_V3]["objective"]}', flush=True)
    protocol['refreshed_seeds'].sort()
    protocol['elapsed_s'] += perf_counter() - started
    payload.update(_summaries(payload['instances']), complete=True)
    _write(payload)
    return payload


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, default=14)
    parser.add_argument('--smoke', action='store_true')
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--refresh-v3', action='store_true')
    args = parser.parse_args()
    if args.refresh_v3:
        payload = refresh_v3(args.workers)
    else:
        payload = run_all(workers=args.workers, smoke=args.smoke, resume=args.resume)
    print(json.dumps(payload['summary'], indent=2), flush=True)


if __name__ == '__main__':
    main()
