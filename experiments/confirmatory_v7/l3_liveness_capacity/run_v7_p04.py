"""Synchronous P04 v7 study. Run with python -B; see frozen protocol.md."""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
# Keep any compiler or Python scratch files inside the approved tree.
for env in ('TEMP', 'TMP', 'TMPDIR'):
    os.environ[env] = str(ROOT)
for env in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'BLIS_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[env] = '1'
sys.dont_write_bytecode = True

import ctypes as ct
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from hashlib import sha256
import json
from subprocess import run
from time import perf_counter
from xml.sax.saxutils import escape
import numpy as np
from scipy.stats import rankdata

DEV = tuple(range(2001, 2021))
OOD = tuple(range(5001, 5031))
NS, ZS, BS = (50, 100, 200), (3, 6, 9), (2, 4, 8)
ARMS = ('Escrow_Unbounded', 'GlobalDrain_Guard', 'Banker_SafeState_Only',
        'LocalZone_Escalation_Guard', 'StateDependent_LiveMaxFlow')
GATES = ('Fixed_Phase', 'Myopic_MaxPressure', 'SpillbackAware_OR', 'OnlineGGO_CMAES', 'Oracle_Preview_H7', 'SMDP_Spillback')
LIVE_KEYS = ('completed minor_completed admitted offered minor_offered censored minor_censored max_minor_wait max_wait '
             'structural_lock_ticks bound_violations complete_wait_checks followup_ticks followup_lock_ticks physical_area '
             'charged_area masked_head_slots forced_admissions target_ticks early_target_grants temporal_grants_overlapping_blocked '
             'initial_minor_offered initial_minor_censored initial_minor_max_wait offroad_capacity zone_capacity_sum '
             'minimum_full_bound_slack active_at_horizon minor_admitted global_freeze_ticks visible_wait_checks feasible_start').split()
GATE_KEYS = ('completed east west switches rejected_injections full_ticks upstream_spillback_ticks source_queue_area '
             'closed_exit_intents injected source_end mid_end smdp_epochs two_sided_spillback_ticks '
             'spillback_one_or_more_exits_closed stalled_injection_ticks smdp_duration smdp_discounted_block_reward_sum '
             'offered online_cma_updates unused').split()
# Infinite Global and Local are exact aliases of Escrow_Unbounded. Keep all labelled points in the frontier table.
LIVE_GRID = tuple((a, k) for a in range(5) for k in ((-1,) if a in (0, 2) else (6, 12, 24, 48, -1)))
SOURCES = ('gates.cpp', 'live_v7.cpp', 'run_v7_p04.py', 'protocol.md', 'THEORY_LOCAL_LIVENESS_CAPACITY.md')


def _resolve_source(name):
    p = ROOT / name
    if p.exists():
        return p
    alt = ROOT.parents[2] / 'results' / 'confirmatory_v7' / name
    return alt if alt.exists() else p


def build(folder):
    dll = folder / ('kernel.dll' if os.name == 'nt' else 'libkernel.so')
    # Relative temp and input paths avoid MinGW ANSI conversion of the workspace name.
    env={**os.environ,'TEMP':'.','TMP':'.','TMPDIR':'.'}
    pic = [] if os.name == 'nt' else ['-fPIC']
    for src in ('gates','live_v7'):
        run(['g++','-std=c++17','-O3','-pipe',*pic,'-c',f'../{src}.cpp','-o',f'{src}.o'], check=True,cwd=folder,env=env)
    lflags = ['-shared','-static','-static-libgcc','-static-libstdc++'] if os.name == 'nt' else ['-shared']
    run(['g++',*lflags,'gates.o','live_v7.o','-o',dll.name],
        check=True,cwd=folder,env=env)
    lib = ct.CDLL(str(dll))
    real, ints, int64 = (np.ctypeslib.ndpointer(x, flags='C_CONTIGUOUS') for x in (np.float64, np.int32, np.int64))
    I = ct.c_int
    lib.gate_run.argtypes = [ints, I, I, I, real, I, ct.c_double, real]
    lib.gate_run.restype = None
    lib.live_v7.argtypes = [I]*6+[int64, ct.c_void_p, ct.POINTER(ct.c_uint64)]
    lib.live_v7.restype = None
    lib.live_v7_checks.argtypes = []
    lib.live_v7_checks.restype = I
    return lib


