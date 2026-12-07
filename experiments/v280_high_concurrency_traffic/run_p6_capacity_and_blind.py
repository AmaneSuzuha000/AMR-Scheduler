"""Capacity and fleet sizing, then frozen paired 20-seed dual-track confirmation."""
from argparse import ArgumentParser
from dataclasses import asdict
from hashlib import sha256
from itertools import product
import json
from math import sqrt
from pathlib import Path
from shutil import rmtree
from statistics import mean, stdev

import numpy as np
from scipy.stats import t

from amr_sched.unified_runtime.spatiotemporal_planner import T0, T1, T2, T3, T4, T5
from experiments.v260_integrated_prod_logistics.run_p6_dynamic_shocks import SHOCK_REGIMES
from experiments.v260_integrated_prod_logistics.run_p7_blind_confirmation import adjust_holm, signed_rank
from .mission_b_runtime import (ACTIVATION, DYNAMIC, HERE, METRICS, REGIMES, RUN_ID, STEADY, cell_means, digest,
                                dump, paired_hashes, production, run_cases, safe, saturated, source_hashes)
from .saturated_traffic_benchmark import CYCLIC, TREE

SPEC_NAME = 'p6_v280_frozen_protocol.spec'
BLIND_NAME = 'p6_v280_blind_confirmation.json'
CAPACITY_NAME = 'p6_capacity_resizing.json'
SEEDS = tuple(range(10301, 10321))
DEVELOPMENT_SEEDS = tuple(range(10001, 10006))
BASELINE = 'HJ_CoOpt_v260'
SHOCK_ARMS = (BASELINE, 'T3_EACPSIPP', 'T4_MesoEACPSIPP', 'T5_ClosedLoop')
NATURAL_ARMS = (BASELINE, 'T4_MesoEACPSIPP', 'T5_NoPreempt', 'T5_ClosedLoop')
SATURATED_ARMS = (T0, T1, T2, T3, T4)
PLACEMENTS = ('clustered_legacy', 'distributed_balanced')
RAIL = ('completion_ratio', 'wagon_completions', 'jobs_per_hour', 'within_3h_from_disassembly_ratio',
        'within_3h_from_arrival_ratio', 'restricted_turnaround_from_arrival_s', 'deadhead_per_completed_wagon_s',
        'reservation_wait_share', 'mean_traveling', 'peak_traveling', 'eligible_job_max_wait_s')
SAT = ('jobs_per_hour', 'deadhead_per_completed_transport_s', 'reservation_wait_share', 'mean_traveling',
       'peak_traveling', 'eligible_job_max_wait_s')
LOWER = ('restricted_turnaround_from_arrival_s', 'deadhead_per_completed_wagon_s', 'deadhead_per_completed_transport_s',
         'reservation_wait_share', 'eligible_job_max_wait_s')
SUPERIORITY = ('wagon_completions', 'jobs_per_hour', 'within_3h_from_disassembly_ratio', 'within_3h_from_arrival_ratio',
               'restricted_turnaround_from_arrival_s')
MAJOR = ('completion_ratio', *SUPERIORITY, 'deadhead_per_completed_wagon_s', 'deadhead_per_completed_transport_s')
ALPHA, MARGIN, BOOTSTRAPS, RNG_SEED = .05, -.03, 10000, 280060


def blind_cases(smoke=False):
    rows = [dict(suite='A_steady', cell=regime, arm=arm, seed=seed)
            for regime, arm, seed in product(REGIMES, STEADY, SEEDS)]
    rows += [dict(suite='A_shocks', cell=shock, arm=arm, seed=seed)
             for shock, arm, seed in product(SHOCK_REGIMES, SHOCK_ARMS, SEEDS[:5])]
    rows += [dict(suite='A_natural', cell=cell, arm=arm, seed=seed)
             for cell, arm, seed in product(DYNAMIC, NATURAL_ARMS, SEEDS[:5])]
    rows += [dict(suite='B_saturated', cell=scenario, scenario=scenario, arm=arm, seed=seed)
             for scenario, arm, seed in product((TREE, CYCLIC), SATURATED_ARMS, SEEDS)]
    if smoke:
        rows = [dict(row, seed=10021, horizon_s={'A_natural': 4500, 'A_shocks': 21660}.get(row['suite'], 1800))
                for row in rows if row['seed'] == SEEDS[0] and row['cell'] in ('R1', 'S3_HeavyReworkSurge', *DYNAMIC, TREE, CYCLIC)
                and row['arm'] in (BASELINE, 'T5_ClosedLoop', T0, T4)]
    return rows


