"""In-memory B1 first-round deferral attribution on the combined development fixture.

Two predetermined UOK-RH rows are replayed, then independent control and M+ arms
are executed.  The only treatment is appending eligible edge (0, 0) to the first
actual match.  This is a diagnostic counterexample study, not a policy ranking,
new model, benchmark, actuation path, or industrial acceptance result.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from dataclasses import asdict, replace
from hashlib import sha256
from math import fsum, isclose
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.algorithms.deta import RouteRequest  # noqa: E402
from amr_sched.algorithms.uok_rh import (  # noqa: E402
    EntityKeyedCRN,
    PrefixAction,
    _candidate_key,
    rollout_prefix_action,
    validate_prefix,
)
from amr_sched.unified_runtime.physical_9part_runtime import (  # noqa: E402
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.scenario_loader import load_scenario  # noqa: E402
from tools import check_stage_i_combined as combined  # noqa: E402

SCHEMA_VERSION = "stage-i-b1-deferral/1"
TARGET = (0, 0)
ARMS = ("control", "treatment")
OUTCOME_FIELDS = (
    "scalar_cost", "tardiness", "integrated_tardiness", "n_3h", "e_3h",
    "pre_tard_slack", "hall_opp_cost", "corridor_delay_sum", "self_cost_sum",
    "join_residual", "terminal_value",
)


class EvidenceError(ValueError):
    """The narrow intervention or its physical evidence failed closed."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise EvidenceError(message)


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value: Any) -> str:
    return sha256(_canonical(value).encode("utf-8")).hexdigest()


def _pairs(requests: Any) -> tuple[tuple[int, int], ...]:
    return tuple((int(row.carrier_id), int(row.job_id)) for row in requests)


def _pair_lists(values: Any) -> list[list[int]]:
    return [[int(aid), int(jid)] for aid, jid in values]


def _action(snapshot: Any, pairs: tuple[tuple[int, int], ...]) -> PrefixAction:
    assigned = {jid for _, jid in pairs}
    return PrefixAction(
        pairs,
        deferred_jobs=frozenset(leg.job_id for leg in snapshot.decision_transports
                                if leg.job_id not in assigned),
    )


def _outcome(row: Any) -> dict[str, Any]:
    return {
        **{key: getattr(row, key) for key in OUTCOME_FIELDS},
        "wagon_completion_s": {str(key): value for key, value in row.wagon_completion_s.items()},
        "prefix_deliveries": {str(key): value for key, value in row.prefix_deliveries.items()},
        "prefix_delays": {str(key): value for key, value in row.prefix_delays.items()},
    }


def _recompose(row: dict[str, Any]) -> float:
    return fsum((
        row["tardiness"], row["integrated_tardiness"] / 10800.0, row["e_3h"],
        row["pre_tard_slack"], row["join_residual"], 0.10 * row["corridor_delay_sum"],
        0.05 * row["self_cost_sum"], 120.0 * row["hall_opp_cost"],
    ))


def _key(row: Any, action: PrefixAction, variant: str) -> dict[str, Any]:
    original = _candidate_key(row, action, variant)
    return {
        "primary": list(original[:4]),
        "action_key_sha256": sha256(repr(original[4]).encode("utf-8")).hexdigest(),
        "deferred_count": len(action.deferred_jobs),
    }


