#pragma once
// Nested, crack-compatible partitions in material space. The tiny tiles
// are quadrature/geometry, NOT independent particles. A separation at any
// depth follows existing tile edges. SI metres, x horizontal, z upwards.
#include <map>
#include <set>
#include <unordered_map>
#include <tuple>
#include <queue>
namespace frost {
constexpr int U=78, Vv=96, N=U*Vv;
constexpr double dx=2*W/U,dz=2*H/Vv;
struct Cell {
    P site,centroid;
    double area=0;
    Poly poly;
    vector<int> vertex, neighbour;
    int group[3]={-1,-1,-1};
};
struct Tiling {
    vector<Cell> tiles;
    vector<P> UV;
    int pane;
    explicit Tiling(int p):tiles(N),pane(p) {
        Rand r(672109+191*p);
        for(int j=0;j<Vv;j++)for(int i=0;i<U;i++)
            tiles[j*U+i].site={-W+(i+r.u(.049,.951))*dx,-H+(j+r.u(.049,.951))*dz};
        // An interior vertex is identified by its three defining sites. At
        // a wall one or both of the sites are replaced by negative indices.
        map<array<int,3>,int> lookup;
        double sum=0;
        for(int k=0;k<N;k++){
            Cell& t=tiles[k];int i=k%U,j=k/U;
            Poly poly=window();
            vector<int> nodes;
            for(int y=max(0,j-3);y<=min(Vv-1,j+3);y++)
              for(int x=max(0,i-3);x<=min(U-1,i+3);x++){
                int m=y*U+x;if(m==k)continue;
                P d=tiles[m].site-t.site;
                if(d.dot(d)>square(.115))continue;
                poly=clip(poly,t.site+d*.5,d*(-1));
                nodes.push_back(m);
              }
            if(poly.size()<3)throw runtime_error("Degenerate cell");
            for(int e=0;e<int(poly.size());++e){
                P a=poly[e],b=poly[(e+1)%poly.size()],q=(a+b)*.5;
                int tag=-10;
                if(abs(q.x+W)<1.e-10)tag=-1;
                else if(abs(q.x-W)<1.e-10)tag=-2;
                else if(abs(q.z+H)<1.e-10)tag=-3;
                else if(abs(q.z-H)<1.e-10)tag=-4;
                else{
                    double best=1.e-9,dd=(q-t.site).dot(q-t.site);
                    for(int m:nodes){
                        P d=q-tiles[m].site;
                        double score=abs(d.dot(d)-dd);
                        if(score<best){best=score;tag=m;}
                    }
                }
                if(tag==-10)throw runtime_error("Missing Voronoi neighbour");
                t.neighbour.push_back(tag);
            }
            for(size_t e=0;e<poly.size();++e){
                array<int,3> key{k,t.neighbour[e],t.neighbour[(e+poly.size()-1)%poly.size()]};
                sort(key.begin(),key.end());
                auto loc=lookup.emplace(key,int(UV.size()));
                if(loc.second)UV.push_back(poly[e]);
                int id=loc.first->second;
                if((UV[id]-poly[e]).length()>1.e-7)throw runtime_error("Seam mismatch");
                t.vertex.push_back(id);
                t.poly.push_back(UV[id]);
            }
        }
        // Near-cocircular sites can create submicron edges. Weld close
        // triples (or the four sides of a collapsed Voronoi vertex) ONCE,
        // in material space, before inertia, ownership or float export.
        constexpr double eps=.000105;
        map<pair<int,int>,vector<int>> buckets;
        vector<P> unique;
        vector<int> remap;
        for(P q:UV){
            int i=int(floor(q.x/eps)),j=int(floor(q.z/eps)),found=-1;
            for(int y=j-1;y<=j+1;y++)for(int x=i-1;x<=i+1;x++){
                auto it=buckets.find({x,y});if(it==buckets.end())continue;
                for(int id:it->second)if((unique[id]-q).length()<eps)found=id;
            }
            if(found==-1){
                found=int(unique.size());unique.push_back(q);
                buckets[{i,j}].push_back(found);
            }else{
                if(abs(abs(q.x)-W)<1.e-9)unique[found].x=q.x;
                if(abs(abs(q.z)-H)<1.e-9)unique[found].z=q.z;
            }
            remap.push_back(found);
        }
        UV.swap(unique);
        for(auto& t:tiles){
            auto v=t.vertex,n=t.neighbour;
            t.vertex.clear();t.neighbour.clear();t.poly.clear();
            for(size_t j=0;j<v.size();j++){
                int id=remap[v[j]];
                if(id==remap[v[(j+1)%v.size()]])continue;
                t.vertex.push_back(id);t.neighbour.push_back(n[j]);t.poly.push_back(UV[id]);
            }
            Measure m(t.poly); t.area=m.area; t.centroid=m.c;sum+=t.area;
            if(m.area<1.e-6)throw runtime_error("Short area");
        }
        if(abs(sum-4*W*H)>1.e-8)throw runtime_error("Missing glass");
    }

