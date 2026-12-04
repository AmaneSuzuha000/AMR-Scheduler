"""Run the locked P04 study, verify two native builds/runs and publish results."""
import argparse
import ctypes as ct
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from hashlib import sha256
import json
import os
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parents[2]
for key in ('TEMP', 'TMP', 'TMPDIR'):
    os.environ[key] = str(ROOT)
for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'BLIS_NUM_THREADS'):
    os.environ[key] = '1'

import numpy as np

SEEDS = tuple(range(8001, 8031))
ZONES = (3, 6, 9)
SCALE = (*ZONES, 12, 15)
N, AGE, EXPOSURE = 200, 12, 360
LOCK = 'd967ae720d16cdc9a0bf666cc164f8cc8fa571c7a343aa5fbf3ad166015fdd16'
ARMS = ('Escrow_Unbounded', 'GlobalDrain_Guard', 'Banker_SafeState_Only', 'LEBA',
        'DETA_Exact', 'DETA_Greedy', 'TE_FCFS_Reservation', 'Banker_Aging_Hybrid',
        'RAS_ZoneBuffer_Guard', 'Static_Margin_0', 'Static_Margin_3', 'DETA_AdaptiveMargin')
AGE_ARMS = (1, 3, 4, 5, 7, 8, 9, 10, 11)
COMPARATORS = (1, 7, 8, 6)
AUDIT_ORDER = (4, 5, 3, 1, 7, 8, 0, 2, 6)
KEYS = '''completed minority_completed admitted minority_admitted offered minority_offered censored minority_censored
observed_max_minority_wait initial_minority_offered initial_minority_censored sum_release_to_exit
max_release_to_exit active_at_horizon lock_ticks bound_violations full_wait_checks minimum_bound_slack
followup_ticks followup_lock_ticks branch_nodes cap_hits same_state_score_gap same_state_grant_gap
same_state_suboptimal_slots capped_score_gap_vs_greedy capped_grant_gap_vs_greedy target_ticks early_target_grants
temporal_overlap_grants bookings booking_lead_sum planned_holds global_freeze_ticks masked_head_slots
oracle_calls oracle_timeouts buffer_denials idle_reserved_unit_ticks evacuation_transfers
audit_replay_ticks refuge_units feasible_start missing_continuation_ticks direct_wait_checks direct_violations direct_minimum_slack
handoffs clear_receipts hold_receipts overrun_receipts burst_handoffs recovery_ticks move_vetoes start_vetoes
missed_deadlines padding_slots pad_0 pad_1 pad_2 pad_3 burst_slots'''.split()
PHYSICAL = ('lock_ticks', 'followup_lock_ticks', 'missing_continuation_ticks', 'audit_replay_ticks', 'feasible_start')
RECEIPTS = ('handoffs', 'clear_receipts', 'hold_receipts', 'overrun_receipts', 'burst_handoffs',
            'recovery_ticks', 'move_vetoes', 'start_vetoes', 'missed_deadlines', 'padding_slots',
            'pad_0', 'pad_1', 'pad_2', 'pad_3', 'burst_slots')
MECHANISMS = ('target_ticks', 'early_target_grants', 'temporal_overlap_grants', 'bookings',
              'booking_lead_sum', 'planned_holds', 'global_freeze_ticks', 'masked_head_slots',
              'buffer_denials', 'idle_reserved_unit_ticks', 'evacuation_transfers', 'oracle_calls',
              'oracle_timeouts', 'cap_hits')
SCALE_DIAGNOSTICS = ('branch_nodes', 'cap_hits', 'same_state_score_gap', 'same_state_grant_gap',
                     'same_state_suboptimal_slots', 'capped_score_gap_vs_greedy', 'capped_grant_gap_vs_greedy')


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')


def digest(path):
    return sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest()


def totals(rows, keys):
    return {key: sum(row[key] for row in rows) for key in keys}


def mean(values):
    return float(np.mean(list(values)))


