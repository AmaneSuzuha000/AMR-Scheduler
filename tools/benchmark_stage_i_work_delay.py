#!/usr/bin/env python3
"""Bounded Stage-I F1 development study of UOK breadth and fixed work delay.

The full grid is five tight DEV-peak tapes x four treatments x zero/fixed 1 s
(40 rows).  The pilot is its first eight rows (DEV-peak-1 only).  Raw physical
cases are written separately from summaries.  No actuation, holdout, tuning,
wall-time matching, policy ranking, or full-grid execution is implied.

Examples (outputs must be outside the checkout)::

    python -B tools/benchmark_stage_i_work_delay.py --development-only --validate-only
    python -B tools/benchmark_stage_i_work_delay.py --development-only --pilot --out-json <external>
    python -B tools/benchmark_stage_i_work_delay.py --development-only --full-grid --out-json <external>
"""
from __future__ import annotations

import argparse
import copy
import sys
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
from itertools import product
from math import fsum, isfinite
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.algorithms.uok_rh import UokRhConfig  # noqa: E402
from amr_sched.unified_runtime.development_tapes import (  # noqa: E402
    get_development_tape,
    normalized_tape_digest,
    validate_development_tape,
)
from amr_sched.unified_runtime.industrial_feasibility import TURNAROUND_LIMIT_S  # noqa: E402
from amr_sched.unified_runtime.policy_matrix import (  # noqa: E402
    D2_RESOURCES,
    EvidenceError,
    execute_d2_case,
    validate_case,
    validate_d2_resource,
)
from tools.benchmark_h4_policy_matrix import (  # noqa: E402
    _d2_runtime_identity,
    _external_output,
    _fingerprint,
    _git_identity,
    _json_text,
)

SCHEMA_VERSION = "stage-i-f1-work-delay/1"
RAW_SCHEMA_VERSION = "stage-i-f1-work-delay-raw/1"
TAPE_IDS = tuple(f"DEV-peak-{index}" for index in range(1, 6))
RESOURCE_LABEL = "tight"
TREATMENTS = (
    ("strong_decoupled", "strong_decoupled", None),
    ("h7_m0_bnb", "h7_m0_bnb", None),
    ("uok_rh_k6", "uok_rh", 6),
    ("uok_rh_k12", "uok_rh", 12),
)
DELAYS_S = (0.0, 1.0)
MAX_EVALS = 512
UOK_SEED = 20261217
LIMITATIONS = [
    "Five authored F1 development tapes are the only clusters; pilot uncertainty has one cluster and no inferential interval.",
    "Fixed delay is virtual decision latency, not measured ambient latency; host wall time is not matched or used as a work proxy.",
    "Closed-pair tardiness and valid-row completion coverage are descriptive; negative, zero, same-action, open, and invalid outcomes are retained.",
    "Search rollouts and calibrated-validation rollouts are model evaluations, not independent physical experiments.",
    "No superiority, novelty, industrial certification, field acceptance, or full-grid result is claimed by validation or the pilot.",
]


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise EvidenceError(message)


def uok_config(top_k_finalists: int) -> UokRhConfig:
    """Return one of the two frozen UOK arms; only breadth differs."""
    _require(top_k_finalists in {6, 12}, "UOK breadth must be 6 or 12")
    return UokRhConfig(
        budget_ms=100.0,
        max_evals=MAX_EVALS,
        deterministic_budget=True,
        n_search_scenarios=4,
        n_val_scenarios=4,
        use_crn=True,
        top_k_finalists=top_k_finalists,
        enable_hall_opportunity_price=True,
        enable_bay_guidance=False,
        enable_validation_gate=True,
        objective_variant="value",
        min_advantage_margin_s=5.0,
        lcb_z=1.0,
        latency_penalty_per_s=0.0,
        seed=UOK_SEED,
        calibrated_validation=True,
        validation_confidence=0.95,
    )


def _row_id(tape_id: str, treatment_id: str, delay_s: float) -> str:
    return f"{RESOURCE_LABEL}/{tape_id}/{treatment_id}/delay-{int(delay_s)}"


def _driver_row_id(task: dict[str, Any]) -> str:
    base = f"{RESOURCE_LABEL}/{task['tape_id']}/{task['policy']}/repeat-0"
    return base + "/latency-fixed_s" if task["delay_s"] else base


def build_plan(mode: str = "full-grid") -> list[dict[str, Any]]:
    """Predeclare the exact 40-row grid or its first eight rows."""
    _require(mode in {"pilot", "full-grid"}, f"Unknown work-delay mode {mode!r}")
    validate_d2_resource(RESOURCE_LABEL, D2_RESOURCES[RESOURCE_LABEL])
    rows = []
    for tape_id in TAPE_IDS[:1 if mode == "pilot" else 5]:
        tape = get_development_tape(tape_id)
        validate_development_tape(tape)
        for treatment_id, policy, breadth in TREATMENTS:
            config = uok_config(breadth) if breadth is not None else None
            for delay_s in DELAYS_S:
                rows.append({
                    "row_id": _row_id(tape_id, treatment_id, delay_s),
                    "tape_id": tape_id,
                    "resource_label": RESOURCE_LABEL,
                    "normalized_tape_sha256": normalized_tape_digest(tape),
                    "treatment_id": treatment_id,
                    "policy": policy,
                    "top_k_finalists": breadth,
                    "delay_s": delay_s,
                    "decision_latency_mode": "zero" if delay_s == 0.0 else "fixed_s",
                    "uok_config": asdict(config) if config is not None else None,
                    "repeat": 0,
                    "status": "planned_not_executed",
                })
    expected = 8 if mode == "pilot" else 40
    _require(len(rows) == expected and len({row["row_id"] for row in rows}) == expected,
             "Work-delay plan cardinality or identity drifted")
    if mode == "full-grid":
        _require(rows[:8] == build_plan("pilot"), "Pilot is not the first eight full-grid rows")
    return rows


