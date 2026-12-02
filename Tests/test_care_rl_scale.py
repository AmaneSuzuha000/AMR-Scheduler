"""Unit, Invariant & Differential Parity Tests for `IF-CARE-RL-PHYSICAL-SCALE-01`."""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.care_rl_scale import CARE_OUT_DIR, assert_care_non_blind, get_peak_rss_mb
from experiments.care_rl_scale.collision_broadphase import (
    FastPhysicalScaleSim,
    _SweptSafeShieldProxy,
    differential_verify_broadphase,
    differential_verify_edge_snapper,
)
from experiments.care_rl_scale.physical_partial_cone import PhysicalPartialConeSim, build_physical_pdg
from experiments.care_rl_scale.scale_evidence_integrity import _run_pibt_audit_worker
from experiments.carl_decision_value.dual_track_scalability import _get_peak_rss_mb
from experiments.carl_decision_value.unseen_topologies import build_scale_b_continuous_map
from experiments.cpsa_scientific_attribution.foundation_manifest import verify_manifest_unchanged


def test_task0_manifest_intact_and_blind_seeds_sealed() -> None:
    ok, diffs = verify_manifest_unchanged()
    assert ok, f"Frozen Task 0 manifest drifted: {diffs}"
    for bsd in range(8001, 8011):
        with pytest.raises(PermissionError):
            assert_care_non_blind(bsd)
    m_path = CARE_OUT_DIR / "recovery_window_scale_manifest.json"
    if m_path.exists():
        data = json.loads(m_path.read_text(encoding="utf-8"))
        assert data["task0_manifest_unchanged"] is True


def test_windows_peak_rss_non_zero() -> None:
    assert get_peak_rss_mb() > 10.0
    assert _get_peak_rss_mb() > 10.0


def test_pibt_bfs_resolves_l1_rack_trap() -> None:
    r_l1 = _run_pibt_audit_worker(("PIBT_Light_L1", 100, 120, 6001))
    r_bfs = _run_pibt_audit_worker(("PIBT_BFS", 100, 120, 6001))
    assert r_l1["zero_conflicts"] is True
    assert r_bfs["zero_conflicts"] is True
    assert r_bfs["completed_tasks"] >= max(20, r_l1["completed_tasks"] * 3)


def test_differential_broadphase_and_edge_snapper_parity() -> None:
    bp = differential_verify_broadphase(n_trials=10, n_robots_list=(64, 100), seed=6401)
    assert bp["missed_collisions"] == 0
    assert bp["parity_ok"] is True
    snap = differential_verify_edge_snapper(n_samples=300, seed=6402)
    assert snap["distance_mismatches"] == 0
    assert snap["snapper_ok"] is True


def test_swept_shield_proxy_blocks_substep_corner_clip() -> None:
    mp = build_scale_b_continuous_map(100)
    sim = FastPhysicalScaleSim(
        mp, "Deterministic_PartialCone", n_robots=10, n_tasks=10, horizon_s=10.0, seed=6002, robust_safety=True
    )
    proxy = sim.shield
    assert isinstance(proxy, _SweptSafeShieldProxy)
    # Exact R_24 pre-collision state reproduced from seed=6002 step 304 -> 305
    out = proxy.filter(
        x=138.8659,
        y=4.4195,
        theta=-2.1239,
        v=1.0,
        omega=-0.394,
        v_cmd=1.0,
        omega_cmd=0.474,
        obstacles=(),
        wall_fn=lambda px, py, pth: mp.wall_clearance(px, py, pth, sim.fp),
    )
    sub_min = proxy._min_sub_wall(
        138.8659, 4.4195, -2.1239, 1.0, -0.394, out.v_cmd, out.omega_cmd,
        lambda px, py, pth: mp.wall_clearance(px, py, pth, sim.fp),
    )
    assert sub_min > 0.0


def test_physical_pdg_and_fast_partial_cone_smoke() -> None:
    mp = build_scale_b_continuous_map(16)
    sim = FastPhysicalScaleSim(
        mp, "Deterministic_PartialCone", n_robots=16, n_tasks=20, horizon_s=20.0, seed=6001, robust_safety=True
    )
    pdg = build_physical_pdg(sim)
    assert len(pdg.occupied_nodes) == 16
    res = sim.run_episode(sim.build_controller(), controller_name="Smoke_FastPartialCone")
    assert res.zero_collisions is True
    assert get_peak_rss_mb() > 10.0
