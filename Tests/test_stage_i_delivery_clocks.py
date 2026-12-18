"""Actual-arrival clocks, execution evidence, and D0 source provenance."""

from __future__ import annotations

import json
import math
from collections import Counter
from copy import deepcopy
from hashlib import sha1, sha256
from pathlib import Path

import pytest

import amr_sched.stage_i_delivery as delivery
from amr_sched.allocation.greedy import GreedyAllocator
from amr_sched.cvcr.p2_perturbation import ExecutionPerturbationModel, P2PerturbationConfig
from amr_sched.entities import Agv, Task, TaskStatus
from amr_sched.network import Edge, Network, Node
from amr_sched.planners.spacetime_astar import SpaceTimeAStarPlanner
from amr_sched.planners.static_dijkstra import StaticDijkstraPlanner
from amr_sched.reservation import Interval
from amr_sched.scenarios import ScenarioConfig, generate_scenario
from amr_sched.simulation import Hop, SimulationConfig, Simulator, _Job
from amr_sched.stage_i_delivery import (
    POLICY_IDS,
    design_manifest,
    provenance_rejection_reasons,
    run_suite,
    source_manifest,
    source_provenance,
    validate_task_clock_evidence,
    verify_delivery_report,
    verify_source_report,
)
from amr_sched.workshop import WorkshopScene, legal_task_pairs, parking_slots
from Tests.test_external_handling import build, heartbeat, receipt
from tools.benchmark_stage_i_delivery import main


def require(condition: bool, message: str) -> None:
    """Keep checks active under ``python -O``."""
    if not condition:
        raise AssertionError(message)


def make_sim(*, dt: float = 1.0, telemetry: bool = False, due: int = 12, perturbation=None,
             clock_mode: str = "actual_arrival"):
    network = Network()
    for name, x in (("A", 0), ("B", 1), ("C", 2)):
        network.add_node(Node(name, x, 0, capacity=1))
    for src, dst in (("A", "B"), ("B", "C")):
        network.add_edge(Edge(src, dst, 1))
        network.add_edge(Edge(dst, src, 1))
    simulator = Simulator(
        network,
        [Task("T", "B", "C", due_step=due)],
        [Agv("R", start_node="A")],
        SpaceTimeAStarPlanner(1, dt),
        GreedyAllocator(),
        SimulationConfig(
            dt=dt, max_steps=60, load_time=5, unload_time=5,
            idle_retreat=False, deadlock_timeout=0, execution_telemetry=telemetry,
            execution_clock_mode=clock_mode,
        ),
        perturbation_model=perturbation,
    )
    simulator.reset()
    return simulator


def delayed_result(leg: str, *, telemetry: bool = False):
    simulator = make_sim(telemetry=telemetry)
    injected = False
    arrival_claim = None
    while simulator.step_once():
        job = simulator._jobs.get("R")
        transit = simulator._transit.get("R")
        if job and transit and job.leg == leg and not injected:
            simulator._transit["R"] = (*transit[:3], transit[3] + 7)
            injected = True
        event = simulator._task_clocks.get("T")
        if (leg == "to_dropoff" and arrival_claim is None and event is not None
                and event["dropoff_arrival_step"] is not None):
            arrival_claim = simulator._node_claim.get("R")
    result = simulator._build_result()
    require(injected, "test never delayed the requested actual arrival")
    return result, arrival_claim


def one_event(result):
    evidence = result.task_clock_evidence
    require(validate_task_clock_evidence(
        evidence, expected_task_ids=["T"], require_complete=True,
    ) == [], "actual task clock evidence failed validation")
    return evidence["tasks"][0]


def test_legacy_default_keeps_clock_evidence_optional() -> None:
    config = SimulationConfig()
    require(config.execution_clock_mode == "legacy", "historical clock mode is not the default")
    result = make_sim(clock_mode="legacy").run()
    require(result.task_clock_evidence is None, "legacy caller received an optional clock payload")
    with pytest.raises(ValueError, match="execution_clock_mode"):
        SimulationConfig(execution_clock_mode="estimated")


