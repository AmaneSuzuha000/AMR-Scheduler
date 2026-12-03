// Geometry, ramped dynamics, audit and legacy laws ported from P05 v6/W5.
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
V yaw_derivative(State s,Command u) {
    const double z=u.w*dt*.5, z2=z*z;
    const V e=axis(s.q+z);
    const double sinc=std::abs(z)<.001 ? 1-z2/6+z2*z2/120 : std::sin(z)/z;
    const double moment=std::abs(z)<.001 ? z*(1./3-z2/30+z2*z2/840) :
        (std::sin(z)-z*std::cos(z))/z2;
    const double dm=std::abs(z)<.001 ? 1./3-z2/10+z2*z2/168 : sinc-2*moment/z;
    const double a=.5*(s.v+u.v)*dt, b=.5*(u.v-s.v)*dt;
    return (e*(-a*moment-b*moment)+perp(e)*(a*sinc+b*dm))*(dt*.5);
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
struct LinearTravel { V c,dv,dw; double v0,w0,ev,ew; };
LinearTravel tangent(State s,Box b,Command ref,double wl,double wh) {
    const double v=(b.lo+b.hi)/2,w=clip(ref.w,wl,wh);
    const V d=travel(s,{v,w},dt);
    const V dv=travel(s,{v+.5,w},dt)-travel(s,{v-.5,w},dt);
    const V dw=yaw_derivative(s,{v,w});
    return {d-dv*v-dw*w,dv,dw,v,w,(b.hi-b.lo)/2,std::max(w-wl,wh-w)};
}
// Taylor bound on all speeds and yaw rates in the QP trust box. Cross
// derivative bound integral t^2/dt and yaw second derivative integral v*t^2.
Plane support(const LinearTravel& lin,V n,double request,double max_speed) {
    const double remainder=dt*dt/3*lin.ev*lin.ew+max_speed*dt*dt*dt/6*lin.ew*lin.ew+1e-9;
    return {{dot(n,lin.dv),dot(n,lin.dw)},request-dot(n,lin.c)+remainder};
}
Outcome endpoint_qp(const View& v,Command ref,bool cbf,double anchor,double speed_cap=1e9) {
    const State s=v.self;
    Box b=bounds(s,v.f);
    b.lo=std::max(b.lo,-speed_cap); b.hi=std::min(b.hi,speed_cap);
    if (b.lo>b.hi) return {reachable(s,v.f,{}),true};
    const double yaw=clip(anchor,-b.w,b.w), wl=std::max(-b.w,yaw-.48), wh=std::min(b.w,yaw+.48);
    const LinearTravel lin=tangent(s,b,{ref.v,yaw},wl,wh);
    const double max_speed=std::max({std::abs(b.lo),std::abs(b.hi),std::abs(s.v)});
    const V target{ref.v,ref.w};
    Polygon poly{{b.lo,wl},{b.hi,wl},{b.hi,wh},{b.lo,wh}};
    bool feasible=ref.v>=b.lo && ref.v<=b.hi && ref.w>=wl && ref.w<=wh;
    constexpr double alpha=.31;
    for (const auto& o:v.other) {
        const V p=s.p-o.s.p;
        const double d=mag(p);
        if (d>3.6) continue;
        const V n=unit(p);
        const double gap=d-v.f.r-o.f.r-skin;
        const double predicted=dot(n,travel(o.s,{o.s.v,o.s.w},dt));
        const double share=o.reciprocal?.5:1.;
        const double inflated=v.f.r+o.f.r+skin+dt*(std::abs(s.v)+std::abs(o.s.v))+
            s.v*s.v/(2*v.f.brake)+o.s.v*o.s.v/(2*o.f.brake);
        const double request=cbf ? -alpha*gap*share+(o.reciprocal?0:predicted) :
            share*(inflated-d)+(o.reciprocal?0:std::max(0.,predicted));
        const Plane h=support(lin,n,request,max_speed);
        feasible=feasible && dot(h.n,target)>=h.b;
        cut(poly,h);
    }
    for (const auto& wall:v.walls) {
        const V p=s.p-closest(s.p,wall);
        const double d=mag(p);
        if (d>2.5) continue;
        const double gap=d-v.f.r-skin;
        const double inflated=v.f.r+skin+dt*std::abs(s.v)+s.v*s.v/(2*v.f.brake);
        const Plane h=support(lin,unit(p),cbf ? -alpha*gap : inflated-d,max_speed);
        feasible=feasible && dot(h.n,target)>=h.b;
        cut(poly,h);
    }
    if (feasible) return {ref,false};
    if (poly.empty()) return {reachable(s,v.f,{}),true};
    const V a=nearest(poly,target);
    return {{a.x,a.y},false};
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
    bool crossing() const { return scene==1; }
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
void audit_step(const World& w,const States& s,const Commands& u,const Live& live,double time,int fault,Metrics& m) {
    // Split the intruder's exact constant-velocity trajectory at release and exit.
    const double speed=(fault&1)?1.30*external_bound:w.speed;
    const double exit_time=w.depart+(w.exit_y-w.entry)/std::max(speed,1e-10);
    for (int part=0;part<5;++part) {
        const double lo=part*dt/5,hi=(part+1)*dt/5;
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
    if (!w.crossing()) return t;
    t.now=reach(w,stamp,lag);
    for (int k=0;k<plan_length;++k) t.intervals[k]=reach(w,t.now,(k+1)*dt);
    return t;
}
bool certify_step(const World& w,const States& s,const Commands& u,const Live& live,
                  const Belief& b,double& lower,const Padding& pad={}) {
    for (int i=0;i<w.n;++i) if (live[i]) {
        const Spec f=w.type(i);
        const auto bounded=reachable(s[i],f,u[i]);
        if (std::abs(bounded.v-u[i].v)>1e-9 || std::abs(bounded.w-u[i].w)>1e-9) return false;
        const auto safe=[&](State o,Command v,const Segment* wall,double radius) {
            const auto c=swept(s[i],u[i],o,v,wall,radius+pad[i],0,dt,proof_pad,7,false);
            if (c.unresolved) return false;
            lower=std::min(lower,c.lower);
            return true;
        };
        for (int j=i+1;j<w.n;++j) if (live[j] && !safe(s[j],u[j],nullptr,f.r+w.type(j).r+pad[j])) return false;
        for (const auto& wall:w.walls) if (!safe({},{},&wall,f.r)) return false;
        for (const auto& x:b) {
            const auto segment=lane(w,x.lo,x.hi);
            if (!safe({},{},&segment,f.r+external_spec.r)) return false;
        }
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
Outcome hybrid(const World& w,const View& v,Command ref,const Belief& b) {
    auto o=orca(v,ref);
    double cap=1e9;
    if (!b.empty()) {
        const double speed=std::abs(v.self.v), brake=v.f.brake;
        const V direction=axis(v.self.q+o.u.w*dt*.5)*(o.u.v<0?-1.:1.);
        const V p=v.self.p;
        double distance=1e9;
        // Guard only motion toward the reachable lane occupancy. Count its
        // approach during braking in d_vis and use the calibrated dual delay.
        for (const auto& x:b) {
            const auto threat=lane(w,x.lo,std::min(w.exit_y,x.hi+external_bound*(dt+speed/brake)));
            const V q=closest(p,threat)-p;
            if (dot(q,direction)>1e-9) distance=std::min(distance,mag(q)-v.f.r-external_spec.r-skin);
        }
        const double delay_distance=.5*speed;
        cap=std::sqrt(2*brake*std::max(0.,distance-delay_distance));
        o.u.v=clip(o.u.v,-cap,cap);
    }
    const auto clipped=endpoint_qp(v,reachable(v.self,v.f,o.u),false,o.u.w,cap);
    return {clipped.u,o.infeasible||clipped.infeasible};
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
                      const Commands& proposal,const Tube& env,int controller,Candidate fallback,Metrics& m,
                       const Padding& pad={}) {
    if (controller==5) {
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
    Candidate best=fallback;
    bool changed=false;
    const auto consider=[&](double scale,double offset,double yaw,int solo) {
        auto trial=candidate(w,start,live,in,proposal,env,horizon,scale,offset,yaw,solo,nullptr,pad);
        if (!trial.safe) ++m.rejected;
        else if (!best.safe || trial.score<best.score-1e-8) { best=trial; changed=true; }
    };
    consider(1.,w.scene==0?.55:.42,0,-1);
    consider(1.,0.,0,-1);
    consider(.65,.65,0,-1);
    consider(.55,0.,0,-1);
    const int rejected_before=m.rejected;
    if (w.scene!=3) {
        consider(.75,.52,-.30,-1);
        consider(.75,.52,.30,-1);
        if (!changed || m.rejected>rejected_before) for (int i=0;i<w.n;++i)
            if (live[i] && in[i].limit>0) consider(.85,.48,0,i);
    }
    m.shifted+=!changed;
    return best;
}


// Four paired bases. Controls are generated before the filter sees the proposal.
enum Controller {
    goal_bare, goal_filtered, orca_bare, orca_filtered, cmpc_bare, cmpc_filtered,
    bvc_bare, bvc_filtered, viability, hybrid_guard, legacy
};
enum Fault { normal, overspeed, packet_loss, frame_freeze, sequence_only, byzantine };
constexpr double outage_begin=1.25, outage_end=9.25, age_bound=8.25;

struct Frame {
    bool received=false;
    int sequence=-1;
    double stamp=-dt;
    State exterior{};
    Live seen{};
    Live visible_peers{};
    bool has_detection() const {
        return std::any_of(seen.begin(),seen.end(),[](bool v){return v;});
    }
};
Frame capture(const World& w,const States& obs,const Live& live,double stamp,int fault) {
    Frame frame{true,int(stamp/dt),stamp,w.external(stamp,fault==overspeed?1:0)};
    for (int i=0;i<w.n;++i) if (live[i]) {
        frame.seen[i]=visible(obs[i].p,frame.exterior.p,w);
        for (int j=0;j<w.n;++j) if (j!=i && live[j] && visible(obs[j].p,obs[i].p,w))
            frame.visible_peers[i]=true;
    }
    return frame;
}
Frame transport(Frame current,const Frame& previous,int fault) {
    if (current.stamp<outage_begin || current.stamp>=outage_end) return current;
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
            current.visible_peers=previous.visible_peers;
            return current;
        }
        default: return current;
    }
}
struct Diagnostics {
    double age_max=0, pad_max=0, phantom_growth_max=0, first_miss=-1;
    int loss=0, repeated=0, changed_sequence_old_stamp=0, aged=0, late=0, fallback_aged=0,
        unverified=0, replacement=0, modified_ticks=0, accepted_frames=0,
        cmpc_shared=0, cmpc_branching=0, cmpc_distinct=0, posterior_rejections=0, first_modified_tick=-1;
};
struct Tracker {
    double stamp=0;
    int sequence=-1;
    Belief posterior;
    Live tracked_peers{};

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
        tracked_peers=frame.visible_peers;
        ++d.accepted_frames;
    }
};
Padding stale_padding(const World& w,const Tracker& tracker,double time) {
    Padding pad{};
    const double excess=std::max(0.,time-tracker.stamp-dt);
    for (int i=0;i<w.n;++i) if (tracker.tracked_peers[i]) pad[i]=w.type(i).v*excess;
    return pad;
}

// Section IV of 05-OCCMPC adapted to a mapped lane and joint template search.
// Wall-end rays are the tangents of segment occluders. Use both boundaries of
// each intersected shadow interval as risk-circle centers. Travel-time based
// radii are cropped to this benchmark's finite prediction horizon, with the
// immutable actuation prefix and measurement lag included in the radius.
constexpr int cmpc_horizon=8, common_steps=2;
constexpr std::array<double,3> branch_speed{0.,.575,1.15};
struct RiskCircle { V center; double distance; };
std::vector<RiskCircle> risk_circles(const World& w,const Belief& shadow_lanes,
                                      const States& start,const Live& live) {
    std::vector<RiskCircle> circles;
    for (const auto& x:shadow_lanes) for (const double y:{x.lo,x.hi}) {
        if (!circles.empty() && circles.back().center.y==y) continue;
        const V center{w.rail,y};
        double distance=1e9;
        for (int i=0;i<w.n;++i) if (live[i]) distance=std::min(distance,mag(start[i].p-center));
        circles.push_back({center,distance});
    }
    std::stable_sort(circles.begin(),circles.end(),[](RiskCircle a,RiskCircle b){return a.distance<b.distance;});
    if (circles.size()>8) circles.resize(8);
    return circles;
}
struct Profile { double scale, offset, yaw; int solo; };
constexpr std::array<Profile,6> profiles{{
    {1.,.52,0,-1},{1.,0,0,-1},{.65,.65,0,-1},{.55,0,0,-1},
    {.75,.52,-.30,-1},{.75,.52,.30,-1}
}};
struct Branch {
    States states;
    std::array<Commands,cmpc_horizon> controls{};
    double cost=0;
};
struct Prediction {
    const World& world;
    const Intents& intents;
    const Live& live;
    const std::vector<RiskCircle>& circles;
    State ext;
    bool detected;
    double age_at_apply;
    double reference_speed;
};
bool cmpc_segment(Branch& path,const Prediction& p,Profile profile,int first,int end,double speed) {
    const World& w=p.world;
    for (int k=first;k<end;++k) {
        Commands u{};
        for (int i=0;i<w.n;++i) if (p.live[i]) {
            const State s=path.states[i];
            const Spec f=w.type(i);
            const auto intent=p.intents[i];
            const auto preferred=nominal(s,f,intent);
            auto target=Command{};
            if (intent.limit!=0 && (profile.solo<0 || profile.solo==i)) {
                target=right_ref(w,i,s,intent,profile.offset);
                target.v*=profile.scale;
                target.w+=profile.yaw;
            }
            u[i]=reachable(s,f,target);
            const double dv=u[i].v-s.v, error=u[i].v-preferred.v;
            if (intent.limit>0) path.cost+=.07*dv*dv+.12*error*error+.008*u[i].w*u[i].w;
        }
        double lower=1e9;
        if (!certify_step(w,path.states,u,p.live,{},lower)) return false;
        // A seen obstacle is common to all branches. Predict observed drift
        // using a swept lane segment over this hold, capped at lane end.
        const double lag=p.age_at_apply+k*dt;
        const double y0=std::min(w.exit_y,p.ext.p.y+p.ext.v*lag);
        const double y1=std::min(w.exit_y,p.ext.p.y+p.ext.v*(lag+dt));
        const auto observed=lane(w,y0,y1);
        for (int i=0;i<w.n;++i) if (p.live[i]) {
            const State s=path.states[i];
            const double radius=w.type(i).r+external_spec.r;
            if (p.detected && swept(s,u[i],{},{},&observed,radius,0,dt,proof_pad,7,false).unresolved)
                return false;
            if (speed>0) for (const auto& risk:p.circles) {
                const Segment disc{risk.center,risk.center};
                const double arrival=risk.distance/(p.reference_speed+1e-4);
                const double elapsed=p.age_at_apply+std::min((k+1)*dt,arrival);
                const double pad=speed*elapsed;
                if (swept(s,u[i],{},{},&disc,radius+pad,0,dt,proof_pad,7,false).unresolved) return false;
            }
        }
        path.controls[k]=u;
        advance_fleet(w,path.states,u,p.live);
    }
    if (end==cmpc_horizon) for (int i=0;i<w.n;++i) if (p.live[i] && p.intents[i].limit>0)
        path.cost+=1.2*mag(path.states[i].p-p.intents[i].goal);
    return true;
}
Commands cmpc(const Prediction& prediction,const States& start,Diagnostics& d,Metrics& m) {
    // Enumerate a shared two-hold control prefix and independent suffixes.
    // This solves the consensus equality exactly over the finite template
    // set. All risk hypotheses must admit a continuation of that prefix.
    const bool branched=!prediction.circles.empty();
    const Profile stop{0.,0.,0.,max_agents};
    std::vector<Profile> controls(profiles.begin(),profiles.end());
    controls.push_back(stop);
    for (int i=0;i<prediction.world.n;++i) if (prediction.live[i] && prediction.intents[i].limit>0)
        controls.push_back({.85,.48,0.,i});
    Commands best{};
    double score=1e30;
    bool selected_distinct=false;
    for (const Profile prefix:controls) {
        Branch shared{start};
        if (!cmpc_segment(shared,prediction,prefix,0,common_steps,branched?branch_speed.back():0.)) continue;
        double total=0;
        bool feasible=true;
        Branch previous{};
        bool distinct=false;
        for (size_t b=0;b<(branched?branch_speed.size():1);++b) {
            Branch best_branch{};
            best_branch.cost=1e30;
            const auto consider=[&](Profile suffix) {
                Branch trial=shared;
                if (cmpc_segment(trial,prediction,suffix,common_steps,cmpc_horizon,branch_speed[b]) &&
                        trial.cost<best_branch.cost) best_branch=trial;
            };
            // Without a shadow use the same profile throughout the horizon.
            if (!branched) consider(prefix);
            else for (const auto suffix:controls) consider(suffix);
            if (best_branch.cost==1e30) { feasible=false; break; }
            if (b>0 && !distinct) for (int k=common_steps;k<cmpc_horizon;++k) {
                for (int i=0;i<prediction.world.n;++i) {
                    const Command a=previous.controls[k][i], z=best_branch.controls[k][i];
                    distinct|=std::abs(a.v-z.v)+std::abs(a.w-z.w)>1e-8;
                }
            }
            previous=best_branch;
            total+=best_branch.cost;
        }
        if (feasible && total<score) { score=total; best=shared.controls[0]; selected_distinct=distinct; }
    }
    if (score<1e30) {
        ++d.cmpc_shared;
        d.cmpc_branching+=branched;
        d.cmpc_distinct+=selected_distinct;
        return best;
    }
    ++m.infeasible;
    for (int i=0;i<prediction.world.n;++i) if (prediction.live[i])
        best[i]=reachable(start[i],prediction.world.type(i),{});
    return best;
}

Candidate verify_replacement(const World& w,const States& start,const Live& live,const Intents& in,
                             const Commands& proposal,const Tube& env,const Padding& pad,Metrics& m) {
    for (double scale:{1.,.65,.30}) {
        const auto trial=candidate(w,start,live,in,proposal,env,1,scale,-1,0,-1,nullptr,pad);
        if (trial.safe) return trial;
        ++m.rejected;
    }
    for (int i=0;i<w.n;++i) if (live[i] && in[i].limit>0) {
        const auto trial=candidate(w,start,live,in,proposal,env,1,.8,-1,0,i,nullptr,pad);
        if (trial.safe) return trial;
        ++m.rejected;
    }
    return {};
}
void rollout(const World& w,int controller,int fault,double* out,double* clock,double* proposals) {
    Metrics m;
    Diagnostics d;
    Dock dock;
    States s=w.init,obs=s;
    Commands queued{},last{};
    Live live{}; std::fill_n(live.begin(),w.n,true);
    Live observed_live=live;
    const bool filtered=controller<viability && controller%2==1;
    const bool formal=filtered || controller==viability || controller==legacy;
    const bool old=controller==legacy;
    const bool use_cmpc=controller==cmpc_bare || controller==cmpc_filtered;
    Tracker tracker;
    Belief legacy_posterior;
    if (w.crossing()) {
        tracker.posterior.push_back({w.entry_lo,w.entry_hi});
        legacy_posterior=tracker.posterior;
    }
    Frame held;
    Plan stored{};
    double legacy_stamp=0;
    const auto launch=tube(w,tracker.posterior,0);
    double lower=1e9;
    m.initial=certify_step(w,s,queued,live,launch.intervals[0],lower)&&terminal(w,s,live,launch,lower);
    std::array<double,max_agents> slow{},still{},record_distance{};
    std::array<V,max_agents> old_goal{};
    Intents in{};
    for (int k=0;k<w.steps;++k) {
        const double time=k*dt, stamp=std::max(0.,time-dt);
        if (w.scene==3) dock.update(w,obs,s,live,time,m);
        else for (int i=0;i<w.n;++i) if (live[i] && mag(s[i].p-w.goals[i])<.22) {
            live[i]=false; ++m.completed; m.completion_s+=time;
        }
        if (std::none_of(live.begin(),live.end(),[](bool x){return x;})) break;
        const auto start_clock=clock?std::chrono::steady_clock::now():std::chrono::steady_clock::time_point{};
        Frame frame;
        if (w.crossing()) {
            const Frame raw=capture(w,obs,observed_live,stamp,fault);
            if (stamp<outage_begin) held=raw;
            frame=transport(raw,held,fault);
            const bool black=(fault==packet_loss || fault==frame_freeze) && stamp>=outage_begin && stamp<outage_end;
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
        const bool aged=age>dt;
        d.aged+=aged;
        d.late+=age>age_bound;
        d.age_max=std::max(d.age_max,age);
        if (w.crossing()) {
            const double now=w.external(time,fault==overspeed?1:0).p.y;
            const double at_stamp=w.external(stamp,fault==overspeed?1:0).p.y;
            const int missed=int(!contains(reach(w,belief,stamp-anchor),at_stamp))+
                int(!contains(reach(w,belief,age),now));
            m.outside+=missed;
            if (missed && d.first_miss<0) d.first_miss=time;
            for (const auto& x:belief) {
                const double nominal_front=std::min(w.exit_y,x.hi+external_bound*std::min(dt,age));
                const double inflated_front=std::min(w.exit_y,x.hi+external_bound*age);
                d.phantom_growth_max=std::max(d.phantom_growth_max,inflated_front-nominal_front);
            }
        }
        // The extra hold is the immutable actuation delay. Elapsed age
        // contains nominal perception age and the exact excess over it.
        const double extra_age=std::max(0.,age-dt);
        const double nominal_lag=std::min(age,dt)+dt;
        const Tube env=formal?tube(w,belief,nominal_lag+extra_age):Tube{};
        States apply{};
        for (int i=0;i<w.n;++i) if (live[i]) {
            const State estimate=k?advance(obs[i],last[i]):obs[i];
            apply[i]=advance(estimate,queued[i]);
            in[i]=w.scene==3?dock.intent(w,i,apply[i]):Intent{w.goals[i],w.type(i).v,false,w.init[i].q};
        }
        const bool stamp_matches=frame.received && frame.stamp==stamp;
        const bool delivered=stamp_matches && frame.has_detection();
        State extrapolated=frame.exterior;
        extrapolated.p.y+=extrapolated.v*(time+dt-stamp);
        Commands next{};
        if (use_cmpc) {
            const auto circles=risk_circles(w,delivered?Belief{}:belief,apply,live);
            double max_speed=0;
            for (int i=0;i<w.n;++i) if (live[i]) max_speed=std::max(max_speed,w.type(i).v);
            next=cmpc({w,in,live,circles,frame.exterior,delivered,time+dt-stamp,max_speed},apply,d,m);
        } else for (int i=0;i<w.n;++i) if (live[i]) {
            const auto ref=nominal(apply[i],w.type(i),in[i]);
            const bool visible_external=frame.seen[i] && (old || stamp_matches);
            const View view=local_view(w,i,apply,obs,observed_live,extrapolated,visible_external);
            Outcome a{reachable(apply[i],w.type(i),ref),false};
            switch (controller) {
                case orca_bare: case orca_filtered: a=orca(view,ref); break;
                case bvc_bare: case bvc_filtered: a=endpoint_qp(view,ref,false,ref.w); break;
                case hybrid_guard: a=hybrid(w,view,ref,reach(w,belief,age+dt)); break;
                case legacy: a=orca(view,right_ref(w,i,apply[i],in[i],w.scene==0?.58:.44)); break;
                default: break;
            }
            next[i]=in[i].limit==0?reachable(apply[i],w.type(i),{}):a.u;
            m.infeasible+=a.infeasible;
        }
        if (proposals) for (int i=0;i<w.n;++i) {
            proposals[(k*w.n+i)*2]=next[i].v;
            proposals[(k*w.n+i)*2+1]=next[i].w;
        }
        if (formal) {
            const auto proposal=next;
            const auto fallback=candidate(w,apply,live,in,proposal,env,0,0,0,0,-1,&stored);
            m.retention_fail+=!fallback.safe;
            Candidate chosen;
            const auto pad=w.crossing() && !old?stale_padding(w,tracker,time):Padding{};
            d.pad_max=std::max(d.pad_max,*std::max_element(pad.begin(),pad.end()));
            if (filtered) {
                if (age<=age_bound) chosen=verify_replacement(w,apply,live,in,proposal,env,pad,m);
                if (!chosen.safe) { chosen=fallback; ++m.shifted; d.fallback_aged+=aged; }
                else ++d.replacement;
            } else {
                const int shifts=m.shifted;
                chosen=choose_reference_plan(w,apply,live,in,proposal,env,old?5:6,fallback,m,pad);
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
                next=stored[0]; stored=shifted(stored);
            }
            bool modified=false;
            for (int i=0;i<w.n;++i) if (live[i]) {
                const bool diff=proposal[i].v!=next[i].v || proposal[i].w!=next[i].w;
                m.forced+=diff;
                modified|=diff;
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
        audit_step(w,s,queued,live,time,fault==overspeed?1:0,m);
        m.time=time+dt;
        if (m.contacts || m.unresolved) break;
        obs=s; observed_live=live;
        for (int i=0;i<w.n;++i) if (live[i]) m.distance+=dt*(std::abs(s[i].v)+std::abs(queued[i].v))*.5;
        advance_fleet(w,s,queued,live);
        last=queued; queued=next;
    }
    const double results[]={m.pair,m.wall,m.external,m.stall,m.mutual,m.livelock,m.queue,m.max_queue,m.time,m.distance,
        m.completion_s,m.first_contact,m.cert_margin,d.age_max,d.pad_max,d.phantom_growth_max,d.first_miss,
        double(m.contacts),double(m.unresolved),double(m.completed),double(m.infeasible),double(m.rejected),
        double(m.shifted),double(m.retention_fail),double(m.outside),double(m.contradictions),double(m.dropout),
        double(m.attempts),double(m.failures),double(m.recovered),double(m.aborted),double(m.initial),
        double(m.first_a),double(m.first_b),double(m.decisions),double(m.forced),double(m.terminal_checks),
        double(d.loss),double(d.repeated),double(d.changed_sequence_old_stamp),double(d.aged),double(d.late),
        double(d.fallback_aged),double(d.unverified),double(d.replacement),double(d.modified_ticks),
        double(d.accepted_frames),double(d.cmpc_shared),double(d.cmpc_branching),double(d.cmpc_distinct),
        double(d.posterior_rejections),double(d.first_modified_tick)};
    std::copy(std::begin(results),std::end(results),out);
}

} // namespace

extern "C" __declspec(dllexport) void run_episode(const double* world,int ctrl,int fault,
                                                    double* metrics,double* clocks,double* proposals) {
    rollout(load(world),ctrl,fault,metrics,clocks,proposals);
}
extern "C" __declspec(dllexport) int check_start(const double* world) {
    const auto w=load(world);
    Live live{};
    std::fill_n(live.begin(),w.n,true);
    const auto env=tube(w,w.crossing()?Belief{{w.entry_lo,w.entry_hi}}:Belief{},0);
    double margin=1e9;
    Metrics m;
    audit_step(w,w.init,{},live,0,0,m);
    return !m.contacts && !m.unresolved && certify_step(w,w.init,{},live,env.intervals[0],margin) &&
           terminal(w,w.init,live,env,margin);
}
extern "C" __declspec(dllexport) int check_kernel() {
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
    return 0;

    // Sensor tests use an admissible lane and exercise heartbeat metadata
    // separately from payload plausibility and from the physical auditor.
    w.scene=1; w.walls.clear(); w.n=2; w.types={0,1};
    w.exit_y=8; w.entry=-7; w.speed=1.; w.depart=0;
    States observers{};
    observers[0].p={-2.5,-5}; observers[1].p={2.5,-5};
    live[1]=true;
    const Frame captured=capture(w,observers,live,1.,normal);
    const Frame newer=capture(w,observers,live,1.25,normal);
    for (int fault:{packet_loss,frame_freeze,sequence_only,byzantine}) {
        Tracker tracker;
        tracker.posterior.push_back({-7.5,-6.25});
        Diagnostics d;
        Metrics m;
        tracker.update(w,captured,observers,live,1.,d,m);
        const auto physical=reach(w,tracker.posterior,1.);
        const Frame received=transport(newer,captured,fault);
        tracker.update(w,received,observers,live,1.25,d,m);
        if (tracker.stamp!=(fault==byzantine?1.25:1.) || d.accepted_frames!=(fault==byzantine?2:1)) return 12;
        if (fault==packet_loss && d.loss!=1) return 13;
        if (fault==frame_freeze && d.repeated!=1) return 14;
        if (fault==sequence_only && d.changed_sequence_old_stamp!=1) return 15;
        const auto next=reach(w,tracker.posterior,2.-tracker.stamp);
        if (!contains(physical,next.front().lo) || !contains(physical,next.back().hi)) return 16;
        if (fault!=byzantine && std::abs(stale_padding(w,tracker,1.5)[0]-.25*spec[0].v)>1e-9) return 17;
        if (fault==byzantine && contains(tracker.posterior,newer.exterior.p.y)) return 18;
    }
    // An inflated fresh trial can fail while an already verified physical
    // stopping plan remains safe at the identical absolute future times.
    w.scene=0; w.n=1; live[1]=false; w.walls={wall};
    if (candidate(w,approach,live,in,good,no_intruder,0,0,0,0,-1,&tail,Padding{.3}).safe) return 19;
    Metrics fallback_metrics;
    if (verify_replacement(w,approach,live,in,good,no_intruder,Padding{.3},fallback_metrics).safe) return 20;
    if (!candidate(w,approach,live,in,good,no_intruder,0,0,0,0,-1,&tail).safe) return 21;
    w.scene=1; w.walls.clear(); w.n=1;
    States branch_start{};
    branch_start[0]={{-4.55,0},0,.91,0};
    in[0]={{3,0},.91,false,0};
    const std::vector<RiskCircle> circles{{{0,0},4.55}};
    Diagnostics branches;
    Metrics branch_metrics;
    cmpc({w,in,live,circles,{},false,.5,.91},branch_start,branches,branch_metrics);
    if (branches.cmpc_branching!=1 || branches.cmpc_distinct!=1) return 22;
    return 0;
}