def native(folder):
    windows = os.name == 'nt'
    dll = 'kernel.dll' if windows else 'kernel.so'
    env = {**os.environ, 'TEMP': '.', 'TMP': '.', 'TMPDIR': '.'}
    run(['g++', '-std=c++17', '-O3', '-pipe', *([] if windows else ['-fPIC']), '-c',
         '../live_v9.cpp', '-o', 'live.o'], cwd=folder, check=True, env=env)
    run(['g++', '-shared', *(['-static', '-static-libgcc', '-static-libstdc++'] if windows else []),
         'live.o', '-o', dll], cwd=folder, check=True, env=env)
    lib = ct.CDLL(str(folder / dll))
    lib.live_v9.argtypes = [ct.c_int]*6 + [ct.c_void_p, ct.c_void_p, ct.POINTER(ct.c_uint64)]
    lib.live_v9.restype = None
    if lib.live_stat_count() != len(KEYS):
        raise ValueError('Native counter layout differs from the Python reader')
    return lib


def episode(lib, task, timing=False):
    seed, z, h, arm = task
    age = AGE if arm in AGE_ARMS else -1
    counts = np.zeros(len(KEYS), np.int64)
    elapsed = np.empty(EXPOSURE) if timing else None
    work = ct.c_uint64()
    lib.live_v9(N, z, h, seed, arm, age, counts.ctypes.data,
                None if elapsed is None else elapsed.ctypes.data, ct.byref(work))
    row = dict(seed=seed, Z=z, H=h, arm=ARMS[arm], A=None if age < 0 else age,
               workload_fnv64=f'{work.value:016x}', **dict(zip(KEYS, map(int, counts))))
    if age < 0:
        row['minimum_bound_slack'] = row['direct_minimum_slack'] = None
    return (row, elapsed) if timing else row


def percent(row, initial=False):
    prefix = 'initial_' if initial else ''
    count = row[prefix+'minority_offered']
    return Fraction(100*row[prefix+'minority_censored'], count) if count else Fraction(0)


def signed_rank(deltas):
    ranked = sorted((abs(d), d > 0) for d in deltas if d)
    ranks = []
    i = 0
    while i < len(ranked):
        j = i+1
        while j < len(ranked) and ranked[j][0] == ranked[i][0]:
            j += 1
        ranks.extend((i+1+j, flag) for _, flag in ranked[i:j])
        i = j
    center = sum(rank for rank, _ in ranks)
    pos = sum(rank for rank, positive in ranks if positive)
    counts = [1]+[0]*center
    seen = 0
    for rank, _ in ranks:
        for i in range(seen, -1, -1):
            counts[i+rank] += counts[i]
        seen += rank
    denominator = 2**len(ranks)
    assert sum(counts) == denominator
    tail = sum(n for i, n in enumerate(counts) if abs(2*i-center) >= abs(2*pos-center))
    return dict(p=tail/denominator, exact_tail_count=tail, exact_sign_assignments=denominator,
                nonzero_pairs=len(ranks), doubled_positive_sum=pos, doubled_rank_total=center)


def summarize_audit(rows):
    bounded = rows[0]['A'] is not None
    return dict(episodes=len(rows), **totals(rows, (*PHYSICAL, 'full_wait_checks', 'bound_violations',
                                                  'direct_wait_checks', 'direct_violations')),
                minimum_bound_slack=min(r['minimum_bound_slack'] for r in rows) if bounded else None,
                direct_minimum_slack=min(r['direct_minimum_slack'] for r in rows) if bounded else None,
                followed_at_horizon=sum(r['censored'] for r in rows) if bounded else None)


