#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <queue>
#include <vector>
using namespace std;
namespace rh {
constexpr int W=12,H=4,M=512, R=W+1, CAP=56;
constexpr unsigned full=(1u<<R)-1;
struct L {int u,t,g,prev,end;bool live;};
struct Space {
  unsigned vertex[M]={},edge[M*4]={};
  const int *adj,*dist;int n,mode;int density[M]={};
  int stamp[M*R]={},stamp_id=0;
  array<int,3> fronts[M*R];
  vector<L> labels;
  using Item=pair<int,int>;
  vector<Item> heap;
  Space(int n_,int mode_,const int* adj_,const int* dist_):adj(adj_),dist(dist_),n(n_),mode(mode_){labels.reserve(2048);heap.reserve(2048);assert(n<=M);}
  int index(int u,int v) const {for(int j=0;j<4;j++)if(adj[4*u+j]==v)return 4*u+j;assert(false);return -1;}
  void add_path(const int* p){
    for(int t=0;t<=W;t++){
      unsigned b=1u<<t;assert(!(vertex[p[t]]&b));vertex[p[t]]|=b;
      if(t<W&&p[t]!=p[t+1]){assert(!(edge[index(p[t+1],p[t])]&b));edge[index(p[t],p[t+1])]|=b;}
    }
  }
  int path(int start,int goal,int* p,int cap=CAP){
    const int* d=dist+goal*n; ++stamp_id; labels.clear();heap.clear();
    auto add=[&](int u,int t,int g,int prev){
      unsigned later=vertex[u]>>t;assert(!(later&1));int end=later?t+__builtin_ctz(later)-1:W;
      int key=u*R+end;
      if(stamp[key]!=stamp_id){stamp[key]=stamp_id;fronts[key]={-1,-1,-1};}
      auto& f=fronts[key];const int k=mode?3:1;
      for(int j=0;j<k;j++)if(f[j]>=0){auto l=labels[f[j]];if(l.t<=t && l.g+100*(t-l.t)<=g)return;}
      int slot=-1,worst=0;
      for(int j=0;j<k;j++){
        if(f[j]>=0){auto& l=labels[f[j]];if(t<=l.t&&g+100*(l.t-t)<=l.g){l.live=false;f[j]=-1;}}
        if(f[j]==-1)slot=j;
        else if(f[worst]!=-1&&labels[f[j]].g>labels[f[worst]].g)worst=j;
      }
      if(slot<0){if(labels[f[worst]].g<=g)return;slot=worst;labels[f[slot]].live=false;}
      f[slot]=int(labels.size());heap.emplace_back(g+100*d[u],f[slot]);push_heap(heap.begin(),heap.end(),greater<Item>());
      labels.push_back({u,t,g,prev,end,true});
    };
    add(start,0,0,-1); int best=0,expanded=0;
    pair<int,int> bestkey={d[start],0};
    while(!heap.empty()&&expanded<cap){
      pop_heap(heap.begin(),heap.end(),greater<Item>());int i=heap.back().second;heap.pop_back();auto l=labels[i];if(!l.live)continue;
      expanded++;
      if(l.end==W && pair<int,int>{d[l.u],l.g}<bestkey){best=i;bestkey={d[l.u],l.g};}
      if(l.end==W && l.u==goal)break;
      for(int j=0;j<4;j++){
        int v=adj[4*l.u+j]; if(v<0)continue;
        unsigned legal=(~(vertex[v]>>1|edge[index(v,l.u)]))&((1u<<min(W,l.end+1))-1)&(~((1u<<l.t)-1));
        unsigned seen=0;
        while(legal){
          int t=__builtin_ctz(legal),q=t+1;legal&=legal-1;
          int price=0;
          if(!mode){unsigned next=vertex[v]>>q;int ed=next?q+__builtin_ctz(next)-1:W;if(seen&(1u<<ed))continue;seen|=1u<<ed;}
          else{
            int cp=0;for(int k=0;k<4;k++){int x=adj[4*v+k];if(x>=0){unsigned b=vertex[x]>>t;cp+=2*(b&1u)+((b>>1)&1u);}}
            price=12*cp+9*(density[l.u]+density[v])*max(0,8-t)/8;
          }
          add(v,q,l.g+100*(q-l.t)+price,i);
        }
      }
    }
    fill(p,p+R,labels[best].u);
    while(labels[best].prev>=0){auto l=labels[best];best=l.prev;fill(p+labels[best].t,p+l.t,labels[best].u);}
    return expanded;
  }
};
}
extern "C" __declspec(dllexport) double rh_plan(int n,int N,int mode,const int* adj,const int* dist,const int* x,const int* goal,const int* order,int* output,int* fail,int* work){
  using namespace rh;Space space(n,mode,adj,dist); bool used[M]={}; int expanded=0;
  for(int i=0;i<N;i++){
    assert(!space.vertex[x[i]]);space.vertex[x[i]]=full;
    for(int k=0;k<4;k++){int v=adj[x[i]*4+k];if(v>=0)space.density[v]++;}
  }
  double cost=0;
  for(int a=0;a<N;a++){
    int i=order[a],s=x[i],g=goal[i],*p=output+i*R; assert(i>=0&&i<N&&!used[i]);used[i]=true;
    assert(space.vertex[s]==full);space.vertex[s]=0;
    expanded+=space.path(s,g,p);
    space.add_path(p);
    int start=dist[g*n+s],last=dist[g*n+p[W]],at=W+1;
    for(int t=0;t<=W;t++)if(p[t]==g){at=t;break;}
    // Local failure: no goal in window despite static reachability, or no progress to a more distant goal.
    fail[i]=(at==W+1)&&(start<=W||last>=start);
    cost+=last+.17*at+10*fail[i];
  }
  *work=expanded;
  return cost/N;
}
// Cases have only synthetic unit cell IDs; verification is independent of the fleet simulator.
extern "C" __declspec(dllexport) int rh_check(){
  using namespace rh; int seen=0;
  const int adj[]={1,-1,-1,-1,0,2,-1,-1,1,3,-1,-1,2,-1,-1,-1};
  const int d[]={0,1,2,3,1,0,1,2,2,1,0,1,3,2,1,0};
  for(unsigned mask=0;mask<(1u<<R);++mask){
    Space S(4,0,adj,d);S.vertex[1]=mask;
    S.vertex[2]=(mask*29)&full;S.edge[4]=(mask*19)&full; // opposing edge at 1->0
    int p[R];S.path(0,3,p,5000);
    bool reach[R][4]={}; reach[0][0]=true;
    pair<int,int> best={3,0};
    for(int t=0;t<=W;t++)for(int u=0;u<4;u++)if(reach[t][u]){
      if(!(S.vertex[u]>>t))best=min(best,pair<int,int>{d[12+u],t});
      if(t==W)continue;
      if(!(S.vertex[u]&(1u<<(t+1))))reach[t+1][u]=true;
      for(int j=0;j<4;j++){int v=adj[4*u+j];if(v>=0&&!(S.vertex[v]&(1u<<(t+1)))&&!(S.edge[S.index(v,u)]&(1u<<t)))reach[t+1][v]=true;}
    }
    int last=W;while(last&&p[last-1]==p[W])--last;
    assert((best==pair<int,int>{d[12+p[W]],last}));
    S.add_path(p); seen++;
  }
  return seen;
}
