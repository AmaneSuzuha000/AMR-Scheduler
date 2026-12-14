"""Deterministic fixed-layout industrial engineering decisions and report export."""

from collections import Counter
from functools import lru_cache
from hashlib import sha256
import json
from math import floor, isfinite
from pathlib import Path
from statistics import mean, pstdev

from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.stats import beta

from amr_sched.algorithms.bmf_fj import NON_NESTED_CLASSES, non_nested_rf_fleet
from amr_sched.algorithms.core_sched_joint import CoReSchedJointConfig
from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS
from amr_sched.rf_mars.kitting_dag import Workload
from amr_sched.rf_mars.simulator import RunConfig

from .authority import OptimizationAuthority
from .custom_map_registry import custom_capacity_view
from .fixed_layout_capacity import BOM, UNIFORM, FixedLayoutCapacityAnalyzer, ODDemand, _demands
from .layout_codesign import _graph_structure
from .map_maturity import HIL_BOUNDARY, MapMaturityLevel, capacity_slots, certify_map_maturity, edge_length
from .scenario_loader import ScenarioSpec, get_scenario_catalog, load_scenario
from .topology_policy_selector import select_fixed_layout_policy
from .traffic_org_a1 import allowed_edges, organize_traffic

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = 'amr.v2130.ie_decision_report.v1'
_PARETO_SUMMARY_SOURCE = 'scenes/benchmarks/v1/evidence/v2140_pareto_envelope.json'
_PARETO_SOURCE = 'experiments/v2140_sota_frontier/p_v2140_blind_confirmation.json'
_PARETO_ARM = 'G5_CoRe_v2'
_PARETO_REFERENCES = ('G2_StrongB0', 'G4_M1_v213')
_PARETO_SAFETY_COUNTERS = {
    'collisions', 'deadlocks', 'cbf_violations', 'commitment_violations',
    'capability_violations', 'exclusive_violations',
}
_VEHICLE_BOM_WEIGHTS = {'Frame_AGV': 1.4, 'Wheelset_AGV': 1.2, 'Universal_Heavy_AGV': 1.6,
                        'Flex_Medium_AGV': 1.1, 'Light_Flat_AGV': 1.0}
_VERIFIED_COST_MODEL_NOTE = (
    'The cost index sums vehicle counts weighted by illustrative relative vehicle BOM weights '
    '(frame 1.4, wheelset 1.2, universal_heavy 1.6, flex_medium 1.1, light_flat 1.0). '
    'The index excludes chargers, facilities including civil works, and spares.'
)
KNEE = CoReSchedJointConfig().single_trunk_fleet_knee
SCREENING_DISCLAIMER = (
    'Ranked fleet sizes are screening candidates ordered using stationary authored-transport upper bounds '
    '(U1/U2/U_tight/Q_max), with fleet size and oversaturation informing the order for candidates whose bound '
    'meets the target. Validate candidates in timed production simulation. The sealed v2.13.0 railway03_slp '
    'panel covered N in {19, 20, 24} with S1_M1_Governor layered on G2_StrongB0. '
    'N=12 and B4_Fair + CoRe-Sched remain outside that panel’s validation scope. '
    'A timed verification badge identifies fleet-size evidence for G5_CoRe_v2 under the conditions '
    'in the verified envelope. The screening rank, topology policy and selected candidate come from '
    'stationary bounds. Use screening-only candidates for further evaluation.'
)


def canonical_sha256(value):
    """Hash the UTF-8 canonical JSON representation of a decision payload."""
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                             allow_nan=False).encode('utf-8')).hexdigest()


