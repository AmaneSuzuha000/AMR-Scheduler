"""Stage-I C3 kitting controls on a separate hand model and the real RF-MARS map.

Run the bounded authored controls, never physical actuation::

    python -B tools/check_stage_i_kitting.py --controls all --development-only
    python -B tools/check_stage_i_kitting.py --controls second-layout --development-only

Each physical pair changes one first request at a matched real frontier. Existing
assignment, reservation, execution, production, receipt, and energy code remains
authoritative. The t=9579 pair is only a group-level negative control. Observations
are not policy rankings or industrial certification.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from hashlib import sha256
from math import isfinite
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.algorithms.deta import RouteRequest  # noqa: E402
from amr_sched.algorithms.kitting_counterfactual import (  # noqa: E402
    HEURISTICS,
    HandModel,
    HandModelError,
    Job,
    Road,
    Vehicle,
    classify_intervention,
    enumerate_tiny,
    evaluate_schedule,
    heuristic_order,
)
from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload  # noqa: E402
from amr_sched.rf_mars.workshop_v2_100agv import (  # noqa: E402
    workshop_100v2_charger_resources,
)
from amr_sched.unified_runtime.industrial_feasibility import (  # noqa: E402
    STAGE_KEYS,
    verify_released_demand,
)
from amr_sched.unified_runtime.physical_9part_runtime import (  # noqa: E402
    Physical9PartConfig,
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.physical_bom import (  # noqa: E402
    BatchingContract,
    expected_legs_for_wagon,
)
from amr_sched.unified_runtime.policy_matrix import competition_from_pairs  # noqa: E402
from amr_sched.unified_runtime.r3_runtime import R3Config  # noqa: E402
from amr_sched.unified_runtime.scenario_loader import load_scenario  # noqa: E402

SCHEMA_VERSION = "stage-i3-c3-kitting/3"
ARM_SCHEMA_VERSION = "stage-i3-c3-physical-arm/3"
GROUP_SETUP = "group_level_negative_t9579"
TERMINAL_SETUP = "terminal_parent_two_wagon_v1"
SECOND_LAYOUT_SETUP = "terminal_parent_two_wagon_workshop_f_v1"
TERMINAL_SETUPS = frozenset({TERMINAL_SETUP, SECOND_LAYOUT_SETUP})
CONTINUATION = {
    "identity": "single_least_policy_score_request_v1",
    "rule": "minimum post-frontier policy score, then (agent_id, job_id); one request",
    "intervention_count": 1,
    "decision_latency_mode": "zero",
}
GROUP_TRIGGER_RULE = (
    "first phase=return frontier with shorter-tour group-nonlast and longer-tour "
    "group-last-of-kind legs on distinct wagons, both with at least two direct terminal "
    "returns outstanding; this is a negative control, never a wagon-last contrast"
)
TERMINAL_TRIGGER_RULE = (
    "first real phase=return frontier with one single eligible agent, equal one-request "
    "replacement count, a strictly shorter nonlast leg (at least two direct returns and at least "
    "two of all nine assembly parents outstanding) and a longer true-last leg (the sole outstanding "
    "direct return and sole outstanding leg among all nine return/nested-return parents) on another wagon"
)
UNTRIGGERED_SETUP_PROPOSAL = (
    "Author from static dependencies a one-agent frontier whose long leg is the sole outstanding "
    "direct phase=return parent on one wagon and whose shorter eligible leg has at least two "
    "outstanding direct parents on another; both wagons must also satisfy the all-nine terminal "
    "counts from actual delivery evidence; do not infer either fact from last_kit"
)
LAST_KIT_RISK_SCOPE = {
    "definition": "physical_projection._remaining_siblings groups unresolved legs by (wagon, kind, phase)",
    "direct_h7": (
        "physical_policy copies the group flag to job_meta critical/last_kit; the physical H7 "
        "path passes it to production-relief and action-marginal scoring"
    ),
    "indirect_uok_rh": (
        "UOK-RH consumes the H7 incumbent, so that incumbent is exposed; the full-DAG UOK "
        "snapshot/objective has no direct last_kit field or read"
    ),
    "not_implicated": "route eligibility, reservations, receipts, and the full-DAG UOK objective",
    "action": "scope-only diagnosis; production scoring is unchanged by this control",
}


class EvidenceError(ValueError):
    """C3 evidence is malformed, mismatched, or outside the authored controls."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise EvidenceError(message)


def _canonical(value: Any) -> str:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise EvidenceError(f"Evidence is not finite JSON: {exc}") from exc


def _digest(value: Any) -> str:
    return sha256(_canonical(value).encode("utf-8")).hexdigest()


def _reservations(engine: Any) -> dict[str, Any]:
    bookings = {
        resource: [list(interval) for interval in entries]
        for resource, entries in sorted(engine.calendar.bookings.items())
    }
    return {
        "sha256": _digest(bookings),
        "resource_count": len(bookings),
        "interval_count": sum(len(entries) for entries in bookings.values()),
    }


def _assigned(driver: _Physical9PartDriver, through_s: float | None = None) -> list[dict[str, Any]]:
    rows = []
    for row in driver.engine.event_log:
        if len(row) != 4 or row[1] != "assigned" or (through_s is not None and row[0] > through_s):
            continue
        leg = driver.job_legs[row[2]]
        rows.append({
            "time_s": float(row[0]), "agent_id": int(row[3]), "job_id": int(row[2]),
            "leg_key": leg.leg_key, "wagon_id": leg.wagon_id,
        })
    return rows


def _fixed_exogenous(setup: str = GROUP_SETUP) -> dict[str, Any]:
    _require(setup in {GROUP_SETUP, *TERMINAL_SETUPS}, f"Unknown authored setup {setup!r}")
    second_layout = setup == SECOND_LAYOUT_SETUP
    services = [[40, 40, 30, 20], [40, 40, 30, 20]]
    rationale = "preserved t=9579 group-level false-positive control"
    if setup in TERMINAL_SETUPS:
        # Pre-authored from BOM dependencies, before execution: delay only W1's two
        # direct bogie parents so W0 can reach one outstanding parent while W1 has >=2.
        services[1] = [400, 40, 30, 20]
        rationale = (
            "one deterministic dependency-authored setup: W1 bogie service=400 leaves its "
            "direct bogie returns outstanding while W0 reaches its terminal parent; no sweep"
        )
    return {
        "setup_id": setup,
        "trigger_mode": "group_negative" if setup == GROUP_SETUP else "terminal_parent",
        "design_rationale": rationale,
        "scenario_id": "Workshop-F" if second_layout else "Workshop-F-100v2",
        "map_scope": "existing real RF-MARS map; seconds; not the hand-minute graph",
        "workload": {
            "background": [],
            "wagons": [
                {"id": index, "release_s": 0, "disassembly_s": 20,
                 "service_s": services[index], "assembly_s": 20}
                for index in range(2)
            ],
        },
        "config": {
            "batching_contract": "single_part", "process_topology_mode": "nested_blocks",
            "timing_profile": "F1_default", "physical_policy": "strong_decoupled",
            "shift_hours": 24, "enable_wms_strict": True, "enable_r3_charging": True,
            "bay_capacities": dict.fromkeys(STAGE_KEYS, 4),
            "fleet_size": 1, "fleet_mix_override": {"Heavy": 1},
            "horizon_s": 60000, "seed": 20261217,
        },
        "r3": ({
            "enabled": True, "charging": False, "enforce_battery_availability": False,
            "charger_resources": [], "h4_energy_audit": True, "mode": "audit_only",
            "charger_equivalence": "noncomparable_no_authored_charging",
            "synthetic_chargers": False,
        } if second_layout else {"enabled": True, "h4_energy_audit": True}),
        "trigger_rule": GROUP_TRIGGER_RULE if setup == GROUP_SETUP else TERMINAL_TRIGGER_RULE,
        "continuation": CONTINUATION,
        "physical_actuation_enabled": False,
    }


def _new_driver(setup: str = GROUP_SETUP) -> _Physical9PartDriver:
    authored = _fixed_exogenous(setup)
    scenario = load_scenario(authored["scenario_id"])
    workload = Workload(tuple(
        WagonSpec(row["id"], row["release_s"], row["disassembly_s"],
                  tuple(row["service_s"]), row["assembly_s"])
        for row in authored["workload"]["wagons"]
    ))
    r3 = R3Config(
        enabled=True,
        charging=authored["r3"].get("charging", True),
        enforce_battery_availability=authored["r3"].get("enforce_battery_availability", False),
        charger_resources=(
            () if setup == SECOND_LAYOUT_SETUP else workshop_100v2_charger_resources(scenario)
        ),
        h4_energy_audit=True,
    )
    config = Physical9PartConfig(r3_config=r3, **authored["config"])
    driver = _Physical9PartDriver(scenario, workload, config)
    bridge = driver._physical_policy_bridge
    _require(bridge is not None, "The existing physical bridge was not attached")
    bridge.decision_trace_limit = 128
    bridge.receipt_trace_limit = 256
    return driver


