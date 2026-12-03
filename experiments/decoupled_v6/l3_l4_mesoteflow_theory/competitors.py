"""Clean-room mechanism reproductions and the common batch-clock harness.

No other repository baselines are imported. See report for publication-level deviations.
"""
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from functools import lru_cache
from heapq import heappop, heappush
from math import ceil, inf
from time import perf_counter_ns

import numpy as np
from amr_sched.mesoteflow import core


@dataclass(frozen=True)
class Job:
    task_id: int
    pickup: tuple
    dropoff: tuple
    release: float
    due_tick: float


class Grid:
    def __init__(self, variant):
        w = (7, 9, 9, 11)[variant]
        cross = ((1, 3, 5), (1, 4, 7), (0, 2, 6, 8), (0, 3, 7, 10))[variant]
        cells = {(x,y) for x in range(w) for y in (0,2,4)} | {(x,y) for x in cross for y in (1,3)}
        self.ends = tuple((x,y) for y in (-1,5) for x in range(w))
        cells.update(self.ends)
        self.parking = self.ends[:3] + self.ends[-3:]
        self.stations = tuple(v for v in self.ends if v not in self.parking)
        self.V = tuple(sorted(cells, key=lambda p: (p[1],p[0])))
        self.idx = {v:i for i,v in enumerate(self.V)}
        self.G = {v: tuple(u for u in ((v[0]+1,v[1]),(v[0]-1,v[1]),(v[0],v[1]+1),(v[0],v[1]-1)) if u in cells and not (v[1] in (-1,5) and u[1]==v[1])) for v in self.V}
        self.chokes = tuple((x,2) for x in cross)
        self.dist = {}
        for goal in self.V:
            d = {goal:0}; queue = deque([goal])
            while queue:
                v = queue.popleft()
                for u in self.G[v]:
                    if u not in d:
                        d[u] = d[v]+1; queue.append(u)
            self.dist[goal] = d
        E = self.stations
        A = min(16,len(E)); L = 2000//A; s = max(1,len(E)//L)
        q = []
        for k in range(A):
            i = k*len(E)//A
            for x in range(min(len(E),L+1)):
                j = (997*k+x*s)%len(E)
                if j != i:
                    q.append(self.dist[E[j]][E[i]])
        self.hbar = np.mean(q) if q else 1.

    @lru_cache(maxsize=4096)
    def shortest(self, start, goal):
        p = [start]; d = self.dist[goal]
        while p[-1] != goal:
            p.append(next(v for v in self.G[p[-1]] if d[v] < d[p[-1]]))
        return tuple(p)


def spatial_flow(grid, starts, jobs, edge_cost=None):
    """Spatial graph flow, default unit costs; source/task arcs have unit capacity.

    Parallel endpoint arcs preserve agent and task identity. SSP with potentials
    replaces network simplex without changing the integer network objective.
    """
    nodes = len(grid.V); s = nodes; f = nodes+1
    adj = [[] for _ in range(nodes+2)]; spatial = [[] for _ in range(nodes)]
    def arc(u,v,b,c):
        e = [v,b,c,len(adj[v])]; r = [u,0,-c,len(adj[u])]
        adj[u].append(e); adj[v].append(r); return e,r
    q = min(len(starts),len(jobs))
    if q == 0: return {}
    for v in grid.V:
        i = grid.idx[v]
        for u in grid.G[v]:
            j = grid.idx[u]
            e,r = arc(i,j,q,1 if edge_cost is None else edge_cost(v,u))
            spatial[i].append((j,r))
    supply = [(i, grid.idx[v], arc(s,grid.idx[v],1,0)[1]) for i,v in starts.items()]
    sinks = [[] for _ in range(nodes)]
    for job in jobs:
        j = grid.idx[job.pickup]; sinks[j].append((job.task_id,arc(j,f,1,0)[1]))
    pot = [0]*(nodes+2)
    for _ in range(q):
        d = [inf]*(nodes+2); d[s]=0; par=[None]*(nodes+2); heap=[(0,s)]
        while heap:
            c,u=heappop(heap)
            if c != d[u]: continue
            for e in adj[u]:
                v,b,w,r=e; h=c+w+pot[u]-pot[v]
                if b and h < d[v]:
                    d[v]=h; par[v]=(u,e); heappush(heap,(h,v))
        assert par[f] is not None
        for i,v in enumerate(d):
            if v < inf: pot[i]+=v
        v=f
        while v != s:
            u,e=par[v]; e[1]-=1; adj[v][e[3]][1]+=1; v=u
    result={}
    for i,v,used in supply:
        if not used[1]: continue
        path=[grid.V[v]]
        while True:
            served = next(((tid,r) for tid,r in sinks[v] if r[1]),None)
            if served:
                tid,r=served; r[1]-=1; result[i]=(tid,tuple(path)); break
            u,r=next((u,r) for u,r in spatial[v] if r[1]); r[1]-=1; v=u; path.append(grid.V[v]); assert len(path)<=nodes
    assert len(result)==q
    return result


