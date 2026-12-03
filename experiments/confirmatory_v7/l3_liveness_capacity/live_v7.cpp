#include <algorithm>
#include <array>
#include <cassert>
#include <chrono>
#include <cstdint>
#include <deque>
#include <random>
#include <vector>
#include <cstdio>
#include <cstdlib>
#undef assert
#define assert(x) do { if(!(x)){fprintf(stderr,"live_v7 assertion line %d: %s\n",__LINE__,#x);fflush(stderr);abort();} } while(false)
using namespace std;
namespace {
constexpr int M=9,D=14,H=2*D,T=360,TR=61;
enum Arm{ ESCROW,GLOBAL,BANKER,LOCAL,TEMP };
enum Stat { DONE,MIN_DONE,ADM,OFFER,MIN_OFFER,CENS,MIN_CENS,MAX_MIN,MAX_ALL,
  LOCK,VIOL,FULL_AUDIT,EXTRA,LOCK_AFTER,PHYS,CHARGED,MASKED,MANDATORY,
  TARGETS,EARLY,TEMP_OVERLAP,INIT_MIN,INIT_CENS,INIT_MAX,OFFCAP,CAPSUM,
  WORST_SLACK,END_ACTIVE,END_MINOR_ADM,GLOBAL_FREEZE,VISIBLE_AUDIT,START_OK,COUNT };
struct R {int id=-1,p=0,q=0,d=0,w=0,release=0,trip=0,gl=0,loc=0,a=0,v=-1,ready=0;
  int mask()const{return (1<<p)|(1<<q);} };
struct Draw {int p,d,l1,l2,rest;};
using Caps=array<int,M>;
struct Load {int w=0,d=-1;};
using Stock=array<Load,M>;
using Heads=array<R,2*M>;
using Selection=array<int,M>;
struct Plan { Selection entry;int masked=0,forced=0,protected_count=0,early=0,overlap=0,freeze=0;
  Plan(){entry.fill(-1);} };
int L(int w){return 1+2*w;}int U(int w){return 5+2*w;}int B(int w){return 8+3*w;}
int weight(const R& r,int t){return 10000+min(999,t-r.release);}
bool older(const R& a,const R& b){return pair{a.release,a.id}<pair{b.release,b.id};}
bool fit(const Load& l,int c,int w,int d){return l.w+w<=c&&(!l.w||l.d==d);}
void add(Load& l,int w,int d){assert(!l.w||l.d==d);l.w+=w;l.d=d;}
void sub(Load& l,int w){l.w-=w;assert(l.w>=0);if(!l.w)l.d=-1;}
int cur(const R& r){return r.v<0?r.p:r.q;}
bool same(const Load& a,const Load& b){return a.w==b.w&&a.d==b.d;}
struct Static {
  Stock s;
  bool fits(const Caps& c,const R& r)const{return fit(s[r.p],c[r.p],r.w,r.d)&&fit(s[r.q],c[r.q],r.w,r.d);}
  void alter(const R& r,bool plus){for(int z:{r.p,r.q}){if(plus)add(s[z],r.w,r.d);else sub(s[z],r.w);}}
};
struct Window {int p,q,ps,pe,qs,qe,w,d;};
Window win(const R& r,int a){return {r.p,r.q,a,a+U(r.w),a+L(r.w),a+B(r.w),r.w,r.d};}
struct Calendar {
  array<array<Load,H>,M> s;
  void alter(const Window& x,bool plus){
    auto apply=[&](int z,int a,int b){assert(a>=0&&b<=H);for(int i=a;i<b;i++){if(plus)add(s[z][i],x.w,x.d);else sub(s[z][i],x.w);}};
    apply(x.p,x.ps,x.pe);apply(x.q,x.qs,x.qe);
  }
  bool fits(const Caps& c,const Window& x)const{
    auto check=[&](int z,int a,int b){assert(a>=0&&b<=H);for(int i=a;i<b;i++)if(!fit(s[z][i],c[z],x.w,x.d))return false;return true;};
    return check(x.p,x.ps,x.pe)&&check(x.q,x.qs,x.qe);
  }
  bool fits(const Caps& c,const R& r)const{return fits(c,win(r,0));}
  void alter(const R& r,bool plus){alter(win(r,0),plus);}
};
Window incumbent(const R& r,int t){
  auto x=win(r,r.a-t);
  if(r.v<0){x.ps=0;x.qs=max(1,x.qs);assert(x.pe>0&&x.qe>x.qs);}
  else {x.ps=x.pe=0;x.qs=0;x.qe=min(x.qe,r.v+6+r.w-t);assert(x.qe>0);}
  return x;
}
int unsafe(Stock s,const Caps& c,const vector<R>& a){
  bool finished[200]={};int remaining=int(a.size());
  for(int i=0;i<int(a.size());i++)if(a[i].v>=0){sub(s[a[i].q],a[i].w);finished[i]=true;--remaining;}
  for(bool progress=true;remaining&&progress;){progress=false;
    for(int i=0;i<int(a.size());i++)if(!finished[i]){auto& r=a[i];if(fit(s[r.q],c[r.q],r.w,r.d)){
      sub(s[r.p],r.w);finished[i]=true;--remaining;progress=true;
    }}
  }
  return remaining;
}
Plan banker(Stock s,const Caps& c,const vector<R>& a,const Heads& h,int Z){
  array<int,2*M> ord{};int n=0;for(int k=0;k<2*Z;k++)if(h[k].id>=0)ord[n++]=k;
  sort(ord.begin(),ord.begin()+n,[&](int i,int j){return older(h[i],h[j]);});
  vector<R> b=a;b.reserve(a.size()+Z);Plan out;
  for(int i=0;i<n;i++){int k=ord[i];auto r=h[k];if(out.entry[r.p]>=0||!fit(s[r.p],c[r.p],r.w,r.d))continue;
    add(s[r.p],r.w,r.d);b.push_back(r);
    if(unsafe(s,c,b)){b.pop_back();sub(s[r.p],r.w);}else out.entry[r.p]=k;
  }
  return out;
}
// In-place branch and bound; none, major, minor is the deterministic tie order.
template<class Ledger> void exact(Plan& out,Ledger& ledger,const Caps& c,const Heads& h,int Z,int t,int forbidden){
  bool allowed[2*M]={};int suffix[M+1]={};Selection now=out.entry;
  for(int z=Z-1;z>=0;z--){int value=0;
    if(now[z]<0)for(int k=2*z;k<2*z+2;k++)if(h[k].id>=0&&!(forbidden&(1<<k))&&ledger.fits(c,h[k])){
      allowed[k]=true;value=max(value,weight(h[k],t));}
    suffix[z]=suffix[z+1]+value;
  }
  int best=-1;
  auto visit=[&](auto&& f,int z,int score)->void{
    if(score+suffix[z]<=best)return;
    if(z==Z){best=score;out.entry=now;return;}
    if(now[z]>=0){f(f,z+1,score);return;}
    f(f,z+1,score);
    for(int k=2*z;k<2*z+2;k++)if(allowed[k]&&ledger.fits(c,h[k])){
      now[z]=k;ledger.alter(h[k],true);f(f,z+1,score+weight(h[k],t));ledger.alter(h[k],false);now[z]=-1;
    }
  };
  visit(visit,0,0);
}
struct Targets {array<int,M> ids;int end=-1;Targets(){ids.fill(-1);} };
void choose_targets(Targets& tk,const Heads& h,int Z,int t,int A){
  assert(all_of(tk.ids.begin(),tk.ids.end(),[](int k){return k<0;}));tk.end=t+D-1;
  array<int,2*M> ord{};int n=0;
  for(int k=0;k<2*Z;k++)if(h[k].id>=0&&t-h[k].release>=A)ord[n++]=k;
  sort(ord.begin(),ord.begin()+n,[&](int i,int j){return older(h[i],h[j]);});
  int occupied=0;
  for(int i=0;i<n;i++){int k=ord[i];if(!(occupied&h[k].mask())){tk.ids[k/2]=k;occupied|=h[k].mask();}}
}
Plan decide(int arm,int A,int t,int Z,const Caps& c,const Heads& h,const Stock& phys,
            const Static& stat,const vector<R>& active,Targets& tk){
  if(arm==BANKER)return banker(phys,c,active,h,Z);
  Plan out;
  if(A>=0&&(arm==LOCAL||arm==TEMP)&&t%D==0)choose_targets(tk,h,Z,t,A);
  if(arm!=TEMP){
    Static s=stat;int blocked=0,ban=0;
    if(arm==GLOBAL&&A>=0){int k0=-1;
      for(int k=0;k<2*Z;k++)if(h[k].id>=0&&t-h[k].release>=A&&(k0<0||older(h[k],h[k0])))k0=k;
      if(k0>=0){if(!s.fits(c,h[k0])){out.freeze=1;return out;}
        s.alter(h[k0],true);out.entry[k0/2]=k0;out.forced=1;}
    }
    for(int k:tk.ids)if(k>=0){auto& r=h[k];assert(r.id>=0);out.protected_count++;
      if(s.fits(c,r)){s.alter(r,true);out.entry[k/2]=k;out.forced++;out.early+=t<tk.end;}
      else {assert(t<tk.end);blocked|=r.mask();}
    }
    for(int k=0;k<2*Z;k++)if(h[k].id>=0&&(h[k].mask()&blocked)){ban|=1<<k;out.masked++;}
    exact(out,s,c,h,Z,t,ban);
  }else{
    Calendar cal{};int end=tk.end-t,ban=0,protected_wait=0;
    for(auto& r:active){auto x=incumbent(r,t);assert(cal.fits(c,x));cal.alter(x,true);}
    for(int k:tk.ids)if(k>=0){assert(h[k].id>=0&&end>=0);auto x=win(h[k],end);assert(cal.fits(c,x));cal.alter(x,true);out.protected_count++;}
    for(int k:tk.ids)if(k>=0){auto& r=h[k];auto x=win(r,end);cal.alter(x,false);
      if(cal.fits(c,r)){cal.alter(r,true);out.entry[k/2]=k;out.forced++;out.early+=end>0;}
      else {assert(end>0);cal.alter(x,true);protected_wait|=r.mask();ban|=1<<k;}
    }
    exact(out,cal,c,h,Z,t,ban);
    for(int k:out.entry)if(k>=0&&(h[k].mask()&protected_wait))out.overlap++;
  }
  for(int& k:tk.ids)if(k>=0&&out.entry[k/2]==k)k=-1;
  return out;
}
}
extern "C" __declspec(dllexport) void live_v7(int N,int Z,int seed,int ood,int arm,int A,int64_t* m,double* times,uint64_t* hash){
  assert(N<=200&&Z<=M&&Z>=3);fill(m,m+COUNT,0);m[WORST_SLACK]=-1;
  mt19937 rng(seed+N*411+Z*10007);Caps c{};uint64_t dig=14695981039346656037ULL;
  auto digest=[&](int x){dig^=uint8_t(x);dig*=1099511628211ULL;};
  for(int i=0;i<Z;i++){c[i]=4+rng()%3;digest(c[i]);m[CAPSUM]+=c[i];}
  int hot=rng()%Z;
  vector<array<Draw,TR>> streams(N);
  array<int,200> free{},tr{};
  for(int id=0;id<N;id++){
    int w=id%3?1:2;m[OFFCAP]+=w; free[id]=rng()%65;digest(free[id]);
    for(Draw& e:streams[id]){
      int p=rng()%Z;if(ood&&rng()%100<40)p=(hot+rng()%max(2,Z/3))%Z;
      int d=rng()%100<24;
      int l1=1+2*w+rng()%2,l2=1+w+rng()%3;
      int f=rng()%100<(ood?28U:16U)?1+rng()%3:0;
      if(rng()%2)l1+=f;else l2+=f;
      assert(l1>=L(w)&&l1<=U(w)&&l2<=6+w&&l1+l2<=B(w));
      e={p,d,l1,l2,3+int(rng()%27)};
      digest(e.p);digest(e.d);digest(e.l1);digest(e.l2);digest(e.rest);
    }
  }
  *hash=dig;m[OFFCAP]+=2*Z;assert(m[OFFCAP]==N+(N+2)/3+2*Z);m[START_OK]=1;
  Stock phys{};Static stat{};vector<R> active;active.reserve(N);array<deque<R>,2*M> queues;
  Targets tk;int pending=0;const bool bounded=A>=0&&(arm==GLOBAL||arm==LOCAL||arm==TEMP);
  const bool fixed=arm==ESCROW||arm==GLOBAL||arm==LOCAL;
  auto waitlog=[&](const R& r,int age,bool visible){
    if(visible){m[MAX_ALL]=max(m[MAX_ALL],int64_t(age));if(r.d)m[MAX_MIN]=max(m[MAX_MIN],int64_t(age));
      if(r.d&&!r.trip)m[INIT_MAX]=max(m[INIT_MAX],int64_t(age));}
    if(bounded){const int b=arm==GLOBAL?A+18*r.gl+17:A+D*r.loc+2*(D-1);
      m[VIOL]+=age>b;
      if(visible)m[VISIBLE_AUDIT]++;
      else {m[FULL_AUDIT]++;int slack=b-age;if(m[WORST_SLACK]<0||slack<m[WORST_SLACK])m[WORST_SLACK]=slack;}
    }
  };
  for(int t=0;;t++){
    if(t==T){
      m[END_ACTIVE]=active.size();
      for(auto& q:queues)for(auto& r:q){++m[CENS];m[MIN_CENS]+=r.d;m[INIT_CENS]+=r.d&&!r.trip;waitlog(r,t-r.release,true);}
      assert(m[OFFER]==m[ADM]+m[CENS]&&m[ADM]==m[DONE]+m[END_ACTIVE]);
      assert(m[MIN_OFFER]==m[END_MINOR_ADM]+m[MIN_CENS]);
      if(!bounded)break;
    }
    if(t>=T){if(!pending&&active.empty())break;m[EXTRA]++;assert(t<=T+A+18*N+2*D+2);}
    if(t<T)for(int id=0;id<N;id++)if(free[id]==t){
      assert(tr[id]<TR);const auto& e=streams[id][tr[id]];
      R r;r.id=id;r.p=e.p;r.q=(e.p+(e.d?Z-1:1))%Z;r.d=e.d;r.w=id%3?1:2;r.release=t;r.trip=tr[id];
      r.gl=pending;
      for(int k=0;k<2*Z;k++){int p=k/2,q=(p+(k%2?Z-1:1))%Z;if(((1<<p)|(1<<q))&r.mask())r.loc+=queues[k].size();}
      assert(r.loc<=r.gl&&r.gl<N&&r.p!=r.q&&r.w<=c[r.p]&&r.w<=c[r.q]);
      free[id]=-1;queues[r.p*2+r.d].push_back(r);pending++;
      m[OFFER]++;m[MIN_OFFER]+=r.d;m[INIT_MIN]+=r.d&&!r.trip;
    }
    // All due exits before all due transfers.
    active.erase(remove_if(active.begin(),active.end(),[&](const R& r){if(r.v<0||r.ready>t)return false;
      sub(phys[r.q],r.w);if(fixed)sub(stat.s[r.q],r.w);
      assert(free[r.id]==-1);free[r.id]=t+streams[r.id][r.trip].rest;++tr[r.id];
      if(t<T){m[DONE]++;m[MIN_DONE]+=r.d;}return true;
    }),active.end());
    // Escrowed transfers are one atomic boundary transaction: all due origins
    // release before destinations materialize. Banker attempts serial moves.
    if(arm!=BANKER)for(auto& r:active)if(r.v<0&&r.ready<=t){sub(phys[r.p],r.w);if(fixed)sub(stat.s[r.p],r.w);}
    for(auto& r:active)if(r.v<0&&r.ready<=t){
      bool ok=fit(phys[r.q],c[r.q],r.w,r.d);assert(arm==BANKER||ok);
      if(ok){if(arm==BANKER)sub(phys[r.p],r.w);add(phys[r.q],r.w,r.d);
        r.v=t;r.ready=t+streams[r.id][r.trip].l2;assert(arm==BANKER||r.ready<=r.a+B(r.w));}
    }
    Heads h{};for(int k=0;k<2*Z;k++)if(!queues[k].empty())h[k]=queues[k].front();
    using Clock=chrono::steady_clock;Clock::time_point tic;if(times&&t<T)tic=Clock::now();
    auto plan=decide(arm,A,t,Z,c,h,phys,stat,active,tk);
    if(times&&t<T)times[t]=chrono::duration<double,milli>(Clock::now()-tic).count();
    if(t<T){m[MASKED]+=plan.masked;m[MANDATORY]+=plan.forced;m[TARGETS]+=plan.protected_count;
      m[EARLY]+=plan.early;m[TEMP_OVERLAP]+=plan.overlap;m[GLOBAL_FREEZE]+=plan.freeze;}
    for(int k:plan.entry)if(k>=0){auto r=h[k];assert(!queues[k].empty()&&queues[k].front().id==r.id);
      assert(fit(phys[r.p],c[r.p],r.w,r.d));add(phys[r.p],r.w,r.d);
      if(fixed){assert(stat.fits(c,r));stat.alter(r,true);}
      queues[k].pop_front();pending--;
      if(t<T){m[ADM]++;m[END_MINOR_ADM]+=r.d;waitlog(r,t-r.release,true);}
      if(bounded)waitlog(r,t-r.release,false);
      r.a=t;r.ready=t+streams[r.id][r.trip].l1;active.push_back(r);
    }
    Stock audit{},escrow{};Calendar booked{};
    bool owned[200]={};int in_use=0;
    for(const auto& r:active){assert(!owned[r.id]&&free[r.id]==-1);owned[r.id]=true;in_use+=r.w;int z=cur(r);
      assert(fit(audit[z],c[z],r.w,r.d));add(audit[z],r.w,r.d);
      if(fixed){assert(fit(escrow[z],c[z],r.w,r.d));add(escrow[z],r.w,r.d);if(r.v<0){
        assert(fit(escrow[r.q],c[r.q],r.w,r.d));add(escrow[r.q],r.w,r.d);}}
      if(arm==TEMP){auto x=r.a==t?win(r,0):incumbent(r,t);assert(booked.fits(c,x));booked.alter(x,true);}
    }
    if(arm==TEMP)for(int k:tk.ids)if(k>=0){auto x=win(h[k],tk.end-t);assert(booked.fits(c,x));booked.alter(x,true);}
    int queued=0;
    for(const auto& q:queues)for(const auto& r:q){assert(!owned[r.id]&&free[r.id]==-1);owned[r.id]=true;queued++;}
    assert(queued==pending);
    for(int id=0;id<N;id++)assert(owned[id]==(free[id]<0));
    assert(m[OFFCAP]-in_use>=2*Z);
    for(int z=0;z<Z;z++){assert(same(audit[z],phys[z]));if(fixed)assert(same(escrow[z],stat.s[z]));
      if(arm==TEMP)assert(!phys[z].w||(booked.s[z][0].w>=phys[z].w&&booked.s[z][0].d==phys[z].d));
      if(t<T){m[PHYS]+=phys[z].w;m[CHARGED]+=fixed?stat.s[z].w:arm==TEMP?booked.s[z][0].w:phys[z].w;}}
    int locked=unsafe(phys,c,active);m[t<T?LOCK:LOCK_AFTER]+=locked>0;
    assert(!locked);
  }
  if(bounded){assert(m[FULL_AUDIT]==m[OFFER]&&m[VISIBLE_AUDIT]==m[OFFER]&&!m[VIOL]);}
}
// Independent Cartesian materialization: verifies exact optimum and stable tie order.
extern "C" __declspec(dllexport) int live_v7_checks(){
  mt19937 rng(1907);int checks=0;
  for(int j=0;j<720;j++){
    int Z=j%3==0?3:j%3==1?6:9,t=30;Caps c{};Heads h{};Static s{};Calendar cal{};
    bool temporal=j%2;
    for(int z=0;z<Z;z++){
      c[z]=4+rng()%3;
      if(rng()%2){int d=rng()%2,w=1+rng()%3;add(s.s[z],w,d);for(unsigned v=0,top=1+rng()%7;v<top;v++)add(cal.s[z][v],w,d);}
      for(int d=0;d<2;d++)if(rng()%4){int k=2*z+d;R r;r.id=k;r.p=z;r.q=(z+(d?Z-1:1))%Z;r.d=d;r.w=1+rng()%2;r.release=rng()%30;h[k]=r;}
    }
    int ban=rng()&rng()&((1<<(2*Z))-1);Plan result;auto copy=s;auto calcopy=cal;
    if(temporal)exact(result,calcopy,c,h,Z,t,ban);else exact(result,copy,c,h,Z,t,ban);
    int lim=1;for(int z=0;z<Z;z++)lim*=3;
    Selection opt;opt.fill(-1);int best=-1;
    for(int u=0;u<lim;u++){
      int v=u,val=0;Selection sel;sel.fill(-1);bool ok=true;
      for(int z=Z-1;z>=0;z--){int a=v%3;v/=3;if(!a)continue;int k=2*z+a-1;
        if(h[k].id<0||(ban&(1<<k))){ok=false;break;}sel[z]=k;val+=weight(h[k],t);}
      if(!ok||val<=best)continue;
      for(int z=0;z<Z&&ok;z++)for(int a=0;a<(temporal?D:1)&&ok;a++){
        auto base=temporal?cal.s[z][a]:s.s[z];int w=base.w,mask=w?1<<base.d:0;
        for(int k:sel)if(k>=0){auto r=h[k];bool there=(z==r.p&&(!temporal||a<U(r.w)))||
          (z==r.q&&(!temporal||(a>=L(r.w)&&a<B(r.w))));if(there){w+=r.w;mask|=1<<r.d;}}
        ok=w<=c[z]&&mask!=3;
      }
      if(ok){opt=sel;best=val;}
    }
    assert(result.entry==opt);checks++;
  }
  // A blocked 0->1 in a coupled six-ring: local admits disjoint 3->4, temporal also 1->0.
  Caps c{};c.fill(4);Heads h{};R r;r.id=0;r.p=0;r.q=1;r.w=1;r.release=-20;h[0]=r;
  R b=r;b.id=3;b.p=1;b.q=0;b.d=1;b.release=14;h[3]=b;
  R x=r;x.id=6;x.p=3;x.q=4;x.release=14;h[6]=x;
  R i=b;i.id=7;i.a=4;i.v=10;i.ready=15;vector<R> holders={i};Stock physical{};add(physical[0],1,1);Static stat{physical};
  Targets g,l,m;auto glob=decide(GLOBAL,12,14,6,c,h,physical,stat,holders,g);
  auto local=decide(LOCAL,12,14,6,c,h,physical,stat,holders,l);
  auto temp=decide(TEMP,12,14,6,c,h,physical,stat,holders,m);
  assert(glob.freeze&&glob.entry[3]<0&&local.entry[3]==6&&local.entry[1]<0&&temp.entry[1]==3&&temp.entry[3]==6&&temp.overlap==1);
  return checks+2;
}
