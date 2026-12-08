"""Freeze and independently replay the v2.10.0 paired runtime protocol."""
from __future__ import annotations

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import asdict
from hashlib import sha256
from itertools import product
import json
from math import isfinite
import os
from pathlib import Path
from statistics import mean
import sys
from time import perf_counter

for name in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ[name] = '1'

from amr_sched import rust_reservation
from amr_sched.algorithms.headway_cbf import MetricShield
from amr_sched.planners import rust_spacetime_astar
from amr_sched.unified_runtime._adaptive_traffic_native import library as native_sipp_library
from amr_sched.algorithms.hj_coopt import HJCoOptConfig
from amr_sched.algorithms.online_crc_lns import OnlineCRCLNSConfig
from amr_sched.unified_runtime.dynamic_recovery import DynamicRecoveryConfig
from amr_sched.unified_runtime.spatiotemporal_planner import T0, T3, T6
from experiments.v260_integrated_prod_logistics.run_p6_dynamic_shocks import (
    SHOCK_REGIMES, install_shock, prepare_shock, recovery,
)
from experiments.v260_integrated_prod_logistics.regimes import Regime
from experiments.v280_high_concurrency_traffic.mission_b_runtime import (
    DYNAMIC, REGIMES, SAFETY, common_metrics, digest, install_dynamic, prepare_dynamic,
)
from experiments.v280_high_concurrency_traffic.saturated_traffic_benchmark import metrics
from .run_w1_layout_codesign import (
    GreedyRegistry, RunConfig, SaturatedEngine, ShiftCalendar, UnifiedSession, Workload, _spec, build_workload,
)
from .run_w2_crc_lns_v3 import _wilcoxon

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SPEC = 'p_v2100_frozen_protocol.spec'
OUTPUT = 'w3_v2100_blind_confirmation.json'
SCHEMA = 'amr.v2100.w3.blind.v3'
DEV_OUTPUT = 'w3_v2100_dev_runtime.json'
DEV_SEEDS = tuple(range(10021, 10026))
BLIND_RUNS = 680
WORKERS = 16
_WORKER_CASES = {}
_WORKER_PROTOCOL_HASH = None
T6_BASE, ONLINE, RECOVERY = 'T6_SGM_MEMIR', 'T6_OnlineCRC', 'T6_CoOpt_Recovery'
ARMS = (T6_BASE, ONLINE, RECOVERY)
D1, D2 = 'D1', 'D2'
DYNAMIC_CELLS = dict(zip((D1, D2), DYNAMIC))
S3 = 'S3_HeavyReworkSurge'
PRODUCTION_CELLS = ('R1', D1, D2, S3)
LAYOUTS = ('L0_frozen', 'L3_twin_arterial')
LAYOUT_CELLS = ('R1', 'R3_Cal', 'R5_Cal')
PRODUCTION_METRICS = ('wagon_completions', 'restricted_turnaround_from_arrival_s',
                      'within_3h_from_arrival_ratio', 'within_3h_from_disassembly_ratio',
                      'wheelset_rework_completion_rate')
WINDOWS = ('shift_end', 'followup_end')
PRODUCTION_ENDPOINTS = (*PRODUCTION_METRICS, 'offered_wagons', 'wheelset_rework_completions',
                        'wheelset_rework_offered', 'non_rework_completions', 'non_rework_offered',
                        'wheelset_rework_admitted', 'wheelset_rework_mean_admission_wait_s',
                        'wheelset_rework_unfinished_count')
SATURATED_METRICS = ('jobs_per_hour', 'reservation_wait_share')
TEXT_SUFFIXES = {'.py', '.json', '.toml', '.lock', '.md', '.spec', '.txt', '.cfg', '.ini', '.yml', '.yaml', '.rs', '.sha256'}
TEXT_HASH_POLICY = 'lf_canonical_utf8'
BINARY_HASH_POLICY = 'raw_bytes'
COUNTERS = (*SAFETY, 'cbf_unapplied_interventions')
FOLLOWUP_S = 7200


def _blind_seeds():
    return tuple(range(11001, 11021))


def cases(seeds):
    track1 = [('production', LAYOUTS[0], cell, arm, seed)
              for cell, arm, seed in product(PRODUCTION_CELLS, ARMS, seeds)]
    track2a = [('production', layout, cell, arm, seed) for cell, layout, arm, seed in product(
        LAYOUT_CELLS, LAYOUTS, (T0, T6_BASE, RECOVERY), seeds)]
    track2b = [('saturated', layout, '100_AGV', arm, seed)
               for layout, arm, seed in product(LAYOUTS, (T0, T3, T6), seeds)]
    return tuple(dict.fromkeys((*track1, *track2a, *track2b)))


