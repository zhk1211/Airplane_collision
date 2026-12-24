// Rivet 8 / bonded tempered glass. Reuse the aircraft SDF, steel broad
// phase and input/clock primitives of the verified Rivet 7 contact replay.
#define main r7_legacy_main
#include "aft.cpp"
#undef main
#include "tessellate.hpp"
#include "treads.hpp"
#include "intake.hpp"
#include "duct.hpp"
#include "breeze.hpp"
#include <iomanip>
#include <sstream>
namespace frost {
inline double infill_envelope(V p,double y){
    double old=::envelope(p,y);
    if(intake::enabled)old=intake::zone(p,y,old);
    if(duct::enabled)old=duct::channel(p,y,old);
    return tread::enabled?tread::zone(p,y,old):old;
}
inline V infill_gradient(V p,double y){
    if(!tread::enabled&&!intake::enabled)return ::gradient(p,y);
    constexpr double h=.0005;
    return V{infill_envelope(p+X*h,y)-infill_envelope(p-X*h,y),infill_envelope(p+Y*h,y)-infill_envelope(p-Y*h,y),
             infill_envelope(p+Z*h,y)-infill_envelope(p-Z*h,y)}.unit();
}
struct Field{
    Pose f;
    double m[12]={};
    Pose tangent(P p)const {
        double x=p.x,z=p.z;
        double h=m[0]+x*m[1]+z*m[2]+x*z*m[3]+.5*x*x*m[4]+.5*z*z*m[5]+
                  (x*x-.49)*z*m[6]+(z*z-.73)*x*m[7];
        double du=m[1]+z*m[3]+x*m[4]+2*x*z*m[6]+(z*z-.73)*m[7];
        double dv=m[2]+x*m[3]+z*m[5]+(x*x-.49)*m[6]+2*x*z*m[7];
        V n=f.normal(),n2=(n-f.u*du-f.v*dv).unit();
        return {f.world(p)+n*h,carry(f.u,n,n2).unit(),carry(f.v,n,n2).unit()};
    }
} now[nPanel],before[nPanel];
struct Sheet{
    int first=-1, cause=0;
    P seed;
    double level=0,threshold=1;
    double lastVol=0;
} sheet[nPanel];

struct Frag {
    int id=-1,pane=0,level=0,parent=-1;
    P c;
    double area=0,rad=0,inv=0,iu=0,iv=0,ix=0,in=0;
    Poly boundary, nodes;
    vector<int> children;
    // Runtime:
    Pose p;
    V v,w;
    double damage=0,tough=1,best=0;
    int wake=-1,rest=0,hitKind=0;
    bool alive=false,sleep=false;
    bool swallowed=false, struck=false, escaped=false;
    bool cleared=false;
    int foil=-300;
    V hit,axis;
    int joined=0;
    V tensor(V a)const{ // inverse inertia in global frame
        double u=p.u.dot(a),z=p.v.dot(a);
        V n=p.normal();
        return p.u*(iu*u+ix*z)+p.v*(ix*u+iv*z)+n*(in*n.dot(a));
    }
    V inertia(V a)const{
        double u=p.u.dot(a),z=p.v.dot(a);
        V n=p.normal();
        return (p.u*(iv*u-ix*z)+p.v*(iu*z-ix*u))/(iu*iv-ix*ix)+n*(n.dot(a)/in);
    }
    void apply(V arm,V impulse){ v+=impulse*inv; w+=tensor(arm.cross(impulse)); }
    double weight(V arm,V n)const{V r=arm.cross(n);return inv+r.dot(tensor(r));}
    V vel(V arm)const{return v+w.cross(arm);}
    V arm(P s)const{return p.offset(s-c);}
    V low(V d)const {
        double u=p.u.dot(d),z=p.v.dot(d),a=1.e6;
        P at;
        for(P q:boundary){double s=q.x*u+q.z*z;if(s<a){a=s;at=q;}}
        V n=p.normal();
        return p.offset(at)+n*(n.dot(d)<0?half:-half);
    }
};
struct Joint{
    int a,b;                 // b < 0: gasket on a moving beam, or concrete sill
    P at;                    // common material point
    V offset,dir;            // installed gap in a parallel-transported frame
    double len=0, damage=0, grip=1, place=0;
    bool alive=true;
    int host=-1;
};
vector<Frag> bodies;
vector<Joint> links;
vector<int> active;
ofstream topo,parts,measure,steps,cracks;
ofstream shafts;
bool linkOn=true, canChip=true, splitLoose=true, rigidTest=false;
double seatScale=1,lawScale=1;
struct Tests{
    int root=0,children=0,splits=0,air=0,ground=0,metal=0;
    int links=0,seats=0,tears=0,peels=0,caps=0,loose=0;
    double areaError=0,spin=0,speed=0,drift=0,depth=0,groundDepth=0,lin=0,ang=0,peakStep=0;
    int wedge=0,unresolved=0;
    double retreat=0;
    int captured=0, fan=0, released=0, firstIn=-1, firstFan=-1;
    double captureArea=0.,fanArea=0.,releasedArea=0.,earlyArea=0.,beforeIgnition=0.;
    double viaNozzle=0.;int lastCut=0;
} check;
#include "mutual.hpp"

int makePart(Tiling& tiling,const vector<int>& items,int level,int parent,Rand& r){
    Frag f;f.id=int(bodies.size());f.pane=tiling.pane;f.parent=parent;f.level=level;
    for(int k:items){
        Cell& t=tiling.tiles[k];
        t.group[level]=f.id;
        f.area+=t.area;f.c=f.c+t.centroid*t.area;
    }
    f.c=f.c*(1./f.area);
    double xx=0,xz=0,zz=0;
    Poly outline;
    vector<int> samples;
    for(int k:items){
        for(int id:tiling.tiles[k].vertex)samples.push_back(id);
        const auto& t=tiling.tiles[k];
        P a=t.poly.back()-f.c;
        for(P s:t.poly){
            P b=s-f.c;
            double m=a.cross(b)/12;
            xx+=m*(a.x*a.x+a.x*b.x+b.x*b.x);
            zz+=m*(a.z*a.z+a.z*b.z+b.z*b.z);
            xz+=.5*m*(2*a.x*a.z+a.x*b.z+a.z*b.x+2*b.x*b.z);
            a=b;
        }
        for(size_t j=0;j<t.poly.size();j++){
            int next=t.neighbour[j];
            if(next>=0&&tiling.tiles[next].group[level]==f.id)continue;
            outline.push_back(t.poly[j]-f.c);
            outline.push_back(t.poly[(j+1)%t.poly.size()]-f.c);
        }
    }
    f.boundary=hull(std::move(outline));
    sort(samples.begin(),samples.end());
    samples.erase(unique(samples.begin(),samples.end()),samples.end());
    f.nodes.reserve(samples.size());
    for(int vertex:samples)f.nodes.push_back(tiling.UV[vertex]-f.c);
    for(P h:f.boundary)f.rad=max(f.rad,h.length());
    double yy=f.area*thick*thick/12, A=(zz+yy)*areal,B=(xx+yy)*areal,C=xz*areal;
    double det=A*B-C*C;
    f.iu=B/det;f.iv=A/det;f.ix=C/det;f.in=1./((xx+zz)*areal);
    f.inv=1./(f.area*areal);
    if(!(det>0 && f.in>0 && f.rad>0))throw runtime_error("Bad inertia");
    f.tough=exp(r.u(-.73,.69))*(level==0?1.09:1.63);
    int id=f.id;
    for(int v:{f.pane,level,parent})write(parts,v);
    for(double d:{f.c.x,f.c.z,f.area,f.rad})write(parts,float(d));
    bodies.push_back(std::move(f));
    if(level<2 && items.size()>=2){
        auto groups=tiling.cut(items,level+1,r);
        if(groups.size()>1){
            double sum=0;
            for(auto& row:groups){
                int kid=makePart(tiling,row,level+1,id,r);
                bodies[id].children.push_back(kid);sum+=bodies[kid].area;
            }
            if(abs(sum-bodies[id].area)>1.e-9)throw runtime_error("Split area mismatch");
        }
    }
    return id;
}

struct EdgeList{
    double size=0;
    vector<P> mid;
    void add(P x,P y){size+=(x-y).length();mid.push_back((x+y)*.5);}
};
void attach(int pane,Tiling& t){
    map<pair<int,int>,EdgeList> border;
    for(const auto& a:t.tiles){
        int i=a.group[0];
        for(size_t e=0;e<a.neighbour.size();e++){
            int other=a.neighbour[e];int j=other<0?other:t.tiles[other].group[0];
            if(j>=0&&i>=j)continue;
            border[{i,j}].add(a.poly[e],a.poly[(e+1)%a.poly.size()]);
        }
    }
    Rand r(49711+pane*591);
    int row=pane%5,col=pane/5;
    for(auto& rec:border){
        int a=rec.first.first,b=rec.first.second;
        EdgeList& cut=rec.second;
        P first=cut.mid[0],last=first;double best=0;
        for(int iter=0;iter<2;iter++){
            first=last;best=0;
            for(P p:cut.mid){double d=(p-first).length();if(d>best){best=d;last=p;}}
        }
        int count=best>.09?2:1;
        double grip=r.u(.53,1.66)*(b<0?seatScale:lawScale);
        for(int j=0;j<count;j++){
            P at=j?last:first;
            Joint q{a,b,at,{},{}};
            q.len=cut.size/count;q.grip=grip*r.u(.78,1.21);
            auto& A=bodies[a];
            if(b<0){
                int h=-1-b;
                double u=h<2?(at.z+1.78)*12./3.56:(at.x+1.50)*10./3.;
                if(h==2&&row==0){
                    q.host=-1;q.offset=A.p.x+A.arm(at);q.grip*=1.24;
                }else{
                    q.host=(h<2?(col+h)*60+row*12:540+(pane-3+h)*10)+int(u);
                    if(q.host<0||q.host>=940)throw runtime_error("Outside beam");
                    q.place=u-int(u);
                    auto e=edge(q.host);
                    q.offset=A.p.x+A.arm(at)-e.at(q.place);
                    q.dir=(e.b-e.a).unit();
                    // A seat already torn by the steel cannot hold glass.
                    if(q.offset.norm()>(h<2?.198:.168))q.grip*=.18;
                }
                check.seats++;
            }else{
                auto& B=bodies[b];
                if(min(A.area,B.area)<.008)q.grip*=.44;
                q.offset=A.p.x+A.arm(at)-B.p.x-B.arm(at);
                check.links++;
            }
            q.alive=linkOn;
            links.push_back(q);
        }
    }
}
void spawn(int pane,int cause,P seed){
    Sheet& s=sheet[pane];s.first=tick;s.cause=cause;s.seed=seed;
    Tiling t(pane);
    vector<int> all(N);iota(all.begin(),all.end(),0);
    Rand rng(56371+1237*pane),scatter(11827+623*pane);
    auto groups=t.cut(all,0,rng);
    int roots=0;double sum=0;
    for(const auto& set:groups){
        int id=makePart(t,set,0,-1,rng);
        ++roots;
        Frag& f=bodies[id];
        f.alive=true; f.wake=tick;
        f.p=now[pane].tangent(f.c);
        auto p=before[pane].tangent(f.c);
        V n=f.p.normal();
        f.v=((f.p.x-p.x)*hz).cap(15.);
        f.w=((p.u.cross(f.p.u)+p.v.cross(f.p.v)+p.normal().cross(n))*(.5*hz)).cap(14.);
        // Local pop from release of tempering stress. The dominant impulse on
        // a directly struck piece is contact, NOT this sub-m/s perturbation.
        double range=(f.c-seed).length(),near=exp(-range*1.52);
        double chip=span((.021-f.area)/.018);
        double speed=(.406+near*.66+chip*.49)*scatter.u(.44,1.48);
        double wave=.77*sin(f.c.x*2.7+f.c.z*2.23+pane)*sin(f.c.z*2.14);
        f.v+=n*((wave+scatter.u(-1.,1.))*speed)+scatter.v()*(.57*speed);
        f.w+=scatter.v()*(speed*1.10/max(.071,f.rad));
        sum+=f.area;active.push_back(id);
    }
    attach(pane,t);
    if(mutual::mode)mutual::prepare(t);
    check.areaError=max(check.areaError,abs(sum-4*W*H));
    check.root+=roots;
    if(full){
        write(topo,pane);write(topo,int(t.UV.size()));write(topo,N);
        for(auto uv:t.UV){write(topo,float(uv.x));write(topo,float(uv.z));}
        for(auto& c:t.tiles){
            for(int k:c.group)write(topo,k);
            write(topo,int(c.vertex.size()));
            for(int j:c.vertex)write(topo,j);
            for(int j:c.neighbour)write(topo,j);
        }
    }
    auto& m=now[pane].m;
    events<<pane<<','<<tick<<','<<frameOf(tick)<<','<<cause<<','<<seed.x<<','<<seed.z<<','
          <<m[8]<<','<<m[9]<<','<<m[10]<<','<<fits[pane].inPlane<<','<<fits[pane].warp<<','
          <<sqrt(s.level)<<','<<s.threshold<<','<<roots<<'\n';
    tap(0,pane,now[pane].tangent(seed).x,30.+(cause==1?21.:0.));
}

void onsetTest(int i){
    Sheet& s=sheet[i];if(s.first>=0)return;
    const auto& f=fits[i];const auto& m=now[i].m;
    if(!tick){Rand r(79387+893*i);s.threshold=r.u(.84,1.21)*strength;}
    // A reduced brittle trigger. Clearance and compliance at silicone seats
    // decouple the steel fits from the glass; no plastic flow in an intact pane.
    const double bend=m[8], rack=.038*max(0.,m[10]-.006),
        lift=.0071*max(0.,m[9]-.012),edgeLoad=.012*max(0.,f.inPlane-.036);
    double idx=hypot(bend+rack,hypot(lift,edgeLoad))/(.00094*s.threshold);
    s.level+=.19*(idx*idx-s.level);
    P focus=f.hot;
    bool hit=false;
    if(infill_envelope(f.frame.x,nose)<3.15){
        double threshold=.016;
        for(int j=0;j<=16;j++)for(int k=0;k<=20;k++){
            P p={W*(j/8.-1),H*(k/10.-1)};
            double d=infill_envelope(now[i].tangent(p).x,nose);
            if(d<threshold){hit=true;threshold=d;focus=p;}
        }
    }
    // A fully opened gasket or separated crossbar invalidates the pane fit.
    bool torn=(f.warp>.186||f.inPlane>.147);
    if(hit||s.level>=1.||torn){
        focus.x=clamp(focus.x,-W,W);focus.z=clamp(focus.z,-H,H);
        int cause=hit?1:torn?4:(bend+lift>rack+edgeLoad?3:2);
        spawn(i,cause,focus);
    }
}

void breakLink(Joint& j){
    if(!j.alive)return;
    j.alive=false;
    if(j.b<0)check.peels++;else check.tears++;
}
void bond(Joint& j,int pass){
    if(!j.alive)return;
    Frag& a=bodies[j.a];Frag* other=j.b<0?nullptr:&bodies[j.b];
    if(!a.alive||a.sleep||(other&&(!other->alive||other->sleep))){breakLink(j);return;}
    V ra=a.arm(j.at),rb,dx,rel;
    if(other){
        rb=other->arm(j.at);
        dx=(a.p.x-other->p.x)+(ra-rb)-j.offset;
        rel=a.vel(ra)-other->vel(rb);
    }else{
        V anchor=j.offset,vel{};
        if(j.host>=0){
            auto& e=edge(j.host);
            V axis=(e.b-e.a).unit();
            V next=pass?j.offset:carry(j.offset,j.dir,axis);
            V step=next-j.offset;
            vel=((e.at(j.place)-lastEdge(j.host).at(j.place)+step)*hz).cap(26.);
            anchor=e.at(j.place)+next;
            if(!pass){j.dir=axis;j.offset=next;}
        }
        dx=a.p.x+ra-anchor;rel=a.vel(ra)-vel;
    }
    V normal=a.p.normal();
    double dn=dx.dot(normal);
    double slip=(dx-normal*dn).norm();
    double dist=hypot(dn/(other?.024:.036),slip/(other?.014:.023));
    double twist=other?(normal-other->p.normal()).norm()/.34:0;
    double open=hypot(dist,twist)/j.grip;
    if(!pass){
        if(open>1.||j.damage>=1.||rel.sq()>square(9.6)){
            breakLink(j);return;
        }
    }
    // A compliant velocity-level bilateral constraint at two shared rim
    // sites. The normal and the in-plane direction have different gaps.
    // Yield-free cohesive failure depends on opening and accumulated work.
    V correction=rel*(other?.275:.38)+dx*(hz*(other?.052:.114));
    double size=correction.norm();if(size<1.e-9)return;
    V n=correction/size;
    double eff=a.weight(ra,n)+(other?other->weight(rb,n):0.);
    double proposed=size/eff;
    double capacity=(other?268.:212.)*max(.015,j.len)*j.grip*(1.-.7*span(j.damage))*dt;
    double overload=min(4.,proposed/capacity);
    if(!pass){
        // Friction consumes residual retention even if the opening is small;
        // it does not count down if the fragment is stationary and unloaded.
        j.damage+=dt*(2.15*square(overload)+12*open*open+
                         7.5*span(rel.norm()/1.78)*overload);
    }
    V impulse=n*(-min(proposed,capacity/3));
    a.apply(ra,impulse);
    if(other)other->apply(rb,impulse*(-1));
}

V advance(V d,V axis,double angle){
    return roll(d,axis,angle)+axis*(axis.dot(d)*(1-cos(angle)));
}
void loadBody(Frag& q){
    q.best=0;q.hitKind=0;q.joined=0;
    if(q.sleep)return;
    auto& x=q.p.x;auto& v=q.v;
    double x0=x.x-offsetX;
    double flow=span((nose-x.y+4.)*.2)*span(1.29-abs(x0)*.099)*span(1.8-x.z/8.1);
    V current=V{2.48*tanh(x0*.46),4.15,.42}*flow;
    if(intake::enabled)current=intake::wind(x,nose,tick*dt,current);
    if(duct::enabled)current=duct::wind(x,nose,planeSpeed,current);
    if(breeze::enabled)current=breeze::sample(x,nose,planeSpeed,tick,current);
    V delta=current-v;V face=q.p.normal();
    double front=face.dot(delta);
    V drag=face*(.024*abs(front)*front)+delta*(.0032*delta.norm());
    v+=(drag-Z*G)*dt;
    // Small pressure-centre offset follows the actual orientation; no
    // repeated random change of spin. A stable area-moment at each level.
    V arm=q.p.u*(q.rad*.086*sin(13.13*q.id))+q.p.v*(q.rad*.073*cos(7.23*q.id));
    q.w+=q.tensor(arm.cross(drag*(dt/q.inv)));
    q.w=q.w*(1.-dt*(.52+.049*delta.norm()));
}
void advanceBody(Frag& q){
    if(q.sleep)return;
    auto& x=q.p.x;
    x+=q.v*dt;
    double spin=q.w.norm();
    if(spin>.00001){
        V axis=q.w/spin;
        q.p.u=advance(q.p.u,axis,spin*dt);
        q.p.v=advance(q.p.v,axis,spin*dt);
    }
}

double strike(Frag& q,int code,V n,V arm,V wall,double e,double mu,bool foil=false){
    bool rotating=false;
    shaft::Rotor* rotor=nullptr;
    V hub;
    if(code==1 && intake::enabled){
        V pos=q.p.x+arm;
        hub=intake::local(pos,nose);
        bool spinning=foil||(intake::rotor(hub)&&(!duct::enabled||square(hub.x)+square(hub.z)<square(.325)));
        rotating=pos.x<offsetX && spinning;
        if(shaft::enabled&&spinning)rotor=&shaft::fans[pos.x>offsetX];
        if(foil)wall=Y*planeSpeed+Y.cross(hub)*rotor->omega;
        else if(spinning)wall=intake::surface(pos,nose,planeSpeed,wall);
    }
    V rel=q.vel(arm)-wall;
    double speed=-rel.dot(n);
    if(speed<=0)return 0;
    if(rotating&&!q.struck && speed>.83){
        q.struck=true;
        if(check.firstFan<0)check.firstFan=tick;
        check.fan++;check.fanArea+=q.area;
        if(tick*dt<intake::ignition)check.beforeIgnition+=q.area;
    }
    auto weight=[&](V d){return q.weight(arm,d)+(rotor?rotor->response(hub,d):0.);};
    double j=(1.+e)*speed/weight(n);
    if(foil)j=min(j,22.5/q.inv);
    q.apply(arm,n*j);
    if(rotor){
        rotor->impact(hub,n*j,j*(speed-.5*weight(n)*j));
        wall=Y*planeSpeed+Y.cross(hub)*rotor->omega;
    }
    V t=q.vel(arm)-wall;
    t-=n*t.dot(n);
    if(t.sq()>1.e-10){
        V h=t.unit();
        double inv=weight(h),jt=min(mu*j,t.norm()/inv);
        q.apply(arm,h*(-jt));
        if(rotor)rotor->impact(hub,h*(-jt),jt*(t.norm()-.5*inv*jt));
    }
    if((mutual::mode&64)&&!rotor){
        double cosine=abs(q.p.normal().dot(n));
        double radius=min(.037,sqrt(q.area/3.14159265));
        // Approximate nonrotating patch on the one-way colliders. This is
        // a local contact correction, not a prescribed spin for the pane.
        mutual::couple(q,nullptr,j,radius*(.078+.136*cosine*cosine));
    }
    if(speed>q.best){q.best=speed;q.hit=arm;q.axis=n;q.hitKind=code;}
    if(speed>(code==2?2.45:1.04))tap(code,q.id,q.p.x+arm,j);
    return speed;
}

// The convex hull is conservative for bar and SDF contacts. Exact jagged
// boundaries are kept for inertia, connectivity, optics and the area audit.
double gap(const Frag& q,V& arm){
    V x=q.p.x;
    double gap=infill_envelope(x,nose);
    arm={};
    if(gap<1.6*q.rad+.08){
        auto test=[&](P p){
            V r=q.p.offset(p);
            double d=infill_envelope(x+r,nose);
            if(d<gap){gap=d;arm=r;}
        };
        P a=q.boundary.back();
        for(P b:q.boundary){
            test(b);
            if((a-b).dot(a-b)>.0169){
                test((a+b)*.5);
                if((a-b).dot(a-b)>.09){test(a*.75+b*.25);test(a*.25+b*.75);}
            }
            if(q.rad>.28)test(b*.55);
            a=b;
        }
        // A junction between two smooth SDF pieces (tyre shoulder,
        // inlet lip, pylon, wing leading edge) need not attain its
        // minimum on a convex-hull vertex. Test every original material
        // vertex when close, not only a centre point plus a bounding rim.
        if(gap<.15+q.rad*.33){
            for(P p:q.nodes)test(p);
        }
    }
    return gap;
}
// One-sided Gauss-Seidel projection may oscillate between two tyre hubs or
// the oleo. Search for the least local translation that clears ALL sampled
// constraints, but only on the rare failure path after regular projection.
// Prefer the direction of the previous feasible centre in aircraft space.
void wedge(Frag& q){
    V arm;double d=gap(q,arm);
    if(d>.009)return;
    check.wedge++;
    V start=q.p.x;
    double floorGap=start.z+q.low(Z).z-.0025;
    V best;double cost=1.e6;
    V previous=(Y*planeSpeed-q.v)*dt;
    auto consider=[&](V axis){
        if(axis.sq()<.9)return;
        double lo=0.,hi=.002;
        auto test=[&](double dist){
            if(floorGap+dist*axis.z<0.)return false;
            q.p.x=start+axis*dist;
            V r;return gap(q,r)>.0105;
        };
        while(hi<=.135 && hi<cost && !test(hi)){lo=hi;hi*=1.51;}
        if(hi>.135||hi>=cost)return;
        for(int i=0;i<7;i++){
            double mid=.5*(lo+hi);
            if(test(mid))hi=mid;else lo=mid;
        }
        double value=hi+.11*(axis*hi-previous).norm();
        if(value<cost){cost=value;best=axis*hi;}
    };
    consider(previous.unit());
    for(int i=-1;i<=1;i++)for(int j=-1;j<=1;j++)for(int k=-1;k<=1;k++)
        if(i||j||k)consider(V{double(i),double(j),double(k)}.unit());
    for(int j=0;j<68;j++){
        double z=(j+.5)/34.-1.,r=sqrt(1.-z*z);
        consider({r*cos(2.39996323*j),r*sin(2.39996323*j),z});
    }
    q.p.x=start+best;
    if(cost>1.e5)check.unresolved++;
    check.retreat=max(check.retreat,best.norm());
}
void avoid(Frag& q,bool allow){
    for(int k=0;k<14;k++){
        V r;
        double d=gap(q,r);
        if(d>=.011)return;
        V n=infill_gradient(q.p.x+r,nose);
        if(n.sq()<.95)break;
        V h=n;double space=q.p.x.z+q.low(Z).z-.0025;
        if(n.z<0&&-n.z*(.013-d)>space){
            h.z=0;
            if(h.sq()<.01)h=Y;
            h=h.unit();
        }
        q.p.x+=h*min(.175,(.013-d)/max(.14,h.dot(n)));
        if(allow&&!k){
            // An active floor reaction changes the direction of the admissible
            // correction. Translation sets the speed of the closed gap, not
            // the tangential tread velocity at an artificially flattened normal.
            V surf=h.dot(n)>.999?tread::speed(q.p.x+r,nose,planeSpeed):Y*planeSpeed;
            strike(q,1,h,r,surf,.04,.16);
        }
    }
    if(mutual::mode&2048)wedge(q);
}
#include "settle.hpp"
void collide(Frag& q){
    auto& x=q.p.x;
    if(duct::enabled&&!q.sleep&&tick-q.foil>=3 && abs(x.z-2.45)<1.32){
        auto encounter=duct::test(x,q.v,q.rad,nose,planeSpeed,dt);
        if(encounter.speed>1.15){
            V n=encounter.axis;
            if(strike(q,1,n,q.low(n)*.375,Y*planeSpeed,.071,.154,true)>0){
                q.foil=tick;check.lastCut++;
            }
        }
    }
    int cell=address(x);
    if(q.sleep&&(cell<0||vox[cell].empty())&&infill_envelope(x,nose)>1.65*q.rad+.091)return;
    V r;double body=gap(q,r);
    bool wake=false;
    if(body<.013){
        V n=infill_gradient(x+r,nose);
        if(n.sq()>.96){
            double d=.013-body;
            x+=n*min(d+.0001,.116);
            check.peakStep=max(check.peakStep,d);
            strike(q,1,n,r,tread::speed(x+r,nose,planeSpeed),.195,.205);
            check.air++;wake=true;
        }
    }
    if(cell>=0){
        double deepest=0;V at,dir,vel;
        auto sample=[&](V r){
            V pos=x+r;
            int k=address(pos);
            if(k<0)return;
            for(int e:vox[k]){
                auto &bar=edge(e);
                V axis=bar.b-bar.a;
                double f=span((pos-bar.a).dot(axis)/max(axis.sq(),.00001));
                V h=pos-bar.at(f);
                double rad=(e<540?.123:.074)+half;
                if(h.sq()>=square(rad))continue;
                double d=h.norm();
                if(d<1.e-8||rad-d<=deepest)continue;
                deepest=rad-d;at=r;dir=h/d;vel=((bar.at(f)-lastEdge(e).at(f))*hz).cap(25.);
            }
        };
        if(q.rad>.17||!vox[cell].empty()){
            sample({});
            P last=q.boundary.back();
            for(auto h:q.boundary){
                sample(q.p.offset(h));
                if((last-h).dot(last-h)>.017)sample(q.p.offset((last+h)*.5));
                if(q.rad>.26)sample(q.p.offset(h)*.57);
                last=h;
            }
        }
        if(deepest>0){
            double rate=strike(q,2,dir,at,vel,.18,.27);
            check.metal++;
            if(rate>.82||deepest>.008)wake=true;
            if(!q.sleep||wake)x+=dir*min(.042,.72*deepest);
            else {q.v={};q.w={};}
        }
    }
    if(wake){
        if(q.sleep)bed::wake(q.id);
        q.sleep=false;q.rest=0;
    }
    if(q.sleep)return;
    if(x.z<q.rad+.02+bed::high*bed::pitch){
        V arm=q.low(Z);
        double seat=bed::surface(x+arm);
        if(q.rest>10)seat=max(seat,bed::surface(x));
        if((mutual::mode&2) && q.rest>1 && abs(q.p.normal().z)>.91){
            // A nearly flat plate has no unique lowest support. Probe the
            // actual material region as well as the previous single vertex.
            seat=max(seat,bed::surface(x));
            const auto& basis=mutual::samples[q.id];
            for(size_t j=0;j<basis.size();j+=max(size_t(1),basis.size()/7)){
                V r=q.p.offset(basis[j]);
                seat=max(seat,bed::surface(x+r)-(r.z-arm.z-half*abs(q.p.normal().z)));
            }
        }
        bool bedMode=(mutual::mode&16)!=0;
        if(bedMode){
            // While sliding toward rest, do not let the split correction
            // for parallel fragments keep resetting the contact counter.
            double& h=mutual::proxy[q.id].restPlane;
            if(h>0. && (q.rest>0||((mutual::mode&256)&&mutual::proxy[q.id].bearing)) &&
                    abs(q.v.z)<.92)seat=max(seat,h);
            h=-1.;
        }
        double dep=seat-x.z-arm.z;
        if(dep>=0){
            x.z+=max(.0025-x.z-arm.z,min(dep,.021));
            strike(q,3,Z,arm,{},.19,.47);
            check.ground++;q.w=q.w*(bedMode?.763:.842);q.v=q.v*(bedMode?.931:.957);
            if(!wake&&abs(q.v.z)<.83)q.rest++;else q.rest=0;
            if(q.rest>(bedMode?7:14)){
                V n=q.p.normal(),target=n.z>0?Z:Z*(-1.);
                V t=(bedMode?(n*.739+target*.261):(n*.81+target*.19)).unit();
                q.p.u=carry(q.p.u,n,t);q.p.v=carry(q.p.v,n,t);
                q.v.z=0.;q.v=q.v*.91;q.w=q.w*.53;
                if(q.rest>(bedMode?17:(mutual::mode&2)?23:41)&&q.v.sq()<(bedMode?.0169:(mutual::mode&2)?.0064:.0014)&&!wake){
                    q.p.u=carry(q.p.u,t,target);q.p.v=carry(q.p.v,t,target);
                    q.w=q.v={};q.sleep=bed::park(q);
                }else if(!q.sleep){
                    x.z=max(.0025-q.low(Z).z,x.z+clamp(seat-q.low(Z).z-x.z,-.005,.014));
                }
            }
        }
    }
    if(!q.sleep&&(wake||body<.28))avoid(q,true);
    if(x.z<q.rad+.012)x.z=max(x.z,.0025-q.low(Z).z);
    if(q.v.sq()>square(38.)||q.w.sq()>square(88.)){
        q.v=q.v.cap(38.);q.w=q.w.cap(88.);check.caps++;
    }
    check.speed=max(check.speed,q.v.norm());check.spin=max(check.spin,q.w.norm());
}

void split(Frag& parent,double loss){
    Rand r(997403+157*parent.id);
    double area=0.;V balance{},angular{};
    // Each child gets the exact pre-split rigid velocity. Spall adds only
    // bounded relative velocities. Remove their net moment and linear drift.
    double speed=min(loss*.123,1.04);
    for(int id:parent.children){
        Frag& f=bodies[id];
        V arm=parent.arm(f.c);
        f.p=parent.p;f.p.x+=arm;
        f.swallowed=parent.swallowed;f.struck=parent.struck;f.escaped=parent.escaped;
        f.cleared=parent.cleared;f.foil=parent.foil;
        V dv=(r.v()+parent.axis*r.u(-.65,.65))*(speed*r.u(.24,1.11));
        f.v=parent.vel(arm)+dv;
        f.w=parent.w+r.v()*(speed*.57/max(.027,f.rad));
        area+=f.area;balance+=dv*f.area;
        angular+=arm.cross(dv/f.inv)+f.inertia(f.w-parent.w);
    }
    V correct=parent.tensor(angular);V p{},h{};
    for(int id:parent.children){
        Frag& f=bodies[id];
        V arm=parent.arm(f.c);
        f.v-=balance/area+correct.cross(arm);f.w-=correct;
        p+=f.v/f.inv;h+=arm.cross(f.v/f.inv)+f.inertia(f.w);
        f.alive=true;f.wake=tick;
        active.push_back(id);check.children++;
        if(f.p.x.z<f.rad+.011)f.p.x.z=max(f.p.x.z,.0025-f.low(Z).z);
        if(infill_envelope(f.p.x,nose)<1.6*f.rad+.08)avoid(f,false);
    }
    check.lin=max(check.lin,(p-parent.v/parent.inv).norm());
    check.ang=max(check.ang,(h-parent.inertia(parent.w)).norm());
    check.areaError=max(check.areaError,abs(area-parent.area));
    parent.alive=false;check.splits++;
    mutual::unseat(parent.id);
    if(full)cracks<<tick<<','<<parent.id<<','<<parent.pane<<','<<parent.level<<','<<parent.hitKind<<','
                  <<parent.area<<','<<loss<<','<<parent.children.size()<<'\n';
}
void fatigue(Frag& f){
    if(!canChip||f.sleep||f.children.empty()||tick<=f.wake)return;
    if(f.best>1.34){
        // Large plates and off-centre strikes exert greater bending moments.
        double radial=f.hit.norm()/f.rad;
        double g=(f.hitKind==3?1.:1.15)*(.67+.66*radial);
        double strength=f.tough*(f.level==0?6.78:5.7);
        f.damage+=g*square(f.best/strength)*clamp(pow(f.area/.133,.296),.44,1.52);
    }
    if(f.damage>=1.)split(f,max(1.24,f.best));
}
// Count each piece of original material only once along its lineage, not
// once per tick or per subsequent split. World-space debris is never deleted.
void passage(Frag& f){
    if(f.sleep || f.p.x.x>=offsetX)return;
    V h=intake::local(f.p.x,nose);
    if(!f.swallowed && h.y<-.12 && h.y>-.81 && square(h.x)+square(h.z)<square(1.24)){
        f.swallowed=true;
        if(check.firstIn<0)check.firstIn=tick;
        check.captured++;check.captureArea+=f.area;
        if(tick*dt<intake::ignition)check.earlyArea+=f.area;
    }
    if(f.swallowed&&!f.escaped&&!f.cleared&&h.y< -3.57){
        f.cleared=true;check.viaNozzle+=f.area;
    }
    if(f.swallowed && !f.escaped && !f.cleared && h.y>.115){
        f.escaped=true;check.released++;check.releasedArea+=f.area;
    }
}
vector<int> uf;
int root(int i){
    while(uf[i]!=i){uf[i]=uf[uf[i]];i=uf[i];}
    return i;
}
void connect(int i,int j){
    int a=root(i),b=root(j);
    uf[max(a,b)]=min(a,b);
}
void snapshot8(){
    if(full && (tick%100==0||tick==tickEnd))bed::audit();
    uf.resize(bodies.size()+1);iota(uf.begin(),uf.end(),0);
    for(auto& q:links)if(q.alive&&bodies[q.a].alive&&(q.b<0||bodies[q.b].alive)){
        connect(q.a+1,q.b<0?0:q.b+1);
        bodies[q.a].joined++;if(q.b>=0)bodies[q.b].joined++;
    }
    double sums[nPanel][8]={};
    for(int i=0;i<nPanel;i++)if(sheet[i].first<0){
        record(states,-i-1,0,fits[i].frame);sums[i][0]=4*W*H;
    }
    for(int id:active){
        auto& f=bodies[id];
        int state=f.sleep?4:(root(id+1)==0?1:(f.joined>0?2:3));
        record(states,id,state,f.p);
        auto& a=sums[f.pane];a[state]+=f.area;a[5]+=f.area*f.p.x.z;
        a[6]+=f.level==0?f.area:0;
        a[7]+=f.area>.04?f.area:0;
        check.drift=max(check.drift,abs(f.p.u.sq()-1)+abs(f.p.v.sq()-1)+abs(f.p.u.dot(f.p.v)));
        if(f.p.x.z<f.rad+.011)check.groundDepth=max(check.groundDepth,-(f.p.x.z+f.low(Z).z));
        V arm;
        if(infill_envelope(f.p.x,nose)<1.65*f.rad+.114)
            check.depth=max(check.depth,-gap(f,arm));
    }
    for(int i=0;i<nPanel;i++){
        double area=accumulate(sums[i],sums[i]+5,0.);
        check.areaError=max(check.areaError,abs(area-4*W*H));
        steps<<frameOf(tick)<<','<<tick<<','<<i;
        for(double value:sums[i])steps<<','<<value;
        steps<<'\n';
    }
}
int run8(int argc,char** argv){
    if(argc!=4)return 2;
    string base=argv[1],path=argv[2],mode=argv[3];offsetX=.44;
    full=mode=="full";
    if(mode=="unbonded")linkOn=false;
    else if(mode=="nosplit")canChip=false;
    else if(mode=="rigid")rigidTest=true;
    else if(mode!="full"&&mode!="brief")return 2;
    auto param=[](const char* key,double& v){if(getenv(key))v=atof(getenv(key));};
    param("FROST_STRENGTH",strength);param("FROST_SEAT",seatScale);param("FROST_LAW",lawScale);
    if(getenv("FROST_PAIRS"))mutual::mode=atoi(getenv("FROST_PAIRS"));
    if(mutual::mode<0 || mutual::mode>8059)return 9;
    tread::enabled=(mutual::mode&512)!=0;
    tread::rolling=(mutual::mode&1024)!=0;
    if(tread::rolling && !tread::enabled)return 9;
    intake::enabled=getenv("FROST_INLET") && atoi(getenv("FROST_INLET"));
    shaft::enabled=getenv("FROST_SHAFT") && atoi(getenv("FROST_SHAFT"));
    duct::enabled=getenv("FROST_BYPASS") && atoi(getenv("FROST_BYPASS"));
    if(duct::enabled&&!shaft::enabled)return 9;
    if(shaft::enabled&&!intake::enabled)return 9;
    param("FROST_DRAW",intake::suction);param("FROST_SURGE",intake::surge);
    param("FROST_IGNITION",intake::ignition);
    if(getenv("FROST_AIR") && *getenv("FROST_AIR")){
        if(!duct::enabled || intake::surge!=0.)return 9;
        breeze::open(getenv("FROST_AIR"));
    }
    if(intake::enabled && (!tread::enabled || intake::ignition<1. || intake::ignition>3.2))return 9;
    ifstream input(base+".scene",ios::binary),coeff(base+".modes",ios::binary);
    topo.open(path+".topo",ios::binary);parts.open(path+".part",ios::binary);
    states.open(path+".pose",ios::binary);taps.open(path+".hits",ios::binary);
    steps.open(path+".steps");measure.open(path+".metrics");events.open(path+".events");cracks.open(path+".splits");
    events<<"pane,tick,frame,cause,seed_x,seed_z,bend,residual,tension,rack,warp,index,threshold,clusters\n";
    steps<<"frame,tick,pane,intact,attached,connected,separated,sleep,z_moment,primary,wide\n";
    cracks<<"tick,body,pane,level,cause,area,speed,count\n";
    if(shaft::enabled&&full){
        shafts.open(path+".shafts");shafts<<setprecision(14);
        shafts<<"tick,left_angle,left_omega,left_exchange,left_work,left_error,left_contacts,left_loss,right_angle,right_omega,right_exchange,right_work,right_error,right_contacts,right_loss,ingested,hit,returned\n";
    }
    auto get=[](ifstream& in){float a=0;in.read((char*)&a,sizeof(a));return double(a);};
    auto next=[&](){return get(input);};
    auto readV=[&](){return V{next(),next(),next()};};
    bodies.reserve(155000);active.reserve(112000);
    for(tick=0;tick<=tickEnd;tick++){
        breeze::update(tick);
        if(shaft::enabled&&tick)for(int k=0;k<2;++k)
            shaft::fans[k].advance(dt,!k && tick*dt>=intake::ignition);
        nose=next();planeSpeed=next();
        for(int i=0;i<nPanel;i++){
            Fit& f=fits[i];
            f.frame={readV(),readV(),readV()};f.hot={next(),next()};f.inPlane=next();f.warp=next();
            now[i].f=f.frame;
            for(double& a:now[i].m)a=get(coeff);
            if(rigidTest)fill(now[i].m,now[i].m+8,0.);
        }
        for(int i=0;i<countSteel;i++)edge(i)={readV(),readV()};
        if(!input||!coeff)throw runtime_error("Short stream");
        for(int i=0;i<nPanel;i++)onsetTest(i);
        if(!active.empty()){
            if(bed::pile.size()<bodies.size())bed::pile.resize(bodies.size());
            grid();
            for(int j:active)loadBody(bodies[j]);
            for(int k=0;k<3;k++){
                if((tick+k)&1){for(auto& it:links)bond(it,k);}
                else for(auto it=links.rbegin();it!=links.rend();it++)bond(*it,k);
            }
            if(mutual::mode&1)mutual::step();
            int size=active.size();
            for(int k=0;k<size;k++){
                Frag& f=bodies[active[k]];
                if(f.wake!=tick)advanceBody(f);
                collide(f);
                if(intake::enabled)passage(f);
                fatigue(f);
            }
            active.erase(remove_if(active.begin(),active.end(),[](int j){return !bodies[j].alive;}),active.end());
        }
        if(shaft::enabled&&full){
            shafts<<tick;
            for(auto& r:shaft::fans)shafts<<','<<r.angle<<','<<r.omega<<','<<r.transfer<<','<<r.work
                <<','<<r.error<<','<<r.count<<','<<r.dissipation;
            shafts<<','<<check.captureArea<<','<<check.fanArea<<','<<check.releasedArea<<'\n';
            if(!shafts)throw runtime_error("Fan record failed");
        }
        if((tick<=60?(tick%10==0):(tick%4==0)))snapshot8();
        for(int i=0;i<nPanel;i++)before[i]=now[i];
    }
    if(!input||!coeff||!topo||!parts||!events||!measure||!states||!steps||!taps||!cracks)
        throw runtime_error("Output failure");
    measure<<setprecision(14);
    #define report(x) measure<<#x<<" "<<check.x<<"\n";
    report(root)report(children)report(splits)report(air)report(ground)report(metal)
    report(links)report(seats)report(tears)report(peels)report(caps)report(areaError)
    report(spin)report(speed)report(drift)report(depth)report(groundDepth)
    report(lin)report(ang)report(peakStep)
    if(mutual::mode&2048){report(wedge)report(unresolved)report(retreat)}
    if(intake::enabled){
        report(captured)report(fan)report(released)report(firstIn)report(firstFan)
        report(captureArea)report(fanArea)report(earlyArea)report(beforeIgnition)report(releasedArea)
        if(duct::enabled){report(viaNozzle)report(lastCut)}
        measure<<"ignition "<<intake::ignition<<"\n";
        if(breeze::enabled)measure<<"airApplications "<<breeze::applications<<"\npeakAirChange "<<breeze::peakDelta<<"\n";
    }
    measure<<"placed "<<bed::placed<<"\nwoken "<<bed::woken<<"\nsettled "<<bed::settled
           <<"\nmax_layers "<<bed::high<<"\nverified_rest "<<bed::audits
           <<"\nraised "<<bed::support<<"\nmax_slide_m "<<bed::peak
           <<"\nrms_slide_m "<<sqrt(bed::shift2/max(1,bed::placed))
           <<"\nmax_settling_m "<<bed::jump<<"\n";
    #undef report
    if(mutual::mode)mutual::report(measure);
    measure<<"active "<<active.size()<<"\n"<<"bodies "<<bodies.size()<<"\n";
    cerr<<mode<<": "<<check.root<<" primary, "<<check.splits<<" splits, "<<active.size()
        <<" live, area error "<<check.areaError<<", rim depth "<<check.depth
        <<", momentum errors "<<check.lin<<" "<<check.ang<<endl;
    if(check.areaError>1.e-7||check.drift>1.e-4||check.lin>.00002||check.ang>.00002)return 3;
    return 0;
}
} // namespace frost
int main(int argc,char **argv){return frost::run8(argc,argv);}
