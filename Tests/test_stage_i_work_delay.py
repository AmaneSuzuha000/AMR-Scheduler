"""Bounded Stage-I work/delay grid, retention, parity, and evidence tests."""
from __future__ import annotations

import copy
import json
from dataclasses import asdict

import pytest

import tools.benchmark_stage_i_work_delay as study
from amr_sched.unified_runtime import policy_matrix


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _identity(tape_id: str, policy: str, breadth: int | None, delay_s: float) -> str:
    treatment = policy if breadth is None else f"uok_rh_k{breadth}"
    return study._row_id(tape_id, treatment, delay_s)


def _fake_case(tape_id: str, policy: str, breadth: int | None, delay_s: float, *,
               used_override: int | None = None, open_row: bool = False,
               changed_proposal: bool = False, flat: bool = False) -> dict:
    treatment = policy if breadth is None else f"uok_rh_k{breadth}"
    row_id = f"tight/{tape_id}/{policy}/repeat-0" + ("/latency-fixed_s" if delay_s else "")
    pair = [0, 1 if changed_proposal else 0]
    proposed = [{"agent_id": pair[0], "job_id": pair[1]}]
    effect = 5 if breadth is None or flat else 30 if breadth == 6 else 10
    fixed_effect = 0 if flat else int(delay_s)
    completed = 1 if open_row else 2
    terms = {"h7_evals_used": 7 if policy != "strong_decoupled" else 0}
    if policy == "uok_rh":
        used = used_override if used_override is not None else 20 if flat else 20 + breadth
        terms.update({
            "uok_improved": False, "uok_evals_used": used,
            "uok_validation_evals_used": 8, "uok_candidates_screened": 10,
            "uok_candidates_rolled_out": 4,
            "uok_validation_scenario_scores": [{}, {}, {}, {}],
            "uok_h7_incumbent_pairs": [pair],
        })
    first = {
        "epoch_id": 1, "now_s": 20.0, "input_sha256": "input",
        "prepolicy_edge_sha256": "frontier", "prepolicy_pairs": [[0, 0], [0, 1]],
        "proposed_pairs": proposed, "committed_pairs": [pair], "failed_pairs": [],
        "unattempted_pairs": [], "delayed_invalidation": None, "score_terms": terms,
    }
    if delay_s:
        first["timing"] = {"injected_latency_s": 1.0}
    records = [{
        "wagon_id": wagon_id, "external_arrival_s": 0.0,
        "completed_s": 10800.0 + effect + fixed_effect + wagon_id,
    } for wagon_id in range(completed)]
    metrics = {
        "plans_scheduled": 1, "plans_applied": 1, "plans_stale": 0,
        "plans_horizon_censored": 0, "duplicate_callbacks_rejected": 0,
        "stale_actions_rejected": 0,
    }
    return {
        "row": {
            "row_id": row_id, "tape_id": tape_id, "resource_label": "tight",
            "treatment_id": treatment, "policy": policy, "status": "valid", "evidence_valid": True,
            "completion_status": "open" if open_row else "closed",
            "open_reason": "finite cutoff" if open_row else None,
            "decision_sha256": f"decision-{policy}", "outcome_sha256": f"outcome-{effect}",
            "exogenous_sha256": "exogenous",
            "effective_flags": {
                "decision_latency_mode": "fixed_s" if delay_s else "zero",
                "physical_actuation_enabled": False,
            },
            "physical": {"wagons_completed": completed, "wagons_eligible": 2},
            "backlog": {"incomplete_wagons": int(open_row), "unattempted_pairs": 0},
        },
        "event": {
            "preselection": {"projection": {"now_s": 20.0}, "first_decision": first},
            "effective_r3_config": {"enabled": True},
            "exogenous_input": {"input_tape": {"wagons": [{"id": 0}, {"id": 1}]}},
            "acceptance_records": records,
            "decision_latency": metrics if delay_s else None,
            "trace": {
                "decision_epochs": [first],
                "counters": {
                    "delayed_invalidations": 0, "failed_pairs": 0, "unattempted_pairs": 0,
                },
            },
        },
        "decision_payload": {}, "outcome_payload": {},
    }


def _executor(calls: list, **controls):
    def execute(tape_id, resource, policy, *, repeat, decision_latency_mode,
                decision_latency_s, uok_rh_config):
        breadth = uok_rh_config.top_k_finalists if uok_rh_config is not None else None
        calls.append((tape_id, resource, policy, breadth, decision_latency_mode,
                      decision_latency_s, asdict(uok_rh_config) if uok_rh_config else None))
        if controls.get("fail") == (policy, breadth, decision_latency_s):
            raise RuntimeError("retained execution failure")
        return _fake_case(
            tape_id, policy, breadth, decision_latency_s,
            used_override=controls.get("used_override") if (policy, breadth, decision_latency_s)
            == controls.get("budget_arm") else None,
            open_row=(policy, breadth, decision_latency_s) == controls.get("open_arm"),
            changed_proposal=(policy, breadth, decision_latency_s) == controls.get("changed_arm"),
            flat=controls.get("flat", False),
        )
    return execute


