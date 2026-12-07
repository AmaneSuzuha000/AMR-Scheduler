"""Paired online traffic ladder, using the frozen calibrated studies and common G3."""
from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean
from time import perf_counter

from amr_sched.unified_runtime.spatiotemporal_planner import MODES, T0, T1A, T1B, T1, T3, T4A, T4B, T4, T4_BATCHED
from experiments.v260_integrated_prod_logistics.regimes import CALIBRATED_REGIME_SPECS, build_workload, make_session
from experiments.v260_integrated_prod_logistics.runtime_study import digest, dump
from .saturated_traffic_benchmark import CHURN, CYCLIC, DECISIONS, SEEDS, TREE, metrics, run_saturated

HERE = Path(__file__).parent
REGIMES = {r.id: r for r in CALIBRATED_REGIME_SPECS}
POLICY = 'HJ_CoOpt_Full'  # Frozen v2.6.0 policy constructor.


def production(seed, regime_id, mode, *, configure=None, legacy_t0=False):
    regime = REGIMES[regime_id]
    workload = build_workload(seed, regime)
    timing = {} if legacy_t0 else {'preserve_legacy_t0_timing': False}
    session = make_session(seed, regime, POLICY, workload=workload, traffic_audit=True, traffic_planner_mode=mode,
                           **timing)
    e = session._engine
    if configure:
        configure(e)
    frame = session.run(regime.shift_hours * 3600)
    kpi, row = e.research_kpis(), metrics(e)
    rf = frame.state['rf_mars']
    row['collisions'] = max(row['collisions'], rf['safety']['conflicting_occupancy'])
    row['infeasible_blocks'] += rf['traffic_audit']['clearance_audit']['stalled_route_count']
    finished = sum(w.completed_s is not None for w in e.wagons.values())
    mes = frame.state['mes_wms']['summary']
    bom = frame.state['subline_kitting']['completed_wagon_bom_coverage_ratio']
    return dict(seed=seed, regime=regime_id, mode=mode, fleet=regime.agvs, horizon_s=e.now,
                demand_sha256=digest([(w.id, w.release_s, w.disassembly_s, w.service_s, w.assembly_s,
                                       e._repair_classes[w.id].value) for w in workload.wagons]),
                wagon_completions=finished, wagons_per_day=finished * 86400 / e.now,
                actual_shift_completions=finished, strict_conservation_ok=mes['conservation_ok'],
                completed_wagon_bom_coverage=bom,
                deadhead_per_completed_wagon_s=row['deadhead_s'] / finished if finished else None,
                **{k: kpi[k] for k in ('within_3h_from_disassembly_ratio', 'within_3h_from_arrival_ratio',
                                        'restricted_turnaround_from_arrival_s', 'mean_turnaround_from_disassembly_s')}, **row), e


ENDPOINTS = ('jobs_per_hour', 'wagon_completions', 'within_3h_from_disassembly_ratio', 'within_3h_from_arrival_ratio',
             'restricted_turnaround_from_arrival_s', 'transport_latency_mean_s', 'transport_latency_p95_s',
             'peak_traveling', 'mean_traveling', 'peak_busy', 'mean_busy', 'reservation_wait_s', 'reservation_wait_share',
             'deadhead_per_completed_transport_s', 'deadhead_per_completed_wagon_s', 'eligible_job_max_wait_s',
             'planner_p50_ms', 'planner_p99_ms', 'opposing_corridor_wait_shift_s', *CHURN, *DECISIONS)
SAFETY = ('collisions', 'deadlocks', 'headway_violations', 'infeasible_blocks', 'g3_verifier_rejections', 'stale_epoch_rejections')
T0_PARITY_FIELDS = ('wagon_completions', 'completed_transports', 'within_3h_from_disassembly_ratio',
                    'within_3h_from_arrival_ratio', 'restricted_turnaround_from_arrival_s',
                    'mean_turnaround_from_disassembly_s', 'reservation_wait_s', 'transport_latency_mean_s',
                    'transport_latency_p95_s', 'deadhead_s', 'event_time', 'verified_commits',
                    'chained_dispatches', 'demand_sha256', 'strict_conservation_ok')


CELLS = [('saturated', n) for n in (40, 70, 100)] + [('cyclic', 100)] + [('production', r) for r in REGIMES]


def worker(case):
    kind, key, seed, mode = case
    started = perf_counter()
    try:
        result = (production(seed, key, mode, legacy_t0=kind == 'legacy_t0')[0]
                  if kind in ('production', 'legacy_t0') else
                  run_saturated(seed, key, mode, scenario=CYCLIC if kind == 'cyclic' else TREE))
    except Exception as exc:
        raise RuntimeError(f'failed traffic case {case}') from exc
    return dict(kind=kind, cell=key, wall_s=perf_counter() - started, **result)


