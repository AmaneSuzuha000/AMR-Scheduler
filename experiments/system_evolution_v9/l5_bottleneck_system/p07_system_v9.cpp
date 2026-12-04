// RF-MARS Workshop-E transport, calendar and dispatch primitives from the frozen S3 kernel.
// The runner stages the dependency alongside this file and verifies its digest.
#include "workshop_ca_ladp.cpp"
#include <deque>
#include <limits>

namespace p07 {
constexpr int STEP=30, EPOCH=900, WINDOWS=DAY/EPOCH, FOLLOW=DAY+DUE;
constexpr int OBS=12, X=16, CLASSES_N=5, MODELS=3;
constexpr int REG=4, FIELD=10, GUARD=72, FAIL_S=60, OVERRUN_HOLD=12;
constexpr int BAY=0, TRAFFIC=1, HEAVY=2, DOCK=3, UNBOUND=4;
constexpr int STATIC=0, L3=1, ALL=2, REACTIVE=3, BAPC=4, D1=5, NO_PACING=6;
constexpr int TEMPORAL=1, PRICED=2, SCARCE=4, PACE=8, BUFFER=16, EXACT=32;
constexpr int RELIEF=1200;
enum Metric {Q, SLO, TAIL, KIT_S, KIT_N, BACKGROUND, HEAVY_BG, OVERRUN, FAILED,
             RETRIES, RAW_MS, ATTEMPTS, PACED, ALTERNATE, DENIAL, WAIT_S,
             WIP_S, UNFINISHED, ILLEGAL, PHYSICAL, BLOCKED, PRECEDENCE,
             BAY_OVER, GUARD_MISS, LINEAGE, HEAVY_DIVERSION, EXHAUSTED,
             ACT_BAY, ACT_TRAFFIC, ACT_HEAVY, ACT_DOCK, ACT_QUIET, MCOUNT};
enum EventKind {RELEASE, BG_RELEASE, SERVICE_END, HANDOFF, DELIVER, HOME};
struct Move {int w, b, phase, released, dir, port, mark, attempts=0, ready=0;};
struct Vehicle {int cls, home, free=0, eta=0;};
struct Record {
    array<int,6> start, end, arrive;
    array<int,4> out, back, predicted;
    int joined=-1;
    Record(){start.fill(-1); end.fill(-1); arrive.fill(-1); out.fill(-1); back.fill(-1); predicted.fill(-1);}
};
struct Grant {
    int move, vehicle, port, start, margin, ms, retries, delay, handoff, booked_at;
    bool temporal, fail;
};
struct Mark {int ms, retries; bool fail;};
struct State {
    vector<Move> jobs;
    vector<int> pending;
    vector<Vehicle> fleet;
    vector<Record> rec;
    vector<Grant> grants;
    array<deque<int>,6> bay_queue;
    array<int,6> busy{};
    priority_queue<Event,vector<Event>,greater<Event>> events;
    array<int64_t,MCOUNT> m{};
    array<double,3> dock_ewma{};
    array<double,OBS> last_obs{};
    int t=0, attempts=0, rejects=0, violations=0, intervention=-1, until=0;
    int permits=0, padding_level=0, clear_streak=0;
    int64_t progress=0;
};
struct Sim {
    const Input& in;
    const int *wag,*background,*shift,*samples,*offset;
    const double *plans,*beta,*predictor;
    int n, count, bays, policy;
    uint64_t seed;
    double dual, strength, shape, meso;
    Calendar cal;
    State s;
    bool replay=false;
    int score_until=0;

    Sim(const Input& i,int nw,int nb,int b,int p,int sd,const int* w,const int* g,
        const int* regimes,const int* table,const int* index,const double* pub,
        const double* u,const double* pred,double d,double v,double sh,double toll)
        :in(i),wag(w),background(g),shift(regimes),samples(table),offset(index),plans(pub),
         beta(u),predictor(pred),n(nw),count(nb),bays(b),policy(p),seed(sd),dual(d),
         strength(v),shape(sh),meso(toll),cal(i){s.rec.resize(n);}

