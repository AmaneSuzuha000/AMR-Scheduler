"""WP3 direction gates, executable policy rules, and paired development evidence."""

from dataclasses import FrozenInstanceError, replace
from hashlib import sha256
import json
from inspect import signature

import pytest

from amr_sched.rf_mars.kitting_dag import Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.authority import AuthorityGuard, ThreeLayerFingerprint
from amr_sched.unified_runtime.fixed_layout_capacity import RETURN, FixedLayoutCapacityAnalyzer, ODDemand
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine
from amr_sched.unified_runtime.scenario_loader import ScenarioSpec
from amr_sched.unified_runtime import topology_policy_selector as selector
from amr_sched.unified_runtime.traffic_org_a1 import (
    OVERLAY, _dock_distances, _eligible_cycle_orientations, _v2_profiles, organize_traffic, organize_traffic_v2,
)
from experiments.v2110_fixed_layout_cross_topo.run_p2_p3_fleet_sizing_and_ablation import _observations, digest, scenario
from experiments.v2120_scientific_breakthroughs.run_wp3_topology_selector_dev import (
    ALWAYS, ARMS, DEV_SEEDS, FLEETS, HORIZONS, MAPS, OUTPUT, SELECTOR, diagnostic_audit, engine_options,
)
from experiments.v2120_scientific_breakthroughs.wp4_blind_protocol import algorithm_manifest, stage1_selector_registration


def _motif(detour=1):
    # One opposing-demand triangle and a second, off-demand loop. Long dock
    # approaches let the legacy all-dock metric conceal a single short OD detour.
    positions = dict(a=(20, 30), b=(30, 30), c=(25, 30 + detour), x=(20, 20), y=(19, 25),
                     p=(10, 30), q=(20, 140), r=(20, 270))
    nodes = tuple(dict(id=n, x=x, y=y, kind='dock' if n in 'abqr' else 'parking' if n == 'p' else 'junction')
                  for n, (x, y) in positions.items())
    links = ('ab', 'bc', 'ca', 'ax', 'xy', 'ya', 'ap', 'aq', 'qr')
    edges = tuple(dict(id=a + b, source=a, target=b, physical_path_id=''.join(sorted((a, b))),
                       width_m=3, speed_mps=1, traffic_rule='EXCLUSIVE')
                  for link in links for a, b in (tuple(link), tuple(reversed(link))))
    return ScenarioSpec(scenario_id='opposing-multiloop', bounds_m=(40, 280), nodes=nodes, edges=edges,
                        asset_origin='CUSTOM_UPLOAD', runtime_bundle=dict(
                            vehicle_profiles=[dict(id='standard', radius_m=.4, speed_mps=1.)],
                            parking_nodes={'p': 2}, conflict_locks=[dict(id='parking_lock', node_id='p')]))


def _opposing_demand():
    return (ODDemand('a', 'b', component='brake_valve'), ODDemand('b', 'a', component='brake_valve'))


def test_a1_v1_frozen_digest_and_legacy_runtime_default():
    spec = scenario('unseen_u_depot')
    result = organize_traffic(spec)
    assert result.certificate.baseline_traffic_sha256 == '0a5d397fdd7eacee9d567afa8c9d2a558a25870898791ae2820d7813be589ee0'
    # Reflects authored edge `speed_mps` alignment (fixing v2.11 1.0 m/s fallback).
    assert result.certificate.candidate_traffic_sha256 == '5cd4908b38ec3e120835a1fc533e7979b725011764ecd24c6ba4f8bd492c1677'
    audit = result.telemetry()
    assert audit['dynamic_clearance_m'] > 4.9
    assert (audit['disabled_arc_count'], audit['phase_bridge_count']) == (5, 12)
    assert audit['mean_dock_stretch'] == pytest.approx(1.1)
    assert audit['max_dock_stretch'] == pytest.approx(2.5)
    assert audit['uniform_u2_before'] == pytest.approx(audit['uniform_u2_after'], rel=1e-9)
    engine = RFMarsEngine(spec, Workload(()), RunConfig(fleet_size=2), authority_level=selector.A1,
                          enable_a1_traffic_org=True)
    assert engine.traffic_org_a1_audit == audit


