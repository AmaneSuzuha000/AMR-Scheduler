// P01 executor diagnostic, C++17. P01 v1.8 concepts adapted in this sandbox.
#include <algorithm>
#include <array>
#include <atomic>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <numeric>
#include <queue>
#include <random>
#include <thread>
#include <tuple>
#include <vector>

using U = uint64_t;
constexpr int V=184, W=24, H=56, T=480, F=8, R=144, CAP=72;
constexpr U Full=(U(1)<<(H+1))-1;
U lo(int n) {return (U(1)<<n)-1;}
U range(int a,int b) {return lo(b)^lo(a);}
int ctz(U x) {assert(x);return __builtin_ctzll(x);}
void mix(U& h,U x) {h=(h^x)*1099511628211ULL;}
struct Edge {int a,b,rev=-1; bool cut=false;};
struct Graph {
    int id[22][9];
    std::vector<std::array<int,2>> xy;
    std::array<std::vector<int>,V> out;
    std::array<std::vector<int>,2> sites;
    std::vector<Edge> edges;
    std::array<std::array<int,V>,V> dist;
    Graph() {
        for(int x=0;x<22;++x) for(int y=0;y<9;++y) {
            id[x][y]=-1;
            if(x>=10 && x<=11 && y!=2 && y!=6) continue;
            id[x][y]=int(xy.size()); xy.push_back({x,y});
            if(x<10 || x>11) sites[x>11].push_back(id[x][y]);
        }
        assert(xy.size()==V && sites[0].size()==90 && sites[1].size()==90);
        for(int a=0;a<V;++a) {
            const auto [x,y]=xy[a];
            for(const auto [dx,dy]:{std::array<int,2>{1,0},{-1,0},{0,1},{0,-1}}) {
                const int p=x+dx,q=y+dy;
                if(p<0 || p>=22 || q<0 || q>=9 || id[p][q]<0) continue;
                if(x==10 || x==11 || p==10 || p==11) {
                    if(!dy && dx==(y==2?1:-1)) {/* directed bridge */}
                    else continue;
                }
                out[a].push_back(int(edges.size()));
                edges.push_back({a,id[p][q],-1,(x==10 && p==11)||(x==11 && p==10)});
            }
        }
        for(auto& e:edges) for(int j:out[e.b]) if(edges[j].b==e.a) e.rev=j;
        for(int a=0;a<V;++a) {
            auto& d=dist[a]; d.fill(999); d[a]=0;
            std::queue<int> q; q.push(a);
            while(!q.empty()) {int p=q.front();q.pop();
                for(int i:out[p]) {int b=edges[i].b;if(d[b]==999) {d[b]=d[p]+1;q.push(b);}}
            }
            assert(*std::max_element(d.begin(),d.end())<999);
        }
    }
};
struct Job {int goal,rel,stay;};
struct Work {
    int n=0;
    std::array<int,R> start{};
    std::array<std::array<Job,4>,R> jobs{};
    std::array<std::array<unsigned char,T>,R> pause{};
    U base=1469598103934665603ULL, delays=1469598103934665603ULL;
};
Work generate(const Graph& g,int seed,int n,double sigma) {
    Work w; w.n=n;
    auto s=g.sites;
    std::mt19937 sh(seed+64817);
    for(auto& row:s) std::shuffle(row.begin(),row.end(),sh);
    for(int i=0;i<n;++i) {
        std::mt19937 rng(seed+75619u+104729u*i);
        std::normal_distribution<double> gauss;
        mix(w.base,w.start[i]=s[i&1][i/2]);
        for(int k=0;k<4;++k) {
            const auto& goals=g.sites[(i+k+1)&1];
            const int v=goals[rng()%goals.size()];
            const int release=k==0?0:112*k+int(rng()%17)-8;
            const int dwell=std::max(2,int(std::lround(8+4*gauss(rng))));
            w.jobs[i][k]={v,release,dwell};
            for(int a:{v,release,dwell}) mix(w.base,a);
        }
        for(int t=0;t<T;t+=12) {
            const bool event=rng()%100<28;
            const double z=std::abs(gauss(rng));
            mix(w.base,event); mix(w.base,U(std::llround(z*1e9)));
            const int len=int(std::lround(z*sigma*4));
            if(event) for(int j=t;j<std::min(T,t+len);++j) w.pause[i][j]=1;
        }
        for(int bit:w.pause[i]) mix(w.delays,bit);
    }
    return w;
}
struct Metrics {
    int done=0, ontime=0, moves=0, cross0=0, cross1=0, stall=0, longest=0, last=0;
    int dep=0, shield=0, paused=0, pairs=0, coflow=0, warn=0, minSq=1024;
    int decoded=0, carried=0, reused=0, improved=0, expansions=0;
};
struct Move {int edge,at,id=0,dep=0;};
using Paths=std::vector<std::vector<Move>>;
struct Robot {int v=0, edge=-1, at=-1, finish=-1, serviceAt=-1, task=0, next=0, stall=0, blocker=-1;};
struct World {
    const Graph& g; const Work& w; const int src,dst;
    std::vector<Robot> r;
    std::array<int,V> park,in,depart,until;
    std::vector<int> usedEdge,started{-1000};
    World(const Graph& g,const Work& w,bool swept):g(g),w(w),src(swept?4:8),dst(swept?4:0),usedEdge(g.edges.size()) {
        park.fill(-1);in.fill(-1);depart.fill(-1);until.fill(0);
        for(int i=0;i<w.n;++i) {const int a=w.start[i];assert(park[a]<0);park[a]=i;r.push_back({a});}
    }
    const Job* job(int i,int t) const {int k=r[i].task;return k<4 && w.jobs[i][k].rel<=t?&w.jobs[i][k]:nullptr;}
    void reset(int serial) {for(auto& s:r)s.next=0;started.resize(serial+1,-1000);}
    void settle(int t,bool actual,Metrics& m) {
        for(int i=0;i<w.n;++i) {
            auto& s=r[i];
            if(s.edge>=0) {
                if(t!=s.at+F) continue;
                const auto e=g.edges[s.edge]; s.v=e.b; s.edge=-1;
                assert(park[e.b]<0 && in[e.b]==i && until[e.b]<=t);
                park[e.b]=i;in[e.b]=-1;
                if(actual) {++m.moves; if(e.cut) (g.xy[e.b][1]==2?m.cross0:m.cross1)++;}
            }
            auto j=job(i,t);
            if(j && s.finish>=0 && t>=s.finish) {
                if(actual) {++m.done;m.ontime+=t-j->rel<=180;m.longest=std::max(m.longest,t-m.last);m.last=t;}
                ++s.task;s.finish=s.serviceAt=-1;j=job(i,t);
            }
            if(j && s.finish<0 && j->goal==s.v) {s.serviceAt=t; s.finish=t+(actual?j->stay:8);}
        }
    }
    int block(int ei,int t) const {
        const auto e=g.edges[ei];
        if(park[e.b]>=0) return park[e.b];
        if(in[e.b]>=0) return in[e.b];
        if(until[e.b]>t+dst) return depart[e.b];
        if(e.rev>=0 && usedEdge[e.rev]>t) return depart[e.b];
        return -1;
    }
    void launch(int i,const Move& a,int t) {
        const auto e=g.edges[a.edge];
        assert(r[i].edge<0 && park[e.a]==i && block(a.edge,t)<0 && until[e.a]<=t);
        park[e.a]=-1;in[e.b]=i;depart[e.a]=i;until[e.a]=t+src;usedEdge[a.edge]=t+F;
        r[i].edge=a.edge;r[i].at=t;
        if(a.id) started[a.id]=t;
    }
    void nominal(int t) {for(auto& s:r) if(s.finish>=0)s.finish=std::max(t,s.serviceAt+8);}
};

