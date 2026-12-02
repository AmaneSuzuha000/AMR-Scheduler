"""Closure Regression, Step-by-Step Parity, Adversarial Shield, and Platform Asset Tests."""

from __future__ import annotations

import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.platform import get_asset_contract, list_registered_assets, verify_all_assets_ready
from experiments.carl_decision_value.uncertainty_suite import UncertaintySpec
from experiments.carl_decision_value.unseen_topologies import build_scale_b_continuous_map
from experiments.cpsa_adaptive_traffic.reproducibility_and_safety import build_exogenous_trajectory
from experiments.cpsa_scientific_attribution.foundation_manifest import verify_manifest_unchanged
from experiments.ea_cpsipp_closure import assert_adaptive_non_blind, get_peak_rss_mb
from experiments.ea_cpsipp_closure.ea_cpsipp_attribution import ClosureAttrSim
from experiments.ea_cpsipp_closure.evidence_refresh import (
    run_adversarial_shield_regression,
    run_stepwise_differential_audit,
)
from experiments.ea_cpsipp_closure.realtime_ea_scale import RealtimeEACPSIPPSim


def test_closure_platform_assets_and_frozen_integrity() -> None:
    ok, drifted = verify_manifest_unchanged()
    assert ok, f"Task 0 frozen manifest drifted: {drifted}"
    ready = verify_all_assets_ready()
    assert ready["task0_manifest_intact"] is True
    assert ready["dll_exists"] is True
    assert ready["rawsimo_live_csproj_exists"] is True
    assert ready["rawsimo_native_csproj_exists"] is True
    assert ready["registered_count"] == 6
    assert "rawsimo_live_console" in ready["asset_ids"]
    assert "rawsimo_native_backend" in ready["asset_ids"]
    for aid in list_registered_assets():
        spec = get_asset_contract(aid)
        assert spec.version and spec.safety_invariants
    for bsd in range(8001, 8011):
        with pytest.raises(PermissionError):
            assert_adaptive_non_blind(bsd)
    assert get_peak_rss_mb() > 10.0


def test_stepwise_differential_parity_0diff() -> None:
    st = run_stepwise_differential_audit()
    assert st["exact_parity_ok"] is True
    assert st["max_pos_diff_m"] < 1e-11
    assert st["max_vel_diff_mps"] < 1e-11
    assert st["comp_tick_mismatch_count"] == 0
    assert st["min_clear_abs_diff_m"] < 1e-9


def test_adversarial_shield_delay_regression() -> None:
    adv = run_adversarial_shield_regression()
    assert adv["old_margin_violated"] is True
    assert adv["hardened_safe"] is True
    assert adv["py_rs_diff"] < 1e-11


def test_wait_cost_pareto_and_realtime_filtered_exec() -> None:
    mp = build_scale_b_continuous_map(16)
    sp = UncertaintySpec("U5_Coupled", "U5", heterogeneous=True, info_delay_s=0.8, cmd_delay_s=0.4, service_mean_s=2.8, service_cv=0.6)
    exo = build_exogenous_trajectory("ScaleB_16", sp, 6301, 16, 32, 25.0, 0.16)
    for cls, mech in ((ClosureAttrSim, "H3_TV_SIPP_Pareto"), (RealtimeEACPSIPPSim, "H4b_FilteredExec")):
        sim = cls(mp, mech, sp, exo, n_robots=12, n_tasks=16, horizon_s=25.0, seed=6301, robust_safety=True)
        res = sim.run_episode(sim.build_controller(), controller_name=f"ClosureTest_{mech}")
        assert res.zero_collisions is True
        assert sim.plan_calls_total > 0
        assert sim.expansions_total > 0


def test_rawsimo_native_backend_config_variants(tmp_path: pathlib.Path) -> None:
    """Verify native RAWSimO.Core RMFS config builder emits valid XML for all 7 benchmark methods."""
    import xml.etree.ElementTree as ET
    from experiments.ea_cpsipp_closure.rawsimo_native_backend import BASELINE_METHODS, _make_variant_configs

    assert len(BASELINE_METHODS) == 7
    for method in BASELINE_METHODS:
        lay, xsett, xconf = _make_variant_configs(
            work_dir=tmp_path, method=method, bot_count=28, duration_s=600.0
        )
        assert ET.parse(lay).getroot().findtext("BotCount") == "28"
        assert ET.parse(xsett).getroot().findtext("SimulationDuration") == "600"
        pp_el = ET.parse(xconf).getroot().find("PathPlanningConfig")
        assert pp_el is not None
        assert pp_el.attrib.get("{http://www.w3.org/2001/XMLSchema-instance}type", "").endswith("Configuration")

