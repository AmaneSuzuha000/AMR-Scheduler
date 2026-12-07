"""W2: Exact-Certified CRC-LNS v2.9.0 scaling benchmark (W in {3,4,5,6,8,10,12,15}, 40 instances)."""
from __future__ import annotations

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from shutil import rmtree
from statistics import mean
from time import perf_counter

from experiments.v260_integrated_prod_logistics.exact_joint_cpsat import make_instance
from experiments.v270_commitment_dynamic_opt.crc_lns_solver import Shop
from experiments.v280_high_concurrency_traffic.crc_lns_v280 import benchmark_matched_trace
from experiments.v280_high_concurrency_traffic.mission_b_runtime import digest, dump
from experiments.v290_world_sota.crc_lns_v290 import (
    ARM_V280, ARM_V290, ARMS_V290, CASES_V290, WIDTHS_V290, run_instance_v290,
)

HERE = Path(__file__).parent
RUN_ID = 'v290_world_sota'
OUT_NAME = 'w2_crc_lns_v290.json'


def _worker(case: dict) -> dict:
    row = run_instance_v290(case)
    # Include matched-trace like-for-like incremental parity audit on every instance
    mt_shop = Shop(make_instance(case['seed'], case['W']))
    row['matched_trace'] = benchmark_matched_trace(mt_shop, case['seed'])
    return row


def build_cases(smoke: bool = False) -> list[dict]:
    if smoke:
        return [
            dict(seed=10051, W=3, cell='W3', search_s=1.0, reference_s=2.0),
            dict(seed=10076, W=10, cell='W10', search_s=2.0, reference_s=4.0),
        ]
    return [dict(seed=seed, W=width, cell=f'W{width}', search_s=15.0, reference_s=60.0)
            for seed, width in CASES_V290]


def run_all(smoke: bool = False, workers: int = 16) -> dict:
    t0 = perf_counter()
    cases = build_cases(smoke=smoke)
    ckpt_dir = HERE / '.checkpoints' / ('w2_smoke' if smoke else 'w2_full')
    keys = [digest(c) for c in cases]
    rows: dict[str, dict] = {}
    errors = []
    with ProcessPoolExecutor(max_workers=min(workers, len(cases))) as pool:
        pending = {}
        for key, case in zip(keys, cases):
            p = ckpt_dir / case['cell'] / f'{key}.json'
            if p.exists():
                import json
                data = json.loads(p.read_bytes())
                if data.get('case') == case:
                    rows[key] = data['row']
                    continue
            pending[pool.submit(_worker, case)] = (key, p, case)
        for fut in as_completed(pending):
            key, p, case = pending[fut]
            try:
                r = fut.result()
            except Exception as exc:
                errors.append((case, exc))
                print(f'W2 FAILED {case}: {exc!r}', flush=True)
                continue
            dump(p, dict(case=case, row=r))
            rows[key] = r
            print(
                f'{len(rows):2d}/{len(cases)} {case["cell"]:3s} s={case["seed"]} '
                f'LB {r["lower_bounds"]["tight_v280"]:5d}->{r["common_lower_bound"]:5d} '
                f'Ref={r["reference"]["objective"]:5d} v280={r["arms"][ARM_V280]["objective"]:5d} '
                f'v290={r["arms"][ARM_V290]["objective"]:5d} '
                f'd280={r["v290_vs_v280_delta"]:+5d} gap={r["arms"][ARM_V290]["certified_gap_percent"]:4.1f}% '
                f'neg={r["negative_bound_gaps"]} ({r["wall_s"]:.1f}s)',
                flush=True,
            )
    if errors:
        raise RuntimeError(f'{len(errors)} W2 cases failed: {errors[0]}') from errors[0][1]

    ordered = [rows[k] for k in keys]
    by_w = {}
    for w in WIDTHS_V290:
        panel = [r for r in ordered if r['W'] == w]
        if not panel:
            continue
        ref_objs = [r['reference']['objective'] for r in panel]
        v280_objs = [r['arms'][ARM_V280]['objective'] for r in panel]
        v290_objs = [r['arms'][ARM_V290]['objective'] for r in panel]
        lb_v280 = [r['lower_bounds']['tight_v280'] for r in panel]
        lb_v290 = [r['lower_bounds']['tight'] for r in panel]
        lb_common = [r['common_lower_bound'] for r in panel]
        by_w[str(w)] = dict(
            n=len(panel),
            mean_ref_60s=mean(ref_objs),
            mean_v280_15s=mean(v280_objs),
            mean_v290_15s=mean(v290_objs),
            mean_delta_v290_vs_v280=mean(r['v290_vs_v280_delta'] for r in panel),
            mean_delta_v290_vs_ref=mean(r['v290_vs_ref_delta'] for r in panel),
            v290_wins_vs_v280=sum(r['v290_vs_v280_delta'] < 0 for r in panel),
            v290_ties_vs_v280=sum(r['v290_vs_v280_delta'] == 0 for r in panel),
            v290_losses_vs_v280=sum(r['v290_vs_v280_delta'] > 0 for r in panel),
            v290_wins_vs_ref=sum(r['v290_vs_ref_delta'] < 0 for r in panel),
            v290_ties_vs_ref=sum(r['v290_vs_ref_delta'] == 0 for r in panel),
            v290_losses_vs_ref=sum(r['v290_vs_ref_delta'] > 0 for r in panel),
            mean_lb_v280=mean(lb_v280),
            mean_lb_v290=mean(lb_v290),
            mean_common_lb=mean(lb_common),
            lb_gain_pct=100.0 * (mean(lb_v290) - mean(lb_v280)) / max(1.0, mean(lb_v280)),
            mean_gap_v280_with_v280_lb=mean(100.0 * (r['arms'][ARM_V280]['objective'] - max(r['reference']['cp_lower_bound'], r['lower_bounds']['tight_v280'])) / max(1, r['arms'][ARM_V280]['objective']) for r in panel),
            mean_gap_v290_pct=mean(r['arms'][ARM_V290]['certified_gap_percent'] for r in panel),
            mean_gap_ref_pct=mean(r['reference']['certified_gap_percent'] for r in panel),
            bay_swaps_total=sum(r['arms'][ARM_V290]['bay_swaps_accepted'] for r in panel),
            agv_swaps_total=sum(r['arms'][ARM_V290]['agv_swaps_accepted'] for r in panel),
            ref_optimal_count=sum(r['reference']['status'] == 'OPTIMAL' for r in panel),
        )

    optimal_rows = [r for r in ordered if r['reference']['status'] == 'OPTIMAL']
    exact_lb_soundness = dict(
        optimal_instances=len(optimal_rows),
        all_ti_lp_le_exact_opt=all(r['lower_bounds']['tight'] <= r['reference']['objective'] for r in optimal_rows),
        max_ti_lp_minus_opt=max((r['lower_bounds']['tight'] - r['reference']['objective'] for r in optimal_rows), default=0),
    )
    mt_summary = dict(
        total_moves=sum(r['matched_trace']['moves_evaluated'] for r in ordered),
        parity_mismatches=sum(r['matched_trace']['parity_mismatches'] for r in ordered),
        mean_ratio=mean(r['matched_trace']['matched_mean_ratio'] for r in ordered),
        p99_ratio=mean(r['matched_trace']['matched_p99_ratio'] for r in ordered),
        total_with_setup_ratio=mean(r['matched_trace']['matched_total_with_setup_ratio'] for r in ordered),
    )
    large_rows = [r for r in ordered if r['W'] >= 8]
    summary = dict(
        instances=len(ordered),
        widths=list(WIDTHS_V290),
        solver_threads=1,
        search_budget_s=ordered[0]['search_budget_s'],
        reference_budget_s=ordered[0]['reference_budget_s'],
        verifier_violations=sum(not a['valid'] for r in ordered for a in (r['reference'], *r['arms'].values())),
        negative_bound_gaps=sum(r['negative_bound_gaps'] for r in ordered),
        exact_lb_soundness=exact_lb_soundness,
        overall_v290_wins_vs_v280=sum(r['v290_vs_v280_delta'] < 0 for r in ordered),
        overall_v290_ties_vs_v280=sum(r['v290_vs_v280_delta'] == 0 for r in ordered),
        overall_v290_losses_vs_v280=sum(r['v290_vs_v280_delta'] > 0 for r in ordered),
        overall_v290_wins_vs_ref=sum(r['v290_vs_ref_delta'] < 0 for r in ordered),
        overall_v290_ties_vs_ref=sum(r['v290_vs_ref_delta'] == 0 for r in ordered),
        overall_v290_losses_vs_ref=sum(r['v290_vs_ref_delta'] > 0 for r in ordered),
        large_W8_15_mean_delta_vs_v280=mean(r['v290_vs_v280_delta'] for r in large_rows) if large_rows else 0.0,
        large_W8_15_mean_delta_vs_ref=mean(r['v290_vs_ref_delta'] for r in large_rows) if large_rows else 0.0,
        matched_trace_summary=mt_summary,
        wall_s=perf_counter() - t0,
    )
    payload = dict(
        run_id=RUN_ID,
        schema='amr.v290.w2_crc_lns.v1',
        smoke=smoke,
        arms=list(ARMS_V290),
        summary=summary,
        by_W=by_w,
        instances=ordered,
    )
    if not smoke:
        dump(HERE / OUT_NAME, payload)
        if ckpt_dir.exists():
            rmtree(ckpt_dir)
    return payload


