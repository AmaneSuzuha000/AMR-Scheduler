"""Read-only Stage J evidence adapters and deterministic, strict JSON writers.

The functions in this module never advance an engine or alter a legacy report.
Missing observations are represented as ``UNKNOWN`` rather than as successful
checks.  All persistence is restricted to destinations outside the checkout.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import warnings
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import fields, is_dataclass, replace
from hashlib import sha256
from pathlib import Path
from typing import Any

from amr_sched.rf_mars.concurrency_telemetry import (
    compute_continuous_concurrency_stats,
    extract_carrier_moving_intervals,
    extract_committed_active_tours,
)
from amr_sched.stage_j.clocks import (
    ClockWindow,
    OrderClockInput,
    compute_closure_end_s,
    summarize_order_clocks,
)
from amr_sched.stage_j.term_registry import TERM_REGISTRY, validate_term_registry
from amr_sched.unified_runtime.objective_contract import (
    ConstraintCheck,
    GlobalObjectiveEvaluator,
    OrderObservation,
    evaluate_objective_v2,
)
from amr_sched.unified_runtime.physical_bom import (
    BatchingContract,
    expected_legs_for_wagon,
    generate_wagon_bom_9part,
)

CASE_SCHEMA_VERSION = "stage-j.case.v1"
INDEX_SCHEMA_VERSION = "stage-j.index.v1"
REQUIRED_CASE_FIELDS = (
    "schema_version", "case_id", "status", "provenance", "config", "workload",
    "objective_v1", "objective_v2", "clocks", "windows", "concurrency", "audits",
    "decision_trace", "term_registry", "warnings", "deterministic_digest", "wall_elapsed_s",
)
_ACTION_EVENTS = frozenset({"assigned", "picked", "delivered", "release_admitted"})
_THRESHOLDS = (20, 40, 60, 80, 100)
# Raw solver/wall durations are performance observations.  Their causal effect on
# measured-wall scheduling remains in action timestamps and in the effective mode.
_PERFORMANCE_KEYS = frozenset({
    "wall_elapsed_s", "elapsed_ms", "elapsed_s", "runtime_s", "decision_span_s",
    "decision_span_ms", "requested_delay_s", "total_latency_s", "max_latency_s",
    "latency_ms", "latency_s", "created_at", "collected_at", "wall_timestamp",
})


def _jsonable(value: Any) -> Any:
    """Detach dataclasses/read-only containers without accepting non-JSON values."""
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    if is_dataclass(value) and not isinstance(value, type):
        return {field.name: _jsonable(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted((_jsonable(item) for item in value), key=canonical_json)
    raise TypeError(f"unsupported evidence value: {type(value).__name__}")


def canonical_json(value: Any) -> str:
    """Return stable UTF-8 JSON; NaN and infinities always fail closed."""
    return json.dumps(
        _jsonable(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        allow_nan=False,
    )


def sha256_json(value: Any) -> str:
    return sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _without_performance(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            str(key): _without_performance(item) for key, item in value.items()
            if str(key) not in _PERFORMANCE_KEYS
            and str(key) not in {"deterministic_digest", "physical_policy_trace"}
        }
    if isinstance(value, (list, tuple)):
        return [_without_performance(item) for item in value]
    return value


def deterministic_digest(case: Mapping[str, Any]) -> str:
    """Hash semantic evidence, excluding provenance locations and wall performance.

    The projection deliberately includes actual dispatch milestones.  A changed
    assignment, milestone order, or simulation timestamp therefore changes the
    digest even when aggregate KPIs happen to remain equal.
    """
    if not isinstance(case, Mapping):
        raise TypeError("case must be a mapping")
    keys = (
        "schema_version", "case_id", "status", "config", "workload", "objective_v1",
        "objective_v2", "clocks", "windows", "concurrency", "audits", "decision_trace",
        "term_registry", "warnings", "scheduling_actions",
    )
    projection = {key: _without_performance(case.get(key)) for key in keys}
    return sha256_json(projection)


def order_clock_inputs(wagon_records: Sequence[Mapping[str, Any]]) -> tuple[OrderClockInput, ...]:
    """Construct order facts only from actual per-wagon report records."""
    records = tuple(wagon_records)
    if any(not isinstance(row, Mapping) for row in records):
        raise TypeError("wagon_records must contain mappings")
    return tuple(
        sorted(
            (OrderClockInput.from_wagon_record(row) for row in records),
            key=lambda row: (type(row.order_id).__name__, str(row.order_id)),
        )
    )


def clock_window_facts(
    wagon_records: Sequence[Mapping[str, Any]], *, horizon_s: float, putaway_observed: bool,
) -> dict[str, Any]:
    """Compute fixed-denominator clocks and the independent putaway closure window."""
    orders = order_clock_inputs(wagon_records)
    window = ClockWindow(horizon_s=float(horizon_s), putaway_observed=putaway_observed)
    summary = summarize_order_clocks(orders, window)
    closure = compute_closure_end_s(orders, window)
    return {
        "orders": orders,
        "window": window,
        "summary": summary,
        "closure_end_s": closure,
    }


def _concurrency_stats(intervals: Mapping[int, Sequence[tuple[float, float]]], end_s: float) -> dict[str, Any]:
    stats = compute_continuous_concurrency_stats(
        intervals, window_start_s=0.0, window_end_s=end_s, thresholds=_THRESHOLDS,
    )
    row = stats.as_dict()
    row["active_at_least_s"] = {
        str(threshold): stats.fraction_at_least.get(threshold, 0.0) * stats.duration_s
        for threshold in _THRESHOLDS
    }
    row["interval_semantics"] = "half_open_per_carrier_union_before_sweep"
    return row


def concurrency_from_intervals(
    moving: Mapping[int, Sequence[tuple[float, float]]],
    committed: Mapping[int, Sequence[tuple[float, float]]], *, closure_end_s: float,
) -> dict[str, Any]:
    """Pure closure-window computation used by both real and synthetic evidence."""
    end = float(closure_end_s)
    if end <= 0.0:
        return {
            "status": "UNKNOWN", "reason": "EMPTY_OR_ZERO_CLOSURE_WINDOW",
            "window_s": [0.0, end], "moving_on_corridors": None,
            "committed_active_tours": None,
        }
    return {
        "status": "OBSERVED", "reason": None, "window_s": [0.0, end],
        "thresholds": list(_THRESHOLDS),
        "moving_on_corridors": _concurrency_stats(moving, end),
        "committed_active_tours": _concurrency_stats(committed, end),
        "measurement_source": "detached per-carrier intervals; half-open exact sweep",
    }


def collect_closure_concurrency(engine: Any, closure_end_s: float) -> dict[str, Any]:
    """Re-read the untruncated engine journals; never reuse legacy clipped stats."""
    try:
        moving = extract_carrier_moving_intervals(
            engine, window_start_s=0.0, window_end_s=float(closure_end_s),
        )
        committed = extract_committed_active_tours(
            engine, window_start_s=0.0, window_end_s=float(closure_end_s),
        )
        result = concurrency_from_intervals(moving, committed, closure_end_s=closure_end_s)
    except (AttributeError, RuntimeError, TypeError, ValueError) as exc:
        return {
            "status": "UNKNOWN", "reason": f"{type(exc).__name__}: {exc}",
            "window_s": [0.0, float(closure_end_s)], "moving_on_corridors": None,
            "committed_active_tours": None,
            "measurement_source": "engine occupancy_trace and jobs/tour_returns",
        }
    result["measurement_source"] = (
        "driver.engine.occupancy_trace plus jobs/tour_returns, independently clipped to closure"
    )
    return result


def extract_scheduling_actions(event_log: Sequence[Sequence[Any]]) -> list[list[Any]]:
    """Retain actual dispatch/execution milestones, not calendar reservations."""
    actions: list[list[Any]] = []
    for row in event_log:
        if (
            isinstance(row, (list, tuple)) and len(row) >= 2
            and str(row[1]) in _ACTION_EVENTS
        ):
            actions.append([_jsonable(item) for item in row])
    return actions


_PHYSICAL_AUDIT_CONSTRAINTS = frozenset({
    "inventory_ledger", "custody_traceability", "material_causality", "replenishment_dispatch",
})


def _audit_row(audits: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    row = audits.get(name)
    return row if isinstance(row, Mapping) else {}


def _item_count(value: Any) -> int:
    if isinstance(value, Mapping):
        return len(value)
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return len(value)
    return value if type(value) is int and value >= 0 else 0


def _inventory_ledger_check(audits: Mapping[str, Any]) -> ConstraintCheck:
    wms = _audit_row(audits, "wms")
    status = wms.get("status")
    conservation = wms.get("conservation")
    conservation = conservation if isinstance(conservation, Mapping) else {}
    expected = wms.get("expected_consumables")
    deducted = wms.get("deducted_consumables")
    expected = expected if isinstance(expected, Mapping) else None
    deducted = deducted if isinstance(deducted, Mapping) else None
    mismatched_skus: list[str] = []
    if expected is not None and deducted is not None:
        mismatched_skus = sorted(
            str(sku) for sku in set(expected) | set(deducted)
            if expected.get(sku) != deducted.get(sku)
        )
    conservation_violations = (
        _item_count(conservation.get("balance_violations"))
        + _item_count(conservation.get("unfulfilled_stockout_txs"))
    )
    violations = conservation_violations + len(mismatched_skus)
    detail = (
        f"wms_status={status}, conservation_ok={conservation.get('ok')}, "
        f"expected={dict(expected) if expected is not None else None}, "
        f"deducted={dict(deducted) if deducted is not None else None}, "
        f"mismatched_skus={mismatched_skus}, conservation_violations={conservation_violations}"
    )
    source = (
        "audits.wms: driver.wms.inventory_conservation_audit + "
        "Physical9PartReport expected/deducted consumables"
    )
    if status == "FAIL":
        return ConstraintCheck("inventory_ledger", "FAIL", source, max(1, violations), detail)
    if (
        status == "PASS" and conservation.get("ok") is True
        and expected is not None and expected == deducted
    ):
        return ConstraintCheck("inventory_ledger", "PASS", source, 0, detail)
    return ConstraintCheck("inventory_ledger", "UNKNOWN", source, None, detail)


def _bom_leg_violations(audits: Mapping[str, Any]) -> tuple[int, int]:
    bom = _audit_row(audits, "bom")
    legs = _audit_row(audits, "legs")
    bom_violations = sum(_item_count(bom.get(key)) for key in (
        "missing_part_ids", "extra_part_ids", "duplicate_part_ids", "custody_violations",
    ))
    leg_violations = sum(_item_count(legs.get(key)) for key in (
        "missing_leg_keys", "duplicate_delivery_count", "discrepancy_count", "discrepancies",
    ))
    return bom_violations, leg_violations


def _bom_leg_check(audits: Mapping[str, Any], name: str) -> ConstraintCheck:
    bom = _audit_row(audits, "bom")
    legs = _audit_row(audits, "legs")
    bom_status = bom.get("status")
    legs_status = legs.get("status")
    bom_violations, leg_violations = _bom_leg_violations(audits)
    violations = bom_violations + leg_violations
    source = f"audits.bom + audits.legs: physical BOM/custody/transport evidence for {name}"
    detail = (
        f"bom_status={bom_status}, legs_status={legs_status}, "
        f"bom_violations={bom_violations}, leg_violations={leg_violations}"
    )
    if "FAIL" in (bom_status, legs_status):
        return ConstraintCheck(name, "FAIL", source, max(1, violations), detail)
    if bom_status == legs_status == "PASS":
        return ConstraintCheck(name, "PASS", source, 0, detail)
    return ConstraintCheck(name, "UNKNOWN", source, None, detail)


def _nonnegative_counter(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _replenishment_dispatch_check(report: Any, audits: Mapping[str, Any]) -> ConstraintCheck:
    wms_status = _audit_row(audits, "wms").get("status")
    legs_status = _audit_row(audits, "legs").get("status")
    mode = getattr(report, "asrs_replenishment_mode", None)
    dispatches = _nonnegative_counter(getattr(report, "asrs_replenishment_dispatches", None))
    deliveries = _nonnegative_counter(getattr(report, "asrs_replenishment_deliveries", None))
    failures = _nonnegative_counter(getattr(report, "asrs_dispatch_failures", None))
    undelivered = (
        max(0, dispatches - deliveries)
        if dispatches is not None and deliveries is not None else None
    )
    source = (
        "audits.wms + audits.legs + Physical9PartReport ASRS mode/dispatch/delivery/failure counters"
    )
    detail = (
        f"wms_status={wms_status}, legs_status={legs_status}, mode={mode!r}, "
        f"dispatches={dispatches}, deliveries={deliveries}, failures={failures}, "
        f"undelivered={undelivered}"
    )
    explicit_failure = bool(failures and failures > 0) or bool(undelivered and undelivered > 0)
    if explicit_failure:
        violations = (failures or 0) + (undelivered or 0)
        return ConstraintCheck(
            "replenishment_dispatch", "FAIL", source, max(1, violations), detail,
        )
    counters_complete = (
        isinstance(mode, str) and bool(mode.strip())
        and dispatches is not None and deliveries is not None and failures is not None
    )
    if wms_status == legs_status == "PASS" and counters_complete:
        return ConstraintCheck("replenishment_dispatch", "PASS", source, 0, detail)
    return ConstraintCheck("replenishment_dispatch", "UNKNOWN", source, None, detail)


def _map_physical_audit_constraints(snapshot: Any, report: Any, audits: Mapping[str, Any] | None) -> Any:
    """Fill only uncaptured physical checks; engine observations remain authoritative."""
    if audits is None:
        return snapshot
    mapped = {
        "inventory_ledger": _inventory_ledger_check(audits),
        "custody_traceability": _bom_leg_check(audits, "custody_traceability"),
        "material_causality": _bom_leg_check(audits, "material_causality"),
        "replenishment_dispatch": _replenishment_dispatch_check(report, audits),
    }
    checks = tuple(
        mapped.get(check.name, check)
        if check.name in _PHYSICAL_AUDIT_CONSTRAINTS and check.evidence_source == "not_captured"
        else check
        for check in snapshot.resolved_checks()
    )
    return replace(snapshot, constraint_checks=checks)


def build_objective_evidence(
    report: Any, engine: Any, *, horizon_s: float, putaway_observed: bool | None = None,
    audits: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Evaluate V1 and V2 from the same real engine/order snapshot.

    The serialized physical driver owns order state outside ``engine.wagons``.
    For a fully assembled cohort, report facts therefore replace only the empty
    V1 order sequence (all residual-work values are then exactly zero).  An open
    cohort retains the mismatch and becomes explicitly incomparable instead of
    inventing a residual-work estimator or a completion timestamp.
    """
    snapshot = GlobalObjectiveEvaluator.capture_engine(
        engine, horizon_s=float(horizon_s), source="stage_j_physical_driver",
    )
    orders = order_clock_inputs(report.wagon_records)
    adaptation = "ENGINE_ORDER_SNAPSHOT"
    if not snapshot.orders and orders and all(
        order.assembly_completed_s is not None
        and order.assembly_completed_s <= snapshot.evaluation_horizon_s for order in orders
    ):
        observations = tuple(OrderObservation(
            order_id=order.order_id,
            released_s=order.external_arrival_s,
            due_s=order.external_arrival_s + 10800.0,
            completed_s=order.assembly_completed_s,
            tardiness_weight=1.0,
            residual_work_s=0.0,
            admitted_s=order.disassembly_start_s,
            shop_entry_s=order.disassembly_start_s,
        ) for order in orders)
        snapshot = replace(snapshot, orders=observations)
        adaptation = "REPORT_ORDER_FACTS_COMPLETE_COHORT_ZERO_RESIDUAL"
    elif not snapshot.orders and orders:
        adaptation = "OPEN_COHORT_ENGINE_ORDER_GRAIN_MISMATCH_RESIDUAL_UNKNOWN"
    snapshot = _map_physical_audit_constraints(snapshot, report, audits)
    v1 = GlobalObjectiveEvaluator.evaluate(snapshot)
    if putaway_observed is None:
        putaway_observed = bool(report.putaway_receipts or report.putaway_all_completed)
    window = ClockWindow(
        horizon_s=snapshot.evaluation_horizon_s,
        putaway_observed=putaway_observed,
    )
    v2 = evaluate_objective_v2(snapshot, orders, window=window, v1_result=v1)
    objective_v1 = v1.as_record()
    objective_v1["legacy_report"] = report.to_dict()
    objective_v1["snapshot_source"] = snapshot.source
    objective_v1["order_snapshot_adaptation"] = adaptation
    objective_v2 = v2.as_record()
    objective_v2["order_fact_source"] = "Physical9PartReport.wagon_records"
    objective_v2["comparability"] = {
        "status": "COMPARABLE_COHORT" if v2.diagnostics.get("source_mapping_valid") else "INCOMPARABLE",
        "reasons": list(v2.ineligibility_reasons),
        "order_snapshot_adaptation": adaptation,
        "due_clock_basis": "external_arrival_s + common 10800 s service limit",
        "grain": "exogenous wagon/order; assembly completion is distinct from putaway receipt",
    }
    return objective_v1, objective_v2