def summarize(index):
    draws = np.random.default_rng(17004).integers(0, len(SEEDS), size=(10_000, len(SEEDS)))

    def bootstrap(values):
        sample = np.array(values, dtype=float)
        return np.quantile(sample[draws].mean(axis=1), [.025, .975]).tolist()

    def cell(z, h, arm):
        zones = ZONES if z == 'pooled' else (z,)
        return [index[s, q, h, arm] for s in SEEDS for q in zones]

    tests = []
    for arm in COMPARATORS:
        test = dict(comparator=ARMS[arm], endpoints={})
        for name, measure in (('completed', lambda row: row['completed']), ('minority_censor_pp', percent)):
            paired = [Fraction(sum(measure(index[s, z, 2, 4])-measure(index[s, z, 2, arm])
                                   for z in ZONES), len(ZONES)) for s in SEEDS]
            test['endpoints'][name] = dict(delta=mean(paired), ci=bootstrap(paired), **signed_rank(paired),
                                           seed_deltas=[str(d) for d in paired])
        test['joint_p'] = max(v['p'] for v in test['endpoints'].values())
        tests.append(test)
    adj = 0
    for rank, test in enumerate(sorted(tests, key=lambda test: test['joint_p'])):
        adj = max(adj, min(1., (len(tests)-rank)*test['joint_p']))
        test['holm_p'] = adj
        test['favorable_signs'] = (test['endpoints']['completed']['delta'] > 0 and
                                    test['endpoints']['minority_censor_pp']['delta'] < 0)
        test['joint_support'] = adj <= .05 and test['favorable_signs']
        test['decision'] = ('Joint support' if test['joint_support'] else
                            'Sign gate failed' if not test['favorable_signs'] else 'Holm unresolved')

    main = []
    audits = []
    burst = []
    for z in (*ZONES, 'pooled'):
        points = []
        for arm in range(9):
            rows = cell(z, 2, arm)
            point = dict(Z=z, arm=ARMS[arm], minority_censor_pp=mean(percent(r) for r in rows),
                         initial_censor_pp=mean(percent(r, True) for r in rows),
                         mean_release_to_exit=mean(Fraction(r['sum_release_to_exit'], r['completed'])
                                                   for r in rows if r['completed']),
                         no_minority_release_episodes=sum(not r['minority_offered'] for r in rows),
                         mechanism_totals=totals(rows, MECHANISMS))
            point.update({k: mean(r[k] for r in rows) for k in ('completed', 'admitted', 'offered',
                         'minority_completed', 'minority_offered', 'observed_max_minority_wait')})
            points.append(point)
        for p in points:
            p['frontier'] = not any(q['completed'] >= p['completed'] and q['minority_censor_pp'] <= p['minority_censor_pp']
                                    and (q['completed'] > p['completed'] or q['minority_censor_pp'] < p['minority_censor_pp'])
                                    for q in points)
        main.extend(points)
        for h in (2, 3):
            for arm in AUDIT_ORDER:
                rows = cell(z, h, arm)
                kind = {1: 'global', 7: 'witness_global', 8: 'witness_global'}.get(arm, 'direct' if arm in AGE_ARMS else None)
                audits.append(dict(Z=z, H=h, arm=ARMS[arm], applicable_bound=kind,
                                   completed=mean(r['completed'] for r in rows), **summarize_audit(rows)))
        for arm in range(9, 12):
            rows = cell(z, 2, arm)
            counters = totals(rows, RECEIPTS)
            burst.append(dict(Z=z, H=2, arm=ARMS[arm], completed=mean(r['completed'] for r in rows),
                              overrun_rate=counters['overrun_receipts']/counters['handoffs'],
                              mean_padding=counters['padding_slots']/sum(r['admitted'] for r in rows),
                              **counters, **summarize_audit(rows)))

    scaling = []
    for z in SCALE:
        exact, greedy = cell(z, 2, 4), cell(z, 2, 5)
        deltas = [a['completed']-b['completed'] for a, b in zip(exact, greedy)]
        scaling.append(dict(Z=z, exact_completed=mean(r['completed'] for r in exact),
                            greedy_completed=mean(r['completed'] for r in greedy),
                            paired_exact_minus_greedy=mean(deltas), paired_ci=bootstrap(deltas),
                            **totals(exact, SCALE_DIAGNOSTICS)))
    return dict(primary_joint_tests=tests, main_arms=main, wait_audits=audits, burst_arms=burst, scaling=scaling)


