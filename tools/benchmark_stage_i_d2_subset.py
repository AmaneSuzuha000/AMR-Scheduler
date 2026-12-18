#!/usr/bin/env python3
"""Stage-I Wave 4 controlled D2 development subset re-verification.

Executes 18 development-only cells: 3 frozen development tapes x 2 resource
points x 3 policies through the real driver via ``execute_d2_case``.  The
legacy 90-row D2 design-only contract is intentionally left untouched.  All
outputs are written outside the repository; no policy ranking or field
acceptance is claimed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from hashlib import sha256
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

from amr_sched.unified_runtime.policy_matrix import (  # noqa: E402
    execute_d2_case,
)

SCHEMA_VERSION = "stage-i-wave4-d2-subset/1"
TAPES = ("DEV-nominal-1", "DEV-peak-1", "DEV-disruption-1")
RESOURCES = ("tight", "buffered")
POLICIES = ("strong_decoupled", "h7_m0_bnb", "uok_rh")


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


def _external_output(path: Path) -> Path:
    resolved = path.expanduser().resolve(strict=False)
    root = ROOT.resolve()
    if resolved == root or root in resolved.parents:
        raise EvidenceError("--out-json must be outside the repository checkout")
    return resolved


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    destination = _external_output(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def _summarize_cell(res: dict[str, Any]) -> dict[str, Any]:
    row = res["row"]
    physical = res["outcome_payload"]["physical_report"]
    acceptance = row.get("business_acceptance", {})
    strict = acceptance.get("strict_external_arrival_3h", {})
    delivery = row.get("delivery_kpis", {})
    return {
        "row_id": row["row_id"],
        "tape_id": row["tape_id"],
        "workload": row.get("workload"),
        "resource_label": row["resource_label"],
        "policy": row["policy"],
        "status": row.get("status"),
        "evidence_valid": row.get("evidence_valid"),
        "exogenous_sha256": row.get("exogenous_sha256"),
        "decision_sha256": row.get("decision_sha256"),
        "outcome_sha256": row.get("outcome_sha256"),
        "physical": {
            "wagons_eligible": int(physical["wagons_eligible"]),
            "wagons_completed": int(physical["wagons_completed"]),
            "wagons_incomplete": int(physical["wagons_incomplete"]),
            "expected_legs_count": int(physical["expected_legs_count"]),
            "released_legs_count": int(physical["released_legs_count"]),
            "verified_agv_legs_count": int(physical["verified_agv_legs_count"]),
            "agv_required_coverage_pct": float(physical["agv_required_coverage_pct"]),
            "process_wagons_within_3h": int(physical["process_wagons_within_3h"]),
            "process_within_3h_rate": physical["process_within_3h_rate"],
            "process_mean_turnaround_s": physical["process_mean_turnaround_s"],
            "process_max_turnaround_s": physical["process_max_turnaround_s"],
            "service_wagons_within_3h": int(physical["wagons_within_3h"]),
            "service_within_3h_rate": physical["within_3h_rate"],
            "service_mean_turnaround_s": physical["mean_turnaround_s"],
            "service_max_turnaround_s": physical["max_turnaround_s"],
            "collisions": int(physical["collisions"]),
            "exclusive_violations": int(physical["exclusive_violations"]),
            "deadlocks": int(physical["deadlocks"]),
            "wms_stockout_holds": int(physical["wms_stockout_holds"]),
            "asrs_replenishment_dispatches": int(physical["asrs_replenishment_dispatches"]),
            "asrs_replenishment_deliveries": int(physical["asrs_replenishment_deliveries"]),
            "putaway_all_completed": bool(physical["putaway_all_completed"]),
            "wms_expected_consumables": dict(physical["wms_expected_consumables"]),
            "wms_deducted_consumables": dict(physical["wms_deducted_consumables"]),
        },
        "receipts": {
            "physical_valid": bool(res["outcome_payload"]["physical_report"]["physical_receipts"]["valid"]),
            "independent_bom_valid": bool(row["receipts"]["independent_bom_valid"]),
            "backlog": row.get("backlog"),
        },
        "battery_acceptance": row.get("battery_acceptance"),
        "strict_external_arrival_3h": strict,
        "model_targets_met": bool(acceptance.get("model_targets_met", False)),
        "field_acceptance": bool(acceptance.get("field_acceptance", False)),
        "delivery_kpis": {
            "makespan_seconds": delivery.get("makespan_seconds"),
            "on_time_rate": delivery.get("on_time_rate"),
            "agv_utilization": delivery.get("agv_utilization"),
            "conflict_wait_count": delivery.get("conflict_wait_count"),
        },
        "elapsed": {
            "simulated_observed_end_s": row["elapsed"]["simulated_observed_end_s"],
            "wall_elapsed_s": row["elapsed"]["wall_elapsed_s"],
        },
    }


def _aggregate(cells: list[dict[str, Any]]) -> dict[str, Any]:
    by_policy: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_resource: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for cell in cells:
        by_policy[cell["policy"]].append(cell)
        by_resource[cell["resource_label"]].append(cell)
    return {
        "by_policy": {
            policy: {
                "cells": len(items),
                "all_evidence_valid": all(item["evidence_valid"] is True for item in items),
                "wagons_completed": sum(item["physical"]["wagons_completed"] for item in items),
                "wagons_eligible": sum(item["physical"]["wagons_eligible"] for item in items),
                "verified_agv_legs_count": sum(
                    item["physical"]["verified_agv_legs_count"] for item in items
                ),
                "expected_legs_count": sum(
                    item["physical"]["expected_legs_count"] for item in items
                ),
                "process_wagons_within_3h": sum(
                    item["physical"]["process_wagons_within_3h"] for item in items
                ),
                "process_mean_turnaround_s": (
                    sum(item["physical"]["process_mean_turnaround_s"] for item in items)
                    / len(items)
                ),
                "process_max_turnaround_s": max(
                    item["physical"]["process_max_turnaround_s"] for item in items
                ),
                "safety_nonzero_cells": sum(
                    1 for item in items
                    if item["physical"]["collisions"] != 0
                    or item["physical"]["exclusive_violations"] != 0
                    or item["physical"]["deadlocks"] != 0
                ),
                "strict_external_full_3h_cells": sum(
                    1 for item in items
                    if item["strict_external_arrival_3h"].get("within_3h_rate") == 1.0
                ),
            }
            for policy, items in sorted(by_policy.items())
        },
        "by_resource": {
            resource: {
                "cells": len(items),
                "all_evidence_valid": all(item["evidence_valid"] is True for item in items),
                "wagons_completed": sum(item["physical"]["wagons_completed"] for item in items),
                "wagons_eligible": sum(item["physical"]["wagons_eligible"] for item in items),
                "process_wagons_within_3h": sum(
                    item["physical"]["process_wagons_within_3h"] for item in items
                ),
                "process_mean_turnaround_s": (
                    sum(item["physical"]["process_mean_turnaround_s"] for item in items)
                    / len(items)
                ),
            }
            for resource, items in sorted(by_resource.items())
        },
    }


def _paired_policy_deltas(cells: list[dict[str, Any]]) -> list[dict[str, Any]]:
    keyed = {
        (cell["tape_id"], cell["resource_label"], cell["policy"]): cell
        for cell in cells
    }
    comparisons = []
    for tape in TAPES:
        for resource in RESOURCES:
            base = keyed[tape, resource, "strong_decoupled"]
            for policy in ("h7_m0_bnb", "uok_rh"):
                other = keyed[tape, resource, policy]
                comparisons.append({
                    "tape_id": tape,
                    "resource_label": resource,
                    "left_policy": "strong_decoupled",
                    "right_policy": policy,
                    "delta_process_mean_s": float(
                        other["physical"]["process_mean_turnaround_s"]
                        - base["physical"]["process_mean_turnaround_s"]
                    ),
                    "delta_process_max_s": float(
                        other["physical"]["process_max_turnaround_s"]
                        - base["physical"]["process_max_turnaround_s"]
                    ),
                    "delta_process_within_3h_wagons": int(
                        other["physical"]["process_wagons_within_3h"]
                        - base["physical"]["process_wagons_within_3h"]
                    ),
                    "delta_wagons_completed": int(
                        other["physical"]["wagons_completed"]
                        - base["physical"]["wagons_completed"]
                    ),
                    "delta_verified_legs": int(
                        other["physical"]["verified_agv_legs_count"]
                        - base["physical"]["verified_agv_legs_count"]
                    ),
                    "safety_zero_both": bool(
                        base["physical"]["collisions"] == other["physical"]["collisions"] == 0
                        and base["physical"]["exclusive_violations"]
                        == other["physical"]["exclusive_violations"] == 0
                        and base["physical"]["deadlocks"] == other["physical"]["deadlocks"] == 0
                    ),
                })
    return comparisons


def run_subset(
    *,
    tapes: tuple[str, ...] = TAPES,
    resources: tuple[str, ...] = RESOURCES,
    policies: tuple[str, ...] = POLICIES,
    verify_replay: bool = False,
) -> dict[str, Any]:
    started = perf_counter()
    cells: list[dict[str, Any]] = []
    replay_checks: list[dict[str, Any]] = []
    for tape in tapes:
        for resource in resources:
            for policy in policies:
                res = execute_d2_case(tape, resource, policy)
                cell = _summarize_cell(res)
                _validate_cell(cell)
                cells.append(cell)
                if verify_replay and not replay_checks:
                    replay = execute_d2_case(tape, resource, policy)
                    replay_cell = _summarize_cell(replay)
                    _validate_cell(replay_cell)
                    replay_checks.append({
                        "row_id": cell["row_id"],
                        "matched": bool(
                            cell["decision_sha256"] == replay_cell["decision_sha256"]
                            and cell["outcome_sha256"] == replay_cell["outcome_sha256"]
                        ),
                        "left_decision_sha256": cell["decision_sha256"],
                        "right_decision_sha256": replay_cell["decision_sha256"],
                        "left_outcome_sha256": cell["outcome_sha256"],
                        "right_outcome_sha256": replay_cell["outcome_sha256"],
                    })
    evidence_valid = bool(
        cells and all(cell["evidence_valid"] is True for cell in cells)
        and all(check["matched"] is True for check in replay_checks)
    )
    payload = {
        "schema_version": SCHEMA_VERSION,
        "development_only": True,
        "actuation_enabled": False,
        "field_acceptance": False,
        "optimality_claim": None,
        "policy_ranking": None,
        "scope": "development_only_d2_controlled_subset",
        "design": {
            "tapes": list(tapes),
            "resources": list(resources),
            "policies": list(policies),
            "planned_cells": len(tapes) * len(resources) * len(policies),
            "executed_cells": len(cells),
            "legacy_90_row_d2_design_untouched": True,
        },
        "status": "valid" if evidence_valid else "invalid",
        "evidence_valid": evidence_valid,
        "wall_elapsed_s": float(perf_counter() - started),
        "cells": cells,
        "aggregates": _aggregate(cells),
        "paired_policy_deltas": _paired_policy_deltas(cells),
        "replay_checks": replay_checks,
        "reason": (
            "Controlled development subset executed on the current code; no full-grid, "
            "policy promotion, optimality, or field acceptance is claimed."
        ),
    }
    payload["deterministic_digest"] = _digest(payload)
    return payload


def _validate_cell(cell: dict[str, Any]) -> None:
    _require(cell.get("evidence_valid") is True, f"cell invalid: {cell.get('row_id')}")
    _require(cell.get("policy") in POLICIES, "cell policy unsupported")
    _require(cell.get("field_acceptance") is False, "cell acquired field acceptance")
    physical = cell["physical"]
    _require(
        physical["collisions"] == 0 and physical["exclusive_violations"] == 0
        and physical["deadlocks"] == 0,
        f"cell safety counter nonzero: {cell.get('row_id')}",
    )
    _require(cell["receipts"]["physical_valid"] is True, "physical receipt invalid")
    _require(cell["receipts"]["independent_bom_valid"] is True, "independent BOM invalid")
    if physical["wagons_completed"] == physical["wagons_eligible"]:
        _require(
            physical["verified_agv_legs_count"] == physical["expected_legs_count"]
            and abs(physical["agv_required_coverage_pct"] - 100.0) < 1e-6,
            f"completed cell lacks 100% AGV leg coverage: {cell.get('row_id')}",
        )
        _require(
            physical["wms_expected_consumables"] == physical["wms_deducted_consumables"],
            f"completed cell broke WMS conservation: {cell.get('row_id')}",
        )


def validate_report(report: dict[str, Any]) -> None:
    _require(report.get("schema_version") == SCHEMA_VERSION, "unknown report schema")
    _require(report.get("development_only") is True, "report must be development-only")
    _require(report.get("actuation_enabled") is False, "report acquired actuation")
    _require(report.get("field_acceptance") is False, "report acquired field acceptance")
    _require(report.get("optimality_claim") is None, "report acquired optimality claim")
    _require(report.get("policy_ranking") is None, "report acquired policy ranking")
    design = report.get("design", {})
    _require(
        report.get("status") == "valid" and report.get("evidence_valid") is True,
        "report is not valid evidence",
    )
    _require(
        design.get("executed_cells") == design.get("planned_cells")
        == len(report.get("cells", [])),
        "cell counts disagree",
    )
    for cell in report["cells"]:
        _validate_cell(cell)
    _require(
        all(check.get("matched") is True for check in report.get("replay_checks", [])),
        "replay checks did not match",
    )
    digest = report.get("deterministic_digest")
    _require(
        isinstance(digest, str) and len(digest) == 64,
        "deterministic digest missing",
    )
    body = {key: value for key, value in report.items() if key != "deterministic_digest"}
    _require(digest == _digest(body), "deterministic digest mismatch")
    _canonical(report)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--development-only", action="store_true",
        help="required acknowledgement: development evidence only",
    )
    parser.add_argument("--verify-replay", action="store_true",
                        help="repeat the first cell and verify decision/outcome hashes")
    parser.add_argument("--out-json", type=Path, required=True,
                        help="external JSON destination for subset evidence")
    args = parser.parse_args(argv)
    if not args.development_only:
        print(json.dumps({
            "schema_version": SCHEMA_VERSION,
            "evidence_valid": False,
            "reason": "--development-only is required",
        }, ensure_ascii=False, allow_nan=False))
        return 2
    try:
        out_path = _external_output(args.out_json)
        report = run_subset(verify_replay=args.verify_replay)
        validate_report(report)
        _write_json(out_path, report)
    except Exception as exc:
        print(json.dumps({
            "schema_version": SCHEMA_VERSION,
            "evidence_valid": False,
            "reason": f"{type(exc).__name__}: {exc}",
        }, ensure_ascii=False, allow_nan=False))
        return 2
    print(json.dumps({
        "schema_version": SCHEMA_VERSION,
        "status": report["status"],
        "evidence_valid": report["evidence_valid"],
        "executed_cells": report["design"]["executed_cells"],
        "out_json": str(out_path),
        "aggregates": report["aggregates"]["by_policy"],
    }, ensure_ascii=False, allow_nan=False))
    return 0 if report["evidence_valid"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