def live(lib, seed, z, n, a, age, latency=False):
    m = np.zeros(len(LIVE_KEYS), dtype=np.int64)
    ms = np.empty(360) if latency else None
    work = ct.c_uint64()
    lib.live_v7(n,z,seed,int(seed in OOD),a,age,m,None if ms is None else ms.ctypes.data,ct.byref(work))
    out = dict(seed=seed,Z=z,N=n,arm=ARMS[a],A=None if age<0 else age,
               workload_fnv64=f'{work.value:016x}',**{k:int(v) for k,v in zip(LIVE_KEYS,m)})
    return (out, ms) if latency else out


def wave(seed):
    # v1.8 event generator; only the partition label is adapted to this protocol.
    rng=np.random.default_rng(seed); T=144
    e=np.zeros((T,4),np.int32); phase=(np.arange(T)+rng.integers(41))%48
    ood=seed in OOD
    intensity=np.stack((np.where(phase<27,1.23 if ood else 1.04,.21),np.where(phase>=25,.80 if ood else .66,.19)),axis=1)
    e[:,:2]=np.minimum(3,rng.poisson(intensity));shift=int(rng.integers(-3,4))
    e[:,2]=~(np.isin((phase+shift)%48,np.arange(4,13+(3 if ood else 0))) | (rng.random(T)<.08))
    e[:,3]=~(np.isin((phase+shift)%48,np.arange(29,34+(3 if ood else 0))) | (rng.random(T)<.08))
    if ood:
        e[63:70,2]=0;e[101:106,3]=0
    return e


def gate(lib,e,b,a,w=None,eps=0,seed=0):
    w = np.zeros(20) if w is None else w
    m = np.zeros(21)
    lib.gate_run(e,len(e),b,a,w,seed,eps,m)
    return m


def cma(lib,dev,pool):
    n=4;lam=8;mu=4
    weight=np.log(mu+.5)-np.log(np.arange(1,mu+1));weight/=weight.sum();mue=1/(weight@weight)
    cc=(4+mue/n)/(n+4+2*mue/n);cs=(mue+2)/(n+mue+5)
    c1=2/((n+1.3)**2+mue); cmu=min(1-c1,2*(mue-2+1/mue)/((n+2)**2+mue))
    damps=1+2*max(0,np.sqrt((mue-1)/(n+1))-1)+cs;chi=np.sqrt(n)*(1-1/(4*n)+1/(21*n*n))
    C=np.eye(n);mean=np.zeros(n);pc=np.zeros(n);ps=np.zeros(n);scale=1.0
    rng=np.random.default_rng(91441); best=-np.inf; best_w=None; trace=[]

    def evaluate(w):
        out=[gate(lib,e,b,3,w) for (_,b),e in dev.items()]
        return np.mean([r[0]-.015*r[7]/144 for r in out])

    for iteration in range(12):
        eig,V=np.linalg.eigh(C); sq=(V*np.sqrt(eig))@V.T; inv=(V/np.sqrt(eig))@V.T
        ys=rng.normal(size=(lam,n))@sq; pop=mean+scale*ys
        fit=list(pool.map(evaluate,pop))
        ix=np.argsort(-np.array(fit),kind='stable');j=ix[0]
        if fit[j]>best:best=fit[j];best_w=pop[j].copy()
        trace.append(float(best)); Y=ys[ix[:mu]]; y=weight@Y;mean+=scale*y
        ps=(1-cs)*ps+np.sqrt(cs*(2-cs)*mue)*inv@y
        norm=np.linalg.norm(ps);hs=norm/np.sqrt(1-(1-cs)**(2*(iteration+1)))/chi<1.4+2/(n+1)
        pc=(1-cc)*pc+hs*np.sqrt(cc*(2-cc)*mue)*y
        C=(1-c1-cmu+c1*(not hs)*cc*(2-cc))*C+c1*np.outer(pc,pc)+cmu*Y.T@(weight[:,None]*Y)
        scale*=np.exp(cs/damps*(norm/chi-1))
    return best_w,trace


