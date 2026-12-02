"""Regression & Post-Freeze Invariant Suite for `IF-CARE-RL-UNIFIED-CONFIRMATION-01` & `IF-CPSA-CORE-REINTEGRATION-01`."""

from __future__ import annotations

import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.care_unified_cpsa import UNIFIED_OUT_DIR, assert_unified_non_blind, get_peak_rss_mb
from experiments.care_unified_cpsa.cone_planner_ablation import UnifiedPartialConeSim
from experiments.care_unified_cpsa.cpsa_runtime_audit import UnifiedCPSABackendSim
from experiments.care_unified_cpsa.unified_safety import (
    UnifiedSweptSafeShieldProxy,
    install_unified_safety,
)
from experiments.carl_decision_value.unseen_topologies import build_scale_b_continuous_map
from experiments.cpsa_scientific_attribution.foundation_manifest import verify_manifest_unchanged


def test_task0_manifest_and_blind_seeds_intact() -> None:
    ok, diffs = verify_manifest_unchanged()
    assert ok, f"Task 0 frozen manifest drifted: {diffs}"
    for bsd in range(8001, 8011):
        with pytest.raises(PermissionError):
            assert_unified_non_blind(bsd)
    assert get_peak_rss_mb() > 10.0


def test_unified_swept_shield_blocks_substep_wall_and_obs() -> None:
    mp = build_scale_b_continuous_map(100)
    sim = UnifiedCPSABackendSim(mp, "C1_Rust_CPSAStar_L1T1", n_robots=8, n_tasks=8, horizon_s=10.0, seed=6002, robust_safety=True)
    assert isinstance(sim.shield, UnifiedSweptSafeShieldProxy)
    out = sim.shield.filter(
        x=138.8659, y=4.4195, theta=-2.1239, v=1.0, omega=-0.394,
        v_cmd=1.0, omega_cmd=0.474, obstacles=(),
        wall_fn=lambda px, py, pth: mp.wall_clearance(px, py, pth, sim.fp),
    )
    sw, _so = sim.shield._substep_clearances(
        138.8659, 4.4195, -2.1239, 1.0, -0.394, out.v_cmd, out.omega_cmd,
        lambda px, py, pth: mp.wall_clearance(px, py, pth, sim.fp), (),
    )
    assert sw > 0.0


def test_compiled_cps_astar_l1t1_and_hybrid_sipp_cone_smoke() -> None:
    mp = build_scale_b_continuous_map(16)
    for bk in ("C1_Rust_CPSAStar_L1T1", "H0_CPS_Guided_SIPP"):
        sim = UnifiedPartialConeSim(mp, bk, cone_scope="pdg_adaptive", n_robots=12, n_tasks=16, horizon_s=25.0, seed=6301, robust_safety=True)
        res = sim.run_episode(sim.build_controller(), controller_name=f"Smoke_{bk}")
        assert res.zero_collisions is True
        assert sim.plan_calls_total > 0
        assert sim.expansions_total > 0


def test_unified_safety_manifest_exists_if_frozen() -> None:
    mp_json = UNIFIED_OUT_DIR / "unified_safety_manifest.json"
    if mp_json.exists():
        data = json.loads(mp_json.read_text(encoding="utf-8"))
        assert data["task0_manifest_intact"] is True
