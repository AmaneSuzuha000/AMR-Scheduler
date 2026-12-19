"""Stage J CLI planning and one real small physical execution."""
from __future__ import annotations

import argparse
import json
from dataclasses import fields
from pathlib import Path

import pytest

from amr_sched.unified_runtime.physical_9part_runtime import Physical9PartReport
from tools.stage_j.run_stage_j import (
    LATENCY_MAPPING,
    ROOT,
    StageJError,
    build_stage_config,
    execute_plan_case,
    expand_plan,
    main,
    make_parser,
    normalize_policies,
    timing_profile,
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def test_policy_aliases_actual_names_and_comma_lists() -> None:
    policies, mapping = normalize_policies(["strong,h7", "uok_rh", "strong_decoupled"])
    require(policies == ["strong_decoupled", "h7_m0_bnb", "uok_rh"], f"policy order: {policies}")
    require(mapping["strong"] == "strong_decoupled", "strong alias was not recorded")
    require(mapping["h7"] == "h7_m0_bnb", "h7 alias was not recorded")
    require(mapping["strong_decoupled"] == "strong_decoupled", "actual name was not accepted")
    with pytest.raises(StageJError, match="unsupported policies"):
        normalize_policies(["not-a-policy"])


def test_factors_expands_all_four_cells_and_rejects_single_cell_override() -> None:
    plans = expand_plan(
        suite="factors", policies=["uok_rh"], r3_mode=None, latency_mode=None,
        timing="T1_industry_timing", full=False, seed=7,
    )
    cells = [(row["r3_mode"], row["latency_mode"]) for row in plans]
    require(cells == [("off", "zero"), ("off", "measured"), ("on", "zero"), ("on", "measured")],
            f"factor cells: {cells}")
    require(len({row["case_id"] for row in plans}) == 4, "factor case IDs are not unique")
    for kwargs in ({"r3_mode": "off"}, {"latency_mode": "zero"}, {"r3_mode": "on", "latency_mode": "measured"}):
        with pytest.raises(StageJError, match="factors owns"):
            options = {"r3_mode": None, "latency_mode": None, **kwargs}
            expand_plan(
                suite="factors", policies=["uok_rh"], **options,
                timing="T1_industry_timing", full=False, seed=7,
            )


def test_non_factor_defaults_latency_mapping_and_full_settings() -> None:
    plans = expand_plan(
        suite="smoke", policies=["h7_m0_bnb"], r3_mode=None, latency_mode=None,
        timing="F1_default", full=True, seed=11,
    )
    require(plans[0]["r3_mode"] == "off" and plans[0]["latency_mode"] == "zero",
            "single-case defaults drifted")
    require(plans[0]["settings"]["wagons"] == 50 and plans[0]["settings"]["fleet_size"] == 100,
            "--full did not select the standard cohort")
    require(plans[0]["settings"]["horizon_s"] == 86400.0, "--full is not 24h")
    measured = dict(plans[0], latency_mode="measured", full=False)
    config = build_stage_config(measured)
    require(config.decision_latency_mode == LATENCY_MAPPING["measured"] == "measured_wall",
            "measured did not map to the real runtime enum")
    require(config.timing_profile == "F1_default", "sensitivity profile was not retained")


def test_uok_config_preserves_wave4_switches_and_disables_bay_guidance() -> None:
    plan = expand_plan(
        suite="smoke", policies=["uok_rh"], r3_mode="off", latency_mode="zero",
        timing="T1_industry_timing", full=False, seed=3,
    )[0]
    config = build_stage_config(plan)
    require(config.fleet_size == 20 and config.horizon_s == 30000.0, "default is not small smoke")
    require(config.production_order_mode == "legacy", "legacy production order changed")
    require(config.facility_assignment_mode == "balanced", "balanced assignment changed")
    require(config.enable_wms_strict and config.physical_asrs_replenishment,
            "strict WMS/physical ASRS changed")
    require(config.enable_finished_putaway and config.record_concurrency,
            "putaway/concurrency observation changed")
    require(config.uok_rh_config is None,
            "Stage J runner must preserve Stage I engine UOK defaults (100ms/256 evals, bay_guidance=False)")
    from amr_sched.unified_runtime.physical_9part_runtime import _Physical9PartDriver
    from amr_sched.unified_runtime.scenario_loader import load_scenario
    from tools.benchmark_stage_i_100agv import SCENARIO_ID, build_config, build_workload

    stage_i = build_config(policy="uok_rh", smoke=True, r3=False, predictor=False, seed=3)
    require(config == stage_i, "Stage J T1/zero/no-r3 config drifted from Stage I build_config")
    driver = _Physical9PartDriver(
        load_scenario(SCENARIO_ID), build_workload(2, 30000.0, daily_paced=False), config,
    )
    uok_actual = driver.engine._uok_rh_epoch_config(driver.engine.unified_coord_mode, 0)
    require(not uok_actual.enable_bay_guidance and uok_actual.budget_ms == 100.0 and uok_actual.max_evals == 256,
            f"effective UOK config drifted from Stage I Wave 4 defaults: {uok_actual}")


def test_t2_rejection_explains_that_no_t2_exists(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(argparse.ArgumentTypeError) as caught:
        timing_profile("T2")
    require("no T2" in str(caught.value), "T2 error does not explain missing asset")
    parser = make_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["--timing-profile", "T2", "--out-dir", "outside"])
    require("no T2" in capsys.readouterr().err, "CLI stderr omitted the no-T2 explanation")


def test_invalid_repository_output_is_rejected(tmp_path: Path) -> None:
    code = main(["--suite", "smoke", "--policies", "uok_rh", "--out-dir", str(ROOT)])
    require(code == 2, f"repository output returned {code}")
    nested = ROOT / "definitely-not-a-valid-stage-j-output"
    code = main(["--suite", "smoke", "--policies", "uok_rh", "--out-dir", str(nested)])
    require(code == 2 and not nested.exists(), "nested repository output was not rejected cleanly")
    require(tmp_path.resolve() != ROOT.resolve(), "test temporary directory unexpectedly equals repository")


def test_factors_dry_run_cli_persists_plan_without_executing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args, **kwargs):
        raise AssertionError("dry-run executed a physical case")

    monkeypatch.setattr("tools.stage_j.run_stage_j.execute_plan_case", forbidden)
    out = tmp_path / "factors"
    code = main(["--suite", "factors", "--policies", "uok_rh", "--dry-run", "--out-dir", str(out)])
    require(code == 0, f"dry-run returned {code}")
    index = json.loads((out / "index.json").read_text(encoding="utf-8"))
    require(index["schema_version"] == "stage-j.index.v1" and index["status"] == "DRY_RUN",
            "dry-run index schema/status invalid")
    require(index["planned_case_count"] == 4 and index["executed_case_count"] == 0,
            "dry-run matrix/count invalid")
    require(index["latency_mapping"] == LATENCY_MAPPING, "dry-run latency mapping missing")


