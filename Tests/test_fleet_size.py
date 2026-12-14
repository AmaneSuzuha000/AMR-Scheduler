"""Fleet sizing preserves authored parking, capacity bounds, and diagnostic scope."""
from pathlib import Path
import json

import pytest

from amr_sched.unified_runtime.ie_workbench import analyze_ie_decision
from amr_sched.unified_runtime.map_maturity import HIL_BOUNDARY


@pytest.fixture(scope='module')
def baseline():
    """Read the hash-pinned, paired fleet-size observations retained in v3."""
    from tools.verify_benchmark_assets import verify_assets
    verify_assets()
    path = Path(__file__).resolve().parents[1] / 'scenes/benchmarks/v1/evidence/v2140_pareto_envelope.json'
    return json.loads(path.read_text(encoding='utf-8'))['rows']


def test_only_the_main_method_is_used(baseline):
    assert {row['arm'] for row in baseline} == {'G5_CoRe_v2'}


def test_every_retained_fleet_size_is_covered(baseline):
    assert {row['fleet_size'] for row in baseline} == {12, 14, 19, 24}


def test_completion_is_reported_per_fleet(baseline):
    assert all(row['mean_completed_wagons'] == 50 for row in baseline)


def test_fleet_savings_use_the_declared_reference(baseline):
    for row in baseline:
        assert row['vehicle_count_delta_vs_n19_pct'] == pytest.approx((row['fleet_size'] - 19) / 19 * 100, abs=.01)


def test_paired_planner_comparisons_are_retained(baseline):
    for row in baseline:
        assert set(row['paired_arm_means']) == {'G2_StrongB0', 'G4_M1_v213'}
        assert all(arm['seed_count'] == row['seed_count'] for arm in row['paired_arm_means'].values())


def test_conflict_waiting_is_reported(baseline):
    assert all(0 <= row['mean_wait_share'] <= 1 for row in baseline)


def test_fleet_analysis_retains_authored_capacity():
    report = analyze_ie_decision('railway03_slp', fleet_candidates=(12, 19, 24, 25))
    assert report['legal_fleet_candidates'] == [12, 19, 24]
    assert report['capacity']['u1_jph'] >= report['capacity']['u2_jph'] >= 0
    assert report['attribution_scope'] == 'diagnostic'


def test_fleet_analysis_preserves_hardware_boundary():
    report = analyze_ie_decision('railway03_slp')
    assert report['hardware_boundary'] == HIL_BOUNDARY
    assert report['actuation_enabled'] is False