def _pareto_scope_matches(data, path):
    scope = dict(authority='A0_FIXED_STRICT', preset='M2-Ext')
    if scope.keys() & data.keys():
        return all(data.get(key) == value for key, value in scope.items())
    # The WP2 writer stores authority and preset in the linked frozen protocol.
    protocol = json.loads(path.with_name('p_v2140_frozen_protocol.spec').read_text(encoding='utf-8'))
    protocol_hash = protocol.pop('protocol_sha256')
    expected = dict(scope, mode='BLIND', scenario='railway03_slp', algorithm_sha256=data['algorithm_sha256'])
    return (protocol_hash == data['protocol_sha256'] == canonical_sha256(protocol)
            and all(protocol.get(key) == value for key, value in expected.items()))


def _zero_safety_counters(counters):
    return (_PARETO_SAFETY_COUNTERS <= counters.keys()
            and all(type(value) is int and value == 0 for value in counters.values()))


def _pareto_means(runs):
    return dict(seed_count=len(runs), mean_completed_wagons=mean(r['completed_wagons'] for r in runs),
                mean_within_3h_rate=mean(r['within_3h_from_arrival_rate'] for r in runs),
                mean_turnaround_min=mean(r['restricted_turnaround_from_arrival_s'] for r in runs) / 60,
                mean_wait_share=mean(r['reservation_wait_share'] for r in runs))


def _vehicle_bom_cost(mix):
    return round(sum(count * _VEHICLE_BOM_WEIGHTS[vehicle] for vehicle, count in mix.items()), 2)


def _load_verified_pareto_envelope(scenario_id, shift_hours, *, artifact_path=None):
    """Read verified steady R1 observations from distilled summary or raw blind confirmation."""
    if scenario_id != 'railway03_slp' or shift_hours != 24:
        return []
    raw_path = Path(artifact_path) if artifact_path is not None else ROOT / _PARETO_SOURCE
    if artifact_path is None and not raw_path.is_file():
        summary_path = ROOT / _PARETO_SUMMARY_SOURCE
        try:
            summary = json.loads(summary_path.read_text(encoding='utf-8'))
            expected_hash = summary.pop('content_sha256')
            if (expected_hash == canonical_sha256(summary)
                    and summary.get('schema') == 'amr.v300.verified_pareto_summary.v1'
                    and summary.get('scenario_id') == scenario_id
                    and summary.get('shift_hours') == shift_hours
                    and isinstance(summary.get('rows'), list)):
                return list(summary['rows'])
        except (OSError, KeyError, TypeError, ValueError):
            return []
        return []
    path = raw_path
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        source_hash = data.pop('content_sha256')
        if (source_hash != canonical_sha256(data) or data['mode'] != 'BLIND' or data['scenario'] != scenario_id
                or data['bound_inversions'] != [] or not _zero_safety_counters(data['safety_totals'])
                or not _pareto_scope_matches(data, path) or not isinstance(data['runs'], list)):
            return []
        groups = {}
        for row in data['runs']:
            if 'safety' in row and not _zero_safety_counters(row['safety']):
                return []
            if row['regime'] != 'R1' or row['shock'] != 'steady' or row['arm'] not in (_PARETO_ARM, *_PARETO_REFERENCES):
                continue
            fleet, arm, seed = row['fleet'], row['arm'], row['seed']
            eligible, completed = row['eligible_wagons'], row['completed_wagons']
            rate, turnaround, wait = (row[key] for key in ('within_3h_from_arrival_rate',
                                                           'restricted_turnaround_from_arrival_s',
                                                           'reservation_wait_share'))
            if (type(fleet) is not int or not 2 <= fleet <= 24 or type(seed) is not int
                    or type(eligible) is not int or type(completed) is not int or not 0 <= completed <= eligible
                    or any(type(value) not in (float, int) or not isfinite(value) for value in (rate, turnaround, wait))
                    or not 0 <= rate <= 1 or turnaround < 0 or not 0 <= wait <= 1):
                return []
            runs = groups.setdefault((fleet, arm), {})
            if seed in runs:
                return []
            runs[seed] = row
    except (OSError, AttributeError, KeyError, OverflowError, TypeError, ValueError):
        return []

    reference_cost = _vehicle_bom_cost(Counter(v.name for v in non_nested_rf_fleet(19)))
    envelope = []
    for (fleet, arm), runs in sorted(groups.items()):
        if arm != _PARETO_ARM:
            continue
        k = sum(row['eligible_wagons'] == row['completed_wagons'] == 50 for row in runs.values())
        n = len(runs)
        reliability = 0.05 ** (1 / n) if k == n else (float(beta.ppf(0.05, k, n - k + 1)) if k else 0.0)
        mix = dict(sorted(Counter(v.name for v in non_nested_rf_fleet(fleet)).items()))
        cost = _vehicle_bom_cost(mix)
        paired = {}
        for reference in _PARETO_REFERENCES:
            other = groups.get((fleet, reference), {})
            matched = [other[seed] for seed, run in runs.items()
                       if seed in other and run.get('panel') == other[seed].get('panel')]
            if matched:
                paired[reference] = _pareto_means(matched)
        envelope.append(dict(fleet_size=fleet, arm=arm, **_pareto_means(runs.values()), paired_arm_means=paired,
                             full_completion_seeds=k, clopper_pearson_95_lb=reliability, class_mix=mix,
                             vehicle_count_delta_vs_n19_pct=round(100.0 * (fleet - 19) / 19, 2),
                             parameterized_cost_index=cost,
                             parameterized_cost_delta_vs_n19_pct=round(100.0 * (cost - reference_cost) / reference_cost, 2),
                             evidence_status='timed_simulation_verified', source_artifact=_PARETO_SOURCE,
                             source_sha256=source_hash))
    return envelope