def test_real_small_physical_smoke_scope_denominator_closure_and_legacy_schema(tmp_path: Path) -> None:
    plan = expand_plan(
        suite="smoke", policies=["uok_rh"], r3_mode="off", latency_mode="zero",
        timing="T1_industry_timing", full=False, seed=20261217,
    )[0]
    case, path = execute_plan_case(plan, {"uok_rh": "uok_rh"}, tmp_path)
    require(path.is_file() and case["status"] == "COMPLETED", f"real smoke failed: {case.get('failure')}")
    require(case["schema_version"] == "stage-j.case.v1" and case["actuation_enabled"] is False,
            "real case schema/actuation scope invalid")
    require(case["clocks"]["fixed_denominator"] == 2 == case["clocks"]["N_A"],
            "small physical denominator is not the actual two orders")
    require(case["clocks"]["N_F"] == 2, "small physical putaway cohort did not close")
    require(case["audits"]["legs"]["expected_count"] == 36,
            "BOM denominator was hard-coded or does not follow 2*18 actual demand")
    require(case["audits"]["legs"]["verified_count"] == 36, "not all actual small BOM legs verified")
    require(case["audits"]["classification"]["industrial_feasibility"] == "UNKNOWN",
            "no-r3 scoped result was promoted to complete industrial feasibility")
    v2 = case["objective_v2"]
    require(v2["evaluation_scope"] == "SCOPED_DIAGNOSTIC" and v2["rank_status"] == "UNAVAILABLE",
            "no-r3 V2 scope/rank was overclaimed")
    require(v2["objective"]["C_ext"] is None, "no-r3 external cost was fabricated")
    constraints = dict(v2["constraint_signature"])
    require(constraints["battery_reserve"] == constraints["charging_capacity"] == "UNKNOWN",
            "no-r3 battery/charging must remain UNKNOWN")
    require(v2["diagnostics"]["unknown_required_constraints"] == [
        "physical_safety_shield", "battery_reserve", "charging_capacity",
    ], f"unexpected no-r3 unknown constraints: {v2['diagnostics']['unknown_required_constraints']}")
    v1_checks = {
        row["name"]: row for row in case["objective_v1"]["feasibility"]["checks"]
    }
    require(constraints == {name: row["status"] for name, row in v1_checks.items()},
            "real V1/V2 constraint signatures do not share the mapped snapshot")
    for name in (
        "inventory_ledger", "custody_traceability", "material_causality", "replenishment_dispatch",
    ):
        row = v1_checks[name]
        require(row["status"] == "PASS" and row["violations"] == 0
                and row["evidence_source"] and row["detail"],
                f"real physical audit did not map {name} to evidenced PASS: {row}")
    require(v1_checks["physical_safety_shield"]["status"] == "UNKNOWN"
            and v2["eligible_for_acceptance"] is False,
            "inactive physical shield was promoted or made acceptance-eligible")
    require(case["objective_v1"]["offered_orders"] == 2,
            "complete report order facts were not adapted into V1")
    windows = case["windows"]
    require(windows["closure_end_s"] > windows["legacy_observed_end_s"],
            f"putaway closure did not extend legacy window: {windows}")
    require(case["concurrency"]["closure"]["window_s"] == [0.0, windows["closure_end_s"]],
            "closure concurrency reused the clipped legacy window")
    require(case["concurrency"]["legacy"]["window_s"] == [0.0, windows["legacy_observed_end_s"]],
            "legacy concurrency window was modified")
    expected_legacy_fields = {field.name for field in fields(Physical9PartReport)} - {"production_order_trace"}
    require(set(case["objective_v1"]["legacy_report"]) == expected_legacy_fields,
            "Physical9PartReport.to_dict() acquired injected Stage J fields")
    on_disk = json.loads(path.read_text(encoding="utf-8"))
    require(on_disk["deterministic_digest"] == case["deterministic_digest"], "case JSON digest changed on write")