def test_free_flow_and_delayed_pickup_preserve_full_five_tick_handling() -> None:
    free = make_sim().run()
    free_event = one_event(free)
    require(free.tasks[0].pickup_step == 6, "free-flow pickup clock changed")
    require(free.tasks[0].complete_step == 12, "free-flow completion clock changed")
    require(free_event["release_step"] == 13 and free.on_time_rate() == 1.0, "free-flow release/due drift")
    require(free_event["load_handling"]["active_wait_ticks"] == [1, 2, 3, 4, 5], "free-flow load dwell")
    require(free_event["unload_handling"]["active_wait_ticks"] == [7, 8, 9, 10, 11], "free-flow unload dwell")

    delayed, _ = delayed_result("to_pickup")
    event = one_event(delayed)
    require(event["pickup_arrival_step"] == 8 and event["pickup_step"] == 13, "pickup was not rebased")
    require(event["load_handling"]["active_wait_ticks"] == [8, 9, 10, 11, 12], "delayed load lost ticks")
    require(event["unload_handling"]["active_wait_ticks"] == [14, 15, 16, 17, 18], "delayed unload lost ticks")
    require(delayed.tasks[0].complete_step == 19 and event["release_step"] == 20, "delayed completion/release")
    require(delayed.on_time_rate() == 0.0, "late delayed pickup remained on time")


def test_delayed_dropoff_extends_reservation_and_classifies_actual_deadline() -> None:
    for telemetry in (False, True):
        result, claim = delayed_result("to_dropoff", telemetry=telemetry)
        event = one_event(result)
        require(event["dropoff_arrival_step"] == 14, "dropoff did not use actual arrival")
        require(event["unload_handling"]["active_wait_ticks"] == [14, 15, 16, 17, 18], "unload is not five ticks")
        require(result.tasks[0].complete_step == 19 and event["release_step"] == 20, "stale dropoff completion")
        require(result.makespan_seconds() == 19 and result.on_time_rate() == 0.0, "stale KPI clocks")
        require(claim is not None and claim[0] == "C", "arrival reservation was not retained")
        require((claim[1].start, claim[1].end) == (14, 19), "reservation was not extended through handling")
        if telemetry:
            release = result.execution_telemetry["commitments"][-1]
            require(release["end_step"] == result.tasks[0].complete_step + 1, "release event clock drift")
        else:
            require(result.execution_telemetry is None, "ordinary mode allocated optional telemetry")


def test_dt_and_telemetry_do_not_change_choices_or_task_clocks() -> None:
    plain = make_sim(dt=2, telemetry=False, due=100).run()
    observed = make_sim(dt=2, telemetry=True, due=100).run()
    plain_summary, observed_summary = plain.summary(), observed.summary()
    require(all(
        value == observed_summary[key]
        or math.isnan(value) and math.isnan(observed_summary[key])
        for key, value in plain_summary.items()
    ), "instrumentation changed execution KPIs")
    require(plain.task_clock_evidence == observed.task_clock_evidence, "instrumentation changed task clocks")
    for result in (plain, observed):
        event = one_event(result)
        for key in ("load_handling", "unload_handling"):
            handling = event[key]
            require(handling["required_steps"] == 3 and handling["active_wait_steps"] == 3, "dt dwell steps")
            require(handling["required_seconds"] == handling["active_wait_seconds"] == 6, "dt dwell seconds")
        require(event["complete_seconds"] == event["complete_step"] * 2, "completion seconds ignored dt")


def test_zero_hop_handling_records_both_actual_arrivals() -> None:
    network = Network()
    network.add_node(Node("A", 0, 0, capacity=1))
    simulator = Simulator(
        network, [Task("T", "A", "A", due_step=20)], [Agv("R", start_node="A")],
        SpaceTimeAStarPlanner(1, 1), GreedyAllocator(),
        SimulationConfig(max_steps=30, load_time=5, unload_time=5, idle_retreat=False,
                         deadlock_timeout=0, execution_clock_mode="actual_arrival"),
    )
    result = simulator.run()
    event = one_event(result)
    require(event["pickup_arrival_step"] == 0 and event["dropoff_arrival_step"] == 5, "zero-hop arrivals")
    require(event["load_handling"]["active_wait_ticks"] == [0, 1, 2, 3, 4], "zero-hop load dwell")
    require(event["unload_handling"]["active_wait_ticks"] == [5, 6, 7, 8, 9], "zero-hop unload dwell")
    require(result.tasks[0].complete_step == 10 and event["release_step"] == 11, "zero-hop completion")


