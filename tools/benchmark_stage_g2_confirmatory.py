"""Stage G2b Sealed Holdout Confirmatory Benchmark (--require-clean-git).

Head-to-head evaluates the frozen M2-Ext-Unified online core (H7_m0_bnb) against
strong decoupled and single-/multi-step competitors on FRESH UNTOUCHED holdout
seed blocks (41101..41515, never touched in Stage B+/E/E+/F/G1):
  1. B_seq_strong : dual_critical_path + sequential_decoupled (strong decoupled baseline)
  2. H7_m0_bnb    : literal M2-Ext-Unified preset (m0_bnb + fast_cvcr_tx + dual_critical_path + joint)
  3. B_ils_rh     : single-epoch ILS-RH competitor + fast_cvcr_tx
  4. H1b_hall     : UnifiedShopModel deconstructed physical + causal Hall scarcity + critical-path slack
  5. B_ms_alns    : equal-domain multi-step ALNS over UnifiedShopModel
  6. B_ms_cpsat   : equal-domain multi-step CP-SAT over UnifiedShopModel

Pre-registers a manifest with git HEAD + core source SHA-256 before execution,
records all 3 turnaround definitions, hard-constraint PASS status, paired
bootstrap 95% CIs, exact two-sided sign-test p-values, and Holm-Bonferroni
corrected p-values across all 5 strata.
"""
from __future__ import annotations

import os
for _var in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[_var] = '1'

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import math
from pathlib import Path
from random import Random
from statistics import mean, median
import subprocess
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
from amr_sched.rf_mars.simulator import RunConfig  # noqa: E402
from amr_sched.unified_runtime.objective_contract import GlobalObjectiveEvaluator  # noqa: E402
from amr_sched.unified_runtime.session import UnifiedSession  # noqa: E402
from amr_sched.unified_runtime.shift_takt import ShiftCalendar  # noqa: E402


HOLDOUT_BASE_SEEDS = {
    'R1_19': 41101,
    'R5_Cal_20': 41201,
    'R5_Cal_20_Tight': 41301,
    'S3_HeavyReworkSurge_Tight': 41401,
    'S4_TightStock_Supply': 41501,
}

G2_ARMS = {
    'B_seq_strong': {
        'preset': 'M2-Ext',
        'kwargs': dict(
            station_priority_mode='dual_critical_path',
            supply_dispatch_mode='sequential_decoupled',
            unified_coord_mode='off',
            enable_fast_cvcr_tx=False,
        ),
    },
    # Literal M2-Ext-Unified preset parity (zero hidden overrides on coordinator mode!).
    'H7_m0_bnb': {
        'preset': 'M2-Ext-Unified',
        'kwargs': {},
    },
    'B_ils_rh': {
        'preset': 'M2-Ext-Unified',
        'kwargs': dict(unified_coord_mode='ils_rh', enable_fast_cvcr_tx=True),
    },
    'H1b_hall': {
        'preset': 'M2-Ext-Unified',
        'kwargs': dict(unified_coord_mode='uok_hall', enable_fast_cvcr_tx=False),
    },
    'B_ms_alns': {
        'preset': 'M2-Ext-Unified',
        'kwargs': dict(unified_coord_mode='multistep_alns', enable_fast_cvcr_tx=False, uok_budget_ms=25.0, uok_max_evals=128),
    },
    'B_ms_cpsat': {
        'preset': 'M2-Ext-Unified',
        'kwargs': dict(unified_coord_mode='multistep_cpsat', enable_fast_cvcr_tx=False, uok_budget_ms=40.0, uok_max_evals=128),
    },
}

HASHED_SOURCES = (
    'amr_sched/unified_runtime/presets.py',
    'amr_sched/unified_runtime/rf_mars_engine.py',
    'amr_sched/unified_runtime/session.py',
    'amr_sched/unified_runtime/objective_contract.py',
    'amr_sched/algorithms/incremental_shop_eval.py',
    'amr_sched/algorithms/unified_shop_model.py',
    'amr_sched/algorithms/unified_opt_kernel.py',
    'amr_sched/algorithms/rolling_exact_repair.py',
    'tools/benchmark_stage_g2_confirmatory.py',
)


