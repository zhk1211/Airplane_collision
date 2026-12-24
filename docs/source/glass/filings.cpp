// Optical hot metal, finite exposure. Use the glass solver's aircraft
// proxy and prescribed air, not its glass collision/geometry data.
// Compiled locally only; Blender just consumes small verified traces.
#include "gauge.cpp"
#include "breeze.hpp"
#include <cstring>
namespace filings {
constexpr double endtime=992./300.,eps=1.e-11,clearance=.00065;
struct Seed{double t;V p,v;double size,life,drag,fork;V axis;double spread;};
struct Pose{double t;V p;};
struct Log{double start=0.,life=0.,size=0.,count=0.,hit=0.,nudged=0.,kick_error=0.,top=0.;};
struct Sample{double y,v,left,right;};
struct Trace{
    V p,v;double t,end,k;int id;
};
static_assert(sizeof(Seed)==15*sizeof(double) && sizeof(Log)==8*sizeof(double));
static_assert(sizeof(Sample)==4*sizeof(double) && sizeof(Pose)==4*sizeof(double));
double gap(V x,double nose){
    return min(x.z,measured(x,nose));
}
V grad(V x,double y){
    constexpr double e=.0002;
    return V{gap(x+X*e,y)-gap(x-X*e,y),gap(x+Y*e,y)-gap(x-Y*e,y),
             gap(x+Z*e,y)-gap(x-Z*e,y)}.unit();
}
void init(){
    offsetX=.44;tread::enabled=true;intake::enabled=true;duct::enabled=true;
    shaft::enabled=true;
}
extern "C" void sparkprobe(int n,const double* data,double* out){
    init();
    for(int i=0;i<n;i++,data+=4)out[i]=gap({data[0],data[1],data[2]},data[3]);
}
// mode 0: free analytic control; 1: aircraft occlusion only;
// 2: suction and duct; 3: as 2 plus the measured transient.
extern "C" int integrate(int mode,int hz,int n,const Seed* roots,int cap,
                const Sample* raw,double cue,const char* field,Log* ledger,Pose* points,double* summary){
 try{
    init();
    if(mode<0||mode>3||hz%300||hz<600||n<1||cap<8)return 2;
    intake::suction=1.;intake::surge=0.;intake::ignition=cue;
    breeze::enabled=false;breeze::applications=0;breeze::peakDelta=0.;
    if(mode==3){breeze::input.close();breeze::input.clear();breeze::open(field);}
    auto at=[&](double t){
        double f=t<.2?t*30.:6.+75.*(t-.2);
        int i=max(0,min(238,int(f)));
        auto a=raw[i],b=raw[i+1];double u=span(f-i);
        auto between=[&](double p,double q){return p+(q-p)*u;};
        return Sample{between(a.y,b.y),between(a.v,b.v),between(a.left,b.left),between(a.right,b.right)};
    };
    auto record=[&](const Trace& w){
        Log& rec=ledger[w.id];int j=int(rec.count++);
        if(j>=cap)throw runtime_error("sparks too long");
        points[w.id*cap+j]={w.t,w.p};
        rec.top=max(rec.top,w.v.norm());
    };
    vector<int> order(n);
    for(int i=0;i<n;i++)order[i]=i;
    stable_sort(order.begin(),order.end(),[&](int i,int j){return roots[i].t<roots[j].t;});
    vector<Trace> current,next;
    int cursor=0;
    for(int step=0;step<992*(hz/300);++step){
        double finish=(step+1.)/hz;
        while(cursor<n && roots[order[cursor]].t<finish-eps){
            int i=order[cursor++];const auto& r=roots[i];
            Trace w{r.p,r.v,r.t,r.t+(r.fork>0.?r.fork:1.)*r.life,r.drag,i*3};
            Log& h=ledger[w.id];h.start=w.t;h.life=r.life;h.size=r.size;
            // Old steel contact points lie on a simpler enclosing pod wall.
            // Surface-fit only shallow births. Reject implausible translations.
            if(mode){
                double nose=at(w.t).y;
                for(int q=0;q<5 && gap(w.p,nose)<.0011;q++){
                    w.p+=grad(w.p,nose)*(.00165-gap(w.p,nose));
                }
                h.nudged=(w.p-r.p).norm();
                if(h.nudged>.03 || gap(w.p,nose)<clearance)return 3;
            }
            record(w);current.push_back(w);
        }
        if(mode==3){
            const double tau=(step+.5)*300./hz;
            breeze::update(int(ceil(tau)));
            breeze::alpha=span((tau-breeze::a.step)*.5);
        }
        next.clear();
        // A newly split child is processed in the same substep as the
        // parent, through the actual remaining interval, not a full step.
        for(size_t j=0;j<current.size();++j){
            Trace w=current[j];
            auto& h=ledger[w.id];
            double stop=min(w.end,finish),dt=stop-w.t;
            if(dt<-eps)return 4;
            if(dt>eps){
                double mid=.5*(w.t+stop);
                Sample body=at(mid);
                V u=Y*1.09;
                if(mode>=2){
                    shaft::fans[0].omega=body.left;shaft::fans[1].omega=body.right;
                    V x=w.p+w.v*(dt*.5);
                    // Keep the same declining shaft and inlet schedule in
                    // modes 2/3 when isolating the post-cue grid field.
                    // Only the independently powered control stays steady.
                    u=intake::wind(x,body.y,*field?mid:0.,u);
                    u=duct::wind(x,body.y,body.v,u);
                    // The 300 Hz tick is rounded for the history lookup.
                    // It must not advance the physical cue by half a tick
                    // into F251's last few microseconds of exposure.
                    if(mode==3 && mid>=cue)u=breeze::sample(x,body.y,body.v,int(round(mid*300.)),u);
                }
                V terminal=u-Z*(9.81/w.k);
                auto pos=[&](double ds){return w.p+terminal*ds+(w.v-terminal)*(-expm1(-ds*w.k)/w.k);};
                // A second metal contact quenches this very short-lived
                // tracer. Resolve the last exterior instant in moving space.
                double impact=0.;
                if(mode){
                    if(gap(pos(.5*dt),body.y)<clearance)impact=.5*dt;
                    else if(gap(pos(dt),at(stop).y)<clearance)impact=dt;
                }
                if(impact>0.){
                    double lo=0.,hi=impact;
                    for(int i=0;i<18;i++){
                        double q=.5*(lo+hi);
                        if(gap(pos(q),at(w.t+q).y)<clearance)hi=q;
                        else lo=q;
                    }
                    if(lo>eps){w.p=pos(lo);w.t+=lo;record(w);}
                    h.hit=1.;continue;
                }
                w.p=pos(dt);w.v=terminal+(w.v-terminal)*exp(-dt*w.k);
                w.t=stop;record(w);
            }
            if(w.t<w.end-eps){next.push_back(w);continue;}
            const Seed& r=roots[w.id/3];
            if(w.id%3==0 && r.fork>0. && w.t<endtime-eps){
                V cross=w.v.cross(r.axis);
                V shift=cross*(r.spread/max(.0001,cross.norm()));
                h.kick_error=((w.v+shift)*.5+(w.v-shift)*.5-w.v).norm();
                for(int b:{1,2}){
                    double life=(r.life-(w.t-r.t))*.843;
                    Trace child{w.p,w.v+shift*(b==1?1.:-1.),w.t,w.t+life,r.drag*1.37,w.id+b};
                    auto& c=ledger[child.id];c.start=w.t;c.life=life;c.size=.68*r.size;
                    record(child);current.push_back(child);
                }
            }
        }
        current.swap(next);
    }
    summary[0]=breeze::applications;summary[1]=breeze::peakDelta;summary[2]=cursor;
    return 0;
 }catch(const exception&){return 99;}
}
} // namespace filings
