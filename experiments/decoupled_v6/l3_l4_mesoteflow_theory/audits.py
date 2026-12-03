"""ME-02/03 continuous corridor queue interventions; ME-04 finite route MILP."""
from collections import defaultdict
from itertools import product
from time import perf_counter

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix
from scipy.stats import pearsonr, spearmanr, linregress

from competitors import Grid, Job, spatial_flow, Regret, astar, reservations, core
from propagation import solve


def queue(arr, corridor, service):
    out=np.empty(len(arr)); free=np.zeros(int(max(corridor))+1)
    for i in np.argsort(arr,kind='stable'):
        k=corridor[i]; out[i]=max(arr[i],free[k]); free[k]=out[i]+service[i]
    return out-arr


def queue_case(seed,map_id):
    rng=np.random.default_rng(np.random.SeedSequence([seed,map_id,81]))
    spread=6 if map_id==2 else 15
    t=rng.uniform(15,15+spread,18); r=rng.integers(0,3,len(t)); s=rng.uniform(.6,1.6,len(t))
    n=5; m=6
    ready=rng.uniform(16,33,(n,m,3)); downstream=np.arange(3)*.8+rng.uniform(5,8,(n,m,3)); due=rng.uniform(24,42,m)
    noise=rng.normal(size=len(t)); common=rng.normal(size=1)
    return rng,t,r,s,ready,downstream,due,(.85*noise+.52678269*common)


def temporal(seed,map_id,sigma,method):
    rng,t,r,s,a,b,d,z=queue_case(seed,map_id)
    truth=np.maximum(.1,t+sigma*z)
    if method=='Double':
        p=sum((np.floor((a[...,None]+off)/3)==np.floor((t+off)/3)) for off in (0,1))*.5/3
    elif method=='Single': p=(np.floor(a[...,None]/3)==np.floor(t/3))/3
    elif method=='Fine': p=(np.floor(a[...,None])==np.floor(t))*1.
    elif method=='Gaussian': p=np.exp(-.5*((a[...,None]-t)/1.2)**2)/(np.sqrt(2*np.pi)*1.2)
    else: raise ValueError(method)
    start=perf_counter()
    c=np.arange(3)
    price=(p*(r==c[:,None])).sum(axis=-1)
    i,j,k=solve(np.maximum(0,a+b-d[None,:,None])+.11*(a+b)+3*price)
    arr=np.r_[truth,a[i,j,k]]; wait=queue(arr,np.r_[r,k],np.r_[s,np.full(len(i),1.)])[-len(i):]
    err=np.maximum(0., a[i,j,k]+b[i,j,k]+wait-d[j])
    return dict(seed=seed,map_id=map_id,sigma=sigma,mode=method,ontime=float(100*np.mean(err<=1e-12)),tardiness=float(err.mean()),selected_queue_wait=float(wait.mean()),selected_tasks=j.tolist(),selected_corridors=k.tolist())


def calibration(seed,map_id):
    rng,t,r,s,a,b,d,z=queue_case(seed,map_id)
    base=queue(t,r,s).sum(); ans=[]
    for k in range(3):
        for eta in (13.,15.6,18.4,21.9,25.2,29.5,35.):
            p=sum(np.sum((r==k)&(np.floor((t+off)/3)==np.floor((eta+off)/3))) for off in (0,1))
            # core choke beta=3*2/(3*2*1)=1 on both offsets; dot product
            # with unit entrant footprint. No entrant self-charge in gradient.
            delay=queue(np.r_[t,eta],np.r_[r,k],np.r_[s,1.]).sum()-base
            ans.append(dict(seed=seed,map_id=map_id,corridor=k,eta=eta,price=int(p),delay=float(delay)))
    return ans


def calibration_summary(rows):
    x=np.array([a['price'] for a in rows]); y=np.array([a['delay'] for a in rows]); reg=linregress(x,y)
    return dict(n=len(x),pearson=float(pearsonr(x,y).statistic),spearman=float(spearmanr(x,y).statistic),
                slope=float(reg.slope),intercept=float(reg.intercept),rmse=float(np.sqrt(np.mean((y-reg.intercept-reg.slope*x)**2))),
                price_zero_delay_positive=int(np.sum((x==0)&(y>1e-9))))


