"""Stage G1b Out-of-Sample Predictive Alignment Gate: Multi-Step F_shop vs Single-Epoch F_dag.

Evaluates BOTH the Stage F single-epoch proxy (F_dag) and the Stage G multi-step
causal shop evaluator (UnifiedShopModel -> F_shop) on the EXACT SAME independently
generated candidate interventions across BRAND-NEW unseen dev trajectories
(seeds 14101..14502, disjoint from Stage F's 13101..13501), using A/A-verified
paired full-tape counterfactual replays.

Reports Kendall tau_b, Spearman rho, sign-agreement rate, harm rate among
predicted improvements, mean/median realized gain, worst-decile harm, and
trajectory-cluster bootstrap 95% CIs side-by-side for F_dag vs F_shop.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import perf_counter
from types import MappingProxyType

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.diagnose_surrogate_alignment import (  # noqa: E402
    ENDPOINT,
    METRICS,
    ORIGINAL_GATE,
    aa_verification,
    balanced_sample,
    candidate_populations,
    digest,
    dispatch_context,
    freeze,
    make_session,
    replay,
    StopTrajectory,
)
from amr_sched.algorithms.unified_shop_model import (  # noqa: E402
    DecisionVector,
    UnifiedShopModel,
    extract_causal_shop_snapshot,
)
from amr_sched.unified_runtime import rf_mars_engine as engine_module  # noqa: E402


# Brand-new independent dev trajectories (disjoint from Stage F's 13101..13501).
G1B_TRAJECTORIES = (
    ('R1_19', 14101), ('R1_19', 14102),
    ('R5_Cal_20_Tight', 14301),
    ('S3_HeavyReworkSurge_Tight', 14401),
    ('S4_TightStock_Supply', 14501),
    ('R1_12', 14101), ('R1_12', 14102),
    ('S3_12', 14401),
)


def _scalar_shop_score(ev) -> float:
    """Smooth monotone scalar proxy derived from F_shop tiers for rank correlation."""
    return (
        10000.0 * float(ev.turnaround_violations)
        + 5.0 * float(ev.turnaround_excess)
        + 2.0 * float(ev.tardiness)
        + 0.5 * float(ev.total_flow)
        + 0.1 * float(ev.makespan)
        + 0.05 * float(ev.deadhead)
    )


def _eval_pairs_on_shop_model(model: UnifiedShopModel, pairs: list[tuple[int, int]]) -> tuple[float, tuple[int, float, float, float, float], float, float]:
    """Evaluate a candidate (agent_id, job_id) sequence on UnifiedShopModel."""
    init = model.initial_decision
    assign = {int(jid): int(aid) for aid, jid in pairs}
    order = tuple(int(jid) for _, jid in pairs)
    dec = DecisionVector(
        transport_assignments=MappingProxyType(assign),
        transport_order=order,
        bay_assignments=init.bay_assignments,
        bay_queues=init.bay_queues,
    )
    ev = model.evaluate_decision(dec)
    if not ev.feasible:
        return float('nan'), ev.lex_objective, float('nan'), float('nan')
    return _scalar_shop_score(ev), ev.lex_objective, float(ev.tardiness), float(ev.makespan)


def scan_trajectory_dual_proxy(task):
    """Scan one trajectory and score every candidate move with BOTH F_dag AND F_shop."""
    stratum, seed = task
    session, tape = make_session(stratum, seed)
    rows = []
    epoch = 0

    def gate(engine, incumbent, candidate, **kwargs):
        nonlocal epoch
        epoch += 1
        receipt = ORIGINAL_GATE(engine, incumbent, candidate, **kwargs)
        if 600 <= engine.now <= 6600 and len(incumbent) >= 2:
            candidates = candidate_populations(engine, incumbent, candidate, kwargs, receipt, epoch)
            if candidates:
                snap = extract_causal_shop_snapshot(engine)
                model = UnifiedShopModel(snap)
                inc_score, inc_lex, inc_tard, inc_span = _eval_pairs_on_shop_model(model, incumbent)
                for row in candidates:
                    c_score, c_lex, c_tard, c_span = _eval_pairs_on_shop_model(model, row['candidate_pairs'])
                    row.update(
                        stratum=stratum,
                        seed=seed,
                        f_shop_inc=inc_score if math.isfinite(inc_score) else None,
                        f_shop_cand=c_score if math.isfinite(c_score) else None,
                        delta_f_shop=(c_score - inc_score) if (math.isfinite(inc_score) and math.isfinite(c_score)) else None,
                        delta_f_shop_tard=(c_tard - inc_tard) if (math.isfinite(inc_tard) and math.isfinite(c_tard)) else None,
                        delta_f_shop_span=(c_span - inc_span) if (math.isfinite(inc_span) and math.isfinite(c_span)) else None,
                        f_shop_lex_improved=bool(c_lex < inc_lex),
                        f_shop_lex_worsened=bool(c_lex > inc_lex),
                    )
                rows.extend(candidates)
        return receipt

    engine_module.validate_and_commit_fast_tx = gate
    try:
        session.run(6600)
    finally:
        engine_module.validate_and_commit_fast_tx = ORIGINAL_GATE
    return dict(stratum=stratum, seed=seed, rows=rows, tape_sha256=digest(tape))


def replay_selected_trajectory(task):
    """Replay selected counterfactual interventions for one trajectory."""
    stratum, seed, selected = task
    by_epoch = defaultdict(list)
    for item in selected:
        by_epoch[item['epoch']].append(item)
    target_epochs = set(by_epoch)
    max_epoch = max(target_epochs)
    session, _ = make_session(stratum, seed)
    results = []
    epoch = 0

    def gate(engine, incumbent, candidate, **kwargs):
        nonlocal epoch
        epoch += 1
        if epoch in by_epoch:
            frozen, context = freeze(session, dispatch_context())
            engine_module.validate_and_commit_fast_tx = ORIGINAL_GATE
            try:
                base_out = replay(frozen, context, incumbent)
                for item in by_epoch[epoch]:
                    cand_out = replay(frozen, context, [tuple(p) for p in item['candidate_pairs']])
                    deltas = {m: cand_out['metrics'][m] - base_out['metrics'][m] for m in METRICS}
                    out = dict(item)
                    out['incumbent_outcome'] = base_out['metrics']
                    out['candidate_outcome'] = cand_out['metrics']
                    out['outcome_deltas'] = deltas
                    out['constraint_status'] = cand_out['constraint_status']
                    results.append(out)
            finally:
                engine_module.validate_and_commit_fast_tx = gate
            if epoch >= max_epoch:
                raise StopTrajectory
        return ORIGINAL_GATE(engine, incumbent, candidate, **kwargs)

    engine_module.validate_and_commit_fast_tx = gate
    try:
        session.run(6600)
    except StopTrajectory:
        pass
    finally:
        engine_module.validate_and_commit_fast_tx = ORIGINAL_GATE
    return results


def _kendall_tau_b(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 3:
        return None
    c = d = tx = ty = 0
    for i in range(n):
        for j in range(i + 1, n):
            dx = xs[i] - xs[j]
            dy = ys[i] - ys[j]
            if abs(dx) <= 1e-12 and abs(dy) <= 1e-12:
                continue
            if abs(dx) <= 1e-12:
                tx += 1
            elif abs(dy) <= 1e-12:
                ty += 1
            elif (dx > 0 and dy > 0) or (dx < 0 and dy < 0):
                c += 1
            else:
                d += 1
    denom = math.sqrt((c + d + tx) * (c + d + ty))
    return (c - d) / denom if denom > 0 else None


def _ranks(vals: list[float]) -> list[float]:
    idx = sorted(range(len(vals)), key=lambda i: vals[i])
    ranks = [0.0] * len(vals)
    i = 0
    while i < len(idx):
        j = i
        while j + 1 < len(idx) and abs(vals[idx[j + 1]] - vals[idx[i]]) <= 1e-12:
            j += 1
        r = 0.5 * (i + j) + 1.0
        for k in range(i, j + 1):
            ranks[idx[k]] = r
        i = j + 1
    return ranks


def _spearman_rho(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3:
        return None
    rx, ry = _ranks(xs), _ranks(ys)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    dx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    dy = math.sqrt(sum((b - my) ** 2 for b in ry))
    return num / (dx * dy) if dx > 0 and dy > 0 else None


def _proxy_stats(rows: list[dict], proxy_key: str, outcome_key: str, *, eps: float = -1e-6) -> dict:
    valid = [r for r in rows if r.get(proxy_key) is not None and math.isfinite(float(r[proxy_key]))]
    xs = [float(r[proxy_key]) for r in valid]
    ys = [float(r['outcome_deltas'][outcome_key]) for r in valid]
    pred_imp = [r for r in valid if float(r[proxy_key]) < eps]
    imp_ys = [float(r['outcome_deltas'][outcome_key]) for r in pred_imp]
    sign_agree = (sum(1 for y in imp_ys if y < -1e-6) / len(imp_ys)) if imp_ys else None
    harm_rate = (sum(1 for y in imp_ys if y > 1e-6) / len(imp_ys)) if imp_ys else None
    mean_gain = (sum(imp_ys) / len(imp_ys)) if imp_ys else None
    worst_decile = sorted(imp_ys)[max(0, int(0.9 * len(imp_ys)) - 1)] if imp_ys else None

    # Trajectory-cluster bootstrap 95% CI (500 resamples).
    clusters = defaultdict(list)
    for r in valid:
        clusters[(r['stratum'], r['seed'])].append(r)
    ckeys = sorted(clusters)
    rng = random.Random(f'boot/{proxy_key}/{outcome_key}')
    tau_samples, harm_samples = [], []
    if len(ckeys) >= 3:
        for _ in range(500):
            sample = []
            for _ in range(len(ckeys)):
                sample.extend(clusters[rng.choice(ckeys)])
            t_val = _kendall_tau_b([float(r[proxy_key]) for r in sample],
                                   [float(r['outcome_deltas'][outcome_key]) for r in sample])
            if t_val is not None:
                tau_samples.append(t_val)
            p_imp = [float(r['outcome_deltas'][outcome_key]) for r in sample if float(r[proxy_key]) < eps]
            if p_imp:
                harm_samples.append(sum(1 for y in p_imp if y > 1e-6) / len(p_imp))
    tau_samples.sort()
    harm_samples.sort()
    tau_ci = [tau_samples[int(0.025 * len(tau_samples))], tau_samples[int(0.975 * len(tau_samples))]] if len(tau_samples) >= 20 else None
    harm_ci = [harm_samples[int(0.025 * len(harm_samples))], harm_samples[int(0.975 * len(harm_samples))]] if len(harm_samples) >= 20 else None

    return {
        'n': len(valid),
        'n_pred_improving': len(pred_imp),
        'kendall_tau_b': _kendall_tau_b(xs, ys),
        'kendall_tau_b_ci95': tau_ci,
        'spearman_rho': _spearman_rho(xs, ys),
        'sign_agreement_rate': sign_agree,
        'harm_rate': harm_rate,
        'harm_rate_ci95': harm_ci,
        'mean_delta_on_pred_improving': mean_gain,
        'p90_worst_delta_on_pred_improving': worst_decile,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--max-interventions', type=int, default=72)
    parser.add_argument('--workers', type=int, default=6)
    parser.add_argument('--out-json', type=Path, default=ROOT / 'docs/research/stage_g1b_multistep_alignment.json')
    args = parser.parse_args(argv)

    t0 = perf_counter()
    aa = aa_verification()
    with ProcessPoolExecutor(max_workers=max(1, min(args.workers, len(G1B_TRAJECTORIES)))) as pool:
        scanned = list(pool.map(scan_trajectory_dual_proxy, G1B_TRAJECTORIES))

    catalogue = [r for s in scanned for r in s['rows']]
    selected, sampling_audit = balanced_sample(catalogue, args.max_interventions)
    by_traj = defaultdict(list)
    for row in selected:
        by_traj[(row['stratum'], row['seed'])].append(row)
    replay_tasks = [(st, sd, rows) for (st, sd), rows in sorted(by_traj.items())]

    with ProcessPoolExecutor(max_workers=max(1, min(args.workers, len(replay_tasks)))) as pool:
        replayed = [item for sub in pool.map(replay_selected_trajectory, replay_tasks) for item in sub]

    summary = {}
    for proxy_name, proxy_key in (
        ('F_dag_single_epoch', 'delta_f_dag'),
        ('F_shop_multistep', 'delta_f_shop'),
        ('F_shop_tardiness_only', 'delta_f_shop_tard'),
    ):
        summary[proxy_name] = {
            'overall': {m: _proxy_stats(replayed, proxy_key, m) for m in ('weighted_tardiness_s', 'order_exposure_seconds')},
            'by_move_type': {
                mv: {m: _proxy_stats([r for r in replayed if r['move_type'] == mv], proxy_key, m)
                     for m in ('weighted_tardiness_s', 'order_exposure_seconds')}
                for mv in ('order_only', 'carrier_swap', 'selection_swap')
            },
            'by_population': {
                pop: {m: _proxy_stats([r for r in replayed if r['population'] == pop], proxy_key, m)
                      for m in ('weighted_tardiness_s', 'order_exposure_seconds')}
                for pop in ('accepted_improving', 'rejected_or_near_zero', 'random_feasible')
            },
        }

    report = {
        'study': 'stage_g1b_out_of_sample_multistep_alignment',
        'trajectories': list(G1B_TRAJECTORIES),
        'aa_verified': True,
        'aa_checks': aa,
        'candidate_pool_count': len(catalogue),
        'intervention_count': len(replayed),
        'wall_clock_s': round(perf_counter() - t0, 2),
        'summary': summary,
        'interventions': replayed,
    }
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    print(f"G1b DONE in {report['wall_clock_s']}s | pool={len(catalogue)} | replayed={len(replayed)}")
    for pname in ('F_dag_single_epoch', 'F_shop_multistep', 'F_shop_tardiness_only'):
        ov = summary[pname]['overall']['weighted_tardiness_s']
        ai = summary[pname]['by_population']['accepted_improving']['weighted_tardiness_s']
        print(f"  {pname:22s} | OVERALL: n_imp={ov['n_pred_improving']:2d} tau_b={ov['kendall_tau_b']} harm={ov['harm_rate']} mean_d={ov['mean_delta_on_pred_improving']}")
        print(f"  {'':22s} | ACC_IMP: n_imp={ai['n_pred_improving']:2d} tau_b={ai['kendall_tau_b']} harm={ai['harm_rate']} mean_d={ai['mean_delta_on_pred_improving']}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
