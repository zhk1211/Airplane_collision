// Independent overlap proxy: transport the centroids of the material
// polygons and test them against the exact sides of DIFFERENT 9 mm prisms.
// No convexification of entire clusters. Built as a diagnostic, not a solver.
#include "math.hpp"
struct T {
    int owner,next;
    V centre;
};
static inline unsigned key(int x,int y,int z){
    return (unsigned(x)*73856093u ^ unsigned(y)*19349663u ^ unsigned(z)*83492791u)&((1u<<20)-1);
}
extern "C" int probe(int nf,int n,int nloop,const int *lookup,const int *ends,
    const int *corner,const float *rest,const double *tile,const float *body_uv,
    const float *pos,const float *u,const float *v,const float *normal,
    int *hits, double limit){
    vector<int> bins(1u<<20,-1);
    vector<T> data(nf);
    auto read=[](const float* a,int j){return V{a[3*j],a[3*j+1],a[3*j+2]};};
    const double bucket=2*limit;
    for(int i=0;i<nf;++i){
        int j=lookup[i];if(j<0 || j>=n)return 1;
        V q=read(pos,j)+read(u,j)*(tile[2*i]-body_uv[2*j])+read(v,j)*(tile[2*i+1]-body_uv[2*j+1]);
        if(!isfinite(q.sq()) || q.sq()>1.e5)return 2;
        int s=key(floor(q.x/bucket),floor(q.y/bucket),floor(q.z/bucket));
        data[i]={j,bins[s],q};bins[s]=i;
    }
    for(int i=0;i<nf;++i){
        auto& t=data[i];V p=t.centre;
        int x=floor(p.x/bucket-.5),y=floor(p.y/bucket-.5),z=floor(p.z/bucket-.5);
        hits[i]=-1;
        double best=.00448; // exclude grazing numerical contact within 20 micrometres
        for(int k=z;k<=z+1;k++)for(int l=y;l<=y+1;l++)for(int a=x;a<=x+1;a++){
            for(int m=bins[key(a,l,k)];m>=0;m=data[m].next){
                const T& s=data[m];int j=s.owner;
                if(j==t.owner || (p-s.centre).sq()>limit*limit)continue;
                V d=p-read(pos,j);
                double h=abs(read(normal,j).dot(d));
                if(h>=best)continue;
                double ux=read(u,j).dot(d)+body_uv[2*j],uz=read(v,j).dot(d)+body_uv[2*j+1];
                int lo=m?ends[m-1]:0,hi=ends[m];
                if(lo<0 || hi>nloop || lo>=hi)return 3;
                double x0=rest[2*corner[hi-1]],z0=rest[2*corner[hi-1]+1];
                bool valid=true;
                for(int b=lo;b<hi;++b){
                    double x1=rest[2*corner[b]],z1=rest[2*corner[b]+1];
                    if((x1-x0)*(uz-z0)-(z1-z0)*(ux-x0)<-1.e-10){valid=false;break;}
                    x0=x1;z0=z1;
                }
                if(valid){hits[i]=j;best=h;}
            }
        }
    }
    return 0;
}
