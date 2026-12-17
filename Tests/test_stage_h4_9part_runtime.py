"""H4 acceptance gate for the live serialized nine-part runtime bridge."""

from __future__ import annotations

from math import isclose

import pytest

from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.rf_mars.workshop_v2_100agv import workshop_100v2_charger_resources
from amr_sched.unified_runtime.physical_9part_runtime import (
    Physical9PartConfig,
    compute_9part_capacity_bounds,
    run_9part_physical_simulation,
)
from amr_sched.unified_runtime.physical_bom import BatchingContract, expected_legs_for_wagon
from amr_sched.unified_runtime.r3_runtime import R3Config
from amr_sched.unified_runtime.scenario_loader import load_scenario
from amr_sched.unified_runtime.subline_tracker import SublineTracker


def require(condition: bool, message: str) -> None:
    """Keep every check active under ``python -O``."""
    if not condition:
        raise AssertionError(message)


def _workload(count: int) -> Workload:
    return Workload(tuple(
        WagonSpec(index, index * 30, 600, (1600, 1350, 1050, 750), 720)
        for index in range(count)
    ))


def _clean_physical(report, wagons: int, legs: int) -> None:
    require(report.wagons_inducted == wagons, "not every workload wagon was inducted")
    require(report.wagons_completed == wagons, "serialized lifecycle did not close")
    require(report.expected_legs_count == legs, "incorrect independent expected denominator")
    require(report.released_legs_count == legs, "not every expected leg was released")
    require(report.verified_agv_legs_count == legs, "not every real AGV delivery was verified")
    require(report.agv_required_coverage_pct == 100.0, "BOM coverage is incomplete")
    require(report.ownership_violations == (), f"ownership violations: {report.ownership_violations}")
    require(report.genealogy_violations == (), f"genealogy violations: {report.genealogy_violations}")
    require(report.unmatched_parts == (), f"unmatched parts: {report.unmatched_parts}")
    require(report.collisions == 0, "physical collision detected")
    require(report.exclusive_violations == 0, "exclusive reservation violation detected")
    require(report.deadlocks == 0, "deadlock detected")
    require(
        report.wms_deducted_consumables == {"bearing": 16, "seal": 16, "brake_shoe": 16},
        f"incorrect exact nine-part consumable deduction: {report.wms_deducted_consumables}",
    )
    nested = report.subline_reconciliation["physical_bom_reconciliation"]
    require(nested["expected_legs_count"] == legs, "tracker denominator differs from demand ledger")
    require(nested["verified_agv_legs_count"] == legs, "tracker delivery evidence is incomplete")


@pytest.fixture(scope="module")
def single_part_report():
    return run_9part_physical_simulation(
        "Workshop-F-100v2",
        _workload(4),
        Physical9PartConfig(
            batching_contract="single_part",
            process_topology_mode="nested_blocks",
            fleet_size=20,
        ),
    )


@pytest.fixture(scope="module")
def batched_report():
    return run_9part_physical_simulation(
        "Workshop-F-100v2",
        _workload(4),
        Physical9PartConfig(
            batching_contract="legal_carrier_batched",
            process_topology_mode="nested_blocks",
            fleet_size=20,
        ),
    )


def test_9part_single_part_18legs_closed_loop_workshop_100v2(single_part_report) -> None:
    require(single_part_report.legs_per_wagon == 18, "single-part contract is not 18 legs/wagon")
    _clean_physical(single_part_report, 4, 72)
    require(len(single_part_report.wagon_records) == 4, "missing per-wagon audit records")
    require(
        single_part_report.to_dict()["bom_granularity"] == "per_instance_9part",
        "report is not JSON-safe serialized-nine-part evidence",
    )


def test_9part_legal_carrier_batched_12legs_closed_loop_workshop_100v2(batched_report) -> None:
    require(batched_report.legs_per_wagon == 12, "legal carrier batching is not 12 legs/wagon")
    _clean_physical(batched_report, 4, 48)


def test_9part_with_r3_charging_on_workshop_100v2() -> None:
    scenario = load_scenario("Workshop-F-100v2")
    chargers = workshop_100v2_charger_resources(scenario)
    require(len(chargers) == 16, "authored workshop must expose exactly 16 chargers")
    r3 = R3Config(
        enabled=True,
        charger_resources=chargers,
        book_charger_trips=True,
        enforce_battery_availability=True,
    )
    report = run_9part_physical_simulation(
        scenario,
        _workload(3),
        Physical9PartConfig(fleet_size=20, enable_r3_charging=True, r3_config=r3),
    )
    require(report.wagons_completed == 3, "R3 run did not complete all three wagons")
    require(report.expected_legs_count == 54, "R3 run has wrong expected demand")
    require(report.verified_agv_legs_count == 54, "R3 run has incomplete delivery evidence")
    require(report.agv_required_coverage_pct == 100.0, "R3 run has incomplete BOM coverage")
    require(report.collisions == 0, "R3 run detected a collision")
    require(report.exclusive_violations == 0, "R3 run detected an exclusive violation")
    require(report.deadlocks == 0, "R3 run detected a deadlock")
    battery = report.battery_summary
    require(battery is not None, "R3 battery summary was not captured")
    require(battery["soc_floor_breaches"] == 0, "R3 SoC floor was breached")
    require(tuple(battery["chargers"]) == chargers, "R3 did not use the 16 explicit chargers")
    require(battery["charger_booking_failures"] == 0, "R3 charger booking failed")


