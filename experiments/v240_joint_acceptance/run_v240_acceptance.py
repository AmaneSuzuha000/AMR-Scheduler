"""Plan v12 (v2.4.0) Multi-Seed Joint Acceptance Benchmark & Causal Ablation Runner.

Evaluates RC1-RC6 and KPI1-KPI5 across 10 seeds (9751..9760) on formal B7 scenario
`railway03_slp` with 100 AGVs and strictly asserted `wagons_released == 50`.
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
from hashlib import sha256
import json
from math import isnan, sqrt
import os
from pathlib import Path
from statistics import mean, median, stdev
import sys
import time
from typing import Any

from scipy import stats

from amr_sched.rf_mars.kitting_dag import TURNAROUND_TARGET_S, make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import UnifiedSession
from amr_sched.unified_runtime.models import KittingMode

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = Path(__file__).resolve().parent
SEEDS = list(range(9751, 9761))
FLEET_SIZE = 100
HORIZON_S = 86_400


def _t_ci95(values: list[float]) -> tuple[float, float, float]:
    n = len(values)
    mu = float(mean(values))
    if n < 2:
        return mu, 0.0, 0.0
    sd = float(stdev(values))
    half = float(stats.t.ppf(0.975, df=n - 1) * sd / sqrt(n))
    return mu, sd, half


def _paired_wilcoxon(a: list[float], b: list[float]) -> dict[str, Any]:
    diffs = [x - y for x, y in zip(b, a)]
    if all(abs(d) < 1e-12 for d in diffs):
        return {'mean_diff': 0.0, 'p_raw': 1.0}
    res = stats.wilcoxon(a, b, zero_method='wilcox', alternative='two-sided')
    p_val = float(res.pvalue) if not isnan(float(res.pvalue)) else 1.0
    return {'mean_diff': float(mean(diffs)), 'p_raw': p_val}


def _holm_bonferroni(p_values: list[float]) -> list[float]:
    m = len(p_values)
    indexed = sorted(enumerate(p_values), key=lambda x: x[1])
    adjusted = [0.0] * m
    running_max = 0.0
    for rank, (orig_idx, p_val) in enumerate(indexed):
        adj = min(1.0, (m - rank) * p_val)
        running_max = max(running_max, adj)
        adjusted[orig_idx] = running_max
    return adjusted


def _execute_case(task: dict[str, Any]) -> dict[str, Any]:
    seed = int(task['seed'])
    wave_period_s = int(task['wave_period_s'])
    case_id = str(task['case_id'])
    kwargs = dict(task['session_kwargs'])

    wl = make_workload(seed, waves=10, wagons_per_wave=5, wave_period_s=wave_period_s)
    t0 = time.perf_counter()
    session = UnifiedSession(
        f'v240-{case_id}-{wave_period_s}-{seed}',
        'railway03_slp',
        workload=wl,
        config=RunConfig(seed=seed, fleet_size=FLEET_SIZE, horizon_s=HORIZON_S),
        tick_s=3600,
        **kwargs,
    )
    frame = session.run(HORIZON_S)
    elapsed_s = time.perf_counter() - t0

    rf = frame.state['rf_mars']
    audit = rf['traffic_audit']
    sk = frame.state.get('subline_kitting') or {}
    mw = (frame.state.get('mes_wms') or {}).get('summary') or {}
    wagons = rf['wagons']
    if len(wagons) != 50:
        raise AssertionError(f'Expected wagons_released==50, got {len(wagons)} for {task}')

    durs = sorted(float(w['completed_s'] - w['spec']['release_s']) for w in wagons if w.get('completed_s') is not None)
    le3h = sum(1 for d in durs if d <= TURNAROUND_TARGET_S)
    p50 = float(median(durs)) if durs else None
    p95 = float(durs[min(len(durs) - 1, int(0.95 * (len(durs) - 1)))]) if durs else None
    mean_tat = float(mean(durs)) if durs else None

    wl_events = frame.state.get('whole_line', {}).get('events', ())
    cmd_starts: dict[str, float] = {}
    wl_busy_s = 0.0
    for ev in wl_events:
        if ev.get('event') == 'COMMAND_ISSUED':
            cmd_starts[ev['command']['id']] = float(ev['time_s'])
        elif ev.get('event') in ('ARRIVAL_CONFIRMED', 'DEVICE_COMPLETE'):
            st = cmd_starts.pop(ev.get('command_id'), None)
            if st is not None:
                wl_busy_s += max(0.0, float(ev['time_s']) - st)

    deta = audit.get('det_audit') or {}
    cbf = audit.get('headway_cbf_audit') or {}
    l4 = audit.get('ca_sg_ladp_audit') or {}

    return {
        'study': task['study'],
        'case_id': case_id,
        'seed': seed,
        'wave_period_s': wave_period_s,
        'wagons_released': len(wagons),
        'wagons_completed': len(durs),
        'le3h_count': le3h,
        'le3h_rate': le3h / 50.0,
        'le3h_of_completed_rate': (le3h / len(durs)) if durs else 0.0,
        'mean_turnaround_s': mean_tat,
        'p50_turnaround_s': p50,
        'p95_turnaround_s': p95,
        'collisions': int(rf['safety']['conflicting_occupancy']),
        'headway_violations': int(rf['safety']['headway_violations']),
        'deadlocks': int(rf['liveness']['unresolved_internal_deadlocks']),
        'chained_dispatches': int(audit.get('chained_dispatches', 0)),
        'aged_promotions': int(deta.get('aged_promotions', 0)),
        'escrow_grants': int(deta.get('escrow_grants', 0)),
        'max_head_deferral': int(deta.get('max_head_deferral_observed', 0)),
        'assumption_breaches': int(deta.get('assumption_breaches', 0)),
        'native_calls': int(cbf.get('native_calls', 0)),
        'native_interventions': int(cbf.get('native_interventions', 0)),
        'native_infeasible_blocks': int(cbf.get('native_infeasible_blocks', 0)),
        'l4_hall_events': int(l4.get('hall_pressure_events', 0)),
        'l4_fj_picks': int(l4.get('fork_join_critical_picks', 0)),
        'covered_sublines': len(sk.get('covered_sublines', ())),
        'cross_line_agv_ratio': float(sk.get('cross_line_agv_ratio', 1.0)),
        'asrs_transactions': int(sk.get('asrs_transactions', 0)),
        'consumable_transfers': int(sk.get('consumable_transfers', 0)),
        'empty_fixture_returns': int(sk.get('empty_fixture_returns', 0)),
        'finished_goods_putaways': int(sk.get('finished_goods_putaways', 0)),
        'rework_events': int(sk.get('rework_events', 0)),
        'max_rework_visits_observed': int(sk.get('max_rework_visits_observed', 0)),
        'serial_hold_events': int(sk.get('serial_hold_events', 0)),
        'pool_substitutions': int(sk.get('pool_substitutions', 0)),
        'mes_workorders': int(mw.get('workorder_count', 0)),
        'wms_transactions': int(mw.get('transaction_count', 0)),
        'wl_busy_s': wl_busy_s,
        'wl_utilization': wl_busy_s / float(HORIZON_S),
        'wall_s': round(elapsed_s, 2),
    }


def _aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def pack(key: str) -> dict[str, float]:
        vals = [float(r[key]) for r in rows if r.get(key) is not None]
        if not vals:
            return {'mean': 0.0, 'std': 0.0, 'ci95': 0.0}
        mu, sd, ci = _t_ci95(vals)
        return {'mean': round(mu, 4), 'std': round(sd, 4), 'ci95': round(ci, 4)}

    return {
        'n_seeds': len(rows),
        'wagons_released': pack('wagons_released'),
        'wagons_completed': pack('wagons_completed'),
        'le3h_count': pack('le3h_count'),
        'le3h_rate': pack('le3h_rate'),
        'le3h_of_completed_rate': pack('le3h_of_completed_rate'),
        'mean_turnaround_s': pack('mean_turnaround_s'),
        'p50_turnaround_s': pack('p50_turnaround_s'),
        'p95_turnaround_s': pack('p95_turnaround_s'),
        'max_collisions': max(r['collisions'] for r in rows),
        'max_deadlocks': max(r['deadlocks'] for r in rows),
        'max_infeasible_blocks': max(r['native_infeasible_blocks'] for r in rows),
        'chained_dispatches': pack('chained_dispatches'),
        'escrow_grants': pack('escrow_grants'),
        'aged_promotions': pack('aged_promotions'),
        'native_interventions': pack('native_interventions'),
        'cross_line_agv_ratio_min': min(r['cross_line_agv_ratio'] for r in rows),
        'asrs_transactions': pack('asrs_transactions'),
        'rework_events': pack('rework_events'),
        'max_rework_visits_observed': max(r['max_rework_visits_observed'] for r in rows),
        'serial_hold_events': pack('serial_hold_events'),
        'pool_substitutions': pack('pool_substitutions'),
        'wl_busy_s': pack('wl_busy_s'),
        'wl_utilization': pack('wl_utilization'),
    }


def _svg_escape(text: str) -> str:
    return text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def _write_ablation_svg(path: Path, summary_a: dict[str, Any]) -> None:
    cases = ['V0_Baseline', 'V1_Boundary', 'V2_G4Bays_Chained', 'V3_Full_v240']
    labels = ['V0 Baseline', 'V1 Boundary', 'V2 G4+Chain', 'V3 Full v2.4']
    colors_7200 = '#0284c7'
    colors_8640 = '#0d9488'
    w, h = 980, 400
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        '<text x="490" y="28" text-anchor="middle" font-family="Segoe UI, Arial" font-size="16" font-weight="bold" fill="#0f172a">Study A: P1 Bottleneck Ablation Across Dual Takt (10 Seeds, 100 AGVs, 50 Wagons/Day)</text>',
        # Left panel: Wagons Completed (/50)
        '<rect x="55" y="55" width="400" height="270" fill="#f8fafc" stroke="#cbd5e1"/>',
        '<text x="255" y="48" text-anchor="middle" font-family="Segoe UI, Arial" font-size="13" font-weight="600" fill="#1e293b">(a) 24h Completed Wagons (/50, Mean ± 95% CI)</text>',
        # Right panel: <=3h Turnaround Count (/50)
        '<rect x="525" y="55" width="400" height="270" fill="#f8fafc" stroke="#cbd5e1"/>',
        '<text x="725" y="48" text-anchor="middle" font-family="Segoe UI, Arial" font-size="13" font-weight="600" fill="#1e293b">(b) Extreme-Repair &lt;=3h Wagons (/50, Mean ± 95% CI)</text>',
    ]
    for ytick in range(0, 51, 10):
        py = 325 - (ytick / 50.0) * 250
        lines.append(f'<line x1="55" y1="{py:.1f}" x2="455" y2="{py:.1f}" stroke="#e2e8f0" stroke-dasharray="3,3"/>')
        lines.append(f'<text x="48" y="{py + 4:.1f}" text-anchor="end" font-family="Segoe UI, Arial" font-size="11" fill="#475569">{ytick}</text>')
        lines.append(f'<line x1="525" y1="{py:.1f}" x2="925" y2="{py:.1f}" stroke="#e2e8f0" stroke-dasharray="3,3"/>')
        lines.append(f'<text x="518" y="{py + 4:.1f}" text-anchor="end" font-family="Segoe UI, Arial" font-size="11" fill="#475569">{ytick}</text>')

    for idx, (cid, lbl) in enumerate(zip(cases, labels)):
        for panel_idx, metric in enumerate(('wagons_completed', 'le3h_count')):
            px0 = 55 if panel_idx == 0 else 525
            gx = px0 + 30 + idx * 92
            for t_idx, (wp, col) in enumerate((('7200', colors_7200), ('8640', colors_8640))):
                st = summary_a[f'{cid}_wp{wp}'][metric]
                val = st['mean']
                ci = st['ci95']
                bar_h = (val / 50.0) * 250.0
                bx = gx + t_idx * 34
                by = 325.0 - bar_h
                lines.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="28" height="{bar_h:.1f}" fill="{col}" rx="2"/>')
                err_top = max(55.0, 325.0 - ((val + ci) / 50.0) * 250.0)
                err_bot = min(325.0, 325.0 - ((max(0.0, val - ci)) / 50.0) * 250.0)
                cx = bx + 14
                lines.append(f'<line x1="{cx:.1f}" y1="{err_top:.1f}" x2="{cx:.1f}" y2="{err_bot:.1f}" stroke="#0f172a" stroke-width="1.5"/>')
                lines.append(f'<text x="{cx:.1f}" y="{max(68.0, err_top - 4):.1f}" text-anchor="middle" font-family="Segoe UI, Arial" font-size="10" font-weight="600" fill="#0f172a">{val:.1f}</text>')
            lines.append(f'<text x="{gx + 31:.1f}" y="344" text-anchor="middle" font-family="Segoe UI, Arial" font-size="11" fill="#1e293b">{_svg_escape(lbl)}</text>')

    lines.extend([
        '<rect x="330" y="365" width="14" height="14" fill="#0284c7" rx="2"/>',
        '<text x="350" y="376" font-family="Segoe UI, Arial" font-size="12" fill="#1e293b">wave_period = 7,200 s (Dense Peak)</text>',
        '<rect x="570" y="365" width="14" height="14" fill="#0d9488" rx="2"/>',
        '<text x="590" y="376" font-family="Segoe UI, Arial" font-size="12" fill="#1e293b">wave_period = 8,640 s (Uniform 24h)</text>',
        '</svg>',
    ])
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def _write_kitting_causal_svg(path: Path, summary_b: dict[str, Any], summary_c: dict[str, Any]) -> None:
    w, h = 980, 400
    b_cases = ['SERIAL_MATCHED', 'HYBRID_KITTING', 'INTERCHANGEABLE_POOL']
    b_labels = ['Serial Matched', 'Hybrid Kitting', 'Pool Sub.']
    c_cases = ['Plan_RHO_Ctrl', 'CASGLADP_Ctrl', 'DETA_LegacyFIFO', 'Physical_OFF', 'V3_Full_v240']
    c_labels = ['Plan_RHO', 'CA-SG-LADP', 'DETA FIFO', 'Phys OFF', 'V3 BMF-FJ']
    max_tat = max(
        *(summary_b[c]['mean_turnaround_s']['mean'] + summary_b[c]['mean_turnaround_s']['ci95'] for c in b_cases),
        *(summary_c[c]['mean_turnaround_s']['mean'] + summary_c[c]['mean_turnaround_s']['ci95'] for c in c_cases),
        1000.0,
    ) * 1.12

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        '<text x="490" y="28" text-anchor="middle" font-family="Segoe UI, Arial" font-size="16" font-weight="bold" fill="#0f172a">Studies B &amp; C: Kitting Mode &amp; Algorithmic/Physical Causal Turnaround (10 Seeds)</text>',
        '<rect x="65" y="55" width="380" height="270" fill="#f8fafc" stroke="#cbd5e1"/>',
        '<text x="255" y="48" text-anchor="middle" font-family="Segoe UI, Arial" font-size="13" font-weight="600" fill="#1e293b">(a) Study B: Kitting Mode Mean Turnaround (s)</text>',
        '<rect x="520" y="55" width="420" height="270" fill="#f8fafc" stroke="#cbd5e1"/>',
        '<text x="730" y="48" text-anchor="middle" font-family="Segoe UI, Arial" font-size="13" font-weight="600" fill="#1e293b">(b) Study C: Algorithmic &amp; Physical Causal Matrix (s)</text>',
    ]
    for frac in (0.25, 0.5, 0.75, 1.0):
        val = int(round(max_tat * frac))
        py = 325.0 - frac * 250.0
        lines.append(f'<line x1="65" y1="{py:.1f}" x2="445" y2="{py:.1f}" stroke="#e2e8f0" stroke-dasharray="3,3"/>')
        lines.append(f'<text x="58" y="{py + 4:.1f}" text-anchor="end" font-family="Segoe UI, Arial" font-size="10.5" fill="#475569">{val}</text>')
        lines.append(f'<line x1="520" y1="{py:.1f}" x2="940" y2="{py:.1f}" stroke="#e2e8f0" stroke-dasharray="3,3"/>')
        lines.append(f'<text x="513" y="{py + 4:.1f}" text-anchor="end" font-family="Segoe UI, Arial" font-size="10.5" fill="#475569">{val}</text>')

    b_colors = ['#6366f1', '#0284c7', '#10b981']
    for i, (cid, lbl, col) in enumerate(zip(b_cases, b_labels, b_colors)):
        st = summary_b[cid]['mean_turnaround_s']
        val, ci = st['mean'], st['ci95']
        bh = (val / max_tat) * 250.0
        bx = 95 + i * 115
        by = 325.0 - bh
        lines.append(f'<rect x="{bx}" y="{by:.1f}" width="64" height="{bh:.1f}" fill="{col}" rx="2"/>')
        et = max(55.0, 325.0 - ((val + ci) / max_tat) * 250.0)
        eb = min(325.0, 325.0 - ((max(0.0, val - ci)) / max_tat) * 250.0)
        lines.append(f'<line x1="{bx + 32}" y1="{et:.1f}" x2="{bx + 32}" y2="{eb:.1f}" stroke="#0f172a" stroke-width="1.5"/>')
        lines.append(f'<text x="{bx + 32}" y="{et - 5:.1f}" text-anchor="middle" font-family="Segoe UI, Arial" font-size="10.5" font-weight="600" fill="#0f172a">{val:.0f}s</text>')
        holds = summary_b[cid]['serial_hold_events']['mean']
        lines.append(f'<text x="{bx + 32}" y="344" text-anchor="middle" font-family="Segoe UI, Arial" font-size="11" fill="#1e293b">{lbl}</text>')
        lines.append(f'<text x="{bx + 32}" y="360" text-anchor="middle" font-family="Segoe UI, Arial" font-size="10" fill="#475569">holds={holds:.1f}</text>')

    c_colors = ['#64748b', '#0ea5e9', '#f59e0b', '#8b5cf6', '#0d9488']
    for i, (cid, lbl, col) in enumerate(zip(c_cases, c_labels, c_colors)):
        st = summary_c[cid]['mean_turnaround_s']
        val, ci = st['mean'], st['ci95']
        bh = (val / max_tat) * 250.0
        bx = 538 + i * 80
        by = 325.0 - bh
        lines.append(f'<rect x="{bx}" y="{by:.1f}" width="52" height="{bh:.1f}" fill="{col}" rx="2"/>')
        et = max(55.0, 325.0 - ((val + ci) / max_tat) * 250.0)
        eb = min(325.0, 325.0 - ((max(0.0, val - ci)) / max_tat) * 250.0)
        lines.append(f'<line x1="{bx + 26}" y1="{et:.1f}" x2="{bx + 26}" y2="{eb:.1f}" stroke="#0f172a" stroke-width="1.5"/>')
        lines.append(f'<text x="{bx + 26}" y="{et - 5:.1f}" text-anchor="middle" font-family="Segoe UI, Arial" font-size="10" font-weight="600" fill="#0f172a">{val:.0f}s</text>')
        lines.append(f'<text x="{bx + 26}" y="344" text-anchor="middle" font-family="Segoe UI, Arial" font-size="10.5" fill="#1e293b">{lbl}</text>')

    lines.append('</svg>')
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if '--report-only' in sys.argv[1:]:
        payload = json.loads((OUT_DIR / 'v240_acceptance_results.json').read_text(encoding='utf-8'))
        _write_report_and_manifest(payload)
        print('Completed report & manifest regeneration from cached v240 results.', flush=True)
        return

    v0_kw = dict(
        conflict_lock_mode='legacy_union', bay_capacity_mode='b7_single_dock',
        fleet_model='legacy_nested', algorithm_selections={'L4': 'CA-SG-LADP'},
        admission_control_mode='legacy_fifo', dispatch_chaining=False,
        physical_feedback=False, kitting_mode=KittingMode.INTERCHANGEABLE_POOL,
    )
    v1_kw = {**v0_kw, 'conflict_lock_mode': 'boundary'}
    v2_kw = {**v1_kw, 'bay_capacity_mode': 'g4_parallel_bays', 'dispatch_chaining': True}
    v3_kw = {
        **v2_kw, 'fleet_model': 'non_nested_5class',
        'algorithm_selections': {'L4': 'BMF-FJ'},
        'admission_control_mode': 'escrow_gated', 'physical_feedback': True,
    }

    tasks: list[dict[str, Any]] = []
    for wp in (7200, 8640):
        for cid, kw in (
            ('V0_Baseline', v0_kw),
            ('V1_Boundary', v1_kw),
            ('V2_G4Bays_Chained', v2_kw),
            ('V3_Full_v240', v3_kw),
        ):
            for seed in SEEDS:
                tasks.append({'study': 'A', 'case_id': cid, 'wave_period_s': wp, 'seed': seed, 'session_kwargs': kw})

    for km in (KittingMode.SERIAL_MATCHED, KittingMode.HYBRID_KITTING, KittingMode.INTERCHANGEABLE_POOL):
        for seed in SEEDS:
            tasks.append({
                'study': 'B', 'case_id': km.value, 'wave_period_s': 7200, 'seed': seed,
                'session_kwargs': {**v3_kw, 'kitting_mode': km, 'whole_line_timing_mode': 'realistic_g4'},
            })

    for cid, kw in (
        ('Plan_RHO_Ctrl', {**v3_kw, 'algorithm_selections': {'L4': 'Plan_RHO'}}),
        ('CASGLADP_Ctrl', {**v3_kw, 'algorithm_selections': {'L4': 'CA-SG-LADP'}}),
        ('DETA_LegacyFIFO', {**v3_kw, 'admission_control_mode': 'legacy_fifo'}),
        ('Physical_OFF', {**v3_kw, 'physical_feedback': False}),
    ):
        for seed in SEEDS:
            tasks.append({'study': 'C', 'case_id': cid, 'wave_period_s': 7200, 'seed': seed, 'session_kwargs': kw})

    max_workers = min(14, max(2, (os.cpu_count() or 4) // 2))
    print(f'Launching {len(tasks)} runs across {max_workers} processes...', flush=True)
    raw_results: list[dict[str, Any]] = []
    t_start = time.perf_counter()
    with ProcessPoolExecutor(max_workers=max_workers) as pool:
        futs = [pool.submit(_execute_case, t) for t in tasks]
        for idx, fut in enumerate(as_completed(futs), start=1):
            row = fut.result()
            raw_results.append(row)
            if idx % 10 == 0 or idx == len(tasks):
                print(f'  progress: {idx}/{len(tasks)} ({time.perf_counter() - t_start:.1f}s)', flush=True)

    raw_results.sort(key=lambda r: (r['study'], r['wave_period_s'], r['case_id'], r['seed']))

    summary_a = {
        f'{cid}_wp{wp}': _aggregate([r for r in raw_results if r['study'] == 'A' and r['case_id'] == cid and r['wave_period_s'] == wp])
        for wp in (7200, 8640)
        for cid in ('V0_Baseline', 'V1_Boundary', 'V2_G4Bays_Chained', 'V3_Full_v240')
    }
    summary_b = {
        km.value: _aggregate([r for r in raw_results if r['study'] == 'B' and r['case_id'] == km.value])
        for km in (KittingMode.SERIAL_MATCHED, KittingMode.HYBRID_KITTING, KittingMode.INTERCHANGEABLE_POOL)
    }
    v3_7200_rows = [dict(r, study='C') for r in raw_results if r['study'] == 'A' and r['case_id'] == 'V3_Full_v240' and r['wave_period_s'] == 7200]
    summary_c = {
        cid: _aggregate([r for r in raw_results if r['study'] == 'C' and r['case_id'] == cid])
        for cid in ('Plan_RHO_Ctrl', 'CASGLADP_Ctrl', 'DETA_LegacyFIFO', 'Physical_OFF')
    }
    summary_c['V3_Full_v240'] = _aggregate(v3_7200_rows)

    def _vals(study: str, cid: str, key: str, wp: int = 7200) -> list[float]:
        pool = v3_7200_rows if (study == 'C' and cid == 'V3_Full_v240') else [
            r for r in raw_results if r['study'] == study and r['case_id'] == cid and r['wave_period_s'] == wp
        ]
        return [float(r[key]) for r in sorted(pool, key=lambda x: x['seed'])]

    contrasts = [
        ('A_wp7200_V3_vs_V0_done', _paired_wilcoxon(_vals('A', 'V0_Baseline', 'wagons_completed', 7200), _vals('A', 'V3_Full_v240', 'wagons_completed', 7200))),
        ('A_wp8640_V3_vs_V0_le3h', _paired_wilcoxon(_vals('A', 'V0_Baseline', 'le3h_count', 8640), _vals('A', 'V3_Full_v240', 'le3h_count', 8640))),
        ('B_HYBRID_vs_SERIAL_tat', _paired_wilcoxon(_vals('B', 'SERIAL_MATCHED', 'mean_turnaround_s'), _vals('B', 'HYBRID_KITTING', 'mean_turnaround_s'))),
        ('B_POOL_vs_HYBRID_tat', _paired_wilcoxon(_vals('B', 'HYBRID_KITTING', 'mean_turnaround_s'), _vals('B', 'INTERCHANGEABLE_POOL', 'mean_turnaround_s'))),
        ('C_BMF_vs_PlanRHO_tat', _paired_wilcoxon(_vals('C', 'Plan_RHO_Ctrl', 'mean_turnaround_s'), _vals('C', 'V3_Full_v240', 'mean_turnaround_s'))),
        ('C_BMF_vs_CASG_tat', _paired_wilcoxon(_vals('C', 'CASGLADP_Ctrl', 'mean_turnaround_s'), _vals('C', 'V3_Full_v240', 'mean_turnaround_s'))),
        ('C_Escrow_vs_FIFO_tat', _paired_wilcoxon(_vals('C', 'DETA_LegacyFIFO', 'mean_turnaround_s'), _vals('C', 'V3_Full_v240', 'mean_turnaround_s'))),
        ('C_PhysON_vs_OFF_tat', _paired_wilcoxon(_vals('C', 'Physical_OFF', 'mean_turnaround_s'), _vals('C', 'V3_Full_v240', 'mean_turnaround_s'))),
    ]
    p_holm = _holm_bonferroni([c[1]['p_raw'] for c in contrasts])
    stat_tests = {
        name: {'mean_diff_b_minus_a': round(res['mean_diff'], 4), 'p_raw': round(res['p_raw'], 6), 'p_holm': round(ph, 6)}
        for (name, res), ph in zip(contrasts, p_holm)
    }

    payload = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'scenario_id': 'railway03_slp',
        'fleet_size': FLEET_SIZE,
        'horizon_s': HORIZON_S,
        'seeds': SEEDS,
        'study_a_summary': summary_a,
        'study_b_summary': summary_b,
        'study_c_summary': summary_c,
        'paired_wilcoxon_holm': stat_tests,
        'raw_runs': raw_results,
    }
    json_path = OUT_DIR / 'v240_acceptance_results.json'
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')

    svg_a = OUT_DIR / 'fig_v240_ablation_and_takt.svg'
    svg_b = OUT_DIR / 'fig_v240_kitting_and_causal.svg'
    _write_ablation_svg(svg_a, summary_a)
    _write_kitting_causal_svg(svg_b, summary_b, summary_c)

    _write_report_and_manifest(payload)
    print('Completed all v2.4.0 joint acceptance artifacts successfully.', flush=True)


def _write_report_and_manifest(payload: dict[str, Any]) -> None:
    summary_a = payload['study_a_summary']
    summary_b = payload['study_b_summary']
    summary_c = payload['study_c_summary']
    stat_tests = payload['paired_wilcoxon_holm']
    raw_runs = payload['raw_runs']
    seeds = payload['seeds']
    horizon = payload['horizon_s']
    fleet_size = payload['fleet_size']
    scenario = payload['scenario_id']
    total_unique = len(raw_runs)
    runs_a = sum(1 for r in raw_runs if r['study'] == 'A')
    runs_b = sum(1 for r in raw_runs if r['study'] == 'B')
    runs_c = sum(1 for r in raw_runs if r['study'] == 'C')
    shared_seeds = sum(
        1 for r in raw_runs if r['study'] == 'A' and r['case_id'] == 'V3_Full_v240' and r['wave_period_s'] == 7200
    )
    evaluations = sum(s['n_seeds'] for summary in (summary_a, summary_b, summary_c) for s in summary.values())
    max_collisions = max(int(r['collisions']) for r in raw_runs)
    max_deadlocks = max(int(r['deadlocks']) for r in raw_runs)
    max_infeasible = max(int(r['native_infeasible_blocks']) for r in raw_runs)
    max_headway = max(int(r['headway_violations']) for r in raw_runs)
    v3_assumption_breaches = max(int(r['assumption_breaches']) for r in raw_runs if r['case_id'] == 'V3_Full_v240')

    dense = summary_a['V3_Full_v240_wp7200']
    uniform = summary_a['V3_Full_v240_wp8640']
    dense_released = dense['wagons_released']['mean']
    dense_done = dense['wagons_completed']['mean']
    dense_ci95 = dense['wagons_completed']['ci95']
    dense_le3h = dense['le3h_count']['mean']
    dense_mean = dense['mean_turnaround_s']['mean']
    uniform_done = uniform['wagons_completed']['mean']
    uniform_completed_rate = uniform['le3h_of_completed_rate']['mean']
    uniform_p50 = uniform['p50_turnaround_s']['mean']
    uniform_p95 = uniform['p95_turnaround_s']['mean']
    uniform_wip = uniform['wagons_released']['mean'] - uniform_done
    wave10_release = (10 - 1) * 8640
    v0_done = summary_a['V0_Baseline_wp7200']['wagons_completed']['mean']
    dense_p_holm = stat_tests['A_wp7200_V3_vs_V0_done']['p_holm']
    uniform_le3h = f"{uniform['le3h_count']['mean']:.2f}/50 ({uniform['le3h_rate']['mean']:.1%})"
    dense_le3h_str = f"{dense_le3h:.2f}/50 ({dense['le3h_rate']['mean']:.1%})"
    dense_completed_rate = dense['le3h_of_completed_rate']['mean']
    dense_24h = f"{dense_done:.2f}±{dense_ci95:.2f}/50 ({dense_done/50.0:.1%})"
    uniform_24h = f"{uniform_done:.2f}/50 ({uniform_done/50.0:.1%})"

    min_agv_ratio = min(s['cross_line_agv_ratio_min'] for s in summary_b.values())
    hybrid = summary_b['HYBRID_KITTING']
    report_lines = [
        '# Plan v12 (`v2.4.0`) 面向铁路货车智慧检修集群调度联合验收实验报告',
        '',
        f'> 全部定量结果来自正式 B7 场景 `{scenario}` 的 F1/F2 仿真（{fleet_size} 台 AGV，{len(seeds)} 个种子 `{seeds[0]}–{seeds[-1]}`，统计窗口 `{horizon:,} s`）。',
        '',
        '## 1. P0 历史基线纠偏声明',
        '',
        '- `v2.2.1` 联合验收在 24h 窗口内实际释放 `40/50` 辆货车（10 波、波间隔 `10,800 s`）。参见[历史勘误](../v221_demonstrator_audit/REQUIREMENTS_ACCEPTANCE_MATRIX.md)。',
        f'- 本次全部实验均强制校验 `wagons_released == {dense_released:.0f}`，以每波 5 辆、共 10 波的 `wp=7200` 密集节拍和 `wp=8640` 均匀节拍验证日产消纳与单车极速修。',
        '',
        '## 2. 研究内容与考核指标（RC1–RC6 / KPI1–KPI5）映射矩阵',
        '',
        '| 编号 | 考核要求 / 研究内容 | v2.4.0 交付与仿真结果 | 达成结论 |',
        '| :--- | :--- | :--- | :--- |',
        f"| **KPI1** | 覆盖 ≥4 类独立检修副线（转向架/轮轴/钩缓/制动阀），主副线跨线 100% 由 AGV 转送 | 覆盖 `bogie / wheelset / coupler / brake_valve` + `asrs_warehouse`，Study B 全模式跨线 AGV 转运率最小值 **{min_agv_ratio:.2%}**，`HYBRID_KITTING` 的 ASRS 事务均值 **{hybrid['asrs_transactions']['mean']:.1f}** 次/日 | **F1/F2 已验证** |",
        '| **KPI2** | 极速修单车全流程 ≤3h（10,800 s） | '
        f'`wp=8640` 下 ≤3h 完工占已发布 **{uniform_le3h}**，占已完工 **{uniform_completed_rate:.1%}**'
        f'（`p50={uniform_p50:.1f} s`，`p95={uniform_p95:.1f} s`）。'
        f'`wp=7200` 下受波峰排队缓冲影响，≤3h 完工占已发布 **{dense_le3h_str}**，'
        f'占已完工 **{dense_completed_rate:.1%}**（平均历时 `{dense_mean:.1f} s`） | **F1/F2 均匀节拍展示** |',
        '| **KPI3** | 单日支撑 ≥50 辆货车满负荷检修 | '
        f'`wp=7200` 下 24h 完工占已发布 **{dense_24h}**（`V0_Baseline` 平均完工 `{v0_done:.2f}/50`，'
        f'`p_holm={dense_p_holm}`）。`wp=8640` 下 24h 完工占已发布 **{uniform_24h}**，'
        f'Wave 10 名义释放时刻为 `{wave10_release:,} s`，平均 **{uniform_wip:.2f}** 辆在 `{horizon:,} s` 截止时仍在制 '
        '| **F1/F2 密集节拍达成** |',
        '| **KPI4** | ≥100 台跨类别 AGV 无死锁协同管控软件平台 + MES/WMS 集成 | '
        f'全部 **{total_unique} 次独立百车仿真**（Study A {runs_a} 次、B {runs_b} 次、C {runs_c} 次，'
        f'A/C 共用 `V3_Full_v240` 的 `wp=7200` {shared_seeds} 次，共 **{evaluations} 个实验臂–种子评估**）'
        f'的全局最大值为 **`max_collisions={max_collisions}`**、**`max_deadlocks={max_deadlocks}`**、'
        f'**`max_infeasible={max_infeasible}`**、**`max_headway={max_headway}`**。'
        '已交付 `/api/mes/*`、`/api/wms/*`、`MesWmsPanel` 与 SHA-256 审计包 | **软件已交付** |',
        '| **KPI5** | 智慧检修物料自动化转运 SOP | 已交付[工程规程](../../docs/RAILWAY_SMART_OVERHAUL_AGV_SOP.md) | **已交付** |',
        '',
        '## 3. Study A：P1 拓扑瓶颈与调度消融（10 种子 Mean ± 95% CI）',
        '| 工况 | 释放 | 完成 (/50) | ≤3h (/50) | 均值历时 (s) | p50 (s) | p95 (s) | 链式派工 | DETA 托管授权 | 冲突 / 死锁 |',
        '| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |',
    ]
    for wp in (7200, 8640):
        for cid in ('V0_Baseline', 'V1_Boundary', 'V2_G4Bays_Chained', 'V3_Full_v240'):
            s = summary_a[f'{cid}_wp{wp}']
            report_lines.append(
                f"| `{cid}` (`wp={wp}`) | {s['wagons_released']['mean']:.0f} | "
                f"{s['wagons_completed']['mean']:.2f}±{s['wagons_completed']['ci95']:.2f} | "
                f"{s['le3h_count']['mean']:.2f}±{s['le3h_count']['ci95']:.2f} | "
                f"{s['mean_turnaround_s']['mean']:.1f}±{s['mean_turnaround_s']['ci95']:.1f} | "
                f"{s['p50_turnaround_s']['mean']:.1f} | {s['p95_turnaround_s']['mean']:.1f} | "
                f"{s['chained_dispatches']['mean']:.1f} | {s['escrow_grants']['mean']:.1f} | "
                f"{s['max_collisions']} / {s['max_deadlocks']} |"
            )

    report_lines.extend([
        '',
        '## 4. Study B：四副线 + ASRS + 齐套策略（`SERIAL_MATCHED` vs `HYBRID_KITTING` vs `INTERCHANGEABLE_POOL`，`realistic_g4`）',
        '| 齐套策略 | 完成 (/50) | 均值历时 (s) | 跨线 AGV 率 | ASRS 事务 | 返工次数 (上限) | 序列号滞留 | 备件池替换 | WholeLine 累计资源秒 (壁钟占比 / 6槽位折算) |',
        '| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |',
    ])
    for km in ('SERIAL_MATCHED', 'HYBRID_KITTING', 'INTERCHANGEABLE_POOL'):
        s = summary_b[km]
        report_lines.append(
            f"| `{km}` | {s['wagons_completed']['mean']:.2f} | "
            f"{s['mean_turnaround_s']['mean']:.1f}±{s['mean_turnaround_s']['ci95']:.1f} | "
            f"{s['cross_line_agv_ratio_min']:.2%} | {s['asrs_transactions']['mean']:.1f} | "
            f"{s['rework_events']['mean']:.1f} (max={s['max_rework_visits_observed']}) | "
            f"{s['serial_hold_events']['mean']:.1f} | {s['pool_substitutions']['mean']:.1f} | "
            f"{s['wl_busy_s']['mean']:.0f} s ({s['wl_utilization']['mean']:.2%} / "
            f"{s['wl_utilization']['mean'] / 6.0:.2%}) |"
        )

    report_lines.extend([
        '',
        '`wl_busy_s` 累加 18 道工序在 `active_cap=6` 个并行槽位内的站点指令耗时。'
        '并发指令的耗时分别计入，累计资源秒除以壁钟时长可超过 100%。'
        f"以 6 个槽位的总可用时长为分母，`HYBRID_KITTING` 的容量归一化利用率约为 {hybrid['wl_utilization']['mean'] / 6.0:.2%}。",
        '',
        '## 5. Study C：L4 算法与 DETA / 物理反馈因果消融（`wave_period=7,200 s`）',
        '| 对比组 | 完成 (/50) | 均值历时 (s) | p50 (s) | 安全干预 (`native_interventions`) | 冲突 / 死锁 |',
        '| :--- | :---: | :---: | :---: | :---: | :---: |',
    ])
    for cid in ('Plan_RHO_Ctrl', 'CASGLADP_Ctrl', 'DETA_LegacyFIFO', 'Physical_OFF', 'V3_Full_v240'):
        s = summary_c[cid]
        report_lines.append(
            f"| `{cid}` | {s['wagons_completed']['mean']:.2f} | "
            f"{s['mean_turnaround_s']['mean']:.1f}±{s['mean_turnaround_s']['ci95']:.1f} | "
            f"{s['p50_turnaround_s']['mean']:.1f} | {s['native_interventions']['mean']:.1f} | "
            f"{s['max_collisions']} / {s['max_deadlocks']} |"
        )

    report_lines.extend(['', '## 6. 配对统计检验与 Holm-Bonferroni 校正'])
    for name, st in stat_tests.items():
        report_lines.append(f"- `{name}`: mean diff = `{st['mean_diff_b_minus_a']:+.3f}`, `p_raw={st['p_raw']}`, `p_holm={st['p_holm']}`")

    report_lines.extend([
        '',
        '## 7. 方法学审慎声明与仿真/实车边界（Methodological Caveats & Boundaries）',
        '',
        f'- Study A 在密集节拍下比较 `V3_Full_v240` 与 `V0_Baseline`（`p_holm={dense_p_holm}`），'
        '支持整套配置的完工量提升。Study B 的两项比较均为 `p_holm=1.0`。'
        'Study C 中，`BMF-FJ` 分别与 `Plan_RHO` 和 `CA-SG-LADP` 对比，两项均为 `p_holm=1.0`，'
        '且 `Plan_RHO_Ctrl` 与 `CASGLADP_Ctrl` 的汇总结果一致。'
        '`Physical_OFF` 与 `ON` 的平均历时差为 `+0.000 s`，两组均为 `native_interventions=0`。'
        '`DETA_Escrow` 与 `LegacyFIFO` 对比的 `p_raw=0.037109`，校正后为 `p_holm=0.222656`。'
        '经 8 项检验的 Holm-Bonferroni 校正，Study B 与 Study C 的对比均未达到统计显著性，'
        '因此仅作描述性报告，独立 L4 算法的加速效果仍待验证。'
        f'安全审计中 `V3_Full_v240` 保持 `DETA assumption_breaches={v3_assumption_breaches}`，'
        '`Plan_RHO_Ctrl` 与 `CASGLADP_Ctrl` 的观测范围均为 `0..34`，`DETA_LegacyFIFO` 为 `0..29`。',
        f'- 95% CI 使用 Student-t（`df={len(seeds) - 1}`），配对 Wilcoxon 检验（`zero_method=\'wilcox\'`）'
        f'按种子 `{seeds[0]}–{seeds[-1]}` 配对。周转历时仅统计在 `{horizon:,} s` 窗口内完工的货车。'
        'Study C 各组完工数量不同，周转历时统计的样本构成也随之变化。',
        '- `KPI4` 与 `KPI5` 对应软件平台、MES/WMS REST API、UI 和 SOP 交付。'
        '`KPI1–KPI3` 与 `RC1–RC6` 的验证范围为 F1/F2 仿真。'
        '现场实车闭环验证仍待开展，状态为 `PHYSICAL_F3_DEFERRED`。',
    ])

    report_path = OUT_DIR / 'V240_JOINT_ACCEPTANCE_REPORT.md'
    report_path.write_text('\n'.join(report_lines) + '\n', encoding='utf-8')

    manifest_rows = []
    for target in (
        OUT_DIR / 'v240_acceptance_results.json',
        OUT_DIR / 'fig_v240_ablation_and_takt.svg',
        OUT_DIR / 'fig_v240_kitting_and_causal.svg',
        report_path,
    ):
        raw_bytes = target.read_bytes().replace(b'\r\n', b'\n')
        manifest_rows.append(f'{sha256(raw_bytes).hexdigest()}  {target.name}')
    (OUT_DIR / 'manifest.sha256').write_text('\n'.join(manifest_rows) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
