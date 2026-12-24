#include "aircraft.hpp"
#include <vector>
#include <limits>
// Measure the exact buffers passed to Blender before optical shading.
// Rigid bodies, welded cluster meshes and curved intact panes all use the same
// surface flux formula. Pair the rear cap triangulation with the front one.
static inline V point(const float *a,int i){
    return {a[3*i],a[3*i+1],a[3*i+2]};
}
extern "C" int audit(int nv,int nh,int np,int nl,int nbody,const float* xyz,
            const int* ids,const int* items,const int* start,const int* own,
            const float* centre,double* volumes,double* minz,double* minbody,
            double nose){
    offsetX=.44;
    const int m=nv/2;
    if(nv%2||!nh||np<2*nh||start[0]!=0||!nbody)return 1;
    vector<V> area(nbody);
    for(int i=0;i<np;i++){
        int l=start[i],h=i+1<np?start[i+1]:nl;
        if(l<0||h>nl||h-l<3)return 2;
        int item=items[ids[l]%m];
        int b=own[item];
        if(b<0||b>=nbody)return 3;
        V o=point(centre,b);
        int fan=(i<nh||i>=2*nh)?l:h-1;
        V x=point(xyz,ids[fan])-o;
        V a{};
        for(int j=l;j<h;j++){
            int u=ids[j],v=ids[j+1==h?l:j+1];
            if(u<0||u>=nv||u==v||items[u%m]!=item)return 4;
            if(fan==j||v==ids[fan])continue;
            V p=point(xyz,u)-o,q=point(xyz,v)-o;
            V normal=(p-x).cross(q-x);
            a+=normal;
            volumes[b]+=x.dot(normal)/6.;
        }
        area[b]+=a;
    }
    for(int k=0;k<nbody;k++)if(area[k].norm()>1.e-7||volumes[k]<=0)return 5;
    *minz=1.e6;*minbody=1.e6;
    for(int j=0;j<nv;j++){
        V q=point(xyz,j);*minz=min(*minz,q.z);
        double a=nose-q.y;
        if(a>40.||q.z>12.5||a<-.5)continue;
        *minbody=min(*minbody,craft(q,nose));
    }
    return 0;
}
