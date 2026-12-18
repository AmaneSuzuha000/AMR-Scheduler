"""Development-only six-row control for physical/production policy composition.

The fixed two-wagon contention fixture crosses three existing transport policies
with two existing production queue rules.  It is a single-worker factorial
control for a later integrated solver, not a benchmark, ranking, joint-optimality
certificate, or actuation path.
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
from amr_sched.unified_runtime.production_frontier import MATERIAL_STAGES  # noqa: E402
from amr_sched.unified_runtime.r3_runtime import R3Config  # noqa: E402
from amr_sched.unified_runtime.scenario_loader import load_scenario  # noqa: E402

SCHEMA_VERSION = "stage-i-combined-execution/1"
CASE_SCHEMA_VERSION = "stage-i-combined-execution-case/1"
POLICIES = ("strong_decoupled", "h7_m0_bnb", "uok_rh")
ORDER_MODES = ("coalesced_fifo", "shortest_eligible")
DECISION_TRACE_LIMIT = 128
RECEIPT_TRACE_LIMIT = 256
FROZEN_EXOGENOUS_INPUT: dict[str, Any] = {
    "scenario_id": "Workshop-F-100v2",
    "workload": {
        "background": [],
        "wagons": [
            {"id": 0, "release_s": 0, "disassembly_s": 600,
             "service_s": [300, 300, 300, 300], "assembly_s": 600},
            {"id": 1, "release_s": 0, "disassembly_s": 60,
             "service_s": [300, 300, 300, 300], "assembly_s": 600},
        ],
    },
    "config": {
        "batching_contract": "single_part",
        "process_topology_mode": "nested_blocks",
        "timing_profile": "F1_default",
        "shift_hours": 24,
        "enable_wms_strict": True,
        "enable_r3_charging": True,
        "bay_capacities": {"disassembly": 1},
        "fleet_size": 4,
        "fleet_mix_override": None,
        "horizon_s": 30000,
        "seed": 20261217,
        "decision_latency_mode": "zero",
        "decision_latency_s": 0.0,
        "enable_combined_execution": True,
    },
    "r3_config": R3Config(enabled=True, h4_energy_audit=True).as_record(),
    "worker_count": 1,
}


class EvidenceError(ValueError):
    """Combined execution evidence is incomplete or outside its legitimate domain."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise EvidenceError(message)


def _canonical(value: Any) -> str:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError, OverflowError) as exc:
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


def _pair_lists(values: Any) -> list[list[int]]:
    return [[aid, jid] for aid, jid in sorted(values)]


def _row_id(policy: str, order_mode: str) -> str:
    return f"{policy}/{order_mode}"


def contention_workload() -> Workload:
    """Return the prior production-frontier contention fixture without searching cases."""
    return Workload(tuple(
        WagonSpec(
            row["id"], row["release_s"], row["disassembly_s"],
            tuple(row["service_s"]), row["assembly_s"],
        )
        for row in FROZEN_EXOGENOUS_INPUT["workload"]["wagons"]
    ))


def combined_config(policy: str, order_mode: str) -> Physical9PartConfig:
    _require(policy in POLICIES, f"Unsupported combined policy {policy!r}")
    _require(order_mode in ORDER_MODES, f"Unsupported combined order mode {order_mode!r}")
    return Physical9PartConfig(
        physical_policy=policy,
        production_order_mode=order_mode,
        r3_config=R3Config(enabled=True, h4_energy_audit=True),
        **FROZEN_EXOGENOUS_INPUT["config"],
    )


def _production_domain(proposal: Any) -> dict[str, Any]:
    frontier = proposal.frontier
    return {
        "now_s": frontier.now_s,
        "production_revision": frontier.production_revision,
        "queue_digest": frontier.queue_digest,
        "wms_revision": frontier.wms_revision,
        "orders": {stage: list(tokens) for stage, tokens in frontier.orders.items()},
        "identities": {
            token: asdict(identity) for token, identity in frontier.identities.items()
        },
        "readiness": {
            token: asdict(readiness) for token, readiness in frontier.readiness.items()
        },
        "capacities": dict(frontier.capacities),
        "active": {
            stage: dict(tokens) for stage, tokens in frontier.active.items()
        },
        "committed_tokens": sorted(frontier.committed_tokens),
        "calendar_open": frontier.calendar_open,
        "next_open_s": frontier.next_open_s,
    }


