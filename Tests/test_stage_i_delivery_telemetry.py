"""Opt-in D0 execution telemetry: observed intervals, parity, and censoring."""

from __future__ import annotations

import json
import math

from amr_sched.allocation.greedy import GreedyAllocator
from amr_sched.entities import Agv, Task, TaskPriority
from amr_sched.network import Edge, Network, Node
from amr_sched.planners.spacetime_astar import SpaceTimeAStarPlanner
from amr_sched.planners.static_dijkstra import StaticDijkstraPlanner
from amr_sched.reschedule import ReschedulePolicy
from amr_sched.reservation import Interval
from amr_sched.simulation import SimulationConfig, Simulator
from amr_sched.stage_i_delivery import (
    ASSIGNMENT_UTILIZATION_REASON,
    ATTRIBUTED_CONFLICT_REASON,
    DEVELOPMENT_SEEDS,
    POLICY_IDS,
    SMOKE_TASKS,
    build_work_tape,
    run_case,
)
from tools.benchmark_stage_i_delivery import main


def require(condition: bool, message: str) -> None:
    """Keep checks active under ``python -O``."""
    if not condition:
        raise AssertionError(message)


def one_edge(*, telemetry: bool = True, dt: float = 2.0):
    network = Network()
    network.add_node(Node("A", 0, 0, capacity=1))
    network.add_node(Node("B", 1, 0, capacity=1))
    network.add_edge(Edge("A", "B", 1))
    network.add_edge(Edge("B", "A", 1))
    simulator = Simulator(
        network,
        [Task("T", "A", "B")],
        [Agv("R", start_node="A")],
        SpaceTimeAStarPlanner(1, dt),
        GreedyAllocator(),
        SimulationConfig(
            dt=dt,
            max_steps=20,
            load_time=0,
            unload_time=0,
            idle_retreat=False,
            deadlock_timeout=0,
            execution_telemetry=telemetry,
        ),
    )
    return simulator


def test_hand_computed_tick_boundaries_units_and_default_result() -> None:
    # Zero handling still has the executor's minimum one-tick dwell. Assignment is
    # accepted at 0; movement commits at 1; delivery completes at 3; release ends
    # the executed tick at 4. Thus [0,4) is 8 s while legacy makespan is 3*2=6 s.
    result = one_edge().run()
    telemetry = result.execution_telemetry
    require(result.finished_step == 4 and result.tasks[0].complete_step == 3, "tick drift")
    require(telemetry["observed_end_seconds"] == 8, "observed duration ignored dt")
    require(result.makespan_seconds() == 6, "legacy makespan units changed")
    require(telemetry["commitments"] == [{
        "agv_id": "R", "task_id": "T", "start_step": 0, "end_step": 4,
        "end_reason": "release", "open_at_cutoff": False, "duration_steps": 4,
        "start_seconds": 0, "end_seconds": 8, "duration_seconds": 8,
    }], "commitment boundaries drift")
    fleet = telemetry["fleet"][0]
    require(fleet["movement_intervals"] == [{"start_step": 1, "end_step": 2}], "movement drift")
    require(fleet["committed_idle_intervals"] == [
        {"start_step": 0, "end_step": 1}, {"start_step": 2, "end_step": 4},
    ], "committed idle is not commitment minus movement")
    require(fleet["movement_seconds"] == 2 and fleet["committed_idle_seconds"] == 6, "idle units")
    require(fleet["movement_steps"] + fleet["idle_steps"] == fleet["observed_steps"], "movement/idle do not partition time")
    require(telemetry["fleet_assignment_utilization"] == 1.0, "closed commitment union drift")
    require(telemetry["attributed_conflict_count"] == 0, "free flow invented a conflict")

    plain = one_edge(telemetry=False).run()
    require(plain.execution_telemetry is None, "default simulator allocated a telemetry report")
    require(all(
        value == other or (isinstance(value, float) and math.isnan(value) and math.isnan(other))
        for (key, value), (other_key, other) in zip(
            plain.summary().items(), result.summary().items(), strict=True)
        if key == other_key
    ), "telemetry changed ordinary simulator KPIs")


