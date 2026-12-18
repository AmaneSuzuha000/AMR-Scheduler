"""Independent verification for joint repair proposals before commit.

The verifier never mutates coordinator or engine state.  It checks proposal
freshness, WIP/material holds, locked-bay and predecessor constraints,
commitment-guard tiers, affected-job coverage, and expected reworks.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .repair_scope import (
    KNOWN_STAGES,
    JointRepairProposal,
    RepairScope,
    TransportRepairAction,
)

COMMITMENT_TIERS = frozenset({"uncommitted", "soft", "hard", "irrevocable"})
HARD_COMMITMENT_TIERS = frozenset({"hard", "irrevocable"})


@dataclass(frozen=True, slots=True)
class RepairVerification:
    """Fail-closed result of independent repair verification."""

    accepted: bool
    fault_id: str
    generation: int
    reason_codes: tuple[str, ...] = ()
    violations: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "accepted": self.accepted,
            "fault_id": self.fault_id,
            "generation": self.generation,
            "reason_codes": list(self.reason_codes),
            "violations": list(self.violations),
        }


def _normalize_bays(
    values: Any, name: str,
) -> frozenset[tuple[str, str]]:
    if values is None:
        return frozenset()
    result: set[tuple[str, str]] = set()
    for pair in values:
        if (
            not isinstance(pair, tuple) or len(pair) != 2
            or pair[0] not in KNOWN_STAGES
            or not isinstance(pair[1], str) or not pair[1].strip()
        ):
            raise ValueError(f"{name} must contain (known_stage, nonempty_bay) tuples")
        result.add((pair[0], pair[1]))
    return frozenset(result)


def verify_joint_repair_proposal(
    proposal: JointRepairProposal,
    scope: RepairScope,
    *,
    current_generation: int,
    current_revision: int,
    current_assignments: Mapping[int, Mapping[str, Any]] | None = None,
    current_quarantine: Any = (),
    locked_bays: Any = (),
) -> RepairVerification:
    """Verify a proposal against its scope and current single-writer state."""
    if not isinstance(proposal, JointRepairProposal):
        raise TypeError("proposal must be a JointRepairProposal")
    if not isinstance(scope, RepairScope):
        raise TypeError("scope must be a RepairScope")
    if type(current_generation) is not int or current_generation < 0:
        raise ValueError("current_generation must be a nonnegative integer")
    if type(current_revision) is not int or current_revision < 0:
        raise ValueError("current_revision must be a nonnegative integer")

    assignments: dict[int, Mapping[str, Any]] = {}
    for raw_job_id, row in (current_assignments or {}).items():
        if type(raw_job_id) is not int or raw_job_id < 0:
            raise ValueError("current_assignments keys must be nonnegative integers")
        if not isinstance(row, Mapping):
            raise ValueError("current_assignments values must be mappings")
        assignments[raw_job_id] = row
    existing_quarantine = _normalize_bays(current_quarantine, "current_quarantine")
    hard_lock_bays = _normalize_bays(locked_bays, "locked_bays")

    codes: list[str] = []
    details: list[str] = []

    def fail(code: str, detail: str) -> None:
        codes.append(code)
        details.append(f"{code}: {detail}")

    if proposal.fault_id != scope.fault_id:
        fail("STALE_FAULT_MISMATCH", f"proposal={proposal.fault_id} scope={scope.fault_id}")
    if proposal.generation != current_generation:
        fail("STALE_GENERATION", f"proposal={proposal.generation} current={current_generation}")
    if proposal.base_revision != current_revision:
        fail("STALE_REVISION", f"proposal={proposal.base_revision} current={current_revision}")

    required_holds = set(scope.affected_wagons) | set(scope.material_wagons)
    if proposal.resolution:
        for wagon_id in sorted(required_holds):
            if wagon_id not in proposal.wagon_holds:
                fail("MISSING_RESOLUTION_HOLD_STATE", f"wagon={wagon_id}")
            elif proposal.wagon_holds[wagon_id] is True:
                fail("RESOLUTION_WAGON_STILL_HELD", f"wagon={wagon_id}")
        required_quarantine = set(hard_lock_bays)
        for stage, bay in sorted(required_quarantine):
            if (stage, bay) not in proposal.bay_quarantine:
                fail("MISSING_BAY_QUARANTINE", f"stage={stage} bay={bay}")
    else:
        for wagon_id in sorted(required_holds):
            if proposal.wagon_holds.get(wagon_id) is not True:
                fail("MISSING_WIP_HOLD", f"wagon={wagon_id}")

        required_quarantine = set(scope.blocked_bays) | set(hard_lock_bays)
        for stage, bay in sorted(required_quarantine):
            if (stage, bay) not in proposal.bay_quarantine:
                fail("MISSING_BAY_QUARANTINE", f"stage={stage} bay={bay}")
        for stage, bay in sorted(existing_quarantine - set(proposal.bay_quarantine)):
            fail("LOCKED_BAY_CLEARED", f"stage={stage} bay={bay}")

    for wagon_id, stage, bay, predecessors_satisfied in proposal.operations_to_start:
        if not predecessors_satisfied:
            fail("PREDECESSOR_VIOLATION", f"wagon={wagon_id} stage={stage} bay={bay}")
        if (
            (stage, bay) in scope.blocked_bays
            or (stage, bay) in existing_quarantine
            or (stage, bay) in hard_lock_bays
        ):
            fail("LOCKED_BAY_OPERATION_START", f"wagon={wagon_id} stage={stage} bay={bay}")
        if wagon_id in required_holds and proposal.wagon_holds.get(wagon_id) is True:
            fail("WIP_HOLD_OPERATION_START", f"wagon={wagon_id} stage={stage}")

    seen_jobs: set[int] = set()
    valid_actions: dict[int, TransportRepairAction] = {}
    for action in proposal.transport_actions:
        if action.job_id in seen_jobs:
            fail("DUPLICATE_JOB_ACTION", f"job={action.job_id}")
            continue
        seen_jobs.add(action.job_id)
        if action.job_id not in scope.affected_jobs:
            fail("OUT_OF_SCOPE_JOB_ACTION", f"job={action.job_id}")
        current = assignments.get(action.job_id, {})
        tier = str(current.get("commitment_tier", "uncommitted"))
        if tier not in COMMITMENT_TIERS:
            fail("UNKNOWN_COMMITMENT_TIER", f"job={action.job_id} tier={tier}")
            continue
        if tier in HARD_COMMITMENT_TIERS:
            fail(
                "HARD_COMMITMENT_MUTATION",
                f"job={action.job_id} tier={tier} action={action.action}",
            )
            continue
        if action.action == "reassign" and action.agent_id is None:
            fail("REASSIGN_MISSING_AGENT", f"job={action.job_id}")
        if (
            action.action == "reassign"
            and action.agent_id is not None
            and action.agent_id in scope.faulted_agents
        ):
            fail(
                "REASSIGN_TO_FAULTED_AGENT",
                f"job={action.job_id} agent={action.agent_id}",
            )
        valid_actions[action.job_id] = action

    for job_id in sorted(set(scope.affected_jobs) & set(assignments)):
        current = assignments.get(job_id, {})
        tier = str(current.get("commitment_tier", "uncommitted"))
        if tier in HARD_COMMITMENT_TIERS or proposal.resolution:
            continue
        if job_id not in valid_actions:
            fail("UNHANDLED_AFFECTED_JOB", f"job={job_id}")

    for wagon_id, stage in sorted(scope.rework_pairs):
        if (wagon_id, stage) not in proposal.recheck_required:
            fail("MISSING_RECHECK", f"wagon={wagon_id} stage={stage}")
    if proposal.expected_reworks < len(scope.rework_pairs):
        fail(
            "REWORK_UNDERCOUNT",
            f"expected={proposal.expected_reworks} required={len(scope.rework_pairs)}",
        )

    summary_codes = tuple(sorted(set(codes)))
    summary_violations = tuple(sorted(set(details)))
    return RepairVerification(
        accepted=not summary_violations,
        fault_id=scope.fault_id,
        generation=proposal.generation,
        reason_codes=summary_codes,
        violations=summary_violations,
    )


__all__ = (
    "COMMITMENT_TIERS",
    "HARD_COMMITMENT_TIERS",
    "RepairVerification",
    "verify_joint_repair_proposal",
)
