"""Single-tick surrogate alignment diagnostic on full-tape live session forks.

All deltas are candidate minus incumbent. Sampling is uniform within each
(stratum, seed, population, move_type) cell, with balanced cell allocation.
The in-memory dispatch continuation is compiled from the installed engine's
own method so reservation, assignment, deferral and retry logic stay identical.
"""
from __future__ import annotations

import argparse
import ast
import copy
import inspect
import json
import math
import random
import struct
import sys
import textwrap
from bisect import bisect_right
from collections import defaultdict
from dataclasses import asdict, replace
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from itertools import count
from pathlib import Path
from threading import Lock, RLock
from time import perf_counter
from types import MappingProxyType

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.benchmark_stage_e_confirmatory import (  # noqa: E402
    STRATA_SPECS, materialize_tape,
)
from amr_sched.algorithms.rolling_exact_repair import (  # noqa: E402
    _make_feasibility_checker, run_ils_rh_competitor, run_m0_bnb_repair,
)
from amr_sched.algorithms.unified_dual_coord import UnifiedCoordConfig  # noqa: E402
from amr_sched.rf_mars.simulator import RunConfig  # noqa: E402
from amr_sched.unified_runtime import rf_mars_engine as engine_module  # noqa: E402
from amr_sched.unified_runtime.objective_contract import GlobalObjectiveEvaluator  # noqa: E402
from amr_sched.unified_runtime.bottleneck_predictor import CausalBottleneckPredictor  # noqa: E402
from amr_sched.unified_runtime.session import UnifiedSession  # noqa: E402
from amr_sched.unified_runtime.shift_takt import ShiftCalendar  # noqa: E402

ENDPOINT = 18000
CUTOFF = 7200
METRICS = ('weighted_tardiness_s', 'order_exposure_seconds', 'residual_work_s', 'deadhead_s')
POPULATIONS = ('accepted_improving', 'rejected_or_near_zero', 'random_feasible')
MOVES = ('order_only', 'carrier_swap', 'selection_swap')
TRAJECTORIES = (
    ('R1_19', 13101), ('R1_19', 13102), ('R5_Cal_20_Tight', 13301),
    ('S3_HeavyReworkSurge_Tight', 13401), ('S4_TightStock_Supply', 13501),
    ('R1_12', 13101), ('R1_12', 13102), ('S3_12', 13401),
)
BASE_STRATA = {'R1_12': 'R1_19', 'S3_12': 'S3_HeavyReworkSurge_Tight'}
ORIGINAL_GATE = engine_module.validate_and_commit_fast_tx


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def copy_mapping_proxy(value, memo):
    result = MappingProxyType(copy.deepcopy(dict(value), memo))
    memo[id(value)] = result
    return result


# These handlers apply only inside this standalone diagnostic process.
copy._deepcopy_dispatch[MappingProxyType] = copy_mapping_proxy
# Python 3.14's count exposes its exact integer state through repr.
copy._deepcopy_dispatch[count] = lambda value, memo: count(
    *(ast.literal_eval(arg) for arg in ast.parse(repr(value), mode='eval').body.args))
copy._deepcopy_dispatch[type(Lock())] = lambda value, memo: Lock()
copy._deepcopy_dispatch[type(RLock())] = lambda value, memo: RLock()


class DiagnosticPredictor(CausalBottleneckPredictor):
    """Trim chronological intervals with the same retained values in linear moves."""

    def _trim_history(self, cut):
        for resource, intervals in tuple(self._history.items()):
            first = bisect_right(intervals, cut, key=lambda interval: interval[1])
            if first:
                del intervals[:first]
            if intervals:
                start, end, state = intervals[0]
                intervals[0] = (max(start, cut), end, state)
            else:
                self._history.pop(resource, None)


