"""Executed-fact delivery KPI fixtures and a small real H4 lifecycle."""

from __future__ import annotations

import json
from math import isclose

from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.unified_runtime.delivery_kpis import (
    compute_delivery_kpis,
    enable_delivery_kpis,
    finalize_delivery_kpis,
)
from amr_sched.unified_runtime.physical_9part_runtime import (
    Physical9PartConfig,
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.scenario_loader import load_scenario


def require(condition: bool, message: str) -> None:
    """Keep checks active under ``python -O``."""
    if not condition:
        raise AssertionError(message)


def expect_raises(action, message: str) -> None:
    try:
        action()
    except ValueError:
        return
    raise AssertionError(message)


def test_handcomputed_release_cohort_deadlines_and_no_future_leakage() -> None:
    jobs = [
        {"job_id": "on-time", "released_s": 10, "due_s": 15, "delivered_s": 15},
        {"job_id": "late", "released_s": 11, "due_s": 12, "delivered_s": 14},
        {"job_id": "overdue", "released_s": 12, "due_s": 19, "delivered_s": None},
        {"job_id": "deadline-open", "released_s": 13, "due_s": 20, "delivered_s": None},
        {"job_id": "undated", "released_s": 14, "due_s": None, "delivered_s": 20},
        # This eventual completion is known to the input but is after cutoff.
        {"job_id": "future", "released_s": 16, "due_s": 30, "delivered_s": 25},
        {"job_id": "before", "released_s": 9, "due_s": 12, "delivered_s": 11},
        {"job_id": "at-end", "released_s": 20, "due_s": 21, "delivered_s": 20},
    ]
    report = compute_delivery_kpis(
        jobs=jobs, fleet_size=1, observation_start_s=10, observation_end_s=20,
        assignment_intervals=[], activity_intervals=[], conflict_wait_intervals=[],
    )
    delivery = report["delivery"]
    require(delivery["released_jobs"] == 6, "release cohort must be [start, end)")
    require(delivery["completed_jobs"] == 3, "cutoff-inclusive completions are wrong")
    require(delivery["last_delivery_s"] == 20, "completion exactly at cutoff was dropped")
    require(not delivery["released_job_scope_closed"], "open jobs falsely closed released scope")
    require(report["makespan_seconds"] is None, "censored scope produced a makespan")
    by_id = {row["job_id"]: row for row in delivery["jobs"]}
    require("before" not in by_id and "at-end" not in by_id, "release boundary leaked")
    require(by_id["future"]["delivered_s"] is None, "future delivery leaked into the report")
    require(by_id["future"]["deadline_class"] == "not_yet_due_open", "future completion changed open class")
    on_time = report["on_time"]
    require(on_time["due_bearing_denominator"] == 5, "unfinished due jobs left denominator")
    require(on_time["on_time"] == 1 and on_time["late"] == 1, "deadline breakout is wrong")
    require(on_time["overdue_open"] == 1, "overdue open job was not counted")
    require(on_time["not_yet_due_open"] == 2, "exact deadline must remain inclusive/open")
    require(on_time["undated"] == 1, "undated job entered due denominator")
    require(isclose(report["on_time_rate"], 0.2), "on-time denominator/rate mismatch")
    require(report["full_production_closure"]["closed"] is None, "transport scope implied production closure")
    json.dumps(report, allow_nan=False)


def test_assignment_union_preemption_and_touching_conflict_waits_two_agents() -> None:
    assignments = [
        # Carry-in old assignment and its touching replacement after preemption.
        {"vehicle_id": "v0", "start_s": 8, "end_s": 12, "job_id": "old"},
        {"vehicle_id": "v0", "start_s": 12, "end_s": 14, "job_id": "new"},
        # Unfinished assignment crosses the right cutoff.
        ("v0", 18, 25),
        ("v1", 10, 11),
    ]
    activities = [
        ("v0", 8, 12, "empty"), ("v0", 12, 14, "wait"),
        ("v0", 18, 25, "return"), ("v1", 10, 11, "unknown"),
    ]
    waits = [
        # Touching waits across resources are one maximal episode.
        {"vehicle_id": "v0", "start_s": 8, "end_s": 11, "resource": "A"},
        {"vehicle_id": "v0", "start_s": 11, "end_s": 12, "resource": "B"},
        ("v0", 14, 14),  # zero-duration polls/holds never count
        ("v0", 15, 16),  # resumed movement separates this episode
        ("v1", 19, 25),  # unfinished wait clipped at cutoff
    ]
    report = compute_delivery_kpis(
        jobs=[], fleet_size=2, fleet_ids=("v0", "v1"),
        observation_start_s=10, observation_end_s=20,
        assignment_intervals=assignments, activity_intervals=activities,
        conflict_wait_intervals=waits,
    )
    utilization = report["assignment_utilization"]
    # v0: [10,14) + [18,20) = 6; v1: [10,11) = 1; denominator 2*10.
    require(isclose(utilization["observed_assignment_busy_seconds"], 7), "assignment union double-counted")
    require(isclose(report["agv_utilization"], 7 / 20), "whole registered fleet denominator is wrong")
    split = utilization["activity_split_seconds"]
    require(split["empty"] == 2 and split["wait"] == 2 and split["return"] == 2, "activity split drift")
    require(split["unknown"] == 1 and split["charging"] is None, "unknown/charging labels were guessed")
    conflict = report["conflict_waits"]
    require(conflict["count"] == 3 and conflict["seconds"] == 4, "wait episode merge/clipping is wrong")
    require(conflict["carry_in_count"] == 1 and conflict["new_start_count"] == 2, "wait origin counts drift")
    per_vehicle = {row["vehicle_id"]: row for row in conflict["per_vehicle"]}
    require(per_vehicle["v0"]["count"] == 2 and per_vehicle["v0"]["seconds"] == 3, "v0 wait merge wrong")
    require(per_vehicle["v1"]["count"] == 1 and per_vehicle["v1"]["seconds"] == 1, "v1 cutoff wait wrong")


def test_closed_empty_partial_and_missing_outcomes_are_distinct() -> None:
    closed = compute_delivery_kpis(
        jobs=[
            {"job_id": 1, "released_s": 12, "due_s": 17, "delivered_s": 16},
            {"job_id": 2, "released_s": 14, "due_s": 18, "delivered_s": 18},
        ],
        fleet_size=1, observation_start_s=10, observation_end_s=20,
        assignment_intervals=[], conflict_wait_intervals=[], full_production_closed=False,
    )
    require(closed["delivery"]["released_job_scope_closed"], "completed released scope did not close")
    require(closed["makespan_seconds"] == 8, "elapsed must be window start to last delivery")
    require(closed["delivery"]["last_delivery_s"] == 18, "last observed delivery missing")
    require(closed["full_production_closure"]["closed"] is False, "full production state was conflated")

    empty = compute_delivery_kpis(
        jobs=[], fleet_size=0, observation_start_s=0, observation_end_s=10,
        assignment_intervals=[], conflict_wait_intervals=[],
    )
    require(empty["delivery"]["empty_release_cohort"], "empty cohort was not identified")
    require(empty["makespan_seconds"] is None and empty["on_time_rate"] is None, "empty KPI must be null")
    require(empty["agv_utilization"] is None, "empty fleet utilization must be null, not zero")
    require(empty["conflict_wait_count"] == 0 and empty["conflict_wait_seconds"] == 0, "empty observed waits changed")
    json.dumps(empty, allow_nan=False)

    partial = compute_delivery_kpis(
        jobs=[
            {"job_id": "missing", "released_s": 1, "due_s": 5, "missing_outcome": True},
            {"job_id": "pending", "released_s": 2, "due_s": 8, "delivered_s": None},
        ],
        fleet_size=1, observation_start_s=0, observation_end_s=10, observed_through_s=5,
        assignment_intervals=[(0, 0, 5)], conflict_wait_intervals=[],
    )
    require(partial["delivery"]["missing_outcome_jobs"] == 1, "missing outcome became pending")
    require(partial["delivery"]["observed_pending_jobs"] == 1, "observed pending task disappeared")
    require(partial["on_time"]["right_censored_open"] == 1, "partial observation was not censored")
    require(partial["on_time_rate"] is None, "missing due-bearing outcome produced a rate")
    require(isclose(partial["agv_utilization"], 1.0), "valid as-of utilization was discarded")


def test_unknown_telemetry_and_invalid_chronology_never_pass_as_zero() -> None:
    unknown = compute_delivery_kpis(
        jobs=[], fleet_size=1, observation_start_s=0, observation_end_s=10,
        assignment_intervals=None, conflict_wait_intervals=None,
    )
    require(unknown["agv_utilization"] is None, "missing assignment telemetry became zero utilization")
    require(unknown["conflict_wait_count"] is None, "missing conflict telemetry became zero conflicts")
    require(unknown["unknown_telemetry"], "missing telemetry reasons were not reported")
    no_elapsed = compute_delivery_kpis(
        jobs=[], fleet_size=1, observation_start_s=0, observation_end_s=10,
        observed_through_s=0, assignment_intervals=[], conflict_wait_intervals=[],
    )
    require(no_elapsed["agv_utilization"] is None, "zero observed fleet time divided by zero")
    require(no_elapsed["assignment_utilization"]["reason"], "zero observed fleet time lacks a reason")
    base = {"fleet_size": 1, "observation_start_s": 0, "observation_end_s": 10}
    expect_raises(lambda: compute_delivery_kpis(
        **base, jobs=[{"job_id": 1, "released_s": 5, "delivered_s": 4}],
    ), "delivery before release was accepted")
    expect_raises(lambda: compute_delivery_kpis(
        **base, jobs=[], assignment_intervals=[(0, 8, 7)],
    ), "reversed assignment interval was accepted")
    expect_raises(lambda: compute_delivery_kpis(
        **base, jobs=[], assignment_intervals=[(0, 0, 10)],
        activity_intervals=[(0, 0, 6, "empty"), (0, 5, 8, "loaded")],
    ), "overlapping activity labels were double-counted")
    expect_raises(lambda: compute_delivery_kpis(
        **base, jobs=[{"job_id": 1, "released_s": float("nan")}],
    ), "non-finite release was accepted")


def _tiny_physical_driver(enabled: bool):
    config = Physical9PartConfig(
        batching_contract="legal_carrier_batched", process_topology_mode="flat_4branch",
        timing_profile="F1_default", fleet_size=4, horizon_s=15_000,
    )
    workload = Workload((WagonSpec(0, 0, 20, (40, 40, 30, 20), 20),))
    driver = _Physical9PartDriver(load_scenario("Workshop-F-100v2"), workload, config)
    mapping = {}
    if enabled:
        enable_delivery_kpis(driver.engine, mapping, 0.0, 15_000.0)
    physical = driver.run()
    for job_id, leg in driver.job_legs.items():
        mapping[job_id] = {
            "leg_key": leg.leg_key,
            "wagon_release_s": driver.wagons[leg.wagon_id].spec.release_s,
        }
    return driver, physical, mapping


def _job_outcomes(driver) -> list[tuple]:
    return [
        (job.id, job.released_s, job.due_s, job.assigned_s, job.picked_s, job.delivered_s, job.agent)
        for job in driver.engine.jobs
    ]


def test_actual_tiny_h4_run_and_default_off_parity() -> None:
    baseline, baseline_physical, baseline_mapping = _tiny_physical_driver(False)
    enabled, enabled_physical, mapping = _tiny_physical_driver(True)
    require(baseline.engine._delivery_kpi_recorder is None, "instrumentation defaulted on")
    require(baseline.engine.event_log == enabled.engine.event_log, "opt-in changed event-log content/shape")
    require(_job_outcomes(baseline) == _job_outcomes(enabled), "opt-in changed executed job outcomes")
    require(baseline_physical.to_dict() == enabled_physical.to_dict(), "opt-in changed physical report")
    require(enabled_physical.wagons_completed == 1, "tiny H4 wagon did not close")
    require(enabled_physical.expected_legs_count == 12, "tiny fixture demand changed")
    require(enabled_physical.verified_agv_legs_count == 12, "tiny fixture deliveries are incomplete")

    report = finalize_delivery_kpis(
        enabled.engine, mapping, 0.0, 15_000.0,
        full_production_closed=enabled.completed == len(enabled.wagons),
    )
    require(report["delivery"]["released_jobs"] == 12, "physical mapping dropped released jobs")
    require(report["delivery"]["completed_jobs"] == 12, "physical mapping dropped deliveries")
    require(report["delivery"]["released_job_scope_closed"], "executed released scope should be closed")
    require(report["full_production_closure"]["closed"] is True, "explicit production closure was lost")
    require(report["makespan_seconds"] == report["delivery"]["last_delivery_s"], "tiny makespan mismatch")
    require(report["on_time_rate"] == 1.0, "inherited H4 deadlines changed on-time outcome")
    require(all(
        row["due_s"] == 10_800 and row["due_basis"] == "h4_wagon_release_plus_10800_proxy"
        for row in report["delivery"]["jobs"]
    ), "H4 job due did not inherit wagon release + 10800")
    require(not report["on_time"]["independent_task_sla"]["available"], "proxy became independent task SLA")
    require(0.0 <= report["agv_utilization"] <= 1.0, "measured assignment utilization is invalid")
    require(report["conflict_wait_count"] is not None, "actual causal waits were not instrumented")
    require(report["conflict_wait_seconds"] >= 0.0, "negative measured wait")
    require(report["assignment_utilization"]["activity_split_seconds"]["charging"] is None, "charging was inferred")
    json.dumps(report, allow_nan=False)

    default_report = finalize_delivery_kpis(baseline.engine, baseline_mapping, 0.0, 15_000.0)
    require(default_report["agv_utilization"] is None, "default-off run fabricated utilization")
    require(default_report["conflict_wait_count"] is None, "default-off run fabricated conflict data")
