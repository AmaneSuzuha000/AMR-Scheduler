"""Validate v2.13.0 custody and render the deterministic release decision report."""

from argparse import ArgumentParser
import json
from pathlib import Path
from statistics import mean
import sys

if __package__ in {None, ''}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from amr_sched.unified_runtime.ie_workbench import analyze_ie_decision
from experiments.v2130_core_sched_ie.run_wp2_blind_v2130 import (
    ALL_ARMS, BLIND, DEV, GOVERNOR, HERE, REPORT, ROOT, _read, _verified_freeze, _verified_protocol,
    confirmation_artifact, validate_development,
)


def _render(freeze, protocol, blind, dev):
    promoted = dev['promotion']['variant']
    claims = blind['claims']
    primary = [claim for claim in claims if claim['primary']]
    endpoints = (
        ('completion_superiority', 'completed_wagons'),
        ('turnaround_superiority', 'restricted_turnaround_from_arrival_s'),
        ('arrival_compliance_noninferiority', 'within_3h_from_arrival_rate'),
    )
    holm_breakdown = []
    for label, metric in endpoints:
        matching = [claim for claim in primary if claim['metric'] == metric]
        margin = matching[0]['margin']
        units = f', {margin * 100:g} pp' if metric == 'within_3h_from_arrival_rate' else ''
        holm_breakdown.append(f"- `{label}` (margin={margin:g}{units}) · "
                              f"{sum(claim['passed'] for claim in matching)} of {len(matching)} passed")
    runs = blind['runs']
    governor_replans = sum(row['joint_at_shift']['replan_count'] for row in runs if row['arm'] == GOVERNOR)
    max_m4_ms = max(row[key]['max_search_ms'] for row in dev['runs']
                    for key in ('joint_at_shift', 'joint_after_followup') if row[key] is not None)
    completion_caps = sum(row['ceiling']['max_completed_wagons_ub'] == row['eligible_wagons'] for row in runs)
    arrival_caps = sum(row['ceiling']['max_within_3h_from_arrival_ub'] == row['eligible_wagons'] for row in runs)
    both_caps = sum(row['ceiling']['max_completed_wagons_ub'] == row['ceiling']['max_within_3h_from_arrival_ub']
                    == row['eligible_wagons'] for row in runs)
    lines = [
        '# v2.13.0 CoRe-Sched and IE Decision Report', '',
        f"**{blind['hardware_boundary']}** · `actuation_enabled=false`", '',
        f"Panel `{protocol['mode']}` · `{protocol['scenario']}` · `{protocol['authority']}` · `{protocol['preset']}`", '',
        f"- Algorithm SHA-256 `{freeze['algorithm_sha256']}`",
        f"- Preregistered protocol SHA-256 `{protocol['protocol_sha256']}`",
        f"- Development evidence SHA-256 `{dev['content_sha256']}`",
        f"- Confirmation SHA-256 `{blind['content_sha256']}`", '',
        'Provenance is local, stage-ordered SHA-256 content custody. The protocol uses no external third-party timestamping authority.', '',
        '## Development ablation', '',
        f"Promoted variant `{promoted}`. The ablation contains {len(dev['runs'])} runs and "
        f"{len(dev['strata'])} strata. M4 retained `{json.dumps(dev['promotion']['retain_m4'])}`.", '',
        f"M4 uses a {dev['config']['budget_ms']:g} ms cooperative proposal-acceptance deadline. "
        f"Snapshot export can run past that deadline. The development ablation recorded up to {max_m4_ms:.2f} ms "
        'of elapsed replan time including snapshot export.', '',
        '## Sealed confirmation', '',
        f"Completed {blind['execution_count']} assignments in {blind['paired_cohort_count']} paired cohorts. "
        f"{sum(row['passed'] for row in primary)} of {len(primary)} preregistered claims passed Holm correction.", '',
        *holm_breakdown, '',
        'The arrival-compliance denominator is all eligible exogenous arrivals in `[0, shift_end)`. '
        'The `G1_Classic` and `G4b_CoRe_Full` contrasts and shocks S1–S3 are exploratory. '
        '`G4b_CoRe_Full` runs `S3_M1_M2_M3_Kitting` (M1–M3 with M4 disabled).', '',
        f"Promoted `{GOVERNOR}` recorded {governor_replans} M4 replans through shift end. "
        f"WP2 measures `{promoted}` layered on `G2_StrongB0`. WP1 transactional software tests verify "
        'joint proposal validation and atomic commit.', '',
        f"Physical ceiling inversions {len(blind['bound_inversions'])}. The optimistic completion bound "
        f"(`max_completed_wagons_ub`) equaled `eligible_wagons` in {completion_caps}/{len(runs)} runs. "
        f"The optimistic 3 h arrival bound (`max_within_3h_from_arrival_ub`) equaled `eligible_wagons` "
        f"in {arrival_caps}/{len(runs)} runs. Both bounds reduced to the cohort cap in {both_caps}/{len(runs)} runs.", '',
        *[f'- {name.replace("_", " ")} {count}' for name, count in sorted(blind['safety_totals'].items())], '',
        '| Panel | Arm | Runs | Mean completions | Mean within 3h | Mean restricted turnaround (min) |',
        '|---|---|---:|---:|---:|---:|',
    ]
    for shock in dict.fromkeys(row['shock'] for row in blind['runs']):
        for arm in ALL_ARMS:
            runs = [row for row in blind['runs'] if row['arm'] == arm and row['shock'] == shock]
            if runs:
                done = mean(row['completed_wagons'] for row in runs)
                compliance = mean(row['within_3h_from_arrival_rate'] for row in runs)
                turnaround = mean(row['restricted_turnaround_from_arrival_s'] for row in runs) / 60
                lines.append(f'| {shock} | {arm} | {len(runs)} | {done:.4f} | {compliance:.4%} | {turnaround:.4f} |')
    lines.extend((
        '', '### Per-stratum outcomes and physical ceilings', '',
        '| Panel | Regime / N | Arm | Runs | Mean completions | Completion UB | Mean within 3h | Ceiling 3h UB | Mean turnaround (min) | Mean wait share |',
        '|---|---|---|---:|---:|---:|---:|---:|---:|---:|',
    ))
    strata_keys = list(dict.fromkeys((row['shock'], row['regime'], row['fleet']) for row in blind['runs']))
    for shock, regime, fleet in strata_keys:
        for arm in ALL_ARMS:
            runs = [row for row in blind['runs']
                    if row['shock'] == shock and row['regime'] == regime and row['fleet'] == fleet and row['arm'] == arm]
            if runs:
                done = mean(row['completed_wagons'] for row in runs)
                done_ub = mean(row['ceiling']['max_completed_wagons_ub'] for row in runs)
                compliance = mean(row['within_3h_from_arrival_rate'] for row in runs)
                comp_ub = mean(row['ceiling']['max_within_3h_from_arrival_ub'] / row['eligible_wagons'] for row in runs)
                turnaround = mean(row['restricted_turnaround_from_arrival_s'] for row in runs) / 60
                wait_share = mean(row['reservation_wait_share'] for row in runs)
                lines.append(
                    f'| {shock} | {regime} / {fleet} | {arm} | {len(runs)} | {done:.4f} | {done_ub:.4f} | '
                    f'{compliance:.4%} | {comp_ub:.4%} | {turnaround:.4f} | {wait_share:.4%} |'
                )
    lines.extend(('', '### Paired claims and sensitivity', '',
                  '| Panel | Regime / N | Reference | Endpoint | Margin | Mean delta | Pairs | Margin W/L/T | Raw W/L/T | Sign p | Holm p | Wilcoxon p | Wilcoxon Holm p | Outcome |',
                  '|---|---|---|---|---:|---:|---:|---|---|---:|---:|---:|---:|---|'))
    for row in claims:
        signed = row['wilcoxon']
        holm_sign = f"{row['holm_p']:.8g}" if row['primary'] else '—'
        holm_signed = f"{signed['holm_p']:.8g}" if row['primary'] else '—'
        outcome = ('passed' if row['passed'] else 'inconclusive') if row['primary'] else 'exploratory'
        lines.append(f"| {row['shock']} | {row['regime']} / {row['fleet']} | {row['reference']} | {row['metric']} | "
                     f"{row['margin']:g} | {row['mean_raw_delta']:.6g} | {row['pairs']} | "
                     f"{row['wins']} / {row['losses']} / {row['ties']} | "
                     f"{row['raw_wins']} / {row['raw_losses']} / {row['raw_ties']} | "
                     f"{row['exact_p']:.8g} | {holm_sign} | {signed['exact_p']:.8g} | {holm_signed} | {outcome} |")
    railway_report = analyze_ie_decision('railway03_slp', fleet_candidates=(12, 19, 20, 24))
    lines.extend(('', '## IE Decision Workbench', '',
                  'The listed `Q_max` bounds and ranked configurations are stationary transport upper-bound '
                  'screening outputs pending timed production validation. The table shows the first-ranked candidate '
                  'for each map with a feasible configuration.', '',
                  railway_report['screening_disclaimer'], '',
                  '| Map | Maturity | Stock of authored berths | A0 fleet cap | Candidate fleet | Candidate Q_max per shift | Primary diagnostic | Report SHA-256 |',
                  '|---|---|---:|---:|---:|---:|---|---|'))
    reports = (railway_report, analyze_ie_decision('railway02', fleet_candidates=(20,)),
               analyze_ie_decision('Workshop-F', fleet_candidates=(60, 100, 116)))
    for report in reports:
        scenario_id = report['scenario_id']
        maturity = report['maturity']
        candidate = report['recommended_configuration'] or {}
        q = candidate.get('q_max_wagons_per_shift')
        lines.append(f"| {scenario_id} | {maturity['level']} | {maturity['authored_parking_slots']} | {maturity['authored_fleet_cap']} | "
                     f"{candidate.get('fleet_size', '—')} | {q if q is not None else '—'} | "
                     f"{report['primary_bottleneck']} | `{report['content_sha256']}` |")
    return '\n'.join((*lines, ''))


