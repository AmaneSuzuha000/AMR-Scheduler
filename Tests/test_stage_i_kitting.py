"""Stage-I C3 hand/physical causal controls and fail-closed evidence checks."""
from __future__ import annotations

import copy
import json

import pytest

import tools.check_stage_i_kitting as c3
from amr_sched.algorithms.kitting_counterfactual import (
    HandModel,
    HandModelError,
    Job,
    classify_intervention,
    enumerate_tiny,
    evaluate_schedule,
)


def require(condition: bool, message: str) -> None:
    """Keep every check active under ``python -O``."""
    if not condition:
        raise AssertionError(message)


@pytest.fixture(scope="module")
def hand():
    return c3.run_hand_controls()


@pytest.fixture(scope="module")
def physical():
    return c3.run_physical_controls()


def test_exact_positive_negative_and_reverse_hand_controls(hand) -> None:
    cases = hand["cases"]
    expected = {
        "positive": (2.0, 0.0),
        "negative": (6.0, 6.0),
        "reverse": (0.0, 6.0),
    }
    for name, totals in expected.items():
        case = cases[name]
        require((case["A_then_B"]["total_tardiness_minutes"],
                 case["B_then_A"]["total_tardiness_minutes"]) == totals,
                f"{name} hand totals drifted")
        require(case["intervention"]["kind"] == "swap",
                f"{name} was conflated with replacement or deferral")
    positive_ab = cases["positive"]["A_then_B"]["steps"]
    require(positive_ab[0]["join_minutes"] == 12.0
            and positive_ab[0]["tardiness_minutes"] == 0.0
            and positive_ab[1]["completion_minutes"] == 8.0
            and positive_ab[1]["tardiness_minutes"] == 2.0,
            "The positive sibling-ready mechanism is not the authored arithmetic")
    negative = cases["negative"]
    require([row["tardiness_minutes"] for row in negative["A_then_B"]["steps"]] == [0.0, 6.0]
            and [row["tardiness_minutes"] for row in negative["B_then_A"]["steps"]] == [6.0, 0.0],
            "The negative control does not keep both totals at six")
    require(hand["map_scope"].startswith("abstract hand graph")
            and hand["time_unit"] == "minutes", "Hand and real-map domains were mixed")


def test_equivalent_extra_agent_and_distinct_intervention_taxonomy(hand) -> None:
    control = hand["equivalent_extra_agent_control"]
    schedule = control["schedule"]
    require(control["competition_removed"] and control["equivalent_to_positive_enumerated_min"]
            and schedule["total_tardiness_minutes"] == 0.0,
            "The equivalent extra agent did not remove the positive-case competition")
    require(schedule["vehicles"][0]["order"] == ["A"]
            and schedule["vehicles"][1]["order"] == ["B"]
            and all(row["steps"][0]["ready_start_minutes"] == 0.0
                    for row in schedule["vehicles"]),
            "The extra-agent control did not start both jobs independently at zero")
    distinct = hand["distinct_intervention_controls"]
    require(distinct["deferral"] == {
        "kind": "deferral_only", "deferred_job_id": "B", "before": ["A", "B"], "after": ["A"],
    }, "Deferral-only acquired a replacement or swap meaning")
    require(distinct["replacement"]["kind"] == "equal_count_replacement"
            and distinct["replacement"]["removed_job_id"] == "A"
            and distinct["replacement"]["added_job_id"] == "C",
            "Equal-count replacement was not kept separate")
    require(classify_intervention(("A", "B"), ("A", "B"))["kind"] == "equivalent_same_action",
            "Identical action control is missing")
    with pytest.raises(HandModelError):
        classify_intervention(("A", "B"), ("C", "D"))


def test_continuation_uses_realized_hand_location_and_next_release(hand) -> None:
    case = hand["cases"]["continuation_value"]
    ab, ba = case["A_then_B"], case["B_then_A"]
    require(ab["total_tardiness_minutes"] == 2.0
            and ba["total_tardiness_minutes"] == 0.0,
            "The authored continuation value changed")
    ab_c = next(row for row in ab["steps"] if row["job_id"] == "C")
    ba_c = next(row for row in ba["steps"] if row["job_id"] == "C")
    require(ab_c["release_minutes"] == ba_c["release_minutes"] == 3.0
            and ab_c["ready_start_minutes"] == ba_c["ready_start_minutes"] == 5.0
            and ab_c["from_location"] == "F" and ba_c["from_location"] == "N"
            and ab_c["approach_minutes"] == 4.0 and ba_c["approach_minutes"] == 0.0
            and ab_c["completion_minutes"] == 12.0 and ba_c["completion_minutes"] == 8.0,
            "Future release or legitimate preceding-job vehicle location was ignored")
    require(ab["end_locations"] == ba["end_locations"] == {"V0": "N"},
            "Continuation did not use a coherent terminal vehicle location")


