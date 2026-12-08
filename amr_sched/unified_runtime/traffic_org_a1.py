"""Digest-bound A1 direction restrictions on unchanged fixed-layout paths."""

from collections import defaultdict
from dataclasses import asdict, dataclass, replace

import numpy as np
from scipy.sparse import csr_matrix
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
    if not all(connectivity(spec, disabled).values()):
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

    base = ThreeLayerFingerprint.from_scenario(spec)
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
    candidate = overlay(disabled)
    new = ThreeLayerFingerprint.from_scenario(candidate)
    profiles = spec.runtime_bundle.get('G2', {}).get('vehicle_classes', ())
    width = max((c.get('width_m', 1.) for c in profiles), default=1.)
    length = max((c.get('length_m', c.get('width_m', 1.)) for c in profiles), default=1.)
    decel = min((c.get('a_max_mps2', .3) for c in profiles), default=.3)
    certificate = A1SafetyCertificate(base.traffic_rule_sha256, new.traffic_rule_sha256,
                                      (length, width), (length, width), .05, .1, decel,
                                      'unchanged swept paths and guarded exclusive/clearance admissions')
    audit = AuthorityGuard.verify(A1, base, new, a1_safety_certificate=certificate)
    return TrafficOrganization(candidate, certificate, audit, connectivity(candidate, disabled),
                               dict(connectivity_ok=connectivity_ok, uniform_u2_before=u2_base, uniform_u2_after=u2_current,
                                    mean_dock_stretch=mean_stretch, max_dock_stretch=max_stretch))
