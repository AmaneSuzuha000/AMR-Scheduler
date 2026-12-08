"""Run frozen T0, T3 and T6 planners on paired, replenishing OD backlogs."""

from __future__ import annotations

from argparse import ArgumentParser
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from itertools import product
import json
from math import ceil
from pathlib import Path
from random import Random
from time import perf_counter

from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS
from amr_sched.rf_mars.kitting_dag import Workload
from amr_sched.rf_mars.schema import BRANCHES
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.fixed_layout_capacity import (
    CHAIN, RETURN, UNIFORM, FixedLayoutCapacityAnalyzer, ODDemand,
)
from amr_sched.unified_runtime.map_maturity import certify_map_maturity
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine
from amr_sched.unified_runtime.scenario_loader import get_scenario_catalog, load_scenario
from amr_sched.unified_runtime.spatiotemporal_planner import T0, T3, T6
from experiments.v280_high_concurrency_traffic.saturated_traffic_benchmark import SaturatedEngine, metrics

OUTPUT = Path(__file__).with_name('p4_baseline_capacity_diagnostic.json')
SEEDS = (10021, 10022, 10023)
PLANNERS = (T0, T3, T6)
HORIZON = 3600
NAVIGATION_SCOPE = 'MV2_NAVIGATION_DIAGNOSTIC'
FLEETS = {
    'railway01': (2,), 'railway03_slp': (20,), 'MAP01_v2': (20, 100),
    'Workshop-B': (20,), 'Workshop-E': (20, 100), 'Workshop-F': (20, 100),
    'ring': (4,), 'grid': (4,), 'hub': (4,),
}
# These cross-map traffic probes use equal offers per explicitly declared OD.
# Each pair in the small-map panel is offered in both directions.
_SMALL_MAP_ODS = {
    'railway01': (('D_DISASSEMBLY', 'D_BRAKE'), ('D_STORE', 'D_WHEELSET')),
    'railway02': (('D_TEARDOWN_1', 'D_PRESS_IN'), ('D_INSPECTION_0', 'D_STORAGE')),
    **dict.fromkeys(('ring', 'grid', 'hub'), (('n0', 'n3'), ('n1', 'n4'))),
}


def _small_map_demand(sid):
    return tuple(ODDemand(a, b, component='brake_valve')
                 for u, v in _SMALL_MAP_ODS[sid] for a, b in ((u, v), (v, u)))


def _demand(engine):
    sid = engine.scenario_id
    if sid in _SMALL_MAP_ODS:
        return _small_map_demand(sid)
    facilities = engine.topology.facilities
    return tuple(ODDemand(facilities[a], facilities[b], component=c) for c in BRANCHES
                 for a, b in (('disassembly', c), (c, 'assembly')))


class _Probe(SaturatedEngine):
    """Adapt the unchanged saturated dispatch loop to the published OD contract."""

    def __init__(self, spec, fleet, planner, seed):
        self.scenario_id = spec.scenario_id
        RFMarsEngine.__init__(self, spec, Workload(()), RunConfig(seed=seed, fleet_size=fleet, horizon_s=HORIZON),
                              traffic_planner_mode=planner, traffic_audit=True, traffic_native=False,
                              fleet_model='non_nested_5class', preserve_legacy_t0_timing=False)
        self.demand = _demand(self)
        rng = Random(seed)
        self.od_groups = {}
        for index, d in enumerate(self.demand):
            vehicles = {a.vehicle for a in self.agents if a.vehicle.permits(d.component, PAYLOAD_UNITS[d.component])}
            pairs = [(d.component, a, b) for a, b in product(d.sources, d.targets) if any(
                self.router.path(c, a, b) is not None for c in vehicles)]
            if not pairs:
                raise ValueError(f'{spec.scenario_id} requires unsupported benchmark OD {d}')
            # Pair same-row/nearby alternatives where possible. The bounds
            # explicitly allow all interchangeable docks in a business OD.
            pairs.sort(key=lambda od: min((t for c in vehicles if (t := self.router.distance(c, od[1], od[2]))
                                          is not None), default=float('inf')))
            selected = pairs[:min(len(pairs), 4)]
            rng.shuffle(selected)
            self.od_groups.update((od, index) for od in selected)
        self.od = list(self.od_groups)
        rng.shuffle(self.od)
        self.od_by_job = {}
        self.od_depth = max(2, ceil(fleet / len(self.od)))
        for _ in range(self.od_depth):
            for od in self.od:
                self._offer(od)


