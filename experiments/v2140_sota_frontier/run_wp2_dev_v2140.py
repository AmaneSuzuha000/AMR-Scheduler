"""Run the paired CoRe-Sched v2 development ablation on the strict A0 plant."""

from argparse import ArgumentParser
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, replace
from functools import lru_cache
from itertools import product
from pathlib import Path
from statistics import mean

from amr_sched.algorithms.deta import RouteRequest
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.integrated_model import BOGIE_BLOCKS
from amr_sched.unified_runtime.map_maturity import HIL_BOUNDARY
from amr_sched.unified_runtime.production_ceiling import compute_production_ceiling_v2
from amr_sched.unified_runtime.session import UnifiedSession
from amr_sched.unified_runtime.shift_takt import ShiftCalendar
from experiments.v2110_fixed_layout_cross_topo.run_p2_p3_fleet_sizing_and_ablation import (
    A0, SAFETY, _live, _observations, digest, dump, scenario,
)
from experiments.v2120_scientific_breakthroughs.run_wp4_strict_a0_acceptance import RAILWAY, STRONG, _audit_a0
from experiments.v2120_scientific_breakthroughs.scoring_contract import DEADLINE_S, score_production_run
from experiments.v2130_core_sched_ie.run_wp2_dev_ablation import CONFIG, SEEDS, STAGED, _inputs, _settings
from experiments.v260_integrated_prod_logistics.regimes import GreedyFifoAdmission, GreedyRegistry

STRATA = (('R1', 12), ('R1', 14), ('R1', 19), ('R1', 24), ('R1_Mix', 19), ('R3_Cal', 20), ('R5_Cal', 20))
M1 = 'G4_M1_v213'
STATION = 'enable_slack_station_v2'
BRANCH = 'enable_branch_dispatch_v2'
SCARCITY = 'enable_residual_scarcity_v2'
TRUNK = 'enable_two_tier_trunk_v2'
VARIANTS = {
    'V1_M1_M3a': (STATION,),
    'V2_M1_M3b': (BRANCH,),
    'V3_M1_M3a_M3b': (STATION, BRANCH),
    'V4_M1_M3a_M3b_M3c': (STATION, BRANCH, SCARCITY),
    'V5_Full_TwoTier': (STATION, BRANCH, SCARCITY, TRUNK),
}
ARMS = (STRONG, M1, *VARIANTS)
OUTPUT = Path(__file__).with_name('wp2_dev_ablation_v2140.json')
QUEUES = ('bogie', 'wheelset', 'coupler', 'brake_valve')
METRICS = ('completed_wagons', 'within_3h_from_arrival_rate', 'restricted_turnaround_from_arrival_s')


class PriorityAdmission(GreedyFifoAdmission):
    """Apply the causal job ranks with the same greedy carrier choice as G2 and G4."""

    def propose(self, now_s, jobs, carriers, costs, *, blocked_jobs=(), job_priority=None, **kwargs):
        if job_priority is None:
            return super().propose(now_s, jobs, carriers, costs, blocked_jobs=blocked_jobs, **kwargs)
        free = {agent.id for agent in carriers}
        blocked = set(blocked_jobs)
        pairs = []
        for job in sorted(jobs, key=lambda job: job_priority[job.id]):
            if job.released_s > now_s or job.id in blocked:
                continue
            best = min(((costs[aid, job.id], aid) for aid in free if (aid, job.id) in costs), default=None)
            if best is not None:
                pairs.append(RouteRequest(job.id, best[1]))
                free.remove(best[1])
        return pairs


class PriorityRegistry(GreedyRegistry):
    def resolve_session(self, **kwargs):
        providers = list(super().resolve_session(**kwargs))
        row = providers[2]
        providers[2] = replace(row, implementation=PriorityAdmission(),
                               provenance=replace(row.provenance, provider_id=PriorityAdmission.__name__))
        return tuple(providers)


def settings(arm):
    if arm == STRONG:
        return _settings(STRONG, CONFIG)
    flags = VARIANTS[arm] if arm != M1 else ()
    return _settings(STAGED[0], replace(CONFIG, **dict.fromkeys(flags, True)))


