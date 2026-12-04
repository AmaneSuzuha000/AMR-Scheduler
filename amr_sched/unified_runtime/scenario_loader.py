"""Discover unified runtime scenarios and summarize their layout assets."""

from collections.abc import Mapping
from dataclasses import dataclass, field
import json
from math import cos, sin, tau
from pathlib import Path
from typing import Any

from .models import DataSourceMode, freeze, plain

_ROOT = Path(__file__).resolve().parents[2]
_WORKSHOP_SCENE = Path("scenes/rail_freight_workshop_v1.json")
_WHEELSET_LAYOUT = Path("tools/wheelset_scene/workshop_v2_layout.py")
_RF_MARS_TOPOLOGIES = Path("amr_sched/rf_mars/topologies.py")
_RAILWAY_EXPORTS = Path("out/plan_b_benchmark_engineering/b7_unified_export/exports")
_RAILWAY_DIRS = {"railway01": "railway01", "railway02": "railway02", "railway03_slp": "railway03"}
_SHIFT_PRESETS = ("8h", "16h", "20h", "24h")

_Record = Mapping[str, Any]


@dataclass(frozen=True, slots=True, kw_only=True)
class ScenarioSpec:
    """Describe a discoverable asset and its available layout metadata.

    Bounds give the width and height in metres. Nodes use metre coordinates
    ``x`` and ``y``, and edges use node IDs as ``source`` and ``target``.
    Lines summarize source-defined rail lines, service rows, or material routes.
    Shift presets name the supported durations and data sources name the runtime
    input modes. Source paths are relative to the repository. Metadata-only
    entries use zero bounds and an empty graph.
    """

    scenario_id: str
    asset_id: str | None = None
    bounds_m: tuple[float, float] = (0.0, 0.0)
    node_count: int = field(init=False)
    lines: tuple[_Record, ...] = ()
    stations: tuple[_Record, ...] = ()
    bays: tuple[_Record, ...] = ()
    shift_presets: tuple[str, ...] = _SHIFT_PRESETS
    data_sources: tuple[DataSourceMode, ...] = tuple(DataSourceMode)
    nodes: tuple[_Record, ...] = ()
    edges: tuple[_Record, ...] = ()
    areas: tuple[_Record, ...] = ()
    source_paths: tuple[str, ...] = ()
    metadata_only: bool = False
    runtime_bundle: _Record = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        """Snapshot layout records and derive the default asset ID and node count."""
        if self.asset_id is None:
            object.__setattr__(self, "asset_id", self.scenario_id)
        for name in ("lines", "stations", "bays", "shift_presets", "nodes", "edges", "source_paths",
                     "areas", "runtime_bundle"):
            object.__setattr__(self, name, freeze(getattr(self, name)))
        object.__setattr__(self, "node_count", len(self.nodes))

    @property
    def lanes(self) -> tuple[_Record, ...]:
        """Return the same graph connections exposed as edges."""
        return self.edges

    def to_dict(self) -> dict[str, Any]:
        """Return detached JSON-compatible scenario metadata."""
        return plain(self)


def _read_json(path: Path) -> dict[str, Any]:
    """Read an asset relative to the repository root."""
    return json.loads((_ROOT / path).read_text(encoding="utf-8-sig"))


def _scene_spec(
    scenario_id: str, scene: _Record, lines: tuple[_Record, ...], source: Path, *, areas=(),
) -> ScenarioSpec:
    """Project a workshop scene with typed nodes and physical lanes."""
    return ScenarioSpec(
        scenario_id=scenario_id,
        bounds_m=tuple(scene["bounds_m"]),
        lines=lines,
        stations=tuple(node for node in scene["nodes"] if node["type"] == "station"),
        bays=tuple(node for node in scene["nodes"] if node["type"] == "service_dock"),
        nodes=tuple(scene["nodes"]),
        edges=tuple({
            "id": lane["id"], "source": lane["from"], "target": lane["to"],
            "two_way": lane["direction"] == "two_way", "centerline": lane["centerline"],
        } for lane in scene["lanes"]),
        areas=areas,
        source_paths=(source.as_posix(),),
    )


def _workshop(scenario_id: str) -> ScenarioSpec:
    """Read the original rail freight workshop scene."""
    scene = _read_json(_WORKSHOP_SCENE)
    return _scene_spec(scenario_id, scene, tuple(scene["materials"]), _WORKSHOP_SCENE, areas=scene["zones"])


