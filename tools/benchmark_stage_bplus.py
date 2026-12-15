"""Stage B+ paired orthogonal-arm pilot with four-state evaluator evidence.

All new arms share the same safety/operational infrastructure (native guarded
reservations, physical feedback/MetricShield, R3 battery runtime, strict causal
WMS) and differ only in explicitly requested optimization mechanisms.  The
historical B0 arm is retained under legacy coupling for reproducibility.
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
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
TOOLS = Path(__file__).resolve().parent
for path in (str(ROOT), str(TOOLS)):
    if path not in sys.path:
        sys.path.insert(0, path)

import benchmark_r2_m4_paired as paired  # noqa: E402

from amr_sched.algorithms.v400_control import V400Flags  # noqa: E402
from amr_sched.rf_mars.simulator import RunConfig  # noqa: E402
from amr_sched.unified_runtime.objective_contract import GlobalObjectiveEvaluator  # noqa: E402
from amr_sched.unified_runtime.session import UnifiedSession  # noqa: E402
from amr_sched.unified_runtime.shift_takt import ShiftCalendar  # noqa: E402

ARMS = ('B0_frozen', 'B0_safety', 'B_seq_decoupled', 'A_price', 'A_joint',
        'A_temporal', 'A_full')
REFERENCE = 'B0_safety'
METRICS = ('completed_orders', 'weighted_tardiness_s', 'order_exposure_seconds',
           'shop_wip_order_seconds', 'external_backlog_order_seconds',
           'residual_work_s', 'external_cost')
MIN_MEANINGFUL_DELTA = {
    'completed_orders': 1.0,
    'weighted_tardiness_s': 300.0,
    'order_exposure_seconds': 300.0,
    'residual_work_s': 300.0,
}
_T_CRITICAL_95 = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447,
    7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228, 11: 2.201, 12: 2.179,
    13: 2.160, 14: 2.145, 15: 2.131, 16: 2.120, 17: 2.110, 18: 2.101,
    19: 2.093, 20: 2.086,
}


def _arm_options(arm: str):
    """Return keyword options layered on top of the shared Stage B+ base."""
    if arm == 'B0_frozen':
        return dict(
            v400_coupling='legacy_coupled', enable_v400=False, v400_flags=None,
            enable_core_sched_joint=True, core_sched_config=paired.build_variant_config('V0'),
            enable_r3_runtime=False,
        )
    base = dict(
        v400_coupling='orthogonal', enable_v400=False, v400_flags=None,
        enable_core_sched_joint=True, core_sched_config=paired.build_variant_config('V0'),
        enable_r3_runtime=True,
    )
    if arm == 'B0_safety':
        return base
    if arm == 'B_seq_decoupled':
        return dict(base, supply_dispatch_mode='sequential_decoupled')
    if arm == 'A_price':
        return dict(base, v400_flags=V400Flags(shadow_prices=True, causal_deta=True))
    if arm == 'A_joint':
        return dict(base, core_sched_config=paired.build_variant_config('V5'))
    if arm == 'A_temporal':
        return dict(base, v400_flags=V400Flags(
            coop_lns2_pbs=True, active_wink_tpg=True, corridor_evacuation=True))
    if arm == 'A_full':
        return dict(
            base, core_sched_config=paired.build_variant_config('V5'),
            v400_flags=V400Flags.full_closed_loop(), traffic_planner_mode='T6_sgm_memir',
        )
    raise ValueError(f'unknown Stage B+ arm {arm!r}')


def _rank_record(record):
    feasibility = record['result']['feasibility']
    status_priority = {'PASS': 0, 'UNKNOWN': 1, 'FAIL': 2}
    return (
        status_priority.get(feasibility['status'], 3),
        int(feasibility['total_violations']),
        tuple(record['result']['objective_rank_key']),
    )


def _meaningful_direction(arm_record, ref_record):
    """Return better/worse/tie_within_threshold on the first differing rank term."""
    arm_rank = _rank_record(arm_record)
    ref_rank = _rank_record(ref_record)
    if arm_rank[:2] != ref_rank[:2]:
        return 'better' if arm_rank[:2] < ref_rank[:2] else 'worse'
    arm_obj = arm_record['result']['objective']
    ref_obj = ref_record['result']['objective']
    if arm_obj['completed_orders'] != ref_obj['completed_orders']:
        delta = arm_obj['completed_orders'] - ref_obj['completed_orders']
        threshold = MIN_MEANINGFUL_DELTA['completed_orders']
        if delta >= threshold:
            return 'better'
        if -delta >= threshold:
            return 'worse'
        return 'tie_within_threshold'
    for metric in ('weighted_tardiness_s', 'order_exposure_seconds',
                   'residual_work_s', 'external_cost'):
        delta = arm_obj[metric] - ref_obj[metric]
        if abs(delta) > 1e-9:
            threshold = MIN_MEANINGFUL_DELTA.get(metric, 0.0)
            if -delta >= threshold and threshold > 0:
                return 'better'
            if delta >= threshold and threshold > 0:
                return 'worse'
            return 'tie_within_threshold'
    return 'tie_within_threshold'


def _peak_rss_mib() -> float | None:
    """Zero-overhead OS process peak RSS in MiB (never distorts wall timing)."""
    if sys.platform == 'win32':
        class _ProcessMemoryCounters(ctypes.Structure):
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
        counters = _ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        k32 = ctypes.windll.kernel32
        fn = k32.K32GetProcessMemoryInfo
        fn.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
        fn.restype = ctypes.c_bool
        if fn(ctypes.c_void_p(-1), ctypes.byref(counters), counters.cb):
            return round(counters.PeakWorkingSetSize / (1024 * 1024), 3)
        return None
    import resource
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    divisor = (1024 * 1024) if sys.platform == 'darwin' else 1024
    return round(rss / divisor, 3)


def _latency_summary(samples_ms, *, guard_ms=8.0):
    if not samples_ms:
        return dict(count=0, total_ms=0.0, p50_ms=0.0, p95_ms=0.0, p99_ms=0.0,
                    max_ms=0.0, over_guard_count=0, guard_ms=guard_ms)
    ordered = sorted(float(value) for value in samples_ms)
    n = len(ordered)

    def pct(quantile):
        return ordered[min(n - 1, max(0, math.ceil(n * quantile) - 1))]

    return dict(
        count=n,
        total_ms=round(sum(ordered), 3),
        p50_ms=round(pct(0.50), 4),
        p95_ms=round(pct(0.95), 4),
        p99_ms=round(pct(0.99), 4),
        max_ms=round(ordered[-1], 4),
        over_guard_count=sum(1 for value in ordered if value > guard_ms),
        guard_ms=guard_ms,
    )


def run_case(case):
    recipe, seed, window, followup, arms, deterministic_budget = case
    spec = paired.RECIPES[recipe]
    workload, overrides, tape = paired.exogenous_tape(recipe, seed)
    window = int(window)
    followup = int(followup)
    rows = {}
    for arm in arms:
        started = perf_counter()
        options = _arm_options(arm)
        session = UnifiedSession.from_preset(
            f'stage-bplus-{recipe}-{seed}-{arm}', 'railway03_slp', preset='M2-Ext',
            workload=workload,
            config=RunConfig(seed=seed, fleet_size=spec['fleet'], horizon_s=followup),
            tick_s=window, frame_retention=1, shift_calendar=ShiftCalendar.preset(spec['hours']),
            repair_class_mix=spec['mix'], station_priority_mode='spt',
            bay_capacities_override=spec['bays'], due_allowance_multiplier=spec['due'],
            fleet_model='non_nested_5class', physical_feedback=True,
            reservation_backend='native', causal_rework=True, enable_dynamic_recovery=True,
            enable_pdg_liveness=True,
            deterministic_v400_budget=deterministic_budget,
            **overrides, **options,
        )
        session.run(window)
        session.run(followup)
        wall_clock_s = perf_counter() - started
        peak_rss_mib = _peak_rss_mib()
        snapshot = GlobalObjectiveEvaluator.capture_session(
            session, horizon_s=followup, offer_cutoff_s=window,
        )
        result = GlobalObjectiveEvaluator.evaluate(
            snapshot, expected_revision=session.latest_frame.state_revision,
        )
        config = session.v400_config_projection()
        engine = session._engine
        audit = engine._core_sched_joint.audit() if engine._core_sched_joint is not None else {}
        m4 = audit.get('m4_telemetry', {})
        m4_replans = int(audit.get('replans', 0))
        m4_committed = int(m4.get('candidates_committed', 0))
        v400_metrics = dict(engine.snapshot().get('v400_metrics', {}))
        lns_triggered = int(v400_metrics.get('lns2_pbs_triggered', 0))
        lns_committed = int(v400_metrics.get('lns2_pbs_committed', 0))
        rows[arm] = dict(
            arm=arm,
            recipe=recipe,
            seed=seed,
            arm_options={
                'v400_coupling': config['coupling_mode'],
                'requested_config': config['requested_config'],
                'dependency_expanded_config': config['dependency_expanded_config'],
                'effective_config': config['effective_config'],
                'dependencies': config['dependencies'],
                'supply_dispatch_mode': engine.supply_dispatch_mode,
                'deterministic_v400_budget': deterministic_budget,
                'core_sched_config': asdict(options['core_sched_config']),
            },
            result=result.as_record(),
            wall_clock_s=wall_clock_s,
            peak_rss_mib=peak_rss_mib,
            v400_metrics=v400_metrics,
            compute_telemetry=dict(
                m4_replans=m4_replans,
                m4_candidates_generated=int(m4.get('candidates_generated', 0)),
                m4_candidates_committed=m4_committed,
                m4_useful_replan_ratio=round(m4_committed / m4_replans, 4) if m4_replans else None,
                m4_eval_latency=_latency_summary(m4.get('eval_latencies_ms', []), guard_ms=120.0),
                lns2_pbs_latency=_latency_summary(engine._v400_latencies_ms['lns2_pbs'], guard_ms=8.0),
                lns2_useful_commit_ratio=round(lns_committed / lns_triggered, 4) if lns_triggered else None,
                wink_tpg_latency=_latency_summary(engine._v400_latencies_ms['wink_tpg'], guard_ms=8.0),
                externality_latency=_latency_summary(engine._v400_latencies_ms['externality'], guard_ms=8.0),
            ),
            safety=dict(
                conflicts=int(engine.collisions),
                headway=int(engine.headway_violations),
                exclusive=int(engine.exclusive_violations),
                capability=int(engine.capability_violations),
                station_pins={f'{k[0]}:{k[1]}': v for k, v in sorted(engine._station_pins.items())},
            ),
        )
    return dict(
        recipe=recipe, seed=seed, window_s=window, followup_s=followup,
        exogenous_tape_sha256=paired.digest(tape), paired_tape_equal=True, rows=rows,
    )


def _describe(values):
    clean = [float(value) for value in values]
    n = len(clean)
    mean = statistics.mean(clean) if clean else None
    sd = statistics.stdev(clean) if n >= 2 else None
    return dict(
        n=n, mean=mean, stdev=sd,
        min=min(clean) if clean else None, max=max(clean) if clean else None,
    )


def _paired_stats(deltas):
    n = len(deltas)
    if not n:
        return dict(n=0, mean=None, stdev=None, ci95_low=None, ci95_high=None, cohens_dz=None)
    mean = statistics.mean(deltas)
    sd = statistics.stdev(deltas) if n >= 2 else None
    if sd is not None:
        t_crit = _T_CRITICAL_95.get(n - 1, 2.086)
        half = t_crit * sd / math.sqrt(n)
        cohens_dz = (mean / sd) if sd > 0 else (0.0 if mean == 0 else None)
    else:
        half = None
        cohens_dz = None
    return dict(
        n=n, mean=mean, stdev=sd,
        ci95_low=None if half is None else mean - half,
        ci95_high=None if half is None else mean + half,
        cohens_dz=cohens_dz,
    )


def summarize(pairs, arms):
    summary = []
    paired_deltas = []
    power_estimates = []
    for recipe in sorted({pair['recipe'] for pair in pairs}):
        recipe_pairs = [pair for pair in pairs if pair['recipe'] == recipe]
        for arm in arms:
            for metric in METRICS:
                summary.append(dict(
                    recipe=recipe, arm=arm, metric=metric,
                    **_describe([pair['rows'][arm]['result']['objective'][metric]
                                 for pair in recipe_pairs]),
                ))
            summary.append(dict(
                recipe=recipe, arm=arm, metric='wall_clock_s',
                **_describe([pair['rows'][arm]['wall_clock_s'] for pair in recipe_pairs]),
            ))
            summary.append(dict(
                recipe=recipe, arm=arm, metric='peak_rss_mib',
                **_describe([pair['rows'][arm]['peak_rss_mib'] for pair in recipe_pairs
                             if pair['rows'][arm]['peak_rss_mib'] is not None]),
            ))
            summary.append(dict(
                recipe=recipe, arm=arm, metric='max_job_wait_s',
                **_describe([pair['rows'][arm]['result']['diagnostics']['liveness']['max_job_wait_s']
                             for pair in recipe_pairs]),
            ))
            summary.append(dict(
                recipe=recipe, arm=arm, metric='weighted_tardy_orders',
                **_describe([pair['rows'][arm]['result']['diagnostics']['policy_sensitivity']['weighted_tardy_orders']
                             for pair in recipe_pairs]),
            ))
        reference = REFERENCE if REFERENCE in arms else ('B0_frozen' if 'B0_frozen' in arms else arms[0])
        for arm in arms:
            if arm == reference:
                continue
            wins = ties = losses = 0
            meaningful = {'better': 0, 'worse': 0, 'tie_within_threshold': 0}
            for pair in recipe_pairs:
                arm_rank = _rank_record(pair['rows'][arm])
                ref_rank = _rank_record(pair['rows'][reference])
                if arm_rank < ref_rank:
                    wins += 1
                elif arm_rank == ref_rank:
                    ties += 1
                else:
                    losses += 1
                meaningful[_meaningful_direction(pair['rows'][arm], pair['rows'][reference])] += 1
            wall_deltas = [pair['rows'][arm]['wall_clock_s'] - pair['rows'][reference]['wall_clock_s']
                           for pair in recipe_pairs]
            mean_wall_delta = statistics.mean(wall_deltas) if wall_deltas else 0.0
            for metric in METRICS:
                deltas = [pair['rows'][arm]['result']['objective'][metric]
                          - pair['rows'][reference]['result']['objective'][metric]
                          for pair in recipe_pairs]
                stats = _paired_stats(deltas)
                gain_per_cpu_s = None
                if (metric in ('weighted_tardiness_s', 'order_exposure_seconds', 'residual_work_s')
                        and stats['mean'] is not None and mean_wall_delta > 1e-6):
                    gain_per_cpu_s = round(-stats['mean'] / mean_wall_delta, 4)
                elif metric == 'completed_orders' and stats['mean'] is not None and mean_wall_delta > 1e-6:
                    gain_per_cpu_s = round(stats['mean'] / mean_wall_delta, 4)
                paired_deltas.append(dict(
                    recipe=recipe, arm=arm, reference=reference, metric=metric,
                    **stats,
                    mean_wall_delta_s=round(mean_wall_delta, 4),
                    gain_per_extra_cpu_s=gain_per_cpu_s,
                    lexicographic_wins=wins, lexicographic_ties=ties, lexicographic_losses=losses,
                    meaningful_better=meaningful['better'],
                    meaningful_worse=meaningful['worse'],
                    meaningful_tie_within_threshold=meaningful['tie_within_threshold'],
                ))
                if metric in MIN_MEANINGFUL_DELTA:
                    sd = statistics.stdev(deltas) if len(deltas) >= 2 else None
                    threshold = MIN_MEANINGFUL_DELTA[metric]
                    power_estimates.append(dict(
                        recipe=recipe, arm=arm, metric=metric,
                        paired_sd=sd, target_delta=threshold,
                        approx_pairs_80pct_power=(
                            None if sd is None else math.ceil(7.849 * (sd ** 2) / (threshold ** 2))
                        ),
                        formula='paired t approximation n ~= 7.849 * sd^2 / delta^2 (alpha=.05, power=.80)',
                    ))
    return summary, paired_deltas, power_estimates


def source_hashes():
    names = (
        'tools/benchmark_stage_bplus.py',
        'tools/benchmark_r2_m4_paired.py',
        'amr_sched/unified_runtime/objective_contract.py',
        'amr_sched/unified_runtime/v400_config.py',
        'amr_sched/unified_runtime/session.py',
        'amr_sched/unified_runtime/rf_mars_engine.py',
        'amr_sched/unified_runtime/presets.py',
        'amr_sched/algorithms/v400_control.py',
    )
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in names}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-json', type=Path, required=True)
    parser.add_argument('--arms', default=','.join(ARMS))
    parser.add_argument('--strata', default='R1_19,R5_Cal_20,S3_HeavyReworkSurge')
    parser.add_argument('--seeds', default='11021,11022,11023')
    parser.add_argument('--horizon-s', type=int, default=7200)
    parser.add_argument('--followup-extra-s', type=int, default=10800)
    parser.add_argument('--workers', type=int, default=4, choices=range(1, 10))
    parser.add_argument('--wall-budget-only', action='store_true')
    args = parser.parse_args(argv)
    arms = tuple(arm for arm in args.arms.split(',') if arm)
    if not arms or any(arm not in ARMS for arm in arms):
        parser.error(f'arms must be a subset of {ARMS}')
    aliases = {'R1/19': 'R1_19', 'R5_Cal/20': 'R5_Cal_20'}
    recipes = tuple(aliases.get(value, value) for value in args.strata.split(',') if value)
    seeds = tuple(int(value) for value in args.seeds.split(',') if value)
    if not recipes or any(recipe not in paired.RECIPES for recipe in recipes):
        parser.error(f'unknown strata; expected subset of {tuple(paired.RECIPES)}')
    if not seeds:
        parser.error('at least one seed is required')
    followup = int(args.horizon_s) + int(args.followup_extra_s)
    deterministic_budget = not args.wall_budget_only
    cases = [(recipe, seed, int(args.horizon_s), followup, arms, deterministic_budget)
             for recipe in recipes for seed in seeds]
    hashes = source_hashes()
    with ProcessPoolExecutor(max_workers=max(1, min(args.workers, len(cases)))) as pool:
        pairs = list(pool.map(run_case, cases))
    if hashes != source_hashes():
        raise RuntimeError('Stage B+ pilot sources changed during execution')
    summary, paired_deltas, power_estimates = summarize(pairs, arms)
    report = dict(
        pilot='stage_bplus_orthogonal_pilot',
        status='EXPLORATORY_PILOT_NOT_CONFIRMATORY',
        simulated_benchmark=True,
        evaluation_contract={
            'evaluator': 'amr_sched.unified_runtime.objective_contract.GlobalObjectiveEvaluator',
            'hard_constraints_first': True,
            'three_state_constraints': ['PASS', 'FAIL', 'UNKNOWN'],
            'unknown_is_not_feasible': True,
            'lexicographic_objective': [
                'max completed_orders', 'min weighted_tardiness_s',
                'min order_exposure_seconds', 'min residual_work_s',
                'min external_cost_observed_only',
            ],
            'flow_time_definition': 'end-to-end exogenous release to completion/horizon',
            'shop_wip_definition': 'shop admission to completion/horizon',
            'external_backlog_definition': 'offered orders not admitted by horizon',
            'residual_work_estimator': 'nominal machine-path lower bound, independent of controller',
            'cohort': 'exogenous releases with release_s < offer_cutoff_s',
            'offer_cutoff_s': int(args.horizon_s),
            'evaluation_horizon_s': followup,
            'min_meaningful_delta': MIN_MEANINGFUL_DELTA,
        },
        arm_definitions={
            'B0_frozen': 'historical c2e291b B0: M2-Ext + V0 core config, legacy coupling (no R3/V400)',
            'B0_safety': 'fair orthogonal baseline: M2-Ext + V0 core config + shared safety infra (physical feedback, R3, strict WMS)',
            'B_seq_decoupled': 'fair baseline + sequential production-first supply dispatch (production/AGV first, supply gets residual fleet capacity)',
            'A_price': 'fair baseline + shadow_prices + causal_deta only (pure price/externality coordination)',
            'A_joint': 'fair baseline + V5 CoRe-Sched joint config only (no V400 flags, T0)',
            'A_temporal': 'fair baseline + coop_lns2_pbs + active_wink_tpg + corridor_evacuation only',
            'A_full': 'fair baseline + V5 CoRe-Sched + full V400 flags + explicit T6 (all mechanisms)',
        },
        reference_arm=REFERENCE,
        recipes={recipe: paired.RECIPES[recipe] for recipe in recipes},
        seeds=list(seeds), horizon_s=int(args.horizon_s), followup_s=followup,
        development_seeds=True,
        development_seed_note='Fresh development seeds 11021-11023 independent of diagnostic seed 10023.',
        deterministic_v400_budget=deterministic_budget,
        environment=dict(
            platform=platform.platform(),
            python=sys.version.split()[0],
            processor=platform.processor(),
        ),
        source_sha256=hashes,
        pairs=pairs, summary=summary, paired_deltas=paired_deltas,
        power_estimates=power_estimates,
    )
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