def _paired_scoring(snapshot: Any, cfg: Any, epoch: dict[str, Any],
                    control: PrefixAction, treatment: PrefixAction) -> dict[str, Any]:
    """Evaluate the two visible actions with the original paired rollout function."""
    crn = EntityKeyedCRN(cfg.seed + 1000003 * cfg.epoch_index)
    scenarios = (
        0, *range(1, cfg.n_search_scenarios),
        *(1000 + index for index in range(cfg.n_val_scenarios)),
    )
    paired = []
    for scenario in scenarios:
        rows = [
            rollout_prefix_action(
                snapshot, action, crn=crn, scenario_idx=scenario,
                enable_hall_price=cfg.enable_hall_opportunity_price,
            )
            for action in (control, treatment)
        ]
        records = [_outcome(row) for row in rows]
        for record in records:
            _require(isclose(record["scalar_cost"], _recompose(record), abs_tol=1e-7),
                     "Original rollout scalar decomposition does not close")
        paired.append({
            "scenario": scenario,
            "M": records[0], "M_plus": records[1],
            "M_plus_minus_M_cost": records[1]["scalar_cost"] - records[0]["scalar_cost"],
        })
    nominal = paired[0]
    terms = epoch["score_terms"]
    _require(isclose(nominal["M"]["scalar_cost"], terms["uok_chosen_cost"], abs_tol=1e-7)
             and isclose(nominal["M_plus"]["scalar_cost"], terms["uok_incumbent_cost"],
                         abs_tol=1e-7),
             "Paired rollout differs from the traced UOK costs")
    without_hall = [
        rollout_prefix_action(snapshot, action, crn=crn, scenario_idx=0, enable_hall_price=False)
        for action in (control, treatment)
    ]
    hall_keys = [_key(row, action, cfg.objective_variant)
                 for row, action in zip(without_hall, (control, treatment))]
    full_rows = [
        rollout_prefix_action(snapshot, action, crn=crn, scenario_idx=0)
        for action in (control, treatment)
    ]
    full_keys = [_key(row, action, cfg.objective_variant)
                 for row, action in zip(full_rows, (control, treatment))]
    same_clock = all(
        isclose(wagon.due_s, wagon.exogenous_release_s + wagon.turnaround_limit_s)
        for wagon in snapshot.wagons
    )
    same_loss = same_clock and all(
        isclose(row[arm]["tardiness"], row[arm]["e_3h"], abs_tol=1e-9)
        for row in paired for arm in ("M", "M_plus")
    )
    reduced_rows = [replace(row, scalar_cost=row.scalar_cost - row.e_3h) for row in full_rows]
    reduced_keys = [_key(row, action, cfg.objective_variant)
                    for row, action in zip(reduced_rows, (control, treatment))]
    leave_one = {arm: row.scalar_cost for arm, row in zip(("M", "M_plus"), reduced_rows)}
    original_order = "M" if full_keys[0]["primary"] < full_keys[1]["primary"] else "M_plus"
    reduced_order = "M" if reduced_keys[0]["primary"] < reduced_keys[1]["primary"] else "M_plus"
    no_hall_order = "M" if hall_keys[0]["primary"] < hall_keys[1]["primary"] else "M_plus"
    return {
        "evaluation_kind": "original UOK rollout counterfactual, not physical evidence",
        "seed": cfg.seed, "epoch_index": cfg.epoch_index,
        "crn_master_seed": crn.master_seed, "use_crn": cfg.use_crn,
        "scenario_ids": list(scenarios), "paired": paired,
        "candidate_keys": {"M": full_keys[0], "M_plus": full_keys[1]},
        "admission": {
            "gate_reason": terms["uok_gate_reason"],
            "search_advantage_M_over_M_plus": terms["uok_search_advantage"],
            "validation_advantage_M_over_M_plus": terms["uok_validation_advantage"],
            "validation_lcb": terms["uok_validation_lcb"],
            "min_advantage_margin_s": cfg.min_advantage_margin_s,
        },
        "clock_and_weight_contract": {
            "wagons": [asdict(wagon) for wagon in snapshot.wagons],
            "tardiness": "sum wagon weight * max(0, completion - due_s)",
            "integrated_tardiness_weight": "wagon weight / 10800, same due_s, capped at now+10800",
            "e_3h": "sum max(0, completion - exogenous_release_s - turnaround_limit_s)",
            "corridor_delay_weight": 0.10, "self_cost_weight": 0.05, "hall_weight": 120.0,
        },
        "duplicate_check": {
            "same_deadline": same_clock, "tardiness_equals_e_3h": same_loss,
            "nonzero_duplicate_loss": same_loss and any(
                row[arm]["e_3h"] > 0.0 for row in paired for arm in ("M", "M_plus")
            ),
            "equivalent_merge": "tardiness + e_3h retained as one sum; scalar is unchanged",
            "merged_scalar_matches_original": all(
                isclose(row.scalar_cost, fsum((
                    row.tardiness + row.e_3h, row.integrated_tardiness / 10800.0,
                    row.pre_tard_slack, row.join_residual, 0.10 * row.corridor_delay_sum,
                    0.05 * row.self_cost_sum, 120.0 * row.hall_opp_cost,
                )), abs_tol=1e-9)
                for row in full_rows
            ),
            "leave_one_out_scalar": leave_one,
            "leave_one_out_candidate_keys": {"M": reduced_keys[0], "M_plus": reduced_keys[1]},
            "leave_one_out_M_advantage": leave_one["M_plus"] - leave_one["M"],
            "original_preferred_action": original_order,
            "leave_one_out_preferred_action": reduced_order,
            "ranking_changed": original_order != reduced_order,
        },
        "existing_hall_ablation": {
            "description": "Only the existing enable_hall_price flag is disabled; no new term.",
            "M": _outcome(without_hall[0]), "M_plus": _outcome(without_hall[1]),
            "candidate_keys": {"M": hall_keys[0], "M_plus": hall_keys[1]},
            "original_preferred_action": original_order,
            "ablation_preferred_action": no_hall_order,
            "pairwise_order_changed": original_order != no_hall_order,
            "solver_rejected_or_accepted_by_this_ablation": "unknown; solver was not rerun",
        },
    }


