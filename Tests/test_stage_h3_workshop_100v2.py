"""H3 certification for the authored Workshop-F-100v2 full-fleet workshop."""

from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
from itertools import combinations
from math import dist
from pathlib import Path

import pytest

from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.rf_mars.workshop_v2_100agv import (
    SCENARIO_ID,
    canonical_scene_json,
    workshop_100v2_charger_resources,
)
from amr_sched.unified_runtime import UnifiedSession
from amr_sched.unified_runtime.map_maturity import MapMaturityLevel, certify_map_maturity
from amr_sched.unified_runtime.objective_contract import GlobalObjectiveEvaluator
from amr_sched.unified_runtime.r3_runtime import R3Config
from amr_sched.unified_runtime.scenario_loader import (
    get_scenario_catalog,
    list_scenarios,
    load_scenario,
)
from amr_sched.unified_runtime.six_graph_validator import validate_scenario

ROOT = Path(__file__).resolve().parents[1]
SCENE = ROOT / "scenes" / "rail_freight_workshop_v2_100agv.json"
HORIZON_S = 14_400
SMALL_WORKLOAD = Workload((WagonSpec(0, 0, 3, (4, 5, 6, 7), 2),))


def require(condition: bool, message: str) -> None:
    """Fail explicitly even when Python assertions are optimized away."""
    if not condition:
        raise AssertionError(message)


def _r3_config(spec, *, low_soc: bool = False) -> R3Config:
    options = {}
    if low_soc:
        options = {
            "initial_soc": 0.30,
            "charge_threshold_soc": 0.25,
            "spec": replace(R3Config().spec, reserve_soc=0.15),
        }
    return R3Config(
        enabled=True,
        book_charger_trips=True,
        enforce_battery_availability=True,
        charger_resources=workshop_100v2_charger_resources(spec),
        **options,
    )


def _run_session(spec, session_id: str, *, low_soc: bool = False):
    session = UnifiedSession.from_preset(
        session_id,
        SCENARIO_ID,
        preset="M2-Ext-Unified",
        workload=SMALL_WORKLOAD,
        config=RunConfig(seed=71001, fleet_size=100, horizon_s=HORIZON_S),
        fixed_layout_contract=True,
        r3_config=_r3_config(spec, low_soc=low_soc),
        tick_s=300,
        wall_clock=lambda: 0,
        frame_retention=1,
    )
    engine = session._engine
    parking = dict(engine._parking_audit)
    require(len({agent.home for agent in engine.agents}) == 100, "fleet homes are not distinct")
    session.run()
    evaluation = GlobalObjectiveEvaluator.evaluate(GlobalObjectiveEvaluator.capture_session(session))
    return session, parking, evaluation


@pytest.fixture(scope="module")
def workshop_spec():
    return load_scenario(SCENARIO_ID)


@pytest.fixture(scope="module")
def full_fleet_run(workshop_spec):
    return _run_session(workshop_spec, "h3-100agv-smoke")


@pytest.fixture(scope="module")
def charging_run(workshop_spec):
    return _run_session(workshop_spec, "h3-100agv-low-soc", low_soc=True)


def _overlaps(first, second) -> bool:
    return (
        min(first["x_max_m"], second["x_max_m"])
        > max(first["x_min_m"], second["x_min_m"]) + 1e-8
        and min(first["y_max_m"], second["y_max_m"])
        > max(first["y_min_m"], second["y_min_m"]) + 1e-8
    )


def test_versioned_asset_and_catalog_registration(workshop_spec):
    payload = SCENE.read_bytes()
    require(payload.decode("utf-8") == canonical_scene_json(), "scene is not canonical builder output")
    require(len(payload) < 300_000, "scene exceeds the compact-asset budget")
    expected_hash = sha256(payload.replace(b"\r\n", b"\n")).hexdigest()
    require(workshop_spec.asset_sha256 == expected_hash, "loader asset digest differs from the scene")
    require(workshop_spec.asset_origin == "AUTHORED_SOURCE", "incorrect authored-source provenance")
    require(workshop_spec.runtime_bundle["provenance"]["evidence_tier"] == "F1_authored_100agv_mv5",
            "missing F1 evidence tier")
    require(SCENARIO_ID in list_scenarios(), "scenario is absent from loader discovery")
    active = {row["scenario_id"] for row in get_scenario_catalog()}
    require(SCENARIO_ID not in active, "new scenario changed the curated active catalog")
    require(len(active) == 6, "existing active catalog inventory changed")


