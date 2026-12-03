"""Exact time-expanded robot-path MILP on deterministic small instances."""

import numpy as np
from scipy.optimize import milp, Bounds, LinearConstraint
from scipy.sparse import coo_matrix

from l4_core import Episode, METHODS, TICK, fabric, generate
from policies import evaluate


def schedule(i, transport, t, loc, free, completion, ids, timelimit=4.):
    x=i.tasks[ids]; n=i.n
    H=i.horizon
    cost=[]; ub=[]; integer=[]
    lhs=[]; rhs=[]; ridx=[]; cidx=[]; coeff=[]
    def var(c=0.,high=np.inf,binary=False):
        k=len(cost); cost.append(c); ub.append(high); integer.append(int(binary)); return k
    def row(lo=-np.inf,hi=np.inf):
        k=len(lhs); lhs.append(lo); rhs.append(hi); return k
    def add(k,j,v):
        ridx.append(k); cidx.append(j); coeff.append(v)
    demand=[row(1,1) for _ in ids]
    path=[]
    # Time-expanded node=(robot, tick, location). Unit flow from currently committed endpoint.
    # Build only reached time-location states and allow the path to stop at any tick.
    for a in range(n):
        begin=max(t,free[a]); initial=loc[a]
        if begin>=H:
            continue
        ok=np.flatnonzero(i.compatible[i.kind[a],x[:,1]])
        if not len(ok):
            continue
        ca=transport.distance/i.speed[a]; pickup, drop=x[ok,2],x[ok,3]
        length=np.ceil((ca[:,pickup]+ca[pickup,drop]+4)/TICK).astype(int)
        nodes={(begin,initial):row(1,1)}
        def node(s,p):
            key=(s,p)
            if key not in nodes:
                nodes[key]=row(0,0)
            return nodes[key]
        available={int(initial),*map(int,drop)}
        for s in range(begin,H+1):
            for p in sorted(available):
                here=nodes.get((s,p))
                if here is None:
                    continue
                # All remaining flow can simply stop at this tick; waits are continuous.
                add(here,var(high=1),1)
                if s==H:
                    continue
                w=var(high=1); add(here,w,1); add(node(s+1,p),w,-1)
                for idx,j in enumerate(ok):
                    r,k,o,d,due,*_=x[j]; end=s+length[p,idx]
                    if r>s or end>H:
                        continue
                    b=var(end-r+2*max(end-due,0),high=1,binary=True)
                    add(here,b,1); add(node(end,d),b,-1); add(demand[j],b,1)
                    path.append((a,j,s,end,b))
    mapping={task:j for j,task in enumerate(ids)}
    kit_rows={}
    for kit,branches in enumerate(i.plugin.branches):
        if not any(j in mapping for j in branches):
            continue
        k=var(1.,high=H+i.plugin.assembly_ticks); ell=var(2.)
        con=row(lo=-i.plugin.due[kit]); add(con,ell,1); add(con,k,-1)
        for j in branches:
            if j in mapping:
                con=row(lo=i.plugin.assembly_ticks); add(con,k,1); kit_rows[mapping[j]]=con
            elif np.isfinite(completion[j]):
                add(row(lo=completion[j]+i.plugin.assembly_ticks),k,1)
    for a,j,s,end,b in path:
        if j in kit_rows:
            add(kit_rows[j],b,-end)
    mat=coo_matrix((coeff,(ridx,cidx)),shape=(len(lhs),len(cost))).tocsc()
    sol=milp(np.asarray(cost),integrality=np.asarray(integer),bounds=Bounds(0,ub),
             constraints=LinearConstraint(mat,lhs,rhs),options={'time_limit':timelimit,'mip_rel_gap':0.0})
    if sol.status!=0 or sol.x is None or sol.mip_gap>1e-9:
        return None,dict(status=int(sol.status),gap=None if getattr(sol,'mip_gap',None) is None else float(sol.mip_gap),message=sol.message)
    kits=np.unique(x[x[:,5]>=0,5]); offset=int(i.plugin.release[kits].sum())
    dispatch=[(a,ids[j]) for a,j,s,end,b in path if s==t and sol.x[b]>.5]
    # Replay every selected service arc and recompute the objective independently.
    cc=completion.copy(); now=free.copy(); position=loc.copy(); ww=set()
    for a,j,s,end,b in sorted(path,key=lambda row:row[2]):
        if sol.x[b]<=.5:
            continue
        k=ids[j]; r,c,o,d,due,*_=x[j]
        assert k not in ww and s>=max(t,now[a],r) and i.compatible[i.kind[a],c]
        assert end==s+int(np.ceil(((transport.distance[position[a],o]+transport.distance[o,d])/i.speed[a]+4)/TICK))
        now[a]=cc[k]=end; position[a]=d; ww.add(k)
    assert len(ww)==len(ids)
    actual=(cc[ids]-x[:,0]+2*np.maximum(cc[ids]-x[:,4],0)).sum()
    for kit in kits:
        # During rolling optimization unrevealed siblings have no cost term until observed.
        c=cc[i.plugin.branches[kit]]; end=c[np.isfinite(c)].max()+i.plugin.assembly_ticks
        actual+=end-i.plugin.release[kit]+2*max(end-i.plugin.due[kit],0)
    assert abs(actual-(sol.fun-offset))<1e-6
    return dispatch,dict(status=int(sol.status),gap=float(sol.mip_gap),optimum=float(sol.fun-offset),
                         dual_bound=float(sol.mip_dual_bound-offset),variables=len(cost),constraints=len(lhs),replayed=True)


def loss(i,c):
    end=i.plugin.schedule(c)[3]
    return float((c-i.tasks[:,0]+2*np.maximum(c-i.tasks[:,4],0)).sum()+
                 (end-i.plugin.release+2*np.maximum(end-i.plugin.due,0)).sum())


def one(n,seed,models):
    i=generate(seed,0,True,(seed+n)%3,n,small=True)
    transport=fabric(0,n)
    refi=Episode(i,transport)
    _,full=schedule(i,transport,0,refi.loc,refi.free,refi.c,np.arange(len(i.tasks)))
    assert full['status']==0,full
    roll_steps=[]
    for t in range(i.horizon):
        z=refi.context(t)
        if z is None or not z.feasible.any():
            continue
        a,d=schedule(i,transport,t,refi.loc,refi.free,refi.c,z.pending)
        assert d['status']==0,d
        roll_steps.append(d)
        index={j:k for k,j in enumerate(z.pending)}; mapping=dict(a)
        refi.commit(z,np.array([index[mapping[r]] if r in mapping else -1 for r in z.robots]))
    assert np.all(refi.c<=i.horizon)
    costs={'Rolling_Exact_Known':loss(i,refi.c)}
    for method in METHODS:
        ep=evaluate(i,fabric(0,n),seed,method,models,False)
        assert np.all(ep.c<=i.horizon), (method,ep.c)
        costs[method]=loss(i,ep.c)
    assert min(costs.values())>=full['optimum']-1e-7, (costs,full)
    gaps={m:100*(v/full['optimum']-1) for m,v in costs.items()}
    return dict(robots=n,seed=seed,task_count=len(i.tasks),kit_count=len(i.plugin.release),matrix=(seed+n)%3,
                fleet_classes=i.kind.tolist(), tasks=i.tasks.tolist(), initial=i.initial.tolist(),
                full_information=full, rolling_calls=len(roll_steps), rolling_milps=roll_steps,
                objective=costs,gap_pct=gaps)
