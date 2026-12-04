// P05 v9. Scenes 1–5 preserve v2.0.0; the recurring junction follows below.
#include <algorithm>
#include <array>
#include <cmath>
#include <chrono>
#include <cstdint>
#include <limits>
#include <vector>

namespace {
constexpr double dt=.25, pi=3.141592653589793, skin=.07;
constexpr int max_agents=6;
struct V {
    double x=0, y=0;
    V operator+(V b) const { return {x+b.x,y+b.y}; }
    V operator-(V b) const { return {x-b.x,y-b.y}; }
    V operator*(double s) const { return {x*s,y*s}; }
    V operator/(double s) const { return *this*(1/s); }
};
double dot(V a,V b) { return a.x*b.x+a.y*b.y; }
double det(V a,V b) { return a.x*b.y-a.y*b.x; }
double mag(V a) { return std::sqrt(dot(a,a)); }
V unit(V a) { const double d=mag(a); return d>1e-10 ? a/d : V{1,0}; }
V perp(V a) { return {-a.y,a.x}; }
V axis(double q) { return {std::cos(q),std::sin(q)}; }
double wrap(double q) { return std::remainder(q,2*pi); }
double clip(double x,double a,double b) { return std::clamp(x,a,b); }
struct Segment { V a,b; };
V closest(V p,Segment s) {
    const V d=s.b-s.a;
    return s.a+d*clip(dot(p-s.a,d)/std::max(1e-20,dot(d,d)),0,1);
}
bool intersects(Segment a,Segment b) {
    const V d=a.b-a.a,e=b.b-b.a;
    const double den=det(d,e);
    if (std::abs(den)<1e-12) return false;
    const double u=det(b.a-a.a,e)/den,v=det(b.a-a.a,d)/den;
    return u>=0 && u<=1 && v>=0 && v<=1;
}
double segment_distance(Segment a,Segment b) {
    if (intersects(a,b)) return 0;
    return std::min({mag(a.a-closest(a.a,b)),mag(a.b-closest(a.b,b)),
                     mag(b.a-closest(b.a,a)),mag(b.b-closest(b.b,a))});
}
double relative_distance(V a,V b) { return mag(closest({}, {a,b})); }
struct Spec { double r,v,w,acc,brake,reverse; };
constexpr Spec spec[]={{.46,.91,1.06,.38,.62,.43},{.38,1.19,1.34,.56,.88,.48},
                       {.30,1.51,1.63,.76,1.12,.52},{.28,1.35,1.10,.64,.90,.40}};
struct State { V p; double q=0,v=0,w=0; };
struct Command { double v=0,w=0; };
struct Box { double lo,hi,w; };
Box bounds(State s,Spec f) {
    const double to_lo=s.v-(s.v>0?f.brake:f.acc)*dt;
    const double to_hi=s.v+(s.v<0?f.brake:f.acc)*dt;
    return {std::max(-f.reverse,s.v>0 && to_lo<0 ? std::min(0.,s.v-f.acc*dt):to_lo),
            std::min(f.v,s.v<0 && to_hi>0 ? std::max(0.,s.v+f.acc*dt):to_hi),f.w};
}
Command reachable(State s,Spec f,Command u) {
    const Box b=bounds(s,f);
    return {clip(u.v,b.lo,b.hi),clip(u.w,-b.w,b.w)};
}
V travel(State s,Command u,double t) {
    const double a=(u.v-s.v)/dt, z=u.w*t*.5, z2=z*z;
    const V e=axis(s.q+z);
    const double sinc=std::abs(z)<.001 ? 1-z2/6+z2*z2/120 : std::sin(z)/z;
    const double moment=std::abs(z)<.001 ? z*(1./3-z2/30+z2*z2/840) :
        (std::sin(z)-z*std::cos(z))/z2;
    return e*((s.v+.5*a*t)*t*sinc)+perp(e)*(.5*a*t*t*moment);
}
State advance(State s,Command u) {
    return {s.p+travel(s,u,dt),wrap(s.q+u.w*dt),u.v,u.w};
}
double chord_error(State s,Command u,double span) {
    const double curvature=std::abs(u.v-s.v)/dt+std::max(std::abs(s.v),std::abs(u.v))*std::abs(u.w);
    return curvature*span*span/8;
}

// Half-plane form n.x*x + n.y*y >= b. The bounded polygon is clipped exactly
// in 2D and the minimizer of squared Euclidean distance lies on a resulting edge.
struct Plane { V n; double b; };
using Polygon=std::vector<V>;
void cut(Polygon& poly,Plane h) {
    if (poly.empty()) return;
    Polygon out;
    out.reserve(poly.size()+1);
    V prev=poly.back();
    double a=dot(h.n,prev)-h.b;
    for (V cur:poly) {
        const double b=dot(h.n,cur)-h.b;
        if ((a>=-1e-11)!=(b>=-1e-11)) out.push_back(prev+(cur-prev)*clip(a/(a-b),0,1));
        if (b>=-1e-11) out.push_back(cur);
        prev=cur; a=b;
    }
    poly.swap(out);
}
V nearest(const Polygon& poly,V ref) {
    V best=poly.front();
    double cost=1e30;
    for (size_t k=0;k<poly.size();++k) {
        const V p=closest(ref,{poly[k],poly[(k+1)%poly.size()]});
        const double c=dot(p-ref,p-ref);
        if (c<cost) { cost=c; best=p; }
    }
    return best;
}
struct Outcome { Command u; bool infeasible=false; };
using States=std::array<State,max_agents>;
using Commands=std::array<Command,max_agents>;
using Visible=std::array<std::array<bool,max_agents>,max_agents>;
struct Neighbor { State s; Spec f; bool reciprocal; };
struct View {
    State self;
    Spec f;
    std::vector<Neighbor> other;
    const std::vector<Segment>& walls;
};
Command reference(State s,const Spec& f,V target,double limit,bool reverse,double align) {
    const V d=target-s.p;
    const double length=mag(d);
    const double bearing=length>1e-7?std::atan2(d.y,d.x):align;
    const double motion_angle=wrap(bearing+(reverse?pi:0)-s.q);
    const double error=length<.13 ? wrap(align-s.q) : motion_angle;
    const double speed=std::min(limit,1.65*length)*std::max(0.,std::cos(motion_angle)) *
        (std::abs(motion_angle)>1.1 ? 0. : 1.);
    return {(reverse?-1:1)*speed,clip(2.1*error,-f.w,f.w)};
}
Plane orca_plane(State s,Spec f,const Neighbor& o) {
    const V p=o.s.p-s.p, own=axis(s.q)*s.v;
    const V rel=own-axis(o.s.q)*o.s.v;
    const double distance2=dot(p,p), radius=f.r+o.f.r+skin;
    V edge{}, correction{};
    if (distance2>radius*radius) {
        constexpr double inv_h=1/2.25;
        const V delta=rel-p*inv_h;
        const double proj=dot(delta,p),len2=dot(delta,delta);
        if (proj<0 && proj*proj>radius*radius*len2) {
            const V n=unit(delta);
            edge={n.y,-n.x};
            correction=n*(radius*inv_h-std::sqrt(len2));
        } else {
            const double leg=std::sqrt(distance2-radius*radius);
            if (det(p,delta)>0) edge={(p.x*leg-p.y*radius)/distance2,(p.x*radius+p.y*leg)/distance2};
            else edge={-(p.x*leg+p.y*radius)/distance2,-(-p.x*radius+p.y*leg)/distance2};
            correction=edge*dot(rel,edge)-rel;
        }
    } else {
        const V delta=rel-p/dt, n=unit(delta);
        edge={n.y,-n.x};
        correction=n*(radius/dt-mag(delta));
    }
    const V n=perp(edge);
    const double share=o.reciprocal ? f.brake/(f.brake+o.f.brake) : 1.;
    return {n,dot(n,own+correction*share)};
}
Outcome orca(const View& v,Command ref) {
    const State s=v.self;
    const Spec f=v.f;
    Polygon allowed;
    for (int k=0;k<16;++k) allowed.push_back(axis(2*pi*k/16)*f.v);
    const V preferred=axis(s.q+ref.w*dt*.5)*ref.v;
    bool feasible=true;
    for (int k=0;k<16;++k)
        feasible=feasible && dot(axis(2*pi*(k+.5)/16),preferred)<=f.v*std::cos(pi/16)+1e-12;
    for (const auto& o:v.other) {
        if (mag(s.p-o.s.p)>5.) continue;
        const Plane h=orca_plane(s,f,o);
        feasible=feasible && dot(h.n,preferred)>=h.b;
        cut(allowed,h);
    }
    for (const auto& wall:v.walls) {
        const V p=s.p-closest(s.p,wall);
        const double d=mag(p);
        if (d>2.5) continue;
        const Plane h{unit(p),-(d-f.r-skin)/1.15};
        feasible=feasible && dot(h.n,preferred)>=h.b;
        cut(allowed,h);
    }
    if (allowed.empty()) return {reachable(s,f,{}),true};
    if (feasible) return {reachable(s,f,ref),false};
    const V candidate=nearest(allowed,preferred);
    const double speed=mag(candidate),sign=ref.v<0?-1.:1.;
    const double error=speed>1e-6 ? wrap(std::atan2(candidate.y,candidate.x)+(sign<0?pi:0)-s.q) : ref.w*dt;
    return {reachable(s,f,{sign*speed*std::max(0.,std::cos(error)),clip(error/dt,-f.w,f.w)}),false};
}
constexpr double proof_pad=.004, external_bound=1.15, sense_range=5.8;
constexpr Spec external_spec{.28,external_bound,0,0,0,0};
constexpr int horizon=5, plan_length=horizon+6;
using Live=std::array<bool,max_agents>;
using Plan=std::array<Commands,plan_length>;
struct World {
    int scene,n,steps;
    double width,dock_x,dock_y,noise,rail,entry_lo,entry_hi,entry,depart,speed,exit_y;
    States init{};
    std::array<V,max_agents> goals{};
    std::array<int,max_agents> types{};
    std::array<std::array<std::array<double,5>,3>,max_agents> draws{};
    std::vector<Segment> walls;
    bool crossing() const { return scene==1 || scene==4; }
    Spec type(int i) const { return spec[types[i]]; }
    State external(double t,int fault) const {
        const double v=(fault&1)?1.30*external_bound:speed;
        const double y=std::min(exit_y,entry+std::max(0.,t-depart)*v);
        return {{rail,y},pi/2,t>=depart && y<exit_y?v:0.,0.};
    }
};
World load(const double* a) {
    World w{int(a[0]),int(a[1]),int(a[2]),a[4],a[5],a[6],a[7],a[8],a[9],a[10],a[11],a[12],a[13],a[14],
            {},{},{},{},{}};
    const int walls=int(a[3]); a+=15;
    for (int i=0;i<w.n;++i,a+=6) {
        w.init[i]={{a[0],a[1]},a[2],0,0}; w.goals[i]={a[3],a[4]}; w.types[i]=int(a[5]);
    }
    for (int j=0;j<walls;++j,a+=4) w.walls.push_back({{a[0],a[1]},{a[2],a[3]}});
    for (int i=0;i<w.n;++i) for (auto& attempt:w.draws[i]) for (double& draw:attempt) draw=*a++;
    return w;
}

bool visible(V a,V b,const World& w) {
    if (dot(a-b,a-b)>sense_range*sense_range) return false;
    for (const auto& wall:w.walls) if (intersects({a,b},wall)) return false;
    return true;
}
struct Interval { double lo,hi; };
using Belief=std::vector<Interval>;
Belief reach(const World& w,const Belief& b,double elapsed) {
    Belief result;
    result.reserve(b.size());
    for (const auto& x:b) {
        const double hi=std::min(w.exit_y,x.hi+external_bound*elapsed);
        if (!result.empty() && x.lo<=result.back().hi) result.back().hi=hi;
        else result.push_back({x.lo,hi});
    }
    return result;
}
bool contains(const Belief& b,double y) {
    for (const auto& x:b) if (x.lo-1e-8<=y && y<=x.hi+1e-8) return true;
    return false;
}
// On the mapped lane, visibility can change only at a range boundary or a
// ray through a wall endpoint. Keep interval closures for conservative reach.
Belief shadow(const World& w,const Belief& prior,const States& obs,const Live& live) {
    std::vector<double> cuts;
    for (int i=0;i<w.n;++i) if (live[i]) {
        const V observer=obs[i].p;
        const double dx=w.rail-observer.x;
        if (std::abs(dx)<1e-9) return prior;
        if (std::abs(dx)<sense_range) {
            const double d=std::sqrt(sense_range*sense_range-dx*dx);
            cuts.push_back(observer.y-d); cuts.push_back(observer.y+d);
        }
        for (const auto& wall:w.walls) for (V e:{wall.a,wall.b}) {
            const double divisor=e.x-observer.x;
            if (std::abs(divisor)>1e-10) cuts.push_back(observer.y+dx*(e.y-observer.y)/divisor);
        }
    }
    std::sort(cuts.begin(),cuts.end());
    Belief result;
    const auto hidden=[&](double y) {
        for (int i=0;i<w.n;++i) if (live[i] && visible(obs[i].p,{w.rail,y},w)) return false;
        return true;
    };
    const auto keep=[&](double lo,double hi) {
        if (!result.empty() && lo<=result.back().hi) result.back().hi=std::max(result.back().hi,hi);
        else result.push_back({lo,hi});
    };
    for (const auto& range:prior) {
        double lo=range.lo;
        if (hidden(lo)) keep(lo,lo);
        for (auto c=std::upper_bound(cuts.begin(),cuts.end(),lo);; ++c) {
            const double hi=c==cuts.end()?range.hi:std::min(range.hi,*c);
            if (hi>lo && hidden(.5*(lo+hi))) keep(lo,hi);
            if (hidden(hi)) keep(hi,hi);
            if (hi>=range.hi) break;
            lo=hi;
        }
    }
    return result;
}
Segment lane(const World& w,double lo,double hi) { return {{w.rail,lo},{w.rail,hi}}; }

// Exact segment surrogate distances with an analytic chord-error enclosure.
// A certificate rejects unresolved intervals. The independent auditor can
// additionally witness contact by evaluating the physical curve.
struct Clearance { double lower; bool hit=false, unresolved=false; };
Clearance swept(State a,Command u,State b,Command v,const Segment* wall,double radius,
                double left,double right,double margin,int depth,bool audit) {
    const V pa=a.p+travel(a,u,left), qa=a.p+travel(a,u,right);
    const V pb=wall?V{}:b.p+travel(b,v,left), qb=wall?V{}:b.p+travel(b,v,right);
    const double gap=(wall?segment_distance({pa,qa},*wall):relative_distance(pa-pb,qa-qb))-radius;
    const double error=chord_error(a,u,right-left)+(wall?0.:chord_error(b,v,right-left));
    if (gap-error>margin+1e-10) return {gap-error};
    if (!audit && (gap+error<=margin || depth==0)) return {gap-error,false,true};
    if (audit && gap+error<=0) return {gap-error,true,false};
    if (audit && depth==0) {
        const auto actual=[&](double t) {
            const V p=a.p+travel(a,u,t);
            return (wall?mag(p-closest(p,*wall)):mag(p-b.p-travel(b,v,t)))-radius;
        };
        const bool hit=std::min({actual(left),actual(.5*(left+right)),actual(right)})<=0;
        return {gap-error,hit,!hit};
    }
    const double mid=.5*(left+right);
    const auto low=swept(a,u,b,v,wall,radius,left,mid,margin,depth-1,audit);
    if (!audit && low.unresolved) return low;
    const auto high=swept(a,u,b,v,wall,radius,mid,right,margin,depth-1,audit);
    return {std::min(low.lower,high.lower),low.hit||high.hit,!low.hit&&!high.hit&&(low.unresolved||high.unresolved)};
}
struct Metrics {
    double pair=1e9,wall=1e9,external=1e9,stall=0,mutual=0,livelock=0,queue=0,max_queue=0,time=0,
           distance=0,completion_s=0,first_contact=-1,cert_margin=1e9;
    int contacts=0,unresolved=0,completed=0,infeasible=0,rejected=0,shifted=0,retention_fail=0,
        outside=0,contradictions=0,dropout=0,attempts=0,failures=0,recovered=0,aborted=0,
        initial=0,first_a=-1,first_b=-1,decisions=0,forced=0,terminal_checks=0;
};
void observe_clearance(const Clearance& c,double& target,Metrics& m,int i,int j,double time) {
    target=std::min(target,c.lower);
    m.contacts+=c.hit;
    m.unresolved+=c.unresolved;
    if ((c.hit || c.unresolved) && m.first_a<0) {
        m.first_a=i; m.first_b=j; m.first_contact=time;
    }
}
void audit_step(const World& w,const States& s,const Commands& u,const Live& live,double time,int fault,Metrics& m,double duration=dt) {
    // Split the intruder's exact constant-velocity trajectory at release and exit.
    const double speed=(fault&1)?1.30*external_bound:w.speed;
    const double exit_time=w.depart+(w.exit_y-w.entry)/std::max(speed,1e-10);
    for (int part=0;part<5;++part) {
        const double lo=part*duration/5,hi=(part+1)*duration/5;
        for (int i=0;i<w.n;++i) if (live[i]) {
            const double r=w.type(i).r;
            for (int j=i+1;j<w.n;++j) if (live[j]) {
                const auto c=swept(s[i],u[i],s[j],u[j],nullptr,r+w.type(j).r,lo,hi,0,9,true);
                observe_clearance(c,m.pair,m,i,j,time+lo);
            }
            for (size_t j=0;j<w.walls.size();++j) {
                const auto c=swept(s[i],u[i],{},{},&w.walls[j],r,lo,hi,0,9,true);
                observe_clearance(c,m.wall,m,i,-int(j)-1,time+lo);
            }
            if (w.crossing()) {
                const auto check=[&](double a,double b,double from,double y,double v) {
                    if (a>=b) return;
                    const State ext{{w.rail,y+(time-from)*v},pi/2,v,0};
                    const auto c=swept(s[i],u[i],ext,{v,0},nullptr,r+external_spec.r,a,b,0,9,true);
                    observe_clearance(c,m.external,m,i,w.n,time+a);
                };
                check(lo,std::min(hi,w.depart-time),time,w.entry,0);
                check(std::max(lo,w.depart-time),std::min(hi,exit_time-time),w.depart,w.entry,speed);
                check(std::max(lo,exit_time-time),hi,time,w.exit_y,0);
            }
        }
        if (w.crossing()) {
            const Segment trace{w.external(time+lo,fault).p,w.external(time+hi,fault).p};
            for (size_t j=0;j<w.walls.size();++j) {
                const double gap=segment_distance(trace,w.walls[j])-external_spec.r;
                observe_clearance({gap,gap<=0,false},m.wall,m,w.n,-int(j)-1,time+lo);
            }
        }
        if (m.contacts || m.unresolved) break;
    }
}
using Padding=std::array<double,max_agents>;
struct Tube {
    std::array<Belief,plan_length> intervals;
    Belief now;
};
Tube tube(const World& w,const Belief& stamp,double lag) {
    Tube t;
    if (!w.crossing() && w.scene!=5) return t;
    t.now=reach(w,stamp,lag);
    for (int k=0;k<plan_length;++k) t.intervals[k]=reach(w,t.now,(k+1)*dt);
    return t;
}
struct ChordSet {
    std::array<V,max_agents> end{};
    std::array<double,max_agents> error{};
    ChordSet(const World& w,const States& s,const Commands& u,const Live& live) {
        for (int i=0;i<w.n;++i) if (live[i]) {
            end[i]=s[i].p+travel(s[i],u[i],dt);
            error[i]=chord_error(s[i],u[i],dt);
        }
    }
};
Clearance static_sweep(State s,Command u,V end,double error,const Segment& wall,double radius) {
    const double gap=segment_distance({s.p,end},wall)-radius;
    if (gap-error>proof_pad+1e-10) return {gap-error};
    if (gap+error<=proof_pad) return {gap-error,false,true};
    return swept(s,u,{},{},&wall,radius,0,dt,proof_pad,7,false);
}
bool certify_step(const World& w,const States& s,const Commands& u,const Live& live,
                  const Belief& b,double& lower,const Padding& pad={},const ChordSet* cache=nullptr) {
    ChordSet data(w,s,u,cache?Live{}:live);
    const auto& ch=cache?*cache:data;
    const auto update=[&](Clearance c) { lower=std::min(lower,c.lower); return !c.unresolved; };
    for (int i=0;i<w.n;++i) if (live[i]) {
        const Spec f=w.type(i);
        const auto bounded=reachable(s[i],f,u[i]);
        if (std::abs(bounded.v-u[i].v)>1e-9 || std::abs(bounded.w-u[i].w)>1e-9) return false;
        for (int j=i+1;j<w.n;++j) if (live[j]) {
            const double r=f.r+w.type(j).r+pad[i]+pad[j];
            const double gap=relative_distance(s[i].p-s[j].p,ch.end[i]-ch.end[j])-r;
            const double e=ch.error[i]+ch.error[j];
            if (gap-e>proof_pad+1e-10) lower=std::min(lower,gap-e);
            else if (gap+e<=proof_pad || !update(swept(s[i],u[i],s[j],u[j],nullptr,r,0,dt,proof_pad,7,false))) return false;
        }
        for (const auto& wall:w.walls) if (!update(static_sweep(s[i],u[i],ch.end[i],ch.error[i],wall,f.r+pad[i]))) return false;
        for (const auto& x:b) if (!update(static_sweep(s[i],u[i],ch.end[i],ch.error[i],lane(w,x.lo,x.hi),f.r+external_spec.r+pad[i])))
            return false;
    }
    return true;
}
void advance_fleet(const World& w,States& s,const Commands& u,const Live& live) {
    for (int i=0;i<w.n;++i) if (live[i]) s[i]=advance(s[i],u[i]);
}
bool terminal(const World& w,const States& s,const Live& live,const Tube& env,double& lower,const Padding& pad={}) {
    for (int i=0;i<w.n;++i) if (live[i]) {
        if (std::abs(s[i].v)>1e-10 || std::abs(s[i].w)>1e-10) return false;
        // The unbounded-time reach closure starts at the same lowest possible
        // position, since the admissible intruder may stop or wait indefinitely.
        if (!env.now.empty()) {
            const auto future=lane(w,env.now.front().lo,w.exit_y);
            const double gap=mag(s[i].p-closest(s[i].p,future))-w.type(i).r-external_spec.r-pad[i];
            if (gap<=proof_pad+1e-10) return false;
            lower=std::min(lower,gap);
        }
    }
    // Stationary wall and pair clearances were checked at the last swept endpoint.
    return true;
}
Plan shifted(Plan p) {
    std::move(p.begin()+1,p.end(),p.begin());
    p.back()={};
    return p;
}

struct Intent { V goal; double limit; bool reverse; double heading; };
using Intents=std::array<Intent,max_agents>;
struct Dock {
    enum Phase { waiting, approach, final, service, backoff, settle, pullout, exit, gone };
    std::array<Phase,max_agents> phase{};
    std::array<int,max_agents> attempt{};
    std::array<bool,max_agents> good{};
    std::array<double,max_agents> waited{};
    int owner=-1;
    double deadline=0;
    Intent intent(const World& w,int i,State s) const {
        const double x=w.dock_x,y=w.dock_y;
        switch (phase[i]) {
            case approach: return {{x-1.26,y},.83,false,0};
            case final: return {{x,y},attempt[i]?.23:.37,false,0};
            case backoff: return {{x-.77,y},.26,true,0};
            case pullout: return {{x-1.60,y},.41,true,0};
            case exit: return {{x-1.60,y+3.0},.72,false,pi/2};
            default: return {s.p,0,false,s.q};
        }
    }
    void update(const World& w,const States& obs,const States& actual,Live& live,double time,Metrics& m) {
        if (owner<0) for (int i=0;i<w.n;++i) if (phase[i]==waiting) {
            owner=i; phase[i]=approach; break;
        }
        if (owner<0) return;
        const int i=owner;
        const State s=obs[i];
        const double x=w.dock_x,y=w.dock_y;
        switch (phase[i]) {
            case approach:
                if (mag(s.p-V{x-1.26,y})<.17 && std::abs(s.q)<.21 && std::abs(std::atan2(y-s.p.y,x-s.p.x))<.20) phase[i]=final;
                break;
            case final:
                if (std::abs(s.p.x-x)<.105 && std::abs(s.p.y-y)<.085 && std::abs(s.q)<.13 && std::abs(s.v)<.15) {
                    const auto& draw=w.draws[i][attempt[i]];
                    const double precision=attempt[i]?.64:1.;
                    const double pos=mag(s.p-V{x,y}+V{draw[0],draw[1]}*(.031*w.noise*precision));
                    const double yaw=std::abs(s.q+.058*w.noise*precision*draw[2]);
                    const double p=clip(.10+(.45*(pos>.108))+(.48*(yaw>.15))+.05*(w.noise-1),.02,.96);
                    good[i]=draw[3]>=p; deadline=time+1.4+.55*draw[4]+1.6*pos;
                    phase[i]=service; ++attempt[i]; ++m.attempts;
                }
                break;
            case service:
                if (time>=deadline) {
                    if (good[i]) { m.recovered+=attempt[i]>1; phase[i]=pullout; }
                    else {
                        ++m.failures;
                        if (attempt[i]<3) phase[i]=backoff;
                        else { ++m.aborted; phase[i]=pullout; }
                    }
                }
                break;
            case backoff:
                if (mag(s.p-V{x-.77,y})<.13 && std::abs(s.v)<.14) { phase[i]=settle; deadline=time+.75; }
                break;
            case settle: if (time>=deadline) phase[i]=final; break;
            case pullout: if (mag(s.p-V{x-1.60,y})<.15 && std::abs(s.v)<.15) phase[i]=exit; break;
            case exit:
                if (s.p.y>=y+2.79 && actual[i].p.y>=y+2.79) {
                    phase[i]=gone; live[i]=false; owner=-1;
                    if (good[i]) { ++m.completed; m.completion_s+=time; }
                }
                break;
            default: break;
        }
        for (int j=0;j<w.n;++j) if (phase[j]==waiting) {
            waited[j]+=dt; m.queue+=dt; m.max_queue=std::max(m.max_queue,waited[j]);
        }
    }
};
Command nominal(State s,Spec f,Intent in) {
    if (in.limit==0) return {};
    return reference(s,f,in.goal,in.limit,in.reverse,in.heading);
}
V rightward(const World& w,int i) { return perp(unit(w.goals[i]-w.init[i].p))*-1.; }
double side_gain(const World& w,int i,State s) {
    if (w.scene!=0 && w.scene!=2) return 0.;
    return clip((mag(w.goals[i]-s.p)-.38)/2.0,0.,1.);
}
Command right_ref(const World& w,int i,State s,Intent intent,double offset) {
    intent.goal=intent.goal+rightward(w,i)*(offset*side_gain(w,i,s));
    return nominal(s,w.type(i),intent);
}
View local_view(const World& w,int i,const States& apply,const States& obs,const Live& observed_live,
                State exterior,bool ext_visible) {
    View v{apply[i],w.type(i),{},w.walls};
    v.other.reserve(w.n);
    for (int j=0;j<w.n;++j) if (j!=i && observed_live[j] && visible(obs[i].p,obs[j].p,w))
        v.other.push_back({apply[j],w.type(j),true});
    if (ext_visible) v.other.push_back({exterior,external_spec,false});
    return v;
}
struct Candidate { Plan plan{}; double score=0,margin=1e9; bool safe=false; };
Candidate candidate(const World& w,const States& start,const Live& live,const Intents& in,
                    const Commands& proposal,const Tube& env,int head,double scale,double offset,double yaw,int solo,
                    const Plan* supplied,const Padding& pad={}) {
    Candidate c;
    States s=start;
    for (int k=0;k<plan_length;++k) {
        auto& u=c.plan[k];
        if (supplied) u=(*supplied)[k];
        else for (int i=0;i<w.n;++i) if (live[i]) {
            if (k<head && (solo<0 || solo==i)) {
                auto r=(k==0 && offset<0)?proposal[i]:right_ref(w,i,s[i],in[i],std::max(0.,offset));
                r.v*=scale;
                if (in[i].limit!=0) r.w+=yaw;
                u[i]=reachable(s[i],w.type(i),r);
            } else u[i]=reachable(s[i],w.type(i),{});
        }
        if (!certify_step(w,s,u,live,env.intervals[k],c.margin,pad)) return c;
        if (k<horizon) for (int i=0;i<w.n;++i) if (live[i] && in[i].limit>0) {
            const double dv=u[i].v-s[i].v;
            const V move=travel(s[i],u[i],dt);
            c.score+=.028*dv*dv+.008*u[i].w*u[i].w-.09*dot(move,rightward(w,i))*side_gain(w,i,s[i]);
        }
        advance_fleet(w,s,u,live);
        if (k==horizon-1) for (int i=0;i<w.n;++i) if (live[i] && in[i].limit>0)
            c.score+=mag(in[i].goal-s[i].p);
    }
    c.safe=terminal(w,s,live,env,c.margin,pad);
    return c;
}
Candidate choose_reference_plan(const World& w,const States& start,const Live& live,const Intents& in,
                      const Commands& proposal,const Tube& env,Candidate fallback,Metrics& m) {
    {
        for (double scale:{1.,.65,.30}) {
            const auto trial=candidate(w,start,live,in,proposal,env,1,scale,-1,0,-1,nullptr);
            if (trial.safe) return trial;
            ++m.rejected;
        }
        for (int i=0;i<w.n;++i) if (live[i] && in[i].limit>0) {
            const auto trial=candidate(w,start,live,in,proposal,env,1,.8,-1,0,i,nullptr);
            if (trial.safe) return trial;
            ++m.rejected;
        }
        ++m.shifted;
        return fallback;
    }
}
enum Controller {
    orca_filtered, static_psf, cmpc_bare, legacy, orca_bare
};
enum Fault { normal, overspeed, packet_loss, frame_freeze, sequence_only, byzantine };
constexpr double outage_begin=1.25;

struct Frame {
    bool received=false;
    int sequence=-1;
    double stamp=-dt;
    State exterior{};
    Live seen{};
    bool has_detection() const {
        return std::any_of(seen.begin(),seen.end(),[](bool v){return v;});
    }
};
Frame capture(const World& w,const States& obs,const Live& live,double stamp,int fault) {
    Frame frame{true,0,stamp,w.external(stamp,fault==overspeed?1:0)};
    for (int i=0;i<w.n;++i) if (live[i]) {
        frame.seen[i]=visible(obs[i].p,frame.exterior.p,w);
    }
    return frame;
}
Frame transport(Frame current,const Frame& previous,int fault,double duration) {
    if (current.stamp<outage_begin || current.stamp>=outage_begin+duration) return current;
    switch (fault) {
        case packet_loss: return {};
        case frame_freeze: return previous;
        case sequence_only: {
            Frame replay=previous;
            replay.sequence=current.sequence;
            return replay;
        }
        case byzantine: {
            current.exterior=previous.exterior;
            current.seen=previous.seen;
            return current;
        }
        default: return current;
    }
}
struct Diagnostics {
    double cmpc_max_a=0,cmpc_max_w=0,cmpc_max_v=0,cmpc_cost_gain=0;
    int cmpc_evaluations=0,cmpc_pruned=0,cmpc_improved=0,cmpc_fail=0;
    double age_max=0, pad_max=0, phantom_growth_max=0, first_miss=-1;
    int loss=0, repeated=0, changed_sequence_old_stamp=0, aged=0, late=0, fallback_aged=0,
        unverified=0, replacement=0, modified_ticks=0, accepted_frames=0,
        cmpc_shared=0, cmpc_branching=0, cmpc_distinct=0, posterior_rejections=0, first_modified_tick=-1;
};
struct Tracker {
    double stamp=0;
    int sequence=-1;
    Belief posterior;

