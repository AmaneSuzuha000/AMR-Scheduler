"""Run the P03 factorial benchmark synchronously. Outputs only next to this script."""
import os
for key in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[key]='1'
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path
from time import perf_counter, perf_counter_ns

import numpy as np
import scipy
from scipy.stats import rankdata

from exact_milp import one
from l4_core import BACKENDS, MATRICES, METHODS, REGIMES, Episode, fabric, generate, match, TICK
from policies import choose, evaluate, train, Learner
from transport_interface import Agent, DeterministicShortestPathBackend, quote

HERE=Path(__file__).resolve().parent
SEEDS=tuple(range(3001,3011))
DEV=tuple(range(2001,2011))
METRICS=('throughput','on_time_pp','tardiness_s','kitting_wait_s','heavy_misallocation_pp')
ORDERS=(1,1,-1,-1,-1)
AB=('OR_NoScarcity','OR_NoJoin','ModelBased_FixedWeight','ModelBased_NoFuture')
SWEEP=(10,50,100,300)


def dumps(x,indent=None):
    return json.dumps(x,ensure_ascii=False,indent=indent,allow_nan=False,
                      default=lambda o: o.item() if isinstance(o,np.generic) else o.tolist())


def frozen_payload(learners):
    return {name:model.hashes_ready() for name,model in learners.items()}


def load_models(payload):
    models={k:Learner([np.asarray(p) for p in v]) for k,v in payload.items()}
    for m in models.values():
        for p in m.parameters:
            p.flags.writeable=False
    return models


def factorial(job):
    seed,r,h,c,b,payload=job
    inst=generate(seed,r,h,c)
    models=load_models(payload)
    use=METHODS+AB if (h and c==0 and b==1) else METHODS
    outcomes=[]
    for m in use:
        ep=evaluate(inst,fabric(b,inst.n),seed,m,models)
        outcomes.append(dict(seed=seed,regime=REGIMES[r],fleet='Heterogeneous' if h else 'Homogeneous',
                             matrix=MATRICES[c],backend=BACKENDS[b],method=m,**ep.metrics(seed)))
    return outcomes


def scale(payload):
    models=load_models(payload)
    rows=[]
    for n in SWEEP:
        for seed in SEEDS:
            i=generate(seed,1,True,seed%3,n)
            rng=np.random.default_rng([seed,9333])
            t=31
            eligible=np.flatnonzero(i.tasks[:,0]<=t)
            k=min(len(eligible),round(1.5*n))
            # Stress snapshot: same observed workload and random locations across all policies.
            ep=Episode(i,fabric(2,n)); ep.scenario_seed=seed
            excluded=np.setdiff1d(eligible,rng.choice(eligible,k,replace=False))
            ep.started[excluded]=i.tasks[excluded,0]
            ep.c[excluded]=t
            # No writes to the episode by policies. One warmup per method, followed by 3 timing samples.
            for method in rng.permutation(METHODS):
                times=[]
                for rep in range(4):
                    ep.forecast_error.fill(0.)
                    before=perf_counter_ns()
                    if method.startswith('ModelBased_'):
                        ep.forecast_update(t)
                    z=ep.context(t)
                    a=choose(z,method,models)
                    if rep:
                        times.append((perf_counter_ns()-before)*1e-6)
                    assert np.all(selected_mask(z,a))
                rows.append(dict(n=n,seed=seed,method=str(method),pending=k,idle=n,decision_ms=times))
    return rows


def selected_mask(z,a):
    r=np.flatnonzero(a>=0)
    return z.feasible[r,a[r]]


@lru_cache(maxsize=None)
def bootstrap_indices(n):
    return np.random.default_rng([3001,997,n]).integers(0,n,(10000,n))


@lru_cache(maxsize=None)
def signs(n):
    return 1-2*((np.arange(2**n)[:,None]>>np.arange(n))&1)


def exact_wilcoxon(d):
    x=np.round(np.asarray(d),10)
    x=x[x!=0]
    if not len(x):
        return 1.,0
    r=rankdata(np.abs(x),method='average')
    observed=abs(np.dot(np.sign(x),r))
    return float(np.mean(np.abs(signs(len(x))@r)>=observed-1e-12)),len(x)


def contrast(metric,a,b,k,cell):
    seeds=sorted(set(a)&set(b))
    d=np.array([a[s]-b[s] for s in seeds])
    if not len(d):
        return dict(metric=metric,contrast=k,scope=cell,n=0,p=None,ci=None,delta=None,seed_deltas={})
    p,nz=exact_wilcoxon(d)
    return dict(metric=metric,contrast=k,scope=cell,n=len(d),n_nonzero=nz, p=p,
                ci=np.percentile(d[bootstrap_indices(len(d))].mean(axis=1),[2.5,97.5]).tolist(),
                delta=float(d.mean()),seed_deltas=dict(zip(map(str,seeds),d.tolist())))


