"""Development-only multi-wagon policy evidence and the deferred Stage-I D2 design.

The actual smoke suite observes the existing serialized H4 driver.  It does not
select actions, alter FIFO production, enable actuation, or add latency/faults.
Input-tape arrivals are explicit model inputs, never external field measurements.
"""
from __future__ import annotations

import copy
import json
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import replace
from hashlib import sha256
from itertools import combinations
from math import isfinite
from time import perf_counter
from typing import Any

from amr_sched.rf_mars.hetero_fleet import CLASSES
from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.rf_mars.workshop_v2_100agv import workshop_100v2_charger_resources

from .delivery_kpis import enable_delivery_kpis, finalize_delivery_kpis
from .industrial_feasibility import (
    STAGE_KEYS,
    business_acceptance_view,
    verify_released_demand,
)
from .physical_9part_runtime import Physical9PartConfig, _Physical9PartDriver
from .r3_runtime import R3Config
from .scenario_loader import load_scenario

SCHEMA_VERSION = "stage-i2-policy-matrix/1"
EVENT_SCHEMA_VERSION = "stage-i2-policy-matrix-events/1"
D2_SCHEMA_VERSION = "stage-i2-d2-design/1"
POLICIES = ("strong_decoupled", "h7_m0_bnb", "uok_rh")
WORKSHOP = "Workshop-F-100v2"
HORIZON_S = 86_400.0
OBSERVATION_TICK_S = 20.0
DECISION_TRACE_LIMIT = 128
RECEIPT_TRACE_LIMIT = 256


class EvidenceError(ValueError):
    """Evidence is incomplete, contradictory, or outside the approved design."""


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
            f"{label} contains an invalid pair",
        )
        result.append((row[0], row[1]))
    return result


def _pair_lists(values: Sequence[tuple[int, int]] | set[tuple[int, int]]) -> list[list[int]]:
    return [[aid, jid] for aid, jid in sorted(values)]


def _wagon(wagon_id: int, release_s: int) -> dict[str, Any]:
    return {
        "id": wagon_id,
        "release_s": release_s,
        "external_arrival_s": release_s,
        "disassembly_s": 20,
        "service_s": [40, 40, 30, 20],
        "assembly_s": 20,
    }


def _tape(tape_id: str, releases: Sequence[int]) -> dict[str, Any]:
    return {
        "tape_id": tape_id,
        "background": [],
        "wagons": [_wagon(index, release) for index, release in enumerate(releases)],
        "arrival_provenance": "authored input tape; not an external field measurement",
    }


_SMOKE_BAYS = dict.fromkeys(STAGE_KEYS, 4)
SMOKE_CASES: tuple[dict[str, Any], ...] = (
    {
        "case_id": "spaced_unconstrained",
        "scenario_id": WORKSHOP,
        "input_tape": _tape("DEV-smoke-spaced", (0, 40_000)),
        "config": {
            "batching_contract": "single_part",
            "process_topology_mode": "nested_blocks",
            "production_queue": "FIFO",
            "timing_profile": "F1_default",
            "shift_hours": 24,
            "enable_wms_strict": True,
            "enable_r3_charging": True,
            "bay_capacities": _SMOKE_BAYS,
            "fleet_size": 10,
            "fleet_mix_override": {"Heavy": 3, "Medium": 5, "Light": 2},
            "horizon_s": HORIZON_S,
            "seed": 20261217,
        },
        "expected_competition": False,
    },
    {
        "case_id": "simultaneous_scarce_heavy",
        "scenario_id": WORKSHOP,
        "input_tape": _tape("DEV-smoke-scarce", (0, 0)),
        "config": {
            "batching_contract": "single_part",
            "process_topology_mode": "nested_blocks",
            "production_queue": "FIFO",
            "timing_profile": "F1_default",
            "shift_hours": 24,
            "enable_wms_strict": True,
            "enable_r3_charging": True,
            "bay_capacities": _SMOKE_BAYS,
            "fleet_size": 4,
            "fleet_mix_override": {"Heavy": 1, "Medium": 2, "Light": 1},
            "horizon_s": HORIZON_S,
            "seed": 20261217,
        },
        "expected_competition": True,
    },
)
SMOKE_BY_ID = {row["case_id"]: row for row in SMOKE_CASES}


def _workload(tape: Mapping[str, Any]) -> Workload:
    _require(isinstance(tape.get("wagons"), list), "Input tape has no wagon list")
    _require(not tape.get("background"), "Background moves are outside this fixed suite")
    wagons = []
    for row in tape["wagons"]:
        wagons.append(WagonSpec(
            row["id"], row["release_s"], row["disassembly_s"],
            tuple(row["service_s"]), row["assembly_s"],
        ))
    return Workload(tuple(wagons))


def _r3(scenario: Any) -> R3Config:
    return R3Config(
        enabled=True,
        charger_resources=workshop_100v2_charger_resources(scenario),
        h4_energy_audit=True,
    )


def competition_from_pairs(raw_pairs: Any) -> dict[str, Any]:
    """Detect matching scarcity on actual eligible edges, never policy selections."""
    pairs = _pairs(raw_pairs, "competition frontier")
    _require(len(pairs) == len(set(pairs)), "Competition frontier repeats a pair")
    adjacent: dict[int, list[int]] = defaultdict(list)
    for aid, jid in pairs:
        adjacent[aid].append(jid)
    for values in adjacent.values():
        values.sort()
    jobs = sorted({jid for _, jid in pairs})
    matched_agent: dict[int, int] = {}

    def augment(aid: int, seen: set[int]) -> bool:
        for jid in adjacent[aid]:
            if jid in seen:
                continue
            seen.add(jid)
            if jid not in matched_agent or augment(matched_agent[jid], seen):
                matched_agent[jid] = aid
                return True
        return False

    maximum = sum(augment(aid, set()) for aid in sorted(adjacent))
    deficiency = len(jobs) - maximum
    shared = [
        {"agent_id": aid, "candidate_job_ids": values}
        for aid, values in sorted(adjacent.items()) if len(values) >= 2
    ]
    return {
        "status": "triggered" if deficiency else "untriggered",
        "triggered": bool(deficiency),
        "eligible_job_count": len(jobs),
        "dispatchable_compatible_agent_count": len(adjacent),
        "maximum_simultaneous_job_assignments": maximum,
        "unmatched_job_count": deficiency,
        "shared_compatible_carriers": shared,
        "method": "maximum bipartite matching on actual pre-policy eligible pairs",
        "reason": (
            f"{deficiency} eligible jobs lack distinct compatible carriers in one simultaneous batch"
            if deficiency else
            "every eligible job has a distinct compatible carrier in one simultaneous batch"
            if jobs else "no eligible pre-policy job/carrier pairs at this epoch"
        ),
    }


