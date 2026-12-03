// Geometry, integration and five decision laws ported from the W5 benchmark.
#include <algorithm>
#include <array>
#include <cmath>
#include <chrono>
#include <cstdint>
#include <limits>
#include <vector>

namespace {
constexpr double dt=.25, sub=dt/5, pi=3.141592653589793, skin=.07;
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

bool stop_envelope(State s,Spec f,const std::vector<Neighbor>& others,const std::vector<Segment>& walls) {
    const V velocity=axis(s.q)*s.v;
    const V stop=velocity*(dt+std::abs(s.v)/(2*f.brake));
    for (const auto& o:others) {
        const V p=s.p-o.s.p;
        const V n=unit(p);
        const V their=axis(o.s.q)*o.s.v;
        const double look=o.reciprocal?dt+std::abs(o.s.v)/(2*o.f.brake):dt+std::abs(s.v)/f.brake;
        const double reserve=std::max(0.,-dot(n,stop))+std::max(0.,dot(n,their)*look);
        if (mag(p)<f.r+o.f.r+skin+reserve) return false;
    }
    for (const auto& wall:walls)
        if (segment_distance({s.p,s.p+stop},wall)<f.r+skin) return false;
    return true;
}
bool predicted_safe(State start,Command u,Spec f,const std::vector<Neighbor>& others,
                    const std::vector<Segment>& walls) {
    const State end=advance(start,u);
    const double pad=skin+chord_error(start,u,dt);
    for (const auto& o:others) {
        const Command drift{o.s.v,o.s.w};
        if (relative_distance(start.p-o.s.p,end.p-advance(o.s,drift).p)<
                f.r+o.f.r+pad+chord_error(o.s,drift,dt)) return false;
    }
    for (const auto& wall:walls)
        if (segment_distance({start.p,end.p},wall)<f.r+pad) return false;
    return true;
}
Outcome adaptive(const View& v,Command ref) {
    auto future=v.other;
    for (auto& o:future) o.s=advance(o.s,{o.s.v,o.s.w});
    for (double scale:{1.,.8,.6,.4,.2,0.}) {
        const Command u=reachable(v.self,v.f,{ref.v*scale,ref.w});
        if (predicted_safe(v.self,u,v.f,v.other,v.walls) &&
            stop_envelope(advance(v.self,u),v.f,future,v.walls)) return {u,false};
    }
    return {reachable(v.self,v.f,{}),true};
}
Outcome mpc(const View& v,V goal,Command ref) {
    constexpr int horizon=5;
    std::array<std::vector<Neighbor>,horizon+1> future;
    future[0]=v.other;
    for (int k=1;k<=horizon;++k) {
        future[k]=future[k-1];
        for (auto& o:future[k]) o.s=advance(o.s,{o.s.v,o.s.w});
    }
    double best=1e30;
    Command first=reachable(v.self,v.f,{});
    const V axis_goal=unit(goal-v.self.p);
    for (double scale:{1.,.72,.42,0.}) for (double bias:{0.,-.28,.28,-.56,.56}) {
        State s=v.self;
        Command u0{};
        double cost=0;
        bool safe=true;
        for (int k=0;k<horizon;++k) {
            const double distance=mag(goal-s.p);
            const double w_track=k==0 || distance<.16 || std::abs(ref.v)<1e-7 ? ref.w :
                reference(s,v.f,goal,v.f.v,ref.v<0,s.q).w;
            const double target_v=std::copysign(std::min(std::abs(ref.v),1.65*distance)*scale,ref.v);
            const Command u=reachable(s,v.f,{target_v,w_track+bias*(1-.12*k)});
            if (!predicted_safe(s,u,v.f,future[k],v.walls)) { safe=false; break; }
            if (k==0) u0=u;
            const double dv=u.v-ref.v, dw=u.w-w_track;
            const State next=advance(s,u);
            cost+=.16*dv*dv+.045*dw*dw+.09*(u.v-s.v)*(u.v-s.v)+.025*(u.w-s.w)*(u.w-s.w)
                -.46*dot(next.p-s.p,axis_goal);
            s=next;
        }
        if (safe && stop_envelope(s,v.f,future[horizon],v.walls)) {
            cost+=.46*mag(s.p-goal);
            if (cost<best) { best=cost; first=u0; }
        }
    }
    return {first,best==1e30};
}

constexpr double proof_pad=.004, external_bound=1.15, sense_range=5.8;
constexpr Spec external_spec{.28,external_bound,0,0,0,0};
constexpr int horizon=5, plan_length=horizon+6, frame_width=16;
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
    World w{int(a[0]),int(a[1]),int(a[2]),a[4],a[5],a[6],a[7],a[8],a[9],a[10],a[11],a[12],a[13],a[14]};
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
                  const Belief& b,double& lower) {
    for (int i=0;i<w.n;++i) if (live[i]) {
        const Spec f=w.type(i);
        const auto bounded=reachable(s[i],f,u[i]);
        if (std::abs(bounded.v-u[i].v)>1e-9 || std::abs(bounded.w-u[i].w)>1e-9) return false;
        const auto safe=[&](State o,Command v,const Segment* wall,double radius) {
            const auto c=swept(s[i],u[i],o,v,wall,radius,0,dt,proof_pad,7,false);
            if (c.unresolved) return false;
            lower=std::min(lower,c.lower);
            return true;
        };
        for (int j=i+1;j<w.n;++j) if (live[j] && !safe(s[j],u[j],nullptr,f.r+w.type(j).r)) return false;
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
bool terminal(const World& w,const States& s,const Live& live,const Tube& env,double& lower) {
    for (int i=0;i<w.n;++i) if (live[i]) {
        if (std::abs(s[i].v)>1e-10 || std::abs(s[i].w)>1e-10) return false;
        // The unbounded-time reach closure starts at the same lowest possible
        // position, since the admissible intruder may stop or wait indefinitely.
        if (!env.now.empty()) {
            const auto future=lane(w,env.now.front().lo,w.exit_y);
            const double gap=mag(s[i].p-closest(s[i].p,future))-w.type(i).r-external_spec.r;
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
                    const Plan* supplied) {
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
        if (!certify_step(w,s,u,live,env.intervals[k],c.margin)) return c;
        if (k<horizon) for (int i=0;i<w.n;++i) if (live[i] && in[i].limit>0) {
            const double dv=u[i].v-s[i].v;
            const V move=travel(s[i],u[i],dt);
            c.score+=.028*dv*dv+.008*u[i].w*u[i].w-.09*dot(move,rightward(w,i))*side_gain(w,i,s[i]);
        }
        advance_fleet(w,s,u,live);
        if (k==horizon-1) for (int i=0;i<w.n;++i) if (live[i] && in[i].limit>0)
            c.score+=mag(in[i].goal-s[i].p);
    }
    c.safe=terminal(w,s,live,env,c.margin);
    return c;
}
Candidate choose_plan(const World& w,const States& start,const Live& live,const Intents& in,
                      const Commands& proposal,const Tube& env,int controller,Candidate fallback,Metrics& m) {
    if (controller==5 || controller==9) {
        for (double scale:{1.,.65,.30}) {
            const auto trial=candidate(w,start,live,in,proposal,env,1,scale,-1,0,-1,nullptr);
            if (trial.safe) return trial;
            ++m.rejected;
        }
        if (controller==5) for (int i=0;i<w.n;++i) if (live[i] && in[i].limit>0) {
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
        auto trial=candidate(w,start,live,in,proposal,env,horizon,scale,offset,yaw,solo,nullptr);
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

constexpr int edge_width=10, ego_width=8, max_edges=20, hidden=16;
constexpr int graph_width=ego_width+max_edges*edge_width;
constexpr int net_weights=(edge_width+1)*hidden+hidden+1+(hidden+ego_width+1)*hidden;
constexpr int weight_count=2*net_weights+3*(hidden+1);
using Graph=std::array<double,graph_width>;
Graph graph(const World& w,const View& v,Command ref,const Belief& b) {
    Graph g{};
    const State s=v.self;
    const V axis_x=axis(s.q), axis_y=perp(axis_x);
    const std::array<double,ego_width> ego={s.v,v.f.brake,v.f.r,ref.v,ref.w,v.f.v,v.f.w,v.f.reverse};
    std::copy(ego.begin(),ego.end(),g.begin());
    using Edge=std::array<double,edge_width>;
    std::vector<Edge> edges;
    const auto add=[&](V p,V v_other,double r,int kind) {
        const V rel=p-s.p;
        const double dist=mag(rel);
        if (dist>=sense_range) return;
        Edge e{dot(rel,axis_x)/sense_range,dot(rel,axis_y)/sense_range,
            dot(v_other,axis_x)/2,dot(v_other,axis_y)/2,r,0,0,0,0,dist/sense_range};
        e[5+kind]=1;
        edges.push_back(e);
    };
    for (const auto& n:v.other) add(n.s.p,axis(n.s.q)*n.s.v,v.f.r+n.f.r,n.reciprocal?0:3);
    for (const auto& wall:w.walls) add(closest(s.p,wall),{},v.f.r,1);
    for (const auto& x:b) add(closest(s.p,lane(w,x.lo,x.hi)),{0,external_bound},v.f.r+external_spec.r,2);
    if (edges.size()>max_edges) {
        std::sort(edges.begin(),edges.end(),[](const Edge& a,const Edge& b){return a[9]<b[9];});
        edges.resize(max_edges);
    }
    for (size_t i=0;i<edges.size();++i) std::copy(edges[i].begin(),edges[i].end(),g.begin()+ego_width+i*edge_width);
    return g;
}
void neural_encode(const Graph& g,const double*& p,bool barrier,double* embedding) {
    double pool[hidden]{}, norm=1;
    const double* gate=p+(edge_width+1)*hidden;
    for (int k=0;k<max_edges;++k) {
        const double* e=g.data()+ego_width+k*edge_width;
        if (e[4]==0) continue;
        double encoded[hidden], logit=gate[hidden];
        for (int j=0;j<hidden;++j) {
            const double* row=p+j*(edge_width+1);
            double a=row[edge_width];
            for (int i=0;i<edge_width;++i) a+=row[i]*e[i];
            encoded[j]=std::tanh(a); logit+=encoded[j]*gate[j];
        }
        const double taper=1-e[9]*e[9];
        const double weight=taper*taper/(1+std::exp(-logit));
        norm+=weight;
        for (int j=0;j<hidden;++j) pool[j]+=weight*encoded[j];
    }
    p=gate+hidden+1;
    for (int j=0;j<hidden;++j) {
        const double* row=p+j*(hidden+ego_width+1);
        double a=row[hidden+ego_width];
        for (int i=0;i<hidden;++i) a+=row[i]*pool[i]/norm;
        for (int i=0;i<ego_width;++i) if (!barrier || (i!=3 && i!=4)) a+=row[hidden+i]*g[i];
        embedding[j]=std::tanh(a);
    }
    p+=hidden*(hidden+ego_width+1);
}
double readout(const double* row,const double* embedding) {
    double a=row[hidden];
    for (int i=0;i<hidden;++i) a+=row[i]*embedding[i];
    return a;
}
Command infer(const Graph& g,const double* weights,double* h) {
    double encoded[hidden];
    neural_encode(g,weights,true,encoded);
    *h=readout(weights,encoded);
    weights+=hidden+1;
    neural_encode(g,weights,false,encoded);
    return {g[3]+.80*std::tanh(readout(weights,encoded)),
            g[4]+1.10*std::tanh(readout(weights+hidden+1,encoded))};
}

Belief local_belief(const World& w,int i,const States& obs,State exterior,bool seen,double stamp) {
    if (!w.crossing()) return {};
    if (seen) return reach(w,{{exterior.p.y-std::max(0.,exterior.v)*.5,exterior.p.y-std::max(0.,exterior.v)*.5}},.5);
    Live local{}; local[i]=true;
    return reach(w,shadow(w,reach(w,{{w.entry_lo,w.entry_hi}},stamp),obs,local),.5);
}
void rollout(const World& w,int controller,int fault,const double* weights,double* out,double* clock,
             double* trace=nullptr) {
    Metrics m;
    Dock dock;
    States s=w.init,obs=s;
    Commands queued{},last{};
    Live live{}; std::fill_n(live.begin(),w.n,true);
    Live observed_live=live;
    const bool formal=controller==5||controller==6||controller==9;
    Belief posterior;
    if (w.crossing()) posterior={{w.entry_lo,w.entry_hi}};
    double last_stamp=0;
    Plan stored{};
    if (formal) {
        const auto env=tube(w,posterior,0);
        double lower=1e9;
        m.initial=certify_step(w,s,queued,live,env.intervals[0],lower)&&terminal(w,s,live,env,lower);
    }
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
        const auto start=clock?std::chrono::steady_clock::now():std::chrono::steady_clock::time_point{};
        const bool black=w.crossing() && (fault&2) && stamp>=1.25 && stamp<9.25;
        const State ext=w.crossing()?w.external(stamp,fault):State{};
        std::array<bool,max_agents> seen{};
        bool any_seen=false;
        for (int i=0;i<w.n;++i) if (observed_live[i] && w.crossing()) {
            const bool has=visible(obs[i].p,ext.p,w);
            seen[i]=has&&!black; any_seen|=seen[i];
            m.dropout+=has&&black;
        }
        if (w.crossing() && (formal || controller==7)) {
            auto prior=reach(w,posterior,stamp-last_stamp);
            if (!contains(prior,ext.p.y)) ++m.outside;
            if (any_seen) {
                if (!contains(prior,ext.p.y)) { ++m.contradictions; prior.push_back({ext.p.y,ext.p.y}); }
                posterior={{ext.p.y,ext.p.y}};
            } else posterior=shadow(w,prior,obs,observed_live);
            if (!contains(posterior,ext.p.y)) ++m.outside;
            last_stamp=stamp;
        }
        const Tube env=formal?tube(w,posterior,time+dt-stamp):Tube{};
        States apply{};
        for (int i=0;i<w.n;++i) if (live[i]) {
            const State estimate=k?advance(obs[i],last[i]):obs[i];
            apply[i]=advance(estimate,queued[i]);
            in[i]=w.scene==3?dock.intent(w,i,apply[i]):Intent{w.goals[i],w.type(i).v,false,w.init[i].q};
        }
        State extrapolated=ext;
        extrapolated.p.y+=ext.v*(time+dt-stamp);
        Commands next{};
        for (int i=0;i<w.n;++i) if (live[i]) {
            const View view=local_view(w,i,apply,obs,observed_live,extrapolated,seen[i]);
            const auto ref=nominal(apply[i],w.type(i),in[i]);
            Outcome a{};
            switch (controller) {
                case 0: a=adaptive(view,ref); break;
                case 1: a=orca(view,ref); break;
                case 2: a=endpoint_qp(view,ref,false,ref.w); break;
                case 3: a=endpoint_qp(view,ref,true,ref.w); break;
                case 4: a=mpc(view,in[i].goal,ref); break;
                case 5: a=orca(view,right_ref(w,i,apply[i],in[i],w.scene==0?.58:.44)); break;
                case 6: a={reachable(apply[i],w.type(i),ref),false}; break;
                case 7: a=hybrid(w,view,ref,reach(w,posterior,time+dt-stamp)); break;
                case 8: case 9: {
                    const auto local=local_belief(w,i,obs,extrapolated,seen[i],stamp);
                    const auto g=graph(w,view,ref,local);
                    if (trace) std::copy(g.begin(),g.end(),trace+(k*w.n+i)*graph_width);
                    double h;
                    a={reachable(apply[i],w.type(i),infer(g,weights,&h)),false};
                    break;
                }
            }
            next[i]=in[i].limit==0?reachable(apply[i],w.type(i),{}):a.u;
            m.infeasible+=a.infeasible;
        }
        if (formal) {
            const auto fallback=candidate(w,apply,live,in,next,env,0,0,0,0,-1,&stored);
            m.retention_fail+=!fallback.safe;
            const auto chosen=choose_plan(w,apply,live,in,next,env,controller,fallback,m);
            if (chosen.safe) {
                if (controller==9) for (int i=0;i<w.n;++i) if (live[i])
                    m.forced+=std::abs(next[i].v-chosen.plan[0][i].v)+std::abs(next[i].w-chosen.plan[0][i].w)>1e-8;
                stored=shifted(chosen.plan);
                next=chosen.plan[0];
                m.cert_margin=std::min(m.cert_margin,chosen.margin);
                ++m.terminal_checks;
            } else {
                ++m.infeasible;
                // Execute the previously committed suffix even if contradictory
                // sensing invalidates its renewed certificate.
                next=stored[0]; stored=shifted(stored);
            }
        }
        if (clock) clock[m.decisions]=std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-start).count();
        ++m.decisions;
        bool mutual=false;
        for (int i=0;i<w.n;++i) if (live[i]) {
            if (in[i].limit<=0) { slow[i]=still[i]=0; old_goal[i]=s[i].p; continue; }
            const double d=mag(s[i].p-in[i].goal);
            if (k==0 || mag(in[i].goal-old_goal[i])>1e-8 || d<record_distance[i]-.11) {
                still[i]=0; record_distance[i]=d;
            } else still[i]+=dt;
            old_goal[i]=in[i].goal;
            slow[i]=std::abs(s[i].v)<.075?slow[i]+dt:0;
            if (slow[i]>=2.) m.stall+=dt;
            if (still[i]>=7. && std::abs(s[i].v)>=.075) m.livelock+=dt;
            for (int j=0;j<i;++j) if (live[j] && slow[i]>=4 && slow[j]>=4 && mag(s[i].p-s[j].p)<2.55) mutual=true;
        }
        if (mutual) m.mutual+=dt;
        audit_step(w,s,queued,live,time,fault,m);
        m.time=time+dt;
        if (m.contacts || m.unresolved) break;
        obs=s; observed_live=live;
        for (int i=0;i<w.n;++i) if (live[i]) m.distance+=dt*(std::abs(s[i].v)+std::abs(queued[i].v))*.5;
        advance_fleet(w,s,queued,live);
        last=queued; queued=next;
    }
    const double results[]={m.pair,m.wall,m.external,m.stall,m.mutual,m.livelock,m.queue,m.max_queue,m.time,m.distance,
        m.completion_s,m.first_contact,m.cert_margin,double(m.contacts),double(m.unresolved),double(m.completed),
        double(m.infeasible),double(m.rejected),double(m.shifted),double(m.retention_fail),double(m.outside),
        double(m.contradictions),double(m.dropout),double(m.attempts),double(m.failures),double(m.recovered),
        double(m.aborted),double(m.initial),double(m.first_a),double(m.first_b),double(m.decisions),double(m.forced),
        double(m.terminal_checks)};
    std::copy(std::begin(results),std::end(results),out);
}

// Draw pre-contact snapshots from DEV geometry using a prescribed template,
// generate the graph, and label its exact queued-plus-braking trajectory.
constexpr int sample_width=graph_width+4;
void training_sample(const World& w,int template_id,const double* x,double* out) {
    States s=w.init;
    Live live{}; std::fill_n(live.begin(),w.n,true);
    int ego=int(x[0]*w.n)%w.n;
    double stamp=x[1]*7.;
    if (template_id==0) {
        for (int i=0;i<w.n;++i) {
            s[i].p=s[i].p+(w.goals[i]-s[i].p)*(.04+.81*x[2+4*i]);
            s[i].p=s[i].p+perp(axis(s[i].q))*((x[3+4*i]-.5)*1.2);
            s[i].q=wrap(s[i].q+(x[4+4*i]-.5)*1.35);
            s[i].v=w.type(i).v*x[5+4*i];
        }
    } else {
        const auto f=w.type(ego);
        s[ego].p=s[ego].p+(w.goals[ego]-s[ego].p)*(.1+.68*x[2]);
        s[ego].v=f.v*(.12+.88*x[3]);
        if (template_id==1) {
            const Segment& wall=w.walls[int(x[4]*w.walls.size())%w.walls.size()];
            const V point=wall.a+(wall.b-wall.a)*(.16+.67*x[5]);
            const V normal=perp(unit(wall.b-wall.a));
            const V inward=normal*(dot(normal,w.init[ego].p-point)>0?1.:-1.);
            s[ego].p=point+inward*(f.r+.019+.95*x[6]);
            s[ego].q=std::atan2(-inward.y,-inward.x)+(x[7]-.5)*.80;
        } else {
            const int j=(ego+1)%w.n;
            s[j].p=s[ego].p+axis(s[ego].q)*(f.r+w.type(j).r+.015+1.45*x[6])+
                   perp(axis(s[ego].q))*((x[5]-.5)*.8);
            s[j].q=wrap(s[ego].q+pi+(x[7]-.5)); s[j].v=w.type(j).v*x[8];
        }
    }
    State ext=w.crossing()?w.external(stamp,0):State{};
    const bool see=w.crossing()&&visible(s[ego].p,ext.p,w);
    State predicted=ext; predicted.p.y+=.5*ext.v;
    auto view=local_view(w,ego,s,s,live,predicted,see);
    const auto b=local_belief(w,ego,s,predicted,see,stamp);
    const auto f=w.type(ego);
    const Intent in{w.goals[ego],f.v,false,w.init[ego].q};
    const auto g=graph(w,view,nominal(s[ego],f,in),b);
    std::copy(g.begin(),g.end(),out);
    double current=1e9,clear=1e9;
    for (const auto& wall:w.walls) current=std::min(current,mag(s[ego].p-closest(s[ego].p,wall))-f.r);
    for (int j=0;j<w.n;++j) if (j!=ego) current=std::min(current,mag(s[ego].p-s[j].p)-f.r-w.type(j).r);
    if (w.crossing()) current=std::min(current,mag(s[ego].p-ext.p)-f.r-external_spec.r);
    clear=current;
    bool physical_hit=false;
    const auto retain=[&](Clearance c) { physical_hit|=c.hit; clear=std::min(clear,c.lower); };
    for (int k=0;k<8;++k) {
        Commands u{};
        for (int j=0;j<w.n;++j) u[j]=k<2?Command{s[j].v,0}:reachable(s[j],w.type(j),{});
        for (int j=0;j<w.n;++j) if (j!=ego)
            retain(swept(s[ego],u[ego],s[j],u[j],nullptr,f.r+w.type(j).r,0,dt,0,6,true));
        for (const auto& wall:w.walls)
            retain(swept(s[ego],u[ego],{},{},&wall,f.r,0,dt,0,6,true));
        if (w.crossing()) for (const auto& interval:reach(w,b,(k+1)*dt)) {
            const auto region=lane(w,interval.lo,interval.hi);
            clear=std::min(clear,swept(s[ego],u[ego],{},{},&region,f.r+external_spec.r,0,dt,0,6,true).lower);
        }
        advance_fleet(w,s,u,live);
    }
    bool terminal_risk=false;
    if (!b.empty()) {
        const auto future=lane(w,b.front().lo,w.exit_y);
        terminal_risk=mag(s[ego].p-closest(s[ego].p,future))<=f.r+external_spec.r+proof_pad;
    }
    out[graph_width]=clear>proof_pad&&!terminal_risk?1:-1;
    out[graph_width+1]=current;
    out[graph_width+2]=clear;
    out[graph_width+3]=physical_hit;
}
} // namespace

extern "C" __declspec(dllexport) void run_episode(const double* world,int ctrl,int fault,const double* weights,
                                                   double* metrics,double* clocks) {
    rollout(load(world),ctrl,fault,weights,metrics,clocks);
}
extern "C" __declspec(dllexport) void policy_trace(const double* world,const double* weights,double* metrics,double* trace) {
    rollout(load(world),8,0,weights,metrics,nullptr,trace);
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
extern "C" __declspec(dllexport) void samples(const double* world,int n,const double* features,double* result) {
    const auto w=load(world);
    for (int r=0;r<n;++r) training_sample(w,r%3,features+26*r,result+sample_width*r);
}
extern "C" __declspec(dllexport) void model_output(const double* input,const double* weights,double* result) {
    Graph g;
    std::copy_n(input,graph_width,g.begin());
    const auto u=infer(g,weights,result);
    result[1]=u.v; result[2]=u.w;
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
}
