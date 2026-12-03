"""Run the complete MAP-02 v3 gate from a Windows cmd prompt with Python -B."""
from __future__ import annotations

import argparse
import ast
from concurrent.futures import ProcessPoolExecutor
import ctypes as ct
from dataclasses import dataclass
import hashlib
from itertools import product
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from time import perf_counter

os.environ['OPENBLAS_NUM_THREADS'] = '1'
os.environ['OMP_NUM_THREADS'] = '1'

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SOURCE = ROOT / 'tools/wheelset_scene/workshop_v2_layout.py'
FROZEN = (SOURCE, ROOT / 'scenes/rail_freight_workshop_v1.json')
DEV = tuple(range(2001, 2011))
OOD = tuple(range(3001, 3011))
SCENARIOS = ('corridor', 'junction', 'docking')
CONTROLLERS = ('AdaptiveTrafficShield_Ref', 'ORCA_Hetero', 'BVC_Hetero', 'CBF_QP_Formal', 'ShortHorizon_MPC')
FEATURES = 12
ACTIONS = 7
ZERO = np.zeros((ACTIONS, FEATURES), dtype=np.float64)
METRICS = (
    'swept_pair_m', 'swept_wall_m', 'continuous_pair_lower_m', 'continuous_wall_lower_m',
    'collision_contacts', 'pair_contacts', 'wall_contacts', 'unresolved_intervals',
    'stall_vehicle_s', 'mutual_stall_s', 'moving_no_progress_vehicle_s', 'queue_vehicle_s',
    'max_bay_wait_s', 'queue_over_18s', 'completed', 'dock_success', 'dock_attempts', 'dock_failed',
    'dock_recovered', 'dock_aborted', 'retry_recovered_s', 'retry_censored_s', 'dock_until_success_s',
    'linear_acceleration_sq_sum', 'yaw_rate_change_sq_sum', 'time_s', 'reward', 'infeasible_commands',
    'controller_calls', 'residual_proposals', 'residual_filtered', 'abs_residual_v_sum',
    'abs_residual_yaw_sum', 'executed_command_delta_norm_sum', 'failed_error_xy_sum', 'failed_error_yaw_sum',
    'first_contact_interval_start_s', 'first_contact_agent_idx', 'first_contact_other_idx',
    'first_contact_visible_directions', 'first_contact_infeasible_commands', 'first_contact_external',
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def source_geometry():
    tree = ast.parse(SOURCE.read_text(encoding='utf-8'))
    build = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'build_improved_scene')
    assignment = next(node for node in build.body if isinstance(node, ast.Assign)
                      and isinstance(node.targets[0], ast.Name) and node.targets[0].id == 'routes')
    mapping = {key: {'start': a, 'end': b, 'kind': role} for key, a, b, role in ast.literal_eval(assignment.value)}
    routes = next(node for node in build.body if isinstance(node, ast.Assign) and
                  any(isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) and t.slice.value == 'agv_routes'
                      for t in node.targets))
    fields = routes.value.elt
    width = next(ast.literal_eval(v) for k, v in zip(fields.keys, fields.values) if k.value == 'width_m')
    return {'route_width_m': width, 'routes': {k: mapping[k] for k in (
        'mid_corridor_central', 'mid_corridor_east_a', 'avenue_assembly_3',
        'mid_corridor_cache', 'dock_press_in', 'avenue_press_exit')},
        'route_source_line': assignment.lineno, 'width_source_line': routes.lineno}


@dataclass
class Case:
    scenario: str
    seed: int
    fleet: int
    steps: int
    setup: np.ndarray
    geometry: dict


