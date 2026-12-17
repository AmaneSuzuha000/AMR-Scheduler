"""Stage G2c Formal Key-Tech Project Engineering Acceptance & Cross-Layout Suite (E0..E6).

Directly verifies the formal industrial project engineering baselines alongside
generalization and T1 industry-informed timing sensitivity:
  - E0 (Formal Flagship 100-AGV Steady-State): Workshop-F, 100 heterogeneous AGVs,
    48h (Day 1 warm-up + Day 2 [86400, 172800) measurement window), 54 wagons/day,
    3 seeds (51001..51003), H7_m0_bnb (M2-Ext-Unified) vs B_seq_strong.
    Verifies: >=4 independent sublines, 100% AGV cross-line transfer, <=3h turnaround
    (all 3 definitions reported!), >=50 wagons/day inside Day 2 window, initial/final
    WIP & backlog stability, 0 collisions/deadlocks, and sampled simultaneous active
    AGV distribution A(t).
  - E1 (Throughput & Concurrency Ladder): Workshop-F, 100 AGVs, 50 / 60 / 75 wagons/day.
  - E2 (Burst High-Concurrency Stress): Workshop-F, 100 AGVs, 36 wagons / 4h burst.
  - E3/E4 (Disruption & Scarcity): Workshop-F (100 AGVs & 40 AGVs) with rework + outage + tight WMS.
  - E5 (Large-Fleet Algorithmic Scaling): Workshop-F 100 / 150 / 200 AGVs (explicitly
    disclosing distinct_home_berths beyond Workshop-F's 128 native berths).
  - E6 (Cross-Layout Generalization + T1 Industry-Informed Timing): railway03_slp (20 AGVs, 24h)
    and wheelset_workshop_v2 (16 AGVs, 24h) under both T0 (frozen) and T1 (brake_valve 40-55 min,
    wheelset x1.35).
"""
from __future__ import annotations

import os
for _var in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[_var] = '1'

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import inspect
import json
import math
from pathlib import Path
from statistics import mean
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.rf_mars.kitting_dag import make_workload  # noqa: E402
from amr_sched.rf_mars.simulator import RunConfig  # noqa: E402
from amr_sched.unified_runtime.acceptance_window import audit_window  # noqa: E402
from amr_sched.unified_runtime.objective_contract import GlobalObjectiveEvaluator  # noqa: E402
from amr_sched.unified_runtime.r3_runtime import R3Config  # noqa: E402
from amr_sched.unified_runtime.scenario_loader import load_scenario  # noqa: E402
from amr_sched.unified_runtime.session import UnifiedSession  # noqa: E402
from amr_sched.unified_runtime.shift_takt import ShiftCalendar  # noqa: E402
from tools.benchmark_stage_e_confirmatory import STRATA_SPECS  # noqa: E402


def _apply_t1_timings(workload, seed: int, *, scale_wheelset_service: bool = True):
    new_wagons = []
    for idx, w in enumerate(workload.wagons):
        b_s, ws_s, cp_s, bv_s = w.service_s
        bv_t1 = 2400 + ((seed * 37 + idx * 173) % 901)  # 40-55 min deterministic
        ws_t1 = int(round(ws_s * 1.35)) if scale_wheelset_service else ws_s
        new_wagons.append(replace(w, service_s=(b_s, ws_t1, cp_s, bv_t1)))
    return replace(workload, wagons=tuple(new_wagons))


def _designated_charger_resources(scenario) -> tuple[str, ...]:
    spec = load_scenario(scenario) if isinstance(scenario, str) else scenario
    return tuple(sorted({
        str(node['id']) for node in spec.nodes
        if str(node.get('id', '')).startswith(('standby_charging_bay_', 'standby_charging_'))
    }))


