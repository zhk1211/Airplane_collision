// Rivet 7: late-stage packing for resting quads. The dynamic particle
// solve owns contact times and waking. This pass only arranges *resting*
// facets. Roll over a short footprint, settle onto the first occupied
// support, and fall again if a carrier is knocked out from underneath.
// Assumptions: planar concrete, constant sheet thickness, no rocking.
// Input from landing.py only: oriented footprints, then sleep/wake events.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <limits>
#include <stdexcept>
#include <unordered_map>
#include <vector>
using namespace std;
struct XY{
    float x,y;
    XY operator-(XY p)const{return {x-p.x,y-p.y};}
    float dot(XY p)const{return x*p.x+y*p.y;}
};
constexpr float H=.092f; // > 2 * max circumradius + tolerance
constexpr float margin=.00006f;
struct Foot{
    XY point[4],normal[4];
    float lower[4],radius=0;
    void setup(){
        for(int k=0;k<4;k++){
            XY d=point[(k+1)%4]-point[k];
            float s=std::sqrt(d.dot(d));
            if(s<.000004f)throw runtime_error("Degenerate die");
            normal[k]={-d.y/s,d.x/s};
            lower[k]=point[k].dot(normal[k]);
            for(auto p:point)
                if(p.dot(normal[k])<lower[k]-1.e-6f)throw runtime_error("Not convex");
            radius=max(radius,sqrtf(point[k].dot(point[k])));
        }
        if(2*radius+margin>=H)throw runtime_error("Enlarge footprint bin");
    }
    // CCW: an outside half-plane of one polygon separates the pair.
    bool outside(const Foot &other,XY delta)const{
        for(int k=0;k<4;k++){
            XY n=normal[k];
            float d=lower[k]-margin-delta.dot(n);
            if(other.point[0].dot(n)<d && other.point[1].dot(n)<d &&
               other.point[2].dot(n)<d && other.point[3].dot(n)<d)return true;
        }
        return false;
    }
};
struct Chip{
    Foot shape;XY p{};
    int level=-1,src=-1;
    bool crosses(const Chip& c,XY at)const{
        XY d=c.p-at;
        float rad=shape.radius+c.shape.radius+margin;
        if(d.dot(d)>rad*rad)return false;
        return !shape.outside(c.shape,d)&&!c.shape.outside(shape,at-c.p);
    }
};
struct Bin{
    int x,y;
    Bin(XY v):x(int(floorf(v.x/H))),y(int(floorf(v.y/H))){}
    uint64_t key(int i=0,int j=0)const{
        return (uint64_t(uint32_t(x+i))<<32)|uint32_t(y+j);
    }
};
struct Event{int at,id;XY p;};
struct Update{int key;XY p;int level;};
static_assert(sizeof(Event)==16&&sizeof(Update)==16);
vector<Chip> chips;
unordered_map<uint64_t,vector<int>> cells;
vector<Update> writes;
vector<int> changed,removed;
int tick=-1;
uint64_t arrivals=0,wakes=0,lowers=0,checks=0;
double distance2=0,peakshift=0;
int top=0;