def test_four_simple_heuristics_are_observed_against_tiny_enumeration(hand) -> None:
    for name, case in hand["cases"].items():
        comparison = case["heuristic_and_tiny_enumeration"]
        require(tuple(comparison["heuristics"]) == ("fastest", "edd", "slack", "last_missing"),
                f"{name} omitted a simple heuristic")
        tiny = comparison["tiny_enumeration"]
        require(tiny["evaluated_schedule_count"] == 2
                and len(tiny["schedules"]) == 2
                and "only" in tiny["scope"] and "no heuristic ranking" in comparison["comparison_scope"],
                f"{name} exceeded tiny enumeration or acquired a ranking")
    positive = hand["cases"]["positive"]["heuristic_and_tiny_enumeration"]
    values = {name: row["total_tardiness_minutes"] for name, row in positive["heuristics"].items()}
    require(values == {"fastest": 2.0, "edd": 0.0, "slack": 0.0, "last_missing": 0.0}
            and positive["tiny_enumeration"]["enumerated_min_total_tardiness_minutes"] == 0.0,
            "Positive heuristic observations changed")
    continuation = hand["cases"]["continuation_value"]["heuristic_and_tiny_enumeration"]
    require(continuation["heuristics"]["fastest"]["total_tardiness_minutes"] == 2.0
            and continuation["tiny_enumeration"]["enumerated_min_orders"] == [["B", "A"]],
            "Continuation was not included in heuristic/tiny evaluation")


def test_invalid_hand_schedules_and_oversized_enumeration_are_refused() -> None:
    model = HandModel(jobs=(Job("A", 2, 12), Job("B", 6, 6)),
                      roads=())
    with pytest.raises(HandModelError, match="exactly once"):
        evaluate_schedule(model, {"V0": ("A",)})
    with pytest.raises(HandModelError, match="Tiny enumeration"):
        enumerate_tiny(HandModel(jobs=tuple(Job(str(index), 1, 10) for index in range(5))))
    misplaced = HandModel(jobs=(Job("A", 1, 2, origin="missing"),))
    with pytest.raises(HandModelError, match="No authored road"):
        evaluate_schedule(misplaced, {"V0": ("A",)})


def test_group_level_t9579_negative_control_is_not_a_wagon_last(physical) -> None:
    negative = physical["group_level_negative_control"]
    short, long = negative["arms"]["short"], negative["arms"]["long"]
    require(short["setup_id"] == long["setup_id"] == c3.GROUP_SETUP
            and short["preaction"] == long["preaction"]
            and short["preaction"]["epoch_id"] == 12
            and short["preaction"]["now_s"] == 9579.0
            and short["preaction"]["fleet_agent_count"] == 1
            and short["preaction"]["dispatchable_agent_ids"] == [0],
            "The preserved one-agent t=9579 pre-action state changed")
    target = short["target"]
    require(target == long["target"]
            and target["short"]["leg_key"] == "W00001/C1:return"
            and target["long"]["leg_key"] == "W00000/V1:return"
            and not target["short"]["group_last_of_kind"]
            and target["long"]["group_last_of_kind"]
            and not target["short"]["terminal_last"] and not target["long"]["terminal_last"]
            and target["short"]["terminal_outstanding_count"] == 5
            and target["long"]["terminal_outstanding_count"] == 5
            and target["short"]["tour_duration_s"] == 1092.0
            and target["long"]["tour_duration_s"] == 1100.0,
            "Singleton V1 was again confused with the wagon-wide terminal parent")
    for wid, wagon in short["preaction"]["terminal_facts"]["wagons"].items():
        prefix = f"W{int(wid):05d}"
        require(wagon["outstanding_terminal_leg_keys"] == [
            f"{prefix}/B1:return", f"{prefix}/B2:return", f"{prefix}/C1:return",
            f"{prefix}/C2:return", f"{prefix}/V1:return",
        ] and len(wagon["all_assembly_predecessor_leg_keys"]) == 9,
        "The negative control no longer has all five direct and nine total assembly parents")
    comparison = negative["comparison"]
    require(comparison["status"] == "group_level_negative_control_not_wagon_last"
            and comparison["group_level_negative_control"]
            and not comparison["terminal_parent_contrast"]
            and comparison["terminal_assembly_timing_equivalent"]
            and comparison["policy_ranking"] is None,
            "The prior result acquired a positive terminal-last interpretation")
    require(comparison["assembly"]["0"]["left"] == {
        "join_s": 32649.0, "assembly_start_s": 32649.0, "assembly_finished_s": 32669.0,
    } and comparison["assembly"]["1"]["left"] == {
        "join_s": 30393.0, "assembly_start_s": 30393.0, "assembly_finished_s": 30413.0,
    }, "The explicitly negative prior assembly observation changed")