def _transport_domain(epoch: dict[str, Any]) -> dict[str, Any]:
    return {
        "now_s": epoch["now_s"],
        "input_sha256": epoch["input_sha256"],
        "prepolicy_edge_sha256": epoch["prepolicy_edge_sha256"],
        "prepolicy_pairs": _pair_lists(_pairs(epoch["prepolicy_pairs"], "prepolicy pairs")),
        "eligible_edge_count": epoch["eligible_edge_count"],
    }


def execute_case(policy: str, order_mode: str) -> dict[str, Any]:
    """Execute one row with observers that never alter a choice or its return value."""
    config = combined_config(policy, order_mode)
    driver = _Physical9PartDriver(
        load_scenario(FROZEN_EXOGENOUS_INPUT["scenario_id"]), contention_workload(), config,
    )
    bridge = driver._physical_policy_bridge
    _require(bridge is not None, f"{policy} did not attach its physical bridge")
    bridge.decision_trace_limit = DECISION_TRACE_LIMIT
    bridge.receipt_trace_limit = RECEIPT_TRACE_LIMIT
    first_production: dict[str, Any] = {}
    projection_digests: list[str] = []
    receipt_reviews = 0
    real_apply = driver._apply_production_order
    real_review = driver._review_and_pump

    def observe_apply(proposal: Any, decision: dict[str, Any]) -> Any:
        if not first_production:
            first_production.update(_production_domain(proposal))
        return real_apply(proposal, decision)

    def observe_review() -> Any:
        nonlocal receipt_reviews
        _require(
            driver.log_cursor == len(driver.engine.event_log),
            "production review preceded same-tick receipt consumption",
        )
        _require(not driver.engine.dirty, "production review preceded engine settlement")
        _require(
            not driver.engine.events or driver.engine.events[0][0] > driver.engine.now,
            "production review preceded a due same-tick event",
        )
        production_review = driver._pump_requested
        result = real_review()
        if production_review:
            view = driver.physical_projection()
            payload = view.to_dict()
            view.to_causal_shop_snapshot()
            _require(
                all(resource for resource in payload["calendar_bookings"]),
                "projection contains an empty resource identity",
            )
            projection_digests.append(_digest(payload))
        receipt_reviews += 1
        return result

    driver._apply_production_order = observe_apply
    driver._review_and_pump = observe_review
    try:
        report = driver.run()
    finally:
        driver._apply_production_order = real_apply
        driver._review_and_pump = real_review
    physical = report.to_dict()
    production_trace = physical["production_order_trace"]
    policy_trace = physical["physical_policy_trace"]
    _require(production_trace["decisions"], f"{policy}/{order_mode} has no production decision")
    _require(policy_trace["decision_epochs"], f"{policy}/{order_mode} has no transport decision")
    operations = [
        {
            "token": operation.token,
            "wagon_id": operation.wagon_id,
            "stage": operation.stage,
            "part_ids": list(operation.part_ids),
            "facility": operation.facility,
            "duration_s": operation.duration_s,
            "started_s": operation.started_s,
            "finished_s": operation.finished_s,
        }
        for operation in sorted(driver.operations.values(), key=lambda row: row.token)
    ]
    assigned_events = [
        {"time_s": float(row[0]), "job_id": int(row[2]), "agent_id": int(row[3])}
        for row in driver.engine.event_log if len(row) == 4 and row[1] == "assigned"
    ]
    case = {
        "schema_version": CASE_SCHEMA_VERSION,
        "development_only": True,
        "row_id": _row_id(policy, order_mode),
        "policy": policy,
        "production_order_mode": order_mode,
        "frozen_exogenous_input": copy.deepcopy(FROZEN_EXOGENOUS_INPUT),
        "exogenous_sha256": _digest(FROZEN_EXOGENOUS_INPUT),
        "first_production_domain": first_production,
        "first_production_decision": copy.deepcopy(production_trace["decisions"][0]),
        "first_transport_domain": _transport_domain(policy_trace["decision_epochs"][0]),
        "effective_domain": {
            "bay_capacities": dict(sorted(driver.capacities.items())),
            "fleet": [
                {"agent_id": agent.id, "vehicle_class": agent.vehicle.name}
                for agent in sorted(driver.engine.agents, key=lambda row: row.id)
            ],
            "engine_coord_mode": driver.engine.unified_coord_mode,
            "rolling_policy_fleet_override": False,
            "decision_latency_mode": driver.engine.decision_latency_mode,
            "decision_latency_s": driver.engine.decision_latency_s,
            "bay_guidance_enabled": policy_trace["bay_guidance_enabled"],
            "single_part": config.batching_contract == "single_part",
            "nested_blocks": config.process_topology_mode == "nested_blocks",
            "strict_wms": config.enable_wms_strict,
        },
        "operations": operations,
        "assigned_events": assigned_events,
        "projection_observation_count": len(projection_digests),
        "projection_digest_chain_sha256": _digest(projection_digests),
        "receipt_ordered_review_count": receipt_reviews,
        "physical_report": physical,
        "physical_actuation_enabled": False,
    }
    validate_case(case)
    return case


