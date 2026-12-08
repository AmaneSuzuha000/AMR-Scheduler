"""Paired Plan v21 WP3 development study with a separate v2.11 diagnostic audit."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
from itertools import product
from math import ceil
from pathlib import Path
from random import Random
from statistics import mean
from time import perf_counter

from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS
from amr_sched.rf_mars.kitting_dag import Workload
from amr_sched.rf_mars.schema import BRANCHES
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.rf_mars.topologies import SCENARIOS, build_topology
from amr_sched.unified_runtime.fixed_layout_capacity import CHAIN, UNIFORM, FixedLayoutCapacityAnalyzer, ODDemand, _Network
from amr_sched.unified_runtime.map_maturity import dock_ids
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine, _scenario_topology
from amr_sched.unified_runtime.topology_policy_selector import (
    A0, A1, B0, B4_FAIR, FALSIFICATION_TABLE, adjudicate_falsification_table, select_fixed_layout_policy,
)
from amr_sched.unified_runtime.traffic_org_a1 import (
    OVERLAY, _DemandPaths, _authored_capacity_spec, _v2_profiles, organize_traffic, organize_traffic_v2,
)
from experiments.v2110_fixed_layout_cross_topo.run_p2_p3_fleet_sizing_and_ablation import (
    DEV_SEEDS, FLEETS, MAPS, FixedLayoutProbe, _install, _live, _navigation, _observations,
    arm_options, demands_for, digest, dump, make_case, scenario,
)
from experiments.v2110_fixed_layout_cross_topo.run_p4_baseline_capacity_diagnostic import _small_map_demand
from . import scoring_contract as scoring
from .run_wp2_kitting_balance_ablation import S2A, _inputs, options as wp2_options
from .wp4_blind_protocol import MAX_OFFER_PAIRS_PER_OD, MIN_OFFER_DEPTH, stage1_selector_registration

OUTPUT = Path(__file__).with_name('wp3_topology_selector_dev.json')
RUN_ID = 'v2120_wp3'
HORIZONS = (scoring.COMPATIBILITY_HORIZON_S, scoring.PRIMARY_HORIZON_S)
ALWAYS, UNGATED, FAIR, SELECTOR = ARMS = ('Always_B0', 'Ungated_A1_v1', 'A0_B4_Fair', 'Frozen_Selector')
UNGATED_V2 = 'Ungated_A1_v2'
B4_V211 = 'B4_v211'


def declared_demand(spec, fleet):
    sid = spec.scenario_id
    if sid in ('railway01', 'railway02'):
        return _small_map_demand(sid)
    topology = (build_topology(sid) if sid in SCENARIOS else
                _scenario_topology(spec, fleet, fixed_layout_contract=True, physical_feedback=True)[0])
    sites = topology.facilities
    return tuple(ODDemand(sites[a], sites[b], component=c) for c in BRANCHES
                 for a, b in (('disassembly', c), (c, 'assembly')))


def engine_options(authority, a1_mode, arm, *, enforce_a1_v2_gates=True):
    if arm == B4_FAIR:
        options = wp2_options(S2A)
        options.update(authority_level=authority, enable_a1_traffic_org=authority == A1)
    else:
        options = arm_options(authority, 'B4' if arm == B4_V211 else arm)
    if a1_mode:
        options['a1_mode'] = a1_mode
    if a1_mode == 'v2':
        options['enforce_a1_v2_gates'] = enforce_a1_v2_gates
    return options


class WP3Probe(FixedLayoutProbe):
    """Exercise the frozen WP2 replenishing workload under the selected authority."""

    def __init__(self, spec, case, demands):
        self.scenario_id = spec.scenario_id
        self.od_groups, self.od_by_job = {}, {}
        config = RunConfig(seed=case['seed'], fleet_size=case['fleet'], horizon_s=case['horizon_s'])
        RFMarsEngine.__init__(self, spec, Workload(()), config, physical_feedback=case['physical_feedback'],
                              fleet_model='non_nested_5class', od_demands=demands,
                              **engine_options(case['authority'], case['a1_mode'], case['dispatch_arm'],
                                               enforce_a1_v2_gates=case.get('enforce_a1_v2_gates', True)))
        if spec.asset_origin != 'CUSTOM_UPLOAD' and demands_for(self) != demands:
            raise ValueError('Analytical and live OD declarations differ')
        self.demand = demands
        nodes = self.topology.nodes
        for index, demand in enumerate(demands):
            pairs = [(demand.component, a, b) for a, b in product(demand.sources, demand.targets) if a != b]
            pairs.sort(key=lambda od: ((nodes[od[1]].x - nodes[od[2]].x) ** 2
                                       + (nodes[od[1]].y - nodes[od[2]].y) ** 2, od))
            if not pairs or not any(agent.vehicle.permits(demand.component, PAYLOAD_UNITS[demand.component]) and
                                    self.router.path(agent.vehicle, pairs[0][1], pairs[0][2]) is not None
                                    for agent in self.agents):
                raise ValueError(f'{spec.scenario_id}: no supported route for {demand}')
            for od in pairs[:MAX_OFFER_PAIRS_PER_OD]:
                self.od_groups[od] = index
        self.offers = sorted(self.od_groups)
        Random(case['seed']).shuffle(self.offers)
        self.offer_depth = max(MIN_OFFER_DEPTH, ceil(config.fleet_size / len(self.offers)))
        for _ in range(self.offer_depth):
            for od in self.offers:
                self._offer(od)


def _policy(arm, recommendation):
    return {ALWAYS: (A0, None, B0), UNGATED: (A1, 'v1', B0), FAIR: (A0, None, B4_FAIR),
            SELECTOR: (recommendation.authority_level, recommendation.a1_mode, recommendation.arm_id)}[arm]


def _run(case, demands, expected_disabled, *, spec=None):
    spec = spec if spec is not None else scenario(case['scenario_id'])
    if case['cell'] == 'navigation':
        row = _navigation(spec, case)
        if any(row['safety'].values()):
            raise ValueError(f'Navigation violation: {row["safety"]}')
        return dict(case=case, **row, saturation=None, authority_bypasses=0)

    engine = WP3Probe(spec, case, demands)
    actual = engine._fixed_layout_spec.runtime_bundle.get(OVERLAY, {}).get('disabled_arcs', ())
    org = engine._traffic_organization
    if engine.authority_level != case['authority'] or bool(org) != (case['authority'] == A1) or (
            org and (not org.audit.allowed or org.audit.authority_level != A1)):
        raise ValueError('Live authority audit disagrees with the registered policy')
    if case['a1_mode'] == 'v2' and tuple(actual) != tuple(expected_disabled):
        raise ValueError('Live A1_v2 overlay disagrees with the frozen recommendation')
    shield = _live(engine, case['physical_feedback'])
    demand_sha256 = _inputs(engine, case, engine.offers * engine.offer_depth)
    trace = _install(engine, case)
    engine._settle()
    engine._advance_to(case['horizon_s'])
    row = _observations(engine, shield, trace)
    groups = {job: engine.od_groups[od] for job, od in engine.od_by_job.items()}
    ratios = {i: int(d.weight) for i, d in enumerate(demands)}
    score = scoring.score_saturated_run(engine.jobs, groups, ratios, engine.event_log, engine.now,
                                         reservation_wait_s=row['reservation_wait_s'], deadhead_s=row['deadhead_s'])
    report = FixedLayoutCapacityAnalyzer().analyze(
        engine._fixed_layout_spec, runtime=engine, authority_level=engine.authority_level,
        demand_profile=UNIFORM, od_demands=demands, chaining_mode=CHAIN, finite_horizon_s=engine.now,
        online_throughput=score['l2_kit_jph'])
    bounds = dict(u1=report.u1_structural_cut_jph, u2=report.u2_strengthened_math_ub_jph,
                  u_tight=report.decomposition.u_tight_jph, l2_kit=score['l2_kit_jph'], l2_closed=score['l2_closed_jph'])
    if not report.feasible or not (bounds['u1'] + 1e-9 >= bounds['u2'] and
                                   bounds['u_tight'] + 1e-9 >= bounds['l2_kit'] >= bounds['l2_closed']):
        raise ValueError(f'Infeasible capacity scope or bound inversion: {bounds}')
    if any(row['safety'].values()) or not row['event_time_balance_ok']:
        raise ValueError(f'Safety or event-time conservation failure: {row["safety"]}')
    return dict(case=case, **row, saturation=score, bounds=bounds, disabled_arcs=actual,
                authority_bypasses=0, demand_sha256=demand_sha256, reservation_backend=engine.backend)


def _case_jobs(recommendations, demands):
    for horizon, sid, seed, arm in product(reversed(HORIZONS), MAPS, DEV_SEEDS, ARMS):
        fleet = FLEETS[sid]
        if not fleet and arm not in (ALWAYS, SELECTOR):
            continue
        rec = recommendations[sid]
        authority, a1_mode, dispatch = _policy(arm, rec)
        case = make_case(sid, fleet, authority, B0, seed, 'saturated' if fleet else 'navigation', horizon=horizon)
        case.update(arm=arm, a1_mode=a1_mode, dispatch_arm=dispatch)
        yield case, demands[sid], rec.features.a1_v2_disabled_arcs


def _summarize(rows):
    panels = defaultdict(dict)
    for row in rows:
        case = row['case']
        panels[case['scenario_id'], case['horizon_s'], case['seed']][case['arm']] = row
    summary = {}
    for sid, horizon in product(MAPS, HORIZONS):
        pairs = [panels[sid, horizon, seed] for seed in DEV_SEEDS]
        present = tuple(pairs[0])
        expected = set(ARMS if FLEETS[sid] else (ALWAYS, SELECTOR))
        if any(set(panel) != expected or len({r['demand_sha256'] for r in panel.values()}) != 1 for panel in pairs):
            raise ValueError(f'Unpaired development inputs for {sid} at {horizon}s')
        by_arm = {}
        for arm in sorted(present):
            panel = [p[arm] for p in pairs]
            scores = [r['saturation'] for r in panel if r['saturation'] is not None]
            by_arm[arm] = dict(runs=len(panel), reservation_wait_s=mean(r['reservation_wait_s'] for r in panel),
                               l2_kit_jph=mean(s['l2_kit_jph'] for s in scores) if scores else None,
                               raw_deliveries=mean(r['completed_transports'] for r in panel),
                               starvation_ratio=mean(s['starvation_ratio'] for s in scores) if scores else None)
        contrasts = {arm: dict(
            l2_kit_delta_jph=[p[arm]['saturation']['l2_kit_jph'] - p[ALWAYS]['saturation']['l2_kit_jph'] for p in pairs],
            reservation_wait_delta_s=[p[arm]['reservation_wait_s'] - p[ALWAYS]['reservation_wait_s'] for p in pairs],
            raw_delivery_relative_delta=(by_arm[arm]['raw_deliveries'] / by_arm[ALWAYS]['raw_deliveries'] - 1
                                         if by_arm[ALWAYS]['raw_deliveries'] else None))
            for arm in (UNGATED, FAIR, SELECTOR) if FLEETS[sid]}
        summary.setdefault(sid, {})[str(horizon)] = dict(arms=by_arm, paired_vs_always_b0=contrasts,
                                                       unavailable_arms=tuple(a for a in ARMS if a not in expected))
    return summary


def diagnostic_audit():
    audit = {}
    for sid in ('unseen_u_depot', 'unseen_comb_yard'):
        spec = scenario(sid)
        docks = dock_ids(spec)
        demand = tuple(ODDemand(a, b, component='brake_valve') for a, b in zip(docks, docks[1:] + docks[:1]))
        rec = select_fixed_layout_policy(spec, od_demands=demand, fleet_size=20)
        legacy = organize_traffic(spec)
        profiles = _v2_profiles(spec)
        paths = _DemandPaths(spec, demand, profiles, _Network(_authored_capacity_spec(spec), profiles, None), CHAIN)
        before = paths.measure(set())
        after = paths.measure(set(legacy.spec.runtime_bundle.get(OVERLAY, {}).get('disabled_arcs', ())))
        stretch = paths.stretch(before, after)
        audit[sid] = dict(recommendation=asdict(rec), declared_od_recipe=[asdict(d) for d in demand],
                          ungated_a1_v1={**stretch, **legacy.telemetry()},
                          ungated_a1_v2=organize_traffic_v2(spec, od_demands=demand, fleet_size=20,
                              enforce_choke_and_stretch_gates=False).telemetry())
        if sid == 'unseen_u_depot':
            audit[sid]['requested_stretch_reference'] = dict(value=1.206, reproduced=round(stretch['demand_mean_stretch'], 3) == 1.206)
    return dict(scope='Retrospective v2.11 maps for diagnostic verification after selector registration', maps=audit)


def _falsification_jobs(recommendations, demands):
    """Schedule 4 h contrasts requiring arms beyond the original development panel."""
    horizon = scoring.PRIMARY_HORIZON_S
    for sid, rec in recommendations.items():
        treatments = []
        if FALSIFICATION_TABLE[2].rule_id in rec.falsification_rule_ids:
            treatments.append((B4_V211, rec.authority_level, rec.a1_mode, B4_V211, True, rec.features.a1_v2_disabled_arcs))
            if rec.authority_level == A1:
                treatments.append(('matched_authority_B0', A1, 'v2', B0, True, rec.features.a1_v2_disabled_arcs))
        if FALSIFICATION_TABLE[1].rule_id in rec.falsification_rule_ids:
            ungated = organize_traffic_v2(scenario(sid), od_demands=demands[sid], fleet_size=FLEETS[sid],
                                          enforce_choke_and_stretch_gates=False)
            disabled = ungated.spec.runtime_bundle.get(OVERLAY, {}).get('disabled_arcs', ())
            treatments.extend((
                ('matched_dispatch_Ungated_A1_v1', A1, 'v1', rec.arm_id, True, ()),
                ('matched_dispatch_Ungated_A1_v2', A1, 'v2', rec.arm_id, False, disabled),
            ))
        for (label, authority, mode, dispatch, gates, expected), seed in product(treatments, DEV_SEEDS):
            case = make_case(sid, FLEETS[sid], authority, B0, seed, 'saturated', horizon=horizon)
            case.update(arm=label, a1_mode=mode, dispatch_arm=dispatch, enforce_a1_v2_gates=gates)
            yield case, demands[sid], expected


def _adjudication(rows, recommendations):
    def metrics(row):
        score = row['saturation']
        return dict(l2_kit_jph=score['l2_kit_jph'], raw_deliveries=score['total_unique_deliveries'],
                    reservation_wait_s=row['reservation_wait_s'], starvation_ratio=score['starvation_ratio'],
                    starved_od_ids=tuple(od for od, count in score['delivered_by_od'].items() if count == 0))

    by_arm = {(c['scenario_id'], c['seed'], c['arm']): row for row in rows
              if (c := row['case'])['horizon_s'] == scoring.PRIMARY_HORIZON_S and row['saturation'] is not None}
    summaries = {sid: dict(falsification_rule_ids=rec.falsification_rule_ids, a1_v2_admitted=rec.features.a1_v2_admitted)
                 for sid, rec in recommendations.items()}
    contrasts = []
    for sid, rec in recommendations.items():
        labels = []
        if FALSIFICATION_TABLE[0].rule_id in rec.falsification_rule_ids:
            labels.append((SELECTOR, 'matched_dispatch_A0', SELECTOR, FAIR if rec.arm_id == B4_FAIR else ALWAYS))
        if FALSIFICATION_TABLE[1].rule_id in rec.falsification_rule_ids:
            labels.extend(((UNGATED, SELECTOR, 'matched_dispatch_Ungated_A1_v1', SELECTOR),
                           (UNGATED_V2, SELECTOR, 'matched_dispatch_Ungated_A1_v2', SELECTOR)))
        if FALSIFICATION_TABLE[2].rule_id in rec.falsification_rule_ids:
            labels.extend(((B4_FAIR, B0, SELECTOR, 'matched_authority_B0' if rec.authority_level == A1 else ALWAYS),
                           (B4_FAIR, B4_V211, SELECTOR, B4_V211)))
        for arm, ref, left, right in labels:
            pairs = []
            for seed in DEV_SEEDS:
                a, b = by_arm.get((sid, seed, left)), by_arm.get((sid, seed, right))
                if a is not None and b is not None:
                    if any(a[key] != b[key] for key in ('demand_sha256', 'disturbance_sha256')):
                        raise ValueError(f'Unpaired falsification contrast for {sid}, {seed}, {arm}, {ref}')
                    pairs.append(dict(seed=seed, arm=metrics(a), reference=metrics(b)))
            contrasts.append(dict(scenario_id=sid, horizon_s=scoring.PRIMARY_HORIZON_S, arm=arm,
                                  reference_arm=ref, pairs=pairs))
    return dict(scope='Development inputs only', map_summaries=summaries, paired_contrasts=contrasts,
                results=adjudicate_falsification_table(contrasts, summaries))


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, default=8)
    args = parser.parse_args(argv)
    if args.workers < 1:
        parser.error('--workers must be positive')
    started = perf_counter()
    registration = stage1_selector_registration()
    demands = {sid: declared_demand(scenario(sid), FLEETS[sid]) for sid in MAPS}
    recommendations = {sid: select_fixed_layout_policy(scenario(sid), od_demands=demands[sid], fleet_size=FLEETS[sid])
                       for sid in MAPS}
    core = tuple(_case_jobs(recommendations, demands))
    jobs = (*core, *_falsification_jobs(recommendations, demands))
    rows, supplemental = [], []
    completed = 0
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(_run, *job): job[0] for job in jobs}
        for future in as_completed(futures):
            try:
                row = future.result()
                (rows if row['case']['arm'] in ARMS else supplemental).append(row)
            except Exception as exc:
                raise RuntimeError(f'Failed case {futures[future]}') from exc
            completed += 1
            if completed % 12 == 0:
                print(f'WP3 dev {completed}/{len(jobs)} runs', flush=True)
    rows.sort(key=lambda r: tuple(r['case'][k] for k in ('scenario_id', 'horizon_s', 'seed', 'arm')))
    summary = _summarize(rows)
    safety = Counter()
    supplemental.sort(key=lambda r: tuple(r['case'][k] for k in ('scenario_id', 'seed', 'arm')))
    for row in (*rows, *supplemental):
        safety.update(row['safety'])
    data = dict(schema='v2120_wp3_topology_selector_dev_v1', run_id=RUN_ID, workers=args.workers,
                protocol=dict(maps=MAPS, fleet_by_map=FLEETS, seeds=DEV_SEEDS, horizons_s=HORIZONS, shock='steady',
                              arms=ARMS, selector_registration=registration,
                              declared_od_recipes={sid: [asdict(d) for d in ds] for sid, ds in demands.items()},
                              rail_navigation_scope='railway02 uses a guarded navigation probe with zero resident fleet'),
                recommendations={sid: asdict(rec) for sid, rec in recommendations.items()},
                summary=summary, runs=rows, falsification_supplemental_runs=supplemental,
                falsification_adjudication=_adjudication((*rows, *supplemental), recommendations), safety_totals=dict(safety),
                authority_bypasses=sum(r['authority_bypasses'] for r in (*rows, *supplemental)), bound_inversions=0,
                v211_diagnostic_audit=diagnostic_audit(), elapsed_s=perf_counter() - started)
    data['content_sha256'] = digest(data)
    dump(OUTPUT, data)
    print(f'{OUTPUT.name}: {len(rows)} core runs, {len(supplemental)} supplemental runs, {sum(safety.values())} violations, 0 bound inversions', flush=True)


if __name__ == '__main__':
    main()
