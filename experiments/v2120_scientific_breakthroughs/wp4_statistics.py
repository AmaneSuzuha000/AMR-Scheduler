"""Paired inference shared by the WP4 acceptance and blind panels."""
from collections import Counter
from statistics import mean

from scipy.stats import rankdata


def paired_signed_rank(pairs):
    """Exact two-sided sign randomization of midranks, dropping zero differences."""
    deltas = {seed: round(a - b, 9) for seed, a, b in pairs}
    nonzero = [d for d in deltas.values() if d]
    ranks = [int(2 * rank) for rank in rankdata([abs(d) for d in nonzero])]
    observed = sum(rank for d, rank in zip(nonzero, ranks) if d > 0)
    total = sum(ranks)
    distribution = Counter({0: 1})
    for rank in ranks:
        distribution.update({s + rank: n for s, n in distribution.items()})
    tail = sum(n for s, n in distribution.items() if abs(2 * s - total) >= abs(2 * observed - total))
    return dict(n_pairs=len(deltas), nonzero_pairs=len(nonzero), mean_delta=mean(deltas.values()),
                seed_differences=deltas, wilcoxon_w=min(observed, total - observed) / 2,
                exact_p=tail / 2 ** len(nonzero))


def holm(rows, field='holm_p'):
    ordered = sorted(rows, key=lambda row: row['exact_p'])
    adjusted = 0.
    for i, row in enumerate(ordered):
        adjusted = max(adjusted, min(1., (len(ordered) - i) * row['exact_p']))
        row[field] = adjusted
