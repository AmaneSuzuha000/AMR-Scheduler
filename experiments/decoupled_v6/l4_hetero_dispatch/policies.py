"""Feasible joint rollouts and DEV-only structured DFL / approximate RL training."""
from dataclasses import dataclass

import numpy as np
from scipy.special import softmax

from l4_core import Episode, RELEASE, TICK, aggregate_action, fabric, generate, match, selected

DEPTH = 6


def scenarios(z, hindsight=False):
    """Independent forecast stream keyed by seed/t; only hindsight reads the realized suffix."""
    ep,t=z.ep,z.t
    if hindsight:
        rows = ep.i.tasks
        ids = np.flatnonzero((rows[:,0]>t)&(rows[:,0]<=t+DEPTH))
        ids = ids[np.lexsort((rows[ids,4],rows[ids,0]))][:16]
        return [(rows[ids],np.ones(len(ids)),np.zeros(len(ids)),ids)]
    if t>=RELEASE:
        rows=np.empty((0,7),int)
        return [(rows,np.empty(0),np.empty(0),np.empty(0,int))]
    rng = np.random.default_rng([ep.scenario_seed,t,411])
    out=[]
    # Fixed stress mixture: each member draws a timed, marked future, with common samples across actions.
    scale = min(3,ep.i.n/8)
    for mix,rate,delay in (([.69,.20,.11],.78,0),([.09,.21,.70],.76,0),([.31,.34,.35],.58,2)):
        n = min(14,rng.poisson(rate*DEPTH*scale))
        release = t + rng.integers(1,DEPTH+1,n)
        keep = release<RELEASE
        c = rng.choice(3,n,p=mix)
        o = rng.integers(0,8,n); d = (o+rng.integers(1,8,n))%8
        dd = release + rng.integers(5,12,n)
        shift = delay*rng.binomial(1,.60,n)
        rows = np.column_stack((release+shift,c,o,d,dd,np.full(n,-1),np.full(n,-1)))[keep]
        order = np.lexsort((rows[:,4],rows[:,0]))
        out.append((rows[order],np.ones(len(rows)),shift[keep][order],np.full(len(rows),-1,int)))
    return out