def _r3_scope(setup: str, driver: _Physical9PartDriver, report: Any) -> dict[str, Any]:
    runtime = driver.engine.r3
    _require(runtime is not None, "The authored R3 runtime was not attached")
    second = setup == SECOND_LAYOUT_SETUP
    battery = report.battery_summary or {}
    return {
        "mode": "audit_only" if second else "charging_enabled",
        "charging_enabled": runtime.config.charging,
        "battery_availability_enforced": runtime.config.enforce_battery_availability,
        "authored_charger_resources": list(runtime.config.charger_resources),
        "runtime_charger_resources": list(runtime.chargers),
        "charge_record_count": len(battery.get("charge_records", ())),
        "charger_trip_count": battery.get("charger_trip_count"),
        "synthetic_chargers_used": False,
        "layout_comparability": (
            "noncomparable_no_authored_charging" if second else "original_layout_only"
        ),
        "limitation": (
            "Workshop-F has no authored chargers; R3 only audits energy and is not charger-equivalent "
            "to Workshop-F-100v2" if second else
            "Energy observations apply only to this authored layout and fixture"
        ),
    }


def _bom_row(leg: Any) -> dict[str, Any]:
    return {
        "leg_key": leg.leg_key, "wagon_id": leg.wagon_id, "kind": leg.kind,
        "phase": leg.phase, "part_ids": list(leg.part_ids), "parent_id": leg.parent_id,
        "origin_stage": leg.origin_stage, "dest_stage": leg.dest_stage,
        "payload_units": leg.payload_units,
    }


def _authored_bom(authored: dict[str, Any]) -> list[dict[str, Any]]:
    contract = BatchingContract.single_part()
    return [
        _bom_row(leg)
        for wagon in authored["workload"]["wagons"]
        for leg in expected_legs_for_wagon(wagon["id"], contract)
    ]


def _terminal_facts(driver: _Physical9PartDriver, state: Any) -> dict[str, Any]:
    """Derive direct assembly parents without using projection ``last_kit``."""
    view = state.view
    now = float(view.now_s)
    frozen = [
        _bom_row(leg)
        for wid in sorted(driver.wagons)
        for leg in expected_legs_for_wagon(wid, driver.contract)
    ]
    _require(
        frozen == [_bom_row(leg) for wid in sorted(driver.wagons) for leg in driver.wagons[wid].legs],
        "Runtime legs differ from the independently regenerated frozen BOM",
    )
    by_key = {row["leg_key"]: row for row in frozen}
    _require(len(by_key) == len(frozen), "Duplicate frozen BOM leg identity")
    receipts = [
        copy.deepcopy(row) for row in driver._physical_policy_bridge._receipts
        if row["milestone"] == "delivered"
    ]
    _require(all(0.0 <= row["time_s"] <= now for row in receipts),
             "A pre-action delivery receipt is future-dated or negative")
    _require(len({row["job_id"] for row in receipts}) == len(receipts)
             and len({row["leg_key"] for row in receipts}) == len(receipts),
             "Duplicate pre-action delivery receipt identity")
    jobs = {job.id: job for job in driver.engine.jobs}
    receipt_by_job = {}
    for receipt in receipts:
        leg = driver.job_legs.get(receipt["job_id"])
        job = jobs.get(receipt["job_id"])
        _require(leg is not None and job is not None, "Receipt has no actual job/leg identity")
        expected = by_key[leg.leg_key]
        _require(receipt["leg_key"] == leg.leg_key
                 and receipt["wagon_id"] == leg.wagon_id == expected["wagon_id"]
                 and receipt["part_ids"] == list(leg.part_ids) == expected["part_ids"]
                 and job.leg_key == leg.leg_key and job.component == leg.kind
                 and job.phase == leg.phase and job.delivered_s == receipt["time_s"],
                 "Receipt kind, wagon, parts, phase, or delivery time differs from the actual leg")
        receipt_by_job[receipt["job_id"]] = receipt
    projected = [{
        "leg_key": row.leg_key, "job_id": row.job_id, "wagon_id": row.wagon_id,
        "part_ids": list(row.part_ids), "parent_id": row.parent_id,
        "delivered_s": row.delivered_s,
    } for row in view.deliveries]
    _require(len({row["job_id"] for row in projected}) == len(projected)
             and len({row["leg_key"] for row in projected}) == len(projected)
             and {row["job_id"] for row in projected} == set(receipt_by_job),
             "Actual projection and pre-action delivery receipts are missing or duplicated")
    for row in projected:
        receipt = receipt_by_job[row["job_id"]]
        expected = by_key[row["leg_key"]]
        _require(row["leg_key"] == receipt["leg_key"] and row["wagon_id"] == receipt["wagon_id"]
                 and row["part_ids"] == receipt["part_ids"]
                 and row["parent_id"] == expected["parent_id"]
                 and row["delivered_s"] == receipt["time_s"],
                 "Projected delivery identity differs from its actual receipt/BOM")
    delivered = {row["leg_key"] for row in receipts}
    wagons = {}
    for wagon in view.wagons:
        wid = wagon.wagon_id
        terminal = sorted(
            row["leg_key"] for row in frozen
            if row["wagon_id"] == wid and row["phase"] == "return"
            and row["parent_id"] == f"W{wid:05d}"
        )
        all_return_parents = sorted(
            row["leg_key"] for row in frozen if row["wagon_id"] == wid
            and row["phase"] in {"return", "nested_return"}
        )
        _require(len(terminal) == 5 and len(all_return_parents) == 9,
                 "Nested bogie returns were confused with direct terminal parents")
        outstanding = [key for key in terminal if key not in delivered]
        outstanding_all = [key for key in all_return_parents if key not in delivered]
        operation = next(row for row in view.operations if row.op_key == wagon.terminal_operation_key)
        _require(set(operation.predecessor_leg_keys) == set(all_return_parents)
                 and set(operation.remaining_sibling_leg_keys) == set(outstanding_all),
                 "Assembly readiness predecessors disagree with BOM minus actual receipts")
        if outstanding_all:
            _require(operation.is_future_recourse and operation.ready_s is None,
                     "Assembly became ready while a BOM predecessor was outstanding")
        wagons[str(wid)] = {
            "terminal_parent_leg_keys": terminal,
            "outstanding_terminal_leg_keys": outstanding,
            "all_assembly_predecessor_leg_keys": all_return_parents,
            "outstanding_assembly_leg_keys": outstanding_all,
            "operation_key": operation.op_key,
            "operation_remaining_leg_keys": sorted(operation.remaining_sibling_leg_keys),
            "operation_ready_s": operation.ready_s,
            "operation_ready_unavailable_reason": operation.ready_unavailable_reason,
            "operation_is_future_recourse": operation.is_future_recourse,
            "operation_locked": operation.locked,
            "operation_active": operation.active,
            "operation_queued": operation.queued,
            "readiness_crosschecked": True,
        }
    return {
        "semantics": (
            "direct five diagnostics plus all nine return/nested-return assembly parents from the "
            "frozen BOM minus actual executed pre-action delivery events"
        ),
        "nested_return_role": (
            "indirect bogie parent only; excluded from direct five diagnostics but required in the "
            "actual nine-parent terminal eligibility count"
        ),
        "frozen_bom": frozen,
        "prior_delivered_receipts": receipts,
        "projected_deliveries": projected,
        "wagons": wagons,
    }


def _edge_row(state: Any, pair: tuple[int, int], policy_score: float) -> dict[str, Any]:
    leg = next(row for row in state.view.transports if row.job_id == pair[1])
    edge = state.eligible[pair]
    duration = float(edge["empty_s"] + edge["loaded_s"] + 2.0 * edge["dock_s"])
    return {
        "agent_id": pair[0], "job_id": pair[1], "leg_key": leg.leg_key,
        "wagon_id": leg.wagon_id, "kind": leg.component, "phase": leg.phase,
        "part_ids": list(leg.part_ids), "parent_id": leg.parent_id,
        "released_s": leg.released_s, "due_s": float(leg.due_s),
        "origin": leg.origin, "destination": leg.destination,
        "group_last_of_kind": bool(leg.last_kit),
        "remaining_sibling_leg_keys": list(leg.remaining_sibling_leg_keys),
        "raw_dispatch_cost_s": float(edge["cost_s"]), "policy_score": float(policy_score),
        "empty_s": float(edge["empty_s"]), "loaded_s": float(edge["loaded_s"]),
        "dock_s": float(edge["dock_s"]), "tour_duration_s": duration,
        "route_intervals": copy.deepcopy(edge["route_intervals"]),
    }