def finalize(directory=HERE, *, root=ROOT, smoke=False):
    """Verify all four evidence artifacts before writing the byte-stable Markdown report."""
    directory = Path(directory)
    freeze = _verified_freeze(directory, root)
    protocol = _verified_protocol(directory, freeze, smoke)
    dev = validate_development(directory / DEV, freeze)
    blind = _read(directory / BLIND)
    recomputed = confirmation_artifact(protocol, blind['runs'])
    if blind != json.loads(json.dumps(recomputed)):
        raise ValueError('Blind confirmation failed custody or inference validation')
    report = _render(freeze, protocol, blind, dev)
    path = directory / REPORT
    path.write_bytes(report.encode('utf-8'))
    return path


def main(argv=None):
    """Finalize production evidence or an explicitly selected smoke directory."""
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', type=Path)
    parser.add_argument('--smoke', action='store_true')
    args = parser.parse_args(argv)
    if args.smoke != (args.out_dir is not None):
        parser.error('--smoke and --out-dir must be used together')
    directory = args.out_dir.resolve() if args.out_dir else HERE
    if args.smoke and (directory == ROOT or ROOT in directory.parents):
        parser.error('Smoke evidence belongs outside the repository')
    print(finalize(directory, smoke=args.smoke).name)


if __name__ == '__main__':
    main()
