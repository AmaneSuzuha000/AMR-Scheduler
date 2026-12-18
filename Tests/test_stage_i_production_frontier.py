"""I4 opt-in production queue authority on the real nine-part driver."""
from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import asdict
from math import isfinite

import pytest

from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.unified_runtime.mes_wms_adapter import MesWmsStore
from amr_sched.unified_runtime.physical_9part_runtime import (
    Physical9PartConfig,
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.production_frontier import (
    ProductionOrderError,
    ProductionStartError,
)
from amr_sched.unified_runtime.r3_runtime import R3Config
from amr_sched.unified_runtime.scenario_loader import load_scenario


def require(condition: bool, message: str) -> None:
    """Keep checks active under optimized Python."""
    if not condition:
        raise AssertionError(message)


def _workload(*, single: bool = False) -> Workload:
    wagons = (
        WagonSpec(0, 0, 600, (300, 300, 300, 300), 600),
        WagonSpec(1, 0, 60, (300, 300, 300, 300), 600),
    )
    return Workload(wagons[:1] if single else wagons)


def _driver(mode: str = "coalesced_fifo", workload: Workload | None = None, **changes):
    values = dict(
        timing_profile="F1_default",
        fleet_size=4,
        horizon_s=30000,
        bay_capacities={"disassembly": 1},
        production_order_mode=mode,
    )
    values.update(changes)
    return _Physical9PartDriver(
        load_scenario("Workshop-F-100v2"), workload or _workload(), Physical9PartConfig(**values),
    )


def _start_review(driver: _Physical9PartDriver) -> None:
    driver.engine._advance_to(0)
    driver._review_and_pump()


@pytest.fixture(scope="module")
def matched_runs():
    result = {}
    for mode in ("coalesced_fifo", "shortest_eligible"):
        driver = _driver(
            mode,
            enable_r3_charging=True,
            r3_config=R3Config(enabled=True, h4_energy_audit=True),
        )
        result[mode] = (driver, driver.run())
    return result


def test_real_two_wagon_frontier_scores_actual_terminal_receipts_and_energy(matched_runs) -> None:
    expected = {
        "coalesced_fifo": ((0.0, 600.0), (600.0, 660.0), (1260.0, 1260.0)),
        "shortest_eligible": ((60.0, 660.0), (0.0, 60.0), (1260.0, 720.0)),
    }
    for mode, (driver, report) in matched_runs.items():
        first, second, scores = expected[mode]
        require(
            [(row["disassembly_start_s"], row["disassembly_end_s"]) for row in report.wagon_records]
            == [first, second], f"{mode} did not execute the stable queue oracle",
        )
        require(
            report.wagons_completed == 2 and report.verified_agv_legs_count == 36
            and report.physical_receipts["valid"], f"{mode} real terminal lifecycle did not close",
        )
        require(
            not report.ownership_violations and not report.genealogy_violations
            and not report.unmatched_parts and report.collisions == 0
            and report.exclusive_violations == 0 and report.deadlocks == 0,
            f"{mode} acquired physical or custody violations",
        )
        require(
            report.wms_deducted_consumables == {"bearing": 8, "seal": 8, "brake_shoe": 8},
            f"{mode} material accounting changed",
        )
        trace = report.production_order_trace
        require(trace is not None, f"{mode} has no production trace")
        decision = trace["decisions"][0]
        require(
            (decision["scores"]["coalesced_fifo"]["disassembly"],
             decision["scores"]["selected"]["disassembly"]) == scores,
            f"{mode} lost matched fixed-facility scores",
        )
        require(
            len(trace["operations"]) == 30
            and all(row["actual_start_s"] is not None and row["actual_finish_s"] is not None
                    for row in trace["operations"].values()),
            f"{mode} did not record every actual start and finish",
        )
        require(
            sum(row[1] == "picked" for row in driver.engine.event_log) == 36
            and sum(row[1] == "delivered" for row in driver.engine.event_log) == 36,
            f"{mode} engine receipts are incomplete or duplicated",
        )
        require(report.battery_acceptance["accepted"] is True, f"{mode} raw energy audit failed")
        for row in report.battery_summary["h4_energy_audit"]["per_agent"].values():
            require(
                isfinite(row["minimum_raw_energy_kwh"])
                and row["minimum_raw_energy_kwh"] >= row["reserve_energy_kwh"],
                f"{mode} has nonfinite or below-reserve actual energy",
            )
        json.dumps(report.to_dict(), sort_keys=True, allow_nan=False)


def test_singleton_legacy_and_coalesced_fifo_have_exact_event_and_report_parity() -> None:
    workload = Workload((WagonSpec(0, 0, 20, (40, 40, 30, 20), 20),))
    runs = []
    for mode in ("legacy", "coalesced_fifo"):
        driver = _driver(mode, workload, horizon_s=15000)
        runs.append((driver, driver.run()))
    legacy, fifo = runs
    require(legacy[0].engine.event_log == fifo[0].engine.event_log, "singleton event parity changed")
    require(
        {key: (op.started_s, op.finished_s) for key, op in legacy[0].operations.items()}
        == {key: (op.started_s, op.finished_s) for key, op in fifo[0].operations.items()},
        "singleton operation timestamps changed",
    )
    fifo_payload = fifo[1].to_dict()
    fifo_payload.pop("production_order_trace")
    require(legacy[1].to_dict() == fifo_payload, "legacy report shape or values changed")
    require("production_order_trace" not in legacy[1].to_dict(), "legacy acquired opt-in telemetry")


def test_active_slot_lease_does_not_compact_after_real_completion() -> None:
    driver = _driver(bay_capacities={"disassembly": 2})
    _start_review(driver)
    before = {row.op_key: row.locked_bay for row in driver.physical_projection().operations if row.active}
    require(
        before == {
            "W00000:disassembly:0": "bay:disassembly:shared#s0",
            "W00001:disassembly:1": "bay:disassembly:shared#s1",
        }, f"initial stable slot leases are wrong: {before}",
    )
    driver.engine._advance_to(60)
    after = {row.op_key: row.locked_bay for row in driver.physical_projection().operations if row.active}
    require(
        after == {"W00000:disassembly:0": "bay:disassembly:shared#s0"},
        f"active slot compacted after completion: {after}",
    )
    require(len(driver.active["disassembly"]) == 1, "capacity/active completion state is wrong")


def test_closed_queue_has_no_start_commitment_and_reviews_at_actual_opening() -> None:
    workload = Workload((WagonSpec(0, 30000, 20, (40, 40, 30, 20), 20),))
    driver = _driver(workload=workload, shift_hours=8, horizon_s=100000)
    driver.engine._advance_to(30000)
    driver._review_and_pump()
    operation = driver.operations["W00000:disassembly:0"]
    require(
        operation.started_s is None and not driver.active["disassembly"]
        and driver.queues["disassembly"][0] == operation.token,
        "closed queued operation acquired a false start or active commitment",
    )
    require(driver.engine.next_event_s == 86400, "next-opening review was not scheduled")
    driver.engine._advance_to(86400)
    driver._review_and_pump()
    require(
        operation.started_s == 86400 and driver.active["disassembly"][operation.token] == 86420,
        "actual opening did not own the start timestamp",
    )


def test_stale_duplicate_identity_capacity_and_assignment_guards() -> None:
    driver = _driver("shortest_eligible")
    driver.engine._advance_to(0)
    proposal = driver.build_production_order()
    driver._start_queued_operation("disassembly")
    with pytest.raises(ProductionOrderError, match="production revision"):
        driver.apply_production_order(proposal)

    active_driver = _driver("shortest_eligible")
    active_driver.engine._advance_to(0)
    active = active_driver.build_production_order({
        "disassembly": ("W00001:disassembly:1", "W00000:disassembly:0"),
    })
    applied = active_driver.apply_production_order(active)
    require(applied.started_tokens == ("W00001:disassembly:1",), "shortest real token did not start")
    with pytest.raises(ProductionOrderError, match="not outstanding"):
        active_driver.apply_production_order(active)
    require(len(active_driver.active["disassembly"]) == 1, "duplicate apply double-handled work")

    for field, value, message in (
        ("wagon_id", 99, "identity"),
        ("part_ids", ("wrong",), "identity"),
        ("facility", "wrong", "identity"),
        ("duration_s", 1.0, "identity"),
    ):
        candidate = _driver()
        candidate.engine._advance_to(0)
        plan = candidate.build_production_order()
        setattr(candidate.operations["W00000:disassembly:0"], field, value)
        with pytest.raises(ProductionOrderError, match=message):
            candidate.apply_production_order(plan)

    capacity = _driver()
    capacity.engine._advance_to(0)
    plan = capacity.build_production_order()
    capacity.capacities["disassembly"] = 2
    with pytest.raises(ProductionOrderError, match="capacities"):
        capacity.apply_production_order(plan)

    wms = _driver()
    wms.engine._advance_to(0)
    plan = wms.build_production_order()
    wms.wms.record_transaction("PUTAWAY", "bearing", 1, time_s=0, strict=False)
    with pytest.raises(ProductionOrderError, match="WMS revision"):
        wms.apply_production_order(plan)


@pytest.mark.parametrize("tokens", [
    ("W00000:disassembly:0",),
    ("W00000:disassembly:0", "W00000:disassembly:0"),
    ("W00000:disassembly:0", "W00000:assembly:0"),
])
def test_missing_duplicate_and_future_tokens_are_rejected(tokens) -> None:
    driver = _driver()
    driver.engine._advance_to(0)
    proposal = driver.build_production_order({"disassembly": tokens})
    with pytest.raises(ProductionOrderError, match="permutation"):
        driver.apply_production_order(proposal)
    require(len(driver.queues["disassembly"]) == 2, "rejected proposal changed the real queue")


def test_full_permutation_is_immutable_and_only_one_generation_is_outstanding() -> None:
    driver = _driver()
    driver.engine._advance_to(0)
    first = driver.build_production_order()
    second = driver.build_production_order()
    with pytest.raises(TypeError):
        first.orders["disassembly"] = ()
    with pytest.raises(TypeError):
        first.frontier.capacities["disassembly"] = 9
    with pytest.raises(ProductionOrderError, match="not outstanding"):
        driver.apply_production_order(first)
    require(second.generation == first.generation + 1, "proposal generation did not advance")


def test_injected_second_start_failure_rolls_back_every_writer_and_allows_fresh_retry() -> None:
    driver = _driver(bay_capacities={"disassembly": 2})
    driver.engine._advance_to(0)
    proposal = driver.build_production_order()
    before = {
        "queues": {stage: tuple(queue) for stage, queue in driver.queues.items()},
        "active": deepcopy(dict(driver.active)),
        "wms": asdict(driver.wms.snapshot()),
        "events": list(driver.engine.events),
        "sequence": driver.engine._event_sequence,
        "revision": driver.production_revision,
        "commits": set(driver.material_commits),
        "records": deepcopy({key: wagon.record for key, wagon in driver.wagons.items()}),
        "operations": {
            key: (op.started_s, op.finished_s, op.bay_slot) for key, op in driver.operations.items()
        },
    }
    original = driver._start_queued_operation
    calls = 0

    def fail_second(stage):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("injected start failure")
        return original(stage)

    driver._start_queued_operation = fail_second
    with pytest.raises(ProductionStartError, match="rolled back"):
        driver.apply_production_order(proposal)
    after = {
        "queues": {stage: tuple(queue) for stage, queue in driver.queues.items()},
        "active": deepcopy(dict(driver.active)),
        "wms": asdict(driver.wms.snapshot()),
        "events": list(driver.engine.events),
        "sequence": driver.engine._event_sequence,
        "revision": driver.production_revision,
        "commits": set(driver.material_commits),
        "records": {key: wagon.record for key, wagon in driver.wagons.items()},
        "operations": {
            key: (op.started_s, op.finished_s, op.bay_slot) for key, op in driver.operations.items()
        },
    }
    require(after == before, "guarded start rollback left a mutated writer")
    require(not driver._production_trace["operations"], "rollback retained a false actual start")
    driver._start_queued_operation = original
    retry = driver.apply_production_order(driver.build_production_order())
    require(
        len(retry.started_tokens) == 2 and len(driver.active["disassembly"]) == 2
        and len(driver.engine.events) == 2,
        "fresh generation did not start each rolled-back token exactly once",
    )


def test_real_material_frontier_probe_is_read_only_fifo_and_replenishment_closes() -> None:
    driver = _driver(bay_capacities={"disassembly": 2})
    driver.wms = MesWmsStore(
        driver.scenario, initial_inventory={"bearing": 0, "seal": 0, "brake_shoe": 0},
    )
    original = driver._review_and_pump
    observed = {}

    def hold_material_frontier():
        queue = driver.queues["wheelset"]
        if queue and len(queue) < 2:
            return
        if len(queue) >= 2 and "checked" not in observed:
            before = asdict(driver.wms.snapshot())
            before_queue = tuple(queue)
            frontier = driver.inspect_production_frontier()
            require(before == asdict(driver.wms.snapshot()), "readiness inspection mutated WMS")
            require(
                all(frontier.readiness[token].material_status == "stockout" for token in queue),
                "unprobed real stockout was falsely eligible",
            )
            orders = dict(frontier.orders)
            orders["wheelset"] = tuple(reversed(before_queue))
            proposal = driver.build_production_order(orders)
            with pytest.raises(ProductionOrderError, match="material stage must preserve real FIFO"):
                driver.apply_production_order(proposal)
            require(
                tuple(queue) == before_queue and before == asdict(driver.wms.snapshot()),
                "rejected material proposal changed queue or WMS",
            )
            observed["checked"] = True
            driver._review_and_pump = original
        return original()

    driver._review_and_pump = hold_material_frontier
    report = driver.run()
    require(observed.get("checked") is True, "two real wheelset receipts never formed a frontier")
    require(
        report.wagons_completed == 2 and report.verified_agv_legs_count == 36
        and report.wms_stockout_holds > 0,
        "legitimate stock holds/replenishment did not close the real lifecycle",
    )


def test_unstarted_queue_waits_for_real_receipts_then_drains_without_double_handling() -> None:
    driver = _driver("shortest_eligible")
    _start_review(driver)
    require(driver.queues["disassembly"], "contention fixture has no unstarted queue")
    found_delivery = False
    for _ in range(100):
        next_event = driver.engine.next_event_s
        require(next_event is not None, "real transport did not produce a delivery")
        driver.engine._advance_to(next_event)
        if any(row[1] == "delivered" for row in driver.engine.event_log[driver.log_cursor:]):
            found_delivery = True
            break
    require(found_delivery, "real delivered receipt was not observed")
    before = tuple(driver.queues["disassembly"])
    proposal = driver.build_production_order()
    with pytest.raises(ProductionOrderError, match="not drained"):
        driver.apply_production_order(proposal)
    require(tuple(driver.queues["disassembly"]) == before, "undrained receipt changed queue order")
    driver._consume_engine_log()
    if driver.engine.dirty:
        driver.engine._settle()
        driver._consume_engine_log()
    driver._review_and_pump()
    require(
        len(driver.observed_deliveries) == len(set(driver.observed_deliveries)),
        "same-tick receipt was handled twice",
    )


def test_opt_in_rejects_unsupported_combinations() -> None:
    for changes, message in (
        ({"decision_latency_mode": "fixed_s", "decision_latency_s": 1}, "zero decision latency"),
        ({"physical_policy": "strong_decoupled"}, "cannot be combined"),
        ({"process_topology_mode": "flat_4branch"}, "single_part nested_blocks"),
        ({"batching_contract": "legal_carrier_batched"}, "single_part nested_blocks"),
    ):
        with pytest.raises(ValueError, match=message):
            Physical9PartConfig(production_order_mode="shortest_eligible", **changes)
    with pytest.raises(RuntimeError, match="explicit production_order_mode"):
        _driver("legacy").inspect_production_frontier()


@pytest.mark.parametrize('slot', [0, 99, -1, True, 1.0])
def test_reject_preleased_queue_without_writes(slot):
    driver = _driver(bay_capacities={'disassembly': 2})
    driver.engine._advance_to(0)
    proposal = driver.build_production_order()
    op = driver.operations[driver.queues['disassembly'][0]]
    op.bay_slot = slot
    _check_rejected_lease(driver, proposal, 'queued operation')
    if type(slot) is not int or slot not in range(2):
        with pytest.raises(RuntimeError, match='Invalid bay-slot'):
            driver._lease_bay_slot(op)


def test_reject_valid_but_changed_active_lease_without_writes():
    driver = _driver(workload=_workload(single=True), bay_capacities={'disassembly': 2})
    _start_review(driver)
    proposal = driver.build_production_order()
    op = driver.operations[next(iter(driver.active['disassembly']))]
    op.bay_slot = 1 - op.bay_slot
    _check_rejected_lease(driver, proposal, 'bay state changed')


def _check_rejected_lease(driver, proposal, reason):
    def state():
        return (deepcopy(driver.queues), deepcopy(driver.active), driver.wms.snapshot(),
                list(driver.engine.events), driver.engine._event_sequence, driver.production_revision,
                [(k, op.started_s, op.finished_s, op.bay_slot) for k, op in driver.operations.items()])

    before = state()
    with pytest.raises(ProductionOrderError, match=reason):
        driver.apply_production_order(proposal)
    require(before == state(), 'invalid lease rejection mutated production state')
