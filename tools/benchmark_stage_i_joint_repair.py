#!/usr/bin/env python3
"""Stage-I joint fault recovery benchmark (micro + matched real fault replay).

The tool emits development-only, reproducible evidence outside the repository:
a summary JSON plus a sibling event-milestone JSON.  It verifies hand-computed
repair scope/verifier/core cases and paired two-wagon nine-part fault runs with
apply/release snapshots, transport actions, custody receipts, and replay hashes.
No optimality, field acceptance, or physical actuation is claimed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from collections.abc import Mapping
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from typing import Any

for _variable in (
    "OPENBLAS_NUM_THREADS",
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
):
    os.environ[_variable] = "1"

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.algorithms.repair_scope import (  # noqa: E402
    JointRepairProposal,
    RepairFault,
    TransportRepairAction,
    build_repair_scope,
    canonical_repair_json,
)
from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload  # noqa: E402
from amr_sched.unified_runtime.joint_repair import JointRepairCore  # noqa: E402
from amr_sched.unified_runtime.mes_wms_adapter import MesWmsStore  # noqa: E402
from amr_sched.unified_runtime.physical_9part_runtime import (  # noqa: E402
    Physical9PartConfig,
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.scenario_loader import load_scenario  # noqa: E402

SCHEMA_VERSION = "stage-i-joint-repair/1"
EVENT_SCHEMA_VERSION = "stage-i-joint-repair-events/1"
SCENARIO_ID = "Workshop-F-100v2"
MATCHED_FAULT_CASES = ("material_stockout", "bay_outage")


class EvidenceError(ValueError):
    """Evidence is malformed, inconsistent, or outside its development scope."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise EvidenceError(message)


def _canonical(value: Any) -> str:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError, OverflowError) as exc:
        raise EvidenceError(f"Evidence is not finite JSON: {exc}") from exc


def _digest(value: Any) -> str:
    return sha256(_canonical(value).encode("utf-8")).hexdigest()