def _assigned_events(driver: _Physical9PartDriver) -> list[dict[str, Any]]:
    return [
        {"time_s": float(row[0]), "job_id": int(row[2]), "agent_id": int(row[3])}
        for row in driver.engine.event_log if len(row) == 4 and row[1] == "assigned"
    ]


def _operations(driver: _Physical9PartDriver) -> list[dict[str, Any]]:
    return [
        {
            "token": op.token, "wagon_id": op.wagon_id, "stage": op.stage,
            "part_ids": list(op.part_ids), "facility": op.facility,
            "started_s": op.started_s, "finished_s": op.finished_s,
        }
        for op in sorted(driver.operations.values(), key=lambda row: row.token)
    ]


def _vehicle_resources(driver: _Physical9PartDriver) -> list[dict[str, Any]]:
    return [
        {
            "agent_id": agent.id,
            "vehicle_class": agent.vehicle.name,
            "compatible_components": sorted(agent.vehicle.compatible),
            "payload_capacity_units": agent.vehicle.capacity,
            "speed_mps": agent.vehicle.speed_mps,
            "dock_s": agent.vehicle.dock_s,
            "provenance": "existing uncalibrated model vehicle class",
        }
        for agent in driver.engine.agents
    ]


def _backlog(driver: _Physical9PartDriver, report: Any) -> dict[str, Any]:
    records = report.wagon_records
    return {
        "pending_engine_jobs": len(driver.engine.pending),
        "unreleased_legs": sum(row["unreleased_legs_count"] for row in records),
        "released_unfinished_legs": sum(row["released_unfinished_legs_count"] for row in records),
        "released_unstarted_legs": sum(row["released_unstarted_legs_count"] for row in records),
        "in_transit_legs": sum(row["in_transit_legs_count"] for row in records),
        "invalid_legs": sum(row["invalid_legs_count"] for row in records),
        "incomplete_wagons": report.wagons_incomplete,
    }