def capacity_cases(selected, smoke=False):
    ie = [dict(suite='capacity', cell=f'ie_{berths}_{placement}_{fleet}', regime='R1', arm=arm, seed=seed,
               settings=dict(parking_berth_count=berths, home_berth_placement=placement),
               regime_changes=dict(wagons=50, agvs=fleet, wave_size=5, due_multiplier=1., release_span_hours=19.2))
          for berths, placement, fleet, arm, seed in product((36, 43), PLACEMENTS, (70, 100),
                                                            (T0, T4, 'T5_closed_loop'), DEVELOPMENT_SEEDS)]
    grid = [dict(suite='capacity', cell=f'grid_{w}_{hours}_{fleet}', regime='R1', arm=arm, seed=seed,
                 regime_changes=dict(wagons=w, shift_hours=hours, agvs=fleet, wave_size=1,
                                     due_multiplier=1., release_span_hours=.8 * hours))
            for w, hours, fleet, arm, seed in product((50, 60, 80, 100), (8, 16, 24), (40, 60, 80, 100),
                                                      (T0, selected), DEVELOPMENT_SEEDS[:3])]
    if smoke:
        rows = [r for r in (ie[0], ie[5], grid[0], grid[3])]
        return [dict(r, horizon_s=1800) for r in rows]
    return [*ie, *grid]


def protocol():
    cases = blind_cases()
    split = {suite: sum(c['suite'] == suite for c in cases)
             for suite in ('A_steady', 'A_shocks', 'A_natural', 'B_saturated')}
    return dict(run_id=RUN_ID, schema='amr.v280.blind.v1', source_sha256=source_hashes(),
                normalized_source_hash='SHA-256 with CRLF normalized to LF', case_plan_sha256=digest(cases),
                assigned_runs=split, steady_arms=STEADY, shock_arms=list(SHOCK_ARMS), dynamic_arms=list(NATURAL_ARMS),
                saturated_arms=list(SATURATED_ARMS), seeds=list(SEEDS), shock_and_natural_seeds=list(SEEDS[:5]),
                regimes=[asdict(regime) for regime in REGIMES.values()], dynamic_regimes=list(DYNAMIC),
                shocks=SHOCK_REGIMES, s3_common_followup_s=7200, saturated_fleet=100, saturated_horizon_s=7200,
                paired_by='seed within an exactly matched demand/cohort/shock trace', scoring='intention_to_treat_all_assigned_runs',
                endpoints=dict(railway=list(RAIL), saturated=list(SAT)), lower_is_better=list(LOWER),
                undefined_endpoint='Keep assigned runs and record undefined paired endpoints. An undefined major endpoint blocks promotion.',
                clock_definitions=dict(disassembly='Completed within 10800 seconds of actual disassembly start / all started',
                                       arrival='Completed within 10800 seconds of offered arrival / all offered',
                                       restricted_turnaround='Mean (min(completion, horizon) - arrival); uncompleted use horizon'),
                inference=dict(alpha=ALPHA, wilcoxon='Exact sign enumeration with zeros dropped and ties assigned midranks',
                    holm='One family across both tracks, all paired comparisons and the directional completion NI tests',
                    t_ci='Two-sided paired 95% Student t interval', bootstrap_draws=BOOTSTRAPS,
                    bootstrap_rng_seed=RNG_SEED, bootstrap_ci='Paired percentile 95% bootstrap interval',
                    confidence_gate='Adjusted p <= .05 and both paired intervals strictly on the required side'),
                i5=dict(safety='Every assigned run of the arm and its baseline must pass collision, liveness, headway, footprint, G3, conservation and BOM gates.',
                        completion_noninferiority_margin=MARGIN, required_steady_regimes=5,
                        harm_endpoints=list(MAJOR), superiority_endpoints=list(SUPERIORITY),
                        standalone_status='Track B reports separate topology scorecards. The five-regime production gate determines I5.',
                        default_decision='HOLD / INCONCLUSIVE'), workers=16)


def freeze(path):
    payload = protocol()
    sealed = dict(payload, frozen_protocol_sha256=digest(payload))
    if path.exists():
        if b'\r' in path.read_bytes() or json.loads(path.read_bytes()) != sealed:
            raise ValueError('Frozen blind protocol differs from the live protocol or its LF encoding')
    else:
        dump(path, sealed)
    return sealed


def worker(case):
    if 10301 <= case['seed'] <= 10320:
        if not case.get('protocol_sha256'):
            raise RuntimeError('Blind seed requires frozen protocol custody')
    result = saturated(case) if case['suite'] == 'B_saturated' else production(case)
    result['suite'] = case['suite']
    if case.get('protocol_sha256'):
        result['frozen_protocol_sha256'] = case['protocol_sha256']
    result['case_sha256'] = digest({k: v for k, v in case.items() if k != 'protocol_sha256'})
    if case['suite'] == 'capacity':
        result['design'] = dict(case['regime_changes'], **case.get('settings', {}))
    return result


