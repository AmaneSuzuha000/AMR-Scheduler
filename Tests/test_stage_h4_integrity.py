"""Adversarial receipt and partial-observation integrity regressions for H4."""

from __future__ import annotations

import json
from collections import Counter
from contextlib import contextmanager
from dataclasses import replace
from types import SimpleNamespace

import pytest

from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.unified_runtime.delivery_kpis import compute_delivery_kpis
from amr_sched.unified_runtime.physical_9part_runtime import (
    Physical9PartConfig,
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.physical_bom import OwnershipReceipt
from amr_sched.unified_runtime.physical_receipts import reconcile_physical_receipts
from amr_sched.unified_runtime.scenario_loader import load_scenario


def require(condition: bool, message: str) -> None:
    """Keep checks active under optimized Python."""
    if not condition:
        raise AssertionError(message)


def _workload() -> Workload:
    return Workload((WagonSpec(0, 0, 20, (40, 40, 30, 20), 20),))


def _driver(horizon_s: float = 15_000.0) -> _Physical9PartDriver:
    config = Physical9PartConfig(
        batching_contract="legal_carrier_batched",
        process_topology_mode="flat_4branch",
        timing_profile="F1_default",
        fleet_size=4,
        horizon_s=horizon_s,
    )
    return _Physical9PartDriver(load_scenario("Workshop-F-100v2"), _workload(), config)


def _audit(driver: _Physical9PartDriver, cutoff: float) -> dict:
    completed = [
        wagon for wagon in driver.wagons.values() if wagon.record["completed_s"] is not None
    ]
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


@contextmanager
def _receipts(driver: _Physical9PartDriver, rows: list[OwnershipReceipt]):
    saved = driver.ledger.ownership.snapshot()
    driver.ledger.ownership.restore(replace(saved, receipts=tuple(rows)))
    try:
        yield
    finally:
        driver.ledger.ownership.restore(saved)


@pytest.fixture(scope="module")
def closed_run():
    driver = _driver()
    report = driver.run()
    require(report.physical_receipts["valid"], "closed fixture has invalid receipts")
    return driver, report


@pytest.fixture(scope="module")
def open_run():
    driver = _driver(50.5)
    report = driver.run()
    require(report.physical_receipts["valid"], "open fixture has invalid receipts")
    return driver, report


def test_unbound_idle_engine_job_never_certifies(closed_run) -> None:
    driver, report = closed_run
    orphan_id = max(driver.job_legs) + 1000
    driver.engine.jobs.append(SimpleNamespace(id=orphan_id))
    try:
        audit = _audit(driver, report.observed_end_s)
    finally:
        driver.engine.jobs.pop()
    require(not audit["valid"], "unbound engine job certified")
    require("orphan_engine_job" in _codes(audit), "unbound engine job was not diagnosed")
    require(audit["verified_agv_legs_count"] == 12, "valid receipt coverage changed")


def test_orphan_process_custody_never_certifies(closed_run) -> None:
    driver, report = closed_run
    rows = list(driver.ledger.ownership.receipts)
    rows.append(OwnershipReceipt(1.0, "serviced", "ORPHAN/PART", "nowhere", None, None))
    with _receipts(driver, rows):
        audit = _audit(driver, report.observed_end_s)
    require(not audit["valid"], "orphan process custody certified")
    require("orphan_custody_receipt" in _codes(audit), "orphan process receipt was dropped")
    json.dumps(audit, allow_nan=False, sort_keys=True)


def test_dispatch_holder_and_delivery_carrier_identity_are_enforced(closed_run) -> None:
    driver, report = closed_run
    original = list(driver.ledger.ownership.receipts)
    dispatch_index = next(i for i, row in enumerate(original) if row.event_kind == "dispatched")
    rows = list(original)
    rows[dispatch_index] = replace(rows[dispatch_index], holder_id="WRONG_HOLDER")
    with _receipts(driver, rows):
        wrong_holder = _audit(driver, report.observed_end_s)
    require(not wrong_holder["valid"], "wrong dispatch holder certified")
    require("dispatch_holder_mismatch" in _codes(wrong_holder), "dispatch holder was not checked")

    delivered_index = next(i for i, row in enumerate(original) if row.event_kind == "delivered")
    rows = list(original)
    rows[delivered_index] = replace(rows[delivered_index], carrier_id="AGV:wrong")
    with _receipts(driver, rows):
        wrong_carrier = _audit(driver, report.observed_end_s)
    require(not wrong_carrier["valid"], "wrong delivery carrier certified")
    require("delivery_receipt_mismatch" in _codes(wrong_carrier), "delivery carrier was not checked")


def test_malformed_duplicate_and_illegal_process_receipts_never_certify(closed_run) -> None:
    driver, report = closed_run
    original = list(driver.ledger.ownership.receipts)
    serviced = next(row for row in original if row.event_kind == "serviced")
    malformed = (
        replace(serviced, time_s=float("nan")),
        replace(serviced, event_kind="invented"),
        replace(serviced, carrier_id="AGV:unexpected"),
    )
    for row in malformed:
        with _receipts(driver, [row, *original]):
            audit = _audit(driver, report.observed_end_s)
        require(not audit["valid"], "malformed process receipt certified")
        require("malformed_custody_receipt" in _codes(audit), "malformed schema was not diagnosed")
        json.dumps(audit, allow_nan=False)

    rows = list(original)
    rows.insert(original.index(serviced) + 1, serviced)
    with _receipts(driver, rows):
        duplicate = _audit(driver, report.observed_end_s)
    require(not duplicate["valid"], "duplicate process receipt certified")
    require("duplicate_custody_receipt" in _codes(duplicate), "duplicate process was not diagnosed")

    early = replace(serviced, time_s=0.0)
    with _receipts(driver, [early, *original]):
        illegal = _audit(driver, report.observed_end_s)
    require(not illegal["valid"], "process event before disassembly certified")
    require("custody_event_precedence" in _codes(illegal), "illegal process transition was dropped")


def test_custody_chronology_regression_never_certifies(closed_run) -> None:
    driver, report = closed_run
    original = list(driver.ledger.ownership.receipts)
    index = next(
        i for i in range(len(original) - 1)
        if original[i].time_s < original[i + 1].time_s
    )
    rows = list(original)
    rows[index], rows[index + 1] = rows[index + 1], rows[index]
    with _receipts(driver, rows):
        audit = _audit(driver, report.observed_end_s)
    require(not audit["valid"], "custody time regression certified")
    require("custody_time_regression" in _codes(audit), "global custody regression was dropped")


def test_valid_open_prefix_and_simultaneous_legal_events_remain_valid(closed_run, open_run) -> None:
    closed_driver, closed_report = closed_run
    open_driver, open_report = open_run
    timestamp_counts = Counter(row.time_s for row in closed_driver.ledger.ownership.receipts)
    require(any(count > 1 for count in timestamp_counts.values()), "fixture lacks simultaneous events")
    require(closed_report.verified_agv_legs_count == 12, "closed tiny fixture lost deliveries")
    require(open_report.wagons_completed == 0, "open tiny fixture unexpectedly closed")
    require(open_report.physical_receipts["invalid_legs_count"] == 0, "valid open prefix was rejected")
    require(open_driver.engine.event_log, "open fixture emitted no engine events")
    for report in (closed_report.delivery_kpis, open_report.delivery_kpis):
        json.dumps(report, allow_nan=False, sort_keys=True)


def _partial_kpis(jobs: list[dict], through: float = 10.0, end: float = 100.0) -> dict:
    return compute_delivery_kpis(
        jobs=jobs,
        fleet_size=1,
        observation_start_s=0.0,
        observation_end_s=end,
        observed_through_s=through,
        assignment_intervals=[],
        activity_intervals=[],
        conflict_wait_intervals=[],
    )


def test_partial_achieved_fraction_retains_censored_denominator_but_rate_is_null() -> None:
    report = _partial_kpis([
        {"job_id": "done", "released_s": 0, "due_s": 5, "delivered_s": 5},
        {"job_id": "open", "released_s": 1, "due_s": 90, "delivered_s": None},
    ])
    on_time = report["on_time"]
    require(on_time["due_bearing_denominator"] == 2, "censored job left project denominator")
    require(on_time["right_censored_open"] == 1, "future deadline was not censored")
    require(on_time["achieved_fraction"] == 0.5, "observed achieved fraction is wrong")
    require(report["achieved_on_time_fraction"] == 0.5, "achieved summary is wrong")
    require(report["on_time_rate"] is None and report["on_time_rate_reason"], "censored rate was not null")
    require(report["on_time_final_rate"] is None, "unresolved final rate was not null")
    require(report["on_time_final_rate_reason"], "unresolved final rate lacks a reason")
    json.dumps(report, allow_nan=False)


def test_overdue_and_exact_cutoff_classes_use_observed_cutoff() -> None:
    overdue = _partial_kpis([
        {"job_id": "open", "released_s": 0, "due_s": 5, "delivered_s": None},
    ])
    require(overdue["on_time"]["overdue_open"] == 1, "known overdue job was censored")
    require(overdue["on_time"]["right_censored_open"] == 0, "known miss remained censored")
    require(overdue["on_time_rate"] == 0.0, "known overdue outcome was suppressed")
    require(overdue["on_time_final_rate"] == 0.0, "known final failure was left unresolved")

    exact = _partial_kpis([
        {"job_id": "open", "released_s": 0, "due_s": 10, "delivered_s": None},
    ])
    require(exact["on_time"]["overdue_open"] == 0, "inclusive exact deadline became overdue")
    require(exact["on_time"]["right_censored_open"] == 1, "exact cutoff was not censored")
    require(exact["on_time_rate"] is None, "exact-cutoff unresolved outcome produced a rate")


def test_complete_asof_fraction_is_not_labelled_as_final_rate() -> None:
    report = _partial_kpis([
        {"job_id": "done", "released_s": 0, "due_s": 5, "delivered_s": 5},
        {"job_id": "open", "released_s": 1, "due_s": 900, "delivered_s": None},
    ], through=100.0)
    require(report["on_time_rate"] == 0.5, "existing complete-window achieved rate changed")
    require(report["achieved_on_time_fraction"] == 0.5, "complete achieved fraction changed")
    require(report["on_time_final_rate"] is None, "open future deadline produced a final rate")
    require(report["on_time_final_rate_reason"], "open final rate lacks a reason")
    require("not an eventual rate" in report["on_time"]["rate_definition"], "rate basis is ambiguous")


def test_activity_must_be_contained_in_owning_vehicle_assignments() -> None:
    common = {
        "jobs": [],
        "fleet_size": 2,
        "fleet_ids": ("v0", "v1"),
        "observation_start_s": 0,
        "observation_end_s": 10,
        "assignment_intervals": [("v0", 0, 1), ("v1", 0, 10)],
        "conflict_wait_intervals": [],
    }
    with pytest.raises(ValueError, match="vehicle 'v0'"):
        compute_delivery_kpis(**common, activity_intervals=[("v0", 0, 10, "loaded")])
    valid = compute_delivery_kpis(**common, activity_intervals=[("v1", 0, 10, "loaded")])
    split = valid["assignment_utilization"]["activity_split_seconds"]
    require(split["loaded"] == 10 and split["unknown"] == 1, "valid per-vehicle split changed")

    with pytest.raises(ValueError, match="vehicle 'v0'"):
        compute_delivery_kpis(
            jobs=[], fleet_size=1, fleet_ids=("v0",),
            observation_start_s=0, observation_end_s=3,
            assignment_intervals=[("v0", 0, 1), ("v0", 2, 3)],
            activity_intervals=[("v0", 0, 3, "loaded")], conflict_wait_intervals=[],
        )


def test_nested_same_label_activity_overlap_is_counted_once() -> None:
    report = compute_delivery_kpis(
        jobs=[], fleet_size=1, fleet_ids=("v0",),
        observation_start_s=0, observation_end_s=10,
        assignment_intervals=[("v0", 0, 10)],
        activity_intervals=[("v0", 0, 10, "loaded"), ("v0", 2, 5, "loaded")],
        conflict_wait_intervals=[],
    )
    split = report["assignment_utilization"]["activity_split_seconds"]
    require(split["loaded"] == 10 and split["unknown"] == 0, "nested activity was subtracted twice")