    // Retain pending events, claims and already committed execution. Exclude past audit ledgers.
    Sim(const Sim& x,int relief,int end)
        :in(x.in),wag(x.wag),background(x.background),shift(x.shift),samples(x.samples),offset(x.offset),
         plans(x.plans),beta(x.beta),predictor(x.predictor),n(x.n),count(x.count),bays(x.bays),
         policy(x.policy),seed(x.seed),dual(x.dual),strength(x.strength),shape(x.shape),meso(x.meso),
         cal(x.in),s(x.s),replay(true),score_until(end){
        cal.booked=x.cal.booked;
        cal.closed=x.cal.closed;
        s.intervention=relief;
        s.until=end;
        s.progress=0;
        if(relief==TRAFFIC)for(auto& lanes:cal.closed)lanes.clear();
        if(relief==HEAVY){const bool staged=add_vehicle(0,int(s.fleet.size()));assert(staged);}
        if(relief==BAY)for(int b=0;b<6;++b)start_bay(b);
    }
    bool add_vehicle(int cls,int preference){
        vector<array<int,2>> use(in.nh);
        for(const auto& r:s.fleet){++use[r.home][0];use[r.home][1]+=slot_weight(r.cls);}
        for(int j=0;j<in.nh;++j){
            const int h=(j+preference)%in.nh;
            const auto cap=in.caps[in.homes[h]];
            if(use[h][0]<cap[0]&&use[h][1]+slot_weight(cls)<=cap[1]){
                s.fleet.push_back({cls,h});return true;
            }
        }
        return false;
    }
    bool relieved(int x) const {return s.intervention==x && s.t<s.until;}
    const int* env(int t) const {
        for(int i=0;i<REG-1;++i)if(t<shift[i*FIELD+1])return shift+i*FIELD;
        return shift+(REG-1)*FIELD;
    }
    void push(int t,int kind,int id,int b=0,int aux=0){s.events.push({t,kind,id,b,aux});}
    void credit(int weight){if(replay)s.progress+=int64_t(max(0,score_until-s.t))*weight;}
    int release(int w) const {return wag[7*w];}
    const Route& route(const Vehicle& r,const Move& move,int port) const {
        return in.routes[((((r.home*3+r.cls)*4+move.b)*2+move.dir)*2+port)];
    }
    static uint64_t mix(uint64_t x){
        x=(x^(x>>30))*UINT64_C(0xbf58476d1ce4e5b9);
        x=(x^(x>>27))*UINT64_C(0x94d049bb133111eb);
        return x^(x>>31);
    }
    Mark mark(const Move& j,int cls,int port,int pivot) const {
        const int* reg=env(pivot);
        const uint64_t u=mix(seed*UINT64_C(0x9e3779b97f4a7c15)+uint64_t(j.mark)*524287+j.attempts*8191);
        const int noisyProb=reg[3]<=pivot&&pivot<reg[4]?(port==reg[6]?100:20):3;
        const int stratum=2*cls+(!relieved(DOCK)&&int((u>>48)%100)<noisyProb);
        const int* row=samples+3*(offset[stratum]+(u&UINT64_C(0xffffffff))%(offset[stratum+1]-offset[stratum]));
        return {row[0],row[1],row[2]!=0};
    }
    void start_bay(int b){
        auto& q=s.bay_queue[b];
        while(!q.empty()&&s.busy[b]<bays+relieved(BAY)){
            int w=q.front();q.pop_front();
            const int* reg=env(s.t);
            const int base=wag[7*w+1+b];
            const bool slow=reg[7]<=s.t&&s.t<reg[8];
            const int dwell=slow?(4*base+2)/3:base;
            auto& r=s.rec[w];
            assert(r.start[b]<0);
            r.start[b]=s.t;
            r.end[b]=s.t+dwell;
            ++s.busy[b];
            push(r.end[b],SERVICE_END,w,b);
        }
    }
    void enter(int w,int b){
        auto& r=s.rec[w];
        assert(r.arrive[b]<0);
        r.arrive[b]=s.t;
        s.bay_queue[b].push_back(w);
        start_bay(b);
    }
    void offer(int w,int b,int phase,int id=-1){
        const bool bg=w<0;
        int port=bg?background[4*id+3]:(w+b)%2;
        s.pending.push_back(int(s.jobs.size()));
        s.jobs.push_back({w,b,phase,s.t,bg?background[4*id+2]:phase,port,
                          bg?8*n+id:8*w+4*phase+b,0,s.t});
    }
    void replace_guard(const Grant& g,const Route& q,int weight){
        const auto& plan=g.temporal?q.temp_plan:q.static_plan;
        for(auto x:plan){
            const int begin=g.start+x.s, end=g.start+x.e;
            if(end<=s.t)continue;
            auto& ledger=cal.booked[x.r];
            auto found=find_if(ledger.begin(),ledger.end(),[&](auto z){return z.s==begin&&z.e==end&&z.w==weight;});
            assert(found!=ledger.end());
            ledger.erase(found);
        }
        vector<Claim> physical;
        for(auto x:q.path){
            const bool hold=x.s==q.pivot;
            int a=x.s+(x.s>q.pivot?g.delay:0), b=x.e+(x.s>=q.pivot?g.delay:0);
            if(hold)assert(x.e==q.delivery);
            if(!replay)s.m[GUARD_MISS]+=none_of(plan.begin(),plan.end(),[&](auto z){return z.r==x.r&&z.s<=a&&b<=z.e;});
            physical.push_back({x.r,g.start+a,g.start+b});
        }
        for(auto x:merge_plan(move(physical))){
            if(!replay)cal.physical[x.r].push_back({x.s,x.e,weight});
            if(x.e<=s.t)continue;
            auto& ledger=cal.booked[x.r];
            ledger.insert(upper_bound(ledger.begin(),ledger.end(),x.s,[](int t,auto o){return t<o.s;}),{x.s,x.e,weight});
        }
    }
    void event(Event e){
        const auto [at,kind,id,b,aux]=e;
        s.t=at;
        if(kind==RELEASE)enter(id,0);
        if(kind==BG_RELEASE)offer(-1,b,2,id);
        if(kind==SERVICE_END){
            --s.busy[b];
            start_bay(b);
            credit(b==5?250:100);
            if(b==0)for(int k=0;k<4;++k)offer(id,k,0);
            else if(b<5)offer(id,b-1,1);
        }
        if(kind==HANDOFF){
            const auto& g=s.grants[id];
            const auto& j=s.jobs[g.move];
            const auto& r=s.fleet[g.vehicle];
            const bool over=g.fail||g.ms>1000*g.margin;
            s.dock_ewma[0]=.14*over+.86*s.dock_ewma[0];
            s.dock_ewma[1]=.14*(g.retries>0)+.86*s.dock_ewma[1];
            s.dock_ewma[2]=.14*(g.fail?FAIL_S:g.ms/1000.)+.86*s.dock_ewma[2];
            // S1 receipt feedback. Already committed grants retain their recorded margin.
            if(over){s.padding_level=3;s.clear_streak=0;}
            else if(++s.clear_streak==8){s.padding_level=max(0,s.padding_level-1);s.clear_streak=0;}
            if(at<=DAY){
                ++s.m[ATTEMPTS];s.m[OVERRUN]+=over;s.m[FAILED]+=g.fail;s.m[RETRIES]+=g.retries;
                if(!g.fail)s.m[RAW_MS]+=g.ms;
            }
            const auto& q=route(r,j,g.port);
            replace_guard(g,q,slot_weight(r.cls));
            if(!g.fail)push(g.start+q.delivery+g.delay,DELIVER,id);
            push(g.start+q.base+g.delay,HOME,id);
        }
        if(kind==DELIVER){
            const auto& g=s.grants[id];const auto& j=s.jobs[g.move];
            const auto& q=route(s.fleet[g.vehicle],j,g.port);
            s.m[LINEAGE]+=g.fail||s.t<g.handoff||s.t!=g.start+q.delivery+g.delay;
            credit(j.w>=0?100:35);
            if(j.w<0){if(at<=DAY){++s.m[BACKGROUND];s.m[HEAVY_BG]+=j.b==0;}}
            else{
                auto& r=s.rec[j.w];
                if(j.phase==0){assert(r.out[j.b]<0);r.out[j.b]=at;enter(j.w,j.b+1);}
                else{
                    assert(r.back[j.b]<0);r.back[j.b]=at;
                    if(*min_element(r.back.begin(),r.back.end())>=0){r.joined=at;enter(j.w,5);}
                }
            }
        }
        if(kind==HOME){
            const auto& g=s.grants[id];auto& j=s.jobs[g.move];
            auto& r=s.fleet[g.vehicle];
            s.m[LINEAGE]+=r.free!=at;
            r.eta=at;
            if(g.fail){
                if(j.w>=0&&j.phase==1)s.rec[j.w].predicted[j.b]=-1;
                if(j.attempts<4){j.ready=s.t;s.pending.push_back(g.move);}
                else ++s.m[EXHAUSTED];
            }
        }
    }
    using Choice=tuple<int,int,int,int>; // job, vehicle, port, certified start
    void book(const vector<Claim>& plan,int start,int weight){
        for(auto x:plan){
            auto& ledger=cal.booked[x.r];
            const Occ z{start+x.s,start+x.e,weight};
            ledger.insert(upper_bound(ledger.begin(),ledger.end(),z.s,[](int at,auto o){return at<o.s;}),z);
        }
    }
    void unbook(const vector<Claim>& plan,int start,int weight){
        for(auto x:plan){
            auto& ledger=cal.booked[x.r];
            auto z=find_if(ledger.begin(),ledger.end(),[&](auto o){return o.s==start+x.s&&o.e==start+x.e&&o.w==weight;});
            assert(z!=ledger.end());
            ledger.erase(z);
        }
    }
    vector<Choice> exact_batch(const vector<Choice>& proposed){
        // The aged head is already committed. Within each matched group search all
        // subsets and every legal start on the 30 s grid through the 180 s window.
        // Each head also retains its earliest off-grid start on the incoming ledger.
        vector<Choice> chosen;
        for(size_t lo=0;lo<proposed.size();lo+=3){
            const size_t hi=min(lo+3,proposed.size());
            array<vector<int>,3> starts;
            for(size_t k=lo;k<hi;++k){
                auto [id,rb,port,ignored]=proposed[k];
                const auto& r=s.fleet[rb];const auto& path=route(r,s.jobs[id],port).temp_plan;
                int first=cal.find(path,s.t,slot_weight(r.cls),180,false);
                if(first<0)continue;
                auto& list=starts[k-lo];
                list.push_back(first);
                for(int a=s.t+((first-s.t)/STEP+1)*STEP;a<=s.t+180;a+=STEP)
                    if(cal.find(path,a,slot_weight(r.cls),0,false)==a)list.push_back(a);
            }
            vector<Choice> best, trial;
            int best_cost=INF;
            auto search=[&](auto&& descend,size_t k,int paid)->void{
                const size_t cap=trial.size()+hi-k;
                if(cap<best.size()||(cap==best.size()&&paid>=best_cost))return;
                if(k==hi){best=trial;best_cost=paid;return;}
                auto [id,rb,port,ignored]=proposed[k];
                const auto& r=s.fleet[rb];const auto& path=route(r,s.jobs[id],port).temp_plan;
                const int weight=slot_weight(r.cls);
                for(int at:starts[k-lo]){
                    const int expense=paid+at-s.t;
                    if(cap==best.size()&&expense>=best_cost)break;
                    if(cal.find(path,at,weight,0,false)!=at)continue;
                    book(path,at,weight);trial.emplace_back(id,rb,port,at);
                    descend(descend,k+1,expense);
                    trial.pop_back();unbook(path,at,weight);
                }
                descend(descend,k+1,paid);
            };
            search(search,lo,0);
            for(auto [id,rb,port,start]:best){
                const auto& r=s.fleet[rb];book(route(r,s.jobs[id],port).temp_plan,start,slot_weight(r.cls));
            }
            chosen.insert(chosen.end(),best.begin(),best.end());
        }
        for(auto [id,rb,port,start]:chosen){
            const auto& r=s.fleet[rb];unbook(route(r,s.jobs[id],port).temp_plan,start,slot_weight(r.cls));
        }
        return chosen;
    }
    bool commit(int id,int bot,int port,int flags,int horizon,bool heavy,int certified=-1){
        auto& j=s.jobs[id];auto& r=s.fleet[bot];
        if(!fit(r.cls,j.b)||r.free>s.t||s.t<j.ready){++s.m[ILLEGAL];return false;}
        const auto& q=route(r,j,port);
        const bool temporal=flags&TEMPORAL;
        const auto& plan=temporal?q.temp_plan:q.static_plan;
        const int start=cal.find(plan,certified<0?s.t:certified,slot_weight(r.cls),certified<0?horizon:0);
        assert(certified<0||start==certified);
        ++s.attempts;
        if(start<0){++s.rejects;return false;}
        // Neither selected start, selected margins nor path feasibility depends on this draw.
        const int margin=policy==L3?36:policy==STATIC?12:
                         (flags&BUFFER)?30+6*s.padding_level:20+4*s.padding_level;
        const int pivot=start+q.pivot;
        const Mark draw=mark(j,r.cls,port,pivot);
        const int obs=draw.fail?FAIL_S:(draw.ms+999)/1000;
        const bool over=draw.fail||draw.ms>1000*margin;
        const int delay=obs+(over?OVERRUN_HOLD:0);
        assert(delay<=GUARD);
        book(plan,start,slot_weight(r.cls));
        const int handoff=start+q.delivery+delay;
        ++j.attempts;
        s.grants.push_back({id,bot,port,start,margin,draw.ms,draw.retries,delay,handoff,s.t,temporal,draw.fail});
        push(handoff,HANDOFF,int(s.grants.size())-1);
        r.free=start+q.base+delay;
        r.eta=start+q.base+margin;
        if(j.w>=0&&j.phase==1)s.rec[j.w].predicted[j.b]=start+q.delivery+margin;
        if(s.t<DAY){
            s.m[ALTERNATE]+=port!=j.port;
            s.m[HEAVY_DIVERSION]+=r.cls==0&&j.b!=0&&heavy;
            s.m[WAIT_S]+=start-j.released;
        }
        return true;
    }
    array<double,OBS> observe(){
        int reverse=0,hq=0,idle=0,nh=0,queued=0;
        double max_busy=0;
        for(int id:s.pending){const auto& j=s.jobs[id];reverse+=j.dir==1;hq+=j.b==0;}
        for(const auto& r:s.fleet)if(r.cls==0){++nh;idle+=r.free<=s.t;}
        for(int b=0;b<6;++b){queued+=int(s.bay_queue[b].size());max_busy=max(max_busy,s.busy[b]/double(bays));}
        array<double,OBS> o={double(queued),max_busy,queued-s.last_obs[0],
                            s.rejects/double(max(1,s.attempts)),double(reverse),reverse-s.last_obs[4],
                            hq/double(max(1,nh)),hq/double(1+idle),idle/double(max(1,nh)),
                            s.dock_ewma[0],s.dock_ewma[1],s.dock_ewma[2]};
        s.last_obs=o;s.rejects=0;s.attempts=0;
        return o;
    }
    int predict(const array<double,OBS>& o,const double* plan,int h) const {
        double best=-numeric_limits<double>::infinity();int winner=UNBOUND;
        for(int k=0;k<CLASSES_N;++k){
            const double* b=predictor+(h*CLASSES_N+k)*(X+1);
            double val=b[0];
            for(int f=0;f<OBS;++f)val+=b[f+1]*o[f];
            if(h)for(int f=0;f<4;++f)val+=b[OBS+1+f]*plan[f];
            if(val>best){best=val;winner=k;}
        }
        return winner;
    }
    static int levers(int k){
        constexpr array<int,5> bits={PACE,PRICED|EXACT,SCARCE,BUFFER,0};
        return TEMPORAL|bits[k];
    }
    bool delay_release(const Move& j) const {
        if(j.w<0)return s.t-j.released<600&&(s.last_obs[0]>=1||s.last_obs[4]>=1);
        if(j.phase==1||j.b==0||s.t-release(j.w)>=5400)return false;
        constexpr array<int,4> time{1600,1350,1050,750};
        const int align=min(480,max(0,time[0]-time[j.b]-220));
        const int hold=s.bay_queue[j.b+1].empty()?align:max(align,720);
        return s.t-j.released<hold;
    }
    double cost(const Move& j,const Vehicle& r,const Route& q,const Quote& quote,
                const array<double,3>& cap,const array<int,3>& total,const array<double,3>& pressure,
                double reverse,double backlog,bool heavy,int flags) const {
        const int typ=j.b==3?2:min(j.b,1);
        const double age=(s.t-j.released)/60., slack=j.w>=0?(release(j.w)+DUE-s.t)/60.:30-age;
        const double admission=(flags&TEMPORAL)?(quote.start-s.t)/60.:0.;
        const double dur=ceil(q.base/60.);
        const double exposure=r.cls==0&&j.b!=0&&heavy;
        double price=0;
        for(int c=r.cls;c<typ;++c)if(total[c]<total[typ]){
            double loss=dur/(4*(1+cap[c]));price+=8*(2*pressure[c]*loss+loss*loss);
        }
        price=min(price,16.);
        double join=0,tail=0,spread=0,var=0,progress=0,rescue=0,wagon_age=0;
        if(j.w>=0){
            constexpr array<double,4> service{28,23,18,13};
            const auto& w=s.rec[j.w];
            double hi=-1e9,lo=1e9,risk=-1e9,sibvar=0;int settled=0;
            for(int b=0;b<4;++b){
                settled+=w.back[b]>=0;
                if(b==j.b)continue;
                double mean=4+service[b],sd=hypot(2.,.25*mean);
                if(w.back[b]>=0){mean=(w.back[b]-s.t)/60.;sd=0;}
                else if(w.predicted[b]>=0){mean=max(1.,(w.predicted[b]-s.t)/60.);sd=.25*mean;}
                else if(w.start[b+1]>=0){mean=4+max(0.,service[b]-(s.t-w.start[b+1])/60.);sd=hypot(2.,.25*mean);}
                hi=max(hi,mean);lo=min(lo,mean);risk=max(risk,mean+1.645*sd);sibvar+=sd*sd;
            }
            double own=q.delivery/60.+admission+(j.phase==0?service[j.b]+4:0),wait=own+3;
            double so=.25*own,sw=hypot(so,2.);
            join=.65*(max(hi,wait)-max(hi,own))*(1+.18*settled)*(1+.35*(slack<8));
            tail=(max(risk,wait+1.645*sw)-max(risk,own+1.645*so))/4;
            spread=(max(hi,wait)-min(lo,wait)-max(hi,own)+min(lo,own))/4;
            var=(sqrt((sibvar+sw*sw)/4)-sqrt((sibvar+so*so)/4))/2;
            progress=(.5+.5*(j.phase==1))*(1+settled/4.);
            rescue=clamp(1.-abs(slack-max(hi,own)-18.)/50.,0.,1.);
            wagon_age=clamp((s.t-release(j.w))/7200.,0.,2.);
        }
        double result=.9*dur+.7*max(dur-slack,0.)-8-.26*min(age,28.)-.35*clamp(9-slack,0.,16.)+price-join;
        if(flags&TEMPORAL)result+=1.5*admission+2*quote.load+.15*min(reverse,3.)*admission;
        if(flags&PRICED)result+=meso*quote.toll;
        if(flags&SCARCE){
            const double bg=j.w<0?dual*(.15+min(age/20.,1.5)+min(backlog/24.,1.5)):0.;
            Features f={1.,dur/6.,admission/2.,quote.load,reverse,quote.toll,double(r.cls==0),exposure,price/8.,
                        join/3.,tail,spread,var,progress,rescue,wagon_age,double(j.w<0),bg/8.,age/30.,slack/90.,s.t/double(DAY)};
            for(auto& value:f)value=clamp(value,-4.,4.);
            result+=shape*(.9*(dur+admission)-5*rescue-2.5*progress-2*wagon_age)-bg;
            result-=strength*inner_product(f.begin(),f.end(),beta,0.);
            if(policy!=ALL)result+=(8+4*min(2.,pressure[0]))*exposure;
        }
        return result;
    }
    void dispatch(int flags){
        if(s.pending.empty())return;
        vector<int> free;
        array<int,3> total{},num{};
        array<double,3> cap{},pressure{};
        for(int i=0;i<int(s.fleet.size());++i){
            const auto& r=s.fleet[i];
            if(r.free<=s.t)free.push_back(i);
            const double soon=r.free<=s.t?1.:clamp(1.-(r.eta-s.t)/420.,0.,1.);
            for(int k=r.cls;k<3;++k){cap[k]+=soon;++total[k];}
        }
        if(free.empty())return;
        cal.prune(s.t);
        array<array<double,4>,2> queue{};
        array<double,4> bg{};
        vector<int> options;
        array<int,8> quota{};
        bool heavy=false;
        for(int id:s.pending){
            const auto& j=s.jobs[id];
            if(j.ready>s.t)continue;
            const int typ=j.b==3?2:min(j.b,1);
            ++num[typ];heavy|=j.b==0;
            queue[j.dir][j.b]+=1+min((s.t-j.released)/1200.,2.);
            bg[j.b]+=j.w<0;
            if((flags&PACE)&&delay_release(j)){if(s.t<DAY)++s.m[PACED];continue;}
            if(quota[2*j.b+(j.w<0)]++<2)options.push_back(id);
        }
        if(options.empty())return;
        for(int k=0;k<3;++k)pressure[k]=(num[k]+array<double,3>{.7,.8,1.}[k]*s.fleet.size()/8)/(1+cap[k]);
        vector<char> done(s.jobs.size());
        if(s.t-s.jobs[options.front()].released>=180){
            const int id=options.front();const auto& j=s.jobs[id];
            vector<tuple<double,int,int>> choices;
            const int look=(flags&TEMPORAL)?900:120;
            vector<Calendar::Grid> live;
            if(flags&PRICED)live=cal.forecast(s.t);
            for(int rb:free){
                const auto& r=s.fleet[rb];
                if(!fit(r.cls,j.b))continue;
                for(int alt=0;alt<=bool(flags&BUFFER);++alt){
                    const int port=j.port^alt;
                    const auto& q=route(r,j,port);
                    const double protect=(flags&SCARCE)&&r.cls==0&&j.b!=0&&heavy?(policy==ALL?5:13):0;
                    double key=q.base/60.+protect;
                    if(flags&PRICED){
                        const auto quote=cal.quote(q,s.t,slot_weight(r.cls),live,true,look);
                        if(quote.start<0)continue;
                        key+=(quote.start-s.t)/60.+2*quote.load+meso*quote.toll;
                    }
                    if(flags&BUFFER)key+=port_penalty(port);
                    choices.emplace_back(key,rb,port);
                }
            }
            sort(choices.begin(),choices.end());
            if(choices.empty()&&(flags&PRICED)&&any_of(free.begin(),free.end(),[&](int rb){return fit(s.fleet[rb].cls,j.b);})){
                ++s.attempts;++s.rejects;
            }
            for(auto [_,rb,port]:choices)if(commit(id,rb,port,flags,look,heavy)){
                done[id]=1;free.erase(find(free.begin(),free.end(),rb));options.erase(options.begin());break;
            }
        }
        if(!free.empty()&&!options.empty()){
            vector<Calendar::Grid> live;
            if(flags&TEMPORAL)live=cal.forecast(s.t);
            vector<vector<double>> matrix(options.size(),vector<double>(free.size()+options.size(),5e6));
            vector<vector<int>> ports(options.size(),vector<int>(free.size()));
            for(int row=0;row<int(options.size());++row){
                const auto& j=s.jobs[options[row]];
                matrix[row][free.size()+row]=1e4;
                bool compatible=false,feasible=false;
                for(int col=0;col<int(free.size());++col){
                    const auto& r=s.fleet[free[col]];
                    if(!fit(r.cls,j.b))continue;
                    compatible=true;
                    for(int alt=0;alt<=bool(flags&BUFFER);++alt){
                        const int port=j.port^alt;
                        const auto& q=route(r,j,port);
                        Quote quote;
                        if(flags&TEMPORAL){
                            quote=cal.quote(q,s.t,slot_weight(r.cls),live,flags&PRICED,180);
                            if(quote.start<0)continue;
                        }else if(flags&BUFFER){
                            quote.start=cal.find(q.static_plan,s.t,slot_weight(r.cls),120,false);
                            if(quote.start<0)continue;
                        }
                        feasible=true;
                        double key=cost(j,r,q,quote,cap,total,pressure,queue[1-j.dir][j.b]/12.,bg[j.b],heavy,flags);
                        if(flags&BUFFER)key+=port_penalty(port)+((flags&TEMPORAL)?0.:(quote.start-s.t)/60.);
                        if(key<matrix[row][col]){matrix[row][col]=key;ports[row][col]=port;}
                    }
                }
                if(compatible&&!feasible){++s.attempts;++s.rejects;}
            }
            const auto assignment=match(matrix);
            vector<Choice> proposed;
            for(int row=0;row<int(options.size());++row){
                const int col=assignment[row];
                if(col>=0&&col<int(free.size())&&matrix[row][col]<5e6)
                    proposed.emplace_back(options[row],free[col],ports[row][col],-1);
            }
            const auto selected=(flags&EXACT)?exact_batch(proposed):proposed;
            s.attempts+=int(proposed.size()-selected.size());
            s.rejects+=int(proposed.size()-selected.size());
            for(auto [id,rb,port,start]:selected)
                done[id]=commit(id,rb,port,flags,(flags&TEMPORAL)?180:120,heavy,start);
        }
        s.pending.erase(remove_if(s.pending.begin(),s.pending.end(),[&](int id){return done[id];}),s.pending.end());
    }
    double port_penalty(int port) const {
        // Only recent observed clearance times enter route balancing.
        int busy=0;
        for(auto g=s.grants.rbegin();g!=s.grants.rend()&&g->booked_at+600>s.t;++g)busy+=g->port==port;
        return .35*busy;
    }
    void drain(int end){
        while(!s.events.empty()&&s.events.top().t<=end){auto e=s.events.top();s.events.pop();event(e);}
        s.t=end;
    }
    int64_t probe(int relief,int begin){
        Sim fork(*this,relief,begin+RELIEF);
        for(int t=begin;t<begin+RELIEF;t+=STEP){fork.drain(t);fork.dispatch(TEMPORAL);}
        fork.drain(begin+RELIEF);
        assert(!fork.s.m[ILLEGAL]&&!fork.s.m[LINEAGE]);
        return fork.s.progress;
    }
    void epoch(int k,double* trace){
        const auto o=observe();
        if(policy==D1){
            double* row=trace+k*(OBS+5);
            copy(o.begin(),o.end(),row);
            const auto ref=probe(-1,s.t);
            int winner=UNBOUND;int64_t maximum=600;bool tie=false;
            for(int c=0;c<4;++c){
                const auto gain=probe(c,s.t)-ref;row[OBS+c]=double(gain);
                if(gain>maximum){winner=c;maximum=gain;tie=false;}
                else if(gain==maximum)tie=true;
            }
            row[OBS+4]=tie?UNBOUND:winner;
        }
        if(policy==REACTIVE||policy==BAPC||policy==NO_PACING){
            const double* plan=plans+k*8;
            const int active=predict(o,plan,0);
            int selected=active;
            if(policy!=REACTIVE){
                const int next=predict(o,plan,1),later=predict(o,plan+4,2);
                if(next!=UNBOUND&&(next==later||active==UNBOUND))selected=next;
            }
            ++s.m[ACT_BAY+selected];
            s.permits=levers(selected);
            if(policy==NO_PACING)s.permits&=~PACE;
        }
    }
    void audit(int* turnaround){
        vector<int> vehicle_clear(s.fleet.size());
        for(const auto& g:s.grants){
            const auto& q=route(s.fleet[g.vehicle],s.jobs[g.move],g.port);
            s.m[LINEAGE]+=g.booked_at<vehicle_clear[g.vehicle]||g.start<g.booked_at;
            vehicle_clear[g.vehicle]=g.start+q.base+g.delay;
        }
        // Add in-progress grants to the independent realized occupancy audit even beyond follow-up.
        for(const auto& g:s.grants)if(g.handoff>FOLLOW){
            const auto& r=s.fleet[g.vehicle];const auto& q=route(r,s.jobs[g.move],g.port);
            vector<Claim> claims;
            for(auto x:q.path)claims.push_back({x.r,g.start+x.s+(x.s>q.pivot?g.delay:0),g.start+x.e+(x.s>=q.pivot?g.delay:0)});
            for(auto x:merge_plan(move(claims)))cal.physical[x.r].push_back({x.s,x.e,slot_weight(r.cls)});
        }
        const auto [conflicts,blocks]=cal.audit(cal.physical);
        s.m[PHYSICAL]=conflicts;s.m[BLOCKED]=blocks;
        vector<int> durations;
        vector<pair<int,int>> wip;
        for(int i=0;i<n;++i){
            const auto& w=s.rec[i];const int start=release(i),end=w.end[5];
            s.m[Q]+=end>=0&&end<=DAY;s.m[SLO]+=end>=0&&end-start<=DUE;
            const int elapsed=(end>=0&&end<=FOLLOW?end:FOLLOW)-start;
            durations.push_back(elapsed);
            turnaround[i]=elapsed;
            s.m[UNFINISHED]+=end<0||end>FOLLOW;
            const int clipped=end>=0?min(DAY,end):DAY;
            s.m[WIP_S]+=clipped-start;
            wip.emplace_back(start,1);wip.emplace_back(clipped,-1);
            if(w.start[5]>=0&&w.start[5]<=DAY){s.m[KIT_S]+=w.start[5]-*min_element(w.back.begin(),w.back.end());++s.m[KIT_N];}
            auto order=[&](int a,int b){s.m[PRECEDENCE]+=b>=0&&(a<0||b<a);};
            order(start,w.arrive[0]);
            for(int b=0;b<6;++b){order(w.arrive[b],w.start[b]);order(w.start[b],w.end[b]);}
            for(int b=0;b<4;++b){order(w.end[0],w.out[b]);order(w.out[b],w.arrive[b+1]);order(w.end[b+1],w.back[b]);order(w.back[b],w.arrive[5]);}
            order(w.joined,w.arrive[5]);
        }
        sort(durations.begin(),durations.end());s.m[TAIL]=durations[(95*n+99)/100-1];
        for(int b=0;b<6;++b){
            vector<pair<int,int>> v;
            for(const auto& w:s.rec)if(w.start[b]>=0){v.emplace_back(w.start[b],1);v.emplace_back(w.end[b],-1);}
            sort(v.begin(),v.end());int use=0;
            for(auto [_,d]:v){use+=d;s.m[BAY_OVER]+=use<0||use>bays;}
            assert(!use);
        }
        sort(wip.begin(),wip.end());int64_t integral=0;
        int pop=0,prev=0;
        for(auto [e,k]:wip){integral+=int64_t(e-prev)*pop;pop+=k;prev=e;}
        assert(pop==0&&integral==s.m[WIP_S]);
    }
    void run(double* trace,int* turnaround){
        for(int w=0;w<n;++w)push(release(w),RELEASE,w);
        for(int i=0;i<count;++i)push(background[4*i],BG_RELEASE,i,background[4*i+1]);
        if(policy==D1)s.permits=TEMPORAL;
        if(policy==L3)s.permits=TEMPORAL|BUFFER;
        if(policy==ALL)s.permits=TEMPORAL|PRICED|SCARCE|BUFFER|EXACT;
        for(int t=0;t<FOLLOW;t+=STEP){
            drain(t);
            if(t<DAY&&t%EPOCH==0)epoch(t/EPOCH,trace);
            dispatch(s.permits);
            if(t==DAY-STEP)s.m[DENIAL]=cal.rejected;
        }
        drain(FOLLOW);
        audit(turnaround);
    }
};
}

