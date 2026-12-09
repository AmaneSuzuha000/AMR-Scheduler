"""Freeze the CRC-LNS v4 protocol and score its registered paired holdout."""
from argparse import ArgumentParser
from dataclasses import asdict
from math import isfinite
from concurrent.futures import ProcessPoolExecutor
from importlib.metadata import version
import os
import json
from pathlib import Path
from platform import python_version
from statistics import mean
import sys
from time import perf_counter

THREADS = dict(OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1', MKL_NUM_THREADS='1')
if __name__ == '__main__':
    os.environ.update(THREADS)
if __package__ in {None, ''}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.v2100_codesign_sota.crc_lns_v3 import (
    CPSAT_Warm15s, CRC_LNS_v3, HGTS_XLG23, SPGA_JL26, TS_BDY23,
)
from experiments.v2120_scientific_breakthroughs.wp4_blind_protocol import _file_record
from experiments.v2120_scientific_breakthroughs.wp4_statistics import holm, paired_signed_rank
from experiments.v2130_core_sched_ie.run_wp2_blind_v2130 import _execution_lock, _read, _seal, digest
from experiments.v2140_sota_frontier.crc_lns_v4 import CRC_LNS_v4, Shop, bounds_v4
from experiments.v260_integrated_prod_logistics.exact_joint_cpsat import Slot, make_instance, verify_joint_schedule

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FREEZE = 'p_v2140_crclns_freeze.spec'
HOLDOUT = 'p_v2140_crclns_holdout.json'
BUDGETS = {15: 10., 25: 15., 35: 25., 50: 40.}
HOLDOUT_SEEDS = tuple(range(14301, 14305))
ARMS = dict(CRC_LNS_v4=CRC_LNS_v4, CRC_LNS_v3=CRC_LNS_v3, TS_BDY23=TS_BDY23,
            HGTS_XLG23=HGTS_XLG23, SPGA_JL26=SPGA_JL26, CPSAT_Warm=CPSAT_Warm15s)
CANDIDATE = 'CRC_LNS_v4'
EXTERNAL = tuple(ARMS)[2:]
SOURCES = (
    'experiments/v2140_sota_frontier/crc_lns_v4.py',
    'experiments/v2140_sota_frontier/run_wp3_crclns_v4.py',
    'experiments/v2100_codesign_sota/crc_lns_v3.py',
    'experiments/v260_integrated_prod_logistics/exact_joint_cpsat.py',
    'experiments/v260_integrated_prod_logistics/joint_schedulers.py',
    'experiments/v270_commitment_dynamic_opt/crc_lns_solver.py',
    'experiments/v280_high_concurrency_traffic/crc_lns_v280.py',
    'experiments/v290_world_sota/crc_lns_v290.py',
    'experiments/v2120_scientific_breakthroughs/wp4_statistics.py',
    'amr_sched/unified_runtime/integrated_model.py',
    'amr_sched/baselines/spga_cor2026.py', 'pyproject.toml',
)


def freeze_artifact(smoke=False):
    cases = ([dict(seed=21401, W=8, budget_s=2.)] if smoke else
             [dict(seed=seed, W=width, budget_s=budget) for width, budget in BUDGETS.items()
              for seed in HOLDOUT_SEEDS])
    payload = dict(schema='amr.v2140.wp3.freeze.v2', mode='SMOKE' if smoke else 'HOLDOUT',
                   files={name: _file_record(ROOT / name) for name in SOURCES},
                   versions={'python': python_version(), **{name: version(name) for name in
                             ('numpy', 'scipy', 'ortools')}}, instances=cases, arms=list(ARMS),
                   run_count=len(cases) * len(ARMS), threads=THREADS, cp_sat_workers=1,
                   budget_scope='Instance/Shop setup, common certified bounds, verified FIFO incumbent, and arm search',
                   inference='Exact two-sided paired Wilcoxon with midranks and Holm within each width and overall')
    return dict(payload, freeze_sha256=digest(payload))


def _score(case, arm):
    started = perf_counter()
    deadline = started + case['budget_s']
    shop = Shop(make_instance(case['seed'], case['W']))
    fallback = shop.build('fifo')
    initial = verify_joint_schedule(shop.instance, fallback)
    first = perf_counter() - started
    if not initial['valid']:
        raise ValueError(initial)
    bounds = bounds_v4(shop)
    lower_bound = bounds['tight']
    if initial['objective'] < lower_bound:
        raise ValueError((initial, bounds))
    preprocessing = perf_counter() - started
    solver = ARMS[arm]
    if perf_counter() >= deadline:
        schedule, details = fallback, {'status': 'preprocessing_budget_exhausted'}
    elif arm in (CANDIDATE, 'CRC_LNS_v3', 'CPSAT_Warm'):
        schedule, details = solver(shop, deadline, lower_bound)
    else:
        schedule, details = solver(shop, deadline)
    elapsed = perf_counter() - started
    audit = verify_joint_schedule(shop.instance, schedule)
    if not audit['valid'] or audit['objective'] < lower_bound:
        raise ValueError((case, arm, audit, lower_bound))
    objective = min(audit['objective'], initial['objective'])
    wire = {key: asdict(slot) for key, slot in schedule.items()}
    details = json.loads(json.dumps(details))
    return dict(case, arm=arm, feasible=True, objective=objective, violations=len(audit['errors']),
                time_to_first_feasible_s=first, search_elapsed_s=elapsed, preprocessing_s=preprocessing,
                lower_bound=lower_bound, gap_pct=100 * (objective - lower_bound) / lower_bound,
                budget_overrun_s=max(0., elapsed - case['budget_s']), solver_details=details,
                arm_returned_objective=audit['objective'], lp_dual_certified=bounds['dual_certified'], schedule=wire)


def summaries(rows):
    paired = {}
    for row in rows:
        paired.setdefault((row['W'], row['seed']), {})[row['arm']] = row
    panels = {}
    for width in (None, *sorted({key[0] for key in paired})):
        group = {key: data for key, data in paired.items() if width is None or width == key[0]}
        claims = []
        for reference in tuple(ARMS)[1:]:
            pairs = [(f'{w}/{seed}', data[reference]['objective'], data[CANDIDATE]['objective'])
                     for (w, seed), data in sorted(group.items())
                     if data[reference]['feasible'] and data[CANDIDATE]['feasible']]
            claim = dict(reference=reference, expected_pairs=len(group),
                         mean_improvement_pct=mean(100 * (ref - cand) / ref for _, ref, cand in pairs)
                         if pairs else None)
            if pairs:
                claim.update(paired_signed_rank(pairs))
            claims.append(claim)
        holm([claim for claim in claims if 'exact_p' in claim])
        panels['overall' if width is None else str(width)] = claims
    w50 = [row for row in rows if row['W'] == 50 and row['arm'] == CANDIDATE]
    external = {}
    for panel in ('50', 'overall'):
        claims = {claim['reference']: claim for claim in panels.get(panel, [])}
        external[panel] = {}
        for ref in EXTERNAL:
            claim = claims.get(ref, {})
            value = claim.get('mean_improvement_pct')
            external[panel][ref] = dict(mean_improvement_pct=value,
                                        passed=value is not None and value >= 3.0
                                        and claim['n_pairs'] == claim['expected_pairs'])
    return dict(comparisons=panels, gates=dict(
        w50_feasibility_100pct=len(w50) == len(HOLDOUT_SEEDS) and all(r['feasible'] for r in w50),
        external_baseline_ge_3pct=external))


def holdout_artifact(freeze, rows):
    return dict(schema='amr.v2140.wp3.holdout.v2', mode=freeze['mode'],
                freeze_sha256=freeze['freeze_sha256'], execution_count=len(rows), rows=rows, **summaries(rows))


def verify_holdout(directory, *, smoke):
    freeze = _read(directory / FREEZE)
    if freeze != freeze_artifact(smoke):
        raise ValueError('WP3 frozen source or registration mismatch')
    artifact = _read(directory / HOLDOUT)
    rows = artifact['rows']
    cursor = 0
    if len(rows) != freeze['run_count']:
        raise ValueError('WP3 assignment count mismatch')
    for case in freeze['instances']:
        shop = Shop(make_instance(case['seed'], case['W']))
        fifo = verify_joint_schedule(shop.instance, shop.build('fifo'))
        bounds = bounds_v4(shop)
        lb = bounds['tight']
        for arm in ARMS:
            row = rows[cursor]
            cursor += 1
            try:
                schedule = {key: Slot(**value) for key, value in row['schedule'].items()}
                audit = verify_joint_schedule(shop.instance, schedule)
                objective = min(fifo['objective'], audit['objective']) if audit['valid'] else None
                first, pre, elapsed, overrun = (row[key] for key in (
                    'time_to_first_feasible_s', 'preprocessing_s', 'search_elapsed_s', 'budget_overrun_s'))
                expected = dict(case, arm=arm, feasible=True, violations=0, objective=objective,
                                arm_returned_objective=audit['objective'], lower_bound=lb,
                                lp_dual_certified=bounds['dual_certified'],
                                gap_pct=100 * (objective - lb) / lb if objective is not None else None)
                if (not audit['valid'] or objective < lb
                        or any(row[key] != val or type(row[key]) is not type(val) for key, val in expected.items())
                        or not all(type(v) in (float, int) and isfinite(v) for v in (first, pre, elapsed, overrun))
                        or not 0 < first <= pre <= elapsed or overrun != max(0., elapsed - case['budget_s'])):
                    raise ValueError('Inconsistent WP3 schedule, bound, or timings')
            except (AttributeError, KeyError, TypeError, ValueError) as exc:
                raise ValueError(f'Invalid WP3 evidence for {case} / {arm}: {exc}') from exc
    payload = holdout_artifact(freeze, rows)
    if artifact != dict(payload, content_sha256=digest(payload)):
        raise ValueError('WP3 statistical summary or content SHA-256 mismatch')
    return freeze, artifact


def _execute(directory, freeze, workers):
    cases = [case for case in freeze['instances'] for _ in ARMS]
    arms = list(ARMS) * len(freeze['instances'])
    with _execution_lock(directory):
        if (directory / HOLDOUT).exists():
            raise ValueError('Holdout evidence already exists')
        with ProcessPoolExecutor(max_workers=min(workers, len(cases))) as pool:
            rows = list(pool.map(_score, cases, arms))
        if freeze != freeze_artifact(freeze['mode'] == 'SMOKE') or freeze != _read(directory / FREEZE):
            raise ValueError('Frozen holdout inputs changed during execution')
        payload = holdout_artifact(freeze, rows)
        return _seal(directory / HOLDOUT, dict(payload, content_sha256=digest(payload)))


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for flag in ('--freeze', '--run-holdout', '--smoke'):
        group.add_argument(flag, action='store_true')
    parser.add_argument('--workers', type=int, choices=(8,), default=8)
    parser.add_argument('--out-dir', type=Path)
    args = parser.parse_args(argv)
    directory = args.out_dir.resolve() if args.out_dir else HERE
    if args.smoke and (args.out_dir is None or directory == ROOT or ROOT in directory.parents):
        parser.error('--smoke requires --out-dir outside the repository')
    if not args.smoke and directory != HERE:
        parser.error('Production custody stages use the release experiment directory')
    os.environ.update(THREADS)
    freeze = freeze_artifact(args.smoke)
    if args.freeze or args.smoke:
        _seal(directory / FREEZE, freeze)
    if args.freeze:
        print(freeze['freeze_sha256'], freeze['run_count'])
        return
    if _read(directory / FREEZE) != freeze:
        raise ValueError('Holdout freeze differs from registered inputs')
    artifact = _execute(directory, freeze, args.workers if not args.smoke else 2)
    print(artifact['content_sha256'], artifact['execution_count'])


if __name__ == '__main__':
    main()