def smoke_cases():
    seed = 10021
    return (('production', LAYOUTS[0], S3, T6_BASE, seed),
            ('production', LAYOUTS[0], S3, RECOVERY, seed),
            ('saturated', LAYOUTS[1], '100_AGV', T6, seed))


def contrasts():
    definitions = []
    for cell, (candidate, baseline), metric in product(PRODUCTION_CELLS,
            ((ONLINE, T6_BASE), (RECOVERY, T6_BASE), (RECOVERY, ONLINE)), PRODUCTION_METRICS):
        definitions.append(('track1', 'production', cell, LAYOUTS[0], candidate, LAYOUTS[0], baseline, metric))
    for cell, arm, metric in product(LAYOUT_CELLS, (T0, T6_BASE, RECOVERY), PRODUCTION_METRICS):
        definitions.append(('track2a', 'production', cell, LAYOUTS[1], arm, LAYOUTS[0], arm, metric))
    for cell, layout, (candidate, baseline), metric in product(LAYOUT_CELLS, LAYOUTS,
            ((T6_BASE, T0), (RECOVERY, T6_BASE)), PRODUCTION_METRICS):
        definitions.append(('track2a', 'production', cell, layout, candidate, layout, baseline, metric))
    for arm, metric in product((T0, T3, T6), SATURATED_METRICS):
        definitions.append(('track2b', 'saturated', '100_AGV', LAYOUTS[1], arm, LAYOUTS[0], arm, metric))
    for layout, arm, metric in product(LAYOUTS, (T0, T3), SATURATED_METRICS):
        definitions.append(('track2b', 'saturated', '100_AGV', layout, T6, layout, arm, metric))
    return [(*row[:-1], window, row[-1]) for row in definitions
            for window in (WINDOWS if row[1] == 'production' else ('shift_end',))] + [
        ('track2b', 'saturated', '100_AGV', LAYOUTS[1], arm, LAYOUTS[1], T0, 'shift_end', metric, LAYOUTS[0])
        for arm, metric in product((T6, T3), SATURATED_METRICS)
    ]


def _contrast_cases(definition, seed):
    _, suite, cell, layout, arm, ref_layout, ref_arm, _, _, *interaction = definition
    layouts_arms = [(layout, arm), (ref_layout, ref_arm)]
    if interaction:
        (control_layout,) = interaction
        layouts_arms.extend(((control_layout, arm), (control_layout, ref_arm)))
    return [(suite, level, cell, planner, seed) for level, planner in layouts_arms]


def _native_paths():
    shield = MetricShield()
    paths = {'metric_shield': shield.library_path}
    for name, library in (('reservation_core', rust_reservation._LIB),
                          ('spacetime_planner', rust_spacetime_astar._PLANNER_LIB),
                          ('adaptive_sipp', native_sipp_library())):
        if library is not None:
            paths[name] = Path(library._name).resolve(strict=True)
    return paths


def _source_sha256(path):
    raw = path.read_bytes()
    if path.suffix.lower() in TEXT_SUFFIXES:
        raw = raw.replace(b'\r\n', b'\n')
    return sha256(raw).hexdigest()


def source_hashes():
    files = set((ROOT / 'amr_sched').rglob('*.py')) | set(HERE.glob('*.py'))
    files.update((ROOT / 'tools/wheelset_scene').rglob('*.py'))
    for directory in ('v260_integrated_prod_logistics', 'v280_high_concurrency_traffic'):
        files.update((HERE.parent / directory).rglob('*.py'))
    files.update(path for path in (ROOT / 'scenes').rglob('*') if path.is_file())
    files.update((ROOT / name) for name in ('results/MANIFEST.json', 'pyproject.toml'))
    crates = ROOT / 'crates'
    for pattern in ('Cargo.toml', 'Cargo.lock', '*.rs'):
        files.update(path for path in crates.rglob(pattern) if 'target' not in path.relative_to(crates).parts)
    hashes = {p.relative_to(ROOT).as_posix(): _source_sha256(p) for p in sorted(files)}
    for role, path in _native_paths().items():
        # External binaries are bound by their loaded contents and portable ABI role/name.
        key = path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else f'loaded/{role}/{path.name}'
        hashes[key] = sha256(path.read_bytes()).hexdigest()
    return hashes