def _audit_status(*, failed: bool, incomplete: bool, unknown: bool = False) -> str:
    if failed:
        return "FAIL"
    if unknown:
        return "UNKNOWN"
    if incomplete:
        return "BUSINESS_INCOMPLETE"
    return "PASS"


def build_audits(
    report: Any, engine: Any, config: Any, *, wms: Any | None = None,
    job_legs: Mapping[int, Any] | None = None,
) -> dict[str, Any]:
    """Derive expected legs/parts from BOM and retain structured failures."""
    records = tuple(report.wagon_records)
    wagon_ids = tuple(int(row["wagon_id"]) for row in records)
    contract = BatchingContract.single_part(config.process_topology_mode)
    expected_legs = {
        leg.leg_key: leg
        for wagon_id in wagon_ids for leg in expected_legs_for_wagon(wagon_id, contract)
    }
    expected_parts = {
        part.instance_id
        for wagon_id in wagon_ids for part in generate_wagon_bom_9part(wagon_id)
    }
    receipts = report.physical_receipts if isinstance(report.physical_receipts, Mapping) else {}
    per_wagon_receipts = receipts.get("per_wagon")
    observed_legs: dict[str, Mapping[str, Any]] = {}
    if isinstance(per_wagon_receipts, Mapping):
        for row in per_wagon_receipts.values():
            if isinstance(row, Mapping) and isinstance(row.get("legs"), Mapping):
                observed_legs.update(row["legs"])
    verified = {key for key, row in observed_legs.items() if row.get("status") == "verified"}
    delivered_jobs: Counter[int] = Counter()
    if job_legs is not None:
        delivered_jobs = Counter(
            int(row[2]) for row in engine.event_log
            if isinstance(row, (list, tuple)) and len(row) == 4
            and row[1] == "delivered" and type(row[2]) is int and int(row[2]) in job_legs
        )
    duplicate_deliveries = sum(count - 1 for count in delivered_jobs.values() if count > 1)
    discrepancies = list(receipts.get("discrepancies", ()))
    missing_legs = sorted(set(expected_legs) - verified)
    legs_evidence_available = isinstance(per_wagon_receipts, Mapping) and all(
        str(wagon_id) in per_wagon_receipts for wagon_id in wagon_ids
    )
    legs_incomplete = bool(missing_legs) or report.wagons_incomplete > 0
    legs_failed = legs_evidence_available and (
        bool(discrepancies) or duplicate_deliveries > 0
        or (report.wagons_incomplete == 0 and bool(missing_legs))
    )
    legs = {
        "status": _audit_status(
            failed=legs_failed, incomplete=legs_incomplete and legs_evidence_available,
            unknown=not legs_evidence_available,
        ),
        "reason": None if legs_evidence_available else "PHYSICAL_RECEIPTS_PER_WAGON_UNAVAILABLE",
        "expected_count": len(expected_legs), "released_count": int(report.released_legs_count),
        "verified_count": len(verified), "missing_count": len(missing_legs),
        "missing_leg_keys": missing_legs, "duplicate_delivery_count": duplicate_deliveries,
        "discrepancy_count": len(discrepancies), "discrepancies": discrepancies,
        "evidence_source": "BOM expected_legs_for_wagon + physical_receipts + engine.event_log",
    }

    actual_part_ids = [str(part) for row in records for part in row.get("part_ids", ())]
    actual_counts = Counter(actual_part_ids)
    missing_parts = sorted(expected_parts - set(actual_part_ids))
    extra_parts = sorted(set(actual_part_ids) - expected_parts)
    duplicate_parts = sorted(part for part, count in actual_counts.items() if count > 1)
    custody_violations = (
        list(report.ownership_violations) + list(report.genealogy_violations)
        + list(report.unmatched_parts)
    )
    bom_failed = bool(missing_parts or extra_parts or duplicate_parts or custody_violations)
    bom = {
        "status": _audit_status(failed=bom_failed, incomplete=False),
        "expected_part_count": len(expected_parts), "observed_part_count": len(actual_part_ids),
        "missing_part_ids": missing_parts, "extra_part_ids": extra_parts,
        "duplicate_part_ids": duplicate_parts, "custody_violations": custody_violations,
        "evidence_source": "generate_wagon_bom_9part + wagon_records + ownership reconciliation",
    }

    if wms is None:
        wms_audit = {
            "status": "UNKNOWN", "reason": "WMS_CONSERVATION_EVIDENCE_UNAVAILABLE",
            "expected_consumables": dict(report.wms_expected_consumables),
            "deducted_consumables": dict(report.wms_deducted_consumables),
        }
    else:
        conservation = wms.inventory_conservation_audit()
        consumption_mismatch = dict(report.wms_expected_consumables) != dict(report.wms_deducted_consumables)
        wms_failed = not conservation["ok"] or (report.wagons_incomplete == 0 and consumption_mismatch)
        wms_audit = {
            "status": _audit_status(
                failed=wms_failed, incomplete=consumption_mismatch and report.wagons_incomplete > 0,
            ),
            "reason": None, "expected_consumables": dict(report.wms_expected_consumables),
            "deducted_consumables": dict(report.wms_deducted_consumables),
            "stockout_holds": int(report.wms_stockout_holds), "conservation": conservation,
            "evidence_source": "driver.wms.inventory_conservation_audit + physical report demand",
        }

    putaway_receipts = tuple(report.putaway_receipts)
    receipt_wagons = [int(row["wagon_id"]) for row in putaway_receipts]
    completed_putaway = {int(row["wagon_id"]) for row in putaway_receipts if row.get("completed")}
    duplicate_putaway = sorted(wagon for wagon, count in Counter(receipt_wagons).items() if count > 1)
    missing_putaway = sorted(set(wagon_ids) - completed_putaway)
    missing_putaway_receipts = sorted(set(wagon_ids) - set(receipt_wagons))
    putaway_enabled = bool(config.enable_finished_putaway)
    # Every assembled wagon must produce a putaway receipt; an in-flight putaway
    # truncated at the 24h horizon is business-incomplete rather than a receipt audit failure.
    putaway_failed = bool(duplicate_putaway) or (
        putaway_enabled and report.wagons_incomplete == 0 and bool(missing_putaway_receipts)
    )
    putaway = {
        "status": _audit_status(
            failed=putaway_failed, incomplete=putaway_enabled and bool(missing_putaway),
            unknown=not putaway_enabled,
        ),
        "enabled": putaway_enabled, "expected_count": len(wagon_ids) if putaway_enabled else None,
        "receipt_count": len(putaway_receipts), "completed_count": len(completed_putaway),
        "missing_wagon_ids": missing_putaway if putaway_enabled else [],
        "missing_receipt_wagon_ids": missing_putaway_receipts if putaway_enabled else [],
        "duplicate_wagon_ids": duplicate_putaway, "receipts": _jsonable(putaway_receipts),
        "evidence_source": "Physical9PartReport.putaway_receipts",
        "reason": None if putaway_enabled else "FINISHED_PUTAWAY_NOT_ENABLED",
    }

    headway = int(engine.headway_violations)
    safety_failed = bool(report.collisions or report.exclusive_violations or report.deadlocks or headway)
    safety = {
        "status": _audit_status(failed=safety_failed, incomplete=False),
        "collisions": int(report.collisions), "exclusive_violations": int(report.exclusive_violations),
        "deadlocks": int(report.deadlocks), "headway_violations": headway,
        "evidence_source": "physical report counters + engine.headway_violations + deadlock monitor",
    }
    categories = {"legs": legs, "bom": bom, "wms": wms_audit, "putaway": putaway, "safety": safety}
    failed = [name for name, row in categories.items() if row["status"] == "FAIL"]
    unknown = [name for name, row in categories.items() if row["status"] == "UNKNOWN"]
    business_complete = not any(row["status"] == "BUSINESS_INCOMPLETE" for row in categories.values())
    return {
        **categories,
        "classification": {
            "simulation_completed": True,
            "business_completed": business_complete,
            "audit_status": "FAIL" if failed else "UNKNOWN" if unknown else "PASS",
            "failed_categories": failed, "unknown_categories": unknown,
            "industrial_feasibility": "UNKNOWN" if unknown else "FAIL" if failed else "PASS",
            "industrial_feasibility_note": (
                "Simulation/audit completion is not site-calibrated industrial acceptance; "
                "V2 rank eligibility is reported separately."
            ),
        },
    }


