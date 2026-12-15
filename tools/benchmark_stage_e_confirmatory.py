"""Stage E paired confirmatory benchmark harness (dev calibration & sealed holdout).

Enforces:
- Zero ``tracemalloc`` (zero-overhead OS peak RSS + native perf_counter_ns latencies)
- Four-state hard-constraint evidence (PASS / FAIL / UNKNOWN / NA)
- Honest ``OBSERVED`` external_cost (deadhead_s + energy_kwh + plan_churn)
- Distinct non-overlapping seed blocks per stratum (never reusing seed integers across strata)
- Confounder-free 7/8-arm ablation matrix with identical unpriced L2 bay scoring
  between ``B_seq_strong`` and ``C_joint_no_price``
- Pre-registered primary estimand: paired lexicographic superiority of ``C_unified``
  over ``B_seq_strong`` with frozen tie tolerances, exact two-sided binomial sign test,
  Wilcoxon signed-rank test, and Holm-Bonferroni multiplicity correction across strata.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import math
import platform
import statistics
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from hashlib import sha256
from pathlib import Path
from random import Random
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
TOOLS = Path(__file__).resolve().parent
for path in (str(ROOT), str(TOOLS)):
    if path not in sys.path:
        sys.path.insert(0, path)

from amr_sched.algorithms.v400_control import V400Flags  # noqa: E402
from amr_sched.rf_mars.kitting_dag import Workload, make_workload  # noqa: E402
from amr_sched.rf_mars.schema import BRANCHES  # noqa: E402
from amr_sched.rf_mars.simulator import RunConfig  # noqa: E402
from amr_sched.unified_runtime.integrated_model import (  # noqa: E402
    IntegratedScheduleConfig,
    RepairClass,
    rework,
)
from amr_sched.unified_runtime.objective_contract import GlobalObjectiveEvaluator  # noqa: E402
from amr_sched.unified_runtime.session import UnifiedSession  # noqa: E402
from amr_sched.unified_runtime.shift_takt import ShiftCalendar  # noqa: E402

STRATA_SPECS: dict[str, dict] = {
    'R1_19': dict(
        index=1, count=50, fleet=19, hours=24, span=20, wave=1, mix='standard', due=0.91,
        bays=None, heavy_shock=False, initial_inventory=None, safety_stock=None, reorder_qty=None,
    ),
    'R5_Cal_20': dict(
        index=2, count=36, fleet=20, hours=16, span=12, wave=3, mix='balanced', due=2.30,
        bays=None, heavy_shock=False, initial_inventory=None, safety_stock=None, reorder_qty=None,
    ),
    'R5_Cal_20_Tight': dict(
        index=3, count=36, fleet=20, hours=16, span=12, wave=3, mix='balanced', due=1.35,
        bays=None, heavy_shock=False, initial_inventory=None, safety_stock=None, reorder_qty=None,
    ),
    'S3_HeavyReworkSurge_Tight': dict(
        index=4, count=45, fleet=20, hours=16, span=12, wave=2, mix='heavy_peak', due=1.45,
        bays={'bogie_core': 1, 'wheelset': 1}, heavy_shock=True,
        initial_inventory=None, safety_stock=None, reorder_qty=None,
    ),
    'S4_TightStock_Supply': dict(
        index=5, count=50, fleet=19, hours=24, span=20, wave=1, mix='standard', due=1.05,
        bays=None, heavy_shock=False,
        initial_inventory={'bearing': 2, 'seal': 2, 'brake_shoe': 2},
        safety_stock={'bearing': 4, 'seal': 4, 'brake_shoe': 4},
        reorder_qty={'bearing': 4, 'seal': 4, 'brake_shoe': 4},
    ),
}

COMMON_ARMS = (
    'B0_safety',
    'B_seq_decoupled',
    'B_seq_strong',
    'C_joint_no_price',
    'C_unified_no_tx',
    'C_unified',
    'C_unified_plus_wink',
)
S4_EXTRA_ARM = 'C_joint_no_price_seq_supply'

LEX_TIE_TOLERANCES = {
    'completed_orders': 0.0,
    'weighted_tardiness_s': 30.0,
    'order_exposure_seconds': 30.0,
    'residual_work_s': 30.0,
    'external_cost': 10.0,
}

# Student-t 97.5% two-sided critical values for df = 1..30 (normal 1.96 above 30).
_T_CRIT_95 = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306,
    9: 2.262, 10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131, 16: 2.120,
    17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086, 21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064,
    25: 2.060, 26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042,
}


def _peak_rss_mib() -> float | None:
    if platform.system() == 'Windows':
        try:
            class _PMC(ctypes.Structure):
                _fields_ = [
                    ('cb', ctypes.c_ulong),
                    ('PageFaultCount', ctypes.c_ulong),
                    ('PeakWorkingSetSize', ctypes.c_size_t),
                    ('WorkingSetSize', ctypes.c_size_t),
                    ('QuotaPeakPagedPoolUsage', ctypes.c_size_t),
                    ('QuotaPagedPoolUsage', ctypes.c_size_t),
                    ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t),
                    ('QuotaNonPagedPoolUsage', ctypes.c_size_t),
                    ('PagefileUsage', ctypes.c_size_t),
                    ('PeakPagefileUsage', ctypes.c_size_t),
                ]

            k32 = ctypes.windll.kernel32
            k32.K32GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
            k32.K32GetProcessMemoryInfo.restype = ctypes.c_bool
            pmc = _PMC()
            pmc.cb = ctypes.sizeof(pmc)
            if k32.K32GetProcessMemoryInfo(ctypes.c_void_p(-1), ctypes.byref(pmc), pmc.cb):
                return round(pmc.PeakWorkingSetSize / (1024.0 * 1024.0), 3)
        except Exception:
            return None
        return None
    try:
        import resource
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return round(rss / (1024.0 * 1024.0 if platform.system() == 'Darwin' else 1024.0), 3)
    except Exception:
        return None


def _digest(value) -> str:
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _source_hashes() -> dict[str, str]:
    rel_paths = (
        'tools/benchmark_stage_e_confirmatory.py',
        'amr_sched/algorithms/unified_dual_coord.py',
        'amr_sched/algorithms/wink_tpg.py',
        'amr_sched/unified_runtime/objective_contract.py',
        'amr_sched/unified_runtime/battery_charging.py',
        'amr_sched/unified_runtime/cvcr_bridge.py',
        'amr_sched/unified_runtime/integrated_model.py',
        'amr_sched/unified_runtime/rf_mars_engine.py',
        'amr_sched/unified_runtime/session.py',
    )
    return {p: sha256((ROOT / p).read_bytes()).hexdigest() for p in rel_paths}


def materialize_tape(stratum: str, seed: int):
    spec = STRATA_SPECS[stratum]
    waves = math.ceil(spec['count'] / spec['wave'])
    period = int(spec['span'] * 3600 / waves)
    base = make_workload(seed, waves=waves, wagons_per_wave=spec['wave'], wave_period_s=period, release_jitter_s=30)
    wagons = base.wagons[:spec['count']]
    overrides, shocks = {}, []
    if spec['heavy_shock']:
        rng = Random(f'stage_e/shock/{stratum}/{seed}')
        times = [6 * 3600 + rng.randrange(0, 7200) for _ in range(8)]
        templates = rng.sample(wagons, len(times))
        added = tuple(replace(w, id=spec['count'] + i, release_s=t)
                      for i, (w, t) in enumerate(zip(templates, sorted(times))))
        wagons = (*wagons, *added)
        overrides['wagon_class_overrides'] = dict.fromkeys((w.id for w in added), RepairClass.HEAVY)
        overrides['forced_wheelset_rework'] = tuple(w.id for w in added if rng.random() < 0.9)
        shocks.append(dict(kind='heavy_rework_arrivals', start_s=21600, end_s=28800,
                           wagon_ids=[w.id for w in added]))
    config = IntegratedScheduleConfig(repair_class_mix=spec['mix'])
    classes = {w.id: overrides.get('wagon_class_overrides', {}).get(w.id, config.repair_class(seed, w.id))
               for w in wagons}
    outcomes = {f'{w.id}:{c}': (rework(classes[w.id], seed, w.id, c)
                                or (c == 'wheelset' and w.id in overrides.get('forced_wheelset_rework', ())))
                for w in wagons for c in BRANCHES}
    tape = dict(stratum=stratum, seed=seed, wagons=[asdict(w) for w in wagons],
                repair_classes={str(k): v.value for k, v in classes.items()}, rework=outcomes, timed_shocks=shocks)
    return Workload(tuple(wagons)), overrides, tape


def arm_options(arm: str) -> dict:
    if arm == 'B0_safety':
        return dict(station_priority_mode='spt', supply_dispatch_mode='joint',
                    unified_coord_mode='off', enable_fast_cvcr_tx=False, v400_flags=None)
    if arm == 'B_seq_decoupled':
        return dict(station_priority_mode='spt', supply_dispatch_mode='sequential_decoupled',
                    unified_coord_mode='off', enable_fast_cvcr_tx=False, v400_flags=None)
    if arm == 'B_seq_strong':
        return dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='sequential_decoupled',
                    unified_coord_mode='off', enable_fast_cvcr_tx=False, v400_flags=None)
    if arm == 'C_joint_no_price_seq_supply':
        return dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='sequential_decoupled',
                    unified_coord_mode='joint_no_price', enable_fast_cvcr_tx=True, v400_flags=None)
    if arm == 'C_joint_no_price':
        return dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='joint',
                    unified_coord_mode='joint_no_price', enable_fast_cvcr_tx=True, v400_flags=None)
    if arm == 'C_unified_no_tx':
        return dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='joint',
                    unified_coord_mode='dual_priced', enable_fast_cvcr_tx=False, v400_flags=None)
    if arm == 'C_unified':
        return dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='joint',
                    unified_coord_mode='dual_priced', enable_fast_cvcr_tx=True, v400_flags=None)
    if arm == 'C_unified_plus_wink':
        return dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='joint',
                    unified_coord_mode='dual_priced', enable_fast_cvcr_tx=True,
                    v400_flags=V400Flags(active_wink_tpg=True))
    raise ValueError(f'unknown arm: {arm}')


def _latency_block(values, guard_ms: float = 8.0) -> dict:
    if not values:
        return {'count': 0, 'total_ms': 0.0, 'p50_ms': 0.0, 'p95_ms': 0.0, 'p99_ms': 0.0,
                'max_ms': 0.0, 'over_guard_count': 0, 'guard_ms': guard_ms}
    ordered = sorted(float(v) for v in values)
    n = len(ordered)
    return {
        'count': n,
        'total_ms': round(sum(ordered), 4),
        'p50_ms': round(ordered[max(0, math.ceil(n * 0.50) - 1)], 4),
        'p95_ms': round(ordered[max(0, math.ceil(n * 0.95) - 1)], 4),
        'p99_ms': round(ordered[max(0, math.ceil(n * 0.99) - 1)], 4),
        'max_ms': round(ordered[-1], 4),
        'over_guard_count': sum(v > guard_ms for v in ordered),
        'guard_ms': guard_ms,
    }


def run_pair(task):
    stratum, seed, arms, horizon_s, followup_extra_s = task
    spec = STRATA_SPECS[stratum]
    workload, overrides, tape = materialize_tape(stratum, seed)
    tape_sha = _digest(tape)
    window = min(spec['hours'] * 3600, horizon_s)
    followup = window + followup_extra_s
    rows = {}
    tape_checks = []
    for arm in arms:
        opts = arm_options(arm)
        started = perf_counter()
        session = UnifiedSession.from_preset(
            f'stage-e-{stratum}-{seed}-{arm}', 'railway03_slp', preset='M2-Ext',
            workload=workload, config=RunConfig(seed=seed, fleet_size=spec['fleet'], horizon_s=followup),
            tick_s=window, frame_retention=1, shift_calendar=ShiftCalendar.preset(spec['hours']),
            repair_class_mix=spec['mix'], station_priority_mode=opts['station_priority_mode'],
            bay_capacities_override=spec['bays'], due_allowance_multiplier=spec['due'],
            fleet_model='non_nested_5class', physical_feedback=True, reservation_backend='native',
            causal_rework=True, enable_dynamic_recovery=True, enable_pdg_liveness=True,
            enable_r3_runtime=True, wms_inventory_mode='strict_causal', asrs_physical_dispatch=True,
            initial_inventory=spec['initial_inventory'], safety_stock=spec['safety_stock'],
            reorder_qty=spec['reorder_qty'],
            supply_dispatch_mode=opts['supply_dispatch_mode'],
            v400_coupling='orthogonal', v400_flags=opts['v400_flags'],
            deterministic_v400_budget=True,
            unified_coord_mode=opts['unified_coord_mode'],
            enable_fast_cvcr_tx=opts['enable_fast_cvcr_tx'],
            **overrides,
        )
        engine = session._engine
        tape_ok = (
            all(engine._repair_classes[int(wid)].value == val for wid, val in tape['repair_classes'].items())
            and all(engine._rework.get((int(k.split(':')[0]), k.split(':')[1]), False) == val
                    for k, val in tape['rework'].items())
        )
        tape_checks.append(tape_ok)
        session.run(window)
        session.run(followup)
        wall_s = perf_counter() - started
        snap = GlobalObjectiveEvaluator.capture_session(session, horizon_s=followup, offer_cutoff_s=window)
        result = GlobalObjectiveEvaluator.evaluate(snap)
        lat = engine._v400_latencies_ms
        tel = session.unified_coord_telemetry()
        asrs_replenish_jobs = sum(1 for j in engine.jobs if j.phase == 'asrs_replenish')
        asrs_replenish_delivered = sum(1 for j in engine.jobs if j.phase == 'asrs_replenish' and j.delivered_s is not None)
        stockout_holds = len(getattr(session._mes_wms, 'stockout_holds', ())) if hasattr(session._mes_wms, 'stockout_holds') else 0
        wms_snap = session._mes_wms.snapshot()
        rows[arm] = {
            'arm': arm,
            'stratum': stratum,
            'seed': seed,
            'wall_clock_s': round(wall_s, 4),
            'peak_rss_mib': _peak_rss_mib(),
            'result': result.as_record(),
            'unified_telemetry': tel,
            'latencies': {
                'dual_price': _latency_block(lat.get('dual_price', ()), 8.0),
                'unified_match': _latency_block(lat.get('unified_match', ()), 8.0),
                'unified_tx': _latency_block(lat.get('unified_tx', ()), 8.0),
                'wink_tpg': _latency_block(lat.get('wink_tpg', ()), 8.0),
                'dispatch_e2e': _latency_block(lat.get('dispatch_e2e', ()), 8.0),
            },
            'supply_stats': {
                'asrs_replenish_jobs': asrs_replenish_jobs,
                'asrs_replenish_delivered': asrs_replenish_delivered,
                'wms_replenishments_created': len(getattr(wms_snap, 'replenishments', ())),
                'wms_stockout_holds_total': len(getattr(wms_snap, 'stockout_holds', ())),
                'bg_asrs_deferred_count': int(getattr(engine, '_bg_asrs_deferred_count', 0)),
                'strict_replenish_dispatch_failures': int(getattr(session, '_strict_replenishment_dispatch_failures', 0)),
                'stockout_holds_active': stockout_holds,
            },
        }
    return {
        'stratum': stratum,
        'seed': seed,
        'window_s': window,
        'followup_s': followup,
        'exogenous_tape_sha256': tape_sha,
        'paired_tape_equal': all(tape_checks),
        'rows': rows,
    }


def _lex_compare(cand_res: dict, ref_res: dict) -> int:
    """Return +1 if cand beats ref under frozen tolerances, -1 if worse, 0 if tie."""
    rank = {'PASS': 2, 'UNKNOWN': 1, 'FAIL': 0}
    cr, rr = rank[cand_res['constraint_status']], rank[ref_res['constraint_status']]
    if cr != rr:
        return 1 if cr > rr else -1
    co, ro = cand_res['objective'], ref_res['objective']
    if co['completed_orders'] - ro['completed_orders'] > LEX_TIE_TOLERANCES['completed_orders']:
        return 1
    if ro['completed_orders'] - co['completed_orders'] > LEX_TIE_TOLERANCES['completed_orders']:
        return -1
    for metric in ('weighted_tardiness_s', 'order_exposure_seconds', 'residual_work_s', 'external_cost'):
        tol = LEX_TIE_TOLERANCES[metric]
        diff = co[metric] - ro[metric]  # lower is better
        if diff < -tol:
            return 1
        if diff > tol:
            return -1
    return 0


def _exact_sign_test_p(wins: int, losses: int) -> float:
    n = wins + losses
    if n == 0:
        return 1.0
    k = min(wins, losses)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / (2.0 ** n)
    return min(1.0, 2.0 * tail)


def _wilcoxon_signed_rank_p(diffs: list[float]) -> float:
    """Two-sided Wilcoxon signed-rank p-value (exact for n<=16, normal approx with tie correction above)."""
    nz = [d for d in diffs if abs(d) > 1e-9]
    n = len(nz)
    if n == 0:
        return 1.0
    abs_sorted = sorted((abs(d), 1 if d > 0 else -1) for d in nz)
    ranks = []
    tie_groups = []
    i = 0
    while i < n:
        j = i + 1
        while j < n and abs(abs_sorted[j][0] - abs_sorted[i][0]) <= 1e-12:
            j += 1
        avg_rank = 0.5 * ((i + 1) + j)
        for idx in range(i, j):
            ranks.append((avg_rank, abs_sorted[idx][1]))
        if j - i > 1:
            tie_groups.append(j - i)
        i = j
    w_plus = sum(r for r, s in ranks if s > 0)
    w_minus = sum(r for r, s in ranks if s < 0)
    w_stat = min(w_plus, w_minus)
    if n <= 16 and not tie_groups:
        # Exact enumeration over 2^n sign assignments (<= 65536).
        total = 1 << n
        r_vals = [r for r, _ in ranks]
        extreme = 0
        for mask in range(total):
            s_val = 0.0
            for bit in range(n):
                if (mask >> bit) & 1:
                    s_val += r_vals[bit]
            if s_val <= w_stat + 1e-9:
                extreme += 1
        return min(1.0, 2.0 * extreme / total)
    mean_w = n * (n + 1) / 4.0
    var_w = n * (n + 1) * (2 * n + 1) / 24.0
    for t in tie_groups:
        var_w -= (t * t * t - t) / 48.0
    if var_w <= 0.0:
        return 1.0
    z = (abs(w_stat - mean_w) - 0.5) / math.sqrt(var_w)
    z = max(0.0, z)
    return min(1.0, math.erfc(z / math.sqrt(2.0)))


def _holm_bonferroni(p_values: dict[str, float]) -> dict[str, float]:
    ordered = sorted(p_values.items(), key=lambda kv: kv[1])
    m = len(ordered)
    adjusted = {}
    running_max = 0.0
    for idx, (key, p) in enumerate(ordered):
        adj = min(1.0, p * (m - idx))
        running_max = max(running_max, adj)
        adjusted[key] = round(running_max, 6)
    return adjusted


def _summarize_contrast(stratum_pairs: list[dict], cand: str, ref: str) -> dict:
    available = [p for p in stratum_pairs if cand in p['rows'] and ref in p['rows']]
    n = len(available)
    if n == 0:
        return {}
    wins = ties = losses = 0
    for p in available:
        c = _lex_compare(p['rows'][cand]['result'], p['rows'][ref]['result'])
        if c > 0:
            wins += 1
        elif c < 0:
            losses += 1
        else:
            ties += 1
    wall_deltas = [p['rows'][cand]['wall_clock_s'] - p['rows'][ref]['wall_clock_s'] for p in available]
    wall_ratios = [p['rows'][cand]['wall_clock_s'] / max(1e-9, p['rows'][ref]['wall_clock_s']) for p in available]
    mean_dwall = statistics.mean(wall_deltas)
    t_crit = _T_CRIT_95.get(n - 1, 1.96) if n > 1 else 0.0

    # Choose primary continuous endpoint for Wilcoxon: tardiness if any non-zero, else order_exposure_seconds.
    any_tard = any(
        p['rows'][cand]['result']['objective']['weighted_tardiness_s'] > 0
        or p['rows'][ref]['result']['objective']['weighted_tardiness_s'] > 0
        for p in available
    )
    primary_metric = 'weighted_tardiness_s' if any_tard else 'order_exposure_seconds'

    metrics_out = {}
    for metric in ('completed_orders', 'weighted_tardiness_s', 'order_exposure_seconds',
                   'shop_wip_order_seconds', 'residual_work_s', 'external_cost'):
        diffs = [
            p['rows'][cand]['result']['objective'][metric] - p['rows'][ref]['result']['objective'][metric]
            for p in available
        ]
        m = statistics.mean(diffs)
        sd = statistics.stdev(diffs) if n > 1 else 0.0
        half = t_crit * sd / math.sqrt(n) if n > 1 else 0.0
        dz = (m / sd) if sd > 1e-12 else 0.0
        # Improvement sign: higher completed_orders is better; lower is better for all other metrics.
        gain = m if metric == 'completed_orders' else -m
        gain_per_cpu = round(gain / mean_dwall, 4) if mean_dwall > 0.05 else None
        metrics_out[metric] = {
            'mean_delta': round(m, 3),
            'stdev': round(sd, 3),
            'ci95': [round(m - half, 3), round(m + half, 3)],
            'cohens_dz': round(dz, 3),
            'wilcoxon_p': round(_wilcoxon_signed_rank_p(diffs), 6),
            'gain_per_extra_cpu_s': gain_per_cpu,
        }

    return {
        'candidate': cand,
        'reference': ref,
        'n_pairs': n,
        'lex_wins': wins,
        'lex_ties': ties,
        'lex_losses': losses,
        'sign_test_p': round(_exact_sign_test_p(wins, losses), 6),
        'primary_continuous_metric': primary_metric,
        'primary_wilcoxon_p': metrics_out[primary_metric]['wilcoxon_p'],
        'mean_wall_delta_s': round(mean_dwall, 4),
        'mean_wall_ratio': round(statistics.mean(wall_ratios), 4),
        'metrics': metrics_out,
    }


def _aggregate_arm(stratum_pairs: list[dict], arm: str) -> dict:
    recs = [p['rows'][arm] for p in stratum_pairs if arm in p['rows']]
    if not recs:
        return {}
    statuses = {}
    ext_statuses = {}
    for r in recs:
        st = r['result']['constraint_status']
        statuses[st] = statuses.get(st, 0) + 1
        es = r['result']['diagnostics']['external_cost_status']
        ext_statuses[es] = ext_statuses.get(es, 0) + 1
    rss = [r['peak_rss_mib'] for r in recs if r['peak_rss_mib'] is not None]
    out = {
        'n': len(recs),
        'constraint_statuses': statuses,
        'external_cost_statuses': ext_statuses,
        'wall_clock_s_mean': round(statistics.mean(r['wall_clock_s'] for r in recs), 3),
        'peak_rss_mib_max': round(max(rss), 2) if rss else None,
        'objective_means': {
            m: round(statistics.mean(r['result']['objective'][m] for r in recs), 2)
            for m in ('completed_orders', 'weighted_tardiness_s', 'order_exposure_seconds',
                      'shop_wip_order_seconds', 'residual_work_s', 'external_cost')
        },
        'liveness_max_wait_s': round(max(r['result']['diagnostics']['liveness']['max_job_wait_s'] for r in recs), 1),
        'starvation_total': sum(int(r['result']['diagnostics']['liveness']['starvation_count']) for r in recs),
        'latencies_max_p99_ms': {
            k: round(max(r['latencies'][k]['p99_ms'] for r in recs), 4)
            for k in ('dual_price', 'unified_match', 'unified_tx', 'wink_tpg', 'dispatch_e2e')
        },
        'latencies_over_guard_total': {
            k: sum(int(r['latencies'][k]['over_guard_count']) for r in recs)
            for k in ('dual_price', 'unified_match', 'unified_tx', 'wink_tpg', 'dispatch_e2e')
        },
        'supply_totals': {
            k: sum(int(r['supply_stats'][k]) for r in recs)
            for k in ('asrs_replenish_jobs', 'asrs_replenish_delivered',
                      'wms_replenishments_created', 'wms_stockout_holds_total', 'bg_asrs_deferred_count')
        },
    }
    mc = sum(int(r['unified_telemetry']['metrics'].get('match_calls', 0)) for r in recs)
    sc = sum(int(r['unified_telemetry']['metrics'].get('selection_competition_epochs', 0)) for r in recs)
    ac = sum(int(r['unified_telemetry']['metrics'].get('assignment_changed_epochs', 0)) for r in recs)
    fb = sum(int(r['unified_telemetry']['metrics'].get('displacement_guard_fallbacks', 0)) for r in recs)
    tx_att = sum(int(r['unified_telemetry']['tx_stats'].get('tx_attempted', 0)) for r in recs)
    tx_com = sum(int(r['unified_telemetry']['tx_stats'].get('tx_committed', 0)) for r in recs)
    tx_chg = sum(int(r['unified_telemetry']['tx_stats'].get('tx_executable_changed', 0)) for r in recs)
    out['coord_rates'] = {
        'match_calls': mc,
        'selection_competition_share': round(sc / mc, 4) if mc else 0.0,
        'assignment_changed_share': round(ac / mc, 4) if mc else 0.0,
        'displacement_fallback_rate': round(fb / mc, 4) if mc else 0.0,
        'tx_attempted': tx_att,
        'tx_committed': tx_com,
        'tx_commit_rate': round(tx_com / tx_att, 4) if tx_att else 0.0,
        'tx_executable_change_rate': round(tx_chg / tx_att, 4) if tx_att else 0.0,
    }
    return out


def seeds_for_stratum(stratum: str, split: str, count_override: int | None = None) -> list[int]:
    idx = STRATA_SPECS[stratum]['index']
    if split == 'dev':
        n = 5 if count_override is None else count_override
        base = 11000 + 100 * idx
    elif split == 'holdout':
        n = 20 if count_override is None else count_override
        base = 21000 + 100 * idx
    else:
        raise ValueError("split must be 'dev' or 'holdout'")
    return [base + i for i in range(1, n + 1)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--split', choices=('dev', 'holdout'), required=True)
    parser.add_argument('--out-json', type=Path, required=True)
    parser.add_argument('--strata', default=','.join(STRATA_SPECS))
    parser.add_argument('--seeds', default=None, help='Optional explicit comma-separated seed list (dev testing only)')
    parser.add_argument('--seeds-per-stratum', type=int, default=None)
    parser.add_argument('--arms', default=None)
    parser.add_argument('--horizon-s', type=int, default=7200)
    parser.add_argument('--followup-extra-s', type=int, default=10800)
    parser.add_argument('--workers', type=int, default=4, choices=range(1, 9))
    args = parser.parse_args()

    selected_strata = tuple(s.strip() for s in args.strata.split(',') if s.strip())
    for s in selected_strata:
        if s not in STRATA_SPECS:
            parser.error(f'unknown stratum: {s}')

    explicit_seeds = [int(x) for x in args.seeds.split(',')] if args.seeds else None
    explicit_arms = tuple(a.strip() for a in args.arms.split(',') if a.strip()) if args.arms else None

    hashes_before = _source_hashes()
    tasks = []
    seed_plan = {}
    for stratum in selected_strata:
        s_seeds = explicit_seeds if explicit_seeds is not None else seeds_for_stratum(
            stratum, args.split, args.seeds_per_stratum,
        )
        seed_plan[stratum] = list(s_seeds)
        if explicit_arms is not None:
            s_arms = explicit_arms
        else:
            s_arms = (*COMMON_ARMS[:3], S4_EXTRA_ARM, *COMMON_ARMS[3:]) if stratum == 'S4_TightStock_Supply' else COMMON_ARMS
        for seed in s_seeds:
            tasks.append((stratum, seed, s_arms, args.horizon_s, args.followup_extra_s))

    started_all = perf_counter()
    pairs = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for idx, pair in enumerate(pool.map(run_pair, tasks), start=1):
            pairs.append(pair)
            c_st = pair['rows'].get('C_unified', {}).get('result', {}).get('constraint_status', '-')
            print(f'[{idx}/{len(tasks)}] {pair["stratum"]} seed={pair["seed"]} '
                  f'tape_eq={pair["paired_tape_equal"]} C_unified={c_st}', flush=True)

    hashes_after = _source_hashes()
    if hashes_before != hashes_after:
        raise RuntimeError('Source files mutated during Stage E benchmark execution')

    summary_by_stratum = {}
    primary_contrasts = {}
    secondary_contrasts = {}
    sign_ps = {}
    wilcoxon_ps = {}
    for stratum in selected_strata:
        s_pairs = [p for p in pairs if p['stratum'] == stratum]
        arm_order = list(s_pairs[0]['rows'].keys()) if s_pairs else []
        summary_by_stratum[stratum] = {arm: _aggregate_arm(s_pairs, arm) for arm in arm_order}
        prim = _summarize_contrast(s_pairs, 'C_unified', 'B_seq_strong')
        primary_contrasts[stratum] = prim
        if prim:
            sign_ps[stratum] = prim['sign_test_p']
            wilcoxon_ps[stratum] = prim['primary_wilcoxon_p']
        sec_pairs = [
            ('C_unified', 'B0_safety'),
            ('C_unified', 'C_joint_no_price'),
            ('C_unified', 'C_unified_no_tx'),
            ('C_unified_plus_wink', 'C_unified'),
            ('B_seq_strong', 'B_seq_decoupled'),
        ]
        if stratum == 'S4_TightStock_Supply':
            sec_pairs.append(('C_joint_no_price', 'C_joint_no_price_seq_supply'))
        secondary_contrasts[stratum] = {
            f'{c}__vs__{r}': _summarize_contrast(s_pairs, c, r) for c, r in sec_pairs
        }

    holm_sign = _holm_bonferroni(sign_ps)
    holm_wilcoxon = _holm_bonferroni(wilcoxon_ps)
    for stratum, prim in primary_contrasts.items():
        if prim:
            prim['holm_sign_p'] = holm_sign[stratum]
            prim['holm_wilcoxon_p'] = holm_wilcoxon[stratum]

    report = {
        'study': f'stage_e_{args.split}_confirmatory',
        'split': args.split,
        'status': ('CONFIRMATORY_SEALED_HOLDOUT' if args.split == 'holdout' else 'DEVELOPMENT_CALIBRATION_ONLY'),
        'simulated_benchmark': True,
        'pre_registered_primary_estimand': {
            'candidate': 'C_unified',
            'reference': 'B_seq_strong',
            'rule': 'paired lexicographic superiority with frozen tie tolerances + Holm-Bonferroni across strata',
            'tie_tolerances': LEX_TIE_TOLERANCES,
            'multiplicity_family': list(selected_strata),
        },
        'strata': list(selected_strata),
        'seed_plan': seed_plan,
        'horizon_s': args.horizon_s,
        'followup_s': args.horizon_s + args.followup_extra_s,
        'total_wall_s': round(perf_counter() - started_all, 2),
        'environment': {
            'platform': platform.platform(),
            'python': platform.python_version(),
            'processor': platform.processor(),
            'workers': args.workers,
        },
        'source_sha256': hashes_before,
        'all_paired_tapes_equal': all(p['paired_tape_equal'] for p in pairs),
        'summary_by_stratum': summary_by_stratum,
        'primary_contrasts': primary_contrasts,
        'secondary_contrasts': secondary_contrasts,
        'pairs': pairs,
    }
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    print(f'WROTE {args.out_json} ({len(pairs)} paired scenarios, wall={report["total_wall_s"]}s)', flush=True)


if __name__ == '__main__':
    main()