    void update(const World& w,const Frame& frame,const States& obs,const Live& live,
                double expected,Diagnostics& d,Metrics& m) {
        if (!frame.received) { ++d.loss; return; }
        if (frame.stamp!=expected || frame.sequence<=sequence || (sequence>=0 && frame.stamp<=stamp)) {
            if (frame.sequence>sequence && frame.stamp<expected) ++d.changed_sequence_old_stamp;
            else if (frame.stamp<expected) ++d.repeated;
            return;
        }
        auto prior=reach(w,posterior,frame.stamp-stamp);
        Belief next;
        if (frame.has_detection()) {
            if (contains(prior,frame.exterior.p.y)) next.push_back({frame.exterior.p.y,frame.exterior.p.y});
            else ++m.contradictions;
        } else next=shadow(w,prior,obs,live);
        if (next.empty()) { ++d.posterior_rejections; return; }
        posterior=std::move(next);
        stamp=frame.stamp;
        sequence=frame.sequence;
        ++d.accepted_frames;
    }
};

// Matched 05-OCCMPC: constrained direct shooting with physically shared prefix.
constexpr int cmpc_horizon=8, common_steps=2;
constexpr std::array<double,3> branch_speed{0.,.575,1.15};
struct RiskCircle { V center; double distance; };
std::vector<RiskCircle> risk_circles(const World& w,const Belief& hidden,const States& start,const Live& live,
                                     Diagnostics& d) {
    std::vector<RiskCircle> circles;
    for (const auto& x:hidden) for (double y:{x.lo,x.hi}) {
        if (!circles.empty() && circles.back().center.y==y) continue;
        const V center{w.rail,y};
        double distance=1e9;
        for (int i=0;i<w.n;++i) if (live[i]) distance=std::min(distance,mag(start[i].p-center));
        circles.push_back({center,distance});
    }
    std::stable_sort(circles.begin(),circles.end(),[](auto a,auto b){return a.distance<b.distance;});
    if (circles.size()>8) { d.cmpc_pruned+=int(circles.size())-8; circles.resize(8); }
    return circles;
}
struct Profile { double scale, offset, yaw; int solo; };
constexpr std::array<Profile,6> profiles{{
    {1.,0,0,-1},{1.,.52,0,-1},{.75,.35,-.34,-1},
    {.75,.35,.34,-1},{.55,.50,0,-1},{0.,0,0,max_agents}
}};
using Sequence=std::array<Commands,cmpc_horizon>;
struct Path {
    Sequence u{};
    States end{};
    double cost=0.;
};
struct Solution {
    Path common{};
    std::array<Path,3> path{};
    double cost=1e30;
};
struct Prediction {
    const World& w;
    const Intents& in;
    const Live& live;
    const std::vector<RiskCircle>& circles;
    const State ext;
    const bool detected;
    const double age, reference_speed;
    std::array<Segment,cmpc_horizon> drift{};
    std::array<std::array<std::array<double,8>,cmpc_horizon>,3> inflation{};
    const std::vector<State>* det_stream=nullptr;
    std::array<std::vector<Segment>,cmpc_horizon> stream_drift{};
    void prepare() {
        for (int k=0;k<cmpc_horizon;++k) {
            const double t=age+k*dt;
            drift[k]=lane(w,std::min(w.exit_y,ext.p.y+ext.v*t),std::min(w.exit_y,ext.p.y+ext.v*(t+dt)));
            if (det_stream) for (const State& track:*det_stream)
                stream_drift[k].push_back(lane(w,track.p.y+track.v*t,track.p.y+track.v*(t+dt)));
            for (int b=1;b<3;++b) for (size_t j=0;j<circles.size();++j)
                inflation[b][k][j]=branch_speed[b]*(age+std::min((k+1)*dt,circles[j].distance/(reference_speed+1e-4)));
        }
    }
};
bool branch_safe(const Prediction& p,const States& s,const Commands& u,int k,int b) {
    double lower=1e9;
    const ChordSet ch(p.w,s,u,p.live);
    if (!certify_step(p.w,s,u,p.live,{},lower,{},&ch)) return false;
    if (!p.detected && (b==0 || p.circles.empty())) return true;
    for (int i=0;i<p.w.n;++i) if (p.live[i]) {
        const double r=p.w.type(i).r+external_spec.r;
        if (p.detected && !p.det_stream && static_sweep(s[i],u[i],ch.end[i],ch.error[i],p.drift[k],r).unresolved) return false;
        for (const Segment& track:p.stream_drift[k])
            if (static_sweep(s[i],u[i],ch.end[i],ch.error[i],track,r).unresolved) return false;
        if (b>0) for (size_t j=0;j<p.circles.size();++j) {
            const V c=p.circles[j].center;
            const Segment disc{c,c};
            if (static_sweep(s[i],u[i],ch.end[i],ch.error[i],disc,r+p.inflation[b][k][j]).unresolved) return false;
        }
    }
    return true;
}
// Profile is only a start generator. With raw != nullptr the coordinates
// are real-valued endpoint speed and yaw; projection is sequential in time.
bool shoot(Path& out,const Prediction& p,const Path& begin,int first,int stop,int b,
           const Sequence* raw,Profile profile,Diagnostics& d) {
    ++d.cmpc_evaluations;
    out=begin;
    auto& s=out.end;
    for (int k=first;k<stop;++k) {
        Commands u{};
        for (int i=0;i<p.w.n;++i) if (p.live[i]) {
            const auto intent=p.in[i];
            const auto f=p.w.type(i);
            const auto preferred=nominal(s[i],f,intent);
            Command target{};
            if (intent.limit>0) {
                if (raw) target=(*raw)[k][i];
                else if (profile.solo<0 || profile.solo==i) {
                    target=profile.offset>0?right_ref(p.w,i,s[i],intent,profile.offset):preferred;
                    target.v*=profile.scale; target.w+=profile.yaw;
                }
            }
            u[i]=reachable(s[i],f,target);
            if (intent.limit>0) {
                const double dv=u[i].v-s[i].v, e=u[i].v-preferred.v;
                out.cost+=.07*dv*dv+.12*e*e+.008*u[i].w*u[i].w;
            }
        }
        if (!branch_safe(p,s,u,k,b)) return false;
        out.u[k]=u;
        advance_fleet(p.w,s,u,p.live);
    }
    if (stop==cmpc_horizon) for (int i=0;i<p.w.n;++i) if (p.live[i] && p.in[i].limit>0)
        out.cost+=1.2*mag(p.in[i].goal-s[i].p);
    return true;
}
void objective(Solution& z,int branches) {
    z.cost=0.;
    for (int b=0;b<branches;++b) z.cost+=z.path[b].cost;
    z.cost/=branches;
}
struct Warm { std::array<Sequence,3> u{}; bool valid=false; };
Commands cmpc(Prediction p,const States& s,Diagnostics& d,Metrics& m,Warm& warm) {
    p.prepare();
    const int branches=p.circles.empty()?1:3;
    const int robust=branches-1;
    Path launch; launch.end=s;
    std::array<Solution,2> leaders{};
    std::array<Profile,6+max_agents> bank{};
    std::copy(profiles.begin(),profiles.end(),bank.begin());
    const int tick=m.decisions;
    int n=int(profiles.size());
    // Rotate single-mover starts; retain two on crowded panels each tick.
    if (p.w.n>1) for (int j=0;j<std::min(p.w.n,2);++j) bank[n++]={.91,.48,0.,(tick+j)%p.w.n};
    for (int j=-int(warm.valid);j<n;++j) {
        const Profile seed=j<0?profiles[0]:bank[j];
        const Sequence* raw=j<0?&warm.u[0]:nullptr;
        Solution z;
        if (!shoot(z.common,p,launch,0,common_steps,robust,raw,seed,d)) continue;
        bool safe=true;
        for (int b=robust;b>=0;--b) {
            Path trial;
            // Shared prefix, and three risk-independent suffix initializers.
            const auto consider=[&](const Sequence* ref,Profile profile) {
                if (shoot(trial,p,z.common,common_steps,cmpc_horizon,b,ref,profile,d) &&
                    trial.cost<z.path[b].cost) z.path[b]=trial;
            };
            z.path[b].cost=1e30;
            consider(j<0?&warm.u[b]:nullptr,seed);
            if (branches==3) { consider(nullptr,profiles[0]); consider(nullptr,profiles[5]); }
            if (z.path[b].cost==1e30) { safe=false; break; }
        }
        if (!safe) continue;
        objective(z,branches);
        if (z.cost<leaders[0].cost-1e-10) { leaders[1]=leaders[0]; leaders[0]=z; }
        else if (z.cost>leaders[0].cost+1e-10 && z.cost<leaders[1].cost) leaders[1]=z;
    }
    if (leaders[0].cost==1e30) {
        ++m.infeasible;
        ++d.cmpc_fail;
        warm.valid=false;
        Commands stop{};
        for (int i=0;i<p.w.n;++i) if (p.live[i]) stop[i]=reachable(s[i],p.w.type(i),{});
        return stop;
    }
    const double seed_best=leaders[0].cost;
    std::array<int,max_agents> active{};
    int na=0;
    for (int i=0;i<p.w.n;++i) if (p.live[i] && p.in[i].limit>0) active[na++]=i;
    Solution best=leaders[0];
    for (auto& z:leaders) if (na>0 && z.cost<1e30) for (int sweep=0;sweep<2;++sweep) {
        const double dv=sweep?.035:.075, dw=sweep?.11:.24;
        const auto perturb=[&](Sequence& u,int first,int count,int j,double sign) {
            const int component=j%2; j/=2;
            const int k=first+j%count;
            auto& q=u[k][active[j/count]];
            if (component) q.w+=sign*dw;
            else q.v+=sign*dv;
        };
        const int cap_common=na*common_steps*2, cap_branch=na*(cmpc_horizon-common_steps)*2;
        // Block Gauss–Seidel: each common perturbation rechecks all branches;
        // suffix perturbations touch only one subproblem. Visit rotating coordinates.
        for (int c=0;c<2;++c) {
            const int j=(2*tick+2*sweep+c)%cap_common;
            for (double sign:{-1.,1.}) {
                Solution trial;
                Sequence raw=z.common.u;
                perturb(raw,0,common_steps,j,sign);
                if (!shoot(trial.common,p,launch,0,common_steps,robust,&raw,{},d)) continue;
                bool safe=true;
                for (int b=robust;b>=0;--b) if (!shoot(trial.path[b],p,trial.common,common_steps,cmpc_horizon,b,&z.path[b].u,{},d)) {
                    safe=false; break;
                }
                if (!safe) continue;
                objective(trial,branches);
                if (trial.cost<z.cost-1e-10) z=trial;
            }
        }
        for (int b=0;b<branches;++b) for (int c=0;c<3;++c) {
            const int j=(3*tick+3*sweep+c)%cap_branch;
            for (double sign:{-1.,1.}) {
                Path trial;
                Sequence raw=z.path[b].u;
                perturb(raw,common_steps,cmpc_horizon-common_steps,j,sign);
                if (shoot(trial,p,z.common,common_steps,cmpc_horizon,b,&raw,{},d) && trial.cost<z.path[b].cost-1e-10)
                    z.path[b]=trial;
            }
        }
        objective(z,branches);
        if (z.cost<best.cost-1e-10) best=z;
    }
    ++d.cmpc_shared;
    d.cmpc_branching+=branches==3;
    d.cmpc_improved+=best.cost<seed_best-1e-9;
    d.cmpc_cost_gain+=std::max(0.,seed_best-best.cost);
    double max_a=0.,max_w=0.,max_v=0.;
    for (int b=0;b<branches;++b) {
        const auto& u=best.path[b].u;
        for (int j=0;j<b;++j) for (int k=common_steps;k<cmpc_horizon;++k) for (int i=0;i<p.w.n;++i) if (p.live[i]) {
            const auto& v=best.path[j].u;
            max_a=std::max(max_a,std::abs((u[k][i].v-u[k-1][i].v)-(v[k][i].v-v[k-1][i].v))/dt);
            max_w=std::max(max_w,std::abs(u[k][i].w-v[k][i].w));
            max_v=std::max(max_v,std::abs(u[k][i].v-v[k][i].v));
        }
        std::copy(u.begin()+1,u.end(),warm.u[b].begin());
        warm.u[b].back()={};
    }
    for (int b=branches;b<3;++b) warm.u[b]=warm.u[0];
    warm.valid=true;
    d.cmpc_distinct+=(std::max(max_a,max_w)>.05);
    d.cmpc_max_a=std::max(d.cmpc_max_a,max_a);
    d.cmpc_max_w=std::max(d.cmpc_max_w,max_w);
    d.cmpc_max_v=std::max(d.cmpc_max_v,max_v);
    return best.common.u[0];
}

constexpr double static_lag=8.50;
Candidate verify_replacement(const World& w,const States& start,const Live& live,const Intents& in,
                             const Commands& proposal,const Tube& env,Metrics& m) {
    Candidate best;
    double deviation=1e30;
    const auto consider=[&](double scale,int solo) {
        auto trial=candidate(w,start,live,in,proposal,env,1,scale,-1,0,solo,nullptr);
        if (!trial.safe) { ++m.rejected; return; }
        double score=0.;
        for (int i=0;i<w.n;++i) if (live[i]) {
            const auto f=w.type(i);
            const double dv=(trial.plan[0][i].v-proposal[i].v)/(dt*f.brake);
            const double dw=(trial.plan[0][i].w-proposal[i].w)/f.w;
            score+=dv*dv+dw*dw;
        }
        if (score<deviation-1e-12) { deviation=score; best=trial; }
    };
    consider(1.,-1);
    if (deviation==0.) return best;
    consider(.65,-1); consider(.30,-1);
    for (int i=0;i<w.n;++i) if (live[i] && in[i].limit>0) consider(.8,i);
    return best;
}
struct History {
    std::vector<States> x;
    std::vector<Commands> u;
    std::vector<Live> roster;
    double first;
    States launch;
    Live live_at_launch;
    History(int n,double a,const States& s,const Live& v):first(a),launch(s),live_at_launch(v) {
        x.reserve(n); u.reserve(n); roster.reserve(n);
    }
    States read(double stamp,Live& live) const {
        if (stamp+1e-12<first || x.empty()) { live=live_at_launch; return launch; }
        const auto k=size_t(std::min(int(x.size())-1,int(std::floor((stamp-first+1e-12)/dt))));
        const double t=clip(stamp-(first+k*dt),0.,dt);
        States s=x[k]; live=roster[k];
        for (int i=0;i<max_agents;++i) if (live[i]) {
            const auto q=u[k][i];
            s[i].p=s[i].p+travel(s[i],q,t);
            s[i].q=wrap(s[i].q+q.w*t);
            s[i].v+=((q.v-s[i].v)/dt)*t;
            s[i].w=q.w;
        }
        return s;
    }
};
bool preflight(const World& w,double act) {
    if (act<0 || act>dt) return false;
    Live live{}; std::fill_n(live.begin(),w.n,true);
    const auto env=tube(w,w.crossing()?Belief{{w.entry_lo,w.entry_hi}}:Belief{},static_lag);
    double margin=1e9;
    Metrics m;
    if (act>0) audit_step(w,w.init,{},live,0,0,m,act);
    return !m.contacts && !m.unresolved && certify_step(w,w.init,{},live,env.intervals[0],margin) &&
           terminal(w,w.init,live,env,margin);
}
void rollout(const World& w,int controller,int fault,double observation,double act,double duration,
             double* out,double* clock,double* proposals,double* trace) {
    Metrics m;
    Diagnostics d;
    Dock dock;
    States s=w.init;
    Live live{}; std::fill_n(live.begin(),w.n,true);
    History history(w.steps,act,s,live);
    const int speed_fault=fault==overspeed?1:0;
    const bool filtered=controller==orca_filtered || controller==static_psf;
    const bool old=controller==legacy, fixed=controller==static_psf, formal=filtered || old;
    Tracker tracker;
    Belief legacy_posterior;
    if (w.crossing()) tracker.posterior=legacy_posterior={{w.entry_lo,w.entry_hi}};
    Frame held;
    Plan stored{};
    Warm warm;
    Belief retained_anchor=tracker.posterior;
    double issued_at=act, legacy_stamp=0.;
    m.initial=preflight(w,act);
    if (act>0) audit_step(w,s,{},live,0,speed_fault,m,act);
    std::array<double,max_agents> slow{},still{},record_distance{};
    std::array<V,max_agents> old_goal{};
    Intents in{};
    for (int k=0;k<w.steps && !m.contacts && !m.unresolved;++k) {
        const double time=k*dt, stamp=std::max(0.,time-observation), at=time+act;
        Live observed_live{};
        const States obs=history.read(stamp,observed_live);
        // s is the exact replay endpoint of the already committed commands
        // at 'at'. The decision cannot edit any part of those commands.
        if (w.scene==3) dock.update(w,obs,s,live,time,m);
        else for (int i=0;i<w.n;++i) if (live[i] && mag(s[i].p-w.goals[i])<.22) {
            live[i]=false; ++m.completed; m.completion_s+=at;
        }
        if (std::none_of(live.begin(),live.end(),[](bool x){return x;})) break;
        const auto start_clock=clock?std::chrono::steady_clock::now():std::chrono::steady_clock::time_point{};
        Frame frame;
        if (w.crossing()) {
            Frame raw=capture(w,obs,observed_live,stamp,fault);
            raw.sequence=k;
            if (stamp<outage_begin) held=raw;
            frame=transport(raw,held,fault,duration);
            const bool black=(fault==packet_loss || fault==frame_freeze) && stamp>=outage_begin && stamp<outage_begin+duration;
            if (black) for (bool seen:raw.seen) m.dropout+=seen;
            if (old) {
                if (black) frame={};
                auto prior=reach(w,legacy_posterior,stamp-legacy_stamp);
                if (!contains(prior,raw.exterior.p.y) && frame.has_detection()) ++m.contradictions;
                legacy_posterior=frame.has_detection()?Belief{{frame.exterior.p.y,frame.exterior.p.y}}:
                    shadow(w,prior,obs,observed_live);
                legacy_stamp=stamp;
            } else tracker.update(w,frame,obs,observed_live,stamp,d,m);
        }
        const double anchor=old?legacy_stamp:tracker.stamp;
        const Belief& belief=old?legacy_posterior:tracker.posterior;
        const double age=w.crossing()?time-anchor:0.;
        const double lag=w.crossing()?at-anchor:0.;
        const bool aged=age>observation+1e-9;
        d.aged+=aged;
        d.late+=age>8.+observation+1e-9;
        d.age_max=std::max(d.age_max,age);
        if (w.crossing()) {
            const double now=w.external(time,speed_fault).p.y;
            const double actual=w.external(at,speed_fault).p.y;
            const auto current=reach(w,belief,lag);
            const double stamp_truth=w.external(stamp,speed_fault).p.y;
            const int missed=int(!contains(reach(w,belief,stamp-anchor),stamp_truth))+
                int(!contains(reach(w,belief,age),now))+int(!contains(current,actual));
            m.outside+=missed;
            if (missed && d.first_miss<0) d.first_miss=time;
            for (const auto& x:belief) {
                const double nominal_front=std::min(w.exit_y,x.hi+external_bound*std::min(observation,age));
                const double inflated_front=std::min(w.exit_y,x.hi+external_bound*age);
                d.phantom_growth_max=std::max(d.phantom_growth_max,inflated_front-nominal_front);
            }
            if (trace) {
                const auto padded=reach(w,belief,static_lag);
                const double line[]={time,stamp,anchor,at,actual,current.empty()?1e9:current.back().hi,
                    padded.empty()?1e9:padded.back().hi,double(aged)};
                std::copy(std::begin(line),std::end(line),trace+8*k);
            }
        }
        const Tube env=formal?tube(w,belief,fixed?static_lag:lag):Tube{};
        for (int i=0;i<w.n;++i) if (live[i])
            in[i]=w.scene==3?dock.intent(w,i,s[i]):Intent{w.goals[i],w.type(i).v,false,w.init[i].q};
        const bool stamp_matches=frame.received && frame.stamp==stamp;
        const bool delivered=stamp_matches && frame.has_detection();
        State extrapolated=frame.exterior;
        extrapolated.p.y=std::min(w.exit_y,extrapolated.p.y+extrapolated.v*(at-stamp));
        Commands next{};
        if (controller==cmpc_bare) {
            const auto circles=risk_circles(w,delivered?Belief{}:belief,s,live,d);
            double max_speed=0;
            for (int i=0;i<w.n;++i) if (live[i]) max_speed=std::max(max_speed,w.type(i).v);
            next=cmpc({w,in,live,circles,frame.exterior,delivered,delivered?at-stamp:lag,max_speed},s,d,m,warm);
        } else for (int i=0;i<w.n;++i) if (live[i]) {
            const auto ref=old?right_ref(w,i,s[i],in[i],w.scene==0?.58:.44):nominal(s[i],w.type(i),in[i]);
            const bool visible_external=frame.seen[i] && (old || stamp_matches);
            const View view=local_view(w,i,s,obs,observed_live,extrapolated,visible_external);
            const auto a=orca(view,ref);
            next[i]=in[i].limit==0?reachable(s[i],w.type(i),{}):a.u;
            m.infeasible+=a.infeasible;
        }
        if (proposals) for (int i=0;i<w.n;++i) {
            proposals[(k*w.n+i)*2]=next[i].v;
            proposals[(k*w.n+i)*2+1]=next[i].w;
        }
        if (formal) {
            const auto proposal=next;
            // For static PSF the previous fixed tube is still valid at its
            // absolute times, even when a new fixed tube is not nested in it.
            const auto retained_env=fixed?tube(w,retained_anchor,static_lag+(at-issued_at)):env;
            const auto fallback=candidate(w,s,live,in,proposal,retained_env,0,0,0,0,-1,&stored);
            m.retention_fail+=!fallback.safe;
            Candidate chosen;
            if (filtered) {
                if (fixed || age<=8.+observation+1e-9) chosen=verify_replacement(w,s,live,in,proposal,env,m);
                if (!chosen.safe) { chosen=fallback; ++m.shifted; d.fallback_aged+=aged; }
                else {
                    ++d.replacement;
                    if (fixed) { retained_anchor=belief; issued_at=at; }
                }
            } else {
                const int shifts=m.shifted;
                chosen=choose_reference_plan(w,s,live,in,proposal,env,fallback,m);
                d.fallback_aged+=aged && m.shifted>shifts;
            }
            if (chosen.safe) {
                stored=shifted(chosen.plan);
                next=chosen.plan[0];
                m.cert_margin=std::min(m.cert_margin,chosen.margin);
                ++m.terminal_checks;
            } else {
                ++m.infeasible;
                ++d.unverified;
                if (old) next=stored[0];
                else for (int i=0;i<w.n;++i) if (live[i]) next[i]=reachable(s[i],w.type(i),{});
                stored=shifted(stored);
            }
            bool modified=false;
            for (int i=0;i<w.n;++i) if (live[i]) {
                const bool diff=proposal[i].v!=next[i].v || proposal[i].w!=next[i].w;
                m.forced+=diff; modified|=diff;
            }
            if (modified && d.first_modified_tick<0) d.first_modified_tick=k;
            d.modified_ticks+=modified;
        }
        if (clock) clock[m.decisions]=std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-start_clock).count();
        ++m.decisions;
        bool mutual=false;
        for (int i=0;i<w.n;++i) if (live[i]) {
            if (in[i].limit<=0) { slow[i]=still[i]=0; old_goal[i]=s[i].p; continue; }
            const double distance=mag(s[i].p-in[i].goal);
            if (k==0 || mag(in[i].goal-old_goal[i])>1e-8 || distance<record_distance[i]-.11) {
                still[i]=0; record_distance[i]=distance;
            } else still[i]+=dt;
            old_goal[i]=in[i].goal;
            slow[i]=std::abs(s[i].v)<.075?slow[i]+dt:0;
            if (slow[i]>=2.) m.stall+=dt;
            if (still[i]>=7. && std::abs(s[i].v)>=.075) m.livelock+=dt;
            for (int j=0;j<i;++j) if (live[j] && slow[i]>=4 && slow[j]>=4 && mag(s[i].p-s[j].p)<2.55) mutual=true;
        }
        if (mutual) m.mutual+=dt;
        audit_step(w,s,next,live,at,speed_fault,m);
        m.time=at+dt;
        if (m.contacts || m.unresolved) break;
        history.x.push_back(s); history.u.push_back(next); history.roster.push_back(live);
        for (int i=0;i<w.n;++i) if (live[i]) m.distance+=dt*(std::abs(s[i].v)+std::abs(next[i].v))*.5;
        advance_fleet(w,s,next,live);
    }
    const double results[]={m.pair,m.wall,m.external,m.stall,m.mutual,m.livelock,m.queue,m.max_queue,m.time,m.distance,
        m.completion_s,m.first_contact,m.cert_margin,d.age_max,d.pad_max,d.phantom_growth_max,d.first_miss,
        d.cmpc_max_a,d.cmpc_max_w,d.cmpc_max_v,d.cmpc_cost_gain,
        double(m.contacts),double(m.unresolved),double(m.completed),double(m.infeasible),double(m.rejected),
        double(m.shifted),double(m.retention_fail),double(m.outside),double(m.contradictions),double(m.dropout),
        double(m.attempts),double(m.failures),double(m.recovered),double(m.aborted),double(m.initial),
        double(m.first_a),double(m.first_b),double(m.decisions),double(m.forced),double(m.terminal_checks),
        double(d.loss),double(d.repeated),double(d.changed_sequence_old_stamp),double(d.aged),double(d.late),
        double(d.fallback_aged),double(d.unverified),double(d.replacement),double(d.modified_ticks),
        double(d.accepted_frames),double(d.cmpc_shared),double(d.cmpc_branching),double(d.cmpc_distinct),
        double(d.posterior_rejections),double(d.first_modified_tick),double(d.cmpc_evaluations),
        double(d.cmpc_fail),double(d.cmpc_improved),double(d.cmpc_pruned)};
    std::copy(std::begin(results),std::end(results),out);
}