def world(seed, scenario, g):
    rng = np.random.default_rng(np.random.SeedSequence([seed, SCENARIOS.index(scenario)]))
    ood = seed in OOD
    assert ood or seed in DEV
    nominal = g['route_width_m']
    width = nominal + (rng.uniform(-.23, .08) if ood else 0)
    noise = rng.uniform(1.19, 1.49) if ood else 1.0
    skew = rng.uniform(-.12, .12) if ood else 0.
    half = width / 2
    dock = g['routes']['dock_press_in']
    dock_x = dock['end'][0] - dock['start'][0] + 1.15
    dock_y = skew
    intr_start, intr_speed = 0., 0.
    if scenario == 'corridor':
        route = g['routes']['mid_corridor_central']
        anchor = [.5 * (a+b) for a, b in zip(route['start'], route['end'])]
        a, b = rng.uniform(3.65, 4.57, 2)
        y = rng.uniform(-.045, .045, 2)
        types = (0, 0) if seed % 3 == 0 else ((0, 1) if seed % 3 == 1 else (2, 0))
        agents = [(-a, y[0], 0, 5.18, skew, types[0]), (b, y[1], np.pi, -5.18, skew, types[1])]
        if ood:
            shift = rng.uniform(.08, .15) * (1 if seed % 2 else -1)
            xx = rng.uniform(-1.05, .45)
            walls = [(a, sign * half + offset, b, sign * half + next_offset)
                     for sign in (-1, 1)
                     for a, offset, b, next_offset in (
                         (-5.55, 0, xx-1.2, 0), (xx-1.2, 0, xx-.4, shift),
                         (xx-.4, shift, xx+.6, shift), (xx+.6, shift, xx+1.35, 0), (xx+1.35, 0, 5.55, 0))]
        else:
            walls = [(-5.55, -half, 5.55, -half), (-5.55, half, 5.55, half)]
        steps = 156
    elif scenario == 'junction':
        anchor = g['routes']['mid_corridor_east_a']['start']
        d = rng.uniform(3.55, 4.75, 4)
        l = .47 + rng.uniform(-.025, .025)
        vertical = .71
        agents = [(-d[0], -l, 0, 5.05, -l, 0), (d[1], l, np.pi, -5.05, l, 1),
                  (vertical, -d[2], np.pi/2, vertical, 5.05, 2),
                  (-vertical, d[3], -np.pi/2, -vertical, -5.05, 1)]
        walls = []
        for sx, sy in product((-1, 1), repeat=2):
            cx = sx * max(1.15, half + (rng.uniform(-.13, .18) if ood else 0))
            cy = sy * (half + (rng.uniform(-.13, .18) if ood else 0))
            walls.extend([(cx, 5.6*sy, cx, cy), (cx, cy, 5.6*sx, cy)])
        cross_x = .036 + .16*skew
        intr_start = round(rng.uniform(.55, 2.25) / .25) * .25
        intr_speed = rng.uniform(1.18, 1.34) if ood else rng.uniform(.93, 1.22)
        agents.append((cross_x, -5.6, np.pi/2, cross_x, 5.6, 3))
        steps = 172
    else:
        anchor = dock['start']
        agents = [(-2.36, -1.17, rng.uniform(-.12, .12), dock_x, dock_y, 0),
                  (-3.24, .07, rng.uniform(-.12, .12), dock_x, dock_y, 1),
                  (-2.47, 1.16, rng.uniform(-.12, .12), dock_x, dock_y, 2)]
        if ood:
            agents = [(x+rng.uniform(-.36, .35), y+rng.uniform(-.11, .11), q, gx, gy, t)
                      for x, y, q, gx, gy, t in agents]
        top = dock_y+1.82+skew
        gate = dock_x-1.60
        walls = [(-4.55, top, gate-.91, top), (gate+.89, top, dock_x+.82, top),
                 (-4.55, dock_y-1.84, dock_x+.82, dock_y-1.84),
                 (dock_x+.82, dock_y-1.84, dock_x+.82, top)]
        steps = 432
    fleet = len(agents) - int(scenario == 'junction')
    draws = np.concatenate((rng.normal(size=(fleet, 3, 3)), rng.random((fleet, 3, 2))), axis=2)
    header = [SCENARIOS.index(scenario), len(agents), fleet, steps, width, dock_x, dock_y,
              noise, intr_start, intr_speed, len(walls)]
    packed = np.concatenate((header, np.ravel(agents), np.ravel(walls), draws.ravel())).astype(np.float64)
    new_geometry = {'origin_v2_m': anchor, 'v3_local_walls_m': walls, 'spawn_goal_type': agents,
                    'dock_xy_m': [dock_x, dock_y], 'nominal_bore_width_m': width,
                    'dock_noise_multiplier': noise, 'intruder_release_s': intr_start, 'intruder_speed_m_s': intr_speed,
                    'horizon_s': steps*.25, 'input_sha256': digest(packed.tobytes())}
    return Case(scenario, seed, fleet, steps, packed, new_geometry)


