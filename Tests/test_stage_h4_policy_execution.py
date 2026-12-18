"""C2 execution/mechanism separation and adversarial three-arm evidence controls."""
from __future__ import annotations

import copy
import json
from math import isclose, isfinite

import pytest

import tools.check_stage_h4_policy_execution as execution
from tools.check_stage_h4_policy_execution import (
    ARMS,
    EvidenceError,
    compare_policy_cases,
    run_development_case,
    summary,
)


def require(condition: bool, message: str) -> None:
    """Keep checks active under optimized Python."""
    if not condition:
        raise AssertionError(message)


@pytest.fixture(scope="module")
def development_report():
    return run_development_case()


def _first_aliases(case):
    return (
        case["preselection"]["first_decision"],
        case["trace"]["first_decision"],
        case["trace"]["decision_epochs"][0],
    )


def test_real_small_run_separates_execution_delta_from_intended_mechanism(
    development_report,
) -> None:
    comparison = development_report["comparison"]
    require(comparison["evidence_valid"] is True, "Valid two-arm evidence was rejected")
    require(comparison["status"] == "inconclusive", comparison["reason"])
    require(comparison["identifiable"] is False, "Join waiting falsely identified the mechanism")
    require(comparison["execution_identification"]["identifiable"] is True,
            "The actual H7/UOK executed set delta was not identified")
    require(comparison["intended_mechanism"]["identifiable"] is False
            and comparison["intended_mechanism"]["causal_outcome_claim"] is False,
            "Execution identification was conflated with mechanism or outcome causality")
    for gate in (
        "ab_raw_energy_and_receipts", "complete_bounded_traces",
        "matched_exogenous_and_first_tick_physical_domain",
        "per_policy_score_to_action_and_receipt_chains", "execution_difference",
        "execution_identified", "score_attribution", "downstream_starvation_observable",
    ):
        require(comparison["gates"][gate] is True, f"Required evidence gate failed: {gate}")
    require(comparison["gates"]["direct_same_resource_competing_alternatives"] is False
            and comparison["gates"]["objective_short_vs_starvation_evidence"] is False
            and comparison["gates"]["intended_mechanism_identified"] is False,
            "A cardinality-only delta falsely passed the direct mechanism gates")
    require(comparison["common_committed_pairs"] == [[0, 0], [1, 2], [3, 3]],
            "The order-independent common committed set changed")
    divergence = comparison["first_execution_divergence"]
    require(divergence["left_only_pairs"] == [[2, 4]],
            "H7's additional executed V1 pair changed")
    require(divergence["right_only_pairs"] == []
            and divergence["right_only_unavailable_reason"],
            "UOK's lack of an opposing pair lacks an explicit null reason")
    attribution = comparison["score_attribution_evidence"]
    require(attribution["observed"] is True, "Execution was incorrectly conflated with score attribution")
    require(isclose(attribution["uok_search_advantage"], 267.49592270120957, abs_tol=1e-6),
            "The actual first UOK score delta was not retained")
    require(attribution["exact_h7_incumbent_pairs"]
            == attribution["h7_selected_pairs"]
            == [[2, 4], [1, 2], [3, 3], [0, 0]],
            "UOK did not consume the exact separately executed H7 incumbent")
    require(attribution["uok_selected_pairs"] == [[1, 2], [3, 3], [0, 0]]
            and attribution["h7_first_committed_pairs"][-1] == [0, 0]
            and attribution["receipt_chain"],
            "The selected-pair-to-executed-receipt chain is incomplete")
    context = comparison["candidate_context"]
    require(context["shortest_actual_proposed_candidate"]["leg_key"] == "W00000/V1:outbound",
            "The actual short transport candidate is absent")
    require(context["shortest_committed_by"] == ["h7_m0_bnb"],
            "Only H7 committed the short valve candidate after Hall v2 fix")
    require(context["divergent_candidate"]["leg_key"] == "W00000/V1:outbound"
            and context["divergent_candidate"]["remaining_sibling_leg_keys"] == [],
            "The divergent valve need context changed")
    require(context["direct_same_resource_competing_alternatives"] == []
            and context["direct_same_resource_competing_alternatives_unavailable_reason"],
            "The extra independent B1 commit was mislabeled as a same-resource alternative")
    require(context["last_kit_candidates"] == [{
        "job_id": 4, "leg_key": "W00000/V1:outbound", "remaining_sibling_leg_keys": [],
    }], "The last-kit candidate context is absent")
    json.dumps(development_report, sort_keys=True, allow_nan=False)
    json.dumps(summary(development_report), sort_keys=True, allow_nan=False)


