constexpr int features=12, actions=7, event_width=17, metric_count=36;
struct Decision {
    double t,reward;
    int action, remaining, option_count;
    std::array<double,features> x;
};
struct Selection {
    int mode, forced, mask;
    double epsilon;
    std::uint64_t rng;
    const double* weights;
    double uniform() {
        rng^=rng>>12; rng^=rng<<25; rng^=rng>>27;
        return double((rng*2685821657736338717ULL)>>11)*0x1p-53;
    }
    int choose(const std::array<double,features>& x,int n,int rule) {
        if (mode==0) return 0;
        if (mode==1) { const int a=forced%n; forced/=n; return a; }
        if (mode==2) return rule;
        if (epsilon>0 && uniform()<epsilon) return int(uniform()*n);
        int best=0;
        double value=-1e30;
        for (int a=0;a<n;++a) {
            double score=0;
            for (int k=0;k<features;++k) score+=x[k]*weights[a*features+k];
            if (score>value) { value=score; best=a; }
        }
        return best;
    }
};
struct Dock {
    enum Phase {queued, approach, final, service, backoff, settle, pullout, exit, gone};
    std::array<Phase,max_agents> phase{};
    std::array<double,max_agents> until{}, retry_from{}, first_service{}, ready_wait{};
    std::array<int,max_agents> attempts{};
    std::array<bool,max_agents> success{}, precision{};
    int owner=-1;
    Dock() { retry_from.fill(-1); first_service.fill(-1); }
};
struct Intent { V goal; double limit; bool reverse; double heading; };
Intent docking_intent(const Dock& d,int i,const World& w, State s) {
    const double x=w.dock_x,y=w.dock_y;
    const double limit=spec[w.type[i]].v;
    switch (d.phase[i]) {
        case Dock::approach: return {{x-1.26,y},limit,false,0};
        case Dock::final: return {{x,y},d.precision[i]?.27:.47,false,0};
        case Dock::backoff: return {{x-.77,y},.29,true,0};
        case Dock::pullout: return {{x-1.60,y},.43,true,0};
        case Dock::exit: return {{x-1.60,y+3.12},.71,false,pi/2};
        default: return {s.p,0,false,s.q};
    }
}
bool line_visible(V a,V b,const World& w,bool transparent) {
    if (mag(a-b)>5.8) return false;
    if (!transparent) for (const auto& wall:w.walls) if (intersects({a,b},wall)) return false;
    return true;
}
State intruder(const World& w,double t) {
    return {{w.init[w.n_fleet].p.x,w.init[w.n_fleet].p.y+(t-w.intruder_start)*w.intruder_speed},
            pi/2,w.intruder_speed,0};
}
bool intruding(const World& w,double t) {
    return w.n>w.n_fleet && t>=w.intruder_start &&
           intruder(w,t).p.y<=w.goals[w.n_fleet].y+1e-10;
}
struct Clearance { double exact=1e30, lower=1e30; bool hit=false, ambiguous=false; };
Clearance swept(State a,Command ua,Spec fa,State b,Command ub,Spec fb,const Segment* wall,
                double t0,double t1,int depth) {
    const V al=a.p+travel(a,ua,t0), ar=a.p+travel(a,ua,t1);
    const V bl=b.p+travel(b,ub,t0), br=b.p+travel(b,ub,t1);
    const double r=fa.r+(wall?0:fb.r);
    const double exact=(wall?segment_distance({al,ar},*wall):relative_distance(al-bl,ar-br))-r;
    const double error=chord_error(a,ua,t1-t0)+(wall?0:chord_error(b,ub,t1-t0));
    if (exact>error) return {exact,exact-error,false,false};
    const auto point_gap=[&](double t) {
        const V p=a.p+travel(a,ua,t);
        return wall?mag(p-closest(p,*wall))-r:mag(p-b.p-travel(b,ub,t))-r;
    };
    if (std::min({point_gap(t0),point_gap((t0+t1)*.5),point_gap(t1)})<=0)
        return {exact,exact-error,true,false};
    if (depth==0) return {exact,exact-error,false,true};
    const double mid=.5*(t0+t1);
    const auto l=swept(a,ua,fa,b,ub,fb,wall,t0,mid,depth-1);
    const auto h=swept(a,ua,fa,b,ub,fb,wall,mid,t1,depth-1);
    return {std::min(l.exact,h.exact),std::min(l.lower,h.lower),l.hit||h.hit,l.ambiguous||h.ambiguous};
}
struct Metrics {
    double pair=1e30,wall=1e30,pair_lower=1e30,wall_lower=1e30,stall=0,deadlock=0,livelock=0,
        retry_s=0,queue_s=0,dock_s=0,acc_sq=0,yaw_delta_sq=0,reward=0,time=0,max_queue=0,
        retry_censored_s=0,search_delta_v=0,search_delta_w=0,control_distance=0,failed_error_xy=0,failed_error_yaw=0;
    int completed=0,success=0,tries=0,fail=0,recovered=0,aborted=0,contacts=0,wall_hits=0,pair_hits=0,
        unresolved=0,infeasible=0,commands=0,changed=0,filtered=0,starved=0;
    int first_a=-1,first_b=-1;
    double first_contact=-1;
};
void audit(const World& w,const States& states,const Commands& u,const std::array<bool,max_agents>& live,
           double t,Metrics& m) {
    for (int k=0;k<5;++k) {
        const double tl=k*sub,tr=(k+1)*sub;
        for (int i=0;i<w.n;++i) if (live[i]) {
            const bool intr=i>=w.n_fleet;
            const double a=intr?std::max(tl,w.intruder_start-t):tl;
            const double b=intr?std::min(tr,w.intruder_start+(w.goals[i].y-w.init[i].p.y)/w.intruder_speed-t):tr;
            if (a>b) continue;
            const Spec f=spec[w.type[i]];
            for (int j=i+1;j<w.n;++j) if (live[j]) {
                const bool external=j>=w.n_fleet;
                const double l=external?std::max(a,w.intruder_start-t):a;
                const double r=external?std::min(b,w.intruder_start+(w.goals[j].y-w.init[j].p.y)/w.intruder_speed-t):b;
                if (l>r) continue;
                const auto c=swept(states[i],u[i],f,states[j],u[j],spec[w.type[j]],nullptr,l,r,9);
                m.pair=std::min(m.pair,c.exact); m.pair_lower=std::min(m.pair_lower,c.lower);
                m.unresolved+=int(c.ambiguous);
                if (c.hit) {
                    ++m.pair_hits; ++m.contacts;
                    if (m.first_contact<0) { m.first_contact=t+l; m.first_a=i; m.first_b=j; }
                }
            }
            for (size_t j=0;j<w.walls.size();++j) {
                const auto c=swept(states[i],u[i],f,{}, {},{},&w.walls[j],a,b,9);
                m.wall=std::min(m.wall,c.exact); m.wall_lower=std::min(m.wall_lower,c.lower);
                m.unresolved+=int(c.ambiguous);
                if (c.hit) {
                    ++m.wall_hits; ++m.contacts;
                    if (m.first_contact<0) { m.first_contact=t+a; m.first_a=i; m.first_b=-int(j)-1; }
                }
            }
        }
        if (m.contacts || m.unresolved) return;
    }
}