def test_detour_uses_actual_final_arrival() -> None:
    network = Network()
    for name, x in (("A", 0), ("B", 1), ("C", 2), ("D", 3)):
        network.add_node(Node(name, x, 0, capacity=1))
    for src, dst in (("A", "B"), ("B", "D"), ("B", "C"), ("C", "D")):
        network.add_edge(Edge(src, dst, 1))
        network.add_edge(Edge(dst, src, 1))
    simulator = Simulator(
        network, [Task("T", "B", "D", due_step=100)], [Agv("R", start_node="A")],
        SpaceTimeAStarPlanner(1, 1), GreedyAllocator(),
        SimulationConfig(max_steps=60, load_time=5, unload_time=5, idle_retreat=False,
                         deadlock_timeout=0, execution_clock_mode="actual_arrival"),
    )
    simulator.reset()
    simulator._res.reserve_edge("B", "D", Interval(0, 60), "BLOCKER")
    simulator._res.reserve_edge("D", "B", Interval(0, 60), "BLOCKER")
    while simulator.step_once():
        pass
    result = simulator._build_result()
    event = one_event(result)
    require(simulator._odometer == 3, "fixture did not execute the two-hop loaded detour")
    require(event["dropoff_arrival_step"] == 9 and result.tasks[0].complete_step == 14, "detour arrival clock")
    require(event["unload_handling"]["active_wait_ticks"] == [9, 10, 11, 12, 13], "detour unload dwell")


def test_perturbation_retains_existing_actual_arrival_contract() -> None:
    model = ExecutionPerturbationModel(P2PerturbationConfig(
        seed=3, enable_travel_drift=True, drift_prob=1.0, late_max_steps=2,
        enable_dynamic_obstacles=False, enable_local_planner_fail=False,
    ))
    simulator = make_sim(due=100, perturbation=model)
    while simulator.step_once():
        pass
    result = simulator._build_result()
    evidence = result.task_clock_evidence
    require(validate_task_clock_evidence(
        evidence, expected_task_ids=["T"], require_complete=True, exact_handling=False,
    ) == [], "perturbation evidence is inconsistent")
    event = evidence["tasks"][0]
    require(model._stats["late_hops"] == 2, "perturbation fixture did not delay both hops")
    require(event["pickup_arrival_step"] > 1 and event["dropoff_arrival_step"] > 7, "perturbation arrival drift")
    require(event["load_handling"]["active_wait_steps"] >= 5, "perturbation shortened load")
    require(event["unload_handling"]["active_wait_steps"] >= 5, "perturbation shortened unload")


def test_external_handling_keeps_receipt_authorization_and_active_waits() -> None:
    simulator = build()
    simulator.config.execution_clock_mode = "actual_arrival"
    heartbeat(simulator, 0.0)
    simulator.step_once()
    heartbeat(simulator, 1.0)
    load = receipt(simulator, 1.0)
    require(simulator.handling_feedback(load, 1.0, 1.0)["accepted"], "load receipt rejected")
    simulator.step_once()
    heartbeat(simulator, 2.0, "ARRIVED", (2.0, 0.0))
    simulator.step_once()
    heartbeat(simulator, 3.0)
    simulator.step_once()
    for now in range(4, 10):
        heartbeat(simulator, float(now))
        simulator.step_once()
    unload = receipt(simulator, 9.0)
    require(simulator.handling_feedback(unload, 9.0, 9.0)["accepted"], "unload receipt rejected")
    simulator.step_once()
    result = simulator._build_result()
    evidence = result.task_clock_evidence
    require(validate_task_clock_evidence(
        evidence, expected_task_ids=["bin"], require_complete=True, exact_handling=False,
    ) == [], "external handling evidence is inconsistent")
    event = evidence["tasks"][0]
    require(result.tasks[0].complete_step == 10 and event["release_step"] == 11, "external completion changed")
    require(event["load_handling"]["authorization_wait_steps"] > 0, "load authorization wait was hidden")
    require(event["unload_handling"]["authorization_wait_steps"] >= 5, "unload active waits were hidden")


