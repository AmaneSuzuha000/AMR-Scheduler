"""Deterministic renderer for V290_WORLD_SOTA_REPORT.md, track_h_registry_v290.json, and manifest.sha256."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from statistics import mean

from experiments.v280_high_concurrency_traffic.mission_b_runtime import dump
from experiments.v290_world_sota.run_w3_blind_confirmation_v290 import safe_v290

HERE = Path(__file__).parent
W2_FILE = 'w2_crc_lns_v290.json'
W3_SPEC = 'p_v290_frozen_protocol.spec'
W3_FILE = 'w3_v290_blind_confirmation.json'
REG_FILE = 'track_h_registry_v290.json'
REPORT_FILE = 'V290_WORLD_SOTA_REPORT.md'
MANIFEST_FILE = 'manifest.sha256'


def _fmt(val, digits: int = 2) -> str:
    if val is None:
        return 'N/A'
    return f'{val:.{digits}f}'


def render_report(w2: dict, w3: dict, spec: dict) -> str:
    s2 = w2['summary']
    sc = w3['scorecards']
    suite_a = [r for r in w3['runs'] if r['suite'].startswith('A_')]
    suite_b = [r for r in w3['runs'] if r['suite'] == 'B_saturated']
    passed_a = sum(safe_v290(r) and r['physical_shield_evaluated'] for r in suite_a)
    passed_b = sum(map(safe_v290, suite_b))
    unapplied = sum(r['cbf_unapplied_interventions'] for r in suite_a)
    lines = [
        '# v2.9.0 World-SOTA Convergence Report (Plan v18)',
        '',
        '## 1. Custody & Governance',
        '',
        "- **Runtime Defaults & HIL Status**: Live defaults remain `traffic_planner_mode='T0_contiguous'` "
        'and `enable_traffic_production_feedback=False`; hardware status remains '
        '`HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT`.',
        f'- **Frozen Protocol SHA-256**: `{spec["frozen_protocol_sha256"]}`',
        f'- **Case Plan SHA-256**: `{spec["case_plan_sha256"]}`',
        f'- Blind confirmation used `{spec["seeds"][0]}..{spec["seeds"][-1]}` ({len(spec["seeds"])} unseen seeds, '
        f'{len(w3["runs"])} total runs, {len(w3["safety_failures"])} safety failures).',
        f'- Panel coverage recorded `panel_complete={w3["panel_complete"]}`, '
        f'{w3["missing_cases_count"]} missing cases, and {w3["duplicate_cases_count"]} duplicate cases.',
        f'- {passed_a}/{len(suite_a)} Suite A production runs passed all safety, G3, conservation, BOM, '
        f'and physical CBF shield gates ({unapplied} unapplied CBF interventions). '
        f'{passed_b}/{len(suite_b)} Suite B saturated-traffic runs passed all applicable traffic, G3, '
        'and conservation invariants (`bom_gate_applicable=False`, `physical_shield_evaluated=False`).',
        f'- Exact joint shop scaling covered {s2["instances"]} instances across `W in {s2["widths"]}` '
        f'({s2["search_budget_s"]:.0f}s single-thread search vs {s2["reference_budget_s"]:.0f}s CP-SAT reference, '
        f'{s2["verifier_violations"]} verifier violations, {s2["negative_bound_gaps"]} negative bound gaps).',
        '',
        '## 2. Dual-Track Pre-Registered Blind Confirmation Scorecards',
        '',
        '### 2.1 Combined Conjunctive Dual-Track Promotion (`I5`)',
        '',
        '| Arm | Mapped Traffic Mode | Suite A (`R1..R5_Cal`) | Suite B Harms (Tree + Cyclic) | Suite B Cyclic Superiority | Combined Dual-Track Decision |',
        '| --- | --- | --- | --- | --- | --- |',
    ]
    for arm, card in sc['combined_promotion'].items():
        harms = ', '.join(card['suite_B_adjusted_harm']) if card['suite_B_adjusted_harm'] else 'None (0)'
        cyc_sup = ', '.join(card['suite_B_cyclic_superiority']) if card['suite_B_cyclic_superiority'] else 'None'
        lines.append(
            f'| `{arm}` | `{card["mapped_traffic_mode"]}` | **{card["suite_A_decision"]}** | {harms} | {cyc_sup} | **{card["decision"]}** |'
        )

    lines += [
        '',
        '### 2.2 Suite A Railway Production Scorecard (`R1..R5_Cal`, 20 Blind Seeds)',
        '',
        '| Arm | Decision | Safety | Completion NI Regimes | Adjusted Harms (Major) | Adjusted Superiority |',
        '| --- | --- | --- | --- | --- | --- |',
    ]
    for arm, card in sc['suite_A_railway']['promotion'].items():
        ni = f'{len(card["completion_noninferior_regimes"])}/5'
        harms = ', '.join(card['adjusted_harm']) if card['adjusted_harm'] else 'None (0)'
        sup = ', '.join(card['adjusted_superiority'][:6]) + (
            f' (+{len(card["adjusted_superiority"]) - 6} more)' if len(card['adjusted_superiority']) > 6 else ''
        ) if card['adjusted_superiority'] else 'None'
        lines.append(f'| `{arm}` | **{card["decision"]}** | `{card["safety"]}` | {ni} | {harms} | {sup} |')

    lines += [
        '',
        '### 2.3 Suite B Saturated High-Concurrency Traffic (`railway03_slp` Tree & `railway01` Cyclic, 100 AGVs, 7200s, 20 Blind Seeds)',
        '',
        '| Topology | Arm | Jobs/h | Deadhead/Transport (s) | Wait Share | Mean Traveling | p50 Latency (ms) | Holm Superiority vs T0 | Holm Harms vs T0 |',
        '| --- | --- | --- | --- | --- | --- | --- | --- | --- |',
    ]
    cm = {(r['cell'], r['arm']): r for r in w3['cell_means']}
    for topo in ('railway03_slp', 'railway01'):
        for mode in ('T0_contiguous', 'T3_ea_cpsipp', 'T6_sgm_memir'):
            row = cm.get((topo, mode), {})
            dec = sc['suite_B_saturated'][topo]['decisions'].get(mode, {})
            sup = ', '.join(dec.get('adjusted_superiority', ())) if mode != 'T0_contiguous' else 'Baseline'
            hrm = ', '.join(dec.get('adjusted_harm', ())) if mode != 'T0_contiguous' else 'Baseline'
            lines.append(
                f'| `{topo}` | `{mode}` | {_fmt(row.get("jobs_per_hour"))} | '
                f'{_fmt(row.get("deadhead_per_completed_transport_s"))} | '
                f'{_fmt(row.get("reservation_wait_share"), 4)} | {_fmt(row.get("mean_traveling"), 3)} | '
                f'{_fmt(row.get("planner_p50_ms"), 1)} | {sup or "None"} | {hrm or "None (0)"} |'
            )

    # Head-to-head T6 vs T3 on cyclic railway01 deadhead
    h2h = [
        c for c in w3['comparisons']
        if c['suite'] == 'B_saturated' and c['cell'] == 'railway01'
        and c['arm'] == 'T6_sgm_memir' and c['comparator'] == 'T3_ea_cpsipp'
    ]
    if h2h:
        lines += ['', '#### Cyclic `railway01` Direct Paired Comparison: `T6_sgm_memir` vs `T3_ea_cpsipp`', '']
        deadhead_key = 'deadhead_per_completed_transport_s'
        t0, t3, t6 = (cm['railway01', mode][deadhead_key] for mode in ('T0_contiguous', 'T3_ea_cpsipp', 'T6_sgm_memir'))
        for c in h2h:
            if c['raw_p'] is None:
                continue
            if c['endpoint'] == deadhead_key and t0 is not None and t3 > t0:
                pct = 100.0 * (t3 - t6) / (t3 - t0)
                lines.append(
                    f'- `T6_sgm_memir` reduced mean deadhead inflation above `T0_contiguous` by {pct:.1f}% '
                    f'versus `T3_ea_cpsipp` ({c["mean_delta"]:+.2f} s/transport, Holm `p={c["p_holm"]}`, '
                    f'95% t-CI `[{c["t_ci95"][0]:+.3f}, {c["t_ci95"][1]:+.3f}]`).'
                )
                continue
            lines.append(
                f'- `{c["endpoint"]}` mean delta `{c["mean_delta"]:+.3f}` '
                f'(`T6={c["arm_mean"]:.3f}` vs `T3={c["comparator_mean"]:.3f}`), '
                f'Holm `p={c["p_holm"]:.4g}`, 95% t-CI `[{c["t_ci95"][0]:+.3f}, {c["t_ci95"][1]:+.3f}]`.'
            )

    lines += [
        '',
        '### 2.4 Suite A Descriptive Natural-Activation Exposure (`D1` & `D2`, 5 Blind Seeds)',
        '',
        '| Cell | Arm | CVCR Evals | CVCR Accepted | PDG Detected | PDG Escapes | Preventive Defers |',
        '| --- | --- | --- | --- | --- | --- | --- |',
    ]
    for cell, arms in sc['suite_A_railway']['natural_activation'].items():
        for arm, act in arms.items():
            lines.append(
                f'| `{cell}` | `{arm}` | {act["cvcr_evaluations"]} | {act["cvcr_accepted_swaps"]} | '
                f'{act["pdg_episodes_detected"]} | {act["pdg_escapes"]} | {act["rc5_preventive_defers"]} |'
            )

    lines += [
        '',
        '## 3. W2 Exact-Certified `CRC-LNS v2.9.0` Scaling (`W in {3..15}`, 40 Instances)',
        '',
        f'- **Overall Wins/Ties/Losses (`v2.9.0 15s` vs `v2.8.0 15s`)**: `{s2["overall_v290_wins_vs_v280"]}/{s2["overall_v290_ties_vs_v280"]}/{s2["overall_v290_losses_vs_v280"]}`',
        f'- **Overall Wins/Ties/Losses (`v2.9.0 15s` vs `CP-SAT 60s`)**: `{s2["overall_v290_wins_vs_ref"]}/{s2["overall_v290_ties_vs_ref"]}/{s2["overall_v290_losses_vs_ref"]}`',
        f'- **Large-Scale (`W=8..15`) Mean Objective Delta**: `{s2["large_W8_15_mean_delta_vs_v280"]:+.1f}` vs `v2.8.0`, `{s2["large_W8_15_mean_delta_vs_ref"]:+.1f}` vs `CP-SAT 60s`',
        f'- **Exact Lower-Bound Soundness**: `optimal_instances={s2["exact_lb_soundness"]["optimal_instances"]}`, `all_ti_lp_le_exact_opt={s2["exact_lb_soundness"]["all_ti_lp_le_exact_opt"]}`, `negative_bound_gaps={s2["negative_bound_gaps"]}`',
        f'- **Matched-Trace Incremental Parity**: `{s2["matched_trace_summary"]["total_moves"]}` moves, `{s2["matched_trace_summary"]["parity_mismatches"]}` mismatches, `{s2["matched_trace_summary"]["mean_ratio"]:.3f}x` mean / `{s2["matched_trace_summary"]["total_with_setup_ratio"]:.3f}x` setup-inclusive / `{s2["matched_trace_summary"]["p99_ratio"]:.3f}x` p99 speedup',
        '',
        '- **TI-LP Only** averages the Sousa-Wolsey time-indexed LP bound at each width. '
        '**Composite LB v2.9.0** averages `max(v2.8.0 cuts, Sousa-Wolsey TI-LP) + c * deadhead_lower_bound`. '
        '`deadhead_lower_bound` uses per-task minimum transitions with a fleet-size correction.',
        '',
        '| W | n | LB v2.8.0 | TI-LP Only | Composite LB v2.9.0 | LB Gain | Ref 60s | CRC-LNS v2.8.0 (15s) | CRC-LNS v2.9.0 (15s) | Delta (v290-v280) | Certified Gap v2.9.0 | Bay/AGV Swaps |',
        '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |',
    ]
    for w_str, row in sorted(w2['by_W'].items(), key=lambda kv: int(kv[0])):
        bounds = [r['lower_bounds'] for r in w2['instances'] if r['W'] == int(w_str)]
        ti_lp = mean(b['time_indexed_lp'] for b in bounds)
        composite = mean(b['tight'] for b in bounds)
        lines.append(
            f'| `{w_str}` | {row["n"]} | {row["mean_lb_v280"]:.1f} | {ti_lp:.1f} | **{composite:.1f}** | '
            f'+{row["lb_gain_pct"]:.1f}% | {row["mean_ref_60s"]:.1f} | {row["mean_v280_15s"]:.1f} | '
            f'**{row["mean_v290_15s"]:.1f}** | {row["mean_delta_v290_vs_v280"]:+.1f} | '
            f'{row["mean_gap_v290_pct"]:.1f}% | {row["bay_swaps_total"]}/{row["agv_swaps_total"]} |'
        )
    lines.append('')
    return '\n'.join(lines)


def build_registry(w2: dict, w3: dict, spec: dict) -> dict:
    sc = w3['scorecards']
    return dict(
        schema='amr.track_h_registry.v290',
        version='2.9.0',
        frozen_protocol_sha256=spec['frozen_protocol_sha256'],
        w2_summary=w2['summary'],
        panel_complete=w3['panel_complete'],
        missing_cases_count=w3['missing_cases_count'],
        duplicate_cases_count=w3['duplicate_cases_count'],
        suite_A_promotion=sc['suite_A_railway']['promotion'],
        suite_B_saturated=sc['suite_B_saturated'],
        combined_promotion=sc['combined_promotion'],
        defaults=dict(traffic_planner_mode='T0_contiguous', enable_traffic_production_feedback=False),
        hil_status='HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT',
    )


def finalize(out_dir: Path = HERE) -> None:
    w2 = json.loads((out_dir / W2_FILE).read_bytes())
    w3 = json.loads((out_dir / W3_FILE).read_bytes())
    spec = json.loads((out_dir / W3_SPEC).read_bytes())
    report = render_report(w2, w3, spec)
    (out_dir / REPORT_FILE).write_text(report, encoding='utf-8', newline='\n')
    reg = build_registry(w2, w3, spec)
    dump(out_dir / REG_FILE, reg)
    tracked = (W2_FILE, W3_SPEC, W3_FILE, REG_FILE, REPORT_FILE)
    manifest_lines = [
        f'{sha256((out_dir / name).read_bytes()).hexdigest()}  {name}'
        for name in tracked
    ]
    (out_dir / MANIFEST_FILE).write_text('\n'.join(manifest_lines) + '\n', encoding='utf-8', newline='\n')
    print(f'Finalized v2.9.0 artifacts & manifest.sha256 ({len(tracked)} files).', flush=True)


if __name__ == '__main__':
    finalize()
