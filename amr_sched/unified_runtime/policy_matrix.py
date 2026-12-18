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
from pathlib import Path, PurePosixPath
from time import perf_counter
from typing import Any

from amr_sched.algorithms.uok_rh import UokRhConfig
from amr_sched.rf_mars.hetero_fleet import CLASSES
from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.rf_mars.workshop_v2_100agv import workshop_100v2_charger_resources

from .delivery_kpis import enable_delivery_kpis, finalize_delivery_kpis
from .development_tapes import (
    TIMING_PROFILE as D2_TIMING_PROFILE,
)
from .development_tapes import (
    WORKLOADS as D2_WORKLOADS,
)
from .development_tapes import (
    development_tapes,
    get_development_tape,
    normalized_tape_digest,
    validate_development_tape,
    validate_development_tape_set,
)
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
D2_BOUND_SCHEMA_VERSION = "stage-i3-d2-bound-tapes/2"
D2_BOUND_EVENT_SCHEMA_VERSION = "stage-i3-d2-bound-tapes-events/2"
D2_ARRIVAL_WINDOW_S = 86_400.0
D2_FOLLOW_UP_S = 10_800.0
D2_OBSERVATION_HORIZON_S = D2_ARRIVAL_WINDOW_S + D2_FOLLOW_UP_S
D2_DECISION_TRACE_LIMIT = 1024
D2_RECEIPT_TRACE_LIMIT = 1024
D2_PILOT_TAPE_ID = "DEV-peak-1"
D2_PILOT_RESOURCE_LABEL = "tight"
D2_SCENARIO_IDENTITY_SCHEMA = "stage-i3-d2-scenario-identity/1"
D2_RUNTIME_SETTINGS_SCHEMA = "stage-i3-d2-runtime-settings/1"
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


def d2_scenario_identity() -> dict[str, Any]:
    """Hash the loaded D2 scene and its canonical runtime bundle, not a host path."""
    scenario = load_scenario(WORKSHOP)
    canonical = scenario.to_dict()
    bundle = canonical.get("runtime_bundle")
    _require(isinstance(bundle, dict) and all(f"G{index}" in bundle for index in range(1, 7)),
             "D2 canonical runtime bundle is incomplete")
    root = Path(__file__).resolve().parents[2]
    assets = []
    for name in scenario.source_paths:
        relative = PurePosixPath(name)
        _require(name == relative.as_posix() and not relative.is_absolute()
                 and ".." not in relative.parts and relative.parts,
                 "D2 scenario source path is not a stable repository-relative POSIX path")
        path = root.joinpath(*relative.parts)
        _require(path.is_file(), f"D2 scenario source is missing: {name}")
        raw = path.read_bytes()
        assets.append({
            "path": name,
            "content_sha256": sha256(raw).hexdigest(),
            "lf_content_sha256": sha256(raw.replace(b"\r\n", b"\n")).hexdigest(),
        })
    _require(len(assets) == 1 and scenario.asset_sha256 == assets[0]["lf_content_sha256"],
             "D2 loaded scenario asset digest differs from its source")
    return {
        "schema_version": D2_SCENARIO_IDENTITY_SCHEMA,
        "scenario_id": scenario.scenario_id,
        "source_assets": assets,
        "canonical_scenario_sha256": _digest(canonical),
        "canonical_runtime_bundle_sha256": _digest(bundle),
        "node_count": scenario.node_count,
        "edge_count": len(scenario.edges),
        "metadata_only": scenario.metadata_only,
    }