class DiagnosticSession(UnifiedSession):
    """Deep-copy native reservation state and rebind the entire writer graph."""

    def __deepcopy__(self, memo):
        other = object.__new__(type(self))
        memo[id(self)] = other
        engine = self._engine
        # Road graph and scenario are immutable during these experiments.
        for value in (self._scenario, engine.topology, engine.router):
            memo[id(value)] = value
        # MetricShield owns native pointers and a static-world cache. Each fork
        # receives a fresh native owner with the same cache capacity.
        shield = engine._headway.metric_shield
        if shield is not None:
            memo[id(shield)] = type(shield)(max_world_cache=shield._max_world_cache)
        calendar = engine.calendar
        new_calendar = type(calendar)(engine.closures, calendar.locks, calendar.table_type,
                                      calendar.follow_meta, calendar.follow_directions)
        new_calendar.restore(calendar.bookings, calendar.follow_bookings)
        memo[id(calendar)] = new_calendar
        memo[id(calendar.table)] = new_calendar.table
        new_calendar.__dict__.update(copy.deepcopy(calendar.__dict__, memo))
        other.__dict__.update(copy.deepcopy(self.__dict__, memo))
        return other


def make_session(stratum, seed):
    base = BASE_STRATA.get(stratum, stratum)
    spec = STRATA_SPECS[base]
    workload, overrides, tape = materialize_tape(base, seed, window_s=CUTOFF)
    # The constrained-fleet strata use fourfold arrival intensity to exercise
    # genuine job selection and kitting contention within the capture window.
    release_scale = 0.25 if stratum in BASE_STRATA else 1.0
    if release_scale != 1.0:
        workload = type(workload)(tuple(replace(w, release_s=int(w.release_s * release_scale))
                                        for w in workload.wagons))
        tape['wagons'] = [asdict(w) for w in workload.wagons]
        for shock in tape['timed_shocks']:
            shock['start_s'] = int(shock['start_s'] * release_scale)
            shock['end_s'] = int(shock['end_s'] * release_scale)
    tape['release_time_scale'] = release_scale
    session = DiagnosticSession.from_preset(
        f'alignment-{stratum}-{seed}', 'railway03_slp', preset='M2-Ext',
        workload=workload, config=RunConfig(seed=seed, fleet_size=12 if stratum in BASE_STRATA else spec['fleet'],
                                           horizon_s=ENDPOINT),
        tick_s=CUTOFF, frame_retention=1, shift_calendar=ShiftCalendar.preset(spec['hours']),
        repair_class_mix=spec['mix'], station_priority_mode='dual_critical_path',
        bay_capacities_override=spec['bays'], due_allowance_multiplier=spec['due'],
        fleet_model='non_nested_5class', physical_feedback=True, reservation_backend='native',
        causal_rework=True, enable_dynamic_recovery=True, enable_pdg_liveness=True,
        enable_r3_runtime=True, wms_inventory_mode='strict_causal', asrs_physical_dispatch=True,
        initial_inventory=spec['initial_inventory'], safety_stock=spec['safety_stock'],
        reorder_qty=spec['reorder_qty'], supply_dispatch_mode='joint', v400_coupling='orthogonal',
        deterministic_v400_budget=True, unified_coord_mode='camv_rh', enable_fast_cvcr_tx=True,
        unified_coord_config=UnifiedCoordConfig(repair_eval_budget=256), **overrides,
    )
    engine = session._engine
    engine._bottleneck_predictor.__class__ = DiagnosticPredictor
    if any(engine._repair_classes[int(wid)].value != val for wid, val in tape['repair_classes'].items()):
        raise RuntimeError('Materialized repair classes differ from live tape')
    if any(engine._rework.get((int(key.split(':')[0]), key.split(':')[1]), False) != val
           for key, val in tape['rework'].items()):
        raise RuntimeError('Materialized entity-keyed rework differs from live tape')
    return session, tape


