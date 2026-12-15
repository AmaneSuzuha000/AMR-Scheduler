"""Resource-time upper bounds for a declared transport mix on a fixed graph.

A feasible long-run schedule induces loaded OD flows and empty vehicle flows.
Each traversal debits only guaranteed resource occupancy. Dropping integrality,
vehicle identity on empty arcs, and scheduling constraints enlarges the feasible
set. A finite-window lower bound can use complete, mix-matched parking tours;
free balance among parking vertices is an explicit relaxation in both scopes.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, replace
from itertools import chain, product
from math import ceil, floor, fsum, isfinite, nextafter
from time import perf_counter

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import coo_matrix, csr_matrix
from scipy.sparse.csgraph import dijkstra

from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS
from amr_sched.rf_mars.schema import BRANCHES

from .authority import OptimizationAuthority
from .traffic_org_a1 import allowed_edges
from .map_maturity import authored_wait_nodes, dock_ids, edge_length, edge_speed
from .models import plain
from .six_graph_validator import _reachable

RETURN = 'return_to_parking'
CHAIN = 'continuous_chaining'
UNIFORM = 'uniform_od_saturated'
BOM = 'business_bom'


@dataclass(frozen=True, slots=True)
class ODDemand:
    """One required flow, with optional interchangeable pickup and drop-off docks."""

    source: str | tuple[str, ...]
    target: str | tuple[str, ...]
    weight: float = 1.0
    component: str | None = None
    vehicle_class_id: str | None = None

    @property
    def sources(self):
        return (self.source,) if isinstance(self.source, str) else self.source

    @property
    def targets(self):
        return (self.target,) if isinstance(self.target, str) else self.target


@dataclass(frozen=True, slots=True)
class CapacityScope:
    scenario_id: str
    authority_level: OptimizationAuthority
    demand_profile: str
    fleet_mix: tuple[tuple[str, int], ...]
    policy_family: str
    chaining_mode: str
    open_initial_inventory: bool = False


@dataclass(frozen=True, slots=True)
class BoundCutCertificate:
    cut_id: str
    inequality: str
    scope_preconditions: tuple[str, ...]
    proof_summary: str
    invalid_stronger_counterexample: str
    bound_jph: float | None
    active: bool


@dataclass(frozen=True, slots=True)
class CapacityDecomposition:
    u2_baseline_jph: float
    u_tight_jph: float
    l_online_jph: float | None
    l_replayed_jph: float | None
    l_ref_jph: float | None
    proven_scheduling_headroom_jph: float | None
    unresolved_gap_width_jph: float | None
    upper_bound_tightening_jph: float | None
    solver_bound_scope: str

    @classmethod
    def from_evidence(cls, u2, u_tight, online, replayed, solver_bound_scope, *, same_scope):
        observed = [x for x in (online, replayed) if x is not None]
        reference = max(observed) if observed else None
        if any(not isfinite(x) or x < 0 or x > u_tight + 1e-8 for x in observed):
            raise ValueError('Lower bound inverts the finite-window upper bound')
        return cls(u2, u_tight, online, replayed, reference,
                   reference - online if online is not None else None,
                   max(0.0, u_tight - reference) if reference is not None else None,
                   max(0.0, u2 - u_tight) if same_scope else None, solver_bound_scope)


@dataclass(frozen=True, slots=True)
class FixedLayoutCapacityReport:
    scope: CapacityScope
    feasible: bool
    unreachable_od_pairs: tuple[tuple[str, str], ...]
    unreachable_demand_share: float
    u1_structural_cut_jph: float
    u2_strengthened_math_ub_jph: float
    l1_feasible_ref_jph: float | None
    l2_online_jph: float | None
    relative_optimality_gap: float | None
    binding_choke: str | None
    u1_binding_resource: str | None
    u1_fastest_compatible_class_relaxation: bool
    fleet_min_cycle_s: float | None
    fleet_little_ub_jph: float | None
    flow_lp_ub_jph: float | None
    production_bay_ub_jph: float | None
    min_dock_service_s: float
    jobs_per_wagon: float | None
    daily_wagons: dict[int, int]
    assumptions: tuple[str, ...]
    solver_elapsed_s: float
    elapsed_s: float
    certificates: tuple[BoundCutCertificate, ...] = ()
    decomposition: CapacityDecomposition | None = None

    @property
    def choke_class(self):
        return classify_choke(self.binding_choke)

    def to_dict(self):
        return plain(self)


def classify_choke(resource):
    resource = (resource or '').removeprefix('lock:')
    if resource.startswith(('opposing:', 'corridor:', 'lane:', 'headway:', 'follow_gate:')):
        return 'opposing_corridor'
    if resource.startswith(('group:', 'conflict:group:')):
        return 'tree_group'
    if resource.startswith('conflict:'):
        return 'junction_lock'
    if resource.startswith('fleet:'):
        return 'fleet_little'
    if resource.startswith(('dock:', 'node:', 'production_bay:')):
        return 'dock_or_bay'
    return 'navigation_only'


def daily_wagon_feasibility(mu: float, hours: int, transports_per_wagon: float) -> int:
    if hours not in {8, 16, 24} or not isfinite(mu) or mu < 0 or (
            not isfinite(transports_per_wagon) or transports_per_wagon <= 0):
        raise ValueError('Use nonnegative throughput, 8/16/24 hours and positive transports per wagon')
    return floor(mu * hours / transports_per_wagon)


def _demands(spec, profile):
    if profile == UNIFORM:
        # Keep the default micro-benchmark compact and balanced. Callers can
        # supply any explicit uniform OD set, including the full directed set.
        endpoints = dock_ids(spec) or tuple(n['id'] for n in spec.nodes)
        endpoints = endpoints[:4]
        return tuple(ODDemand(a, b) for a, b in product(endpoints, repeat=2) if a != b), None
    if profile != BOM:
        raise ValueError('Custom demand profiles require explicit OD demands')
    routes = spec.runtime_bundle.get('material_routes', ())
    if routes and all('trips_per_wagon' in r for r in routes):
        return tuple(ODDemand(r['source'], r['target'], r['trips_per_wagon'],
                              vehicle_class_id=r.get('vehicle_class_id')) for r in routes), sum(
                                  r['trips_per_wagon'] for r in routes)
    stages = {s['id']: s['bay_ids'] for s in spec.stations if 'bay_ids' in s}
    if all(s in stages for s in ('disassembly', *BRANCHES, 'assembly')):
        # Flat RF-MARS emits exactly one outbound and one return per branch.
        return tuple(ODDemand(stages[a], stages[b], component=c) for c in BRANCHES
                     for a, b in (('disassembly', c), (c, 'assembly'))), 8
    if routes:
        raise ValueError('Authored route list lacks trip quantities; supply weighted BOM OD demands')
    raise ValueError('No authored BOM transport mix; select uniform OD or supply weighted demands')


@dataclass(frozen=True, slots=True)
class _Arc:
    source: str
    target: str
    duration: float
    work: tuple[tuple[str, float], ...] = ()


def _slots(row, default=1):
    val = row.get('capacity', row.get('agv_capacity', default))
    return float(val.get('slots', default) if isinstance(val, Mapping) else val)


class _Network:
    def __init__(self, spec, profile_rows, runtime):
        self.nodes = {n['id']: n for n in spec.nodes}
        self.capacity = {}
        self.group_work = defaultdict(dict)
        self.profiles = profile_rows
        self.runtime = runtime
        self.stations = {b.get('node_id', b['id']): b for b in (*spec.stations, *spec.bays)}
        self.node_transit = {key: float(n.get('min_transit_s', 0)) for key, n in self.nodes.items()}
        if runtime is not None:
            self.nodes = {n.id: dict(id=n.id, capacity=n.capacity.slots, units=n.capacity.units)
                          for n in runtime.topology.nodes.values()}
            # The engine can settle at a node without an authored lower bound on
            # time spent there. Loading and unloading are still mandatory.
            self.node_transit = {}
            self.parking = tuple(runtime.topology.staging)
            self.edges = tuple(dict(source=a.source, target=a.target, length_m=a.length_m,
                                    speed_limit_mps=a.speed_limit_mps, resource=a.resource,
                                    capacity=a.capacity.slots, max_vehicle_units=a.max_vehicle_units,
                                    runtime_arc=a) for a in runtime.topology.arcs)
            for e in self.edges:
                lane = e['resource']
                follow = runtime.calendar.follow_meta.get(lane)
                e['capacity'] = follow['capacity'] if follow else e['capacity']
                for key, _ in runtime.calendar.resources(lane):
                    if key != lane:
                        # Reservation padding can overlap across successive arcs
                        # of the same tour. Charge only disjoint traversal time.
                        self.active_work(lane, key, 1)
            return
        g1, g3 = (spec.runtime_bundle.get(k, {}) for k in ('G1', 'G3'))
        homes = {n['id'] for n in authored_wait_nodes(spec)
                 if n.get('kind', n.get('type')) in {'staging', 'parking', 'standby'} or n['id'] == 'D_PARK'}
        if not homes:
            # An authored approach is a relaxed parking access vertex. No
            # artificial travel or berth geometry is introduced into the map.
            homes = {n for n in self.nodes if n.startswith(('parking_charging_approach_', 'staging_buffers_approach_'))}
        self.parking = tuple(sorted(homes))
        groups = {g['id']: g for g in (g3.get('resources') or
                  (*g3.get('exclusive_lock', ()), *g3.get('headway_following', ())))}
        path_groups = defaultdict(list)
        for key, group in groups.items():
            for path in group.get('physical_path_ids', ()):
                path_groups[path].append(key)
                if group.get('lock_mode') in ('exclusive_lock', 'EXCLUSIVE'):
                    self.active_work(path, f'group:{key}', _slots(group), group.get('min_lock_clear_s', 0))
        for a, b in g3.get('conflict_pairs', ()):
            for path in set(groups[a]['physical_path_ids']) | set(groups[b]['physical_path_ids']):
                self.active_work(path, f'conflict:{a}:{b}', 1)
        for group in g3.get('conflict_locks', ()):
            for path in group['physical_path_ids']:
                self.active_work(path, group.get('capacity_resource', f'lock:{group["id"]}'),
                                 1, group.get('min_lock_clear_s', 0))
        self.edges = []
        for edge in allowed_edges(spec):
            e = dict(edge)
            path = e.get('physical_path_id', e.get('resource', e.get('id')))
            e['resource'] = e.get('resource', f'lane:{path}')
            e['physical_path_id'] = path
            groups_for_path = [groups[key] for key in path_groups[path]]
            following = [g for g in groups_for_path if g.get('lock_mode') in ('headway_following', 'FOLLOW')]
            is_follow = following or e.get('lock_mode', e.get('traffic_mode')) in ('FOLLOW', 'headway_following')
            if is_follow and 'capacity' not in e:
                # Without a simultaneous occupancy limit, only an authored
                # entry headway can constrain a following lane.
                e['unbounded_follow_occupancy'] = True
            e['follow_headway'] = max((float(g.get('headway_s', 0)) for g in following),
                                      default=float(e.get('headway_s', 0)) if is_follow else 0)
            e['side_clearance_m'] = g1.get('clearance_each_side_m', 0)
            for lock in e.get('conflict_locks', e.get('locks', ())):
                key, gap = (lock, 0) if isinstance(lock, str) else lock
                self.active_work(path, f'lock:{key}', 1, gap)
            self.edges.append(e)
            if e.get('two_way') and not e.get('one_way'):
                self.edges.append(dict(e, source=e['target'], target=e['source']))

    def set_capacity(self, resource, value):
        if not isfinite(value) or value <= 0:
            raise ValueError(f'{resource} requires a finite positive capacity')
        if self.capacity.setdefault(resource, value) != value:
            raise ValueError(f'Inconsistent capacity for {resource}')

    def active_work(self, path, resource, capacity, clearance=0):
        self.set_capacity(resource, capacity)
        if not isfinite(clearance) or clearance < 0:
            raise ValueError(f'Invalid clearance for {resource}')
        self.group_work[path][resource] = clearance

    @staticmethod
    def _compatible(e, cls):
        allowed = e.get('compatible_classes')
        if allowed is not None and cls.get('id') not in allowed:
            return False
        if cls.get('footprint', 0) > e.get('max_vehicle_units', float('inf')):
            return False
        return ('width_m' not in cls or 'width_m' not in e or
                cls['width_m'] + 2 * e.get('side_clearance_m', 0) <= e['width_m'] + 1e-9)

    def _eligible(self, demand):
        if demand is None:
            return self.profiles
        return tuple(c for c in self.profiles if (
            (demand.vehicle_class_id is None or c.get('id') == demand.vehicle_class_id) and
            (demand.component is None or 'compatible' not in c or (
                demand.component in c['compatible'] and c.get('payload', float('inf')) >=
                PAYLOAD_UNITS.get(demand.component, 1)))))

    def arcs(self, eligible):
        arcs = []
        for e in self.edges:
            src, dst = e['source'], e['target']
            if src not in self.nodes or dst not in self.nodes or src == dst:
                continue
            allowed = [c for c in eligible if self._compatible(e, c) and
                       all(c.get('footprint', 0) <= self.nodes[n].get('units', float('inf')) for n in (src, dst))]
            if not allowed:
                continue
            length, limit = edge_length(e, self.nodes), edge_speed(e)
            if not all(isfinite(x) and x > 0 for x in (length, limit)):
                continue
            if self.runtime is not None:
                seconds = min(self.runtime.router.arc_time(c['vehicle'], e['runtime_arc']) for c in allowed)
            else:
                seconds = length / min(limit, max(c['speed'] for c in allowed))
            lane = e['resource']
            work = {}
            if not e.get('unbounded_follow_occupancy'):
                self.set_capacity(lane, _slots(e))
                clearance = float(e.get('min_lock_clear_s', 0))
                if not isfinite(clearance) or clearance < 0:
                    raise ValueError(f'Invalid exclusive clearance for {lane}')
                work[lane] = seconds
            if e.get('follow_headway', 0) > 0:
                key = f'headway:{lane}'
                self.set_capacity(key, 1)
                work[key] = e['follow_headway']
            for key in self.group_work[e.get('physical_path_id', lane)]:
                # Consecutive same-owner leases can share their boundary padding.
                work[key] = seconds
            arcs.append(_Arc(self.exit(src), dst, seconds, tuple(work.items())))
        for node, seconds in self.node_transit.items():
            if not isfinite(seconds) or seconds < 0:
                raise ValueError(f'Invalid minimum transit time at {node}')
            if seconds:
                key = f'node:{node}'
                self.set_capacity(key, _slots(self.nodes[node]))
                arcs.append(_Arc(node, self.exit(node), seconds, ((key, seconds),)))
        return tuple(arcs)

    def exit(self, node):
        return ('exit', node) if self.node_transit.get(node) else node

    def dock(self, node, at_least, eligible):
        record = self.stations.get(node, {})
        authored_minimum = float(record.get('min_dock_service_s', 0)) if self.runtime is None else 0
        seconds = max(at_least, authored_minimum,
                      min((c.get('dock_s', 0) for c in eligible), default=0))
        node_key, dock_key = f'node:{node}', f'dock:{node}'
        capacity = _slots(self.nodes[node])
        self.set_capacity(node_key, capacity)
        self.set_capacity(dock_key, float(record.get('service_capacity', capacity)))
        return seconds, ((node_key, seconds), (dock_key, seconds))


def _profiles(spec, fleet_mix, vehicle_profiles, runtime):
    if runtime is not None:
        if fleet_mix is not None or vehicle_profiles is not None:
            raise ValueError('Runtime already specifies the fleet mix and profiles')
        vehicles = Counter(agent.vehicle for agent in runtime.agents)
        return tuple(dict(id=c.name, speed=c.speed_mps, footprint=c.footprint, dock_s=runtime.minimum_dock_service_s(c),
                          compatible=c.compatible, payload=c.capacity, vehicle=c, count=count)
                     for c, count in vehicles.items())
    rows = vehicle_profiles if vehicle_profiles is not None else spec.runtime_bundle.get('G2', {}).get('vehicle_classes')
    if rows is None:
        if fleet_mix or any('max_vehicle_units' in edge for edge in spec.edges):
            from amr_sched.algorithms.bmf_fj import NON_NESTED_CLASSES
            from amr_sched.rf_mars.hetero_fleet import CLASSES
            rows = (*CLASSES, *NON_NESTED_CLASSES) if fleet_mix else CLASSES
        else:
            rows = ({'id': 'navigation_speed_relaxation', 'v_max_mps': max(map(edge_speed, spec.edges), default=1.0)},)
    result = []
    for row in rows:
        if isinstance(row, Mapping):
            r = dict(row)
            r['speed'] = r.get('speed_mps', r.get('v_max_mps'))
            r['id'] = r.get('id', r.get('name'))
        else:
            r = dict(id=row.name, speed=row.speed_mps, footprint=row.footprint, dock_s=row.dock_s,
                     compatible=row.compatible, payload=row.capacity)
        if not r['id'] or r['speed'] is None or not isfinite(r['speed']) or r['speed'] <= 0:
            raise ValueError('Vehicle profiles require IDs and positive finite speeds')
        if fleet_mix is None or fleet_mix.get(r['id'], 0) > 0:
            r['count'] = None if fleet_mix is None else fleet_mix[r['id']]
            result.append(r)
    if fleet_mix is not None and (any(type(n) is not int or n < 0 for n in fleet_mix.values()) or
                                  set(k for k, n in fleet_mix.items() if n) != {r['id'] for r in result}):
        raise ValueError('Fleet mix must contain nonnegative counts for known classes')
    return tuple(result)


class _Paths:
    """Reusable sparse shortest-path oracle, retaining minimum parallel-arc costs."""

    def __init__(self, arcs, vertices, sources):
        self.arcs = arcs
        self.index = {v: i for i, v in enumerate(vertices)}
        self.sources = tuple(dict.fromkeys(sources))
        self.source_index = {v: i for i, v in enumerate(self.sources)}
        n = len(self.index)
        keys = np.array([self.index[a.source] * n + self.index[a.target] for a in arcs], dtype=np.int64)
        unique, self.inverse = np.unique(keys, return_inverse=True)
        self.rows, self.cols = unique // n, unique % n
        self.starts = [self.index[v] for v in self.sources]
        self.resources = defaultdict(list)
        for i, arc in enumerate(arcs):
            for name, value in arc.work:
                if value:
                    self.resources[name].append((i, value))

    def calculate(self, resource=None):
        n = len(self.index)
        min_cost = np.full(len(self.rows), np.inf)
        if resource is None:
            costs = np.array([a.duration for a in self.arcs])
        else:
            costs = np.zeros(len(self.arcs))
            for i, value in self.resources[resource]:
                costs[i] = value
        np.minimum.at(min_cost, self.inverse, costs)
        matrix = csr_matrix((min_cost, (self.rows, self.cols)), shape=(n, n))
        return dijkstra(matrix, indices=self.starts)

    def value(self, mat, a, b):
        return mat[self.source_index[a], self.index[b]]


def _prune(arcs, starts, ends):
    """Remove terminal-free pendant branches, then eliminate unreachable arcs."""
    adj, back, neighbors = defaultdict(set), defaultdict(set), defaultdict(set)
    for a in arcs:
        adj[a.source].add(a.target)
        back[a.target].add(a.source)
        neighbors[a.source].add(a.target)
        neighbors[a.target].add(a.source)
    required = set(starts) | set(ends)
    queue = [v for v in neighbors if len(neighbors[v]) == 1 and v not in required]
    removed = set()
    while queue:
        v = queue.pop()
        removed.add(v)
        for w in neighbors[v]:
            neighbors[w].discard(v)
            if len(neighbors[w]) == 1 and w not in required:
                queue.append(w)
        neighbors[v].clear()

    def reached(graph, roots):
        todo = list(roots)
        seen = set(todo)
        while todo:
            n = todo.pop()
            new = graph[n] - seen - removed
            seen.update(new)
            todo.extend(new)
        return seen

    forward, reverse = reached(adj, starts), reached(back, ends)
    return tuple(a for a in arcs if a.source in forward and a.target in reverse)


@dataclass(frozen=True, slots=True)
class _Commodity:
    arcs: tuple[_Arc, ...]
    start: tuple
    end: tuple
    share: float


def _loaded(network, demand, index, share, dwell, cache):
    eligible = network._eligible(demand)
    key = tuple(c['id'] for c in eligible)
    if key not in cache:
        cache[key] = network.arcs(eligible)
    arcs = cache[key]
    start, end = ('pickup', index), ('dropoff', index)
    sources = tuple(n for n in demand.sources if n in network.nodes)
    targets = tuple(n for n in demand.targets if n in network.nodes)
    # One class must be able to traverse the whole demanded leg. Edge-wise
    # class switching remains an optimistic relaxation in the LP afterwards.
    allowed_pairs = set()
    for cls in eligible:
        cls_key = (cls['id'],)
        if cls_key not in cache:
            cache[cls_key] = network.arcs((cls,))
        adj = defaultdict(set)
        for a in cache[cls_key]:
            adj[a.source].add(a.target)
        for u in sources:
            reachable = _reachable(adj, network.exit(u))
            allowed_pairs.update((u, v) for v in targets if v in reachable or u == v)
    missing = {(u, v) for u, v in product(demand.sources, demand.targets) if (u, v) not in allowed_pairs}
    if not allowed_pairs:
        return None, (), (), missing
    sources = tuple(sorted({u for u, _ in allowed_pairs}))
    targets = tuple(sorted({v for _, v in allowed_pairs}))
    choices_in = tuple(_Arc(start, network.exit(n), *network.dock(n, dwell, eligible)) for n in sources)
    choices_out = tuple(_Arc(n, end, *network.dock(n, dwell, eligible)) for n in targets)
    # For same-node moves the pickup can be followed by the drop-off without transit.
    stationary = tuple(_Arc(network.exit(n), n, 0) for n in set(sources) & set(targets)
                       if network.exit(n) != n)
    subset = _prune(arcs + stationary, tuple(a.target for a in choices_in), targets)
    return _Commodity(subset + choices_in + choices_out, start, end, share), choices_in, choices_out, missing


def _empty_network(network, road, starts, ends, mode):
    park = ('parking_balance',)
    homes = network.parking
    if mode == RETURN:
        return (_prune(road, tuple(network.exit(n) for n in homes), starts) +
                tuple(_Arc(park, network.exit(n), 0) for n in homes),
                _prune(road, ends, homes) + tuple(_Arc(n, park, 0) for n in homes))
    # Allow independent tours ending at a different home while conserving the
    # total parking population. Jobs may also chain directly between docks.
    connectors = tuple(chain((_Arc(n, park, 0) for n in homes),
                             (_Arc(park, network.exit(n), 0) for n in homes)))
    stationary = tuple(_Arc(n, network.exit(n), 0) for n in ends
                       if network.exit(n) in starts and network.exit(n) != n)
    return (_prune(road + connectors + stationary, ends, starts),)


def _work_cuts(commodities, connectors, empties, network, mode):
    paths = []
    for c in commodities:
        vertices = dict.fromkeys(v for a in c.arcs for v in (a.source, a.target))
        path = _Paths(c.arcs, vertices, (c.start,))
        paths.append(path)
    park = ('parking_balance',)
    ends = tuple(sorted({a.source for _, outputs in connectors for a in outputs}))
    starts = tuple(dict.fromkeys(a.target for inputs, _ in connectors for a in inputs))
    if mode == RETURN:
        start_sets, end_sets = ((park,), ends), (starts, (park,))
    else:
        start_sets, end_sets = (ends,), (starts,)
    empty_paths = []
    endpoints = []
    for arcs, sources, targets in zip(empties, start_sets, end_sets):
        vertices = dict.fromkeys((*sources, *targets, *(v for a in arcs for v in (a.source, a.target))))
        path = _Paths(arcs, vertices, sources)
        empty_paths.append(path)
        endpoints.append([path.index[v] for v in targets])
    out_indices = [[empty_paths[-1].source_index[a.source] for a in outs] for _, outs in connectors]
    in_indices = [[empty_paths[0].index[a.target] for a in ins] for ins, _ in connectors]

    def work(resource):
        def costs(path):
            if resource is None or resource in path.resources:
                return path.calculate(resource)
            # Empty-flow callers must still distinguish inaccessible OD pairs.
            return None

        total = 0.0
        for c, path in zip(commodities, paths):
            mat = costs(path)
            if mat is not None:
                total += c.share * path.value(mat, c.start, c.end)
        mats = [costs(p) for p in empty_paths]
        outbound = inbound = 0.0
        if mode == RETURN:
            if mats[0] is not None:
                outward = mats[0][0, :]
                outbound = sum(c.share * np.min(outward[index]) for c, index in zip(commodities, in_indices))
            if mats[1] is not None:
                inward = mats[1][:, empty_paths[1].index[park]]
                inbound = sum(c.share * np.min(inward[index]) for c, index in zip(commodities, out_indices))
        elif mats[0] is not None:
            nearest_pickup = np.min(mats[0][:, endpoints[0]], axis=1)
            nearest_dropoff = np.min(mats[0], axis=0)
            inbound = sum(c.share * np.min(nearest_pickup[index]) for c, index in zip(commodities, out_indices))
            outbound = sum(c.share * np.min(nearest_dropoff[index]) for c, index in zip(commodities, in_indices))
        return float(total + (outbound + inbound if mode == RETURN else max(outbound, inbound)))

    return work(None), {k: work(k) for k in network.capacity}


def _flow_lp(commodities, connectors, empties, network, fleet_n):
    eq_i, eq_j, eq_v, ub_i, ub_j, ub_v = [], [], [], [], [], []
    equations, objective = {}, [1.0]
    resources = {k: i for i, k in enumerate(network.capacity)}
    fleet_row = len(resources)

    def eq(layer, vertex, col, value):
        key = layer, vertex
        row = equations.setdefault(key, len(equations))
        eq_i.append(row)
        eq_j.append(col)
        eq_v.append(value)

    def add_arc(layer, arc):
        col = len(objective)
        objective.append(0.0)
        eq(layer, arc.source, col, 1)
        eq(layer, arc.target, col, -1)
        for name, seconds in arc.work:
            ub_i.append(resources[name])
            ub_j.append(col)
            ub_v.append(seconds)
        if arc.duration:
            ub_i.append(fleet_row)
            ub_j.append(col)
            ub_v.append(arc.duration)
        return col

    empty_back = -len(empties)
    if len(empties) == 2:
        eq(empty_back, ('parking_balance',), 0, -1)
        eq(-1, ('parking_balance',), 0, 1)
    for index, (c, (ins, outs)) in enumerate(zip(commodities, connectors)):
        eq(index, c.start, 0, -c.share)
        eq(index, c.end, 0, c.share)
        pickup, dropoff = set(ins), set(outs)
        for a in c.arcs:
            col = add_arc(index, a)
            if a in pickup:
                eq(empty_back, a.target, col, 1)
            if a in dropoff:
                eq(-1, a.source, col, -1)
    for layer, arcs in enumerate(empties, start=empty_back):
        for a in arcs:
            add_arc(layer, a)
    size = len(objective)
    a_eq = coo_matrix((eq_v, (eq_i, eq_j)), shape=(len(equations), size)).tocsc()
    a_ub = coo_matrix((ub_v, (ub_i, ub_j)), shape=(fleet_row + 1, size)).tocsc()
    bounds = np.r_[np.fromiter(network.capacity.values(), float), fleet_n] * 3600
    started = perf_counter()
    cost = -np.asarray(objective)
    result = linprog(cost, A_ub=a_ub, b_ub=bounds, A_eq=a_eq,
                     b_eq=np.zeros(len(equations)), bounds=(0, None), method='highs')
    if not result.success:
        raise RuntimeError(f'Capacity LP failed ({result.message})')
    if result.x[0] == 0:
        # A zero primal optimum still requires a dual upper certificate below.
        choke = 'empty_flow_balance'
    else:
        choke = (*resources, 'fleet:little_law')[int(np.argmax(-result.ineqlin.marginals * bounds))]
    dual = np.minimum(result.ineqlin.marginals, 0)
    potentials = result.eqlin.marginals
    residual = a_ub.T @ dual + a_eq.T @ potentials - cost
    # Strip circulation in each commodity. Every remaining arc flow is at
    # most mu, since each layer has total supply <= mu. Summing positive
    # dual residuals therefore debits at most mu times that sum. Upward
    # rounding and a dot-product error allowance protect the dual ceiling.
    scale = abs(a_ub).T @ abs(dual) + abs(a_eq).T @ abs(potentials) + abs(cost)
    correction = fsum(np.maximum(residual + scale * (16 * np.finfo(float).eps), 0))
    if correction >= 1:
        raise ArithmeticError('Capacity LP dual could not certify an upper bound')
    dual_bound = fsum(-dual * bounds) / (1 - correction)
    certified = nextafter(dual_bound * (1 + 8 * np.finfo(float).eps), float('inf')) if dual_bound else 0.0
    return certified, choke, perf_counter() - started


class FixedLayoutCapacityAnalyzer:
    """Compute independent structural cuts and a simultaneous sparse flow relaxation."""

    def mandatory_loaded_cuts(self, spec, demands, *, runtime):
        """Certify travel minima and resource-seconds per completed loaded recipe.

        Each leg independently chooses a compatible path and eligible bays.
        Ignore empty moves, clearance padding and steady-state flow balance.
        Active traversal seconds alone fit within each shared lock's capacity,
        even over a finite window that ends with carriers away from home.
        """
        network = _Network(spec, _profiles(spec, None, None, runtime), runtime)
        travel, work = [], Counter()
        for demand in demands:
            arcs = network.arcs(network._eligible(demand))
            sources, targets = demand.sources, demand.targets
            vertices = tuple(dict.fromkeys((*network.nodes, *(a.source for a in arcs), *(a.target for a in arcs))))
            paths = _Paths(arcs, vertices, sources)

            def minimum(resource=None):
                matrix = paths.calculate(resource)
                return min(paths.value(matrix, a, b) for a, b in product(sources, targets))

            seconds = minimum()
            if not isfinite(seconds):
                raise ValueError('No graph path in the mandatory loaded production recipe')
            travel.append(seconds)
            for resource in paths.resources:
                if resource.startswith(('conflict:', 'group:', 'opposing:')):
                    work[resource] += demand.weight * minimum(resource)
        return tuple(travel), {r: (network.capacity[r], seconds) for r, seconds in sorted(work.items()) if seconds > 0}

    def analyze(self, spec, *, fleet_size=None, fleet_mix=None, vehicle_profiles=None, demand_profile=None,
                od_demands=None, authority_level=OptimizationAuthority.A0_FIXED_STRICT, policy_family=None,
                chaining_mode=CHAIN, min_dock_service_s=1.0, bay_capacities=None, jobs_per_wagon=None,
                working_hours=(8, 16, 24), reference_throughputs=(), online_throughput=None, runtime=None,
                finite_horizon_s=None, l_replayed_jph=None, solver_bound_scope='analytical_calendar_ub',
                open_initial_inventory=False):
        """For a finite RETURN window, declare open inventory if any carrier starts off home.

        Stationary values remain comparison references in an open window. The finite
        bound only imports them when their work and inventory assumptions apply.
        """
        if open_initial_inventory and finite_horizon_s is None:
            raise ValueError('Open initial inventory requires a finite observation window')
        started = perf_counter()
        if finite_horizon_s is not None and (type(finite_horizon_s) is not int or finite_horizon_s < 1 or runtime is None):
            raise ValueError('Finite-window certification requires an integer horizon and the effective runtime calendar')
        if chaining_mode not in {RETURN, CHAIN}:
            raise ValueError('Unknown chaining mode')
        family = policy_family or ('return_to_parking' if chaining_mode == RETURN else 'all_feasible_schedules')
        if (chaining_mode == RETURN) != (family == 'return_to_parking'):
            raise ValueError('Parking work requires the declared return_to_parking policy family')
        dwell = float(min_dock_service_s)
        if not isfinite(dwell) or dwell <= 0:
            raise ValueError('Minimum dock service time must be finite and positive per pickup/drop-off')
        profile = demand_profile or ('explicit_weighted_od' if od_demands is not None else (
            BOM if any('bay_ids' in s for s in spec.stations) or any(
                'trips_per_wagon' in r for r in spec.runtime_bundle.get('material_routes', ())) else UNIFORM))
        if od_demands is None:
            demands, authored_q = _demands(spec, profile)
            jobs_per_wagon = jobs_per_wagon if jobs_per_wagon is not None else authored_q
        elif isinstance(od_demands, Mapping):
            demands = tuple(ODDemand(a, b, w) for (a, b), w in od_demands.items())
        else:
            demands = tuple(od_demands)
        if not demands or any(not isfinite(d.weight) or d.weight <= 0 or not d.sources or not d.targets for d in demands):
            raise ValueError('Supply at least one OD demand with finite positive weight and endpoints')
        if profile == UNIFORM and len({d.weight for d in demands}) != 1:
            raise ValueError('Uniform benchmark OD weights must match')
        profiles = _profiles(spec, fleet_mix, vehicle_profiles, runtime)
        declared_n = sum(c['count'] or 0 for c in profiles)
        fleet_n = (declared_n or 20) if fleet_size is None else fleet_size
        if type(fleet_n) is not int or fleet_n < 1 or ((fleet_mix is not None or runtime is not None) and declared_n != fleet_n):
            raise ValueError('Fleet size must be positive and match explicit class counts')
        mix = (tuple(sorted((c['id'], c['count']) for c in profiles)) if declared_n else
               (('unspecified_mix_fastest_compatible_relaxation', fleet_n),))
        scope = CapacityScope(spec.scenario_id, OptimizationAuthority(authority_level), profile, mix, family,
                              chaining_mode, open_initial_inventory)
        network = _Network(spec, profiles, runtime)
        total = sum(d.weight for d in demands)
        if not isfinite(total):
            raise ValueError('Total demand weight must be finite')
        commodities, connectors, missing = [], [], set()
        unmet = 0.0
        arc_cache = {}
        for i, demand in enumerate(demands):
            c, ins, outs, unreachable = _loaded(network, demand, i, demand.weight / total, dwell,
                                                cache=arc_cache)
            missing.update(unreachable)
            if c is None:
                unmet += demand.weight
            else:
                commodities.append(c)
                connectors.append((ins, outs))
        assumptions = ['Fastest compatible speed per edge, optimistic class switching in resource relaxations',
                       'U2 uses an outward-corrected flow-LP dual ceiling and independent structural, fleet and bay cuts',
                       'Empty flows may exchange vehicle identities and balance freely among declared parking vertices',
                       'Throughput evidence must use the same mix and include resource work inside the observation window']
        if open_initial_inventory:
            assumptions.append('Open initial inventory: stationary bounds are reference values only')
        if runtime is not None:
            assumptions.append('Uses the supplied runtime topology and effective calendar; authored clearance and berth certification are separate')
        if runtime is None:
            assumptions.append('Uses authored full-group traffic locks and unit lane capacities for geometry-only edges')
        if chaining_mode == RETURN and not network.parking:
            assumptions.append('No authored or explicitly supplied parking access vertices')
        feasible = unmet == 0 and (chaining_mode != RETURN or bool(network.parking))
        u1 = u2 = 0.0
        binding = cut_resource = None
        cycle = little = flow = bay = None
        solver_s = 0.0
        if feasible:
            road = network.arcs(profiles)
            starts = tuple(dict.fromkeys(a.target for ins, _ in connectors for a in ins))
            ends = tuple(dict.fromkeys(a.source for _, outs in connectors for a in outs))
            empties = _empty_network(network, road, starts, ends, chaining_mode)
            cycle, cuts = _work_cuts(commodities, connectors, empties, network, chaining_mode)
            feasible = isfinite(cycle)
            if feasible:
                positive = {r: 3600 * network.capacity[r] / seconds for r, seconds in cuts.items() if seconds > 0}
                dock_work = sum(c.share * (min(a.duration for a in ins) + min(a.duration for a in outs))
                                for c, (ins, outs) in zip(commodities, connectors))
                dock_capacity = sum(c for r, c in network.capacity.items() if r.startswith('dock:'))
                positive['dock:aggregate'] = 3600 * dock_capacity / dock_work
                cut_resource = min(positive, key=positive.get)
                u1 = positive[cut_resource]
                little = 3600 * fleet_n / cycle
                flow, binding, solver_s = _flow_lp(commodities, connectors, empties, network, fleet_n)
                if min(u1, little) < flow and abs(min(u1, little) - flow) > 1e-7:
                    binding = cut_resource if u1 <= little else 'fleet:little_law'
                if profile == BOM and bay_capacities:
                    if jobs_per_wagon is None or not isfinite(jobs_per_wagon) or jobs_per_wagon <= 0:
                        raise ValueError('Production bay cuts require transports per wagon')
                    curves = {}
                    for name, (slots, work_s_per_wagon) in bay_capacities.items():
                        if any(not isfinite(x) or x <= 0 for x in (slots, work_s_per_wagon)):
                            raise ValueError('Production bays require positive capacity and mandatory seconds per wagon')
                        curves[f'production_bay:{name}'] = slots * 3600 * jobs_per_wagon / work_s_per_wagon
                    choke = min(curves, key=curves.get)
                    bay = curves[choke]
                    if bay < flow:
                        binding = choke
                u2 = min(u1, little, flow, bay if bay is not None else float('inf'))
                feasible = u2 > 0
            else:
                cycle = None
                binding = 'empty_flow_balance'
        if not (isfinite(u2) and u1 >= u2 - 1e-9):
            raise ValueError('U2 exceeded certified structural bound U1')
        lower = tuple(reference_throughputs)
        if finite_horizon_s is None and any(not isfinite(value) or not 0 <= value <= u2 + 1e-9
               for value in (*lower, *((online_throughput,) if online_throughput is not None else ()))):
            raise ValueError('Lower bound is negative, non-finite, or inverts the certified upper bound')
        # An observed feasible schedule is itself eligible for best-known L1.
        l1 = max((*lower, *((online_throughput,) if online_throughput is not None else ())), default=None)
        gap = ((u2 - online_throughput) / u2
               if u2 and online_throughput is not None and not open_initial_inventory else None)
        daily = {h: daily_wagon_feasibility(u2, h, jobs_per_wagon) for h in working_hours} if jobs_per_wagon is not None else {}
        certificates = _baseline_certificates(u1, little, flow, bay, chaining_mode, feasible)
        decomposition = None
        if finite_horizon_s is not None:
            finite, same_scope, extra = _finite_certificates(
                runtime, network, demands, finite_horizon_s, fleet_n, chaining_mode, u2, dwell,
                commodities, connectors, feasible, open_initial_inventory)
            certificates += extra
            decomposition = CapacityDecomposition.from_evidence(
                u2, finite, online_throughput, l_replayed_jph, solver_bound_scope, same_scope=same_scope)
        else:
            certificates += _calendar_cut_table()
        return FixedLayoutCapacityReport(scope, feasible, tuple(sorted(missing)), unmet / total, u1, u2, l1,
                                         online_throughput, gap, binding, cut_resource, True, cycle, little, flow,
                                         bay, dwell, jobs_per_wagon, daily, tuple(assumptions), solver_s,
                                         perf_counter() - started, certificates, decomposition)


def _baseline_certificates(u1, little, flow, bay, mode, feasible):
    boundary = ('Closed parking tours or stationary flow balance', 'Declared mix and mandatory service work')
    return (
        BoundCutCertificate('U1_STRUCTURAL_CUT', 'mu * min_work_r <= 3600 * capacity_r', boundary,
                            'Sum disjoint active resource seconds and independently minimize work per OD and leg.',
                            'Two overlapping FOLLOW users fit when their lane admits two simultaneous slots.',
                            u1 if feasible else None, feasible),
        BoundCutCertificate('FLEET_LITTLE_LAW', 'mu * min_cycle_s <= 3600 * fleet', boundary,
                            'Each vehicle performs its mandatory travel and service in disjoint time intervals.',
                            'One open delivery can end away from parking and omit the return leg.', little, little is not None),
        BoundCutCertificate('FLOW_LP_DUAL_CERTIFIED', 'mu <= -y.b/(1-epsilon)', boundary,
                            'Closed or stationary schedules induce flow balance. Strip cycles and bound each arc flow '
                            'by mu to absorb the positive dual residual, using outward rounding.',
                            'A finite open window can spend initial vehicle inventory on one-way deliveries.',
                            flow, flow is not None),
        BoundCutCertificate('PRODUCTION_BAY_CUT', 'mu * bay_work_per_wagon <= 3600 * bays * jobs_per_wagon',
                            ('BOM production objective', 'Mandatory process work completed within the same window per counted wagon'),
                            'Integrate disjoint bay-slot occupancy over the operating window.',
                            'One transport-only job can complete without running any production bay.', bay, bay is not None),
    )


def _calendar_cut_table(gap=None, coupled=None, returns=None, reversal=None):
    return (
        BoundCutCertificate('EXCLUSIVE_GAP_CONSERVATION', 'sum(active durations) + (k-1)*gap <= H for k >= 1',
                            ('Effective exclusive single-capacity lane', 'Uniform one-second padding',
                             'Every re-entry within a bundle has a positive node transition',
                             'No dock aliases the resource or trims a traversal before its gap expires'),
                            'Different bundles reserve disjoint padded claims. Within a bundle, at least one node '
                            'second separates traversals on this lane even when touching claims merge. Only the '
                            'last traversal can place its padding outside the window.',
                            'Two six-second FOLLOW traversals starting two seconds apart share the lane.',
                            gap, gap is not None),
        BoundCutCertificate('EXCLUSIVE_DOCK_LOCK_COUPLING', 'loaded_work_r + mandatory_dock_work_r <= H',
                            ('Capacity-one service dock', 'The same exclusive key occurs in effective resources() '
                             'for the dock and the arc'),
                            'A positive dock service step and an arc traversal both debit the same calendar lock. '
                            'Across bundles the claims exclude each other, and within a bundle steps are sequential.',
                            'A dock service and a transit elsewhere can run together when their locks are separate.',
                            coupled, coupled is not None),
        BoundCutCertificate('RETURN_TO_PARKING_LOCK_WORK', 'loaded_work_r + work_to_and_from_parking_r <= H * capacity_r',
                            ('return_to_parking only', 'Each counted pickup starts a parking tour and the tour '
                             'returns to parking within H'),
                            'Every counted tour has both empty legs. Sum their independent minimum resource costs.',
                            'Two opposite jobs can chain directly at their common dock and omit the intermediate return.',
                            returns, returns is not None),
        BoundCutCertificate('FINITE_WINDOW_BUFFER_REVERSAL', 'active_bridge_work + K_min * 1s <= H',
                            ('One exclusive one-second-clearance bridge in the undirected projection',
                             'Finite side storage B and mandatory loaded crossings in both directions'),
                            'A unidirectional block moves a distinct vehicle across the only cut on each crossing. '
                            'At most B can cross before an opposite traversal. Thus K_min is at least '
                            'ceil(n_plus/B) + ceil(n_minus/B) - 1, and each change uses a distinct clearance second.',
                            'Two vehicles can cross out in one block and back in one block with a single reversal.',
                            reversal, reversal is not None),
    )


def _loaded_work(commodities, cost):
    """Weighted independent mandatory loaded/service work, with no empty balance."""
    work = 0.0
    for commodity in commodities:
        arcs = tuple(replace(a, work=(('work', cost(a)),)) for a in commodity.arcs)
        vertices = dict.fromkeys(v for a in arcs for v in (a.source, a.target))
        path = _Paths(arcs, vertices, (commodity.start,))
        work += commodity.share * path.value(path.calculate('work'), commodity.start, commodity.end)
    return work


def _finite_certificates(runtime, network, demands, horizon, fleet, mode, u2, dwell,
                         commodities, connectors, baseline_feasible, open_initial_inventory):
    from .map_maturity import dock_ids

    calendar = runtime.calendar
    if any(int(d.weight) != d.weight for d in demands):
        raise ValueError('Finite-window certificates require positive integer OD recipe counts')
    if dwell > min(p['dock_s'] for p in network.profiles):
        raise ValueError('Requested docking lower bound exceeds the guaranteed runtime service')
    if len(commodities) != len(demands):
        return 0.0, not open_initial_inventory, _calendar_cut_table()
    recipe = int(sum(d.weight for d in demands))
    units = recipe * 3600 / horizon
    home_closed = mode == RETURN and not open_initial_inventory
    balance = Counter()
    fixed = all(len(d.sources) == len(d.targets) == 1 for d in demands)
    if fixed:
        for demand in demands:
            balance[demand.sources[0]] += demand.weight
            balance[demand.targets[0]] -= demand.weight
    # The legacy dock row can only be imported when its declared capacity
    # covers the actual single guarded node claim. Finite evidence keeps its
    # own loaded-only flow relaxation even when this equivalence is absent.
    dock_valid = all(v >= 1 for r, v in network.capacity.items() if r.startswith('dock:'))
    same_scope = dock_valid and not open_initial_inventory and (
        home_closed or fixed and all(value == 0 for value in balance.values()))
    park = ('finite_window_free_fleet_boundary',)
    open_empties = (tuple(chain((_Arc(a.source, park, 0) for _, outputs in connectors for a in outputs),
                               (_Arc(park, a.target, 0) for inputs, _ in connectors for a in inputs))),)
    if dock_valid:
        open_flow, _, _ = _flow_lp(commodities, connectors, open_empties, network, fleet)
    else:
        # Discard synthetic dock resource rows. Guarded node rows still cover service.
        original_capacity = network.capacity
        try:
            network.capacity = {key: cap for key, cap in original_capacity.items() if not key.startswith('dock:')}
            reduced = tuple(replace(c, arcs=tuple(replace(a, work=tuple((key, value) for key, value in a.work
                            if key in network.capacity)) for a in c.arcs)) for c in commodities)
            adjusted = tuple((tuple(a for a in c.arcs if a.source == c.start),
                              tuple(a for a in c.arcs if a.target == c.end)) for c in reduced)
            open_flow, _, _ = _flow_lp(reduced, adjusted, open_empties, network, fleet)
        finally:
            network.capacity = original_capacity
    baseline = min(u2, open_flow) if same_scope else open_flow
    finite_cert = BoundCutCertificate('FINITE_LOADED_FLOW_LP', 'mu <= loaded-only flow LP dual ceiling',
                                     ('All selected pickup and delivery steps lie within H',),
                                     'Retain the loaded work and service of a whole number of batches. Drop all '
                                     'empty work and allow either endpoint to exchange inventory with the boundary.',
                                     'One vehicle can finish a one-way job without releasing time to return.',
                                     open_flow, True)
    batch_ceiling = floor(nextafter(baseline / units + 1e-10, float('inf')))
    bounds = []
    all_arcs = runtime.topology.arcs
    lane_arcs = defaultdict(list)
    for arc in all_arcs:
        lane_arcs[arc.resource].append(arc)
    aliases = {key for source in calendar.locks for key, _ in calendar.resources(source) if key != source}
    exclusive_lanes = {lane for lane in lane_arcs if lane.startswith('lane:') and lane not in calendar.follow_meta
                       and lane not in aliases and calendar.resources(lane)[0] == (lane, 1)}
    for lane in sorted(exclusive_lanes):
        work = _loaded_work(commodities, lambda a: a.duration + 1 if any(key == lane for key, _ in a.work) else 0)
        if work:
            bounds.append(floor((horizon + 1) / (work * recipe) + 1e-10) * units)
    gap_bound = min(bounds, default=None)

    dock_locks = defaultdict(set)
    stops = set(dock_ids(runtime._fixed_layout_spec)) | {n for group in runtime.topology.facilities.values() for n in group}
    lane_locks = {key for lane in lane_arcs for key, _ in calendar.resources(lane)
                  if key not in calendar.follow_meta and not key.startswith('follow_gate:')}
    for dock in sorted(stops):
        if dock not in runtime.topology.nodes or runtime.topology.nodes[dock].capacity.slots != 1:
            continue
        if network.stations.get(dock, {}).get('service_capacity', 1) != 1:
            continue
        for key, _ in calendar.resources(f'node:{dock}'):
            if key in lane_locks:
                dock_locks[key].add(f'node:{dock}')
    coupling = []
    for key, nodes in sorted(dock_locks.items()):
        work = _loaded_work(commodities, lambda a: a.duration if any(k == key or k in nodes for k, _ in a.work) else 0)
        if work:
            coupling.append(floor(horizon / (work * recipe) + 1e-10) * units)
    coupled_bound = min(coupling, default=None)

    return_bound = None
    if home_closed and baseline_feasible:
        road = network.arcs(network.profiles)
        starts = tuple(dict.fromkeys(a.target for ins, _ in connectors for a in ins))
        ends = tuple(dict.fromkeys(a.source for _, outs in connectors for a in outs))
        empties = _empty_network(network, road, starts, ends, RETURN)
        _, work = _work_cuts(commodities, connectors, empties, network, RETURN)
        _, loaded_only = _work_cuts(commodities, connectors, open_empties, network, CHAIN)
        return_bound = min((floor(horizon * network.capacity[key] / (seconds * recipe) + 1e-10) * units
                            for key, seconds in work.items() if seconds > loaded_only[key] + 1e-9), default=None)

    reversal = []
    if fixed:
        adjacency = defaultdict(list)
        for arc in all_arcs:
            adjacency[arc.source].append((arc.target, arc.resource))
            adjacency[arc.target].append((arc.source, arc.resource))
        for lane in sorted(exclusive_lanes):
            endpoints = {n for arc in lane_arcs[lane] for n in (arc.source, arc.target)}
            if len(endpoints) != 2:
                continue
            left, right = sorted(endpoints)
            side_l = _reachable_without(adjacency, left, lane)
            if right in side_l:
                continue
            side_r = _reachable_without(adjacency, right, lane)
            plus = sum(int(d.weight) for d in demands if d.sources[0] in side_l and d.targets[0] in side_r)
            minus = sum(int(d.weight) for d in demands if d.sources[0] in side_r and d.targets[0] in side_l)
            if not (plus and minus):
                continue
            # Include in-side travel storage as well as authored node buffers.
            # A vehicle on an internal arc may be between two pockets at reversal.
            storage = []
            for side in (side_l, side_r):
                edges = {a.resource: a.capacity.slots for a in all_arcs if a.source in side and a.target in side}
                storage.append(sum(runtime.topology.nodes[n].capacity.slots for n in side) + sum(edges.values()))
            buffer_capacity = min(fleet, *storage)
            work = _loaded_work(commodities, lambda a: a.duration if any(k == lane for k, _ in a.work) else 0) * recipe
            limit = batch_ceiling
            while limit and work * limit + ceil(limit * plus / buffer_capacity) + ceil(limit * minus / buffer_capacity) - 1 > horizon + 1e-9:
                limit -= 1
            reversal.append(limit * units)
    reversal_bound = min(reversal, default=None)
    table = _calendar_cut_table(gap_bound, coupled_bound, return_bound, reversal_bound)
    # Integerization applies only to the complete recipe-batch objective.
    tight = min(baseline, batch_ceiling * units, *(c.bound_jph for c in table if c.active))
    return tight, same_scope, (finite_cert, *table)


def _reachable_without(adjacency, start, removed):
    settled, queue = {start}, [start]
    while queue:
        for target, resource in adjacency[queue.pop()]:
            if resource != removed and target not in settled:
                settled.add(target)
                queue.append(target)
    return settled