def holm(test):
    ordered=sorted((x for x in test if x['p'] is not None),key=lambda x:x['p'])
    previous=0.
    for i,x in enumerate(ordered):
        previous=max(previous,min(1.,x['p']*(len(ordered)-i)))
        x['holm_p']=previous
    return test


def dependencies():
    return {p.name:sha256(p.read_bytes()).hexdigest() for p in sorted(HERE.glob('*.py'))}


def group_summary(rows,method):
    used=[r for r in rows if r['method']==method]
    fields=METRICS+('unfinished_kits','heavy_backlog_ticks','idle_heavy_during_backlog_ticks','defer_all_ticks','background_completed','mean_dense_cost','p95_latency_ms')
    out={k: (float(np.mean(v)) if (v:=[x[k] for x in used if x[k] is not None]) else None) for k in fields}
    out['n_episodes']=len(used)
    joint=[x['jensen'] for x in used if x['jensen']['n']]
    for k in ('n','synchronization_s','assembly_queue_s','join_s','max_branch_mean_s','jensen_gap_s','independent_jensen_s',
              'independent_sync_s','comonotone_jensen_s','comonotone_sync_s','mean_offdiag_corr','equalized_branch_means_jensen_s',
              'lower_extremum_gap_s','mean_only_spread_s','half_dispersion_jensen_s','half_dispersion_sync_s'):
        a=[x[k] for x in joint if x[k] is not None]
        out[k]=float(np.mean(a)) if a else None
    out['avg_branch_variances_s2']=np.mean([x['branch_variances_s2'] for x in joint],axis=0).tolist() if joint else None
    return out


def aggregate(rows):
    main=[x for x in rows if x['method'] in METHODS]
    lookup={(x['seed'],x['regime'],x['fleet'],x['matrix'],x['backend'],x['method']):x for x in rows}
    def paired_samples(cells,ma,mb,metric):
        a={}; b={}
        for seed in SEEDS:
            values=[(lookup[(seed,*cell,ma)][metric],lookup[(seed,*cell,mb)][metric]) for cell in cells]
            keep=[v for v in values if None not in v]
            if keep:
                a[seed],b[seed]=np.mean(keep,axis=0)
        return a,b
    cells=list(product(REGIMES,('Homogeneous','Heterogeneous'),MATRICES,BACKENDS))
    core=METHODS[:-1]
    pairlist=[(m,'EDF_Compat') for m in core if m!='EDF_Compat']
    pairlist += [(m,'Analytical_Scarcity_OR') for m in core[3:]]
    def infer(cellset,pairs,scope):
        return [contrast(k,*paired_samples(cellset,m,b,k),[m,b],scope) for m,b in pairs for k in METRICS]
    # One corrected primary family (70 tests). Regime panels exploratory with one family across regimes.
    stats={'primary':holm(infer(cells,pairlist,'Pooled')),
           'regime_exploratory':holm([x for r in REGIMES for x in infer([c for c in cells if c[0]==r],pairlist,r)]),
           'ablation_exploratory':holm(infer([c for c in cells if c[1:] == ('Heterogeneous',MATRICES[0],BACKENDS[1])],
                [('Analytical_Scarcity_OR',AB[0]),('Analytical_Scarcity_OR',AB[1]),(METHODS[8],AB[2]),(METHODS[8],AB[3])], 'Nested, hetero, stochastic'))}
    # Only means / ranks in fine cells. No selection-conditional testing against the apparent winner.
    def desc(rr):
        summary={m:group_summary(rr,m) for m in METHODS}
        wins={}
        for k,order in zip(METRICS,ORDERS):
            scores=[(summary[m][k],m) for m in core if summary[m][k] is not None]
            if scores:
                best=max(order*s for s,m in scores)
                wins[k]=[m for s,m in scores if abs(order*s-best)<1e-9]
            else:
                wins[k]=[]
        return {'means':summary,'best_online_means':wins}
    return stats,dict(pooled=desc(main), regimes={r:desc([x for x in main if x['regime']==r]) for r in REGIMES},
                      cells=[dict(cell=c,**desc([x for x in main if (x['regime'],x['fleet'],x['matrix'],x['backend'])==c])) for c in cells])


