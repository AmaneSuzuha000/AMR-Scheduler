"""Digest-bound A1 direction restrictions on unchanged fixed-layout paths."""

from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import asdict, dataclass, replace
from math import isfinite
from itertools import product
from statistics import fmean, pstdev
from types import SimpleNamespace

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import coo_matrix, csr_matrix
from scipy.sparse.csgraph import dijkstra

from amr_sched.rf_mars.hetero_fleet import CLASSES

from .authority import (A1SafetyCertificate, AuthorityGuard, OptimizationAuthority,
                        ThreeLayerFingerprint, compute_dynamic_safety_margin)
from .map_maturity import authored_wait_nodes, directed_adjacency, dock_ids, edge_eligible, edge_length, edge_speed
from .six_graph_validator import _reachable

A1 = OptimizationAuthority.A1_FIXED_TRAFFIC_ORG
OVERLAY = 'fixed_layout_a1'


def arc_id(edge):
    return edge.get('id', edge.get('edge_id'))


def allowed_edges(spec):
    disabled = set(spec.runtime_bundle.get(OVERLAY, {}).get('disabled_arcs', ()))
    return tuple(e for e in spec.edges if arc_id(e) not in disabled)


def connectivity(spec, disabled=()):
    """Check forward and backward reachability independently for every class/state."""
    terminals = set(dock_ids(spec)) | {n['id'] for n in authored_wait_nodes(spec)}
    terminals.update(n['id'] for n in spec.nodes if 'parking_charging_approach_' in n['id'])
    classes = spec.runtime_bundle.get('G2', {}).get('vehicle_classes') or (
        tuple(dict(id=c.name, footprint=c.footprint) for c in CLASSES))
    blocked = set(disabled)
    clearance = spec.runtime_bundle.get('G1', {}).get('clearance_each_side_m', 0)
    result = {}
    for cls in classes:
        cid = cls['id']
        for state in ('empty', 'loaded'):
            adjacent = directed_adjacency(spec, lambda e: (
                arc_id(e) not in blocked and edge_eligible(e, cls, state, side_clearance=clearance)))
            reverse = defaultdict(set)
            for source, targets in adjacent.items():
                for target in targets:
                    reverse[target].add(source)
            if terminals:
                root = min(terminals)
                result[cid, state] = terminals <= _reachable(adjacent, root) & _reachable(reverse, root)
            else:
                result[cid, state] = False
    return result


def _cycles_and_bridges(pairs):
    neighbors = defaultdict(set)
    for a, b in pairs:
        neighbors[a].add(b)
        neighbors[b].add(a)
    seen, bridges, cycles = {}, set(), []

    def visit(u, parent):
        seen[u] = low = len(seen)
        parents[u] = parent
        for v in sorted(neighbors[u]):
            if v == parent:
                continue
            if v not in seen:
                descend = visit(v, u)
                low = min(low, descend)
                if descend > seen[u]:
                    bridges.add(tuple(sorted((u, v))))
            elif seen[v] < seen[u]:
                low = min(low, seen[v])
                walk = [u]
                while walk[-1] != v:
                    walk.append(parents[walk[-1]])
                cycles.append(tuple(walk))
        return low

    parents = {}
    for root in sorted(neighbors):
        if root not in seen:
            visit(root, None)
    return cycles, bridges


def verify_overlay(spec, overlay, cert):
    """Verify monotone direction restrictions and topology of phase-controlled bridges."""
    if set(overlay) != {'disabled_arcs', 'phase_bridges'}:
        raise PermissionError('Invalid A1 fixed-layout overlay')
    disabled = overlay['disabled_arcs']
    by_id = {arc_id(e): e for e in spec.edges}
    pairs = {(e['source'], e['target']) for e in spec.edges}
    if len(set(disabled)) != len(disabled) or any(
            key not in by_id or by_id[key].get('two_way') or
            (by_id[key]['target'], by_id[key]['source']) not in pairs for key in disabled):
        raise PermissionError('A1 requires authored paired directions')
    if cert.evidence_ref == _V2_EVIDENCE:
        enabled = {(e['source'], e['target'], _physical_path(e)) for e in spec.edges
                   if arc_id(e) not in disabled and not (e.get('two_way') or e.get('one_way'))}
        if any(by_id[key].get('one_way') or
               (by_id[key]['target'], by_id[key]['source'], _physical_path(by_id[key])) not in enabled
               for key in disabled):
            raise PermissionError('A1_v2 requires an enabled reverse arc on each restricted physical path')
    reachable = (_v2_connectivity(spec, disabled, _v2_profiles(spec))
                 if cert.evidence_ref == _V2_EVIDENCE else connectivity(spec, disabled))
    if not all(reachable.values()):
        raise PermissionError('A1 would break class/load-state terminal reachability')
    _, bridges = _cycles_and_bridges({tuple(sorted(p)) for p in pairs})
    if any(tuple(p) not in bridges or not all(d in pairs for d in (tuple(p), tuple(reversed(p))))
           for p in overlay['phase_bridges']):
        raise PermissionError('A1 clearance phases require bidirectional bridges')
    margins = [compute_dynamic_safety_margin(cert.ego_footprint, cert.obs_footprint, cert.localization_err_m,
                                            cert.control_latency_s, edge_speed(e), cert.decel_mps2)
               for e in spec.edges if arc_id(e) in disabled or
               tuple(sorted((e['source'], e['target']))) in overlay['phase_bridges']]
    # Restricting direction and alternating the existing exclusive gate preserve
    # the authored swept envelope. No claim of passing clearance is made here.
    return max(margins, default=None)


