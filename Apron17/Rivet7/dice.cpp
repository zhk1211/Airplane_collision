// Rivet 7 | discrete, weighted glass granules. This is not a continuum
// fracture solve. A short-lived network models interlock after dicing.
// Keep the original steel, SVD, failure clocks and aircraft/steel fields.
#define main legacy_plate_trial
#include "aft.cpp"
#undef main

namespace dice {
constexpr int cols=46,rows=56,per=cols*rows,N=per*nPanel;
constexpr double sx=2*W/cols,sz=2*H/rows, qstep=4000;
struct Tiny {
  P c;
  V pos,vel,held,seatAxis,bias;
  double area=0,diam=0,spin=0,turn=0,weight=0,grip=0,rest=0,anchor=0;
  int loose=-1,delay=0,post=-1,jam=0,lastTap=-30;
  bool packed=false,parked=false;
};
struct Link {
  int i,j;
  double dist,limit;
  int lifetime;
  bool ok=true;
};
struct BayState {
  int birth=-1,kind=0;
  P seed;
  V punch;
  double speed=0;
  vector<Link> bonds;
};
vector<Tiny> grains(N);
array<BayState,40> panel;
struct Ledger {
  long long locks=0,strained=0,expired=0,aircraft=0,post=0,floor=0,unseated=0,caps=0,reactivated=0,impacted=0,detached=0;
  int below=0,touched=0,cut=0;
  double peak=0,maxError=0,depth=0,clearance=100,ground=100;
} L;
ofstream table,frames,timing;
bool bondedMode=true;
double seatScale=1;

double patch(P p,int g){
  // One continuous, non-axis-aligned field per panel. A mechanical wave has
  // a spatial scale; neighbouring packets don't receive independent blasts.
  double x=p.x,z=p.z;
  return (.51*sin(5.73*x+3.26*z+2.6*g)*cos(4.64*z-1.81*x+g)
         +.29*sin(12.1*z-8.15*x+5.8*g)+.20*cos(22.2*x+18.6*z-2.4*g));
}
void partition(int g){
  Rand rng(281931+g*5121);
  int start=g*per;
  vector<P> site(per);
  for(int z=0;z<rows;z++)for(int x=0;x<cols;x++)
    site[z*cols+x]={-W+sx*(x+.5+rng.u(-.396,.396)),-H+sz*(z+.5+rng.u(-.396,.396))};
  double a=0;
  auto &bay=panel[g];
  for(int iz=0;iz<rows;iz++)for(int ix=0;ix<cols;ix++){
    int i=iz*cols+ix;auto &q=grains[start+i];
    P k=site[i];
    Poly poly={{max(-W,k.x-1.61*sx),max(-H,k.z-1.61*sz)},
               {min(W,k.x+1.61*sx),max(-H,k.z-1.61*sz)},
               {min(W,k.x+1.61*sx),min(H,k.z+1.61*sz)},
               {max(-W,k.x-1.61*sx),min(H,k.z+1.61*sz)}};
    for(int z=max(iz-3,0);z<=min(iz+3,rows-1);z++)for(int x=max(ix-3,0);x<=min(ix+3,cols-1);x++){
      int j=z*cols+x;
      if(i==j)continue;
      P d=site[j]-k;
      if(d.dot(d)<.027)poly=clip(poly,k+d*.5,d*(-1));
    }
    Measure m(poly);
    if(!(m.area>.0002&&m.area<.011&&poly.size()>=3&&poly.size()<=16))throw runtime_error("Bad control volume");
    // These are quadrature areas, NOT 60-mm visible shards. Each point is
    // one weighted sample from a packet of glass dice. A small fraction of
    // grains remain interlocked in larger, roughly equiaxed aggregates.
    q.c=m.c;q.area=m.area;
    a+=m.area;
    q.diam=clamp(.0117*exp(rng.u(-.62,.54)),.0064,.020);
    if(rng.u()<.088)q.diam=rng.u(.020,.037);
    if(rng.u()<.016)q.diam=rng.u(.037,.055);
    q.diam=min(q.diam,.785*sqrt(q.area));
    q.weight=q.area/((q.diam*.83)*(q.diam*.83));
    q.rest=.0052+.56*q.diam;
    for(double v:{q.c.x,q.c.z,q.area,q.diam,q.weight})write(table,float(v));
    write(table,int(poly.size()));
    for(P p:poly){write(table,float(p.x-m.c.x));write(table,float(p.z-m.c.z));}
    if(!bondedMode)continue;
    // Near-neighbour ties, weighted symmetrically below. No resampling over time.
    for(int j:{ix?i-1:-1,iz?i-cols:-1,iz&&ix?i-cols-1:-1}){
      if(j<0)continue;
      double len=(q.c-grains[start+j].c).length();
      if(len<.087){
        auto f=patch(q.c,17+g);
        double tough=clamp(.57+.57*f,.04,1.);
        bay.bonds.push_back({start+i,start+j,len,.002+rng.u(.001,.007)*tough,
                              int(5+29*tough+rng.u(1,6)),true});
        ++L.locks;
      }
    }
  }
  L.maxError=max(L.maxError,abs(a-4*W*H));
}

void nucleate(int g){
  auto &bay=panel[g];Fit f=fits[g];
  int col=g/5,level=g%5;
  Rand rng(70331+g*8359);
  bay.punch=((f.frame.world(bay.seed)-bays[g].old.world(bay.seed))*hz).cap(14.);
  bay.speed=rng.u(1390,1580);
  tap(0,g,f.frame.world(bay.seed),15.7+.25*bay.punch.norm());
  bool direct=bay.kind==1;
  for(int i=g*per;i<(g+1)*per;i++){
    Tiny& q=grains[i];
    double r=(q.c-bay.seed).length();
    double field=patch(q.c,g);
    double xx=W-abs(q.c.x),zz=H-abs(q.c.z);
    double margin=min(xx,zz);
    // Crack and loss of engagement are different. Crack arrival is usually
    // sub-tick at 300 Hz; the moving opening / granular front is slower.
    double unload=(r/(direct?34.:20.)+.010)*(1.+field*.48+rng.u(-.06,.06));
    double rim=exp(-margin/.159);
    double tack=.085*rim*(.8+patch(q.c,27+g))+.008;
    q.delay=int(ceil(hz*(r/bay.speed+seatScale*(unload+tack))));
    q.pos=bays[g].old.world(q.c);
    if(margin<.105 && (level||q.c.z>0||xx<zz)){
      int side=xx<zz?(q.c.x<0?0:1):(q.c.z<0?2:3);
      double t=side<2?(q.c.z+1.78)*12./3.56:(q.c.x+1.5)*10./3.;
      q.post=(side<2?(col+side)*60+level*12:540+(col*5+level-3+side)*10)+int(t);
      q.anchor=t-int(t);
      auto e=edge(q.post);
      q.seatAxis=(e.b-e.a).unit();
      q.held=f.frame.world(q.c)-e.at(q.anchor);
      q.delay+=int(hz*seatScale*rng.u(.001,.32)*rim*(.96+field*.62));
    }
    q.grip=min(.35,max(.025,rng.u(.08,.17)+.06*field));
    double near=exp(-1.14*r);
    V n=f.frame.normal();
    double amp=(.23+1.55*near)*rng.u(.67,1.20);
    V radial=f.frame.offset((q.c-bay.seed)*(1./max(.087,r)));
    q.bias=n*((direct?2.36:.36)*near+.81*field)+radial*(.76*near)+
           (rng.v()*.51+n*rng.u(-.77,.77))*amp+
           f.frame.u*(.53*patch(q.c,g+16))+Z*(.32*patch(q.c,23+g));
    if(q.post>=0)q.bias=q.bias*.49;
    q.spin=rng.sign()*rng.u(5.,39.)*(1.+near);
  }
}
void freeSeat(int i){
  auto& q=grains[i];auto &b=panel[i/per];
  Pose pose=fits[i/per].frame;
  V p=pose.world(q.c);
  bool risk=false;
  if(q.post>=0){
    auto e=edge(q.post);V t=(e.b-e.a).unit();
    V fixed=e.at(q.anchor)+carry(q.held,q.seatAxis,t);
    risk=(fixed-p).norm()>q.grip||q.seatAxis.dot(t)<.961;
    if(!risk)p=fixed;
    else p=q.pos; // never teleport a torn packet to its old glass plane
  }
  V speed=((p-q.pos)*hz).cap(15.);
  q.pos=p;
  if(tick-b.birth>=q.delay || envelope(p,nose)<q.rest+.016 || risk || p.z<q.rest+.012){
    q.loose=tick;
    q.vel=(speed*.78+q.bias+b.punch*(.105*exp(-(q.c-b.seed).length()))).cap(17.);
    if(risk)L.unseated++;
    ++L.detached;
    write(timing,i);write(timing,tick);
  }else q.vel=speed;
}
void couples(BayState& b){
  for(auto& e:b.bonds){
    if(!e.ok)continue;
    auto& q=grains[e.i];auto& r=grains[e.j];
    if(q.loose<0&&r.loose<0)continue;
    int since=tick-(q.loose<0?r.loose:r.loose<0?q.loose:min(q.loose,r.loose));
    if(since>=e.lifetime){e.ok=false;++L.expired;continue;}
    V d=r.pos-q.pos;
    double a=d.norm();
    double delta=a-e.dist;
    if(abs(delta)>e.limit || a<1.e-8){e.ok=false;++L.strained;continue;}
    // Dissipative normal springs and weak tangential dashpot between
    // interlocking packets. Equal-opposite J for free-free pairs. If one
    // side is seated, its reaction is not returned to the steel solve.
    V n=d/a,dv=r.vel-q.vel;
    V change=n*(delta*38.+.081*n.dot(dv))+dv*.046;
    if(q.loose>=0)q.vel+=change*(r.area/(q.area+r.area));
    if(r.loose>=0)r.vel-=change*(q.area/(q.area+r.area));
  }
}
void strike(Tiny& q,int id,int kind,V n,V target,double restitution,double mu){
  V diff=q.vel-target;
  double s=-diff.dot(n);
  if(s<=0)return;
  V sideways=diff+n*s;
  double J=(1.+restitution)*s;
  q.vel+=n*J-sideways.cap(J*mu);
  q.spin=clamp(q.spin*.54+clamp(sideways.dot({.33,.87,.42})*3.7,-22.,22.)+sin(id*2.45)*s*3.,-102.,102.);
  if(s>1.65&&tick>q.lastTap+4){
    tap(kind,id,q.pos,J*q.area*areal);q.lastTap=tick;
  }
  if(s>2.2)L.impacted++;
  if(q.parked && s>.07){q.parked=false;q.jam=0;++L.reactivated;}
}
void fly(int id){
  auto &q=grains[id];V &p=q.pos;
  int c=address(p);
  if(q.parked && (c<0||vox[c].empty())&&envelope(p,nose)>q.rest+.06)return;
  double a=nose-p.y,dx=p.x-offsetX;
  double wind=span((5.+a)*.23)*span(1.45-abs(dx)/8.)*span(1.8-p.z/7.6);
  V air=V{2.28*tanh(dx*.64),3.83,.34}*wind*span(p.z*5);
  V rel=air-q.vel;
  // Area-to-mass drag for approximately equiaxed individual fragments;
  // the packet's statistical mass must not affect its free-flight path.
  q.vel+=(rel*(rel.norm()*.000228/max(.0065,q.diam)*(.85+.25*abs(cos(q.turn))))-Z*G)*dt;
  q.spin*=.9984;q.turn+=dt*q.spin;
  p+=q.vel*dt;
  bool hit=false;
  if(c>=0){
    double dep=0;V n{},wall{};
    for(int j:vox[c]){
      auto e=edge(j);V d=e.b-e.a;
      double t=span((p-e.a).dot(d)/max(1.e-9,d.sq()));
      V diff=p-e.at(t);
      double radius=(j<540?.116:.069)+q.rest;
      if(diff.sq()>=radius*radius||diff.sq()<1.e-12)continue;
      double len=diff.norm();
      if(radius-len>dep){
        dep=radius-len;n=diff/len;
        wall=((e.at(t)-lastEdge(j).at(t))*hz).cap(24.);
      }
    }
    if(dep>0){
      strike(q,id,2,n,wall,.153,.228);
      p+=n*min(.039,dep*.91);++L.post;hit=true;
    }
  }
  // Resolve the moving aircraft and floor together. Use a radial buffer
  // for the off-centre micro-geometry, including its half-thickness.
  for(int k=0;k<8;k++){
    if(p.z<q.rest+.002){
      p.z=q.rest+.002;
      strike(q,id,3,Z,{},.137,.41);++L.floor;
      q.vel=q.vel*.907;q.spin*=.774;
      if(!hit&&q.vel.sq()<.028)q.jam++;
      if(q.jam>=6){q.vel={};q.spin=0;q.parked=true;}
    }else if(!k)q.jam=0;
    double d=envelope(p,nose);
    if(d>q.rest+.004)break;
    V n=gradient(p,nose);
    if(n.sq()<.5)n=Y;
    double dep=q.rest+.006-d;
    if(n.z<0&&p.z+n.z*dep<q.rest+.002){
      n.z=0;if(n.sq()<.012)n=Y;
      n=n.unit();
    }
    p+=n*min(.115,dep);
    strike(q,id,1,n,{0,planeSpeed,0},.159,.234);
    ++L.aircraft;hit=true;
  }
  if(q.parked&&hit&&(q.vel.sq()>.027||p.z>q.rest+.01)){
    q.parked=false;q.jam=0;++L.reactivated;
  }
  if(q.vel.sq()>square(31.)){q.vel=q.vel.cap(31.);++L.caps;}
  L.peak=max(L.peak,q.vel.norm());
}
void expose(int last){
  for(int k=0;k<last;k++){
    auto &q=grains[k];
    if(panel[k/per].birth>tick)continue;
    double h=envelope(q.pos,nose)-q.rest;
    L.clearance=min(L.clearance,h);L.ground=min(L.ground,q.pos.z-q.rest);
    if(h<-.0001){++L.touched;L.depth=max(L.depth,-h);}
    if(q.pos.z<q.rest-.0001)++L.below;
    for(double x:{q.pos.x,q.pos.y,q.pos.z})write(frames,int32_t(lround(x*qstep)));
    int a=int(lround(q.turn*(256./(2*PI))));
    write(frames,uint8_t(a&255));
    write(frames,uint8_t(q.loose<0?1:q.parked?4:3));
  }
}
int simulate(string path,bool sampleBoth){
  offsetX=.44;
  ifstream input(path+".scene",ios::binary);
  ifstream triggers(path+".triggers");
  for(int i=0;i<40;i++){
    int g,t,c;double x,z;
    if(!(triggers>>g>>t>>c>>x>>z)||g<0||g>=40||panel[g].birth!=-1||t<1||t>992)return 4;
    auto& b=panel[g];b.birth=t;b.kind=c;b.seed=P{x,z};
  }
  taps.open(path+".hits",ios::binary);
  table.open(path+".cells",ios::binary);
  frames.open(path+".bins",ios::binary);
  timing.open(path+".release",ios::binary);
  for(int g=0;g<40;g++)partition(g);
  auto get=[&](){float a=0;input.read((char*)&a,sizeof(a));return double(a);};
  auto point=[&](){return V{get(),get(),get()};};
  for(tick=0;tick<=tickEnd;tick++){
    nose=get();planeSpeed=get();
    for(auto &f:fits){f.frame={point(),point(),point()};f.hot={get(),get()};f.inPlane=get();f.warp=get();}
    for(int i=0;i<countSteel;i++)edge(i)={point(),point()};
    if(!input)throw runtime_error("Missing boundary sample");
    int active=0;
    for(int g=0;g<40;g++)if(tick>=panel[g].birth){
      if(tick==panel[g].birth)nucleate(g);
      for(int i=g*per;i<(g+1)*per;i++)if(grains[i].loose<0)freeSeat(i);
      if(bondedMode&&tick-panel[g].birth<240)couples(panel[g]);
      active=g+1;
    }
    if(active){
      grid();
      for(int g=0;g<active;g++)if(tick>=panel[g].birth)
        for(int i=g*per;i<(g+1)*per;i++)if(grains[i].loose>=0)fly(i);
    }
    if((tick<=60?tick%10==0:tick%4==0)||(sampleBoth&&tick>=40&&tick<=279))expose(active*per);
    for(int i=0;i<40;i++)bays[i].old=fits[i].frame;
  }
  frames.flush();taps.flush();table.flush();timing.flush();
  if(!frames||!taps||!table||!timing||input.peek()!=EOF)return 5;
  ofstream log(path+".metrics");
  log.precision(14);
  log<<per<<' '<<N<<' '<<L.locks<<' '<<L.strained<<' '<<L.expired<<' '<<L.unseated<<' '
     <<L.aircraft<<' '<<L.post<<' '<<L.floor<<' '<<L.caps<<' '<<L.impacted<<' '<<L.reactivated<<' '
     <<L.detached<<' '<<L.touched<<' '<<L.below<<' '<<L.clearance<<' '<<L.depth<<' '<<L.ground<<' '
     <<L.peak<<' '<<L.maxError<<'\n';
  cerr<<"Packets "<<N<<", released "<<L.detached<<", cell area err "<<L.maxError<<", intrusion "
      <<L.depth<<" n="<<L.touched<<", floor "<<L.ground<<", peak "<<L.peak<<" m/s\n";
  return L.maxError>1.e-6||L.below||L.detached!=N?3:0;
}
}
int main(int argc,char**argv){
  if(argc!=5)return 2;
  dice::bondedMode=atoi(argv[3])!=0;
  dice::seatScale=atof(argv[4]);
  return dice::simulate(argv[1],atoi(argv[2])!=0);
}
