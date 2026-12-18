"""Single-writer joint fault recovery with independent verification and rollback.

The core owns one serialized repair state per active fault.  A proposal must
pass the independent :mod:`amr_sched.algorithms.repair_verifier` before the
core mutates WIP holds, bay quarantine, transport assignments, or recheck
requirements.  Any commit failure restores the exact pre-proposal snapshot.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from math import isfinite
from typing import Any

from amr_sched.algorithms.repair_scope import (
    JointRepairProposal,
    RepairFault,
    RepairScope,
    build_repair_scope,
    canonical_repair_json,
)
from amr_sched.algorithms.repair_verifier import (
    RepairVerification,
    verify_joint_repair_proposal,
)

_KNOWN_STAGE_VALUES = frozenset({
    "disassembly", "bogie_disassemble", "bogie_core", "bogie_reassemble",
    "wheelset", "coupler", "brake_valve", "assembly",
})


def _restore_scope(payload: Mapping[str, Any] | None) -> RepairScope | None:
    if payload is None:
        return None
    if not isinstance(payload, Mapping):
        raise ValueError("active_scope snapshot must be a mapping or None")
    return RepairScope(
        fault_id=str(payload["fault_id"]),
        kind=str(payload["kind"]),
        detected_s=float(payload["detected_s"]),
        onset_s=float(payload["onset_s"]),
        deadline_s=float(payload["deadline_s"]),
        material_wagons=frozenset(int(v) for v in payload.get("material_wagons", ())),
        affected_wagons=frozenset(int(v) for v in payload.get("affected_wagons", ())),
        affected_jobs=frozenset(int(v) for v in payload.get("affected_jobs", ())),
        transport_agents=frozenset(int(v) for v in payload.get("transport_agents", ())),
        faulted_agents=frozenset(int(v) for v in payload.get("faulted_agents", ())),
        blocked_bays=frozenset((str(pair[0]), str(pair[1])) for pair in payload.get("blocked_bays", ())),
        depleted_skus=frozenset(str(v) for v in payload.get("depleted_skus", ())),
        rework_pairs=frozenset((int(pair[0]), str(pair[1])) for pair in payload.get("rework_pairs", ())),
        note=str(payload.get("note", "")),
    )


@dataclass
class JointRepairState:
    """Mutable single-writer repair state owned exclusively by JointRepairCore."""

    revision: int = 0
    generation: int = 0
    active_scope: RepairScope | None = None
    wagon_holds: dict[int, bool] = field(default_factory=dict)
    bay_quarantine: set[tuple[str, str]] = field(default_factory=set)
    transport_assignments: dict[int, dict[str, Any]] = field(default_factory=dict)
    recheck_queue: set[tuple[int, str]] = field(default_factory=set)
    expected_reworks: int = 0

    def to_dict(self) -> dict[str, Any]:
        assignments = {}
        for job_id in sorted(self.transport_assignments):
            row = self.transport_assignments[job_id]
            assignments[str(job_id)] = {
                key: row.get(key)
                for key in ("job_id", "action", "agent_id", "reason", "commitment_tier")
            }
        return {
            "revision": self.revision,
            "generation": self.generation,
            "active_scope": self.active_scope.to_dict() if self.active_scope is not None else None,
            "wagon_holds": {
                str(wagon_id): bool(held)
                for wagon_id, held in sorted(self.wagon_holds.items())
            },
            "bay_quarantine": [list(pair) for pair in sorted(self.bay_quarantine)],
            "transport_assignments": assignments,
            "recheck_queue": [list(pair) for pair in sorted(self.recheck_queue)],
            "expected_reworks": int(self.expected_reworks),
        }

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Restore state from a detached canonical snapshot."""
        if not isinstance(payload, Mapping):
            raise ValueError("state snapshot must be a mapping")
        revision = payload.get("revision")
        generation = payload.get("generation")
        if type(revision) is not int or revision < 0:
            raise ValueError("state revision must be a nonnegative integer")
        if type(generation) is not int or generation < 0:
            raise ValueError("state generation must be a nonnegative integer")
        holds = payload.get("wagon_holds", {})
        if not isinstance(holds, Mapping):
            raise ValueError("wagon_holds snapshot must be a mapping")
        restored_holds = {}
        for key, value in holds.items():
            wagon_id = int(key)
            if wagon_id < 0 or type(value) is not bool:
                raise ValueError("wagon_holds snapshot contains invalid entries")
            restored_holds[wagon_id] = value
        quarantine = set()
        for pair in payload.get("bay_quarantine", ()):
            if (
                not isinstance(pair, (list, tuple)) or len(pair) != 2
                or str(pair[0]) not in _KNOWN_STAGE_VALUES
                or not str(pair[1]).strip()
            ):
                raise ValueError("bay_quarantine snapshot contains invalid bay pairs")
            quarantine.add((str(pair[0]), str(pair[1])))
        assignments = {}
        raw_assignments = payload.get("transport_assignments", {})
        if not isinstance(raw_assignments, Mapping):
            raise ValueError("transport_assignments snapshot must be a mapping")
        for key, row in raw_assignments.items():
            if not isinstance(row, Mapping):
                raise ValueError("transport_assignments snapshot values must be mappings")
            job_id = int(key)
            if job_id < 0:
                raise ValueError("transport_assignments job id must be nonnegative")
            assignments[job_id] = {
                "job_id": job_id,
                "action": row.get("action"),
                "agent_id": (
                    None if row.get("agent_id") is None else int(row["agent_id"])
                ),
                "reason": str(row.get("reason") or ""),
                "commitment_tier": str(row.get("commitment_tier") or "uncommitted"),
            }
        recheck = set()
        for pair in payload.get("recheck_queue", ()):
            if (
                not isinstance(pair, (list, tuple)) or len(pair) != 2
                or int(pair[0]) < 0 or str(pair[1]) not in _KNOWN_STAGE_VALUES
            ):
                raise ValueError("recheck_queue snapshot contains invalid pairs")
            recheck.add((int(pair[0]), str(pair[1])))
        expected = payload.get("expected_reworks", 0)
        if type(expected) is not int or expected < 0:
            raise ValueError("expected_reworks snapshot must be a nonnegative integer")
        self.revision = revision
        self.generation = generation
        self.active_scope = _restore_scope(payload.get("active_scope"))
        self.wagon_holds = restored_holds
        self.bay_quarantine = quarantine
        self.transport_assignments = assignments
        self.recheck_queue = recheck
        self.expected_reworks = expected