@dataclass(frozen=True)
class TrafficOrganization:
    spec: object
    certificate: A1SafetyCertificate
    audit: object
    connectivity: dict
    capacity_gate: dict

    def telemetry(self):
        overlay = self.spec.runtime_bundle.get(OVERLAY, {})
        return dict(disabled_arc_count=len(overlay.get('disabled_arcs', ())),
                    phase_bridge_count=len(overlay.get('phase_bridges', ())),
                    connectivity={f'{cid}/{state}': ok for (cid, state), ok in self.connectivity.items()},
                    dynamic_clearance_m=self.audit.dynamic_clearance_m,
                    certificate=asdict(self.certificate), **self.capacity_gate)


def _dock_distances(spec, disabled=()):
    nodes = {n['id']: n for n in spec.nodes}
    index = {n: i for i, n in enumerate(nodes)}
    docks = [index[n] for n in dock_ids(spec)]
    blocked = set(disabled)
    lengths = {}
    for edge in spec.edges:
        if arc_id(edge) in blocked:
            continue
        a, b = index[edge['source']], index[edge['target']]
        length = edge_length(edge, nodes)
        lengths[a, b] = min(lengths.get((a, b), np.inf), length)
        if edge.get('two_way') and not edge.get('one_way'):
            lengths[b, a] = min(lengths.get((b, a), np.inf), length)
    if len(docks) < 2 or not lengths:
        return np.empty(0)
    rows, cols = zip(*lengths)
    graph = csr_matrix((list(lengths.values()), (rows, cols)), shape=(len(nodes), len(nodes)))
    return dijkstra(graph, indices=docks)[:, docks][~np.eye(len(docks), dtype=bool)]


def organize_traffic(spec):
    # Local import: the analyzer consumes allowed_edges from this module.
    from .fixed_layout_capacity import FixedLayoutCapacityAnalyzer, UNIFORM

    directed = defaultdict(list)
    for edge in spec.edges:
        directed[edge['source'], edge['target']].append(edge)
    cycles, bridges = _cycles_and_bridges({tuple(sorted(p)) for p in directed})
    connectivity_ok = all(connectivity(spec).values())
    phase_bridges = tuple(sorted((a, b) for a, b in bridges
                                 if connectivity_ok and (a, b) in directed and (b, a) in directed))

    def overlay(disabled):
        bundle = dict(spec.runtime_bundle)
        if disabled or phase_bridges:
            bundle[OVERLAY] = dict(disabled_arcs=tuple(sorted(disabled)), phase_bridges=phase_bridges)
        return replace(spec, runtime_bundle=bundle)

    analyzer = FixedLayoutCapacityAnalyzer()

    def ceiling(candidate):
        return analyzer.analyze(candidate, demand_profile=UNIFORM).u2_strengthened_math_ub_jph

    distances = _dock_distances(spec)
    u2_base = u2_current = ceiling(spec) if distances.size and np.isfinite(distances).all() else None
    mean_stretch = max_stretch = 1.
    disabled = set()
    if u2_base and connectivity_ok:
        for cycle in sorted(cycles, key=lambda c: (len(c), c)):
            options = []
            for walk in (cycle, cycle[::-1]):
                links = tuple(zip(walk, (*walk[1:], walk[0])))
                if not all((a, b) in directed and (b, a) in directed and
                           all(not e.get('two_way') and arc_id(e) not in disabled for e in directed[a, b])
                           for a, b in links):
                    continue
                proposed = disabled | {arc_id(e) for a, b in links for e in directed[b, a]}
                if proposed == disabled or not all(connectivity(spec, proposed).values()):
                    continue
                changed = _dock_distances(spec, proposed)
                mean_ratio = float(changed.sum() / distances.sum())
                max_ratio = float(np.max(changed / distances))
                if mean_ratio > 1.12 or max_ratio > 2.5:
                    continue
                u2 = ceiling(overlay(proposed))
                if u2 >= max(u2_current, u2_base) - 1e-9:
                    options.append((-u2, mean_ratio, max_ratio, tuple(sorted(proposed))))
            if options:
                negative_u2, mean_stretch, max_stretch, keys = min(options)
                u2_current, disabled = -negative_u2, set(keys)
    return _certify_organization(
        spec, overlay(disabled), disabled,
        dict(connectivity_ok=connectivity_ok, uniform_u2_before=u2_base, uniform_u2_after=u2_current,
             mean_dock_stretch=mean_stretch, max_dock_stretch=max_stretch))


