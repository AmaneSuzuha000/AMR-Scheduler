#include <algorithm>
#include <array>
#include <cassert>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <random>
#include <set>
#include <string>
#include <vector>
using namespace std;
#undef assert
#define assert(x) do { if(!(x)){fprintf(stderr,"live_v9 line %d: %s\n",__LINE__,#x);abort();} } while(false)
#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C"
#endif
namespace {
constexpr int M=15, P=2*M, T=360, TR=61, BN=100000, QN=2048;
enum Arm { ESC, GLOBAL, BANK, LEBA, EXACT, GREEDY, TE, AGING, RAS, STATIC_0, STATIC_3, ADAPTIVE };
enum class MotionReceipt { Clear, Hold, Overrun };
enum Stat { DONE, MDONE, ADM, MADM, OFFER, MOFFER, CENS, MCENS, MAXM, IMOFF, IMCENS,
  SUM_EXIT, MAX_EXIT, ACTIVE, LOCK, VIOL, FULL, SLACK, EXTRA, LOCKAFTER,
  NODES, CAPS, GAP, GRANTGAP, GAP_TICKS, CAPGAP, CAPGRANTGAP, TARGET, EARLY, OVERLAP,
  BOOK, BOOKLEAD, HOLDPLAN, FREEZE, MASK, ORACLE, TIMEOUT, BUFFER, RESIDLE, EVAC,
  AUD_REPLAY, BAY, START, NO_WITNESS, DIRECT_FULL, DIRECT_VIOL, DIRECT_SLACK,
  HANDOFFS, CLEAR_RECEIPTS, HOLD_RECEIPTS, OVERRUN_RECEIPTS, BURST_HANDOFFS,
  RECOVERY_TICKS, MOVE_VETO, START_VETO, MISSED_DEADLINES, PAD_TOTAL, PAD_ZERO,
  PAD_ONE, PAD_TWO, PAD_THREE, BURST_SLOTS, COUNT };
using Caps=array<int,P>;
using Gates=array<int,3>;
struct Network {
  int Z,H,D; Caps c{};
  int zone(int lane,int j)const {return (lane/2+j*(lane%2?Z-1:1))%Z;}
  int edge(int lane,int j)const {return Z+zone(lane,j-(lane%2==0));} // crossing into visit j
  unsigned support(int lane,int first=0)const {unsigned s=0;for(int j=first;j<H;j++){
    s|=1u<<zone(lane,j);if(j>first)s|=1u<<edge(lane,j);}return s;}
};
struct R {
  int id=-1,k=0,w=0,r=0,trip=0,J=0,Jg=0,a=0,pos=0,v=0,ready=0,book=-1;
  Gates gates{};
  int padding=3, handoff_ready=-1;
  bool held=false, overran=false;
};
bool margin_arm(int arm) {return arm==STATIC_0||arm==STATIC_3||arm==ADAPTIVE;}

struct MarginController {
  int slots, streak=0;
  bool adaptive;
  explicit MarginController(int arm): slots(arm==STATIC_3?3:0), adaptive(arm==ADAPTIVE) {}
  void observe(MotionReceipt receipt) {
    if(!adaptive) return;
    if(receipt!=MotionReceipt::Clear) {
      slots=3;
      streak=0;
    } else if(++streak==8) {
      slots=max(0,slots-1);
      streak=0;
    }
  }
};

array<int,T> burst_schedule(int seed,int N,int Z) {
  mt19937 generator(seed+411*N+10007*Z+1000003);
  array<int,T> delay{};
  for(int block=0;block<9;block++) {
    int first=40*block+8+generator()%19;
    int severity=1+generator()%3;
    fill_n(delay.begin()+first,6,severity);
  }
  return delay;
}
struct Draw {int p,d,rest; Gates dw;};
struct Load {int w=0,d=-1;};
using Stock=array<Load,P>;
using Heads=array<R,P>;
using Entries=array<int,M>;
struct Plan {Entries entry;int nodes=0,gap=0,grantgap=0,targets=0,early=0,overlap=0,freeze=0,mask=0,reserve_denied=0,books=0,lead=0,holds=0;bool capped=false; Plan(){entry.fill(-1);}};
int dir(const R& r){return r.k%2;}
bool older(const R& a,const R& b){return pair{a.r,a.id}<pair{b.r,b.id};}
int minn(int w,int j){return 1+w+(j==0?w:0);}
int maxx(int w,int j){return (j==0?2+2*w:3+w);}
int score(const R& r,int Z,int t){return 999*Z+1+min(999,t-r.r);}
bool fit(const Load& l,int c,int w,int d){return l.w+w<=c&&(!l.w||l.d==d);}
void add(Load& l,int w,int d){assert(!l.w||l.d==d);l.w+=w;l.d=d;}
void sub(Load& l,int w){l.w-=w;assert(l.w>=0);if(!l.w)l.d=-1;}
void change(Load& l,const R& r,bool plus){if(plus)add(l,r.w,dir(r));else sub(l,r.w);}
vector<int> order(const Heads& h,const Network& n,int t=0,int A=-1){
  vector<int> o;o.reserve(2*n.Z);for(int k=0;k<2*n.Z;k++)if(h[k].id>=0&&(A<0||t-h[k].r>=A))o.push_back(k);
  sort(o.begin(),o.end(),[&](int a,int b){return older(h[a],h[b]);});return o;
}
struct Static {
  const Network& n;Stock s{};
  bool fits(const R& r) const {for(int j=0;j<n.H;j++){int z=n.zone(r.k,j);if(!fit(s[z],n.c[z],r.w,dir(r)))return false;}return true;}
  void alter(const R& r,bool plus){for(int j=0;j<n.H;j++)change(s[n.zone(r.k,j)],r,plus);}
};
struct Range {int resource,begin,end;};
struct Window {array<Range,5> x{}; int len=0,end=0;void put(int u,int a,int b){if(b>a)x[len++]={u,a,b};}};
// Shared-fault interval endpoints: latest entry with <=f total fault ticks.
Window window(const Network& n,const R& r,int start,const Gates& g={},int first=0,int entered=0,bool shrink=false){
  int lo=start,hi[4]={start,start,start,start};Window x;
  for(int j=0;j<n.H;j++){
    int a=lo;lo+=minn(r.w,j);int nxt[4];
    for(int f=0;f<=r.padding;f++){
      nxt[f]=hi[f]+maxx(r.w,j);if(f)nxt[f]=max(nxt[f],hi[0]+maxx(r.w,j)+f);
      if(j+1<n.H)nxt[f]=max(nxt[f],start+g[j+1]);
    }
    if(j+1<n.H)lo=max(lo,start+g[j+1]);
    if(j>=first){
      int upper=nxt[r.padding];
      if(j>first&&shrink){int tail=0;for(int i=first;i<j;i++)tail+=minn(r.w,i);a=max({a,entered+tail,1+tail-minn(r.w,first)});}
      x.put(n.zone(r.k,j),max(0,j==first&&shrink?0:a),upper);
      if(j+1<n.H){int low=lo;if(shrink){int tail=0;for(int i=first;i<=j;i++)tail+=minn(r.w,i);
          low=max({low,entered+tail,1+tail-minn(r.w,first)});}
        x.put(n.edge(r.k,j+1),max(0,low),upper+1);}
      x.end=upper;
    }
    copy(nxt,nxt+r.padding+1,hi);
  }
  return x;
}
struct Calendar {
  const Network& n;int L;vector<Load> cells;
  Calendar(const Network& n_,int l):n(n_),L(l),cells(2*n.Z*l){}
  bool range(const R& r,const Range& q)const {assert(q.begin>=0&&q.end<=L);auto cell=cells.data()+q.resource*L;
    for(int j=q.begin;j<q.end;j++)if(!fit(cell[j],n.c[q.resource],r.w,dir(r)))return false;return true;}
  bool fits(const R& r,const Window& w)const{for(int i=0;i<w.len;i++)if(!range(r,w.x[i]))return false;return true;}
  void alter(const R& r,const Window& w,bool plus){for(int i=0;i<w.len;i++){auto q=w.x[i];assert(q.begin>=0&&q.end<=L);
    auto cell=cells.data()+q.resource*L;for(int t=q.begin;t<q.end;t++)change(cell[t],r,plus);}}
  bool fits(const R& r)const{return fits(r,window(n,r,0));}
  void alter(const R& r,bool plus){alter(r,window(n,r,0),plus);}
};
// Cache certificate windows for all optional candidates so search only adds/tests footprints.
struct COpt {
  Calendar& cal;array<Window,P> windows{};
  COpt(Calendar& c,const Heads& h):cal(c){for(int k=0;k<2*c.n.Z;k++)if(h[k].id>=0)windows[k]=window(c.n,h[k],0);}
  bool fits(const R& r)const{return cal.fits(r,windows[r.k]);}
  void alter(const R& r,bool plus){cal.alter(r,windows[r.k],plus);}
};
template<class Ledger> void greedy(Plan& p,Ledger& l,const Network& n,const Heads& h,int t,unsigned ban,bool undo=false){
  array<int,P> used{};int u=0;
  while(true){int best=-1,highest=0;for(int k=0;k<2*n.Z;k++)if(h[k].id>=0&&p.entry[k/2]<0&&!(ban&(1u<<k))){
    int w=score(h[k],n.Z,t);if(w>highest&&l.fits(h[k])){best=k;highest=w;}}
    if(best<0)break;p.entry[best/2]=best;l.alter(h[best],true);used[u++]=best;
  }
  if(undo)while(u)l.alter(h[used[--u]],false);
}
template<class Ledger> void exact(Plan& p,Ledger& l,const Network& n,const Heads& h,int t,unsigned ban,int limit=BN){
  Entries cur=p.entry;array<array<int,2>,M> candidates{};int suffix[M+1]={};
  for(int z=n.Z-1;z>=0;z--){auto& k=candidates[z];k.fill(-1);int m=0;
    if(cur[z]<0)for(int j=2*z;j<2*z+2;j++)if(h[j].id>=0&&!(ban&(1u<<j))&&l.fits(h[j]))k[m++]=j;
    if(m==2&&score(h[k[0]],n.Z,t)<score(h[k[1]],n.Z,t))swap(k[0],k[1]);
    suffix[z]=suffix[z+1]+(m?score(h[k[0]],n.Z,t):0);
  }
  int best=0; // mandates alone are a feasible incumbent even at a cap
  auto rec=[&](auto&& self,int z,int val)->void{
    if(val+suffix[z]<=best||p.capped)return;
    if(p.nodes>=limit){p.capped=true;return;}++p.nodes;
    if(z==n.Z){best=val;p.entry=cur;return;}
    if(cur[z]>=0){self(self,z+1,val);return;}
    for(int k:candidates[z])if(k>=0&&l.fits(h[k])){
      cur[z]=k;l.alter(h[k],true);self(self,z+1,val+score(h[k],n.Z,t));l.alter(h[k],false);cur[z]=-1;}
    self(self,z+1,val);
  };rec(rec,0,0);
}
struct Control {Entries targets;int end=-1,aged=-1,local=-1;Control(){targets.fill(-1);}};
void frame(Control& tk,const Network& n,const Heads& h,int t,int A){
  assert(all_of(tk.targets.begin(),tk.targets.end(),[](int k){return k<0;}));tk.end=t+n.D-1;
  unsigned mask=0;for(int k:order(h,n,t,A))if(!(n.support(k)&mask)){tk.targets[k/2]=k;mask|=n.support(k);}
}
Window ghost_window(const Network& n,R r,int start) {
  r.padding=3;
  return window(n,r,start);
}
Plan escrow(int arm,const Network& n,const Heads& h,int t,int A,Control& tk, const Static& source,const vector<R>& active,Plan* before){
  Plan p;unsigned ban=0,block=0;
  const bool temporal=arm==EXACT||arm==GREEDY||margin_arm(arm);
  if(!margin_arm(arm)&&arm!=ESC&&arm!=GLOBAL&&t%n.D==0)frame(tk,n,h,t,A);
  if(!temporal){Static s=source;
    if(arm==GLOBAL){auto o=order(h,n,t,A);if(!o.empty()){int k=o[0];if(!s.fits(h[k])){p.freeze=1;return p;}
      s.alter(h[k],true);p.entry[k/2]=k;p.targets++;}}
    for(int k:tk.targets)if(k>=0){p.targets++;if(s.fits(h[k])){s.alter(h[k],true);p.entry[k/2]=k;p.early+=t<tk.end;}
      else{assert(t<tk.end);block|=n.support(k);}}
    for(int k=0;k<2*n.Z;k++)if(h[k].id>=0&&(n.support(k)&block)){ban|=1u<<k;++p.mask;}
    exact(p,s,n,h,t,ban);
  }else{
    Calendar cal(n,2*n.D);
    for(auto& r:active){auto x=window(n,r,r.a-t,{},r.pos,r.v-t,true);assert(cal.fits(r,x));cal.alter(r,x,true);}
    for(int k:tk.targets)if(k>=0){assert(h[k].id>=0&&tk.end>=t);auto x=ghost_window(n,h[k],tk.end-t);assert(cal.fits(h[k],x));cal.alter(h[k],x,true);++p.targets;}
    for(int k:tk.targets)if(k>=0){auto& r=h[k];auto x=ghost_window(n,r,tk.end-t);cal.alter(r,x,false);
      if(cal.fits(r)){cal.alter(r,true);p.entry[k/2]=k;p.early+=t<tk.end;}
      else{assert(t<tk.end);cal.alter(r,x,true);ban|=1u<<k;block|=n.support(k);}}
    COpt opt(cal,h);
    if(arm==GREEDY)greedy(p,opt,n,h,t,ban);
    else {
      // Save the common ledger and eligibility for a replay outside the timed decision.
      if(before)*before=p;
      exact(p,opt,n,h,t,ban);
    }
    for(int k:p.entry)if(k>=0&&(n.support(k)&block))++p.overlap;
  }
  for(int& k:tk.targets)if(k>=0&&p.entry[k/2]==k)k=-1;
  return p;
}
// Reconstruct the pre-search certificate independently of the branch-and-bound state.
void replay_greedy(Plan& p,Plan baseline,const Control& old,const Network& n,const Heads& h,int t,int A,const vector<R>& active){
  Control tk=old;if(t%n.D==0)frame(tk,n,h,t,A);Calendar cal(n,2*n.D);unsigned ban=0;
  for(auto& r:active)cal.alter(r,window(n,r,r.a-t,{},r.pos,r.v-t,true),true);
  for(int k:tk.targets)if(k>=0){bool grant=baseline.entry[k/2]==k;auto x=window(n,h[k],grant?0:tk.end-t);
    assert(cal.fits(h[k],x));cal.alter(h[k],x,true);if(!grant)ban|=1u<<k;}
  COpt opt(cal,h);greedy(baseline,opt,n,h,t,ban);
  for(int z=0;z<n.Z;z++){int e=p.entry[z],g=baseline.entry[z];p.grantgap+=(e>=0)-(g>=0);
    p.gap+=(e<0?0:score(h[e],n.Z,t))-(g<0?0:score(h[g],n.Z,t));}
  assert(p.capped||p.gap>=0);
}
// Robust FCFS start search; for fixed gates later intrinsic readiness delays only that execution.
Plan reserve(const Network& n,Heads& h,int t,const vector<R>& active){
  Plan p;int latest=0;
  for(auto& r:active)latest=max(latest,window(n,r,r.a-t,r.gates).end);
  for(auto& r:h)if(r.id>=0&&r.book>=0)latest=max(latest,window(n,r,r.book-t,r.gates).end);
  int horizon=latest+(2*n.Z+1)*n.D;
  Calendar cal(n,horizon);vector<array<bool,M>> origins(horizon);
  auto book=[&](const R& r,int a){auto w=window(n,r,a,r.gates);if(!cal.fits(r,w)){
    fprintf(stderr,"TE t=%d id=%d k=%d w=%d a=%d book=%d gates=%d,%d latest=%d H=%d\n",t,r.id,r.k,r.w,a,r.book,r.gates[1],r.gates[2],latest,n.H);
    for(int i=0;i<w.len;i++){auto q=w.x[i];fprintf(stderr,"resource %d [%d,%d) fit=%d\n",q.resource,q.begin,q.end,cal.range(r,q));}}
    assert(cal.fits(r,w));cal.alter(r,w,true);};
  for(auto& r:active)book(r,r.a-t);
  for(auto& r:h)if(r.id>=0&&r.book>=0){int a=r.book-t;assert(a>=0&&!origins[a][r.k/2]);origins[a][r.k/2]=true;book(r,a);}
  for(int k:order(h,n)){auto& r=h[k];if(r.book>=0)continue;int z=k/2;
    for(int a=0;a<=latest;a++)if(!origins[a][z]){
      int ceiling=latest+n.D,best=ceiling+1;Gates gates{},pick{};
      // Only gates later than the earliest arrival change an envelope. Monotone prefix pruning.
      auto rec=[&](auto&& self,int j,int low,int nominal,int upper)->void{
        int depart=max(upper,nominal+3)+maxx(r.w,j);
        if(j==n.H-1){int end=depart;if(end>=best||end>ceiling)return;
          if(cal.range(r,{n.zone(k,j),low,end})){best=end;pick=gates;}return;}
        int base=low+minn(r.w,j);
        for(int g=base;;g++){
          int end=max(depart,g);
          if(end>=best||end>ceiling||!cal.range(r,{n.zone(k,j),low,end}))break;
          if(!cal.range(r,{n.edge(k,j+1),g,end+1}))continue;
          gates[j+1]=(g==base?0:g-a);self(self,j+1,g,max(nominal+maxx(r.w,j),g),end);
        }
      };
      rec(rec,0,a,a,a+3);
      if(best<=ceiling){r.book=t+a;r.gates=pick;book(r,a);origins[a][z]=true;latest=max(latest,best);
        ++p.books;p.lead+=a;p.holds+=int(pick[1]>0)+int(pick[2]>0);break;}
    }
    assert(r.book>=t);
  }
  for(auto& r:h)if(r.id>=0&&r.book==t){assert(p.entry[r.k/2]<0);p.entry[r.k/2]=r.k;}
  return p;
}
using Step=vector<int>; // index in an active vector; final visit means exit
using Path=vector<Step>; // ordered IDs, independent of movement vector compaction
struct OracleStats {int calls=0,timeouts=0;};
// No-new-start marking graph. Timers relax only for search; every retained first step can wait for readiness.
struct Drain {
  const Network& n;const vector<R>& a;int budget=QN;bool cap=false;set<string> failed;
  Stock stock(const string& s)const{Stock st{};for(int i=0;i<int(a.size());i++)if(s[i]<n.H)add(st[n.zone(a[i].k,s[i])],a[i].w,dir(a[i]));return st;}
  bool strip(const string& pos,Stock s,Step& first,Path* path){
    Path reversed;
    string live=pos;int left=0;for(char j:live)left+=j<n.H;
    for(bool changed=true;left&&changed;){changed=false;
      // Terminal claims first, then whole residual trips against frozen other loads.
      for(int pass=0;pass<2;pass++)for(int i=0;i<int(a.size());i++)if(live[i]<n.H&&(pass||live[i]==n.H-1)){
        const auto& r=a[i];int j=live[i];bool ok=true;
        for(int k=j+1;k<n.H;k++){int z=n.zone(r.k,k);if(!fit(s[z],n.c[z],r.w,dir(r))){ok=false;break;}}
        if(ok){if(first.empty())first={i};sub(s[n.zone(r.k,j)],r.w);live[i]=char(n.H);--left;changed=true;
          if(path)for(int k=j;k<n.H;k++)reversed.push_back({r.id});}
      }
    }if(!left&&path)path->assign(reversed.rbegin(),reversed.rend());return left==0;
  }
  bool apply(const string& pos,Stock st,const Step& step,string& next){
    next=pos;Stock edges{};for(int i:step){auto& r=a[i];sub(st[n.zone(r.k,pos[i])],r.w);next[i]++;}
    for(int i:step)if(next[i]<n.H){auto& r=a[i];int z=n.zone(r.k,next[i]),e=n.edge(r.k,next[i]);
      if(!fit(st[z],n.c[z],r.w,dir(r))||!fit(edges[e],n.c[e],r.w,dir(r)))return false;
      add(st[z],r.w,dir(r));add(edges[e],r.w,dir(r));}return true;
  }
  bool find(const string& pos,Step& first,Path* path){
    Stock st=stock(pos);Step f;if(strip(pos,st,f,path)){first=f;return true;}
    if(failed.count(pos))return false;
    Step step,after;string next;vector<int> ids;
    for(int i=0;i<int(a.size());i++)if(pos[i]<n.H)ids.push_back(i);
    auto attempt=[&](){if(!budget){cap=true;return false;}--budget;
      if(!apply(pos,st,step,next)||!find(next,after,path))return false;first=step;
      if(path){Step ids;for(int i:step)ids.push_back(a[i].id);path->push_back(ids);}return true;};
    for(int i:ids){step={i};if(attempt())return true;if(cap)return false;}
    step.clear();
    auto combine=[&](auto&& self,int k)->bool{
      for(int j=k;j<int(ids.size());j++){step.push_back(ids[j]);
        if((step.size()>1&&attempt())||(!cap&&self(self,j+1)))return true;
        step.pop_back();if(cap)return false;}
      return false;};
    if(combine(combine,0))return true;
    if(!cap)failed.insert(pos);return false;
  }
  bool run(Step& first,Path* path){string p;for(auto& r:a)p.push_back(char(r.pos));return find(p,first,path);}
};
bool witness(const Network& n,const vector<R>& a,Step& step,OracleStats* m=nullptr,Path* path=nullptr){
  Drain d{n,a};if(m)++m->calls;bool ok=d.run(step,path);if(m)m->timeouts+=d.cap;return ok;
}
bool advance(const Network& n,Stock& st,Stock& edges,vector<R>& a,const Step& step,int limit){
  Stock b=st,e=edges;
  for(int i:step){auto& r=a[i];sub(b[n.zone(r.k,r.pos)],r.w);}
  for(int i:step){auto& r=a[i];int z=n.zone(r.k,r.pos+1),u=n.edge(r.k,r.pos+1);
    if(!fit(b[z],n.c[z]-limit,r.w,dir(r))||!fit(e[u],n.c[u],r.w,dir(r)))return false;
    add(b[z],r.w,dir(r));add(e[u],r.w,dir(r));}
  st=b;edges=e;for(int i:step)++a[i].pos;return true;
}
Plan banker(int arm,const Network& n,const Heads& h,int t,int A,Control& ctrl,Stock ps,const vector<R>& active,OracleStats& os,Path& path){
  Plan p;auto ord=order(h,n);vector<R> a=active;int limit=arm==RAS?2:0;
  if(arm!=BANK&&ctrl.aged<0&&!ord.empty()&&t-h[ord.front()].r>=A){
    ctrl.aged=ord.front();unsigned mask=n.support(ctrl.aged);int count=0;
    for(unsigned last=0;last!=mask;){last=mask;count=0;for(auto& r:active){auto s=n.support(r.k,r.pos);if(mask&s){mask|=s;++count;}}}
    ctrl.local=t+n.D*max(1,count);
  }
  auto admit=[&](int k){auto r=h[k];int z=k/2;
    if(!fit(ps[z],n.c[z]-limit,r.w,dir(r))){p.reserve_denied+=limit&&fit(ps[z],n.c[z],r.w,dir(r));return false;}
    a.push_back(r);Step step;Path next;if(!witness(n,a,step,&os,&next)){a.pop_back();return false;}path=move(next);
    add(ps[z],r.w,dir(r));p.entry[z]=k;return true;};
  unsigned freeze=0;
  if(ctrl.aged>=0){int k=ctrl.aged;assert(h[k].id>=0);++p.targets;
    if(admit(k)){ctrl.aged=-1;p.early+=t<ctrl.local;}
    else{freeze=n.support(k);if(t>=ctrl.local){freeze=(1u<<(2*n.Z))-1;++p.freeze;}
      else for(unsigned last=0;last!=freeze;){last=freeze;for(auto& r:a){auto s=n.support(r.k,r.pos);if(freeze&s)freeze|=s;}}}
  }
  for(int k:ord)if(p.entry[k/2]<0&&ctrl.aged!=k){if(n.support(k)&freeze)++p.mask;else admit(k);}
  return p;
}
Step translate(const Step& ids,const vector<R>& a){Step out;for(int id:ids){auto it=find_if(a.begin(),a.end(),[&](const R& r){return r.id==id;});if(it!=a.end())out.push_back(int(it-a.begin()));}return out;}
bool replay_path(const Network& n,Stock st,vector<R> a,const Path& path){
  for(auto it=path.rbegin();it!=path.rend();++it){auto step=translate(*it,a);Step transfers;vector<bool> done(a.size());
    for(int i:step){auto& r=a[i];if(r.pos==n.H-1){sub(st[n.zone(r.k,r.pos)],r.w);done[i]=true;}else transfers.push_back(i);}
    Stock edges{};if(!advance(n,st,edges,a,transfers,0))return false;
    for(int i=int(a.size())-1;i>=0;i--)if(done[i])a.erase(a.begin()+i);
  }return a.empty();
}
int ready_at(const R& r){return r.pos<2?max(r.ready,r.a+r.gates[r.pos+1]):r.ready;}
void timed_moves(const Network& n,Stock& s,Stock& edges,vector<R>& a,int t,const vector<array<Draw,TR>>& streams){
  Step due;for(int i=0;i<int(a.size());i++)if(a[i].pos<n.H-1&&ready_at(a[i])<=t)due.push_back(i);
  assert(advance(n,s,edges,a,due,0));
  for(int i:due){auto& r=a[i];r.v=t;r.ready=t+streams[r.id][r.trip].dw[r.pos];}
}
bool replay_timed(const Network& n,Stock s,vector<R> a,int t,const vector<array<Draw,TR>>& streams){
  int until=t;for(auto& r:a)until=max(until,window(n,r,r.a,r.gates).end);
  for(int k=t+1;k<=until&&!a.empty();k++){
    a.erase(remove_if(a.begin(),a.end(),[&](const R& r){if(r.pos!=n.H-1||r.ready>k)return false;sub(s[n.zone(r.k,r.pos)],r.w);return true;}),a.end());
    Stock e{};timed_moves(n,s,e,a,k,streams);
  }return a.empty();
}
struct HandoffState {
  MarginController margin;
  const array<int,T>& delay;
  bool recovering=false;