def study_provenance() -> dict[str, Any]:
    """Reuse the D2 runtime identity and disclose this benchmark's source state."""
    paths = {
        "tools/benchmark_stage_i_work_delay.py",
        "amr_sched/unified_runtime/policy_matrix.py",
    }
    return {
        "runtime": _d2_runtime_identity(),
        "benchmark_source_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "git": _git_identity(paths),
    }


def _pairs(rows: Any) -> list[list[int]]:
    result = []
    for row in rows:
        if isinstance(row, dict):
            result.append([int(row["agent_id"]), int(row["job_id"])])
        else:
            result.append([int(row[0]), int(row[1])])
    return result


def _predecision(case: dict[str, Any]) -> dict[str, Any]:
    first = case["event"]["preselection"]["first_decision"]
    return {
        "now_s": first["now_s"],
        "input_sha256": first["input_sha256"],
        "prepolicy_edge_sha256": first["prepolicy_edge_sha256"],
        "prepolicy_pairs": copy.deepcopy(first["prepolicy_pairs"]),
        "projection": copy.deepcopy(case["event"]["preselection"]["projection"]),
        "exogenous_sha256": case["row"]["exogenous_sha256"],
        "effective_r3_config": copy.deepcopy(case["event"]["effective_r3_config"]),
    }


def _proposal(case: dict[str, Any]) -> dict[str, Any]:
    first = copy.deepcopy(case["event"]["preselection"]["first_decision"])
    for key in ("committed_pairs", "failed_pairs", "unattempted_pairs", "delayed_invalidation", "timing"):
        first.pop(key, None)
    return first


def _actions(case: dict[str, Any]) -> list[list[list[int]]]:
    return [_pairs(epoch["proposed_pairs"])
            for epoch in case["event"]["trace"]["decision_epochs"]]


def _count(terms: dict[str, Any], key: str, issues: list[str]) -> int:
    value = terms.get(key)
    if type(value) is not int or value < 0:
        issues.append(f"missing or invalid {key}")
        return 0
    return value


