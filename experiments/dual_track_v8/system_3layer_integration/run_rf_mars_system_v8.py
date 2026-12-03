"""Synchronous native double run; no application writes outside this stage."""
from pathlib import Path
import sys
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
from hashlib import sha256
from itertools import product
from math import ceil
import argparse
import json
from time import perf_counter
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from scipy.stats import rankdata

from rf_mars_system_v8 import HERE, ROOT, P03, P04, P05, MIXES, LABELS, i32, digest, load_inputs, build_kernel, model, check_contracts, tape, fleet, run

DEV=(6901,6902,6903)
RING=tuple(range(6801,6813))
OOD=tuple(range(7001,7021))
N=(40,60,80,100,120)
ARR=(48,60,72,84,96)
ACTIVE_STRESS=360
QUIET_STRESS=48
BA=(.75,1.,1.5)
ARMS=[format(i,'03b') for i in range(8)]
METRICS=('crossings_per_h','stall_s','reverse_wait_s','heavy_pp','kit_min','mean_h','p95_h','on_time_pp','completed','pass_slo','background_done')
CONTRASTS={'L4':4,'L3':2,'L2':1,'L4xL3':6,'L3xL2':3,'L4xL2':5,'L4xL3xL2':7}
PROTOCOL_SHA='accee2d47852b60553c9e5e2fbacbf6c259cc0bb8e310338808123d4a7b3cb87'


def canonical(x):
    return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()


def wilcoxon(x):
    x=np.round(np.asarray(x,dtype=float),10); x=x[x!=0]
    if not len(x): return 1.,0
    rr=np.rint(2*rankdata(abs(x))).astype(int)
    total=int(sum(rr)); obs=int(sum(rr[x>0])); low=min(obs,total-obs)
    ways=[0]*(total+1);ways[0]=1;upto=0
    for r in rr:
        for i in range(upto,-1,-1): ways[i+r]+=ways[i]
        upto+=r
    return min(1.,2*sum(ways[:low+1])/(1<<len(x))),len(x)


def interval(x,idx):
    y=np.asarray(x); p,n=wilcoxon(y)
    return {'effect':float(y.mean()),'ci95':list(map(float,np.quantile(y[idx].mean(axis=1),[.025,.975]))),
            'exact_signed_rank_p':p,'n_nonzero':n}


def describe(t):
    r=dict(zip(LABELS,t,strict=True))
    def f(x,y,s=1):return s*r[x]/r[y] if r[y] else None
    assert all(r[k]==0 for k in ('resource_overlap','blocked_overlap','precedence','illegal'))
    assert r['wip_area_s']==r['turnaround_sum_s']+r['boundary_area_s'] and r['eligible']>0
    assert not r['bay_overlaps'] and (not r['fleet'] or r['wip_area_s']==r['wip_event_area_s'])
    return dict(completed=r['completed'],on_time_pp=f('ontime','eligible',100),
        mean_h=f('turnaround_sum_s','completed',1/3600),p95_h=r['turnaround_p95_s']/3600 if r['completed'] else None,
        crossings_per_h=r['crossings']/24,stall_s=f('realized_stall_s','crossings'),
        reverse_wait_s=(r['reverse_wait_s']+r['reverse_open_age_s'])/(r['reverse_admitted']+r['reverse_open']) if r['reverse_admitted']+r['reverse_open'] else None,
        heavy_pp=f('heavy_penalized','heavy_starts',100),kit_min=f('kit_s','kit_n',1/60),
        pass_slo=int(r['completed']>=50 and 100*r['ontime']>=95*r['eligible']),background_done=r['background_done'],
        bay_bogie_util=r['bay_busy1']/172800, fleet_util=f('occupied_s','fleet',1/86400), avg_wip=r['wip_area_s']/86400)