def _case_specs(assignment, *, smoke=False):
    dynamic_regimes = {cell: prepare_dynamic(DEV_SEEDS[0], dynamic)[0] for cell, dynamic in DYNAMIC_CELLS.items()}
    result = []
    for key in assignment:
        suite, layout, cell, arm, seed = key
        if suite == 'saturated':
            result.append(dict(case=list(key), smoke=smoke, fleet=100, horizon_s=120 if smoke else 7200,
                               followup_s=0, physical_feedback=False, traffic_native=True, planner=arm))
            continue
        dynamic = DYNAMIC_CELLS.get(cell)
        regime = dynamic_regimes[cell] if dynamic else REGIMES[SHOCK_REGIMES.get(cell, cell)]
        result.append(dict(case=list(key), smoke=smoke, regime=asdict(regime), dynamic=dynamic,
                           shock=S3 if cell == S3 else None, fleet=regime.agvs,
                           horizon_s=1200 if smoke else regime.shift_hours * 3600,
                           followup_s=120 if smoke else FOLLOWUP_S, physical_feedback=True,
                           install_dynamic=bool(dynamic and not smoke), allow_rush_preempt=arm == RECOVERY,
                           preset='M2-Ext', hj_coopt=asdict(HJCoOptConfig()),
                           online_config=asdict(OnlineCRCLNSConfig()), recovery_config=asdict(DynamicRecoveryConfig()),
                           options=dict(dispatch_chaining=False, station_priority_mode='spt', traffic_audit=True,
                                        preserve_legacy_t0_timing=False, causal_rework=True,
                                        traffic_planner_mode=T0 if arm == T0 else T6,
                                        enable_online_crc_lns=arm in {ONLINE, RECOVERY},
                                        enable_dynamic_recovery=arm == RECOVERY)))
    return result


def protocol(*, smoke=False, dev=False, workers=WORKERS):
    seeds = DEV_SEEDS if dev else (DEV_SEEDS[0],) if smoke else _blind_seeds()
    assignment = (tuple(('production', LAYOUTS[0], cell, arm, seed)
                        for cell, arm, seed in product(PRODUCTION_CELLS, ARMS, seeds)) if dev
                  else smoke_cases() if smoke else cases(seeds))
    available = set(assignment)
    comparisons = [list(c) for c in contrasts() if all(
        key in available for seed in seeds for key in _contrast_cases(c, seed))]
    if not (smoke or dev) and (len(assignment) != BLIND_RUNS or len(comparisons) != len(contrasts())):
        raise ValueError('Incomplete pre-registered blind assignment or contrast family')
    return dict(schema=SCHEMA, smoke=smoke, development=dev, seeds=list(seeds),
                assignment=[list(key) for key in assignment], case_specs=_case_specs(assignment, smoke=smoke),
                source_sha256=source_hashes(), text_hash_policy=TEXT_HASH_POLICY, binary_hash_policy=BINARY_HASH_POLICY,
                native_binary_platform=sys.platform,
                workers=workers, comparisons=comparisons,
                suite_schema=dict(production=dict(planar_cbf_applicable=True, bom_applicable=True),
                                  saturated=dict(planar_cbf_applicable=False, bom_applicable=False)),
                production_endpoints=list(PRODUCTION_ENDPOINTS), production_windows=list(WINDOWS),
                hypotheses=dict(shock_cells=[D1, D2, S3], primary_endpoint='wagon_completions',
                                fairness_endpoint='wheelset_rework_completion_rate',
                                fairness_guard='Capped work penalty, increasing admission age weight, oldest eligible '
                                               'admission at the age threshold and revealed rework station priority',
                                zero_exposure='Zero completion rate for no offered wagons in a class. Mean admission '
                                              'wait is inapplicable when no rework wagon was admitted.',
                                adjusted_alpha=.05, test='two-sided Wilcoxon, exact midranks, omit zero deltas',
                                multiplicity='Global Holm across both windows and all registered contrasts',
                                throughput_gate='Positive shift-end paired mean and Holm p <= 0.05 versus open loop',
                                safety_gate='Zero violations for all applicable invariants through follow-up'))


def _dump(path, payload):
    staging = path.with_suffix(path.suffix + '.tmp')
    staging.write_text(json.dumps(payload, allow_nan=False, sort_keys=True, indent=2) + '\n',
                       encoding='utf-8', newline='\n')
    staging.replace(path)


def freeze(path, *, smoke=False, require_existing=False, workers=WORKERS):
    if require_existing and not path.exists():
        raise FileNotFoundError(path)
    live = protocol(smoke=smoke, workers=workers)
    if path.exists():
        frozen = json.loads(path.read_bytes())
        if frozen != live:
            raise ValueError('Frozen protocol differs from the live sources or parameters')
        return frozen
    _dump(path, live)
    return live


@contextmanager
def _panel_lock(output):
    path = output.with_suffix(output.suffix + '.lock')
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    try:
        with os.fdopen(fd, 'w') as lock:
            lock.write(f'{os.getpid()}\n')
        yield
    finally:
        path.unlink()


def _stranded(engine):
    scheduled = {id(ev[3][0]) for ev in engine.events if ev[3]}
    return sum(a.job is not None and id(a) not in scheduled for a in engine.agents)


