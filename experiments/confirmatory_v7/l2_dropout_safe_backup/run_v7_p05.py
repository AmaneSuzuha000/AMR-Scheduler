"""Build and run the preregistered P05 v7 study on Windows.

Default: one complete synchronous study. --verify: two full clean builds and
studies, with a required matching hash over the untimed scientific payload.
--dev-only invokes only the 20 DEV seeds and preserves the OOD result file.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import ctypes as ct
import hashlib
import itertools
import json
import os
from pathlib import Path
import platform
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter

os.environ.update(OMP_NUM_THREADS='1', MKL_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1')
import numpy as np
import scipy
from scipy.stats import rankdata

ROOT = Path(__file__).resolve().parent
NATIVE = ROOT / 'control_kernel_v7.cpp'
PROTOCOL = (ROOT / 'THEORY_DROPOUT_SAFE_BACKUP.md') if (ROOT / 'THEORY_DROPOUT_SAFE_BACKUP.md').exists() else (
    ROOT.parents[2] / 'results' / 'confirmatory_v7' / 'THEORY_DROPOUT_SAFE_BACKUP.md'
)
SCENES = ('Head-On Narrow Corridor', 'Obscured 4-Way Non-Reciprocal Junction',
          '6-AGV Heterogeneous Cross-Flow Plaza', 'Single-Bay Heterogeneous Precision Docking')
BASES = ('Nominal_GoalTrack', 'ORCA_Hetero', 'OccAware_CMPC_Matched', 'BVC_Hetero')
FILTER = 'DropoutSafe_OccReach_BackupCBF'
CONTROLLERS = tuple(name for base in BASES for name in (base, f'{base} + {FILTER}')) + (
    'OccReach_Viability_MPC', 'Hybrid_BVC_ORCA_OccGuard', 'v1.8_OccReach_BackupCBF')
FAULTS = ('nominal', 'speed_plus_30pct', 'packet_loss', 'unflagged_stale_frame',
          'forged_sequence_frozen_timestamp', 'byzantine_forged_sequence_and_timestamp')
DEV = tuple(range(2001, 2021))
OOD = tuple(range(5001, 5031))
NOMINAL_ARMS = tuple(range(10))
STRESS_ARMS = (3, 8, 10)
DETECTABLE = (2, 3, 4)
PRIMARY_ALPHA = .05
BOOTSTRAP_RESAMPLES = 10_000
BOOTSTRAP_SEED = 70522
MAX_SECONDS = 120
METRICS = (
    'pair_clearance_m', 'wall_clearance_m', 'intruder_clearance_m', 'stall_vehicle_s',
    'mutual_stop_s', 'livelock_vehicle_s', 'queue_vehicle_s', 'max_queue_s', 'time_s',
    'travel_vehicle_m', 'completion_sum_s', 'first_interval_s', 'certificate_lower_m',
    'max_frame_age_s', 'max_robot_extra_radius_m', 'max_extra_lane_front_m', 'first_belief_miss_time_s',
    'contacts', 'unresolved', 'completed', 'infeasible', 'rejected', 'shifted', 'retention_fail',
    'belief_miss_checks', 'contradictory_detections', 'suppressed_visible_reports', 'attempts', 'failures',
    'recovered', 'aborted', 'initial_feasible', 'first_a', 'first_b', 'ticks', 'modified_robot_commands',
    'accepted_certificates', 'missing_packets', 'repeated_frames', 'new_sequence_old_timestamp',
    'aged_ticks', 'beyond_age_bound', 'aged_fallbacks', 'unverified_commits', 'fresh_replacements',
    'modified_joint_ticks', 'accepted_frames', 'cmpc_shared_prefix_ticks', 'cmpc_branched_ticks',
    'cmpc_distinct_suffix_ticks', 'posterior_rejections', 'first_modified_tick',
)
DOUBLE_METRICS = 17
PTR = ct.POINTER(ct.c_double)


def pointer(a):
    return a.ctypes.data_as(PTR)


def world(seed, scene):
    """One vector from the bounded domains in the frozen theory protocol."""
    if seed not in (*DEV, *OOD):
        raise ValueError(f'Seed outside the v7 protocol: {seed}')
    rng = np.random.default_rng(np.random.SeedSequence([seed, scene, 505]))
    ood = seed in OOD
    width, dock_x, dock_y, noise = 2.45, 4.2, 0., 1.
    rail, entry_lo, entry_hi, entry, depart, speed, exit_y = (0.,) * 7
    if scene == 0:
        width += rng.uniform(-.21, .16) if ood else 0.
        bend = rng.uniform(-.14, .14) if ood else 0.
        half = width / 2
        walls = [(-7, sign * half, 0, sign * half + bend) for sign in (-1, 1)]
        walls += [(0, sign * half + bend, 7, sign * half) for sign in (-1, 1)]
        agents = [(-5.15, 0, 0, 5.8, 0, seed % 3), (5.15, 0, np.pi, -5.8, 0, (seed // 2) % 3)]
        steps = 144
    elif scene == 1:
        a, b, c, d = np.array([1.53, 1.84, 1.53, 1.84]) + (rng.uniform(-.14, .14, 4) if ood else np.zeros(4))
        walls = [(-8, -a, -b, -a), (-b, -a, -b, -8), (-8, c, -b, c), (-b, c, -b, 8),
                 (d, -a, 8, -a), (d, -8, d, -a), (d, c, 8, c), (d, c, d, 8)]
        rail = rng.uniform(-.13, .13) if ood else .02
        entry_lo, entry_hi, exit_y = -7.5, -6.25, 7.85
        entry = rng.uniform(-7.20, -6.45)
        depart = rng.uniform(.10, 1.10) if ood else rng.uniform(.36, .85)
        speed = rng.uniform(.88, 1.15) if ood else rng.uniform(.94, 1.09)
        agents = [(-5.65, -.46, 0, 6.8, -.46, 0), (5.65, .54, np.pi, -6.8, .54, 1),
                  (-.98, 5.9, -np.pi/2, -.98, -6.75, 1), (1.12, -5.0, np.pi/2, 1.12, 6.75, 2)]
        steps = 176
    elif scene == 2:
        half = 6.5 + (rng.uniform(-.35, .32) if ood else 0.)
        walls = [(-half, -half, half, -half), (half, -half, half, half),
                 (half, half, -half, half), (-half, half, -half, -half)]
        rotation = rng.uniform(-.145, .145) if ood else 0.
        agents = []
        for j in range(6):
            angle = j*np.pi/3 + rotation + (rng.uniform(-.09, .09) if ood else 0.)
            distance = rng.uniform(4.66, 5.28)
            x, y = distance*np.cos(angle), distance*np.sin(angle)
            agents.append((x, y, angle + np.pi, -x, -y, (seed + j) % 3))
        steps = 168
    elif scene == 3:
        dock_x += rng.uniform(-.22, .19) if ood else 0.
        dock_y += rng.uniform(-.18, .18) if ood else 0.
        noise = rng.uniform(1.08, 1.46) if ood else 1.
        width = 1.43 + (rng.uniform(-.10, .09) if ood else 0.)
        x, y = dock_x, dock_y
        walls = [(-5.5, y-1.52, x-1.15, y-1.52), (x-1.15, y-1.52, x-1.15, y-width/2),
                 (x-1.15, y-width/2, x+.64, y-width/2), (x+.64, y-width/2, x+.64, y+width/2),
                 (x+.64, y+width/2, x-1.08, y+width/2), (x-1.08, y+width/2, x-1.08, y+3.4),
                 (-5.5, y+1.36, x-2.76, y+1.36), (x-2.76, y+1.36, x-2.76, y+3.4)]
        agents = [(-.35, y, 0, x, y, seed % 3), (-2.08, y, 0, x, y, (seed+1) % 3),
                  (-3.86, y, 0, x, y, (seed+2) % 3)]
        steps = 408
    else:
        raise ValueError(f'Unknown scenario: {scene}')
    agents = np.array(agents, dtype=float)
    perturb = (.13, .084, .10) if ood else (.042, .031, .045)
    agents[:, :3] += rng.uniform(-1., 1., (len(agents), 3)) * perturb
    draws = rng.random((len(agents), 3, 5))
    draws[:, :, :3] = rng.normal(size=(len(agents), 3, 3))
    if scene == 3:
        draws[seed % len(agents), 0, 3] = .015
    return np.r_[scene, len(agents), steps, len(walls), width, dock_x, dock_y, noise,
                 rail, entry_lo, entry_hi, entry, depart, speed, exit_y,
                 agents.ravel(), np.ravel(walls), draws.ravel()]


def load_library(path):
    lib = ct.CDLL(str(path))
    lib.run_episode.argtypes = (PTR, ct.c_int, ct.c_int, PTR, PTR, PTR)
    lib.run_episode.restype = None
    lib.check_start.argtypes = (PTR,)
    lib.check_start.restype = ct.c_int
    lib.check_kernel.argtypes = ()
    lib.check_kernel.restype = ct.c_int
    return lib


def episode(lib, params, seed, scene, ctrl, fault):
    n, steps = map(int, params[1:3])
    metrics = np.empty(len(METRICS))
    clocks = np.empty(steps) if seed in OOD else None
    trace = np.empty((steps, n, 2)) if fault == 0 and ctrl < 8 else None
    lib.run_episode(pointer(params), ctrl, fault, pointer(metrics), pointer(clocks) if clocks is not None else None,
                    pointer(trace) if trace is not None else None)
    row = {key: (None if value >= 1e8 else int(value) if ix >= DOUBLE_METRICS else float(value))
           for ix, (key, value) in enumerate(zip(METRICS, metrics, strict=True))}
    row.update(seed=seed, scene=scene, method=ctrl, fault=fault, n=n)
    row['swept_clearance_mm'] = 1000*min(row[key] for key in METRICS[:3] if row[key] is not None)
    row['contact_episode'] = int(row['contacts'] > 0)
    row['audit_failure'] = int(bool(row['contacts'] or row['unresolved']))
    row['completion'] = row['completed']/n
    row['unfinished_vehicle_s'] = (n-row['completed'])*steps*.25+row['completion_sum_s']
    ticks = row['ticks']
    return row, clocks[:ticks] if clocks is not None else None, trace[:ticks] if trace is not None else None


def exact_wilcoxon(difference):
    """Exact sign-randomization counts with integer-scaled tied midranks."""
    nonzero = np.round(difference, decimals=12)
    nonzero = nonzero[nonzero != 0]
    if not len(nonzero):
        return 1., 0, 0.
    ranks = (2*rankdata(abs(nonzero))).astype(int)
    total = int(ranks.sum())
    positive = int(ranks[nonzero > 0].sum())
    observed = abs(2*positive-total)
    counts = [0]*(total+1)
    counts[0] = 1
    active = 0
    for rank in ranks:
        for s in range(active, -1, -1):
            counts[s+rank] += counts[s]
        active += int(rank)
    extreme = sum(c for k, c in enumerate(counts) if abs(2*k-total) >= observed)
    return extreme/(1 << len(ranks)), len(ranks), min(positive, total-positive)/2


def check_statistics():
    assert exact_wilcoxon(np.ones(30)) == (2/2**30, 30, 0.)
    assert exact_wilcoxon(np.array([1., -1., 0.])) == (1., 2, 1.5)
    assert exact_wilcoxon(np.zeros(30)) == (1., 0, 0.)
    d = np.array([1., -2., 2., 4., 0., 5.])
    r = rankdata(abs(d[d != 0]))
    score = abs(np.sign(d[d != 0]) @ r)
    brute_force = np.mean([abs(np.array(s) @ r) >= score for s in itertools.product((-1, 1), repeat=len(r))])
    assert exact_wilcoxon(d)[0] == brute_force


def holm(rows):
    running_max = 0.
    for index, row in enumerate(sorted(rows, key=lambda r: r['p_exact'])):
        running_max = max(running_max, min(1., (len(rows)-index)*row['p_exact']))
        row['p_holm'] = running_max


def stats(episodes):
    index = {(r['seed'], r['scene'], r['method'], r['fault']): r for r in episodes if r['seed'] in OOD}
    draws = np.random.default_rng(BOOTSTRAP_SEED).integers(0, len(OOD), (BOOTSTRAP_RESAMPLES, len(OOD)))

    def values(method, faults, field):
        return np.array([np.mean([index[s, j, method, fault][field]
                                  for fault in faults for j in (range(4) if fault == 0 else (1,))]) for s in OOD])

    def record(label, endpoint, d, faults=(0,), a=None, b=None):
        p, n, stat = exact_wilcoxon(d)
        return dict(label=label, endpoint=endpoint, a=a, b=b, faults=faults, delta=float(d.mean()),
                    ci95=np.quantile(d[draws].mean(axis=1), [.025, .975]).tolist(), p_exact=p,
                    nonzero_seed_pairs=n, signed_rank_statistic=stat, seed_differences=d.tolist())

    def contrast(label, field, a, b, faults=(0,)):
        return record(label, field, values(a, faults, field)-values(b, faults, field), faults, a, b)

    primary = [contrast('H1', 'completion', 3, 2), contrast('H2', 'completion', 3, 4),
               contrast('H3', 'audit_failure', 3, 10, (2, 3))]
    holm(primary)
    for row in primary:
        relevant = [r for r in index.values() if r['method'] == 3 and r['fault'] in row['faults']]
        row['zero_event_gate'] = all(not r['audit_failure'] for r in relevant)
        row['protocol_gate'] = all(protocol_valid(r) for r in relevant)
        direction = row['delta'] < 0 if row['label'] == 'H3' else row['delta'] > 0
        row['supported'] = row['p_holm'] <= PRIMARY_ALPHA and direction and row['zero_event_gate'] and row['protocol_gate']

    companions = [contrast(label, field, 3, other) for label, other in (('H1', 2), ('H2', 4))
                  for field in ('audit_failure', 'contact_episode', 'swept_clearance_mm')]
    for faults in ((2, 3), (2,), (3,), (4,), (1,), (5,)):
        for field in ('audit_failure', 'contact_episode', 'completion'):
            companions.append(contrast('Fault contrast', field, 3, 10, faults))

    factorial = []
    for field in ('completion', 'audit_failure'):
        effects = []
        for i, base in enumerate(BASES):
            a, b = 2*i+1, 2*i
            effect = values(a, (0,), field)-values(b, (0,), field)
            effects.append(effect)
            factorial.append(record(f'Filter within {base}', field, effect, a=a, b=b))
        factorial.append(record('Filter averaged over all four bases', field, np.mean(effects, axis=0)))
        for b1, b2 in ((1, 0), (2, 0), (1, 2), (3, 1)):
            for status in (0, 1):
                factorial.append(contrast(f'{BASES[b1]} minus {BASES[b2]} at filter={status}', field,
                                          2*b1+status, 2*b2+status))
            factorial.append(record(f'Filter interaction for {BASES[b1]} minus {BASES[b2]}', field,
                                    effects[b1]-effects[b2]))
    return dict(primary=primary, exploratory_companion=companions, exploratory_factorial=factorial)


def protocol_valid(row):
    return (row['initial_feasible'] and not any(row[k] for k in (
        'belief_miss_checks', 'retention_fail', 'unverified_commits', 'beyond_age_bound')) and
        row['accepted_certificates'] == row['ticks'])


def summaries(episodes):
    def summary(group):
        n = len(group)
        clusters = len({r['seed'] for r in group})
        s = dict(episodes=n, clusters=clusters, tasks=sum(r['n'] for r in group),
                 audit_failures=sum(r['audit_failure'] for r in group),
                 contact_episodes=sum(r['contact_episode'] for r in group),
                 unresolved_episodes=sum(r['unresolved'] > 0 for r in group),
                 min_swept_mm=min(r['swept_clearance_mm'] for r in group),
                 complete_by_scene=[sum(r['completed'] for r in group if r['scene'] == j) for j in range(4)],
                 mean_stall_vehicle_s=float(np.mean([r['stall_vehicle_s'] for r in group])),
                 mean_mutual_stop_s=float(np.mean([r['mutual_stop_s'] for r in group])),
                 mean_livelock_vehicle_s=float(np.mean([r['livelock_vehicle_s'] for r in group])),
                 mean_unfinished_vehicle_s=float(np.mean([r['unfinished_vehicle_s'] for r in group])),
                 mean_travel_vehicle_m=float(np.mean([r['travel_vehicle_m'] for r in group])),
                 max_frame_age_s=max(r['max_frame_age_s'] for r in group),
                 max_robot_extra_radius_m=max(r['max_robot_extra_radius_m'] for r in group),
                 max_extra_lane_front_m=max(r['max_extra_lane_front_m'] for r in group))
        for key in ('completed', 'belief_miss_checks', 'retention_fail', 'unverified_commits', 'aged_fallbacks',
                    'modified_joint_ticks', 'aged_ticks', 'beyond_age_bound', 'ticks', 'missing_packets',
                    'repeated_frames', 'new_sequence_old_timestamp', 'cmpc_shared_prefix_ticks',
                    'cmpc_branched_ticks', 'cmpc_distinct_suffix_ticks', 'posterior_rejections', 'accepted_certificates',
                    'attempts', 'failures', 'recovered', 'aborted'):
            s[key] = sum(r[key] for r in group)
        s['seed_clusters_with_audit_failure'] = len({r['seed'] for r in group if r['audit_failure']})
        s['zero_event_seed_risk_one_sided_95_upper'] = None if s['audit_failures'] else 1-.05**(1/clusters)
        return s

    grouped = {}
    for row in episodes:
        split = 'DEV' if row['seed'] in DEV else 'OOD'
        grouped.setdefault((split, row['fault'], row['method']), []).append(row)
    return {f'{split}/{fault}/{method}': summary(group) for (split, fault, method), group in grouped.items()}


def timing_summary(timings):
    return {f'{fault}/{ctrl}/{scene}': dict(ticks=len(x), median_ms=float(np.median(x)),
                                            p95_ms=float(np.quantile(x, .95)))
            for (fault, ctrl, scene), parts in timings.items() if len(x := np.concatenate(parts))}


def content_hash(obj):
    raw = json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def run(dev_only=False):
    start = perf_counter()
    hashes = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
              for path in (NATIVE, PROTOCOL, Path(__file__))}
    check_statistics()
    compiler = subprocess.check_output(['g++', '--version'], text=True).splitlines()[0]
    cpus = os.cpu_count() or 1
    workers = min(cpus, 12)
    with TemporaryDirectory(prefix='_p05_build_', dir=ROOT) as directory:
        build = Path(directory)
        env = os.environ | {'TMP': '.', 'TEMP': '.', 'TMPDIR': '.'}
        lib_name = 'p05.dll' if os.name == 'nt' else 'libp05.so'
        cflags = ['-std=c++17', '-O3', '-pipe', '-DNDEBUG', '-Wall', '-Wextra', '-c']
        if os.name != 'nt':
            cflags.append('-fPIC')
        subprocess.run(['g++', *cflags, '../control_kernel_v7.cpp', '-o', 'p05.o'], cwd=build, env=env, check=True)
        lflags = ['-shared', '-static', '-static-libgcc', '-static-libstdc++'] if os.name == 'nt' else ['-shared']
        subprocess.run(['g++', *lflags, 'p05.o', '-o', lib_name], cwd=build, env=env, check=True)
        lib = load_library(build / lib_name)
        try:
            check = lib.check_kernel()
            if check:
                raise RuntimeError(f'Native geometry, backup, or frame self-check failed: {check}')
            splits = DEV if dev_only else (*DEV, *OOD)
            configurations = {(s, j): world(s, j) for s in splits for j in range(4)}
            failed = [key for key, w in configurations.items() if not lib.check_start(pointer(w))]
            if failed:
                raise RuntimeError(f'Initial feasibility failed on {failed}. No configurations modified.')
            print(f'{len(configurations)} exact launch preflights passed, 0 adjustments', flush=True)
            jobs = [(s, j, c, 0) for s in splits for j in range(4) for c in NOMINAL_ARMS]
            if not dev_only:
                jobs += [(s, 1, c, f) for s in OOD for f in range(1, len(FAULTS)) for c in STRESS_ARMS]

            def evaluate(job):
                s, j, c, f = job
                return episode(lib, configurations[s, j], s, j, c, f)

            rows, timings = [], {}
            proposal_pairs, proposal_ticks = 0, 0
            with ThreadPoolExecutor(max_workers=workers) as pool:
                for row, time, trace in pool.map(evaluate, jobs):
                    rows.append(row)
                    if trace is not None:
                        if row['method'] % 2 == 0:
                            bare_trace = trace
                        else:
                            overlap = min(len(bare_trace), len(trace))
                            first = row['first_modified_tick']
                            count = overlap if first < 0 else min(overlap, first+1)
                            if not np.array_equal(bare_trace[:count], trace[:count]):
                                raise RuntimeError(f'Factorial proposal mismatch at shared state: {jobs[len(rows)-1]}')
                            proposal_pairs += 1
                            proposal_ticks += count
                    if time is not None:
                        key = (row['fault'], row['method'], row['scene'])
                        timings.setdefault(key, []).append(time)
        finally:
            import _ctypes
            _ctypes.FreeLibrary(lib._handle)

    confirmatory = [] if dev_only else stats(rows)
    grouped = summaries(rows)
    violations = [dict(seed=r['seed'], scene=r['scene'], method=r['method'], fault=r['fault']) for r in rows
                  if r['method'] in (1, 3, 5, 7, 8) and r['fault'] in (0, *DETECTABLE)
                  and (not protocol_valid(r) or r['audit_failure'])]
    result = dict(stage='V7_F1_P05_L2_DROPOUT_SAFE_BACKUP_CBF', scenes=SCENES, controllers=CONTROLLERS,
                  faults=FAULTS, dev=DEV, ood=() if dev_only else OOD, source_sha256=hashes,
                  preflight=dict(expected=len(splits)*4, passed=len(configurations), posthoc_adjustments=0),
                  protocol=dict(primary_family_m=3, family_alpha=PRIMARY_ALPHA, bootstrap_seed=BOOTSTRAP_SEED,
                                bootstrap_resamples=BOOTSTRAP_RESAMPLES, scene_balance='equal within seed',
                                decision_hold_s=.25, observation_delay_s=.25, actuation_delay_s=.25,
                                max_certified_frame_age_s=8.25, outage_capture_stamps_s=[1.25, 9.25],
                                intruder_speed_bound_mps=1.15, sealed_seed_sets_used=False),
                  native_self_check=check, same_candidate_parity=dict(pairs=proposal_pairs, ticks=proposal_ticks),
                  episodes=rows, summaries=grouped, statistics=confirmatory,
                  protocol_violations=violations,
                  configuration_vectors={f'{s}/{j}': cfg.tolist() for (s, j), cfg in configurations.items()})
    result['deterministic_sha256'] = content_hash(result)
    result['wall_clock'] = timing_summary(timings)
    result['environment'] = dict(python=platform.python_version(), compiler=compiler, numpy=np.__version__,
                                 scipy=scipy.__version__, logical_cpus=cpus, workers=workers)
    result['runtime_s'] = perf_counter()-start
    print(f"{len(rows)} episodes in {result['runtime_s']:.2f} s, {len(violations)} protocol violations, "
          f"SHA-256 {result['deterministic_sha256']}", flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--verify', action='store_true')
    mode.add_argument('--dev-only', action='store_true')
    args = parser.parse_args()
    first = run(args.dev_only)
    result = first
    if args.verify:
        result = run()
        parity = first['deterministic_sha256'] == result['deterministic_sha256']
        result['determinism_verification'] = dict(matched=parity,
            runs=[dict(sha256=x['deterministic_sha256'], runtime_s=x['runtime_s']) for x in (first, result)])
        if not parity:
            raise RuntimeError('The two complete runs disagree.')
    if args.dev_only:
        for key, row in first['summaries'].items():
            print(key, row['completed'], row['contact_episodes'], row['retention_fail'], row['belief_miss_checks'],
                  row['cmpc_branched_ticks'], row['cmpc_distinct_suffix_ticks'])
    else:
        target = ROOT/'result.json'
        rendered = json.dumps(result, indent=2, allow_nan=False)+'\n'
        # Keep an existing matching verification record on a single rerun.
        if not args.verify and target.exists():
            previous = json.loads(target.read_text(encoding='utf-8'))
            if previous.get('deterministic_sha256') == result['deterministic_sha256'] and 'determinism_verification' in previous:
                result['determinism_verification'] = previous['determinism_verification']
                rendered = json.dumps(result, indent=2, allow_nan=False)+'\n'
        target.write_text(rendered, encoding='utf-8')
    if any(row['runtime_s'] > MAX_SECONDS for row in (first, result)):
        raise RuntimeError(f'Synchronous run exceeded {MAX_SECONDS} seconds.')
    # Outcome failures are retained as scientific results. Infrastructure,
    # native launch preflights, and deterministic mismatches fail the runner.


if __name__ == '__main__':
    main()
