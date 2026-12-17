"""Discover unified runtime scenarios and summarize their layout assets."""

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from functools import lru_cache
from hashlib import sha256
import json
from math import cos, sin, tau
from pathlib import Path
from typing import Any

from .models import DataSourceMode, freeze, plain

_ROOT = Path(__file__).resolve().parents[2]
_WORKSHOP_SCENE = Path("scenes/rail_freight_workshop_v1.json")
_WORKSHOP_100V2_SCENE = Path("scenes/rail_freight_workshop_v2_100agv.json")
_WHEELSET_LAYOUT = Path("tools/wheelset_scene/workshop_v2_layout.py")
_RF_MARS_TOPOLOGIES = Path("amr_sched/rf_mars/topologies.py")
_BENCHMARK_EXPORTS = Path("scenes/benchmarks/v1")
_BENCHMARK_MANIFEST = _BENCHMARK_EXPORTS / "manifest.sha256"
_RAILWAY_EXPORTS = Path("out/plan_b_benchmark_engineering/b7_unified_export/exports")
_RAILWAY_DIRS = {"railway01": "railway01", "railway02": "railway02", "railway03_slp": "railway03"}
_SHIFT_PRESETS = ("8h", "16h", "20h", "24h")
PRIMARY_SCENARIOS = ('railway03_slp', 'Workshop-F', 'MAP01_v2', 'wheelset_workshop_v2')
DIAGNOSTIC_SCENARIOS = ('railway01', 'railway02')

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
    asset_origin: str = "AUTHORED_SOURCE"
    asset_sha256: str | None = None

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


def _lf_sha256(path: Path) -> str:
    """Compute SHA-256 over LF-normalized file bytes."""
    return sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _read_manifest(base: Path) -> dict[str, str]:
    """Parse relative posix paths and expected LF SHA-256 digests from a manifest."""
    manifest_path = base / "manifest.sha256"
    if not manifest_path.is_file():
        return {}
    digests: dict[str, str] = {}
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        expected, rel = line.split(None, 1)
        digests[rel.strip()] = expected
    return digests


def _read_json(path: Path) -> dict[str, Any]:
    """Read an asset relative to the repository root."""
    return json.loads((_ROOT / path).read_text(encoding="utf-8-sig"))


def _scene_spec(
    scenario_id: str, scene: _Record, lines: tuple[_Record, ...], source: Path, *, areas=(),
    asset_origin: str = "AUTHORED_SOURCE", asset_sha256: str | None = None,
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
        asset_origin=asset_origin,
        asset_sha256=asset_sha256,
    )


def _workshop(scenario_id: str) -> ScenarioSpec:
    """Read the original rail freight workshop scene."""
    scene = _read_json(_WORKSHOP_SCENE)
    return _scene_spec(
        scenario_id, scene, tuple(scene["materials"]), _WORKSHOP_SCENE,
        areas=scene["zones"], asset_origin="AUTHORED_SOURCE", asset_sha256=_lf_sha256(_ROOT / _WORKSHOP_SCENE),
    )


def _workshop_100v2(scenario_id: str) -> ScenarioSpec:
    """Load the authored 100-AGV workshop and project its formal MV5 bundle."""
    from .mv5_bundle_builder import build_mv5_bundle

    scene = _read_json(_WORKSHOP_100V2_SCENE)
    obstacles = tuple(scene["obstacles"])
    areas = tuple(
        dict(id=row["id"], kind=row["kind"], polygon=(
            (row["bounds"]["x_min_m"], row["bounds"]["y_min_m"]),
            (row["bounds"]["x_max_m"], row["bounds"]["y_min_m"]),
            (row["bounds"]["x_max_m"], row["bounds"]["y_max_m"]),
            (row["bounds"]["x_min_m"], row["bounds"]["y_max_m"]),
        ))
        for row in obstacles
    )
    spec = ScenarioSpec(
        scenario_id=scenario_id,
        bounds_m=tuple(scene["bounds_m"]),
        nodes=tuple(scene["nodes"]),
        edges=tuple(scene["edges"]),
        areas=areas,
        source_paths=(_WORKSHOP_100V2_SCENE.as_posix(),),
        asset_origin=scene["metadata"]["asset_origin"],
        asset_sha256=_lf_sha256(_ROOT / _WORKSHOP_100V2_SCENE),
    )
    bundle = build_mv5_bundle(spec, stage_docks=scene["stage_docks"], obstacles=obstacles)
    bundle["provenance"]["evidence_tier"] = scene["metadata"]["evidence_tier"]
    return replace(
        spec,
        nodes=tuple(bundle["G2"]["nodes"]),
        edges=tuple(bundle["G2"]["edges"]),
        stations=tuple(bundle["G4"]["stations"]),
        bays=tuple(bundle["G1"]["bays"]),
        runtime_bundle=bundle,
    )


