"""RF-MARS regression and invariant tests."""

from collections import defaultdict
from dataclasses import replace
from fractions import Fraction
from hashlib import sha256

import pytest

from amr_sched.rf_mars.hetero_fleet import CLASSES, HEAVY, LIGHT, MEDIUM, PAYLOAD_UNITS, capability_matrix
from amr_sched.rf_mars.kitting_dag import KITTING_PREDECESSORS, Workload, WagonSpec, WagonState, little_law, make_workload
from amr_sched.rf_mars.schema import BRANCHES, FROZEN_MAP01, FROZEN_MAP02, Capacity, node_resource, read_frozen_map01
from amr_sched.rf_mars.simulator import RunConfig, relaxed_wagon_oracle, simulate
from amr_sched.rf_mars.stress_100agv import stress_workload
from amr_sched.rf_mars.topologies import SCENARIOS, build_topology
from amr_sched.rf_mars.traffic import Closure, LivenessMonitor, ReservationCalendar, RoadRouter, Step, sample_closures, wait_for_components


def test_frozen_sources_and_map01_expansion():
    source, checksum = read_frozen_map01()
    assert sha256(FROZEN_MAP01.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == checksum
    assert sha256(FROZEN_MAP02.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == (
        "f84cb617c4a8e7d445ea16d4da46b2bf232e3a91c50e1d81e2cf04cb81c67807")
    legacy = build_topology("MAP01_v1")
    expanded = build_topology("MAP01_v2", corridor_lanes=3, parallel_bays=5)
    assert expanded.source_sha256 == legacy.source_sha256 == checksum
    assert [zone.id for zone in expanded.zones] == [zone["id"] for zone in source["zones"]]
    assert len(expanded.zones) == len(source["zones"]) == 14
    assert all(node in expanded.nodes for node in legacy.nodes)
    assert sum(node.capacity.slots for node in legacy.nodes.values()) == 100
    assert all(len(bays) == 5 for bays in expanded.facilities.values())
    assert len([a for a in legacy.arcs if a.resource == "lane:CH_S_0"]) == 2
    assert expanded.resources["lane:CH_S_0:forward"].slots == 2
    assert expanded.resources["lane:CH_S_0:reverse"].slots == 1


def test_workshop_family_structure_and_accessibility():
    scenarios = {name: build_topology(name) for name in SCENARIOS}
    assert len(scenarios) == 7
    a, b, c, d, e, f = (scenarios[f"Workshop-{letter}"] for letter in "ABCDEF")
    assert len({lead.zone for lead in a.nodes.values() if lead.kind == "approach"}) == 6
    assert all(lane.capacity.slots == 1 for lane in b.arcs)
    assert len({arc.resource for arc in b.arcs if arc.source.startswith("aisle")
                and arc.target.startswith("aisle")}) == 5
    assert len(c.arcs) > len(a.arcs) and c.arcs == e.arcs
    assert len(d.facilities["assembly"]) > len(c.facilities["assembly"])
    assert len(f.staging) == 8 and sum(f.nodes[n].capacity.slots for n in f.staging) == 128
    assert len([a for a in f.arcs if a.source.startswith("aisle_0") and a.target.startswith("aisle_1")]) == 6
    for topology in scenarios.values():
        router = RoadRouter(topology)
        endpoints = [*topology.staging, *[dock for docks in topology.facilities.values() for dock in docks]]
        for origin in endpoints:
            assert all(router.distance(HEAVY, origin, dest) is not None for dest in endpoints)


def test_capability_matrix_and_kinematic_limits():
    assert capability_matrix(CLASSES, list(PAYLOAD_UNITS.items())) == [[1, 1, 1, 1], [0, 1, 1, 1], [0, 0, 0, 1]]
    assert not MEDIUM.permits("wheelset", 6)
    assert not HEAVY.permits("unknown", 1)
    assert not LIGHT.permits("brake_valve", 0)
    arc = build_topology("Workshop-A").arcs[0]
    assert HEAVY.travel_s(arc) > MEDIUM.travel_s(arc) > LIGHT.travel_s(arc)
    assert HEAVY.travel_s(replace(arc, speed_limit_mps=0.3)) > HEAVY.travel_s(arc)


def test_reservation_footprint_touching_intervals_and_shared_reverse_lane():
    topology = build_topology("Workshop-B")
    lane = topology.arcs[0]
    reverse = next(arc for arc in topology.arcs if arc.source == lane.target and arc.target == lane.source)
    assert lane.resource == reverse.resource and lane.capacity == Capacity(1, 3)
    resource = node_resource(topology.staging[0])
    calendar = ReservationCalendar(topology, ())
    calendar.capacities = {**calendar.capacities, resource: Capacity(3, 4)}
    step = (Step(resource, 12),)
    calendar.add(step, 0, 3)
    assert calendar.earliest(step, 0, 1)[0] == 0
    assert calendar.earliest(step, 0, 2) == (12, resource)
    assert calendar.earliest(step, 12, 3) == (12, None)
    lane_step = (Step(lane.resource, 10),)
    calendar.add(lane_step, 2, 1)
    assert calendar.earliest((Step(reverse.resource, 10),), 0, 1) == (12, lane.resource)


def test_closure_blocks_entry_and_allows_preexisting_motion():
    topology = build_topology("Workshop-E")
    closures = sample_closures(topology, 2001, 86_400)
    assert closures == sample_closures(topology, 2001, 86_400)
    assert closures != sample_closures(topology, 2002, 86_400)
    assert {closure.kind for closure in closures} == {"corridor_blockage", "moving_obstacle"}
    resource = closures[0].resource
    step = (Step(resource, 12),)
    calendar = ReservationCalendar(topology, (Closure(resource, 5, 30, "corridor_blockage"),))
    assert calendar.earliest(step, 4, 1)[0] == 4
    assert calendar.earliest(step, 5, 1)[0] == 30
    assert calendar.earliest(step, 30, 1)[0] == 30


def test_tarjan_closed_cycle_open_dependency_and_starvation_duration():
    monitor = LivenessMonitor(12)
    graph = {1: {2}, 2: {1, 3}, 3: {4}, 4: {5}, 5: {3}, 6: {6}}
    assert wait_for_components(graph) == [(1, 2), (3, 4, 5), (6,)]
    monitor.observe(5, graph=graph, waiting={1: 1, 2: 2}, livelocked=(9,))
    monitor.observe(14, graph={}, waiting={2: 2}, livelocked=(9,))
    result = monitor.report(20)
    assert result["wait_for_cycle_episodes"] == 3 and result["deadlock_cycles"] == 2
    assert result["deadlock_cycles_at_horizon"] == 0 and result["livelock_episodes"] == 1
    assert result["starvation_episodes"] == 2 and result["max_starvation_wait_s"] == 18


def test_join_rejects_missing_and_late_components():
    assert KITTING_PREDECESSORS["assembly"] == tuple(f"{branch}.return" for branch in BRANCHES)
    assert len(KITTING_PREDECESSORS) == 14
    wagon = WagonState(WagonSpec(0, 0, 1, (1, 1, 1, 1), 1))
    for i, k in enumerate(BRANCHES[:3]):
        wagon.branches[k].returned_s = i + 2
    with pytest.raises(ValueError):
        wagon.start_assembly(12)
    wagon.branches[BRANCHES[-1]].returned_s = 12
    with pytest.raises(ValueError):
        wagon.start_assembly(11)
    wagon.start_assembly(15)
    assert wagon.kitting_wait_s() == 13


def test_exact_little_law_with_left_right_and_empty_window():
    def wagon(i, release, finish):
        return WagonState(WagonSpec(i, release, 1, (1, 1, 1, 1), 1), completed_s=finish)

    a, b, c, d = wagon(0, 1, 5), wagon(1, 4, 8), wagon(2, 7, None), wagon(3, 11, None)
    metrics = little_law([a, b, c, d], 3, 10)
    brute = sum(sum(w.spec.release_s <= t < (w.completed_s if w.completed_s is not None else 100)
                    for w in [a, b, c, d]) for t in range(3, 10))
    assert brute == metrics["wagon_seconds"] == 9
    assert metrics["average_wip_exact"] == metrics["exposure_product_exact"] == "9/7"
    assert metrics["complete_product_exact"] == "4/7" and metrics["boundary_wip_exact"] == "5/7"
    assert metrics["exact_residual"] == little_law([], 0, 10)["exact_residual"] == "0"
    assert Fraction(50, 24) * 3 == Fraction(25, 4)


@pytest.mark.parametrize("name", SCENARIOS)
def test_coupled_guarded_invariants_and_docking_trace(name):
    topology = build_topology(name)
    workload = make_workload(2002, waves=1, wagons_per_wave=3)
    config = RunConfig(horizon_s=12_000, record_trace=True)
    result = simulate(topology, workload, config)
    assert not any(result["safety"].values())
    assert result["liveness"]["deadlock_cycles"] == result["liveness"]["livelock_episodes"] == 0
    assert result["system_kpis"]["completed_wagons"] == 3
    assert result["system_kpis"]["little_law"]["exact_residual"] == "0"
    assert result["system_kpis"]["daily_wagon_throughput"] is None
    oracle = relaxed_wagon_oracle(topology, workload, config)
    ordered = sorted(result["trace"]["wagons"], key=lambda wagon: (wagon["spec"]["release_s"], wagon["spec"]["id"]))
    for wagon, lower_bound in zip(ordered, oracle["per_wagon_lower_bound_s"]):
        assert wagon["assembly_start_s"] >= max(b["returned_s"] for b in wagon["branches"].values())
        assert wagon["completed_s"] - wagon["spec"]["release_s"] >= lower_bound
        assert all(b["service_end_s"] - b["service_start_s"] == wagon["spec"]["service_s"][i]
                   for i, b in enumerate(wagon["branches"].values()))
    for job in result["trace"]["jobs"]:
        vehicle = (HEAVY, MEDIUM, LIGHT, MEDIUM)[job["agent"] % 4]
        assert vehicle.permits(job["component"], PAYLOAD_UNITS[job["component"]])
        assert job["picked_s"] - job["loading_started_s"] == vehicle.dock_s
        assert job["delivered_s"] - job["unloading_started_s"] == vehicle.dock_s


def test_reproducible_seed_and_consistent_empty_run():
    topology = build_topology("Workshop-E")
    workload = make_workload(2001, waves=1, wagons_per_wave=4)
    config = RunConfig(horizon_s=12_000, seed=2001)
    a = simulate(topology, workload, config)
    assert a == simulate(topology, make_workload(2001, waves=1, wagons_per_wave=4), config)
    b = simulate(topology, make_workload(2002, waves=1, wagons_per_wave=4), replace(config, seed=2002))
    assert a["trace_sha256"] != b["trace_sha256"]
    assert simulate(topology, Workload(()), config)["system_kpis"]["within_3h_rate"] is None


@pytest.mark.parametrize("name, policy", [("MAP01_v1", "local"), ("Workshop-F", "guarded")])
def test_100_agv_safety_and_closed_wait_witness(name, policy):
    topology = build_topology(name)
    result = simulate(topology, stress_workload(2001), RunConfig(fleet_size=100, policy=policy, record_trace=True))
    assert all(value == 0 for value in result["safety"].values())
    occupants, current = defaultdict(dict), {}
    for now, agent, resource, footprint in result["trace"]["occupancy_events"]:
        if footprint:
            assert agent not in current
            current[agent] = resource
            occupants[resource][agent] = footprint
            capacity = topology.resources[resource]
            assert len(occupants[resource]) <= capacity.slots
            assert sum(occupants[resource].values()) <= capacity.units
        else:
            assert current.pop(agent) == resource
            del occupants[resource][agent]
    assert len(current) == 100
    if policy == "local":
        episode = result["liveness"]["deadlock_episodes"][0]
        assert episode["end_s"] is None
        assert {member["agent"] for member in episode["witness"]} == set(episode["agents"])
        assert result["system_kpis"]["completed_wagons"] == 0
    else:
        assert result["liveness"]["deadlock_cycles"] == 0
        assert result["traffic"]["distinct_agents_moved"] == 100
        assert result["traffic"]["delivered_by_phase"]["background"] == 360
        assert result["system_kpis"]["daily_target_met"]


def test_moving_obstacle_and_corridor_closures_have_no_new_entries():
    topology = build_topology("Workshop-E")
    result = simulate(topology, stress_workload(3101), RunConfig(fleet_size=25, seed=3101, record_trace=True))
    closures = result["traffic"]["closures"]
    assert result["traffic"]["reservation_closure_conflicts"] > 0
    assert result["traffic"]["obstacle_crossings_admitted"] == 6
    for item in closures:
        for now, _, resource, footprint in result["trace"]["occupancy_events"]:
            assert not (footprint and item["resource"] == resource and item["start_s"] <= now < item["end_s"])
        if item["kind"] == "moving_obstacle":
            current = set()
            for now, agent, resource, footprint in result["trace"]["occupancy_events"]:
                if now > item["obstacle_admitted_s"]:
                    break
                if resource == item["resource"]:
                    current.add(agent) if footprint else current.remove(agent)
            assert not current