def d2_runtime_settings() -> dict[str, Any]:
    """Return the fixed settings that select deterministic D2 driver behavior."""
    scenario = load_scenario(WORKSHOP)
    return {
        "schema_version": D2_RUNTIME_SETTINGS_SCHEMA,
        "scenario_loader": {"strict_assets": True, "allow_synthetic_fallback": False},
        "engine": {
            "reservation_backend": "auto",
            "traffic_mode": "FOLLOW",
            "traffic_planner_mode": "T0_contiguous",
            "preserve_legacy_t0_timing": True,
            "fixed_layout_contract": True,
            "bay_capacity_mode": "g4_parallel_bays",
            "rolling_policy_fleet_override": False,
            "decision_latency_mode": "zero",
            "enable_fast_cvcr_tx": False,
            "physical_actuation_enabled": False,
            "worker_count": 1,
        },
        "policies": list(POLICIES),
        "r3_config": _r3(scenario).as_record(),
    }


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
    by_job: dict[int, list[int]] = defaultdict(list)
    for aid, jid in pairs:
        by_job[jid].append(aid)
    unseen = set(adjacent)
    single_carrier = []
    while unseen:
        seed = min(unseen)
        agents = {seed}
        pending = [seed]
        component_jobs = set()
        while pending:
            aid = pending.pop()
            for jid in adjacent[aid]:
                component_jobs.add(jid)
                for other in by_job[jid]:
                    if other not in agents:
                        agents.add(other)
                        pending.append(other)
        unseen -= agents
        if len(agents) == 1 and len(component_jobs) >= 2:
            single_carrier.append({
                "agent_id": next(iter(agents)),
                "candidate_job_ids": sorted(component_jobs),
                "evidence": "these jobs have no compatible carrier outside this one-agent component",
            })
    return {
        "status": "triggered" if deficiency else "untriggered",
        "triggered": bool(deficiency),
        "eligible_job_count": len(jobs),
        "dispatchable_compatible_agent_count": len(adjacent),
        "maximum_simultaneous_job_assignments": maximum,
        "unmatched_job_count": deficiency,
        "shared_compatible_carriers": shared,
        "single_carrier_scarcity_detected": bool(single_carrier),
        "single_carrier_scarcity": single_carrier,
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


def _departure_events(driver: _Physical9PartDriver) -> list[dict[str, Any]]:
    return [
        {"time_s": float(row[0]), "job_id": int(row[2]), "agent_id": int(row[3])}
        for row in driver.engine.event_log if len(row) == 4 and row[1] == "departure"
    ]


def _tour_evidence(tour: Any, *, steps: bool = False) -> dict[str, Any]:
    rows = [
        {"resource": step.resource, "seconds": _finite(step.seconds, "route step"),
         "milestone": step.milestone}
        for step in tour.steps
    ]
    result = {
        "depart_s": _finite(tour.depart_s, "tour departure"),
        "conflict": tour.conflict,
        "route_sha256": _digest(rows),
        "route_step_count": len(rows),
    }
    if steps:
        result["steps"] = rows
    return result


def _observe_execution(driver: _Physical9PartDriver, bridge: Any) -> tuple[list, Any]:
    """Observe actual candidate selection/commit order without changing return values."""
    engine = driver.engine
    commits = []
    real_assign = engine._assign
    real_install = engine._install_assignment
    real_apply_plan = engine._apply_selected_dispatch_plan
    rolling_type = type(engine._rolling_policy)
    real_propose = rolling_type.propose
    active: dict[str, Any] = {}
    applying: dict[str, Any] = {}

    def observe_apply_plan(plan: Any) -> Any:
        applying["epoch_id"] = plan.get("physical_epoch_id")
        try:
            return real_apply_plan(plan)
        finally:
            applying.clear()

    def observe_propose(policy: Any, primary: Any, alternate: Any = None, **kwargs: Any) -> Any:
        selected = real_propose(policy, primary, alternate, **kwargs)
        task = kwargs.get("task")
        if active and task is not None and int(task.task_id) == active["job_id"]:
            primary_row = _tour_evidence(primary)
            alternate_row = None if alternate is None else _tour_evidence(alternate)
            selected_option = "primary" if selected is primary else "alternate"
            _require(selected_option == "primary" or selected is alternate,
                     "Route selector returned an uncertified candidate")
            active["selection"] = {
                "route_selector": rolling_type.__name__,
                "selected_option": selected_option,
                "primary": primary_row,
                "alternate": alternate_row,
                "candidate_pool_sha256": _digest([primary_row, alternate_row]),
            }
        return selected

    def observe_install(agent: Any, job: Any, selected: Any, shifts: Any = (), **kwargs: Any) -> Any:
        result = real_install(agent, job, selected, shifts, **kwargs)
        _require(active.get("job_id") == job.id and "selection" in active,
                 f"Committed job {job.id} lacks route-selection evidence")
        epoch_id = applying.get("epoch_id")
        event = bridge._epoch_by_id.get(epoch_id)
        _require(event is not None and [int(agent.id), int(job.id)] in [
            [row["agent_id"], row["job_id"]] for row in event["proposed_pairs"]
        ], f"Committed job {job.id} lacks its exact proposal epoch")
        commits.append({
            "commit_sequence": len(commits),
            "epoch_id": epoch_id,
            "assigned_s": float(engine.now),
            "agent_id": int(agent.id),
            "job_id": int(job.id),
            "precommit_reservation_sha256": active["reservation_sha256"],
            **_tour_evidence(selected, steps=True),
            **active["selection"],
        })
        return result

    def observe_assign(agent: Any, job: Any) -> Any:
        active.clear()
        active.update({
            "job_id": int(job.id),
            "reservation_sha256": _digest({
                resource: list(entries)
                for resource, entries in sorted(engine.calendar.bookings.items())
            }),
        })
        try:
            return real_assign(agent, job)
        finally:
            active.clear()

    rolling_type.propose = observe_propose
    engine._apply_selected_dispatch_plan = observe_apply_plan
    engine._install_assignment = observe_install
    engine._assign = observe_assign

    def restore() -> None:
        rolling_type.propose = real_propose
        del engine._assign
        del engine._install_assignment
        del engine._apply_selected_dispatch_plan

    return commits, restore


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
    _authored: Mapping[str, Any] | None = None,
    uok_rh_config: UokRhConfig | None = None,
    _resource_label: str | None = None,
    decision_latency_mode: str = "zero",
    decision_latency_s: float = 0.0,
) -> dict[str, Any]:
    """Execute one real arm and return detached row/event/hash evidence."""
    bound = _resource_label is not None
    _require(bound or case_id in SMOKE_BY_ID, f"Unknown smoke case {case_id!r}")
    _require(bound or _authored is None, "Smoke inputs cannot be replaced")
    _require(policy in POLICIES, f"Unsupported development policy {policy!r}")
    _require(type(repeat) is int and repeat in (0, 1), "Smoke repeat must be 0 or 1")
    _require(
        type(decision_trace_limit) is int
        and 1 <= decision_trace_limit <= (4096 if bound else 128),
        "decision_trace_limit is outside its bounded suite limit",
    )
    _require(
        type(receipt_trace_limit) is int
        and 2 <= receipt_trace_limit <= (4096 if bound else 256),
        "receipt_trace_limit is outside its bounded suite limit",
    )
    wall_start = perf_counter()
    authored = copy.deepcopy(SMOKE_BY_ID[case_id] if _authored is None else _authored)
    scenario = load_scenario(authored["scenario_id"])
    r3 = _r3(scenario)
    authored["r3_config"] = r3.as_record()
    exogenous_sha256 = _digest(authored)
    values = dict(authored["config"])
    values.pop("production_queue")
    config = Physical9PartConfig(
        physical_policy=policy, r3_config=r3, uok_rh_config=uok_rh_config,
        decision_latency_mode=decision_latency_mode,
        decision_latency_s=decision_latency_s,
        **values,
    )
    driver = _Physical9PartDriver(scenario, _workload(authored["input_tape"]), config)
    bridge = driver._physical_policy_bridge
    _require(bridge is not None, f"{policy} did not attach its actual physical bridge")
    bridge.decision_trace_limit = decision_trace_limit
    bridge.receipt_trace_limit = receipt_trace_limit
    jobs: dict[int, dict[str, Any]] = {}
    enable_delivery_kpis(driver.engine, jobs, 0.0, config.horizon_s)
    execution_commits, restore_execution_observer = _observe_execution(driver, bridge)
    try:
        driver.engine._advance_to(OBSERVATION_TICK_S)
        initial_trace = bridge.to_dict()
        while bound and not initial_trace["decision_epochs"]:
            next_event = driver.engine.next_event_s
            _require(next_event is not None and next_event <= config.horizon_s,
                     f"{case_id}/{policy} produced no decision epoch before its finite horizon")
            driver.engine._advance_to(next_event)
            driver._consume_engine_log()
            if driver.engine.dirty:
                driver.engine._settle()
                driver._consume_engine_log()
            initial_trace = bridge.to_dict()
        _require(initial_trace["decision_epochs"], f"{case_id}/{policy} produced no decision epoch")
        first = copy.deepcopy(initial_trace["decision_epochs"][0])
        _require(
            bound or first["now_s"] == OBSERVATION_TICK_S,
            f"{case_id}/{policy} first epoch is not the authored preselection tick",
        )
        # C1's first_decision alias intentionally means first *non-empty* proposal.
        # Retain the actual first epoch even when UOK legitimately proposes nothing.
        first_nonempty = copy.deepcopy(initial_trace["first_decision"])
        projection = bridge.state.view.to_dict()
        report = driver.run()
    finally:
        restore_execution_observer()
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
        window_end_s=float(authored.get("arrival_window_s", config.horizon_s)),
        observed_through_s=config.horizon_s,
        daily_target_wagons=len(tape_arrivals),
    )
    trace = report.physical_policy_trace
    # Delayed first epochs acquire their terminal outcome after the initial tick.
    first = copy.deepcopy(trace["decision_epochs"][0])
    first_nonempty = copy.deepcopy(trace["first_decision"])
    competition_epochs = [
        {
            "epoch_id": epoch["epoch_id"],
            "now_s": epoch["now_s"],
            **competition_from_pairs(epoch["prepolicy_pairs"]),
        }
        for epoch in trace["decision_epochs"]
    ]
    triggered = [row for row in competition_epochs if row["triggered"]]
    single_carrier = [row for row in triggered if row["single_carrier_scarcity_detected"]]
    competition = {
        "status": "triggered" if triggered else "untriggered",
        "triggered": bool(triggered),
        "first_decision": competition_epochs[first["epoch_id"] - 1],
        "single_carrier_scarcity_detected": bool(single_carrier),
        "single_carrier_scarcity_epoch_ids": [row["epoch_id"] for row in single_carrier],
        "first_single_carrier_scarcity": single_carrier[0] if single_carrier else None,
        "first_single_carrier_scarcity_unavailable_reason": (
            None if single_carrier else "no triggered epoch isolated a one-compatible-carrier component"
        ),
        "triggered_epoch_ids": [row["epoch_id"] for row in triggered],
        "epochs": competition_epochs,
        "selection_intervention": "none; only actual pre-policy eligible pairs were observed",
        "untriggered_reason": (
            None if triggered else
            "no actual epoch had more eligible jobs than a distinct-carrier matching can serve"
        ),
    }
    vehicle_resources = _vehicle_resources(driver)
    vehicle_classes = {row["agent_id"]: row["vehicle_class"] for row in vehicle_resources}
    for epoch in competition_epochs:
        for scarcity in epoch["single_carrier_scarcity"]:
            scarcity["vehicle_class"] = vehicle_classes[scarcity["agent_id"]]
    assigned = _assigned_events(driver)
    departures = _departure_events(driver)
    receipt_times = {
        (row["agent_id"], row["job_id"], row["milestone"]): row["time_s"]
        for row in trace["receipts"]
    }
    departure_times = {
        (row["agent_id"], row["job_id"]): row["time_s"] for row in departures
    }
    for commit in execution_commits:
        pair = (commit["agent_id"], commit["job_id"])
        commit["actual_departure_s"] = departure_times.get(pair)
        commit["picked_s"] = receipt_times.get((*pair, "picked"))
        commit["delivered_s"] = receipt_times.get((*pair, "delivered"))
    operations = _operations(driver)
    physical = report.to_dict()
    wall_elapsed = perf_counter() - wall_start
    latency_telemetry = (
        driver.engine.unified_coord_telemetry()["latency_metrics"]
        if decision_latency_mode != "zero" else None
    )
    identity = {
        "case_id": case_id,
        "policy": policy,
        "repeat": repeat,
        "row_id": (
            f"{_resource_label}/{case_id}/{policy}/repeat-{repeat}"
            if bound else f"{case_id}/{policy}/repeat-{repeat}"
        ),
    }
    if decision_latency_mode != "zero":
        identity.update({
            "decision_latency_mode": decision_latency_mode,
            "decision_latency_s": float(decision_latency_s),
            "row_id": f"{identity['row_id']}/latency-{decision_latency_mode}",
        })
    if bound:
        identity.update({
            "resource_label": _resource_label,
            "triple_id": f"{_resource_label}/{case_id}",
            "tape_id": authored["input_tape"]["tape_id"],
            "workload": authored["input_tape"]["workload"],
        })
    event = {
        "schema_version": D2_BOUND_EVENT_SCHEMA_VERSION if bound else EVENT_SCHEMA_VERSION,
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
        "departure_events": departures,
        "execution_commits": execution_commits,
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
        "vehicle_resources": vehicle_resources,
        "facility_resources": {
            stage: sorted(driver.engine.topology.facilities.get(stage, ()))
            for stage in sorted(driver.engine.topology.facilities)
        },
        "bay_capacities": dict(driver.capacities),
        "charger_resources": list(driver.engine._r3.config.charger_resources),
    }
    if latency_telemetry is not None:
        event["decision_latency"] = copy.deepcopy(latency_telemetry)
    raw = (report.battery_summary or {}).get("h4_energy_audit")
    backlog = _backlog(driver, report)
    decision_payload = {
        "exogenous_sha256": exogenous_sha256,
        "policy": policy,
        "decision_epochs": trace["decision_epochs"],
        "assigned_events": assigned,
        "departure_events": departures,
        "execution_commits": execution_commits,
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
        "schema_version": D2_BOUND_SCHEMA_VERSION if bound else SCHEMA_VERSION,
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
            "execution_commits": len(execution_commits),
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
            "simulated_decision_latency_s": (
                0.0 if latency_telemetry is None else float(latency_telemetry["total_latency_s"])
            ),
            "wall_time_added_to_simulation": False,
            "latency_basis": (
                "existing driver decision_latency_mode=zero" if latency_telemetry is None else
                "physical decision span injected into virtual time; host wall elapsed remains separate"
            ),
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
            "nonzero_decision_latency_available": decision_latency_mode != "zero",
            "fault_injection_enabled": False,
            "physical_actuation_enabled": False,
        },
        "competition": {
            key: competition[key] for key in (
                "status", "triggered", "first_decision", "triggered_epoch_ids",
                "single_carrier_scarcity_detected", "single_carrier_scarcity_epoch_ids",
                "first_single_carrier_scarcity", "first_single_carrier_scarcity_unavailable_reason",
                "selection_intervention", "untriggered_reason",
            )
        },
        "field_acceptance": False,
    }
    if bound:
        closed = (
            report.wagons_inducted == report.wagons_eligible
            and report.wagons_incomplete == 0
            and report.verified_agv_legs_count == report.expected_legs_count
        )
        row.update({
            "completion_status": "closed" if closed else "open",
            "open_reason": None if closed else "finite observation/follow-up horizon ended with outstanding work",
            "resource_binding": copy.deepcopy(D2_RESOURCES[_resource_label]),
            "normalized_tape_sha256": normalized_tape_digest(authored["input_tape"]),
            "costs": {
                "all_required_delivery_elapsed_s": kpis["all_required_delivery_elapsed_s"],
                "mean_completed_turnaround_s": physical["mean_turnaround_s"],
                "max_completed_turnaround_s": physical["max_turnaround_s"],
                "simulated_decision_latency_s": row["elapsed"]["simulated_decision_latency_s"],
                "incomplete_wagons": report.wagons_incomplete,
            },
        })
        row["effective_flags"].update({
            "timing_profile": config.timing_profile,
            "arrival_window_s": D2_ARRIVAL_WINDOW_S,
            "follow_up_horizon_s": D2_FOLLOW_UP_S,
            "observation_horizon_s": config.horizon_s,
            "external_arrival_interruption_only": True,
            "kind_group_last_kit_surrogate": "ff7f459 transport-priority surrogate; no whole-wagon claim",
        })
        event["development_contract"] = {
            "tape_version": 2,
            "future_realizations_visible_to_scorer": False,
            "scorer_input": "actual physical projection at the current tick only",
            "matched_input": "identical authored tape/config across resource points and policies",
            "endogenous_effects": "assignment, route, timing and subsequent pre-policy domains may diverge",
            "fault_injection_enabled": False,
            "disruption": "exogenous arrival interruption and catch-up only; never a delayed vehicle/resource fault",
            "ff7f459_kind_group_last_kit_surrogate": True,
            "whole_wagon_surrogate_claim": False,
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
    bound = row.get("schema_version") == D2_BOUND_SCHEMA_VERSION
    if bound:
        resource_label = row.get("resource_label")
        _require(event.get("schema_version") == D2_BOUND_EVENT_SCHEMA_VERSION,
                 f"{label} event schema drifted")
        _require(resource_label in D2_RESOURCES
                 and row.get("resource_binding") == D2_RESOURCES[resource_label],
                 f"{label} has an invalid resource label/binding")
        tape = event["exogenous_input"]["input_tape"]
        validate_development_tape(tape)
        actual_mix = Counter(row["vehicle_class"] for row in event["vehicle_resources"])
        _require(dict(actual_mix) == row["resource_binding"]["fleet_mix_override"]
                 and len(event["vehicle_resources"]) == row["resource_binding"]["fleet_size"],
                 f"{label} actual fleet differs from its resource label")
        _require(row.get("normalized_tape_sha256") == normalized_tape_digest(tape),
                 f"{label} normalized tape fingerprint differs")
        _require(row.get("completion_status") in {"open", "closed"},
                 f"{label} has no finite-horizon completion status")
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
        if epoch["delayed_invalidation"] is not None:
            _require(not committed and not failed and set(unattempted) == set(proposed),
                     f"{epoch_label} invalidation did not retain every unattempted proposal")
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
    _require(len(receipts) == counters["pickup_receipts"] + counters["delivery_receipts"],
             f"{label} raw receipt counters are incomplete")
    if not bound:
        _require(len(receipts) == 2 * len(assigned_pairs),
                 f"{label} raw receipt trace is incomplete")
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
        if not bound:
            _require(picked is not None and delivered is not None,
                     f"{label} pair {(aid, jid)} lacks actual receipts")
        _require(not bound or delivered is None or picked is not None,
                 f"{label} has delivery without pickup for {(aid, jid)}")
        for receipt in (picked, delivered):
            if receipt is None:
                continue
            _require(receipt["agent_id"] == aid,
                     f"{label} receipt agent differs for {(aid, jid)}")
            _require(assignment["time_s"] <= receipt["time_s"],
                     f"{label} receipt order is not causal for {(aid, jid)}")
            identity = (receipt["leg_key"], receipt["wagon_id"], tuple(receipt["part_ids"]))
            _require(identity == proposal_identity[jid],
                     f"{label} receipt identity differs for {(aid, jid)}")
        if picked is not None and delivered is not None:
            _require(picked["time_s"] <= delivered["time_s"],
                     f"{label} delivery precedes pickup for {(aid, jid)}")
    execution = event["execution_commits"]
    _require(len(execution) == len(assigned_pairs), f"{label} omitted committed route evidence")
    departure_by_pair = {}
    for departure_row in event["departure_events"]:
        pair = (departure_row["agent_id"], departure_row["job_id"])
        _require(pair not in departure_by_pair, f"{label} repeats a departure for {pair}")
        departure_by_pair[pair] = departure_row
    _require(len(departure_by_pair) == len(assigned_pairs),
             f"{label} has incomplete or unexpected departure events")
    committed_by_epoch = {
        epoch["epoch_id"]: set(_pairs(epoch["committed_pairs"], f"{label} committed"))
        for epoch in epochs
    }
    for index, commit in enumerate(execution):
        pair = (commit["agent_id"], commit["job_id"])
        assignment = event["assigned_events"][index]
        _require(commit["commit_sequence"] == index and pair == assigned_pairs[index]
                 and commit["assigned_s"] == assignment["time_s"]
                 and pair in committed_by_epoch.get(commit["epoch_id"], set()),
                 f"{label} execution commit {index} differs from its assignment")
        steps = commit["steps"]
        _require(commit["route_step_count"] == len(steps)
                 and commit["route_sha256"] == _digest(steps),
                 f"{label} route fingerprint differs for {pair}")
        option = commit["selected_option"]
        _require(option in {"primary", "alternate"}
                 and commit[option]["route_sha256"] == commit["route_sha256"]
                 and commit["candidate_pool_sha256"] == _digest([
                     commit["primary"], commit["alternate"],
                 ]), f"{label} selected route is outside its observed candidate pool")
        expected_selector = "BMFFJDispatcher" if policy == "strong_decoupled" else "RollingHorizon"
        _require(commit["route_selector"] == expected_selector,
                 f"{label} policy-private route selector drifted")
        _require(isinstance(commit["precommit_reservation_sha256"], str)
                 and len(commit["precommit_reservation_sha256"]) == 64,
                 f"{label} omitted pre-commit reservation ordering evidence")
        departure = departure_by_pair.get(pair)
        picked = receipt_by_key.get((pair[1], "picked"))
        delivered = receipt_by_key.get((pair[1], "delivered"))
        _require(departure is not None
                 and commit["actual_departure_s"] == commit["depart_s"] == departure["time_s"]
                 and commit["assigned_s"] <= commit["actual_departure_s"],
                 f"{label} committed route timing differs from raw departure")
        for receipt, field in ((picked, "picked_s"), (delivered, "delivered_s")):
            expected_time = None if receipt is None else receipt["time_s"]
            _require(commit[field] == expected_time,
                     f"{label} {field} differs from raw receipt evidence")
    physical = event["physical_report"]
    wagon_count = len(event["exogenous_input"]["input_tape"]["wagons"])
    expected = 18 * wagon_count
    if bound:
        _require(physical["wagons_eligible"] == physical["wagons_inducted"] == wagon_count
                 and physical["wagons_completed"] + physical["wagons_incomplete"] == wagon_count
                 and physical["expected_legs_count"] == expected
                 and physical["released_legs_count"] <= expected
                 and physical["verified_agv_legs_count"] <= physical["released_legs_count"],
                 f"{label} finite-horizon receipt/backlog counts are inconsistent")
        closed = physical["wagons_incomplete"] == 0
        _require((row["completion_status"] == "closed") == closed
                 and (closed or bool(row.get("open_reason"))),
                 f"{label} open/closed status differs from backlog")
        if closed:
            _require(physical["released_legs_count"] == physical["verified_agv_legs_count"] == expected
                     and physical["agv_required_coverage_pct"] == 100.0,
                     f"{label} closed without complete physical receipts")
    else:
        _require(physical["wagons_eligible"] == physical["wagons_inducted"]
                 == physical["wagons_completed"] == wagon_count
                 and physical["wagons_incomplete"] == 0,
                 f"{label} did not close its authored tape")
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
             and decision_payload["departure_events"] == event["departure_events"]
             and decision_payload["execution_commits"] == execution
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


def _commit_brief(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        key: row[key] for key in (
            "commit_sequence", "epoch_id", "assigned_s", "agent_id", "job_id",
            "precommit_reservation_sha256", "route_selector", "selected_option",
            "candidate_pool_sha256", "route_sha256", "route_step_count", "depart_s",
            "actual_departure_s", "picked_s", "delivered_s",
        )
    }


def _execution_state(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        key: row[key] for key in (
            "assigned_s", "agent_id", "job_id", "precommit_reservation_sha256",
            "candidate_pool_sha256", "route_sha256", "depart_s",
            "actual_departure_s", "picked_s", "delivered_s",
        )
    }


def _execution_difference(
    left: Mapping[str, Any], right: Mapping[str, Any],
    left_prior: Sequence[Mapping[str, Any]], right_prior: Sequence[Mapping[str, Any]],
) -> dict[str, Any] | None:
    fields = (
        "assigned_s", "route_sha256", "depart_s", "actual_departure_s",
        "picked_s", "delivered_s",
    )
    mismatched = [key for key in fields if left[key] != right[key]]
    if not mismatched:
        return None
    path_changed = left["route_sha256"] != right["route_sha256"]
    reservations_match = (
        left["precommit_reservation_sha256"] == right["precommit_reservation_sha256"]
    )
    candidates_match = left["candidate_pool_sha256"] == right["candidate_pool_sha256"]
    if path_changed and reservations_match and candidates_match:
        classification = "execution_path_effect_from_route_selection"
    elif path_changed:
        classification = "execution_path_effect_after_reservation_or_candidate_divergence"
    elif reservations_match:
        classification = "execution_timing_effect"
    else:
        classification = "execution_timing_effect_after_reservation_divergence"
    first_step = None
    if path_changed:
        left_steps, right_steps = left["steps"], right["steps"]
        index = next(
            (index for index, (a, b) in enumerate(zip(left_steps, right_steps)) if a != b),
            min(len(left_steps), len(right_steps)),
        )
        first_step = {
            "step_index": index,
            "left": left_steps[index] if index < len(left_steps) else None,
            "right": right_steps[index] if index < len(right_steps) else None,
            "left_step_unavailable_reason": None if index < len(left_steps) else "route ended",
            "right_step_unavailable_reason": None if index < len(right_steps) else "route ended",
        }
    pair = (left["agent_id"], left["job_id"])
    identical_prior = 0
    for a, b in zip(left_prior, right_prior):
        if (a["agent_id"], a["job_id"]) != (b["agent_id"], b["job_id"]):
            break
        if _execution_state(a) != _execution_state(b):
            break
        identical_prior += 1
    return {
        "classification": classification,
        "epoch_id": left["epoch_id"],
        "committed_pair": list(pair),
        "same_committed_pair": True,
        "assignment_attribution": False,
        "mismatched_fields": mismatched,
        "precommit_reservation_order_matches": reservations_match,
        "candidate_pool_matches": candidates_match,
        "first_differing_route_step": first_step,
        "first_differing_route_step_unavailable_reason": (
            None if first_step is not None else "committed route fingerprints match"
        ),
        "identical_prior_commit_count": identical_prior,
        "left_commit": _commit_brief(left),
        "right_commit": _commit_brief(right),
        "left_prior_commits": [_commit_brief(row) for row in left_prior[-4:]],
        "right_prior_commits": [_commit_brief(row) for row in right_prior[-4:]],
        "reason": (
            "the same simultaneous committed pair acquired a different executed route/timing; "
            "this is not an assignment-attribution difference"
        ),
    }


def _compare_execution(
    left: Mapping[str, Any], right: Mapping[str, Any], cutoff_epoch: int | None,
) -> dict[str, Any] | None:
    """Compare only complete epochs before the first action/domain divergence."""
    def rows(event: Mapping[str, Any]) -> list[Mapping[str, Any]]:
        return [
            row for row in event["execution_commits"]
            if cutoff_epoch is None or row["epoch_id"] < cutoff_epoch
        ]

    left_rows, right_rows = rows(left), rows(right)
    left_epochs = sorted({row["epoch_id"] for row in left_rows})
    right_epochs = sorted({row["epoch_id"] for row in right_rows})
    _require(left_epochs == right_epochs,
             "Comparable execution traces have unexpected epoch coverage")
    for epoch_id in left_epochs:
        left_epoch = [row for row in left_rows if row["epoch_id"] == epoch_id]
        right_epoch = [row for row in right_rows if row["epoch_id"] == epoch_id]
        left_by_pair = {(row["agent_id"], row["job_id"]): row for row in left_epoch}
        right_by_pair = {(row["agent_id"], row["job_id"]): row for row in right_epoch}
        _require(len(left_by_pair) == len(left_epoch) and len(right_by_pair) == len(right_epoch)
                 and set(left_by_pair) == set(right_by_pair),
                 "Committed-set divergence was not stopped before execution comparison")
        ordered = sorted(
            left_by_pair,
            key=lambda pair: (max(
                left_by_pair[pair]["commit_sequence"], right_by_pair[pair]["commit_sequence"],
            ), pair),
        )
        for pair in ordered:
            a, b = left_by_pair[pair], right_by_pair[pair]
            left_prior = [row for row in left_epoch if row["commit_sequence"] < a["commit_sequence"]]
            right_prior = [row for row in right_epoch if row["commit_sequence"] < b["commit_sequence"]]
            difference = _execution_difference(a, b, left_prior, right_prior)
            if difference is not None:
                return difference
    return None


def compare_cases(left: Mapping[str, Any], right: Mapping[str, Any]) -> dict[str, Any]:
    """Align domains and diagnose execution only before the first endogenous divergence."""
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
                "left_proposed_pairs": left_epoch["proposed_pairs"],
                "right_proposed_pairs": right_epoch["proposed_pairs"],
                "left_failed_pairs": left_epoch["failed_pairs"],
                "right_failed_pairs": right_epoch["failed_pairs"],
                "left_unattempted_pairs": left_epoch["unattempted_pairs"],
                "right_unattempted_pairs": right_epoch["unattempted_pairs"],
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
                "left_proposed_pairs": left_epoch["proposed_pairs"],
                "right_proposed_pairs": right_epoch["proposed_pairs"],
                "left_failed_pairs": left_epoch["failed_pairs"],
                "right_failed_pairs": right_epoch["failed_pairs"],
                "left_unattempted_pairs": left_epoch["unattempted_pairs"],
                "right_unattempted_pairs": right_epoch["unattempted_pairs"],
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
    cutoff_epoch = (
        divergence["epoch_id"] if divergence is not None else
        domain_divergence["left_epoch_id"] if domain_divergence is not None else None
    )
    execution_divergence = _compare_execution(left_event, right_event, cutoff_epoch)
    if domain_divergence is not None and execution_divergence is not None:
        domain_divergence["preceding_execution_classification"] = (
            execution_divergence["classification"]
        )
        domain_divergence["preceding_execution_epoch_id"] = execution_divergence["epoch_id"]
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
        "same committed sets acquired an earlier execution path/timing divergence: "
        + execution_divergence["classification"]
        if domain_divergence is not None and execution_divergence is not None else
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
        "first_execution_divergence": execution_divergence,
        "first_execution_divergence_unavailable_reason": (
            None if execution_divergence is not None else
            "comparison stopped at the first committed-set/domain divergence before any earlier "
            "execution path or timing difference was observed"
        ),
        "execution_comparison_cutoff_epoch": cutoff_epoch,
        "comparison_after_endogenous_divergence": False,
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
                    "first_execution_divergence": None,
                    "first_execution_divergence_unavailable_reason": str(exc),
                    "comparison_after_endogenous_divergence": False,
                    "causal_outcome_claim": False,
                    "policy_ranking": None,
                }
            comparisons.append({"case_id": case_id, **comparison})
        observed = []
        single_carrier_observed = []
        for policy in POLICIES:
            for repeat in (0, 1):
                case = cases[(case_id, policy, repeat)]
                if case["row"]["status"] == "valid":
                    observed.append(case["event"]["competition"]["triggered"])
                    single_carrier_observed.append(
                        case["event"]["competition"]["single_carrier_scarcity_detected"]
                    )
        expected = definition["expected_competition"]
        passed = len(observed) == 6 and all(value == expected for value in observed)
        competition_gates.append({
            "case_id": case_id,
            "expected_triggered": expected,
            "observed_triggered_by_six_runs": observed,
            "observed_single_carrier_scarcity_by_six_runs": single_carrier_observed,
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
            "Equal committed sets are not execution-equivalent; comparison stops at the first endogenous path, timing, action, or domain divergence.",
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


def validate_d2_resource(label: str, binding: Mapping[str, Any]) -> None:
    """Bind authored resources to actual model classes and required BOM capabilities."""
    _require(label in D2_RESOURCES, f"Unbound D2 resource label {label!r}")
    _require(dict(binding) == D2_RESOURCES[label],
             f"D2 resource label {label!r} has no exact resource binding")
    classes = {vehicle.name: vehicle for vehicle in CLASSES}
    mix = binding["fleet_mix_override"]
    _require(set(mix) <= set(classes) and sum(mix.values()) == binding["fleet_size"],
             f"D2 resource {label} has an invalid actual fleet mix")
    required = {"bogie", "wheelset", "coupler", "brake_valve"}
    capable = set().union(*(classes[name].compatible for name, count in mix.items() if count))
    _require(required <= capable and binding["fleet_size"] > 0,
             f"D2 resource {label} lacks required physical capabilities")
    _require(set(binding["bay_capacities"]) == set(STAGE_KEYS)
             and all(type(value) is int and value > 0
                     for value in binding["bay_capacities"].values()),
             f"D2 resource {label} has invalid bay capacities")


def d2_bound_plan(mode: str = "full-grid") -> list[dict[str, Any]]:
    """Predeclare pilot (one scarce triple, exact repeats) or the unexecuted full grid."""
    _require(mode in {"pilot", "full-grid"}, f"Unknown bound D2 mode {mode!r}")
    tapes = development_tapes()
    validate_development_tape_set(tapes)
    selected = (
        [(D2_PILOT_RESOURCE_LABEL, tapes[D2_PILOT_TAPE_ID])]
        if mode == "pilot" else [
            (label, tapes[f"DEV-{workload}-{index}"])
            for label in D2_RESOURCES for workload in D2_WORKLOADS for index in range(1, 6)
        ]
    )
    tasks = []
    for label, tape in selected:
        validate_d2_resource(label, D2_RESOURCES[label])
        triple_id = f"{label}/{tape['tape_id']}"
        for policy in POLICIES:
            for repeat in ((0, 1) if mode == "pilot" else (0,)):
                tasks.append({
                    "schema_version": D2_BOUND_SCHEMA_VERSION,
                    "development_only": True,
                    "row_id": f"{triple_id}/{policy}/repeat-{repeat}",
                    "triple_id": triple_id,
                    "case_id": tape["tape_id"],
                    "tape_id": tape["tape_id"],
                    "workload": tape["workload"],
                    "resource_label": label,
                    "resource_binding": copy.deepcopy(D2_RESOURCES[label]),
                    "input_tape": copy.deepcopy(tape),
                    "policy": policy,
                    "repeat": repeat,
                    "scenario_id": WORKSHOP,
                    "arrival_window_s": D2_ARRIVAL_WINDOW_S,
                    "follow_up_horizon_s": D2_FOLLOW_UP_S,
                    "horizon_s": D2_OBSERVATION_HORIZON_S,
                    "shift_hours": 24,
                    "batching_contract": "single_part",
                    "process_topology_mode": "nested_blocks",
                    "production_queue": "FIFO",
                    "bay_guidance": False,
                    "timing_profile": D2_TIMING_PROFILE,
                    "status": "planned_not_executed",
                })
    _require(len(tasks) == (6 if mode == "pilot" else 90),
             "Bound D2 plan cardinality drifted")
    _require(len({row["row_id"] for row in tasks}) == len(tasks),
             "Bound D2 row identities are not unique")
    return tasks


def build_d2_bound_design() -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate the v2 90-row plan without generating physical evidence."""
    tasks = d2_bound_plan("full-grid")
    for tape_id in development_tapes():
        uses = [row for row in tasks if row["tape_id"] == tape_id]
        _require(len(uses) == 6 and {row["resource_label"] for row in uses} == set(D2_RESOURCES)
                 and {row["policy"] for row in uses} == set(POLICIES)
                 and all(row["input_tape"] == uses[0]["input_tape"] for row in uses),
                 f"{tape_id} is not matched across resources/policies")
    report = {
        "schema_version": D2_BOUND_SCHEMA_VERSION,
        "development_only": True,
        "suite": "d2",
        "tape_version": 2,
        "mode": "validate-only",
        "status": "validated_design_only",
        "evidence_valid": True,
        "validate_only": True,
        "actual_generation_executed": False,
        "actual_generation_deferred": True,
        "worker_count": 1,
        "planned_row_count": 90,
        "triple_count": 30,
        "tape_id_count": 15,
        "resource_labels": list(D2_RESOURCES),
        "workloads": list(D2_WORKLOADS),
        "tape_ids": list(development_tapes()),
        "pilot": {"resource_label": D2_PILOT_RESOURCE_LABEL, "tape_id": D2_PILOT_TAPE_ID,
                  "policies": list(POLICIES), "repeats": [0, 1]},
        "arrival_window_s": D2_ARRIVAL_WINDOW_S,
        "follow_up_horizon_s": D2_FOLLOW_UP_S,
        "observation_horizon_s": D2_OBSERVATION_HORIZON_S,
        "timing_profile": D2_TIMING_PROFILE,
        "timing_limit": "F1 development profiles are uncalibrated; T1 cannot vary entity durations in this driver",
        "effective_flags": {
            "r3_enabled": True, "r3_h4_energy_audit": True,
            "decision_latency_mode": "zero", "fault_injection_enabled": False,
            "physical_actuation_enabled": False,
            "disruption_meaning": "exogenous arrival interruption/catch-up only; never a vehicle/resource fault",
        },
        "planned_rows": tasks,
        "field_acceptance": False,
        "limitations": ["Validation executes no physical rows and makes no policy ranking or empirical claim."],
    }
    return report, {
        "schema_version": D2_BOUND_EVENT_SCHEMA_VERSION,
        "development_only": True, "suite": "d2", "tape_version": 2,
        "event_count": 0, "events": [],
        "event_evidence_unavailable_reason": "validate-only generated no actual events",
    }


def execute_d2_case(
    tape_id: str,
    resource_label: str,
    policy: str,
    *,
    repeat: int = 0,
    decision_trace_limit: int = D2_DECISION_TRACE_LIMIT,
    receipt_trace_limit: int = D2_RECEIPT_TRACE_LIMIT,
    decision_latency_mode: str = "zero",
    decision_latency_s: float = 0.0,
    uok_rh_config: UokRhConfig | None = None,
) -> dict[str, Any]:
    """Execute one frozen tape through the real driver with matched exogenous input."""
    validate_d2_resource(resource_label, D2_RESOURCES[resource_label])
    tape = get_development_tape(tape_id)
    validate_development_tape(tape)
    _require(policy in POLICIES, f"Unsupported development policy {policy!r}")
    authored = {
        "scenario_id": WORKSHOP,
        "input_tape": tape,
        "arrival_window_s": D2_ARRIVAL_WINDOW_S,
        "follow_up_horizon_s": D2_FOLLOW_UP_S,
        "config": {
            "batching_contract": "single_part",
            "process_topology_mode": "nested_blocks",
            "production_queue": "FIFO",
            "timing_profile": D2_TIMING_PROFILE,
            "shift_hours": 24,
            "enable_wms_strict": True,
            "enable_r3_charging": True,
            "bay_capacities": dict(D2_RESOURCES[resource_label]["bay_capacities"]),
            "fleet_size": D2_RESOURCES[resource_label]["fleet_size"],
            "fleet_mix_override": dict(D2_RESOURCES[resource_label]["fleet_mix_override"]),
            "horizon_s": D2_OBSERVATION_HORIZON_S,
            "seed": tape["stream_seed"],
        },
    }
    return execute_case(
        tape_id, policy, repeat=repeat,
        decision_trace_limit=decision_trace_limit, receipt_trace_limit=receipt_trace_limit,
        _authored=authored, _resource_label=resource_label,
        decision_latency_mode=decision_latency_mode,
        decision_latency_s=decision_latency_s,
        uok_rh_config=uok_rh_config,
    )


def execute_latency_case(
    tape_id: str,
    resource_label: str,
    policy: str,
    *,
    latency_mode: str,
    fixed_delay_s: float = 1.0,
    repeat: int = 0,
    decision_trace_limit: int = D2_DECISION_TRACE_LIMIT,
    receipt_trace_limit: int = D2_RECEIPT_TRACE_LIMIT,
) -> dict[str, Any]:
    """Reusable single-row latency API; callers choose the already bound input triple."""
    _require(latency_mode in {"zero", "fixed_s", "measured_wall"},
             f"Unsupported latency mode {latency_mode!r}")
    _finite(fixed_delay_s, "fixed decision delay")
    _require(fixed_delay_s >= 0, "fixed decision delay must be nonnegative")
    return execute_d2_case(
        tape_id, resource_label, policy, repeat=repeat,
        decision_trace_limit=decision_trace_limit, receipt_trace_limit=receipt_trace_limit,
        decision_latency_mode=latency_mode,
        decision_latency_s=fixed_delay_s if latency_mode == "fixed_s" else 0.0,
    )


def _invalid_d2_case(task: Mapping[str, Any], reason: str) -> dict[str, Any]:
    identity = {key: task[key] for key in (
        "case_id", "tape_id", "workload", "resource_label", "policy", "repeat", "row_id", "triple_id",
    )}
    row = {
        "schema_version": D2_BOUND_SCHEMA_VERSION, "development_only": True, **identity,
        "status": "invalid", "evidence_valid": False, "failure_reason": reason,
        "completion_status": "invalid", "open_reason": None,
        "decision_sha256": None, "outcome_sha256": None,
        "backlog": None, "backlog_unavailable_reason": reason,
        "raw_r3": None, "raw_r3_unavailable_reason": reason,
        "costs": None, "costs_unavailable_reason": reason,
        "effective_flags": {"physical_actuation_enabled": False,
                            "other_flags_unavailable_reason": reason},
        "field_acceptance": False,
    }
    return {"row": row, "event": {
        "schema_version": D2_BOUND_EVENT_SCHEMA_VERSION, "development_only": True, **identity,
        "status": "invalid", "failure_reason": reason,
        "event_evidence_unavailable_reason": reason,
    }}


def _execute_d2_task(task: Mapping[str, Any], decision_trace_limit: int, receipt_trace_limit: int) -> dict[str, Any]:
    return execute_d2_case(
        task["tape_id"], task["resource_label"], task["policy"], repeat=task["repeat"],
        decision_trace_limit=decision_trace_limit, receipt_trace_limit=receipt_trace_limit,
    )


def _d2_replay(first: Mapping[str, Any], second: Mapping[str, Any]) -> dict[str, Any]:
    try:
        return verify_replay(first, second)
    except (EvidenceError, KeyError, TypeError, ValueError) as exc:
        return {"matched": False, "decision_hash_match": False, "outcome_hash_match": False,
                "reason": f"replay evidence unavailable: {exc}"}


def run_d2_bound(
    mode: str = "pilot",
    *,
    decision_trace_limit: int = D2_DECISION_TRACE_LIMIT,
    receipt_trace_limit: int = D2_RECEIPT_TRACE_LIMIT,
    prior_cases: Sequence[Mapping[str, Any]] = (),
    on_case: Any = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run single-worker rows, retaining invalid/open outcomes and supporting resume callbacks."""
    tasks = d2_bound_plan(mode)
    expected = {task["row_id"]: task for task in tasks}
    resumed = {}
    for case in prior_cases:
        row_id = case["row"].get("row_id")
        _require(row_id in expected and row_id not in resumed, "Alien/duplicate resumed D2 row")
        if case["row"].get("status") == "valid":
            validate_case(case)
        else:
            _require(case["row"].get("status") == "invalid"
                     and case["row"].get("evidence_valid") is False
                     and bool(case["row"].get("failure_reason")),
                     f"Resumed row {row_id} has an invalid failure record")
        resumed[row_id] = copy.deepcopy(case)
    ordered = []
    for task in tasks:
        row_id = task["row_id"]
        if row_id in resumed:
            case = resumed[row_id]
        else:
            try:
                case = _execute_d2_task(task, decision_trace_limit, receipt_trace_limit)
            except (EvidenceError, ValueError, RuntimeError) as exc:
                case = _invalid_d2_case(task, str(exc))
            if on_case is not None:
                on_case(case)
        ordered.append(case)
    replay = []
    if mode == "pilot":
        by_id = {case["row"]["row_id"]: case for case in ordered}
        for policy in POLICIES:
            first = by_id[f"{D2_PILOT_RESOURCE_LABEL}/{D2_PILOT_TAPE_ID}/{policy}/repeat-0"]
            second = by_id[f"{D2_PILOT_RESOURCE_LABEL}/{D2_PILOT_TAPE_ID}/{policy}/repeat-1"]
            replay.append({"policy": policy, **_d2_replay(first, second)})
    comparisons = []
    triples = sorted({task["triple_id"] for task in tasks})
    by_triple_policy = {
        (case["row"].get("triple_id", case["row"]["resource_label"] + "/" + case["row"]["tape_id"]),
         case["row"]["policy"]): case
        for case in ordered if case["row"]["repeat"] == 0
    }
    for triple_id in triples:
        for left, right in combinations(POLICIES, 2):
            try:
                comparison = compare_cases(
                    by_triple_policy[triple_id, left], by_triple_policy[triple_id, right],
                )
            except (EvidenceError, KeyError, TypeError, ValueError) as exc:
                comparison = {"evidence_valid": False, "status": "invalid", "reason": str(exc),
                              "causal_outcome_claim": False, "policy_ranking": None}
            comparisons.append({"triple_id": triple_id, **comparison})
    valid_rows = [case["row"] for case in ordered if case["row"]["status"] == "valid"]
    invalid_count = len(ordered) - len(valid_rows)
    open_count = sum(row["completion_status"] == "open" for row in valid_rows)
    evidence_valid = bool(
        len(ordered) == len(tasks) and not invalid_count
        and all(row["matched"] for row in replay)
        and all(row["evidence_valid"] for row in comparisons)
    )
    wall_times = [row["elapsed"]["wall_elapsed_s"] for row in valid_rows]
    report = {
        "schema_version": D2_BOUND_SCHEMA_VERSION, "development_only": True,
        "suite": "d2", "tape_version": 2, "mode": mode,
        "status": "invalid" if not evidence_valid else "valid_open" if open_count else "valid",
        "evidence_valid": evidence_valid, "actual_generation_executed": True,
        "actual_generation_deferred": False, "worker_count": 1,
        "planned_row_count": len(tasks), "executed_row_count": len(ordered),
        "valid_row_count": len(valid_rows), "invalid_row_count": invalid_count,
        "closed_row_count": len(valid_rows) - open_count, "open_row_count": open_count,
        "repeat_count_per_case_policy": 2 if mode == "pilot" else 1,
        "rows": [case["row"] for case in ordered],
        "replay_checks": replay, "pairwise_comparisons": comparisons,
        "runtime_estimate_s": {
            "observed_row_wall_sum": sum(wall_times),
            "observed_row_wall_max": max(wall_times, default=0.0),
            "observed_row_wall_mean": sum(wall_times) / len(wall_times) if wall_times else None,
            "basis": "observed development wall time only; not a full-grid estimate or simulated latency",
        },
        "timing_profile": D2_TIMING_PROFILE,
        "arrival_window_s": D2_ARRIVAL_WINDOW_S,
        "follow_up_horizon_s": D2_FOLLOW_UP_S,
        "observation_horizon_s": D2_OBSERVATION_HORIZON_S,
        "surrogate_label": "ff7f459 kind-group last_kit transport-priority surrogate; no whole-wagon claim",
        "policy_ranking": None, "field_acceptance": False,
        "limitations": [
            "Development-only F1 profiles are uncalibrated and are not T1/T2 or industrial evidence.",
            "Disruption is only exogenous arrival interruption/catch-up; no delayed fault API or fault is claimed.",
            "Exact repeats check determinism, not independent replication; the five tapes per load are the independent inputs.",
            "Comparisons stop at the first matched-input/endogenous domain divergence; no causal ranking is produced.",
            "Open and invalid rows are retained and are not silently removed from denominators.",
        ],
    }
    return report, {
        "schema_version": D2_BOUND_EVENT_SCHEMA_VERSION, "development_only": True,
        "suite": "d2", "tape_version": 2, "mode": mode,
        "event_count": len(ordered), "cases": ordered,
        "separation": "each case contains its unique raw event and deterministic decision/outcome payloads",
    }


__all__ = (
    "DECISION_TRACE_LIMIT", "D2_RESOURCES", "D2_TAPES", "EvidenceError",
    "POLICIES", "RECEIPT_TRACE_LIMIT", "SMOKE_CASES", "build_d2_design",
    "compare_cases", "competition_from_pairs", "execute_case", "run_smoke12",
    "validate_case", "validate_d2_actual_row", "verify_replay",
    "D2_ARRIVAL_WINDOW_S", "D2_BOUND_EVENT_SCHEMA_VERSION", "D2_BOUND_SCHEMA_VERSION",
    "D2_DECISION_TRACE_LIMIT", "D2_FOLLOW_UP_S", "D2_OBSERVATION_HORIZON_S",
    "D2_PILOT_RESOURCE_LABEL", "D2_PILOT_TAPE_ID", "D2_RECEIPT_TRACE_LIMIT",
    "build_d2_bound_design", "d2_bound_plan", "execute_d2_case", "execute_latency_case", "run_d2_bound",
    "validate_d2_resource", "d2_scenario_identity", "d2_runtime_settings",
    "D2_SCENARIO_IDENTITY_SCHEMA", "D2_RUNTIME_SETTINGS_SCHEMA",
)