@lru_cache(maxsize=4)
def _wheelset_cached(scenario_id: str, layout_sha: str) -> ScenarioSpec:
    """Build and cache the deterministic MV5 wheelset_workshop_v2 ScenarioSpec."""
    from tools.wheelset_scene.workshop_v2_layout import build_improved_scene, build_v2_nav_graph, static_collision_aabbs

    from .mv5_bundle_builder import build_mv5_bundle

    scene = build_improved_scene()
    collision_boxes = static_collision_aabbs(scene)
    areas = tuple(dict(id=key, kind='obstacle', polygon=((x0, y0), (x1, y0), (x1, y1), (x0, y1)))
                  for key, _, (x0, y0, _, x1, y1, _) in collision_boxes)
    nav = build_v2_nav_graph(scene)
    spec = _scene_spec(
        scenario_id, nav, tuple(scene["rail_lines"]), _WHEELSET_LAYOUT, areas=areas,
        asset_origin="AUTHORED_SOURCE", asset_sha256=layout_sha,
    )
    edges = []
    for lane in nav['lanes']:
        edge = {**lane, 'source': lane['from'], 'target': lane['to'], 'two_way': False,
                'physical_path_id': lane['physical_channel']}
        edges.extend((edge, {**edge, 'id': f"{edge['id']}__reverse", 'source': lane['to'],
                             'target': lane['from'], 'centerline': list(reversed(lane['centerline']))}))
    spec = replace(spec, edges=tuple(edges))
    obstacles = [dict(id=f"obstacle_{index:04d}_{key}", kind=kind,
                      bounds=dict(x_min_m=x0, y_min_m=y0, x_max_m=x1, y_max_m=y1))
                 for index, (key, kind, (x0, y0, _, x1, y1, _)) in enumerate(collision_boxes)]
    bundle = build_mv5_bundle(spec, stage_docks=nav['stage_docks'], obstacles=obstacles)
    bundle['stage_port_pairs'] = dict(nav['stage_port_pairs'])
    if nav.get('stage_pipeline_specs'):
        bundle['G4']['stage_pipeline_specs'] = dict(nav['stage_pipeline_specs'])
    return replace(spec, nodes=tuple(bundle['G2']['nodes']), edges=tuple(bundle['G2']['edges']),
                   bays=tuple(bundle['G1']['bays']), runtime_bundle=bundle)


def _wheelset(scenario_id: str) -> ScenarioSpec:
    """Read the wheelset scene through its in-memory layout builders."""
    return _wheelset_cached(scenario_id, _lf_sha256(_ROOT / _WHEELSET_LAYOUT))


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
    spec = ScenarioSpec(
        scenario_id=scenario_id,
        bounds_m=(max(xs) - min(xs), max(ys) - min(ys)),
        lines=tuple({"id": f"line_{index}", "bay_ids": service_rows[row]}
                    for index, row in enumerate(sorted(service_rows), start=1)),
        stations=stations,
        areas=tuple(plain(zone) for zone in topology.zones if zone.polygon),
        bays=tuple(node for node in nodes if node["kind"] == "service_dock"),
        nodes=nodes,
        edges=tuple({**plain(arc), "id": f"{arc.source}__{arc.target}", "two_way": False}
                    for arc in topology.arcs),
        source_paths=sources,
        asset_origin="AUTHORED_SOURCE",
        asset_sha256=topology.source_sha256,
    )

    if scenario_id not in {'Workshop-F', 'MAP01_v2'}:
        return spec
    from .mv5_bundle_builder import build_mv5_bundle

    stage_docks = {stage: tuple(bays) for stage, bays in topology.facilities.items()}
    stage_docks['asrs'] = 'D_STORE' if scenario_id == 'MAP01_v2' else topology.facilities['disassembly'][0]
    bundle = build_mv5_bundle(spec, stage_docks=stage_docks)
    bounds = bundle['G1']['bounds']
    return replace(spec, nodes=tuple(bundle['G2']['nodes']), edges=tuple(bundle['G2']['edges']),
                   bays=tuple(bundle['G1']['bays']), runtime_bundle=bundle,
                   bounds_m=(bounds['x_max_m'] - bounds['x_min_m'], bounds['y_max_m'] - bounds['y_min_m']))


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
        asset_origin="SYNTHETIC_BENCHMARK",
        asset_sha256=None,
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
        asset_origin="SYNTHETIC_FALLBACK",
        asset_sha256=None,
    )