@lru_cache(maxsize=1)
def _catalog_ids():
    return {name: row['canonical_id'] for row in get_scenario_catalog()
            for name in (row['scenario_id'], *row['aliases'])}


def _resolve(value, registry):
    if isinstance(value, ScenarioSpec):
        return value
    if registry is not None and isinstance(value, str) and value.startswith('custom:'):
        return registry.get_spec(value)
    return load_scenario(_catalog_ids()[value])


def _demand(spec):
    routes = spec.runtime_bundle.get('material_routes', ())
    if any('bay_ids' in s for s in spec.stations) or any('trips_per_wagon' in row for row in routes):
        return BOM, *_demands(spec, BOM)
    if routes:
        by_route = Counter((r['source'], r['target'], r.get('vehicle_class_id')) for r in routes)
        return 'authored_od', tuple(ODDemand(a, b, w, vehicle_class_id=cid)
                                    for (a, b, cid), w in by_route.items()), None
    if pairs := spec.runtime_bundle.get('od_pairs'):
        return 'authored_od', tuple(ODDemand(pair[0], pair[1]) for pair in pairs), None
    return UNIFORM, *_demands(spec, UNIFORM)


def _fleet_mix(n, profiles, demands, workshop):
    if workshop:
        return dict(sorted(Counter(v.name for v in non_nested_rf_fleet(n)).items()))
    weights = Counter()
    for d in demands:
        if d.vehicle_class_id:
            weights[d.vehicle_class_id] += d.weight
    ids = sorted((p['id'] for p in profiles), key=lambda cid: (-weights[cid], cid))
    ids = [cid for cid in ids if weights[cid]] or ids[:1]
    mix = Counter(ids[:n])
    for _ in range(n - sum(mix.values())):
        cid = max(ids, key=lambda key: (weights[key] or 1) / (1 + mix[key]))
        mix[cid] += 1
    return dict(sorted(mix.items()))


def _fits_workshop_parking(spec, n):
    # Match the strict-A0 distributed placement order with both authored limits.
    berths = [[capacity_slots(node), node['capacity'].get('units', 3 * capacity_slots(node)), 0]
              for node in spec.nodes if node.get('kind') == 'staging']
    for vehicle in sorted(non_nested_rf_fleet(n), key=lambda v: -v.footprint):
        berth = min((row for row in berths if row[0] and row[1] >= vehicle.footprint),
                    key=lambda row: row[2], default=None)
        if berth is None:
            return False
        berth[0] -= 1
        berth[1] -= vehicle.footprint
        berth[2] += 1
    return True


