"""Fail-closed integrity tests for the two guarded Stage-I pilot reporters."""
from __future__ import annotations

import copy
import json
import math

import pytest

import tools.check_stage_i_latency as latency_cli
import tools.check_stage_i_validation as validation_cli


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _finite(report: dict) -> None:
    json.dumps(report, sort_keys=True, allow_nan=False)


def _latency_case(policy: str, mode: str) -> dict:
    epoch = {
        "epoch_id": "epoch-0", "now_s": 22.0,
        "input_sha256": "input", "prepolicy_edge_sha256": "frontier",
        "prepolicy_pairs": [[0, 0]],
        "proposed_pairs": [{"agent_id": 0, "job_id": 0}],
        "committed_pairs": [[0, 0]], "failed_pairs": [], "unattempted_pairs": [],
        "delayed_invalidation": None, "timing": None,
        "score_terms": {"h7_evals_used": 1, "uok_evals_used": 2},
    }
    return {
        "row": {
            "row_id": latency_cli._case_row_id(policy, mode), "status": "valid", "evidence_valid": True,
            "exogenous_sha256": "exogenous", "completion_status": "closed",
            "backlog": {"unfinished": 0}, "physical": {"actuation": False},
        },
        "event": {
            "preselection": {"projection": {"now_s": 22.0}, "first_decision": copy.deepcopy(epoch)},
            "trace": {"decision_epochs": [epoch], "counters": {"unattempted_pairs": 0, "failed_pairs": 0}},
            "execution_commits": [], "decision_latency": {},
        },
    }


def _latency_executor(tape_id, resource, policy, *, latency_mode, fixed_delay_s):
    require(fixed_delay_s == 1.0, "Pilot delay changed")
    return _latency_case(policy, latency_mode)


def test_latency_valid_baseline_uses_d2_tick_and_finite_counts() -> None:
    report = latency_cli.run_pilot(_latency_executor)
    require(report["evidence_valid"] and report["status"] == "valid", "Synthetic valid pilot was rejected")
    require(report["executed_row_count"] == report["valid_row_count"] == 9, "Valid row counts drifted")
    require(report["invalid_row_count"] == 0, "Valid pilot acquired invalid rows")
    require(report["initial_observation_tick_s"] == report["first_tick_observation_s"] == 22.0,
            "D2 observation tick metadata is inconsistent")
    _finite(report)


def test_latency_summarization_and_executor_failures_are_both_retained(monkeypatch) -> None:
    real_summary = latency_cli._summary

    def summarize(case, policy, mode):
        if policy == "h7_m0_bnb" and mode == "fixed_s":
            raise RuntimeError("actual summarization failure")
        return real_summary(case, policy, mode)

    def execute(tape_id, resource, policy, *, latency_mode, fixed_delay_s):
        if policy == "uok_rh" and latency_mode == "zero":
            raise RuntimeError("executor failure")
        return _latency_executor(
            tape_id, resource, policy, latency_mode=latency_mode, fixed_delay_s=fixed_delay_s,
        )

    monkeypatch.setattr(latency_cli, "_summary", summarize)
    report = latency_cli.run_pilot(execute)
    require(report["executed_row_count"] == 9 and report["valid_row_count"] == 7
            and report["invalid_row_count"] == 2, "Failed summaries escaped row accounting")
    reasons = [row["failure_reason"] for row in report["rows"] if row["status"] == "invalid"]
    require(any("actual summarization failure" in reason for reason in reasons), "Summary reason was lost")
    require(any("executor failure" in reason for reason in reasons), "Executor reason was lost")
    require(not report["evidence_valid"], "Mixed-validity pilot was accepted")
    _finite(report)


@pytest.mark.parametrize("tamper", ["wrong_id", "empty", "invalid", "nan", "inf"])
def test_latency_rejects_malformed_or_nonfinite_summaries(monkeypatch, tamper: str) -> None:
    real_summary = latency_cli._summary

    def summarize(case, policy, mode):
        if policy != "strong_decoupled" or mode != "zero":
            return real_summary(case, policy, mode)
        if tamper == "empty":
            return {}
        summary = real_summary(case, policy, mode)
        if tamper == "wrong_id":
            summary["row_id"] = "alien"
        elif tamper == "invalid":
            summary.update(status="invalid", failure_reason="retained invalid status")
        else:
            summary["latency_totals"]["engine_scheduled_latency_s"] = math.nan if tamper == "nan" else math.inf
        return summary

    monkeypatch.setattr(latency_cli, "_summary", summarize)
    report = latency_cli.run_pilot(_latency_executor)
    require(report["valid_row_count"] == 8 and report["invalid_row_count"] == 1,
            f"{tamper} summary was counted as valid")
    require(not report["evidence_valid"], f"{tamper} summary was accepted")
    require(report["rows"][0]["status"] == "invalid" and report["rows"][0]["failure_reason"],
            "Malformed row lost its failure reason")
    _finite(report)


