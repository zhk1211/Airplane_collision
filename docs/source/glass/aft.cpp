// Alternate glass-only contact field. The steel solve and its collision
// envelope remain byte-for-byte unchanged. No changes to the constitutive law.
#include "aircraft.hpp"

inline double extendedBody(V p, double nose) {
  const double a = nose - p.y;
  if (a <= 40.) return craft(p, nose);
  // All other solids end forward of this range (the far wing has ended).
  // The aft taper is lofted about z=6 by render.py from 40 to 52 m.
  // Stop before the upswept tail cone. Plates never approach that cone
  // in the solved interval (verify separately in aft.py).
  if (a > 52. || abs(p.x-offsetX) > 5.4) return 2.;
  struct Section { double width, bottom, top; };
  static constexpr Section stations[] = {
    {3.25, 2.75, 9.25}, {3.18, 2.98, 9.24},
    {2.90, 3.57, 9.19}, {2.39, 4.72, 9.08}
  };
  const double f=(a-40.)*.25;
  const int j=min(2, int(f));
  const auto A=stations[j], B=stations[j+1];
  auto mix=[=](double x,double y){return x+(y-x)*(f-j);};
  const double w=mix(A.width,B.width);
  const double h=p.z<6.?6.-mix(A.bottom,B.bottom):mix(A.top,B.top)-6.;
  return (hypot((p.x-offsetX)/w,(p.z-6.)/h)-1.) * min(w,h);
}

// Restrict substitution to the aircraft call in the single glazing TU.
#define craft extendedBody
#include "glass.cpp"
#undef craft