def _production_session(spec):
    _, layout, cell, arm, seed = spec['case']
    regime = Regime(**spec['regime'])
    settings, trace = {}, dict(kind='steady')
    if spec['dynamic']:
        generated_regime, workload, settings, trace = prepare_dynamic(seed, spec['dynamic'])
        if asdict(generated_regime) != spec['regime']:
            raise ValueError('Dynamic workload regime does not match the seal')
    elif spec['shock']:
        workload, settings, trace = prepare_shock(seed, regime, spec['shock'])
    else:
        workload = build_workload(seed, regime)
    horizon, followup = spec['horizon_s'], spec['followup_s']
    workload = Workload(tuple(w for w in workload.wagons if w.release_s < horizon), workload.background)
    session = UnifiedSession.from_preset(
        f'{cell}-{layout}-{arm}-{seed}', _spec(layout), preset=spec['preset'], workload=workload,
        config=RunConfig(seed=seed, fleet_size=spec['fleet'], horizon_s=horizon + followup),
        tick_s=horizon + followup, frame_retention=1, shift_calendar=ShiftCalendar.preset(regime.shift_hours),
        algorithm_registry=GreedyRegistry(), repair_class_mix=regime.class_mix,
        bay_capacities_override=regime.bays, fleet_mix_override=regime.fleet,
        due_allowance_multiplier=regime.due_multiplier, hj_coopt=HJCoOptConfig(**spec['hj_coopt']),
        physical_feedback=spec['physical_feedback'], online_crc_lns_config=OnlineCRCLNSConfig(**spec['online_config']),
        dynamic_recovery_config=DynamicRecoveryConfig(**spec['recovery_config']), **spec['options'], **settings,
    )
    shield = session._engine._headway.metric_shield
    if not isinstance(shield, MetricShield):
        raise RuntimeError('Production physical feedback requires the native metric shield')
    if spec['install_dynamic']:
        install_dynamic(session, trace, spec['allow_rush_preempt'])
    if spec['shock']:
        install_shock(session, trace)
    return session, workload, trace


def _production_endpoints(engine, workload):
    ids = [w.id for w in workload.wagons]
    # Outcome labels are available to the offline auditor only. This function runs after the frontier commits.
    rework = [wid for wid in ids if engine._rework.get((wid, 'wheelset'), False)]
    completions = sum(engine.wagons[wid].completed_s is not None for wid in ids)
    rework_completed = sum(engine.wagons[wid].completed_s is not None for wid in rework)
    waits = [engine._wagon_admitted_s[wid] - engine._exogenous_arrivals[wid] for wid in rework
             if wid in engine._wagon_admitted_s]
    kpis = engine.research_kpis()
    return dict(wagon_completions=completions, offered_wagons=len(ids), wheelset_rework_offered=len(rework),
                wheelset_rework_completions=rework_completed, wheelset_rework_unfinished_count=len(rework) - rework_completed,
                wheelset_rework_completion_rate=rework_completed / len(rework) if rework else 0.,
                non_rework_completions=completions - rework_completed, non_rework_offered=len(ids) - len(rework),
                wheelset_rework_admitted=len(waits), wheelset_rework_mean_admission_wait_s=mean(waits) if waits else None,
                **{name: kpis[name] for name in PRODUCTION_METRICS[1:-1]})


def _production(spec):
    session, workload, trace = _production_session(spec)
    engine = session._engine
    horizon, followup = spec['horizon_s'], spec['followup_s']
    session.run(horizon)
    shift_end = _production_endpoints(engine, workload)
    cohort = [(w.id, w.release_s, engine._wagon_due(engine.wagons[w.id]), engine._repair_classes[w.id].value)
              for w in workload.wagons]
    frame = session.run(horizon + followup)
    followup_end = _production_endpoints(engine, workload)
    rf = frame.state['rf_mars']
    raw = common_metrics(metrics(engine), engine)
    safety = {name: raw[name] for name in SAFETY}
    safety.update(collisions=max(engine.collisions, rf['safety']['conflicting_occupancy']),
                  infeasible_blocks=raw['infeasible_blocks'] + rf['traffic_audit']['clearance_audit']['stalled_route_count'],
                  stranded_tours=_stranded(engine), cbf_unapplied_interventions=engine._cbf_unapplied_interventions)
    row = dict(shift_end=shift_end, followup_end=followup_end, safety=safety,
               demand_sha256=digest([asdict(w) for w in workload.wagons]), cohort_sha256=digest(cohort),
               shock_trace_sha256=digest(trace), safety_refreshed_through_s=engine.now,
               cbf_evaluations=engine.cbf_evaluations, cbf_recheck_evaluations=engine.cbf_recheck_evaluations,
                eligible_planar_motion_steps=engine.eligible_planar_motion_steps,
               native_shield_sha256=sha256(engine._headway.metric_shield.library_path.read_bytes()).hexdigest(),
               cbf_safe_stops=engine._cbf_safe_stops, cbf_speed_interventions=engine._cbf_speed_interventions,
               physical_shield_evaluated=engine.cbf_evaluations > 0, event_time_balance_ok=raw['event_time_balance_ok'],
               strict_conservation_ok=frame.state['mes_wms']['summary']['conservation_ok'],
               completed_wagon_bom_coverage=frame.state['subline_kitting']['completed_wagon_bom_coverage_ratio'],
               online_crc_lns_audit=engine.online_crc_lns_audit, dynamic_recovery_audit=engine.dynamic_recovery_audit)
    cell = spec['case'][2]
    if not spec['smoke'] and cell in {D1, D2, S3}:
        if cell == D1:
            rush_times = [rush['time_s'] for rush in trace['rush']]
            trace = dict(trace, start_s=min(rush_times), end_s=max(rush_times))
        row.update(recovery(engine, trace, horizon + followup))
    return row