def test_true_terminal_parent_contrast_uses_bom_receipts_and_operation_readiness(physical) -> None:
    terminal = physical["terminal_parent_contrast"]
    require(terminal["status"] == "triggered" and terminal["triggered"]
            and terminal["evidence_valid"], "The pre-authored terminal setup did not trigger")
    short, long = terminal["arms"]["short"], terminal["arms"]["long"]
    require(short["setup_id"] == long["setup_id"] == c3.TERMINAL_SETUP
            and short["exogenous_input"]["workload"]["wagons"][1]["service_s"] == [400, 40, 30, 20]
            and short["preaction"] == long["preaction"]
            and short["preaction"]["epoch_id"] == 32
            and short["preaction"]["now_s"] == 28103.0,
            "The single dependency-authored setup or matched pre-action state drifted")
    pre = short["preaction"]
    facts = pre["terminal_facts"]
    require(facts["wagons"]["0"]["outstanding_terminal_leg_keys"] == ["W00000/B2:return"]
            and facts["wagons"]["1"]["outstanding_terminal_leg_keys"] == [
                "W00001/B1:return", "W00001/B2:return",
            ], "Actual direct terminal outstanding sets do not implement 1 versus >=2")
    require(len(facts["frozen_bom"]) == 36
            and facts["nested_return_role"].startswith("indirect bogie parent")
            and facts["prior_delivered_receipts"]
            and all(row["time_s"] <= pre["now_s"] for row in facts["prior_delivered_receipts"]),
            "Full frozen BOM or actual prior delivered receipts are absent")
    for wagon in facts["wagons"].values():
        require(len(wagon["terminal_parent_leg_keys"]) == 5
                and len(wagon["all_assembly_predecessor_leg_keys"]) == 9
                and wagon["operation_remaining_leg_keys"] == [
                    key for key in wagon["all_assembly_predecessor_leg_keys"]
                    if key not in {row["leg_key"] for row in facts["prior_delivered_receipts"]}
                ] and wagon["readiness_crosschecked"]
                and wagon["operation_is_future_recourse"]
                and wagon["operation_ready_s"] is None,
                "Assembly readiness was not cross-checked against all direct and nested parents")
    target = short["target"]
    require(target == long["target"]
            and target["short"]["leg_key"] == "W00001/B1:return"
            and target["long"]["leg_key"] == "W00000/B2:return"
            and target["short"]["terminal_outstanding_count"] == 2
            and not target["short"]["terminal_last"]
            and target["long"]["terminal_outstanding_count"] == 1
            and target["long"]["terminal_last"]
            and target["short"]["agent_id"] == target["long"]["agent_id"] == 0
            and target["short"]["wagon_id"] != target["long"]["wagon_id"]
            and target["short"]["tour_duration_s"] == 1092.0
            and target["long"]["tour_duration_s"] == 1100.0
            and target["short"]["route_intervals"] and target["long"]["route_intervals"],
            "The true contrast violates identity, scarcity, parent count, or executable tour ordering")
    require(pre["prior_assignment_count"] == len(pre["prior_assigned_events"])
            and all(case["interventions"][0]["request_count"] == 1
                    for case in (short, long)),
            "The two arms do not have matched prior and equal intervention assignment counts")


