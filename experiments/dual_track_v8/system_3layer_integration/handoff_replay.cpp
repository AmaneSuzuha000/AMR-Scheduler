// Compiled after the instrumented copy of the frozen P04 kernel in the same TU.
// Its planner sees only the margin. The execution tape owns the delay samples.
API void handoff_replay(int seed, int margin, const int* delays, int samples, int64_t* m) {
    constexpr int N=120, Z=6, A=8, horizon=360, stop=3600;
    handoff_margin=margin;
    Network n{Z,2,14+margin};
    mt19937 rng(seed);
    for(int z=0;z<Z;z++) n.c[z]=4+int(rng()%3);
    for(int z=0;z<Z;z++) n.c[Z+z]=min(n.c[z],n.c[(z+1)%Z]);
    struct Drawn {int release,lane,first,last,delay;};
    array<Drawn,N*5> tape{};
    vector<vector<int>> arrivals(horizon);
    // Open-loop offered workload so each margin has identical offers, IDs and delays.
    for(int k=0;k<int(tape.size());k++) {
        int w=k%3?1:2, origin=rng()%Z, direction=rng()%100<24;
        int f=rng()%100<28?1+rng()%3:0, at_first=rng()%2;
        tape[k]={int(rng()%horizon),2*origin+direction,minn(w,0)+int(rng()%2)+at_first*f,
                 minn(w,1)+int(rng()%3)+(1-at_first)*f,delays[rng()%samples]};
        arrivals[tape[k].release].push_back(k);
    }
    array<deque<R>,P> queues;
    vector<R> active;
    Stock phys{};
    Control control;
    bool recovering=false, lock_prev=false;
    int pending=0;
    auto log_wait=[&](const R& r,int t) {
        ++m[0]; m[1]+=t-r.r>A+n.D*r.J+2*(n.D-1);
    };
    for(int t=0;t<=stop;t++) {
        if(t<horizon) for(int id:arrivals[t]) {
            auto d=tape[id]; R r; r.id=id; r.k=d.lane; r.w=id%3?1:2; r.r=t;
            for(int k=0;k<2*Z;k++) if(n.support(k)&n.support(r.k)) r.J+=queues[k].size();
            queues[r.k].push_back(r); ++pending;
        }
        active.erase(remove_if(active.begin(),active.end(),[&](const R& r) {
            if(r.pos==0||r.ready>t) return false;
            sub(phys[n.zone(r.k,1)],r.w); m[6]+=t<horizon; ++m[7]; return true;
        }),active.end());
        Stock edges{};
        Step due;
        for(int i=0;i<int(active.size());i++) {
            auto& r=active[i]; if(r.pos) continue;
            auto d=tape[r.id];
            if(t==r.a+d.first+margin&&r.ready>t) {
                ++m[3]; recovering=true; control=Control{};
            }
            if(r.ready<=t) due.push_back(i);
        }
        auto fire=[&](const Step& step) {
            if(!advance(n,phys,edges,active,step,0)) return false;
            for(int i:step) {
                auto& r=active[i]; r.v=t; r.ready=t+tape[r.id].last; ++m[2];
            }
            return true;
        };
        if(!due.empty()&&!fire(due)) {
            ++m[4]; recovering=true; control=Control{};
            for(int i:due) fire({i});
        }
        if(recovering&&active.empty()) recovering=false;
        if(recovering) {
            Step next;
            bool witness_exists=witness(n,active,next);
            bool locked=!witness_exists;
            // Structural lock requires a complete no-new-start search with no enabled batch.
            if(locked) {
                Drain check{n,active}; string state; for(auto& r:active) state.push_back(char(r.pos));
                vector<int> movable; for(int i=0;i<int(active.size());i++) if(!active[i].pos) movable.push_back(i);
                Step step; string after;
                auto enabled=[&](auto&& self,int j)->bool {
                    for(;j<int(movable.size());j++) {
                        step.push_back(movable[j]);
                        if(check.apply(state,phys,step,after)||self(self,j+1)) return true;
                        step.pop_back();
                    }
                    return false;
                };
                locked=movable.size()==active.size()&&!enabled(enabled,0);
            }
            m[5]+=locked&&!lock_prev; lock_prev=locked; m[8]+=recovering;
            if(witness_exists&&!next.empty()&&all_of(next.begin(),next.end(),[&](int i){return !active[i].pos&&active[i].ready<=t;}))
                fire(next);
        }
        if(!recovering) {
            Heads heads{}; for(int k=0;k<2*Z;k++) if(!queues[k].empty()) heads[k]=queues[k].front();
            Static unused{n};
            auto plan=escrow(GREEDY,n,heads,t,A,control,unused,active,nullptr);
            for(int k:plan.entry) if(k>=0) {
                auto r=queues[k].front(); queues[k].pop_front(); --pending;
                auto& stock=phys[n.zone(k,0)]; assert(fit(stock,n.c[n.zone(k,0)],r.w,dir(r)));
                add(stock,r.w,dir(r)); log_wait(r,t); r.a=r.v=t;
                r.ready=t+tape[r.id].first+tape[r.id].delay; active.push_back(r);
            }
            calendar_audit(n,active,phys,edges,heads,control,t,GREEDY);
        }
        if(t>=horizon&&!pending&&active.empty()) break;
    }
    for(auto& queue:queues) for(auto& r:queue) {
        ++m[9]; int wait=stop-r.r, bound=A+n.D*r.J+2*(n.D-1);
        if(wait>bound) log_wait(r,stop); else ++m[10];
    }
    m[11]=tape.size()-m[7];
    m[12]=tape.size();
    // Transfer-rate denominator excludes censored transfers whose window never expired.
    m[13]=m[2];
    for(auto& r:active) if(r.pos==0&&r.a+tape[r.id].first+margin<=stop) ++m[13];
    handoff_margin=0;
}
