"""Render the v2.10.0 evidence report from the experiment artifacts."""
from argparse import ArgumentParser
import json
from pathlib import Path
from statistics import mean

from amr_sched.unified_runtime.hil_transport import DRILLS
from .run_w3_blind_confirmation_v2100 import (
    ARMS, DEV_OUTPUT, DEV_SEEDS, LAYOUT_CELLS, LAYOUTS, OUTPUT, PRODUCTION_CELLS, RECOVERY, SATURATED_METRICS,
    SPEC, T0, T3, T6, T6_BASE, WINDOWS, validate_confirmation,
)

HERE = Path(__file__).resolve().parent
REPORT = 'V2100_CODESIGN_SOTA_REPORT.md'


def _read(directory, name):
    return json.loads((directory / name).read_text(encoding='utf-8'))


def _table(lines, headings, rows):
    lines.extend(('', '| ' + ' | '.join(headings) + ' |', '| ' + ' | '.join('---' for _ in headings) + ' |'))
    for row in rows:
        lines.append('| ' + ' | '.join('—' if value is None else str(value) for value in row) + ' |')
    lines.append('')


def _development_tables(lines, panel):
    if (panel.get('panel_complete') is not True or panel.get('expected_runs') != 60
            or len(panel.get('runs', [])) != 60 or panel.get('seeds') != list(DEV_SEEDS)):
        raise ValueError('W3 development reporting requires the complete 60-run panel')
    lines.extend(('### W3 development panel', '',
                  f"The panel contains 60 production runs with physical feedback. "
                  f"Safety failures: {len(panel['safety_failures'])}. The tables show five paired dev seeds per arm."))
    _production_tables(lines, panel['runs'], ('Regime', 'Arm'),
                       lambda case: tuple(case[2:4]), [(cell, arm) for cell in PRODUCTION_CELLS for arm in ARMS])
    lines.extend(('#### W3 development paired comparisons', ''))
    _comparison_table(lines, (r for r in panel['comparisons']
                              if r['metric'] in {'wagon_completions', 'wheelset_rework_completion_rate'}))


def _production_tables(lines, runs, headings, group_key, keys):
    grouped = {}
    for row in runs:
        grouped.setdefault(group_key(row['case']), []).append(row)
    columns = ('wagon_completions', 'within_3h_from_arrival_ratio', 'within_3h_from_disassembly_ratio',
               'restricted_turnaround_from_arrival_s')
    for window, label in zip(WINDOWS, ('Shift end', 'Post-follow-up')):
        groups = [(key, [r[window] for r in grouped[key]]) for key in keys]
        lines.extend((f'#### {label} production outcomes', ''))
        _table(lines, (*headings, 'Mean completions', 'Within 3 h of arrival', 'Within 3 h of disassembly',
                       'Restricted turnaround from arrival (s)'),
               ((*key, *(round(mean(r[k] for r in rows), 6) for k in columns)) for key, rows in groups))
        lines.extend((f'#### {label} rework trade-offs', ''))
        _table(lines, (*headings, 'Rework completed / offered', 'Mean rework completion rate',
                       'Non-rework completed / offered', 'Rework unfinished', 'Mean rework admission wait (s)'),
               ((*key, f"{sum(r['wheelset_rework_completions'] for r in rows)} / {sum(r['wheelset_rework_offered'] for r in rows)}",
                 round(mean(r['wheelset_rework_completion_rate'] for r in rows), 6),
                 f"{sum(r['non_rework_completions'] for r in rows)} / {sum(r['non_rework_offered'] for r in rows)}",
                 sum(r['wheelset_rework_unfinished_count'] for r in rows), _admission_wait(rows))
                for key, rows in groups))


