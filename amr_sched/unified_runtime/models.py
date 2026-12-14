"""Wire records for committed runtime state and measured inputs."""

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field, fields, is_dataclass
from enum import Enum
from math import isfinite
from types import MappingProxyType
from typing import Any, NewType

SessionId = NewType("SessionId", str)
LineId = NewType("LineId", str)
JobId = NewType("JobId", str)
StageId = NewType("StageId", str)
WorkpieceId = NewType("WorkpieceId", str)
UnitId = NewType("UnitId", str)
CarrierId = NewType("CarrierId", str)
StationId = NewType("StationId", str)
BayId = NewType("BayId", str)
HolderId = NewType("HolderId", str)
ReceiptId = NewType("ReceiptId", str)
AttemptId = NewType("AttemptId", str)
SCHEMA_VERSION = "1.0.0"


class DataSourceMode(str, Enum):
    """Execution and observation source for the entire session."""

    SIMULATION_LIVE = "SIMULATION_LIVE"
    OFFLINE_REPLAY = "OFFLINE_REPLAY"
    PHYSICAL_F3_DEFERRED = "PHYSICAL_F3_DEFERRED"


class KittingMode(str, Enum):
    """Eligibility rule for the physical unit assigned to a workpiece."""

    SERIAL_MATCHED = "SERIAL_MATCHED"
    INTERCHANGEABLE_POOL = "INTERCHANGEABLE_POOL"
    HYBRID_KITTING = "HYBRID_KITTING"


class ContractStage(str, Enum):
    """Ordered S4 contract lineage from task release to accepted delivery."""

    TASK_RELEASE = "TaskRelease"
    ROUTE_REQUEST = "RouteRequest"
    CLAIM = "Claim"
    MOTION_GRANT = "MotionGrant"
    MOTION_RECEIPT = "MotionReceipt"
    ROUTE_RECEIPT = "RouteReceipt"
    DELIVERY_RECEIPT = "DeliveryReceipt"


ReceiptStage = ContractStage


_PRIMITIVE_TYPES = frozenset((int, float, str, bool, type(None)))


def freeze(value: Any) -> Any:
    """Copy mappings and sequences to recursively immutable containers."""
    t = type(value)
    if t in _PRIMITIVE_TYPES or t is MappingProxyType:
        return value
    if t is dict:
        return MappingProxyType({key: freeze(item) for key, item in value.items()})
    if t is list or t is tuple:
        return tuple(freeze(item) for item in value)
    if isinstance(value, Mapping):
        return MappingProxyType({key: freeze(item) for key, item in value.items()})
    return value


def plain(value: Any) -> Any:
    """Project wire records, enums, and frozen containers to JSON data."""
    t = type(value)
    if t in _PRIMITIVE_TYPES:
        return value
    if t is dict or t is MappingProxyType:
        return {key: plain(item) for key, item in value.items()}
    if t is list or t is tuple:
        return [plain(item) for item in value]
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value) and not isinstance(value, type):
        return {item.name: plain(getattr(value, item.name)) for item in fields(value)}
    if isinstance(value, Mapping):
        return {key: plain(item) for key, item in value.items()}
    return value


def _validate_cursor(seq: int, revision: int, sim_time_s: float, wall_time_s: float | None) -> None:
    """Require integer cursors and finite logical and optional wall times."""
    if (type(seq) is not int or seq < 0 or type(revision) is not int or revision < 0
            or not isfinite(sim_time_s) or sim_time_s < 0
            or (wall_time_s is not None and not isfinite(wall_time_s))):
        raise ValueError("Invalid sequence, state revision, or timestamp")


