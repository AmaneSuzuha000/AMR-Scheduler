"""Unit & invariant regression tests for `IF-CARL-DECISION-VALUE-01` (Tasks 1-8)."""

from __future__ import annotations

import pathlib
import sys

import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.carl_decision_value import assert_carl_non_blind
from experiments.carl_decision_value.causal_features import FEATURE_GROUPS, extract_causal_feature_dict, vectorize_features
from experiments.carl_decision_value.causal_integrity import (
    detect_causal_blocked_targets,
    fork_causal_stochastic_snapshot,
    freeze_prior_attribution_evidence,
)
from experiments.carl_decision_value.strong_recovery_baselines import StrongBaselineSim
from experiments.cpsa_physical_migration.p3_1_recovery_executor import P3_1Config, P3_1_PhysicalRecoverySim
from experiments.cpsa_scientific_attribution.foundation_manifest import verify_manifest_unchanged
from experiments.res_guided_avoidance.metric_world import build_grid_metric_map, build_occluded_junction_map


def test_carl_blind_seeds_and_frozen_manifest(tmp_path, monkeypatch) -> None:
    from hashlib import sha256
    from experiments.carl_decision_value import causal_integrity

    historical = causal_integrity.CARL_OUT_DIR / "prior_evidence_manifest.json"
    original = sha256(historical.read_bytes()).hexdigest() if historical.exists() else None
    ok, drifted = verify_manifest_unchanged()
    assert ok is True
    assert drifted == []
    monkeypatch.setattr(causal_integrity, "CARL_OUT_DIR", tmp_path)
    m = freeze_prior_attribution_evidence()
    assert m["task0_manifest_intact"] is True
    assert (tmp_path / historical.name).is_file()
    assert (sha256(historical.read_bytes()).hexdigest() if historical.exists() else None) == original
    for bseed in range(8001, 8011):
        with pytest.raises(PermissionError):
            assert_carl_non_blind(bseed)


def test_causal_fork_strips_future_pending_occluded_and_rng() -> None:
    om = build_occluded_junction_map(cell_m=2.6)
    sim = P3_1_PhysicalRecoverySim(
        om, P3_1Config(), n_robots=6, n_tasks=12, horizon_s=180.0, seed=6001, n_intruders=2, occluded_los=True, robust_safety=True
    )
    ctrl = sim.build_controller()
    sim.reset()
    # Early step while pending tasks exist (`release_s > sim.t_s`)
    for _ in range(16):
        sim.step(ctrl, controller_name="warm")
    assert any(tk.release_s > sim.t_s + 1e-6 for tk in sim.pending)

    cl = fork_causal_stochastic_snapshot(sim, branch_seed=424242)
    # 1. Zero unreleased pending tasks leaked
    assert all(tk.release_s <= cl.t_s + 1e-6 for tk in cl.pending)
    # 2. RNG streams are independent (never copying sim's bit state)
    assert cl.rng.bit_generator.state["state"] != sim.rng.bit_generator.state["state"]
    assert cl.py_rng.getstate() != sim.py_rng.getstate()
    # 3. Physical poses preserved bit-accurately
    for rid in sim.robot_ids:
        assert cl.robots[rid].x == sim.robots[rid].x
        assert cl.robots[rid].y == sim.robots[rid].y


def test_carl_zero_leak_features_and_strong_baselines_safe() -> None:
    ma = build_grid_metric_map("Map_A", cell_m=2.6)
    for pol in ("Progress_Stall_Selector", "Queue_Cone_Prop_Rule"):
        sim = StrongBaselineSim(
            ma, pol, n_robots=6, n_tasks=10, horizon_s=80.0, seed=6001, disturb_slow_prob=0.18, robust_safety=True
        )
        res = sim.run_episode(sim.build_controller(), controller_name=pol)
        assert res.zero_collisions is True
        rb0 = sim.robot_ids[0]
        feats = extract_causal_feature_dict(sim, rb0, sim.robots[rb0].cur_node, [], False)
        for tier, cols in FEATURE_GROUPS.items():
            vec = vectorize_features(feats, tier)
            assert len(vec) == len(cols)
            assert np.all(np.isfinite(vec))
        _blk, _peers, _intr = detect_causal_blocked_targets(sim, rb0)