template<class Visit> void around(XY p,Visit run){
    Bin center(p);
    for(int j=-1;j<=1;++j)for(int i=-1;i<=1;++i){
        auto it=cells.find(center.key(i,j));
        if(it==cells.end())continue;
        for(int id:it->second)run(id);
    }
}
void write_state(int id){
    auto &c=chips[id];
    if(c.src>=0&&writes[c.src].key==1024*id+tick){
        writes[c.src].level=c.level;
        return;
    }
    c.src=int(writes.size());
    writes.push_back({1024*id+tick,c.p,c.level});
}
void unlink(int id){
    auto& a=chips[id];if(a.level<0)throw runtime_error("Wake before settlement");
    auto &bin=cells.at(Bin(a.p).key());
    auto it=find(bin.begin(),bin.end(),id);
    if(it==bin.end())throw runtime_error("Missing die");
    *it=bin.back();bin.pop_back();
    a.level=-1;
    removed.push_back(id);wakes++;
}
void lower(){
    // Only an object with a footprint intersecting one changed layer can
    // lose support. A cascade strictly decreases the sum of occupied levels.
    while(!removed.empty()){
        int id=removed.back();removed.pop_back();
        auto &a=chips[id];
        around(a.p,[&](int j){
            auto &b=chips[j];
            if(j==id||b.level<1||!a.crosses(b,a.p))return;
            int level=0;
            around(b.p,[&](int k){
                auto &c=chips[k];
                if(c.level>=level&&c.level<b.level&&b.crosses(c,b.p))level=c.level+1;
            });
            if(level==b.level)return;
            b.level=level;write_state(j);lowers++;
            removed.push_back(j);changed.push_back(j);
        });
    }
}
void put(int id,XY goal){
    auto &a=chips[id];
    if(a.level!=-1)throw runtime_error("Repeated settlement");
    float best=1.e20f;int chosen=0;XY dest=goal;
    // Locate the topmost actual intersecting polygon. Explore a small disk
    // for a lower resting site; no insertion underneath an existing slab.
    unsigned int seed=uint32_t(id)*2654435761u;
    float baseAngle=float(seed>>8)*3.7450703e-7f;
    for(int q=0;q<27;++q){
        float d=q?(.018f*sqrtf(float(q))):0.f;
        if(d>=best)break;
        float ang=baseAngle+q*2.39996323f;
        XY p={goal.x+cosf(ang)*d,goal.y+sinf(ang)*d};
        int layer=0;
        around(p,[&](int j){
            auto &b=chips[j];
            if(b.level>=layer && a.crosses(b,p))layer=b.level+1;
        });
        float score=d+.041f*layer;
        if(score<best){best=score;chosen=layer;dest=p;}
        if(!layer)break;
    }
    if(chosen>=255)throw runtime_error("Stack out of bounds");
    top=max(chosen,top);
    XY shift=dest-goal;double d2=shift.dot(shift);
    distance2+=d2;peakshift=max(peakshift,sqrt(d2));
    a.level=chosen;a.p=dest;cells[Bin(dest).key()].push_back(id);
    write_state(id);changed.push_back(id);arrivals++;
}
void audit(bool all=false){
    auto test=[](int i){
        const auto &a=chips[i];
        if(a.level<0)return;
        bool supported=a.level==0;
        around(a.p,[&](int j){
            auto &b=chips[j];
            if(i==j||(b.level!=a.level&&b.level!=a.level-1))return;
            if(!a.crosses(b,a.p))return;
            if(b.level==a.level)throw runtime_error("Resting solids intersect");
            supported=true;
        });
        if(!supported)throw runtime_error("Floating prism");
        checks++;
    };
    if(all)for(int i=0;i<int(chips.size());++i)test(i);
    else for(int i:changed)test(i);
    changed.clear();
}
int main(int argc,char **argv){
    if(argc!=3)return 2;
    ifstream src(argv[1],ios::binary);
    int n=0;src.read((char*)&n,4);
    if(!src||n<1||n>1000000)return 3;
    chips.resize(n);
    for(auto &c:chips){
        src.read((char*)c.shape.point,sizeof(XY)*4);
        if(!src)return 4;
        c.shape.setup();
    }
    Event e;
    bool entering=false;
    while(src.read((char*)&e,sizeof(e))){
        if(e.at!=tick){
            lower();audit();
            if(e.at<=tick||e.at>=1024)return 5;
            tick=e.at;entering=false;
        }
        if(e.id<0){
            if(entering||e.id< -n)return 6;
            unlink(-e.id-1);
        }else{
            if(e.id>=n||!isfinite(e.p.x)||!isfinite(e.p.y))return 7;
            if(!entering){lower();entering=true;}
            put(e.id,e.p);
        }
    }
    if(src.gcount()!=0||!arrivals)return 8;
    lower();audit(true);
    ofstream dst(argv[2],ios::binary);
    dst.write((char*)writes.data(),sizeof(Update)*writes.size());
    dst.flush();
    if(!dst)return 9;
    printf("%llu %llu %llu %llu %d %.9g %.9g\n",(unsigned long long)arrivals,
       (unsigned long long)wakes,(unsigned long long)lowers,(unsigned long long)checks,
       top+1,sqrt(distance2/arrivals),peakshift);
}
