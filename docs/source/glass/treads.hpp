#pragma once
// Contact field of the same 18 tyres that appear on the aircraft. For the
// one-way glazing pass only; this does NOT alter the solved steel or gear.
// Local s=distance along axle, rho=distance from rolling axis, metres.
#include "aircraft.hpp"
namespace tread {
inline bool enabled=false,rolling=false;
inline double rubber(double s,double rho){
    // Conservative crown over the three tread bands at 0 and +/-88 mm,
    // then two normalized shoulder planes, sidewall and brake hub.
    double depth=max({s-.281, (rho-.682+.89*s*s)*.89,
        (rho-.651+(s-.190)*1.08)*.679,
        (rho-.593+(s-.244)*3.27)*.292});
    double hub=max(s-.328,rho-.347);
    return min(depth,hub);
}
struct Wheel {
    double distance=8.;
    double dy=0;
};
inline Wheel nearest(V p,double nose){
    double x=abs(p.x-offsetX),a=nose-p.y;
    Wheel r;
    auto group=[&](double axle,double station,bool pair){
        double station0=station;
        if(pair && a>station+.68)station0+=1.36;
        double s=pair?abs(abs(x-axle)-.48):abs(x-axle);
        double dy=station0-a,dz=p.z-.66;
        double g=rubber(s,sqrt(dy*dy+dz*dz));
        if(g<r.distance)r={g,dy};
    };
    if(a<17.)group(.44,6.,false);
    else {group(5.3,26.,true);group(2.,29.,true);}
    return r;
}
inline double zone(V p,double y,double previous){
    if(p.z>=1.89 || p.z<-.7 || abs(p.x-offsetX)>7.2)return previous;
    double a=y-p.y;
    if(a<3.5 || (a>8.5 && a<23.5) || a>32.86)return previous;
    Wheel r=nearest(p,y);
    // Above the wheels retain the envelope for the struts. The actual
    // oleo starts between the two wheels of a pair (not at a tyre centre).
    double x=abs(p.x-offsetX);
    auto leg=[&](double X,double A){
        return max(sqrt(square(x-X)+square(a-A))-.155,.607-p.z);
    };
    double strut=a<17.?leg(.44,6.):min(leg(5.3,26.),leg(2.,29.));
    return min({r.distance,strut,max(previous,1.411-p.z)});
}
inline V speed(V at,double y,double advance){
    if(rolling && at.z<1.4 && abs(at.x-offsetX)<7.2){
        Wheel g=nearest(at,y);
        if(g.distance<.045){
            // Centre translation plus omega x r, omega=(-V/.66,0,0).
            // Normal speed matches the translation on an axisymmetric tyre.
            return V{0.,advance*at.z/.66,-advance*g.dy/.66};
        }
    }
    return Y*advance;
}
} // tread