def term_registry_evidence() -> tuple[dict[str, Any], list[str]]:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        overlap = list(validate_term_registry())
    messages = list(overlap)
    messages.extend(str(row.message) for row in caught if str(row.message) not in messages)
    specs = {term_id: _jsonable(spec) for term_id, spec in sorted(TERM_REGISTRY.items())}
    return {"terms": specs, "validation_warnings": messages, "global_accounting": False}, messages


def build_case_evidence(
    *, case_id: str, report: Any, driver: Any, config: Any, effective_config: Mapping[str, Any],
    workload: Any, provenance: Mapping[str, Any], decision_traces: Sequence[Any],
    wall_elapsed_s: float,
) -> dict[str, Any]:
    """Collect one completed physical run without changing the legacy report."""
    engine = driver.engine
    audits = build_audits(report, engine, config, wms=driver.wms, job_legs=driver.job_legs)
    facts = clock_window_facts(
        report.wagon_records, horizon_s=float(config.horizon_s),
        putaway_observed=bool(config.enable_finished_putaway),
    )
    objective_v1, objective_v2 = build_objective_evidence(
        report, engine, horizon_s=config.horizon_s,
        putaway_observed=bool(config.enable_finished_putaway), audits=audits,
    )
    closure = collect_closure_concurrency(engine, facts["closure_end_s"])
    registry, registry_warnings = term_registry_evidence()
    run_warnings = list(registry_warnings)
    if config.timing_profile == "F1_default":
        run_warnings.append("F1_default is sensitivity-only parametric timing; no T2 claim or asset is used")
    if objective_v2["evaluation_scope"] != "FULL":
        run_warnings.append("V2 full lexicographic rank is unavailable; see ineligibility_reasons")
    if closure["status"] != "OBSERVED":
        run_warnings.append("Closure concurrency is UNKNOWN; legacy clipped statistics are not substituted")
    classification = dict(audits["classification"])
    audits["classification"] = classification
    if objective_v2["eligible_for_acceptance"] and classification["audit_status"] == "PASS":
        classification["industrial_feasibility"] = "PASS"
        classification["industrial_feasibility_basis"] = "complete model evidence only; not field acceptance"
    elif classification["audit_status"] == "FAIL":
        classification["industrial_feasibility"] = "FAIL"
        classification["industrial_feasibility_basis"] = "one or more physical/business audits failed"
    else:
        classification["industrial_feasibility"] = "UNKNOWN"
        classification["industrial_feasibility_basis"] = (
            "V2 is not full eligible evidence; no-r3/scoped or missing constraints cannot prove complete feasibility"
        )
    if classification["audit_status"] == "FAIL":
        status = "AUDIT_FAILED"
    elif not classification["business_completed"]:
        status = "BUSINESS_INCOMPLETE"
    else:
        status = "COMPLETED"
    case = {
        "schema_version": CASE_SCHEMA_VERSION, "case_id": case_id, "status": status,
        "actuation_enabled": False, "development_only": True,
        "provenance": _jsonable(provenance), "config": _jsonable(effective_config),
        "workload": {**_jsonable(workload), "input_sha256": sha256_json(workload)},
        "objective_v1": objective_v1, "objective_v2": objective_v2,
        "clocks": facts["summary"].as_record(),
        "windows": {
            "horizon_s": float(config.horizon_s),
            "legacy_observed_end_s": float(report.observed_end_s),
            "closure_end_s": float(facts["closure_end_s"]),
            "closure_rule": "max(last assembly,last valid putaway); open/unobserved=horizon; empty=0",
            "legacy_field_modified": False,
        },
        "concurrency": {
            "status": closure["status"], "legacy": _jsonable(report.concurrency_summary),
            "closure": closure, "legacy_reused_for_closure": False,
        },
        "audits": audits, "decision_trace": _jsonable(tuple(decision_traces)),
        "term_registry": registry, "warnings": run_warnings,
        "scheduling_actions": extract_scheduling_actions(engine.event_log),
        "deterministic_digest": "", "wall_elapsed_s": float(wall_elapsed_s),
    }
    case["deterministic_digest"] = deterministic_digest(case)
    canonical_json(case)
    return case