  HandoffState(int arm,const array<int,T>& schedule): margin(arm), delay(schedule) {}

  void move(const Network& n,Stock& phys,Stock& edges,vector<R>& active,int t,
            const vector<array<Draw,TR>>& streams,Path& path,int64_t* m) {
    Step ready, transferred;
    for(int i=0;i<int(active.size());i++) {
      auto& r=active[i];
      if(r.pos!=0||r.ready>t) continue;
      if(r.handoff_ready<0) {
        const int dropout=t<T?delay[t]:0;
        r.handoff_ready=t+dropout;
        if(t<T) {
          ++m[HANDOFFS];
          m[BURST_HANDOFFS]+=dropout>0;
        }
      }
      if(r.handoff_ready<=t) ready.push_back(i);
    }
    if(!recovering&&!ready.empty()) {
      Stock trial_phys=phys, trial_edges=edges;
      auto trial=active;
      Path next;
      Step first;
      if(advance(n,trial_phys,trial_edges,trial,ready,0)&&witness(n,trial,first,nullptr,&next)) {
        phys=trial_phys;
        edges=trial_edges;
        active.swap(trial);
        path.swap(next);
        transferred=ready;
      } else {
        ++m[MOVE_VETO];
        recovering=true;
      }
    }
    if(recovering&&!active.empty()) {
      while(!path.empty()&&translate(path.back(),active).empty()) path.pop_back();
      assert(!path.empty());
      auto step=translate(path.back(),active);
      if(all_of(step.begin(),step.end(),[&](int i){
        const auto& r=active[i];
        return r.pos==0&&r.handoff_ready>=0&&r.handoff_ready<=t;
      })) {
        assert(advance(n,phys,edges,active,step,0));
        path.pop_back();
        transferred=step;
      }
    }
    array<bool,200> moved{};
    for(int i:transferred) moved[i]=true;
    for(int i=0;i<int(active.size());i++) {
      auto& r=active[i];
      const int latest=r.a+maxx(r.w,0)+r.padding;
      const bool exposure=r.ready<T;
      if(moved[i]) {
        assert(t<=latest||r.overran);
        if(!r.held&&!r.overran) {
          margin.observe(MotionReceipt::Clear);
          m[CLEAR_RECEIPTS]+=exposure;
        }
        r.v=t;
        r.ready=t+streams[r.id][r.trip].dw[r.pos];
      } else if(r.pos==0&&r.handoff_ready>=0) {
        if(t>=latest&&!r.overran) {
          r.overran=true;
          margin.observe(MotionReceipt::Overrun);
          m[OVERRUN_RECEIPTS]+=exposure;
          recovering=true;
        } else if(t<latest&&!r.held) {
          r.held=true;
          margin.observe(MotionReceipt::Hold);
          m[HOLD_RECEIPTS]+=exposure;
        }
      }
    }
  }