def test_critical_od_stretch_veto_despite_small_mean():
    spec = _motif(detour=6)
    demands = (*_opposing_demand(), ODDemand('q', 'r', 6), ODDemand('r', 'q', 6))
    result = organize_traffic_v2(spec, od_demands=demands, fleet_size=2)
    gate = result.capacity_gate
    assert not gate['admitted'] and OVERLAY not in result.spec.runtime_bundle
    assert 'critical_od_stretch_exceeded' in gate['rejection_reasons']
    before = _dock_distances(spec)
    assert gate['rejected_candidates']
    for candidate in gate['rejected_candidates']:
        assert candidate['demand_mean_stretch'] < 1.08
        assert candidate['max_critical_od_stretch'] > 1.35
        assert _dock_distances(spec, candidate['disabled_arcs']).sum() / before.sum() < 1.12


@pytest.mark.parametrize('fleet', (1, 2))
def test_opposing_cycle_is_admitted_and_passes_hard_authority(fleet):
    spec = _motif()
    result = organize_traffic_v2(spec, od_demands=_opposing_demand(), fleet_size=fleet)
    gate = result.capacity_gate
    assert gate['admitted'] and gate['named_opposing_resources_relieved'] == ('lane:ab:a:b',)
    assert set(result.connectivity) == {('standard', 'empty'), ('standard', 'loaded')}
    assert all(result.connectivity.values())
    assert gate['demand_mean_stretch'] <= 1.08 and gate['max_critical_od_stretch'] <= 1.35
    before, after = (ThreeLayerFingerprint.from_scenario(s) for s in (spec, result.spec))
    audit = AuthorityGuard.verify(selector.A1, before, after, a1_safety_certificate=result.certificate)
    assert audit.allowed and audit.changed_layers == ('traffic_rule',) and audit.dynamic_clearance_m > 0


def test_loaded_and_empty_vehicle_conservation_and_ungated_comparator():
    spec, demand = _motif(detour=6), _opposing_demand()[:1]
    gated = organize_traffic_v2(spec, od_demands=demand, fleet_size=2)
    ungated = organize_traffic_v2(spec, od_demands=demand, fleet_size=2, enforce_choke_and_stretch_gates=False)
    assert not gated.capacity_gate['admitted'] and ungated.audit.allowed and ungated.capacity_gate['admitted']
    for before in (gated.capacity_gate['vehicle_flow_before'], ungated.capacity_gate['vehicle_flow_before']):
        assert before['max_vehicle_imbalance'] == 0
        assert before['loaded_travel_work_s'] == before['empty_travel_work_s'] == 10
        assert before['opposing_work_s'] == {'lane:ab:a:b': 10}
    assert any(c['loaded_max_stretch'] == 1 and c['empty_max_stretch'] > 1.35
               for c in gated.capacity_gate['rejected_candidates'])
    assert ungated.capacity_gate['vehicle_flow_after']['total_opposing_work_s'] == 0
    returned = organize_traffic_v2(_motif(), od_demands=demand, fleet_size=2, chaining_mode=RETURN)
    assert returned.capacity_gate['vehicle_flow_before']['empty_travel_work_s'] == 30


def test_physical_cycles_include_composite_and_parallel_alternatives():
    spec = _motif()
    extra = tuple(dict(id=a + b + '2', source=a, target=b, physical_path_id=path, width_m=3, speed_mps=1)
                  for a, b, path in (('b', 'x', 'bx'), ('x', 'b', 'bx'), ('a', 'b', 'parallel'), ('b', 'a', 'parallel')))
    spec = replace(spec, edges=(*spec.edges, *extra, dict(extra[0], id='lone', physical_path_id='wrong')))
    cycles = _eligible_cycle_orientations(spec, _v2_profiles(spec))
    oriented = {keep for cycle in cycles for keep, _ in cycle}
    assert frozenset({'ac', 'cb', 'bx2', 'xa'}) in oriented
    assert frozenset({'ab2', 'ba'}) in oriented
    assert all('lone' not in keys for keys in oriented)


