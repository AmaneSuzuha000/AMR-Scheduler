"""Deterministic publication statistics, schema-2 and certified W7 regression tests."""
from dataclasses import replace
from itertools import product
from time import perf_counter_ns

import numpy as np
import pytest

from amr_sched.algorithms.learned_repair_selector import (
    RolloutPair, SafeRepair, compute_model_sha256, evaluate_survival_gates,
    evaluate_survival_gates_v2, extract_features_v2, fit, fit_v2, select_v2, verify_model,
)
from tools.benchmark_v400_sota_suite import (
    REFERENCE_ARMS, holm_bonferroni, paired_statistics,
)
from tools.benchmark_v410_tight_dual_bound import (
    Operation, benchmark, energetic_bound, stage_flow, verify_cut_certificate,
)
from tools.verify_v410_high_concurrency_stress import peak_moving_concurrency


@pytest.mark.parametrize('x,y,p', [
    ([1, 2, 3], [0, 0, 0], .25),
    ([1, 1, 1, 1], [0, 0, 0, 0], .125),
    ([1, -1, 0], [0, 0, 0], 1.0),
    ([0, 0], [0, 0], 1.0),
    ([1, 2, -3], [0, 0, 0], 1.0),
])
def test_exact_wilcoxon_known_ties_zeros(x, y, p):
    assert paired_statistics(x, y)['wilcoxon_p'] == p


def test_wilcoxon_matches_exhaustive_tied_randomization():
    differences = [1, 1, -2, 0, 3]
    ranks = [3, 3, 6, 8]
    observed = 14
    tail = min(observed, sum(ranks) - observed)
    count = sum(sum(r for r, bit in zip(ranks, bits) if bit) <= tail
                for bits in product((0, 1), repeat=4))
    assert paired_statistics(differences, [0] * 5)['wilcoxon_p'] == min(1, 2 * count / 16)


def test_holm_monotonic_and_original_order():
    p = [.04, .001, .02, .3]
    result = holm_bonferroni(p)
    assert result == pytest.approx([.08, .004, .06, .3])
    ordered = sorted(range(len(p)), key=p.__getitem__)
    assert [result[i] for i in ordered] == sorted(result)
    assert all(adjusted >= raw for adjusted, raw in zip(result, p))


def test_bootstrap_effect_sizes_and_validation():
    first = paired_statistics([3, 5, 8], [1, 2, 3])
    assert first == paired_statistics([3, 5, 8], [1, 2, 3])
    assert first['bootstrap_resamples'] == 20000
    assert first['bootstrap_seed'] == 410
    assert first['cohen_dz'] == pytest.approx(np.mean([2, 3, 5]) / np.std([2, 3, 5], ddof=1))
    assert paired_statistics([4, 5], [1, 2])['cliffs_delta'] == 1.0
    assert paired_statistics([1, 2], [4, 5])['cliffs_delta'] == -1.0
    assert paired_statistics([1, 2], [1, 2])['cohen_dz'] is None
    with pytest.raises(ValueError):
        paired_statistics([], [])
    with pytest.raises(ValueError):
        paired_statistics([1], [1, 2])


def _pairs():
    return [RolloutPair((10.0 + i,) * 8, (8.0 + i,) * 8, (12.0 + i,) * 8,
                        8.0 + i, 12.0 + i, rollout_id=f'train-{i}') for i in range(4)]


def test_schema2_features_27_bounded_independent_rescaling():
    baseline = (1., 2., 3., 4., 5., 6., 7., 8.)
    candidate = (3., 1., 2., 8., 4., 3., 9., 2.)
    phi = extract_features_v2(baseline, candidate)
    scales = (2., 4., 8., 16., 32., 64., 128., 256.)
    assert len(phi) == 27
    assert all(-1 <= value <= 1 for value in phi)
    assert phi == extract_features_v2(tuple(b * s for b, s in zip(baseline, scales)),
                                      tuple(c * s for c, s in zip(candidate, scales)))
    assert extract_features_v2((1e308,) * 8, (5e307,) * 8) == extract_features_v2((1.,) * 8, (.5,) * 8)
    assert phi[6:] == tuple(phi[i] * phi[j] for i in range(6) for j in range(i, 6))


