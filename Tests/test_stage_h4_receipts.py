"""Focused release-boundary and observed-receipt tests for the H4 physical bridge."""

from __future__ import annotations

import copy
import json

import pytest

from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.unified_runtime.physical_9part_runtime import (
    Physical9PartConfig,
    _Physical9PartDriver,
    run_9part_physical_simulation,
)
from amr_sched.unified_runtime.physical_receipts import reconcile_physical_receipts
from amr_sched.unified_runtime.scenario_loader import load_scenario
from tools.benchmark_stage_h4_9part_pareto import _validate_physical_report


def require(condition: bool, message: str) -> None:
    """Keep checks active under optimized Python."""
    if not condition:
        raise AssertionError(message)


def _wagon(wagon_id: int = 0, release_s: int = 0) -> WagonSpec:
    return WagonSpec(wagon_id, release_s, 1, (2, 4, 2, 1), 1)


def _config(contract: str = "single_part", horizon_s: float = 7000) -> Physical9PartConfig:
    return Physical9PartConfig(
        batching_contract=contract,
        timing_profile="F1_default",
        horizon_s=horizon_s,
        fleet_size=20,
    )


def _driver(workload: Workload, config: Physical9PartConfig) -> _Physical9PartDriver:
    return _Physical9PartDriver(load_scenario("Workshop-F-100v2"), workload, config)


def _audit(driver: _Physical9PartDriver) -> dict:
    completed = [
        wagon for wagon in driver.wagons.values() if wagon.record["completed_s"] is not None
    ]
    cutoff = (
        float(driver.config.horizon_s)
        if driver.completed < len(driver.eligible_wagon_ids)
        else max(float(wagon.record["completed_s"]) for wagon in completed)
    )
    return reconcile_physical_receipts(
        wagon_ids=driver.wagons,
        completed_wagon_ids=(wagon.spec.id for wagon in completed),
        contract=driver.contract,
        facilities_by_wagon={key: getattr(wagon, "facilities") for key, wagon in driver.wagons.items()},
        jobs=driver.engine.jobs,
        job_legs=driver.job_legs,
        event_log=driver.engine.event_log,
        ledger=driver.ledger,
        observation_cutoff_s=cutoff,
    )


def _codes(audit: dict) -> set[str]:
    return {row["code"] for row in audit["discrepancies"]}


@pytest.fixture(scope="module")
def single_run():
    driver = _driver(Workload((_wagon(),)), _config())
    report = driver.run()
    require(report.physical_receipts["valid"], "baseline single-part receipts are invalid")
    return driver, report


@pytest.fixture(scope="module")
def batched_report():
    return run_9part_physical_simulation(
        "Workshop-F-100v2",
        Workload((_wagon(),)),
        _config("legal_carrier_batched"),
    )


@pytest.fixture(scope="module")
def staggered_run():
    driver = _driver(Workload((_wagon(0, 0), _wagon(1, 20000))), _config(horizon_s=30000))
    report = driver.run()
    return driver, report


@pytest.fixture(scope="module")
def open_run():
    driver = _driver(
        Workload((WagonSpec(0, 0, 600, (1600, 1350, 1050, 750), 720),)),
        Physical9PartConfig(horizon_s=1000, fleet_size=20),
    )
    report = driver.run()
    return driver, report


@pytest.fixture
def mutable_single(single_run):
    driver, _ = single_run
    events = list(driver.engine.event_log)
    bindings = dict(driver.job_legs)
    job_fields = {
        job.id: (job.leg_key, job.origin, job.destination) for job in driver.engine.jobs
    }
    yield driver
    driver.engine.event_log[:] = events
    driver.job_legs.clear()
    driver.job_legs.update(bindings)
    for job in driver.engine.jobs:
        job.leg_key, job.origin, job.destination = job_fields[job.id]