def route_milp(grid, routes, n, m, allowed=None):
    # Each column is a complete route with a start wait; private start stays
    # reserved until departure. Delivery has zero dwell, then exits the network.
    # Node (v,t) and undirected edge ({u,v},t) packing agree for all contenders.
    keys={('robot',i):i for i in range(n)}|{('job',j):n+j for j in range(m)}
    I=[]; J=[]; b=[]; c=[]; cols=[]
    for i,j,k,seq,due in routes:
        if allowed is not None and (i,j,k) not in allowed: continue
        # The last departure option per robot ensures a serialized fallback.
        for w in (*range(13),25*i+13):
            col=len(c); end=w+len(seq)-1
            c.append(5*max(0,end-due)+end); cols.append((i,j,k,w,end))
            footprint={('robot',i),('job',j)}
            footprint.update(('v',v,q+w) for q,v in enumerate(seq)); footprint.update(('v',seq[0],q) for q in range(w))
            footprint.update(('e',tuple(sorted((u,v))),q+w) for q,(u,v) in enumerate(zip(seq,seq[1:])) if u!=v)
            for key in footprint:
                if key not in keys: keys[key]=len(keys)
                I.append(keys[key]); J.append(col); b.append(1.)
    mat=coo_matrix((b,(I,J)),shape=(len(keys),len(c))).tocsc()
    lower=np.r_[np.ones(n),np.full(len(keys)-n,-np.inf)]
    started=perf_counter()
    ans=milp(c,integrality=np.ones(len(c)),bounds=Bounds(0,1),constraints=LinearConstraint(mat,lower,1),
             options={'mip_rel_gap':0.,'time_limit':42.})
    if not (ans.status==0 and ans.mip_gap<=1e-9):
        raise RuntimeError(f'Uncertified route MILP: {ans.message}; gap {getattr(ans,"mip_gap",None)}')
    x=np.round(ans.x)
    assert np.max(abs(x-ans.x))<1e-6 and np.all(mat@x<=1+1e-8) and np.all(mat[:n]@x==1)
    assert abs(np.array(c)@x-ans.fun)<1e-6
    return dict(obj=float(ans.fun),dual=float(ans.mip_dual_bound),mip_gap=float(ans.mip_gap),
                status=int(ans.status),nodes=int(ans.mip_node_count),n_cols=len(c),n_rows=len(keys),
                seconds=perf_counter()-started,chosen=[cols[j] for j in np.flatnonzero(x)])