int corner_witness(const World& w) {
    if (w.scene!=4) return 0;
    States s=w.init, obs=s;
    Live live{}; live[0]=true;
    for (int k=0;k<7;++k) {
        s[0]=advance(s[0],reachable(s[0],w.type(0),{w.type(0).v,0}));
        if (k==4) obs=s;
    }
    const auto bound=shadow(w,reach(w,{{w.entry_lo,w.entry_hi}},1.5),obs,live);
    Diagnostics d;
    const auto circles=risk_circles(w,bound,s,live,d);
    if (circles.size()!=2 || !(circles[0].center.y>=-.745 && circles[0].center.y<=-.732)) return 1;
    Intents in{};
    in[0]={w.goals[0],w.type(0).v,false,0};
    Prediction p{w,in,live,circles,{},false,.5,1.51}; p.prepare();
    Path start; start.end=s;
    Path shared,out;
    Sequence raw{};
    if (!shoot(shared,p,start,0,common_steps,2,&raw,{},d)) return 2;
    for (int k=common_steps;k<cmpc_horizon;++k) raw[k][0].v=1.51;
    if (!shoot(out,p,shared,common_steps,cmpc_horizon,0,&raw,{},d) ||
        shoot(out,p,shared,common_steps,cmpc_horizon,1,&raw,{},d)) return 3;
    for (int k=common_steps;k<cmpc_horizon;++k) raw[k][0].v=.77;
    if (!shoot(out,p,shared,common_steps,cmpc_horizon,1,&raw,{},d) ||
        shoot(out,p,shared,common_steps,cmpc_horizon,2,&raw,{},d)) return 4;
    raw={};
    if (!shoot(out,p,shared,common_steps,cmpc_horizon,2,&raw,{},d)) return 5;
    return 0;
}
} // namespace