def _work(case: dict[str, Any], task: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    issues: list[str] = []
    totals = Counter()
    per_epoch_max = 0
    promotions = 0
    same_incumbent = 0
    solver_epochs = 0
    for epoch in case["event"]["trace"]["decision_epochs"]:
        terms = epoch["score_terms"]
        h7 = terms.get("h7_evals_used", 0)
        if type(h7) is not int or h7 < 0:
            issues.append("missing or invalid h7_evals_used")
            h7 = 0
        totals["h7_evals_used"] += h7
        if task["policy"] != "uok_rh" or "uok_improved" not in terms:
            continue
        solver_epochs += 1
        used = _count(terms, "uok_evals_used", issues)
        validation = _count(terms, "uok_validation_evals_used", issues)
        screened = _count(terms, "uok_candidates_screened", issues)
        rolled = _count(terms, "uok_candidates_rolled_out", issues)
        per_epoch_max = max(per_epoch_max, used)
        if used > MAX_EVALS:
            issues.append(f"epoch {epoch['epoch_id']} exceeded max_evals={MAX_EVALS}")
        if validation > used or validation % 2:
            issues.append(f"epoch {epoch['epoch_id']} has invalid validation evaluation accounting")
        if rolled > min(task["top_k_finalists"], screened):
            issues.append(f"epoch {epoch['epoch_id']} has invalid finalist accounting")
        totals["uok_evals_used"] += used
        totals["validation_evals_used"] += validation
        totals["candidates_screened"] += screened
        totals["candidates_rolled_out"] += rolled
        totals["validation_scenario_scores"] += len(terms.get("uok_validation_scenario_scores", ()))
        promoted = terms["uok_improved"] is True
        promotions += promoted
        same_incumbent += _pairs(epoch["proposed_pairs"]) == _pairs(
            terms.get("uok_h7_incumbent_pairs", ()),
        )
        if promoted and epoch["committed_pairs"]:
            totals["promoted_and_committed_epochs"] += 1
    totals["search_rollout_evals_used"] = totals["uok_evals_used"] - totals["validation_evals_used"]
    return {
        "h7_evals_used": totals["h7_evals_used"],
        "uok_evals_used": totals["uok_evals_used"] if task["policy"] == "uok_rh" else None,
        "search_rollout_evals_used": (
            totals["search_rollout_evals_used"] if task["policy"] == "uok_rh" else None
        ),
        "validation_evals_used": totals["validation_evals_used"] if task["policy"] == "uok_rh" else None,
        "validation_scenario_scores": (
            totals["validation_scenario_scores"] if task["policy"] == "uok_rh" else None
        ),
        "candidates_screened": totals["candidates_screened"] if task["policy"] == "uok_rh" else None,
        "candidates_rolled_out": totals["candidates_rolled_out"] if task["policy"] == "uok_rh" else None,
        "uok_solver_epochs": solver_epochs if task["policy"] == "uok_rh" else None,
        "uok_per_epoch_max_evals_used": per_epoch_max if task["policy"] == "uok_rh" else None,
        "uok_max_evals_budget": MAX_EVALS if task["policy"] == "uok_rh" else None,
        "promotions": promotions if task["policy"] == "uok_rh" else None,
        "holds": solver_epochs - promotions if task["policy"] == "uok_rh" else None,
        "promoted_and_committed_epochs": (
            totals["promoted_and_committed_epochs"] if task["policy"] == "uok_rh" else None
        ),
        "same_action_as_h7_incumbent_epochs": same_incumbent if task["policy"] == "uok_rh" else None,
        "accounting": "actual traced evaluations; totals vary by row and are not assumed equal",
    }, issues


def _latency_and_loss(case: dict[str, Any], task: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    event = case["event"]
    epochs = event["trace"]["decision_epochs"]
    metrics = event.get("decision_latency")
    issues = []
    if task["delay_s"] and not isinstance(metrics, dict):
        issues.append("fixed-delay engine telemetry is unavailable")
    metrics = metrics if isinstance(metrics, dict) else {}
    counters = event["trace"]["counters"]
    latency = {
        "decision_count": len(epochs),
        "injected_latency_s": fsum(
            float(epoch.get("timing", {}).get("injected_latency_s", 0.0)) for epoch in epochs
        ),
        "plans_scheduled": int(metrics.get("plans_scheduled", 0)),
        "plans_applied": int(metrics.get("plans_applied", 0)),
        "plans_stale": int(metrics.get("plans_stale", 0)),
        "plans_horizon_censored": int(metrics.get("plans_horizon_censored", 0)),
        "duplicate_callbacks_rejected": int(metrics.get("duplicate_callbacks_rejected", 0)),
        "delayed_invalidations": int(counters.get("delayed_invalidations", 0)),
    }
    lost = {
        **copy.deepcopy(case["row"]["backlog"]),
        "stale_actions_rejected": int(metrics.get("stale_actions_rejected", 0)),
        "stale_proposal_epochs": sum(
            epoch["delayed_invalidation"] == "STALE_EXECUTION_VALIDATION" for epoch in epochs
        ),
        "failed_pairs": int(counters.get("failed_pairs", 0)),
        "unattempted_pairs": int(counters.get("unattempted_pairs", 0)),
        "meaning": "unfinished or unattempted work at the finite cutoff, not a permanent-loss claim",
    }
    return latency, lost, issues


def _closed_tardiness(case: dict[str, Any]) -> float | None:
    if case["row"]["completion_status"] != "closed":
        return None
    records = case["event"]["acceptance_records"]
    expected = {row["id"] for row in case["event"]["exogenous_input"]["input_tape"]["wagons"]}
    _require({row["wagon_id"] for row in records} == expected, "Closed wagon identities are incomplete")
    values = []
    for row in records:
        completed = row["completed_s"]
        arrival = row["external_arrival_s"]
        _require(not isinstance(completed, bool) and isinstance(completed, (int, float))
                 and isfinite(float(completed)), "Closed wagon has no finite completion time")
        _require(not isinstance(arrival, bool) and isinstance(arrival, (int, float))
                 and isfinite(float(arrival)), "Wagon has no finite external arrival")
        values.append(max(0.0, float(completed) - float(arrival) - TURNAROUND_LIMIT_S))
    return fsum(values)


def _summarize(case: dict[str, Any], task: dict[str, Any]) -> dict[str, Any]:
    row = case["row"]
    _require(case.get("study_row_id") == task["row_id"] and row["row_id"] == _driver_row_id(task)
             and row["tape_id"] == task["tape_id"] and row["policy"] == task["policy"]
             and row["completion_status"] in {"closed", "open"},
             f"Returned identity differs for {task['row_id']}")
    _require(row["effective_flags"]["decision_latency_mode"] == task["decision_latency_mode"]
             and not row["effective_flags"]["physical_actuation_enabled"],
             f"Delay/actuation contract differs for {task['row_id']}")
    work, work_issues = _work(case, task)
    latency, lost, latency_issues = _latency_and_loss(case, task)
    issues = work_issues + latency_issues
    physical = row["physical"]
    coverage = float(physical["wagons_completed"]) / float(physical["wagons_eligible"])
    return {
        "row_id": task["row_id"], "tape_id": task["tape_id"],
        "treatment_id": task["treatment_id"], "policy": task["policy"],
        "top_k_finalists": task["top_k_finalists"], "delay_s": task["delay_s"],
        "status": "valid", "evidence_valid": not issues, "failure_reason": None,
        "completion_status": row["completion_status"], "open_reason": row["open_reason"],
        "completion_coverage": coverage,
        "completed_wagons": physical["wagons_completed"], "eligible_wagons": physical["wagons_eligible"],
        "total_external_clock_tardiness_s": _closed_tardiness(case),
        "tardiness_unavailable_reason": (
            None if row["completion_status"] == "closed" else "open row is excluded only from closed-pair tardiness"
        ),
        "tardiness_definition": "sum max(0, completed_s - external_arrival_s - 10800) over all wagons; closed rows only",
        "solver_work": work, "latency": latency, "lost_work_and_tail": lost,
        "decision_sha256": row["decision_sha256"], "outcome_sha256": row["outcome_sha256"],
        "exogenous_sha256": row["exogenous_sha256"],
        "raw_case_sha256": _fingerprint(case),
        "diagnostic_limitations": issues,
        "wall_time_matched": False,
    }


def _invalid(task: dict[str, Any], reason: str) -> tuple[dict[str, Any], dict[str, Any]]:
    identity = {key: task[key] for key in (
        "row_id", "tape_id", "resource_label", "treatment_id", "policy", "top_k_finalists", "delay_s",
    )}
    case = {"study_row_id": task["row_id"], "row": {
        **identity, "status": "invalid", "evidence_valid": False, "failure_reason": reason,
        "completion_status": "invalid", "open_reason": None, "field_acceptance": False,
        "physical_actuation_enabled": False,
    }, "event": {**identity, "status": "invalid", "failure_reason": reason,
                 "event_evidence_unavailable_reason": reason}}
    return case, {
        **identity, "status": "invalid", "evidence_valid": False, "failure_reason": reason,
        "completion_status": "invalid", "completion_coverage": None,
        "total_external_clock_tardiness_s": None,
        "tardiness_unavailable_reason": reason, "solver_work": None,
        "latency": None, "lost_work_and_tail": None, "raw_case_sha256": _fingerprint(case),
        "diagnostic_limitations": [reason], "wall_time_matched": False,
    }


def _parity(cases: dict[str, dict[str, Any]], tasks: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    domains = []
    proposals = []
    for tape_id in dict.fromkeys(task["tape_id"] for task in tasks):
        tape_tasks = [task for task in tasks if task["tape_id"] == tape_id]
        present = [cases[task["row_id"]] for task in tape_tasks
                   if cases[task["row_id"]]["row"]["status"] == "valid"]
        matched = len(present) == len(tape_tasks)
        if matched:
            reference = _predecision(present[0])
            matched = all(_predecision(case) == reference for case in present[1:])
        domains.append({"tape_id": tape_id, "matched": matched,
                        "reason": None if matched else "missing/invalid row or first-tick predecision domain differs"})
        for task in tape_tasks:
            if task["delay_s"] != 0.0:
                continue
            fixed_id = _row_id(tape_id, task["treatment_id"], 1.0)
            zero = cases[task["row_id"]]
            fixed = cases[fixed_id]
            valid = zero["row"]["status"] == fixed["row"]["status"] == "valid"
            matched = valid and _proposal(zero) == _proposal(fixed)
            proposals.append({
                "tape_id": tape_id, "treatment_id": task["treatment_id"],
                "top_k_finalists": task["top_k_finalists"], "matched": matched,
                "reason": None if matched else "invalid row or zero/fixed first proposal differs",
            })
    return domains, proposals


def _comparison(left_task: dict[str, Any], right_task: dict[str, Any], kind: str,
                cases: dict[str, dict[str, Any]], summaries: dict[str, dict[str, Any]]) -> dict[str, Any]:
    left = summaries[left_task["row_id"]]
    right = summaries[right_task["row_id"]]
    valid = left["status"] == right["status"] == "valid"
    closed = valid and left["completion_status"] == right["completion_status"] == "closed"
    same_action = _actions(cases[left["row_id"]]) == _actions(cases[right["row_id"]]) if valid else None
    tardiness_delta = (
        right["total_external_clock_tardiness_s"] - left["total_external_clock_tardiness_s"]
        if closed else None
    )
    coverage_delta = right["completion_coverage"] - left["completion_coverage"] if valid else None
    result = {
        "tape_id": left_task["tape_id"], "comparison_kind": kind,
        "contrast": "right_minus_left", "left_row_id": left["row_id"], "right_row_id": right["row_id"],
        "treatment_id": left_task["treatment_id"] if kind == "fixed_minus_zero" else None,
        "delay_s": left_task["delay_s"] if kind == "breadth_12_minus_6" else None,
        "status": "invalid" if not valid else "valid" if closed else "open",
        "same_action": same_action,
        "action_outcome": None if not valid else "same_action" if same_action else "divergent",
        "closed_set": closed,
        "left_total_external_clock_tardiness_s": left["total_external_clock_tardiness_s"],
        "right_total_external_clock_tardiness_s": right["total_external_clock_tardiness_s"],
        "total_external_clock_tardiness_delta_s": tardiness_delta,
        "tardiness_delta_unavailable_reason": None if closed else "both rows must be valid and closed",
        "left_completion_coverage": left["completion_coverage"],
        "right_completion_coverage": right["completion_coverage"],
        "completion_coverage_delta": coverage_delta,
        "decision_hash_match": left.get("decision_sha256") == right.get("decision_sha256") if valid else None,
        "outcome_hash_match": left.get("outcome_sha256") == right.get("outcome_sha256") if valid else None,
        "policy_ranking": None,
    }
    if kind == "breadth_12_minus_6":
        left_work = left["solver_work"]["uok_evals_used"] if valid else None
        right_work = right["solver_work"]["uok_evals_used"] if valid else None
        result["actual_uok_evals_delta"] = right_work - left_work if valid else None
        if not closed:
            effect = "unavailable_open_or_invalid"
        elif tardiness_delta == coverage_delta == 0 and left_work == right_work and same_action:
            effect = "no_observed_effect"
        elif tardiness_delta == coverage_delta == 0:
            effect = "no_aggregate_outcome_effect; action or actual work differs"
        else:
            effect = "observed_descriptive_difference"
        result["breadth_effect"] = effect
        result["breadth_no_effect_observed"] = effect == "no_observed_effect"
    return result


def _comparisons(tasks: list[dict[str, Any]], cases: dict[str, dict[str, Any]],
                 summaries: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for tape_id in dict.fromkeys(task["tape_id"] for task in tasks):
        for treatment_id, _, _ in TREATMENTS:
            zero = next(task for task in tasks if task["row_id"] == _row_id(tape_id, treatment_id, 0.0))
            fixed = next(task for task in tasks if task["row_id"] == _row_id(tape_id, treatment_id, 1.0))
            result.append(_comparison(zero, fixed, "fixed_minus_zero", cases, summaries))
        for delay_s in DELAYS_S:
            left = next(task for task in tasks if task["row_id"] == _row_id(tape_id, "uok_rh_k6", delay_s))
            right = next(task for task in tasks if task["row_id"] == _row_id(tape_id, "uok_rh_k12", delay_s))
            result.append(_comparison(left, right, "breadth_12_minus_6", cases, summaries))
    return result


def _percentile(values: list[float], probability: float) -> float:
    ordered = sorted(values)
    position = probability * (len(ordered) - 1)
    lower = int(position)
    fraction = position - lower
    return ordered[lower] * (1.0 - fraction) + ordered[min(lower + 1, len(ordered) - 1)] * fraction


def _uncertainty(values: list[tuple[str, float]], full_grid: bool) -> dict[str, Any]:
    _require(len(values) <= 5, "Uncertainty cannot exceed five tape clusters")
    clusters = [value for _, value in values]
    mean = fsum(clusters) / len(clusters) if clusters else None
    interval = None
    reason = "fewer than two available clusters" if len(clusters) < 2 else None
    resamples = 0
    if full_grid and len(clusters) >= 2:
        draws = [fsum(clusters[index] for index in indices) / len(clusters)
                 for indices in product(range(len(clusters)), repeat=len(clusters))]
        interval = [_percentile(draws, 0.025), _percentile(draws, 0.975)]
        resamples = len(draws)
    elif not full_grid:
        reason = "pilot has only one tape cluster; no inferential interval"
    return {
        "tape_cluster_ids": [tape_id for tape_id, _ in values], "cluster_count": len(clusters),
        "mean_available_cluster_delta": mean, "exact_cluster_bootstrap_ci95": interval,
        "exact_bootstrap_resample_count": resamples, "interval_unavailable_reason": reason if interval is None else None,
        "scope": "available authored development tape clusters only; no population coverage claim",
    }


def _uncertainties(comparisons: list[dict[str, Any]], mode: str) -> list[dict[str, Any]]:
    result = []
    keys = dict.fromkeys((row["comparison_kind"], row["treatment_id"], row["delay_s"]) for row in comparisons)
    for kind, treatment_id, delay_s in keys:
        rows = [row for row in comparisons if (row["comparison_kind"], row["treatment_id"], row["delay_s"])
                == (kind, treatment_id, delay_s)]
        tardiness = [(row["tape_id"], row["total_external_clock_tardiness_delta_s"])
                     for row in rows if row["total_external_clock_tardiness_delta_s"] is not None]
        coverage = [(row["tape_id"], row["completion_coverage_delta"])
                    for row in rows if row["completion_coverage_delta"] is not None]
        result.append({
            "comparison_kind": kind, "treatment_id": treatment_id, "delay_s": delay_s,
            "contrast": "right_minus_left", "declared_tape_cluster_count": 1 if mode == "pilot" else 5,
            "total_external_clock_tardiness_delta_s": _uncertainty(tardiness, mode == "full-grid"),
            "completion_coverage_delta": _uncertainty(coverage, mode == "full-grid"),
        })
    return result


def _same_json(left: Any, right: Any) -> bool:
    """Compare JSON values without Python's bool/int and int/float coercions."""
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(_same_json(left[key], right[key]) for key in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(_same_json(a, b) for a, b in zip(left, right))
    return left == right


def _is_sha256(value: Any) -> bool:
    return type(value) is str and len(value) == 64 and all(char in "0123456789abcdef" for char in value)


def _validate_provenance(report: dict[str, Any], raw: dict[str, Any],
                         expected_runtime_identity: dict[str, Any] | None) -> None:
    """Bind declared provenance; authenticate its runtime only against an external expectation."""
    provenance = report.get("provenance")
    _require(isinstance(provenance, dict)
             and raw.get("runtime_identity_sha256") == _fingerprint(provenance),
             "Work-delay provenance/runtime binding differs")
    _require(type(report.get("provenance_stable")) is bool,
             "Work-delay provenance stability flag is not Boolean")
    canonical_keys = {"runtime", "benchmark_source_sha256", "git"}
    runtime = provenance.get("runtime")
    if canonical_keys & provenance.keys():
        _require(provenance.keys() == canonical_keys and isinstance(runtime, dict)
                 and _is_sha256(provenance.get("benchmark_source_sha256"))
                 and isinstance(provenance.get("git"), dict),
                 "Work-delay canonical provenance is incomplete")
        behavior_keys = ("source", "scenario", "native", "python", "dependencies", "settings")
        _require(runtime.get("schema_version") == "stage-i3-d2-resume-identity/1"
                 and all(key in runtime for key in behavior_keys)
                 and _is_sha256(runtime.get("deterministic_behavior_sha256"))
                 and runtime["deterministic_behavior_sha256"] == _fingerprint(
                     {key: runtime[key] for key in behavior_keys})
                 and _is_sha256(runtime.get("identity_sha256"))
                 and runtime["identity_sha256"] == _fingerprint(
                     {key: value for key, value in runtime.items() if key != "identity_sha256"}),
                 "Work-delay runtime identity is not canonical")
    if expected_runtime_identity is not None:
        _require(runtime is not None and _same_json(runtime, expected_runtime_identity),
                 "Work-delay runtime differs from the externally trusted identity")


def _evidence_valid(report: dict[str, Any]) -> bool:
    return bool(report["provenance_stable"] is True and report["invalid_row_count"] == 0
                and report["accounting_invalid_row_count"] == 0
                and all(row["matched"] is True for row in report["first_tick_domain_parity"])
                and all(row["matched"] is True for row in report["zero_fixed_proposal_parity"]))


def run_study(mode: str = "pilot", *, executor=execute_d2_case,
              provenance: dict[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Execute exactly the selected fixed plan and independently retain every row."""
    tasks = build_plan(mode)
    identity = study_provenance() if provenance is None else copy.deepcopy(provenance)
    cases = []
    summaries = []
    for task in tasks:
        try:
            config = UokRhConfig(**task["uok_config"]) if task["uok_config"] is not None else None
            case = executor(
                task["tape_id"], RESOURCE_LABEL, task["policy"], repeat=0,
                decision_latency_mode=task["decision_latency_mode"], decision_latency_s=task["delay_s"],
                uok_rh_config=config,
            )
            case["study_row_id"] = task["row_id"]
            validate_case(case)
            summary = _summarize(case, task)
        except (EvidenceError, ValueError, RuntimeError, TypeError, KeyError) as exc:
            case, summary = _invalid(task, str(exc))
        cases.append(case)
        summaries.append(summary)
    by_case = {case["study_row_id"]: case for case in cases}
    by_summary = {row["row_id"]: row for row in summaries}
    domain_parity, proposal_parity = _parity(by_case, tasks)
    comparisons = _comparisons(tasks, by_case, by_summary)
    invalid_count = sum(row["status"] == "invalid" for row in summaries)
    accounting_invalid = sum(row["status"] == "valid" and not row["evidence_valid"] for row in summaries)
    open_count = sum(row["completion_status"] == "open" for row in summaries)
    report = {
        "schema_version": SCHEMA_VERSION, "development_only": True, "mode": mode,
        "actual_generation_executed": True, "worker_count": 1,
        "planned_row_count": len(tasks), "executed_row_count": len(summaries),
        "valid_row_count": len(summaries) - invalid_count, "invalid_row_count": invalid_count,
        "accounting_invalid_row_count": accounting_invalid, "open_row_count": open_count,
        "closed_row_count": len(summaries) - invalid_count - open_count,
        "plan": tasks, "plan_sha256": _fingerprint(tasks), "provenance": identity,
        "provenance_stable": (study_provenance() if provenance is None else copy.deepcopy(provenance)) == identity,
        "first_tick_domain_parity": domain_parity, "zero_fixed_proposal_parity": proposal_parity,
        "rows": summaries, "paired_comparisons": comparisons,
        "cluster_uncertainty": _uncertainties(comparisons, mode),
        "raw_case_count": len(cases), "raw_evidence_separate": True,
        "wall_time_matching_claim": False, "physical_actuation_enabled": False,
        "field_acceptance": False, "policy_ranking": None, "limitations": list(LIMITATIONS),
    }
    report["evidence_valid"] = _evidence_valid(report)
    report["status"] = "invalid" if not report["evidence_valid"] else "valid_open" if open_count else "valid"
    raw = {
        "schema_version": RAW_SCHEMA_VERSION, "development_only": True, "mode": mode,
        "plan_sha256": report["plan_sha256"], "runtime_identity_sha256": _fingerprint(identity),
        "raw_case_count": len(cases), "cases": cases, "physical_actuation_enabled": False,
    }
    _json_text(report)
    _json_text(raw)
    return report, raw


_ALLOWED_EFFECTIVE_FLAGS = frozenset({
    "single_part", "nested_blocks", "production_fifo", "bay_guidance", "wms_strict",
    "r3_enabled", "r3_h4_energy_audit", "r3_enforce_battery_availability", "r3_book_charger_trips",
    "decision_latency_mode", "nonzero_decision_latency_available", "fault_injection_enabled",
    "physical_actuation_enabled", "timing_profile", "arrival_window_s", "follow_up_horizon_s",
    "observation_horizon_s", "external_arrival_interruption_only", "kind_group_last_kit_surrogate",
})
_BOOLEAN_EFFECTIVE_FLAGS = frozenset({
    "single_part", "nested_blocks", "production_fifo", "bay_guidance", "wms_strict",
    "r3_enabled", "r3_h4_energy_audit", "r3_enforce_battery_availability", "r3_book_charger_trips",
    "nonzero_decision_latency_available", "fault_injection_enabled", "physical_actuation_enabled",
    "external_arrival_interruption_only",
})


def _validate_row_contract(case: dict[str, Any], task: dict[str, Any]) -> None:
    row = case.get("row")
    event = case.get("event")
    _require(isinstance(row, dict) and isinstance(event, dict), "Valid raw case lacks row/event objects")
    for key in ("row_id", "tape_id", "resource_label", "policy"):
        expected = _driver_row_id(task) if key == "row_id" else task[key]
        _require(_same_json(row.get(key), expected), f"Raw {key} differs for {task['row_id']}")
    optional_identities = {
        "treatment_id": task["treatment_id"], "top_k_finalists": task["top_k_finalists"],
        "delay_s": task["delay_s"], "decision_latency_mode": task["decision_latency_mode"],
        "decision_latency_s": task["delay_s"], "repeat": task["repeat"],
    }
    for container in (row, event):
        for key, expected in optional_identities.items():
            if key in container:
                _require(_same_json(container[key], expected),
                         f"Raw {key} differs for {task['row_id']}")
        if "development_only" in container:
            _require(container["development_only"] is True, "Raw development flag differs")
        if "field_acceptance" in container:
            _require(container["field_acceptance"] is False, "Raw field-acceptance flag differs")
    flags = row.get("effective_flags")
    _require(isinstance(flags, dict) and not set(flags) - _ALLOWED_EFFECTIVE_FLAGS,
             f"Raw effective flags are unknown for {task['row_id']}")
    _require(all(type(flags[key]) is bool for key in _BOOLEAN_EFFECTIVE_FLAGS if key in flags)
             and flags.get("decision_latency_mode") == task["decision_latency_mode"]
             and flags.get("physical_actuation_enabled") is False
             and flags.get("fault_injection_enabled", False) is False,
             f"Raw effective flags differ for {task['row_id']}")
    if "nonzero_decision_latency_available" in flags:
        _require(flags["nonzero_decision_latency_available"] is bool(task["delay_s"]),
                 "Raw delay-availability flag differs")
    physical = row.get("physical")
    _require(isinstance(physical, dict)
             and all(type(physical.get(key)) is int and physical[key] >= 0
                     for key in ("wagons_completed", "wagons_eligible"))
             and physical["wagons_eligible"] > 0
             and physical["wagons_completed"] <= physical["wagons_eligible"],
             "Raw completion counts are invalid")
    contract = event.get("development_contract")
    if isinstance(contract, dict):
        _require(contract.get("fault_injection_enabled", False) is False
                 and contract.get("whole_wagon_surrogate_claim", False) is False,
                 "Raw development contract enables an excluded claim")


def validate_bundle(report: dict[str, Any], raw: dict[str, Any], *,
                    expected_runtime_identity: dict[str, Any] | None = None) -> None:
    """Fail closed structurally; an external runtime expectation adds trusted verification."""
    _require(isinstance(report, dict) and isinstance(raw, dict), "Work-delay bundle roots must be objects")
    _require(report.get("development_only") is True and raw.get("development_only") is True
             and report.get("actual_generation_executed") is True
             and report.get("raw_evidence_separate") is True
             and report.get("wall_time_matching_claim") is False
             and report.get("physical_actuation_enabled") is False
             and raw.get("physical_actuation_enabled") is False
             and report.get("field_acceptance") is False and report.get("policy_ranking") is None
             and _same_json(report.get("limitations"), LIMITATIONS),
             "Work-delay development/actuation flags differ")
    _validate_provenance(report, raw, expected_runtime_identity)
    _json_text(report)
    _json_text(raw)
    _require(report.get("schema_version") == SCHEMA_VERSION and raw.get("schema_version") == RAW_SCHEMA_VERSION,
             "Work-delay bundle schema differs")
    mode = report.get("mode")
    tasks = build_plan(mode)
    _require(_same_json(raw.get("mode"), mode) and _same_json(report.get("plan"), tasks)
             and report.get("plan_sha256") == raw.get("plan_sha256") == _fingerprint(tasks),
             "Work-delay plan or raw binding differs")
    summaries = report.get("rows")
    cases = raw.get("cases")
    _require(isinstance(summaries, list) and isinstance(cases, list)
             and len(summaries) == len(cases) == len(tasks)
             and all(isinstance(row, dict) for row in summaries)
             and all(isinstance(case, dict) for case in cases),
             "Work-delay row evidence is missing")
    _require(all(type(row.get("row_id")) is str for row in summaries)
             and all(type(case.get("study_row_id")) is str for case in cases),
             "Work-delay row identities are not strings")
    submitted_summaries = {row["row_id"]: row for row in summaries}
    recomputed_summaries = {}
    expected = [task["row_id"] for task in tasks]
    summary_ids = [row.get("row_id") for row in summaries]
    case_ids = [case.get("study_row_id") for case in cases]
    _require(Counter(summary_ids) == Counter(expected) and Counter(case_ids) == Counter(expected)
             and len(set(summary_ids)) == len(expected) and len(set(case_ids)) == len(expected),
             "Work-delay row evidence has missing, alien, or duplicate identities")
    by_case = {case["study_row_id"]: case for case in cases}
    by_summary = {row["row_id"]: row for row in summaries}
    for task in tasks:
        row_id = task["row_id"]
        case = by_case[row_id]
        if case.get("row", {}).get("status") == "valid":
            _validate_row_contract(case, task)
            validate_case(case)
            expected_summary = _summarize(case, task)
        else:
            reason = case["row"].get("failure_reason")
            _require(case["row"].get("status") == "invalid" and isinstance(reason, str) and reason,
                     f"Invalid row {row_id} lacks an independent failure record")
            expected_case, expected_summary = _invalid(task, reason)
            _require(_same_json(case, expected_case), f"Retained invalid raw case differs for {row_id}")
        _require(_same_json(submitted_summaries[row_id], expected_summary),
                 f"Summary/raw evidence differs for {row_id}")
        recomputed_summaries[row_id] = expected_summary
    by_summary = recomputed_summaries
    domain, proposal = _parity(by_case, tasks)
    comparisons = _comparisons(tasks, by_case, by_summary)
    _require(_same_json(report.get("first_tick_domain_parity"), domain)
             and _same_json(report.get("zero_fixed_proposal_parity"), proposal)
             and _same_json(report.get("paired_comparisons"), comparisons)
             and _same_json(report.get("cluster_uncertainty"), _uncertainties(comparisons, mode)),
             "Work-delay parity, paired, or uncertainty evidence differs")
    rows = list(by_summary.values())
    invalid_count = sum(row["status"] == "invalid" for row in rows)
    valid_count = sum(row["status"] == "valid" for row in rows)
    accounting_invalid = sum(row["status"] == "valid" and row["evidence_valid"] is False for row in rows)
    open_count = sum(row["status"] == "valid" and row["completion_status"] == "open" for row in rows)
    counts = {
        "worker_count": 1, "planned_row_count": len(tasks), "executed_row_count": len(rows),
        "valid_row_count": valid_count, "invalid_row_count": invalid_count,
        "accounting_invalid_row_count": accounting_invalid, "open_row_count": open_count,
        "closed_row_count": valid_count - open_count, "raw_case_count": len(cases),
    }
    for key, expected_count in counts.items():
        _require(_same_json(report.get(key), expected_count),
                 f"Work-delay recomputed count differs: {key}")
    _require(_same_json(raw.get("raw_case_count"), len(cases)), "Work-delay raw case count differs")
    evidence_input = {
        **counts, "provenance_stable": report["provenance_stable"],
        "first_tick_domain_parity": domain, "zero_fixed_proposal_parity": proposal,
    }
    evidence_valid = _evidence_valid(evidence_input)
    expected_status = "invalid" if not evidence_valid else "valid_open" if open_count else "valid"
    _require(_same_json(report.get("evidence_valid"), evidence_valid)
             and _same_json(report.get("status"), expected_status),
             "Work-delay recomputed evidence status is contradictory")


def validation_report() -> tuple[dict[str, Any], dict[str, Any]]:
    tasks = build_plan("full-grid")
    identity = study_provenance()
    report = {
        "schema_version": SCHEMA_VERSION, "development_only": True, "mode": "validate-only",
        "status": "validated_design_only", "evidence_valid": True,
        "actual_generation_executed": False, "planned_row_count": 40, "pilot_row_count": 8,
        "tape_ids": list(TAPE_IDS), "resource_label": RESOURCE_LABEL,
        "treatments": [{"treatment_id": name, "policy": policy, "top_k_finalists": breadth}
                       for name, policy, breadth in TREATMENTS],
        "delays_s": list(DELAYS_S), "plan": tasks, "plan_sha256": _fingerprint(tasks),
        "provenance": identity, "physical_actuation_enabled": False, "field_acceptance": False,
        "policy_ranking": None, "wall_time_matching_claim": False, "limitations": list(LIMITATIONS),
    }
    return report, {"schema_version": RAW_SCHEMA_VERSION, "development_only": True,
                    "mode": "validate-only", "plan_sha256": report["plan_sha256"],
                    "raw_case_count": 0, "cases": [], "physical_actuation_enabled": False}


def _raw_path(path: Path) -> Path:
    return path.with_name(f"{path.stem}.raw{path.suffix}")


def _write_pair(path: Path, report: dict[str, Any], raw: dict[str, Any]) -> None:
    destination = _external_output(path)
    _require(destination.suffix.lower() == ".json", "--out-json must name a .json file")
    raw_destination = _external_output(_raw_path(destination))
    _require(raw_destination != destination, "Summary and raw evidence paths must differ")
    output = dict(report)
    output["raw_evidence_file"] = raw_destination.name
    summary_text = _json_text(output)
    raw_text = _json_text(raw)
    destination.write_text(summary_text, encoding="utf-8", newline="\n")
    raw_destination.write_text(raw_text, encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development-only", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--validate-only", action="store_true")
    mode.add_argument("--pilot", action="store_true", help="execute only the first eight rows")
    mode.add_argument("--full-grid", action="store_true", help="explicit 40-row development grid")
    parser.add_argument("--out-json", type=Path)
    args = parser.parse_args(argv)
    try:
        _require(args.development_only, "--development-only is mandatory")
        _require(sum((args.validate_only, args.pilot, args.full_grid)) == 1,
                 "requires exactly one of --validate-only, --pilot, --full-grid")
        _require(args.validate_only or args.out_json is not None,
                 "actual modes require --out-json outside the repository")
        if args.validate_only:
            report, raw = validation_report()
        else:
            report, raw = run_study("pilot" if args.pilot else "full-grid")
        if args.out_json is not None:
            _write_pair(args.out_json, report, raw)
        print(_json_text({
            "schema_version": SCHEMA_VERSION, "mode": report["mode"], "status": report["status"],
            "evidence_valid": report["evidence_valid"], "planned_row_count": report["planned_row_count"],
            "executed_row_count": report.get("executed_row_count", 0),
            "invalid_row_count": report.get("invalid_row_count", 0),
            "open_row_count": report.get("open_row_count", 0),
            "raw_evidence_file": _raw_path(args.out_json).name if args.out_json is not None else None,
        }), end="")
        return 0 if report["evidence_valid"] else 2
    except (EvidenceError, ValueError, RuntimeError, OSError, KeyError, TypeError) as exc:
        print(_json_text({"schema_version": SCHEMA_VERSION, "status": "invalid", "evidence_valid": False,
                          "reason": str(exc), "physical_actuation_enabled": False}), end="")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