def _blind_tables(lines, panel):
    production = [row for row in panel['runs'] if row['case'][0] == 'production']
    tracks = (
        ('Track 1 blind production', [(LAYOUTS[0], cell, arm) for cell in PRODUCTION_CELLS for arm in ARMS]),
        ('Track 2A blind production', [(layout, cell, arm) for cell in LAYOUT_CELLS for layout in LAYOUTS
                                       for arm in (T0, T6_BASE, RECOVERY)]),
    )
    for title, keys in tracks:
        lines.extend((f'### {title}', ''))
        _production_tables(lines, production, ('Layout', 'Regime', 'Arm'), lambda case: tuple(case[1:4]), keys)
    lines.extend(('### Track 2B saturated blind cell means', ''))
    groups = [(layout, arm, [r['shift_end'] for r in panel['runs'] if r['case'][:4] == ['saturated', layout, '100_AGV', arm]])
              for layout in LAYOUTS for arm in (T0, T3, T6)]
    _table(lines, ('Layout', 'Planner', 'Runs', *SATURATED_METRICS),
           ((layout, arm, len(rows), *(round(mean(r[k] for r in rows), 6) for k in SATURATED_METRICS))
            for layout, arm, rows in groups))


def _admission_wait(rows):
    admitted = sum(r['wheelset_rework_admitted'] for r in rows)
    if admitted:
        return round(sum(r['wheelset_rework_mean_admission_wait_s'] * r['wheelset_rework_admitted']
                         for r in rows if r['wheelset_rework_admitted']) / admitted, 2)
    return None


def _comparison_table(lines, rows):
    _table(lines, ('Track', 'Regime', 'Window', 'Layout', 'Arm', 'Reference layout', 'Reference arm',
                   'Interaction control layout', 'Endpoint',
                   'Pairs', 'Mean paired delta', 'Wilcoxon p', 'Global Holm p'),
           ((r['track'], r['cell'], r['window'], r['layout'], r['arm'], r['reference_layout'], r['reference_arm'],
             r.get('interaction_control_layout') or '', r['metric'], r['n_pairs'], r['mean_delta'], r['p_value'],
             r['p_holm']) for r in rows))