#ifdef _WIN32
#define P05_EXPORT extern "C" __declspec(dllexport)
#else
#define P05_EXPORT extern "C"
#endif
P05_EXPORT void run_episode(const double* a,int controller,int fault,double obs,double act,double duration,
                            double* metrics,double* clocks,double* proposals,double* trace) {
    rollout(load(a),controller,fault,obs,act,duration,metrics,clocks,proposals,trace);
}
P05_EXPORT int check_start(const double* a,double act) { return preflight(load(a),act); }
P05_EXPORT int check_corner(const double* a) { return corner_witness(load(a)); }

P05_EXPORT int check_kernel() {
    const Spec f=spec[0];
    const State a{{-1,0},0,8,0},b{{1,0},pi,8,0};
    const Segment wall{{0,-2},{0,2}};
    if (!swept(a,{8,0},b,{8,0},nullptr,2*f.r,0,dt,0,9,true).hit) return 1;
    if (!swept(a,{8,0},{},{},&wall,f.r,0,dt,0,9,true).hit) return 2;
    const State curved{{0,0},.41,.3,0}; const Command u{.39,.87};
    V fine{};
    for (int i=0;i<4096;++i) {
        const double t=dt*(i+.5)/4096;
        fine=fine+axis(curved.q+t*u.w)*(curved.v+(u.v-curved.v)*t/dt)*(dt/4096);
    }
    if (mag(fine-travel(curved,u,dt))>1e-9) return 3;
    World w{}; w.scene=1; w.exit_y=5; w.rail=0;
    if (!tube(w,{{-4,-3.2}},.5).intervals[0].size() || !contains(reach(w,{{-4,-3.2}},.75),-2.4)) return 4;
    if (contains(reach(w,{{-4,-3.2}},.75),-2.30)) return 5;
    // Collision-free now, zero velocity, but a future lane crossing reaches it.
    w.n=1; States parked{}; Live live{}; live[0]=true; double lower=1e9;
    if (terminal(w,parked,live,tube(w,{{-4,-3.2}},0),lower)) return 6;
    parked[0].p.x=1.3;
    if (!terminal(w,parked,live,tube(w,{{-4,-3.2}},0),lower)) return 7;
    // Both first moves clear the wall, but only the slower one has a safe
    // stopping tail. Recheck its retained suffix after the first move.
    w.scene=0; w.walls={wall};
    States approach{};
    approach[0]={{-1.05,0},0,.70,0};
    Intents in{};
    const Tube no_intruder{};
    Commands good{}, bad{};
    good[0]={.70,0}; bad[0]={.795,0};
    if (!certify_step(w,approach,bad,live,{},lower)) return 8;
    if (candidate(w,approach,live,in,bad,no_intruder,1,1,-1,0,-1,nullptr).safe) return 9;
    const auto accepted=candidate(w,approach,live,in,good,no_intruder,1,1,-1,0,-1,nullptr);
    if (!accepted.safe) return 10;
    advance_fleet(w,approach,accepted.plan[0],live);
    const Plan tail=shifted(accepted.plan);
    if (!candidate(w,approach,live,in,good,no_intruder,0,0,0,0,-1,&tail).safe) return 11;

    // Sensor tests use an admissible lane and exercise heartbeat metadata
    // separately from payload plausibility and from the physical auditor.
    w.scene=1; w.walls.clear(); w.n=2; w.types={0,1};
    w.exit_y=8; w.entry=-7; w.speed=1.; w.depart=0;
    States observers{};
    observers[0].p={-2.5,-5}; observers[1].p={2.5,-5};
    live[1]=true;
    const Frame captured=capture(w,observers,live,1.,normal);
    Frame newer=capture(w,observers,live,1.25,normal); newer.sequence=1;
    for (int fault:{packet_loss,frame_freeze,sequence_only,byzantine}) {
        Tracker tracker;
        tracker.posterior.push_back({-7.5,-6.25});
        Diagnostics d;
        Metrics m;
        tracker.update(w,captured,observers,live,1.,d,m);
        const auto physical=reach(w,tracker.posterior,1.);
        const Frame received=transport(newer,captured,fault,8.);
        tracker.update(w,received,observers,live,1.25,d,m);
        if (tracker.stamp!=(fault==byzantine?1.25:1.) || d.accepted_frames!=(fault==byzantine?2:1)) return 12;
        if (fault==packet_loss && d.loss!=1) return 13;
        if (fault==frame_freeze && d.repeated!=1) return 14;
        if (fault==sequence_only && d.changed_sequence_old_stamp!=1) return 15;
        const auto next=reach(w,tracker.posterior,2.-tracker.stamp);
        if (!contains(physical,next.front().lo) || !contains(physical,next.back().hi)) return 16;
        if (fault==byzantine && contains(tracker.posterior,newer.exterior.p.y)) return 18;
    }

    // Two analytic assumption falsifiers and an exact fractional-replay check.
    w.scene=1; w.exit_y=5;
    const double y=-3.;
    if (contains(reach(w,{{y,y}},2.),y+1.30*external_bound*2.)) return 19;
    if (contains(reach(w,{{y,y}},.5),0.)) return 20; // forged recent time, true center already at crossing
    const State r{{0,0},.2,.4,0}; const Command cmd{.57,.60};
    States h{}; h[0]=r; live[0]=true; live[1]=false;
    History hist(3,.125,h,live);
    Commands one{}; one[0]=cmd;
    hist.x.push_back(h); hist.u.push_back(one); hist.roster.push_back(live);
    const auto fractional=hist.read(.250,live);
    if (mag(fractional[0].p-(r.p+travel(r,cmd,.125)))>1e-11 || std::abs(fractional[0].v-.485)>1e-11) return 21;
    return 0;
}

