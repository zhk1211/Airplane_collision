#pragma once
// Two independent inboard shafts: one rotational DOF per fan, hub fixed to
// the frozen airframe. The outer fans are outside the curtain footprint.
// There is no brake link from wheels to shafts. Parameters are illustrative,
// NOT measurements of a specific engine or a model of its control system.
#include "aircraft.hpp"
namespace shaft {
inline bool enabled=false;
constexpr double inertia=318.;    // effective kg m²
constexpr double nominal=49.;     // rad/s
struct Rotor {
    double angle=0.,omega=nominal;
    double transfer=0.,work=0.,drive=0.,error=0.,dissipation=0.;
    int count=0;
    void advance(double dt,bool failed){
        // Nominal drive balances quadratic air drag at free-running speed.
        // The damaged port engine coasts with no drive after the pulse.
        double alpha=.46*nominal*((failed?0.:1.)-square(omega/nominal));
        angle+=(omega+.5*dt*alpha)*dt;
        omega+=dt*alpha;
        drive+=inertia*dt*alpha;
        if(!(omega>0.&&omega<1.04*nominal))throw runtime_error("Outside spool range");
    }
    double response(V h,V d)const{return square(h.cross(d).y)/inertia;}
    void impact(V h,V impulse,double lost){
        double j=h.cross(impulse).y;
        double old=omega;
        omega-=j/inertia;
        if(omega<=0||lost< -1.e-7)throw runtime_error("Unstable shaft contact");
        transfer+=j;
        work+=.5*(old+omega)*j;
        error=max(error,abs(inertia*(omega-nominal)+transfer-drive));
        dissipation+=lost;++count;
    }
};
inline Rotor fans[2];
} // namespace shaft
