"""Fixed, pre-deployment rules for traffic organization and dispatch authority."""

from dataclasses import asdict, dataclass
from hashlib import sha256
from inspect import getsource
import json
from math import isfinite, sqrt
from statistics import mean, stdev

from scipy.stats import t

from . import fixed_layout_capacity, map_maturity, traffic_org_a1
from .authority import OptimizationAuthority
from .map_maturity import MapMaturityLevel, certify_map_maturity
from .traffic_org_a1 import (MAX_CRITICAL_OD_STRETCH, MAX_MEAN_DEMAND_STRETCH,
                             _cycles_and_bridges, _resolve_demands, organize_traffic_v2)

A0 = OptimizationAuthority.A0_FIXED_STRICT
A1 = OptimizationAuthority.A1_FIXED_TRAFFIC_ORG
B0 = 'B0'
B4_FAIR = 'B4_Fair'
WP2_STAGE_2A_WINNER = 'S2A_B4_no_greedy_chain'
MIN_CYCLE_RANK = 2
MIN_MULTI_OD = 2
MIN_FLEET_MATURITY = MapMaturityLevel.MV3
CHOKE_EXCLUSIONS = frozenset({'junction_lock', 'tree_group'})


@dataclass(frozen=True, slots=True)
class TopologyFeatures:
    scenario_id: str
    maturity_level: str | None
    authored_fleet_cap: int
    node_count: int
    edge_count: int
    cycle_rank: int
    bridge_count: int
    bridge_ratio: float
    choke_resource: str | None
    choke_class: str
    demand_opposing_edges: int
    od_count: int
    od_trip_time_cv: float
    a1_v2_admitted: bool
    a1_v2_disabled_arcs: tuple[str, ...]
    a1_v2_demand_mean_stretch: float
    a1_v2_max_od_stretch: float
    u2_tight_jph: float | None


@dataclass(frozen=True, slots=True)
class PolicyRecommendation:
    authority_level: OptimizationAuthority
    a1_mode: str | None
    arm_id: str
    rule_id: str
    rationale: dict
    features: TopologyFeatures
    falsification_rule_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class FalsificationCriterion:
    rule_id: str
    selector_rule_ids: tuple[str, ...]
    scope: str
    reference_arms: tuple[str, ...]
    prediction: str
    rejection_conditions: tuple[str, ...]
    relative_l2_advantage_threshold: float | None = None
    starvation_ratio_multiplier: float | None = None
    raw_delivery_ni_margin: float | None = None
    primary_horizon_s: int = 14_400
    holm_alpha: float = .05


FALSIFICATION_TABLE = (
    FalsificationCriterion(
        'F1_MULTI_LOOP_OPPOSING', ('R_LOOP_OPPOSING_A1V2',), 'Admitted multi-loop opposing-demand layouts',
        ('matched_dispatch_A0',), 'A1_v2 reduces reservation wait and preserves or improves L2_kit.',
        ('holm_significant_l2_kit_loss', 'reservation_wait_does_not_decrease')),
    FalsificationCriterion(
        'F2_JUNCTION_OR_TREE_NO_A1', ('R_FAIR_DISPATCH_A0',), 'Junction-lock or tree-group bound layouts',
        ('Ungated_A1_v1', 'Ungated_A1_v2'), 'A0 avoids detour harm and exceeds ungated A1 on L2_kit and deliveries.',
        ('ungated_a1_relative_l2_kit_advantage_at_least_threshold',
          'holm_significant_ungated_delivery_gain_with_l2_kit_non_harm'), relative_l2_advantage_threshold=.05),
    FalsificationCriterion(
        'F3_MULTI_OD_FAIR_DISPATCH', ('R_LOOP_OPPOSING_A1V2', 'R_FAIR_DISPATCH_A0'), 'Multi-OD B4_Fair selections',
        ('B0', 'B4_v211'), 'B4_Fair improves L2_kit, eliminates single-OD starvation, and meets 4 h raw-delivery NI.',
        ('holm_significant_l2_kit_loss', 'starvation_ratio_does_not_decrease_vs_b4_v211',
          'starvation_ratio_worsens_by_more_than_multiplier_vs_b0', 'persistent_single_od_starvation',
          'raw_delivery_noninferiority_failure'),
        starvation_ratio_multiplier=2., raw_delivery_ni_margin=-.03),
)