def conformance():
    class ScalarOnly:
        def __init__(self,T): self.wrapped=T
        def T(self,*args): return self.wrapped.T(*args)
    a=np.asarray([[0,3,9],[np.inf,0,4],[np.inf,np.inf,0.]])
    backend=DeterministicShortestPathBackend(a)
    assert backend.T(Agent(0,1),0,2,0)==(7.,7.,True)
    assert backend.T(Agent(0,1),2,0,0)==(float('inf'),float('inf'),False)
    assert match(np.array([[-9.,-2.]]),np.array([[False,True]])).tolist()==[1]
    assert match(np.array([[2.,3.]]),np.array([[False,True]])).tolist()==[-1]
    for k in range(3):
        bx=fabric(k,8)
        ag=np.array([Agent(1,1),Agent(2,1.2)],object)[:,None]
        by=quote(bx,ag,[3,2],7,52)
        scalar=quote(ScalarOnly(bx),ag,[3,2],7,52)
        assert all(np.allclose(x,y) for x,y in zip(by,scalar))
    inst=generate(2001,1,True,0)
    ep1=evaluate(inst,fabric(0,inst.n),2001,'EDF_Compat',{},False)
    ep2=evaluate(inst,ScalarOnly(fabric(0,inst.n)),2001,'EDF_Compat',{},False)
    assert np.array_equal(ep1.c,ep2.c) and np.array_equal(ep1.started,ep2.started)
    # Perturb only the unopened releases, including hidden kitting delays; online scores do not move.
    from dataclasses import replace
    for t in (0,1,2,3,6,25):
        rows=inst.tasks.copy()
        hidden=rows[:,0]>t
        twin=Episode(replace(inst,tasks=rows),fabric(0,inst.n))
        original=Episode(inst,fabric(0,inst.n))
        twin.scenario_seed=original.scenario_seed=2001
        rows[hidden,0]+=8; rows[hidden,1]=(rows[hidden,1]+1)%3
        rows[hidden,2:4]=(rows[hidden,2:4]+1)%8
        twin.forecast_update(t); original.forecast_update(t)
        z1,z2=original.context(t),twin.context(t)
        assert (z1 is None)==(z2 is None)
        if z1 is None:
            continue
        assert np.array_equal(z1.pending,z2.pending) and np.array_equal(z1.kit_value,z2.kit_value)
        for post in (False,True):
            assert all(np.array_equal(a,b) for a,b in zip(z1.features(post),z2.features(post)))
        for m in ('Nearest_Compat','EDF_Compat','Analytical_Scarcity_OR','ModelBased_Scenario_Rollout'):
            assert np.array_equal(choose(z1,m,{}),choose(z2,m,{}))
    from kitting import ForkJoinFourBranch, jensen_audit
    kit=ForkJoinFourBranch([0,0,0],[12,12,12],np.arange(12).reshape(3,4),1)
    ret,join,begin,end=kit.schedule(np.array([1,2,3,4, 1,3,4,4, 3,4,5,np.inf]))
    assert np.allclose(join,[4,4,np.inf]) and np.allclose(begin,[4,6,np.inf]) and np.allclose(end,[6,8,np.inf])
    kk=jensen_audit(ret,kit.release,begin,12,TICK,2001)
    assert (kk['n'],kk['wait_s'],kk['synchronization_s'],kk['assembly_queue_s'])==(2,40,30,10)
    # Independent brute force for 5 jobs / 2 heterogeneous robots: enumerate ordered
    # robot paths and start each chosen job as soon as possible for each fixed order.
    from itertools import permutations
    from exact_milp import loss, schedule
    from l4_core import Instance
    jobs=np.array([[0,0,1,0,6,0,0],[2,1,3,0,6,0,1],[0,2,5,0,6,0,2],
                   [2,2,7,0,6,0,3],[1,1,0,4,4,-1,-1]])
    mini=Instance(jobs,ForkJoinFourBranch([0],[8],[[0,1,2,3]],None),np.zeros((5,2,2)),
                  np.array([0,1]),np.array([1.24,1.02]),np.array([3,1]),
                  np.array([[1,1,1],[0,1,1]],bool),24)
    mt=fabric(0,2)
    _,milp_cert=schedule(mini,mt,0,mini.initial,np.zeros(2,int),np.full(5,np.inf),np.arange(5))
    brute=np.inf
    for order in permutations(range(5)):
        for split in range(6):
            c=np.zeros(5)
            feasible=True
            for robot,path in enumerate((order[:split],order[split:])):
                pos=mini.initial[robot]; now=0
                for j in path:
                    r,cls,o,d,*_=jobs[j]
                    if not mini.compatible[robot,cls]:
                        feasible=False
                        break
                    dur=int(np.ceil(((mt.distance[pos,o]+mt.distance[o,d])/mini.speed[robot]+4)/TICK))
                    c[j]=now=max(r,now)+dur; pos=d
            if feasible and max(c)<=mini.horizon:
                brute=min(brute,loss(mini,c))
    assert milp_cert['status']==0 and abs(milp_cert['optimum']-brute)<1e-7
    assert exact_wilcoxon([1,1,1,0])==(0.25,3) and exact_wilcoxon([0,0])==(1.,0)
    return {'scalar_transport_end_to_end_parity':True,'backend_broadcast_parity':True,'mask_and_dummy':True,
            'unopened_release_invariance':True, 'fork_join_fifo_and_wait_fixture':True,
            'brute_force_milp_fixture':{'certified_obj':milp_cert['optimum'],'enumerated_obj':brute},
            'known_exact_signedrank_examples':True}


