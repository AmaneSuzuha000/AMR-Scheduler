#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <limits>

namespace {
constexpr double dt = .05, pi = 3.14159265358979323846;
constexpr int deadline = 1500, handoff_limit = 1200;
struct Spec { double radius, forward, yaw, accel, brake, reverse, yaw_accel, payload_scale; };
constexpr Spec fleet[] = {
    {.46,.91,1.06,.38,.62,.43,1.55,1.00},
    {.38,1.19,1.34,.56,.88,.48,1.90,.79},
    {.30,1.51,1.63,.76,1.12,.52,2.25,.58}
};
struct Pose { double x=0, y=0, q=0; };
struct Twist { double v=0, w=0; };
struct Sample { int tick=-100; Pose residual; };
struct Fixture { double stroke=0, speed=0, displacement=0, rate=0, force=0, fault=0; };
struct ReceivingSample { Fixture fixture; Pose pose; double vx=0, vy=0, omega=0; };
enum Phase { approach, terminal, latch, transfer, reset, reverse_align, backoff, retreat, dispatch_wait, finished };
enum Event { done=0, receipt=1, redispatch=2, hold=3, overrun=4 };
enum Reason { verified=0, pose_miss=1, alignment_timeout=2, handling_fault=3,
              rejected_receipt=4, clock_limit=5, unsafe_sweep=6, failed_refuge=7 };

double wrap(double x) { return std::remainder(x,2*pi); }
double cap(double x,double limit) { return std::clamp(x,-limit,limit); }
double towards(double now,double target,double change) { return now+cap(target-now,change); }
uint64_t mix(uint64_t x) {
    x=(x^(x>>30))*UINT64_C(0xbf58476d1ce4e5b9);
    x=(x^(x>>27))*UINT64_C(0x94d049bb133111eb);
    return x^(x>>31);
}
double uniform(uint64_t key,int stream) {
    return ((mix(key+UINT64_C(0x9e3779b97f4a7c15)*uint64_t(stream+1))>>11)+.5)*0x1p-53;
}
Pose gaussian(uint64_t key,int index) {
    const int stream=4*index;
    const double a=std::sqrt(-2*std::log(uniform(key,stream))), b=2*pi*uniform(key,stream+1);
    const double c=std::sqrt(-2*std::log(uniform(key,stream+2))), d=2*pi*uniform(key,stream+3);
    return {a*std::cos(b),a*std::sin(b),c*std::cos(d)};
}

// On each interval wheel speed and yaw rate ramp linearly. Heading is quadratic.
// The local position integral uses Simpson's rule with a separate sweep error bound.
void integrate(Pose& p,Twist start,Twist end,double along,double lateral) {
    const double dmid=dt*(3*start.w+end.w)/8, dend=dt*(start.w+end.w)/2;
    const double mid=p.q+dmid, last=p.q+dend;
    const double vx=(start.v*std::cos(p.q)+2*(start.v+end.v)*std::cos(mid)+end.v*std::cos(last))*dt/6;
    const double vy=(start.v*std::sin(p.q)+2*(start.v+end.v)*std::sin(mid)+end.v*std::sin(last))*dt/6;
    p.x+=along*vx-lateral*vy;
    p.y+=along*vy+lateral*vx;
    p.q=wrap(last);
}

struct Episode {
    Spec spec{};
    uint64_t tape=0;
    int policy=0, rmax=0, noisy_outage=0, obs_lag=0, act_lag=0;
    double sigma_xy=0, sigma_q=0, along=1, lateral=0;
    Pose physical{}, odom{}, filtered{}, frozen{};
    Twist twist{};
    std::array<Twist,4> commands{};
    std::array<Sample,4> observations{};
    std::array<ReceivingSample,8> receiving_history{};
    double lateral_est=0, anchored_residual_y=0, anchored_odom_x=0;
    double min_gap=std::numeric_limits<double>::infinity();
    Phase phase=approach;
    int tick=0, entered=0, admitted=0, nominal=0, margin=0, first_terminal=-1, last_obs=-100;
    int tries=0, retries=0, dispatches=0, attempts=0, stable=0, tool_attempt=0, fixture_checks=0;
    int contacts=0, unresolved=0, swept_intervals=0, faults=0, reseats=0, rejected=0;
    int dropout_ticks=0, dropout_brakes=0, guard_brakes=0, stage_mask=0, reason=pose_miss, accepted=-1;
    int generations=0, lease_release=-1, refuge_releases=0, observed_tick=-1;
    bool pending_receipt=false, pending_dispatch=false, held=false, missed=false, recovery_abort=false;
    double reverse_target=0, settle_s=0, displacement_start=0;
    bool injected_fault=false, persistent_fault=false, seating_reset=false, stroke_measured=false;
    Fixture fixture{};