def evaluate_simple_rules(
    now_s: float,
    rows: list[dict[str, Any]],
    transitions: list[dict[str, Any]],
    target: dict[str, Any],
) -> dict[str, Any]:
    """Observe deterministic one/two-request rules without dispatching or rolling out."""
    _require(rows and all(isfinite(float(row["due_s"])) for row in rows),
             "Simple rules require finite known-job due dates")
    by_pair = {(row["agent_id"], row["job_id"]): row for row in rows}
    _require(len(by_pair) == len(rows), "Simple-rule frontier has duplicate carrier/job edges")
    forced = {name: [target[name]["agent_id"], target[name]["job_id"]]
              for name in ("short", "long")}

    def observation(name: str, row: dict[str, Any] | None, **extra: Any) -> dict[str, Any]:
        pair = None if row is None else [row["agent_id"], row["job_id"]]
        matches = next((arm for arm, forced_pair in forced.items() if pair == forced_pair), None)
        return {
            "rule": name, "selected_pair": pair,
            "selected_leg_key": None if row is None else row["leg_key"],
            "matches_forced_arm": matches, "independent_read_only_choice": True,
            "dispatched_by_rule": False, "natural_h7_or_uok_choice": None,
            **extra,
        }

    keys = {
        "edd": lambda row: (row["due_s"],),
        "slack": lambda row: (row["due_s"] - now_s - row["tour_duration_s"], row["due_s"]),
        "nearest": lambda row: (row["empty_s"], row["due_s"]),
        "last_missing": lambda row: (not row["assembly_terminal_last"], row["due_s"]),
    }
    rules = {}
    for name, key in keys.items():
        chosen = min(rows, key=lambda row: (*key(row), row["agent_id"], row["job_id"]))
        extra = {"slack_s": chosen["due_s"] - now_s - chosen["tour_duration_s"]} if name == "slack" else {}
        rules[name] = observation(name, chosen, **extra)

    candidates = []
    for transition in transitions:
        agent = transition["agent_id"]
        first = by_pair.get((agent, transition["previous_job_id"]))
        following = by_pair.get((agent, transition["next_job_id"]))
        if first is None or following is None or first["job_id"] == following["job_id"]:
            continue
        duration = (
            first["tour_duration_s"] + transition["empty_s"]
            + following["loaded_s"] + 2.0 * following["dock_s"]
        )
        candidates.append((duration, agent, first, following, transition["empty_s"]))
    if candidates:
        duration, _, first, following, empty = min(candidates, key=lambda row: (
            row[0], row[1], row[2]["job_id"], row[3]["job_id"],
        ))
        rules["legal_next_vehicle_continuation"] = observation(
            "legal_next_vehicle_continuation", first,
            continuation_pair=[following["agent_id"], following["job_id"]],
            continuation_leg_key=following["leg_key"], empty_transition_s=empty,
            two_leg_duration_s=duration, candidate_sequence_count=len(candidates),
            continuation_scope="second request is a distinct known pending job with an authored empty transition",
        )
    else:
        rules["legal_next_vehicle_continuation"] = observation(
            "legal_next_vehicle_continuation", None, continuation_pair=None,
            continuation_leg_key=None, candidate_sequence_count=0,
            continuation_scope="no legal two-request continuation among known pending jobs",
        )
    return {
        "status": "observed", "now_s": now_s, "rules": rules,
        "known_job_ids": sorted({row["job_id"] for row in rows}),
        "forced_arm_pairs": forced,
        "choice_provenance": "independent simple rules, not natural H7/UOK decisions",
        "rule_rollout_executed": False, "policy_ranking": None,
        "scope": "same pre-action frontier; one request, or one known legal two-request continuation; no ranking",
    }


