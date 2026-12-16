"""Stage G1d Comprehensive Empirical Suite:
  1. Multi-step live-extracted exact/bounded Oracle & Time-to-Quality (1ms -> 30s)
  2. Controlled H0 -> H1a -> H1b -> H2a -> H2b -> H3 + equal-domain ALNS/CP-SAT dev ablation
  3. Explicit single-flight Decision Latency net-benefit curve (0s -> 5s + measured_wall)
  4. T1 Industry-Informed process-timing sensitivity benchmark (brake_valve 40-55 min)

All runs record three turnaround definitions (formal overhaul cycle, system flow
time from immutable exogenous arrival, external queue wait), hard-constraint
status (PASS required), and raw per-scenario records.
"""
from __future__ import annotations

import os
for _var in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[_var] = '1'

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import json
import math
from pathlib import Path
from statistics import mean, median
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.benchmark_stage_e_confirmatory import (  # noqa: E402
    STRATA_SPECS,
    materialize_tape,
)
from amr_sched.algorithms.unified_opt_kernel import (  # noqa: E402
    UnifiedKernelConfig,
    _lex_scalar,
    solve_multistep_alns,
    solve_multistep_cpsat,
    solve_uok,
)
from amr_sched.algorithms.unified_shop_model import (  # noqa: E402
    UnifiedShopModel,
    extract_causal_shop_snapshot,
)
from amr_sched.rf_mars.kitting_dag import make_workload  # noqa: E402
from amr_sched.rf_mars.simulator import RunConfig  # noqa: E402
from amr_sched.unified_runtime.objective_contract import GlobalObjectiveEvaluator  # noqa: E402
from amr_sched.unified_runtime.scenario_loader import load_scenario  # noqa: E402
from amr_sched.unified_runtime.session import UnifiedSession  # noqa: E402
from amr_sched.unified_runtime.shift_takt import ShiftCalendar  # noqa: E402


DEV_SEEDS = {
    'R1_19': (13101, 13102, 13103),
    'R5_Cal_20': (13201, 13202, 13203),
    'R5_Cal_20_Tight': (13301, 13302, 13303),
    'S3_HeavyReworkSurge_Tight': (13401, 13402, 13403),
    'S4_TightStock_Supply': (13501, 13502, 13503),
}

G1D_ARMS = {
    'H0_seq_strong': dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='sequential_decoupled', unified_coord_mode='off', enable_fast_cvcr_tx=False),
    'H0_m0_bnb': dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='joint', unified_coord_mode='m0_bnb', enable_fast_cvcr_tx=True),
    'H0_ils_rh': dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='joint', unified_coord_mode='ils_rh', enable_fast_cvcr_tx=True),
    'H1a_phys': dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='joint', unified_coord_mode='uok_phys', enable_fast_cvcr_tx=False),
    'H1b_hall': dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='joint', unified_coord_mode='uok_hall', enable_fast_cvcr_tx=False),
    'H2a_tr': dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='joint', unified_coord_mode='uok_transport', enable_fast_cvcr_tx=False, uok_budget_ms=25.0, uok_max_evals=128),
    'H2b_joint': dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='joint', unified_coord_mode='uok_joint', enable_fast_cvcr_tx=False, uok_budget_ms=25.0, uok_max_evals=128),
    'H3_cone': dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='joint', unified_coord_mode='uok_cone', enable_fast_cvcr_tx=False, uok_budget_ms=25.0, uok_max_evals=128),
    'B_ms_alns': dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='joint', unified_coord_mode='multistep_alns', enable_fast_cvcr_tx=False, uok_budget_ms=25.0, uok_max_evals=128),
    'B_ms_cpsat': dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='joint', unified_coord_mode='multistep_cpsat', enable_fast_cvcr_tx=False, uok_budget_ms=40.0, uok_max_evals=128),
}


def _three_turnaround_metrics(engine, horizon_s: float) -> dict:
    finished = [w for w in engine.wagons.values() if w.completed_s is not None and w.spec.release_s < 7200]
    formal = [float(w.completed_s - w.disassembly_start_s) for w in finished if w.disassembly_start_s is not None]
    flow = [float(w.completed_s - w.spec.release_s) for w in finished]
    ext_q = [float(w.disassembly_start_s - w.spec.release_s) for w in finished if w.disassembly_start_s is not None]
    return {
        'completed_cohort': len(finished),
        'formal_cycle_mean_s': round(mean(formal), 2) if formal else None,
        'formal_cycle_max_s': round(max(formal), 2) if formal else None,
        'formal_3h_compliant': sum(1 for x in formal if x <= 10800.0),
        'system_flow_mean_s': round(mean(flow), 2) if flow else None,
        'system_flow_max_s': round(max(flow), 2) if flow else None,
        'system_flow_3h_compliant': sum(1 for x in flow if x <= 10800.0),
        'external_queue_mean_s': round(mean(ext_q), 2) if ext_q else None,
    }