def test_all_real_receipts_reservations_execution_assembly_and_energy_close(physical) -> None:
    for section in ("group_level_negative_control", "terminal_parent_contrast"):
        for name, case in physical[section]["arms"].items():
            c3.validate_physical_arm(case)
            require(case["physical"]["wagons_completed"] == 2
                    and case["physical"]["verified_agv_legs_count"] == 36
                    and len(case["execution_commits"]) == len(case["assigned_events"]) == 36
                    and len(case["trace"]["receipts"]) == 72
                    and case["physical_receipts"]["valid"]
                    and case["independent_bom_demand"]["valid"],
                    f"{section}/{name} real execution/receipt closure failed")
            now = case["preaction"]["now_s"]
            commit = next(row for row in case["execution_commits"] if row["assigned_s"] == now)
            require(commit["job_id"] == case["interventions"][0]["pair"][1]
                    and commit["precommit_reservation_sha256"]
                    != commit["postcommit_reservation_sha256"]
                    and commit["steps"]
                    and {"picked", "delivered"} <= {row["milestone"] for row in commit["steps"]},
                    f"{section}/{name} lacks its actual target reservation/route chain")
            expected_duration = 1117.0 if name == "short" else 1125.0
            require(commit["committed_tour_duration_s"] == expected_duration
                    and commit["committed_tour_duration_s"]
                    == sum(row["seconds"] for row in commit["steps"])
                    and commit["committed_tour_duration_s"]
                    == case["target"][name]["tour_duration_s"] + 25.0,
                    f"{section}/{name} confused pre-action feasible and committed tour durations")
            prior_count = len(case["preaction"]["prior_assigned_events"])
            require([row["job_id"] for row in case["assigned_events"][:prior_count]]
                    == [row["job_id"] for row in case["preaction"]["prior_assigned_events"]],
                    f"{section}/{name} overwrote prior commitments")
            require(case["battery_acceptance"]["accepted"]
                    and case["raw_energy_audit"]["trace_complete"]
                    and case["raw_energy_audit"]["raw_reserve_breach_count"] == 0,
                    f"{section}/{name} raw-energy acceptance failed")
            assemblies = [row for row in case["operations"] if row["stage"] == "assembly"]
            require(len(assemblies) == 2
                    and all(row["started_s"] is not None for row in assemblies),
                    f"{section}/{name} actual joint/assembly timing is absent")
    json.dumps(physical, sort_keys=True, allow_nan=False)


def test_terminal_contrast_and_equivalent_controls_keep_observation_scope(physical) -> None:
    comparison = physical["terminal_parent_contrast"]["comparison"]
    require(comparison["status"] == "valid_terminal_parent_first_action_contrast"
            and comparison["evidence_valid"] and comparison["controlled_first_action_contrast"]
            and comparison["terminal_parent_contrast"]
            and not comparison["group_level_negative_control"]
            and comparison["matched_exogenous_preaction_and_continuation"]
            and comparison["intervention"]["kind"] == "equal_count_replacement"
            and comparison["assignment_order_changed"],
            "The terminal one-action contrast is invalid or misclassified")
    effects = comparison["timing_vs_path"]
    require(effects["common_job_count"] == 36 and effects["timing_effect_observed"]
            and not comparison["terminal_assembly_timing_equivalent"]
            and comparison["policy_ranking"] is None
            and "no generalization" in comparison["scope"],
            "Terminal effects were erased, overclaimed, or confused with a policy ranking")
    for section in ("group_level_negative_control", "terminal_parent_contrast"):
        same = physical[section]["equivalent_same_action_control"]
        require(same["status"] == "equivalent_same_action"
                and not same["controlled_first_action_contrast"],
                f"{section} equivalent evidence invented an action effect")
    risk = physical["last_kit_risk_scope"]
    require("(wagon, kind, phase)" in risk["definition"]
            and "physical H7" in risk["direct_h7"]
            and "H7 incumbent" in risk["indirect_uok_rh"]
            and "no direct last_kit" in risk["indirect_uok_rh"]
            and "full-DAG UOK objective" in risk["not_implicated"],
            "H7 direct and UOK incumbent-only risk scope was broadened or lost")