def test_mv5_formal_audit_and_physical_berths(workshop_spec):
    report = certify_map_maturity(workshop_spec, fleet_size=100)
    require(report.level is MapMaturityLevel.MV5, f"MV5 failed: {report.blockers_for_next_level}")
    require(report.blockers == (), f"MV5 blockers: {report.blockers}")
    require(report.authored_parking_slots == 120, "incorrect authored parking capacity")
    require(report.connected_components == 1, "navigation graph is disconnected")
    require(report.unreachable_od_pairs == (), "required OD pairs are unreachable")
    audit = validate_scenario(workshop_spec, fleet_size=100)
    require(audit.errors == (), f"six-graph errors: {audit.errors}")

    parking = tuple(
        node for node in workshop_spec.nodes
        if node.get("kind") == "parking" and str(node["id"]).startswith(("park_", "chg_"))
    )
    require(len(parking) == 120, "expected 120 physical parking/charging leaves")
    require(sum(node["id"].startswith("park_") for node in parking) == 104, "parking count is not 104")
    require(sum(node["id"].startswith("chg_") for node in parking) == 16, "charger count is not 16")
    require(all(node["capacity"] == {"slots": 1, "units": 3} and node["safe_wait"]
                for node in parking), "a berth is not a single-AGV safe-wait leaf")
    expected_chargers = tuple(sorted(f"node:{node['id']}" for node in parking
                                     if node["id"].startswith("chg_")))
    require(workshop_100v2_charger_resources(workshop_spec) == expected_chargers,
            "charger helper does not expose exactly the 16 physical chargers")

    adjacency = {node["id"]: set() for node in workshop_spec.nodes}
    for edge in workshop_spec.edges:
        adjacency[edge["source"]].add(edge["target"])
        adjacency[edge["target"]].add(edge["source"])
    require(all(len(adjacency[node["id"]]) == 1 for node in parking),
            "a parking/charging berth violates the degree-one guarded-tour invariant")
    points = [(node["x"], node["y"]) for node in parking]
    require(len(set(points)) == 120, "duplicate physical berth coordinates")
    require(min(dist(first, second) for first, second in combinations(points, 2)) >= 4.4,
            "two berth centers are closer than 4.4 m")

    parking_ids = {f"standby_charging_bay_{node['id']}" for node in parking}
    bays = {bay["id"]: bay for bay in workshop_spec.runtime_bundle["G1"]["bays"]}
    require(parking_ids <= bays.keys(), "a physical leaf lacks a formal G1 bay")
    for bay_id in parking_ids:
        box = bays[bay_id]["bounds"]
        area = ((box["x_max_m"] - box["x_min_m"])
                * (box["y_max_m"] - box["y_min_m"]))
        require(area >= 12.0, f"undersized berth: {bay_id}")
        require(bays[bay_id]["capacity"]["slots"] == 1, f"multi-slot berth: {bay_id}")
        for other_id, other in bays.items():
            if other_id != bay_id:
                require(not _overlaps(box, other["bounds"]), f"bay overlap: {bay_id} / {other_id}")
        for wall in workshop_spec.runtime_bundle["G1"]["obstacles"]:
            require(not _overlaps(box, wall["bounds"]), f"berth/wall overlap: {bay_id}")


def test_full_fleet_13_of_13_pass(full_fleet_run):
    session, parking, evaluation = full_fleet_run
    engine = session._engine
    require(parking["overflow_berths"] == 0, "overflow berths were allocated")
    require(parking["overflow_vehicles"] == 0, "fleet exceeds authored physical berths")
    require(parking["duplicate_coordinates"] == 0, "runtime duplicated berth coordinates")
    require(parking["authored_berths"] == 120, "runtime did not retain all authored berths")
    require(engine.now == HORIZON_S, "full-fleet run did not reach its horizon")
    require(engine.collisions == 0, "full-fleet run reported collisions")
    require(len(engine.monitor.closed) == 0, "full-fleet run reported deadlocks")
    require(evaluation.constraint_status == "PASS", "global constraint status is not PASS")
    require(len(evaluation.feasibility.checks) == 13, "global evaluator did not emit 13 checks")
    require(all(check.status == "PASS" for check in evaluation.feasibility.checks),
            f"non-PASS checks: {evaluation.feasibility.checks}")
    statuses = evaluation.feasibility.by_name
    for name in ("resource_capacity", "battery_reserve", "charging_capacity"):
        require(statuses[name].status == "PASS", f"{name} did not pass")


def test_low_soc_real_charger_trips(charging_run):
    session, _parking, evaluation = charging_run
    battery = session.r3_projection()["battery"]
    require(battery["charger_trip_count"] >= 1, "no real charger trip was booked")
    require(battery["charger_deadhead_m"] > 0.0, "charger trip had no physical deadhead")
    require(battery["charger_booking_failures"] == 0, "charger booking failed")
    require(battery["soc_floor_breaches"] == 0, "battery SoC floor was breached")
    require(session._engine._r3.config.spec.reserve_soc == 0.15, "reserve SoC is not 0.15")
    require(session._engine._r3.config.initial_soc == 0.30, "initial SoC is not 0.30")
    require(session._engine._r3.config.charge_threshold_soc == 0.25, "charge threshold is not 0.25")
    statuses = evaluation.feasibility.by_name
    require(statuses["battery_reserve"].status == "PASS", "battery reserve did not pass")
    require(statuses["charging_capacity"].status == "PASS", "charging capacity did not pass")
    require(evaluation.constraint_status == "PASS", "low-SoC global constraints did not pass")