def select_fixed_layout_policy(spec, *, od_demands=None, fleet_size=None):
    """Select using only the authored graph, declared demand, and planned fleet size."""
    if fleet_size is not None and (type(fleet_size) is not int or fleet_size < 0):
        raise ValueError('Fleet size must be a nonnegative integer')
    maturity = certify_map_maturity(spec, fleet_size=fleet_size or None)
    planned_fleet = maturity.authored_parking_slots if fleet_size is None else fleet_size
    navigation = maturity.level is None or maturity.level < MIN_FLEET_MATURITY or planned_fleet == 0
    links = {tuple(sorted((e['source'], e['target']))) for e in spec.edges if e['source'] != e['target']}
    cycles, bridges = _cycles_and_bridges(links)
    demands = _resolve_demands(spec, od_demands)
    if navigation:
        disabled = ()
        gate = dict(choke_class='navigation_only', demand_mean_stretch=1., max_critical_od_stretch=1.,
                    rejection_reasons=('navigation_only',))
    else:
        org = organize_traffic_v2(spec, od_demands=demands, fleet_size=planned_fleet)
        disabled = org.spec.runtime_bundle.get(traffic_org_a1.OVERLAY, {}).get('disabled_arcs', ())
        gate = org.capacity_gate

    multi_od = len(demands) >= MIN_MULTI_OD
    admitted = bool(disabled and len(cycles) >= MIN_CYCLE_RANK and gate['named_opposing_resources_relieved']
                    and gate['choke_class'] not in CHOKE_EXCLUSIONS
                    and gate['demand_mean_stretch'] <= MAX_MEAN_DEMAND_STRETCH
                    and gate['max_critical_od_stretch'] <= MAX_CRITICAL_OD_STRETCH)
    features = TopologyFeatures(
        spec.scenario_id, maturity.level.name if maturity.level is not None else None, maturity.authored_parking_slots,
        len(spec.nodes), len(spec.edges), len(cycles), len(bridges), len(bridges) / len(links) if links else 0.,
        gate.get('binding_choke_before'), gate['choke_class'], len(gate.get('opposing_work_edges', ())),
        len(demands), gate.get('od_trip_time_cv', 0.), admitted, tuple(disabled), gate['demand_mean_stretch'],
        gate['max_critical_od_stretch'], gate.get('u_tight_after'))
    selector_rejections = ([] if len(cycles) >= MIN_CYCLE_RANK else ['cycle_rank_below_two'])
    if gate['choke_class'] in CHOKE_EXCLUSIONS:
        selector_rejections.append('excluded_binding_choke_class')
    rationale = dict(planned_fleet_size=planned_fleet, maturity_blockers=maturity.blockers_for_next_level,
                     selector_a1_rejection_reasons=tuple(selector_rejections),
                     named_opposing_resources_relieved=gate.get('named_opposing_resources_relieved', ()),
                     a1_v2_capacity_gate=gate)
    criteria = []
    if navigation:
        rule = A0, None, B0, 'R_NAV_ONLY'
    elif admitted:
        rule = A1, 'v2', B4_FAIR if multi_od else B0, 'R_LOOP_OPPOSING_A1V2'
        criteria.append(FALSIFICATION_TABLE[0].rule_id)
    elif multi_od:
        rule = A0, None, B4_FAIR, 'R_FAIR_DISPATCH_A0'
    else:
        rule = A0, None, B0, 'R_SINGLE_OD_B0'
    if not navigation and rule[0] == A0 and features.choke_class in CHOKE_EXCLUSIONS:
        criteria.append(FALSIFICATION_TABLE[1].rule_id)
    if rule[2] == B4_FAIR:
        criteria.append(FALSIFICATION_TABLE[2].rule_id)
    return PolicyRecommendation(*rule, rationale, features, tuple(criteria))


SUPPORTED = 'SUPPORTED'
REJECTED = 'REJECTED'
INSUFFICIENT_EVIDENCE = 'INSUFFICIENT_EVIDENCE'


def _paired_metric(pairs, name, paired_p_value=None):
    values = [(p['arm'].get(name), p['reference'].get(name)) for p in pairs]
    if not values or any(x is None or not isfinite(x) or x < 0 for pair in values for x in pair):
        return None
    left, right = map(mean, zip(*values))
    deltas = [a - b for a, b in values]
    delta = mean(deltas)
    p_value = None
    if len(deltas) >= 2 and paired_p_value is not None:
        p_value = paired_p_value([(p['seed'], a, b) for p, (a, b) in zip(pairs, values, strict=True)])
    elif len(deltas) >= 2:
        deviation = stdev(deltas)
        p_value = float(2 * t.sf(abs(delta) * sqrt(len(deltas)) / deviation, len(deltas) - 1)) if deviation else (
            0. if delta else 1.)
    return dict(arm_mean=left, reference_mean=right, delta=delta, relative_delta=delta / right if right else None,
                n_pairs=len(deltas), p_value=p_value, holm_p_value=None)