def _parking(spec, maturity, workshop):
    if maturity.level is None or maturity.level < MapMaturityLevel.MV3:
        return 0
    cap = min(maturity.authored_parking_slots, spec.runtime_bundle.get('fleet_bounds', {}).get(
        'max_agvs', maturity.authored_parking_slots))
    if workshop:
        return next((n for n in range(cap, 1, -1) if _fits_workshop_parking(spec, n)), 0)
    return cap


def _capacity(report, shift, target, fleet_size, parked):
    tight = report.decomposition.u_tight_jph if report.decomposition else None
    q_max = report.daily_wagons.get(shift) if parked else (0 if report.jobs_per_wagon else None)
    return dict(u1_jph=report.u1_structural_cut_jph, u2_jph=report.u2_strengthened_math_ub_jph,
                u_tight_jph=tight, q_max_wagons_per_shift=q_max, jobs_per_wagon=report.jobs_per_wagon,
                feasible=parked and report.feasible,
                target_feasible_upper_bound=bool(parked and report.feasible and q_max is not None and q_max >= target),
                binding_choke_resource=report.binding_choke, choke_class=report.choke_class,
                unreachable_od_pairs=[list(pair) for pair in report.unreachable_od_pairs],
                fleet_size_for_bound=fleet_size if parked else None,
                bound_scope='stationary_authored_demand' if parked else 'navigation_reference_one_vehicle',
                demand_profile=report.scope.demand_profile)


def _distance_evidence(spec, demands):
    nodes = {node['id']: node for node in spec.nodes}
    index = {name: i for i, name in enumerate(nodes)}
    edges = tuple(allowed_edges(spec))
    links = {}
    for edge in edges:
        a, b = index[edge['source']], index[edge['target']]
        length = edge_length(edge, nodes)
        for arc in ((a, b), (b, a)) if edge.get('two_way') and not edge.get('one_way') else ((a, b),):
            links[arc] = min(length, links.get(arc, length))
    sources, targets = zip(*links) if links else ((), ())
    graph = csr_matrix((list(links.values()), (sources, targets)), shape=(len(nodes), len(nodes)))
    distances = []
    for demand in demands:
        lengths = dijkstra(graph, indices=[index[source] for source in demand.sources], min_only=True)
        distance = min(lengths[index[target]] for target in demand.targets)
        if isfinite(distance):
            distances.append(float(distance))
    cycles, bridges, components = _graph_structure(spec.nodes, edges)
    return (len(bridges) / max(1, cycles + len(nodes) - components),
            pstdev(distances) / mean(distances) if distances and mean(distances) else 0.)


def _station_evidence(spec):
    work = Counter()
    for operation in spec.runtime_bundle.get('G4', {}).get('operations', ()):
        stations = operation.get('station_ids', ())
        if len(stations) == 1 and not stations[0].startswith('transfer::'):
            work[stations[0]] += operation['duration_s']
    bays = {s['id']: len(s['bay_ids']) for s in spec.stations if s.get('bay_ids')}
    return dict(sorted(work.items())), dict(sorted(bays.items()))


