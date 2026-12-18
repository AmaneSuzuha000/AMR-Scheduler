"""Stage-I physical calibrated-validation wiring and fail-closed gate tests."""
from __future__ import annotations

import json
from dataclasses import replace

import pytest

import amr_sched.algorithms.uok_rh as uok_rh
import tools.check_stage_i_validation as validation_cli
from amr_sched.algorithms.unified_shop_model import CausalShopSnapshot, CausalTransportLeg
from amr_sched.algorithms.uok_rh import PrefixAction, UokRhConfig, solve_uok_rh
from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.unified_runtime.physical_9part_runtime import (
    Physical9PartConfig,
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.r3_runtime import R3Config
from amr_sched.unified_runtime.scenario_loader import load_scenario


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


class _Vehicle:
    components = frozenset({"brake_valve"})


def _case() -> tuple[CausalShopSnapshot, PrefixAction]:
    leg = CausalTransportLeg(
        job_id=1, wagon_id=1, component="brake_valve", phase="outbound",
        origin="origin", destination="destination", released_s=0.0, due_s=1000.0,
        eligible_agents=(1, 2), empty_time_by_agent={1: 0.0, 2: 0.0},
        loaded_time_by_agent={1: 20.0, 2: 10.0}, dock_time_by_agent={1: 0.0, 2: 0.0},
        route_intervals_by_agent={},
    )
    snapshot = CausalShopSnapshot(
        now_s=0.0, wagons=(), bay_ops=(), bay_frontier_s={}, locked_transports=(),
        decision_transports=(leg,), agent_available_s={1: 0.0, 2: 0.0},
        agent_classes={1: _Vehicle(), 2: _Vehicle()}, inter_job_empty_s={},
        future_recourse_s={}, wms_allocations=(), hall_prices={}, calendar_bookings={},
    )
    return snapshot, PrefixAction(((1, 1),))


def _small_config(**changes) -> UokRhConfig:
    values = dict(
        deterministic_budget=True, n_search_scenarios=1, n_val_scenarios=4,
        max_evals=32, top_k_finalists=2, min_advantage_margin_s=0.0,
        calibrated_validation=True, seed=1701, epoch_index=3,
    )
    values.update(changes)
    return UokRhConfig(**values)


def _driver(
    config: UokRhConfig | None,
    *,
    latency: str = "zero",
    r3: bool = False,
) -> _Physical9PartDriver:
    physical = Physical9PartConfig(
        physical_policy="uok_rh", uok_rh_config=config,
        timing_profile="F1_default", fleet_size=4, horizon_s=15_000,
        decision_latency_mode=latency, decision_latency_s=1.0 if latency == "fixed_s" else 0.0,
        enable_r3_charging=r3,
        r3_config=R3Config(enabled=True, h4_energy_audit=True) if r3 else None,
    )
    return _Physical9PartDriver(
        load_scenario("Workshop-F-100v2"),
        Workload((WagonSpec(0, 0, 20, (40, 40, 30, 20), 20),)),
        physical,
    )


def test_physical_opt_in_requires_complete_enabled_validation_and_budgets() -> None:
    base = validation_cli.pilot_config("paired")
    for changes in (
        {"enable_validation_gate": False},
        {"n_val_scenarios": 0}, {"n_val_scenarios": 2},
        {"n_val_scenarios": 3}, {"n_val_scenarios": 5},
        {"max_evals": 0}, {"budget_ms": 0.0},
    ):
        with pytest.raises(ValueError, match="Physical calibrated_validation"):
            Physical9PartConfig(
                physical_policy="uok_rh", uok_rh_config=replace(base, **changes),
            )
    with pytest.raises(ValueError, match="requires physical_policy='uok_rh'"):
        Physical9PartConfig(physical_policy="h7_m0_bnb", uok_rh_config=base)
    with pytest.raises(ValueError, match="UokRhConfig"):
        Physical9PartConfig(physical_policy="uok_rh", uok_rh_config={"max_evals": 32})
    with pytest.raises(ValueError, match="cannot execute bay guidance"):
        _driver(replace(base, enable_bay_guidance=True))
    require(Physical9PartConfig().uok_rh_config is None, "Default acquired a UOK override")


def test_complete_blocks_expose_frozen_scores_and_charge_validation_once() -> None:
    snapshot, incumbent = _case()
    solution = solve_uok_rh(snapshot, incumbent, _small_config())
    require(solution.improved and solution.action.ordered_pairs == ((2, 1),),
            f"Complete positive validation did not promote: {solution}")
    require(solution.evals_used == 11 and solution.val_evals_used == 8,
            f"Validation was not charged exactly once: {solution}")
    require(solution.evals_used - solution.val_evals_used == 3,
            "Search and validation evaluation accounting overlap")
    require(solution.val_evals_available == 29 and solution.val_planned_blocks == 2,
            "Available work or planned blocks are absent")
    require(solution.val_n_blocks == 2 and len(solution.val_scenario_scores) == 4,
            "Frozen scenario scores are incomplete")
    require(tuple(row[0] for row in solution.val_scenario_scores) == (1, 2, 3, 4),
            "Validation scenarios changed")
    require(all(row[1] - row[2] == 0.5 for row in solution.val_scenario_scores),
            "Frozen incumbent/challenger scores are not independent matched scores")

    legacy = solve_uok_rh(
        snapshot, incumbent, replace(_small_config(), calibrated_validation=False),
    )
    require(legacy.search_advantage == solution.search_advantage,
            "Opt-in changed frozen search scoring")
    require(not legacy.val_scenario_scores and legacy.val_evals_available == 0,
            "Legacy heuristic acquired calibrated-only solution diagnostics")


def test_deadline_after_last_block_and_insufficient_evals_cannot_promote(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot, incumbent = _case()
    clock = [0.0]
    real_rollout = uok_rh.rollout_prefix_action

    def timed_rollout(snapshot, action, *, crn, scenario_idx, **kwargs):
        outcome = real_rollout(snapshot, action, crn=crn, scenario_idx=scenario_idx, **kwargs)
        if crn.key_namespace == "uok-rh-calibrated-validation-v1":
            clock[0] += 0.001
        return outcome

    monkeypatch.setattr(uok_rh, "perf_counter", lambda: clock[0])
    monkeypatch.setattr(uok_rh, "rollout_prefix_action", timed_rollout)
    overrun = solve_uok_rh(
        snapshot, incumbent,
        _small_config(deterministic_budget=False, budget_ms=8.0),
    )
    require(not overrun.improved and overrun.action == incumbent,
            f"Final-block wall overrun promoted: {overrun}")
    require(overrun.val_n_blocks == 2 and overrun.val_evals_used == 8,
            "The deadline witness did not finish its final atomic block")
    require(overrun.stop_reason == overrun.val_stop_reason == "BUDGET_EXHAUSTED"
            and overrun.gate_reason == "VALIDATION_INCOMPLETE" and not overrun.val_ci_valid,
            f"Over-budget stop/gate reasons are wrong: {overrun}")

    monkeypatch.setattr(uok_rh, "rollout_prefix_action", real_rollout)
    insufficient = solve_uok_rh(snapshot, incumbent, _small_config(max_evals=5))
    require(not insufficient.improved and insufficient.val_evals_used == 0
            and insufficient.gate_reason == "VALIDATION_INCOMPLETE"
            and insufficient.val_stop_reason == "MAX_EVALS",
            f"Missing evaluation work fell back to search LCB: {insufficient}")


def test_runtime_wiring_replay_and_default_legacy_trace_parity() -> None:
    default_legacy = _driver(None)
    explicit_legacy = _driver(replace(validation_cli.pilot_config("legacy"), max_evals=256))
    default_legacy.engine._advance_to(20)
    explicit_legacy.engine._advance_to(20)
    require(default_legacy.engine.event_log == explicit_legacy.engine.event_log,
            "Explicit legacy configuration changed physical assignments")
    require(default_legacy._physical_policy_bridge.to_dict()
            == explicit_legacy._physical_policy_bridge.to_dict(),
            "Default legacy trace/digest inputs changed")

    first = _driver(validation_cli.pilot_config("paired"), r3=True)
    second = _driver(validation_cli.pilot_config("paired"), r3=True)
    first.engine._advance_to(20)
    second.engine._advance_to(20)
    left = first._physical_policy_bridge.to_dict()
    right = second._physical_policy_bridge.to_dict()
    require(left == right and first.engine.event_log == second.engine.event_log,
            "Calibrated physical replay is not deterministic")
    require(first.engine._r3.config.enabled and first.engine._r3.config.h4_energy_audit,
            "Real R3 runtime wiring is absent")
    terms = left["decision_epochs"][0]["score_terms"]
    require(terms["uok_calibrated_validation"] is True
            and terms["uok_validation_n_blocks"] == 2
            and len(terms["uok_validation_scenario_scores"]) == 4,
            "Physical trace omitted frozen calibrated validation evidence")
    require(terms["uok_validation_evals_used"] == 8
            and terms["uok_evals_used"] <= validation_cli.PILOT_MAX_EVALS,
            "Physical evaluation budget accounting is invalid")
    require("uok_calibrated_validation" not in
            default_legacy._physical_policy_bridge.to_dict()["decision_epochs"][0]["score_terms"],
            "Legacy physical trace acquired opt-in-only fields")
    require(not left["bay_guidance_enabled"], "Physical bay guidance became executable")


def test_calibrated_delayed_stale_plan_is_unattempted() -> None:
    native = _driver(validation_cli.pilot_config("paired"), latency="fixed_s")
    native.engine._advance_to(20)
    plan = native.engine._latency_plan
    require(plan is not None and plan["selected_jobs"], "Delayed calibrated plan is absent")
    plan["selected_jobs"][0].due_s += 1.0
    native.engine._advance_to(21)
    first = native._physical_policy_bridge.to_dict()["decision_epochs"][0]
    require(first["delayed_invalidation"] == "STALE_EXECUTION_VALIDATION",
            "Calibrated stale plan was not invalidated")
    require(not first["committed_pairs"] and not first["failed_pairs"]
            and len(first["unattempted_pairs"]) == len(first["proposed_pairs"]),
            "Stale calibrated work was committed or dropped")
    require(first["score_terms"]["uok_calibrated_validation"] is True,
            "Stale epoch lost its opt-in gate diagnostics")


def test_real_fixed_pilot_has_matched_inputs_and_actual_decisions() -> None:
    report = validation_cli.run_pilot()
    require(report["evidence_valid"] and report["status"] == "valid",
            f"Fixed pilot failed: {report['matching']}; {report['opt_in_invariant_failure_reason']}")
    require(report["executed_row_count"] == report["valid_row_count"] == 2
            and report["invalid_row_count"] == 0, "Pilot escaped its two-row scope")
    require(report["matching"]["matched_physical_inputs"]
            and report["matching"]["matched_frozen_search_and_incumbent"],
            "Pilot did not match physical preselection and frozen search")
    paired = next(row for row in report["rows"] if row["arm"] == "paired")
    require(paired["r3"]["enabled"] and paired["r3"]["h4_energy_audit"]
            and paired["r3"]["charger_resource_count"] > 0, "Pilot did not use real R3")
    require(paired["validation_counts"]["epochs_with_blocks"] > 0
            and paired["validation_counts"]["scenario_scores"] > 0,
            "Pilot never exercised calibrated validation")
    for arm in report["rows"]:
        counts = arm["decision_counts"]
        require(counts["promotions"] + counts["holds"] == counts["solver_epochs"],
                f"{arm['arm']} decisions are not fully classified")
    require(report["policy_ranking"] is None and not report["unconditional_coverage_claim"],
            "Diagnostic acquired a ranking or unconditional coverage claim")
    json.dumps(report, sort_keys=True, allow_nan=False)


def test_pilot_retains_failures_and_cli_requires_external_output(
    tmp_path, monkeypatch: pytest.MonkeyPatch, capsys,
) -> None:
    calls = []

    def execute(case_id, policy, *, uok_rh_config):
        calls.append((case_id, policy, uok_rh_config.calibrated_validation))
        if uok_rh_config.calibrated_validation:
            raise RuntimeError("retained paired failure")
        return {"legacy": True}

    monkeypatch.setattr(validation_cli, "_summary", lambda case, arm: {
        "arm": arm, "status": "valid", "decisions": [],
    })
    report = validation_cli.run_pilot(execute)
    require(calls == [(validation_cli.CASE_ID, "uok_rh", False),
                      (validation_cli.CASE_ID, "uok_rh", True)],
            "Pilot arms or predefined case changed")
    require(report["invalid_row_count"] == 1 and not report["evidence_valid"]
            and "retained paired failure" in report["rows"][1]["failure_reason"],
            "Pilot silently dropped a failed arm")

    require(validation_cli.main([]) == 2, "CLI omitted development/pilot guards")
    require("requires --development-only" in capsys.readouterr().out,
            "CLI guard is not machine-readable")
    inside = validation_cli.ROOT / "validation.json"
    require(validation_cli.main([
        "--development-only", "--pilot", "--out-json", str(inside),
    ]) == 2, "CLI allowed generated output in checkout")
    capsys.readouterr()
    fake = {
        "status": "valid", "evidence_valid": True, "executed_row_count": 2,
        "invalid_row_count": 0, "matching": {"matched": True},
        "opt_in_invariants_hold": True, "rows": [],
    }
    monkeypatch.setattr(validation_cli, "run_pilot", lambda: fake)
    output = tmp_path / "validation.json"
    require(validation_cli.main([
        "--development-only", "--pilot", "--out-json", str(output),
    ]) == 0, "Guarded validation CLI failed")
    require(json.loads(output.read_text(encoding="utf-8")) == fake,
            "External report JSON changed")
    summary = json.loads(capsys.readouterr().out)
    require(summary["executed_row_count"] == 2 and summary["matched"],
            "CLI summary omitted match or row counts")
