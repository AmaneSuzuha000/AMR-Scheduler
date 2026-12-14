"""In-memory railway facility co-design and workload-conditioned traffic capacity."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, fields, replace
from hashlib import sha256
from heapq import heappop, heappush
import json
from math import dist, isfinite

from .models import DataSourceMode, plain
from .scenario_loader import ScenarioSpec
from .six_graph_validator import validate_scenario as validate_six_graph_bundle

CODESIGN_LEVELS = ('L0_frozen', 'L1_dock_decoupled', 'L2_dual_staging', 'L3_twin_arterial')
_DOCKS = {
    'disassembly': 'D_DISASSEMBLY', 'bogie': 'D_BOGIE', 'wheelset': 'D_WHEELSET',
    'coupler': 'D_COUPLER', 'brake_valve': 'D_BRAKE', 'assembly': 'D_ASSEMBLY',
}
_SUBLINES = {'wheelset': (57, 'wheelset_sub_line'), 'bogie': (90, 'bogie_sub_line'),
             'coupler': (123, 'coupler_sub_line'), 'brake_valve': (156, 'brake_valve_sub_line')}
_LANE_WIDTH = 3.6


def _rect(x0, y0, x1, y1):
    return dict(x_min_m=x0, y_min_m=y0, x_max_m=x1, y_max_m=y1)


class _Layout:
    """Keep physical paths, the navigation graph and traffic groups synchronized."""

    def __init__(self, spec):
        self.data = deepcopy(plain(spec))
        self.bundle = self.data['runtime_bundle']
        self.geometry, self.graph, self.traffic = (self.bundle[g] for g in ('G1', 'G2', 'G3'))
        self.nodes = {row['id']: row for row in self.graph['nodes']}
        self.paths = defaultdict(list)
        for edge in self.graph['edges']:
            self.paths[edge['physical_path_id']].append(edge)
        self.groups = {row['id']: row for row in self.traffic['resources']}
        self.classes = [row['id'] for row in self.graph['vehicle_classes']]
        self.region_ids = {row['id'] for row in self.geometry['aisles']}
        self.original_paths = set(self.paths)

    def node(self, name, x, y, **metadata):
        self.nodes[name] = dict(id=name, xy_m=[x, y], **metadata)
        return name

    def group(self, name, paths, *, following=False):
        self.groups[name] = dict(id=name, physical_path_ids=list(paths),
                                 lock_mode='headway_following' if following else 'exclusive_lock',
                                 headway_s=3.0 if following else 0.0)

    def lane(self, source, target, *, name=None, one_way=False, speed=1.2, width=_LANE_WIDTH,
             acceleration=0.3, compatible=None):
        name = name or f'{source}__{target}'
        a, b = self.nodes[source]['xy_m'], self.nodes[target]['xy_m']
        aisle = f'codesign_aisle_{name}'
        pad = width / 2
        if aisle not in self.region_ids:
            self.geometry['aisles'].append(dict(id=aisle, zone_id=None, bounds=_rect(
                min(a[0], b[0]) - pad, min(a[1], b[1]) - pad,
                max(a[0], b[0]) + pad, max(a[1], b[1]) + pad)))
            self.region_ids.add(aisle)
        edge = dict(id=f'{name}:f', source=source, target=target, forward=True, physical_path_id=name,
                    centerline_m=[a, b], s0_m=0.0, s1_m=dist(a, b), width_m=width,
                    v_max_mps=speed, a_max_mps2=acceleration, turning_radius_m=None,
                    compatible_classes=compatible or self.classes, aisle_id=aisle)
        self.paths[name] = [edge]
        if not one_way:
            self.paths[name].append(dict(edge, id=f'{name}:r', source=target, target=source,
                                         centerline_m=[b, a], forward=False))
        return name

    def join(self, source, target, **kwargs):
        path = self.lane(source, target, **kwargs)
        self.group(path, [path])
        return path

    def split_arterial(self, x):
        existing = next((name for name, node in self.nodes.items() if node['xy_m'] == [x, 54]), None)
        if existing:
            return existing
        for name, pair in list(self.paths.items()):
            edge = pair[0]
            a, b = edge['centerline_m']
            if a[1] == b[1] == 54 and a[0] < x < b[0]:
                node = self.node(f'codesign_arterial_x{x}', x, 54)
                del self.paths[name]
                paths = [self.lane(u, v, speed=edge['v_max_mps'], width=edge['width_m'])
                         for u, v in ((edge['source'], node), (node, edge['target']))]
                for group in self.groups.values():
                    members = group['physical_path_ids']
                    if name in members:
                        members[members.index(name):members.index(name) + 1] = paths
                return node
        raise ValueError(f'No arterial section at x={x}')

    def berth(self, anchor, name, x, y, *, size=3.6):
        half = size / 2
        box = _rect(x - half, y - half, x + half, y + half)
        self._check_swept_segment(self.nodes[anchor]['xy_m'], [x, y], _LANE_WIDTH / 2, name)
        self.geometry['bays'].append(dict(id=name, zone_id=None, bounds=box))

    def _check_swept_segment(self, a, b, pad, name):
        # Clip the centreline against every obstacle expanded by the lane half width.
        for obstacle in self.geometry['obstacles']:
            box = obstacle['bounds']
            lo, hi = 0.0, 1.0
            for index, axis in enumerate('xy'):
                lower, upper = box[f'{axis}_min_m'] - pad, box[f'{axis}_max_m'] + pad
                delta = b[index] - a[index]
                if not delta:
                    if not lower < a[index] < upper:
                        lo, hi = 1.0, 0.0
                    continue
                start, end = sorted(((lower - a[index]) / delta, (upper - a[index]) / delta))
                lo, hi = max(lo, start), min(hi, end)
            if lo < hi:
                raise ValueError(f"{name} infringes clearance at {obstacle['id']}")

    def finish(self, level):
        covered = {path for group in self.groups.values() for path in group['physical_path_ids']}
        for path in sorted(self.paths.keys() - covered):
            self.group(path, [path])
        for group in self.groups.values():
            group['physical_path_ids'] = [p for p in group['physical_path_ids'] if p in self.paths]
        groups = {k: v for k, v in self.groups.items() if v['physical_path_ids']}
        self.traffic['resources'] = list(groups.values())
        for mode in ('exclusive_lock', 'headway_following'):
            self.traffic[mode] = [group for group in groups.values() if group['lock_mode'] == mode]
        self.traffic['conflict_pairs'] = [pair for pair in self.traffic['conflict_pairs']
                                          if all(g in groups for g in pair)]
        for path, edges in self.paths.items():
            if path not in self.original_paths:
                self._check_swept_segment(*edges[0]['centerline_m'], edges[0]['width_m'] / 2, path)
        self.graph['nodes'] = list(self.nodes.values())
        self.graph['edges'] = [edge for edges in self.paths.values() for edge in edges]
        self.data['nodes'] = [dict(row, x=row['xy_m'][0], y=row['xy_m'][1]) for row in self.graph['nodes']]
        self.data['edges'] = [dict(edge, two_way=False) for edge in self.graph['edges']]
        self.data['bays'] = self.geometry['bays']
        self.data['asset_origin'] = f'CODESIGN_{level.upper()}'
        self.data['asset_id'] = f"{self.data['asset_id']}_{level}"
        self.data['asset_sha256'] = None
        self.data['data_sources'] = tuple(DataSourceMode(mode) for mode in self.data['data_sources'])
        # The fixed runtime exposes independent stage docks via its railway01 profile.
        # Its profile identifier selects endpoint names. All graph records come from this clone.
        self.bundle['codesign'] = dict(base_scenario_id=self.data['scenario_id'], level=level,
                                      facility_profile='railway01', facilities=_DOCKS)
        self.data['scenario_id'] = self.bundle['scenario_id'] = 'railway01'
        spec = ScenarioSpec(**{field.name: self.data[field.name] for field in fields(ScenarioSpec) if field.init})
        canonical = json.dumps(spec.to_dict(), sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)
        return replace(spec, asset_sha256=sha256(canonical.encode('utf-8')).hexdigest())


def _dock_apron(layout, dock, entry_x, exit_x, y, *, entry=None, exit=None):
    entry = entry or layout.split_arterial(entry_x)
    exit = exit or layout.split_arterial(exit_x)
    a = layout.node(f'apron_{dock}_in', entry_x, y)
    b = layout.node(f'apron_{dock}_out', exit_x, y)
    layby_y = y - 4 if y < 54 else y + 4
    pocket = layout.node(dock, (entry_x + exit_x) / 2, layby_y, kind='dock', safe_wait=True)
    inbound = layout.join(entry, a, one_way=True)
    outbound = layout.join(b, exit, one_way=True)
    layout.join(a, b, one_way=True)
    layout.join(a, pocket, one_way=True)
    layout.join(pocket, b, one_way=True)
    return inbound, outbound


def _decouple_docks(layout):
    _dock_apron(layout, _DOCKS['disassembly'], 74, 82, 34)
    _dock_apron(layout, _DOCKS['assembly'], 98, 106, 34)
    for stage, (x, line) in _SUBLINES.items():
        dock = layout.node(_DOCKS[stage], x - 5, 76, kind='dock', safe_wait=True)
        path = layout.lane(f'{line}_pad_entry', dock)
        layout.groups[f'bay_spur_{line}']['physical_path_ids'].append(path)


def _dual_staging(layout):
    gate = layout.split_arterial(112)
    upper = layout.node('codesign_parking_central_upper', 112, 37)
    lower = layout.node('codesign_parking_central_lower', 112, 16)
    layout.join(gate, upper)
    layout.join(upper, lower)
    layout.join(upper, 'parking_charging_access_2')
    layout.join(lower, 'parking_charging_access_1')
    # Row headways and short connector mutexes provide independent portal approaches.
    group = layout.groups.pop('parking_charging_access_lock')
    rows = defaultdict(list)
    for path in group['physical_path_ids']:
        if '_row_' in path:
            rows[path.split('__')[0]].append(path)
        else:
            layout.group(path, [path])
    for row, paths in rows.items():
        layout.group(f'codesign_{row}', paths, following=True)

    for label, locations in (('wheelset', (33, 40, 47)), ('bogie', (64, 71, 78)),
                             ('coupler', (128, 135, 142))):
        anchors = []
        for x in locations:
            anchor = layout.node(f'codesign_park_{label}_{x}', x, 68)
            anchors.append(anchor)
            layout.berth(anchor, f'codesign_park_{label}_{x}_north', x, 72)
            if x == locations[1]:
                layout.berth(anchor, f'codesign_park_{label}_{x}_far_north', x + 2, 76)
        layout.join(layout.split_arterial(locations[0]), anchors[0])
        layout.join(layout.split_arterial(locations[-1]), anchors[-1])
        for a, b in zip(anchors, anchors[1:]):
            layout.join(a, b)


def _twin_arterial(layout):
    # Retain the disjoint south aprons and give each north subline a through apron.
    for stage, (x, line) in _SUBLINES.items():
        existing = _DOCKS[stage]
        path = f'{line}_pad_entry__{existing}'
        del layout.paths[path]
        _dock_apron(layout, existing, x - 4, x + 4, 71)

    sidings = {40: 'wheelset', 71: 'bogie', 135: 'coupler'}
    for x in sidings:
        layout.split_arterial(x)
    east = {node['xy_m'][0]: name for name, node in layout.nodes.items()
            if node['xy_m'][1] == 54 and '__tile_' not in name}
    old_paths = [path for path, edges in layout.paths.items()
                 if all(xy[1] == 54 for xy in edges[0]['centerline_m'])]
    for path in old_paths:
        del layout.paths[path]
    for name in list(layout.nodes):
        if name.startswith('main_arterial__tile_'):
            del layout.nodes[name]
    west = {x: layout.node(f'codesign_park_siding_{x}' if x in sidings else f'codesign_west_x{x}', x, 62)
            for x in sorted(east)}

    # The northern feeders cross the westbound carriageway at an explicit junction.
    for path, edges in list(layout.paths.items()):
        edge = edges[0]
        a, b = edge['centerline_m']
        if a[0] != b[0] or not min(a[1], b[1]) < 62 <= max(a[1], b[1]):
            continue
        x = a[0]
        if x not in west:
            continue
        del layout.paths[path]
        ends = (edge['source'], west[x], edge['target'])
        paths = [layout.lane(u, v, one_way=len(edges) == 1, speed=edge['v_max_mps'], width=_LANE_WIDTH,
                             compatible=edge['compatible_classes']) for u, v in zip(ends, ends[1:])
                 if layout.nodes[u]['xy_m'] != layout.nodes[v]['xy_m']]
        for group in layout.groups.values():
            if path in group['physical_path_ids']:
                group['physical_path_ids'].remove(path)
                group['physical_path_ids'].extend(paths)

    for x, label in sidings.items():
        layout.join(f'codesign_park_{label}_{x}', west[x])

    for label, taps in (('east', list(sorted(east.items()))), ('west', list(sorted(west.items(), reverse=True)))):
        for (x, u), (_, v) in zip(taps, taps[1:]):
            path = layout.lane(u, v, one_way=True, speed=1.6)
            layout.group(f'codesign_{label}bound_x{x}', [path], following=True)
    for x in east:
        if not any({edge['source'], edge['target']} == {east[x], west[x]}
                   for edges in layout.paths.values() for edge in edges):
            layout.join(east[x], west[x])

    following = {path for group in layout.groups.values() if group['lock_mode'] == 'headway_following'
                 for path in group['physical_path_ids']}
    for path, members in layout.paths.items():
        # Keep the long apron and portal approaches FIFO and independently pipelined.
        if path not in following and (len(members) == 1 or 'codesign_parking_central' in path):
            layout.group(f'codesign_fifo_{path}', [path], following=True)

    # Protect merges at the actual lane boundaries. Straight traffic can occupy
    # upstream and downstream tiles at the same time. Each tile conflicts with
    # the turning/crossing approach, whose footprint enters both boundaries.
    for name in (*east.values(), *west.values()):
        incident = [path for path, edges in layout.paths.items()
                    if name in (edges[0]['source'], edges[0]['target'])]
        if len(incident) < 3:
            continue
        straight, turns = [], []
        for path in incident:
            edge = layout.paths[path][0]
            u, v = edge['source'], edge['target']
            xy, other = (edge['centerline_m'] if name == u else reversed(edge['centerline_m']))
            length = dist(xy, other)
            tiles = straight if xy[1] == other[1] else turns
            if length < 5:
                tiles.append(path)
                continue
            members = layout.paths.pop(path)
            frac = 1.9 / length
            tile = layout.node(f'codesign_tile_{name}_{u if name == v else v}',
                               *(a + frac * (b - a) for a, b in zip(xy, other)))
            first = layout.lane(u, tile, one_way=len(members) == 1, speed=edge['v_max_mps'],
                                width=edge['width_m'], compatible=edge['compatible_classes'])
            last = layout.lane(tile, v, one_way=len(members) == 1, speed=edge['v_max_mps'],
                               width=edge['width_m'], compatible=edge['compatible_classes'])
            for group in layout.groups.values():
                if path in group['physical_path_ids']:
                    group['physical_path_ids'].remove(path)
                    group['physical_path_ids'].extend((first, last))
            tiles.append(first if u == name else last)
        if turns:
            merge = f'codesign_turn_{name}'
            layout.group(merge, turns)
            for index, tile in enumerate(straight):
                approach = f'codesign_through_{name}_{index}'
                layout.group(approach, [tile])
                layout.traffic['conflict_pairs'].append([approach, merge])

    for x in sidings:
        layout.berth(west[x], f'codesign_park_passing_{x}', x, 58)


def build_codesign_layout(base_spec: ScenarioSpec, level: str) -> ScenarioSpec:
    """Build and validate one member of the cumulative railway co-design ladder."""
    if level not in CODESIGN_LEVELS:
        raise ValueError(f'Unknown layout level {level!r}')
    if level == CODESIGN_LEVELS[0]:
        return base_spec
    if base_spec.scenario_id != 'railway03_slp' or not base_spec.runtime_bundle:
        raise ValueError('Layout synthesis requires the authored railway03_slp six-graph bundle')
    editor = _Layout(base_spec)
    rank = _graph_structure(base_spec.nodes, base_spec.edges)[0]
    for index, upgrade in enumerate((_decouple_docks, _dual_staging, _twin_arterial), start=1):
        upgrade(editor)
        current = _graph_structure(editor.nodes.values(), (e[0] for e in editor.paths.values()))[0]
        if current <= rank:
            raise ValueError(f'Layout {CODESIGN_LEVELS[index]} must add independent cycles')
        rank = current
        if level == CODESIGN_LEVELS[index]:
            break
    spec = editor.finish(level)
    audit = validate_six_graph_bundle(spec)
    if not audit.valid:
        raise ValueError(f'{level} six-graph validation failed: {audit.errors}')
    return spec


def _graph_structure(nodes, edges):
    adjacency = {node['id']: set() for node in nodes}
    for edge in edges:
        a, b = edge['source'], edge['target']
        adjacency[a].add(b)
        adjacency[b].add(a)
    visited, low, bridges = {}, {}, []
    components = 0
    for root in adjacency:
        if root in visited:
            continue
        components += 1
        visited[root] = low[root] = len(visited)
        stack = [(root, None, iter(sorted(adjacency[root])))]
        while stack:
            node, parent, neighbors = stack[-1]
            neighbor = next(neighbors, None)
            if neighbor is None:
                stack.pop()
                if parent is not None:
                    low[parent] = min(low[parent], low[node])
                    if low[node] > visited[parent]:
                        bridges.append(tuple(sorted((node, parent))))
            elif neighbor not in visited:
                visited[neighbor] = low[neighbor] = len(visited)
                stack.append((neighbor, node, iter(sorted(adjacency[neighbor]))))
            elif neighbor != parent:
                low[node] = min(low[node], visited[neighbor])
    edge_count = sum(map(len, adjacency.values())) // 2
    return edge_count - len(adjacency) + components, tuple(sorted(bridges)), components


@dataclass(frozen=True, slots=True)
class StructuralCutReport:
    """Optimistic traffic ceilings for the reference closed-tour demand mix."""

    scenario_id: str
    asset_origin: str
    bridges: tuple[tuple[str, str], ...]
    cycle_rank: int
    connected_components: int
    safe_wait_count: int
    dock_spur_sharing: dict
    exclusive_lock_fanout: dict
    corridor_fanout: dict
    resources: tuple[dict, ...]
    binding_resource: str | None
    max_jobs_per_hour_bound: float | None
    mean_uncongested_tour_travel_s: float | None
    max_mean_traveling_bound: float | None
    selected_plan_incremental_shift_s: tuple[dict, ...]
    wait_by_resource: tuple[dict, ...]
    reference_tour_types: int
    reference_home_count: int
    jobs_per_wagon: int = 8

    @property
    def free_flow_traveling_projection(self):
        """Mean traveling projected from free-flow time at the throughput cut ceiling."""
        return self.max_mean_traveling_bound

    def to_dict(self):
        """Return a detached console/API payload including the legacy projection field."""
        return dict(plain(self), free_flow_traveling_projection=self.free_flow_traveling_projection,
                    traveling_projection_scope='free_flow_traveling_projection_at_cut_ceiling')


def _distances(adjacency, source, resource=None):
    """Shortest total travel time or least unavoidable use of one traffic resource."""
    distances = {source: 0.0}
    queue = [(0.0, source)]
    while queue:
        cost, node = heappop(queue)
        if cost != distances[node]:
            continue
        for target, travel, costs in adjacency[node]:
            value = cost + (travel if resource is None else costs.get(resource, 0.0))
            if value < distances.get(target, float('inf')):
                distances[target] = value
                heappush(queue, (value, target))
    return distances


def _wait_rows(engine):
    if engine is None:
        return (), ()
    if isinstance(engine, Mapping):
        state = engine.get('state', engine)
        rf_mars = state.get('rf_mars', state)
        accounting = rf_mars.get('event_time_accounting', rf_mars)
    else:
        accounting = engine.event_time_accounting()
    rows = tuple(plain(row) for row in accounting.get('selected_plan_incremental_shift_s', ()))
    seconds = Counter()
    for row in rows:
        seconds[row['resource']] += row['seconds']
    total = sum(seconds.values())
    attribution = tuple(dict(resource=key, seconds=value, share=value / total)
                        for key, value in sorted(seconds.items(), key=lambda item: (-item[1], item[0])) if value)
    return rows, attribution


def _capacity_resources(runtime):
    resources = defaultdict(set)
    costs = {}
    for arc in runtime.topology.arcs:
        lane = arc.resource
        if lane in costs:
            continue
        meta = runtime.calendar.follow_meta.get(lane)
        effective = {}
        for key, _ in runtime.calendar.resources(lane):
            if key == lane and meta:
                effective[f"follow_gate:{meta['group_id']}:{lane}"] = ('headway', meta['headway_s'])
                effective[lane] = ('parallel_occupancy', meta['capacity'])
            else:
                effective[key] = ('exclusive_occupancy', 1)
        costs[lane] = effective
        for key in effective:
            resources[key].add(lane)
    return resources, costs


def _capacity_work(runtime, resources, costs):
    from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS
    from amr_sched.rf_mars.schema import BRANCHES

    # Each reference OD has equal mass and can choose among the authored and
    # overflow staging berths with probability proportional to berth slots.
    topology = runtime.topology
    homes = {name: topology.nodes[name].capacity.slots for name in topology.staging}
    total_slots = sum(homes.values())
    vehicles = tuple(dict.fromkeys(agent.vehicle for agent in runtime.agents))
    work, fractions = Counter(), Counter()
    travel, od_count = 0.0, 0
    for component in BRANCHES:
        eligible = [c for c in vehicles if c.permits(component, PAYLOAD_UNITS[component])]
        if not eligible or component not in topology.facilities:
            continue
        forward, reverse = defaultdict(list), defaultdict(list)
        edge_keys = set()
        for arc in topology.arcs:
            allowed = [c for c in eligible if c.footprint <= arc.max_vehicle_units]
            if not allowed:
                continue
            duration = min(runtime.router.arc_time(c, arc) for c in allowed)
            demand = {key: value if mode == 'headway' else duration / value
                      for key, (mode, value) in costs[arc.resource].items()}
            edge_keys.update(demand)
            forward[arc.source].append((arc.target, duration, demand))
            reverse[arc.target].append((arc.source, duration, demand))
        for first, second in (('disassembly', component), (component, 'assembly')):
            for source in topology.facilities.get(first, ()):
                for target in topology.facilities.get(second, ()):
                    load = _distances(forward, source)
                    inbound = _distances(reverse, source)
                    outbound = _distances(forward, target)
                    cohort = {h: slots for h, slots in homes.items() if h in inbound and h in outbound}
                    if target not in load or not cohort:
                        continue
                    mass = sum(cohort.values())
                    travel += load[target] + sum(slots * (inbound[h] + outbound[h])
                                                 for h, slots in cohort.items()) / mass
                    od_count += 1
                    for r in sorted(edge_keys):
                        ld = _distances(forward, source, r)[target]
                        ib = _distances(reverse, source, r)
                        ob = _distances(forward, target, r)
                        for home, slots in cohort.items():
                            mandatory = ib[home] + ld + ob[home]
                            if mandatory:
                                fractions[r] += slots / mass
                                work[r] += (slots / mass) * mandatory
                    for dock in (source, target):
                        key = f'node:{dock}'
                        resources[key].add(key)
                        fractions[key] += 1
                        # The fixed-G3 verifier requires a positive dock claim,
                        # including when a physical docking policy supplies the dwell.
                        work[key] += 1
    if not od_count:
        return (), None, 0, len(homes)
    rows = [dict(resource=key, fanout=len(lanes), fraction_tours=fractions[key] / od_count,
                 h_r_s=work[key] / fractions[key] if fractions[key] else None,
                 minimum_seconds_per_tour=work[key] / od_count,
                 mu_jobs_per_hour=3600.0 * od_count / work[key] if work[key] else None)
            for key, lanes in resources.items()]
    rows.sort(key=lambda row: (row['mu_jobs_per_hour'] is None, row['mu_jobs_per_hour'] or 0, row['resource']))
    return tuple(rows), travel / od_count, od_count, min(total_slots, len(homes))


def compute_structural_capacity_bound(spec: ScenarioSpec, *, engine=None, cycle_travel_s=None) -> StructuralCutReport:
    """Compute workload-conditioned upper bounds in transport tours per hour.

    Each OD/home pair closes a tour through its pickup, delivery and home. For
    each resource separately, minimum-cost routes give unavoidable occupancy
    over all legal walks. Exclusive resources charge motion seconds. FOLLOW
    lanes charge lane seconds divided by slot capacity and have a separate
    entry-headway cut. Direction-change losses, competing cuts and forklift
    class consistency within a tour are relaxed, which keeps the ceiling
    optimistic. A cut with positive demand has capacity 3600 / (f_r * h_r),
    where h_r includes every required visit by an affected tour. The Little's
    Law projection uses free-flow travel at the specified reference duration.
    """
    from .rf_mars_engine import RFMarsEngine
    from .spatiotemporal_planner import safe_wait
    from amr_sched.rf_mars.kitting_dag import Workload
    from amr_sched.rf_mars.simulator import RunConfig

    if cycle_travel_s is not None and (not isfinite(cycle_travel_s) or cycle_travel_s <= 0):
        raise ValueError('cycle_travel_s must be finite and positive')
    rank, bridges, components = _graph_structure(spec.nodes, spec.edges)
    runtime = engine if isinstance(engine, RFMarsEngine) else RFMarsEngine(
        spec, Workload(()), RunConfig(fleet_size=100), fleet_model='non_nested_5class',
    )
    resources, costs = _capacity_resources(runtime)
    rows, travel, od_count, homes = _capacity_work(runtime, resources, costs)
    binding = rows[0] if rows and rows[0]['mu_jobs_per_hour'] is not None else None
    bound = binding['mu_jobs_per_hour'] if binding else None
    travel = cycle_travel_s if cycle_travel_s is not None else travel
    stages = defaultdict(list)
    for stage, docks in runtime.topology.facilities.items():
        for dock in docks:
            stages[dock].append(stage)
    exclusive = {name: len(lanes) for name, lanes in sorted(resources.items())
                 if name.startswith(('group:', 'conflict:', 'opposing:'))}
    follow = Counter(meta['group_id'] for meta in runtime.calendar.follow_meta.values())
    shifts, attribution = _wait_rows(engine)
    return StructuralCutReport(
        scenario_id=spec.scenario_id, asset_origin=spec.asset_origin, bridges=bridges, cycle_rank=rank,
        connected_components=components,
        safe_wait_count=sum(safe_wait(runtime.topology, node) for node in runtime.topology.nodes),
        dock_spur_sharing={dock: tuple(names) for dock, names in stages.items() if len(names) > 1},
        exclusive_lock_fanout=exclusive, corridor_fanout=dict(sorted(follow.items())), resources=rows,
        binding_resource=binding['resource'] if binding else None, max_jobs_per_hour_bound=bound,
        mean_uncongested_tour_travel_s=travel,
        max_mean_traveling_bound=bound * travel / 3600 if bound is not None and travel is not None else None,
        selected_plan_incremental_shift_s=shifts, wait_by_resource=attribution,
        reference_tour_types=od_count, reference_home_count=homes,
    )


_DEFAULT_CAPEX = dict(dock_decoupling=25.0, dual_staging=25.0, twin_arterial=50.0, agv=2.5,
                      bogie_bay=35.0, wheelset_bay=40.0)


def _select_capex(rows, budget):
    eligible = {row['investment']: row for row in rows
                if row['cost'] <= budget and row['safety_passed']}

    def objectives(row):
        return (-row['cost'], row['delta_jobs_per_hour'], row['delta_mean_traveling'], -row['delta_wait_share'])

    def dominated(row):
        target = objectives(row)
        for alternative in eligible.values():
            value = objectives(alternative)
            if value != target and all(x >= y for x, y in zip(value, target)):
                return True
        return False

    return [dict(row, affordable=row['cost'] <= budget,
                 pareto_optimal=row['investment'] in eligible and not dominated(row)) for row in rows]


def _run_codesign_production(spec, *, seed, planner, horizon_s=3600, fleet=19, extra_bay=None):
    """Self-contained M2-Ext paired production evaluator for co-design portfolio ranking."""
    from dataclasses import asdict
    from amr_sched.rf_mars.kitting_dag import Workload
    from amr_sched.rf_mars.simulator import RunConfig
    from .order_release import build_release_workload
    from .session import UnifiedSession
    from .shift_takt import ShiftCalendar

    workload = build_release_workload(seed, policy='uniform_1x', daily_wagons=50, days=1)
    workload = Workload(tuple(w for w in workload.wagons if w.release_s < horizon_s), workload.background)
    bay_capacities = None
    if extra_bay is not None:
        base_bays = {'bogie': 3, 'wheelset': 2}
        bay_capacities = {extra_bay: base_bays.get(extra_bay, 2) + 1}
    session = UnifiedSession.from_preset(
        f'codesign-{planner}-{seed}-{fleet}-{extra_bay or "base"}', spec, preset='M2-Ext',
        workload=workload, config=RunConfig(seed=seed, fleet_size=fleet, horizon_s=horizon_s),
        tick_s=horizon_s, frame_retention=1, shift_calendar=ShiftCalendar.preset(24),
        dispatch_chaining=False, bay_capacities_override=bay_capacities,
        station_priority_mode='spt', traffic_planner_mode=planner, traffic_audit=True,
        preserve_legacy_t0_timing=False, physical_feedback=False,
    )
    frame = session.run(horizon_s)
    engine = session._engine
    state = frame.state['rf_mars']
    accounting = engine.event_time_accounting()
    kpis = engine.research_kpis()
    completed_tx = sum(1 for j in engine.jobs if j.delivered_s is not None)
    jobs_per_hour = completed_tx * 3600.0 / max(1.0, float(horizon_s))
    safety = dict(state.get('safety', {}))
    safety['collisions'] = max(engine.collisions, int(safety.get('conflicting_occupancy', 0)))
    demand_hash = sha256(json.dumps([asdict(w) for w in workload.wagons], sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()
    return dict(
        jobs_per_hour=jobs_per_hour,
        mean_traveling=float(accounting.get('mean_traveling', 0.0)),
        peak_traveling=int(accounting.get('peak_traveling', 0)),
        reservation_wait_share=float(accounting.get('reservation_wait_share', 0.0)),
        within_3h_from_arrival_ratio=kpis.get('within_3h_from_arrival_ratio'),
        within_3h_from_disassembly_ratio=kpis.get('within_3h_from_disassembly_ratio'),
        safety=safety,
        strict_conservation_ok=bool(frame.state.get('mes_wms', {}).get('summary', {}).get('conservation_ok', True)),
        event_time_balance_ok=bool(accounting.get('balance_ok', True)),
        demand_sha256=demand_hash,
    )


def optimize_codesign_portfolio(base_spec, *, capex_budget=100.0, unit_costs=None, horizon_s=3600, seed=10021):
    """Evaluate mutually exclusive CAPEX packages on paired M2-Ext production."""
    from .spatiotemporal_planner import T6

    unit_costs = dict(unit_costs or {})
    if unit_costs.keys() - _DEFAULT_CAPEX.keys():
        raise ValueError(f'Unknown investment costs: {sorted(unit_costs.keys() - _DEFAULT_CAPEX.keys())}')
    prices = dict(_DEFAULT_CAPEX, **unit_costs)
    if not isfinite(capex_budget) or capex_budget < 0 or not isfinite(horizon_s) or horizon_s <= 0:
        raise ValueError('CAPEX budget and horizon must be finite with a nonnegative budget and positive horizon')
    if any(not isfinite(price) or price <= 0 for price in prices.values()):
        raise ValueError('CAPEX unit costs must be finite and positive')
    regime = 'R5_Cal'
    base_fleet = 24
    baseline = dict(seed=seed, planner=T6, horizon_s=horizon_s)
    results = []
    cost = 0.0
    for level, work in zip(CODESIGN_LEVELS, (None, 'dock_decoupling', 'dual_staging', 'twin_arterial')):
        if work is not None:
            cost += prices[work]
        results.append((level, level, cost, _run_codesign_production(
            build_codesign_layout(base_spec, level), fleet=base_fleet, **baseline)))
    results.append(('fleet_plus_20', CODESIGN_LEVELS[0], 20 * prices['agv'],
                    _run_codesign_production(base_spec, fleet=base_fleet + 20, **baseline)))
    for stage in ('bogie', 'wheelset'):
        results.append((f'{stage}_bay_plus_1', CODESIGN_LEVELS[0], prices[f'{stage}_bay'],
                        _run_codesign_production(base_spec, fleet=base_fleet, extra_bay=stage, **baseline)))
    reference = results[0][3]
    rows = []
    for investment, layout, cost, result in results:
        if result['demand_sha256'] != reference['demand_sha256']:
            raise AssertionError('CAPEX cases must share an identical arrival cohort')
        deltas = dict(delta_jobs_per_hour=result['jobs_per_hour'] - reference['jobs_per_hour'],
                      delta_mean_traveling=result['mean_traveling'] - reference['mean_traveling'],
                      delta_wait_share=result['reservation_wait_share'] - reference['reservation_wait_share'])
        rows.append(dict(investment=investment, layout=layout, cost=cost, **deltas,
                         **{f'{metric}_per_cost': value / cost if cost else None for metric, value in deltas.items()},
                         safety_passed=not any(result['safety'].values()) and result['strict_conservation_ok']
                         and result['event_time_balance_ok'], metrics=result))
    selected = _select_capex(rows, capex_budget)
    return dict(capex_budget=capex_budget, unit_costs=prices, regime=regime, seed=seed, horizon_s=horizon_s,
                planner=T6, investments=selected,
                pareto_recommendations=[row['investment'] for row in selected if row['pareto_optimal']])