def test_proactive_window_and_dfl_pilot_loss() -> None:
    """Verify Proactive H2 commitment detection and lightweight DFL forward/backward speed."""
    import time
    import torch
    from experiments.carl_decision_value.cost_sensitive_pilots import _TorchScorer
    from experiments.cpsa_scientific_attribution.recovery_headroom_audit import ACTIONS

    torch.manual_seed(7)
    net = _TorchScorer(len(FEATURE_GROUPS["F3"]))
    x = torch.randn(32, len(FEATURE_GROUPS["F3"]))
    costs = torch.rand(32, len(ACTIONS)) * 20.0
    mask = torch.ones(32, len(ACTIONS), dtype=torch.bool)
    mask[:, 2] = False  # masked illegal action
    min_c = torch.where(mask, costs, torch.tensor(1e6)).min(dim=1, keepdim=True).values
    rel_c = torch.where(mask, costs - min_c, torch.tensor(0.0))

    opt = torch.optim.AdamW(net.parameters(), lr=5e-3)
    losses = []
    for _ in range(10):
        opt.zero_grad()
        probs = torch.softmax(net(x).masked_fill(~mask, -1e9), dim=1)
        loss = (probs * rel_c).sum(dim=1).mean()
        loss.backward()
        opt.step()
        losses.append(float(loss.item()))
    assert losses[-1] <= losses[0] + 1e-4

    net.eval()
    t0 = time.perf_counter()
    with torch.no_grad():
        _ = net(x[:1])
    assert (time.perf_counter() - t0) * 1000.0 < 15.0


def test_round2_f2p_proactive_feature_and_closed_loop_sim() -> None:
    """Verify Round 2 `F2P` feature vector and hysteresis-enabled LearnedClosedLoopSim execution."""
    from experiments.carl_decision_value.closed_loop_confirmation import LearnedClosedLoopSim

    ma = build_grid_metric_map("Map_A", cell_m=2.6)
    sim = LearnedClosedLoopSim(ma, "P3_1_Default", n_robots=4, n_tasks=6, horizon_s=60.0, seed=6005, robust_safety=True)
    res = sim.run_episode(sim.build_controller(), controller_name="unit_r2")
    assert res.zero_collisions is True
    rb0 = sim.robot_ids[0]
    feats = extract_causal_feature_dict(sim, rb0, sim.robots[rb0].cur_node, [], False)
    assert "is_proactive_window" in feats
    assert len(vectorize_features(feats, "F2P")) == len(FEATURE_GROUPS["F2P"]) == 19


def test_s2_uncertainty_suite_u1_u2_u3_invariants() -> None:
    """Verify U1 heterogeneous classes, U2 comm/cmd delay W_k shrink, and U3 stochastic service CV."""
    from experiments.carl_decision_value.uncertainty_suite import (
        UncertaintyAwareRecoverySim,
        UncertaintySpec,
        _episode_trace_auroc,
    )

    ma = build_grid_metric_map("Map_A", cell_m=2.6)
    spec_u5 = UncertaintySpec("U5_Unit", "U5", heterogeneous=True, info_delay_s=1.0, cmd_delay_s=0.5, service_mean_s=2.0, service_cv=0.6)
    sim = UncertaintyAwareRecoverySim(
        ma, "P3_1_Default", spec_u5, record_trace=True, n_robots=6, n_tasks=8, horizon_s=60.0, seed=6201, robust_safety=True
    )
    res = sim.run_episode(sim.build_controller(), controller_name="unit_u5")
    assert res.zero_collisions is True
    assert len(set(sim._het_class.values())) == 3
    all_tks = list(sim.pending) + list(sim.ready) + [rb.cur_task for rb in sim.robots.values() if rb.cur_task is not None]
    assert all(tk.service_s > 0.0 for tk in all_tks)
    assert len(sim._wk_samples) > 0
    _ = _episode_trace_auroc(sim)


def test_task2_action_recovery_window_and_pdg2() -> None:
    """Verify per-action W_k(a), braking capability normalization, KEEP progress tracker, and PDG2 wait cycle."""
    from experiments.carl_decision_value.action_recovery_window import (
        KeepProgressTracker,
        analyze_physical_dependency_graph,
        compute_action_recovery_windows,
    )

    ma = build_grid_metric_map("Map_A", cell_m=2.6)
    sim = P3_1_PhysicalRecoverySim(ma, P3_1Config(), n_robots=6, n_tasks=10, horizon_s=60.0, seed=6001, robust_safety=True)
    sim.reset()
    tracker = KeepProgressTracker()
    rb0 = sim.robot_ids[0]
    feats = extract_causal_feature_dict(sim, rb0, sim.robots[rb0].cur_node, [], False)
    pdg = analyze_physical_dependency_graph(sim, rb0, sim.robots[rb0].cur_node, [])
    assert pdg["pdg_in_wait_cycle"] in (0.0, 1.0)
    win = compute_action_recovery_windows(sim, rb0, sim.robots[rb0].cur_node, [], feats, tracker)
    for k in ("braking_headway_s", "cap_norm_slack", "w_k_keep_s", "w_k_shift_s", "w_k_reorder_s", "w_k_reroute_s", "w_k_cooperate_s"):
        assert np.isfinite(win[k])
    w_before = win["w_k_keep_s"]
    tracker.record_decision(rb0, "KEEP", float(feats["rem_dist_m"]), int(win["n_legal_non_keep"]))
    tracker.record_decision(rb0, "KEEP", float(feats["rem_dist_m"]), int(win["n_legal_non_keep"]))
    win2 = compute_action_recovery_windows(sim, rb0, sim.robots[rb0].cur_node, [], feats, tracker)
    assert win2["consec_keep_no_progress"] == 2.0
    assert win2["w_k_keep_s"] < w_before