def test_latency_first_tick_corruption_and_wrong_common_tick_fail_closed() -> None:
    def corrupt(tape_id, resource, policy, *, latency_mode, fixed_delay_s):
        case = _latency_case(policy, latency_mode)
        if policy == "h7_m0_bnb" and latency_mode == "fixed_s":
            case["event"]["preselection"]["first_decision"]["prepolicy_edge_sha256"] = "tampered"
        return case

    report = latency_cli.run_pilot(corrupt)
    require(not report["evidence_valid"] and report["invalid_row_count"] == 0,
            "Parity corruption was converted into a row execution failure")
    parity = next(row for row in report["zero_fixed_proposal_parity"] if row["policy"] == "h7_m0_bnb")
    require(not parity["matched"] and parity["reason"], "Zero/fixed corruption escaped parity")

    def wrong_tick(tape_id, resource, policy, *, latency_mode, fixed_delay_s):
        case = _latency_case(policy, latency_mode)
        case["event"]["preselection"]["first_decision"]["now_s"] = 20.0
        return case

    wrong = latency_cli.run_pilot(wrong_tick)
    require(not wrong["evidence_valid"] and not wrong["first_tick_comparable"],
            "A common but wrong D2 first tick was accepted")
    require(wrong["initial_observation_tick_s"] == 22.0 and wrong["first_tick_observation_s"] == 20.0,
            "Observed and expected tick metadata were conflated")
    _finite(wrong)


def test_latency_all_invalid_is_finite_and_has_no_parity_crash() -> None:
    def fail(*args, **kwargs):
        raise RuntimeError("all rows unavailable")

    report = latency_cli.run_pilot(fail)
    require(report["executed_row_count"] == report["invalid_row_count"] == 9
            and report["valid_row_count"] == 0, "All-invalid counts are wrong")
    require(report["first_tick_observation_s"] is None and not report["first_tick_comparable"],
            "All-invalid pilot fabricated a first tick")
    require(all(not row["matched"] for row in report["zero_fixed_proposal_parity"]),
            "All-invalid pilot acquired parity")
    _finite(report)


def _validation_case(arm: str) -> dict:
    terms = {
        "h7_evals_used": 1, "uok_h7_incumbent_pairs": [[0, 0]],
        "uok_incumbent_cost": 10.0, "uok_chosen_cost": 9.0, "uok_search_advantage": 1.0,
        "uok_improved": False, "uok_evals_used": 8, "uok_stop_reason": "COMPLETED",
        "uok_gate_reason": "HOLD", "uok_candidates_screened": 1, "uok_candidates_rolled_out": 1,
    }
    if arm == "paired":
        terms.update({
            "uok_calibrated_validation": True, "uok_validation_confidence": 0.95,
            "uok_validation_scenario_count": 4, "uok_validation_max_evals": 96,
            "uok_validation_budget_ms": 100.0, "uok_validation_deterministic_budget": True,
            "uok_validation_evals_available": 88, "uok_validation_planned_blocks": 2,
            "uok_validation_n_blocks": 2, "uok_validation_evals_used": 8,
            "uok_validation_se": 0.1, "uok_validation_stop_reason": "COMPLETED",
            "uok_validation_inference": "STUDENT_T_CI", "uok_validation_ci_valid": True,
            "uok_validation_block_means": [0.5, 0.5],
            "uok_validation_scenario_scores": [
                {"scenario": index, "incumbent_cost": 10.0, "challenger_cost": 9.5, "advantage": 0.5}
                for index in range(1, 5)
            ],
        })
    epoch = {
        "epoch_id": "epoch-0", "now_s": 20.0, "input_sha256": "input",
        "prepolicy_edge_sha256": "frontier", "prepolicy_pairs": [[0, 0]],
        "proposed_pairs": [{"agent_id": 0, "job_id": 0}], "committed_pairs": [[0, 0]],
        "failed_pairs": [], "unattempted_pairs": [], "delayed_invalidation": None,
        "score_terms": terms,
    }
    return {
        "row": {
            "case_id": validation_cli.CASE_ID, "policy": "uok_rh", "status": "valid", "evidence_valid": True,
            "exogenous_sha256": "exogenous", "decision_sha256": f"decision-{arm}",
            "outcome_sha256": f"outcome-{arm}", "effective_flags": {"r3_enabled": True, "r3_h4_energy_audit": True},
            "battery_acceptance": {"accepted": True}, "physical": {}, "backlog": {},
        },
        "event": {
            "effective_r3_config": {}, "charger_resources": [{}],
            "preselection": {"projection": {"now_s": 20.0}, "first_decision": copy.deepcopy(epoch)},
            "trace": {"decision_epochs": [epoch]},
        },
    }


