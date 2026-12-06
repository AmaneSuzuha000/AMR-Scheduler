"""Freeze the v2.6.0 protocol and run the blind confirmation with regime checkpoints."""
import argparse
from dataclasses import asdict
from hashlib import sha256
from itertools import product
import json
from math import sqrt
from statistics import mean, stdev

import scipy
import numpy as np
from scipy.stats import rankdata, t

from amr_sched.algorithms.hj_coopt import HJCoOptConfig
from .regimes import CALIBRATED_REGIME_SPECS, CALIBRATED_REGIMES, CONFIRMATION_POLICIES
from .runtime_study import ENDPOINTS, HERE, assert_safe, digest, dump, run_cases, safety_summary

BLIND_SEEDS = tuple(range(10101, 10121))
BOOTSTRAPS = 10_000
ALPHA = .05
MARGINS = dict(restricted_turnaround_s=900., completion_ratio=.05, on_time_ratio=.05, weighted_tardiness_s=1800.)
LOWER_IS_BETTER = {'restricted_turnaround_s', 'weighted_tardiness_s'}
ROOT = HERE.parents[1]
FROZEN = HERE / 'p7_frozen_protocol.spec'
CHECKPOINT_DIR = HERE / '.p7_checkpoints'
RESULT = HERE / 'p7_blind_confirmation.json'


def protocol():
    # Pin dispatch, event engine, plant, work generation, material accounting and scene inputs.
    sources = {p for folder in ('amr_sched/algorithms', 'amr_sched/rf_mars', 'amr_sched/unified_runtime')
               for p in (ROOT / folder).rglob('*.py')}
    sources.update(p for name in ('scenes', 'tools/wheelset_scene') for p in (ROOT / name).rglob('*')
                   if p.is_file() and p.suffix in {'.json', '.py'})
    sources.update(ROOT / name for name in ('amr_sched/simulation.py', 'amr_sched/mesoteflow/core.py'))
    sources.update(HERE / name for name in ('regimes.py', 'runtime_study.py', 'run_p7_blind_confirmation.py'))
    return dict(run_id='v260_p5_p7', seeds=list(BLIND_SEEDS), regime_ids=list(CALIBRATED_REGIMES),
                regime_specs=[asdict(r) for r in CALIBRATED_REGIME_SPECS], policies=list(CONFIRMATION_POLICIES),
                hj_coopt=asdict(HJCoOptConfig()), comparators=dict(
                    FIFO_Nearest='FIFO station order and oldest-job/nearest-compatible guarded dispatch',
                    SPT_Nearest='SPT station order and oldest-job/nearest-compatible guarded dispatch',
                    BMF_FJ_Coupled='Coupled station lookahead, BMF-FJ guarded dispatch and chaining'),
                software=dict(numpy=np.__version__, scipy=scipy.__version__),
                endpoints=list(ENDPOINTS), bootstrap_resamples=BOOTSTRAPS, bootstrap_seed=260070,
                confidence_level=.95, familywise_alpha=ALPHA, noninferiority_margins=MARGINS,
                inference='Paired percentile bootstrap and t intervals; exact two-sided signed-rank Wilcoxon; exact one-sided signed-rank noninferiority at the predeclared margin; joint Holm across all tests',
                source_sha256={p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest() for p in sorted(sources)})


def freeze():
    spec = protocol()
    fingerprint = digest(spec)
    if FROZEN.exists():
        prior = json.loads(FROZEN.read_text(encoding='utf8'))
        if prior != dict(frozen_protocol_sha256=fingerprint, protocol=spec):
            raise RuntimeError('Current protocol differs from the sealed protocol')
    else:
        if RESULT.exists() or CHECKPOINT_DIR.exists():
            raise RuntimeError('Blind results or checkpoints already exist')
        # Exclusive creation prevents a second freeze from replacing the original declaration.
        with FROZEN.open('x', encoding='utf8', newline='\n') as file:
            json.dump(dict(frozen_protocol_sha256=fingerprint, protocol=spec), file, indent=2, allow_nan=False)
            file.write('\n')
    return spec, fingerprint


def signed_rank(values, alternative):
    # Exact sign-permutation distribution with Wilcox zero removal and midranks for ties.
    nonzero = values[values != 0]
    if not len(nonzero):
        return 1.
    ranks = np.rint(2 * rankdata(np.abs(nonzero), method='average')).astype(int)
    observed = int(ranks[nonzero > 0].sum())
    counts = [1]
    for rank in ranks:
        counts = [a + b for a, b in zip(counts + [0] * rank, [0] * rank + counts)]
    total = 2 ** len(nonzero)
    upper = sum(counts[observed:]) / total
    if alternative == 'greater':
        return upper
    return min(1., 2 * min(upper, sum(counts[:observed + 1]) / total))


def adjust_holm(tests):
    adjusted = {}
    running = 0.
    for i, (key, p_value) in enumerate(sorted(tests.items(), key=lambda item: (item[1], item[0]))):
        running = max(running, min(1., (len(tests) - i) * p_value))
        adjusted[key] = running
    return adjusted