def reference_case(seed,n,m):
    grid=Grid(1); geo=core.Geometry(grid.G,grid.chokes); rng=np.random.default_rng(np.random.SeedSequence([seed,n,m,51]))
    # Eight outer spurs, private to starts. Stations exclude these anchors.
    start=tuple(grid.ends[:4]+grid.ends[-4:])[:n]; ends=[v for v in grid.ends if v not in start]
    tasks=[]
    for j in range(m):
        a,b=rng.choice(len(ends),2,replace=False); tasks.append(Job(j,ends[a],ends[b],0,int(rng.integers(9,21))))
    d={j.task_id:j for j in tasks}; agents=[core.Agent(str(i),p) for i,p in enumerate(start)]
    model=core.MesoTEFlow(geo)
    dec=model.match(0,agents,tasks,frozenset(),(),n)
    candidates=[]; by_pair={}
    for i,p in enumerate(start):
        for j,job in d.items():
            by_pair[i,j]=[]
            for k,(a,b) in enumerate(geo.corridors(p,job.pickup,job.dropoff,frozenset())):
                seq=a+tuple(b[1:]); candidates.append((i,j,k,seq,job.due_tick)); by_pair[i,j].append((k,a,b))
    all_options={(i,j,k) for i,j,k,seq,due in candidates}
    raw={(i,int(dec.matching[str(i)]),int(str(i) in model.preferences)) for i in range(n) if dec.matching[str(i)] is not None}
    assert len(raw)==n and raw<=all_options
    flow=spatial_flow(grid,dict(enumerate(start)),tasks)
    def closest(i,j,path):
        return min((len(set(path).symmetric_difference(a)),k) for k,a,b in by_pair[i,j])[1]
    flowopts={(i,j,closest(i,j,p)) for i,(j,p) in flow.items()}
    # One selection per robot / wave projection of relative TTD regret with space-time plans.
    avail=set(d); robots=set(range(n)); plans=[(p,) for p in start]; rmca=set()
    while robots:
        vals=[]
        for j in sorted(avail):
            job=d[j]; rr=[]
            for i in sorted(robots):
                p=astar(grid,start[i],0,(job.pickup,job.dropoff),reservations(plans,0,(i,)),park=False)
                if p is not None:
                    ttd=len(p)-1-grid.dist[job.dropoff][job.pickup]; rr.append((ttd,i,p))
            if rr:
                rr.sort(); y=rr[0]; z=rr[1][0] if len(rr)>1 else np.inf
                regret=(z/y[0] if y[0] else (np.inf if z else 1.))
                vals.append((-regret,j,y))
        if not vals: break
        _,j,(_,i,p)=min(vals); robots.remove(i); avail.remove(j); plans[i]=p
        rmca.add((i,j,closest(i,j,p[:p.index(d[j].pickup)+1])))
    assert not robots
    optimum=route_milp(grid,candidates,n,m)
    summaries={k:route_milp(grid,candidates,n,m,a) for k,a in [('MesoTE_Flow_Full',raw),('Flow_wave',flowopts),('RMCA_wave',rmca)]}
    for u in summaries.values():
        assert u['obj']>=optimum['obj']-1e-8
        u['gap_pct']=100*(u['obj']-optimum['obj'])/optimum['obj']
    # Coupon subdomain for exact frozen-H regret, two private task columns per
    # robot (shared congestion still couples rows). First-pass at idle z0=0.
    # Distinct pairs of coupons permit direct vectorized exhaustive enumeration.
    beta=geo.curvature; service,e,l,ack=model.online.estimates(n,len(geo.graph)); sets=[]
    for i,p in enumerate(start):
        row=[(0.,np.zeros(len(beta)))]
        for j in (2*i,2*i+1):
            for _,a,b in by_pair[i,j]:
                f=np.zeros(len(beta)); ix,w=geo.footprint(a,b,0,0,1,1,False); f[ix]=w
                eta=model._eta(agents[i],d[j],a,b,0,service,(e,l),ack)
                row.append((core.task_cost(d[j],len(a)-1,len(b)-1,eta),f))
        sets.append(row)
    cs0=np.array([min(range(len(row)),key=lambda k:row[k][0]) for row in sets]); C0=sum(row[k][0] for row,k in zip(sets,cs0))
    z0=sum((row[k][1] for row,k in zip(sets,cs0)),start=np.zeros(len(beta))); Q=.5*float((beta*z0)@z0)
    # Sparse reduction to used coordinates and batches to cap array size.
    beta2=beta[np.any(np.stack([f for row in sets for _,f in row]),axis=0)]
    useful=np.any(np.stack([f for row in sets for _,f in row]),axis=0)
    costs=[np.array([c for c,f in row]) for row in sets]; loads=[np.array([f[useful] for c,f in row]) for row in sets]
    dims=tuple(map(len,sets)); size=int(np.prod(dims)); best=np.inf
    for q in range(0,size,8192):
        idx=np.unravel_index(np.arange(q,min(size,q+8192)),dims)
        z=sum(a[x] for a,x in zip(loads,idx)); c=sum(a[x] for a,x in zip(costs,idx));
        best=min(best,float(np.min(c+.5*((z*z)@beta2))))
    gap=C0+Q-best; ub=.5*geo.L_meso*(z0@z0)
    assert -1e-8<=gap<=Q+1e-8
    gap=max(0.,gap)
    # Near-tight, two-option coupon using a real footprint; modify its affine
    # merit only for this stress witness (not a raw frozen task-cost claim).
    z=sets[0][1][1]; q_w=.5*float((beta*z)@z); c_w=-q_w*.001
    h_w=c_w+q_w
    assert c_w<0<h_w<=q_w
    witness=dict(pass1_regret=h_w,beta_bound=q_w,beta_ratio=h_w/q_w,accepted_regret=0.)
    return dict(seed=seed,n=n,m=m,optimum=optimum,heuristics=summaries,
                theorem1_adversarial=witness,theorem1_conditioned=dict(domain_size=size,regret=float(gap),beta_bound=float(Q),l2_bound=float(ub),
                    ratio_beta=float(gap/Q) if Q else None,ratio_l2=float(gap/ub) if ub else None))
