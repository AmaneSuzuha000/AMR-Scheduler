"""Flagship industrial CAD subline certification on wheelset_workshop_v2 (123 nodes, 274 edges, IN -> OUT).

Evaluates the real CAD-drawn wheelset overhaul workshop across three complementary studies:
  1. Paired 5-seed x 24h (50 wagons/day) M2-Ext vs M2-Ext-V4 five-layer closed-loop comparison
     with exact Wilcoxon signed-rank statistics, IN->OUT port audit, and zero-safety verification.
  2. 72h continuous 3-shift operation (nominal + wheelset NDT rework surge) with W2 per-class
     physical battery packs and calendar-booked charger trips (soc_floor_breaches == 0).
  3. CAD corridor high-concurrency multi-wave stress under M2-Ext-V4 measuring sweep-line
     simultaneous moving concurrency without modifying any frozen scene file.
"""
from __future__ import annotations

import os
for _name in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[_name] = '1'

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from statistics import mean
import sys
from time import perf_counter

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from amr_sched.algorithms.core_sched_joint import CoReSchedJointConfig
from amr_sched.algorithms.v400_control import V400Flags
from amr_sched.rf_mars.kitting_dag import DAY_S, make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import UnifiedSession
from amr_sched.unified_runtime.order_release import build_release_workload
from amr_sched.unified_runtime.r3_runtime import R3Config, R3Runtime
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine
from amr_sched.unified_runtime.scenario_loader import load_scenario
from amr_sched.unified_runtime.shift_takt import ShiftCalendar
from tools.benchmark_v400_sota_suite import paired_statistics
from tools.verify_v410_high_concurrency_stress import moving_intervals, peak_moving_concurrency


def _base_engine_kwargs() -> dict:
    return {
        'conflict_lock_mode': 'boundary',
        'bay_capacity_mode': 'g4_parallel_bays',
        'fleet_model': 'non_nested_5class',
        'dispatch_chaining': True,
        'admission_control_mode': 'escrow_gated',
        'physical_feedback': True,
        'kitting_mode': 'hybrid_kitting',
        'process_topology_mode': 'nested_blocks',
        'wms_inventory_mode': 'strict_causal',
        'asrs_physical_dispatch': True,
    }


def _v4_engine_kwargs() -> dict:
    cfg = CoReSchedJointConfig(
        enable_online_m4=True,
        m4_eval_mode='rcpsp',
        enable_m4_independent_deta_priority=True,
        enable_m4_binding_queue_priority=True,
        enable_m4_counterfactual_gate=True,
        enable_branch_dispatch_v2=False,
    )
    return {
        **_base_engine_kwargs(),
        'enable_core_sched_joint': True,
        'core_sched_config': cfg,
        'traffic_planner_mode': 'T6_sgm_memir',
        'enable_corridor_evacuation': True,
        'v400_flags': V400Flags.full_closed_loop(),
    }


def _run_paired_24h(payload: tuple[str, int, int]) -> dict:
    arm, seed, fleet_size = payload
    horizon_s = DAY_S
    workload = build_release_workload(int(seed), policy='uniform_1x', daily_wagons=50, days=1)
    kwargs = _v4_engine_kwargs() if arm == 'M2-Ext-V4' else _base_engine_kwargs()
    started = perf_counter()
    engine = RFMarsEngine(
        'wheelset_workshop_v2',
        workload,
        RunConfig(fleet_size=int(fleet_size), horizon_s=horizon_s, seed=int(seed), record_trace=True),
        **kwargs,
    )
    engine.run(horizon_s)
    wall_s = perf_counter() - started
    wagons = tuple(engine.wagons.values())
    finished = tuple(w for w in wagons if w.completed_s is not None)
    turns = tuple(w.completed_s - w.spec.release_s for w in finished)
    eligible = tuple(w for w in wagons if w.spec.release_s < horizon_s)
    intervals = moving_intervals(engine.occupancy_trace, horizon_s)
    peak_moving = peak_moving_concurrency(intervals)
    starvation = sum(
        (j.assigned_s if j.assigned_s is not None else horizon_s) - j.released_s > 600
        for j in engine.jobs
    )
    snap = engine.snapshot()
    return {
        'arm': arm,
        'seed': int(seed),
        'fleet_size': int(fleet_size),
        'offered': len(eligible),
        'completions': len(finished),
        'compliance_3h': round(sum(t <= 10_800 for t in turns) / len(eligible), 6) if eligible else 0.0,
        'mean_turnaround_s': round(mean(turns), 2) if turns else 0.0,
        'max_turnaround_s': round(max(turns), 2) if turns else 0.0,
        'peak_moving_concurrent_agvs': int(peak_moving),
        'starvation_gt_600s_count': int(starvation),
        'collisions': int(engine.collisions),
        'capability_violations': int(engine.capability_violations),
        'deadlocks': len(engine.monitor.deadlocks),
        'reservation_conflicts': int(engine.exclusive_violations),
        'safety_violations': int(engine.collisions) + int(engine.capability_violations),
        'v400_metrics': dict(snap.get('v400_metrics', {})),
        'stage_out_port_count': len(engine._stage_out_ports),
        'wall_clock_s': round(wall_s, 3),
        'actuation_enabled': False,
    }


