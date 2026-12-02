"""Stage 2 Physical & Operational Coordination Regression Suite."""

from __future__ import annotations

import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_task0_manifest_and_blind_holdout_guards() -> None:
    from amr_sched.platform import get_asset_contract, list_stage2_assets, verify_all_assets_ready
    from experiments.cpsa_scientific_attribution.foundation_manifest import verify_manifest_unchanged
    from experiments.stage2_coordination import STAGE2_BLIND_SEEDS, STAGE2_DEV_SEEDS, assert_stage2_dev_seed

    ok, drifted = verify_manifest_unchanged()
    assert ok, f"Task 0 frozen files drifted: {drifted}"
    ready = verify_all_assets_ready()
    assert ready["task0_manifest_intact"] is True
    assert ready["registered_count"] == 6
    assert ready["stage2_registered_count"] == 4
    for aid in list_stage2_assets():
        spec = get_asset_contract(aid)
        assert spec.version == "2.0.0" and spec.safety_invariants

    for sd in STAGE2_DEV_SEEDS:
        assert assert_stage2_dev_seed(sd) == sd
    for bsd in list(range(8001, 8011)) + list(STAGE2_BLIND_SEEDS):
        with pytest.raises(PermissionError):
            assert_stage2_dev_seed(bsd)


def test_wp0_shield_curve_preservation_contract() -> None:
    from experiments.stage2_coordination.wp0_evidence_audit import verify_shield_curve_preservation

    rows = verify_shield_curve_preservation()
    assert len(rows) == 4
    for row in rows:
        assert row["exact_parity"] is True


def test_wp_motion_controllers_and_corridor_deviations() -> None:
    from experiments.care_unified_cpsa.unseen_statistical_confirmation import build_step6_scenario
    from experiments.cpsa_adaptive_traffic.reproducibility_and_safety import UncertaintySpec, build_exogenous_trajectory
    from experiments.stage2_coordination.motion_controllers import KinematicLimits, m1_curvature_pure_pursuit
    from experiments.stage2_coordination.wp_motion_and_gazebo import FreeSpaceAMRSim

    v_c, w_c = m1_curvature_pure_pursuit(0.0, 0.0, 0.0, 2.0, 1.0, 0.0, 0.85, [], KinematicLimits())
    assert 0.0 < v_c <= 0.85
    assert abs(w_c) > 0.0

    sp = UncertaintySpec("U0_Clean", "U0")
    mp, nr, nt, _hz, ekw = build_step6_scenario("Unseen_MergeLoop_24x24")
    exo = build_exogenous_trajectory("Unseen_MergeLoop_24x24", sp, 6401, nr, nt, 12.0, ekw.get("disturb_slow_prob", 0.16))
    for ma in ("M1_CurvReg_PurePursuit", "M2_Continuous_DWA", "M3_MPPI_TrajOpt", "M4_Curve_RAMP"):
        sim = FreeSpaceAMRSim(mp, "B4b_EA_CPSIPP_Filtered", ma, sp, exo, ssc_hw_m=1.35, n_robots=nr, n_tasks=nt, horizon_s=12.0, seed=6401, robust_safety=True, **ekw)
        ep = sim.run_episode(sim.build_controller(), controller_name=f"test_{ma}")
        assert ep.zero_collisions is True


def test_wp1_rawsimo_coalesced_physics_and_server() -> None:
    from experiments.stage2_coordination.wp1_rawsimo_closed_loop import (
        WP1ClosedLoopPlannerServer,
        _coalesce_route_timings,
        _rawsimo_move_checkpoints,
    )

    # Straight 3m run coalesced across 3 x 1m hops vs single-hop stop-start (2.828s * 3 = 8.485s)
    tot_t, cps = _rawsimo_move_checkpoints(3.0, [1.0, 2.0, 3.0], max_v=1.5, accel=1.0, decel=1.0)
    assert abs(tot_t - 3.5) < 1e-6
    assert cps[0] < 2.0 and abs(cps[-1] - 3.5) < 1e-6

    xy = {0: (0.0, 0.0), 1: (1.0, 0.0), 2: (2.0, 0.0), 3: (2.0, 1.0)}
    arr, turns, runs = _coalesce_route_timings([0, 1, 2, 3], 0.0, 0.0, xy, 1.5, 1.0, 1.0, 2.5, True)
    assert runs == 2
    assert turns[0] == 0.0 and abs(turns[2] - 2.5 / 4.0) < 1e-6
    assert arr[1] < arr[2] < arr[3]

    srv = WP1ClosedLoopPlannerServer(mode="Rust_EA_CPSIPP_NativeFeedback", duration_s=120.0)
    try:
        ack = srv._init_graph({
            "max_velocity": 1.5, "acceleration": 1.0, "deceleration": 1.0,
            "turn_speed": 2.5, "use_acceleration": True, "use_turn_delay": True,
            "nodes": [{"id": i, "x": xy[i][0], "y": xy[i][1]} for i in xy],
            "edges": [{"u": 0, "v": 1, "distance": 1.0}, {"u": 1, "v": 2, "distance": 1.0}, {"u": 2, "v": 3, "distance": 1.0}],
        })
        assert ack["ok"] is True
        resp = srv._handle_plan({
            "current_time": 0.0,
            "failed_reservations": 0,
            "locked_nodes": [],
            "obstacle_nodes": [],
            "fixed_agents": [],
            "stationary_occupants": [{"id": 99, "node": 2, "ready_time": 0.4}],
            "hop_events": [],
            "reached_events": [],
            "fail_events": [{"time": 0.0, "agent_id": 1, "from_node": 0, "to_node": 1, "blocking_node": 1, "blocking_agent": 99, "reason": "OCCUPIED"}],
            "movable_agents": [{
                "id": 1, "next_node": 0, "dest_node": 3, "can_tunnel": True,
                "arrival_time": 0.0, "ready_time": 0.0, "orientation": 0.0,
                "last_fail_from": 0, "last_fail_to": 1, "last_blocking_node": 1, "last_blocking_agent": 99, "last_fail_reason": "OCCUPIED",
                "res_nodes": [],
            }],
        })
        assert "1" in resp["paths"] and len(resp["paths"]["1"]) >= 1
    finally:
        srv.close()