def test_v211_diagnostics_use_published_demands_and_keep_choke_intact():
    maps = diagnostic_audit()['maps']
    assert set(maps) == {'unseen_u_depot', 'unseen_comb_yard'}
    depot = maps['unseen_u_depot']
    gate = depot['recommendation']['rationale']['a1_v2_capacity_gate']
    assert gate['binding_choke_before'] == 'conflict:junction:lk_U_N1'
    assert 'binding_choke_not_relieved' in gate['rejection_reasons']
    assert 'demand_mean_stretch_exceeded' in gate['rejection_reasons']
    assert depot['ungated_a1_v2']['admitted']
    assert depot['ungated_a1_v2']['demand_mean_stretch'] > 1.08
    assert depot['recommendation']['falsification_rule_ids'] == (selector.FALSIFICATION_TABLE[1].rule_id,
                                                                selector.FALSIFICATION_TABLE[2].rule_id)
    assert all(row['recommendation']['authority_level'] == selector.A0 and
               row['recommendation']['arm_id'] == selector.B4_FAIR and
               not row['recommendation']['features']['a1_v2_admitted'] for row in maps.values())


def test_selector_is_deterministic_analytical_and_sealed(monkeypatch):
    analyze = FixedLayoutCapacityAnalyzer.analyze

    def reject_runtime(*args, **kwargs):
        pytest.fail('selector instantiated a runtime')

    def analyze_authored(self, spec, **kwargs):
        assert kwargs.get('runtime') is None
        assert 'online_throughput' not in kwargs and 'reference_throughputs' not in kwargs
        return analyze(self, spec, **kwargs)

    monkeypatch.setattr(RFMarsEngine, '__init__', reject_runtime)
    monkeypatch.setattr(FixedLayoutCapacityAnalyzer, 'analyze', analyze_authored)
    spec = _motif()
    od = _opposing_demand()
    rec = selector.select_fixed_layout_policy(spec, od_demands=iter(od), fleet_size=2)
    assert rec == selector.select_fixed_layout_policy(spec, od_demands=od, fleet_size=2)
    assert (rec.authority_level, rec.a1_mode, rec.arm_id) == (selector.A1, 'v2', selector.B4_FAIR)
    assert rec.rule_id == 'R_LOOP_OPPOSING_A1V2' and rec.features.cycle_rank == 2
    assert rec.falsification_rule_ids == ('F1_MULTI_LOOP_OPPOSING', 'F3_MULTI_OD_FAIR_DISPATCH')
    assert 'baseline_feasible_l2' not in signature(selector.select_fixed_layout_policy).parameters
    assert selector.select_fixed_layout_policy(spec, od_demands=od, fleet_size=0).rule_id == 'R_NAV_ONLY'
    assert selector.select_fixed_layout_policy(spec, od_demands=od[:1], fleet_size=2).arm_id == selector.B0
    with pytest.raises(FrozenInstanceError):
        rec.features.cycle_rank = 9
    table = selector.FALSIFICATION_TABLE
    assert tuple(row.rule_id for row in table) == ('F1_MULTI_LOOP_OPPOSING', 'F2_JUNCTION_OR_TREE_NO_A1',
                                                   'F3_MULTI_OD_FAIR_DISPATCH')
    assert all(row.rejection_conditions and row.primary_horizon_s == 14_400 and row.holm_alpha == .05 for row in table)
    assert table[1].relative_l2_advantage_threshold == .05
    assert table[2].starvation_ratio_multiplier == 2. and table[2].raw_delivery_ni_margin == -.03
    with pytest.raises(FrozenInstanceError):
        table[0].holm_alpha = .5
    fingerprint = selector.selector_fingerprint()
    assert len(bytes.fromhex(fingerprint)) == sha256().digest_size
    manifest = stage1_selector_registration()
    assert fingerprint == selector.selector_fingerprint() == manifest['selector_sha256']
    assert manifest['dispatch_candidate']['wp2_arm_id'] == 'S2A_B4_no_greedy_chain'
    monkeypatch.setattr(selector, 'FALSIFICATION_TABLE', (replace(table[0], holm_alpha=.1), *table[1:]))
    assert fingerprint != selector.selector_fingerprint()