def _git_info() -> tuple[str, bool]:
    head = subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', 'HEAD'], text=True).strip()
    dirty = bool(subprocess.check_output(['git', '-C', str(ROOT), 'status', '--porcelain'], text=True).strip())
    return head, dirty


def _source_hashes() -> dict[str, str]:
    out = {}
    for rel in HASHED_SOURCES:
        p = ROOT / rel
        out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def _three_turnaround_metrics(engine, offer_cutoff_s: float) -> dict:
    finished = [w for w in engine.wagons.values() if w.completed_s is not None and w.spec.release_s < offer_cutoff_s]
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


def _run_one(task: dict) -> dict:
    stratum = task['stratum']
    seed = int(task['seed'])
    arm = task['arm']
    arm_spec = G2_ARMS[arm]
    spec = STRATA_SPECS[stratum]
    window_s = min(spec['hours'] * 3600, 7200)
    followup_s = 18000
    workload, overrides, _tape = materialize_tape(stratum, seed, window_s=window_s)

    t0 = perf_counter()
    sess = UnifiedSession.from_preset(
        f'g2-{stratum}-{seed}-{arm}',
        'railway03_slp',
        preset=arm_spec['preset'],
        workload=workload,
        config=RunConfig(seed=seed, fleet_size=int(spec['fleet']), horizon_s=followup_s),
        tick_s=window_s,
        frame_retention=1,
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
        deterministic_v400_budget=True,
        **overrides,
        **arm_spec['kwargs'],
    )
    sess.step_to(followup_s)
    wall_s = perf_counter() - t0

    snap_ev = GlobalObjectiveEvaluator.capture_session(sess, horizon_s=followup_s, offer_cutoff_s=window_s)
    ev = GlobalObjectiveEvaluator.evaluate(snap_ev)
    tel = sess._engine.unified_coord_telemetry()
    turns = _three_turnaround_metrics(sess._engine, window_s)
    return {
        'stratum': stratum,
        'seed': seed,
        'arm': arm,
        'resolved_mode': sess._engine.unified_coord_mode,
        'wall_s': round(wall_s, 3),
        'constraint_status': ev.constraint_status,
        'completed_orders': int(ev.objective.completed_orders),
        'weighted_tardiness_s': round(float(ev.objective.weighted_tardiness_s), 2),
        'order_exposure_seconds': round(float(ev.objective.order_exposure_seconds), 2),
        'residual_work_s': round(float(ev.objective.residual_work_s), 2),
        'external_cost': round(float(ev.objective.external_cost), 2),
        'turnaround': turns,
        'repair_p99_ms': tel.get('latencies', {}).get('exact_repair', {}).get('p99_ms', 0.0),
        'dispatch_e2e_p99_ms': tel.get('latencies', {}).get('dispatch_e2e', {}).get('p99_ms', 0.0),
    }


def _lex_key(r: dict) -> tuple:
    return (
        -int(r['completed_orders']),
        float(r['weighted_tardiness_s']),
        float(r['order_exposure_seconds']),
        float(r['residual_work_s']),
        float(r['external_cost']),
    )


def _exact_sign_test_p(wins: int, losses: int) -> float:
    n = wins + losses
    if n == 0:
        return 1.0
    k = min(wins, losses)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) / (2 ** n)
    return min(1.0, 2.0 * tail)


def _bootstrap_ci95(deltas: list[float], seed: int = 20261216, n_boot: int = 4000) -> tuple[float, float]:
    if not deltas:
        return (0.0, 0.0)
    rng = Random(seed)
    n = len(deltas)
    means = []
    for _ in range(n_boot):
        s = sum(deltas[rng.randrange(n)] for _ in range(n)) / n
        means.append(s)
    means.sort()
    return (round(means[int(0.025 * n_boot)], 2), round(means[int(0.975 * n_boot)], 2))