// Independent center-trajectory audit. Coordinates are exact integers in 1/32 m.
// The audit does not read park/in/until, the reservation ledger, or the shield mode.
int progress(int k) {assert(k>=0 && k<=8);return k<=4?k*k:32-(8-k)*(8-k);}
struct Auditor {
    struct Box {int a,b,lx,hx,ly,hy;};
    std::array<Box,R> boxes;
    std::array<int,V> head;
    std::array<int,2*R> next;
    void interval(const World& w,int t,Metrics& m) {
        head.fill(-1);
        auto sep=[](int a,int b,int c,int d){return std::max(0,std::max(a-d,c-b));};
        auto put=[&](int v,int i,int idx) {
            const auto a=boxes[i];
            for(int j=head[v];j>=0;j=next[j]) {
                const auto b=boxes[j/2];
                if(a.a!=a.b && b.a!=b.b && ((a.a==b.a && a.b==b.b)||(a.a==b.b && a.b==b.a)) && v!=std::min(a.a,a.b)) continue;
                const int x=sep(a.lx,a.hx,b.lx,b.hx),y=sep(a.ly,a.hy,b.ly,b.hy),sq=x*x+y*y;
                m.minSq=std::min(m.minSq,sq); ++m.pairs;
                if(sq*625<=123904) ++m.warn; // (0.44*32)^2, exact: (352/25)^2
                if(a.a!=a.b && b.a!=b.b && ((a.a==b.b && a.b!=b.a)||(a.b==b.a && a.a!=b.b))) ++m.coflow;
            }
            next[idx]=head[v];head[v]=idx;
        };
        for(int i=0;i<w.w.n;++i) {
            const auto s=w.r[i];const int a=s.v,b=s.edge<0?a:w.g.edges[s.edge].b;
            const auto [x,y]=w.g.xy[a];const auto [u,v]=w.g.xy[b];
            const int p=s.edge<0?0:progress(t-s.at),q=s.edge<0?0:progress(t+1-s.at);
            const int x0=32*x+(u-x)*p,x1=32*x+(u-x)*q,y0=32*y+(v-y)*p,y1=32*y+(v-y)*q;
            boxes[i]={a,b,std::min(x0,x1),std::max(x0,x1),std::min(y0,y1),std::max(y0,y1)};
            put(a,i,2*i);if(a!=b)put(b,i,2*i+1);
        }
    }
};
struct Ledger {
    const World& w; int epoch;
    std::array<U,V> v{};
    std::vector<U> e;
    Ledger(const World& w,int t):w(w),epoch(t),e(w.g.edges.size()) {}
    template<bool check> bool path(int a,const std::vector<Move>& p) {
        auto use=[](U& slot,U mask) {if constexpr(check)return !(slot&mask);else slot^=mask;return true;};
        int q=0;
        for(const auto& m:p) {
            const auto b=w.g.edges[m.edge];int d=m.at-epoch;
            if(b.a!=a || d<q || d+F>H) return false;
            if constexpr(check) if(b.rev>=0 && (e[b.rev]&range(d,d+F))) return false;
            if(!use(v[a],range(q,d+w.src))||!use(v[b.b],range(d+w.dst,d+F))||!use(e[m.edge],range(d,d+F)))return false;
            q=d+F;a=b.b;
        }
        return use(v[a],range(q,H+1));
    }
    U opens(int edge) const {
        const auto b=w.g.edges[edge];
        const U same=e[edge] | (b.rev<0?0:e[b.rev]);
        auto expand=[](U x,int k) {U a=x;for(int j=1;j<k;++j)a|=x>>j;return a;};
        return lo(H-F+1)&~(expand(v[b.b]>>w.dst,F+1-w.dst)|expand(same,F));
    }
};
struct Label {int v,t,g,end,prev,ei,d,next=-1;bool live=true;};
struct Search {
    const World& w; Ledger& l; const std::array<int,V>& density;
    const bool ea;
    std::array<std::array<int,H+1>,V> stamp{},head;
    std::vector<int> edgeStamp;
    std::vector<U> edgeFree;
    int tag=0;
    std::vector<Label> labels;
    std::vector<std::pair<int,int>> heap;
    Search(const World& w,Ledger& l,const std::array<int,V>& d,bool a):w(w),l(l),density(d),ea(a),edgeStamp(w.g.edges.size()),edgeFree(w.g.edges.size()) {
        labels.reserve(700);heap.reserve(700);
    }
    std::vector<Move> solve(int start,int goal,int ready,Metrics& m) {
        if(start==goal || ready>H-F) return {};
        ++tag;labels.clear();heap.clear();
        auto gapEnd=[&](int v,int q){U next=l.v[v]>>q;return next?q+ctz(next)-1:H;};
        auto insert=[&](int v,int t,int g,int parent,int edge,int d,int end) {
            int& ptr=head[v][end];
            if(stamp[v][end]!=tag) {stamp[v][end]=tag;ptr=-1;}
            int alive=0,worst=-1;
            for(int old=ptr;old>=0;old=labels[old].next) {
                const auto& s=labels[old];
                if(s.live && s.t<=t && s.g+100*(t-s.t)<=g)return;
            }
            for(int old=ptr;old>=0;old=labels[old].next) {
                auto& s=labels[old];if(!s.live)continue;
                if(t<=s.t && g+100*(s.t-t)<=s.g){s.live=false;continue;}
                ++alive;
                if(worst<0 || std::tie(labels[worst].g,labels[worst].t)<std::tie(s.g,s.t))worst=old;
            }
            if(alive>=(ea?3:1)) {
                if(std::tie(g,t)>=std::tie(labels[worst].g,labels[worst].t))return;
                labels[worst].live=false;
            }
            labels.push_back({v,t,g,end,parent,edge,d,ptr});ptr=int(labels.size())-1;
            heap.push_back({g+100*F*w.g.dist[v][goal],ptr});
            std::push_heap(heap.begin(),heap.end(),std::greater<>());
        };
        assert(!(l.v[start]&1));
        insert(start,0,0,-1,-1,-1,gapEnd(start,0));
        int pick=0;
        std::pair<int,int> quality{w.g.dist[start][goal],0};
        for(int exp=0;exp<CAP && !heap.empty();) {
            std::pop_heap(heap.begin(),heap.end(),std::greater<>());
            int id=heap.back().second;heap.pop_back();
            const Label s=labels[id];if(!s.live)continue;
            ++exp;++m.expansions;
            const int dist=w.g.dist[s.v][goal];
            if(s.end==H && std::pair<int,int>{dist,s.g}<quality){quality={dist,s.g};pick=id;}
            if(!dist && s.end==H)break;
            const int begin=std::max(ready,s.t),end=std::min(H-F,s.end-w.src+1);
            if(begin>end)continue;
            for(int e:w.g.out[s.v]) {
                if(edgeStamp[e]!=tag) {edgeStamp[e]=tag;edgeFree[e]=l.opens(e);}
                U ds=edgeFree[e]&range(begin,end+1);
                const int v=w.g.edges[e].b;
                int prevEnd=-1,bestPrice=0;
                while(ds) {
                    const int d=ctz(ds),q=d+F,b=gapEnd(v,q);ds&=ds-1;
                    int price=0;
                    if(ea) {
                        for(int ei:w.g.out[v]) {
                            const U booked=l.v[w.g.edges[ei].b]>>d;
                            price+=6*(2*(booked&1)+((booked>>F)&1));
                        }
                        price+=(density[s.v]+density[v])*std::max(0,8-d/F)/8;
                    }
                    if(b==prevEnd && price>=bestPrice) continue;
                    prevEnd=b;bestPrice=price;
                    insert(v,q,s.g+100*(q-s.t)+8*price,id,e,d,b);
                    if(!ea) ds&=~lo(b-F+1);
                }
            }
        }
        std::vector<Move> p;
        for(int i=pick;labels[i].prev>=0;i=labels[i].prev)p.push_back({labels[i].ei,l.epoch+labels[i].d});
        std::reverse(p.begin(),p.end());return p;
    }
};