def _diagnostics(spec, demands, capacity, target, shift, candidates, single_trunk):
    bridge_ratio, distance_cv = _distance_evidence(spec, demands)
    work, bays = _station_evidence(spec)
    binding = capacity['binding_choke_resource']
    choke_class = capacity['choke_class']
    n = max(candidates, default=0)
    weights = Counter()
    for demand in demands:
        if demand.vehicle_class_id:
            weights[demand.vehicle_class_id] += demand.weight
    rows = [
        ('station_capacity', max(max(work.values(), default=0) * target / (shift * 3600),
                                 1 / min(bays.values()) if bays else 0),
         dict(authored_operation_s_by_station=work, authored_bay_counts=bays, peak_nominal_station_work_s=max(work.values(), default=0)),
         'Check eligible bay calendars, process times, and staffing at the busiest station before adding vehicles.'),
        ('trunk_lock_choke', max(bridge_ratio, .7 if choke_class in {'junction_lock', 'tree_group', 'opposing_corridor'} else 0),
         dict(bridge_ratio=bridge_ratio, binding_choke_resource=binding, choke_class=choke_class,
              single_trunk=single_trunk, reservation_horizon_risk='elevated' if single_trunk else 'topology_dependent'),
         'Inspect reservation lookahead and opposing-direction lock occupancy before increasing trunk releases.'),
        ('fleet_class_scarcity', max((row['class_scarcity_score'] for row in candidates.values()), default=0.),
         dict(authored_loaded_jobs_by_class=dict(sorted(weights.items())), non_nested_model_classes=[v.name for v in NON_NESTED_CLASSES],
              candidate_coverage={str(n): row['coverage'] for n, row in candidates.items()}),
         'Check redundancy for the least-covered load class and verify its end-to-end route permissions.'),
        ('kitting_join_imbalance', distance_cv,
         dict(od_count=len(demands), od_distance_cv=distance_cv, critical_join_sensitive=len(demands) > 1 and distance_cv > .15),
         'Measure the slowest inbound component and stagger releases to reduce critical join starvation.'),
        ('fleet_oversaturation', _oversaturation(n, single_trunk),
         dict(largest_legal_candidate=n, single_trunk_fleet_knee=KNEE, exceeds_knee=single_trunk and n > KNEE,
              mitigation='CoRe-Sched M1 home-berth governor'),
         'Use the CoRe-Sched M1 home-berth governor to defer excess uncommitted tours at authored berths when the trunk saturates.'),
    ]
    return sorted((dict(id=key, score=round(min(1., score), 6), evidence=evidence, recommendation=advice)
                   for key, score, evidence, advice in rows), key=lambda row: (-row['score'], row['id']))


def _oversaturation(n, single_trunk):
    return max(0., (n - .75 * KNEE) / (.5 * KNEE)) if single_trunk else 0.


def _candidate_coverage(mix, demands, workshop):
    if workshop:
        return {component: sum(mix.get(v.name, 0) for v in NON_NESTED_CLASSES if v.permits(component, payload))
                for component, payload in PAYLOAD_UNITS.items()}
    return {cid: mix.get(cid, 0) for cid in sorted({d.vehicle_class_id for d in demands if d.vehicle_class_id})} or mix


def _configuration_order(row):
    if row['target_feasible_upper_bound']:
        return 0, row['oversaturation_score'], row['fleet_size']
    return 1, -(row['q_max_wagons_per_shift'] if row['q_max_wagons_per_shift'] is not None else row['u2_jph']), row['fleet_size']


def _workshop_finite_bound(spec, fleet_size, shift, demands, q, target):
    from .rf_mars_engine import RFMarsEngine

    authority = OptimizationAuthority.A0_FIXED_STRICT
    horizon = shift * 3600
    runtime = RFMarsEngine(spec, Workload(()), RunConfig(fleet_size=fleet_size, horizon_s=horizon),
                           fleet_model='non_nested_5class', fixed_layout_contract=True, authority_level=authority)
    bound = FixedLayoutCapacityAnalyzer().analyze(spec, runtime=runtime, od_demands=demands, jobs_per_wagon=q,
                                                   demand_profile=BOM, authority_level=authority, finite_horizon_s=horizon)
    tight = bound.decomposition.u_tight_jph
    q_max = floor(tight * shift / q + 1e-9)
    return dict(u_tight_jph=tight, u_tight_scope=bound.decomposition.solver_bound_scope,
                q_max_wagons_per_shift=q_max, target_feasible_upper_bound=bound.feasible and q_max >= target)