def _queue_waits(session):
    """Mean per-wagon wait accrued before started operations at shift end."""
    engine = session._engine
    entered = {}
    waits = {component: defaultdict(float) for component in QUEUES}
    for job in engine.jobs:
        if job.delivered_s is not None and job.wagon is not None and job.phase == 'outbound':
            stage = 'bogie_disassemble' if job.component == 'bogie' else job.component
            entered[job.wagon, stage] = job.delivered_s
    for at, event, *data in engine.event_log:
        if event == 'process_end':
            wid, stage, _ = data
            if stage == 'bogie_disassemble':
                entered[wid, 'bogie_core'] = at
            elif stage == 'bogie_core':
                entered[wid, 'bogie_reassemble'] = at
    for job in engine.jobs:
        if job.phase == 'nested_return' and job.delivered_s is not None:
            key = job.wagon, 'bogie_reassemble'
            if key in entered:
                entered[key] = max(entered[key], job.delivered_s)
            else:
                entered[key] = job.delivered_s
    for wid, stage, _, start, _ in engine.process_intervals:
        if stage in BOGIE_BLOCKS or stage in {'coupler', 'brake_valve'}:
            pool = 'bogie' if stage in BOGIE_BLOCKS else stage
            waits[pool][wid] += start - entered[wid, stage]
    for workpiece, lineage in session._coupled_lineage.items():
        if 'whole_line_admitted_s' in lineage:
            waits['wheelset'][workpiece] = lineage['whole_line_admitted_s'] - lineage['outbound_delivered_s']
    return {f'{component}_mean_q_wait_s': mean(waits[component].values()) if waits[component] else 0.
            for component in QUEUES}


@lru_cache(maxsize=None)
def _ceiling(regime_id, fleet, seed):
    regime, workload = _inputs(regime_id, seed)
    return compute_production_ceiling_v2(scenario(RAILWAY), workload, shift_hours=regime.shift_hours,
                                         bay_capacities_override=regime.bays, fleet_size=fleet,
                                         repair_class_mix=regime.class_mix, seed=seed)


def _run(case):
    regime_id, fleet, seed, arm = case
    if seed not in SEEDS:
        raise ValueError('Only the declared development seeds may run')
    regime, workload = _inputs(regime_id, seed)
    ceiling = _ceiling(regime_id, fleet, seed)
    spec = scenario(RAILWAY)
    window = regime.shift_hours * 3600
    followup = window + DEADLINE_S
    registry = PriorityRegistry() if BRANCH in VARIANTS.get(arm, ()) else GreedyRegistry()
    session = UnifiedSession.from_preset(
        f'wp2-v2140-{regime_id}-{fleet}-{seed}', spec, preset='M2-Ext', workload=workload,
        config=RunConfig(seed=seed, fleet_size=fleet, horizon_s=followup), tick_s=window, frame_retention=1,
        shift_calendar=ShiftCalendar.preset(regime.shift_hours), algorithm_registry=registry,
        repair_class_mix=regime.class_mix, station_priority_mode='spt', bay_capacities_override=regime.bays,
        due_allowance_multiplier=regime.due_multiplier, fleet_model='non_nested_5class', physical_feedback=True,
        reservation_backend='native', **settings(arm),
    )
    engine = session._engine
    _audit_a0(spec, engine)
    shield = _live(engine, True)
    controller = engine._core_sched_joint
    frame = session.run(window)
    shift_conserved = frame.state['mes_wms']['summary']['conservation_ok']
    motion = engine.event_time_accounting()
    waits = _queue_waits(session)
    shift_audit = controller.audit() if controller else None
    frame = session.run(followup)
    observations = _observations(engine, shield, ())
    rework = {wid for wid, flags in ceiling.realized_rework.items() if 'wheelset' in flags}
    score = score_production_run(engine.wagons, engine._exogenous_arrivals, engine._wagon_admitted_s, rework,
                                 window_end_s=window, observed_through_s=followup)
    arrivals = {w['wagon_id']: w['arrival_s'] for w in score['wagon_outcomes']}
    if arrivals != ceiling.exogenous_arrivals:
        raise ValueError('The certified cohort differs from the live simulation cohort')
    for wid, flags in ceiling.realized_rework.items():
        if set(flags) != {c for c in ('bogie', 'wheelset') if engine._rework.get((wid, c), False)}:
            raise ValueError('The certified recipe differs from the live simulation recipe')
    too_early = [w['wagon_id'] for w in score['wagon_outcomes'] if w['completed_s'] is not None
                 and w['completed_s'] + 1e-7 < ceiling.min_finish_s[w['wagon_id']]]
    inverted = (score['completed_wagons'] > ceiling.max_completed_wagons_ub
                or score['within_3h_from_arrival_count'] > ceiling.max_within_3h_from_arrival_ub or bool(too_early))
    bounds = asdict(ceiling)
    for key in ('exogenous_arrivals', 'min_finish_s', 'critical_path_min_duration_s', 'mandatory_operation_work_s',
                'realized_rework'):
        del bounds[key]
    bounds['longest_min_turnaround_s'] = max(ceiling.critical_path_min_duration_s.values(), default=0.)
    eligible = score['eligible_wagons']
    headroom = 100 * (ceiling.max_within_3h_from_arrival_ub - score['within_3h_from_arrival_count']) / eligible if eligible else 0.
    return dict(regime=regime_id, fleet=fleet, seed=seed, arm=arm, **score, **waits,
                reservation_wait_share=motion['reservation_wait_share'], ceiling_v2=bounds, headroom_3h_pp=headroom,
                ceiling_v2_inversion=inverted, min_finish_inversions=too_early, safety=observations['safety'],
                cbf_evaluations=observations['cbf_evaluations'], event_time_balance_ok=observations['event_time_balance_ok'],
                strict_conservation_ok=shift_conserved and frame.state['mes_wms']['summary']['conservation_ok'],
                joint_audit=dict(at_shift=shift_audit, after_followup=controller.audit() if controller else None))