    // Warped, multiplicatively weighted cells for the long fractures.
    // Components are walked on the actual edge graph, so two disconnected
    // islands sharing a nearest site can never fly as one body.
    vector<vector<int>> cut(const vector<int>& group,int level,Rand& rng)const {
        double net=0;for(int a:group)net+=tiles[a].area;
        if(group.size()<2)return {group};
        int count;
        if(level==0) count=int(rng.u(38,72));
        else if(level==1) count=clamp(int(1.7+net/rng.u(.010,.034)),2,42);
        else count=clamp(int(1.3+net/rng.u(.0021,.0059)),2,16);
        count=min(int(group.size()),count);
        vector<pair<P,double>> seeds;
        // Best-of-k dart throwing, softer near the free edges.
        for(int j=0;j<count;j++){
            P at;double best=-1;
            for(int trial=0;trial<5;trial++){
                P p=tiles[group[rng.gen()%group.size()]].site;
                double d=1.e9;
                for(auto& q:seeds){P w=p-q.first;d=min(d,w.dot(w));}
                if(d>best){at=p;best=d;}
            }
            if(best>0)seeds.emplace_back(at,rng.u(.51,1.78));
        }
        const double r=sqrt(net/count), ax=rng.u(.81,1.19), k=rng.u(0,6.28);
        int owner[N];for(int c:group){
            P p=tiles[c].centroid;
            double u=p.x/r,v=p.z/r;
            P h=p+P{sin(4.3*v+2*u+k)+.41*sin(9*u-7*v),
                    cos(3.2*u-v-k)+.38*cos(7*u+8*v+k)}*(.103*r);
            double best=1.e12;
            for(size_t j=0;j<seeds.size();j++){
                P q=h-seeds[j].first;
                double s=(q.x*q.x*ax+q.z*q.z/ax)*seeds[j].second;
                if(s<best){owner[c]=int(j);best=s;}
            }
        }
        if(level==0) {
            // A small fraction of dice along a major opening are held
            // independently. They are carved OUT of their parent and not
            // emitted on top of it. Connectivity is rebuilt below.
            vector<int> border;
            for(int c:group){
                bool perim=false;
                int score=0;
                for(int n:tiles[c].neighbour){
                    if(n<0){perim=true;score++;}
                    else if(owner[c]!=owner[n])score++;
                }
                if(score>=2 || perim)border.push_back(c);
            }
            int target=int(rng.u(78,138)),k=count;
            for(int j=0;j<target;j++){
                int c=border[rng.gen()%border.size()];
                if(owner[c]>=count)continue;
                int id=owner[c];owner[c]=++k;
                for(int n:tiles[c].neighbour)if(n>=0 && owner[n]==id && rng.u()<.45)owner[n]=k;
            }
        }
        vector<vector<int>> parts;
        // For non-root levels check membership before looking at owner[].
        for(int c:group)if(owner[c]>=0){
            int goal=owner[c]; owner[c]=-1;
            parts.push_back({c});auto& set=parts.back();
            for(size_t q=0;q<set.size();q++){
                for(int n:tiles[set[q]].neighbour)if(n>=0&&
                    (!level||tiles[n].group[level-1]==tiles[c].group[level-1])&&owner[n]==goal){
                    owner[n]=-1;set.push_back(n);
                }
            }
        }
        if(parts.size()==1&&level>0&&group.size()>2){
            // A cut is optional; a non-partition never creates a child.
            return {group};
        }
        return parts;
    }
};
Poly hull(Poly a){
    sort(a.begin(),a.end(),[](P x,P y){return x.x==y.x?x.z<y.z:x.x<y.x;});
    a.erase(unique(a.begin(),a.end(),[](P a,P b){return a.x==b.x&&a.z==b.z;}),a.end());
    Poly b;
    for(int pass=0;pass<2;pass++){
        int n=int(b.size());
        for(P q:a){
            while(int(b.size())>n+1&&(b.back()-b[b.size()-2]).cross(q-b.back())<=1.e-12)b.pop_back();
            b.push_back(q);
        }
        b.pop_back();reverse(a.begin(),a.end());
    }
    if(b.size()<3)throw runtime_error("Empty hull");
    return b;
}
} // namespace frost
