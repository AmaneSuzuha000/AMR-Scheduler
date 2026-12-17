"""Deterministic authored geometry for the Workshop-F-100v2 MV5 workshop."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SCENARIO_ID = "Workshop-F-100v2"
SCENE_PATH = Path("scenes/rail_freight_workshop_v2_100agv.json")
SCHEMA_VERSION = "workshop-f-100v2/1"
EVIDENCE_TIER = "F1_authored_100agv_mv5"
BOUNDS_M = (280.0, 180.0)
CORRIDOR_WIDTH_M = 7.0
SPUR_WIDTH_M = 4.0
BERTH_FOOTPRINT_M = 3.5
STAGES = ("disassembly", "bogie", "wheelset", "coupler", "brake_valve", "assembly")
WINGS = ("west_south", "west_north", "east_south", "east_north")


def _bounds(x0: float, y0: float, x1: float, y1: float) -> dict[str, float]:
    return {"x_min_m": x0, "y_min_m": y0, "x_max_m": x1, "y_max_m": y1}


def _node(nid: str, x: float, y: float, kind: str = "traffic", *, slots: int = 1) -> dict[str, Any]:
    row: dict[str, Any] = {"id": nid, "x": x, "y": y, "kind": kind}
    if kind in {"parking", "service_dock"}:
        row["capacity"] = {"slots": slots, "units": 3 * slots}
    if kind == "parking":
        row["safe_wait"] = True
    return row


def _edge(
    source: str,
    target: str,
    *,
    width_m: float = CORRIDOR_WIDTH_M,
    slots: int = 2,
) -> dict[str, Any]:
    return {
        "id": f"edge__{source}__{target}",
        "source": source,
        "target": target,
        "two_way": True,
        "width_m": width_m,
        "speed_limit_mps": 1.2,
        "max_vehicle_units": 3,
        "capacity": {"slots": slots, "units": 3 * slots},
        "physical_path_id": f"path__{source}__{target}",
    }


def _walls() -> list[dict[str, Any]]:
    width, height = BOUNDS_M
    return [
        {"id": "wall_south", "kind": "wall", "bounds": _bounds(0.0, 0.0, width, 0.2)},
        {"id": "wall_north", "kind": "wall", "bounds": _bounds(0.0, height - 0.2, width, height)},
        {"id": "wall_west", "kind": "wall", "bounds": _bounds(0.0, 0.2, 0.2, height - 0.2)},
        {"id": "wall_east", "kind": "wall", "bounds": _bounds(width - 0.2, 0.2, width, height - 0.2)},
    ]


def build_workshop_100v2_scene() -> dict[str, Any]:
    """Return the complete deterministic source scene; no runtime projection is cached."""
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    stage_docks: dict[str, list[str]] = {stage: [] for stage in (*STAGES, "asrs")}

    for row in range(4):
        y = 40.0 + row * 38.0
        for column in range(6):
            x = 70.0 + column * 28.0
            nodes.append(_node(f"aisle_{row}_{column}", x, y))
            if column:
                edges.append(_edge(f"aisle_{row}_{column - 1}", f"aisle_{row}_{column}"))
            if row:
                edges.append(_edge(f"aisle_{row - 1}_{column}", f"aisle_{row}_{column}"))
            stage = STAGES[column]
            lead = f"lead_{row}_{stage}"
            nodes.append(_node(lead, x, y + 8.0))
            edges.append(_edge(f"aisle_{row}_{column}", lead))
            for index in range(3):
                dock = f"dock_{row}_{stage}_{index}"
                nodes.append(_node(dock, x + (index - 1) * 4.5, y + 16.0, "service_dock"))
                edges.append(_edge(lead, dock, width_m=SPUR_WIDTH_M, slots=1))
                stage_docks[stage].append(dock)

    nodes.extend((_node("lead_asrs", 70.0, 30.0), _node("dock_asrs_0", 70.0, 20.0, "service_dock")))
    edges.extend((
        _edge("aisle_0_0", "lead_asrs"),
        _edge("lead_asrs", "dock_asrs_0", width_m=SPUR_WIDTH_M, slots=1),
    ))
    stage_docks["asrs"].append("dock_asrs_0")

    # Two leaves per junction give 26 parking + four charging berths per wing.
    # The first/last nine metres of each feeder are leaf-free access extensions.
    wing_specs = {
        "west_south": (31.0, 13.0, "west", "south"),
        "west_north": (31.0, 93.0, "west", "north"),
        "east_south": (249.0, 13.0, "east", "south"),
        "east_north": (249.0, 93.0, "east", "north"),
    }
    charger_nodes: list[str] = []
    for wing in WINGS:
        feeder_x, first_y, side, half = wing_specs[wing]
        leaves_x = (16.0, 46.0) if side == "west" else (234.0, 264.0)
        park_index = 0
        charge_index = 0
        for junction in range(15):
            y = first_y + junction * 4.5
            feeder = f"pf_{wing}_{junction:02d}"
            nodes.append(_node(feeder, feeder_x, y))
            if junction:
                edges.append(_edge(f"pf_{wing}_{junction - 1:02d}", feeder))
            for leaf_x in leaves_x:
                if junction < 13:
                    leaf = f"park_{wing}_{park_index:02d}"
                    park_index += 1
                else:
                    leaf = f"chg_{wing}_{charge_index:02d}"
                    charger_nodes.append(leaf)
                    charge_index += 1
                nodes.append(_node(leaf, leaf_x, y, "parking"))
                edges.append(_edge(feeder, leaf, width_m=SPUR_WIDTH_M, slots=1))

        connector_x = 60.0 if side == "west" else 220.0
        rows = (0, 1) if half == "south" else (2, 3)
        endpoint_column = 0 if side == "west" else 5
        if half == "south":
            access_y = (4.0, 80.0)
            junctions = (0, 14)
        else:
            access_y = (88.0, 165.0)
            junctions = (0, 14)
        for access, (row, junction, outer_y) in enumerate(zip(rows, junctions, access_y, strict=True)):
            feeder = f"pf_{wing}_{junction:02d}"
            extension = f"pa_{wing}_{access}_0"
            elbow = f"pa_{wing}_{access}_1"
            hall = f"pa_{wing}_{access}_2"
            nodes.extend((
                _node(extension, feeder_x, outer_y),
                _node(elbow, connector_x, outer_y),
                _node(hall, connector_x, 40.0 + row * 38.0),
            ))
            edges.extend((
                _edge(feeder, extension),
                _edge(extension, elbow),
                _edge(elbow, hall),
                _edge(hall, f"aisle_{row}_{endpoint_column}"),
            ))

    directed_edges: list[dict[str, Any]] = []
    for edge in edges:
        forward = {**edge, "two_way": False}
        reverse = {
            **edge,
            "id": f"{edge['id']}__reverse",
            "source": edge["target"],
            "target": edge["source"],
            "two_way": False,
        }
        directed_edges.extend((forward, reverse))

    zones = [
        {"id": "overhaul_hall", "kind": "production", "bounds": _bounds(60.0, 10.0, 220.0, 176.0)},
        *(
            {
                "id": f"{wing}_parking_charging_wing",
                "kind": "parking_charging",
                "bounds": _bounds(6.0 if wing.startswith("west") else 224.0,
                                  6.0 if wing.endswith("south") else 86.0,
                                  56.0 if wing.startswith("west") else 274.0,
                                  84.0 if wing.endswith("south") else 172.0),
            }
            for wing in WINGS
        ),
    ]
    return {
        "scenario_id": SCENARIO_ID,
        "bounds_m": list(BOUNDS_M),
        "metadata": {
            "schema_version": SCHEMA_VERSION,
            "asset_origin": "AUTHORED_SOURCE",
            "evidence_tier": EVIDENCE_TIER,
            "corridor_lanes": 2,
            "corridor_width_m": CORRIDOR_WIDTH_M,
            "berth_footprint_m": [BERTH_FOOTPRINT_M, BERTH_FOOTPRINT_M],
            "parking_berths": 104,
            "charging_berths": 16,
        },
        "nodes": nodes,
        "edges": directed_edges,
        "zones": zones,
        "obstacles": _walls(),
        "stage_docks": stage_docks,
        "charger_nodes": sorted(charger_nodes),
    }


def workshop_100v2_charger_resources(spec: Any) -> tuple[str, ...]:
    """Return sorted physical charger-node resources for an R3 configuration."""
    return tuple(sorted(
        f"node:{node['id']}"
        for node in spec.nodes
        if str(node["id"]).startswith("chg_") and node.get("kind", node.get("type")) == "parking"
    ))


def canonical_scene_json() -> str:
    """Serialize one canonical LF-terminated asset, stable across platforms."""
    return json.dumps(build_workshop_100v2_scene(), ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False) + "\n"


def main() -> None:
    """Regenerate the versioned source asset from its deterministic builder."""
    destination = Path(__file__).resolve().parents[2] / SCENE_PATH
    destination.write_text(canonical_scene_json(), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
