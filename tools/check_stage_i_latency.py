"""Run the narrow Stage-I physical decision-latency development pilot.

Exactly one predetermined triple (tight/DEV-peak-1) is executed for three
policies in zero, fixed 1 s, and measured_wall modes.  This is model-only
diagnostics, never a policy ranking, ambient-timing measurement, or actuation.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from math import isfinite
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.unified_runtime.physical_policy import (  # noqa: E402
    physical_decision_timing_contract,
)
from amr_sched.unified_runtime.policy_matrix import (  # noqa: E402
    D2_PILOT_RESOURCE_LABEL,
    D2_PILOT_TAPE_ID,
    POLICIES,
    EvidenceError,
    execute_latency_case,
)

SCHEMA_VERSION = "stage-i4a-latency-pilot/1"
D2_INITIAL_OBSERVATION_TICK_S = 22.0
ARMS = tuple((policy, mode) for policy in POLICIES for mode in ("zero", "fixed_s", "measured_wall"))


def _json_text(value: Any) -> str:
    return json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n"


def _decision_rows(case: dict[str, Any]) -> list[dict[str, Any]]:
    event = case["event"]
    commits = event["execution_commits"]
    rows = []
    for epoch in event["trace"]["decision_epochs"]:
        timing = epoch.get("timing")
        if timing is None:
            apply_times = [row["assigned_s"] for row in commits if row["epoch_id"] == epoch["epoch_id"]]
            timing = {
                "mode": "zero",
                "decision_tick_s": epoch["now_s"],
                "measured_decision_span_s": None,
                "requested_delay_s": 0.0,
                "injected_latency_s": 0.0,
                "ready_s": epoch["now_s"],
                "apply_s": min(apply_times, default=epoch["now_s"]),
                "invalidated_s": None,
                "status": "NOOP" if not epoch["proposed_pairs"] else "APPLIED",
            }
        rows.append({
            "epoch_id": epoch["epoch_id"],
            **{key: timing[key] for key in (
                "mode", "decision_tick_s", "measured_decision_span_s", "requested_delay_s",
                "injected_latency_s", "ready_s", "apply_s", "invalidated_s", "status",
            )},
            "proposed_pairs": len(epoch["proposed_pairs"]),
            "committed_pairs": len(epoch["committed_pairs"]),
            "failed_pairs": len(epoch["failed_pairs"]),
            "unattempted_pairs": len(epoch["unattempted_pairs"]),
            "delayed_invalidation": epoch["delayed_invalidation"],
        })
    return rows


def _first_tick(case: dict[str, Any]) -> dict[str, Any]:
    first = case["event"]["preselection"]["first_decision"]
    return {
        "now_s": first["now_s"],
        "input_sha256": first["input_sha256"],
        "prepolicy_edge_sha256": first["prepolicy_edge_sha256"],
        "prepolicy_pairs": copy.deepcopy(first["prepolicy_pairs"]),
        "proposed_pairs": [
            [row["agent_id"], row["job_id"]] for row in first["proposed_pairs"]
        ],
        "score_terms": copy.deepcopy(first["score_terms"]),
    }


def _summary(case: dict[str, Any], policy: str, mode: str) -> dict[str, Any]:
    row = case["row"]
    event = case["event"]
    decisions = _decision_rows(case)
    metrics = event.get("decision_latency", {})
    epochs = event["trace"]["decision_epochs"]
    return {
        "row_id": row["row_id"],
        "policy": policy,
        "latency_mode": mode,
        "fixed_delay_s": 1.0 if mode == "fixed_s" else 0.0,
        "status": "valid",
        "failure_reason": None,
        "exogenous_sha256": row["exogenous_sha256"],
        "completion_status": row["completion_status"],
        "first_tick": _first_tick(case),
        "latency_per_decision": decisions,
        "latency_totals": {
            "decision_count": len(decisions),
            "injected_latency_s": sum(row["injected_latency_s"] for row in decisions),
            "engine_scheduled_latency_s": float(metrics.get("total_latency_s", 0.0)),
            "plans_scheduled": int(metrics.get("plans_scheduled", 0)),
            "plans_applied": int(metrics.get("plans_applied", 0)),
            "plans_stale": int(metrics.get("plans_stale", 0)),
            "plans_horizon_censored": int(metrics.get("plans_horizon_censored", 0)),
            "duplicate_callbacks_rejected": int(metrics.get("duplicate_callbacks_rejected", 0)),
        },
        "solver_work": {
            "h7_evals_used": sum(epoch["score_terms"].get("h7_evals_used", 0) for epoch in epochs),
            "uok_evals_used": sum(epoch["score_terms"].get("uok_evals_used", 0) for epoch in epochs),
            "budget_change": "none; latency adds no solver evaluations or shots",
        },
        "lost_work_and_tail": {
            **copy.deepcopy(row["backlog"]),
            "stale_actions_rejected": int(metrics.get("stale_actions_rejected", 0)),
            "unattempted_pairs": event["trace"]["counters"].get("unattempted_pairs", 0),
            "failed_pairs": event["trace"]["counters"].get("failed_pairs", 0),
            "meaning": "unfinished or unattempted work at cutoff, not a permanent-loss or ranking claim",
        },
        "physical": copy.deepcopy(row["physical"]),
    }


def _case_row_id(policy: str, mode: str) -> str:
    base = f"{D2_PILOT_RESOURCE_LABEL}/{D2_PILOT_TAPE_ID}/{policy}/repeat-0"
    return base if mode == "zero" else f"{base}/latency-{mode}"


def _row_id(policy: str, mode: str) -> str:
    """Retain the original placeholder identity when no valid case row exists."""
    return f"{D2_PILOT_RESOURCE_LABEL}/{D2_PILOT_TAPE_ID}/{policy}/latency-{mode}"


def _invalid(policy: str, mode: str, reason: str) -> dict[str, Any]:
    return {
        "row_id": _row_id(policy, mode),
        "policy": policy,
        "latency_mode": mode,
        "status": "invalid",
        "failure_reason": reason or "unspecified row failure",
        "latency_per_decision": [],
        "lost_work_and_tail": None,
    }


def _failure_reason(exc: Exception) -> str:
    detail = str(exc).strip() or "no exception detail"
    return f"{type(exc).__name__}: {detail}"


def _checked_row(
    case: Any, summary: Any, policy: str, mode: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return detached parity inputs only for a finite, identity-checked valid row."""
    if not isinstance(summary, dict) or not summary:
        raise EvidenceError("summarization returned an empty or non-object row")
    if summary.get("status") != "valid":
        raise EvidenceError(str(summary.get("failure_reason") or "summary status is not valid"))
    if summary.get("failure_reason") is not None:
        raise EvidenceError("valid summary retained a failure reason")
    if summary.get("policy") != policy or summary.get("latency_mode") != mode:
        raise EvidenceError("summary policy/latency-mode identity differs from its planned arm")
    if summary.get("row_id", _case_row_id(policy, mode)) != _case_row_id(policy, mode):
        raise EvidenceError("summary row_id differs from its planned arm")
    try:
        json.dumps(summary, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError, OverflowError) as exc:
        raise EvidenceError(f"summary is not finite JSON: {exc}") from exc
    if not isinstance(case, dict):
        raise EvidenceError("executor returned a non-object case")
    raw_row = case.get("row")
    if raw_row is not None:
        if not isinstance(raw_row, dict) or raw_row.get("row_id") != _case_row_id(policy, mode):
            raise EvidenceError("case row_id differs from its planned arm")
        if raw_row.get("status") != "valid" or raw_row.get("evidence_valid") is not True:
            raise EvidenceError("case status/evidence_valid is not valid")
        if "row_id" not in summary:
            raise EvidenceError("case-backed summary omitted row_id")
    first = _first_tick(case)
    if not isinstance(first, dict):
        raise EvidenceError("first-tick extraction returned a non-object")
    now_s = first.get("now_s")
    if isinstance(now_s, bool) or not isinstance(now_s, (int, float)) or not isfinite(float(now_s)):
        raise EvidenceError("first-tick observation time is not finite")
    if any(not isinstance(first.get(key), str) or not first[key] for key in (
        "input_sha256", "prepolicy_edge_sha256",
    )):
        raise EvidenceError("first-tick input/frontier identity is missing")
    if not isinstance(first.get("prepolicy_pairs"), list) or not isinstance(first.get("proposed_pairs"), list):
        raise EvidenceError("first-tick pair evidence is missing")
    if not isinstance(first.get("score_terms"), dict):
        raise EvidenceError("first-tick score terms are missing")
    projection = case["event"]["preselection"]["projection"]
    if not isinstance(projection, dict):
        raise EvidenceError("first-tick projection is missing")
    try:
        json.dumps({"first_tick": first, "projection": projection}, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError, OverflowError) as exc:
        raise EvidenceError(f"parity evidence is not finite JSON: {exc}") from exc
    if "first_tick" in summary and summary["first_tick"] != first:
        raise EvidenceError("summary first tick differs from case first tick")
    return first, projection


