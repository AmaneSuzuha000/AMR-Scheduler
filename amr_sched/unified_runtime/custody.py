"""Commit workpiece custody and preserve the linked runtime contract records."""

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from threading import Lock
from types import MappingProxyType
from typing import Any, Literal

from .models import (
    AssignedUnit,
    BayId,
    CarrierId,
    CustodyChange,
    HolderId,
    JobId,
    KittingMode,
    ObservationEnvelope,
    Receipt,
    ReceiptId,
    ReceiptStage,
    WorkpieceId,
)

__all__ = ("Custody", "CustodyCheckpoint", "CustodyError", "CustodyStore", "Unit")

_Holder = HolderId | BayId | CarrierId
_PRECEDING_STAGE = dict(zip(tuple(ReceiptStage)[1:], ReceiptStage))
_HYBRID_SERIAL_FAMILIES = frozenset({"bogie", "wheelset"})
_HYBRID_POOL_FAMILIES = frozenset({
    "coupler", "brake_valve", "coupler_draft_gear", "brake_valve_tray",
    "bearing", "seal", "brake_shoe", "consumable_pallet", "bogie_cradle",
    "wheelset_saddle", "coupler_dual_cradle", "valve_pallet",
})


def _requires_serial(workpiece: "Custody") -> bool:
    if workpiece.kitting_mode is not KittingMode.HYBRID_KITTING:
        return workpiece.kitting_mode is KittingMode.SERIAL_MATCHED

    family = (workpiece.eligible_family or "").lower().replace("-", "_")
    if family in _HYBRID_SERIAL_FAMILIES:
        return True
    if family in _HYBRID_POOL_FAMILIES:
        return False

    identity = workpiece.workpiece_id.lower().replace("-", "_").replace(":", "_")
    identity = identity.removeprefix("wp_").removeprefix("workpiece_")
    if any(identity == sku or identity.startswith(f"{sku}_") for sku in _HYBRID_POOL_FAMILIES):
        return False
    return identity.split("_", 1)[0] in _HYBRID_SERIAL_FAMILIES | {"ws"} or bool(workpiece.expected_serial)


class CustodyError(ValueError):
    """Reject a custody operation that conflicts with committed state."""


@dataclass(frozen=True, slots=True)
class Custody:
    """Registration constraints and the committed custody of one workpiece."""

    workpiece_id: WorkpieceId
    kitting_mode: KittingMode
    current_holder: HolderId
    holder_history: tuple[HolderId, ...]
    expected_serial: str | None = None
    eligible_family: str | None = None
    eligible_lot: str | None = None
    assigned_unit: AssignedUnit | None = None


Unit = AssignedUnit


@dataclass(frozen=True, slots=True)
class CustodyCheckpoint:
    """Detached snapshot of custody, reservations, and accepted receipts."""

    workpieces: Mapping[WorkpieceId, Custody]
    capacities: Mapping[HolderId, int]
    reservations: Mapping[HolderId, frozenset[WorkpieceId]]
    receipts: tuple[Receipt, ...]
    retired: Mapping[WorkpieceId, dict[str, Any]] = field(default_factory=lambda: MappingProxyType({}))
    version: int = field(default=0, compare=False)
    archived_observations: frozenset[tuple[str, int]] = frozenset()

    def __deepcopy__(self, memo: dict[int, object]) -> "CustodyCheckpoint":
        """Share the immutable snapshot with transaction checkpoints."""
        return self


