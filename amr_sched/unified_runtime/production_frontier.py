"""Immutable, read-only proposals for the opt-in physical production queue frontier.

Only existing real queue tokens are permuted.  Facilities, transport, active work,
material reservations, and future recourse operations are deliberately not decisions.
The physical driver remains the sole writer and performs the final guarded start.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from math import isfinite
from types import MappingProxyType
from typing import Any, Literal

SCHEMA_VERSION = "i4-production-frontier-v1"
MATERIAL_STAGES = frozenset({"wheelset", "bogie_reassemble"})


class ProductionStartError(RuntimeError):
    """A guarded start failed after the complete transaction was rolled back."""


class ProductionOrderError(ValueError):
    """A proposal is stale, malformed, or outside the bounded production authority."""


@dataclass(frozen=True, slots=True)
class ProductionOperationIdentity:
    token: str
    wagon_id: int
    stage: str
    part_ids: tuple[str, ...]
    facility: str
    duration_s: float


@dataclass(frozen=True, slots=True)
class ProductionReadiness:
    token: str
    queued: bool
    active: bool
    material_status: Literal[
        "not_required", "available", "reserved", "committed", "held", "stockout"
    ]
    active_hold_keys: tuple[str, ...]
    calendar_open: bool
    order_eligible: bool
    startable_now: bool


@dataclass(frozen=True, slots=True)
class ProductionFrontierSnapshot:
    now_s: float
    production_revision: int
    queue_digest: str
    wms_revision: str
    orders: Mapping[str, tuple[str, ...]]
    identities: Mapping[str, ProductionOperationIdentity]
    readiness: Mapping[str, ProductionReadiness]
    capacities: Mapping[str, int]
    active: Mapping[str, Mapping[str, float]]
    committed_tokens: frozenset[str]
    shift_signature: tuple[int, tuple[tuple[int, int], ...]]
    calendar_open: bool
    next_open_s: float
    active_leases: frozenset[tuple[str, str, int]]

    def __post_init__(self) -> None:
        object.__setattr__(self, "orders", _freeze_tuple_mapping(self.orders))
        object.__setattr__(self, "identities", MappingProxyType(dict(self.identities)))
        object.__setattr__(self, "readiness", MappingProxyType(dict(self.readiness)))
        object.__setattr__(self, "capacities", MappingProxyType(dict(self.capacities)))
        object.__setattr__(self, "active", MappingProxyType({
            stage: MappingProxyType(dict(tokens)) for stage, tokens in self.active.items()
        }))
        object.__setattr__(self, "committed_tokens", frozenset(self.committed_tokens))


@dataclass(frozen=True, slots=True)
class ProductionOrderProposal:
    """One zero-latency, full-permutation proposal bound to a complete live snapshot."""

    generation: int
    frontier: ProductionFrontierSnapshot
    orders: Mapping[str, tuple[str, ...]]
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self) -> None:
        object.__setattr__(self, "orders", _freeze_tuple_mapping(self.orders))

    @property
    def decision_now_s(self) -> float:
        return self.frontier.now_s

    @property
    def production_revision(self) -> int:
        return self.frontier.production_revision

    @property
    def queue_digest(self) -> str:
        return self.frontier.queue_digest

    @property
    def wms_revision(self) -> str:
        return self.frontier.wms_revision


@dataclass(frozen=True, slots=True)
class ProductionOrderApplication:
    generation: int
    started_tokens: tuple[str, ...]
    queued_tokens: tuple[str, ...]


def _freeze_tuple_mapping(values: Mapping[str, Iterable[str]]) -> Mapping[str, tuple[str, ...]]:
    return MappingProxyType({str(stage): tuple(tokens) for stage, tokens in values.items()})


def _json_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _json_value(value[key]) for key in sorted(value, key=str)}
    if isinstance(value, (tuple, list, set, frozenset)):
        return [_json_value(row) for row in value]
    return value


def _digest(value: Any) -> str:
    payload = json.dumps(
        _json_value(value), sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def material_demands(stage: str) -> dict[str, int]:
    """Return aggregate consumable demand without touching a WMS store."""
    if stage == "wheelset":
        return {"bearing": 1, "seal": 1}
    if stage == "bogie_reassemble":
        return {"brake_shoe": 2}
    return {}


def inspect_frontier(driver: Any) -> ProductionFrontierSnapshot:
    """Inspect actual queues and detached WMS state without reserving or committing stock."""
    if not isfinite(float(driver.engine.now)):
        raise ProductionOrderError("production frontier time must be finite")
    wms = driver.wms.snapshot()
    inventory = dict(wms.inventory)
    holds = wms.stockout_holds or {}
    reserved = wms.reserved_hold_keys or {}
    identities: dict[str, ProductionOperationIdentity] = {}
    readiness: dict[str, ProductionReadiness] = {}
    active = {
        stage: dict(tokens) for stage, tokens in driver.active.items()
    }
    for stage, tokens in active.items():
        if len(tokens) > driver.capacities[stage]:
            raise ProductionOrderError(f"active {stage} operations exceed capacity")
        slots = [driver.operations[token].bay_slot for token in tokens]
        if any(
            type(slot) is not int or not 0 <= slot < driver.capacities[stage]
            for slot in slots
        ) or len(slots) != len(set(slots)):
            raise ProductionOrderError(f"active {stage} bay-slot leases are invalid")
    calendar_open = bool(driver.calendar.is_open(float(driver.engine.now)))
    for token, operation in driver.operations.items():
        duration = float(operation.duration_s)
        if not isfinite(duration) or duration < 0.0:
            raise ProductionOrderError(f"invalid duration for {token}")
        identities[token] = ProductionOperationIdentity(
            token, int(operation.wagon_id), str(operation.stage), tuple(operation.part_ids),
            str(operation.facility), duration,
        )
        queued = token in driver.queues.get(operation.stage, ())
        if queued and operation.bay_slot is not None:
            raise ProductionOrderError(f"queued operation {token} already has a bay-slot lease")
        is_active = token in driver.active.get(operation.stage, {})
        demands = material_demands(operation.stage)
        hold_keys = tuple(sorted(
            key for key, row in holds.items()
            if row.get("released_s") is None and key.startswith(f"9part:{token}:")
        ))
        if token in driver.material_commits:
            status = "committed"
        elif not demands:
            status = "not_required"
        elif hold_keys:
            status = "held"
        elif all(f"9part:{token}:{sku}" in reserved for sku in demands):
            status = "reserved"
        elif all(inventory.get(sku, 0) >= quantity for sku, quantity in demands.items()):
            status = "available"
        else:
            status = "stockout"
        # A live hold is authoritative even if a stale reserved-key record also exists.
        order_eligible = queued and not is_active and status not in {"held", "stockout"}
        capacity_available = (
            len(driver.active.get(operation.stage, {})) < driver.capacities[operation.stage]
        )
        readiness[token] = ProductionReadiness(
            token, queued, is_active, status, hold_keys, calendar_open,
            order_eligible, order_eligible and calendar_open and capacity_available,
        )
    orders = {stage: tuple(queue) for stage, queue in driver.queues.items()}
    return ProductionFrontierSnapshot(
        float(driver.engine.now), int(driver.production_revision), _digest(orders),
        _digest(asdict(wms)), orders, identities, readiness, dict(driver.capacities),
        active, frozenset(driver.material_commits),
        (int(driver.calendar.epoch_s), tuple(driver.calendar.intervals)),
        calendar_open, float(driver.calendar.next_open(float(driver.engine.now))),
        frozenset((stage, token, driver.operations[token].bay_slot)
                  for stage, tokens in active.items() for token in tokens),
    )


def policy_orders(
    frontier: ProductionFrontierSnapshot,
    mode: Literal["coalesced_fifo", "shortest_eligible"],
) -> dict[str, tuple[str, ...]]:
    """Choose stable FIFO or stable shortest-eligible permutations; material FIFO is fixed."""
    if mode not in {"coalesced_fifo", "shortest_eligible"}:
        raise ProductionOrderError(f"Unknown production order mode {mode!r}")
    result: dict[str, tuple[str, ...]] = {}
    for stage, tokens in frontier.orders.items():
        if mode == "coalesced_fifo" or stage in MATERIAL_STAGES:
            result[stage] = tokens
            continue
        positions = {token: index for index, token in enumerate(tokens)}
        result[stage] = tuple(sorted(tokens, key=lambda token: (
            not frontier.readiness[token].order_eligible,
            frontier.identities[token].duration_s,
            positions[token],
            token,
        )))
    return result


def build_proposal(
    driver: Any,
    orders: Mapping[str, Iterable[str]] | None = None,
) -> ProductionOrderProposal:
    frontier = inspect_frontier(driver)
    selected = dict(frontier.orders) if orders is None else {
        stage: tuple(tokens) for stage, tokens in orders.items()
    }
    driver._proposal_counter += 1
    proposal = ProductionOrderProposal(driver._proposal_counter, frontier, selected)
    driver._outstanding_generation = proposal.generation
    return proposal


def validate_proposal(driver: Any, proposal: ProductionOrderProposal) -> ProductionFrontierSnapshot:
    """Fail closed on every live-state, identity, capacity, and authority mismatch."""
    if not isinstance(proposal, ProductionOrderProposal) or proposal.schema_version != SCHEMA_VERSION:
        raise ProductionOrderError("unsupported production proposal schema")
    if proposal.generation != driver._outstanding_generation:
        raise ProductionOrderError("proposal generation is not outstanding")
    live = inspect_frontier(driver)
    expected = proposal.frontier
    if proposal.decision_now_s != live.now_s:
        raise ProductionOrderError("zero-latency proposal decision time is stale")
    if proposal.production_revision != live.production_revision:
        raise ProductionOrderError("production revision is stale")
    if proposal.queue_digest != live.queue_digest:
        raise ProductionOrderError("real queue digest is stale")
    if proposal.wms_revision != live.wms_revision:
        raise ProductionOrderError("WMS revision is stale")
    if expected.shift_signature != live.shift_signature or expected.next_open_s != live.next_open_s:
        raise ProductionOrderError("shift frontier is stale")
    if expected.capacities != live.capacities:
        raise ProductionOrderError("production capacities changed")
    if expected.active != live.active or expected.active_leases != live.active_leases:
        raise ProductionOrderError("active or committed bay state changed")
    if expected.committed_tokens != live.committed_tokens:
        raise ProductionOrderError("material commitment state changed")
    if expected.identities != live.identities:
        raise ProductionOrderError("operation identity, facility, or duration changed")
    if expected.readiness != live.readiness:
        raise ProductionOrderError("operation readiness changed")
    if set(proposal.orders) != set(live.orders):
        raise ProductionOrderError("proposal must contain every real stage queue")
    for stage, current in live.orders.items():
        ordered = proposal.orders[stage]
        if len(ordered) != len(set(ordered)) or set(ordered) != set(current):
            raise ProductionOrderError(f"{stage} order is not a full real-queue permutation")
        if stage in MATERIAL_STAGES and ordered != current:
            raise ProductionOrderError(f"{stage} material stage must preserve real FIFO")
        for token in ordered:
            operation = driver.operations.get(token)
            if operation is None or operation.stage != stage:
                raise ProductionOrderError(f"foreign or cross-stage token {token}")
            if token in live.active.get(stage, {}) or driver.operations[token].finished_s is not None:
                raise ProductionOrderError(f"active or finished token {token} cannot be reordered")
            if driver.operations[token].started_s is not None:
                raise ProductionOrderError(f"queued token {token} already has a start commitment")
        if len(live.active.get(stage, {})) > live.capacities[stage]:
            raise ProductionOrderError(f"active {stage} operations exceed capacity")
    return live


def completion_sum_score(
    frontier: ProductionFrontierSnapshot,
    orders: Mapping[str, tuple[str, ...]],
    calendar: Any,
) -> dict[str, float | None]:
    """Score fixed-facility queue drain only; this is not a turnaround prediction."""
    scores: dict[str, float | None] = {}
    for stage, tokens in orders.items():
        if stage not in frontier.capacities or any(
            token not in frontier.readiness or token not in frontier.identities
            for token in tokens
        ):
            scores[stage] = None
            continue
        if any(not frontier.readiness[token].order_eligible for token in tokens):
            scores[stage] = None
            continue
        capacity = frontier.capacities[stage]
        active = frontier.active.get(stage, {})
        if len(active) > capacity:
            raise ProductionOrderError(f"active {stage} operations exceed capacity")
        available = sorted(float(finish) for finish in active.values())
        available.extend([frontier.now_s] * (capacity - len(available)))
        total = 0.0
        for token in tokens:
            index = min(range(capacity), key=lambda row: (available[row], row))
            start = float(calendar.next_open(max(frontier.now_s, available[index])))
            finish = float(calendar.add_work(start, frontier.identities[token].duration_s))
            available[index] = finish
            total += finish
        scores[stage] = total
    return scores


__all__ = (
    "MATERIAL_STAGES",
    "SCHEMA_VERSION",
    "ProductionFrontierSnapshot",
    "ProductionOperationIdentity",
    "ProductionOrderApplication",
    "ProductionOrderError",
    "ProductionOrderProposal",
    "ProductionReadiness",
    "ProductionStartError",
    "build_proposal",
    "completion_sum_score",
    "inspect_frontier",
    "material_demands",
    "policy_orders",
    "validate_proposal",
)
