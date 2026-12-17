"""Track H4 mixed-clock ceilings and serialized nine-part resource Pareto audit.

The full protocol uses a Day-1 warm-up and the half-open Day-2 measurement
window [86400, 172800).  A three-hour follow-up permits every Day-2 release
to resolve its release-cohort turnaround without inflating Day-2 throughput.
All bounds are optimistic necessary conditions, not physical acceptance.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
from typing import Any

# These must be set before importing NumPy/SciPy transitively.  Workers repeat
# the assignment in their initializer so no host BLAS setting can leak in.
_THREAD_ENV = (
    "OPENBLAS_NUM_THREADS",
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
)
for _name in _THREAD_ENV:
    os.environ[_name] = "1"

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload, make_workload  # noqa: E402
from amr_sched.rf_mars.workshop_v2_100agv import (  # noqa: E402
    workshop_100v2_charger_resources,
)
from amr_sched.unified_runtime.order_release import build_release_workload  # noqa: E402
from amr_sched.unified_runtime.physical_9part_runtime import (  # noqa: E402
    Physical9PartConfig,
    compute_9part_capacity_bounds,
    run_9part_physical_simulation,
)
from amr_sched.unified_runtime.production_ceiling import (  # noqa: E402
    compute_production_ceiling_v2,
)
from amr_sched.unified_runtime.r3_runtime import R3Config  # noqa: E402
from amr_sched.unified_runtime.scenario_loader import load_scenario  # noqa: E402
from amr_sched.unified_runtime.shift_takt import ShiftCalendar  # noqa: E402

SCHEMA_VERSION = "stage-h4-9part-pareto/1"
WORKSHOP = "Workshop-F-100v2"
RAILWAY = "railway03_slp"
CONTRACTS = ("single_part", "legal_carrier_batched")
SHIFTS = (16, 24)
STAGES = (
    "disassembly",
    "bogie_disassemble",
    "bogie_core",
    "bogie_reassemble",
    "wheelset",
    "coupler",
    "brake_valve",
    "assembly",
)
SOURCE_PATHS = (
    "amr_sched/unified_runtime/production_calendar.py",
    "amr_sched/unified_runtime/production_ceiling.py",
    "amr_sched/unified_runtime/physical_bom.py",
    "amr_sched/unified_runtime/physical_9part_runtime.py",
    "amr_sched/unified_runtime/battery_charging.py",
    "amr_sched/unified_runtime/r3_runtime.py",
    "amr_sched/unified_runtime/physical_receipts.py",
    "amr_sched/unified_runtime/delivery_kpis.py",
    "amr_sched/unified_runtime/rf_mars_engine.py",
    "amr_sched/rf_mars/workshop_v2_100agv.py",
    "tools/benchmark_stage_h4_9part_pareto.py",
)
TARGET_DAILY_WAGONS = 50.0
TARGET_WITHIN_3H = 0.90
TURNAROUND_LIMIT_S = 10_800.0
DAY_S = 86_400.0


def _require(condition: bool, message: str) -> None:
    """Fail closed under normal and optimized Python."""
    if not condition:
        raise RuntimeError(message)


def _single_thread_worker() -> None:
    for name in _THREAD_ENV:
        os.environ[name] = "1"


def _git_info() -> tuple[str, bool]:
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    status = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return head, bool(status.strip())


def _source_hashes() -> dict[str, str]:
    return {
        name: sha256((ROOT / name).read_bytes()).hexdigest()
        for name in SOURCE_PATHS
    }


def _reject_tracked_output(path: Path) -> None:
    resolved = path.resolve()
    try:
        relative = resolved.relative_to(ROOT).as_posix()
    except ValueError:
        return
    result = subprocess.run(
        ["git", "ls-files", "--error-unmatch", "--", relative],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    _require(result.returncode != 0, f"Refusing to overwrite tracked repository file: {relative}")


def _calendar_workload(full: bool) -> Workload:
    if full:
        return build_release_workload(10021, daily_wagons=50, release_jitter_s=0)
    return make_workload(
        10021,
        waves=6,
        wagons_per_wave=1,
        wave_period_s=10_800,
        release_jitter_s=0,
    )


def _calendar_case(task: dict[str, Any]) -> dict[str, Any]:
    workload = _calendar_workload(bool(task["full"]))
    report = compute_production_ceiling_v2(
        task["scenario_id"],
        workload,
        shift_hours=task["shift_hours"],
        fleet_size=20,
        wheelset_device_scale=task["wheelset_device_scale"],
        calendar_mode=task["calendar_mode"],
    )
    shift_binding = min(
        report.shift_window_cuts,
        key=lambda pool: (report.shift_window_cuts[pool][2], pool),
    )
    deadline_binding = min(
        report.deadline_window_cuts,
        key=lambda pool: (report.deadline_window_cuts[pool][2], pool),
    )
    return {
        "scenario_id": task["scenario_id"],
        "shift_hours": task["shift_hours"],
        "wheelset_device_scale": task["wheelset_device_scale"],
        "calendar_mode": report.calendar_mode,
        "shift_upper_bound": report.max_completed_wagons_ub,
        "deadline_upper_bound": report.max_within_3h_from_arrival_ub,
        "eligible_wagons": report.individually_feasible_3h_count,
        "certificate_scope": report.certificate_scope,
        "binding_pool": shift_binding,
        "binding_pool_upper_bound": report.shift_window_cuts[shift_binding][2],
        "deadline_binding_pool": deadline_binding,
        "cohort_wagons": len(report.exogenous_arrivals),
        "shift_window_cuts": {key: list(value) for key, value in report.shift_window_cuts.items()},
        "deadline_window_cuts": {
            key: list(value) for key, value in report.deadline_window_cuts.items()
        },
    }


def _calendar_audit(full: bool, workers: int) -> list[dict[str, Any]]:
    cases = [
        {
            "full": full,
            "scenario_id": scenario,
            "shift_hours": hours,
            "wheelset_device_scale": scale,
            "calendar_mode": mode,
        }
        for scenario in (WORKSHOP, RAILWAY)
        for hours in (8, 16, 20, 24)
        for scale in (1.0, 1.35)
        for mode in ("continuous_legacy", "mixed_clock_calendar")
    ]
    with ProcessPoolExecutor(
        max_workers=workers,
        initializer=_single_thread_worker,
    ) as pool:
        mode_rows = list(pool.map(_calendar_case, cases, chunksize=1))
    indexed = {
        (
            row["scenario_id"],
            row["shift_hours"],
            row["wheelset_device_scale"],
            row["calendar_mode"],
        ): row
        for row in mode_rows
    }
    rows = []
    for scenario in (WORKSHOP, RAILWAY):
        for hours in (8, 16, 20, 24):
            for scale in (1.0, 1.35):
                key = (scenario, hours, scale)
                legacy = indexed[(*key, "continuous_legacy")]
                mixed = indexed[(*key, "mixed_clock_calendar")]
                _require(
                    mixed["shift_upper_bound"] <= legacy["shift_upper_bound"],
                    f"Mixed-clock shift bound increased for {key}",
                )
                _require(
                    mixed["deadline_upper_bound"] <= legacy["deadline_upper_bound"],
                    f"Mixed-clock deadline bound increased for {key}",
                )
                rows.append({
                    "scenario_id": scenario,
                    "shift_hours": hours,
                    "wheelset_device_scale": scale,
                    "continuous_legacy": legacy,
                    "mixed_clock_calendar": mixed,
                    "shift_upper_bound_delta": (
                        mixed["shift_upper_bound"] - legacy["shift_upper_bound"]
                    ),
                    "deadline_upper_bound_delta": (
                        mixed["deadline_upper_bound"] - legacy["deadline_upper_bound"]
                    ),
                })
    return rows


def _analytical_bounds() -> tuple[list[dict[str, Any]], dict[int, dict[str, int]]]:
    baseline = dict.fromkeys(STAGES, 1)
    rows = []
    minima = {}
    for hours in SHIFTS:
        for contract in CONTRACTS:
            bound = compute_9part_capacity_bounds(
                baseline,
                shift_hours=hours,
                batching_contract=contract,
                timing_profile="T1_industry_timing",
            )
            minimum = bound["minimum_bay_vector_for_50_wagons"]
            bound["baseline_ceiling_wagons_per_day"] = bound["bottleneck_wagons_per_shift"]
            bound["minimal_bay_total"] = sum(minimum.values())
            # Use the actual full-run release cohort, including closed-shift arrivals.
            calendar = ShiftCalendar.preset(hours)
            releases = [w.release_s for w in _physical_workload({"full": True}).wagons
                        if DAY_S <= w.release_s < 2 * DAY_S]
            ideal_s = bound["minimum_single_wagon_turnaround_s"]
            eligible = sum(calendar.add_work(t, ideal_s) <= t + TURNAROUND_LIMIT_S for t in releases)
            bound["full_release_calendar_bound"] = {
                "offered": len(releases),
                "within_3h_upper_bound": eligible,
                "within_3h_rate_upper_bound": eligible / len(releases),
                "rules_out_90pct": eligible < TARGET_WITHIN_3H * len(releases),
                "scope": "fixed releases, unlimited parallel bays, zero transport and queueing",
            }
            bound["buffered_bay_vector_plus_1"] = {
                stage: minimum[stage] + 1 for stage in STAGES
            }
            rows.append(bound)
            minima[hours] = dict(minimum)
    return rows, minima


def _physical_workload(task: dict[str, Any]) -> Workload:
    if not task["full"]:
        return Workload((
            WagonSpec(0, 0, 600, (1600, 1350, 1050, 750), 720),
        ))
    # T1 timing deliberately owns process durations; these F1 wagon fields are
    # retained as BOM/workload identities, not silently substituted for T1.
    wagons = []
    for day in range(2):
        for slot in range(50):
            wagons.append(WagonSpec(
                day * 50 + slot,
                day * 86_400 + slot * 1_728,
                600,
                (1600, 1350, 1050, 750),
                720,
            ))
    return Workload(tuple(wagons))


def _validate_physical_report(
    report: Any, contract: str, *, collect_failed_battery: bool = False,
) -> None:
    expected_legs = 18 if contract == "single_part" else 12
    label = f"{report.scenario_id}/{contract}/seeded physical run"
    _require(report.legs_per_wagon == expected_legs, f"Wrong leg contract for {label}")
    _require(report.wagons_inducted == report.wagons_eligible,
             f"Eligible release was not inducted for {label}")
    _require(report.wagons_incomplete == report.wagons_inducted - report.wagons_completed,
             f"Wagon state counts are inconsistent for {label}")
    receipts = report.physical_receipts
    _require(receipts["valid"],
             f"Physical receipt discrepancies for {label}: {receipts['discrepancies']}")
    _require(receipts["expected_legs_count"] == report.expected_legs_count,
             f"Independent receipt denominator changed for {label}")
    _require(receipts["released_legs_count"] == report.released_legs_count,
             f"Observed release count changed for {label}")
    _require(receipts["verified_agv_legs_count"] == report.verified_agv_legs_count,
             f"Observed receipt count changed for {label}")
    completed_expected = receipts["completed_cohort_expected_legs_count"]
    completed_verified = receipts["completed_cohort_verified_agv_legs_count"]
    _require(completed_verified == completed_expected,
             f"Completed wagon has missing/invalid actual receipts for {label}")
    _require(report.expected_legs_count == report.wagons_inducted * expected_legs,
             f"Independent expected denominator changed for {label}")
    _require(report.released_legs_count <= report.expected_legs_count,
             f"Released legs exceed expected legs for {label}")
    _require(report.verified_agv_legs_count <= report.released_legs_count,
             f"Verified legs exceed released legs for {label}")
    _require(report.ownership_violations == (),
             f"Ownership violations for {label}: {report.ownership_violations}")
    _require(report.genealogy_violations == (),
             f"Genealogy violations for {label}: {report.genealogy_violations}")
    _require(report.unmatched_parts == (), f"Unmatched parts for {label}: {report.unmatched_parts}")
    _require(report.collisions == 0, f"Collision for {label}")
    _require(report.exclusive_violations == 0, f"Exclusive violation for {label}")
    _require(report.deadlocks == 0, f"Deadlock for {label}")
    battery_acceptance = report.battery_acceptance
    if battery_acceptance["enabled"] and not collect_failed_battery:
        _require(
            battery_acceptance["accepted"],
            f"Battery acceptance failed for {label}: {battery_acceptance['reason']}",
        )
    expected_wms = {
        sku: 4 * report.wagons_inducted for sku in ("bearing", "seal", "brake_shoe")
    }
    _require(report.wms_expected_consumables == expected_wms,
             f"Independent WMS demand changed for {label}")
    ledger_closed = report.wagons_completed == report.wagons_inducted
    if ledger_closed:
        _require(report.released_legs_count == report.expected_legs_count,
                 f"Closed run has unreleased expected legs for {label}")
        _require(report.verified_agv_legs_count == report.expected_legs_count,
                 f"Closed run has unverified expected legs for {label}")
        _require(report.agv_required_coverage_pct == 100.0,
                 f"Closed run has incomplete AGV coverage for {label}")
        exact_wms = {
            sku: 4 * report.wagons_completed for sku in ("bearing", "seal", "brake_shoe")
        }
        _require(report.wms_deducted_consumables == exact_wms,
                 f"Closed run WMS deduction is not exact 4/4/4 for {label}")


def _window_metrics(records: list[dict[str, Any]], start: float, end: float) -> dict[str, Any]:
    completed = [row for row in records if row["completed_s"] is not None]
    window_completions = [row for row in completed if start <= row["completed_s"] < end]
    release_cohort = [row for row in records if start <= row["release_s"] < end]
    release_completed = [row for row in release_cohort if row["completed_s"] is not None]
    within = [row for row in release_completed if row["within_3h"]]
    turns = [float(row["turnaround_s"]) for row in release_completed]
    window_days = (end - start) / DAY_S
    _require(window_days > 0, "Measurement window must have positive duration")
    return {
        "window_start_s": start,
        "window_end_s": end,
        "window_completed_wagons": len(window_completions),
        "daily_throughput": len(window_completions) / window_days,
        "release_cohort_wagons": len(release_cohort),
        "release_cohort_completed_wagons": len(release_completed),
        "release_cohort_unfinished_wagons": len(release_cohort) - len(release_completed),
        "release_cohort_within_3h": len(within),
        "within_3h_rate": len(within) / len(release_cohort) if release_cohort else None,
        "mean_turnaround_s": sum(turns) / len(turns) if turns else None,
        "turnaround_sum_s": sum(turns),
        "window_metric_scope": (
            "completions_in_half_open_window; release_cohort_unfinished_count_as_3h_misses"
        ),
    }


def _physical_case(task: dict[str, Any]) -> dict[str, Any]:
    workload = _physical_workload(task)
    scenario = load_scenario(WORKSHOP)
    chargers = workshop_100v2_charger_resources(scenario)
    r3 = R3Config(
        enabled=True,
        charger_resources=chargers,
        book_charger_trips=True,
        enforce_battery_availability=True,
        h4_energy_audit=True,
    )
    report = run_9part_physical_simulation(
        scenario,
        workload,
        Physical9PartConfig(
            batching_contract=task["batching_contract"],
            process_topology_mode="nested_blocks",
            timing_profile="T1_industry_timing",
            shift_hours=task["shift_hours"],
            enable_wms_strict=True,
            enable_r3_charging=True,
            r3_config=r3,
            bay_capacities=task["bay_capacities"],
            fleet_size=task["fleet_size"],
            horizon_s=task["horizon_s"],
            seed=task["seed"],
        ),
    )
    _validate_physical_report(
        report, task["batching_contract"], collect_failed_battery=True,
    )
    records = list(report.wagon_records)
    metrics = _window_metrics(records, task["window_start_s"], task["window_end_s"])
    receipts = report.physical_receipts
    completed_expected = receipts["completed_cohort_expected_legs_count"]
    completed_verified = receipts["completed_cohort_verified_agv_legs_count"]
    ledger_closed = report.wagons_completed == report.wagons_inducted
    row = {
        "scenario_id": report.scenario_id,
        "seed": task["seed"],
        "batching_contract": report.batching_contract,
        "process_topology_mode": report.process_topology_mode,
        "timing_tier": report.timing_tier,
        "shift_hours": task["shift_hours"],
        "bay_label": task["bay_label"],
        "bay_capacities": dict(task["bay_capacities"]),
        "total_bays": sum(task["bay_capacities"].values()),
        "fleet_size": task["fleet_size"],
        "horizon_s": task["horizon_s"],
        "legs_per_wagon": report.legs_per_wagon,
        "wagons_eligible": report.wagons_eligible,
        "wagons_inducted": report.wagons_inducted,
        "wagons_incomplete": report.wagons_incomplete,
        "total_horizon_completions": report.wagons_completed,
        "total_horizon_within_3h": report.wagons_within_3h,
        "total_horizon_within_3h_rate": report.within_3h_rate,
        "total_horizon_mean_turnaround_s": report.mean_turnaround_s,
        "expected_legs_count": report.expected_legs_count,
        "released_legs_count": report.released_legs_count,
        "verified_agv_legs_count": report.verified_agv_legs_count,
        "agv_required_coverage_pct": report.agv_required_coverage_pct,
        "completed_cohort_expected_legs_count": completed_expected,
        "completed_cohort_verified_agv_legs_count": completed_verified,
        "completed_cohort_coverage_unavailable_reason": receipts["completed_cohort_coverage_unavailable_reason"],
        "receipt_discrepancy_count": receipts["discrepancy_count"],
        "receipt_discrepancies": receipts["discrepancies"],
        "receipt_unreleased_legs_count": receipts["unreleased_legs_count"],
        "receipt_released_unfinished_legs_count": receipts["released_unfinished_legs_count"],
        "receipt_in_transit_legs_count": receipts["in_transit_legs_count"],
        "receipt_invalid_legs_count": receipts["invalid_legs_count"],
        "completed_cohort_agv_required_coverage_pct": receipts["completed_cohort_agv_required_coverage_pct"],
        "overall_ledger_closed": ledger_closed,
        "ownership_violations": list(report.ownership_violations),
        "genealogy_violations": list(report.genealogy_violations),
        "unmatched_parts": list(report.unmatched_parts),
        "collisions": report.collisions,
        "exclusive_violations": report.exclusive_violations,
        "deadlocks": report.deadlocks,
        "wms_expected_consumables": report.wms_expected_consumables,
        "wms_deducted_consumables": report.wms_deducted_consumables,
        "wms_stockout_holds": report.wms_stockout_holds,
        "wms_consumables_per_completed_wagon": (
            {"bearing": 4, "seal": 4, "brake_shoe": 4} if ledger_closed else None
        ),
        "enable_wms_strict": True,
        "enable_r3_charging": True,
        "charger_count": len(chargers),
        "battery_summary": report.battery_summary,
        "battery_acceptance": report.battery_acceptance,
        "delivery_kpis": report.delivery_kpis,
        "stage_utilization": report.stage_utilization,
        "observed_end_s": report.observed_end_s,
        "observation_open_seconds": report.observation_open_seconds,
        "stage_busy_open_seconds": report.stage_busy_open_seconds,
        "stage_open_bay_seconds": report.stage_open_bay_seconds,
        "completed_operation_counts": report.completed_operation_counts,
        **metrics,
    }
    return row


def _physical_tasks(full: bool, minima: dict[int, dict[str, int]]) -> list[dict[str, Any]]:
    if full:
        fleets = (20, 40, 60, 100)
        shifts = SHIFTS
        seeds = (20261217, 20261218, 20261219)
        labels = ("baseline_1x", "analytical_minimum_50", "buffered_plus_1")
        start, end, horizon = DAY_S, 2 * DAY_S, 2 * DAY_S + TURNAROUND_LIMIT_S
    else:
        fleets = (20,)
        shifts = (24,)
        seeds = (20261217,)
        labels = ("analytical_minimum_50",)
        start, end, horizon = 0.0, 14_400.0, 14_400.0
    tasks = []
    for hours in shifts:
        minimum = minima[hours]
        vectors = {
            "baseline_1x": dict.fromkeys(STAGES, 1),
            "analytical_minimum_50": dict(minimum),
            "buffered_plus_1": {stage: minimum[stage] + 1 for stage in STAGES},
        }
        for label in labels:
            for fleet in fleets:
                for contract in CONTRACTS:
                    for seed in seeds:
                        tasks.append({
                            "full": full,
                            "seed": seed,
                            "shift_hours": hours,
                            "bay_label": label,
                            "bay_capacities": vectors[label],
                            "fleet_size": fleet,
                            "batching_contract": contract,
                            "window_start_s": start,
                            "window_end_s": end,
                            "horizon_s": horizon,
                        })
    return tasks


def _battery_run_accepted(row: dict[str, Any]) -> bool:
    acceptance = row["battery_acceptance"]
    breaches = acceptance["raw_reserve_breach_count"]
    return bool(
        acceptance["enabled"] is True
        and acceptance["trace_complete"] is True
        and acceptance["accepted"] is True
        and type(breaches) is int
        and breaches == 0
    )


def _aggregate_candidates(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped = defaultdict(list)
    for row in rows:
        key = (
            row["scenario_id"],
            row["shift_hours"],
            row["batching_contract"],
            row["bay_label"],
            tuple(sorted(row["bay_capacities"].items())),
            row["fleet_size"],
        )
        grouped[key].append(row)
    candidates = []
    for key, runs in grouped.items():
        scenario, hours, contract, label, bay_items, fleet = key
        release_count = sum(row["release_cohort_wagons"] for row in runs)
        within_count = sum(row["release_cohort_within_3h"] for row in runs)
        completed_release = sum(row["release_cohort_completed_wagons"] for row in runs)
        turn_sum = sum(row["turnaround_sum_s"] for row in runs)
        days = sum(
            (row["window_end_s"] - row["window_start_s"]) / DAY_S for row in runs
        )
        daily = sum(row["window_completed_wagons"] for row in runs) / days
        within_rate = within_count / release_count if release_count else None
        mean_turn = turn_sum / completed_release if completed_release else None
        battery_accepted = all(_battery_run_accepted(row) for row in runs)
        candidates.append({
            "scenario_id": scenario,
            "shift_hours": hours,
            "batching_contract": contract,
            "bay_label": label,
            "bay_capacities": dict(bay_items),
            "total_bays": sum(dict(bay_items).values()),
            "fleet_size": fleet,
            "seed_count": len(runs),
            "seeds": [row["seed"] for row in runs],
            "daily_throughput": daily,
            "within_3h_rate": within_rate,
            "mean_turnaround_s": mean_turn,
            "window_completed_wagons": sum(row["window_completed_wagons"] for row in runs),
            "release_cohort_wagons": release_count,
            "release_cohort_within_3h": within_count,
            "battery_accepted": battery_accepted,
            "target_met": (
                battery_accepted
                and daily >= TARGET_DAILY_WAGONS
                and within_rate is not None
                and within_rate >= TARGET_WITHIN_3H
            ),
        })
    return candidates


def _resource_nondominated(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for candidate in candidates:
        dominated = any(
            other is not candidate
            and other["total_bays"] <= candidate["total_bays"]
            and other["fleet_size"] <= candidate["fleet_size"]
            and (
                other["total_bays"] < candidate["total_bays"]
                or other["fleet_size"] < candidate["fleet_size"]
            )
            for other in candidates
        )
        if not dominated:
            result.append(candidate)
    return result


def _pareto_frontier(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    candidates = _aggregate_candidates(rows)
    strata = defaultdict(list)
    for candidate in candidates:
        strata[(candidate["scenario_id"], candidate["shift_hours"],
                candidate["batching_contract"])].append(candidate)
    frontier = []
    for stratum in sorted(strata):
        candidates_in_stratum = strata[stratum]
        feasible = [row for row in candidates_in_stratum if row["target_met"]]
        if feasible:
            selected = _resource_nondominated(feasible)
            mode = "target_feasible_resource_nondominated"
        else:
            # If no resource point meets the preregistered target, expose the
            # best measured performance rather than claiming a feasible frontier.
            best = max(
                candidates_in_stratum,
                key=lambda row: (
                    row["daily_throughput"],
                    row["within_3h_rate"] if row["within_3h_rate"] is not None else -1.0,
                    -(row["mean_turnaround_s"] or float("inf")),
                ),
            )
            selected = [best]
            mode = "best_achieved_TARGET_UNMET"
            if not best["battery_accepted"]:
                mode = "best_achieved_TARGET_UNMET_BATTERY_REJECTED"
        for row in selected:
            frontier.append({**row, "selection_mode": mode})
    return sorted(
        frontier,
        key=lambda row: (
            row["scenario_id"], row["shift_hours"], row["batching_contract"],
            row["total_bays"], row["fleet_size"],
        ),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--smoke", action="store_true", help="compact verification grid")
    mode.add_argument("--full", action="store_true", help="multi-seed 48 h scientific grid")
    parser.add_argument("--out-json", type=Path, required=True)
    parser.add_argument("--require-clean-git", action="store_true")
    parser.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 1))
    args = parser.parse_args(argv)
    _require(args.workers >= 1, "--workers must be positive")
    git_head, git_dirty = _git_info()
    _require(not (args.require_clean_git and git_dirty),
             "--require-clean-git failed: git working tree is dirty")
    _reject_tracked_output(args.out_json)
    hashes_before = _source_hashes()

    calendar = _calendar_audit(args.full, args.workers)
    analytical, minima = _analytical_bounds()
    tasks = _physical_tasks(args.full, minima)
    with ProcessPoolExecutor(
        max_workers=min(args.workers, len(tasks)),
        initializer=_single_thread_worker,
    ) as pool:
        runs = list(pool.map(_physical_case, tasks, chunksize=1))
    frontier = _pareto_frontier(runs)
    _require(_source_hashes() == hashes_before, "Benchmark source files changed during execution")

    payload = {
        "schema_version": SCHEMA_VERSION,
        "git_head": git_head,
        "git_dirty": git_dirty,
        "source_sha256": hashes_before,
        "bom_granularity": "per_instance_9part",
        "evidence_tier": "F1_parametric_9part",
        "timing_tier": "T1_industry_timing",
        "t2_field_calibration_status": "EXTERNAL_DEPENDENCY_NOT_CLAIMED",
        "mode": "full" if args.full else "smoke",
        "protocol": {
            "daily_target_wagons": TARGET_DAILY_WAGONS,
            "within_3h_target": TARGET_WITHIN_3H,
            "turnaround_limit_s": TURNAROUND_LIMIT_S,
            "full_window_start_s": DAY_S,
            "full_window_end_s": 2 * DAY_S,
            "full_followup_s": TURNAROUND_LIMIT_S,
            "full_seeds": [20261217, 20261218, 20261219],
            "full_fleet_sizes": [20, 40, 60, 100],
            "closed_loop_run_count": len(runs),
            "battery_acceptance_rule": (
                "every run requires an enabled complete pre-clamp energy trace and "
                "zero raw reserve breaches; recharge never erases a breach"
            ),
            "blas_thread_environment": {name: os.environ[name] for name in _THREAD_ENV},
            "frontier_rule": (
                "minimize total_bays and fleet_size among multi-seed configurations meeting "
                "daily_throughput >= 50 and release-cohort within_3h_rate >= 0.90; "
                "otherwise report best achieved with TARGET_UNMET"
            ),
        },
        "calendar_ceiling_audit": calendar,
        "analytical_9part_bounds": analytical,
        "closed_loop_pareto_runs": runs,
        "pareto_frontier": frontier,
    }
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(
        json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
