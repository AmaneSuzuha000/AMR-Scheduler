"""Run the paired CoRe-Sched development ablation under strict A0 authority."""

from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, replace
from functools import lru_cache
from itertools import product
from pathlib import Path
from statistics import mean

from amr_sched.algorithms.core_sched_joint import CoReSchedJointConfig
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.map_maturity import HIL_BOUNDARY
from amr_sched.unified_runtime.session import UnifiedSession
from amr_sched.unified_runtime.shift_takt import ShiftCalendar
from experiments.v2110_fixed_layout_cross_topo.run_p2_p3_fleet_sizing_and_ablation import (
    A0, REGIMES, SAFETY, GreedyRegistry, _live, _observations, build_workload, digest, dump, scenario,
)
from experiments.v2120_scientific_breakthroughs.run_wp4_strict_a0_acceptance import (
    FULL_HJ, RAILWAY, STRATA, STRONG, _audit_a0, _placement, production_options,
)
from experiments.v2120_scientific_breakthroughs.scoring_contract import DEADLINE_S, score_production_run

SEEDS = (10021, 10022, 10023)
STAGED = (
    'S1_M1_Governor',
    'S2_M1_M2_Pacer',
    'S3_M1_M2_M3_Kitting',
    'S3b_M1_M3_Kitting',
    'S4_M1_M2_M3_M4_Full',
)
ARMS = (STRONG, FULL_HJ, *STAGED)
CONFIG = CoReSchedJointConfig()
OUTPUT = Path(__file__).with_name('wp2_dev_ablation.json')


@lru_cache(maxsize=None)
def _inputs(regime_id, seed):
    regime = REGIMES['R1' if regime_id == 'R1_Mix' else regime_id]
    if regime_id == 'R1_Mix':
        regime = replace(regime, id=regime_id, class_mix='balanced')
    return regime, build_workload(seed, regime)


def _settings(arm, config):
    options = production_options(arm if arm in {STRONG, FULL_HJ} else STRONG)
    if arm in STAGED:
        flags = {
            'S1_M1_Governor': dict(enable_deadline_pacer=False, enable_kitting_critical_chain=False, enable_joint_cvcr_search=False),
            'S2_M1_M2_Pacer': dict(enable_deadline_pacer=True, enable_kitting_critical_chain=False, enable_joint_cvcr_search=False),
            'S3_M1_M2_M3_Kitting': dict(enable_deadline_pacer=True, enable_kitting_critical_chain=True, enable_joint_cvcr_search=False),
            'S3b_M1_M3_Kitting': dict(enable_deadline_pacer=False, enable_kitting_critical_chain=True, enable_joint_cvcr_search=False),
            'S4_M1_M2_M3_M4_Full': dict(enable_deadline_pacer=True, enable_kitting_critical_chain=True, enable_joint_cvcr_search=True),
        }[arm]
        options.update(enable_core_sched_joint=True, core_sched_config=replace(config, **flags))
    return options