def reservation_errors(simulator: Simulator, step: int) -> list[str]:
    errors = []
    for node, entries in simulator._res._node.items():
        owners = {owner for iv, owner in entries if iv.start <= step < iv.end}
        if len(owners) > simulator.network.node(node).capacity:
            errors.append(f"node {node} at {step}: {sorted(owners)}")
    channels = {}
    for (src, dst), entries in simulator._res._edge.items():
        channel = tuple(sorted((src, dst)))
        owners = {owner for iv, owner in entries if iv.start <= step < iv.end}
        channels.setdefault(channel, set()).update(owners)
    for (src, dst), owners in channels.items():
        capacity = min(simulator.network.edge(a, b).capacity for a, b in ((src, dst), (dst, src))
                       if simulator.network.has_edge(a, b))
        if len(owners) > capacity:
            errors.append(f"edge {src}<->{dst} at {step}: {sorted(owners)}")
    return errors


def test_actual_mode_topup_is_atomic_and_preserves_same_tick_owner() -> None:
    network = Network()
    for name, x in (("A", 0), ("B", 1), ("C", 2)):
        network.add_node(Node(name, x, 0, capacity=1))
    for src, dst in (("A", "B"), ("B", "C")):
        network.add_edge(Edge(src, dst, 1))
        network.add_edge(Edge(dst, src, 1))
    simulator = Simulator(
        network, [], [Agv("R", start_node="A"), Agv("S", start_node="A")],
        SpaceTimeAStarPlanner(1, 1), GreedyAllocator(),
        SimulationConfig(
            max_steps=40, reservation_window=2, execution_telemetry=True,
            execution_clock_mode="actual_arrival",
        ),
    )
    simulator.reset()
    first, second = simulator.agvs
    hops = [Hop("A", "B", 7, 8), Hop("B", "C", 8, 9)]
    job = _Job("T", "to_dropoff", hops=deepcopy(hops), goal="C")

    # A reverse future claim rejects the whole two-hop batch, including its free prefix.
    blocker = Interval(8, 9)
    simulator._res.reserve_edge("C", "B", blocker, "BLOCKER")
    simulator._extend_reservations(first, job, 7)
    require(job.reserved_upto == 0 and job.hops == hops, "failed top-up was not atomic")
    require(not simulator._res.edge_conflicts("A", "B", Interval(7, 8)), "free prefix was claimed")
    require(simulator._res.edge_conflicts("C", "B", blocker) == ["BLOCKER"],
            "future reverse owner was overwritten")

    simulator._res.release_edge("C", "B", blocker, "BLOCKER")
    simulator._extend_reservations(first, job, 7)
    require(job.reserved_upto == 2, "admitted top-up did not advance exactly once")
    owned_table = deepcopy((simulator._res._edge, simulator._res._node))

    other = _Job("T2", "to_dropoff", hops=deepcopy(hops), goal="C")
    simulator._jobs[second.agv_id] = other
    simulator._extend_reservations(second, other, 7)
    require(other.reserved_upto == 0 and other.hops == hops, "same-timestamp loser mutated its route")
    require((simulator._res._edge, simulator._res._node) == owned_table,
            "same-timestamp loser replaced the admitted owner")
    require(not simulator._can_enter(second, "A", "B", 7, record_wait=True),
            "same-timestamp loser passed motion admission")
    conflict = simulator._conflict_ticks[-1]
    require(conflict["cause"] == "edge_capacity" and conflict["blocking_agv_ids"] == ["R"],
            "blocked ownership was not reported")

    # A future node dwell conflict is also rejected without touching the incumbent.
    simulator._res.release_all(first.agv_id)
    node_claim = Interval(8, 13)
    simulator._res.reserve_node("B", node_claim, "NODE_BLOCKER")
    simulator._extend_reservations(second, other, 7)
    require(other.reserved_upto == 0 and other.hops == hops, "future node conflict was admitted")
    require(simulator._res.node_conflicts("B", node_claim) == ["NODE_BLOCKER"],
            "future node owner was deleted")