def reservations(plans, t, exclude=()):
    nv=set(); ne=set(); tails={}; last={}
    for a,p in enumerate(plans):
        if a in exclude: continue
        for j,v in enumerate(p):
            z=t+j; nv.add((v,z)); last[v]=max(last.get(v,-1),z)
            if j: ne.add((v,p[j-1],z))
        tails[p[-1]]=min(t+len(p)-1,tails.get(p[-1],inf))
    return nv,ne,tails,last


def astar(grid, start, t, goals, book, *, park=True, toll=None, preferred=(), end_time=None):
    """Ordered-waypoint A*, waits, vertex and anti-swap reservations, held tails."""
    nv,ne,tails,last=book; goals=tuple(goals); reverse=bool(end_time == -1)
    if (start,t) in nv or t >= tails.get(start,inf) or (park and goals[-1] in tails): return None
    horizon = max(t, max(last.values(),default=t))+2*len(grid.V)+len(goals)*len(grid.V) if not reverse else t-2*len(grid.V)
    step = -1 if reverse else 1
    htail = [0]*len(goals)
    for i in range(len(goals)-2,-1,-1): htail[i]=htail[i+1]+grid.dist[goals[i+1]][goals[i]]
    def advance(k,v):
        while k<len(goals) and v==goals[k]: k+=1
        return k
    def heur(k,v): return grid.dist[goals[k]][v]+htail[k] if k<len(goals) else 0
    pref=set(preferred); k=advance(0,start)
    root=(start,t,k); ds={root:0.}; parent={root:None}; heap=[(heur(k,start),0.,0,root)]; seq=0
    while heap:
        _,g,_,state=heappop(heap)
        if ds[state]!=g: continue
        v,z,k=state
        if k==len(goals) and v==goals[-1] and (not park or (v not in tails and z>=last.get(v,-1))):
            path=[]
            while state is not None: path.append(state[0]); state=parent[state]
            return tuple(reversed(path))
        if z==horizon: continue
        nz=z+step
        for u in (*grid.G[v],v):
            if (u,nz) in nv or nz>=tails.get(u,inf) or ((v,u,nz) if not reverse else (u,v,z)) in ne: continue
            nk=advance(k,u); st=(u,nz,nk)
            h=g+1+(min(.9,toll(u,nz)) if toll else 0)+(0.04 if pref and u not in pref else 0)
            if h<ds.get(st,inf)-1e-10:
                ds[st]=h; parent[st]=state; seq+=1; heappush(heap,(h+heur(nk,u),h,seq,st))
    return None


def overwritten(dummy, start, book):
    nv,ne,tails,_=book
    return any((v,start-j) in nv or start-j>=tails.get(v,inf) or
               (j and (v,dummy[j-1],start-j+1) in ne) for j,v in enumerate(dummy))


def gate(scores, slacks, theta):
    return bool(scores and min(scores)>theta and min(slacks)>0)


def abs_regret(best,second): return second - best