def _predecision(driver: Any, match: tuple[tuple[int, int], ...]) -> dict[str, Any]:
    bridge = driver._physical_policy_bridge
    state = bridge.state
    view = state.view.to_dict()
    production = driver._production_trace["decisions"][0]
    return {
        "snapshot_access": "read-only physical projection before first apply",
        "snapshot_sha256": state.input_sha256,
        "projection": view,
        "known_tasks": [{
            "job_id": leg.job_id, "wagon_id": leg.wagon_id, "phase": leg.phase,
            "component": leg.component, "released_s": leg.released_s, "due_s": leg.due_s,
            "eligible_agents": list(leg.eligible_agents), "commitment_tier": leg.commitment_tier,
        } for leg in state.snapshot.decision_transports],
        "station_order": copy.deepcopy(production["selected_orders"]),
        "vehicle_classes": {str(agent.id): agent.vehicle.name for agent in driver.engine.agents},
        "irrevocable_commitments": {
            "locked_transports": [{
                "job_id": leg.job_id, "agent_id": leg.assigned_agent,
                "commitment_tier": leg.commitment_tier,
            } for leg in state.snapshot.locked_transports],
            "locked_operations": [row["op_key"] for row in view["operations"] if row["locked"]],
            "calendar_bookings": copy.deepcopy(view["calendar_bookings"]),
        },
        "candidate_edges": _pair_lists(sorted(state.eligible)),
        "match_M": _pair_lists(match),
    }


def _reservations(engine: Any, owner: str) -> dict[str, Any]:
    return {
        "exclusive": {
            resource: [list(row) for row in rows if row[2] == owner]
            for resource, rows in sorted(engine.calendar.bookings.items())
            if any(row[2] == owner for row in rows)
        },
        "following": {
            resource: [list(row) for row in rows if row[3] == owner]
            for resource, rows in sorted(engine.calendar.follow_bookings.items())
            if any(row[3] == owner for row in rows)
        },
    }


def _assignment_audit(engine: Any, agent: Any, job: Any, result: Any) -> dict[str, Any]:
    assigned = result is not False and job.id not in engine.pending
    return {
        "agent_id": agent.id, "job_id": job.id, "assigned": assigned,
        "route_steps": [{
            "resource": step.resource, "seconds": step.seconds, "milestone": step.milestone,
        } for step in agent.steps] if assigned else [],
        "reservations": _reservations(engine, str(job.id)) if assigned else {},
        "calendar_epoch": engine.calendar.epoch,
    }


def _check_first_commit(epoch: dict[str, Any], expected: tuple[tuple[int, int], ...]) -> None:
    actual = tuple((row[0], row[1]) for row in epoch["committed_pairs"])
    _require(actual == expected, f"First apply rejected M/M+: {epoch['failed_pairs']!r}; "
                               f"committed={actual!r}; unattempted={epoch['unattempted_pairs']!r}")
    _require(not epoch["failed_pairs"] and not epoch["unattempted_pairs"],
             f"First apply has rejection evidence: {epoch!r}")


def _task_rows(driver: Any) -> list[dict[str, Any]]:
    epochs = driver._physical_policy_bridge.to_dict()["decision_epochs"]
    rows = []
    for job in sorted(driver.engine.jobs, key=lambda row: row.id):
        leg = driver.job_legs[job.id]
        pair = (job.agent, job.id)
        opportunities = [epoch for epoch in epochs
                         if list(pair) in epoch["prepolicy_pairs"]
                         and epoch["now_s"] <= job.assigned_s]
        _require(opportunities, f"Job {job.id} lacks its first-selectable frontier")
        first = min(row["now_s"] for row in opportunities)
        rows.append({
            "job_id": job.id, "agent_id": job.agent, "leg_key": leg.leg_key,
            "wagon_id": leg.wagon_id, "phase": leg.phase, "component": leg.kind,
            "released_s": float(job.released_s), "first_selectable_s": first,
            "assigned_s": float(job.assigned_s), "picked_s": job.picked_s,
            "delivered_s": job.delivered_s,
            "release_to_assigned_s": float(job.assigned_s - job.released_s),
            "first_selectable_to_assigned_s": float(job.assigned_s - first),
            "discrete_selectable_decision_count": len(opportunities),
            "continuous_selectable_wait_s": None,
            "continuous_wait_unavailable_reason": (
                "Discrete frontier observations do not prove an uninterrupted selectable interval."
            ),
            "receipt_closed": job.picked_s is not None and job.delivered_s is not None,
        })
    return rows


