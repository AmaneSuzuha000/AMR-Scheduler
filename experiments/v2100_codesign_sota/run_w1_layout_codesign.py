"""Run paired fixed-G3 traffic, production, and CAPEX experiments."""

from __future__ import annotations

from argparse import ArgumentParser
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from functools import lru_cache
from itertools import product
import json
from math import ceil
import os
from pathlib import Path
from random import Random
from statistics import mean

for _var in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ[_var] = '1'
os.environ['PYTHONUTF8'] = '1'

from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS
from amr_sched.rf_mars.kitting_dag import Workload
from amr_sched.rf_mars.schema import BRANCHES
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.layout_codesign import CODESIGN_LEVELS, build_codesign_layout
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine
from amr_sched.unified_runtime.scenario_loader import ScenarioSpec, load_scenario
from amr_sched.unified_runtime.session import UnifiedSession
from amr_sched.unified_runtime.shift_takt import ShiftCalendar
from amr_sched.unified_runtime.six_graph_validator import validate_scenario
from amr_sched.unified_runtime.spatiotemporal_planner import T0, T3, T6
from experiments.v260_integrated_prod_logistics.regimes import REGIMES as ORIGINAL_REGIMES, GreedyRegistry, build_workload
from experiments.v260_integrated_prod_logistics.run_p7_blind_confirmation import adjust_holm, signed_rank
from experiments.v280_high_concurrency_traffic.mission_b_runtime import REGIMES, SAFETY, common_metrics, digest
from experiments.v280_high_concurrency_traffic.saturated_traffic_benchmark import (
    SaturatedEngine as _FrozenSaturatedEngine, metrics,
)

RUN_ID = 'v2100_w1_codesign'
SEEDS = tuple(range(10041, 10046))
FLEETS = (40, 70, 100)
PRODUCTION_REGIMES = ('R1', 'R3_Cal', 'R5_Cal')
SATURATED_HORIZON = 7200
OUTPUT = Path(__file__).with_name('w1_layout_codesign.json')
TRAFFIC_METRICS = ('jobs_per_hour', 'reservation_wait_share', 'mean_traveling', 'peak_traveling')
PRODUCTION_METRICS = (*TRAFFIC_METRICS, 'wagon_completions', 'within_3h_from_arrival_ratio',
                      'within_3h_from_disassembly_ratio', 'restricted_turnaround_from_arrival_s',
                      'deadhead_per_completed_wagon_s')


class SaturatedEngine(_FrozenSaturatedEngine):
    """Use the frozen saturated offer/dispatch logic with an in-memory scenario."""

    def __init__(self, seed, n, horizon, mode, *, native=True, scenario='railway03_slp'):
        if not isinstance(scenario, ScenarioSpec):
            super().__init__(seed, n, horizon, mode, native=native, scenario=scenario)
            return
        self.spec = scenario
        RFMarsEngine.__init__(
            self, scenario, Workload(()), RunConfig(seed=seed, fleet_size=n, horizon_s=horizon),
            traffic_planner_mode=mode, traffic_audit=True, traffic_native=native,
            fleet_model='non_nested_5class', parking_design_fleet_size=100,
            preserve_legacy_t0_timing=False,
        )
        self.demand = tuple((component, a, b) for component in BRANCHES for a, b in (
            ('disassembly', component), (component, 'assembly'),
        ))
        self.od = []
        for component, a, b in self.demand:
            for source, target in product(self.topology.facilities[a], self.topology.facilities[b]):
                if source != target and any(agent.vehicle.permits(component, PAYLOAD_UNITS[component])
                        and self.router.path(agent.vehicle, source, target) is not None for agent in self.agents):
                    self.od.append((component, source, target))
        if len(self.od) != len(self.demand):
            raise ValueError('The saturated layout does not support the full paired OD mix')
        Random(seed).shuffle(self.od)
        self.od_by_job = {}
        self.od_depth = max(2, ceil(n / len(self.od)))
        for _ in range(self.od_depth):
            for od in self.od:
                self._offer(od)


def _safety(engine, raw):
    safety = {key: raw[key] for key in SAFETY if key != 'stranded_tours'}
    scheduled_agents = {id(event[3][0]) for event in engine.events if event[3]}
    safety['stranded_tours'] = sum(agent.job is not None and id(agent) not in scheduled_agents
                                   for agent in engine.agents)
    return safety