def handoff(native,support):
    names=('audited_waits','bound_violations','transfers','overruns','blocked_batches','structural_locks',
           'throughput_360_slots','completed_drain','recovery_slots','censored_waits','unresolved_bound_status',
           'unfinished_drain','offers','audited_transfer_windows')
    panels={}; raw=[]
    for arm,delays in [('nominal',i32([0])),('halt_retry',i32([ceil(r[-2]/3) for r in support])),('staleness_aware',i32([ceil(r[-1]/3) for r in support]))]:
        rows=[]
        for margin in ((0,) if arm=='nominal' else range(5)):
            ys=[]
            if '--dev-only' in sys.argv: print('handoff',arm,margin,flush=True)
            for seed in RING:
                m=np.zeros(len(names),dtype=np.int64)
                native.handoff_replay(seed,margin,delays,len(delays),m);ys.append(m)
                raw.append(dict(seed=seed,L2=arm,margin=margin,counts=dict(zip(names,map(int,m)))))
            z=dict(zip(names,map(int,np.sum(ys,axis=0))));z['margin']=margin
            z['violation_rate_audited']=z['bound_violations']/z['audited_waits'];z['window_overrun_rate']=z['overruns']/z['audited_transfer_windows']
            z['trips_per_360_slots']=z['throughput_360_slots']/len(RING);rows.append(z)
        panels[arm]={'support_slots':{str(n):int(sum(delays==n)) for n in sorted(set(delays))},'margins':rows}
    safe=lambda r:not any(r[k] for k in ('bound_violations','overruns','structural_locks','unresolved_bound_status','unfinished_drain'))
    assert safe(panels['nominal']['margins'][0]); passing={}
    for arm in ('halt_retry','staleness_aware'):
        passing[arm]=[z['margin'] for z in panels[arm]['margins'] if safe(z)]
        assert passing[arm],arm
    margin=max(min(x) for x in passing.values())
    assert all(safe(panels[a]['margins'][margin]) for a in passing)
    return dict(slot_s=3,chosen_shared_margin=margin,eligible_margin=passing,panels=panels,rows=raw)


def grid_index_stats(rows):
    ds=[r['metrics'] for r in rows]
    return dict(completed=float(np.mean([d['completed'] for d in ds])),compliance_pp=float(np.mean([d['on_time_pp'] for d in ds])),
                min_completed=min(d['completed'] for d in ds),min_compliance_pp=min(d['on_time_pp'] for d in ds),
                passed=sum(d['pass_slo'] for d in ds),bay_util=float(np.mean([d['bay_bogie_util'] for d in ds])))


def minimum(rows,seeds):
    groups={}
    for d in rows:groups.setdefault((d['arrivals'],d['bay'],d['N'],d['mix'],d['arm']),[]).append(d)
    good=[]
    for (a,b,n,m,arm),rs in groups.items():
        assert len(rs)==seeds
        if all(d['metrics']['pass_slo'] for d in rs):good.append((a,b,n,m,arm))
    return [dict(arrivals=a,bay=BA[b],N=n,mix=m,HML=fleet(n,m),arm=ARMS[arm]) for a,b,n,m,arm in sorted(good)]


def statistics(rows,control,quiet):
    by={(r['seed'],r['arm']):r['metrics'] for r in rows}
    idx=np.random.Generator(np.random.PCG64(870031)).integers(0,len(OOD),size=(10000,len(OOD)))
    out={};means={}
    for k in METRICS:
        if any(by[s,a][k] is None for s in OOD for a in range(8)):
            out[k]={'status':'non-estimable (undefined cell denominator)'};continue
        x=np.array([[by[s,a][k] for a in range(8)] for s in OOD])
        means[k]=dict(zip(ARMS,map(float,x.mean(axis=0))))
        out[k]={name:interval(x @ np.array([(-1)**((mask&~a).bit_count()) for a in range(8)])/4,idx)
                for name,mask in CONTRASTS.items()}
        for panel,sub in (('active',rows),('same_point_075',control),('quiet_075',quiet)):
            bb={(r['seed'],r['arm']):r['metrics'][k] for r in sub if r['arm'] in (0,7)}
            if all(bb[s,a] is not None for s in OOD for a in (0,7)):
                out[k][panel+'_111_minus_000']=interval([bb[s,7]-bb[s,0] for s in OOD],idx)
        if all(key in out[k] for key in ('active_111_minus_000','same_point_075_111_minus_000','quiet_075_111_minus_000')):
            for panel,sub in (('same_point_075',control),('quiet_075',quiet)):
                bb={(r['seed'],r['arm']):r['metrics'][k] for r in sub}
                out[k][panel+'_difference_of_gains']=interval([(by[s,7][k]-by[s,0][k])-(bb[s,7]-bb[s,0]) for s in OOD],idx)
    return dict(cell_means=means,contrasts=out)