def _run(monkeypatch, **controls):
    calls = []
    monkeypatch.setattr(study, "validate_case", lambda case: None)
    report, raw = study.run_study(
        "pilot", executor=_executor(calls, **controls), provenance={"test": "fixed"},
    )
    return report, raw, calls


def test_exact_grid_pilot_prefix_and_common_uok_settings() -> None:
    full = study.build_plan("full-grid")
    pilot = study.build_plan("pilot")
    require(len(full) == 40 and len(pilot) == 8 and full[:8] == pilot,
            "Grid is not 40 rows with the pilot as its first eight")
    require({row["tape_id"] for row in full} == set(study.TAPE_IDS)
            and {row["resource_label"] for row in full} == {"tight"},
            "Grid changed its fixed tapes/resource")
    require(all(sum(row["tape_id"] == tape_id for row in full) == 8 for tape_id in study.TAPE_IDS),
            "Each tape must have four treatments times two delays")
    configs = [row["uok_config"] for row in full if row["uok_config"] is not None]
    require(len(configs) == 20, "UOK arm count drifted")
    for config in configs:
        require(config["max_evals"] == 512 and config["deterministic_budget"]
                and config["n_val_scenarios"] == 4 and config["calibrated_validation"]
                and config["enable_validation_gate"] and not config["enable_bay_guidance"]
                and config["seed"] == study.UOK_SEED, "UOK common settings drifted")
    stripped = [{key: value for key, value in config.items() if key != "top_k_finalists"}
                for config in configs]
    require(all(config == stripped[0] for config in stripped), "UOK arms differ beyond breadth")
    require({config["top_k_finalists"] for config in configs} == {6, 12}, "Breadth levels drifted")
    with pytest.raises(study.EvidenceError):
        study.uok_config(7)


def test_pilot_executes_both_delays_and_reports_actual_work_and_pairs(monkeypatch) -> None:
    report, raw, calls = _run(monkeypatch)
    require(len(calls) == report["executed_row_count"] == raw["raw_case_count"] == 8,
            "Pilot did not execute exactly eight rows")
    require({call[4:] and call[4] for call in calls} == {"zero", "fixed_s"},
            "Both delay modes were not exercised")
    require(all(call[2] != "uok_rh" or call[6]["max_evals"] == 512 for call in calls),
            "Executor did not receive the fixed UOK budget")
    require(report["evidence_valid"] and report["status"] == "valid", "Fake closed pilot became invalid")
    rows = {row["row_id"]: row for row in report["rows"]}
    six = rows[study._row_id("DEV-peak-1", "uok_rh_k6", 0.0)]["solver_work"]
    twelve = rows[study._row_id("DEV-peak-1", "uok_rh_k12", 0.0)]["solver_work"]
    require(six["uok_evals_used"] == 26 and twelve["uok_evals_used"] == 32
            and six["search_rollout_evals_used"] == 18
            and six["validation_evals_used"] == 8, "Actual rollout/validation work was not measured")
    require(len(report["paired_comparisons"]) == 6
            and len(report["cluster_uncertainty"]) == 6, "Pilot contrast count drifted")
    breadth = next(row for row in report["paired_comparisons"]
                   if row["comparison_kind"] == "breadth_12_minus_6" and row["delay_s"] == 0.0)
    require(breadth["total_external_clock_tardiness_delta_s"] == -40
            and breadth["actual_uok_evals_delta"] == 6
            and breadth["breadth_effect"] == "observed_descriptive_difference",
            "Negative outcome and positive work deltas were not preserved")
    require(all(row["exact_cluster_bootstrap_ci95"] is None
                for group in report["cluster_uncertainty"]
                for row in (group["total_external_clock_tardiness_delta_s"],)),
            "One pilot cluster acquired an inferential interval")
    study.validate_bundle(report, raw)


def test_breadth_no_effect_is_explicit_not_assumed_from_budget(monkeypatch) -> None:
    report, _, _ = _run(monkeypatch, flat=True)
    breadth = [row for row in report["paired_comparisons"] if row["comparison_kind"] == "breadth_12_minus_6"]
    require(all(row["breadth_no_effect_observed"] and row["breadth_effect"] == "no_observed_effect"
                and row["actual_uok_evals_delta"] == 0 for row in breadth),
            "No-effect breadth outcomes were not explicitly reported")