    void enter(Phase p) { phase=p; entered=tick; stable=0; }
    void admit(int at,int padding) {
        tick=at; admitted=at; nominal=at+220; margin=padding;
        last_obs=-100; observations={}; commands={}; filtered=frozen={}; lateral_est=0;
        anchored_residual_y=0; anchored_odom_x=odom.x;
        tries=0; held=missed=false; lease_release=-1;
        ++generations; stage_mask|=2;
        enter(approach);
    }
    bool outage() const {
        const int block=tick/80;
        const int onset=4+int(52*uniform(tape,100+block));
        return noisy_outage && tick%80>=onset && tick%80<onset+20;
    }
    void observe() {
        if (observed_tick==tick) return;
        observed_tick=tick;
        const bool lost=outage();
        dropout_ticks+=lost;
        if (tick%2==0 && !lost) {
            const Pose z=gaussian(tape^UINT64_C(0xbd62aa893f4c4a77),tick/2);
            observations[tick%4]={tick,{physical.x-odom.x+sigma_xy*z.x,
                physical.y-odom.y+sigma_xy*z.y,wrap(physical.q-odom.q+sigma_q*z.q)}};
        }
        if (tick<obs_lag) return;
        const int capture=tick-obs_lag;
        const Sample& source=observations[capture%4];
        if (source.tick!=capture) return;
        const double gain=last_obs<0 ? .55 : .18;
        filtered.x+=gain*(source.residual.x-filtered.x);
        filtered.y+=gain*(source.residual.y-filtered.y);
        filtered.q=wrap(filtered.q+gain*wrap(source.residual.q-filtered.q));
        last_obs=capture;
        const double dx=odom.x-anchored_odom_x;
        if (std::abs(dx)>.55) {
            lateral_est=.5*lateral_est+.5*cap((filtered.y-anchored_residual_y)/dx,.14);
            anchored_residual_y=filtered.y;
            anchored_odom_x=odom.x;
        }
    }
    Pose estimate(bool blind=false) const {
        const Pose r=blind?frozen:filtered;
        return {odom.x+r.x,odom.y+r.y,wrap(odom.q+r.q)};
    }
    double world_speed() const { return std::abs(twist.v)*std::hypot(along,lateral); }
    bool stopped() const { return world_speed()<.009 && std::abs(twist.w)<.009; }
    bool docked() const {
        return stopped() && std::hypot(physical.x,physical.y)<=.10 && std::abs(physical.q)<=.05;
    }
    bool refuge() const {
        return stopped() && physical.x+spec.radius<=-2.85 && std::abs(physical.y)+spec.radius<.95;
    }
    void begin_terminal() {
        if (first_terminal<0) first_terminal=tick;
        ++attempts; stage_mask|=8; frozen=filtered;
        enter(terminal);
    }
    int expired_at() const {
        return first_terminal<0 ? deadline : std::min(deadline,first_terminal+handoff_limit);
    }
    void recover(Reason cause) {
        reason=cause;
        if (policy && tries<rmax && tick+100<expired_at()) {
            ++tries; ++retries;
            reverse_target=std::min(-.68,estimate().x-.65);
            enter(reverse_align);
        } else {
            recovery_abort=true;
            enter(retreat);
        }
    }
    void start_fixture() {
        const int stream=200+5*tool_attempt++;
        settle_s=.50+.45*spec.payload_scale+.45*uniform(tape,stream);
        injected_fault=uniform(tape,stream+1)<(.075+.075*spec.payload_scale);
        persistent_fault=uniform(tape,stream+2)<.23;
        displacement_start=.018+.018*uniform(tape,stream+3);
        seating_reset=stroke_measured=false; fixture={}; stage_mask|=16;
        enter(transfer);
    }
    void equipment() {
        const double elapsed=(tick-entered)*dt;
        if (phase==reset) {
            fixture.fault=0;
            if (std::abs(fixture.stroke)<.005 && std::abs(fixture.speed)<.01 &&
                std::abs(fixture.rate)<.01 && elapsed>=.30) {
                fixture={};
                if (tick>=expired_at()) { reason=clock_limit; recovery_abort=true; enter(retreat); }
                else recover(static_cast<Reason>(reason));
            }
        } else {
            const double engage=.72+.20*spec.payload_scale;
            const double transfer_end=engage+(seating_reset || injected_fault ? .85+engage : 0.);
            if (injected_fault && elapsed>=engage && !seating_reset) {
                ++faults; ++reseats; seating_reset=true; stroke_measured=false;
            }
            if (elapsed>=transfer_end-dt && fixture.stroke>=.19 && std::abs(fixture.speed)<.10)
                stroke_measured=true;
            fixture.fault=seating_reset && (elapsed<engage+.62 || persistent_fault) ? 1. : 0.;
            if (seating_reset && persistent_fault && elapsed>=transfer_end+.45) {
                reason=handling_fault;
                enter(reset);
            }
            const double quiet=elapsed-transfer_end-settle_s;
            const double decay=quiet>=0 ? std::exp(-5*quiet) : 1.;
            fixture.displacement=displacement_start*decay;
            fixture.rate=quiet>=0 ? -5*fixture.displacement : 0.;
            fixture.force=quiet>=0 ? 1.-.55*decay : .45;
            const bool good=stroke_measured && quiet>=0 && fixture.fault==0 && docked() &&
                std::abs(fixture.stroke)<.005 && std::abs(fixture.speed)<.01 &&
                std::abs(fixture.rate)<.01 && fixture.force>.8;
            stable=good?stable+1:0;
            if (stable>=6 && tick-last_obs<=3) {
                pending_receipt=true; ++fixture_checks; stage_mask|=32;
            }
        }
        const double c=std::cos(physical.q), s=std::sin(physical.q);
        receiving_history[tick%8]={fixture,physical,twist.v*(along*c-lateral*s),
                                  twist.v*(along*s+lateral*c),twist.w};
    }
    Twist guidance() {
        const bool blind=policy!=2 && phase==terminal;
        const Pose p=estimate(blind);
        const int age=tick-last_obs;
        if (phase==transfer || phase==reset) { equipment(); return {}; }
        if (phase==retreat && refuge()) {
            lease_release=tick; ++refuge_releases;
            if (recovery_abort && policy && !dispatches && accepted<0 && tick+39+300<=expired_at()) {
                ++dispatches; enter(dispatch_wait);
            } else enter(finished);
            return {};
        }
        if (phase==dispatch_wait) {
            if (tick-entered>=20 && tick%20==0) pending_dispatch=true;
            return {};
        }
        if (phase==retreat && tick>=deadline+300) { reason=failed_refuge; enter(finished); return {}; }
        if (phase!=retreat && tick>expired_at()) {
            reason=clock_limit; recovery_abort=true; enter(retreat);
            return {};
        }
        if (age>(policy==2?4:6)) {
            dropout_brakes+=std::abs(twist.v)>1e-6 || std::abs(twist.w)>1e-6;
            return {};
        }
        if (phase==approach) {
            stage_mask|=4;
            if (p.x>=-1.22) { begin_terminal(); return {.29,0}; }
            const double desired=std::atan(-1.3*p.y/.90);
            return {std::min(.78,.28+.66*(-1.22-p.x)),cap(2.4*wrap(desired-p.q),.85)};
        }
        if (phase==terminal) {
            if (tick-entered>=220) { recover(alignment_timeout); return {}; }
            const double lead=policy==2 ? .5*act_lag*dt : 0.;
            const double x=p.x+lead*twist.v, y=p.y+lead*twist.v*std::sin(p.q);
            const double q=wrap(p.q+lead*twist.w), d=std::max(0.,-x);
            if (std::abs(x)<.040 && std::abs(y)<.072 && std::abs(q)<.038) {
                enter(latch); return {};
            }
            const double blend=std::clamp((d-.032)/.26,0.,1.);
            const double gain=policy==2 ? 1.25+2.4*std::min(std::abs(y),.17) : 1.25;
            const double slip=policy==2 ? lateral_est : 0.;
            const double heading=blend*cap(std::atan(-gain*y/std::max(.17,d))-slip,.45);
            const double speed=std::clamp(-1.8*x,-.13,.41);
            return {speed,cap(2.7*wrap(heading-q),.80)};
        }
        if (phase==latch) {
            if (tick-entered>=7 && stopped()) {
                if (docked()) start_fixture();
                else recover(pose_miss);
            }
            return {};
        }
        if (phase==backoff) {
            if (tick-entered>=6+3*tries) begin_terminal();
            return {};
        }
        const bool exit=phase==retreat;
        const double target=exit?-3.87:reverse_target;
        if (!exit && p.x<=target+.028) {
            if (stopped()) enter(backoff);
            return {};
        }
        const double speed=-std::clamp(1.7*(p.x-target),0.,exit?.42:.30);
        const double heading=cap(1.0*p.y,.42);
        return {speed,cap(2.4*wrap(heading-p.q),.75)};
    }
    double clearance(Pose from,Pose to,double error) const {
        const double r=spec.radius;
        const double xlo=std::min(from.x,to.x), xhi=std::max(from.x,to.x);
        const double ymax=std::max(std::abs(from.y),std::abs(to.y));
        const double side=std::hypot(std::max(0.,-.65-xhi),std::max(0.,.72-ymax));
        return std::min({xlo+5.7,.72-xhi,.95-ymax,side})-r-error;
    }
    double curvature(Twist initial,Twist next) const {
        const double speed=std::max(std::abs(initial.v),std::abs(next.v));
        const double accel=std::abs(next.v-initial.v)/dt+speed*std::max(std::abs(initial.w),std::abs(next.w));
        return std::hypot(along,lateral)*accel;
    }
    Twist ramp(Twist current,Twist target) const {
        const bool slowing=current.v*target.v<0 || std::abs(target.v)<std::abs(current.v);
        const double v=current.v*target.v<0 ? 0. : target.v;
        return {towards(current.v,std::clamp(v,-spec.reverse,spec.forward),(slowing?spec.brake:spec.accel)*dt),
                towards(current.w,cap(target.w,spec.yaw),spec.yaw_accel*dt)};
    }
    bool guarding(Twist candidate) const {
        // Local equipment stop relay. It cannot publish pose or modify navigation commands in the queue.
        // Use a slip-independent stopping distance test away from walls, and a bounded stop sweep near them.
        const double speed=std::abs(candidate.v);
        if (clearance(physical,physical,0.)>.018+1.02*(dt*std::max(speed,std::abs(twist.v))+
            speed*speed/(2*spec.brake)+.5*dt*speed)) return false;
        Pose p=physical;
        Twist prior=twist;
        for (;;) {
            Pose next=p;
            integrate(next,prior,candidate,along,lateral);
            if (clearance(p,next,curvature(prior,candidate)*dt*dt/8+.006)<=0.) return true;
            if (candidate.v==0 && candidate.w==0) return false;
            p=next; prior=candidate; candidate=ramp(prior,{});
        }
    }
    void audit(Pose before,Twist initial) {
        // A curve with bounded acceleration deviates by at most A*dt^2/8 from its chord.
        const double error=curvature(initial,twist)*dt*dt/8+1e-6*(1+tick);
        const double r=spec.radius;
        const double lower=clearance(before,physical,error);
        min_gap=std::min(min_gap,lower);
        ++swept_intervals;
        if (lower>0) return;
        const auto hit=[r](Pose p) {
            const double side=std::hypot(std::max(0.,-.65-p.x),std::abs(std::abs(p.y)-.72));
            return p.x-r<=-5.7 || p.x+r>=.72 || std::abs(p.y)+r>=.95 || side<=r;
        };
        if (hit(before)||hit(physical)) ++contacts;
        else ++unresolved;
        reason=unsafe_sweep; enter(finished);
    }
    void step(Twist u) {
        commands[tick%4]=u;
        const Twist delayed=commands[(tick+4-act_lag)%4], before=twist;
        const Pose prior=physical;
        twist=ramp(before,delayed);
        if (guarding(twist)) {
            ++guard_brakes;
            twist=ramp(before,{0.,delayed.w});
            if (guarding(twist)) twist=ramp(before,{});
        }
        integrate(physical,before,twist,along,lateral);
        integrate(odom,before,twist,1,0);
        if (phase==transfer || phase==reset) {
            const double elapsed=(tick-entered)*dt, engage=.72+.20*spec.payload_scale;
            const bool first=elapsed<engage, second=seating_reset && elapsed>=engage+.85 && elapsed<2*engage+.85;
            const double target_stroke=phase==transfer && (first||second) ? .22 : 0.;
            fixture.speed+=dt*(90*(target_stroke-fixture.stroke)-17*fixture.speed);
            fixture.stroke+=dt*fixture.speed;
            if (phase==reset) fixture.rate*=.68;
        }
        audit(prior,before);
        ++tick;
    }

