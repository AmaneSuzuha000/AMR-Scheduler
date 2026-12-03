"""Read-only RF-MARS adapters and deterministic native kernel build."""
from pathlib import Path
from hashlib import sha256
from math import ceil
from random import Random
from ctypes import CDLL, c_int, c_double
import json
import os
import subprocess
import tempfile
from contextlib import contextmanager

import numpy as np

from amr_sched.rf_mars.hetero_fleet import CLASSES, PAYLOAD_UNITS
from amr_sched.rf_mars.kitting_dag import DAY_S, KITTING_PREDECESSORS, make_workload
from amr_sched.rf_mars.schema import BRANCHES, STAGES, node_resource
from amr_sched.rf_mars.topologies import build_topology
from amr_sched.rf_mars.traffic import RoadRouter, sample_closures
from contracts import TaskRelease, RouteRequest, Claim, MotionGrant, MotionReceipt, RouteReceipt, DeliveryReceipt

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
P04 = HERE.parent/'l3_bounded_waiting'
P05 = HERE.parent/'l2_dropout_filtering'
P03 = HERE.parent/'l4_structure_adp'
MIXES = ((2,4,2),(1,4,3),(3,4,1))
LABELS = tuple('completed eligible ontime kit_s heavy_starts heavy_penalized occupied_s illegal resource_overlap blocked_overlap crossings home_clear delivered background_done admitted delay_s reverse_admitted reverse_wait_s reverse_max_s all_wait_s denied closure_denied precedence kit_n bay_busy0 bay_busy1 bay_busy2 bay_busy3 bay_busy4 bay_busy5 bay_q0 bay_q1 bay_q2 bay_q3 bay_q4 bay_q5 turnaround_sum_s turnaround_p95_s wip_area_s offered global_freeze_epochs reverse_open reverse_open_age_s realized_stall_s heavy_s medium_s light_s return_spread_s wagon_lookahead_s unfinished boundary_area_s background_offered fleet pending bay_overlaps wip_event_area_s'.split())


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def i32(x):
    return np.ascontiguousarray(x,dtype=np.int32)


def load_inputs():
    p5_file = P05 / 'result.json'
    if p5_file.exists():
        p5=json.loads(p5_file.read_bytes())
        assert p5['determinism_verification']['matched']
        lookup={(r['seed'],r['latency_s'],r['outage_s'],r['fault']):r for r in p5['episodes']
                if r['panel']=='envelope' and r['scene']==1 and r['method']==0}
        support=[]
        seeds=tuple(sorted({r['seed'] for r in lookup.values()}))
        for lat in (.10,.25,.40):
            for outage in (1,2,4,8):
                for fault in (2,3):
                    for seed in seeds:
                        base=lookup[seed,lat,0,0]; row=lookup[seed,lat,outage,fault]
                        assert not row['audit_failure'] and row['n']==base['n']==4
                        aged=.25*row['aged_ticks']
                        excess=max(0.,(row['stall_vehicle_s']-base['stall_vehicle_s'])/row['n'])
                        adaptive=min(aged,excess+.25*row['aged_fallbacks']/row['n'])
                        conservative=aged + .25
                        support.append((seed,lat,outage,fault,aged,row['stall_vehicle_s'],base['stall_vehicle_s'],row['aged_fallbacks'],conservative,adaptive))
    else:
        cal=json.loads((HERE/'l2_delay_calibration_720.json').read_bytes())
        support=[tuple(row) for row in cal['rows']]
    assert len(support)==720
    wfile=P03/'sg_ladp_dev_weights.json'; w=json.loads(wfile.read_bytes()); reg=json.loads((P03/'registration.json').read_bytes())
    assert digest(wfile)==reg['checkpoint_sha256'] and w['interface']['default_integration_fit']==0
    assert len(w['interface']['feature_order'])==19
    beta,bias=w['models']['SG_LADP_Full'][0]; assert len(beta)==19 and len(bias)==1
    return support,np.asarray(beta,dtype=np.float64),w['scarcity_dual']


