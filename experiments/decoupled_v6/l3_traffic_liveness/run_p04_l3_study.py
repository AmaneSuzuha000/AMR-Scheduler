"""Run Package C2 end to end. Windows: python -B out\u005c\u005cplan_v6_papers\u005c\u005cp04_l3_traffic_regulation\u005c\u005crun_p04_l3_study.py"""
import os
for key in ('OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS','BLIS_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[key]='1'
import ctypes as ct
from pathlib import Path
from tempfile import TemporaryDirectory
from subprocess import run
from time import perf_counter
import hashlib
import json
import numpy as np
from scipy.stats import rankdata
from fleet import Factory, NAMES, BACKENDS

ROOT=Path(__file__).resolve().parent
SOURCES=('gates.cpp','rh_sipp.cpp','live.cpp')
DEV=tuple(range(2001,2011)); OOD=tuple(range(3001,3011))
GATES=('Fixed_Phase','Myopic_MaxPressure + Guard','SpillbackAware_OR + Guard','OnlineGGO_CMAES + Guard','Oracle_Preview_H7','SMDP_TrafficRegulator')
GK=('completed','east','west','switches','rejected_injections','full_ticks','upstream_spillback_ticks','source_queue_area','closed_exit_intents','injected','source_end','mid_end','smdp_epochs','two_sided_spillback_ticks','spillback_one_or_more_exits_closed','stalled_injection_ticks','smdp_duration','smdp_discounted_block_reward_sum','offered','online_cma_updates')
LIVES=('PDG_Tarjan_DeadlockGuard','Banker_SafeState','Zone_HardSoft_AntiStarvation','Capacity_Greedy_NoLiveness','MaxLive_NoFairness','MaxLive_T36','MaxLive_T12','MaxLive_T0')
LK=('completed','major_completed','minor_completed','admitted','wait_sum','minor_wait_sum','max_admitted_wait','max_admitted_minor_wait','scc_or_banker_rollbacks','drain_ticks','locked_ticks','right_censored','minor_right_censored','max_censored_wait','offered','minor_offered','maxlive_branch_checks','maxlive_feasible_leaves','minor_admitted','population','cap0','cap1','cap2','first_structural_lock','max_locked_robots','physical_footprint_area','charged_footprint_area','max_censored_minor_wait','max_pending','max_observed_minor_head_age','certificate_checks','active_at_horizon','slots','offline_refuge_footprint_capacity')

def build(folder):
    I=ct.c_int; F=ct.c_double
    integer=np.ctypeslib.ndpointer(np.int32,flags='C_CONTIGUOUS'); real=np.ctypeslib.ndpointer(np.float64,flags='C_CONTIGUOUS')
    dll=folder/'study.dll'
    for f in SOURCES:
        run(['g++','-std=c++17','-O3','-pipe','-c',f'../{f}','-o',f'{f}.o'],check=True,cwd=folder)
    run(['g++','-shared','-static','-static-libgcc','-static-libstdc++',*[f'{f}.o' for f in SOURCES],'-o',dll.name],check=True,cwd=folder)
    assert dll.is_file()
    lib=ct.CDLL(str(dll));lib.gate_run.argtypes=[integer,I,I,I,real,I,F,real];lib.gate_run.restype=None
    lib.rh_plan.argtypes=[I,I,I,integer,integer,integer,integer,integer,integer,integer,integer];lib.rh_plan.restype=F
    lib.live_run.argtypes=[I,I,I,I,real,real,integer];lib.live_run.restype=None
    return lib

def wave(seed,B):
    rng=np.random.default_rng(seed); T=144
    e=np.zeros((T,4),np.int32); phase=(np.arange(T)+rng.integers(41))%48
    ood=seed>=3001
    intensity=np.stack((np.where(phase<27,1.23 if ood else 1.04,.21),np.where(phase>=25,.80 if ood else .66,.19)),axis=1)
    e[:,:2]=np.minimum(3,rng.poisson(intensity));shift=int(rng.integers(-3,4))
    e[:,2]=~(np.isin((phase+shift)%48,np.arange(4,13+(3 if ood else 0))) | (rng.random(T)<.08))
    e[:,3]=~(np.isin((phase+shift)%48,np.arange(29,34+(3 if ood else 0))) | (rng.random(T)<.08))
    if ood:
        e[63:70,2]=0;e[101:106,3]=0
    return e

def gate(lib,e,B,a,w=None,eps=0,seed=0):
    if w is None:w=np.zeros(20)
    m=np.zeros(21);lib.gate_run(e,len(e),B,a,w,seed,eps,m)
    return {k:float(v) if i==17 else int(v) for i,(k,v) in enumerate(zip(GK,m))}

def cma(lib,dev):
    n=4;lam=8;mu=4
    weight=np.log(mu+.5)-np.log(np.arange(1,mu+1));weight/=weight.sum();mue=1/(weight@weight)
    cc=(4+mue/n)/(n+4+2*mue/n);cs=(mue+2)/(n+mue+5)
    c1=2/((n+1.3)**2+mue); cmu=min(1-c1,2*(mue-2+1/mue)/((n+2)**2+mue))
    damps=1+2*max(0,np.sqrt((mue-1)/(n+1))-1)+cs;chi=np.sqrt(n)*(1-1/(4*n)+1/(21*n*n))
    C=np.eye(n);mean=np.zeros(n);pc=np.zeros(n);ps=np.zeros(n);scale=1.0
    rng=np.random.default_rng(91441); best=-np.inf; best_w=None; trace=[]
    for iteration in range(12):
        eig,V=np.linalg.eigh(C); sq=(V*np.sqrt(eig))@V.T; inv=(V/np.sqrt(eig))@V.T
        ys=rng.normal(size=(lam,n))@sq; pop=mean+scale*ys; fit=[]
        for w in pop:
            out=[gate(lib,e,b,3,w) for (_,b),e in dev.items()]
            fit.append(np.mean([r['completed']-.015*r['source_queue_area']/len(next(iter(dev.values()))) for r in out]))
        ix=np.argsort(-np.array(fit),kind='stable');j=ix[0]
        if fit[j]>best:best=fit[j];best_w=pop[j].copy()
        trace.append(float(best)); Y=ys[ix[:mu]]; y=weight@Y;mean+=scale*y
        ps=(1-cs)*ps+np.sqrt(cs*(2-cs)*mue)*inv@y
        norm=np.linalg.norm(ps);hs=norm/np.sqrt(1-(1-cs)**(2*(iteration+1)))/chi<1.4+2/(n+1)
        pc=(1-cc)*pc+hs*np.sqrt(cc*(2-cc)*mue)*y
        C=(1-c1-cmu+c1*(not hs)*cc*(2-cc))*C+c1*np.outer(pc,pc)+cmu*Y.T@(weight[:,None]*Y)
        scale*=np.exp(cs/damps*(norm/chi-1))
    return best_w,trace

def part1(lib):
    pre=perf_counter()
    data={(s,b):wave(s,b) for s in DEV+OOD for b in (2,4,8)}
    # Search-free, untrained controls and exact H7 finite-lookahead reference are run before parameter fitting.
    rows=[dict(seed=s,B=b,arm=GATES[a],**gate(lib,e,b,a)) for (s,b),e in data.items() for a in (0,1,2,4)]
    dev={k:e for k,e in data.items() if k[0] in DEV}
    ggo,trace=cma(lib,dev)
    # Final audit against frozen DEV-fitted GGO still precedes any SMDP training; no OOD metric controls updates.
    rows += [dict(seed=s,B=b,arm=GATES[3],**gate(lib,e,b,3,ggo)) for (s,b),e in data.items()]
    audit_seconds=perf_counter()-pre
    rng=np.random.default_rng(1504); w=np.zeros(20); logs=[]
    for epoch in range(56):
        eps=max(.055,.40*(1-epoch/57)); r=[]; keys=list(dev)
        for i in rng.permutation(len(keys)):
            s,b=keys[i];r.append(gate(lib,dev[s,b],b,5,w,eps,int(rng.integers(2**31-1))))
        logs.append([sum(x['completed'] for x in r),sum(x['smdp_epochs'] for x in r)])
    assert np.isfinite(w).all() and np.linalg.norm(w)>0
    rows += [dict(seed=s,B=b,arm=GATES[5],**gate(lib,e,b,5,w)) for (s,b),e in data.items()]
    meta={'smdp_weights':w.tolist(),'ggo_weights':ggo.tolist(),'ggo_dev_objective_best_by_iteration':trace,
          'smdp_train_completions_and_macros':logs,'pretraining_audit_seconds':audit_seconds,
          'event_hash':hashlib.sha256(b''.join(e.tobytes() for e in data.values())).hexdigest()}
    return rows,meta

def part2(lib):
    rng=np.random.default_rng(425614);w=np.zeros(15); logs=[];opt={}
    dev=[Factory(s,layout,n) for s in DEV for layout in (0,2) for n in (40,80)]
    for ep in range(6):
        summary=[]
        for j in rng.permutation(len(dev)):
            f=dev[j]
            for b in rng.permutation(2):
                x=f.episode(lib,int(b),0,28,w,rng,opt);summary.append((x['completed'],x['mean_reward']))
        logs.append(np.mean(summary,axis=0).tolist())
    assert np.isfinite(w).all() and np.linalg.norm(w)>.001
    frozen=w.copy(); frozen.flags.writeable=False
    rows=[]; hashes=[]
    for s in OOD:
        for layout in (1,3):
            for n in (40,80,120):
                f=Factory(s,layout,n); hashes.append(hashlib.sha256(f.x0.tobytes()+f.goals.tobytes()+f.due.tobytes()).hexdigest())
                for b,backend in enumerate(BACKENDS):
                    for a,arm in enumerate(NAMES):
                        x=f.episode(lib,b,a,48,frozen)
                        assert x['candidate_calls']==x['unique_candidates']==5*x['windows']
                        rows.append(dict(seed=s,map=('warehouse' if layout==1 else 'corridor'),N=n,backend=backend,arm=arm,**x))
    meta={'weights':frozen.tolist(),'dev_by_epoch_mean_throughput_and_shaped_reward':logs,'workload_hash':hashlib.sha256(''.join(hashes).encode()).hexdigest()}
    return rows,meta

def part3(lib):
    rows=[]
    for n in (50,100,200):
        for s in OOD:
            for j,arm in enumerate(LIVES):
                threshold=(-1,-1,-1,-1,-1,36,12,0)[j]
                m=np.zeros(34);ms=np.zeros(360);events=np.zeros((360*3+n,3),np.int32)
                lib.live_run(n,s,min(j,4),threshold,m,ms,events)
                r={k:int(v) for (k,v) in zip(LK,m)}
                evt=events[:r['offered']]; ev=np.sign(evt[:,0])*(np.abs(evt[:,0])-1)
                assert np.count_nonzero(evt[:,0])==r['offered']
                assert np.sum(evt[:,0]<0)==r['right_censored']
                for d,name in ((0,'major'),(1,'minor')):
                    v=evt[:,1]==d; admitted=v&(evt[:,0]>0); censored=v&(evt[:,0]<0)
                    r[name+'_wait_events']=ev[admitted].tolist()
                    r[name+'_wait_censored']=(-ev[censored]).tolist()
                    r[name+'_older_at_release_events']=evt[admitted,2].tolist()
                    r[name+'_older_at_release_censored']=evt[censored,2].tolist()
                r['admission_bound_slots']=(n-1)*18+threshold+17 if threshold>=0 else None
                r['bound_violations']=int((np.abs(ev)>18*evt[:,2]+threshold+17).sum()) if threshold>=0 else None
                if j>=5:assert r['bound_violations']==0 and r['scc_or_banker_rollbacks']==0
                rows.append(dict(seed=s,N=n,arm=arm,decision_ms=ms.tolist(),**r))
    return rows

def wilcoxon_exact(x):
    x=np.round(x,10); x=x[x!=0];n=len(x)
    if not n:return 1.
    r=rankdata(np.abs(x));s=float(np.sum(r[x>0]));null=(np.arange(2**n)[:,None]>>np.arange(n)&1)@r
    return float(np.mean(np.abs(null-r.sum()/2)>=abs(s-r.sum()/2)-1e-12))

def stats(rows,arms,reference,metric,filters=None):
    filters=filters or {}
    indices=np.random.default_rng(16004).integers(0,10,size=(20000,10));result=[]
    def agg(arm,seed):
        x=[r[metric] for r in rows if r['arm']==arm and r['seed']==seed and all(r[k]==v for k,v in filters.items())];assert x
        return np.mean(x)
    for other in arms:
        x=np.array([agg(reference,s)-agg(other,s) for s in OOD])
        result.append(dict(reference=reference,other=other,metric=metric,filters=filters,delta=float(x.mean()),
                           seed_deltas=x.tolist(),ci=np.quantile(x[indices].mean(axis=1),[.025,.975]).tolist(),p=wilcoxon_exact(x)))
    return result

def holm(tests):
    cur=0
    for j,i in enumerate(sorted(range(len(tests)),key=lambda i:tests[i]['p'])):
        cur=max(cur,min(1,(len(tests)-j)*tests[i]['p']));tests[i]['holm']=cur
    return tests

def main():
    t=perf_counter()
    with TemporaryDirectory(prefix='p04_native_',dir=ROOT) as name:
        lib=build(Path(name))
        print('Native backend built',flush=True)
        checks={'SIPP_vs_time_expanded_dp':lib.rh_check()}
        print('Safe-interval audit complete',flush=True)
        checks['admission_exhaustive_and_examples']=lib.live_check()
        p1,m1=part1(lib);print('I done',round(perf_counter()-t,2),flush=True)
        p2,m2=part2(lib);print('II done',round(perf_counter()-t,2),flush=True)
        p3=part3(lib);print('III done',round(perf_counter()-t,2),flush=True)
        handle=lib._handle; del lib
        ct.windll.kernel32.FreeLibrary.argtypes=[ct.c_void_p];ct.windll.kernel32.FreeLibrary(handle)
    s1=[]
    for ref in (GATES[4],GATES[5]):
        s1+=stats(p1,GATES[:4],ref,'completed')
    s1+=stats(p1,[GATES[1]],GATES[2],'upstream_spillback_ticks')
    s2=stats(p2,NAMES[1:],NAMES[0],'completed')
    s2_by_backend=[r for b in BACKENDS for r in stats(p2,NAMES[1:],NAMES[0],'completed',{'backend':b})]
    s3=stats(p3,LIVES[:5],LIVES[6],'completed')+stats(p3,[LIVES[5],LIVES[6]],LIVES[7],'completed')
    s3+=stats(p3,[LIVES[i] for i in (0,1,2,4,5,6)],LIVES[7],'max_censored_minor_wait')
    payload={'schema':1,'DEV':DEV,'OOD':OOD,'checks':checks,'reproducible_source_hashes':{f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in (*SOURCES,'fleet.py',Path(__file__).name)},
             'I':{'metadata':m1,'episodes':p1,'paired_primary':holm(s1)},
             'II':{'metadata':m2,'episodes':p2,'paired_primary':holm(s2),'paired_backend_secondary':holm(s2_by_backend)},
             'III':{'episodes':p3,'paired':holm(s3)},'wall_s':round(perf_counter()-t,3)}
    (ROOT/'result.json').write_text(json.dumps(payload,ensure_ascii=False,separators=(',',':'),allow_nan=False)+'\n',encoding='utf-8')
    print(f'P04 complete in {perf_counter()-t:.2f}s; episodes '+','.join(str(len(x)) for x in (p1,p2,p3)),flush=True)

if __name__=='__main__':main()