def wilcoxon_pairs(rows):
    groups = {}
    for r in rows:
        groups.setdefault((r['suite'], r['cell']), {})[r['seed'], r['arm']] = r
    ps, results = {}, []
    rng = np.random.default_rng(RNG_SEED)
    draws = {n: rng.integers(0, n, size=(BOOTSTRAPS, n)) for n in (1, 5, 20)}
    for (suite, cell), group in groups.items():
        baseline = T0 if suite == 'B_saturated' else BASELINE
        arms, seeds = sorted({a for _, a in group}), sorted({s for s, _ in group})
        comparators = [(a, baseline) for a in arms if a != baseline]
        if suite == 'A_natural' and {'T5_ClosedLoop', 'T5_NoPreempt'} <= set(arms):
            comparators.append(('T5_ClosedLoop', 'T5_NoPreempt'))
        for (arm, control), key in product(comparators, SAT if suite == 'B_saturated' else RAIL):
            r = dict(suite=suite, cell=cell, arm=arm, comparator=control, endpoint=key, n_pairs=len(seeds),
                     paired_deltas=None, raw_p=None, p_holm=None, t_ci95=None, bootstrap_ci95=None,
                     superior=False, harm=False, noninferior=False, ni_p_holm=None)
            i = len(results)
            results.append(r)
            left, right = [[group[seed, side][key] for seed in seeds] for side in (arm, control)]
            if any(x is None for x in (*left, *right)):
                continue
            deltas = np.round(np.subtract(left, right), 10)
            center = float(deltas.mean())
            n = len(seeds)
            hw = float(t.ppf(.975, n-1)) * stdev(deltas.tolist()) / sqrt(n) if n > 1 else 0.
            boot = np.quantile(deltas[draws[n]].mean(axis=1), (.025, .975)).tolist()
            raw = signed_rank(deltas, 'two-sided')
            ps[i, 'difference'] = raw
            r.update(paired_deltas=deltas.tolist(), mean_delta=center, arm_mean=mean(left), comparator_mean=mean(right),
                     raw_p=raw, t_ci95=[center-hw, center+hw], bootstrap_ci95=boot)
            if key == 'completion_ratio' and suite == 'A_steady':
                ps[i, 'ni'] = signed_rank(np.round(deltas - MARGIN, 10), 'greater')
    adjusted = adjust_holm(ps)
    for i, row in enumerate(results):
        if row['raw_p'] is None:
            continue
        orient = -1 if row['endpoint'] in LOWER else 1
        low, high = zip(*(sorted(orient * v for v in row[key]) for key in ('t_ci95', 'bootstrap_ci95')))
        p = adjusted[i, 'difference']
        row.update(p_holm=p, superior=bool(p <= ALPHA and min(low) > 0), harm=bool(p <= ALPHA and max(high) < 0))
        if (i, 'ni') in adjusted:
            p = adjusted[i, 'ni']
            row.update(ni_p_holm=p, noninferior=bool(p <= ALPHA and min(low) > MARGIN))
    return results


def blind_summary(rows, spec, smoke=False):
    comparisons = wilcoxon_pairs(rows)
    promotion = {}
    for arm in STEADY.keys() - {BASELINE}:
        arm_rows = [r for r in rows if r['arm'] in (arm, BASELINE, STEADY[arm], T0)]
        diffs = [r for r in comparisons if (r['arm'], r['comparator']) == (arm, BASELINE)]
        ni = [r['cell'] for r in diffs if r['noninferior']]
        harm = [f'{r["cell"]}/{r["endpoint"]}' for r in diffs if r['endpoint'] in MAJOR and r['harm']]
        superior = [f'{r["cell"]}/{r["endpoint"]}' for r in diffs if r['endpoint'] in SUPERIORITY and r['superior']]
        missing = [f'{r["cell"]}/{r["endpoint"]}' for r in diffs if r['endpoint'] in MAJOR and r['raw_p'] is None]
        safety = bool(arm_rows and any(r['arm'] == arm for r in arm_rows) and all(map(safe, arm_rows)))
        qualify = not smoke and safety and len(ni) == 5 and not harm and not missing and bool(superior)
        promotion[arm] = dict(decision='I5_ELIGIBLE' if qualify else 'HOLD / INCONCLUSIVE', safety=safety,
                              completion_noninferior_regimes=ni, adjusted_harm=harm, adjusted_superiority=superior,
                              undefined_major_endpoints=missing)
    saturated_cards = {scenario: dict(assigned_runs=sum(r['cell'] == scenario for r in rows),
                                       safe_runs=sum(r['cell'] == scenario and safe(r) for r in rows),
                                       decisions={mode: dict(
                                           adjusted_superiority=[r['endpoint'] for r in comparisons if r['cell'] == scenario
                                                                 and r['arm'] == mode and r['superior']],
                                           adjusted_harm=[r['endpoint'] for r in comparisons if r['cell'] == scenario
                                                          and r['arm'] == mode and r['harm']]) for mode in SATURATED_ARMS[1:]})
                       for scenario in (TREE, CYCLIC)}
    activation = {cell: {arm: {key: sum(row[key] for row in rows if row['cell'] == cell and row['arm'] == arm)
                               for key in ACTIVATION} for arm in NATURAL_ARMS} for cell in DYNAMIC}
    scores = dict(suite_A_railway=dict(promotion=promotion, natural_activation=activation), suite_B_saturated=saturated_cards)
    return dict(run_id=RUN_ID, workers=16, smoke=smoke, runs=rows, cell_means=cell_means(rows, (*METRICS, 'completion_ratio')),
                frozen_protocol_sha256=spec['frozen_protocol_sha256'], case_plan_sha256=spec['case_plan_sha256'],
                paired_hashes=paired_hashes(rows), comparisons=comparisons, scorecards=scores,
                scoring=spec['scoring'], safety_failures=[(r['cell'], r['seed'], r['arm']) for r in rows if not safe(r)])