def _saturated(spec):
    _, layout, _, _, seed = spec['case']
    if spec['physical_feedback']:
        raise ValueError('Saturated G3 suite declares planar CBF inapplicable')
    fleet, horizon = spec['fleet'], spec['horizon_s']
    engine = SaturatedEngine(seed, fleet, horizon, spec['planner'], native=spec['traffic_native'], scenario=_spec(layout))
    engine._settle()
    engine._advance_to(horizon)
    raw = common_metrics(metrics(engine), engine)
    safety = {name: raw[name] for name in SAFETY}
    safety.update(stranded_tours=_stranded(engine), cbf_violations=None, cbf_unapplied_interventions=None)
    active = sum(a.job is not None and a.job.delivered_s is None for a in engine.agents)
    assigned = sum(j.assigned_s is not None for j in engine.jobs)
    done = raw['completed_transports']
    paired = digest(dict(seed=seed, fleet=fleet, horizon_s=horizon, od_classes=engine.demand))
    return dict(shift_end={k: raw[k] for k in SATURATED_METRICS}, safety=safety, physical_shield_evaluated=False,
                safety_refreshed_through_s=engine.now, cbf_evaluations=None, cbf_recheck_evaluations=None,
                eligible_planar_motion_steps=None,
                native_shield_sha256=None, demand_sha256=paired, cohort_sha256=paired, shock_trace_sha256=digest('saturated'),
                event_time_balance_ok=raw['event_time_balance_ok'], completed_wagon_bom_coverage=None,
                strict_conservation_ok=len(engine.jobs) == len(engine.pending) + active + done == len(engine.pending) + assigned)


def worker(spec, protocol_hash):
    if protocol_hash != _WORKER_PROTOCOL_HASH or _WORKER_CASES.get(tuple(spec['case'])) != digest(spec):
        raise ValueError('Worker case does not belong to the validated protocol seal')
    started = perf_counter()
    fn = _production if spec['case'][0] == 'production' else _saturated
    row = dict(case=spec['case'], case_spec_sha256=digest(spec), frozen_protocol_sha256=protocol_hash,
               **{k: spec[k] for k in ('fleet', 'horizon_s', 'followup_s', 'physical_feedback')}, **fn(spec))
    row['wall_s'] = perf_counter() - started
    return dict(row, row_sha256=digest(row))


def _finite(value):
    return type(value) in {int, float} and isfinite(value)


def _counter(value):
    return type(value) is int and value >= 0


def _safety(rows, suite_schema=None):
    suite_schema = suite_schema or dict(production=dict(planar_cbf_applicable=True, bom_applicable=True),
                                        saturated=dict(planar_cbf_applicable=False, bom_applicable=False))
    groups = {}
    for suite, schema in suite_schema.items():
        group = [r for r in rows if r['case'][0] == suite]
        checks = {}

        def check(key, values):
            values = list(values)
            checks[key] = dict(applicable_runs=len(values), violations=sum(not value for value in values))

        planar = schema['planar_cbf_applicable']
        for name in COUNTERS:
            applicable = planar or name not in {'cbf_violations', 'cbf_unapplied_interventions'}
            check(name, (_counter(v) and v == 0 for row in group if applicable
                         for v in [row.get('safety', {}).get(name)]))
        check('conservation', (r.get('strict_conservation_ok') is True for r in group))
        check('event_time_balance', (r.get('event_time_balance_ok') is True for r in group))
        check('bom_custody', (r.get('completed_wagon_bom_coverage') == 1. for r in group
                              if schema['bom_applicable'] and r.get('followup_end', {}).get('wagon_completions') != 0))
        check('safety_refresh', (r.get('safety_refreshed_through_s') == r['horizon_s'] + r['followup_s'] for r in group))
        check('native_cbf_evaluated', (r.get('physical_shield_evaluated') is True and _counter(n) and n > 0
                                      and _counter(r.get('eligible_planar_motion_steps'))
                                      and n == r['eligible_planar_motion_steps']
                                      and r.get('safety', {}).get('cbf_unapplied_interventions') == 0
                                      for r in group if planar for n in [r.get('cbf_evaluations')]))
        groups[suite] = dict(runs=len(group), checks=checks,
                             passed=all(audit['violations'] == 0 for audit in checks.values()))
    return groups