def execute_case(
    case_id: str,
    policy: str,
    *,
    repeat: int = 0,
    decision_trace_limit: int = DECISION_TRACE_LIMIT,
    receipt_trace_limit: int = RECEIPT_TRACE_LIMIT,
) -> dict[str, Any]:
    """Execute one real arm and return detached row/event/hash evidence."""
    _require(case_id in SMOKE_BY_ID, f"Unknown smoke case {case_id!r}")
    _require(policy in POLICIES, f"Unsupported development policy {policy!r}")
    _require(type(repeat) is int and repeat in (0, 1), "Smoke repeat must be 0 or 1")
    _require(
        type(decision_trace_limit) is int and 1 <= decision_trace_limit <= 128,
        "decision_trace_limit must be in [1, 128]",
    )
    _require(
        type(receipt_trace_limit) is int and 2 <= receipt_trace_limit <= 256,
        "receipt_trace_limit must be in [2, 256]",
    )
    wall_start = perf_counter()
    authored = copy.deepcopy(SMOKE_BY_ID[case_id])
    scenario = load_scenario(authored["scenario_id"])
    r3 = _r3(scenario)
    authored["r3_config"] = r3.as_record()
    exogenous_sha256 = _digest(authored)
    values = dict(authored["config"])
    values.pop("production_queue")
    config = Physical9PartConfig(physical_policy=policy, r3_config=r3, **values)
    driver = _Physical9PartDriver(scenario, _workload(authored["input_tape"]), config)
    bridge = driver._physical_policy_bridge
    _require(bridge is not None, f"{policy} did not attach its actual physical bridge")
    bridge.decision_trace_limit = decision_trace_limit
    bridge.receipt_trace_limit = receipt_trace_limit
    jobs: dict[int, dict[str, Any]] = {}
    enable_delivery_kpis(driver.engine, jobs, 0.0, config.horizon_s)
    driver.engine._advance_to(OBSERVATION_TICK_S)
    initial_trace = bridge.to_dict()
    _require(initial_trace["decision_epochs"], f"{case_id}/{policy} produced no decision epoch")
    first = copy.deepcopy(initial_trace["decision_epochs"][0])
    _require(
        first["now_s"] == OBSERVATION_TICK_S,
        f"{case_id}/{policy} first epoch is not the authored preselection tick",
    )
    # C1's first_decision alias intentionally means first *non-empty* proposal.
    # Retain the actual first epoch even when UOK legitimately proposes nothing.
    first_nonempty = copy.deepcopy(initial_trace["first_decision"])
    projection = bridge.state.view.to_dict()
    report = driver.run()
    for job_id, leg in driver.job_legs.items():
        jobs[job_id] = {
            "leg_key": leg.leg_key,
            "wagon_release_s": driver.wagons[leg.wagon_id].spec.release_s,
        }
    kpis = finalize_delivery_kpis(
        driver.engine, jobs, 0.0, config.horizon_s,
        full_production_closed=(
            report.physical_receipts["valid"]
            and report.wagons_inducted == report.wagons_eligible
            and report.verified_agv_legs_count == report.expected_legs_count
            and report.wagons_incomplete == 0
        ),
    )
    kpis["all_required_delivery_elapsed_s"] = (
        kpis["makespan_seconds"]
        if report.verified_agv_legs_count == report.expected_legs_count else None
    )
    kpis["all_required_delivery_reason"] = (
        kpis["delivery"]["elapsed_reason"]
        if report.verified_agv_legs_count == report.expected_legs_count
        else "outstanding or invalid BOM receipts"
    )
    report = replace(report, delivery_kpis=kpis)
    independent = verify_released_demand(driver.ledger, driver.engine.jobs, driver.job_legs)
    tape_arrivals = {
        row["id"]: row["external_arrival_s"]
        for row in authored["input_tape"]["wagons"]
    }
    acceptance_records = []
    for source in report.wagon_records:
        row = copy.deepcopy(source)
        _require(row["wagon_id"] in tape_arrivals, "Executed wagon is absent from the input tape")
        row["external_arrival_s"] = tape_arrivals[row["wagon_id"]]
        acceptance_records.append(row)
    _require(
        {row["wagon_id"] for row in acceptance_records} == set(tape_arrivals),
        "Input-tape arrivals and executed acceptance identities differ",
    )
    acceptance = business_acceptance_view(
        acceptance_records,
        window_start_s=0.0,
        window_end_s=config.horizon_s,
        observed_through_s=config.horizon_s,
        daily_target_wagons=len(tape_arrivals),
    )
    trace = report.physical_policy_trace
    competition_epochs = [
        {
            "epoch_id": epoch["epoch_id"],
            "now_s": epoch["now_s"],
            **competition_from_pairs(epoch["prepolicy_pairs"]),
        }
        for epoch in trace["decision_epochs"]
    ]
    triggered = [row for row in competition_epochs if row["triggered"]]
    competition = {
        "status": "triggered" if triggered else "untriggered",
        "triggered": bool(triggered),
        "first_decision": competition_epochs[first["epoch_id"] - 1],
        "triggered_epoch_ids": [row["epoch_id"] for row in triggered],
        "epochs": competition_epochs,
        "selection_intervention": "none; only actual pre-policy eligible pairs were observed",
        "untriggered_reason": (
            None if triggered else
            "no actual epoch had more eligible jobs than a distinct-carrier matching can serve"
        ),
    }
    assigned = _assigned_events(driver)
    operations = _operations(driver)
    physical = report.to_dict()
    wall_elapsed = perf_counter() - wall_start
    identity = {
        "case_id": case_id,
        "policy": policy,
        "repeat": repeat,
        "row_id": f"{case_id}/{policy}/repeat-{repeat}",
    }
    event = {
        "schema_version": EVENT_SCHEMA_VERSION,
        "development_only": True,
        **identity,
        "status": "valid",
        "failure_reason": None,
        "exogenous_input": authored,
        "exogenous_sha256": exogenous_sha256,
        "effective_r3_config": driver.engine._r3.config.as_record(),
        "preselection": {
            "projection": projection,
            "first_decision": first,
            "first_nonempty_decision": first_nonempty,
            "first_nonempty_unavailable_reason": (
                None if first_nonempty is not None else
                "the actual first epoch had an empty proposal; no selection was forced"
            ),
        },
        "trace": trace,
        "assigned_events": assigned,
        "operations": operations,
        "physical_report": physical,
        "independent_bom_demand": independent,
        "acceptance_records": acceptance_records,
        "business_acceptance": acceptance,
        "arrival_provenance": {
            "source": "input_tape.wagons[].external_arrival_s",
            "external_field_measurement": False,
            "field_acceptance": False,
        },
        "competition": competition,
        "vehicle_resources": _vehicle_resources(driver),
        "facility_resources": {
            stage: sorted(driver.engine.topology.facilities.get(stage, ()))
            for stage in sorted(driver.engine.topology.facilities)
        },
        "bay_capacities": dict(driver.capacities),
        "charger_resources": list(driver.engine._r3.config.charger_resources),
    }
    raw = (report.battery_summary or {}).get("h4_energy_audit")
    backlog = _backlog(driver, report)
    decision_payload = {
        "exogenous_sha256": exogenous_sha256,
        "policy": policy,
        "decision_epochs": trace["decision_epochs"],
        "assigned_events": assigned,
    }
    outcome_payload = {
        "exogenous_sha256": exogenous_sha256,
        "policy": policy,
        "receipts": trace["receipts"],
        "operations": operations,
        "physical_report": physical,
        "independent_bom_demand": independent,
        "acceptance_records": acceptance_records,
        "business_acceptance": acceptance,
        "backlog": backlog,
    }
    row = {
        "schema_version": SCHEMA_VERSION,
        "development_only": True,
        **identity,
        "status": "valid",
        "evidence_valid": True,
        "failure_reason": None,
        "decision_sha256": _digest(decision_payload),
        "outcome_sha256": _digest(outcome_payload),
        "exogenous_sha256": exogenous_sha256,
        "trace_counts": {
            "decision_epochs": len(trace["decision_epochs"]),
            "receipts": len(trace["receipts"]),
            "decision_traces_omitted": trace["decision_traces_omitted"],
            "receipt_traces_omitted": trace["receipt_traces_omitted"],
            **trace["counters"],
        },
        "physical": {
            key: physical[key] for key in (
                "wagons_eligible", "wagons_inducted", "wagons_completed", "wagons_incomplete",
                "expected_legs_count", "released_legs_count", "verified_agv_legs_count",
                "agv_required_coverage_pct", "wagons_within_3h", "within_3h_rate",
                "mean_turnaround_s", "max_turnaround_s", "collisions",
                "exclusive_violations", "deadlocks", "wms_stockout_holds",
            )
        },
        "receipts": {
            "physical_valid": report.physical_receipts["valid"],
            "physical_discrepancies": copy.deepcopy(report.physical_receipts["discrepancies"]),
            "independent_bom_valid": independent["valid"],
            "independent_bom_identity_mismatches": independent["identity_mismatches"],
        },
        "raw_r3": copy.deepcopy(raw),
        "battery_acceptance": copy.deepcopy(report.battery_acceptance),
        "backlog": backlog,
        "elapsed": {
            "wall_elapsed_s": wall_elapsed,
            "simulated_observed_end_s": report.observed_end_s,
            "simulated_elapsed_s": report.observed_end_s,
            "simulated_decision_latency_s": 0.0,
            "wall_time_added_to_simulation": False,
            "latency_basis": "existing driver decision_latency_mode=zero",
        },
        "delivery_kpis": copy.deepcopy(kpis),
        "business_acceptance": acceptance,
        "effective_flags": {
            "single_part": True,
            "nested_blocks": True,
            "production_fifo": True,
            "bay_guidance": False,
            "wms_strict": config.enable_wms_strict,
            "r3_enabled": driver.engine._r3.config.enabled,
            "r3_h4_energy_audit": driver.engine._r3.config.h4_energy_audit,
            "r3_enforce_battery_availability": (
                driver.engine._r3.config.enforce_battery_availability
            ),
            "r3_book_charger_trips": driver.engine._r3.config.book_charger_trips,
            "decision_latency_mode": driver.engine.decision_latency_mode,
            "nonzero_decision_latency_available": False,
            "fault_injection_enabled": False,
            "physical_actuation_enabled": False,
        },
        "competition": {
            key: competition[key] for key in (
                "status", "triggered", "first_decision", "triggered_epoch_ids",
                "selection_intervention", "untriggered_reason",
            )
        },
        "field_acceptance": False,
    }
    case = {
        "row": row,
        "event": event,
        "decision_payload": decision_payload,
        "outcome_payload": outcome_payload,
    }
    validate_case(case)
    return case


