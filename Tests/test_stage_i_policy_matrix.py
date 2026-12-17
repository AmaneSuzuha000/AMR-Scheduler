"""Stage-I multi-wagon policy matrix, adversarial evidence and D2 design gates."""
from __future__ import annotations

import copy
import json

import pytest

import tools.benchmark_h4_policy_matrix as cli
from amr_sched.unified_runtime.policy_matrix import (
    D2_RESOURCES,
    POLICIES,
    EvidenceError,
    build_d2_design,
    compare_cases,
    competition_from_pairs,
    execute_case,
    run_smoke12,
    validate_case,
    validate_d2_actual_row,
    verify_replay,
)


def require(condition: bool, message: str) -> None:
    """Keep checks active under optimized Python."""
    if not condition:
        raise AssertionError(message)


@pytest.fixture(scope="module")
def smoke12():
    return run_smoke12()


@pytest.fixture(scope="module")
def real_case():
    return execute_case("simultaneous_scarce_heavy", "h7_m0_bnb")


@pytest.fixture(scope="module")
def d2():
    return build_d2_design()


def test_actual_smoke12_replay_receipts_r3_kpis_and_arrivals(smoke12) -> None:
    report, events = smoke12
    require(report["status"] == "valid" and report["evidence_valid"], "real smoke12 is invalid")
    require(report["planned_row_count"] == report["executed_row_count"] == 12,
            "smoke12 does not contain 2 cases x 3 policies x 2 repeats")
    require(report["valid_row_count"] == 12 and report["invalid_row_count"] == 0,
            "a real smoke row failed")
    require(report["worker_count"] == 1 and not report["field_acceptance"],
            "single-worker/model-only scope drifted")
    require(events["event_count"] == len(events["events"]) == 12,
            "separate raw event evidence is incomplete")
    by_identity = {(row["case_id"], row["policy"], row["repeat"]): row for row in report["rows"]}
    require(len(by_identity) == 12, "smoke row identities are not unique")
    for row in report["rows"]:
        require(row["status"] == "valid" and row["failure_reason"] is None,
                f"{row['row_id']} was not preserved as valid evidence")
        require(row["physical"]["wagons_inducted"] == row["physical"]["wagons_completed"] == 2,
                f"{row['row_id']} is not an actual two-wagon run")
        require(row["physical"]["expected_legs_count"]
                == row["physical"]["released_legs_count"]
                == row["physical"]["verified_agv_legs_count"] == 36,
                f"{row['row_id']} has incomplete multi-wagon BOM coverage")
        require(row["receipts"]["physical_valid"] and row["receipts"]["independent_bom_valid"],
                f"{row['row_id']} lacks independent valid receipts")
        require(row["raw_r3"]["accepted"] and row["raw_r3"]["trace_complete"]
                and row["raw_r3"]["raw_reserve_breach_count"] == 0,
                f"{row['row_id']} raw R3 was not complete and accepted")
        require(row["trace_counts"]["decision_traces_omitted"]
                == row["trace_counts"]["receipt_traces_omitted"] == 0
                and row["trace_counts"]["receipts"] == 72,
                f"{row['row_id']} omitted decision/receipt evidence")
        require(all(value == 0 for value in row["backlog"].values()),
                f"{row['row_id']} closed with unexplained backlog")
        require(row["elapsed"]["wall_elapsed_s"] >= 0
                and row["elapsed"]["simulated_elapsed_s"] > 0
                and not row["elapsed"]["wall_time_added_to_simulation"],
                f"{row['row_id']} wall/simulated timing bases drifted")
        require(row["delivery_kpis"] is not None,
                f"{row['row_id']} has no executed delivery KPIs")
        strict = row["business_acceptance"]["strict_external_arrival_3h"]
        require(strict["clock_basis"] == "external_arrival_s"
                and not strict["proxy_release_wagon_ids"]
                and not row["business_acceptance"]["field_acceptance"],
                f"{row['row_id']} lost its explicit input-tape arrival view")
        flags = row["effective_flags"]
        require(flags["production_fifo"] and flags["single_part"] and flags["nested_blocks"]
                and not flags["bay_guidance"] and not flags["fault_injection_enabled"]
                and not flags["physical_actuation_enabled"]
                and flags["decision_latency_mode"] == "zero",
                f"{row['row_id']} effective flags drifted")
    require(len(report["replay_checks"]) == 6
            and all(row["matched"] and row["decision_hash_match"] and row["outcome_hash_match"]
                    for row in report["replay_checks"]),
            "an exact repeat changed its deterministic decision/outcome hashes")
    require(len(report["pairwise_comparisons"]) == 6
            and all(row["evidence_valid"] for row in report["pairwise_comparisons"]),
            "a pairwise evidence record is invalid")
    for comparison in report["pairwise_comparisons"]:
        if comparison["status"] == "valid_noncomparable":
            require(not comparison["prepolicy_domain_matches_through_first_divergence"]
                    and comparison["first_domain_divergence"]["mismatched_fields"]
                    and comparison["first_divergence"] is None
                    and comparison["first_divergence_unavailable_reason"],
                    "a real domain divergence was hidden or turned into an action claim")
        else:
            require(comparison["prepolicy_domain_matches_through_first_divergence"],
                    "cross-policy domains were not aligned through first action divergence")
    gates = {row["case_id"]: row for row in report["competition_gates"]}
    require(not gates["spaced_unconstrained"]["expected_triggered"]
            and gates["spaced_unconstrained"]["passed"]
            and gates["spaced_unconstrained"]["observed_triggered_by_six_runs"] == [False] * 6,
            "spaced control acquired actual matching scarcity")
    require(gates["simultaneous_scarce_heavy"]["expected_triggered"]
            and gates["simultaneous_scarce_heavy"]["passed"]
            and gates["simultaneous_scarce_heavy"]["observed_triggered_by_six_runs"] == [True] * 6,
            "scarce compatible-carrier competition did not actually trigger")
    json.dumps(report, sort_keys=True, allow_nan=False)
    json.dumps(events, sort_keys=True, allow_nan=False)