def tape_fingerprint(session):
    engine = session._engine
    return digest(dict(workload=[vars(w) for w in engine.workload.wagons],
                       arrivals=sorted(engine._exogenous_arrivals.items()),
                       rework=sorted((wid, component, val) for (wid, component), val in engine._rework.items()),
                       classes=sorted((wid, val.value) for wid, val in engine._repair_classes.items()),
                       closures=[repr(c) for c in engine.closures],
                       hazards=repr(engine._physical_hazards)))


def build_dispatch_tail():
    method = engine_module.RFMarsEngine._dispatch_body
    tree = ast.parse(textwrap.dedent(inspect.getsource(method)))
    body = tree.body[0].body
    matches = [i for i, node in enumerate(body)
               if isinstance(node, ast.If) and ast.unparse(node.test) == "self.unified_coord_mode != 'off'"]
    if len(matches) != 1:
        raise RuntimeError('Cannot locate the unified dispatch continuation')
    tail = body[matches[0] + 1:]
    loaded = {node.id for statement in tail for node in ast.walk(statement)
              if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)}
    # Values actually present at this frontier are supplied as keyword arguments.
    return tail, loaded


TAIL, TAIL_LOADED = build_dispatch_tail()


def dispatch_context():
    frame = inspect.currentframe().f_back
    while frame is not None and frame.f_code is not engine_module.RFMarsEngine._dispatch_body.__code__:
        frame = frame.f_back
    if frame is None:
        raise RuntimeError('Gate is outside the live dispatch caller')
    return {key: value for key, value in frame.f_locals.items() if key in TAIL_LOADED}


def finish_dispatch(context, pairs):
    values = dict(context)
    values['requests'] = [engine_module.RouteRequest(jid, aid) for aid, jid in pairs]
    names = sorted(values)
    function = ast.FunctionDef(
        name='_resume_dispatch', args=ast.arguments(posonlyargs=[], args=[ast.arg(arg=n) for n in names],
                                                  kwonlyargs=[], kw_defaults=[], defaults=[]),
        body=copy.deepcopy(TAIL), decorator_list=[],
    )
    module = ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[]))
    namespace = dict(vars(engine_module))
    exec(compile(module, '<alignment dispatch continuation>', 'exec'), namespace)
    namespace['_resume_dispatch'](**values)


def freeze(session, context):
    memo = {}
    frozen = copy.deepcopy(session, memo)
    frozen_context = copy.deepcopy(context, memo)
    return frozen, frozen_context


def replay(frozen, context, pairs, mode='match_only'):
    branch, branch_context = freeze(frozen, context)
    before = tape_fingerprint(branch)
    engine = branch._engine
    engine.unified_coord_mode = mode
    engine.enable_fast_cvcr_tx = True
    engine._pending_tx_batch = None
    finish_dispatch(branch_context, pairs)
    branch.run(ENDPOINT)
    after = tape_fingerprint(branch)
    if before != after:
        raise RuntimeError('Full exogenous tape changed during replay')
    snapshot = GlobalObjectiveEvaluator.capture_session(branch, horizon_s=ENDPOINT, offer_cutoff_s=CUTOFF)
    result = GlobalObjectiveEvaluator.evaluate(snapshot).as_record()
    if result['constraint_status'] != 'PASS':
        raise RuntimeError(f"Replay constraint_status={result['constraint_status']}: {result['feasibility']}")
    values = {metric: float(result['objective'][metric]) for metric in METRICS[:3]}
    values['deadhead_s'] = float(engine._event_agv_s.get('moving_deadhead_s', 0.0))
    return dict(metrics=values, constraint_status=result['constraint_status'], tape_sha256=after)


def classify(incumbent, candidate):
    if candidate == incumbent:
        return None
    if set(candidate) == set(incumbent):
        return 'order_only'
    if {j for _, j in candidate} == {j for _, j in incumbent}:
        return 'carrier_swap'
    return 'selection_swap'


