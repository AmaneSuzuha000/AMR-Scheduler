"""Certified integer head/tail and preemptive-flow bounds for the nested M2-Ext DAG."""
from __future__ import annotations

import os
for _name in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[_name] = '1'

import argparse
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
import json
from math import floor, ceil
from pathlib import Path
import sys
from time import perf_counter

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import maximum_flow
from amr_sched.rf_mars.kitting_dag import Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.order_release import build_release_workload
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine


@dataclass(frozen=True)
class Operation:
    id: str
    stage: str
    p: int
    h: int
    q: int
    release: int


def engine_options():
    return dict(conflict_lock_mode='boundary', bay_capacity_mode='g4_parallel_bays',
                fleet_model='non_nested_5class', dispatch_chaining=True,
                admission_control_mode='escrow_gated', physical_feedback=True,
                kitting_mode='hybrid_kitting', process_topology_mode='nested_blocks',
                wms_inventory_mode='strict_causal', asrs_physical_dispatch=True)


def extract_mandatory_dag(engine):
    """Read the runtime's nominal durations, assigned ports and parallel bay capacities.

    Floor each optimistic duration and transfer to integer seconds. Rework is
    optional and excluded by the nominal runtime API. The nested wheelset branch
    forks at bogie teardown and joins bogie core before bogie reassembly.
    """
    stages = ('disassembly', 'bogie_disassemble', 'bogie_core', 'wheelset',
              'bogie_reassemble', 'coupler', 'brake_valve', 'assembly')
    physical = {s: ('bogie' if s.startswith('bogie_') else s) for s in stages}
    pools = {s: engine._bay_capacities.get(s, 1) * len(engine.topology.facilities[physical[s]])
             for s in stages}
    operations, arcs = [], []
    for wagon in engine.wagons.values():
        durations = {s: floor(engine._duration(wagon, s, nominal=True)) for s in stages}

        def transfer(a, b, component):
            source = engine._stage_out_port(physical[a], engine._wagon_facility(physical[a], wagon))
            target = engine._wagon_facility(physical[b], wagon)
            options = [distance + 2 * engine.minimum_dock_service_s(vehicle)
                       for vehicle in engine._planning_classes
                       if vehicle.permits(component, 1)
                       and (distance := engine.router.distance(vehicle, source, target)) is not None]
            if not options:
                raise ValueError(f'No mandatory transfer route for {component}')
            return floor(min(options))

        edges = [('disassembly', 'bogie_disassemble', transfer('disassembly', 'bogie_disassemble', 'bogie')),
                 ('bogie_disassemble', 'bogie_core', 0),
                 ('bogie_disassemble', 'wheelset', transfer('bogie_disassemble', 'wheelset', 'wheelset')),
                 ('bogie_core', 'bogie_reassemble', 0),
                 ('wheelset', 'bogie_reassemble', transfer('wheelset', 'bogie_reassemble', 'wheelset')),
                 ('bogie_reassemble', 'assembly', transfer('bogie_reassemble', 'assembly', 'bogie'))]
        for branch in ('coupler', 'brake_valve'):
            edges.extend([('disassembly', branch, transfer('disassembly', branch, branch)),
                          (branch, 'assembly', transfer(branch, 'assembly', branch))])
        heads = dict.fromkeys(stages, int(wagon.spec.release_s))
        for stage in stages:
            for a, b, lag in edges:
                if a == stage:
                    heads[b] = max(heads[b], heads[a] + durations[a] + lag)
        tails = dict.fromkeys(stages, 0)
        for stage in reversed(stages):
            tails[stage] = max((lag + durations[b] + tails[b] for a, b, lag in edges if a == stage), default=0)
        prefix = str(wagon.spec.id)
        operations.extend(Operation(f'{prefix}/{s}', s, durations[s], heads[s], tails[s],
                                    int(wagon.spec.release_s)) for s in stages)
        arcs.extend({'from': f'{prefix}/{a}', 'to': f'{prefix}/{b}', 'lag': lag} for a, b, lag in edges)
    return operations, pools, arcs


