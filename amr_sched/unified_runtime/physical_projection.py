"""Read-only, identity-preserving C0 projection of the physical nine-part driver.

The driver remains the sole production writer and ``RFMarsEngine`` the sole transport
writer.  This module observes inducted state at one tick; it never releases work,
assigns a job, advances a clock, or installs policy guidance.  Only the supported
``single_part`` + ``nested_blocks`` contract is accepted.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass, fields, is_dataclass
from math import isfinite
from types import MappingProxyType
from typing import Any, Literal

from amr_sched.algorithms.unified_shop_model import (
    DEFAULT_TURNAROUND_LIMIT_S,
    DEFAULT_UNLINKED_HOLD_S,
    CausalBayOp,
    CausalShopSnapshot,
    CausalTransportLeg,
    CausalWagon,
    WmsHoldAllocation,
    compute_hall_scarcity_prices,
)
from amr_sched.cvcr.commitment import TIER_UNCOMMITTED
from amr_sched.rf_mars.hetero_fleet import VehicleClass
from amr_sched.rf_mars.kitting_dag import TURNAROUND_TARGET_S

SCHEMA_VERSION = "c0-physical-projection-v1"
_NOMINAL_READY_REASON = "unreleased leg waits for unresolved physical predecessors"
_NOMINAL_JOB_REASON = "job ID does not exist before the driver releases the leg"
_FUTURE_OPERATION_REASON = "operation has not entered the driver's actual queue"
_MATERIAL_READY_REASON = "operation is blocked by an active material hold"


@dataclass(frozen=True, slots=True)
class PhysicalEligibleEdge:
    """A statically routable dispatch edge for an actually dispatchable idle agent."""

    job_id: int
    agent_id: int
    empty_s: float
    loaded_s: float
    dock_s: float


@dataclass(frozen=True, slots=True)
class PhysicalEmptyTransition:
    """Nominal direct empty transition between two pending jobs on one agent."""

    agent_id: int
    previous_job_id: int
    next_job_id: int
    empty_s: float


@dataclass(frozen=True, slots=True)
class PhysicalAgentProjection:
    agent_id: int
    vehicle_class: VehicleClass
    available_s: float
    dispatchable: bool
    unavailable_reason: str | None


@dataclass(frozen=True, slots=True)
class PhysicalMaterialHold:
    hold_key: str
    operation_key: str
    wagon_id: int
    stage: str
    sku: str
    quantity: int
    created_s: float


@dataclass(frozen=True, slots=True)
class PhysicalLegProjection:
    """One exact expected leg, either released transport or separate nominal recourse."""

    leg_key: str
    status: Literal["decision", "locked", "nominal"]
    job_id: int | None
    job_id_unavailable_reason: str | None
    wagon_id: int
    component: str
    phase: str
    origin: str
    destination: str
    part_ids: tuple[str, ...]
    parent_id: str
    payload_units: int
    released_s: float | None
    due_s: float
    ready_s: float | None
    ready_unavailable_reason: str | None
    locked: bool
    committed: bool
    commitment_tier: str
    assigned_agent: int | None
    remaining_delivery_s: float
    remaining_total_s: float
    nominal_duration_s: float
    predecessor_operation_keys: tuple[str, ...]
    predecessor_leg_keys: tuple[str, ...]
    remaining_sibling_leg_keys: tuple[str, ...]
    last_kit: bool
    eligible_edges: tuple[PhysicalEligibleEdge, ...] = ()


@dataclass(frozen=True, slots=True)
class PhysicalDeliveryProjection:
    leg_key: str
    job_id: int
    wagon_id: int
    part_ids: tuple[str, ...]
    parent_id: str
    delivered_s: float


@dataclass(frozen=True, slots=True)
class PhysicalOperationProjection:
    """Remaining actual or nominal production work for exact physical part serials."""

    op_key: str
    wagon_id: int
    stage: str
    part_ids: tuple[str, ...]
    parent_id: str
    facility: str
    remaining_work_s: float
    release_floor_s: float
    calendar_floor_finish_s: float
    ready_s: float | None
    ready_unavailable_reason: str | None
    compatible_bays: tuple[str, ...]
    predecessor_operation_keys: tuple[str, ...]
    predecessor_leg_keys: tuple[str, ...]
    remaining_sibling_leg_keys: tuple[str, ...]
    locked: bool
    locked_bay: str | None
    current_bay: str | None
    active: bool
    queued: bool
    is_future_recourse: bool
    last_kit: bool
    material_hold_keys: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PhysicalWagonProjection:
    wagon_id: int
    exogenous_release_s: float
    due_s: float
    terminal_operation_key: str


@dataclass(frozen=True, slots=True)
class PhysicalShopProjection:
    """Deeply immutable view; nominal downstream legs are not executable candidates."""

    now_s: float
    schema_version: str
    batching_contract: str
    process_topology_mode: str
    wagons: tuple[PhysicalWagonProjection, ...]
    operations: tuple[PhysicalOperationProjection, ...]
    transports: tuple[PhysicalLegProjection, ...]
    nominal_legs: tuple[PhysicalLegProjection, ...]
    deliveries: tuple[PhysicalDeliveryProjection, ...]
    material_holds: tuple[PhysicalMaterialHold, ...]
    agents: tuple[PhysicalAgentProjection, ...]
    empty_transitions: tuple[PhysicalEmptyTransition, ...]
    bay_capacities: Mapping[str, int]
    bay_frontier_s: Mapping[str, float]
    calendar_bookings: Mapping[str, tuple[tuple[float, float], ...]]
    limitations: tuple[str, ...]

    def to_causal_shop_snapshot(
        self, *, turnaround_limit_s: float = DEFAULT_TURNAROUND_LIMIT_S
    ) -> CausalShopSnapshot:
        """Convert this exact tick to the shared evaluator without policy wiring."""
        return physical_projection_to_causal_snapshot(
            self, turnaround_limit_s=turnaround_limit_s
        )

    def to_dict(self) -> dict[str, Any]:
        """Return detached finite JSON data, retaining explicit unavailable reasons."""
        _validate_projection(self)
        return json.loads(json.dumps(_json_value(self), sort_keys=True, allow_nan=False))


@dataclass(frozen=True, slots=True)
class _OperationSpec:
    stage: str
    part_ids: tuple[str, ...]
    parent_id: str
    predecessor_operation_keys: tuple[str, ...]
    predecessor_leg_keys: tuple[str, ...]


def _finite(value: Any, name: str, *, nonnegative: bool = True) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    result = float(value)
    if not isfinite(result) or (nonnegative and result < 0.0):
        raise ValueError(f"{name} must be finite and nonnegative")
    return result


def _json_value(value: Any) -> Any:
    if isinstance(value, VehicleClass):
        return value.name
    if is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: _json_value(getattr(value, field.name))
            for field in fields(value)
        }
    if isinstance(value, Mapping):
        return {str(key): _json_value(value[key]) for key in sorted(value, key=str)}
    if isinstance(value, (tuple, list, frozenset)):
        return [_json_value(item) for item in value]
    return value


def _mapping(values: Mapping[Any, Any]) -> MappingProxyType:
    return MappingProxyType(dict(values))


def _operation_key(wagon_id: int, stage: str, part_ids: tuple[str, ...]) -> str:
    marker = f"{stage}:{part_ids[0] if part_ids else wagon_id}"
    return f"W{wagon_id:05d}:{marker}"


def _leg_route(wagon: Any, leg: Any) -> tuple[str, str]:
    if leg.phase == "outbound":
        return wagon.facilities["disassembly"], wagon.facilities[leg.kind]
    if leg.phase == "nested_outbound":
        return wagon.facilities["bogie"], wagon.facilities["wheelset"]
    if leg.phase == "nested_return":
        return wagon.facilities["wheelset"], wagon.facilities["bogie"]
    if leg.phase == "return":
        return wagon.facilities[leg.kind], wagon.facilities["assembly"]
    raise ValueError(f"Unsupported physical leg phase {leg.phase!r}")


def _leg_predecessor_operation(wagon: Any, leg: Any) -> str:
    if leg.phase == "outbound":
        return _operation_key(wagon.spec.id, "disassembly", ())
    if leg.phase == "nested_outbound":
        return _operation_key(wagon.spec.id, "bogie_disassemble", (leg.parent_id,))
    if leg.phase == "nested_return":
        return _operation_key(wagon.spec.id, "wheelset", leg.part_ids)
    if leg.kind == "bogie":
        return _operation_key(wagon.spec.id, "bogie_reassemble", leg.part_ids)
    return _operation_key(wagon.spec.id, leg.kind, leg.part_ids)


def _operation_specs(wagon: Any) -> dict[str, _OperationSpec]:
    """Construct the static serial DAG from inducted BOM records only."""
    wid = wagon.spec.id
    specs: dict[str, _OperationSpec] = {}

    def add(
        stage: str,
        part_ids: tuple[str, ...],
        parent_id: str,
        pred_ops: tuple[str, ...] = (),
        pred_legs: tuple[str, ...] = (),
    ) -> str:
        key = _operation_key(wid, stage, part_ids)
        if key in specs:
            raise ValueError(f"Duplicate physical operation identity {key}")
        specs[key] = _OperationSpec(stage, part_ids, parent_id, pred_ops, pred_legs)
        return key

    disassembly = add("disassembly", (), f"W{wid:05d}")
    legs_by_part_phase = {
        (part_id, leg.phase): leg
        for leg in wagon.legs
        for part_id in leg.part_ids
    }
    if len(legs_by_part_phase) != 2 * len(wagon.parts):
        raise ValueError("single-part projection requires one leg per part and phase")

    for part in wagon.parts:
        part_ids = (part.instance_id,)
        if part.kind == "bogie":
            outbound = legs_by_part_phase[part.instance_id, "outbound"].leg_key
            teardown = add(
                "bogie_disassemble", part_ids, part.parent_id,
                (disassembly,), (outbound,),
            )
            core = add("bogie_core", part_ids, part.parent_id, (teardown,))
            children = tuple(
                child for child in wagon.parts if child.parent_id == part.instance_id
            )
            if len(children) != 2:
                raise ValueError("Each nested bogie must have exactly two wheelset children")
            child_returns = tuple(
                legs_by_part_phase[child.instance_id, "nested_return"].leg_key
                for child in children
            )
            add(
                "bogie_reassemble", part_ids, part.parent_id,
                (core,), child_returns,
            )
        else:
            phase = "nested_outbound" if part.kind == "wheelset" else "outbound"
            parent_op = disassembly
            if part.kind == "wheelset":
                parent_op = _operation_key(wid, "bogie_disassemble", (part.parent_id,))
            outbound = legs_by_part_phase[part.instance_id, phase].leg_key
            add(part.kind, part_ids, part.parent_id, (parent_op,), (outbound,))

    terminal_legs = tuple(
        legs_by_part_phase[
            part.instance_id,
            "nested_return" if part.kind == "wheelset" else "return",
        ].leg_key
        for part in wagon.parts
    )
    # All nine serials are explicit parents. Wheelset returns are also indirect
    # parents through bogie reassembly; retaining both edges prevents sibling loss.
    add("assembly", (), f"W{wid:05d}", (), terminal_legs)
    return specs


def _remaining_siblings(
    leg: Any, unresolved_by_group: Mapping[tuple[int, str, str], tuple[str, ...]]
) -> tuple[tuple[str, ...], bool]:
    group = (leg.wagon_id, leg.kind, leg.phase)
    unresolved = unresolved_by_group[group]
    return tuple(key for key in unresolved if key != leg.leg_key), len(unresolved) == 1


def _remaining_times(agent: Any) -> tuple[float, float]:
    steps = agent.steps or ()
    index = max(0, int(agent.index) + 1)
    if not steps or index >= len(steps):
        return 0.0, 0.0
    total = 0.0
    delivery: float | None = None
    for step in steps[index:]:
        seconds = _finite(step.seconds, "remaining route step")
        total += seconds
        if step.milestone == "delivered" and delivery is None:
            delivery = total
    return total if delivery is None else delivery, total


def _travel_s(engine: Any, vehicle: VehicleClass, source: str, target: str, state: str) -> float | None:
    if source == target:
        return 0.0
    value = engine.router.distance(vehicle, source, target, state=state)
    if value is None:
        return None
    return _finite(value, "router travel time")


@contextmanager
def _preserve_router_caches(engine: Any):
    """Routing is consulted for observation without changing observable engine state."""
    trees = engine.router.trees.copy()
    travel_times = engine.router.travel_times.copy()
    try:
        yield
    finally:
        engine.router.trees.clear()
        engine.router.trees.update(trees)
        engine.router.travel_times.clear()
        engine.router.travel_times.update(travel_times)


def _nominal_leg_duration(engine: Any, wagon: Any, leg: Any) -> float:
    origin, destination = _leg_route(wagon, leg)
    choices: list[tuple[float, str]] = []
    for vehicle in sorted({agent.vehicle for agent in engine.agents}, key=lambda row: row.name):
        if not vehicle.permits(leg.kind, leg.payload_units):
            continue
        loaded = _travel_s(engine, vehicle, origin, destination, "loaded")
        if loaded is None:
            continue
        # Epoch-level recourse only: no future AGV assignment or realized wait.
        duration = loaded + 2.0 * float(vehicle.dock_s) + 0.5 * loaded + 15.0
        choices.append((_finite(duration, "nominal leg duration"), vehicle.name))
    if not choices:
        raise ValueError(f"No capable nominal route for {leg.leg_key}")
    return min(choices)[0]


def _calendar_bookings(engine: Any, now: float) -> dict[str, tuple[tuple[float, float], ...]]:
    result: dict[str, tuple[tuple[float, float], ...]] = {}
    for resource, intervals in engine.calendar.bookings.items():
        live: list[tuple[float, float]] = []
        for interval in intervals:
            start = _finite(interval[0], "calendar booking start")
            end = _finite(interval[1], "calendar booking end")
            if end < start:
                raise ValueError("Calendar booking ends before it starts")
            if end > now:
                live.append((max(now, start), end))
        if live:
            result[str(resource)] = tuple(sorted(live))
    return result


def project_physical_shop(driver: Any) -> PhysicalShopProjection:
    """Observe one actual driver tick without scheduling, releasing, or mutating work."""
    config = driver.config
    if config.batching_contract != "single_part":
        raise ValueError("C0 physical projection supports only single_part")
    if config.process_topology_mode != "nested_blocks":
        raise ValueError("C0 physical projection supports only nested_blocks")
    engine = driver.engine
    now = _finite(engine.now, "engine.now")
    with _preserve_router_caches(engine):
        return _project_supported(driver, now)


def _project_supported(driver: Any, now: float) -> PhysicalShopProjection:
    engine = driver.engine
    jobs_by_id: dict[int, Any] = {}
    for job in engine.jobs:
        if job.id in jobs_by_id:
            raise ValueError(f"Duplicate engine job ID {job.id}")
        jobs_by_id[job.id] = job
    aux_job_ids = set(getattr(driver, "_asrs_jobs", {})) | set(
        getattr(driver, "_putaway_jobs", {})
    )
    if set(driver.job_legs) - set(jobs_by_id):
        raise ValueError("Every expected physical leg requires an engine job")
    if set(jobs_by_id) - set(driver.job_legs) - aux_job_ids:
        raise ValueError("Every physical engine job must be a BOM leg or driver-owned auxiliary job")
    if len(driver.released_keys) != len(driver.job_legs):
        raise ValueError("Released leg and job accounting differ")
    if {leg.leg_key for leg in driver.job_legs.values()} != set(driver.released_keys):
        raise ValueError("Released leg identities do not match job_legs")

    assigned: dict[int, Any] = {}
    agents: list[PhysicalAgentProjection] = []
    dispatchable = {agent.id for agent in engine._dispatchable_idle()}
    for agent in sorted(engine.agents, key=lambda row: row.id):
        remaining_total = 0.0
        if agent.job is not None:
            job = agent.job
            if (job.id not in driver.job_legs and job.id not in aux_job_ids) or job.id in assigned:
                raise ValueError(f"Invalid or duplicate locked job {job.id}")
            # A delivered job can remain attached for the engine-owned return-home tail.
            # Its loaded leg is delivered, while agent availability still includes that tail.
            if job.id in driver.job_legs:
                assigned[job.id] = agent
            _, remaining_total = _remaining_times(agent)
        reason = None
        if agent.job is not None:
            reason = "agent owns a locked transport or post-delivery return"
        elif agent.id not in engine.idle:
            reason = "agent is not idle"
        elif agent.id in engine._fleet_unavailable:
            reason = "fleet unavailable, including battery or charger holds"
        elif agent.id in engine._joint_guidance.paused_carriers:
            reason = "joint guidance paused the carrier"
        agents.append(
            PhysicalAgentProjection(
                agent.id, agent.vehicle, now + remaining_total,
                agent.id in dispatchable, reason,
            )
        )

    actual: list[PhysicalLegProjection] = []
    nominal: list[PhysicalLegProjection] = []
    deliveries: list[PhysicalDeliveryProjection] = []
    operation_rows: list[PhysicalOperationProjection] = []
    wagon_rows: list[PhysicalWagonProjection] = []
    bay_frontier: dict[str, float] = {}
    active_slot_by_token: dict[str, str] = {}
    compatible_by_stage: dict[str, tuple[str, ...]] = {}
    calendar = driver.calendar
    calendar_open = _finite(calendar.next_open(now), "next production opening")

    for stage, capacity in sorted(driver.capacities.items()):
        if type(capacity) is not int or capacity < 1:
            raise ValueError(f"Invalid capacity for {stage}")
        units = tuple(f"bay:{stage}:shared#s{index}" for index in range(capacity))
        compatible_by_stage[stage] = units
        active_tokens = sorted(driver.active.get(stage, {}))
        if len(active_tokens) > capacity:
            raise ValueError(f"Active {stage} operations exceed capacity")
        active_units: dict[str, str] = {}
        used_slots: set[int] = set()
        for token in active_tokens:
            slot = driver.operations[token].bay_slot
            if type(slot) is not int or not 0 <= slot < capacity or slot in used_slots:
                raise ValueError(f"Active operation {token} has an invalid stable bay-slot lease")
            used_slots.add(slot)
            active_units[token] = units[slot]
        for token, unit in active_units.items():
            active_slot_by_token[token] = unit
        for index, unit in enumerate(units):
            bay_frontier[unit] = now if index in used_slots else calendar_open

    wms = driver.wms.snapshot()
    active_holds = {
        key: row for key, row in (wms.stockout_holds or {}).items()
        if row.get("released_s") is None
    }
    hold_rows: list[PhysicalMaterialHold] = []
    holds_by_operation: dict[str, list[PhysicalMaterialHold]] = {}
    operation_by_token = dict(driver.operations)
    for key, row in sorted(active_holds.items()):
        token = next(
            (
                candidate for candidate in operation_by_token
                if key.startswith(f"9part:{candidate}:")
            ),
            None,
        )
        if token is None:
            raise ValueError(f"Material hold {key} has no physical operation")
        operation = operation_by_token[token]
        quantity = row["qty"]
        if type(quantity) is not int or quantity < 1:
            raise ValueError(f"Invalid material hold quantity for {key}")
        hold = PhysicalMaterialHold(
            key, token, operation.wagon_id, operation.stage, str(row["sku"]), quantity,
            _finite(row["created_s"], "material hold creation"),
        )
        hold_rows.append(hold)
        holds_by_operation.setdefault(token, []).append(hold)

    # Validate actual operation ownership before constructing any detached rows.
    for token, operation in operation_by_token.items():
        active = token in driver.active.get(operation.stage, {})
        queued = token in driver.queues.get(operation.stage, ())
        if active and queued:
            raise ValueError(f"Operation {token} is both active and queued")
        if operation.finished_s is None:
            if not active and not queued:
                raise ValueError(f"Unfinished operation {token} has no actual state")
            # The unfinished record is in exactly one driver-owned actual state.
        elif active or queued:
            raise ValueError(f"Finished operation {token} remains active or queued")
    for stage, tokens in driver.active.items():
        for token in tokens:
            if token not in operation_by_token:
                raise ValueError(f"Unknown active operation {token}")
    for stage, queue in driver.queues.items():
        if len(queue) != len(set(queue)):
            raise ValueError(f"Duplicate queued operation in {stage}")
        for token in queue:
            if token not in operation_by_token:
                raise ValueError(f"Unknown queued operation {token}")

    for wid in sorted(driver.wagons):
        wagon = driver.wagons[wid]
        if wagon.record["completed_s"] is not None:
            continue
        _finite(wagon.spec.release_s, "wagon release")
        if wagon.spec.release_s > now:
            raise ValueError("Uninducted future wagon leaked into physical projection")
        specs = _operation_specs(wagon)
        leg_by_key = {leg.leg_key: leg for leg in wagon.legs}
        if len(leg_by_key) != len(wagon.legs):
            raise ValueError(f"Duplicate expected leg identity on wagon {wid}")
        delivered_keys = {
            leg.leg_key for job_id, leg in driver.job_legs.items()
            if leg.wagon_id == wid and (
                job_id in driver.observed_deliveries
                or jobs_by_id[job_id].delivered_s is not None
            )
        }
        unresolved_by_group: dict[tuple[int, str, str], tuple[str, ...]] = {}
        for leg in wagon.legs:
            group = (leg.wagon_id, leg.kind, leg.phase)
            unresolved_by_group.setdefault(group, ())
            if leg.leg_key not in delivered_keys:
                unresolved_by_group[group] = (*unresolved_by_group[group], leg.leg_key)

        for key, spec in specs.items():
            actual_operation = operation_by_token.get(key)
            is_future = actual_operation is None
            if actual_operation is not None and actual_operation.finished_s is not None:
                continue
            if actual_operation is not None and actual_operation.stage != spec.stage:
                raise ValueError(f"Operation stage mismatch for {key}")
            stage = spec.stage
            facility = wagon.facilities[driver._physical_stage(stage)]
            holds = tuple(holds_by_operation.get(key, ()))
            active = key in driver.active.get(stage, {})
            queued = key in driver.queues.get(stage, ())
            if is_future:
                work = _finite(driver._duration(wagon, stage), "nominal operation work")
                release_floor = calendar_open
                finish = _finite(calendar.add_work(release_floor, work), "nominal operation finish")
                ready = None
                ready_reason = _FUTURE_OPERATION_REASON
            elif active:
                finish = _finite(driver.active.get(stage, {})[key], "active operation finish")
                if finish < now:
                    raise ValueError(f"Active operation {key} finishes before now")
                work = _finite(calendar.overlap(now, finish), "remaining open operation work")
                release_floor = now
                ready = now
                ready_reason = None
            else:
                if not queued:
                    raise ValueError(f"Unfinished operation {key} is not queued")
                work = _finite(actual_operation.duration_s, "queued operation work")
                release_floor = calendar_open
                if holds:
                    release_floor = max(release_floor, now + DEFAULT_UNLINKED_HOLD_S)
                finish = _finite(calendar.add_work(release_floor, work), "queued operation finish")
                ready = None if holds else release_floor
                ready_reason = _MATERIAL_READY_REASON if holds else None
            remaining = tuple(
                leg_key for leg_key in spec.predecessor_leg_keys
                if leg_key not in delivered_keys
            )
            locked_bay = active_slot_by_token.get(key) if active else None
            operation_rows.append(
                PhysicalOperationProjection(
                    key, wid, stage, spec.part_ids, spec.parent_id, facility,
                    work, release_floor, finish, ready, ready_reason,
                    compatible_by_stage[stage], spec.predecessor_operation_keys,
                    spec.predecessor_leg_keys, remaining, active, locked_bay,
                    locked_bay, active, queued, is_future, len(remaining) == 1,
                    tuple(hold.hold_key for hold in holds),
                )
            )

        terminal = _operation_key(wid, "assembly", ())
        if terminal not in {row.op_key for row in operation_rows if row.wagon_id == wid}:
            raise ValueError(f"Unfinished wagon {wid} has no remaining assembly")
        wagon_rows.append(
            PhysicalWagonProjection(
                wid, float(wagon.spec.release_s),
                float(wagon.spec.release_s + TURNAROUND_TARGET_S), terminal,
            )
        )

        for leg in sorted(wagon.legs, key=lambda row: row.leg_key):
            siblings, last_kit = _remaining_siblings(leg, unresolved_by_group)
            predecessor_op = _leg_predecessor_operation(wagon, leg)
            origin, destination = _leg_route(wagon, leg)
            nominal_duration = (
                _nominal_leg_duration(engine, wagon, leg)
                if leg.leg_key not in driver.released_keys else 0.0
            )
            if leg.leg_key not in driver.released_keys:
                nominal.append(
                    PhysicalLegProjection(
                        leg.leg_key, "nominal", None, _NOMINAL_JOB_REASON,
                        wid, leg.kind, leg.phase, origin, destination, leg.part_ids,
                        leg.parent_id, leg.payload_units, None, wagon_rows[-1].due_s,
                        None, _NOMINAL_READY_REASON, False, False, TIER_UNCOMMITTED,
                        None, 0.0, 0.0, nominal_duration, (predecessor_op,), (),
                        siblings, last_kit,
                    )
                )
                continue
            job_id = next(
                job_id for job_id, candidate in driver.job_legs.items()
                if candidate.leg_key == leg.leg_key
            )
            job = jobs_by_id[job_id]
            if job.leg_key != leg.leg_key or job.component != leg.kind or job.phase != leg.phase:
                raise ValueError(f"Engine job identity mismatch for {leg.leg_key}")
            if job.payload != leg.payload_units:
                raise ValueError(f"Engine payload mismatch for {leg.leg_key}")
            released = _finite(job.released_s, "job release")
            if released > now:
                raise ValueError(f"Future job {job_id} leaked into projection")
            if job_id in driver.observed_deliveries or job.delivered_s is not None:
                if job_id in engine.pending:
                    raise ValueError(f"Delivered job {job_id} remains pending")
                if job.delivered_s is None:
                    raise ValueError(f"Observed delivery {job_id} lacks an engine timestamp")
                delivered = _finite(job.delivered_s, "job delivery")
                if delivered > now or delivered < released:
                    raise ValueError(f"Invalid delivery time for job {job_id}")
                deliveries.append(
                    PhysicalDeliveryProjection(
                        leg.leg_key, job_id, wid, leg.part_ids, leg.parent_id, delivered,
                    )
                )
                continue
            agent = assigned.get(job_id)
            if (job_id in engine.pending) == (agent is not None):
                raise ValueError(f"Released job {job_id} is not exactly pending or locked")
            tier = engine.commitment_guard.job_tier(engine, job, agent)
            remaining_delivery, remaining_total = _remaining_times(agent) if agent else (0.0, 0.0)
            edges: list[PhysicalEligibleEdge] = []
            if agent is None:
                for candidate in sorted(engine.agents, key=lambda row: row.id):
                    if candidate.id not in dispatchable:
                        continue
                    # The original engine cost check uses actual payload and every tour leg.
                    if engine._cost(candidate, job, {}) is None:
                        continue
                    empty = _travel_s(engine, candidate.vehicle, candidate.home, job.origin, "empty")
                    loaded = _travel_s(engine, candidate.vehicle, job.origin, job.destination, "loaded")
                    if empty is None or loaded is None:
                        continue
                    edges.append(
                        PhysicalEligibleEdge(
                            job_id, candidate.id, empty, loaded,
                            _finite(candidate.vehicle.dock_s, "dock duration"),
                        )
                    )
            actual.append(
                PhysicalLegProjection(
                    leg.leg_key, "locked" if agent else "decision", job_id, None,
                    wid, leg.kind, leg.phase, origin, destination, leg.part_ids,
                    leg.parent_id, leg.payload_units, released, float(job.due_s), now, None,
                    agent is not None, tier != TIER_UNCOMMITTED, tier,
                    agent.id if agent else None, remaining_delivery, remaining_total,
                    nominal_duration, (predecessor_op,), (), siblings, last_kit, tuple(edges),
                )
            )

    # A released leg must occur in exactly one actual/delivery partition and no nominal partition.
    actual_keys = {leg.leg_key for leg in actual}
    delivery_keys = {row.leg_key for row in deliveries}
    nominal_keys = {leg.leg_key for leg in nominal}
    if actual_keys & delivery_keys or actual_keys & nominal_keys or delivery_keys & nominal_keys:
        raise ValueError("Physical leg status partitions overlap")
    for wagon in driver.wagons.values():
        expected = {leg.leg_key for leg in wagon.legs}
        observed = actual_keys | delivery_keys | nominal_keys
        if wagon.record["completed_s"] is None and not expected <= observed:
            raise ValueError(f"Silent dropped expected leg on wagon {wagon.spec.id}")

    transitions: list[PhysicalEmptyTransition] = []
    decisions = [leg for leg in actual if leg.status == "decision"]
    edge_by_job_agent = {
        (edge.job_id, edge.agent_id): edge for leg in decisions for edge in leg.eligible_edges
    }
    for previous in decisions:
        for following in decisions:
            if previous.job_id == following.job_id:
                continue
            common = {
                edge.agent_id for edge in previous.eligible_edges
            } & {edge.agent_id for edge in following.eligible_edges}
            for agent_id in sorted(common):
                agent = engine.agents[agent_id]
                empty = _travel_s(
                    engine, agent.vehicle, previous.destination, following.origin, "empty"
                )
                if empty is not None:
                    transitions.append(
                        PhysicalEmptyTransition(agent_id, previous.job_id, following.job_id, empty)
                    )
    if len(edge_by_job_agent) != sum(len(leg.eligible_edges) for leg in decisions):
        raise ValueError("Duplicate eligible physical edge")

    limitations = (
        "Nominal legs are recourse estimates, not releases, assignments, or realized outcomes.",
        "Causal conversion uses ready-anchored elapsed durations; delayed-start shift placement remains approximate.",
        "Eligible edges prove static payload/route compatibility only, not calendar-conflict-free execution.",
        f"Unlinked active material holds use the existing {DEFAULT_UNLINKED_HOLD_S:g}s nominal recourse floor.",
    )
    return PhysicalShopProjection(
        now, SCHEMA_VERSION, config_label(driver), "nested_blocks",
        tuple(wagon_rows), tuple(sorted(operation_rows, key=lambda row: row.op_key)),
        tuple(sorted(actual, key=lambda row: (row.job_id, row.leg_key))),
        tuple(sorted(nominal, key=lambda row: row.leg_key)),
        tuple(sorted(deliveries, key=lambda row: (row.job_id, row.leg_key))),
        tuple(hold_rows), tuple(agents), tuple(sorted(
            transitions, key=lambda row: (row.agent_id, row.previous_job_id, row.next_job_id)
        )),
        _mapping(dict(sorted(driver.capacities.items()))),
        _mapping(dict(sorted(bay_frontier.items()))),
        _mapping(_calendar_bookings(engine, now)), limitations,
    )


def config_label(driver: Any) -> str:
    """Return the validated contract label without retaining the driver."""
    return str(driver.config.batching_contract)


def _validate_projection(view: PhysicalShopProjection) -> None:
    if not isinstance(view, PhysicalShopProjection):
        raise TypeError("view must be a PhysicalShopProjection")
    _finite(view.now_s, "projection now")
    if view.schema_version != SCHEMA_VERSION:
        raise ValueError("Unsupported physical projection schema")
    if view.batching_contract != "single_part" or view.process_topology_mode != "nested_blocks":
        raise ValueError("C0 conversion supports only single_part nested_blocks")
    for field_name in ("bay_frontier_s",):
        for key, value in getattr(view, field_name).items():
            _finite(value, f"{field_name}[{key}]")
    for resource, intervals in view.calendar_bookings.items():
        for start, end in intervals:
            _finite(start, f"booking {resource} start")
            _finite(end, f"booking {resource} end")
            if end < start:
                raise ValueError("Projection booking ends before it starts")
    agent_ids = [row.agent_id for row in view.agents]
    if any(type(agent_id) is not int or agent_id < 0 for agent_id in agent_ids):
        raise ValueError("Physical agent requires a nonnegative integer ID")
    if len(agent_ids) != len(set(agent_ids)):
        raise ValueError("Duplicate projected physical agent")
    agents_by_id = {row.agent_id: row for row in view.agents}
    for agent in view.agents:
        _finite(agent.available_s, "agent availability")
        if agent.available_s < view.now_s:
            raise ValueError("Projected agent availability precedes the current tick")
        if agent.dispatchable and agent.unavailable_reason is not None:
            raise ValueError("Dispatchable agent has an unavailable reason")
    for stage, capacity in view.bay_capacities.items():
        if type(capacity) is not int or capacity < 1:
            raise ValueError(f"Invalid projected capacity for {stage}")
    operation_keys = [row.op_key for row in view.operations]
    if len(operation_keys) != len(set(operation_keys)):
        raise ValueError("Duplicate projected operation key")
    actual_ids = [row.job_id for row in view.transports]
    if any(type(job_id) is not int or job_id < 0 for job_id in actual_ids):
        raise ValueError("Released transport requires a nonnegative integer job ID")
    if len(actual_ids) != len(set(actual_ids)):
        raise ValueError("Duplicate released transport job ID")
    all_leg_keys = [
        *(row.leg_key for row in view.transports),
        *(row.leg_key for row in view.nominal_legs),
        *(row.leg_key for row in view.deliveries),
    ]
    if len(all_leg_keys) != len(set(all_leg_keys)):
        raise ValueError("Physical leg status partitions overlap")
    for leg in (*view.transports, *view.nominal_legs):
        if not leg.part_ids or not leg.leg_key:
            raise ValueError("Physical leg requires an identity and at least one part")
        _finite(leg.due_s, "leg due", nonnegative=False)
        _finite(leg.nominal_duration_s, "leg nominal duration")
        if leg.status == "nominal":
            if leg.job_id is not None or not leg.job_id_unavailable_reason:
                raise ValueError("Nominal leg must explain its unavailable job ID")
            if leg.ready_s is not None or not leg.ready_unavailable_reason:
                raise ValueError("Nominal leg must explain its unavailable ready time")
            if leg.eligible_edges:
                raise ValueError("Nominal leg cannot have executable edges")
        else:
            if leg.ready_s is None or leg.job_id_unavailable_reason is not None:
                raise ValueError("Released leg has inconsistent identity or readiness")
            _finite(leg.ready_s, "released leg ready")
            _finite(leg.released_s, "released leg timestamp")
            _finite(leg.remaining_delivery_s, "remaining delivery")
            _finite(leg.remaining_total_s, "remaining total")
        seen_agents = set()
        for edge in leg.eligible_edges:
            if leg.status != "decision" or edge.job_id != leg.job_id:
                raise ValueError("Eligible edge does not belong to a decision leg")
            agent = agents_by_id.get(edge.agent_id)
            if agent is None or not agent.dispatchable:
                raise ValueError("Eligible edge references an unavailable physical vehicle")
            if edge.agent_id in seen_agents:
                raise ValueError("Duplicate eligible vehicle on a physical leg")
            seen_agents.add(edge.agent_id)
            for value in (edge.empty_s, edge.loaded_s, edge.dock_s):
                _finite(value, "eligible edge duration")
    occupied_bays = set()
    for operation in view.operations:
        for value in (
            operation.remaining_work_s, operation.release_floor_s,
            operation.calendar_floor_finish_s,
        ):
            _finite(value, "operation timing")
        if operation.stage not in view.bay_capacities:
            raise ValueError(f"Unknown projected operation stage {operation.stage}")
        if operation.active:
            if (
                not operation.locked or operation.locked_bay is None
                or operation.current_bay != operation.locked_bay
                or operation.locked_bay not in operation.compatible_bays
                or (operation.stage, operation.locked_bay) in occupied_bays
            ):
                raise ValueError(f"Invalid or duplicate active bay lease for {operation.op_key}")
            occupied_bays.add((operation.stage, operation.locked_bay))
        elif operation.locked_bay is not None or operation.current_bay is not None:
            raise ValueError(f"Inactive operation {operation.op_key} retains a bay lease")
        if operation.calendar_floor_finish_s < operation.release_floor_s:
            raise ValueError("Operation calendar finish precedes its release floor")
        if operation.ready_s is None and not operation.ready_unavailable_reason:
            raise ValueError("Unavailable operation readiness requires a reason")


def physical_projection_to_causal_snapshot(
    view: PhysicalShopProjection, *, turnaround_limit_s: float = DEFAULT_TURNAROUND_LIMIT_S
) -> CausalShopSnapshot:
    """Convert C0 identities to explicit serial dependencies for ``UnifiedShopModel``."""
    _validate_projection(view)
    turnaround = _finite(turnaround_limit_s, "turnaround limit")
    if turnaround <= 0.0:
        raise ValueError("turnaround limit must be positive")
    actual_by_leg = {leg.leg_key: leg for leg in view.transports}
    nominal_by_leg = {leg.leg_key: leg for leg in view.nominal_legs}

    def nominal_key(leg_key: str) -> str:
        return f"nominal:{leg_key}"

    def split_leg_dependencies(leg_keys: tuple[str, ...]) -> tuple[tuple[str, ...], tuple[int, ...]]:
        nominal_nodes: list[str] = []
        job_ids: list[int] = []
        for leg_key in leg_keys:
            if leg_key in nominal_by_leg:
                nominal_nodes.append(nominal_key(leg_key))
            elif leg_key in actual_by_leg:
                job_id = actual_by_leg[leg_key].job_id
                if job_id is None:
                    raise ValueError(f"Released leg {leg_key} lacks a job ID")
                job_ids.append(job_id)
            # Recorded deliveries are complete and need no evaluator node.
        return tuple(nominal_nodes), tuple(job_ids)

    ops_by_key = {operation.op_key: operation for operation in view.operations}
    nominal_duration_by_kind_phase: dict[tuple[str, str], float] = {}
    for nom in view.nominal_legs:
        key = (nom.component, nom.phase)
        current = nominal_duration_by_kind_phase.get(key)
        if current is None or nom.nominal_duration_s < current:
            nominal_duration_by_kind_phase[key] = float(nom.nominal_duration_s)
    actual_finish_s: dict[str, float] = {}
    for leg in view.transports:
        if leg.status == "locked":
            actual_finish_s[leg.leg_key] = float(view.now_s) + float(leg.remaining_delivery_s)
        else:
            fallback_duration = nominal_duration_by_kind_phase.get(
                (leg.component, leg.phase),
                float(leg.nominal_duration_s) if float(leg.nominal_duration_s) > 0.0
                else float(leg.remaining_delivery_s),
            )
            min_delivery = min(
                (float(edge.empty_s) + float(edge.loaded_s) + float(edge.dock_s)
                 for edge in leg.eligible_edges),
                default=fallback_duration,
            )
            actual_finish_s[leg.leg_key] = max(float(view.now_s), float(leg.released_s)) + min_delivery

    finish_memo: dict[str, float] = {}
    nominal_release_s: dict[str, float] = {}
    visiting: set[str] = set()

    def _earliest_finish(node_kind: str, key: str) -> float:
        memo_key = f"{node_kind}:{key}"
        cached = finish_memo.get(memo_key)
        if cached is not None:
            return cached
        if memo_key in visiting:
            raise ValueError(f"Cycle in projected physical DAG at {memo_key}")
        visiting.add(memo_key)
        try:
            if node_kind == "op":
                operation = ops_by_key.get(key)
                if operation is None:
                    result = float(view.now_s)
                elif operation.active or operation.locked:
                    result = max(float(view.now_s), float(operation.calendar_floor_finish_s))
                else:
                    pred_finish = float(operation.release_floor_s)
                    for pred_op in operation.predecessor_operation_keys:
                        pred_finish = max(pred_finish, _earliest_finish("op", pred_op))
                    for pred_leg in operation.predecessor_leg_keys:
                        pred_finish = max(pred_finish, _earliest_finish("leg", pred_leg))
                    duration = max(0.0, float(operation.calendar_floor_finish_s) - float(operation.release_floor_s))
                    result = pred_finish + duration
            else:
                if key in actual_finish_s:
                    result = actual_finish_s[key]
                elif key in nominal_by_leg:
                    nom = nominal_by_leg[key]
                    rel = float(view.now_s)
                    for pred_op in nom.predecessor_operation_keys:
                        rel = max(rel, _earliest_finish("op", pred_op))
                    for pred_leg in nom.predecessor_leg_keys:
                        rel = max(rel, _earliest_finish("leg", pred_leg))
                    nominal_release_s[key] = rel
                    result = rel + float(nom.nominal_duration_s)
                else:
                    # Completed delivery already recorded before now.
                    result = float(view.now_s)
        finally:
            visiting.remove(memo_key)
        finish_memo[memo_key] = result
        return result

    for leg in view.nominal_legs:
        _earliest_finish("leg", leg.leg_key)

    bay_ops: list[CausalBayOp] = []
    for leg in view.nominal_legs:
        nominal_nodes, job_ids = split_leg_dependencies(leg.predecessor_leg_keys)
        bay_ops.append(
            CausalBayOp(
                nominal_key(leg.leg_key), leg.wagon_id,
                f"{leg.component}:{leg.phase}", leg.nominal_duration_s,
                (f"recourse:{nominal_key(leg.leg_key)}",),
                (*leg.predecessor_operation_keys, *nominal_nodes),
                release_s=nominal_release_s.get(leg.leg_key, view.now_s),
                is_future_recourse=True,
                transport_dependencies=job_ids,
            )
        )
    for operation in view.operations:
        nominal_nodes, job_ids = split_leg_dependencies(operation.predecessor_leg_keys)
        compatible = operation.compatible_bays
        if operation.is_future_recourse:
            compatible = (f"recourse:{operation.op_key}",)
        bay_ops.append(
            CausalBayOp(
                operation.op_key, operation.wagon_id, operation.stage,
                operation.calendar_floor_finish_s - operation.release_floor_s,
                compatible,
                (*operation.predecessor_operation_keys, *nominal_nodes),
                release_s=operation.release_floor_s, locked=operation.locked,
                locked_bay=operation.locked_bay, current_bay=operation.current_bay,
                is_future_recourse=operation.is_future_recourse,
                transport_dependencies=job_ids,
            )
        )

    def causal_leg(leg: PhysicalLegProjection) -> CausalTransportLeg:
        empty = {edge.agent_id: edge.empty_s for edge in leg.eligible_edges}
        loaded = {edge.agent_id: edge.loaded_s for edge in leg.eligible_edges}
        dock = {edge.agent_id: edge.dock_s for edge in leg.eligible_edges}
        return CausalTransportLeg(
            job_id=leg.job_id,
            wagon_id=leg.wagon_id,
            component=leg.component,
            phase=leg.phase,
            origin=leg.origin,
            destination=leg.destination,
            released_s=leg.released_s,
            due_s=leg.due_s,
            locked=leg.locked,
            assigned_agent=leg.assigned_agent,
            remaining_delivery_s=leg.remaining_delivery_s,
            remaining_total_s=leg.remaining_total_s,
            eligible_agents=tuple(edge.agent_id for edge in leg.eligible_edges),
            empty_time_by_agent=_mapping(empty),
            loaded_time_by_agent=_mapping(loaded),
            dock_time_by_agent=_mapping(dock),
            route_intervals_by_agent=MappingProxyType({}),
            quantity=len(leg.part_ids),
            commitment_tier=leg.commitment_tier,
        )

    locked = tuple(causal_leg(leg) for leg in view.transports if leg.status == "locked")
    decision = tuple(causal_leg(leg) for leg in view.transports if leg.status == "decision")
    agent_classes = {agent.agent_id: agent.vehicle_class for agent in view.agents}
    agent_available = {agent.agent_id: agent.available_s for agent in view.agents}
    inter_job = {
        (row.agent_id, row.previous_job_id, row.next_job_id): row.empty_s
        for row in view.empty_transitions
    }
    future_recourse: dict[tuple[str, str], float] = {}
    for leg in view.nominal_legs:
        key = (leg.component, leg.phase)
        current = future_recourse.get(key)
        if current is None or leg.nominal_duration_s < current:
            future_recourse[key] = leg.nominal_duration_s
    hall_prices, _ = compute_hall_scarcity_prices(
        view.now_s, decision, agent_classes, agent_available,
    )
    holds = tuple(
        WmsHoldAllocation(
            hold.wagon_id, hold.stage, hold.sku, None, DEFAULT_UNLINKED_HOLD_S,
        )
        for hold in view.material_holds
    )
    busy = {
        resource: max(end for _, end in intervals)
        for resource, intervals in view.calendar_bookings.items()
    }
    snapshot = CausalShopSnapshot(
        now_s=view.now_s,
        wagons=tuple(
            CausalWagon(
                wagon.wagon_id, wagon.exogenous_release_s, wagon.due_s,
                turnaround_limit_s=turnaround,
                terminal_predecessors=(wagon.terminal_operation_key,),
            )
            for wagon in view.wagons
        ),
        bay_ops=tuple(bay_ops),
        bay_frontier_s=_mapping(view.bay_frontier_s),
        locked_transports=locked,
        decision_transports=decision,
        agent_available_s=_mapping(agent_available),
        agent_classes=_mapping(agent_classes),
        inter_job_empty_s=_mapping(inter_job),
        future_recourse_s=_mapping(future_recourse),
        wms_allocations=holds,
        hall_prices=_mapping(hall_prices),
        process_topology_mode="nested_blocks",
        calendar_busy_until=_mapping(busy),
        calendar_bookings=_mapping(view.calendar_bookings),
    )
    return snapshot


__all__ = (
    "SCHEMA_VERSION",
    "PhysicalAgentProjection",
    "PhysicalDeliveryProjection",
    "PhysicalEligibleEdge",
    "PhysicalEmptyTransition",
    "PhysicalLegProjection",
    "PhysicalMaterialHold",
    "PhysicalOperationProjection",
    "PhysicalShopProjection",
    "PhysicalWagonProjection",
    "physical_projection_to_causal_snapshot",
    "project_physical_shop",
)