class CustodyStore:
    """Track registered workpieces, holder capacity, and accepted contract lineage."""

    def __init__(self, *, max_holder_history: int = 256) -> None:
        """Start with no workpieces, reservations, or accepted receipts."""
        if type(max_holder_history) is not int or max_holder_history < 1:
            raise ValueError("max_holder_history must be a positive integer")
        self._max_holder_history = max_holder_history
        self._retired: dict[WorkpieceId, dict[str, Any]] = {}
        self._version = 0
        self._archived_receipt_count = 0
        self._lock = Lock()
        self._workpieces: dict[WorkpieceId, Custody] = {}
        self._capacities: dict[HolderId, int] = {}
        self._reservations: dict[HolderId, frozenset[WorkpieceId]] = {}
        self._receipts: dict[ReceiptId, Receipt] = {}
        self._observed: dict[tuple[str, int], Receipt] = {}
        self._archived_observations: set[tuple[str, int]] = set()
        self._latest: dict[tuple[JobId, WorkpieceId], Receipt] = {}

    @property
    def workpieces(self) -> Mapping[WorkpieceId, Custody]:
        """Return a snapshot of the registered workpieces and their custody."""
        with self._lock:
            return MappingProxyType(self._workpieces.copy())

    @property
    def receipts(self) -> tuple[Receipt, ...]:
        """Return accepted receipts in commit order."""
        with self._lock:
            return tuple(self._receipts.values())

    def get_receipt(self, receipt_id: ReceiptId) -> Receipt:
        """Look up an accepted receipt by its lineage ID."""
        with self._lock:
            return self._receipts[receipt_id]

    def has_receipt(self, receipt_id: ReceiptId) -> bool:
        """Return whether a receipt ID has already been committed (O(1))."""
        with self._lock:
            return receipt_id in self._receipts

    def has_workpiece(self, workpiece_id: WorkpieceId) -> bool:
        """Return whether a workpiece ID is already registered (O(1))."""
        with self._lock:
            return workpiece_id in self._workpieces

    def get_workpiece(self, workpiece_id: WorkpieceId) -> Custody | None:
        """Look up registered workpiece custody without copying the full table (O(1))."""
        with self._lock:
            return self._workpieces.get(workpiece_id)

    def register_workpiece(
        self,
        workpiece_id: WorkpieceId,
        *,
        kitting_mode: KittingMode,
        current_holder: _Holder,
        expected_serial: str | None = None,
        eligible_family: str | None = None,
        eligible_lot: str | None = None,
        assigned_unit: AssignedUnit | None = None,
    ) -> Custody:
        """Register the initial holder, kitting constraints, and any known unit."""
        mode = KittingMode(kitting_mode)
        if not workpiece_id or not current_holder:
            raise CustodyError("Registration requires workpiece and holder IDs")
        holder = HolderId(current_holder)
        workpiece = Custody(
            workpiece_id, mode, holder, (holder,), expected_serial,
            eligible_family, eligible_lot, assigned_unit,
        )
        if _requires_serial(workpiece) and not expected_serial:
            raise CustodyError("Serial-matched workpieces require an expected serial")
        if assigned_unit is not None:
            self._validate_unit(workpiece, assigned_unit)
        with self._lock:
            if workpiece_id in self._retired:
                raise CustodyError(f"Workpiece {workpiece_id!r} is retired")
            if workpiece_id in self._workpieces:
                raise CustodyError(f"Workpiece {workpiece_id!r} is already registered")
            self._check_capacity(holder, workpiece_id)
            self._workpieces[workpiece_id] = workpiece
            self._version += 1
        return workpiece

    def set_capacity(self, holder_id: _Holder, capacity: int) -> None:
        """Set the number of workpieces a bay or carrier can hold or reserve."""
        if not holder_id or type(capacity) is not int or capacity < 0:
            raise CustodyError("Capacity requires a holder ID and a nonnegative integer")
        holder = HolderId(holder_id)
        with self._lock:
            if len(self._occupied_or_reserved(holder)) > capacity:
                raise CustodyError(f"Capacity is below current use for holder {holder!r}")
            self._capacities[holder] = capacity
            self._version += 1

    def reserve(self, holder_id: _Holder, workpiece_id: WorkpieceId) -> None:
        """Reserve a capacity slot at a bay or carrier for a registered workpiece."""
        holder = HolderId(holder_id)
        with self._lock:
            if holder not in self._capacities:
                raise CustodyError(f"No capacity configured for holder {holder!r}")
            self._require_workpiece(workpiece_id)
            self._check_capacity(holder, workpiece_id)
            reserved = self._reservations.get(holder, frozenset())
            self._reservations[holder] = reserved | {workpiece_id}

    def release_reservation(self, holder_id: _Holder, workpiece_id: WorkpieceId) -> None:
        """Release a reserved slot without changing committed custody."""
        with self._lock:
            self._release_reservation(HolderId(holder_id), workpiece_id)

    def record_receipt(
        self,
        receipt: Receipt,
        *,
        observation: ObservationEnvelope | None = None,
        to_holder: _Holder | None = None,
        expected_revision: int | None = None,
    ) -> Receipt:
        """Validate and atomically commit a receipt and any observed custody change.

        An already accepted observation returns its original receipt. A new
        observation must match the command revision when one is supplied.
        """
        identity = observation.identity if observation is not None else receipt.observation_id
        with self._lock:
            if identity is not None and identity in self._observed:
                return self._observed[identity]
            if identity is not None and identity in self._archived_observations:
                raise CustodyError(f"Observation {identity!r} was already committed and archived")
            workpiece = self._require_workpiece(receipt.workpiece_id)
            self._validate_lineage(receipt)
            self._validate_observation(receipt, observation, expected_revision)
            target = HolderId(to_holder) if to_holder is not None else None
            workpiece, change = self._resolve_custody(workpiece, receipt.custody_change, observation, target)
            accepted = replace(receipt, observation_id=identity, custody_change=change)

            self._workpieces[workpiece.workpiece_id] = workpiece
            self._version += 1
            if change is not None:
                self._release_reservation(change.from_holder_id, workpiece.workpiece_id)
                self._release_reservation(change.to_holder_id, workpiece.workpiece_id)
            self._receipts[accepted.id] = accepted
            self._latest[accepted.job_id, accepted.workpiece_id] = accepted
            if identity is not None:
                self._observed[identity] = accepted
            return accepted

    def checkpoint(self) -> CustodyCheckpoint:
        """Capture custody, capacity, reservations, and lineage at one commit boundary."""
        with self._lock:
            return CustodyCheckpoint(
                MappingProxyType(self._workpieces.copy()),
                MappingProxyType(self._capacities.copy()),
                MappingProxyType(self._reservations.copy()),
                tuple(self._receipts.values()),
                MappingProxyType({k: dict(v) for k, v in self._retired.items()}), self._version,
                frozenset(self._archived_observations),
            )

    def restore(self, state: CustodyCheckpoint) -> None:
        """Restore a checkpoint and rebuild the observation and lineage indexes."""
        with self._lock:
            self._workpieces = dict(state.workpieces)
            self._retired = {k: dict(v) for k, v in state.retired.items()}
            self._version = max(self._version, state.version) + 1
            self._capacities = dict(state.capacities)
            self._reservations = dict(state.reservations)
            self._receipts = {receipt.id: receipt for receipt in state.receipts}
            self._observed = {
                receipt.observation_id: receipt for receipt in state.receipts
                if receipt.observation_id is not None
            }
            self._archived_observations = set(state.archived_observations)
            self._latest = {
                (receipt.job_id, receipt.workpiece_id): receipt for receipt in state.receipts
            }

    def _require_workpiece(self, workpiece_id: WorkpieceId) -> Custody:
        """Return a registered workpiece inside a locked operation."""
        workpiece = self._workpieces.get(workpiece_id)
        if workpiece is None:
            raise CustodyError(f"Unknown workpiece {workpiece_id!r}")
        return workpiece

    def _occupied_or_reserved(self, holder: HolderId) -> set[WorkpieceId]:
        """Count a workpiece once when it both occupies and reserves a holder."""
        occupied = {key for key, piece in self._workpieces.items() if piece.current_holder == holder}
        return occupied.union(self._reservations.get(holder, ()))

    def _check_capacity(self, holder: HolderId, workpiece_id: WorkpieceId) -> None:
        """Ensure the proposed workpiece fits in a holder with configured capacity."""
        capacity = self._capacities.get(holder)
        if capacity is not None and len(self._occupied_or_reserved(holder) | {workpiece_id}) > capacity:
            raise CustodyError(f"No capacity available at holder {holder!r}")

    def _release_reservation(self, holder: HolderId, workpiece_id: WorkpieceId) -> None:
        """Remove a reservation inside a locked operation."""
        remaining = self._reservations.get(holder, frozenset()) - {workpiece_id}
        if remaining:
            self._reservations[holder] = remaining
        else:
            self._reservations.pop(holder, None)

    def _validate_lineage(self, receipt: Receipt) -> None:
        """Require a valid predecessor and permit replans from the same task release."""
        if receipt.id in self._receipts:
            raise CustodyError(f"Receipt {receipt.id!r} is already committed")
        latest = self._latest.get((receipt.job_id, receipt.workpiece_id))
        if receipt.stage is ReceiptStage.TASK_RELEASE:
            if latest is not None:
                raise CustodyError("A task release already exists for this job and workpiece")
            return
        parent = self._receipts.get(receipt.parent_id) if receipt.parent_id is not None else None
        if parent is None:
            raise CustodyError(f"Unknown parent receipt {receipt.parent_id!r}")
        if (parent.stage is not _PRECEDING_STAGE[receipt.stage]
                or parent.job_id != receipt.job_id or parent.workpiece_id != receipt.workpiece_id
                or parent.line_id != receipt.line_id):
            raise CustodyError("Parent receipt must match the preceding stage, job, workpiece, and line")
        if receipt.stage is ReceiptStage.ROUTE_REQUEST:
            if (latest is parent and receipt.attempt >= parent.attempt
                    and (parent.carrier_id is None or receipt.carrier_id == parent.carrier_id)):
                return
            if (latest is not None and latest.stage is not ReceiptStage.DELIVERY_RECEIPT
                    and receipt.attempt > latest.attempt):
                return
            raise CustodyError("A replan requires a new attempt on an undelivered task")
        if parent is not latest or receipt.attempt != parent.attempt or receipt.carrier_id != parent.carrier_id:
            raise CustodyError("Receipt must extend the active attempt with the same carrier")

    @staticmethod
    def _validate_observation(
        receipt: Receipt, observation: ObservationEnvelope | None, expected_revision: int | None,
    ) -> None:
        """Check a new observation's command revision and any available lineage fields."""
        if expected_revision is not None and (
            type(expected_revision) is not int or expected_revision < 0
            or observation is None or observation.state_revision != expected_revision
        ):
            raise CustodyError("Observation state revision does not match the expected command revision")
        if observation is None:
            return
        if receipt.job_id != observation.job_id or any(
            measured is not None and measured != committed
            for measured, committed in (
                (observation.workpiece_id, receipt.workpiece_id),
                (observation.line_id, receipt.line_id),
                (observation.carrier_id, receipt.carrier_id),
                (observation.attempt, receipt.attempt),
                (receipt.observation_id, observation.identity),
            )
        ):
            raise CustodyError("Observation identity does not match the receipt")

    @staticmethod
    def _validate_unit(workpiece: Custody, unit: AssignedUnit) -> None:
        """Check that the actual unit meets the registered kitting constraints."""
        if not unit.unit_id:
            raise CustodyError("Unit assignment requires an actual unit ID")
        if _requires_serial(workpiece):
            if unit.serial_no != workpiece.expected_serial:
                raise CustodyError("Observed serial does not match the expected serial")
        elif ((workpiece.eligible_family is not None and unit.family_id != workpiece.eligible_family)
              or (workpiece.eligible_lot is not None and unit.lot_id != workpiece.eligible_lot)):
            raise CustodyError("Observed unit is outside the eligible family or lot")

    @staticmethod
    def _observed_unit(observation: ObservationEnvelope, known: AssignedUnit | None) -> AssignedUnit | None:
        """Use observed unit details and fill missing fields for the same known unit."""
        unit_id = observation.unit_id
        serial, family, lot = observation.serial_no, observation.family_id, observation.lot_id
        if unit_id is None:
            if serial is None and family is None and lot is None:
                return known
            if known is None:
                raise CustodyError("Observed unit details require an actual unit ID")
            unit_id = known.unit_id
        if known is not None and known.unit_id == unit_id:
            serial = known.serial_no if serial is None else serial
            family = known.family_id if family is None else family
            lot = known.lot_id if lot is None else lot
        return AssignedUnit(unit_id, serial, family, lot)

    def _resolve_custody(
        self,
        workpiece: Custody,
        change: CustodyChange | None,
        observation: ObservationEnvelope | None,
        target: HolderId | None,
    ) -> tuple[Custody, CustodyChange | None]:
        """Prepare validated custody and receipt fields before committing them."""
        unit = workpiece.assigned_unit
        current = workpiece.current_holder
        if change is not None:
            if change.from_holder_id != current or (target is not None and target != change.to_holder_id):
                raise CustodyError("Custody change conflicts with the current or destination holder")
            target, unit = change.to_holder_id, change.unit
        if observation is not None:
            unit = self._observed_unit(observation, unit)
            if change is not None and unit != change.unit:
                raise CustodyError("Custody change unit does not match the observed unit")
        if unit is not None:
            self._validate_unit(workpiece, unit)
        if target is None or target == current:
            return replace(workpiece, assigned_unit=unit), None
        if not target or unit is None:
            raise CustodyError("Custody transfer requires a destination holder and an actual unit")
        self._check_capacity(target, workpiece.workpiece_id)
        updated = replace(workpiece, current_holder=target, assigned_unit=unit,
                          holder_history=(*workpiece.holder_history, target))
        if len(updated.holder_history) > self._max_holder_history:
            updated = replace(updated, holder_history=(updated.holder_history[0], *updated.holder_history[-(self._max_holder_history - 1):])) if self._max_holder_history > 1 else replace(updated, holder_history=(updated.holder_history[-1],))
        return updated, CustodyChange(current, target, unit)

    @property
    def version(self) -> int:
        with self._lock:
            return self._version

    @property
    def retired_workpieces(self):
        with self._lock:
            return MappingProxyType({k: dict(v) for k, v in self._retired.items()})

    def retire_workpiece(self, workpiece_id: WorkpieceId, *, reason: Literal['lost', 'scrapped', 'written_off'], operator_id: str) -> Custody:
        if reason not in {'lost', 'scrapped', 'written_off'} or not isinstance(operator_id, str) or not operator_id.strip():
            raise CustodyError('Retirement requires a valid reason and operator_id')
        with self._lock:
            workpiece = self._require_workpiece(workpiece_id)
            del self._workpieces[workpiece_id]
            for holder in tuple(self._reservations):
                self._release_reservation(holder, workpiece_id)
            self._retired[workpiece_id] = {'custody': workpiece, 'reason': reason, 'operator_id': operator_id.strip()}
            self._version += 1
            return workpiece

    def archive_completed_receipts(self, *, retain_latest: int = 1000) -> tuple[Receipt, ...]:
        if type(retain_latest) is not int or retain_latest < 0:
            raise ValueError('retain_latest must be nonnegative')
        with self._lock:
            protected = {r.id for r in self._latest.values()}
            protected.update(r.parent_id for r in self._latest.values() if r.parent_id is not None)
            candidates = list(self._receipts.values())[:-retain_latest] if retain_latest else list(self._receipts.values())
            archived = tuple(r for r in candidates if r.id not in protected)
            for receipt in archived:
                self._receipts.pop(receipt.id, None)
                if receipt.observation_id is not None:
                    self._observed.pop(receipt.observation_id, None)
                    self._archived_observations.add(receipt.observation_id)
            self._archived_receipt_count += len(archived)
            return archived