void rollout(const World& w,int controller,Selection policy,double* out,double* events,
             double* clocks,int32_t* counts) {
    Metrics m;
    Dock d;
    States states=w.init, measured=states;
    Commands executing{}, previous{};
    Visible executing_visible{};
    std::array<bool,max_agents> executing_infeasible{};
    int witness_visible=-1, witness_infeasible=-1, witness_external=-1;
    std::array<bool,max_agents> active{}, observed_active{};
    std::array<double,max_agents> slow{}, no_progress{}, progress_ref{};
    std::array<bool,max_agents> was_hold{}, starved{};
    std::array<V,max_agents> last_goal{};
    active.fill(true); observed_active=active;
    std::vector<Decision> log;
    int corridor_action=0, ci=0;
    if (w.scenario==0) {
        std::array<double,features> x{1,0,(w.width-2.4)*4,(mag(w.init[0].p)-mag(w.init[1].p)),
            spec[w.type[0]].v-spec[w.type[1]].v,w.init[0].p.y-w.init[1].p.y,0,0,0,0,0,0};
        const int rule=3;
        corridor_action=policy.choose(x,7,rule);
        log.push_back({0,0,corridor_action,2,7,x});
    }
    for (int k=0;k<w.steps;++k) {
        const double time=k*dt;
        std::chrono::steady_clock::time_point started;
        if (clocks) started=std::chrono::steady_clock::now();
        if (w.scenario==2) {
            if (d.owner<0) {
                std::vector<int> eligible;
                for (int i=0;i<w.n_fleet;++i) if (d.phase[i]==Dock::queued) eligible.push_back(i);
                if (!eligible.empty()) {
                    const V approach{w.dock_x-1.26,w.dock_y};
                    const auto dist=[&](int i) { return mag(approach-states[i].p); };
                    int shortest=0;
                    for (size_t j=1;j<eligible.size();++j)
                        if (dist(eligible[j])/spec[w.type[eligible[j]]].v<dist(eligible[shortest])/spec[w.type[eligible[shortest]]].v)
                            shortest=int(j);
                    const int n=int(eligible.size());
                    const int first=eligible.front(), last=eligible.back();
                    std::array<double,features> x{0,1,(w.width-2.4)*4,(dist(first)-dist(last))/3,
                        spec[w.type[first]].v-spec[w.type[last]].v,w.noise-1,n/3.,time/40.,
                        n>1?(dist(eligible[1])-dist(first))/3:0.,spec[w.type[first]].r,
                        spec[w.type[last]].r,double(m.fail)/3};
                    const int a=policy.choose(x,2*n,shortest+n);
                    log.push_back({time,m.reward,a,n,2*n,x});
                    d.owner=eligible[(policy.mask&4)?a%n:0];
                    d.phase[d.owner]=Dock::approach;
                    d.precision[d.owner]=(policy.mask&8) && a>=n;
                }
            }
            const int i=d.owner;
            if (i>=0) {
                const auto s=measured[i];
                const double x=w.dock_x,y=w.dock_y;
                switch (d.phase[i]) {
                    case Dock::approach: {
                        const double cone=std::abs(std::atan2(y-s.p.y,x-s.p.x));
                        if (mag(s.p-V{x-1.26,y})<.19 && cone<.22 && std::abs(wrap(s.q))<.22) d.phase[i]=Dock::final;
                        break;
                    }
                    case Dock::final:
                        if (std::abs(s.p.x-x)<.115 && std::abs(s.p.y-y)<.09 && std::abs(wrap(s.q))<.14 && std::abs(s.v)<.16) {
                            d.phase[i]=Dock::service;
                            const auto& draw=w.draws[i][d.attempts[i]];
                            const bool precision=d.precision[i] || d.attempts[i]>0;
                            const bool retry=d.attempts[i]>0;
                            const double sigma_xy=.031*w.noise*(precision?.77:1.)*(retry?.70:1.)*(1+.6*std::abs(s.w));
                            const double sigma_yaw=.058*w.noise*(precision?.78:1.)*(retry?.69:1.);
                            const double xy=mag(s.p-V{x,y}+V{draw[0],draw[1]}*sigma_xy);
                            const double yaw=std::abs(s.q+draw[2]*sigma_yaw);
                            const double p=clip(.032+(xy>.113?.64:0)+(yaw>.158?.55:0)+.034*(w.noise-1),.015,.97);
                            d.success[i]=draw[3]>=p;
                            d.until[i]=time+1.35+.58*draw[4]+.75*w.type[i]*.16+(precision?.37:0)+1.6*xy;
                            if (d.first_service[i]<0) d.first_service[i]=time;
                            ++d.attempts[i]; ++m.tries;
                            if (!d.success[i]) { m.failed_error_xy+=xy; m.failed_error_yaw+=yaw; }
                        }
                        break;
                    case Dock::service:
                        if (time>=d.until[i]) {
                            if (d.success[i]) {
                                ++m.success; m.dock_s+=time-d.first_service[i];
                                if (d.retry_from[i]>=0) { ++m.recovered; m.retry_s+=time-d.retry_from[i]; d.retry_from[i]=-1; }
                                d.phase[i]=Dock::pullout;
                            } else {
                                ++m.fail;
                                if (d.retry_from[i]<0) d.retry_from[i]=time;
                                if (d.attempts[i]<3) d.phase[i]=Dock::backoff;
                                else {
                                    ++m.aborted; m.retry_censored_s+=time-d.retry_from[i]; d.retry_from[i]=-1;
                                    d.phase[i]=Dock::pullout;
                                }
                            }
                        }
                        break;
                    case Dock::backoff:
                        if (mag(s.p-V{x-.77,y})<.13 && std::abs(s.v)<.15) {
                            d.phase[i]=Dock::settle; d.until[i]=time+.55+.25*d.attempts[i];
                        }
                        break;
                    case Dock::settle:
                        if (time>=d.until[i]) { d.precision[i]=true; d.phase[i]=Dock::final; }
                        break;
                    case Dock::pullout:
                        if (mag(s.p-V{x-1.60,y})<.16 && std::abs(s.v)<.16) d.phase[i]=Dock::exit;
                        break;
                    case Dock::exit:
                        if (s.p.y>=y+2.91) {
                            d.phase[i]=Dock::gone; active[i]=false; d.owner=-1;
                            if (d.success[i]) { ++m.completed; m.reward+=20; }
                        }
                        break;
                    default: break;
                }
            }
        } else {
            for (int i=0;i<w.n_fleet;++i) if (active[i] && mag(w.goals[i]-states[i].p)<.19) {
                active[i]=false; ++m.completed; m.reward+=20;
            }
        }
        m.time=time;
        if (std::none_of(active.begin(),active.begin()+w.n_fleet,[](bool a){return a;})) break;
        const double unfinished=w.n_fleet-m.completed;
        m.reward-=.065*unfinished*dt;
        Commands next{};
        Visible next_visible{};
        std::array<bool,max_agents> next_infeasible{};
        States apply{};
        const bool instant_observation=policy.mask&32;
        const double observation_time=time-(instant_observation?0.:dt);
        if (w.n>w.n_fleet) {
            measured[w.n_fleet]=intruder(w,std::max(0.,time-dt));
            states[w.n_fleet]=intruder(w,time);
        }
        const States& observed=instant_observation?states:measured;
        // A measurement arrives one tick old. Replay the previous actuator
        // command and the already queued command using their timestamps.
        for (int i=0;i<w.n_fleet;++i) {
            const auto estimate=k==0 ? measured[i] : advance(measured[i],previous[i]);
            apply[i]=advance(estimate,executing[i]);
        }
        if (w.n>w.n_fleet) apply[w.n_fleet]=intruder(w,time+dt);
        bool has_clock=false;
        std::array<bool,max_agents> navigating{};
        for (int i=0;i<w.n_fleet;++i) if (active[i]) {
            const State s=apply[i];
            const Spec f=spec[w.type[i]];
            View view{s,f,{},w.walls};
            for (int j=0;j<w.n;++j) if (j!=i) {
                const bool exterior=j>=w.n_fleet;
                const bool ready=exterior?intruding(w,observation_time):(instant_observation?active[j]:observed_active[j]);
                if (ready && line_visible(observed[i].p,observed[j].p,w,policy.mask&16)) {
                    view.other.push_back({apply[j],spec[w.type[j]],!exterior});
                    next_visible[i][j]=true;
                }
            }
            Intent intent=w.scenario==2 ? docking_intent(d,i,w,s) : Intent{w.goals[i],f.v,false,w.init[i].q};
            const bool hold=intent.limit==0;
            navigating[i]=!hold;
            Command ref=reference(s,f,intent.goal,intent.limit,intent.reverse,intent.heading);
            if (hold) ref={};
            Outcome base{};
            switch (controller) {
                case 0: base=adaptive(view,ref); break;
                case 1: base=orca(view,ref); break;
                case 2: base=endpoint_qp(view,ref,false,ref.w); break;
                case 3: base=endpoint_qp(view,ref,true,ref.w); break;
                case 4: base=mpc(view,intent.goal,ref); break;
            }
            Outcome actual=base;
            if (w.scenario==0 && corridor_action && !hold) {
                const int a=corridor_action;
                const double sign=i==0?1.:-1.;
                const double longitudinal=sign*(apply[1-i].p.x-s.p.x);
                const double enable=clip((longitudinal+1.45)/.80,0,1);
                const double clearance=clip((w.width-.13)/2-f.r-.06,.23,.62);
                const double lane=(a==4?-1.:1.)*sign*clearance;
                const V guide{s.p.x+1.02*sign,w.goals[i].y+lane*enable};
                const double w_lane=reference(s,f,guide,f.v,false,intent.heading).w;
                const double steer=(policy.mask&2)?clip(w_lane-ref.w,-.89,.89)*enable:0.;
                const bool priority_case=a==1 || a==2 || a==5 || a==6;
                const bool yield=(a==1 || a==5)?i==1:i==0;
                const double pace=(a>=5?.73:.35);
                const double speed=(policy.mask&1) && priority_case && yield && longitudinal>1.65 ?
                    -std::min(.67,std::max(0.,ref.v)*pace)*enable : 0.;
                const Command nominal{base.u.v+speed,base.u.w+steer};
                if (speed || steer) {
                    // The same solver, state and original trust region are used for both QPs.
                    actual=endpoint_qp(view,nominal,true,ref.w);
                    ++m.changed;
                    m.search_delta_v+=std::abs(speed); m.search_delta_w+=std::abs(steer);
                    if (std::hypot(actual.u.v-nominal.v,actual.u.w-nominal.w)>1e-7) ++m.filtered;
                    m.control_distance+=std::hypot(actual.u.v-base.u.v,actual.u.w-base.u.w);
                }
            }
            next[i]=actual.u;
            next_infeasible[i]=actual.infeasible;
            m.infeasible+=actual.infeasible;
            ++m.commands;
            has_clock=true;
            if (hold && d.phase[i]==Dock::queued && w.scenario==2) {
                d.ready_wait[i]+=dt; m.queue_s+=dt; m.max_queue=std::max(m.max_queue,d.ready_wait[i]);
                if (d.ready_wait[i]>18 && !starved[i]) { starved[i]=true; ++m.starved; }
            }
            if (hold) { slow[i]=0; no_progress[i]=0; was_hold[i]=true; }
            else {
                const double distance=mag(intent.goal-states[i].p);
                if (was_hold[i] || mag(intent.goal-last_goal[i])>1e-8 || k==0) {
                    no_progress[i]=0; progress_ref[i]=distance;
                } else if (distance<progress_ref[i]-.11) {
                    progress_ref[i]=distance; no_progress[i]=0;
                } else no_progress[i]+=dt;
                slow[i]=std::abs(states[i].v)<.075 ? slow[i]+dt : 0;
                if (slow[i]>=2) m.stall+=dt;
                if (no_progress[i]>=7 && std::abs(states[i].v)>=.075) m.livelock+=dt;
                last_goal[i]=intent.goal;
                was_hold[i]=false;
            }
        }
        if (clocks && has_clock) clocks[ci++]=std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-started).count();
        bool mutual=false;
        for (int i=0;i<w.n_fleet;++i) for (int j=i+1;j<w.n_fleet;++j)
            if (active[i] && active[j] && navigating[i] && navigating[j] && slow[i]>=4 && slow[j]>=4 &&
                    mag(states[i].p-states[j].p)<2.55) mutual=true;
        if (mutual) m.deadlock+=dt;
        States audit_states=states;
        Commands audit_u=executing;
        auto audit_live=active;
        if (w.n>w.n_fleet) {
            audit_states[w.n_fleet]=intruder(w,time);
            audit_u[w.n_fleet]={w.intruder_speed,0};
            audit_live[w.n_fleet]=intruding(w,time) || intruding(w,time+dt);
        }
        audit(w,audit_states,audit_u,audit_live,time,m);
        if (m.contacts || m.unresolved) {
            if (m.first_a>=0) {
                const bool pair=m.first_b>=0;
                const bool reciprocal=pair && m.first_b<w.n_fleet;
                witness_visible=pair ? int(executing_visible[m.first_a][m.first_b])+
                    (reciprocal?int(executing_visible[m.first_b][m.first_a]):0) : -1;
                witness_infeasible=int(executing_infeasible[m.first_a])+
                    (reciprocal?int(executing_infeasible[m.first_b]):0);
                witness_external=int(pair && !reciprocal);
            }
            m.reward-=65+.065*unfinished*(w.steps*dt-time-dt);
            m.time=time+dt;
            break;
        }
        measured=states; observed_active=active;
        for (int i=0;i<w.n_fleet;++i) if (active[i]) {
            const double a=(executing[i].v-states[i].v)/dt;
            const double yaw_step=(executing[i].w-states[i].w)/dt;
            m.acc_sq+=a*a; m.yaw_delta_sq+=yaw_step*yaw_step;
            states[i]=advance(states[i],executing[i]);
        }
        previous=executing; executing=next;
        executing_visible=next_visible; executing_infeasible=next_infeasible;
        m.time=time+dt;
    }
    for (int i=0;i<w.n_fleet;++i) if (d.retry_from[i]>=0) m.retry_censored_s+=m.time-d.retry_from[i];
    const double values[metric_count]={m.pair,m.wall,m.pair_lower,m.wall_lower,double(m.contacts),double(m.pair_hits),
        double(m.wall_hits),double(m.unresolved),m.stall,m.deadlock,m.livelock,m.queue_s,m.max_queue,double(m.starved),
        double(m.completed),double(m.success),double(m.tries),double(m.fail),double(m.recovered),double(m.aborted),
        m.retry_s,m.retry_censored_s,m.dock_s,m.acc_sq,m.yaw_delta_sq,m.time,m.reward,double(m.infeasible),
        double(m.commands),double(m.changed),double(m.filtered),m.search_delta_v,m.search_delta_w,m.control_distance,
        m.failed_error_xy,m.failed_error_yaw};
    std::copy(values,values+metric_count,out);
    out[36]=m.first_contact; out[37]=m.first_a; out[38]=m.first_b;
    out[39]=witness_visible; out[40]=witness_infeasible; out[41]=witness_external;
    counts[0]=ci; counts[1]=int(log.size());
    for (const auto& sample:log) {
        events[0]=sample.t; events[1]=sample.reward; events[2]=sample.action;
        events[3]=sample.remaining; events[4]=sample.option_count;
        std::copy(sample.x.begin(),sample.x.end(),events+5);
        events+=event_width;
    }
}
} // namespace