def rel_regret(best,second): return second/best if best else (inf if second else 1.)


class Token:
    def __init__(self,grid,alpha,theta=None,normalized=False,width=26.):
        self.grid=grid; self.alpha=alpha; self.theta=theta; self.norm=normalized; self.width=width
        self.dead={}; self.dummy={}; self.count=Counter()

    def deadlines(self,t,plans,jobs,available):
        book=reservations(plans,t)
        for j in available:
            z=int(np.floor(jobs[j].due_tick+1e-9)); job=jobs[j]
            prev=self.dummy.get(j)
            if j in self.dead and prev is not None and not overwritten(prev,z,book): continue
            # Retry after a token change, not after an identical book.
            if prev is None and self.dummy.get((j,'failed'))==tuple(plans): continue
            path=astar(self.grid,job.dropoff,z,(job.pickup,),book,park=False,end_time=-1)
            if path is None:
                self.count['dummy_infeasible_static_fallback']+=1
                self.dummy[j,'failed']=tuple(plans)
                length=self.grid.dist[job.pickup][job.dropoff]
            else: length=len(path)-1
            self.dummy[j]=path; self.dead[j]=job.due_tick-length

    def fallback(self,t,plans,i,jobs,available):
        self.count['token_fallback']+=1
        v=plans[i][0]; book=reservations(plans,t,(i,)); nv,_,tails,last=book
        if v in self.grid.ends and v not in {jobs[j].dropoff for j in available} and v not in tails and v not in last:
            return (v,)
        for park in sorted(self.grid.parking,key=lambda p:self.grid.dist[p][v]):
            if park not in tails:
                path=astar(self.grid,v,t,(park,),book)
                if path is not None: return path
        return None

    def score(self,d,h):
        return self.alpha*d/(self.width if self.norm else 1)+(1-self.alpha)*h/(self.grid.hbar if self.norm else 1)

    def turn(self,t,plans,routes,i,jobs,available,*,excluded=frozenset()):
        self.count['token_turns']+=1
        v=plans[i][0]; ends={p[-1] for k,p in enumerate(plans) if i!=k}
        assign={route[0]:k for k,route in enumerate(routes) if route and route[0] in available}
        cand=[]
        for j in available:
            job=jobs[j]
            old=assign.get(j)
            other_ends={p[-1] for k,p in enumerate(plans) if k!=i and k!=old}
            if j in excluded or job.pickup in other_ends or job.dropoff in other_ends: continue
            d=self.dead[j]-t; h=self.grid.dist[job.pickup][v]; cand.append((self.score(d,h),j,d))
        cand.sort()
        if self.theta is not None and gate([s for s,j,d in cand],[d for s,j,d in cand],self.theta):
            self.count['deferrals']+=1; cand=[]
        elif self.theta is not None and cand and cand[0][0]>self.theta:
            self.count['urgency_overrides']+=1
        for _,j,_ in cand:
            job=jobs[j]; old=assign.get(j)
            # The old assignee's endpoint is the target delivery of this task. The
            # owner exemption is handled in step() by constructing a candidate view.
            path=astar(self.grid,v,t,(job.pickup,job.dropoff),reservations(plans,t,(i,) if old is None else (i,old)))
            if path is None:
                self.count['failed_path_candidates']+=1; continue
            if old is not None:
                if old==i or path.index(job.pickup)>=plans[old].index(job.pickup):
                    self.count['swap_rejected']+=1; continue
                snapshot=(plans.copy(),routes.copy())
                plans[old]=(plans[old][0],); routes[old]=()
                plans[i]=path; routes[i]=(j,)
                if self.turn(t,plans,routes,old,jobs,available,excluded=excluded|{j}):
                    self.count['swaps']+=1
                    return True
                plans[:],routes[:]=snapshot
                continue
            plans[i]=path; routes[i]=(j,); return True
        p=self.fallback(t,plans,i,jobs,available)
        if p is not None: plans[i]=p
        return p is not None

    def step(self,t,plans,routes,jobs,available,new):
        self.deadlines(t,plans,jobs,available)
        for i,route in enumerate(routes):
            if not route or route[0] not in available: continue
            cur=route[0]; v=plans[i][0]
            if not any(self.dead[j]<self.dead[cur] and self.grid.dist[jobs[j].pickup][v]<self.grid.dist[jobs[cur].pickup][v] for j in new): continue
            # Re-request a token, with the option to restore the old plan transactionally.
            p=plans[i]; plans[i]=(v,); routes[i]=()
            self.turn(t,plans,routes,i,jobs,available)
            if not routes[i]: plans[i]=p; routes[i]=route
            else: self.count['switch_events']+=int(routes[i]!=route)
            self.deadlines(t,plans,jobs,available)
        queue=deque(i for i,p in enumerate(plans) if len(p)==1 and not routes[i]);
        while queue:
            i=queue.popleft()
            if routes[i] or len(plans[i])!=1: continue
            self.turn(t,plans,routes,i,jobs,available)
            self.deadlines(t,plans,jobs,available)


