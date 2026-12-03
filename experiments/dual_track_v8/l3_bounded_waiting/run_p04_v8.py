"""Rebuild, run twice, verify canonical parity, save the complete P04 result."""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
for key in ('TEMP', 'TMP', 'TMPDIR'):
    os.environ[key] = str(ROOT)
for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'BLIS_NUM_THREADS'):
    os.environ[key] = '1'
sys.dont_write_bytecode = True

import ctypes as ct
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from hashlib import sha256
import json
from subprocess import run
from time import perf_counter
import numpy as np

SEEDS = tuple(range(5001, 5031))
ARMS = ('Escrow_Unbounded', 'GlobalDrain_Guard', 'Banker_SafeState_Only', 'LEBA',
        'DETA_Exact', 'DETA_Greedy', 'TE_FCFS_Reservation', 'Banker_Aging_Hybrid', 'RAS_ZoneBuffer_Guard')
BOUNDED = (1, 3, 4, 5, 7, 8)
KEYS = ('completed minority_completed admitted minority_admitted offered minority_offered censored minority_censored '
        'observed_max_minority_wait initial_minority_offered initial_minority_censored sum_release_to_exit '
        'max_release_to_exit active_at_horizon lock_ticks bound_violations full_wait_checks minimum_bound_slack '
        'followup_ticks followup_lock_ticks branch_nodes cap_hits same_state_score_gap same_state_grant_gap '
        'same_state_suboptimal_slots capped_score_gap_vs_greedy capped_grant_gap_vs_greedy target_ticks early_target_grants '
        'temporal_overlap_grants bookings booking_lead_sum planned_holds global_freeze_ticks masked_head_slots '
        'oracle_calls oracle_timeouts buffer_denials idle_reserved_unit_ticks evacuation_transfers '
        'audit_replay_ticks refuge_units feasible_start missing_continuation_ticks').split()


def encode(x):
    return json.dumps(x, sort_keys=True, separators=(',', ':'), allow_nan=False, ensure_ascii=False).encode('utf-8')


def native(folder):
    windows = os.name == 'nt'
    dll = 'kernel.dll' if windows else 'kernel.so'
    env={**os.environ, 'TEMP': '.', 'TMP': '.', 'TMPDIR': '.'}
    run(['g++', '-std=c++17', '-O3', '-pipe', *([] if windows else ['-fPIC']), '-c',
         '../live_v8.cpp', '-o', 'live.o'], cwd=folder, check=True,env=env)
    run(['g++','-shared',*(['-static','-static-libgcc','-static-libstdc++'] if windows else []),
         'live.o','-o',dll],cwd=folder,check=True,env=env)
    lib = ct.CDLL(str(folder / dll))
    lib.live_v8.argtypes = [ct.c_int]*6 + [ct.c_void_p, ct.c_void_p, ct.POINTER(ct.c_uint64)]
    lib.live_v8.restype = None
    assert lib.live_stat_count() == len(KEYS)
    return lib


def episode(lib, task, timing=False):
    s, z, h, a = task
    age = 12 if a in BOUNDED else -1
    m = np.zeros(len(KEYS), np.int64)
    ms = np.empty(360) if timing else None
    work = ct.c_uint64()
    lib.live_v8(200, z, h, s, a, age, m.ctypes.data, ms.ctypes.data if timing else None, ct.byref(work))
    out = dict(seed=s, Z=z, H=h, arm=ARMS[a], A=None if age<0 else age, workload_fnv64=f'{work.value:016x}',
               **dict(zip(KEYS, map(int,m))))
    return (out, ms) if timing else out


def percent(r, initial=False):
    prefix = 'initial_' if initial else ''
    den = r[prefix+'minority_offered']
    return Fraction(100*r[prefix+'minority_censored'], den) if den else Fraction(0)


def signed_rank(deltas):
    ranked = sorted((abs(d),d>0) for d in deltas if d)
    ranks = []
    i = 0
    while i < len(ranked):
        j = i+1
        while j<len(ranked) and ranked[j][0]==ranked[i][0]:
            j+=1
        ranks.extend((i+1+j,flag) for _,flag in ranked[i:j])
        i=j
    center = sum(v for v,_ in ranks)
    pos = sum(v for v,flag in ranks if flag)
    counts = [1]+[0]*center
    seen = 0
    for r,_ in ranks:
        for i in range(seen,-1,-1): counts[i+r]+=counts[i]
        seen+=r
    den=2**len(ranks)
    assert sum(counts)==den
    tail=sum(n for i,n in enumerate(counts) if abs(2*i-center)>=abs(2*pos-center))
    return dict(p=tail/den, exact_tail_count=tail, exact_sign_assignments=den, nonzero_pairs=len(ranks),
                doubled_positive_sum=pos, doubled_rank_total=center)