def execute_physical_arm(arm: str, setup: str = GROUP_SETUP) -> dict[str, Any]:
    """Execute one authored arm; only its matched target request may differ."""
    _require(arm in {"short", "long"}, f"Unknown physical arm {arm!r}")
    authored = _fixed_exogenous(setup)
    driver = _new_driver(setup)
    engine = driver.engine
    bridge = driver._physical_policy_bridge
    target: dict[str, Any] = {}
    preaction: dict[str, Any] = {}
    interventions: list[dict[str, Any]] = []

    def propose(jobs, agents, costs, blocked, prefer_costs, background_jobs, **options):
        state = bridge.state
        _require(state is not None, "Selector ran before the actual physical frontier")
        rows = [_edge_row(state, pair, score) for pair, score in sorted(costs.items())
                if pair not in blocked]
        returns = [row for row in rows if row["phase"] == "return"]
        facts = (
            _terminal_facts(driver, state)
            if len(returns) >= 2 and len(state.view.wagons) == len(driver.wagons) and not target
            else None
        )
        if facts is not None:
            for row in rows:
                wagon = facts["wagons"][str(row["wagon_id"])]
                outstanding = wagon["outstanding_terminal_leg_keys"]
                outstanding_assembly = wagon["outstanding_assembly_leg_keys"]
                row["assembly_outstanding_count"] = (
                    len(outstanding_assembly) if row["phase"] in {"return", "nested_return"} else None
                )
                row["assembly_terminal_last"] = bool(
                    row["phase"] in {"return", "nested_return"}
                    and row["leg_key"] in outstanding_assembly and len(outstanding_assembly) == 1
                )
                row["terminal_outstanding_count"] = (
                    len(outstanding) if row["phase"] == "return" else None
                )
                row["terminal_last"] = bool(
                    row["phase"] == "return" and row["leg_key"] in outstanding
                    and len(outstanding) == 1
                )
            returns = [row for row in rows if row["phase"] == "return"]
            if authored["trigger_mode"] == "terminal_parent":
                choices = [
                    (short, long) for short in returns
                    if short["leg_key"] in facts["wagons"][str(short["wagon_id"])][
                        "outstanding_terminal_leg_keys"
                    ] and short["terminal_outstanding_count"] >= 2
                    and short["assembly_outstanding_count"] >= 2
                    for long in returns if long["terminal_last"] and long["assembly_terminal_last"]
                    if short["wagon_id"] != long["wagon_id"]
                    and short["agent_id"] == long["agent_id"]
                    and short["tour_duration_s"] < long["tour_duration_s"]
                ]
            else:
                choices = [
                    (short, long) for short in returns
                    if not short["group_last_of_kind"] and short["terminal_outstanding_count"] >= 2
                    for long in returns
                    if long["group_last_of_kind"] and long["terminal_outstanding_count"] >= 2
                    if short["wagon_id"] != long["wagon_id"]
                    and short["agent_id"] == long["agent_id"]
                    and short["tour_duration_s"] < long["tour_duration_s"]
                ]
        else:
            choices = []
        if choices and not target:
            short, long = min(choices, key=lambda choice: (
                choice[0]["tour_duration_s"] - choice[1]["tour_duration_s"],
                (choice[0]["agent_id"], choice[0]["job_id"]),
                (choice[1]["agent_id"], choice[1]["job_id"]),
            ))
            target.update({"short": short, "long": long})
            transitions = [{
                "agent_id": row.agent_id, "previous_job_id": row.previous_job_id,
                "next_job_id": row.next_job_id, "empty_s": float(row.empty_s),
            } for row in state.view.empty_transitions]
            simple_rules = evaluate_simple_rules(float(engine.now), rows, transitions, target)
            prior = _assigned(driver)
            preaction.update({
                "epoch_id": state.epoch_id, "now_s": float(engine.now),
                "input_sha256": state.input_sha256, "eligible_sha256": state.eligible_sha256,
                "feasible_edges": rows,
                "feasible_pairs": [[row["agent_id"], row["job_id"]] for row in rows],
                "reservations": _reservations(engine),
                "prior_assigned_events": prior,
                "prior_assignment_count": len(prior),
                "prior_assigned_sha256": _digest(prior),
                "dispatchable_agent_ids": [
                    row.agent_id for row in state.view.agents if row.dispatchable
                ],
                "fleet_agent_count": len(state.view.agents),
                "terminal_facts": facts,
                "known_empty_transitions": transitions,
                "simple_rule_observations": simple_rules,
            })
            target.update({"short": short, "long": long})
        if target and not interventions:
            chosen = target[arm]
            pair = (chosen["agent_id"], chosen["job_id"])
            interventions.append({
                "epoch_id": preaction["epoch_id"], "now_s": preaction["now_s"],
                "pair": list(pair), "leg_key": chosen["leg_key"],
                "kind": "equal_count_replacement_of_first_request_only",
                "request_count": 1, "trigger_mode": authored["trigger_mode"],
            })
            return (RouteRequest(pair[1], pair[0]),)
        feasible = [(score, pair) for pair, score in costs.items() if pair not in blocked]
        if not feasible:
            return ()
        _, pair = min(feasible, key=lambda row: (row[0], row[1]))
        return (RouteRequest(pair[1], pair[0]),)

    commits: list[dict[str, Any]] = []
    active: dict[str, Any] = {}
    real_assign = engine._assign
    real_install = engine._install_assignment

    def observe_assign(agent, job):
        active.clear()
        active["reservations"] = _reservations(engine)
        return real_assign(agent, job)

    def observe_install(agent, job, selected, shifts=(), **kwargs):
        steps = [{"resource": step.resource, "seconds": float(step.seconds),
                  "milestone": step.milestone} for step in selected.steps]
        spatial = [{"resource": row["resource"], "milestone": row["milestone"]} for row in steps]
        row = {
            "commit_sequence": len(commits), "assigned_s": float(engine.now),
            "agent_id": int(agent.id), "job_id": int(job.id), "leg_key": job.leg_key,
            "wagon_id": driver.job_legs[job.id].wagon_id,
            "precommit_reservation_sha256": active["reservations"]["sha256"],
            "depart_s": float(selected.depart_s), "route_step_count": len(steps),
            "committed_tour_duration_s": sum(row["seconds"] for row in steps),
            "route_sha256": _digest(steps), "spatial_route_sha256": _digest(spatial),
            "route_timing_sha256": _digest({"depart_s": float(selected.depart_s), "steps": steps}),
        }
        if target and engine.now == preaction["now_s"]:
            row["steps"] = steps
        result = real_install(agent, job, selected, shifts, **kwargs)
        row["postcommit_reservation_sha256"] = _reservations(engine)["sha256"]
        commits.append(row)
        return result

    engine._propose_dispatch = propose
    engine._assign = observe_assign
    engine._install_assignment = observe_install
    try:
        report = driver.run()
    finally:
        del engine._propose_dispatch
        del engine._assign
        del engine._install_assignment
    trace = report.physical_policy_trace
    if not target:
        independent = verify_released_demand(driver.ledger, engine.jobs, driver.job_legs)
        _require(setup in TERMINAL_SETUPS and not preaction and not interventions,
                 "Only the terminal-parent setup may finish explicitly untriggered")
        _require(report.wagons_completed == report.wagons_inducted == 2
                 and report.verified_agv_legs_count == report.expected_legs_count == 36
                 and report.physical_receipts["valid"] and independent["valid"]
                 and report.collisions == report.exclusive_violations == report.deadlocks == 0
                 and report.wagons_incomplete == 0
                 and report.battery_acceptance["accepted"]
                 and trace["decision_traces_omitted"] == trace["receipt_traces_omitted"] == 0,
                 "Untriggered physical closure evidence is incomplete")
        return {
            "schema_version": ARM_SCHEMA_VERSION, "development_only": True,
            "status": "valid_untriggered", "evidence_valid": True, "triggered": False,
            "setup_id": setup, "trigger_mode": authored["trigger_mode"],
            "scenario_id": report.scenario_id, "physical_actuation_enabled": False,
            "exogenous_input": authored, "exogenous_sha256": _digest(authored),
            "r3_audit": _r3_scope(setup, driver, report),
            "battery_acceptance": copy.deepcopy(report.battery_acceptance),
            "interventions": [], "comparison": None, "outcome_effect": None,
            "reason": "no actual frontier satisfied every independently checked terminal-parent condition",
            "proposed_causal_setup": UNTRIGGERED_SETUP_PROPOSAL,
            "policy_ranking": None, "positive_claim": None,
            "physical_closure": {
                "wagons_completed": report.wagons_completed,
                "verified_agv_legs_count": report.verified_agv_legs_count,
                "receipt_count": len(trace["receipts"]),
                "independent_bom_valid": independent["valid"],
                "collisions": report.collisions, "exclusive_violations": report.exclusive_violations,
                "deadlocks": report.deadlocks, "wagons_incomplete": report.wagons_incomplete,
                "raw_reserve_breach_count": report.battery_acceptance["raw_reserve_breach_count"],
                "energy_trace_complete": report.battery_acceptance["trace_complete"],
            },
        }
    _require(preaction and len(interventions) == 1,
             "The authored physical trigger did not produce exactly one intervention")
    epoch = next(row for row in trace["decision_epochs"] if row["epoch_id"] == preaction["epoch_id"])
    independent = verify_released_demand(driver.ledger, engine.jobs, driver.job_legs)
    jobs = [{
        "job_id": job.id, "agent_id": job.agent, "leg_key": job.leg_key,
        "wagon_id": driver.job_legs[job.id].wagon_id, "kind": job.component, "phase": job.phase,
        "part_ids": list(driver.job_legs[job.id].part_ids),
        "parent_id": driver.job_legs[job.id].parent_id,
        "released_s": job.released_s, "due_s": job.due_s,
        "assigned_s": job.assigned_s, "picked_s": job.picked_s, "delivered_s": job.delivered_s,
    } for job in engine.jobs]
    operations = [{
        "token": operation.token, "wagon_id": operation.wagon_id, "stage": operation.stage,
        "part_ids": list(operation.part_ids), "facility": operation.facility,
        "started_s": operation.started_s, "finished_s": operation.finished_s,
    } for operation in sorted(driver.operations.values(), key=lambda row: row.token)]
    raw_energy = copy.deepcopy((report.battery_summary or {}).get("h4_energy_audit"))
    physical = {
        key: getattr(report, key) for key in (
            "wagons_eligible", "wagons_inducted", "wagons_completed", "wagons_incomplete",
            "expected_legs_count", "released_legs_count", "verified_agv_legs_count",
            "collisions", "exclusive_violations", "deadlocks", "observed_end_s",
        )
    }
    physical["wagon_records"] = copy.deepcopy(report.wagon_records)
    arm_case = {
        "schema_version": ARM_SCHEMA_VERSION, "development_only": True, "arm": arm,
        "status": "triggered", "evidence_valid": True, "triggered": True,
        "setup_id": setup, "trigger_mode": authored["trigger_mode"],
        "scenario_id": report.scenario_id, "physical_actuation_enabled": False,
        "exogenous_input": authored, "exogenous_sha256": _digest(authored),
        "continuation": copy.deepcopy(CONTINUATION), "preaction": preaction,
        "r3_audit": _r3_scope(setup, driver, report),
        "arm_choice_provenance": "forced experimental arm; not a natural H7/UOK choice",
        "competition": competition_from_pairs(preaction["feasible_pairs"]),
        "target": target, "interventions": interventions, "target_epoch": epoch,
        "trace": trace, "execution_commits": commits,
        "assigned_events": _assigned(driver), "jobs": jobs, "operations": operations,
        "physical": physical, "physical_receipts": copy.deepcopy(report.physical_receipts),
        "independent_bom_demand": independent,
        "battery_acceptance": copy.deepcopy(report.battery_acceptance),
        "raw_energy_audit": raw_energy,
        "final_reservations": _reservations(engine),
        "end_backlog": {"pending_engine_jobs": len(engine.pending),
                        "incomplete_wagons": report.wagons_incomplete},
    }
    validate_physical_arm(arm_case)
    return arm_case