def _validation_executor(case_id, policy, *, uok_rh_config):
    return _validation_case("paired" if uok_rh_config.calibrated_validation else "legacy")


def test_validation_valid_baseline_and_first_tick_tampering() -> None:
    report = validation_cli.run_pilot(_validation_executor)
    require(report["evidence_valid"] and report["valid_row_count"] == 2,
            f"Synthetic validation baseline failed: {report['opt_in_invariant_failure_reason']}")
    _finite(report)

    def corrupt(case_id, policy, *, uok_rh_config):
        case = _validation_executor(case_id, policy, uok_rh_config=uok_rh_config)
        if uok_rh_config.calibrated_validation:
            case["event"]["preselection"]["first_decision"]["input_sha256"] = "tampered"
        return case

    corrupted = validation_cli.run_pilot(corrupt)
    require(not corrupted["evidence_valid"] and not corrupted["matching"]["matched_physical_inputs"],
            "Validation first-tick tampering was accepted")
    _finite(corrupted)


def test_validation_summarization_executor_and_nonfinite_failures(monkeypatch) -> None:
    real_summary = validation_cli._summary

    def summarize(case, arm):
        if arm == "paired":
            raise RuntimeError("validation summarization failure")
        return real_summary(case, arm)

    def execute(case_id, policy, *, uok_rh_config):
        if not uok_rh_config.calibrated_validation:
            raise RuntimeError("validation executor failure")
        return _validation_executor(case_id, policy, uok_rh_config=uok_rh_config)

    monkeypatch.setattr(validation_cli, "_summary", summarize)
    report = validation_cli.run_pilot(execute)
    require(report["executed_row_count"] == report["invalid_row_count"] == 2
            and report["valid_row_count"] == 0, "Validation failures escaped counts")
    require(all(row["failure_reason"] for row in report["rows"]), "Validation failure reasons were dropped")
    _finite(report)

    monkeypatch.setattr(validation_cli, "_summary", real_summary)

    def nonfinite(case_id, policy, *, uok_rh_config):
        case = _validation_executor(case_id, policy, uok_rh_config=uok_rh_config)
        if uok_rh_config.calibrated_validation:
            case["row"]["backlog"]["unfinished"] = math.inf
        return case

    invalid = validation_cli.run_pilot(nonfinite)
    require(invalid["valid_row_count"] == invalid["invalid_row_count"] == 1
            and not invalid["evidence_valid"], "Nonfinite validation row was accepted")
    _finite(invalid)


def test_validation_parity_extraction_and_budget_tampering_fail_closed(monkeypatch) -> None:
    def minimal_summary(case, arm):
        return {
            "arm": arm, "status": "valid", "failure_reason": None,
            "calibrated_validation": arm == "paired", "decisions": [],
        }

    def malformed(case_id, policy, *, uok_rh_config):
        case = _validation_executor(case_id, policy, uok_rh_config=uok_rh_config)
        if uok_rh_config.calibrated_validation:
            del case["event"]["preselection"]
        return case

    monkeypatch.setattr(validation_cli, "_summary", minimal_summary)
    report = validation_cli.run_pilot(malformed)
    require(not report["evidence_valid"] and not report["matching"]["matched"]
            and "matching failed" in report["matching"]["reason"], "Parity extraction crashed or passed")
    _finite(report)
    monkeypatch.undo()

    def negative_budget(case_id, policy, *, uok_rh_config):
        case = _validation_executor(case_id, policy, uok_rh_config=uok_rh_config)
        if uok_rh_config.calibrated_validation:
            case["event"]["trace"]["decision_epochs"][0]["score_terms"]["uok_evals_used"] = -1
        return case

    invalid = validation_cli.run_pilot(negative_budget)
    require(not invalid["evidence_valid"] and not invalid["opt_in_invariants_hold"]
            and invalid["opt_in_invariant_failure_reason"], "Negative evaluation accounting passed")
    _finite(invalid)


def test_invalid_cli_reports_are_external_finite_and_nonzero(tmp_path, monkeypatch, capsys) -> None:
    def fail(*args, **kwargs):
        raise RuntimeError("retained CLI row failure")

    for module, name in ((latency_cli, "latency"), (validation_cli, "validation")):
        invalid = module.run_pilot(fail)
        monkeypatch.setattr(module, "run_pilot", lambda invalid=invalid: invalid)
        output = tmp_path / f"{name}.json"
        code = module.main(["--development-only", "--pilot", "--out-json", str(output)])
        require(code == 1, f"{name} invalid CLI returned success")
        require(json.loads(output.read_text(encoding="utf-8")) == invalid, f"{name} report changed")
        json.loads(capsys.readouterr().out)