def test_invalid_and_open_rows_remain_independent_denominators(monkeypatch) -> None:
    failed, failed_raw, _ = _run(monkeypatch, fail=("strong_decoupled", None, 0.0))
    require(failed["invalid_row_count"] == 1 and not failed["evidence_valid"]
            and failed_raw["cases"][0]["row"]["status"] == "invalid",
            "Execution failure was dropped or certified")
    opened, opened_raw, _ = _run(monkeypatch, open_arm=("h7_m0_bnb", None, 1.0))
    require(opened["evidence_valid"] and opened["status"] == "valid_open"
            and opened["open_row_count"] == 1 and opened_raw["raw_case_count"] == 8,
            "Open row was dropped or made raw evidence invalid")
    pair = next(row for row in opened["paired_comparisons"]
                if row["treatment_id"] == "h7_m0_bnb")
    require(pair["status"] == "open" and pair["total_external_clock_tardiness_delta_s"] is None
            and pair["completion_coverage_delta"] == -0.5,
            "Open-pair coverage/tardiness semantics drifted")
    study.validate_bundle(opened, opened_raw)


def test_missing_duplicate_and_corrupted_raw_evidence_fail_closed(monkeypatch) -> None:
    report, raw, _ = _run(monkeypatch)
    missing = copy.deepcopy(raw)
    missing["cases"].pop()
    with pytest.raises(study.EvidenceError, match="missing|duplicate|identities"):
        study.validate_bundle(report, missing)
    duplicate = copy.deepcopy(raw)
    duplicate["cases"][1] = copy.deepcopy(duplicate["cases"][0])
    with pytest.raises(study.EvidenceError, match="missing|duplicate|identities"):
        study.validate_bundle(report, duplicate)
    corrupt = copy.deepcopy(raw)
    corrupt["cases"][0]["event"]["preselection"]["first_decision"]["prepolicy_pairs"].pop()
    with pytest.raises(study.EvidenceError, match="Summary/raw"):
        study.validate_bundle(report, corrupt)


def test_budget_and_zero_fixed_parity_never_certify(monkeypatch) -> None:
    over, _, _ = _run(
        monkeypatch, budget_arm=("uok_rh", 12, 0.0), used_override=513,
    )
    require(over["accounting_invalid_row_count"] == 1 and not over["evidence_valid"],
            "Over-budget solver work was certified")
    row = next(row for row in over["rows"] if row["top_k_finalists"] == 12 and row["delay_s"] == 0.0)
    require(row["solver_work"]["uok_per_epoch_max_evals_used"] == 513
            and row["diagnostic_limitations"], "Actual over-budget count/reason was hidden")
    parity, _, _ = _run(monkeypatch, changed_arm=("uok_rh", 6, 1.0))
    require(not parity["evidence_valid"]
            and any(not row["matched"] and row["treatment_id"] == "uok_rh_k6"
                    for row in parity["zero_fixed_proposal_parity"]),
            "Zero/fixed proposal divergence was not retained")


def test_d2_narrow_uok_config_passthrough(monkeypatch) -> None:
    captured = {}

    def fake_execute(*args, **kwargs):
        captured.update(kwargs)
        return {"row": {"status": "valid"}}

    monkeypatch.setattr(policy_matrix, "execute_case", fake_execute)
    config = study.uok_config(12)
    result = policy_matrix.execute_d2_case("DEV-peak-1", "tight", "uok_rh", uok_rh_config=config)
    require(result["row"]["status"] == "valid" and captured["uok_rh_config"] is config,
            "execute_d2_case did not pass through the exact UOK config")


def test_cli_validate_only_pilot_raw_separation_and_guards(tmp_path, monkeypatch, capsys) -> None:
    require(study.main([]) == 2 and "--development-only" in capsys.readouterr().out,
            "CLI development guard is missing")
    design = {"schema_version": study.SCHEMA_VERSION, "mode": "validate-only",
              "status": "validated_design_only", "evidence_valid": True, "planned_row_count": 40}
    monkeypatch.setattr(study, "validation_report", lambda: (design, {"cases": []}))
    require(study.main(["--development-only", "--validate-only"]) == 0,
            "Validate-only mode failed")
    printed = json.loads(capsys.readouterr().out)
    require(printed["planned_row_count"] == 40 and printed["executed_row_count"] == 0,
            "Validate-only executed work or changed grid size")
    monkeypatch.setattr(study, "validate_case", lambda case: None)
    calls = []
    actual = study.run_study("pilot", executor=_executor(calls, flat=True), provenance={"test": True})
    monkeypatch.setattr(study, "run_study", lambda mode: actual)
    output = tmp_path / "pilot.json"
    require(study.main(["--development-only", "--pilot", "--out-json", str(output)]) == 0,
            "Guarded pilot mode failed")
    printed = json.loads(capsys.readouterr().out)
    require(output.is_file() and (tmp_path / "pilot.raw.json").is_file()
            and printed["executed_row_count"] == 8 and printed["raw_evidence_file"] == "pilot.raw.json",
            "Pilot raw evidence was not separate")
    require("cases" not in json.loads(output.read_text(encoding="utf-8")),
            "Raw physical cases leaked into summary output")
    inside = study.ROOT / "not-allowed-work-delay.json"
    require(study.main(["--development-only", "--pilot", "--out-json", str(inside)]) == 2,
            "CLI allowed an in-checkout output")
    capsys.readouterr()
