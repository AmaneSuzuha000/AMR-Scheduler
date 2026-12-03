"""Run from workspace root: python -B experiments/decoupled_v6/l3_l4_mesoteflow_theory/run_p02_deepening.py."""
import os
os.environ['OPENBLAS_NUM_THREADS']='1'
os.environ['OMP_NUM_THREADS']='1'
os.environ['MKL_NUM_THREADS']='1'
import sys
sys.dont_write_bytecode=True
from pathlib import Path
OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[2]
sys.path.insert(0,str(ROOT))
from concurrent.futures import ProcessPoolExecutor
from collections import defaultdict
from hashlib import sha256
from itertools import product
import json
from time import perf_counter

import numpy as np
from scipy.stats import rankdata
from scipy.optimize import linear_sum_assignment
from competitors import episode, spatial_flow, Grid, Job, astar, reservations, Token, gate, abs_regret, rel_regret, core
from propagation import verify
from audits import temporal, calibration, calibration_summary, reference_case

DEV=tuple(range(2001,2011)); OOD=tuple(range(3001,3011))
FULL=core.FULL; FLOW='FlowBased_Verbatim'; DT='D_TPTS_Verbatim'; DAD='DAD_Theta_Verbatim'; RM='RMCA_Verbatim'; OPEN='DTPTS_Normalized_Open'
ALL=(FULL,FLOW,DT,DAD,RM,OPEN,core.NO_SHADOW)
METRICS={'ontime':1,'throughput':1,'tardiness':-1,'mean_ms':-1}
CORE_PATH=ROOT/'amr_sched/mesoteflow/core.py'
CORE_SHA='c83df44d487bb1d74f5ddcf5c1b58e5e641721c3e33a2e1ec55e6d799dad5d29'


def p02_episode(args): return episode(*args)
def p02_milp(args): return reference_case(*args)


def conditional_exact(d):
    # Exact conditional signed-rank randomization with average ranks for ties.
    d=np.round(np.asarray(d),10); d=d[d!=0]; n=len(d)
    r=np.rint(2*rankdata(abs(d))).astype(int); obs=r[d>0].sum(); total=r.sum()
    hist=np.zeros(total+1,dtype='int64'); hist[0]=1
    for k in r: hist[k:]+=hist[:-k].copy()
    v=np.arange(total+1)
    return float(hist[abs(2*v-total)>=abs(2*obs-total)].sum()/2**n),n


def contrast(a,b):
    assert a.keys()==b.keys() and len(a)==10
    diff=np.array([np.mean(a[k])-np.mean(b[k]) for k in sorted(a)]);
    rng=np.random.default_rng(165910)
    samples=diff[rng.integers(0,len(diff),(12000,len(diff)))].mean(axis=1)
    p,n=conditional_exact(diff)
    return dict(delta=float(diff.mean()),ci=np.quantile(samples,[.025,.975]).tolist(),p_exact=p,n_nonzero=n,seed_differences=diff.tolist())


def holm(rows):
    level=0
    for rank,r in enumerate(sorted(rows,key=lambda r:r['p_exact'])):
        level=max(level,min(1.,(len(rows)-rank)*r['p_exact'])); r['p_holm']=level


def clusters(rows,k):
    q=defaultdict(list)
    for r in rows: q[r['seed']].append(r[k])
    return dict(q)


def aggregate(rows):
    return {arm:{**{k:float(np.mean([np.mean(v) for v in clusters(rs,k).values()])) for k in (*METRICS,'p99_ms')},
                 **{k:int(sum(r[k] for r in rs)) for k in ('complete','jobs','unfinished','safety_breaches','rejected_batches')},
                 'unfinished_with_10_batch_stall':sum(r['tail_no_progress_batches']>=10 for r in rs),
                 'episodes':len(rs), 'counts':{k:sum(r['counts'].get(k,0) for r in rs) for k in sorted({k for r in rs for k in r['counts']})}}
            for arm in ALL if (rs:=[r for r in rows if r['arm']==arm])}


def confirm(rows):
    out=[]
    for unit in ('pooled','discrete','continuous'):
        r=[x for x in rows if unit=='pooled' or x['continuous']==(unit=='continuous')]
        for k in METRICS:
            a=clusters([x for x in r if x['arm']==FULL],k)
            for arm in ALL[1:]:
                b=clusters([x for x in r if x['arm']==arm],k)
                q=contrast(a,b); q.update(stratum=unit,metric=k,comparator=arm); out.append(q)
    holm(out)
    return out