def test_actual_wait_episode_has_attribution_and_merges_only_real_ticks() -> None:
    simulator = one_edge()
    # Static planning does not reserve around this injected executed resource block.
    simulator.planner = StaticDijkstraPlanner(1, 2)
    simulator.reset()
    simulator._res.reserve_node("B", Interval(0, 10), "BLOCKER")
    for _ in range(4):
        require(simulator.step_once(), "adversarial case terminated before its cutoff")
    result = simulator._build_result()
    telemetry = result.execution_telemetry
    require(result.conflict_wait_steps() == 3, "fixture did not execute three wait ticks")
    require(telemetry["attributed_conflict_wait_steps"] == 3, "executed waits were lost")
    require(telemetry["attributed_conflict_count"] == 1, "continuous episode was fragmented")
    episode = telemetry["conflict_episodes"][0]
    require((episode["start_step"], episode["end_step"]) == (1, 4), "wait boundaries drift")
    require(episode["duration_seconds"] == 6, "wait duration ignored dt")
    require(episode["segments"] == [{
        "task_id": "T", "cause": "destination_reservation", "resource_type": "node",
        "resource_id": "B", "blocking_agv_ids": ["BLOCKER"],
        "start_step": 1, "end_step": 4, "duration_steps": 3, "duration_seconds": 6,
    }], "wait cause/task/AGV/resource attribution drift")
    require(episode["agv_id"] == "R", "waiting AGV was not retained")
    require(not telemetry["fleet"][0]["movement_intervals"], "planned movement was counted")
    commitment = telemetry["commitments"][0]
    require(commitment["open_at_cutoff"] and commitment["end_reason"] == "cutoff", "open commitment hidden")
    require((commitment["start_step"], commitment["end_step"]) == (0, 4), "cutoff clipping drift")


def test_union_is_overlap_safe_and_zero_horizon_is_not_a_guessed_zero() -> None:
    merged = Simulator._union_intervals([(0, 5), (3, 8), (8, 10), (12, 12)])
    require(merged == [{"start_step": 0, "end_step": 10}], "interval union double-counted overlap")
    empty = Simulator(
        Network(), [], [],
        SpaceTimeAStarPlanner(1, 1), GreedyAllocator(),
        SimulationConfig(execution_telemetry=True),
    ).run()
    telemetry = empty.execution_telemetry
    require(telemetry["fleet_assignment_utilization"] is None, "empty denominator became zero")
    require(telemetry["commitment_denominator_steps"] == 0, "empty denominator drift")
    require(telemetry["attributed_conflict_count"] == 0, "empty execution invented conflicts")


def preemption_result():
    network = Network()
    for index, name in enumerate("ABCDE"):
        network.add_node(Node(name, index * 4, 0, capacity=2))
    for source, target in zip("ABC", "BCD"):
        network.add_edge(Edge(source, target, 4))
        network.add_edge(Edge(target, source, 4))
    normal = Task("normal", "C", "D")
    urgent = Task("urgent", "B", "A", release_step=1, priority=TaskPriority.URGENT)
    return Simulator(
        network, [normal, urgent], [Agv("R", start_node="A")],
        SpaceTimeAStarPlanner(1, 1), GreedyAllocator(),
        SimulationConfig(
            max_steps=200, load_time=2, unload_time=2, deadlock_timeout=0,
            idle_retreat=False, reschedule_policy=ReschedulePolicy.PREEMPT_UNPICKED,
            execution_telemetry=True,
        ),
    ).run()


def test_preemption_closes_old_commitment_and_reassignment_is_auditable() -> None:
    result = preemption_result()
    require(result.preemption_count == 1, "preemption fixture did not preempt")
    events = result.execution_telemetry["commitments"]
    require([(event["task_id"], event["start_step"], event["end_step"], event["end_reason"])
             for event in events] == [
        ("normal", 0, 4, "preemption"),
        ("urgent", 4, 13, "release"),
        ("normal", 13, 30, "release"),
    ], "preemption/reassignment intervals drift")
    require(result.execution_telemetry["fleet"][0]["commitment_intervals"] == [
        {"start_step": 0, "end_step": 30},
    ], "per-vehicle union did not join adjacent commitments")