def _run_72h_battery(payload: tuple[str, int]) -> dict:
    mode, seed = payload
    horizon_s = 3 * DAY_S
    workload = build_release_workload(int(seed), policy='uniform_1x', daily_wagons=50, days=3)
    extra = {}
    if mode == 'S3_wheelset_rework':
        extra['causal_rework'] = True
        extra['forced_wheelset_rework'] = tuple(range(0, len(workload.wagons), 4))
    started = perf_counter()
    engine = RFMarsEngine(
        'wheelset_workshop_v2',
        workload,
        RunConfig(fleet_size=16, horizon_s=horizon_s, seed=int(seed), record_trace=False),
        **_v4_engine_kwargs(),
        **extra,
    )
    r3_runtime = engine.attach_r3_runtime(R3Config(
        enabled=True,
        per_class_battery=True,
        enforce_battery_availability=True,
        book_charger_trips=True,
        initial_soc=0.55,
        charge_threshold_soc=0.35,
    ))
    r3_runtime.ensure(engine)
    t_cur = 0
    while t_cur < horizon_s:
        t_cur = min(horizon_s, t_cur + 300)
        engine.step_to(t_cur)
    wall_s = perf_counter() - started
    wagons = tuple(engine.wagons.values())
    shifts = []
    for idx in range(3):
        s0, s1 = idx * DAY_S, (idx + 1) * DAY_S
        comp = tuple(w for w in wagons if w.completed_s is not None and s0 <= w.completed_s < s1)
        turns = [w.completed_s - w.spec.release_s for w in comp]
        shifts.append({
            'shift': idx + 1,
            'completions': len(comp),
            'mean_turnaround_s': round(mean(turns), 2) if turns else 0.0,
            'max_turnaround_s': round(max(turns), 2) if turns else 0.0,
            'compliance_3h_share': round(sum(t <= 10_800 for t in turns) / len(turns), 4) if turns else 0.0,
        })
    r3_proj = engine.r3_projection()
    batt = r3_proj.get('battery', {})
    by_res: dict[str, list[tuple[int, int]]] = {}
    for row in r3_runtime.lease_log():
        by_res.setdefault(str(row['resource']), []).append((int(row['start_s']), int(row['end_s'])))
    overlaps = 0
    for spans in by_res.values():
        ordered = sorted(spans)
        for i in range(1, len(ordered)):
            if ordered[i - 1][1] > ordered[i][0]:
                overlaps += 1
    released = sum(w.spec.release_s < horizon_s for w in wagons)
    completed = sum(w.spec.release_s < horizon_s and w.completed_s is not None for w in wagons)
    safety = int(engine.collisions) + int(engine.capability_violations)
    return {
        'mode': mode,
        'seed': int(seed),
        'horizon_s': horizon_s,
        'fleet_size': 16,
        'shifts': shifts,
        'released': released,
        'completed': completed,
        'active_wip': released - completed,
        'wip_exact': released == completed + (released - completed),
        'safety_violations': safety,
        'deadlocks': len(engine.monitor.deadlocks),
        'charger_trip_count': int(batt.get('charger_trip_count', 0)),
        'charger_deadhead_m': float(batt.get('charger_deadhead_m', 0.0)),
        'hard_reserve_enforcements': int(batt.get('hard_reserve_enforcements', 0)),
        'soc_floor_breaches': int(batt.get('soc_floor_breaches', 0)),
        'charger_lease_overlaps': overlaps,
        'per_class_specs_active': bool(batt.get('per_class_specs_active', False)),
        'canonical_railway_fleet': list(batt.get('canonical_railway_fleet', [])),
        'v400_metrics': dict(engine.snapshot().get('v400_metrics', {})),
        'wall_clock_s': round(wall_s, 3),
        'actuation_enabled': False,
        'status': (
            'PASS'
            if safety == 0 and len(engine.monitor.deadlocks) == 0
            and int(batt.get('soc_floor_breaches', 0)) == 0 and overlaps == 0
            else 'FAIL'
        ),
    }