Paths plan(const World& w,int t,int arm,const std::array<int,V>& d,Metrics& m,const Paths* guide=nullptr) {
    Paths p(w.w.n);
    Ledger ledger(w,t);Search s(w,ledger,d,arm==1);
    std::array<int,R> goal{},ready{};
    auto swapPath=[&](int i,std::vector<Move> path) {
        int a=w.r[i].v;
        assert(ledger.path<true>(a,path));
        const bool ok=ledger.path<false>(a,path); assert(ok);
        p[i]=std::move(path);
    };
    auto release=[&](int i) {const bool ok=ledger.path<false>(w.r[i].v,p[i]);assert(ok);};
    int first=-1, second=-1;
    for(int k=0;k<w.w.n;++k) {
        const int i=(k+t/W)%w.w.n;const auto& r=w.r[i];assert(r.edge<0);
        auto j=w.job(i,t);goal[i]=j?j->goal:r.v;ready[i]=r.finish<0?0:std::max(0,r.serviceAt+8-t);
        if(guide && !(*guide)[i].empty()){swapPath(i,(*guide)[i]);++m.reused;}
        else swapPath(i,{});
        if(goal[i]!=r.v && (first<0 || r.stall>w.r[first].stall))first=i;
    }
    auto solve=[&](int i){swapPath(i,s.solve(w.r[i].v,goal[i],ready[i],m));};
    for(int k=0;k<w.w.n;++k) {
        const int i=(k+t/W)%w.w.n;
        if(goal[i]==w.r[i].v || (guide && !(*guide)[i].empty()))continue;
        release(i);solve(i);
    }
    if(arm==2 && first>=0) {
        second=w.r[first].blocker;
        if(second<0 || second==first || goal[second]==w.r[second].v) for(int i=0;i<w.w.n;++i) {
            if(i!=first && goal[i]!=w.r[i].v && w.g.dist[w.r[first].v][w.r[i].v]<=3){second=i;break;}
        }
        if(second>=0 && second!=first && goal[second]!=w.r[second].v) {
            auto quality=[&](int i) {return 4*F*w.g.dist[p[i].empty()?w.r[i].v:w.g.edges[p[i].back().edge].b][goal[i]]+(p[i].empty()?0:p[i].back().at+F-t);};
            const int old=quality(first)+quality(second);auto a=p[first],b=p[second];
            auto repair=[&](int i,const std::vector<Move>& oldPath){
                release(i);auto proposal=s.solve(w.r[i].v,goal[i],ready[i],m);
                if(!ledger.path<true>(w.r[i].v,proposal))proposal=oldPath;
                swapPath(i,std::move(proposal));
            };
            repair(second,b);repair(first,a);
            if(quality(first)+quality(second)<old)++m.improved;
            else {release(first);release(second);swapPath(first,std::move(a));swapPath(second,std::move(b));}
        }
    }
    return p;
}

