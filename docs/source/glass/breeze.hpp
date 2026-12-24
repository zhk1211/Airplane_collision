#pragma once
// The air and glass passes have different clocks. No new force is added
// here: substitute a bounded local air velocity in the existing drag law.
// The wake is solved independently from the pre-event stroke, so there is
// no instantaneous feedback loop or solver-order dependent kick.
#include "intake.hpp"
#include <fstream>
#include <string>
namespace breeze {
constexpr int nx=44,ny=96,nz=48,x0=18,y0=84,z0=5,n=nx*ny*nz;
constexpr double dx=.141,unit=512.;
constexpr V start{(x0+.5)*dx-5.64,(y0+.5)*dx-19.176,(z0+.5)*dx-3.155};
struct Sample {int16_t x,y,z;};
static_assert(sizeof(Sample)==6);
struct Frame {
    vector<Sample> values=vector<Sample>(n);
    int step=-1;
    void read(ifstream& in,int expected){
        in.read((char*)&step,4);
        in.read((char*)values.data(),n*sizeof(Sample));
        if(!in || step!=expected)throw runtime_error("Air sample out of sequence");
    }
};
inline ifstream input;
inline Frame a,b;
inline bool enabled=false;
inline double alpha=0.;
inline long long applications=0;
inline double peakDelta=0.;
inline void open(const string& path) {
    input.open(path,ios::binary);
    if(!input)throw runtime_error("Missing air history");
    a.read(input,682);b.read(input,684);
    enabled=true;
}
inline void update(int tick){
    if(!enabled)return;
    if(tick>b.step){swap(a,b);b.read(input,a.step+2);}
    alpha=span((tick-a.step)*.5);
    if(tick==992 && input.peek()!=EOF)throw runtime_error("Air history after stroke");
}
inline V sample(V pos,double nose,double speed,int tick,V prior) {
    if(!enabled||tick<681||abs(pos.x-offsetX+10.5)>3.06||pos.z>6.61)return prior;
    V h=intake::local(pos,nose);
    if(h.y>6.02||h.y< -7.16)return prior;
    V p=(h-start)/dx;
    double margin=min({p.x,p.y,p.z,nx-1.-p.x,ny-1.-p.y,nz-1.-p.z});
    if(margin<=0.)return prior;
    // The inflow boundary and centre of the nacelle are in the same
    // moving frame; no direct impulses to glass, no artificial point sink.
    double mix=intake::ease(margin*.16)*intake::ease((tick/300.-intake::ignition)/.012);
    if(!mix)return prior;
    int i=int(p.x),j=int(p.y),k=int(p.z);
    double x=p.x-i,y=p.y-j,z=p.z-k;
    V sum{};double w=0.;
    for(int u=0;u<2;++u)for(int v=0;v<2;++v)for(int r=0;r<2;++r){
        int f=i+u+nx*(j+v+ny*(k+r));
        Sample q=a.values[f],s=b.values[f];
        if(q.x==32767 || s.x==32767)continue;
        double d=(u?x:1.-x)*(v?y:1.-y)*(r?z:1.-z);
        sum+=V{q.x+alpha*(s.x-q.x),q.y+alpha*(s.y-q.y),q.z+alpha*(s.z-q.z)}*d;
        w+=d;
    }
    if(w<.01)return prior;
    V wind=Y*speed+sum/(w*unit);
    V delta=(wind-prior)*mix;
    ++applications;
    peakDelta=max(peakDelta,delta.norm());
    return prior+delta;
}
} // namespace breeze