def _validate_terminal_facts(case: dict[str, Any]) -> dict[str, dict[str, Any]]:
    pre = case["preaction"]
    facts = pre["terminal_facts"]
    now = float(pre["now_s"])
    frozen = _authored_bom(case["exogenous_input"])
    _require(facts["frozen_bom"] == frozen, "Pre-action frozen BOM is missing, duplicated, or altered")
    by_key = {row["leg_key"]: row for row in frozen}
    receipts = facts["prior_delivered_receipts"]
    _require(all(row["milestone"] == "delivered" and 0.0 <= row["time_s"] <= now
                 for row in receipts), "Pre-action evidence contains a future/non-delivery receipt")
    _require(len({row["job_id"] for row in receipts}) == len(receipts)
             and len({row["leg_key"] for row in receipts}) == len(receipts),
             "Pre-action delivery receipts contain duplicate job/leg identities")
    actual_receipts = [
        row for row in case["trace"]["receipts"]
        if row["milestone"] == "delivered" and row["time_s"] <= now
    ]
    _require(receipts == actual_receipts,
             "Pre-action receipts are missing, duplicated, reordered, or future-dated")
    jobs = {row["job_id"]: row for row in case["jobs"]}
    for receipt in receipts:
        job = jobs.get(receipt["job_id"])
        expected = by_key.get(receipt["leg_key"])
        _require(job is not None and expected is not None
                 and receipt["leg_key"] == job["leg_key"]
                 and receipt["wagon_id"] == job["wagon_id"] == expected["wagon_id"]
                 and receipt["part_ids"] == job["part_ids"] == expected["part_ids"]
                 and job["kind"] == expected["kind"] and job["phase"] == expected["phase"]
                 and job["parent_id"] == expected["parent_id"]
                 and job["delivered_s"] == receipt["time_s"],
                 "Pre-action receipt kind/wagon/job identity fails independent BOM validation")
    projected = sorted(({
        "leg_key": row["leg_key"], "job_id": row["job_id"], "wagon_id": row["wagon_id"],
        "part_ids": row["part_ids"], "parent_id": by_key[row["leg_key"]]["parent_id"],
        "delivered_s": row["time_s"],
    } for row in receipts), key=lambda row: (row["job_id"], row["leg_key"]))
    _require(facts["projected_deliveries"] == projected,
             "Projected pre-action deliveries do not match actual receipts")
    delivered = {row["leg_key"] for row in receipts}
    _require(set(facts["wagons"]) == {str(row["id"]) for row in
                                      case["exogenous_input"]["workload"]["wagons"]},
             "Pre-action wagon terminal-parent evidence is incomplete")
    for wid, wagon in facts["wagons"].items():
        terminal = sorted(
            row["leg_key"] for row in frozen if str(row["wagon_id"]) == wid
            and row["phase"] == "return" and row["parent_id"] == f"W{int(wid):05d}"
        )
        all_parents = sorted(
            row["leg_key"] for row in frozen if str(row["wagon_id"]) == wid
            and row["phase"] in {"return", "nested_return"}
        )
        outstanding = [key for key in terminal if key not in delivered]
        outstanding_all = [key for key in all_parents if key not in delivered]
        _require(wagon["terminal_parent_leg_keys"] == terminal and len(terminal) == 5
                 and wagon["outstanding_terminal_leg_keys"] == outstanding
                 and wagon["all_assembly_predecessor_leg_keys"] == all_parents and len(all_parents) == 9
                  and wagon["outstanding_assembly_leg_keys"] == outstanding_all
                 and wagon["operation_remaining_leg_keys"] == outstanding_all
                 and wagon["readiness_crosschecked"] is True,
                 "Wagon outstanding keys or assembly-readiness cross-check drifted")
        if outstanding_all:
            _require(wagon["operation_is_future_recourse"] is True
                     and wagon["operation_ready_s"] is None,
                     "Assembly readiness ignores an outstanding pre-action parent")
    return by_key


def _validate_second_r3(scope: dict[str, Any]) -> None:
    _require(scope["mode"] == "audit_only" and not scope["charging_enabled"]
             and not scope["battery_availability_enforced"]
             and not scope["authored_charger_resources"] and not scope["runtime_charger_resources"]
             and scope["charge_record_count"] == 0 and scope["charger_trip_count"] == 0
             and not scope["synthetic_chargers_used"]
             and scope["layout_comparability"] == "noncomparable_no_authored_charging",
             "Second-layout R3 acquired charging, synthetic chargers, or comparability")


def validate_untriggered_arm(case: dict[str, Any]) -> None:
    """Validate finite closed evidence for an explicitly untriggered authored setup."""
    _canonical(case)
    setup = case["setup_id"]
    authored = _fixed_exogenous(setup)
    _require(setup in TERMINAL_SETUPS and case["schema_version"] == ARM_SCHEMA_VERSION
             and case["development_only"] is True and case["physical_actuation_enabled"] is False
             and case["status"] == "valid_untriggered" and case["triggered"] is False
             and case["evidence_valid"] is True and not case["interventions"]
             and case["comparison"] is None and case["outcome_effect"] is None
             and case["policy_ranking"] is None and case["positive_claim"] is None
             and case["exogenous_input"] == authored
             and case["exogenous_sha256"] == _digest(authored)
             and case["scenario_id"] == authored["scenario_id"],
             "Untriggered identity, scope, or authored input is invalid")
    closure = case["physical_closure"]
    _require(closure["wagons_completed"] == 2 and closure["verified_agv_legs_count"] == 36
             and closure["receipt_count"] == 72 and closure["independent_bom_valid"] is True
             and closure["collisions"] == closure["exclusive_violations"] == closure["deadlocks"] == 0
             and closure["wagons_incomplete"] == 0
             and closure["raw_reserve_breach_count"] == 0
             and closure["energy_trace_complete"] is True
             and case["battery_acceptance"]["accepted"] is True,
             "Untriggered physical, BOM, or energy closure is incomplete")
    if setup == SECOND_LAYOUT_SETUP:
        _validate_second_r3(case["r3_audit"])


