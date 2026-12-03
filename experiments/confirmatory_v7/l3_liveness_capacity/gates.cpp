#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <random>
#include <unordered_map>
using namespace std;
// Two opposing flows, each through two exclusive gates and one shared store.
struct GState {int q[2]={0,0},m[2]={0,0},p[2]={0,0};};
struct GMove {GState s; int exits[2]={0,0},in[2]={0,0},spill=0,sw=0,closed=0;};
GMove transition(GState s,int a,int B,const int* e){
  GMove z; z.s=s; int act[2]={a/3,a%3},run[2];
  for(int i=0;i<2;i++){
    run[i]=act[i]!=0 && (s.p[i]==0 || act[i]==s.p[i])?act[i]:0;
    z.sw+=act[i]!=0 && s.p[i]!=0 && act[i]!=s.p[i];
    z.s.p[i]=act[i]?act[i]:s.p[i]; // a reversal slot commits the new phase but moves no vehicle at that gate
  }
  for(int d=0;d<2;d++){
    z.exits[d]=(run[1-d]==d+1 && e[2+d] && s.m[d]);
    z.closed+=run[1-d]==d+1 && !e[2+d] && s.m[d];
    z.s.m[d]-=z.exits[d];
  }
  for(int d=0;d<2;d++)if(run[d]==d+1 && s.q[d]){
    if(z.s.m[0]+z.s.m[1]<B){z.in[d]=1;z.s.m[d]++;z.s.q[d]--;}
    else z.spill++;
  }
  return z;
}
void arrivals(GState& s,const int* e){for(int d=0;d<2;d++)s.q[d]+=e[d];}
int score_exact(const GMove& z){return 1000*(z.exits[0]+z.exits[1])-4*(z.s.q[0]+z.s.q[1])-2*(z.s.m[0]+z.s.m[1])-6*z.sw-4*z.spill;}
using Memo=array<unordered_map<unsigned long long,int>,10>;
int oracle(GState s,int t,int len,int B,const int* events,Memo& memo,int* best){
  if(!len)return 0;
  auto key=((((((1ULL*s.q[0]*1024+s.q[1])*16+s.m[0])*16+s.m[1])*3+s.p[0])*3+s.p[1]));
  if(!best){auto it=memo[len].find(key);if(it!=memo[len].end())return it->second;}
  int maxv=-1000000000, amax=0;
  for(int a=0;a<9;a++){
    auto z=transition(s,a,B,events+4*t); int r=score_exact(z);
    if(len>1){arrivals(z.s,events+4*(t+1)); r+=oracle(z.s,t+1,len-1,B,events,memo,nullptr);}
    if(r>maxv){maxv=r;amax=a;}
  }
  if(best)*best=amax;else memo[len][key]=maxv;
  return maxv;
}
int gbase(const GState& s,int t,int B,const int* e,int policy,const double* w,const double* flow){
  if(policy==0) return ((t/5)%2)?8:4;
  double vbest=-1e99; int best=0;
  for(int a=0;a<9;a++){
    auto z=transition(s,a,B,e);double v=0;
    for(int d=0;d<2;d++){
      int ac[2]={a/3,a%3};
      if(policy==1){ // guarded transition, local Q-M differential. Intent permits phase setup
        v+=z.in[d]*(s.q[d]-s.m[d])+z.exits[d]*s.m[d];
        if(s.p[d] && s.p[d]!=d+1 && ac[d]==d+1 && s.m[0]+s.m[1]<B) v+=.63*max(0,s.q[d]-s.m[d]);
        if(s.p[1-d] && s.p[1-d]!=d+1 && ac[1-d]==d+1) v+=.63*s.m[d]*e[2+d];
      } else if(policy==2){ // storage-aware two-step OR, persistence forecast (current exits)
        v+=6*z.exits[d]+z.in[d]*(1+.45*tanh(s.q[d]/8.)+.70*e[2+d]);
      } else { // adaptive edge biases for guarded metering, shared four-parameter policy
        const double src=tanh(s.q[d]/8.),mid=double(s.m[d])/B;
        double win=2+w[0]*src-w[1]*(double(s.m[0]+s.m[1])/B)+w[2]*flow[d];
        double wout=3+w[0]*mid+w[3]*flow[2+d];
        v+=z.in[d]*win+z.exits[d]*wout;
        if(s.p[d] && s.p[d]!=d+1 && ac[d]==d+1 && s.q[d] && s.m[0]+s.m[1]<B)v+=.54*win;
        if(s.p[1-d] && s.p[1-d]!=d+1 && ac[1-d]==d+1 && s.m[d] && e[2+d])v+=.54*wout;
      }
    }
    v-=.12*z.sw+.25*z.spill+1e-4*((a/3!=s.p[0])+(a%3!=s.p[1]));
    if(policy==2){
      double best2=-1e99;
      for(int b=0;b<9;b++){
        auto y=transition(z.s,b,B,e);
        double v2=6*(y.exits[0]+y.exits[1])+1.7*(y.in[0]+y.in[1])-.3*y.spill-.15*y.sw;
        best2=max(best2,v2);
      }
      v+=.88*best2-.45*pow(double(z.s.m[0]+z.s.m[1])/B,3);
    }
    if(v>vbest){vbest=v;best=a;}
  }
  return best;
}
using V4=array<double,4>;
using M4=array<V4,4>;
struct OnlineCMA {
  V4 mean{},pc{},ps{}; M4 cov{}; double scale=.50;int gen=0;
  explicit OnlineCMA(const double* init){for(int i=0;i<4;i++){mean[i]=init[i];cov[i][i]=1;}}
  void update(GState s,int from,int to,int B,const int* events,V4 flow,mt19937& rng){
    // Full covariance sampled by its Cholesky factor. Whitened innovations use the same factor.
    M4 L{};
    for(int i=0;i<4;i++)for(int j=0;j<=i;j++){
      double v=cov[i][j];for(int k=0;k<j;k++)v-=L[i][k]*L[j][k];
      L[i][j]=i==j?sqrt(max(1e-9,v)):v/L[j][j];
    }
    V4 y[8]{}, z[8]{}; array<pair<double,int>,8> fit; normal_distribution<double> normal;
    for(int i=0;i<8;i++){
      for(double& v:z[i])v=normal(rng);
      V4 p=mean;
      for(int j=0;j<4;j++){for(int k=0;k<=j;k++)y[i][j]+=L[j][k]*z[i][k];p[j]+=scale*y[i][j];}
      GState h=s;V4 f=flow;double value=0;
      for(int t=from;t<to;t++){
        auto e=events+4*t;
        auto m=transition(h,gbase(h,t,B,e,3,p.data(),f.data()),B,e);
        value+=m.exits[0]+m.exits[1]-.018*(h.q[0]+h.q[1])-.028*m.spill;
        for(int d=0;d<2;d++){f[d]=.8*f[d]+.2*m.in[d];f[2+d]=.8*f[2+d]+.2*m.exits[d];}
        h=m.s;if(t+1<to)arrivals(h,events+4*(t+1));
      }
      fit[i]={-value,i};
    }
    sort(fit.begin(),fit.end());
    const V4 w={.493738,.281096,.14523,.079936};
    V4 yw{},zw{};for(int i=0;i<4;i++)for(int j=0;j<4;j++){yw[j]+=w[i]*y[fit[i].second][j];zw[j]+=w[i]*z[fit[i].second][j];}
    double norm=0;
    for(int j=0;j<4;j++){mean[j]=clamp(mean[j]+scale*yw[j],-10.,10.);ps[j]=.64*ps[j]+1.26*zw[j];norm+=ps[j]*ps[j];}
    bool hs=sqrt(norm)/sqrt(1-pow(.64,2*++gen))<3.35;
    for(int j=0;j<4;j++)pc[j]=.5*pc[j]+hs*1.46*yw[j];
    for(int j=0;j<4;j++)for(int k=0;k<4;k++){
      double rankmu=0;for(int i=0;i<4;i++)rankmu+=w[i]*y[fit[i].second][j]*y[fit[i].second][k];
      cov[j][k]=(hs?.83:.8975)*cov[j][k]+.09*pc[j]*pc[k]+.08*rankmu;
    }
    scale=clamp(scale*exp(.27*(sqrt(norm)/1.88-1)),.12,1.3);
  }
};
// 27 explicit phase/hold actions; features are action-conditional and shared.
using GF=array<double,20>;
GF gf(GState s,int B,const int* e,int action){
  int a=action/3,hold=action%3+1;auto z=transition(s,a,B,e);auto y=transition(z.s,a,B,e);
  double q0=tanh(s.q[0]/9.),q1=tanh(s.q[1]/9.);
  return {1.,double(z.exits[0]),double(z.exits[1]),z.in[0]*q0,z.in[1]*q1,double(z.sw),double(z.spill),double(z.closed),double(hold-1),double(y.exits[0]+y.exits[1])*(hold>1),double(y.in[0]+y.in[1])*(hold>1),double(y.spill)*(hold>1),double(s.m[0]+s.m[1])/B*double(z.in[0]+z.in[1]),(q0-q1)*(a/3==1),(q1-q0)*(a%3==2),double(z.exits[0]+z.exits[1])*(hold-1),double(z.in[0]+z.in[1])*(hold-1),double(a==0),double((a==4)||(a==8)),double(a==5||a==7)};
}
double dot(const double* w,const GF& f){double v=0;for(int j=0;j<(int)f.size();j++)v+=w[j]*f[j];return v;}
int choose(GState s,int B,const int* e,const double* w,mt19937& rng,double eps){
  if(eps>0&&generate_canonical<double,32>(rng)<eps)return int(rng()%27);
  double vmax=-1e100;int best=0;
  for(int a=0;a<27;a++)if(double v=dot(w,gf(s,B,e,a));v>vmax){vmax=v;best=a;}
  return best;
}
// Time unit is a slot. All policies share transition model, capacity and clearance.
extern "C" __declspec(dllexport) void gate_run(const int* e,int T,int B,int policy,double* w,int train_seed,double eps,double* m){
  fill(m,m+21,0.); GState s; arrivals(s,e); mt19937 rng(train_seed);V4 flow{};double gamma=.95;
  OnlineCMA cma(w);GState prior=s;V4 previous_flow=flow;
  int a=0,hold=0,act=0,begin=0;GF f{};double target=0,disc=1;
  if(policy==5)act=choose(s,B,e,w,rng,eps);
  for(int t=0;t<T;t++){
    if(policy==4){Memo memo;oracle(s,t,min(7,T-t),B,e,memo,&a);}
    else if(policy==5){if(!hold){a=act/3;hold=act%3+1;begin=t;f=gf(s,B,e+t*4,act);target=0;disc=1;m[12]++;}}
    else {
      constexpr int replay=18;
      if(policy==3 && t%replay==0){
        if(t>0){cma.update(prior,t-replay,t,B,e,previous_flow,rng);m[19]++;}
        prior=s;previous_flow=flow;
      }
      a=gbase(s,t,B,e+t*4,policy,policy==3?cma.mean.data():w,flow.data());
    }
    auto z=transition(s,a,B,e+t*4);
    m[0]+=z.exits[0]+z.exits[1];m[1]+=z.exits[0];m[2]+=z.exits[1];m[3]+=z.sw;m[4]+=z.spill;
    m[5]+=s.m[0]+s.m[1]==B; m[6]+=(s.m[0]+s.m[1]==B)&&(s.q[0]+s.q[1]>0);
    m[7]+=s.q[0]+s.q[1];m[8]+=z.closed;m[9]+=z.in[0]+z.in[1];
    m[13]+=(s.q[0]>0&&s.q[1]>0&&s.m[0]+s.m[1]==B);m[14]+=(s.m[0]+s.m[1]==B)&&!(e[4*t+2]&&e[4*t+3])&&(s.q[0]+s.q[1]>0);
    m[15]+=z.spill && !(z.exits[0]+z.exits[1]);
    for(int d=0;d<2;d++){flow[d]=.8*flow[d]+.2*z.in[d];flow[2+d]=.8*flow[2+d]+.2*z.exits[d];}
    s=z.s; if(t+1<T)arrivals(s,e+(t+1)*4);
    if(policy==5){
      target+=disc*(2*(z.exits[0]+z.exits[1])-.016*(z.s.q[0]+z.s.q[1])-.08*z.sw-.23*z.spill);
      disc*=gamma;hold--; if(!hold||t==T-1){
        m[16]+=t-begin+1; m[17]+=target;
        int next=t+1<T?choose(s,B,e+(t+1)*4,w,rng,eps):0;
        if(eps>0){
          double err=target+(t+1<T?disc*dot(w,gf(s,B,e+(t+1)*4,next)):0)-dot(w,f);
          double norm=0;for(double x:f)norm+=x*x;
          for(int j=0;j<(int)f.size();j++) w[j]+=0.055*clamp(err,-6.,6.)*f[j]/max(1.,norm);
        }
        act=next;
      }
    }
    assert(s.m[0]>=0&&s.m[1]>=0&&s.m[0]+s.m[1]<=B&&s.q[0]>=0&&s.q[1]>=0);
  }
  m[10]=s.q[0]+s.q[1];m[11]=s.m[0]+s.m[1];
  for(int t=0;t<T;t++)m[18]+=e[4*t]+e[4*t+1];
  assert(m[18]==m[0]+m[10]+m[11]);
}
