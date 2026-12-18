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


def _invalid(policy: str, mode: str, reason: str) -> dict[str, Any]:
    return {
        "row_id": f"{D2_PILOT_RESOURCE_LABEL}/{D2_PILOT_TAPE_ID}/{policy}/latency-{mode}",
        "policy": policy,
        "latency_mode": mode,
        "status": "invalid",
        "failure_reason": reason,
        "latency_per_decision": [],
        "lost_work_and_tail": None,
    }


def run_pilot(executor=execute_latency_case) -> dict[str, Any]:
    """Execute nine rows, retaining every failure and checking first-tick parity."""
    rows = []
    cases = {}
    for policy, mode in ARMS:
        try:
            case = executor(
                D2_PILOT_TAPE_ID, D2_PILOT_RESOURCE_LABEL, policy,
                latency_mode=mode, fixed_delay_s=1.0,
            )
            cases[policy, mode] = case
            rows.append(_summary(case, policy, mode))
        except (EvidenceError, ValueError, RuntimeError, TypeError, KeyError) as exc:
            rows.append(_invalid(policy, mode, str(exc)))

    valid = [case for case in cases.values()]
    reference = valid[0]["event"]["preselection"] if valid else None
    matched_inputs = bool(reference) and len(valid) == len(ARMS) and all(
        case["event"]["preselection"]["projection"] == reference["projection"]
        and _first_tick(case)["now_s"] == _first_tick(valid[0])["now_s"]
        and _first_tick(case)["input_sha256"] == _first_tick(valid[0])["input_sha256"]
        and _first_tick(case)["prepolicy_pairs"] == _first_tick(valid[0])["prepolicy_pairs"]
        for case in valid
    )
    parity = []
    for policy in POLICIES:
        pair = [(policy, mode) for mode in ("zero", "fixed_s")]
        if not all(key in cases for key in pair):
            parity.append({"policy": policy, "matched": False, "reason": "zero/fixed row failure retained"})
            continue
        left, right = (_first_tick(cases[key]) for key in pair)
        matched = left == right
        parity.append({
            "policy": policy,
            "matched": matched,
            "reason": None if matched else "first-tick proposal, score terms, or matched frontier differ",
        })
    invalid_count = len(rows) - len(cases)
    evidence_valid = not invalid_count and matched_inputs and all(row["matched"] for row in parity)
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
        "valid_row_count": len(cases),
        "invalid_row_count": invalid_count,
        "status": "valid" if evidence_valid else "invalid",
        "evidence_valid": evidence_valid,
        "first_tick_comparable": matched_inputs,
        "initial_observation_tick_s": 20.0,
        "first_tick_observation_s": _first_tick(valid[0])["now_s"] if valid else None,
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
    report = run_pilot()
    output.write_text(_json_text(report), encoding="utf-8")
    print(_json_text({
        "schema_version": SCHEMA_VERSION,
        "status": report["status"],
        "evidence_valid": report["evidence_valid"],
        "executed_row_count": report["executed_row_count"],
        "invalid_row_count": report["invalid_row_count"],
        "first_tick_comparable": report["first_tick_comparable"],
    }), end="")
    return 0 if report["evidence_valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