def validate_physical_arm(case: dict[str, Any]) -> None:
    """Fail closed before comparing a real-map arm."""
    _canonical(case)
    _require(case.get("schema_version") == ARM_SCHEMA_VERSION, "Unknown C3 arm schema")
    _require(case.get("arm") in {"short", "long"}, "Unknown C3 arm")
    _require(case["development_only"] is True and case["physical_actuation_enabled"] is False,
             "Physical actuation or non-development scope is forbidden")
    setup = case["setup_id"]
    authored = _fixed_exogenous(setup)
    _require(case["trigger_mode"] == authored["trigger_mode"]
             and case["status"] == "triggered" and case["triggered"] is True
             and case["evidence_valid"] is True, "Physical arm trigger status is invalid")
    _require(case["exogenous_input"] == authored and case["exogenous_sha256"] == _digest(authored),
             "Physical exogenous input/fingerprint differs from the authored case")
    _require(case["continuation"] == CONTINUATION, "Continuation identity drifted")
    _require(case["arm_choice_provenance"] == "forced experimental arm; not a natural H7/UOK choice",
             "Forced arms were misrepresented as natural policy choices")
    r3_scope = case["r3_audit"]
    if setup == SECOND_LAYOUT_SETUP:
        _require(r3_scope["mode"] == "audit_only" and not r3_scope["charging_enabled"]
                 and not r3_scope["battery_availability_enforced"]
                 and not r3_scope["authored_charger_resources"]
                 and not r3_scope["runtime_charger_resources"]
                 and r3_scope["charge_record_count"] == 0 and r3_scope["charger_trip_count"] == 0
                 and not r3_scope["synthetic_chargers_used"]
                 and r3_scope["layout_comparability"] == "noncomparable_no_authored_charging",
                 "Second-layout R3 acquired charging, synthetic chargers, or comparability")
    pre = case["preaction"]
    _require(pre["fleet_agent_count"] == 1 and len(pre["dispatchable_agent_ids"]) == 1,
             "The trigger does not have exactly one compatible dispatchable agent")
    _require(pre["prior_assignment_count"] == len(pre["prior_assigned_events"])
             and pre["prior_assigned_sha256"] == _digest(pre["prior_assigned_events"]),
             "Prior assignment count/history fingerprint is invalid")
    by_key = _validate_terminal_facts(case)
    short, long = case["target"]["short"], case["target"]["long"]
    _require(short["phase"] == long["phase"] == "return", "Targets are not real return legs")
    _require(short["wagon_id"] != long["wagon_id"] and short["agent_id"] == long["agent_id"]
             and pre["dispatchable_agent_ids"] == [short["agent_id"]],
             "Target wagons/agent do not match the required single-agent competition")
    _require(short["terminal_outstanding_count"] >= 2 and not short["terminal_last"]
             and short["tour_duration_s"] < long["tour_duration_s"],
             "Short target is not a strictly shorter nonlast with at least two parents")
    if case["trigger_mode"] == "terminal_parent":
        _require(short["assembly_outstanding_count"] >= 2 and not short["assembly_terminal_last"]
                 and long["assembly_outstanding_count"] == 1 and long["assembly_terminal_last"],
                 "Targets do not use the actual nine-parent frozen-BOM terminal state")
        _require(long["terminal_outstanding_count"] == 1 and long["terminal_last"],
                 "Long target is not the sole outstanding direct terminal parent")
    else:
        _require(case["trigger_mode"] == "group_negative"
                 and not short["group_last_of_kind"] and long["group_last_of_kind"]
                 and long["terminal_outstanding_count"] >= 2 and not long["terminal_last"]
                 and short["assembly_outstanding_count"] >= 2
                 and long["assembly_outstanding_count"] >= 2
                 and not short["assembly_terminal_last"] and not long["assembly_terminal_last"],
                 "Preserved group control was mislabeled as a wagon-wide terminal last")
    edges = {(row["agent_id"], row["job_id"]): row for row in pre["feasible_edges"]}
    _require(len(edges) == len(pre["feasible_edges"]), "Duplicate pre-action feasible edge")
    jobs_by_id = {row["job_id"]: row for row in case["jobs"]}
    for row in pre["feasible_edges"]:
        expected = by_key.get(row["leg_key"])
        _require(expected is not None and row["kind"] == expected["kind"]
                 and row["wagon_id"] == expected["wagon_id"] and row["phase"] == expected["phase"]
                 and row["part_ids"] == expected["part_ids"]
                 and row["parent_id"] == expected["parent_id"],
                 "Feasible edge kind/wagon/phase/parts differ from frozen BOM identity")
        actual_job = jobs_by_id.get(row["job_id"])
        _require(actual_job is not None and row["released_s"] == actual_job["released_s"]
                 and row["due_s"] == actual_job["due_s"],
                 "Feasible edge release/due evidence differs from its actual known job")
        outstanding = pre["terminal_facts"]["wagons"][str(row["wagon_id"])][
            "outstanding_terminal_leg_keys"
        ]
        outstanding_assembly = pre["terminal_facts"]["wagons"][str(row["wagon_id"])][
            "outstanding_assembly_leg_keys"
        ]
        expected_assembly_count = (
            len(outstanding_assembly) if row["phase"] in {"return", "nested_return"} else None
        )
        expected_count = len(outstanding) if row["phase"] == "return" else None
        _require(row["terminal_outstanding_count"] == expected_count
                 and row["terminal_last"] == bool(
                     row["phase"] == "return" and row["leg_key"] in outstanding
                     and len(outstanding) == 1
                 ), "Feasible edge terminal status was fabricated")
        _require(row["assembly_outstanding_count"] == expected_assembly_count
                 and row["assembly_terminal_last"] == bool(
                     row["phase"] in {"return", "nested_return"}
                     and row["leg_key"] in outstanding_assembly and len(outstanding_assembly) == 1
                 ), "Feasible edge nine-parent terminal status was fabricated")
        _require(row["tour_duration_s"] == row["empty_s"] + row["loaded_s"] + 2.0 * row["dock_s"]
                 and row["route_intervals"], "Feasible tour duration/route intervals are invalid")
    for row in (short, long):
        _require(edges.get((row["agent_id"], row["job_id"])) == row,
                 "Target is absent from or differs from the actual pre-action frontier")
        _require(all(isfinite(float(row[key])) for key in (
            "raw_dispatch_cost_s", "policy_score", "empty_s", "loaded_s", "dock_s", "tour_duration_s",
        )), "Non-finite target route evidence")
    transitions = pre["known_empty_transitions"]
    for transition in transitions:
        previous = jobs_by_id.get(transition["previous_job_id"])
        following = jobs_by_id.get(transition["next_job_id"])
        _require(previous is not None and following is not None
                 and previous["released_s"] <= pre["now_s"]
                 and following["released_s"] <= pre["now_s"]
                 and previous["job_id"] != following["job_id"]
                 and isfinite(float(transition["empty_s"])) and transition["empty_s"] >= 0.0,
                 "Continuation evidence contains an unknown, future, duplicate, or non-finite transition")
    expected_rules = evaluate_simple_rules(
        pre["now_s"], pre["feasible_edges"], transitions, case["target"],
    )
    _require(pre["simple_rule_observations"] == expected_rules,
             "Simple-rule choices differ from the independent same-prestate evaluation")
    _require(case["competition"]["triggered"]
             and case["competition"]["single_carrier_scarcity_detected"],
             "Actual eligible-edge matching did not isolate single-carrier competition")
    _require(len(case["interventions"]) == 1, "Physical arm does not have exactly one intervention")
    intervention = case["interventions"][0]
    chosen = case["target"][case["arm"]]
    _require(intervention["pair"] == [chosen["agent_id"], chosen["job_id"]]
             and intervention["now_s"] == pre["now_s"]
             and intervention["request_count"] == 1
             and intervention["trigger_mode"] == case["trigger_mode"],
             "Arm intervened on the wrong request, count, mode, or tick")
    epoch = case["target_epoch"]
    _require(epoch["input_sha256"] == pre["input_sha256"]
             and epoch["prepolicy_edge_sha256"] == pre["eligible_sha256"]
             and epoch["prepolicy_pairs"] == pre["feasible_pairs"],
             "Committed epoch differs from the matched pre-action frontier")
    _require(epoch["committed_pairs"] == [intervention["pair"]]
             and not epoch["failed_pairs"] and not epoch["unattempted_pairs"],
             "Selected request did not reach exactly one lawful commitment")
    commits = case["execution_commits"]
    assigned = case["assigned_events"]
    _require(len(commits) == len(assigned) == 36, "Real run does not contain 36 assignments")
    prior = pre["prior_assigned_events"]
    _require([{key: row[key] for key in ("time_s", "agent_id", "job_id", "leg_key", "wagon_id")}
              for row in prior] == [{key: row[key] for key in ("time_s", "agent_id", "job_id", "leg_key", "wagon_id")}
                                    for row in assigned[:len(prior)]],
             "Pre-action commitments were overwritten")
    _require(len({row["job_id"] for row in commits}) == 36
             and len({row["job_id"] for row in case["jobs"]}) == 36,
             "Physical job identities are missing or duplicated")
    target_commits = [row for row in commits if row["assigned_s"] == pre["now_s"]]
    _require(len(target_commits) == 1, "Target epoch does not have exactly one actual route commit")
    target_commit = target_commits[0]
    milestones = [row["milestone"] for row in target_commit["steps"]]
    chosen_job = next(row for row in case["jobs"] if row["job_id"] == chosen["job_id"])
    _require(target_commit["job_id"] == chosen["job_id"]
             and target_commit["agent_id"] == chosen["agent_id"]
             and target_commit["leg_key"] == chosen["leg_key"]
             and len(target_commit["precommit_reservation_sha256"]) == 64
             and target_commit["postcommit_reservation_sha256"]
             != target_commit["precommit_reservation_sha256"]
             and target_commit["committed_tour_duration_s"]
             == sum(row["seconds"] for row in target_commit["steps"])
             and all(isfinite(row["seconds"]) and row["seconds"] >= 0.0
                     for row in target_commit["steps"])
             and "picked" in milestones and "delivered" in milestones
             and chosen_job["agent_id"] == chosen["agent_id"]
             and chosen_job["picked_s"] is not None and chosen_job["delivered_s"] is not None,
             "Target choice did not close through an actual feasible route/receipt chain")
    trace = case["trace"]
    _require(trace["decision_traces_omitted"] == trace["receipt_traces_omitted"] == 0
             and len(trace["receipts"]) == 72, "Bounded physical trace omitted receipts")
    _require(case["physical_receipts"]["valid"] and case["independent_bom_demand"]["valid"],
             "Physical or independent BOM receipts are invalid")
    physical = case["physical"]
    _require(physical["wagons_completed"] == physical["wagons_inducted"] == 2
             and physical["verified_agv_legs_count"] == physical["expected_legs_count"] == 36
             and physical["collisions"] == physical["exclusive_violations"] == 0
             and physical["deadlocks"] == 0, "Physical run did not close cleanly")
    _require(all(value == 0 for value in case["end_backlog"].values()), "Physical backlog remains")
    _require(case["battery_acceptance"]["accepted"] is True
             and case["battery_acceptance"]["trace_complete"] is True
             and case["raw_energy_audit"]["raw_reserve_breach_count"] == 0,
             "Raw energy evidence is incomplete or unsafe")
    assemblies = [row for row in case["operations"] if row["stage"] == "assembly"]
    _require(len(assemblies) == 2 and all(row["started_s"] is not None and row["finished_s"] is not None
                                         for row in assemblies), "Actual assembly timing is incomplete")
    for assembly in assemblies:
        returns = [row for row in case["jobs"] if row["wagon_id"] == assembly["wagon_id"]
                   and row["phase"] in {"return", "nested_return"}]
        _require(len(returns) == 9 and all(row["delivered_s"] is not None for row in returns)
                 and assembly["started_s"] == max(row["delivered_s"] for row in returns),
                 "Actual terminal join and assembly start differ")


def _energy_view(case: dict[str, Any]) -> dict[str, Any]:
    raw = case["raw_energy_audit"]
    return {
        "trace_sha256": raw["trace_sha256"],
        "accepted": case["battery_acceptance"]["accepted"],
        "raw_reserve_breach_count": raw["raw_reserve_breach_count"],
        "per_agent": {
            agent: {key: row[key] for key in (
                "minimum_raw_energy_kwh", "minimum_raw_soc", "minimum_time_s", "reserve_energy_kwh",
            )} for agent, row in raw["per_agent"].items()
        },
    }