def tasks(seeds):
    pristine = [(s, z, h, arm) for h in (2, 3) for z in ZONES for arm in range(9) for s in seeds]
    scaling = [(s, z, 2, arm) for z in SCALE if z not in ZONES for arm in (4, 5) for s in seeds]
    burst = [(s, z, 2, arm) for z in ZONES for arm in range(9, 12) for s in seeds]
    return [*pristine, *scaling, *burst]


def isolated_timings(lib, index):
    summary = []
    for z in SCALE:
        for arm in (4, 5):
            samples = []
            for seed in SEEDS:
                task = (seed, z, 2, arm)
                row, times = episode(lib, task, timing=True)
                assert index[task] == row
                samples.append(times)
            values = np.concatenate(samples)
            quantiles = dict(zip(('p50_ms', 'p95_ms', 'p99_ms'), np.quantile(values, [.5, .95, .99]).tolist()))
            summary.append(dict(Z=z, arm=ARMS[arm], n=len(values), max_ms=float(values.max()), **quantiles))
    return summary


def run_once(workers, provenance, smoke):
    start = perf_counter()
    with TemporaryDirectory(prefix='native_', dir=ROOT) as temp:
        lib = native(Path(temp))
        try:
            checks = lib.live_v9_checks()
            assert checks == 248
            work = tasks((2001,) if smoke else SEEDS)
            with ThreadPoolExecutor(max_workers=workers) as pool:
                episodes = list(pool.map(lambda task: episode(lib, task), work))
            index = dict(zip(work, episodes))
            assert len(index) == len(episodes)
            fingerprints = {}
            for (_, _, _, arm), row in index.items():
                key = (row['seed'], row['Z'], row['H'], arm >= 9)
                assert fingerprints.setdefault(key, row['workload_fnv64']) == row['workload_fnv64']
            print(f'{len(episodes)} episodes drained with matched workload fingerprints', flush=True)
            if smoke:
                return None, None
            timings = isolated_timings(lib, index)
        finally:
            if os.name == 'nt':
                unload = ct.windll.kernel32.FreeLibrary
                unload.argtypes = [ct.c_void_p]
                if not unload(lib._handle):
                    raise OSError('Could not unload native build')
    canonical = dict(schema=9, seeds=SEEDS, native_cases=checks, episodes=episodes,
                     **provenance, **summarize(index))
    return canonical, dict(wall_s=perf_counter()-start, isolated_latency=timings)


def lock_protocol():
    actual = digest(ROOT/'protocol.md')
    entry = (ROOT/'protocol.sha256').read_text(encoding='ascii').split()
    if entry != [LOCK, 'protocol.md'] or actual != LOCK:
        raise ValueError('Frozen protocol or SHA-256 lock differs from the registered bytes')


def provenance():
    sources = {name: ROOT/name for name in ('protocol.md', 'protocol.sha256', 'live_v9.cpp', 'run_p04_v9.py')}
    sources['v8_protocol.md'] = WORKSPACE/'experiments/dual_track_v8/l3_bounded_waiting/protocol.md'
    sources['v8_live.cpp'] = WORKSPACE/'experiments/dual_track_v8/l3_bounded_waiting/live_v8.cpp'
    sources['v8_theory.md'] = WORKSPACE/'results/dual_track_v8/THEORY_BOUNDED_WAITING_V8.md'
    return dict(source_sha256={key: digest(path) for key, path in sources.items()},
                design=dict(N=N, A=AGE, exposure_slots=EXPOSURE, main_Z=ZONES, scaling_Z=SCALE,
                            audit_Z=ZONES, audit_H=(2, 3), frames={'2': 14, '3': 19}, arms=ARMS,
                            branch_cap=100000, oracle_budget=2048, alpha=.05, holm_m=4,
                            bootstrap_draws=10000, bootstrap_seed=17004, clear_threshold=8,
                            burst_slots=54, quiet_slots=306, slot_seconds=3))


