"""Real nine-part driver integration tests for opt-in joint repair."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace

import pytest

from amr_sched.algorithms.repair_scope import (
    JointRepairProposal,
    RepairFault,
    TransportRepairAction,
)
from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.unified_runtime.mes_wms_adapter import MesWmsStore
from amr_sched.unified_runtime.physical_9part_runtime import (
    Physical9PartConfig,
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.scenario_loader import load_scenario


def require(condition: bool, message: str) -> None:
    """Keep checks active under optimized Python."""
    if not condition:
        raise AssertionError(message)


def _workload() -> Workload:
    return Workload((
        WagonSpec(0, 0.0, 600, (1600, 1350, 1050, 750), 720),
        WagonSpec(1, 0.0, 600, (1600, 1350, 1050, 750), 720),
    ))


def _driver(*, joint_repair: bool = True) -> _Physical9PartDriver:
    config = Physical9PartConfig(
        fleet_size=10,
        horizon_s=20000.0,
        fleet_model="non_nested_5class",
        physical_asrs_replenishment=True,
        enable_finished_putaway=True,
        facility_assignment_mode="balanced",
        enable_joint_repair=joint_repair,
        bay_capacities={"disassembly": 1},
    )
    driver = _Physical9PartDriver(load_scenario("Workshop-F-100v2"), _workload(), config)
    driver.wms = MesWmsStore(
        driver.scenario,
        initial_inventory={"bearing": 0, "seal": 0, "brake_shoe": 0},
    )
    return driver


def _nonhard_affected_actions(driver: _Physical9PartDriver, scope) -> tuple[TransportRepairAction, ...]:
    assignments = driver._repair_current_assignments()
    actions = []
    for job_id in sorted(scope.affected_jobs):
        row = assignments.get(job_id)
        if row is None or row["commitment_tier"] in {"hard", "irrevocable"}:
            continue
        actions.append(TransportRepairAction(job_id, "hold", reason=f"scope:{scope.fault_id}"))
    return tuple(actions)


def _proposal(driver: _Physical9PartDriver, scope) -> JointRepairProposal:
    required = sorted(set(scope.affected_wagons) | set(scope.material_wagons))
    return JointRepairProposal(
        fault_id=scope.fault_id,
        generation=driver.joint_repair.generation,
        base_revision=driver.joint_repair.revision,
        wagon_holds={int(wagon_id): True for wagon_id in required},
        transport_actions=_nonhard_affected_actions(driver, scope),
        bay_quarantine=frozenset(scope.blocked_bays),
        recheck_required=frozenset(scope.rework_pairs),
        expected_reworks=len(scope.rework_pairs),
    )


def _state(driver: _Physical9PartDriver) -> dict:
    return {
        "queues": {
            stage: tuple(queue) for stage, queue in driver.queues.items() if queue
        },
        "active": {
            stage: dict(tokens) for stage, tokens in driver.active.items() if tokens
        },
        "operations": {
            token: (operation.started_s, operation.finished_s, operation.bay_slot)
            for token, operation in driver.operations.items()
        },
        "wagon_records": {
            wagon_id: deepcopy(wagon.record)
            for wagon_id, wagon in driver.wagons.items()
        },
        "held_wagons": set(driver._repair_held_wagons),
        "quarantined_bays": set(driver._repair_quarantined_bays),
        "held_jobs": tuple(sorted(driver._repair_held_jobs)),
        "preferred_agent": dict(driver._repair_preferred_agent),
        "pending": tuple(sorted(driver.engine.pending)),
        "jobs": {
            job.id: (job.assigned_s, job.agent, job.picked_s, job.delivered_s)
            for job in driver.engine.jobs
        },
        "agents": {
            agent.id: (
                agent.job.id if agent.job is not None else None,
                agent.index,
                tuple(agent.steps),
            )
            for agent in driver.engine.agents
        },
        "event_log_len": len(driver.engine.event_log),
        "event_sequence": driver.engine._event_sequence,
        "dirty": driver.engine.dirty,
        "calendar_bookings": {
            key: list(entries)
            for key, entries in driver.engine.calendar.bookings.items()
        },
        "core_revision": driver.joint_repair.revision,
        "core_generation": driver.joint_repair.generation,
    }


def test_material_stockout_hold_blocks_ops_and_release_closes_bom() -> None:
    driver = _driver()
    observed: dict = {}

    def inject() -> None:
        time_s = float(driver.engine.now)
        scope = driver.register_joint_fault(
            RepairFault("F-MAT-1", "material_stockout", time_s, wagon_id=0, sku="bearing")
        )
        observed["scope"] = scope
        observed["actions"] = _proposal(driver, scope)
        verification = driver.apply_joint_repair(observed["actions"])
        observed["apply"] = verification
        observed["held_jobs"] = sorted(driver._repair_held_jobs)
        observed["pending_after"] = sorted(driver.engine.pending)
        observed["queued_wheelset"] = [
            token for token, operation in driver.operations.items()
            if operation.wagon_id == 0 and operation.stage == "wheelset"
            and operation.started_s is None
        ]

    def check_hold() -> None:
        time_s = float(driver.engine.now)
        started_during_hold = [
            (token, operation.started_s)
            for token, operation in driver.operations.items()
            if operation.wagon_id == 0 and operation.started_s is not None
            and 4000.0 < operation.started_s <= time_s
        ]
        observed["started_during_hold"] = started_during_hold
        observed["held_wagons_now"] = set(driver._repair_held_wagons)
        observed["wagon0_record_held"] = driver.wagons[0].record.get("repair_held")
        observed["asrs_delivered_during_hold"] = list(driver._asrs_jobs.values())

    def release() -> None:
        observed["release"] = driver.release_joint_repair()
        observed["quarantine_after_release"] = set(driver._repair_quarantined_bays)
        observed["held_wagons_after_release"] = set(driver._repair_held_wagons)
        observed["held_jobs_after_release"] = dict(driver._repair_held_jobs)
        observed["pending_after_release"] = sorted(driver.engine.pending)

    driver.engine._at(4000.0, inject)
    driver.engine._at(4300.0, check_hold)
    driver.engine._at(4500.0, release)
    report = driver.run()

    scope = observed["scope"]
    require(0 in scope.material_wagons and 0 in scope.affected_wagons, "stockout scope wrong")
    require("bearing" in scope.depleted_skus, "stockout sku missing from scope")
    require(
        any(
            driver.job_legs.get(job_id) is None
            and driver._asrs_jobs.get(job_id, {}).get("sku") == "bearing"
            for job_id in scope.affected_jobs
        ),
        "stockout scope did not include the physical bearing replenishment job",
    )
    require(observed["apply"].accepted is True, f"valid stockout repair rejected: {observed['apply'].violations}")
    require(observed["held_wagons_now"] == {0}, "held wagon not retained during repair")
    require(observed["wagon0_record_held"] is True, "wagon record lacks repair_held flag")
    require(
        observed["held_jobs"] and all(job_id not in observed["pending_after"] for job_id in observed["held_jobs"]),
        "held transport jobs were not removed from engine pending queue",
    )
    require(
        observed["started_during_hold"] == [],
        f"held wagon started operations during repair hold: {observed['started_during_hold']}",
    )
    require(
        observed["queued_wheelset"]
        and all(
            driver.operations[token].started_s is not None
            for token in observed["queued_wheelset"]
        ),
        "queued wheelset operations did not resume after release",
    )
    require(observed["release"].accepted is True, f"valid resolution rejected: {observed['release'].violations}")
    require(observed["held_wagons_after_release"] == set(), "held wagon flag was not cleared")
    require(driver._repair_held_wagons == set() and driver._repair_held_jobs == {}, "release did not clear holds")
    require(
        report.wagons_completed == 2 and report.wagons_incomplete == 0,
        "stockout repair run did not complete both wagons",
    )
    require(
        report.expected_legs_count == 36 and report.verified_agv_legs_count == 36
        and report.agv_required_coverage_pct == 100.0,
        "stockout repair run did not close 100% of BOM legs",
    )
    require(
        report.collisions == 0 and report.exclusive_violations == 0 and report.deadlocks == 0,
        "stockout repair run introduced safety violations",
    )
    require(
        report.asrs_replenishment_dispatches == report.asrs_replenishment_deliveries == 3,
        "stockout repair run did not complete all three physical ASRS replenishments",
    )
    require(
        report.wms_expected_consumables == report.wms_deducted_consumables,
        "stockout repair run broke strict WMS consumable conservation",
    )
    require(report.putaway_all_completed is True, "stockout repair run did not finish putaway")
    records = {int(row["wagon_id"]): row for row in report.wagon_records}
    require(records[0].get("repair_held") is False, "released wagon still reports repair_held")
    require(
        [entry["op"] for entry in driver.joint_repair.audit] == [
            "register_fault", "apply_proposal", "apply_proposal",
        ],
        "joint repair audit sequence is incomplete",
    )


def test_bay_outage_quarantine_blocks_bay_without_slot_leak() -> None:
    driver = _driver()
    observed: dict = {}

    def inject() -> None:
        time_s = float(driver.engine.now)
        bay = driver.wagons[0].facilities["bogie"]
        observed["bay"] = bay
        scope = driver.register_joint_fault(
            RepairFault("F-BAY-1", "bay_outage", time_s, stage="bogie_core", resource=bay)
        )
        observed["scope"] = scope
        proposal = _proposal(driver, scope)
        observed["proposal"] = proposal
        observed["apply"] = driver.apply_joint_repair(proposal)
        observed["quarantine_after_apply"] = set(driver._repair_quarantined_bays)
        observed["held_jobs"] = sorted(driver._repair_held_jobs)
        observed["pending_after"] = sorted(driver.engine.pending)

    def check_tick() -> None:
        bay = observed["bay"]
        active_bay_ops = [
            token for token, _finish in driver.active.get("bogie_core", {}).items()
            if driver.operations[token].facility == bay
        ]
        wagon0_bogie_ops = [
            (token, operation.started_s)
            for token, operation in driver.operations.items()
            if operation.wagon_id == 0 and operation.stage == "bogie_core"
        ]
        slots = [
            driver.operations[token].bay_slot
            for stage, tokens in driver.active.items()
            for token in tokens
        ]
        observed.setdefault("checks", []).append({
            "active_bay_ops": active_bay_ops,
            "wagon0_bogie_ops": wagon0_bogie_ops,
            "active_slots": slots,
            "healthy_wagon_core_ops": [
                (operation.token, operation.started_s, operation.finished_s)
                for operation in driver.operations.values()
                if operation.wagon_id == 1 and operation.stage == "bogie_core"
            ],
        })

    def release() -> None:
        observed["release"] = driver.release_joint_repair()
        observed["quarantine_after_release"] = set(driver._repair_quarantined_bays)

    driver.engine._at(1200.0, inject)
    driver.engine._at(2500.0, check_tick)
    driver.engine._at(3500.0, check_tick)
    driver.engine._at(4000.0, release)
    report = driver.run()

    bay = observed["bay"]
    scope = observed["scope"]
    require(scope.blocked_bays == frozenset({("bogie_core", bay)}), "bay quarantine scope wrong")
    require(observed["apply"].accepted is True, f"bay outage repair rejected: {observed['apply'].violations}")
    require(observed["quarantine_after_apply"] == {("bogie_core", bay)}, "quarantine not synced")
    require(
        observed["held_jobs"] and all(job_id not in observed["pending_after"] for job_id in observed["held_jobs"]),
        "bay outage hold did not detach affected transport jobs",
    )
    for tick in observed["checks"]:
        require(
            tick["active_bay_ops"] == [],
            f"quarantined bay started new bogie_core work: {tick['active_bay_ops']}",
        )
        require(
            all(started_s is None for _token, started_s in tick["wagon0_bogie_ops"]),
            f"held wagon0 bogie_core started before release: {tick['wagon0_bogie_ops']}",
        )
        require(
            len(tick["active_slots"]) == len(set(tick["active_slots"])),
            f"duplicate active bay-slot lease observed: {tick['active_slots']}",
        )
        require(
            any(
                started_s is not None and 1200.0 <= started_s <= 4000.0
                for _token, started_s, _finished_s in tick["healthy_wagon_core_ops"]
            ),
            "healthy wagon1 bogie_core failed to progress during wagon0 quarantine",
        )
    require(observed["release"].accepted is True, f"bay outage release rejected: {observed['release'].violations}")
    require(observed["quarantine_after_release"] == set(), "bay quarantine not cleared after release")
    require(
        report.wagons_completed == 2 and report.wagons_incomplete == 0,
        "bay outage recovery did not complete both wagons",
    )
    require(
        report.expected_legs_count == 36 and report.verified_agv_legs_count == 36
        and report.agv_required_coverage_pct == 100.0,
        "bay outage recovery did not close 100% of BOM legs",
    )
    require(
        report.collisions == 0 and report.exclusive_violations == 0 and report.deadlocks == 0,
        "bay outage recovery introduced safety violations",
    )
    bogie_ops = [
        operation for operation in driver.operations.values()
        if operation.wagon_id == 0 and operation.stage == "bogie_core"
    ]
    require(
        bogie_ops and all(
            operation.started_s is not None and operation.started_s >= 4000.0
            for operation in bogie_ops
        ),
        "wagon0 bogie_core did not start strictly after quarantine release",
    )


def test_invalid_proposals_and_disabled_flag_are_side_effect_free() -> None:
    disabled = _driver(joint_repair=False)
    require(disabled.joint_repair is None, "joint repair core allocated while disabled")
    with pytest.raises(RuntimeError, match="enable_joint_repair"):
        disabled.register_joint_fault(
            RepairFault("F-OFF", "material_stockout", 0.0, wagon_id=0, sku="bearing")
        )
    with pytest.raises(RuntimeError, match="enable_joint_repair"):
        disabled.release_joint_repair()

    driver = _driver()
    observed: dict = {}

    def probe() -> None:
        time_s = float(driver.engine.now)
        bay = driver.wagons[0].facilities["bogie"]
        observed["bay"] = bay
        scope = driver.register_joint_fault(
            RepairFault("F-INVALID", "bay_outage", time_s, stage="bogie_core", resource=bay)
        )
        observed["scope"] = scope
        before = _state(driver)
        observed["before"] = before
        # Missing required WIP holds.
        missing_hold = JointRepairProposal(
            fault_id=scope.fault_id,
            generation=driver.joint_repair.generation,
            base_revision=driver.joint_repair.revision,
            wagon_holds={},
            bay_quarantine=frozenset(scope.blocked_bays),
        )
        observed["missing_hold"] = driver.apply_joint_repair(missing_hold).to_dict()
        # Missing bay quarantine.
        missing_quarantine = JointRepairProposal(
            fault_id=scope.fault_id,
            generation=driver.joint_repair.generation,
            base_revision=driver.joint_repair.revision,
            wagon_holds={int(wagon_id): True for wagon_id in scope.affected_wagons},
        )
        observed["missing_quarantine"] = driver.apply_joint_repair(missing_quarantine).to_dict()
        # Hard/irrevocable delivered job mutation must be rejected.
        assignments = driver._repair_current_assignments()
        hard_job = next(
            job_id for job_id in sorted(scope.affected_jobs)
            if assignments.get(job_id, {}).get("commitment_tier") in {"hard", "irrevocable"}
        )
        hard_mutation = JointRepairProposal(
            fault_id=scope.fault_id,
            generation=driver.joint_repair.generation,
            base_revision=driver.joint_repair.revision,
            wagon_holds={int(wagon_id): True for wagon_id in scope.affected_wagons},
            transport_actions=(TransportRepairAction(hard_job, "hold", reason="illegal"),),
            bay_quarantine=frozenset(scope.blocked_bays),
        )
        observed["hard_mutation"] = driver.apply_joint_repair(hard_mutation).to_dict()
        observed["after"] = _state(driver)
        observed["audit_last"] = deepcopy(driver.joint_repair.audit[-1])
        # Stop the engine cleanly once the assertions have been captured.
        driver.config = replace(driver.config, horizon_s=time_s + 1.0)

    driver.engine._at(1200.0, probe)
    driver.run()

    require(
        "MISSING_WIP_HOLD" in observed["missing_hold"]["reason_codes"],
        f"missing WIP hold was not rejected: {observed['missing_hold']}",
    )
    require(
        "MISSING_BAY_QUARANTINE" in observed["missing_quarantine"]["reason_codes"],
        f"missing bay quarantine was not rejected: {observed['missing_quarantine']}",
    )
    require(
        "HARD_COMMITMENT_MUTATION" in observed["hard_mutation"]["reason_codes"],
        f"hard commitment mutation was not rejected: {observed['hard_mutation']}",
    )
    require(
        all(observed[key]["accepted"] is False for key in (
            "missing_hold", "missing_quarantine", "hard_mutation",
        )),
        "invalid proposal was accepted",
    )
    require(observed["before"] == observed["after"], "rejected proposal mutated driver state")
    require(
        observed["audit_last"]["op"] == "apply_proposal"
        and observed["audit_last"]["accepted"] is False
        and observed["audit_last"].get("rolled_back") is not True,
        "rejected verification audit entry malformed",
    )


def test_commit_failure_rolls_back_exact_snapshot_then_recovers() -> None:
    driver = _driver()
    observed: dict = {}

    def inject() -> None:
        time_s = float(driver.engine.now)
        scope = driver.register_joint_fault(
            RepairFault("F-ROLLBACK", "material_stockout", time_s, wagon_id=0, sku="bearing")
        )
        proposal = _proposal(driver, scope)
        observed["proposal"] = proposal
        observed["core_before"] = driver.joint_repair.snapshot()
        observed["before"] = _state(driver)
        original_commit = driver._commit_joint_repair

        def exploding_commit(proposal_arg, current_assignments):
            original_commit(proposal_arg, current_assignments)
            driver._repair_held_wagons.add(999)
            driver._repair_preferred_agent[9999] = 1
            driver.wagons[0].record["repair_held"] = "corrupted"
            driver.engine.event_log.append((float(driver.engine.now), "injected", 999))
            raise RuntimeError("injected driver commit failure")

        driver._commit_joint_repair = exploding_commit
        try:
            try:
                driver.apply_joint_repair(proposal)
            except RuntimeError as exc:
                observed["error"] = str(exc)
            else:
                observed["error"] = None
        finally:
            driver._commit_joint_repair = original_commit
        observed["after_failure"] = _state(driver)
        observed["core_after_failure"] = driver.joint_repair.snapshot()
        observed["audit_after_failure"] = deepcopy(driver.joint_repair.audit[-1])
        # The exact same proposal must still verify and apply after rollback.
        observed["retry"] = driver.apply_joint_repair(proposal).to_dict()

    def release() -> None:
        observed["release"] = driver.release_joint_repair().to_dict()

    driver.engine._at(4000.0, inject)
    driver.engine._at(4500.0, release)
    report = driver.run()

    require(
        observed.get("error") is not None
        and "joint repair commit rolled back" in observed["error"],
        f"commit failure did not surface rollback error: {observed.get('error')}",
    )
    require(
        observed["before"] == observed["after_failure"],
        "driver state diverged after rolled-back commit failure",
    )
    require(
        observed["core_after_failure"]["state"] == observed["core_before"]["state"],
        "joint repair core state was not restored after rollback",
    )
    require(
        observed["audit_after_failure"]["accepted"] is False
        and observed["audit_after_failure"].get("rolled_back") is True,
        "rollback audit entry missing or malformed",
    )
    require(observed["retry"]["accepted"] is True, f"retry after rollback rejected: {observed['retry']}")
    require(observed["release"]["accepted"] is True, f"release rejected: {observed['release']}")
    require(
        report.wagons_completed == 2 and report.wagons_incomplete == 0
        and report.verified_agv_legs_count == 36 and report.agv_required_coverage_pct == 100.0,
        "post-rollback retry did not close the run",
    )
    require(
        report.collisions == 0 and report.exclusive_violations == 0 and report.deadlocks == 0,
        "post-rollback retry introduced safety violations",
    )
