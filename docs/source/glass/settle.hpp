#pragma once
// Included in namespace frost. A resting footprint is a conservative convex
// hull of the interlocked set, not a circle. Only settled chips are indexed.
// Waking removes the support and can set off a cascade of local settling.
namespace bed {
constexpr double base=.0025,pitch=.00924,cell=.173,margin=.00019;
struct Site {
    Poly v,axis;
    vector<double> height;
    P centre;
    int layer=-1;
    unsigned stamp=0;
    void footprint(const Frag& f){
        v.clear();axis.clear();height.clear();
        for(P q:f.boundary){
            V r=f.p.offset(q);
            v.push_back({r.x,r.y});
        }
        if(f.p.normal().z>0)reverse(v.begin(),v.end());
        P last=v.back();
        for(P p:v){
            P d=p-last;
            P n=P{-d.z,d.x}*(1./d.length());
            axis.push_back(n);height.push_back(p.dot(n));
            last=p;
        }
    }
    bool inside(P p)const{
        for(size_t j=0;j<v.size();j++)if(p.dot(axis[j])<height[j])return false;
        return true;
    }
    bool disjoint(const Site& b,P delta)const{
        for(size_t j=0;j<v.size();j++){
            double h=height[j]-axis[j].dot(delta)-margin;
            bool sep=true;
            for(P p:b.v)if(p.dot(axis[j])>=h){sep=false;break;}
            if(sep)return true;
        }
        return false;
    }
};
vector<Site> pile;
unordered_map<uint64_t,vector<int>> bins;
unsigned stamp=1;
int high=0,placed=0,woken=0,settled=0,support=0,audits=0;
double shift2=0,peak=0,jump=0;
uint64_t code(int i,int j){return (uint64_t(uint32_t(i))<<32)|uint32_t(j);}
template<class F> void keys(P p,double rad,F run){
    int i0=int(floor((p.x-rad)/cell)),i1=int(floor((p.x+rad)/cell));
    int j0=int(floor((p.z-rad)/cell)),j1=int(floor((p.z+rad)/cell));
    for(int i=i0;i<=i1;i++)for(int j=j0;j<=j1;j++)run(code(i,j));
}
template<class F> void nearby(int id,P p,F run){
    const Frag& a=bodies[id];
    Site& s=pile[id];
    ++stamp;
    keys(p,a.rad+margin,[&](uint64_t k){
        auto it=bins.find(k);if(it==bins.end())return;
        for(int j:it->second){
            if(j==id||pile[j].stamp==stamp)continue;
            Site& b=pile[j];b.stamp=stamp;
            P d=b.centre-p;
            if(d.dot(d)>square(a.rad+bodies[j].rad+margin))continue;
            if(!s.disjoint(b,d)&&!b.disjoint(s,d*(-1)))run(j);
        }
    });
}
double surface(V a){
    auto it=bins.find(code(int(floor(a.x/cell)),int(floor(a.y/cell))));
    if(it==bins.end())return base;
    int l=0;
    for(int j:it->second){
        auto& b=pile[j];if(b.layer<l)continue;
        P d=P{a.x,a.y}-b.centre;
        if(d.dot(d)<square(bodies[j].rad)&&b.inside(d))l=b.layer+1;
    }
    return base+l*pitch;
}
bool clear(const Frag& f,P xy,int level){
    V at{xy.x,xy.z,base+half+level*pitch};
    if(infill_envelope(at,nose)>1.65*f.rad+.04)return true;
    if(infill_envelope(at,nose)<.021)return false;
    for(P h:f.boundary)if(infill_envelope(at+f.p.offset(h),nose)<.018)return false;
    return true;
}
void wake(int id){
    auto& s=pile[id];
    if(s.layer<0)throw runtime_error("Wake while not sleeping");
    keys(s.centre,bodies[id].rad+margin,[&](uint64_t k){
        auto& list=bins.at(k);
        auto it=find(list.begin(),list.end(),id);
        if(it==list.end())throw runtime_error("Bed index corrupt");
        *it=list.back();list.pop_back();
    });
    vector<pair<int,int>> changed{{id,s.layer}};
    s.layer=-1;woken++;
    while(!changed.empty()){
        int i=changed.back().first,old=changed.back().second;changed.pop_back();
        vector<int> above;
        nearby(i,pile[i].centre,[&](int j){if(pile[j].layer==old+1)above.push_back(j);});
        for(int j:above){
            Site& a=pile[j];int seat=0;
            nearby(j,a.centre,[&](int k){
                if(pile[k].layer<a.layer)seat=max(seat,pile[k].layer+1);
            });
            if(seat==a.layer)continue;
            changed.emplace_back(j,a.layer);
            a.layer=seat;bodies[j].p.x.z=base+half+a.layer*pitch;settled++;
        }
    }
}
bool park(Frag& q){
    Site& s=pile[q.id];
    if(s.layer!=-1)throw runtime_error("Repeat placement");
    s.footprint(q);P goal{q.p.x.x,q.p.x.y},best;
    int level=-1;double score=1.e6;
    double phi=q.id*2.39996323;
    bool rake=mutual::mode&32;
    for(int k=0;k<(rake?22:15);k++){
        double d=(rake?.027:.020)*sqrt(k);if(d>=score)break;
        P point=goal+dir(phi+k*2.39996323)*d;
        int target=0;
        nearby(q.id,point,[&](int j){target=max(target,pile[j].layer+1);});
        double rise=abs(q.p.x.z-(base+half+pitch*target));
        // A narrow stack under the rim cannot support a horizontal CG.
        // Prefer lower nearby seats with smaller unsupported overhangs.
        double over=0.;
        if(rake && target>3){
            auto baseHere=surface({point.x,point.z,0.});
            over=max(0.,target*pitch+base-baseHere-.018);
        }
        double cost=d+.015*target+.56*rise+over*1.18;
        if(cost>=score||!clear(q,point,target))continue;
        score=cost;best=point;level=target;
        if(!level)break;
    }
    if(level<0){q.rest=10;return false;}
    double travel=(best-goal).length();
    double z=base+half+level*pitch;
    if(travel>.014 || abs(q.p.x.z-z)>.021){
        // Roll / slide over a few steps rather than teleporting to a low
        // pocket after coming to rest on an uneven pile. A loss of support
        // permits a fresh fall, not a snap to zero height.
        V step=V{best.x-q.p.x.x,best.z-q.p.x.y,0}.cap(rake?.0041:.0056);
        q.p.x+=step;q.p.x.z+=clamp(z-q.p.x.z,-.004,.008);
        q.rest=z<q.p.x.z-.025?8:40;
        return false;
    }
    peak=max(peak,travel);shift2+=square(travel);placed++;
    s.layer=level;s.centre=best;
    keys(best,q.rad+margin,[&](uint64_t k){bins[k].push_back(q.id);});
    high=max(high,level+1);
    jump=max(jump,abs(q.p.x.z-z));
    q.p.x={best.x,best.z,z};return true;
}
void audit(){
    for(int id:active)if(bodies[id].sleep){
        auto& s=pile[id];bool ok=s.layer==0;
        const Frag& a=bodies[id];
        if(s.layer<0||abs(a.p.x.z-(base+half+s.layer*pitch))>1.e-6||
            abs(a.p.x.x-s.centre.x)+abs(a.p.x.y-s.centre.z)>1.e-6)
            throw runtime_error("Missing or displaced sleeping contact");
        nearby(id,s.centre,[&](int i){
            if(s.layer==pile[i].layer)throw runtime_error("Overlapping static glass");
            if(s.layer==1+pile[i].layer)ok=true;
        });
        if(!ok)throw runtime_error("Unseated glass");
        if(s.layer)support++;
        audits++;
    }
}
} // namespace bed
