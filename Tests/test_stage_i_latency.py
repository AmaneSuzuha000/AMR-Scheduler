"""Stage-I physical-only compute-latency FSM and narrow pilot contract tests."""
from __future__ import annotations

import copy
import json
import math

import pytest

import tools.check_stage_i_latency as latency_cli
from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.unified_runtime.physical_9part_runtime import (
    Physical9PartConfig,
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.policy_matrix import POLICIES, execute_case
from amr_sched.unified_runtime.scenario_loader import load_scenario


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _driver(
    policy: str = "strong_decoupled",
    *,
    mode: str = "zero",
    delay_s: float = 0.0,
    horizon_s: float = 15_000,
) -> _Physical9PartDriver:
    workload = Workload((WagonSpec(0, 0, 20, (40, 40, 30, 20), 20),))
    return _Physical9PartDriver(
        load_scenario("Workshop-F-100v2"),
        workload,
        Physical9PartConfig(
            physical_policy=policy,
            timing_profile="F1_default",
            fleet_size=4,
            horizon_s=horizon_s,
            decision_latency_mode=mode,
            decision_latency_s=delay_s,
        ),
    )


def _assigned(engine) -> list[tuple[float, int, int]]:
    return [(row[0], row[2], row[3]) for row in engine.event_log if row[1] == "assigned"]


def _proposal(event: dict) -> dict:
    result = copy.deepcopy(event)
    for key in ("committed_pairs", "failed_pairs", "unattempted_pairs", "delayed_invalidation", "timing"):
        result.pop(key, None)
    return result


@pytest.mark.parametrize("policy", POLICIES)
def test_fixed_delay_proposal_parity_actual_assignment_and_no_duplicate(policy: str) -> None:
    immediate = _driver(policy)
    delayed = _driver(policy, mode="fixed_s", delay_s=1.0)
    immediate.engine._advance_to(20)
    delayed.engine._advance_to(20)

    zero_first = immediate._physical_policy_bridge.to_dict()["decision_epochs"][0]
    fixed_first = delayed._physical_policy_bridge.to_dict()["decision_epochs"][0]
    require("timing" not in zero_first, "Zero physical path acquired nonzero timing evidence")
    require(_proposal(zero_first) == _proposal(fixed_first), f"{policy} first proposal changed before delay")
    require(not _assigned(delayed.engine), f"{policy} dispatched before PLAN_READY")
    plan = delayed.engine._latency_plan
    require(plan is not None and plan["status"] == "SCHEDULED", f"{policy} bypassed delayed FSM")
    require(delayed.engine.events[0][0] == 21.0, f"{policy} ready event was tick-rounded")

    delayed.engine._advance_to(21)
    fixed_first = delayed._physical_policy_bridge.to_dict()["decision_epochs"][0]
    expected = [(21.0, jid, aid) for _, jid, aid in _assigned(immediate.engine)]
    require(_assigned(delayed.engine) == expected, f"{policy} delayed assignment differs from zero proposal")
    require(fixed_first["timing"]["status"] == "APPLIED", f"{policy} apply timing was not finalized")
    require(fixed_first["timing"]["apply_s"] == fixed_first["timing"]["ready_s"] == 21.0,
            f"{policy} apply did not occur at exact PLAN_READY")
    require(fixed_first["timing"]["measured_decision_span_s"] > 0, f"{policy} omitted real compute span")
    before = list(_assigned(delayed.engine))
    delayed.engine._apply_delayed_dispatch_plan(plan)
    require(_assigned(delayed.engine) == before, f"{policy} duplicate callback dispatched twice")
    require(delayed.engine._latency_metrics["duplicate_callbacks_rejected"] == 1,
            f"{policy} duplicate callback was not rejected")


@pytest.mark.parametrize("policy", POLICIES)
def test_measured_wall_uses_same_physical_span_for_ready_and_apply(policy: str) -> None:
    native = _driver(policy, mode="measured_wall")
    native.engine._advance_to(20)
    plan = native.engine._latency_plan
    require(plan is not None, f"{policy} measured_wall did not schedule")
    first = native._physical_policy_bridge.to_dict()["decision_epochs"][0]
    timing = first["timing"]
    span = native.engine._decision_span_samples_ms[0] / 1000.0
    require(timing["measured_decision_span_s"] == span > 0, f"{policy} span is missing")
    require(timing["injected_latency_s"] == span, f"{policy} injected a different span")
    require(math.isclose(plan["ready_s"] if "ready_s" in plan else native.engine.events[0][0], 20.0 + span),
            f"{policy} PLAN_READY differs from measured span")
    require(native.engine.unified_coord_telemetry()["latencies"]["decision_solver"]["count"] == 1,
            f"{policy} solver/matcher timing was not retained separately")
    if policy == "strong_decoupled":
        require(native.engine.unified_coord_telemetry()["latencies"]["decision_solver"]["max_ms"] > 0,
                "Strong decoupled matcher remained outside solver timing")
    ready = native.engine.events[0][0]
    native.engine._advance_to(ready)
    require(native.engine._latency_metrics["plans_applied"] == 1, f"{policy} measured plan did not apply")
    require(native._physical_policy_bridge.to_dict()["decision_timing_contract"]["lookahead"].startswith(
        "scoring uses only the decision-tick projection"
    ), "Timing boundary/lookahead contract is absent")


def test_off_and_zero_defaults_remain_untimed_and_latency_requires_policy() -> None:
    require(Physical9PartConfig().decision_latency_mode == "zero", "Default latency changed")
    require(Physical9PartConfig().decision_latency_s == 0.0, "Default fixed delay changed")
    with pytest.raises(ValueError, match="requires an explicit physical_policy"):
        Physical9PartConfig(physical_policy="off", decision_latency_mode="fixed_s", decision_latency_s=1)
    with pytest.raises(ValueError, match="finite and nonnegative"):
        Physical9PartConfig(physical_policy="strong_decoupled", decision_latency_s=math.nan)

    left = _driver("off")
    right = _driver("off")
    left.engine._advance_to(20)
    right.engine._advance_to(20)
    require(left.engine.event_log == right.engine.event_log, "Off-path commands changed")
    require(left.engine._latency_metrics == right.engine._latency_metrics, "Off-path timing state changed")
    require(left.engine._latency_plan is None and left.engine._physical_policy is None,
            "Off path acquired physical latency machinery")


def test_stale_delay_is_unattempted_cannot_rebind_and_duplicate_is_inert() -> None:
    native = _driver(mode="fixed_s", delay_s=1.0)
    native.engine._advance_to(20)
    plan = native.engine._latency_plan
    require(plan is not None, "Stale fixture did not schedule")
    old_epoch = plan["physical_epoch_id"]
    plan["selected_jobs"][0].due_s += 1.0
    native.engine._advance_to(21)

    first = native._physical_policy_bridge.to_dict()["decision_epochs"][0]
    proposed = {tuple(row) for row in first["prepolicy_pairs"]}
    proposed_selected = {(row["agent_id"], row["job_id"]) for row in first["proposed_pairs"]}
    require(proposed_selected <= proposed, "Fixture lost its original proposal identity")
    require(first["delayed_invalidation"] == "STALE_EXECUTION_VALIDATION", "Stale reason was not retained")
    require(not first["committed_pairs"] and not first["failed_pairs"], "Stale plan acquired an execution outcome")
    require({tuple(row) for row in first["unattempted_pairs"]} == proposed_selected,
            "Stale proposals were not all marked unattempted")
    require(first["timing"]["invalidated_s"] == 21.0 and first["timing"]["apply_s"] is None,
            "Stale plan acquired an apply timestamp")
    require(not _assigned(native.engine), "Stale plan emitted an assignment")
    require(native.engine._latency_plan["physical_epoch_id"] != old_epoch,
            "Fresh replan did not receive a distinct epoch")
    before = copy.deepcopy(native._physical_policy_bridge.to_dict())
    native.engine._apply_delayed_dispatch_plan(plan)
    after = native._physical_policy_bridge.to_dict()
    require(after["decision_epochs"] == before["decision_epochs"], "Duplicate stale callback rebound an epoch")
    require(not _assigned(native.engine), "Duplicate stale callback dispatched work")


def test_coalesced_dispatch_does_not_replace_pending_projection_epoch() -> None:
    native = _driver(mode="fixed_s", delay_s=1.0)
    native.engine._advance_to(20)
    plan = native.engine._latency_plan
    bridge = native._physical_policy_bridge
    require(plan is not None and bridge.state.epoch_id == plan["physical_epoch_id"], "Missing pending epoch")
    projections = bridge.to_dict()["counters"]["projection_epochs"]
    native.engine._dispatch()
    require(native.engine._latency_plan is plan, "Coalesced dispatch replaced its plan")
    require(bridge.state.epoch_id == plan["physical_epoch_id"], "Coalesced dispatch rebound projection epoch")
    require(bridge.to_dict()["counters"]["projection_epochs"] == projections,
            "Coalesced dispatch performed untimed lookahead projection")
    require(native.engine._latency_metrics["replan_coalesced"] == 1, "Coalescing was not counted")
    native.engine._advance_to(21)
    require(len(_assigned(native.engine)) == 4, "Coalesced plan did not apply exactly once")


def test_exact_physical_cutoff_censors_instead_of_immediate_apply() -> None:
    native = _driver(mode="fixed_s", delay_s=1.0, horizon_s=20.5)
    native.engine._advance_to(20)
    require(native.engine._latency_plan is None, "Beyond-cutoff plan remained active")
    require(not _assigned(native.engine), "Beyond-cutoff plan bled into immediate apply")
    first = native._physical_policy_bridge.to_dict()["decision_epochs"][0]
    require(first["delayed_invalidation"] == "DECISION_HORIZON_CENSORED", "Cutoff loss was silent")
    require(len(first["unattempted_pairs"]) == len(first["proposed_pairs"]) > 0,
            "Cutoff proposals were not retained as unattempted")
    require(first["timing"]["ready_s"] == 21.0 and first["timing"]["apply_s"] is None,
            "Cutoff timing does not show the lost ready event")


def test_delayed_actual_assignment_failure_is_not_committed() -> None:
    native = _driver(mode="fixed_s", delay_s=1.0)
    real_assign = native.engine._assign

    def reject_job_two(agent, job):
        return False if job.id == 2 else real_assign(agent, job)

    native.engine._assign = reject_job_two
    native.engine._advance_to(20)
    native.engine._advance_to(21)
    first = native._physical_policy_bridge.to_dict()["decision_epochs"][0]
    require(any(pair[1] == 2 for pair in first["failed_pairs"]), "Delayed failure was not traced")
    require(all(pair[1] != 2 for pair in first["committed_pairs"]), "Failed delayed assignment was certified")
    require(2 in native.engine.pending, "Failed delayed job silently left pending frontier")
    require(all(jid != 2 for _, jid, _ in _assigned(native.engine)), "Failed job emitted actual assignment")


def test_delayed_policy_matrix_retains_epoch_receipts_and_finite_json() -> None:
    case = execute_case(
        "simultaneous_scarce_heavy", "strong_decoupled",
        decision_latency_mode="fixed_s", decision_latency_s=1.0,
    )
    first = case["event"]["preselection"]["first_decision"]
    require(case["row"]["status"] == "valid" and case["row"]["evidence_valid"], "Delayed case invalidated")
    require(first["timing"]["apply_s"] == 21.0, "Delayed first epoch was not refreshed after apply")
    require(case["event"]["execution_commits"][0]["epoch_id"] == first["epoch_id"],
            "Execution commit rebound to a later projection")
    require(case["row"]["physical"]["verified_agv_legs_count"] == 36, "Delayed run lost real receipts")
    json.dumps(case, sort_keys=True, allow_nan=False)


def _fake_case(policy: str, mode: str) -> dict:
    first = {
        "now_s": 20.0, "input_sha256": "input", "prepolicy_edge_sha256": "frontier",
        "prepolicy_pairs": [[0, 0]], "proposed_pairs": [[0, 0]], "score_terms": {"policy": policy},
    }
    return {"event": {"preselection": {"projection": {"now_s": 20.0}, "first_decision": first}}}


def test_pilot_is_fixed_nine_rows_and_retains_failures(monkeypatch) -> None:
    calls = []

    def execute(tape_id, resource, policy, *, latency_mode, fixed_delay_s):
        calls.append((tape_id, resource, policy, latency_mode, fixed_delay_s))
        if policy == "uok_rh" and latency_mode == "measured_wall":
            raise RuntimeError("retained diagnostic failure")
        return _fake_case(policy, latency_mode)

    monkeypatch.setattr(latency_cli, "_summary", lambda case, policy, mode: {
        "policy": policy, "latency_mode": mode, "status": "valid",
    })
    monkeypatch.setattr(latency_cli, "_first_tick", lambda case: copy.deepcopy(
        case["event"]["preselection"]["first_decision"]
    ))
    report = latency_cli.run_pilot(execute)
    require(len(calls) == report["executed_row_count"] == 9, "Pilot escaped its nine-row scope")
    require({row[:4] for row in calls} == {
        (latency_cli.D2_PILOT_TAPE_ID, latency_cli.D2_PILOT_RESOURCE_LABEL, policy, mode)
        for policy, mode in latency_cli.ARMS
    }, "Pilot changed its predetermined triple or arms")
    require(all(row[4] == 1.0 for row in calls), "Pilot fixed delay changed")
    require(report["invalid_row_count"] == 1 and not report["evidence_valid"], "Failure was silently dropped")
    failure = next(row for row in report["rows"] if row["status"] == "invalid")
    require("retained diagnostic failure" in failure["failure_reason"], "Failure reason was not retained")
    json.dumps(report, sort_keys=True, allow_nan=False)


def test_cli_guards_and_external_finite_output(tmp_path, monkeypatch, capsys) -> None:
    require(latency_cli.main([]) == 2, "CLI omitted development/pilot guards")
    require("requires --development-only" in capsys.readouterr().out, "Guard is not machine-readable")
    inside = ROOT_FOR_TEST / "latency.json"
    require(latency_cli.main(["--development-only", "--pilot", "--out-json", str(inside)]) == 2,
            "CLI allowed checkout output")
    capsys.readouterr()
    report = {
        "status": "valid", "evidence_valid": True, "executed_row_count": 9,
        "invalid_row_count": 0, "first_tick_comparable": True,
    }
    monkeypatch.setattr(latency_cli, "run_pilot", lambda: report)
    output = tmp_path / "latency.json"
    require(latency_cli.main(["--development-only", "--pilot", "--out-json", str(output)]) == 0,
            "Guarded pilot CLI failed")
    require(json.loads(output.read_text(encoding="utf-8")) == report, "Output JSON changed")
    summary = json.loads(capsys.readouterr().out)
    require(summary["executed_row_count"] == 9 and summary["evidence_valid"], "CLI summary is incomplete")


ROOT_FOR_TEST = latency_cli.ROOT
