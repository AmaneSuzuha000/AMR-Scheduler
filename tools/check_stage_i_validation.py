"""Run the fixed Stage-I physical calibrated-validation development pilot.

Two UOK-RH arms share the active scarce smoke fixture, physical preselection,
R3 projection, search seed, and exact deterministic solver budgets.  This is a
model-based diagnostic, not a policy ranking, coverage study, or actuation.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from dataclasses import replace
from math import isfinite
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.algorithms.uok_rh import UokRhConfig  # noqa: E402
from amr_sched.unified_runtime.policy_matrix import (  # noqa: E402
    EvidenceError,
    execute_case,
)

SCHEMA_VERSION = "stage-i4b-calibrated-validation/1"
CASE_ID = "simultaneous_scarce_heavy"
ARMS = ("legacy", "paired")
PILOT_MAX_EVALS = 96
PILOT_BUDGET_MS = 100.0
_BASE_CONFIG = UokRhConfig(
    budget_ms=PILOT_BUDGET_MS,
    max_evals=PILOT_MAX_EVALS,
    deterministic_budget=True,
    n_search_scenarios=4,
    n_val_scenarios=4,
    use_crn=True,
    top_k_finalists=6,
    enable_hall_opportunity_price=True,
    enable_bay_guidance=False,
    enable_validation_gate=True,
    objective_variant="value",
    min_advantage_margin_s=5.0,
    lcb_z=1.0,
    latency_penalty_per_s=0.0,
    seed=20261217,
    calibrated_validation=False,
    validation_confidence=0.95,
)


def _json_text(value: Any) -> str:
    return json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n"


def pilot_config(arm: str) -> UokRhConfig:
    """Return the only two permitted arms; no tuning or case search is exposed."""
    if arm not in ARMS:
        raise ValueError(f"Unknown validation arm {arm!r}")
    return replace(_BASE_CONFIG, calibrated_validation=arm == "paired")


def _pairs(rows: list[dict[str, Any]]) -> list[list[int]]:
    return [[int(row["agent_id"]), int(row["job_id"])] for row in rows]


def _h7_terms(epoch: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in epoch["score_terms"].items() if key.startswith("h7_")}


def _validation_terms(terms: dict[str, Any]) -> dict[str, Any]:
    return {
        key: copy.deepcopy(value) for key, value in terms.items()
        if key.startswith("uok_validation_") or key == "uok_calibrated_validation"
    }


def _decision(epoch: dict[str, Any]) -> dict[str, Any]:
    terms = epoch["score_terms"]
    proposed = _pairs(epoch["proposed_pairs"])
    incumbent = copy.deepcopy(terms.get("uok_h7_incumbent_pairs"))
    improved = terms.get("uok_improved")
    entered = improved is not None
    nominal_tie = (
        terms.get("uok_chosen_cost") == terms.get("uok_incumbent_cost")
        if entered else None
    )
    return {
        "epoch_id": epoch["epoch_id"],
        "now_s": epoch["now_s"],
        "decision": "PROMOTE" if improved else "HOLD" if entered else "NO_SOLVER",
        "hold": not improved if entered else None,
        "action_tie_with_h7_incumbent": proposed == incumbent if entered else None,
        "nominal_cost_tie": nominal_tie,
        "h7_incumbent_pairs": incumbent,
        "proposed_pairs": proposed,
        "committed_pairs": copy.deepcopy(epoch["committed_pairs"]),
        "failed_pairs": copy.deepcopy(epoch["failed_pairs"]),
        "unattempted_pairs": copy.deepcopy(epoch["unattempted_pairs"]),
        "delayed_invalidation": epoch["delayed_invalidation"],
        "uok_search_advantage": terms.get("uok_search_advantage"),
        "uok_validation_advantage": terms.get("uok_validation_advantage"),
        "uok_validation_lcb": terms.get("uok_validation_lcb"),
        "uok_evals_used": terms.get("uok_evals_used"),
        "uok_stop_reason": terms.get("uok_stop_reason"),
        "uok_gate_reason": terms.get("uok_gate_reason"),
        "validation": _validation_terms(terms),
    }


def _first_tick(case: dict[str, Any]) -> dict[str, Any]:
    first = case["event"]["preselection"]["first_decision"]
    terms = first["score_terms"]
    return {
        "now_s": first["now_s"],
        "input_sha256": first["input_sha256"],
        "prepolicy_edge_sha256": first["prepolicy_edge_sha256"],
        "prepolicy_pairs": copy.deepcopy(first["prepolicy_pairs"]),
        "h7_terms": _h7_terms(first),
        "uok_h7_incumbent_pairs": copy.deepcopy(terms.get("uok_h7_incumbent_pairs")),
        "uok_incumbent_cost": terms.get("uok_incumbent_cost"),
        "uok_search_advantage": terms.get("uok_search_advantage"),
        "uok_candidates_screened": terms.get("uok_candidates_screened"),
        "uok_candidates_rolled_out": terms.get("uok_candidates_rolled_out"),
        "decision": _decision(first),
    }


def _summary(case: dict[str, Any], arm: str) -> dict[str, Any]:
    event = case["event"]
    row = case["row"]
    decisions = [_decision(epoch) for epoch in event["trace"]["decision_epochs"]]
    entered = [row for row in decisions if row["decision"] != "NO_SOLVER"]
    paired = arm == "paired"
    validation_epochs = [row for row in entered if row["validation"]]
    return {
        "arm": arm,
        "status": "valid",
        "failure_reason": None,
        "calibrated_validation": paired,
        "exogenous_sha256": row["exogenous_sha256"],
        "decision_sha256": row["decision_sha256"],
        "outcome_sha256": row["outcome_sha256"],
        "solver_budget": {
            "budget_ms": PILOT_BUDGET_MS,
            "max_evals_total_search_plus_validation": PILOT_MAX_EVALS,
            "deterministic_budget": True,
            "n_search_scenarios": 4,
            "n_val_scenarios": 4,
            "seed": 20261217,
            "validation_charged_once_in_total_evals": True,
        },
        "first_tick": _first_tick(case),
        "decision_counts": {
            "solver_epochs": len(entered),
            "promotions": sum(row["decision"] == "PROMOTE" for row in entered),
            "holds": sum(row["hold"] is True for row in entered),
            "action_ties": sum(row["action_tie_with_h7_incumbent"] is True for row in entered),
            "nominal_cost_ties": sum(row["nominal_cost_tie"] is True for row in entered),
        },
        "validation_counts": {
            "epochs_with_diagnostics": len(validation_epochs),
            "epochs_with_blocks": sum(
                row["validation"].get("uok_validation_n_blocks", 0) > 0
                for row in validation_epochs
            ),
            "completed_ci_epochs": sum(
                row["validation"].get("uok_validation_ci_valid") is True
                for row in validation_epochs
            ),
            "scenario_scores": sum(
                len(row["validation"].get("uok_validation_scenario_scores", ()))
                for row in validation_epochs
            ),
        } if paired else None,
        "decisions": decisions,
        "r3": {
            "enabled": row["effective_flags"]["r3_enabled"],
            "h4_energy_audit": row["effective_flags"]["r3_h4_energy_audit"],
            "charger_resource_count": len(event["charger_resources"]),
            "battery_accepted": row["battery_acceptance"]["accepted"],
        },
        "physical": copy.deepcopy(row["physical"]),
        "backlog": copy.deepcopy(row["backlog"]),
    }


def _invalid(arm: str, reason: str) -> dict[str, Any]:
    return {
        "arm": arm, "status": "invalid", "failure_reason": reason or "unspecified row failure",
        "calibrated_validation": arm == "paired", "decisions": [],
    }


def _failure_reason(exc: Exception) -> str:
    detail = str(exc).strip() or "no exception detail"
    return f"{type(exc).__name__}: {detail}"


def _checked_summary(case: Any, summary: Any, arm: str) -> None:
    if not isinstance(summary, dict) or not summary:
        raise EvidenceError("summarization returned an empty or non-object row")
    if summary.get("status") != "valid":
        raise EvidenceError(str(summary.get("failure_reason") or "summary status is not valid"))
    if summary.get("failure_reason") is not None or summary.get("arm") != arm:
        raise EvidenceError("summary arm/status identity differs from its planned arm")
    if summary.get("calibrated_validation", arm == "paired") is not (arm == "paired"):
        raise EvidenceError("summary calibrated-validation identity differs from its planned arm")
    if "decisions" in summary and not isinstance(summary["decisions"], list):
        raise EvidenceError("summary decisions are not a list")
    try:
        json.dumps(summary, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError, OverflowError) as exc:
        raise EvidenceError(f"summary is not finite JSON: {exc}") from exc
    if not isinstance(case, dict):
        raise EvidenceError("executor returned a non-object case")
    raw_row = case.get("row")
    if raw_row is not None:
        if not isinstance(raw_row, dict) or raw_row.get("status") != "valid":
            raise EvidenceError("case row status is not valid")
        if raw_row.get("evidence_valid") is not True:
            raise EvidenceError("case row evidence_valid is not true")
        if raw_row.get("case_id", CASE_ID) != CASE_ID or raw_row.get("policy", "uok_rh") != "uok_rh":
            raise EvidenceError("case row identity differs from the fixed validation arm")
        if "calibrated_validation" not in summary:
            raise EvidenceError("case-backed summary omitted calibrated-validation identity")


def _checked_first_tick(case: dict[str, Any]) -> dict[str, Any]:
    first = _first_tick(case)
    now_s = first.get("now_s")
    if isinstance(now_s, bool) or not isinstance(now_s, (int, float)) or not isfinite(float(now_s)):
        raise EvidenceError("first-tick observation time is not finite")
    if any(not isinstance(first.get(key), str) or not first[key] for key in (
        "input_sha256", "prepolicy_edge_sha256",
    )):
        raise EvidenceError("first-tick input/frontier identity is missing")
    try:
        json.dumps(first, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError, OverflowError) as exc:
        raise EvidenceError(f"first-tick evidence is not finite JSON: {exc}") from exc
    return first


def _matching(cases: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if set(cases) != set(ARMS):
        return {"matched": False, "reason": "one or both arms failed", "first_tick_comparison": None}
    legacy, paired = (cases[arm] for arm in ARMS)
    left, right = (_checked_first_tick(cases[arm]) for arm in ARMS)
    levent, pevent = legacy["event"], paired["event"]
    matched_inputs = (
        legacy["row"]["exogenous_sha256"] == paired["row"]["exogenous_sha256"]
        and levent["effective_r3_config"] == pevent["effective_r3_config"]
        and levent["preselection"]["projection"] == pevent["preselection"]["projection"]
        and all(left[key] == right[key] for key in (
            "now_s", "input_sha256", "prepolicy_edge_sha256", "prepolicy_pairs",
        ))
    )
    matched_search = all(left[key] == right[key] for key in (
        "h7_terms", "uok_h7_incumbent_pairs", "uok_incumbent_cost", "uok_search_advantage",
    ))
    ldecision, pdecision = left["decision"], right["decision"]
    comparison = {
        "same_proposal": ldecision["proposed_pairs"] == pdecision["proposed_pairs"],
        "same_committed": ldecision["committed_pairs"] == pdecision["committed_pairs"],
        "same_gate_reason": ldecision["uok_gate_reason"] == pdecision["uok_gate_reason"],
        "legacy_decision": ldecision["decision"],
        "paired_decision": pdecision["decision"],
        "legacy_action_tie": ldecision["action_tie_with_h7_incumbent"],
        "paired_action_tie": pdecision["action_tie_with_h7_incumbent"],
        "interpretation": "observed first-tick decisions only; no superiority or outcome ranking",
    }
    return {
        "matched": matched_inputs and matched_search,
        "matched_physical_inputs": matched_inputs,
        "matched_frozen_search_and_incumbent": matched_search,
        "reason": None if matched_inputs and matched_search else "first-tick physical/search identity differs",
        "first_tick_comparison": comparison,
    }


def _count(value: Any, label: str) -> int:
    if type(value) is not int or value < 0:
        raise EvidenceError(f"{label} must be a nonnegative integer")
    return value


def _opt_in_invariants(cases: dict[str, dict[str, Any]]) -> tuple[bool, str | None]:
    if set(cases) != set(ARMS):
        return False, "cannot check opt-in invariants after an arm failure"
    for epoch in cases["legacy"]["event"]["trace"]["decision_epochs"]:
        if "uok_calibrated_validation" in epoch["score_terms"]:
            return False, "legacy trace acquired calibrated-only diagnostics"
    for epoch in cases["paired"]["event"]["trace"]["decision_epochs"]:
        terms = epoch["score_terms"]
        if "uok_improved" not in terms:
            continue
        epoch_id = epoch["epoch_id"]
        if type(terms["uok_improved"]) is not bool:
            raise EvidenceError(f"paired epoch {epoch_id} has a non-boolean decision")
        validation = _validation_terms(terms)
        if not validation or terms.get("uok_calibrated_validation") is not True:
            return False, f"paired epoch {epoch_id} lacks calibrated diagnostics"
        used = _count(terms["uok_evals_used"], "total evaluations")
        val_used = _count(validation["uok_validation_evals_used"], "validation evaluations")
        blocks = _count(validation["uok_validation_n_blocks"], "validation blocks")
        planned = _count(validation["uok_validation_planned_blocks"], "planned blocks")
        scenario_count = _count(validation["uok_validation_scenario_count"], "validation scenarios")
        scores = validation["uok_validation_scenario_scores"]
        block_means = validation["uok_validation_block_means"]
        if validation.get("uok_validation_max_evals") != PILOT_MAX_EVALS:
            return False, f"paired epoch {epoch_id} changed the evaluation budget"
        if validation.get("uok_validation_deterministic_budget") is not True:
            return False, f"paired epoch {epoch_id} left deterministic budget mode"
        if used > PILOT_MAX_EVALS or val_used > used or val_used != 4 * blocks:
            return False, f"paired epoch {epoch_id} has invalid evaluation accounting"
        if not isinstance(scores, list) or val_used != 2 * len(scores):
            return False, f"paired epoch {epoch_id} has invalid scenario accounting"
        if not isinstance(block_means, list) or blocks != len(block_means) or blocks > planned:
            return False, f"paired epoch {epoch_id} has invalid block accounting"
        if scenario_count != 4 or planned not in (0, scenario_count // 2):
            return False, f"paired epoch {epoch_id} changed the frozen validation plan"
        ci_valid = validation["uok_validation_ci_valid"] is True
        completed = validation["uok_validation_stop_reason"] == "COMPLETED"
        if planned == 0 and (val_used or blocks or completed):
            return False, f"paired epoch {epoch_id} has unplanned validation work"
        if ci_valid != (completed and blocks == planned):
            return False, f"paired epoch {epoch_id} has contradictory completion diagnostics"
        if terms["uok_improved"] and not (ci_valid and blocks == planned >= 2):
            return False, f"paired epoch {epoch_id} promoted without complete validation"
    return True, None


def run_pilot(executor=execute_case) -> dict[str, Any]:
    """Execute exactly two predetermined rows and retain every failure."""
    rows = []
    cases: dict[str, dict[str, Any]] = {}
    for arm in ARMS:
        try:
            case = executor(CASE_ID, "uok_rh", uok_rh_config=pilot_config(arm))
            summary = _summary(case, arm)
            _checked_summary(case, summary, arm)
            rows.append(summary)
            cases[arm] = case
        except Exception as exc:  # Execution, summarization, and serialization all fail closed.
            rows.append(_invalid(arm, _failure_reason(exc)))
    try:
        matching = _matching(cases)
    except Exception as exc:
        matching = {
            "matched": False, "matched_physical_inputs": False,
            "matched_frozen_search_and_incumbent": False,
            "reason": f"matching failed: {_failure_reason(exc)}", "first_tick_comparison": None,
        }
    try:
        invariants, invariant_reason = _opt_in_invariants(cases)
    except Exception as exc:
        invariants, invariant_reason = False, _failure_reason(exc)
    valid_rows = [row for row in rows if row["status"] == "valid"]
    valid = (
        len(valid_rows) == len(ARMS)
        and isinstance(matching, dict) and matching.get("matched") is True
        and invariants is True
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "development_only": True,
        "pilot": True,
        "case_id": CASE_ID,
        "planned_row_count": len(ARMS),
        "executed_row_count": len(rows),
        "valid_row_count": len(valid_rows),
        "invalid_row_count": len(rows) - len(valid_rows),
        "status": "valid" if valid else "invalid",
        "evidence_valid": valid,
        "matching": matching,
        "opt_in_invariants_hold": invariants,
        "opt_in_invariant_failure_reason": invariant_reason,
        "rows": rows,
        "physical_actuation_enabled": False,
        "field_acceptance": False,
        "policy_ranking": None,
        "unconditional_coverage_claim": False,
        "limitations": [
            "One predefined development smoke comparison is descriptive, not a benchmark or novelty result.",
            "Only first-tick search evidence, seeds, H7 incumbents, frontiers, and exact solver budgets are matched; later states may diverge.",
            "Student-t intervals with two or few blocks are normal-theory model-based diagnostics, not unconditional coverage guarantees.",
            "Validation scores are independent frozen rollout scores, not independent physical experiments.",
            "Open tails, holds, ties, stale/unattempted work, and invalid rows remain visible; no sealed protocol is changed.",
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
            "matched": report["matching"]["matched"],
            "opt_in_invariants_hold": report["opt_in_invariants_hold"],
            "decision_counts": {row["arm"]: row.get("decision_counts") for row in report["rows"]},
        }
        console_text = _json_text(console)
    except Exception as exc:  # Keep the CLI machine-readable after unexpected report tampering.
        report = {
            "schema_version": SCHEMA_VERSION, "status": "invalid", "evidence_valid": False,
            "executed_row_count": 0, "valid_row_count": 0, "invalid_row_count": 0,
            "matching": {"matched": False}, "opt_in_invariants_hold": False,
            "failure_reason": _failure_reason(exc), "rows": [],
        }
        report_text = _json_text(report)
        console_text = _json_text(report)
    output.write_text(report_text, encoding="utf-8")
    print(console_text, end="")
    return 0 if report["evidence_valid"] is True and report["status"] == "valid" else 1


if __name__ == "__main__":
    raise SystemExit(main())
