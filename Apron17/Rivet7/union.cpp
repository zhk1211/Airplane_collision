// Geometric union of projected convex prisms, no optical or visibility test.
// Projective coordinates (x*z,y*z,z) use the unit-square camera gate.
// Near clip against z=.10 before taking the convex hull. At each ordinate,
// horizontal intervals have analytic endpoints; only Y is quadrature.
#include <vector>
#include <algorithm>
#include <cmath>
#include <utility>
struct V{double x,y,z;};
struct P{
    double x,y;
    bool operator<(const P& b)const{return x==b.x?y<b.y:x<b.x;}
};
double turn(P a,P b,P c){return (b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x);}
using Range=std::pair<double,double>;
// Compute the measure of the *same* union in each rectangular bin. The
// integral below is authoritative; display quantization only happens later.
extern "C" int projected(const V* q,const int* n,int total,int vertices,int lines,double* result,
                         int nx,int ny,double* bins){
    if(total<0||lines<1||lines>32000||nx<1||ny<1||lines%ny||nx>4096)return 1;
    const V *stop=q+vertices;
    constexpr double near=.1;
    std::vector<std::vector<Range>> cross(lines);
    for(int k=0;k<total;k++){
        int m=n[k];
        if(m<3||m>24||q+2*m>stop)return 2;
        P p[128],hull[256];int size=0;
        auto edge=[&](V a,V b){
            if((a.z<near)==(b.z<near))return;
            double f=(near-a.z)/(b.z-a.z);
            p[size++]={(a.x+f*(b.x-a.x))/near,(a.y+f*(b.y-a.y))/near};
        };
        for(int i=0;i<2*m;i++){
            V a=q[i];
            if(!(std::isfinite(a.x)&&std::isfinite(a.y)&&std::isfinite(a.z)))return 3;
            if(a.z>=near)p[size++]={a.x/a.z,a.y/a.z};
            edge(a,q[i%m==m-1?i-m+1:i+1]);
            if(i<m)edge(a,q[i+m]);
        }
        q+=2*m;
        if(size<3)continue;
        std::sort(p,p+size);
        if(p[0].x>=1.||p[size-1].x<=0.)continue;
        int len=0;
        for(int i=0;i<size;i++){
            while(len>=2&&turn(hull[len-2],hull[len-1],p[i])<=0.)len--;
            hull[len++]=p[i];
        }
        int base=len;
        for(int i=size-2;i>=0;i--){
            while(len>base&&turn(hull[len-2],hull[len-1],p[i])<=0.)len--;
            hull[len++]=p[i];
        }
        if(--len<3)continue;
        double low=1.,high=0.;
        for(int i=0;i<len;i++){low=std::min(low,hull[i].y);high=std::max(high,hull[i].y);}
        int a=std::max(0,int(ceil(lines*low-.5))),b=std::min(lines,int(ceil(lines*high-.5)));
        for(int row=a;row<b;row++){
            double y=(row+.5)/lines,l=1.,r=0.;
            for(int j=0;j<len;j++){
                P x=hull[j],z=hull[j+1];
                if((x.y>y)==(z.y>y))continue;
                double u=x.x+(y-x.y)*(z.x-x.x)/(z.y-x.y);
                l=std::min(l,u);r=std::max(r,u);
            }
            l=std::max(0.,l);r=std::min(1.,r);
            if(r>l)cross[row].emplace_back(l,r);
        }
    }
    if(q!=stop)return 4;
    double sum=0.,merged=0.;
    for(int row=0;row<lines;++row){
        auto &list=cross[row];
        auto band=bins+nx*(row/(lines/ny));
        std::sort(list.begin(),list.end());
        double prev=0.;
        for(auto item:list){
            sum+=item.second-item.first;
            if(item.second>prev){
                double left=std::max(prev,item.first);
                merged+=item.second-left;
                double a=nx*left,b=nx*item.second;
                for(int j=int(a);j<nx&&j<b;++j)
                    band[j]+=std::min(b,j+1.)-std::max(a,double(j));
                prev=item.second;
            }
        }
    }
    result[0]=merged/lines; result[1]=sum/lines;
    for(int j=0;j<nx*ny;++j)bins[j]/=(lines/ny);
    return 0;
}

// Sum the signed tetrahedra on each closed polyhedron. Unlike thickness ×
// medial area this also handles the two *different* cap sizes of R7.5.
extern "C" double litres(const V* a,const int* n,int total,int vertices){
    const V *stop=a+vertices;
    double sum=0.;
    for(int k=0;k<total;++k){
        int m=n[k];
        if(m<3||m>24||a+2*m>stop)return -1;
        const V* b=a+m;
        auto offset=[&](V u){return V{u.x-a->x,u.y-a->y,u.z-a->z};};
        auto tet=[&](V u,V v,V w){
            u=offset(u);v=offset(v);w=offset(w);
            return (v.y*w.z-v.z*w.y)*u.x+(v.z*w.x-v.x*w.z)*u.y+(v.x*w.y-v.y*w.x)*u.z;
        };
        double one=0.;
        // The entire lower cap is incident to the local tetrahedron origin.
        for(int i=m-2;i>0;--i)one+=tet(b[m-1],b[i],b[i-1]);
        for(int i=0;i<m;++i){
            int j=(i+1)%m;
            one+=tet(a[i],b[i],b[j])+tet(a[i],b[j],a[j]);
        }
        if(!(one>0.))return -2;
        sum+=one;
        a+=2*m;
    }
    return a==stop?sum*(1000./6.):-3;
}
