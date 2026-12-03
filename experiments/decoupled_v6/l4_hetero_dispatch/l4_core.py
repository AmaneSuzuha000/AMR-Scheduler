"""Kitting/dispatch simulator; only the transport contract crosses the layer boundary."""
from dataclasses import dataclass
from time import perf_counter_ns

import numpy as np
from scipy.optimize import linear_sum_assignment

from kitting import ForkJoinFourBranch, jensen_audit
from transport_interface import (Agent, quote, DeterministicShortestPathBackend,
                                 StochasticTravelTimeBackend, TimeVaryingCongestionBackend)

TICK = 10
HORIZON = 72
RELEASE = 53
MIX = ((.16, .29, .55), (.62, .23, .15), (.08, .18, .74))
COMPAT = np.array([[[1,1,1],[0,1,1],[0,0,1]],
                   [[1,1,1],[1,1,0],[0,1,1]],
                   [[1,0,1],[0,1,1],[0,0,1]]], bool)
MATRICES = ('Strict Nested', 'Partial Overlap', 'Asymmetric Specialized')
BACKENDS = ('Deterministic', 'Stochastic', 'Congestion')
REGIMES = ('Steady', 'Surge', 'Mix Shift')
METHODS = ('Nearest_Compat', 'EDF_Compat', 'Analytical_Scarcity_OR', 'Counterfactual_DFL',
           'RL_LVFA', 'RL_NNVFA', 'RL_LPFA', 'RL_NNPFA', 'ModelBased_Scenario_Rollout',
           'Hindsight_Lookahead_Oracle')


def graph():
    a = np.full((8,8), np.inf)
    c = np.full_like(a, -1, dtype=int)
    for i in range(8):
        for j,w in [((i+1)%8, 7+(i%3)), ((i-1)%8, 8+(i%3)), ((i+4)%8, 14+(i%2))]:
            a[i,j] = w
            c[i,j] = min(i,j) % 3
    return a,c


def fabric(backend, n):
    a,c = graph()
    if backend == 0:
        return DeterministicShortestPathBackend(a)
    if backend == 1:
        return StochasticTravelTimeBackend(a)
    return TimeVaryingCongestionBackend(a,c,np.full(3, max(3,n/2)))


@dataclass
class Instance:
    tasks: np.ndarray   # release, class (H/M/L), pickup, destination, due, kit, branch
    plugin: ForkJoinFourBranch
    noise: np.ndarray   # task-keyed transit and dwell innovations for both legs
    kind: np.ndarray
    speed: np.ndarray
    initial: np.ndarray
    compatible: np.ndarray
    horizon: int = HORIZON

    @property
    def n(self):
        return len(self.kind)


def fleet(rng, n, heterogeneous):
    kinds = np.concatenate([np.arange(3), np.repeat(np.arange(3), [round(.14*(n-3)), round(.33*(n-3)), 0]),
                            np.full(n-3-round(.14*(n-3))-round(.33*(n-3)),2)])
    speed = np.array([1.24,1.02,.94])[kinds] if heterogeneous else np.ones(n)
    initial = rng.integers(0,8,n)
    return kinds, speed, initial