def _attribution(driver: Any) -> dict[str, Any]:
    tasks = _task_rows(driver)
    physical = driver._report().to_dict()
    by_wagon = {wagon_id: [row for row in tasks if row["wagon_id"] == wagon_id]
                for wagon_id in (0, 1)}
    wagons = []
    for record in physical["wagon_records"]:
        wid = record["wagon_id"]
        rows = by_wagon[wid]
        returns = [row for row in rows if row["phase"] == "return"]
        last = max(returns, key=lambda row: row["delivered_s"])
        b1 = [row for row in rows if row["leg_key"].startswith(f"W{wid:05d}/B1")]
        b2 = [row for row in rows if row["leg_key"].startswith(f"W{wid:05d}/B2")]
        wagons.append({
            "wagon_id": wid,
            "release_to_disassembly_s": record["disassembly_start_s"] - record["release_s"],
            "disassembly_to_assembly_complete_s": record["completed_s"]
                                                  - record["disassembly_start_s"],
            "disassembly_start_s": record["disassembly_start_s"],
            "assembly_start_s": record["assembly_start_s"], "completed_s": record["completed_s"],
            "last_return_leg_key": last["leg_key"],
            "last_return_delivery_s": last["delivered_s"],
            "last_return_to_assembly_start_s": record["assembly_start_s"] - last["delivered_s"],
            "b1_transports": b1, "other_bogie_b2_transports": b2,
            "material_closed": record["receipt_status"] == "completed"
                               and record["verified_agv_legs_count"] == 18
                               and record["completed_operations_count"] == 15,
        })
    final_view = driver.physical_projection()
    raw = physical["battery_summary"]["h4_energy_audit"]
    vehicles = []
    for agent in driver.engine.agents:
        own = [row for row in tasks if row["agent_id"] == agent.id]
        locked = [leg for leg in final_view.transports
                  if leg.status == "locked" and leg.assigned_agent == agent.id]
        energy = raw["per_agent"][str(agent.id)]
        vehicles.append({
            "agent_id": agent.id, "vehicle_class": agent.vehicle.name,
            "assigned_leg_count": len(own),
            "closed_leg_count": sum(row["receipt_closed"] for row in own),
            "loaded_pickup_to_delivery_s": fsum(
                row["delivered_s"] - row["picked_s"] for row in own if row["receipt_closed"]
            ),
            "remaining_assigned_leg_count": len(locked),
            "remaining_transport_work_s": fsum(leg.remaining_total_s for leg in locked),
            "minimum_raw_energy_kwh": energy["minimum_raw_energy_kwh"],
            "reserve_energy_kwh": energy["reserve_energy_kwh"],
        })
    excess = [max(0.0, row["completed_s"] - row["release_s"] - 10800.0)
              for row in physical["wagon_records"]]
    return {
        "tasks": tasks, "wagons": wagons, "vehicles": vehicles,
        "lateness": {
            "denominator_wagons": len(excess), "late_wagon_count": sum(value > 0 for value in excess),
            "max_overtime_s": max(excess, default=0.0), "cumulative_overtime_s": fsum(excess),
            "origin": "each wagon exogenous release_s + 10800; all wagons, not a completed subset",
        },
        "closure": {
            "wagons_completed": physical["wagons_completed"],
            "verified_agv_legs_count": physical["verified_agv_legs_count"],
            "production_operations": len(physical["production_order_trace"]["operations"]),
            "receipts_valid": physical["physical_receipts"]["valid"],
            "raw_energy_accepted": physical["battery_acceptance"]["accepted"],
            "collisions": physical["collisions"],
            "exclusive_violations": physical["exclusive_violations"],
            "ownership_violation_count": len(physical["ownership_violations"]),
            "unmatched_part_count": len(physical["unmatched_parts"]),
            "material_deducted": physical["wms_deducted_consumables"],
        },
    }


def _layers(case: dict[str, Any]) -> list[dict[str, Any]]:
    epoch = case["physical_report"]["physical_policy_trace"]["decision_epochs"][0]
    intervention = case["deferral"]["intervention"]
    target_rows = [row for row in case["deferral"]["attribution"]["tasks"] if row["job_id"] == 0]
    receipt = target_rows[0]
    score = epoch["score_terms"]["policy_edge_scores"]["0:0"]
    return [
        {"layer": "generation", "target": "present",
         "evidence": intervention["target"]["leg_key"]},
        {"layer": "legality_and_path", "target": "present", "score_s": score,
         "path_failure": False, "temporarily_unavailable": False},
        {"layer": "deduplication_and_truncation", "target": "unknown",
         "reason": epoch["solver_internal_pruning_unavailable_reason"]},
        {"layer": "h7_incumbent", "target": "present",
         "pairs": epoch["score_terms"]["uok_h7_incumbent_pairs"]},
        {"layer": "uok_selection_and_validation", "target": "removed_by_selected_action",
         "gate_reason": epoch["score_terms"]["uok_gate_reason"]},
        {"layer": "proposal", "target": "absent_active_deferral", "empty_proposal": False,
         "intentional_empty_proposal": False, "path_failure": False,
         "temporarily_unavailable": False},
        {"layer": "apply", "target": "absent", "failed_pairs": epoch["failed_pairs"]},
        {"layer": "eventual_receipt", "target": "committed_later",
         "assigned_s": receipt["assigned_s"], "picked_s": receipt["picked_s"],
         "delivered_s": receipt["delivered_s"]},
        {"layer": "M_plus_precheck", "target": "eligible_unused_in_M",
         "validation": intervention["M_plus_validation"]},
    ]


