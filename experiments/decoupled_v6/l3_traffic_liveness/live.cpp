#include <algorithm>
#include <array>
#include <cassert>
#include <chrono>
#include <deque>
#include <random>
#include <vector>
using namespace std;
namespace live {
constexpr int Z=3,T=360,MAX=200,TRIPS=121,D1=9,D2=8;
struct Req {int p,d,w,d1,d2,rest,fault;};
struct Robot {int id,p,d,q,w,stage,ready,stamp,trip;}; // stage=1 first zone, 2 exit zone; queues separate
struct Load {int w=0,d=-1;};
using Stock=array<Load,Z>;
using Cap=array<int,Z>;
using Holds=vector<Robot>;
using Group=array<int,Z>;
int cur(const Robot& r){return r.stage==1?r.p:r.q;}
bool fits(const Stock& a,const Cap& c,int z,int w,int d){return a[z].w+w<=c[z]&&(!a[z].w||a[z].d==d);}
void add(Stock& a,int z,int w,int d){assert(!a[z].w||a[z].d==d);a[z].w+=w;a[z].d=d;}
void sub(Stock& a,int z,int w){a[z].w-=w;assert(a[z].w>=0);if(!a[z].w)a[z].d=-1;}
Robot next_robot(int id,int trip,int t,const vector<array<Req,TRIPS>>& streams){
  auto r=streams[id][trip];return {id,r.p,r.d,(r.p+1+r.d)%Z,r.w,1,t,t,trip};
}
// Banker's monotone finish scan. Stage-2 robots can leave without requesting another zone.
int unsafe(Stock s,const Cap& c,const Holds& a){
  bool finished[MAX]={};int remain=int(a.size());
  for(int i=0;i<(int)a.size();i++)if(a[i].stage==2){sub(s,a[i].q,a[i].w);finished[i]=true;--remain;}
  bool progress=true;
  while(progress&&remain){progress=false;
    for(int i=0;i<(int)a.size();i++)if(!finished[i]){
      auto r=a[i];if(fits(s,c,r.q,r.w,r.d)){sub(s,r.p,r.w);finished[i]=true;remain--;progress=true;}
    }
  }
  return remain;
}
bool tarjan_bad(const Stock& s,const Cap& c,const Holds& a){
  int index[MAX]={},low[MAX]={},stack[MAX],sz=0,stamp=0;bool on[MAX]={},bad=false;
  array<vector<int>,Z> owners;
  for(int i=0;i<(int)a.size();i++)owners[cur(a[i])].push_back(i);
  auto visit=[&](auto&& visit,int i)->void{
    index[i]=low[i]=++stamp;on[i]=true;stack[sz++]=i;const auto r=a[i];
    if(r.stage==1&&!fits(s,c,r.q,r.w,r.d))for(int j:owners[r.q]){
      if(!index[j]){visit(visit,j);low[i]=min(low[i],low[j]);}
      else if(on[j])low[i]=min(low[i],index[j]);
    }
    if(low[i]==index[i]){int count=0,j;do{j=stack[--sz];on[j]=false;count++;}while(i!=j);bad|=count>1;}
  };
  for(int i=0;i<(int)a.size();i++)if(!index[i])visit(visit,i);
  return bad;
}
struct Pick {Group u={-1,-1,-1};int checks=0,rollback=0,drain=0,options=0, feasible=0;};
// Exact over all available no/plus/minus heads, not all subsets of queued vehicles.
Pick exact(Stock ledger,const Cap& c,const array<Robot,6>& heads,const array<bool,6>& present,int t,int threshold){
  Pick out;int older=-1;
  if(threshold>=0)for(int i=0;i<6;i++)if(present[i]&&t-heads[i].stamp>=threshold&&
      (older<0||pair{heads[i].stamp,heads[i].id}<pair{heads[older].stamp,heads[older].id}))older=i;
  if(older>=0){auto r=heads[older];if(!fits(ledger,c,r.p,r.w,r.d)||!fits(ledger,c,r.q,r.w,r.d)){out.drain=1;return out;}}
  int best=-1;Group set={-1,-1,-1};
  auto enumerate=[&](auto&& visit,int z,Stock s,int score)->void{
    if(z==Z){out.feasible++;if(score>best){best=score;out.u=set;}return;}
    if(older<0||older/2!=z){set[z]=-1;visit(visit,z+1,s,score);}
    for(int k=2*z;k<2*z+2;k++)if(present[k]&&(older<0||older/2!=z||older==k)){
      out.options++;auto r=heads[k];if(fits(s,c,r.p,r.w,r.d)&&fits(s,c,r.q,r.w,r.d)){
        Stock a=s;add(a,r.p,r.w,r.d);add(a,r.q,r.w,r.d);
        set[z]=k;visit(visit,z+1,a,score+10000+min(999,t-r.stamp));
      }
    }
  };
  enumerate(enumerate,0,ledger,0);return out;
}
Pick other(Stock s,const Cap& c,Holds a,const array<Robot,6>& h,const array<bool,6>& p,int t,int arm){
  Pick out;array<int,6> ord={0,1,2,3,4,5};
  if(arm!=0)sort(ord.begin(),ord.end(),[&](int i,int j){
    if(p[i]!=p[j])return p[i]>p[j];if(!p[i])return i<j;
    auto priority=[&](int k){auto r=h[k];int age=t-r.stamp;
      if(arm==2){const bool soft=fits(s,c,r.q,r.w,r.d);return (age>=16?10000:0)+age+10*soft;}
      if(arm==3)return 20*(r.d==0)+age/32;
      return age;};
    int x=priority(i),y=priority(j);return x!=y?x>y:i<j;
  });
  for(int i:ord)if(p[i]){
    auto r=h[i];int z=r.p;if(out.u[z]>=0)continue;
    if(arm==0&&((t/7+z)%2!=r.d||s[z].w+r.w>c[z]-1))continue;
    if(!fits(s,c,z,r.w,r.d))continue;
    if(arm==2&&t-r.stamp<16&&s[r.q].w+r.w>c[r.q]+1)continue;
    add(s,z,r.w,r.d);a.push_back(r);out.checks++;
    bool reject=arm==1?unsafe(s,c,a)>0:arm==0||arm==2?tarjan_bad(s,c,a):false;
    if(reject){sub(s,z,r.w);a.pop_back();out.rollback++;}else out.u[z]=i;
  }
  return out;
}
}
extern "C" __declspec(dllexport) void live_run(int N,int seed,int arm,int threshold,double* m,double* us,int* events_out){
  using namespace live;using Clock=chrono::steady_clock;
  std::mt19937 rng(seed+N*411); Cap c;for(auto& x:c)x=4+rng()%3;
  vector<array<Req,TRIPS>> data(N);
  for(int i=0;i<N;i++){
    const int w=i%3?1:2;for(auto& r:data[i]){
      int p=rng()%Z,d=rng()%100<24;
      int f=rng()%100<16?1+rng()%3:0, d1=1+2*w+rng()%2,d2=1+w+rng()%3;
      if(rng()%2)d1+=f;else d2+=f;
      assert(d1<=D1&&d2<=D2);
      r={p,d,w,d1,d2,3+int(rng()%27),f};
    }
  }
  fill(m,m+34,0.);m[19]=N;m[20]=c[0];m[21]=c[1];m[22]=c[2];m[23]=-1;
  int free_tick[MAX],tr[MAX]={},rank_at_release[MAX]={}; for(int i=0;i<N;i++)free_tick[i]=rng()%65;
  // Private off-road space for every footprint plus one protected spare for each of the three exits.
  int refuge_cap=2*Z;for(int i=0;i<N;i++)refuge_cap+=i%3?1:2;
  const int refuge_slack=2*Z;
  array<deque<Robot>,6> queues;Holds active;active.reserve(N);Stock phys,ledger;
  int pending=0,max_pending=0,max_d=0;const bool escrow=arm==4;
  m[33]=refuge_cap;
  for(int t=0;t<T;t++){
    for(int i=0;i<N;i++)if(free_tick[i]==t){
      assert(tr[i]<TRIPS);auto r=next_robot(i,tr[i],t,data);queues[2*r.p+r.d].push_back(r);
      rank_at_release[i]=pending;pending++;m[14]++;m[15]+=r.d;
    }
    // Due second legs leave before any first-to-second transfers. Full accounting is atomic.
    for(size_t i=0;i<active.size();){auto r=active[i];if(r.stage==2&&r.ready<=t){
      sub(phys,r.q,r.w);if(escrow)sub(ledger,r.q,r.w);
      m[0]++;m[1+r.d]++; free_tick[r.id]=t+data[r.id][r.trip].rest;tr[r.id]++;
      active.erase(active.begin()+i);
    }else i++;}
    for(auto& r:active)if(r.stage==1&&r.ready<=t&&fits(phys,c,r.q,r.w,r.d)){
      sub(phys,r.p,r.w);add(phys,r.q,r.w,r.d);if(escrow)sub(ledger,r.p,r.w);
      r.stage=2;r.ready=t+data[r.id][r.trip].d2;
    }
    array<Robot,6> heads{};array<bool,6> present{};
    for(int k=0;k<6;k++)if(!queues[k].empty()){heads[k]=queues[k].front();present[k]=true;}
    auto time=Clock::now();
    Pick a=escrow?exact(ledger,c,heads,present,t,threshold):other(phys,c,active,heads,present,t,arm);
    if(escrow){ // atomic precommit graph audit; never expected to roll back a valid escrow batch
      Stock tentative=phys; Holds copy=active;
      for(int k:a.u)if(k>=0){auto r=heads[k];add(tentative,r.p,r.w,r.d);copy.push_back(r);}
      a.checks++;
      if(tarjan_bad(tentative,c,copy)){a.u={-1,-1,-1};a.rollback++;}
    }
    us[t]=chrono::duration<double,milli>(Clock::now()-time).count();
    m[8]+=a.rollback;m[9]+=a.drain;m[16]+=a.options;m[17]+=a.feasible;m[30]+=a.checks;
    for(int k:a.u)if(k>=0){
      auto r=heads[k];assert(fits(phys,c,r.p,r.w,r.d));add(phys,r.p,r.w,r.d);
      if(escrow){assert(fits(ledger,c,r.p,r.w,r.d)&&fits(ledger,c,r.q,r.w,r.d));add(ledger,r.p,r.w,r.d);add(ledger,r.q,r.w,r.d);}
      queues[k].pop_front();pending--;m[3]++; m[4]+=t-r.stamp;m[5]+=r.d*(t-r.stamp);
      m[6]=max(m[6],double(t-r.stamp));if(r.d){m[7]=max(m[7],double(t-r.stamp));m[18]++;}
      // Positive event codes are completed admission waits plus one (per direction).
      int k0=3*(int(m[3])-1);events_out[k0]=t-r.stamp+1;events_out[k0+1]=r.d;events_out[k0+2]=rank_at_release[r.id];
      if(escrow&&threshold>=0)assert(t-r.stamp<=threshold+(D1+D2+1)*rank_at_release[r.id]+D1+D2);
      r.ready=t+data[r.id][r.trip].d1;active.push_back(r);
    }
    Stock audit,al;
    for(auto r:active){
      assert(fits(audit,c,cur(r),r.w,r.d));add(audit,cur(r),r.w,r.d);
      if(escrow){assert(fits(al,c,cur(r),r.w,r.d));add(al,cur(r),r.w,r.d);if(r.stage==1){assert(fits(al,c,r.q,r.w,r.d));add(al,r.q,r.w,r.d);}}
    }
    for(int z=0;z<Z;z++){
      assert(audit[z].w==phys[z].w&&audit[z].d==phys[z].d);
      if(escrow)assert(al[z].w==ledger[z].w&&al[z].d==ledger[z].d);
      m[25]+=phys[z].w;m[26]+=escrow?ledger[z].w:phys[z].w;
    }
    // Returns use each robot's own cleared bay. Remaining offline footprint includes the spare allowance.
    const int in_zones=phys[0].w+phys[1].w+phys[2].w;
    const int in_refuge=refuge_cap-refuge_slack-in_zones;
    assert(in_refuge>=0&&in_refuge+refuge_slack<=refuge_cap);
    int locked=unsafe(phys,c,active);
    m[10]+=locked>0;m[24]=max(m[24],double(locked));if(locked&&m[23]<0)m[23]=t;
    assert(arm==3||!locked);
    assert(int(m[3]-m[0])==int(active.size())&&int(m[14]-m[3])==pending);
    max_pending=max(max_pending,pending);
    if(pending>0&&!queues[1].empty())max_d=max(max_d,t-queues[1].front().stamp);
    for(int k=3;k<6;k+=2)if(!queues[k].empty())max_d=max(max_d,t-queues[k].front().stamp);
  }
  int j=int(m[3]);
  for(int k=0;k<6;k++) for(auto r:queues[k]){
    m[11]++;m[12]+=r.d;m[13]=max(m[13],double(T-r.stamp));if(r.d)m[27]=max(m[27],double(T-r.stamp));
    // Negative event codes denote right-censored waits at the horizon (at least -code-1).
    events_out[3*j]=-(T-r.stamp+1);events_out[3*j+1]=r.d;events_out[3*j+2]=rank_at_release[r.id];j++;
    if(escrow&&threshold>=0)assert(T-r.stamp<=threshold+(D1+D2+1)*rank_at_release[r.id]+D1+D2);
  }
  m[28]=max_pending;m[29]=max_d;m[31]=active.size();m[32]=T;
}
extern "C" __declspec(dllexport) int live_check(){
  using namespace live;
  Stock s;Cap c={2,2,2};Holds a;int count=0;
  for(int p=0;p<3;p++){a.push_back({p,p,0,(p+1)%3,2,1,1,0,0});add(s,p,2,0);}
  assert(tarjan_bad(s,c,a)&&unsafe(s,c,a)==3);count++;
  sub(s,2,2);a.pop_back();assert(!tarjan_bad(s,c,a)&&!unsafe(s,c,a));count++;
  // Counterexample: graph cycle with a release witness, not actual deadlock.
  a[0].w=1;sub(s,0,1);a[1].w=1;sub(s,1,1);
  a.push_back({2,0,0,2,1,2,1,0,0});add(s,2,1,0);
  a.push_back({4,2,0,0,1,2,1,0,0});add(s,0,1,0);
  a.push_back({5,0,0,1,1,2,1,0,0});add(s,1,1,0);
  a.push_back({3,2,0,0,1,1,1,0,0});add(s,2,1,0);
  assert(tarjan_bad(s,c,a)&&!unsafe(s,c,a));count++;
  // Compare exact enumeration with independent full Cartesian evaluation and tie-safe objective.
  mt19937 rng(41);
  for(int k=0;k<5000;k++){
    Stock base;for(int z=0;z<Z;z++){int w=rng()%3;if(w)add(base,z,w,rng()%2);}
    array<Robot,6> h{};array<bool,6> p{};
    for(int i=0;i<6;i++){p[i]=rng()%2;int z=i/2,d=i%2;h[i]={i,z,d,(z+1+d)%3,1+int(rng()%2),1,0,int(rng()%30),0};}
    int t=30,age=(k%4)?k%20:-1,force=-1,best=-1;
    if(age>=0)for(int i=0;i<6;i++)if(p[i]&&t-h[i].stamp>=age&&(force<0||h[i].stamp<h[force].stamp)) force=i;
    for(int j=0;j<27;j++){
      int ix[]={j/9,(j/3)%3,j%3};int w[Z]={},mask[Z]={},score=0;bool ok=true;
      for(int z=0;z<Z;z++){w[z]=base[z].w;if(w[z])mask[z]=1<<base[z].d;}
      for(int z=0;z<Z;z++){
        int i=ix[z]?2*z+ix[z]-1:-1;
        if(force>=0&&force/2==z&&force!=i)ok=false;
        if(i<0)continue;if(!p[i])ok=false;
        for(int v:{h[i].p,h[i].q}){w[v]+=h[i].w;mask[v]|=1<<h[i].d;}
        score+=10000+t-h[i].stamp;
      }
      for(int z=0;z<Z;z++)ok=ok&&w[z]<=c[z]&&mask[z]!=3;
      if(ok)best=max(best,score);
    }
    auto a0=exact(base,c,h,p,t,age);int score=0;for(int i:a0.u)if(i>=0)score+=10000+t-h[i].stamp;
    assert(best==score||(best==-1&&score==0&&a0.drain));count++;
  }
  return count;
}