def validate_case(case: dict[str, Any]) -> None:
    """Check closure, actual ordering, resource leases, raw energy, and complete traces."""
    _canonical(case)
    _require(case.get("schema_version") == CASE_SCHEMA_VERSION, "Unknown combined case schema")
    policy = case.get("policy")
    mode = case.get("production_order_mode")
    label = f"{policy}/{mode}"
    _require(policy in POLICIES and mode in ORDER_MODES, f"Invalid row identity {label}")
    _require(case.get("row_id") == _row_id(policy, mode), "Combined row identity drifted")
    _require(case.get("frozen_exogenous_input") == FROZEN_EXOGENOUS_INPUT,
             f"{label} changed the fixed exogenous fixture")
    _require(case.get("exogenous_sha256") == _digest(FROZEN_EXOGENOUS_INPUT),
             f"{label} exogenous fingerprint is invalid")
    _require(case.get("physical_actuation_enabled") is False, "Physical actuation was enabled")
    domain = case["effective_domain"]
    _require(domain["fleet"] == sorted(domain["fleet"], key=lambda row: row["agent_id"])
             and len(domain["fleet"]) == 4, f"{label} exogenous fleet changed")
    _require(domain["bay_capacities"]["disassembly"] == 1
             and domain["rolling_policy_fleet_override"] is False
             and domain["decision_latency_mode"] == "zero"
             and domain["decision_latency_s"] == 0.0
             and domain["bay_guidance_enabled"] is False
             and domain["single_part"] and domain["nested_blocks"] and domain["strict_wms"],
             f"{label} effective permissions or supported modes changed")

    physical = case["physical_report"]
    _require(physical["wagons_inducted"] == physical["wagons_completed"] == 2
             and physical["wagons_incomplete"] == 0, f"{label} did not close two real wagons")
    _require(physical["expected_legs_count"] == physical["released_legs_count"]
             == physical["verified_agv_legs_count"] == 36
             and physical["agv_required_coverage_pct"] == 100.0,
             f"{label} physical receipt counts are incomplete")
    _require(physical["physical_receipts"]["valid"] is True
             and not physical["physical_receipts"]["discrepancies"],
             f"{label} independent physical receipts are invalid")
    _require(not physical["ownership_violations"] and not physical["genealogy_violations"]
             and not physical["unmatched_parts"] and physical["collisions"] == 0
             and physical["exclusive_violations"] == 0 and physical["deadlocks"] == 0,
             f"{label} acquired custody, resource, or liveness violations")
    _require(physical["wms_deducted_consumables"]
             == {"bearing": 8, "seal": 8, "brake_shoe": 8},
             f"{label} strict material accounting changed")
    battery = physical["battery_acceptance"]
    _require(battery["enabled"] and battery["accepted"] and battery["trace_complete"]
             and battery["raw_reserve_breach_count"] == 0,
             f"{label} raw-energy acceptance failed")
    raw = physical["battery_summary"]["h4_energy_audit"]
    _require(raw["enabled"] and raw["accepted"] and raw["trace_complete"]
             and raw["raw_reserve_breach_count"] == 0 and raw["integrity_error_count"] == 0
             and raw["coverage"]["complete"] and raw["continuity"]["complete"]
             and raw["event_count"] == raw["ledger_event_count"] and raw["trace_sha256"],
             f"{label} raw-energy audit is incomplete")
    for agent in domain["fleet"]:
        row = raw["per_agent"].get(str(agent["agent_id"]))
        _require(row is not None, f"{label} raw energy lost an agent")
        minimum = _finite(row["minimum_raw_energy_kwh"], f"{label} raw minimum")
        reserve = _finite(row["reserve_energy_kwh"], f"{label} raw reserve")
        _finite(row["minimum_raw_soc"], f"{label} raw minimum SoC")
        _require(minimum >= reserve, f"{label} raw energy crossed reserve")

    trace = physical["physical_policy_trace"]
    _require(trace["selected_policy"] == trace["effective_policy"] == policy
             and trace["decision_trace_limit"] == DECISION_TRACE_LIMIT
             and trace["receipt_trace_limit"] == RECEIPT_TRACE_LIMIT
             and trace["decision_traces_omitted"] == trace["receipt_traces_omitted"] == 0
             and trace["bay_guidance_enabled"] is False,
             f"{label} policy identity, bay guidance, or bounded traces changed")
    counters = trace["counters"]
    _require(len(trace["decision_epochs"]) == counters["proposed_epochs"]
             and counters["committed_pairs"] == 36
             and counters["pickup_receipts"] == counters["delivery_receipts"] == 36
             and len(trace["receipts"]) == 72, f"{label} policy trace is incomplete")
    committed = [
        pair for epoch in trace["decision_epochs"]
        for pair in _pairs(epoch["committed_pairs"], f"{label} committed pairs")
    ]
    assigned = [(row["agent_id"], row["job_id"]) for row in case["assigned_events"]]
    _require(assigned == committed and len(assigned) == 36,
             f"{label} issued assignments differ from actual engine events")
    receipt_keys = {(row["job_id"], row["milestone"], row["agent_id"])
                    for row in trace["receipts"]}
    for aid, jid in assigned:
        _require((jid, "picked", aid) in receipt_keys
                 and (jid, "delivered", aid) in receipt_keys,
                 f"{label} assignment {aid}/{jid} lacks closed same-agent receipts")

    production = physical["production_order_trace"]
    _require(production["mode"] == mode and not production["rejections"],
             f"{label} production mode or rejection ledger drifted")
    operations = {row["token"]: row for row in case["operations"]}
    actual = production["operations"]
    _require(len(operations) == len(actual) == 30 and set(operations) == set(actual),
             f"{label} does not have all 30 actual operation identities")
    starts_by_generation: dict[int, set[str]] = {}
    for decision in production["decisions"]:
        generation = decision["generation"]
        _require(decision["applied"] is True and decision["source"] == "coalesced_review",
                 f"{label} has an unapplied or non-coalesced decision")
        _finite(decision["decision_now_s"], f"{label} decision time")
        _require(set(decision["fifo_orders"]) == set(decision["selected_orders"]),
                 f"{label} decision queue stage identities differ")
        _require(all(stage not in decision["fifo_orders"]
                     or decision["fifo_orders"][stage] == decision["selected_orders"][stage]
                     for stage in MATERIAL_STAGES),
                 f"{label} changed material-stage FIFO")
        starts_by_generation[generation] = set(decision["started_tokens"])
    intervals: dict[tuple[str, str], list[tuple[float, float, str]]] = {}
    for token, row in actual.items():
        start = _finite(row["actual_start_s"], f"{token} actual start")
        finish = _finite(row["actual_finish_s"], f"{token} actual finish")
        _require(finish >= start and row["bay_slot"].startswith(f"bay:{operations[token]['stage']}:"),
                 f"{token} actual timing or bay identity is invalid")
        _require(start == operations[token]["started_s"]
                 and finish == operations[token]["finished_s"],
                 f"{token} driver and trace timestamps differ")
        generation = row["choice_generation"]
        _require(type(generation) is int and token in starts_by_generation.get(generation, set()),
                 f"{token} lacks its coalesced choice generation")
        key = operations[token]["stage"], row["bay_slot"]
        intervals.setdefault(key, []).append((start, finish, token))
    for (stage, slot), rows in intervals.items():
        rows.sort()
        for previous, following in zip(rows, rows[1:]):
            _require(previous[1] <= following[0],
                     f"{label} overlaps committed {stage}/{slot} operations")
    disassembly = sorted(
        (row for row in case["operations"] if row["stage"] == "disassembly"),
        key=lambda row: (row["started_s"], row["token"]),
    )
    expected_tokens = (["W00000:disassembly:0", "W00001:disassembly:1"]
                       if mode == "coalesced_fifo" else
                       ["W00001:disassembly:1", "W00000:disassembly:0"])
    _require([row["token"] for row in disassembly] == expected_tokens,
             f"{label} did not execute its stable queue oracle")
    expected_records = ([(0.0, 600.0), (600.0, 660.0)] if mode == "coalesced_fifo"
                        else [(60.0, 660.0), (0.0, 60.0)])
    _require([(row["disassembly_start_s"], row["disassembly_end_s"])
              for row in physical["wagon_records"]] == expected_records,
             f"{label} actual start/finish sequence changed")
    _require(case["first_production_domain"]["now_s"] == 0.0
             and case["first_production_decision"]["decision_now_s"] == 0.0
             and case["projection_observation_count"] > 0
             and case["receipt_ordered_review_count"] >= case["projection_observation_count"],
             f"{label} lacks initial production or receipt-ordered projection evidence")