def test_live_a1_v2_with_b4_fair_and_no_authority_bypass():
    spec, demands = _motif(), _opposing_demand()
    config = RunConfig(seed=10021, fleet_size=2, horizon_s=1200)
    with pytest.raises(PermissionError, match='requires A1_FIXED_TRAFFIC_ORG'):
        RFMarsEngine(spec, Workload(()), config, authority_level=selector.A0, a1_mode='v2', od_demands=demands)
    org = organize_traffic_v2(spec, od_demands=demands, fleet_size=2)
    options = engine_options(selector.A1, 'v2', selector.B4_FAIR)
    with pytest.raises(PermissionError, match='Pre-populated'):
        RFMarsEngine(org.spec, Workload(()), config, od_demands=demands, **options)
    engine = RFMarsEngine(spec, Workload(()), config, od_demands=demands, **options)
    assert engine.traffic_org_a1_audit['a1_version'] == 'A1_v2'
    assert engine._traffic_organization.audit.allowed and not engine.hj_coopt.config.enable_chain_agv_dispatch
    assert engine._dynamic_recovery is not None
    assert org.spec.runtime_bundle[OVERLAY] == engine._fixed_layout_spec.runtime_bundle[OVERLAY]
    assert organize_traffic_v2(spec, od_demands=demands, runtime=RFMarsEngine(
        spec, Workload(()), config, **engine_options(selector.A0, None, selector.B0))).capacity_gate['admitted']
    for demand in demands * 4:
        engine._create_job(demand.component, demand.source, demand.target, 'saturated')
    engine._settle()
    engine._advance_to(config.horizon_s)
    row = _observations(engine, None, ())
    assert row['completed_transports'] > 0 and row['event_time_balance_ok']
    assert row['safety'] and not any(row['safety'].values())


def test_dev_artifact_pairs_runs_and_scoped_bounds():
    artifact = json.loads(OUTPUT.read_text(encoding='utf-8'))
    content_hash = artifact.pop('content_sha256')
    assert digest(artifact) == content_hash
    assert artifact['run_id'] == 'v2120_wp3' and artifact['workers'] == 8
    assert artifact['protocol']['selector_registration']['selector_sha256'] == (
        '094cf0f18b9290b9cbe757af5cee849bb08cf76733b969b3fc8b70e784a5d4cf'
    )
    assert selector.selector_fingerprint() == 'a42aed1399ac9f640c6604a29b9c38a20a53eb11fc45733651f008a72edabfef'
    assert set(artifact['recommendations']) == set(MAPS)
    assert not any(artifact['safety_totals'].values())
    assert artifact['bound_inversions'] == artifact['authority_bypasses'] == 0
    assert len(artifact['runs']) == 156 and len(artifact['falsification_supplemental_runs']) == 24
    audit = artifact['falsification_adjudication']
    assert audit['results'] == json.loads(json.dumps(selector.adjudicate_falsification_table(
        audit['paired_contrasts'], audit['map_summaries'])))
    assert audit['results'][selector.FALSIFICATION_TABLE[0].rule_id]['outcome'] == selector.INSUFFICIENT_EVIDENCE
    assert set(artifact['v211_diagnostic_audit']['maps']).isdisjoint(MAPS)
    keys = set()
    for row in artifact['runs']:
        assert not any(row['safety'].values()) and row['authority_bypasses'] == 0
        case = row['case']
        sid = case['scenario_id']
        key = sid, case['horizon_s'], case['seed'], case['arm']
        assert key not in keys
        keys.add(key)
        if FLEETS[sid]:
            b = row['bounds']
            assert b['u1'] + 1e-9 >= b['u2'] and b['u_tight'] + 1e-9 >= b['l2_kit'] >= b['l2_closed']
            assert row['event_time_balance_ok']
        else:
            assert row['bounds'] is None and row['saturation'] is None and row['navigation']['verified_steps'] > 0
    assert keys == {(sid, h, seed, arm) for sid in MAPS for h in HORIZONS for seed in DEV_SEEDS
                    for arm in (ARMS if FLEETS[sid] else (ALWAYS, SELECTOR))}