def _certify_organization(spec, candidate, disabled, gate, reachable=None, profiles=None):
    base = ThreeLayerFingerprint.from_scenario(spec)
    new = ThreeLayerFingerprint.from_scenario(candidate)
    if profiles is None:
        profiles = spec.runtime_bundle.get('G2', {}).get('vehicle_classes', ())
    width = max((c.get('width_m', 1.) for c in profiles), default=1.)
    length = max((c.get('length_m', c.get('width_m', 1.)) for c in profiles), default=1.)
    decel = min((c.get('a_max_mps2', .3) for c in profiles), default=.3)
    certificate = A1SafetyCertificate(base.traffic_rule_sha256, new.traffic_rule_sha256,
                                      (length, width), (length, width), .05, .1, decel,
                                      _V2_EVIDENCE if gate.get('a1_version') == 'A1_v2' else
                                      'unchanged swept paths and guarded exclusive/clearance admissions')
    audit = AuthorityGuard.verify(A1, base, new, a1_safety_certificate=certificate)
    return TrafficOrganization(candidate, certificate, audit,
                               connectivity(candidate, disabled) if reachable is None else reachable, gate)


_V2_EVIDENCE = 'A1_v2 unchanged swept paths and guarded exclusive admissions across declared classes and states'
MAX_MEAN_DEMAND_STRETCH = 1.08
MAX_CRITICAL_OD_STRETCH = 1.35
FLOW_TOLERANCE = 1e-8


def _resolve_demands(spec, od_demands):
    from .fixed_layout_capacity import BOM, UNIFORM, ODDemand, _demands

    if od_demands is None:
        authored = any('bay_ids' in s for s in spec.stations) or any(
            'trips_per_wagon' in r for r in spec.runtime_bundle.get('material_routes', ()))
        demands, _ = _demands(spec, BOM if authored else UNIFORM)
    elif isinstance(od_demands, Mapping):
        demands = tuple(ODDemand(a, b, w) for (a, b), w in od_demands.items())
    else:
        demands = tuple(od_demands)
    if any(not d.sources or not d.targets or not isfinite(d.weight) or d.weight <= 0 for d in demands) or (
            not isfinite(sum(d.weight for d in demands))):
        raise ValueError('OD demands require endpoints and positive finite weights')
    return demands


def _v2_profiles(spec):
    from amr_sched.algorithms.bmf_fj import NON_NESTED_CLASSES
    from .custom_map_registry import _profile_speed, _profile_width

    bundle = spec.runtime_bundle
    rows = bundle.get('G2', {}).get('vehicle_classes') or bundle.get('vehicle_profiles')
    if rows:
        return tuple({**row, 'id': row.get('id', row.get('name')), 'speed': _profile_speed(row),
                      **({'width_m': width} if (width := _profile_width(row)) is not None else {})}
                     for row in rows)
    return tuple(dict(id=c.name, speed=c.speed_mps, footprint=c.footprint, compatible=c.compatible,
                      payload=c.capacity) for c in (*CLASSES, *NON_NESTED_CLASSES))


def _declared_wait_vertices(spec, field):
    rows = spec.runtime_bundle.get(field, ())
    return set(rows) if isinstance(rows, Mapping) else {row if isinstance(row, str) else row['node_id'] for row in rows}


def _v2_connectivity(spec, disabled, profiles):
    waits = _declared_wait_vertices(spec, 'parking_nodes') | _declared_wait_vertices(spec, 'safe_wait_nodes')
    nodes = tuple({**n, 'safe_wait': True} if n['id'] in waits else n for n in spec.nodes)
    bundle = dict(spec.runtime_bundle)
    bundle['G2'] = {**bundle.get('G2', {}), 'vehicle_classes': profiles}
    return connectivity(replace(spec, nodes=nodes, runtime_bundle=bundle), disabled)


def _physical_path(edge):
    if 'physical_path_id' in edge:
        return edge['physical_path_id']
    return edge.get('resource', arc_id(edge))


