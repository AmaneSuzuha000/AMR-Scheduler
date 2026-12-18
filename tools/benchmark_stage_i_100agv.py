#!/usr/bin/env python3
"""Stage-I 100-AGV / 50-wagon end-to-end development closure benchmark.

The smoke mode runs a two-wagon / 20-AGV fixture with the same physical,
balanced-layout, ASRS-replenishment, finished-putaway, and continuous
concurrency options as the full 50-wagon / 100-AGV development fixture.
Evidence is written outside the repository checkout in a summary JSON plus a
separate event-evidence JSON; no policy ranking or field acceptance is emitted.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping
from hashlib import sha256
from math import isfinite
from pathlib import Path
from time import perf_counter
from typing import Any

for _variable in (
    "OPENBLAS_NUM_THREADS",
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
):
    os.environ[_variable] = "1"

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload  # noqa: E402
from amr_sched.unified_runtime.physical_9part_runtime import (  # noqa: E402
    Physical9PartConfig,
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.r3_runtime import R3Config  # noqa: E402
from amr_sched.unified_runtime.scenario_loader import load_scenario  # noqa: E402

SCHEMA_VERSION = "stage-i-100agv/1"
EVENT_SCHEMA_VERSION = "stage-i-100agv-events/1"
CASE_SCHEMA_VERSION = "stage-i-100agv-case/1"
SCENARIO_ID = "Workshop-F-100v2"
POLICIES = ("strong_decoupled", "h7_m0_bnb", "uok_rh")
SMOKE_SETTINGS: dict[str, Any] = {
    "wagons": 2,
    "fleet_size": 20,
    "horizon_s": 30000.0,
    "daily_paced": False,
}
FULL_SETTINGS: dict[str, Any] = {
    "wagons": 50,
    "fleet_size": 100,
    "horizon_s": 86400.0,
    "daily_paced": True,
}
REQUIRED_CASE_KEYS = (
    "schema_version",
    "development_only",
    "policy",
    "smoke",
    "scenario_id",
    "fleet_model",
    "fleet_size",
    "facility_assignment_mode",
    "timing_profile",
    "horizon_s",
    "seed",
    "wagons_eligible",
    "wagons_inducted",
    "wagons_completed",
    "wagons_incomplete",
    "process_wagons_within_3h",
    "process_within_3h_rate",
    "process_mean_turnaround_s",
    "process_max_turnaround_s",
    "wagons_within_3h",
    "within_3h_rate",
    "mean_turnaround_s",
    "max_turnaround_s",
    "mean_admission_wait_s",
    "max_admission_wait_s",
    "expected_legs_count",
    "released_legs_count",
    "verified_agv_legs_count",
    "agv_required_coverage_pct",
    "ownership_violations",
    "genealogy_violations",
    "unmatched_parts",
    "collisions",
    "exclusive_violations",
    "deadlocks",
    "wms_expected_consumables",
    "wms_deducted_consumables",
    "wms_stockout_holds",
    "asrs_replenishment_mode",
    "asrs_replenishment_dispatches",
    "asrs_replenishment_deliveries",
    "asrs_physical_trips",
    "asrs_dispatch_failures",
    "putaway_all_completed",
    "putaway_receipt_count",
    "putaway_completed_count",
    "physical_receipts_valid",
    "subline_asrs_physical_coverage_ratio",
    "battery_acceptance",
    "battery_summary_present",
    "concurrency_summary",
    "bottleneck_predictor_summary",
    "observed_end_s",
    "per_wagon",
    "event_log_len",
    "event_log_sha256",
    "wall_elapsed_s",
    "deterministic_digest",
)


class EvidenceError(ValueError):
    """Evidence is malformed, inconsistent, or outside its development scope."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise EvidenceError(message)


def _canonical(value: Any) -> str:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError, OverflowError) as exc:
        raise EvidenceError(f"Evidence is not finite JSON: {exc}") from exc


def _digest(value: Any) -> str:
    return sha256(_canonical(value).encode("utf-8")).hexdigest()


def _finite_optional(value: Any, label: str) -> float | None:
    if value is None:
        return None
    _require(
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and isfinite(float(value)),
        f"{label} must be finite or null",
    )
    return float(value)