def _baseline_runtime(sid, fleet):
    spec = load_scenario(sid)
    return spec, _Probe(spec, fleet, T0, SEEDS[0])


def _capacity(sid, fleet):
    spec, engine = _baseline_runtime(sid, fleet)
    analyzer = FixedLayoutCapacityAnalyzer()
    started = perf_counter()
    reports = {mode: analyzer.analyze(spec, runtime=engine, demand_profile=UNIFORM, od_demands=engine.demand,
                                     chaining_mode=mode).to_dict() for mode in (RETURN, CHAIN)}
    elapsed = perf_counter() - started
    if elapsed >= 1.0:
        raise AssertionError(f'{sid} fleet {fleet} two-mode diagnostic exceeded 1 s ({elapsed:.6f} s)')
    if not all(row['feasible'] for row in reports.values()):
        raise AssertionError(f'Infeasible diagnostic scope for {sid}, fleet {fleet}')
    for report in reports.values():
        report['scope']['authority_level'] = engine.authority_scope
    overflow = engine._parking_audit['overflow_vehicles']
    return dict(scenario_id=sid, fleet=fleet, computation_s=elapsed, od_demands=[
        dict(component=d.component, sources=list(d.sources), targets=list(d.targets), weight=d.weight) for d in engine.demand],
        parking=dict(engine._parking_audit),
        parking_scope='runtime_projected_overflow' if overflow else 'authored_parking_capacity', scopes=reports)


def _navigation_capacity():
    spec = load_scenario('railway02')
    maturity = certify_map_maturity(spec)
    report = FixedLayoutCapacityAnalyzer().analyze(
        spec, fleet_size=1, demand_profile=UNIFORM, od_demands=_small_map_demand(spec.scenario_id), chaining_mode=CHAIN)
    u1, u2 = report.u1_structural_cut_jph, report.u2_strengthened_math_ub_jph
    if maturity.authored_parking_slots or not report.feasible or not u1 + 1e-9 >= u2 > 0:
        raise AssertionError('Invalid railway02 navigation capacity')
    return dict(scenario_id=spec.scenario_id, maturity=maturity.level.name, scope=NAVIGATION_SCOPE,
                navigation_vehicles=1, resident_fleet=0, authored_berths=0, overflow_berths=0,
                authored_parking_gap='No authored resident fleet parking', u1=u1, u2=u2,
                unreachable_od_pairs=report.unreachable_od_pairs)


def _probe(case):
    sid, fleet, planner, seed = case
    spec = load_scenario(sid)
    engine = _Probe(spec, fleet, planner, seed)
    engine._settle()
    engine._advance_to(HORIZON)
    raw = metrics(engine)
    closed = Counter(engine.od_groups[engine.od_by_job[jid]] for _, milestone, jid, *_ in engine.event_log
                     if milestone == 'home' and engine.jobs[jid].delivered_s is not None)
    counts = [closed[i] for i in range(len(engine.demand))]
    matched = min(counts) * len(counts)
    if sum(counts) > raw['completed_transports']:
        raise AssertionError(f'Closed tours exceed deliveries in {case}')
    wait = defaultdict(float)
    for row in engine.event_time_accounting()['selected_plan_incremental_shift_s']:
        wait[row['resource']] += row['seconds']
    jobs_active = sum(a.job is not None and a.job.delivered_s is None for a in engine.agents)
    assignment_count = sum(j.assigned_s is not None for j in engine.jobs)
    if (assignment_count != raw['completed_transports'] + jobs_active or
            len(engine.pending) + assignment_count != len(engine.jobs) or not raw['event_time_balance_ok']):
        raise AssertionError(f'Event or transport conservation failed in {case}')
    return dict(scenario_id=sid, fleet=fleet, planner=planner, seed=seed, horizon_s=HORIZON,
                l2_online_jph=matched * 3600 / HORIZON, completed_transports=raw['completed_transports'],
                raw_delivery_jph=raw['jobs_per_hour'], complete_tours_by_od=counts,
                mean_traveling=raw['mean_traveling'], peak_traveling=raw['peak_traveling'],
                reservation_wait_share=raw['reservation_wait_share'],
                leading_observed_wait_resource=max(wait, key=wait.get) if wait else None,
                reservation_backend=engine.backend, collisions=raw['collisions'], deadlocks=raw['deadlocks'],
                headway_violations=raw['headway_violations'], exclusive_violations=engine.exclusive_violations)


