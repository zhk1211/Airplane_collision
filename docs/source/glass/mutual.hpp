#pragma once
// Moving glass / glass contact. Included in namespace frost only, after Frag.
// Temporal broad phase: evaluate each live pair at most once per tick.
// Narrow phase: test selected material centroids against the OTHER sheet's
// Voronoi atlas, not against the convex hull of the entire piece.
namespace mutual {
int mode=0;
struct Address {
    P site;
    int level[3];
};
// A material-space match across a newly free edge. Only the two pieces
// which once shared this very edge can collide through this constraint.
struct Rim {
    int a,b;
    P site,out;
    double extent;
};
vector<vector<Rim>> rim;
vector<Rim> release;
vector<Address> atlas[nPanel];
vector<Poly> samples;
struct Proxy {
    V n,r;
    V up;
    V shift;
    double lift=0.,height=0.;
    double restPlane=-1.;
    bool bearing=false;
    double reach=0,omega=0;
    int mark=-1;
};
vector<Proxy> proxy;
// Linearized non-penetration for two loose parts and a stationary /
// translating support. Split regularisation does not enter their velocities.
struct Limit { int a,b; V axis; double distance,moveA; };
vector<Limit> limits;
struct Log {
    uint64_t neighbours=0,tested=0,contacts=0,mixed=0,approaching=0,hard=0,anticipated=0;
    double normalWork=0,biasWork=0,slipWork=0,maxAngular=0,maxLinear=0,peak=0;
    uint64_t stacked=0;
    double lift=0,maxLift=0;
    uint64_t patches=0,pairPatches=0,pads=0,supported=0;
    uint64_t rimCount=0,rimHit=0,rimIter=0;
    double rimLoss=0,rimPeak=0;
    double angularWork=0,externalWork=0,angularError=0;
} log;
// Distributed normal and friction tractions exert a residual couple about
// the impact point. Lump their dissipation into a finite torsion/rolling
// radius. In contrast to a global spin throttle there is no drag in flight
// from this term, and the two bodies exchange equal and opposite moments.
void couple(Frag& a,Frag* b,double normalImpulse,double radius){
    V dw=b?a.w-b->w:a.w;
    double magnitude=dw.norm();
    if(magnitude<1.e-7||radius<=0.||normalImpulse<=0.)return;
    V axis=dw/magnitude;
    V sa=a.tensor(axis),sb=b?b->tensor(axis):V{};
    double inv=axis.dot(sa+sb);
    // Up to, but never beyond, zero relative angular speed on this axis.
    double j=min(.92*magnitude/inv,normalImpulse*radius);
    double dissipated=j*(magnitude-.5*j*inv);
    if(!(dissipated>=0. && isfinite(dissipated)))throw runtime_error("Bad patch work");
    a.w-=sa*j;
    log.patches++;
    if(b){
        b->w+=sb*j;log.angularWork+=dissipated;
        if((++log.pairPatches%241)==1 || j>.03){
            V err=a.inertia(sa*j)-b->inertia(sb*j);
            log.angularError=max(log.angularError,err.norm());
        }
    }else log.externalWork+=dissipated;
}
void prepare(const Tiling& t){
    int pane=t.pane;
    if(!atlas[pane].empty())throw runtime_error("Repeat pane");
    size_t start=samples.size();
    samples.resize(bodies.size());proxy.resize(bodies.size());
    if(mode&4096)rim.resize(bodies.size());
    atlas[pane].reserve(N);
    for(const Cell& c:t.tiles){
        atlas[pane].push_back({c.site,{c.group[0],c.group[1],c.group[2]}});
        for(int id:c.group)if(id>=0)samples[id].push_back(c.centroid-bodies[id].c);
        if(mode&4096){
            for(size_t k=0;k<c.poly.size();k++){
                int other=c.neighbour[k];if(other<0)continue;
                const auto& peer=t.tiles[other];
                P p=c.poly[k],q=c.poly[(k+1)%c.poly.size()],v=q-p;
                if(v.dot(v)<square(.0037))continue;
                // Material cells have CCW winding. Pick the first hierarchy
                // level at which the two sides have distinct owners.
                for(int j=0;j<3;j++){
                    int a=c.group[j],b=peer.group[j];
                    if(a==b)continue;
                    if(a<b && a>=0){
                        double len=v.length();P normal=P{v.z,-v.x}*(1./len);
                        if(normal.dot(peer.site-c.site)<0.)throw runtime_error("Bad edge orientation");
                        int parent=bodies[a].parent;
                        if(parent!=bodies[b].parent)throw runtime_error("Non-sibling limit");
                        Rim e{a,b,(p+q)*.5,normal,len};
                        if(parent<0)release.push_back(e);
                        else rim[parent].push_back(e);
                        log.rimCount++;
                    }
                    break;
                }
            }
        }
    }
    for(size_t id=start;id<samples.size();id++){
        auto& all=samples[id];
        if(all.empty())throw runtime_error("Missing contact samples");
        if(all.size()<=20)continue;
        // Deterministic farthest point sampling of the true, possibly
        // nonconvex footprint. Retain a spread from the interior to the rim.
        vector<double> dis(all.size(),1.e12);
        Poly selected;
        size_t index=0;double close=1.e8;
        for(size_t j=0;j<all.size();j++){
            double a=all[j].dot(all[j]);
            if(a<close){index=j;close=a;}
        }
        while(selected.size()<28 && selected.size()<all.size()){
            P p=all[index];selected.push_back(p);
            double best=0.;
            for(size_t j=0;j<all.size();j++){
                P q=all[j]-p;
                dis[j]=min(dis[j],q.dot(q));
                if(dis[j]>best){best=dis[j];index=j;}
            }
            if(best<.00122 && selected.size()>=12)break;
        }
        all.swap(selected);
    }
}
// The physical boundaries are the perpendicular bisectors of the original
// sites. The +/-2 stencil includes every possible nearest neighbour over
// the jittered lattice (sub-0.11 mm topology welds remain approximate).
inline bool owns(const Frag& f,V delta){
    double x=f.p.u.dot(delta),z=f.p.v.dot(delta);
    if(x*x+z*z>square(f.rad))return false;
    P uv=f.c+P{x,z};
    if(abs(uv.x)>W || abs(uv.z)>H)return false;
    int i=int((uv.x+W)/dx),j=int((uv.z+H)/dz);
    const auto& list=atlas[f.pane];
    double best=1.e10;int owner=-1;
    for(int y=max(0,j-2);y<=min(Vv-1,j+2);y++){
        for(int a=max(0,i-2);a<=min(U-1,i+2);a++){
            auto& s=list[y*U+a];P d=s.site-uv;
            double e=d.dot(d);
            if(e<best){best=e;owner=s.level[f.level];}
        }
    }
    return owner==f.id;
}

constexpr int hashSize=1<<18;
constexpr double width=.21;
struct Link {int id,next;};
vector<Link> links;
int heads[hashSize];
unsigned key(int i,int j,int k){
    return (unsigned(i)*73856093u^unsigned(j)*19349663u^unsigned(k)*83492791u)&(hashSize-1);
}
struct Contact {
    V x,n;
    double gap=0,score=-1;
    void check(Frag& a,Frag& b,double sign, double support,double travel){
        V nb=proxy[b.id].n;
        V delta=a.p.x-b.p.x;
        V relative=a.v-b.v;
        // Avoid radius false positives along the receiving plane normal.
        if(abs(delta.dot(nb))>a.rad+travel+support)return;
        double skin=(mode&8)?.0025:.00001;
        bool floor=abs(nb.z)>.987 && abs(proxy[a.id].n.z)>.987 && a.rest>0 && b.rest>0;
        for(P sample:samples[a.id]){
            V r=a.p.offset(sample),d=delta+r;
            double h=d.dot(nb);
            double gap0=abs(h)-support;
            if(gap0>travel+skin)continue;
            V vel=relative+a.w.cross(r)-b.w.cross(d);
            V normal=nb*(h<0.?-1.:1.);
            if(floor && abs(h)<.001){
                bool above=a.p.x.z>b.p.x.z || (a.p.x.z==b.p.x.z && a.id>b.id);
                normal=Z*(above?1.:-1.);
            }
            double speed=vel.dot(normal);
            if(gap0+speed*dt>skin && (!(mode&8)||gap0>=-.0002))continue;
            double severity=-gap0-min(0.,speed)*dt;
            if(severity<=score)continue;
            // First-order speculative contact: a fast shard may cross an
            // entire 9 mm sheet between two time samples. Test the location
            // of entry, not only the position at the beginning or end.
            double time=gap0>0.?min(dt,gap0/max(.00001,-speed)):0.;
            if(!owns(b,d+vel*time))continue;
            x=a.p.x+r-normal*(.5*max(0.,abs(h)+half*(support/half-2.)));
            n=normal*sign;gap=gap0;score=severity;
        }
    }
};
void react(Frag& a,Frag& b,V ra,V rb,V impulse,bool verify){
    if(!verify){a.apply(ra,impulse);b.apply(rb,impulse*(-1));return;}
    V va=a.v,vb=b.v,wa=a.w,wb=b.w;
    a.apply(ra,impulse);b.apply(rb,impulse*(-1));
    V pa=(a.v-va)/a.inv,pb=(b.v-vb)/b.inv;
    V da=a.inertia(a.w-wa)-ra.cross(pa);
    V db=b.inertia(b.w-wb)-rb.cross(pb);
    log.maxLinear=max(log.maxLinear,(pa+pb).norm());
    log.maxAngular=max(log.maxAngular,(da+db).norm());
}
void unseat(int parent){
    if(!(mode&4096))return;
    auto& q=rim[parent];
    release.insert(release.end(),q.begin(),q.end());
}
void rims(){
    auto keep=[](const Rim& link){
        const Frag& a=bodies[link.a];const Frag& b=bodies[link.b];
        if(!a.alive || !b.alive || a.sleep || b.sleep)return false;
        if(tick-max(a.wake,b.wake)>41)return false;
        V r=a.arm(link.site),s=b.arm(link.site);
        if((a.p.x+r-b.p.x-s).sq()>.0009 || a.p.normal().dot(b.p.normal())<.903)return false;
        return true;
    };
    release.erase(remove_if(release.begin(),release.end(),[&](const Rim& q){return !keep(q);}),release.end());
    for(size_t j=0;j<release.size();++j){
        const auto& e=release[tick&1?j:release.size()-j-1];
        Frag& a=bodies[e.a];Frag& b=bodies[e.b];
        V na=a.p.normal(),nb=b.p.normal();
        V n=(na+nb).unit();
        V r=a.arm(e.site),s=b.arm(e.site);
        V d=b.p.x+s-a.p.x-r;
        double open=abs(n.dot(d));
        if(open>thick+.0001)continue;
        V side=(a.p.offset(e.out)+b.p.offset(e.out)).unit();
        V tangent=side.cross(n).unit();
        double slip=abs(d.dot(tangent));
        if(slip>e.extent || d.dot(side)<-.013)continue;
        log.rimIter++;
        double gap=d.dot(side);
        // No cohesion: never pull neighbouring pieces towards each other.
        // In the tangent construction a half-open initial slit is allowed.
        r+=d*.5;s-=d*.5;
        double speed=(b.vel(s)-a.vel(r)).dot(side);
        if(speed>=0 || gap+dt*speed>.00017)continue;
        double fraction=span(1.-open/thick)*span(1.-slip/e.extent);
        double weight=a.weight(r,side)+b.weight(s,side);
        double jn=(.18+.55*fraction)*(-speed-max(0.,gap)*hz)/weight;
        if(jn<1.e-8)continue;
        react(a,b,r,s,side*(-jn),(++log.rimHit%233)==1);
        log.rimPeak=max(log.rimPeak,jn);
        log.rimLoss+=jn*(-speed-.5*weight*jn);
    }
}
void pair_contact(Frag& a,Frag& b){
    auto& A=proxy[a.id];auto& B=proxy[b.id];
    V d=a.p.x-b.p.x;
    if(abs(d.z)>A.r.z+B.r.z || abs(d.x)>A.r.x+B.r.x || abs(d.y)>A.r.y+B.r.y)return;
    double travel=A.reach+B.reach;
    if(d.sq()>square(a.rad+b.rad+travel+thick))return;
    // Intact shared edges have their own compliant constraints. Do not
    // treat the coincident release state as an infinite collision impulse.
    if(a.pane==b.pane && tick-max(a.wake,b.wake)<3)return;
    bool rolling=mode&32;
    // A loose granular bed should not behave like a sequence of perfectly
    // elastic pair collisions. Moving contacts remain enabled until both
    // sheets have loaded the bed; then they share the ground support pass.
    if((mode&128) && a.rest>0 && b.rest>0 && max(a.p.x.z,b.p.x.z)<.37 &&
            abs(a.v.z)<.68 && abs(b.v.z)<.68)return;
    if(!(mode&256) && rolling && a.rest>6 && b.rest>6 && min(a.p.x.z,b.p.x.z)<.085 &&
       abs(A.n.z)>.92 && abs(B.n.z)>.92 && max(a.v.sq(),b.v.sq())<.55)return;
    if(!(mode&256) && mode&16 && a.rest>4 && b.rest>4 && abs(A.n.z)>.925 && abs(B.n.z)>.925)
        return; // accumulated sliding support is handled by the footprint bed
    log.neighbours++;
    double tilt=min(1.,abs(A.n.dot(B.n)));
    double sine=sqrt(max(0.,1.-tilt*tilt));
    double support=half*(1.+tilt)+.00009;
    if(abs(d.dot(B.n))>sine*a.rad+support+travel ||
       abs(d.dot(A.n))>sine*b.rad+support+travel)return;
    travel=min(travel,dt*((a.v-b.v).norm()+A.omega+B.omega)+.00013);
    log.tested++;
    Contact c;
    if(a.area<=b.area){
        c.check(a,b,1.,support,travel);
        if(c.score<0. || b.area<6*a.area)c.check(b,a,-1.,support,travel);
    }else{
        c.check(b,a,-1.,support,travel);
        if(c.score<0. || a.area<6*b.area)c.check(a,b,1.,support,travel);
    }
    if(c.score<0.)return;
    V ra=c.x-a.p.x,rb=c.x-b.p.x,n=c.n;
    double vel=(a.vel(ra)-b.vel(rb)).dot(n);
    if((mode&128) && min(a.p.x.z,b.p.x.z)<.33 && max(a.p.x.z,b.p.x.z)<.47){
        // Gravel hitting a loaded layer loses energy at the contact patch
        // instead of re-launching the bottom piece or catching a moving rim
        // from its back side. Floor contact takes the missing reaction.
        bool upper=a.p.x.z>b.p.x.z;
        Frag& low=upper?b:a;
        Frag& high=upper?a:b;
        if(low.rest>1 && abs(low.p.normal().z)>.86 && high.v.z<-.08 &&
                abs(n.z)>.47 && vel<-.08){
            V axis=upper?Z:Z*(-1.);
            // The contact requires the upper centre to be moving down AND
            // the two actual points to approach in the supported direction.
            double closing=(a.vel(ra)-b.vel(rb)).dot(axis);
            if(closing<-.08){n=axis;vel=closing;}
        }else if(low.rest>0 && high.v.z>-.36 && vel>-2.65)return;
    }
    if(mode&8){
        bool contactSurface=A.up.dot(B.up)>.82;
        bool foot=(mode&256) && max(a.p.x.z,b.p.x.z)<.39 &&
            min(abs(A.n.z),abs(B.n.z))>.51 && abs(n.z)>.51;
        if(foot){
            // Depth along the gravity axis at this actual material point.
            // Set the order by height, not the sign of a penetrated corner.
            bool above=a.p.x.z>b.p.x.z || (a.p.x.z==b.p.x.z && a.id>b.id);
            Frag& low=above?b:a;
            Frag& high=above?a:b;
            Proxy& pad=above?A:B;
            V axis=above?Z:Z*(-1.);
            double gap=(support+c.gap)*copysign(1.,axis.dot(n));
            double dz=(support-gap)/abs(n.z);
            if(c.gap<.00012 && dz>.00005){
                double dy=min(.0107,dz*.79);
                limits.push_back({a.id,b.id,axis,dy,above?1.:0.});
                // Stable support is inherited only across a near-static
                // patch. An airborne stack or a passing chip cannot rest.
                if(low.rest>1 && abs(low.v.z)<.51 && abs(high.v.z)<.94 &&
                   low.p.x.z<.266 && abs(low.p.normal().z)>.82 && abs(high.p.normal().z)>.69){
                    pad.bearing=true;log.pads++;
                }
            }
            // Never drive an inverted rim deeper after it has crossed.
            if(axis.dot(n)<0.){n=axis;vel=(a.vel(ra)-b.vel(rb)).dot(axis);}
            if(a.rest>0 && b.rest>0 && vel>-.97)return;
        }else if(tilt>.859 && c.gap<-.00008){
            double positive=a.inv/(a.inv+b.inv);
            V axis=n;
            double depth=-c.gap;
            if(contactSurface){
                // A consistent lower-to-upper ordering prevents a stack of
                // three or more wet chips from being compressed back into
                // two alternately chosen layers on consecutive ticks.
                bool above=A.height>B.height || (A.height==B.height && a.id>b.id);
                positive=above?1.:0.;
                axis=above?A.up:B.up*(-1.);
                depth=support-(support+c.gap)*axis.dot(n);
                if(rolling){
                    bool floor=axis.z*axis.z>.997 && min(a.p.x.z,b.p.x.z)<.53;
                    double slip=floor && min(a.rest,b.rest)>2?.39:.94;
                    limits.push_back({a.id,b.id,axis,min(.0127,depth*slip),positive});
                }else if(!(mode&16) || min(a.rest,b.rest)<2)
                    limits.push_back({a.id,b.id,axis,min(.0127,depth*.94),positive});
            }else if(tilt>.975 && abs(vel)<2.5)
                limits.push_back({a.id,b.id,axis,min(.004,depth*.46),positive});
        }
        // Avoid jamming slow edge contacts with a spurious normal impulse
        // when geometry crossed between samples. Friction on the floor and
        // fuselage is still computed in the ordinary contact pass.
        if(vel>-(contactSurface?.91:.24))return;
        if(tilt<.85 && vel>-1.6 && c.gap<-.0005)return;
    }
    if(mode&4){
        // Split the correction of nearly coplanar layers from restitution.
        // Both surfaces are pressing on a common support (floor or moving
        // aircraft). Use support-relative order, not a world-Z correction
        // for everything. A lower layer remains against the substrate.
        if(tilt>.84 && A.up.dot(B.up)>.84){
            bool above=A.height>B.height || (A.height==B.height&&a.id>b.id);
            Proxy& upper=above?A:B;
            if(c.gap<-.00025){
                double dy=max(0.,-c.gap-.00018);
                upper.lift=max(upper.lift,min(.0055,.72*dy));
            }
            if(vel>-.33 || (a.rest>0 && b.rest>0 && vel>-1.1))return;
            n=above?A.up:B.up*(-1.);
            vel=(a.vel(ra)-b.vel(rb)).dot(n);
        }else if(vel>-.036)return;
    }
    double inv=a.weight(ra,n)+b.weight(rb,n);
    // Separation bias is bounded, never an unbounded penalty spring.
    double target=c.gap>0.?-c.gap*hz:min(.53,.21*hz*max(0.,-c.gap-.00018));
    if(mode&12)target=-max(0.,c.gap)*hz;
    if(vel<-.5 && c.gap<=.0005)target=max(target,-.117*vel);
    double impulse=.94*(target-vel)/inv;
    if(impulse<1.e-7)return;
    ++log.contacts;
    if(a.pane!=b.pane)log.mixed++;
    if(vel<0)log.approaching++;
    if(c.gap>0)log.anticipated++;
    double work=impulse*(vel+impulse*inv*.5);
    if(work>0)log.biasWork+=work;
    else log.normalWork-=work;
    log.peak=max(log.peak,impulse);
    bool verify=(log.contacts%61)==1 || impulse>4.;
    react(a,b,ra,rb,n*impulse,verify);
    V lateral=a.vel(ra)-b.vel(rb);lateral-=n*lateral.dot(n);
    if(lateral.sq()>1.e-9){
        double speed=lateral.norm();V axis=lateral/speed;
        double frictionMass=a.weight(ra,axis)+b.weight(rb,axis);
        double tangential=min(((mode&12)?.123:.234)*impulse,speed/frictionMass);
        react(a,b,ra,rb,axis*(-tangential),verify);
        log.slipWork+=tangential*(speed-.5*tangential*frictionMass);
    }
    if(mode&64){
        double radius=min(.035,sqrt(min(a.area,b.area)/3.14159265));
        // Largest for near-parallel plates, narrow for a rim collision.
        couple(a,&b,impulse,radius*(.074+.178*tilt*tilt));
    }
    if(vel<-1.88 && impulse>.085){
        // A very small chip should not shatter a heavy pane just because
        // their approach speed was high. Use each body's velocity change.
        auto mark=[&](Frag& f,V r,V dir){
            double speed=min(-vel,impulse*f.inv);
            if(speed>f.best){f.best=speed;f.hit=r;f.axis=dir;f.hitKind=4;}
        };
        mark(a,ra,n);mark(b,rb,n*(-1));
        tap(4,a.id,c.x,impulse);
        log.hard++;
    }
}
void step(){
    if(mode&4096)rims();
    fill(heads,heads+hashSize,-1);
    links.clear();limits.clear();
    // Only awake bodies here. A sleeping piece belongs to the footprint
    // stack; do not repeatedly charge its mass or apply free-body torque.
    for(int id:active){
        Frag& f=bodies[id];
        if(f.sleep)continue;
        auto& a=proxy[id];
        a.mark=-1;
        V n=f.p.normal(),p=f.p.x;
        a.n=n;
        if(mode&12){
            a.lift=0.;a.up={};a.shift={};a.bearing=false;
            if(p.z<.63 && abs(n.z)>.91){
                a.up=Z;a.height=p.z;
            }else if(p.z>.63){
                double g=infill_envelope(p,nose);
                if(g<.24){
                    V direction=infill_gradient(p,nose);
                    if(abs(n.dot(direction))>.89){a.up=direction;a.height=g;}
                }
            }
        }
        a.omega=f.w.norm()*f.rad;
        a.reach=(f.v.norm()+a.omega)*dt+.00022;
        auto span0=[&](double q){
            return f.rad*sqrt(max(0.,1.-q*q))+abs(q)*half+a.reach;
        };
        V r={span0(n.x),span0(n.y),span0(n.z)};a.r=r;
        int i0=floor((p.x-r.x)/width),i1=floor((p.x+r.x)/width);
        int j0=floor((p.y-r.y)/width),j1=floor((p.y+r.y)/width);
        int k0=floor((p.z-r.z)/width),k1=floor((p.z+r.z)/width);
        for(int k=k0;k<=k1;k++)for(int j=j0;j<=j1;j++)for(int i=i0;i<=i1;i++){
            unsigned h=key(i,j,k);
            for(int q=heads[h];q>=0;q=links[q].next){
                int other=links[q].id;
                if(id==other||proxy[other].mark==id)continue;
                proxy[other].mark=id;
                pair_contact(f,bodies[other]);
            }
            links.push_back({id,heads[h]});heads[h]=int(links.size())-1;
        }
    }
    if(mode&4)for(int id:active){
        auto& q=bodies[id];auto& a=proxy[id];
        if(!q.sleep && a.lift>0.){
            q.p.x+=a.up*a.lift;
            log.lift+=a.lift;log.stacked++;log.maxLift=max(log.maxLift,a.lift);
        }
    }
    if(mode&8){
        for(int pass=0;pass<4;pass++){
            for(size_t k=0;k<limits.size();k++){
                auto& c=limits[pass&1?limits.size()-1-k:k];
                V& a=proxy[c.a].shift;V& b=proxy[c.b].shift;
                double remaining=c.distance-(a-b).dot(c.axis);
                if(remaining<=0.)continue;
                a=(a+c.axis*(remaining*c.moveA)).cap(.0093);
                b=(b-c.axis*(remaining*(1.-c.moveA))).cap(.0093);
            }
        }
        for(int id:active){
            auto& q=bodies[id];auto& a=proxy[id];
            if(q.sleep || a.shift.sq()<1.e-14)continue;
            q.p.x+=a.shift;
            if((mode&256) && a.bearing && a.shift.z>.000035){
                a.restPlane=q.p.x.z+q.low(Z).z;log.supported++;
            }else if(mode&16 && a.shift.z>.0003 && a.up.z>.999 && q.rest>0 &&
                    (!(mode&32) || (q.p.x.z<.097 && q.rest<12)))
                a.restPlane=q.p.x.z+q.low(Z).z;
            double d=a.shift.norm();
            log.lift+=d;log.stacked++;log.maxLift=max(log.maxLift,d);
        }
    }
}
void report(ofstream& out){
    out<<"pairMode "<<mode<<"\npairNeighbours "<<log.neighbours<<"\npairNarrow "<<log.tested
       <<"\npairContacts "<<log.contacts<<"\npairCrossPane "<<log.mixed
       <<"\npairClosing "<<log.approaching<<"\npairFast "<<log.anticipated<<"\npairHard "<<log.hard
       <<"\npairNormalJ "<<log.normalWork<<"\npairFrictionJ "<<log.slipWork
       <<"\npairBiasJ "<<log.biasWork<<"\npairMaxNs "<<log.peak
       <<"\npairPerror "<<log.maxLinear<<"\npairLerror "<<log.maxAngular<<"\n";
    out<<"pairLiftCount "<<log.stacked<<"\npairLiftTotal "<<log.lift
       <<"\npairLiftMax "<<log.maxLift<<"\n";
    if(mode&64)out<<"patchCount "<<log.patches<<"\npairPatches "<<log.pairPatches
       <<"\npairRollingJ "<<log.angularWork<<"\nbaseRollingJ "<<log.externalWork
       <<"\npairSpinError "<<log.angularError<<"\n";
    if(mode&256)out<<"dynamicPads "<<log.pads<<"\ndynamicRest "<<log.supported<<"\n";
    if(mode&4096)out<<"pairRims "<<log.rimCount<<"\nrimTests "<<log.rimIter
        <<"\nrimHit "<<log.rimHit<<"\nrimJ "<<log.rimLoss<<"\nrimMaxNs "<<log.rimPeak<<"\n";
    if(!isfinite(log.peak) || log.maxLinear>1.e-7 || log.maxAngular>1.e-6||log.angularError>1.e-6)
        throw runtime_error("Contact momentum violation");
}
} // mutual
