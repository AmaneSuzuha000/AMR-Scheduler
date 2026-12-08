"""Validate the sealed Plan v21 evidence and render the deterministic scientific report."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

from experiments.v2110_fixed_layout_cross_topo.run_p2_p3_fleet_sizing_and_ablation import digest
from .railway_mv5_gap import MAPS as RAIL_MAPS, fleet_cap, scenario, certify_map_maturity
from .run_wp4_scientific_blind_v2120 import (
    BLIND_FILE, read_record, validate_blind, verify_algo_freeze, verify_protocol,
)
from .run_wp4_strict_a0_acceptance import (
    CONCURRENCY_FILE, GROUPS, HARDWARE, HERE, NATIVE_SEEDS, PRODUCTION_FILE, PRODUCTION_SEEDS,
    concurrency_artifact, production_artifact,
)
from .wp4_blind_protocol import BLIND_SEEDS, wp2_to_wp4_dispatch_decision

REPORT = 'V2120_SCIENTIFIC_BREAKTHROUGH_REPORT.md'
HISTORICAL_SCHEMAS = {
    'wp1': ('wp1_exact_capacity_study.json', 'amr.v2120.wp1.fixed_layout_exact_capacity.v1'),
    'wp2': ('wp2_kitting_balance_ablation.json', 'amr.v2120.wp2.kitting_balance.v1'),
    'wp3': ('wp3_topology_selector_dev.json', 'v2120_wp3_topology_selector_dev_v1'),
}


def _validate_historical(record, schema):
    if (record['schema'] != schema or record['bound_inversions'] or record.get('replay_errors') or
            record.get('authority_bypasses') or any(record.get('safety_totals', {}).values())):
        raise ValueError(f'Development artifact failed validation for {schema}')


def load_evidence(out_dir):
    algo = verify_algo_freeze(out_dir)
    protocol = verify_protocol(out_dir, algo)
    blind = read_record(out_dir / BLIND_FILE, 'content_sha256')
    validate_blind(blind, protocol)
    records = {}
    for key, (filename, schema) in HISTORICAL_SCHEMAS.items():
        record = read_record(out_dir / filename, 'content_sha256')
        _validate_historical(record, schema)
        records[key] = record
    production = read_record(out_dir / PRODUCTION_FILE, 'content_sha256')
    concurrency = read_record(out_dir / CONCURRENCY_FILE, 'content_sha256')
    for data, reconstructed in ((production, production_artifact(production['runs'])),
                                (concurrency, concurrency_artifact(concurrency['native_runs'], concurrency['software_scale_probe']))):
        if data['content_sha256'] != digest(reconstructed):
            raise ValueError(f'Strict-A0 artifact does not reproduce for {data["schema"]}')
    return dict(algo=algo, protocol=protocol, blind=blind, production=production, concurrency=concurrency, **records)


def _table(headers, rows):
    def line(values):
        return '| ' + ' | '.join(str(value).replace('|', '\\|').replace('\n', ' ') for value in values) + ' |'
    return [line(headers), line(['---'] * len(headers)), *(line(row) for row in rows), '']


def _n(value, digits=2):
    return '—' if value is None else f'{value:.{digits}f}'


def _span(seeds):
    return f'{seeds[0]}..{seeds[-1]}'


def _formal_matrix(production, concurrency):
    a, b = production['acceptance_gates'], concurrency['acceptance_gates']
    datasets = [(a, 'r1_completed_50_every_seed', '19 AGVs, R1', '50 completed at the 24 h cut on all 20 seeds'),
                (a, 'r1_arrival_compliance_mean_at_least_95pct', '19 AGVs, R1', 'Mean 3 h arrival compliance ≥95%'),
                (a, 'bom_coverage_complete', 'Production system', 'Full completed-wagon BOM coverage'),
                (a, 'strict_conservation', 'Production system', 'WMS and event-time conservation'),
                (a, 'native_planar_cbf_all_runs', 'Production system', 'Native planar CBF evaluated on every run'),
                (b, 'software_scale_100_ok', '100 AGVs, Tier 1', 'Heterogeneous five-class fleet reached the cut'),
                (b, 'legal_map_capacity_ok', '100 AGVs, Tier 2', 'Authored cap ≥100 and zero overflow'),
                (b, 'sustained_legal_operation_ok', '100 AGVs, Tier 3', 'Native guarded delivery through 3,600 s'),
                (b, 'software_scale_200_ok', '200 AGVs, synthetic', 'Heterogeneous fleet and legal guarded delivery through 1,800 s')]
    rows = [(scope, gate, 'PASS' if checks[key] else 'FAIL') for checks, key, scope, gate in datasets]
    for label, data in (('Production', production), ('Concurrency', concurrency)):
        rows.append((label, f'{sum(data["safety_totals"].values())} safety violations and '
                     f'{data["bound_inversions"]} bound inversions', data['acceptance_verdict']))
    for sid in RAIL_MAPS:
        spec = scenario(sid)
        maturity = certify_map_maturity(spec).level.name
        rows.append((sid, f'Surveyed bundle projected as `{maturity}` with resident cap {fleet_cap(spec)}',
                     'MV5' if maturity == 'MV5' else 'SITE ASSETS PENDING'))
    return _table(('Scope', 'Evidence gate', 'Outcome'), rows)


def production_table(production):
    def columns(row):
        return (f'{row["completed_wagons_mean"]:.2f}', f'{row["within_3h_from_arrival_rate_mean"]:.1%}',
                f'{row["within_3h_from_disassembly_rate_mean"]:.1%}',
                f'{row["restricted_turnaround_from_arrival_s_mean"] / 60:.1f}', f'{row["reservation_wait_share_mean"]:.1%}')
    rows = [(stratum['regime'], stratum['fleet'], arm, *columns(stratum['arms'][arm]))
            for stratum in production['system_comparison'] for arm in GROUPS]
    return _table(('Regime', 'AGVs', 'Group', 'Completed', 'Arrival ≤3 h', 'Disassembly ≤3 h',
                   'Restricted turnaround min', 'Reservation wait share'), rows)


def concurrency_table(concurrency):
    return _table(('Map', 'Arm', 'Nmax', 'Tier 1 / 2 / 3 passed', 'Deliveries mean', 'Traveling peak / mean',
                   'Busy peak', 'Kit JPH', 'Starvation ratio'), (
        (r['scenario_id'], r['arm'], r['authored_fleet_cap'],
         ' / '.join(f'{r[k]}/{len(NATIVE_SEEDS)}' for k in ('software_scale_100_ok', 'legal_map_capacity_ok', 'sustained_legal_operation_ok')),
         _n(r['total_unique_deliveries_mean']), f'{r["peak_traveling_agvs_max"]} / {_n(r["mean_traveling_agvs_mean"])}',
         r['peak_busy_agvs_max'], _n(r['l2_kit_jph_mean']), _n(r['starvation_ratio_mean'])) for r in concurrency['native_summary']))


def _capacity(wp1):
    rows = []
    for scope in ('m1', 'm2', 'full_maps'):
        for row in wp1[scope]:
            rows.append((scope, row['scenario_id'], row['fleet'], row['horizon_s'], row['status'], row['solver_bound_scope'],
                         *(_n(row.get(k)) for k in ('u2_v211', 'u_tight', 'u_best', 'solver_ub', 'l_online_b0', 'l_replayed',
                                                   'l_ref', 'proven_scheduling_headroom', 'unresolved_gap_width',
                                                   'upper_bound_tightening')), row['replay_verified']))
    return _table(('Scope', 'Scenario', 'Fleet', 'Horizon s', 'Certificate', 'Solver scope', 'U2 v2.11', 'U tight',
                   'U best', 'Solver UB', 'L online B0', 'L replay', 'L ref', 'Headroom', 'Unresolved gap', 'UB tightening', 'Replay verified'), rows)


def _wp2(wp2):
    stage = wp2['stage_2a']
    decision = wp2['decision']
    wp2_fair = wp2_to_wp4_dispatch_decision()
    e = next(r for r in stage['paired_contrasts'] if (r['scenario_id'], r['shock'], r['horizon_s']) == ('Workshop-E', 'steady', 14400))
    return _table(('Stage', 'Attribution', 'Observed development evidence'), (
        ('2A', f'`{wp2_fair["stage_2a_winner"]}` disables HJ greedy chain matching within B4',
         f'Workshop-E 4 h steady kit change {e["mean_kit_delta_jph"]:+.2f} JPH and raw delivery change '
         f'{e["raw_delivery_relative_delta"]:+.2%}. Paired production outcomes identical `{stage["production_outcomes_identical"]}`.'),
        ('2B', 'Balanced additive scoring', f'Primary kit gain `{decision["stage_2b_primary_kit_gain"]}`. '
         f'Raw-delivery NI `{decision["stage_2b_raw_ni"]}`. Arrival NI `{decision["stage_2b_arrival_ni"]}`.'),
        ('2C', 'Mix-guarded chaining plus balanced scoring', f'Promoted `{decision["stage_2c_promoted"]}`. '
         f'Overall staged candidate `{decision["candidate"]}`.'),
        ('WP4', '`B4_Fair` attribution', 'Stage 2A single-switch candidate with smart chaining, convoy, traffic feedback and DynamicRecovery.'),
    ))


def _cross_topology(protocol, blind):
    by_id = {r['id']: r for r in blind['runs']}
    strata = defaultdict(list)
    for p in protocol['paired_panels']:
        for arm, rid in p['assignments'].items():
            strata[p['scenario_id'], p['horizon_s'], p['shock'], arm].append(by_id[rid])
    rows = []
    for (sid, horizon, shock, arm), group in sorted(strata.items()):
        scores = [r['saturation'] for r in group if r['saturation'] is not None]
        map_info = protocol['map_registry'][sid]
        rows.append((sid, 'post-freeze MV3' if map_info['source'] else 'built-in', horizon, shock, arm, len(group),
                     _n(mean(s['l2_kit_jph'] for s in scores) if scores else None),
                     _n(mean(s['total_unique_deliveries'] for s in scores) if scores else None),
                     _n(mean(s['starvation_ratio'] for s in scores) if scores else None),
                     _n(mean(r['navigation']['verified_steps'] for r in group) if not scores else None)))
    return _table(('Map', 'Custody', 'Horizon s', 'Condition', 'Arm', 'Seeds', 'Kit JPH', 'Deliveries',
                   'Starvation ratio', 'Guarded nav steps'), rows)


def render(evidence):
    algo, protocol, blind, a, b, wp1, wp2, wp3 = (evidence[k] for k in
        ('algo', 'protocol', 'blind', 'production', 'concurrency', 'wp1', 'wp2', 'wp3'))
    x = a['confirmation_19agv_r1']
    probe = b['software_scale_probe']
    h = blind['holm_tallies']
    lines = ['# Plan v21 scientific breakthrough report', '',
             f'`{HARDWARE["hardware_boundary"]}`. `actuation_enabled=False`.', '',
             f'- Algorithm freeze SHA-256 `{algo["algo_freeze_sha256"]}`.',
             f'- Frozen protocol SHA-256 `{protocol["frozen_protocol_sha256"]}`.',
             f'- Blind evidence SHA-256 `{blind["content_sha256"]}`.',
             f'- Acceptance seeds `{_span(PRODUCTION_SEEDS)}` and `{_span(NATIVE_SEEDS)}`. Cross-topology steady seeds '
             f'`{_span(BLIND_SEEDS)}` and secondary shock seeds `{_span(protocol["shock_seeds"])}`.',
             f'- Execution counts. WP1 {sum(len(wp1[k]) for k in ("m1", "m2", "full_maps"))} cases. '
             f'WP2 {len(wp2["runs"])} development runs. WP3 {len(wp3["runs"]) + len(wp3["falsification_supplemental_runs"])} runs. '
             f'WP4-A {len(a["runs"])} runs. WP4-B {len(b["native_runs"])} native runs plus one synthetic probe. '
             f'WP4-D {blind["run_count"]} executions, {blind["paired_arm_count"]} paired arm assignments.',
             f'- Native planar CBF. WP4-A {sum(r["cbf_evaluations"] > 0 for r in a["runs"])} runs and '
             f'{sum(r["cbf_evaluations"] for r in a["runs"])} evaluations. WP4-B '
             f'{sum(r["cbf_evaluations"] for r in [*b["native_runs"], probe])} evaluations. '
             f'WP4-D {blind["native_cbf_runs"]} runs and {blind["cbf_evaluations"]} evaluations.',
             f'- Holm at α = 0.05. Global {h["global_significant"]}/{h["global_tests"]}. '
             f'Primary {h["primary_significant"]}/{h["primary_tests"]}.', '',
             '## Strict-A0 formal acceptance matrix', '',
             f'Production verdict **{a["acceptance_verdict"]}**. Native concurrency verdict **{b["acceptance_verdict"]}**. '
             'The matrix uses the registered strict-A0 evidence gates.', '']
    lines += _formal_matrix(a, b)
    lines += ['## WP1 capacity certificate and headroom decomposition', ''] + _capacity(wp1)
    lines += ['## WP2 kitting-balance ablation', ''] + _wp2(wp2)
    lines += ['## WP4-A independent 19-AGV R1 confirmation', '',
              f'G2 completed {x["completed_wagons_mean"]:.2f} wagons on average, minimum {x["completed_wagons_min"]}, '
              f'with 50/50 on {x["seeds_completed_50"]}/{len(PRODUCTION_SEEDS)} seeds. Arrival compliance was '
              f'{x["within_3h_from_arrival_rate_mean"]:.2%} on average and {x["within_3h_from_arrival_rate_min"]:.2%} at minimum, '
              f'with 95% CI {x["within_3h_from_arrival_rate_ci95"][0]:.2%}–{x["within_3h_from_arrival_rate_ci95"][1]:.2%}. '
              f'The ≥95% and 100% seed counts were {x["seeds_arrival_at_least_95pct"]} and {x["seeds_arrival_100pct"]}. '
              f'Disassembly compliance averaged {x["within_3h_from_disassembly_rate_mean"]:.2%}. '
              f'Restricted mean turnaround was {x["restricted_turnaround_from_arrival_s_mean"] / 60:.2f} min. '
              f'Minimum completed-wagon BOM coverage was {x["completed_wagon_bom_coverage_ratio_min"]:.2%}. '
              f'Strict conservation `{x["strict_conservation_ok"]}`. Native CBF evaluations {x["cbf_evaluations"]}.', '',
              '### Section 10 unified system comparison', ''] + production_table(a)
    lines += [f'Exact paired Wilcoxon with Holm found {sum(t["holm_p"] <= .05 for t in a["paired_contrasts"])} '
              f'significant endpoints across {len(a["paired_contrasts"])} contrasts.', '',
              'The R1 fleet intervention changes vehicle composition and berth occupancy together. Reservation-wait share '
              'measures congestion along that intervention. Individual effects of class mix and berth placement would require '
              'separate controlled interventions.', '']
    lines += _table(('Group', 'AGVs from 19', 'Changed classes', 'Occupied berth Δ', 'Reservation wait share Δ', 'Arrival compliance Δ'), (
        (r['arm'], r['fleet'], ', '.join(f'{k} {v:+d}' for k, v in sorted(r['class_count_delta'].items()) if v),
         _n(r['occupied_berth_delta']), f'{r["reservation_wait_share_delta"]:+.2%}', f'{r["arrival_compliance_delta"]:+.2%}')
        for r in a['paradox_diagnosis']['paired_fleet_changes']))
    lines += ['## WP4-B native 100-AGV concurrency', ''] + concurrency_table(b)
    lines += ['### 200-AGV synthetic software scale probe', '',
              f'`{probe["scope"]}` used {probe["case"]["fleet"]} AGVs and authored capacity {probe["authored_fleet_cap"]} '
              f'for {probe["case"]["horizon_s"]} simulated seconds. It delivered {probe["total_unique_deliveries"]} jobs in '
              f'{probe["wall_clock_s"]:.3f} wall seconds ({probe["deliveries_per_wall_second"]:.2f} deliveries per wall second). '
              f'Guarded assignment planning latency was {probe["planner_p50_ms"]:.3f} ms p50 and '
              f'{probe["planner_p95_ms"]:.3f} ms p95 over {probe["planner_samples"]} samples.', '',
              '## WP4-D cross-topology post-freeze blind results', ''] + _cross_topology(protocol, blind)
    lines += ['### Executable falsification verdicts', '']
    results = blind['falsification_adjudication']['results']
    lines += _table(('Rule', 'Verdict', 'Eligible maps', 'Comparison outcomes'), (
        (rule, result['outcome'], result['eligible_map_count'], ', '.join(f'{k} {v}' for k, v in sorted(Counter(
            item['outcome'] for item in result['comparisons']).items()))) for rule, result in sorted(results.items())))
    lines += _table(('Rule', 'Map', 'Arm', 'Reference', 'Pairs', 'Verdict', 'Rejection or missing evidence'), (
        (rule, row['scenario_id'], row['arm'], row['reference_arm'], row['n_pairs'], row['outcome'],
         ', '.join(row['rejection_reasons'] + row['missing_evidence']) or '—')
        for rule, result in sorted(results.items()) for row in result['comparisons']))
    return '\n'.join(lines)


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', type=Path, default=HERE)
    args = parser.parse_args(argv)
    report = render(load_evidence(args.out_dir))
    path = args.out_dir / REPORT
    tmp = path.with_suffix('.md.tmp')
    tmp.write_text(report, encoding='utf-8', newline='\n')
    tmp.replace(path)
    print(path.name)


if __name__ == '__main__':
    main()