def compare_cases(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    """Compare only a single factor on its matched pre-intervention domain."""
    validate_case(left)
    validate_case(right)
    _require(left["exogenous_sha256"] == right["exogenous_sha256"],
             "Cross-case exogenous identity differs")
    left_permissions = {
        key: value for key, value in left["effective_domain"].items() if key != "engine_coord_mode"
    }
    right_permissions = {
        key: value for key, value in right["effective_domain"].items() if key != "engine_coord_mode"
    }
    _require(left_permissions == right_permissions, "Cross-case fleet/bay permissions differ")
    same_policy = left["policy"] == right["policy"]
    same_mode = left["production_order_mode"] == right["production_order_mode"]
    production_domain_equal = (
        left["first_production_domain"] == right["first_production_domain"]
    )
    transport_domain_equal = left["first_transport_domain"] == right["first_transport_domain"]
    left_orders = left["first_production_decision"]["selected_orders"]
    right_orders = right["first_production_decision"]["selected_orders"]
    order_changed = left_orders != right_orders
    left_actions = set(_pairs(left["physical_report"]["physical_policy_trace"]
                              ["decision_epochs"][0]["committed_pairs"], "left first commits"))
    right_actions = set(_pairs(right["physical_report"]["physical_policy_trace"]
                               ["decision_epochs"][0]["committed_pairs"], "right first commits"))
    common = {
        "left_row_id": left["row_id"], "right_row_id": right["row_id"],
        "exogenous_matched": True,
        "production_domain_equal": production_domain_equal,
        "transport_domain_equal": transport_domain_equal,
        "production_order_changed": order_changed,
        "first_assignment_divergence": None,
        "true_assignment_divergence": False,
        "ordering_caused_endogenous_divergence": False,
        "joint_optimality_claim": False,
    }
    if same_policy and same_mode:
        _require(production_domain_equal and transport_domain_equal and not order_changed,
                 "Replay lost its matched production or transport domain")
        status = "valid_same_assignment" if left_actions == right_actions else "valid_assignment_divergence"
        true_difference = left_actions != right_actions
    elif same_mode:
        _require(production_domain_equal and not order_changed and transport_domain_equal,
                 "Cross-policy comparison left its same-queue legitimate domain")
        status = "valid_assignment_divergence" if left_actions != right_actions else "valid_same_assignment"
        true_difference = left_actions != right_actions
    elif same_policy:
        _require(production_domain_equal and order_changed and not transport_domain_equal,
                 "Queue-rule comparison lacks its authored endogenous ordering divergence")
        status = "valid_endogenous_order_divergence"
        true_difference = False
        common["ordering_caused_endogenous_divergence"] = True
    else:
        status = "valid_noncomparable"
        true_difference = False
    if true_difference:
        common["first_assignment_divergence"] = {
            "comparison_domain": "first simultaneous committed pair sets; serialization order ignored",
            "left_only_pairs": _pair_lists(left_actions - right_actions),
            "right_only_pairs": _pair_lists(right_actions - left_actions),
        }
    reason = {
        "valid_assignment_divergence": "matched-domain transport assignment sets differ",
        "valid_same_assignment": "matched-domain first transport assignment sets are equal",
        "valid_endogenous_order_divergence": (
            "production ordering changed first; later transport states are endogenous and not a true assignment contrast"
        ),
        "valid_noncomparable": "both policy and queue rule changed; no single-factor assignment claim",
    }[status]
    return {
        **common, "evidence_valid": True, "status": status, "reason": reason,
        "true_assignment_divergence": true_difference,
        "left_first_committed_pairs": _pair_lists(left_actions),
        "right_first_committed_pairs": _pair_lists(right_actions),
        "interpretation": "Descriptive factorial control only; no winner or joint optimality claim.",
    }


def _row_summary(case: dict[str, Any]) -> dict[str, Any]:
    physical = case["physical_report"]
    return {
        "row_id": case["row_id"], "status": "valid", "failure_reason": None,
        "policy": case["policy"], "production_order_mode": case["production_order_mode"],
        "exogenous_sha256": case["exogenous_sha256"],
        "wagons_completed": physical["wagons_completed"],
        "verified_agv_legs_count": physical["verified_agv_legs_count"],
        "physical_receipts_valid": physical["physical_receipts"]["valid"],
        "raw_energy_accepted": physical["battery_acceptance"]["accepted"],
        "production_operations": len(physical["production_order_trace"]["operations"]),
        "projection_observation_count": case["projection_observation_count"],
        "first_transport_now_s": case["first_transport_domain"]["now_s"],
        "first_committed_pairs": case["physical_report"]["physical_policy_trace"]
            ["decision_epochs"][0]["committed_pairs"],
    }


def _invalid_row(policy: str, mode: str, exc: Exception) -> dict[str, Any]:
    return {
        "row_id": _row_id(policy, mode), "status": "invalid",
        "failure_reason": f"{type(exc).__name__}: {str(exc).strip() or 'no exception detail'}",
        "policy": policy, "production_order_mode": mode,
    }


def run_pilot(executor=execute_case) -> dict[str, Any]:
    """Execute exactly six predetermined rows serially and retain every failure."""
    rows = []
    cases: dict[str, dict[str, Any]] = {}
    planned = [(policy, mode) for mode in ORDER_MODES for policy in POLICIES]
    for policy, mode in planned:
        try:
            case = executor(policy, mode)
            validate_case(case)
            _require(case["row_id"] == _row_id(policy, mode),
                     "executor returned a different planned row")
            cases[case["row_id"]] = case
            rows.append(_row_summary(case))
        except Exception as exc:
            rows.append(_invalid_row(policy, mode, exc))
    comparisons = {}
    for (left_policy, left_mode), (right_policy, right_mode) in combinations(planned, 2):
        key = f"{_row_id(left_policy, left_mode)}__{_row_id(right_policy, right_mode)}"
        left = cases.get(_row_id(left_policy, left_mode))
        right = cases.get(_row_id(right_policy, right_mode))
        if left is None or right is None:
            comparisons[key] = {
                "evidence_valid": False, "status": "invalid",
                "reason": "comparison is unavailable because a planned row failed",
            }
            continue
        try:
            comparisons[key] = compare_cases(left, right)
        except Exception as exc:
            comparisons[key] = {
                "evidence_valid": False, "status": "invalid",
                "reason": f"{type(exc).__name__}: {str(exc).strip() or 'no exception detail'}",
            }
    valid_rows = sum(row["status"] == "valid" for row in rows)
    valid = (
        valid_rows == len(planned) and len(comparisons) == 15
        and all(row["evidence_valid"] for row in comparisons.values())
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "development_only": True,
        "pilot": True,
        "status": "valid" if valid else "invalid",
        "evidence_valid": valid,
        "planned_row_count": len(planned),
        "executed_row_count": len(rows),
        "valid_row_count": valid_rows,
        "invalid_row_count": len(rows) - valid_rows,
        "worker_count": 1,
        "rows": rows,
        "cases": cases,
        "pairwise_comparisons": comparisons,
        "physical_actuation_enabled": False,
        "field_acceptance": False,
        "joint_optimality_claim": False,
        "policy_ranking": None,
        "limitations": [
            "One fixed contention fixture and six deterministic runs are a factorial control, not a benchmark.",
            "Queue-rule changes make later transport states endogenous; only same-queue policy contrasts identify assignment differences.",
            "Rows changing both factors are non-comparable and cannot support joint optimality, ranking, or generalization.",
            "Zero simulated latency, single-part nested topology, one worker, disabled bay guidance, and no actuation are mandatory.",
        ],
    }


def summary(report: dict[str, Any]) -> dict[str, Any]:
    """Return a compact finite CLI view without dropping invalid planned rows."""
    return {key: copy.deepcopy(value) for key, value in report.items() if key != "cases"}


def _json_text(value: Any) -> str:
    return json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development-only", action="store_true")
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--out-json", help="optional full JSON output outside the repository")
    args = parser.parse_args(argv)
    if not args.development_only or not args.pilot:
        print(_json_text({
            "schema_version": SCHEMA_VERSION, "status": "invalid", "evidence_valid": False,
            "reason": "requires --development-only --pilot",
        }), end="")
        return 2
    output = None
    if args.out_json:
        output = Path(args.out_json).expanduser().resolve()
        if output.is_relative_to(ROOT.resolve()) or output.suffix.lower() != ".json" or not output.parent.is_dir():
            print(_json_text({
                "schema_version": SCHEMA_VERSION, "status": "invalid", "evidence_valid": False,
                "reason": "output must be a .json file in an existing directory outside the repository",
            }), end="")
            return 2
    try:
        report = run_pilot()
        console = summary(report)
        full_text = _json_text(report)
        console_text = _json_text(console)
    except Exception as exc:
        report = {
            "schema_version": SCHEMA_VERSION, "status": "invalid", "evidence_valid": False,
            "planned_row_count": 6, "executed_row_count": 0, "valid_row_count": 0,
            "invalid_row_count": 0, "worker_count": 1, "rows": [],
            "reason": f"{type(exc).__name__}: {str(exc).strip() or 'no exception detail'}",
            "physical_actuation_enabled": False, "joint_optimality_claim": False,
        }
        full_text = console_text = _json_text(report)
    if output is not None:
        output.write_text(full_text, encoding="utf-8")
    print(console_text, end="")
    return 0 if report["evidence_valid"] is True and report["status"] == "valid" else 1


if __name__ == "__main__":
    raise SystemExit(main())
