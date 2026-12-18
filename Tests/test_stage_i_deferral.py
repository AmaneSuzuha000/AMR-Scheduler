"""Scoped development checks for the B1 first-round deferral counterexample."""
from __future__ import annotations

import copy
import json
from math import isclose

import pytest

import tools.check_stage_i_deferral as deferral


def require(condition: bool, message: str) -> None:
    """Keep checks active under python -O."""
    if not condition:
        raise AssertionError(message)


@pytest.fixture(scope="module")
def pilot():
    return deferral.run_pilot()


def test_two_replay_control_treatment_groups_close(pilot) -> None:
    require(pilot["status"] == "valid" and pilot["evidence_valid"] is True,
            "The in-memory B1 pilot failed")
    require(pilot["planned_group_count"] == pilot["executed_group_count"]
            == pilot["valid_group_count"] == 2 and pilot["invalid_group_count"] == 0,
            "The two predetermined rows are incomplete")
    require(pilot["independent_run_count"] == 6 and pilot["worker_count"] == 1,
            "Replay/control/treatment independence or single-worker scope drifted")
    require(not pilot["physical_actuation_enabled"] and not pilot["field_acceptance"]
            and pilot["policy_ranking"] is None and not pilot["new_model_terms"],
            "The diagnostic acquired an operational, ranking, or model claim")
    json.dumps(pilot, sort_keys=True, allow_nan=False)


def test_first_round_identity_layers_and_read_only_domain(pilot) -> None:
    expected = {
        "coalesced_fifo": ("W00000/B1:outbound", 600.0, 14547.0),
        "shortest_eligible": ("W00001/B1:outbound", 60.0, 12967.0),
    }
    identities = set()
    for mode, (leg_key, first_s, original_assigned_s) in expected.items():
        group = pilot["cases"][mode]
        deferral.validate_group(group)
        control = group["control"]["deferral"]
        treatment = group["treatment"]["deferral"]
        intervention = control["intervention"]
        require(intervention["target"]["leg_key"] == leg_key
                and intervention["now_s"] == first_s,
                f"{mode} target wagon/part/direction or first tick drifted")
        identities.add((intervention["target"]["wagon_id"], leg_key, first_s))
        require(intervention["M"] == [[2, 4], [1, 2], [3, 3]]
                and intervention["M_plus"] == [[2, 4], [1, 2], [3, 3], [0, 0]]
                and intervention["target_unused_in_M"]
                and intervention["candidate_edge_present"],
                f"{mode} does not satisfy the strict M+ construction")
        require(intervention["M_validation"]["valid"]
                and intervention["M_plus_validation"]["valid"]
                and intervention["first_commit_verified"],
                f"{mode} original prefix qualification did not pass")
        require(intervention["equals_h7_first_prefix"]
                and not intervention["h7_later_results_borrowed"],
                "H7 full-run evidence was substituted for the independent treatment")
        require(control["attribution"]["tasks"][0]["assigned_s"] == original_assigned_s
                and treatment["attribution"]["tasks"][0]["assigned_s"] == first_s,
                f"{mode} target submit timing is wrong")
        require(intervention["predecision"]
                == treatment["intervention"]["predecision"],
                "The two arms did not capture the same read-only visible state")
        pre = intervention["predecision"]
        require(len(pre["known_tasks"]) == 5 and pre["candidate_edges"].count([0, 0]) == 1
                and pre["station_order"] and pre["irrevocable_commitments"]
                and pre["snapshot_sha256"] and intervention["random_stream"]["entity_keyed"],
                "Snapshot/tasks/station order/eligibility/commitments/random summary are incomplete")
        layers = control["disappearance_layers"]
        require(layers[2]["target"] == "unknown"
                and layers[5]["target"] == "absent_active_deferral"
                and not layers[5]["empty_proposal"]
                and not layers[5]["intentional_empty_proposal"]
                and not layers[5]["path_failure"]
                and not layers[5]["temporarily_unavailable"],
                "Empty proposal, path failure, temporary unavailability and active deferral were conflated")
    require(len(identities) == 2, "Job (0,0) was incorrectly treated as one cross-row wagon instance")


