#pragma once
// Secondary glazing only. Inlet profile of the two visible inboard pods.
// In the translating frame +Y points out of the inlet; Y=0 is the lip plane.
// Never subtract a cavity from the wing/fuselage/strut or touch the steel SDF.
#include "aircraft.hpp"
#include "shaft.hpp"
namespace intake {
inline bool enabled=false;
inline double suction=0., surge=0., ignition=1.e6;
inline double ease(double a){a=span(a);return a*a*(3.-2.*a);}
inline V local(V p,double nose){
    double side=p.x<offsetX?-1.:1.;
    return p-V{offsetX+side*10.5,nose-21.,2.45};
}
inline double disk(double r){return -.508-.182*r;}
inline double zone(V p,double y,double previous){
    double axial=21.+p.y-y;
    if(axial < -1.34 || axial>1.42 || abs(p.z-2.45)>2.5 ||
       abs(abs(p.x-offsetX)-10.5)>2.5)return previous;
    V h=local(p,y);
    double r=sqrt(h.x*h.x+h.z*h.z);
    if(r>2.4)return previous;
    // Keep a narrow positive clearance margin to the actual lathed inner
    // wall, frontmost fan-blade sweep, conical spinner and outer chrome rim.
    double shell=max({1.242-r,r-1.632,axial-.038,-axial-1.335});
    double blades=max((axial-disk(r))*.9838,r-1.33);
    double spinner=max({r-.312,axial+.168,(axial+.123+.94*r)*.725});
    // The cavity is contained by the existing solid behind the blades.
    // Use CSG intersection rather than replacing the remainder of the craft.
    double hole=min({1.242-r,(axial-disk(r))*.9838,spinner});
    double cut=max(previous,hole);
    return min({cut,shell,blades,spinner});
}
inline bool rotor(V h){
    double r=sqrt(h.x*h.x+h.z*h.z);
    return h.y<-.095 && h.y>-.97 && r<1.233 &&
       (h.y<disk(r)+.056 || r<.325);
}
inline V surface(V p,double y,double speed,V initial){
    if(!enabled || p.z>4. || abs(abs(p.x-offsetX)-10.5)>1.3)return initial;
    V h=local(p,y);
    if(!rotor(h))return initial;
    if(shaft::enabled)return Y*speed+Y.cross(h)*shaft::fans[p.x>offsetX].omega;
    // The visible rotors use theta=2.6*nose. Rotation about +Y; no
    // sign reversal on deceleration. Friction limits momentum transfer.
    return Y*speed+Y.cross(h)*(2.6*speed);
}
// One-way artistic wind, not a turbine CFD solution. Alter air, not shard
// velocities. The existing face-normal quadratic drag and pressure-centre
// moment use the actual orientation and area-to-mass ratio of every cluster.
inline V wind(V p,double nose,double t,V ambient){
    if(!(suction>0.||surge>0.))return ambient;
    V h=local(p,nose);
    if(h.y>5.15 || h.y< -1.81 || h.x*h.x+h.z*h.z>3.58*3.58)return ambient;
    V lateral{h.x,0,h.z};
    double r=lateral.norm(),d=max(0.,h.y);
    double tau=p.x<offsetX?t-ignition:-2.;
    double inhale=1.-ease((tau+.048)/.055);
    double swell=ease(tau/.024)*(1.-ease((tau-.093)/.159));
    double cone=1.282+min(.49,d*.295);
    double gate=ease((cone+.56-r)/.876)*ease((5.15-d)/1.52)*ease((h.y+1.02)/.25);
    double mix=gate/(1.+.49*d*d);
    if(shaft::enabled){
        const auto& fan=shaft::fans[p.x>offsetX];
        double speed=fan.omega/shaft::nominal;
        // Finite inlet. No flow through the closed shell or rear nozzle,
        // and no added vector behind the inlet. After the short reversal
        // leaves the core the shaft still windmills, at reduced suction.
        double duct=ease((1.35-r)/.19);
        double opening=duct+(1.-duct)*ease((h.y-.01)/.37);
        double loss=1.-.78*ease((tau+.043)/.057);
        double induction=inhale+.55*ease((tau-.26)/.34);
        double pull=suction*speed*loss*induction*mix*opening;
        double wave=surge*swell*gate*opening/(1.+.34*d*d);
        double core=.59+.41*ease((1.05-r)/.63);
        return ambient+Y*(-37.*pull+72.*wave*core)
          +lateral*(-13.3*pull*ease((h.y+.15)/.95)+8.4*wave)
          +Y.cross(lateral)*(2.1*pull+3.4*wave);
    }
    double draw=suction*inhale*mix;
    double blow=surge*swell*gate/(1.+.18*d*d);
    // Converging streamlines feeding a finite disk, not a point attractor.
    V u=Y*(-67.*draw+85.*blow)
       +lateral*(-22.*draw*ease((h.y+.16)/.89)+12.*blow)
       +Y.cross(lateral)*(6.2*draw+8.1*blow);
    // Only immediately OUTSIDE the nacelle: entrainment of air from aft
    // around the lip. No path through the casing or suction at the nozzle.
    if(r>1.38 && h.y<1.19){
        double band=ease((r-1.38)/.42)*ease((3.58-r)/1.87)
            *ease((h.y+1.81)/1.45)*ease((1.19-h.y)/.73);
        u+=(Y*27.-lateral*(11.9*ease((h.y+.24)/.69)))*(band*inhale*suction);
    }
    return ambient+u;
}
} // namespace intake
