"""Public session, engine, scenario, and projection contracts for the unified runtime."""

from amr_sched.algorithms.bottleneck_capex import SizingAssumptions

from .algorithm_registry import AlgorithmRegistry
from .clock import ClockCheckpoint, ScheduledEvent, ScheduledInput, VirtualClock
from .custody import Custody as WorkpieceCustody
from .custody import CustodyCheckpoint, CustodyError, CustodyStore
from .models import (
    SCHEMA_VERSION,
    AlgorithmProvenance,
    AssignedUnit,
    AttemptId,
    BayId,
    CarrierId,
    ContractStage,
    CustodyChange,
    DataSourceMode,
    FrameEnvelope,
    HolderId,
    JobId,
    KittingMode,
    LineId,
    ObservationEnvelope,
    Receipt,
    ReceiptId,
    ReceiptStage,
    SessionId,
    StageId,
    StationId,
    UnitId,
    WorkpieceId,
    freeze,
    plain,
)
from .presets import MODEL_PRESETS, describe_presets, resolve_preset
from .projections import (
    Projection, RevisionMismatch, project_capex_baseline, project_gantt, project_kitting, project_shift_takt,
)
from .rf_mars_engine import EngineCheckpoint, RFMarsEngine
from .scenario_loader import ScenarioSpec, list_scenarios, load_scenario
from .session import AlgorithmResolver, SessionCheckpoint, UnifiedSession
from .shift_takt import BayQueue, CriticalPath, ShiftCalendar, ShiftKPIs, WagonSlack, aggregate, critical_path, wagon_slack
from .six_graph_validator import SixGraphAuditReport, validate_runtime_bundle, validate_scenario
from .whole_line_adapter import WholeLineAdapter, WholeLineCheckpoint

__all__ = [
    'SCHEMA_VERSION',
    'AlgorithmProvenance',
    'AlgorithmRegistry',
    'SizingAssumptions',
    'AssignedUnit',
    'AttemptId',
    'BayId',
    'CarrierId',
    'ClockCheckpoint',
    'ContractStage',
    'CustodyChange',
    'CustodyCheckpoint',
    'CustodyError',
    'CustodyStore',
    'DataSourceMode',
    'FrameEnvelope',
    'HolderId',
    'JobId',
    'KittingMode',
    'LineId',
    'ObservationEnvelope',
    'Receipt',
    'ReceiptId',
    'ReceiptStage',
    'ScenarioSpec',
    'ScheduledEvent',
    'ScheduledInput',
    'SessionId',
    'StageId',
    'StationId',
    'UnitId',
    'VirtualClock',
    'MODEL_PRESETS',
    'resolve_preset',
    'describe_presets',
    'WorkpieceCustody',
    'WorkpieceId',
    'freeze',
    'list_scenarios',
    'load_scenario',
    'plain',
    'AlgorithmResolver',
    'BayQueue',
    'CriticalPath',
    'EngineCheckpoint',
    'Projection',
    'RevisionMismatch',
    'RFMarsEngine',
    'SessionCheckpoint',
    'ShiftCalendar',
    'ShiftKPIs',
    'SixGraphAuditReport',
    'UnifiedSession',
    'WagonSlack',
    'WholeLineAdapter',
    'WholeLineCheckpoint',
    'aggregate',
    'critical_path',
    'project_capex_baseline',
    'project_gantt',
    'project_kitting',
    'project_shift_takt',
    'validate_runtime_bundle',
    'validate_scenario',
    'wagon_slack',
]
