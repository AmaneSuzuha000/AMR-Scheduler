"""v4.0.0 full 2D road-network & default flow-line IN -> OUT topology tests for wheelset_workshop_v2."""

from __future__ import annotations

from collections import Counter

from amr_sched.rf_mars.kitting_dag import make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.map_maturity import MapMaturityLevel, certify_map_maturity
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine
from amr_sched.unified_runtime.scenario_loader import load_scenario
from amr_sched.unified_runtime.six_graph_validator import validate_scenario
from tools.wheelset_scene.workshop_v2_layout import (
    audit_v2_clearances,
    build_improved_scene,
    build_v2_nav_graph,
)


def test_wheelset_v2_connected_mv5_well_formed_and_no_d_unknown():
    scene = build_improved_scene()
    nav = build_v2_nav_graph(scene)
    audit = audit_v2_clearances(scene, nav)
    assert audit["passed"] is True
    assert audit["connected_components"] == 1
    assert audit["min_clearance_m"] >= 1.15
    assert audit["failed"] == []

    spec = load_scenario("wheelset_workshop_v2")
    node_ids = {node["id"] for node in spec.nodes}
    assert all("UNKNOWN" not in nid for nid in node_ids)
    assert {"D_REINSPECTION_IN", "D_REINSPECTION_OUT"} <= node_ids
    assert {"D_CLOSING_IN", "D_CLOSING_OUT"} <= node_ids
    assert {"D_STORAGE", "D_STORAGE_IN", "D_STORAGE_SOUTH", "D_STORAGE_NORTH", "D_STORAGE_OUT"} <= node_ids
    assert {"D_TEARDOWN_IN_0", "D_TEARDOWN_IN_1", "D_TEARDOWN_IN_2"} <= node_ids
    assert {"D_INSPECTION_IN_0", "D_INSPECTION_IN_1", "D_INSPECTION_IN_2"} <= node_ids

    report = validate_scenario(spec)
    assert report.valid is True, f"validation errors: {report.errors}"
    assert report.summary["well_formed"] is True
    assert report.summary["well_formed_violations"] == ()

    maturity = certify_map_maturity(spec)
    assert maturity.level == MapMaturityLevel.MV5
    assert maturity.connected_components == 1
    assert maturity.unreachable_od_pairs == ()

    # Every dock must be a degree-1 leaf off a non-dock junction (never transit)
    undirected_deg: Counter[str] = Counter()
    seen_pairs: set[tuple[str, str]] = set()
    for edge in spec.edges:
        pair = tuple(sorted((edge["from"], edge["to"])))
        if pair not in seen_pairs:
            seen_pairs.add(pair)
            undirected_deg[pair[0]] += 1
            undirected_deg[pair[1]] += 1
    for node in spec.nodes:
        if node.get("node_kind") == "dock":
            assert undirected_deg[node["id"]] == 1, f"dock {node['id']} is not a degree-1 leaf"


def test_wheelset_v2_east_storage_three_through_corridors_connected():
    spec = load_scenario("wheelset_workshop_v2")
    node_ids = {node["id"] for node in spec.nodes}
    # South (y=24.5), mid between racks (y=34.1), and north (y=52.8) storage through-corridors
    for required in (
        "J_ST_S_187", "J_ST_S_195", "J_ST_S_220", "J_ST_S_252",
        "J_ST_M_187", "J_ST_M_220", "J_ST_M_252",
        "J_ST_N_187", "J_ST_N_220", "J_ST_N_252",
        "J_REINSP_W", "J_REINSP_E", "J_REINSP_152",
    ):
        assert required in node_ids, f"missing corridor junction {required}"


def test_wheelset_v2_default_flowline_in_to_out_runtime_routing():
    workload = make_workload(0, waves=2, wagons_per_wave=1, wave_period_s=600, release_jitter_s=0)
    engine = RFMarsEngine(
        "wheelset_workshop_v2",
        workload,
        RunConfig(fleet_size=8, horizon_s=10800, seed=0),
    )
    engine.run(10800)

    assert engine.collisions == 0
    assert engine.capability_violations == 0
    completed = sum(1 for w in engine.wagons.values() if w.completed_s is not None)
    assert completed == 2

    outbound_by_comp = {j.component: (j.origin, j.destination) for j in engine.jobs if j.phase == "outbound"}
    return_by_comp = {j.component: (j.origin, j.destination) for j in engine.jobs if j.phase == "return"}

    # Every branch enters at its IN port and exits from its distinct OUT port by default
    assert outbound_by_comp["bogie"] == ("D_TEARDOWN_0", "D_INSPECTION_IN_0")
    assert return_by_comp["bogie"] == ("D_INSPECTION_0", "D_CLOSING_IN")

    assert outbound_by_comp["wheelset"] == ("D_TEARDOWN_0", "D_PREP_IN")
    assert return_by_comp["wheelset"] == ("D_PREP_OUT", "D_CLOSING_IN")

    assert outbound_by_comp["coupler"] == ("D_TEARDOWN_0", "D_PRESS_IN")
    assert return_by_comp["coupler"] == ("D_PRESS_OUT", "D_CLOSING_IN")

    assert outbound_by_comp["brake_valve"] == ("D_TEARDOWN_0", "D_FINISHING_IN_0")
    assert return_by_comp["brake_valve"] == ("D_FINISHING_0", "D_CLOSING_IN")

    for comp in ("bogie", "wheelset", "coupler", "brake_valve"):
        assert outbound_by_comp[comp][1] != return_by_comp[comp][0], f"{comp} reused same IN/OUT port"


def test_single_port_frozen_map_preserves_backward_compatibility():
    spec = load_scenario("railway03_slp")
    assert spec.runtime_bundle.get("stage_port_pairs") is None
    workload = make_workload(0, waves=1, wagons_per_wave=1, wave_period_s=600, release_jitter_s=0)
    engine = RFMarsEngine(
        "railway03_slp",
        workload,
        RunConfig(fleet_size=8, horizon_s=7200, seed=0),
    )
    engine.run(7200)
    assert engine.collisions == 0
    assert engine.capability_violations == 0
    assert any(w.completed_s is not None for w in engine.wagons.values())
