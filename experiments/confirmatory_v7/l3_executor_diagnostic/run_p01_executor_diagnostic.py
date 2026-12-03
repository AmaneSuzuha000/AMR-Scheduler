"""Frozen 20-seed end-to-end executor diagnostic. Run from Windows cmd with python -B."""
import argparse
import hashlib
import itertools
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import time
from fractions import Fraction

import numpy as np

HERE = Path(__file__).resolve().parent
ARM = ('Orig_SIPP', 'EA_CPSIPP_NoCone', 'PIE_D_MCP')
G = ('Coarse_Endpoint_Lock', 'Continuous_Swept_Window')
L = ('Moderate_Flow', 'Gridlock_Saturated')
J = ('Low_Jitter', 'High_Jitter')
SEEDS = tuple(range(5001, 5021))
CELLS = tuple(itertools.product(range(2), repeat=3))
KEYS = ('seed g l j arm exogenous_hash pause_hash completed ontime moves east_cut west_cut '
        'stall_robot_ticks max_completion_gap_ticks dependency_holds shield_holds jitter_holds '
        'incident_pair_intervals coflow_pair_intervals audit_warnings min_center_box_sq_1024 '
        'pie_dummy_decoded pie_carried pie_reused pie_improved search_expansions').split()
CONFIGS = [(s, *c, a) for s in SEEDS for c in CELLS for a in range(3)]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def exact_rank(d):
    """Exact conditional two-sided tail counts; no floating-point ties."""
    ordered = sorted((abs(int(v)), v > 0) for v in d if v != 0)
    m = len(ordered)
    ranks = []
    pos = 0
    while pos < m:
        end = pos + 1
        while end < m and ordered[end][0] == ordered[pos][0]:
            end += 1
        ranks.extend([pos + end + 1] * (end - pos))
        pos = end
    plus = sum(r for r, (_, positive) in zip(ranks, ordered) if positive)
    full = sum(ranks)
    counts = [1] + [0] * full
    upto = 0
    for r in ranks:
        for k in range(upto, -1, -1):
            counts[k + r] += counts[k]
        upto += r
    tail = sum(c for k, c in enumerate(counts) if abs(2*k-full) >= abs(2*plus-full))
    return tail, 1 << m, m, plus


def stats(v, units, bootstrap):
    v = np.asarray(v, dtype=np.int64)
    assert v.shape == (20,)
    d = v * (100 / units)
    low, high = np.quantile(d[bootstrap].mean(axis=1), [.025, .975])
    tail, assignments, nz, rplus = exact_rank(v)
    return dict(mean_pp=float(d.mean()), ci_95_pp=[float(low), float(high)], exact_p=tail/assignments,
                exact_p_count=tail, exact_p_denominator=assignments, signed_rank_Wplus=rplus/2,
                nonzero=nz, seed_differences_pp=d.tolist(), seed_integer_contrasts=v.tolist(), units=units)


def holm(scores):
    prev = Fraction(0)
    keys = sorted(scores, key=lambda k: Fraction(scores[k]['exact_p_count'], scores[k]['exact_p_denominator']))
    for i, k in enumerate(keys):
        a = scores[k]
        prev = max(prev, min(Fraction(1), Fraction(a['exact_p_count'], a['exact_p_denominator'])*(len(keys)-i)))
        a.update(holm_p=float(prev), holm_p_ratio=[prev.numerator, prev.denominator])


