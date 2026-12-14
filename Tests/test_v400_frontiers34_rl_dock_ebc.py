"""Pass B frontier smoke and contract tests."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from math import isfinite

import numpy as np
import pytest

from amr_sched.algorithms.adaptive_servo_dock import (
    CHASSIS_GAIN_SCHEDULE,
    DockConfig,
    DockObservation,
    DockState,
    Pose2D,
    Twist2D,
    benchmark_dock_v1_vs_v2,
    step_v2,
)
from amr_sched.algorithms.learned_repair_selector import (
    RepairModel,
    RolloutPair,
    SafeRepair,
    compute_model_sha256,
    evaluate_survival_gates,
    extract_features,
    fit,
    select,
    verify_model,
)
from tools.benchmark_v400_sota_suite import (
    certify_72h,
    ebc00_semantic_parity_audit,
    run_ebc_suite,
)


COSTS = (10.0, 8.0, 0.0, 4.0, 2.0, 3.0, 9.0, 1.0)


def test_features_are_bounded_scale_invariant_and_zero_safe():
    candidate = (5.0, 12.0, 0.0, 2.0, 3.0, 1.0, 7.0, 0.0)
    features = extract_features(COSTS, candidate)
    assert all(-1.0 <= value <= 1.0 for value in features)
    assert extract_features(tuple(10.0 * value for value in COSTS),
                            tuple(10.0 * value for value in candidate)) == features
    assert extract_features((0.0,) * 8, (0.0,) * 8) == (0.0,) * 8


def test_features_reject_bad_costs():
    with pytest.raises(ValueError):
        extract_features((-1.0,) + COSTS[1:], COSTS)
    with pytest.raises(ValueError):
        extract_features((float('nan'),) + COSTS[1:], COSTS)
    with pytest.raises(ValueError):
        extract_features(COSTS[:-1], COSTS)


def test_fit_is_sealed_and_deterministic():
    pair = RolloutPair(COSTS, (8.0, 8.0, 0.0, 3.0, 2.0, 2.0, 8.0, 1.0),
                       (12.0, 9.0, 0.0, 5.0, 2.0, 4.0, 10.0, 1.0), 4.0, 6.0)
    first, second = fit([pair]), fit([pair])
    assert first == second
    assert verify_model(first)
    assert first.sha256 == compute_model_sha256(first.schema, first.weights)
    with pytest.raises(FrozenInstanceError):
        first.schema = 2


def test_tampered_model_uses_greedy_fallback_and_proof_filter():
    good = SafeRepair(b'a', b's', b'p', (5.0,) * 8)
    other = SafeRepair(b'b', b'old', b'p', (1.0,) * 8)
    model = fit([])
    tampered = RepairModel(model.schema, tuple(model.weights[:-1]) + (99.0,), model.sha256)
    assert select(b's', COSTS, (good, other), tampered) == b'a'
    assert select(b's', COSTS, (good,), model, expected_proof_fn=lambda _: False) is None
    assert select(b's', COSTS, (good,), model, expected_proof_fn=lambda _: True) == b'a'


def test_selector_rejects_more_than_32_candidates():
    candidate = SafeRepair(b'a', b's', b'p', COSTS)
    with pytest.raises(ValueError):
        select(b's', COSTS, tuple(candidate for _ in range(33)), fit([]))


def test_survival_gate_sign_test_failure_blocks_promotion():
    train = [RolloutPair(COSTS, COSTS, COSTS, 1.0, 1.0, rollout_id='tr-0')]
    test = [RolloutPair((11.0, 8.0, 0.0, 4.0, 2.0, 3.0, 9.0, 1.0), COSTS, COSTS, 1.0, 1.0, rollout_id='te-0')]
    report = evaluate_survival_gates(train_pairs=train, test_pairs=test, model=fit(train), latency_samples=2)
    assert report['G0']['passed'] is True
    assert report['G3']['passed'] is False
    assert report['promoted'] is False


def test_survival_gate_g0_rejects_deserialized_rollout_copy_and_unprovenanced_model():
    """P1-03 regression: G0 must catch independently deserialized duplicate rollouts & foreign models."""
    import json
    raw_train = [
        {
            'baseline_costs': list(COSTS),
            'cand_a_costs': [8.0, 8.0, 0.0, 3.0, 2.0, 2.0, 8.0, 1.0],
            'cand_b_costs': [12.0, 9.0, 0.0, 5.0, 2.0, 4.0, 10.0, 1.0],
            'j_a': 4.0,
            'j_b': 6.0,
        }
    ]
    # Independently deserialize identical rollout into distinct Python objects
    train = [RolloutPair(**row) for row in json.loads(json.dumps(raw_train))]
    test_copy = [RolloutPair(**row) for row in json.loads(json.dumps(raw_train))]
    assert id(train[0]) != id(test_copy[0])
    contaminated = evaluate_survival_gates(
        train_pairs=train, test_pairs=test_copy, model=fit(train), latency_samples=2)
    assert contaminated['G0']['disjoint_train_test'] is False
    assert contaminated['G0']['passed'] is False
    assert contaminated['promoted'] is False

    # Model trained on foreign data must fail train-provenance verification in G0
    disjoint_test = [
        RolloutPair((20.0, 15.0, 1.0, 6.0, 3.0, 4.0, 12.0, 2.0),
                    (14.0, 10.0, 1.0, 4.0, 2.0, 3.0, 9.0, 1.0),
                    (18.0, 13.0, 1.0, 5.0, 3.0, 4.0, 11.0, 2.0),
                    5.0, 9.0, rollout_id='unseen-test-1')
    ]
    foreign_model = fit(disjoint_test)
    unprovenanced = evaluate_survival_gates(
        train_pairs=train, test_pairs=disjoint_test, model=foreign_model, latency_samples=2)
    assert unprovenanced['G0']['disjoint_train_test'] is True
    assert unprovenanced['G0']['model_train_provenance_ok'] is False
    assert unprovenanced['G0']['passed'] is False
    assert unprovenanced['promoted'] is False

    # P1-03 signed-zero canonicalization: -0.0 vs +0.0 on an otherwise identical rollout must fail G0
    neg_zero_copy = [
        RolloutPair((10.0, 8.0, -0.0, 4.0, 2.0, 3.0, 9.0, 1.0),
                    (8.0, 8.0, -0.0, 3.0, 2.0, 2.0, 8.0, 1.0),
                    (12.0, 9.0, -0.0, 5.0, 2.0, 4.0, 10.0, 1.0), 4.0, 6.0)
    ]
    signed_zero_report = evaluate_survival_gates(
        train_pairs=train, test_pairs=neg_zero_copy, model=fit(train), latency_samples=2)
    assert signed_zero_report['G0']['disjoint_train_test'] is False
    assert signed_zero_report['G0']['passed'] is False
    assert signed_zero_report['promoted'] is False


def test_survival_gate_g3_binds_efficacy_to_actual_selector_decisions():
    """P1-05 regression: 8 pairs with j_a < j_b must yield 0 wins if selector actually picks B."""
    # Train inverted model that assigns negative weights to improvements so select() prefers worse B
    train_inverted = [
        RolloutPair(
            (100.0 + k, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0),
            (50.0, 50.0, 50.0, 50.0, 50.0, 50.0, 50.0, 50.0),
            (95.0, 95.0, 95.0, 95.0, 95.0, 95.0, 95.0, 95.0),
            90.0, 10.0, rollout_id=f'inv-train-{k}',
        )
        for k in range(4)
    ]
    bad_model = fit(train_inverted, ridge=1e-3)
    # 8 disjoint test pairs where A is genuinely better (j_a=10 < j_b=90), but bad_model picks B
    test_8 = [
        RolloutPair(
            (200.0 + k, 200.0, 200.0, 200.0, 200.0, 200.0, 200.0, 200.0),
            (100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0),
            (190.0, 190.0, 190.0, 190.0, 190.0, 190.0, 190.0, 190.0),
            10.0, 90.0, rollout_id=f'inv-test-{k}',
        )
        for k in range(8)
    ]
    report = evaluate_survival_gates(
        train_pairs=train_inverted, test_pairs=test_8, model=bad_model, latency_samples=4)
    assert report['G0']['passed'] is True
    assert report['G3']['wins'] == 0
    assert report['G3']['passed'] is False
    assert report['promoted'] is False


def test_all_v2_chassis_and_stale_nan_fail_closed():
    target = Pose2D(0.0, 0.0, 0.0)
    for chassis in CHASSIS_GAIN_SCHEDULE:
        state = DockState.initial(target, np.eye(3) * 0.01)
        config = DockConfig(chassis, servo_dock_v2_enabled=True)
        for _ in range(5):
            state, command = step_v2(state, DockObservation(target, Twist2D(0, 0, 0), 0.1), target, config)
        assert state.latched
        state, command = step_v2(state, DockObservation(Pose2D(float('nan'), 0, 0), Twist2D(0, 0, 0), 0.1), target, config)
        assert state.stale_stop and command == Twist2D(0, 0, 0)


def test_latch_hysteresis_releases_above_one():
    config = DockConfig('bogie', servo_dock_v2_enabled=True, tolerances=(1.0, 1.0, 1.0))
    state = DockState((0.0, 0.0, 0.0), np.eye(3) * 1e-9)
    target = Pose2D(0, 0, 0)
    for _ in range(5):
        state, _ = step_v2(state, DockObservation(target, Twist2D(0, 0, 0), 0.01), target, config)
    assert state.latched
    state = DockState((0.85, 0.0, 0.0), np.eye(3) * 1e-9, latched=True, streak=5)
    state, _ = step_v2(state, DockObservation(Pose2D(0.85, 0, 0), Twist2D(0, 0, 0), 0.01), target, config)
    assert state.latched
    state = DockState((1.05, 0.0, 0.0), np.eye(3) * 1e-9, latched=True, streak=5)
    state, _ = step_v2(state, DockObservation(Pose2D(1.05, 0, 0), Twist2D(0, 0, 0), 0.01), target, config)
    assert not state.latched


def test_outlier_is_rejected_without_nonfinite_state():
    config = DockConfig('asrs', servo_dock_v2_enabled=True, R=np.eye(3) * 1e-6)
    state = DockState.initial(Pose2D(0, 0, 0), np.eye(3) * 1e-4)
    updated, _ = step_v2(state, DockObservation(Pose2D(100, 100, 3.0), Twist2D(0, 0, 0), 0.1), Pose2D(0, 0, 0), config)
    assert updated.x[0] < 1.0 and updated.x[1] < 1.0
    assert all(isfinite(value) for value in map(float, updated.x))


def test_dock_comparative_benchmark_has_all_classes_and_zero_safety():
    report = benchmark_dock_v1_vs_v2(range(1))
    assert set(report) == set(CHASSIS_GAIN_SCHEDULE)
    assert all(row['safety_violations'] == 0 for row in report.values())
    assert all('max_step_ms' in row['v2'] for row in report.values())


def test_ebc00_python_rust_parity():
    report = ebc00_semantic_parity_audit()
    assert report['mismatches'] == 0
    assert report['status'] == 'PASS'


def test_ebc_smoke_has_zero_safety_violations():
    from tools.benchmark_v400_sota_suite import EBC_ADAPTERS, REFERENCE_ARMS
    report = run_ebc_suite((0,), 3600)
    assert report['safety_violations'] == 0
    assert len(report['rows']) == len(EBC_ADAPTERS) + len(REFERENCE_ARMS)
    assert all(row['safety_violations'] == 0 for row in report['rows'])


def test_72h_smoke_reconciles_wip_and_orphans():
    report = certify_72h(0, horizon_s=3 * 24 * 3600)
    assert report['continuous_without_reset']
    assert report['orphan_reservation_count'] == 0
    assert report['wip_reconciliation']['exact']
    assert report['wip_reconciliation']['released'] == (
        report['wip_reconciliation']['completed'] + report['wip_reconciliation']['active_wip'])
