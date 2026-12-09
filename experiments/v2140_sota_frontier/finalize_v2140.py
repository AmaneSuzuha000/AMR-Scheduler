"""Verify sealed v2.14.0 evidence and render the convergence delivery report."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

from amr_sched.unified_runtime.ie_workbench import analyze_ie_decision
from experiments.v2130_core_sched_ie.run_wp2_blind_v2130 import _read, digest
from experiments.v2140_sota_frontier import run_wp2_blind_v2140 as wp2
from experiments.v2140_sota_frontier import run_wp3_crclns_v4 as wp3
from experiments.v2140_sota_frontier import run_wp4_physical_closed_loop as wp4

REPORT = 'V2140_CONVERGENCE_DELIVERY_REPORT.md'


def _table(lines, columns, rows):
    lines.extend(('', '| ' + ' | '.join(columns) + ' |', '| ' + ' | '.join('---' for _ in columns) + ' |'))
    lines.extend('| ' + ' | '.join(map(str, row)) + ' |' for row in rows)
    lines.append('')


def _number(value, spec='.4f'):
    return '—' if value is None else format(value, spec)


def _development(lines, dev):
    lines.extend(('## WP1 controller and WP2 development ablation', '',
                  'WP1 covers live causal inputs, commitment-aware dispatch, tiered branch priorities and the '
                  'realized-recipe `ceiling_v2` bounds. M1 governs fleet admission and M3b prioritizes '
                  'kitting-critical transport using live state.', '',
                  f"WP2-Dev promoted `{dev['promotion']['variant']}` as `{dev['promotion']['arm']}` across "
                  f"{len(dev['runs'])} runs. Safety violations {sum(dev['safety_totals'].values())}. "
                  f"`ceiling_v2` inversions {len(dev['ceiling_v2_inversions'])}. "
                  f"Custody conservation failures {dev['conservation_failures']}.", '', dev['promotion']['rule']))
    _table(lines, ('Variant', 'Mean completions', 'Mean 3 h compliance', 'Mean restricted turnaround (min)'), (
        (arm, f"{row['completed_wagons']:.3f}", f"{row['within_3h_from_arrival_rate']:.3%}",
         f"{row['restricted_turnaround_from_arrival_s'] / 60:.3f}")
        for arm, row in sorted(dev['promotion']['means'].items())))


def _confirmation(lines, blind, protocol):
    rows = blind['runs']
    counts = Counter(row['panel'] for row in rows)
    primary = [claim for claim in blind['claims'] if claim['primary']]
    lines.extend(('## WP2 Track 1 sealed Railway03 SLP confirmation', '',
                  f"Mode `{protocol['mode']}`. Executed {len(rows)} runs across {blind['paired_cohort_count']} paired "
                  f"cohorts, with {counts['primary']} primary, {counts['parity']} R1 N=24 parity and "
                  f"{counts['shock']} shock assignments. Production registration specifies 435 runs and 36 Family A claims.", '',
                  'The arrival-compliance denominator includes all eligible exogenous wagon arrivals in '
                  '`[0, shift_end)`. Follow-up observes each eligible wagon for the 3 h arrival endpoint. '
                  'R1 N=24 parity and shocks S1–S3 are exploratory.', '',
                  f"Family A passed {sum(claim['passed'] for claim in primary)} of {len(primary)} observed primary "
                  'claims using exact paired sign tests and Holm correction.', ''))
    for label, metric in (
        ('Completion superiority', 'completed_wagons'),
        ('Turnaround superiority', 'restricted_turnaround_from_arrival_s'),
        ('Arrival-compliance noninferiority (−1.5 pp)', 'within_3h_from_arrival_rate'),
    ):
        claims = [claim for claim in primary if claim['metric'] == metric]
        lines.append(f"- {label} · {sum(claim['passed'] for claim in claims)} / {len(claims)} observed, 12 registered")
    groups = defaultdict(list)
    for row in rows:
        groups[row['panel'], row['shock'], row['regime'], row['fleet'], row['arm']].append(row)
    outcomes = []
    for (panel, shock, regime, fleet, arm), group in sorted(groups.items()):
        eligible = mean(r['eligible_wagons'] for r in group)
        done = mean(r['completed_wagons'] for r in group)
        done_ub = mean(r['ceiling_v2']['max_completed_wagons_ub'] for r in group)
        rate = mean(r['within_3h_from_arrival_rate'] for r in group)
        rate_ub = mean(r['ceiling_v2']['max_within_3h_from_arrival_ub'] / r['eligible_wagons'] for r in group)
        turn = mean(r['restricted_turnaround_from_arrival_s'] for r in group) / 60
        outcomes.append((panel, shock, f'{regime} / {fleet}', arm, len(group), f'{eligible:.2f}',
                         f'{done:.2f}', f'{done_ub:.2f}', f'{done_ub - done:.2f}', f'{rate:.2%}',
                         f'{rate_ub:.2%}', f'{100 * (rate_ub - rate):.2f}', f'{turn:.2f}'))
    _table(lines, ('Panel', 'Shock', 'Stratum / N', 'Arm', 'Runs', 'Eligible', 'Completions', '`ceiling_v2` completion UB',
                   'Completion headroom', '3 h compliance', '`ceiling_v2` 3 h UB', '3 h headroom (pp)',
                   'Restricted turnaround (min)'), outcomes)
    _table(lines, ('Panel', 'Shock', 'Stratum / N', 'Reference', 'Endpoint', 'Margin', 'Mean delta', 'Pairs',
                   'Sign p', 'Sign Holm p', 'Wilcoxon p', 'Wilcoxon Holm p', 'Outcome'), (
        (r['panel'], r['shock'], f"{r['regime']} / {r['fleet']}", r['reference'], r['metric'], f"{r['margin']:g}",
         f"{r['mean_raw_delta']:.6g}", r['pairs'], f"{r['exact_p']:.6g}", _number(r.get('holm_p'), '.6g'),
         f"{r['wilcoxon']['exact_p']:.6g}", _number(r['wilcoxon'].get('holm_p'), '.6g'),
         ('passed' if r['passed'] else 'inconclusive') if r['primary'] else 'exploratory') for r in blind['claims']))


def _economics(lines, pareto):
    lines.extend(('### Family B R1 economic downsizing', '',
                  'Compare N=12 and N=14 against the same arm at N=19. The reliability bound is the exact '
                  'one-sided 95% Clopper–Pearson lower bound for each success criterion and their conjunction.', '',
                  'Fleet purchase-cost delta is `Σ (BOM_class(N) − BOM_class(19)) × unit_cost_class`. '
                  'Charger and facility deltas are separate components outside the vehicle-only calculation. '
                  'The reported unit costs are illustrative relative vehicle purchase-cost units.', '',
                  ', '.join(f'`{name}` {cost:g}' for name, cost in sorted(pareto['unit_cost_assumptions'].items()))))
    cohorts = pareto['cohorts']
    _table(lines, ('Arm', 'N', 'Per-class BOM', 'Vehicle Δ', 'Vehicle Δ %', 'Vehicle cost Δ'), (
        (r['arm'], r['fleet'], ', '.join(f'{name}={n}' for name, n in sorted(r['bom'].items())),
         r['fleet'] - r['reference_fleet'], f"{r['vehicle_count_change_pct']:+.2f}%", f"{r['fleet_cost_delta']:+g}")
        for r in cohorts))
    _table(lines, ('Arm', 'N', 'Criterion', 'Successes / trials', '95% lower bound', 'Lower bound Δ vs N=19'), (
        (r['arm'], r['fleet'], key.replace('_', ' '), f"{stat['successes']} / {stat['trials']}",
         _number(stat['cp_one_sided_95pct_lb'], '.2%'), _number(r['reliability_lb_delta_vs_n19'][key], '+.2%'))
        for r in cohorts for key, stat in sorted(r['reliability'].items())))


def _ie_workbench(lines):
    decision = analyze_ie_decision('railway03_slp', fleet_candidates=(12, 14, 19, 20, 24))
    lines.extend(('### IE Workbench fleet screening', '', decision['screening_disclaimer']))
    _table(lines, ('Rank', 'Fleet N', 'Evidence'), (
        (row['rank'], row['fleet_size'], f"`{row['evidence_status']}`")
        for row in decision['ranked_configurations']))


def _holdout(lines, artifact):
    lines.extend(('## WP3 CRC-LNS v4 sealed holdout', '',
                  f"Mode `{artifact['mode']}`. Verified {artifact['execution_count']} registered schedules. "
                  'Production widths are W ∈ {15, 25, 35, 50}. Each score uses the same verified FIFO fallback. '
                  'First-feasible time includes instance and shop setup through verification of that fallback.'))
    groups = defaultdict(list)
    for row in artifact['rows']:
        groups[row['W'], row['arm']].append(row)
    _table(lines, ('W', 'Arm', 'Feasible / rows', 'Mean time to first feasible (s)', 'Mean objective', 'Mean valid LB',
                   'Mean gap (%)'), (
        (width, arm, f"{sum(r['feasible'] for r in rows)} / {len(rows)}",
         f"{mean(r['time_to_first_feasible_s'] for r in rows):.5f}", f"{mean(r['objective'] for r in rows):.2f}",
         f"{mean(r['lower_bound'] for r in rows):.2f}", f"{mean(r['gap_pct'] for r in rows):.2f}")
        for (width, arm), rows in sorted(groups.items())))
    _table(lines, ('W / panel', 'Reference', 'Pairs', 'Mean paired improvement (%)', 'Wilcoxon p', 'Holm p'), (
        (panel, row['reference'], row['n_pairs'], _number(row['mean_improvement_pct'], '+.3f'),
         _number(row.get('exact_p'), '.6g'), _number(row.get('holm_p'), '.6g'))
        for panel, rows in artifact['comparisons'].items() for row in rows))
    gates = artifact['gates']
    if artifact['mode'] == 'SMOKE':
        status = 'production gates unevaluated in smoke'
    else:
        status = 'passed' if gates['w50_feasibility_100pct'] else 'failed'
    lines.extend((f'1. W=50 feasibility must be 100% across all four registered instances. **{status}**.',
                  '2. Mean paired improvement must be at least 3% against each external reference at W=50 '
                  'and across all holdout widths, with complete pairing.', ''))
    _table(lines, ('Gate 2 panel', 'External reference', 'Mean paired improvement (%)', 'Outcome'), (
        (panel, arm, _number(row['mean_improvement_pct'], '+.3f'),
         'unevaluated' if artifact['mode'] == 'SMOKE' else 'passed' if row['passed'] else 'failed')
        for panel, rows in gates['external_baseline_ge_3pct'].items() for arm, row in rows.items()))


def _physical(lines, artifact):
    lines.extend(('## WP4 MAP02 and Railway03 TCP HIL', '',
                  f"Execution scope `{artifact['execution_scope']}`. MAP02 audits all carrier pairs over "
                  'piecewise-linear motion and uses the native headway audit. The decoupled Railway03 twin '
                  'reports swept single-robot obstacle clearance and matching fresh VDA/Nav2 feedback.'))
    _table(lines, ('Scenario', 'Map', 'CBF samples', 'Guard mediations', 'Minimum continuous clearance (m)',
                   'Collisions', 'CBF violations', 'Commitment violations', 'Custody violations', 'Deadlocks', 'Outcome'), (
        (name, r['map'], r['cbf_evaluations'], r['guard_mediations'], f"{r['min_continuous_clearance_m']:.6f}",
         *(r['safety'][key] for key in ('collisions', 'cbf_violations', 'commitment_violations', 'custody_violations',
                                       'deadlocks')), 'pass' if r['passed'] else 'fail')
        for name, r in artifact['scenarios'].items()))
    p1, p2, p3, p4 = (artifact['scenarios'][name] for name in wp4.SCENARIOS)
    lines.extend((f"P1 delivered {len(p1['deliveries'])} requested load. P2 delivered {len(p2['deliveries'])} loads "
                  f"with {len(p2['opposing_segments'])} opposing segments and {len(p2['spawn_docks'])} distinct standby docks.", '',
                  f"P3 accepted {p3['accepted_feedback_steps']} pose updates at {p3['telemetry_hz']:g} Hz, observed "
                  f"{p3['stopped_feedback_steps']} repeated stopped samples and applied "
                  f"{p3['recovery']['applied_decisions']} upper-scheduler recovery decisions. "
                  'The bridge reconciled committed state both mid-order and after delivery.', '',
                  f"P4 used `{p4['docking_controller']}` and committed fresh stopped-pose custody receipts "
                  f"{', '.join(r['message_id'] for r in p4['handover_records'])}. WMS conservation passed.", '',
                  'BridgeCompatibilityCheck passed static import and entry-point checks for both files.', ''))
    bridge = artifact['BridgeCompatibilityCheck']
    lines.extend(f"- `{name}` · SHA-256 `{row['file']['sha256']}`" for name, row in bridge['files'].items())
    lines.extend(('', 'Hardware scope is the continuous simulator and local TCP twin. Onsite robot commissioning is pending.'))


def finalize(directory=wp2.HERE, *, smoke=False):
    directory = Path(directory)
    freeze = wp2._verified_freeze(directory)
    protocol = wp2._verified_protocol(directory, freeze, smoke)
    dev = wp2.validate_development(wp2.HERE / wp2.DEV, freeze)
    blind = _read(directory / wp2.BLIND)
    recomputed = wp2.confirmation_artifact(protocol, blind['runs'])
    if digest(blind) != digest(recomputed):
        raise ValueError('WP2 confirmation custody or row inference mismatch')
    wp3_freeze, holdout = wp3.verify_holdout(directory, smoke=smoke)
    physical = wp4.verify_artifact(_read(wp4.OUTPUT))
    lines = ['# V2140 Convergence Delivery Report', '', f"Mode `{protocol['mode']}`. "
             f"Hardware boundary `{physical['hardware_boundary']}`. `actuation_enabled=False`.", '',
             'The custody chain uses local, stage-ordered SHA-256 content hashes. External third-party '
             'timestamp certification is absent.', '',
             f"- WP2 algorithm manifest `{freeze['algorithm_sha256']}`",
             f"- WP2 frozen protocol `{protocol['protocol_sha256']}`",
             f"- WP2 development ablation `{dev['content_sha256']}`",
             f"- WP2 row-level confirmation `{blind['content_sha256']}`",
             f"- WP3 CRC-LNS v4 freeze `{wp3_freeze['freeze_sha256']}`",
             f"- WP3 schedule holdout `{holdout['content_sha256']}`",
             f"- WP4 physical closed loop `{physical['content_sha256']}`", '']
    _development(lines, dev)
    _confirmation(lines, blind, protocol)
    _economics(lines, blind['economic_pareto'])
    if not smoke:
        _ie_workbench(lines)
    _holdout(lines, holdout)
    _physical(lines, physical)
    path = directory / REPORT
    path.write_bytes(('\n'.join(lines) + '\n').encode('utf-8'))
    return path


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--smoke', action='store_true')
    parser.add_argument('--out-dir', type=Path)
    args = parser.parse_args(argv)
    if args.smoke != (args.out_dir is not None):
        parser.error('--smoke and --out-dir must be used together')
    directory = args.out_dir.resolve() if args.smoke else wp2.HERE
    if args.smoke and (directory == wp2.ROOT or wp2.ROOT in directory.parents):
        parser.error('Smoke evidence belongs outside the repository')
    print(finalize(directory, smoke=args.smoke).name)


if __name__ == '__main__':
    main()