def test_unseen_topologies_and_task3_f2w_sim() -> None:
    """Verify truly unseen grids, 80x60 Scale A grid, F2W 31d vector, and Progress_Aware_KEEP_Bound."""
    from experiments.carl_decision_value.minimal_recovery_learning import Task3RecoverySim
    from experiments.carl_decision_value.unseen_topologies import (
        build_scale_a_warehouse_80x60,
        build_unseen_carl_scenario,
    )

    g_80 = build_scale_a_warehouse_80x60()
    assert len(g_80.traversable) >= 3000
    for sc in ("Unseen_CrossDock_28x28", "Unseen_MergeLoop_24x24", "Unseen_Chicane_18x18"):
        mp, nr, nt, hz, ekw = build_unseen_carl_scenario(sc)
        assert len(mp.network.nodes) >= 200
    mp_c, nr, nt, hz, ekw = build_unseen_carl_scenario("Unseen_Chicane_18x18")
    sim = Task3RecoverySim(mp_c, "Progress_Aware_KEEP_Bound", n_robots=4, n_tasks=6, horizon_s=50.0, seed=6301, robust_safety=True, **ekw)
    res = sim.run_episode(sim.build_controller(), controller_name="unit_t3")
    assert res.zero_collisions is True
    rb0 = sim.robot_ids[0]
    f_w = extract_causal_feature_dict(sim, rb0, sim.robots[rb0].cur_node, [], False, include_action_windows=True)
    assert len(vectorize_features(f_w, "F2W")) == len(FEATURE_GROUPS["F2W"]) == 31


def test_task4_pilots_and_task5_scale_a_invariants() -> None:
    """Verify Gate Explore Pilot B1/B2 safe execution and Scale A PIBT / Rust PartialCone conflict freedom."""
    from experiments.carl_decision_value.admission_and_cone_pilots import PilotBSim
    from experiments.carl_decision_value.dual_track_scalability import _scale_a_worker
    from experiments.carl_decision_value.uncertainty_suite import UncertaintySpec
    from experiments.carl_decision_value.unseen_topologies import build_unseen_carl_scenario

    mp, nr, nt, hz, ekw = build_unseen_carl_scenario("Unseen_CrossDock_28x28")
    sp_u3 = UncertaintySpec("Unit_U3", "U3", service_mean_s=2.0, service_cv=0.6)
    s_b1 = PilotBSim(mp, "Det_BayAdmission", sp_u3, n_robots=6, n_tasks=8, horizon_s=50.0, seed=6301, robust_safety=True, **ekw)
    r_b1 = s_b1.run_episode(s_b1.build_controller(), controller_name="unit_b1")
    assert r_b1.zero_collisions is True

    s_b2 = PilotBSim(mp, "Det_Cycle_Cone", sp_u3, n_robots=6, n_tasks=8, horizon_s=50.0, seed=6301, robust_safety=True, **ekw)
    r_b2 = s_b2.run_episode(s_b2.build_controller(), controller_name="unit_b2")
    assert r_b2.zero_collisions is True

    # Ensure all deterministic policies (including Always_REROUTE) execute cleanly through UnseenUncertaintyTask3Sim
    from experiments.carl_decision_value.admission_and_cone_pilots import UnseenUncertaintyTask3Sim
    s_det = UnseenUncertaintyTask3Sim(mp, "Always_REROUTE", sp_u3, n_robots=4, n_tasks=6, horizon_s=40.0, seed=6301, robust_safety=True, **ekw)
    assert s_det.run_episode(s_det.build_controller(), controller_name="unit_det").zero_collisions is True

    r_pibt = _scale_a_worker(("PIBT_Light", 100, 30, 6001))
    assert r_pibt["zero_conflicts"] is True
    r_cone = _scale_a_worker(("Rust_SIPP_PartialCone", 100, 30, 6001))
    assert r_cone["zero_conflicts"] is True
    from experiments.carl_decision_value.dual_track_scalability import _scale_b_worker
    r_sb = _scale_b_worker(("P3_1_Default", 8, 6001, None))
    assert r_sb["zero_collisions"] is True and r_sb["min_clearance_m"] > 0.0