def energetic_bound(operations, pools):
    cp = max(op.h + op.p + op.q for op in operations)
    bound = cp
    for stage, capacity in pools.items():
        ops = [op for op in operations if op.stage == stage]
        for head in sorted({op.h for op in ops}):
            for tail in sorted({op.q for op in ops}):
                demand = sum(op.p for op in ops if op.h >= head and op.q >= tail)
                if demand:
                    bound = max(bound, head + tail + (demand + capacity - 1) // capacity)
    return cp, bound


def flow_network(operations, capacity, horizon):
    points = sorted({value for op in operations for value in (op.h, horizon - op.q)})
    intervals = [(a, b) for a, b in zip(points, points[1:]) if a < b]
    sink = 1 + len(operations) + len(intervals)
    edges = []
    for index, op in enumerate(operations, 1):
        edges.append((0, index, op.p))
        for offset, (a, b) in enumerate(intervals, 1 + len(operations)):
            if op.h <= a and b <= horizon - op.q:
                edges.append((index, offset, b - a))
    for offset, (a, b) in enumerate(intervals, 1 + len(operations)):
        edges.append((offset, sink, capacity * (b - a)))
    matrix = csr_matrix(([c for _, _, c in edges], ([a for a, _, _ in edges], [b for _, b, _ in edges])),
                        shape=(sink + 1, sink + 1), dtype='int64')
    return matrix, edges, sink


def stage_flow(operations, capacity, horizon, *, certificate=False):
    matrix, edges, sink = flow_network(operations, capacity, horizon)
    result = maximum_flow(matrix, 0, sink, method='dinic')
    demand = sum(op.p for op in operations)
    if not certificate:
        return int(result.flow_value) == demand
    residual = (matrix - result.flow).tocsr()
    reachable, queue = {0}, deque([0])
    while queue:
        node = queue.popleft()
        for index in range(residual.indptr[node], residual.indptr[node + 1]):
            neighbor = int(residual.indices[index])
            if residual.data[index] > 0 and neighbor not in reachable:
                reachable.add(neighbor)
                queue.append(neighbor)
    cut_capacity = sum(c for a, b, c in edges if a in reachable and b not in reachable)
    return dict(stage=operations[0].stage, H_infeasible=horizon, total_demand=demand,
                max_flow=int(result.flow_value), cut_capacity=cut_capacity,
                cut_deficit=demand - cut_capacity, source_side=sorted(reachable))


def verify_cut_certificate(certificate, operations, pools):
    """Rebuild the integer network and check the supplied cut independently of the solver."""
    ops = [op for op in operations if op.stage == certificate['stage']]
    _, edges, sink = flow_network(ops, pools[certificate['stage']], certificate['H_infeasible'])
    source_side = set(certificate['source_side'])
    capacity = sum(c for a, b, c in edges if a in source_side and b not in source_side)
    demand = sum(op.p for op in ops)
    return (0 in source_side and sink not in source_side
            and source_side <= set(range(sink + 1))
            and capacity == certificate['cut_capacity'] == certificate['max_flow']
            and demand == certificate['total_demand']
            and demand - capacity == certificate['cut_deficit'] > 0)


def benchmark(wagons=10, seed=0):
    started = perf_counter()
    if wagons < 1:
        raise ValueError('wagons must be positive')
    # Fixed 50/day release tape, prefix selected identically for both feasible arms.
    tape = build_release_workload(seed, daily_wagons=50, days=ceil(wagons / 50))
    workload = Workload(tape.wagons[:wagons])
    horizon = max(w.release_s for w in workload.wagons) + 3 * 86400
    config = RunConfig(fleet_size=19, horizon_s=horizon, seed=seed, record_trace=False)
    from tools.benchmark_v400_sota_suite import _arm_options
    runs = []
    operations = pools = arcs = None
    for arm in ('M2-Ext', 'M4_V5'):
        engine = RFMarsEngine('railway03_slp', workload, config, **engine_options(), **_arm_options(arm))
        if operations is None:
            operations, pools, arcs = extract_mandatory_dag(engine)
        engine.run(horizon)
        finished = [w.completed_s for w in engine.wagons.values() if w.completed_s is not None]
        feasible = (len(finished) == wagons and engine.collisions == 0 and engine.capability_violations == 0
                    and all(w.precedence_violations() == 0 for w in engine.wagons.values()))
        runs.append(dict(arm=arm, completed=len(finished), feasible=feasible,
                         makespan=ceil(max(finished)) if feasible else None))
    feasible_runs = [run['makespan'] for run in runs if run['feasible']]
    if not feasible_runs:
        raise AssertionError('No verified feasible simulation upper bound')
    upper = min(feasible_runs)
    cp, energy = energetic_bound(operations, pools)
    if energy > upper:
        raise AssertionError('Lower bound exceeds feasible upper bound')
    low, high = energy, upper
    grouped = {stage: [op for op in operations if op.stage == stage] for stage in pools}
    while low < high:
        mid = (low + high) // 2
        if all(stage_flow(ops, pools[stage], mid) for stage, ops in grouped.items()):
            high = mid
        else:
            low = mid + 1
    certificates = []
    for stage, ops in grouped.items():
        cut = stage_flow(ops, pools[stage], low - 1, certificate=True)
        if cut['cut_deficit'] > 0:
            assert verify_cut_certificate(cut, operations, pools)
            certificates.append(cut)
    assert certificates, 'Tightest infeasible horizon requires a verified cut'
    assert cp <= energy <= low <= upper
    naive = max(sum(op.p for op in ops) for ops in grouped.values())
    return dict(wagons=wagons, seed=seed, release_policy='uniform_50_per_day_prefix',
                LB_naive=naive, LB_naive_definition='max single-stage workload with parallel-pool counts omitted (diagnostic)',
                LB_naive_is_certified=False,
                LB_CP=cp, LB_E=energy, LB_flow=low, LB_certified=max(cp, energy, low), UB=upper,
                gap_pct=100 * (upper - low) / low, runtime_s=perf_counter() - started,
                cut_certificates=certificates, feasible_runs=runs, pools=pools,
                operations=[asdict(op) for op in operations], precedence_arcs=arcs)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wagons', default='10,20,50')
    parser.add_argument('--workers', type=int, default=3)
    parser.add_argument('--out-json', type=Path)
    args = parser.parse_args(argv)
    counts = [int(value) for value in args.wagons.split(',')]
    with ProcessPoolExecutor(max_workers=max(1, min(args.workers, len(counts)))) as pool:
        rows = list(pool.map(benchmark, counts))
    encoded = json.dumps(dict(benchmark='W7_certified_nested_DAG', rows=rows), indent=2, allow_nan=False)
    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(encoded + '\n', encoding='utf-8')
    else:
        print(encoded)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

