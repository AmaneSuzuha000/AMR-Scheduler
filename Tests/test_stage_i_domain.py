"""Stage-I domain divergence, execution-effect and scarcity evidence controls."""
from __future__ import annotations

import copy

import pytest

from amr_sched.unified_runtime.policy_matrix import (
    EvidenceError,
    _digest,
    build_d2_design,
    compare_cases,
    competition_from_pairs,
    execute_case,
    validate_case,
    verify_replay,
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


@pytest.fixture(scope="module")
def strong():
    return execute_case("simultaneous_scarce_heavy", "strong_decoupled")


@pytest.fixture(scope="module")
def h7():
    return execute_case("simultaneous_scarce_heavy", "h7_m0_bnb")


@pytest.fixture(scope="module")
def uok():
    return execute_case("simultaneous_scarce_heavy", "uok_rh")


def test_earliest_scarce_difference_is_route_execution_not_assignment(strong, h7) -> None:
    comparison = compare_cases(strong, h7)
    require(comparison["status"] == "valid_noncomparable", "execution effect became an action claim")
    require(comparison["first_divergence"] is None, "equal first-epoch committed sets diverged")
    domain = comparison["first_domain_divergence"]
    require(domain["left_epoch_id"] == 2 and domain["left_domain"]["now_s"] == 541.0
            and domain["mismatched_fields"] == ["input_sha256"]
            and domain["left_committed_pairs"] == domain["right_committed_pairs"] == [[3, 4]],
            "the later true-state mismatch or its simultaneous commit changed")
    execution = comparison["first_execution_divergence"]
    require(execution["classification"] == "execution_path_effect_from_route_selection"
            and execution["epoch_id"] == 1 and execution["committed_pair"] == [2, 8]
            and execution["same_committed_pair"] and not execution["assignment_attribution"]
            and execution["identical_prior_commit_count"] == 2,
            "the earliest execution path effect was not localized before the domain mismatch")
    require(execution["precommit_reservation_order_matches"]
            and execution["candidate_pool_matches"]
            and execution["mismatched_fields"] == [
                "route_sha256", "depart_s", "actual_departure_s",
            ], "route choice was confounded with reservations, candidates, or receipt timing")
    left, right = execution["left_commit"], execution["right_commit"]
    require(left["route_selector"] == "BMFFJDispatcher" and left["selected_option"] == "primary"
            and left["route_step_count"] == 52 and left["actual_departure_s"] == 555.0,
            "strong did not retain its actual primary-route selection")
    require(right["route_selector"] == "RollingHorizon" and right["selected_option"] == "alternate"
            and right["route_step_count"] == 104 and right["actual_departure_s"] == 457.0,
            "H7 did not retain its actual alternate-route selection")
    step = execution["first_differing_route_step"]
    require(step["step_index"] == 2
            and "pf_west_south_00__pf_west_south_01" in step["left"]["resource"]
            and "pf_west_south_01__pf_west_south_02" in step["right"]["resource"],
            "the exact first committed-route step difference was lost")
    require([row["job_id"] for row in execution["left_prior_commits"]] == [9, 7]
            and [row["job_id"] for row in execution["right_prior_commits"]] == [9, 7]
            and all(a["route_sha256"] == b["route_sha256"] for a, b in zip(
                execution["left_prior_commits"], execution["right_prior_commits"],
            )), "the two identical earlier commitments are absent")
    require(not comparison["comparison_after_endogenous_divergence"]
            and not comparison["causal_outcome_claim"] and comparison["policy_ranking"] is None,
            "comparison continued after endogenous divergence or acquired a ranking")


def test_first_action_divergence_stops_execution_comparison(strong, uok) -> None:
    comparison = compare_cases(strong, uok)
    require(comparison["status"] == "valid_divergent"
            and comparison["first_divergence"]["epoch_id"] == 1
            and comparison["execution_comparison_cutoff_epoch"] == 1
            and comparison["first_execution_divergence"] is None
            and comparison["first_execution_divergence_unavailable_reason"],
            "a first-action difference allowed later execution evidence into the comparison")
    divergence = comparison["first_divergence"]
    require("left_failed_pairs" in divergence and "right_failed_pairs" in divergence
            and "left_unattempted_pairs" in divergence and "right_unattempted_pairs" in divergence,
            "first-action evidence omitted rejected/failed/unattempted proposal outcomes")


def test_repeat_same_action_and_serialization_controls(strong, h7) -> None:
    repeat = copy.deepcopy(strong)
    repeat["row"]["repeat"] = repeat["event"]["repeat"] = 1
    replay = verify_replay(strong, repeat)
    require(replay["matched"] and replay["decision_hash_match"] and replay["outcome_hash_match"],
            "route/reservation evidence is not deterministic across an exact repeat control")
    same = compare_cases(h7, copy.deepcopy(h7))
    require(same["status"] == "valid_same_action" and same["first_execution_divergence"] is None,
            "identical execution acquired a path/timing divergence")

    reordered = copy.deepcopy(h7)
    first = reordered["event"]["trace"]["decision_epochs"][0]
    count = len(first["committed_pairs"])
    first["committed_pairs"].reverse()
    reordered["event"]["preselection"]["first_decision"]["committed_pairs"].reverse()
    reordered["event"]["trace"]["first_decision"]["committed_pairs"].reverse()
    reordered["event"]["assigned_events"][:count] = reversed(
        reordered["event"]["assigned_events"][:count]
    )
    commits = reordered["event"]["execution_commits"]
    commits[:count] = reversed(commits[:count])
    for index, commit in enumerate(commits[:count]):
        commit["commit_sequence"] = index
    reordered["row"]["decision_sha256"] = _digest(reordered["decision_payload"])
    validate_case(reordered)
    order_only = compare_cases(h7, reordered)
    require(order_only["status"] == "valid_same_action"
            and order_only["first_execution_divergence"] is None,
            "serialization-only permutation became an execution difference")


@pytest.mark.parametrize("kind", (
    "route_step", "reservation_hash", "dropped_execution", "dropped_departure",
    "omitted_decisions",
))
def test_independent_execution_corruptions_fail_closed(h7, kind: str) -> None:
    case = copy.deepcopy(h7)
    if kind == "route_step":
        case["event"]["execution_commits"][2]["steps"][2]["seconds"] += 1
    elif kind == "reservation_hash":
        case["event"]["execution_commits"][2]["precommit_reservation_sha256"] = "0" * 64
    elif kind == "dropped_execution":
        case["event"]["execution_commits"].pop()
    elif kind == "dropped_departure":
        case["event"]["departure_events"].pop()
    else:
        case["event"]["trace"]["decision_traces_omitted"] = 1
    with pytest.raises(EvidenceError):
        validate_case(case)


def test_unexpected_exogenous_mismatch_never_compares(strong, h7) -> None:
    changed = copy.deepcopy(h7)
    changed["event"]["exogenous_input"]["input_tape"]["tape_id"] = "unexpected-exogenous-drift"
    fingerprint = _digest(changed["event"]["exogenous_input"])
    changed["event"]["exogenous_sha256"] = fingerprint
    changed["row"]["exogenous_sha256"] = fingerprint
    changed["decision_payload"]["exogenous_sha256"] = fingerprint
    changed["outcome_payload"]["exogenous_sha256"] = fingerprint
    changed["row"]["decision_sha256"] = _digest(changed["decision_payload"])
    changed["row"]["outcome_sha256"] = _digest(changed["outcome_payload"])
    validate_case(changed)
    with pytest.raises(EvidenceError, match="exogenous inputs differ"):
        compare_cases(strong, changed)


def test_matching_scarcity_and_single_vehicle_attribution_controls(strong) -> None:
    shared_but_feasible = competition_from_pairs([[0, 0], [0, 1], [1, 1]])
    require(not shared_but_feasible["triggered"]
            and not shared_but_feasible["single_carrier_scarcity_detected"],
            "shared compatibility became one-carrier scarcity")
    connected_deficiency = competition_from_pairs([[0, 0], [0, 1], [1, 1], [1, 2]])
    require(connected_deficiency["triggered"]
            and not connected_deficiency["single_carrier_scarcity_detected"],
            "a multi-carrier Hall deficiency was falsely assigned to one vehicle")
    exact = competition_from_pairs([[3, 4], [3, 10], [0, 5]])
    require(exact["single_carrier_scarcity"] == [{
        "agent_id": 3, "candidate_job_ids": [4, 10],
        "evidence": "these jobs have no compatible carrier outside this one-agent component",
    }], "the independent one-carrier control did not isolate agent 3")

    competition = strong["event"]["competition"]
    require(competition["first_decision"]["triggered"]
            and not competition["first_decision"]["single_carrier_scarcity_detected"]
            and competition["first_decision"]["eligible_job_count"] == 10
            and competition["first_decision"]["dispatchable_compatible_agent_count"] == 4,
            "the first fleet-wide scarcity epoch was mislabeled as one-heavy-vehicle evidence")
    first = competition["first_single_carrier_scarcity"]
    require(first["epoch_id"] == 2 and first["single_carrier_scarcity"][0]["agent_id"] == 3
            and first["single_carrier_scarcity"][0]["candidate_job_ids"] == [4, 10]
            and first["maximum_simultaneous_job_assignments"] == 1
            and first["unmatched_job_count"] == 1,
            "the actual shared-heavy epoch was not isolated")
    agent = next(row for row in strong["event"]["vehicle_resources"] if row["agent_id"] == 3)
    require(agent["vehicle_class"] == first["single_carrier_scarcity"][0]["vehicle_class"] == "Light",
            "the first isolated Light carrier was falsely attributed to the authored Heavy")
    heavy = next(row for row in strong["event"]["vehicle_resources"] if row["vehicle_class"] == "Heavy")
    require(heavy["agent_id"] == 0
            and all(row["agent_id"] != 0 for row in first["single_carrier_scarcity"]),
            "the sole Heavy was confused with the first isolated carrier")


def test_d2_remains_validation_only() -> None:
    report, events = build_d2_design()
    require(report["evidence_valid"] and report["planned_row_count"] == 90
            and report["actual_generation_deferred"] and not report["actual_generation_executed"]
            and events["event_count"] == 0 and not events["events"],
            "D2 validation generated actual evidence or drifted from its 90-row design")