def smdp_fit(lib,dev,fit_seed):
    rng=np.random.default_rng([1504,fit_seed]); w=rng.normal(0,.01,20); initial=w.copy(); trace=[]
    keys=tuple(dev)
    for epoch in range(56):
        eps=max(.055,.40*(1-epoch/57)); c=h=0
        for ix in rng.permutation(len(keys)):
            key=keys[ix]; r=gate(lib,dev[key],key[1],5,w,eps,int(rng.integers(2**31-1)))
            c+=int(r[0]);h+=int(r[12])
        trace.append([c,h])
    assert np.isfinite(w).all() and np.linalg.norm(w-initial)>0
    return {'fit_seed':fit_seed,'initial':initial.tolist(),'weights':w.tolist(),'DEV_trace_completions_macros':trace}


def gate_panel(lib,pool):
    dev_by_seed={s:wave(s) for s in DEV}
    dev={(s,b):e for s,e in dev_by_seed.items() for b in BS}
    ggo,trace=cma(lib,dev,pool)
    fits=list(pool.map(lambda i:smdp_fit(lib,dev,i),range(5)))
    assert len({tuple(f['weights']) for f in fits})==5
    weights={i:np.array(f['weights']) for i,f in enumerate(fits)}
    panel={s:wave(s) for s in OOD}   # first OOD gate draw, after training
    work=[(s,b,a,f) for s in OOD for b in BS for a in (1,2,3,5) for f in (range(5) if a==5 else (-1,))]

    def episode(task):
        s,b,a,f=task
        w=weights[f].copy() if a==5 else ggo if a==3 else None
        m=gate(lib,panel[s],b,a,w)
        if a==5:assert np.array_equal(w,weights[f])
        return dict(seed=s,B=b,arm=GATES[a],fit_seed=None if f<0 else f,
                    **{k:float(v) if i==17 else int(v) for i,(k,v) in enumerate(zip(GATE_KEYS[:-1],m))})

    rows=list(pool.map(episode,work))
    meta=dict(fits=fits,CMA_DEV_best_trace=trace,CMA_initial_weights=ggo.tolist(),
              DEV_event_sha256=sha256(b''.join(e.tobytes() for e in dev_by_seed.values())).hexdigest(),
              OOD_event_sha256=sha256(b''.join(e.tobytes() for e in panel.values())).hexdigest())
    return rows,meta


def exact_wilcoxon(deltas):
    # Rational magnitudes distinguish true ties from floating-point near-ties.
    nonzero=[d for d in deltas if d]; n=len(nonzero)
    magnitudes=sorted(set(map(abs,nonzero))); codes={v:i for i,v in enumerate(magnitudes)}
    a=rankdata([codes[abs(d)] for d in nonzero]); ranks=np.rint(2*a).astype(int).tolist()
    center=sum(ranks); obs=sum(r for r,d in zip(ranks,nonzero) if d>0)
    hist=[0]*(center+1);hist[0]=1; end=0
    for r in ranks:
        for i in range(end,-1,-1):hist[i+r]+=hist[i]
        end+=r
    assert sum(hist)==2**n
    tail=sum(count for i,count in enumerate(hist) if abs(2*i-center)>=abs(2*obs-center))
    return Fraction(tail,2**n), {'exact_tail_count':tail,'exact_sign_assignments':2**n,'nonzero_pairs':n,
        'doubled_positive_rank_sum':obs,'doubled_total_rank_sum':center}


def contrast(a,b,indices,metric):
    deltas=[x-y for x,y in zip(a,b)]; p, audit=exact_wilcoxon(deltas)
    d=np.asarray(deltas,dtype=float)
    return dict(metric=metric,delta=float(d.mean()),ci=np.quantile(d[indices].mean(axis=1),[.025,.975]).tolist(),
                exact_p=float(p),seed_deltas=d.tolist(),**audit)


def holm(tests):
    cur=0
    for j,v in enumerate(sorted(tests,key=lambda x:x['exact_p'])):
        cur=max(cur,min(1,(len(tests)-j)*v['exact_p']));v['holm_p']=cur
        v['supported']=cur<=.05 and all(x['delta']*v['favorable_sign']>0 for x in v['endpoints'])
    return tests


def mean(x):
    return float(np.mean(list(x)))