def validate_case(case: Mapping[str, Any]) -> None:
    """Fail closed on broken score/action/receipt/BOM/R3 evidence."""
    _canonical(case)
    row = case["row"]
    event = case["event"]
    policy = row["policy"]
    label = row["row_id"]
    _require(row["status"] == event["status"] == "valid", f"{label} is not valid evidence")
    _require(row["evidence_valid"] is True, f"{label} is marked invalid")
    _require(row["exogenous_sha256"] == event["exogenous_sha256"] == _digest(
        event["exogenous_input"]
    ), f"{label} exogenous fingerprint differs")
    _require(event["effective_r3_config"] == event["exogenous_input"]["r3_config"],
             f"{label} effective R3 configuration drifted")
    trace = event["trace"]
    first = event["preselection"]["first_decision"]
    _require(trace["effective_policy"] == first["selected_policy"] == policy,
             f"{label} effective policy drifted")
    _require(trace["decision_traces_omitted"] == trace["receipt_traces_omitted"] == 0,
             f"{label} omitted bounded decision/receipt evidence; increase trace limits")
    epochs = trace["decision_epochs"]
    counters = trace["counters"]
    _require(epochs and len(epochs) == counters["proposed_epochs"],
             f"{label} omitted an actual decision epoch")
    _require(first == epochs[0] and first["epoch_id"] == epochs[0]["epoch_id"],
             f"{label} actual first-epoch aliases differ")
    first_nonempty = trace["first_decision"]
    if first_nonempty is None:
        _require(not any(epoch["proposed_pairs"] for epoch in epochs),
                 f"{label} omitted its first non-empty proposal")
    else:
        expected_nonempty = next(
            (epoch for epoch in epochs if epoch["proposed_pairs"]), None,
        )
        _require(first_nonempty == expected_nonempty,
                 f"{label} first non-empty proposal alias differs")
    _require(counters["committed_pairs"] > 0, f"{label} has no actual policy call/commit")
    if policy == "h7_m0_bnb":
        _require(counters.get("h7_solver_entries", 0) > 0, f"{label} never entered H7")
    if policy == "uok_rh":
        _require(counters.get("uok_solver_entries", 0) > 0, f"{label} never entered UOK-RH")
    flattened = []
    proposal_identity: dict[int, tuple[str, int, tuple[str, ...]]] = {}
    for epoch in epochs:
        epoch_label = f"{label} epoch {epoch['epoch_id']}"
        prepolicy = _pairs(epoch["prepolicy_pairs"], f"{epoch_label} pre-policy")
        _require(len(prepolicy) == len(set(prepolicy)), f"{epoch_label} repeats a pair")
        proposed_rows = epoch["proposed_pairs"]
        proposed = [(row["agent_id"], row["job_id"]) for row in proposed_rows]
        _require(len(proposed) == len({aid for aid, _ in proposed})
                 == len({jid for _, jid in proposed}), f"{epoch_label} is not one-to-one")
        _require(set(proposed) <= set(prepolicy), f"{epoch_label} invented a frontier pair")
        scored_count = epoch["policy_scored_edge_count"]
        if scored_count is None:
            _require(bool(epoch["policy_scored_edge_count_unavailable_reason"]) and not proposed,
                     f"{epoch_label} hid missing scorer evidence")
        else:
            scores = epoch["score_terms"].get("policy_edge_scores")
            _require(isinstance(scores, dict) and scored_count == len(scores),
                     f"{epoch_label} score count differs from its ledger")
            score_pairs = set()
            for key, value in scores.items():
                fields = key.split(":")
                _require(len(fields) == 2 and all(field.isdigit() for field in fields),
                         f"{epoch_label} has a malformed score key")
                pair = (int(fields[0]), int(fields[1]))
                score_pairs.add(pair)
                _finite(value, f"{epoch_label} score {key}")
            pruned = set(_pairs(
                epoch["policy_score_pruned_pairs"], f"{epoch_label} score-pruned"
            ))
            _require(score_pairs.isdisjoint(pruned)
                     and score_pairs | pruned == set(prepolicy),
                     f"{epoch_label} scores do not partition the pre-policy domain")
            _require(set(proposed) <= score_pairs, f"{epoch_label} proposed an unscored pair")
            if policy == "strong_decoupled":
                _require(epoch["score_terms"]["decoupled_edge_scores"] == scores
                         and epoch["score_terms"]["decoupled_route_scorer"] == "BMFFJDispatcher"
                         and epoch["score_terms"]["decoupled_dispatcher"] == "DETA",
                         f"{epoch_label} strong scorer/dispatcher drifted")
        committed = _pairs(epoch["committed_pairs"], f"{epoch_label} committed")
        failed = _pairs(epoch["failed_pairs"], f"{epoch_label} failed")
        unattempted = _pairs(epoch["unattempted_pairs"], f"{epoch_label} unattempted")
        _require(not (set(committed) & set(failed) or set(committed) & set(unattempted)
                      or set(failed) & set(unattempted)),
                 f"{epoch_label} outcome domains overlap")
        _require(set(committed) | set(failed) | set(unattempted) == set(proposed),
                 f"{epoch_label} dropped a proposed outcome")
        _require(epoch["delayed_invalidation"] is None,
                 f"{epoch_label} used unsupported delayed invalidation")
        flattened.extend(committed)
        for proposed_row in proposed_rows:
            pair = (proposed_row["agent_id"], proposed_row["job_id"])
            identity = (
                proposed_row["leg_key"], proposed_row["wagon_id"],
                tuple(proposed_row["part_ids"]),
            )
            previous = proposal_identity.setdefault(pair[1], identity)
            _require(previous == identity, f"{epoch_label} changed a job's physical identity")
    assigned_pairs = [(row["agent_id"], row["job_id"]) for row in event["assigned_events"]]
    _require(assigned_pairs == flattened == [(row["agent_id"], row["job_id"])
             for row in event["assigned_events"]],
             f"{label} assigned events differ from traced commits")
    _require(len(assigned_pairs) == counters["committed_pairs"],
             f"{label} assignment counter is incomplete")
    receipts = trace["receipts"]
    _require(len(receipts) == counters["pickup_receipts"] + counters["delivery_receipts"]
             == 2 * len(assigned_pairs), f"{label} raw receipt trace is incomplete")
    receipt_by_key = {}
    for receipt in receipts:
        key = (receipt["job_id"], receipt["milestone"])
        _require(receipt["milestone"] in {"picked", "delivered"}
                 and key not in receipt_by_key, f"{label} has a duplicate/unknown receipt")
        receipt_by_key[key] = receipt
    for assignment in event["assigned_events"]:
        aid, jid = assignment["agent_id"], assignment["job_id"]
        picked = receipt_by_key.get((jid, "picked"))
        delivered = receipt_by_key.get((jid, "delivered"))
        _require(picked is not None and delivered is not None,
                 f"{label} pair {(aid, jid)} lacks actual receipts")
        _require(picked["agent_id"] == delivered["agent_id"] == aid,
                 f"{label} receipt agent differs for {(aid, jid)}")
        _require(assignment["time_s"] <= picked["time_s"] <= delivered["time_s"],
                 f"{label} receipt order is not causal for {(aid, jid)}")
        for receipt in (picked, delivered):
            identity = (receipt["leg_key"], receipt["wagon_id"], tuple(receipt["part_ids"]))
            _require(identity == proposal_identity[jid],
                     f"{label} receipt identity differs for {(aid, jid)}")
    physical = event["physical_report"]
    wagon_count = len(event["exogenous_input"]["input_tape"]["wagons"])
    _require(physical["wagons_eligible"] == physical["wagons_inducted"]
             == physical["wagons_completed"] == wagon_count
             and physical["wagons_incomplete"] == 0, f"{label} did not close its authored tape")
    expected = 18 * wagon_count
    _require(physical["expected_legs_count"] == physical["released_legs_count"]
             == physical["verified_agv_legs_count"] == expected
             and physical["agv_required_coverage_pct"] == 100.0,
             f"{label} physical receipt counts are incomplete")
    _require(physical["physical_receipts"]["valid"] is True
             and not physical["physical_receipts"]["discrepancies"],
             f"{label} independent physical receipts failed")
    _require(event["independent_bom_demand"]["valid"] is True
             and event["independent_bom_demand"]["expected_legs_count"] == expected,
             f"{label} independent BOM demand reconciliation failed")
    _require(not physical["ownership_violations"] and not physical["genealogy_violations"]
             and not physical["unmatched_parts"], f"{label} ownership/genealogy failed")
    _require(physical["collisions"] == physical["exclusive_violations"]
             == physical["deadlocks"] == 0, f"{label} safety audit failed")
    battery = physical["battery_acceptance"]
    _require(battery["enabled"] is True and battery["accepted"] is True
             and battery["trace_complete"] is True and battery["raw_reserve_breach_count"] == 0,
             f"{label} raw R3 acceptance failed")
    raw = physical["battery_summary"]["h4_energy_audit"]
    _require(raw["enabled"] is True and raw["accepted"] is True
             and raw["trace_complete"] is True and raw["raw_reserve_breach_count"] == 0
             and raw["integrity_error_count"] == 0 and raw["coverage"]["complete"] is True
             and raw["continuity"]["complete"] is True
             and raw["event_count"] == raw["ledger_event_count"] and raw["trace_sha256"],
             f"{label} raw R3 audit is incomplete or contradictory")
    for agent in event["preselection"]["projection"]["agents"]:
        agent_raw = raw["per_agent"].get(str(agent["agent_id"]))
        _require(agent_raw is not None, f"{label} raw R3 omitted an agent")
        minimum = _finite(agent_raw["minimum_raw_energy_kwh"], f"{label} raw minimum")
        reserve = _finite(agent_raw["reserve_energy_kwh"], f"{label} raw reserve")
        _finite(agent_raw["minimum_raw_soc"], f"{label} raw SoC")
        _finite(agent_raw["minimum_time_s"], f"{label} raw minimum time")
        _require(minimum >= reserve, f"{label} raw energy crossed reserve")
    acceptance = event["business_acceptance"]
    _require(acceptance["strict_external_arrival_3h"]["clock_basis"] == "external_arrival_s"
             and not acceptance["strict_external_arrival_3h"]["proxy_release_wagon_ids"]
             and acceptance["field_acceptance"] is False,
             f"{label} input-tape arrival provenance was lost")
    decision_payload = case["decision_payload"]
    outcome_payload = case["outcome_payload"]
    _require(decision_payload["decision_epochs"] == epochs
             and decision_payload["assigned_events"] == event["assigned_events"]
             and decision_payload["exogenous_sha256"] == row["exogenous_sha256"]
             and decision_payload["policy"] == policy,
             f"{label} decision payload differs from its raw event evidence")
    _require(outcome_payload["receipts"] == receipts
             and outcome_payload["operations"] == event["operations"]
             and outcome_payload["physical_report"] == physical
             and outcome_payload["independent_bom_demand"] == event["independent_bom_demand"]
             and outcome_payload["acceptance_records"] == event["acceptance_records"]
             and outcome_payload["business_acceptance"] == acceptance
             and outcome_payload["backlog"] == row["backlog"]
             and outcome_payload["exogenous_sha256"] == row["exogenous_sha256"]
             and outcome_payload["policy"] == policy,
             f"{label} outcome payload differs from its raw event evidence")
    _require(row["decision_sha256"] == _digest(decision_payload)
             and row["outcome_sha256"] == _digest(outcome_payload),
             f"{label} deterministic decision/outcome fingerprint differs")