def mean(items):
    return float(np.mean(list(items)))


def analysis(ix):
    draws=np.random.default_rng(17004).integers(0,len(SEEDS),size=(10_000,len(SEEDS)))
    def bootstrap(values):
        a=np.array(values,dtype=float)
        return np.quantile(a[draws].mean(axis=1),[.025,.975]).tolist()
    tests=[]
    for cmp in (1,6,7,8):
        t=dict(comparator=ARMS[cmp],endpoints={})
        for name,fn in [('completed',lambda r:r['completed']),('minority_censor_pp',percent)]:
            d=[Fraction(sum(fn(ix[s,z,2,4])-fn(ix[s,z,2,cmp]) for z in (3,6,9)),3) for s in SEEDS]
            t['endpoints'][name]=dict(delta=mean(d),ci=bootstrap(d),**signed_rank(d),seed_deltas=list(map(float,d)))
        t['joint_p']=max(v['p'] for v in t['endpoints'].values());tests.append(t)
    m=0
    for j,t in enumerate(sorted(tests,key=lambda t:t['joint_p'])):
        m=max(m,min(1.,(4-j)*t['joint_p']));t['holm_p']=m
        t['joint_support']=m<=.05 and t['endpoints']['completed']['delta']>0 and t['endpoints']['minority_censor_pp']['delta']<0
    main=[]
    for z in (3,6,9,'pooled'):
        pts=[]
        for a,arm in enumerate(ARMS):
            zs=(3,6,9) if z=='pooled' else (z,)
            rs=[ix[s,q,2,a] for s in SEEDS for q in zs]
            p=dict(Z=z,arm=arm,minority_censor_pp=mean(percent(r) for r in rs),
                   initial_censor_pp=mean(percent(r,True) for r in rs),
                   mean_release_to_exit=mean(Fraction(r['sum_release_to_exit'],r['completed']) for r in rs),
                   no_minority_release_episodes=sum(not r['minority_offered'] for r in rs))
            p.update({k:mean(r[k] for r in rs) for k in ('completed','admitted','offered','minority_completed','minority_offered','observed_max_minority_wait')})
            p['mechanism_totals']={k:sum(r[k] for r in rs) for k in ('target_ticks','early_target_grants','temporal_overlap_grants',
                'bookings','booking_lead_sum','planned_holds','global_freeze_ticks','masked_head_slots','buffer_denials','idle_reserved_unit_ticks','evacuation_transfers','oracle_calls','oracle_timeouts','cap_hits')}
            pts.append(p)
        for p in pts:
            p['frontier']=not any(q['completed']>=p['completed'] and q['minority_censor_pp']<=p['minority_censor_pp']
                and (q['completed']>p['completed'] or q['minority_censor_pp']<p['minority_censor_pp']) for q in pts)
        main+=pts
    scaling=[]
    for z in (3,6,9,12,15):
        es=[ix[s,z,2,4] for s in SEEDS]; gs=[ix[s,z,2,5] for s in SEEDS]
        d=[e['completed']-g['completed'] for e,g in zip(es,gs)]
        scaling.append(dict(Z=z,exact_completed=mean(e['completed'] for e in es),greedy_completed=mean(g['completed'] for g in gs),
            paired_exact_minus_greedy=mean(d),paired_ci=bootstrap(d),**{k:sum(r[k] for r in es) for k in
              ('branch_nodes','cap_hits','same_state_score_gap','same_state_grant_gap','same_state_suboptimal_slots','capped_score_gap_vs_greedy','capped_grant_gap_vs_greedy')}))
    def audit(rs):
        bounded=[r for r in rs if r['A'] is not None]
        sums={k:sum(r[k] for r in rs) for k in ('lock_ticks','followup_lock_ticks','missing_continuation_ticks','full_wait_checks','bound_violations','feasible_start','audit_replay_ticks')}
        return dict(episodes=len(rs),**sums,bounded_followed_censored=sum(r['censored'] for r in bounded),
           minimum_bound_slack=min((r['minimum_bound_slack'] for r in bounded),default=None))
    multi=[dict(arm=ARMS[a],completed=mean(ix[s,9,3,a]['completed'] for s in SEEDS),
                **audit([ix[s,9,3,a] for s in SEEDS])) for a in range(len(ARMS))]
    return dict(main_arms=main,primary_joint_tests=tests,scaling=scaling,multihop=multi,
                multihop_audit=audit([r for r in ix.values() if r['H']==3]),all_audit=audit(list(ix.values())))