def paired(rows, seeds, definitions=None):
    definitions = contrasts() if definitions is None else definitions
    lookup = {tuple(row['case']): row for row in rows}
    if len(lookup) != len(rows) or not seeds:
        raise ValueError('Paired analysis requires unique rows and at least one seed')
    results = []
    for definition in definitions:
        track, suite, cell, layout, arm, ref_layout, ref_arm, window, metric, *interaction = definition
        values = []
        for seed in seeds:
            group = [lookup.get(key) for key in _contrast_cases(definition, seed)]
            if any(row is None for row in group):
                raise ValueError(f'Missing paired case for {track} {cell} {seed} {arm} vs {ref_arm}')
            for name in ('demand_sha256', 'cohort_sha256', 'shock_trace_sha256'):
                expected = group[0].get(name)
                if expected is None or any(row.get(name) != expected for row in group[1:]):
                    raise ValueError(f'Unpaired {cell} {seed} {name}')
            endpoints = [row.get(window, {}).get(metric) for row in group]
            if not all(map(_finite, endpoints)):
                raise ValueError(f'Missing or non-finite primary endpoint {window}.{metric} for {cell} {seed}')
            left, right, *control = endpoints
            delta = left - right
            if control:
                delta -= control[0] - control[1]
            values.append(round(delta, 10))
        statistic, p = _wilcoxon(values)
        result = dict(track=track, suite=suite, cell=cell, layout=layout, arm=arm, reference_layout=ref_layout,
                      reference_arm=ref_arm, window=window, metric=metric, n_pairs=len(values), mean_delta=mean(values),
                      deltas=values, statistic=statistic, p_value=p)
        if interaction:
            result['interaction_control_layout'] = interaction[0]
        results.append(result)
    if len(results) != len(definitions):
        raise ValueError('Realized contrast count differs from the pre-registered family')
    adjusted = 0.
    for rank, row in enumerate(sorted(results, key=lambda row: row['p_value'])):
        adjusted = min(1., max(adjusted, (len(results) - rank) * row['p_value']))
        row['p_holm'] = adjusted
    return results


def _sha(value):
    return type(value) is str and len(value) == 64 and set(value) <= set('0123456789abcdef')


def _validate_row(row, spec, frozen, protocol_hash):
    key = spec['case']

    def require(condition, field):
        if not condition:
            raise ValueError(f'Invalid W3 row {key}: {field}')

    require(row.get('case') == key and type(row['case'][-1]) is int, 'case')
    require(row.get('frozen_protocol_sha256') == protocol_hash, 'protocol SHA-256')
    require(row.get('case_spec_sha256') == digest(spec), 'case spec SHA-256')
    require(row.get('row_sha256') == digest({k: v for k, v in row.items() if k != 'row_sha256'}), 'row SHA-256')
    for name in ('demand_sha256', 'cohort_sha256', 'shock_trace_sha256'):
        require(_sha(row.get(name)), name)
    for name in ('fleet', 'horizon_s', 'followup_s', 'physical_feedback'):
        require(type(row.get(name)) is type(spec[name]) and row[name] == spec[name], name)
    require(_finite(row.get('wall_s')) and row['wall_s'] >= 0, 'wall_s')
    require(isinstance(row.get('safety'), dict) and row['safety'].keys() == set(COUNTERS), 'safety counters')
    require(_finite(row.get('safety_refreshed_through_s')), 'safety frontier')
    for name in ('physical_shield_evaluated', 'strict_conservation_ok', 'event_time_balance_ok'):
        require(type(row.get(name)) is bool, name)
    production = key[0] == 'production'
    for name, value in row['safety'].items():
        applicable = production or name not in {'cbf_violations', 'cbf_unapplied_interventions'}
        require(_counter(value) if applicable else value is None, name)
    for name in ('cbf_evaluations', 'cbf_recheck_evaluations', 'eligible_planar_motion_steps'):
        require(name in row and (_counter(row[name]) if production else row[name] is None), name)
    if production:
        require(row['physical_shield_evaluated'] is (row['cbf_evaluations'] > 0), 'physical_shield_evaluated')
        native = row.get('native_shield_sha256')
        require(_sha(native) and any(value == native for path, value in frozen['source_sha256'].items()
                                     if 'adaptive_traffic_core' in path and Path(path).suffix in {'.dll', '.so', '.dylib', '.pyd'}),
                'native shield SHA-256')
        for name in ('cbf_safe_stops', 'cbf_speed_interventions'):
            require(_counter(row.get(name)), name)
        for audit, option in (('online_crc_lns_audit', 'enable_online_crc_lns'),
                              ('dynamic_recovery_audit', 'enable_dynamic_recovery')):
            require(isinstance(row.get(audit), dict) and row[audit].get('enabled') is spec['options'][option], audit)
        if spec['options']['enable_dynamic_recovery']:
            require(row['dynamic_recovery_audit'].get('commitment_violations') == row['safety']['hard_tier_preempt_violations'],
                    'commitment violations')
        for window in WINDOWS:
            endpoints = row.get(window, {})
            require(endpoints.keys() == set(PRODUCTION_ENDPOINTS), window)
            for name, value in endpoints.items():
                if name == 'wheelset_rework_mean_admission_wait_s' and endpoints['wheelset_rework_admitted'] == 0:
                    require(value is None, name)
                else:
                    require(_finite(value) and value >= 0, f'{window}.{name}')
            rw, nr = endpoints['wheelset_rework_offered'], endpoints['non_rework_offered']
            done, non = endpoints['wheelset_rework_completions'], endpoints['non_rework_completions']
            require(done <= endpoints['wheelset_rework_admitted'] <= rw and non <= nr
                    and done + non == endpoints['wagon_completions'] and rw + nr == endpoints['offered_wagons']
                    and rw - done == endpoints['wheelset_rework_unfinished_count']
                    and endpoints['wheelset_rework_completion_rate'] == (done / rw if rw else 0.), 'class totals')
        require(_finite(row.get('completed_wagon_bom_coverage')) or
                (row.get('completed_wagon_bom_coverage') is None and row['followup_end']['wagon_completions'] == 0), 'BOM coverage')
    else:
        require(row['physical_shield_evaluated'] is False and all(name in row and row[name] is None
                for name in ('native_shield_sha256', 'completed_wagon_bom_coverage')), 'G3 applicability')
        require(all(_finite(row.get('shift_end', {}).get(name)) for name in SATURATED_METRICS), 'saturated endpoints')


