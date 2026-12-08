"""Run WP4 production and native concurrency acceptance under strict A0."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, replace
from functools import lru_cache
from itertools import product
from math import sqrt
from pathlib import Path
from statistics import mean, stdev
from time import perf_counter

import numpy as np
from scipy.stats import t

from amr_sched.algorithms.hj_coopt import HJCoOptConfig
from amr_sched.rf_mars.schema import STAGES
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.authority import AuthorityGuard, ThreeLayerFingerprint
from amr_sched.unified_runtime.fixed_layout_capacity import CHAIN, UNIFORM, FixedLayoutCapacityAnalyzer
from amr_sched.unified_runtime.map_maturity import HIL_BOUNDARY, authored_parking_slots, certify_map_maturity
from amr_sched.unified_runtime.scenario_loader import ScenarioSpec
from amr_sched.unified_runtime.session import UnifiedSession
from amr_sched.unified_runtime.shift_takt import ShiftCalendar
from experiments.v2110_fixed_layout_cross_topo.run_p2_p3_fleet_sizing_and_ablation import (
    A0, REGIMES, SAFETY, GreedyRegistry, _live, _observations, arm_options, build_workload,
    digest, dump, fleet_cap, non_nested_rf_fleet, scenario,
)
from . import scoring_contract as scoring
from .run_wp2_kitting_balance_ablation import S2A, _inputs, options as wp2_options
from .run_wp3_topology_selector_dev import B0, B4_FAIR, WP3Probe, declared_demand
from .wp4_statistics import holm, paired_signed_rank

HERE = Path(__file__).resolve().parent
PRODUCTION_FILE = 'p_a0_r1_19agv_and_system_blind.json'
CONCURRENCY_FILE = 'p_a0_native_100agv_concurrency.json'
RUN_ID = 'v2120_wp4a'
PRODUCTION_SEEDS = tuple(range(12101, 12121))
SYSTEM_SEEDS = PRODUCTION_SEEDS[:10]
NATIVE_SEEDS = tuple(range(12201, 12206))
GROUPS = CLASSIC, STRONG, FULL_HJ, FAIR = ('G1_Classic', 'G2_StrongB0', 'G3_FullHJ_SGM', 'G3b_B4_Fair')
STRATA = (('R1', 19), ('R1', 20), ('R1', 24), ('R1_Mix', 19), ('R1_Mix', 20), ('R3_Cal', 20), ('R5_Cal', 20))
RAILWAY = 'railway03_slp'
NATIVE_CAPS = {'Workshop-F': 116, 'MAP01_v2': 130, 'Workshop-E': 109}
SYNTHETIC = 'SOFTWARE_SCALE_PROBE_SYNTHETIC_HIGH_CAP'
METRICS = ('completed_wagons', 'within_3h_from_arrival_rate', 'restricted_turnaround_from_arrival_s')
HARDWARE = dict(hardware_boundary=HIL_BOUNDARY, actuation_enabled=False)


def production_options(group):
    options = arm_options(A0, B0)
    if group == CLASSIC:
        options.update(dispatch_chaining=False, traffic_planner_mode='T0_contiguous')
    elif group == FULL_HJ:
        options['hj_coopt'] = HJCoOptConfig(enable_release_pacing=True, enable_adaptive_admission=True,
                                         enable_coupled_station_priority=True, enable_chain_agv_dispatch=False,
                                         enable_traffic_production_feedback=True, enable_regime_gated_feedback=True,
                                         enable_pdg_recovery=True)
    elif group == FAIR:
        options = wp2_options(S2A)
    elif group != STRONG:
        raise ValueError(f'Unknown production group {group}')
    return options


def production_cases():
    for (regime, n), seed, arm in product(STRATA, SYSTEM_SEEDS, GROUPS):
        yield regime, n, seed, arm
    for seed in PRODUCTION_SEEDS[len(SYSTEM_SEEDS):]:
        yield 'R1', 19, seed, STRONG


@lru_cache(maxsize=None)
def _fingerprint(spec_id):
    return ThreeLayerFingerprint.from_scenario(scenario(spec_id))


def _audit_a0(spec, engine):
    if engine.authority_scope != A0 or engine._traffic_organization or not engine._fixed_layout_contract:
        raise ValueError('Runtime departed from strict A0')
    if spec != engine._fixed_layout_spec:
        original = ThreeLayerFingerprint.from_scenario(spec) if spec.scenario_id == SYNTHETIC else _fingerprint(spec.scenario_id)
        AuthorityGuard.verify(A0, original, ThreeLayerFingerprint.from_scenario(engine._fixed_layout_spec))
    parking = engine._parking_audit
    if not parking['adequate_authored_only'] or parking['overflow_vehicles'] or parking['overflow_berths']:
        raise ValueError('Runtime used parking outside the authored capacity')


def _placement(engine, n):
    counts = Counter(a.vehicle.name for a in engine.agents)
    if counts != Counter(v.name for v in non_nested_rf_fleet(n)):
        raise ValueError(f'Unexpected heterogeneous fleet {counts}')
    assigned = Counter(a.home for a in engine.agents)
    units = Counter()
    for agent in engine.agents:
        units[agent.home] += agent.vehicle.footprint
    occupancy = {}
    for home in engine.topology.staging:
        cap = engine.topology.nodes[home].capacity
        occupancy[home] = dict(occupied_slots=assigned[home], capacity_slots=cap.slots,
                               occupied_units=units[home], capacity_units=cap.units)
        if assigned[home] > cap.slots or units[home] > cap.units:
            raise ValueError(f'Berth capacity exceeded at {home}')
    return dict(fleet_class_counts=dict(counts), parking_berth_occupancy=occupancy)


def run_production(job):
    rid, n, seed, group = job
    regime = REGIMES['R1' if rid == 'R1_Mix' else rid]
    if rid == 'R1_Mix':
        regime = replace(regime, id=rid, class_mix='balanced')
    spec = scenario(RAILWAY)
    window = regime.shift_hours * 3600
    followup = window + scoring.DEADLINE_S
    workload = build_workload(seed, regime)
    session = UnifiedSession.from_preset(
        f'wp4-{rid}-{n}-{seed}', spec, preset='M2-Ext', workload=workload,
        config=RunConfig(seed=seed, fleet_size=n, horizon_s=followup), tick_s=window, frame_retention=1,
        shift_calendar=ShiftCalendar.preset(regime.shift_hours), algorithm_registry=GreedyRegistry(),
        repair_class_mix=regime.class_mix, station_priority_mode='spt', bay_capacities_override=regime.bays,
        due_allowance_multiplier=regime.due_multiplier, fleet_model='non_nested_5class', physical_feedback=True,
        **production_options(group),
    )
    engine = session._engine
    _audit_a0(spec, engine)
    shield = _live(engine, True)
    placement = _placement(engine, n)
    repair_classes = {w.id: engine.integrated_config.repair_class(seed, w.id).value for w in workload.wagons}
    paired_input = _inputs(engine, {'seed': seed}, [(asdict(w), repair_classes[w.id]) for w in workload.wagons])
    frame = session.run(window)
    coverage = frame.state['subline_kitting']['completed_wagon_bom_coverage_ratio']
    conserved = frame.state['mes_wms']['summary']['conservation_ok']
    motion = engine.event_time_accounting()
    frame = session.run(followup)
    row = _observations(engine, shield, ())
    rework = {w.id for w in workload.wagons if engine._rework.get((w.id, 'wheelset'), False)}
    score = scoring.score_production_run(engine.wagons, engine._exogenous_arrivals, engine._wagon_admitted_s,
                                         rework, window_end_s=window, observed_through_s=followup)
    return dict(case=dict(regime=rid, fleet=n, seed=seed, arm=group, scenario_id=RAILWAY, authority=A0,
                          preset='M2-Ext', horizon_s=window, physical_feedback=True),
                **score, **placement, demand_sha256=paired_input, repair_class_counts=dict(Counter(repair_classes.values())),
                repair_class_mix=regime.class_mix, repair_class_probabilities=engine.integrated_config.probabilities,
                completed_wagon_bom_coverage_ratio=coverage, strict_conservation_ok=(
                    conserved and frame.state['mes_wms']['summary']['conservation_ok']),
                reservation_wait_share=motion['reservation_wait_share'],
                waiting_reservation_agv_s=motion['waiting_reservation_s'],
                native_planar_cbf=True, bounds=None, **row)


def synthetic_grid():
    """A connected four-by-three grid with six dock and 22 ten-slot parking spurs."""
    nodes, edges = [], []

    def node(nid, x, y, kind='junction', slots=1):
        nodes.append(dict(id=nid, x=x, y=y, kind=kind, capacity=dict(slots=slots, units=3 * slots)))
        return nid

    def link(a, b):
        edges.append(dict(id=f'{a}-{b}', source=a, target=b, resource=f'lane:{a}:{b}', two_way=True,
                          speed_mps=1.0, width_m=4.0, capacity=1, max_vehicle_units=3))

    mesh = [[node(f'j{y}{x}', 24 + 24*x, 24 + 24*y) for x in range(4)] for y in range(3)]
    for y, line in enumerate(mesh):
        for x, junction in enumerate(line):
            if x:
                link(line[x - 1], junction)
            if y:
                link(mesh[y - 1][x], junction)
    for i in range(22):
        y, x = divmod(i % 12, 4)
        link(mesh[y][x], node(f'p{i:02}', 24 + 24*x + (-6 if i < 12 else 6), 24 + 24*y + 6, 'staging', 10))
    stations = []
    for i, stage in enumerate(STAGES):
        y, x = divmod(2*i, 4)
        dock = node(f'd{i}', 24 + 24*x + 6, 24 + 24*y - 6, 'dock')
        stations.append(dict(id=stage, bay_ids=(dock,)))
        link(mesh[y][x], dock)
    return ScenarioSpec(scenario_id=SYNTHETIC, asset_origin='SYNTHETIC', bounds_m=(120, 96),
                        nodes=tuple(nodes), edges=tuple(edges), stations=tuple(stations))


class TimedProbe(WP3Probe):
    """Record guarded assignment planning latency for the software scale probe."""

    def __init__(self, spec, case, demands):
        self.planner_latency_ms = []
        super().__init__(spec, case, demands)

    def _plan_assignment(self, agent, job):
        started = perf_counter()
        try:
            return super()._plan_assignment(agent, job)
        finally:
            self.planner_latency_ms.append(1000 * (perf_counter() - started))


def run_concurrency(job):
    sid, n, seed, arm, horizon = job
    synthetic = sid == SYNTHETIC
    spec = synthetic_grid() if synthetic else scenario(sid)
    cap = fleet_cap(spec)
    if cap != (220 if synthetic else NATIVE_CAPS[sid]) or cap < n:
        raise ValueError(f'Unexpected verified fleet cap for {sid}: {cap}')
    case = dict(scenario_id=sid, fleet=n, seed=seed, arm=arm, authority=A0, a1_mode=None, dispatch_arm=arm,
                horizon_s=horizon, physical_feedback=False, shock='steady', cell='saturated')
    started = perf_counter()
    engine = (TimedProbe if synthetic else WP3Probe)(spec, case, declared_demand(spec, n))
    _audit_a0(spec, engine)
    placement = _placement(engine, n)
    input_hash = _inputs(engine, case, engine.offers * engine.offer_depth)
    engine._settle()
    engine._advance_to(horizon)
    wall = perf_counter() - started
    row = _observations(engine, None, ())
    motion = engine.event_time_accounting()
    groups = {job: engine.od_groups[od] for job, od in engine.od_by_job.items()}
    score = scoring.score_saturated_run(engine.jobs, groups, {i: int(d.weight) for i, d in enumerate(engine.demand)},
                                         engine.event_log, engine.now, reservation_wait_s=row['reservation_wait_s'],
                                         deadhead_s=row['deadhead_s'])
    report = FixedLayoutCapacityAnalyzer().analyze(
        spec, runtime=engine, authority_level=A0, demand_profile=UNIFORM, od_demands=engine.demand,
        chaining_mode=CHAIN, finite_horizon_s=engine.now, online_throughput=score['l2_kit_jph'])
    bounds = dict(u1=report.u1_structural_cut_jph, u2=report.u2_strengthened_math_ub_jph,
                  u_tight=report.decomposition.u_tight_jph, l2_kit=score['l2_kit_jph'], l2_closed=score['l2_closed_jph'])
    if not report.feasible or bound_inverted(bounds):
        raise ValueError(f'Capacity failure for {case}: {bounds}')
    legal = cap >= n and row['parking_audit']['overflow_berths'] == row['parking_audit']['overflow_vehicles'] == 0
    scale = n == 100 and len(engine.agents) == n and len(placement['fleet_class_counts']) == 5 and engine.now == horizon
    clean = not any(row['safety'].values()) and row['event_time_balance_ok']
    mean_traveling = (motion['moving_loaded_s'] + motion['moving_deadhead_s']) / engine.now
    tier3 = (scale and legal and horizon == 3600 and score['total_unique_deliveries'] > 0 and clean and
             engine.backend == 'native' and 0 < mean_traveling <= motion['peak_traveling_agvs'] <= motion['peak_busy_agvs'] <= n)
    probe = {}
    if synthetic:
        latency = engine.planner_latency_ms
        probe = dict(scope=SYNTHETIC, completed_without_crash=True, planner_samples=len(latency),
                     planner_p50_ms=float(np.percentile(latency, 50)), planner_p95_ms=float(np.percentile(latency, 95)),
                     wall_clock_s=wall, simulated_seconds_per_wall_second=horizon / wall,
                     deliveries_per_wall_second=score['total_unique_deliveries'] / wall,
                     software_scale_200_ok=(len(engine.agents) == 200 and len(placement['fleet_class_counts']) == 5 and
                                            engine.now == 1800 and legal and clean and score['total_unique_deliveries'] > 0))
    return dict(case=case, **placement, saturation=score, bounds=bounds, **row, **probe,
                demand_sha256=input_hash,
                authored_fleet_cap=cap, authored_parking_slots=authored_parking_slots(spec),
                map_maturity=certify_map_maturity(spec).level.name,
                overflow_berths=row['parking_audit']['overflow_berths'], reservation_backend=engine.backend,
                peak_traveling_agvs=motion['peak_traveling_agvs'], mean_traveling_agvs=mean_traveling,
                peak_busy_agvs=motion['peak_busy_agvs'], l2_kit_jph=score['l2_kit_jph'],
                total_unique_deliveries=score['total_unique_deliveries'], starvation_ratio=score['starvation_ratio'],
                **({} if synthetic else dict(software_scale_100_ok=scale, legal_map_capacity_ok=legal,
                                             sustained_legal_operation_ok=tier3)))


def bound_inverted(bounds):
    return bounds is not None and not (bounds['u1'] + 1e-9 >= bounds['u2'] and
                                       bounds['u_tight'] + 1e-9 >= bounds['l2_kit'] >= bounds['l2_closed'])


def _safety(rows):
    return {key: sum(row['safety'][key] for row in rows) for key in SAFETY}


def _mean_ci(values):
    average = mean(values)
    delta = float(t.ppf(.975, len(values) - 1)) * stdev(values) / sqrt(len(values))
    return [max(0., average - delta), min(1., average + delta)]


def _production_summary(rows):
    arrival = [r[METRICS[1]] for r in rows]
    completed = [r['completed_wagons'] for r in rows]
    counts = {c: sum(r['repair_class_counts'].get(c, 0) for r in rows) for c in ('LIGHT', 'STANDARD', 'HEAVY')}
    return dict(runs=len(rows), completed_wagons_mean=mean(completed), completed_wagons_min=min(completed),
                seeds_completed_50=sum(n == 50 for n in completed), within_3h_from_arrival_rate_mean=mean(arrival),
                within_3h_from_arrival_rate_min=min(arrival), within_3h_from_arrival_rate_ci95=_mean_ci(arrival),
                seeds_arrival_at_least_95pct=sum(n >= .95 for n in arrival), seeds_arrival_100pct=arrival.count(1.),
                within_3h_from_disassembly_rate_mean=mean(r['within_3h_from_disassembly_rate'] for r in rows),
                restricted_turnaround_from_arrival_s_mean=mean(r[METRICS[2]] for r in rows),
                completed_wagon_bom_coverage_ratio_min=min(r['completed_wagon_bom_coverage_ratio'] for r in rows),
                completed_wagon_bom_coverage_ratio_mean=mean(r['completed_wagon_bom_coverage_ratio'] for r in rows),
                strict_conservation_ok=all(r['strict_conservation_ok'] for r in rows), cbf_evaluations=sum(r['cbf_evaluations'] for r in rows),
                reservation_wait_share_mean=mean(r['reservation_wait_share'] for r in rows),
                fleet_class_counts=rows[0]['fleet_class_counts'], repair_class_counts=counts, safety_totals=_safety(rows))


def production_artifact(rows):
    index = {(c['regime'], c['fleet'], c['seed'], c['arm']): row for row in rows if (c := row['case'])}
    if len(rows) != len(index) or set(index) != set(production_cases()):
        raise ValueError('Incomplete or duplicate production assignments')
    confirmation = _production_summary([index['R1', 19, seed, STRONG] for seed in PRODUCTION_SEEDS])
    system, tests = [], []
    for reg, n in STRATA:
        for seed in SYSTEM_SEEDS:
            if len({index[reg, n, seed, arm]['demand_sha256'] for arm in GROUPS}) != 1:
                raise ValueError(f'Workload or starting fleet was unpaired for {reg}, {n}, {seed}')
        system.append(dict(regime=reg, fleet=n, arms={arm: _production_summary([
            index[reg, n, seed, arm] for seed in SYSTEM_SEEDS]) for arm in GROUPS}))
        for candidate, ref, metric in product((FULL_HJ, FAIR), (CLASSIC, STRONG), METRICS):
            pairs = [(seed, index[reg, n, seed, candidate][metric], index[reg, n, seed, ref][metric]) for seed in SYSTEM_SEEDS]
            tests.append(dict(regime=reg, fleet=n, arm=candidate, reference=ref, metric=metric, **paired_signed_rank(pairs)))
    holm(tests)
    paradox = []
    for arm, n in product(GROUPS, (20, 24)):
        paired = [(index['R1', 19, seed, arm], index['R1', n, seed, arm]) for seed in SYSTEM_SEEDS]
        paradox.append(dict(arm=arm, baseline_fleet=19, fleet=n,
                            class_count_delta={c: b - paired[0][0]['fleet_class_counts'].get(c, 0)
                                               for c, b in paired[0][1]['fleet_class_counts'].items()},
                            occupied_berth_delta=mean(sum(p['occupied_slots'] > 0 for p in b['parking_berth_occupancy'].values()) -
                                                      sum(p['occupied_slots'] > 0 for p in a['parking_berth_occupancy'].values()) for a, b in paired),
                            reservation_wait_share_delta=mean(b['reservation_wait_share'] - a['reservation_wait_share'] for a, b in paired),
                            arrival_compliance_delta=mean(b[METRICS[1]] - a[METRICS[1]] for a, b in paired),
                            completed_wagons_delta=mean(b[METRICS[0]] - a[METRICS[0]] for a, b in paired)))
    safety = _safety(rows)
    inversions = sum(bound_inverted(row['bounds']) for row in rows)
    gates = dict(r1_completed_50_every_seed=confirmation['seeds_completed_50'] == len(PRODUCTION_SEEDS),
                 r1_arrival_compliance_mean_at_least_95pct=confirmation['within_3h_from_arrival_rate_mean'] >= .95,
                 bom_coverage_complete=all(row['completed_wagon_bom_coverage_ratio'] == 1. for row in rows),
                 strict_conservation=all(row['strict_conservation_ok'] and row['event_time_balance_ok'] for row in rows),
                 native_planar_cbf_all_runs=all(row['cbf_evaluations'] > 0 and row['native_planar_cbf'] for row in rows),
                 safety_clean=not any(safety.values()), bounds_ordered=inversions == 0)
    return dict(schema='amr.v2120.wp4.strict_a0_production.v1', run_id=RUN_ID, **HARDWARE, authority=A0,
                production_seeds=PRODUCTION_SEEDS, system_seeds=SYSTEM_SEEDS, workers=8,
                arm_options={arm: asdict_options(production_options(arm)) for arm in GROUPS},
                arrival_ci95_method='Student t interval across seeds clipped to [0, 1]',
                production_bound_scope='Capacity inequalities apply to saturated transport scoring',
                confirmation_19agv_r1=confirmation, system_comparison=system, paired_contrasts=tests,
                paradox_diagnosis=dict(paired_fleet_changes=paradox, interpretation=(
                    'The paired fleet intervention changes class counts and berth occupancy jointly. Reservation wait '
                    'share measures a congestion mechanism. Their individual causal contributions are unidentified.')),
                runs=rows, safety_totals=safety, bound_inversions=inversions, acceptance_gates=gates,
                acceptance_verdict='PASS' if all(gates.values()) else 'FAIL')


def asdict_options(options):
    return {**options, 'hj_coopt': asdict(options['hj_coopt']) if options['hj_coopt'] else None,
            'registry': 'GreedyRegistry', 'station_priority_mode': 'spt'}


def concurrency_artifact(rows, probe):
    panels = []
    tests = []
    for sid in NATIVE_CAPS:
        by_arm = {}
        for arm in (B0, B4_FAIR):
            group = [r for r in rows if (r['case']['scenario_id'], r['case']['arm']) == (sid, arm)]
            if [r['case']['seed'] for r in group] != list(NATIVE_SEEDS):
                raise ValueError(f'Incomplete concurrency pairing for {sid}, {arm}')
            by_arm[arm] = group
            panels.append(dict(scenario_id=sid, arm=arm, runs=len(group), authored_fleet_cap=NATIVE_CAPS[sid],
                               **{tier: sum(r[tier] for r in group) for tier in (
                                   'software_scale_100_ok', 'legal_map_capacity_ok', 'sustained_legal_operation_ok')},
                               **{key + '_mean': mean(r[key] for r in group) for key in (
                                   'total_unique_deliveries', 'mean_traveling_agvs', 'l2_kit_jph', 'starvation_ratio')},
                               **{key + '_max': max(r[key] for r in group) for key in ('peak_traveling_agvs', 'peak_busy_agvs')}))
        pairs = list(zip(by_arm[B4_FAIR], by_arm[B0], strict=True))
        if any(a['demand_sha256'] != b['demand_sha256'] for a, b in pairs):
            raise ValueError(f'Unpaired saturation inputs on {sid}')
        for metric in ('l2_kit_jph', 'total_unique_deliveries', 'starvation_ratio'):
            tests.append(dict(scenario_id=sid, arm=B4_FAIR, reference=B0, metric=metric,
                              **paired_signed_rank((a['case']['seed'], a[metric], b[metric]) for a, b in pairs)))
    holm(tests)
    safety = _safety([*rows, probe])
    inversions = sum(bound_inverted(row['bounds']) for row in [*rows, probe])
    gates = {tier: all(r[tier] for r in rows) for tier in ('software_scale_100_ok', 'legal_map_capacity_ok', 'sustained_legal_operation_ok')}
    gates.update(software_scale_200_ok=probe['software_scale_200_ok'], safety_clean=not any(safety.values()), bounds_ordered=inversions == 0)
    return dict(schema='amr.v2120.wp4.strict_a0_concurrency.v1', run_id=RUN_ID, **HARDWARE, authority=A0,
                native_seeds=NATIVE_SEEDS, workers=8, native_runs=rows, native_summary=panels,
                paired_contrasts=tests, software_scale_probe=probe, safety_totals=safety, bound_inversions=inversions,
                acceptance_gates=gates, acceptance_verdict='PASS' if all(gates.values()) else 'FAIL')


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, choices=(8,), default=8)
    args = parser.parse_args(argv)
    production, native = [], []
    jobs = [(run_concurrency, (SYNTHETIC, 200, NATIVE_SEEDS[0], B0, 1800))]
    jobs.extend((run_concurrency, (sid, 100, seed, arm, 3600)) for sid, seed, arm in product(NATIVE_CAPS, NATIVE_SEEDS, (B0, B4_FAIR)))
    jobs.extend((run_production, case) for case in production_cases())
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(fn, case): (fn, case) for fn, case in jobs}
        for done, future in enumerate(as_completed(futures), 1):
            fn, case = futures[future]
            try:
                row = future.result()
            except Exception as exc:
                raise RuntimeError(f'WP4 acceptance case failed: {case}') from exc
            if fn is run_production:
                production.append(row)
            elif case[0] == SYNTHETIC:
                probe = row
            else:
                native.append(row)
            if done % 10 == 0 or done == len(jobs):
                print(f'WP4 strict A0 {done}/{len(jobs)} runs', flush=True)
    production.sort(key=lambda r: tuple(r['case'][k] for k in ('regime', 'fleet', 'seed', 'arm')))
    native.sort(key=lambda r: tuple(r['case'][k] for k in ('scenario_id', 'seed', 'arm')))
    for filename, artifact in ((PRODUCTION_FILE, production_artifact(production)),
                               (CONCURRENCY_FILE, concurrency_artifact(native, probe))):
        artifact['content_sha256'] = digest(artifact)
        dump(HERE / filename, artifact)
        print(f'{filename} {artifact["acceptance_verdict"]} {artifact["content_sha256"]}', flush=True)


if __name__ == '__main__':
    main()
