"""Paired development-only M4 replay with identical materialized exogenous tapes.

The recipes distill the archived R1, calibrated R5 and heavy-rework-surge
workloads. Each pair uses the same arrivals, service draws, repair classes,
rework outcomes and timed surge insertions. All results are simulated.
"""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from hashlib import sha256
from math import ceil
from pathlib import Path
from random import Random
from statistics import mean
from time import perf_counter

# Support the documented direct-script invocation from the repository root.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.algorithms.core_sched_joint import CoReSchedJointConfig  # noqa: E402
from amr_sched.rf_mars.kitting_dag import Workload, make_workload  # noqa: E402
from amr_sched.rf_mars.schema import BRANCHES  # noqa: E402
from amr_sched.rf_mars.simulator import RunConfig  # noqa: E402
from amr_sched.unified_runtime.integrated_model import (  # noqa: E402
    PROFILES,
    IntegratedScheduleConfig,
    RepairClass,
    rework,
)
from amr_sched.unified_runtime.session import UnifiedSession  # noqa: E402
from amr_sched.unified_runtime.shift_takt import ShiftCalendar  # noqa: E402

DEV_SEEDS = (10021, 10022, 10023)
RECIPES = {
    'R1_19': dict(count=50, fleet=19, hours=24, span=20, wave=1, mix='standard', due=.91, bays=None),
    'R5_Cal_20': dict(count=36, fleet=20, hours=16, span=12, wave=3, mix='balanced', due=2.30, bays=None),
    'S3_HeavyReworkSurge': dict(count=45, fleet=20, hours=16, span=12, wave=2, mix='heavy_peak', due=2.48,
                               bays={'bogie_core': 1, 'wheelset': 1}),
}


def build_variant_config(variant: str):
    """Build one cumulative Blueprint 1 configuration."""
    if variant not in {'V0', 'V1', 'V2', 'V3', 'V4', 'V5'}:
        raise ValueError('variant must be V0..V5')
    index = int(variant[1:])
    return CoReSchedJointConfig(
        enable_joint_cvcr_search=index > 0,
        enable_online_m4=index > 0,
        enable_branch_dispatch_v2=False,
        m4_eval_mode='legacy' if index <= 1 else 'rcpsp',
        enable_m4_independent_deta_priority=index >= 3,
        enable_m4_binding_queue_priority=index >= 4,
        enable_m4_counterfactual_gate=index >= 5,
    )


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _json_default(value):
    if isinstance(value, (set, frozenset)):
        return sorted(value, key=repr)
    raise TypeError(f'Object of type {type(value).__name__} is not JSON serializable')


def exogenous_tape(recipe, seed):
    """Materialize one development demand tape before either treatment starts."""
    spec = RECIPES[recipe]
    waves = ceil(spec['count'] / spec['wave'])
    period = int(spec['span'] * 3600 / waves)
    base = make_workload(seed, waves=waves, wagons_per_wave=spec['wave'], wave_period_s=period, release_jitter_s=30)
    wagons = base.wagons[:spec['count']]
    overrides, shocks = {}, []
    if recipe == 'S3_HeavyReworkSurge':
        rng = Random(f'v260/shock/S3_HeavyReworkSurge/{seed}')
        times = [6 * 3600 + rng.randrange(0, 7200) for _ in range(8)]
        templates = rng.sample(wagons, len(times))
        added = tuple(replace(w, id=spec['count'] + i, release_s=t)
                      for i, (w, t) in enumerate(zip(templates, sorted(times))))
        wagons = (*wagons, *added)
        overrides['wagon_class_overrides'] = dict.fromkeys((w.id for w in added), RepairClass.HEAVY)
        overrides['forced_wheelset_rework'] = tuple(w.id for w in added if rng.random() < .9)
        shocks.append(dict(kind='heavy_rework_arrivals', start_s=21600, end_s=28800,
                           wagon_ids=[w.id for w in added]))
    config = IntegratedScheduleConfig(repair_class_mix=spec['mix'])
    classes = {w.id: overrides.get('wagon_class_overrides', {}).get(w.id, config.repair_class(seed, w.id))
               for w in wagons}
    outcomes = {f'{w.id}:{c}': (rework(classes[w.id], seed, w.id, c)
                              or (c == 'wheelset' and w.id in overrides.get('forced_wheelset_rework', ())))
                for w in wagons for c in BRANCHES}
    tape = dict(recipe=recipe, seed=seed, wagons=[asdict(w) for w in wagons],
                repair_classes={str(k): v.value for k, v in classes.items()}, rework=outcomes, timed_shocks=shocks)
    return Workload(tuple(wagons)), overrides, tape


