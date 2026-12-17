"""C0 identity-preserving physical projection on the real nine-part driver."""
from __future__ import annotations

import json
from dataclasses import FrozenInstanceError, replace

import pytest

from amr_sched.algorithms.unified_shop_model import UnifiedShopModel
from amr_sched.cvcr.commitment import TIER_EXECUTING_HARD, TIER_UNCOMMITTED
from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.unified_runtime.mes_wms_adapter import MesWmsStore
from amr_sched.unified_runtime.physical_9part_runtime import (
    Physical9PartConfig,
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.physical_projection import (
    PhysicalEligibleEdge,
    project_physical_shop,
)
from amr_sched.unified_runtime.scenario_loader import load_scenario


class _ProjectionCaptured(Exception):
    pass


def require(condition: bool, message: str) -> None:
    """Keep every check active under ``python -O``."""
    if not condition:
        raise AssertionError(message)


def _workload(*, future_variant: bool = False) -> Workload:
    first = WagonSpec(0, 0, 20, (40, 40, 30, 20), 20)
    if not future_variant:
        return Workload((first,))
    # Only the unreleased wagon differs between the two causal-noninterference inputs.
    second = WagonSpec(1, 5000, 20, (40, 40, 30, 20), 20)
    changed = replace(second, disassembly_s=900, assembly_s=800, service_s=(900, 800, 700, 600))
    return Workload((first, changed))


def _driver(workload: Workload | None = None, **overrides) -> _Physical9PartDriver:
    values = dict(
        batching_contract="single_part",
        process_topology_mode="nested_blocks",
        timing_profile="F1_default",
        fleet_size=4,
        horizon_s=15000,
    )
    values.update(overrides)
    return _Physical9PartDriver(
        load_scenario("Workshop-F-100v2"),
        workload or _workload(),
        Physical9PartConfig(**values),
    )


def _capture_before_dispatch(
    driver: _Physical9PartDriver,
    *,
    stop: bool = True,
    mutate=None,
    include_locked: bool = False,
):
    """Observe the actual engine immediately before ``_dispatch_body``."""
    captured = {}
    original = driver.engine._dispatch_body

    def observe(joint):
        at_first_tick = driver.engine.now == 20 and "tick20" not in captured
        at_locked_tick = (
            include_locked and "tick20" in captured and "locked" not in captured
            and any(agent.job is not None for agent in driver.engine.agents)
        )
        if at_first_tick or at_locked_tick:
            if mutate is not None:
                mutate(driver)
            projection = driver.physical_projection()
            captured["locked" if at_locked_tick else "tick20"] = projection
            if at_first_tick:
                captured["job_wagons"] = tuple(job.wagon for job in driver.engine.jobs)
            if stop:
                raise _ProjectionCaptured
        return original(joint)

    driver.engine._dispatch_body = observe
    if stop:
        try:
            driver.run()
        except _ProjectionCaptured:
            pass
        require(captured, "real driver never reached the requested pre-dispatch observer")
        return captured
    report = driver.run()
    return captured, report


def _model(view):
    snapshot = view.to_causal_shop_snapshot()
    model = UnifiedShopModel(snapshot)
    evaluation = model.full_evaluate_reference(model.initial_decision)
    require(evaluation.feasible, "converted physical DAG is not evaluator-feasible")
    require(evaluation.trial is not None, "feasible evaluation has no schedule slots")
    return model, evaluation


def _op(model, key: str):
    return next(operation for operation in model.instance.operations if operation.key == key)


def _with_locked_bogies(view, delays: tuple[float, float]):
    snapshot = view.to_causal_shop_snapshot()
    bogies = sorted(
        (leg for leg in snapshot.decision_transports if leg.component == "bogie"),
        key=lambda leg: leg.job_id,
    )
    require(len(bogies) == 2, "real fixture must contain two pending bogies")
    locked = tuple(
        replace(
            leg, locked=True, assigned_agent=index,
            remaining_delivery_s=delays[index], remaining_total_s=delays[index],
            eligible_agents=(), empty_time_by_agent={}, loaded_time_by_agent={},
            dock_time_by_agent={},
        )
        for index, leg in enumerate(bogies)
    )
    bogie_ids = {leg.job_id for leg in bogies}
    return replace(
        snapshot,
        locked_transports=(*snapshot.locked_transports, *locked),
        decision_transports=tuple(
            leg for leg in snapshot.decision_transports if leg.job_id not in bogie_ids
        ),
    )


def _with_actual_wheelset_returns(view, delays: tuple[float, ...], *, locked: bool):
    require(len(delays) == 4, "exactly four wheelset perturbations are required")
    nominal = tuple(
        leg for leg in view.nominal_legs if leg.phase == "nested_return"
    )
    require(len(nominal) == 4, "real fixture must contain four nominal wheelset returns")
    actual = []
    for index, (leg, delay) in enumerate(zip(nominal, delays, strict=True)):
        job_id = 100 + index
        edges = () if locked else (PhysicalEligibleEdge(job_id, 1, 0.0, delay, 0.0),)
        actual.append(replace(
            leg,
            status="locked" if locked else "decision",
            job_id=job_id,
            job_id_unavailable_reason=None,
            released_s=view.now_s,
            ready_s=view.now_s,
            ready_unavailable_reason=None,
            locked=locked,
            committed=locked,
            commitment_tier=TIER_EXECUTING_HARD if locked else TIER_UNCOMMITTED,
            assigned_agent=index if locked else None,
            remaining_delivery_s=delay if locked else 0.0,
            remaining_total_s=delay if locked else 0.0,
            eligible_edges=edges,
        ))
    wheel_keys = {leg.leg_key for leg in nominal}
    changed = replace(
        view,
        transports=(*view.transports, *actual),
        nominal_legs=tuple(
            leg for leg in view.nominal_legs if leg.leg_key not in wheel_keys
        ),
    )
    return changed, tuple(leg.leg_key for leg in nominal)


def test_real_predispatch_projection_evaluator_and_default_parity() -> None:
    baseline = _driver().run().to_dict()
    captured, observed = _capture_before_dispatch(_driver(), stop=False, include_locked=True)
    require(observed.to_dict() == baseline, "observational projection changed default run results")

    view = captured["tick20"]
    require(view.now_s == 20.0, "projection is not at the actual preselection tick")
    require(len(view.wagons) == 1, "inducted wagon is missing")
    require(len(view.transports) == 5, "five released outbound jobs are missing")
    require(len(view.nominal_legs) == 13, "unreleased nominal legs leaked into candidates or disappeared")
    require(len(view.operations) == 14, "remaining serial production DAG is incomplete")
    require(not view.deliveries, "unrealized deliveries appeared at t=20")
    require(all(not leg.locked for leg in view.transports), "pending jobs were falsely locked")
    require(captured["job_wagons"] == (None,) * 5, "projection mutated engine job wagon identity")
    b1 = next(leg for leg in view.transports if leg.part_ids == ("W00000/B1",))
    valve = next(leg for leg in view.transports if leg.component == "brake_valve")
    require(b1.remaining_sibling_leg_keys == ("W00000/B2:outbound",), "bogie sibling identity is wrong")
    require(not b1.last_kit and valve.last_kit, "last-kit status is not serial-group specific")
    wheel = next(leg for leg in view.nominal_legs if leg.component == "wheelset")
    require(wheel.parent_id in {"W00000/B1", "W00000/B2"}, "wheelset lost its parent bogie")
    require(wheel.predecessor_operation_keys, "nominal leg lost its predecessor operation identity")

    payload = view.to_dict()
    json.dumps(payload, allow_nan=False, sort_keys=True)
    nominal = payload["nominal_legs"][0]
    require(nominal["job_id"] is None and nominal["job_id_unavailable_reason"], "nominal job null lacks reason")
    require(nominal["ready_s"] is None and nominal["ready_unavailable_reason"], "nominal ready null lacks reason")
    with pytest.raises(FrozenInstanceError):
        view.now_s = 21.0
    with pytest.raises(TypeError):
        view.bay_frontier_s["new"] = 1.0

    snapshot = view.to_causal_shop_snapshot()
    require(len(snapshot.wagons) == 1 and len(snapshot.decision_transports) == 5, "causal conversion lost physical state")
    require(len(snapshot.locked_transports) == 0, "causal conversion locked pending work")
    require(len(snapshot.bay_ops) == 27, "causal conversion dropped operations or nominal recourse")
    require(all(leg.wagon_id == 0 for leg in snapshot.decision_transports), "conversion lost wagon identity without mutating jobs")
    model, evaluation = _model(view)
    require(
        model.current_evaluation().lex_objective == evaluation.lex_objective,
        "incremental and full physical evaluations differ",
    )
    require(observed.wagons_completed == 1, "tiny real run is unexpectedly incomplete")
    require(observed.verified_agv_legs_count == 18, "tiny real run no longer has 18 receipts")

    locked_view = captured["locked"]
    require(any(leg.locked and leg.committed for leg in locked_view.transports), "real locked movement was not captured")
    require(locked_view.wagons[0].terminal_operation_key in {op.op_key for op in locked_view.operations}, "incomplete wagon vanished")
    require(locked_view.deliveries or locked_view.transports, "locked incomplete state dropped all movement history")
    for operation in locked_view.operations:
        if operation.active:
            require(operation.locked and operation.locked_bay in operation.compatible_bays, "active operation has no locked bay")
            require(operation.calendar_floor_finish_s >= locked_view.now_s, "active operation finish moved into the past")
    _model(locked_view)


def test_unreleased_wagon_noninterference_and_equal_sibling_order() -> None:
    baseline = _capture_before_dispatch(_driver(_workload()))["tick20"]
    future = _capture_before_dispatch(_driver(_workload(future_variant=True)))["tick20"]
    require(future.to_dict() == baseline.to_dict(), "unreleased wagon changed projected physical state")
    require(
        future.to_causal_shop_snapshot().decision_transports
        == baseline.to_causal_shop_snapshot().decision_transports,
        "unreleased wagon changed feasible transport candidates",
    )

    def reverse_equal_type_order(driver):
        driver.engine.pending = dict(reversed(tuple(driver.engine.pending.items())))

    reversed_view = _capture_before_dispatch(
        _driver(), mutate=reverse_equal_type_order,
    )["tick20"]
    require(reversed_view.to_dict() == baseline.to_dict(), "pending insertion order changed deterministic projection")
    require(
        tuple(leg.job_id for leg in baseline.transports) == (0, 1, 2, 3, 4),
        "job IDs are not the deterministic final tie key",
    )
    for leg in baseline.transports:
        agent_ids = tuple(edge.agent_id for edge in leg.eligible_edges)
        require(agent_ids == tuple(sorted(agent_ids)), "eligible sibling edges have unstable ordering")


def test_two_bogie_last_arrival_perturbations_locked_and_pending() -> None:
    view = _capture_before_dispatch(_driver())["tick20"]
    b1 = "W00000:bogie_disassemble:W00000/B1"
    b2 = "W00000:bogie_disassemble:W00000/B2"
    completion_by_delay = {}
    for delays in ((5000.0, 5300.0), (5300.0, 5000.0)):
        model = UnifiedShopModel(_with_locked_bogies(view, delays))
        evaluation = model.full_evaluate_reference(model.initial_decision)
        require(evaluation.feasible and evaluation.trial is not None, "locked bogie perturbation is infeasible")
        slots = evaluation.trial.slots
        require(slots[b1].start == 20.0 + delays[0], "B1 did not wait for its own locked serial")
        require(slots[b2].start == 20.0 + delays[1], "B2 did not wait for its own locked serial")
        completion_by_delay[delays] = slots["completion:w:0"].end
    require(
        completion_by_delay[5000.0, 5300.0] == completion_by_delay[5300.0, 5000.0],
        "equal bogies lost symmetry when their last-arrival delays were swapped",
    )

    model, _ = _model(view)
    require(_op(model, b1).predecessors == ("tr:0",), "B1 sibling transport was overwritten")
    require(_op(model, b2).predecessors == ("tr:1",), "B2 sibling transport was overwritten")
    swapped = replace(
        model.initial_decision,
        transport_order=(1, 0, *tuple(jid for jid in model.initial_decision.transport_order if jid not in {0, 1})),
    )
    forward_eval = model.full_evaluate_reference(model.initial_decision)
    swapped_eval = model.full_evaluate_reference(swapped)
    require(forward_eval.feasible and swapped_eval.feasible, "swapped equal-type pending order is infeasible")
    require(
        forward_eval.lex_objective == swapped_eval.lex_objective,
        "equal sibling queue order changed their identities or durations",
    )
    require(_op(model, b1).predecessors == ("tr:0",), "pending order swap rewired B1")


def test_four_wheelset_join_parents_locked_and_pending_both_directions() -> None:
    view = _capture_before_dispatch(_driver())["tick20"]
    for locked in (False, True):
        for delays in ((5000.0, 5300.0, 5400.0, 5700.0), (5300.0, 5000.0, 5700.0, 5400.0)):
            changed, wheel_keys = _with_actual_wheelset_returns(view, delays, locked=locked)
            model, evaluation = _model(changed)
            slots = evaluation.trial.slots
            for parent, child_keys in (("W00000/B1", wheel_keys[:2]), ("W00000/B2", wheel_keys[2:])):
                reassembly = f"W00000:bogie_reassemble:{parent}"
                operation = _op(model, reassembly)
                expected_jobs = {
                    100 + wheel_keys.index(key) for key in child_keys
                }
                actual_jobs = {
                    int(key.split(":")[1]) for key in operation.predecessors
                    if key.startswith(("tr:", "tr_locked:"))
                }
                require(actual_jobs == expected_jobs, f"{parent} lost a wheelset parent")
                prefix = "tr_locked" if locked else "tr"
                last_arrival = max(slots[f"{prefix}:{job_id}"].end for job_id in expected_jobs)
                require(slots[reassembly].start >= last_arrival, f"{parent} started before its last wheelset")
            assembly = _op(model, "W00000:assembly:0")
            assembly_jobs = {
                int(key.split(":")[1]) for key in assembly.predecessors
                if key.startswith(("tr:", "tr_locked:"))
            }
            require(assembly_jobs == {100, 101, 102, 103}, "assembly lost direct wheelset serial parents")
            require(
                slots[assembly.key].start >= max(
                    slots[f"{'tr_locked' if locked else 'tr'}:{job_id}"].end
                    for job_id in assembly_jobs
                ),
                "assembly started before a wheelset serial arrived",
            )


def test_actual_payload_idle_and_charging_eligibility_no_fallback() -> None:
    baseline = _capture_before_dispatch(_driver())["tick20"]
    by_component = {
        component: next(leg for leg in baseline.transports if leg.component == component)
        for component in ("bogie", "coupler", "brake_valve")
    }
    require(tuple(edge.agent_id for edge in by_component["bogie"].eligible_edges) == (0,), "bogie payload/route eligibility is wrong")
    require(tuple(edge.agent_id for edge in by_component["coupler"].eligible_edges) == (0, 1, 3), "coupler payload/route eligibility is wrong")
    require(tuple(edge.agent_id for edge in by_component["brake_valve"].eligible_edges) == (0, 1, 2, 3), "valve eligibility is wrong")

    def hold_every_idle_agent(driver):
        driver.engine._fleet_unavailable.update(driver.engine.idle)

    held = _capture_before_dispatch(_driver(), mutate=hold_every_idle_agent)["tick20"]
    require(not any(agent.dispatchable for agent in held.agents), "charging/unavailable agents remained dispatchable")
    require(all(not leg.eligible_edges for leg in held.transports), "empty idle set fell back to all agents")
    snapshot = held.to_causal_shop_snapshot()
    require(all(not leg.eligible_agents for leg in snapshot.decision_transports), "conversion resurrected ineligible edges")


def test_stockout_hold_and_material_recourse_from_real_driver() -> None:
    driver = _driver()
    driver.wms = MesWmsStore(
        driver.scenario,
        initial_inventory={"bearing": 0, "seal": 0, "brake_shoe": 0},
    )
    captured = {}
    original_consume = driver._consume_engine_log

    def observe_settled_material_queue():
        result = original_consume()
        active_holds = tuple(
            row for row in (driver.wms.snapshot().stockout_holds or {}).values()
            if row["released_s"] is None
        )
        if active_holds and "view" not in captured:
            captured["view"] = driver.physical_projection()
        return result

    driver._consume_engine_log = observe_settled_material_queue
    report = driver.run()
    require("view" in captured, "real stockout never reached a physical operation queue")
    view = captured["view"]
    require(view.material_holds, "active material hold disappeared from projection")
    held_operation = next(op for op in view.operations if op.material_hold_keys)
    require(held_operation.ready_s is None and held_operation.ready_unavailable_reason, "held operation was falsely ready")
    require(held_operation.queued and not held_operation.active, "material hold did not remain queued")
    snapshot = view.to_causal_shop_snapshot()
    require(snapshot.wms_allocations, "material hold was not converted to explicit recourse")
    require(all(alloc.replenish_job_id is None for alloc in snapshot.wms_allocations), "fake replenishment transport was injected")
    model, _ = _model(view)
    require(
        _op(model, held_operation.op_key).release >= view.now_s + 600.0,
        "material hold did not constrain evaluator release",
    )
    require(report.wagons_completed == 1 and report.verified_agv_legs_count == 18, "stockout fixture did not close through real events")


def test_shift_closure_remaining_work_and_resume_frontier() -> None:
    workload = Workload((
        WagonSpec(0, 0, 40000, (40, 40, 30, 20), 20),
        WagonSpec(1, 30000, 20, (40, 40, 30, 20), 20),
    ))
    driver = _driver(workload, shift_hours=8, horizon_s=100000)
    captured = {}
    original_advance = driver.engine._advance_to

    def observe_closed_shift(target_s):
        result = original_advance(target_s)
        if driver.engine.now == 30000:
            captured["view"] = driver.physical_projection()
            raise _ProjectionCaptured
        return result

    driver.engine._advance_to = observe_closed_shift
    with pytest.raises(_ProjectionCaptured):
        driver.run()
    view = captured["view"]
    active = next(
        operation for operation in view.operations
        if operation.wagon_id == 0 and operation.stage == "disassembly"
    )
    require(active.active and active.locked, "calendar fixture did not retain active disassembly")
    require(active.remaining_work_s == 11200.0, "closure consumed open work incorrectly")
    require(active.calendar_floor_finish_s == 97600.0, "calendar resume/finish frontier is wrong")
    require(active.release_floor_s == 30000.0 and active.ready_s == 30000.0, "paused active operation lost its current state")
    require(
        view.bay_frontier_s["bay:assembly:shared#s0"] == 86400.0,
        "free bay did not wait for the next production opening",
    )
    future_assembly = next(
        operation for operation in view.operations
        if operation.wagon_id == 0 and operation.stage == "assembly"
    )
    require(future_assembly.release_floor_s == 86400.0, "nominal work ignored the closure")
    snapshot = view.to_causal_shop_snapshot()
    converted = next(
        operation for operation in snapshot.bay_ops
        if operation.op_key == active.op_key
    )
    require(converted.duration_s == 67600.0, "active elapsed conversion omitted the closure")
    require(converted.locked and converted.locked_bay == active.locked_bay, "closure conversion lost bay lock")


def test_unsupported_modes_and_adversarial_dropped_job_fail_explicitly() -> None:
    flat = _driver(process_topology_mode="flat_4branch")
    with pytest.raises(ValueError, match="nested_blocks"):
        project_physical_shop(flat)
    batched = _driver(batching_contract="legal_carrier_batched")
    with pytest.raises(ValueError, match="single_part"):
        project_physical_shop(batched)

    def drop_pending_job(driver):
        driver.engine.pending.pop(0)

    with pytest.raises(ValueError, match="not exactly pending or locked"):
        _capture_before_dispatch(_driver(), mutate=drop_pending_job)