std::vector<int> lengths(const Paths& p) {std::vector<int> l;for(const auto& r:p)l.push_back(int(r.size()));return l;}
void tag(Paths& p,const Graph& g,int src,int dst,int& serial,const Paths* prefix=nullptr) {
    std::array<std::vector<std::pair<int,int>>,V> dep;
    if(prefix) for(const auto& row:*prefix)for(const auto& a:row)dep[g.edges[a.edge].a].push_back({a.at+src,a.id});
    for(auto& row:p)for(auto& a:row){a.id=++serial;dep[g.edges[a.edge].a].push_back({a.at+src,a.id});}
    for(auto& row:p)for(auto& a:row){
        std::pair<int,int> best{-1,0};
        for(auto b:dep[g.edges[a.edge].b])if(b.first<=a.at+dst && b>best) best=b;
        a.dep=best.second;
    }
}
void runWindow(World& w,const Paths& p,const std::vector<int>& len,int from,int to,bool actual,Metrics& m,Paths* trace=nullptr) {
    Auditor audit;
    for(int t=from;t<to;++t) {
        w.settle(t,actual,m);
        if(t+F<=to) for(int k=0;k<w.w.n;++k) {
            const int i=(k+from/W)%w.w.n;auto& s=w.r[i];
            if(s.edge>=0 || s.finish>=0 || s.next>=len[i] || !w.job(i,t))continue;
            const auto& a=p[i][s.next];
            if(t<a.at || w.g.edges[a.edge].a!=s.v)continue;
            if(actual && w.w.pause[i][t]) {++m.paused;continue;}
            if(a.dep && (w.started[a.dep]<0 || w.started[a.dep]+w.src>t+w.dst)) {++m.dep;continue;}
            s.blocker=w.block(a.edge,t);
            if(s.blocker>=0){++m.shield;continue;}
            w.launch(i,a,t);++s.next;
            if(trace){auto b=a;b.at=t;(*trace)[i].push_back(b);}
        }
        if(actual){
            audit.interval(w,t,m);
            for(int i=0;i<w.w.n;++i) {
                auto& s=w.r[i];auto j=w.job(i,t);
                if(s.edge<0 && s.finish<0 && j && s.v!=j->goal){++m.stall;++s.stall;}
                else {s.stall=0;s.blocker=-1;}
            }
        }
    }
    w.settle(to,actual,m);
}