def _contrast(arm, reference, *, change=None):
    baseline = dict(l2_kit_jph=100, raw_deliveries=100, reservation_wait_s=20,
                    starvation_ratio=2, starved_od_ids=[])
    return dict(scenario_id='blind_map', horizon_s=14400, arm=arm, reference_arm=reference,
                pairs=[dict(seed=seed, arm={**baseline, **(change or {})}, reference=baseline) for seed in (1, 2, 3)])


@pytest.mark.parametrize('criterion', range(3))
@pytest.mark.parametrize('outcome', [selector.REJECTED, selector.SUPPORTED, selector.INSUFFICIENT_EVIDENCE])
def test_executable_falsification_support_rejection_and_missing_evidence(criterion, outcome):
    rule = selector.FALSIFICATION_TABLE[criterion]
    missing, reject = outcome == selector.INSUFFICIENT_EVIDENCE, outcome == selector.REJECTED
    maps = {'blind_map': dict(falsification_rule_ids=(rule.rule_id,), a1_v2_admitted=not missing)}
    if criterion == 0:
        contrasts = [_contrast('Frozen_Selector', 'matched_dispatch_A0', change={'reservation_wait_s': 20 if reject else 19})]
    elif criterion == 1:
        contrasts = [_contrast('Ungated_A1_v1', 'Frozen_Selector'),
                     _contrast('Ungated_A1_v2', 'Frozen_Selector', change={'l2_kit_jph': 105 if reject else 104})]
    else:
        contrasts = [_contrast('B4_Fair', 'B0', change={'raw_deliveries': 96 if reject else 97}),
                     _contrast('B4_Fair', 'B4_v211', change={'starvation_ratio': 1})]
    result = selector.adjudicate_falsification_table(contrasts[:-1] if missing else contrasts, maps)[rule.rule_id]
    assert result['outcome'] == outcome
    if criterion == 2 and reject:
        assert result['raw_delivery_noninferiority'] == {'passed': 1, 'failed': 1, 'insufficient': 0}


@pytest.mark.parametrize(('criterion', 'arm', 'reference', 'change', 'reason'), [
    (0, 'Frozen_Selector', 'matched_dispatch_A0', {'l2_kit_jph': 99, 'reservation_wait_s': 10},
     'holm_significant_l2_kit_loss'),
    (1, 'Ungated_A1_v1', 'Frozen_Selector', {'raw_deliveries': 101},
     'holm_significant_ungated_delivery_gain_with_l2_kit_non_harm'),
    (2, 'B4_Fair', 'B4_v211', {'starved_od_ids': ['A'], 'starvation_ratio': 1}, 'persistent_single_od_starvation'),
    (2, 'B4_Fair', 'B4_v211', {'starvation_ratio': 2}, 'starvation_ratio_does_not_decrease_vs_b4_v211'),
    (2, 'B4_Fair', 'B0', {'starvation_ratio': 4.01}, 'starvation_ratio_worsens_by_more_than_multiplier_vs_b0'),
    (2, 'B4_Fair', 'B0', {'l2_kit_jph': 99}, 'holm_significant_l2_kit_loss'),
])
def test_falsification_rejects_each_registered_harm(criterion, arm, reference, change, reason):
    rule = selector.FALSIFICATION_TABLE[criterion].rule_id
    maps = {'blind_map': dict(falsification_rule_ids=(rule,), a1_v2_admitted=True)}
    result = selector.adjudicate_falsification_table([_contrast(arm, reference, change=change)], maps)[rule]
    assert result['outcome'] == selector.REJECTED
    assert any(reason in row['rejection_reasons'] for row in result['comparisons'])