def _run(case):
    regime_id, fleet, seed, arm, config, pilot = case
    if seed not in SEEDS:
        raise ValueError('Only the declared development seeds may run')
    regime, workload = _inputs(regime_id, seed)
    spec = scenario(RAILWAY)
    window = regime.shift_hours * 3600
    followup = window + DEADLINE_S
    session = UnifiedSession.from_preset(
        f'wp2-{regime_id}-{fleet}-{seed}', spec, preset='M2-Ext', workload=workload,
        config=RunConfig(seed=seed, fleet_size=fleet, horizon_s=followup), tick_s=window, frame_retention=1,
        shift_calendar=ShiftCalendar.preset(regime.shift_hours), algorithm_registry=GreedyRegistry(),
        repair_class_mix=regime.class_mix, station_priority_mode='spt', bay_capacities_override=regime.bays,
        due_allowance_multiplier=regime.due_multiplier, fleet_model='non_nested_5class', physical_feedback=True,
        reservation_backend='native', **_settings(arm, config),
    )
    engine = session._engine
    _audit_a0(spec, engine)
    shield = _live(engine, True)
    placement = _placement(engine, fleet)
    frame = session.run(window)
    conserved = frame.state['mes_wms']['summary']['conservation_ok']
    coverage = frame.state['subline_kitting']['completed_wagon_bom_coverage_ratio']
    motion = engine.event_time_accounting()
    joint = engine._core_sched_joint.audit() if engine._core_sched_joint else None
    frame = session.run(followup)
    observed = _observations(engine, shield, ())
    rework = {wid for wid, component in engine._rework_revealed if component == 'wheelset'
              and engine.has_class_rework(wid, component)}
    score = score_production_run(engine.wagons, engine._exogenous_arrivals, engine._wagon_admitted_s, rework,
                                 window_end_s=window, observed_through_s=followup)
    waits = Counter()
    for row in motion['selected_plan_first_conflict_wait_s']:
        waits[row['resource']] += row['seconds']
    delays = [w['admitted_s'] - w['arrival_s'] for w in score['wagon_outcomes'] if w['admitted_s'] is not None]
    result = dict(regime=regime_id, fleet=fleet, seed=seed, arm=arm, **score, **placement, **observed,
                  reservation_wait_share=motion['reservation_wait_share'], waiting_reservation_s=motion['waiting_reservation_s'],
                  peak_busy_agvs=motion['peak_busy_agvs'], peak_traveling_agvs=motion['peak_traveling_agvs'],
                  top_wait_resources=waits.most_common(8), completed_wagon_bom_coverage_ratio=coverage,
                  strict_conservation_ok=conserved and frame.state['mes_wms']['summary']['conservation_ok'],
                  delayed_admissions=sum(d > 0 for d in delays), max_admission_delay_s=max(delays, default=0),
                  demand_sha256=digest([asdict(w) for w in workload.wagons]), joint_at_shift=joint,
                  joint_after_followup=engine._core_sched_joint.audit() if engine._core_sched_joint else None)
    if pilot:
        return result
    result['ceiling'] = _ceiling(regime_id, fleet, seed)
    return result


@lru_cache(maxsize=None)
def _ceiling(regime_id, fleet, seed):
    from amr_sched.unified_runtime.production_ceiling import compute_production_ceiling
    regime, workload = _inputs(regime_id, seed)
    return asdict(compute_production_ceiling(
        scenario(RAILWAY), workload, shift_hours=regime.shift_hours,
        bay_capacities_override=regime.bays, fleet_size=fleet, repair_class_mix=regime.class_mix, seed=seed))


def _summarize(rows):
    metrics = ('completed_wagons', 'within_3h_from_arrival_rate', 'restricted_turnaround_from_arrival_s',
               'reservation_wait_share', 'delayed_admissions')
    return [dict(regime=rid, fleet=n, arm=arm, **{key: mean(r[key] for r in group) for key in metrics})
            for (rid, n), arm in product(STRATA, ARMS)
            if (group := [r for r in rows if (r['regime'], r['fleet'], r['arm']) == (rid, n, arm)])]


def _promotion(summary):
    """Select the highest-performing causal staged variant and record M4 retention explicitly."""
    by_arm = {arm: {(r['regime'], r['fleet']): r for r in summary if r['arm'] == arm} for arm in STAGED}
    outcomes = ('completed_wagons', 'within_3h_from_arrival_rate')
    s3, s4 = by_arm['S3_M1_M2_M3_Kitting'], by_arm['S4_M1_M2_M3_M4_Full']
    s4_deltas = {f'{rid}/{n}': {key: s4[rid, n][key] - row[key] for key in outcomes}
                 for (rid, n), row in s3.items()}
    s4_changes = [v for row in s4_deltas.values() for v in row.values()]
    retain_m4 = min(s4_changes) >= -1e-9 and max(s4_changes) > 1e-9
    ranked = sorted(
        STAGED,
        key=lambda arm: (
            mean(by_arm[arm][s]['completed_wagons'] for s in STRATA),
            mean(by_arm[arm][s]['within_3h_from_arrival_rate'] for s in STRATA),
            -mean(by_arm[arm][s]['restricted_turnaround_from_arrival_s'] for s in STRATA),
        ),
        reverse=True,
    )
    winner = ranked[0]
    if winner == 'S4_M1_M2_M3_M4_Full' and not retain_m4:
        winner = ranked[1]
    return dict(
        arm='G4_CoRe_Joint', variant=winner, retain_m4=retain_m4,
        rule=('Rank staged variants by mean completions, mean 3h arrival compliance, and lower turnaround; '
              'retain M4 only when S4 improves completions or 3h compliance with zero regression vs S3.'),
        ranked_variants=ranked, s4_minus_s3=s4_deltas,
    )


