"""Stage-B exploratory paired pilot for unified global objective evaluation.

Runs three paired arms on identical exogenous development tapes and scores each
arm with the canonical lexicographic GlobalObjectiveEvaluator.  The result is
an exploratory pilot for variance/effect-size estimation, not a confirmatory
or leaderboard claim.
"""
from __future__ import annotations

import argparse
import json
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

ARMS = ('B0_decoupled', 'B1_cost_coordination', 'B2_full_closed_loop')
METRICS = ('completed_orders', 'weighted_tardiness_s', 'wip_order_seconds',
           'residual_work_s', 'external_cost')


def _arm_options(arm: str):
    if arm == 'B0_decoupled':
        return dict(enable_v400=False, v400_flags=None,
                    core_sched_config=paired.build_variant_config('V0'))
    if arm == 'B1_cost_coordination':
        return dict(
            enable_v400=True,
            v400_flags=V400Flags(shadow_prices=True, causal_conwip=True, causal_deta=True,
                                 causal_charge_deferral=True),
            core_sched_config=paired.build_variant_config('V0'),
        )
    if arm == 'B2_full_closed_loop':
        return dict(enable_v400=True, v400_flags=V400Flags.full_closed_loop(),
                    core_sched_config=paired.build_variant_config('V5'))
    raise ValueError(f'unknown pilot arm {arm!r}')


def _rank_record(record):
    feasible = bool(record['result']['feasibility']['feasible'])
    return (0 if feasible else 1, tuple(record['result']['objective_rank_key']))


def run_case(case):
    recipe, seed, window, arms = case
    spec = paired.RECIPES[recipe]
    workload, overrides, tape = paired.exogenous_tape(recipe, seed)
    window = int(window)
    followup = window + 10800
    rows = {}
    for arm in arms:
        started = perf_counter()
        options = _arm_options(arm)
        session = UnifiedSession.from_preset(
            f'stage-b-{recipe}-{seed}-{arm}', 'railway03_slp', preset='M2-Ext',
            workload=workload,
            config=RunConfig(seed=seed, fleet_size=spec['fleet'], horizon_s=followup),
            tick_s=window, frame_retention=1, shift_calendar=ShiftCalendar.preset(spec['hours']),
            repair_class_mix=spec['mix'], station_priority_mode='spt',
            bay_capacities_override=spec['bays'], due_allowance_multiplier=spec['due'],
            fleet_model='non_nested_5class', physical_feedback=True,
            reservation_backend='native', causal_rework=True, enable_dynamic_recovery=True,
            enable_pdg_liveness=True, enable_core_sched_joint=True,
            v400_coupling='legacy_coupled',
            **overrides, **options,
        )
        session.run(window)
        session.run(followup)
        snapshot = GlobalObjectiveEvaluator.capture_session(
            session, horizon_s=followup, offer_cutoff_s=window,
        )
        result = GlobalObjectiveEvaluator.evaluate(
            snapshot, expected_revision=session.latest_frame.state_revision,
        )
        projection = session.v400_projection()
        engine = session._engine
        rows[arm] = dict(
            arm=arm,
            recipe=recipe,
            seed=seed,
            arm_options={
                'enable_v400': bool(options['enable_v400']),
                'v400_flags': options['v400_flags'].as_record() if options['v400_flags'] is not None else None,
                'core_sched_config': asdict(options['core_sched_config']),
            },
            result=result.as_record(),
            v400_metrics=dict(projection.get('v400', {}).get('metrics', {})),
            safety=dict(conflicts=int(engine.collisions), headway=int(engine.headway_violations),
                        exclusive=int(engine.exclusive_violations),
                        capability=int(engine.capability_violations)),
            wall_clock_s=perf_counter() - started,
        )
    return dict(
        recipe=recipe, seed=seed, window_s=window, followup_s=followup,
        exogenous_tape_sha256=paired.digest(tape),
        paired_tape_equal=True, rows=rows,
    )


def _describe(values):
    clean = [float(v) for v in values]
    return dict(
        n=len(clean),
        mean=statistics.mean(clean) if clean else None,
        stdev=statistics.stdev(clean) if len(clean) >= 2 else None,
        min=min(clean) if clean else None,
        max=max(clean) if clean else None,
    )