_LIB = None


def build():
    compile_flags = ['-save-temps=obj', '-O3', '-std=c++17', '-shared', '-static', '-static-libgcc', '-static-libstdc++', '-Wall', '-Wextra']
    target = 'control_kernel.dll'
    env = os.environ | {'TMP': '.', 'TEMP': '.', 'TMPDIR': '.'}
    subprocess.run(['g++', *compile_flags, '-o', target, 'control_kernel.cpp'], cwd=HERE, env=env, check=True)
    for suffix in ('.ii', '.s', '.o'):
        for path in HERE.glob(f'control_kernel*{suffix}'):
            path.unlink()


def kernel():
    global _LIB
    if _LIB is None:
        _LIB = ct.CDLL(str(HERE / 'control_kernel.dll'))
        array = np.ctypeslib.ndpointer(dtype=np.float64, flags='C_CONTIGUOUS')
        _LIB.run_episode.argtypes = [array, ct.c_int, ct.c_int, ct.c_int, ct.c_int, ct.c_double,
                                     ct.c_uint64, array, array, array, ct.c_void_p, ct.c_void_p]
        _LIB.run_episode.restype = None
        _LIB.check_kernel.restype = ct.c_int
    return _LIB


@dataclass
class Trial:
    case: Case
    controller: int
    name: str
    mode: int = 0
    forced: int = 0
    mask: int = 15
    epsilon: float = 0.
    random: int = 1
    weights: np.ndarray | None = None
    timing: bool | str = False


def episode(j):
    m = np.zeros(len(METRICS))
    events = np.zeros((4, 17))
    timing = np.empty(j.case.steps) if j.timing else None
    counts = np.zeros(2, dtype=np.int32)
    kernel().run_episode(j.case.setup, j.controller, j.mode, j.forced, j.mask, j.epsilon, j.random,
                         ZERO if j.weights is None else j.weights, m, events,
                         None if timing is None else timing.ctypes.data, counts.ctypes.data)
    d = {key: None if value>=1e29 else float(value) for key, value in zip(METRICS, m)}
    ints = ('collision_contacts', 'pair_contacts', 'wall_contacts', 'unresolved_intervals', 'queue_over_18s',
            'completed', 'dock_success', 'dock_attempts', 'dock_failed', 'dock_recovered', 'dock_aborted',
            'infeasible_commands', 'controller_calls', 'residual_proposals', 'residual_filtered',
            'first_contact_agent_idx', 'first_contact_other_idx')
    for key in ints:
        d[key] = int(d[key])
    d.update(scenario=j.case.scenario, seed=j.case.seed, fleet=j.case.fleet, arm=j.name,
             candidate_action=j.forced if j.mode == 1 else None,
             completion_fraction=d['completed']/j.case.fleet,
             p95_control_ms=None if not counts[0] else float(np.quantile(timing[:counts[0]], .95)),
             linear_acceleration_rms_m_s2=np.sqrt(d['linear_acceleration_sq_sum']/max(1, d['controller_calls'])).item(),
             yaw_rate_derivative_rms_rad_s2=np.sqrt(d['yaw_rate_change_sq_sum']/max(1, d['controller_calls'])).item(),
             decisions=events[:counts[1]].tolist())
    if counts[0] and j.timing == 'isolated':
        d['timing_samples_ms'] = timing[:counts[0]].tolist()
    return d