def require_closed_actual_run(simulator: Simulator) -> dict[str, float]:
    result = simulator._build_result()
    require(all(task.status is TaskStatus.COMPLETED for task in result.tasks), "actual mode stranded a task")
    require(not simulator._jobs and not simulator._transit, "actual mode stranded an AGV job or transit")
    require(all(agv.cur_task is None for agv in result.agvs), "actual mode retained a task owner")
    require(validate_task_clock_evidence(
        result.task_clock_evidence, require_complete=True, exact_handling=True,
    ) == [], "actual-mode counterexample has invalid event dwell")
    require(result.finished_step > 0, "liveness fixture has no clock denominator")
    fractions = {agv.agv_id: agv.blocked_steps / result.finished_step for agv in result.agvs}
    require(all(0.0 <= fraction <= 1.0 for fraction in fractions.values()), "invalid blocked fraction")
    return fractions


def test_actual_mode_loaded_counterexamples_are_live_and_reserve_safely(monkeypatch) -> None:
    monkeypatch.setattr(Simulator, "_coordinate_passing", lambda self, step: None)
    scene = WorkshopScene.load(Path("scenes/rail_freight_workshop_v1.json"))
    for window, seed in ((200, 2), (1800, 4)):
        network, tasks, agvs = generate_scenario(
            ScenarioConfig(n_tasks=100, n_agvs=6, seed=seed, release_window=window),
            network=scene.network(), pairs=legal_task_pairs(scene), start_pool=parking_slots(scene),
        )
        simulator = Simulator(
            network, tasks, agvs, SpaceTimeAStarPlanner(1.0, 1.0), GreedyAllocator(),
            SimulationConfig(seed=seed, reservation_window=1, max_steps=12000,
                             execution_clock_mode="actual_arrival"),
        )
        simulator.reset()
        while simulator.step_once():
            step = simulator._step_cursor - 1
            require(not reservation_errors(simulator, step),
                    f"unsafe reservations in {window}/{seed}: {reservation_errors(simulator, step)}")
            occupied = Counter(agv.cur_node for agv in agvs
                               if agv.agv_id not in simulator._transit and agv.cur_node is not None)
            require(all(count <= network.node(node).capacity for node, count in occupied.items()),
                    f"physical overlap in {window}/{seed} at {step}")
        require_closed_actual_run(simulator)


def test_actual_mode_static_counterexample_is_live_with_observed_blocking() -> None:
    network, tasks, agvs = generate_scenario(
        ScenarioConfig(n_tasks=50, n_agvs=4, seed=0, dt=1.0, max_speed=1.0))
    simulator = Simulator(
        network, tasks, agvs, StaticDijkstraPlanner(1.0, 1.0), GreedyAllocator(),
        SimulationConfig(dt=1.0, max_steps=200000, seed=0, process_time=450.0,
                         execution_clock_mode="actual_arrival"),
    )
    result = simulator.run()
    require(result.collision_events == 0, "static actual-mode counterexample collided")
    fractions = require_closed_actual_run(simulator)
    require(set(fractions) == {"AGV00", "AGV01", "AGV02", "AGV03"}, "fleet fractions missing")


def test_verifier_rejects_late_deadline_and_active_wait_tampering() -> None:
    result = make_sim().run()
    evidence = deepcopy(result.task_clock_evidence)
    late = deepcopy(evidence)
    late["tasks"][0]["due_step"] = 11
    late["tasks"][0]["due_seconds"] = 11
    require(any("deadline classification" in reason for reason in validate_task_clock_evidence(
        late, expected_task_ids=["T"], require_complete=True,
    )), "late deadline tampering passed")
    waits = deepcopy(evidence)
    waits["tasks"][0]["unload_handling"]["active_wait_ticks"].pop()
    require(any("active wait" in reason or "actual tick" in reason for reason in validate_task_clock_evidence(
        waits, expected_task_ids=["T"], require_complete=True,
    )), "missing active handling tick passed")


def _source_report():
    provenance = source_provenance()
    return {
        "source_sha256": source_manifest(), "provenance": provenance,
        "git_commit": provenance["git_commit"],
        "tracked_dirty": provenance["tracked_dirty"],
        "tracked_dirty_paths": provenance["tracked_dirty_paths"],
    }