def candidate_populations(engine, incumbent, candidate, gate_kwargs, receipt, epoch):
    surrogate = gate_kwargs['surrogate_fn']
    state = inspect.getclosurevars(surrogate).nonlocals
    cfg = engine._unified_coord_cfg
    meta, dags = state['tx_job_meta'], state['wagon_dags']
    costs, intervals = state['pair_phys_costs'], state['pair_intervals']
    universe, defer = state['universe_jobs'], state['eff_defer']
    frame = inspect.currentframe().f_back
    # The gate wrapper's caller is the original unified dispatcher.
    while frame is not None and frame.f_code is not engine_module.RFMarsEngine._unified_coord_dispatch.__code__:
        frame = frame.f_back
    if frame is None:
        raise RuntimeError('Missing frozen matching outcome')
    outcome = frame.f_locals['outcome']
    edges = frame.f_locals['edge_map']
    feasible = _make_feasibility_checker(tuple(incumbent), tuple(incumbent), edges, universe,
                                         outcome.mandatory_jobs, cfg.disp_total_s, cfg.disp_trip_s)
    baseline = surrogate(incumbent)
    records = []
    seen = set()

    def add(seq, population, source, accepted=False):
        seq = tuple(seq)
        move = classify(tuple(incumbent), seq)
        key = population, seq
        if move is None or key in seen or not feasible(seq):
            return
        delta = surrogate(seq) - baseline
        if population == 'accepted_improving' and not (accepted and delta < -1.0):
            return
        if population == 'rejected_or_near_zero' and not -1.0 <= delta <= 50.0:
            return
        seen.add(key)
        records.append(dict(epoch=epoch, tick_s=float(engine.now), population=population, move_type=move,
                            source=source, incumbent_pairs=list(incumbent), candidate_pairs=list(seq),
                            f_incumbent=baseline, delta_f_dag=delta,
                            mandatory_jobs=sorted(outcome.mandatory_jobs),
                            selection_competition=bool(outcome.selection_competition),
                            kitting_jobs=sum(bool(m.get('last_kit')) for m in meta.values())))

    add(candidate, 'accepted_improving', 'CAMV_RH', receipt.accepted)
    common = dict(disp_total_s=cfg.disp_total_s, disp_trip_s=cfg.disp_trip_s,
                  max_evals=cfg.repair_eval_budget, defer_s=defer, cfg=engine._action_marginal_cfg,
                  selection_competition=outcome.selection_competition)
    args = (incumbent, incumbent, edges, meta, dags, costs, intervals, universe,
            outcome.mandatory_jobs, float(engine.now))
    ils = run_ils_rh_competitor(*args, aged_threshold_s=cfg.aged_threshold_s, **common)
    bnb = run_m0_bnb_repair(incumbent, edges, meta, dags, costs, intervals, universe,
                           outcome.mandatory_jobs, float(engine.now), **common)
    for source, seq in (('B_ils_rh', ils.pairs), ('M0_BnB', bnb.pairs)):
        check = ORIGINAL_GATE(engine, incumbent, seq, **gate_kwargs)
        add(seq, 'accepted_improving', source, check.accepted)
    rho = frame.f_locals['job_relief']
    rho_order = sorted(incumbent, key=lambda p: (0 if meta[p[1]]['job_age_s'] >= cfg.aged_threshold_s else 1,
                                                -rho[p[1]], p))
    add(rho_order, 'rejected_or_near_zero', '-rho_j')
    # Deterministic, objective-independent perturbation stream from this frontier.
    rng = random.Random(f'alignment/{engine.config.seed}/{epoch}')
    perturbations = []
    for _ in range(4):
        seq = list(incumbent)
        rng.shuffle(seq)
        perturbations.append(('permutation', seq))
    index_pairs = [(i, j) for i in range(len(incumbent)) for j in range(i + 1, len(incumbent))]
    rng.shuffle(index_pairs)
    for i, j in index_pairs[:12]:
        seq = list(incumbent)
        (a, x), (b, y) = seq[i], seq[j]
        seq[i], seq[j] = (a, y), (b, x)
        perturbations.append(('carrier_2swap', seq))
    selected = {j for _, j in incumbent}
    swaps = [(i, jid) for i in range(len(incumbent)) for jid in universe if jid not in selected]
    rng.shuffle(swaps)
    for i, jid in swaps[:24]:
        seq = list(incumbent)
        seq[i] = (seq[i][0], jid)
        perturbations.append(('unselected_1swap', seq))
    for source, seq in perturbations:
        add(seq, 'rejected_or_near_zero', source)
        add(seq, 'random_feasible', source)
    return records


