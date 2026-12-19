// Rivet 7 / glazing. Frozen frame motions drive a thin brittle infill.
// All distances in m, velocities in m/s. 300 Hz collision updates. No renderer.
#include "aircraft.hpp"
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <numeric>
#include <random>
#include <string>
#include <cassert>
#include <memory>

constexpr double PI=3.141592653589793, hz=300., dt=1./hz;
constexpr double W=1.376, H=1.686, thick=.009, half=.0045, areal=22.5;
constexpr int countSteel=940, tickEnd=992, nPanel=40;
int tick=0;
bool secondary=true, rack=true, full=true, macro=false, collideSteel=true;
double strength=1.;
struct Rand {
  mt19937 gen;
  explicit Rand(unsigned i):gen(i){}
  double u(double lo=0.,double hi=1.){return lo+(hi-lo)*(gen()*(1./4294967296.));}
  V v(){return {u(-1,1),u(-1,1),u(-1,1)};}
  double sign(){return (gen()&1)?1.:-1.;}
};
struct P {
  double x=0,z=0;
  P operator+(P b)const{return {x+b.x,z+b.z};}
  P operator-(P b)const{return {x-b.x,z-b.z};}
  P operator*(double s)const{return {x*s,z*s};}
  double dot(P b)const{return x*b.x+z*b.z;}
  double cross(P b)const{return x*b.z-z*b.x;}
  double length()const{return sqrt(dot(*this));}
};
using Poly=vector<P>;
struct Measure{
  P c;
  double area=0, inertia=0;
  Measure(const Poly& p){
    double D=0;
    for(size_t j=0;j<p.size();j++){
      P a=p[j],b=p[(j+1)%p.size()];
      double ds=a.cross(b);
      c=c+(a+b)*ds;
      inertia+=(a.dot(a)+b.dot(b)+a.dot(b))*ds;
      D+=ds;
    }
    if(abs(D)<1.e-13){c={};inertia=0;return;}
    area=.5*D;
    c=c*(1./(3*D));
    inertia=inertia/(6*D)-c.dot(c);
  }
};
// Both sides use exactly the same line intersection. Avoid tiny edges at
// coincident ray tips, for which a second physical plate isn't meaningful.
Poly clip(const Poly& p,P base,P n){
  Poly out;
  if(p.empty())return out;
  auto push=[&](P x){
    if (!out.empty() && (x-out.back()).length()<1.e-8)return;
    out.push_back(x);
  };
  P a=p.back();double ha=(a-base).dot(n);
  for(P b:p){
    double hb=(b-base).dot(n);
    if((ha<0)!=(hb<0))push(a+(b-a)*(ha/(ha-hb)));
    if(hb>=0)push(b);
    a=b;ha=hb;
  }
  if(out.size()>1&&(out.front()-out.back()).length()<1.e-8)out.pop_back();
  return out;
}
P dir(double a){return {cos(a),sin(a)};}
Poly window(){return {{-W,-H},{W,-H},{W,H},{-W,H}};}
// Non-periodic annular and branching cracks. A sector is cut by transverse
// chords, and long facets subdivide along their span. All cells are convex.
void subdivide(const Poly& poly, P focus, double target, int level, Rand& rng,
               vector<Poly>& parts, bool radial){
  Measure m(poly);
  if(m.area<1.e-10)return;
  double far=0;P axis{};
  for(auto a:poly)for(auto b:poly){
    P d=a-b;
    if(d.dot(d)>far){far=d.dot(d);axis=d;}
  }
  axis=axis*(1./sqrt(far));
  P h=m.c-focus;
  double dist=h.length();
  double local=radial?target*(.13+.87*span(dist/1.76)):target;
  if(level>14||m.area<.00052||(m.area<local*rng.u(.68,1.92)
                    && far<(radial?.485:.095))){parts.push_back(poly);return;}
  double a=atan2(axis.z,axis.x);
  if(radial && dist>.1 && abs(h.dot(axis))>.73*dist && rng.u()<.7)
     a=atan2(h.z,h.x);
  P n=dir(a+rng.u(-.515,.515));
  P at=m.c+n*(sqrt(far)*rng.u(-.177,.177));
  auto l=clip(poly,at,n),r=clip(poly,at,n*(-1));
  if(min(Measure(l).area,Measure(r).area)<.000056){parts.push_back(poly);return;}
  subdivide(l,focus,target,level+1,rng,parts,radial);
  subdivide(r,focus,target,level+1,rng,parts,radial);
}
vector<Poly> burst(P focus, int id, bool direct){
  Rand rng(75073+101*id);
  vector<Poly> parts;
  double seed=rng.u(.09,.86);
  int spokes=int(rng.u(16,25))+(direct?11:0);
  vector<double> angles;
  for(int j=0;j<spokes;j++)angles.push_back(seed+(j+rng.u(-.365,.365))*2*PI/spokes);
  angles.push_back(angles.front()+2*PI);
  double target=(direct?.047:.079)*rng.u(.71,1.49);
  for(int j=0;j<spokes;j++){
    auto p=clip(clip(window(),focus,dir(angles[j]+PI/2)),focus,dir(angles[j+1]-PI/2));
    subdivide(p,focus,target,0,rng,parts,true);
  }
  return parts;
}
struct Pose{
  V x={},u=X,v=Z;
  V offset(P p)const{return u*p.x+v*p.z;}
  V world(P p)const{return x+offset(p);}
  V normal()const{return v.cross(u);}
};
struct Slat{
  V a,b;
  V at(double t)const{return a+(b-a)*t;}
};
Slat bars[2][countSteel];
Slat &edge(int id){return bars[tick&1][id];}
Slat &lastEdge(int id){return bars[1-(tick&1)][id];}
double nose,planeSpeed;
// A wide piece cannot thread the 60 mm slot between the twin nose
// tyres. Close that slot in this secondary contact proxy only.
double envelope(V p,double y){
  double d=craft(p,y);
  if(p.z<1.6 && abs(p.x-offsetX)<1.2 && abs(y-p.y-6)<1.2)
    d=min(d,max(abs(p.x-offsetX)-.85,hypot(y-p.y-6,p.z-.64)-.674));
  return d;
}
V gradient(V p,double y){
  constexpr double h=.0005;
  return V{envelope(p+X*h,y)-envelope(p-X*h,y),envelope(p+Y*h,y)-envelope(p-Y*h,y),
       envelope(p+Z*h,y)-envelope(p-Z*h,y)}.unit();
}
struct Fit{
  Pose frame;
  P hot;
  double inPlane,warp;
};
Fit fits[nPanel];
struct Bay{
  int start=-1,who=0;
  double damage=0,energy=0,front=0;
  P impact;
  Pose old;
  V push;
  double tolerance;
};
Bay bays[nPanel];
struct Shard{
  int pane=0,id=0,generation=0,host=-1,crack=-1,detach=-1,released=-1,seed=0;
  double along=0,m2=0,radius=0,area=0,sign=0;
  P center;
  Poly rim;
  Pose pose;
  V w={},vel={},bond={},tangent={},normal={};
  double initial=0,age=0;
  int idle=0;
  bool asleep=false,held=false,alive=true;
  double low(V d,V& arm)const {
    double u=pose.u.dot(d), v=pose.v.dot(d);
    double best=1.e6;
    P pt;
    for(P h:rim){
      double q=h.x*u+h.z*v;
      if(q<best){best=q;pt=h;}
    }
    V n=pose.normal();
    double s=n.dot(d);
    arm=pose.offset(pt)-n*(s<0?-half:half);
    return best-half*abs(s);
  }
};
struct Book{
  int primary=0,children=0,breaks=0,free=0,caps=0,dead=0,retained=0,asleep=0;
  long long floor=0,aircraft=0,steel=0;
  double sum=0,err=0,peak=0,spin=0,enter=0,ground=0,normal=0,prism=0;
} stats;
vector<Shard> shards;
ofstream geometry,states,events,statsFile,taps;
template<class T> void write(ofstream& out,const T &v){
  out.write(reinterpret_cast<const char*>(&v),sizeof(T));
}
void storeV(ofstream& out,V q){for(double a:{q.x,q.y,q.z})write(out,float(a));}
void tap(int code, int body, V x,double impulse){
  if(!full||impulse<.2)return;
  for(double val:{double(tick),double(code),double(body),x.x,x.y,x.z,impulse})write(taps,float(val));
}
int create(const Poly& poly,int pane,int generation,int parent){
  Shard body;
  body.pane=pane;body.id=shards.size();body.generation=generation;
  Measure m(poly);
  if(m.area<1.e-10||poly.size()<3||poly.size()>36||m.inertia<0)
    throw runtime_error("degenerate shard");
  body.center=m.c;body.area=m.area;
  body.m2=max(.000032,m.inertia*.76+thick*thick/12);
  for(auto p:poly){
    body.rim.push_back(p-m.c);
    body.radius=max(body.radius,(p-m.c).length());
  }
  if(full){
    for(int k:{body.id,pane,generation,parent,int(poly.size())})write(geometry,k);
    write(geometry,float(m.area));
    for(auto h:body.rim){write(geometry,float(h.x));write(geometry,float(h.z));}
  }
  shards.push_back(body);
  return body.id;
}
int frameOf(int j){return 90+(j<=60?(j+9)/10:6+(j-60+3)/4);}
void onset(int i,P focus,int who){
  Bay& bay=bays[i];Fit fit=fits[i];
  bay.who=who;bay.start=tick;bay.impact=focus;
  // This is a reduced model: resolve stress release near the seat, not a
  // second impulse into the 320 t aircraft. Variation is material, not timed.
  Rand rng(12539+1073*i);
  bay.front=rng.u(165,315);
  auto polygons=burst(focus,i,who==1);
  int b=i/5,l=i%5;
  double area=0;
  int local=0;
  for(const Poly& poly:polygons){
    int id=create(poly,i,0,-1);
    auto& q=shards[id];
    q.seed=1024*i+local++;
    area+=q.area;
    double dist=(q.center-focus).length();
    q.crack=tick+int(hz*dist/bay.front);
    q.detach=q.crack+int(hz*(.00036+rng.u(0,.011)*sqrt(dist)));
    q.sign=rng.sign();
    q.initial=rng.u(.25,1.26);
    // Bond perimeter teeth to the material segment, not a fixed wall.
    // The gasket can lose grip as the segment strains or changes direction.
    int side=-1;P at;
    for(auto p:poly){
      if(abs(p.x+W)<1.e-6){side=0;at=p;}
      if(abs(p.x-W)<1.e-6){side=1;at=p;}
      if(abs(p.z+H)<1.e-6&&l){side=2;at=p;}
      if(abs(p.z-H)<1.e-6){side=3;at=p;}
    }
    if(side!=-1&&rng.u()<.76 && dist>.13){
      double loc=side<2?(at.z+1.78)*12./3.56:(at.x+1.5)*10./3.;
      q.host=(side<2?(b+side)*60+l*12:540+(b*5+l-3+side)*10)+int(loc);
      q.along=loc-int(loc);
      q.detach+=int(hz*pow(rng.u(),2.13)*(.096+1.17*exp(-q.area*17.)));
      q.held=true;
    }
    if(tick>0){
      q.pose=bay.old;q.pose.x=bay.old.world(q.center);
    }
    stats.primary++;
  }
  stats.sum+=area;
  stats.err=max(stats.err,abs(area-W*H*4));
  events<<i<<','<<tick<<','<<frameOf(tick)<<','<<who<<','<<focus.x<<','<<focus.z<<','
        <<fit.inPlane<<','<<fit.warp<<','<<bay.damage<<','<<polygons.size()<<','<<area<<'\n';
  tap(0,i,fit.frame.world(focus),sqrt(polygons.size())+.28*bay.push.norm());
}
void checkWindow(int i){
  Bay &b=bays[i];
  if(b.start>=0)return;
  Fit fit=fits[i];
  if(!tick){b.old=fit.frame;Rand rng(23001+81*i);b.tolerance=rng.u(.83,1.29);}
  double load=hypot(fit.inPlane/.063,fit.warp/.066)/(strength*b.tolerance);
  // Racking damage follows a filtered deformation measure to avoid an
  // isolated fastener vibration shattering an undisturbed neighbouring bay.
  b.energy+=.236*(load*load-b.energy);
  b.damage=max(b.damage,sqrt(b.energy));
  P h=fit.hot;double D=.017;
  bool hit=false;
  if(envelope(fit.frame.x,nose)<2.95){
    for(int j=0;j<=16;j++)for(int k=0;k<=20;k++){
      P p={W*(j/8.-1),H*(k/10.-1)};
      double d=envelope(fit.frame.world(p),nose);
      if(d<D){D=d;h=p;hit=true;}
    }
  }
  if(hit||(rack&&b.damage>=1.)){
    h.x=clamp(h.x,-W+.088,W-.088);
    h.z=clamp(h.z,-H+.088,H-.088);
    b.push=((fit.frame.world(h)-b.old.world(h))*hz).cap(15.);
    onset(i,h,hit?1:(fit.inPlane/.063>fit.warp/.066?2:3));
  }
}
// Compact voxel lists: each bar enters cells intersecting its padded AABB.
// Only a single lookup per plate, then a point/line closest-distance test.
constexpr int nx=54,ny=48,nz=28;
const V lo{-22,-11,-1};
vector<int> vox[nx*ny*nz];
int address(V x){
  x=(x-lo)*1.2;
  if(x.x<0||x.x>=nx||x.y<0||x.y>=ny||x.z<0||x.z>=nz)return -1;
  return (int(x.x)*ny+int(x.y))*nz+int(x.z);
}
void grid(){
  for(auto& q:vox)q.clear();
  for(int i=0;i<countSteel;i++){
    auto e=edge(i);
    V a=(e.a-lo)*1.2,b=(e.b-lo)*1.2;
    double d=(i<540?.34:.266)*1.2;
    for(int x=max(0,int(min(a.x,b.x)-d));x<=min(nx-1,int(max(a.x,b.x)+d));x++)
      for(int y=max(0,int(min(a.y,b.y)-d));y<=min(ny-1,int(max(a.y,b.y)+d));y++)
        for(int z=max(0,int(min(a.z,b.z)-d));z<=min(nz-1,int(max(a.z,b.z)+d));z++)
          vox[(x*ny+y)*nz+z].push_back(i);
  }
}
double impact(Shard& b,V n,V arm,V wall,double bounce,double mu){
  V rel=b.vel+b.w.cross(arm)-wall;
  double v=n.dot(rel);
  if(v>=0)return 0;
  V r=arm.cross(n);
  double jump=-(1.+bounce)*v/(1.+r.sq()/b.m2);
  V impulse=n*jump;
  V slide=rel-n*v;
  if(slide.sq()>1.e-10){
    V t=slide.unit();
    impulse-=t*min(mu*jump,slide.norm()/(1.+arm.cross(t).sq()/b.m2));
  }
  b.vel+=impulse;b.w+=arm.cross(impulse)/b.m2;
  return -v;
}
void release(Shard& q,const Bay& b, V v){
  Rand rng(129713+q.seed*47);
  double r=(q.center-b.impact).length();
  double scale=q.initial*(.54+1.77*exp(-r*.89));
  if(q.held)scale*=.33;
  V n=q.pose.normal();
  V scatter=(n*(q.sign*1.14)+rng.v()*.54)*scale;
  if(b.who==1)scatter+=n*(3.25*exp(-r*1.03));
  q.vel=(v*.85+b.push*(.12*exp(-r))+scatter).cap(20.);
  q.w=(rng.v()*(scale*2.35/max(.072,q.radius))).cap(49.);
  q.released=tick;
  stats.free++;
}
double surfaceGap(const Shard &q,V& arm){
  double d=envelope(q.pose.x,nose);
  arm={};
  if(d<q.radius*1.6+.074){
    for(auto h:q.rim){
      V r=q.pose.offset(h);
      double t=envelope(q.pose.x+r,nose);
      if(t<d){d=t;arm=r;}
    }
  }
  return d;
}
void bonded(Shard& q){
  const Bay& b=bays[q.pane];
  Pose now=fits[q.pane].frame;
  now.x=now.world(q.center);
  if(q.held && tick>=q.crack){
    auto &bar=edge(q.host);
    V tangent=(bar.b-bar.a).unit();
    if(tick==q.crack){
      q.bond=now.x-bar.at(q.along);
      q.tangent=tangent;q.normal=now.normal();
    }else{
      q.bond=carry(q.bond,q.tangent,tangent);
      now.u=carry(q.pose.u,q.tangent,tangent);
      now.v=carry(q.pose.v,q.tangent,tangent);
      now.x=bar.at(q.along)+q.bond;
      if(tangent.dot(q.tangent)<.995||q.normal.dot(now.normal())<.935)
        q.detach=min(q.detach,tick);
      q.tangent=tangent;
    }
  }
  V v=(now.x-q.pose.x)*hz;
  q.pose=now;
  V arm;
  if(tick>=q.detach||surfaceGap(q,arm)<.024||now.x.z<q.radius+.01)release(q,b,v);
}
void resolveBirth(Shard& q){
  // A chord outside a convex obstacle at its old endpoints may be inside
  // at a newly created endpoint. Correct the pose before publishing it.
  for(int j=0;j<12;j++){
    V r,g;
    double gap=surfaceGap(q,r);
    if(gap>.003)return;
    V n=gradient(q.pose.x+r,nose);
    double floor=q.pose.x.z+q.low(Z,g)-.003;
    V push=n;
    if(n.z<0&&-n.z*(.007-gap)>floor){
      push.z=0;
      if(push.sq()<.02)push=Y;
      push=push.unit();
    }
    q.pose.x+=push*min(.12,(.007-gap)/max(.136,push.dot(n)));
  }
}
void chip(int id,V n,double strike){
  // Partition the actual polygon, not an independent debris emitter. Children
  // inherit the moving plate's velocity field plus a zero-mean dispersal.
  auto old=shards[id];
  Rand rng(9836471+old.seed*131);
  double target=old.area/rng.u(2.07,5.04);
  vector<Poly> parts;
  subdivide(old.rim,{},target,0,rng,parts,false);
  if(parts.size()<2)return;
  // A small spall peels from an actual child corner. Subtract the same area
  // from that child; do not generate glass from a massless particle emitter.
  if(strike>5.5 && rng.u()<.51){
    int j=rng.gen()%parts.size();
    auto& p=parts[j];
    P v=p[rng.gen()%p.size()];
    P n=v-Measure(p).c;
    if(n.length()>.026){
      n=n*(1/n.length());
      P d=v-n*rng.u(.007,.026);
      Poly flake=clip(p,d,n),rest=clip(p,d,n*(-1));
      double size=Measure(flake).area;
      if(size>.000045&&size<.00087&&Measure(rest).area>.00029){
        parts[j]=rest;
        parts.push_back(flake);
      }
    }
  }
  double a=0;
  V balance={};
  int first=shards.size();
  for(auto &poly:parts){
    auto& q=shards[create(poly,old.pane,1,id)];
    q.seed=old.seed*32+q.id-first+1;
    q.pose=old.pose;
    q.pose.x=old.pose.world(q.center);
    resolveBirth(q);
    q.w=(old.w+rng.v()*min(36.,2.55/max(.046,q.radius))).cap(65.);
    q.vel=old.vel+old.w.cross(old.pose.offset(q.center))
       +(rng.v()+n*rng.u(-.65,.65))*(min(4.5,strike)*(q.area<.00087?.86:.31));
    balance+=q.vel*q.area;
    a+=q.area;
    q.crack=q.detach=q.released=tick;
    stats.children++;
  }
  balance=old.vel-balance/a;
  for(int j=first;j<(int)shards.size();j++)shards[j].vel+=balance;
  stats.err=max(stats.err,abs(a-old.area));
  shards[id].alive=false;stats.dead++;stats.breaks++;
}
void integrate(int id){
  Shard &q=shards[id];
  if(!q.alive)return;
  if(q.released<0){bonded(q);if(q.released<0)return;}
  // Sleeping shards can be hit again by the wheels, the nose or a moving post.
  V& x=q.pose.x;
  int cell=address(x);
  if(q.asleep && (cell<0||vox[cell].empty())&&envelope(x,nose)>q.radius*1.6+.074)return;
  V face=q.pose.normal();
  double a=nose-x.y,dx=x.x-offsetX;
  double wind=span((6.+a)*.2)*span(1.35-abs(dx)/9.)*span(1.85-x.z/7.6);
  V air=V{2.1*tanh(dx*.75),4.6,.58}*wind;
  V delta=air-q.vel;
  double drag=.024*abs(face.dot(delta))+.003*delta.norm();
  q.vel+=(delta*drag-Z*G)*dt;
  q.w=q.w*(1.-dt*(.6+.055*delta.norm()));
  x+=q.vel*dt;
  double spin=q.w.norm();
  if(spin>.0001){
    V axis=q.w/spin;
    // The rod helper roll() expects a transverse director. These shards
    // have arbitrary 3-D spin, so retain the component along the axis.
    auto advance=[&](V u){return roll(u,axis,spin*dt)+axis*(axis.dot(u)*(1-cos(spin*dt)));};
    q.pose.u=advance(q.pose.u);
    q.pose.v=advance(q.pose.v);
  }
  double best=0;V hit={};
  bool touched=false;
  V arm0;
  double body=surfaceGap(q,arm0);
  if(body<.013){
    V n=gradient(x+arm0,nose);
    double depth=.013-body;
    if(n.sq()>.9){
      x+=n*min(.24,depth+.0004);
      stats.enter=max(stats.enter,depth);
      double s=impact(q,n,arm0*.74,{0,planeSpeed,0},.26,.205);
      if(s>best){best=s;hit=n;}
      if(s>1.3)tap(1,id,x,s*q.area*areal);
      stats.aircraft++;touched=true;
    }
  }
  if(collideSteel&&cell>=0){
    double dep=0;V arm,normal0,host;
    for(int e:vox[cell]){
      auto& bar=edge(e);
      V d=bar.b-bar.a;
      double f=span((x-bar.a).dot(d)/d.sq());
      V h=x-bar.at(f);
      double r=e<540?.126:.074;
      if(h.sq()>square(r+min(.18,q.radius)))continue;
      double dist=h.norm();
      if(dist<1.e-7)continue;
      V n=h/dist,u;
      double far=max(-.162,q.low(n,u));
      if(r-dist-far>dep){
        dep=r-dist-far;arm=u;
        normal0=n;host=((bar.at(f)-lastEdge(e).at(f))*hz).cap(29.);
      }
    }
    if(dep>0){
      double rate=impact(q,normal0,arm*.73,host,.175,.245);
      x+=normal0*min(.048,.63*dep);
      if(rate>best){best=rate;hit=normal0;}
      stats.steel++;
      if(rate>1.2)touched=true;
      if(rate>2.65)tap(2,id,x,rate*q.area*areal);
    }
  }
  if(x.z<q.radius+.033){
    V arm;
    double floor=.003+half*.02*(q.seed%17);
    double dep=floor-x.z-q.low(Z,arm);
    if(dep>=0){
      x.z+=dep;
      double s=impact(q,Z,arm,{},.19,.47);
      if(s>best){best=s;hit=Z;}
      stats.floor++;
      if(s>1.36)tap(3,id,x,s*q.area*areal);
      q.w=q.w*.851;
      q.vel=q.vel*.967;
      if(!touched&&abs(q.vel.z)<.72)q.idle++;
      else q.idle=0;
      // Model unresolved contact across a finite patch: bleed rocking energy.
      if(q.idle>14){
        V nn=q.pose.normal();
        V target=nn.z>0?Z:Z*(-1.);
        V t=(nn*.79+target*.21).unit();
        q.pose.u=carry(q.pose.u,nn,t);
        q.pose.v=carry(q.pose.v,nn,t);
        x.z=floor-q.low(Z,arm);
        q.vel.z=0;
        q.vel=q.vel*.94;q.w=q.w*.49;
        if(q.idle>40&&q.vel.sq()<.0007&&!touched){
          q.w=q.vel={};q.asleep=true;
          x.z=floor-q.low(Z,arm);
        }
      }
    }
  }
  // Re-evaluate the *whole rim* after bar and floor impulses. A point
  // squeezed between a wheel and the apron has to leave sideways.
  if(touched||body<.19){
    for(int k=0;k<6;k++){
      V arm;
      double h=surfaceGap(q,arm);
      if(h>=.008)break;
      V n=gradient(x+arm,nose);
      if(n.sq()<.95)break;
      V f;
      double clearance=x.z+q.low(Z,f)-.003;
      V push=n;
      if(n.z<0&&-n.z*(.009-h)>clearance){
         push.z=0;
         if(push.sq()<.0064)push=Y;
         push=push.unit();
      }
      x+=push*min(.17,(.009-h)/max(.14,push.dot(n)));
      if(k==0){
        double s=impact(q,push,arm*.61,{0,planeSpeed,0},.035,.13);
        if(s>best){best=s;hit=push;}
        touched=true;
      }
    }
  }
  if(touched){q.asleep=false;resolveBirth(q);}
  if(q.vel.sq()>square(39.)||q.w.sq()>square(84.)){
    q.vel=q.vel.cap(39.);q.w=q.w.cap(84.);stats.caps++;
  }
  stats.peak=max(stats.peak,q.vel.norm());
  stats.spin=max(stats.spin,q.w.norm());
  if(secondary && q.generation==0 && q.area>.0088 && best>4.5 &&
       (best*best*q.area)>.65 && tick>q.released)
    chip(id,hit,best);
}
void record(ofstream& out,int id,int state,Pose p){
  if(!full)return;
  for(int j:{tick,id,state})write(out,j);
  storeV(out,p.x);storeV(out,p.u);storeV(out,p.v);
}
void snapshot(){
  double area=0;
  for(int i=0;i<nPanel;i++)if(bays[i].start<0){
    record(states,-i-1,0,fits[i].frame);area+=4*W*H;
  }
  for(const auto& q:shards)if(q.alive){
    area+=q.area;
    int state=q.released>=0?(q.asleep?4:3):(tick<q.crack?0:1);
    record(states,q.id,state,q.pose);
    auto& p=q.pose;
    stats.normal=max(stats.normal,abs(p.u.dot(p.v))+abs(p.v.norm()-1)+abs(p.u.norm()-1));
    double minZ=p.x.z;
    for(auto h:q.rim)minZ=min(minZ,p.world(h).z);
    stats.ground=max(stats.ground,half*abs(p.normal().z)-minZ);
    if(envelope(p.x,nose)<q.radius+.07){
      for(auto h:q.rim)stats.prism=max(stats.prism,-envelope(p.world(h),nose));
    }
  }
  stats.err=max(stats.err,abs(area-nPanel*4*W*H));
}
int main(int argc,char **argv){
  if(argc!=4)return 2;
  string path=argv[1],mode=argv[2]; offsetX=.44;
  macro=atoi(argv[3])!=0;
  if(mode=="direct"){rack=false;full=false;}
  else if(mode=="primary"){secondary=false;full=false;}
  else if(mode=="bare"){collideSteel=false;full=false;}
  else if(mode!="full")return 2;
  ifstream input(path+".scene",ios::binary);
  geometry.open(path+".poly",ios::binary);
  states.open(path+".pose",ios::binary);
  taps.open(path+".hits",ios::binary);
  events.open(path+".events");statsFile.open(path+".metrics");
  events<<"pane,tick,frame,cause,seed_x,seed_z,shear_m,warp_m,index,primary,area_m2\n";
  auto get=[&](){float a=0;input.read((char*)&a,sizeof(a));return double(a);};
  auto readV=[&](){return V{get(),get(),get()};};
  shards.reserve(42000);
  for(tick=0;tick<=tickEnd;tick++){
    nose=get();planeSpeed=get();
    for(auto& f:fits){
      f.frame={readV(),readV(),readV()};
      f.hot={get(),get()};f.inPlane=get();f.warp=get();
    }
    for(int i=0;i<countSteel;i++)edge(i)={readV(),readV()};
    if(!input)throw runtime_error("incomplete boundary cache");
    for(int i=0;i<nPanel;i++)checkWindow(i);
    if(!shards.empty()){
      if(collideSteel)grid();
      int stop=shards.size();
      for(int j=0;j<stop;j++)integrate(j);
    }
    if((tick<=60?(tick%10==0):(tick%4==0))||(macro&&tick>=40&&tick<=279))snapshot();
    for(int i=0;i<nPanel;i++)bays[i].old=fits[i].frame;
  }
  if(input.peek()!=EOF||!geometry||!states||!events||!taps)throw runtime_error("I/O failure");
  for(auto &q:shards)if(q.alive){
    stats.retained+=q.released<0;
    stats.asleep+=q.asleep;
  }
  statsFile.precision(12);
  statsFile<<stats.primary<<' '<<stats.children<<' '<<stats.breaks<<' '<<stats.free<<' '
    <<stats.retained<<' '<<stats.asleep<<' '<<stats.caps<<' '<<stats.floor<<' '
    <<stats.aircraft<<' '<<stats.steel<<' '<<stats.err<<' '<<stats.peak<<' '<<stats.spin
    <<' '<<stats.enter<<' '<<stats.ground<<' '<<stats.normal<<' '<<stats.prism<<"\n";
  cerr<<"primary "<<stats.primary<<", secondary "<<stats.children<<", asleep "<<stats.asleep<<", area drift "<<stats.err<<" m^2, max aircraft depth at sampled rim: "<<stats.prism<<" m\n";
  return stats.err>1.e-6||stats.normal>.00004?3:0;
}