def _print_table(summary):
    print(f"{'Stratum':15} {'Arm':24} {'Done':>6} {'Arr3h':>7} {'Turn m':>7} {'Wait':>7} {'Held':>6}")
    for row in summary:
        print(f"{row['regime'] + '/' + str(row['fleet']):15} {row['arm']:24} {row['completed_wagons']:6.2f} "
              f"{row['within_3h_from_arrival_rate']:7.1%} {row['restricted_turnaround_from_arrival_s'] / 60:7.1f} "
              f"{row['reservation_wait_share']:7.1%} {row['delayed_admissions']:6.2f}")


def main():
    """Execute the full paired sweep or a development-only parameter pilot."""
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, choices=(8,), default=8)
    parser.add_argument('--pilot', action='store_true')
    parser.add_argument('--pilot-arms', nargs='+', choices=ARMS, default=STAGED)
    parser.add_argument('--pilot-fleet-knee', type=int, default=CONFIG.single_trunk_fleet_knee)
    parser.add_argument('--pilot-congested-active', type=int, default=CONFIG.congested_active_limit)
    parser.add_argument('--pilot-wip', type=int, default=CONFIG.congested_wip_limit)
    args = parser.parse_args()
    config = (replace(CONFIG, single_trunk_fleet_knee=args.pilot_fleet_knee, congested_active_limit=args.pilot_congested_active,
                      congested_wip_limit=args.pilot_wip) if args.pilot else CONFIG)
    arms = args.pilot_arms if args.pilot else ARMS
    cases = [(rid, fleet, seed, arm, config, args.pilot) for (rid, fleet), seed, arm in product(STRATA, SEEDS, arms)]
    rows = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for future in as_completed([pool.submit(_run, case) for case in cases]):
            row = future.result()
            rows.append(row)
            print(row['regime'], row['fleet'], row['seed'], row['arm'], row['completed_wagons'],
                  round(row['within_3h_from_arrival_rate'], 3), round(row['reservation_wait_share'], 3),
                  row['delayed_admissions'], flush=True)
    rows.sort(key=lambda row: (STRATA.index((row['regime'], row['fleet'])), row['seed'], ARMS.index(row['arm'])))
    summary = _summarize(rows)
    _print_table(summary)
    if args.pilot:
        return
    safety = {key: sum(row['safety'][key] for row in rows) for key in SAFETY}
    inversions = [dict(regime=r['regime'], fleet=r['fleet'], seed=r['seed'], arm=r['arm']) for r in rows
                  if (r['completed_wagons'] > r['ceiling']['max_completed_wagons_ub'] or
                      r['within_3h_from_arrival_count'] > r['ceiling']['max_within_3h_from_arrival_ub'])]
    promotion = _promotion(summary)
    artifact = dict(run_id='v2130_wp1', scope='WP2-Dev', scenario=RAILWAY, authority=A0, preset='M2-Ext',
                    native_planar_cbf=True, hardware_boundary=HIL_BOUNDARY, actuation_enabled=False,
                    seeds=SEEDS, strata=STRATA, arms=ARMS, workers=args.workers, config=asdict(config),
                    safety_totals=safety, bound_inversions=inversions, promotion=promotion, summary=summary, runs=rows)
    artifact['content_sha256'] = digest(artifact)
    dump(OUTPUT, artifact)
    print(promotion, artifact['content_sha256'])
    if inversions or any(safety.values()) or not all(r['strict_conservation_ok'] and r['event_time_balance_ok'] for r in rows):
        raise SystemExit('The ablation failed its certified bound, safety, or conservation checks')


if __name__ == '__main__':
    main()