@contextmanager
def build_kernel():
    # Keep MinGW source and output arguments relative, even under a non-ASCII root.
    with tempfile.TemporaryDirectory(dir=HERE,prefix='native_') as raw:
        tmp=Path(raw); env={**os.environ,'TEMP':'.','TMP':'.','TMPDIR':'.'}
        original=(P04/'live_v8.cpp').read_text(encoding='utf-8')
        def patch(text, old, new):
            assert text.count(old)==1
            return text.replace(old,new)
        original=patch(original,'struct Range {','int handoff_margin=0;\nstruct Range {')
        original=patch(original,'if(j+1<n.H)nxt[f]=max(nxt[f],start+g[j+1]);','if(j==0) nxt[f]+=handoff_margin;\n       if(j+1<n.H)nxt[f]=max(nxt[f],start+g[j+1]);')
        (tmp/'handoff.cpp').write_text(original+'\n'+(HERE/'handoff_replay.cpp').read_text(encoding='utf-8'),encoding='utf-8')
        (tmp/'workshop.cpp').write_bytes((HERE/'workshop.cpp').read_bytes())
        ext = '.dll' if os.name == 'nt' else '.so'
        lflags = ['-static','-static-libgcc','-static-libstdc++'] if os.name == 'nt' else ['-fPIC']
        for name in ('workshop','handoff'):
            subprocess.run(['g++','-std=c++17','-O3','-shared',*lflags,'-fno-fast-math',name+'.cpp','-o',name+ext],cwd=tmp,env=env,check=True)
        w=CDLL(str(tmp/('workshop'+ext))); h=CDLL(str(tmp/('handoff'+ext)))
        ip=np.ctypeslib.ndpointer(dtype=np.int32,flags='C_CONTIGUOUS'); lp=np.ctypeslib.ndpointer(dtype=np.int64,flags='C_CONTIGUOUS'); dp=np.ctypeslib.ndpointer(dtype=np.float64,flags='C_CONTIGUOUS')
        w.init_model.argtypes=[c_int,c_int,c_int,ip,ip,ip];w.init_model.restype=None
        w.workshop_run.argtypes=[c_int]*6+[ip]*5+[dp,c_double,lp];w.workshop_run.restype=None
        h.handoff_replay.argtypes=[c_int,c_int,ip,c_int,lp];h.handoff_replay.restype=None
        try: yield w,h
        finally:
            if os.name == 'nt':
                import _ctypes
                _ctypes.FreeLibrary(w._handle);_ctypes.FreeLibrary(h._handle)


def model(kernel,margin):
    topology=build_topology('Workshop-E',staging_slots=24)
    # Independent guard: no synthetic graph, facility names or vehicle parameters.
    ids={r:i for i,r in enumerate(sorted(topology.resources))}
    caps=[(topology.resources[r].slots,topology.resources[r].units) for r in ids]
    router=RoadRouter(topology); pack=[]; samples=[]
    for home in topology.staging:
        for c,cls in enumerate(CLASSES):
            for b,branch in enumerate(BRANCHES):
                for direction in range(2):
                    for dock in range(2):
                        ori,dst=(STAGES[0],branch) if direction==0 else (branch,STAGES[-1])
                        u,v=topology.facilities[ori][dock],topology.facilities[dst][dock]
                        steps=[]; t=0; pivot=-1; source=target=None; core=[]
                        def step(resource,dt):
                            nonlocal t
                            steps.append((ids[resource],t,t+dt));t+=dt
                        for leg,(x,y) in enumerate(((home,u),(u,v),(v,home))):
                            path=router.path(cls,x,y); assert path
                            for i,a in enumerate(path):
                                step(a.resource,router.arc_time(cls,a))
                                if leg==1 and i+1<len(path) and a.source.startswith('aisle_') and a.target.startswith('aisle_'):
                                    core.append((steps[-1][1],t+1))
                                    if pivot<0: pivot=t;source=steps[-1];target=(ids[node_resource(a.target)],t,t+1)
                                if i+1<len(path): step(node_resource(a.target),1)
                            if leg!=2: step(node_resource(y),cls.dock_s)
                            if leg==1: delivered=t
                        assert pivot>0 and delivered>pivot and t>delivered
                        for r,s,e in steps: assert caps[r][0]>0 and caps[r][1]>=cls.footprint and e>s
                        pack.extend((len(steps),STAGES.index(ori),STAGES.index(dst),t,delivered,pivot,core[0][0],core[-1][1]))
                        pack.extend(q for st in steps for q in st)
                        if cls.permits(branch,PAYLOAD_UNITS[branch]):
                            samples.append((home,c,branch,direction,u,v,pivot,source,target,delivered,t))
    kernel.init_model(len(ids),len(topology.staging),margin,i32(caps),i32([ids[node_resource(h)] for h in topology.staging]),i32(pack))
    assert KITTING_PREDECESSORS['assembly']==tuple(f'{b}.return' for b in BRANCHES)
    return topology,ids,samples,sha256(i32(pack).tobytes()+i32(caps).tobytes()).hexdigest()