def paired_statistics(rows):
    by_key = {(r['regime'], r['policy'], r['seed']): r for r in rows}
    rng = np.random.default_rng(260070)
    indices = rng.integers(0, len(BLIND_SEEDS), (BOOTSTRAPS, len(BLIND_SEEDS)))
    comparison = []
    tests = {}
    for regime, baseline, endpoint in product(CALIBRATED_REGIMES, CONFIRMATION_POLICIES[:3], ENDPOINTS):
        pairs = [(by_key[regime, 'HJ_CoOpt_Full', seed][endpoint], by_key[regime, baseline, seed][endpoint])
                 for seed in BLIND_SEEDS]
        delta = np.round(np.array([a - b for a, b in pairs]), decimals=10)
        center = mean(delta.tolist())
        half_width = float(t.ppf(.975, len(delta) - 1)) * stdev(delta.tolist()) / sqrt(len(delta))
        boot_ci = np.quantile(delta[indices].mean(axis=1), [.025, .975]).tolist()
        direction = -1 if endpoint in LOWER_IS_BETTER else 1
        margin = MARGINS[endpoint]
        row = dict(regime=regime, comparator=baseline, endpoint=endpoint, n_pairs=len(pairs),
                   mean_hj=mean(a for a, _ in pairs), mean_comparator=mean(b for _, b in pairs),
                   mean_delta=center, t_ci95=[center - half_width, center + half_width], bootstrap_ci95=boot_ci,
                   p_raw=signed_rank(delta, 'two-sided'), noninferiority_margin=margin,
                   p_noninferiority_raw=signed_rank(direction * delta + margin, 'greater'), paired_deltas=delta.tolist())
        key = len(comparison)
        comparison.append(row)
        tests[key, 'difference'] = row['p_raw']
        tests[key, 'noninferiority'] = row['p_noninferiority_raw']
    difference_holm = adjust_holm({i: row['p_raw'] for i, row in enumerate(comparison)})
    all_holm = adjust_holm(tests)
    for i, row in enumerate(comparison):
        sign = -1 if row['endpoint'] in LOWER_IS_BETTER else 1
        low, high = sorted(sign * v for v in row['t_ci95'])
        boot_low, boot_high = sorted(sign * v for v in row['bootstrap_ci95'])
        row['p_holm'] = difference_holm[i]
        row['p_joint_holm'] = all_holm[i, 'difference']
        row['p_noninferiority_holm'] = all_holm[i, 'noninferiority']
        row['superior'] = row['p_joint_holm'] <= ALPHA and min(low, boot_low) > 0
        row['inferior'] = row['p_joint_holm'] <= ALPHA and max(high, boot_high) < 0
        row['noninferior'] = row['p_noninferiority_holm'] <= ALPHA and min(low, boot_low) > -row['noninferiority_margin']
    return comparison


def validate_regime(runs, regime, fingerprint):
    expected = {(regime, seed, policy) for seed, policy in product(BLIND_SEEDS, CONFIRMATION_POLICIES)}
    actual = {(r['regime'], r['seed'], r['policy']) for r in runs}
    assert len(runs) == len(expected) and expected == actual
    assert all(r['frozen_protocol_sha256'] == fingerprint for r in runs)
    assert_safe(runs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers', default=16, type=int)
    parser.add_argument('--freeze-only', action='store_true')
    args = parser.parse_args()
    spec, fingerprint = freeze()
    print(f'Frozen protocol {fingerprint}', flush=True)
    if args.freeze_only:
        return
    CHECKPOINT_DIR.mkdir(exist_ok=True)
    rows = []
    for regime in CALIBRATED_REGIME_SPECS:
        path = CHECKPOINT_DIR / (regime.id + '.checkpoint')
        if path.exists():
            checkpoint = json.loads(path.read_text(encoding='utf8'))
            assert checkpoint['frozen_protocol_sha256'] == fingerprint
            assert checkpoint['runs_sha256'] == digest(checkpoint['runs'])
            runs = checkpoint['runs']
        else:
            runs = run_cases([(seed, regime, policy) for seed, policy in product(BLIND_SEEDS, CONFIRMATION_POLICIES)],
                             args.workers)
            for row in runs:
                row['frozen_protocol_sha256'] = fingerprint
            validate_regime(runs, regime.id, fingerprint)
            dump(path, dict(frozen_protocol_sha256=fingerprint, runs_sha256=digest(runs), runs=runs))
        validate_regime(runs, regime.id, fingerprint)
        rows.extend(runs)
        print(f'{regime.id}: {len(rows)}/400 verified', flush=True)
    assert len(rows) == 400
    assert digest(protocol()) == fingerprint
    comparison = paired_statistics(rows)
    dump(RESULT, dict(run_id='v260_p5_p7', protocol=spec, frozen_protocol_sha256=fingerprint,
                      runs=rows, paired_statistics=comparison, safety=safety_summary(rows)))
    print(f'{len(comparison)} paired endpoint comparisons', flush=True)


if __name__ == '__main__':
    main()