def run_diagnostic(workers=1):
    # Analyze serially so wall-clock timing measures per-map work in isolation.
    maturity = {row['scenario_id']: certify_map_maturity(load_scenario(row['scenario_id'])).to_dict()
                for row in get_scenario_catalog()}
    capacity = [_capacity(sid, fleet) for sid, fleets in FLEETS.items() for fleet in fleets]
    indexed = {(r['scenario_id'], r['fleet']): r for r in capacity}
    plan = [(sid, fleet, planner, seed) for sid, fleets in FLEETS.items()
            for fleet, planner, seed in product(fleets, PLANNERS, SEEDS)]
    if workers == 1:
        runs = list(map(_probe, plan))
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            runs = list(pool.map(_probe, plan))
    summary = []
    references = {}
    for row in runs:
        if any(row[k] for k in ('collisions', 'deadlocks', 'headway_violations', 'exclusive_violations')):
            raise ValueError(f'Unsafe baseline probe: {row}')
        key = row['scenario_id'], row['fleet']
        references[key] = max(references.get(key, 0), row['l2_online_jph'])
    for row in runs:
        scenarios = indexed[row['scenario_id'], row['fleet']]['scopes']
        row['bounds'] = {}
        l1 = references[row['scenario_id'], row['fleet']]
        for mode, bound in scenarios.items():
            u1, u2, l2 = bound['u1_structural_cut_jph'], bound['u2_strengthened_math_ub_jph'], row['l2_online_jph']
            if not (u1 + 1e-9 >= u2 and u2 + 1e-9 >= l1 >= l2):
                raise AssertionError(f'Bound inversion: {row["scenario_id"]}, {row["planner"]}, {mode}: {u1}, {u2}, {l2}')
            row['bounds'][mode] = dict(u1=u1, u2=u2, l1=l1, l2=l2,
                                       unreachable_od_pairs=bound['unreachable_od_pairs'], relative_optimality_gap=(u2 - l2) / u2,
                                       binding_choke=bound['binding_choke'])
    for key, cell in indexed.items():
        sid, fleet = key
        winner = max((r for r in runs if (r['scenario_id'], r['fleet']) == key),
                     key=lambda r: (r['l2_online_jph'], r['raw_delivery_jph']))
        for report in cell['scopes'].values():
            report['l1_feasible_ref_jph'] = references[key]
        summary.append(dict(scenario_id=sid, fleet=fleet, maturity=maturity[sid]['level'],
                            planner=winner['planner'], seed=winner['seed'], l2_online_jph=winner['l2_online_jph'],
                            raw_delivery_jph=winner['raw_delivery_jph'], scopes=winner['bounds']))
    record = dict(schema='amr.v2110.p4.baseline_capacity.v1', run_id='v2110_p0_p1_p4',
                  protocol=dict(seeds=SEEDS, planners=PLANNERS, horizon_s=HORIZON, fleets=FLEETS,
                                probe_chaining_mode=RETURN, planner_native_candidate=False,
                                l2_definition='Whole equal-OD batches of closed tours observed within the window',
                                chaining_comparison='Return-to-parking tours are feasible in the broader chaining-legal scope',
                                raw_delivery_definition='All deliveries, including partial OD batches and unclosed tours',
                                summary_selection='Highest L2 per fleet and map, ties by raw deliveries then run order'),
                  maturity=maturity, capacity=capacity, runs=runs, summary=summary,
                  navigation=_navigation_capacity(), bound_inversions=0)
    serialized = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    record['content_sha256'] = sha256(serialized.encode()).hexdigest()
    return record


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, default=1)
    args = parser.parse_args()
    record = run_diagnostic(workers=args.workers)
    OUTPUT.write_bytes((json.dumps(record, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode())
    print(f'{len(record["runs"])} probes, {record["bound_inversions"]} bound inversions, '
          f'maximum two-mode analysis {max(r["computation_s"] for r in record["capacity"]):.6f} s')


if __name__ == '__main__':
    main()
