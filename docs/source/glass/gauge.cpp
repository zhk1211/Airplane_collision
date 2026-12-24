// Separate camera-mesh audit for the profiled tyres and the actual clearance.
// Include the initial audit unchanged, replacing only its probe function.
#include "treads.hpp"
#include "intake.hpp"
#include "duct.hpp"
static double measured(V p,double nose){
    double d=tread::zone(p,nose,craft(p,nose));
    if(intake::enabled)d=intake::zone(p,nose,d);
    return duct::enabled?duct::channel(p,nose,d):d;
}
extern "C" int inletcheck(){
    offsetX=.44;
    intake::enabled=true;
    // Check a meridian and many azimuths of the chrome inlet, inner wall,
    // cone and the foremost possible point on each of the rotating blades.
    for(double x:{-10.5,10.5})for(int k=0;k<60;k++){
        double q=k*6.28318530718/60.;
        V o{offsetX+x,9.,2.45};
        V ray{cos(q),0.,sin(q)};
        auto inside=[&](double a,double r){return measured(o+ray*r+Y*a,30.)<=1.e-6;};
        for(auto ar:vector<pair<double,double>>{{.02,1.30},{0.,1.347},{-.012,1.423},
          {-.062,1.49},{-.16,1.539},{-.335,1.573},{.021,1.304},{-.19,1.267},
          {-.5,1.282},{-1.1,1.335},{-.21,.016},{-.28,.14},{-.5,.257},{-.87,.294}})
            if(!inside(ar.first,ar.second))return 1;
        for(int i=0;i<=120;i++){
            double r=.21+(1.313-.21)*i/120.;
            if(!inside(-.68-.19*r+.205*.695,r))return 2;
        }
        if(inside(-.36,.84)||!inside(-.81,.84)||inside(.145,1.42))return 3;
    }
    return 0;
}
extern "C" int channelcheck(){
    int code=inletcheck();if(code)return code;
    duct::enabled=true;
    for(double side:{-10.5,10.5})for(double dz:{-.055,0.,.055}){
        V tip{offsetX+side+.1335,30.-22.8774,4.84+dz};
        if(measured(tip,30.)>-.045)return 6;
        if(abs(measured(tip+Z*.0001,30.)-measured(tip-Z*.0001,30.))>.000201)return 7;
    }
    // The moving foil is an impulse surface, NOT a stationary wall.
    // Verify only the fixed part: shroud, core radii, tail lip, liner.
    for(double x:{-10.5,10.5})for(int k=0;k<60;k++){
        double q=k*6.28318530718/60.;
        V o{offsetX+x,9.,2.45},ray{cos(q),0.,sin(q)};
        auto at=[&](double d,double r){return measured(o+ray*r-Y*d,30.);};
        for(auto ar:vector<pair<double,double>>{{.76,.294},{1.52,.527},{2.51,.752},
            {3.18,.946},{3.42,.935},{4.37,.89},{3.421,1.28},{3.416,1.254},
            {3.23,1.387},{1.1,1.335},{2.86,1.279}})
            if(at(ar.first,ar.second)>.001)return 4;
        if(ray.z<0)for(double d=.18;d<4.6;d+=.077)
            if(at(d,1.114)<.075)return 5;
    }
    return 0;
}
#define craft measured
#include "measure8.cpp"
#undef craft
extern "C" void vertices(int size,const float* xyz,double nose,double* out){
    offsetX=.44;
    for(int j=0;j<size;j++){
        V p=point(xyz,j);double a=nose-p.y;
        out[j]=(a>40.||p.z>12.5||a<-.5)?1.e6:measured(p,nose);
    }
}
extern "C" int testtyre(){
    // Lathe stations of the visible tyre, raised ribs, drum and hub.
    double s[]={.24,.276,.244,.190,.124,.104,.016,.26,.283,.324};
    double r[]={.311,.472,.58,.644,.663,.665,.665,.339,.252,.122};
    for(double x:{-.44,.44,-5.78,-4.82,4.82,5.78,-2.48,-1.52,1.52,2.48}){
        double start=abs(x)<1?6.:abs(x)<3?29.:26.;
        for(int k=0;k<(abs(x)<1?1:2);++k)for(int sign:{-1,1}){
            double y=33.-start-k*1.36;
            for(int j=0;j<10;j++)for(int a=0;a<96;a++){
                double q=a*6.283185307179586/96;
                V p{offsetX+x+sign*s[j],y+r[j]*cos(q),.66+r[j]*sin(q)};
                if(measured(p,33.)>1.e-6)return j+1;
            }
        }
    }
    tread::rolling=true;
    for(double x:{-.44,.44}){
        V p{offsetX+x,27.,0.};
        if(tread::speed(p,33.,10.).norm()>1.e-8)return 12;
        p.z=1.32;
        if(abs(tread::speed(p,33.,10.).y-20.)>1.e-7)return 13;
    }
    return 0;
}