def _eligible_cycle_orientations(spec, profiles):
    """Enumerate simple cycles in the paired physical multigraph, including parallel paths."""
    paths = defaultdict(lambda: defaultdict(list))
    clearance = spec.runtime_bundle.get('G1', {}).get('clearance_each_side_m', 0)
    for edge in spec.edges:
        a, b = edge['source'], edge['target']
        if a != b and not (edge.get('two_way') or edge.get('one_way')) and any(
                edge_eligible(edge, cls, state, side_clearance=clearance)
                for cls in profiles for state in ('loaded', 'empty')):
            paths[min(a, b), max(a, b), _physical_path(edge)][a, b].append(arc_id(edge))
    pairs = {key: directions for key, directions in paths.items() if len(directions) == 2}
    _, bridges = _cycles_and_bridges({key[:2] for key in pairs})
    multiplicity = Counter(key[:2] for key in pairs)
    adjacent = defaultdict(list)
    for key in sorted(pairs):
        a, b, _ = key
        if key[:2] not in bridges or multiplicity[a, b] > 1:
            adjacent[a].append((b, key))
            adjacent[b].append((a, key))

    max_cycles = 4096
    cycles = []
    for root in sorted(adjacent):
        if len(cycles) >= max_cycles:
            break
        stack = [(root, frozenset({root}), ())]
        while stack and len(cycles) < max_cycles:
            node, seen, walk = stack.pop()
            for target, key in reversed(adjacent[node]):
                if target == root and walk and key > walk[0][2] and (len(walk) > 1 or key != walk[0][2]):
                    full_walk = (*walk, (node, target, key))
                    cycles.append(tuple((frozenset(aid for a, b, k in full_walk for aid in pairs[k][a, b]),
                                         frozenset(aid for a, b, k in full_walk for aid in pairs[k][b, a]))
                                        for full_walk in (full_walk, tuple((b, a, k) for a, b, k in full_walk))))
                    if len(cycles) >= max_cycles:
                        break
                elif target > root and target not in seen:
                    stack.append((target, seen | {target}, (*walk, (node, target, key))))
    return tuple(sorted(cycles, key=lambda cycle: (len(cycle[0][0]), sorted(cycle[0][0]), sorted(cycle[0][1]))))


@dataclass(frozen=True)
class _Leg:
    travel_s: float
    distance_m: float
    arcs: tuple


@dataclass
class _BalancedFlow:
    loaded_routes: dict
    empty_routes: dict
    loaded_legs: Counter
    empty_legs: Counter
    loaded_work: Counter
    empty_work: Counter
    trip_times: tuple
    max_vehicle_imbalance: float

    @property
    def work(self):
        return self.loaded_work + self.empty_work