def _paired_runs(stratum, seed):
    rows = []
    for arm in ARMS:
        row = _run((*stratum, seed, arm))
        rows.append(row)
        print(*stratum, seed, arm, row['completed_wagons'], row['within_3h_from_arrival_count'], flush=True)
    return rows


def _summarize(rows):
    metrics = (*METRICS, 'eligible_wagons', 'reservation_wait_share', 'headroom_3h_pp',
               *(f'{component}_mean_q_wait_s' for component in QUEUES))
    summary = []
    for (regime, fleet), arm in product(STRATA, ARMS):
        group = [r for r in rows if (r['regime'], r['fleet'], r['arm']) == (regime, fleet, arm)]
        summary.append(dict(regime=regime, fleet=fleet, arm=arm,
                            **{metric: mean(row[metric] for row in group) for metric in metrics},
                            **{key: mean(row['ceiling_v2'][key] for row in group) for key in (
                                'max_completed_wagons_ub', 'max_within_3h_from_arrival_ub', 'individually_feasible_3h_count')}))
    return summary


def _promotion(rows, summary):
    means = {arm: {metric: mean(s[metric] for s in summary if s['arm'] == arm) for metric in METRICS} for arm in ARMS}
    valid = [arm for arm in VARIANTS if all(not any(r['safety'].values()) and not r['ceiling_v2_inversion']
                                           and r['strict_conservation_ok'] and r['event_time_balance_ok']
                                           for r in rows if r['arm'] == arm)]
    ranked = sorted(valid, key=lambda arm: (-means[arm][METRICS[0]], -means[arm][METRICS[1]],
                                             means[arm][METRICS[2]], ARMS.index(arm)))
    return dict(arm='G5_CoRe_v2', variant=ranked[0] if ranked else None, ranked_variants=ranked, means=means,
                rule='Rank by higher mean completions, higher mean 3h compliance, then lower mean restricted turnaround. '
                     'Declared arm order breaks exact ties. Every promoted run must pass safety, bounds, and conservation.')


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, choices=(8,), default=8)
    args = parser.parse_args()
    rows = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for future in as_completed([pool.submit(_paired_runs, stratum, seed) for stratum, seed in product(STRATA, SEEDS)]):
            rows.extend(future.result())
    rows.sort(key=lambda r: (STRATA.index((r['regime'], r['fleet'])), r['seed'], ARMS.index(r['arm'])))
    summary = _summarize(rows)
    safety = {key: sum(r['safety'][key] for r in rows) for key in SAFETY}
    inversions = [{key: r[key] for key in ('regime', 'fleet', 'seed', 'arm', 'min_finish_inversions')}
                  for r in rows if r['ceiling_v2_inversion']]
    failures = sum(not (r['strict_conservation_ok'] and r['event_time_balance_ok']) for r in rows)
    promotion = _promotion(rows, summary)
    artifact = dict(run_id='v2140_wp1_dev_r2', scope='WP2-Dev', scenario=RAILWAY, authority=A0, preset='M2-Ext',
                    traffic_planner='T6_sgm_memir', native_planar_cbf=True, hardware_boundary=HIL_BOUNDARY,
                    actuation_enabled=False, seeds=SEEDS, strata=STRATA, arms=ARMS, workers=args.workers,
                    config=asdict(settings(M1)['core_sched_config']), variant_flags=VARIANTS, safety_totals=safety,
                    ceiling_v2_inversions=inversions, conservation_failures=failures, promotion=promotion,
                    summary=summary, runs=rows)
    artifact['content_sha256'] = digest(artifact)
    dump(OUTPUT, artifact)
    print(f"{len(rows)} runs, {sum(safety.values())} safety violations, {len(inversions)} ceiling inversions, "
          f"{failures} conservation failures. Promotion {promotion['variant']}. SHA-256 {artifact['content_sha256']}")
    if inversions or any(safety.values()) or failures or promotion['variant'] is None:
        raise SystemExit('The ablation failed its bound, safety, conservation, or promotion check')


if __name__ == '__main__':
    main()