def build_workload(wagons: int, horizon_s: float, *, daily_paced: bool) -> Workload:
    """Build the fixed development arrival tape without searching for favorable cases."""
    if type(wagons) is not int or wagons < 1:
        raise ValueError("wagons must be a positive integer")
    if not daily_paced or wagons == 1:
        releases = [0.0] * wagons
    else:
        span = max(0.0, float(horizon_s) - 10800.0)
        releases = [
            round(index * span / (wagons - 1), 3)
            for index in range(wagons)
        ]
    return Workload(tuple(
        WagonSpec(index, releases[index], 600, (1600, 1350, 1050, 750), 720)
        for index in range(wagons)
    ))


def build_config(
    *,
    policy: str,
    smoke: bool,
    r3: bool,
    predictor: bool,
    facility_assignment_mode: str = "balanced",
    seed: int = 20261217,
    fleet_model: str = "non_nested_5class",
) -> Physical9PartConfig:
    settings = SMOKE_SETTINGS if smoke else FULL_SETTINGS
    return Physical9PartConfig(
        physical_policy=policy,
        fleet_size=int(settings["fleet_size"]),
        horizon_s=float(settings["horizon_s"]),
        fleet_model=fleet_model,
        facility_assignment_mode=facility_assignment_mode,
        record_concurrency=True,
        physical_asrs_replenishment=True,
        enable_finished_putaway=True,
        enable_r3_charging=r3,
        r3_config=R3Config(enabled=True, h4_energy_audit=True) if r3 else None,
        observe_bottleneck_predictor=predictor,
        timing_profile="T1_industry_timing",
        shift_hours=24,
        enable_wms_strict=True,
        production_order_mode="legacy",
        seed=seed,
    )