def _wheelset(scenario_id: str) -> ScenarioSpec:
    """Read the wheelset scene through its in-memory layout builders."""
    from tools.wheelset_scene.workshop_v2_layout import build_improved_scene, build_v2_nav_graph, static_collision_aabbs

    scene = build_improved_scene()
    areas = tuple(dict(id=key, kind='obstacle', polygon=((x0, y0), (x1, y0), (x1, y1), (x0, y1)))
                  for key, _, (x0, y0, _, x1, y1, _) in static_collision_aabbs(scene))
    return _scene_spec(
        scenario_id, build_v2_nav_graph(scene), tuple(scene["rail_lines"]), _WHEELSET_LAYOUT, areas=areas,
    )


def _rf_mars(scenario_id: str) -> ScenarioSpec:
    """Summarize the RF-MARS topology, including its facility and bay assignments."""
    from amr_sched.rf_mars.topologies import build_topology

    topology = build_topology(scenario_id)
    nodes = tuple(plain(node) for node in topology.nodes.values())
    xs, ys = zip(*((node["x"], node["y"]) for node in nodes))
    stations = tuple({"id": stage, "bay_ids": bays} for stage, bays in topology.facilities.items())
    service_rows = {}
    for bay_ids in topology.facilities.values():
        for bay_id in bay_ids:
            row = topology.nodes[bay_id].y if scenario_id == "Workshop-F" else 0
            service_rows.setdefault(row, []).append(bay_id)
    sources = (_RF_MARS_TOPOLOGIES.as_posix(),)
    if topology.source_sha256 is not None:
        sources += (_WORKSHOP_SCENE.as_posix(),)
    return ScenarioSpec(
        scenario_id=scenario_id,
        bounds_m=(max(xs) - min(xs), max(ys) - min(ys)),
        lines=tuple({"id": f"line_{index}", "bay_ids": service_rows[row]}
                    for index, row in enumerate(sorted(service_rows), start=1)),
        stations=stations,
        bays=tuple(node for node in nodes if node["kind"] == "service_dock"),
        nodes=nodes,
        edges=tuple({**plain(arc), "id": f"{arc.source}__{arc.target}", "two_way": False}
                    for arc in topology.arcs),
        source_paths=sources,
    )


def _benchmark(scenario_id: str) -> ScenarioSpec:
    """Build a deterministic ring, orthogonal grid, or hub-and-spoke layout."""
    if scenario_id == "grid":
        side, spacing = 3, 10.0
        points = [(x * spacing, y * spacing) for y in range(side) for x in range(side)]
        links = [(i, i + 1) for i in range(len(points)) if i % side < side - 1]
        links += [(i, i + side) for i in range(len(points) - side)]
        extent = (side - 1) * spacing
    else:
        rim_size, radius = 8, 20.0
        angles = [tau * i / rim_size for i in range(rim_size)]
        points = [(round(radius * (1 + cos(a)), 6), round(radius * (1 + sin(a)), 6)) for a in angles]
        extent = 2 * radius
        if scenario_id == "ring":
            links = [(i, (i + 1) % rim_size) for i in range(rim_size)]
        else:
            points.append((radius, radius))
            links = [(rim_size, i) for i in range(rim_size)]
    return ScenarioSpec(
        scenario_id=scenario_id,
        bounds_m=(extent, extent),
        nodes=tuple({"id": f"n{i}", "x": x, "y": y} for i, (x, y) in enumerate(points)),
        edges=tuple({"id": f"n{u}__n{v}", "source": f"n{u}", "target": f"n{v}", "two_way": True}
                    for u, v in links),
    )


_RAILWAY_BOUNDS = {"railway01": (140, 90), "railway02": (258, 72), "railway03_slp": (180, 110)}
_RAILWAY03_DOCKS = ("dock_mainline", "dock_bogie_sub_line", "dock_wheelset_sub_line",
                    "dock_coupler_sub_line", "dock_brake_valve_sub_line", "dock_asrs_warehouse")


