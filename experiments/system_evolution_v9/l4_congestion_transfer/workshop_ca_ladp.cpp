#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <numeric>
#include <queue>
#include <tuple>
#include <vector>
using namespace std;
#define API extern "C" __declspec(dllexport)
namespace {
constexpr int DAY=86400, DUE=10800, TICK=30, A=180, LOOK=120, INF=100000000, K=16;
constexpr int FEATURES=21, BUCKET=90, HORIZON=720, BINS=HORIZON/BUCKET+1;
using Features = array<double,FEATURES>;
struct Quote {int start=-1; double load=0,toll=0;};
struct Claim {int r,s,e;};
struct Route {int origin,destination,base,delivery,pivot,critical_begin,critical_end; vector<Claim> path,static_plan,temp_plan;};
struct Occ {int s,e,w;};
struct Job {int w,b,phase,rel,due,dir,dock,lag,deferrals=0;};
struct Robot {int kind,home,free=0,eta=0;};
struct Event {int t,type,w,b,aux; bool operator>(const Event& x)const{return tie(t,type,w,b,aux)>tie(x.t,x.type,x.w,x.b,x.aux);}};
struct Rec {array<int,6> bay_enter{},bay_end{}; array<int,4> out{},back{},pred{}; int join=-1; Rec(){bay_enter.fill(-1);bay_end.fill(-1);out.fill(-1);back.fill(-1);pred.fill(-1);}};
struct Input {int nr,nh,margin; vector<array<int,2>> caps; vector<int> homes, corridors; vector<Route> routes;};
vector<Claim> merge_plan(vector<Claim> p){
    sort(p.begin(),p.end(),[](auto a,auto b){return tie(a.r,a.s,a.e)<tie(b.r,b.s,b.e);});
    vector<Claim> q; for(auto x:p) if(!q.empty()&&q.back().r==x.r&&q.back().e>=x.s) q.back().e=max(x.e,q.back().e); else q.push_back(x);
    return q;
}
const Input* input=nullptr;
int slot_weight(int c){return 3-c;}
bool fit(int c,int b){return b==0?c==0:b==3||c<=1;}
struct Calendar {
    const Input& in;
    vector<vector<Occ>> booked,closed,physical,reserved;
    int rejected=0,closure_rejects=0;
    Calendar(const Input& m):in(m),booked(m.nr),closed(m.nr),physical(m.nr),reserved(m.nr){}
    int clash(int r,int s,int e,int w,bool count) {
        int jump=s;
        for(auto x:closed[r])if(x.e>s&&x.s<e){closure_rejects+=count; jump=max(jump,x.e);}
        if(jump>s) return jump;
        auto& a=booked[r]; auto cap=in.caps[r];
        if(cap[0]==1){for(auto x:a) if(x.s>=e) break; else if(x.e>s)return x.e;return s;}
        int p=s;
        while(p<e){int cnt=1,units=w,next=e,clear=INF;
            for(auto x:a){if(x.s>p){next=min(next,x.s);break;} if(x.e>p){++cnt;units+=x.w;next=min(next,x.e);clear=min(clear,x.e);}}
            if(cnt>cap[0]||units>cap[1])return clear;
            p=next;
        }
        return s;
    }
    int find(const vector<Claim>& plan,int now,int w,int look,bool count=true){
        for(int t=now;t<=now+look;){int n=t;
            for(auto x:plan){int j=clash(x.r,t+x.s,t+x.e,w,count); if(j>t+x.s){n=j-x.s;break;}}
            if(n==t) return t;
            t=n;
        }
        rejected+=count;return -1;
    }
    // Fraction of corridor slot-seconds occupied in two offset grids, clipped to the booking horizon.
    using Grid = array<double,2*BINS>;
    void footprint(Grid& grid,int now,int s,int e,double weight) const {
        s=max(s,now);e=min(e,now+HORIZON);
        for(int d=0;d<2;d++)for(int p=s;p<e;){
            const int offset=d*(BUCKET/2), bin=(p-now+offset)/BUCKET;
            const int end=min(e,now+(bin+1)*BUCKET-offset);
            grid[d*BINS+bin]+=weight*(end-p)/BUCKET;
            p=end;
        }
    }
    vector<Grid> forecast(int now) const {
        vector<Grid> z(in.nr);
        for(int r:in.corridors)for(auto o:booked[r]){
            if(o.s>=now+HORIZON)break;
            footprint(z[r],now,o.s,o.e,1./in.caps[r][0]);
        }
        return z;
    }
    Quote quote(const Route& route,int now,int weight,const vector<Grid>& z,bool meso,int look=LOOK) {
        const int start=find(route.temp_plan,now,weight,look,false);
        Quote q{start};
        if(start<0)return q;
        for(auto claim:route.temp_plan){
            const int r=claim.r;
            if(!binary_search(in.corridors.begin(),in.corridors.end(),r))continue;
            Grid path{};
            footprint(path,now,start+claim.s,start+claim.e,1./in.caps[r][0]);
            q.load+=(claim.e-claim.s)/double(HORIZON)*accumulate(z[r].begin(),z[r].end(),0.)/2;
            for(int k=0;k<2*BINS;k++)if(meso)
                q.toll+=.5*z[r][k]*path[k]/in.caps[r][0];
        }
        return q;
    }
    void add(const Route& route,bool temporal,int t,int lag,int w){
        for(auto x:(temporal?route.temp_plan:route.static_plan)){
            Occ o{t+x.s,t+x.e,w}; auto& a=booked[x.r];
            reserved[x.r].push_back(o);
            a.insert(upper_bound(a.begin(),a.end(),o.s,[](int s,Occ y){return s<y.s;}),o);
        }
        for(auto x:route.path){
            physical[x.r].push_back({t+x.s+(x.s>=route.pivot?lag:0),t+x.e+(x.e>=route.pivot?lag:0),w});
        }
    }
    void prune(int t){for(auto& a:booked)a.erase(remove_if(a.begin(),a.end(),[&](auto x){return x.e<=t;}),a.end());}
    pair<int,int> audit(const vector<vector<Occ>>& ledger){int violations=0,blocks=0;
        for(int r=0;r<in.nr;++r){vector<tuple<int,int,int>> es;
            for(auto x:ledger[r]){
                es.emplace_back(x.s,1,x.w);es.emplace_back(x.e,-1,-x.w);
                for(auto y:closed[r])blocks+=x.s<y.e&&y.s<x.e;
            }
            sort(es.begin(),es.end());int n=0,w=0;
            for(auto [_,a,b]:es){n+=a;w+=b;violations+=n>in.caps[r][0]||w>in.caps[r][1]||n<0||w<0;}
            assert(!n&&!w);
        }
        return {violations,blocks};
    }
};
// Exact rectangular assignment at each epoch, with one private idle column per job.
vector<int> match(const vector<vector<double>>& a){
    int n=a.size(),m=a.front().size();assert(n<=m);
    vector<int> p(m+1),way(m+1);vector<double> u(n+1),v(m+1);
    for(int i=1;i<=n;++i){p[0]=i;int j0=0;vector<double> low(m+1,1e30);vector<char> used(m+1);
        do {used[j0]=1;int i0=p[j0],j1=0;double d=1e30;
            for(int j=1;j<=m;++j)if(!used[j]){double z=a[i0-1][j-1]-u[i0]-v[j];
                if(z<low[j]){low[j]=z;way[j]=j0;} if(low[j]<d){d=low[j];j1=j;}}
            for(int j=0;j<=m;++j)if(used[j]){u[p[j]]+=d;v[j]-=d;}else low[j]-=d;
            j0=j1;
        }while(p[j0]);
        do{int j1=way[j0];p[j0]=p[j1];j0=j1;}while(j0);
    }
    vector<int> out(n,-1);for(int j=1;j<=m;++j)if(p[j])out[p[j]-1]=j-1;return out;
}
struct Sim {
    const Input& in; Calendar cal; const int *wag,*lag,*bg; int nw,nb,bay_mode,arm;
    const double* beta; double dual, strength, meso_gain, shape;
    double* trace;
    int trace_rows=0;
    bool coupled() const {return arm&8;}
    bool priced() const {return arm&16;}
    double bg_credit(const Job& j,double age,double backlog) const {
        return j.w<0 ? dual*(.15+min(age/20.,1.5)+min(backlog/24.,1.5)) : 0.;
    }
    vector<Robot> bot; vector<Job> jobs; vector<int> pending; vector<Rec> rec;
    array<priority_queue<int,vector<int>,greater<int>>,6> servers;
    priority_queue<Event,vector<Event>,greater<Event>> events;
    array<int64_t,66> m{};
    int t=0;
    double reward=0;
    Sim(const Input& i,const int* w,const int* l,const int* b,int n,int g,int bay,int a,
        const double* co,double dd,double gain,double mg,double sh,double* tr)
        :in(i),cal(i),wag(w),lag(l),bg(b),nw(n),nb(g),bay_mode(bay),arm(a),beta(co),dual(dd),
         strength(gain),meso_gain(mg),shape(sh),trace(tr),rec(n){}
    void log(const Features& f){
        if(!trace)return;
        assert(trace_rows<DAY/TICK+1);
        double* out=trace+(FEATURES+2)*trace_rows++;
        *out++=t;*out++=reward;copy(f.begin(),f.end(),out);
    }
    void push(int when,int type,int w,int b=0,int aux=0){events.push({when,type,w,b,aux});}
    int dwell(int w,int b){const int x=wag[7*w+1+b];return bay_mode==0?(x*4+2)/3:bay_mode==2?(x*2+2)/3:x;}
    void start_bay(int w,int b){auto& s=servers[b];int st=max(t,s.top());s.pop();int end=st+dwell(w,b);s.push(end);
        assert(rec[w].bay_enter[b]<0);rec[w].bay_enter[b]=st;rec[w].bay_end[b]=end;
        m[24+b]+=max(0,min(DAY,end)-st); m[30+b]+=max(0,min(DAY,st)-t);push(end,1,w,b);
    }
    void offer(int w,int b,int phase,int j=-1){int due=w>=0?wag[7*w]+DUE:t+1800;
        int direction=phase==1?1:phase==0?0:bg[5*j+2], dock=w>=0?w%2:bg[5*j+3];
        int mark=w>=0?lag[8*w+4*phase+b]:bg[5*j+4];
        jobs.push_back({w,b,phase,t,max(t,due),direction,dock,mark});pending.push_back(int(jobs.size())-1);++m[39];
    }
    void event(Event e){auto [_,type,w,b,a]=e;
        if(type==0) start_bay(w,0);
        if(type==1){if(b==0){for(int j=0;j<4;j++)offer(w,j,0);}
            else if(b<5)offer(w,b-1,1);
            else reward+=4.+4.*(t<=wag[7*w]+DUE);
        }
        if(type==2)offer(-1,b,2,w);
        if(type==3){const auto& j=jobs[w];if(t<=DAY)++m[12];if(j.w>=0){auto& r=rec[j.w];
            reward+=.20+.25*(j.phase==1);
            if(j.phase==0){assert(r.out[b]<0);r.out[b]=t;start_bay(j.w,b+1);}
            else{assert(r.back[b]<0);r.back[b]=t;
                if(*min_element(r.back.begin(),r.back.end())>=0){r.join=t;start_bay(j.w,5);}}
        }else if(t<=DAY){++m[13];m[56]+=b==0;reward+=.45;}}
        if(type==4&&t<=DAY)++m[11];
    }
    const Route& route(const Robot& r,const Job& j)const{return in.routes[((((r.home*3+r.kind)*4+j.b)*2+j.dir)*2+j.dock)];}
    bool commit(int id,int rb,bool heavy_demand,bool escrow_offer=false){
        auto& j=jobs[id];auto& r=bot[rb];auto& q=route(r,j);int k=r.kind;
        if(!fit(k,j.b)||r.free>t){++m[7];return false;}
        int first=cal.find((arm&2)?q.temp_plan:q.static_plan,t,slot_weight(k),escrow_offer?900:LOOK);
        if(first<0)return false;
        const int delay=j.lag; assert(delay>=0&&delay<=in.margin);
        cal.add(q,arm&2,first,delay,slot_weight(k));
        // Clear release and L5 handoff use realized time; no sampled mark enters matching or booking.
        const int delivered=first+q.delivery+delay,cleared=first+q.base+delay;
        r.free=cleared;r.eta=first+q.base+in.margin;push(delivered,3,id,j.b);push(cleared,4,id);
        m[4]+=k==0;m[5]+=k==0&&j.b!=0&&heavy_demand;
        m[6]+=max(0,min(DAY,cleared)-t);m[44+k]+=max(0,min(DAY,cleared)-t);
        if(j.w>=0){m[48]+=first-t; if(j.phase==1)rec[j.w].pred[j.b]=first+q.delivery;}
        ++m[14];m[15]+=delay;m[43]+=first+q.pivot+delay<=DAY?delay:0;
        if(first+q.pivot+delay<=DAY)++m[10];
        if(j.dir==1){++m[16];m[17]+=first-j.rel;m[18]=max<int64_t>(m[18],first-j.rel);}
        m[19]+=first-j.rel;return true;
    }
    void dispatch(){
        if(pending.empty())return;
        cal.prune(t);
        array<int,3> cnt{},total{};array<double,3> cap{},pressure{};
        vector<int> free;
        for(int rb=0;rb<int(bot.size());rb++){
            auto r=bot[rb]; double soon=r.free<=t?1.:clamp(1.-max(0,r.eta-t)/420.,0.,1.);
            for(int c=r.kind;c<3;c++){cap[c]+=soon;++total[c];}
            if(r.free<=t)free.push_back(rb);
        }
        if(free.empty())return;
        for(int id:pending)++cnt[min(jobs[id].b==3?2:jobs[id].b,1+(jobs[id].b==3))];
        for(int c=0;c<3;c++)pressure[c]=(cnt[c]+array<double,3>{.7,.8,1.}[c]*bot.size()/8)/(1+cap[c]);
        bool h=cnt[0]>0;
        if(!h)for(int w=0;w<nw;w++)if(wag[7*w]<=t&&rec[w].back[0]<0){h=true;break;}
        // Both arms give the aged head first offer. The guard drains the loaded-route network lockset
        // while independent, compatible jobs may still book. The temporal adapter escrows up to 900 s.
        vector<char> done(jobs.size());
        Features post{};
        int assigned=0;
        if(t-jobs[pending.front()].rel>=A){int id=pending.front();bool ok=false;
            const auto& j=jobs[id];
            if(coupled()){
                const auto live=cal.forecast(t);
                vector<pair<double,int>> choices;
                for(int rb:free)if(fit(bot[rb].kind,j.b)){
                    const auto& r=bot[rb];const auto& q=route(r,j);
                    const auto edge=cal.quote(q,t,slot_weight(r.kind),live,priced(),900);
                    ++m[57];
                    if(edge.start<0){++m[58];continue;}
                    if(edge.toll>0)++m[59];
                    const double opportunity=r.kind==0&&j.b!=0&&h?shape*5.:0.;
                    choices.emplace_back((q.base+edge.start-t)/60.+opportunity+2*edge.load+meso_gain*edge.toll,rb);
                }
                sort(choices.begin(),choices.end());
                bool defer=false;
                if(!choices.empty()&&shape>0&&j.deferrals<3){
                    const int rb=choices.front().second;
                    defer=cal.find(route(bot[rb],j).temp_plan,t,slot_weight(bot[rb].kind),60,false)<0;
                }
                if(defer)++jobs[id].deferrals;
                else for(auto [_,rb]:choices)if(commit(id,rb,h,true)){ok=true;done[id]=1;break;}
            }else{
                stable_sort(free.begin(),free.end(),[&](int x,int y){return route(bot[x],j).base<route(bot[y],j).base;});
                for(int rb:free)if(fit(bot[rb].kind,j.b)&&commit(id,rb,h,arm&2)){ok=true;done[id]=1;break;}
            }
            if(!ok&&!(arm&2))++m[40];
            free.erase(remove_if(free.begin(),free.end(),[&](int rb){return bot[rb].free>t;}),free.end());sort(free.begin(),free.end());
        }
        vector<int> cand;
        if(coupled()){
            array<int,8> quotas{};
            for(int id:pending)if(!done[id]){
                const auto& j=jobs[id];
                if(quotas[2*j.b+(j.w<0)]++<3)cand.push_back(id);
            }
        }else for(int id:pending)if(!done[id]){cand.push_back(id);if(cand.size()==K)break;}
        if(!cand.empty()&&!free.empty()){
            vector<vector<double>> cost(cand.size(),vector<double>(free.size()+cand.size(),5e6));
            vector<Features> features(trace?cand.size()*free.size():0);
            vector<Calendar::Grid> live;
            array<array<double,4>,2> queue{};
            array<double,4> bg_backlog{};
            if(coupled()){
                live=cal.forecast(t);
                for(int id:pending)if(!done[id]){
                    const auto& j=jobs[id];
                    queue[j.dir][j.b]+=1+min((t-j.rel)/1200.,2.);
                    if(j.w<0)++bg_backlog[j.b];
                }
            }
            for(int row=0;row<int(cand.size());row++){
                auto j=jobs[cand[row]];int typ=j.b==3?2:min(j.b,1);double age=(t-j.rel)/60.,slack=(j.due-t)/60.;
                const double true_slack=j.w>=0?(wag[7*j.w]+DUE-t)/60.:slack;
                cost[row][free.size()+row]=10000;
                array<double,4> mean{},sd{};int settled=0;
                if(j.w>=0){auto& r=rec[j.w];for(int b=0;b<4;b++){
                    if(r.back[b]>=0){mean[b]=(r.back[b]-t)/60.;++settled;}
                    else if(r.pred[b]>=0){mean[b]=max(1.,(r.pred[b]-t)/60.);sd[b]=.25*mean[b];}
                    else if(r.bay_end[b+1]>=0&&r.bay_enter[b+1]<=t){
                        // Use only nominal dwell and elapsed time, not the sampled completion endpoint.
                        mean[b]=4+max(0.,array<double,4>{28,23,18,13}[b]-(t-r.bay_enter[b+1])/60.);sd[b]=hypot(2.,.25*mean[b]);
                    }else{mean[b]=4+array<double,4>{28,23,18,13}[b];sd[b]=hypot(2.,.25*mean[b]);}
                }}
                for(int col=0;col<int(free.size());col++){
                    auto r=bot[free[col]];if(!fit(r.kind,j.b))continue;const auto& q=route(r,j);
                    Quote live_quote;
                    if(coupled()){
                        live_quote=cal.quote(q,t,slot_weight(r.kind),live,priced());
                        ++m[57];
                        if(live_quote.start<0){++m[58];continue;}
                            if(live_quote.toll>0)++m[59];
                    }
                    double admission=coupled()?(live_quote.start-t)/60.:0.;
                    double dur=ceil(q.base/60.),price=0,join=0,tail=0,spread=0,var=0;
                    double predicted_join=0;
                    double base=.9*dur+.7*max(dur-slack,0.)-8-.26*min(age,28.)-.35*clamp(9-slack,0.,16.);
                    for(int c=r.kind;c<typ;c++)if(total[c]<total[typ]){
                        double loss=dur/(4*(1+cap[c]));price+=8*(2*pressure[c]*loss+loss*loss);
                    }
                    price=min(price,16.);
                    if(j.w>=0){double hi=-1e9,lo=1e9,risk=hi,sibvar=0.;
                        for(int b=0;b<4;b++)if(b!=j.b){hi=max(hi,mean[b]);lo=min(lo,mean[b]);risk=max(risk,mean[b]+1.645*sd[b]);sibvar+=sd[b]*sd[b];}
                        double own=q.delivery/60.+admission+(j.phase==0?array<double,4>{28,23,18,13}[j.b]+4:0),wait=own+3;
                         predicted_join=max(hi,own)+8.;
                        double so=.25*own,sw=hypot(so,2.);
                        join=.65*(max(hi,wait)-max(hi,own))*(1+.18*settled)*(1+.35*(slack<8));
                        tail=(max(risk,wait+1.645*sw)-max(risk,own+1.645*so))/4;
                        spread=(max(hi,wait)-min(lo,wait)-max(hi,own)+min(lo,own))/4;
                        var=(sqrt((sibvar+sw*sw)/4)-sqrt((sibvar+so*so)/4))/2;
                    }
                    double score=base+price-join;
                    if(coupled()){
                        const double reverse=queue[1-j.dir][j.b]/12.;
                        const double rescue=j.w>=0?clamp(1.-abs(true_slack-predicted_join-10.)/50.,0.,1.):0.;
                        const double wagon_age=j.w>=0?clamp((t-wag[7*j.w])/7200.,0.,2.):0.;
                        const double progress=j.w>=0?(.5+.5*(j.phase==1))*(1+settled/4.):0.;
                        double background=bg_credit(j,age,bg_backlog[j.b]);
                        score+=1.5*admission+2*live_quote.load+meso_gain*live_quote.toll
                               +.15*min(reverse,3.)*admission-background;
                        score+=shape*(.9*(dur+admission)-5*rescue-2.5*progress-2* wagon_age);
                        Features f={1.,dur/6.,admission/2.,live_quote.load,reverse,live_quote.toll,
                                    double(r.kind==0),double(r.kind==0&&j.b!=0&&h),price/8.,
                                    join/3.,tail,spread,var,progress,rescue,wagon_age,
                                    double(j.w<0),background/8.,age/30.,true_slack/90.,t/double(DAY)};
                        for(auto& v:f)v=clamp(v,-4.,4.);
                        if(trace)features[row*free.size()+col]=f;
                        score-=strength*inner_product(f.begin(),f.end(),beta,0.);
                    }else if(arm&4){double event=r.kind==0&&j.b!=0&&h;
                        array<double,19> edge={1,dur/6,q.destination/7.,-double(typ==0),-double(typ==1),-double(typ==2),base/10,min(5.,double(cand.size())/bot.size()),double(r.kind==0),t/double(DAY),double(j.w>=0),age/15,clamp(slack,-25.,25.)/15,price/8,join/3,event,tail,spread,var};
                        array<double,19> idle{};idle[2]=(6+r.home)/7.;idle[7]=edge[7];idle[8]=edge[8];idle[9]=edge[9];
                        score+=dual*event;for(int f=0;f<19;f++)score-=7*beta[f]*(clamp(edge[f],-5.,5.)-clamp(idle[f],-5.,5.));
                    }
                    cost[row][col]=score;
                }
            }
            auto a=match(cost);
            for(int row=0;row<int(cand.size());row++){
                const int col=a[row];
                if(col<0||col>=int(free.size())||cost[row][col]>=5e6)continue;
                if(commit(cand[row],free[col],h)){
                    done[cand[row]]=1;
                    ++assigned;
                    if(trace)for(int f=0;f<FEATURES;f++)post[f]+=features[row*free.size()+col][f]/4.;
                }
            }
        }
        pending.erase(remove_if(pending.begin(),pending.end(),[&](int id){return done[id];}),pending.end());
        if(assigned)log(post);
    }
    void run(bool oracle){
        for(int s=0;s<6;s++)for(int k=0;k<2;k++)servers[s].push(0);
        for(int w=0;w<nw;w++)push(wag[7*w],0,w);
        if(oracle){while(!events.empty()){auto e=events.top();events.pop();t=e.t;if(t>DAY)break;
            if(e.type==0)start_bay(e.w,0);
            else if(e.b==0)for(int j=1;j<=4;j++)start_bay(e.w,j);
            else if(e.b<5){bool ready=true;for(int j=1;j<=4;j++)ready&=rec[e.w].bay_end[j]<=t;
                if(ready&&rec[e.w].join<0){rec[e.w].join=t;start_bay(e.w,5);}}
        }}else{
            for(int i=0;i<nb;i++)push(bg[i*5],2,i,bg[i*5+1]);
            for(int tick=0;tick<DAY;tick+=TICK){while(!events.empty()&&events.top().t<=tick){auto e=events.top();events.pop();t=e.t;event(e);}t=tick;dispatch();}
            while(!events.empty()&&events.top().t<=DAY){auto e=events.top();events.pop();t=e.t;event(e);}
            t=DAY;log({});m[60]=trace_rows;
            auto [over,blocks]=cal.audit(cal.physical);m[8]=over;m[9]=blocks;
            auto [booked_overlap,booked_block]=cal.audit(cal.reserved);
            m[61]=booked_overlap;m[62]=booked_block;
            m[20]=cal.rejected;m[21]=cal.closure_rejects;
            for(int id:pending){
                const auto& j=jobs[id];
                if(j.dir==1){++m[41];m[42]+=DAY-j.rel;}
                if(j.w<0){++m[63];m[64]+=DAY-j.rel;}
            }
            for(int i=0;i<nb;i++)m[65]+=bg[5*i+1]==0;
        }
        vector<int> ts;int64_t sum=0,area=0;
        for(int w=0;w<nw;w++){
            auto& r=rec[w];int released=wag[7*w], end=r.bay_end[5];bool completed=end>=0&&end<=DAY;
            area+=(completed?end:DAY)-released;
            if(completed){ts.push_back(end-released);sum+=end-released;}
            if(released+DUE<=DAY){++m[1];m[2]+=completed&&end-released<=DUE;}
            if(!oracle){
                auto test=[&](int a,int b){m[22]+=b>=0&&(a<0||a>b);};test(released,r.bay_enter[0]);test(r.bay_enter[0],r.bay_end[0]);
                for(int b=0;b<4;b++){test(r.bay_end[0],r.out[b]);test(r.out[b],r.bay_enter[b+1]);test(r.bay_enter[b+1],r.bay_end[b+1]);test(r.bay_end[b+1],r.back[b]);}
                test(r.join,r.bay_enter[5]);test(r.bay_enter[5],r.bay_end[5]);
                if(r.join>=0){int first=*min_element(r.back.begin(),r.back.end());int last=*max_element(r.back.begin(),r.back.end());
                    assert(last==r.join);if(r.bay_enter[5]<=DAY){m[3]+=r.bay_enter[5]-first;++m[23];m[47]+=last-first;}}
            }
        }
        if(!oracle){
            for(int b=0;b<6;b++){
                vector<pair<int,int>> changes;
                for(auto& r:rec)if(r.bay_enter[b]>=0){changes.emplace_back(r.bay_enter[b],1);changes.emplace_back(r.bay_end[b],-1);}
                sort(changes.begin(),changes.end());int busy=0;
                for(auto [_,k]:changes){busy+=k;m[54]+=busy<0||busy>2;}
                assert(!busy);
            }
            vector<pair<int,int>> changes;
            for(int w=0;w<nw;w++){
                int end=rec[w].bay_end[5];changes.emplace_back(wag[7*w],1);changes.emplace_back(end<0?DAY:min(end,DAY),-1);
            }
            sort(changes.begin(),changes.end());int pop=0,prev=0;
            for(auto [at,k]:changes){m[55]+=int64_t(at-prev)*pop;pop+=k;prev=at;}
            assert(!pop&&m[55]==area&&!m[54]);
        }
        sort(ts.begin(),ts.end());m[0]=ts.size();m[36]=sum;m[37]=ts.empty()?0:ts[(95*ts.size()+99)/100-1];m[38]=area;
        m[49]=nw-m[0];m[50]=area-sum;
        m[51]=nb;m[52]=bot.size();m[53]=pending.size();
        assert(oracle||(!m[7]&&!m[8]&&!m[9]&&!m[22]&&!m[61]&&!m[62]&&m[39]==m[53]+m[14]&&m[11]<=m[12]&&m[12]<=m[14]));
    }
};
}
API void init_model(int nr,int nh,int margin,const int* caps,const int* homes,const int* pack){
    assert(input==nullptr);auto* in=new Input{nr,nh,margin};input=in;
    for(int i=0;i<nr;i++)in->caps.push_back({caps[2*i],caps[2*i+1]});
    in->homes.assign(homes,homes+nh);
    for(int p=0;p<nh*3*4*2*2;p++){
        int len=pack[0];Route r{pack[1],pack[2],pack[3],pack[4],pack[5],pack[6],pack[7]};pack+=8;
        for(int i=0;i<len;i++){
            Claim x{pack[0],pack[1],pack[2]};pack+=3;r.path.push_back(x);
            bool core=x.s>=r.critical_begin&&x.s<r.critical_end;
            int e=core?r.critical_end:x.e;
            r.static_plan.push_back({x.r,core?r.critical_begin:x.s,e+(e>=r.pivot?margin:0)});
            r.temp_plan.push_back({x.r,x.s,x.e+(x.e>=r.pivot?margin:0)});
        }
        r.static_plan=merge_plan(r.static_plan);r.temp_plan=merge_plan(r.temp_plan);in->routes.push_back(move(r));
    }
}
API void init_corridors(int count,const int* corridors){
    auto& in=*const_cast<Input*>(input);
    in.corridors.assign(corridors,corridors+count);
    assert(is_sorted(in.corridors.begin(),in.corridors.end()));
}
API void release_model(){delete input;input=nullptr;}
API void workshop_run(int nw,int nb,int nc,int mode,int arm,int nhml,const int* wx,const int* lx,const int* bx,const int* cx,const int* mx,const double* beta,double dual,double strength,double meso_gain,double shape,int64_t* out,double* trace){
    auto& in=*input;Sim s(in,wx,lx,bx,nw,nb,mode,arm,beta,dual,strength,meso_gain,shape,trace);
    if(arm<0){s.run(true);copy(s.m.begin(),s.m.end(),out);return;}
    vector<array<int,2>> use(in.nh);
    for(int i=0,k=0;k<3;k++)for(int j=0;j<mx[k];j++,i++){
        int home=i%in.nh,tries=0;
        for(;tries<in.nh;tries++,home=(home+1)%in.nh){auto cap=in.caps[in.homes[home]];if(use[home][0]<cap[0]&&use[home][1]+slot_weight(k)<=cap[1])break;}
        assert(tries<in.nh);++use[home][0];use[home][1]+=slot_weight(k);s.bot.push_back({k,home});
    }
    assert(int(s.bot.size())==nhml);
    for(int i=0;i<nc;i++)s.cal.closed[cx[3*i]].push_back({cx[3*i+1],cx[3*i+2],0});
    s.run(arm<0);copy(s.m.begin(),s.m.end(),out);
}