def execute_arm(order_mode: str, augment: bool) -> dict[str, Any]:
    """Execute one fresh arm; only the first treatment apply appends (0, 0)."""
    _require(order_mode in combined.ORDER_MODES, f"Unsupported order mode {order_mode!r}")
    config = combined.combined_config("uok_rh", order_mode)
    driver = _Physical9PartDriver(
        load_scenario(combined.FROZEN_EXOGENOUS_INPUT["scenario_id"]),
        combined.contention_workload(), config,
    )
    bridge = driver._physical_policy_bridge
    _require(bridge is not None, "UOK-RH bridge is absent")
    bridge.decision_trace_limit = combined.DECISION_TRACE_LIMIT
    bridge.receipt_trace_limit = combined.RECEIPT_TRACE_LIMIT
    first_production: dict[str, Any] = {}
    projection_digests: list[str] = []
    receipt_reviews = 0
    intervention: dict[str, Any] = {}
    first_audits: list[dict[str, Any]] = []
    capturing = False
    real_apply_production = driver._apply_production_order
    real_review = driver._review_and_pump
    real_apply = driver.engine._apply_selected_dispatch_plan
    real_assign = driver.engine._assign

    def observe_production(proposal: Any, decision: dict[str, Any]) -> Any:
        if not first_production:
            first_production.update(combined._production_domain(proposal))
        return real_apply_production(proposal, decision)

    def observe_review() -> Any:
        nonlocal receipt_reviews
        _require(driver.log_cursor == len(driver.engine.event_log),
                 "Production review preceded receipt consumption")
        _require(not driver.engine.dirty, "Production review preceded settlement")
        _require(not driver.engine.events or driver.engine.events[0][0] > driver.engine.now,
                 "Production review preceded a due event")
        production_review = driver._pump_requested
        result = real_review()
        if production_review:
            view = driver.physical_projection()
            payload = view.to_dict()
            view.to_causal_shop_snapshot()
            _require(all(resource for resource in payload["calendar_bookings"]),
                     "Projection contains an empty resource")
            projection_digests.append(_digest(payload))
        receipt_reviews += 1
        return result

    def observe_assign(agent: Any, job: Any) -> Any:
        result = real_assign(agent, job)
        if capturing:
            first_audits.append(_assignment_audit(driver.engine, agent, job, result))
        return result

    def observe_apply(plan: dict[str, Any]) -> Any:
        nonlocal capturing
        if intervention:
            return real_apply(plan)
        match = _pairs(plan["requests"])
        state = bridge.state
        expected_now = 600.0 if order_mode == "coalesced_fifo" else 60.0
        _require(state is not None and state.epoch_id == 1 and state.view.now_s == expected_now,
                 "First intervention epoch/tick drifted")
        _require(TARGET in state.eligible, "Target is absent from the legal routed frontier")
        _require(all(aid != TARGET[0] for aid, _ in match)
                 and all(jid != TARGET[1] for _, jid in match),
                 "Target vehicle/job is already used in M")
        snapshot = state.snapshot
        control = _action(snapshot, match)
        treatment = _action(snapshot, (*match, TARGET))
        validations = [validate_prefix(snapshot, action) for action in (control, treatment)]
        _require(all(row.valid for row in validations),
                 f"Prefix qualification failed: {validations!r}")
        first_epoch = bridge._epochs[-1]
        terms = first_epoch["score_terms"]
        intervention.update({
            "order_mode": order_mode, "arm": "treatment" if augment else "control",
            "epoch_id": state.epoch_id, "now_s": state.view.now_s,
            "target": {"agent_id": 0, "job_id": 0,
                       "leg_key": state.eligible[TARGET]["leg_key"],
                       "wagon_id": state.eligible[TARGET]["wagon_id"],
                       "part_ids": state.eligible[TARGET]["part_ids"], "phase": "outbound"},
            "M": _pair_lists(match), "M_plus": _pair_lists((*match, TARGET)),
            "target_unused_in_M": True, "candidate_edge_present": True,
            "M_validation": asdict(validations[0]), "M_plus_validation": asdict(validations[1]),
            "predecision": _predecision(driver, match),
            "random_stream": {
                "seed": config.seed, "epoch_index": state.epoch_id - 1,
                "effective_crn_seed": config.seed + 1000003 * (state.epoch_id - 1),
                "entity_keyed": True, "search_scenarios": [0, 1, 2, 3],
                "validation_scenarios": [1000, 1001, 1002, 1003],
            },
            "equals_h7_first_prefix": _pair_lists(treatment.ordered_pairs)
                                      == terms["uok_h7_incumbent_pairs"],
            "h7_later_results_borrowed": False,
        })
        if not augment:
            cfg = driver.engine._uok_rh_epoch_config("uok_rh", state.epoch_id - 1)
            intervention["paired_scoring"] = _paired_scoring(
                snapshot, cfg, first_epoch, control, treatment,
            )
        selected_plan = plan
        if augment:
            request = RouteRequest(TARGET[1], TARGET[0])
            selected_plan = dict(plan)
            selected_plan["requests"] = (*plan["requests"], request)
            selected_plan["selected_jobs"] = (*plan["selected_jobs"], driver.engine.pending[0])
            selected_plan["selected_values"] = (
                *plan["selected_values"], driver.engine._selected_dispatch_value_signature(request),
            )
        capturing = True
        try:
            result = real_apply(selected_plan)
        finally:
            capturing = False
        expected = treatment.ordered_pairs if augment else control.ordered_pairs
        _check_first_commit(bridge._epochs[-1], expected)
        intervention["first_commit_verified"] = True
        intervention["first_assignment_audit"] = copy.deepcopy(first_audits)
        return result

    driver._apply_production_order = observe_production
    driver._review_and_pump = observe_review
    driver.engine._apply_selected_dispatch_plan = observe_apply
    driver.engine._assign = observe_assign
    try:
        report = driver.run()
    finally:
        driver._apply_production_order = real_apply_production
        driver._review_and_pump = real_review
        driver.engine._apply_selected_dispatch_plan = real_apply
        driver.engine._assign = real_assign
    physical = report.to_dict()
    production_trace = physical["production_order_trace"]
    policy_trace = physical["physical_policy_trace"]
    _require(production_trace["decisions"] and policy_trace["decision_epochs"],
             "Combined decision traces are empty")
    operations = [{
        "token": operation.token, "wagon_id": operation.wagon_id, "stage": operation.stage,
        "part_ids": list(operation.part_ids), "facility": operation.facility,
        "duration_s": operation.duration_s, "started_s": operation.started_s,
        "finished_s": operation.finished_s,
    } for operation in sorted(driver.operations.values(), key=lambda row: row.token)]
    assigned_events = [
        {"time_s": float(row[0]), "job_id": int(row[2]), "agent_id": int(row[3])}
        for row in driver.engine.event_log if len(row) == 4 and row[1] == "assigned"
    ]
    case = {
        "schema_version": combined.CASE_SCHEMA_VERSION, "development_only": True,
        "row_id": combined._row_id("uok_rh", order_mode), "policy": "uok_rh",
        "production_order_mode": order_mode,
        "frozen_exogenous_input": copy.deepcopy(combined.FROZEN_EXOGENOUS_INPUT),
        "exogenous_sha256": _digest(combined.FROZEN_EXOGENOUS_INPUT),
        "first_production_domain": first_production,
        "first_production_decision": copy.deepcopy(production_trace["decisions"][0]),
        "first_transport_domain": combined._transport_domain(policy_trace["decision_epochs"][0]),
        "effective_domain": {
            "bay_capacities": dict(sorted(driver.capacities.items())),
            "fleet": [{"agent_id": agent.id, "vehicle_class": agent.vehicle.name}
                      for agent in sorted(driver.engine.agents, key=lambda row: row.id)],
            "engine_coord_mode": driver.engine.unified_coord_mode,
            "rolling_policy_fleet_override": False,
            "decision_latency_mode": driver.engine.decision_latency_mode,
            "decision_latency_s": driver.engine.decision_latency_s,
            "bay_guidance_enabled": policy_trace["bay_guidance_enabled"],
            "single_part": config.batching_contract == "single_part",
            "nested_blocks": config.process_topology_mode == "nested_blocks",
            "strict_wms": config.enable_wms_strict,
        },
        "operations": operations, "assigned_events": assigned_events,
        "projection_observation_count": len(projection_digests),
        "projection_digest_chain_sha256": _digest(projection_digests),
        "receipt_ordered_review_count": receipt_reviews,
        "physical_report": physical, "physical_actuation_enabled": False,
        "deferral": {"intervention": intervention, "attribution": _attribution(driver)},
    }
    combined.validate_case(case)
    case["deferral"]["disappearance_layers"] = _layers(case)
    _require(case["deferral"]["attribution"]["closure"] == {
        "wagons_completed": 2, "verified_agv_legs_count": 36, "production_operations": 30,
        "receipts_valid": True, "raw_energy_accepted": True, "collisions": 0,
        "exclusive_violations": 0, "ownership_violation_count": 0, "unmatched_part_count": 0,
        "material_deducted": {"bearing": 8, "seal": 8, "brake_shoe": 8},
    }, f"Closure failed: {case['deferral']['attribution']['closure']!r}")
    _canonical(case)
    return case