struct Condition {int seed,g,l,j,arm;};
struct Result {U jobs=0,delays=0; Metrics m;};
Result run(const Graph& g,Condition c) {
    const auto w=generate(g,c.seed,c.l?144:18,c.j?2.5:0.2);
    World a(g,w,c.g);
    Result o{w.base,w.delays,{}};auto& m=o.m;
    std::array<int,V> d{};
    Paths pending(w.n);
    int serial=0;
    for(int t=0;t<T;t+=W) {
        a.settle(t,true,m);
        if(c.arm==1) {
            for(auto& x:d)x=3*x/4;
            for(const auto& s:a.r)if(s.stall>=6){d[s.v]=std::min(32,d[s.v]+12);for(int ei:g.out[s.v]){int v=g.edges[ei].b;d[v]=std::min(32,d[v]+6);}}
        }
        if(c.arm!=2 || t==0) {
            pending=plan(a,t,c.arm,d,m);
            if(c.arm==2)tag(pending,g,a.src,a.dst,serial);
            a.reset(serial);
        }
        const auto full=lengths(pending);
        if(c.arm!=2 || t+W==T){runWindow(a,pending,full,t,t+W,true,m);continue;}
        World prediction=a;prediction.nominal(t);
        Paths prefix(w.n),guide(w.n);
        Metrics scratch;
        runWindow(prediction,pending,full,t,t+W,false,scratch,&prefix);
        const auto cut=lengths(prefix);
        auto replay=prediction;
        runWindow(replay,pending,full,t+W,t+W+H,false,scratch,&guide);
        auto batch=plan(prediction,t+W,2,d,m,&guide);
        tag(batch,g,a.src,a.dst,serial,&prefix);
        runWindow(a,pending,cut,t,t+W,true,m);
        for(int i=0;i<w.n;++i) {
            const auto n=a.r[i].next;
            assert(n<=cut[i]);m.decoded+=cut[i];m.carried+=cut[i]-n;
            std::vector<Move> joined;
            for(int j=n;j<cut[i];++j){auto mv=pending[i][j];mv.at=std::min(mv.at,t+W);joined.push_back(mv);}
            joined.insert(joined.end(),batch[i].begin(),batch[i].end());pending[i]=std::move(joined);
        }
        a.reset(serial);
    }
    m.longest=std::max(m.longest,T-m.last);
    assert(m.warn==0);
    return o;
}
int edge(const Graph& g,int a,int b){for(int i:g.out[a])if(g.edges[i].b==b)return i;assert(false);return -1;}
void fixture(const Graph& g) {
    Work w;w.n=2;int a=g.id[2][3],b=g.id[3][3],c=g.id[4][3];w.start[0]=b;w.start[1]=a;
    w.jobs[0][0]={c,0,2};w.jobs[1][0]={b,0,2};
    const int ab=edge(g,a,b),bc=edge(g,b,c),cb=edge(g,c,b);
    World coarse(g,w,false),swept(g,w,true);
    for(auto* x:{&coarse,&swept}){assert(x->block(ab,0)==0);x->launch(0,{bc,0},0);assert(x->block(cb,1)>=0);}
    assert(coarse.block(ab,0)>=0 && swept.block(ab,0)<0);
    swept.launch(1,{ab,0},0);Auditor aud;Metrics m;
    for(int t=0;t<F;++t)aud.interval(swept,t,m);
    assert(m.coflow==8 && m.warn==0);
    coarse.settle(8,false,m);assert(coarse.block(ab,8)<0);
    for(int t=0;t<3;++t)w.pause[0][t]=1;
    for(bool fine:{false,true}){
        World x(g,w,fine);Paths p{{{bc,0,1,0}},{{ab,fine?0:8,2,1}}};x.reset(2);Metrics y;
        runWindow(x,p,lengths(p),0,24,true,y);
        assert(y.moves==2 && y.dep>0 && y.warn==0 && x.started[1]==3 && x.started[2]==(fine?3:11));
    }
}
int main(int argc,char** argv) {
    Graph g; fixture(g);
    const int threads=argc>1?std::stoi(argv[1]):8;
    std::vector<Condition> c;Condition x;
    while(std::cin>>x.seed>>x.g>>x.l>>x.j>>x.arm)c.push_back(x);
    std::vector<Result> result(c.size());std::atomic<size_t> next{0};
    auto worker=[&] {for(size_t i=next++;i<c.size();i=next++)result[i]=run(g,c[i]);};
    std::vector<std::thread> pool;for(int i=1;i<threads;++i)pool.emplace_back(worker);worker();for(auto& t:pool)t.join();
    for(size_t i=0;i<c.size();++i) {
        auto s=c[i];const auto& o=result[i];const auto& m=o.m;
        std::cout<<s.seed<<' '<<s.g<<' '<<s.l<<' '<<s.j<<' '<<s.arm<<' '<<o.jobs<<' '<<o.delays;
        for(int v:{m.done,m.ontime,m.moves,m.cross0,m.cross1,m.stall,m.longest,m.dep,m.shield,m.paused,m.pairs,m.coflow,m.warn,m.minSq,m.decoded,m.carried,m.reused,m.improved,m.expansions})std::cout<<' '<<v;
        std::cout<<'\n';
    }
}