  bool certify_starts(const Network& n,const Heads& heads,const Plan& plan,
                      const Stock& physical,const vector<R>& active,Path& path) {
    if(none_of(plan.entry.begin(),plan.entry.end(),[](int k){return k>=0;})) return true;
    Stock trial_stock=physical;
    auto trial=active;
    for(int k:plan.entry) if(k>=0) {
      const auto& head=heads[k];
      const int z=n.zone(k,0);
      if(!fit(trial_stock[z],n.c[z],head.w,dir(head))) return false;
      add(trial_stock[z],head.w,dir(head));
      trial.push_back(head);
    }
    Path next;
    Step first;
    if(!witness(n,trial,first,nullptr,&next)) return false;
    path.swap(next);
    return true;
  }
};
Static static_state(const Network& n,const vector<R>& a){Static out{n};for(auto& r:a)for(int j=r.pos;j<n.H;j++){
  int z=n.zone(r.k,j);assert(fit(out.s[z],n.c[z],r.w,dir(r)));add(out.s[z],r.w,dir(r));}return out;}
void calendar_audit(const Network& n,const vector<R>& active,const Stock& phys,const Stock& edges,
    const Heads& h,const Control& ctrl,int t,int arm){
  vector<pair<R,Window>> claims;int length=1;
  auto add_claim=[&](const R& r,const Window& x){claims.emplace_back(r,x);for(int j=0;j<x.len;j++)length=max(length,x.x[j].end);};
  for(auto& r:active)add_claim(r,arm==TE?window(n,r,r.a-t,r.gates):
    r.a==t?window(n,r,0):window(n,r,r.a-t,{},r.pos,r.v-t,true));
  if(arm!=TE){for(int k:ctrl.targets)if(k>=0){assert(h[k].id>=0&&ctrl.end>t);add_claim(h[k],ghost_window(n,h[k],ctrl.end-t));}}
  else for(auto& r:h)if(r.id>=0&&r.book>t)add_claim(r,window(n,r,r.book-t,r.gates));
  // Separate summation using integer direction bins, not decision Calendar::fits.
  vector<array<int,2>> marks(length*2*n.Z);
  for(auto& q:claims)for(int j=0;j<q.second.len;j++){auto x=q.second.x[j];for(int k=x.begin;k<x.end;k++)marks[x.resource*length+k][dir(q.first)]+=q.first.w;}
  for(int z=0;z<2*n.Z;z++)for(int k=0;k<length;k++){
    auto b=marks[z*length+k];assert(!b[0]||!b[1]);assert(b[0]+b[1]<=n.c[z]);
    if(!k){if(z<n.Z&&phys[z].w)assert(b[phys[z].d]>=phys[z].w);
      if(arm==TE&&z>=n.Z&&edges[z].w)assert(b[edges[z].d]>=edges[z].w);}
  }
}
}
API int live_stat_count(){return COUNT;}
API void live_v9(int N,int Z,int H,int seed,int arm,int A,int64_t* m,double* times,uint64_t* hash){
  assert(N>0&&N<=200&&Z<=M&&Z>=H&&H>=2&&H<=3);
  assert(arm>=ESC&&arm<=ADAPTIVE);
  const bool burst=margin_arm(arm);
  assert(!burst||H==2);
  fill(m,m+COUNT,0);m[SLACK]=m[DIRECT_SLACK]=INT64_MAX;
  Network n{Z,H,14+5*(H-2)};mt19937 rng(seed+411*N+10007*Z);uint64_t dig=14695981039346656037ULL;
  auto digest=[&](int x){dig^=uint8_t(x);dig*=1099511628211ULL;};
  for(int z=0;z<Z;z++){n.c[z]=4+rng()%3;digest(n.c[z]);}
  for(int z=0;z<Z;z++)n.c[Z+z]=min(n.c[z],n.c[(z+1)%Z]);
  int hot=rng()%Z;vector<array<Draw,TR>> streams(N);array<int,200> free{},trip{};
  for(int id=0;id<N;id++){
    int w=id%3?1:2;m[BAY]+=w;free[id]=rng()%65;digest(free[id]);
    for(auto& e:streams[id]){
      e.p=rng()%Z;if(rng()%100<40)e.p=(hot+rng()%max(2,Z/3))%Z;
      e.d=rng()%100<24;e.dw[0]=minn(w,0)+rng()%2;e.dw[1]=minn(w,1)+rng()%3;
      int f=rng()%100<28?1+rng()%3:0;auto loc=rng();e.rest=3+rng()%27;
      if(H==3)e.dw[2]=minn(w,2)+rng()%3;
      if(!burst) e.dw[H==2?(loc%2?0:1):loc%3]+=f;
      digest(e.p);digest(e.d);int sum=0;for(int j=0;j<H;j++){sum+=e.dw[j];digest(e.dw[j]);}digest(e.rest);
      assert(sum<=n.D);
    }
  }
  const auto delay=burst?burst_schedule(seed,N,Z):array<int,T>{};
  if(burst) for(int d:delay) {digest(d);m[BURST_SLOTS]+=d>0;}
  assert(!burst||m[BURST_SLOTS]==54);
  HandoffState handoff(arm,delay);
  *hash=dig;m[BAY]+=2*Z;assert(m[BAY]==N+(N+2)/3+2*Z);m[START]=1;
  const bool fixed=arm==ESC||arm==GLOBAL||arm==LEBA;
  const bool temporal=arm==EXACT||arm==GREEDY||arm==TE||burst,bank=!fixed&&!temporal;
  const bool bounded=arm!=ESC&&arm!=BANK&&arm!=TE;assert(!bounded||A>=0);
  Stock phys{};vector<R> a;a.reserve(N);array<deque<R>,P> q;
  Control ctrl;Path path;int pending=0;
  auto waitlog=[&](const R& r,int w,bool visible){if(visible&&dir(r))m[MAXM]=max(m[MAXM],int64_t(w));
    if(bounded&&!visible){
      const int direct=A+n.D*r.J+2*(n.D-1);
      const int applicable=arm==GLOBAL?A+n.D*(r.Jg+1):bank?A+(n.D+9*H*N+1)*(r.Jg+1):direct;
      ++m[FULL];
      m[VIOL]+=w>applicable;
      m[SLACK]=min(m[SLACK],int64_t(applicable-w));
      ++m[DIRECT_FULL];
      m[DIRECT_VIOL]+=w>direct;
      m[DIRECT_SLACK]=min(m[DIRECT_SLACK],int64_t(direct-w));
    }
  };
  for(int t=0;;t++){
    if(t==T){m[ACTIVE]=a.size();for(auto& lane:q)for(auto& r:lane){++m[CENS];m[MCENS]+=dir(r);m[IMCENS]+=dir(r)&&!r.trip;waitlog(r,t-r.r,true);}
      assert(m[OFFER]==m[ADM]+m[CENS]&&m[ADM]==m[DONE]+m[ACTIVE]&&m[MOFFER]==m[MADM]+m[MCENS]);}
    if(t>=T){if(!pending&&a.empty())break;++m[EXTRA];if(t>T+25000)break;}
    if(t<T)for(int id=0;id<N;id++)if(free[id]==t){assert(trip[id]<TR);auto& e=streams[id][trip[id]];R r;
      r.id=id;r.k=2*e.p+e.d;r.w=id%3?1:2;r.r=t;r.trip=trip[id];r.Jg=pending;
      for(int k=0;k<2*Z;k++)if(n.support(k)&n.support(r.k))r.J+=q[k].size();
      assert(r.J<=r.Jg&&r.Jg<N);q[r.k].push_back(r);++pending;free[id]=-1;++m[OFFER];m[MOFFER]+=e.d;m[IMOFF]+=e.d&&!r.trip;}
    a.erase(remove_if(a.begin(),a.end(),[&](const R& r){if(r.pos<n.H-1||r.ready>t)return false;
      sub(phys[n.zone(r.k,r.pos)],r.w);assert(free[r.id]<0);free[r.id]=t+streams[r.id][r.trip].rest;++trip[r.id];
      if(t<T){++m[DONE];m[MDONE]+=dir(r);m[SUM_EXIT]+=t-r.r;m[MAX_EXIT]=max(m[MAX_EXIT],int64_t(t-r.r));}return true;}),a.end());
    Stock edges{};OracleStats os;int evacuated=0;
    if(burst) handoff.move(n,phys,edges,a,t,streams,path,m);
    else if(!bank)timed_moves(n,phys,edges,a,t,streams);
    else {
      auto fire=[&](const Step& step,int reserve,bool verify){
        Stock s=phys,e=edges;if(!advance(n,s,e,a,step,reserve))return false;
        Path retry;Step first;if(verify&&!witness(n,a,first,&os,&retry)){for(int i:step)--a[i].pos;return false;}
        if(verify)path=move(retry);
        for(int i:step){auto& r=a[i];r.v=t;r.ready=t+streams[r.id][r.trip].dw[r.pos];evacuated+=arm==RAS&&s[n.zone(r.k,r.pos)].w>n.c[n.zone(r.k,r.pos)]-2;}
        phys=s;edges=e;return true;};
      bool progressed=false;
      for(int i=0;i<int(a.size());i++)if(a[i].pos<n.H-1&&a[i].ready<=t)if(fire({i},arm==RAS?2:0,true))progressed=true;
      if(!progressed&&!a.empty()){
        while(!path.empty()&&translate(path.back(),a).empty())path.pop_back();assert(!path.empty());
        auto step=translate(path.back(),a);
        if(all_of(step.begin(),step.end(),[&](int i){return a[i].pos<n.H-1&&a[i].ready<=t;})){
          assert(fire(step,0,false));path.pop_back();}
      }
    }
    Heads heads{};for(int k=0;k<2*Z;k++)if(!q[k].empty())heads[k]=q[k].front();
    Static st{n};if(fixed)st.s=static_state(n,a).s;Control starting=ctrl;Plan plan,mandatory;
    using Clock=chrono::steady_clock;Clock::time_point tic;if(times&&t<T)tic=Clock::now();
    if(arm==TE)plan=reserve(n,heads,t,a);
    else if(bank)plan=banker(arm,n,heads,t,A,ctrl,phys,a,os,path);
    else if(burst) {
      if(t%n.D==0) frame(ctrl,n,heads,t,A);
      for(auto& head:heads) head.padding=handoff.margin.slots;
      if(!handoff.recovering) {
        const Control before_grants=ctrl;
        plan=escrow(arm,n,heads,t,A,ctrl,st,a,nullptr);
        if(!handoff.certify_starts(n,heads,plan,phys,a,path)) {
          ctrl=before_grants;
          plan=Plan{};
          ++m[START_VETO];
          handoff.recovering=true;
        }
      }
      if(handoff.recovering) {
        ++m[RECOVERY_TICKS];
        if(t==ctrl.end) for(auto& k:ctrl.targets) if(k>=0) {
          ++m[MISSED_DEADLINES];
          k=-1;
        }
      }
    } else plan=escrow(arm,n,heads,t,A,ctrl,st,a,arm==EXACT?&mandatory:nullptr);
    if(times&&t<T)times[t]=chrono::duration<double,milli>(Clock::now()-tic).count();
    if(arm==EXACT&&t<T)replay_greedy(plan,mandatory,starting,n,heads,t,A,a);
    if(arm==TE)for(int k=0;k<2*Z;k++)if(heads[k].id>=0)q[k].front()=heads[k];
    if(t<T){m[NODES]+=plan.nodes;m[CAPS]+=plan.capped;m[GAP]+=plan.capped?0:plan.gap;m[GRANTGAP]+=plan.capped?0:plan.grantgap;
      m[GAP_TICKS]+=!plan.capped&&plan.gap>0;m[CAPGAP]+=plan.capped?plan.gap:0;m[CAPGRANTGAP]+=plan.capped?plan.grantgap:0;
      m[TARGET]+=plan.targets;m[EARLY]+=plan.early;m[OVERLAP]+=plan.overlap;m[BOOK]+=plan.books;m[BOOKLEAD]+=plan.lead;m[HOLDPLAN]+=plan.holds;
      m[FREEZE]+=plan.freeze;m[MASK]+=plan.mask;m[ORACLE]+=os.calls;m[TIMEOUT]+=os.timeouts;m[BUFFER]+=plan.reserve_denied;m[EVAC]+=evacuated;}
    for(int k:plan.entry)if(k>=0){auto r=heads[k];int z=n.zone(k,0);assert(q[k].front().id==r.id&&fit(phys[z],n.c[z],r.w,dir(r)));
      add(phys[z],r.w,dir(r));q[k].pop_front();--pending;if(t<T){++m[ADM];m[MADM]+=dir(r);waitlog(r,t-r.r,true);}waitlog(r,t-r.r,false);
      if(burst&&t<T) {m[PAD_TOTAL]+=r.padding;++m[PAD_ZERO+r.padding];}
      r.v=r.a=t;r.ready=t+streams[r.id][r.trip].dw[0];a.push_back(r);}
    Stock audit{};bool own[200]={};int count=0,onroad=0;
    for(auto& r:a){assert(!own[r.id]&&free[r.id]==-1);own[r.id]=true;int z=n.zone(r.k,r.pos);assert(fit(audit[z],n.c[z],r.w,dir(r)));add(audit[z],r.w,dir(r));onroad+=r.w;}
    for(auto& lane:q)for(auto& r:lane){assert(!own[r.id]&&free[r.id]==-1);own[r.id]=true;++count;}
    assert(count==pending&&m[BAY]-onroad>=2*Z);for(int id=0;id<N;id++)assert(own[id]==(free[id]<0));
    for(int z=0;z<Z;z++){assert(audit[z].w==phys[z].w&&audit[z].d==phys[z].d);
      if(arm==RAS&&t<T)m[RESIDLE]+=min(2,n.c[z]-phys[z].w);}
    if(temporal&&(!burst||!handoff.recovering)) calendar_audit(n,a,phys,edges,heads,ctrl,t,arm);
    if(burst&&handoff.recovering&&a.empty()) handoff.recovering=false;
    if(fixed)static_state(n,a);
    Step next;bool safe=witness(n,a,next);
    if(!safe){++m[AUD_REPLAY];safe=(bank||burst)?replay_path(n,phys,a,path):replay_timed(n,phys,a,t,streams);}
    if(!safe){++m[NO_WITNESS]; // distinguish a failed continuation proof from a locked marking
      Drain d{n,a};string state;for(auto& r:a)state.push_back(char(r.pos));Step step;string next;
      auto any=[&](auto&& self,int start)->bool{
        for(int j=start;j<int(a.size());j++){step.push_back(j);
          if(d.apply(state,phys,step,next)||self(self,j+1))return true;step.pop_back();}return false;};
      if(!any(any,0))m[t<T?LOCK:LOCKAFTER]++;
    }
  }
  assert(!pending&&a.empty());
  assert(!bounded||(m[FULL]==m[OFFER]&&m[DIRECT_FULL]==m[OFFER]));
  if(!bounded) m[SLACK]=m[DIRECT_SLACK]=0;
  if(burst) {
    assert(m[HANDOFFS]<=m[ADM]&&m[HANDOFFS]>=m[DONE]);
    assert(m[OVERRUN_RECEIPTS]<=m[HANDOFFS]&&m[CLEAR_RECEIPTS]<=m[HANDOFFS]);
    assert(m[PAD_ZERO]+m[PAD_ONE]+m[PAD_TWO]+m[PAD_THREE]==m[ADM]);
  }
}
API int live_v9_checks(){
  mt19937 rng(1907);int checks=0;
  for(int j=0;j<240;j++){
    int H=2+j%2,Z=3+j%4;Network n{Z,H,14+5*(H-2)};n.c.fill(4);Heads h{};Calendar cal(n,2*n.D);
    for(int k=0;k<2*Z;k++)if(rng()%4){auto& r=h[k];r.id=k;r.k=k;r.r=rng()%30;r.w=1+rng()%2;}
    unsigned ban=rng()&rng()&((1u<<(2*Z))-1);COpt opt(cal,h);Plan p;exact(p,opt,n,h,30,ban);
    int best=0,actual=0;for(int k:p.entry)if(k>=0)actual+=score(h[k],Z,30);
    for(unsigned s=0;s<(1u<<(2*Z));s++)if(!(s&ban)&&!(s&(s>>1)&0x55555555u)){
      int value=0;bool ok=true;int w[P][20][2]={};
      for(int k=0;k<2*Z&&ok;k++)if(s&(1u<<k)){
        auto& r=h[k];if(r.id<0){ok=false;break;}value+=score(r,Z,30);
        int low=0,high=3;for(int q=0;q<H;q++){int end=high+(q?3+r.w:2+2*r.w),to=low+(q?1+r.w:1+2*r.w);
          int z=n.zone(k,q);for(int u=low;u<end;u++)w[z][u][k%2]+=r.w;
          if(q+1<H){int e=n.edge(k,q+1);for(int u=to;u<=end;u++)w[e][u][k%2]+=r.w;}low=to;high=end;}
      }
      if(ok&&value>best){for(int z=0;z<2*Z;z++)for(auto& l:w[z])if((l[0]&&l[1])||l[0]+l[1]>4)ok=false;if(ok)best=value;}
    }
    assert(!p.capped&&actual==best);++checks;
  }
  Network n{6,2,14};n.c.fill(4);Heads h{};for(int k:{0,1,5}){h[k].k=k;h[k].w=2;h[k].id=k;h[k].r=k?1:0;}
  Calendar cal(n,28);COpt opt(cal,h);Plan x,g,cap;greedy(g,opt,n,h,12,0,true);exact(x,opt,n,h,12,0);exact(cap,opt,n,h,12,0,1);
  assert(g.entry[0]==0&&g.entry[2]<0&&x.entry[0]==1&&x.entry[2]==5&&cap.capped);++checks;
  // Pure direction/capacity cycle: serial elimination fails but a full cyclic shift is legal.
  Network tri{3,2,14};tri.c.fill(2);vector<R> r(3);for(int i=0;i<3;i++){r[i].k=2*i;r[i].w=2;r[i].id=i;}
  Step step;assert(witness(tri,r,step)&&step.size()==3);++checks;
  // Spare capacity of the wrong direction is not an enabled transfer.
  assert(!fit({1,1},4,2,0));++checks;

  MarginController adaptive(ADAPTIVE);
  assert(adaptive.slots==0);
  adaptive.observe(MotionReceipt::Hold);
  for(int i=0;i<7;i++) adaptive.observe(MotionReceipt::Clear);
  assert(adaptive.slots==3);
  adaptive.observe(MotionReceipt::Clear);
  assert(adaptive.slots==2);
  adaptive.observe(MotionReceipt::Overrun);
  for(int i=0;i<25;i++) adaptive.observe(MotionReceipt::Clear);
  assert(adaptive.slots==0);
  ++checks;

  auto delay=burst_schedule(2001,200,6);
  for(int q=0;q<9;q++) {
    const auto first=delay.begin()+40*q;
    assert(count_if(first,first+40,[](int d){return d>0;})==6);
    const auto onset=find_if(first,first+40,[](int d){return d>0;});
    assert(onset>=first+8&&onset<=first+26);
    assert(*onset<=3&&count(onset,onset+6,*onset)==6);
  }
  ++checks;

  // A blocked handoff can give an overrun as its first receipt. A crossing on
  // the latest booked boundary is on time and a preceding hold still counts.
  for(int padding:{0,3}) {
    array<int,T> blocked{};
    blocked[4]=3;
    HandoffState motion(padding==0?STATIC_0:STATIC_3,blocked);
    vector<R> active(1);
    auto& origin=active.front();
    origin.id=0;origin.w=1;origin.ready=4;origin.padding=padding;
    vector<array<Draw,TR>> streams(1);
    streams[0][0].dw[1]=2;
    Stock stock{}, edges{};
    add(stock[0],1,0);
    Path path={{0},{0}};
    int64_t stats[COUNT]={};
    for(int t=4;t<=7;t++) motion.move(n,stock,edges,active,t,streams,path,stats);
    assert(active.front().pos==1&&active.front().v==7&&stats[HANDOFFS]==1);
    assert(stats[OVERRUN_RECEIPTS]==(padding==0)&&stats[HOLD_RECEIPTS]==(padding==3));
    assert(stats[CLEAR_RECEIPTS]==0&&stats[BURST_HANDOFFS]==1);
    ++checks;
  }

  // The independent start interlock rejects a conflicting proposal without
  // replacing the existing certified drain path.
  HandoffState motion(STATIC_3,delay);
  Plan proposal;
  proposal.entry[0]=1;
  Stock physical{};
  add(physical[0],h[0].w,dir(h[0]));
  vector<R> incumbent{h[0]};
  Path retained={{0},{0}};
  const Path original=retained;
  assert(!motion.certify_starts(n,h,proposal,physical,incumbent,retained));
  assert(retained==original);
  ++checks;
  return checks;
}