def render(directory, hil_path):
    blind_path = directory / OUTPUT
    blind = validate_confirmation(_read(directory, OUTPUT), directory / SPEC) if blind_path.exists() else None
    w1 = _read(directory, 'w1_layout_codesign.json')
    w2 = _read(directory, 'w2_crc_lns_v3.json')
    holdout = _read(directory, 'w2_crc_lns_v3_holdout.json')
    hil = json.loads(hil_path.read_text(encoding='utf-8'))
    if not (w1['panel_complete'] and w2['complete'] and holdout['complete']):
        raise ValueError('Complete W1 and W2 experiment artifacts are required')
    lines = ['# v2.10.0 layout co-design, transport scheduling, and dynamic recovery', '',
             '## Layout co-design under fixed G3', '',
             f"W1 contains {w1['expected_runs']['1A']} saturated traffic runs and "
             f"{w1['expected_runs']['1B']} production runs. Physical feedback was "
             f"{'enabled' if w1['protocol']['physical_feedback'] else 'disabled'} for this panel. "
             f"The artifact records {len(w1['safety_failures'])} safety failures.", '',
             'The table reports the registered W1 fused layout and planner reference gates.']
    _table(lines, ('Gate', 'Result'), w1['reference_gates'].items())
    for suite, title, columns in (
            ('1A', 'Saturated traffic per cell', ('jobs_per_hour', 'reservation_wait_share', 'mean_traveling')),
            ('1B', 'Production per cell', ('wagon_completions', 'within_3h_from_arrival_ratio',
                                          'restricted_turnaround_from_arrival_s'))):
        lines.extend((f'### {title}', ''))
        _table(lines, ('Layout', 'Planner', 'Fleet or regime', 'Pairs', *columns),
               ((r['layout'], r['planner'], r['cell'], r['n'], *(r[k] for k in columns))
                for r in w1['cell_means'] if r['suite'] == suite))
    lines.extend(('## Frozen CRC-LNS v3 scheduling evaluation', '',
                  'The 50-instance development panel informed a search revision before all 50 v3 runs were '
                  'refreshed; its six Holm-adjusted comparisons are therefore **exploratory (post-revision)**. '
                  'The 12-instance unseen holdout evaluated the frozen solver with zero tuning and independent '
                  'schedule verification; its six Holm-adjusted comparisons are **confirmatory**. '
                  'Negative paired differences favor CRC-LNS v3. Holm correction covers six comparisons per panel.'))
    _table(lines, ('Panel', 'Instances', 'Verified schedules', 'Dual-certified', 'Verifier violations',
                   'Negative bound gaps', 'Budget overruns', 'Largest overrun in seconds'),
           ((name, d['instances'], d['schedules'], d['dual_certified_instances'], d['verifier_violations'],
             d['negative_bound_gaps'], d['search_budget_overruns'], d['max_budget_overrun_s'])
            for name, d in (('Exploratory development (post-revision)', w2['summary']),
                            ('Confirmatory unseen holdout', holdout['summary']))))
    for name, panel in (('Exploratory development (post-revision)', w2), ('Confirmatory unseen holdout', holdout)):
        lines.extend((f'### {name} paired objective comparisons', ''))
        _table(lines, ('Comparator', 'Wins', 'Ties', 'Losses', 'Mean delta', '95% paired bootstrap CI',
                       'Wilcoxon p', 'Holm p'), ((arm, r['wins'], r['ties'], r['losses'], r['mean_paired_delta'],
                        r['mean_paired_delta_ci95'], r['wilcoxon_p'], r['holm_p']) for arm, r in panel['comparisons'].items()))
    lines.extend(('## Online scheduling and dynamic recovery confirmation', ''))
    if (directory / DEV_OUTPUT).is_file():
        _development_tables(lines, _read(directory, DEV_OUTPUT))
    if blind is not None:
        lines.extend((f"The completed panel contains {blind['expected_runs']} runs. "
                      f"The full-run safety gate returned `{blind['safety_pass']}`.", '',
                      f"Frozen protocol SHA-256 `{blind['frozen_protocol_sha256']}`.", '',
                      'Safety counters include the common follow-up window where applicable.'))
        _table(lines, ('Suite', 'Runs', 'Check', 'Applicable runs', 'Violations'),
               ((suite, details['runs'], check, audit['applicable_runs'], audit['violations'])
                for suite, details in blind['applicable_safety_split'].items()
                for check, audit in details['checks'].items()))
        _table(lines, ('Shock regime', 'Primary superiority gate'), blind['primary_gates'].items())
        _blind_tables(lines, blind)
        lines.extend(('### W3 blind paired comparisons', '',
                      'Track 2B interaction rows subtract the arm-versus-reference effect in the control layout.'))
        _comparison_table(lines, blind['comparisons'])
    else:
        lines.extend(('W3 blind confirmation is pending. The planned panel has 560 production runs with physical '
                      'feedback and 120 saturated G3 traffic runs. Confirmation estimates, their adjusted '
                      'p-values, and realized safety applicability counts are pending.', ''))
    lines.extend(('## Closed-loop HIL protocol exercise', '',
                  'A simulated robot twin exchanged telemetry and commands with the bridge over local TCP. '
                  f"The artifact declares `{hil['validation_tier']}` with actuation set to `{hil['actuation_enabled']}`."))
    drills = hil['drills']
    if tuple(row['drill'] for row in drills) != DRILLS:
        raise ValueError('HIL reporting requires each registered drill in order')
    _table(lines, ('Drill', 'Worker mode', 'Pose samples', 'SE(2) residual (m)', 'Fault count', 'Recovery scope',
                   'Status', 'Actuation'),
           ((row['drill'], row.get('worker_mode', 'subprocess'), row['pose_samples'], row['se2_residual_m'],
             row['fault_count'], row['recovery_scope'], row['status'], row['actuation_enabled']) for row in drills))
    lines.extend(('### Evidence artifacts', '',
                  '- [W1 layout co-design](w1_layout_codesign.json)',
                  '- [W2 CRC-LNS v3 development panel](w2_crc_lns_v3.json)',
                  '- [W2 CRC-LNS v3 holdout](w2_crc_lns_v3_holdout.json)',
                  f'- [Closed-loop HIL audit]({hil_path.name})'))
    if (directory / DEV_OUTPUT).is_file():
        lines.append(f'- [W3 development panel]({DEV_OUTPUT})')
    if blind_path.exists():
        lines.append(f'- [W3 confirmation]({blind_path.name})')
    return '\n'.join(lines) + '\n'


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', type=Path, default=HERE)
    parser.add_argument('--hil-audit', type=Path)
    args = parser.parse_args()
    hil = args.hil_audit or args.out_dir / 'w4_hil_closed_loop_audit.json'
    output = args.out_dir / REPORT
    output.write_text(render(args.out_dir, hil), encoding='utf-8', newline='\n')
    print(output.name)


if __name__ == '__main__':
    main()
