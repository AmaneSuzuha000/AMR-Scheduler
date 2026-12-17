"""H4 benchmark collection must retain rejected battery diagnostics."""

from __future__ import annotations

import copy
import json
from dataclasses import replace

import pytest

from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.rf_mars.workshop_v2_100agv import workshop_100v2_charger_resources
from amr_sched.unified_runtime.physical_9part_runtime import (
    Physical9PartConfig,
    _battery_acceptance,
    run_9part_physical_simulation,
)
from amr_sched.unified_runtime.r3_runtime import R3Config
from amr_sched.unified_runtime.scenario_loader import load_scenario
from tools import benchmark_stage_h4_9part_pareto as benchmark


def require(condition: bool, message: str) -> None:
    """Keep every check active under ``python -O``."""
    if not condition:
        raise AssertionError(message)


def _task(seed: int) -> dict:
    return {
        "full": False,
        "seed": seed,
        "shift_hours": 24,
        "bay_label": "diagnostic_test_only",
        "bay_capacities": dict.fromkeys(benchmark.STAGES, 1),
        "fleet_size": 20,
        "batching_contract": "single_part",
        "window_start_s": 0.0,
        "window_end_s": 14_400.0,
        "horizon_s": 14_400.0,
    }


def _failed_report(report):
    failed = copy.deepcopy(report)
    audit = failed.battery_summary["h4_energy_audit"]
    vehicle = audit["per_agent"]["0"]
    reserve = vehicle["reserve_energy_kwh"]
    minimum = reserve - 0.125
    vehicle["minimum_raw_energy_kwh"] = minimum
    vehicle["minimum_raw_soc"] = minimum / vehicle["capacity_kwh"]
    vehicle["minimum_time_s"] = 123.0
    audit.update({
        "accepted": False,
        "acceptance_rejected_reason": "test-only injected raw reserve breach",
        "raw_reserve_breach_count": 1,
        "reserve_crossing_count": 1,
        "reserve_breach_agents": [0],
        "first_crossing": {
            "crossing_type": "downward_reserve_crossing",
            "time_s": 123.0,
            "vehicle_id": 0,
            "raw_after_kwh": minimum,
            "reserve_energy_kwh": reserve,
            "missing_signals": [],
        },
        "first_crossing_unavailable_reason": None,
    })
    failed.battery_acceptance.clear()
    failed.battery_acceptance.update(_battery_acceptance(failed.battery_summary))
    return failed


def _incomplete_report(report):
    incomplete = copy.deepcopy(report)
    audit = incomplete.battery_summary["h4_energy_audit"]
    reason = "test-only injected missing engine clock telemetry"
    audit.update({
        "accepted": False,
        "acceptance_rejected_reason": reason,
        "acceptance_unavailable_reason": reason,
        "trace_complete": False,
        "trace_unavailable_reason": reason,
        "raw_reserve_breach_count": None,
        "first_crossing": None,
        "first_crossing_unavailable_reason": "test-only trace is incomplete",
    })
    audit["coverage"]["complete"] = False
    incomplete.battery_acceptance.clear()
    incomplete.battery_acceptance.update(_battery_acceptance(incomplete.battery_summary))
    return incomplete


@pytest.fixture(scope="module")
def diagnostic_reports():
    scenario = load_scenario("Workshop-F-100v2")
    good = run_9part_physical_simulation(
        scenario,
        Workload((WagonSpec(0, 0, 600, (1600, 1350, 1050, 750), 720),)),
        Physical9PartConfig(
            fleet_size=20,
            horizon_s=14_400,
            enable_r3_charging=True,
            r3_config=R3Config(
                enabled=True,
                charger_resources=workshop_100v2_charger_resources(scenario),
                book_charger_trips=True,
                enforce_battery_availability=True,
                h4_energy_audit=True,
            ),
        ),
    )
    require(good.wagons_completed == 1, "tiny diagnostic control did not close")
    require(good.verified_agv_legs_count == 18, "tiny diagnostic receipts are incomplete")
    require(good.battery_acceptance["accepted"] is True, good.battery_acceptance["reason"])
    return {
        1: _failed_report(good),
        2: _incomplete_report(good),
        3: good,
    }


def test_strict_validator_rejects_failed_and_incomplete_battery(diagnostic_reports) -> None:
    benchmark._validate_physical_report(diagnostic_reports[3], "single_part")
    for seed in (1, 2):
        with pytest.raises(RuntimeError, match="Battery acceptance failed"):
            benchmark._validate_physical_report(diagnostic_reports[seed], "single_part")

    unsafe = replace(diagnostic_reports[1], collisions=1)
    with pytest.raises(RuntimeError, match="Collision"):
        benchmark._validate_physical_report(
            unsafe, "single_part", collect_failed_battery=True,
        )


