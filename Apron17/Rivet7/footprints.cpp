// Audit only: exact convex-polygon clipping on the actual world-space
// lower rings exported to Blender. Independent of the placement algorithm.
// Report summed *pair area*, never confuse this with a union under triples.
#include <vector>
#include <cmath>
#include <algorithm>
#include <cstdint>
#include <unordered_map>
using namespace std;
struct XY{
    double x,y;
    XY operator-(XY b)const{return{x-b.x,y-b.y};}
    XY operator+(XY b)const{return{x+b.x,y+b.y};}
    XY operator*(double k)const{return{x*k,y*k};}
    double cross(XY b)const{return x*b.y-y*b.x;}
};
struct Poly{
    XY v[4];double left=1e9,right=-1e9,low=1e9,high=-1e9;
    int ix=0,iy=0,z=0;
    long long key(int x=0,int y=0,int h=0)const{
        return int64_t(ix+x)*1000000000LL+(iy+y)*10000LL+z+h;
    }
};
double area(XY *list,int n){
    double a=0;
    for(int i=2;i<n;++i)a+=(list[i-1]-list[0]).cross(list[i]-list[0]);
    return .5*a;
}
double clip(const Poly &a,const Poly &b){
    if(a.left>=b.right||b.left>=a.right||a.low>=b.high||b.low>=a.high)return 0.;
    XY lists[2][16];int size=4;copy(a.v,a.v+4,lists[0]);
    for(int e=0;e<4;++e){
        XY edge=b.v[(e+1)%4]-b.v[e];
        const XY *inp=lists[e%2];XY *out=lists[1-e%2];
        int m=0;XY last=inp[size-1];
        double d0=edge.cross(last-b.v[e]);
        for(int i=0;i<size;++i){
            XY next=inp[i];
            double d=edge.cross(next-b.v[e]);
            if((d0>=0)!=(d>=0))out[m++]=last+(next-last)*(d0/(d0-d));
            if(d>=0)out[m++]=next;
            d0=d;last=next;
        }
        if(m<3)return 0.;
        size=m;
    }
    return max(0.,area(lists[0],size));
}
extern "C" int inspect(const float *xyz,int n,double bottom,double step,double *s){
    vector<Poly> q(n);
    unordered_map<long long,vector<int>> buckets;
    for(int i=0;i<n;++i){
        Poly& p=q[i];const float* row=xyz+i*12;
        for(int k=0;k<4;++k){
            const float* point=row+k*3;
            p.v[k]={point[0],point[1]};
            p.left=min(p.left,p.v[k].x);p.right=max(p.right,p.v[k].x);
            p.low=min(p.low,p.v[k].y);p.high=max(p.high,p.v[k].y);
            if(abs(point[2]-row[2])>.000001)return 1;
        }
        if(area(p.v,4)<0)reverse(p.v,p.v+4);
        double a=area(p.v,4);
        if(!(a>0)||p.right-p.left>.092||p.high-p.low>.092)return 2;
        s[0]+=a;
        p.ix=(int)floor((p.left+p.right)*5.);
        p.iy=(int)floor((p.low+p.high)*5.);
        p.z=(int)round((row[2]-bottom)/step);
        if(p.z<0||p.z>=256||abs(row[2]-bottom-p.z*step)>.000002)return 3;
        s[1]=max(s[1],double(p.z+1));
        buckets[p.key()].push_back(i);
    }
    for(int i=0;i<n;++i){
        const Poly &a=q[i];
        double support=0;
        for(int h=(a.z>0?-1:0);h<=0;h++)
            for(int k=-1;k<=1;++k)for(int l=-1;l<=1;++l){
                auto hit=buckets.find(a.key(k,l,h));
                if(hit==buckets.end())continue;
                for(int j:hit->second){
                    if(!h&&j>=i)continue;
                    double overlap=clip(a,q[j]);
                    if(h==-1)support+=overlap;
                    else if(overlap>1.e-12){
                        s[2]++;s[3]+=overlap;
                    }
                }
            }
        if(a.z>0){s[4]++;if(support<1.e-12)s[5]++;}
    }
    return 0;
}
