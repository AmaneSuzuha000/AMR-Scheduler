"""Paired dev-only fixed-layout ablation and authored-capacity fleet sizing."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from functools import lru_cache
from hashlib import sha256
from itertools import product
import json
from math import ceil
from pathlib import Path
from random import Random
from statistics import mean
from time import perf_counter

from amr_sched.algorithms.bmf_fj import non_nested_rf_fleet
from amr_sched.algorithms.headway_cbf import MetricShield
from amr_sched.algorithms.hj_coopt import HJCoOptConfig
from amr_sched.reservation import ReservationTable
from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS
from amr_sched.rf_mars.kitting_dag import Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.rf_mars.traffic import Step
from amr_sched.unified_runtime.custom_map_registry import _ab_graph, inspect_custom_map
from amr_sched.unified_runtime.fixed_layout_capacity import CHAIN, UNIFORM, FixedLayoutCapacityAnalyzer, ODDemand
from amr_sched.unified_runtime.fixed_layout_disturbances import FixedLayoutDisturbance, install_fixed_layout_disturbances
from amr_sched.unified_runtime.map_maturity import (
    BLIND_SAFETY_KEYS as SAFETY, authored_parking_slots, capacity_slots, certify_map_maturity,
)
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine, _GuardedCalendar
from amr_sched.unified_runtime.scenario_loader import load_scenario
from amr_sched.unified_runtime.session import UnifiedSession
from amr_sched.unified_runtime.shift_takt import ShiftCalendar
from amr_sched.unified_runtime.spatiotemporal_planner import verify_guarded_trajectory
from experiments.v260_integrated_prod_logistics.regimes import CALIBRATED_REGIME_SPECS, GreedyRegistry, build_workload
from experiments.v280_high_concurrency_traffic.saturated_traffic_benchmark import metrics

from .run_p4_baseline_capacity_diagnostic import _SMALL_MAP_ODS, _demand

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / 'p5_dev_ablation_and_fleet_sizing.json'
DEV_SEEDS = (10021, 10022, 10023)
GRID = (5, 10, 15, 20, 25, 30, 40, 60, 80, 100)
MAPS = ('railway03_slp', 'MAP01_v2', 'Workshop-B', 'Workshop-E', 'Workshop-F', 'railway01', 'railway02')
FLEETS = dict(zip(MAPS, (20, 20, 20, 20, 20, 2, 0)))
A0, A1 = 'A0_FIXED_STRICT', 'A1_FIXED_TRAFFIC_ORG'
REGIMES = {r.id: r for r in CALIBRATED_REGIME_SPECS}
FACTORIAL = ((A0, 'B0'), (A0, 'B3'), (A1, 'B0'), (A1, 'B3'))
SHOCKS = ('rush_order_insertion', 'corridor_blockage_vehicle_delay')


def digest(data):
    # Canonicalize JSON object keys before sorting, including integer fleet sizes.
    wire = json.loads(json.dumps(data, ensure_ascii=False, allow_nan=False))
    return sha256(json.dumps(wire, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                             allow_nan=False).encode('utf-8')).hexdigest()


def dump(path, data):
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')
    temp.replace(path)


@lru_cache(maxsize=None)
def scenario(sid):
    if sid in MAPS:
        return load_scenario(sid)
    if Path(sid).name != sid:
        raise ValueError('Invalid scenario identifier')
    path = HERE / 'unseen_maps' / f'{sid}.json'
    inspection = inspect_custom_map(json.loads(path.read_text(encoding='utf-8')))
    if not inspection.accepted or inspection.maturity != 'MV3' or inspection.spec.scenario_id != sid:
        raise ValueError(f'{path.name}: expected an accepted MV3 fleet map with matching scenario ID')
    return inspection.spec


def fleet_cap(spec):
    authored = authored_parking_slots(spec)
    homes = [(capacity_slots(n), n['capacity'].get('units', 3 * capacity_slots(n)))
             for n in spec.nodes if n.get('kind') == 'staging' and hasattr(n.get('capacity'), 'get')]
    if not homes:
        return authored
    for size in range(min(authored, sum(n for n, _ in homes)), 1, -1):
        remaining = [[slots, units, 0] for slots, units in homes]
        for carrier in sorted(non_nested_rf_fleet(size), key=lambda c: -c.footprint):
            berth = min((b for b in remaining if b[0] and b[1] >= carrier.footprint),
                        key=lambda b: b[2], default=None)
            if berth is None:
                break
            berth[0] -= 1
            berth[1] -= carrier.footprint
            berth[2] += 1
        else:
            return size
    return 0


def arm_options(authority, arm):
    if arm not in {'B0', 'B1', 'B2', 'B3', 'B4'} or authority not in {A0, A1}:
        raise ValueError('Unknown authority or base algorithm')
    dynamic = arm == 'B4'
    return dict(authority_level=authority, enable_a1_traffic_org=authority == A1,
                enable_smart_chaining=arm in {'B1', 'B3', 'B4'},
                enable_fixed_layout_convoy=arm in {'B2', 'B3', 'B4'},
                enable_dynamic_recovery=dynamic, dispatch_chaining=True, fixed_layout_contract=True,
                traffic_planner_mode='T6_sgm_memir', preserve_legacy_t0_timing=False, traffic_audit=True,
                hj_coopt=HJCoOptConfig(enable_traffic_production_feedback=True, enable_release_pacing=False,
                                       enable_adaptive_admission=False, enable_coupled_station_priority=False,
                                       enable_pdg_recovery=True) if dynamic else None)


def make_case(sid, fleet, authority, arm, seed, cell='saturated', shock='steady', *, horizon=None):
    if cell == 'navigation':
        if fleet or shock != 'steady' or (authority, arm) != (A0, 'B0'):
            raise ValueError('MV2 navigation carries no resident fleet')
    elif not 0 < fleet <= fleet_cap(scenario(sid)):
        raise ValueError(f'Fleet {fleet} is outside {sid} authored capacity')
    return dict(scenario_id=sid, fleet=fleet, authority=authority, arm=arm, seed=seed, cell=cell,
                shock=shock, horizon_s=horizon or (REGIMES[cell].shift_hours * 3600 if cell in REGIMES else 3600),
                physical_feedback=sid == 'railway03_slp')


def demands_for(engine):
    spec = engine._fixed_layout_spec
    if spec.asset_origin != 'CUSTOM_UPLOAD':
        return _demand(engine)
    docks = tuple(sorted({n for sites in engine.topology.facilities.values() for n in sites}))
    return tuple(ODDemand(a, b, component='brake_valve') for a, b in zip(docks, docks[1:] + docks[:1]))


class FixedLayoutProbe(RFMarsEngine):
    """Replenishing offers use the same RF-MARS dispatcher and guard as production."""

    def __init__(self, spec, case):
        self.scenario_id = spec.scenario_id
        self.od_groups, self.od_by_job = {}, {}
        super().__init__(spec, Workload(()), RunConfig(seed=case['seed'], fleet_size=case['fleet'], horizon_s=case['horizon_s']),
                         physical_feedback=case['physical_feedback'], fleet_model='non_nested_5class',
                         **arm_options(case['authority'], case['arm']))
        self.demand = demands_for(self)
        rng = Random(case['seed'])
        # Rank interchangeable authored endpoints by geometry, which is identical under A0 and A1.
        for index, d in enumerate(self.demand):
            pairs = [(d.component, a, b) for a, b in product(d.sources, d.targets) if a != b]
            nodes = self.topology.nodes
            pairs.sort(key=lambda od: ((nodes[od[1]].x - nodes[od[2]].x) ** 2 +
                                       (nodes[od[1]].y - nodes[od[2]].y) ** 2, od))
            if not pairs or not any(a.vehicle.permits(d.component, PAYLOAD_UNITS[d.component]) and
                                    self.router.path(a.vehicle, pairs[0][1], pairs[0][2]) is not None for a in self.agents):
                raise ValueError(f'{self.scenario_id}: no supported route for {d}')
            for od in pairs[:4]:
                self.od_groups[od] = index
        self.offers = sorted(self.od_groups)
        rng.shuffle(self.offers)
        for _ in range(max(2, ceil(case['fleet'] / len(self.offers)))):
            for od in self.offers:
                self._offer(od)

    def _offer(self, od):
        self._create_job(*od, 'saturated')
        self.od_by_job[self.jobs[-1].id] = od

    def _install_assignment(self, agent, job, selected, shifts=(), *, start_node=None):
        super()._install_assignment(agent, job, selected, shifts, start_node=start_node)
        if job.phase == 'saturated':
            self._offer(self.od_by_job[job.id])

    def bounds(self):
        predecessors = {event[3]: event[2] for event in self.event_log if event[1] == 'chained_dispatch'}
        counts = Counter()
        for _, milestone, jid, *_ in self.event_log:
            if milestone == 'home':
                while jid is not None:
                    if jid in self.od_by_job:
                        counts[self.od_groups[self.od_by_job[jid]]] += 1
                    jid = predecessors.get(jid)
        complete = [counts[i] for i in range(len(self.demand))]
        l2 = min(complete) * len(complete) * 3600 / self.now
        bound = capacity_report(self, l2)
        return {**bound, 'closed_transports_by_od': complete}


def capacity_report(engine, l2):
    report = FixedLayoutCapacityAnalyzer().analyze(
        engine._fixed_layout_spec, runtime=engine, authority_level=engine.authority_level,
        demand_profile=UNIFORM, od_demands=engine.demand, chaining_mode=CHAIN, online_throughput=l2)
    if not report.feasible:
        raise ValueError(f'{engine.topology.name}: infeasible capacity scope')
    return dict(u1=report.u1_structural_cut_jph, u2=report.u2_strengthened_math_ub_jph, l1=l2, l2=l2,
                 unreachable_od_pairs=[list(od) for od in report.unreachable_od_pairs],
                gap_g=report.relative_optimality_gap, binding_choke=report.binding_choke)


def disturbance_recipe(case):
    shock, horizon = case['shock'], case['horizon_s']
    if shock == 'steady':
        return ()
    at = min(1200, horizon // 4, (horizon - 600) // 2)
    if shock == SHOCKS[0]:
        return (FixedLayoutDisturbance(shock, at),)
    if shock == SHOCKS[1]:
        return (FixedLayoutDisturbance('corridor_blockage', at, 300),
                FixedLayoutDisturbance('vehicle_delay', at + min(120, at // 2), 240))
    raise ValueError(shock)


def _install(engine, case):
    return [asdict(e) for e in install_fixed_layout_disturbances(engine, disturbance_recipe(case))]


def verify_shock_exposure(row, case):
    trace = row['disturbances']
    recipe = disturbance_recipe(case)
    if len(trace) != len(recipe):
        raise ValueError('Missing disturbance application')
    for event, expected in zip(sorted(trace, key=lambda e: e['kind']), sorted(recipe, key=lambda e: e.kind)):
        if not (event['kind'] == expected.kind and event['duration_s'] == expected.duration_s and
                expected.at_s <= event['reveal_s'] < event['onset_s'] <= case['horizon_s'] - 600 and
                event['target'] and event['affected_carriers'] and event['recovery_actions']
                and all(type(count) is int and count >= 0 for count in event['recovery_actions'].values())):
            raise ValueError(f'Invalid disturbance exposure: {event}')
        if expected.kind == 'vehicle_delay' and not (type(event.get('withheld_dispatches')) is int
                and event['withheld_dispatches'] >= 1 and type(event.get('withheld_job_id')) is int):
            raise ValueError(f'Vehicle delay withheld no dispatch: {event}')


def verify_stratum_recovery_exposure(runs):
    strata = defaultdict(int)
    for row in runs:
        case = row['case']
        if row['disturbances'] and case['arm'] == 'B4':
            key = (case['scenario_id'], case['cell'], case['shock'])
            audit = row.get('dynamic_recovery_audit', {})
            # A short recovery deferral can be applied after the outage drains.
            in_window = sum(e['recovery_actions'].get('applied_decisions', 0) for e in row['disturbances'])
            strata[key] += max(in_window, audit.get('shock_dispatch_deferrals', 0))
    missing = [key for key, total in sorted(strata.items()) if total <= 0]
    if missing:
        raise ValueError(f'Missing live B4 recovery decisions in dynamic strata: {missing}')


def _live(engine, physical):
    shield = engine._headway.metric_shield
    if physical and (not isinstance(shield, MetricShield) or not engine._supports_planar_cbf):
        raise RuntimeError('MV5 requires native planar CBF')
    return sha256(shield.library_path.read_bytes()).hexdigest() if physical else None


def _observations(engine, shield, trace):
    raw = metrics(engine)
    counts = dict(collisions=engine.collisions, deadlocks=len(engine.monitor.deadlocks),
                  cbf_violations=engine.headway_violations + engine._cbf_unapplied_interventions,
                  commitment_violations=engine.commitment_guard.audit.hard_tier_preempt_violations,
                  capability_violations=engine.capability_violations,
                  exclusive_violations=engine.calendar.exclusive_violations)
    return dict(safety=counts, event_time_balance_ok=raw['event_time_balance_ok'],
                completed_transports=raw['completed_transports'], jobs_per_hour=raw['jobs_per_hour'],
                reservation_wait_s=raw['reservation_wait_s'], deadhead_s=raw['deadhead_s'],
                shield_sha256=shield, cbf_evaluations=engine.cbf_evaluations if shield else 0,
                eligible_planar_motion_steps=engine.eligible_planar_motion_steps if shield else 0,
                parking_audit=engine._parking_audit, smart_chaining_audit=engine.smart_chaining_audit,
                convoy_audit=engine.convoy_audit, a1_audit=engine.traffic_org_a1_audit,
                dynamic_recovery_audit=engine.dynamic_recovery_audit,
                traffic_search_audit={k: engine._traffic_counts[k] for k in ('propose_evaluations', 'sipp_evaluations')},
                disturbance_sha256=digest(trace), disturbances=[e[3] for e in engine.event_log
                                                               if e[1] == 'fixed_layout_disturbance'])


def _saturated(spec, case):
    engine = FixedLayoutProbe(spec, case)
    shield = _live(engine, case['physical_feedback'])
    trace = _install(engine, case)
    engine._settle()
    engine._advance_to(case['horizon_s'])
    return dict(**_observations(engine, shield, trace), bounds=engine.bounds(),
                demand_sha256=digest(engine.offers), production=None)


def _production(spec, case):
    seed, n, horizon = case['seed'], case['fleet'], case['horizon_s']
    regime = REGIMES[case['cell']]
    workload = build_workload(seed, regime)
    workload = Workload(tuple(w for w in workload.wagons if w.release_s < horizon))
    session = UnifiedSession.from_preset(
        f'p5-{seed}', spec, preset='M2-Ext', workload=workload, config=RunConfig(seed=seed, fleet_size=n, horizon_s=horizon),
        tick_s=horizon, frame_retention=1, shift_calendar=ShiftCalendar.preset(regime.shift_hours),
        algorithm_registry=GreedyRegistry(), repair_class_mix=regime.class_mix, station_priority_mode='spt',
        bay_capacities_override=regime.bays, due_allowance_multiplier=regime.due_multiplier,
        physical_feedback=True, **arm_options(case['authority'], case['arm']))
    engine = session._engine
    shield = _live(engine, True)
    trace = _install(engine, case)
    frame = session.run(horizon)
    rework = {w.id for w in workload.wagons if engine._rework.get((w.id, 'wheelset'), False)}
    completed = {wid for wid, w in engine.wagons.items() if w.completed_s is not None}
    within = {wid for wid in completed if engine.wagons[wid].completed_s - engine._exogenous_arrivals[wid] <= 10800}
    production = dict(offered=len(workload.wagons), completed=len(completed), within_3h_count=len(within),
                      within_3h_rate=len(within) / len(workload.wagons) if workload.wagons else 0,
                      wms_conservation_ok=frame.state['mes_wms']['summary']['conservation_ok'])
    cohort = {w.id for w in workload.wagons}
    for name, ids in (('rework', rework), ('non_rework', cohort - rework)):
        waits = [engine._wagon_admitted_s[wid] - engine._exogenous_arrivals[wid] for wid in sorted(ids)
                 if wid in engine._wagon_admitted_s]
        production[name] = dict(offered=len(ids), completed=len(completed & ids), admitted=len(waits),
                                completion_rate=len(completed & ids) / len(ids) if ids else None,
                                admission_wait_s=mean(waits) if waits else None)
    return dict(**_observations(engine, shield, trace), production=production, bounds=None,
                demand_sha256=digest([asdict(w) for w in workload.wagons]))


def navigation_offers(case):
    pairs = sorted((a, b) for u, v in _SMALL_MAP_ODS[case['scenario_id']] for a, b in ((u, v), (v, u)))
    offers = pairs * 3
    Random(case['seed']).shuffle(offers)
    return offers


@lru_cache(maxsize=None)
def _offer_manifest(sid, fleet, asset_sha256):
    case = make_case(sid, fleet, A0, 'B0', DEV_SEEDS[0])
    return tuple(sorted(FixedLayoutProbe(scenario(sid), case).od_groups))


def expected_input_hashes(case):
    cell, seed = case['cell'], case['seed']
    if cell in REGIMES:
        demand = [asdict(w) for w in build_workload(seed, REGIMES[cell]).wagons if w.release_s < case['horizon_s']]
    elif cell == 'navigation':
        demand = navigation_offers(case)
    else:
        sid, fleet = case['scenario_id'], case['fleet']
        demand = list(_offer_manifest(sid, fleet, scenario(sid).asset_sha256))
        Random(seed).shuffle(demand)
    return dict(demand_sha256=digest(demand), disturbance_sha256=digest([asdict(e) for e in disturbance_recipe(case)]))


def _navigation(spec, case):
    router, cid, vehicle, _, _, _, _, locks, follow, directions = _ab_graph(spec, 'standard', None, set())
    topology = router.topology
    calendar = _GuardedCalendar((), locks, ReservationTable, follow, directions)
    calendar.audit_exclusive = True
    offers = navigation_offers(case)
    done = waits = elapsed = verified_steps = conflicts = 0
    current = offers[0][0]
    for i, (source, target) in enumerate(offers):
        for start, end in ((current, source), (source, target)):
            path = router.path(vehicle, start, end)
            if path is None:
                raise ValueError(f'{cid}: no authored navigation route {start} to {end}')
            if not path:
                continue
            steps = tuple(step for arc in path for step in (Step(arc.resource, router.arc_time(vehicle, arc)),
                                                           Step(f'node:{arc.target}', 1)))
            owner = f'{i}/{start}'
            calendar.prune(elapsed)
            depart, _, claims = calendar.plan(steps, elapsed, owner, start_node=start, footprint=vehicle.footprint)
            verify_guarded_trajectory(calendar, topology, steps, depart=depart, ready=elapsed, owner=owner,
                                      start_node=start, end_node=end, vehicle=vehicle, planned_epoch=calendar.epoch,
                                      claims=claims, router=router, expected_dock_s=0)
            calendar.commit(claims)
            waits += depart - elapsed
            elapsed = depart
            for step in steps:
                exit_s = elapsed + step.seconds
                conflicts += sum(a < exit_s and elapsed < b and who != owner
                                 for a, b, who in calendar.bookings.get(step.resource, ()))
                elapsed = exit_s
                verified_steps += 1
        current = target
        done += elapsed <= case['horizon_s']
    safety = dict.fromkeys(SAFETY, 0)
    safety.update(collisions=conflicts, exclusive_violations=calendar.exclusive_violations)
    return dict(safety=safety, parking_audit=dict(authored_berths=0, overflow_vehicles=0),
                event_time_balance_ok=None, completed_transports=done, jobs_per_hour=3600 * done / case['horizon_s'],
                reservation_wait_s=waits, deadhead_s=None, shield_sha256=None, cbf_evaluations=0,
                eligible_planar_motion_steps=0, production=None, bounds=None, demand_sha256=digest(offers),
                disturbance_sha256=digest([]), disturbances=[], smart_chaining_audit={}, convoy_audit={}, a1_audit={},
                dynamic_recovery_audit={'enabled': False},
                traffic_search_audit={'propose_evaluations': 0, 'sipp_evaluations': 0},
                navigation=dict(vehicle_class=cid, offered_paths=len(offers), makespan_s=elapsed, verified_steps=verified_steps,
                                authored_parking_gap='No authored resident fleet parking'))


def run_case(case):
    started = perf_counter()
    spec = scenario(case['scenario_id'])
    cell = case['cell']
    runner = _navigation if cell == 'navigation' else _production if cell in REGIMES else _saturated
    try:
        row = runner(spec, case)
        verify_shock_exposure(row, case)
    except (ValueError, RuntimeError) as exc:
        raise ValueError(f'{case}: {exc}') from exc
    if any(row['safety'].values()) or row['event_time_balance_ok'] is False:
        raise ValueError(f'{case}: failed safety/conservation {row["safety"]}')
    if row['production'] is not None and not row['production']['wms_conservation_ok']:
        raise ValueError(f'{case}: WMS conservation failed')
    if case['physical_feedback'] and not 0 < row['eligible_planar_motion_steps'] <= row['cbf_evaluations']:
        raise ValueError(f'{case}: missing planar CBF exposure')
    return dict(case=case, maturity='MV3' if spec.asset_origin == 'CUSTOM_UPLOAD' else certify_map_maturity(spec).level.name,
                elapsed_s=perf_counter() - started, **row)


def _dev_case(case):
    if case['seed'] not in range(10021, 10026):
        raise ValueError('The development runner requires a registered dev seed')
    return run_case(case)


def find_optimal_fleet_size(scenario_id, *, arms=('B0', 'B3'), seeds=DEV_SEEDS, evaluate=None):
    """Sweep the authored envelope and exhaust the contractual integer domain on R1."""
    spec = scenario(scenario_id)
    cap = fleet_cap(spec)
    if cap < 1:
        return dict(scenario_id=scenario_id, nmax=cap, results={}, runs=[])
    production = scenario_id == 'railway03_slp'
    cell = 'R1' if production else 'saturated'
    initial = sorted({min(cap, 100), *(n for n in GRID if n <= cap)})
    if evaluate is None:
        evaluate = lambda rows: list(map(_dev_case, rows))
    rows = []

    def run_grid(sizes, arm):
        jobs = [make_case(scenario_id, n, A0, arm, seed, cell) for n, seed in product(sizes, seeds)]
        rows.extend(evaluate(jobs))

    def summary(arm):
        by_n = defaultdict(list)
        for row in rows:
            if row['case']['arm'] == arm:
                by_n[row['case']['fleet']].append(row)
        if production:
            return {n: dict(min_wagons=min(r['production']['completed'] for r in group),
                            min_within_3h=min(r['production']['within_3h_rate'] for r in group),
                            mean_wagons=mean(r['production']['completed'] for r in group)) for n, group in by_n.items()}
        return {n: dict(**{k: mean(r['bounds'][k] for r in group) for k in ('u1', 'u2', 'l1', 'l2', 'gap_g')},
                        mean_deliveries=mean(r['completed_transports'] for r in group)) for n, group in by_n.items()}

    results = {}
    for arm in arms:
        run_grid(initial, arm)
        grid = summary(arm)
        if production:
            upper = min((n for n, r in grid.items() if r['min_wagons'] >= 50 and r['min_within_3h'] == 1),
                        default=cap)
            run_grid(sorted(set(range(2, upper + 1)) - set(initial)), arm)
            grid = summary(arm)
            results[arm] = dict(n_star={str(eta): min((n for n, r in grid.items() if r['min_wagons'] >= 50 and
                                                      r['min_within_3h'] >= eta), default=None)
                                         for eta in (.95, 1.)}, curve=dict(sorted(grid.items())))
        else:
            def rank(n):
                return grid[n]['l2'], grid[n]['mean_deliveries'], -n
            peak = initial.index(max(grid, key=rank))
            refine = range(initial[max(0, peak - 1)], initial[min(peak + 1, len(initial) - 1)] + 1)
            run_grid(sorted(set(refine) - set(initial)), arm)
            grid = summary(arm)
            results[arm] = dict(n_peak=max(grid, key=rank), curve=dict(sorted(grid.items())))
    return dict(scenario_id=scenario_id, nmax=cap, authored_parking_slots=authored_parking_slots(spec),
                results=results, runs=rows)


def dev_plan():
    cases = []
    for sid in MAPS:
        n = FLEETS[sid]
        cells = ('R1', 'saturated') if sid == 'railway03_slp' else ('navigation',) if not n else ('saturated',)
        arms = ((A0, 'B0'),) if not n else (*FACTORIAL, *((A0, a) for a in ('B1', 'B2', 'B4')))
        cases.extend(make_case(sid, n, a, b, seed, cell) for cell, (a, b), seed in product(cells, arms, DEV_SEEDS))
    for sid in ('railway03_slp', 'Workshop-E', 'MAP01_v2'):
        cases.extend(make_case(sid, FLEETS[sid], A0, arm, seed, 'saturated', shock)
                     for arm, shock, seed in product(('B0', 'B3', 'B4'), SHOCKS, DEV_SEEDS))
    return cases


def carry_feasible_references(rows):
    groups = defaultdict(list)
    for row in rows:
        if row['bounds'] is None:
            continue
        case = row['case']
        shock_scope = tuple((e['kind'], e['onset_s'], e['duration_s'], e['target'], tuple(e['affected_carriers']))
                            for e in row['disturbances'])
        key = (case['scenario_id'], case['authority'], case['fleet'], case['horizon_s'], row['demand_sha256'], shock_scope)
        groups[key].append(row['bounds'])
    for group in groups.values():
        best = max(b['l2'] for b in group)
        for bounds in group:
            if not bounds['u1'] + 1e-9 >= bounds['u2'] or not bounds['u2'] + 1e-9 >= best >= bounds['l2']:
                raise ValueError(f'Capacity bound inversion: {bounds}, L1={best}')
            bounds['l1'] = best


def run_study(workers):
    started = perf_counter()
    cache = {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        def evaluate(cases):
            missing = {digest(case): case for case in cases if digest(case) not in cache}
            cache.update(zip(missing, pool.map(_dev_case, missing.values())))
            return [cache[digest(case)] for case in cases]

        dev = evaluate(dev_plan())
        print(f'Completed {len(dev)} ablation cases', flush=True)
        sweeps = []
        for sid in MAPS[:5]:
            sweeps.append(find_optimal_fleet_size(sid, evaluate=evaluate))
            print(f'Completed fleet sizing for {sid} ({len(cache)} distinct runs)', flush=True)
    carry_feasible_references(cache.values())
    summary = []
    groups = defaultdict(list)
    for row in dev:
        c = row['case']
        groups[c['scenario_id'], c['cell'], c['authority'], c['arm'], c['shock']].append(row)
    for (sid, cell, authority, arm, shock), rows in groups.items():
        summary.append(dict(scenario_id=sid, cell=cell, authority=authority, arm=arm, shock=shock,
                            mean_completed=mean(r['production']['completed'] if r['production'] else
                                                r['completed_transports'] for r in rows),
                            mean_bounds={k: mean(r['bounds'][k] for r in rows) for k in ('u1', 'u2', 'l1', 'l2', 'gap_g')}
                            if rows[0]['bounds'] else None, mean_elapsed_s=mean(r['elapsed_s'] for r in rows)))
    return dict(schema='amr.v2110.p5.dev.v1', run_id='v2110_p5_polish', seeds=DEV_SEEDS,
                elapsed_s=perf_counter() - started, workers=workers, ablation=dev, summary=summary,
                fleet_sizing=sweeps, navigation_coverage=[r for r in dev if r['case']['cell'] == 'navigation'],
                distinct_runs=len(cache), bound_inversions=0,
                safety_totals={k: sum(r['safety'][k] for r in cache.values()) for k in SAFETY})


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, default=16)
    parser.add_argument('--out', type=Path, default=OUTPUT)
    args = parser.parse_args()
    from .run_p7_cross_topo_blind_v2110 import execution_environment, source_hashes

    sources, native = source_hashes()
    environment = execution_environment()
    result = run_study(args.workers)
    if source_hashes() != (sources, native) or execution_environment() != environment:
        raise ValueError('Development execution dependencies changed during the study')
    result.update(source_sha256=sources, native_binaries=native, execution_environment=environment)
    result['content_sha256'] = digest(result)
    dump(args.out, result)
    print(f'{result["distinct_runs"]} paired dev runs in {result["elapsed_s"]:.1f} s')


if __name__ == '__main__':
    main()