def analyze_ie_decision(scenario_id_or_spec, *, target_wagons_per_day=50, target_turnaround_min=180.0, shift_hours=24,
                        fleet_candidates=None, authority_level=OptimizationAuthority.A0_FIXED_STRICT,
                        custom_registry=None) -> dict:
    """Screen legal fleet configurations against authored capacity and rank diagnostic risks."""
    if type(target_wagons_per_day) is not int or target_wagons_per_day < 1:
        raise ValueError('target_wagons_per_day must be a positive integer')
    if isinstance(target_turnaround_min, bool) or not isinstance(target_turnaround_min, (int, float)) or not (
            isfinite(target_turnaround_min) and target_turnaround_min > 0):
        raise ValueError('target_turnaround_min must be finite and positive')
    if type(shift_hours) is not int or shift_hours not in (8, 16, 24):
        raise ValueError('shift_hours must be 8, 16, or 24')
    if fleet_candidates is not None:
        fleet_candidates = tuple(fleet_candidates)
        if any(type(n) is not int or n < 1 for n in fleet_candidates):
            raise ValueError('fleet_candidates must contain positive integers')
    authority = OptimizationAuthority(authority_level)
    spec = _resolve(scenario_id_or_spec, custom_registry)
    maturity = certify_map_maturity(spec)
    view, custom_profiles = custom_capacity_view(spec) if spec.asset_origin == 'CUSTOM_UPLOAD' else (spec, None)
    authored_profiles = custom_profiles or view.runtime_bundle.get('G2', {}).get('vehicle_classes', ())
    workshop = not authored_profiles and any('bay_ids' in s for s in spec.stations)
    cap = _parking(spec, maturity, workshop)
    if authority is OptimizationAuthority.A1_FIXED_TRAFFIC_ORG and cap:
        organized = organize_traffic(spec).spec
        view, custom_profiles = custom_capacity_view(organized) if spec.asset_origin == 'CUSTOM_UPLOAD' else (organized, None)
    profile, demands, q = _demand(view)
    single_trunk = len(spec.runtime_bundle.get('G3', {}).get('headway_following', ())) == 1
    if not spec.runtime_bundle.get('G3') and workshop:
        single_trunk = spec.scenario_id == 'Workshop-B'
    analyzer = FixedLayoutCapacityAnalyzer()
    options = dict(demand_profile=profile, od_demands=demands, jobs_per_wagon=q, working_hours=(shift_hours,),
                   authority_level=authority, vehicle_profiles=custom_profiles)
    baseline = analyzer.analyze(view, fleet_size=max(1, cap), **options)
    capacity = _capacity(baseline, shift_hours, target_wagons_per_day, cap, cap > 0)
    requested = sorted(set(fleet_candidates if fleet_candidates is not None else filter(None, (2, 12, 19, 20, 24, 60, 100, cap))))
    legal = [n for n in requested if n <= cap and (not workshop or (n >= 2 and _fits_workshop_parking(spec, n)))]
    evaluated = {}
    for n in legal:
        mix = _fleet_mix(n, authored_profiles, demands, workshop)
        coverage = _candidate_coverage(mix, demands, workshop)
        bound = analyzer.analyze(view, fleet_size=n, fleet_mix=mix or None, **options)
        evaluated[n] = dict(fleet_size=n, class_mix=mix, coverage=coverage,
                            class_scarcity_score=round(1 / (1 + min(coverage.values())), 6) if coverage else 0.,
                            oversaturation_score=min(1., _oversaturation(n, single_trunk)),
                            **_capacity(bound, shift_hours, target_wagons_per_day, n, True))
    ranked = sorted((row for row in evaluated.values() if row['feasible']), key=_configuration_order)
    verified_envelope = _load_verified_pareto_envelope(spec.scenario_id, shift_hours)
    verified_sizes = {row['fleet_size'] for row in verified_envelope}
    production_ready = maturity.level is not None and maturity.level >= MapMaturityLevel.MV5
    for rank, row in enumerate(ranked, 1):
        policy = select_fixed_layout_policy(spec, fleet_size=row['fleet_size'])
        evidence = 'timed_simulation_verified' if row['fleet_size'] in verified_sizes else 'screening_only'
        row.update(rank=rank, evidence_status=evidence,
                   policy=dict(authority_level=policy.authority_level.value, arm_id=policy.arm_id,
                               a1_mode=policy.a1_mode, rule_id=policy.rule_id,
                               enable_core_sched_joint=production_ready and (single_trunk or row['fleet_size'] > KNEE)))
    diagnostics = _diagnostics(view, demands, capacity, target_wagons_per_day, shift_hours, evaluated, single_trunk)
    recommendations = [dict(code=row['id'].upper(), message=row['recommendation']) for row in diagnostics[:2]]
    if not cap:
        code = 'SITE_PARKING_REQUIRED' if not maturity.authored_parking_slots else 'FLEET_MATURITY_REQUIRED'
        message = ('Author and validate site parking berths before fleet deployment.' if code == 'SITE_PARKING_REQUIRED'
                   else 'Resolve the map maturity blockers before fleet deployment.')
        recommendations.insert(0, dict(code=code, message=message))
    elif not ranked:
        recommendations.insert(0, dict(code='NO_FEASIBLE_CONFIGURATION', message='Check candidate sizes and route-class coverage.'))
    if workshop and cap and authority is OptimizationAuthority.A0_FIXED_STRICT:
        capacity.update(_workshop_finite_bound(view, cap, shift_hours, demands, q, target_wagons_per_day))
    report = dict(schema=SCHEMA, scenario_id=spec.scenario_id, asset_sha256=spec.asset_sha256,
                  hardware_boundary=HIL_BOUNDARY, actuation_enabled=False, authority_level=authority.value,
                  targets=dict(target_wagons_per_day=target_wagons_per_day, target_turnaround_min=float(target_turnaround_min),
                               shift_hours=shift_hours, turnaround_status='requires_timed_production_validation'),
                  maturity=dict(level=maturity.level.name if maturity.level is not None else None,
                                authored_parking_slots=maturity.authored_parking_slots, authored_fleet_cap=cap,
                                blockers_for_next_level=list(maturity.blockers_for_next_level), production_ready=production_ready),
                  capacity=capacity, attribution_scope='diagnostic', bottlenecks=diagnostics,
                  recommendation_scope='stationary_transport_upper_bound_screening',
                  screening_disclaimer=SCREENING_DISCLAIMER,
                  verified_pareto_envelope=verified_envelope, verified_cost_model_note=_VERIFIED_COST_MODEL_NOTE,
                  primary_bottleneck=diagnostics[0]['id'], secondary_bottleneck=diagnostics[1]['id'],
                  fleet_candidates=requested, legal_fleet_candidates=legal,
                  infeasible_fleet_candidates=[row for row in evaluated.values() if not row['feasible']],
                  ranked_configurations=ranked, recommended_configuration=ranked[0] if ranked else None,
                  recommendations=recommendations)
    return dict(report, content_sha256=canonical_sha256(report))