def _observations(engine, keys, raw=None):
    raw = raw if raw is not None else common_metrics(metrics(engine), engine)
    accounting = engine.event_time_accounting()
    shifts = defaultdict(float)
    for row in accounting['selected_plan_incremental_shift_s']:
        shifts[row['resource']] += row['seconds']
    return dict(**{key: raw[key] for key in keys}, safety=_safety(engine, raw),
                reservation_backend=engine.backend, event_time_balance_ok=raw['event_time_balance_ok'],
                completed_transports=raw['completed_transports'], reservation_wait_s=raw['reservation_wait_s'],
                incremental_shift_s=dict(sorted(shifts.items(), key=lambda item: (-item[1], item[0]))))


def run_saturated(spec, *, seed, fleet, planner, horizon_s=SATURATED_HORIZON):
    """Measure the original replenishing demand under the specified fixed-G3 graph."""
    engine = SaturatedEngine(seed, fleet, horizon_s, planner, scenario=spec)
    engine._settle()
    engine._advance_to(horizon_s)
    row = _observations(engine, TRAFFIC_METRICS)
    active = sum(a.job is not None and a.job.delivered_s is None for a in engine.agents)
    assigned = sum(j.assigned_s is not None for j in engine.jobs)
    done = row['completed_transports']
    row['strict_conservation_ok'] = (len(engine.jobs) == len(engine.pending) + active + done
                                     and assigned == active + done)
    row['demand_sha256'] = digest(dict(seed=seed, fleet=fleet, horizon_s=horizon_s, branches=list(BRANCHES)))
    return row


def run_production(spec, *, seed, regime, planner, horizon_s=None, fleet=None, extra_bay=None,
                   physical_feedback=False):
    """Run the calibrated arrival streams on a common M2-Ext production plant."""
    config = REGIMES[regime] if regime in REGIMES else next(row for row in ORIGINAL_REGIMES if row.id == regime)
    horizon = horizon_s if horizon_s is not None else config.shift_hours * 3600
    workload = build_workload(seed, config)
    workload = Workload(tuple(w for w in workload.wagons if w.release_s < horizon), workload.background)
    bay_capacities = dict(config.bays or {})
    if extra_bay is not None:
        bay_capacities[extra_bay] = bay_capacities.get(extra_bay, {'bogie': 3, 'wheelset': 2}[extra_bay]) + 1
    size = config.agvs if fleet is None else fleet
    fleet_mix = config.fleet
    if fleet_mix and sum(fleet_mix.values()) != size:
        quotas = {key: count * size / sum(fleet_mix.values()) for key, count in fleet_mix.items()}
        fleet_mix = {key: int(count) for key, count in quotas.items()}
        for key in sorted(quotas, key=lambda k: (fleet_mix[k] - quotas[k], k))[:size - sum(fleet_mix.values())]:
            fleet_mix[key] += 1
    session = UnifiedSession.from_preset(
        f'{RUN_ID}-{regime}-{planner}-{seed}', spec, preset='M2-Ext', workload=workload,
        config=RunConfig(seed=seed, fleet_size=size, horizon_s=horizon), tick_s=horizon, frame_retention=1,
        shift_calendar=ShiftCalendar.preset(config.shift_hours), algorithm_registry=GreedyRegistry(),
        dispatch_chaining=False, repair_class_mix=config.class_mix, bay_capacities_override=bay_capacities or None,
        fleet_mix_override=fleet_mix, station_priority_mode='spt', due_allowance_multiplier=config.due_multiplier,
        traffic_planner_mode=planner, traffic_audit=True, preserve_legacy_t0_timing=False,
        physical_feedback=physical_feedback,
    )
    frame = session.run(horizon)
    engine = session._engine
    raw = common_metrics(metrics(engine), engine)
    raw.update(engine.research_kpis())
    finished = sum(w.completed_s is not None for w in engine.wagons.values())
    raw.update(wagon_completions=finished, deadhead_per_completed_wagon_s=raw['deadhead_s'] / finished if finished else None)
    row = _observations(engine, PRODUCTION_METRICS, raw)
    state = frame.state['rf_mars']
    row['safety']['collisions'] = max(engine.collisions, state['safety']['conflicting_occupancy'])
    row['safety']['infeasible_blocks'] += state['traffic_audit']['clearance_audit']['stalled_route_count']
    if physical_feedback:
        row['cbf_evaluations'] = engine._headway.audit_summary()['native_calls']
        row['safety']['cbf_unapplied_interventions'] = engine._cbf_unapplied_interventions
    row['strict_conservation_ok'] = frame.state['mes_wms']['summary']['conservation_ok']
    row['bom_coverage'] = frame.state['subline_kitting']['completed_wagon_bom_coverage_ratio']
    row.update(demand_sha256=digest([asdict(w) for w in workload.wagons]), fleet=size, horizon_s=horizon,
               offered_wagons=len(workload.wagons))
    return row