def routecost(route, completions, jobs,grid):
    return sum(c - (jobs[j].release + grid.dist[jobs[j].dropoff][jobs[j].pickup]) for j,c in zip(route,completions))


class Regret:
    """Chen IV A–C, relative regret Eq. 16, capacity-one insertion, full heap refresh."""
    def __init__(self,grid): self.grid=grid; self.count=Counter()

    def step(self,t,plans,routes,jobs,available,new,loaded):
        grid=self.grid; pending=set(available)-{j for r in routes for j in r}
        while pending:
            order=[]
            for j in sorted(pending):
                values=[]
                for i,p in enumerate(plans):
                    r=routes[i]; book=reservations(plans,t,(i,)); old=self.completions(t,p,r,jobs,loaded[i]);
                    base=routecost(r,old,jobs,grid)
                    def chain(r):
                        return tuple(g for k,task in enumerate(r) for g in ((jobs[task].dropoff,) if k==0 and loaded[i]==task else (jobs[task].pickup,jobs[task].dropoff)))
                    park=grid.parking[i]
                    choices=[]
                    for pos in range(int(loaded[i] is not None),len(r)+1):
                        rr=(*r[:pos],j,*r[pos:]); stops=chain(rr); start=p[0]; sc=0; T=t
                        for goal in stops:
                            T+=grid.dist[goal][start]; start=goal
                            sc+=T
                        cs=self.nominal(t,p[0],rr,jobs,loaded[i]); choices.append((routecost(rr,cs,jobs,grid),pos,rr,stops))
                    if not choices: continue
                    _,_,rr,stops=min(choices)
                    pp=astar(grid,p[0],t,(*stops,park),book)
                    if pp is None: continue
                    vv=routecost(rr,self.completions(t,pp,rr,jobs,loaded[i]),jobs,grid)
                    values.append((vv-base,i,vv,rr,pp))
                if not values: continue
                values.sort(); best=values[0]
                regret=(rel_regret(best[2],values[1][2]) if len(values)>1 else inf)
                order.append((-regret,j,best))
            if not order: self.count['no_feasible_insert']+=len(pending); break
            _,j,(_,i,_,r,p)=min(order); plans[i]=p; routes[i]=r; pending.remove(j); self.count['insertions']+=1

    def nominal(self,t,v,r,jobs,loaded):
        out=[]
        for k,j in enumerate(r):
            job=jobs[j]
            if k or j!=loaded: t+=self.grid.dist[job.pickup][v]; v=job.pickup
            t+=self.grid.dist[job.dropoff][v]; v=job.dropoff; out.append(t)
        return out

    @staticmethod
    def completions(t,p,r,jobs,loaded):
        u=0; out=[]
        for k,j in enumerate(r):
            if k or j!=loaded: u=p.index(jobs[j].pickup,u)
            u=p.index(jobs[j].dropoff,u); out.append(t+u)
        return out