def test_schema2_spd_fit_canonical_sealing_and_latency():
    import hashlib
    import json
    model = fit_v2(_pairs())
    assert model == fit_v2(list(reversed(_pairs())))
    assert model.schema == 2 and len(model.weights) == 27 and verify_model(model)
    canonical = json.dumps({'schema': 2, 'weights': [float(w).hex() for w in model.weights]},
                           sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    assert model.sha256 == hashlib.sha256(canonical).hexdigest()
    assert not verify_model(replace(model, weights=(99.0,) + model.weights[1:]))
    candidates = tuple(SafeRepair(str(i).encode(), b's', b'p', (8.0 + i,) * 8) for i in range(3))
    timings = []
    for _ in range(500):
        start = perf_counter_ns()
        assert select_v2(b's', (10.,) * 8, candidates, model) is not None
        timings.append((perf_counter_ns() - start) / 1e6)
    assert np.percentile(timings, 95) < .1
    assert verify_model(fit(_pairs()))
    assert compute_model_sha256(2, (-0.0,) * 27) == compute_model_sha256(2, (0.0,) * 27)


def test_survival_gates_preserve_strict_bonferroni_and_provenance():
    train = _pairs()
    test = [RolloutPair((30.0 + i,) * 8, (20.0 + i,) * 8, (40.0 + i,) * 8,
                        20.0 + i, 40.0 + i, rollout_id=f'test-{i}') for i in range(8)]
    for schema in (1, 2):
        report = evaluate_survival_gates(train_pairs=train, test_pairs=test,
                                          model=fit(train, schema=schema), latency_samples=4)
        assert report['G3']['alpha'] == .05 / 6
        assert report['G3']['sign_test_p'] == 1 / 256
        assert report['G0']['passed']
        assert report['G1']['passed'] and report['G4']['passed']
    bad = evaluate_survival_gates_v2(train_pairs=train, test_pairs=train, latency_samples=2)
    assert not bad['G0']['passed'] and not bad['promoted']
    unsafe = evaluate_survival_gates_v2(train_pairs=train, test_pairs=test, unsafe_commits=1,
                                       throughput_regression=True, latency_samples=2)
    assert not unsafe['G1']['passed'] and not unsafe['G4']['passed'] and not unsafe['promoted']


def test_arm_names_transparent():
    assert 'M4_Online_T6' in REFERENCE_ARMS
    assert 'Learned_Safe_Repair' not in REFERENCE_ARMS
    assert {'M2_Ext_V4_ClosedLoop', 'Learned_Safe_Repair_Actual'} <= set(REFERENCE_ARMS)


def test_sweep_exits_before_entries_and_counts_distinct_movers():
    intervals = [(0, 10, 1, 'a'), (10, 20, 2, 'b'), (5, 15, 3, 'c')]
    assert peak_moving_concurrency(intervals) == 2


def test_flow_cut_independently_verified_and_tamper_rejected():
    ops = [Operation('a', 'pool', 4, 0, 0, 0), Operation('b', 'pool', 4, 0, 0, 0)]
    pools = {'pool': 1}
    assert energetic_bound(ops, pools) == (4, 8)
    assert stage_flow(ops, 1, 8)
    cut = stage_flow(ops, 1, 7, certificate=True)
    assert cut['max_flow'] < cut['total_demand']
    assert verify_cut_certificate(cut, ops, pools)
    assert not verify_cut_certificate(dict(cut, cut_capacity=8), ops, pools)


def test_w7_ten_wagons_certified_bound_and_simulation_upper_bound():
    report = benchmark(10)
    assert report['LB_CP'] <= report['LB_E'] <= report['LB_flow'] <= report['UB']
    assert report['LB_certified'] == report['LB_flow']
    assert report['gap_pct'] < 150
    assert all(run['feasible'] for run in report['feasible_runs'])
    ops = [Operation(**row) for row in report['operations']]
    assert report['cut_certificates']
    for cut in report['cut_certificates']:
        assert cut['H_infeasible'] == report['LB_flow'] - 1
        assert cut['max_flow'] < cut['total_demand']
        assert verify_cut_certificate(cut, ops, report['pools'])


def test_six_way_bonferroni_exact_boundary():
    test = [RolloutPair((30.0 + i,) * 8, (20.0 + i,) * 8, (40.0 + i,) * 8,
                        20.0 + i, 40.0 + i, rollout_id=f'seven-{i}') for i in range(7)]
    report = evaluate_survival_gates_v2(train_pairs=_pairs(), test_pairs=test, latency_samples=2)
    assert report['G3']['sign_test_p'] == 1 / 128
    assert report['G3']['alpha'] == .05 / 6
    assert report['G3']['passed']
    # Six wins remain above the fixed six-way threshold.
    report = evaluate_survival_gates_v2(train_pairs=_pairs(), test_pairs=test[:6], latency_samples=2)
    assert report['G3']['sign_test_p'] == 1 / 64
    assert not report['G3']['passed'] and not report['promoted']


def test_suite_embeds_all_declared_holm_contrasts(monkeypatch):
    import tools.benchmark_v400_sota_suite as suite

    def fake_run(arm, seed, horizon, *, fleet_size):
        return dict(arm=arm, seed=seed, completions=seed, compliance_3h=.5,
                    mean_turnaround_s=6000.0 + seed, safety_violations=0, step_p95_ms=.01,
                    total_wait_s=0.0, timeout_fallback_count=0)

    monkeypatch.setattr(suite, '_run_engine', fake_run)
    report = suite.run_ebc_suite((0, 1), horizon_s=600, workers=1)
    assert len(report['rows']) == 20
    assert len(report['statistical_contrasts']) == 45 * 3
    assert all(0 <= row['wilcoxon_p'] <= row['p_holm'] <= 1
               for row in report['statistical_contrasts'])


def test_real_checkpoint_harvest_repeats_and_uses_actual_engine():
    from tools.benchmark_v400_sota_suite import _harvest_counterfactual
    first = _harvest_counterfactual(0)
    assert first == _harvest_counterfactual(0)
    assert first['rollout_horizon_s'] == 600
    assert len(first['features']) == len(first['objectives']) == 3
    assert first['features'][0] != first['features'][1]
    assert all(value > 0 for value in first['objectives'])