def _holm_adjust(p_map: dict[str, float]) -> dict[str, float]:
    items = sorted(p_map.items(), key=lambda kv: kv[1])
    m = len(items)
    adj = {}
    running_max = 0.0
    for idx, (k, p) in enumerate(items):
        val = min(1.0, p * (m - idx))
        running_max = max(running_max, val)
        adj[k] = round(running_max, 6)
    return adj


def main() -> int:
    parser = argparse.ArgumentParser(description='Stage G2b Sealed Holdout Confirmatory Benchmark')
    parser.add_argument('--seeds-per-stratum', type=int, default=15)
    parser.add_argument('--workers', type=int, default=6)
    parser.add_argument('--require-clean-git', action='store_true')
    parser.add_argument('--out-dir', type=Path, default=ROOT / 'docs' / 'research')
    args = parser.parse_args()

    git_head, dirty = _git_info()
    if args.require_clean_git and dirty:
        raise SystemExit('ERROR: --require-clean-git failed: working tree is dirty!')

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    seed_blocks = {
        st: list(range(base, base + args.seeds_per_stratum))
        for st, base in HOLDOUT_BASE_SEEDS.items()
    }
    manifest = {
        'protocol': 'Stage G2b Sealed Holdout Confirmatory',
        'git_head': git_head,
        'git_dirty': dirty,
        'source_sha256': _source_hashes(),
        'arms': list(G2_ARMS.keys()),
        'seed_blocks': seed_blocks,
        'total_runs': sum(len(v) for v in seed_blocks.values()) * len(G2_ARMS),
        'primary_endpoint': 'Paired lexicographic GlobalObjectiveEvaluator rank & Holm-corrected sign test across 5 strata',
    }
    manifest_path = out_dir / 'stage_g2_holdout_confirmatory.manifest.json'
    manifest_path.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')

    tasks = [
        {'stratum': st, 'seed': sd, 'arm': arm}
        for st, seeds in seed_blocks.items()
        for sd in seeds
        for arm in G2_ARMS
    ]
    t0 = perf_counter()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(_run_one, tasks))
    wall_s = round(perf_counter() - t0, 2)

    # Overall summary per arm.
    summary = {}
    for arm in G2_ARMS:
        rs = [r for r in rows if r['arm'] == arm]
        formal = [r['turnaround']['formal_cycle_mean_s'] for r in rs if r['turnaround']['formal_cycle_mean_s'] is not None]
        flow = [r['turnaround']['system_flow_mean_s'] for r in rs if r['turnaround']['system_flow_mean_s'] is not None]
        extq = [r['turnaround']['external_queue_mean_s'] for r in rs if r['turnaround']['external_queue_mean_s'] is not None]
        summary[arm] = {
            'n': len(rs),
            'pass_count': sum(1 for r in rs if r['constraint_status'] == 'PASS'),
            'completed_mean': round(mean(r['completed_orders'] for r in rs), 3),
            'tardiness_mean_s': round(mean(r['weighted_tardiness_s'] for r in rs), 2),
            'exposure_mean_s': round(mean(r['order_exposure_seconds'] for r in rs), 2),
            'formal_cycle_mean_s': round(mean(formal), 2) if formal else None,
            'system_flow_mean_s': round(mean(flow), 2) if flow else None,
            'external_queue_mean_s': round(mean(extq), 2) if extq else None,
            'wall_mean_s': round(mean(r['wall_s'] for r in rs), 2),
            'repair_p99_median_ms': round(median(r['repair_p99_ms'] for r in rs), 2),
            'repair_p99_max_ms': round(max(r['repair_p99_ms'] for r in rs), 2),
        }

    # Per-stratum summary + paired comparisons against B_seq_strong and H7_m0_bnb.
    by_pair = defaultdict(dict)
    for r in rows:
        by_pair[(r['stratum'], r['seed'])][r['arm']] = r

    by_stratum = {}
    for st in HOLDOUT_BASE_SEEDS:
        by_stratum[st] = {}
        for arm in G2_ARMS:
            rs = [r for r in rows if r['stratum'] == st and r['arm'] == arm]
            by_stratum[st][arm] = {
                'completed_mean': round(mean(r['completed_orders'] for r in rs), 3),
                'tardiness_mean_s': round(mean(r['weighted_tardiness_s'] for r in rs), 2),
                'exposure_mean_s': round(mean(r['order_exposure_seconds'] for r in rs), 2),
            }

    pairwise = {}
    for base in ('B_seq_strong', 'H7_m0_bnb', 'B_ils_rh'):
        pairwise[base] = {}
        for cand in G2_ARMS:
            if cand == base:
                continue
            w_all = t_all = l_all = 0
            tard_deltas_all = []
            exp_deltas_all = []
            strata_p = {}
            strata_wtl = {}
            for st in HOLDOUT_BASE_SEEDS:
                ws = ts = ls = 0
                td_st = []
                for sd in seed_blocks[st]:
                    c = by_pair[(st, sd)][cand]
                    b = by_pair[(st, sd)][base]
                    ck, bk = _lex_key(c), _lex_key(b)
                    if ck < bk:
                        ws += 1
                    elif ck > bk:
                        ls += 1
                    else:
                        ts += 1
                    td_st.append(c['weighted_tardiness_s'] - b['weighted_tardiness_s'])
                    exp_deltas_all.append(c['order_exposure_seconds'] - b['order_exposure_seconds'])
                w_all += ws
                t_all += ts
                l_all += ls
                tard_deltas_all.extend(td_st)
                strata_wtl[st] = f'{ws}W/{ts}T/{ls}L'
                strata_p[st] = _exact_sign_test_p(ws, ls)
            holm_p = _holm_adjust(strata_p)
            pairwise[base][cand] = {
                'overall_wtl': f'{w_all}W/{t_all}T/{l_all}L',
                'overall_sign_p': round(_exact_sign_test_p(w_all, l_all), 6),
                'tardiness_delta_mean_s': round(mean(tard_deltas_all), 2),
                'tardiness_delta_ci95_s': list(_bootstrap_ci95(tard_deltas_all)),
                'exposure_delta_mean_s': round(mean(exp_deltas_all), 2),
                'exposure_delta_ci95_s': list(_bootstrap_ci95(exp_deltas_all)),
                'by_stratum_wtl': strata_wtl,
                'by_stratum_holm_p': holm_p,
            }

    payload = {
        'manifest': manifest,
        'wall_s': wall_s,
        'summary': summary,
        'by_stratum': by_stratum,
        'pairwise': pairwise,
        'rows': rows,
    }
    out_path = out_dir / 'stage_g2_holdout_confirmatory.json'
    out_path.write_text(json.dumps(payload, indent=2) + '\n', encoding='utf-8')
    print('[G2B SUMMARY]', json.dumps(summary, indent=2))
    print('[G2B PAIRWISE vs B_seq_strong]', json.dumps({k: v['overall_wtl'] + f" (p={v['overall_sign_p']}, dT={v['tardiness_delta_mean_s']}, CI={v['tardiness_delta_ci95_s']})" for k, v in pairwise['B_seq_strong'].items()}, indent=2))
    print('[G2B PAIRWISE vs H7_m0_bnb]', json.dumps({k: v['overall_wtl'] + f" (p={v['overall_sign_p']}, dT={v['tardiness_delta_mean_s']}, CI={v['tardiness_delta_ci95_s']})" for k, v in pairwise['H7_m0_bnb'].items()}, indent=2))
    print(f'STAGE G2B DONE in {wall_s}s')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
