"""Run the staged Plan v21 WP2 ablation on registered development seeds."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, replace
from hashlib import sha256
from itertools import product
import json
from math import ceil
from pathlib import Path
from random import Random
from statistics import mean, median
from tempfile import gettempdir
from time import perf_counter

from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS
from amr_sched.rf_mars.kitting_dag import Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.fixed_layout_capacity import CHAIN, UNIFORM, FixedLayoutCapacityAnalyzer
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine
from amr_sched.unified_runtime.session import UnifiedSession
from amr_sched.unified_runtime.shift_takt import ShiftCalendar
from experiments.v2110_fixed_layout_cross_topo.run_p2_p3_fleet_sizing_and_ablation import (
    A0, DEV_SEEDS, REGIMES, SHOCKS, FixedLayoutProbe, GreedyRegistry, _install, _live, _observations,
    arm_options, build_workload, demands_for, digest, dump, make_case, scenario, verify_shock_exposure,
)
from . import scoring_contract as scoring

OUTPUT = Path(__file__).with_name('wp2_kitting_balance_ablation.json')
MAPS = ('Workshop-E', 'MAP01_v2', 'Workshop-B', 'Workshop-F', 'railway03_slp')
HORIZONS = (scoring.COMPATIBILITY_HORIZON_S, scoring.PRIMARY_HORIZON_S)
PRODUCTION_HORIZON = 86_400
PRODUCTION_FOLLOWUP = PRODUCTION_HORIZON + scoring.DEADLINE_S
B0, B3, B4 = 'B0', 'B3', 'B4_v211'
S2A = 'S2A_B4_no_greedy_chain'
S2B = 'S2B_balanced_additive'
S2C = 'S2C_mix_guarded_chain'
ARMS = (B0, B3, B4, S2A, S2B, S2C)
PRODUCTION = (
    ('R1', 19, 'steady'), ('R1', 20, 'steady'),
    ('R1', 20, SHOCKS[1]),
    ('R3_Cal', 20, 'steady'), ('R3_Cal', 20, SHOCKS[0]), ('R3_Cal', 20, SHOCKS[1]),
    ('R5_Cal', 20, 'steady'), ('R5_Cal', 20, SHOCKS[1]),
)


def options(arm):
    if arm in (B0, B3):
        return arm_options(A0, arm)
    if arm not in ARMS:
        raise ValueError(f'Unknown WP2 arm {arm}')
    result = arm_options(A0, 'B4')
    if arm == S2A:
        result['hj_coopt'] = replace(result['hj_coopt'], enable_chain_agv_dispatch=False)
    elif arm in (S2B, S2C):
        result['hj_coopt'] = replace(result['hj_coopt'], enable_kitting_balanced_dispatch=True,
                                     enable_mix_guarded_chaining=arm == S2C)
    return result


class WP2Probe(FixedLayoutProbe):
    """v2.11 replenishing offers with non-mutating chain attempt telemetry."""

    def __init__(self, spec, case):
        self.scenario_id = spec.scenario_id
        self.od_groups, self.od_by_job = {}, {}
        self.chain_attempts = Counter()
        self._chain_cut = False
        RFMarsEngine.__init__(self, spec, Workload(()),
                             RunConfig(seed=case['seed'], fleet_size=case['fleet'], horizon_s=case['horizon_s']),
                             physical_feedback=case['physical_feedback'], fleet_model='non_nested_5class',
                             **options(case['arm']))
        self.demand = demands_for(self)
        for index, demand in enumerate(self.demand):
            pairs = [(demand.component, a, b) for a, b in product(demand.sources, demand.targets) if a != b]
            nodes = self.topology.nodes
            pairs.sort(key=lambda od: ((nodes[od[1]].x - nodes[od[2]].x) ** 2
                                       + (nodes[od[1]].y - nodes[od[2]].y) ** 2, od))
            if not pairs or not any(agent.vehicle.permits(demand.component, PAYLOAD_UNITS[demand.component]) and
                                    self.router.path(agent.vehicle, pairs[0][1], pairs[0][2]) is not None
                                    for agent in self.agents):
                raise ValueError(f'{self.scenario_id}: no supported route for {demand}')
            for od in pairs[:4]:
                self.od_groups[od] = index
        self.offers = sorted(self.od_groups)
        Random(case['seed']).shuffle(self.offers)
        self.offer_depth = max(2, ceil(case['fleet'] / len(self.offers)))
        for _ in range(self.offer_depth):
            for od in self.offers:
                self._offer(od)

    def _finish_step(self, agent, step):
        if step.milestone != 'delivered':
            return super()._finish_step(agent, step)
        self.chain_attempts['delivery_cuts'] += 1
        self.chain_attempts['fractional_delivery_cuts'] += self.now != ceil(self.now)
        before = self._chained_dispatches
        attempts = self.chain_attempts['immediate_probes']
        self._chain_cut = True
        try:
            return super()._finish_step(agent, step)
        finally:
            self._chain_cut = False
            self.chain_attempts['delivery_cuts_without_immediate_probe'] += attempts == self.chain_attempts['immediate_probes']
            self.chain_attempts['delivery_cuts_chained'] += self._chained_dispatches - before

    def _plan_contiguous(self, steps, ready, owner, **kwargs):
        result = super()._plan_contiguous(steps, ready, owner, **kwargs)
        if self._chain_cut and kwargs.get('latest_departure') == self.now and any(s.milestone == 'delivered' for s in steps):
            depart, conflict, claims = result
            self.chain_attempts['immediate_probes'] += 1
            if ceil(ready) > self.now:
                self.chain_attempts['fractional_cut_rejections'] += 1
            elif claims is None or depart != self.now:
                family = conflict.split(':', 1)[0] if conflict else 'unknown'
                self.chain_attempts[f'calendar_rejections_{family}'] += 1
            else:
                self.chain_attempts['immediate_calendar_feasible'] += 1
        return result


def _inputs(engine, case, offered):
    fleet = [(a.id, a.vehicle.name, a.home) for a in engine.agents]
    # RF-MARS derives exogenous draws from the same seeded workload and run configuration.
    return digest(dict(seed=case['seed'], offered=offered, fleet=fleet))


def _saturated(spec, case):
    engine = WP2Probe(spec, case)
    shield = _live(engine, case['physical_feedback'])
    inputs = _inputs(engine, case, engine.offers * engine.offer_depth)
    trace = _install(engine, case)
    engine._settle()
    engine._advance_to(case['horizon_s'])
    row = _observations(engine, shield, trace)
    groups = {job: engine.od_groups[od] for job, od in engine.od_by_job.items()}
    ratios = {i: int(d.weight) for i, d in enumerate(engine.demand)}
    score = scoring.score_saturated_run(engine.jobs, groups, ratios, engine.event_log, engine.now,
                                        reservation_wait_s=row['reservation_wait_s'], deadhead_s=row['deadhead_s'])
    report = FixedLayoutCapacityAnalyzer().analyze(
        spec, runtime=engine, authority_level=A0, demand_profile=UNIFORM, od_demands=engine.demand,
        chaining_mode=CHAIN, finite_horizon_s=engine.now)
    if not report.feasible:
        raise ValueError('Infeasible capacity scope')
    bounds = dict(u1=report.u1_structural_cut_jph, u2=report.u2_strengthened_math_ub_jph,
                  u_tight=report.decomposition.u_tight_jph, l2_kit=score['l2_kit_jph'], l2_closed=score['l2_closed_jph'])
    if not (bounds['u1'] + 1e-9 >= bounds['u2'] and bounds['u_tight'] + 1e-9 >= bounds['l2_kit'] >= bounds['l2_closed']):
        raise ValueError(f'Capacity bound inversion {bounds}')
    backbone = engine.bounds()
    if score['l2_closed_jph'] != backbone['l2'] or list(score['closed_by_od'].values()) != backbone['closed_transports_by_od']:
        raise ValueError('Frozen scorer disagrees with the v2.11 closed-chain score')
    return dict(**row, saturation=score, od_recipe=[asdict(d) for d in engine.demand], production=None,
                bounds=bounds, chain_attempts=dict(engine.chain_attempts), demand_sha256=inputs,
                **_policy_audit(engine))


def _policy_audit(engine):
    return dict(mix_chain_audit={k: v for k, v in engine._traffic_counts.items() if k.startswith('mix_chain_')},
                balanced_dispatch_cuts=(engine.hj_coopt.actions['kitting_balanced_dispatch_score']
                                        if engine.hj_coopt else 0))


def _production(spec, case):
    seed, n, horizon = case['seed'], case['fleet'], case['horizon_s']
    regime = REGIMES[case['cell']]
    original = build_workload(seed, regime)
    workload = Workload(tuple(w for w in original.wagons if w.release_s < horizon))
    session = UnifiedSession.from_preset(
        f'wp2-{seed}', spec, preset='M2-Ext', workload=workload,
        config=RunConfig(seed=seed, fleet_size=n, horizon_s=PRODUCTION_FOLLOWUP),
        tick_s=horizon, frame_retention=1, shift_calendar=ShiftCalendar.preset(regime.shift_hours),
        algorithm_registry=GreedyRegistry(), repair_class_mix=regime.class_mix, station_priority_mode='spt',
        bay_capacities_override=regime.bays, due_allowance_multiplier=regime.due_multiplier,
        physical_feedback=True, **options(case['arm']))
    engine = session._engine
    shield = _live(engine, True)
    inputs = _inputs(engine, case, [asdict(w) for w in workload.wagons])
    trace = _install(engine, case)
    frame = session.run(horizon)
    row = _observations(engine, shield, trace)
    shift_conserved = frame.state['mes_wms']['summary']['conservation_ok']
    frame = session.run(PRODUCTION_FOLLOWUP)
    followup = _observations(engine, shield, trace)
    rework = {w.id for w in workload.wagons if engine._rework.get((w.id, 'wheelset'), False)}
    score = scoring.score_production_run(engine.wagons, engine._exogenous_arrivals, engine._wagon_admitted_s, rework,
                                         window_end_s=horizon, observed_through_s=PRODUCTION_FOLLOWUP)
    score['wms_conservation_ok'] = shift_conserved and frame.state['mes_wms']['summary']['conservation_ok']
    if not score['wms_conservation_ok'] or score['eligible_wagons'] != len(workload.wagons):
        raise ValueError('Production cohort or WMS conservation failed')
    for key in ('safety', 'event_time_balance_ok', 'cbf_evaluations', 'eligible_planar_motion_steps'):
        row[key] = followup[key]
    return dict(**row, production=score, saturation=None, bounds=None, demand_sha256=inputs, **_policy_audit(engine))


def run_case(case):
    if case['seed'] not in DEV_SEEDS:
        raise ValueError('WP2 requires a registered development seed')
    if case['scenario_id'] not in MAPS and not (case['scenario_id'] == 'unseen_comb_yard' and case['arm'] in (B4, S2A)):
        raise ValueError('Map outside WP2 development and diagnostic scope')
    started = perf_counter()
    try:
        spec = scenario(case['scenario_id'])
        row = (_saturated if case['cell'] == 'saturated' else _production)(spec, case)
        verify_shock_exposure(row, case)
        if any(row['safety'].values()) or not row['event_time_balance_ok']:
            raise ValueError(f'Safety or event-time conservation failed {row["safety"]}')
        if case['physical_feedback'] and not 0 < row['eligible_planar_motion_steps'] <= row['cbf_evaluations']:
            raise ValueError('Missing native planar CBF exposure')
    except (ValueError, RuntimeError) as exc:
        raise ValueError(f'{case}: {exc}') from exc
    return dict(case=case, elapsed_s=perf_counter() - started, **row)


def plan(arms, *, diagnostic=False):
    maps = ('unseen_comb_yard',) if diagnostic else MAPS
    for sid, shock, horizon, seed, arm in product(maps, ('steady', *SHOCKS), HORIZONS, DEV_SEEDS, arms):
        yield make_case(sid, 20, A0, arm, seed, 'saturated', shock, horizon=horizon)
    if not diagnostic:
        for (regime, fleet, shock), seed, arm in product(PRODUCTION, DEV_SEEDS, arms):
            yield make_case('railway03_slp', fleet, A0, arm, seed, regime, shock, horizon=PRODUCTION_HORIZON)


def _priority(case):
    sid, regime, shock = (case[k] for k in ('scenario_id', 'cell', 'shock'))
    return (not (sid in ('Workshop-E', 'unseen_comb_yard') and shock == 'steady' or regime != 'saturated'),
            case['horizon_s'] < scoring.PRIMARY_HORIZON_S, sid, regime, shock, case['seed'], case['arm'])


def _evaluate(pool, cases, path):
    cases = sorted(cases, key=_priority)
    rows = {}
    if path.exists():
        for line in path.read_text(encoding='utf-8').splitlines():
            row = json.loads(line)
            rows[digest(row['case'])] = row
    futures = {pool.submit(run_case, case): case for case in cases if digest(case) not in rows}
    print(f'{len(cases)} scheduled, {len(cases) - len(futures)} cached', flush=True)
    failures = []
    with path.open('a', encoding='utf-8') as checkpoint:
        for i, future in enumerate(as_completed(futures), 1):
            try:
                row = future.result()
            except Exception as exc:
                failures.append(f'{futures[future]}: {type(exc).__name__}: {exc}')
                print(f'FAILED {failures[-1]}', flush=True)
                continue
            checkpoint.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + '\n')
            checkpoint.flush()
            rows[digest(futures[future])] = row
            if i % 12 == 0 or i == len(futures):
                print(f'{i}/{len(futures)} finished', flush=True)
    if failures:
        raise RuntimeError(f'{len(failures)} runs failed, first failure {failures[0]}')
    return [rows[digest(case)] for case in cases]


def _stratum(case):
    return tuple(case[k] for k in ('scenario_id', 'cell', 'fleet', 'shock', 'horizon_s'))


def _paired(rows, arms):
    strata = defaultdict(lambda: defaultdict(dict))
    for row in rows:
        case = row['case']
        paired = strata[_stratum(case)][case['seed']]
        if case['arm'] in paired:
            raise ValueError(f'Duplicate cell {case}')
        paired[case['arm']] = row
    for key, by_seed in strata.items():
        if set(by_seed) != set(DEV_SEEDS):
            raise ValueError(f'Incomplete dev seeds in {key}')
        for by_arm in by_seed.values():
            if (set(by_arm) != set(arms) or len({r['demand_sha256'] for r in by_arm.values()}) != 1
                    or len({r['disturbance_sha256'] for r in by_arm.values()}) != 1):
                raise ValueError(f'Unpaired treatment inputs in {key}')
    return strata


def _bound_references(rows):
    groups = defaultdict(list)
    for row in rows:
        if row['bounds'] is None:
            continue
        timing = tuple((d['kind'], d['onset_s'], d['duration_s'], d['target'], tuple(d['affected_carriers']))
                       for d in row['disturbances'])
        groups[(_stratum(row['case']), row['demand_sha256'], timing)].append(row['bounds'])
    for group in groups.values():
        reference = max(b['l2_kit'] for b in group)
        for bound in group:
            bound['l1_kit'] = reference
            if not (bound['u1'] + 1e-9 >= bound['u2'] and bound['u_tight'] + 1e-9 >= reference >= bound['l2_kit']):
                raise ValueError(f'Inversion with scope-matched reference {bound}')


def _contrast(strata, arm, reference):
    contrasts = []
    for key, by_seed in sorted(strata.items()):
        sid, cell, fleet, shock, horizon = key
        pairs = [(by_seed[s][arm], by_seed[s][reference]) for s in DEV_SEEDS]
        if cell == 'saturated':
            kits = [a['saturation']['l2_kit_jph'] - b['saturation']['l2_kit_jph'] for a, b in pairs]
            raw = [a['saturation']['total_unique_deliveries'] - b['saturation']['total_unique_deliveries'] for a, b in pairs]
            baseline = sum(b['saturation']['total_unique_deliveries'] for _, b in pairs)
            metrics = dict(kit_deltas_jph=kits, mean_kit_delta_jph=mean(kits), raw_delivery_deltas=raw,
                           mean_raw_delivery_delta=mean(raw), raw_delivery_relative_delta=sum(raw) / baseline)
        else:
            arrival = [a['production']['within_3h_from_arrival_rate'] - b['production']['within_3h_from_arrival_rate']
                       for a, b in pairs]
            metrics = dict(arrival_rate_deltas=arrival, mean_arrival_rate_delta=mean(arrival))
        contrasts.append(dict(scenario_id=sid, cell=cell, fleet=fleet, shock=shock, horizon_s=horizon, **metrics))
    return contrasts


def _decision(strata):
    b_vs_b0 = _contrast(strata, S2B, B0)
    c_vs_b0 = _contrast(strata, S2C, B0)
    c_vs_b = _contrast(strata, S2C, S2B)
    b_primary = [r for r in b_vs_b0 if r['horizon_s'] == scoring.PRIMARY_HORIZON_S]
    b_production = [r for r in b_vs_b0 if r['cell'] != 'saturated']
    b_raw_ni = all(r['raw_delivery_relative_delta'] >= scoring.RAW_DELIVERY_NI_MARGIN for r in b_primary)
    b_arrival_ni = all(r['mean_arrival_rate_delta'] >= scoring.ARRIVAL_COMPLIANCE_NI_MARGIN for r in b_production)
    b_kit_gain = mean(r['mean_kit_delta_jph'] for r in b_primary) > 0
    c_failures = {ref: [r for r in rows if any(r.get(k, 0.) < -1e-12 for k in
                   ('mean_kit_delta_jph', 'mean_raw_delivery_delta', 'mean_arrival_rate_delta'))]
                  for ref, rows in ((B0, c_vs_b0), (S2B, c_vs_b))}
    c_promoted = not any(c_failures.values())
    return dict(candidate=S2C if c_promoted else S2B if b_kit_gain and b_raw_ni and b_arrival_ni else B0,
                stage_2b_primary_kit_gain=b_kit_gain, stage_2b_raw_ni=b_raw_ni, stage_2b_arrival_ni=b_arrival_ni,
                stage_2c_promoted=c_promoted, stage_2c_failing_strata=c_failures,
                paired_contrasts={S2B: {B0: b_vs_b0}, S2C: {B0: c_vs_b0, S2B: c_vs_b}})


def _summary(rows, arms):
    summary = {}
    for arm in arms:
        panel = [r for r in rows if r['case']['arm'] == arm]
        saturated, production = {}, {}
        for h in HORIZONS:
            scores = [r['saturation'] for r in panel if r['saturation'] is not None and r['case']['horizon_s'] == h]
            saturated[str(h)] = dict(
                runs=len(scores), **{k: mean(r[k] for r in scores) for k in ('l2_kit_jph', 'l2_closed_jph',
                                                                           'total_unique_deliveries', 'chains_count')},
                median_starvation_ratio=median(r['starvation_ratio'] for r in scores),
                zero_delivery_od_runs=sum(0 in r['delivered_by_od'].values() for r in scores))
        for regime in ('R1', 'R3_Cal', 'R5_Cal'):
            scores = [r['production'] for r in panel if r['case']['cell'] == regime]
            if scores:
                production[regime] = dict(runs=len(scores), **{k: mean(r[k] for r in scores) for k in (
                    'within_3h_from_arrival_rate', 'within_3h_from_disassembly_rate', 'completed_wagons',
                    'restricted_turnaround_from_arrival_s')})
        summary[arm] = dict(saturated=saturated, production=production)
    return summary


def _stage_a(rows):
    comparison = _paired(rows, (B4, S2A))
    contrasts = _contrast(comparison, S2A, B4)
    workshop = [r for r in contrasts if r['scenario_id'] == 'Workshop-E' and r['shock'] == 'steady']
    witness = len(workshop) == len(HORIZONS) and all(
        all(d > 0 for d in r['kit_deltas_jph']) and all(d < 0 for d in r['raw_delivery_deltas']) for r in workshop)
    production_identical = all(by_arm[B4]['production'] == by_arm[S2A]['production']
                               for by_seed in comparison.values() for by_arm in by_seed.values()
                               if by_arm[B4]['production'] is not None)
    return dict(single_switch='hj_coopt.enable_chain_agv_dispatch',
                workshop_e_steady_paradox_replicated=witness, production_outcomes_identical=production_identical,
                paired_contrasts=contrasts)


def _chain_diagnosis(rows):
    result = {}
    for sid, arm in product(MAPS, (B0, B3)):
        panel = sorted((r for r in rows if r['case']['scenario_id'] == sid and r['case']['arm'] == arm
                        and r['case']['horizon_s'] == scoring.COMPATIBILITY_HORIZON_S
                        and r['case']['shock'] == 'steady'), key=lambda r: r['case']['seed'])
        attempts = Counter()
        for row in panel:
            attempts.update(row['chain_attempts'])
        result.setdefault(sid, {})[arm] = dict(chains_by_seed=[r['saturation']['chains_count'] for r in panel],
                                               **attempts)
    return dict(attempt_scope='1 h steady saturated cases', examined=result,
                b0_path='RFMarsEngine._finish_step contiguous delivery-cut chain, release_tail',
                b3_path='RFMarsEngine._try_guarded_chain contiguous delivery-cut chain, release_future',
                rejection_mechanism='Both paths require the full three-leg successor tour to start at the delivery cut. '
                'Existing lane and exclusive conflict reservations usually shift that start. Home dispatch runs T6 and '
                'may wait at staging. The legacy chain probe does not use SIPP retiming.',
                wp1_scope='The continuous-chaining result is from the small timed WP1 motif and its off-line reference.')


def assemble(stage_a, stage_b, stage_c, contract_hash, workers, elapsed):
    diagnostic = [r for r in stage_a if r['case']['scenario_id'] == 'unseen_comb_yard']
    a_dev = [r for r in stage_a if r['case']['scenario_id'] in MAPS]
    rows = sorted((*a_dev, *stage_b, *stage_c), key=lambda r: (_stratum(r['case']), r['case']['seed'], r['case']['arm']))
    dev = _paired(rows, ARMS)
    _paired(diagnostic, (B4, S2A))
    _bound_references(rows)
    _bound_references(diagnostic)
    totals = Counter()
    for row in (*rows, *diagnostic):
        totals.update(row['safety'])
    root = OUTPUT.parents[2]
    sources = (Path(__file__), Path(scoring.__file__), *(root / name for name in (
        'amr_sched/algorithms/hj_coopt.py', 'amr_sched/algorithms/fixed_layout_dispatch.py',
        'amr_sched/unified_runtime/rf_mars_engine.py', 'amr_sched/unified_runtime/fixed_layout_capacity.py',
        'amr_sched/unified_runtime/spatiotemporal_planner.py',
        'experiments/v2110_fixed_layout_cross_topo/run_p2_p3_fleet_sizing_and_ablation.py')))
    record = dict(schema='amr.v2120.wp2.kitting_balance.v1', run_id='v2120_wp2', workers=workers,
                  final_invocation_elapsed_s=elapsed,
                  protocol=dict(scoring_contract=scoring.CONTRACT_VERSION, scoring_sha256=contract_hash,
                                authority=A0, dev_seeds=DEV_SEEDS, saturated_maps=MAPS, saturated_fleet=20,
                                primary_horizon_s=scoring.PRIMARY_HORIZON_S,
                                compatibility_horizon_s=scoring.COMPATIBILITY_HORIZON_S,
                                production_horizon_s=PRODUCTION_HORIZON, production_followup_s=PRODUCTION_FOLLOWUP,
                                production_preset='M2-Ext', production_strata=PRODUCTION,
                                decision_scope='Descriptive paired development means. Stage 2C must preserve every '
                                'saturated and production stratum against both B0 and Stage 2B.',
                                raw_delivery_ni_margin=scoring.RAW_DELIVERY_NI_MARGIN,
                                arrival_compliance_ni_margin=scoring.ARRIVAL_COMPLIANCE_NI_MARGIN,
                                simultaneous_superiority='Requires simultaneous gains in kit JPH and arrival compliance '
                                'with raw-delivery superiority also reported separately. No confirmatory claim.',
                                saturated_exogenous_input='Same seeded starting offer queue and per-OD replenishment. '
                                'Shocks use the same reveal recipe. Corridor and carrier exposure resolve online. '
                                'Unmapped rush jobs are recorded in all-traffic totals outside recipe scoring.',
                                production_clock='Registered regime workload and shift calendar, 24 h observation plus '
                                '3 h follow-up with the original arrival cohort',
                                stage_order=['2A', '2B', '2C']),
                  source_sha256={p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest() for p in sources},
                  arm_options={arm: {**options(arm), 'hj_coopt': asdict(options(arm)['hj_coopt'])
                                     if options(arm)['hj_coopt'] else None} for arm in ARMS},
                  stage_2a=_stage_a(a_dev), chain_diagnosis=_chain_diagnosis(rows), decision=_decision(dev),
                  summary=_summary(rows, ARMS), runs=rows, safety_totals=dict(totals), bound_inversions=0,
                  v211_diagnostic_replication=dict(tuning_eligible=False, stage='2A', scenario_id='unseen_comb_yard',
                                                   comparison=_stage_a(diagnostic)['paired_contrasts'],
                                                   summary=_summary(diagnostic, (B4, S2A)), runs=diagnostic))
    record['content_sha256'] = digest(record)
    return record


def current_source_hashes(paths):
    root = OUTPUT.parents[2]
    return {name: sha256((root / name).read_text(encoding='utf-8').encode('utf-8')).hexdigest() for name in paths}


def reconcile_sources(workers):
    record = json.loads(OUTPUT.read_bytes())
    previous_digest = record.pop('content_sha256')
    if digest(record) != previous_digest:
        raise ValueError('WP2 historical artifact digest mismatch')
    old = {**record['source_sha256']}
    current = current_source_hashes(old)
    chosen = {}
    for row in (*record['runs'], *record['v211_diagnostic_replication']['runs']):
        case = row['case']
        if case['seed'] != DEV_SEEDS[0]:
            continue
        if (case['cell'] == 'saturated' and case['horizon_s'] == scoring.PRIMARY_HORIZON_S and
                case['scenario_id'] in ('Workshop-E', 'railway03_slp', 'unseen_comb_yard') and case['arm'] in (B0, B4, S2A)):
            chosen.setdefault((case['scenario_id'], case['arm']), row)
        if case['cell'] == 'R1' and case['arm'] == S2A:
            chosen.setdefault(('production', S2A), row)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        outcomes = pool.map(run_case, (row['case'] for row in chosen.values()))
        for prior, live in zip(chosen.values(), outcomes, strict=True):
            if live['saturation'] is not None:
                live_score = {k: v for k, v in live['saturation'].items() if k != 'l2_closed_formula'}
                prior_bounds = {k: v for k, v in prior['bounds'].items() if k != 'l1_kit'}
                equal = digest(live_score) == digest(prior['saturation']) and all(
                    abs(live['bounds'][k] - v) <= 1e-8 for k, v in prior_bounds.items())
            else:
                equal = live['production'] == prior['production']
            if not equal or any(live['safety'].values()) or not live['event_time_balance_ok']:
                raise ValueError(f'WP2 reconciliation differs for {prior["case"]}')
    scoring_path = Path(scoring.__file__).relative_to(OUTPUT.parents[2]).as_posix()
    record['source_reconciliation'] = dict(
        outcome='MATCHED', historical_scoring_sha256=record['protocol']['scoring_sha256'],
        current_scoring_sha256=current[scoring_path], current_scoring_contract=scoring.CONTRACT_VERSION,
        current_source_sha256=current, hash_encoding='lf_canonical_utf8',
        historical_artifact_sha256=record.get('source_reconciliation', {}).get('historical_artifact_sha256', previous_digest),
        changed_sources=sorted(name for name in old if old[name] != current[name]),
        rechecked_cases=[row['case'] for row in chosen.values()], l2_closed_formula=scoring.L2_CLOSED_FORMULA,
        note='Historical rows and original source hashes retain their run provenance. The rechecks cover '
             'saturated kit and closed scores, capacity bounds, and one production follow-up. Changes apply '
             'the finite RETURN and BOM bay preconditions, guarded speed parsing, opt-in A1_v2 wiring, '
             'and stricter scoring evidence validation.')
    record['content_sha256'] = digest(record)
    dump(OUTPUT, record)
    print(f'WP2 reconciliation: {len(chosen)} cases matched, {len(record["runs"])} historical development rows retained', flush=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, default=12, choices=range(8, 13))
    parser.add_argument('--through', choices=('A', 'B', 'C'), default='C')
    parser.add_argument('--reconcile-source-metadata', action='store_true')
    args = parser.parse_args()
    if args.reconcile_source_metadata:
        reconcile_sources(args.workers)
    else:
        study(args.workers, args.through)


def study(workers, through):
    contract_hash = sha256(Path(scoring.__file__).read_bytes()).hexdigest()
    checkpoints = Path(gettempdir()) / f'amr_v2120_wp2_{contract_hash[:16]}_{digest(str(OUTPUT.parent))[:12]}'
    checkpoints.mkdir(exist_ok=True)
    started = perf_counter()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        print(f'Stage 2A, contract {contract_hash}', flush=True)
        stage_a = _evaluate(pool, (*plan((B4, S2A)), *plan((B4, S2A), diagnostic=True)), checkpoints / 'A.jsonl')
        if through == 'A':
            return
        a_check = _stage_a([r for r in stage_a if r['case']['scenario_id'] in MAPS])
        print(f'Stage 2A Workshop-E witness {a_check["workshop_e_steady_paradox_replicated"]}', flush=True)
        print('Stage 2B', flush=True)
        stage_b = _evaluate(pool, plan((B0, B3, S2B)), checkpoints / 'B.jsonl')
        if through == 'B':
            return
        _paired([r for r in stage_a if r['case']['scenario_id'] in MAPS] + stage_b, (B0, B3, B4, S2A, S2B))
        print('Stage 2C', flush=True)
        stage_c = _evaluate(pool, plan((S2C,)), checkpoints / 'C.jsonl')
    result = assemble(stage_a, stage_b, stage_c, contract_hash, workers, perf_counter() - started)
    pilot_file = checkpoints / 'B_pilot.jsonl'
    if pilot_file.exists():
        pilot = [json.loads(line) for line in pilot_file.read_text(encoding='utf-8').splitlines()]
        result['stage_2b_pilot'] = dict(matching='HJ greedy matching with the bounded scores',
                                        disposition='Retained DETA aged FIFO for scored Stage 2B dispatch',
                                        summary=_summary(pilot, (S2B,)), runs=pilot)
        result['content_sha256'] = digest({k: v for k, v in result.items() if k != 'content_sha256'})
    dump(OUTPUT, result)
    print(f'{len(result["runs"])} dev runs and {len(result["v211_diagnostic_replication"]["runs"])} diagnostic runs', flush=True)


if __name__ == '__main__':
    main()