def main(args):
    start=perf_counter()
    checks=conformance()
    learned,training=train()
    payload=frozen_payload(learned)
    freeze_id=sha256(dumps(payload).encode()).hexdigest()
    if '--debug' not in args:
        (HERE/'frozen_models.json').write_text(dumps(dict(dev=DEV,parameters=payload,sha256=freeze_id,code_sha256=dependencies()),2),encoding='utf-8')
    print(f'Frozen DEV checkpoint {freeze_id[:16]} ({perf_counter()-start:.2f} s)',flush=True)
    if '--debug' in args:
        print(one(6,3001,learned)['gap_pct'],flush=True)
        print([(r['method'],r['throughput']) for r in factorial((3001,1,True,0,1,payload))],flush=True)
        return
    small_jobs=list(product(range(6,11),SEEDS[:2]))
    jobs=[(*j,payload) for j in product(SEEDS,range(3),(False,True),range(3),range(3))]
    workers=min(8,os.cpu_count() or 1)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        episodes=[r for run in pool.map(factorial,jobs,chunksize=2) for r in run]
        small=list(pool.map(small_case,[(n,s,payload) for n,s in small_jobs]))
    print(f'OOD and certified small instances finished ({perf_counter()-start:.2f} s)',flush=True)
    sc=scale(payload)
    stats,summary=aggregate(episodes)
    assert len(episodes)==5520 and all(x['feasibility_violations']==0 for x in episodes)
    assert freeze_id==sha256(dumps(frozen_payload(learned)).encode()).hexdigest()
    small_summary={m:{'mean_gap_pct':np.mean([r['gap_pct'][m] for r in small]),
                      'max_gap_pct':max(r['gap_pct'][m] for r in small)} for m in small[0]['gap_pct']}
    scalep95={n:{m:np.percentile([t for r in sc if r['n']==n and r['method']==m for t in r['decision_ms']],95) for m in METHODS} for n in SWEEP}
    meta=dict(dev=DEV,ood=SEEDS,horizon_s=720,cutoff_s=720,tick_s=TICK,workers=workers,
              python=os.sys.version.split()[0],numpy=np.__version__,scipy=scipy.__version__,cores=os.cpu_count(),
              freeze_sha256=freeze_id,code_sha256=dependencies(),bootstrap_reps=10000,
              elapsed_through_analysis_s=perf_counter()-start)
    data=dict(meta=meta,checks=checks,training=training,episodes=episodes,summary=summary,stats=stats,
              small=small,small_summary=small_summary,scaling=sc,scaling_p95_ms=scalep95)
    identity=dict(frozen=freeze_id, ood=[{k:v for k,v in r.items() if k!='p95_latency_ms'} for r in episodes],
                  small=[(r['robots'],r['seed'],r['objective'],r['full_information']['optimum']) for r in small], stats=stats)
    meta['untimed_sha256']=sha256(dumps(identity).encode()).hexdigest()
    previous=HERE/'result.json'
    if previous.exists():
        prior=json.loads(previous.read_text(encoding='utf-8'))['meta']
        if prior['code_sha256']==meta['code_sha256']:
            assert prior['untimed_sha256']==meta['untimed_sha256'], 'Untimed data did not reproduce'
            meta['repeat_verified']=True
    previous.write_text(dumps(data),encoding='utf-8')
    print(f"Untimed outcome SHA-256 {meta['untimed_sha256']} (repeat verified={meta.get('repeat_verified',False)})",flush=True)
    from reporting import report
    (HERE/'report.md').write_text(report(data),encoding='utf-8')
    print(f'P03 EXIT 0: {len(episodes)} OOD records; {len(small)} certified deterministic MILPs; '
          f'{len(sc)} scaling rows; total {perf_counter()-start:.2f} s',flush=True)


def small_case(j):
    n,s,p=j
    return one(n,s,load_models(p))


if __name__=='__main__':
    import sys
    main(sys.argv[1:])
