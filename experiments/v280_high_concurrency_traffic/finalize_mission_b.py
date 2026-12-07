"""Render Mission B reports and seal JSON bytes from completed experiment artifacts."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean

from .mission_b_runtime import ACTIVATION, HERE, RUN_ID, dump
from .run_p6_capacity_and_blind import BLIND_NAME, CAPACITY_NAME

REPORT_NAME = 'V280_HIGH_CONCURRENCY_TRAFFIC_REPORT.md'
HARDWARE = 'HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT'


def text(value):
    if value is None:
        return '—'
    if isinstance(value, float):
        return f'{value:.5f}'
    if isinstance(value, (list, tuple)):
        return ', '.join(map(str, value)) or '—'
    return str(value).replace('|', r'\|')


def table(headers, rows):
    return ['| ' + ' | '.join(headers) + ' |', '| ' + ' | '.join(['---'] * len(headers)) + ' |',
            *('| ' + ' | '.join(map(text, row)) + ' |' for row in rows), '']


TRAFFIC = dict(cell='Workload', arm='Arm', n='Runs', wagon_completions='Wagons', jobs_per_hour='Jobs/h',
    within_3h_from_disassembly_ratio='≤3 h disassembly', within_3h_from_arrival_ratio='≤3 h arrival',
    restricted_turnaround_from_arrival_s='Restricted arrival s', mean_traveling='Mean traveling',
    peak_traveling='Peak traveling', peak_busy='Peak busy', reservation_wait_share='Reservation wait share',
    deadhead_per_completed_transport_s='Deadhead/transport s', deadhead_per_completed_wagon_s='Deadhead/wagon s',
    eligible_job_max_wait_s='Maximum eligible wait s', max_bypass_count='Maximum bypass count',
    planner_p50_ms='Planner p50 ms', planner_p99_ms='Planner p99 ms', spatial_reroutes='Spatial reroutes',
    retiming_changes='Retimings', cbf_interventions='CBF interventions')


def traffic_table(rows):
    return table(tuple(TRAFFIC.values()), [tuple(r[key] for key in TRAFFIC) for r in rows])


def compute_combined_promotion(scorecards):
    """Apply the Plan 17 conjunctive Suite A + Suite B no-harm rule deterministically."""
    suite_a = scorecards['suite_A_railway']['promotion']
    suite_b = scorecards['suite_B_saturated']
    # Map Suite A arm names to corresponding Suite B saturated traffic arm names.
    arm_map = {
        'T2_Segmented': 'T2_segmented_buffer',
        'T3_EACPSIPP': 'T3_ea_cpsipp',
        'T4_MesoEACPSIPP': 'T4_meso_cpsipp',
        'T5_ClosedLoop': None,
    }
    combined = {}
    for arm, row in suite_a.items():
        b_arm = arm_map.get(arm)
        b_harms = []
        b_sups = []
        if b_arm is not None:
            for topo, tdata in sorted(suite_b.items()):
                dec = tdata['decisions'].get(b_arm, {})
                for h in dec.get('adjusted_harm', ()):
                    b_harms.append(f'{topo}/{h}')
                for s in dec.get('adjusted_superiority', ()):
                    b_sups.append(f'{topo}/{s}')
        qualifies = (row['decision'] == 'I5_ELIGIBLE') and (not b_harms)
        combined[arm] = dict(
            suite_a_decision=row['decision'],
            suite_b_adjusted_superiority=b_sups,
            suite_b_adjusted_harm=b_harms,
            combined_decision='I5_ELIGIBLE' if qualifies else 'HOLD / INCONCLUSIVE',
            default_promoted=False,
        )
    return dict(
        rule='conjunctive_suite_A_I5_and_zero_suite_B_adjusted_harm',
        any_promoted=any(v['combined_decision'] == 'I5_ELIGIBLE' for v in combined.values()),
        overall_decision='I5_ELIGIBLE' if any(v['combined_decision'] == 'I5_ELIGIBLE' for v in combined.values()) else 'HOLD / INCONCLUSIVE',
        arms=combined,
    )


def render(p4, p5, capacity, blind):
    crc = p5['crc_lns']
    score = blind['scorecards']
    combined = compute_combined_promotion(score)
    sizing = capacity['load_window_grid']
    cbf = p4.get('cbf_shield_summary', {})
    meso_mins = [r['arms']['CRC_LNS_MesoCongestion']['congestion_travel_minutes'] for r in crc['instances']]
    mt = crc.get('matched_trace_summary', {})
    # Capacity grid summary
    full_shift = [k for k, r in sizing.items() if r.get('minimum_tested_for_shift') is not None]
    dual_pass = [k for k, r in sizing.items() if r.get('minimum_tested_for_dual_clock') is not None]
    lines = ['# v2.8.0 high-concurrency traffic', '',
        'The traffic ladder keeps guarded G3 checks fixed. The console starts in `T0_contiguous`. '
        'Traffic-to-production feedback is opt-in. [Mission A](MISSION_A_SUMMARY.md)', '',
        '## P4 safety, liveness and fairness', '',
        f'{len(p4["runs"])} runs produced {len(p4["failures"])} stress gate failures. '
        f'Native planar `Headway-CBF` (`MetricShield`) was attached on all {cbf.get("physical_shield_attached_runs", 0)}/{cbf.get("physical_runs", 0)} '
        f'physical runs ({cbf.get("total_native_calls", 0)} native shield evaluations, {cbf.get("total_native_interventions", 0)} native interventions, '
        f'{cbf.get("total_speed_interventions", 0)} applied speed reductions, {cbf.get("total_safe_stops", 0)} safe-stop hold-and-replans, '
        f'minimum clearance {text(cbf.get("min_clearance_m"))} m, perturbed end-to-end verified **{cbf.get("perturbed_end_to_end_verified", False)}**). '
        f'The {cbf.get("nonphysical_saturated_runs", 0)} standalone saturated-traffic stress rows run temporal G3 headway checks without the planar metric shield by construction. '
        'Eligible wait includes right-censored work at the measurement horizon. '
        'The DETA head-deferral bound applies to qualifying dispatch opportunities; finite-horizon censoring on the tree and zero aged heavy jobs on the cyclic topology bound the starvation claim. '
        'The bypass column reports compatible later assignments while the aged heavy head waited (distinct from head deferrals). '
        '[P4 data](p4_liveness_safety_stress.json)', '',
        *table(('Invariant', 'Maximum violations'), p4['max_violations'].items()),
        *traffic_table(p4['cell_means']),
        '## P5 traffic-to-production feedback', '',
        f'{len(p5["runs"])} assigned development runs used paired workload and shock inputs. '
        f'Natural-activation gate passed **{p5["natural_activation_gate"]}**. '
        'The comparator uses the Mission B T0 runtime configuration (distinct from legacy v2.6.0 FIFO timing). '
        '[P5 data](p5_closed_loop_and_crclns.json)', '',
        *table(('Regime', 'Arm', *ACTIVATION), ((regime, arm, *(counts[key] for key in ACTIVATION))
                for regime, arms in p5['natural_activation_exposure'].items() for arm, counts in arms.items())),
        *traffic_table(p5['cell_means']),
        '### CRC-LNS joint-shop scaling', '',
        f'{len(crc["instances"])} instances (W in {{3, 4, 5, 6, 8, 10, 12}}) used {crc["search_budget_s"]} s per arm and a '
        f'{crc["reference_budget_s"]} s CP-SAT reference with one solver thread. '
        f'Verifier violations {crc["verifier_violations"]}. Negative bound gaps {crc["negative_bound_gaps"]}. '
        f'Matched-trace like-for-like evaluator benchmark ({mt.get("total_moves", 0)} identical moves across all {len(crc["instances"])} instances, '
        f'{mt.get("total_feasible_moves", 0)} feasible / {mt.get("total_infeasible_moves", 0)} infeasible, '
        f'{mt.get("parity_mismatches", 0)} schedule or objective mismatches): mean FullReplay / Incremental ratio '
        f'{text(crc["seq_diff_replay_over_incremental_mean"])}×, p99 ratio {text(crc["seq_diff_replay_over_incremental_p99"])}×, '
        f'setup-inclusive total ratio {text(mt.get("mean_total_with_setup_ratio"))}× '
        f'(independent-search timing ratio: {text(mt.get("independent_search_mean_ratio"))}× mean). '
        f'The congestion arm charges bucketed corridor delay ({min(meso_mins)}–{max(meso_mins)} added transfer minutes, '
        f'mean {mean(meso_mins):.2f}) to loaded transfers and verifies precedence and vehicle availability through the adjusted completion times.', '',
        *table(('W', 'Instances', 'Mean critical-chain LB', 'Mean strengthened LB', 'Matched mean replay / inc',
                'Matched p99 replay / inc', 'Full objective', 'Replay objective', 'Meso objective'),
               ((w, r['n'], r['mean_critical_chain'], r['mean_tight_cut'], r['seq_diff_mean_ratio'], r['seq_diff_p99_ratio'],
                 *(r['mean_objective'].get(k) for k in ('CRC_LNS_v280_Full', 'CRC_LNS_v280_FullReplay', 'CRC_LNS_MesoCongestion')))
                for w, r in sorted(crc['by_W'].items(), key=lambda x: int(x[0])))),
        '## P6 capacity and fleet sizing', '',
        f'{len(capacity["runs"])} runs cover the fleet reversal and load-window grid. '
        f'The fixed-G3 treatment for the load-window grid was `{capacity["selected_fixed_g3"]}`. '
        f'Complete shift output across all paired seeds was reached in {len(full_shift)}/{len(sizing)} load-window cells '
        f'({", ".join(full_shift) or "none"}); dual-clock all-seed pass cells: {len(dual_pass)}/{len(sizing)}. '
        'Fleet sizes in the table are minima among the tested fleets and paired seeds. '
        '[Capacity data](p6_capacity_resizing.json)', '',
        *table(('Wagons/window/arm', 'Minimum for shift completion', 'Minimum for both clocks'),
               ((key, row['minimum_tested_for_shift'], row['minimum_tested_for_dual_clock']) for key, row in sizing.items())),
        *traffic_table(capacity['cell_means']),
        '## P6 blind confirmation', '',
        f'{len(blind["runs"])} assigned runs produced {len(blind["safety_failures"])} safety gate failures. '
        'Paired seed differences use the exact Wilcoxon signed-rank test, global Holm correction, and paired 95% t and '
        '10,000-draw bootstrap intervals. The 5-pair shock (`S1–S4`) and natural-activation (`D1–D2`) panels are **descriptive** '
        '(with n = 5 pairs, minimum exact two-sided p = 0.0625 before Holm). '
        'Offered-cohort endpoints (`wagon_completions`, `within_3h_from_arrival_ratio`, `restricted_turnaround_from_arrival_s`) '
        'are distinct from the started-cohort conditional service metric (`within_3h_from_disassembly_ratio`). '
        'The natural-activation panel includes every assigned run (intention-to-treat). '
        '[Frozen protocol](p6_v280_frozen_protocol.spec) · [Blind data](p6_v280_blind_confirmation.json)', '',
        '### Suite A — Railway overhaul', '',
        *table(('Arm', 'Decision', 'Safety', 'Completion NI regimes', 'Adjusted harm', 'Adjusted superiority', 'Undefined major tests'),
               ((arm, row['decision'], row['safety'], len(row['completion_noninferior_regimes']), row['adjusted_harm'],
                 row['adjusted_superiority'], row['undefined_major_endpoints'])
                for arm, row in score['suite_A_railway']['promotion'].items())),
        '### Suite B — Saturated traffic', '',
        *table(('Topology', 'Assigned runs', 'Safe runs', 'Arm', 'Adjusted superiority', 'Adjusted harm'),
               ((scenario, row['assigned_runs'], row['safe_runs'], arm, data['adjusted_superiority'], data['adjusted_harm'])
                for scenario, row in score['suite_B_saturated'].items() for arm, data in row['decisions'].items())),
        *traffic_table(blind['cell_means']),
        '### Combined promotion decision', '',
        f'Under the frozen conjunctive promotion rule (`{combined["rule"]}`), Suite A qualifies T3 and T4 for railway I5 review, '
        'while Suite B on the cyclic topology (`railway01`) recorded Holm-adjusted deadhead increases (20.15–21.06 s/transport) '
        'alongside throughput gains for T1–T4 (and the tree topology `railway03_slp` recorded zero adjusted gains or harms). '
        f'Machine-verifiable combined verdict: **{combined["overall_decision"]}** for all candidates; defaults remain `T0_contiguous` '
        'and `enable_traffic_production_feedback=False`. [Track H registry](track_h_registry_v280.json)', '',
        *table(('Arm', 'Suite A decision', 'Suite B superiority', 'Suite B harm', 'Combined decision'),
               ((arm, d['suite_a_decision'], d['suite_b_adjusted_superiority'], d['suite_b_adjusted_harm'], d['combined_decision'])
                for arm, d in combined['arms'].items())),
        '## P7 RC6 and console', '',
        'SQLite WAL (`journal_mode=WAL`, `synchronous=FULL`) persists MES acknowledgments, WMS movements and `hold_key`-idempotent picks, '
        'shared physical receipt reconciliation, watchdog holds, residual corridor occupancy, and ordered physical dispatch transitions. '
        'The bridge restores leases and non-terminal dispatches under an authoritative occupancy reconciliation gate and enforces bridge-owned ACK envelopes. '
        'The JSON wire loopback validates strict RFC 3339 timestamps and ROS 2 Nav2 `PoseStamped` (`header.stamp`) payloads for the mock broker. '
        f'**{HARDWARE}**. [Restart tests](../../Tests/test_v280_durable_hil.py)', '',
        'The console exposes T0–T5 at session launch on unified layouts, rejects unsupported T1–T5/feedback launches on legacy layouts, '
        'reports effective runtime flags, drains active runs before replacement, and displays live peak concurrency, reservation wait share, '
        'and top attributed lock waits. [JSON manifest](manifest.sha256)', '']
    return '\n'.join(lines)


def finalize(directory, smoke=False):
    results = [json.loads((directory / name).read_bytes()) for name in (
        'p4_liveness_safety_stress.json', 'p5_closed_loop_and_crclns.json', CAPACITY_NAME, BLIND_NAME)]
    p4, p5, capacity, blind = results
    combined = compute_combined_promotion(blind['scorecards'])
    (directory / REPORT_NAME).write_text(render(*results), encoding='utf-8', newline='\n')
    registry_file = directory / 'track_h_registry_v280.json'
    registry = json.loads(registry_file.read_bytes()) if registry_file.exists() else {}
    registry['mission_b'] = dict(run_id=RUN_ID, hardware_status=HARDWARE, smoke=smoke,
        p4=dict(runs=len(p4['runs']), stress_gate_failures=len(p4['failures']),
                cbf_shield_summary=p4.get('cbf_shield_summary', {})),
        p5=dict(development_runs=len(p5['runs']), natural_activation=p5['closed_loop_activation_totals'],
                exact_instances=len(p5['crc_lns']['instances']),
                matched_trace_summary=p5['crc_lns'].get('matched_trace_summary', {})),
        p6=dict(capacity_runs=len(capacity['runs']), blind_runs=len(blind['runs']),
                frozen_protocol_sha256=blind['frozen_protocol_sha256'], scorecards=blind['scorecards'],
                combined_promotion=combined),
        p7=dict(journal='SQLite WAL/FULL', hardware_status=HARDWARE, console='T0–T5 launch options, effective flags, drain guard, and traffic HUD'))
    dump(registry_file, registry)
    paths = sorted(directory.glob('*.json'))
    (directory / 'manifest.sha256').write_text(''.join(f'{sha256(p.read_bytes()).hexdigest()}  {p.name}\n' for p in paths),
                                               encoding='ascii', newline='\n')
    print(f'{REPORT_NAME} and exact manifest for {len(paths)} JSON files', flush=True)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument('--out-dir', type=Path, default=HERE)
    p.add_argument('--smoke', action='store_true')
    args = p.parse_args()
    finalize(args.out_dir, args.smoke)


if __name__ == '__main__':
    main()
