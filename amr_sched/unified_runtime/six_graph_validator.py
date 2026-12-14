"""Pure-Python G1-G6 topology, clearance, parking, and well-formedness validator."""

from __future__ import annotations

import json
from collections import Counter, defaultdict, deque
from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
from itertools import pairwise
from math import dist, isclose, isfinite
from typing import Any

from .models import freeze, plain
from .scenario_loader import ScenarioSpec

_EPS = 1e-8
_ENDPOINT_TOLERANCE_M = 1e-6
_CENTERLINE_FIELDS = ("centerline_m", "centerline")


@dataclass(frozen=True, slots=True)
class SixGraphAuditReport:
    """Structured audit verdict across G1-G6, clearance, parking, and well-formedness."""

    scenario_id: str
    valid: bool
    asset_origin: str
    asset_sha256: str | None
    errors: tuple[str, ...]
    warnings: tuple[str, ...]
    summary: Mapping[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "errors", tuple(self.errors))
        object.__setattr__(self, "warnings", tuple(self.warnings))
        object.__setattr__(self, "summary", freeze(self.summary))

    def to_dict(self) -> dict[str, Any]:
        """Return detached JSON-compatible validation report."""
        return plain(self)


def _dimension_errors(value, path):
    """Validate supplied metric dimensions, including optional projected fields."""
    positive = {'width_m', 'length_m', 'height_m', 'area_m2', 'area', 'a_max', 'v_max',
                'a_max_mps2', 'v_max_mps', 'speed_mps', 'speed_limit_mps', 's1_m',
                'turning_radius_m'}
    nonnegative = {'s0_m', 'clearance_each_side_m', 'min_turning_radius_m'}
    errors = []
    if isinstance(value, Mapping):
        for key, item in value.items():
            label = f'{path}.{key}'
            if key in positive | nonnegative and not (key == 'turning_radius_m' and item is None):
                try:
                    valid = (not isinstance(item, bool) and isfinite(float(item))
                             and (float(item) > 0 if key in positive else float(item) >= 0))
                except (TypeError, ValueError, OverflowError):
                    valid = False
                if not valid:
                    errors.append(f'{label}: requires a finite {"positive" if key in positive else "nonnegative"} dimension')
            if key == 'polygon':
                if (not isinstance(item, (list, tuple)) or len(item) < 3
                        or not all(_finite_point(point) for point in item)):
                    errors.append(f'{label}: requires finite polygon coordinates')
                else:
                    points = [(float(point[0]), float(point[1])) for point in item]
                    area = abs(sum(a[0] * b[1] - b[0] * a[1]
                                   for a, b in zip(points, points[1:] + points[:1]))) / 2
                    if not isfinite(area) or area <= 0:
                        errors.append(f'{label}: requires a finite positive area')
            if key in {'xy', 'xy_m'} and not _finite_point(item):
                errors.append(f'{label}: requires a finite XY point')
            if key in {'x', 'y', 'x_m', 'y_m'}:
                try:
                    coordinate_valid = not isinstance(item, bool) and isfinite(float(item))
                except (TypeError, ValueError, OverflowError):
                    coordinate_valid = False
                if not coordinate_valid:
                    errors.append(f'{label}: requires a finite coordinate')
            errors.extend(_dimension_errors(item, label))
    elif isinstance(value, (tuple, list)):
        for i, item in enumerate(value):
            errors.extend(_dimension_errors(item, f'{path}[{i}]'))
    return errors


def geometry_digest(spec):
    """Bind a certification to the frozen formal and projected metric geometry."""
    geometry = dict(formal=spec.runtime_bundle, nodes=spec.nodes, edges=spec.edges,
                    bays=spec.bays, areas=spec.areas, bounds_m=spec.bounds_m)
    payload = json.dumps(plain(geometry), sort_keys=True, separators=(',', ':'),
                         ensure_ascii=False, allow_nan=False)
    return sha256(payload.encode('utf-8')).hexdigest()