class StopTrajectory(Exception):
    pass


def aa_verification():
    session, _ = make_session(*TRAJECTORIES[0])
    checks = []

    def gate(engine, incumbent, candidate, **kwargs):
        if 600 <= engine.now <= 6600 and len(incumbent) >= 2 and len(checks) < 2:
            frozen, context = freeze(session, dispatch_context())
            # Prevent diagnostic interception in the continuation branches.
            engine_module.validate_and_commit_fast_tx = ORIGINAL_GATE
            try:
                a = replay(frozen, context, incumbent)
                b = replay(frozen, context, incumbent)
            finally:
                engine_module.validate_and_commit_fast_tx = gate
            equal = all(struct.pack('!d', a['metrics'][m]) == struct.pack('!d', b['metrics'][m]) for m in METRICS)
            if not equal or a['tape_sha256'] != b['tape_sha256']:
                raise RuntimeError('A/A exact identity verification failed')
            checks.append(dict(tick_s=float(engine.now), incumbent_pairs=incumbent,
                               aa_verified=True, branch_a=a, branch_b=b))
            if len(checks) == 2:
                raise StopTrajectory
        return ORIGINAL_GATE(engine, incumbent, candidate, **kwargs)

    engine_module.validate_and_commit_fast_tx = gate
    try:
        session.run(6600)
    except StopTrajectory:
        pass
    finally:
        engine_module.validate_and_commit_fast_tx = ORIGINAL_GATE
    if len(checks) < 2:
        raise RuntimeError('Fewer than two live A/A epochs found')
    return checks


def scan_trajectory(task):
    stratum, seed = task
    session, tape = make_session(stratum, seed)
    rows = []
    epoch = 0

    def gate(engine, incumbent, candidate, **kwargs):
        nonlocal epoch
        epoch += 1
        receipt = ORIGINAL_GATE(engine, incumbent, candidate, **kwargs)
        if 600 <= engine.now <= 6600 and len(incumbent) >= 2:
            candidates = candidate_populations(engine, incumbent, candidate, kwargs, receipt, epoch)
            for row in candidates:
                row.update(stratum=stratum, seed=seed)
            rows.extend(candidates)
        return receipt

    engine_module.validate_and_commit_fast_tx = gate
    try:
        session.run(6600)
    finally:
        engine_module.validate_and_commit_fast_tx = ORIGINAL_GATE
    return dict(stratum=stratum, seed=seed, rows=rows, tape_sha256=digest(tape))


def balanced_sample(catalogue, maximum):
    cells = defaultdict(list)
    for row in catalogue:
        cells[(row['population'], row['move_type'], row['stratum'], row['seed'])].append(row)
    rng = random.Random(20260601)
    keys = sorted(cells)
    rng.shuffle(keys)
    counts = dict.fromkeys(keys, 0)
    # Round-robin over population and move type first, then independent trajectories.
    groups = defaultdict(list)
    for key in keys:
        groups[key[:2]].append(key)
    group_keys = sorted(groups)
    rng.shuffle(group_keys)
    while sum(counts.values()) < min(maximum, len(catalogue)):
        progress = False
        for group in group_keys:
            available = [key for key in groups[group] if counts[key] < len(cells[key])]
            if available and sum(counts.values()) < maximum:
                key = min(available, key=lambda k: counts[k])
                counts[key] += 1
                progress = True
        if not progress:
            break
    selected, audit = [], []
    for key in sorted(cells):
        population = cells[key]
        count = counts[key]
        probability = count / len(population)
        audit.append(dict(population=key[0], move_type=key[1], stratum=key[2], seed=key[3],
                          available=len(population), sampled=count, sampling_probability=probability))
        for row in rng.sample(population, count):
            selected.append(dict(row, sampling_probability=probability))
    # Stable random subset independent of measured long-horizon outcomes.
    sensitivity = set(random.Random(20260602).sample(range(len(selected)), min(12, len(selected))))
    for i, row in enumerate(selected):
        row.update(intervention_id=i, sensitivity_selected=i in sensitivity)
    return selected, audit


