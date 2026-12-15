"""Exact-reference benchmark for the static deterministic IS3AP common subproblem.

Solves each canonical instance with CP-SAT (joint supply enabled) plus a
production/AGV-only relaxation (material supply omitted) and independently
replays the returned schedule.  Results are restricted to the Level-0 common
domain; they are not bounds for the full dynamic AMR-Scheduler problem.
"""
from __future__ import annotations

import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.unified_runtime.is3ap_common import (  # noqa: E402
    canonical_is3ap_instances,
    replay_is3ap_solution,
    solve_is3ap_common,
)


def _hash(names):
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in names}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-json', type=Path, required=True)
    parser.add_argument('--time-limit-s', type=float, default=10.0)
    args = parser.parse_args(argv)
    sources = ('amr_sched/unified_runtime/is3ap_common.py', 'tools/benchmark_is3ap_common.py')
    hashes = _hash(sources)
    rows = []
    for instance in canonical_is3ap_instances():
        joint = solve_is3ap_common(instance, time_limit_s=args.time_limit_s, supply_enabled=True)
        relay = replay_is3ap_solution(instance, joint, supply_enabled=True)
        relaxed = solve_is3ap_common(instance, time_limit_s=args.time_limit_s, supply_enabled=False)
        relaxed_replay = replay_is3ap_solution(instance, relaxed, supply_enabled=False)
        rows.append({
            'instance': instance.name,
            'jobs': instance.jobs,
            'stations': instance.stations,
            'processing_s': [list(row) for row in instance.processing_s],
            'num_agv': instance.num_agv,
            'num_amr': instance.num_amr,
            'supply_strategy': instance.supply_strategy,
            'joint': {
                'status': joint.status,
                'optimal': joint.optimal,
                'makespan_s': joint.makespan_s,
                'bound_scope': joint.bound_scope,
                'wall_s': round(joint.wall_s, 6),
                'replay': relay,
            },
            'production_agv_relaxation': {
                'status': relaxed.status,
                'optimal': relaxed.optimal,
                'makespan_s': relaxed.makespan_s,
                'bound_scope': relaxed.bound_scope,
                'replay': relaxed_replay,
            },
            'relaxation_lower_bound_s': (
                None if relaxed.makespan_s is None else relaxed.makespan_s
            ),
            'supply_coupling_gap_s': (
                None if joint.makespan_s is None or relaxed.makespan_s is None
                else joint.makespan_s - relaxed.makespan_s
            ),
        })
    if hashes != _hash(sources):
        raise RuntimeError('IS3AP common benchmark sources changed during execution')
    report = {
        'study': 'stage_bplus_is3ap_common_reference',
        'status': 'EXACT_RESTRICTED_STATIC_SUBPROBLEM_REFERENCE',
        'simulated_benchmark': False,
        'bound_scope': {
            'exact_for': [
                'static deterministic fixed-permutation flow line',
                'continuous AMR replenishment',
                'one homogeneous AGV and one homogeneous AMR',
                'pull/no-buffer station occupancy',
                'collision-free, battery-free, no execution commitments',
            ],
            'joint_optimum_semantics': (
                'Exact global optimum of the restricted Level-0 static minimization domain (full '
                'route/order space inside that domain). It is a lower bound on the optimum of any '
                'further constraint-restricted Level-0 subproblem (adding constraints cannot lower '
                'the minimum), not a bound for the full dynamic heterogeneous AMR-Scheduler problem.'
            ),
            'relaxation_optimum_semantics': (
                'Removing AMR material-supply constraints enlarges the feasible set while '
                'keeping all Level-0 production/AGV constraints, so its exact optimum is a '
                'valid lower bound on the joint Level-0 optimum (and must be <= it). It is '
                'not a bound for the full AMR-Scheduler problem with traffic, safety, '
                'battery and commitment constraints.'
            ),
            'not_a_bound_for': [
                'dynamic online AMR-Scheduler problem',
                'heterogeneous five-class fleet with capability matrix',
                'battery reserve/charging calendar',
                'time-space reservations and physical safety shield',
                'irrevocable commitments and rework surges',
            ],
        },
        'feasible_domain_note': (
            'CP-SAT optimizes over the full routing/timing space of the Level-0 model '
            '(all permutations of AGV transportation tasks via AddCircuit, all AMR delivery '
            'orders via NoOverlap); it is not restricted to a k-path set or fixed route grammar. '
            'The reported relaxation is a genuine constraint deletion (AMR supply omitted), '
            'not an executable-feasible schedule for the full problem.'
        ),
        'source_sha256': hashes,
        'instances': rows,
    }
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    for row in rows:
        print(row['instance'], row['joint']['status'], row['joint']['makespan_s'],
              'relax', row['production_agv_relaxation']['makespan_s'],
              'replay', row['joint']['replay']['ok'])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