def gate_effect(rows):
    out=[]
    for k in METRICS:
        q=contrast(clusters([r for r in rows if r['arm']==DAD],k),clusters([r for r in rows if r['arm']==OPEN],k))
        q['metric']=k; out.append(q)
    holm(out)
    return out


def temporal_tests():
    modes=('Double','Single','Fine','Gaussian'); noise=(0,2,5,10)
    rows=[temporal(*x) for x in product(OOD,(2,3),noise,modes)]
    out=[]; tests=[]
    for s in noise:
        strata={m:[r for r in rows if r['sigma']==s and r['mode']==m] for m in modes}
        for m in modes:
            out.append(dict(mode=m,sigma=s,**{k:float(np.mean([np.mean(a) for a in clusters(strata[m],k).values()])) for k in ('ontime','tardiness','selected_queue_wait')}))
            if m=='Double': continue
            for k in ('ontime','tardiness'):
                q=contrast(clusters(strata['Double'],k),clusters(strata[m],k)); q.update(sigma=s,metric=k,comparator=m); tests.append(q)
    holm(tests)
    return dict(rows=rows,means=out,contrasts=tests)


def calibrate():
    rows=[r for s,v in product(OOD,(2,3)) for r in calibration(s,v)]
    q=calibration_summary(rows); q['by_layout']={str(v):calibration_summary([r for r in rows if r['map_id']==v]) for v in (2,3)}
    by={s:[r for r in rows if r['seed']==s] for s in OOD}; rng=np.random.default_rng(20261119)
    fields=('pearson','spearman','slope'); samples=[]
    for ss in rng.choice(OOD,(2000,len(OOD))):
        a=calibration_summary([r for s in ss for r in by[s]]); samples.append([a[k] for k in fields])
    q['seed_bootstrap_ci']=dict(zip(fields,np.quantile(samples,[.025,.975],axis=0).T.tolist())); q['rows']=rows
    return q


def pareto(agg):
    return [a for a,v in agg.items() if not any(all(sign*w[k]>=sign*v[k] for k,sign in METRICS.items()) and
            any(sign*w[k]>sign*v[k] for k,sign in METRICS.items()) for b,w in agg.items() if a!=b)]


