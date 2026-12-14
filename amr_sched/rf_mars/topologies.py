"""Read-only MAP-01 adapter and a six-scenario parametric workshop family."""

from math import dist

from .schema import Arc, BlockageModel, Capacity, Node, STAGES, Topology, Zone, read_frozen_map01

_MAP01_FACILITIES = dict(zip(STAGES, ("DISASSEMBLY", "BOGIE", "WHEELSET", "COUPLER", "BRAKE", "ASSEMBLY")))


class _Layout:
    def __init__(self):
        self.nodes = {}
        self.arcs = []

    def node(self, name, x, y, zone="traffic", kind="junction", slots=2, units=None):
        self.nodes[name] = Node(name, x, y, zone, kind, Capacity(slots, slots * 3 if units is None else units))
        return name

    def link(self, u, v, *, lanes=1, two_way=True, name=None, length=None, speed=1.5,
             max_footprint=3):
        a, b = self.nodes[u], self.nodes[v]
        length = max(1, dist((a.x, a.y), (b.x, b.y))) if length is None else length
        resource = "lane:" + (name or f"{u}--{v}")
        if two_way and lanes == 1:
            directions = ((u, v, resource, 1), (v, u, resource, 1))
        elif two_way:
            directions = ((u, v, resource + ":forward", (lanes + 1) // 2),
                          (v, u, resource + ":reverse", lanes // 2))
        else:
            directions = ((u, v, resource, lanes),)
        for source, target, key, slots in directions:
            # Each slot is a separate exclusive lane across the whole segment.
            self.arcs.append(Arc(source, target, key, length, speed,
                                 Capacity(slots, slots * max_footprint), max_footprint))

    def staging(self, anchors, slots, *, units=None):
        buffers = []
        for i, anchor in enumerate(anchors):
            parent = self.nodes[anchor]
            name = self.node(f"staging_{i}", parent.x, parent.y + (-10 if i % 2 == 0 else 10),
                             parent.zone, "staging", slots, units)
            self.link(anchor, name, lanes=2)
            buffers.append(name)
        return tuple(buffers)


def _map01(name, corridor_lanes, parallel_bays, staging_slots, staging_only=False):
    scene, source_hash = read_frozen_map01()
    layout = _Layout()
    zones = tuple(Zone(z["id"], z["name_zh"], z["kind"], tuple(map(tuple, z["polygon"])))
                  for z in scene["zones"])
    for n in scene["nodes"]:
        # Source agv_capacity is a vehicle count. Each legacy berth admits any one class.
        layout.node(n["id"], n["x"], n["y"], n["zone"], n["type"], n["agv_capacity"])
    for lane in scene["lanes"]:
        u, v = lane["from"], lane["to"]
        length = sum(dist(a, b) for a, b in zip(lane["centerline"], lane["centerline"][1:]))
        together = lane["direction"] == "two_way"
        widened = u.startswith("J_") and v.startswith("J_")
        layout.link(u, v, lanes=corridor_lanes if widened else lane["lane_count"], two_way=together,
                    name=lane["physical_channel"], length=length, speed=lane["speed_limit_mps"])
    facilities = {}
    for stage, suffix in _MAP01_FACILITIES.items():
        primary = layout.nodes[f"D_{suffix}"]
        docks = [primary.id]
        for i in range(1, parallel_bays):
            new = layout.node(f"{primary.id}_bay_{i}", primary.x + 4 * i, primary.y,
                              primary.zone, "service_dock", 1)
            layout.link(f"R_{suffix}", new, lanes=2)
            docks.append(new)
        facilities[stage] = tuple(docks)
    staging = ()
    if name == "MAP01_v2" or staging_only:
        staging = layout.staging(("J_S_8", "J_S_45", "J_S_85", "J_S_125", "J_N_45", "J_N_105"),
                                 staging_slots, units=2 * staging_slots)
    return Topology(name, zones, layout.nodes, tuple(layout.arcs), facilities, staging, source_sha256=source_hash)


def _family(name, corridor_lanes, parallel_bays, staging_slots):
    layout = _Layout()
    zones = tuple(Zone(key, label, "traffic" if key == "traffic" else "workstation", ())
                  for key, label in zip(("traffic", *STAGES),
                                        ("交通及暂存", "拆解", "转向架", "轮轴", "钩缓", "制动阀", "组装")))
    rows = {"Workshop-A": 1, "Workshop-B": 1, "Workshop-C": 2,
            "Workshop-D": 3, "Workshop-E": 2, "Workshop-F": 4}[name]
    grid = [[layout.node(f"aisle_{r}_{c}", c * 26, r * 38, slots=1 if name == "Workshop-B" else 3,
                         units=3 if name == "Workshop-B" else 7) for c in range(6)] for r in range(rows)]
    for row in grid:
        for u, v in zip(row, row[1:]):
            layout.link(u, v, lanes=corridor_lanes)
    cross_columns = tuple(range(6)) if name == "Workshop-F" else (0, 2, 5)
    cross_resources = []
    for above, below in zip(grid, grid[1:]):
        for column in cross_columns:
            before = len(layout.arcs)
            layout.link(above[column], below[column], lanes=corridor_lanes)
            cross_resources.extend(arc.resource for arc in layout.arcs[before:])
    facilities = {stage: [] for stage in STAGES}
    # C/E share the same physical graph. D/F put a full facility set on each main line.
    serviced_rows = grid if name in {"Workshop-D", "Workshop-F"} else grid[:1]
    for r, row in enumerate(serviced_rows):
        for column, stage in enumerate(STAGES):
            parent = layout.nodes[row[column]]
            lead = layout.node(f"lead_{r}_{stage}", parent.x, parent.y + 8, stage, "approach",
                               slots=1 if name == "Workshop-B" else 2)
            layout.link(parent.id, lead, lanes=corridor_lanes)
            for i in range(parallel_bays):
                dock = layout.node(f"dock_{r}_{stage}_{i}", parent.x + (i + 1) * 4, parent.y + 15,
                                   stage, "service_dock", slots=1)
                layout.link(lead, dock, lanes=corridor_lanes)
                facilities[stage].append(dock)
    if name in {"Workshop-B", "Workshop-F"}:
        anchors = [endpoint for row in grid for endpoint in (row[0], row[-1])]
    else:
        anchors = [row[c] for row in grid for c in (0, 2, 5)]
    staging = layout.staging(anchors, staging_slots, units=2 * staging_slots)
    closure_options = tuple(sorted(set(cross_resources + [
        arc.resource for arc in layout.arcs if arc.source in grid[0] and arc.target in grid[0]
    ])))
    blockages = BlockageModel(18, (90, 360), closure_options) if name == "Workshop-E" else None
    return Topology(name, zones, layout.nodes, tuple(layout.arcs),
                    {key: tuple(value) for key, value in facilities.items()}, staging, blockages)


SCENARIOS = ("MAP01_v2", *(f"Workshop-{c}" for c in "ABCDEF"))
_DEFAULTS = {"MAP01_v2": (2, 4, 24), "Workshop-A": (2, 2, 16), "Workshop-B": (1, 2, 24),
             "Workshop-C": (2, 2, 20), "Workshop-D": (2, 3, 18), "Workshop-E": (2, 2, 20),
             "Workshop-F": (2, 3, 16)}


def build_topology(name: str = "MAP01_v2", *, corridor_lanes: int | None = None,
                   parallel_bays: int | None = None, staging_slots: int | None = None) -> Topology:
    """V1 and V1+staging are controls. Geometry is a parametric resource graph."""
    if name in {"MAP01_v1", "MAP01_v1_staging"}:
        if corridor_lanes is not None or parallel_bays is not None:
            raise ValueError("Legacy control keeps lane and bay counts fixed")
        if staging_slots is not None and (name == "MAP01_v1" or staging_slots < 1):
            raise ValueError("Only the legacy staging control accepts a positive staging capacity")
        return _map01(name, 1, 1, 24 if staging_slots is None else staging_slots,
                      staging_only=name == "MAP01_v1_staging")
    if name not in _DEFAULTS:
        raise ValueError(f"Unknown RF-MARS topology: {name}")
    options = tuple(default if value is None else value for value, default in
                    zip((corridor_lanes, parallel_bays, staging_slots), _DEFAULTS[name]))
    if any(value < 1 for value in options):
        raise ValueError("Lane, bay and staging capacities must be positive")
    return _map01(name, *options) if name == "MAP01_v2" else _family(name, *options)