def execute_case(
    *,
    policy: str,
    smoke: bool,
    r3: bool = True,
    predictor: bool = False,
    facility_assignment_mode: str = "balanced",
    seed: int = 20261217,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Execute one deterministic development run and return summary/events/per-wagon rows."""
    _require(policy in POLICIES, f"Unsupported policy {policy!r}")
    settings = SMOKE_SETTINGS if smoke else FULL_SETTINGS
    config = build_config(
        policy=policy,
        smoke=smoke,
        r3=r3,
        predictor=predictor,
        facility_assignment_mode=facility_assignment_mode,
        seed=seed,
    )
    scenario = load_scenario(SCENARIO_ID)
    workload = build_workload(
        int(settings["wagons"]), float(settings["horizon_s"]),
        daily_paced=bool(settings["daily_paced"]),
    )
    driver = _Physical9PartDriver(scenario, workload, config)
    started = perf_counter()
    report = driver.run()
    wall_elapsed = perf_counter() - started
    event_log = driver.engine.event_log
    event_sha = sha256(_canonical(event_log).encode("utf-8")).hexdigest()
    milestones = [
        [list(row)[0], str(row[1]), *list(row)[2:]]
        if isinstance(row, (list, tuple)) else row
        for row in event_log
        if isinstance(row, (list, tuple)) and len(row) >= 2
        and str(row[1]) in {"assigned", "picked", "delivered", "release_admitted"}
    ]
    per_wagon = []
    for record in sorted(report.wagon_records, key=lambda row: int(row["wagon_id"])):
        per_wagon.append({
            "wagon_id": int(record["wagon_id"]),
            "release_s": float(record["release_s"]),
            "external_arrival_s": float(record["external_arrival_s"]),
            "disassembly_start_s": _finite_optional(
                record.get("disassembly_start_s"), "disassembly_start_s",
            ),
            "admission_wait_s": _finite_optional(
                record.get("admission_wait_s"), "admission_wait_s",
            ),
            "completed_s": _finite_optional(record.get("completed_s"), "completed_s"),
            "assembly_completed_s": _finite_optional(
                record.get("assembly_completed_s"), "assembly_completed_s",
            ),
            "process_turnaround_s": _finite_optional(
                record.get("process_turnaround_s"), "process_turnaround_s",
            ),
            "within_3h_process": bool(record.get("within_3h_process", False)),
            "service_turnaround_s": _finite_optional(
                record.get("service_turnaround_s"), "service_turnaround_s",
            ),
            "within_3h_service": bool(record.get("within_3h_service", False)),
            "putaway_receipt_s": _finite_optional(
                record.get("putaway_receipt_s"), "putaway_receipt_s",
            ),
        })
    putaway_receipts = list(report.putaway_receipts)
    putaway_completed_count = sum(
        1 for receipt in putaway_receipts if bool(receipt.get("completed"))
    )
    row: dict[str, Any] = {
        "schema_version": CASE_SCHEMA_VERSION,
        "development_only": True,
        "policy": policy,
        "smoke": bool(smoke),
        "scenario_id": report.scenario_id,
        "fleet_model": report.fleet_model,
        "fleet_size": config.fleet_size,
        "facility_assignment_mode": config.facility_assignment_mode,
        "timing_profile": config.timing_profile,
        "horizon_s": float(config.horizon_s),
        "seed": int(seed),
        "wagons_eligible": int(report.wagons_eligible),
        "wagons_inducted": int(report.wagons_inducted),
        "wagons_completed": int(report.wagons_completed),
        "wagons_incomplete": int(report.wagons_incomplete),
        "process_wagons_within_3h": int(report.process_wagons_within_3h),
        "process_within_3h_rate": _finite_optional(
            report.process_within_3h_rate, "process_within_3h_rate",
        ),
        "process_mean_turnaround_s": _finite_optional(
            report.process_mean_turnaround_s, "process_mean_turnaround_s",
        ),
        "process_max_turnaround_s": _finite_optional(
            report.process_max_turnaround_s, "process_max_turnaround_s",
        ),
        "wagons_within_3h": int(report.wagons_within_3h),
        "within_3h_rate": _finite_optional(report.within_3h_rate, "within_3h_rate"),
        "mean_turnaround_s": _finite_optional(report.mean_turnaround_s, "mean_turnaround_s"),
        "max_turnaround_s": _finite_optional(report.max_turnaround_s, "max_turnaround_s"),
        "mean_admission_wait_s": _finite_optional(
            report.mean_admission_wait_s, "mean_admission_wait_s",
        ),
        "max_admission_wait_s": _finite_optional(
            report.max_admission_wait_s, "max_admission_wait_s",
        ),
        "expected_legs_count": int(report.expected_legs_count),
        "released_legs_count": int(report.released_legs_count),
        "verified_agv_legs_count": int(report.verified_agv_legs_count),
        "agv_required_coverage_pct": float(report.agv_required_coverage_pct),
        "ownership_violations": list(report.ownership_violations),
        "genealogy_violations": list(report.genealogy_violations),
        "unmatched_parts": list(report.unmatched_parts),
        "collisions": int(report.collisions),
        "exclusive_violations": int(report.exclusive_violations),
        "deadlocks": int(report.deadlocks),
        "wms_expected_consumables": dict(report.wms_expected_consumables),
        "wms_deducted_consumables": dict(report.wms_deducted_consumables),
        "wms_stockout_holds": int(report.wms_stockout_holds),
        "asrs_replenishment_mode": report.asrs_replenishment_mode,
        "asrs_replenishment_dispatches": int(report.asrs_replenishment_dispatches),
        "asrs_replenishment_deliveries": int(report.asrs_replenishment_deliveries),
        "asrs_physical_trips": int(report.asrs_physical_trips),
        "asrs_dispatch_failures": int(report.asrs_dispatch_failures),
        "putaway_all_completed": bool(report.putaway_all_completed),
        "putaway_receipt_count": len(putaway_receipts),
        "putaway_completed_count": int(putaway_completed_count),
        "physical_receipts_valid": bool(report.physical_receipts.get("valid", False)),
        "subline_asrs_physical_coverage_ratio": report.subline_reconciliation.get(
            "asrs_physical_coverage_ratio",
        ),
        "battery_acceptance": report.battery_acceptance,
        "battery_summary_present": report.battery_summary is not None,
        "concurrency_summary": report.concurrency_summary,
        "bottleneck_predictor_summary": report.bottleneck_predictor_summary,
        "observed_end_s": float(report.observed_end_s),
        "per_wagon": per_wagon,
        "event_log_len": len(event_log),
        "event_log_sha256": event_sha,
        "wall_elapsed_s": 0.0,
        "deterministic_digest": "",
    }
    deterministic = {key: value for key, value in row.items() if key != "wall_elapsed_s"}
    row["deterministic_digest"] = _digest({
        key: value for key, value in deterministic.items() if key != "deterministic_digest"
    })
    row["wall_elapsed_s"] = float(wall_elapsed)
    event_evidence = {
        "schema_version": EVENT_SCHEMA_VERSION,
        "development_only": True,
        "policy": policy,
        "smoke": bool(smoke),
        "event_log_len": len(event_log),
        "event_log_sha256": event_sha,
        "milestones": milestones,
    }
    payload = {
        "per_wagon": per_wagon,
        "wagon_records": report.wagon_records,
        "putaway_receipts": putaway_receipts,
    }
    return row, event_evidence, payload


def validate_case(row: Mapping[str, Any]) -> None:
    """Fail closed on missing, tampered, or inconsistent case evidence."""
    _require(isinstance(row, Mapping), "case row must be a mapping")
    missing = [key for key in REQUIRED_CASE_KEYS if key not in row]
    _require(not missing, f"case row missing required fields: {missing}")
    _canonical(row)
    _require(row["schema_version"] == CASE_SCHEMA_VERSION, "unknown case schema version")
    _require(row["development_only"] is True, "case must be development-only")
    _require(row["policy"] in POLICIES, "case has unsupported policy")
    _require(row["scenario_id"] == SCENARIO_ID, "case scenario drifted")
    _require(
        row["fleet_model"] == "non_nested_5class",
        "case did not use the non-nested five-class fleet",
    )
    _require(row["facility_assignment_mode"] == "balanced", "case did not use balanced layout")
    _require(row["timing_profile"] == "T1_industry_timing", "case timing profile drifted")
    _require(row["asrs_replenishment_mode"] == "physical_asrs", "case ASRS mode drifted")
    _require(row["physical_receipts_valid"] is True, "physical receipts are not valid")
    per_wagon = row["per_wagon"]
    _require(isinstance(per_wagon, list), "per_wagon must be a list")
    _require(
        len(per_wagon) == row["wagons_eligible"] == row["wagons_inducted"],
        "per-wagon count differs from eligible/inducted wagons",
    )
    completed = [item for item in per_wagon if item.get("completed_s") is not None]
    _require(
        row["wagons_completed"] == len(completed)
        and row["wagons_completed"] + row["wagons_incomplete"] == row["wagons_eligible"],
        "completed/incomplete wagon counts disagree with per-wagon records",
    )
    process_within = sum(bool(item["within_3h_process"]) for item in completed)
    service_within = sum(bool(item["within_3h_service"]) for item in completed)
    _require(row["process_wagons_within_3h"] == process_within,
             "process 3h count disagrees with per-wagon flags")
    _require(row["wagons_within_3h"] == service_within,
             "service 3h count disagrees with per-wagon flags")
    for item in completed:
        process_turn = item.get("process_turnaround_s")
        service_turn = item.get("service_turnaround_s")
        _require(
            process_turn is not None and service_turn is not None,
            "completed wagon lacks dual-clock turnaround",
        )
        _require(
            bool(item["within_3h_process"]) == (process_turn <= 10800.0),
            "process 3h flag disagrees with process turnaround",
        )
        _require(
            bool(item["within_3h_service"]) == (service_turn <= 10800.0),
            "service 3h flag disagrees with service turnaround",
        )
    if completed:
        _require(
            row["process_within_3h_rate"] is not None
            and abs(row["process_within_3h_rate"] - process_within / len(completed)) < 1e-9,
            "process 3h rate disagrees with per-wagon records",
        )
        _require(
            row["within_3h_rate"] is not None
            and abs(row["within_3h_rate"] - service_within / len(completed)) < 1e-9,
            "service 3h rate disagrees with per-wagon records",
        )
    else:
        _require(
            row["process_within_3h_rate"] is None and row["within_3h_rate"] is None,
            "empty completed cohort must have null rates",
        )
    expected = row["expected_legs_count"]
    released = row["released_legs_count"]
    verified = row["verified_agv_legs_count"]
    _require(
        0 <= verified <= released <= expected and expected > 0,
        "BOM leg counts are outside physical bounds",
    )
    _require(
        abs(row["agv_required_coverage_pct"] - 100.0 * verified / expected) < 1e-6,
        "BOM coverage percentage disagrees with verified/expected legs",
    )
    _require(
        type(row["putaway_receipt_count"]) is int
        and 0 <= row["putaway_receipt_count"] <= row["wagons_eligible"],
        "putaway receipt count is out of bounds",
    )
    _require(
        type(row["putaway_completed_count"]) is int
        and 0 <= row["putaway_completed_count"] <= row["putaway_receipt_count"],
        "putaway completed count is out of bounds",
    )
    _require(
        row["putaway_all_completed"]
        == (
            row["wagons_eligible"] > 0
            and row["putaway_completed_count"] == row["wagons_eligible"]
        ),
        "putaway completion flag disagrees with completed putaway count",
    )
    _require(
        row["asrs_physical_trips"]
        == row["asrs_replenishment_deliveries"] + row["putaway_completed_count"],
        "physical ASRS trip count disagrees with replenishment plus completed putaway",
    )
    _require(
        row["asrs_replenishment_deliveries"] <= row["asrs_replenishment_dispatches"],
        "ASRS deliveries exceed dispatches",
    )
    if row["wagons_completed"] == row["wagons_eligible"]:
        _require(
            released == verified == expected and abs(row["agv_required_coverage_pct"] - 100.0) < 1e-6,
            "closed run lacks 100% verified AGV leg coverage",
        )
        _require(
            row["wms_expected_consumables"] == row["wms_deducted_consumables"],
            "closed run WMS consumable deductions disagree with demand",
        )
        _require(
            not row["ownership_violations"]
            and not row["genealogy_violations"]
            and not row["unmatched_parts"],
            "closed run contains part ownership/genealogy violations",
        )
    if row["putaway_all_completed"]:
        _require(
            row["wagons_completed"] == row["wagons_eligible"]
            and row["putaway_completed_count"] == row["putaway_receipt_count"]
            == row["wagons_eligible"],
            "completed putaway cohort disagrees with eligible/completed wagons",
        )
        _require(
            row["asrs_replenishment_deliveries"] == row["asrs_replenishment_dispatches"]
            and row["asrs_dispatch_failures"] == 0,
            "completed putaway cohort had ASRS dispatch/delivery failures",
        )
    for key in ("collisions", "exclusive_violations", "deadlocks"):
        _require(type(row[key]) is int and row[key] >= 0, f"{key} is invalid")
    _require(
        row["collisions"] == 0 and row["exclusive_violations"] == 0 and row["deadlocks"] == 0,
        "physical safety counters are nonzero",
    )
    summary = row["concurrency_summary"]
    _require(isinstance(summary, Mapping), "concurrency summary is missing")
    _require(
        summary.get("window_s") == [0.0, float(row["observed_end_s"])]
        and row["observed_end_s"] > 0.0,
        "concurrency window disagrees with observed end",
    )
    _require(
        summary.get("thresholds") == [20, 40, 60, 80, 100],
        "concurrency thresholds drifted",
    )
    duration = float(row["observed_end_s"])
    for channel in ("moving_on_corridors", "committed_active_tours"):
        stats = summary.get(channel)
        _require(isinstance(stats, Mapping), f"missing {channel} concurrency channel")
        _require(
            stats.get("duration_s") == duration and stats.get("window_s") == [0.0, duration],
            f"{channel} duration disagrees with observed window",
        )
        _require(
            stats.get("peak_active", 0) <= stats.get("distinct_agents_active", 0),
            f"{channel} peak exceeds distinct active carriers",
        )
        _require(
            abs(float(stats["total_agent_active_s"])
                - float(stats["mean_active"]) * duration) < 1e-5,
            f"{channel} active integral identity failed",
        )
        active_at_least = stats.get("active_at_least_s")
        _require(isinstance(active_at_least, Mapping), f"{channel} threshold durations missing")
        _require(
            set(active_at_least) == {"20", "40", "60", "80", "100"},
            f"{channel} threshold keys drifted",
        )
        for threshold, seconds in active_at_least.items():
            _require(
                _finite_optional(seconds, f"{channel} {threshold}") is not None
                and 0.0 <= float(seconds) <= duration + 1e-6,
                f"{channel} threshold duration invalid",
            )
    if row["battery_summary_present"]:
        _require(
            isinstance(row["battery_acceptance"], Mapping)
            and row["battery_acceptance"].get("accepted") is True,
            "present R3 battery evidence was not accepted",
        )
    _require(
        isinstance(row["deterministic_digest"], str)
        and len(row["deterministic_digest"]) == 64,
        "deterministic digest is missing",
    )
    deterministic = {
        key: value for key, value in row.items()
        if key not in {
            "wall_elapsed_s", "deterministic_digest", "evidence_valid",
            "failure_reason", "target_evaluation",
        }
    }
    _require(
        row["deterministic_digest"] == _digest(deterministic),
        "deterministic digest does not match case payload",
    )


def _target_evaluation(row: Mapping[str, Any]) -> dict[str, Any]:
    complete = row["wagons_completed"] == row["wagons_eligible"]
    closed_putaway = bool(row.get("putaway_all_completed", False))
    return {
        "process_3h_target_met": bool(
            complete
            and row["wagons_completed"] > 0
            and row["process_within_3h_rate"] == 1.0
        ),
        "service_3h_target_met": bool(
            complete
            and row["wagons_completed"] > 0
            and row["within_3h_rate"] == 1.0
        ),
        "daily_50_target_met": (
            bool(complete and closed_putaway and row["wagons_completed"] >= 50)
            if not row["smoke"] else None
        ),
        "daily_50_target_basis": (
            "completed wagons with finished putaway closed inside the 86,400s shift day; "
            "null for smoke scale"
            if not row["smoke"] else None
        ),
    }


def run_suite(
    *,
    smoke: bool,
    policies: list[str],
    r3: bool = True,
    predictor: bool = False,
    verify_replay: bool | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run the explicit development benchmark and keep invalid rows fail-closed."""
    if verify_replay is None:
        verify_replay = bool(smoke)
    rows: list[dict[str, Any]] = []
    event_cases: list[dict[str, Any]] = []
    replay_checks: list[dict[str, Any]] = []
    wall_started = perf_counter()
    for policy in policies:
        try:
            row, events, _ = execute_case(
                policy=policy, smoke=smoke, r3=r3, predictor=predictor,
            )
            validate_case(row)
            row["evidence_valid"] = True
            row["failure_reason"] = None
        except Exception as exc:  # preserve failed rows rather than dropping them
            row = {
                "schema_version": CASE_SCHEMA_VERSION,
                "development_only": True,
                "policy": policy,
                "smoke": bool(smoke),
                "evidence_valid": False,
                "failure_reason": f"{type(exc).__name__}: {exc}",
            }
            events = {"schema_version": EVENT_SCHEMA_VERSION, "policy": policy, "error": str(exc)}
        row["target_evaluation"] = (
            _target_evaluation(row)
            if row.get("schema_version") == CASE_SCHEMA_VERSION and "wagons_completed" in row
            else None
        )
        rows.append(row)
        event_cases.append(events)
        if verify_replay and row.get("evidence_valid") and policy == policies[0]:
            try:
                replay_row, replay_events, _ = execute_case(
                    policy=policy, smoke=smoke, r3=r3, predictor=predictor,
                )
                validate_case(replay_row)
                matched = (
                    replay_row["deterministic_digest"] == row["deterministic_digest"]
                    and replay_events["event_log_sha256"] == events["event_log_sha256"]
                )
                replay_checks.append({
                    "policy": policy,
                    "matched": matched,
                    "left_digest": row["deterministic_digest"],
                    "right_digest": replay_row["deterministic_digest"],
                    "left_event_sha256": events["event_log_sha256"],
                    "right_event_sha256": replay_events["event_log_sha256"],
                })
            except Exception as exc:
                replay_checks.append({
                    "policy": policy,
                    "matched": False,
                    "error": f"{type(exc).__name__}: {exc}",
                })
    evidence_valid = (
        bool(rows)
        and all(row.get("evidence_valid") is True for row in rows)
        and all(check.get("matched") is True for check in replay_checks)
    )
    report = {
        "schema_version": SCHEMA_VERSION,
        "mode": "smoke" if smoke else "full",
        "development_only": True,
        "actuation_enabled": False,
        "field_acceptance": False,
        "scope": "development_only_model_evidence",
        "scenario_id": SCENARIO_ID,
        "policies": list(policies),
        "settings": dict(SMOKE_SETTINGS if smoke else FULL_SETTINGS),
        "worker_count": 1,
        "planned_row_count": len(policies),
        "executed_row_count": len(rows),
        "status": "valid" if evidence_valid else "invalid",
        "evidence_valid": evidence_valid,
        "wall_elapsed_s": perf_counter() - wall_started,
        "rows": rows,
        "replay_checks": replay_checks,
        "target_summary": {
            "process_3h_all_rows_met": bool(
                rows and all(
                    (row.get("target_evaluation") or {}).get("process_3h_target_met") is True
                    for row in rows
                )
            ),
            "daily_50_all_rows_met": bool(
                not smoke and rows and all(
                    (row.get("target_evaluation") or {}).get("daily_50_target_met") is True
                    for row in rows
                )
            ) if not smoke else None,
            "ranking_claim": None,
            "reason": (
                "Development-only continuous model evidence; no policy ranking, "
                "site calibration, or field acceptance is claimed."
            ),
        },
    }
    events = {
        "schema_version": EVENT_SCHEMA_VERSION,
        "development_only": True,
        "mode": "smoke" if smoke else "full",
        "cases": event_cases,
    }
    return report, events


def validate_report(report: Mapping[str, Any]) -> None:
    """Validate a summary report and every retained row."""
    _require(isinstance(report, Mapping), "report must be a mapping")
    _require(report.get("schema_version") == SCHEMA_VERSION, "unknown report schema version")
    _require(report.get("development_only") is True, "report must be development-only")
    _require(report.get("field_acceptance") is False, "report acquired field acceptance")
    _require(report.get("actuation_enabled") is False, "report acquired physical actuation")
    rows = report.get("rows")
    _require(isinstance(rows, list) and rows, "report has no rows")
    _require(
        report.get("executed_row_count") == len(rows)
        == report.get("planned_row_count"),
        "row counts disagree",
    )
    for row in rows:
        _require(
            row.get("evidence_valid") is True,
            "report retains invalid row: "
            f"policy={row.get('policy')} reason={row.get('failure_reason')}",
        )
        validate_case(row)
    checks = report.get("replay_checks", [])
    _require(
        isinstance(checks, list) and all(check.get("matched") is True for check in checks),
        "replay checks did not match",
    )


def _external_output(path: Path) -> Path:
    resolved = path.expanduser().resolve(strict=False)
    root = ROOT.resolve()
    if resolved == root or root in resolved.parents:
        raise EvidenceError("--out-json must be outside the repository checkout")
    return resolved


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    destination = _external_output(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--development-only", action="store_true",
        help="required acknowledgement: development evidence only",
    )
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--smoke", action="store_true", help="2 wagons / 20 AGV smoke")
    scope.add_argument("--full", action="store_true", help="50 wagons / 100 AGV 24h closure")
    parser.add_argument(
        "--policies", default=",".join(POLICIES),
        help="comma-separated subset of policies (default: all three)",
    )
    parser.add_argument("--no-r3", action="store_true", help="disable R3 battery charging")
    parser.add_argument("--predictor", action="store_true", help="observe causal bottleneck predictor")
    parser.add_argument("--verify-replay", action="store_true",
                        help="repeat the first policy and check deterministic digests")
    parser.add_argument("--out-json", type=Path, required=True,
                        help="external JSON destination for summary evidence")
    args = parser.parse_args(argv)
    if not args.development_only:
        print(json.dumps({
            "schema_version": SCHEMA_VERSION,
            "evidence_valid": False,
            "reason": "--development-only is required",
        }, ensure_ascii=False, allow_nan=False))
        return 2
    policies = [part.strip() for part in args.policies.split(",") if part.strip()]
    if not policies or any(policy not in POLICIES for policy in policies):
        print(json.dumps({
            "schema_version": SCHEMA_VERSION,
            "evidence_valid": False,
            "reason": "unsupported policy list",
        }, ensure_ascii=False, allow_nan=False))
        return 2
    try:
        out_path = _external_output(args.out_json)
        report, events = run_suite(
            smoke=args.smoke,
            policies=policies,
            r3=not args.no_r3,
            predictor=args.predictor,
            verify_replay=True if args.smoke or args.verify_replay else False,
        )
        validate_report(report)
        events_path = out_path.with_name(f"{out_path.stem}.events.json")
        _write_json(out_path, report)
        _write_json(events_path, events)
    except Exception as exc:
        print(json.dumps({
            "schema_version": SCHEMA_VERSION,
            "evidence_valid": False,
            "reason": f"{type(exc).__name__}: {exc}",
        }, ensure_ascii=False, allow_nan=False))
        return 2
    summary = {
        "schema_version": SCHEMA_VERSION,
        "mode": report["mode"],
        "status": report["status"],
        "evidence_valid": report["evidence_valid"],
        "row_count": len(report["rows"]),
        "out_json": str(out_path),
        "event_evidence_file": events_path.name,
        "target_summary": report["target_summary"],
    }
    print(json.dumps(summary, ensure_ascii=False, allow_nan=False))
    return 0 if report["evidence_valid"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