def summarize(pairs, arms):
    paired_deltas = []
    summary = []
    for recipe in sorted({pair['recipe'] for pair in pairs}):
        recipe_pairs = [pair for pair in pairs if pair['recipe'] == recipe]
        for arm in arms:
            # Per-metric summaries keep the report readable and variance explicit.
            for metric in METRICS:
                summary.append(dict(
                    recipe=recipe, arm=arm, metric=metric,
                    **_describe([pair['rows'][arm]['result']['objective'][metric]
                                 for pair in recipe_pairs]),
                ))
        for arm in arms:
            if arm == 'B0_decoupled':
                continue
            for metric in METRICS:
                deltas = [pair['rows'][arm]['result']['objective'][metric]
                          - pair['rows']['B0_decoupled']['result']['objective'][metric]
                          for pair in recipe_pairs]
                wins = sum(1 for pair in recipe_pairs
                           if _rank_record(pair['rows'][arm]) < _rank_record(pair['rows']['B0_decoupled']))
                ties = sum(1 for pair in recipe_pairs
                           if _rank_record(pair['rows'][arm]) == _rank_record(pair['rows']['B0_decoupled']))
                losses = len(recipe_pairs) - wins - ties
                paired_deltas.append(dict(
                    recipe=recipe, arm=arm, reference='B0_decoupled', metric=metric,
                    **_describe(deltas),
                    lexicographic_wins=wins, lexicographic_ties=ties,
                    lexicographic_losses=losses,
                ))
    return summary, paired_deltas


def source_hashes():
    names = (
        'tools/benchmark_stage_b_pilot.py',
        'tools/benchmark_r2_m4_paired.py',
        'amr_sched/unified_runtime/objective_contract.py',
        'amr_sched/unified_runtime/layer_taxonomy.py',
        'amr_sched/unified_runtime/algorithm_registry.py',
        'amr_sched/unified_runtime/rf_mars_engine.py',
        'amr_sched/algorithms/v400_control.py',
    )
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in names}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-json', type=Path, required=True)
    parser.add_argument('--arms', default=','.join(ARMS))
    parser.add_argument('--strata', default='R1_19')
    parser.add_argument('--seeds', default='10021,10022,10023')
    parser.add_argument('--horizon-s', type=int, default=3600)
    parser.add_argument('--workers', type=int, default=3, choices=range(1, 10))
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
    cases = [(recipe, seed, args.horizon_s, arms) for recipe in recipes for seed in seeds]
    hashes = source_hashes()
    with ProcessPoolExecutor(max_workers=max(1, min(args.workers, len(cases)))) as pool:
        pairs = list(pool.map(run_case, cases))
    if hashes != source_hashes():
        raise RuntimeError('Pilot source changed during execution')
    summary, paired_deltas = summarize(pairs, arms)
    report = dict(
        pilot='stage_b_minimal', status='EXPLORATORY_PILOT_NOT_CONFIRMATORY',
        simulated_benchmark=True,
        evaluation_contract={
            'evaluator': 'amr_sched.unified_runtime.objective_contract.GlobalObjectiveEvaluator',
            'hard_constraints_first': True,
            'lexicographic_objective': ['max completed_orders', 'min weighted_tardiness_s',
                                         'min wip_order_seconds', 'min residual_work_s',
                                         'min external_cost'],
            'cohort': 'exogenous releases with release_s < offer_cutoff_s',
            'offer_cutoff_s': int(args.horizon_s),
            'evaluation_horizon_s': int(args.horizon_s) + 10800,
            'unfinished_censoring': 'unfinished orders counted as offered, tardiness/WIP censored at horizon',
        },
        arm_definitions={
            'B0_decoupled': 'M2-Ext + V0 core config (no joint CVCR/M4 search, no V400 flags)',
            'B1_cost_coordination': 'B0 core config + V400 L1/L3 flags (shadow_prices, causal_conwip, causal_deta, causal_charge_deferral); V400 session wiring also forces T6/corridor evacuation',
            'B2_full_closed_loop': 'M2-Ext + V5 core config + V400 full_closed_loop flags',
        },
        recipes={recipe: paired.RECIPES[recipe] for recipe in recipes},
        seeds=list(seeds), horizon_s=int(args.horizon_s), followup_s=int(args.horizon_s) + 10800,
        development_seeds=True, source_sha256=hashes,
        pairs=pairs, summary=summary, paired_deltas=paired_deltas,
    )
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