def pass_once(preview):
    support,beta,dual=load_inputs()
    with build_kernel() as (w,h):
        hh=handoff(h,support); margin=3*hh['chosen_shared_margin']
        topology,ids,samples,route_sha=model(w,margin);check_count=check_contracts(samples,margin)
        if preview:print('contracts complete, margin:',margin,flush=True)
        tapes={}
        def prepare(seeds,arrival,stress):
            for s,a in product(seeds,arrival):
                key=(s,a,stress)
                if key not in tapes:tapes[key]=tape(topology,ids,support,*key)
        def one(args):
            s,a,stress,n,m,b,arm=args; tp=tapes[s,a,stress]; r=run(w,tp,n,m,b,arm,beta,dual)
            return dict(seed=s,arrivals=a,stress=stress,N=n,mix=m,bay=b,arm=arm,tape_sha256=tp[-1],metrics=describe(r),audit=dict(zip(LABELS,r)))
        def collect(keys):
            with ThreadPoolExecutor(max_workers=8) as ex:return list(ex.map(one,keys))
        prepare(DEV,ARR,ACTIVE_STRESS)
        grid=collect((s,a,ACTIVE_STRESS,n,m,b,arm) for a,n,m,b,arm,s in product(ARR,N,range(3),range(3),(0,7),DEV))
        oracle=collect((s,a,ACTIVE_STRESS,40,0,b,-1) for s,a,b in product(DEV,ARR,range(3)))
        groups={}; oo={(r['seed'],r['arrivals'],r['bay']):r for r in oracle}
        for r in grid:groups.setdefault((r['arrivals'],r['N'],r['mix'],r['bay'],r['arm']),[]).append(r)
        # Among nominal/fast cells with >=100 AGVs, rank by avoidable transport loss and then arrival, size and mix.
        cand=[]
        for (a,n,m,b,arm),rr in groups.items():
            if a<60 or n<100 or b==0 or arm!=0:continue
            d=grid_index_stats(rr); e=grid_index_stats(groups[a,n,m,b,7]); ref=grid_index_stats([oo[s,a,b] for s in DEV]);
            cand.append(dict(a=a,n=n,m=m,b=b,loss=ref['completed']-d['completed'],recovery=e['completed']-d['completed'],base=d,full=e,zero_transport=ref))
        positive=[p for p in cand if p['recovery']>0 and p['loss']>=5 and p['base']['bay_util']<.85]
        operating=max(positive or cand,key=lambda p:(min(p['loss'],p['recovery']),p['base']['compliance_pp'],-p['n'],-p['b'],-p['m'],-p['a']))
        a,n,m,b=(operating[k] for k in ('a','n','m','b'))
        frontier=minimum(grid,len(DEV))
        common=dict(calibration=hh,contract_tests=check_count,route_sha256=route_sha,dev_operating_point=operating,
            dev_grid=grid,dev_transport_free=oracle,dev_passing=frontier)
        if preview:
            print('CAL',[(k,v['support_slots'],[(z['margin'],z['bound_violations'],z['structural_locks'],z['overruns']) for z in v['margins']]) for k,v in hh['panels'].items()]);print('OP',operating);print('DEV eligible',frontier[:12],len(frontier));return common
        prepare(OOD,(a,),ACTIVE_STRESS);prepare(OOD,(a,),QUIET_STRESS)
        rows=collect((s,a,ACTIVE_STRESS,n,m,b,arm) for s,arm in product(OOD,range(8)))
        station=collect((s,a,ACTIVE_STRESS,n,m,0,arm) for s,arm in product(OOD,(0,7)))
        quiet=collect((s,a,QUIET_STRESS,n,m,0,arm) for s,arm in product(OOD,(0,7)))
        ood_oracle=collect((s,a,ACTIVE_STRESS,40,0,k,-1) for s,k in product(OOD,(0,b)))
        lookup={(r['seed'],r['N'],r['mix'],r['arm']):r for r in rows}
        keys=[(s,a,ACTIVE_STRESS,nn,mm,b,arm) for s,nn,mm,arm in product(OOD,N,range(3),(0,7))]
        sizing=collect(k for k in keys if (k[0],k[3],k[4],k[-1]) not in lookup)
        sizing.extend(lookup[s,n,m,arm] for s,arm in product(OOD,(0,7)))
        min_pass=minimum(sizing,len(OOD))
        prepare(OOD,(60,),ACTIVE_STRESS)
        light_load=collect((s,60,ACTIVE_STRESS,40,mm,0,arm) for s,mm,arm in product(OOD,range(3),(0,7)))
        common.update(ood_60_lower_grid=light_load,ood_60_all_days_slo=minimum(light_load,len(OOD)),ood_factorial=rows,station_control=station,quiet_station_diagnostic=quiet,ood_transport_free=ood_oracle,
                      ood_sizing=sizing,ood_all_days_slo=min_pass,stats=statistics(rows,station,quiet),
                      p05_calibration_columns=('seed','latency_s','outage_s','fault','aged_s','stall_vehicle_s','nominal_stall_vehicle_s','aged_fallbacks','halt_retry_s','aware_proxy_s'),
                      p05_calibration_support=support,scenario=dict(topology='Workshop-E',bay_rate=BA,HML_weights=MIXES,active_background=ACTIVE_STRESS,quiet_background=QUIET_STRESS,arrivals=ARR,N=N),
                      source_sha256={p.relative_to(ROOT).as_posix():digest(p) for p in [HERE/'protocol.md',HERE/'contracts.py',HERE/'workshop.cpp',HERE/'handoff_replay.cpp',HERE/'rf_mars_system_v8.py',HERE/'l2_delay_calibration_720.json',Path(__file__),P04/'live_v8.cpp',P03/'sg_ladp_dev_weights.json',*(p for p in (P04/'result.json',P05/'result.json',P03/'result.json') if p.exists()),*(ROOT/'amr_sched'/'rf_mars'/f'{name}.py' for name in ('schema','hetero_fleet','kitting_dag','simulator','traffic','topologies'))]})
        return common


def main():
    p=argparse.ArgumentParser();p.add_argument('--dev-only',action='store_true');arg=p.parse_args()
    assert __debug__
    if arg.dev_only:
        t=perf_counter();pass_once(True);print(f'DEV elapsed={perf_counter()-t:.2f} s');return
    assert PROTOCOL_SHA==digest(HERE/'protocol.md'), 'frozen protocol hash mismatch'
    times=[];payload=[];d=[];start=perf_counter()
    for j in range(2):
        t=perf_counter();res=pass_once(False);raw=canonical(res);d.append(sha256(raw).hexdigest());times.append(perf_counter()-t);payload.append(raw)
        print(f'pass {j+1}: {times[-1]:.2f} s {d[-1]}',flush=True)
    assert payload[0]==payload[1]
    seconds=perf_counter()-start
    res.update(determinism_verification=dict(matched=True,canonical_bytes=len(payload[0]),sha256_passes=d,wall_s=times,total_s=seconds,target_s=60,target_met=seconds<=60))
    (HERE/'result.json').write_text(json.dumps(res,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n',encoding='utf-8')
    print(f'Paired run {seconds:.2f}s; bit-exact; audit gates passed; target_met={seconds<=60}')


if __name__=='__main__':main()