def traffic_cost(guides):
    e=Counter((a,b) for p in guides for a,b in zip(p,p[1:])); n=Counter()
    for (a,b),k in e.items(): n[b]+=k
    return lambda u,v: 1+n[v]//2+e[u,v]*e[v,u]


def guide(grid,start,goal,cost):
    q=[(grid.dist[goal][start],0,start)]; d={start:0}; par={start:None}
    while q:
        _,g,v=heappop(q)
        if d[v]!=g: continue
        if v==goal:
            p=[]
            while v is not None: p.append(v); v=par[v]
            return tuple(reversed(p))
        for u in grid.G[v]:
            gg=g+cost(v,u)
            if gg<d.get(u,inf):
                d[u]=gg; par[u]=v; heappush(q,(gg+grid.dist[goal][u],gg,u))
    raise AssertionError('disconnected')


class Flow:
    def __init__(self,grid,n): self.grid=grid; self.guides={}; self.age=[0]*n; self.count=Counter()

    def step(self,t,plans,routes,jobs,available,new,loaded):
        grid=self.grid; starts={i:p[0] for i,p in enumerate(plans)}
        warm=set()
        if available:
            free={i:p for i,p in starts.items() if loaded[i] is None}
            costs=traffic_cost([self.guides.get(i,()) for i in starts if loaded[i] is not None])
            chosen=spatial_flow(grid,free,[jobs[j] for j in sorted(available)],costs)
            for i in free:
                if i in chosen: j,p=chosen[i]; routes[i]=(j,); self.guides[i]=p; warm.add(i)
                else: routes[i]=(); self.guides.pop(i,None)
            self.count['spatial_flows']+=1
        goals={}; scores={}
        for i,v in starts.items():
            goal=(jobs[routes[i][0]].dropoff if loaded[i] is not None else jobs[routes[i][0]].pickup) if routes[i] else grid.parking[i]
            old=self.guides.get(i,())
            if not old or old[-1]!=goal or (i==t%len(starts) and i not in warm):
                old=guide(grid,v,goal,traffic_cost([p for a,p in self.guides.items() if a!=i])); self.count['guide_replans']+=1
            self.guides[i]=old; goals[i]=goal
            scores[i]=tuple(reversed(old))
            self.age[i]=(self.age[i]+1 if v!=goal else 0)
        # Priority inheritance / backtracking. Progress along guide has priority;
        # if displaced, distance to guide then goal breaks ties.
        owners={v:i for i,v in starts.items()}; assigned={}; taken=set()
        def visit(i):
            v=starts[i]; sc=scores[i]; goal=goals[i]
            def key(u):
                dp,dg=min((grid.dist[p][u],l) for l,p in enumerate(sc))
                return (dp,dg,grid.idx[u])
            for u in sorted((*grid.G[v],v),key=key):
                j=owners.get(u)
                if u in taken or (j in assigned and j!=i and assigned[j]==v): continue
                assigned[i]=u; taken.add(u)
                if j is None or j in assigned or visit(j): return True
                taken.remove(u); del assigned[i]
            assigned[i]=v; taken.add(v); return False
        for i in sorted(starts,key=lambda i:(-self.age[i],i)):
            if i not in assigned: visit(i)
        for i,v in starts.items(): plans[i]=(v,assigned[i])


