"""Regression, Zero-Diff Parity, Determinism & Safety Suite for `IF-CPSA-CARE-ADAPTIVE-TRAFFIC-01`."""

from __future__ import annotations

import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.carl_decision_value.uncertainty_suite import UncertaintySpec
from experiments.carl_decision_value.unseen_topologies import build_scale_b_continuous_map
from experiments.cpsa_adaptive_traffic import (
    assert_adaptive_non_blind,
    get_peak_rss_mb,
    stable_str_seed,
)
from experiments.cpsa_adaptive_traffic.ea_cpsipp_attribution import EACPSIPPSim
from experiments.cpsa_adaptive_traffic.native_scale_benchmark import NativeFastScaleSim, run_zero_diff_differential_audit
from experiments.cpsa_adaptive_traffic.reproducibility_and_safety import build_exogenous_trajectory
from experiments.cpsa_scientific_attribution.foundation_manifest import verify_manifest_unchanged


def test_frozen_task0_manifest_and_blind_seeds_strict() -> None:
    ok, diffs = verify_manifest_unchanged()
    assert ok, f"Frozen Task 0 manifest drifted: {diffs}"
    for bsd in range(8001, 8011):
        with pytest.raises(PermissionError):
            assert_adaptive_non_blind(bsd)
    assert stable_str_seed("U5_Coupled") == stable_str_seed("U5_Coupled")
    assert stable_str_seed("U5_Coupled") != stable_str_seed("U0_Clean")
    assert get_peak_rss_mb() > 10.0


def test_exogenous_trajectory_invariance() -> None:
    sp = UncertaintySpec("U5_Coupled", "U5", heterogeneous=True, info_delay_s=0.8, cmd_delay_s=0.4, service_mean_s=2.8, service_cv=0.6)
    e1 = build_exogenous_trajectory("Unseen_AisleGrid_36x32", sp, 6301, 16, 32, 60.0, 0.16)
    e2 = build_exogenous_trajectory("Unseen_AisleGrid_36x32", sp, 6301, 16, 32, 60.0, 0.16)
    assert e1.unc_salt == e2.unc_salt
    assert e1.service_by_task_idx == e2.service_by_task_idx
    assert e1.slow_by_tick_robot == e2.slow_by_tick_robot
    assert e1.het_speed_mult_by_idx == e2.het_speed_mult_by_idx


def test_zero_diff_rust_vs_python_parity() -> None:
    res = run_zero_diff_differential_audit()
    for gc in res["geometry_500x2"]:
        assert gc["max_wall_diff"] < 1e-11
        assert gc["los_diff"] == 0
        assert gc["max_shield_diff"] < 1e-11
    ep = res["closed_loop_parity"]
    assert ep["py_cols"] == [0, 0, 0]
    assert ep["rs_cols"] == [0, 0, 0]
    assert ep["py_comp"] == ep["rs_comp"]
    assert abs(ep["py_min_cl"] - ep["rs_min_cl"]) < 1e-5


def test_ea_cpsipp_and_native_batch_smoke() -> None:
    mp = build_scale_b_continuous_map(16)
    sp = UncertaintySpec("U5_Coupled", "U5", heterogeneous=True, info_delay_s=0.8, cmd_delay_s=0.4, service_mean_s=2.8, service_cv=0.6)
    exo = build_exogenous_trajectory("ScaleB_16", sp, 6301, 16, 32, 25.0, 0.16)
    for mech in ("S0_Orig_SIPP", "H3_TV_SIPP_Pareto", "H4_EA_CPSIPP_Full"):
        sim = NativeFastScaleSim(mp, mech, sp, exo, n_robots=12, n_tasks=16, horizon_s=25.0, seed=6301, robust_safety=True)
        r = sim.run_episode(sim.build_controller(), controller_name=f"Smoke_{mech}")
        assert r.zero_collisions is True
        assert sim.plan_calls_total > 0
        assert sim.expansions_total > 0