def replay_trajectory(task):
    stratum, seed, selected = task
    session, _ = make_session(stratum, seed)
    by_epoch = defaultdict(list)
    for row in selected:
        by_epoch[row['epoch']].append(row)
    epoch = 0
    results = []

    def gate(engine, incumbent, candidate, **kwargs):
        nonlocal epoch
        epoch += 1
        if epoch in by_epoch:
            frozen, context = freeze(session, dispatch_context())
            fingerprint = tape_fingerprint(frozen)
            engine_module.validate_and_commit_fast_tx = ORIGINAL_GATE
            try:
                baseline = replay(frozen, context, incumbent)
                camv_baseline = None
                treatments = {}
                camv_treatments = {}
                for row in by_epoch[epoch]:
                    if tuple(map(tuple, row['incumbent_pairs'])) != tuple(incumbent) or row['tick_s'] != engine.now:
                        raise RuntimeError('Replay frontier differs from sampled live frontier')
                    pairs = tuple(map(tuple, row['candidate_pairs']))
                    delta = kwargs['surrogate_fn'](pairs) - kwargs['surrogate_fn'](incumbent)
                    if delta != row['delta_f_dag']:
                        raise RuntimeError('Replay frozen surrogate differs from sampled objective')
                    if pairs not in treatments:
                        treatments[pairs] = replay(frozen, context, pairs)
                    treatment = treatments[pairs]
                    if baseline['tape_sha256'] != treatment['tape_sha256'] or fingerprint != treatment['tape_sha256']:
                        raise RuntimeError('Intervention branches differ in full exogenous tape')
                    record = dict(row, branch_a=baseline, branch_b=treatment, paired_tape_equal=True,
                                  delta_y={m: treatment['metrics'][m] - baseline['metrics'][m] for m in METRICS})
                    if row['sensitivity_selected']:
                        if camv_baseline is None:
                            camv_baseline = replay(frozen, context, incumbent, 'camv_rh')
                        if pairs not in camv_treatments:
                            camv_treatments[pairs] = replay(frozen, context, pairs, 'camv_rh')
                        camv_treatment = camv_treatments[pairs]
                        record['sensitivity'] = dict(
                            branch_a=camv_baseline, branch_b=camv_treatment,
                            delta_y={m: camv_treatment['metrics'][m] - camv_baseline['metrics'][m] for m in METRICS})
                    results.append(record)
            finally:
                engine_module.validate_and_commit_fast_tx = gate
        if len(results) == len(selected):
            raise StopTrajectory
        return ORIGINAL_GATE(engine, incumbent, candidate, **kwargs)

    engine_module.validate_and_commit_fast_tx = gate
    try:
        session.run(6600)
    except StopTrajectory:
        pass
    finally:
        engine_module.validate_and_commit_fast_tx = ORIGINAL_GATE
    if len(results) != len(selected):
        raise RuntimeError('Selected interventions missing from replay trajectory')
    return results


def ranks(values):
    order = sorted(range(len(values)), key=values.__getitem__)
    result = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i + 1
        while j < len(order) and values[order[i]] == values[order[j]]:
            j += 1
        for k in range(i, j):
            result[order[k]] = (i + 1 + j) / 2
        i = j
    return result