def _base(case: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in case.items() if key != "deferral"}


def _compact_arm(case: dict[str, Any]) -> dict[str, Any]:
    data = case["deferral"]
    target = next(row for row in data["attribution"]["tasks"] if row["job_id"] == 0)
    return {
        "first_committed_pairs": data["intervention"]["M_plus"]
                                 if data["intervention"]["arm"] == "treatment"
                                 else data["intervention"]["M"],
        "target": {key: target[key] for key in (
            "leg_key", "wagon_id", "agent_id", "first_selectable_s", "assigned_s",
            "first_selectable_to_assigned_s", "picked_s", "delivered_s",
        )},
        "wagons": [{key: value for key, value in row.items() if key not in {
            "b1_transports", "other_bogie_b2_transports",
        }} for row in data["attribution"]["wagons"]],
        "lateness": data["attribution"]["lateness"], "closure": data["attribution"]["closure"],
    }


def _diagnosis(group: dict[str, Any]) -> dict[str, Any]:
    control, treatment = (group[key] for key in ARMS)
    nominal = control["deferral"]["intervention"]["paired_scoring"]["paired"][0]
    fields = (
        "tardiness", "integrated_tardiness", "e_3h", "pre_tard_slack", "join_residual",
        "corridor_delay_sum", "self_cost_sum", "hall_opp_cost",
    )
    deltas = {key: nominal["M_plus"][key] - nominal["M"][key] for key in fields}
    nonzero = [key for key, value in deltas.items() if not isclose(value, 0.0, abs_tol=1e-9)]
    before = control["deferral"]["attribution"]
    after = treatment["deferral"]["attribution"]
    overtime_delta = after["lateness"]["cumulative_overtime_s"] - before["lateness"]["cumulative_overtime_s"]
    completion_deltas = [right["completed_s"] - left["completed_s"]
                         for left, right in zip(before["wagons"], after["wagons"])]
    return {
        "admission_vs_actual_opposite": nominal["M_plus"]["scalar_cost"]
                                        > nominal["M"]["scalar_cost"] and overtime_delta < 0.0,
        "rollout_M_plus_cost_penalty_s": nominal["M_plus_minus_M_cost"],
        "actual_cumulative_overtime_delta_s": overtime_delta,
        "actual_per_wagon_completion_delta_s": completion_deltas,
        "cross_wagon_tradeoff": any(value < 0 for value in completion_deltas)
                                and any(value > 0 for value in completion_deltas),
        "candidate_truncation": (
            "Not indicated for M+: it is the traced H7 incumbent; complete internal ledger remains unknown."
        ),
        "continuation_finding": (
            "Paired rollouts estimate identical wagon completions, so later repeated UOK deferral "
            "is not represented by this first-prefix contrast."
            if nominal["M"]["wagon_completion_s"] == nominal["M_plus"]["wagon_completion_s"]
            else "Paired rollout wagon completions differ; inspect continuation before attribution."
        ),
        "nonzero_nominal_cost_components": nonzero,
        "nominal_component_deltas": deltas,
        "first_M_plus_path_and_reservation_executable": treatment["deferral"]["intervention"]
                                                               ["first_commit_verified"],
        "physical_closure_after_M_plus": after["closure"],
        "ablation_scope": "Existing Hall term only; pairwise cost/key sensitivity, not a solver rerun.",
    }