def _pct(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = max(0, min(len(s) - 1, math.ceil(len(s) * p) - 1))
    return round(float(s[idx]), 2)


def _run_acceptance_case(task: dict) -> dict:
    case_id = task['case_id']
    scenario = task['scenario']
    fleet = int(task['fleet'])
    arm = task['arm']
    seed = int(task['seed'])
    waves = int(task['waves'])
    wagons_per_wave = int(task.get('wagons_per_wave', 1))
    wave_period_s = int(task['wave_period_s'])
    horizon_s = int(task['horizon_s'])
    measure_start_s = float(task.get('measure_start_s', 0.0))
    measure_end_s = float(task.get('measure_end_s', horizon_s))
    sample_dt_s = int(task.get('sample_dt_s', 600))
    t1_industry = bool(task.get('t1_industry', False))
    disruption = bool(task.get('disruption', False))

    wl = make_workload(
        seed,
        waves=waves,
        wagons_per_wave=wagons_per_wave,
        wave_period_s=wave_period_s,
        release_jitter_s=min(120, wave_period_s // 4),
    )
    session_parameters = inspect.signature(UnifiedSession.__init__).parameters
    wheelset_scale_supported = 'wheelset_device_scale' in session_parameters
    if t1_industry:
        wl = _apply_t1_timings(wl, seed, scale_wheelset_service=not wheelset_scale_supported)

    preset = 'M2-Ext-Unified' if arm == 'H7_m0_bnb' else 'M2-Ext'
    extra_kw = (
        {}
        if arm == 'H7_m0_bnb'
        else dict(
            station_priority_mode='dual_critical_path',
            supply_dispatch_mode='sequential_decoupled',
            unified_coord_mode='off',
            enable_fast_cvcr_tx=False,
        )
    )
    if disruption:
        s4 = STRATA_SPECS['S4_TightStock_Supply']
        extra_kw.update(
            repair_class_mix='heavy_peak',
            forced_wheelset_rework=tuple(range(0, waves * wagons_per_wave, 3)),
            initial_inventory=s4['initial_inventory'],
            safety_stock=s4['safety_stock'],
            reorder_qty=s4['reorder_qty'],
            f2_disturbance_profile='perturbed',
        )

    extra_kw['fixed_layout_contract'] = bool(task.get('fixed_layout_contract', False))
    if t1_industry and wheelset_scale_supported:
        extra_kw['wheelset_device_scale'] = 1.35
    book_charging = bool(task.get('book_charging', False))
    use_designated_chargers = bool(task.get('use_designated_chargers', False))
    charger_resources = _designated_charger_resources(scenario) if use_designated_chargers else ()
    extra_kw['r3_config'] = R3Config(
        enabled=True,
        book_charger_trips=book_charging,
        charger_resources=charger_resources,
    )

    t0 = perf_counter()
    sess = UnifiedSession.from_preset(
        f'g2c-{case_id}-{arm}-{seed}',
        scenario,
        preset=preset,
        workload=wl,
        config=RunConfig(seed=seed, fleet_size=fleet, horizon_s=horizon_s),
        tick_s=sample_dt_s,
        frame_retention=1,
        fleet_model='non_nested_5class',
        physical_feedback=True,
        reservation_backend='native',
        causal_rework=True,
        enable_dynamic_recovery=True,
        enable_pdg_liveness=True,
        enable_r3_runtime=True,
        wms_inventory_mode='strict_causal',
        asrs_physical_dispatch=True,
        deterministic_v400_budget=True,
        **extra_kw,
    )

    # Step across sample_dt_s intervals to measure simultaneous active AGVs A(t).
    engine = sess._engine
    active_samples: list[int] = []
    cur_t = 0
    while cur_t < horizon_s:
        nxt = min(horizon_s, cur_t + sample_dt_s)
        sess.step_to(nxt)
        cur_t = nxt
        active_now = sum(1 for a in engine.agents if a.job is not None)
        if measure_start_s <= cur_t <= measure_end_s:
            active_samples.append(active_now)
    wall_s = perf_counter() - t0

    # Evaluate hard constraints over full horizon.
    snap_ev = GlobalObjectiveEvaluator.capture_session(sess, horizon_s=horizon_s, offer_cutoff_s=horizon_s)
    ev = GlobalObjectiveEvaluator.evaluate(snap_ev)
    tel = engine.unified_coord_telemetry()

    # Windowed completion & 3-definition turnaround metrics.
    completed_all = [w for w in engine.wagons.values() if w.completed_s is not None]
    completed_win = [w for w in completed_all if measure_start_s <= float(w.completed_s) < measure_end_s]
    released_win = [w for w in engine.wagons.values() if measure_start_s <= float(w.spec.release_s) < measure_end_s]

    formal = [float(w.completed_s - w.disassembly_start_s) for w in completed_win if w.disassembly_start_s is not None]
    flow = [float(w.completed_s - w.spec.release_s) for w in completed_win]
    ext_q = [float(w.disassembly_start_s - w.spec.release_s) for w in completed_win if w.disassembly_start_s is not None]

    # Autonomous AGV cross-line material transfer rate: all delivered transport jobs executed by AGVs.
    jobs_list = list(engine.jobs.values()) if isinstance(engine.jobs, dict) else list(engine.jobs)
    acceptance = audit_window(
        engine.wagons.values(),
        jobs_list,
        measure_start_s,
        measure_end_s,
        horizon_s,
        {a.id for a in engine.agents},
    )
    total_tr_jobs = len(jobs_list)
    delivered_tr_jobs = sum(1 for j in jobs_list if getattr(j, 'delivered_s', None) is not None)
    agv_executed_jobs = sum(
        1 for j in jobs_list
        if getattr(j, 'delivered_s', None) is not None and getattr(j, 'agent', None) is not None
    )
    # Count distinct component sublines executed.
    active_sublines = sorted({j.component for j in jobs_list if j.component in {'bogie', 'wheelset', 'coupler', 'brake_valve'}})
    distinct_homes = len({a.home for a in engine.agents})
    failed_checks = [c.name for c in ev.feasibility.checks if c.status != 'PASS']
    op_checks_pass = all(c.status == 'PASS' for c in ev.feasibility.checks if c.name != 'resource_capacity')
    parking_audit = dict(getattr(engine, '_parking_audit', {}))

    return {
        'case_id': case_id,
        'scenario': scenario,
        'fleet': fleet,
        'distinct_home_berths': distinct_homes,
        'parking_audit': parking_audit,
        'arm': arm,
        'seed': seed,
        'timing_tier': 'T1_industry_sensitivity' if t1_industry else 'T0_frozen',
        'window_s': [measure_start_s, measure_end_s],
        'wall_s': round(wall_s, 2),
        'constraint_status': ev.constraint_status,
        'operational_12_checks_pass': op_checks_pass,
        'failed_checks': failed_checks,
        'collisions': int(getattr(engine, 'collisions', 0)),
        'deadlocks': int(getattr(engine, 'deadlocks', 0)),
        'sublines_count': len(active_sublines),
        'sublines': active_sublines,
        'released_in_window': len(released_win),
        'completed_in_window': len(completed_win),
        'completed_total': len(completed_all),
        'wip_window_start': acceptance['wip_window_start'],
        'wip_window_end': acceptance['wip_window_end'],
        'backlog_growth': acceptance['backlog_growth'],
        'agv_transfer_delivered': delivered_tr_jobs,
        'agv_transfer_total_created': total_tr_jobs,
        'agv_transfer_rate_pct': (
            round(100.0 * agv_executed_jobs / delivered_tr_jobs, 2) if delivered_tr_jobs else None
        ),
        'acceptance_3h': acceptance,
        'completed_only': {
            'scope': 'completed_only',
            'completed_in_window': len(completed_win),
            'system_flow_3h_compliant': sum(1 for x in flow if x <= 10800.0),
            'system_flow_3h_rate_pct': (
                round(100.0 * sum(1 for x in flow if x <= 10800.0) / len(flow), 2) if flow else None
            ),
        },
        'turnaround': {
            'scope': 'completed_only_legacy',
            'formal_mean_s': round(mean(formal), 2) if formal else None,
            'formal_p95_s': _pct(formal, 0.95) if formal else None,
            'formal_max_s': round(max(formal), 2) if formal else None,
            'formal_3h_compliant': sum(1 for x in formal if x <= 10800.0),
            'formal_3h_rate_pct': (
                round(100.0 * sum(1 for x in formal if x <= 10800.0) / len(formal), 2) if formal else None
            ),
            'system_flow_mean_s': round(mean(flow), 2) if flow else None,
            'system_flow_p95_s': _pct(flow, 0.95) if flow else None,
            'system_flow_max_s': round(max(flow), 2) if flow else None,
            'system_flow_3h_compliant': sum(1 for x in flow if x <= 10800.0),
            'system_flow_3h_rate_pct': (
                round(100.0 * sum(1 for x in flow if x <= 10800.0) / len(flow), 2) if flow else None
            ),
            'external_queue_mean_s': round(mean(ext_q), 2) if ext_q else None,
            'external_queue_max_s': round(max(ext_q), 2) if ext_q else None,
        },
        'active_agvs': {
            'samples': len(active_samples),
            'mean': round(mean(active_samples), 2) if active_samples else 0.0,
            'p95': _pct([float(x) for x in active_samples], 0.95) if active_samples else 0.0,
            'max': max(active_samples) if active_samples else 0,
        },
        'weighted_tardiness_s': round(float(ev.objective.weighted_tardiness_s), 2),
        'order_exposure_seconds': round(float(ev.objective.order_exposure_seconds), 2),
        'repair_p50_ms': tel.get('latencies', {}).get('exact_repair', {}).get('p50_ms', 0.0),
        'repair_p99_ms': tel.get('latencies', {}).get('exact_repair', {}).get('p99_ms', 0.0),
        'dispatch_e2e_p99_ms': tel.get('latencies', {}).get('dispatch_e2e', {}).get('p99_ms', 0.0),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description='Stage G2c Formal Engineering Acceptance & Generalization Suite')
    parser.add_argument('--workers', type=int, default=6)
    parser.add_argument('--dry-run-validate', action='store_true')
    parser.add_argument('--out-dir', type=Path, default=ROOT / 'docs' / 'research')
    parser.add_argument('--out-name', default='stage_g2_engineering_acceptance.json')
    args = parser.parse_args()

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    tasks: list[dict] = []

    # E0: Formal Flagship 100-AGV Multi-Day Steady-State (Day 1 warm-up + Day 2 [86400, 172800), 54 wagons/day)
    for seed in (51001, 51002, 51003):
        for arm in ('H7_m0_bnb', 'B_seq_strong'):
            tasks.append(dict(
                case_id='E0_Flagship_100AGV_Day2',
                scenario='Workshop-F', fleet=100, arm=arm, seed=seed,
                waves=108, wagons_per_wave=1, wave_period_s=1600,  # 54/day over 48h
                horizon_s=172800, measure_start_s=86400, measure_end_s=172800, sample_dt_s=600,
            ))

    # E1: Throughput & Concurrency Ladder on Workshop-F (50, 60, 75 wagons/day Day 2 steady-state)
    for rate_label, waves, period in (('E1_50d', 100, 1728), ('E1_60d', 120, 1440), ('E1_75d', 150, 1152)):
        for arm in ('H7_m0_bnb', 'B_seq_strong'):
            tasks.append(dict(
                case_id=rate_label,
                scenario='Workshop-F', fleet=100, arm=arm, seed=52001,
                waves=waves, wagons_per_wave=1, wave_period_s=period,
                horizon_s=172800, measure_start_s=86400, measure_end_s=172800, sample_dt_s=600,
            ))

    # E2: Burst High-Concurrency Stress (36 wagons over 4h -> peak simultaneous active AGVs A(t))
    for arm in ('H7_m0_bnb', 'B_seq_strong'):
        tasks.append(dict(
            case_id='E2_Burst_HighConcurrency_100AGV',
            scenario='Workshop-F', fleet=100, arm=arm, seed=53001,
            waves=12, wagons_per_wave=3, wave_period_s=1200,
            horizon_s=28800, measure_start_s=0, measure_end_s=28800, sample_dt_s=180,
        ))

    # E3/E4: Disruption & Fleet Scarcity Stress on Workshop-F (100 AGVs & 40 AGVs)
    for cid, fl in (('E3_Disruption_100AGV', 100), ('E4_Scarcity_Disruption_40AGV', 40)):
        for arm in ('H7_m0_bnb', 'B_seq_strong'):
            tasks.append(dict(
                case_id=cid,
                scenario='Workshop-F', fleet=fl, arm=arm, seed=54001,
                waves=36, wagons_per_wave=1, wave_period_s=1600,
                horizon_s=72000, measure_start_s=0, measure_end_s=72000, sample_dt_s=600,
                disruption=True,
            ))

    # E5: Large-Fleet Algorithmic Scaling (100 / 150 / 200 AGVs on Workshop-F)
    for fl in (100, 150, 200):
        tasks.append(dict(
            case_id=f'E5_Scaling_{fl}AGV',
            scenario='Workshop-F', fleet=fl, arm='H7_m0_bnb', seed=55001,
            waves=12, wagons_per_wave=3, wave_period_s=1200,
            horizon_s=28800, measure_start_s=0, measure_end_s=28800, sample_dt_s=300,
        ))

    # E6: Cross-Layout Generalization (railway03_slp 20 AGVs & wheelset_workshop_v2 16 AGVs) x (T0 & T1)
    for sc, fl, wv, per in (('railway03_slp', 20, 24, 3000), ('wheelset_workshop_v2', 16, 20, 3600)):
        for t1 in (False, True):
            tag = 'T1' if t1 else 'T0'
            for arm in ('H7_m0_bnb', 'B_seq_strong'):
                tasks.append(dict(
                    case_id=f'E6_{sc}_{tag}',
                    scenario=sc, fleet=fl, arm=arm, seed=56001,
                    waves=wv, wagons_per_wave=1, wave_period_s=per,
                    horizon_s=86400, measure_start_s=0, measure_end_s=86400, sample_dt_s=600,
                    t1_industry=t1,
                ))

    if args.dry_run_validate:
        for idx, t in enumerate(tasks):
            t_short = dict(t, waves=min(2, t['waves']), horizon_s=100, measure_start_s=0, measure_end_s=100, sample_dt_s=100)
            _run_acceptance_case(t_short)
        print(f'DRY-RUN VALIDATED ALL {len(tasks)} CASES OK!')
        return 0

    t0 = perf_counter()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(_run_acceptance_case, tasks))
    wall_s = round(perf_counter() - t0, 2)

    git_head = subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', 'HEAD'], text=True).strip()
    payload = {
        'protocol': 'Stage G2c Formal Engineering Acceptance & Cross-Layout Generalization',
        'git_head': git_head,
        'wall_s': wall_s,
        'total_cases': len(rows),
        'full_13_pass_count': sum(1 for r in rows if r['constraint_status'] == 'PASS'),
        'operational_12_pass_count': sum(1 for r in rows if r['operational_12_checks_pass']),
        'rows': rows,
    }
    out_path = out_dir / args.out_name
    out_path.write_text(json.dumps(payload, indent=2) + '\n', encoding='utf-8')

    for r in rows:
        t = r['turnaround']
        a = r['active_agvs']
        op_tag = 'OP12:PASS' if r['operational_12_checks_pass'] else f"FAIL:{r['failed_checks']}"
        print(
            f"{r['case_id']:32s} | {r['arm']:12s} | s={r['seed']} | {op_tag:9s} "
            f"| comp={r['completed_in_window']:3d}/{r['released_in_window']:3d} | wip={r['wip_window_start']}->{r['wip_window_end']} "
            f"| form_max={t['formal_max_s']}s flow_max={t['system_flow_max_s']}s (3h={t['system_flow_3h_rate_pct']}%) "
            f"| agv={r['agv_transfer_rate_pct']}% | A_max={a['max']}/{r['fleet']} | tard={r['weighted_tardiness_s']:.0f}s | p99={r['repair_p99_ms']}ms"
        )
    print(f'STAGE G2C DONE in {wall_s}s (full13={payload["full_13_pass_count"]}/{payload["total_cases"]}, op12={payload["operational_12_pass_count"]}/{payload["total_cases"]})')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