def _build_session_for_stratum(
    run_id: str,
    stratum: str,
    seed: int,
    *,
    window_s: int = 7200,
    followup_s: int = 18000,
    fleet_override: int | None = None,
    t1_industry: bool = False,
    deterministic_budget: bool = True,
    arm_kw: dict,
) -> UnifiedSession:
    spec = STRATA_SPECS[stratum]
    window = min(spec['hours'] * 3600, window_s)
    workload, overrides, _tape = materialize_tape(stratum, seed, window_s=window)
    if t1_industry:
        new_wagons = []
        for idx, w in enumerate(workload.wagons):
            b_s, ws_s, cp_s, bv_s = w.service_s
            bv_t1 = 2400 + ((seed * 37 + idx * 173) % 901)  # 40-55 min deterministic
            ws_t1 = int(round(ws_s * 1.35))
            new_wagons.append(replace(w, service_s=(b_s, ws_t1, cp_s, bv_t1)))
        workload = replace(workload, wagons=tuple(new_wagons))
    fleet = int(fleet_override) if fleet_override is not None else int(spec['fleet'])
    return UnifiedSession.from_preset(
        run_id, 'railway03_slp', preset='M2-Ext',
        workload=workload,
        config=RunConfig(seed=seed, fleet_size=fleet, horizon_s=followup_s),
        tick_s=window, frame_retention=1,
        shift_calendar=ShiftCalendar.preset(spec['hours']),
        repair_class_mix=spec['mix'],
        bay_capacities_override=spec['bays'],
        due_allowance_multiplier=spec['due'],
        fleet_model='non_nested_5class',
        physical_feedback=True,
        reservation_backend='native',
        causal_rework=True,
        enable_dynamic_recovery=True,
        enable_pdg_liveness=True,
        enable_r3_runtime=True,
        wms_inventory_mode='strict_causal',
        asrs_physical_dispatch=True,
        initial_inventory=spec['initial_inventory'],
        safety_stock=spec['safety_stock'],
        reorder_qty=spec['reorder_qty'],
        v400_coupling='orthogonal',
        deterministic_v400_budget=deterministic_budget,
        **overrides,
        **arm_kw,
    )


def _run_one_sim(task: dict) -> dict:
    stratum = task['stratum']
    seed = task['seed']
    arm = task['arm']
    arm_kw = dict(task['arm_kw'])
    horizon_s = int(task.get('horizon_s', 7200))
    followup_s = int(task.get('followup_s', 18000))
    t1_industry = bool(task.get('t1_industry', False))

    t0 = perf_counter()
    sess = _build_session_for_stratum(
        f'g1d-{stratum}-{seed}-{arm}', stratum, seed,
        window_s=horizon_s, followup_s=followup_s,
        t1_industry=t1_industry,
        deterministic_budget=bool(task.get('deterministic_budget', True)),
        arm_kw=arm_kw,
    )
    sess.step_to(followup_s)
    wall_s = perf_counter() - t0
    snap_ev = GlobalObjectiveEvaluator.capture_session(sess, horizon_s=followup_s, offer_cutoff_s=horizon_s)
    ev = GlobalObjectiveEvaluator.evaluate(snap_ev)
    tel = sess._engine.unified_coord_telemetry()
    turns = _three_turnaround_metrics(sess._engine, followup_s)
    return {
        'stratum': stratum,
        'seed': seed,
        'arm': arm,
        'wall_s': round(wall_s, 3),
        'constraint_status': ev.constraint_status,
        'completed_orders': int(ev.objective.completed_orders),
        'weighted_tardiness_s': round(float(ev.objective.weighted_tardiness_s), 2),
        'order_exposure_seconds': round(float(ev.objective.order_exposure_seconds), 2),
        'residual_work_s': round(float(ev.objective.residual_work_s), 2),
        'external_cost': round(float(ev.objective.external_cost), 2),
        'turnaround': turns,
        'uok_metrics': tel.get('uok_metrics', {}),
        'latency_metrics': tel.get('latency_metrics', {}),
        'repair_p99_ms': tel.get('latencies', {}).get('exact_repair', {}).get('p99_ms', 0.0),
        'dispatch_e2e_p99_ms': tel.get('latencies', {}).get('dispatch_e2e', {}).get('p99_ms', 0.0),
    }


