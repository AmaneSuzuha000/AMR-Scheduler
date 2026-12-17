"""Smoke verification for the clean Track H4 benchmark entry point."""

from __future__ import annotations

import json

from tools.benchmark_stage_h4_9part_pareto import main


def require(condition: bool, message: str) -> None:
    """Keep verification active under ``python -O``."""
    if not condition:
        raise AssertionError(message)


def test_benchmark_stage_h4_smoke_in_process(tmp_path) -> None:
    output = tmp_path / "h4_smoke.json"
    require(main(["--smoke", "--out-json", str(output)]) == 0, "benchmark returned nonzero")
    payload = json.loads(output.read_text(encoding="utf-8"))

    bounds = payload["analytical_9part_bounds"]
    require(len(bounds) == 4, "Both shifts and transport contracts are required")
    for row in bounds:
        limit = row["full_release_calendar_bound"]
        # An independent count: 32 starts finish before 16 h; 4 late starts
        # can use the next opening and still fit the three-hour deadline.
        expected = 36 if row["shift_hours"] == 16 else 50
        require(limit["offered"] == 50, "Closed-shift releases were discarded")
        require(limit["within_3h_upper_bound"] == expected, "Calendar upper bound drift")
        require(limit["rules_out_90pct"] == (expected < 45), "Infeasibility certificate drift")

    calendar = payload["calendar_ceiling_audit"]
    require(calendar, "calendar ceiling audit is empty")
    for row in calendar:
        legacy = row["continuous_legacy"]
        mixed = row["mixed_clock_calendar"]
        require(
            mixed["shift_upper_bound"] <= legacy["shift_upper_bound"],
            f"mixed-clock shift bound increased: {row}",
        )
    rows16 = [row for row in calendar if row["shift_hours"] == 16]
    require(rows16, "16-hour calendar rows are missing")
    # The shift certificate and its continuous counterpart coincide over the
    # entirely open [0, shift_end) horizon.  Calendar closures tighten the 3 h
    # deadline certificate after shift end; do not mislabel that as a shift cut.
    require(
        any(
            row["mixed_clock_calendar"]["deadline_upper_bound"]
            < row["continuous_legacy"]["deadline_upper_bound"]
            for row in rows16
        ),
        "16-hour mixed-clock calendar did not strictly tighten any deadline bound",
    )

    analytical = payload["analytical_9part_bounds"]
    require(
        {(row["shift_hours"], row["batching_contract"]) for row in analytical}
        == {
            (hours, contract)
            for hours in (16, 24)
            for contract in ("single_part", "legal_carrier_batched")
        },
        "analytical bound grid is incomplete",
    )
    for row in analytical:
        require(row["bottleneck_stage"] == "wheelset", "wheelset is not the baseline bottleneck")
        require(row["minimum_bay_vector_for_50_wagons"], "minimal bay vector is missing")
        require(row["baseline_ceiling_wagons_per_day"] == 12 if row["shift_hours"] == 16
                else row["baseline_ceiling_wagons_per_day"] == 18,
                "unexpected baseline analytical ceiling")

    runs = payload["closed_loop_pareto_runs"]
    require(runs, "closed-loop smoke grid is empty")
    contracts = {row["batching_contract"] for row in runs}
    require(contracts == {"single_part", "legal_carrier_batched"},
            "both serialized BOM carrier contracts were not evaluated")
    for row in runs:
        kpi = row["delivery_kpis"]
        require(kpi["delivery"]["completed_jobs"] == row["verified_agv_legs_count"], "KPI receipt drift")
        require(kpi["all_required_delivery_elapsed_s"] == kpi["delivery"]["last_delivery_s"] > 0,
                "closed transport scope missing")
        require(kpi["on_time"]["due_bearing_denominator"] == row["expected_legs_count"], "missing dues")
        require(0 < kpi["agv_utilization"] <= 1, "invalid utilization")
        require(kpi["conflict_wait_count"] is not None, "missing causal wait telemetry")
        require(row["collisions"] == 0, "closed-loop collision detected")
        require(row["deadlocks"] == 0, "closed-loop deadlock detected")
        require(row["exclusive_violations"] == 0, "exclusive reservation violation detected")
        require(row["ownership_violations"] == [], "ownership violation detected")
        require(row["genealogy_violations"] == [], "genealogy violation detected")
        require(row["overall_ledger_closed"], "smoke physical lifecycle did not close")
        require(row["agv_required_coverage_pct"] == 100.0, "independent leg coverage is incomplete")
        require(row["completed_cohort_agv_required_coverage_pct"] == 100.0,
                "completed-cohort leg coverage is incomplete")
        expected_wms = {
            sku: 4 * row["total_horizon_completions"]
            for sku in ("bearing", "seal", "brake_shoe")
        }
        require(row["wms_deducted_consumables"] == expected_wms,
                "WMS consumables are not exact 4/4/4 per completed wagon")
        expected_legs = 18 if row["batching_contract"] == "single_part" else 12
        require(row["legs_per_wagon"] == expected_legs, "wrong loaded-leg contract")
        require(row["expected_legs_count"] == row["wagons_inducted"] * expected_legs,
                "independent expected-leg denominator is wrong")
        require(row["verified_agv_legs_count"] == row["expected_legs_count"],
                "verified and expected loaded-leg counts differ")

    require(payload["t2_field_calibration_status"] == "EXTERNAL_DEPENDENCY_NOT_CLAIMED",
            "T2 field calibration was claimed without an external dependency")