def failure_case(
    *, case_id: str, error: BaseException, config: Mapping[str, Any], workload: Any,
    provenance: Mapping[str, Any], status: str = "FAILED", wall_elapsed_s: float = 0.0,
) -> dict[str, Any]:
    """Retain a strict structured case when construction or execution fails."""
    unknown = {"status": "UNKNOWN", "reason": f"{type(error).__name__}: {error}"}
    registry, messages = term_registry_evidence()
    case = {
        "schema_version": CASE_SCHEMA_VERSION, "case_id": case_id, "status": status,
        "actuation_enabled": False, "development_only": True,
        "provenance": _jsonable(provenance), "config": _jsonable(config),
        "workload": {**_jsonable(workload), "input_sha256": sha256_json(workload)},
        "objective_v1": unknown, "objective_v2": unknown,
        "clocks": unknown,
        "windows": {"legacy_observed_end_s": None, "closure_end_s": None, **unknown},
        "concurrency": unknown, "audits": {name: dict(unknown) for name in ("legs", "bom", "wms", "putaway", "safety")},
        "decision_trace": [], "term_registry": registry,
        "warnings": messages + ["Execution failed; no legacy or synthetic success evidence was substituted"],
        "scheduling_actions": [], "failure": {"type": type(error).__name__, "message": str(error)},
        "deterministic_digest": "", "wall_elapsed_s": float(wall_elapsed_s),
    }
    case["deterministic_digest"] = deterministic_digest(case)
    canonical_json(case)
    return case