def test_full_task_vehicle_material_and_timing_closure(pilot) -> None:
    for group in pilot["cases"].values():
        for arm in deferral.ARMS:
            data = group[arm]["deferral"]["attribution"]
            require(data["closure"] == {
                "wagons_completed": 2, "verified_agv_legs_count": 36,
                "production_operations": 30, "receipts_valid": True,
                "raw_energy_accepted": True, "collisions": 0, "exclusive_violations": 0,
                "ownership_violation_count": 0, "unmatched_part_count": 0,
                "material_deducted": {"bearing": 8, "seal": 8, "brake_shoe": 8},
            }, f"{group['order_mode']}/{arm} did not close all physical evidence")
            require(len(data["tasks"]) == 36 and len(data["vehicles"]) == 4
                    and len(data["wagons"]) == 2, "Full-cohort denominators drifted")
            for task in data["tasks"]:
                require(task["first_selectable_s"] <= task["assigned_s"]
                        and task["first_selectable_to_assigned_s"] >= 0
                        and task["discrete_selectable_decision_count"] >= 1
                        and task["continuous_selectable_wait_s"] is None
                        and task["receipt_closed"],
                        "Task timing/count evidence is invalid or continuous wait was invented")
            require(all(vehicle["remaining_assigned_leg_count"] == 0
                        and vehicle["remaining_transport_work_s"] == 0.0
                        and vehicle["minimum_raw_energy_kwh"] >= vehicle["reserve_energy_kwh"]
                        for vehicle in data["vehicles"]),
                    "Remaining vehicle work or raw-energy closure is incomplete")
            for wagon in data["wagons"]:
                require(wagon["material_closed"] and len(wagon["b1_transports"]) == 6
                        and len(wagon["other_bogie_b2_transports"]) == 6
                        and wagon["last_return_delivery_s"] <= wagon["assembly_start_s"]
                        and wagon["completed_s"] - wagon["assembly_start_s"] == 600.0,
                        "B1/B2, last return, material, or assembly timing is incomplete")


def test_actual_tradeoffs_and_all_wagon_lateness(pilot) -> None:
    fifo = pilot["cases"]["coalesced_fifo"]
    shortest = pilot["cases"]["shortest_eligible"]
    expected_completion = {
        "coalesced_fifo": {"control": [18360.0, 19483.0], "treatment": [17688.0, 18811.0]},
        "shortest_eligible": {"control": [17865.0, 16738.0], "treatment": [15571.0, 17815.0]},
    }
    for group in (fifo, shortest):
        mode = group["order_mode"]
        for arm in deferral.ARMS:
            attribution = group[arm]["deferral"]["attribution"]
            require([row["completed_s"] for row in attribution["wagons"]]
                    == expected_completion[mode][arm], f"{mode}/{arm} actual completion changed")
            require(attribution["lateness"]["denominator_wagons"] == 2
                    and attribution["lateness"]["late_wagon_count"] == 2,
                    "Lateness was computed on a completed subset")
    require([row["completed_s"] for row in fifo["treatment"]["deferral"]["attribution"]["wagons"]]
            == [17688.0, 18811.0], "FIFO treatment changed")
    shortest_control = shortest["control"]["deferral"]["attribution"]["wagons"]
    shortest_treated = shortest["treatment"]["deferral"]["attribution"]["wagons"]
    deltas = [after["completed_s"] - before["completed_s"]
              for before, after in zip(shortest_control, shortest_treated)]
    require(deltas == [-2294.0, 1077.0], "The cross-wagon tradeoff was hidden or misattributed")
    require(fifo["treatment"]["deferral"]["attribution"]["lateness"]["cumulative_overtime_s"]
            == 14899.0 and shortest["treatment"]["deferral"]["attribution"]["lateness"]
            ["cumulative_overtime_s"] == 11786.0, "Cumulative overtime arithmetic drifted")