def validate_group(group: dict[str, Any]) -> None:
    replay, control, treatment = (group[key] for key in ("replay", *ARMS))
    for case in (replay, control, treatment):
        combined.validate_case(case)
    _require(_base(control) == replay, "Independent control is not event-equivalent to the replay")
    _require(control["first_production_domain"] == treatment["first_production_domain"]
             and control["first_transport_domain"] == treatment["first_transport_domain"],
             "Arms do not share the visible pre-intervention state")
    left = control["physical_report"]["physical_policy_trace"]["decision_epochs"][0]
    right = treatment["physical_report"]["physical_policy_trace"]["decision_epochs"][0]
    _require(left["score_terms"] == right["score_terms"]
             and left["prepolicy_pairs"] == right["prepolicy_pairs"],
             "First UOK scoring/frontier changed before intervention")
    m = control["deferral"]["intervention"]["M"]
    expected = [*m, [0, 0]]
    _require(right["committed_pairs"] == expected and not right["failed_pairs"],
             "Treatment did not commit exactly M+")
    common_audits = {
        (row["agent_id"], row["job_id"]): row
        for row in control["deferral"]["intervention"]["first_assignment_audit"]
    }
    changed = []
    for row in treatment["deferral"]["intervention"]["first_assignment_audit"]:
        pair = (row["agent_id"], row["job_id"])
        if pair in common_audits and row != common_audits[pair]:
            changed.append(list(pair))
    group["same_time_path_reservation_changes"] = changed
    group["combination_effect_on_existing_M"] = bool(changed)
    _require(not changed, f"Existing M paths/reservations changed at first apply: {changed}")
    _require(all(epoch["selected_policy"] == "uok_rh"
                 for epoch in treatment["physical_report"]["physical_policy_trace"]["decision_epochs"][1:]),
             "A post-first-round policy override remains active")
    for arm in ARMS:
        data = group[arm]["deferral"]["attribution"]
        _require(len(data["tasks"]) == 36 and all(row["receipt_closed"] for row in data["tasks"]),
                 "An arm lacks 36 closed task decomposition rows")
        _require(all(row["remaining_assigned_leg_count"] == 0
                     and row["remaining_transport_work_s"] == 0.0 for row in data["vehicles"]),
                 "Closed arm retains vehicle work")
    group["diagnosis"] = _diagnosis(group)