def dispatch(pool, jobs):
    return list(pool.map(episode, jobs, chunksize=4))


def oracle_trials(cases, controls):
    return [Trial(c, ctrl, CONTROLLERS[ctrl], mode=1, forced=a)
            for c in cases for ctrl in controls
            for a in range({'corridor': 7, 'junction': 1, 'docking': 48}[c.scenario])]


def unsafe(r):
    return bool(r['collision_contacts'] or r['unresolved_intervals'])


def oracle_best(rows):
    chosen = {}
    for r in rows:
        key = (r['arm'], r['seed'], r['scenario'])
        score = (not unsafe(r), r['reward'], -r['candidate_action'])
        if key not in chosen or score > chosen[key][0]:
            chosen[key] = (score, r)
    return [r for _, r in chosen.values()]


def imitation(choices):
    # Regularized multinomial imitation with masked eligibility at each event.
    samples = [event for r in choices if r['arm']=='CBF_QP_Formal' for event in r['decisions']]
    w = ZERO.copy()
    for _ in range(200):
        gradient = np.zeros_like(w)
        for e in samples:
            x, n, a = np.asarray(e[5:]), int(e[4]), int(e[2])
            logits = w[:n] @ x
            p = np.exp(logits-logits.max())
            p /= p.sum()
            p[a] -= 1
            gradient[:n] += p[:, None]*x
        w -= .42*(gradient/max(1, len(samples)) + .025*w)
    return w


def learn(pool, cases):
    relevant = [c for c in cases if c.scenario!='junction']
    rng = np.random.default_rng(50131)
    weights = ZERO.copy()
    train_log = []
    replay = []
    for k in range(26):
        epsilon = max(.15, .72-.024*k)
        jobs = [Trial(c, 3, 'train', mode=3, epsilon=epsilon, random=int(rng.integers(1, 2**63)), weights=weights)
                for c in relevant]
        batch = dispatch(pool, jobs)
        for r in batch:
            for event in r['decisions']:
                x, a = np.asarray(event[5:]), int(event[2])
                # Episodic Monte Carlo action-value regression. Later queue decisions
                # contribute their resulting returns to earlier order choices.
                remaining = (r['reward']-event[1])/30
                replay.append((x, a, remaining))
        new = weights.copy()
        for a in range(ACTIONS):
            selected = [(x, ret) for x, taken, ret in replay if taken==a]
            if selected:
                x, target = map(np.asarray, zip(*selected))
                new[a] = np.linalg.solve(x.T @ x + .8*np.eye(FEATURES), x.T @ target)
        weights = new
        train_log.append({'iteration': k, 'epsilon': epsilon, 'reward': float(np.mean([r['reward'] for r in batch])),
                          'completed': sum(r['completed'] for r in batch), 'unsafe_runs': sum(map(unsafe, batch)),
                          'transitions_seen': len(replay), 'weight_sha256': digest(weights.tobytes())})
    return weights, train_log


def literature():
    env_lib = os.environ.get('AMR_LITERATURE_SQLITE', '')
    path = Path(env_lib) if env_lib else Path('__nonexistent_library__.sqlite')
    if not path.is_file():
        return []
    with sqlite3.connect(path.as_uri()+'?mode=ro', uri=True) as db:
        return [dict(id=i, title=t, doi=d, text_path=p) for i,t,d,p in db.execute(
            'select id,title,coalesce(pub_doi,doi),text_path from papers where id in (8712,10408,14196) order by id')]