def correlation(x, y):
    if len(x) < 2:
        return None
    mx, my = sum(x) / len(x), sum(y) / len(y)
    cross = sum((a - mx) * (b - my) for a, b in zip(x, y))
    denominator = math.sqrt(sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y))
    return cross / denominator if denominator else None


def statistics_for(rows, metric):
    n = len(rows)
    x = [r['delta_f_dag'] for r in rows]
    y = [r['delta_y'][metric] for r in rows]
    concordant = discordant = tie_x = tie_y = tie_either = 0
    for i in range(n):
        for j in range(i):
            dx, dy = x[i] - x[j], y[i] - y[j]
            tie_x += dx == 0
            tie_y += dy == 0
            tie_either += dx == 0 or dy == 0
            concordant += dx * dy > 0
            discordant += dx * dy < 0
    total = n * (n - 1) // 2
    denominator = math.sqrt((total - tie_x) * (total - tie_y))
    improving = [row['delta_y'][metric] for row in rows if row['delta_f_dag'] < 0]
    return dict(
        kendall_tau_b=(concordant - discordant) / denominator if denominator else None,
        spearman_rho=correlation(ranks(x), ranks(y)),
        tie_fraction=tie_either / total if total else None,
        outcome_zero_fraction=sum(v == 0 for v in y) / n if n else None,
        sign_agreement_rate=sum(v < 0 for v in improving) / len(improving) if improving else None,
        harm_rate=sum(v > 30.0 for v in improving) / len(improving) if improving else None,
        mean_delta=sum(y) / n if n else None,
    )