def analysis(rows):
    draws = np.random.default_rng(17001).integers(len(SEEDS), size=(10000, len(SEEDS)))
    # For exact ranks all contrasts are whole integers in 1/576 of completion fraction (or multiples for averages).
    by = {tuple(r[k] for k in KEYS[:5]): r for r in rows}
    assert len(by) == len(CONFIGS) == len(rows)
    x = np.empty((20, 2, 2, 2, 3), dtype=np.int64)
    cells = []
    for g, l, j in CELLS:
        n = (18, 144)[l]
        base = (' / '.join((G[g], L[l], J[j])))
        armstats = {}
        for si, s in enumerate(SEEDS):
            r = [by[(s,g,l,j,a)] for a in range(3)]
            for key in ('exogenous_hash', 'pause_hash'):
                assert len({v[key] for v in r + [by[(s,1-g,l,j,0)]]}) == 1
            assert r[0]['exogenous_hash'] == by[(s,g,l,1-j,0)]['exogenous_hash']
            for a in range(3):
                assert 0 <= r[a]['ontime'] <= r[a]['completed'] <= 4*n
                assert r[a]['completed'] <= r[a]['east_cut'] + r[a]['west_cut']
                assert r[a]['audit_warnings'] == 0
                assert g or r[a]['coflow_pair_intervals'] == 0
                assert r[a]['east_cut'] <= 60 and r[a]['west_cut'] <= 60
                x[si,g,l,j,a] = r[a]['completed']*(576//(4*n))
        for a, name in enumerate(ARM):
            r = [by[(s,g,l,j,a)] for s in SEEDS]
            avg = lambda k: sum(q[k] for q in r)/len(r)
            sums = lambda k: sum(q[k] for q in r)
            pct = float(x[:,g,l,j,a].mean()*100/576)
            armstats[name] = dict(completion_pct=pct, ontime_pct=avg('ontime')*100/(4*n),
                zero_completion_episodes=sum(q['completed']==0 for q in r),
                intended_moderate_band_met=bool(40<=pct<=80 and all(q['completed']>0 for q in r)) if not l else None,
                mean_crossings=avg('east_cut')+avg('west_cut'), mean_east_cut=avg('east_cut'), mean_west_cut=avg('west_cut'),
                mean_longest_completion_gap_s=avg('max_completion_gap_ticks')/4,
                worst_completion_gap_s=max(q['max_completion_gap_ticks'] for q in r)/4,
                mean_stall_s_per_robot=avg('stall_robot_ticks')/(4*n),
                certified_min_box_surface_clearance_m=min(q['min_center_box_sq_1024'] for q in r)**.5/32-.44,
                **{k:sums(k) for k in ('incident_pair_intervals','coflow_pair_intervals','audit_warnings',
                    'dependency_holds','shield_holds','jitter_holds','pie_dummy_decoded','pie_carried','pie_reused','pie_improved')})
        secondary = {f'{ARM[a]} - {ARM[b]}':stats(x[:,g,l,j,a]-x[:,g,l,j,b],576,draws)
                     for a,b in ((1,0),(2,0),(1,2))}
        cells.append(dict(cell=base, indices=[g,l,j], offered_tasks_per_episode=4*n, arms=armstats,
                          exploratory_pairwise=secondary))
    D = x[...,1]-x[...,0]
    A = D[:,1]-D[:,0]
    primary = {
        'G':stats(A.sum(axis=(1,2)),4*576,draws),
        'GxL':stats(A[:,1,:].sum(axis=1)-A[:,0,:].sum(axis=1),2*576,draws),
        'GxJ':stats(A[:,:,1].sum(axis=1)-A[:,:,0].sum(axis=1),2*576,draws),
        'GxLxJ':stats(A[:,1,1]-A[:,1,0]-A[:,0,1]+A[:,0,0],576,draws)}
    holm(primary)
    marginal = {f'D | {G[g]}':stats(D[:,g].sum(axis=(1,2)),4*576,draws) for g in range(2)}
    marginal.update({f'D | {L[l]}':stats(D[:,:,l,:].sum(axis=(1,2)),4*576,draws) for l in range(2)})
    marginal.update({f'D | {G[g]}, {L[l]}':stats(D[:,g,l].sum(axis=1),2*576,draws) for g,l in itertools.product(range(2),repeat=2)})
    return dict(primary=primary, exploratory_marginal=marginal, cells=cells,
                audited_episodes=len(rows), collision_or_unresolved_pairs=sum(r['audit_warnings'] for r in rows),
                algebraic_initial_feasibility=dict(audited_world_starts=80, audited_episode_starts=len(rows),
                                                  adjustments=0, lower_surface_clearance_m=.56),
                moderate_reference_gate=all(c['arms'][ARM[0]]['intended_moderate_band_met'] for c in cells if c['indices'][1]==0))


def native(fixture, threads):
    # All g++ intermediates and binaries, including compiler temp files, stay in this directory.
    with tempfile.TemporaryDirectory(prefix='_build_', dir=HERE) as name:
        env = os.environ | {k: '.' for k in ('TEMP','TMP','TMPDIR')}
        source = Path(name)/'executor_kernel.cpp'
        source.write_bytes((HERE/source.name).read_bytes())
        exe = Path(name)/('p01.exe' if os.name == 'nt' else 'p01')
        subprocess.run(['g++','-std=c++17','-O3','-pipe','-c',source.name,'-o','p01.o'],
                       cwd=name, env=env, check=True, timeout=15)
        subprocess.run(['g++','p01.o','-o',exe.name], cwd=name, env=env, check=True, timeout=10)
        p = subprocess.run([str(exe),str(threads)], cwd=name, env=env, check=True, timeout=24,
                           input='' if fixture else ''.join(' '.join(map(str,q))+'\n' for q in CONFIGS),
                           capture_output=True, text=True)
        return p.stdout


def main():
    start = time.perf_counter()
    ap = argparse.ArgumentParser()
    ap.add_argument('--fixture-only', action='store_true', help='Native guards only; draw no workloads')
    ap.add_argument('--check-previous', action='store_true', help='Require parity with the previous independent result')
    args = ap.parse_args()
    threads = min(16, max(8, os.cpu_count() or 8))
    assert exact_rank([1,-1]) == (4,4,2,1.5*2)
    assert exact_rank([0,5,5]) == (2,4,2,6)
    try:
        out = native(args.fixture_only,threads)
    except subprocess.CalledProcessError as exc:
        if exc.stderr:
            print(exc.stderr, flush=True)
        raise
    if args.fixture_only:
        assert not out
        print('Deterministic pre-seed native fixtures passed.')
        return
    rows = []
    for line in out.splitlines():
        vals = [int(x) for x in line.split()]
        assert len(vals) == len(KEYS)
        rows.append(dict(zip(KEYS, vals)))
    assert [tuple(q[k] for k in KEYS[:5]) for q in rows] == CONFIGS
    src = ('protocol.md','executor_kernel.cpp',Path(__file__).name)
    payload = dict(source_sha256={k:digest((HERE/k).read_bytes()) for k in src}, seeds=SEEDS,
                   granularity=G, load=L, uncertainty=J, sigma_seconds=[.2,2.5], arms=ARM,
                   episode_rows=rows, **analysis(rows))
    sha = digest(json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(',',':'), allow_nan=False).encode())
    resultpath = HERE/'result.json'
    prev = json.loads(resultpath.read_text(encoding='utf-8')) if args.check_previous else None
    previous_seconds = []
    if prev is not None:
        assert prev['deterministic_sha256'] == sha, (prev['deterministic_sha256'], sha)
        previous_seconds = prev['verification']['synchronous_seconds_through_analysis'][-1:]
    dt = time.perf_counter()-start
    assert dt < 29.5, dt
    data = dict(deterministic_sha256=sha, verification=dict(platform=platform.system(), python=platform.python_version(), numpy=np.__version__,
                native_threads=threads, parity_verified=bool(prev), synchronous_seconds_through_analysis=previous_seconds+[dt]), **payload)
    resultpath.write_text(json.dumps(data, indent=2, ensure_ascii=True, allow_nan=False)+'\n', encoding='utf-8')
    total = time.perf_counter()-start
    assert total <= 30, total
    print(f'{len(rows)} episodes; {total:.3f} s; SHA-256 {sha}; parity={bool(prev)}', flush=True)


if __name__ == '__main__':
    main()