def _group_summary(group: dict[str, Any]) -> dict[str, Any]:
    control, treatment = (group[key] for key in ARMS)
    scoring = control["deferral"]["intervention"]["paired_scoring"]
    nominal = scoring["paired"][0]
    return {
        "order_mode": group["order_mode"], "status": "valid", "failure_reason": None,
        "control": _compact_arm(control), "treatment": _compact_arm(treatment),
        "control_replay_event_equivalent": True,
        "same_time_path_reservation_changes": group["same_time_path_reservation_changes"],
        "combination_effect_on_existing_M": group["combination_effect_on_existing_M"],
        "first_M_equals_H7_for_M_plus": control["deferral"]["intervention"]["equals_h7_first_prefix"],
        "h7_later_results_borrowed": False,
        "rollout_attribution": {
            "M_cost": nominal["M"]["scalar_cost"], "M_plus_cost": nominal["M_plus"]["scalar_cost"],
            "M_hall_cost": nominal["M"]["hall_opp_cost"],
            "M_plus_hall_cost": nominal["M_plus"]["hall_opp_cost"],
            "gate_reason": scoring["admission"]["gate_reason"],
            "duplicate_check": scoring["duplicate_check"],
            "without_hall_M_cost": scoring["existing_hall_ablation"]["M"]["scalar_cost"],
            "without_hall_M_plus_cost": scoring["existing_hall_ablation"]["M_plus"]["scalar_cost"],
            "without_hall_order_changed": scoring["existing_hall_ablation"]["pairwise_order_changed"],
            "physical_outcome_is_not_rollout_outcome": True,
        },
        "diagnosis": copy.deepcopy(group["diagnosis"]),
    }


def run_pilot() -> dict[str, Any]:
    """Run replay/control/treatment independently for the two predetermined rows."""
    rows = []
    cases: dict[str, dict[str, Any]] = {}
    for mode in combined.ORDER_MODES:
        try:
            group = {
                "order_mode": mode,
                "replay": combined.execute_case("uok_rh", mode),
                "control": execute_arm(mode, False),
                "treatment": execute_arm(mode, True),
            }
            validate_group(group)
            cases[mode] = group
            rows.append(_group_summary(group))
        except Exception as exc:
            rows.append({
                "order_mode": mode, "status": "invalid",
                "failure_reason": f"{type(exc).__name__}: {str(exc).strip() or 'no detail'}",
                "causal_explanation_stopped": True,
            })
    valid = len(cases) == len(combined.ORDER_MODES)
    return {
        "schema_version": SCHEMA_VERSION, "development_only": True, "pilot": True,
        "status": "valid" if valid else "invalid", "evidence_valid": valid,
        "planned_group_count": 2, "executed_group_count": len(rows),
        "valid_group_count": len(cases), "invalid_group_count": len(rows) - len(cases),
        "independent_run_count": 3 * len(rows), "worker_count": 1,
        "rows": rows, "cases": cases, "physical_actuation_enabled": False,
        "field_acceptance": False, "policy_ranking": None, "new_model_terms": False,
        "limitations": [
            "Two authored development rows are counterexample diagnostics, not a benchmark or ranking.",
            "UOK rollouts are model estimates; physical runs independently execute only the first-round intervention.",
            "Discrete selectable epochs are not evidence of continuous dispatchable waiting.",
            "Complete pair-level solver deduplication/truncation ledgers are unavailable and remain unknown.",
            "No later H7 result, unseen future work/resource data, holdout seed, or actuation is used.",
        ],
    }


def summary(report: dict[str, Any]) -> dict[str, Any]:
    return {key: copy.deepcopy(value) for key, value in report.items() if key != "cases"}


def _json_text(value: Any) -> str:
    return json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development-only", action="store_true")
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args(argv)
    if not args.development_only or not args.pilot:
        print(_json_text({"schema_version": SCHEMA_VERSION, "status": "invalid",
                          "evidence_valid": False,
                          "reason": "requires --development-only --pilot; output is in memory/stdout only"}),
              end="")
        return 2
    try:
        report = run_pilot()
        text = _json_text(summary(report))
    except Exception as exc:
        report = {"schema_version": SCHEMA_VERSION, "status": "invalid", "evidence_valid": False,
                  "failure_reason": f"{type(exc).__name__}: {str(exc).strip() or 'no detail'}",
                  "physical_actuation_enabled": False}
        text = _json_text(report)
    print(text, end="")
    return 0 if report["status"] == "valid" and report["evidence_valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