extern "C" __declspec(dllexport) void run_episode(const double* setup,int controller,int mode,int forced,int mask,
    double epsilon,std::uint64_t seed,const double* weights,double* metrics,double* events,double* times,int32_t* counts) {
    const auto world=load_world(setup);
    rollout(world,controller,{mode,forced,mask,epsilon,seed?seed:1,weights},metrics,events,times,counts);
}

extern "C" __declspec(dllexport) int check_kernel() {
    const Spec f=spec[0];
    const double tol=1e-9;
    const State left{{-1,0},0,8,0}, right{{1,0},pi,8,0};
    const auto hit=swept(left,{8,0},f,right,{8,0},f,nullptr,0,dt,8);
    const Segment wall{{0,-2},{0,2}};
    const auto wallhit=swept(left,{8,0},f,{}, {},{},&wall,0,dt,8);
    const auto clear=swept(State{{-1,0},0,0,0},{0,0},f,State{{1,0},0,0,0},{0,0},f,nullptr,0,dt,8);
    if (!hit.hit || !wallhit.hit || clear.hit || std::abs(clear.lower-(2-2*f.r))>tol) return 1;
    State s{{0,0},.41,.3,0};
    Command u{.39,.87};
    V fine{};
    for (int j=0;j<4096;++j) {
        const double t=dt*(j+.5)/4096;
        fine=fine+axis(s.q+t*u.w)*(s.v+(u.v-s.v)*t/dt)*(dt/4096);
    }
    const V secant=(travel(s,{u.v,u.w+.00001},dt)-travel(s,{u.v,u.w-.00001},dt))/.00002;
    if (mag(fine-travel(s,u,dt))>tol || mag(secant-yaw_derivative(s,u))>tol) return 2;
    const std::vector<Segment> no_walls;
    const Neighbor other{{{1.47,0},pi,.2,0},f,true};
    const State ego{{0,0},0,.3,0};
    const View view{ego,f,{other},no_walls};
    const auto a=endpoint_qp(view,{f.v,0},true,0);
    const auto b=endpoint_qp(view,a.u,true,0);
    if (a.infeasible || b.infeasible || std::hypot(a.u.v-b.u.v,a.u.w-b.u.w)>tol) return 3;
    const auto bound=bounds(ego,f);
    if (a.u.v<bound.lo-tol || a.u.v>bound.hi+tol || std::abs(a.u.w)>f.w) return 4;
    return 0;
}