def test_collection_serializes_all_battery_outcomes_and_never_certifies_them(
    diagnostic_reports, monkeypatch,
) -> None:
    def injected_run(scenario, workload, config):
        require(config.r3_config.h4_energy_audit is True, "collection disabled H4 audit")
        return copy.deepcopy(diagnostic_reports[config.seed])

    monkeypatch.setattr(benchmark, "run_9part_physical_simulation", injected_run)
    rows = [benchmark._physical_case(_task(seed)) for seed in (1, 2, 3)]
    require([row["seed"] for row in rows] == [1, 2, 3], "collection stopped after rejection")

    failed, incomplete, good = rows
    require(failed["battery_acceptance"]["accepted"] is False, "failed battery was accepted")
    require(
        failed["battery_acceptance"]["reason"] == "test-only injected raw reserve breach",
        "failed battery reason was lost",
    )
    failed_audit = failed["battery_summary"]["h4_energy_audit"]
    require(failed_audit["first_crossing"]["time_s"] == 123.0, "first crossing was lost")
    vehicle = failed_audit["per_agent"]["0"]
    require(
        vehicle["minimum_raw_energy_kwh"] < vehicle["reserve_energy_kwh"],
        "pre-clamp minimum was lost or clamped",
    )

    require(incomplete["battery_acceptance"]["accepted"] is False, "partial trace was accepted")
    require(
        incomplete["battery_acceptance"]["raw_reserve_breach_count"] is None,
        "missing breach telemetry invented a count",
    )
    require(
        incomplete["battery_acceptance"]["raw_reserve_breach_count_unavailable_reason"],
        "missing breach telemetry lacks a reason",
    )
    require(
        "missing engine clock telemetry" in incomplete["battery_acceptance"]["reason"],
        "incomplete trace reason was lost",
    )
    require(good["battery_acceptance"]["accepted"] is True, "good control was rejected")
    json.dumps(rows, allow_nan=False, sort_keys=True)

    # Make only the test rows' performance targets pass so battery acceptance is
    # independently proven to be the reason the aggregate cannot pass.
    for row in rows:
        row["window_completed_wagons"] = 50
        row["window_start_s"] = 0.0
        row["window_end_s"] = benchmark.DAY_S
        row["release_cohort_wagons"] = 1
        row["release_cohort_within_3h"] = 1
    good_candidate = benchmark._aggregate_candidates([good])[0]
    require(good_candidate["target_met"] is True, "passing control did not meet its target")
    mixed = benchmark._aggregate_candidates(rows)[0]
    require(mixed["battery_accepted"] is False, "mixed battery outcomes produced an aggregate pass")
    require(mixed["target_met"] is False, "failed battery produced target_met")
    frontier = benchmark._pareto_frontier(rows)
    require(frontier[0]["target_met"] is False, "frontier certified a rejected battery")
    require(
        frontier[0]["selection_mode"] == "best_achieved_TARGET_UNMET_BATTERY_REJECTED",
        "frontier hid the battery rejection",
    )


def test_disabled_partial_and_invalid_counts_cannot_meet_target(diagnostic_reports) -> None:
    base = {
        "scenario_id": "test-only",
        "shift_hours": 24,
        "batching_contract": "single_part",
        "bay_label": "diagnostic_test_only",
        "bay_capacities": dict.fromkeys(benchmark.STAGES, 1),
        "fleet_size": 20,
        "seed": 3,
        "window_start_s": 0.0,
        "window_end_s": benchmark.DAY_S,
        "window_completed_wagons": 50,
        "release_cohort_wagons": 1,
        "release_cohort_within_3h": 1,
        "release_cohort_completed_wagons": 1,
        "turnaround_sum_s": 1.0,
        "battery_acceptance": copy.deepcopy(diagnostic_reports[3].battery_acceptance),
    }
    for field, value in (
        ("enabled", False),
        ("trace_complete", False),
        ("accepted", False),
        ("raw_reserve_breach_count", None),
        ("raw_reserve_breach_count", 1),
    ):
        adversarial = copy.deepcopy(base)
        # Leave the other apparently passing fields intact: aggregation must
        # validate the complete evidence contract rather than trust one flag.
        adversarial["battery_acceptance"][field] = value
        candidate = benchmark._aggregate_candidates([adversarial])[0]
        require(candidate["battery_accepted"] is False, f"{field}={value} produced battery pass")
        require(candidate["target_met"] is False, f"{field}={value} produced target_met")
