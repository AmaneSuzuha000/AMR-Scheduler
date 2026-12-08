from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
from time import perf_counter

from .run_w2_crc_lns_v3 import ARMS, _benchmark, _summaries

WIDTHS = (8, 10, 12, 15, 20, 25)
CASES = tuple((10201 + 2 * i + j, width) for i, width in enumerate(WIDTHS) for j in range(2))
HERE = Path(__file__).parent
OUTPUT = HERE / 'w2_crc_lns_v3_holdout.json'
SEARCH_BUDGET_S = 15.0
REFERENCE_BUDGET_S = 60.0


def run(workers, output=OUTPUT):
    started = perf_counter()
    solver_sha256 = hashlib.sha256((HERE / 'crc_lns_v3.py').read_bytes()).hexdigest()
    with ProcessPoolExecutor(max_workers=min(workers, len(CASES))) as pool:
        futures = [pool.submit(_benchmark, seed, width, SEARCH_BUDGET_S, REFERENCE_BUDGET_S)
                   for seed, width in CASES]
        rows = []
        for job in futures:
            row = job.result()
            rows.append(row)
            print(f"{len(rows)}/{len(CASES)} seed={row['seed']} W={row['W']} wall={row['wall_s']:.2f}s", flush=True)
    if hashlib.sha256((HERE / 'crc_lns_v3.py').read_bytes()).hexdigest() != solver_sha256:
        raise RuntimeError('Solver source changed during holdout evaluation')
    tables = _summaries(rows)
    summary = tables['summary']
    summary['widths'] = list(WIDTHS)
    if (summary['dual_certified_instances'] != len(CASES) or summary['verifier_violations']
            or summary['negative_bound_gaps'] or not summary['exact_lb_soundness']['all_bounds_sound']):
        raise RuntimeError(f'Holdout failed certification: {summary}')
    payload = dict(schema='amr.v2100.w2_crc_lns.v3.holdout', complete=True, instances=rows,
                   solver_sha256=solver_sha256, arms=list(ARMS), workers=min(workers, len(CASES)),
                   search_budget_s=SEARCH_BUDGET_S, reference_budget_s=REFERENCE_BUDGET_S,
                   protocol='Frozen V3 evaluation on unseen instances. Two-sided paired Wilcoxon with midranks, '
                            'zeros omitted, and six-comparison Holm adjustment per panel and overall.',
                   wall_s=perf_counter() - started, **tables)
    temporary = output.with_suffix('.tmp')
    temporary.write_text(json.dumps(payload, allow_nan=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    temporary.replace(output)
    return payload


def main():
    parser = ArgumentParser(description='Evaluate the frozen CRC-LNS v3 on the unseen holdout.')
    parser.add_argument('--workers', type=int, default=12)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error('--workers must be positive')
    if OUTPUT.exists():
        parser.error(f'Holdout artifact already exists at {OUTPUT}')
    print(json.dumps(run(args.workers)['summary'], indent=2))


if __name__ == '__main__':
    main()