def _md(value):
    if value is None:
        return '—'
    if isinstance(value, (list, dict, bool)):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value).replace('|', '&#124;').replace('\r', '').replace('\n', ' ')


def render_ie_decision_markdown(report: dict) -> str:
    """Render the versioned decision report as deterministic, downloadable Markdown."""
    if report['schema'] != SCHEMA:
        raise ValueError('Unsupported IE decision schema')
    lines = [f"# IE Decision Report · {_md(report['scenario_id'])}", '',
             f"**{report['hardware_boundary']}** · `actuation_enabled={_md(report['actuation_enabled'])}`", '',
             f"Schema `{report['schema']}` · SHA-256 `{report['content_sha256']}`", '',
             f"Asset SHA-256 `{report['asset_sha256']}` · Authority `{report['authority_level']}`"]
    for title, key in (('Targets', 'targets'), ('Map maturity', 'maturity'), ('Certified capacity bounds', 'capacity')):
        lines.extend(('', f'## {title}', ''))
        lines.extend(f'- **{name.replace("_", " ")}** {_md(value)}' for name, value in sorted(report[key].items()))
    lines.extend(('', '## Bottleneck attribution', '', f"Scope `{report['attribution_scope']}` · "
                  f"Primary `{report['primary_bottleneck']}` · Secondary `{report['secondary_bottleneck']}`", '',
                  '| Bottleneck | Score | Evidence | Engineering action |', '|---|---:|---|---|'))
    for row in report['bottlenecks']:
        lines.append('| ' + ' | '.join(_md(row[k]) for k in ('id', 'score', 'evidence', 'recommendation')) + ' |')
    lines.extend(('', '## Fleet sizing and topology policy', '', f"Requested sizes {_md(report['fleet_candidates'])}", '',
                  f"Legal sizes {_md(report['legal_fleet_candidates'])}", '',
                  '| Rank | N | Class mix | Coverage | U1 | U2 | U_tight | Q_max | Target within bound | Scarcity | Saturation | Choke | Policy | Evidence |',
                  '|---:|---:|---|---|---:|---:|---:|---:|---|---:|---:|---|---|---|'))
    columns = ('rank', 'fleet_size', 'class_mix', 'coverage', 'u1_jph', 'u2_jph', 'u_tight_jph', 'q_max_wagons_per_shift',
               'target_feasible_upper_bound', 'class_scarcity_score', 'oversaturation_score', 'binding_choke_resource', 'policy')
    for row in report['ranked_configurations']:
        cells = [_md(row[key]) for key in columns]
        cells.append(_md(row.get('evidence_status', 'screening_only')))
        lines.append('| ' + ' | '.join(cells) + ' |')
    selected = report['recommended_configuration']
    lines.extend(('', f"Recommended configuration rank **{selected['rank']}** (N = {selected['fleet_size']})"
                  if selected else 'No feasible fleet configuration.', '',
                  _md(report.get('screening_disclaimer', SCREENING_DISCLAIMER))))
    if envelope := report.get('verified_pareto_envelope'):
        lines.extend(('', '### Verified Timed Production Pareto Envelope', '',
                      'Steady Railway03 SLP R1, 24 h, A0_FIXED_STRICT, M2-Ext, G5_CoRe_v2. '
                      'The reliability bound is the one-sided 95% lower bound for completing all 50 wagons.', '',
                      _md(report.get('verified_cost_model_note', _VERIFIED_COST_MODEL_NOTE)), '',
                      '| N | Seeds | Mean Completed | Mean <= 3h | 95% Rel LB | Mean Turnaround | '
                      'Vehicle Delta vs N=19 | Cost Index Delta | Source SHA-256 |',
                      '|---:|---:|---:|---:|---:|---:|---:|---:|---|'))
        for row in envelope:
            lines.append(f"| {row['fleet_size']} | {row['seed_count']} | {row['mean_completed_wagons']:.2f} | "
                         f"{row['mean_within_3h_rate']:.2%} | {row['clopper_pearson_95_lb']:.2%} | "
                         f"{row['mean_turnaround_min']:.2f} min | {row['vehicle_count_delta_vs_n19_pct']:+.2f}% | "
                         f"{row['parameterized_cost_delta_vs_n19_pct']:+.2f}% | `{_md(row['source_sha256'])}` |")
    if report['infeasible_fleet_candidates']:
        lines.extend(('', '### Candidates excluded by feasibility checks', ''))
        lines.extend(f'- {_md(row)}' for row in report['infeasible_fleet_candidates'])
    lines.extend(('', '## Engineering recommendations', ''))
    lines.extend(f"- **{row['code']}** {_md(row['message'])}" for row in report['recommendations'])
    return '\n'.join((*lines, ''))