def _validated_rows(saved, frozen, protocol_hash):
    plan = {tuple(spec['case']): spec for spec in frozen['case_specs']}
    if (saved.get('frozen_protocol_sha256') != protocol_hash or saved.get('smoke') is not frozen['smoke']
            or saved.get('development') is not frozen['development'] or saved.get('schema') != SCHEMA
            or saved.get('expected_runs') != len(plan) or saved.get('seeds') != frozen['seeds']
            or saved.get('source_file_count') != len(frozen['source_sha256']) or saved.get('workers') != frozen['workers']
            or not isinstance(saved.get('runs'), list)):
        raise ValueError('Saved rows belong to a different W3 protocol')
    rows = {}
    for row in saved['runs']:
        if not isinstance(row, dict) or not isinstance(row.get('case'), list) or len(row['case']) != 5:
            raise ValueError('Malformed saved case')
        key = tuple(row['case'])
        if key not in plan or key in rows:
            raise ValueError(f'Unassigned or duplicate W3 case {key}')
        _validate_row(row, plan[key], frozen, protocol_hash)
        rows[key] = row
    return rows


def _spec_digest(path):
    return sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest()


def validate_confirmation(blind, spec_path):
    if (blind.get('smoke') is not False or blind.get('panel_complete') is not True
            or blind.get('expected_runs') != BLIND_RUNS or not isinstance(blind.get('runs'), list)
            or len(blind['runs']) != BLIND_RUNS or blind.get('safety_failures') != []):
        raise ValueError('W3 requires all 680 blind cases and zero safety failures')
    frozen = freeze(spec_path, require_existing=True)
    protocol_hash = _spec_digest(spec_path)
    rows = _validated_rows(blind, frozen, protocol_hash)
    if set(rows) != {tuple(key) for key in frozen['assignment']}:
        raise ValueError('W3 confirmation is missing assigned cases')
    safety = _safety(list(rows.values()), frozen['suite_schema'])
    if (not all(g['passed'] for g in safety.values()) or blind.get('safety_pass') is not True
            or blind.get('applicable_safety_split') != safety):
        raise ValueError('W3 confirmation fails safety verification')
    comparisons = paired(list(rows.values()), frozen['seeds'], frozen['comparisons'])
    if blind.get('comparisons') != comparisons or blind.get('primary_gates') != _primary_gates(comparisons):
        raise ValueError('W3 confirmation comparison family or results differ from the seal')
    return blind


def _primary_gates(comparisons):
    return {r['cell']: r['mean_delta'] > 0 and r['p_holm'] <= .05 for r in comparisons
            if r['track'] == 'track1' and r['window'] == 'shift_end' and r['metric'] == 'wagon_completions'
            and r['arm'] == RECOVERY and r['reference_arm'] == T6_BASE and r['cell'] in {D1, D2, S3}}