@dataclass(frozen=True, slots=True)
class ObservationEnvelope:
    """Capture transport-scoped identity, command revision, and measured evidence."""

    source_id: str
    seq: int
    sim_time_s: float
    state_revision: int
    job_id: JobId
    stage_id: StageId
    wall_time_s: float | None = None
    line_id: LineId | None = None
    carrier_id: CarrierId | None = None
    bay_id: BayId | None = None
    workpiece_id: WorkpieceId | None = None
    command_id: str | None = None
    attempt: int | None = None
    unit_id: UnitId | None = None
    serial_no: str | None = None
    family_id: str | None = None
    lot_id: str | None = None
    evidence: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Validate transport identity and snapshot evidence for replay."""
        _validate_cursor(self.seq, self.state_revision, self.sim_time_s, self.wall_time_s)
        if not self.source_id or not self.job_id or not self.stage_id:
            raise ValueError("Observation requires source, job, and stage IDs")
        if self.attempt is not None and (type(self.attempt) is not int or self.attempt < 0):
            raise ValueError("Observation attempt must be a nonnegative integer")
        object.__setattr__(self, "evidence", freeze(self.evidence))

    @property
    def identity(self) -> tuple[str, int]:
        """Return the transport-scoped deduplication key."""
        return self.source_id, self.seq

    def to_dict(self) -> dict[str, Any]:
        """Return detached JSON data with the observation wire fields."""
        return plain(self)

    def __deepcopy__(self, memo: dict[int, Any]) -> "ObservationEnvelope":
        """Share immutable evidence between transaction checkpoints."""
        return self


@dataclass(frozen=True, slots=True)
class AssignedUnit:
    """Physical unit selected for a workpiece by an accepted observation."""

    unit_id: UnitId
    serial_no: str | None = None
    family_id: str | None = None
    lot_id: str | None = None


@dataclass(frozen=True, slots=True)
class CustodyChange:
    """Accepted holder transition and the observed unit that moved."""

    from_holder_id: HolderId
    to_holder_id: HolderId
    unit: AssignedUnit


@dataclass(frozen=True, slots=True)
class Receipt:
    """One contract record, discriminated by stage and linked by parent ID."""

    id: ReceiptId
    stage: ReceiptStage
    parent_id: ReceiptId | None
    job_id: JobId
    line_id: LineId
    workpiece_id: WorkpieceId
    carrier_id: CarrierId | None
    attempt: int
    time_s: float
    observation_id: tuple[str, int] | None = None
    custody_change: CustodyChange | None = None

    def __post_init__(self) -> None:
        """Validate local record identity before the store checks lineage."""
        _validate_cursor(self.attempt, 0, self.time_s, None)
        object.__setattr__(self, "stage", ReceiptStage(self.stage))
        if not all((self.id, self.job_id, self.line_id, self.workpiece_id)):
            raise ValueError("Receipt requires receipt, job, line, and workpiece IDs")
        if (self.stage is ReceiptStage.TASK_RELEASE) != (self.parent_id is None):
            raise ValueError("Only task releases can have no parent receipt")
        if self.stage is not ReceiptStage.TASK_RELEASE and not self.carrier_id:
            raise ValueError("Route records require a carrier ID")
        if self.observation_id is not None:
            source, seq = self.observation_id
            if not source or type(seq) is not int or seq < 0:
                raise ValueError("Invalid receipt observation identity")
            object.__setattr__(self, "observation_id", (source, seq))

    def to_dict(self) -> dict[str, Any]:
        """Return detached JSON data with the lineage stage name."""
        return plain(self)


_EQUIVALENCE_TIERS = frozenset({"NATIVE_RESEARCH_KERNEL", "FAITHFUL_ADAPTED_POLICY", "RUNTIME_PROXY"})


@dataclass(frozen=True, slots=True)
class AlgorithmProvenance:
    """Provider selection, equivalence tier, and active backend recorded in a frame."""

    layer: str
    provider_id: str
    version: str
    backend: str
    fallback_reason: str | None = None
    weight_digest: str | None = None
    native_probe: str | None = None
    feature_schema: tuple[str, ...] = ()
    input_revision: int | None = None
    seed: int | None = None
    equivalence_tier: str = "RUNTIME_PROXY"
    theorem_applicable: bool = False
    theorem_scope_note: str = ""

    def __post_init__(self) -> None:
        """Snapshot the feature schema and validate equivalence tier."""
        if self.equivalence_tier not in _EQUIVALENCE_TIERS:
            raise ValueError(f"Unsupported equivalence tier: {self.equivalence_tier!r}")
        object.__setattr__(self, "feature_schema", tuple(self.feature_schema))


@dataclass(frozen=True, slots=True, kw_only=True)
class FrameEnvelope:
    """Public versioned view of one committed runtime revision."""

    session_id: SessionId
    mode: DataSourceMode
    frame_seq: int
    state_revision: int
    sim_time_s: float
    schema_version: str = SCHEMA_VERSION
    data_source: DataSourceMode | None = None
    wall_time_s: float | None = None
    source_provenance: Mapping[str, Any] = field(default_factory=dict)
    input_freshness: Mapping[str, Any] = field(default_factory=dict)
    algorithms: tuple[AlgorithmProvenance, ...] = ()
    kpis: Mapping[str, Any] = field(default_factory=dict)
    lines: tuple[Mapping[str, Any], ...] = ()
    carriers: tuple[Mapping[str, Any], ...] = ()
    stations: tuple[Mapping[str, Any], ...] = ()
    custody: tuple[Mapping[str, Any], ...] = ()
    receipts: tuple[Receipt, ...] = ()
    alerts: tuple[Mapping[str, Any], ...] = ()
    state: Mapping[str, Any] = field(default_factory=dict)
    actuation_enabled: bool = False

    def __post_init__(self) -> None:
        """Validate frame provenance and snapshot all public state."""
        _validate_cursor(self.frame_seq, self.state_revision, self.sim_time_s, self.wall_time_s)
        mode = DataSourceMode(self.mode)
        source = mode if self.data_source is None else DataSourceMode(self.data_source)
        if mode is not source:
            raise ValueError("Frame data source must match its execution mode")
        if mode is DataSourceMode.PHYSICAL_F3_DEFERRED and self.actuation_enabled:
            raise ValueError("Deferred F3 frames require disabled actuation")
        object.__setattr__(self, "mode", mode)
        object.__setattr__(self, "data_source", source)
        for name in (
            "source_provenance", "input_freshness", "kpis", "lines", "carriers", "stations",
            "custody", "receipts", "alerts", "algorithms", "state",
        ):
            object.__setattr__(self, name, freeze(getattr(self, name)))

    def to_dict(self) -> dict[str, Any]:
        """Return a detached frame for JSON serialization."""
        return plain(self)