def share(r,key=''):
    d=r[key+'minor_offered'];return Fraction(100*r[key+'minor_censored'],d) if d else Fraction(0)


def analysis(lrows,grows):
    indices=np.random.default_rng(17004).integers(0,30,size=(10_000,30))
    ix={(r['seed'],r['Z'],r['N'],r['arm'],r['A']):r for r in lrows}
    gix={(r['seed'],r['B'],r['arm'],r['fit_seed']):r for r in grows}
    def lv(a,metric):
        get=(lambda r:share(r)) if metric=='minor_censor_pp' else (lambda r:Fraction(r[metric]))
        return [sum(get(ix[s,z,200,ARMS[a],12]) for z in ZS)/3 for s in OOD]
    H=[]
    for i,a,sign,metrics in [(1,4,1,['completed']),(2,4,-1,['minor_censor_pp','max_minor_wait']),
                              (3,3,1,['completed']),(4,3,-1,['minor_censor_pp'])]:
        ends=[contrast(lv(a,k),lv(1,k),indices,k) for k in metrics]
        H.append(dict(id=f'H{i}',arm=ARMS[a],versus=ARMS[1],endpoints=ends,
                      favorable_sign=sign,exact_p=max(e['exact_p'] for e in ends)))
    local_max=contrast(lv(3,'max_minor_wait'),lv(1,'max_minor_wait'),indices,'max_minor_wait')
    G=[]
    v1=[Fraction(sum(gix[s,b,GATES[5],f]['completed'] for b in BS for f in range(5)),15) for s in OOD]
    for a in (1,2,3):
        v0=[Fraction(sum(gix[s,b,GATES[a],None]['completed'] for b in BS),3) for s in OOD]
        end=contrast(v1,v0,indices,'completed')
        G.append(dict(id=f'G{a}',arm=GATES[5],versus=GATES[a],endpoints=[end],favorable_sign=1,exact_p=end['exact_p']))
    frontier=[]
    for n in NS:
        for z in ZS:
            pts=[]
            for a,k in LIVE_GRID:
                rs=[ix[s,z,n,ARMS[a],None if k<0 else k] for s in OOD]
                pts.append(dict(N=n,Z=z,arm=ARMS[a],A=None if k<0 else k,
                    completed=mean(r['completed'] for r in rs),minor_censor_pp=mean(share(r) for r in rs),
                    max_minor_wait=mean(r['max_minor_wait'] for r in rs),initial_minor_censor_pp=mean(share(r,'initial_') for r in rs),
                    minor_completed=mean(r['minor_completed'] for r in rs),
                    worst_case_bound=(k+18*(n-1)+17 if a==1 else k+14*(n-1)+26) if k>=0 else None))
            for x in pts:
                for name,keys in [('frontier_2d',('minor_censor_pp',)),('frontier_3d',('minor_censor_pp','max_minor_wait'))]:
                    x[name]=not any(y['completed']>=x['completed'] and all(y[k]<=x[k] for k in keys)
                        and (y['completed']>x['completed'] or any(y[k]<x[k] for k in keys)) for y in pts)
            frontier.extend(pts)
    tax=[]
    for z in (3,6,9,'pooled'):
        subset=[p for p in frontier if p['N']==200 and (z=='pooled' or z==p['Z'])]
        def find(a,k,key):return mean(p[key] for p in subset if (p['arm'],p['A'])==(ARMS[a],k))
        u,g,l,t=[find(a,12 if a else None,'completed') for a in (0,1,3,4)]
        tax.append(dict(Z=z,unbounded=u,global_drain=g,local=l,temporal=t,drain_tax_pct=100*(g-u)/u,
            local_recovery_pct=100*(l-g)/(u-g) if u>g else None,temporal_recovery_pct=100*(t-g)/(u-g) if u>g else None))
    gate_table=[]
    for b in BS:
        for a in (1,2,3,5):
            rows=[r for r in grows if r['arm']==GATES[a] and r['B']==b]
            gate_table.append(dict(B=b,arm=GATES[a],**{k:mean(r[k] for r in rows) for k in
                              ('completed','west','upstream_spillback_ticks','switches','source_queue_area')}))
    fit_table=[dict(fit_seed=f,**{GATES[a]:mean(gix[s,b,GATES[5],f]['completed']-gix[s,b,GATES[a],None]['completed']
                  for s in OOD for b in BS) for a in (1,2,3)}) for f in range(5)]
    return dict(live_primary=holm(H),gate_primary=holm(G),local_max_wait_descriptive=local_max,
                capacity_recovery=tax,frontier=frontier,gate_table=gate_table,gate_fit_sensitivity=fit_table)


