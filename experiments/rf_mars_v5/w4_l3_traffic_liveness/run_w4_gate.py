"""Run the W4 OR × RL gate from the RF-MARS workspace (python -B)."""

import os

for variable in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ[variable] = '1'

import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import pickle
import sys
from time import perf_counter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
sys.path.insert(0, str(HERE))

from amr_sched.rf_mars.schema import FROZEN_MAP01, FROZEN_MAP02
from traffic_model import layout
from learning import DEV, OOD, SCALES, LEARN_HORIZON, imitation, optimize_cma, rl_train, spec, trial

BASE = ('PIBT_Baseline', 'Fixed_Phase_Batch', 'MaxPressure_DirGate', 'PDG_Tarjan_DeadlockGuard',
        'Guard_ResolveOnly', 'Guard_PreventOnly', 'Guard_FIFO')
LEARNED = ('CMAES_OnlineGuidance', 'SharedField_Supervised', 'SharedField_RL03',
           'RL03_GatesOnly', 'RL03_PriorityOnly')
GUARD = 'PDG_Tarjan_DeadlockGuard'
AUDIT = (GUARD, 'Oracle_OneGate', 'Oracle_Joint')


def execute(pool, jobs, label):
    print(f'{label}: {len(jobs)} episodes', flush=True)
    rows, labels = [], []
    for i, (row, sample) in enumerate(pool.map(trial, jobs, chunksize=1), 1):
        rows.append(row)
        labels.extend(sample)
        if i % 40 == 0 or i == len(jobs):
            print(f'{label}: {i}/{len(jobs)}', flush=True)
    return rows, labels


def short_audit(pool, split, seeds):
    return execute(pool, [spec(split, scale, seed, arm, regime=regime, horizon=LEARN_HORIZON,
                               mode='imitation' if split == 'DEV' and arm == 'Oracle_Joint' else '')
                          for seed in seeds for scale in SCALES for regime in ('single', 'coupled') for arm in AUDIT],
                   f'{split} headroom')


def throughputs(rows):
    for scale in SCALES:
        values = [row['traffic']['corridor_net_throughput_per_h'] for row in rows if
                  (row['workshop'], row['n']) == scale and row['arm'] == GUARD]
        print(f'DEV {scale}: guarded crossings/h {sum(values) / len(values):.2f}', flush=True)


def checkpoint(name, data):
    tmp = HERE / 'w4_partial.tmp'
    with tmp.open('wb') as stream:
        pickle.dump(data, stream)
    tmp.replace(HERE / ('w4_' + name + '.pkl'))


def frozen():
    return {path.name: sha256(path.read_bytes()).hexdigest() for path in (FROZEN_MAP01, FROZEN_MAP02)}


def manifest():
    rows = []
    for scale in SCALES:
        for regime in ('single', 'coupled'):
            for variant in (0, 1, 2):
                topo, narrow = layout(*scale, regime, variant)
                rows.append({'workshop': scale[0], 'n': scale[1], 'regime': regime, 'capacity_variant': variant,
                             'nodes': len(topo.nodes), 'directed_arcs': len(topo.arcs), 'staging': list(topo.staging),
                             'staging_slots': [topo.nodes[name].capacity.slots for name in topo.staging],
                             'gate_slots': {'--'.join(edge): topo.resources['lane:' + '--'.join(edge)].slots
                                            for edge in narrow},
                             'main_aisle_node_capacity': {name: [node.capacity.slots, node.capacity.units]
                                                        for name, node in topo.nodes.items() if name.startswith('aisle_')},
                             'refuges': sum(node.kind == 'emergency_refuge' for node in topo.nodes.values())})
    return rows


def solve(workers, resume=False):
    start = perf_counter()
    before = frozen()
    digest = sha256(b''.join((HERE / name).read_bytes() for name in (
        'traffic_model.py', 'learning.py', 'run_w4_gate.py'))).hexdigest()
    state = {'digest': digest, 'frozen': before}
    if resume:
        for phase in ('evaluation', 'freeze', 'pretrain'):
            path = HERE / ('w4_' + phase + '.pkl')
            if path.exists():
                with path.open('rb') as stream:
                    candidate = pickle.load(stream)
                if candidate['digest'] == digest and candidate['frozen'] == before:
                    state = candidate
                    print(f'Resuming after {phase}', flush=True)
                    break
    with ProcessPoolExecutor(max_workers=workers) as pool:
        if 'dev' not in state:
            state['dev'], _ = execute(pool, [spec('DEV', scale, seed, arm) for seed in DEV
                                             for scale in SCALES for arm in BASE], 'DEV deterministic')
            throughputs(state['dev'])
            state['dev_audit'], state['examples'] = short_audit(pool, 'DEV', DEV)
            checkpoint('pretrain', state)
        if 'weights' not in state:
            learned = {}
            metadata = {}
            learned[LEARNED[0]], metadata[LEARNED[0]] = optimize_cma(pool)
            learned[LEARNED[1]], metadata[LEARNED[1]] = imitation(state.pop('examples'))
            learned[LEARNED[2]], metadata[LEARNED[2]] = rl_train(pool)
            for arm in LEARNED[3:]:
                learned[arm] = learned[LEARNED[2]]
            state['weights'], state['training'] = learned, metadata
            state['weight_hash'] = {arm: sha256(value.tobytes()).hexdigest() for arm, value in learned.items()}
            checkpoint('freeze', state)
            print(f'Frozen weights {state["weight_hash"]}', flush=True)
        if 'ood' not in state:
            learned = state['weights']
            state['ood'], _ = execute(pool, [spec('OOD', scale, seed, arm,
                                                   variant=variant, weights=learned.get(arm))
                                              for seed in OOD for scale in SCALES
                                              for variant in (0, 1 + (seed % 2)) for arm in (*BASE, *LEARNED,
                                                    *(( 'Guard_Unmetered',) if scale == SCALES[-1] else ()))],
                                      'Frozen OOD 24 h')
            state['ood_audit'], _ = short_audit(pool, 'OOD', OOD)
            checkpoint('evaluation', state)
    if frozen() != before:
        raise AssertionError('Frozen source map hash changed')
    # Isolate the latency measurement from parallel simulation workers. Keep seed and capacity
    # pairing. The main engine also records per-seed latency for all OOD configurations.
    serial = []
    for variant in (0, 1 + OOD[0] % 2):
        for arm in (*BASE, *LEARNED, 'Guard_Unmetered', *AUDIT[1:]):
            job = spec('OOD', SCALES[-1], OOD[0], arm, variant=variant,
                       horizon=LEARN_HORIZON, weights=state['weights'].get(arm))
            row, _ = trial(job)
            serial.append(row)
    from reporting import build_result, report

    result = build_result(state, serial, manifest(), workers, perf_counter() - start)
    for name, text in [('result.json', json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n'),
                       ('report.md', report(result))]:
        temp = HERE / (name + '.tmp')
        temp.write_text(text, encoding='utf-8')
        temp.replace(HERE / name)
    for name in ('pretrain', 'freeze', 'evaluation'):
        (HERE / ('w4_' + name + '.pkl')).unlink(missing_ok=True)
    print(f"W4 complete, {len(state['ood'])} daily OOD, {result['checks']}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, default=min(12, os.cpu_count() or 1))
    parser.add_argument('--resume', action='store_true', help='Resume an interrupted W4 run from a local checkpoint')
    args = parser.parse_args()
    if args.workers < 1:
        parser.error('--workers must be positive')
    solve(args.workers, args.resume)


if __name__ == '__main__':
    main()