def capacity_summary(rows, selected):
    means = cell_means(rows, (*METRICS, 'completion_ratio'))
    grid, reversal = {}, []
    for row in means:
        cell, arm = row['cell'], row['arm']
        block = [r for r in rows if (r['cell'], r['arm']) == (cell, arm)]
        design = block[0]['design']
        if cell.startswith('grid_'):
            group = grid.setdefault(f"{design['wagons']}/{design['shift_hours']}h/{arm}", [])
            group.append(dict(**row, fleet=design['agvs'], all_shift=all(r['completion_ratio'] == 1. for r in block),
                              all_dual_clock=all(r['completion_ratio'] == r['within_3h_from_arrival_ratio']
                                                 == r['within_3h_from_disassembly_ratio'] == 1. for r in block),
                              all_safe=all(map(safe, block))))
        else:
            reversal.append(dict(**row, design=design))
    grid = {key: dict(candidates=group, minimum_tested_for_shift=min((r['fleet'] for r in group if r['all_shift']
                       and r['all_safe']), default=None), minimum_tested_for_dual_clock=min((r['fleet'] for r in group
                       if r['all_dual_clock'] and r['all_safe']), default=None)) for key, group in grid.items()}
    return dict(run_id=RUN_ID, workers=16, runs=rows, cell_means=means, selected_fixed_g3=selected,
                paired_hashes=paired_hashes(rows), fleet_reversal=reversal, load_window_grid=grid,
                safety_failures=[(r['cell'], r['seed'], r['arm']) for r in rows if not safe(r)])


def choose_treatment(out_dir):
    p5 = json.loads((out_dir / 'p5_closed_loop_and_crclns.json').read_bytes())
    paired = [r for r in p5['runs'] if r['arm'] in (T4, T5)]
    chosen = max((T4, T5), key=lambda mode: (all(safe(r) for r in paired if r['arm'] == mode),
                  sum(r['wagon_completions'] for r in paired if r['arm'] == mode),
                  -sum(r['restricted_turnaround_from_arrival_s'] for r in paired if r['arm'] == mode), mode == T4))
    return chosen


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument('--stage', choices=('all', 'capacity', 'blind', 'freeze'), default='all')
    p.add_argument('--smoke', action='store_true')
    p.add_argument('--out-dir', type=Path, default=HERE)
    args = p.parse_args()
    spec = freeze(args.out_dir / SPEC_NAME)
    if args.stage == 'freeze':
        print(spec['frozen_protocol_sha256'], flush=True)
        return
    selected = T4 if args.smoke or args.stage == 'blind' else choose_treatment(args.out_dir)
    capacity = capacity_cases(selected, args.smoke) if args.stage in ('capacity', 'all') else []
    assigned = blind_cases(args.smoke) if args.stage in ('blind', 'all') else []
    custody = spec['frozen_protocol_sha256']
    cases = capacity + [dict(case, protocol_sha256=custody) for case in assigned]
    checkpoint = args.out_dir / ('.p6_smoke_checkpoints' if args.smoke else '.p6_checkpoints')
    rows = run_cases(worker, cases, checkpoint, custody)
    if capacity:
        dump(args.out_dir / CAPACITY_NAME, capacity_summary(rows[:len(capacity)], selected))
    if assigned:
        if spec != freeze(args.out_dir / SPEC_NAME):
            raise ValueError('Protocol changed during the study')
        data = blind_summary(rows[len(capacity):], spec, args.smoke)
        dump(args.out_dir / BLIND_NAME, data)
        print(f'P6 {len(data["runs"])} confirmation runs, {len(data["safety_failures"])} failed gates', flush=True)
    rmtree(checkpoint)


if __name__ == '__main__':
    main()