def summarize(rows):
    aggregate, contrasts = [], []
    for kind, cell in dict.fromkeys((r['kind'], r['cell']) for r in rows):
        group = [r for r in rows if r['kind'] == kind and r['cell'] == cell]
        points = {(r['seed'], r['mode']): r for r in group}
        for mode in MODES:
            arm = [r for r in group if r['mode'] == mode]
            if not arm:
                continue
            means = {k: mean(vals) for k in ENDPOINTS if (vals := [r[k] for r in arm if r.get(k) is not None])}
            aggregate.append(dict(kind=kind, cell=cell, mode=mode, n=len(arm),
                                  eligibility=arm[0].get('eligibility', 'eligible'), **means))
        for name, coefficients in (
                ('T1 path main', {T1A: .5, T1: .5, T1B: -.5, T0: -.5}),
                ('T1 berth main', {T1B: .5, T1: .5, T1A: -.5, T0: -.5}),
                ('T1 interaction', {T1: 1, T1A: -1, T1B: -1, T0: 1}),
                ('T4 routing main', {T4A: .5, T4: .5, T4B: -.5, T3: -.5}),
                ('T4 dispatch main', {T4B: .5, T4: .5, T4A: -.5, T3: -.5}),
                ('T4 interaction', {T4: 1, T4A: -1, T4B: -1, T3: 1}),
                ('Direction batching vs T4', {T4_BATCHED: 1, T4: -1})):
            ds = {}
            for k in ENDPOINTS:
                values = [sum(coef * points[seed, a][k] for a, coef in coefficients.items()) for seed in SEEDS
                          if all(points.get((seed, a), {}).get(k) is not None for a in coefficients)]
                if values:
                    ds[k] = dict(mean=mean(values), per_seed=values)
            if ds:
                contrasts.append(dict(kind=kind, cell=cell, contrast=name, metrics=ds))
    return aggregate, contrasts


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument('--workers', type=int, default=16, choices=range(1, 17))
    p.add_argument('--kind', choices=('production', 'saturated', 'cyclic', 'legacy_t0'))
    p.add_argument('--output', type=Path, default=HERE / 'p2_p3_traffic_ladder.json')
    p.add_argument('--checkpoint-dir', type=Path)
    p.add_argument('--before-ladder', type=Path)
    args = p.parse_args()
    cells = ([('legacy_t0', r) for r in REGIMES] if args.kind == 'legacy_t0'
             else [c for c in CELLS if args.kind in (None, c[0])])
    modes = (T0,) if args.kind == 'legacy_t0' else MODES
    cases = [(kind, key, seed, mode) for (kind, key), mode, seed in product(cells, modes, SEEDS)]
    rows = []
    from concurrent.futures import as_completed
    if args.checkpoint_dir:
        args.checkpoint_dir.mkdir(parents=True, exist_ok=True)
    def path(c):
        return args.checkpoint_dir / ('_'.join(map(str, c)) + '.json')
    remaining = []
    for case in cases:
        if args.checkpoint_dir and path(case).exists():
            rows.append(json.loads(path(case).read_text(encoding='utf8')))
        else:
            remaining.append(case)
    # One measured run per fresh child, so retained simulation callbacks and
    # the Rust kernel's thread-local scratch cannot affect later cases.
    for start in range(0, len(remaining), args.workers):
        batch = remaining[start:start + args.workers]
        with ProcessPoolExecutor(max_workers=len(batch)) as pool:
            future_cases = {pool.submit(worker, case): case for case in batch}
            for future in as_completed(future_cases):
                case = future_cases[future]
                result = future.result()
                rows.append(result)
                if args.checkpoint_dir:
                    dump(path(case), result)
                print(f'{len(rows)}/{len(cases)} {case} {result["wall_s"]:.2f} s', flush=True)
    order = {case: n for n, case in enumerate(cases)}
    rows.sort(key=lambda r: order[r['kind'], r['cell'], r['seed'], r['mode']])
    aggregate, contrasts = summarize(rows)
    failures = [dict(kind=r['kind'], cell=r['cell'], seed=r['seed'], mode=r['mode']) for r in rows if
                any(r[k] for k in SAFETY) or not (r['strict_conservation_ok'] and r['event_time_balance_ok'])]
    before = None
    if args.before_ladder:
        raw = args.before_ladder.read_bytes()
        old = json.loads(raw)
        before = dict(run_id=old['run_id'], sha256=sha256(raw).hexdigest(),
                      railway03_cell_means=[r for r in old['cell_means'] if r['kind'] == 'saturated'],
                      production_t0=[{k: r[k] for k in ('regime', 'seed', *T0_PARITY_FIELDS)} for r in old['runs']
                                     if r['kind'] == 'production' and r['mode'] == T0])
    dump(args.output, dict(historical_ladder=before, run_id='v280_mission_a_fix', protocol='legacy_t0_timing' if args.kind == 'legacy_t0' else 'dev_fixed_g3', workers=args.workers,
                           horizons=dict(saturated_s=7200), seeds=SEEDS, modes=modes, runs=rows,
                           cell_means=aggregate, factorial_contrasts=contrasts, safety_failures=failures))
    if failures:
        raise SystemExit(f'{len(failures)} acceptance failures; evidence retained')


if __name__ == '__main__':
    main()
