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
        "arm": arm, "status": "invalid", "failure_reason": reason,
        "calibrated_validation": arm == "paired", "decisions": [],
    }


def _matching(cases: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if set(cases) != set(ARMS):
        return {"matched": False, "reason": "one or both arms failed", "first_tick_comparison": None}
    legacy, paired = (cases[arm] for arm in ARMS)
    left, right = (_first_tick(cases[arm]) for arm in ARMS)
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
        validation = _validation_terms(terms)
        if not validation or terms.get("uok_calibrated_validation") is not True:
            return False, f"paired epoch {epoch['epoch_id']} lacks calibrated diagnostics"
        used = int(terms["uok_evals_used"])
        val_used = int(validation["uok_validation_evals_used"])
        blocks = int(validation["uok_validation_n_blocks"])
        scores = validation["uok_validation_scenario_scores"]
        if used > PILOT_MAX_EVALS or val_used > used or val_used != 2 * len(scores):
            return False, f"paired epoch {epoch['epoch_id']} has invalid evaluation accounting"
        if blocks != len(validation["uok_validation_block_means"]):
            return False, f"paired epoch {epoch['epoch_id']} has invalid block accounting"
        if terms["uok_improved"] and not (
            validation["uok_validation_ci_valid"]
            and validation["uok_validation_stop_reason"] == "COMPLETED"
            and blocks == validation["uok_validation_planned_blocks"] >= 2
        ):
            return False, f"paired epoch {epoch['epoch_id']} promoted without complete validation"
    return True, None


def run_pilot(executor=execute_case) -> dict[str, Any]:
    """Execute exactly two predetermined rows and retain every failure."""
    rows = []
    cases: dict[str, dict[str, Any]] = {}
    for arm in ARMS:
        try:
            case = executor(CASE_ID, "uok_rh", uok_rh_config=pilot_config(arm))
            summary = _summary(case, arm)
            cases[arm] = case
            rows.append(summary)
        except (EvidenceError, ValueError, RuntimeError, TypeError, KeyError) as exc:
            rows.append(_invalid(arm, str(exc)))
    matching = _matching(cases)
    invariants, invariant_reason = _opt_in_invariants(cases)
    valid = len(cases) == len(ARMS) and matching["matched"] and invariants
    return {
        "schema_version": SCHEMA_VERSION,
        "development_only": True,
        "pilot": True,
        "case_id": CASE_ID,
        "planned_row_count": len(ARMS),
        "executed_row_count": len(rows),
        "valid_row_count": len(cases),
        "invalid_row_count": len(rows) - len(cases),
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
    report = run_pilot()
    output.write_text(_json_text(report), encoding="utf-8")
    print(_json_text({
        "schema_version": SCHEMA_VERSION,
        "status": report["status"],
        "evidence_valid": report["evidence_valid"],
        "executed_row_count": report["executed_row_count"],
        "invalid_row_count": report["invalid_row_count"],
        "matched": report["matching"]["matched"],
        "opt_in_invariants_hold": report["opt_in_invariants_hold"],
        "decision_counts": {row["arm"]: row.get("decision_counts") for row in report["rows"]},
    }), end="")
    return 0 if report["evidence_valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