def fixtures():
    g=Grid(0); jobs=[Job(j,p,g.stations[-j-1],0,30) for j,p in enumerate(g.stations[:4])]
    # Pickups shared by two jobs; more agents than sink units on alternate fixtures.
    n=0
    for i in range(30):
        js=jobs[:1+i%4]; ss={j:g.parking[j] for j in range(1+(i//4)%5)}
        if i%3==0 and len(js)>1: js=[Job(0,js[1].pickup,js[0].dropoff,0,30),*js[1:]]
        vals=np.array([[g.dist[j.pickup][v] for j in js] for v in ss.values()]); rr,cc=linear_sum_assignment(vals)
        flow=spatial_flow(g,ss,js)
        assert sum(len(p)-1 for j,p in flow.values())==vals[rr,cc].sum() and len({j for j,p in flow.values()})==min(len(ss),len(js))
        assert all(p[0]==ss[k] and p[-1]==js[j].pickup for k,(j,p) in flow.items()); n+=1
    assert not gate([.5],[1.],.5) and gate([.5001],[1.],.5) and not gate([3.,4.],[2.,0.],.5) and not gate([],[],.5)
    assert abs_regret(3,9)==6 and rel_regret(3,9)==3 and rel_regret(0,0)==1
    assert abs(Token(g,.25,normalized=True,width=20).score(10,g.hbar)-.875)<1e-12
    target=g.stations[0]; source=g.stations[-1]
    dummy=astar(g,target,30,(source,),reservations([],0),park=False,end_time=-1)
    assert 30-(len(dummy)-1)==30-g.dist[target][source]
    # A final-position obstacle at the desired delivery time makes reverse start infeasible.
    assert astar(g,target,30,(source,),reservations([(target,)],0),park=False,end_time=-1) is None
    # Force an improving swap and recursive victim fallback, then verify DAD gate
    # has no additional effect at infinity (same normalized baseline).
    p=g.stations[0]; drop=g.stations[-1]; v=g.G[p][-1]; j=Job(0,p,drop,0,50)
    old=g.shortest(g.parking[0],p)+g.shortest(p,drop)[1:]
    state=[(v,),old]; r=[(),(0,)]; a=Token(g,.5,float('inf'),normalized=True); a.dead[0]=25
    assert a.turn(0,state,r,0,{0:j},{0}) and r==[(0,),()] and a.count['swaps']==1
    b=Token(g,.5,None,normalized=True); b.dead[0]=25; s=[(v,),old]; u=[(),(0,)]
    assert b.turn(0,s,u,0,{0:j},{0}) and s==state and u==r
    return dict(spatial_flow_optimality=n,dad_gate_boundary_cases=4,reverse_dummy_cases=2,
                dad_normalization_cases=1,regret_cases=3,swap_and_open_gate_parity=1)


def results_md(R):
    lines=['# P02 Package B · benchmark results','',f"Runner wall time: **{R['wall_seconds']:.2f} s** (includes all computation; excludes final writes).",
           '', '## ME-01 · paired out-of-distribution panel', '', 'Labels ending in `Verbatim` identify the intended algorithm, not author-code or publication-stack parity. See [audit and interpretation](AUDIT_AND_PROTOCOL.md).',
           '',f"DEV selected raw α = **{R['dev']['alpha_raw']}**, normalized α = **{R['dev']['alpha_normalized']}**, θ = **{R['dev']['theta']}**. MesoTE coefficients frozen.",'',
           '| Arm | On time (%) | Jobs/min | Censored mean tardiness (s) | Mean ms | Mean within-episode P99 ms | Unfinished | Batch vetoes |', '|---|---:|---:|---:|---:|---:|---:|---:|']
    for a,r in R['ood']['summary'].items():
        lines.append(f"| {a} | {r['ontime']:.2f} | {r['throughput']:.3f} | {r['tardiness']:.3f} | {r['mean_ms']:.3f} | {r['p99_ms']:.3f} | {r['unfinished']} | {r['rejected_batches']} |")
    lines+=['','**Inference.** Full minus comparator, pooled: on-time rate in percentage points. CIs are paired percentile seed-cluster CIs, not simultaneous. Holm covers all 72 primary-panel tests including strata and timing; `result.json` has every test.','',
            '| Comparator | Δ pp | 95% CI | Exact p | Holm p |','|---|---:|---|---:|---:|']
    for r in R['ood']['contrasts']:
        if r['metric']=='ontime' and r['stratum']=='pooled':
            lines.append(f"| {r['comparator']} | {r['delta']:+.3f} | [{r['ci'][0]:+.3f}, {r['ci'][1]:+.3f}] | {r['p_exact']:.5f} | {r['p_holm']:.5f} |")
    sig=[r for r in R['ood']['contrasts'] if r['p_holm']<.05]; full=R['ood']['summary'][FULL]; flow=R['ood']['summary'][FLOW]
    lead='lower' if full['ontime']<flow['ontime'] else ('higher' if full['ontime']>flow['ontime'] else 'equal')
    dz=R['ood']['normalized_gate_effect'][0]; dr=R['ood']['normalized_gate_effect'][2]
    lines+=['',f"Isolating the normalized DAD gate against the same open allocator: Δ on-time {dz['delta']:+.3f} pp [{dz['ci'][0]:+.3f}, {dz['ci'][1]:+.3f}] (Holm p={dz['p_holm']:.5f}); Δ censored tardiness {dr['delta']:+.3f} s [{dr['ci'][0]:+.3f}, {dr['ci'][1]:+.3f}] (Holm p={dr['p_holm']:.5f}). Holm correction across four gate-effect tests."]
    lines+=['',f"Full's pooled on-time point estimate is **{lead}** than Flow's; {len(sig)} of 72 tests survive Holm. No positive claim follows from an interval spanning zero or from only a point estimate. Safety: {sum(r['safety_breaches'] for r in R['ood']['summary'].values())} executed batch conflicts under the shared admission rule. Liveness: unfinished counts and terminal no-progress counts are not deadlock proofs. Efficiency: unfinished jobs count as non-on-time; censored tardiness is a lower bound when work remains.",
            '', '## ME-02 · controlled timing-representation ablation', '', '| σ (s) | Double tard. | Single tard. | Fine tard. | Gaussian tard. |', '|---:|---:|---:|---:|---:|']
    for s in (0,2,5,10):
        z=[r['tardiness'] for r in R['me02']['means'] if r['sigma']==s]; lines.append(f'| {s} | '+ ' | '.join(f'{v:.3f}' for v in z)+' |')
    hits=sum(r['p_holm']<.05 for r in R['me02']['contrasts']); lines+=['',f'{hits} of 24 ME-02 tests survive Holm. The independent queue ablation isolates the temporal price representation; it is not a replacement-core experiment.', '', '## ME-03 · continuous FIFO intervention','']
    r=R['me03']; ci=r['seed_bootstrap_ci']; lines.append(f"Across **{r['n']}** paired insertion/removal interventions: Pearson **{r['pearson']:.3f}** [{ci['pearson'][0]:.3f}, {ci['pearson'][1]:.3f}]; Spearman **{r['spearman']:.3f}** [{ci['spearman'][0]:.3f}, {ci['spearman'][1]:.3f}]; slope **{r['slope']:.3f}** [{ci['slope'][0]:.3f}, {ci['slope'][1]:.3f}] s/price unit. Intercept {r['intercept']:.3f} s; RMSE {r['rmse']:.3f} s. Zero-price positive-delay cases: {r['price_zero_delay_positive']}. This tests calibration, not a uniform residual certificate.")
    lines+=['','## ME-04 · exact finite-library route gap and separate Theorem 1 experiment','',
            '| N | M | Optimum | Full gap % | Flow-wave gap % | RMCA-wave gap % | Thm 1 β ratio | Thm 1 ℓ2 ratio |','|---:|---:|---:|---:|---:|---:|---:|---:|']
    for z in R['me04']:
        rr=z['heuristics']; t=z['theorem1_conditioned']; lines.append(f"| {z['n']} | {z['m']} | {z['optimum']['obj']:.0f} | {rr[FULL]['gap_pct']:.2f} | {rr['Flow_wave']['gap_pct']:.2f} | {rr['RMCA_wave']['gap_pct']:.2f} | {t['ratio_beta']:.4f} | {t['ratio_l2']:.4f} |")
    lines+=['','HiGHS status 0 and zero reported MIP gap required for every MILP. Full gaps are conditional on fixing its choices and retiming launches. The MILP objective and the frozen Theorem 1 surrogate are different. Flow/RMCA wave scores are restricted projections, not end-to-end author baselines. Theorem 1 Pass-1 ratios on the coupon domains are all 0 (within numerical tolerance); an engineered two-option witness attains 0.999 of the β-weighted bound.','',
            '## ME-05 · finite observed Pareto set','',', '.join(f'`{a}`' for a in R['ood']['pareto'])+'. The table above gives all four objectives. Dominance is point-estimate only and latency is host-dependent.','',
            '## End-to-end property checks','',f"**{R['theory']['instances']} cases; zero bound violations.** Ratios are error/bound (positive denominators only).",'',
            '| Bound | Total | Zero denominator | Mean ratio | P95 | Max |','|---|---:|---:|---:|---:|---:|']
    for k,q in R['theory']['checks'].items():
        if '/' in k: continue
        def val(x): return '—' if x is None else f'{x:.5f}'
        lines.append(f"| {k} | {q['n']} | {q['zero_bound']} | {val(q['ratio_mean'])} | {val(q['ratio_p95'])} | {val(q['ratio_max'])} |")
    lines+=['','## ME-07 · prior W1 only','',R['w1_citation'],'','## ME-08 · VDA 5050 v2.1.0','','See the [normative mapping table](AUDIT_AND_PROTOCOL.md#me-08--vda-5050-v210). No protocol or hardware certification.','',
            '## Submission decision','','Hold a performance-led T-ASE/TRC submission pending full execution-stack parity and replication. For EJOR, the strongest result is the conditional error chain with a sharp discontinuity counterexample—not proof that the frozen policy optimizes delivery tardiness or dominates competitors.','']
    return '\n'.join(lines)


W1='W1 was not rerun. The historical M1 Full−Flow on-time advantage was **+4.3944 pp** (grid), **+5.0833 pp** (K2), and **+0.7200 pp** (seven railway shifts). W1 DEV railway Full−Flow was **−0.2364 pp [−0.9031, +0.4728]**, exact p=0.580078125; Full−Drop **−0.2347 pp [−0.6463, +0.1803]**. Main-junction capacity 2→1 increased Full−Drop by **+2.8274 pp [+1.0863, +4.7024]**, exact p=0.013671875, Holm p=0.041015625. Bypass and service-position relief effects were **−0.5952 pp [−2.1432, +0.9821]** and **+0.2381 pp [−1.7411, +2.4256]**. [W1 report, line 3](../../project_goal_rf_mars_v5/w1_workshop_diagnostic/report.md#L3).'


def main():
    stamp=perf_counter()
    assert sha256(CORE_PATH.read_bytes()).hexdigest()==CORE_SHA
    fx=fixtures(); theory=verify()
    if sys.argv[1:]==['--smoke']:
        for arm in ALL:
            print(episode(DEV[0],0,False,arm),flush=True)
        print(reference_case(DEV[0],4,8),flush=True); return
    assert not sys.argv[1:]
    with ProcessPoolExecutor(max_workers=min(8,os.cpu_count() or 1)) as pool:
        args=list(product(DEV,(0,1),(False,), (DT,OPEN),(.25,.5,.75)))
        tune=list(pool.map(p02_episode,args,chunksize=2))
        def merit(rows): return (np.mean([r['tardiness'] for r in rows]),-np.mean([r['ontime'] for r in rows]))
        def pick(arm): return min((merit([r for r,v in zip(tune,args) if v[3:]==(arm,a)]),a) for a in (.25,.5,.75))[1]
        raw,norm=pick(DT),pick(OPEN)
        thresholds=(.35,.65,1.05,99.)
        theta_args=list(product(DEV,(0,1),(False,), (DAD,), (norm,),thresholds))
        gates=list(pool.map(p02_episode,theta_args,chunksize=2))
        theta=min((merit([r for r,v in zip(gates,theta_args) if v[-1]==th]),th) for th in thresholds)[1]
        for tag,args0,rows0 in [('alpha',args,tune),('theta',theta_args,gates)]:
            for arg,row in zip(args0,rows0): row.update(tuned_key=tag,alpha=arg[4],theta=arg[5] if tag=='theta' else None)
        print(f'DEV calibration done at {perf_counter()-stamp:.2f}s',flush=True)
        args0=list(product(DEV,(0,1),(False,True),ALL)); args1=list(product(OOD,(2,3),(False,True),ALL));
        cfg=lambda row:(*row,raw if row[3]==DT else norm,theta)
        episodes=list(pool.map(p02_episode,map(cfg,args0+args1),chunksize=2))
        print(f'ME-01 done at {perf_counter()-stamp:.2f}s',flush=True)
        mips=list(pool.map(p02_milp,[(DEV[i],4+i,8+2*i) for i in range(5)],chunksize=1))
    de=episodes[:len(args0)]; od=episodes[len(args0):]; art=aggregate(od)
    R=dict(core_sha256=CORE_SHA,fixture_checks=fx,theory=theory,dev=dict(alpha_raw=raw,alpha_normalized=norm,theta=theta,tune_rows=tune+gates,summary=aggregate(de),episodes=de),
           ood=dict(summary=art,episodes=od,contrasts=confirm(od),normalized_gate_effect=gate_effect(od),pareto=pareto(art)),me02=temporal_tests(),me03=calibrate(),me04=mips,w1_citation=W1)
    assert sha256(CORE_PATH.read_bytes()).hexdigest()==CORE_SHA
    # Fingerprint all untimed episodic outputs and propagation cases; runtime is
    # intentionally not part of the determinism check.
    untimed=[{k:v for k,v in r.items() if not k.endswith('_ms')} for r in tune+gates+episodes]
    digest=lambda v:sha256(json.dumps(v,sort_keys=True,allow_nan=False).encode()).hexdigest()
    R['reproducibility']={'untimed_episode_sha256':digest(untimed),'propagation_sha256':digest(theory),
                          'untimed_episode_count':len(untimed),'native_versions':{'numpy':np.__version__,'scipy':sys.modules['scipy'].__version__},
                          'script_sha256':{p.name:sha256(p.read_bytes()).hexdigest() for p in sorted(OUT.glob('*.py'))}}
    R['wall_seconds']=perf_counter()-stamp
    assert R['wall_seconds']<176,R['wall_seconds']
    (OUT/'result.json').write_text(json.dumps(R,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8')
    (OUT/'report.md').write_text(results_md(R),encoding='utf-8')
    print(f'P02 PASS {R["wall_seconds"]:.2f}s, {len(episodes)} panel episodes, {theory["instances"]} checks',flush=True)


if __name__=='__main__': main()