def test_paired_costs_duplicate_check_and_existing_hall_ablation(pilot) -> None:
    for group in pilot["cases"].values():
        score = group["control"]["deferral"]["intervention"]["paired_scoring"]
        require(score["scenario_ids"] == [0, 1, 2, 3, 1000, 1001, 1002, 1003]
                and score["use_crn"] and len(score["paired"]) == 8,
                "The original paired random scenarios were not reused")
        for row in score["paired"]:
            require(row["M_plus_minus_M_cost"] == 1800.0
                    and row["M"]["hall_opp_cost"] == 36.0
                    and row["M_plus"]["hall_opp_cost"] == 51.0
                    and row["M"]["wagon_completion_s"] == row["M_plus"]["wagon_completion_s"],
                    "The paired continuation/hall attribution changed")
            for arm in ("M", "M_plus"):
                require(isclose(row[arm]["scalar_cost"], deferral._recompose(row[arm]),
                                abs_tol=1e-7), "Original cost terms do not recompose")
        require(score["admission"]["gate_reason"] == "ACCEPTED"
                and score["admission"]["validation_lcb"] == 1800.0,
                "Original admission evidence differs from the paired costs")
        duplicate = score["duplicate_check"]
        require(duplicate["same_deadline"] and duplicate["tardiness_equals_e_3h"]
                and not duplicate["nonzero_duplicate_loss"]
                and duplicate["leave_one_out_M_advantage"] == 1800.0
                and not duplicate["ranking_changed"],
                "Equivalent merge/leave-one-out duplicate-loss check is wrong")
        ablation = score["existing_hall_ablation"]
        require(isclose(ablation["M"]["scalar_cost"], ablation["M_plus"]["scalar_cost"],
                        abs_tol=1e-9)
                and isclose(ablation["M"]["scalar_cost"],
                            score["paired"][0]["M"]["scalar_cost"] - 120.0 * 36.0,
                            abs_tol=1e-9)
                and ablation["original_preferred_action"] == "M"
                and ablation["ablation_preferred_action"] == "M_plus"
                and ablation["pairwise_order_changed"]
                and ablation["solver_rejected_or_accepted_by_this_ablation"]
                == "unknown; solver was not rerun",
                "The existing-hall-only ablation did not isolate the pairwise ordering")
        predicted = score["paired"][0]["M"]["wagon_completion_s"].values()
        actual = [row["completed_s"]
                  for row in group["control"]["deferral"]["attribution"]["wagons"]]
        require(max(predicted) < 10800.0 < min(actual),
                "Rollout continuation and actual outcomes were incorrectly conflated")
        diagnosis = group["diagnosis"]
        require(diagnosis["admission_vs_actual_opposite"]
                and diagnosis["nonzero_nominal_cost_components"] == ["hall_opp_cost"]
                and diagnosis["first_M_plus_path_and_reservation_executable"]
                and diagnosis["rollout_M_plus_cost_penalty_s"] == 1800.0
                and diagnosis["actual_cumulative_overtime_delta_s"] < 0.0,
                "Admission/continuation/path diagnosis does not match the scoped observations")
        require(diagnosis["cross_wagon_tradeoff"]
                == (group["order_mode"] == "shortest_eligible"),
                "The per-wagon tradeoff taxonomy is wrong")


def test_first_existing_paths_and_reservations_do_not_change(pilot) -> None:
    for group in pilot["cases"].values():
        require(not group["combination_effect_on_existing_M"]
                and group["same_time_path_reservation_changes"] == [],
                "Adding the last pair changed an existing same-time M path/reservation")
        treatment = group["treatment"]["deferral"]["intervention"]
        require(len(treatment["first_assignment_audit"]) == 4
                and treatment["first_assignment_audit"][-1]["agent_id"] == 0
                and treatment["first_assignment_audit"][-1]["job_id"] == 0
                and treatment["first_assignment_audit"][-1]["assigned"],
                "The appended target did not pass the original assignment/path/reservation interface")


def test_rejection_and_tampering_fail_closed(pilot) -> None:
    with pytest.raises(deferral.EvidenceError, match="rejected M/M"):
        deferral._check_first_commit({
            "committed_pairs": [], "failed_pairs": [[0, 0]], "unattempted_pairs": [],
        }, ((0, 0),))
    with pytest.raises(deferral.EvidenceError, match="Unsupported order mode"):
        deferral.execute_arm("unknown", False)
    group = copy.deepcopy(pilot["cases"]["coalesced_fifo"])
    audit = group["treatment"]["deferral"]["intervention"]["first_assignment_audit"][0]
    audit["route_steps"][0]["seconds"] += 1.0
    with pytest.raises(deferral.EvidenceError, match="paths/reservations changed"):
        deferral.validate_group(group)


def test_cli_requires_flags_and_emits_compact_finite_report(pilot, monkeypatch, capsys) -> None:
    require(deferral.main([]) == 2, "CLI did not require explicit development/pilot flags")
    denied = json.loads(capsys.readouterr().out)
    require(not denied["evidence_valid"], "Missing flags acquired valid evidence")
    monkeypatch.setattr(deferral, "run_pilot", lambda: pilot)
    require(deferral.main(["--development-only", "--pilot"]) == 0,
            "Valid in-memory pilot returned nonzero")
    payload = json.loads(capsys.readouterr().out)
    require(payload["evidence_valid"] and len(payload["rows"]) == 2
            and "cases" not in payload and payload["independent_run_count"] == 6,
            "CLI compact report is incomplete or embeds full raw cases")
    json.dumps(payload, allow_nan=False)
