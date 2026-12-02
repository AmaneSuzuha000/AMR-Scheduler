"""Regression tests for `WP1`–`WP3` (`experiments/cpsa_physical_adaptation/`) and Task 0 freeze preservation."""

from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_task0_manifest_still_frozen_after_wp1_wp2_wp3() -> None:
    from experiments.cpsa_scientific_attribution.foundation_manifest import verify_manifest_unchanged

    ok, drifted = verify_manifest_unchanged()
    assert ok, f"Task 0 frozen files modified: {drifted}"


def test_wp1_ladder_configs_cover_fair_adaptation_and_lazy_cpbs() -> None:
    from experiments.cpsa_physical_adaptation.wp1_fair_cpsa_ladder import WP1_SPECS

    required = {
        "B0_CPSA_Default4500",
        "B1a_CPSA_Budget12k",
        "B1b_CPSA_PhysAdapt_Sync",
        "B1c_CPSA_Macro1s_Adapt",
        "B2_CPSA_ExecAware",
        "B3_Orig_SIPP_PhysAdapt",
        "B4a_TV_SIPP_Pareto",
        "B4b_EA_CPSIPP_Filtered",
        "B5_LazyCPBS_ContSIPP",
    }
    assert required.issubset(set(WP1_SPECS.keys()))
    assert WP1_SPECS["B1a_CPSA_Budget12k"]["max_exp"] > WP1_SPECS["B0_CPSA_Default4500"]["max_exp"]
    assert WP1_SPECS["B2_CPSA_ExecAware"]["weight_exec"] is True
    assert WP1_SPECS["B5_LazyCPBS_ContSIPP"]["lazy_cpbs"] is True


def test_wp1_smoke_runs_without_errors() -> None:
    from experiments.care_unified_cpsa.unseen_statistical_confirmation import build_step6_scenario
    from experiments.carl_decision_value.uncertainty_suite import UncertaintySpec
    from experiments.cpsa_adaptive_traffic.reproducibility_and_safety import build_exogenous_trajectory
    from experiments.cpsa_physical_adaptation.wp1_fair_cpsa_ladder import WP1LadderSim

    spec = UncertaintySpec("U5_Coupled", "U5", heterogeneous=True, info_delay_s=0.8, cmd_delay_s=0.4, service_mean_s=2.8, service_cv=0.6)
    mp, nr, nt, _hz, ekw = build_step6_scenario("Unseen_MergeLoop_24x24")
    exo = build_exogenous_trajectory("Unseen_MergeLoop_24x24", spec, 6301, nr, nt, 12.0, ekw.get("disturb_slow_prob", 0.16))
    for arm in ("B1b_CPSA_PhysAdapt_Sync", "B1c_CPSA_Macro1s_Adapt", "B2_CPSA_ExecAware", "B5_LazyCPBS_ContSIPP"):
        sim = WP1LadderSim(mp, arm, spec, exo, n_robots=nr, n_tasks=nt, horizon_s=12.0, seed=6301, robust_safety=True, **ekw)
        res = sim.run_episode(sim.build_controller(), controller_name=f"smoke_{arm}")
        assert res.zero_collisions is True


def test_wp2_trapezoidal_physics_and_server_contract() -> None:
    from experiments.cpsa_physical_adaptation.wp2_rawsimo_traffic_lab import (
        WP2RawsimoPlannerServer,
        _trapezoidal_move_time,
    )

    # Full trapezoid: d=10, v=1.5, a=1.0, dec=1.0 -> ramp=1.5+1.5=3.0s covering 2.25m, remaining 7.75/1.5=5.1667s -> 8.1667s
    t_long = _trapezoidal_move_time(10.0, 1.5, 1.0, 1.0)
    assert abs(t_long - (3.0 + 7.75 / 1.5)) < 1e-6
    # Triangular profile: d=1.0 < 2.25 -> 2*sqrt(1.0) = 2.0s
    t_short = _trapezoidal_move_time(1.0, 1.5, 1.0, 1.0)
    assert abs(t_short - 2.0) < 1e-6

    srv = WP2RawsimoPlannerServer(mode="Rust_EA_CPSIPP_KinSync", duration_s=120.0)
    try:
        assert abs(srv.dt_s - 0.125) < 1e-9
        ack = srv._init_graph({
            "max_velocity": 1.5,
            "acceleration": 1.0,
            "deceleration": 1.0,
            "turn_speed": 2.5,
            "use_acceleration": True,
            "use_turn_delay": True,
            "nodes": [{"id": 0, "x": 0.0, "y": 0.0}, {"id": 1, "x": 2.0, "y": 0.0}],
            "edges": [{"u": 0, "v": 1, "distance": 2.0}],
        })
        assert ack["ok"] is True
    finally:
        srv.close()


def test_wp3_shield_penalized_gate_behavior() -> None:
    from experiments.cpsa_physical_adaptation.wp3_gazebo_dynamics_study import _shield_penalized_speed_mult

    act_close, mult_close = _shield_penalized_speed_mult(1.6, -0.5, 0.8, 1.0, 1, 1)
    assert act_close == 0 and mult_close == 0.0
    act_clear, mult_clear = _shield_penalized_speed_mult(4.0, 0.2, 0.0, 1.1, 0, 0)
    assert act_clear == 2 and mult_clear == 1.0
