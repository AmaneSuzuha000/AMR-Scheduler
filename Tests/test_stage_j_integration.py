"""Self-contained A/B/D/E integration; no Lead-machine evidence or 50-wagon run."""
from __future__ import annotations

import json
from pathlib import Path

from amr_sched.stage_j.clocks import ClockWindow, OrderClockInput
from amr_sched.stage_j.decision_contract import DecisionTrace
from amr_sched.stage_j.evidence import (
    canonical_json,
    clock_window_facts,
    deterministic_digest,
    term_registry_evidence,
    write_case,
    write_index,
)
from amr_sched.unified_runtime.objective_contract import (
    GlobalObjectiveEvaluator,
    ObjectiveSnapshot,
    OrderObservation,
    all_pass_checks,
    compare_objectives_v2,
    evaluate_objective_v2,
)
from amr_sched.unified_runtime.rf_mars_engine import capture_decision_trace
from tools.stage_j.audit_objective_alignment import audit_case, audit_pair, main


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def evaluate_specs(
    case_id: str,
    specs: tuple[tuple[float | None, float | None, float], ...],
) -> tuple[object, dict]:
    horizon = 20000.0
    observations = tuple(OrderObservation(
        order_id=f"O{index}", released_s=0.0, due_s=spec[2], completed_s=spec[0],
        residual_work_s=0.0 if spec[0] is not None else 25.0, shop_entry_s=0.0,
    ) for index, spec in enumerate(specs))
    snapshot = ObjectiveSnapshot(
        state_revision=9, sim_time_s=horizon, evaluation_horizon_s=horizon,
        orders=observations, external_cost=7.0, external_cost_status="OBSERVED",
        source="stage-j-integration", constraint_checks=all_pass_checks(),
    )
    clocks = tuple(OrderClockInput(
        order.order_id, order.released_s, order.shop_entry_s, order.completed_s, spec[1],
    ) for order, spec in zip(observations, specs, strict=True))
    result = evaluate_objective_v2(
        snapshot, clocks, window=ClockWindow(horizon_s=horizon, putaway_observed=True),
    )
    context = {
        "state_id": "integration-state", "state_revision": 9, "information_cutoff_s": 50.0,
        "budget": {"budget_ms": 20.0, "max_evals": 16, "seed": 7},
        "candidate_set": ["incumbent", "candidate"], "prospective_complete": True,
    }
    return result, {
        "schema_version": "stage-j.fixed_snapshot.v1", "case_id": case_id,
        "objective_v2": result.as_record(), "comparison_context": context,
    }


def test_a_first_and_second_dimension_priority_and_e_pair_integration() -> None:
    # N_A dominates: left has three completions but zero process-3h completions;
    # right has only two completions, both inside the process limit.
    first_left, left_case = evaluate_specs(
        "first-left", ((10801.0, 10900.0, 20000.0),) * 3,
    )
    first_right, right_case = evaluate_specs(
        "first-right", ((100.0, 200.0, 20000.0), (200.0, 300.0, 20000.0), (None, None, 20000.0)),
    )
    require(first_left.objective.N_A == 3 and first_left.objective.N_3 == 0, "first-dimension fixture wrong")
    require(first_right.objective.N_A == 2 and first_right.objective.N_3 == 2, "first-dimension control wrong")
    require(compare_objectives_v2(first_left, first_right).outcome == "BETTER", "N_A did not dominate N_3")
    pair = audit_pair(left_case, right_case).to_dict()
    require(pair["status"] == "COMPARABLE" and pair["outcome"] == "BETTER",
            f"E pair disagreed with A first-dimension comparison: {pair}")

    # With N_A tied, N_3 dominates even when the right side has much lower T_w.
    second_left, second_left_case = evaluate_specs("second-left", (
        (100.0, 200.0, 0.0), (200.0, 300.0, 0.0), (10801.0, 10900.0, 0.0),
    ))
    second_right, second_right_case = evaluate_specs("second-right", (
        (100.0, 200.0, 10000.0), (10801.0, 10900.0, 10000.0), (10802.0, 10900.0, 10000.0),
    ))
    require(second_left.objective.N_A == second_right.objective.N_A == 3, "second-dimension N_A not tied")
    require(second_left.objective.N_3 == 2 and second_right.objective.N_3 == 1, "second-dimension N_3 fixture wrong")
    require(second_left.objective.T_w > second_right.objective.T_w, "second-dimension tail control wrong")
    require(compare_objectives_v2(second_left, second_right).outcome == "BETTER", "N_3 did not dominate T_w")
    second_pair = audit_pair(second_left_case, second_right_case).to_dict()
    require(second_pair["status"] == "COMPARABLE" and second_pair["outcome"] == "BETTER",
            f"E pair disagreed with A second-dimension comparison: {second_pair}")


def test_realized_results_remain_not_identifiable_in_integration() -> None:
    _, left = evaluate_specs("realized-left", ((100.0, 200.0, 1000.0),))
    _, right = evaluate_specs("realized-right", ((200.0, 300.0, 1000.0),))
    left.pop("comparison_context")
    right.pop("comparison_context")
    result = audit_pair(left, right).to_dict()
    require(result["status"] == "NOT_IDENTIFIABLE", "realized cross-case evidence acquired prospective meaning")
    require("COMPLETE_PROSPECTIVE_EVALUATION_REQUIRED" in result["reasons"],
            "NOT_IDENTIFIABLE did not name the missing prospective evidence")