def run_pilot(executor=execute_latency_case) -> dict[str, Any]:
    """Execute nine rows, retaining every failure and checking first-tick parity."""
    rows = []
    first_ticks: dict[tuple[str, str], dict[str, Any]] = {}
    projections: dict[tuple[str, str], dict[str, Any]] = {}
    for policy, mode in ARMS:
        try:
            case = executor(
                D2_PILOT_TAPE_ID, D2_PILOT_RESOURCE_LABEL, policy,
                latency_mode=mode, fixed_delay_s=1.0,
            )
            summary = _summary(case, policy, mode)
            first, projection = _checked_row(case, summary, policy, mode)
            rows.append(summary)
            first_ticks[policy, mode] = first
            projections[policy, mode] = projection
        except Exception as exc:  # Each external execution/extraction boundary fails closed.
            rows.append(_invalid(policy, mode, _failure_reason(exc)))

    valid_rows = [row for row in rows if row["status"] == "valid"]
    valid_keys = [key for key in ARMS if key in first_ticks]
    reference_key = valid_keys[0] if valid_keys else None
    reference = first_ticks[reference_key] if reference_key else None
    matched_inputs = bool(reference) and len(valid_rows) == len(ARMS) and all(
        projections[key] == projections[reference_key]
        and first_ticks[key]["now_s"] == reference["now_s"]
        and first_ticks[key]["input_sha256"] == reference["input_sha256"]
        and first_ticks[key]["prepolicy_pairs"] == reference["prepolicy_pairs"]
        for key in valid_keys
    )
    expected_tick = bool(reference) and reference["now_s"] == D2_INITIAL_OBSERVATION_TICK_S
    matched_inputs = matched_inputs and expected_tick
    parity = []
    for policy in POLICIES:
        pair = [(policy, mode) for mode in ("zero", "fixed_s")]
        if not all(key in first_ticks for key in pair):
            parity.append({"policy": policy, "matched": False, "reason": "zero/fixed row failure retained"})
            continue
        left, right = (first_ticks[key] for key in pair)
        matched = left == right
        parity.append({
            "policy": policy,
            "matched": matched,
            "reason": None if matched else "first-tick proposal, score terms, or matched frontier differ",
        })
    invalid_count = len(rows) - len(valid_rows)
    evidence_valid = not invalid_count and matched_inputs and all(row["matched"] for row in parity)
    if reference is None:
        first_tick_reason = "no valid first-tick evidence"
    elif not expected_tick:
        first_tick_reason = f"D2 pilot first tick must be {D2_INITIAL_OBSERVATION_TICK_S:g} s"
    elif not matched_inputs:
        first_tick_reason = "first-tick matched input/projection evidence differs or is incomplete"
    else:
        first_tick_reason = None
    return {
        "schema_version": SCHEMA_VERSION,
        "development_only": True,
        "pilot": True,
        "triple_id": f"{D2_PILOT_RESOURCE_LABEL}/{D2_PILOT_TAPE_ID}",
        "resource_label": D2_PILOT_RESOURCE_LABEL,
        "tape_id": D2_PILOT_TAPE_ID,
        "worker_count": 1,
        "planned_row_count": len(ARMS),
        "executed_row_count": len(rows),
        "valid_row_count": len(valid_rows),
        "invalid_row_count": invalid_count,
        "status": "valid" if evidence_valid else "invalid",
        "evidence_valid": evidence_valid,
        "first_tick_comparable": matched_inputs,
        "first_tick_failure_reason": first_tick_reason,
        "initial_observation_tick_s": D2_INITIAL_OBSERVATION_TICK_S,
        "first_tick_observation_s": reference["now_s"] if reference else None,
        "zero_fixed_proposal_parity": parity,
        "rows": rows,
        "timing_contract": physical_decision_timing_contract(),
        "physical_actuation_enabled": False,
        "field_acceptance": False,
        "policy_ranking": None,
        "limitations": [
            "One authored development triple is a diagnostic smoke, not a benchmark or empirical novelty claim.",
            "measured_wall spans are noisy host diagnostics, not ambient compute-latency measurements.",
            "Apply/validation overhead, native reservation quantization, reporting and I/O are not injected.",
            "Existing deterministic evaluation/shot budgets are unchanged; no additional shots or tuning are performed.",
            "Open tails, invalid rows, stale proposals and unattempted work remain in their row denominators.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development-only", action="store_true")
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--out-json")
    args = parser.parse_args(argv)
    if not args.development_only or not args.pilot or not args.out_json:
        print(_json_text({
            "schema_version": SCHEMA_VERSION, "evidence_valid": False,
            "reason": "requires --development-only --pilot --out-json outside the repository",
        }), end="")
        return 2
    output = Path(args.out_json).expanduser().resolve()
    if output.is_relative_to(ROOT.resolve()) or output.suffix.lower() != ".json" or not output.parent.is_dir():
        print(_json_text({
            "schema_version": SCHEMA_VERSION, "evidence_valid": False,
            "reason": "output must be a .json file in an existing directory outside the repository",
        }), end="")
        return 2
    try:
        report = run_pilot()
        report_text = _json_text(report)
        console = {
            "schema_version": SCHEMA_VERSION,
            "status": report["status"],
            "evidence_valid": report["evidence_valid"],
            "executed_row_count": report["executed_row_count"],
            "invalid_row_count": report["invalid_row_count"],
            "first_tick_comparable": report["first_tick_comparable"],
        }
        console_text = _json_text(console)
    except Exception as exc:  # Keep the CLI machine-readable after unexpected report tampering.
        report = {
            "schema_version": SCHEMA_VERSION, "status": "invalid", "evidence_valid": False,
            "executed_row_count": 0, "valid_row_count": 0, "invalid_row_count": 0,
            "first_tick_comparable": False, "failure_reason": _failure_reason(exc), "rows": [],
        }
        report_text = _json_text(report)
        console_text = _json_text(report)
    output.write_text(report_text, encoding="utf-8")
    print(console_text, end="")
    return 0 if report["evidence_valid"] is True and report["status"] == "valid" else 1


if __name__ == "__main__":
    raise SystemExit(main())