def run_once(workers, provenance, verification=False):
    tic=perf_counter()
    with TemporaryDirectory(prefix='v8_native_',dir=ROOT) as name:
        lib=native(Path(name))
        try:
            checks=lib.live_v8_checks();assert checks==243
            if verification:
                # Nonconfirmatory, unlabeled v8 engineering check, no result reporting.
                for a in range(len(ARMS)):
                    for h in (2,3):
                        r=episode(lib,(2001,6,h,a));print(a,h,r['completed'],r['lock_ticks'],r['bound_violations'],r['oracle_timeouts'],flush=True)
                return None
            work=[(s,z,2,a) for z in (3,6,9,12,15) for a in (range(9) if z<=9 else (4,5)) for s in SEEDS]
            work.extend((s,9,3,a) for a in range(9) for s in SEEDS)
            with ThreadPoolExecutor(max_workers=workers) as pool:
                rows=list(pool.map(lambda task:episode(lib,task),work))
            ix=dict(zip(work,rows));assert len(ix)==len(rows)
            hashes={}
            for r in rows:
                k=(r['seed'],r['Z'],r['H']);assert hashes.setdefault(k,r['workload_fnv64'])==r['workload_fnv64']
            print('Bulk audit completed:',len(rows),'episodes',flush=True)
            times=[]
            for z in (3,6,9,12,15):
                for a in (4,5):
                    samples=[]
                    for s in SEEDS:
                        task=(s,z,2,a);rr,ms=episode(lib,task,True);assert ix[task]==rr;samples.append(ms)
                    v=np.concatenate(samples)
                    times.append(dict(Z=z,arm=ARMS[a],n=len(v),p50_ms=float(np.quantile(v,.5)),
                                      p95_ms=float(np.quantile(v,.95)),p99_ms=float(np.quantile(v,.99)),max_ms=float(v.max())))
        finally:
            if os.name=='nt':
                unload=ct.windll.kernel32.FreeLibrary;unload.argtypes=[ct.c_void_p];assert unload(lib._handle)
    canonical=dict(schema=8,seeds=SEEDS,native_cases=checks,episodes=rows,**provenance,**analysis(ix))
    return canonical,dict(wall_s=perf_counter()-tic,isolated_latency=times)


def main():
    if sys.argv[1:]==['--smoke']:
        run_once(1,{},True);return
    assert not sys.argv[1:]
    tic=perf_counter()
    workers=min(16,os.cpu_count() or 1)
    v7=ROOT.parents[2]/'results/confirmatory_v7/CONFIRMATORY_V7_SUMMARY_MANIFEST.json'
    raw=v7.read_bytes();legacy=json.loads(raw)
    v7l3=legacy['verified_modules']['l3_liveness_capacity']
    gate=[dict(comparator=name,**row) for name,row in v7l3['separate_spillback_holm_m3_5init'].items()]
    def _src_path(k):
        p=ROOT/k
        if p.exists(): return p
        return ROOT.parents[2]/'results'/'dual_track_v8'/k
    provenance=dict(source_sha256={k:sha256(_src_path(k).read_bytes()).hexdigest() for k in
        ('live_v8.cpp','run_p04_v8.py','protocol.md','THEORY_BOUNDED_WAITING_V8.md')},legacy_gate=dict(manifest_sha256=sha256(raw).hexdigest(),contrasts=gate),
        design=dict(N=200,A=12,T=360,Bootstrap=10000,main_Z=[3,6,9],scaling_Z=[3,6,9,12,15],multihop_Z=9,frames={'2':14,'3':19},
                    branch_cap=100000,oracle_budget=2048,arms=ARMS))
    records=[];digests=[]
    for _ in range(2):
        c,t=run_once(workers,provenance);digests.append(sha256(encode(c)).hexdigest());records.append(t)
    assert digests[0]==digests[1]
    timing=dict(workers=workers,runs=records,total_wall_s=perf_counter()-tic)
    (ROOT/'result.json').write_bytes(encode(dict(**c,timing=timing,canonical_sha256=digests[0],verification=dict(digests=digests,parity=True)))+b'\n')
    print(json.dumps(dict(digests=digests,seconds=timing['total_wall_s'],episodes=len(c['episodes']))),flush=True)


if __name__=='__main__':
    main()