def svg(pts):
    colors=('#333333','#b23638','#89832e','#087e66','#1455b0')
    tags=['<svg xmlns="http://www.w3.org/2000/svg" width="980" height="730" viewBox="0 0 980 730">',
          '<rect width="980" height="730" fill="white"/>',
          '<g font-family="sans-serif" font-size="12" fill="#222">',
          '<text x="20" y="23" font-size="17">OOD liveness–capacity: lower minority censoring and higher throughput are better</text>']
    for i,(arm,col) in enumerate(zip(ARMS,colors)):
        legend=('Escrow','Global drain','Banker','Local','Temporal')[i]
        tags.append(f'<text x="{25+i*140}" y="48" fill="{col}">● {legend}</text>')
    for j,n in enumerate(NS):
        for i,z in enumerate(ZS):
            rows=[p for p in pts if (p['N'],p['Z'])==(n,z)]
            lo=min(p['completed'] for p in rows)*.93; hi=max(p['completed'] for p in rows)*1.05
            x,y=52+321*i,70+209*j
            xy=lambda p:(x+246*p['minor_censor_pp']/100,y+153*(hi-p['completed'])/(hi-lo))
            tags.extend([f'<text x="{x+4}" y="{y+10}">N={n}, Z={z}</text>',
                f'<path d="M{x},{y}v153h246" fill="none" stroke="#999"/>',
                f'<text x="{x-38}" y="{y+6}">{hi:.0f}</text>',f'<text x="{x-38}" y="{y+153}">{lo:.0f}</text>',
                f'<text x="{x}" y="{y+171}">0%</text>',f'<text x="{x+215}" y="{y+171}">100%</text>'])
            front=sorted(set(xy(p) for p in rows if p['frontier_2d']))
            chain=' '.join(f'{a:.2f},{b:.2f}' for a,b in front)
            tags.append(f'<polyline points="{chain}" fill="none" stroke="#000" stroke-dasharray="3 3"/>')
            for p in rows:
                u,v=xy(p); col=colors[ARMS.index(p['arm'])]; age=p['A'] if p['A'] is not None else '∞ / N/A'
                title=escape(f"{p['arm']}, A={age}: {p['completed']:.2f} trips, {p['minor_censor_pp']:.2f}% censored, max {p['max_minor_wait']:.2f} slots")
                tags.append(f'<circle cx="{u:.2f}" cy="{v:.2f}" r="{4 if p["frontier_2d"] else 2.5}" fill="{col}" fill-opacity=".76"><title>{title}</title></circle>')
    tags.append('<text x="35" y="714">Horizontal: minority censor share (%); vertical: completed trips (panel-specific scale). Black dashed: 2D sample frontier.</text></g></svg>')
    return '\n'.join(tags)+'\n'