def _parking_bay(bay):
    return (bay.get('kind', bay.get('type')) in {'parking', 'staging', 'wait_area', 'safe_wait', 'standby'}
            or any(token in str(bay.get('id', '')).lower() for token in ('park', 'charg', 'standby', 'staging_buffer')))


def _parking_overlaps(bays):
    parking = [bay for bay in bays if _parking_bay(bay) and _valid_rect_corners(bay.get('bounds'))]
    return [(a['id'], b['id']) for i, a in enumerate(parking) for b in parking[i + 1:]
            if _rect_overlaps(a['bounds'], b['bounds'])]


def _rect_corners(bounds: Mapping[str, Any]) -> tuple[tuple[float, float], ...]:
    x0, x1 = float(bounds["x_min_m"]), float(bounds["x_max_m"])
    y0, y1 = float(bounds["y_min_m"]), float(bounds["y_max_m"])
    return (x0, y0), (x1, y0), (x1, y1), (x0, y1)


def _valid_rect_corners(bounds: Any) -> tuple[tuple[float, float], ...]:
    if not isinstance(bounds, Mapping):
        return ()
    try:
        corners = _rect_corners(bounds)
    except (KeyError, TypeError, ValueError, OverflowError):
        return ()
    (x0, y0), _, (x1, y1), _ = corners
    if all(isfinite(v) for v in (x0, y0, x1, y1)) and x0 < x1 and y0 < y1:
        return corners
    return ()


def _rect_contains(outer: Mapping[str, Any], pt: tuple[float, float]) -> bool:
    x, y = float(pt[0]), float(pt[1])
    return (
        float(outer["x_min_m"]) - _EPS <= x <= float(outer["x_max_m"]) + _EPS
        and float(outer["y_min_m"]) - _EPS <= y <= float(outer["y_max_m"]) + _EPS
    )


def _segment_hits_rect_interior(p1: Any, p2: Any, rect: Mapping[str, Any], eps: float = 1e-3) -> bool:
    """Return True if 2D segment p1->p2 intersects the strict interior of rect."""
    x0 = float(rect["x_min_m"]) + eps
    y0 = float(rect["y_min_m"]) + eps
    x1 = float(rect["x_max_m"]) - eps
    y1 = float(rect["y_max_m"]) - eps
    if x0 >= x1 or y0 >= y1:
        return False
    ax, ay = float(p1[0]), float(p1[1])
    dx, dy = float(p2[0]) - ax, float(p2[1]) - ay
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, ax - x0), (dx, x1 - ax), (-dy, ay - y0), (dy, y1 - ay)):
        if abs(p) < 1e-12:
            if q < 0.0:
                return False
        else:
            r = q / p
            if p < 0.0:
                if r > t1:
                    return False
                if r > t0:
                    t0 = r
            else:
                if r < t0:
                    return False
                if r < t1:
                    t1 = r
    return t0 <= t1


def _finite_point(point: Any) -> bool:
    try:
        return isinstance(point, (list, tuple)) and len(point) == 2 and all(
            type(value) in (int, float) and isfinite(value) for value in point
        )
    except OverflowError:
        return False


def _centerline_errors(edge, endpoints, obstacles, *, check_runtime_segment=True):
    """Check authored polylines and the segment used by the planar simulator."""
    eid = edge.get("id") or edge.get("edge_id") or "<unnamed>"
    errors = []
    lines = []
    if all(_finite_point(point) for point in endpoints):
        for field in _CENTERLINE_FIELDS:
            if field not in edge:
                continue
            line = edge[field]
            if not isinstance(line, (list, tuple)) or len(line) < 2 or not all(map(_finite_point, line)):
                errors.append(f"G2 {eid}: {field} requires at least two finite XY points")
                continue
            if any(dist(point, endpoint) > _ENDPOINT_TOLERANCE_M
                   for point, endpoint in zip((line[0], line[-1]), endpoints)):
                errors.append(f"G2 {eid}: {field} does not meet directed source/target coordinates")
            geometry = tuple(map(tuple, line))
            if geometry not in lines:
                lines.append(geometry)
        segment = tuple(map(tuple, endpoints))
        paths = [("centerline", line) for line in lines]
        if check_runtime_segment and segment not in lines:
            paths.append(("runtime segment" if lines or errors else "centerline", segment))
        for label, line in paths:
            hit = next((obs["id"] for a, b in pairwise(line) for obs in obstacles
                        if _segment_hits_rect_interior(a, b, obs["bounds"])), None)
            if hit is not None:
                errors.append(f"G2 {eid}: {label} intersects obstacle {hit}")
    return errors