def test_genuine_strong_control_and_all_first_tick_domains(development_report) -> None:
    require(tuple(development_report["arms"]) == ARMS, "The three actual policy arms are incomplete")
    alignment = development_report["first_tick_alignment"]
    expected = {
        "strong_decoupled": [[2, 4], [1, 2], [3, 3], [0, 0]],
        "h7_m0_bnb": [[2, 4], [1, 2], [3, 3], [0, 0]],
        "uok_rh": [[1, 2], [3, 3], [0, 0]],
    }
    require(alignment["physical_domain_equal"] is True
            and len(alignment["prepolicy_pairs"]) == 12
            and alignment["executed_actions"] == expected
            and alignment["acceptance_and_receipt_checks_passed"] == dict.fromkeys(ARMS, True),
            "The aligned physical frontier or actual first-tick actions changed")
    strong = development_report["arms"]["strong_decoupled"]
    h7 = development_report["arms"]["h7_m0_bnb"]
    uok = development_report["arms"]["uok_rh"]
    strong_first = strong["preselection"]["first_decision"]
    require(strong_first["engine_coord_mode"] == "off"
            and strong_first["score_terms"]["decoupled_route_scorer"] == "BMFFJDispatcher"
            and strong_first["score_terms"]["decoupled_dispatcher"] == "DETA",
            "Strong control did not use its actual existing scorer/dispatcher")
    require(strong_first["score_terms"]["policy_score_sha256"]
            != h7["preselection"]["first_decision"]["score_terms"]["policy_score_sha256"],
            "The strong control is not exercising a distinct policy-internal scorer")
    require(strong["preselection"]["solver_budgets"]["h7"] is None
            and strong["preselection"]["solver_budgets"]["h7_unavailable_reason"],
            "Strong control fabricated an H7 budget")
    require(h7["preselection"]["solver_budgets"]["h7"]
            == uok["preselection"]["solver_budgets"]["h7"],
            "UOK did not retain the deterministic H7 warm-start budget")
    require(uok["preselection"]["solver_budgets"]["uok"]["deterministic_budget"] is True
            and uok["preselection"]["solver_budgets"]["uok"]["wall_clock_budget_active"] is False,
            "UOK's additional deterministic search budget is not explicit")
    control = development_report["pairwise_comparisons"]["strong_decoupled__h7_m0_bnb"]
    require(control["execution_identification"]["identifiable"] is False
            and control["common_committed_pair_count"] == 4
            and control["status"] == "inconclusive",
            "Genuine strong/H7 same-execution control falsely diverged")
    strong_uok = development_report["pairwise_comparisons"]["strong_decoupled__uok_rh"]
    require(strong_uok["execution_identification"]["identifiable"] is True
            and strong_uok["gates"]["score_attribution"] is False
            and strong_uok["status"] == "inconclusive",
            "Strong/UOK execution evidence was confused with an H7-incumbent attribution")