namespace {
constexpr int stream_steps=480, stroke_steps=16;
constexpr double refuge=1.14, stream_act=.25, stream_obs=.25, stream_speed=.76;
constexpr double block_radius=spec[2].r+external_spec.r+proof_pad;
using Stroke=std::array<Commands,stroke_steps>;
constexpr std::array<double,6> bays{-4,-2.4,-.8,.8,2.4,4};

struct Stream {
    World w{};
    double headway, phase;
    std::array<double,6> release{};
    const double* faults;
    std::vector<double> arrival;
    Stream(const double* a): headway(a[0]),phase(a[1]),faults(a+8) {
        std::copy_n(a+2,bays.size(),release.begin());
        for (int j=int(std::ceil((-32-phase)/headway)); phase+j*headway<=152; ++j)
            arrival.push_back(phase+j*headway);
        w.scene=5; w.n=int(bays.size()); w.steps=stream_steps; w.exit_y=500;
        w.walls={{{-2.6,-8},{-2.6,8}},{{2.6,-8},{2.6,8}}};
        for (int i=0;i<w.n;++i) {
            w.init[i].p={-refuge,bays[i]}; w.goals[i]={refuge,bays[i]}; w.types[i]=2;
        }
        // Store in ascending y for interval union, visibility, and broadphase.
        std::reverse(arrival.begin(),arrival.end());
    }
    double y(size_t j,double t) const { return external_bound*(t-arrival[j]); }
    State track(size_t j,double t) const { return {{0,y(j,t)},pi/2,external_bound,0}; }
};

// Uses the same continuous curve, relative chord bound and witness recursion
// as audit_step. Constant-speed mainline pairs have a closed-form clearance.
void audit_stream(const Stream& x,const States& s,const Commands& u,double time,double duration,Metrics& m) {
    const World& w=x.w;
    m.pair=std::min(m.pair,x.headway*external_bound-2*external_spec.r);
    // A complete, periodic stream visits the sidewall span over the episode.
    // Its exact minimum wall clearance is bounded below by 2.6 - its radius.
    m.wall=std::min(m.wall,2.6-external_spec.r);
    for (int part=0;part<5;++part) {
        const double lo=part*duration/5, hi=(part+1)*duration/5;
        for (int i=0;i<w.n;++i) {
            const double r=w.type(i).r;
            for (int j=i+1;j<w.n;++j) {
                const double radius=r+w.type(j).r;
                const double lower=mag(s[i].p-s[j].p)-(std::max(std::abs(u[i].v),std::abs(s[i].v))
                    +std::max(std::abs(u[j].v),std::abs(s[j].v)))*hi-radius;
                const auto c=lower>0?Clearance{lower}:swept(s[i],u[i],s[j],u[j],nullptr,radius,lo,hi,0,9,true);
                observe_clearance(c,m.pair,m,i,j,time+lo);
            }
            for (size_t j=0;j<w.walls.size();++j) {
                const double lower=mag(s[i].p-closest(s[i].p,w.walls[j]))-
                    std::max(std::abs(u[i].v),std::abs(s[i].v))*hi-r;
                const auto c=lower>0?Clearance{lower}:swept(s[i],u[i],{},{},&w.walls[j],r,lo,hi,0,9,true);
                observe_clearance(c,m.wall,m,i,-int(j)-1,time+lo);
            }
            const double radius=r+external_spec.r;
            // A vertical broadphase can omit only tracks with a positive
            // analytic lower bound over this subinterval.
            const double move=std::max(std::abs(s[i].v),std::abs(u[i].v))*hi;
            const double center=time-s[i].p.y/external_bound;
            const double reach_s=(radius+move+1.5)/external_bound;
            const auto first=std::lower_bound(x.arrival.begin(),x.arrival.end(),center+hi+reach_s,std::greater<double>{});
            for (auto it=first;it!=x.arrival.end() && *it>=center+lo-reach_s;++it) {
                const int j=int(it-x.arrival.begin());
                const auto ext=x.track(j,time);
                const auto c=swept(s[i],u[i],ext,{external_bound,0},nullptr,radius,lo,hi,0,9,true);
                observe_clearance(c,m.external,m,i,w.n+j,time+lo);
            }
            m.external=std::min(m.external,1.5);
        }
        if (m.contacts || m.unresolved) break;
    }
}

Stroke make_stroke(int i) {
    Stroke stroke{};
    for (int k=0;k<stroke_steps;++k) stroke[k][i]={.19*std::min({k+1,4,stroke_steps-1-k}),0};
    return stroke;
}

bool block_clear(const Stream& x,double stamp,double lag,double bay) {
    for (size_t j=0;j<x.arrival.size();++j) {
        const double y=x.y(j,stamp);
        if (y>bay+block_radius+1e-10) break;
        if (y+external_bound*(lag+dt*stroke_steps)>=bay-block_radius-1e-10) return false;
    }
    return true;
}

bool certify_stroke(const World& w,States s,const Live& live,const Stroke& stroke,int i,double& margin) {
    for (const Commands& u:stroke) {
        if (!certify_step(w,s,u,live,{},margin)) return false;
        advance_fleet(w,s,u,live);
    }
    const Tube rail=tube(w,{{-500,-500}},0);
    return mag(s[i].p-w.goals[i])<1e-9 && terminal(w,s,live,rail,margin);
}

bool stream_start(const Stream& x) {
    const auto& w=x.w;
    if (x.arrival.size()<2 || x.headway<5 || x.phase<0 || x.phase>=x.headway) return false;
    // Omitted neighbors are outside the widest possible launch window.
    if (x.arrival.front()+x.headway<=120+static_lag+dt*stroke_steps+(4+block_radius)/external_bound ||
        x.arrival.back()-x.headway>=-(4+block_radius)/external_bound) return false;
    Live live; live.fill(true);
    Metrics m;
    audit_stream(x,w.init,{},0,stream_act,m);
    if (m.contacts || m.unresolved) return false;
    double lower=1e9;
    if (!certify_step(w,w.init,{},live,{},lower) || !terminal(w,w.init,live,tube(w,{{-500,-500}},0),lower)) return false;
    for (int i=0;i<w.n;++i) if (!certify_stroke(w,w.init,live,make_stroke(i),i,lower)) return false;
    return true;
}

Belief stream_belief(const Stream& x,double stamp) {
    Belief b;
    b.reserve(x.arrival.size());
    for (size_t j=0;j<x.arrival.size();++j) {
        const double y=x.y(j,stamp);
        b.push_back({y,y});
    }
    return b;
}

struct StreamFrame {
    int sequence=-1;
    double stamp=0;
    std::vector<State> tracks;
};

StreamFrame stream_capture(const Stream& x,int sequence,double time) {
    StreamFrame f{sequence,time,{}};
    f.tracks.reserve(x.arrival.size());
    for (size_t j=0;j<x.arrival.size();++j) f.tracks.push_back(x.track(j,time));
    return f;
}

// Capture payload and ground truth are consumed on distinct paths. Only the
// simulator constructs frames from the physical scene. The screen below
// reads stored coordinates, never phase or arrival schedules.
bool screen_block(const StreamFrame& f,double lag,double bay) {
    for (const State& p:f.tracks) {
        const double y=p.p.y;
        if (y>bay+block_radius+1e-10) break;
        if (y+external_bound*(lag+dt*stroke_steps)>=bay-block_radius-1e-10) return false;
    }
    return true;
}

void stream_rollout(const Stream& x,int controller,double* out) {
    const World& w=x.w;
    const bool old=controller==legacy, fixed=controller==static_psf;
    const bool filtered=controller==orca_filtered || fixed;
    States s=w.init;
    Live live; live.fill(true);
    Metrics m; Diagnostics d;
    audit_stream(x,s,{},0,stream_act,m);
    StreamFrame last_good=stream_capture(x,-1,0);
    StreamFrame anchor=last_good, issuance;
    std::array<double,6> finished{};
    std::array<double,6> launched{};
    finished.fill(-1); launched.fill(-1);
    int active=0, reserved=0, issued=0, fresh_slots=0, padded_slots=0, unsafe_tail=0, nesting=0;
    int stale_launches=0, stale_reserved_holds=0;
    double lease_at=-1, issuance_lag=0;
    Stroke stored{};
    Plan legacy_stored{};
    Belief old_belief=stream_belief(x,0);
    double old_stamp=0;
    Warm warm;
    History history(stream_steps,stream_act,s,live);
    for (int k=0;k<stream_steps-1 && !m.contacts && !m.unresolved;++k) {
        const double at=stream_act+k*dt, decision=k*dt, stamp=std::max(0.,decision-stream_obs);
        const int slot=int(stamp/dt), fault=int(x.faults[slot]);
        StreamFrame raw=fault==normal?stream_capture(x,slot,stamp):StreamFrame{};
        if (fault==normal) last_good=raw;
        const StreamFrame& frame=fault==frame_freeze?last_good:raw;
        d.loss+=fault==packet_loss;
        d.repeated+=fault==frame_freeze;
        const bool new_anchor=frame.sequence>anchor.sequence && frame.stamp==stamp && frame.stamp>=anchor.stamp;
        if (new_anchor) {
            const double grow=external_bound*(frame.stamp-anchor.stamp);
            for (size_t j=0;j<frame.tracks.size();++j) {
                const double before=anchor.tracks[j].p.y, after=frame.tracks[j].p.y;
                nesting+=after<before-1e-8 || after>before+grow+1e-8;
            }
            anchor=frame;
            ++d.accepted_frames;
        }
        const double lag=at-anchor.stamp;
        const bool fresh=fault==normal && anchor.stamp==stamp;
        d.aged+=!fresh;
        d.late+=lag>static_lag+1e-9;
        d.age_max=std::max(d.age_max,decision-anchor.stamp);
        if (filtered) for (size_t j=0;j<anchor.tracks.size();++j) {
            const double truth=x.y(j,at), left=anchor.tracks[j].p.y;
            m.outside+=truth<left-1e-8 || truth>left+external_bound*(fixed?static_lag:lag)+1e-8;
        }
        const bool eligible=active<w.n && x.release[active]<=decision;
        if (eligible && fresh) {
            fresh_slots+=screen_block(anchor,lag,bays[active]);
            padded_slots+=screen_block(anchor,static_lag,bays[active]);
        }
        Commands next{};
        Intents in{};
        const auto brake_all=[&] {
            for (int i=0;i<w.n;++i) next[i]=reachable(s[i],w.type(i),{});
        };
        brake_all();
        if (eligible) in[active]={w.goals[active],stream_speed,false,0};
        for (int i=0;i<w.n;++i) if (i!=active || !eligible) in[i]={s[i].p,0,false,s[i].q};
        Live observed_live{};
        const States obs=history.read(stamp,observed_live);
        if (old) {
            if (fresh) old_belief=stream_belief(x,stamp);
            else old_belief=shadow(w,reach(w,old_belief,stamp-old_stamp),obs,live);
            old_stamp=stamp;
        }
        if (eligible && reserved==0) {
            if (controller==cmpc_bare) {
                std::vector<State> detections;
                if (fresh) for (const State& t:anchor.tracks)
                    if (std::abs(t.p.y-s[active].p.y)<8.) detections.push_back(t);
                Belief unseen;
                if (!fresh) for (const State& t:anchor.tracks)
                    if (t.p.y<=s[active].p.y+6. && t.p.y+external_bound*lag>=s[active].p.y-6.)
                        unseen.push_back({t.p.y,t.p.y});
                const auto circles=risk_circles(w,unseen,s,live,d);
                Prediction p{w,in,live,circles,{},fresh,lag,stream_speed};
                p.det_stream=&detections;
                next=cmpc(p,s,d,m,warm);
            } else {
                View view=local_view(w,active,s,obs,observed_live,{},false);
                if (fresh) for (State t:anchor.tracks) {
                    t.p.y+=external_bound*lag;
                    if (std::abs(t.p.y-s[active].p.y)<=5.) view.other.push_back({t,external_spec,false});
                }
                const Command ref=old?right_ref(w,active,s[active],in[active],.44):nominal(s[active],w.type(active),in[active]);
                const auto proposal=orca(view,ref);
                next[active]=proposal.u;
                m.infeasible+=proposal.infeasible;
                if (old) {
                    const Tube env=tube(w,old_belief,at-old_stamp);
                    const auto fallback=candidate(w,s,live,in,next,env,0,0,0,0,-1,&legacy_stored);
                    m.retention_fail+=!fallback.safe;
                    const auto chosen=choose_reference_plan(w,s,live,in,next,env,fallback,m);
                    if (chosen.safe) { next=chosen.plan[0]; legacy_stored=shifted(chosen.plan); }
                    else { ++d.unverified; next=legacy_stored[0]; legacy_stored=shifted(legacy_stored); }
                }
                if (filtered) {
                    const double screen_lag=fixed?static_lag:lag;
                    const bool prefers_crossing=proposal.u.v>.095;
                    if (prefers_crossing && lag<=static_lag+1e-9 && screen_block(anchor,screen_lag,bays[active])) {
                        const auto stroke=make_stroke(active);
                        double lower=1e9;
                        if (certify_stroke(w,s,live,stroke,active,lower)) {
                            stored=stroke; issuance=anchor; lease_at=at; issuance_lag=screen_lag;
                            reserved=stroke_steps; ++issued; launched[active]=at;
                            stale_launches+=!fresh;
                            m.cert_margin=std::min(m.cert_margin,lower);
                        } else ++m.rejected;
                    }
                    brake_all();
                }
            }
        }
        if (filtered) {
            if (reserved>0) {
                const int step=stroke_steps-reserved;
                if (at!=lease_at+step*dt || !screen_block(issuance,issuance_lag,bays[active])) ++unsafe_tail;
                // Check the new physical-age interval against the issued
                // interval at the same application time. Extra fixed
                // inflation is anchored to issuance, not reissued here.
                for (size_t j=0;j<issuance.tracks.size();++j) {
                    const double lo=issuance.tracks[j].p.y;
                    const double hi=lo+external_bound*(issuance_lag+at-lease_at);
                    const double now=anchor.tracks[j].p.y;
                    if (now<lo-1e-8 || now+external_bound*lag>hi+1e-8) ++unsafe_tail;
                }
                stale_reserved_holds+=!fresh;
                next=stored[step]; --reserved;
            } else for (int i=0;i<w.n;++i)
                if (std::abs(s[i].p.x)<block_radius || std::abs(s[i].v)>1e-10) ++d.unverified;
        }
        if (eligible && launched[active]<0 && std::abs(next[active].v)>1e-9) launched[active]=at;
        audit_stream(x,s,next,at,dt,m);
        ++m.decisions; m.time=at+dt;
        if (m.contacts || m.unresolved) break;
        history.x.push_back(s); history.u.push_back(next); history.roster.push_back(live);
        advance_fleet(w,s,next,live);
        if (eligible && reserved==0 && s[active].p.x>=.99 &&
            mag(s[active].p-w.goals[active])<=.15 && std::abs(s[active].v)<=.10) {
            finished[active]=at+dt; ++m.completed; ++active;
            warm.valid=false;
        }
    }
    const double results[]={m.pair,m.wall,m.external,m.time,m.first_contact,m.cert_margin,d.age_max,
        double(m.contacts),double(m.unresolved),double(m.completed),double(m.decisions),double(m.first_a),double(m.first_b),
        double(d.loss),double(d.repeated),double(d.aged),double(d.late),double(d.unverified),
        double(m.retention_fail+unsafe_tail),double(m.outside),double(nesting),double(issued),
        double(fresh_slots),double(padded_slots),double(d.cmpc_evaluations),double(d.cmpc_fail),
        double(d.cmpc_shared),double(d.cmpc_branching),double(d.cmpc_distinct),double(m.rejected),
        double(stale_launches),double(stale_reserved_holds)};
    auto* end=std::copy(std::begin(results),std::end(results),out);
    end=std::copy(finished.begin(),finished.end(),end);
    std::copy(launched.begin(),launched.end(),end);
}
} // namespace

P05_EXPORT int check_stream_start(const double* a) { return stream_start(Stream(a)); }
P05_EXPORT void run_stream(const double* a,int controller,double* out) { stream_rollout(Stream(a),controller,out); }
P05_EXPORT int check_stream_theorem() {
    double a[8]{};
    a[1]=.125;
    for (double h:{5.,7.,9.,11.,14.,20.}) {
        a[0]=h;
        const Stream x(a);
        for (double lag:{.5,static_lag}) {
            const double width=std::max(0.,h-lag-stroke_steps*dt-2*block_radius/external_bound);
            for (double bay:bays) {
                const double passed=a[1]+bay/external_bound+block_radius/external_bound;
                if (block_clear(x,passed,lag,bay)) return 1;
                if (block_clear(x,passed+width,lag,bay)) return 2;
                int count=0;
                for (int k=0;k<4*h;++k) {
                    const double t=k*dt;
                    count+=screen_block(stream_capture(x,k,t),lag,bay);
                }
                if ((width==0 && count!=0) || (width>dt && count==0)) return 3;
                if (width>0 && !block_clear(x,passed+width/2,lag,bay)) return 4;
            }
        }
    }
    return 0;
}