def compare_physical_arms(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    """Compare validated arms without converting one pair into a policy ranking."""
    validate_physical_arm(left)
    validate_physical_arm(right)
    _require(left["exogenous_input"] == right["exogenous_input"]
             and left["exogenous_sha256"] == right["exogenous_sha256"],
             "Physical exogenous inputs differ")
    _require(left["continuation"] == right["continuation"], "Physical continuations differ")
    _require(left["r3_audit"] == right["r3_audit"], "Physical R3 audit scopes differ")
    _require(left["preaction"] == right["preaction"], "Physical pre-action states differ")
    left_action = left["interventions"][0]["pair"]
    right_action = right["interventions"][0]["pair"]
    if left_action == right_action:
        return {
            "status": "equivalent_same_action", "evidence_valid": True,
            "controlled_first_action_contrast": False,
            "reason": "the matched first request and all pre-action evidence are identical",
            "policy_ranking": None,
        }
    _require(left["arm"] != right["arm"], "Different actions were mislabeled as the same arm")
    _require(left["trigger_mode"] == right["trigger_mode"]
             and left["preaction"]["prior_assignment_count"]
             == right["preaction"]["prior_assignment_count"]
             and left["interventions"][0]["request_count"]
             == right["interventions"][0]["request_count"] == 1,
             "Contrast does not preserve setup and equal assignment counts")
    left_by_job = {row["job_id"]: row for row in left["execution_commits"]}
    right_by_job = {row["job_id"]: row for row in right["execution_commits"]}
    common = sorted(set(left_by_job) & set(right_by_job))
    spatial_changes = [job_id for job_id in common
                       if left_by_job[job_id]["spatial_route_sha256"]
                       != right_by_job[job_id]["spatial_route_sha256"]]
    route_timing_changes = [job_id for job_id in common
                            if left_by_job[job_id]["route_timing_sha256"]
                            != right_by_job[job_id]["route_timing_sha256"]]
    left_jobs = {row["job_id"]: row for row in left["jobs"]}
    right_jobs = {row["job_id"]: row for row in right["jobs"]}
    delivery_changes = [job_id for job_id in common
                        if left_jobs[job_id]["delivered_s"] != right_jobs[job_id]["delivered_s"]]
    assembly = {}
    for wagon_id in (0, 1):
        def view(case):
            operation = next(row for row in case["operations"]
                             if row["stage"] == "assembly" and row["wagon_id"] == wagon_id)
            returns = [row for row in case["jobs"] if row["wagon_id"] == wagon_id
                       and row["phase"] in {"return", "nested_return"}]
            return {"join_s": max(row["delivered_s"] for row in returns),
                    "assembly_start_s": operation["started_s"],
                    "assembly_finished_s": operation["finished_s"]}
        lrow, rrow = view(left), view(right)
        assembly[str(wagon_id)] = {
            "left": lrow, "right": rrow,
            "right_minus_left": {key: rrow[key] - lrow[key] for key in lrow},
        }
    target_receipts = {}
    for case in (left, right):
        keys = {case["target"]["short"]["leg_key"], case["target"]["long"]["leg_key"]}
        target_receipts[case["arm"]] = [
            row for row in case["trace"]["receipts"] if row["leg_key"] in keys
        ]
    terminal = left["trigger_mode"] == "terminal_parent"
    return {
        "status": (
            "valid_terminal_parent_first_action_contrast" if terminal
            else "group_level_negative_control_not_wagon_last"
        ),
        "evidence_valid": True,
        "controlled_first_action_contrast": True,
        "terminal_parent_contrast": terminal,
        "group_level_negative_control": not terminal,
        "negative_control_reason": (
            None if terminal else
            "the long leg is last of its (wagon, kind, phase) group but has >=2 direct terminal parents"
        ),
        "intervention": classify_intervention(
            [str(left_action[1])], [str(right_action[1])],
        ),
        "matched_exogenous_preaction_and_continuation": True,
        "first_action": {"left": left_action, "right": right_action},
        "assignment_order_changed": [row["job_id"] for row in left["assigned_events"]] != [
            row["job_id"] for row in right["assigned_events"]
        ],
        "timing_vs_path": {
            "common_job_count": len(common),
            "spatial_route_changed_job_ids": spatial_changes,
            "route_timing_changed_job_ids": route_timing_changes,
            "delivery_time_changed_job_ids": delivery_changes,
            "spatial_path_effect_observed": bool(spatial_changes),
            "timing_effect_observed": bool(route_timing_changes or delivery_changes),
            "interpretation": (
                "The intervention changes a request, not a route algorithm. Later reservation state "
                "can change paths and times; terminal equivalence does not erase intermediate effects."
            ),
        },
        "target_receipts": target_receipts,
        "preaction_versus_committed_tour_duration_s": {
            case["arm"]: {
                "preaction_feasible": case["target"][case["arm"]]["tour_duration_s"],
                "committed": next(
                    row["committed_tour_duration_s"] for row in case["execution_commits"]
                    if row["assigned_s"] == case["preaction"]["now_s"]
                ),
            } for case in (left, right)
        },
        "reservation_commit_chain": {
            case["arm"]: {
                key: value for key, value in next(
                    row for row in case["execution_commits"]
                    if row["assigned_s"] == case["preaction"]["now_s"]
                ).items() if key in {
                    "assigned_s", "agent_id", "job_id", "leg_key", "precommit_reservation_sha256",
                    "postcommit_reservation_sha256", "route_sha256", "spatial_route_sha256",
                    "route_timing_sha256", "committed_tour_duration_s",
                }
            } for case in (left, right)
        },
        "assembly": assembly,
        "terminal_assembly_timing_equivalent": all(
            row["right_minus_left"]["join_s"] == 0
            and row["right_minus_left"]["assembly_start_s"] == 0
            and row["right_minus_left"]["assembly_finished_s"] == 0
            for row in assembly.values()
        ),
        "energy": {
            "left": _energy_view(left), "right": _energy_view(right),
            "trace_changed": _energy_view(left)["trace_sha256"] != _energy_view(right)["trace_sha256"],
        },
        "policy_ranking": None,
        "r3_layout_comparability": left["r3_audit"]["layout_comparability"],
        "cross_layout_charger_equivalence": False,
        "scope": "one deterministic isolated replay pair; no generalization or outcome ranking",
    }


def run_physical_controls() -> dict[str, Any]:
    negative_arms = {arm: execute_physical_arm(arm, GROUP_SETUP) for arm in ("short", "long")}
    negative = {
        "setup_id": GROUP_SETUP, "arms": negative_arms,
        "comparison": compare_physical_arms(negative_arms["short"], negative_arms["long"]),
        "equivalent_same_action_control": compare_physical_arms(
            negative_arms["short"], copy.deepcopy(negative_arms["short"]),
        ),
    }
    short = execute_physical_arm("short", TERMINAL_SETUP)
    if short["status"] == "valid_untriggered":
        validate_untriggered_arm(short)
    if short["status"] == "valid_untriggered":
        terminal: dict[str, Any] = short
    else:
        terminal_arms = {
            "short": short, "long": execute_physical_arm("long", TERMINAL_SETUP),
        }
        terminal = {
            "setup_id": TERMINAL_SETUP, "status": "triggered", "triggered": True,
            "evidence_valid": True, "arms": terminal_arms,
            "comparison": compare_physical_arms(terminal_arms["short"], terminal_arms["long"]),
            "equivalent_same_action_control": compare_physical_arms(
                terminal_arms["short"], copy.deepcopy(terminal_arms["short"]),
            ),
            "policy_ranking": None,
        }
    return {
        "schema_version": SCHEMA_VERSION, "development_only": True,
        "evidence_valid": True, "physical_actuation_enabled": False,
        "map": "Workshop-F-100v2", "time_unit": "seconds",
        "group_level_negative_control": negative,
        "terminal_parent_contrast": terminal,
        "last_kit_risk_scope": copy.deepcopy(LAST_KIT_RISK_SCOPE),
        "limitations": [
            "Two fixed authored two-wagon setups and one pre-authored W1 bogie-time change; no sweep or tuning.",
            "The selector is experimental; production reservations, receipts, and energy are existing driver outputs.",
            "Zero simulated decision latency; selector wall time is not added to the simulated clock.",
            "Uncalibrated simulation is not field acceptance, generalization, or industrial certification.",
        ],
    }


def run_second_layout_controls() -> dict[str, Any]:
    """Replay the unchanged positive fixture on authored Workshop-F without charging."""
    original = _fixed_exogenous(TERMINAL_SETUP)
    authored = _fixed_exogenous(SECOND_LAYOUT_SETUP)
    _require(original["workload"] == authored["workload"]
             and original["config"]["bay_capacities"] == authored["config"]["bay_capacities"]
             and original["config"]["fleet_size"] == authored["config"]["fleet_size"]
             and original["config"]["fleet_mix_override"] == authored["config"]["fleet_mix_override"],
             "Second layout did not preserve the positive fixture, capacities, or fleet")
    short = execute_physical_arm("short", SECOND_LAYOUT_SETUP)
    if short["status"] == "valid_untriggered":
        validate_untriggered_arm(short)
    if short["status"] == "valid_untriggered":
        terminal: dict[str, Any] = short
    else:
        arms = {"short": short, "long": execute_physical_arm("long", SECOND_LAYOUT_SETUP)}
        terminal = {
            "setup_id": SECOND_LAYOUT_SETUP, "status": "triggered", "triggered": True,
            "evidence_valid": True, "arms": arms,
            "comparison": compare_physical_arms(arms["short"], arms["long"]),
            "equivalent_same_action_control": compare_physical_arms(
                arms["short"], copy.deepcopy(arms["short"]),
            ),
            "policy_ranking": None,
        }
    return {
        "schema_version": SCHEMA_VERSION, "development_only": True,
        "evidence_valid": True, "physical_actuation_enabled": False,
        "map": "Workshop-F", "time_unit": "seconds",
        "terminal_parent_contrast": terminal,
        "r3_audit": short["r3_audit"],
        "simple_rule_observations": (
            short["preaction"]["simple_rule_observations"] if "arms" in terminal else {
                "status": "unavailable_valid_untriggered", "rules": None,
                "reason": "no new qualifying trigger/prestate was available",
                "rule_rollout_executed": False, "policy_ranking": None,
            }
        ),
        "fixture_identity": {
            "source_setup_id": TERMINAL_SETUP, "same_two_wagon_workload": True,
            "workload_sha256": _digest(authored["workload"]),
            "retuned": False, "sweeps": 0, "fake_releases": False, "capacity_overrides_added": False,
        },
        "limitations": [
            "One pre-authored layout replay of the unchanged positive fixture; no retuning or sweep.",
            "Workshop-F has no authored charging: R3 is audit-only with no synthetic chargers.",
            "R3 and charger observations are noncomparable with Workshop-F-100v2.",
            "A valid untriggered result is evidence of no qualifying frontier, not a negative outcome claim.",
            "Simple-rule choices are same-prestate observations, not natural H7/UOK choices or rankings.",
        ],
        "policy_ranking": None,
    }


def _model(jobs: tuple[Job, ...], **kwargs: Any) -> HandModel:
    return HandModel(jobs=jobs, **kwargs)


def _heuristic_comparison(model: HandModel) -> dict[str, Any]:
    rows = {}
    for name in HEURISTICS:
        order = heuristic_order(model, name)
        result = evaluate_schedule(model, {"V0": order})
        rows[name] = {"order": list(order),
                      "total_tardiness_minutes": result["total_tardiness_minutes"]}
    return {"heuristics": rows, "tiny_enumeration": enumerate_tiny(model),
            "comparison_scope": "report observations only; no heuristic ranking"}


def run_hand_controls() -> dict[str, Any]:
    """Evaluate only the pre-authored minute-scale controls."""
    positive = _model((
        Job("A", 2, 12, sibling_ready_minutes=12),
        Job("B", 6, 6, sibling_ready_minutes=0),
    ))
    negative = _model((
        Job("A", 2, 12, sibling_ready_minutes=12),
        Job("B", 6, 6, sibling_ready_minutes=12),
    ))
    reverse = _model((
        Job("A", 2, 2, sibling_ready_minutes=0),
        Job("B", 6, 12, sibling_ready_minutes=12),
    ))
    continuation = _model(
        (
            Job("A", 2, 100, destination="N"),
            Job("B", 2, 100, destination="F"),
        ),
        continuation=(Job("C", 3, 10, release_minutes=3, origin="N", destination="N"),),
        roads=(Road("H", "N", 1), Road("H", "F", 1), Road("N", "F", 4)),
    )
    cases = {}
    for name, model in (("positive", positive), ("negative", negative),
                        ("reverse", reverse), ("continuation_value", continuation)):
        ab = evaluate_schedule(model, {"V0": ("A", "B")})
        ba = evaluate_schedule(model, {"V0": ("B", "A")})
        cases[name] = {
            "A_then_B": ab, "B_then_A": ba,
            "intervention": classify_intervention(("A", "B"), ("B", "A")),
            "heuristic_and_tiny_enumeration": _heuristic_comparison(model),
        }
    two_vehicle = HandModel(jobs=positive.jobs, vehicles=(Vehicle("V0"), Vehicle("V1")))
    parallel = evaluate_schedule(two_vehicle, {"V0": ("A",), "V1": ("B",)})
    deferral = classify_intervention(("A", "B"), ("A",))
    replacement = classify_intervention(("A", "B"), ("C", "B"))
    return {
        "schema_version": SCHEMA_VERSION, "development_only": True,
        "evidence_valid": True, "time_unit": "minutes",
        "map_scope": "abstract hand graph; separate from Workshop-F-100v2 and physical seconds",
        "cases": cases,
        "equivalent_extra_agent_control": {
            "schedule": parallel,
            "one_vehicle_positive_total_tardiness_minutes": cases["positive"]["A_then_B"][
                "total_tardiness_minutes"
            ],
            "competition_removed": True,
            "equivalent_to_positive_enumerated_min": (
                parallel["total_tardiness_minutes"]
                == cases["positive"]["heuristic_and_tiny_enumeration"]["tiny_enumeration"][
                    "enumerated_min_total_tardiness_minutes"
                ]
            ),
        },
        "distinct_intervention_controls": {"deferral": deferral, "replacement": replacement},
        "limitations": [
            "Sibling-ready times and due dates are authored hand inputs, not physical measurements.",
            "Tiny enumeration covers only the authored permutations and fixed released continuation.",
            "Heuristic observations are not rankings or claims about the real-map driver.",
        ],
    }


def _compact_arm(case: dict[str, Any]) -> dict[str, Any]:
    return {
        "arm": case["arm"], "scenario_id": case["scenario_id"],
        "setup_id": case["setup_id"], "trigger_mode": case["trigger_mode"],
        "exogenous_sha256": case["exogenous_sha256"],
        "preaction": case["preaction"], "target": case["target"],
        "interventions": case["interventions"], "physical": case["physical"],
        "r3_audit": case["r3_audit"], "arm_choice_provenance": case["arm_choice_provenance"],
        "target_reservation_commit": next(
            row for row in case["execution_commits"]
            if row["assigned_s"] == case["preaction"]["now_s"]
        ),
        "assembly": [row for row in case["operations"] if row["stage"] == "assembly"],
        "battery_acceptance": case["battery_acceptance"], "energy": _energy_view(case),
        "physical_receipts_valid": case["physical_receipts"]["valid"],
        "independent_bom_valid": case["independent_bom_demand"]["valid"],
        "final_reservations": case["final_reservations"],
    }


def run_controls(controls: str = "all") -> dict[str, Any]:
    _require(controls in {"all", "hand", "physical", "second-layout"}, "Unknown control group")
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION, "development_only": True,
        "evidence_valid": True, "controls": controls, "physical_actuation_enabled": False,
        "field_acceptance": False, "policy_ranking": None,
    }
    if controls in {"all", "hand"}:
        result["hand_model"] = run_hand_controls()
    if controls in {"all", "physical"}:
        physical = run_physical_controls()
        result["physical"] = dict(physical)
        for section in ("group_level_negative_control", "terminal_parent_contrast"):
            if "arms" in physical[section]:
                result["physical"][section] = {
                    key: value for key, value in physical[section].items() if key != "arms"
                }
                result["physical"][section]["arms"] = {
                    key: _compact_arm(value) for key, value in physical[section]["arms"].items()
                }
    if controls == "second-layout":
        second = run_second_layout_controls()
        result["second_layout"] = dict(second)
        terminal = second["terminal_parent_contrast"]
        if "arms" in terminal:
            result["second_layout"]["terminal_parent_contrast"] = {
                key: value for key, value in terminal.items() if key != "arms"
            }
            result["second_layout"]["terminal_parent_contrast"]["arms"] = {
                key: _compact_arm(value) for key, value in terminal["arms"].items()
            }
    _canonical(result)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--controls", required=True, choices=("all", "hand", "physical", "second-layout"))
    parser.add_argument("--development-only", action="store_true")
    args = parser.parse_args(argv)
    try:
        _require(args.development_only, "--development-only is mandatory")
        report = run_controls(args.controls)
        print(json.dumps(report, sort_keys=True, indent=2, allow_nan=False))
        return 0
    except (EvidenceError, HandModelError, ValueError, RuntimeError, OSError) as exc:
        print(json.dumps({
            "schema_version": SCHEMA_VERSION, "development_only": True,
            "controls": args.controls, "status": "invalid", "evidence_valid": False,
            "physical_actuation_enabled": False, "field_acceptance": False, "reason": str(exc),
        }, sort_keys=True, indent=2, allow_nan=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
