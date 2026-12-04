"""Run the frozen P05 v9 protocol twice with independent clean native builds."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import ctypes as ct

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parents[2]
ARCHIVE = WORKSPACE / 'experiments/dual_track_v8/l2_dropout_filtering/run_p05_v8.py'
sys.path.insert(0, str(ARCHIVE.parent))
import run_p05_v8 as archived
import numpy as np

SEEDS = tuple(range(6001, 6031))
HEADWAYS = (5, 7, 9, 11, 14, 20)
DUTIES = (0, 10, 20)
BAND = (7, 9, 11)
ARMS = ('Adaptive_DropoutSafe_ORCA', 'Fixed_WorstCase_PSF_ORCA',
        'OccAware_CMPC_BranchOpt', 'Legacy_v1.8', 'Bare_ORCA')
SCENES = (*archived.SCENES, 'Recurring headway junction')
LOCK = '7db9006104fdb6013cf6bd9572376717874b1651a3556266a428d22222870568'
SPEED, BLOCK, CROSS, HOLD, NOMINAL, BUDGET, HORIZON = 1.15, .584, 4., .25, .50, 8., 120.
STATIC = NOMINAL + BUDGET
EFFECTIVE = CROSS + 2 * BLOCK / SPEED
PTR = archived.PTR
ptr = archived.ptr
STREAM_METRICS = (
    'pair_clearance_m', 'wall_clearance_m', 'intruder_clearance_m', 'time_s', 'first_interval_s',
    'certificate_lower_m', 'max_frame_age_s', 'contacts', 'unresolved', 'completed', 'ticks',
    'first_a', 'first_b', 'missing_packets', 'repeated_frames', 'aged_ticks', 'beyond_age_bound',
    'unverified_commits', 'retention_fail', 'belief_miss_checks', 'nesting_violations', 'reservations',
    'fresh_pending_opportunities', 'fixed_pending_fresh_opportunities', 'cmpc_evaluations',
    'cmpc_failed_ticks', 'cmpc_shared_prefix_ticks', 'cmpc_branched_ticks', 'cmpc_distinct_suffix_ticks',
    'rejected', 'stale_launches', 'stale_reserved_holds')


def digest(path):
    return sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest()


def canonical(payload):
    return json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def verify_lock():
    assert (ROOT / 'protocol.sha256').read_text().split() == [LOCK, 'protocol.md']
    assert digest(ROOT / 'protocol.md') == LOCK
    assert set(SEEDS).isdisjoint((*archived.DEV, *archived.OOD))


def configure_stream(seed, h, duty):
    phase = h * np.random.default_rng(np.random.SeedSequence([seed, 5, 505])).random()
    release = 2 + 18 * np.arange(6) + np.random.default_rng(
        np.random.SeedSequence([seed, 5, 506])).uniform(-1, 1, 6)
    fault = np.zeros(480)
    bursts = []
    if duty:
        rng = np.random.default_rng(np.random.SeedSequence([seed, 5, 507, duty]))
        strata = 3 if duty == 10 else 6
        lengths = rng.permutation([8, 16, 24] * (strata // 3))
        first = int(rng.integers(2))
        for j, length in enumerate(lengths):
            width = 480 // strata
            start = int(rng.integers(j * width + 5, (j + 1) * width - length - 5 + 1))
            mode = 2 + (first + j) % 2
            fault[start:start + length] = mode
            bursts.append([start * HOLD, int(length) * HOLD, mode])
    assert np.count_nonzero(fault) * 100 == 480 * duty
    return np.r_[h, phase, release, fault], bursts


def stream_episode(lib, cfg, seed, h, duty, arm):
    metrics = np.empty(len(STREAM_METRICS) + 12)
    lib.run_stream(ptr(cfg), arm, ptr(metrics))
    row = {key: None if value >= 1e8 else int(value) if i >= 7 else float(value)
           for i, (key, value) in enumerate(zip(STREAM_METRICS, metrics[:-12], strict=True))}
    completed = metrics[-12:-6]
    launches = metrics[-6:]
    assert np.sum(completed >= 0) == row['completed']
    assert np.all(completed <= HORIZON)
    assert np.all(np.where(completed >= 0, completed >= cfg[2:8], True))
    assert row['ticks'] <= 479
    if arm == 2:
        assert row['cmpc_distinct_suffix_ticks'] <= row['cmpc_branched_ticks'] <= row['cmpc_shared_prefix_ticks']
    row.update(panel='stream', scene=5, method=arm, seed=seed, h_s=h, duty_pct=duty, n=6,
               audit_failure=int(bool(row['contacts'] or row['unresolved'])),
               completion=row['completed'] / 6,
               restricted_mean_s=float(np.mean(np.where(completed >= 0, completed, HORIZON) - cfg[2:8])),
               swept_clearance_mm=1000 * min(metrics[:3]),
               completions_s=completed.tolist(), launches_s=launches.tolist())
    if not row['audit_failure']:
        assert row['time_s'] == HORIZON and row['ticks'] == 479
    return row


def valid(row):
    if row['panel'] != 'stream':
        return bool(archived.valid(row))
    return not (any(row[key] for key in ('beyond_age_bound', 'unverified_commits', 'retention_fail',
                                         'belief_miss_checks', 'nesting_violations', 'rejected')) or
                row['completed'] > row['reservations'])


def primary_tests(preserved, stream):
    old = {(r['panel'], r['seed'], r['scene'], r['fault'], r['method']): r
           for r in preserved if r['panel'] in ('h1_anchor', 'nominal')}
    recurring = {(r['seed'], r['h_s'], r['duty_pct'], r['method']): r for r in stream}
    draws = np.random.default_rng(90522).integers(0, len(SEEDS), (10000, len(SEEDS)))
    specs = (
        ('H1', 3, 'audit_failure', -1, lambda s, a: [old['h1_anchor', s, 1, f, a] for f in (2, 3)]),
        ('H2', 2, 'completion', 1, lambda s, a: [old['nominal', s, j, 0, a] for j in range(5)]),
        ('H3', 1, 'completion', 1, lambda s, a: [recurring[s, h, d, a] for h, d in product(BAND, DUTIES)]),
        ('H4', 1, 'restricted_mean_s', -1, lambda s, a: [recurring[s, h, d, a] for h, d in product(BAND, DUTIES)]),
    )
    primary = []
    for label, comparator, key, sign, cell in specs:
        left = [cell(s, 0) for s in SEEDS]
        right = [cell(s, comparator) for s in SEEDS]
        a = np.array([np.mean([r[key] for r in per_seed]) for per_seed in left])
        b = np.array([np.mean([r[key] for r in per_seed]) for per_seed in right])
        delta = a - b
        p, nz, rank = archived.signed_rank(delta)
        failures = sum(r['audit_failure'] for rr in left for r in rr)
        violations = sum(not valid(r) for rr in left for r in rr)
        primary.append(dict(label=label, comparator=comparator, endpoint=key, expected_sign=sign,
                            adaptive_mean=float(a.mean()), comparator_mean=float(b.mean()),
                            delta=float(delta.mean()), seed_differences=delta.tolist(),
                            ci95=np.quantile(np.mean(delta[draws], axis=1), [.025, .975]).tolist(),
                            p_exact=p, nonzero_pairs=nz, signed_rank=rank,
                            adaptive_audit_failures=failures, adaptive_protocol_violations=violations))
    adjusted = 0.
    for i, r in enumerate(sorted(primary, key=lambda r: r['p_exact'])):
        adjusted = max(adjusted, min(1., (4 - i) * r['p_exact']))
        r.update(p_holm=adjusted, supported=bool(adjusted <= .05 and r['expected_sign'] * r['delta'] > 0
                 and not (r['adaptive_audit_failures'] or r['adaptive_protocol_violations'])))
    return primary


def stream_summary(rows):
    groups = {}
    for r in rows:
        groups.setdefault(f"{r['h_s']}/{r['duty_pct']}/{r['method']}", []).append(r)
        groups.setdefault(f"all/{r['method']}", []).append(r)
        if r['h_s'] in BAND:
            groups.setdefault(f"band/{r['method']}", []).append(r)
    totals = ('completed', 'audit_failure', 'missing_packets', 'repeated_frames', 'reservations',
              'fresh_pending_opportunities', 'fixed_pending_fresh_opportunities', 'belief_miss_checks',
              'nesting_violations', 'retention_fail', 'unverified_commits', 'beyond_age_bound',
              'cmpc_evaluations', 'cmpc_failed_ticks', 'cmpc_shared_prefix_ticks', 'cmpc_branched_ticks',
              'cmpc_distinct_suffix_ticks', 'rejected', 'stale_launches', 'stale_reserved_holds')
    result = {}
    for key, group in groups.items():
        summary = {k: sum(r[k] for r in group) for k in totals}
        seeds = len({r['seed'] for r in group})
        summary.update(episodes=len(group), tasks=6 * len(group),
                       contacts=sum(r['contacts'] > 0 for r in group),
                       unresolved=sum(r['unresolved'] > 0 for r in group),
                       completion=float(np.mean([r['completion'] for r in group])),
                       restricted_mean_s=float(np.mean([r['restricted_mean_s'] for r in group])),
                       min_swept_mm=min(r['swept_clearance_mm'] for r in group),
                       mean_audited_s=float(np.mean([r['time_s'] for r in group])),
                       max_frame_age_s=max(r['max_frame_age_s'] for r in group),
                       zero_event_upper_95=1 - .05**(1 / seeds) if summary['audit_failure'] == 0 else None)
        result[key] = summary
    return result


def pass_native(configs, workloads, recurring, schedules, workers):
    with TemporaryDirectory(prefix='native_', dir=ROOT) as temporary:
        build = Path(temporary)
        dll = 'p05.dll' if os.name == 'nt' else 'p05.so'
        flags = ('-static', '-static-libgcc', '-static-libstdc++') if os.name == 'nt' else ('-fPIC',)
        env = {**os.environ, 'TEMP': '.', 'TMP': '.', 'TMPDIR': '.'}
        pic = ('-fPIC',) if os.name != 'nt' else ()
        subprocess.run(['g++', '-std=c++17', '-O3', '-Wall', '-Wextra', '-pipe', *pic,
                        '-c', '../control_kernel_v9.cpp', '-o', 'p05.o'], cwd=build, env=env, check=True)
        subprocess.run(['g++', '-shared', *flags, 'p05.o', '-o', dll], cwd=build, env=env, check=True)
        lib = ct.CDLL(str(build / dll))
        lib.run_episode.argtypes = (PTR, ct.c_int, ct.c_int, ct.c_double, ct.c_double, ct.c_double, PTR, PTR, PTR, PTR)
        lib.run_episode.restype = None
        lib.check_start.argtypes = (PTR, ct.c_double)
        lib.check_corner.argtypes = lib.check_stream_start.argtypes = (PTR,)
        lib.run_stream.argtypes = (PTR, ct.c_int, PTR)
        lib.run_stream.restype = None
        try:
            assert lib.check_kernel() == 0 and lib.check_stream_theorem() == 0
            starts = sorted({(s, j, t) for _, s, j, t, _, _, _ in workloads})
            for s, j, t in starts:
                if not lib.check_start(ptr(configs[s, j]), t / 2):
                    raise RuntimeError(f'Unmodified preserved start failed {s, j, t}')
            for seed in SEEDS:
                if code := lib.check_corner(ptr(configs[seed, 4])):
                    raise RuntimeError(f'Unmodified Scene 5 branch witness failed {seed, code}')
            for key, cfg in recurring.items():
                if not lib.check_stream_start(ptr(cfg)):
                    raise RuntimeError(f'Unmodified Scene 6 start failed {key}')

            def evaluate(job):
                if job[0] == 'stream':
                    _, s, h, d, arm = job
                    return stream_episode(lib, recurring[s, h, d], s, h, d, arm), None
                row, _, proposal, _ = archived.evaluate(lib, configs[job[1:3]], job, False)
                return row, proposal

            stream, preserved, proposals = [], [], {}
            stream_jobs = [('stream', *key, arm) for key in recurring for arm in range(5)]
            with ThreadPoolExecutor(max_workers=workers) as pool:
                for row, prop in pool.map(evaluate, (*workloads, *stream_jobs)):
                    (stream if row['panel'] == 'stream' else preserved).append(row)
                    if prop is not None:
                        proposals[row['seed'], row['scene'], row['method']] = (row, prop)
            paired_ticks = 0
            for seed, j, arm in product(SEEDS, range(5), (0, 1)):
                row, prop = proposals[seed, j, arm]
                _, bare = proposals[seed, j, 4]
                first = row['first_modified_tick']
                n = min(len(prop), len(bare), first + 1 if first >= 0 else len(prop))
                assert np.array_equal(prop[:n], bare[:n]), (seed, j, arm)
                paired_ticks += n
        finally:
            if os.name == 'nt':
                import _ctypes
                _ctypes.FreeLibrary(lib._handle)

    def _src(n):
        p = ROOT / n
        return p if p.exists() else WORKSPACE / 'results/system_evolution_v9' / n
    sources = {name: digest(_src(name)) for name in ('protocol.md', 'protocol.sha256',
               'THEORY_HEADWAY_SEPARATION.md', 'control_kernel_v9.cpp', 'run_p05_v9.py')}
    sources[str(ARCHIVE.relative_to(WORKSPACE).as_posix())] = digest(ARCHIVE)
    return dict(stage='l2_headway_separation', seed_ids=SEEDS, scenes=SCENES, methods=ARMS,
                source_sha256=sources, nominal_latency_s=NOMINAL, bootstrap_replicates=10000, holm_m=4,
                historical_anchor=dict(seed_ids=list(range(5001, 5031)), adaptive_completed=113, legacy_completed=20,
                                       per_encoding_tasks=120, source='results/dual_track_v8/L2_BRANCH_CMPC_DROPOUT_REPORT.md'),
                theorem=dict(crossing_stroke_s=CROSS, effective_crossing_s=EFFECTIVE, exclusion_radius_m=BLOCK,
                             hold_s=HOLD, external_bound_mps=SPEED, outage_budget_s=BUDGET, static_lag_s=STATIC,
                             fresh_threshold_s=NOMINAL + EFFECTIVE, requested_upper_s=BUDGET + EFFECTIVE,
                             fixed_threshold_s=STATIC + EFFECTIVE, tested_headway_s=HEADWAYS, duty_pct=DUTIES,
                             primary_headway_s=BAND, horizon_s=HORIZON,
                             widths=[dict(h_s=h, fresh_s=max(0, h - NOMINAL - EFFECTIVE),
                                          fixed_s=max(0, h - STATIC - EFFECTIVE)) for h in HEADWAYS]),
                verification_checks=dict(preserved_starts=len(starts), corner_witnesses=len(SEEDS),
                                         recurring_starts=len(recurring), posthoc_adjustments=0,
                                         native_kernel_exit=0, native_theorem_exit=0,
                                         shared_nominal_proposal_pairs=2 * len(SEEDS) * 5, shared_proposal_ticks=paired_ticks),
                schedules=schedules, episodes=preserved, stream_episodes=stream,
                preserved_summaries=archived.group_rows(preserved), stream_summaries=stream_summary(stream),
                primary=primary_tests(preserved, stream))


def regenerate_inputs():
    configs = {(s, j): archived.corner(s) if j == 4 else archived.world(s, j) for s, j in product(SEEDS, range(5))}
    recurring, schedules = {}, []
    for s, h, duty in product(SEEDS, HEADWAYS, DUTIES):
        cfg, bursts = configure_stream(s, h, duty)
        recurring[s, h, duty] = cfg
        schedules.append(dict(seed=s, h_s=h, duty_pct=duty, phase_s=cfg[1], releases_s=cfg[2:8].tolist(), bursts=bursts))
    return configs, archived.jobs(), recurring, schedules


def run_all():
    verify_lock()
    # Reuse the original OOD distributions verbatim with the new seed IDs.
    archived.DEV, archived.OOD = (), SEEDS
    workers = min(os.cpu_count() or 1, 32)
    start = perf_counter()
    timings, hashes, previous = [], [], None
    for i in range(2):
        begin = perf_counter()
        result = pass_native(*regenerate_inputs(), workers)
        payload = canonical(result)
        timings.append(perf_counter() - begin)
        hashes.append(sha256(payload).hexdigest())
        print(f'Pass {i + 1} | {len(result["episodes"]) + len(result["stream_episodes"])} episodes | '
              f'{timings[-1]:.2f} s | {hashes[-1]}', flush=True)
        if previous is not None and previous != payload:
            raise RuntimeError('Untimed native and statistical payload failed bit-exact verification')
        previous = payload
    total = perf_counter() - start
    output = dict(result=result, canonical_sha256=hashes[0],
                  verification=dict(matched=hashes[0] == hashes[1], sha256_passes=hashes,
                                    pass_s=timings, total_s=total, within_time_budget=total <= 60,
                                    canonical_bytes=len(payload), workers=workers, python=platform.python_version(),
                                    numpy=np.__version__, compiler=subprocess.check_output(['g++', '--version'], text=True).splitlines()[0]))
    from report_p05_v9 import render
    (ROOT / 'result.json').write_text(json.dumps(output, separators=(',', ':'), allow_nan=False) + '\n', encoding='utf-8')
    (ROOT / 'report.md').write_text(render(output), encoding='utf-8')
    print(f'Bit-exact double run in {total:.2f} s. Result JSON and report written.', flush=True)
    if not output['verification']['within_time_budget']:
        raise RuntimeError('Frozen 60 s wall-clock target missed')


if __name__ == '__main__':
    run_all()