def _ttq_eval_snapshot(task: dict) -> dict:
    """Run full TTQ ladder {1ms, 5ms, 20ms, 100ms, 500ms, 1s, 2s, 5s, 10s} + 30s CP-SAT Oracle."""
    stratum = task['stratum']
    seed = task['seed']
    tick_s = task['tick_s']
    fleet_override = task.get('fleet_override')
    spec = STRATA_SPECS[stratum]
    fleet = int(fleet_override) if fleet_override else int(spec['fleet'])
    sess = _build_session_for_stratum(
        f'ttq-{stratum}-{seed}-{tick_s}', stratum, seed,
        window_s=7200, followup_s=18000, fleet_override=fleet,
        deterministic_budget=True,
        arm_kw=dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='joint', unified_coord_mode='m0_bnb', enable_fast_cvcr_tx=True),
    )
    sess.step_to(tick_s)
    snap = extract_causal_shop_snapshot(sess._engine)
    m_phys = UnifiedShopModel(snap, gamma_hall_init=0.0)
    m_hall = UnifiedShopModel(snap, gamma_hall_init=150.0)
    init_phys_s = _lex_scalar(m_phys.current_evaluation().lex_objective)
    init_hall_s = _lex_scalar(m_hall.current_evaluation().lex_objective)

    # 30s CP-SAT reference oracle on the EXACT SAME UnifiedShopModel.
    oracle_sol = solve_multistep_cpsat(
        m_hall,
        UnifiedKernelConfig(budget_ms=30000.0, deterministic_budget=False, cpsat_num_workers=4, seed=seed),
    )
    oracle_scalar = _lex_scalar(oracle_sol.evaluation.lex_objective)

    # Full TTQ ladder for UOK, B_multistep_alns, and B_multistep_cpsat.
    cutoffs_ms = (1.0, 5.0, 20.0, 100.0, 500.0, 1000.0, 2000.0, 5000.0, 10000.0)
    # Run UOK and ALNS ONCE up to 10s and read anytime_trace at every cutoff (exact anytime curve!).
    uok_sol = solve_uok(
        m_hall,
        UnifiedKernelConfig(budget_ms=10000.0, max_evals=500000, deterministic_budget=False, enable_bay_moves=True, enable_transport_moves=True, enable_repair_cone_bias=True, seed=seed),
    )
    alns_sol = solve_multistep_alns(
        m_hall,
        UnifiedKernelConfig(budget_ms=10000.0, max_evals=500000, deterministic_budget=False, enable_bay_moves=True, enable_transport_moves=True, seed=seed),
    )

    def _trace_at(trace, cutoff_ms: float, fallback_scalar: float) -> float:
        best = fallback_scalar
        for t_ms, lex in trace:
            if t_ms <= cutoff_ms:
                best = min(best, _lex_scalar(lex))
        return best

    cpsat_by_budget = {}
    for b_ms in (5.0, 20.0, 100.0, 500.0, 1000.0, 2000.0, 5000.0, 10000.0):
        csol = solve_multistep_cpsat(
            m_hall,
            UnifiedKernelConfig(budget_ms=b_ms, deterministic_budget=False, cpsat_num_workers=1, seed=seed),
        )
        cpsat_by_budget[str(int(b_ms))] = {
            'scalar': round(_lex_scalar(csol.evaluation.lex_objective), 3),
            'status': csol.status,
            'total_ms': round(csol.total_ms, 2),
        }

    # Best known objective across all solvers + 30s CP-SAT for gap denominator.
    best_known = min(
        oracle_scalar,
        _lex_scalar(uok_sol.evaluation.lex_objective),
        _lex_scalar(alns_sol.evaluation.lex_objective),
    )
    def _gap_pct(val: float) -> float:
        return round(100.0 * max(0.0, val - best_known) / max(1.0, abs(best_known)), 4)

    return {
        'id': f'{stratum}_f{fleet}_s{seed}_t{tick_s}',
        'stratum': stratum,
        'fleet': fleet,
        'seed': seed,
        'tick_s': tick_s,
        'n_wagons': len(snap.wagons),
        'n_bay_ops': sum(1 for o in snap.bay_ops if not o.is_future_recourse),
        'n_decision_tr': len(snap.decision_transports),
        'oracle_30s_status': oracle_sol.status,
        'oracle_30s_bound_gap_pct': oracle_sol.bound_gap_pct,
        'oracle_30s_scalar': round(oracle_scalar, 3),
        'best_known_scalar': round(best_known, 3),
        'init_phys_gap_pct': _gap_pct(init_phys_s),
        'init_hall_gap_pct': _gap_pct(init_hall_s),
        'uok_evals_10s': uok_sol.evals_used,
        'alns_evals_10s': alns_sol.evals_used,
        'uok_gap_by_ms': {str(int(c)): _gap_pct(_trace_at(uok_sol.anytime_trace, c, init_hall_s)) for c in cutoffs_ms},
        'alns_gap_by_ms': {str(int(c)): _gap_pct(_trace_at(alns_sol.anytime_trace, c, init_hall_s)) for c in cutoffs_ms},
        'cpsat_gap_by_ms': {k: _gap_pct(v['scalar']) for k, v in cpsat_by_budget.items()},
        'cpsat_detail': cpsat_by_budget,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, default=6)
    parser.add_argument('--only', default='ttq,ablation,latency,t1')
    args = parser.parse_args(argv)
    parts = set(args.only.split(','))
    out_dir = ROOT / 'docs/research'
    out_dir.mkdir(parents=True, exist_ok=True)
    t_all = perf_counter()

    # 1. TTQ + Live Multi-Step Oracle
    if 'ttq' in parts:
        t0 = perf_counter()
        ttq_tasks = [
            dict(stratum='R1_19', seed=13101, tick_s=2400),
            dict(stratum='R1_19', seed=13101, tick_s=4800),
            dict(stratum='R1_19', seed=13102, tick_s=3600),
            dict(stratum='R1_19', seed=13101, tick_s=3600, fleet_override=8),
            dict(stratum='R5_Cal_20_Tight', seed=13301, tick_s=3600),
            dict(stratum='R5_Cal_20_Tight', seed=13302, tick_s=5400),
            dict(stratum='S3_HeavyReworkSurge_Tight', seed=13401, tick_s=3600),
            dict(stratum='S3_HeavyReworkSurge_Tight', seed=13401, tick_s=5400),
            dict(stratum='S3_HeavyReworkSurge_Tight', seed=13402, tick_s=4800, fleet_override=8),
            dict(stratum='S4_TightStock_Supply', seed=13501, tick_s=3600),
            dict(stratum='S4_TightStock_Supply', seed=13502, tick_s=5400),
            dict(stratum='R1_19', seed=13103, tick_s=4200, fleet_override=6),
        ]
        with ProcessPoolExecutor(max_workers=min(args.workers, len(ttq_tasks))) as pool:
            ttq_rows = list(pool.map(_ttq_eval_snapshot, ttq_tasks))
        cutoffs = ('1', '5', '20', '100', '500', '1000', '2000', '5000', '10000')
        ttq_summary = {
            'n_snapshots': len(ttq_rows),
            'n_cpsat_30s_optimal': sum(1 for r in ttq_rows if r['oracle_30s_status'] == 'OPTIMAL'),
            'init_phys_mean_gap_pct': round(mean(r['init_phys_gap_pct'] for r in ttq_rows), 4),
            'init_hall_mean_gap_pct': round(mean(r['init_hall_gap_pct'] for r in ttq_rows), 4),
            'uok_mean_gap_by_ms': {c: round(mean(r['uok_gap_by_ms'][c] for r in ttq_rows), 4) for c in cutoffs},
            'alns_mean_gap_by_ms': {c: round(mean(r['alns_gap_by_ms'][c] for r in ttq_rows), 4) for c in cutoffs},
            'cpsat_mean_gap_by_ms': {c: round(mean(r['cpsat_gap_by_ms'][c] for r in ttq_rows), 4) for c in cutoffs if c != '1'},
            'uok_mean_evals_10s': round(mean(r['uok_evals_10s'] for r in ttq_rows), 1),
            'alns_mean_evals_10s': round(mean(r['alns_evals_10s'] for r in ttq_rows), 1),
            'wall_s': round(perf_counter() - t0, 2),
        }
        (out_dir / 'stage_g1d_ttq_oracle.json').write_text(
            json.dumps({'summary': ttq_summary, 'instances': ttq_rows}, indent=2) + '\n', encoding='utf-8'
        )
        print('[TTQ]', json.dumps(ttq_summary, indent=2))

    # 2. Controlled H0 -> H1a -> H1b -> H2a -> H2b -> H3 + ALNS + CP-SAT Dev Ablation
    if 'ablation' in parts:
        t0 = perf_counter()
        abl_tasks = []
        for stratum, seeds in DEV_SEEDS.items():
            for seed in seeds:
                for arm, arm_kw in G1D_ARMS.items():
                    abl_tasks.append(dict(stratum=stratum, seed=seed, arm=arm, arm_kw=arm_kw, deterministic_budget=True))
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            abl_rows = list(pool.map(_run_one_sim, abl_tasks))
        by_arm = defaultdict(list)
        by_stratum_arm = defaultdict(lambda: defaultdict(list))
        for r in abl_rows:
            by_arm[r['arm']].append(r)
            by_stratum_arm[r['stratum']][r['arm']].append(r)
        abl_summary = {}
        for arm in G1D_ARMS:
            rs = by_arm[arm]
            abl_summary[arm] = {
                'n': len(rs),
                'pass_count': sum(1 for r in rs if r['constraint_status'] == 'PASS'),
                'completed_mean': round(mean(r['completed_orders'] for r in rs), 3),
                'tardiness_mean_s': round(mean(r['weighted_tardiness_s'] for r in rs), 2),
                'exposure_mean_s': round(mean(r['order_exposure_seconds'] for r in rs), 2),
                'formal_cycle_mean_s': round(mean(r['turnaround']['formal_cycle_mean_s'] for r in rs if r['turnaround']['formal_cycle_mean_s'] is not None), 2),
                'system_flow_mean_s': round(mean(r['turnaround']['system_flow_mean_s'] for r in rs if r['turnaround']['system_flow_mean_s'] is not None), 2),
                'wall_mean_s': round(mean(r['wall_s'] for r in rs), 2),
                'repair_p99_max_ms': round(max(r['repair_p99_ms'] for r in rs), 2),
            }
        # Pairwise lex W/T/L vs H0_seq_strong and H0_m0_bnb and H0_ils_rh.
        by_pair = defaultdict(dict)
        for r in abl_rows:
            by_pair[(r['stratum'], r['seed'])][r['arm']] = r
        pairwise = {}
        for base in ('H0_seq_strong', 'H0_m0_bnb', 'H0_ils_rh'):
            pairwise[base] = {}
            for cand in G1D_ARMS:
                if cand == base:
                    continue
                w = t = l = 0
                for pdict in by_pair.values():
                    c, b = pdict[cand], pdict[base]
                    ck = (-c['completed_orders'], c['weighted_tardiness_s'], c['order_exposure_seconds'], c['residual_work_s'], c['external_cost'])
                    bk = (-b['completed_orders'], b['weighted_tardiness_s'], b['order_exposure_seconds'], b['residual_work_s'], b['external_cost'])
                    if ck < bk:
                        w += 1
                    elif ck > bk:
                        l += 1
                    else:
                        t += 1
                pairwise[base][cand] = f'{w}W/{t}T/{l}L'
        (out_dir / 'stage_g1d_ablation_h0_h3.json').write_text(
            json.dumps({'wall_s': round(perf_counter() - t0, 2), 'summary': abl_summary, 'pairwise': pairwise, 'rows': abl_rows}, indent=2) + '\n',
            encoding='utf-8',
        )
        print('[ABLATION]', json.dumps(abl_summary, indent=2))
        print('[PAIRWISE]', json.dumps(pairwise, indent=2))

    # 3. Decision Latency Net-Benefit Sweep
    if 'latency' in parts:
        t0 = perf_counter()
        lat_tasks = []
        lat_scenarios = [('R1_19', 13101), ('R1_19', 13102), ('S3_HeavyReworkSurge_Tight', 13401), ('S4_TightStock_Supply', 13501)]
        configs = [
            ('d0_zero', dict(decision_latency_mode='zero', decision_latency_s=0.0, uok_budget_ms=50.0, uok_max_evals=256)),
            ('d0.05s', dict(decision_latency_mode='fixed_s', decision_latency_s=0.05, uok_budget_ms=50.0, uok_max_evals=256)),
            ('d0.20s', dict(decision_latency_mode='fixed_s', decision_latency_s=0.20, uok_budget_ms=50.0, uok_max_evals=256)),
            ('d0.50s', dict(decision_latency_mode='fixed_s', decision_latency_s=0.50, uok_budget_ms=50.0, uok_max_evals=256)),
            ('d1.00s', dict(decision_latency_mode='fixed_s', decision_latency_s=1.00, uok_budget_ms=50.0, uok_max_evals=256)),
            ('d2.00s', dict(decision_latency_mode='fixed_s', decision_latency_s=2.00, uok_budget_ms=50.0, uok_max_evals=256)),
            ('d5.00s', dict(decision_latency_mode='fixed_s', decision_latency_s=5.00, uok_budget_ms=50.0, uok_max_evals=256)),
            ('measured_wall', dict(decision_latency_mode='measured_wall', decision_latency_s=0.0, uok_budget_ms=50.0, uok_max_evals=256)),
        ]
        for st, sd in lat_scenarios:
            for cname, ckw in configs:
                arm_kw = dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='joint', unified_coord_mode='uok_joint', enable_fast_cvcr_tx=False, **ckw)
                lat_tasks.append(dict(stratum=st, seed=sd, arm=cname, arm_kw=arm_kw, deterministic_budget=(cname != 'measured_wall')))
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            lat_rows = list(pool.map(_run_one_sim, lat_tasks))
        lat_summary = {}
        for cname, _ in configs:
            rs = [r for r in lat_rows if r['arm'] == cname]
            lat_summary[cname] = {
                'n': len(rs),
                'pass_count': sum(1 for r in rs if r['constraint_status'] == 'PASS'),
                'tardiness_mean_s': round(mean(r['weighted_tardiness_s'] for r in rs), 2),
                'exposure_mean_s': round(mean(r['order_exposure_seconds'] for r in rs), 2),
                'plans_applied_total': sum(int(r['latency_metrics'].get('plans_applied', 0)) for r in rs),
                'stale_rejected_total': sum(int(r['latency_metrics'].get('stale_actions_rejected', 0)) for r in rs),
                'replan_coalesced_total': sum(int(r['latency_metrics'].get('replan_coalesced', 0)) for r in rs),
            }
        (out_dir / 'stage_g1d_decision_latency.json').write_text(
            json.dumps({'wall_s': round(perf_counter() - t0, 2), 'summary': lat_summary, 'rows': lat_rows}, indent=2) + '\n',
            encoding='utf-8',
        )
        print('[LATENCY]', json.dumps(lat_summary, indent=2))

    # 4. T1 Industry-Informed Process-Timing Sensitivity
    if 't1' in parts:
        t0 = perf_counter()
        t1_arms = ('H0_seq_strong', 'H0_m0_bnb', 'H0_ils_rh', 'H1b_hall', 'H2b_joint', 'B_ms_alns', 'B_ms_cpsat')
        t1_tasks = []
        for stratum in ('R1_19', 'S3_HeavyReworkSurge_Tight'):
            for seed in DEV_SEEDS[stratum]:
                for arm in t1_arms:
                    t1_tasks.append(dict(stratum=stratum, seed=seed, arm=arm, arm_kw=G1D_ARMS[arm], t1_industry=True, deterministic_budget=True))
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            t1_rows = list(pool.map(_run_one_sim, t1_tasks))
        t1_summary = {}
        for arm in t1_arms:
            rs = [r for r in t1_rows if r['arm'] == arm]
            t1_summary[arm] = {
                'n': len(rs),
                'pass_count': sum(1 for r in rs if r['constraint_status'] == 'PASS'),
                'completed_mean': round(mean(r['completed_orders'] for r in rs), 3),
                'tardiness_mean_s': round(mean(r['weighted_tardiness_s'] for r in rs), 2),
                'exposure_mean_s': round(mean(r['order_exposure_seconds'] for r in rs), 2),
                'formal_cycle_mean_s': round(mean(r['turnaround']['formal_cycle_mean_s'] for r in rs if r['turnaround']['formal_cycle_mean_s'] is not None), 2),
                'system_flow_mean_s': round(mean(r['turnaround']['system_flow_mean_s'] for r in rs if r['turnaround']['system_flow_mean_s'] is not None), 2),
            }
        (out_dir / 'stage_g1d_t1_timing_sensitivity.json').write_text(
            json.dumps({'wall_s': round(perf_counter() - t0, 2), 'summary': t1_summary, 'rows': t1_rows}, indent=2) + '\n',
            encoding='utf-8',
        )
        print('[T1_SENSITIVITY]', json.dumps(t1_summary, indent=2))

    print(f'ALL STAGE G1D DONE in {perf_counter() - t_all:.2f}s')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
