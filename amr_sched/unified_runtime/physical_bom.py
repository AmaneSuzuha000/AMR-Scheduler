"""Serialized nine-part wagon BOM, exclusive custody, and expected transport demand.

This module is deliberately independent of dispatch: expected legs are derived only from
static genealogy and a batching contract.  It has no session or engine side effects.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Literal

from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS, VehicleClass

EVIDENCE_TIER_9PART = "F1_parametric_9part"
PART_FAMILY_COUNTS = MappingProxyType(
    {"bogie": 2, "wheelset": 4, "coupler": 2, "brake_valve": 1}
)
PART_KINDS = tuple(PART_FAMILY_COUNTS)
OWNER_STATES = (
    "ON_WAGON",
    "DISASSEMBLED",
    "IN_TRANSIT_OUT",
    "AT_SUBLINE",
    "SERVICED",
    "IN_TRANSIT_BACK",
    "AT_JOIN",
    "REASSEMBLED",
)
IN_TRANSIT_STATES = frozenset({"IN_TRANSIT_OUT", "IN_TRANSIT_BACK"})
_PROCESS_TOPOLOGIES = frozenset({"flat_4branch", "nested_blocks"})
_TOP_LEVEL_KINDS = frozenset({"bogie", "coupler", "brake_valve"})

__all__ = (
    "EVIDENCE_TIER_9PART",
    "IN_TRANSIT_STATES",
    "OWNER_STATES",
    "PART_FAMILY_COUNTS",
    "BatchingContract",
    "ExpectedDemandLedger",
    "ExpectedDemandSnapshot",
    "ExpectedLegSpec",
    "OwnershipReceipt",
    "OwnershipSnapshot",
    "PartInstance",
    "PartOwnershipLedger",
    "generate_wagon_bom_9part",
    "expected_legs_for_wagon",
)


def _wagon_key(wagon_id: int) -> str:
    if type(wagon_id) is not int or wagon_id < 0:
        raise ValueError("wagon_id must be a nonnegative integer")
    return f"W{wagon_id:05d}"


def _time(time_s: float) -> float:
    if isinstance(time_s, bool) or not isinstance(time_s, (int, float)):
        raise ValueError("time_s must be a finite nonnegative number")
    value = float(time_s)
    if not math.isfinite(value) or value < 0:
        raise ValueError("time_s must be a finite nonnegative number")
    return value


def _identifier(value: str, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a nonempty string")
    return value


@dataclass(frozen=True, order=True)
class PartInstance:
    """One immutable, serial-matched physical component."""

    instance_id: str
    wagon_id: int
    kind: str
    ordinal: int
    parent_id: str
    serial_no: str


def generate_wagon_bom_9part(wagon_id: int) -> tuple[PartInstance, ...]:
    """Return the exact two bogies, four wheelsets, two couplers, and one valve."""
    wagon = _wagon_key(wagon_id)
    parts: list[PartInstance] = []
    for bogie_ordinal in (1, 2):
        parts.append(
            PartInstance(
                f"{wagon}/B{bogie_ordinal}",
                wagon_id,
                "bogie",
                bogie_ordinal,
                wagon,
                f"SN-{wagon}-B{bogie_ordinal}",
            )
        )
    for bogie_ordinal in (1, 2):
        bogie_id = f"{wagon}/B{bogie_ordinal}"
        for wheelset_ordinal in (1, 2):
            local_id = f"B{bogie_ordinal}/WS{wheelset_ordinal}"
            parts.append(
                PartInstance(
                    f"{wagon}/{local_id}",
                    wagon_id,
                    "wheelset",
                    wheelset_ordinal,
                    bogie_id,
                    f"SN-{wagon}-B{bogie_ordinal}-WS{wheelset_ordinal}",
                )
            )
    for coupler_ordinal in (1, 2):
        parts.append(
            PartInstance(
                f"{wagon}/C{coupler_ordinal}",
                wagon_id,
                "coupler",
                coupler_ordinal,
                wagon,
                f"SN-{wagon}-C{coupler_ordinal}",
            )
        )
    parts.append(PartInstance(f"{wagon}/V1", wagon_id, "brake_valve", 1, wagon, f"SN-{wagon}-V1"))
    return tuple(parts)


@dataclass(frozen=True)
class ExpectedLegSpec:
    """A required loaded movement, registered before any job can be released."""

    leg_key: str
    wagon_id: int
    kind: str
    phase: Literal["outbound", "return", "nested_outbound", "nested_return"]
    origin_stage: str
    dest_stage: str
    part_ids: tuple[str, ...]
    parent_id: str
    payload_units: int


@dataclass(frozen=True)
class BatchingContract:
    """Legal physical carrier batching and process routing constraints."""

    name: str
    max_batch_by_kind: Mapping[str, int]
    require_same_parent_for_wheelset_batch: bool = True
    process_topology_mode: Literal["flat_4branch", "nested_blocks"] = "nested_blocks"

    def __post_init__(self) -> None:
        if self.name not in {"single_part", "legal_carrier_batched", "custom"}:
            raise ValueError("Unknown batching contract name")
        if self.process_topology_mode not in _PROCESS_TOPOLOGIES:
            raise ValueError("Unknown process topology mode")
        if set(self.max_batch_by_kind) != set(PART_KINDS):
            raise ValueError("max_batch_by_kind must define exactly the four part families")
        normalized: dict[str, int] = {}
        for kind in PART_KINDS:
            value = self.max_batch_by_kind[kind]
            if type(value) is not int or value < 1:
                raise ValueError(f"Batch size for {kind} must be a positive integer")
            normalized[kind] = value
        object.__setattr__(self, "max_batch_by_kind", MappingProxyType(normalized))

    @classmethod
    def single_part(
        cls, process_topology_mode: Literal["flat_4branch", "nested_blocks"] = "nested_blocks"
    ) -> BatchingContract:
        return cls("single_part", {kind: 1 for kind in PART_KINDS}, True, process_topology_mode)

    @classmethod
    def legal_carrier_batched(
        cls, process_topology_mode: Literal["flat_4branch", "nested_blocks"] = "nested_blocks"
    ) -> BatchingContract:
        return cls(
            "legal_carrier_batched",
            {"bogie": 1, "wheelset": 2, "coupler": 2, "brake_valve": 1},
            True,
            process_topology_mode,
        )

    def validate_batch(self, parts: Sequence[PartInstance], vehicle_class: VehicleClass) -> None:
        """Validate all physical batching rules without changing any state."""
        if not isinstance(parts, Sequence) or isinstance(parts, (str, bytes)) or not parts:
            raise ValueError("A part batch must be a nonempty sequence")
        if not isinstance(vehicle_class, VehicleClass):
            raise ValueError("vehicle_class must be a fleet VehicleClass")
        if any(not isinstance(part, PartInstance) for part in parts):
            raise ValueError("Every batch member must be a PartInstance")
        ids = [part.instance_id for part in parts]
        if len(set(ids)) != len(ids):
            raise ValueError("A physical part cannot occur twice in one batch")
        if len({part.wagon_id for part in parts}) != 1:
            raise ValueError("A batch cannot mix wagons")
        if len({part.kind for part in parts}) != 1:
            raise ValueError("A batch cannot mix part families")
        kind = parts[0].kind
        if kind not in PART_FAMILY_COUNTS:
            raise ValueError("Unknown part family")
        if len(parts) > self.max_batch_by_kind[kind]:
            raise ValueError(f"Batch exceeds the {kind} carrier limit")
        if (
            kind == "wheelset"
            and self.require_same_parent_for_wheelset_batch
            and len({part.parent_id for part in parts}) != 1
        ):
            raise ValueError("Batched wheelsets must be siblings of the same bogie")
        payload = PAYLOAD_UNITS[kind] * len(parts)
        if not vehicle_class.permits(kind, payload):
            raise ValueError(
                f"{vehicle_class.name} cannot carry {len(parts)} {kind} part(s) ({payload} units)"
            )


def expected_legs_for_wagon(
    wagon_id: int, contract: BatchingContract
) -> tuple[ExpectedLegSpec, ...]:
    """Derive ordered required legs solely from the static BOM and contract."""
    if not isinstance(contract, BatchingContract):
        raise ValueError("contract must be a BatchingContract")
    parts = generate_wagon_bom_9part(wagon_id)
    legs: list[ExpectedLegSpec] = []
    nested = contract.process_topology_mode == "nested_blocks"
    for kind in PART_KINDS:
        family = [part for part in parts if part.kind == kind]
        groups: list[list[PartInstance]] = []
        for part in family:
            limit = contract.max_batch_by_kind[kind]
            can_append = bool(groups) and len(groups[-1]) < limit
            if can_append and kind == "wheelset" and contract.require_same_parent_for_wheelset_batch:
                can_append = groups[-1][-1].parent_id == part.parent_id
            if can_append:
                groups[-1].append(part)
            else:
                groups.append([part])
        for group in groups:
            part_ids = tuple(part.instance_id for part in group)
            parent_id = group[0].parent_id
            origin = "disassembly"
            destination = kind
            if nested and kind == "wheelset":
                origin = "bogie"
            outbound_phase = "nested_outbound" if nested and kind == "wheelset" else "outbound"
            return_phase = "nested_return" if nested and kind == "wheelset" else "return"
            return_destination = "bogie" if nested and kind == "wheelset" else "disassembly"
            identity = "+".join(part_ids)
            payload = PAYLOAD_UNITS[kind] * len(group)
            legs.append(
                ExpectedLegSpec(
                    f"{identity}:{outbound_phase}",
                    wagon_id,
                    kind,
                    outbound_phase,
                    origin,
                    destination,
                    part_ids,
                    parent_id,
                    payload,
                )
            )
            legs.append(
                ExpectedLegSpec(
                    f"{identity}:{return_phase}",
                    wagon_id,
                    kind,
                    return_phase,
                    destination,
                    return_destination,
                    part_ids,
                    parent_id,
                    payload,
                )
            )
    return tuple(legs)


@dataclass(frozen=True)
class OwnershipReceipt:
    """Immutable audit receipt for one committed ownership event."""

    time_s: float
    event_kind: str
    part_id: str
    holder_id: str
    carrier_id: str | None
    leg_key: str | None


@dataclass(frozen=True)
class _PartState:
    owner: str
    holder_id: str
    carrier_id: str | None
    leg_key: str | None
    serviced: bool
    core_serviced: bool
    last_time_s: float


@dataclass(frozen=True)
class OwnershipSnapshot:
    """Detached deterministic checkpoint of all physical ownership state."""

    parts: tuple[PartInstance, ...]
    states: tuple[tuple[str, _PartState], ...]
    receipts: tuple[OwnershipReceipt, ...]
    wagon_modes: tuple[tuple[int, str], ...]


class PartOwnershipLedger:
    """Enforce one owner, legal transitions, and exact parent/child genealogy."""

    def __init__(self) -> None:
        self._parts: dict[str, PartInstance] = {}
        self._states: dict[str, _PartState] = {}
        self._receipts: list[OwnershipReceipt] = []
        self._wagon_modes: dict[int, str] = {}

    @property
    def parts(self) -> Mapping[str, PartInstance]:
        return MappingProxyType(self._parts.copy())

    @property
    def receipts(self) -> tuple[OwnershipReceipt, ...]:
        return tuple(self._receipts)

    @property
    def receipt_history(self) -> tuple[OwnershipReceipt, ...]:
        return self.receipts

    def part(self, part_id: str) -> PartInstance:
        return self._require_part(part_id)

    def state_of(self, part_id: str) -> str:
        return self._require_state(part_id).owner

    def holder_of(self, part_id: str) -> str:
        return self._require_state(part_id).holder_id

    def register_wagon(
        self, wagon_id: int, process_topology_mode: str = "nested_blocks", *, time_s: float = 0.0
    ) -> tuple[PartInstance, ...]:
        if process_topology_mode not in _PROCESS_TOPOLOGIES:
            raise ValueError("Unknown process topology mode")
        timestamp = _time(time_s)
        if wagon_id in self._wagon_modes:
            raise ValueError(f"Wagon {wagon_id} is already registered")
        generated = generate_wagon_bom_9part(wagon_id)
        if any(part.instance_id in self._parts for part in generated):
            raise ValueError("A generated part identity is already registered")
        # Commit only after every registration check has succeeded.
        self._wagon_modes[wagon_id] = process_topology_mode
        wagon = _wagon_key(wagon_id)
        for part in generated:
            self._parts[part.instance_id] = part
            self._states[part.instance_id] = _PartState(
                "ON_WAGON", wagon, None, None, False, False, timestamp
            )
        return generated

    def _require_part(self, part_id: str) -> PartInstance:
        try:
            return self._parts[part_id]
        except (KeyError, TypeError) as exc:
            raise ValueError(f"Unknown part_id {part_id!r}") from exc

    def _require_state(self, part_id: str) -> _PartState:
        self._require_part(part_id)
        return self._states[part_id]

    @staticmethod
    def _default_holder(part: PartInstance, owner: str) -> str:
        if owner == "ON_WAGON":
            return _wagon_key(part.wagon_id)
        if owner == "DISASSEMBLED":
            return part.parent_id if part.kind == "wheelset" else "disassembly"
        if owner == "AT_SUBLINE":
            return part.kind
        if owner == "AT_JOIN":
            return part.parent_id if part.kind == "wheelset" else "assembly"
        if owner == "REASSEMBLED":
            return part.parent_id
        return part.kind

    def _validate_transition(
        self,
        part_id: str,
        to_state: str,
        time_s: float,
        holder_id: str | None,
        carrier_id: str | None,
        leg_key: str | None,
    ) -> tuple[PartInstance, _PartState, str, str | None, str | None]:
        part = self._require_part(part_id)
        current = self._require_state(part_id)
        timestamp = _time(time_s)
        if timestamp < current.last_time_s:
            raise ValueError(f"Ownership time cannot move backwards for {part_id}")
        if to_state not in OWNER_STATES:
            raise ValueError(f"Unknown owner state {to_state!r}")
        legal_previous = {
            "DISASSEMBLED": "ON_WAGON",
            "IN_TRANSIT_OUT": "DISASSEMBLED",
            "AT_SUBLINE": "IN_TRANSIT_OUT",
            "SERVICED": "AT_SUBLINE",
            "IN_TRANSIT_BACK": "SERVICED",
            "AT_JOIN": "IN_TRANSIT_BACK",
        }
        if to_state == "REASSEMBLED":
            raise ValueError("Use reassemble_bogie or reassemble_wagon for an atomic join")
        if to_state not in legal_previous or current.owner != legal_previous[to_state]:
            raise ValueError(f"Illegal ownership transition {current.owner} -> {to_state} for {part_id}")
        nested = self._wagon_modes[part.wagon_id] == "nested_blocks"
        if nested and part.kind == "wheelset" and to_state == "DISASSEMBLED":
            parent = self._require_state(part.parent_id)
            if parent.owner != "AT_SUBLINE":
                raise ValueError("A nested wheelset can disassemble only after its parent bogie arrives")
        if nested and part.kind == "bogie" and to_state == "SERVICED":
            raise ValueError("A nested bogie requires atomic reassembly with both child wheelsets")
        if to_state in IN_TRANSIT_STATES:
            carrier = _identifier(carrier_id, "carrier_id") if carrier_id is not None else None
            if carrier is None:
                raise ValueError("An in-transit transition requires carrier_id")
            leg = _identifier(leg_key, "leg_key") if leg_key is not None else None
            if leg is None:
                raise ValueError("An in-transit transition requires leg_key")
            holder = carrier
        else:
            default = self._default_holder(part, to_state)
            holder = _identifier(holder_id, "holder_id") if holder_id is not None else default
            carrier = None
            leg = None
            if to_state in {"AT_SUBLINE", "AT_JOIN"}:
                # Preserve transport lineage in the receipt without retaining carrier ownership.
                carrier = current.carrier_id
                leg = current.leg_key
            if to_state == "DISASSEMBLED" and nested and part.kind == "wheelset":
                if holder != part.parent_id:
                    raise ValueError("A wheelset must disassemble at its exact parent bogie")
            if to_state == "AT_JOIN":
                required = part.parent_id if nested and part.kind == "wheelset" else "assembly"
                if holder != required:
                    raise ValueError(f"{part_id} must join at {required}, not {holder}")
        return part, current, holder, carrier, leg

    def transition(
        self,
        part_id: str,
        to_state: str,
        time_s: float,
        *,
        holder_id: str | None = None,
        carrier_id: str | None = None,
        leg_key: str | None = None,
        event_kind: str | None = None,
    ) -> None:
        self.transition_batch(
            (part_id,),
            to_state,
            time_s,
            holder_id=holder_id,
            carrier_id=carrier_id,
            leg_key=leg_key,
            event_kind=event_kind,
        )

    def transition_batch(
        self,
        part_ids: Sequence[str],
        to_state: str,
        time_s: float,
        *,
        holder_id: str | None = None,
        carrier_id: str | None = None,
        leg_key: str | None = None,
        event_kind: str | None = None,
    ) -> None:
        """Atomically move a batch; a rejected member leaves every member unchanged."""
        if not part_ids or len(set(part_ids)) != len(part_ids):
            raise ValueError("A transition batch requires unique part IDs")
        validated = [
            self._validate_transition(part_id, to_state, time_s, holder_id, carrier_id, leg_key)
            for part_id in part_ids
        ]
        event = event_kind or to_state.lower()
        timestamp = _time(time_s)
        pending: list[tuple[str, _PartState, OwnershipReceipt]] = []
        for part, current, holder, carrier, leg in validated:
            serviced = current.serviced or to_state == "SERVICED"
            updated = _PartState(
                to_state,
                holder if to_state not in IN_TRANSIT_STATES else carrier or holder,
                carrier if to_state in IN_TRANSIT_STATES else None,
                leg if to_state in IN_TRANSIT_STATES else None,
                serviced,
                current.core_serviced,
                timestamp,
            )
            receipt = OwnershipReceipt(timestamp, event, part.instance_id, holder, carrier, leg)
            pending.append((part.instance_id, updated, receipt))
        # No mutation occurs before this point.
        for part_id, updated, receipt in pending:
            self._states[part_id] = updated
            self._receipts.append(receipt)

    def disassemble(
        self, part_ids: str | Sequence[str], time_s: float, *, holder_id: str | None = None
    ) -> None:
        ids = (part_ids,) if isinstance(part_ids, str) else part_ids
        self.transition_batch(ids, "DISASSEMBLED", time_s, holder_id=holder_id, event_kind="disassembled")

    def dispatch(
        self,
        part_ids: str | Sequence[str],
        carrier_id: str,
        leg_key: str,
        time_s: float,
    ) -> None:
        ids = (part_ids,) if isinstance(part_ids, str) else part_ids
        if not ids:
            raise ValueError("A dispatch requires at least one part")
        states = {self._require_state(part_id).owner for part_id in ids}
        if len(states) != 1:
            raise ValueError("A carrier dispatch cannot mix ownership states")
        owner = states.pop()
        if owner == "DISASSEMBLED":
            target = "IN_TRANSIT_OUT"
        elif owner == "SERVICED":
            target = "IN_TRANSIT_BACK"
        else:
            raise ValueError(f"Parts in {owner} cannot be dispatched")
        self.transition_batch(
            ids, target, time_s, carrier_id=carrier_id, leg_key=leg_key, event_kind="dispatched"
        )

    def deliver(
        self,
        part_ids: str | Sequence[str],
        time_s: float,
        *,
        holder_id: str | None = None,
    ) -> None:
        ids = (part_ids,) if isinstance(part_ids, str) else part_ids
        if not ids:
            raise ValueError("A delivery requires at least one part")
        states = {self._require_state(part_id).owner for part_id in ids}
        if len(states) != 1:
            raise ValueError("A delivery cannot mix ownership states")
        owner = states.pop()
        if owner == "IN_TRANSIT_OUT":
            target = "AT_SUBLINE"
        elif owner == "IN_TRANSIT_BACK":
            target = "AT_JOIN"
        else:
            raise ValueError(f"Parts in {owner} cannot be delivered from transit")
        self.transition_batch(ids, target, time_s, holder_id=holder_id, event_kind="delivered")

    def service(self, part_ids: str | Sequence[str], time_s: float) -> None:
        """Service parts; nested bogies receive a core-service marker pending child joins."""
        ids = (part_ids,) if isinstance(part_ids, str) else part_ids
        if not ids or len(set(ids)) != len(ids):
            raise ValueError("Service requires unique part IDs")
        timestamp = _time(time_s)
        prepared: list[tuple[str, _PartState, OwnershipReceipt]] = []
        for part_id in ids:
            part = self._require_part(part_id)
            state = self._require_state(part_id)
            if state.owner != "AT_SUBLINE" or timestamp < state.last_time_s:
                raise ValueError(f"{part_id} is not ready for service")
            nested_bogie = (
                part.kind == "bogie" and self._wagon_modes[part.wagon_id] == "nested_blocks"
            )
            if nested_bogie:
                children = [p for p in self._parts.values() if p.parent_id == part_id]
                if len(children) != 2 or any(
                    self._states[child.instance_id].owner == "ON_WAGON" for child in children
                ):
                    raise ValueError("Both wheelsets must disassemble before bogie core service")
                updated = replace(state, core_serviced=True, last_time_s=timestamp)
                event = "core_serviced"
            else:
                updated = _PartState(
                    "SERVICED",
                    state.holder_id,
                    None,
                    None,
                    True,
                    state.core_serviced,
                    timestamp,
                )
                event = "serviced"
            prepared.append(
                (part_id, updated, OwnershipReceipt(timestamp, event, part_id, state.holder_id, None, None))
            )
        for part_id, updated, receipt in prepared:
            self._states[part_id] = updated
            self._receipts.append(receipt)

    def can_reassemble_bogie(self, wagon_id: int, bogie_id: str) -> bool:
        try:
            bogie = self._require_part(bogie_id)
            state = self._require_state(bogie_id)
        except ValueError:
            return False
        if (
            bogie.wagon_id != wagon_id
            or bogie.kind != "bogie"
            or self._wagon_modes.get(wagon_id) != "nested_blocks"
            or state.owner != "AT_SUBLINE"
            or not state.core_serviced
            or state.carrier_id is not None
        ):
            return False
        children = [part for part in self._parts.values() if part.parent_id == bogie_id]
        if len(children) != 2 or {child.ordinal for child in children} != {1, 2}:
            return False
        return all(
            self._states[child.instance_id].owner == "AT_JOIN"
            and self._states[child.instance_id].holder_id == bogie_id
            and self._states[child.instance_id].serviced
            and self._states[child.instance_id].carrier_id is None
            for child in children
        )

    def reassemble_bogie(self, wagon_id: int, bogie_id: str, time_s: float) -> None:
        if not self.can_reassemble_bogie(wagon_id, bogie_id):
            raise ValueError("Bogie is not core-serviced with both exact child wheelsets at join")
        timestamp = _time(time_s)
        bogie = self._parts[bogie_id]
        children = sorted(
            (part for part in self._parts.values() if part.parent_id == bogie_id),
            key=lambda part: part.instance_id,
        )
        involved = (bogie, *children)
        if any(timestamp < self._states[part.instance_id].last_time_s for part in involved):
            raise ValueError("Ownership time cannot move backwards")
        pending: list[tuple[str, _PartState, OwnershipReceipt]] = []
        bogie_state = self._states[bogie_id]
        pending.append(
            (
                bogie_id,
                _PartState(
                    "SERVICED", bogie_state.holder_id, None, None, True, True, timestamp
                ),
                OwnershipReceipt(timestamp, "bogie_reassembled", bogie_id, bogie_state.holder_id, None, None),
            )
        )
        for child in children:
            pending.append(
                (
                    child.instance_id,
                    _PartState("REASSEMBLED", bogie_id, None, None, True, False, timestamp),
                    OwnershipReceipt(timestamp, "joined_parent", child.instance_id, bogie_id, None, None),
                )
            )
        for part_id, updated, receipt in pending:
            self._states[part_id] = updated
            self._receipts.append(receipt)

    def can_reassemble_wagon(self, wagon_id: int) -> bool:
        generated = generate_wagon_bom_9part(wagon_id)
        if self._wagon_modes.get(wagon_id) not in _PROCESS_TOPOLOGIES:
            return False
        if any(part.instance_id not in self._states for part in generated):
            return False
        if any(self._states[part.instance_id].owner in IN_TRANSIT_STATES for part in generated):
            return False
        nested = self._wagon_modes[wagon_id] == "nested_blocks"
        for bogie in (part for part in generated if part.kind == "bogie"):
            children = [part for part in generated if part.parent_id == bogie.instance_id]
            if nested and (
                len(children) != 2
                or any(
                    self._states[child.instance_id].owner != "REASSEMBLED"
                    or self._states[child.instance_id].holder_id != bogie.instance_id
                    or not self._states[child.instance_id].serviced
                    for child in children
                )
            ):
                return False
        direct = [
            part
            for part in generated
            if part.kind in _TOP_LEVEL_KINDS or (not nested and part.kind == "wheelset")
        ]
        return all(
            self._states[part.instance_id].owner == "AT_JOIN"
            and self._states[part.instance_id].holder_id == "assembly"
            and self._states[part.instance_id].serviced
            and self._states[part.instance_id].carrier_id is None
            for part in direct
        ) and not self.verify_conservation()["ownership_violations"]

    def reassemble_wagon(self, wagon_id: int, time_s: float) -> None:
        if not self.can_reassemble_wagon(wagon_id):
            raise ValueError("Wagon has outstanding, unserviced, in-transit, or mismatched parts")
        timestamp = _time(time_s)
        nested = self._wagon_modes[wagon_id] == "nested_blocks"
        direct = [
            part
            for part in generate_wagon_bom_9part(wagon_id)
            if part.kind in _TOP_LEVEL_KINDS or (not nested and part.kind == "wheelset")
        ]
        if any(timestamp < self._states[part.instance_id].last_time_s for part in direct):
            raise ValueError("Ownership time cannot move backwards")
        wagon = _wagon_key(wagon_id)
        pending = [
            (
                part.instance_id,
                _PartState("REASSEMBLED", wagon, None, None, True, False, timestamp),
                OwnershipReceipt(timestamp, "wagon_reassembled", part.instance_id, wagon, None, None),
            )
            for part in direct
        ]
        for part_id, updated, receipt in pending:
            self._states[part_id] = updated
            self._receipts.append(receipt)

    def verify_conservation(self) -> dict:
        """Return explicit ownership, genealogy, unmatched, and in-transit diagnostics."""
        ownership_violations: list[str] = []
        genealogy_violations: list[str] = []
        expected: dict[str, PartInstance] = {}
        for wagon_id in sorted(self._wagon_modes):
            for part in generate_wagon_bom_9part(wagon_id):
                expected[part.instance_id] = part
        for part_id, part in self._parts.items():
            state = self._states.get(part_id)
            if state is None or state.owner not in OWNER_STATES:
                ownership_violations.append(part_id)
                continue
            if state.owner in IN_TRANSIT_STATES:
                if not state.carrier_id or state.holder_id != state.carrier_id:
                    ownership_violations.append(part_id)
            elif state.carrier_id is not None:
                ownership_violations.append(part_id)
            canonical = expected.get(part_id)
            if canonical != part:
                genealogy_violations.append(part_id)
            if part.kind == "wheelset":
                parent = self._parts.get(part.parent_id)
                if parent is None or parent.kind != "bogie" or parent.wagon_id != part.wagon_id:
                    genealogy_violations.append(part_id)
        unmatched = sorted(set(expected).symmetric_difference(self._parts))
        return {
            "total_instances": len(self._parts),
            "ownership_violations": tuple(sorted(set(ownership_violations))),
            "genealogy_violations": tuple(sorted(set(genealogy_violations))),
            "unmatched_parts": tuple(unmatched),
            "in_transit_parts": tuple(
                sorted(
                    part_id
                    for part_id, state in self._states.items()
                    if state.owner in IN_TRANSIT_STATES
                )
            ),
        }

    def snapshot(self) -> OwnershipSnapshot:
        return OwnershipSnapshot(
            tuple(self._parts.values()),
            tuple(self._states.items()),
            tuple(self._receipts),
            tuple(self._wagon_modes.items()),
        )

    def restore(self, snapshot: OwnershipSnapshot) -> None:
        if not isinstance(snapshot, OwnershipSnapshot):
            raise ValueError("snapshot must be an OwnershipSnapshot")
        parts = tuple(snapshot.parts)
        states = tuple(snapshot.states)
        if len({part.instance_id for part in parts}) != len(parts):
            raise ValueError("Snapshot contains duplicate part identities")
        if {part_id for part_id, _ in states} != {part.instance_id for part in parts}:
            raise ValueError("Snapshot parts and states do not match")
        self._parts = {part.instance_id: part for part in parts}
        self._states = dict(states)
        self._receipts = list(snapshot.receipts)
        self._wagon_modes = dict(snapshot.wagon_modes)


@dataclass(frozen=True)
class _Release:
    leg_key: str
    job_id: str
    time_s: float


@dataclass(frozen=True)
class _Delivery:
    leg_key: str
    job_id: str
    carrier_id: str
    receipt_id: str
    time_s: float
    vehicle_class: VehicleClass


@dataclass(frozen=True)
class ExpectedDemandSnapshot:
    """Detached deterministic checkpoint of demand and its physical ledger."""

    ownership: OwnershipSnapshot
    expected_legs: tuple[ExpectedLegSpec, ...]
    releases: tuple[_Release, ...]
    deliveries: tuple[_Delivery, ...]
    wagon_contracts: tuple[tuple[int, BatchingContract], ...]
    induction_times: tuple[tuple[int, float], ...]
    wms_by_part: tuple[tuple[str, tuple[tuple[str, int], ...]], ...]


class ExpectedDemandLedger:
    """Independent expected-demand denominator with WMS and delivery reconciliation."""

    def __init__(self) -> None:
        self.ownership = PartOwnershipLedger()
        self._expected: dict[str, ExpectedLegSpec] = {}
        self._releases: dict[str, _Release] = {}
        self._deliveries: dict[str, _Delivery] = {}
        self._wagon_contracts: dict[int, BatchingContract] = {}
        self._induction_times: dict[int, float] = {}
        self._wms_by_part: dict[str, Mapping[str, int]] = {}

    @property
    def part_ledger(self) -> PartOwnershipLedger:
        return self.ownership

    @property
    def expected_legs(self) -> tuple[ExpectedLegSpec, ...]:
        return tuple(self._expected.values())

    @property
    def wms_demand_by_part(self) -> Mapping[str, Mapping[str, int]]:
        return MappingProxyType(
            {part_id: MappingProxyType(dict(demand)) for part_id, demand in self._wms_by_part.items()}
        )

    def induct_wagon(
        self, wagon_id: int, time_s: float, contract: BatchingContract
    ) -> tuple[ExpectedLegSpec, ...]:
        if not isinstance(contract, BatchingContract):
            raise ValueError("contract must be a BatchingContract")
        timestamp = _time(time_s)
        if wagon_id in self._wagon_contracts:
            raise ValueError(f"Wagon {wagon_id} is already inducted")
        legs = expected_legs_for_wagon(wagon_id, contract)
        if len({leg.leg_key for leg in legs}) != len(legs) or any(
            leg.leg_key in self._expected for leg in legs
        ):
            raise ValueError("Expected leg identities must be unique")
        parts = self.ownership.register_wagon(
            wagon_id, contract.process_topology_mode, time_s=timestamp
        )
        for leg in legs:
            self._expected[leg.leg_key] = leg
        self._wagon_contracts[wagon_id] = contract
        self._induction_times[wagon_id] = timestamp
        for part in parts:
            if part.kind == "wheelset":
                demand = {"bearing": 1, "seal": 1}
            elif part.kind == "bogie":
                demand = {"brake_shoe": 2}
            else:
                demand = {}
            self._wms_by_part[part.instance_id] = MappingProxyType(demand)
        return legs

    def record_job_released(self, leg_key: str, job_id: str, time_s: float) -> None:
        leg = self._expected.get(leg_key)
        if leg is None:
            raise ValueError(f"Unknown expected leg_key {leg_key!r}")
        job = _identifier(job_id, "job_id")
        timestamp = _time(time_s)
        if leg_key in self._releases:
            raise ValueError(f"Expected leg {leg_key!r} already has a released job")
        if any(release.job_id == job for release in self._releases.values()):
            raise ValueError(f"Job {job!r} is already assigned to another expected leg")
        self._releases[leg_key] = _Release(leg_key, job, timestamp)

    def record_verified_delivery(
        self,
        leg_key: str,
        job_id: str,
        carrier_id: str,
        receipt_id: str,
        time_s: float,
        *,
        vehicle_class: VehicleClass,
    ) -> None:
        leg = self._expected.get(leg_key)
        if leg is None:
            raise ValueError(f"Unknown expected leg_key {leg_key!r}")
        release = self._releases.get(leg_key)
        job = _identifier(job_id, "job_id")
        carrier = _identifier(carrier_id, "carrier_id")
        receipt = _identifier(receipt_id, "receipt_id")
        timestamp = _time(time_s)
        if release is None:
            raise ValueError(f"Expected leg {leg_key!r} has no released job")
        if release.job_id != job:
            raise ValueError("Delivery job_id does not match the released job")
        if timestamp < release.time_s:
            raise ValueError("Delivery cannot precede job release")
        if any(delivery.receipt_id == receipt for delivery in self._deliveries.values()):
            raise ValueError(f"Duplicate receipt_id {receipt!r}")
        if leg_key in self._deliveries:
            raise ValueError(f"Expected leg {leg_key!r} already has a verified delivery")
        if not isinstance(vehicle_class, VehicleClass) or not vehicle_class.permits(
            leg.kind, leg.payload_units
        ):
            raise ValueError("Vehicle class is incompatible with the expected leg payload")
        self._deliveries[leg_key] = _Delivery(
            leg_key, job, carrier, receipt, timestamp, vehicle_class
        )

    def reconcile(self, horizon_s: float | None = None) -> dict:
        horizon = None if horizon_s is None else _time(horizon_s)
        expected = [
            leg
            for leg in self._expected.values()
            if horizon is None or self._induction_times[leg.wagon_id] <= horizon
        ]
        keys = {leg.leg_key for leg in expected}
        released = {
            key
            for key in keys
            if key in self._releases
            and (horizon is None or self._releases[key].time_s <= horizon)
        }
        verified = {
            key
            for key in keys
            if key in self._deliveries
            and (horizon is None or self._deliveries[key].time_s <= horizon)
        }
        wagons = sorted({leg.wagon_id for leg in expected})
        completed = tuple(
            wagon_id
            for wagon_id in wagons
            if all(
                self.ownership.state_of(part.instance_id) == "REASSEMBLED"
                for part in generate_wagon_bom_9part(wagon_id)
            )
        )
        wms = {"bearing": 0, "seal": 0, "brake_shoe": 0}
        for wagon_id in wagons:
            for part in generate_wagon_bom_9part(wagon_id):
                for sku, quantity in self._wms_by_part[part.instance_id].items():
                    wms[sku] += quantity
        denominator = len(expected)
        return {
            "expected_legs_count": denominator,
            "released_legs_count": len(released),
            "verified_agv_legs_count": len(verified),
            "missing_unreleased_legs": tuple(sorted(keys - released)),
            "outstanding_legs": tuple(sorted(keys - verified)),
            "agv_required_coverage_pct": 100.0 * len(verified) / denominator if denominator else 0.0,
            "completed_wagons": len(completed),
            "completed_wagon_ids": completed,
            "conservation": self.ownership.verify_conservation(),
            "wms_expected_consumables": wms,
            "evidence_tier": EVIDENCE_TIER_9PART,
        }

    def snapshot(self) -> ExpectedDemandSnapshot:
        return ExpectedDemandSnapshot(
            self.ownership.snapshot(),
            tuple(self._expected.values()),
            tuple(self._releases.values()),
            tuple(self._deliveries.values()),
            tuple(self._wagon_contracts.items()),
            tuple(self._induction_times.items()),
            tuple(
                (part_id, tuple(demand.items())) for part_id, demand in self._wms_by_part.items()
            ),
        )

    def restore(self, snapshot: ExpectedDemandSnapshot) -> None:
        if not isinstance(snapshot, ExpectedDemandSnapshot):
            raise ValueError("snapshot must be an ExpectedDemandSnapshot")
        if len({leg.leg_key for leg in snapshot.expected_legs}) != len(snapshot.expected_legs):
            raise ValueError("Snapshot contains duplicate expected legs")
        self.ownership.restore(snapshot.ownership)
        self._expected = {leg.leg_key: leg for leg in snapshot.expected_legs}
        self._releases = {release.leg_key: release for release in snapshot.releases}
        self._deliveries = {delivery.leg_key: delivery for delivery in snapshot.deliveries}
        self._wagon_contracts = dict(snapshot.wagon_contracts)
        self._induction_times = dict(snapshot.induction_times)
        self._wms_by_part = {
            part_id: MappingProxyType(dict(demand)) for part_id, demand in snapshot.wms_by_part
        }