def check_contracts(samples,margin):
    from dataclasses import FrozenInstanceError, replace
    checks=0
    def reject(obj,**kw):
        nonlocal checks
        try: replace(obj,**kw)
        except ValueError: checks+=1
        else: raise AssertionError('invalid contract accepted')
    for i,(home,c,b,d,u,v,pivot,source,target,end,clear) in enumerate(samples):
        task=TaskRelease(i,i,b,('outbound','return')[d],u,v,0,10800,PAYLOAD_UNITS[b]); request=RouteRequest(task,i,c,home,0,CLASSES[c].footprint)
        _,start,_=source; grant=MotionGrant(request,i,0,pivot,margin,Claim(str(source[0]),start,pivot+margin),Claim(str(target[0]),pivot,pivot+margin+1))
        for lag in (0,margin):
            report=MotionReceipt(grant,i,0.25,'clear',pivot+lag);route=RouteReceipt(report,end+lag,clear+lag)
            receipt=DeliveryReceipt(route,i,b,task.phase,end+lag);checks+=1
        reject(task,payload=task.payload+1);reject(request,footprint=request.footprint+1)
        reject(grant,margin_s=margin+1);reject(report,generation=i+1);reject(report,ack_s=pivot+margin+1)
        late=MotionReceipt(grant,i,0.25,'overrun',pivot+margin+1)
        reject(route,handoff=late);reject(receipt,delivered_s=end+lag-1)
        try: receipt.wagon=0
        except FrozenInstanceError: checks+=1
        else: raise AssertionError('mutable receipt')
    return checks


def fleet(n,mix):
    ratios=MIXES[mix]; q=[n*x//8 for x in ratios]
    for k in sorted(range(3),key=lambda k:(-(n*ratios[k]%8),k))[:n-sum(q)]:q[k]+=1
    return q


def tape(topology,ids,support,seed,arrivals,stress):
    work=make_workload(seed*1000+arrivals,waves=8,wagons_per_wave=arrivals//8,wave_period_s=10800,release_jitter_s=2100)
    wag=i32([(w.release_s,w.disassembly_s,*w.service_s,w.assembly_s) for w in work.wagons])
    rng=Random(f'S4 exogenous {seed} {arrivals}')
    def delay():
        row=support[rng.randrange(len(support))]
        applies=rng.random()<.35
        return tuple(ceil(d) if applies else 0 for d in row[-2:])
    ld=i32([delay() for _ in range(8*len(wag))]).T.copy()
    bg=[];count=stress
    for i in range(count):
        # Independent off-shift replenishment interleaved with eight within-day peaks.
        release=rng.randrange(i*DAY_S//count,(i+1)*DAY_S//count)
        b=rng.choices(range(4),weights=(10,20,20,50))[0]
        bg.append((release,b,rng.randrange(2),rng.randrange(2),*delay()))
    backgrounds=[i32([x[:4]+(x[4+a],) for x in bg]) for a in range(2)]
    closures=i32([(ids[c.resource],c.start_s,c.end_s) for c in sample_closures(topology,seed,DAY_S)])
    mark=sha256(wag.tobytes()+ld.tobytes()+i32(bg).tobytes()+closures.tobytes()).hexdigest()
    return wag,ld,backgrounds,closures,mark


def run(w,t,n,mix,bay,arm,beta,dual):
    wag,ld,bg,c,mark=t; act=arm&1; m=np.zeros(len(LABELS),dtype=np.int64)
    w.workshop_run(len(wag),len(bg[act]),len(c),bay,arm,n,wag,ld[act],bg[act],c,i32(fleet(n,mix)),beta,dual,m)
    return tuple(map(int,m))