def compare_cases(left: Mapping[str, Any], right: Mapping[str, Any]) -> dict[str, Any]:
    """Align real pre-policy domains through the first committed-set divergence."""
    validate_case(left)
    validate_case(right)
    left_event, right_event = left["event"], right["event"]
    _require(left_event["exogenous_input"] == right_event["exogenous_input"],
             "A/B exogenous inputs differ")
    left_epochs = left_event["trace"]["decision_epochs"]
    right_epochs = right_event["trace"]["decision_epochs"]
    aligned = []
    divergence = None
    domain_divergence = None
    domain_keys = ("epoch_id", "now_s", "input_sha256", "prepolicy_edge_sha256",
                   "prepolicy_pairs")
    for left_epoch, right_epoch in zip(left_epochs, right_epochs, strict=False):
        mismatched = [key for key in domain_keys if left_epoch[key] != right_epoch[key]]
        if mismatched:
            domain_divergence = {
                "left_epoch_id": left_epoch["epoch_id"],
                "right_epoch_id": right_epoch["epoch_id"],
                "mismatched_fields": mismatched,
                "left_domain": {key: left_epoch[key] for key in domain_keys},
                "right_domain": {key: right_epoch[key] for key in domain_keys},
                "left_committed_pairs": left_epoch["committed_pairs"],
                "right_committed_pairs": right_epoch["committed_pairs"],
                "reason": (
                    "actual pre-policy domains diverged before a comparable committed-set "
                    "divergence; subsequent cross-policy action comparison is unavailable"
                ),
            }
            break
        left_actions = set(_pairs(left_epoch["committed_pairs"], "left committed"))
        right_actions = set(_pairs(right_epoch["committed_pairs"], "right committed"))
        aligned.append(left_epoch["epoch_id"])
        if left_actions != right_actions:
            divergence = {
                "epoch_id": left_epoch["epoch_id"],
                "tick_s": left_epoch["now_s"],
                "input_sha256": left_epoch["input_sha256"],
                "prepolicy_edge_sha256": left_epoch["prepolicy_edge_sha256"],
                "prepolicy_pairs": left_epoch["prepolicy_pairs"],
                "left_only_pairs": _pair_lists(left_actions - right_actions),
                "right_only_pairs": _pair_lists(right_actions - left_actions),
                "common_pairs": _pair_lists(left_actions & right_actions),
                "comparison_domain": (
                    "simultaneous actual committed pair sets; serialization order ignored"
                ),
                "left_only_unavailable_reason": (
                    None if left_actions - right_actions else "left has no unique committed pair"
                ),
                "right_only_unavailable_reason": (
                    None if right_actions - left_actions else "right has no unique committed pair"
                ),
            }
            break
    if divergence is None and domain_divergence is None:
        _require(len(left_epochs) == len(right_epochs),
                 "A/B decision traces have different lengths without an action divergence")
    status = (
        "valid_divergent" if divergence is not None else
        "valid_noncomparable" if domain_divergence is not None else
        "valid_same_action"
    )
    outcome = (
        "first_divergence" if divergence is not None else
        "prepolicy_domain_divergence" if domain_divergence is not None else
        "same_action"
    )
    reason = (
        "actual committed action sets differ on a matched pre-policy domain"
        if divergence is not None else
        domain_divergence["reason"] if domain_divergence is not None else
        "all actual simultaneous committed action sets match; order-only differences are ignored"
    )
    return {
        "evidence_valid": True,
        "status": status,
        "outcome": outcome,
        "reason": reason,
        "left_policy": left_event["policy"],
        "right_policy": right_event["policy"],
        "matched_epoch_ids_through_divergence": aligned,
        "matched_exogenous": True,
        "prepolicy_domain_matches_through_first_divergence": domain_divergence is None,
        "first_divergence": divergence,
        "first_divergence_unavailable_reason": (
            None if divergence is not None else
            domain_divergence["reason"] if domain_divergence is not None else
            "no committed-set divergence occurred"
        ),
        "first_domain_divergence": domain_divergence,
        "first_domain_divergence_unavailable_reason": (
            None if domain_divergence is not None else "no pre-policy domain divergence occurred"
        ),
        "causal_outcome_claim": False,
        "policy_ranking": None,
    }


