// Rivet 7 | Offline mesh audit. No solver or render code is linked.
// Input: the *actual* float32 world vertices and face loops passed to bpy.
// Infer the batch structure from the lower cap run; require that every
// directed edge occurs exactly once in each direction via the prism pattern.
// Integrate oriented tetrahedra in a local frame, not world-origin sums.
#include <cmath>
#include <cstdint>
#include <algorithm>
struct P {
    double x,y,z;
    P operator-(P b)const {return {x-b.x,y-b.y,z-b.z};}
    P cross(P b)const{return {y*b.z-z*b.y,z*b.x-x*b.z,x*b.y-y*b.x};}
    double dot(P b)const{return x*b.x+y*b.y+z*b.z;}
};
struct Stats {double n,volume,area,shadow,nearGround,minVol,maxVol;};
extern "C" int audit(const float *xyz,const int *ids,const int *starts,
                      const int *m,int vcount,int nloop,int nf,Stats *totals){
    if(nf<5||vcount<6||nloop<18||starts[0]!=0)return 1;
    auto at=[&](int i)->P{return {xyz[i*3],xyz[i*3+1],xyz[i*3+2]};};
    auto end=[&](int i){return i+1<nf?starts[i+1]:nloop;};
    auto size=[&](int i){return end(i)-starts[i];};
    for(int i=0;i<nf;++i)if(starts[i]<0||end(i)>nloop||size(i)<3||size(i)>64)return 2;
    int start=0,base=0;
    while(start<nf){
        int num=0,h=0;
        while(start+num<nf&&ids[starts[start+num]]==base+h){
            int count=size(start+num++);
            h+=count;
        }
        if(!num||base+2*h>vcount||start+2*num+h>nf)return 3;
        for(int j=0;j<num;++j){
            int lo=start+j,hi=lo+num;
            int k=starts[lo]-starts[start],n=size(lo),a=base+k;
            if(size(hi)!=n||m[lo]!=m[hi]||m[lo]<0||m[lo]>6||(m[lo]%2))return 4;
            int first=start+2*num+k;
            for(int r=0;r<n;++r){
                int edge=first+r;
                int tail=a+r,head=a+(r+1)%n;
                if(ids[starts[lo]+r]!=tail||ids[end(hi)-1-r]!=tail+h)return 5;
                if(size(edge)!=4||m[edge]!=std::min(6,m[lo]+1))return 6;
                auto side=ids+starts[edge];
                if(side[0]!=tail||side[1]!=tail+h||side[2]!=head+h||side[3]!=head)return 7;
            }
            auto &acc=totals[m[lo]/2];
            const P ref=at(a);
            double volume=0,shadow=0,total=0;
            auto face=[&](int f){
                auto p=ids+starts[f];
                const P u=at(*p)-ref;
                for(int r=2;r<size(f);++r){
                    const P b=at(p[r-1])-ref,c=at(p[r])-ref;
                    const P normal=(b-u).cross(c-u);
                    volume+=u.dot(normal);
                    shadow+=std::abs(normal.y);
                    total+=std::sqrt(normal.dot(normal));
                }
            };
            face(lo);face(hi);
            for(int r=0;r<n;++r)face(first+r);
            volume/=6;
            if(!(volume>0.)||!std::isfinite(volume))return 8;
            acc.n++; acc.volume+=volume;
            acc.area+=total*.5;acc.shadow+=shadow*.25;
            if(ref.z<.3)acc.nearGround+=volume;
            if(acc.n==1||volume<acc.minVol)acc.minVol=volume;
            acc.maxVol=std::max(acc.maxVol,volume);
        }
        start+=2*num+h;
        base+=2*h;
    }
    return base==vcount&&start==nf?0:9;
}
