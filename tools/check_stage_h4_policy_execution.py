"""Development-only C2 execution-identifiability audit for the H4 physical driver.

This is one fixed single-wagon case, not a benchmark or a policy ranking.  The
only intervention is selecting the existing strong-decoupled, H7, or UOK-RH
policy.  A read-only receipt observer records actual terminal-join state; no
policy, route, queue, calendar, solver budget, or exogenous workload is changed.
Execution differences and the intended short-versus-starvation mechanism are
separate gates; terminal join waiting alone does not identify that mechanism.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from dataclasses import asdict
from hashlib import sha256
from itertools import combinations
from math import isfinite
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload  # noqa: E402
from amr_sched.unified_runtime.physical_9part_runtime import (  # noqa: E402
    Physical9PartConfig,
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.r3_runtime import R3Config  # noqa: E402
from amr_sched.unified_runtime.scenario_loader import load_scenario  # noqa: E402

SCHEMA_VERSION = "stage-h4-c2-policy-execution/2"
CASE_SCHEMA_VERSION = "stage-h4-c2-policy-case/2"
ARMS = ("strong_decoupled", "h7_m0_bnb", "uok_rh")
DECISION_TRACE_LIMIT = 128
RECEIPT_TRACE_LIMIT = 256
OBSERVATION_TICK_S = 20.0

# Authored once, before either driver is constructed or any result is observed.
# There is deliberately no seed/case search or tuning entry point.
FROZEN_EXOGENOUS_INPUT: dict[str, Any] = {
    "scenario_id": "Workshop-F-100v2",
    "workload": {
        "background": [],
        "wagons": [{
            "id": 0,
            "release_s": 0,
            "disassembly_s": 20,
            "service_s": [40, 40, 30, 20],
            "assembly_s": 20,
        }],
    },
    "config": {
        "batching_contract": "single_part",
        "process_topology_mode": "nested_blocks",
        "timing_profile": "F1_default",
        "shift_hours": 24,
        "enable_wms_strict": True,
        "enable_r3_charging": True,
        "bay_capacities": None,
        "fleet_size": 4,
        "fleet_mix_override": None,
        "horizon_s": 15000,
        "seed": 20261217,
    },
    "r3_config": R3Config(enabled=True, h4_energy_audit=True).as_record(),
    "observation": {
        "preselection_tick_s": OBSERVATION_TICK_S,
        "decision_trace_limit": DECISION_TRACE_LIMIT,
        "receipt_trace_limit": RECEIPT_TRACE_LIMIT,
        "decision_latency_mode": "zero",
    },
}


class EvidenceError(ValueError):
    """Evidence is malformed, incomplete, contradictory, or outside this fixture."""


def _require(condition: bool, message: str) -> None:
    """Keep runtime checks active under ``python -O``."""
    if not condition:
        raise EvidenceError(message)


def _canonical(value: Any) -> str:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise EvidenceError(f"Evidence is not finite JSON: {exc}") from exc


def _digest(value: Any) -> str:
    return sha256(_canonical(value).encode("utf-8")).hexdigest()


def _finite(value: Any, label: str) -> float:
    _require(
        not isinstance(value, bool) and isinstance(value, (int, float))
        and isfinite(float(value)),
        f"{label} must be finite",
    )
    return float(value)


def _pairs(value: Any, label: str) -> list[tuple[int, int]]:
    _require(isinstance(value, list), f"{label} must be a list")
    result = []
    for row in value:
        _require(
            isinstance(row, list) and len(row) == 2
            and all(type(item) is int and item >= 0 for item in row),
            f"{label} contains an invalid agent/job pair",
        )
        result.append((row[0], row[1]))
    return result


def _pair_lists(pairs: list[tuple[int, int]] | tuple[tuple[int, int], ...]) -> list[list[int]]:
    return [[aid, jid] for aid, jid in pairs]


def _workload() -> Workload:
    row = FROZEN_EXOGENOUS_INPUT["workload"]["wagons"][0]
    return Workload((WagonSpec(
        row["id"], row["release_s"], row["disassembly_s"],
        tuple(row["service_s"]), row["assembly_s"],
    ),))


def _config(policy: str) -> Physical9PartConfig:
    values = dict(FROZEN_EXOGENOUS_INPUT["config"])
    return Physical9PartConfig(
        physical_policy=policy,
        r3_config=R3Config(enabled=True, h4_energy_audit=True),
        **values,
    )


def _terminal_join(
    driver: _Physical9PartDriver,
    report: Any,
    delivery_observations: list[dict[str, Any]],
) -> dict[str, Any]:
    """Derive join impacts only from actual operations and delivery observations."""
    wagon = report.wagon_records[0]
    receipts = report.physical_policy_trace["receipts"]
    delivered = [row for row in receipts if row["milestone"] == "delivered"]
    last = max(delivered, key=lambda row: (row["time_s"], row["leg_key"]))
    final_returns = sorted(
        (row for row in delivered if driver.job_legs[row["job_id"]].phase == "return"),
        key=lambda row: (row["time_s"], row["leg_key"]),
    )
    assembly = next(op for op in driver.operations.values() if op.stage == "assembly")
    last_arrival = float(last["time_s"])
    starvation: dict[str, Any] = {
        "observed": False,
        "cause": None,
        "start_s": None,
        "end_s": None,
        "duration_s": None,
        "missing_leg_key": None,
        "missing_part_ids": None,
        "assembly_queue_tokens_at_start": None,
        "assembly_active_tokens_at_start": None,
        "outstanding_final_return_count": None,
        "unavailable_reason": None,
    }
    candidates = []
    if len(final_returns) >= 2:
        penultimate, final_return = final_returns[-2:]
        for row in delivery_observations:
            outstanding = row["outstanding_final_returns_after"]
            if (
                row["job_id"] == penultimate["job_id"]
                and row["time_s"] == penultimate["time_s"]
                and final_return["time_s"] > penultimate["time_s"]
                and len(outstanding) == 1
                and outstanding[0]["leg_key"] == final_return["leg_key"]
            ):
                candidates.append((row, final_return))
    if len(candidates) == 1:
        before, final = candidates[0]
        missing = before["outstanding_final_returns_after"][0]
        starvation = {
            "observed": True,
            "cause": "assembly_join_blocked_by_exact_missing_return_leg",
            "start_s": float(before["time_s"]),
            "end_s": float(final["time_s"]),
            "duration_s": float(final["time_s"] - before["time_s"]),
            "missing_leg_key": missing["leg_key"],
            "missing_part_ids": list(missing["part_ids"]),
            "assembly_queue_tokens_at_start": list(before["assembly_queue_tokens"]),
            "assembly_active_tokens_at_start": list(before["assembly_active_tokens"]),
            "outstanding_final_return_count": 1,
            "unavailable_reason": None,
        }
    else:
        starvation["unavailable_reason"] = (
            "no unique penultimate/final required-return interval with exactly one missing leg"
        )
    return {
        "scope": "actual serialized driver operations and same-agent physical delivery receipts",
        "induction_s": float(wagon["inducted_s"]),
        "disassembly_start_s": float(wagon["disassembly_start_s"]),
        "induction_to_disassembly_start_s": float(
            wagon["disassembly_start_s"] - wagon["inducted_s"]
        ),
        "last_part_arrival_s": last_arrival,
        "last_part_arrival_leg_key": last["leg_key"],
        "last_part_arrival_agent_id": last["agent_id"],
        "last_part_ids": list(last["part_ids"]),
        "assembly_start_s": float(assembly.started_s),
        "last_part_arrival_to_assembly_start_s": float(assembly.started_s - last_arrival),
        "completed_s": float(wagon["completed_s"]),
        "starvation": starvation,
        "end_backlog": {
            "pending_engine_jobs": len(driver.engine.pending),
            "unreleased_legs": wagon["unreleased_legs_count"],
            "released_unfinished_legs": wagon["released_unfinished_legs_count"],
            "released_unstarted_legs": wagon["released_unstarted_legs_count"],
            "in_transit_legs": wagon["in_transit_legs_count"],
        },
        "return_delivery_observations": delivery_observations,
    }


def _execute_arm(policy: str) -> dict[str, Any]:
    """Execute one existing live policy with no decision/algorithm monkeypatching."""
    _require(policy in ARMS, f"Unsupported development arm {policy!r}")
    driver = _Physical9PartDriver(
        load_scenario(FROZEN_EXOGENOUS_INPUT["scenario_id"]), _workload(), _config(policy),
    )
    bridge = driver._physical_policy_bridge
    _require(bridge is not None, f"{policy} did not attach its existing physical bridge")
    bridge.decision_trace_limit = DECISION_TRACE_LIMIT
    bridge.receipt_trace_limit = RECEIPT_TRACE_LIMIT

    # Observe after the real callback has completed.  The callback's return value,
    # arguments, ordering, and all production/transport choices remain unchanged.
    delivery_observations: list[dict[str, Any]] = []
    real_on_delivery = driver._on_delivery

    def observe_delivery(job_id: int, agent_id: int, time_s: float) -> None:
        real_on_delivery(job_id, agent_id, time_s)
        leg = driver.job_legs[job_id]
        if leg.phase != "return":
            return
        expected = {
            expected_leg.leg_key: expected_leg
            for wagon in driver.wagons.values() for expected_leg in wagon.legs
            if expected_leg.phase == "return"
        }
        job_by_leg = {
            known_leg.leg_key: known_job
            for known_job, known_leg in driver.job_legs.items()
            if known_leg.phase == "return"
        }
        outstanding = []
        for leg_key in sorted(expected):
            known_job = job_by_leg.get(leg_key)
            if known_job is not None and known_job not in driver.observed_deliveries:
                outstanding.append({
                    "leg_key": leg_key,
                    "job_id": known_job,
                    "part_ids": list(expected[leg_key].part_ids),
                })
        delivery_observations.append({
            "time_s": float(time_s),
            "job_id": job_id,
            "agent_id": agent_id,
            "leg_key": leg.leg_key,
            "outstanding_final_returns_after": outstanding,
            "assembly_queue_tokens": list(driver.queues["assembly"]),
            "assembly_active_tokens": list(driver.active["assembly"]),
        })

    driver._on_delivery = observe_delivery
    driver.engine._advance_to(OBSERVATION_TICK_S)
    first = copy.deepcopy(bridge.to_dict()["first_decision"])
    _require(first is not None, f"{policy} produced no first decision")
    _require(bridge.state is not None, f"{policy} has no preselection state")
    projection = bridge.state.view.to_dict()
    report = driver.run()

    h7_budget: dict[str, Any] | None = None
    h7_unavailable_reason: str | None = "strong-decoupled does not enter the H7 solver"
    if policy in {"h7_m0_bnb", "uok_rh"}:
        h7_budget = {
            "max_evals": driver.engine._unified_coord_cfg.repair_eval_budget,
            "max_seq_k": 8,
            "deterministic_budget": True,
            "first_epoch_evals_used": first["score_terms"].get("h7_evals_used"),
            "role": "deterministic H7 solve; UOK consumes this same solve as its warm start",
            "optimality_scope": "H7 sequencing surrogate only; not physical joint optimality",
        }
        h7_unavailable_reason = None
    uok_budget: dict[str, Any] | None = None
    uok_unavailable_reason: str | None = "UOK-RH was not selected in this arm"
    if policy == "uok_rh":
        cfg = driver.engine._uok_rh_epoch_config(driver.engine.unified_coord_mode, 0)
        uok_budget = asdict(cfg)
        uok_budget.update({
            "wall_clock_budget_active": not cfg.deterministic_budget,
            "first_epoch_evals_used": first["score_terms"].get("uok_evals_used"),
            "first_epoch_stop_reason": first["score_terms"].get("uok_stop_reason"),
        })
        uok_unavailable_reason = None
    _require(driver.engine._r3 is not None, "R3 runtime is absent")
    assigned_events = [{
        "time_s": float(row[0]), "job_id": int(row[2]), "agent_id": int(row[3]),
    } for row in driver.engine.event_log if len(row) == 4 and row[1] == "assigned"]
    operations = [{
        "token": operation.token,
        "stage": operation.stage,
        "part_ids": list(operation.part_ids),
        "facility": operation.facility,
        "started_s": operation.started_s,
        "finished_s": operation.finished_s,
    } for operation in sorted(driver.operations.values(), key=lambda row: row.token)]
    terminal_join = _terminal_join(driver, report, delivery_observations)
    battery_summary = report.battery_summary or {}
    raw_audit = battery_summary.get("h4_energy_audit")
    case = {
        "schema_version": CASE_SCHEMA_VERSION,
        "development_only": True,
        "policy": policy,
        "frozen_exogenous_input": copy.deepcopy(FROZEN_EXOGENOUS_INPUT),
        "frozen_exogenous_sha256": _digest(FROZEN_EXOGENOUS_INPUT),
        "effective_r3_config": driver.engine._r3.config.as_record(),
        "preselection": {
            "projection": projection,
            "first_decision": first,
            "solver_budgets": {
                "h7": h7_budget,
                "h7_unavailable_reason": h7_unavailable_reason,
                "uok": uok_budget,
                "uok_unavailable_reason": uok_unavailable_reason,
                "decision_latency_mode": driver.engine.decision_latency_mode,
            },
        },
        "trace": report.physical_policy_trace,
        "assigned_events": assigned_events,
        "operations": operations,
        "terminal_join": terminal_join,
        "physical": {
            "wagons_inducted": report.wagons_inducted,
            "wagons_completed": report.wagons_completed,
            "wagons_incomplete": report.wagons_incomplete,
            "expected_legs_count": report.expected_legs_count,
            "released_legs_count": report.released_legs_count,
            "verified_agv_legs_count": report.verified_agv_legs_count,
            "agv_required_coverage_pct": report.agv_required_coverage_pct,
            "ownership_violations": list(report.ownership_violations),
            "genealogy_violations": list(report.genealogy_violations),
            "unmatched_parts": list(report.unmatched_parts),
            "collisions": report.collisions,
            "exclusive_violations": report.exclusive_violations,
            "deadlocks": report.deadlocks,
            "wagon_records": copy.deepcopy(report.wagon_records),
            "physical_receipts": copy.deepcopy(report.physical_receipts),
            "battery_acceptance": copy.deepcopy(report.battery_acceptance),
            "raw_energy_audit": copy.deepcopy(raw_audit),
        },
    }
    _validate_case(case)
    return case


def _score_pairs(score_terms: dict[str, Any], label: str) -> dict[tuple[int, int], float]:
    raw = score_terms.get("policy_edge_scores")
    _require(isinstance(raw, dict), f"{label} has no actual policy edge scores")
    result = {}
    for key, value in raw.items():
        fields = key.split(":")
        _require(len(fields) == 2 and all(field.isdigit() for field in fields),
                 f"{label} has a malformed score key")
        pair = (int(fields[0]), int(fields[1]))
        result[pair] = _finite(value, f"{label} score {key}")
    return result


def _validate_case(case: dict[str, Any]) -> None:
    """Fail closed before any A/B comparison or identifiability statement."""
    _canonical(case)
    _require(case.get("schema_version") == CASE_SCHEMA_VERSION, "Unknown C2 case schema")
    policy = case.get("policy")
    _require(policy in ARMS, "Case policy is outside the fixed H7/UOK development arms")
    _require(case.get("frozen_exogenous_input") == FROZEN_EXOGENOUS_INPUT,
             f"{policy} exogenous input differs from the authored fixture")
    _require(case.get("frozen_exogenous_sha256") == _digest(FROZEN_EXOGENOUS_INPUT),
             f"{policy} exogenous fingerprint is invalid")
    pre = case["preselection"]
    first = pre["first_decision"]
    trace = case["trace"]
    projection = pre["projection"]
    _require(_digest(projection) == first["input_sha256"],
             f"{policy} projection differs from its solver input fingerprint")
    _require(first["now_s"] == OBSERVATION_TICK_S and first["epoch_id"] == 1,
             f"{policy} first decision is not the frozen preselection tick")
    _require(first["selected_policy"] == policy and trace["effective_policy"] == policy,
             f"{policy} selected/effective identity drifted")
    _require(trace["decision_trace_limit"] == DECISION_TRACE_LIMIT
             and trace["receipt_trace_limit"] == RECEIPT_TRACE_LIMIT,
             f"{policy} trace bounds changed")
    _require(trace["decision_traces_omitted"] == 0
             and trace["receipt_traces_omitted"] == 0,
             f"{policy} bounded trace omitted evidence")
    epochs = trace["decision_epochs"]
    counters = trace["counters"]
    _require(len(epochs) == counters["proposed_epochs"],
             f"{policy} silently dropped a decision epoch")
    _require(first == epochs[0] and trace["first_decision"] == first,
             f"{policy} first-decision aliases differ")
    _require(len(_pairs(first["prepolicy_pairs"], "first pre-policy pairs")) >= 2,
             f"{policy} lacks competing feasible choices")
    dispatchable = [row for row in projection["agents"] if row["dispatchable"]]
    _require(len(dispatchable) == 4 and len(projection["transports"]) == 5,
             f"{policy} does not have the constrained four-agent/five-job frontier")

    flattened_committed = []
    proposal_identity = {}
    for epoch in epochs:
        label = f"{policy} epoch {epoch['epoch_id']}"
        prepolicy = _pairs(epoch["prepolicy_pairs"], f"{label} pre-policy")
        _require(len(prepolicy) == len(set(prepolicy)), f"{label} repeats a pre-policy pair")
        scores = _score_pairs(epoch["score_terms"], label)
        pruned = _pairs(epoch["policy_score_pruned_pairs"], f"{label} score-pruned")
        _require(set(scores).isdisjoint(pruned) and set(scores) | set(pruned) == set(prepolicy),
                 f"{label} score terms do not partition its pre-policy candidates")
        _require(epoch["policy_scored_edge_count"] == len(scores),
                 f"{label} scored-edge counter is wrong")
        proposed_rows = epoch["proposed_pairs"]
        proposed = [(row["agent_id"], row["job_id"]) for row in proposed_rows]
        _require(len(proposed) == len({aid for aid, _ in proposed})
                 == len({jid for _, jid in proposed}), f"{label} proposal is not one-to-one")
        _require(set(proposed) <= set(prepolicy) and set(proposed) <= set(scores),
                 f"{label} proposed a non-pre-policy or unscored pair")
        _require(_pairs(epoch["tie_keys"], f"{label} tie keys") == proposed,
                 f"{label} solver order differs from actual proposals")
        terms = epoch["score_terms"]
        score_digest = _digest([
            [[aid, jid], score] for (aid, jid), score in sorted(scores.items())
        ])
        _require(terms["policy_score_sha256"] == score_digest,
                 f"{label} policy score fingerprint differs from its actual scores")
        _require(epoch["solver_internal_pruned_pairs"] is None
                 and epoch["solver_internal_pruning_unavailable_reason"],
                 f"{label} fabricated a complete solver-internal rejection ledger")
        if policy == "strong_decoupled":
            _require(epoch["engine_coord_mode"] == "off"
                     and terms["decoupled_route_scorer"] == "BMFFJDispatcher"
                     and terms["decoupled_dispatcher"] == "DETA",
                     f"{label} strong-decoupled solver identity changed")
            _require(terms["decoupled_edge_scores"] == terms["policy_edge_scores"]
                     and terms["decoupled_score_sha256"] == terms["policy_score_sha256"],
                     f"{label} strong scores differ from the scores used for selection")
        elif policy == "h7_m0_bnb":
            _require(epoch["engine_coord_mode"] == "m0_bnb",
                     f"{label} H7 coordination identity changed")
            if proposed:
                _require(_pairs(terms["h7_repair_pairs"], "H7 repair") == proposed,
                         f"{label} H7 repair differs from actual selected pairs")
                _finite(terms["h7_f_before"], f"{label} H7 incumbent objective")
                _finite(terms["h7_f_after"], f"{label} H7 selected objective")
        else:
            _require(epoch["engine_coord_mode"] == "uok_rh",
                     f"{label} UOK coordination identity changed")
            if proposed:
                incumbent = _pairs(terms["uok_h7_incumbent_pairs"], f"{label} UOK incumbent")
                _require(incumbent == _pairs(terms["h7_repair_pairs"], f"{label} H7 repair"),
                         f"{label} UOK did not consume its exact traced H7 incumbent")
                _finite(terms["uok_incumbent_cost"], f"{label} UOK incumbent objective")
                _finite(terms["uok_chosen_cost"], f"{label} UOK selected objective")
                if terms["uok_improved"] is True:
                    _require(terms["uok_gate_reason"] == "ACCEPTED" and proposed != incumbent
                             and _finite(terms["uok_search_advantage"], f"{label} UOK advantage") > 0
                             and _finite(terms["uok_validation_lcb"], f"{label} UOK LCB") > 0,
                             f"{label} accepted UOK improvement lacks a consistent selected delta")
                else:
                    _require(terms["uok_improved"] is False and proposed == incumbent,
                             f"{label} unaccepted UOK search changed the incumbent selection")
        committed = _pairs(epoch["committed_pairs"], f"{label} committed")
        failed = _pairs(epoch["failed_pairs"], f"{label} failed")
        unattempted = _pairs(epoch["unattempted_pairs"], f"{label} unattempted")
        _require(not (set(committed) & set(failed) or set(committed) & set(unattempted)
                      or set(failed) & set(unattempted)), f"{label} outcome domains overlap")
        _require(set(committed) | set(failed) | set(unattempted) == set(proposed),
                 f"{label} proposal outcome was dropped")
        _require(epoch["delayed_invalidation"] is None,
                 f"{label} unexpectedly used delayed invalidation")
        flattened_committed.extend(committed)
        for row in proposed_rows:
            pair = (row["agent_id"], row["job_id"])
            identity = (row["leg_key"], row["wagon_id"], tuple(row["part_ids"]))
            previous = proposal_identity.setdefault(pair[1], identity)
            _require(previous == identity, f"{label} changed a job's physical identity")

    assigned = [(row["agent_id"], row["job_id"]) for row in case["assigned_events"]]
    _require(assigned == flattened_committed,
             f"{policy} issued pairs differ from actual assigned events")
    _require(len(assigned) == counters["committed_pairs"] == 18,
             f"{policy} does not have all 18 actual assignments")
    first_assigned = [row for row in case["assigned_events"]
                      if row["time_s"] == OBSERVATION_TICK_S]
    _require([(row["agent_id"], row["job_id"]) for row in first_assigned]
             == _pairs(first["committed_pairs"], "first committed"),
             f"{policy} first executed prefix differs from assigned events")

    receipts = trace["receipts"]
    _require(len(receipts) == counters["pickup_receipts"] + counters["delivery_receipts"] == 36,
             f"{policy} pickup/delivery trace is incomplete")
    receipt_by_key = {}
    for row in receipts:
        key = (row["job_id"], row["milestone"])
        _require(row["milestone"] in {"picked", "delivered"} and key not in receipt_by_key,
                 f"{policy} has a duplicate/unknown receipt")
        receipt_by_key[key] = row
    for assignment, pair in zip(case["assigned_events"], assigned, strict=True):
        picked = receipt_by_key.get((pair[1], "picked"))
        delivered = receipt_by_key.get((pair[1], "delivered"))
        _require(picked is not None and delivered is not None,
                 f"{policy} pair {pair} lacks pickup/delivery receipts")
        _require(picked["agent_id"] == delivered["agent_id"] == assignment["agent_id"] == pair[0],
                 f"{policy} receipt agent differs from issued agent for {pair}")
        _require(assignment["time_s"] <= picked["time_s"] <= delivered["time_s"],
                 f"{policy} receipt order is not causal for {pair}")
        for receipt in (picked, delivered):
            identity = (receipt["leg_key"], receipt["wagon_id"], tuple(receipt["part_ids"]))
            _require(identity == proposal_identity[pair[1]],
                     f"{policy} receipt identity differs from proposal for {pair}")

    physical = case["physical"]
    _require(physical["wagons_inducted"] == physical["wagons_completed"] == 1
             and physical["wagons_incomplete"] == 0, f"{policy} physical case did not close")
    _require(physical["expected_legs_count"] == physical["released_legs_count"]
             == physical["verified_agv_legs_count"] == 18
             and physical["agv_required_coverage_pct"] == 100.0,
             f"{policy} physical receipt counts are incomplete")
    _require(physical["physical_receipts"]["valid"] is True
             and not physical["physical_receipts"]["discrepancies"],
             f"{policy} independent physical receipt gate failed")
    _require(not physical["ownership_violations"] and not physical["genealogy_violations"]
             and not physical["unmatched_parts"], f"{policy} ownership/genealogy/domain unmatched")
    _require(physical["collisions"] == physical["exclusive_violations"]
             == physical["deadlocks"] == 0, f"{policy} safety gate failed")
    battery = physical["battery_acceptance"]
    _require(battery["enabled"] is True and battery["accepted"] is True
             and battery["trace_complete"] is True
             and battery["raw_reserve_breach_count"] == 0,
             f"{policy} R3 raw-energy acceptance failed")
    raw = physical["raw_energy_audit"]
    _require(raw["enabled"] is True and raw["accepted"] is True
             and raw["trace_complete"] is True and raw["raw_reserve_breach_count"] == 0
             and raw["integrity_error_count"] == 0 and raw["coverage"]["complete"] is True
             and raw["continuity"]["complete"] is True
             and raw["event_count"] == raw["ledger_event_count"] and raw["trace_sha256"],
             f"{policy} raw R3 audit is incomplete or contradictory")
    for agent in projection["agents"]:
        row = raw["per_agent"].get(str(agent["agent_id"]))
        _require(row is not None, f"{policy} raw energy is missing an agent")
        minimum = _finite(row["minimum_raw_energy_kwh"], f"{policy} raw energy minimum")
        reserve = _finite(row["reserve_energy_kwh"], f"{policy} raw energy reserve")
        _finite(row["minimum_raw_soc"], f"{policy} raw minimum SoC")
        _finite(row["minimum_time_s"], f"{policy} raw minimum time")
        _require(minimum >= reserve, f"{policy} raw minimum is below reserve")

    terminal = case["terminal_join"]
    for key in ("induction_s", "disassembly_start_s", "last_part_arrival_s",
                "assembly_start_s", "completed_s"):
        _finite(terminal[key], f"{policy} terminal {key}")
    starvation = terminal["starvation"]
    if starvation["observed"]:
        _require(starvation["cause"] == "assembly_join_blocked_by_exact_missing_return_leg"
                 and starvation["missing_leg_key"] and starvation["missing_part_ids"]
                 and starvation["outstanding_final_return_count"] == 1,
                 f"{policy} starvation lacks its exact physical cause")
        _require(starvation["assembly_queue_tokens_at_start"] == []
                 and starvation["assembly_active_tokens_at_start"] == [],
                 f"{policy} starvation interval was not an idle terminal join")
        _require(_finite(starvation["duration_s"], "join starvation") > 0
                 and starvation["end_s"] == terminal["last_part_arrival_s"],
                 f"{policy} starvation does not end at actual last-part arrival")
    else:
        _require(bool(starvation["unavailable_reason"]),
                 f"{policy} unavailable starvation proof lacks a reason")
    budgets = pre["solver_budgets"]
    if policy in {"h7_m0_bnb", "uok_rh"}:
        h7 = budgets["h7"]
        _require(h7 is not None and h7["max_evals"] == 256 and h7["max_seq_k"] == 8
                 and h7["deterministic_budget"] is True and h7["first_epoch_evals_used"] > 0
                 and budgets["h7_unavailable_reason"] is None,
                 f"{policy} deterministic H7 budget/entry evidence changed")
    else:
        _require(budgets["h7"] is None and budgets["h7_unavailable_reason"],
                 "strong-decoupled fabricated an H7 solver budget")
    _require(budgets["decision_latency_mode"] == "zero",
             f"{policy} decision timing mode changed")
    if policy == "uok_rh":
        uok = budgets["uok"]
        _require(uok is not None and uok["max_evals"] == 256
                 and uok["deterministic_budget"] is True
                 and uok["wall_clock_budget_active"] is False
                 and uok["enable_bay_guidance"] is False
                 and uok["first_epoch_evals_used"] > 0
                 and budgets["uok_unavailable_reason"] is None,
                 "UOK additional deterministic budget/entry evidence changed")
    else:
        _require(budgets["uok"] is None and budgets["uok_unavailable_reason"],
                 f"{policy} fabricated an additional UOK budget")


def _first_divergence(
    left: list[tuple[int, int]], right: list[tuple[int, int]],
) -> tuple[list[tuple[int, int]], dict[str, Any] | None, str | None]:
    """Compare one simultaneous commit batch, never its serialization order."""
    left_set, right_set = set(left), set(right)
    common = sorted(left_set & right_set)
    if left_set == right_set:
        return common, None, (
            "simultaneous committed action sets are identical; order-only differences are ignored"
        )
    return common, {
        "tick_s": OBSERVATION_TICK_S,
        "comparison_domain": "simultaneous committed pair sets; serialization order ignored",
        "left_only_pairs": _pair_lists(sorted(left_set - right_set)),
        "right_only_pairs": _pair_lists(sorted(right_set - left_set)),
        "left_only_unavailable_reason": (
            None if left_set - right_set else "left has no unique committed pair in this batch"
        ),
        "right_only_unavailable_reason": (
            None if right_set - left_set else "right has no unique committed pair in this batch"
        ),
    }, None


def _candidate_context(
    left: dict[str, Any], right: dict[str, Any], divergence: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build decision-time facts without treating a terminal wait as a cause."""
    left_first = left["preselection"]["first_decision"]
    right_first = right["preselection"]["first_decision"]
    proposals = left_first["proposed_pairs"] + right_first["proposed_pairs"]
    unique = {(row["agent_id"], row["job_id"]): row for row in proposals}
    projection_legs = {
        row["job_id"]: row for row in left["preselection"]["projection"]["transports"]
    }
    bay_state = left_first["score_terms"].get(
        "h7_bay_state", right_first["score_terms"].get("h7_bay_state"),
    )
    state_unavailable_reason = (
        None if bay_state is not None else
        "neither arm entered H7, so its policy-independent destination-state projection is unavailable"
    )

    def enrich(pair: tuple[int, int], side: str | None = None) -> dict[str, Any]:
        row = copy.deepcopy(unique[pair])
        leg = projection_legs[pair[1]]
        state = bay_state.get(str(pair[1])) if bay_state is not None else None
        row.update({
            "side": side,
            "last_kit": leg["last_kit"],
            "remaining_sibling_leg_keys": list(leg["remaining_sibling_leg_keys"]),
            "prepolicy_dest_starving_feature": state["dest_starving"] if state is not None else None,
            "prepolicy_destination_active": state["destination_active"] if state is not None else None,
            "prepolicy_destination_queued": state["destination_queued"] if state is not None else None,
            "prepolicy_state_unavailable_reason": None if state is not None else state_unavailable_reason,
        })
        return row

    shortest_cost = min(_finite(row["dispatch_cost_s"], "candidate dispatch cost")
                        for row in unique.values())
    shortest_pairs = sorted(
        pair for pair, row in unique.items()
        if _finite(row["dispatch_cost_s"], "candidate dispatch cost") == shortest_cost
    )
    shortest = enrich(shortest_pairs[0])
    left_committed = set(_pairs(left_first["committed_pairs"], "left first committed"))
    right_committed = set(_pairs(right_first["committed_pairs"], "right first committed"))
    divergent_candidates: list[dict[str, Any]] = []
    direct_alternatives: list[dict[str, Any]] = []
    direct_conflicts: list[dict[str, Any]] = []
    if divergence is not None:
        for side, key in (("left", "left_only_pairs"), ("right", "right_only_pairs")):
            for raw in divergence[key]:
                divergent_candidates.append(enrich((raw[0], raw[1]), side))
        left_only = left_committed - right_committed
        right_only = right_committed - left_committed
        for agent_id in sorted({aid for aid, _ in left_only | right_only}):
            for left_pair in sorted(pair for pair in left_only if pair[0] == agent_id):
                for right_pair in sorted(pair for pair in right_only if pair[0] == agent_id):
                    left_row = enrich(left_pair, "left")
                    right_row = enrich(right_pair, "right")
                    left_short = left_pair in shortest_pairs
                    right_short = right_pair in shortest_pairs
                    alternative = {
                        "resource": {"kind": "agent", "agent_id": agent_id},
                        "left_candidate": left_row,
                        "right_candidate": right_row,
                        "left_is_shortest": left_short,
                        "right_is_shortest": right_short,
                        "objective_short_vs_starvation_evidence": bool(
                            left_short != right_short
                            and bay_state is not None
                            and (
                                right_row["prepolicy_dest_starving_feature"] is True if left_short
                                else left_row["prepolicy_dest_starving_feature"] is True
                            )
                        ),
                    }
                    direct_alternatives.append(alternative)
                    if alternative["objective_short_vs_starvation_evidence"]:
                        direct_conflicts.append(alternative)
    return {
        "shortest_actual_proposed_candidate": shortest,
        "shortest_candidate_pairs": _pair_lists(shortest_pairs),
        "shortest_dispatch_cost_s": shortest_cost,
        "shortest_committed_by": [
            policy for policy, committed in (
                (left["policy"], left_committed), (right["policy"], right_committed),
            ) if shortest_pairs[0] in committed
        ],
        "divergent_candidate": divergent_candidates[0] if divergent_candidates else None,
        "divergent_candidate_unavailable_reason": (
            None if divergent_candidates else "no unique first-tick committed candidate"
        ),
        "divergent_candidates": divergent_candidates,
        "direct_same_resource_competing_alternatives": direct_alternatives,
        "direct_same_resource_competing_alternatives_unavailable_reason": (
            None if direct_alternatives else
            "the committed delta has no opposing left/right alternatives on the same agent resource"
        ),
        "direct_short_vs_starvation_conflicts": direct_conflicts,
        "direct_short_vs_starvation_conflicts_unavailable_reason": (
            None if direct_conflicts else
            "no executed same-agent alternative pairs the shortest candidate with an objectively "
            "starvation-facing downstream candidate"
        ),
        "prepolicy_state_unavailable_reason": state_unavailable_reason,
        "last_kit_candidates": [{
            "job_id": leg["job_id"], "leg_key": leg["leg_key"],
            "remaining_sibling_leg_keys": leg["remaining_sibling_leg_keys"],
        } for leg in projection_legs.values() if leg["last_kit"]],
        "interpretation": (
            "Candidate costs and destination state are decision-time facts only. A short-versus-"
            "starvation mechanism additionally requires opposing executed alternatives on the same "
            "agent; realized terminal-join waiting alone is not mechanism or outcome-causality proof."
        ),
    }