def assess(z, actions, *, hindsight=False, adapt=True, nofuture=False):
    """Short append-rollout: a common horizon of arrivals, then terminal resolution.

    Already-observed jobs get weight one; predicted jobs get context confidence.
    Confidence also controls how much speculative work can penalize the score;
    the same weighted loss applies across all evaluated actions.
    """
    ep,t=z.ep,z.t
    inst=ep.i
    nr=inst.n
    nalt=len(actions)
    shape=(nalt,nr)
    avail=np.broadcast_to(z.avail,shape).copy()
    loc=np.broadcast_to(ep.loc,shape).copy()
    known=inst.tasks[z.pending]
    priority=np.lexsort((z.pending,known[:,4]))
    considered=priority[:min(14,len(priority))]
    missed=np.ones((nalt,len(known)),bool)
    committed=np.full((nalt,len(known)),np.nan)
    for k,a in enumerate(actions):
        rows=np.flatnonzero(a>=0); j=a[rows]; r=z.robots[rows]
        avail[k,r]=t+z.duration[rows,j]; loc[k,r]=known[j,3]
        missed[k,j]=False; committed[k,j]=avail[k,r]
    task_loss=lambda completion,r,d: .45*(completion-r) + 1.20*np.maximum(completion-d,0)
    direct = np.nansum(task_loss(committed,known[:,0],known[:,4]),axis=1)
    unconsidered=np.setdiff1d(np.arange(len(known)),considered,assume_unique=True)
    if len(unconsidered):
        xs=known[unconsidered]
        direct += (missed[:,unconsidered]*task_loss(t+8,xs[:,0],xs[:,4])).sum(axis=1)
    confidence = .15+.85*np.exp(-1.8*ep.forecast_error) if adapt else np.ones(3)
    future = scenarios(z,hindsight) if not nofuture else [(np.empty((0,7),int),np.empty(0),np.empty(0),np.empty(0,int))]
    # Active kit join costs on branches revealed or in sampled actual lookahead; if a sibling is
    # not in either set, reserve its causal nominal ETA rather than exposing its true delay.
    active = np.unique(known[known[:,5]>=0,5])
    siblings = inst.plugin.branches[active]
    active_map = {j:k for k,j in enumerate(active)}
    completed=np.where(ep.c[siblings]<=t,ep.c[siblings],ep.pred_c[siblings])
    fallback=np.maximum(t+4,inst.plugin.release[active,None]+np.array([7,6,6,6]))
    asof=np.where(np.isfinite(completed),completed,fallback)
    start_times=np.broadcast_to(asof,(nalt,*asof.shape)).copy()
    for j,row in enumerate(known):
        if row[5]>=0:
            k=active_map[row[5]]
            start_times[:,k,row[6]]=np.where(missed[:,j],start_times[:,k,row[6]],committed[:,j])
    totals=np.zeros(nalt)
    rr=np.arange(nr)[None,:]
    idx=np.arange(nalt)
    for scenario,weight,delay,_ in future:
        a2=avail.copy(); l2=loc.copy(); est=start_times.copy()
        loss=direct.copy()
        rows=np.concatenate((known[considered],scenario))
        times=np.r_[np.full(len(considered),t+1),np.maximum(t+1,scenario[:,0])]
        # Process in release order; overdue observed backlog first, then forecast at each epoch.
        ordering=np.lexsort((rows[:,4],times))
        for p in ordering:
            is_obs=p<len(considered)
            use=missed[:,considered[p]] if is_obs else np.ones(nalt,bool)
            if not np.any(use):
                continue
            r,k,o,d,dl,kit,b=rows[p]
            start=np.maximum(a2,times[p])
            q1,_,f1=ep.q(rr,l2,o,start)
            q2,_,f2=ep.q(rr,o,d,start+(np.where(f1,q1,0.)+2.)/TICK)
            feas=inst.compatible[inst.kind,k]&f1&f2
            extra=0 if is_obs else delay[p-len(considered)]
            end=np.where(feas,start+np.maximum(1,np.ceil((q1+q2+4.)/TICK))+extra,np.inf)
            best=np.argmin(end,axis=1)
            finish=end[idx,best]
            sched=use & np.isfinite(finish)
            a2[idx[sched],best[sched]]=finish[sched]
            l2[idx[sched],best[sched]]=d
            finish=np.where(np.isfinite(finish),finish,t+DEPTH+12)
            w=1. if is_obs or hindsight else confidence[k]*weight[p-len(considered)]
            loss += use*w*task_loss(finish,r,dl)
            if kit in active_map:
                pos=active_map[kit]
                est[:,pos,b]=np.where(use,finish,est[:,pos,b])
        if len(active):
            join=est.max(axis=2)+inst.plugin.assembly_ticks
            loss += np.sum(.7*task_loss(join,inst.plugin.release[active],inst.plugin.due[active]),axis=1)
        totals+=loss
    return totals/len(future)


@dataclass
class Learner:
    parameters: list

    @classmethod
    def create(cls, dim, neural, seed):
        rng=np.random.default_rng([2001,seed])
        if neural:
            return cls([rng.normal(0,.24,(dim,16)),np.zeros(16),rng.normal(0,.12,16),np.zeros(1)])
        return cls([np.zeros(dim),np.zeros(1)])

    def __call__(self,x):
        if len(self.parameters)==2:
            w,b=self.parameters
            return x@w+b[0]
        w,b,v,c=self.parameters
        return np.tanh(x@w+b)@v+c[0]

    def grad(self,x,g):
        if len(self.parameters)==2:
            return [x.T@g,np.array([g.sum()])]
        w,b,v,c=self.parameters
        h=np.tanh(x@w+b)
        inner=g[:,None]*(1-h*h)*v
        return [x.T@inner,inner.sum(axis=0),h.T@g,np.array([g.sum()])]

    def hashes_ready(self):
        return [v.tolist() for v in self.parameters]


class Adam:
    def __init__(self,model,lr):
        self.model=model; self.lr=lr; self.t=0
        self.m=[np.zeros_like(p) for p in model.parameters]; self.v=[p.copy() for p in self.m]

    def step(self,g):
        self.t+=1
        for w,m,v,d in zip(self.model.parameters,self.m,self.v,g):
            d=np.clip(d+.002*w,-5,5)
            m*=.9; m+=.1*d; v*=.999; v+=.001*d*d
            w-=self.lr*(m/(1-.9**self.t))/(np.sqrt(v/(1-.999**self.t))+1e-7)


