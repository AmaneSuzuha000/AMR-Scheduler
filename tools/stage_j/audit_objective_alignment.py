"""Independent, fail-closed Stage J objective/clock/provenance alignment audit.

The auditor reads detached evidence only.  It never runs a solver, mutates a case,
or treats a local winner/realized run as prospective counterfactual evidence.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, fields, is_dataclass, replace
from pathlib import Path
from typing import Any

from amr_sched.stage_j.clocks import (
    ClockWindow,
    OrderClockInput,
    compute_closure_end_s,
    summarize_order_clocks,
)
from amr_sched.stage_j.evidence import (
    atomic_write_json,
    deterministic_digest,
    ensure_external_out_dir,
)
from amr_sched.stage_j.term_registry import REQUIRED_TERM_IDS, TERM_REGISTRY
from amr_sched.unified_runtime.objective_contract import (
    REQUIRED_CONSTRAINTS,
    STATUS_FAIL,
    STATUS_NA,
    STATUS_PASS,
    STATUS_UNKNOWN,
)

SCHEMA_VERSION = "stage-j.alignment.v1"
CASE_SCHEMA = "stage-j.case.v1"
INDEX_SCHEMA = "stage-j.index.v1"
FIXED_SNAPSHOT_SCHEMA = "stage-j.fixed_snapshot.v1"
SEVERITIES = ("ERROR", "WARNING", "INFO")
ROOT = Path(__file__).resolve().parents[2]
R3_UNKNOWNS = frozenset({"battery_reserve", "charging_capacity"})
CLOCK_FIELDS = (
    "offered_orders", "fixed_denominator", "N_A", "N_3", "N_S", "N_F",
    "completion_rate_fixed", "process_3h_rate_fixed", "service_3h_rate_fixed",
    "putaway_rate_fixed", "process_3h_rate_assembled", "service_3h_rate_assembled",
    "putaway_rate_assembled", "mean_process_s", "mean_service_s", "mean_putaway_s",
    "mean_wait_s",
)
ORDER_FIELDS = (
    "arrived", "disassembly_started", "assembled", "putaway_completed",
    "P_s", "S_s", "F_s", "W_s", "process_on_time", "service_on_time",
)
TAIL_MAPPING = {
    "T_w": "weighted_tardiness_s",
    "E": "order_exposure_seconds",
    "W_res": "residual_work_s",
    "C_ext": "external_cost",
}


@dataclass(frozen=True, slots=True)
class Finding:
    severity: str
    code: str
    message: str
    case_id: str = ""
    path: str = ""
    expected: Any = None
    actual: Any = None
    original_severity: str | None = None
    expected_scope: bool = False

    def __post_init__(self) -> None:
        if self.severity not in SEVERITIES:
            raise ValueError("invalid finding severity")
        if self.original_severity is None:
            object.__setattr__(self, "original_severity", self.severity)

    @property
    def location(self) -> str:
        return self.path

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "original_severity": self.original_severity,
            "upgraded": self.severity != self.original_severity,
            "code": self.code,
            "message": self.message,
            "case_id": self.case_id,
            "path": self.path,
            "location": self.path,
            "expected": self.expected,
            "actual": self.actual,
            "expected_scope": self.expected_scope,
        }

    as_dict = to_dict


@dataclass(frozen=True, slots=True)
class AlignmentAudit:
    case_id: str
    checks: list[dict[str, Any]] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    recomputed: dict[str, Any] = field(default_factory=dict)
    schema_version: str = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        counts = _counts(self.findings)
        return {
            "schema_version": self.schema_version,
            "case_id": self.case_id,
            "checks": self.checks,
            "findings": [row.to_dict() for row in self.findings],
            "counts": counts,
            "recomputed": self.recomputed,
            "summary": _summary(counts),
        }

    as_dict = to_dict


@dataclass(frozen=True, slots=True)
class PairAudit:
    left_case_id: str
    right_case_id: str
    status: str
    reasons: list[str] = field(default_factory=list)
    outcome: str = "NOT_IDENTIFIABLE"
    left_rank_key: list[float] | None = None
    right_rank_key: list[float] | None = None
    findings: list[Finding] = field(default_factory=list)
    schema_version: str = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        counts = _counts(self.findings)
        return {
            "schema_version": self.schema_version,
            "left_case_id": self.left_case_id,
            "right_case_id": self.right_case_id,
            "status": self.status,
            "comparison_status": self.status,
            "outcome": self.outcome,
            "reasons": self.reasons,
            "left_rank_key": self.left_rank_key,
            "right_rank_key": self.right_rank_key,
            "findings": [row.to_dict() for row in self.findings],
            "counts": counts,
            "summary": {
                **_summary(counts),
                "prospective_comparison": self.status,
                "outcome": self.outcome,
            },
        }

    as_dict = to_dict


@dataclass(frozen=True, slots=True)
class TermAccountingAudit:
    findings: list[Finding] = field(default_factory=list)
    terms_checked: int = 0
    accounting_entries_checked: int = 0
    schema_version: str = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        counts = _counts(self.findings)
        return {
            "schema_version": self.schema_version,
            "terms_checked": self.terms_checked,
            "accounting_entries_checked": self.accounting_entries_checked,
            "findings": [row.to_dict() for row in self.findings],
            "counts": counts,
            "summary": _summary(counts),
        }

    as_dict = to_dict


def _counts(findings: Iterable[Finding]) -> dict[str, int]:
    rows = list(findings)
    return {
        "error": sum(row.severity == "ERROR" for row in rows),
        "warning": sum(row.severity == "WARNING" for row in rows),
        "info": sum(row.severity == "INFO" for row in rows),
    }


def _summary(counts: Mapping[str, int]) -> dict[str, Any]:
    if counts["error"]:
        status = "FAIL"
    elif counts["warning"]:
        status = "PASS_WITH_WARNINGS_NOT_FORMAL_ACCEPTANCE"
    else:
        status = "ALIGNED"
    return {
        "status": status,
        "formal_acceptance": False,
        "note": "Audit alignment is not industrial/site acceptance; UNKNOWN never means PASS.",
    }


def _finding(
    findings: list[Finding], severity: str, code: str, message: str,
    case_id: str = "", path: str = "", expected: Any = None, actual: Any = None,
    *, expected_scope: bool = False,
) -> None:
    findings.append(Finding(
        severity, code, message, case_id, path, expected, actual,
        expected_scope=expected_scope,
    ))


def _check(
    checks: list[dict[str, Any]], name: str, status: str,
    expected: Any = None, actual: Any = None, detail: str = "",
) -> None:
    checks.append({
        "name": name, "status": status, "expected": expected,
        "actual": actual, "detail": detail,
    })


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _sequence(value: Any) -> tuple[Any, ...]:
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return tuple(value)
    return ()


def _same(left: Any, right: Any) -> bool:
    if isinstance(left, (int, float)) and not isinstance(left, bool) and isinstance(
        right, (int, float)
    ) and not isinstance(right, bool):
        return math.isfinite(float(left)) and math.isfinite(float(right)) and float(left) == float(right)
    return left == right


def _raw_orders(case: Mapping[str, Any]) -> tuple[Mapping[str, Any], ...]:
    direct = case.get("orders", case.get("raw_order_events"))
    if direct is None:
        direct = _mapping(_mapping(case.get("objective_v1")).get("legacy_report")).get("wagon_records")
    rows = _sequence(direct)
    return tuple(row for row in rows if isinstance(row, Mapping))


def _clock_inputs(rows: Iterable[Mapping[str, Any]]) -> tuple[OrderClockInput, ...]:
    return tuple(OrderClockInput(
        order_id=row.get("order_id", row.get("wagon_id")),
        external_arrival_s=row.get("external_arrival_s", row.get("release_s")),
        disassembly_start_s=row.get("disassembly_start_s", row.get("shop_entry_s")),
        assembly_completed_s=row.get("assembly_completed_s", row.get("completed_s")),
        putaway_receipt_s=row.get("putaway_receipt_s"),
    ) for row in rows)


def _finite_tree(value: Any, path: str = "$") -> str | None:
    if isinstance(value, float) and not math.isfinite(value):
        return path
    if isinstance(value, Mapping):
        for key, item in value.items():
            found = _finite_tree(item, f"{path}.{key}")
            if found:
                return found
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        for index, item in enumerate(value):
            found = _finite_tree(item, f"{path}[{index}]")
            if found:
                return found
    return None


def _compare_summary(
    reported: Mapping[str, Any], actual: Any, *, case_id: str, prefix: str,
    findings: list[Finding], required: bool = True,
) -> None:
    expected = actual.as_record()
    for name in CLOCK_FIELDS:
        if name not in reported:
            if not required:
                continue
            _finding(findings, "ERROR", "CLOCK_FIELD_MISSING", f"Missing clock field {name}.",
                     case_id, f"{prefix}.{name}", expected[name], None)
        elif not _same(reported[name], expected[name]):
            _finding(findings, "ERROR", "CLOCK_MISMATCH", f"Clock field {name} is not reproducible.",
                     case_id, f"{prefix}.{name}", expected[name], reported[name])
    reported_orders = {
        _mapping(row).get("order_id"): _mapping(row) for row in _sequence(reported.get("orders"))
    }
    for row in (expected["orders"] if required or "orders" in reported else ()):
        order_id = row["order_id"]
        observed = reported_orders.get(order_id)
        if observed is None:
            _finding(findings, "ERROR", "CLOCK_ORDER_MISSING", "Raw order is missing from clock evidence.",
                     case_id, f"{prefix}.orders", order_id, sorted(reported_orders, key=str))
            continue
        for name in ORDER_FIELDS:
            if name in observed and not _same(observed[name], row[name]):
                _finding(findings, "ERROR", "ORDER_CLOCK_MISMATCH",
                         f"Order {order_id!r} field {name} disagrees with raw events.",
                         case_id, f"{prefix}.orders[{order_id}].{name}", row[name], observed[name])


def _validate_order_math(summary: Any, case_id: str, prefix: str, findings: list[Finding]) -> None:
    horizon = summary.horizon_s
    for row in summary.orders:
        location = f"{prefix}.orders[{row.order_id}]"
        durations = (row.P, row.S, row.F, row.W)
        if any(value is not None and (value < 0.0 or value > horizon) for value in durations):
            _finding(findings, "ERROR", "CLOCK_DURATION_RANGE",
                     "Observed P/S/F/W durations must be nonnegative and no greater than the window.",
                     case_id, location, f"0 <= duration <= {horizon}", row.as_record())
        if row.assembled:
            if row.W is None or row.P is None or row.S is None or not _same(row.S, row.W + row.P):
                _finding(findings, "ERROR", "CLOCK_IDENTITY", "Assembled orders require S = W + P.",
                         case_id, location, "S=W+P", row.as_record())
            if row.process_on_time != (row.P is not None and row.P <= summary.process_limit_s):
                _finding(findings, "ERROR", "PROCESS_LIMIT_PROPAGATION",
                         "Process 3h flag does not use the process clock.", case_id, location)
            if row.service_on_time != (row.S is not None and row.S <= summary.process_limit_s):
                _finding(findings, "ERROR", "SERVICE_LIMIT_PROPAGATION",
                         "Service 3h flag does not use the service clock.", case_id, location)
        elif any(value is not None for value in (row.P, row.S, row.F)):
            _finding(findings, "ERROR", "CENSORING_LEAK", "Unfinished order acquired a complete duration.",
                     case_id, location, None, row.as_record())
        if not row.putaway_completed and row.F is not None:
            _finding(findings, "ERROR", "PUTAWAY_CENSORING_LEAK",
                     "Unobserved/unfinished putaway must not acquire F.", case_id, location)
    n = summary.offered_orders
    if not (0 <= summary.N_3 <= summary.N_A <= n) or not (0 <= summary.N_S <= summary.N_A):
        _finding(findings, "ERROR", "COUNT_INVARIANT", "Require 0<=N_3,N_S<=N_A<=fixed denominator.",
                 case_id, prefix, actual=summary.as_record())
    if summary.N_F is not None and not (0 <= summary.N_F <= summary.N_A):
        _finding(findings, "ERROR", "PUTAWAY_COUNT_INVARIANT", "Require 0<=N_F<=N_A when observed.",
                 case_id, prefix, actual=summary.N_F)
    if not summary.putaway_observed and summary.N_F is not None:
        _finding(findings, "ERROR", "UNOBSERVED_PUTAWAY_COUNT",
                 "Unobserved putaway must retain N_F=None, never zero.", case_id, prefix)


def _fixed_to_case(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    horizon = snapshot.get("horizon_s", 86400.0)
    observed = snapshot.get("putaway_observed", False)
    expected = _mapping(snapshot.get("expected"))
    clocks = dict(_mapping(snapshot.get("clocks")))
    clocks.setdefault("horizon_s", horizon)
    clocks.setdefault("process_limit_s", snapshot.get("process_limit_s", 10800.0))
    clocks.setdefault("putaway_observed", observed)
    for key, value in expected.items():
        if key != "closure_end_s":
            clocks.setdefault(key, value)
    return {
        "schema_version": CASE_SCHEMA,
        "case_id": str(snapshot.get("case_id", "fixed-snapshot")),
        "status": "FIXED_SNAPSHOT",
        "config": {"horizon_s": horizon, "enable_finished_putaway": observed},
        "windows": {"horizon_s": horizon, "closure_end_s": expected.get("closure_end_s")},
        "clocks": clocks,
        "orders": snapshot.get("orders", ()),
        "objective_v1": snapshot.get("objective_v1", {}),
        "objective_v2": snapshot.get("objective_v2", {}),
        "decision_trace": snapshot.get("decision_trace", ()),
        "term_registry": snapshot.get("term_registry"),
        "comparison_context": snapshot.get("comparison_context"),
        "_fixed_snapshot": True,
        "_fixed_expected": dict(expected),
    }


def _audit_clocks(case: Mapping[str, Any], case_id: str, findings: list[Finding], checks: list[dict[str, Any]]) -> dict[str, Any]:
    rows = _raw_orders(case)
    windows = _mapping(case.get("windows"))
    clocks = _mapping(case.get("clocks"))
    config = _mapping(case.get("config"))
    horizon = windows.get("horizon_s", clocks.get("horizon_s", config.get("horizon_s")))
    putaway_observed = clocks.get("putaway_observed", config.get("enable_finished_putaway", False))
    limit = clocks.get("process_limit_s", 10800.0)
    try:
        orders = _clock_inputs(rows)
        window = ClockWindow(horizon_s=horizon, process_limit_s=limit, putaway_observed=putaway_observed)
        summary = summarize_order_clocks(orders, window)
        closure = compute_closure_end_s(orders, window)
    except (TypeError, ValueError) as exc:
        _finding(findings, "ERROR", "RAW_CLOCK_INVALID", f"Raw order/window evidence is invalid: {exc}",
                 case_id, "clocks", "valid exogenous order events", str(exc))
        _check(checks, "independent_clock_recomputation", "ERROR", actual=str(exc))
        return {}
    record = summary.as_record()
    fixed = case.get("_fixed_snapshot") is True
    _compare_summary(clocks, summary, case_id=case_id, prefix="clocks", findings=findings,
                     required=not fixed)
    _validate_order_math(summary, case_id, "clocks", findings)
    if (not fixed or "closure_end_s" in _mapping(case.get("_fixed_expected"))) and not _same(
        windows.get("closure_end_s"), closure
    ):
        _finding(findings, "ERROR", "CLOSURE_MISMATCH", "Closure was independently recomputed from raw events.",
                 case_id, "windows.closure_end_s", closure, windows.get("closure_end_s"))
    if (not fixed and (
        not _same(clocks.get("horizon_s"), horizon) or not _same(windows.get("horizon_s"), horizon)
    )):
        _finding(findings, "ERROR", "CONFIG_CLOCK_HORIZON_MISMATCH",
                 "Configured windows.horizon_s and clocks.horizon_s must agree.", case_id, "windows.horizon_s")
    legacy = windows.get("legacy_observed_end_s")
    if legacy is not None and (not isinstance(legacy, (int, float)) or not 0 <= legacy <= closure):
        _finding(findings, "ERROR", "LEGACY_CLOSURE_WINDOW", "Legacy end must lie inside closure.",
                 case_id, "windows.legacy_observed_end_s", f"0<=legacy<={closure}", legacy)
    fixed_expected = _mapping(case.get("_fixed_expected"))
    for name, expected in fixed_expected.items():
        actual = closure if name == "closure_end_s" else record.get(name)
        if not _same(actual, expected):
            _finding(findings, "ERROR", "FIXED_COUNTEREXAMPLE_MISMATCH",
                     f"Fixed snapshot expectation {name} failed.", case_id, name, expected, actual)
    _check(checks, "independent_clock_recomputation", "PASS", actual={
        "N_A": summary.N_A, "N_3": summary.N_3, "N_S": summary.N_S, "N_F": summary.N_F,
        "closure_end_s": closure,
    })
    return {"summary": summary, "record": record, "closure_end_s": closure, "orders": orders, "window": window}


def _constraint_rows(v1: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    rows = _mapping(v1.get("feasibility")).get("checks", ())
    return {
        str(_mapping(row).get("name")): _mapping(row)
        for row in _sequence(rows) if _mapping(row).get("name") is not None
    }


def _audit_constraints(
    case: Mapping[str, Any], case_id: str, findings: list[Finding], checks: list[dict[str, Any]],
) -> None:
    v1 = _mapping(case.get("objective_v1"))
    v2 = _mapping(case.get("objective_v2"))
    rows = _constraint_rows(v1)
    statuses = {name: row.get("status") for name, row in rows.items()}
    for name in REQUIRED_CONSTRAINTS:
        row = rows.get(name)
        path = f"objective_v1.feasibility.checks.{name}"
        if row is None:
            _finding(findings, "ERROR", "REQUIRED_CONSTRAINT_MISSING", "Required V1 constraint is absent.",
                     case_id, path, "explicit UNKNOWN/PASS/FAIL/justified NA", None)
            continue
        status = row.get("status")
        if status not in {STATUS_PASS, STATUS_FAIL, STATUS_UNKNOWN, STATUS_NA}:
            _finding(findings, "ERROR", "CONSTRAINT_STATUS_INVALID", "Constraint must use the four-state contract.",
                     case_id, path, "PASS|FAIL|UNKNOWN|NA", status)
        source = str(row.get("evidence_source", ""))
        if status == STATUS_PASS and (not source or source == "not_captured"):
            _finding(findings, "ERROR", "UNKNOWN_PROMOTED_TO_PASS", "Missing evidence was promoted to PASS.",
                     case_id, path, "verifiable evidence source", source)
        if status == STATUS_FAIL and not (type(row.get("violations")) is int and row["violations"] > 0):
            _finding(findings, "ERROR", "FAIL_WITHOUT_VIOLATION", "FAIL needs a positive violation count.",
                     case_id, path)
        if status == STATUS_NA and (name in REQUIRED_CONSTRAINTS or not str(row.get("detail", "")).strip()):
            severity = "WARNING" if name in REQUIRED_CONSTRAINTS else "ERROR"
            _finding(findings, severity, "NA_NOT_FORMALLY_ACCEPTABLE",
                     "Required NA or unjustified NA cannot support formal acceptance.", case_id, path)
    for name in sorted(set(rows) - set(REQUIRED_CONSTRAINTS)):
        row = rows[name]
        path = f"objective_v1.feasibility.checks.{name}"
        if row.get("status") not in {STATUS_PASS, STATUS_FAIL, STATUS_UNKNOWN, STATUS_NA}:
            _finding(findings, "ERROR", "CONSTRAINT_STATUS_INVALID", "Optional checks also use four states.",
                     case_id, path, actual=row.get("status"))
        if row.get("status") == STATUS_NA and not str(row.get("detail", "")).strip():
            _finding(findings, "ERROR", "NA_NOT_FORMALLY_ACCEPTABLE",
                     "Optional NA needs an explicit basis before lexicographic ranking.", case_id, path)
    expected_aggregate = (
        STATUS_FAIL if STATUS_FAIL in statuses.values()
        else STATUS_UNKNOWN if STATUS_UNKNOWN in statuses.values()
        or any(statuses.get(name) != STATUS_PASS for name in REQUIRED_CONSTRAINTS)
        or STATUS_PASS not in statuses.values()
        else STATUS_PASS
    )
    if v1.get("constraint_status") != expected_aggregate:
        _finding(findings, "ERROR", "CONSTRAINT_AGGREGATE_MISMATCH", "V1 aggregate does not propagate check states.",
                 case_id, "objective_v1.constraint_status", expected_aggregate, v1.get("constraint_status"))
    signature = dict((str(row[0]), row[1]) for row in _sequence(v2.get("constraint_signature"))
                     if len(_sequence(row)) == 2)
    for name in REQUIRED_CONSTRAINTS:
        expected = statuses.get(name, STATUS_UNKNOWN)
        if signature.get(name) != expected:
            _finding(findings, "ERROR", "V1_V2_CONSTRAINT_MISMATCH", "V2 signature must reuse V1 constraint states.",
                     case_id, f"objective_v2.constraint_signature.{name}", expected, signature.get(name))
    if v2.get("constraint_status") != v1.get("constraint_status"):
        _finding(findings, "ERROR", "V1_V2_CONSTRAINT_AGGREGATE_MISMATCH", "V2 aggregate must reuse V1.",
                 case_id, "objective_v2.constraint_status", v1.get("constraint_status"), v2.get("constraint_status"))
    config = _mapping(case.get("config"))
    no_r3 = (
        config.get("actual_r3_attached") is False
        or (config.get("r3_config") is None and config.get("enable_r3_charging") is False)
        or bool(_mapping(v2.get("diagnostics")).get("no_r3_scoped_diagnostic"))
    )
    for name in R3_UNKNOWNS:
        if no_r3 and statuses.get(name) == STATUS_UNKNOWN:
            _finding(findings, "WARNING", "EXPECTED_NO_R3_CONSTRAINT_UNKNOWN",
                     f"{name} remains UNKNOWN in the declared no-r3 scope; this is not PASS.",
                     case_id, f"objective_v1.feasibility.checks.{name}", "UNKNOWN in no-r3 scope", "UNKNOWN",
                     expected_scope=True)
    if no_r3 and v2.get("external_cost_status") == STATUS_UNKNOWN:
        _finding(findings, "WARNING", "EXPECTED_NO_R3_EXTERNAL_COST_UNKNOWN",
                 "External cost is unavailable in no-r3 scope and is excluded, not zeroed.",
                 case_id, "objective_v2.external_cost_status", "UNKNOWN", "UNKNOWN", expected_scope=True)
    audits = _mapping(case.get("audits"))
    mapped_audits = {
        "inventory_ledger": ("wms",),
        "custody_traceability": ("bom", "legs"),
        "material_causality": ("bom", "legs"),
        "replenishment_dispatch": ("wms", "legs"),
    }
    mapping_gap_names = {
        name for name, sources in mapped_audits.items()
        if rows.get(name, {}).get("status") == STATUS_UNKNOWN
        and rows.get(name, {}).get("evidence_source") == "not_captured"
        and all(_mapping(audits.get(source)).get("status") == STATUS_PASS for source in sources)
    }
    for name in (name for name in REQUIRED_CONSTRAINTS if name not in R3_UNKNOWNS):
        known_stage_i_shield_scope = (
            name == "physical_safety_shield"
            and statuses.get(name) == STATUS_UNKNOWN
            and v1.get("snapshot_source") == "stage_j_physical_driver"
            and "physical shield inactive or MetricShield unavailable" in str(
                rows.get(name, {}).get("evidence_source", "")
            )
            and _mapping(audits.get("safety")).get("status") == STATUS_PASS
        )
        if known_stage_i_shield_scope:
            _finding(findings, "WARNING", "KNOWN_STAGE_I_SHIELD_SCOPE_LIMITATION",
                     "Stage I physical driver does not enable continuous MetricShield; discrete guarded "
                     "calendar/tour validation is used instead. The shield remains UNKNOWN, not PASS, "
                     "and full rank remains unavailable.", case_id,
                     f"objective_v1.feasibility.checks.{name}",
                     "declared Stage I physical-driver scope limitation; UNKNOWN and no full rank",
                     statuses.get(name), expected_scope=True)
        elif statuses.get(name) in {STATUS_UNKNOWN, STATUS_NA} and name not in mapping_gap_names:
            _finding(findings, "WARNING", "REQUIRED_EVIDENCE_UNAVAILABLE",
                     f"Required constraint {name} is not formally acceptable.", case_id,
                     f"objective_v1.feasibility.checks.{name}", STATUS_PASS, statuses.get(name))
    for name, sources in mapped_audits.items():
        if name in mapping_gap_names:
            _finding(findings, "ERROR", "UPSTREAM_EVIDENCE_MAPPING_GAP",
                     f"J1-D/J1-A contract gap: passing {','.join(sources)} audit evidence was not mapped into {name}.",
                     case_id, f"objective_v1.feasibility.checks.{name}",
                     f"explicit mapping from {sources} or justified UNKNOWN", rows.get(name, {}))
    eligible = v2.get("eligible_for_acceptance") is True
    formal_blocked = (
        any(statuses.get(name) != STATUS_PASS for name in REQUIRED_CONSTRAINTS)
        or v2.get("rank_status") != "AVAILABLE" or v2.get("evaluation_scope") != "FULL"
    )
    if eligible and formal_blocked:
        _finding(findings, "ERROR", "FORMAL_ACCEPTANCE_FAIL_OPEN",
                 "FAIL/required UNKNOWN/NA/scoped or unavailable rank cannot be formally accepted.",
                 case_id, "objective_v2.eligible_for_acceptance", False, True)
    if no_r3:
        if v2.get("evaluation_scope") != "SCOPED_DIAGNOSTIC" or v2.get("rank_status") != "UNAVAILABLE":
            _finding(findings, "ERROR", "NO_R3_SCOPE_OVERCLAIM", "No-r3 evidence cannot be FULL or fully ranked.",
                     case_id, "objective_v2", "SCOPED_DIAGNOSTIC/UNAVAILABLE",
                     [v2.get("evaluation_scope"), v2.get("rank_status")])
        else:
            _finding(findings, "WARNING", "EXPECTED_SCOPED_DIAGNOSTIC_RANK_UNAVAILABLE",
                     "Full rank is intentionally unavailable; scoped diagnostics are not formal acceptance.",
                     case_id, "objective_v2.rank_status", "UNAVAILABLE", "UNAVAILABLE", expected_scope=True)
    _check(checks, "constraint_four_state_and_acceptance", "PASS", actual={
        "required_constraints": len(REQUIRED_CONSTRAINTS), "aggregate": v1.get("constraint_status"),
        "no_r3": no_r3, "evaluation_scope": v2.get("evaluation_scope"),
    })


def _audit_v1_v2(
    case: Mapping[str, Any], recomputed: Mapping[str, Any], case_id: str,
    findings: list[Finding], checks: list[dict[str, Any]],
) -> None:
    v1 = _mapping(case.get("objective_v1"))
    v2 = _mapping(case.get("objective_v2"))
    objective = _mapping(v2.get("objective"))
    v1_objective = _mapping(v1.get("objective"))
    v1_horizon = v1.get("evaluation_horizon_s")
    v2_horizon = v2.get("horizon_s")
    v2_clock = _mapping(v2.get("clock_summary"))
    if not (_same(v1_horizon, v2_horizon) and _same(v2_horizon, v2_clock.get("horizon_s"))):
        _finding(findings, "ERROR", "EVALUATION_HORIZON_MISMATCH",
                 "V1 evaluation_horizon_s, V2 horizon_s and V2 clock horizon must agree.",
                 case_id, "objective_v2.horizon_s", v1_horizon,
                 [v2_horizon, v2_clock.get("horizon_s")])
    configured_h = _mapping(case.get("windows")).get("horizon_s")
    if configured_h is not None and v2_horizon is not None and not _same(configured_h, v2_horizon):
        _finding(findings, "INFO", "CONFIG_AND_EVALUATION_HORIZONS_DISTINCT",
                 "Configuration/censoring horizon differs from the earlier V1/V2 evaluation boundary; closure remains separate.",
                 case_id, "objective_v2.horizon_s", {"configured_horizon_s": configured_h}, v2_horizon)
    orders = recomputed.get("orders")
    if orders is not None and v1_horizon is not None:
        try:
            summary = summarize_order_clocks(orders, ClockWindow(
                horizon_s=v1_horizon, process_limit_s=v2.get("process_limit_s", 10800.0),
                putaway_observed=v2_clock.get("putaway_observed", _mapping(case.get("clocks")).get("putaway_observed", False)),
            ))
            _compare_summary(v2_clock, summary, case_id=case_id, prefix="objective_v2.clock_summary", findings=findings)
            _validate_order_math(summary, case_id, "objective_v2.clock_summary", findings)
            for name in ("N_A", "N_3", "N_F"):
                if not _same(objective.get(name), getattr(summary, name)):
                    _finding(findings, "ERROR", "V2_CLOCK_OBJECTIVE_MISMATCH",
                             f"V2 {name} must come from its evaluation-horizon clock summary.",
                             case_id, f"objective_v2.objective.{name}", getattr(summary, name), objective.get(name))
            if not _same(v2.get("fixed_denominator"), summary.offered_orders):
                _finding(findings, "ERROR", "V2_DENOMINATOR_MISMATCH", "V2 denominator differs from raw offered orders.",
                         case_id, "objective_v2.fixed_denominator", summary.offered_orders, v2.get("fixed_denominator"))
        except (TypeError, ValueError) as exc:
            _finding(findings, "ERROR", "V2_CLOCK_INVALID", f"Cannot independently recompute V2 clocks: {exc}",
                     case_id, "objective_v2.clock_summary")
    for target, source in TAIL_MAPPING.items():
        if target == "C_ext" and v2.get("external_cost_status") != "OBSERVED":
            if objective.get(target) is not None:
                _finding(findings, "ERROR", "UNKNOWN_EXTERNAL_COST_NUMERIC",
                         "Unknown external cost must remain None rather than a zero/numeric rank input.",
                         case_id, "objective_v2.objective.C_ext", None, objective.get(target))
            continue
        if target in objective and source in v1_objective and not _same(objective[target], v1_objective[source]):
            _finding(findings, "ERROR", "V1_TAIL_SEMANTICS_MISMATCH", f"V2 {target} must reuse V1 {source}.",
                     case_id, f"objective_v2.objective.{target}", v1_objective[source], objective[target])
    n_f, c_ext = objective.get("N_F"), objective.get("C_ext")
    complete_vector = n_f is not None and c_ext is not None
    expected_key = None
    if complete_vector and all(name in objective for name in ("N_A", "N_3", "T_w", "E", "W_res")):
        expected_key = [
            -float(objective["N_A"]), -float(objective["N_3"]), -float(n_f),
            float(objective["T_w"]), float(objective["E"]), float(objective["W_res"]), float(c_ext),
        ]
    rank_status = v2.get("rank_status")
    rank_key = v2.get("rank_key")
    if rank_status not in {"AVAILABLE", "UNAVAILABLE"}:
        _finding(findings, "ERROR", "RANK_STATUS_INVALID", "Unknown rank status.", case_id,
                 "objective_v2.rank_status", "AVAILABLE|UNAVAILABLE", rank_status)
    if rank_status == "AVAILABLE":
        if expected_key is None or rank_key is None or list(_sequence(rank_key)) != expected_key:
            _finding(findings, "ERROR", "RANK_KEY_MISMATCH", "Full rank must be (-N_A,-N_3,-N_F,T_w,E,W_res,C_ext).",
                     case_id, "objective_v2.rank_key", expected_key, rank_key)
        if (v2.get("evaluation_scope") != "FULL" or v2.get("constraint_status") != STATUS_PASS
                or bool(_sequence(v2.get("ineligibility_reasons")))):
            _finding(findings, "ERROR", "RANK_UNAVAILABLE_EVIDENCE", "Scoped/non-PASS/ineligible evidence cannot advertise AVAILABLE rank.",
                     case_id, "objective_v2.rank_status", "UNAVAILABLE", rank_status)
    elif rank_key is not None:
        _finding(findings, "ERROR", "UNAVAILABLE_RANK_KEY_PRESENT", "Unavailable full rank must have null rank_key.",
                 case_id, "objective_v2.rank_key", None, rank_key)
    diagnostic = v2.get("diagnostic_rank_key")
    if diagnostic is not None:
        constraint_rows = _constraint_rows(v1)
        non_r3_unavailable = [name for name in REQUIRED_CONSTRAINTS if name not in R3_UNKNOWNS
                              and _mapping(constraint_rows.get(name)).get("status") != STATUS_PASS]
        if non_r3_unavailable:
            _finding(findings, "ERROR", "DIAGNOSTIC_WITH_NON_R3_UNKNOWN",
                     "Six-dimensional diagnostic rank requires all non-r3 required constraints to be PASS.",
                     case_id, "objective_v2.diagnostic_rank_key", None, non_r3_unavailable)
        if n_f is None:
            _finding(findings, "ERROR", "DIAGNOSTIC_WITHOUT_PUTAWAY", "Unobserved putaway cannot yield a complete diagnostic rank.",
                     case_id, "objective_v2.diagnostic_rank_key", None, diagnostic)
        else:
            expected_diagnostic = [
                -float(objective["N_A"]), -float(objective["N_3"]), -float(n_f),
                float(objective["T_w"]), float(objective["E"]), float(objective["W_res"]),
            ]
            if list(_sequence(diagnostic)) != expected_diagnostic:
                _finding(findings, "ERROR", "DIAGNOSTIC_RANK_MISMATCH", "Diagnostic rank has wrong signs/order.",
                         case_id, "objective_v2.diagnostic_rank_key", expected_diagnostic, diagnostic)
    if v2.get("evaluation_scope") not in {"FULL", "SCOPED_DIAGNOSTIC"}:
        _finding(findings, "ERROR", "EVALUATION_SCOPE_INVALID", "Unknown V2 evaluation scope.",
                 case_id, "objective_v2.evaluation_scope")
    _check(checks, "v1_v2_objective_and_lexicographic_rank", "PASS", actual={
        "evaluation_horizon_s": v2_horizon, "rank_status": rank_status, "expected_rank_key": expected_key,
    })


def audit_term_accounting(
    terms: Any, accounting_entries: Any = (),
) -> TermAccountingAudit:
    """Audit canonical local-term metadata and actual global-accounting collisions."""
    findings: list[Finding] = []
    wrapper = _mapping(terms)
    raw_terms = wrapper.get("terms", terms) if isinstance(terms, Mapping) else terms
    if isinstance(raw_terms, Mapping):
        rows = []
        for key, value in raw_terms.items():
            if isinstance(value, Mapping):
                row = dict(value)
            elif is_dataclass(value) and not isinstance(value, type):
                row = {item.name: getattr(value, item.name) for item in fields(value)}
            else:
                row = {}
            row.setdefault("term_id", key)
            rows.append(row)
    else:
        rows = [dict(_mapping(row)) if isinstance(row, Mapping) else {
            item.name: getattr(row, item.name) for item in fields(row)
        } if is_dataclass(row) and not isinstance(row, type) else {} for row in _sequence(raw_terms)]
    by_id = {str(row.get("term_id")): row for row in rows}
    if len(by_id) != len(rows):
        _finding(findings, "ERROR", "DUPLICATE_TERM_ID", "Term IDs must be unique.", path="terms")
    for term_id in sorted(REQUIRED_TERM_IDS):
        row = by_id.get(term_id)
        if row is None:
            _finding(findings, "ERROR", "TERM_MISSING", f"Required local term {term_id} is missing.",
                     path=f"terms.{term_id}")
            continue
        canonical = TERM_REGISTRY[term_id]
        for name in (
            "target_component", "unit", "horizon", "event_scope", "observed_or_predicted",
            "overlap_group", "coefficient", "calibration_source", "clock_basis",
            "eligible_for_global_accounting", "coefficient_source",
        ):
            expected = getattr(canonical, name)
            if name not in row:
                _finding(findings, "ERROR", "TERM_METADATA_MISSING", f"Term metadata {name} is missing.",
                         path=f"terms.{term_id}.{name}", expected=expected)
            elif not _same(row[name], expected):
                _finding(findings, "ERROR", "TERM_METADATA_MISMATCH",
                         f"Term {term_id} changed canonical coefficient/unit/normalization/scope metadata.",
                         path=f"terms.{term_id}.{name}", expected=expected, actual=row[name])
    for term_id in sorted(set(by_id) - set(REQUIRED_TERM_IDS)):
        _finding(findings, "WARNING", "UNREGISTERED_TERM", "Additional terms need an explicit semantic registration.",
                 path=f"terms.{term_id}", actual=term_id)
    service = by_id.get("e_3h", {})
    if "SERVICE" not in str(service.get("clock_basis", "")).upper():
        _finding(findings, "ERROR", "UOK_SERVICE_CLOCK_UNDECLARED",
                 "UOK n_3h/e_3h must explicitly use SERVICE, not the process clock.", path="terms.e_3h.clock_basis")
    hall = by_id.get("hall_opp_cost", {})
    if "NOT_A_SHADOW_PRICE" not in str(hall.get("calibration_source", "")) or hall.get(
        "eligible_for_global_accounting"
    ) is not False:
        _finding(findings, "ERROR", "HALL_PROXY_OVERCLAIM", "Hall must remain a named, uncalibrated local proxy.",
                 path="terms.hall_opp_cost")
    if wrapper.get("global_accounting") is True:
        _finding(findings, "ERROR", "LOCAL_TERMS_GLOBALLY_BILLED", "Canonical local UOK proxies cannot enter global accounting.",
                 path="global_accounting", expected=False, actual=True)
    overlap_groups: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        if row.get("overlap_group") and row.get("term_id"):
            overlap_groups[str(row["overlap_group"])].append(str(row["term_id"]))
    for group, term_ids in sorted(overlap_groups.items()):
        if len(term_ids) > 1:
            _finding(findings, "INFO", "LOCAL_TERM_OVERLAP",
                     "Overlapping local diagnostics are not duplicate global charges and are not a solver error.",
                     path=f"terms.overlap_group.{group}", expected="local diagnostics only",
                     actual=sorted(term_ids), expected_scope=True)
    raw_entries = accounting_entries.get("entries", ()) if isinstance(accounting_entries, Mapping) else accounting_entries
    entries = [dict(_mapping(row)) for row in _sequence(raw_entries)]
    for index, row in enumerate(entries):
        term_id = row.get("term_id")
        if term_id not in REQUIRED_TERM_IDS:
            _finding(findings, "ERROR", "UNKNOWN_GLOBAL_ACCOUNTING_TERM", "Global accounting references an unregistered term.",
                     path=f"accounting_entries[{index}].term_id", actual=term_id)
        if term_id in by_id:
            spec = by_id[term_id]
            for name in ("unit", "overlap_group", "target_component"):
                if name in row and not _same(row[name], spec.get(name)):
                    _finding(findings, "ERROR", "ACCOUNTING_UNIT_OR_GROUP_MISMATCH",
                             "Global accounting entry changed term units or overlap identity.",
                             path=f"accounting_entries[{index}].{name}", expected=spec.get(name), actual=row[name])
    for name in ("term_id", "target_component", "overlap_group"):
        groups: dict[Any, list[int]] = defaultdict(list)
        for index, row in enumerate(entries):
            if row.get(name) is not None and row.get("eligible_for_global_accounting", True) is True:
                groups[row[name]].append(index)
        for value, indices in groups.items():
            if len(indices) > 1:
                _finding(findings, "ERROR", "DUPLICATE_GLOBAL_ACCOUNTING",
                         f"Duplicate global accounting by {name}={value!r}.", path="accounting_entries",
                         expected="one global charge per semantic component/group", actual=indices)
    if any(row.get("eligible_for_global_accounting") for row in rows):
        eligible_rows = [row for row in rows if row.get("eligible_for_global_accounting")]
        for name in ("target_component", "overlap_group"):
            groups: dict[Any, list[str]] = defaultdict(list)
            for row in eligible_rows:
                groups[row.get(name)].append(str(row.get("term_id")))
            for value, ids in groups.items():
                if len(ids) > 1:
                    _finding(findings, "ERROR", "DUPLICATE_GLOBAL_ACCOUNTING",
                             f"Eligible registry terms collide by {name}={value!r}.", path="terms", actual=ids)
    return TermAccountingAudit(findings, len(rows), len(entries))


def _audit_trace(case: Mapping[str, Any], case_id: str, findings: list[Finding], checks: list[dict[str, Any]]) -> None:
    traces = [_mapping(row) for row in _sequence(case.get("decision_trace"))]
    covered = Counter()
    selected_count = committed_count = realized_count = 0
    revisions: dict[str, Any] = {}
    for index, row in enumerate(traces):
        path = f"decision_trace[{index}]"
        decision_id = row.get("decision_id")
        for name in ("decision_id", "source"):
            if not isinstance(row.get(name), str) or not row.get(name):
                _finding(findings, "ERROR", "TRACE_IDENTITY_MISSING", f"Trace {name} must be nonempty.",
                         case_id, f"{path}.{name}")
            else:
                covered[name] += 1
        parent = row.get("parent_decision_id")
        if parent is not None and (not isinstance(parent, str) or not parent):
            _finding(findings, "ERROR", "TRACE_PARENT_INVALID", "Parent decision ID must be null or nonempty.",
                     case_id, f"{path}.parent_decision_id")
        revision = row.get("revision")
        if type(revision) is not int or revision < 0:
            _finding(findings, "ERROR", "TRACE_REVISION_INVALID", "Revision must be a nonnegative integer.",
                     case_id, f"{path}.revision")
        elif isinstance(decision_id, str):
            if decision_id in revisions and revisions[decision_id] != revision:
                _finding(findings, "ERROR", "TRACE_REVISION_CONTAMINATION",
                         "Selection/transaction phases of one decision changed revision.", case_id, path,
                         revisions[decision_id], revision)
            revisions[decision_id] = revision
        cutoff = row.get("information_cutoff_s")
        if not isinstance(cutoff, (int, float)) or isinstance(cutoff, bool) or not math.isfinite(float(cutoff)) or cutoff < 0:
            _finding(findings, "ERROR", "TRACE_CUTOFF_INVALID", "Information cutoff must be finite and nonnegative.",
                     case_id, f"{path}.information_cutoff_s")
        else:
            covered["information_cutoff_s"] += 1
        if type(row.get("committed")) is not bool or type(row.get("fallback")) is not bool:
            _finding(findings, "ERROR", "TRACE_TRANSACTION_FLAGS_INVALID", "Committed/fallback flags must be bool.",
                     case_id, path)
        phase = row.get("phase")
        committed = row.get("committed") is True
        realized = row.get("realized")
        selected_count += phase == "SELECTED"
        committed_count += committed
        realized_count += realized is not None
        if phase == "SELECTED" and committed:
            _finding(findings, "ERROR", "LOCAL_WINNER_PROMOTED_TO_COMMIT",
                     "A selected/local winner is not evidence of commit or realization.", case_id, path)
        if committed and phase not in {"APPLIED", "COMMITTED"}:
            _finding(findings, "ERROR", "TRACE_COMMIT_PHASE_INVALID", "Committed traces need a transaction outcome phase.",
                     case_id, path, "APPLIED|COMMITTED", phase)
        if realized is not None and not committed:
            _finding(findings, "ERROR", "REALIZED_WITHOUT_COMMIT", "Realized evidence cannot precede a successful commit.",
                     case_id, path)
        if committed:
            metadata = _mapping(row.get("metadata"))
            if not metadata.get("committed_pairs") and phase == "APPLIED":
                _finding(findings, "ERROR", "COMMIT_OUTCOME_UNVERIFIABLE", "Applied commit lacks committed pair evidence.",
                         case_id, f"{path}.metadata.committed_pairs")
            if row.get("selected") != row.get("winner"):
                _finding(findings, "ERROR", "COMMIT_SELECTION_CONTAMINATION", "Committed selection differs from its selected winner.",
                         case_id, path)
        if phase == "SELECTED" and row.get("selected") != row.get("winner"):
            _finding(findings, "INFO", "SELECTION_WINNER_DIFFERS",
                     "Selection and local winner differ; no commit/realization is inferred.", case_id, path)
        for name in ("selected", "winner", "committed", "realized", "fallback"):
            if name in row:
                covered[name] += 1
    if traces:
        denominator = len(traces) * 5
        coverage = sum(covered[name] for name in ("selected", "winner", "committed", "realized", "fallback")) / denominator
        _finding(findings, "INFO", "TRACE_ATTRIBUTION_COVERAGE",
                 "Selected/winner/committed/realized/fallback were audited separately; absent realized evidence remains UNKNOWN.",
                 case_id, "decision_trace", "detached coverage", {
                     "traces": len(traces), "selected": selected_count, "committed": committed_count,
                     "realized": realized_count, "field_coverage": coverage,
                     "parent_decision_id_present": sum(row.get("parent_decision_id") is not None for row in traces),
                 })
    _check(checks, "decision_trace_attribution", "PASS", actual={
        "traces": len(traces), "selected": selected_count, "committed": committed_count, "realized": realized_count,
    })


def _audit_concurrency(case: Mapping[str, Any], recomputed: Mapping[str, Any], case_id: str,
                       findings: list[Finding], checks: list[dict[str, Any]]) -> None:
    concurrency = _mapping(case.get("concurrency"))
    closure = _mapping(concurrency.get("closure"))
    closure_end = recomputed.get("closure_end_s")
    status = closure.get("status", concurrency.get("status"))
    if status == "OBSERVED":
        for name in ("moving_on_corridors", "committed_active_tours"):
            row = closure.get(name)
            if not isinstance(row, Mapping):
                _finding(findings, "ERROR", "CONCURRENCY_OBSERVED_WITHOUT_EVIDENCE",
                         "OBSERVED concurrency requires both actual interval summaries.", case_id,
                         f"concurrency.closure.{name}")
                continue
            if list(_sequence(row.get("window_s"))) != [0.0, closure_end] or not _same(row.get("duration_s"), closure_end):
                _finding(findings, "ERROR", "CONCURRENCY_WINDOW_MISMATCH",
                         "Closure concurrency must cover [0,closure_end), not legacy clipping.", case_id,
                         f"concurrency.closure.{name}.window_s", [0.0, closure_end], row.get("window_s"))
        if list(_sequence(closure.get("window_s"))) != [0.0, closure_end]:
            _finding(findings, "ERROR", "CONCURRENCY_CLOSURE_WINDOW_MISMATCH", "Closure window is inconsistent.",
                     case_id, "concurrency.closure.window_s", [0.0, closure_end], closure.get("window_s"))
    elif status == STATUS_UNKNOWN:
        _finding(findings, "WARNING", "CONCURRENCY_EVIDENCE_UNKNOWN",
                 "Missing concurrency remains UNKNOWN; it is neither zero nor PASS.", case_id, "concurrency.closure")
    else:
        _finding(findings, "ERROR", "CONCURRENCY_STATUS_INVALID", "Closure concurrency must be OBSERVED or UNKNOWN.",
                 case_id, "concurrency.closure.status", actual=status)
    if concurrency.get("legacy_reused_for_closure") is not False:
        _finding(findings, "ERROR", "LEGACY_CONCURRENCY_REUSED", "Legacy clipped evidence cannot substitute closure evidence.",
                 case_id, "concurrency.legacy_reused_for_closure", False, concurrency.get("legacy_reused_for_closure"))
    _check(checks, "legacy_and_closure_concurrency", "PASS", actual=status)


def audit_case(case: Mapping) -> AlignmentAudit:
    """Recompute and audit one case or an explicitly versioned fixed snapshot."""
    if not isinstance(case, Mapping):
        raise TypeError("case must be a mapping")
    schema = case.get("schema_version")
    case_id = str(case.get("case_id", "unknown-case"))
    findings: list[Finding] = []
    checks: list[dict[str, Any]] = []
    if schema not in {CASE_SCHEMA, FIXED_SNAPSHOT_SCHEMA}:
        _finding(findings, "ERROR", "UNKNOWN_SCHEMA", "Input schema is not explicitly supported.",
                 case_id, "schema_version", f"{CASE_SCHEMA}|{FIXED_SNAPSHOT_SCHEMA}", schema)
        return AlignmentAudit(case_id, checks, findings)
    nonfinite = _finite_tree(case)
    if nonfinite:
        _finding(findings, "ERROR", "NON_FINITE_JSON", "NaN and infinity are forbidden in evidence.",
                 case_id, nonfinite, "finite JSON numbers")
        return AlignmentAudit(case_id, checks, findings)
    normalized = _fixed_to_case(case) if schema == FIXED_SNAPSHOT_SCHEMA else dict(case)
    fixed = normalized.get("_fixed_snapshot") is True
    if normalized.get("actuation_enabled") is True:
        _finding(findings, "ERROR", "ACTUATION_SCOPE_VIOLATION", "Stage J evidence must remain non-actuating.",
                 case_id, "actuation_enabled", False, True)
    clock_result = _audit_clocks(normalized, case_id, findings, checks)
    recomputed: dict[str, Any] = {}
    if clock_result:
        record = clock_result["record"]
        recomputed = {
            **{name: record[name] for name in CLOCK_FIELDS},
            "clocks": record,
            "closure_end_s": clock_result["closure_end_s"],
            "process_service_3h_delta": record["N_S"] - record["N_3"],
            "process_service_delta_note": "N_3 is process clock; N_S/UOK n_3h/e_3h are SERVICE clock; a delta is not a solver error.",
        }
    v1 = _mapping(normalized.get("objective_v1"))
    v2 = _mapping(normalized.get("objective_v2"))
    if v1 and v2:
        _audit_constraints(normalized, case_id, findings, checks)
        _audit_v1_v2(normalized, clock_result, case_id, findings, checks)
    elif not fixed:
        _finding(findings, "ERROR", "OBJECTIVE_EVIDENCE_MISSING", "A case requires both V1 and V2 objective evidence.",
                 case_id, "objective_v2")
    registry = normalized.get("term_registry")
    if registry is not None:
        term_audit = audit_term_accounting(registry, normalized.get("accounting_entries", ()))
        for row in term_audit.findings:
            findings.append(replace(row, case_id=case_id, path=f"term_registry.{row.path}"))
        checks.append({"name": "eight_term_accounting", "status": "PASS",
                       "terms_checked": term_audit.terms_checked,
                       "accounting_entries_checked": term_audit.accounting_entries_checked})
    elif not fixed:
        _finding(findings, "ERROR", "TERM_REGISTRY_MISSING", "Case lacks the eight-term registry.", case_id, "term_registry")
    _audit_trace(normalized, case_id, findings, checks)
    if not fixed:
        _audit_concurrency(normalized, clock_result, case_id, findings, checks)
        expected_digest = normalized.get("deterministic_digest")
        if expected_digest:
            try:
                actual_digest = deterministic_digest(normalized)
            except (TypeError, ValueError) as exc:
                _finding(findings, "ERROR", "DIGEST_NOT_COMPUTABLE", str(exc), case_id, "deterministic_digest")
            else:
                if actual_digest != expected_digest:
                    _finding(findings, "ERROR", "EVIDENCE_DIGEST_MISMATCH",
                             "Semantic evidence/digest mismatch indicates contaminated or edited evidence.",
                             case_id, "deterministic_digest", expected_digest, actual_digest)
    return AlignmentAudit(case_id, checks, findings, recomputed)


def _context(case: Mapping[str, Any]) -> Mapping[str, Any]:
    return _mapping(case.get("comparison_context", case.get("prospective_context")))


def audit_pair(left: Mapping, right: Mapping) -> PairAudit:
    """Compare only complete, same-state/same-information prospective evaluations."""
    if not isinstance(left, Mapping) or not isinstance(right, Mapping):
        raise TypeError("left and right must be mappings")
    left_id, right_id = str(left.get("case_id", "left")), str(right.get("case_id", "right"))
    reasons: list[str] = []
    findings: list[Finding] = []
    left_v2, right_v2 = _mapping(left.get("objective_v2")), _mapping(right.get("objective_v2"))
    left_context, right_context = _context(left), _context(right)
    for name in ("state_id", "state_revision", "information_cutoff_s", "budget", "candidate_set"):
        if name not in left_context or name not in right_context or left_context.get(name) != right_context.get(name):
            reasons.append(f"CONTEXT_MISMATCH_OR_MISSING:{name}")
    if not left_context.get("state_id") or type(left_context.get("state_revision")) is not int:
        reasons.append("IDENTIFIABLE_STATE_REQUIRED")
    for side, context in (("LEFT", left_context), ("RIGHT", right_context)):
        cutoff = context.get("information_cutoff_s")
        if (not isinstance(cutoff, (int, float)) or isinstance(cutoff, bool)
                or not math.isfinite(float(cutoff))):
            reasons.append(f"{side}_INFORMATION_CUTOFF_REQUIRED")
        if not isinstance(context.get("budget"), Mapping) or not context.get("budget"):
            reasons.append(f"{side}_NONEMPTY_BUDGET_REQUIRED")
    if left_context.get("prospective_complete") is not True or right_context.get("prospective_complete") is not True:
        reasons.append("COMPLETE_PROSPECTIVE_EVALUATION_REQUIRED")
    if not left_context.get("candidate_set") or not right_context.get("candidate_set"):
        reasons.append("COMMON_CANDIDATE_SET_REQUIRED")
    for name in ("order_ids", "fixed_denominator", "horizon_s", "process_limit_s", "clock_definition",
                 "granularity", "evaluation_scope", "constraint_status", "constraint_signature",
                 "external_cost_status"):
        if left_v2.get(name) != right_v2.get(name):
            reasons.append(f"OBJECTIVE_STATE_MISMATCH:{name}")
    left_clock, right_clock = _mapping(left_v2.get("clock_summary")), _mapping(right_v2.get("clock_summary"))
    if left_clock.get("putaway_observed") != right_clock.get("putaway_observed"):
        reasons.append("OBJECTIVE_STATE_MISMATCH:putaway_observed")
    left_key, right_key = left_v2.get("rank_key"), right_v2.get("rank_key")
    if left_v2.get("rank_status") != "AVAILABLE" or left_key is None:
        reasons.append("LEFT_FULL_PROSPECTIVE_RANK_UNAVAILABLE")
    if right_v2.get("rank_status") != "AVAILABLE" or right_key is None:
        reasons.append("RIGHT_FULL_PROSPECTIVE_RANK_UNAVAILABLE")
    reasons = list(dict.fromkeys(reasons))
    if reasons:
        _finding(findings, "INFO", "PROSPECTIVE_COMPARISON_NOT_IDENTIFIABLE",
                 "Realized cross-case outcomes or local predictions cannot identify an online counterfactual ranking.",
                 f"{left_id}|{right_id}", "comparison_context", "same state/information/budget/candidates and complete prospective ranks",
                 reasons, expected_scope=True)
        return PairAudit(left_id, right_id, "NOT_IDENTIFIABLE", reasons, findings=findings)
    try:
        left_values = [float(value) for value in _sequence(left_key)]
        right_values = [float(value) for value in _sequence(right_key)]
    except (TypeError, ValueError):
        left_values, right_values = [], []
    if (len(left_values) != 7 or len(right_values) != 7
            or not all(math.isfinite(value) for value in left_values + right_values)):
        return PairAudit(left_id, right_id, "NOT_IDENTIFIABLE", ["FULL_FINITE_SEVEN_DIMENSION_RANK_REQUIRED"],
                         findings=findings)
    outcome = "BETTER" if left_values < right_values else "WORSE" if left_values > right_values else "EQUAL"
    _finding(findings, "INFO", "PROSPECTIVE_LEXICOGRAPHIC_COMPARISON",
             "Compared complete prospective V2 keys under identical context; no UOK margin was applied.",
             f"{left_id}|{right_id}", "objective_v2.rank_key", "raw lexicographic", outcome, expected_scope=True)
    return PairAudit(left_id, right_id, "COMPARABLE", [], outcome, left_values, right_values, findings)


def _load_json(path: Path) -> Any:
    def reject(value: str) -> None:
        raise ValueError(f"non-finite JSON constant {value}")

    with path.open("r", encoding="utf-8") as stream:
        return json.load(stream, parse_constant=reject)


def _load_input(path: Path) -> list[Mapping[str, Any]]:
    if not path.exists():
        raise ValueError(f"input does not exist: {path}")
    if path.is_dir():
        index_path = path / "index.json"
        if not index_path.is_file():
            raise ValueError("directory input must contain index.json")
        index = _load_json(index_path)
        if not isinstance(index, Mapping) or index.get("schema_version") != INDEX_SCHEMA:
            raise ValueError(f"directory index must use {INDEX_SCHEMA}")
        root = path.resolve()
        loaded = []
        for entry in _sequence(index.get("cases")):
            row = _mapping(entry)
            relative = row.get("path")
            if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
                raise ValueError("index cases[].path must be a nonempty relative path")
            case_path = (root / relative).resolve()
            if root != case_path and root not in case_path.parents:
                raise ValueError("index case path escapes the input directory")
            value = _load_json(case_path)
            if not isinstance(value, Mapping):
                raise ValueError("case JSON must be an object")
            loaded.append(value)
        if not loaded:
            raise ValueError("index contains no cases")
        return loaded
    if not path.is_file():
        raise ValueError("input must be a case/snapshot JSON or an index directory")
    value = _load_json(path)
    if not isinstance(value, Mapping):
        raise ValueError("input JSON must be an object")
    if value.get("schema_version") not in {CASE_SCHEMA, FIXED_SNAPSHOT_SCHEMA}:
        raise ValueError(f"unknown schema_version: {value.get('schema_version')!r}")
    return [value]


def _strict_findings(findings: Iterable[Finding], strict: bool) -> list[Finding]:
    if not strict:
        return list(findings)
    return [replace(row, severity="ERROR") if row.severity == "WARNING" and not row.expected_scope else row
            for row in findings]


def _failure_report(input_value: str, strict: bool, message: str) -> dict[str, Any]:
    finding = Finding("ERROR", "INPUT_REJECTED", message, path="input", actual=input_value)
    return {
        "schema_version": SCHEMA_VERSION, "strict": strict, "input": input_value,
        "cases": [], "findings": [finding.to_dict()],
        "counts": {"error": 1, "warning": 0, "info": 0, "cases": 0},
        "summary": {"status": "INPUT_REJECTED", "formal_acceptance": False}, "exit_code": 2,
    }


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="case/snapshot JSON or stage-j.index.v1 directory")
    parser.add_argument("--out-dir", required=True, help="external output directory")
    parser.add_argument("--strict", action="store_true",
                        help="upgrade unexpected contract/evidence WARNINGs; declared scope limits remain WARNING/INFO")
    parser.add_argument("--compare", help="second case/fixed-snapshot JSON for a prospective pair audit")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = make_parser().parse_args(argv)
    try:
        out_dir = ensure_external_out_dir(args.out_dir, ROOT)
    except (OSError, ValueError) as exc:
        print(f"alignment audit: {exc}", file=sys.stderr)
        return 2
    try:
        inputs = _load_input(Path(args.input).expanduser())
        comparisons = _load_input(Path(args.compare).expanduser()) if args.compare else []
        if comparisons and len(comparisons) != 1:
            raise ValueError("--compare must identify exactly one case/snapshot")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        report = _failure_report(str(args.input), bool(args.strict), str(exc))
        atomic_write_json(out_dir / "alignment_audit.json", report)
        print(json.dumps(report["summary"], sort_keys=True), file=sys.stderr)
        return 2
    audits = [audit_case(case) for case in inputs]
    for audit in audits:
        audit.findings[:] = _strict_findings(audit.findings, bool(args.strict))
    pair = audit_pair(inputs[0], comparisons[0]) if comparisons else None
    if pair is not None:
        pair.findings[:] = _strict_findings(pair.findings, bool(args.strict))
    findings = [finding for audit in audits for finding in audit.findings]
    if pair is not None:
        findings.extend(pair.findings)
    counts = _counts(findings)
    counts["cases"] = len(audits)
    exit_code = 1 if counts["error"] else 0
    report = {
        "schema_version": SCHEMA_VERSION,
        "strict": bool(args.strict),
        "input": str(args.input),
        "cases": [audit.to_dict() for audit in audits],
        "findings": [row.to_dict() for row in findings],
        "counts": counts,
        "summary": {
            **_summary(counts),
            "cases": len(audits),
            "expected_scope_warnings": sum(row.expected_scope and row.severity == "WARNING" for row in findings),
            "upgraded_warnings": sum(row.severity != row.original_severity for row in findings),
            "comparison": None if pair is None else pair.status,
        },
        "comparison": None if pair is None else pair.to_dict(),
        "exit_code": exit_code,
    }
    atomic_write_json(out_dir / "alignment_audit.json", report)
    if pair is not None:
        atomic_write_json(out_dir / "pair_audit.json", pair.to_dict())
    print(json.dumps({"counts": counts, "summary": report["summary"], "exit_code": exit_code}, sort_keys=True))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "AlignmentAudit", "Finding", "FIXED_SNAPSHOT_SCHEMA", "PairAudit", "SCHEMA_VERSION",
    "TermAccountingAudit", "audit_case", "audit_pair", "audit_term_accounting", "main", "make_parser",
]