def _railway(
    scenario_id: str, *, strict_assets: bool = True, allow_synthetic_fallback: bool = False,
) -> ScenarioSpec:
    """Read formal railway exports or fail unless synthetic fallback is explicitly allowed."""
    subdir = _RAILWAY_DIRS[scenario_id]
    exports = {}
    asset_sha = None
    manifest = _read_manifest(_ROOT / _BENCHMARK_EXPORTS)
    for base_dir in (_BENCHMARK_EXPORTS, _RAILWAY_EXPORTS):
        directory = base_dir / subdir
        found = {}
        for name in ("rf_mars_runtime_bundle.json", "web_console_map.json"):
            path = directory / name
            full_path = _ROOT / path
            if not full_path.is_file():
                continue
            if base_dir == _BENCHMARK_EXPORTS and manifest:
                rel = f"{subdir}/{name}"
                expected = manifest.get(rel)
                actual = _lf_sha256(full_path)
                if strict_assets and (expected is None or actual != expected):
                    raise ValueError(f"Formal benchmark asset SHA-256 mismatch for {scenario_id} ({rel})")
                if name == "rf_mars_runtime_bundle.json":
                    asset_sha = actual
            found[path] = _read_json(path)
        if found:
            exports = found
            if asset_sha is None:
                bundle_path = _ROOT / directory / "rf_mars_runtime_bundle.json"
                if bundle_path.is_file():
                    asset_sha = _lf_sha256(bundle_path)
            break
    if not exports:
        if allow_synthetic_fallback:
            return _railway_fallback(scenario_id)
        if not strict_assets and not (_ROOT / _WORKSHOP_SCENE).is_file():
            return ScenarioSpec(scenario_id=scenario_id, metadata_only=True, asset_origin="METADATA_ONLY")
        raise FileNotFoundError(
            f"Formal B7 railway benchmark asset missing for {scenario_id!r}; "
            "pass allow_synthetic_fallback=True only for explicit synthetic fallback"
        )

    bundle = next((v for p, v in exports.items() if p.name == "rf_mars_runtime_bundle.json"), {})
    console_map = next((v for p, v in exports.items() if p.name == "web_console_map.json"), {})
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
        asset_origin="FORMAL_B7_PACK",
        asset_sha256=asset_sha,
    )


_LOADERS = {
    "workshop": _workshop,
    **dict.fromkeys(("MAP01_v1", "MAP01_v1_staging", "MAP01_v2",
                     *(f"Workshop-{letter}" for letter in "ABCDEF")), _rf_mars),
    "Workshop-F-100v2": _workshop_100v2,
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


def load_scenario(
    scenario_id: str, *, strict_assets: bool = True, allow_synthetic_fallback: bool = False,
) -> ScenarioSpec:
    """Load the exact scenario ID, raising KeyError for an unregistered ID."""
    try:
        loader = _LOADERS[scenario_id]
    except KeyError:
        raise KeyError(f"Unknown scenario: {scenario_id}") from None
    if scenario_id in _RAILWAY_DIRS:
        return loader(scenario_id, strict_assets=strict_assets, allow_synthetic_fallback=allow_synthetic_fallback)
    return loader(scenario_id)



_ACTIVE_CATALOG = {
    "railway03_slp": ("core_factory", "tree_spine"),
    "Workshop-F": ("core_factory", "multi_corridor"),
    "MAP01_v2": ("core_factory", "multi_corridor"),
    "railway01": ("diagnostic_benchmark", "multi_corridor"),
    "railway02": ("diagnostic_benchmark", "linear_narrow"),
    "wheelset_workshop_v2": ("core_factory", "wheelset_line"),
}
_ARCHIVED_CLASSES = {
    "MAP01_v1": "multi_corridor", "MAP01_v1_staging": "multi_corridor",
    "Workshop-A": "linear_narrow", "Workshop-B": "linear_narrow",
    "Workshop-C": "multi_corridor", "Workshop-D": "multi_corridor",
    "Workshop-E": "multi_corridor", "workshop": "multi_corridor",
    "ring": "cyclic_ring", "grid": "synthetic", "hub": "synthetic",
}
_ALIASES = {"MAP-02 v2": "wheelset_workshop_v2"}


def get_scenario_catalog(*, include_legacy: bool = False) -> list[dict]:
    """Return curated v3.0 map metadata (4 core factories + 2 diagnostic benchmarks)."""
    from .layout_codesign import _graph_structure

    portfolio = dict(_ACTIVE_CATALOG)
    if include_legacy:
        portfolio.update({sid: ("historical_workshop", kind) for sid, kind in _ARCHIVED_CLASSES.items()})
        portfolio.update({sid: _ACTIVE_CATALOG[canonical] for sid, canonical in _ALIASES.items()})
    rows = []
    for sid, (tier, topology_class) in portfolio.items():
        canonical = _ALIASES.get(sid, sid)
        spec = load_scenario(canonical)
        rank, bridges, _ = _graph_structure(spec.nodes, spec.edges)
        rows.append(dict(
            scenario_id=sid, canonical_id=canonical, tier=tier, topology_class=topology_class,
            is_primary=sid in PRIMARY_SCENARIOS,
            role="primary" if sid in PRIMARY_SCENARIOS else ("diagnostic" if sid in DIAGNOSTIC_SCENARIOS else "archived"),
            legacy=sid not in _ACTIVE_CATALOG,
            aliases=[alias for alias, target in _ALIASES.items() if target == canonical],
            has_formal_six_graph_bundle=all(f"G{i}" in spec.runtime_bundle for i in range(1, 7)),
            node_count=spec.node_count, edge_count=len(spec.edges), cycle_rank=rank,
            bridge_count=len(bridges),
        ))
    return rows
