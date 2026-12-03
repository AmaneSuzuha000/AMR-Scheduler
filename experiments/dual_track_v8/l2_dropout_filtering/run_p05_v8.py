"""P05 v8: two synchronized clean native runs, then canonical untimed parity."""
from __future__ import annotations
import ctypes as ct
import hashlib
import json
import os
import platform
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

os.environ.update(OMP_NUM_THREADS='1',MKL_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
import numpy as np
from scipy.stats import rankdata

ROOT=Path(__file__).resolve().parent
DEV=tuple(range(2001,2021))
OOD=tuple(range(5001,5031))
SCENES=('Head-On Narrow Corridor','Obscured 4-Way Non-Reciprocal Junction',
        '6-AGV Heterogeneous Cross-Flow Plaza','Single-Bay Heterogeneous Precision Docking','Blind-Corner Scene 5')
ARMS=('ORCA + DropoutSafe_OccReach_BackupCBF','ORCA + Naive_Inflated_PSF',
      'OccAware_CMPC_BranchOpt','v1.8_OccReach_BackupCBF','Bare ORCA')
FAULTS=('nominal','speed_plus_30pct','packet_loss','unflagged_stale_frame',
        'sequence_only_frozen_stamp_not_in_panels','byzantine_forged_sequence_and_timestamp')
LAT=(.10,.25,.40)
DUR=(0,1,2,4,8)
OCC=(1,4)
PTR=ct.POINTER(ct.c_double)
METRICS=('pair_clearance_m','wall_clearance_m','intruder_clearance_m','stall_vehicle_s',
         'mutual_stop_s','livelock_vehicle_s','queue_vehicle_s','max_queue_s','time_s','travel_vehicle_m',
         'completion_sum_s','first_interval_s','certificate_lower_m','max_frame_age_s','max_robot_extra_radius_m',
         'max_extra_lane_front_m','first_belief_miss_time_s','cmpc_max_acceleration_difference_mps2',
         'cmpc_max_yaw_rate_difference_radps','cmpc_max_endpoint_speed_difference_mps','cmpc_total_cost_gain',
         'contacts','unresolved','completed','infeasible','rejected','shifted','retention_fail',
         'belief_miss_checks','contradictory_detections','suppressed_visible_reports','attempts','failures',
         'recovered','aborted','initial_feasible','first_a','first_b','ticks','modified_robot_commands',
         'accepted_certificates','missing_packets','repeated_frames','new_sequence_old_timestamp','aged_ticks',
         'beyond_age_bound','aged_fallbacks','unverified_commits','fresh_replacements','modified_joint_ticks',
         'accepted_frames','cmpc_shared_prefix_ticks','cmpc_branched_ticks','cmpc_distinct_suffix_ticks',
         'posterior_rejections','first_modified_tick','cmpc_evaluations','cmpc_failed_ticks','cmpc_improved_ticks',
         'cmpc_pruned_endpoints')


def ptr(a):
    return None if a is None else a.ctypes.data_as(PTR)

def world(seed, scene):
    """One vector from the bounded domains in the frozen theory protocol."""
    if seed not in (*DEV, *OOD):
        raise ValueError(f'Seed outside the v7 protocol: {seed}')
    rng = np.random.default_rng(np.random.SeedSequence([seed, scene, 505]))
    ood = seed in OOD
    width, dock_x, dock_y, noise = 2.45, 4.2, 0., 1.
    rail, entry_lo, entry_hi, entry, depart, speed, exit_y = (0.,) * 7
    if scene == 0:
        width += rng.uniform(-.21, .16) if ood else 0.
        bend = rng.uniform(-.14, .14) if ood else 0.
        half = width / 2
        walls = [(-7, sign * half, 0, sign * half + bend) for sign in (-1, 1)]
        walls += [(0, sign * half + bend, 7, sign * half) for sign in (-1, 1)]
        agents = [(-5.15, 0, 0, 5.8, 0, seed % 3), (5.15, 0, np.pi, -5.8, 0, (seed // 2) % 3)]
        steps = 144
    elif scene == 1:
        a, b, c, d = np.array([1.53, 1.84, 1.53, 1.84]) + (rng.uniform(-.14, .14, 4) if ood else np.zeros(4))
        walls = [(-8, -a, -b, -a), (-b, -a, -b, -8), (-8, c, -b, c), (-b, c, -b, 8),
                 (d, -a, 8, -a), (d, -8, d, -a), (d, c, 8, c), (d, c, d, 8)]
        rail = rng.uniform(-.13, .13) if ood else .02
        entry_lo, entry_hi, exit_y = -7.5, -6.25, 7.85
        entry = rng.uniform(-7.20, -6.45)
        depart = rng.uniform(.10, 1.10) if ood else rng.uniform(.36, .85)
        speed = rng.uniform(.88, 1.15) if ood else rng.uniform(.94, 1.09)
        agents = [(-5.65, -.46, 0, 6.8, -.46, 0), (5.65, .54, np.pi, -6.8, .54, 1),
                  (-.98, 5.9, -np.pi/2, -.98, -6.75, 1), (1.12, -5.0, np.pi/2, 1.12, 6.75, 2)]
        steps = 176
    elif scene == 2:
        half = 6.5 + (rng.uniform(-.35, .32) if ood else 0.)
        walls = [(-half, -half, half, -half), (half, -half, half, half),
                 (half, half, -half, half), (-half, half, -half, -half)]
        rotation = rng.uniform(-.145, .145) if ood else 0.
        agents = []
        for j in range(6):
            angle = j*np.pi/3 + rotation + (rng.uniform(-.09, .09) if ood else 0.)
            distance = rng.uniform(4.66, 5.28)
            x, y = distance*np.cos(angle), distance*np.sin(angle)
            agents.append((x, y, angle + np.pi, -x, -y, (seed + j) % 3))
        steps = 168
    elif scene == 3:
        dock_x += rng.uniform(-.22, .19) if ood else 0.
        dock_y += rng.uniform(-.18, .18) if ood else 0.
        noise = rng.uniform(1.08, 1.46) if ood else 1.
        width = 1.43 + (rng.uniform(-.10, .09) if ood else 0.)
        x, y = dock_x, dock_y
        walls = [(-5.5, y-1.52, x-1.15, y-1.52), (x-1.15, y-1.52, x-1.15, y-width/2),
                 (x-1.15, y-width/2, x+.64, y-width/2), (x+.64, y-width/2, x+.64, y+width/2),
                 (x+.64, y+width/2, x-1.08, y+width/2), (x-1.08, y+width/2, x-1.08, y+3.4),
                 (-5.5, y+1.36, x-2.76, y+1.36), (x-2.76, y+1.36, x-2.76, y+3.4)]
        agents = [(-.35, y, 0, x, y, seed % 3), (-2.08, y, 0, x, y, (seed+1) % 3),
                  (-3.86, y, 0, x, y, (seed+2) % 3)]
        steps = 408
    else:
        raise ValueError(f'Unknown scenario: {scene}')
    agents = np.array(agents, dtype=float)
    perturb = (.13, .084, .10) if ood else (.042, .031, .045)
    agents[:, :3] += rng.uniform(-1., 1., (len(agents), 3)) * perturb
    draws = rng.random((len(agents), 3, 5))
    draws[:, :, :3] = rng.normal(size=(len(agents), 3, 3))
    if scene == 3:
        draws[seed % len(agents), 0, 3] = .015
    return np.r_[scene, len(agents), steps, len(walls), width, dock_x, dock_y, noise,
                 rail, entry_lo, entry_hi, entry, depart, speed, exit_y,
                 agents.ravel(), np.ravel(walls), draws.ravel()]


def corner(seed):
    rng=np.random.default_rng(np.random.SeedSequence([seed,4,505]))
    j,c,entry=rng.uniform([-.006,-.564,-1.89],[.006,-.556,-1.59])
    depart=rng.uniform(2.8,4.25) if seed in OOD else rng.uniform(3.,3.8)
    speed=rng.uniform(.90,1.15) if seed in OOD else rng.uniform(.96,1.08)
    return np.r_[4,1,128,2,0,0,0,0,0,-2.10,-1.50,entry,depart,speed,4.5,
                 -5.360+j,0,0,3.2,0,2,-8,c,-1.15,c,-1.15,c,-1.15,-4,np.zeros(15)]


def jobs():
    jj=[('nominal',s,j,.50,0,0,a) for s in (*DEV,*OOD) for j in range(5) for a in range(5)]
    jj += [('h1_anchor',s,1,.50,8,f,a) for s in OOD for f in (2,3) for a in (0,3)]
    jj += [('falsifiers',s,j,.50,8,f,a) for s in OOD for j in OCC for f in (1,5) for a in range(5)]
    jj += [('envelope',s,j,t,d,f,a) for t in LAT for d in DUR for s in OOD for j in OCC
           for f in ((2,3) if d else (0,)) for a in range(4)]
    return jj


def signed_rank(d):
    d=np.round(d,12)
    d=d[d!=0]
    if not len(d): return 1.,0,0.
    ranks=(2*rankdata(abs(d))).astype(int)
    total,positive=int(sum(ranks)),int(sum(ranks[d>0]))
    score=abs(2*positive-total)
    counts=[1]+[0]*total
    subtotal=0
    for rank in ranks:
        for j in range(subtotal,-1,-1): counts[j+rank]+=counts[j]
        subtotal+=rank
    return sum(n for j,n in enumerate(counts) if abs(2*j-total)>=score)/(1<<len(d)),len(d),min(positive,total-positive)/2


def valid(r):
    return (r['initial_feasible'] and r['ticks']==r['accepted_certificates'] and
            not any(r[k] for k in ('belief_miss_checks','retention_fail','unverified_commits','beyond_age_bound')))


def statistics(rows):
    idx={(r['panel'],r['seed'],r['scene'],r['latency_s'],r['outage_s'],r['fault'],r['method']):r for r in rows}
    draws=np.random.default_rng(80522).integers(0,30,(10000,30))
    nom=[('nominal',j,.50,0,0,1/5) for j in range(5)]
    anchor=[('h1_anchor',1,.50,8,f,.5) for f in (2,3)]
    env=[('envelope',j,t,d,f,1/(30*(2 if d else 1))) for j in OCC for t in LAT for d in DUR
         for f in ((2,3) if d else (0,))]
    both=[(*r[:-1],r[-1]/2) for r in nom+env]
    def contrast(name,method,endpoint,weights,direction):
        assert abs(sum(spec[-1] for spec in weights)-1)<1e-12
        a=[]; b=[]; qa=[]
        for seed in OOD:
            x=y=0.
            for panel,j,t,d,f,w in weights:
                ra=idx[panel,seed,j,t,d,f,0]; rb=idx[panel,seed,j,t,d,f,method]
                x+=w*ra[endpoint]; y+=w*rb[endpoint]; qa.append(ra)
            a.append(x); b.append(y)
        delta=np.array(a)-b
        p,n,stat=signed_rank(delta)
        return dict(label=name,method=method,endpoint=endpoint,expected_sign=direction,
                    delta=float(delta.mean()),filtered_mean=float(np.mean(a)),comparator_mean=float(np.mean(b)),
                    ci95=np.quantile(delta[draws].mean(axis=1),[.025,.975]).tolist(),p_exact=p,
                    nonzero_seed_pairs=n,signed_rank=stat,seed_differences=delta.tolist(),
                    zero_event_gate=not any(r['audit_failure'] for r in qa),protocol_gate=all(map(valid,qa)))
    h=[contrast('H1',3,'audit_failure',anchor,-1),contrast('H2',2,'completion',nom,1),
       contrast('H3',1,'completion',both,1),contrast('H4',4,'audit_failure',nom,-1)]
    high=0.
    for i,r in enumerate(sorted(h,key=lambda a:a['p_exact'])):
        high=max(high,min(1.,(len(h)-i)*r['p_exact']))
        r.update(p_holm=high,supported=bool(high<=.05 and r['expected_sign']*r['delta']>0 and
                                          r['zero_event_gate'] and r['protocol_gate']))
    comp=[contrast('H1 completion',3,'completion',anchor,1),
          contrast('H2 Scenes 1--4',2,'completion',[(*r[:-1],.25) for r in nom[:4]],1),
          contrast('H2 Scene 5',2,'completion',[(*nom[4][:-1],1.)],1),
          contrast('H3 nominal',1,'completion',nom,1),contrast('H3 envelope',1,'completion',env,1),
          contrast('H4 completion',4,'completion',nom,1)]
    return dict(primary=h,descriptive_companions=comp)


def summarize(rows):
    avg=lambda key: float(np.mean([r[key] for r in rows]))
    totals=('completed','ticks','aged_ticks','aged_fallbacks','retention_fail','unverified_commits','modified_joint_ticks',
            'belief_miss_checks','beyond_age_bound','cmpc_shared_prefix_ticks','cmpc_branched_ticks',
            'cmpc_distinct_suffix_ticks','cmpc_failed_ticks','cmpc_evaluations','cmpc_improved_ticks','cmpc_pruned_endpoints')
    out={k:sum(r[k] for r in rows) for k in totals}
    out.update(episodes=len(rows),tasks=sum(r['n'] for r in rows),
               completion=avg('completion'),audit_failure_rate=avg('audit_failure'),
               audit_failures=sum(r['audit_failure'] for r in rows),contacts=sum(r['contacts']>0 for r in rows),
               unresolved=sum(r['unresolved']>0 for r in rows),min_swept_mm=min(r['swept_clearance_mm'] for r in rows),
               mean_unfinished_vehicle_s=avg('unfinished_vehicle_s'),mean_stall_vehicle_s=avg('stall_vehicle_s'),
               seeds_with_belief_miss=len({r['seed'] for r in rows if r['belief_miss_checks']}),
               seeds_with_audit_failure=len({r['seed'] for r in rows if r['audit_failure']}),
               seed_clusters=len({r['seed'] for r in rows}),
               max_frame_age_s=max(r['max_frame_age_s'] for r in rows))
    out['zero_event_upper_95']=None if out['audit_failures'] else 1-.05**(1/out['seed_clusters'])
    return out


def group_rows(rows):
    groups={}
    def add(key,r): groups.setdefault('/'.join(map(str,key)),[]).append(r)
    for r in rows:
        p,j,a,f,t,d=(r[k] for k in ('panel','scene','method','fault','latency_s','outage_s'))
        if p=='nominal':
            split='OOD' if r['seed'] in OOD else 'DEV'
            for k in ('all', 'original' if j<4 else 'corner',str(j+1)): add((p,split,k,a),r)
        elif p=='envelope':
            add((p,j+1,t,d,a,f),r)
            add((p,j+1,t,d,a,'pooled'),r)
        else: add((p,j+1,f,a),r)
    return {k:summarize(v) for k,v in groups.items()}


def evaluate(lib,cfg,job,measure):
    panel,s,j,t,d,f,a=job
    n,steps=map(int,cfg[1:3]); data=np.empty(len(METRICS))
    clock=np.empty(steps) if measure and panel=='nominal' and s in OOD else None
    proposal=np.empty((steps,n,2)) if panel=='nominal' and a in (0,1,4) else None
    trace=np.empty((steps,8)) if job==('envelope',5001,1,.4,8,2,0) else None
    lib.run_episode(ptr(cfg),a,f,t/2,t/2,d,ptr(data),ptr(clock),ptr(proposal),ptr(trace))
    row={k:(None if v>=1e8 else int(v) if i>=21 else float(v)) for i,(k,v) in enumerate(zip(METRICS,data,strict=True))}
    ticks=row['ticks']
    row.update(panel=panel,seed=s,scene=j,latency_s=t,outage_s=d,fault=f,method=a,n=n,
               audit_failure=int(bool(row['contacts'] or row['unresolved'])),completion=row['completed']/n,
               unfinished_vehicle_s=(n-row['completed'])*(steps*.25+t/2)+row['completion_sum_s'],
               swept_clearance_mm=1000*min(v for v in (row[k] for k in METRICS[:3]) if v is not None))
    # Native branch counters are verified before any aggregation.
    if a==2:
        assert row['cmpc_failed_ticks']+row['cmpc_shared_prefix_ticks']==ticks
        assert row['cmpc_distinct_suffix_ticks']<=row['cmpc_branched_ticks']<=row['cmpc_shared_prefix_ticks']
    elif row['cmpc_distinct_suffix_ticks'] or row['cmpc_branched_ticks']:
        raise RuntimeError('Unexpected CMPC diagnostics outside CMPC')
    return row,None if clock is None else clock[:ticks],None if proposal is None else proposal[:ticks],None if trace is None else trace[:ticks]


def build_and_run(configs,jj,measure):
    begin=perf_counter()
    native=ROOT/'control_kernel_v8.cpp'
    jobs_per_panel=len(jj)
    workers=min(os.cpu_count() or 1,32)
    timings={}; pairs=paired_ticks=0
    with TemporaryDirectory(prefix='_build_',dir=ROOT) as directory:
        b=Path(directory); env={**os.environ,'TEMP':'.','TMP':'.','TMPDIR':'.'}
        flags=['-std=c++17','-O3','-DNDEBUG','-Wall','-Wextra','-pipe']
        windows=os.name=='nt'
        if not windows: flags+=['-fPIC']
        name='p05.dll' if windows else 'p05.so'
        subprocess.run(['g++',*flags,'-c','../'+native.name,'-o','p05.o'],cwd=b,env=env,check=True)
        subprocess.run(['g++','-shared',*(['-static','-static-libgcc','-static-libstdc++'] if windows else []),
                        'p05.o','-o',name],cwd=b,env=env,check=True)
        lib=ct.CDLL(str(b/name))
        lib.run_episode.argtypes=(PTR,ct.c_int,ct.c_int,ct.c_double,ct.c_double,ct.c_double,PTR,PTR,PTR,PTR)
        lib.run_episode.restype=None
        lib.check_start.argtypes=(PTR,ct.c_double); lib.check_start.restype=ct.c_int
        lib.check_corner.argtypes=(PTR,); lib.check_corner.restype=ct.c_int
        lib.check_kernel.argtypes=(); lib.check_kernel.restype=ct.c_int
        try:
            code=lib.check_kernel()
            if code: raise RuntimeError(f'native self-check {code}')
            starts=sorted({(s,j,t,d) for _,s,j,t,d,_,_ in jj})
            for s,j,t,d in starts:
                if not lib.check_start(ptr(configs[s,j]),t/2):
                    raise RuntimeError(f'Unmodified algebraic start failed: {s,j,t,d}')
            for s in (*DEV,*OOD):
                if (code:=lib.check_corner(ptr(configs[s,4]))):
                    raise RuntimeError(f'Branch-divergent algebraic witness failed: {s}, code {code}')
            print(f'{len(starts)} seed/scene/cell preflights, 50 corner witnesses, 0 adjustments',flush=True)
            rows=[]; proposal_pairs={}; chosen_trace=None
            def run(job): return evaluate(lib,configs[job[1:3]],job,measure)
            with ThreadPoolExecutor(max_workers=workers) as pool:
                for row,clock,prop,trace in pool.map(run,jj):
                    rows.append(row); a,j,s=(row[k] for k in ('method','scene','seed'))
                    if clock is not None: timings.setdefault(f'{j+1}/{a}',[]).append(clock)
                    if trace is not None: chosen_trace=trace.tolist()
                    if prop is not None:
                        proposal_pairs[a]=(row,prop)
                        if a==4:
                            for k in (0,1):
                                other,x=proposal_pairs[k]; first=other['first_modified_tick']
                                count=min(len(x),len(prop),first+1 if first>=0 else len(prop))
                                if not np.array_equal(x[:count],prop[:count]):
                                    raise RuntimeError(f'Common-state ORCA mismatch {s,j,k}')
                                pairs+=1; paired_ticks+=count
        finally:
            if os.name=='nt':
                import _ctypes
                _ctypes.FreeLibrary(lib._handle)
    deterministic=dict(stage='V8_S2_L2_BRANCH_CMPC_DROPOUT_ENVELOPE',
        source_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (native,ROOT/'protocol.md',Path(__file__))},
        scenes=SCENES,arms=ARMS,faults=FAULTS,dev=DEV,ood=OOD,latencies_s=LAT,outages_s=DUR,
        protocol=dict(hold_s=.25,nominal_latency_s=.50,latency_split='equal observation and actuation',
                      outage_capture_start_s=1.25,static_lag_to_apply_s=8.50,primary_family_m=4,alpha=.05,
                      empirical_tier='F2',formal_scope='centralized known-command replay'),
        preflight=dict(passed=len(starts),expected=len(starts),corner_witnesses_passed=50,posthoc_adjustments=0),
        native_self_check=0,same_candidate_parity=dict(pairs=pairs,ticks=paired_ticks),
        trace=dict(panel='envelope',seed=5001,scene=2,latency_s=.4,outage_s=8,fault=2,arm=0,
                   columns=['decision_s','capture_s','trusted_anchor_s','application_s','intruder_y_m',
                            'actual_age_front_m','same_anchor_fixed_front_m','aged'],data=chosen_trace),
        episodes=rows,summaries=group_rows(rows),statistics=statistics(rows),
        protocol_violations=[{k:r[k] for k in ('panel','seed','scene','latency_s','outage_s','fault','method')}
                             for r in rows if r['method'] in (0,1) and r['panel']!='falsifiers'
                             and (not valid(r) or r['audit_failure'])])
    raw=json.dumps(deterministic,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
    timing={k:dict(ticks=len(x),p50_ms=float(np.median(x)),p95_ms=float(np.quantile(x,.95)),
                   p99_ms=float(np.quantile(x,.99))) for k,seq in timings.items() if len(x:=np.concatenate(seq))}
    duration=perf_counter()-begin
    sha=hashlib.sha256(raw).hexdigest()
    print(f'{jobs_per_panel} episodes, {duration:.2f} s, untimed SHA-256 {sha}',flush=True)
    return deterministic,raw,sha,duration,timing


def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify',action='store_true',help='compatibility flag; complete double verification is always on')
    parser.parse_args()
    assert signed_rank(np.ones(30))==(2/2**30,30,0.) and signed_rank(np.zeros(30))==(1.,0,0.)
    configs={(s,j):(corner(s) if j==4 else world(s,j)) for s in (*DEV,*OOD) for j in range(5)}
    all_jobs=jobs()
    first=build_and_run(configs,all_jobs,False)
    result,raw,sha,elapsed,timing=build_and_run(configs,all_jobs,True)
    parity=first[1]==raw and first[2]==sha
    if not parity: raise RuntimeError('Untimed deterministic payload differs')
    total=first[3]+elapsed
    output=dict(**result,deterministic_sha256=sha,wall_clock=timing,
                determinism_verification=dict(matched=True,canonical_bytes=len(raw),sha256_passes=[first[2],sha],
                    runtime_s=[first[3],elapsed],total_s=total,target_total_s=60,target_passed=total<=60),
                environment=dict(python=platform.python_version(),numpy=np.__version__,compiler=subprocess.check_output(
                    ['g++','--version'],text=True).splitlines()[0],logical_cpus=os.cpu_count(),workers=min(os.cpu_count() or 1,32)))
    path=ROOT/'result.json'
    with path.open('w',encoding='utf8',newline='\n') as f:
        json.dump(output,f,separators=(',',':'),allow_nan=False); f.write('\n')
    print(f'Bit-exact, {total:.2f} s total; {len(result["protocol_violations"])} in-model filter violations; {path.name}',flush=True)
    if total>60: raise RuntimeError('Wall-clock target missed; verified output retained')


if __name__=='__main__': main()
