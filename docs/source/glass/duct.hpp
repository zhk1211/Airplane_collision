#pragma once
// Finite-pitch actuator disk model for the 29-blade inboard fans. The
// resolved hard surfaces are the annular liner, hub, core, pylon and nozzle;
// the moving blades are an impulse layer, NOT 29 static SDF obstructions.
// Explicit foil geometry below the exposure time is not resolved.
#include "intake.hpp"
namespace duct {
inline bool enabled=false;
constexpr double pitch=6.283185307179586/29.;
inline double inner(double d){
    if(d<.74)return .32;
    if(d<1.52)return .32+(d-.74)*.292;
    if(d<2.51)return .54776+(d-1.52)*.228;
    if(d<3.18)return .77348+(d-2.51)*.292;
    return max(.734,.96912-.048*(d-3.18));
}
inline double channel(V p,double y,double d){
    double depth=y-21.-p.y;
    // The strut extends above the nacelle (z = 5.13). Keep the entire
    // pylon and a halo of free air inside this narrow phase, otherwise a
    // glass corner can cross two different pylon caps within one timestep.
    if(depth< -1.08||depth>7.47||p.z>6.63||abs(abs(p.x-offsetX)-10.5)>2.57)return d;
    V q=intake::local(p,y);
    double r=sqrt(q.x*q.x+q.z*q.z);
    // Replace the solid pod rather than CSG subtracting a long blind bore.
    // Stations of the lips have identical counterparts in the lathed shell.
    double shell=max({1.236-r,r-1.638,(r-1.627+.092*(depth-1.99))*.995,
                       (r-1.551+.402*(depth-2.87))*.928,
                       -depth-.038,depth-3.445});
    double plug=max({r-.32,.168-depth,(.123+.94*r-depth)*.725,depth-.79});
    double core=max({.741-depth,.948*(r-inner(depth)),depth-4.696});
    double cone=max({4.38-depth,r-.715,.875*(r-.689+.373*(depth-4.41)),depth-5.411});
    double pylon=max({abs(q.x)-.388,1.83-depth,depth-6.37,.785+.208*(depth-2.)-q.z,
                      q.z-2.68});
    double post=max({abs(q.x)-.195,.524-depth,depth-3.47,1.314-q.z,q.z-1.91});
    double x=abs(p.x-offsetX),a=21.+depth;
    double sweep=18.6+.59*x, chord=11.9-.292*x;
    double wing=max({abs(p.z-4.34-.057*x)-(.59-.015*x),
                     (sweep-a)*.86,(a-sweep-chord)*.96,2.-x});
    return min({shell,plug,core,cone,pylon,post,wing});
}
inline V wind(V p,double nose,double speed,V prior){
    double depth=nose-21.-p.y;
    if(depth<.28||depth>6.75||abs(abs(p.x-offsetX)-10.5)>1.82)return prior;
    V h=intake::local(p,nose);
    double r=sqrt(h.x*h.x+h.z*h.z);
    if(r>1.73)return prior;
    double a=intake::ease((depth-.281)/.62)*intake::ease((6.75-depth)/2.98)
        *intake::ease((1.73-r)/.484);
    double omega=shaft::fans[p.x>offsetX].omega;
    double k=omega/shaft::nominal;
    V u=Y*(speed-41.2*k)+Y.cross(h)*(4.9*k)+V{h.x,0.,h.z}*(2.6*k);
    return prior+(u-prior)*a;
}
struct Encounter {
    V axis;
    double speed=0;
};
inline Encounter test(V pos,V velocity,double rad,double nose,double speed,double dt){
    V x=intake::local(pos,nose);
    if(x.y>-.4 || x.y< -1.07 || abs(x.x)>1.24)return {};
    double r=sqrt(x.x*x.x+x.z*x.z);
    if(r<.33 || r>1.246)return {};
    auto& shaft0=shaft::fans[pos.x>offsetX];
    V radial=V{x.x,0.,x.z}/r,tan=Y.cross(radial);
    double p=(r-.212)/1.093;
    double twist=.046*p+.431*p*p;
    double u=(x.y+.68+.19*r)/.1424;
    double edge=min(.073,.58*rad)/.1424;
    if(u< -edge||u>1.+edge)return {};
    // Relative angular travel in one step plus the projected shard width.
    // Intersect intervals on the periodic blade lattice, using a mean chord.
    double angle=atan2(x.z,x.x)+shaft0.angle-twist+.205*u;
    double radialSlope=.19*.205/.1424-(.046+.862*p)/1.093;
    double sweep=(shaft0.omega-velocity.dot(tan)/r+
             (.205/.1424)*(velocity.y-speed)+radialSlope*velocity.dot(radial))*dt;
    double window=(.013+.557*rad)/r+.5*abs(sweep);
    if(abs(remainder(angle-.5*sweep,pitch))>window)return {};
    // Forward travel of the rotor imparts aft motion to an intercepted
    // shard. At the end of the stroke any slowdown comes from the shaft
    // state and cannot reverse the pitch.
    V n=(tan-Y*(.205*r/.1424)-radial*(r*radialSlope)).unit();
    return {n,(Y*speed+tan*(r*shaft0.omega)-velocity).dot(n)};
}
} // namespace duct