def test_wp3_k_legal_gating_and_wp4_weight_immutability() -> None:
    import numpy as np
    from experiments.stage2_coordination.wp3_learning_coordination import (
        ContCorridorActorCritic,
        SeqCoordActorCritic,
        WP3SeqCoordSim,
    )
    from experiments.care_unified_cpsa.unseen_statistical_confirmation import build_step6_scenario
    from experiments.cpsa_adaptive_traffic.reproducibility_and_safety import UncertaintySpec, build_exogenous_trajectory
    from experiments.stage2_coordination.wp4_track_b_cross_fidelity import snapshot_frozen_track_b_weights

    sp = UncertaintySpec("U0_Clean", "U0")
    mp, nr, nt, _hz, ekw = build_step6_scenario("Unseen_MergeLoop_24x24")
    exo = build_exogenous_trajectory("Unseen_MergeLoop_24x24", sp, 6401, nr, nt, 8.0, ekw.get("disturb_slow_prob", 0.16))
    sim = WP3SeqCoordSim(mp, "B4b_EA_CPSIPP_Filtered", "M0_SpinTurn_Polyline", sp, exo, seq_policy_kind="fifo", n_robots=nr, n_tasks=nt, horizon_s=8.0, seed=6401, robust_safety=True, **ekw)
    # Single legal action K_legal == 1 MUST increment k_legal_eq_1 and skip RL query
    act, _, _ = sim._choose_seq_mode(np.zeros(12, dtype=np.float32), np.array([1, 0, 0, 0, 0], dtype=np.float32))
    assert act == 0 and sim.k_legal_eq_1 == 1 and sim.k_legal_gt_1 == 0

    assert snapshot_frozen_track_b_weights()
    assert SeqCoordActorCritic()( __import__("torch").zeros(2, 12) )[0].shape == (2, 5)
    assert ContCorridorActorCritic()( __import__("torch").zeros(2, 14) )[0].shape == (2, 2)


def test_stage2_deliverables_and_blind_integrity() -> None:
    import json
    from experiments.stage2_coordination import S2_RESULTS_DIR
    from experiments.stage2_coordination.wp3_learning_coordination import CKPT_DIR, TRAIN_SEEDS

    required_files = [
        "wp0_evidence_audit.json",
        "wp_motion_and_gazebo.json",
        "wp1_rawsimo_closed_loop.json",
        "wp3_learning_coordination.json",
        "wp4_track_b_cross_fidelity.json",
        "STAGE2_PREREGISTERED_HYPOTHESES.json",
        "wp5_blind_confirmation.json",
        "STAGE2_FINAL_REPORT.md",
        "wp_stage2_synthesis.png",
    ]
    for fname in required_files:
        assert (S2_RESULTS_DIR / fname).is_file(), f"Missing Stage 2 artifact: {fname}"

    for tsd in TRAIN_SEEDS:
        for prefix in ("wp3_seq_ppo_s", "wp3_seq_ddqn_s", "wp3_cont_m5_ppo_s"):
            assert (CKPT_DIR / f"{prefix}{tsd}.pt").is_file()

    wp4 = json.loads((S2_RESULTS_DIR / "wp4_track_b_cross_fidelity.json").read_text(encoding="utf-8"))
    assert wp4["frozen_file_count"] == 58
    assert wp4["frozen_weights_intact"] is True

    wp5 = json.loads((S2_RESULTS_DIR / "wp5_blind_confirmation.json").read_text(encoding="utf-8"))
    assert wp5["search_zero_col_all"] is True
    assert wp5["motion_zero_col_all"] is True
    assert wp5["rl_zero_col_all"] is True
    assert wp5["rl_mismatch_total"] == 0
    assert wp5["track_b_weights_intact"] is True