def _holm_adjust(metrics):
    ordered = sorted((m for m in metrics if m is not None and m['p_value'] is not None), key=lambda m: m['p_value'])
    adjusted = 0.
    for rank, metric in enumerate(ordered):
        adjusted = min(1., max(adjusted, (len(ordered) - rank) * metric['p_value']))
        metric['holm_p_value'] = adjusted


def _raw_delivery_noninferiority(metric, margin):
    if metric is None:
        return dict(outcome=INSUFFICIENT_EVIDENCE, margin=margin, relative_delta=None)
    passed = metric['arm_mean'] >= metric['reference_mean'] * (1 + margin)
    return dict(outcome='PASSED' if passed else 'FAILED', margin=margin, relative_delta=metric['relative_delta'])


def _persistent_starvation(pairs):
    if not pairs or any(p['arm'].get('starved_od_ids') is None for p in pairs):
        return None
    return tuple(sorted(set.intersection(*(set(p['arm']['starved_od_ids']) for p in pairs)), key=str))


def adjudicate_falsification_table(paired_contrasts, map_summaries, *, paired_p_value=None):
    """Adjudicate registered 4 h blind contrasts using paired seeds within each map.

    Map summaries are keyed by scenario ID and carry the pre-deployment
    falsification_rule_ids and a1_v2_admitted fields. Each contrast identifies
    scenario_id, horizon_s, arm, reference_arm, and pairs. Each pair carries a
    seed and arm/reference metrics (l2_kit_jph, raw_deliveries, reservation_wait_s,
    starvation_ratio, starved_od_ids). Arm names are the registered contrast
    labels, including Frozen_Selector and matched_dispatch_A0.

    The common Holm family covers F1 kit rate, F2 deliveries, and F3 kit rate.
    The development procedure defaults to paired t-tests. A registered blind
    study may supply its paired test via paired_p_value. Observed non-harm requires
    a nonnegative paired mean. Raw NI is a separate descriptive margin check.
    Support requires complete required contrasts and at least two pairs.
    """
    contrasts = {}
    for row in paired_contrasts:
        key = row['scenario_id'], row['horizon_s'], row['arm'], row['reference_arm']
        if key in contrasts or len({p['seed'] for p in row['pairs']}) != len(row['pairs']):
            raise ValueError(f'Duplicate paired contrast or seed for {key}')
        contrasts[key] = row['pairs']
    cases, family = {}, []
    for criterion in FALSIFICATION_TABLE:
        fid = criterion.rule_id
        entries = cases[fid] = []
        for sid, summary in sorted(map_summaries.items()):
            if fid not in summary['falsification_rule_ids'] or (
                    criterion == FALSIFICATION_TABLE[0] and not summary['a1_v2_admitted']):
                continue
            for reference in criterion.reference_arms:
                if criterion == FALSIFICATION_TABLE[0]:
                    arm, ref = 'Frozen_Selector', reference
                elif criterion == FALSIFICATION_TABLE[1]:
                    arm, ref = reference, 'Frozen_Selector'
                else:
                    arm, ref = B4_FAIR, reference
                pairs = contrasts.get((sid, criterion.primary_horizon_s, arm, ref), ())
                kit = _paired_metric(pairs, 'l2_kit_jph', paired_p_value)
                raw = _paired_metric(pairs, 'raw_deliveries', paired_p_value)
                entry = dict(scenario_id=sid, arm=arm, reference_arm=ref, n_pairs=len(pairs),
                             l2_kit=kit, raw_deliveries=raw)
                if criterion == FALSIFICATION_TABLE[0]:
                    entry['reservation_wait'] = _paired_metric(pairs, 'reservation_wait_s', paired_p_value)
                if criterion == FALSIFICATION_TABLE[2]:
                    entry.update(starvation_ratio=_paired_metric(pairs, 'starvation_ratio', paired_p_value),
                                 persistent_starved_od_ids=_persistent_starvation(pairs),
                                 raw_delivery_noninferiority=_raw_delivery_noninferiority(raw, criterion.raw_delivery_ni_margin))
                family.append(raw if criterion == FALSIFICATION_TABLE[1] else kit)
                entries.append(entry)
    _holm_adjust(family)

    results = {}
    for i, criterion in enumerate(FALSIFICATION_TABLE):
        entries = cases[criterion.rule_id]
        for entry in entries:
            reasons, missing = [], []
            kit, raw = entry['l2_kit'], entry['raw_deliveries']
            if entry['n_pairs'] < 2:
                missing.append('at_least_two_paired_seeds_required')
            if kit is None:
                missing.append('missing_l2_kit')
            if i == 0:
                wait = entry['reservation_wait']
                if wait is None:
                    missing.append('missing_reservation_wait')
                elif wait['delta'] >= 0:
                    reasons.append('reservation_wait_does_not_decrease')
            elif i == 1:
                if kit is not None and kit['delta'] > 0 and (
                        not kit['reference_mean'] or kit['delta'] >= criterion.relative_l2_advantage_threshold * kit['reference_mean']):
                    reasons.append('ungated_a1_relative_l2_kit_advantage_at_least_threshold')
                if raw is None:
                    missing.append('missing_raw_deliveries')
                elif (kit is not None and kit['delta'] >= 0 and raw['delta'] > 0 and
                      raw['holm_p_value'] is not None and raw['holm_p_value'] <= criterion.holm_alpha):
                    reasons.append('holm_significant_ungated_delivery_gain_with_l2_kit_non_harm')
            else:
                starvation = entry['starvation_ratio']
                if starvation is None or entry['persistent_starved_od_ids'] is None:
                    missing.append('missing_starvation_evidence')
                if entry['persistent_starved_od_ids']:
                    reasons.append('persistent_single_od_starvation')
                if starvation is not None:
                    if entry['reference_arm'] == 'B4_v211' and starvation['delta'] >= 0:
                        reasons.append('starvation_ratio_does_not_decrease_vs_b4_v211')
                    if entry['reference_arm'] == B0 and starvation['arm_mean'] > (
                            criterion.starvation_ratio_multiplier * starvation['reference_mean']):
                        reasons.append('starvation_ratio_worsens_by_more_than_multiplier_vs_b0')
                ni = entry['raw_delivery_noninferiority']['outcome']
                if ni == 'FAILED':
                    reasons.append('raw_delivery_noninferiority_failure')
                elif ni == INSUFFICIENT_EVIDENCE:
                    missing.append('missing_raw_deliveries')
            if i != 1 and kit is not None:
                significant = kit['holm_p_value'] is not None and kit['holm_p_value'] <= criterion.holm_alpha
                if kit['delta'] < 0 and significant:
                    reasons.append('holm_significant_l2_kit_loss')
                    kit['outcome'] = 'HOLM_INFERIOR'
                elif i == 2 and kit['delta'] < 0:
                    missing.append('l2_kit_non_harm_unresolved')
                    kit['outcome'] = 'INCONCLUSIVE'
                else:
                    kit['outcome'] = ('HOLM_SUPERIOR' if significant and kit['delta'] > 0 else
                                      'NON_HARM_OBSERVED' if kit['delta'] >= 0 else 'NO_HOLM_SIGNIFICANT_LOSS')
            entry.update(rejection_reasons=reasons, missing_evidence=missing,
                         outcome=REJECTED if reasons else INSUFFICIENT_EVIDENCE if missing else SUPPORTED)
        outcome = (REJECTED if any(e['outcome'] == REJECTED for e in entries) else
                   SUPPORTED if entries and all(e['outcome'] == SUPPORTED for e in entries) else INSUFFICIENT_EVIDENCE)
        results[criterion.rule_id] = dict(outcome=outcome, comparisons=entries,
                                         eligible_map_count=len({e['scenario_id'] for e in entries}),
                                         missing_evidence=['no_applicable_maps'] if not entries else [])
        if i == 2:
            raw_ni = [e['raw_delivery_noninferiority'] for e in entries]
            results[criterion.rule_id]['raw_delivery_noninferiority'] = dict(
                passed=sum(e['outcome'] == 'PASSED' for e in raw_ni), failed=sum(e['outcome'] == 'FAILED' for e in raw_ni),
                insufficient=sum(e['outcome'] == INSUFFICIENT_EVIDENCE for e in raw_ni))
    return results


def selector_fingerprint():
    """Seal rule order, implementation, numerical thresholds and falsification records."""
    payload = dict(rules=getsource(select_fixed_layout_policy), adjudicator=getsource(adjudicate_falsification_table),
                   statistical_helpers=[getsource(fn) for fn in (_paired_metric, _holm_adjust,
                                                                 _raw_delivery_noninferiority, _persistent_starvation)],
                   a1_v2=getsource(traffic_org_a1),
                   capacity_analyzer=getsource(fixed_layout_capacity), maturity_analysis=getsource(map_maturity),
                   thresholds=dict(cycle_rank=MIN_CYCLE_RANK, multi_od=MIN_MULTI_OD, maturity=MIN_FLEET_MATURITY.name,
                                   mean_stretch=MAX_MEAN_DEMAND_STRETCH, critical_stretch=MAX_CRITICAL_OD_STRETCH,
                                   excluded_choke_classes=sorted(CHOKE_EXCLUSIONS)),
                   arm_alias={B4_FAIR: WP2_STAGE_2A_WINNER}, falsification=[asdict(row) for row in FALSIFICATION_TABLE])
    return sha256(json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