def values(model,edge):
    return model(edge.reshape(-1,edge.shape[-1])).reshape(edge.shape[:-1])


def costs(z,models,method):
    if method in ('RL_LVFA','RL_NNVFA'):
        edge,idle=z.features(post=True); m=models[method]
        return z.base - 10*(values(m,edge)-m(idle)[:,None]).clip(-1.8,1.8)
    edge,idle=z.features()
    m=models[method]
    return z.base - 3.0*(values(m,edge)-m(idle)[:,None]).clip(-5,5)


def choose(z,method,models):
    if method=='Nearest_Compat':
        return match(z.scores()[0],z.feasible)
    if method=='EDF_Compat':
        return match(z.scores()[1],z.feasible)
    if method=='Analytical_Scarcity_OR':
        return match(z.scores()[2],z.feasible)
    if method=='OR_NoScarcity':
        return match(z.base-z.kit_value,z.feasible)
    if method=='OR_NoJoin':
        return match(z.base+z.scarcity,z.feasible)
    if method.startswith('ModelBased_') or method=='Hindsight_Lookahead_Oracle':
        actions=z.candidates()
        if len(actions)==1:
            return actions[0]
        score=assess(z,actions,hindsight=method=='Hindsight_Lookahead_Oracle',
                     adapt=method!='ModelBased_FixedWeight',nofuture=method=='ModelBased_NoFuture')
        return actions[int(np.argmin(score))]
    return match(costs(z,models,method),z.feasible)


def evaluate(inst,transport,seed,method,models,timing=True):
    from time import perf_counter_ns
    ep=Episode(inst,transport); ep.scenario_seed=seed
    for t in range(inst.horizon):
        before=perf_counter_ns()
        if method.startswith('ModelBased_'):
            ep.forecast_update(t)
        z=ep.context(t)
        if z is not None:
            a=choose(z,method,models)
            ep.latency_ms.append((perf_counter_ns()-before)*1e-6 if timing else 0.)
            ep.commit(z,a)
        ep.accounting(t)
    return ep