    Event advance(int decision,int new_margin) {
        if (pending_receipt) {
            pending_receipt=false;
            if (decision==1) { accepted=tick; reason=verified; recovery_abort=false; enter(retreat); }
            else { ++rejected; reason=rejected_receipt; enter(reset); }
        }
        if (pending_dispatch) { pending_dispatch=false; recovery_abort=false; admit(tick,new_margin); }
        while (phase!=finished) {
            if (accepted<0 && phase!=dispatch_wait && !held && tick==nominal) { held=true; return hold; }
            if (accepted<0 && phase!=dispatch_wait && !missed &&
                tick==nominal+20*(margin+1)) { missed=true; return overrun; }
            if (phase==transfer && tick>expired_at()) { reason=clock_limit; enter(reset); }
            observe();
            const Twist u=guidance();
            if (pending_receipt) return receipt;
            if (pending_dispatch) return redispatch;
            if (phase==finished) break;
            step(u);
        }
        return done;
    }
};
thread_local Episode e;
}

extern "C" {
__declspec(dllexport) void start_episode(int seed,int vehicle,int nx,int nt,int slip,int outage,
                                         int policy,int rmax,int admit_tick,int margin) {
    e=Episode{};
    e.spec=fleet[vehicle];
    e.tape=mix(uint64_t(seed)*65537+uint64_t(vehicle)*971+nx*113+nt*29+slip*7+outage*3);
    e.policy=policy; e.rmax=rmax; e.noisy_outage=outage;
    e.sigma_xy=std::array<double,3>{.02,.05,.08}[nx];
    e.sigma_q=std::array<double,3>{.01,.03,.06}[nt];
    const double load=e.spec.payload_scale;
    e.along=1-load*(slip ? .13+.12*uniform(e.tape,0) : .012+.037*uniform(e.tape,0));
    const double sign=uniform(e.tape,1)<.5 ? -1. : 1.;
    e.lateral=sign*load*(slip ? .060+.080*uniform(e.tape,2) : .004+.022*uniform(e.tape,2));
    e.obs_lag=1+int(2*uniform(e.tape,3)); e.act_lag=2+int(2*uniform(e.tape,4));
    e.physical=e.odom={-4.2+.24*(uniform(e.tape,5)-.5),.32*(uniform(e.tape,6)-.5),.16*(uniform(e.tape,7)-.5)};
    e.stage_mask=1;
    e.admit(admit_tick,margin);
}

// Common event fields occupy [0,22). Receipt evidence occupies [22,62).
__declspec(dllexport) int advance_episode(int decision,int margin,double* out) {
    const Event event=e.advance(decision,margin);
    if (event==done) e.stage_mask|=64;
    const double common[]={double(e.tick), double(e.first_terminal), double(e.accepted), double(e.lease_release),
        double(e.retries), double(e.dispatches), double(e.attempts), double(e.contacts), double(e.unresolved),
        double(e.swept_intervals), e.min_gap, double(e.faults), double(e.reseats), double(e.rejected),
        double(e.dropout_ticks), double(e.dropout_brakes), double(e.stage_mask), double(e.reason),
        double(e.generations), double(e.refuge_releases), double(e.fixture_checks), double(e.last_obs)};
    std::copy(std::begin(common),std::end(common),out);
    out[62]=e.guard_brakes;
    if (event==receipt) {
        const Pose p=e.estimate();
        const double pose[]={p.x,p.y,p.q,double(e.tool_attempt)};
        std::copy(std::begin(pose),std::end(pose),out+22);
        for (int j=0;j<3;++j) {
            const auto& sample=e.receiving_history[(e.tick-5+2*j)%8];
            const auto& f=sample.fixture;
            const double values[]={f.stroke,f.speed,f.displacement,f.rate,f.force,f.fault,
                sample.pose.x,sample.pose.y,sample.pose.q,sample.vx,sample.vy,sample.omega};
            std::copy(std::begin(values),std::end(values),out+26+12*j);
        }
    }
    return event;
}
}