def main():
    tic=perf_counter();workers=min(16,os.cpu_count() or 8)
    assert not set(DEV)&set(OOD) and len(OOD)==30
    sources={f:sha256(_resolve_source(f).read_bytes()).hexdigest() for f in SOURCES}
    with TemporaryDirectory(dir=ROOT,prefix='p04_native_') as name:
        lib=build(Path(name))
        checks=lib.live_v7_checks();assert checks==722
        print('Native checks passed; protocol SHA-256:',sources['protocol.md'],flush=True)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            dev=list(pool.map(lambda x:live(lib,*x),[(s,z,200,a,12) for s in DEV for z in ZS for a in (1,3,4)]))
            grows,gmeta=gate_panel(lib,pool)
            print('Gate training and frozen OOD evaluation done',round(perf_counter()-tic,2),flush=True)
            work=[(s,z,n,a,k) for s in OOD for z in ZS for n in NS for a,k in LIVE_GRID
                  if not (k<0 and a in (1,3))]
            rows=list(pool.map(lambda x:live(lib,*x),work))
        rr={(r['seed'],r['Z'],r['N'],r['arm'],r['A']):r for r in rows}
        assert len(rr)==len(rows)
        for s in OOD:
            for z in ZS:
                for n in NS:
                    r=rr[s,z,n,ARMS[0],None]
                    for a in (1,3):rows.append({**r,'arm':ARMS[a]})
                    assert len({rr[s,z,n,ARMS[a],None if k<0 else k]['workload_fnv64'] for a,k in LIVE_GRID if not (k<0 and a in (1,3))})==1
        rows.sort(key=lambda r:(r['seed'],r['Z'],r['N'],r['arm'],r['A'] or 999))
        latency=[]
        for a,k in LIVE_GRID:
            if k<0 and a in (1,3):continue
            samples=[]
            for s in OOD:
                r,ms=live(lib,s,9,200,a,k,True)
                assert r==rr[s,9,200,ARMS[a],None if k<0 else k]
                samples.append(ms)
            ms=np.concatenate(samples)
            latency.append(dict(arm=ARMS[a],A=None if k<0 else k,decisions=len(ms),
                                p50_ms=float(np.quantile(ms,.50)),p95_ms=float(np.quantile(ms,.95)),p99_ms=float(np.quantile(ms,.99))))
        handle=lib._handle;del lib
        if os.name == 'nt':
            ct.windll.kernel32.FreeLibrary.argtypes=[ct.c_void_p]
            ct.windll.kernel32.FreeLibrary.restype=ct.c_int
            assert ct.windll.kernel32.FreeLibrary(handle)
    meta=analysis(rows,grows)
    physical=list(rr.values()); bounded=[r for r in physical if r['A'] is not None]
    dev_bounded=list(dev)
    audit=dict(native_exact_and_scope_cases=checks,OOD_executed_live=len(physical),OOD_labelled_live=len(rows),DEV_live=len(dev),
        OOD_gate=len(grows),feasible_live_starts=sum(r['feasible_start'] for r in physical+dev),
        start_adjustments=0,physical_audit_mode='native assertions on every step; see theory',
        OOD_live_structural_lock_ticks=sum(r['structural_lock_ticks']+r['followup_lock_ticks'] for r in physical),
        DEV_live_structural_lock_ticks=sum(r['structural_lock_ticks']+r['followup_lock_ticks'] for r in dev),
        OOD_full_wait_checks=sum(r['complete_wait_checks'] for r in bounded),
        OOD_censored_waits_followed_up=sum(r['censored'] for r in bounded),
        DEV_full_wait_checks=sum(r['complete_wait_checks'] for r in dev_bounded),
        OOD_live_wait_bound_violations=sum(r['bound_violations'] for r in bounded),
        DEV_live_wait_bound_violations=sum(r['bound_violations'] for r in dev_bounded),
        OOD_minimum_bound_slack=min(r['minimum_full_bound_slack'] for r in bounded),
        OOD_no_minority_release_episodes=sum(r['minor_offered']==0 for r in physical),
        OOD_temporal_grants_overlapping_blocked=sum(r['temporal_grants_overlapping_blocked'] for r in physical),
        DEV_live_preflight=[dict(seed=r['seed'],Z=r['Z'],arm=r['arm'],digest=r['workload_fnv64'],pass_start=bool(r['feasible_start'])) for r in dev])
    canonical=dict(schema=7,DEV=DEV,OOD=OOD,source_sha256=sources,audit=audit,
                   **meta,gate_training=gmeta,live_episodes=rows,gate_episodes=grows)
    def encode(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False,ensure_ascii=False).encode('utf-8')
    digest=sha256(encode(canonical)).hexdigest()
    wall=perf_counter()-tic
    (ROOT/'result.json').write_bytes(encode(dict(**canonical,timing=dict(wall_s_before_export=wall,workers=workers,
        isolated_live_latency=latency),canonical_sha256=digest))+b'\n')
    (ROOT/'pareto.svg').write_text(svg(meta['frontier']),encoding='utf-8')
    print(json.dumps(dict(canonical_sha256=digest,live_rows=len(rows),gate_rows=len(grows),wall_s=round(perf_counter()-tic,3)),ensure_ascii=False),flush=True)


if __name__=='__main__':
    main()