@lru_cache(maxsize=len(CODESIGN_LEVELS))
def _spec(level):
    return build_codesign_layout(load_scenario('railway03_slp'), level)


def _worker(case):
    suite, level, planner, cell, seed, horizon = case
    spec = _spec(level)
    if suite == '1A':
        row = run_saturated(spec, seed=seed, fleet=cell, planner=planner, horizon_s=horizon)
        row.update(fleet=cell, horizon_s=horizon)
    else:
        row = run_production(spec, seed=seed, regime=cell, planner=planner, horizon_s=horizon)
    return dict(suite=suite, layout=level, planner=planner, cell=cell, seed=seed, **row)


def case_plan():
    """Return the complete, deterministic assignment of both factorials."""
    traffic = [('1A', layout, planner, fleet, seed, SATURATED_HORIZON)
               for layout, planner, fleet, seed in product(CODESIGN_LEVELS, (T0, T3, T6), FLEETS, SEEDS)]
    production = [('1B', layout, planner, regime, seed, None)
                  for layout, planner, regime, seed in product(CODESIGN_LEVELS, (T0, T6), PRODUCTION_REGIMES, SEEDS)]
    return traffic + production


def _cell_means(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row['suite'], row['layout'], row['planner'], row['cell']].append(row)
    return [dict(suite=suite, layout=layout, planner=planner, cell=cell, n=len(group), **{
        key: mean(values) if (values := [row[key] for row in group if row[key] is not None]) else None
        for key in (TRAFFIC_METRICS if suite == '1A' else PRODUCTION_METRICS)
    }) for (suite, layout, planner, cell), group in groups.items()]


def paired_comparisons(rows):
    """Apply exact paired Wilcoxon tests and a global Holm correction."""
    import numpy as np

    keyed = {(r['suite'], r['layout'], r['planner'], r['cell'], r['seed']): r for r in rows}
    comparisons, p_values = [], {}
    for suite, cells, planners, endpoints in (
            ('1A', FLEETS, (T0, T3, T6), TRAFFIC_METRICS),
            ('1B', PRODUCTION_REGIMES, (T0, T6), PRODUCTION_METRICS)):
        contrasts = [(layout, planner, CODESIGN_LEVELS[0], planner)
                     for layout, planner in product(CODESIGN_LEVELS[1:], planners)]
        contrasts.extend((layout, T6, layout, planner)
                         for layout, planner in product(CODESIGN_LEVELS, planners[:-1]))
        for cell, (layout, planner, baseline, reference), metric in product(cells, contrasts, endpoints):
            changes, missing = [], []
            for seed in SEEDS:
                candidate = keyed[suite, layout, planner, cell, seed]
                comparator = keyed[suite, baseline, reference, cell, seed]
                if candidate['demand_sha256'] != comparator['demand_sha256']:
                    raise ValueError(f'Unpaired demand for {suite}/{cell}/{seed}')
                a, b = candidate[metric], comparator[metric]
                if a is None or b is None:
                    missing.append(seed)
                else:
                    changes.append(round(a - b, 10))
            index = len(comparisons)
            p_value = signed_rank(np.array(changes), 'two-sided') if not missing else None
            if p_value is not None:
                p_values[index] = p_value
            comparisons.append(dict(suite=suite, cell=cell, layout=layout, planner=planner, baseline_layout=baseline,
                                    baseline_planner=reference, metric=metric, n_pairs=len(changes),
                                    missing_seeds=missing, mean_difference=mean(changes) if changes else None,
                                    p_value=p_value))
    adjusted = adjust_holm(p_values)
    for index, row in enumerate(comparisons):
        row['p_holm'] = adjusted.get(index)
    return comparisons


def _safe(row):
    return (not any(row['safety'].values()) and row['event_time_balance_ok'] and row['strict_conservation_ok']
            and (not row.get('wagon_completions') or row.get('bom_coverage') == 1.0))