def _rect_overlaps(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    return (
        min(float(a["x_max_m"]), float(b["x_max_m"])) > max(float(a["x_min_m"]), float(b["x_min_m"])) + _EPS
        and min(float(a["y_max_m"]), float(b["y_max_m"])) > max(float(a["y_min_m"]), float(b["y_min_m"])) + _EPS
    )


def _reachable(adj: Mapping[str, set[str]], start: str) -> set[str]:
    seen = {start}
    q = deque([start])
    while q:
        u = q.popleft()
        for v in adj.get(u, ()):
            if v not in seen:
                seen.add(v)
                q.append(v)
    return seen


def _find_bay_points(g1: Mapping[str, Any], nodes_by_id: Mapping[str, Mapping[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    bays = g1.get("bays", ())
    parking = []
    for bay in bays:
        bid = str(bay.get("id", ""))
        if any(tok in bid.lower() for tok in ("park", "charg", "standby")):
            corners = _valid_rect_corners(bay.get("bounds"))
            if not corners:
                continue
            (x0, y0), _, (x1, y1), _ = corners
            cx = 0.5 * x0 + 0.5 * x1
            cy = 0.5 * y0 + 0.5 * y1
            parking.append(dict(id=bid, xy=(round(cx, 4), round(cy, 4))))
    if not parking:
        for nid, n in nodes_by_id.items():
            if any(tok in nid.lower() for tok in ("park", "charg", "standby")) and "__" not in nid:
                xy = n["xy_m"]
                if _finite_point(xy):
                    parking.append(dict(id=nid, xy=(round(float(xy[0]), 4), round(float(xy[1]), 4))))
    return {"authored": parking}


def validate_runtime_bundle(
    bundle: Mapping[str, Any],
    *,
    scenario_id: str = "custom",
    fleet_size: int | None = None,
    asset_origin: str = "CUSTOM_UPLOAD",
    asset_sha256: str | None = None,
) -> SixGraphAuditReport:
    """Validate a six-graph runtime bundle (G1-G6), class clearances, parking, and well-formedness."""
    errors: list[str] = _dimension_errors(bundle, 'bundle')
    warnings: list[str] = []
    if errors:
        return SixGraphAuditReport(scenario_id, False, asset_origin, asset_sha256,
                                   tuple(errors), (), {})

    required = ("G1", "G2", "G3", "G4", "G5", "G6")
    missing = [g for g in required if g not in bundle or not isinstance(bundle[g], Mapping)]
    if missing:
        errors.append(f"Missing six-graph sections: {missing}")
        return SixGraphAuditReport(
            scenario_id=scenario_id, valid=False, asset_origin=asset_origin, asset_sha256=asset_sha256,
            errors=tuple(errors), warnings=tuple(warnings), summary={"missing_sections": missing},
        )

    g1, g2, g3, g4, g5, g6 = (bundle[g] for g in required)

    # ---- G1: Facility geometry & obstacles ----
    bounds = g1.get("bounds", {})
    clearance = float(g1.get("clearance_each_side_m", 0.0))
    if not isfinite(clearance) or clearance < 0:
        errors.append("G1: negative side clearance")
    if not _valid_rect_corners(bounds):
        errors.append("G1: facility requires complete finite ordered bounds")
        bounds = {}

    zones = list(g1.get("zones", ()))
    bays = list(g1.get("bays", ()))
    aisles = list(g1.get("aisles", ()))
    obstacles = list(g1.get("obstacles", ()))
    seen_region_ids: set[str] = set()
    for reg in (*zones, *bays, *aisles, *obstacles):
        rid = reg.get("id")
        if not rid or rid in seen_region_ids:
            errors.append(f"G1: missing or duplicate region id {rid!r}")
        else:
            seen_region_ids.add(rid)
        corners = _valid_rect_corners(reg.get("bounds"))
        if not corners:
            errors.append(f"G1 {rid}: requires complete finite ordered bounds with positive dimensions")
        elif bounds and not all(_rect_contains(bounds, pt) for pt in corners):
            errors.append(f"G1 {rid}: outside facility bounds")
    obstacles = [obs for obs in obstacles if _valid_rect_corners(obs.get("bounds"))]

    for reg in (*zones, *bays, *aisles, *obstacles):
        corners = _valid_rect_corners(reg.get('bounds'))
        if corners:
            (x0, y0), _, (x1, y1), _ = corners
            area = (x1 - x0) * (y1 - y0)
            if not isfinite(area) or area <= 0:
                errors.append(f"G1 {reg.get('id')}: requires a finite positive area")
    for first, second in _parking_overlaps(bays):
        errors.append(f'G1 parking: overlapping parking bays {first} and {second}')
    for bay in bays:
        corners = _valid_rect_corners(bay.get('bounds'))
        if _parking_bay(bay) and corners and ('capacity' in bay or 'agv_capacity' in bay):
            (x0, y0), _, (x1, y1), _ = corners
            capacity = bay.get('capacity', bay.get('agv_capacity', 1))
            slots = capacity.get('slots', 1) if isinstance(capacity, Mapping) else capacity
            if type(slots) is int and slots == 1 and (x1 - x0) * (y1 - y0) < 2.0 - _EPS:
                errors.append(f"G1 {bay['id']}: parking requires at least 2 m^2 per slot")
    # ---- G2: Navigation graph, kinematic limits, swept width, obstacles & per-class reachability ----
    nodes = list(g2.get("nodes", ()))
    edges = list(g2.get("edges", ()))
    classes = list(g2.get("vehicle_classes", ()))
    nodes_by_id: dict[str, Mapping[str, Any]] = {}
    for n in nodes:
        nid = n.get("id")
        if not nid or nid in nodes_by_id:
            errors.append(f"G2: missing or duplicate node id {nid!r}")
            continue
        nodes_by_id[nid] = n
        xy = n.get("xy_m")
        if not _finite_point(xy):
            errors.append(f"G2 {nid}: invalid xy_m")
            continue
        if bounds and not _rect_contains(bounds, xy):
            errors.append(f"G2 {nid}: outside facility bounds")
        for obs in obstacles:
            ob = obs["bounds"]
            if (float(ob["x_min_m"]) + _EPS < float(xy[0]) < float(ob["x_max_m"]) - _EPS
                    and float(ob["y_min_m"]) + _EPS < float(xy[1]) < float(ob["y_max_m"]) - _EPS):
                errors.append(f"G2 {nid}: node inside obstacle {obs['id']}")

    classes_by_id: dict[str, Mapping[str, Any]] = {}
    for vc in classes:
        cid = vc.get("id")
        if not cid or cid in classes_by_id:
            errors.append(f"G2: invalid or duplicate vehicle class {cid!r}")
            continue
        classes_by_id[cid] = vc
        if min(float(vc.get("width_m", 0.0)), float(vc.get("v_max_mps", 0.0)), float(vc.get("a_max_mps2", 0.0))) <= 0:
            errors.append(f"G2 {cid}: non-positive width or kinematic limits")

    if not nodes_by_id or not classes_by_id:
        errors.append("G2: at least one node and vehicle class required")

    by_class_adj: dict[str, dict[str, set[str]]] = {cid: defaultdict(set) for cid in classes_by_id}
    undirected_adj: dict[str, set[str]] = defaultdict(set)
    physical_paths: set[str] = set()
    for e in edges:
        eid = e.get("id") or e.get("edge_id") or "<unnamed>"
        src, dst = e.get("source"), e.get("target")
        if src not in nodes_by_id or dst not in nodes_by_id or src == dst:
            errors.append(f"G2 {eid}: invalid source/target ({src} -> {dst})")
            continue
        ppath = e.get("physical_path_id")
        if ppath:
            physical_paths.add(ppath)
        width_m = float(e.get("width_m", 0.0))
        v_max = float(e.get("v_max_mps", 0.0))
        a_max = float(e.get("a_max_mps2", 0.0))
        s0, s1 = float(e.get("s0_m", 0.0)), float(e.get("s1_m", 0.0))
        if not all(isfinite(v) for v in (width_m, v_max, a_max, s0, s1)) or width_m <= 0 or v_max <= 0 or a_max <= 0 or s1 <= s0:
            errors.append(f"G2 {eid}: invalid width, speed, acceleration, or arc interval")
        turning_r = e.get("turning_radius_m")
        if turning_r is not None and float(turning_r) <= 0:
            errors.append(f"G2 {eid}: turning_radius_m must be positive")
        errors.extend(_centerline_errors(e, (nodes_by_id[src].get("xy_m"), nodes_by_id[dst].get("xy_m")), obstacles))
        comp = list(e.get("compatible_classes", ()))
        if not comp:
            errors.append(f"G2 {eid}: compatible_classes must be non-empty")
        for cid in comp:
            vc = classes_by_id.get(cid)
            if vc is None:
                errors.append(f"G2 {eid}: unknown compatible class {cid!r}")
                continue
            min_w = float(vc["width_m"]) + 2.0 * clearance
            if width_m + _EPS < min_w:
                errors.append(f"G2 {eid}: width {width_m:.2f}m < swept requirement {min_w:.2f}m for {cid}")
            if turning_r is not None and float(turning_r) + _EPS < float(vc.get("min_turning_radius_m", 0.0)):
                errors.append(f"G2 {eid}: turning radius < min_turning_radius_m for {cid}")
            by_class_adj[cid][src].add(dst)
        undirected_adj[src].add(dst)
        undirected_adj[dst].add(src)

    if nodes_by_id and _reachable(undirected_adj, next(iter(nodes_by_id))) != set(nodes_by_id):
        errors.append("G2: navigation graph has disconnected components")

    for rr in g2.get("required_routes", ()):
        cid = rr["vehicle_class_id"]
        src, dst = rr["source"], rr["target"]
        if src not in nodes_by_id or dst not in nodes_by_id or cid not in classes_by_id:
            errors.append(f"G2 required_route {src}->{dst} ({cid}): unknown endpoint or class")
        elif dst not in _reachable(by_class_adj[cid], src):
            errors.append(f"G2 required_route {src}->{dst} unreachable for {cid}")

    # Station/dock set & IJCAI-23 well-formedness check
    dock_nodes = [
        nid for nid in sorted(nodes_by_id)
        if nid.startswith("dock_") or (nid.startswith("D_") and not nid.endswith("_PARK") and nid != "D_PARK")
    ]
    if not dock_nodes:
        dock_nodes = sorted(
            str(s["id"]) for s in g4.get("stations", ()) if str(s.get("id")) in nodes_by_id
        )
    per_class_feasibility: dict[str, Any] = {}
    for cid, adj in by_class_adj.items():
        if len(dock_nodes) >= 2:
            anchor = dock_nodes[0]
            reached = _reachable(adj, anchor)
            missing_docks = [d for d in dock_nodes if d not in reached]
            feasible = not missing_docks
            if not feasible:
                warnings.append(
                    f"G2 {cid}: narrow-aisle clearance excludes full dock cycle (missing {len(missing_docks)}/{len(dock_nodes)} docks from {anchor})"
                )
            per_class_feasibility[cid] = {
                "feasible_all_docks": feasible,
                "reachable_docks": len(dock_nodes) - len(missing_docks),
                "total_docks": len(dock_nodes),
                "missing_docks": missing_docks,
            }
        else:
            per_class_feasibility[cid] = {"feasible_all_docks": True, "reachable_docks": 0, "total_docks": 0, "missing_docks": []}

    # IJCAI-23 well-formedness: endpoints/docks should not be required intermediate transit nodes between distinct docks
    well_formed = True
    well_formed_violations: list[str] = []
    if len(dock_nodes) >= 2:
        dock_set = set(dock_nodes)
        non_dock_adj: dict[str, set[str]] = defaultdict(set)
        for src, targets in undirected_adj.items():
            for dst in targets:
                if src not in dock_set and dst not in dock_set:
                    non_dock_adj[src].add(dst)
        # Every dock pair (u, v) should connect through interior non-dock transit nodes
        sample_u = dock_nodes[0]
        interior_reached = set()
        for nb in undirected_adj.get(sample_u, ()):
            if nb not in dock_set:
                interior_reached |= _reachable(non_dock_adj, nb)
        for v in dock_nodes[1:]:
            if not any(nb in interior_reached for nb in undirected_adj.get(v, ()) if nb not in dock_set):
                well_formed = False
                well_formed_violations.append(f"{sample_u}<->{v}")
    if not well_formed:
        warnings.append(f"G2 well-formedness: {len(well_formed_violations)} dock pairs share transit through docks")

    # ---- G3: Traffic semantics ----
    follow_groups = list(g3.get("headway_following", ()))
    lock_groups = list(g3.get("exclusive_lock", ()))
    all_groups = list(g3.get("resources", ())) or [*follow_groups, *lock_groups]
    res_ids: set[str] = set()
    covered_paths: set[str] = set()
    for res in all_groups:
        rid = res.get("id")
        if not rid or rid in res_ids:
            errors.append(f"G3: duplicate or missing resource id {rid!r}")
            continue
        res_ids.add(rid)
        mode = res.get("lock_mode")
        headway_s = float(res.get("headway_s", 0.0))
        if mode == "headway_following" and headway_s <= 0:
            errors.append(f"G3 {rid}: headway_following requires positive headway_s")
        elif mode == "exclusive_lock" and headway_s < 0:
            errors.append(f"G3 {rid}: exclusive_lock cannot have negative headway_s")
        pp = res.get("physical_path_ids", ())
        if not pp:
            errors.append(f"G3 {rid}: empty physical_path_ids")
        for pid in pp:
            covered_paths.add(pid)
    uncovered = sorted(physical_paths - covered_paths)
    if uncovered:
        errors.append(f"G3: {len(uncovered)} physical_path_ids lack traffic resource mapping")
    for a, b in g3.get("conflict_pairs", ()):
        if a == b or a not in res_ids or b not in res_ids:
            errors.append(f"G3: invalid conflict_pair ({a!r}, {b!r})")

    # ---- G4: Process DAG ----
    ops = {op["id"]: op for op in g4.get("operations", ()) if "id" in op}
    out_dag: dict[str, set[str]] = defaultdict(set)
    indeg = dict.fromkeys(ops, 0)
    for a, b in g4.get("precedence", ()):
        if a not in ops or b not in ops:
            errors.append(f"G4: unknown operation in precedence ({a!r} -> {b!r})")
            continue
        if b not in out_dag[a]:
            out_dag[a].add(b)
            indeg[b] += 1
    earliest = {oid: float(op.get("duration_s", 0.0)) for oid, op in ops.items()}
    q = deque(oid for oid, d in indeg.items() if d == 0)
    visited = 0
    while q:
        u = q.popleft()
        visited += 1
        for v in out_dag[u]:
            earliest[v] = max(earliest[v], earliest[u] + float(ops[v].get("duration_s", 0.0)))
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)
    cp_lb = max(earliest.values(), default=0.0)
    if visited != len(ops) or not isfinite(cp_lb):
        errors.append("G4: precedence graph contains a cycle or non-finite duration")
        cp_lb = None

    # ---- G5 & G6: Material & Handoff sanity ----
    if not g5.get("bom") and not g5.get("items"):
        errors.append("G5: material BOM/items are empty")
    if not g6.get("equipment_ids") and not g6.get("points"):
        errors.append("G6: handoff equipment/points are empty")

    # ---- Parking berth audit ----
    parking_pts = _find_bay_points(g1, nodes_by_id)["authored"]
    dup_coords = len(parking_pts) - len({p["xy"] for p in parking_pts})
    if dup_coords > 0:
        errors.append(f"G1/G2 parking: {dup_coords} duplicate parking berth coordinates")
    req_fleet = int(fleet_size) if fleet_size is not None else len(parking_pts)
    overflow = max(0, req_fleet - len(parking_pts))
    if fleet_size is not None and overflow > 0:
        warnings.append(
            f"Parking capacity: requested {req_fleet} AGVs exceeds {len(parking_pts)} authored parking berths (+{overflow} overflow apron berths needed)"
        )

    summary = {
        "node_count": len(nodes_by_id),
        "edge_count": len(edges),
        "bay_count": len(bays),
        "obstacle_count": len(obstacles),
        "clearance_each_side_m": clearance,
        "headway_corridor_count": len(follow_groups),
        "exclusive_lock_count": len(lock_groups),
        "conflict_pair_count": len(g3.get("conflict_pairs", ())),
        "per_class_feasibility": per_class_feasibility,
        "parking_audit": {
            "authored_berths": len(parking_pts),
            "requested_fleet": req_fleet,
            "adequate": overflow == 0,
            "overflow_vehicles": overflow,
            "duplicate_coordinates": dup_coords,
        },
        "well_formed": well_formed,
        "well_formed_violations": tuple(well_formed_violations),
        "critical_path_lower_bound_s": cp_lb,
    }
    return SixGraphAuditReport(
        scenario_id=scenario_id,
        valid=not errors,
        asset_origin=asset_origin,
        asset_sha256=asset_sha256,
        errors=tuple(errors),
        warnings=tuple(warnings),
        summary=summary,
    )


def validate_scenario(spec: ScenarioSpec, *, fleet_size: int | None = None) -> SixGraphAuditReport:
    """Validate either a formal six-graph ScenarioSpec bundle or a legacy authored topology."""
    if spec.runtime_bundle and {"G1", "G2", "G3", "G4", "G5", "G6"} <= set(spec.runtime_bundle.keys()):
        audit = validate_runtime_bundle(
            spec.runtime_bundle,
            scenario_id=spec.scenario_id,
            fleet_size=fleet_size,
            asset_origin=spec.asset_origin,
            asset_sha256=spec.asset_sha256,
        )
        if not audit.valid:
            return audit
        g2 = spec.runtime_bundle["G2"]
        formal_xy = {node["id"]: node["xy_m"] for node in g2.get("nodes", ())}
        errors = _dimension_errors(dict(nodes=spec.nodes, edges=spec.edges, bays=spec.bays,
                                        areas=spec.areas, bounds_m=spec.bounds_m), 'projection')
        if {node['id'] for node in spec.nodes} != set(formal_xy):
            errors.append('G2 runtime nodes differ from formal nodes')
        errors.extend(f'G1 parking: overlapping projected parking bays {a} and {b}'
                      for a, b in _parking_overlaps(spec.bays))
        for node in spec.nodes:
            nid = node["id"]
            xy = (node.get("x"), node.get("y"))
            # The runtime reads the projected x/y directly.
            if nid in formal_xy and (not _finite_point(xy) or tuple(formal_xy[nid]) != xy):
                errors.append(f"G2 {nid}: runtime coordinates differ from formal xy_m")

        formal_edges = {(e.get("id") or e.get("edge_id"), e["source"], e["target"]): e for e in g2.get("edges", ())}
        formal_counts = Counter((e.get('id') or e.get('edge_id'), e['source'], e['target'])
                                for e in g2.get('edges', ()))
        projected_counts = Counter((e.get('id') or e.get('edge_id'), e['source'], e['target'])
                                   for e in spec.edges)
        if formal_counts != projected_counts:
            errors.append('G2 runtime edges differ from formal edges')
        obstacles = spec.runtime_bundle["G1"].get("obstacles", ())
        for edge in spec.edges:
            src, dst = edge["source"], edge["target"]
            formal = formal_edges.get((edge.get("id") or edge.get("edge_id"), src, dst), {})
            eid = edge.get('id') or edge.get('edge_id')
            if formal:
                try:
                    certified = (float(formal['length_m']) if 'length_m' in formal
                                 else float(formal['s1_m']) - float(formal['s0_m']))
                    projected = (float(edge['length_m']) if 'length_m' in edge
                                 else float(edge['s1_m']) - float(edge['s0_m']))
                    if not (isfinite(projected) and projected > 0 and
                            isclose(projected, certified, rel_tol=1e-9, abs_tol=1e-8)):
                        errors.append(f'G2 {eid}: runtime length_m differs from certified formal length')
                except (KeyError, TypeError, ValueError, OverflowError):
                    errors.append(f'G2 {eid}: invalid runtime or formal edge length')
            if src in formal_xy and dst in formal_xy and any(
                field in edge and (field not in formal or edge[field] != formal[field]) for field in _CENTERLINE_FIELDS
            ):
                errors.extend(_centerline_errors(edge, (formal_xy[src], formal_xy[dst]), obstacles,
                                                 check_runtime_segment=False))
        summary = dict(audit.summary)
        if not errors:
            try:
                summary['geometry_sha256'] = geometry_digest(spec)
            except (ValueError, OverflowError):
                # Invalid projected bay bounds are diagnosed by the parking gate.
                pass
        return replace(audit, valid=not errors, errors=tuple(errors), summary=summary)

    errors: list[str] = []
    warnings: list[str] = ["Scenario lacks a formal G1-G6 runtime_bundle; running topological graph check only"]
    nodes_by_id = {n["id"]: n for n in spec.nodes}
    if not nodes_by_id:
        errors.append("Topology has zero nodes")
    for e in spec.edges:
        if e["source"] not in nodes_by_id or e["target"] not in nodes_by_id:
            errors.append(f"Edge {e.get('id')} references missing node")
    summary = {
        "node_count": spec.node_count,
        "edge_count": len(spec.edges),
        "bay_count": len(spec.bays),
        "obstacle_count": len(spec.areas),
        "clearance_each_side_m": None,
        "headway_corridor_count": 0,
        "exclusive_lock_count": 0,
        "conflict_pair_count": 0,
        "per_class_feasibility": {},
        "parking_audit": {
            "authored_berths": sum("park" in str(n["id"]).lower() or "charg" in str(n["id"]).lower() for n in spec.nodes),
            "requested_fleet": fleet_size,
            "adequate": True,
            "overflow_vehicles": 0,
            "duplicate_coordinates": 0,
        },
        "well_formed": True,
        "well_formed_violations": (),
        "critical_path_lower_bound_s": None,
    }
    return SixGraphAuditReport(
        scenario_id=spec.scenario_id,
        valid=not errors,
        asset_origin=spec.asset_origin,
        asset_sha256=spec.asset_sha256,
        errors=tuple(errors),
        warnings=tuple(warnings),
        summary=summary,
    )