class _DemandPaths:
    """Deterministic class-preserving min-cost circulation of loaded and empty legs."""

    def __init__(self, spec, demands, profiles, network, chaining_mode):
        self.demands = demands
        self.mode = chaining_mode
        nodes = {n['id']: n for n in spec.nodes}
        self.index = {node: i for i, node in enumerate(sorted(nodes))}
        authored_homes = _declared_wait_vertices(spec, 'parking_nodes')
        self.homes = tuple(sorted((set(network.parking) | authored_homes) & nodes.keys()))
        self.pickups = tuple(sorted({a for d in demands for a in d.sources if a in nodes}))
        self.deliveries = tuple(sorted({b for d in demands for b in d.targets if b in nodes}))
        self.graphs = {}
        self.eligible = {}
        clearance = spec.runtime_bundle.get('G1', {}).get('clearance_each_side_m', 0)
        for cls in sorted(profiles, key=lambda c: c['id']):
            cid = cls['id']
            eligible = tuple(i for i, d in enumerate(demands) if cls in network._eligible(d))
            if not eligible:
                continue
            self.eligible[cid] = eligible
            for state in ('empty', 'loaded'):
                arcs = []
                for edge in sorted(spec.edges, key=arc_id):
                    if not edge_eligible(edge, cls, state, side_clearance=clearance):
                        continue
                    a, b = edge['source'], edge['target']
                    if a == b or (state == 'loaded' and (a in self.homes or b in self.homes)):
                        continue
                    length = edge_length(edge, nodes)
                    seconds = length / min(edge_speed(edge), cls['speed'])
                    arcs.append((a, b, length, seconds, (a, b, arc_id(edge))))
                    if edge.get('two_way') and not edge.get('one_way'):
                        arcs.append((b, a, length, seconds, (b, a, arc_id(edge))))
                self.graphs[cid, state] = arcs

    def _routes(self, arcs, disabled, sources, targets):
        selected = {}
        for a, b, length, seconds, key in arcs:
            if key[2] not in disabled:
                pair = self.index[a], self.index[b]
                if pair not in selected or seconds < selected[pair][0]:
                    selected[pair] = seconds, length, key
        rows, cols = zip(*selected) if selected else ((), ())
        size = len(self.index)
        graph = csr_matrix(([leg[0] for leg in selected.values()], (rows, cols)), shape=(size, size))
        times, prev = dijkstra(graph, indices=[self.index[a] for a in sources], return_predecessors=True)
        routes = {}
        for row, a in enumerate(sources):
            for b in targets:
                v = self.index[b]
                travel_s = times[row, v]
                if not isfinite(travel_s):
                    continue
                road, distance = [], 0.
                while v != self.index[a]:
                    u = int(prev[row, v])
                    seconds, length, key = selected[u, v]
                    road.append((key, seconds))
                    distance += length
                    v = u
                routes[a, b] = _Leg(float(travel_s), distance, tuple(reversed(road)))
        return routes

    def measure(self, disabled):
        from .fixed_layout_capacity import RETURN

        loaded, empty, columns = {}, {}, []
        for cid, eligible in self.eligible.items():
            reposition = self._routes(self.graphs[cid, 'empty'], disabled,
                                      tuple(sorted(set(self.homes + self.deliveries))),
                                      tuple(sorted(set(self.homes + self.pickups))))
            empty.update(((cid, a, b), path) for (a, b), path in reposition.items())
            path_by_od = self._routes(self.graphs[cid, 'loaded'], disabled, self.pickups, self.deliveries)
            for i in eligible:
                demand = self.demands[i]
                for a, b in product(sorted(set(demand.sources)), sorted(set(demand.targets))):
                    if (a, b) not in path_by_od:
                        continue
                    homes = tuple(h for h in self.homes if (h, a) in reposition and (b, h) in reposition)
                    if not homes:
                        continue
                    key = i, cid, a, b
                    loaded[key] = path_by_od[a, b]
                    if self.mode == RETURN:
                        for h in homes:
                            columns.append((key, ((cid, h, a), (cid, b, h))))
                    else:
                        columns.append((key, ()))
            if self.mode != RETURN:
                columns.extend((None, ((cid, b, a),)) for b, a in product(self.deliveries, self.pickups)
                               if (b, a) in reposition and b != a)
        if len({key[0] for key in loaded}) != len(self.demands) or not columns:
            return None

        rhs = [d.weight for d in self.demands]
        balance_rows, entries, costs = {}, [], []
        for col, (job, moves) in enumerate(columns):
            costs.append((loaded[job].travel_s if job else 0.) + sum(empty[key].travel_s for key in moves))
            if job:
                entries.append((job[0], col, 1.))
            legs = [job[1:]] if job else []
            for cid, a, b in (*legs, *moves):
                for node, sign in ((a, -1.), (b, 1.)):
                    key = cid, node
                    if key not in balance_rows:
                        balance_rows[key] = len(rhs)
                        rhs.append(0.)
                    entries.append((balance_rows[key], col, sign))
        rows, cols, values = zip(*entries)
        matrix = coo_matrix((values, (rows, cols)), shape=(len(rhs), len(columns))).tocsc()
        solution = linprog(costs, A_eq=matrix, b_eq=rhs, bounds=(0, None), method='highs-ds')
        if not solution.success:
            if solution.status == 2:
                return None
            raise ArithmeticError(f'A1_v2 vehicle-flow LP failed: {solution.message}')
        residual = float(max(abs(matrix @ solution.x - rhs), default=0.))
        if residual > FLOW_TOLERANCE * max(1., sum(d.weight for d in self.demands)):
            raise ArithmeticError('A1_v2 vehicle-flow LP failed conservation')
        loaded_legs, empty_legs, loaded_work, empty_work = (Counter() for _ in range(4))
        trip_times = Counter()
        for (job, moves), weight in zip(columns, solution.x, strict=True):
            if weight <= 0:
                continue
            if job:
                loaded_legs[job] += weight
                trip_times[job[0]] += weight * loaded[job].travel_s
                for key, seconds in loaded[job].arcs:
                    loaded_work[key] += weight * seconds
            for move in moves:
                empty_legs[move] += weight
                for key, seconds in empty[move].arcs:
                    empty_work[key] += weight * seconds
        return _BalancedFlow(loaded, empty, loaded_legs, empty_legs, loaded_work, empty_work,
                             tuple(float(trip_times[i] / d.weight) for i, d in enumerate(self.demands)), residual)

    @staticmethod
    def stretch(before, after):
        def ratios(baseline, candidate, old_legs, new_legs, protect_all=False):
            def ratio(key):
                old, new = baseline[key].distance_m, candidate.get(key)
                return (new.distance_m / old if new else np.inf) if old else 1.

            # Weight each observed plan by its own flow. Protect both endpoint
            # distributions when changing an orientation changes assignments.
            means = [sum(ratio(k) * w for k, w in legs.items()) / sum(legs.values())
                     for legs in (old_legs, new_legs) if legs]
            keys = baseline if protect_all else old_legs.keys() | new_legs.keys()
            return float(max(means, default=1.)), float(max((ratio(k) for k in keys), default=1.))

        load_mean, load_max = ratios(before.loaded_routes, after.loaded_routes, before.loaded_legs,
                                     after.loaded_legs, protect_all=True)
        empty_mean, empty_max = ratios(before.empty_routes, after.empty_routes, before.empty_legs, after.empty_legs)
        return dict(loaded_mean_stretch=load_mean, loaded_max_stretch=load_max,
                    empty_mean_stretch=empty_mean, empty_max_stretch=empty_max,
                    demand_mean_stretch=max(load_mean, empty_mean), max_critical_od_stretch=max(load_max, empty_max))