def _study_capex():
    from amr_sched.unified_runtime.layout_codesign import optimize_codesign_portfolio

    return optimize_codesign_portfolio(_spec(CODESIGN_LEVELS[0]), horizon_s=REGIMES['R5_Cal'].shift_hours * 3600)


def main():
    from concurrent.futures import as_completed
    from amr_sched.unified_runtime.layout_codesign import _select_capex, compute_structural_capacity_bound

    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, default=16)
    args = parser.parse_args()
    cases = case_plan()
    reference = [('1A', layout, T6, 100, 10021, 3600) for layout in CODESIGN_LEVELS]
    protocol = dict(workers=args.workers, seeds=SEEDS, fleets=FLEETS, regimes=PRODUCTION_REGIMES,
                    layouts=CODESIGN_LEVELS, saturated_horizon_s=SATURATED_HORIZON,
                    production_model='M2-Ext', physical_feedback=False, traffic_mode='FOLLOW',
                    conflict_lock_mode='boundary', fixed_g3=True, case_plan_sha256=digest(cases),
                    comparison_method='Exact two-sided paired Wilcoxon with one global Holm family')
    payload = dict(schema='amr.v2100.w1.layout_codesign.v1', run_id=RUN_ID, protocol=protocol,
                   panel_complete=False, expected_runs={'1A': 180, '1B': 120}, runs=[], reference_runs=[])
    layouts = []
    for level in CODESIGN_LEVELS:
        spec = _spec(level)
        layouts.append(dict(layout=level, validation=validate_scenario(spec, fleet_size=100).to_dict(),
                            structural_cut=compute_structural_capacity_bound(spec).to_dict()))
    payload['layouts'] = layouts

    def save():
        OUTPUT.write_bytes((json.dumps(payload, sort_keys=True, indent=2, allow_nan=False) + '\n').encode('utf-8'))

    pending = reference + cases
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        tasks = {pool.submit(_worker, case): index for index, case in enumerate(pending)}
        capex_task = pool.submit(_study_capex)
        rows = {}
        for future in as_completed(tasks):
            index = tasks[future]
            rows[index] = future.result()
            if len(rows) % 8 == 0 or len(rows) == len(pending):
                print(f'{len(rows)}/{len(pending)} paired and reference runs finished', flush=True)
                payload['reference_runs'] = [rows[i] for i in sorted(rows) if i < len(reference)]
                payload['runs'] = [rows[i] for i in sorted(rows) if i >= len(reference)]
                save()
        portfolio = capex_task.result()
    payload['capex'] = dict(portfolio, budgets={str(budget): _select_capex(portfolio['investments'], budget)
                                              for budget in (25, 50, 75, 100)})
    payload['cell_means'] = _cell_means(payload['runs'])
    payload['paired_comparisons'] = paired_comparisons(payload['runs'])
    payload['safety_failures'] = [dict(suite=r['suite'], layout=r['layout'], planner=r['planner'],
                                       cell=r['cell'], seed=r['seed'], safety=r['safety'])
                                 for r in rows.values() if not _safe(r)]
    payload['safety_failures'].extend(dict(suite='1C', investment=r['investment'], safety=r['metrics']['safety'])
                                      for r in portfolio['investments'] if not _safe(r['metrics']))
    payload['safety_failures'].sort(key=lambda row: (row['suite'], row.get('layout', ''), row.get('planner', ''),
                                                    row.get('cell', ''), row.get('seed', 0), row.get('investment', '')))
    baseline, l3 = payload['reference_runs'][0], payload['reference_runs'][-1]
    payload['reference_gates'] = dict(mean_traveling_at_least_10=l3['mean_traveling'] >= 10,
                                      peak_traveling_at_least_15=l3['peak_traveling'] >= 15,
                                      wait_share_below_60_percent=l3['reservation_wait_share'] < .60,
                                      wait_share_below_45_percent=l3['reservation_wait_share'] < .45,
                                      throughput_ratio=l3['jobs_per_hour'] / baseline['jobs_per_hour'],
                                      throughput_gain_at_least_2_5x=l3['jobs_per_hour'] >= 2.5 * baseline['jobs_per_hour'])
    payload['panel_complete'] = True
    save()
    print(f"Completed {len(payload['runs'])} factorial runs with {len(payload['safety_failures'])} safety failures",
          flush=True)


if __name__ == '__main__':
    main()