def _external_output(path: Path) -> Path:
    resolved = path.expanduser().resolve(strict=False)
    root = ROOT.resolve()
    if resolved == root or root in resolved.parents:
        raise EvidenceError("--out-json must be outside the repository checkout")
    return resolved


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    destination = _external_output(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def _workload() -> Workload:
    return Workload((
        WagonSpec(0, 0.0, 600, (1600, 1350, 1050, 750), 720),
        WagonSpec(1, 0.0, 600, (1600, 1350, 1050, 750), 720),
    ))


def _build_driver() -> _Physical9PartDriver:
    config = Physical9PartConfig(
        fleet_size=10,
        horizon_s=20000.0,
        fleet_model="non_nested_5class",
        physical_asrs_replenishment=True,
        enable_finished_putaway=True,
        facility_assignment_mode="balanced",
        enable_joint_repair=True,
        bay_capacities={"disassembly": 1},
    )
    driver = _Physical9PartDriver(load_scenario(SCENARIO_ID), _workload(), config)
    driver.wms = MesWmsStore(
        driver.scenario,
        initial_inventory={"bearing": 0, "seal": 0, "brake_shoe": 0},
    )
    return driver


def _scope_proposal(driver: _Physical9PartDriver, scope) -> JointRepairProposal:
    assignments = driver._repair_current_assignments()
    actions = []
    for job_id in sorted(scope.affected_jobs):
        row = assignments.get(job_id)
        if row is None or row["commitment_tier"] in {"hard", "irrevocable"}:
            continue
        actions.append(TransportRepairAction(job_id, "hold", reason=f"scope:{scope.fault_id}"))
    required = sorted(set(scope.affected_wagons) | set(scope.material_wagons))
    return JointRepairProposal(
        fault_id=scope.fault_id,
        generation=driver.joint_repair.generation,
        base_revision=driver.joint_repair.revision,
        wagon_holds={int(wagon_id): True for wagon_id in required},
        transport_actions=tuple(actions),
        bay_quarantine=frozenset(scope.blocked_bays),
        recheck_required=frozenset(scope.rework_pairs),
        expected_reworks=len(scope.rework_pairs),
    )


def _custody_summary(driver: _Physical9PartDriver, report) -> dict[str, Any]:
    receipts = report.physical_receipts
    history = driver.ledger.ownership.receipt_history
    kinds = Counter(str(row.event_kind) for row in history)
    rows = [
        [
            float(row.time_s),
            str(row.event_kind),
            str(row.part_id),
            None if row.holder_id is None else str(row.holder_id),
            None if row.carrier_id is None else str(row.carrier_id),
            None if row.leg_key is None else str(row.leg_key),
        ]
        for row in history
    ]
    return {
        "valid": bool(receipts.get("valid", False)),
        "expected_legs_count": int(receipts["expected_legs_count"]),
        "released_legs_count": int(receipts["released_legs_count"]),
        "verified_agv_legs_count": int(receipts["verified_agv_legs_count"]),
        "agv_required_coverage_pct": float(receipts["agv_required_coverage_pct"]),
        "orphan_event_count": int(receipts.get("orphan_event_count", 0)),
        "malformed_event_count": int(receipts.get("malformed_event_count", 0)),
        "discrepancy_count": int(receipts.get("discrepancy_count", 0)),
        "engine_milestone_counts": dict(receipts.get("engine_milestone_counts", {})),
        "custody_receipt_count": len(history),
        "custody_event_kind_counts": dict(sorted(kinds.items())),
        "agv_custody_leg_count": sum(
            1 for row in history
            if row.carrier_id is not None and str(row.carrier_id).startswith("AGV:")
            and row.leg_key is not None
        ),
        "custody_sha256": _digest(rows),
    }


def _report_summary(report) -> dict[str, Any]:
    return {
        "wagons_eligible": int(report.wagons_eligible),
        "wagons_completed": int(report.wagons_completed),
        "wagons_incomplete": int(report.wagons_incomplete),
        "expected_legs_count": int(report.expected_legs_count),
        "released_legs_count": int(report.released_legs_count),
        "verified_agv_legs_count": int(report.verified_agv_legs_count),
        "agv_required_coverage_pct": float(report.agv_required_coverage_pct),
        "process_wagons_within_3h": int(report.process_wagons_within_3h),
        "process_within_3h_rate": (
            None if report.process_within_3h_rate is None
            else float(report.process_within_3h_rate)
        ),
        "process_mean_turnaround_s": (
            None if report.process_mean_turnaround_s is None
            else float(report.process_mean_turnaround_s)
        ),
        "process_max_turnaround_s": (
            None if report.process_max_turnaround_s is None
            else float(report.process_max_turnaround_s)
        ),
        "collisions": int(report.collisions),
        "exclusive_violations": int(report.exclusive_violations),
        "deadlocks": int(report.deadlocks),
        "wms_expected_consumables": dict(report.wms_expected_consumables),
        "wms_deducted_consumables": dict(report.wms_deducted_consumables),
        "wms_stockout_holds": int(report.wms_stockout_holds),
        "asrs_replenishment_dispatches": int(report.asrs_replenishment_dispatches),
        "asrs_replenishment_deliveries": int(report.asrs_replenishment_deliveries),
        "asrs_physical_trips": int(report.asrs_physical_trips),
        "asrs_dispatch_failures": int(report.asrs_dispatch_failures),
        "putaway_all_completed": bool(report.putaway_all_completed),
        "putaway_receipt_count": len(report.putaway_receipts),
        "observed_end_s": float(report.observed_end_s),
        "ownership_violations": list(report.ownership_violations),
        "genealogy_violations": list(report.genealogy_violations),
        "unmatched_parts": list(report.unmatched_parts),
    }


def _wagon_summary(report) -> list[dict[str, Any]]:
    rows = []
    for record in sorted(report.wagon_records, key=lambda row: int(row["wagon_id"])):
        rows.append({
            "wagon_id": int(record["wagon_id"]),
            "disassembly_start_s": record.get("disassembly_start_s"),
            "assembly_completed_s": record.get("assembly_completed_s"),
            "completed_s": record.get("completed_s"),
            "putaway_receipt_s": record.get("putaway_receipt_s"),
            "process_turnaround_s": record.get("process_turnaround_s"),
            "service_turnaround_s": record.get("service_turnaround_s"),
            "within_3h_process": bool(record.get("within_3h_process", False)),
            "within_3h_service": bool(record.get("within_3h_service", False)),
            "repair_held": record.get("repair_held"),
            "repair_recheck_required": list(record.get("repair_recheck_required", [])),
        })
    return rows


def _closed_and_safe(summary: Mapping[str, Any]) -> bool:
    return bool(
        summary["wagons_completed"] == summary["wagons_eligible"] == 2
        and summary["wagons_incomplete"] == 0
        and summary["expected_legs_count"] == summary["released_legs_count"]
        == summary["verified_agv_legs_count"] == 36
        and abs(summary["agv_required_coverage_pct"] - 100.0) < 1e-6
        and summary["collisions"] == 0 and summary["exclusive_violations"] == 0
        and summary["deadlocks"] == 0
        and summary["wms_expected_consumables"] == summary["wms_deducted_consumables"]
        and summary["asrs_replenishment_dispatches"]
        == summary["asrs_replenishment_deliveries"]
        and summary["asrs_dispatch_failures"] == 0
        and summary["putaway_all_completed"] is True
        and not summary["ownership_violations"]
        and not summary["genealogy_violations"]
        and not summary["unmatched_parts"]
    )


def run_micro_suite() -> dict[str, Any]:
    """Hand-computed scope/verifier/core cases with explicit expected values."""
    cases: list[dict[str, Any]] = []

    def record(name: str, checks: Mapping[str, Any]) -> None:
        passed = all(bool(value) for value in checks.values())
        cases.append({
            "name": name,
            "passed": passed,
            "checks": {key: bool(value) for key, value in checks.items()},
        })

    # 1. deterministic causal scope closure and finite canonical JSON
    core = JointRepairCore(horizon_s=86400.0, recovery_window_s=3600.0)
    fault = RepairFault("F-MAT", "material_stockout", 100.0, wagon_id=0, sku="bearing", qty=4)
    scope = core.register_fault(
        fault,
        dependencies={0: (1, 2), 2: (3,)},
        visible_jobs=(
            {
                "job_id": 10, "wagon_id": None, "agent_id": 4, "sku": "bearing",
                "phase": "asrs_replenish",
            },
            {"job_id": 11, "wagon_id": 3, "agent_id": 5, "phase": "return"},
            {"job_id": 12, "wagon_id": 9, "agent_id": 6, "phase": "return"},
        ),
        visible_agents=({"id": 4, "job_id": 10},),
    )
    scope_json = canonical_repair_json(scope.to_dict())
    direct_scope = build_repair_scope(
        fault,
        dependencies={0: (1, 2), 2: (3,)},
        visible_jobs=(
            {
                "job_id": 10, "wagon_id": None, "agent_id": 4, "sku": "bearing",
                "phase": "asrs_replenish",
            },
            {"job_id": 11, "wagon_id": 3, "agent_id": 5, "phase": "return"},
            {"job_id": 12, "wagon_id": 9, "agent_id": 6, "phase": "return"},
        ),
        visible_agents=({"id": 4, "job_id": 10},),
        horizon_s=86400.0,
        recovery_window_s=3600.0,
    )
    record("scope_material_closure", {
        "material_wagons": scope.material_wagons == frozenset({0}),
        "affected_wagons": scope.affected_wagons == frozenset({0, 1, 2, 3}),
        "depleted_skus": scope.depleted_skus == frozenset({"bearing"}),
        "affected_jobs": scope.affected_jobs == frozenset({10, 11}),
        "transport_agents": scope.transport_agents == frozenset({4, 5}),
        "deadline_window": scope.deadline_s == 3700.0,
        "deterministic_scope": direct_scope.to_dict() == scope.to_dict(),
        "finite_canonical_json": '"bearing"' in scope_json and "NaN" not in scope_json,
    })

    # 2. material hold commit, stale rejection, and missing-hold rejection
    core = JointRepairCore()
    scope = core.register_fault(
        RepairFault("F-MAT", "material_stockout", 100.0, wagon_id=0, sku="bearing"),
        dependencies={0: (1,)},
        visible_jobs=(
            {"job_id": 10, "wagon_id": 1, "agent_id": 4, "sku": "bearing", "phase": "return"},
        ),
    )
    current = {10: {"agent_id": 4, "commitment_tier": "soft"}}
    valid = JointRepairProposal(
        fault_id="F-MAT", generation=1, base_revision=0,
        wagon_holds={0: True, 1: True},
        transport_actions=(TransportRepairAction(10, "hold", reason="stockout"),),
    )
    applied = core.apply_proposal(valid, current_assignments=current)
    stale = core.apply_proposal(valid, current_assignments=current)
    missing = core.apply_proposal(
        JointRepairProposal(
            fault_id="F-MAT", generation=1, base_revision=1,
            wagon_holds={0: True},
            transport_actions=(TransportRepairAction(10, "hold"),),
        ),
        current_assignments=current,
    )
    record("material_hold_commit_and_stale", {
        "valid_accepted": applied.accepted is True,
        "holds_committed": core.state.wagon_holds == {0: True, 1: True},
        "transport_committed": core.state.transport_assignments[10]["action"] == "hold",
        "revision_advanced": core.revision == 1,
        "stale_rejected": stale.accepted is False and "STALE_REVISION" in stale.reason_codes,
        "missing_hold_rejected": (
            missing.accepted is False and "MISSING_WIP_HOLD" in missing.reason_codes
        ),
        "rejected_side_effect_free": core.revision == 1,
    })

    # 3. bay outage lock, clear rejection, and verified resolution
    core = JointRepairCore()
    scope = core.register_fault(
        RepairFault(
            "F-BAY", "bay_outage", 300.0, stage="wheelset", resource="dock_0_wheelset_0",
        ),
        visible_jobs=(
            {"job_id": 40, "wagon_id": 5, "agent_id": 1, "destination": "dock_0_wheelset_0"},
        ),
    )
    bay_current = {40: {"agent_id": 1, "commitment_tier": "soft"}}
    missing_lock = core.apply_proposal(
        JointRepairProposal(
            fault_id="F-BAY", generation=1, base_revision=0,
            wagon_holds={5: True},
            transport_actions=(TransportRepairAction(40, "hold"),),
        ),
        current_assignments=bay_current,
    )
    locked_start = core.apply_proposal(
        JointRepairProposal(
            fault_id="F-BAY", generation=1, base_revision=0,
            wagon_holds={5: False},
            transport_actions=(TransportRepairAction(40, "hold"),),
            bay_quarantine=frozenset({("wheelset", "dock_0_wheelset_0")}),
            operations_to_start=((5, "wheelset", "dock_0_wheelset_0", True),),
        ),
        current_assignments=bay_current,
    )
    bay_valid = core.apply_proposal(
        JointRepairProposal(
            fault_id="F-BAY", generation=1, base_revision=0,
            wagon_holds={5: True},
            transport_actions=(TransportRepairAction(40, "hold"),),
            bay_quarantine=frozenset({("wheelset", "dock_0_wheelset_0")}),
        ),
        current_assignments=bay_current,
    )
    bay_quarantine_after_valid = set(core.state.bay_quarantine)
    clear_attempt = core.apply_proposal(
        JointRepairProposal(
            fault_id="F-BAY", generation=1, base_revision=1,
            wagon_holds={5: True},
            transport_actions=(TransportRepairAction(40, "hold"),),
            bay_quarantine=frozenset(),
        ),
        current_assignments=bay_current,
    )
    resolved = core.apply_proposal(
        JointRepairProposal(
            fault_id="F-BAY", generation=1, base_revision=1,
            wagon_holds={5: False},
            bay_quarantine=frozenset(),
            resolution=True,
            note="bay restored",
        ),
        current_assignments=bay_current,
    )
    record("bay_outage_and_resolution", {
        "missing_quarantine_rejected": (
            missing_lock.accepted is False
            and "MISSING_BAY_QUARANTINE" in missing_lock.reason_codes
        ),
        "locked_start_rejected": (
            locked_start.accepted is False
            and "LOCKED_BAY_OPERATION_START" in locked_start.reason_codes
        ),
        "valid_lock_accepted": bay_valid.accepted is True,
        "quarantine_committed": bay_quarantine_after_valid == {("wheelset", "dock_0_wheelset_0")},
        "non_resolution_clear_rejected": (
            clear_attempt.accepted is False and "LOCKED_BAY_CLEARED" in clear_attempt.reason_codes
        ),
        "resolution_accepted": resolved.accepted is True,
        "resolution_cleared_state": (
            core.state.bay_quarantine == set()
            and core.state.wagon_holds.get(5) is False
            and core.revision == 2
        ),
    })

    # 4. AGV fault reassignment, faulted-target rejection, hard-tier rejection
    core = JointRepairCore()
    scope = core.register_fault(
        RepairFault("F-AGV", "agv_fault", 50.0, resource="7"),
        dependencies={2: (3,)},
        visible_jobs=({"job_id": 20, "wagon_id": 2, "agent_id": 7, "phase": "return"},),
        visible_agents=({"id": 7, "job_id": 20},),
    )
    soft_current = {20: {"agent_id": 7, "commitment_tier": "soft"}}
    valid_agv = core.apply_proposal(
        JointRepairProposal(
            fault_id="F-AGV", generation=1, base_revision=0,
            wagon_holds={2: True, 3: True},
            transport_actions=(
                TransportRepairAction(20, "reassign", agent_id=8, reason="healthy peer"),
            ),
        ),
        current_assignments=soft_current,
    )
    to_faulted = core.apply_proposal(
        JointRepairProposal(
            fault_id="F-AGV", generation=1, base_revision=1,
            wagon_holds={2: True, 3: True},
            transport_actions=(TransportRepairAction(20, "reassign", agent_id=7),),
        ),
        current_assignments=soft_current,
    )
    hard_reject = core.apply_proposal(
        JointRepairProposal(
            fault_id="F-AGV", generation=1, base_revision=1,
            wagon_holds={2: True, 3: True},
            transport_actions=(TransportRepairAction(20, "reassign", agent_id=9),),
        ),
        current_assignments={20: {"agent_id": 7, "commitment_tier": "hard"}},
    )
    record("agv_fault_reassign_and_guards", {
        "fault_scope_agents": (
            scope.faulted_agents == frozenset({7})
            and scope.transport_agents == frozenset({7})
        ),
        "valid_reassign_accepted": valid_agv.accepted is True,
        "reassigned_state": (
            core.state.transport_assignments[20]["agent_id"] == 8
            and core.state.transport_assignments[20]["commitment_tier"] == "uncommitted"
        ),
        "faulted_target_rejected": (
            to_faulted.accepted is False
            and "REASSIGN_TO_FAULTED_AGENT" in to_faulted.reason_codes
        ),
        "hard_tier_rejected": (
            hard_reject.accepted is False
            and "HARD_COMMITMENT_MUTATION" in hard_reject.reason_codes
        ),
        "rejected_state_unchanged": core.revision == 1,
    })

    # 5. route blockage preemption and unhandled-job rejection
    core = JointRepairCore()
    scope = core.register_fault(
        RepairFault("F-ROUTE", "route_blockage", 200.0, resource="corridor:g1"),
        visible_jobs=(
            {
                "job_id": 30, "wagon_id": 4, "agent_id": 9, "phase": "outbound",
                "origin": "dock_0", "destination": "dock_1", "resource": "corridor:g1",
            },
        ),
    )
    route_current = {30: {"agent_id": 9, "commitment_tier": "soft"}}
    valid_route = core.apply_proposal(
        JointRepairProposal(
            fault_id="F-ROUTE", generation=1, base_revision=0,
            wagon_holds={4: True},
            transport_actions=(TransportRepairAction(30, "preempt", agent_id=10),),
        ),
        current_assignments=route_current,
    )
    unhandled = core.apply_proposal(
        JointRepairProposal(
            fault_id="F-ROUTE", generation=1, base_revision=1,
            wagon_holds={4: True},
        ),
        current_assignments=route_current,
    )
    record("route_blockage_preempt_and_unhandled", {
        "route_scope": scope.affected_jobs == frozenset({30}),
        "valid_preempt_accepted": valid_route.accepted is True,
        "unhandled_rejected": (
            unhandled.accepted is False and "UNHANDLED_AFFECTED_JOB" in unhandled.reason_codes
        ),
        "state_untouched": core.revision == 1,
    })

    # 6. overlapping rework checks and atomic rollback on injected commit failure
    core = JointRepairCore()
    scope = core.register_fault(
        RepairFault("F-REWORK", "rework", 400.0, wagon_id=1, stage="wheelset"),
        dependencies={1: (2,)},
        rework_pairs=((2, "coupler"),),
    )
    missing_recheck = core.apply_proposal(
        JointRepairProposal(
            fault_id="F-REWORK", generation=1, base_revision=0,
            wagon_holds={1: True, 2: True},
            recheck_required=frozenset({(1, "wheelset")}),
            expected_reworks=2,
        )
    )
    undercount = core.apply_proposal(
        JointRepairProposal(
            fault_id="F-REWORK", generation=1, base_revision=0,
            wagon_holds={1: True, 2: True},
            recheck_required=frozenset({(1, "wheelset"), (2, "coupler")}),
            expected_reworks=1,
        )
    )
    valid_rework = core.apply_proposal(
        JointRepairProposal(
            fault_id="F-REWORK", generation=1, base_revision=0,
            wagon_holds={1: True, 2: True},
            recheck_required=frozenset({(1, "wheelset"), (2, "coupler")}),
            expected_reworks=2,
        )
    )
    core.register_fault(
        RepairFault("F-FAIL", "bay_outage", 500.0, stage="bogie_core", resource="dock_0_bogie_0"),
    )
    before_state = core.snapshot()["state"]

    def exploding_commit(proposal, base_assignments):
        del proposal, base_assignments
        core.state.wagon_holds[99] = True
        core.state.bay_quarantine.add(("bogie_core", "dock_0_bogie_0"))
        core.state.revision += 1
        raise RuntimeError("injected micro commit failure")

    original_commit = core._commit_proposal
    core._commit_proposal = exploding_commit
    rollback_error = None
    try:
        core.apply_proposal(
            JointRepairProposal(
                fault_id="F-FAIL", generation=core.generation, base_revision=core.revision,
                wagon_holds={0: True},
                bay_quarantine=frozenset({("bogie_core", "dock_0_bogie_0")}),
            )
        )
    except RuntimeError as exc:
        rollback_error = str(exc)
    finally:
        core._commit_proposal = original_commit
    record("rework_checks_and_atomic_rollback", {
        "overlapping_pairs": scope.rework_pairs == frozenset({(1, "wheelset"), (2, "coupler")}),
        "missing_recheck_rejected": (
            missing_recheck.accepted is False and "MISSING_RECHECK" in missing_recheck.reason_codes
        ),
        "undercount_rejected": (
            undercount.accepted is False and "REWORK_UNDERCOUNT" in undercount.reason_codes
        ),
        "valid_rework_accepted": valid_rework.accepted is True,
        "rollback_raised": rollback_error is not None and "rolled back" in rollback_error,
        "exact_state_restored": core.snapshot()["state"] == before_state,
        "rollback_audited": (
            core.audit[-1]["accepted"] is False and core.audit[-1].get("rolled_back") is True
        ),
    })

    passed = bool(cases) and all(case["passed"] for case in cases)
    deterministic = {
        "schema_version": SCHEMA_VERSION,
        "suite": "micro",
        "development_only": True,
        "actuation_enabled": False,
        "field_acceptance": False,
        "optimality_claim": None,
        "status": "valid" if passed else "invalid",
        "case_count": len(cases),
        "cases": cases,
        "evidence_valid": passed,
    }
    return {
        **deterministic,
        "deterministic_digest": _digest(deterministic),
    }


def _run_matched_case(kind: str | None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run baseline or one real fault injection with paired replay summary."""
    driver = _build_driver()
    observed: dict[str, Any] = {}
    timeline: list[tuple[float, Any]] = []
    if kind is not None:
        if kind == "material_stockout":
            inject_s, release_s = 4000.0, 4500.0
        elif kind == "bay_outage":
            inject_s, release_s = 1200.0, 4000.0
        else:
            raise ValueError(f"Unsupported matched-fault kind {kind!r}")

        def inject() -> None:
            time_s = float(driver.engine.now)
            if kind == "material_stockout":
                fault = RepairFault(
                    "F-MAT-1", "material_stockout", time_s, wagon_id=0, sku="bearing",
                )
            else:
                fault = RepairFault(
                    "F-BAY-1", "bay_outage", time_s, stage="bogie_core",
                    resource=driver.wagons[0].facilities["bogie"],
                )
            scope = driver.register_joint_fault(fault)
            proposal = _scope_proposal(driver, scope)
            verification = driver.apply_joint_repair(proposal)
            observed["scope"] = scope.to_dict()
            observed["proposal"] = proposal.to_dict()
            observed["apply_verification"] = verification.to_dict()
            observed["held_wagons_at_apply"] = sorted(driver._repair_held_wagons)
            observed["held_jobs_at_apply"] = sorted(driver._repair_held_jobs)
            observed["quarantined_bays_at_apply"] = [
                list(pair) for pair in sorted(driver._repair_quarantined_bays)
            ]
            observed["transport_action_count"] = len(proposal.transport_actions)
            observed["transport_actions"] = [
                action.to_dict() for action in proposal.transport_actions
            ]

        def release() -> None:
            verification = driver.release_joint_repair()
            observed["release_verification"] = verification.to_dict()
            observed["held_wagons_after_release"] = sorted(driver._repair_held_wagons)
            observed["held_jobs_after_release"] = sorted(driver._repair_held_jobs)
            observed["quarantined_bays_after_release"] = [
                list(pair) for pair in sorted(driver._repair_quarantined_bays)
            ]

        driver.engine._at(inject_s, inject)
        driver.engine._at(release_s, release)
        timeline = [(inject_s, "inject"), (release_s, "release")]

    started = perf_counter()
    report = driver.run()
    wall_elapsed = float(perf_counter() - started)
    summary = _report_summary(report)
    custody = _custody_summary(driver, report)
    event_evidence = {
        "schema_version": EVENT_SCHEMA_VERSION,
        "development_only": True,
        "case": kind or "baseline",
        "event_log_len": len(driver.engine.event_log),
        "event_log_sha256": _digest(
            [[list(row)[0], str(row[1]), *list(row)[2:]] for row in driver.engine.event_log]
        ),
        "events": [
            [list(row)[0], str(row[1]), *list(row)[2:]]
            for row in driver.engine.event_log
            if isinstance(row, (list, tuple)) and len(row) >= 2
        ],
        "scheduled_fault_timeline": timeline,
    }
    repair_audit = (
        driver.joint_repair.audit_log() if driver.joint_repair is not None else []
    )
    repair_state_final = (
        driver.joint_repair.snapshot()["state"] if driver.joint_repair is not None else None
    )
    deterministic = {
        "schema_version": SCHEMA_VERSION,
        "suite": "matched-fault",
        "development_only": True,
        "actuation_enabled": False,
        "field_acceptance": False,
        "optimality_claim": None,
        "case": kind or "baseline",
        "scenario_id": SCENARIO_ID,
        "scenario_config": {
            "fleet_size": 10,
            "fleet_model": "non_nested_5class",
            "facility_assignment_mode": "balanced",
            "physical_asrs_replenishment": True,
            "enable_finished_putaway": True,
            "enable_joint_repair": True,
            "horizon_s": 20000.0,
            "initial_inventory": {"bearing": 0, "seal": 0, "brake_shoe": 0},
        },
        "report": summary,
        "fault_closed_and_safe": _closed_and_safe(summary),
        "custody_receipts": custody,
        "wagon_records": _wagon_summary(report),
        "event_log_len": event_evidence["event_log_len"],
        "event_log_sha256": event_evidence["event_log_sha256"],
        "repair_audit": repair_audit,
        "repair_state_final": repair_state_final,
        "fault_injection": observed if kind is not None else None,
    }
    row = {
        **deterministic,
        "deterministic_digest": _digest(deterministic),
        "wall_elapsed_s": wall_elapsed,
    }
    return row, event_evidence


def _paired_delta(baseline: Mapping[str, Any], fault: Mapping[str, Any]) -> dict[str, Any]:
    base = baseline["report"]
    fault_report = fault["report"]

    def delta(key: str) -> float | None:
        left = base.get(key)
        right = fault_report.get(key)
        if left is None or right is None:
            return None
        return float(right) - float(left)

    return {
        "case": fault["case"],
        "baseline_completed": int(base["wagons_completed"]),
        "fault_completed": int(fault_report["wagons_completed"]),
        "baseline_process_mean_s": base["process_mean_turnaround_s"],
        "fault_process_mean_s": fault_report["process_mean_turnaround_s"],
        "delta_process_mean_s": delta("process_mean_turnaround_s"),
        "baseline_process_max_s": base["process_max_turnaround_s"],
        "fault_process_max_s": fault_report["process_max_turnaround_s"],
        "delta_process_max_s": delta("process_max_turnaround_s"),
        "baseline_process_within_3h_rate": base["process_within_3h_rate"],
        "fault_process_within_3h_rate": fault_report["process_within_3h_rate"],
        "baseline_verified_legs": int(base["verified_agv_legs_count"]),
        "fault_verified_legs": int(fault_report["verified_agv_legs_count"]),
        "safety_zero_both": bool(
            base["collisions"] == fault_report["collisions"] == 0
            and base["exclusive_violations"] == fault_report["exclusive_violations"] == 0
            and base["deadlocks"] == fault_report["deadlocks"] == 0
        ),
        "delta_interpretation": (
            "development-only paired model delta; negative means the fault-repaired run "
            "closed earlier than its baseline, not a ranking or field claim"
        ),
    }


def _validate_matched_case(row: Mapping[str, Any]) -> None:
    _require(row.get("schema_version") == SCHEMA_VERSION, "unknown matched-fault schema")
    _require(row.get("development_only") is True, "matched-fault case must be development-only")
    _require(row.get("actuation_enabled") is False, "physical actuation must stay disabled")
    _require(row.get("field_acceptance") is False, "field acceptance must stay false")
    _require(row.get("optimality_claim") is None, "optimality claim must be null")
    _require(row.get("fault_closed_and_safe") is True, "matched case did not close safely")
    custody = row.get("custody_receipts")
    _require(isinstance(custody, Mapping), "custody receipts missing")
    _require(custody.get("valid") is True, "custody receipts are not valid")
    _require(
        custody.get("expected_legs_count") == custody.get("released_legs_count")
        == custody.get("verified_agv_legs_count") == 36
        and abs(float(custody.get("agv_required_coverage_pct", 0.0)) - 100.0) < 1e-6,
        "custody receipts do not close 100% of BOM legs",
    )
    _require(
        custody.get("orphan_event_count") == 0
        and custody.get("malformed_event_count") == 0
        and custody.get("discrepancy_count") == 0,
        "custody receipt reconciliation has discrepancies",
    )
    _require(
        row.get("deterministic_digest")
        == _digest({
            key: value for key, value in row.items()
            if key not in {"wall_elapsed_s", "deterministic_digest"}
        }),
        "deterministic digest mismatch",
    )
    injection = row.get("fault_injection")
    if row.get("case") != "baseline":
        _require(isinstance(injection, Mapping), "fault case lacks injection audit")
        _require(injection["apply_verification"]["accepted"] is True, "fault apply rejected")
        _require(injection["release_verification"]["accepted"] is True, "fault release rejected")
        _require(injection["held_wagons_at_apply"] != [], "fault held no wagons")
        _require(injection["held_jobs_at_apply"] != [], "fault held no transport jobs")
        _require(injection["transport_action_count"] > 0, "fault proposal lacks transport actions")
        _require(
            injection["held_wagons_after_release"] == []
            and injection["held_jobs_after_release"] == []
            and injection["quarantined_bays_after_release"] == [],
            "release did not clear repair holds/quarantine",
        )
        if row["case"] == "bay_outage":
            _require(
                injection["quarantined_bays_at_apply"] != [],
                "bay outage did not quarantine a physical bay",
            )
        audit = row.get("repair_audit")
        _require(isinstance(audit, list) and len(audit) >= 3, "repair audit log incomplete")
        _require(
            [entry["op"] for entry in audit[:3]] == [
                "register_fault", "apply_proposal", "apply_proposal",
            ]
            and all(entry["accepted"] is True for entry in audit[:3]),
            "repair audit sequence malformed",
        )
        final_state = row.get("repair_state_final")
        _require(
            isinstance(final_state, Mapping)
            and not any(final_state.get("wagon_holds", {}).values())
            and final_state.get("bay_quarantine") == [],
            "final repair state still holds wagons or bays",
        )


def run_matched_fault_suite(*, verify_replay: bool) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run baseline and paired fault cases with optional deterministic replay."""
    started = perf_counter()
    rows: list[dict[str, Any]] = []
    event_cases: list[dict[str, Any]] = []
    replay_checks: list[dict[str, Any]] = []
    for kind in (None, *MATCHED_FAULT_CASES):
        row, events = _run_matched_case(kind)
        _validate_matched_case(row)
        rows.append(row)
        event_cases.append(events)
        if verify_replay:
            replay_row, replay_events = _run_matched_case(kind)
            _validate_matched_case(replay_row)
            replay_checks.append({
                "case": kind or "baseline",
                "matched": bool(
                    replay_row["deterministic_digest"] == row["deterministic_digest"]
                    and replay_events["event_log_sha256"] == events["event_log_sha256"]
                ),
                "left_digest": row["deterministic_digest"],
                "right_digest": replay_row["deterministic_digest"],
                "left_event_sha256": events["event_log_sha256"],
                "right_event_sha256": replay_events["event_log_sha256"],
            })
    baseline = rows[0]
    fault_rows = rows[1:]
    comparisons = [_paired_delta(baseline, row) for row in fault_rows]
    evidence_valid = bool(
        all(check["matched"] for check in replay_checks)
        and len(rows) == 1 + len(MATCHED_FAULT_CASES)
    )
    report = {
        "schema_version": SCHEMA_VERSION,
        "suite": "matched-fault",
        "development_only": True,
        "actuation_enabled": False,
        "field_acceptance": False,
        "optimality_claim": None,
        "policy_ranking": None,
        "scope": "development_only_model_evidence",
        "scenario_id": SCENARIO_ID,
        "status": "valid" if evidence_valid else "invalid",
        "evidence_valid": evidence_valid,
        "wall_elapsed_s": float(perf_counter() - started),
        "rows": rows,
        "paired_comparisons": comparisons,
        "replay_checks": replay_checks,
        "reason": (
            "Development-only paired fault-recovery evidence on the real serialized "
            "nine-part engine; no optimality, physical ranking, or field acceptance is claimed."
        ),
    }
    events = {
        "schema_version": EVENT_SCHEMA_VERSION,
        "development_only": True,
        "suite": "matched-fault",
        "cases": event_cases,
    }
    return report, events


def validate_report(report: Mapping[str, Any]) -> None:
    _require(isinstance(report, Mapping), "report must be a mapping")
    _require(report.get("schema_version") == SCHEMA_VERSION, "unknown report schema")
    _require(report.get("development_only") is True, "report must be development-only")
    _require(report.get("actuation_enabled") is False, "report acquired physical actuation")
    _require(report.get("field_acceptance") is False, "report acquired field acceptance")
    _require(report.get("optimality_claim") is None, "report acquired optimality claim")
    _canonical(report)
    suite = report.get("suite")
    if suite == "micro":
        _require(report.get("evidence_valid") is True, "micro suite invalid")
        _require(
            report.get("deterministic_digest")
            == _digest({
                key: value for key, value in report.items()
                if key != "deterministic_digest"
            }),
            "micro deterministic digest mismatch",
        )
        cases = report.get("cases")
        _require(isinstance(cases, list) and cases, "micro suite has no cases")
        _require(all(case.get("passed") is True for case in cases), "micro case failed")
        return
    if suite == "matched-fault":
        _require(report.get("evidence_valid") is True, "matched-fault suite invalid")
        rows = report.get("rows")
        _require(
            isinstance(rows, list) and len(rows) == 1 + len(MATCHED_FAULT_CASES),
            "matched-fault row count drifted",
        )
        for row in rows:
            _validate_matched_case(row)
        checks = report.get("replay_checks", [])
        _require(
            isinstance(checks, list) and all(check.get("matched") is True for check in checks),
            "matched-fault replay mismatch",
        )
        return
    raise EvidenceError(f"Unknown suite {suite!r}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--development-only", action="store_true",
        help="required acknowledgement: development evidence only",
    )
    parser.add_argument(
        "--suite", choices=("micro", "matched-fault"), required=True,
        help="benchmark suite to execute",
    )
    parser.add_argument(
        "--verify-replay", action="store_true",
        help="repeat each case and check deterministic hashes",
    )
    parser.add_argument(
        "--out-json", type=Path, required=True,
        help="external JSON destination for summary evidence",
    )
    args = parser.parse_args(argv)
    if not args.development_only:
        print(json.dumps({
            "schema_version": SCHEMA_VERSION,
            "evidence_valid": False,
            "reason": "--development-only is required",
        }, ensure_ascii=False, allow_nan=False))
        return 2
    try:
        out_path = _external_output(args.out_json)
        if args.suite == "micro":
            report = run_micro_suite()
            events = None
            if args.verify_replay:
                replay = run_micro_suite()
                matched = replay["deterministic_digest"] == report["deterministic_digest"]
                report["replay_checks"] = [{
                    "matched": bool(matched),
                    "left_digest": report["deterministic_digest"],
                    "right_digest": replay["deterministic_digest"],
                }]
                if not matched:
                    report["evidence_valid"] = False
                    report["status"] = "invalid"
            else:
                report["replay_checks"] = []
        else:
            report, events = run_matched_fault_suite(verify_replay=args.verify_replay)
        if args.suite == "micro" and args.verify_replay:
            deterministic = {
                key: value for key, value in report.items()
                if key != "deterministic_digest"
            }
            report["deterministic_digest"] = _digest(deterministic)
        validate_report(report)
        _write_json(out_path, report)
        events_path = None
        if events is not None:
            events_path = out_path.with_name(f"{out_path.stem}.events.json")
            _write_json(events_path, events)
    except Exception as exc:
        print(json.dumps({
            "schema_version": SCHEMA_VERSION,
            "evidence_valid": False,
            "reason": f"{type(exc).__name__}: {exc}",
        }, ensure_ascii=False, allow_nan=False))
        return 2
    summary = {
        "schema_version": SCHEMA_VERSION,
        "suite": args.suite,
        "evidence_valid": bool(report["evidence_valid"]),
        "out_json": str(out_path),
        "event_evidence_file": events_path.name if events_path is not None else None,
        "case_count": (
            report.get("case_count")
            if args.suite == "micro" else len(report.get("rows", []))
        ),
    }
    print(json.dumps(summary, ensure_ascii=False, allow_nan=False))
    return 0 if report["evidence_valid"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