def test_actual_empty_nulls_and_distinct_valid_same_action_outcome(smoke12, real_case) -> None:
    same = compare_cases(real_case, copy.deepcopy(real_case))
    require(same["evidence_valid"] and same["status"] == "valid_same_action"
            and same["outcome"] == "same_action" and same["first_divergence"] is None
            and same["first_divergence_unavailable_reason"],
            "a valid identical-action outcome was confused with invalid or divergent evidence")
    report, _ = smoke12
    outcomes = {row["status"] for row in report["pairwise_comparisons"]}
    require("valid_divergent" in outcomes,
            "actual matrix does not retain a valid divergent outcome")
    for comparison in report["pairwise_comparisons"]:
        divergence = comparison["first_divergence"]
        if divergence is None:
            require(comparison["status"] in {"valid_same_action", "valid_noncomparable"}
                    and comparison["first_divergence_unavailable_reason"],
                    "null action divergence lacks its explicit reason")
        else:
            require(comparison["status"] == "valid_divergent"
                    and divergence["prepolicy_pairs"]
                    and divergence["comparison_domain"],
                    "actual divergence lost its matched domain")


def test_replay_ignores_only_wall_and_system_identity(real_case) -> None:
    second = copy.deepcopy(real_case)
    second["row"]["repeat"] = second["event"]["repeat"] = 1
    second["row"]["elapsed"]["wall_elapsed_s"] = 999_999.0
    second["event"]["system_id"] = "different-host-must-not-enter-deterministic-hashes"
    check = verify_replay(real_case, second)
    require(check["matched"] and check["decision_hash_match"] and check["outcome_hash_match"],
            "wall/system identity contaminated exact replay hashes")


@pytest.mark.parametrize("kind", (
    "prepolicy", "omitted_decision", "omitted_receipt", "raw_reserve",
    "independent_bom", "receipt_identity", "outcome_hash",
))
def test_corrupted_actual_evidence_never_certifies(real_case, kind: str) -> None:
    case = copy.deepcopy(real_case)
    if kind == "prepolicy":
        case["event"]["trace"]["decision_epochs"][0]["prepolicy_pairs"].pop()
    elif kind == "omitted_decision":
        case["event"]["trace"]["decision_traces_omitted"] = 1
    elif kind == "omitted_receipt":
        case["event"]["trace"]["receipt_traces_omitted"] = 1
    elif kind == "raw_reserve":
        raw = case["event"]["physical_report"]["battery_summary"]["h4_energy_audit"]
        agent = next(iter(raw["per_agent"].values()))
        agent["minimum_raw_energy_kwh"] = agent["reserve_energy_kwh"] - 1.0
    elif kind == "independent_bom":
        case["event"]["independent_bom_demand"]["valid"] = False
    elif kind == "receipt_identity":
        case["event"]["trace"]["receipts"][0]["leg_key"] = "tampered-leg"
    else:
        case["row"]["outcome_sha256"] = "0" * 64
    with pytest.raises(EvidenceError):
        validate_case(case)


def test_matching_scarcity_uses_frontier_not_selection() -> None:
    unconstrained = competition_from_pairs([[0, 0], [0, 1], [1, 1]])
    require(not unconstrained["triggered"]
            and unconstrained["maximum_simultaneous_job_assignments"] == 2
            and unconstrained["shared_compatible_carriers"],
            "shared compatibility was mislabeled as scarcity despite a complete matching")
    scarce = competition_from_pairs([[0, 0], [0, 1], [1, 1], [1, 2]])
    require(scarce["triggered"] and scarce["unmatched_job_count"] == 1
            and scarce["maximum_simultaneous_job_assignments"] == 2,
            "actual eligible-frontier scarcity was not detected")
    empty = competition_from_pairs([])
    require(not empty["triggered"] and empty["reason"], "empty frontier lacks a null reason")