def percentile(values, quantile):
    if not values:
        return 0.
    ordered = sorted(values)
    return ordered[max(0, ceil(len(ordered) * quantile) - 1)]


def run_pair(case):
    recipe, seed, variants, horizon_override = case
    spec = RECIPES[recipe]
    workload, overrides, tape = exogenous_tape(recipe, seed)
    window = min(spec['hours'] * 3600, horizon_override) if horizon_override else spec['hours'] * 3600
    followup = window + 10800
    rows = {}
    for variant in variants:
        enabled = variant != 'V0'
        started = perf_counter()
        session = UnifiedSession.from_preset(
            f'r2-p02-{recipe}-{seed}-{int(enabled)}', 'railway03_slp', preset='M2-Ext',
            workload=workload, config=RunConfig(seed=seed, fleet_size=spec['fleet'], horizon_s=followup),
            tick_s=window, frame_retention=1, shift_calendar=ShiftCalendar.preset(spec['hours']),
            repair_class_mix=spec['mix'], station_priority_mode='spt', bay_capacities_override=spec['bays'],
            due_allowance_multiplier=spec['due'], fleet_model='non_nested_5class', physical_feedback=True,
            reservation_backend='native', causal_rework=True, enable_dynamic_recovery=True, enable_pdg_liveness=True,
            enable_core_sched_joint=True,
            core_sched_config=build_variant_config(variant),
            **overrides,
        )
        engine = session._engine
        assert all(engine._repair_classes[int(wid)].value == value for wid, value in tape['repair_classes'].items())
        assert all(engine._rework.get((int(key.split(':')[0]), key.split(':')[1]), False) == value
                   for key, value in tape['rework'].items())
        session.run(window)
        in_shift = sum(w.completed_s is not None and w.completed_s <= window for w in engine.wagons.values())
        session.run(followup)
        cohort = [w for wid, w in engine.wagons.items() if engine._exogenous_arrivals[wid] < window]
        completed = [w for w in cohort if w.completed_s is not None and w.completed_s <= followup]
        compliant = sum(w.completed_s - engine._exogenous_arrivals[w.spec.id] <= 10800 for w in completed)
        tardiness = sum(PROFILES[engine._repair_classes[w.spec.id]].tardiness_weight
                        * max(0., (w.completed_s if w.completed_s is not None else followup) - engine._wagon_due(w))
                        for w in cohort)
        controller = engine._core_sched_joint
        counts = getattr(engine, '_joint_proposal_counts', {})
        telemetry = controller.audit().get('m4_telemetry', {}) if controller is not None else {}
        latencies = list(getattr(engine, '_m4_eval_latencies_ms', ())) or controller.proposal_latencies_ms
        rows[variant] = dict(
            completions=len(completed), completed_wagons=len(completed), in_shift_completed_wagons=in_shift, offered_wagons=len(cohort),
            compliance_3h_share=compliant / len(cohort), compliance_3h_count=compliant,
            weighted_tardiness=tardiness, makespan=max((w.completed_s for w in completed), default=0.),
            mean_turnaround_s=(mean(w.completed_s - engine._exogenous_arrivals[w.spec.id] for w in completed)
                               if completed else 0.),
            total_wait_s=sum(max(0., w.completed_s - engine._exogenous_arrivals[w.spec.id]) for w in completed),
            unfinished_wagons=len(cohort) - len(completed),
            accepted_proposals=counts.get('accepted_proposals', 0),
            N_G=telemetry.get('N_G', 0), N_V=telemetry.get('N_V', 0),
            N_C=telemetry.get('N_C', 0), N_D=telemetry.get('N_D', 0), N_gov=telemetry.get('N_gov', 0),
            rejected_stale_epoch=counts.get('rejected_stale_epoch', 0),
            rejected_frontier_drift=counts.get('rejected_frontier_drift', 0),
            rejected_budget_exhausted=counts.get('rejected_budget_exhausted', 0),
            proposal_latency_p50_ms=percentile(latencies, .50), proposal_latency_p95_ms=percentile(latencies, .95),
            decision_latency_p50_ms=percentile(latencies, .50), decision_latency_p95_ms=percentile(latencies, .95),
            decision_latency_p99_ms=percentile(latencies, .99),
            wall_clock_s=perf_counter() - started, joint_audit=controller.audit(),
        )
    pair = dict(recipe=recipe, seed=seed, exogenous_tape_sha256=digest(tape), paired_tape_equal=True,
                timed_shocks=tape['timed_shocks'], variants=list(variants), **rows)
    pair['delta_V5_minus_V0'] = {k: rows['V5'][k] - rows['V0'][k] for k in
                                 ('completed_wagons', 'compliance_3h_share', 'weighted_tardiness', 'makespan')} if {'V0','V5'} <= set(rows) else {}
    return pair


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--out-json', type=Path)
    parser.add_argument('--variants', default='V0,V1,V2,V3,V4,V5')
    parser.add_argument('--strata', default=','.join(RECIPES))
    parser.add_argument('--seeds', default=','.join(map(str, DEV_SEEDS)))
    parser.add_argument('--horizon-s', type=int)
    parser.add_argument('--workers', type=int, default=3, choices=range(1, 10))
    args = parser.parse_args()
    variants = tuple(args.variants.split(','))
    if any(v not in {'V0','V1','V2','V3','V4','V5'} for v in variants):
        parser.error('variants must be V0..V5')
    aliases = {'R1/19': 'R1_19', 'R5_Cal/20': 'R5_Cal_20'}
    selected_recipes = tuple(aliases.get(value, value) for value in args.strata.split(','))
    seeds = tuple(int(v) for v in args.seeds.split(','))
    cases = [(recipe, seed, variants, args.horizon_s) for recipe in selected_recipes for seed in seeds]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        pairs = list(pool.map(run_pair, cases))
    metrics = ('completions', 'compliance_3h_share', 'mean_turnaround_s', 'total_wait_s')
    def bootstrap(values):
        if len(values) < 2:
            return None
        rng = Random(0xB1A1)
        samples = []
        for _ in range(2000):
            sample = [values[rng.randrange(len(values))] for _ in values]
            samples.append(mean(sample))
        samples.sort()
        return [samples[25], samples[1975]]
    paired = []
    for recipe in selected_recipes:
        recipe_pairs = [p for p in pairs if p['recipe'] == recipe]
        for arm_index, arm in enumerate(variants):
            reference = 'V0' if 'V0' in variants else variants[0]
            for metric in metrics:
                deltas = [p[arm][metric] - p[reference][metric] for p in recipe_pairs]
                adjacent = variants[arm_index - 1] if arm_index else None
                adjacent_deltas = ([p[arm][metric] - p[adjacent][metric] for p in recipe_pairs]
                                   if adjacent else [])
                paired.append(dict(recipe=recipe, arm=arm, metric=metric,
                                   mean_delta=mean(deltas) if deltas else 0.,
                                   median_delta=sorted(deltas)[len(deltas)//2] if deltas else 0.,
                                   win=sum(d > 0 for d in deltas), tie=sum(d == 0 for d in deltas),
                                   loss=sum(d < 0 for d in deltas),
                                   bootstrap_95_ci=bootstrap(deltas),
                                   adjacent=adjacent,
                                   adjacent_mean_delta=mean(adjacent_deltas) if adjacent_deltas else 0.,
                                   adjacent_median_delta=(sorted(adjacent_deltas)[len(adjacent_deltas)//2]
                                                          if adjacent_deltas else 0.),
                                   adjacent_bootstrap_95_ci=bootstrap(adjacent_deltas),
                                   zero_demonstrated_benefit=bool(deltas) and all(d == 0 for d in deltas)))
    summary = [dict(recipe=recipe, arm=arm, **{m: mean(p[arm][m] for p in pairs if p['recipe'] == recipe)
                                            for m in metrics})
               for recipe in selected_recipes for arm in variants]
    report = dict(run_id='r2_p02', simulated_benchmark=True, development_seeds=list(seeds),
                  recipes={key: RECIPES[key] for key in selected_recipes}, pairs=pairs, summary=summary, paired_deltas=paired,
                  scoring=dict(compliance_denominator='all exogenous arrivals before the shift end',
                               followup_s=10800, weighted_tardiness='all offered wagons, unfinished censored at followup',
                               makespan='latest completed wagon absolute finish through followup',
                               summary_latency='arithmetic mean of per-run nearest-rank quantiles',
                               proposal_latency_scope='bounded M4 reviews including no-improvement attempts'),
                  plant='M2-Ext UnifiedSession, native reservations, physical feedback, default product dispatch',
                  m4_pair_difference='enable_joint_cvcr_search and enable_online_m4',
                  elapsed_claim='Simulation results describe this development recipe and runtime configuration')
    destination = args.out_json or args.out
    if destination:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(report, indent=2, allow_nan=False,
                                             default=_json_default) + '\n', encoding='utf-8')
    else:
        print(json.dumps(report, indent=2, allow_nan=False, default=_json_default))


if __name__ == '__main__':
    main()