def test_staggered_future_release_is_not_lost_and_idle_tail_is_not_advanced(staggered_run) -> None:
    _, report = staggered_run
    require(report.wagons_eligible == 2, "wrong half-open eligible release count")
    require(report.wagons_inducted == 2, "future eligible release was not inducted")
    require(report.wagons_completed == 2, "future eligible release did not complete")
    require(report.wagons_incomplete == 0, "closed run reports an incomplete wagon")
    first, second = report.wagon_records
    require(first["completed_s"] < second["release_s"], "fixture is not widely staggered")
    require(second["completed_s"] <= 30000, "completion exceeded the horizon")
    require(report.observed_end_s == second["completed_s"], "idle tail was included in observation")
    require(report.verified_agv_legs_count == 36, "actual per-wagon receipts were lost")
    require(
        report.physical_receipts["completed_cohort_verified_agv_legs_count"] == 36,
        "completed cohort did not sum actual per-wagon receipts",
    )


def test_release_half_open_and_completion_closed_at_horizon(single_run) -> None:
    _, completed = single_run
    horizon = int(completed.wagon_records[0]["completed_s"])
    report = run_9part_physical_simulation(
        "Workshop-F-100v2",
        Workload((_wagon(0, 0), _wagon(1, horizon - 1), _wagon(2, horizon))),
        _config(horizon_s=horizon),
    )
    require(report.wagons_eligible == 2, "release at horizon entered [0, horizon)")
    require(report.wagons_inducted == 2, "eligible boundary wagon was not inducted")
    require(report.wagons_completed == 1, "completion exactly at horizon was discarded")
    require(report.wagons_incomplete == 1, "unfinished boundary wagon was not reported")
    require(report.wagon_records[0]["completed_s"] == horizon, "boundary completion moved")
    require(report.observed_end_s == horizon, "unfinished tail did not use horizon cutoff")
    require(report.physical_receipts["valid"], "valid censored suffix was called malformed")


def test_open_tail_has_real_cutoff_null_cohort_and_clipped_busy_time(open_run) -> None:
    driver, report = open_run
    receipts = report.physical_receipts
    require(report.wagons_eligible == report.wagons_inducted == 1, "open wagon was not inducted")
    require(report.wagons_completed == 0 and report.wagons_incomplete == 1, "open counts differ")
    require(report.observed_end_s == 1000, "open observation did not extend to horizon")
    require(receipts["valid"], "censored open legs were rejected")
    require(receipts["unreleased_legs_count"] == 13, "unreleased legs were conflated with transit")
    require(receipts["released_unfinished_legs_count"] == 5, "released unfinished count differs")
    require(receipts["in_transit_legs_count"] == 1, "in-transit leg was not distinguished")
    require(receipts["invalid_legs_count"] == 0, "open prefix was falsely invalidated")
    require(receipts["completed_cohort_agv_required_coverage_pct"] is None, "empty cohort coverage is not null")
    require(receipts["completed_cohort_coverage_unavailable_reason"], "null coverage lacks a reason")
    before = report.stage_busy_open_seconds["assembly"]
    driver.busy_intervals["assembly"].append(("planned-test-only", 900.0, 1200.0))
    try:
        clipped = driver._report()
        require(
            clipped.stage_busy_open_seconds["assembly"] == before + 100.0,
            "planned busy service after the observation cutoff was counted",
        )
    finally:
        driver.busy_intervals["assembly"].pop()


def test_active_service_is_observed_only_through_cutoff() -> None:
    driver = _driver(
        Workload((WagonSpec(0, 0, 600, (1600, 1350, 1050, 750), 720),)),
        Physical9PartConfig(horizon_s=500, fleet_size=20),
    )
    report = driver.run()
    require(report.wagons_incomplete == 1, "active-service fixture unexpectedly completed")
    require(report.completed_operation_counts["disassembly"] == 0, "unfinished operation was counted complete")
    require(report.observed_end_s == 500, "active-service cutoff differs from horizon")
    require(report.stage_busy_open_seconds["disassembly"] == 500, "observed active service was dropped")
    expected_open_bay = 500 * driver.capacities["disassembly"]
    require(report.stage_open_bay_seconds["disassembly"] == expected_open_bay, "open bay denominator differs")
    require(
        report.stage_utilization["disassembly"] == 500 / expected_open_bay,
        "active service was projected or clipped incorrectly",
    )
    require(report.physical_receipts["valid"], "unreleased active-service tail was malformed")


