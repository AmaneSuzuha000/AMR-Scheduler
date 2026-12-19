"""Independent Stage J alignment counterexamples and CLI failure semantics."""
from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path

import pytest

from amr_sched.stage_j.clocks import ClockWindow, OrderClockInput, summarize_order_clocks
from amr_sched.stage_j.evidence import (
    clock_window_facts,
    deterministic_digest,
    term_registry_evidence,
    write_case,
    write_index,
)
from amr_sched.stage_j.term_registry import TERM_REGISTRY
from amr_sched.unified_runtime.objective_contract import (
    ConstraintCheck,
    GlobalObjectiveEvaluator,
    ObjectiveSnapshot,
    OrderObservation,
    all_pass_checks,
    evaluate_objective_v2,
)
from tools.stage_j.audit_objective_alignment import (
    ROOT,
    audit_case,
    audit_pair,
    audit_term_accounting,
    main,
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def codes(audit) -> set[str]:
    payload = audit.to_dict()
    return {row["code"] for row in payload["findings"]}


def raw_order(
    order_id: str | int, arrival: float = 0.0, start: float | None = 0.0,
    assembly: float | None = 100.0, putaway: float | None = 200.0,
) -> dict:
    return {
        "wagon_id": order_id, "external_arrival_s": arrival,
        "disassembly_start_s": start, "assembly_completed_s": assembly,
        "putaway_receipt_s": putaway,
    }


def make_case(
    records: list[dict] | None = None, *, horizon: float = 1000.0,
    putaway_observed: bool = True, checks: tuple[ConstraintCheck, ...] | None = None,
    external_status: str = "OBSERVED", no_r3: bool = False,
) -> dict:
    records = [raw_order("A")] if records is None else records
    facts = clock_window_facts(records, horizon_s=horizon, putaway_observed=putaway_observed)
    observations = tuple(OrderObservation(
        order_id=row["wagon_id"], released_s=row["external_arrival_s"],
        due_s=row["external_arrival_s"] + 10800.0,
        completed_s=row["assembly_completed_s"], residual_work_s=0.0 if row["assembly_completed_s"] is not None else 10.0,
        admitted_s=row["disassembly_start_s"], shop_entry_s=row["disassembly_start_s"],
    ) for row in records)
    snapshot = ObjectiveSnapshot(
        state_revision=4, sim_time_s=horizon, evaluation_horizon_s=horizon,
        orders=observations, external_cost=3.0, external_cost_status=external_status,
        source="alignment-test", constraint_checks=all_pass_checks() if checks is None else checks,
    )
    v1_result = GlobalObjectiveEvaluator.evaluate(snapshot)
    orders = tuple(OrderClockInput.from_wagon_record(row) for row in records)
    window = ClockWindow(horizon_s=horizon, putaway_observed=putaway_observed)
    v2_result = evaluate_objective_v2(snapshot, orders, window=window, v1_result=v1_result)
    v1 = v1_result.as_record()
    v1.update({"snapshot_source": "alignment-test", "legacy_report": {"wagon_records": deepcopy(records)}})
    v2 = v2_result.as_record()
    closure = facts["closure_end_s"]
    stats = {"window_s": [0.0, closure], "duration_s": closure, "peak_active": 0}
    registry, warnings = term_registry_evidence()
    case = {
        "schema_version": "stage-j.case.v1", "case_id": "synthetic-alignment", "status": "COMPLETED",
        "actuation_enabled": False, "development_only": True, "provenance": {},
        "config": {
            "horizon_s": horizon, "enable_finished_putaway": putaway_observed,
            "actual_r3_attached": not no_r3, "r3_config": None if no_r3 else {"enabled": True},
            "enable_r3_charging": not no_r3,
        },
        "workload": {"wagons": deepcopy(records)}, "objective_v1": v1, "objective_v2": v2,
        "clocks": facts["summary"].as_record(),
        "windows": {
            "horizon_s": horizon, "legacy_observed_end_s": max(
                (row["assembly_completed_s"] or 0.0 for row in records), default=0.0,
            ), "closure_end_s": closure, "legacy_field_modified": False,
        },
        "concurrency": {
            "status": "OBSERVED", "closure": {
                "status": "OBSERVED", "window_s": [0.0, closure],
                "moving_on_corridors": dict(stats), "committed_active_tours": dict(stats),
            }, "legacy": {"window_s": [0.0, 100.0]}, "legacy_reused_for_closure": False,
        },
        "audits": {
            name: {"status": "PASS", "evidence_source": "self-contained-test"}
            for name in ("legs", "bom", "wms", "putaway", "safety")
        },
        "decision_trace": [
            {
                "decision_id": "D0", "parent_decision_id": None, "revision": 0, "source": "test",
                "selected": [[1, 2]], "winner": [[1, 2]], "candidate": [[1, 2]], "incumbent": [],
                "committed": False, "realized": None, "fallback": False, "reason": "ACCEPTED",
                "information_cutoff_s": 0.0, "proposal_id": "P0", "phase": "SELECTED", "metadata": {},
            },
            {
                "decision_id": "D0", "parent_decision_id": None, "revision": 0, "source": "test",
                "selected": [[1, 2]], "winner": [[1, 2]], "candidate": [[1, 2]], "incumbent": [],
                "committed": True, "realized": None, "fallback": False, "reason": "APPLIED",
                "information_cutoff_s": 0.0, "proposal_id": "P0", "phase": "APPLIED",
                "metadata": {"committed_pairs": [[1, 2]], "failed_pairs": []},
            },
        ],
        "term_registry": registry, "warnings": warnings, "scheduling_actions": [],
        "deterministic_digest": "", "wall_elapsed_s": 0.0,
    }
    case["deterministic_digest"] = deterministic_digest(case)
    return case


def seal(case: dict) -> dict:
    case["deterministic_digest"] = deterministic_digest(case)
    return case


def no_r3_checks() -> tuple[ConstraintCheck, ...]:
    return tuple(
        ConstraintCheck(row.name, "UNKNOWN", "declared-no-r3")
        if row.name in {"battery_reserve", "charging_capacity"} else row
        for row in all_pass_checks()
    )


def stage_i_shield_case() -> dict:
    checks = tuple(
        ConstraintCheck(
            row.name, "UNKNOWN",
            "rf_mars_engine: physical shield inactive or MetricShield unavailable",
        ) if row.name == "physical_safety_shield" else row
        for row in no_r3_checks()
    )
    case = make_case(checks=checks, external_status="UNKNOWN", no_r3=True)
    case["objective_v1"]["snapshot_source"] = "stage_j_physical_driver"
    return seal(case)


def fixed_snapshot() -> dict:
    return {
        "schema_version": "stage-j.fixed_snapshot.v1", "case_id": "fixed-three-orders",
        "horizon_s": 86400.0, "process_limit_s": 10800.0, "putaway_observed": True,
        "orders": [
            raw_order("A", 0, 3600, 14400, 14700),
            raw_order("B", 0, 0, 10800, 10900),
            raw_order("C", 0, 80000, None, None),
        ],
        "expected": {
            "fixed_denominator": 3, "N_A": 2, "N_3": 2, "N_S": 1, "N_F": 2,
            "process_3h_rate_fixed": 2 / 3, "process_3h_rate_assembled": 1.0,
            "service_3h_rate_fixed": 1 / 3, "service_3h_rate_assembled": 0.5,
            "completion_rate_fixed": 2 / 3, "closure_end_s": 86400.0,
        },
    }


def test_fixed_counterexample_process_service_denominators_and_closure() -> None:
    result = audit_case(fixed_snapshot())
    payload = result.to_dict()
    actual = payload["recomputed"]
    require(payload["counts"]["error"] == 0, f"fixed counterexample findings: {payload['findings']}")
    require((actual["N_A"], actual["N_3"], actual["N_S"], actual["N_F"]) == (2, 2, 1, 2),
            f"fixed counts wrong: {actual}")
    require(actual["process_3h_rate_fixed"] == pytest.approx(2 / 3), "process fixed denominator wrong")
    require(actual["process_3h_rate_assembled"] == 1.0, "assembly-conditional process rate wrong")
    require(actual["service_3h_rate_fixed"] == pytest.approx(1 / 3), "service fixed denominator wrong")
    require(actual["service_3h_rate_assembled"] == 0.5, "assembly-conditional service rate wrong")
    require(actual["closure_end_s"] == 86400.0 and actual["process_service_3h_delta"] == -1,
            "open order closure or independent process/service delta wrong")
    by_id = {row["order_id"]: row for row in actual["clocks"]["orders"]}
    require((by_id["A"]["P_s"], by_id["A"]["S_s"], by_id["A"]["W_s"], by_id["A"]["F_s"])
            == (10800.0, 14400.0, 3600.0, 14700.0), "A P/S/F/W identity wrong")
    require(by_id["C"]["P_s"] is None and by_id["C"]["S_s"] is None and by_id["C"]["F_s"] is None,
            "unfinished C acquired truncation-leaked durations")


def test_82777_83084_unobserved_putaway_and_empty_denominator() -> None:
    record = raw_order("late", 0, 0, 82777, 83084)
    closed = audit_case({
        "schema_version": "stage-j.fixed_snapshot.v1", "horizon_s": 86400.0,
        "putaway_observed": True, "orders": [record],
        "expected": {"N_A": 1, "N_F": 1, "closure_end_s": 83084.0},
    }).to_dict()
    require(closed["counts"]["error"] == 0 and closed["recomputed"]["closure_end_s"] == 83084.0,
            f"late putaway closure wrong: {closed['findings']}")
    unobserved = audit_case({
        "schema_version": "stage-j.fixed_snapshot.v1", "horizon_s": 86400.0,
        "putaway_observed": False, "orders": [record],
        "expected": {"N_F": None, "putaway_rate_fixed": None, "closure_end_s": 86400.0},
    }).to_dict()
    require(unobserved["counts"]["error"] == 0 and unobserved["recomputed"]["N_F"] is None,
            "unobserved putaway became zero or closed the cohort")
    empty = audit_case({
        "schema_version": "stage-j.fixed_snapshot.v1", "horizon_s": 86400.0,
        "putaway_observed": True, "orders": [],
        "expected": {
            "fixed_denominator": 0, "N_A": 0, "completion_rate_fixed": None,
            "process_3h_rate_assembled": None, "closure_end_s": 0.0,
        },
    }).to_dict()
    require(empty["counts"]["error"] == 0 and empty["recomputed"]["fixed_denominator"] == 0,
            f"empty denominator was not null-safe: {empty['findings']}")


def test_complete_case_and_json_stable_summary() -> None:
    first = audit_case(make_case()).to_dict()
    second = audit_case(make_case()).to_dict()
    require(first["counts"]["error"] == 0, f"valid self-contained case failed: {first['findings']}")
    require(json.dumps(first, sort_keys=True, allow_nan=False) == json.dumps(second, sort_keys=True),
            "audit JSON is not deterministic")
    require(first["summary"]["formal_acceptance"] is False and first["schema_version"] == "stage-j.alignment.v1",
            "audit alignment was confused with formal acceptance")


def test_wrong_clock_and_rank_sign_flip_are_errors() -> None:
    wrong = make_case()
    wrong["clocks"]["N_A"] = 0
    seal(wrong)
    require("CLOCK_MISMATCH" in codes(audit_case(wrong)), "wrong N_A was not independently detected")
    flipped = make_case()
    flipped["objective_v2"]["rank_key"][0] *= -1
    seal(flipped)
    require("RANK_KEY_MISMATCH" in codes(audit_case(flipped)), "rank sign flip was accepted")


def test_unknown_pseudo_pass_and_missing_required_constraint_fail_closed() -> None:
    case = make_case()
    row = next(row for row in case["objective_v1"]["feasibility"]["checks"] if row["name"] == "precedence")
    row.update({"status": "PASS", "evidence_source": "not_captured", "violations": 0})
    seal(case)
    require("UNKNOWN_PROMOTED_TO_PASS" in codes(audit_case(case)), "not_captured PASS was accepted")
    missing = make_case()
    missing["objective_v1"]["feasibility"]["checks"] = [
        row for row in missing["objective_v1"]["feasibility"]["checks"] if row["name"] != "capability"
    ]
    seal(missing)
    require("REQUIRED_CONSTRAINT_MISSING" in codes(audit_case(missing)), "missing required constraint disappeared")


def test_fail_required_na_and_optional_na_basis_formal_acceptance() -> None:
    failed_checks = tuple(
        ConstraintCheck(row.name, "FAIL", "test-failure", 1)
        if row.name == "precedence" else row for row in all_pass_checks()
    )
    failed = make_case(checks=failed_checks)
    require(audit_case(failed).to_dict()["counts"]["error"] == 0, "valid FAIL propagation was rejected")
    failed["objective_v2"]["eligible_for_acceptance"] = True
    seal(failed)
    require("FORMAL_ACCEPTANCE_FAIL_OPEN" in codes(audit_case(failed)), "FAIL was formally accepted")
    required_na = tuple(
        ConstraintCheck(row.name, "NA", "test-not-applicable", detail="documented basis")
        if row.name == "inventory_ledger" else row for row in all_pass_checks()
    )
    na_case = make_case(checks=required_na)
    na_case["objective_v2"]["eligible_for_acceptance"] = True
    seal(na_case)
    require("FORMAL_ACCEPTANCE_FAIL_OPEN" in codes(audit_case(na_case)), "required NA was formally accepted")
    unjustified = make_case(checks=all_pass_checks() + (ConstraintCheck("site_plc", "NA", "test"),))
    require("NA_NOT_FORMALLY_ACCEPTABLE" in codes(audit_case(unjustified)), "optional NA lacked a basis but ranked")
    justified = make_case(checks=all_pass_checks() + (
        ConstraintCheck("site_plc", "NA", "test", detail="PLC outside declared model scope"),
    ))
    require(audit_case(justified).to_dict()["counts"]["error"] == 0,
            "justified optional NA was incorrectly treated as required UNKNOWN")


def test_no_r3_scope_is_warning_not_pass_and_strict_does_not_upgrade() -> None:
    case = make_case(checks=no_r3_checks(), external_status="UNKNOWN", no_r3=True)
    result = audit_case(case).to_dict()
    scoped = [row for row in result["findings"] if row["expected_scope"] and row["severity"] == "WARNING"]
    require(result["counts"]["error"] == 0 and len(scoped) == 4,
            f"declared no-r3 scope was not preserved: {result['findings']}")
    require(case["objective_v2"]["objective"]["C_ext"] is None
            and case["objective_v2"]["rank_status"] == "UNAVAILABLE", "no-r3 fixture overclaimed rank/cost")
    require(result["summary"]["status"] != "ALIGNED", "expected scope warnings were disguised as full alignment")


def test_upstream_pass_audits_omitted_from_v1_are_mapping_errors() -> None:
    checks = tuple(
        ConstraintCheck(row.name, "UNKNOWN", "not_captured", detail="No evidence supplied")
        if row.name == "inventory_ledger" else row for row in all_pass_checks()
    )
    case = make_case(checks=checks)
    result = audit_case(case).to_dict()
    require("UPSTREAM_EVIDENCE_MAPPING_GAP" in {row["code"] for row in result["findings"]},
            f"PASS WMS evidence omission was hidden: {result['findings']}")


def test_unobserved_putaway_cannot_have_full_or_diagnostic_rank() -> None:
    case = make_case(putaway_observed=False)
    result = audit_case(case).to_dict()
    require(result["counts"]["error"] == 0, f"valid unobserved case failed: {result['findings']}")
    require(case["objective_v2"]["objective"]["N_F"] is None
            and case["objective_v2"]["rank_key"] is None
            and case["objective_v2"]["diagnostic_rank_key"] is None, "unobserved putaway generated rank")
    forged = deepcopy(case)
    forged["objective_v2"]["diagnostic_rank_key"] = [-1.0, -1.0, 0.0, 0.0, 0.0, 0.0]
    seal(forged)
    require("DIAGNOSTIC_WITHOUT_PUTAWAY" in codes(audit_case(forged)), "forged diagnostic rank survived censoring")


def test_term_registry_service_hall_units_and_duplicate_global_accounting() -> None:
    canonical = audit_term_accounting(TERM_REGISTRY, ()).to_dict()
    require(canonical["terms_checked"] == 8 and canonical["counts"]["error"] == 0,
            f"canonical registry rejected: {canonical['findings']}")
    changed = asdict(TERM_REGISTRY["e_3h"])
    changed["clock_basis"] = "PROCESS: disassembly to assembly"
    terms = {key: asdict(value) for key, value in TERM_REGISTRY.items()}
    terms["e_3h"] = changed
    require("UOK_SERVICE_CLOCK_UNDECLARED" in codes(audit_term_accounting(terms, ())),
            "UOK service clock was confused with process clock")
    entries = [
        {"term_id": "tardiness", "target_component": "tardiness", "overlap_group": "order_completion_delay"},
        {"term_id": "integrated", "target_component": "tardiness", "overlap_group": "order_completion_delay"},
    ]
    duplicate = audit_term_accounting(TERM_REGISTRY, entries).to_dict()
    require(duplicate["counts"]["error"] >= 2
            and "DUPLICATE_GLOBAL_ACCOUNTING" in {row["code"] for row in duplicate["findings"]},
            "duplicate target/group accounting was not rejected")


def test_trace_selection_commit_realization_and_pollution() -> None:
    valid = make_case()
    require("TRACE_ATTRIBUTION_COVERAGE" in codes(audit_case(valid)), "trace coverage was not reported")
    polluted = make_case()
    polluted["decision_trace"][0]["committed"] = True
    seal(polluted)
    result = codes(audit_case(polluted))
    require("LOCAL_WINNER_PROMOTED_TO_COMMIT" in result and "COMMIT_OUTCOME_UNVERIFIABLE" not in result,
            f"selected winner was promoted to commit without detection: {result}")
    realized = make_case()
    realized["decision_trace"][0]["realized"] = {"orders": 1}
    seal(realized)
    require("REALIZED_WITHOUT_COMMIT" in codes(audit_case(realized)), "realized evidence preceded commit")


def test_digest_detects_trace_or_evidence_contamination() -> None:
    case = make_case()
    case["decision_trace"][0]["winner"] = [[99, 99]]
    require("EVIDENCE_DIGEST_MISMATCH" in codes(audit_case(case)), "edited trace did not invalidate digest")


def comparison_context() -> dict:
    return {
        "state_id": "same-state", "state_revision": 4, "information_cutoff_s": 100.0,
        "budget": {"max_evals": 8, "seed": 3}, "candidate_set": ["left", "right"],
        "prospective_complete": True,
    }


def test_pair_not_identifiable_for_realized_cross_case_results() -> None:
    pair = audit_pair(make_case(), make_case()).to_dict()
    require(pair["status"] == "NOT_IDENTIFIABLE" and pair["outcome"] == "NOT_IDENTIFIABLE",
            "cross-case realized results were treated as online counterfactual ranking")
    require(any(reason.startswith("CONTEXT_MISMATCH_OR_MISSING") for reason in pair["reasons"]),
            "missing same-state/information/budget/candidate context was not explicit")


def test_pair_full_context_raw_lexicographic_equality() -> None:
    left, right = make_case(), make_case()
    left["case_id"], right["case_id"] = "left", "right"
    left["comparison_context"] = comparison_context()
    right["comparison_context"] = comparison_context()
    pair = audit_pair(left, right).to_dict()
    require(pair["status"] == "COMPARABLE" and pair["outcome"] == "EQUAL",
            f"valid prospective comparison rejected: {pair}")
    right["comparison_context"]["budget"] = {"max_evals": 9, "seed": 3}
    require(audit_pair(left, right).status == "NOT_IDENTIFIABLE", "different budgets were compared")


def test_cli_directory_index_compare_and_external_report(tmp_path: Path) -> None:
    case = make_case()
    write_case(tmp_path / "evidence", case)
    write_index(tmp_path / "evidence", {"schema_version": "stage-j.index.v1", "cases": [
        {"case_id": case["case_id"], "path": "cases/synthetic-alignment.json"},
    ]})
    comparison = make_case()
    comparison["case_id"] = "comparison"
    comparison["comparison_context"] = comparison_context()
    left = deepcopy(comparison)
    left["case_id"] = case["case_id"]
    seal(comparison)
    seal(left)
    write_case(tmp_path / "compare", comparison)
    # The primary case receives the same prospective context only for this CLI comparison.
    primary_path = tmp_path / "evidence/cases/synthetic-alignment.json"
    primary_path.write_text(json.dumps(left, allow_nan=False), encoding="utf-8")
    out = tmp_path / "audit"
    code = main(["--input", str(tmp_path / "evidence"), "--out-dir", str(out),
                 "--compare", str(tmp_path / "compare/cases/comparison.json")])
    require(code == 0, f"valid directory/compare CLI failed: {code}")
    report = json.loads((out / "alignment_audit.json").read_text(encoding="utf-8"))
    require(report["counts"]["cases"] == 1 and report["comparison"]["status"] == "COMPARABLE",
            f"directory or comparison missing: {report}")
    require((out / "pair_audit.json").is_file(), "pair report was not persisted")


def test_cli_strict_unexpected_gap_upgrades_but_scope_limits_remain(tmp_path: Path) -> None:
    checks = tuple(
        ConstraintCheck(row.name, "UNKNOWN", "shield-not-captured")
        if row.name == "physical_safety_shield" else row for row in no_r3_checks()
    )
    case = make_case(checks=checks, external_status="UNKNOWN", no_r3=True)
    source = tmp_path / "case.json"
    source.write_text(json.dumps(case, allow_nan=False), encoding="utf-8")
    normal = main(["--input", str(source), "--out-dir", str(tmp_path / "normal")])
    strict = main(["--input", str(source), "--out-dir", str(tmp_path / "strict"), "--strict"])
    require(normal == 0 and strict == 1, f"strict semantics wrong: normal={normal}, strict={strict}")
    report = json.loads((tmp_path / "strict/alignment_audit.json").read_text(encoding="utf-8"))
    findings = report["findings"]
    upgraded = [row for row in findings if row["upgraded"]]
    require(any(row["code"] == "REQUIRED_EVIDENCE_UNAVAILABLE" for row in upgraded),
            "unexpected non-r3 evidence gap was not upgraded")
    require(all(row["original_severity"] == "WARNING" for row in upgraded), "original severity was lost")
    require(any(row["code"] == "EXPECTED_NO_R3_EXTERNAL_COST_UNKNOWN"
                and row["severity"] == "WARNING" and not row["upgraded"] for row in findings),
            "declared no-r3 scope was incorrectly upgraded")


def test_cli_strict_known_stage_i_shield_scope_remains_warning(tmp_path: Path) -> None:
    case = stage_i_shield_case()
    source = tmp_path / "stage-i-shield.json"
    source.write_text(json.dumps(case, allow_nan=False), encoding="utf-8")
    strict = main(["--input", str(source), "--out-dir", str(tmp_path / "strict"), "--strict"])
    report = json.loads((tmp_path / "strict/alignment_audit.json").read_text(encoding="utf-8"))
    scoped = [
        row for row in report["findings"]
        if row["code"] == "KNOWN_STAGE_I_SHIELD_SCOPE_LIMITATION"
    ]
    require(strict == 0 and report["exit_code"] == 0 and report["counts"]["error"] == 0,
            f"declared Stage I shield scope failed strict audit: {report['findings']}")
    require(len(scoped) == 1 and scoped[0]["severity"] == "WARNING"
            and scoped[0]["expected_scope"] is True and scoped[0]["upgraded"] is False,
            f"Stage I shield scope was not preserved as an expected warning: {scoped}")
    require(report["summary"]["expected_scope_warnings"] >= 1
            and report["summary"]["formal_acceptance"] is False,
            "expected-scope accounting or formal acceptance boundary was lost")
    case_report = report["cases"][0]
    constraint_check = next(
        row for row in case_report["checks"] if row["name"] == "constraint_four_state_and_acceptance"
    )
    rank_check = next(
        row for row in case_report["checks"] if row["name"] == "v1_v2_objective_and_lexicographic_rank"
    )
    require(constraint_check["actual"]["aggregate"] == "UNKNOWN"
            and constraint_check["actual"]["evaluation_scope"] == "SCOPED_DIAGNOSTIC"
            and rank_check["actual"]["rank_status"] == "UNAVAILABLE",
            "UNKNOWN shield was disguised as PASS, FULL scope, or available rank")
    require(case["objective_v1"]["constraint_status"] == "UNKNOWN"
            and case["objective_v2"]["rank_key"] is None
            and case["objective_v2"]["eligible_for_acceptance"] is False,
            "Stage I shield fixture acquired PASS/rank/formal acceptance semantics")


@pytest.mark.parametrize("mutation", [
    "evidence_source", "safety_status", "snapshot_source", "missing_safety", "missing_snapshot_source",
])
def test_cli_strict_unexpected_stage_i_shield_gaps_still_upgrade(
    tmp_path: Path, mutation: str,
) -> None:
    case = stage_i_shield_case()
    if mutation == "evidence_source":
        shield = next(
            row for row in case["objective_v1"]["feasibility"]["checks"]
            if row["name"] == "physical_safety_shield"
        )
        shield["evidence_source"] = "shield-not-captured"
    elif mutation == "safety_status":
        case["audits"]["safety"]["status"] = "UNKNOWN"
    elif mutation == "snapshot_source":
        case["objective_v1"]["snapshot_source"] = "alignment-test"
    elif mutation == "missing_safety":
        case["audits"].pop("safety")
    else:
        case["objective_v1"].pop("snapshot_source")
    seal(case)
    source = tmp_path / f"{mutation}.json"
    source.write_text(json.dumps(case, allow_nan=False), encoding="utf-8")
    strict = main(["--input", str(source), "--out-dir", str(tmp_path / "strict"), "--strict"])
    report = json.loads((tmp_path / "strict/alignment_audit.json").read_text(encoding="utf-8"))
    upgraded = [
        row for row in report["findings"]
        if row["code"] == "REQUIRED_EVIDENCE_UNAVAILABLE"
        and row["path"].endswith(".physical_safety_shield")
    ]
    require(strict == 1 and report["exit_code"] == 1 and report["counts"]["error"] >= 1,
            f"unexpected shield gap {mutation} did not fail strict mode")
    require(len(upgraded) == 1 and upgraded[0]["severity"] == "ERROR"
            and upgraded[0]["original_severity"] == "WARNING" and upgraded[0]["upgraded"] is True,
            f"unexpected shield gap {mutation} was not upgraded: {upgraded}")
    require("KNOWN_STAGE_I_SHIELD_SCOPE_LIMITATION" not in {row["code"] for row in report["findings"]},
            f"unexpected shield gap {mutation} was misclassified as declared scope")


def test_cli_rejects_unknown_schema_nonfinite_json_and_repository_output(tmp_path: Path) -> None:
    unknown = tmp_path / "unknown.json"
    unknown.write_text(json.dumps({"schema_version": "stage-j.unknown.v9"}), encoding="utf-8")
    code = main(["--input", str(unknown), "--out-dir", str(tmp_path / "unknown-out")])
    require(code == 2, "unknown schema did not return nonzero")
    failure = json.loads((tmp_path / "unknown-out/alignment_audit.json").read_text(encoding="utf-8"))
    require(failure["summary"]["status"] == "INPUT_REJECTED" and failure["exit_code"] == 2,
            "unknown schema lacked structured failure report")
    nonfinite = tmp_path / "nan.json"
    nonfinite.write_text('{"schema_version":"stage-j.fixed_snapshot.v1","horizon_s":NaN}', encoding="utf-8")
    require(main(["--input", str(nonfinite), "--out-dir", str(tmp_path / "nan-out")]) == 2,
            "NaN JSON was accepted")
    nested = ROOT / "stage-j-e-invalid-audit-output"
    require(not nested.exists(), "invalid repository output path already exists")
    require(main(["--input", str(unknown), "--out-dir", str(nested)]) == 2 and not nested.exists(),
            "repository out-dir was accepted or created")


def test_unknown_schema_pure_audit_and_bad_index_are_fail_closed(tmp_path: Path) -> None:
    result = audit_case({"schema_version": "unknown", "case_id": "bad"}).to_dict()
    require(result["counts"]["error"] == 1 and "UNKNOWN_SCHEMA" in {row["code"] for row in result["findings"]},
            "pure unknown schema was not rejected")
    directory = tmp_path / "bad-index"
    directory.mkdir()
    (directory / "index.json").write_text(json.dumps({
        "schema_version": "stage-j.index.v1", "cases": [{"path": "../escape.json"}],
    }), encoding="utf-8")
    require(main(["--input", str(directory), "--out-dir", str(tmp_path / "bad-index-out")]) == 2,
            "index path escape was accepted")


def test_a_clock_oracle_remains_optimized_mode_safe() -> None:
    orders = (OrderClockInput("A", 0, 0, 100, 200),)
    summary = summarize_order_clocks(orders, ClockWindow(horizon_s=1000, putaway_observed=True))
    require(summary.N_A == 1 and summary.N_F == 1, "A public clock API integration failed")