def test_subline_tracker_expected_bom_denominator_independence_and_snapshot() -> None:
    legacy = SublineTracker()
    legacy_before = legacy.to_dict()
    require("physical_bom_reconciliation" not in legacy_before, "default output shape changed")
    require(legacy.to_dict() == legacy_before, "carset_aggregate KPI values changed without activity")

    tracker = SublineTracker()
    legs = expected_legs_for_wagon(7, BatchingContract.single_part())
    require(tracker.register_expected_bom_legs(7, legs) == 18, "did not pre-register 18 legs")
    for leg in legs:
        tracker.record_bom_leg_released(leg.leg_key, job_id=f"job:{leg.leg_key}", time_s=1.0)
    for leg in legs[:-1]:
        tracker.record_bom_leg_delivered(
            leg.leg_key,
            job_id=f"job:{leg.leg_key}",
            carrier_id="AGV:9",
            time_s=2.0,
            part_ids=leg.part_ids,
        )
    saved = tracker.snapshot()
    reconciliation = tracker.to_dict()["physical_bom_reconciliation"]
    require(reconciliation["expected_legs_count"] == 18, "expected denominator came from deliveries")
    require(reconciliation["released_legs_count"] == 18, "release count mismatch")
    require(reconciliation["verified_agv_legs_count"] == 17, "verified count mismatch")
    require(reconciliation["missing_unreleased_legs_count"] == 0, "released leg marked unreleased")
    require(reconciliation["outstanding_legs_count"] == 1, "undelivered leg disappeared")
    require(
        isclose(reconciliation["agv_required_coverage_pct"], 100.0 * 17.0 / 18.0, abs_tol=1e-12),
        "independent 17/18 coverage is incorrect",
    )
    last = legs[-1]
    tracker.record_bom_leg_delivered(
        last.leg_key,
        job_id=f"job:{last.leg_key}",
        carrier_id="AGV:9",
        time_s=3.0,
    )
    require(tracker.to_dict()["physical_bom_reconciliation"]["agv_required_coverage_pct"] == 100.0,
            "positive control did not reach full coverage")
    tracker.restore(saved)
    require(tracker.snapshot() == saved, "snapshot/restore did not preserve all BOM state")
    restored = SublineTracker()
    restored.restore(saved)
    require(restored.to_dict() == tracker.to_dict(), "fresh restored tracker differs")
    require(
        isclose(
            restored.to_dict()["physical_bom_reconciliation"]["agv_required_coverage_pct"],
            100.0 * 17.0 / 18.0,
            abs_tol=1e-12,
        ),
        "restore changed independent coverage",
    )
    require(legacy.to_dict() == legacy_before, "legacy tracker was coupled to nine-part state")


def test_9part_capacity_bounds_identifies_bottleneck_and_50_wagon_feasibility() -> None:
    all_single = {stage: 1 for stage in (
        "disassembly", "bogie_disassemble", "bogie_core", "bogie_reassemble",
        "wheelset", "coupler", "brake_valve", "assembly",
    )}
    bound16 = compute_9part_capacity_bounds(all_single, shift_hours=16)
    require(bound16["open_seconds"] == 57600.0, "16-hour calendar is wrong")
    require(bound16["bottleneck_stage"] == "wheelset", "16-hour bottleneck is not wheelset")
    require(bound16["bottleneck_wagons_per_shift"] == 12, "wheelset ceiling is not exact")
    require(bound16["stage_ceilings_wagons"]["bogie_core"] == 48, "bogie-core ceiling is wrong")
    require(bound16["stage_ceilings_wagons"]["coupler"] == 48, "coupler ceiling is wrong")
    # The core (600 s) and wheelsets (1140 s each) share a fork and join.
    ideal_s = 600 + 300 + max(600, 1140) + 300 + 600
    require(bound16["minimum_single_wagon_turnaround_s"] == ideal_s, "parallel operations were serialized")
    minimum16 = bound16["minimum_bay_vector_for_50_wagons"]
    require(minimum16["wheelset"] == 4, "50 wagons/16h requires four wheelset slots")
    require(minimum16["bogie_core"] == 2, "50 wagons/16h requires two bogie-core slots")
    require(minimum16["coupler"] == 2, "50 wagons/16h requires two coupler slots")
    require(not bound16["target_feasible_with_input"], "single-slot vector falsely meets 50/day")
    feasible16 = compute_9part_capacity_bounds(minimum16, shift_hours=16)
    require(feasible16["target_feasible_with_input"], "minimum 16-hour vector is not feasible")
    require(feasible16["additional_bays_required"] == 0, "feasible vector requests expansion")

    bound24 = compute_9part_capacity_bounds(all_single, shift_hours=24,
                                            batching_contract="legal_carrier_batched")
    require(bound24["open_seconds"] == 86400.0, "24-hour calendar is wrong")
    require(bound24["legs_per_wagon"] == 12, "capacity contract lost legal batching")
    require(bound24["stage_ceilings_wagons"]["wheelset"] == 18, "24-hour wheelset ceiling is wrong")
    require(bound24["minimum_bay_vector_for_50_wagons"]["wheelset"] == 3,
            "50 wagons/24h requires three wheelset slots")
    require(all(value == 1 for stage, value in bound24["minimum_bay_vector_for_50_wagons"].items()
                if stage != "wheelset"), "24-hour minimum vector over-expands a stage")
    require(compute_9part_capacity_bounds(
        bound24["minimum_bay_vector_for_50_wagons"], shift_hours=24,
    )["target_feasible_with_minimum_vector"], "24-hour minimum vector is infeasible")
