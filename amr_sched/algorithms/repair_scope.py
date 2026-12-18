"""Typed causal repair-scope models for joint production/transport recovery.

A repair scope fixes the exact wagons, jobs, agents, bays, SKUs, and rework
pairs affected by one observed fault.  Scope construction is pure and
deterministic so replaying a committed event prefix yields the same scope.
All serialized payloads reject non-finite numbers.
"""

from __future__ import annotations

import json
from collections import defaultdict, deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from math import isfinite
from types import MappingProxyType
from typing import Any, Literal

FAULT_KINDS = frozenset({
    "material_stockout",
    "bay_outage",
    "route_blockage",
    "agv_fault",
    "rework",
})
KNOWN_STAGES = frozenset({
    "disassembly",
    "bogie_disassemble",
    "bogie_core",
    "bogie_reassemble",
    "wheelset",
    "coupler",
    "brake_valve",
    "assembly",
})
REWORK_STAGES = frozenset({
    "bogie_disassemble",
    "bogie_core",
    "bogie_reassemble",
    "wheelset",
    "coupler",
    "brake_valve",
    "assembly",
})
TRANSPORT_REPAIR_ACTIONS = frozenset({"hold", "reassign", "preempt"})


def _finite_nonnegative(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be finite and nonnegative")
    result = float(value)
    if not isfinite(result) or result < 0.0:
        raise ValueError(f"{name} must be finite and nonnegative")
    return result


def _optional_int(value: Any, name: str) -> int | None:
    if value is None:
        return None
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a nonnegative integer or None")
    return value


def _optional_text(value: Any, name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonempty string or None")
    return value


def _get_field(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def canonical_repair_json(payload: Any) -> str:
    """Serialize a repair payload with sorted keys and finite numbers only."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)


@dataclass(frozen=True, slots=True)
class RepairFault:
    """One observed causal fault that opens a repair scope."""

    fault_id: str
    kind: Literal[
        "material_stockout", "bay_outage", "route_blockage", "agv_fault", "rework"
    ]
    detected_s: float
    wagon_id: int | None = None
    stage: str | None = None
    resource: str | None = None
    sku: str | None = None
    qty: int = 0
    severity: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.fault_id, str) or not self.fault_id.strip():
            raise ValueError("fault_id must be a nonempty string")
        if self.kind not in FAULT_KINDS:
            raise ValueError(f"Unknown fault kind: {self.kind!r}")
        object.__setattr__(
            self, "detected_s", _finite_nonnegative(self.detected_s, "detected_s")
        )
        object.__setattr__(self, "wagon_id", _optional_int(self.wagon_id, "wagon_id"))
        stage = _optional_text(self.stage, "stage")
        if stage is not None and stage not in KNOWN_STAGES:
            raise ValueError(f"Unknown stage: {stage!r}")
        object.__setattr__(self, "stage", stage)
        object.__setattr__(self, "resource", _optional_text(self.resource, "resource"))
        object.__setattr__(self, "sku", _optional_text(self.sku, "sku"))
        if type(self.qty) is not int or self.qty < 0:
            raise ValueError("qty must be a nonnegative integer")
        if type(self.severity) is not int or self.severity < 1:
            raise ValueError("severity must be a positive integer")
        if self.kind == "material_stockout" and self.sku is None:
            raise ValueError("material_stockout fault requires sku")
        if self.kind == "bay_outage" and (self.stage is None or self.resource is None):
            raise ValueError("bay_outage fault requires stage and resource (bay)")
        if self.kind == "route_blockage" and self.resource is None:
            raise ValueError("route_blockage fault requires resource")
        if self.kind == "agv_fault" and self.resource is None:
            raise ValueError("agv_fault fault requires resource (agent id)")
        if self.kind == "rework" and (self.wagon_id is None or self.stage is None):
            raise ValueError("rework fault requires wagon_id and stage")
        if self.kind == "rework" and self.stage not in REWORK_STAGES:
            raise ValueError(f"rework fault stage is not a reworkable stage: {self.stage!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "fault_id": self.fault_id,
            "kind": self.kind,
            "detected_s": self.detected_s,
            "wagon_id": self.wagon_id,
            "stage": self.stage,
            "resource": self.resource,
            "sku": self.sku,
            "qty": self.qty,
            "severity": self.severity,
        }


@dataclass(frozen=True, slots=True)
class RepairScope:
    """Immutable causal closure of one fault over process, WMS, and transport."""

    fault_id: str
    kind: str
    detected_s: float
    onset_s: float
    deadline_s: float
    material_wagons: frozenset[int] = frozenset()
    affected_wagons: frozenset[int] = frozenset()
    affected_jobs: frozenset[int] = frozenset()
    transport_agents: frozenset[int] = frozenset()
    faulted_agents: frozenset[int] = frozenset()
    blocked_bays: frozenset[tuple[str, str]] = frozenset()
    depleted_skus: frozenset[str] = frozenset()
    rework_pairs: frozenset[tuple[int, str]] = frozenset()
    note: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.fault_id, str) or not self.fault_id.strip():
            raise ValueError("fault_id must be a nonempty string")
        if self.kind not in FAULT_KINDS:
            raise ValueError(f"Unknown fault kind: {self.kind!r}")
        for name in ("detected_s", "onset_s", "deadline_s"):
            object.__setattr__(
                self, name, _finite_nonnegative(getattr(self, name), name)
            )
        if self.deadline_s < self.onset_s:
            raise ValueError("deadline_s must be >= onset_s")
        for name in ("material_wagons", "affected_wagons", "transport_agents", "faulted_agents"):
            values = getattr(self, name)
            if not isinstance(values, frozenset) or any(
                type(v) is not int or v < 0 for v in values
            ):
                raise ValueError(f"{name} must be a frozenset of nonnegative integers")
        if not isinstance(self.affected_jobs, frozenset) or any(
            type(v) is not int or v < 0 for v in self.affected_jobs
        ):
            raise ValueError("affected_jobs must be a frozenset of nonnegative integers")
        if not isinstance(self.blocked_bays, frozenset) or any(
            not isinstance(pair, tuple) or len(pair) != 2
            or pair[0] not in KNOWN_STAGES
            or not isinstance(pair[1], str) or not pair[1].strip()
            for pair in self.blocked_bays
        ):
            raise ValueError("blocked_bays must contain (known_stage, nonempty_bay) tuples")
        if not isinstance(self.depleted_skus, frozenset) or any(
            not isinstance(sku, str) or not sku.strip() for sku in self.depleted_skus
        ):
            raise ValueError("depleted_skus must be a frozenset of nonempty strings")
        if not isinstance(self.rework_pairs, frozenset) or any(
            not isinstance(pair, tuple) or len(pair) != 2
            or type(pair[0]) is not int or pair[0] < 0
            or pair[1] not in REWORK_STAGES
            for pair in self.rework_pairs
        ):
            raise ValueError("rework_pairs must contain (wagon_id, rework_stage) tuples")
        if not isinstance(self.note, str):
            raise ValueError("note must be a string")

    def to_dict(self) -> dict[str, Any]:
        return {
            "fault_id": self.fault_id,
            "kind": self.kind,
            "detected_s": self.detected_s,
            "onset_s": self.onset_s,
            "deadline_s": self.deadline_s,
            "material_wagons": sorted(self.material_wagons),
            "affected_wagons": sorted(self.affected_wagons),
            "affected_jobs": sorted(self.affected_jobs),
            "transport_agents": sorted(self.transport_agents),
            "faulted_agents": sorted(self.faulted_agents),
            "blocked_bays": [list(pair) for pair in sorted(self.blocked_bays)],
            "depleted_skus": sorted(self.depleted_skus),
            "rework_pairs": [list(pair) for pair in sorted(self.rework_pairs)],
            "note": self.note,
        }


@dataclass(frozen=True, slots=True)
class TransportRepairAction:
    """One transport-side repair decision for a job in the repair scope."""

    job_id: int
    action: Literal["hold", "reassign", "preempt"]
    agent_id: int | None = None
    reason: str = ""

    def __post_init__(self) -> None:
        if type(self.job_id) is not int or self.job_id < 0:
            raise ValueError("job_id must be a nonnegative integer")
        if self.action not in TRANSPORT_REPAIR_ACTIONS:
            raise ValueError(f"Unknown transport repair action: {self.action!r}")
        object.__setattr__(self, "agent_id", _optional_int(self.agent_id, "agent_id"))
        if self.action == "reassign" and self.agent_id is None:
            raise ValueError("reassign requires a nonnegative target agent_id")
        if not isinstance(self.reason, str):
            raise ValueError("reason must be a string")

    def to_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "action": self.action,
            "agent_id": self.agent_id,
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class JointRepairProposal:
    """One atomic proposal combining WIP/material and transport repair."""

    fault_id: str
    generation: int
    base_revision: int
    wagon_holds: Mapping[int, bool] = field(default_factory=dict)
    transport_actions: tuple[TransportRepairAction, ...] = ()
    bay_quarantine: frozenset[tuple[str, str]] = frozenset()
    operations_to_start: tuple[tuple[int, str, str, bool], ...] = ()
    recheck_required: frozenset[tuple[int, str]] = frozenset()
    expected_reworks: int = 0
    note: str = ""
    resolution: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.fault_id, str) or not self.fault_id.strip():
            raise ValueError("fault_id must be a nonempty string")
        if type(self.resolution) is not bool:
            raise ValueError("resolution must be bool")
        if type(self.generation) is not int or self.generation < 0:
            raise ValueError("generation must be a nonnegative integer")
        if type(self.base_revision) is not int or self.base_revision < 0:
            raise ValueError("base_revision must be a nonnegative integer")
        if not isinstance(self.wagon_holds, Mapping):
            raise ValueError("wagon_holds must be a mapping")
        holds: dict[int, bool] = {}
        for wagon_id, held in self.wagon_holds.items():
            if type(wagon_id) is not int or wagon_id < 0:
                raise ValueError("wagon_holds keys must be nonnegative integers")
            if type(held) is not bool:
                raise ValueError("wagon_holds values must be bool")
            holds[wagon_id] = held
        object.__setattr__(self, "wagon_holds", MappingProxyType(holds))
        if not isinstance(self.transport_actions, tuple) or any(
            not isinstance(action, TransportRepairAction)
            for action in self.transport_actions
        ):
            raise ValueError("transport_actions must be a tuple of TransportRepairAction")
        if not isinstance(self.bay_quarantine, frozenset) or any(
            not isinstance(pair, tuple) or len(pair) != 2
            or pair[0] not in KNOWN_STAGES
            or not isinstance(pair[1], str) or not pair[1].strip()
            for pair in self.bay_quarantine
        ):
            raise ValueError("bay_quarantine must contain (known_stage, nonempty_bay) tuples")
        if not isinstance(self.operations_to_start, tuple) or any(
            not isinstance(row, tuple) or len(row) != 4
            or type(row[0]) is not int or row[0] < 0
            or row[1] not in KNOWN_STAGES
            or not isinstance(row[2], str) or not row[2].strip()
            or type(row[3]) is not bool
            for row in self.operations_to_start
        ):
            raise ValueError(
                "operations_to_start entries must be (wagon_id, stage, bay, predecessors_satisfied)"
            )
        if not isinstance(self.recheck_required, frozenset) or any(
            not isinstance(pair, tuple) or len(pair) != 2
            or type(pair[0]) is not int or pair[0] < 0
            or pair[1] not in REWORK_STAGES
            for pair in self.recheck_required
        ):
            raise ValueError("recheck_required must contain (wagon_id, rework_stage) tuples")
        if type(self.expected_reworks) is not int or self.expected_reworks < 0:
            raise ValueError("expected_reworks must be a nonnegative integer")
        if not isinstance(self.note, str):
            raise ValueError("note must be a string")

    def to_dict(self) -> dict[str, Any]:
        return {
            "fault_id": self.fault_id,
            "generation": self.generation,
            "base_revision": self.base_revision,
            "wagon_holds": {
                str(wagon_id): bool(held)
                for wagon_id, held in sorted(self.wagon_holds.items())
            },
            "transport_actions": [action.to_dict() for action in self.transport_actions],
            "bay_quarantine": [list(pair) for pair in sorted(self.bay_quarantine)],
            "operations_to_start": [
                [wagon_id, stage, bay, predecessors_satisfied]
                for wagon_id, stage, bay, predecessors_satisfied in self.operations_to_start
            ],
            "recheck_required": [list(pair) for pair in sorted(self.recheck_required)],
            "expected_reworks": self.expected_reworks,
            "note": self.note,
            "resolution": self.resolution,
        }


def _parse_agent_id(resource: str, visible_agents: Iterable[Any]) -> int | None:
    if resource.isdigit():
        return int(resource)
    for agent in visible_agents:
        agent_id = _optional_int(_get_field(agent, "agent_id", _get_field(agent, "id")), "agent_id")
        label = _get_field(agent, "resource")
        if agent_id is not None and label is not None and str(label) == resource:
            return agent_id
    return None


def _dependency_closure(
    seeds: Iterable[int],
    dependencies: Mapping[int, Iterable[int]],
) -> set[int]:
    adjacency: dict[int, set[int]] = defaultdict(set)
    for upstream, downstream in dependencies.items():
        if type(upstream) is not int or upstream < 0:
            raise ValueError("dependency keys must be nonnegative integers")
        for child in downstream:
            if type(child) is not int or child < 0:
                raise ValueError("dependency targets must be nonnegative integers")
            adjacency[upstream].add(child)
    closure = set(seeds)
    queue = deque(sorted(closure))
    while queue:
        current = queue.popleft()
        for nxt in sorted(adjacency.get(current, ())):
            if nxt not in closure:
                closure.add(nxt)
                queue.append(nxt)
    return closure


def _norm_job(job: Any) -> dict[str, Any]:
    job_id = _optional_int(_get_field(job, "job_id", _get_field(job, "id")), "job_id")
    if job_id is None:
        raise ValueError("visible job requires a nonnegative job_id")
    return {
        "job_id": job_id,
        "wagon_id": _optional_int(_get_field(job, "wagon_id"), "wagon_id"),
        "agent_id": _optional_int(_get_field(job, "agent_id"), "agent_id"),
        "phase": _get_field(job, "phase", ""),
        "component": _get_field(job, "component"),
        "sku": _get_field(job, "sku"),
        "target_subline": _get_field(job, "target_subline"),
        "origin": _get_field(job, "origin"),
        "destination": _get_field(job, "destination"),
        "resource": _get_field(job, "resource"),
    }


def build_repair_scope(
    fault: RepairFault,
    *,
    dependencies: Mapping[int, Iterable[int]] | None = None,
    rework_pairs: Iterable[tuple[int, str]] = (),
    visible_jobs: Iterable[Any] = (),
    visible_agents: Iterable[Any] = (),
    horizon_s: float = 86400.0,
    recovery_window_s: float = 3600.0,
) -> RepairScope:
    """Derive the deterministic causal repair scope for one fault."""
    if not isinstance(fault, RepairFault):
        raise ValueError("fault must be a RepairFault")
    horizon = _finite_nonnegative(horizon_s, "horizon_s")
    if horizon <= 0.0:
        raise ValueError("horizon_s must be positive")
    window = _finite_nonnegative(recovery_window_s, "recovery_window_s")
    if fault.detected_s > horizon:
        raise ValueError("horizon_s must be >= fault.detected_s")
    deps = dependencies or {}
    agents = list(visible_agents)
    jobs = [_norm_job(job) for job in visible_jobs]

    explicit_rework: set[tuple[int, str]] = set()
    rework_seeds: set[int] = set()
    for pair in rework_pairs:
        if (
            not isinstance(pair, tuple) or len(pair) != 2
            or type(pair[0]) is not int or pair[0] < 0 or pair[1] not in REWORK_STAGES
        ):
            raise ValueError("rework_pairs entries must be (wagon_id, rework_stage)")
        explicit_rework.add(pair)
        rework_seeds.add(pair[0])

    depleted_skus: set[str] = set()
    blocked_bays: set[tuple[str, str]] = set()
    material_wagons: set[int] = set()
    seed_wagons: set[int] = set()
    transport_agents: set[int] = set()
    faulted_agents: set[int] = set()
    matched_job_ids: set[int] = set()

    if fault.wagon_id is not None:
        seed_wagons.add(fault.wagon_id)
    seed_wagons.update(rework_seeds)

    if fault.kind == "material_stockout":
        if fault.sku is not None:
            depleted_skus.add(fault.sku)
        if fault.wagon_id is not None:
            material_wagons.add(fault.wagon_id)
        for job in jobs:
            if job["sku"] == fault.sku or job["wagon_id"] in material_wagons:
                matched_job_ids.add(job["job_id"])
                if job["wagon_id"] is not None:
                    material_wagons.add(job["wagon_id"])
                    seed_wagons.add(job["wagon_id"])
    elif fault.kind == "bay_outage":
        blocked_bays.add((fault.stage, fault.resource))
        for job in jobs:
            if fault.resource in {job["origin"], job["destination"]}:
                matched_job_ids.add(job["job_id"])
                if job["wagon_id"] is not None:
                    seed_wagons.add(job["wagon_id"])
    elif fault.kind == "route_blockage":
        for job in jobs:
            metadata_values = {
                str(job["origin"]) if job["origin"] is not None else None,
                str(job["destination"]) if job["destination"] is not None else None,
                str(job["resource"]) if job["resource"] is not None else None,
            }
            if fault.resource in metadata_values:
                matched_job_ids.add(job["job_id"])
                if job["wagon_id"] is not None:
                    seed_wagons.add(job["wagon_id"])
    elif fault.kind == "agv_fault":
        jobs_by_id = {job["job_id"]: job for job in jobs}
        fault_agent = _parse_agent_id(fault.resource, agents)
        if fault_agent is not None:
            transport_agents.add(fault_agent)
            faulted_agents.add(fault_agent)
        for job in jobs:
            if fault_agent is not None and job["agent_id"] == fault_agent:
                matched_job_ids.add(job["job_id"])
                if job["wagon_id"] is not None:
                    seed_wagons.add(job["wagon_id"])
        for agent in agents:
            agent_id = _optional_int(
                _get_field(agent, "agent_id", _get_field(agent, "id")), "agent_id"
            )
            job_id = _optional_int(_get_field(agent, "job_id"), "job_id")
            if (
                fault_agent is not None and agent_id == fault_agent
                and job_id is not None
            ):
                matched_job_ids.add(job_id)
                job = jobs_by_id.get(job_id)
                if job is not None and job["wagon_id"] is not None:
                    seed_wagons.add(job["wagon_id"])
    elif fault.kind == "rework":
        if fault.wagon_id is not None and fault.stage is not None:
            explicit_rework.add((fault.wagon_id, fault.stage))

    affected_wagons = _dependency_closure(seed_wagons, deps)

    affected_jobs = set(matched_job_ids)
    for job in jobs:
        job_id = job["job_id"]
        if job_id in affected_jobs:
            continue
        if (
            job["wagon_id"] in affected_wagons
            or (job["sku"] is not None and job["sku"] in depleted_skus)
        ):
            affected_jobs.add(job_id)

    for job in jobs:
        if job["job_id"] in affected_jobs and job["agent_id"] is not None:
            transport_agents.add(job["agent_id"])
    for agent in agents:
        job_id = _optional_int(_get_field(agent, "job_id"), "job_id")
        agent_id = _optional_int(
            _get_field(agent, "agent_id", _get_field(agent, "id")), "agent_id"
        )
        if job_id in affected_jobs and agent_id is not None:
            transport_agents.add(agent_id)

    deadline = min(horizon, fault.detected_s + window)
    if deadline < fault.detected_s:
        deadline = fault.detected_s
    return RepairScope(
        fault_id=fault.fault_id,
        kind=fault.kind,
        detected_s=fault.detected_s,
        onset_s=fault.detected_s,
        deadline_s=deadline,
        material_wagons=frozenset(material_wagons),
        affected_wagons=frozenset(affected_wagons),
        affected_jobs=frozenset(affected_jobs),
        transport_agents=frozenset(transport_agents),
        faulted_agents=frozenset(faulted_agents),
        blocked_bays=frozenset(blocked_bays),
        depleted_skus=frozenset(depleted_skus),
        rework_pairs=frozenset(explicit_rework),
        note=fault.kind,
    )


__all__ = (
    "FAULT_KINDS",
    "KNOWN_STAGES",
    "REWORK_STAGES",
    "TRANSPORT_REPAIR_ACTIONS",
    "JointRepairProposal",
    "RepairFault",
    "RepairScope",
    "TransportRepairAction",
    "build_repair_scope",
    "canonical_repair_json",
)
