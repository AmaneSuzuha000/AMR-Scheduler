"""Probe whether hidden future tasks change a development decision prefix (no sealed inputs)."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

from amr_sched.baselines.policy_registry import create_discrete_policy_env
from amr_sched.cvcr.clock import virtual_clock_scope
from amr_sched.cvcr.snapshot import NativeSnapshotCapture
from amr_sched.entities import Task
from amr_sched.rl import compute_expert_v10_action_mask, compute_expert_v9_state

SEED = 43003
PREFIX = 28
ARMS = ('rule_v10', 'V19_ADAPTIVE_RL', 'V20_NAJS', 'V20_1_NAJS')
MODES = ('base', 'repeat', 'change_future', 'remove_future')
LOG_KEYS = ('step', 'action_name', 'committed_receipt', 'first_executed_prefix',
            'receipt_accepted', 'window_expired', 'scope')
ROOT = Path(__file__).resolve().parents[2]


def digest(data):
    return sha256(data).hexdigest()


def canonical(data):
    return json.loads(json.dumps(data, sort_keys=True))


def probe(policy, mode):
    trace = []
    with virtual_clock_scope(poll_ms=.002):
        kind, ctrl, env = create_discrete_policy_env(policy, topology='ring', seed=SEED, use_rust=False,
                                                     max_steps=180, allow_untrained=False)
        if kind != 'rule_v10' or (policy == 'rule_v10') != (env.external_proposer is None):
            raise RuntimeError(f'unexpected policy adapter: {policy}/{kind}')
        _, info = env.reset(seed=SEED, options={'topology': 'ring', 'stress_axis': 'standard'})
        sim = env.sim
        if sim is None or env.tracker is None:
            raise RuntimeError('development fixture missing simulator or tracker')
        src, dst, alt, *_ = sorted(sim.network.nodes)
        if mode != 'remove_future':
            task = Task('G0_FUTURE_PROBE', src, alt if mode == 'change_future' else dst,
                        release_step=90 if mode == 'change_future' else 80,
                        due_step=170 if mode == 'change_future' else 120)
            task.hidden_until_release = True
            if task.task_id in sim._task_by_id:
                raise RuntimeError('fixture ID already exists')
            sim.tasks.append(task)
            sim._task_by_id[task.task_id] = task
        for _ in range(PREFIX):
            snap = NativeSnapshotCapture.capture(sim, env.tracker.operations, hide_future_releases=True)
            if any(r.task_id == 'G0_FUTURE_PROBE' for r in snap.tasks):
                raise RuntimeError('hidden future task in snapshot')
            feats = compute_expert_v9_state(sim, env.tracker, last_replan_tick=env.last_replan_tick,
                                           recent_conflict_ticks=env.recent_conflict_ticks,
                                           decision_logs=env.decision_logs)
            mask = compute_expert_v10_action_mask(sim, env.last_replan_tick)
            step_info = dict(info, action_mask=mask)
            act = ctrl.select_action(feats, step_info, sim=sim)
            pdg = getattr(env, '_pdg_monitor', None)
            ext = env._raw_external_proposer
            if pdg is not None:
                act = pdg.observe_and_maybe_escalate(env, step_info, act, proposer=ext)
            context = getattr(ext, '_active_pdg', None)
            pdg_active = bool(context and context.get('pdg_alert'))
            n = len(env.decision_logs)
            tick = snap.tick
            _, _, term, trunc, info = env.step(act)
            logs = [{key: row[key] for key in LOG_KEYS if key in row} for row in env.decision_logs[n:]]
            trace.append(dict(tick=tick, snapshot=snap.compute_digest(), feature_hash=digest(feats.tobytes()),
                              mask_hash=digest(mask.tobytes()), action=int(act), pdg_active=pdg_active, logs=canonical(logs),
                              done=bool(term or trunc)))
            if term or trunc:
                break
        ext = env._raw_external_proposer
        return {'adapter': type(ext).__name__ if ext is not None else type(ctrl).__name__,
                'decisions': sum(len(row['logs']) for row in trace), 'trace': trace}


def first_difference(a,b):
    for x, y in zip(a, b):
        diff = {k: [x[k],y[k]] for k in x if x[k] != y[k]}
        if diff:
            return {'tick': x['tick'], 'fields': diff}
    if len(a) != len(b):
        return {'length': [len(a), len(b)]}
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error('choose a new output path')
    frozen = json.loads((ROOT / 'out/v20_1_closure/v20_1_freeze_manifest.json').read_text(encoding='utf-8'))['sha256_files']
    sources = (Path(__file__).relative_to(ROOT).as_posix(), 'amr_sched/rl/env.py', 'amr_sched/cvcr/snapshot.py',
               'amr_sched/cvcr/transaction.py', 'amr_sched/simulation.py')
    hashes = lambda files: {file: digest((ROOT / file).read_bytes()) for file in files}
    before = hashes(frozen)
    if before != frozen:
        raise RuntimeError('current strategy digests differ from the recorded F7 lock')
    result = dict(scope='Prefix-only ring development fixture; Python path backend and virtual clock; no policy tuning.',
                  seed=SEED, prefix_steps=PREFIX, source_sha256=hashes(sources), policies={})
    for arm in ARMS:
        trials = {mode: probe(arm, mode) for mode in MODES}
        diffs = {mode: first_difference(trials['base']['trace'], trials[mode]['trace']) for mode in MODES[1:]}
        result['policies'][arm] = {'runs': trials, 'first_difference_from_base': diffs}
        print(arm, trials['base']['adapter'], len(trials['base']['trace']), trials['base']['decisions'], diffs, flush=True)
    result['unchanged_f7_lock_hashes'] = hashes(frozen) == before
    if not result['unchanged_f7_lock_hashes']:
        raise RuntimeError('locked source or weight changed during the probe')
    with args.out.open('x', encoding='utf-8') as file:
        json.dump(result, file, indent=2)
        file.write('\n')


if __name__ == '__main__':
    main()