def test_all_issued_agents_receipts_raw_energy_and_production_are_observable(
    development_report,
) -> None:
    for policy in ARMS:
        case = development_report["arms"][policy]
        counters = case["trace"]["counters"]
        require(counters["committed_pairs"] == 18, f"{policy} dropped an issued pair")
        require(counters["pickup_receipts"] == counters["delivery_receipts"] == 18,
                f"{policy} has incomplete real receipts")
        require(case["trace"]["decision_traces_omitted"] == 0
                and case["trace"]["receipt_traces_omitted"] == 0,
                f"{policy} silently truncated evidence")
        require(len(case["assigned_events"]) == 18 and len(case["trace"]["receipts"]) == 36,
                f"{policy} raw event/receipt rows are incomplete")
        require(case["physical"]["battery_acceptance"]["accepted"] is True,
                f"{policy} failed raw R3 acceptance")
        for row in case["physical"]["raw_energy_audit"]["per_agent"].values():
            require(isfinite(row["minimum_raw_energy_kwh"]), f"{policy} raw minimum is not finite")
            require(row["minimum_raw_energy_kwh"] >= row["reserve_energy_kwh"],
                    f"{policy} raw energy crossed reserve")
        first = case["preselection"]["first_decision"]
        proposed = {(row["agent_id"], row["job_id"]): row for row in first["proposed_pairs"]}
        for raw_pair in first["committed_pairs"]:
            pair = tuple(raw_pair)
            require(pair in proposed, f"{policy} committed an unselected pair")
            for milestone in ("picked", "delivered"):
                receipt = next(row for row in case["trace"]["receipts"]
                               if (row["agent_id"], row["job_id"], row["milestone"])
                               == (*pair, milestone))
                require(receipt["leg_key"] == proposed[pair]["leg_key"]
                        and receipt["part_ids"] == proposed[pair]["part_ids"]
                        and receipt["wagon_id"] == proposed[pair]["wagon_id"],
                        f"{policy} selected pair {pair} lost its physical receipt identity")
        terminal = case["terminal_join"]
        starvation = terminal["starvation"]
        require(starvation["observed"] is True and starvation["duration_s"] > 0,
                f"{policy} lacks an actual terminal starvation interval")
        require(starvation["outstanding_final_return_count"] == 1
                and starvation["missing_part_ids"]
                and starvation["assembly_queue_tokens_at_start"] == []
                and starvation["assembly_active_tokens_at_start"] == [],
                f"{policy} starvation was inferred without an exact idle/missing-leg cause")
        require(starvation["end_s"] == terminal["last_part_arrival_s"]
                == terminal["assembly_start_s"], f"{policy} last arrival/start evidence drifted")
        require(terminal["completed_s"] > terminal["assembly_start_s"],
                f"{policy} completion is not observable after assembly start")
        require(all(value == 0 for value in terminal["end_backlog"].values()),
                f"{policy} closed with unexplained backlog")
    differences = development_report["comparison"]["production_differences"]["right_minus_left"]
    require(differences["last_part_arrival_s"] == -1072.0
            and differences["assembly_start_s"] == -1072.0
            and differences["completed_s"] == -1072.0,
            "Observed downstream first-case differences changed")
    require("not outcome causality" in " ".join(development_report["comparison"]["proof_gaps"]),
            "Observed production differences acquired a causal interpretation")


def test_identical_action_control_is_inconclusive(development_report) -> None:
    same = copy.deepcopy(development_report["arms"]["h7_m0_bnb"])
    comparison = compare_policy_cases(same, copy.deepcopy(same))
    require(comparison["status"] == "inconclusive", "Identical actions were falsely identified")
    require(comparison["identifiable"] is False, "Identical-action control passed C2")
    require(comparison["gates"]["execution_difference"] is False
            and comparison["gates"]["execution_identified"] is False
            and comparison["gates"]["score_attribution"] is False,
            "Identical-action control invented execution or score attribution")
    require(comparison["first_execution_divergence"] is None
            and "order-only differences are ignored"
            in comparison["first_execution_divergence_unavailable_reason"],
            "Identical control lacks its null reason")


def test_order_only_simultaneous_commit_permutation_is_not_divergence(development_report) -> None:
    left = development_report["arms"]["strong_decoupled"]
    right = copy.deepcopy(development_report["arms"]["h7_m0_bnb"])
    for first in _first_aliases(right):
        first["committed_pairs"] = list(reversed(first["committed_pairs"]))
    indices = [index for index, row in enumerate(right["assigned_events"])
               if row["time_s"] == 20.0]
    rows = [right["assigned_events"][index] for index in indices]
    for index, row in zip(indices, reversed(rows), strict=True):
        right["assigned_events"][index] = row
    require(left["preselection"]["first_decision"]["committed_pairs"]
            != right["preselection"]["first_decision"]["committed_pairs"],
            "Order-only control did not create a permutation")
    comparison = compare_policy_cases(left, right)
    require(comparison["evidence_valid"] is True
            and comparison["gates"]["execution_difference"] is False
            and comparison["execution_identification"]["identifiable"] is False
            and comparison["first_execution_divergence"] is None
            and comparison["common_committed_pair_count"] == 4,
            "Serialization order alone created false execution divergence")