def main() -> None:
    ap = ArgumentParser()
    ap.add_argument('--smoke', action='store_true')
    ap.add_argument('--workers', type=int, default=16)
    args = ap.parse_args()
    out = run_all(smoke=args.smoke, workers=args.workers)
    s = out['summary']
    print(f'\n=== W2 CRC-LNS v2.9.0 COMPLETE ({s["wall_s"]:.1f}s) ===')
    print(f'Verifier violations: {s["verifier_violations"]} | Negative bound gaps: {s["negative_bound_gaps"]}')
    print(f'Exact LB soundness (W optimal): {s["exact_lb_soundness"]}')
    print(f'v290 vs v280 (W/T/L): {s["overall_v290_wins_vs_v280"]}/{s["overall_v290_ties_vs_v280"]}/{s["overall_v290_losses_vs_v280"]}')
    print(f'v290 vs Ref60s (W/T/L): {s["overall_v290_wins_vs_ref"]}/{s["overall_v290_ties_vs_ref"]}/{s["overall_v290_losses_vs_ref"]}')
    print(f'Matched-trace parity: mismatches={s["matched_trace_summary"]["parity_mismatches"]}, mean_ratio={s["matched_trace_summary"]["mean_ratio"]:.3f}x')
    for w, row in out['by_W'].items():
        print(
            f'  W={int(w):2d}: LB {row["mean_lb_v280"]:6.1f}->{row["mean_lb_v290"]:6.1f} (+{row["lb_gain_pct"]:5.1f}%) | '
            f'Ref={row["mean_ref_60s"]:7.1f} v280={row["mean_v280_15s"]:7.1f} v290={row["mean_v290_15s"]:7.1f} '
            f'(d280={row["mean_delta_v290_vs_v280"]:+6.1f}, gap={row["mean_gap_v290_pct"]:4.1f}%)'
        )


if __name__ == '__main__':
    main()