def cfg(seed,rep):
    # DEV deliberately excludes Mix Shift and Congestion; includes both training load levels.
    assert seed in range(2001,2011)
    n=7+(seed+rep)%4
    return generate(seed, (seed+rep)%2, (seed+rep)%5!=0,(seed+rep)%3,n), (seed//2+rep)%2


def train_dfl():
    data=[]
    for seed in range(2001,2011):
        for rep in range(2):
            i,b=cfg(seed,rep); ep=Episode(i,fabric(b,i.n)); ep.scenario_seed=seed
            for t in range(i.horizon):
                z=ep.context(t)
                if z is None:
                    continue
                actions=z.candidates()
                if len(actions)>1 and (t+seed)%3==0:
                    # Clone the analytical transport state. Change only this joint decision, then
                    # resolve known work and realized DEV suffix identically in the reference model.
                    label=assess(z,actions,hindsight=True)
                    edge,idle=z.features()
                    feats=np.array([aggregate_action(edge,idle,a) for a in actions])
                    prior=np.array([selected(z.base,a).mean() for a in actions])
                    regret=(label-label.min())/len(z.robots)
                    data.append((feats,prior,regret))
                ep.commit(z,actions[0])
    m=Learner.create(18,False,91); opt=Adam(m,.022)
    def loss():
        return float(np.mean([softmax(m(x)-p/3)@r for x,p,r in data]))
    pre=loss()
    for it in range(90):
        g=np.zeros(18)
        for x,p,r in data:
            prob=softmax(m(x)-p/3)
            g+= x.T@(prob*(r-prob@r))
        opt.step([g/len(data),np.zeros(1)])
    return m,dict(states=len(data),counterfactual_matchings=sum(len(s[1]) for s in data),
                  pre_expected_regret=pre,post_expected_regret=loss())


def discounted(rewards,discount=.91):
    out=np.zeros(len(rewards)+1)
    for k in reversed(range(len(rewards))):
        out[k]=rewards[k]+discount*out[k+1]
    return out


def train_rl(method):
    vfa=method in ('RL_LVFA','RL_NNVFA')
    neural=method in ('RL_NNVFA','RL_NNPFA')
    m=Learner.create(14 if vfa else 18,neural,188)
    opt=Adam(m,.012 if neural else .016)
    rng=np.random.default_rng([2002,808+int(vfa)])
    total=0; trace=[]
    for rep in range(4):
        samples=[]; ep_return=[]
        for seed in range(2001,2011):
            i,b=cfg(seed,rep); ep=Episode(i,fabric(b,i.n)); rewards=np.zeros(i.horizon); records=[]
            for t in range(i.horizon):
                z=ep.context(t)
                if z is not None and z.feasible.any():
                    edge,idle=z.features(post=vfa)
                    if vfa:
                        p=m(idle)[:,None]
                        score=z.base-10*(values(m,edge)-p).clip(-1.8,1.8)
                        explore=rng.gumbel(0,1.65,score.shape)
                        a=match(score-explore,z.feasible)
                        records.append((t, idle+selected(edge-idle[:,None,:],a),i.n))
                    else:
                        raw=values(m,edge)-m(idle)[:,None]
                        inferred=match(z.base-3*raw.clip(-5,5),z.feasible)
                        slate=z.candidates()
                        if not any(np.array_equal(inferred,a) for a in slate):
                            slate.append(inferred)
                        xs=[]; offsets=[]
                        for a in slate:
                            xs.append(idle+selected(edge-idle[:,None,:],a))
                            offsets.append(-selected(z.base,a).mean()/3)
                        xs=np.asarray(xs); offsets=np.asarray(offsets)
                        logits=m(xs.reshape(-1,xs.shape[-1])).reshape(xs.shape[:2]).mean(axis=1)+offsets
                        probs=softmax(logits)
                        ai=rng.choice(len(slate),p=probs); a=slate[ai]
                        records.append((t,xs,(ai,probs,offsets)))
                    ep.commit(z,a)
                rewards[t]=ep.accounting(t)
            rt=discounted(rewards); ep_return.append(rewards.mean())
            for t,x,action in records:
                # VFA uses only the realized continuation after the decision tick.
                if vfa:
                    samples.append((x,float(np.clip(rt[t+1]/16,-3,0))))
                else:
                    samples.append((x,action,float(rt[t]/12),t//12))
        total+=len(samples)
        if vfa:
            x=np.concatenate([s[0] for s in samples]); y=np.concatenate([np.full(len(a),b) for a,b in samples])
            initial=float(np.mean((m(x)-y)**2))
            for it in range(115):
                ix=rng.integers(0,len(y),160)
                opt.step(m.grad(x[ix],2*(m(x[ix])-y[ix])/len(ix)))
            trace.append(dict(round=rep,exploratory_mean_reward=np.mean(ep_return),
                              fit_mse_before=initial,fit_mse_after=float(np.mean((m(x)-y)**2))))
        else:
            mean={k:np.mean([s[2] for s in samples if s[3]==k]) for k in set(s[3] for s in samples)}
            # Store the behavior probabilities. Multiple off-policy passes over each fresh
            # on-policy batch use the exact likelihood ratio with a truncated score gradient.
            for _ in range(8):
                xx=[]; gg=[]
                for x,(ai,prob,offsets),reward,k in samples:
                    flat=x.reshape(-1,x.shape[-1]); xx.append(flat)
                    cur=softmax(m(flat).reshape(x.shape[:2]).mean(axis=1)+offsets)
                    ratio=cur[ai]/prob[ai]
                    adv=reward-mean[k]
                    weight=0. if (adv>0 and ratio>1.25) or (adv<0 and ratio<.8) else ratio*adv
                    g=cur.copy(); g[ai]-=1
                    gg.append(np.repeat(g,x.shape[1])*weight/x.shape[1])
                gx=m.grad(np.concatenate(xx),np.concatenate(gg)/len(samples))
                opt.step(gx)
            trace.append(dict(round=rep,exploratory_mean_reward=np.mean(ep_return),gradient_norm=np.linalg.norm(np.concatenate([g.ravel() for g in gx]))))
    return m,dict(transitions=total,trace=trace)


def train():
    results={}; diag={}
    for method in ('Counterfactual_DFL','RL_LVFA','RL_NNVFA','RL_LPFA','RL_NNPFA'):
        m,d = train_dfl() if method=='Counterfactual_DFL' else train_rl(method)
        for p in m.parameters:
            p.flags.writeable=False
        results[method]=m; diag[method]=d
    return results,diag