API void set_dock_pivots(){
    auto& model=*const_cast<Input*>(input);
    assert(model.margin==p07::GUARD);
    for(auto& r:model.routes){
        const auto dock=find_if(r.path.begin(),r.path.end(),[&](auto x){return x.e==r.delivery;});
        assert(dock!=r.path.end()&&dock->s>=r.critical_end);
        r.pivot=dock->s;
        r.temp_plan.clear();r.static_plan.clear();
        for(auto x:r.path){
            const bool core=r.critical_begin<=x.s&&x.s<r.critical_end;
            const int pad=x.s>=r.pivot?model.margin:0;
            r.temp_plan.push_back({x.r,x.s,x.e+pad});
            r.static_plan.push_back({x.r,core?r.critical_begin:x.s,(core?r.critical_end:x.e)+pad});
        }
        r.temp_plan=merge_plan(move(r.temp_plan));r.static_plan=merge_plan(move(r.static_plan));
    }
}

API void p07_run(int nw,int nb,int nc,int bays,int arm,int seed,
                 const int* wx,const int* bx,const int* cx,const int* regimes,const int* fleet,
                 const int* cdf,const int* offsets,const double* plans,const double* beta,const double* classifier,
                 double dual,double strength,double shape,double meso,int64_t* out,double* trace,int* turnaround){
    using namespace p07;
    ::p07::Sim day(*input,nw,nb,bays,arm,seed,wx,bx,regimes,cdf,offsets,plans,beta,classifier,dual,strength,shape,meso);
    int i=0;
    for(int k=0;k<3;++k)for(int j=0;j<fleet[k];++j,++i){
        const bool staged=day.add_vehicle(k,i);
        assert(staged);
    }
    for(int k=0;k<nc;++k)day.cal.closed[cx[3*k]].push_back({cx[3*k+1],cx[3*k+2],0});
    day.run(trace,turnaround);
    copy(day.s.m.begin(),day.s.m.end(),out);
}