def _check_worker_sources(expected):
    if source_hashes() != expected:
        raise ValueError('Worker runtime sources or loaded native binaries differ from the seal')


def _initialize_worker(frozen, protocol_hash):
    global _WORKER_CASES, _WORKER_PROTOCOL_HASH
    _check_worker_sources(frozen['source_sha256'])
    _WORKER_CASES = {tuple(spec['case']): digest(spec) for spec in frozen['case_specs']}
    _WORKER_PROTOCOL_HASH = protocol_hash


def run_panel(out_dir, *, workers=None, smoke=False, dev=False, resume=False):
    started = perf_counter()
    spec_path, output = out_dir / SPEC, out_dir / (DEV_OUTPUT if dev else OUTPUT)
    if not (smoke or dev) and workers not in (None, WORKERS):
        raise ValueError('Blind worker count is sealed')
    workers = WORKERS if workers is None else workers
    with _panel_lock(output):
        frozen = (protocol(dev=True, workers=workers) if dev else
                  freeze(spec_path, smoke=smoke, require_existing=not smoke, workers=workers))
        spec_bytes = None if dev else spec_path.read_bytes()
        if spec_bytes is not None and json.loads(spec_bytes) != frozen:
            raise ValueError('Frozen protocol changed during validation')
        protocol_hash = digest(frozen) if dev else _spec_digest(spec_path)
        plan = [tuple(key) for key in frozen['assignment']]
        rows = {}
        if output.exists():
            if not resume:
                raise FileExistsError(output)
            rows = _validated_rows(json.loads(output.read_bytes()), frozen, protocol_hash)
        metadata = dict(schema=SCHEMA, smoke=smoke, development=dev, seeds=frozen['seeds'], expected_runs=len(plan),
                        frozen_protocol_sha256=protocol_hash, source_file_count=len(frozen['source_sha256']), workers=workers)
        pending = [spec for spec in frozen['case_specs'] if tuple(spec['case']) not in rows]
        if pending:
            with ProcessPoolExecutor(max_workers=min(workers, len(pending)), initializer=_initialize_worker,
                                     initargs=(frozen, protocol_hash)) as pool:
                jobs = {pool.submit(worker, spec, protocol_hash): spec for spec in pending}
                for future in as_completed(jobs):
                    spec = jobs[future]
                    key = tuple(spec['case'])
                    row = future.result()
                    _validate_row(row, spec, frozen, protocol_hash)
                    rows[key] = row
                    _dump(output, dict(**metadata, panel_complete=False, runs=[rows[k] for k in plan if k in rows]))
                    print(f'{len(rows)}/{len(plan)} {key} {row["wall_s"]:.2f}s', flush=True)
        _check_worker_sources(frozen['source_sha256'])
        if not dev and protocol_hash != _spec_digest(spec_path):
            raise ValueError('Frozen spec file changed while running the panel')
        ordered = [rows[key] for key in plan]
        schema = frozen['suite_schema']
        safety = _safety(ordered, schema)
        failures = [r['case'] for r in ordered if not _safety([r], schema)[r['case'][0]]['passed']]
        comparison = paired(ordered, frozen['seeds'], frozen['comparisons'])
        payload = dict(**metadata, panel_complete=True, runs=ordered, applicable_safety_split=safety,
                       safety_pass=not failures, safety_failures=failures, comparisons=comparison,
                       primary_gates=_primary_gates(comparison), wall_s=perf_counter() - started)
        if dev:
            payload['development_protocol'] = frozen
        _dump(output, payload)
        if failures:
            raise RuntimeError('Safety gate failed. See the completed audit artifact.')
        return payload


def main():
    parser = ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument('--stage', choices=('freeze', 'blind'))
    choice.add_argument('--smoke', action='store_true')
    choice.add_argument('--dev', action='store_true')
    parser.add_argument('--out-dir', type=Path)
    parser.add_argument('--workers', type=int)
    parser.add_argument('--resume', action='store_true')
    args = parser.parse_args()
    if (args.workers is not None and args.workers < 1) or (args.smoke and args.out_dir is None):
        parser.error('Positive workers and an explicit smoke output directory are required')
    if args.stage and args.workers not in (None, WORKERS):
        parser.error('Blind worker count is sealed')
    out_dir = (args.out_dir or HERE).resolve()
    if args.smoke and (out_dir == HERE or HERE in out_dir.parents):
        parser.error('Smoke artifacts require a separate output directory')
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.stage == 'freeze':
        with _panel_lock(out_dir / OUTPUT):
            freeze(out_dir / SPEC)
    else:
        result = run_panel(out_dir, workers=args.workers, smoke=args.smoke, dev=args.dev, resume=args.resume)
        print(json.dumps({k: result[k] for k in ('panel_complete', 'expected_runs', 'safety_pass', 'wall_s')}))


if __name__ == '__main__':
    main()
