"""Seal the fresh blind protocol, then run 500 steady + 80 shock confirmations."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from itertools import product
import json
from math import sqrt
from pathlib import Path
import shutil
from statistics import mean, stdev

import numpy as np
from scipy.stats import t

from experiments.v260_integrated_prod_logistics.regimes import CALIBRATED_REGIME_SPECS
from experiments.v260_integrated_prod_logistics.run_p6_dynamic_shocks import SHOCK_REGIMES
from experiments.v260_integrated_prod_logistics.run_p7_blind_confirmation import adjust_holm, signed_rank
from experiments.v260_integrated_prod_logistics.runtime_study import digest, dump
from .run_p6_dev import ENDPOINTS
from .runtime_study import AGV_MODES, OPTIONS, POLICIES, SWITCHES, safety_summary, worker

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SPEC = HERE / 'p7_v270_frozen_protocol.spec'
OUTPUT = HERE / 'p7_v270_blind_confirmation.json'
CHECKPOINTS = HERE / '.p7_checkpoints'
SEEDS = tuple(range(10201, 10221))
SHOCK_SEEDS = SEEDS[:5]
SHOCK_POLICIES = tuple(p for p in POLICIES if p != 'V270_NoPreempt')
BASELINES = POLICIES[:-1]
LOWER = {'restricted_turnaround_s', 'weighted_tardiness_s', 'recurrent_cross_domain_stalls'}
MAJOR = ('within_3h_from_disassembly_ratio', 'within_3h_from_arrival_ratio', 'completion_ratio',
         'restricted_turnaround_s', 'weighted_tardiness_s')
REGIMES = {r.id: r for r in CALIBRATED_REGIME_SPECS}
ALPHA, MARGIN, BOOTSTRAPS = .05, -.03, 10000


def normalized_sha256(path):
    return sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest()


def protocol():
    from dataclasses import asdict
    parents = ('amr_sched/unified_runtime', 'amr_sched/algorithms', 'amr_sched/rf_mars', 'amr_sched/cvcr',
               'tools/wheelset_scene', 'experiments/v260_integrated_prod_logistics', HERE.relative_to(ROOT).as_posix())
    common = [ROOT / p for p in ('amr_sched/reservation.py', 'amr_sched/rust_reservation.py', 'web/server.py',
                                 'pyproject.toml', 'scenes/rail_freight_workshop_v1.json')]
    files = set(common)
    for name in parents:
        files.update((ROOT / name).glob('*.py'))
    for relative in ('amr_sched/unified_runtime', 'tools/wheelset_scene', 'scenes', 'experiments/l4_congestion_transfer'):
        files.update((ROOT / relative).glob('*.json'))
    for name in ('p1_bounds_and_fleet_ie.json', 'p2_commitment_preemption_pilot.json', 'p3_cvcr_shadow_parity.json',
                 'p4_combinatorial_benchmark.json', 'p5_pdg_and_rc6_audit.json', 'p6_dev_ablation_and_event_accounting.json'):
        files.add(HERE / name)
    return dict(run_id='v270_mission_b', schema='amr.v270.blind.v1', seeds=list(SEEDS), shock_seeds=list(SHOCK_SEEDS),
                regimes=[asdict(r) for r in REGIMES.values()], policies=list(POLICIES), policy_switches={
                    p: dict(zip(SWITCHES, OPTIONS[p])) for p in POLICIES[1:]}, shock_policies=list(SHOCK_POLICIES),
                shock_regimes=SHOCK_REGIMES, steady_runs=500, shock_runs=80, workers=16,
                s3_common_followup_s=7200,
                endpoints=list(ENDPOINTS), lower_is_better=sorted(LOWER),
                alpha=ALPHA, completion_noninferiority_margin=MARGIN,
                stats='Exact paired signed rank (zeros dropped, ties midrank); global Holm over all differences and completion NI tests; paired seed t and percentile bootstrap CIs.',
                bootstrap_draws=BOOTSTRAPS, bootstrap_rng_seed=270070,
                clock_definitions={
                    'arrival': 'Within 10800 s of exogenous arrival / all offered by horizon; unfinished are misses.',
                    'disassembly': 'Within 10800 s of actual disassembly start / all started; unfinished are misses. Also report offered denominator.',
                    'restricted_turnaround_s': 'Mean min(completion, horizon) minus exogenous arrival over entire offered cohort.',
                    'effective_transport_ratio': 'Exact loaded plus empty lane seconds / total fleet seconds.',
                    'recurrent_cross_domain_stalls': 'Number of observed distinct episode onsets; same PDG observer in each arm.'},
                engineering_gate='All 580 runs have zero collision/deadlock/infeasible/hard-tier violation counts, conserved stock and complete BOM coverage, plus unchanged arrivals/shocks and event-time balance.',
                scientific_gate='Full vs HJ: completion NI in every regime; no adjusted harm on major endpoints; adjusted superiority in at least one dual-clock endpoint. Attribution to PDG or preemption additionally requires positive significant comparison against its matched ablation without adjusted harm. Report adverse means separately.',
                source_hash='SHA-256 of bytes after replacing CRLF with LF',
                source_sha256={p.relative_to(ROOT).as_posix(): normalized_sha256(p) for p in sorted(files)})


def freeze():
    payload = protocol()
    fingerprint = digest(payload)
    sealed = dict(payload, frozen_protocol_sha256=fingerprint)
    if SPEC.exists():
        if json.loads(SPEC.read_text(encoding='utf8')) != sealed:
            raise ValueError('Frozen protocol already exists and differs; do not overwrite it')
    else:
        dump(SPEC, sealed)
    return fingerprint


def verify_frozen():
    sealed = json.loads(SPEC.read_text(encoding='utf8'))
    fingerprint = sealed.pop('frozen_protocol_sha256')
    if fingerprint != digest(sealed) or sealed != protocol():
        raise ValueError('Frozen protocol or source digest mismatch')
    return fingerprint


def stats(rows):
    lookup = {(row['regime'], row['policy'], row['seed']): row for row in rows}
    rng = np.random.default_rng(270070)
    ix = rng.integers(0, len(SEEDS), size=(BOOTSTRAPS, len(SEEDS)))
    comparisons, ps = [], {}
    for regime, comp, key in product(REGIMES, BASELINES, ENDPOINTS):
        a = [lookup[regime, 'V270_Full', seed][key] for seed in SEEDS]
        b = [lookup[regime, comp, seed][key] for seed in SEEDS]
        d = np.round(np.subtract(a, b), 10)
        center = float(d.mean())
        hw = float(t.ppf(.975, len(SEEDS)-1)) * stdev(d.tolist()) / sqrt(len(SEEDS))
        boot = np.quantile(d[ix].mean(axis=1), [.025, .975]).tolist()
        i = len(comparisons)
        ps[(i, 'diff')] = signed_rank(d, 'two-sided')
        item = dict(regime=regime, comparator=comp, endpoint=key, n_pairs=len(SEEDS), mean_full=mean(a),
                    mean_comparator=mean(b), mean_delta=center, paired_deltas=d.tolist(),
                    t_ci95=[center-hw, center+hw], bootstrap_ci95=boot, p_wilcoxon=ps[i, 'diff'])
        if key == 'completion_ratio':
            ps[i, 'ni'] = signed_rank(np.round(d - MARGIN, 10), 'greater')
            item.update(ni_margin=MARGIN, p_ni=ps[i, 'ni'])
        comparisons.append(item)
    adjusted = adjust_holm(ps)
    for i, row in enumerate(comparisons):
        orient = -1 if row['endpoint'] in LOWER else 1
        low1, high1 = sorted(orient * v for v in row['t_ci95'])
        low2, high2 = sorted(orient * v for v in row['bootstrap_ci95'])
        p = adjusted[i, 'diff']
        row.update(p_holm=p, superior=bool(p <= ALPHA and min(low1, low2) > 0),
                   inferior=bool(p <= ALPHA and max(high1, high2) < 0))
        if (i, 'ni') in adjusted:
            p = adjusted[i, 'ni']
            row.update(p_ni_holm=p, noninferior=bool(p <= ALPHA and min(low1, low2) > MARGIN))
    return comparisons


def verify_pairs(rows, seeds, policies, regime, shock):
    assert len(rows) == len(seeds) * len(policies)
    assert {(r['seed'], r['policy'], r['regime'], r.get('shock')) for r in rows} == {
        (seed, policy, regime, shock) for seed, policy in product(seeds, policies)}
    for seed in seeds:
        group = [r for r in rows if r['seed'] == seed]
        assert len({digest([(w['id'], w['arrival_s'], w['due_s'], w['repair_class']) for w in r['cohort']]) for r in group}) == 1
        if shock:
            assert len({r['shock_trace_sha256'] for r in group}) == 1


def run_group(pool, fingerprint, name, regime, seeds, policies, shock):
    path = CHECKPOINTS / (name + '.checkpoint')
    if path.exists():
        data = json.loads(path.read_text(encoding='utf8'))
        assert data['frozen_protocol_sha256'] == fingerprint and data['runs_sha256'] == digest(data['runs'])
        rows = data['runs']
    else:
        rows = list(pool.map(worker, [(seed, regime, p, shock) for seed, p in product(seeds, policies)]))
        for row in rows:
            row['frozen_protocol_sha256'] = fingerprint
        verify_pairs(rows, seeds, policies, regime.id, shock)
        dump(path, dict(frozen_protocol_sha256=fingerprint, runs_sha256=digest(rows), runs=rows))
    verify_pairs(rows, seeds, policies, regime.id, shock)
    print(f'{name}: {len(rows)} runs checkpointed; {safety_summary(rows)["n_safe"]} safe', flush=True)
    return rows


def summarize(rows, policies):
    output = {}
    for policy in policies:
        runs = [r for r in rows if r['policy'] == policy]
        table = output[policy] = {m: mean(r[m] for r in runs) for m in (*ENDPOINTS, 'N_offered', 'N_started', 'N_completed',
                                                                      'within_3h_from_disassembly_offered_ratio')}
        table['event_seconds'] = {m: mean(r['event_time_accounting'][m] for r in runs) for m in (*AGV_MODES,
                                                                                              'ready_unassigned_queue_time_s')}
        table['cvcr_calls'] = sum((r['cvcr'] or {}).get('seq_diff_calls', 0) for r in runs)
        table['pdg_escapes'] = sum(r['pdg']['escapes'] for r in runs)
        if 'shock' in runs[0]:
            observed = [r['recovery_time_s'] for r in runs if not r['recovery_censored']]
            table.update(recovery_censored_count=len(runs)-len(observed),
                         mean_observed_recovery_time_s=mean(observed) if observed else None,
                         mean_completed_at_common_followup=mean(r['completed_at_common_followup'] for r in runs))
    return output


def acceptance(comparisons):
    primary = [p for p in comparisons if p['comparator'] == 'HJ_CoOpt_v260' and p['endpoint'] in MAJOR]
    ni = sum(p.get('noninferior', False) for p in primary)
    harm = [p for p in primary if p['inferior']]
    dual = [p for p in primary if p['endpoint'] in MAJOR[:2] and p['superior']]
    attribution = {}
    for comparator in ('V270_NoPDG', 'V270_NoPreempt'):
        ablation = [p for p in comparisons if p['comparator'] == comparator and p['endpoint'] in (*MAJOR, 'recurrent_cross_domain_stalls')]
        attribution[comparator] = bool(any(p['superior'] for p in ablation) and not any(p['inferior'] for p in ablation))
    return dict(confirmed=ni == len(REGIMES) and not harm and bool(dual), completion_NI_regimes=ni,
                adjusted_harm=harm, adjusted_dual_clock_wins=dual, causal_attribution=attribution)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--freeze-only', action='store_true')
    args = p.parse_args()
    if args.freeze_only:
        print(f'Frozen protocol: {freeze()}', flush=True)
        return
    fingerprint = verify_frozen()
    print(f'Verified frozen protocol: {fingerprint}', flush=True)
    CHECKPOINTS.mkdir(exist_ok=True)
    steady, shocks = [], []
    with ProcessPoolExecutor(max_workers=16) as pool:
        for name, regime in REGIMES.items():
            steady.extend(run_group(pool, fingerprint, name, regime, SEEDS, POLICIES, None))
        for name, regime in SHOCK_REGIMES.items():
            shocks.extend(run_group(pool, fingerprint, name, REGIMES[regime], SHOCK_SEEDS, SHOCK_POLICIES, name))
    assert len(steady) == 500 and len(shocks) == 80 and verify_frozen() == fingerprint
    safety = safety_summary(steady + shocks)
    comparisons = stats(steady)
    confirm = acceptance(comparisons)
    dump(OUTPUT, dict(run_id='v270_mission_b', frozen_protocol_sha256=fingerprint, safety=safety,
        engineering_accepted=safety['n_safe'] == 580, scientific_confirmation=confirm, comparisons=comparisons,
        steady_summary={name: summarize([r for r in steady if r['regime'] == name], POLICIES) for name in REGIMES},
        shock_summary={name: summarize([r for r in shocks if r['shock'] == name], SHOCK_POLICIES) for name in SHOCK_REGIMES},
        steady_runs=steady, shock_runs=shocks))
    shutil.rmtree(CHECKPOINTS)
    print(f'P7: {safety["n_safe"]}/580 safety, scientific confirmation: {confirm["confirmed"]}', flush=True)
    assert safety['n_safe'] == 580


if __name__ == '__main__':
    main()