class JointRepairCore:
    """Single-writer coordinator for verified joint production/transport repair."""

    def __init__(
        self,
        *,
        horizon_s: float = 86400.0,
        recovery_window_s: float = 3600.0,
        max_audit: int = 1024,
    ) -> None:
        if isinstance(horizon_s, bool) or not isinstance(horizon_s, (int, float)):
            raise ValueError("horizon_s must be finite and positive")
        if not isfinite(float(horizon_s)) or float(horizon_s) <= 0.0:
            raise ValueError("horizon_s must be finite and positive")
        if isinstance(recovery_window_s, bool) or not isinstance(
            recovery_window_s, (int, float)
        ):
            raise ValueError("recovery_window_s must be finite and nonnegative")
        if not isfinite(float(recovery_window_s)) or float(recovery_window_s) < 0.0:
            raise ValueError("recovery_window_s must be finite and nonnegative")
        if type(max_audit) is not int or max_audit < 1:
            raise ValueError("max_audit must be a positive integer")
        self.horizon_s = float(horizon_s)
        self.recovery_window_s = float(recovery_window_s)
        self.max_audit = max_audit
        self.state = JointRepairState()
        self.audit: list[dict[str, Any]] = []
        self.dropped_audit_count = 0

    @property
    def generation(self) -> int:
        return self.state.generation

    @property
    def revision(self) -> int:
        return self.state.revision

    def _record_audit(self, entry: dict[str, Any]) -> None:
        row = {"seq": len(self.audit) + 1 + self.dropped_audit_count, **entry}
        canonical_repair_json(row)
        self.audit.append(row)
        if len(self.audit) > self.max_audit:
            drop = len(self.audit) - self.max_audit
            del self.audit[:drop]
            self.dropped_audit_count += drop

    def register_fault(
        self,
        fault: RepairFault,
        *,
        dependencies: Mapping[int, Iterable[int]] | None = None,
        rework_pairs: Iterable[tuple[int, str]] = (),
        visible_jobs: Iterable[Any] = (),
        visible_agents: Iterable[Any] = (),
    ) -> RepairScope:
        """Open a new fault scope and advance the single-writer generation."""
        scope = build_repair_scope(
            fault,
            dependencies=dependencies,
            rework_pairs=rework_pairs,
            visible_jobs=visible_jobs,
            visible_agents=visible_agents,
            horizon_s=self.horizon_s,
            recovery_window_s=self.recovery_window_s,
        )
        self.state.generation += 1
        self.state.active_scope = scope
        self._record_audit({
            "op": "register_fault",
            "accepted": True,
            "fault_id": scope.fault_id,
            "generation": self.state.generation,
            "revision": self.state.revision,
            "scope": scope.to_dict(),
        })
        return scope

    def _commit_proposal(
        self,
        proposal: JointRepairProposal,
        base_assignments: dict[int, dict[str, Any]],
    ) -> None:
        assignments = deepcopy(base_assignments)
        for action in proposal.transport_actions:
            if action.action == "hold":
                agent_id = None
            else:
                agent_id = action.agent_id
            assignments[action.job_id] = {
                "job_id": action.job_id,
                "action": action.action,
                "agent_id": agent_id,
                "reason": action.reason,
                "commitment_tier": "uncommitted",
            }
        self.state.transport_assignments = assignments
        for wagon_id, held in proposal.wagon_holds.items():
            self.state.wagon_holds[int(wagon_id)] = bool(held)
        self.state.bay_quarantine = set(proposal.bay_quarantine)
        self.state.recheck_queue = (
            set(self.state.recheck_queue) | set(proposal.recheck_required)
        )
        self.state.expected_reworks = max(
            self.state.expected_reworks, int(proposal.expected_reworks)
        )
        self.state.revision += 1

    def apply_proposal(
        self,
        proposal: JointRepairProposal,
        *,
        current_assignments: Mapping[int, Mapping[str, Any]] | None = None,
        locked_bays: Any = (),
    ) -> RepairVerification:
        """Verify and atomically commit a proposal, or leave state untouched."""
        if not isinstance(proposal, JointRepairProposal):
            raise TypeError("proposal must be a JointRepairProposal")
        scope = self.state.active_scope
        if scope is None:
            verification = RepairVerification(
                accepted=False,
                fault_id=proposal.fault_id,
                generation=proposal.generation,
                reason_codes=("NO_ACTIVE_SCOPE",),
                violations=("NO_ACTIVE_SCOPE: register a fault before applying repair",),
            )
            self._record_audit({
                "op": "apply_proposal",
                "accepted": False,
                "fault_id": proposal.fault_id,
                "generation": proposal.generation,
                "revision_before": self.state.revision,
                "revision_after": self.state.revision,
                "reason_codes": ["NO_ACTIVE_SCOPE"],
                "violations": list(verification.violations),
                "proposal": proposal.to_dict(),
            })
            return verification

        if current_assignments is None:
            assignments = deepcopy(self.state.transport_assignments)
        else:
            assignments = {}
            for job_id, row in current_assignments.items():
                if type(job_id) is not int or job_id < 0 or not isinstance(row, Mapping):
                    raise ValueError("current_assignments must map nonnegative int to mapping")
                assignments[job_id] = dict(row)

        verification = verify_joint_repair_proposal(
            proposal,
            scope,
            current_generation=self.state.generation,
            current_revision=self.state.revision,
            current_assignments=assignments,
            current_quarantine=self.state.bay_quarantine,
            locked_bays=locked_bays,
        )
        before_revision = self.state.revision
        if not verification.accepted:
            self._record_audit({
                "op": "apply_proposal",
                "accepted": False,
                "fault_id": proposal.fault_id,
                "generation": proposal.generation,
                "revision_before": before_revision,
                "revision_after": self.state.revision,
                "reason_codes": list(verification.reason_codes),
                "violations": list(verification.violations),
                "proposal": proposal.to_dict(),
            })
            return verification

        rollback = self.state.to_dict()
        try:
            self._commit_proposal(proposal, assignments)
        except Exception as exc:
            self.state.restore(rollback)
            self._record_audit({
                "op": "apply_proposal",
                "accepted": False,
                "rolled_back": True,
                "fault_id": proposal.fault_id,
                "generation": proposal.generation,
                "revision_before": before_revision,
                "revision_after": self.state.revision,
                "error": f"{type(exc).__name__}: {exc}",
                "proposal": proposal.to_dict(),
            })
            raise RuntimeError(f"joint repair commit rolled back: {exc}") from exc

        self._record_audit({
            "op": "apply_proposal",
            "accepted": True,
            "fault_id": proposal.fault_id,
            "generation": proposal.generation,
            "revision_before": before_revision,
            "revision_after": self.state.revision,
            "reason_codes": [],
            "violations": [],
            "proposal": proposal.to_dict(),
        })
        return verification

    def snapshot(self) -> dict[str, Any]:
        """Return a detached, JSON-safe checkpoint of state and audit history."""
        payload = {
            "state": self.state.to_dict(),
            "audit": deepcopy(self.audit),
            "dropped_audit_count": self.dropped_audit_count,
        }
        canonical_repair_json(payload)
        return payload

    def restore(self, payload: Mapping[str, Any]) -> None:
        """Restore state and audit history from a snapshot."""
        if not isinstance(payload, Mapping):
            raise ValueError("snapshot must be a mapping")
        state_payload = payload.get("state")
        if not isinstance(state_payload, Mapping):
            raise ValueError("snapshot requires a state mapping")
        audit = payload.get("audit", [])
        if not isinstance(audit, list):
            raise ValueError("snapshot audit must be a list")
        dropped = payload.get("dropped_audit_count", 0)
        if type(dropped) is not int or dropped < 0:
            raise ValueError("snapshot dropped_audit_count must be a nonnegative integer")
        restored_state = JointRepairState()
        restored_state.restore(state_payload)
        self.state = restored_state
        self.audit = deepcopy(list(audit))
        self.dropped_audit_count = dropped

    def audit_log(self) -> list[dict[str, Any]]:
        """Return detached audit entries in commit order."""
        return deepcopy(self.audit)


__all__ = (
    "JointRepairCore",
    "JointRepairState",
)