def generate(seed, regime, heterogeneous, matrix, n=8, small=False):
    rng = np.random.default_rng([seed, 63])
    kinds, speed, initial = fleet(np.random.default_rng([seed, 71]), n, heterogeneous)
    comp = COMPAT[matrix] if heterogeneous else np.ones((3,3),bool)
    tasks, release, due, branches = [], [], [], []
    def kit(t, high=False):
        k = len(release)
        delay = rng.integers(0,4,4) + np.array([2,0,1,0])
        if high and rng.random() < .55:
            delay += rng.integers(0,6,4)
        classes = [0,1,2,int(rng.choice(3,p=MIX[1 if high else 0]))]
        d = min(70, t + int(rng.integers(13,23)))
        release.append(t); due.append(d); branches.append(list(range(len(tasks),len(tasks)+4)))
        dest = int(rng.choice([0,4]))
        for b in range(4):
            origin = (dest + (1,3,5,7)[b]) % 8
            tasks.append([t+delay[b],classes[b],origin,dest,d-2,k,b])
    def single(t, mix):
        c = int(rng.choice(3,p=mix)); o = int(rng.integers(8)); d = (o+int(rng.integers(1,8)))%8
        tasks.append([t,c,o,d,min(70,t+int(rng.integers(5,13))),-1,-1])
    if small:
        kit(0)
        for j in range(n-4):
            single(1+j//2,MIX[j%3])
        horizon = 32
    else:
        kit(0)
        for t in range(RELEASE):
            pulse = 16 <= t < 40
            stress = regime != 0 and pulse
            kit_rate = (.12 if not stress else (.45 if regime==1 else .26)) * n/8
            solo_rate = (.26 if not stress else (.80 if regime==1 else .55)) * n/8
            mix = MIX[(1 if t<29 else 2) if regime==2 and pulse else 0]
            for _ in range(rng.poisson(kit_rate)):
                kit(t, regime==2 and pulse)
            for _ in range(rng.poisson(solo_rate)):
                single(t,mix)
        horizon = HORIZON
    noise = rng.standard_normal((len(tasks),2,2))
    # Common shocks within kit induce positive correlation of stochastic travel innovations.
    x = np.asarray(tasks,dtype=int)
    km = x[:,5] >= 0
    noise[km] = .8*noise[km] + .6*rng.standard_normal((len(release),2,2))[x[km,5]]
    return Instance(x,ForkJoinFourBranch(release,due,branches,None if small else max(1,round(n/12))),
                    noise,kinds,speed,initial,comp,horizon)


def match(scores, feasible):
    """One private-scale or interchangeable dummy per robot; masked real edges never win."""
    nr,nc = scores.shape
    obj = np.zeros((nr,nc+nr))
    obj[:,:nc] = np.where(feasible, scores, 1e8)
    r,c = linear_sum_assignment(obj)
    ok = (c<nc)
    result = np.full(nr,-1,dtype=int)
    result[r[ok]] = c[ok]
    return result


def selected(x, a, default=0.):
    shape = (len(a),) + x.shape[2:]
    out = np.zeros(shape) + default
    i = np.flatnonzero(a>=0)
    out[i] = x[i,a[i]]
    return out


class Episode:
    def __init__(self, inst, transport):
        self.i = inst
        self.T = transport
        self.agents = np.array([Agent(j,s) for j,s in enumerate(inst.speed)], dtype=object)
        self.loc = inst.initial.copy()
        self.free = np.zeros(inst.n,int)
        self.pred_free = np.zeros(inst.n,int)
        self.task = np.full(inst.n,-1,int)
        self.c = np.full(len(inst.tasks),np.inf)
        self.pred_c = self.c.copy()
        self.started = self.c.copy()
        if hasattr(transport,'reset_episode'):
            transport.reset_episode(inst.n)
        self.forecast_error = np.zeros(3)
        self.low_heavy_busy = self.heavy_busy = 0
        self.heavy_pending_ticks = self.idle_while_heavy_pending = 0
        self.invalid = 0
        self.latency_ms = []
        self.action_ticks = 0
        self.deferred_ticks = 0
        self.flow_ticks = 0.

    def q(self,r,o,d,t):
        if hasattr(self.T,'batch'):
            return self.T.batch(self.i.speed[r], o,d,t*TICK)
        return quote(self.T,self.agents[r],o,d,t*TICK)

    def forecast_update(self,t):
        if t and t%6==0 and t<=RELEASE:
            x=self.i.tasks
            cnt=np.bincount(x[(x[:,0]>=t-6)&(x[:,0]<t),1],minlength=3)
            # Compare the nominal scenario-intensity prior (available before the bin)
            # to realized counts in the closed window. This is not the paper's TPP score.
            scale=min(3,self.i.n/8)
            rate=6*scale*(.78*np.array([.69,.20,.11])+.76*np.array([.09,.21,.70])+
                          .58*np.array([.31,.34,.35]))/3
            self.forecast_error *= .65
            self.forecast_error += .35*np.maximum(rate-cnt,0)/rate

    def context(self,t):
        i=self.i
        pending = np.flatnonzero((i.tasks[:,0]<=t) & ~np.isfinite(self.started))
        robots = np.flatnonzero(self.free<=t)
        if not len(pending) or not len(robots):
            return None
        rr = robots[:,None]
        x = i.tasks[pending]
        o,d = x[:,2],x[:,3]
        if hasattr(self.T,'observe_active'):
            self.T.observe_active(self.free>t)
        eta1,cost1,f1 = self.q(rr,self.loc[rr],o,t)
        eta2,cost2,f2 = self.q(rr,o,d,t+(np.where(f1,eta1,0.)+2.)/TICK)
        feasible = f1 & f2 & i.compatible[i.kind[rr],x[:,1]]
        # Undefined non-edges never enter score regressions.
        duration = np.maximum(1,np.ceil(np.where(feasible,eta1+eta2+4.,0)/TICK)).astype(int)
        path_price = np.where(feasible,cost1+cost2,0)/TICK
        wait = t-x[:,0]
        slack = x[:,4]-t
        congest_cost = path_price - np.where(feasible,eta1+eta2,0)/TICK
        base = .9*duration + .5*congest_cost + .7*np.maximum(duration-slack,0) - 8 - .26*np.minimum(wait,28) - .35*np.clip(9-slack,0,16)
        counts = np.bincount(x[:,1],minlength=3)
        capability = i.compatible[i.kind]
        # Remaining equivalent trucks over a short deterministic availability window.
        avail = np.where(self.free<=t,t,np.maximum(t+1,self.pred_free))
        soon = np.clip(1-(avail-t)/7,0,1)
        cap = soon @ capability
        pressure = np.maximum(0,(counts+np.array([.7,.8,1.0])*i.n/8)/(1+cap))
        # Finite difference of sum_c (positive shortage)^2. Protect more exclusive demand,
        # including Medium in the asymmetric matrix. Row contributions approximate joint pressure.
        exclusivity = capability.sum(axis=0)
        higher = np.arange(3)[:,None] < x[:,1]
        rel = higher[None,:,:] * capability[robots,:,None] * (exclusivity[:,None] < exclusivity[x[:,1]])[None,:,:]
        loss = duration[:,None,:]/(4*(1+cap[None,:,None]))
        scarcity = np.minimum(16, 8*np.sum(rel*((pressure[None,:,None]+loss)**2-pressure[None,:,None]**2),axis=1))
        if len(i.plugin.branches):
            nominal = i.plugin.release[:,None] + np.array([3,2,2,2]) - t
            observed = i.tasks[i.plugin.branches,0]<=t
            offsets = np.where(observed,0,np.maximum(nominal,1))
            pp = np.where(self.c<=t,self.c,self.pred_c)[i.plugin.branches]-t
            # Unreleased siblings contribute a nominal class, not their future sampled mark.
            nominal_pressure=np.r_[pressure, np.asarray(MIX[0])@pressure]
            class_index=np.where(observed,i.tasks[i.plugin.branches,1],[0,1,2,3])
            proj = np.where(np.isfinite(pp),pp,offsets+4+.35*nominal_pressure[class_index])
            marginal = i.plugin.marginal(pending,i.tasks[:,5],i.tasks[:,6],proj,duration)
            is_kit = x[:,5]>=0
            joined_count = np.sum(self.c[i.plugin.branches]<=t,axis=1)[np.maximum(0,x[:,5])]*is_kit
        else:
            marginal = np.zeros_like(duration); joined_count = np.zeros(len(x))
        kit_v = .65*marginal * (1+.18*joined_count) * (1+.35*(slack<8))
        return Context(self,t,robots,pending,feasible,duration,base,scarcity,kit_v,eta1,
                       path_price,pressure,avail,wait,slack,joined_count)

    def commit(self,z,a):
        rr = np.flatnonzero(a>=0)
        robots = z.robots[rr]; cols = a[rr]; j = z.pending[cols]
        if not len(j):
            self.deferred_ticks += int(np.any(z.feasible))
            return
        i,t = self.i,z.t
        x = i.tasks[j]; o,d = x[:,2],x[:,3]
        valid = ((self.free[robots]<=t) & (x[:,0]<=t) & ~np.isfinite(self.started[j]) & z.feasible[rr,cols])
        self.invalid += int(np.count_nonzero(~valid) + len(j)-len(np.unique(j)))
        assert valid.all() and len(np.unique(j))==len(j)
        noise = i.noise[j]
        old = self.loc[robots]
        if hasattr(self.T,'realized'):
            leg1 = self.T.realized(i.speed[robots],old,o,t*TICK,noise[:,0,0],noise[:,0,1])
            leg2 = self.T.realized(i.speed[robots],o,d,t*TICK+leg1+2.,noise[:,1,0],noise[:,1,1])
            dur = np.maximum(1,np.ceil((leg1+leg2+4.)/TICK)).astype(int)
        else:
            dur = z.duration[rr,cols]
        if hasattr(self.T,'on_dispatch'):
            self.T.on_dispatch(robots,old,o,d)
        self.free[robots] = self.c[j] = t+dur
        self.pred_free[robots] = self.pred_c[j] = t+z.duration[rr,cols]
        self.started[j] = t; self.loc[robots] = d; self.task[robots] = j
        self.action_ticks += 1

    def accounting(self,t):
        x = self.i.tasks
        pending_h = (x[:,0]<=t) & (x[:,1]==0) & ~np.isfinite(self.started)
        working = (self.free>t)
        h = (self.i.kind==0) & working
        self.heavy_busy += int(h.sum())
        if np.any(pending_h):
            self.heavy_pending_ticks += 1
            self.low_heavy_busy += int(np.count_nonzero(h & (x[np.maximum(0,self.task),1]!=0)))
            self.idle_while_heavy_pending += int(np.count_nonzero((self.i.kind==0) & ~working))
        active = (x[:,0]<=t)&(self.c>t)
        tard = (x[:,4]<=t)&active
        c = self.c[self.i.plugin.branches]
        partial = (c<=t).sum(axis=1)
        k_tard = (self.i.plugin.due<=t) & (partial<4)
        overload = int(np.count_nonzero(tard)) + int(np.count_nonzero(k_tard))
        loss = (active.sum() + 1.3*overload + .45*np.count_nonzero((partial>0)&(partial<4)))/self.i.n
        self.flow_ticks += loss
        return -float(loss)

    def metrics(self,seed):
        i,h = self.i,self.i.horizon
        returns,join,start,end = i.plugin.schedule(self.c)
        due = i.plugin.due <= h
        done = end<=h
        assert np.all(i.tasks[:,0]<h) and np.all(due)
        audit = jensen_audit(returns,i.plugin.release,start,h,TICK,seed)
        heavy_class = not np.all(i.compatible)
        heavy_defined = heavy_class and self.heavy_busy>0
        # Right-censored tardiness counts all matured kits, including unfinished ones.
        return dict(throughput=int(done.sum()), on_time_pp=100*np.mean(end[due]<=i.plugin.due[due]),
                    tardiness_s=TICK*np.maximum(np.minimum(end[due],h)-i.plugin.due[due],0).mean(),
                    kitting_wait_s=audit.get('wait_s'), heavy_misallocation_pp=100*self.low_heavy_busy/self.heavy_busy if heavy_defined else None,
                    released_kits=len(end), unfinished_kits=int((~done).sum()), joined_by_cutoff=int((join<=h).sum()),
                    task_completed=int(np.count_nonzero(self.c<=h)), background_completed=int(np.count_nonzero((i.tasks[:,5]<0)&(self.c<=h))),
                    heavy_busy_ticks=self.heavy_busy if heavy_class else None,
                    heavy_misallocated_ticks=self.low_heavy_busy if heavy_class else None,
                    heavy_backlog_ticks=self.heavy_pending_ticks if heavy_class else None,
                    idle_heavy_during_backlog_ticks=self.idle_while_heavy_pending if heavy_class else None,
                    feasibility_violations=self.invalid, action_ticks=self.action_ticks, defer_all_ticks=self.deferred_ticks,
                    mean_dense_cost=self.flow_ticks/h, jensen=audit, decisions=len(self.latency_ms),
                    p95_latency_ms=float(np.percentile(self.latency_ms,95)))


@dataclass
class Context:
    ep: Episode
    t: int
    robots: np.ndarray
    pending: np.ndarray
    feasible: np.ndarray
    duration: np.ndarray
    base: np.ndarray
    scarcity: np.ndarray
    kit_value: np.ndarray
    first_leg: np.ndarray
    path_price: np.ndarray
    pressure: np.ndarray
    avail: np.ndarray
    age: np.ndarray
    slack: np.ndarray
    joined_count: np.ndarray

    def scores(self):
        age = np.minimum(self.age,30)
        return (np.where(self.feasible,self.first_leg,0)/TICK - 20 - .05*age,
                .5*self.duration + .95*np.clip(self.slack,-20,25) - 30 - .15*age,
                self.base+self.scarcity-self.kit_value)

    def features(self, post=False):
        ep = self.ep
        x = ep.i.tasks[self.pending]
        nr,nc = self.duration.shape
        def broad(v): return np.broadcast_to(v,(nr,nc))
        hd = (x[:,1]==0)
        md = (x[:,1]==1)
        heavy = (ep.i.kind[self.robots,None]==0) & (not ep.i.compatible.all())
        f = (broad(1.), self.duration/6, self.path_price/6, broad(self.age/15),
             broad(np.clip(self.slack,-25,25)/15), self.scarcity/8, self.kit_value/3,
             broad(hd),broad(md),broad(heavy), broad(x[:,5]>=0),broad(self.joined_count/3),
             broad(min(3,nc/ep.i.n)),broad(min(3,self.pressure[0])),
             broad(nr/ep.i.n), broad(self.t/ep.i.horizon),
             broad((x[:,3]%4)/3), broad((ep.loc[self.robots,None]%4)/3))
        if post:
            # Counterfactual row-local postdecision state: robot availability and terminal node,
            # locally attributed residual demand and committed branch progress. Additive across rows.
            edge = np.stack((broad(1.),self.duration/6,broad(x[:,3]/7),self.scarcity/8,
                             -broad(hd.astype(float)),-broad(md.astype(float)),-broad((~hd&~md).astype(float)),self.kit_value/3,
                             broad(-self.joined_count/3),self.base/10,broad(nc/ep.i.n),
                             broad(self.pressure[0]),broad(heavy),broad(self.t/ep.i.horizon)),axis=-1)
            idle = np.column_stack((np.zeros((nr,2)), ep.loc[self.robots]/7,np.zeros((nr,7)),
                                    np.broadcast_to([nc/ep.i.n,self.pressure[0]],(nr,2)),
                                    heavy[:,0],np.full(nr,self.t/ep.i.horizon)))
            return np.clip(edge,-5,5),np.clip(idle,-5,5)
        edge = np.clip(np.stack(f,axis=-1),-5,5)
        return edge,np.zeros((nr,edge.shape[-1]))

    def candidates(self):
        near,edf,scar = self.scores()
        matrices = (scar,edf, self.base+2.2*self.scarcity-self.kit_value+2.7,
                    self.base-.1*self.scarcity-2.4*self.kit_value, near)
        out = []
        for costs in matrices:
            a = match(costs,self.feasible)
            if not any(np.array_equal(a,b) for b in out):
                out.append(a)
        a = np.full(len(self.robots),-1,int)
        if not any(np.array_equal(a,b) for b in out):
            out.append(a)
        return out


def aggregate_action(edge,idle,a):
    return (idle + selected(edge-idle[:,None,:],a)).mean(axis=0)