def test_raw_and_git_blob_hashes_are_reproducible_and_tamper_evident() -> None:
    report = _source_report()
    require(verify_source_report(report) == [], "current source provenance did not verify")
    provenance = report["provenance"]
    require(provenance["git_commit"] == delivery._git_text(["rev-parse", "HEAD"]), "full Git SHA missing")
    name = "amr_sched/stage_i_delivery.py"
    raw = (delivery.ROOT / name).read_bytes()
    require(report["source_sha256"][name] == sha256(raw).hexdigest(), "raw checkout SHA-256 drift")
    cleaned = raw.replace(b"\r\n", b"\n")
    blob = sha1(b"blob " + str(len(cleaned)).encode("ascii") + b"\0" + cleaned).hexdigest()
    require(provenance["source_git_blob_sha1"][name] == blob, "Git blob ID is not reproducible")
    crlf = cleaned.replace(b"\n", b"\r\n")
    require(sha256(crlf).hexdigest() != sha256(cleaned).hexdigest(), "CRLF disclosure fixture aliases raw bytes")
    require("raw_checkout_differs_from_committed_blob" in provenance, "raw-byte differences are not disclosed")
    require("git_blob_clean_filter_differences" in provenance, "clean-filter differences are not disclosed")

    tampered_raw = deepcopy(report)
    tampered_raw["source_sha256"][name] = "0" * 64
    require(any("raw source SHA-256" in reason for reason in verify_source_report(tampered_raw)), "raw hash tampering passed")
    tampered_blob = deepcopy(report)
    tampered_blob["provenance"]["source_git_blob_sha1"][name] = "0" * 40
    require(any("source_git_blob_sha1" in reason for reason in verify_source_report(tampered_blob)), "blob tampering passed")
    require(provenance_rejection_reasons({}, require_clean=True), "missing provenance was accepted")


def test_full_grid_cli_rejects_dirty_before_running_but_smoke_is_developmental(monkeypatch) -> None:
    provenance = deepcopy(source_provenance())
    provenance["tracked_dirty"] = True
    provenance["tracked_dirty_paths"] = ["amr_sched/simulation.py"]
    provenance["sources_dirty"] = ["amr_sched/simulation.py"]
    monkeypatch.setattr(delivery, "source_provenance", lambda: deepcopy(provenance))

    def forbidden(*args, **kwargs):
        raise AssertionError("dirty full grid reached a simulator pair")

    monkeypatch.setattr(delivery, "run_pair", forbidden)
    with pytest.raises(ValueError, match="full grid rejected"):
        main(["--development-only", "--full-grid"])
    # The guard is mode-specific: the same dirty provenance is valid for development smoke.
    require(not provenance_rejection_reasons(provenance, require_clean=False), "smoke rejected tracked edits")


def test_paired_smoke_verifies_full_clocks_in_both_telemetry_modes() -> None:
    reports = [run_suite(smoke=True, development_only=True, execution_telemetry=flag) for flag in (False, True)]
    for report, flag in zip(reports, (False, True), strict=True):
        require(report["status"] == "PASS" and report["verification"]["valid"], "paired smoke verification failed")
        require(report["design"] == design_manifest(execution_telemetry=flag), "conditional design drift")
        require(verify_delivery_report(report, verify_sources=True)["valid"], "reusable report verifier failed")
        persisted = json.loads(json.dumps(report, allow_nan=False))
        require(verify_delivery_report(persisted, verify_sources=True)["valid"], "JSON round-trip failed")
        persisted["design"]["task_scales"][0] += 1
        require(not verify_delivery_report(persisted)["valid"], "tampered persisted design accepted")
        for row in report["rows"]:
            require(row["task_clock_validation"]["valid"], "row task clocks failed")
            require(len(row["task_clock_evidence"]["tasks"]) == row["tasks_total"], "task evidence missing")
    for policy_id in POLICY_IDS:
        plain = [row for row in reports[0]["rows"] if row["policy_id"] == policy_id]
        observed = [row for row in reports[1]["rows"] if row["policy_id"] == policy_id]
        for left, right in zip(plain, observed, strict=True):
            require(left["policy_decision_sha256"] == right["policy_decision_sha256"], "telemetry changed policy choices")
            require(left["task_clock_evidence"] == right["task_clock_evidence"], "telemetry changed actual clocks")

    tampered = deepcopy(reports[0])
    event = tampered["rows"][0]["task_clock_evidence"]["tasks"][0]
    event["due_step"] = max(0, event["complete_step"] - 1)
    event["due_seconds"] = event["due_step"] * tampered["rows"][0]["task_clock_evidence"]["dt_seconds"]
    require(not verify_delivery_report(tampered)["valid"], "report-level late deadline tampering passed")