def validate(rows, cases):
    mapping = {(c.seed, c.scenario): c for c in cases}
    for r in rows:
        c = mapping[r['seed'], r['scenario']]
        assert r['completed'] <= c.fleet and r['time_s'] <= c.steps*.25
        assert r['collision_contacts'] == r['pair_contacts']+r['wall_contacts']
        for raw, low in [('swept_pair_m', 'continuous_pair_lower_m'), ('swept_wall_m', 'continuous_wall_lower_m')]:
            if r[raw] is not None:
                assert r[low] <= r[raw]+1e-10
                if not unsafe(r):
                    assert r[low] > 0
        assert r['dock_recovered'] <= r['dock_success'] <= r['dock_attempts'] <= 3*c.fleet
        assert r['dock_failed'] + r['dock_success'] <= r['dock_attempts']
        if c.scenario=='docking':
            assert r['completed'] <= r['dock_success']
        assert r['residual_filtered'] <= r['residual_proposals'] <= r['controller_calls']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, default=min(8, os.cpu_count() or 1))
    parser.add_argument('--smoke', action='store_true', help='Only preselected DEV cases, without replacing formal results.')
    args = parser.parse_args()
    if args.workers<1:
        parser.error('--workers must be positive')
    t = perf_counter()
    hashes = {p.relative_to(ROOT).as_posix(): digest(p.read_bytes()) for p in FROZEN}
    g = source_geometry()
    build()
    check = kernel().check_kernel()
    assert check == 0, f'Native regression check failed ({check})'
    dev = [world(s, sc, g) for s, sc in product(DEV, SCENARIOS)]
    if args.smoke:
        dev = [c for c in dev if c.seed==2001]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        baseline = dispatch(pool, [Trial(c, i, arm, timing=True) for c in dev for i, arm in enumerate(CONTROLLERS)])
        print(f'DEV deterministic baselines: {len(baseline)}', flush=True)
        oracle_dev = dispatch(pool, oracle_trials(dev, (3, 4)))
        if args.smoke:
            validate(baseline+oracle_dev, dev)
            for r in baseline+oracle_best(oracle_dev):
                print(r['scenario'], r['arm'], r['candidate_action'], 'done', r['completed'], 'collision', r['collision_contacts'],
                      'fail/success', r['dock_failed'], r['dock_success'], 'reward', round(r['reward'], 2),
                      'pair/wall lower', r['continuous_pair_lower_m'], r['continuous_wall_lower_m'],
                      'time', r['time_s'], 'infeasible', r['infeasible_commands'], flush=True)
            return
        chosen = oracle_best(oracle_dev)
        print(f'DEV pre-training oracle: {len(oracle_dev)} finite-menu rollouts', flush=True)
        supervised = imitation(chosen)
        rl, train_log = learn(pool, dev)
        print(f'DEV RL frozen: {len(train_log)} iterations, {digest(rl.tobytes())[:16]}', flush=True)
        dev_policy = dispatch(pool, [Trial(c, 3, 'CBF_Rule', mode=2) for c in dev] +
                              [Trial(c, 3, arm, mode=3, weights=w) for c in dev
                               for arm,w in [('CBF_Supervised',supervised),('CBF_Residual_RL',rl)]])
        ood = [world(s, sc, g) for s, sc in product(OOD, SCENARIOS)]
        evaluation = dispatch(pool, [Trial(c, i, arm, timing=True) for c in ood for i, arm in enumerate(CONTROLLERS)] +
                              [Trial(c, 3, 'CBF_Rule', mode=2, timing=True) for c in ood] +
                              [Trial(c, 3, arm, mode=3, weights=w, timing=True) for c in ood
                               for arm,w in [('CBF_Supervised', supervised), ('CBF_Residual_RL', rl)]] +
                              [Trial(c, 3, arm, mode=3, weights=rl, mask=mask) for c in ood
                               for arm,mask in [('RL_no_preyield',14),('RL_no_lateral',13),
                                                ('RL_FIFO',11),('RL_no_precision',7)]])
        oracle_ood = dispatch(pool, oracle_trials(ood, (3, 4)))
        mechanism = dispatch(pool, [Trial(c,i,f'{arm}/{name}',mask=mask) for c in ood if c.scenario=='junction'
            for i,arm in enumerate(CONTROLLERS) for name,mask in (
                ('full_line_of_sight',31), ('instant_observation',47), ('both',63))] + [
            Trial(c,3,name,mode=2,mask=mask) for c in ood if c.scenario=='docking' for name,mask in (
                ('CBF_Rule_FIFO',11), ('CBF_Rule_no_precision',7))])
    # Isolated timing avoids comparing process scheduling effects between algorithms.
    timing_cases = [c for c in ood if c.seed in (3001, 3002, 3003)]
    timing_jobs = [Trial(c, i, arm, timing='isolated') for c in timing_cases for i, arm in enumerate(CONTROLLERS)] + [
        Trial(c, 3, arm, mode=mode, weights=w, timing='isolated') for c in timing_cases for arm,mode,w in (
            ('CBF_Rule',2,None),('CBF_Supervised',3,supervised),('CBF_Residual_RL',3,rl))]
    isolated = [episode(j) for j in timing_jobs]
    assert hashes == {p.relative_to(ROOT).as_posix(): digest(p.read_bytes()) for p in FROZEN}
    assert train_log[-1]['weight_sha256']==digest(rl.tobytes())
    validate(baseline+oracle_dev+dev_policy, dev)
    validate(evaluation+oracle_ood+isolated+mechanism, ood)
    def primary(rows):
        return {(r['arm'], r['seed'], r['scenario']):r for r in rows}
    # Candidate zero is the CBF/MPC plain rollout for corridor and junction. Dock
    # candidate zero also keeps FIFO and ordinary docking, even across service slots.
    for base, candidates in ((baseline,oracle_dev), (evaluation,oracle_ood)):
        lookup = primary(base)
        for r in candidates:
            if r['candidate_action']==0:
                b = lookup[r['arm'],r['seed'],r['scenario']]
                assert all(r[k]==b[k] for k in METRICS)
    for r in isolated:
        b = primary(evaluation)[r['arm'], r['seed'], r['scenario']]
        assert all(r[k]==b[k] for k in METRICS)
    from reporting import record
    metadata = {
        'status':'complete', 'fidelity':'parametric F2', 'seed_splits':{'dev': DEV, 'ood': OOD},
        'worker_processes':args.workers, 'baseline_source':g, 'frozen_source_sha256':hashes,
        'source_sha256': {p.name:digest(p.read_bytes()) for p in (
            HERE/'control_kernel.cpp', HERE/'rollout.inc', HERE/'reporting.py', Path(__file__))},
        'requirements':{'control_s':.25, 'observation_latency_s':.25,'actuation_latency_s':.25,
                        'audit_substep_s':.05,'mpc_steps':5,'cbf_alpha':.31, 'barrier_skin_m':.07},
        'scenario_inputs':[{'scenario': c.scenario, 'seed':c.seed, **c.geometry} for c in dev+ood],
        'read_only_library_matches':literature(),
        'frozen_policies':{name:{'weights':w.tolist(), 'sha256':digest(w.tobytes())} for name,w in (
            ('CBF_Supervised', supervised), ('CBF_Residual_RL', rl))},
        'train_log':train_log, 'train_episodes':26*20, 'wall_clock_seconds_before_reporting':perf_counter()-t,
        'check_kernel_exit':0, 'isolated_timing_seeds':[3001,3002,3003],
    }
    record(metadata, baseline+dev_policy, oracle_dev, evaluation, oracle_ood, isolated, mechanism)
    print(f'W5 complete: {perf_counter()-t:.2f} s, {len(evaluation)} OOD rollouts, frozen inputs verified', flush=True)


if __name__ == '__main__':
    sys.exit(main())