def _railway_fallback(scenario_id: str) -> ScenarioSpec:
    """Build a labelled parametric spine with dedicated service and parking spurs."""
    width, height = _RAILWAY_BOUNDS[scenario_id]
    docks = _RAILWAY03_DOCKS
    nodes = tuple({"id": name, "x": (i + 1) * width / 7, "y": y}
                  for names, y in ((tuple(f"junction-{i}" for i in range(6)), height / 2),
                                   (docks, height * 0.8)) for i, name in enumerate(names))
    links = [(f"junction-{i}", f"junction-{i + 1}") for i in range(5)]
    links.extend((f"junction-{i}", dock) for i, dock in enumerate(docks))
    return ScenarioSpec(
        scenario_id=scenario_id, bounds_m=(width, height), nodes=nodes,
        edges=tuple({"id": f"{u}__{v}", "source": u, "target": v, "two_way": True}
                    for u, v in links),
        stations=tuple({"id": dock} for dock in docks),
        lines=tuple({"id": line, "source": docks[0], "target": dock}
                    for line, dock in zip(("bogie", "wheelset", "coupler", "brake_valve"), docks[1:5])),
    )


def _railway(scenario_id: str) -> ScenarioSpec:
    """Read available railway exports or build a named parametric layout."""
    directory = _RAILWAY_EXPORTS / _RAILWAY_DIRS[scenario_id]
    exports = {}
    for name in ("rf_mars_runtime_bundle.json", "web_console_map.json"):
        path = directory / name
        try:
            exports[path] = _read_json(path)
        except FileNotFoundError:
            continue
    if not exports:
        # A source checkout needs no generated exports. An explicitly isolated
        # asset catalog without even the source scene can advertise IDs only.
        if not (_ROOT / _WORKSHOP_SCENE).is_file():
            return ScenarioSpec(scenario_id=scenario_id, metadata_only=True)
        return _railway_fallback(scenario_id)

    bundle = exports.get(directory / "rf_mars_runtime_bundle.json", {})
    console_map = exports.get(directory / "web_console_map.json", {})
    geometry, graph, process = (bundle.get(group, {}) for group in ("G1", "G2", "G4"))
    bounds = console_map.get("bounds") or geometry["bounds"]
    graph_nodes = graph.get("nodes", console_map.get("nodes", ()))
    graph_edges = graph.get("edges", console_map.get("lanes", ()))
    routes = bundle.get("material_routes", console_map.get("material_routes", ()))
    exclusions = {area['id'] for area in console_map.get('exclusion_zones', ())}
    areas = []
    for area in geometry.get('obstacles', console_map.get('exclusion_zones', ())):
        box = area['bounds']
        x0, x1, y0, y1 = (box[key] for key in ('x_min_m', 'x_max_m', 'y_min_m', 'y_max_m'))
        kind = 'exclusion' if area['id'] in exclusions or area['id'].endswith('_exclusion') else 'obstacle'
        areas.append(dict(id=area['id'], kind=kind, polygon=((x0, y0), (x1, y0), (x1, y1), (x0, y1))))
    return ScenarioSpec(
        scenario_id=scenario_id,
        areas=tuple(areas),
        bounds_m=(bounds["x_max_m"] - bounds["x_min_m"], bounds["y_max_m"] - bounds["y_min_m"]),
        lines=tuple({"id": f"route_{index}", **route} for index, route in enumerate(routes, start=1)),
        stations=tuple(process.get("stations", console_map.get("docks", ()))),
        bays=tuple(geometry.get("bays", ())),
        nodes=tuple({**node, "x": node["xy_m"][0], "y": node["xy_m"][1]} for node in graph_nodes),
        edges=tuple({**edge, "id": edge.get("id", edge.get("edge_id")), "two_way": False}
                    for edge in graph_edges),
        source_paths=tuple(path.as_posix() for path in exports),
        runtime_bundle=bundle,
    )


_LOADERS = {
    "workshop": _workshop,
    "MAP01_v2": _rf_mars,
    "Workshop-F": _rf_mars,
    "wheelset_workshop_v2": _wheelset,
    "MAP-02 v2": _wheelset,
    "ring": _benchmark,
    "grid": _benchmark,
    "hub": _benchmark,
    **dict.fromkeys(_RAILWAY_DIRS, _railway),
}


def list_scenarios() -> list[str]:
    """Return all scenario IDs in sorted order without reading layout assets."""
    return sorted(_LOADERS)


def load_scenario(scenario_id: str) -> ScenarioSpec:
    """Load the exact scenario ID, raising KeyError for an unregistered ID."""
    try:
        loader = _LOADERS[scenario_id]
    except KeyError:
        raise KeyError(f"Unknown scenario: {scenario_id}") from None
    return loader(scenario_id)