def test_single_and_batched_same_wagon_have_same_process_and_material_work(
    single_run, batched_report
) -> None:
    _, single = single_run
    require(single.wagons_completed == batched_report.wagons_completed == 1, "fixture wagon is open")
    require(single.verified_agv_legs_count == 18, "single-part actual receipt count is not 18")
    require(batched_report.verified_agv_legs_count == 12, "batched actual receipt count is not 12")
    require(single.physical_receipts["valid"], "single fixture has invalid receipts")
    require(batched_report.physical_receipts["valid"], "batched fixture has invalid receipts")
    single_parts = single.wagon_records[0]["part_ids"]
    batched_parts = batched_report.wagon_records[0]["part_ids"]
    require(len(single_parts) == len(set(single_parts)) == 9, "single fixture does not have nine identities")
    require(single_parts == batched_parts, "batching changed BOM identities")
    require(
        single.completed_operation_counts == batched_report.completed_operation_counts,
        "batching changed completed operation counts",
    )
    require(sum(single.completed_operation_counts.values()) == 15, "independent routing work count differs")
    require(
        single.stage_busy_open_seconds == batched_report.stage_busy_open_seconds,
        "batching changed open bay work seconds",
    )
    require(
        single.wms_deducted_consumables == batched_report.wms_deducted_consumables
        == {"bearing": 4, "seal": 4, "brake_shoe": 4},
        "batching changed exact WMS materials",
    )
    require(single.observed_end_s != batched_report.observed_end_s, "fixture does not isolate transport elapsed differences")
    json.dumps(single.to_dict(), allow_nan=False, sort_keys=True)


def test_same_total_swapped_identity_never_certifies(mutable_single) -> None:
    driver = mutable_single
    jobs = [
        job for job in driver.engine.jobs
        if driver.job_legs[job.id].phase == "nested_outbound"
    ][:2]
    require(len(jobs) == 2, "identity fixture lacks two wheelset jobs")
    first, second = jobs
    driver.job_legs[first.id], driver.job_legs[second.id] = (
        driver.job_legs[second.id], driver.job_legs[first.id]
    )
    first.leg_key, second.leg_key = second.leg_key, first.leg_key
    audit = _audit(driver)
    require(not audit["valid"], "same-total swapped identity certified")
    require(audit["verified_agv_legs_count"] < 18, "swapped identities remained verified")
    require(
        {"delivery_receipt_mismatch", "demand_receipt_mismatch"} & _codes(audit),
        f"swapped identity lacked cargo/receipt discrepancy: {_codes(audit)}",
    )


def test_duplicate_missing_wrong_agent_and_precedence_never_certify(mutable_single) -> None:
    driver = mutable_single
    delivered_index = max(
        index for index, row in enumerate(driver.engine.event_log) if row[1] == "delivered"
    )
    original = driver.engine.event_log[delivered_index]
    driver.engine.event_log.append(original)
    duplicate = _audit(driver)
    require("duplicate_delivery" in _codes(duplicate), "duplicate event certified")
    driver.engine.event_log.pop()

    wrong_agent = (original[3] + 1) % len(driver.engine.agents)
    driver.engine.event_log[delivered_index] = (original[0], original[1], original[2], wrong_agent)
    wrong = _audit(driver)
    require("wrong_agent" in _codes(wrong), "wrong agent certified")
    driver.engine.event_log[delivered_index] = original

    driver.engine.event_log.pop(delivered_index)
    missing = _audit(driver)
    require("missing_delivery_event" in _codes(missing), "missing delivered event certified")
    require(missing["verified_agv_legs_count"] < 18, "missing event retained a verified receipt")
    driver.engine.event_log.insert(delivered_index, original)

    job_id = original[2]
    picked_index = next(
        index for index, row in enumerate(driver.engine.event_log)
        if row[1] == "picked" and row[2] == job_id
    )
    if picked_index < delivered_index:
        picked = driver.engine.event_log[picked_index]
        driver.engine.event_log[picked_index] = original
        driver.engine.event_log[delivered_index] = picked
    else:
        picked = driver.engine.event_log[delivered_index]
        driver.engine.event_log[delivered_index] = original
        driver.engine.event_log[picked_index] = picked
    precedence = _audit(driver)
    require(
        {"milestone_precedence", "delivery_without_pickup", "engine_event_time_regression"} & _codes(precedence),
        "invalid picked/delivered precedence certified",
    )