def integration_case() -> dict:
    record = {
        "wagon_id": "W0", "external_arrival_s": 0.0, "disassembly_start_s": 10.0,
        "assembly_completed_s": 100.0, "putaway_receipt_s": 180.0,
    }
    horizon = 1000.0
    facts = clock_window_facts([record], horizon_s=horizon, putaway_observed=True)
    order = OrderClockInput.from_wagon_record(record)
    observation = OrderObservation(
        "W0", 0.0, 10800.0, 100.0, residual_work_s=0.0, admitted_s=10.0, shop_entry_s=10.0,
    )
    snapshot = ObjectiveSnapshot(
        1, horizon, horizon, orders=(observation,), external_cost=2.0,
        external_cost_status="OBSERVED", source="self-contained-integration",
        constraint_checks=all_pass_checks(),
    )
    v1_result = GlobalObjectiveEvaluator.evaluate(snapshot)
    v2_result = evaluate_objective_v2(
        snapshot, (order,), window=ClockWindow(horizon_s=horizon, putaway_observed=True), v1_result=v1_result,
    )
    v1 = v1_result.as_record()
    v1.update({"snapshot_source": snapshot.source, "legacy_report": {"wagon_records": [record]}})
    traces: list[DecisionTrace] = []
    with capture_decision_trace(traces.append) as sink:
        common = {
            "decision_id": "integration-D0", "parent_decision_id": None, "revision": 0,
            "source": "integration-test", "selected": ((1, 2),), "winner": ((1, 2),),
            "fallback": False, "information_cutoff_s": 10.0, "proposal_id": "integration-P0",
        }
        sink(DecisionTrace(**common, committed=False, realized=None, reason="SELECTED", phase="SELECTED"))
        sink(DecisionTrace(
            **common, committed=True, realized=None, reason="APPLIED", phase="APPLIED",
            metadata={"committed_pairs": ((1, 2),), "failed_pairs": ()},
        ))
    registry, warnings = term_registry_evidence()
    stats = {"window_s": [0.0, 180.0], "duration_s": 180.0, "peak_active": 1}
    case = {
        "schema_version": "stage-j.case.v1", "case_id": "a-b-d-e-integration", "status": "COMPLETED",
        "actuation_enabled": False, "development_only": True, "provenance": {"source": "self-contained"},
        "config": {
            "horizon_s": horizon, "enable_finished_putaway": True, "actual_r3_attached": True,
            "r3_config": {"enabled": True}, "enable_r3_charging": True,
        },
        "workload": {"wagons": [record]}, "objective_v1": v1, "objective_v2": v2_result.as_record(),
        "clocks": facts["summary"].as_record(),
        "windows": {"horizon_s": horizon, "legacy_observed_end_s": 100.0, "closure_end_s": 180.0,
                    "legacy_field_modified": False},
        "concurrency": {
            "status": "OBSERVED", "closure": {
                "status": "OBSERVED", "window_s": [0.0, 180.0],
                "moving_on_corridors": dict(stats), "committed_active_tours": dict(stats),
            }, "legacy": {"window_s": [0.0, 100.0]}, "legacy_reused_for_closure": False,
        },
        "audits": {name: {"status": "PASS"} for name in ("legs", "bom", "wms", "putaway", "safety")},
        "decision_trace": json.loads(canonical_json(traces)), "term_registry": registry,
        "warnings": warnings, "scheduling_actions": [], "deterministic_digest": "", "wall_elapsed_s": 0.0,
    }
    case["deterministic_digest"] = deterministic_digest(case)
    return case


def test_self_contained_a_b_d_evidence_to_e_file_audit_chain(tmp_path: Path) -> None:
    case = integration_case()
    direct = audit_case(case).to_dict()
    require(direct["counts"]["error"] == 0, f"direct A/B/D/E chain failed: {direct['findings']}")
    require(direct["recomputed"]["N_A"] == direct["recomputed"]["N_F"] == 1,
            "independent integration clock recomputation wrong")
    require(len(case["decision_trace"]) == 2 and case["decision_trace"][0]["committed"] is False
            and case["decision_trace"][1]["committed"] is True, "B selection/commit boundaries collapsed")
    evidence = tmp_path / "generated-evidence"
    path = write_case(evidence, case)
    write_index(evidence, {
        "schema_version": "stage-j.index.v1", "cases": [{"case_id": case["case_id"], "path": "cases/" + path.name}],
    })
    out = tmp_path / "external-audit"
    code = main(["--input", str(evidence), "--out-dir", str(out), "--strict"])
    require(code == 0, f"strict self-contained file chain failed with {code}")
    report = json.loads((out / "alignment_audit.json").read_text(encoding="utf-8"))
    require(report["schema_version"] == "stage-j.alignment.v1" and report["strict"] is True,
            "integration report schema/strict flag wrong")
    require(report["counts"]["error"] == 0 and report["counts"]["cases"] == 1,
            f"integration report counts wrong: {report['counts']}")
    require(report["cases"][0]["checks"] and report["exit_code"] == 0,
            "integration report omitted checks or exit code")
