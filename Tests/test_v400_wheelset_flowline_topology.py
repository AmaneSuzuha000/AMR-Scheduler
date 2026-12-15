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
    nodes_by_id = {node["id"]: node for node in spec.nodes}
    node_ids = set(nodes_by_id)
    assert all("UNKNOWN" not in nid for nid in node_ids)
    assert {"D_REINSPECTION_IN", "D_REINSPECTION_OUT"} <= node_ids
    assert {"D_CLOSING_IN", "D_CLOSING_OUT", "D_CLOSING_IN_1", "D_CLOSING_OUT_1"} <= node_ids
    assert {"D_STORAGE", "D_STORAGE_IN", "D_STORAGE_SOUTH", "D_STORAGE_NORTH", "D_STORAGE_OUT", "D_BEARING_STORE"} <= node_ids
    assert {"D_TEARDOWN_IN_0", "D_TEARDOWN_IN_1", "D_TEARDOWN_IN_2"} <= node_ids
    assert {"D_INSPECTION_IN_0", "D_INSPECTION_IN_1", "D_INSPECTION_IN_2"} <= node_ids
    assert {"D_PREP_IN_0", "D_PREP_IN", "D_PREP_IN_2", "D_PREP_OUT_0", "D_PREP_OUT", "D_PREP_OUT_2"} <= node_ids
    assert {"D_PRESS_IN", "D_PRESS_OUT", "D_PRESS_IN_1", "D_PRESS_OUT_1", "D_PRESS_IN_2", "D_PRESS_OUT_2"} <= node_ids
    assert {"D_METROLOGY_IN", "D_METROLOGY_OUT"} <= node_ids
    assert {"D_CACHE_PREP_0", "D_CACHE_PREP_1", "D_CACHE_PREP_2", "D_CACHE_PREP_3"} <= node_ids
    assert {"D_CACHE_PRESS_W0", "D_CACHE_PRESS_W1", "D_CACHE_PRESS_E0", "D_CACHE_PRESS_E1"} <= node_ids
    # Verify all 3 PRESS cells align with real bearing_press_cell y-coordinates (11.3, 17.3, 23.3) and zero ghost PRESS at y=32.5
    press_in_ys = sorted(nodes_by_id[nid]["y"] for nid in ("D_PRESS_IN", "D_PRESS_IN_1", "D_PRESS_IN_2"))
    press_out_ys = sorted(nodes_by_id[nid]["y"] for nid in ("D_PRESS_OUT", "D_PRESS_OUT_1", "D_PRESS_OUT_2"))
    assert press_in_ys == [11.3, 17.3, 23.3]
    assert press_out_ys == [11.3, 17.3, 23.3]
    assert not any(nid.startswith("D_PRESS_") and abs(nodes_by_id[nid]["y"] - 32.5) < 0.5 for nid in node_ids)
    # Verify PREP 3 lines align with preparation lines (10.6, 18.57, 26.5)
    assert sorted(nodes_by_id[nid]["y"] for nid in ("D_PREP_IN_0", "D_PREP_IN", "D_PREP_IN_2")) == [10.6, 18.57, 26.5]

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
    workload = make_workload(0, waves=4, wagons_per_wave=1, wave_period_s=600, release_jitter_s=0)
    engine = RFMarsEngine(
        "wheelset_workshop_v2",
        workload,
        RunConfig(fleet_size=12, horizon_s=10800, seed=0),
    )
    engine.run(10800)

    assert engine.collisions == 0
    assert engine.capability_violations == 0
    completed = sum(1 for w in engine.wagons.values() if w.completed_s is not None)
    assert completed >= 3

    expected_pairs = {
        "disassembly": {("D_TEARDOWN_IN_0", "D_TEARDOWN_0"), ("D_TEARDOWN_IN_1", "D_TEARDOWN_1"), ("D_TEARDOWN_IN_2", "D_TEARDOWN_2")},
        "bogie": {("D_INSPECTION_IN_0", "D_INSPECTION_0"), ("D_INSPECTION_IN_1", "D_INSPECTION_1")},
        "wheelset": {("D_PREP_IN_0", "D_PREP_OUT_0"), ("D_PREP_IN", "D_PREP_OUT"), ("D_PREP_IN_2", "D_PREP_OUT_2")},
        "coupler": {("D_PRESS_IN", "D_PRESS_OUT"), ("D_PRESS_IN_1", "D_PRESS_OUT_1"), ("D_PRESS_IN_2", "D_PRESS_OUT_2")},
        "brake_valve": {("D_FINISHING_IN_0", "D_FINISHING_0"), ("D_FINISHING_IN_1", "D_FINISHING_1")},
        "assembly": {("D_CLOSING_IN", "D_CLOSING_OUT"), ("D_CLOSING_IN_1", "D_CLOSING_OUT_1")},
    }
    teardown_outs = {pair[1] for pair in expected_pairs["disassembly"]}
    assembly_ins = {pair[0] for pair in expected_pairs["assembly"]}

    by_wagon_comp: dict[tuple[int, str], dict[str, tuple[str, str]]] = {}
    for job in engine.jobs:
        if job.wagon is not None and job.phase in ("outbound", "return"):
            by_wagon_comp.setdefault((job.wagon, job.component), {})[job.phase] = (job.origin, job.destination)

    used_in_by_comp: dict[str, set[str]] = {c: set() for c in ("bogie", "wheelset", "coupler", "brake_valve")}
    for (wid, comp), legs in by_wagon_comp.items():
        if "outbound" in legs:
            origin, dest = legs["outbound"]
            assert origin in teardown_outs, f"wagon {wid} {comp} unexpected teardown OUT {origin}"
            assert dest in {p[0] for p in expected_pairs[comp]}, f"wagon {wid} {comp} unexpected IN {dest}"
            used_in_by_comp[comp].add(dest)
        if "outbound" in legs and "return" in legs:
            in_bay = legs["outbound"][1]
            out_bay, asm_bay = legs["return"]
            assert in_bay != out_bay, f"wagon {wid} {comp} reused same IN/OUT port {in_bay}"
            assert (in_bay, out_bay) in expected_pairs[comp], (
                f"wagon {wid} {comp} mismatched IN->OUT pair {(in_bay, out_bay)}"
            )
            assert asm_bay in assembly_ins, f"wagon {wid} {comp} unexpected assembly IN {asm_bay}"

    # Verify multi-line parallel dispatch actually utilizes >= 2 distinct lines per subline
    for comp, used in used_in_by_comp.items():
        assert len(used) >= 2, f"{comp} failed to utilize multiple parallel lines: {used}"

    # Verify explicit ASRS contract: directional storage lane plus shared bearing store dock
    spec = load_scenario("wheelset_workshop_v2")
    asrs_pairs = [tuple(p) for p in spec.runtime_bundle["stage_port_pairs"]["asrs"]]
    assert ("D_STORAGE_IN", "D_STORAGE_OUT") in asrs_pairs
    assert ("D_BEARING_STORE", "D_BEARING_STORE") in asrs_pairs
    for stage_spec in spec.runtime_bundle["G4"]["stage_pipeline_specs"].values():
        assert set(stage_spec.keys()) >= {"positions", "entry_headway_s", "position_service_s"}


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