class Meso:
    def __init__(self,grid,continuous,arm):
        self.grid=grid; self.model=core.MesoTEFlow(core.Geometry(grid.G,grid.chokes),arm,continuous=continuous)
        self.count=Counter(); self.continuous=continuous

    def step(self,t,now,plans,routes,jobs,available,new,loaded,clock):
        live=[i for i,r in enumerate(routes) if not r or (loaded[i] is None and self.grid.dist[jobs[r[0]].pickup][plans[i][0]]>1)]
        if not live or not available or (t%2 and not new and all(routes[i] for i in live)): return
        tasks=[jobs[j] for j in sorted(available-set(r[0] for i,r in enumerate(routes) if r and i not in live))]
        if not tasks: return
        # Meso prices use second slots, then a stable map from batch index to the
        # predicted one-second suffix (no future random clocks in the planner).
        ti=int(np.floor(now)); self.model.online.advance(now)
        agents=[core.Agent(str(i),plans[i][0],routes[i][0] if routes[i] else None) for i in live]
        claims=[(str(i),p[k],ti+k,1.) for i,p in enumerate(plans) if i not in live for k in range(1,min(len(p),core.P.forecast+1))]
        decision=self.model.match(ti,agents,tasks,frozenset(),claims,len(plans))
        for i in live:
            j=decision.matching[str(i)]; old=routes[i][0] if routes[i] else None
            if j is None or j==old: continue  # no destructive reset on failed install
            if any(q==j for k,r in enumerate(routes) if k!=i for q in r):
                self.count['transactional_conflicts']+=1; continue
            job=jobs[j]; p=plans[i]; pref=self.model.preferences.get(str(i)); toll=decision.prices.get(str(i))
            pp=astar(self.grid,p[0],t,(job.pickup,job.dropoff),reservations(plans,t,(i,)),
                     toll=(lambda v,z: toll.get((v,ti+z-t))) if toll else None,
                     preferred=(*pref[1],*pref[2]) if pref else ())
            if pp is None: self.count['failed_plan_installs']+=1; continue
            plans[i]=pp; routes[i]=(j,)
            self.model.online.track_leg(str(i),j,core.PICK,now,max(1.,self.grid.dist[job.pickup][p[0]]))
        for i in live:
            if not routes[i] and len(plans[i])==1 and plans[i][0] in self.grid.stations:
                book=reservations(plans,t,(i,))
                for goal in sorted(self.grid.parking,key=lambda v:self.grid.dist[v][plans[i][0]]):
                    p=astar(self.grid,plans[i][0],t,(goal,),book)
                    if p is not None: plans[i]=p; break
        self.count['matching_epochs']+=1


def trace_case(seed,variant,continuous):
    grid=Grid(variant); rng=np.random.default_rng(np.random.SeedSequence([seed,variant,37]))
    release=0; jobs={}
    m=22 if variant<2 else 30
    lo,hi=(12,38) if variant<2 else (15,41)
    for j in range(m):
        if j and j%3==0: release+=int(rng.integers(3,7))
        top=[p for p in grid.stations if p[1]<0]; bottom=[p for p in grid.stations if p[1]>0]
        a=top[int(rng.integers(len(top)))]; b=bottom[int(rng.integers(len(bottom)))];
        if rng.random()<.5: a,b=b,a
        jobs[j]=Job(j,a,b,release,release+int(rng.integers(lo,hi+1)))
    z=np.ones(115)
    if continuous:
        sig=.25 if variant<2 else .65
        z=np.clip(rng.lognormal(-sig**2/2,sig,len(z)),.35,3.25)
    return grid,jobs,np.r_[0.,np.cumsum(z)],hi-lo