def test_d2_exact_90_row_30_triple_15_tape_design(d2) -> None:
    report, events = d2
    require(report["status"] == "validated_design_only" and report["evidence_valid"]
            and report["actual_generation_deferred"]
            and not report["actual_generation_executed"], "D2 escaped design-only scope")
    require(report["planned_row_count"] == len(report["planned_rows"]) == 90
            and report["triple_count"] == len(report["triples"]) == 30
            and report["tape_id_count"] == len(report["tape_ids"]) == 15,
            "D2 cardinalities drifted")
    require(set(report["resource_labels"]) == set(D2_RESOURCES)
            and set(report["workloads"]) == {"nominal", "peak", "disruption"},
            "D2 resource/workload domains drifted")
    require(events["event_count"] == 0 and not events["events"]
            and events["event_evidence_unavailable_reason"],
            "design-only D2 fabricated actual event evidence")
    for tape_id in report["tape_ids"]:
        rows = [row for row in report["planned_rows"] if row["tape_id"] == tape_id]
        require(len(rows) == 6 and {row["resource_label"] for row in rows} == set(D2_RESOURCES)
                and {row["policy"] for row in rows} == set(POLICIES),
                f"{tape_id} is not reused across resources and policies")
        require(all(row["input_tape"] == rows[0]["input_tape"] for row in rows),
                f"{tape_id} changed with resource binding")
    for row in report["planned_rows"]:
        require(row["status"] == "planned_not_executed" and row["execution"] is None
                and row["execution_unavailable_reason"]
                and row["horizon_s"] == 86400 and row["shift_hours"] == 24
                and row["batching_contract"] == "single_part"
                and row["process_topology_mode"] == "nested_blocks"
                and row["production_queue"] == "FIFO",
                "a D2 planned row acquired execution or an unsupported contract")
        with pytest.raises(EvidenceError, match="deferred"):
            validate_d2_actual_row(row)
    flags = report["effective_flags"]
    require(not flags["nonzero_decision_latency_available"]
            and not flags["fault_injection_enabled"] and not flags["physical_actuation_enabled"]
            and "input-tape timing only" in flags["disruption_meaning"],
            "D2 claimed unsupported latency/fault capabilities")
    json.dumps(report, sort_keys=True, allow_nan=False)


def test_d2_refuses_unbound_or_ineffective_actual_rows(d2) -> None:
    report, _ = d2
    unbound = copy.deepcopy(report["planned_rows"][0])
    unbound["resource_label"] = "unbound-resource"
    with pytest.raises(EvidenceError, match="Unbound"):
        validate_d2_actual_row(unbound)
    mismatched = copy.deepcopy(report["planned_rows"][0])
    mismatched["resource_binding"]["fleet_size"] += 1
    with pytest.raises(EvidenceError, match="binding"):
        validate_d2_actual_row(mismatched)
    ineffective = copy.deepcopy(report["planned_rows"][0])
    ineffective["input_tape"]["wagons"] = []
    with pytest.raises(EvidenceError, match="ineffective"):
        validate_d2_actual_row(ineffective)


def test_cli_both_modes_guards_and_separate_event_json(tmp_path, monkeypatch, capsys) -> None:
    require(cli.main(["--suite", "smoke12", "--development-only"]) == 2,
            "smoke12 CLI omitted its replay guard")
    failure = json.loads(capsys.readouterr().out)
    require(not failure["evidence_valid"] and "--verify-replay" in failure["reason"],
            "missing replay guard lacks a machine-readable reason")
    require(cli.main(["--suite", "d2", "--development-only"]) == 2,
            "D2 CLI allowed deferred actual generation")
    failure = json.loads(capsys.readouterr().out)
    require(not failure["evidence_valid"] and "--validate-only" in failure["reason"],
            "D2 actual-generation refusal lacks a machine-readable reason")

    report = {
        "schema_version": "test-smoke", "suite": "smoke12", "evidence_valid": True,
        "status": "valid", "rows": [{"row_id": "summary-only"}],
    }
    events = {"schema_version": "test-events", "events": [{"raw": "separate"}]}
    monkeypatch.setattr(cli, "run_smoke12", lambda **kwargs: (report, events))
    output = tmp_path / "matrix.json"
    require(cli.main([
        "--suite", "smoke12", "--development-only", "--verify-replay",
        "--out-json", str(output),
    ]) == 0, "guarded smoke12 CLI mode failed")
    printed = json.loads(capsys.readouterr().out)
    event_output = tmp_path / "matrix.events.json"
    require(output.is_file() and event_output.is_file()
            and printed["event_evidence_file"] == event_output.name,
            "summary and event evidence were not written separately")
    require(json.loads(output.read_text(encoding="utf-8"))["rows"] == report["rows"]
            and "events" not in json.loads(output.read_text(encoding="utf-8")),
            "raw events leaked into the summary JSON")
    require(json.loads(event_output.read_text(encoding="utf-8")) == events,
            "separate event JSON differs")

    require(cli.main(["--suite", "d2", "--development-only", "--validate-only"]) == 0,
            "D2 validate-only CLI mode failed")
    design = json.loads(capsys.readouterr().out)
    require(design["planned_row_count"] == 90 and design["triple_count"] == 30
            and design["tape_id_count"] == 15 and not design["actual_generation_executed"],
            "D2 CLI did not return its validated 90-row design")