def test_wp4_manifest_custody_is_checkout_invariant(tmp_path):
    from experiments.v2120_scientific_breakthroughs.wp4_blind_protocol import ROOT

    real = algorithm_manifest()
    files = real['files']
    assert {'python', 'ortools', 'scipy', 'numpy'} == real['versions'].keys()
    assert real['selector_sha256'] == selector.selector_fingerprint()
    names = ('amr_sched/unified_runtime/rf_mars_engine.py', 'pyproject.toml', 'results/MANIFEST.json',
             'experiments/v2120_scientific_breakthroughs/scoring_contract.py')
    assert all(files[name]['encoding'] == 'lf_canonical_utf8' for name in names)
    assert all(any(name.startswith(prefix) for name in files) for prefix in ('amr_sched/', 'scenes/', 'crates/'))
    assert all(row['encoding'] == 'raw_bytes' for name, row in files.items() if name.endswith('.dll'))
    roots = (tmp_path / 'checkout1', tmp_path / 'checkout2')
    for root in roots:
        for name in names:
            dest = root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes((ROOT / name).read_text(encoding='utf-8').replace('\n', '\r\n' if root == roots[1] else '\n').encode())
        native = root / 'crates/target/release/native.dll'
        native.parent.mkdir(parents=True)
        native.write_bytes(b'native\r\n')
    assert algorithm_manifest(roots[0]) == algorithm_manifest(roots[1])
    native.write_bytes(b'native\n')
    assert algorithm_manifest(roots[0])['algorithm_sha256'] != algorithm_manifest(roots[1])['algorithm_sha256']


def test_wp4_promotion_matches_stage_2a_and_observed_delivery_tradeoffs():
    from experiments.v2120_scientific_breakthroughs import run_wp2_kitting_balance_ablation as wp2

    decision = stage1_selector_registration()['wp2_to_wp4_decision']
    wp2_artifact = json.loads(wp2.OUTPUT.read_bytes())
    assert decision['stage_2a_winner'] == wp2.S2A and wp2_artifact['decision']['candidate'] == wp2.B0
    arm = wp2_artifact['arm_options'][wp2.S2A]
    assert arm['enable_smart_chaining'] and arm['enable_fixed_layout_convoy'] and arm['enable_dynamic_recovery']
    assert arm['hj_coopt']['enable_traffic_production_feedback'] and not arm['hj_coopt']['enable_chain_agv_dispatch']
    table = decision['raw_delivery_tradeoffs_4h']
    railway03 = {row['shock']: row['raw_delivery_relative_delta'] for row in wp2_artifact['stage_2a']['paired_contrasts']
                 if row['scenario_id'] == 'railway03_slp' and row['horizon_s'] == 14400}
    assert table['railway03_slp']['relative_delta_by_shock'] == pytest.approx(railway03)
    artifact = json.loads(OUTPUT.read_bytes())
    rail = next(row for row in artifact['falsification_adjudication']['paired_contrasts']
                if row['scenario_id'] == 'railway01' and row['reference_arm'] == wp2.B4)
    assert tuple(p['arm']['raw_deliveries'] for p in rail['pairs']) == table['railway01']['b4_fair_raw_deliveries']
    assert tuple(p['reference']['raw_deliveries'] for p in rail['pairs']) == table['railway01']['b4_v211_raw_deliveries']