def _authored_capacity_spec(spec):
    """Project lightweight junction locks into the analyzer's resource vocabulary."""
    from .custom_map_registry import _conflict_members

    bundle = spec.runtime_bundle
    if not ('conflict_locks' in bundle or 'junction_locks' in bundle):
        return spec
    locks, errors = _conflict_members(bundle, {arc_id(e): e for e in spec.edges},
                                      {n['id']: n for n in spec.nodes})
    if errors:
        raise ValueError(', '.join(errors))
    g3 = bundle.get('G3', {})
    rows = tuple(dict(id=key, capacity_resource=f'conflict:junction:{key}', physical_path_ids=tuple(sorted(members)))
                 for key, members in sorted(locks.items()))
    return replace(spec, runtime_bundle={**bundle, 'G3': {**g3, 'conflict_locks':
                   (*g3.get('conflict_locks', ()), *rows)}})


def _lane_resource(edge):
    a, b = sorted((edge['source'], edge['target']))
    path = edge.get('physical_path_id', arc_id(edge))
    return edge.get('resource') or f'lane:{path}:{a}:{b}'


def _arc_resources(spec, runtime, network):
    """Index signed work by actual lane, FOLLOW corridor and authored lock membership."""
    g3 = spec.runtime_bundle.get('G3', {})
    following = defaultdict(set)
    for row in g3.get('resources') or g3.get('headway_following', ()):
        if row.get('lock_mode') in ('headway_following', 'FOLLOW') or row in g3.get('headway_following', ()):
            for path in row['physical_path_ids']:
                following[path].add(f"corridor:{row['id']}")
    runtime_arcs = {(arc.source, arc.target, arc.resource) for arc in runtime.topology.arcs} if runtime else set()
    resources = defaultdict(dict)
    by_pair = defaultdict(lambda: defaultdict(set))
    directions = {}
    for edge in spec.edges:
        a, b = edge['source'], edge['target']
        path = edge.get('physical_path_id', edge.get('resource', arc_id(edge)))
        lane = _lane_resource(edge)
        pairs = ((a, b), (b, a)) if edge.get('two_way') and not edge.get('one_way') else ((a, b),)
        for u, v in pairs:
            key = u, v, arc_id(edge)
            sign = (1 if edge['forward'] == (u == a) else -1) if 'forward' in edge else (1 if u < v else -1)
            names = dict.fromkeys(network.group_work[path])
            names[lane] = None
            names.update(dict.fromkeys(following[path]))
            if edge.get('traffic_rule', edge.get('lock_mode')) == 'FOLLOW':
                names[f'corridor:{path}'] = None
            elif not following[path]:
                by_pair[tuple(sorted((u, v)))][u, v].add((lane, key))
            if (u, v, lane) in runtime_arcs:
                for name, _ in runtime.calendar.resources(lane):
                    names[name] = None
                meta = runtime.calendar.follow_meta.get(lane)
                if meta:
                    names[f"corridor:{meta['group_id']}"] = runtime.calendar.follow_directions.get((lane, u, v))
            directions[key] = sign
            for name, direction in names.items():
                resources[name][key] = sign if direction is None else direction
    # Fixed-layout split lanes can share the runtime's endpoint-direction lock.
    for (a, b), directed in by_pair.items():
        forward, reverse = directed[a, b], directed[b, a]
        if forward and reverse and {lane for lane, _ in forward} != {lane for lane, _ in reverse}:
            resources[f'opposing:{a}:{b}'].update((key, directions[key]) for _, key in forward | reverse)
    return {name: members for name, members in sorted(resources.items()) if len(set(members.values())) == 2}


def _opposition(resources, work):
    result = {}
    for name, members in resources.items():
        seconds = [sum(work[key] for key, sign in members.items() if sign == direction) for direction in (-1, 1)]
        result[name] = float(min(seconds))
    return result


def _runtime_with_directions(runtime, spec, disabled):
    if runtime is None or not disabled:
        return runtime
    closed = {(e['source'], e['target'], _lane_resource(e)) for e in spec.edges if arc_id(e) in disabled}
    enabled = {(e['source'], e['target'], _lane_resource(e)) for e in spec.edges if arc_id(e) not in disabled}
    topology = replace(runtime.topology, arcs=tuple(a for a in runtime.topology.arcs
                                                     if (a.source, a.target, a.resource) not in closed - enabled))
    pairs = {(a.source, a.target) for a in topology.arcs}
    active_opposing = {f'opposing:{a}:{b}' for a, b in pairs if a < b and (b, a) in pairs}
    calendar = runtime.calendar

    def resources(lane):
        return tuple((key, gap) for key, gap in calendar.resources(lane)
                     if not key.startswith('opposing:') or key in active_opposing)

    return SimpleNamespace(topology=topology, agents=runtime.agents, router=runtime.router,
                           minimum_dock_service_s=runtime.minimum_dock_service_s,
                           calendar=SimpleNamespace(resources=resources, follow_meta=calendar.follow_meta))