def ensure_external_out_dir(path: str | os.PathLike[str], repo_root: str | os.PathLike[str]) -> Path:
    """Reject checkout descendants after resolving symlinks and Windows junctions."""
    destination = Path(path).expanduser().resolve(strict=False)
    root = Path(repo_root).resolve(strict=True)
    if destination == root or root in destination.parents:
        raise ValueError("--out-dir must resolve outside the repository (including junction targets)")
    if destination.exists() and not destination.is_dir():
        raise ValueError("--out-dir must be a directory")
    return destination


def atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    """Write strict UTF-8 JSON atomically in the destination filesystem."""
    text = json.dumps(_jsonable(payload), ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=path.parent,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as stream:
            temporary = stream.name
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and os.path.exists(temporary):
            os.unlink(temporary)


def write_case(out_dir: Path, case: Mapping[str, Any]) -> Path:
    missing = [key for key in REQUIRED_CASE_FIELDS if key not in case]
    if missing:
        raise ValueError(f"case is missing required fields: {missing}")
    canonical_json(case)
    if case["deterministic_digest"] != deterministic_digest(case):
        raise ValueError("case deterministic_digest does not match its semantic payload")
    case_id = str(case["case_id"])
    safe_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", case_id)
    if not safe_id or safe_id != case_id:
        raise ValueError("case_id must contain only portable filename characters")
    path = out_dir / "cases" / f"{safe_id}.json"
    if path.exists():
        existing = json.loads(path.read_text(encoding="utf-8"))
        if existing.get("case_id") != case_id:
            raise ValueError(f"refusing to overwrite a different case at {path.name}")
    atomic_write_json(path, case)
    return path


def write_index(out_dir: Path, index: Mapping[str, Any]) -> Path:
    path = out_dir / "index.json"
    atomic_write_json(path, index)
    return path


__all__ = [
    "CASE_SCHEMA_VERSION", "INDEX_SCHEMA_VERSION", "REQUIRED_CASE_FIELDS",
    "atomic_write_json", "build_audits", "build_case_evidence", "build_objective_evidence",
    "canonical_json", "clock_window_facts", "collect_closure_concurrency",
    "concurrency_from_intervals", "deterministic_digest", "ensure_external_out_dir",
    "extract_scheduling_actions", "failure_case", "order_clock_inputs", "sha256_json",
    "term_registry_evidence", "write_case", "write_index",
]
