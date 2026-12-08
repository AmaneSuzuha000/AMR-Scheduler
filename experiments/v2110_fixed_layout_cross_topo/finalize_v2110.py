"""Validate sealed P7 evidence and render the fixed-layout cross-topology report."""

from argparse import ArgumentParser
from collections import defaultdict
import json
from pathlib import Path
from math import isfinite
from statistics import mean

from .run_p2_p3_fleet_sizing_and_ablation import (
    HERE, SAFETY, carry_feasible_references, digest, verify_shock_exposure, verify_stratum_recovery_exposure,
)
from .run_p4_baseline_capacity_diagnostic import NAVIGATION_SCOPE
from .run_p7_cross_topo_blind_v2110 import BLIND, SPEC
from .run_p4_baseline_capacity_diagnostic import NAVIGATION_SCOPE
from .run_p7_cross_topo_blind_v2110 import execution_environment, file_hash, source_hashes, validate_confirmation

REPORT = 'V2110_FIXED_LAYOUT_CROSS_TOPO_REPORT.md'
P4 = 'p4_baseline_capacity_diagnostic.json'
P5 = 'p5_dev_ablation_and_fleet_sizing.json'
CAPACITY_COLUMNS = ('Map', 'Maturity', 'Workload', 'Disturbance', 'Authority', 'Arm', 'Fleet', 'Runs',
                    'Deliveries or wagons', 'U1 jobs/h', 'U2 jobs/h', 'L1 jobs/h', 'L2 jobs/h', 'Gap g', 'Unreachable ODs')


def _fmt(value):
    if value is None:
        return '—'
    if type(value) is float:
        return f'{value:.6g}'
    return str(value).replace('|', r'\|').replace('\n', ' ')


def table(columns, rows):
    def line(cells):
        if len(cells) != len(columns):
            raise ValueError(f'Table row has {len(cells)} cells for {len(columns)} columns')
        return '| ' + ' | '.join(map(_fmt, cells)) + ' |'
    return '\n'.join((line(columns), line(('---',) * len(columns)), *(line(r) for r in rows)))


def _aggregate(runs):
    runs = [dict(r, bounds=dict(r['bounds']) if r['bounds'] else None) for r in runs]
    carry_feasible_references(runs)
    groups = defaultdict(list)
    for row in runs:
        c = row['case']
        groups[c['scenario_id'], row['maturity'], c['cell'], c['shock'], c['authority'][:2], c['arm'], c['fleet']].append(row)
    for key, rows in sorted(groups.items()):
        capacity = [r['bounds'] for r in rows if r['bounds'] is not None]
        yield (*key, len(rows), mean(r['production']['completed'] if r['production'] else r['completed_transports'] for r in rows),
               *(mean(r[k] for r in capacity) if capacity else None for k in ('u1', 'u2', 'l1', 'l2', 'gap_g')),
               len({tuple(od) for r in capacity for od in r['unreachable_od_pairs']}) if capacity else None)


def _verified_aux(path, schema, field):
    row = json.loads(path.read_text(encoding='utf-8'))
    if (not isinstance(row, dict) or row.get('schema') != schema or not row.get(field) or row.get('bound_inversions') != 0
            or row.get('content_sha256') != digest({k: v for k, v in row.items() if k != 'content_sha256'})):
        raise ValueError(f'Invalid or incomplete supporting evidence {path.name}')
    if schema == 'amr.v2110.p4.baseline_capacity.v1':
        navigation = row.get('navigation', {})
        if (navigation.get('scope') != NAVIGATION_SCOPE or navigation.get('scenario_id') != 'railway02'
                or navigation.get('maturity') != 'MV2' or navigation.get('navigation_vehicles') != 1
                or any(navigation.get(k) != 0 for k in ('resident_fleet', 'authored_berths', 'overflow_berths'))
                or not navigation.get('authored_parking_gap') or not 0 < navigation['u2'] <= navigation['u1'] + 1e-9):
            raise ValueError('Invalid P4 MV2 navigation scope')
        if any(entry['scenario_id'] == 'railway02' for field in ('runs', 'capacity', 'summary') for entry in row[field]):
            raise ValueError('MV2 navigation cannot appear in the P4 resident-fleet panel')
        for run in row['runs']:
            if any(run[key] for key in ('collisions', 'deadlocks', 'headway_violations', 'exclusive_violations')):
                raise ValueError('Unsafe P4 supporting evidence')
            for bounds in run['bounds'].values():
                _verify_bounds(bounds)
        for cell in row['capacity']:
            for report in cell['scopes'].values():
                if report['l1_feasible_ref_jph'] is None or 'unreachable_od_pairs' not in report:
                    raise ValueError('Incomplete P4 capacity scope')
    else:
        if (row.get('source_sha256'), row.get('native_binaries')) != source_hashes() or (
                row.get('execution_environment') != execution_environment()):
            raise ValueError('P5 supporting evidence has different execution dependencies')
        indexed = {}
        for run in (*row['ablation'], *(r for fleet in row['fleet_sizing'] for r in fleet['runs'])):
            key = digest(run['case'])
            if indexed.setdefault(key, run) != run:
                raise ValueError('Conflicting P5 records for the same case')
            if set(run['safety']) != set(SAFETY) or any(run['safety'].values()):
                raise ValueError('Unsafe P5 supporting evidence')
            if run['case']['cell'] != 'navigation' and run['event_time_balance_ok'] is not True:
                raise ValueError('P5 event time conservation failed')
            if run['production'] is not None and run['production']['wms_conservation_ok'] is not True:
                raise ValueError('P5 WMS conservation failed')
            verify_shock_exposure(run, run['case'])
            if run['bounds'] is not None:
                _verify_bounds(run['bounds'])
        probes = [dict(r, bounds=dict(r['bounds'])) for r in indexed.values() if r['bounds'] is not None]
        carry_feasible_references(probes)
        if any(r['bounds'] != indexed[digest(r['case'])]['bounds'] for r in probes):
            raise ValueError('P5 feasible reference differs from the best observed matching run')
        if (row['distinct_runs'] != len(indexed) or row['safety_totals'] != dict.fromkeys(SAFETY, 0)
                or row.get('navigation_coverage') != [r for r in row['ablation'] if r['case']['cell'] == 'navigation']):
            raise ValueError('P5 supporting evidence totals disagree with the run records')
        verify_stratum_recovery_exposure(row['ablation'])
    return row


