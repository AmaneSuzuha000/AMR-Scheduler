"""Hand-computed tests for causal repair scope, verification, and atomic commit."""

from __future__ import annotations

import json

import pytest

from amr_sched.algorithms.repair_scope import (
    JointRepairProposal,
    RepairFault,
    TransportRepairAction,
    build_repair_scope,
    canonical_repair_json,
)
from amr_sched.algorithms.repair_verifier import verify_joint_repair_proposal
from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.unified_runtime.joint_repair import JointRepairCore
from amr_sched.unified_runtime.physical_9part_runtime import (
    Physical9PartConfig,
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.scenario_loader import load_scenario


def require(condition: bool, message: str) -> None:
    """Keep checks active under optimized Python."""
    if not condition:
        raise AssertionError(message)


def test_scope_dependency_closure_and_json_finite() -> None:
    fault = RepairFault(
        "F-MAT", "material_stockout", 100.0, wagon_id=0, sku="bearing", qty=4,
    )
    scope = build_repair_scope(
        fault,
        dependencies={0: (1, 2), 2: (3,)},
        visible_jobs=(
            {"job_id": 10, "wagon_id": None, "agent_id": 4, "sku": "bearing", "phase": "asrs_replenish"},
            {"job_id": 11, "wagon_id": 3, "agent_id": 5, "phase": "return"},
            {"job_id": 12, "wagon_id": 9, "agent_id": 6, "phase": "return"},
        ),
        visible_agents=({"id": 4, "job_id": 10},),
        horizon_s=86400.0,
        recovery_window_s=3600.0,
    )
    require(scope.material_wagons == frozenset({0}), "material seed wagons wrong")
    require(scope.affected_wagons == frozenset({0, 1, 2, 3}), "dependency closure wrong")
    require(scope.depleted_skus == frozenset({"bearing"}), "depleted skus wrong")
    require(scope.affected_jobs == frozenset({10, 11}), "affected jobs wrong")
    require(scope.transport_agents == frozenset({4, 5}), "affected agents wrong")
    require(scope.deadline_s == 3700.0, "deadline window wrong")
    payload = scope.to_dict()
    encoded = canonical_repair_json(payload)
    require('"bearing"' in encoded and "NaN" not in encoded, "scope JSON not finite/canonical")
    with pytest.raises(ValueError, match="requires sku"):
        RepairFault("BAD", "material_stockout", 10.0, wagon_id=0)
    with pytest.raises(ValueError, match="finite"):
        RepairFault("BAD-NAN", "route_blockage", float("nan"), resource="corridor:g1")
    with pytest.raises(ValueError, match="dependency keys"):
        build_repair_scope(fault, dependencies={-1: (0,)})


def test_single_material_hold_verifies_and_rejects_stale_and_hard() -> None:
    core = JointRepairCore()
    scope = core.register_fault(
        RepairFault("F-MAT", "material_stockout", 100.0, wagon_id=0, sku="bearing"),
        dependencies={0: (1,)},
        visible_jobs=(
            {"job_id": 10, "wagon_id": 1, "agent_id": 4, "sku": "bearing", "phase": "return"},
        ),
    )
    require(core.generation == 1 and core.revision == 0, "registration mutated revision")
    require(scope.affected_wagons == frozenset({0, 1}), "material scope closure wrong")

    proposal = JointRepairProposal(
        fault_id="F-MAT",
        generation=1,
        base_revision=0,
        wagon_holds={0: True, 1: True},
        transport_actions=(TransportRepairAction(10, "hold", reason="stockout"),),
    )
    current = {10: {"agent_id": 4, "commitment_tier": "soft"}}
    result = core.apply_proposal(proposal, current_assignments=current)
    require(result.accepted is True and result.reason_codes == (), "valid material repair rejected")
    require(core.revision == 1, "commit did not advance revision")
    require(core.state.wagon_holds == {0: True, 1: True}, "wagon holds not committed")
    require(
        core.state.transport_assignments[10]["action"] == "hold"
        and core.state.transport_assignments[10]["agent_id"] is None,
        "transport hold not committed",
    )
    require(len(core.audit) == 2, "audit log missing register/apply entries")

    stale = core.apply_proposal(proposal, current_assignments=current)
    require(
        stale.accepted is False and "STALE_REVISION" in stale.reason_codes,
        "stale proposal was not rejected",
    )
    require(core.revision == 1, "stale proposal mutated state")

    missing_hold = JointRepairProposal(
        fault_id="F-MAT",
        generation=1,
        base_revision=1,
        wagon_holds={0: True},
        transport_actions=(TransportRepairAction(10, "hold"),),
    )
    rejected = core.apply_proposal(missing_hold, current_assignments=current)
    require(
        rejected.accepted is False and "MISSING_WIP_HOLD" in rejected.reason_codes,
        "missing WIP hold was not rejected",
    )
    require(core.revision == 1, "rejected proposal mutated revision")

    core2 = JointRepairCore()
    core2.register_fault(
        RepairFault("F-AGV", "agv_fault", 50.0, resource="7"),
        visible_jobs=({"job_id": 20, "wagon_id": 2, "agent_id": 7, "phase": "return"},),
    )
    hard_proposal = JointRepairProposal(
        fault_id="F-AGV",
        generation=1,
        base_revision=0,
        wagon_holds={2: True},
        transport_actions=(TransportRepairAction(20, "reassign", agent_id=8),),
    )
    hard = core2.apply_proposal(
        hard_proposal,
        current_assignments={20: {"agent_id": 7, "commitment_tier": "hard"}},
    )
    require(
        hard.accepted is False and "HARD_COMMITMENT_MUTATION" in hard.reason_codes,
        "hard commitment mutation was not blocked",
    )
    require(core2.revision == 0, "hard commitment rejection mutated state")


def test_single_agv_fault_and_route_blockage_repair() -> None:
    core = JointRepairCore()
    scope = core.register_fault(
        RepairFault("F-AGV", "agv_fault", 50.0, resource="7"),
        dependencies={2: (3,)},
        visible_jobs=({"job_id": 10, "wagon_id": 2, "agent_id": 7, "phase": "return"},),
        visible_agents=({"id": 7, "job_id": 10},),
    )
    require(scope.faulted_agents == frozenset({7}), "faulted agent not tracked")
    require(scope.affected_wagons == frozenset({2, 3}), "AGV fault closure wrong")

    reassign = JointRepairProposal(
        fault_id="F-AGV",
        generation=1,
        base_revision=0,
        wagon_holds={2: True, 3: True},
        transport_actions=(
            TransportRepairAction(10, "reassign", agent_id=8, reason="healthy peer"),
        ),
    )
    current = {10: {"agent_id": 7, "commitment_tier": "soft"}}
    good = core.apply_proposal(reassign, current_assignments=current)
    require(good.accepted is True, f"healthy reassignment rejected: {good.violations}")
    require(
        core.state.transport_assignments[10]["agent_id"] == 8
        and core.state.transport_assignments[10]["commitment_tier"] == "uncommitted",
        "reassignment state wrong",
    )

    to_faulted = JointRepairProposal(
        fault_id="F-AGV",
        generation=1,
        base_revision=1,
        wagon_holds={2: True, 3: True},
        transport_actions=(TransportRepairAction(10, "reassign", agent_id=7),),
    )
    bad = core.apply_proposal(to_faulted, current_assignments=current)
    require(
        bad.accepted is False and "REASSIGN_TO_FAULTED_AGENT" in bad.reason_codes,
        "reassignment to faulted agent was not rejected",
    )

    route_core = JointRepairCore()
    route_scope = route_core.register_fault(
        RepairFault("F-ROUTE", "route_blockage", 200.0, resource="corridor:g1"),
        visible_jobs=(
            {
                "job_id": 30, "wagon_id": 4, "agent_id": 9, "phase": "outbound",
                "origin": "dock_0", "destination": "dock_1", "resource": "corridor:g1",
            },
        ),
    )
    require(route_scope.affected_jobs == frozenset({30}), "route blockage job scope wrong")
    route_current = {30: {"agent_id": 9, "commitment_tier": "soft"}}
    valid_route = JointRepairProposal(
        fault_id="F-ROUTE",
        generation=1,
        base_revision=0,
        wagon_holds={4: True},
        transport_actions=(TransportRepairAction(30, "preempt", agent_id=10),),
    )
    require(
        route_core.apply_proposal(valid_route, current_assignments=route_current).accepted,
        "valid route preemption rejected",
    )
    unhandled = JointRepairProposal(
        fault_id="F-ROUTE",
        generation=1,
        base_revision=1,
        wagon_holds={4: True},
    )
    missing = route_core.apply_proposal(unhandled, current_assignments=route_current)
    require(
        missing.accepted is False and "UNHANDLED_AFFECTED_JOB" in missing.reason_codes,
        "unhandled affected job was not rejected",
    )


def test_bay_outage_locks_bay_and_rejects_predecessor_or_locked_start() -> None:
    core = JointRepairCore()
    scope = core.register_fault(
        RepairFault(
            "F-BAY", "bay_outage", 300.0, stage="wheelset", resource="dock_0_wheelset_0",
        ),
        visible_jobs=(
            {"job_id": 40, "wagon_id": 5, "agent_id": 1, "destination": "dock_0_wheelset_0"},
        ),
    )
    require(scope.blocked_bays == frozenset({("wheelset", "dock_0_wheelset_0")}), "bay lock wrong")
    current = {40: {"agent_id": 1, "commitment_tier": "soft"}}
    base_actions = (TransportRepairAction(40, "hold"),)

    missing_quarantine = JointRepairProposal(
        fault_id="F-BAY", generation=1, base_revision=0,
        wagon_holds={5: True}, transport_actions=base_actions,
    )
    r1 = core.apply_proposal(missing_quarantine, current_assignments=current)
    require(
        not r1.accepted and "MISSING_BAY_QUARANTINE" in r1.reason_codes,
        "missing bay quarantine not rejected",
    )

    locked_start = JointRepairProposal(
        fault_id="F-BAY", generation=1, base_revision=0,
        wagon_holds={5: False},
        transport_actions=base_actions,
        bay_quarantine=frozenset({("wheelset", "dock_0_wheelset_0")}),
        operations_to_start=((5, "wheelset", "dock_0_wheelset_0", True),),
    )
    r2 = core.apply_proposal(locked_start, current_assignments=current)
    require(
        not r2.accepted and "LOCKED_BAY_OPERATION_START" in r2.reason_codes,
        "start in locked bay not rejected",
    )

    predecessor_bad = JointRepairProposal(
        fault_id="F-BAY", generation=1, base_revision=0,
        wagon_holds={5: False},
        transport_actions=base_actions,
        bay_quarantine=frozenset({("wheelset", "dock_0_wheelset_0")}),
        operations_to_start=((5, "assembly", "dock_0_assembly_0", False),),
    )
    r3 = core.apply_proposal(predecessor_bad, current_assignments=current)
    require(
        not r3.accepted and "PREDECESSOR_VIOLATION" in r3.reason_codes,
        "predecessor violation not rejected",
    )

    valid = JointRepairProposal(
        fault_id="F-BAY", generation=1, base_revision=0,
        wagon_holds={5: True},
        transport_actions=base_actions,
        bay_quarantine=frozenset({("wheelset", "dock_0_wheelset_0")}),
    )
    r4 = core.apply_proposal(valid, current_assignments=current)
    require(r4.accepted is True, f"valid bay repair rejected: {r4.violations}")
    require(core.state.bay_quarantine == {("wheelset", "dock_0_wheelset_0")}, "quarantine not committed")

    clear_attempt = JointRepairProposal(
        fault_id="F-BAY", generation=1, base_revision=1,
        wagon_holds={5: True}, transport_actions=base_actions,
        bay_quarantine=frozenset(),
    )
    r5 = core.apply_proposal(clear_attempt, current_assignments=current)
    require(
        not r5.accepted and "LOCKED_BAY_CLEARED" in r5.reason_codes,
        "clearing locked bay quarantine not rejected",
    )


def test_overlapping_rework_and_atomic_rollback_and_snapshot() -> None:
    core = JointRepairCore()
    scope = core.register_fault(
        RepairFault("F-REWORK", "rework", 400.0, wagon_id=1, stage="wheelset"),
        dependencies={1: (2,)},
        rework_pairs=((2, "coupler"),),
    )
    require(
        scope.rework_pairs == frozenset({(1, "wheelset"), (2, "coupler")}),
        "overlapping rework pairs wrong",
    )
    require(scope.affected_wagons == frozenset({1, 2}), "rework closure wrong")

    missing_recheck = JointRepairProposal(
        fault_id="F-REWORK", generation=1, base_revision=0,
        wagon_holds={1: True, 2: True},
        recheck_required=frozenset({(1, "wheelset")}),
        expected_reworks=2,
    )
    r1 = core.apply_proposal(missing_recheck)
    require(
        not r1.accepted and "MISSING_RECHECK" in r1.reason_codes,
        "missing recheck pair not rejected",
    )

    undercount = JointRepairProposal(
        fault_id="F-REWORK", generation=1, base_revision=0,
        wagon_holds={1: True, 2: True},
        recheck_required=frozenset({(1, "wheelset"), (2, "coupler")}),
        expected_reworks=1,
    )
    r2 = core.apply_proposal(undercount)
    require(
        not r2.accepted and "REWORK_UNDERCOUNT" in r2.reason_codes,
        "rework undercount not rejected",
    )

    valid = JointRepairProposal(
        fault_id="F-REWORK", generation=1, base_revision=0,
        wagon_holds={1: True, 2: True},
        recheck_required=frozenset({(1, "wheelset"), (2, "coupler")}),
        expected_reworks=2,
    )
    r3 = core.apply_proposal(valid)
    require(r3.accepted is True and core.revision == 1, "valid rework repair rejected")
    require(core.state.expected_reworks == 2 and len(core.state.recheck_queue) == 2, "rework state wrong")

    before = core.snapshot()
    core.register_fault(
        RepairFault("F-FAIL", "bay_outage", 500.0, stage="bogie_core", resource="dock_0_bogie_0"),
    )
    before_apply = core.snapshot()

    def exploding_commit(proposal, base_assignments):
        core.state.wagon_holds[99] = True
        core.state.bay_quarantine.add(("bogie_core", "dock_0_bogie_0"))
        core.state.revision += 1
        raise RuntimeError("injected commit failure")

    original_commit = core._commit_proposal
    core._commit_proposal = exploding_commit
    failing = JointRepairProposal(
        fault_id="F-FAIL", generation=core.generation, base_revision=core.revision,
        wagon_holds={0: True},
        bay_quarantine=frozenset({("bogie_core", "dock_0_bogie_0")}),
    )
    with pytest.raises(RuntimeError, match="rolled back"):
        core.apply_proposal(failing)
    core._commit_proposal = original_commit
    require(core.snapshot()["state"] == before_apply["state"], "rollback did not restore exact state")
    require(
        core.audit[-1]["accepted"] is False and core.audit[-1].get("rolled_back") is True,
        "rollback audit entry missing",
    )
    require(before["state"]["revision"] == 1, "pre-failure revision changed")

    restored = JointRepairCore()
    restored.restore(json.loads(json.dumps(core.snapshot(), allow_nan=False)))
    require(restored.snapshot() == core.snapshot(), "snapshot JSON restore not deterministic")


def test_repair_scope_and_core_integrate_with_physical_driver_jobs() -> None:
    spec = load_scenario("Workshop-F-100v2")
    workload = Workload((
        WagonSpec(0, 0.0, 600, (1600, 1350, 1050, 750), 720),
    ))
    driver = _Physical9PartDriver(
        spec,
        workload,
        Physical9PartConfig(
            fleet_size=10,
            horizon_s=1000.0,
            fleet_model="non_nested_5class",
        ),
    )
    driver.run()
    visible_jobs = []
    for job in driver.engine.jobs:
        leg = driver.job_legs.get(job.id)
        assigned = next(
            (agent.id for agent in driver.engine.agents
             if agent.job is not None and agent.job.id == job.id),
            None,
        )
        visible_jobs.append({
            "job_id": job.id,
            "wagon_id": leg.wagon_id if leg is not None else None,
            "agent_id": assigned,
            "phase": leg.phase if leg is not None else getattr(job, "phase", ""),
            "component": leg.kind if leg is not None else getattr(job, "component", None),
            "origin": job.origin,
            "destination": job.destination,
        })
    bay = driver.wagons[0].facilities["bogie"]
    core = JointRepairCore()
    scope = core.register_fault(
        RepairFault("F-REAL-BAY", "bay_outage", 600.0, stage="bogie_core", resource=bay),
        visible_jobs=visible_jobs,
    )
    require(0 in scope.affected_wagons, "real driver bogie outage did not map to wagon 0")
    require(scope.blocked_bays == frozenset({("bogie_core", bay)}), "real bay quarantine wrong")
    assigned_actions = tuple(
        TransportRepairAction(job_id, "hold")
        for job_id in sorted(scope.affected_jobs)
        if any(row["job_id"] == job_id and row["agent_id"] is not None for row in visible_jobs)
    )
    current = {
        row["job_id"]: {"agent_id": row["agent_id"], "commitment_tier": "soft"}
        for row in visible_jobs if row["agent_id"] is not None
    }
    proposal = JointRepairProposal(
        fault_id="F-REAL-BAY",
        generation=core.generation,
        base_revision=core.revision,
        wagon_holds={0: True},
        transport_actions=assigned_actions,
        bay_quarantine=frozenset({("bogie_core", bay)}),
    )
    result = verify_joint_repair_proposal(
        proposal,
        scope,
        current_generation=core.generation,
        current_revision=core.revision,
        current_assignments=current,
    )
    require(result.accepted is True, f"real driver repair rejected: {result.violations}")
    applied = core.apply_proposal(proposal, current_assignments=current)
    require(applied.accepted is True and core.state.bay_quarantine == {("bogie_core", bay)},
            "real driver joint repair did not commit")