def verify_replay(first: Mapping[str, Any], second: Mapping[str, Any]) -> dict[str, Any]:
    """Compare deterministic payloads; wall time and host/system IDs are absent."""
    validate_case(first)
    validate_case(second)
    first_event, second_event = first["event"], second["event"]
    _require(first_event["case_id"] == second_event["case_id"]
             and first_event["policy"] == second_event["policy"]
             and first_event["repeat"] != second_event["repeat"],
             "Replay rows are not exact repeats of one case/policy")
    _require(first_event["exogenous_input"] == second_event["exogenous_input"],
             "Replay exogenous inputs differ")
    decision_equal = first["decision_payload"] == second["decision_payload"]
    outcome_equal = first["outcome_payload"] == second["outcome_payload"]
    return {
        "case_id": first_event["case_id"],
        "policy": first_event["policy"],
        "decision_sha256": first["row"]["decision_sha256"],
        "outcome_sha256": first["row"]["outcome_sha256"],
        "decision_hash_match": decision_equal
        and first["row"]["decision_sha256"] == second["row"]["decision_sha256"],
        "outcome_hash_match": outcome_equal
        and first["row"]["outcome_sha256"] == second["row"]["outcome_sha256"],
        "matched": decision_equal and outcome_equal,
        "ignored_fields": ["elapsed.wall_elapsed_s", "wall clock timestamps", "host/system IDs"],
        "reason": None if decision_equal and outcome_equal else
        "deterministic decision or outcome payload differs between exact repeats",
    }


def _invalid_case(case_id: str, policy: str, repeat: int, reason: str) -> dict[str, Any]:
    identity = {
        "case_id": case_id, "policy": policy, "repeat": repeat,
        "row_id": f"{case_id}/{policy}/repeat-{repeat}",
    }
    row = {
        "schema_version": SCHEMA_VERSION,
        "development_only": True,
        **identity,
        "status": "invalid",
        "evidence_valid": False,
        "failure_reason": reason,
        "decision_sha256": None,
        "outcome_sha256": None,
        "decision_sha256_unavailable_reason": reason,
        "outcome_sha256_unavailable_reason": reason,
        "backlog": None,
        "backlog_unavailable_reason": reason,
        "elapsed": {
            "wall_elapsed_s": None,
            "simulated_observed_end_s": None,
            "simulated_elapsed_s": None,
            "unavailable_reason": reason,
        },
        "delivery_kpis": None,
        "delivery_kpis_unavailable_reason": reason,
        "raw_r3": None,
        "raw_r3_unavailable_reason": reason,
        "business_acceptance": None,
        "business_acceptance_unavailable_reason": reason,
        "effective_flags": {
            "physical_actuation_enabled": False,
            "other_flags_unavailable_reason": reason,
        },
        "field_acceptance": False,
    }
    return {
        "row": row,
        "event": {
            "schema_version": EVENT_SCHEMA_VERSION,
            "development_only": True,
            **identity,
            "status": "invalid",
            "failure_reason": reason,
            "event_evidence_unavailable_reason": reason,
        },
    }


