"""Deterministic metric G1-G6 contracts for the authored industrial layouts."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from itertools import combinations
from math import dist, hypot, sqrt
from typing import TYPE_CHECKING

from .models import plain


def _point_segment_dist(p, a, b) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    den = dx * dx + dy * dy
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / den)) if den else 0.0
    return hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _segment_box_dist(a, b, bounds) -> float:
    left, bottom, _, right, top, _ = bounds
    low, high = 0.0, 1.0
    for origin, direction, mn, mx in ((a[0], b[0] - a[0], left, right), (a[1], b[1] - a[1], bottom, top)):
        if abs(direction) < 1e-12:
            if not mn <= origin <= mx:
                low, high = 1.0, 0.0
                break
        else:
            t0, t1 = sorted(((mn - origin) / direction, (mx - origin) / direction))
            low, high = max(low, t0), min(high, t1)
    if low <= high:
        return 0.0
    def _point_box(p):
        return hypot(max(left - p[0], 0.0, p[0] - right), max(bottom - p[1], 0.0, p[1] - top))
    return min(_point_box(a), _point_box(b),
               *(_point_segment_dist(p, a, b) for p in ((left, bottom), (left, top), (right, bottom), (right, top))))

if TYPE_CHECKING:
    from .scenario_loader import ScenarioSpec

CLEARANCE_M = 0.25
STAGE_CLASSES = {
    "disassembly": "Universal_Heavy_AGV",
    "bogie": "Heavy_Bogie_AGV",
    "wheelset": "Heavy_Wheelset_AGV",
    "coupler": "Medium_Coupler_AGV",
    "brake_valve": "Light_Valve_Consumable_AGV",
    "assembly": "Universal_Heavy_AGV",
    "asrs": "Light_Valve_Consumable_AGV",
}
VEHICLE_CLASSES = (
    dict(id="Heavy_Bogie_AGV", width_m=2.9, v_max_mps=1.2, a_max_mps2=0.35),
    dict(id="Heavy_Wheelset_AGV", width_m=2.4, v_max_mps=1.4, a_max_mps2=0.42),
    dict(id="Medium_Coupler_AGV", width_m=1.65, v_max_mps=1.6, a_max_mps2=0.5),
    dict(id="Light_Valve_Consumable_AGV", width_m=1.1, v_max_mps=1.8, a_max_mps2=0.65),
    dict(id="Universal_Heavy_AGV", width_m=2.9, v_max_mps=1.2, a_max_mps2=0.35),
)


def _bounds(x0, y0, x1, y1):
    return dict(x_min_m=x0, y_min_m=y0, x_max_m=x1, y_max_m=y1)


def build_mv5_bundle(
    spec: ScenarioSpec,
    *,
    stage_docks: Mapping[str, str | Sequence[str]],
    obstacles=(),
) -> dict:
    """Project the same directed navigation records into a complete formal bundle.

    The procedural factories have explicit perimeter walls. The wheelset layout
    supplies its full static collision inventory and measured lane widths.
    Multi-slot staging bays retain their authored slot and footprint capacities.
    """
    nodes = [plain(n) for n in spec.nodes]
    by_id = {n["id"]: n for n in nodes}
    stage_bay_groups = {
        stage: (tuple(docks) if not isinstance(docks, str) else (docks,))
        for stage, docks in stage_docks.items()
    }
    if (set(stage_bay_groups) != set(STAGE_CLASSES)
            or any(not docks or any(dock not in by_id for dock in docks)
                   for docks in stage_bay_groups.values())):
        raise ValueError("Every production stage requires existing authored docks")
    stage_docks = {stage: docks[0] for stage, docks in stage_bay_groups.items()}
    for node in nodes:
        node["xy_m"] = [node["x"], node["y"]]
        node["clearance_each_side_m"] = CLEARANCE_M
        if node.get("kind", node.get("type")) in {"staging", "parking", "standby"} or node["id"] == "D_PARK":
            node["safe_wait"] = True

    obstacle_rows = [plain(row) for row in obstacles]
    xs = [n["x"] for n in nodes]
    ys = [n["y"] for n in nodes]
    if obstacle_rows:
        facility = _bounds(0.0, 0.0, *spec.bounds_m)
    else:
        # These walls enclose the parametric layout, including multi-berth staging footprints.
        max_slots = max((
            (n.get("capacity", {}).get("slots", 1) if isinstance(n.get("capacity"), Mapping) else int(n.get("capacity", n.get("agv_capacity", 1)) or 1))
            for n in nodes
            if n.get("kind", n.get("type")) in {"staging", "parking", "standby"} or n["id"] == "D_PARK"
        ), default=1)
        margin = max(6.0, 0.5 * sqrt(max(1, max_slots) * 4.0) + 1.2)
        x0, y0, x1, y1 = min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin
        facility = _bounds(x0, y0, x1, y1)
        obstacle_rows = [
            dict(id="wall_south", kind="wall", bounds=_bounds(x0, y0, x1, y0 + 0.2)),
            dict(id="wall_north", kind="wall", bounds=_bounds(x0, y1 - 0.2, x1, y1)),
            dict(id="wall_west", kind="wall", bounds=_bounds(x0, y0 + 0.2, x0 + 0.2, y1 - 0.2)),
            dict(id="wall_east", kind="wall", bounds=_bounds(x1 - 0.2, y0 + 0.2, x1, y1 - 0.2)),
        ]

    edges = []
    paths = defaultdict(list)
    for source in spec.edges:
        edge = plain(source)
        a, b = by_id[edge["source"]], by_id[edge["target"]]
        length = edge.get("length_m", dist((a["x"], a["y"]), (b["x"], b["y"])))
        capacity = edge.get("capacity", {})
        slots = capacity.get("slots", 1) if isinstance(capacity, Mapping) else capacity or 1
        width = edge.get("width_m", 3.5 * slots)
        compatible = [c["id"] for c in VEHICLE_CLASSES if c["width_m"] + 2 * CLEARANCE_M <= width + 1e-8]
        if not compatible:
            raise ValueError(f"No vehicle fits authored edge {edge['id']}")
        path = edge.get("physical_path_id", edge.get("resource", edge["id"]))
        speed = min(1.2, edge.get("speed_limit_mps", edge.get("v_max_mps", 0.6)))
        edge['forward'] = edge['source'] < edge['target']
        edge.update(
            length_m=length, speed_limit_mps=speed, v_max_mps=speed, a_max_mps2=0.35,
            width_m=width, clearance_each_side_m=CLEARANCE_M, compatible_classes=compatible,
            empty_compatible_classes=compatible, loaded_compatible_classes=compatible,
            load_states=["empty", "loaded"], max_vehicle_units=edge.get("max_vehicle_units", 3),
            s0_m=0.0, s1_m=length, physical_path_id=path,
            centerline_m=edge.get("centerline", [[a["x"], a["y"]], [b["x"], b["y"]]]),
        )
        edges.append(edge)
        paths[path].append(edge)

    bays = []
    for index, node in enumerate(nodes):
        kind = node.get("kind", node.get("type"))
        if kind not in {"staging", "parking", "standby", "station", "service_dock", "dock"}:
            continue
        parking = kind in {"staging", "parking", "standby"} or node["id"] == "D_PARK"
        capacity = node.get("capacity", node.get("agv_capacity", 1))
        slots = capacity.get("slots", 1) if isinstance(capacity, Mapping) else capacity
        base_radius = 0.8 if spec.scenario_id in {"wheelset_workshop_v2", "MAP-02 v2"} else 1.75
        radius = max(base_radius, 0.5 * sqrt(max(1, int(slots)) * 4.0)) if (parking and int(slots) > 1) else base_radius
        bays.append(dict(
            id=f"standby_charging_bay_{node['id']}" if parking else f"handoff_bay_{index:03d}",
            node_id=node["id"], kind="parking" if parking else "handoff",
            capacity=plain(capacity) if isinstance(capacity, Mapping) else dict(slots=slots, units=3 * slots),
            bounds=_bounds(node["x"] - radius, node["y"] - radius, node["x"] + radius, node["y"] + radius),
        ))

    zones = []
    for stage, dock in stage_docks.items():
        docks = stage_bay_groups[stage]
        dock_nodes = [by_id[d] for d in docks]
        node = dock_nodes[0]
        zone_id = f"{stage}_sub_line" if stage in {"bogie", "wheelset", "coupler", "brake_valve"} else (
            "asrs_warehouse" if stage == "asrs" else stage)
        zones.append(dict(id=zone_id, kind="production", dock_ids=list(docks),
                          bounds=_bounds(min(n["x"] for n in dock_nodes) - 1, min(n["y"] for n in dock_nodes) - 1,
                                         max(n["x"] for n in dock_nodes) + 1, max(n["y"] for n in dock_nodes) + 1)))

    resources = [dict(
        id=f"traffic_{index:04d}", lock_mode="exclusive_lock", headway_s=0.0,
        physical_path_ids=[path], edge_ids=[e["id"] for e in records],
        node_ids=sorted({endpoint for e in records for endpoint in (e["source"], e["target"])}),
    ) for index, (path, records) in enumerate(sorted(paths.items()))]

    incident = defaultdict(set)
    for edge in edges:
        for node in (edge['source'], edge['target']):
            incident[node].add(edge['physical_path_id'])
    for index, (node, physical_paths) in enumerate(sorted(incident.items())):
        resources.append(dict(id=f"junction_{index:04d}", lock_mode="exclusive_lock", headway_s=4.0,
                              physical_path_ids=sorted(physical_paths), node_ids=[node]))

    # Distinct graph nodes can occupy the same geometric crossing. Reserve
    # the intersecting swept corridors together, including their stop points.
    representatives = [records[0] for _, records in sorted(paths.items())]
    for index, (first, second) in enumerate(combinations(representatives, 2)):
        first_nodes = {first['source'], first['target']}
        second_nodes = {second['source'], second['target']}
        if first_nodes & second_nodes:
            continue
        a, b = first['centerline_m'][0], first['centerline_m'][-1]
        c, d = second['centerline_m'][0], second['centerline_m'][-1]
        box = (min(c[0], d[0]), min(c[1], d[1]), 0, max(c[0], d[0]), max(c[1], d[1]), 1)
        if _segment_box_dist(a, b, box) < 2.0:
            resources.append(dict(id=f"junction_crossing_{index:05d}", lock_mode="exclusive_lock", headway_s=4.0,
                                  physical_path_ids=[first['physical_path_id'], second['physical_path_id']],
                                  node_ids=sorted(first_nodes | second_nodes)))

    routes = []
    for stage, cid in STAGE_CLASSES.items():
        if stage in {"disassembly", "assembly"}:
            sources, targets = stage_bay_groups["disassembly"], stage_bay_groups["assembly"]
        elif stage == "asrs":
            sources, targets = stage_bay_groups["asrs"], stage_bay_groups["wheelset"]
        else:
            sources, targets = stage_bay_groups["disassembly"], stage_bay_groups[stage]
        for direction, origins, destinations in (("outbound", sources, targets), ("return", targets, sources)):
            for origin in origins:
                for destination in destinations:
                    routes.append(dict(id=f"{stage}_{direction}_{origin}_{destination}", stage=stage,
                                       source=origin, target=destination, vehicle_class_id=cid))
        if stage in {"bogie", "wheelset", "coupler", "brake_valve"}:
            for origin in stage_bay_groups[stage]:
                for destination in stage_bay_groups["assembly"]:
                    routes.append(dict(id=f"{stage}_assembly_{origin}_{destination}", stage=stage,
                                       source=origin, target=destination, vehicle_class_id=cid))

    stations = [dict(id=stage, node_id=docks[0], bay_ids=list(docks), calendar_s=[[0, 28800]])
                for stage, docks in stage_bay_groups.items()]
    operations = [dict(id=stage, station_ids=[stage], duration_s=duration)
                  for stage, duration in zip(STAGE_CLASSES, (600, 1600, 1350, 1050, 750, 720, 60))]
    operations.extend((dict(id="wheelset_prepare_ndt", station_ids=["wheelset"], duration_s=60),
                       dict(id="wheelset_ndt", station_ids=["wheelset"], duration_s=60)))
    precedence = [["disassembly", s] for s in ("bogie", "wheelset", "coupler", "brake_valve")]
    precedence.extend([[s, "assembly"] for s in ("bogie", "coupler", "brake_valve")])
    precedence.extend([["asrs", "wheelset"], ["wheelset", "wheelset_prepare_ndt"],
                       ["wheelset_prepare_ndt", "wheelset_ndt"], ["wheelset_ndt", "assembly"]])
    items = [dict(id=item, unit="unit") for item in (
        "bearing", "bogie", "bogie_cradle", "bogie_residual_core", "bogie_serviced_core",
        "brake_shoe", "brake_valve", "brake_valve_tray", "consumable_pallet", "coupler",
        "coupler_draft_gear", "coupler_dual_cradle", "seal", "valve_pallet",
        "wagon_as_received", "wagon_assembled", "wagon_body", "wagon_identified",
        "wagon_overhauled", "wheelset", "wheelset_saddle", "worn_bearing",
        "worn_brake_shoe", "worn_seal",
    )]
    equipment = [f"custodian_{stage}" for stage in stage_docks]
    points = [dict(id=f"handoff_{stage}_{dock}", node_id=dock,
                   equipment_ids=[f"custodian_{stage}", *(c["id"] for c in VEHICLE_CLASSES)])
              for stage, docks in stage_bay_groups.items() for dock in docks]
    crossing_paths = {path for r in resources if r['id'].startswith('junction_') for path in r['physical_path_ids']}
    dock_nodes = {dock for group in stage_bay_groups.values() for dock in group}
    exclusive = []
    following = []
    for resource in resources:
        path_ids = resource['physical_path_ids']
        path_edges = [edge for edge in edges if edge['physical_path_id'] in path_ids]
        eligible = (
            resource['id'].startswith('traffic_') and len(path_ids) == 1
            and path_ids[0] not in crossing_paths
            and all(
                edge['length_m'] >= 12.0
                and all(node not in dock_nodes and by_id[node].get('kind', by_id[node].get('type')) not in
                        {'dock', 'station', 'service_dock', 'parking', 'staging', 'standby', 'wait_area'}
                        for node in (edge['source'], edge['target']))
                for edge in path_edges
            )
        )
        if eligible:
            resource['lock_mode'] = 'headway_following'
            resource['headway_s'] = 4.0
            following.append(resource)
        else:
            exclusive.append(resource)
    return dict(
        scenario_id=spec.scenario_id, physical_feedback=True,
        G1=dict(bounds=facility, clearance_each_side_m=CLEARANCE_M, zones=zones, bays=bays,
                obstacles=obstacle_rows, aisles=[]),
        G2=dict(nodes=nodes, edges=edges, vehicle_classes=plain(VEHICLE_CLASSES), required_routes=routes),
        G3=dict(resources=resources, exclusive_lock=exclusive, headway_following=following, conflict_pairs=[]),
        G4=dict(stage_docks=dict(stage_docks), stage_bay_groups={k: list(v) for k, v in stage_bay_groups.items()},
                stations=stations, operations=operations, precedence=precedence,
                rework_guards=[dict(source="wheelset_ndt", target="wheelset_prepare_ndt", max_visits=1,
                                    condition="NDT_FAIL_REPAIRABLE_AND_BELOW_CAP")],
                shift_calendars={f"{hours}h": [[0, hours * 3600]] for hours in (8, 16, 20, 24)}),
        G5=dict(items=items, bom=[dict(operation_id="wheelset", item_id="bearing", kind="consume", quantity=2, unit="unit")],
                kitting_modes=["SERIAL_MATCHED", "INTERCHANGEABLE_POOL", "HYBRID_KITTING"]),
        G6=dict(equipment_ids=equipment, points=points, events=[], initial_custody=[],
                receipt_lineage=["TaskRelease", "RouteRequest", "PickupReceipt", "DeliveryReceipt"],
                policy_contract=dict(sender_ack_required=True, receiver_ack_required=True,
                                     exclusive_custody=True, release_after_delivery_receipt=True)),
        material_routes=routes,
        provenance=dict(kind="deterministic_authored_projection", source_paths=list(spec.source_paths)),
    )