def _verify_bounds(bounds):
    u1, u2, l1, l2 = (bounds[k] for k in ('u1', 'u2', 'l1', 'l2'))
    if not (all(isfinite(x) for x in (u1, u2, l1, l2)) and u1 + 1e-9 >= u2
            and u2 + 1e-9 >= l1 >= l2 >= 0 and isinstance(bounds.get('unreachable_od_pairs'), list)):
        raise ValueError(f'Invalid four-layer capacity row: {bounds}')


def render_report(p4, p5, blind, frozen, spec_hash):
    blind_runs = blind['runs']
    tests = blind['statistics']['paired']
    primary = [r for r in tests if r['primary_confirmatory']]
    wins = [r for r in primary if r['p_holm_primary_confirmatory'] <= .05 and r['mean_delta'] is not None and r['mean_delta'] > 0]
    exposure = {k: sum(row['safety'][k] for row in blind_runs) for k in SAFETY}
    a1 = [r for r in blind_runs if r['case']['authority'].startswith('A1')]
    oriented = {r['case']['scenario_id'] for r in a1 if r['a1_audit']['disabled_arc_count']}
    phased = {r['case']['scenario_id'] for r in a1 if r['a1_audit']['phase_bridge_count']}
    dynamic = [r for r in blind_runs if r['case']['shock'] != 'steady']
    checklist = (
        ('1. Frozen protocol and source custody', 'Verified', f'Canonical protocol SHA-256 `{spec_hash}`'),
        ('2. Paired blind coverage', 'Verified', f'{len(blind_runs)} validated runs and {len(frozen["seeds"])} seeds'),
        ('3. Post-freeze unseen maps', 'Present' if frozen['unseen_maps'] else 'No unseen evidence',
         ', '.join(frozen['unseen_maps']) or 'No unseen maps registered in the seal'),
        ('4. Authored railway maturity', 'Verified', 'MV5 physical runtime, MV3 fleet traffic, MV2 navigation with parking gap'),
        ('5. Native planar CBF', 'Verified', f'{sum(r["cbf_evaluations"] for r in blind_runs)} native evaluations'),
        ('6. Safety and commitment', 'Verified', ', '.join(f'{k} = {v}' for k, v in exposure.items())),
        ('7. A1 restrictions and phases', 'Measured', f'{len(oriented)} oriented maps and {len(phased)} phase-overlay maps'),
        ('8. Capacity envelope', 'Verified', 'Every applicable complete-batch observation satisfies U1 ≥ U2 ≥ L2'),
        ('9. Contractual fleet sizing', 'Dev evidence', 'R1 uses 50 wagons and the 95% and 100% 3-hour thresholds'),
        ('10. Observed disturbance recovery', 'Measured', f'{len(dynamic)} disturbed runs with zero recorded violations'),
        ('11. Confirmatory improvement', 'Detected' if wins else 'Unconfirmed',
         f'{len(wins)} positive Holm-significant registered throughput contrasts'),
    )
    navigation = p4['navigation']
    lines = ['# v2.11.0 fixed-layout cross-topology study',
             f'The blind panel contains {len(blind_runs)} runs. The frozen platform was `{frozen["native_binary_platform"]}`. '
             'P4 and P5 provide diagnostic and development evidence. P7 provides the paired confirmation.',
             '## Evidence checklist', table(('Item', 'Status', 'Evidence'), checklist),
             '## P4 capacity diagnostic',
             table(('Map', 'Maturity', 'Fleet', 'Planner', 'Seed', 'U1 jobs/h', 'U2 jobs/h', 'L1 jobs/h', 'L2 jobs/h', 'Gap g', 'Unreachable ODs'), (
                 (r['scenario_id'], r['maturity'], r['fleet'], r['planner'], r['seed'],
                  r['scopes']['continuous_chaining']['u1'], r['scopes']['continuous_chaining']['u2'],
                  r['scopes']['continuous_chaining']['l1'], r['l2_online_jph'],
                  r['scopes']['continuous_chaining']['relative_optimality_gap'],
                  len(r['scopes']['continuous_chaining']['unreachable_od_pairs'])) for r in p4['summary'])),
             f'railway02 uses `{NAVIGATION_SCOPE}` with one navigating vehicle and zero resident berths. '
             f'{navigation["authored_parking_gap"]}. Static U1 and U2 are {navigation["u1"]:.2f} and '
             f'{navigation["u2"]:.2f} jobs/h, respectively.',
             '## P5 development ablation', table(CAPACITY_COLUMNS, _aggregate(p5['ablation'])),
             '## P5 fleet sizing',
             'R1 requires all 50 offered wagons to finish during the shift and the stated arrival-to-completion compliance '
             'in every development seed. Saturated peaks maximize complete-batch L2 over the measured grid and adjacent '
             'refinement with total deliveries as the first tie-break.',
             table(('Map', 'Nmax', 'Arm', 'N* at 0.95', 'N* at 1.00', 'Observed Npeak', 'L2 at 20', 'L2 at 100'), (
                 (r['scenario_id'], r['nmax'], arm, v.get('n_star', {}).get('0.95'), v.get('n_star', {}).get('1.0'),
                  v.get('n_peak'), v['curve'].get('20', {}).get('l2'), v['curve'].get('100', {}).get('l2'))
                 for r in p5['fleet_sizing'] for arm, v in r['results'].items())),
             '## P7 cell results',
             'Capacity applies to complete OD batches closed within the saturated observation window. Production columns '
             'report completed wagons. MV2 columns report completed guarded navigation requests. Gap g is (U2 − L2) / U2.',
             table(CAPACITY_COLUMNS, _aggregate(blind_runs)),
             '## P7 per-map exact paired tests',
             'Tests use two-sided exact signed ranks on the paired seeds. Holm adjustment covers all registered endpoints '
             'and contrasts, including the authority-by-algorithm interaction. An undefined cohort contributes no pair.',
             table(('Map', 'Workload', 'Disturbance', 'Contrast', 'Endpoint', 'Pairs', 'Mean delta', 'Exact p', 'Global Holm p', 'Primary Holm p'), (
                 (r['scenario_id'], r['cell'], r['shock'], r['name'], r['metric'], r['n_pairs'], r['mean_delta'],
                  r['p'], r['p_holm_global_family'], r['p_holm_primary_confirmatory']) for r in tests)),
             '## P7 cross-topology estimates',
             'Each map contributes one mean for each contrast and endpoint. Map counts vary with registered coverage '
             'and cohort applicability.',
             table(('Contrast', 'Endpoint', 'Disturbance', 'Maps', 'Mean', 'Min', 'Max', 'Map wins'), (
                 (r['name'], r['metric'], r['shock'], r['topology_units'], r['mean'], r['min'], r['max'], r['win_count'])
                 for r in blind['statistics']['cross_topology']))]
    return '\n\n'.join(lines) + '\n'


def finalize(directory):
    spec_path = directory / SPEC
    blind = json.loads((directory / BLIND).read_text(encoding='utf-8'))
    frozen = validate_confirmation(blind, spec_path)
    if len(frozen['unseen_maps']) < 2:
        raise ValueError('Finalization requires at least two sealed unseen maps')
    p4 = _verified_aux(directory / P4, 'amr.v2110.p4.baseline_capacity.v1', 'runs')
    p5 = _verified_aux(directory / P5, 'amr.v2110.p5.dev.v1', 'ablation')
    report = render_report(p4, p5, blind, frozen, file_hash(spec_path))
    path = directory / REPORT
    temp = path.with_suffix('.md.tmp')
    temp.write_text(report, encoding='utf-8', newline='\n')
    temp.replace(path)
    return path


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', type=Path, default=HERE)
    args = parser.parse_args()
    print(finalize(args.out_dir).name)


if __name__ == '__main__':
    main()
