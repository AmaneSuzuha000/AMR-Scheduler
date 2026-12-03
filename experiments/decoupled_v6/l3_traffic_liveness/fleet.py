"""Standalone lifelong grid MAPF and attention/PL policy. Native backend consumes int32 arrays."""
from time import perf_counter
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import shortest_path

W, H = 12, 4
NAMES = ('RL_RH_PP_K5','Random_Perm_K5','CongestionSorted_Det','Dynamic_DeadlineSlack_Priority','LocalSearch_Swap_K5')
BACKENDS = ('Orig_SIPP','EA_CPSIPP_NoCone')

class Factory:
    def __init__(self, seed, layout, n):
        rng=np.random.default_rng(seed+800*layout+17*n)
        if layout < 2:
            xs,ys=22,16
            cols=(0,4,9,14,19,21) if layout==0 else (0,3,7,12,18,21)
            rows=(0,2,5,8,11,14,15) if layout==0 else (0,3,6,9,12,15)
            cells=[(x,y) for x in range(xs) for y in range(ys) if x in cols or y in rows]
        else:
            xs,ys=22,12
            rows=(2,9) if layout==2 else (1,5,10)
            cells=[(x,y) for x in range(xs) for y in range(ys) if x<9 or x>=13 or y in rows]
        at={q:i for i,q in enumerate(cells)}; self.xy=np.asarray(cells); self.layout=layout
        self.M=len(cells)
        self.adj=np.array([[at.get((x+u,y+v),-1) for u,v in ((1,0),(0,1),(-1,0),(0,-1))] for x,y in cells],np.int32)
        a,b=np.where(self.adj>=0)
        self.dist=np.ascontiguousarray(shortest_path(csr_matrix((np.ones(len(a)),(a,self.adj[a,b])),shape=(self.M,self.M)),directed=False,unweighted=True),np.int32)
        assert (self.dist>=0).all()
        # Stable greedy hop for each (goal, cell); reference paths stop at goal.
        self.hop=np.tile(np.arange(self.M),(self.M,1))
        for j in range(4):
            v=self.adj[:,j]; mask=(v>=0)&(self.dist[:,v]+1==self.dist)
            self.hop=np.where(mask,v,self.hop)
        self.x0=rng.choice(self.M,n,replace=False).astype(np.int32)
        self.goals=np.zeros((n,300),np.int32); self.due=rng.integers(8,34,(n,300)).astype(np.int32)
        start=self.x0.copy()
        for k in range(self.goals.shape[1]):
            g=rng.integers(self.M,size=n).astype(np.int32)
            cross=(rng.random(n)<(.62 if layout>=2 else .18)); min_dist=4
            while True:
                bad=(self.dist[g,start]<min_dist)|(cross&((self.xy[g,0]<xs//2)==(self.xy[start,0]<xs//2)))
                if not bad.any():break
                g[bad]=rng.integers(self.M,size=bad.sum())
            self.goals[:,k]=g;start=g
        self.key_rng=seed+919*layout+71*n

    def features(self,x,g,t,age,slack):
        n=len(x); paths=np.empty((n,9),np.int32); paths[:,0]=x
        for j in range(1,9):paths[:,j]=self.hop[g,paths[:,j-1]]
        same=(paths[:,None,1:]==paths[None,:,1:])
        swap=(paths[:,None,1:]==paths[None,:,:-1])&(paths[:,None,:-1]==paths[None,:,1:])
        eye=np.eye(n,dtype=bool); fac=np.linspace(1.,.25,8)
        conflict=((same+2.*swap)*fac).sum(axis=2);conflict[eye]=0
        occupied=np.zeros(self.M,bool);occupied[x]=True
        # Soft temporal attention over own reference path, then spatial attention between agents.
        times=(same.sum(axis=1)-1+2*(swap.sum(axis=1)-(paths[:,1:]==paths[:,:-1]))
               +occupied[paths[:,1:]])
        tlog=.38*np.minimum(times,8)-.16*np.arange(8); ta=np.exp(tlog);ta/=ta.sum(axis=1,keepdims=True)
        smooth=(ta*times).sum(axis=1)
        near=self.dist[x[:,None],x[None,:]]
        logits=.54*np.minimum(conflict,7)-.19*near; A=np.exp(logits);A[eye]=0;A/=A.sum(axis=1,keepdims=True)
        degree=(self.adj[paths]>=0).sum(axis=2)
        base=np.column_stack((np.tanh(self.dist[g,x]/13),np.tanh(age/26),np.tanh(-slack/20),
                              np.tanh(smooth/3), (ta*(degree[:,1:]<=2)).sum(axis=1),
                              np.tanh(conflict.sum(axis=1)/10),occupied[paths[:,1]]))
        f=np.column_stack((base, A@base)); f-=f.mean(axis=0)
        paired=np.tanh(conflict/3)
        return f,paired,smooth

    def candidate(self,lib,backend,x,g,order):
        n=len(x); order=np.ascontiguousarray(order,np.int32)
        p=np.empty((n,W+1),np.int32);bad=np.empty(n,np.int32);work=np.zeros(1,np.int32)
        cost=lib.rh_plan(self.M,n,backend,self.adj,self.dist,x,g,order,p,bad,work)
        return cost,p,bad,int(work[0])

    def episode(self,lib,backend,arm,n_step,w,train_rng=None,opt=None):
        n=len(self.x0); ix=np.arange(n); x=self.x0.copy(); idx=np.zeros(n,int); stamp=np.zeros(n,int)
        rng=train_rng if train_rng is not None else np.random.default_rng(self.key_rng+backend*833)
        records=[]; latency=[]; values=[]; grads=[]
        for t in range(0,n_step,H):
            g=self.goals[ix,idx]; slack=self.due[ix,idx]-(t-stamp)-self.dist[g,x]
            start=perf_counter()
            f,c,smooth=self.features(x,g,t,t-stamp,slack)
            conflict=f[:,5]
            crowd=np.tanh(smooth/3)+.55*conflict
            distance=self.dist[g,x]/15; urgent=np.tanh(-slack/18); age=np.tanh((t-stamp)/20)
            best=None; planned=0; max_tests=1 if opt is not None else 5
            unique=set()
            gg=rng.gumbel(size=(max_tests,n)) if arm==0 else None
            for k in range(max_tests):
                if arm==0:
                    order,gradient=pl(f,c,w,rng,gg[k],opt is not None)
                elif arm==1: order=rng.permutation(n)
                elif arm==2:
                    score=(crowd, crowd+.46*distance, crowd-.46*distance, crowd+.54*age, crowd+.42*f[:,4]-.24*distance)[k]
                    order=np.lexsort((ix,-score))
                elif arm==3:
                    score=(urgent, urgent+.54*age, urgent+.55*crowd, urgent-.45*distance, urgent+.35*distance+.2*crowd)[k]
                    order=np.lexsort((ix,-score))
                else:
                    if k==0: order=np.lexsort((ix,-(crowd+.33*urgent)))
                    else:
                        order=best[4].copy()
                        if k%2: a,b=rng.choice(n,2,replace=False)
                        else:
                            a=int(rng.integers(n)); b=(a+int(rng.integers(1,max(2,n//5))))%n
                        order[a],order[b]=order[b],order[a]
                candidate_key=order.astype(np.int32).tobytes()
                while candidate_key in unique:
                    if arm==0:
                        order,gradient=pl(f,c,w,rng,rng.gumbel(size=n),False)
                    elif arm==1:
                        order=rng.permutation(n)
                    else:
                        # Resolve duplicates without spending planner calls. Deterministic families only try local adjacent perturbations.
                        if arm==4:
                            order=best[4].copy(); a,b=rng.choice(n,2,replace=False);order[a],order[b]=order[b],order[a]
                        else:
                            original=order
                            for j in range(n-1):
                                order=original.copy();order[j],order[j+1]=order[j+1],order[j]
                                if order.astype(np.int32).tobytes() not in unique:break
                    candidate_key=order.astype(np.int32).tobytes()
                assert np.array_equal(np.sort(order),ix)
                unique.add(candidate_key)
                cost,p,bad,work=self.candidate(lib,backend,x,g,order); planned+=work
                if best is None or cost<best[0]:best=(cost,p,bad,k,order)
            latency.append((perf_counter()-start)*1000)
            cost,p,bad,k,order=best
            # Independent execution audit of committed prefix, including legal moves, vertex and reverse edge conflicts.
            violations=0; complete=0; ontime=0; still=np.zeros(n,bool); next_pos=p[:,H].copy(); active_goal=g.copy()
            for j in range(1,H+1):
                old,new=p[:,j-1],p[:,j]; moving=old!=new
                violations+=n-len(np.unique(new)); violations+=int(np.sum(moving&~np.any(self.adj[old]==new[:,None],axis=1)))
                links=set(zip(old[moving].tolist(),new[moving].tolist()));violations+=sum((b,a) in links for a,b in links)//2
                done=~still&(new==g); complete+=int(done.sum());still|=done
                ontime+=int((done&(t+j-stamp<=self.due[ix,idx])).sum()); stamp[done]=t+j
            assert violations==0
            idx[still]+=1
            # Score realised position against old queued two goals; on completion consume the first target.
            g1=self.goals[ix,idx];g2=self.goals[ix,idx+1]
            remaining=.5*(self.dist[g1,next_pos]+self.dist[g2,next_pos]); waiting=(p[:,:H+1]==x[:,None]).all(axis=1)
            reward=-float(np.mean(remaining+7*waiting+9*bad))/10
            if opt is not None:values.append(reward);grads.append(gradient)
            x=next_pos
            records.append((complete,ontime,int(bad.sum()),int(waiting.sum()),int(np.sum(np.diff(p[:,:H+1],axis=1)!=0)),violations,
                            max_tests,len(unique),planned,k,int(np.sum(remaining*2)),reward))
        if opt is not None:
            # REINFORCE all N-1 choices, K=1 train as JAIR; state-independent time baseline by (backend, layout, fleet, epoch).
            ret=0.; updates=[]
            for j in reversed(range(len(values))):
                ret=values[j]+.92*ret
                key=(backend,self.layout,n,j); b=opt.get(key,ret)
                opt[key]=.87*b+.13*ret; updates.append((ret-b)*grads[j])
            grad=np.mean(updates,axis=0)-.018*w
            w+=.24*np.clip(grad,-1.5,1.5)
        a=np.asarray(records)
        sums=a.sum(axis=0).tolist()
        return dict(completed=int(sums[0]),ontime=int(sums[1]),infeasible_agents=int(sums[2]),all_wait=int(sums[3]),moves=int(sums[4]),
                    safety_violations=int(sums[5]),candidate_calls=int(sums[6]),unique_candidates=int(sums[7]),sipp_expansions=int(sums[8]),
                    winner_hist=np.bincount(a[:,9].astype(int),minlength=5).tolist(),remaining_distance_sum=sums[10]/2,
                    mean_reward=float(a[:,11].mean()),stall_windows=int((a[:,4]==0).sum()),free_cells=self.M,
                    worst_censored_goal_age=int((n_step-stamp).max()),windows=len(a),decision_ms=latency)

def pl(f,c,w,rng,gumbel,gradient):
    n=len(f); ix=np.arange(n); base=f@w[:-1]
    left=np.ones(n,bool); order=np.empty(n,int); prefix=np.zeros(n); grad=np.zeros(len(w))
    # Each next-step categorical is over all unselected vehicles; rows of the conflict attention are updated with prefix choices.
    noise=gumbel if abs(w[-1])<1e-12 and not gradient else None
    if noise is not None:return np.argsort(-(base+noise),kind='stable'),grad
    for j in range(n):
        if j==n-1:order[j]=np.flatnonzero(left)[0];break
        z=prefix/max(1,j)**.5
        logits=base+w[-1]*z
        logits[~left]=-np.inf
        i=int(np.argmax(logits+(gumbel if j==0 else rng.gumbel(size=n))))
        if gradient:
            p=np.exp(logits-np.max(logits));p/=p.sum()
            grad[:-1]+=f[i]-p@f;grad[-1]+=z[i]-p@z
        order[j]=i;left[i]=False;prefix+=c[i]
    return order,grad/n**.5
