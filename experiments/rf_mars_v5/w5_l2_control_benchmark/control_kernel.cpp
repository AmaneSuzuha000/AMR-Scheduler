#include <algorithm>
#include <array>
#include <cmath>
#include <chrono>
#include <cstdint>
#include <limits>
#include <vector>

namespace {
constexpr double dt=.25, sub=dt/5, pi=3.141592653589793, skin=.07;
constexpr int max_agents=5;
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
struct World {
    int scenario=0,n=0,n_fleet=0,steps=0;
    double width=0,dock_x=0,dock_y=0,noise=0,intruder_start=0,intruder_speed=0;
    std::array<State,max_agents> init{};
    std::array<V,max_agents> goals{};
    std::array<int,max_agents> type{};
    std::array<std::array<std::array<double,5>,3>,max_agents> draws{};
    std::vector<Segment> walls;
};
// Stable flat ABI. Every random draw is generated outside the simulator and
// indexed by vehicle and attempt, so controller differences cannot shift RNG.
World load_world(const double* s) {
    World w;
    w.scenario=int(s[0]); w.n=int(s[1]); w.n_fleet=int(s[2]); w.steps=int(s[3]);
    w.width=s[4]; w.dock_x=s[5]; w.dock_y=s[6]; w.noise=s[7];
    w.intruder_start=s[8]; w.intruder_speed=s[9];
    const int walls=int(s[10]);
    s+=11;
    for (int i=0;i<w.n;++i) {
        w.init[i]={{s[0],s[1]},s[2],0,0}; w.goals[i]={s[3],s[4]}; w.type[i]=int(s[5]);
        s+=6;
    }
    for (int j=0;j<walls;++j,s+=4) w.walls.push_back({{s[0],s[1]},{s[2],s[3]}});
    for (int i=0;i<w.n_fleet;++i) for (auto& trial:w.draws[i]) for (double& d:trial) d=*s++;
    return w;
}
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
Outcome endpoint_qp(const View& v,Command ref,bool cbf,double anchor) {
    const State s=v.self;
    const Box b=bounds(s,v.f);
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

#include "rollout.inc"