def test_default_row_parity_and_incomplete_open_denominator() -> None:
    tape = build_work_tape(SMOKE_TASKS, 2, "high", DEVELOPMENT_SEEDS[0])
    plain = run_case(tape, POLICY_IDS[0])
    observed = run_case(tape, POLICY_IDS[0], execution_telemetry=True)
    replaced = {
        "fleet_assignment_utilization", "fleet_assignment_utilization_reason",
        "attributed_conflict_count", "attributed_conflict_reason",
    }
    ordinary = {key: value for key, value in observed.items() if key in plain and key not in replaced}
    expected = {key: value for key, value in plain.items() if key not in replaced}
    require(ordinary == expected, "opt-in changed schedules, counters, policy decisions, or ordinary row fields")
    require(plain["fleet_assignment_utilization"] is None, "default fabricated assignment KPI")
    require(plain["fleet_assignment_utilization_reason"] == ASSIGNMENT_UTILIZATION_REASON, "default reason drift")
    require(plain["attributed_conflict_count"] is None, "default fabricated conflict KPI")
    require(plain["attributed_conflict_reason"] == ATTRIBUTED_CONFLICT_REASON, "default reason drift")
    require("execution_telemetry" not in plain, "default row gained an observational payload")

    cutoff = run_case(tape, POLICY_IDS[0], max_steps=20, execution_telemetry=True)
    telemetry = cutoff["execution_telemetry"]
    require(cutoff["status"] == "INCOMPLETE", "cutoff censoring was hidden")
    require(cutoff["makespan_seconds"] is None and cutoff["punctuality_rate"] is None, "open outcomes fabricated")
    open_events = [event for event in telemetry["commitments"] if event["open_at_cutoff"]]
    require(len(open_events) == 1 and open_events[0]["end_step"] == 20, "open commitment was dropped")
    require(open_events[0]["duration_steps"] == 11, "open interval was not clipped to cutoff")
    require(telemetry["open_commitment_steps"] == 11, "open numerator was not retained")
    require(telemetry["commitment_denominator_steps"] == 40, "open vehicle-time denominator was dropped")
    expected = sum(agv["commitment_steps"] for agv in telemetry["fleet"]) / 40
    require(cutoff["fleet_assignment_utilization"] == expected, "censored utilization formula drift")


def test_real_six_run_cli_emits_both_four_kpi_views_and_compact_events(tmp_path) -> None:
    destination = tmp_path / "stage_i_telemetry_smoke.json"
    status = main([
        "--development-only", "--smoke", "--execution-telemetry", "--out-json", str(destination),
    ])
    require(status == 0, "opt-in real smoke returned nonzero")
    report = json.loads(destination.read_text(encoding="utf-8"))
    require(report["execution_telemetry_enabled"] and report["row_count"] == 6, "six runs not retained")
    require(report["status"] == "PASS" and report["invalid_or_incomplete_rows"] == 0, "real smoke failed")
    for row in report["rows"]:
        telemetry = row["execution_telemetry"]
        require(row["status"] == "COMPLETE" and row["tasks_completed"] == SMOKE_TASKS, "incomplete real row")
        require(row["attributed_conflict_wait_steps"] == row["aggregate_conflict_wait_steps"], "wait accounting drift")
        require(row["attributed_conflict_count"] == len(telemetry["conflict_episodes"]), "episode count drift")
        require(row["fleet_assignment_utilization_reason"] is None, "enabled KPI retained missing reason")
        require(row["attributed_conflict_reason"] is None, "enabled conflict retained missing reason")
        require(telemetry["legacy_four_kpis"]["observed_agv_busy_utilization"]
                == row["observed_agv_busy_utilization"], "legacy KPI view drift")
        require(telemetry["execution_four_kpis"]["fleet_assignment_utilization"]
                == row["fleet_assignment_utilization"], "new KPI view drift")
        require(telemetry["execution_four_kpis"]["makespan_seconds"] == row["makespan_seconds"], "makespan view drift")
        require(telemetry["execution_four_kpis"]["punctuality_rate"] == row["punctuality_rate"], "punctuality view drift")
        require(all(segment["cause"] and segment["resource_id"]
                    for episode in telemetry["conflict_episodes"] for segment in episode["segments"]),
                "conflict attribution is incomplete")
        require(not row["actuation_enabled"], "telemetry enabled actuation")
    json.dumps(report, allow_nan=False)