def test_orphan_endpoint_and_malformed_events_are_global_rejections(mutable_single) -> None:
    driver = mutable_single
    delivered = next(row for row in driver.engine.event_log if row[1] == "delivered")
    driver.engine.event_log.append((delivered[0], "picked", 999999, 0))
    orphan = _audit(driver)
    require("orphan_executed_movement" in _codes(orphan), "orphan production movement was dropped")
    require(orphan["orphan_event_count"] == 1, "orphan count differs")
    driver.engine.event_log.pop()

    driver.engine.event_log.append((delivered[0], "picked"))
    malformed = _audit(driver)
    require("malformed_engine_event" in _codes(malformed), "malformed production event was dropped")
    driver.engine.event_log.pop()

    job = driver.engine.jobs[0]
    job.destination = "not-the-committed-destination"
    endpoint = _audit(driver)
    require("job_endpoint_mismatch" in _codes(endpoint), "wrong endpoint certified")


def test_open_invalid_prefix_and_cross_wagon_binding_never_certify(open_run, staggered_run) -> None:
    open_driver, _ = open_run
    row = next(row for row in open_driver.engine.event_log if row[1] == "picked")
    open_driver.engine.event_log.append(row)
    try:
        audit = _audit(open_driver)
        require(not audit["valid"], "open wagon excused an invalid executed prefix")
        require("duplicate_pickup" in _codes(audit), "open duplicate pickup was not classified")
    finally:
        open_driver.engine.event_log.pop()

    two_driver, _ = staggered_run
    first = next(job for job in two_driver.engine.jobs if two_driver.job_legs[job.id].wagon_id == 0)
    second = next(
        job for job in two_driver.engine.jobs
        if two_driver.job_legs[job.id].wagon_id == 1
        and two_driver.job_legs[job.id].kind == two_driver.job_legs[first.id].kind
        and two_driver.job_legs[job.id].phase == two_driver.job_legs[first.id].phase
    )
    original_first = two_driver.job_legs[first.id]
    original_second = two_driver.job_legs[second.id]
    first_key, second_key = first.leg_key, second.leg_key
    try:
        two_driver.job_legs[first.id], two_driver.job_legs[second.id] = original_second, original_first
        first.leg_key, second.leg_key = second_key, first_key
        audit = _audit(two_driver)
        require(not audit["valid"], "cross-wagon binding certified")
        require(audit["verified_agv_legs_count"] < 36, "cross-wagon swaps preserved full verification")
        require(
            {"delivery_receipt_mismatch", "process_precedence", "custody_cargo_identity_mismatch"} & _codes(audit),
            "cross-wagon swap lacked a genealogy/custody rejection",
        )
    finally:
        two_driver.job_legs[first.id] = original_first
        two_driver.job_legs[second.id] = original_second
        first.leg_key, second.leg_key = first_key, second_key


def test_benchmark_hard_gate_uses_receipt_audit_not_expected_multiplication(single_run) -> None:
    _, report = single_run
    _validate_physical_report(report, "single_part")
    bad = copy.deepcopy(report)
    bad.physical_receipts["valid"] = False
    bad.physical_receipts["discrepancy_count"] = 1
    bad.physical_receipts["discrepancies"] = [{
        "code": "missing_delivery_event",
        "leg_key": "test",
        "job_id": 0,
        "wagon_id": 0,
        "detail": "test-only invalid prefix",
    }]
    with pytest.raises(RuntimeError, match="Physical receipt discrepancies"):
        _validate_physical_report(bad, "single_part")


def test_delivery_cutoff_between_events_with_future_obligations() -> None:
    report = run_9part_physical_simulation(
        "Workshop-F-100v2", Workload((_wagon(),)), _config(horizon_s=50.5),
    )
    kpi = report.delivery_kpis
    require(kpi["observation_window"]["observed_through_s"] == 50.5, "missed partial interval")
    require(kpi["agv_utilization"] > 0, "busy prefix lost")
    require(kpi["delivery"]["released_jobs"] < 18, "fixture needs unreleased work")
    require(kpi["all_required_delivery_elapsed_s"] is None, "open obligations counted as complete")
    require(kpi["all_required_delivery_reason"], "missing censoring reason")
    require(not kpi["full_production_closure"]["closed"], "false production closure")
    json.dumps(kpi, allow_nan=False)