def _corrupt(case, kind: str) -> None:
    if kind == "raw_reserve":
        row = case["physical"]["raw_energy_audit"]["per_agent"]["0"]
        row["minimum_raw_energy_kwh"] = row["reserve_energy_kwh"] - 1.0
    elif kind == "receipt_agent":
        case["trace"]["receipts"][0]["agent_id"] = 99
    elif kind == "candidate":
        first = case["preselection"]["first_decision"]
        first["prepolicy_pairs"].remove([0, 0])
    elif kind == "dropped_receipt":
        case["trace"]["receipts"].pop()
    elif kind == "nonfinite":
        case["physical"]["raw_energy_audit"]["per_agent"]["0"]["minimum_raw_soc"] = float("nan")
    elif kind == "uok_incumbent":
        for first in _first_aliases(case):
            first["score_terms"]["uok_h7_incumbent_pairs"][0] = [0, 0]
    elif kind == "selected_receipt_identity":
        case["trace"]["receipts"][0]["leg_key"] = "tampered-leg"
    else:
        raise ValueError(kind)


@pytest.mark.parametrize("kind", [
    "raw_reserve", "receipt_agent", "candidate", "dropped_receipt", "nonfinite",
    "uok_incumbent", "selected_receipt_identity",
])
def test_corrupted_evidence_never_certifies(development_report, kind: str) -> None:
    left = development_report["arms"]["h7_m0_bnb"]
    right = copy.deepcopy(development_report["arms"]["uok_rh"])
    _corrupt(right, kind)
    with pytest.raises(EvidenceError):
        compare_policy_cases(left, right)


def test_strong_policy_internal_score_tamper_never_certifies(development_report) -> None:
    strong = copy.deepcopy(development_report["arms"]["strong_decoupled"])
    for first in _first_aliases(strong):
        first["score_terms"]["decoupled_edge_scores"]["0:0"] += 1.0
    with pytest.raises(EvidenceError):
        compare_policy_cases(strong, development_report["arms"]["h7_m0_bnb"])


def test_missing_physical_starvation_proof_is_not_replaced_by_queue_wait(
    development_report,
) -> None:
    left = development_report["arms"]["h7_m0_bnb"]
    right = copy.deepcopy(development_report["arms"]["uok_rh"])
    starvation = right["terminal_join"]["starvation"]
    for key in (
        "cause", "start_s", "end_s", "duration_s", "missing_leg_key", "missing_part_ids",
        "assembly_queue_tokens_at_start", "assembly_active_tokens_at_start",
        "outstanding_final_return_count",
    ):
        starvation[key] = None
    starvation["observed"] = False
    starvation["unavailable_reason"] = "test-only removed exact terminal-join observation"
    comparison = compare_policy_cases(left, right)
    require(comparison["gates"]["execution_difference"] is True
            and comparison["gates"]["score_attribution"] is True,
            "The control accidentally removed its real execution/score evidence")
    require(comparison["gates"]["downstream_starvation_observable"] is False
            and comparison["identifiable"] is False and comparison["status"] == "inconclusive",
            "Generic execution evidence substituted for missing physical starvation proof")
    differences = comparison["production_differences"]["right_minus_left"]
    require(differences["join_starvation_s"] is None
            and differences["join_starvation_unavailable_reason"],
            "Unavailable starvation difference lacks null plus reason")


def test_cli_valid_inconclusive_is_zero_and_invalid_evidence_is_nonzero(
    development_report, monkeypatch, capsys,
) -> None:
    monkeypatch.setattr(execution, "run_development_case", lambda: development_report)
    require(execution.main(["--summary"]) == 0,
            "Valid but inconclusive evidence was reported as malformed")
    payload = json.loads(capsys.readouterr().out)
    require(payload["evidence_valid"] is True and payload["status"] == "inconclusive"
            and set(payload["arm_summaries"]) == set(ARMS),
            "Readable finite CLI summary omitted its verdict or an arm")
    json.dumps(payload, allow_nan=False)

    def invalid():
        raise EvidenceError("test-only invalid evidence")

    monkeypatch.setattr(execution, "run_development_case", invalid)
    require(execution.main([]) != 0, "Invalid evidence returned a zero CLI status")
    failure = json.loads(capsys.readouterr().out)
    require(failure["status"] == "invalid" and failure["identifiable"] is False
            and failure["reason"] == "test-only invalid evidence",
            "Invalid CLI evidence lacks an explicit finite failure payload")