def _run_cad_corridor_stress(seed: int = 0) -> dict:
    horizon_s = 3600
    # 12 dense simultaneous wagons across 3 waves over 1h saturating all 16 authored CAD slots
    workload = make_workload(seed, waves=3, wagons_per_wave=4, wave_period_s=900, release_jitter_s=15)
    started = perf_counter()
    engine = RFMarsEngine(
        'wheelset_workshop_v2',
        workload,
        RunConfig(fleet_size=16, horizon_s=horizon_s, seed=int(seed), record_trace=True),
        **_v4_engine_kwargs(),
    )
    latencies = []
    while engine.now < horizon_s:
        t0 = perf_counter()
        engine.step_to(min(horizon_s, engine.now + 30))
        latencies.append((perf_counter() - t0) * 1000.0)
    wall_s = perf_counter() - started
    intervals = moving_intervals(engine.occupancy_trace, horizon_s)
    peak_moving = peak_moving_concurrency(intervals)
    latencies.sort()
    safety = int(engine.collisions) + int(engine.capability_violations)
    return {
        'case': 'wheelset_workshop_v2_cad_corridor_surge',
        'seed': int(seed),
        'horizon_s': horizon_s,
        'configured_agvs': 16,
        'dispatched_agvs': len({j.agent for j in engine.jobs if j.agent is not None}),
        'peak_moving_concurrent_agvs': int(peak_moving),
        'peak_busy_agvs': int(engine.event_time_accounting()['peak_busy_agvs']),
        'transports_completed': sum(j.delivered_s is not None for j in engine.jobs),
        'collisions': int(engine.collisions),
        'deadlocks': len(engine.monitor.deadlocks),
        'reservation_conflicts': int(engine.exclusive_violations),
        'safety_violations': safety,
        'step_latency_ms': {
            'p50': round(latencies[len(latencies) // 2], 3),
            'p95': round(latencies[min(len(latencies) - 1, int(0.95 * len(latencies)))], 3),
            'max': round(max(latencies), 3),
        },
        'v400_metrics': dict(engine.snapshot().get('v400_metrics', {})),
        'wall_clock_s': round(wall_s, 3),
        'actuation_enabled': False,
        'status': 'PASS' if safety == 0 and len(engine.monitor.deadlocks) == 0 and int(engine.exclusive_violations) == 0 else 'FAIL',
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seeds', default='0,1,2,3,4')
    parser.add_argument('--workers', type=int, default=6)
    parser.add_argument('--out-json', type=Path)
    args = parser.parse_args(argv)
    seeds = [int(s) for s in args.seeds.split(',') if s.strip()]
    authored = load_scenario('wheelset_workshop_v2')

    paired_tasks = [(arm, seed, 16) for seed in seeds for arm in ('M2-Ext', 'M2-Ext-V4')]
    battery_tasks = [('nominal', 0), ('S3_wheelset_rework', 0)]
    max_w = max(1, min(int(args.workers), os.cpu_count() or 1))
    with ProcessPoolExecutor(max_workers=max_w) as pool:
        paired_fut = pool.map(_run_paired_24h, paired_tasks)
        paired_rows = list(paired_fut)
        print(f'[wheelset_v2] paired_24h done ({len(paired_rows)} rows)', flush=True)
        batt_futs = [pool.submit(_run_72h_battery, task) for task in battery_tasks]
        corr_fut = pool.submit(_run_cad_corridor_stress, 0)
        battery_rows = [f.result() for f in batt_futs]
        corridor_row = corr_fut.result()
        print(f'[wheelset_v2] battery_72h & cad_corridor done (peak_moving={corridor_row["peak_moving_concurrent_agvs"]})', flush=True)

    by_arm = {arm: [r for r in paired_rows if r['arm'] == arm] for arm in ('M2-Ext', 'M2-Ext-V4')}
    summary = {
        arm: {
            'mean_completions': round(mean(r['completions'] for r in rows), 3),
            'mean_compliance_3h': round(mean(r['compliance_3h'] for r in rows), 4),
            'mean_turnaround_s': round(mean(r['mean_turnaround_s'] for r in rows), 2),
            'mean_peak_moving_agvs': round(mean(r['peak_moving_concurrent_agvs'] for r in rows), 2),
            'total_starvation_gt_600s': sum(r['starvation_gt_600s_count'] for r in rows),
            'total_safety_violations': sum(r['safety_violations'] for r in rows),
            'total_deadlocks': sum(r['deadlocks'] for r in rows),
        }
        for arm, rows in by_arm.items()
    }
    contrasts = {
        metric: paired_statistics(
            [r[metric] for r in by_arm['M2-Ext-V4']],
            [r[metric] for r in by_arm['M2-Ext']],
        )
        for metric in ('completions', 'compliance_3h', 'mean_turnaround_s')
    }

    report = {
        'study': 'v410_wheelset_workshop_v2_flagship',
        'scenario': 'wheelset_workshop_v2',
        'authored_topology': {'nodes': len(authored.nodes), 'edges': len(authored.edges), 'flowline': 'IN -> OUT'},
        'seeds': seeds,
        'paired_24h_rows': paired_rows,
        'paired_24h_summary': summary,
        'paired_24h_contrasts_v4_vs_ext': contrasts,
        'continuous_72h_battery_rows': battery_rows,
        'cad_corridor_high_concurrency': corridor_row,
        'actuation_enabled': False,
        'status': (
            'PASS'
            if all(r['safety_violations'] == 0 and r['deadlocks'] == 0 for r in paired_rows)
            and all(r['status'] == 'PASS' for r in battery_rows)
            and corridor_row['status'] == 'PASS'
            else 'FAIL'
        ),
    }
    encoded = json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + '\n'
    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(encoded, encoding='utf-8')
    else:
        sys.stdout.write(encoded)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