def compare_policy_cases(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    """Validate A/B evidence, then compare execution without ranking either arm."""
    _validate_case(left)
    _validate_case(right)
    left_first = left["preselection"]["first_decision"]
    right_first = right["preselection"]["first_decision"]
    _require(left["frozen_exogenous_input"] == right["frozen_exogenous_input"]
             and left["effective_r3_config"] == right["effective_r3_config"],
             "A/B exogenous or effective R3 configuration differs")
    _require(left["preselection"]["projection"] == right["preselection"]["projection"],
             "A/B physical preselection projections differ")
    for key in ("input_sha256", "prepolicy_edge_sha256", "prepolicy_pairs"):
        _require(left_first[key] == right_first[key], f"A/B {key} differs before policy choice")
    # Scores remain policy-internal: aligned physical inputs do not imply that
    # BMF-FJ, H7, and UOK objectives are numerically comparable.
    policies = {left["policy"], right["policy"]}
    if policies == {"h7_m0_bnb", "uok_rh"}:
        left_h7 = {key: value for key, value in left_first["score_terms"].items()
                   if key.startswith("h7_")}
        right_h7 = {key: value for key, value in right_first["score_terms"].items()
                    if key.startswith("h7_")}
        _require(left_h7 == right_h7, "A/B shared H7 incumbent terms differ")
        _require(left["preselection"]["solver_budgets"]["h7"]
                 == right["preselection"]["solver_budgets"]["h7"],
                 "A/B shared deterministic H7 warm-start budget differs")

    left_actions = _pairs(left_first["committed_pairs"], "left first committed")
    right_actions = _pairs(right_first["committed_pairs"], "right first committed")
    common, divergence, unavailable_reason = _first_divergence(left_actions, right_actions)
    execution_difference = divergence is not None
    score_attribution = False
    attribution_reason = "the two arms do not contain both H7 and UOK-RH"
    attribution: dict[str, Any] = {
        "observed": False,
        "kind": None,
        "reason": attribution_reason,
        "uok_search_advantage": None,
        "uok_validation_lcb": None,
    }
    if policies == {"h7_m0_bnb", "uok_rh"}:
        h7_case = left if left["policy"] == "h7_m0_bnb" else right
        uok_case = left if left["policy"] == "uok_rh" else right
        uok_first = uok_case["preselection"]["first_decision"]
        uok_terms = uok_first["score_terms"]
        incumbent = _pairs(uok_terms["uok_h7_incumbent_pairs"], "UOK H7 incumbent")
        h7_proposals = [
            (row["agent_id"], row["job_id"])
            for row in h7_case["preselection"]["first_decision"]["proposed_pairs"]
        ]
        uok_proposals = [
            (row["agent_id"], row["job_id"]) for row in uok_first["proposed_pairs"]
        ]
        _require(incumbent == h7_proposals,
                 "UOK incumbent differs from the exact separately executed H7 selection")
        solver_delta = (
            uok_proposals != incumbent
            and uok_terms["uok_improved"] is True
            and uok_terms["uok_gate_reason"] == "ACCEPTED"
            and _finite(uok_terms["uok_search_advantage"], "UOK search advantage") > 0
            and _finite(uok_terms["uok_validation_lcb"], "UOK validation LCB") > 0
        )
        score_attribution = bool(execution_difference and solver_delta)
        attribution = {
            "observed": score_attribution,
            "kind": "accepted_uok_score_delta_reached_execution" if score_attribution else None,
            "reason": (
                None if score_attribution else
                "no execution difference" if not execution_difference else
                "the executed delta does not match an accepted UOK improvement over its exact H7 incumbent"
            ),
            "uok_search_advantage": uok_terms["uok_search_advantage"],
            "uok_validation_lcb": uok_terms["uok_validation_lcb"],
            "exact_h7_incumbent_pairs": _pair_lists(incumbent),
            "h7_selected_pairs": _pair_lists(h7_proposals),
            "uok_selected_pairs": _pair_lists(uok_proposals),
            "h7_first_committed_pairs": h7_case["preselection"]["first_decision"]["committed_pairs"],
            "uok_first_committed_pairs": uok_first["committed_pairs"],
            "receipt_chain": (
                "Both selections were checked against actual assigned events, per-pair pickup/"
                "delivery receipts, agents, leg keys, wagon ids, and physical part serials."
            ),
            "proof_scope": (
                "Attribution is to the recorded solver score/gate and resulting action; "
                "it is not a physical joint-optimality or superiority proof."
            ),
        }

    downstream_observable = all(
        case["terminal_join"]["starvation"]["observed"] for case in (left, right)
    )
    candidate_context = _candidate_context(left, right, divergence)
    direct_alternatives = bool(candidate_context["direct_same_resource_competing_alternatives"])
    direct_conflicts = bool(candidate_context["direct_short_vs_starvation_conflicts"])
    execution_identifiable = execution_difference
    mechanism_identifiable = bool(
        execution_identifiable and direct_alternatives and direct_conflicts and downstream_observable
    )
    if mechanism_identifiable:
        status = "identified"
        reason = (
            "opposing same-agent shortest/starvation-facing selections and exact downstream "
            "observations support the intended decision mechanism, without establishing outcome causality"
        )
    elif not execution_identifiable:
        status = "inconclusive"
        reason = unavailable_reason
    elif not direct_alternatives:
        status = "inconclusive"
        reason = candidate_context["direct_same_resource_competing_alternatives_unavailable_reason"]
    elif not direct_conflicts:
        status = "inconclusive"
        reason = candidate_context["direct_short_vs_starvation_conflicts_unavailable_reason"]
    else:
        status = "inconclusive"
        reason = "direct decision alternatives exist, but exact downstream starvation evidence is unavailable"
    execution_reason = (
        None if execution_identifiable else unavailable_reason
    )
    left_terminal = left["terminal_join"]
    right_terminal = right["terminal_join"]
    production_differences = {
        "right_minus_left": {
            "last_part_arrival_s": right_terminal["last_part_arrival_s"]
            - left_terminal["last_part_arrival_s"],
            "assembly_start_s": right_terminal["assembly_start_s"]
            - left_terminal["assembly_start_s"],
            "completed_s": right_terminal["completed_s"] - left_terminal["completed_s"],
            "join_starvation_s": (
                right_terminal["starvation"]["duration_s"]
                - left_terminal["starvation"]["duration_s"]
                if downstream_observable else None
            ),
            "join_starvation_unavailable_reason": (
                None if downstream_observable else "exact starvation interval unavailable in at least one arm"
            ),
        },
        "interpretation": "Observed single-case contrast only; no winner, ranking, or generalization.",
    }
    return {
        "evidence_valid": True,
        "status": status,
        "identifiable": mechanism_identifiable,
        "mechanism_identifiable": mechanism_identifiable,
        "reason": reason,
        "execution_identification": {
            "status": "identified" if execution_identifiable else "inconclusive",
            "identifiable": execution_identifiable,
            "reason": execution_reason,
            "scope": (
                "Order-independent difference between actual simultaneous committed pair sets, "
                "with each arm's policy-specific score-to-selection-to-receipt chain validated."
            ),
        },
        "intended_mechanism": {
            "claim": "shortest-candidate selection versus downstream-starvation relief",
            "status": status,
            "identifiable": mechanism_identifiable,
            "reason": reason,
            "causal_outcome_claim": False,
        },
        "gates": {
            "ab_raw_energy_and_receipts": True,
            "complete_bounded_traces": True,
            "matched_exogenous_and_first_tick_physical_domain": True,
            "per_policy_score_to_action_and_receipt_chains": True,
            "execution_difference": execution_difference,
            "execution_identified": execution_identifiable,
            "score_attribution": score_attribution,
            "direct_same_resource_competing_alternatives": direct_alternatives,
            "objective_short_vs_starvation_evidence": direct_conflicts,
            "downstream_starvation_observable": downstream_observable,
            "intended_mechanism_identified": mechanism_identifiable,
        },
        "left_policy": left["policy"],
        "right_policy": right["policy"],
        "left_first_committed_pairs": _pair_lists(left_actions),
        "right_first_committed_pairs": _pair_lists(right_actions),
        "common_committed_pairs": _pair_lists(common),
        "common_committed_pair_count": len(common),
        "first_execution_divergence": divergence,
        "first_execution_divergence_unavailable_reason": unavailable_reason,
        "score_attribution_evidence": attribution,
        "candidate_context": candidate_context,
        "policy_internal_scores": {
            case["policy"]: {
                "route_scorer": case["preselection"]["first_decision"]["score_terms"][
                    "policy_route_scorer"
                ],
                "route_score_sha256": case["preselection"]["first_decision"]["score_terms"][
                    "policy_score_sha256"
                ],
                "comparison_rule": "retained separately; not required to equal another scorer's values",
            } for case in (left, right)
        },
        "production_differences": production_differences,
        "unmatched_domains": [{
            "domain": "bay_choice_and_production_FIFO",
            "matched": False,
            "reason": (
                "Both arms retain the driver's fixed production FIFO and disable bay guidance; "
                "this audit compares transport execution only and does not identify bay-policy effects."
            ),
        }],
        "proof_gaps": [
            "H7's reported sequencing optimality applies only to its surrogate, not physical joint optimality.",
            "UOK's accepted validation advantage is not a global optimality certificate.",
            "DETA exposes selected pairs and outcomes, not a complete pair-level internal rejection ledger.",
            "Terminal join waiting and a shared shortest commit do not prove a short-versus-starvation conflict.",
            "Observed production contrasts are not outcome causality, policy ranks, or generalization.",
        ],
    }


def run_development_case() -> dict[str, Any]:
    """Run the authored three-arm case and return complete finite JSON evidence."""
    arms = {policy: _execute_arm(policy) for policy in ARMS}
    pairwise = {
        f"{left}__{right}": compare_policy_cases(arms[left], arms[right])
        for left, right in combinations(ARMS, 2)
    }
    comparison = pairwise["h7_m0_bnb__uok_rh"]
    first_tick = {
        "tick_s": OBSERVATION_TICK_S,
        "physical_domain_equal": True,
        "input_sha256": arms[ARMS[0]]["preselection"]["first_decision"]["input_sha256"],
        "prepolicy_edge_sha256": arms[ARMS[0]]["preselection"]["first_decision"][
            "prepolicy_edge_sha256"
        ],
        "prepolicy_pairs": arms[ARMS[0]]["preselection"]["first_decision"]["prepolicy_pairs"],
        "executed_actions": {
            policy: case["preselection"]["first_decision"]["committed_pairs"]
            for policy, case in arms.items()
        },
        "policy_score_fingerprints_retained_separately": {
            policy: case["preselection"]["first_decision"]["score_terms"]["policy_score_sha256"]
            for policy, case in arms.items()
        },
        "acceptance_and_receipt_checks_passed": {policy: True for policy in ARMS},
        "ordering_rule": "simultaneous commits are compared as sets, never as serialized sequences",
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "development_only": True,
        "evidence_valid": True,
        "case_kind": "single_case_execution_identifiability_not_a_benchmark",
        "status": comparison["status"],
        "identifiable": comparison["identifiable"],
        "reason": comparison["reason"],
        "arms": arms,
        "first_tick_alignment": first_tick,
        "comparison": comparison,
        "pairwise_comparisons": pairwise,
        "timing_limitations": [
            "All three arms use zero simulated decision latency; solver wall time is not added to the physical clock.",
            "H7 uses deterministic max_evals=256 and max_seq_k=8; UOK runs that same H7 warm start before its additional search.",
            "UOK additionally uses deterministic_budget=True and max_evals=256; its configured 100 ms wall budget is inactive.",
            "Strong-decoupled enters neither H7 nor UOK and retains its existing DETA/BMF-FJ dispatch path.",
            "No solver-time parity, wall-clock acceptance, ranking, or outcome-causality claim is made.",
        ],
    }


def summary(report: dict[str, Any]) -> dict[str, Any]:
    """Compact reproducible CLI view; full evidence remains available by default."""
    return {
        "schema_version": report["schema_version"],
        "development_only": True,
        "case_kind": report["case_kind"],
        "evidence_valid": report["evidence_valid"],
        "status": report["status"],
        "identifiable": report["identifiable"],
        "reason": report["reason"],
        "frozen_exogenous_sha256": report["arms"][ARMS[0]]["frozen_exogenous_sha256"],
        "first_tick_alignment": report["first_tick_alignment"],
        "comparison": report["comparison"],
        "pairwise_comparisons": report["pairwise_comparisons"],
        "arm_summaries": {
            policy: {
                "raw_energy_acceptance": case["physical"]["battery_acceptance"],
                "raw_energy_minima": {
                    agent: {
                        key: row[key] for key in (
                            "minimum_raw_energy_kwh", "minimum_raw_soc",
                            "minimum_time_s", "reserve_energy_kwh",
                        )
                    }
                    for agent, row in case["physical"]["raw_energy_audit"]["per_agent"].items()
                },
                "receipt_counts": {
                    "committed_pairs": case["trace"]["counters"]["committed_pairs"],
                    "pickup_receipts": case["trace"]["counters"]["pickup_receipts"],
                    "delivery_receipts": case["trace"]["counters"]["delivery_receipts"],
                    "decision_traces_omitted": case["trace"]["decision_traces_omitted"],
                    "receipt_traces_omitted": case["trace"]["receipt_traces_omitted"],
                },
                "terminal_join": case["terminal_join"],
                "solver_budgets": case["preselection"]["solver_budgets"],
            }
            for policy, case in report["arms"].items()
        },
        "timing_limitations": report["timing_limitations"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", action="store_true", help="omit full epoch/receipt evidence")
    args = parser.parse_args(argv)
    try:
        report = run_development_case()
        payload = summary(report) if args.summary else report
        print(json.dumps(payload, sort_keys=True, indent=2, allow_nan=False))
        # Inconclusive mechanism evidence is a valid result, not malformed input.
        return 0
    except EvidenceError as exc:
        print(json.dumps({
            "schema_version": SCHEMA_VERSION,
            "development_only": True,
            "status": "invalid",
            "identifiable": False,
            "reason": str(exc),
        }, sort_keys=True, indent=2, allow_nan=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