def percentile(values, fraction):
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lo = int(position)
    hi = min(lo + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (position - lo)


def summarize(rows, label):
    clusters = defaultdict(list)
    for row in rows:
        clusters[(row['stratum'], row['seed'])].append(row)
    keys = sorted(clusters)
    point = {metric: statistics_for(rows, metric) for metric in METRICS}
    samples = {metric: defaultdict(list) for metric in METRICS}
    rng = random.Random(f'alignment-bootstrap/{label}')
    for _ in range(1000):
        draw = [row for key in rng.choices(keys, k=len(keys)) for row in clusters[key]] if keys else []
        for metric in METRICS:
            for name, value in statistics_for(draw, metric).items():
                if value is not None:
                    samples[metric][name].append(value)
    for metric in METRICS:
        point[metric] = {
            name: dict(estimate=value,
                       ci95=[percentile(samples[metric][name], .025), percentile(samples[metric][name], .975)]
                       if samples[metric][name] and len(keys) >= 2 else None,
                       valid_bootstrap_resamples=len(samples[metric][name]))
            for name, value in point[metric].items()
        }
    return dict(n=len(rows), n_clusters=len(keys), improving_surrogate_n=sum(r['delta_f_dag'] < 0 for r in rows),
                outcomes=point)


def sensitivity_summary(rows):
    subset = [r for r in rows if 'sensitivity' in r]
    def sign(value):
        return (value > 0) - (value < 0)
    return dict(n=len(subset), outcomes={
        metric: dict(
            delta_sign_stability=sum(sign(r['delta_y'][metric]) == sign(r['sensitivity']['delta_y'][metric])
                                     for r in subset) / len(subset) if subset else None,
            match_only_sign_agreement_rate=statistics_for(subset, metric)['sign_agreement_rate'],
            camv_rh_sign_agreement_rate=statistics_for(
                [dict(r, delta_y=r['sensitivity']['delta_y']) for r in subset], metric)['sign_agreement_rate'])
        for metric in METRICS})


def execute_tasks(function, tasks, workers):
    if workers == 1:
        return [function(task) for task in tasks]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(function, tasks))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-json', type=Path, default=Path('docs/research/stage_f_surrogate_alignment.json'))
    parser.add_argument('--max-interventions', type=int, default=72)
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args()
    if args.max_interventions < 1 or args.workers < 1:
        parser.error('max-interventions and workers must be positive')
    started = perf_counter()
    aa = aa_verification()
    print('A/A exact identity verified at two live epochs', flush=True)
    scans = execute_tasks(scan_trajectory, TRAJECTORIES, args.workers)
    catalogue = [row for scan in scans for row in scan['rows']]
    selected, sampling = balanced_sample(catalogue, args.max_interventions)
    if not selected:
        raise RuntimeError('No feasible interventions found')
    print(f'Collected {len(catalogue)} candidates, selected {len(selected)} interventions', flush=True)
    grouped = defaultdict(list)
    for row in selected:
        grouped[(row['stratum'], row['seed'], row['epoch'])].append(row)
    # Epoch-sized tasks balance heavy constrained-fleet trajectories across workers
    # and reuse branch A for every candidate from the same frozen frontier.
    tasks = [(s, seed, rows) for (s, seed, epoch), rows in sorted(grouped.items())]
    batches = execute_tasks(replay_trajectory, tasks, args.workers)
    rows = sorted((row for batch in batches for row in batch), key=lambda r: r['intervention_id'])
    summary = {'overall': summarize(rows, 'overall')}
    for field, names in (('move_type', MOVES), ('population', POPULATIONS)):
        summary[field] = {name: summarize([r for r in rows if r[field] == name], name) for name in names}
    elapsed = perf_counter() - started
    report = dict(
        run_id='run_sol_p2_align', aa_verified=True, aa_checks=aa,
        followup_s=ENDPOINT, offer_cutoff_s=CUTOFF, capture_window_s=[600, 6600],
        continuation_policy=dict(unified_coord_mode='match_only', enable_fast_cvcr_tx=True),
        sensitivity_policy=dict(unified_coord_mode='camv_rh', enable_fast_cvcr_tx=True),
        bootstrap=dict(resamples=1000, unit=['stratum', 'seed'], method='trajectory-cluster percentile',
                       confidence=.95, undefined_statistics=None),
        statistical_definitions=dict(delta='candidate minus incumbent',
            tie_fraction='fraction of unordered pairs tied in delta_f_dag or delta_y',
            sign_agreement_rate='P(delta_y < 0 | delta_f_dag < 0)',
            harm_rate='P(delta_y > 30 | delta_f_dag < 0)',
            estimand='unweighted sampled intervention distribution',
            sampling='uniform without replacement within cells, deterministic balanced allocation across cells'),
        wall_clock_s=elapsed, runtime_target_s=180, runtime_target_met=elapsed <= 180,
        trajectories=[{k: v for k, v in scan.items() if k != 'rows'} for scan in scans],
        candidate_count=len(catalogue), intervention_count=len(rows), sampling_cells=sampling,
        summary=summary, continuation_sensitivity=sensitivity_summary(rows), interventions=rows,
    )
    encoded = json.dumps(report, indent=2, allow_nan=False)
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(encoded + '\n', encoding='utf-8')
    print(f"{'Group':30} {'N':>4} {'tau_b':>9} {'rho':>9} {'sign':>9} {'harm':>9} {'mean dT':>12}")
    groups = [('overall', summary['overall'])]
    groups.extend((name, block) for field in ('move_type', 'population') for name, block in summary[field].items())
    def display(value):
        return 'NA' if value is None else f'{value:.4f}'
    for name, block in groups:
        stats = block['outcomes']['weighted_tardiness_s']
        values = [display(stats[key]['estimate']) for key in
                  ('kendall_tau_b', 'spearman_rho', 'sign_agreement_rate', 'harm_rate', 'mean_delta')]
        print(f'{name:30} {block["n"]:4d} ' + ' '.join(f'{value:>9}' for value in values))
    print(f'{len(rows)} interventions, {elapsed:.2f}s, JSON written to {args.out_json}')


if __name__ == '__main__':
    main()