def _corrupt_arm(case, kind: str) -> None:
    if kind == "exogenous":
        case["exogenous_input"]["workload"]["wagons"][0]["release_s"] = 1
    elif kind == "commit":
        case["target_epoch"]["committed_pairs"] = []
    elif kind == "receipt":
        case["trace"]["receipts"].pop()
    elif kind == "reservation":
        now = case["preaction"]["now_s"]
        commit = next(row for row in case["execution_commits"] if row["assigned_s"] == now)
        commit["precommit_reservation_sha256"] = ""
    elif kind == "energy":
        case["raw_energy_audit"]["raw_reserve_breach_count"] = 1
    elif kind == "history":
        case["preaction"]["prior_assigned_events"][0]["job_id"] += 100
    elif kind == "receipt_validity":
        case["physical_receipts"]["valid"] = False
    elif kind == "backlog":
        case["end_backlog"]["pending_engine_jobs"] = 1
    elif kind == "kind_vs_bom":
        case["target"]["short"]["kind"] = "coupler"
    elif kind == "wagon_vs_bom":
        case["target"]["short"]["wagon_id"] = 0
        case["target"]["long"]["wagon_id"] = 1
    elif kind == "missing_pre_receipt":
        case["preaction"]["terminal_facts"]["prior_delivered_receipts"].pop()
    elif kind == "duplicate_pre_receipt":
        receipts = case["preaction"]["terminal_facts"]["prior_delivered_receipts"]
        receipts.append(copy.deepcopy(receipts[0]))
    elif kind == "future_pre_receipt":
        case["preaction"]["terminal_facts"]["prior_delivered_receipts"][0]["time_s"] += 60000
    elif kind == "missing_bom_leg":
        case["preaction"]["terminal_facts"]["frozen_bom"].pop()
    elif kind == "projected_receipt_mismatch":
        case["preaction"]["terminal_facts"]["projected_deliveries"].pop()
    elif kind == "readiness_mismatch":
        wagon = case["preaction"]["terminal_facts"]["wagons"]["0"]
        wagon["operation_remaining_leg_keys"].pop()
    else:
        raise ValueError(kind)


@pytest.mark.parametrize("kind", (
    "exogenous", "commit", "receipt", "reservation", "energy", "history",
    "receipt_validity", "backlog", "kind_vs_bom", "wagon_vs_bom",
    "missing_pre_receipt", "duplicate_pre_receipt", "future_pre_receipt",
    "missing_bom_leg", "projected_receipt_mismatch", "readiness_mismatch",
))
def test_invalid_physical_evidence_is_refused(physical, kind: str) -> None:
    case = copy.deepcopy(physical["terminal_parent_contrast"]["arms"]["short"])
    _corrupt_arm(case, kind)
    with pytest.raises(c3.EvidenceError):
        c3.validate_physical_arm(case)


def test_comparison_refuses_preaction_or_exogenous_mismatch(physical) -> None:
    left = physical["terminal_parent_contrast"]["arms"]["short"]
    right = copy.deepcopy(physical["terminal_parent_contrast"]["arms"]["long"])
    right["preaction"]["eligible_sha256"] = "0" * 64
    right["target_epoch"]["prepolicy_edge_sha256"] = "0" * 64
    c3.validate_physical_arm(right)
    with pytest.raises(c3.EvidenceError, match="pre-action states differ"):
        c3.compare_physical_arms(left, right)
    exogenous = copy.deepcopy(physical["terminal_parent_contrast"]["arms"]["long"])
    exogenous["exogenous_sha256"] = "0" * 64
    with pytest.raises(c3.EvidenceError):
        c3.compare_physical_arms(left, exogenous)


def test_cli_requires_development_guard_and_preserves_valid_or_invalid_json(monkeypatch, capsys) -> None:
    require(c3.main(["--controls", "all"]) == 2, "CLI omitted its development guard")
    failure = json.loads(capsys.readouterr().out)
    require(not failure["evidence_valid"] and "--development-only" in failure["reason"]
            and not failure["physical_actuation_enabled"], "CLI guard payload is incomplete")
    marker = {"schema_version": c3.SCHEMA_VERSION, "evidence_valid": True, "controls": "all"}
    monkeypatch.setattr(c3, "run_controls", lambda controls: marker)
    require(c3.main(["--controls", "all", "--development-only"]) == 0,
            "Guarded valid CLI failed")
    require(json.loads(capsys.readouterr().out) == marker, "CLI changed its JSON report")

    def invalid(_controls):
        raise c3.EvidenceError("test-only invalid C3 evidence")

    monkeypatch.setattr(c3, "run_controls", invalid)
    require(c3.main(["--controls", "hand", "--development-only"]) == 2,
            "Invalid C3 evidence returned success")
    require(json.loads(capsys.readouterr().out)["reason"] == "test-only invalid C3 evidence",
            "Invalid CLI reason was lost")