def render_report(result):
    lines = ['# P04 v9 — Pristine confirmation and adaptive handoff margin', '',
             'Seeds 8001–8030 are disjoint from DEV 2001–2020 and v7/v8 5001–5030. '
             'N=200, A=12 for age-triggered arms, and exposure [0,360). The three topologies Z=3,6,9 '
             'receive equal within-seed weight. [Frozen protocol](protocol.md) · [Results and episode rows](result.json)', '',
             '## Pristine paired confirmation', '',
             'Each contrast is DETA Exact minus comparator. Censoring differences use percentage points. '
             'Brackets give marginal 95% paired seed-cluster percentile intervals from 10,000 resamples. '
             'The maximum of the two exact two-sided signed-rank p-values enters the four-test Holm family. '
             'Joint support requires Holm rejection and favorable paired mean signs.', '',
             '| Comparator | Trips Δ [95% CI] | Trips p | Minority censor Δ [95% CI] | Censor p | Joint p | Holm p | Decision |',
             '|---|---:|---:|---:|---:|---:|---:|---|']

    def interval(endpoint):
        return f"{endpoint['delta']:+.2f} [{endpoint['ci'][0]:+.2f}, {endpoint['ci'][1]:+.2f}]"

    for t in result['primary_joint_tests']:
        trip, censor = (t['endpoints'][key] for key in ('completed', 'minority_censor_pp'))
        lines.append(f"| `{t['comparator']}` | {interval(trip)} | {trip['p']:.6g} | {interval(censor)} | "
                     f"{censor['p']:.6g} | {t['joint_p']:.6g} | {t['holm_p']:.6g} | {t['decision']} |")
    te = next(t for t in result['primary_joint_tests'] if t['comparator'] == ARMS[6])
    trip, censor = (te['endpoints'][key]['delta'] for key in ('completed', 'minority_censor_pp'))
    if trip > 0 and censor > 0:
        lines += ['', 'Against TE-FCFS, DETA Exact completed more trips while TE-FCFS had lower realized minority censoring. '
                  'Its adjusted p-value quantifies evidence of endpoint differences, and the sign gate gives a trade-off.']
    lines += ['', 'The censor denominator is the realized minority release cohort. Policies change future release opportunities '
              'through their completion times. The initial-cohort column uses the matched first releases. Observed maximum waits '
              'include censored lower bounds. Release-to-exit means condition on completion.', '',
              '| Arm | Trips | Minority trips | Starts | Releases | Minority releases | Censor % | Initial censor % | Max minority wait | Mean release to exit |',
              '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    keys = ('completed', 'minority_completed', 'admitted', 'offered', 'minority_offered', 'minority_censor_pp',
            'initial_censor_pp', 'observed_max_minority_wait', 'mean_release_to_exit')
    for row in result['main_arms']:
        if row['Z'] == 'pooled':
            lines.append(f"| `{row['arm']}` | " + ' | '.join(f'{row[key]:.2f}' for key in keys) + ' |')
    no_minority = sum(r['no_minority_release_episodes'] for r in result['main_arms'] if r['Z'] == 'pooled')
    lines += ['', f'Episodes without a realized minority release across all primary arms: {no_minority}.', '',
              'Descriptive Pareto frontiers by topology (more trips and less censoring).', '']
    for z in (*ZONES, 'pooled'):
        names = ', '.join(f"`{r['arm']}`" for r in result['main_arms'] if r['Z'] == z and r['frontier'])
        lines.append(f'- **{z}** · {names}')

    lines += ['', '## Full wait-bound and physical audits', '',
              'Each arm has 90 episodes per route length. Follow-up counts requests pending at slot 360 '
              'that were later granted. Structural-lock counts include exposure and follow-up. '
              'The direct reference is `A + 14J_S + 26` for H=2 and `A + 19J_S + 36` for H=3. '
              'It is the applicable bound for DETA Exact, DETA Greedy and LEBA. '
              'GlobalDrain uses `A + D(J_global + 1)`. Aged Banker and RAS use '
              '`A + (D + 9HN + 1)(J_global + 1)`. Slack equals bound minus observed wait in slots.', '']
    for arm in AUDIT_ORDER[:6]:
        lines += [f'### `{ARMS[arm]}`', '',
                  '| H | Full waits | Followed past exposure | Applicable slack min | Applicable violations | Direct slack min | Direct violations | Structural-lock ticks | Missing continuations |',
                  '|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
        for r in result['wait_audits']:
            if (r['Z'], r['arm']) != ('pooled', ARMS[arm]):
                continue
            cols = [r['H'], r['full_wait_checks'], r['followed_at_horizon'], r['minimum_bound_slack'],
                    r['bound_violations'], r['direct_minimum_slack'], r['direct_violations'],
                    r['lock_ticks']+r['followup_lock_ticks'], r['missing_continuation_ticks']]
            lines.append('| ' + ' | '.join(f'{v:,}' for v in cols) + ' |')
        lines.append('')
    lines += ['### Physical audits of no-age controls', '',
              '| Arm | H | Structural-lock ticks | Missing continuations |', '|---|---:|---:|---:|']
    for r in result['wait_audits']:
        if r['Z'] == 'pooled' and r['applicable_bound'] is None:
            locks = r['lock_ticks']+r['followup_lock_ticks']
            lines.append(f"| `{r['arm']}` | {r['H']} | {locks:,} | {r['missing_continuation_ticks']:,} |")
    timeouts = sum(r['oracle_timeouts'] for r in result['episodes'] if r['arm'] in ARMS[:9])
    lines += ['', f'Observed drain-oracle budget exhaustions in the pristine and scaling exposures total {timeouts:,}.', '']

    lines += ['## Bursty L2 handoff stress', '',
              'Each 360-slot episode contains 54 burst slots and 306 quiet slots in a matched calendar. '
              'The injected handoff delay is 1–3 slots. The overrun denominator comprises handoffs first intrinsically ready '
              'within exposure and followed through transfer. Hold and overrun receipts can occur on the same handoff. '
              'A hold can increase future padding before a booking overruns. Existing bookings keep their committed padding. '
              'Without enough advance slack or a predictive trigger, an unannounced burst can overrun its first exposed booking. '
              'Three-slot padding covers the injected delay under immediate eligible transfers. '
              'The physical interlock protects admissible movements and drain paths during recovery, which can miss protected '
              'deadlines and invalidate the assumptions of the nominal wait theorem. The burst comparisons are descriptive.', '',
              '| Arm | Trips mean | Handoffs | Burst-affected | Clear | Hold | Overrun | Overrun % | Mean padding |',
              '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    burst = [r for r in result['burst_arms'] if r['Z'] == 'pooled']
    for r in burst:
        lines.append(f"| `{r['arm']}` | {r['completed']:.2f} | {r['handoffs']:,} | {r['burst_handoffs']:,} | "
                     f"{r['clear_receipts']:,} | {r['hold_receipts']:,} | {r['overrun_receipts']:,} | "
                     f"{100*r['overrun_rate']:.2f} | {r['mean_padding']:.2f} |")
    lines += ['', 'Recovery, appointments, and wait audits include exposure and follow-up.', '',
              '| Arm | Full waits | Nominal slack min | Nominal violations | Structural-lock ticks | Missing continuations | Recovery ticks | Move vetoes | Start vetoes | Missed deadlines |',
              '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for r in burst:
        cols = [r['full_wait_checks'], r['direct_minimum_slack'], r['direct_violations'], r['lock_ticks']+r['followup_lock_ticks'],
                r['missing_continuation_ticks'], r['recovery_ticks'], r['move_vetoes'], r['start_vetoes'], r['missed_deadlines']]
        lines.append(f"| `{r['arm']}` | " + ' | '.join(f'{v:,}' for v in cols) + ' |')
    lines += ['', 'Overrun rates include recovery-delayed transfers, including handoffs first ready in quiet slots. '
              'An exposure cohort is followed through transfer, even if the scheduled crossing extends beyond slot 360.', '',
              '| Z | Arm | Trips mean | Overruns / handoffs | Overrun % | Nominal violations | Structural-lock ticks |',
              '|---:|---|---:|---:|---:|---:|---:|']
    for r in result['burst_arms']:
        if r['Z'] != 'pooled':
            locks = r['lock_ticks']+r['followup_lock_ticks']
            lines.append(f"| {r['Z']} | `{r['arm']}` | {r['completed']:.2f} | "
                         f"{r['overrun_receipts']:,} / {r['handoffs']:,} | {100*r['overrun_rate']:.2f} | "
                         f"{r['direct_violations']:,} | {locks:,} |")
    lines += ['', '## Same-state selection and scaling', '',
              '| Z | Exact trips | Greedy trips | Exact − Greedy [95% CI] | Nodes | Caps | Certified suboptimal slots | Certified grant gap |',
              '|---:|---:|---:|---:|---:|---:|---:|---:|']
    for r in result['scaling']:
        delta = interval(dict(delta=r['paired_exact_minus_greedy'], ci=r['paired_ci']))
        lines.append(f"| {r['Z']} | {r['exact_completed']:.2f} | {r['greedy_completed']:.2f} | {delta} | "
                     f"{r['branch_nodes']:,} | {r['cap_hits']:,} | {r['same_state_suboptimal_slots']:,} | {r['same_state_grant_gap']:,} |")
    lines += ['', 'Isolated admission timings in ms. Each row uses 10,800 decisions per pass. Maxima describe the sampled host runs.', '',
              '| Z | Arm | P50 pass 1 / 2 | P95 pass 1 / 2 | P99 pass 1 / 2 | Max pass 1 / 2 |',
              '|---:|---|---:|---:|---:|---:|']
    first, second = (p['isolated_latency'] for p in result['timing']['runs'])
    for x, y in zip(first, second):
        times = ' | '.join(f'{x[k]:.5f} / {y[k]:.5f}' for k in ('p50_ms', 'p95_ms', 'p99_ms', 'max_ms'))
        lines.append(f"| {x['Z']} | `{x['arm']}` | {times} |")
    p99 = max(r['p99_ms'] for r in first+second if r['Z'] in (12, 15) and r['arm'] == ARMS[5])
    lines += ['', f'Largest Greedy P99 at Z=12,15 across both passes is {p99:.5f} ms. '
              'The uncapped Exact selector has an exponential worst case.', '', '## Reproducibility', '',
              f"Each clean pass ran {len(result['episodes']):,} episodes and {result['native_cases']} native checks. "
              f"Both passes matched bit-exactly. Combined runner wall time was {result['timing']['total_wall_s']:.2f} s. "
              f"Untimed canonical SHA-256 `{result['canonical_sha256']}`.", '',
              'Reproduce with `python -B experiments/system_evolution_v9/l3_pristine_adaptive/run_p04_v9.py`. '
              'The evidence is F1/F2 discrete theory and simulation under the stated clearance, refuge and interlock model.', '']
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--smoke', action='store_true', help='Exercise the native code on DEV seed 2001 only')
    args = parser.parse_args()
    start = perf_counter()
    lock_protocol()
    workers = min(16, os.cpu_count() or 1)
    if args.smoke:
        run_once(workers, {}, True)
        return
    source = provenance()
    first, first_time = run_once(workers, source, False)
    second, second_time = run_once(workers, source, False)
    first_bytes, second_bytes = encode(first), encode(second)
    hashes = [sha256(data).hexdigest() for data in (first_bytes, second_bytes)]
    if first_bytes != second_bytes or hashes[0] != hashes[1]:
        raise ValueError(f'Untimed parity failure: {hashes}')
    durations = dict(workers=workers, runs=[first_time, second_time], total_wall_s=perf_counter()-start)
    result = dict(**second, timing=durations, canonical_sha256=hashes[0],
                  verification=dict(digests=hashes, parity=True, identical_bytes=True, time_budget_s=45,
                                    within_time_budget=durations['total_wall_s'] <= 45))
    (ROOT/'result.json').write_bytes(encode(result)+b'\n')
    (ROOT/'report.md').write_text(render_report(result), encoding='utf-8', newline='\n')
    print(json.dumps(dict(digests=hashes, seconds=durations['total_wall_s'], episodes=len(second['episodes']))), flush=True)
    if not result['verification']['within_time_budget']:
        raise RuntimeError('The two clean builds and runs exceeded 45 seconds')


if __name__ == '__main__':
    main()