def run_smoke12(
    *,
    decision_trace_limit: int = DECISION_TRACE_LIMIT,
    receipt_trace_limit: int = RECEIPT_TRACE_LIMIT,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run two cases x three actual policies x two exact repeats in one worker."""
    cases: dict[tuple[str, str, int], dict[str, Any]] = {}
    ordered = []
    for definition in SMOKE_CASES:
        case_id = definition["case_id"]
        for policy in POLICIES:
            for repeat in (0, 1):
                try:
                    case = execute_case(
                        case_id, policy, repeat=repeat,
                        decision_trace_limit=decision_trace_limit,
                        receipt_trace_limit=receipt_trace_limit,
                    )
                except (EvidenceError, ValueError, RuntimeError) as exc:
                    case = _invalid_case(case_id, policy, repeat, str(exc))
                cases[(case_id, policy, repeat)] = case
                ordered.append(case)
    replay_checks = []
    comparisons = []
    competition_gates = []
    for definition in SMOKE_CASES:
        case_id = definition["case_id"]
        for policy in POLICIES:
            first = cases[(case_id, policy, 0)]
            second = cases[(case_id, policy, 1)]
            try:
                check = verify_replay(first, second)
            except (EvidenceError, KeyError, TypeError) as exc:
                reason = f"replay evidence unavailable: {exc}"
                check = {
                    "case_id": case_id, "policy": policy, "matched": False,
                    "decision_hash_match": False, "outcome_hash_match": False,
                    "decision_sha256": None, "outcome_sha256": None,
                    "hashes_unavailable_reason": reason,
                    "reason": reason,
                }
            replay_checks.append(check)
        for left, right in combinations(POLICIES, 2):
            try:
                comparison = compare_cases(cases[(case_id, left, 0)], cases[(case_id, right, 0)])
            except (EvidenceError, KeyError, TypeError) as exc:
                comparison = {
                    "evidence_valid": False, "status": "invalid",
                    "left_policy": left, "right_policy": right, "reason": str(exc),
                    "first_divergence": None,
                    "first_divergence_unavailable_reason": str(exc),
                    "first_domain_divergence": None,
                    "first_domain_divergence_unavailable_reason": str(exc),
                    "causal_outcome_claim": False,
                    "policy_ranking": None,
                }
            comparisons.append({"case_id": case_id, **comparison})
        observed = []
        for policy in POLICIES:
            for repeat in (0, 1):
                case = cases[(case_id, policy, repeat)]
                if case["row"]["status"] == "valid":
                    observed.append(case["event"]["competition"]["triggered"])
        expected = definition["expected_competition"]
        passed = len(observed) == 6 and all(value == expected for value in observed)
        competition_gates.append({
            "case_id": case_id,
            "expected_triggered": expected,
            "observed_triggered_by_six_runs": observed,
            "passed": passed,
            "reason": None if passed else
            "actual matching-scarcity observation differs from the authored control or is unavailable",
        })
    valid = bool(
        len(ordered) == 12
        and all(case["row"]["status"] == "valid" for case in ordered)
        and all(row["matched"] for row in replay_checks)
        and all(row["evidence_valid"] for row in comparisons)
        and all(row["passed"] for row in competition_gates)
    )
    report = {
        "schema_version": SCHEMA_VERSION,
        "development_only": True,
        "suite": "smoke12",
        "status": "valid" if valid else "invalid",
        "evidence_valid": valid,
        "actual_generation_executed": True,
        "worker_count": 1,
        "planned_row_count": 12,
        "executed_row_count": len(ordered),
        "valid_row_count": sum(case["row"]["status"] == "valid" for case in ordered),
        "invalid_row_count": sum(case["row"]["status"] == "invalid" for case in ordered),
        "repeat_count_per_case_policy": 2,
        "rows": [case["row"] for case in ordered],
        "replay_checks": replay_checks,
        "pairwise_comparisons": comparisons,
        "competition_gates": competition_gates,
        "field_acceptance": False,
        "limitations": [
            "Two deterministic development cases are evidence checks, not a policy ranking or a benchmark.",
            "All arms use zero simulated decision latency; wall elapsed is reported separately and never added.",
            "No fault injection or nonzero-latency capability is declared by this runner.",
            "Input-tape external_arrival_s values are model inputs, not external field measurements.",
            "Raw R3 and receipt acceptance are model-evidence gates, not industrial or field certification.",
        ],
    }
    events = {
        "schema_version": EVENT_SCHEMA_VERSION,
        "development_only": True,
        "suite": "smoke12",
        "event_count": len(ordered),
        "events": [case["event"] for case in ordered],
        "separation": "raw decisions, receipts, R3, BOM and acceptance records are separate from row summaries",
    }
    return report, events


D2_RESOURCES: dict[str, dict[str, Any]] = {
    "tight": {
        "fleet_size": 5,
        "fleet_mix_override": {"Heavy": 2, "Medium": 2, "Light": 1},
        "bay_capacities": dict.fromkeys(STAGE_KEYS, 1),
    },
    "buffered": {
        "fleet_size": 10,
        "fleet_mix_override": {"Heavy": 4, "Medium": 4, "Light": 2},
        "bay_capacities": dict.fromkeys(STAGE_KEYS, 2),
    },
}
_D2_RELEASES = {
    "nominal": (0, 7200, 14_400, 21_600),
    "peak": (0, 0, 300, 300, 600, 600),
    "disruption": (0, 300, 7200, 7200, 14_700, 14_700),
}


def _d2_tapes() -> dict[str, dict[str, Any]]:
    result = {}
    for workload, releases in _D2_RELEASES.items():
        for index in range(1, 6):
            shift = (index - 1) * 30
            tape = _tape(f"DEV-{workload}-{index}", [value + shift for value in releases])
            tape["workload"] = workload
            tape["design_effect"] = {
                "nominal": "spaced deterministic arrivals",
                "peak": "simultaneous/bunched deterministic arrivals",
                "disruption": "arrival-tape quiet gap followed by bunching; no fault injection",
            }[workload]
            result[tape["tape_id"]] = tape
    return result


D2_TAPES = _d2_tapes()


def _simultaneity(tape: Mapping[str, Any]) -> int:
    return max(Counter(row["release_s"] for row in tape["wagons"]).values(), default=0)


def validate_d2_actual_row(row: Mapping[str, Any]) -> None:
    """Reject unbound/ineffective rows, then refuse the deferred actual generation."""
    label = row.get("resource_label")
    _require(label in D2_RESOURCES, f"Unbound D2 resource label {label!r}")
    _require(row.get("resource_binding") == D2_RESOURCES[label],
             f"D2 resource label {label!r} has no exact resource binding")
    tape = row.get("input_tape")
    _require(isinstance(tape, Mapping) and tape.get("tape_id") in D2_TAPES,
             "D2 actual row has no bound input tape")
    workload = row.get("workload")
    _require(workload in _D2_RELEASES and tape.get("workload") == workload,
             "D2 workload label is unbound")
    _workload(tape)
    releases = [wagon["release_s"] for wagon in tape["wagons"]]
    _require(bool(releases) and any(0 <= value < HORIZON_S for value in releases),
             "D2 workload is ineffective: no release enters the 24h horizon")
    _require(tape == D2_TAPES[tape["tape_id"]], "D2 input tape differs from its authored binding")
    _require(all(wagon["external_arrival_s"] == wagon["release_s"] for wagon in tape["wagons"]),
             "D2 external arrival tape is incomplete")
    simultaneous = _simultaneity(tape)
    if workload == "nominal":
        _require(len(set(releases)) >= 2 and simultaneous == 1,
                 "D2 nominal workload has no spaced-arrival effect")
    elif workload == "peak":
        _require(simultaneous >= 2, "D2 peak workload has no arrival-bunching effect")
    else:
        gaps = [b - a for a, b in zip(sorted(set(releases)), sorted(set(releases))[1:])]
        _require(simultaneous >= 2 and max(gaps, default=0) >= 3600,
                 "D2 disruption tape has no quiet-gap/bunching effect")
    raise EvidenceError("D2 actual generation is deferred; use --validate-only")


def build_d2_design() -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate and return 90 planned rows; never execute the D2 grid."""
    scenario = load_scenario(WORKSHOP)
    chargers = list(workshop_100v2_charger_resources(scenario))
    capabilities = [
        {
            "vehicle_class": vehicle.name,
            "compatible_components": sorted(vehicle.compatible),
            "payload_capacity_units": vehicle.capacity,
            "provenance": "existing uncalibrated model vehicle class",
        }
        for vehicle in CLASSES
    ]
    rows = []
    triples = []
    for resource_label, binding in D2_RESOURCES.items():
        for workload in _D2_RELEASES:
            for index in range(1, 6):
                tape = copy.deepcopy(D2_TAPES[f"DEV-{workload}-{index}"])
                triple_id = f"{resource_label}/{tape['tape_id']}"
                triples.append({
                    "triple_id": triple_id, "resource_label": resource_label,
                    "workload": workload, "tape_id": tape["tape_id"], "policies": list(POLICIES),
                })
                for policy in POLICIES:
                    rows.append({
                        "row_id": f"{triple_id}/{policy}",
                        "triple_id": triple_id,
                        "resource_label": resource_label,
                        "resource_binding": copy.deepcopy(binding),
                        "workload": workload,
                        "tape_id": tape["tape_id"],
                        "input_tape": copy.deepcopy(tape),
                        "policy": policy,
                        "scenario_id": WORKSHOP,
                        "horizon_s": HORIZON_S,
                        "shift_hours": 24,
                        "batching_contract": "single_part",
                        "process_topology_mode": "nested_blocks",
                        "production_queue": "FIFO",
                        "bay_guidance": False,
                        "status": "planned_not_executed",
                        "execution": None,
                        "execution_unavailable_reason": "D2 actual generation deferred by Stage-I scope",
                    })
    _require(len(rows) == 90 and len(triples) == 30 and len(D2_TAPES) == 15,
             "D2 design cardinality drifted")
    _require(len({row["row_id"] for row in rows}) == 90
             and len({row["triple_id"] for row in rows}) == 30,
             "D2 row/triple identities are not unique")
    for tape_id in D2_TAPES:
        uses = [row for row in rows if row["tape_id"] == tape_id]
        _require(len(uses) == 6 and {row["resource_label"] for row in uses}
                 == set(D2_RESOURCES), f"{tape_id} is not reused across both resources")
    # Every row passes resource/tape/effectiveness validation before the expected deferral.
    for row in rows:
        try:
            validate_d2_actual_row(row)
        except EvidenceError as exc:
            _require(str(exc) == "D2 actual generation is deferred; use --validate-only",
                     f"D2 design row {row['row_id']} is invalid: {exc}")
    report = {
        "schema_version": D2_SCHEMA_VERSION,
        "development_only": True,
        "suite": "d2",
        "status": "validated_design_only",
        "evidence_valid": True,
        "validate_only": True,
        "actual_generation_executed": False,
        "actual_generation_deferred": True,
        "worker_count": 1,
        "scenario_id": WORKSHOP,
        "horizon_s": HORIZON_S,
        "shift_hours": 24,
        "batching_contract": "single_part",
        "process_topology_mode": "nested_blocks",
        "production_queue": "FIFO",
        "planned_row_count": len(rows),
        "triple_count": len(triples),
        "tape_id_count": len(D2_TAPES),
        "resource_labels": list(D2_RESOURCES),
        "workloads": list(_D2_RELEASES),
        "tape_ids": list(D2_TAPES),
        "vehicle_capabilities": capabilities,
        "charger_resources": chargers,
        "effective_flags": {
            "r3_enabled": True,
            "r3_h4_energy_audit": True,
            "r3_enforce_battery_availability": False,
            "r3_book_charger_trips": False,
            "decision_latency_mode": "zero",
            "nonzero_decision_latency_available": False,
            "fault_injection_enabled": False,
            "disruption_meaning": "input-tape timing only; not a vehicle/resource fault",
            "physical_actuation_enabled": False,
        },
        "triples": triples,
        "planned_rows": rows,
        "field_acceptance": False,
        "limitations": [
            "Validation covers identities, resource bindings and input-tape effectiveness only.",
            "No D2 physical generation, KPI, replay, policy comparison or full grid was executed.",
            "No nonzero decision latency or fault-injection availability is claimed.",
        ],
    }
    events = {
        "schema_version": EVENT_SCHEMA_VERSION,
        "development_only": True,
        "suite": "d2",
        "event_count": 0,
        "events": [],
        "event_evidence_unavailable_reason": "D2 is design-only; no actual events were generated",
    }
    return report, events


__all__ = (
    "DECISION_TRACE_LIMIT", "D2_RESOURCES", "D2_TAPES", "EvidenceError",
    "POLICIES", "RECEIPT_TRACE_LIMIT", "SMOKE_CASES", "build_d2_design",
    "compare_cases", "competition_from_pairs", "execute_case", "run_smoke12",
    "validate_case", "validate_d2_actual_row", "verify_replay",
)