def _flow_telemetry(plan, opposition, total):
    if plan is None:
        return None
    return dict(loaded_travel_work_s=float(sum(plan.loaded_work.values())),
                empty_travel_work_s=float(sum(plan.empty_work.values())),
                max_vehicle_imbalance=plan.max_vehicle_imbalance,
                opposing_work_s={name: value for name, value in opposition.items() if value > FLOW_TOLERANCE},
                total_opposing_work_s=total)


def organize_traffic_v2(spec, *, od_demands=None, runtime=None, max_mean_demand_stretch=MAX_MEAN_DEMAND_STRETCH,
                        max_critical_od_stretch=MAX_CRITICAL_OD_STRETCH, fleet_size=None, chaining_mode='continuous_chaining',
                        enforce_choke_and_stretch_gates=True):
    """Choose a certified orientation from authored topology and vehicle-conserving OD flow."""
    from .fixed_layout_capacity import CHAIN, RETURN, FixedLayoutCapacityAnalyzer, _Network

    if OVERLAY in spec.runtime_bundle:
        raise ValueError('A1_v2 requires the authored baseline without a traffic overlay')
    if chaining_mode not in (CHAIN, RETURN):
        raise ValueError('Unknown chaining mode')
    for limit in (max_mean_demand_stretch, max_critical_od_stretch):
        if not isfinite(limit) or limit < 1:
            raise ValueError('Stretch limits must be finite and at least one')

    demands = _resolve_demands(spec, od_demands)
    profiles = _v2_profiles(spec)
    capacity_spec = _authored_capacity_spec(spec)
    analyzer = FixedLayoutCapacityAnalyzer()
    profiles_for_capacity = tuple({**c, 'speed_mps': c['speed']} for c in profiles)

    def capacity(candidate, disabled):
        return analyzer.analyze(candidate, od_demands=demands, fleet_size=fleet_size, chaining_mode=chaining_mode,
                                authority_level=A1 if disabled else OptimizationAuthority.A0_FIXED_STRICT,
                                runtime=_runtime_with_directions(runtime, spec, disabled),
                                vehicle_profiles=profiles_for_capacity if runtime is None else None)

    def overlay(parent, disabled):
        if not disabled:
            return parent
        return replace(parent, runtime_bundle={**parent.runtime_bundle, OVERLAY:
                       dict(disabled_arcs=tuple(sorted(disabled)), phase_bridges=())})

    baseline = capacity(capacity_spec, set()) if demands else None
    network = _Network(capacity_spec, profiles, None)
    resources = _arc_resources(capacity_spec, runtime, network)
    # Count equivalent signed resource memberships once in the global relief test.
    signatures = (tuple(sorted(members.items())) for members in resources.values())
    distinct = tuple(dict.fromkeys(tuple((arc, sign * members[0][1]) for arc, sign in members)
                                   for members in signatures))
    distinct_resources = {i: dict(members) for i, members in enumerate(distinct)}
    paths = _DemandPaths(spec, demands, profiles, network, chaining_mode)
    base = paths.measure(set()) if demands else None
    base_opposition = _opposition(resources, base.work) if base else {}
    active = {name for name, value in base_opposition.items() if value > FLOW_TOLERANCE}
    active_arcs = {key[2] for name in active for key in resources[name] if base.work[key] > FLOW_TOLERANCE}
    active_pairs = {tuple(sorted(key[:2])) for name in active for key in resources[name] if key[2] in active_arcs}
    cycles = ()
    reachable = _v2_connectivity(spec, (), profiles)
    binding = baseline.binding_choke if baseline else None
    choke_class = baseline.choke_class if baseline else 'navigation_only'
    guarded_choke = choke_class in {'junction_lock', 'tree_group'} and network.capacity.get(binding, 1) == 1
    binding_members = resources.get(binding, {})
    disabled, rejected, relieved, reasons = frozenset(), [], (), set()
    candidate_reasons = set()
    stretch = dict.fromkeys(('loaded_mean_stretch', 'loaded_max_stretch', 'empty_mean_stretch', 'empty_max_stretch',
                             'demand_mean_stretch', 'max_critical_od_stretch'), 1.)
    u_before = baseline.u2_strengthened_math_ub_jph if baseline else None
    u_after = u_before
    current, current_opposition = base, base_opposition
    total_before = total = sum(_opposition(distinct_resources, base.work).values()) if base else 0.
    if not active:
        reasons.add('no_demand_opposing_resources')
    if not all(reachable.values()):
        reasons.add('baseline_terminal_connectivity')
    if base is None or not baseline.feasible:
        reasons.add('baseline_demand_infeasible')
    if not reasons:
        cycles = _eligible_cycle_orientations(spec, profiles)
        if not cycles:
            reasons.add('no_eligible_physical_path_cycles')

    if not reasons:
        seen = set()
        for cycle in cycles:
            if not any((keep | remove) & active_arcs for keep, remove in cycle):
                continue
            options = []
            for keep, remove in cycle:
                proposed = disabled | remove
                if keep & disabled or proposed == disabled or proposed in seen:
                    continue
                seen.add(proposed)
                checks = _v2_connectivity(spec, proposed, profiles)
                if not all(checks.values()):
                    candidate_reasons.add('class_state_terminal_connectivity')
                    continue
                plan = paths.measure(proposed)
                if plan is None:
                    candidate_reasons.add('candidate_vehicle_flow_infeasible')
                    continue
                metrics = paths.stretch(base, plan)
                opposition = _opposition(resources, plan.work)
                total_after = sum(_opposition(distinct_resources, plan.work).values())
                net_relief = tuple(name for name in sorted(active) if base_opposition[name] - opposition[name] > FLOW_TOLERANCE)
                relocated = tuple(name for name in opposition if opposition[name] - current_opposition[name] > FLOW_TOLERANCE)
                failures = []
                if not net_relief or total_after >= total - FLOW_TOLERANCE:
                    failures.append('no_net_opposing_work_relief')
                if guarded_choke and (not binding_members or
                        sum(plan.work[k] for k in binding_members) >= sum(current.work[k] for k in binding_members) - FLOW_TOLERANCE
                        or opposition.get(binding, 0.) >= current_opposition.get(binding, 0.) - FLOW_TOLERANCE):
                    failures.append('binding_choke_not_relieved')
                mean, worst = metrics['demand_mean_stretch'], metrics['max_critical_od_stretch']
                if mean > max_mean_demand_stretch:
                    failures.append('demand_mean_stretch_exceeded')
                if worst > max_critical_od_stretch:
                    failures.append('critical_od_stretch_exceeded')
                keys = tuple(sorted(proposed))
                if failures and (enforce_choke_and_stretch_gates or 'no_net_opposing_work_relief' in failures):
                    reasons.update(failures)
                    rejected.append(dict(disabled_arcs=keys, rejection_reasons=tuple(failures),
                                         **{k: v if isfinite(v) else None for k, v in metrics.items()},
                                         relocated_opposing_resources=relocated, net_opposing_work_relief_s=total - total_after,
                                         vehicle_flow_after=_flow_telemetry(plan, opposition, total_after)))
                    continue
                report = capacity(overlay(capacity_spec, proposed), proposed)
                if not report.feasible:
                    candidate_reasons.add('candidate_demand_infeasible')
                    continue
                options.append(((total_after, mean, worst, keys), plan, opposition, checks,
                                report.u2_strengthened_math_ub_jph, net_relief, metrics))
            if options:
                rank, current, current_opposition, reachable, u_after, relieved, stretch = min(options, key=lambda x: x[0])
                total, _, _, keys = rank
                disabled = frozenset(keys)
        if not seen:
            candidate_reasons.add('no_eligible_cycle_with_opposing_work')

    times = base.trip_times if base else ()
    gate = dict(a1_version='A1_v2', admitted=bool(disabled), connectivity_ok=all(reachable.values()),
                named_opposing_resources_relieved=relieved, binding_choke_before=binding, choke_class=choke_class,
                opposing_work_edges=tuple(sorted(active_pairs)), eligible_physical_cycle_count=len(cycles),
                vehicle_flow_before=_flow_telemetry(base, base_opposition, total_before),
                vehicle_flow_after=_flow_telemetry(current, current_opposition, total),
                relocated_opposing_resources=tuple(name for name in current_opposition
                    if current_opposition[name] - base_opposition[name] > FLOW_TOLERANCE),
                od_count=len(demands), od_trip_time_cv=pstdev(times) / fmean(times) if times and fmean(times) else 0.,
                **{k: v if isfinite(v) else None for k, v in stretch.items()},
                max_mean_demand_stretch_limit=max_mean_demand_stretch,
                max_critical_od_stretch_limit=max_critical_od_stretch, chaining_mode=chaining_mode,
                enforce_choke_and_stretch_gates=enforce_choke_and_stretch_gates,
                u_tight_before=u_before, u_tight_after=u_after,
                rejection_reasons=tuple(sorted(reasons if disabled else reasons | candidate_reasons)), rejected_candidates=tuple(rejected))
    return _certify_organization(spec, overlay(spec, disabled), disabled, gate, reachable, profiles)
