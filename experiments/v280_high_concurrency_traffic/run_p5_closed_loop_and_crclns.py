"""Run paired natural-activation development cases and the exact joint-shop scaling study."""
from argparse import ArgumentParser
from itertools import product
from pathlib import Path
from shutil import rmtree
from statistics import mean

from .crc_lns_v280 import ARMS, CASES, WIDTHS, run_instance
from .mission_b_runtime import (ACTIVATION, DYNAMIC, HERE, RUN_ID, cell_means, digest, dump,
                                paired_hashes, production, run_cases, safe, source_hashes)
from .saturated_traffic_benchmark import SEEDS

DEV_ARMS = ('HJ_CoOpt_v260', 'T4_meso_cpsipp', 'T5_NoPreempt', 'T5_NoPDG', 'T5_NoPacing', 'T5_closed_loop')


def worker(case):
    return run_instance(case) if case['kind'] == 'exact' else production(case)


def cases(smoke=False):
    runtime = [dict(kind='dynamic', seed=seed, arm=arm, cell=cell)
               for seed, arm, cell in product(SEEDS[:1] if smoke else SEEDS, DEV_ARMS, DYNAMIC)]
    exact = [dict(kind='exact', seed=seed, W=width, cell=f'W{width}') for seed, width in CASES[:1] if smoke]
    if smoke:
        runtime = [dict(c, horizon_s=4500) for c in runtime if c['arm'] in ('HJ_CoOpt_v260', 'T5_closed_loop')]
        exact = [dict(c, search_s=1.0, reference_s=2.) for c in exact]
    else:
        exact = [dict(kind='exact', seed=seed, W=width, cell=f'W{width}') for seed, width in CASES]
    return [*runtime, *exact]


def finalize(rows, smoke=False):
    runtime = [r for r in rows if 'arm' in r]
    exact = [r for r in rows if 'W' in r]
    exposure = {cell: {arm: {field: sum(r[field] for r in runtime if r['cell'] == cell and r['arm'] == arm)
                             for field in ACTIVATION} for arm in DEV_ARMS if any(r['arm'] == arm for r in runtime)}
                for cell in DYNAMIC}
    by_w = {w: dict(n=len(panel), seq_diff_mean_ratio=mean(r['replay_over_incremental_mean'] for r in panel),
                    seq_diff_p99_ratio=mean(r['replay_over_incremental_p99'] for r in panel),
                    mean_critical_chain=mean(r['lower_bounds']['critical_chain'] for r in panel),
                    mean_tight_cut=mean(r['lower_bounds']['tight'] for r in panel),
                    mean_objective={arm: mean(r['arms'][arm]['objective'] for r in panel) for arm in ARMS})
            for w in WIDTHS if (panel := [r for r in exact if r['W'] == w])}
    activation = {field: sum(exposure[cell]['T5_closed_loop'][field] for cell in DYNAMIC) for field in ACTIVATION}
    matched_summary = dict(
        total_moves=sum(r['matched_trace']['moves_evaluated'] for r in exact),
        total_feasible_moves=sum(r['matched_trace']['feasible_moves'] for r in exact),
        total_infeasible_moves=sum(r['matched_trace']['infeasible_moves'] for r in exact),
        parity_mismatches=sum(r['matched_trace']['parity_mismatches'] for r in exact),
        mean_ratio=mean(r['replay_over_incremental_mean'] for r in exact),
        p99_ratio=mean(r['replay_over_incremental_p99'] for r in exact),
        mean_total_with_setup_ratio=mean(r['matched_trace']['matched_total_with_setup_ratio'] for r in exact),
        independent_search_mean_ratio=mean(r['independent_search_replay_over_incremental_mean'] for r in exact),
        independent_search_p99_ratio=mean(r['independent_search_replay_over_incremental_p99'] for r in exact),
    )
    return dict(run_id=RUN_ID, workers=16, smoke=smoke, scoring='intention_to_treat_all_assigned_runs',
                runs=runtime, cell_means=cell_means(runtime), paired_hashes=paired_hashes(runtime),
                natural_activation_exposure=exposure, closed_loop_activation_totals=activation,
                natural_activation_gate=all(activation[field] > 0 for field in ACTIVATION),
                safety_failures=[(r['cell'], r['seed'], r['arm']) for r in runtime if not safe(r)],
                crc_lns=dict(instances=exact, by_W=by_w, solver_threads=1,
                             search_budget_s=exact[0]['search_budget_s'], reference_budget_s=exact[0]['reference_budget_s'],
                             verifier_violations=sum(not a['valid'] for r in exact for a in (r['reference'], *r['arms'].values())),
                             negative_bound_gaps=sum(r['negative_bound_gaps'] for r in exact),
                             matched_trace_summary=matched_summary,
                             seq_diff_replay_over_incremental_mean=mean(r['replay_over_incremental_mean'] for r in exact),
                             seq_diff_replay_over_incremental_p99=mean(r['replay_over_incremental_p99'] for r in exact)))


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument('--smoke', action='store_true')
    p.add_argument('--out-dir', type=Path, default=HERE)
    args = p.parse_args()
    checkpoint = args.out_dir / '.p5_checkpoints'
    rows = run_cases(worker, cases(args.smoke), checkpoint, digest(source_hashes()))
    data = finalize(rows, args.smoke)
    dump(args.out_dir / 'p5_closed_loop_and_crclns.json', data)
    rmtree(checkpoint)
    print(f'P5 {len(data["runs"])} development runs, {len(data["crc_lns"]["instances"])} exact instances', flush=True)
    print(f'P5 natural activation {data["closed_loop_activation_totals"]}', flush=True)


if __name__ == '__main__':
    main()