def episode(seed,variant,continuous,arm,alpha=.5,theta=.5):
    grid,jobs,C,width=trace_case(seed,variant,continuous); n=4 if variant<2 else 5
    plans=[(p,) for p in grid.parking[:n]]; routes=[() for _ in plans]; loaded=[None]*n
    if arm in ('D_TPTS_Verbatim','DAD_Theta_Verbatim','DTPTS_Normalized_Open'):
        alg=Token(grid,alpha,theta if arm=='DAD_Theta_Verbatim' else None,arm!='D_TPTS_Verbatim',width)
    elif arm=='FlowBased_Verbatim': alg=Flow(grid,n)
    elif arm=='RMCA_Verbatim': alg=Regret(grid)
    else: alg=Meso(grid,continuous,arm)
    released=set(); done={}; ts=[]; bad=0; blocked=0; batch_moves=0; last_progress=0
    pickup_count=0
    for t in range(len(C)-1):
        now=float(C[t]); new={j for j in jobs if j not in released and jobs[j].release<=now}; released.update(new)
        if len(done)==len(jobs): break
        av=released-set(done)-set(loaded); start=perf_counter_ns(); oldplans=plans.copy(); oldroutes=routes.copy()
        # Token/RMCA use batch-coordinate deadlines, via causally available nominal
        # clock extrapolation. Formula is exact in the discrete domain.
        if isinstance(alg,Token):
            lookup={j:Job(j,a.pickup,a.dropoff,a.release,a.due_tick-now+t) for j,a in jobs.items()} if continuous else jobs
            if continuous and t and abs(C[t]-C[t-1]-1)>1e-10:
                alg.dead.clear(); alg.dummy.clear()
            alg.step(t,plans,routes,lookup,av,new)
        elif isinstance(alg,Regret):
            alg.step(t,plans,routes,jobs,av,new,loaded)
        elif isinstance(alg,Flow): alg.step(t,plans,routes,jobs,av,new,loaded)
        else: alg.step(t,now,plans,routes,jobs,av,new,loaded,C)
        def feasible(p):
            where=[x[0] for x in p]; nxt=[x[min(len(x)-1,1)] for x in p]
            return (len(set(nxt))==n and all(u==v or u in grid.G[v] for v,u in zip(where,nxt)) and
                    not any(nxt[i]==where[k] and nxt[k]==where[i] for i in range(n) for k in range(i)))
        if not feasible(plans):
            blocked+=1; plans=oldplans; routes=oldroutes
        # Never execute unsafe moves; an invariant failure stops verification.
        bad+=int(not feasible(plans)); assert feasible(plans)
        ts.append((perf_counter_ns()-start)/1e6)
        for i,p in enumerate(plans):
            v=p[0]; npos=p[min(1,len(p)-1)]
            if routes[i] and loaded[i] is None and v==jobs[routes[i][0]].pickup:
                j=routes[i][0]; assert j not in loaded and j not in done
                loaded[i]=j; pickup_count+=1; last_progress=t
                if isinstance(alg,Meso):
                    alg.model.online.finish_leg(str(i),j,core.PICK,now)
                    alg.model.online.track_leg(str(i),j,core.DROP,now,max(1.,grid.dist[jobs[j].dropoff][v]))
            if len(p)>1: plans[i]=p[1:]
            if npos!=v: batch_moves+=1; last_progress=t
            if routes[i] and loaded[i] is None and npos==jobs[routes[i][0]].pickup:
                j=routes[i][0]; assert j not in loaded and j not in done
                loaded[i]=j; pickup_count+=1; last_progress=t+1
                if isinstance(alg,Meso):
                    alg.model.online.finish_leg(str(i),j,core.PICK,C[t+1])
                    alg.model.online.track_leg(str(i),j,core.DROP,C[t+1],max(1.,grid.dist[jobs[j].dropoff][npos]))
            if loaded[i] is not None and npos==jobs[loaded[i]].dropoff:
                j=loaded[i]; assert j==routes[i][0] and j not in done
                done[j]=float(C[t+1]); routes[i]=routes[i][1:]; loaded[i]=None; last_progress=t+1
                if isinstance(alg,Meso): alg.model.online.finish_leg(str(i),j,core.DROP,C[t+1])
    H=float(C[-1]); den=len(jobs)
    return dict(seed=seed,variant=variant,continuous=continuous,arm=arm,
                ontime=100*sum(c<=jobs[j].due_tick for j,c in done.items())/den,
                throughput=60*len(done)/H,tardiness=sum(max(0,done.get(j,H)-jobs[j].due_tick) for j in jobs)/den,
                complete=len(done),jobs=den,unfinished=den-len(done),pickups=pickup_count,
                safety_breaches=bad,rejected_batches=blocked,tail_no_progress_batches=max(0,len(C)-1-last_progress) if len(done)<den else 0,
                mean_ms=float(np.mean(ts)),p99_ms=float(np.quantile(ts,.99)),counts=dict(alg.count),moves=batch_moves)
