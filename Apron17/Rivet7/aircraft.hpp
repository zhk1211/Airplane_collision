#pragma once
#include "math.hpp"
// Local origin: foremost station of the loft. y positive INTO the hangar.
// Distances use smooth ellipsoid/capsule approximations for flight-deck and
// gear. Both engines, sweep, taper and dihedral use the actual render station
// dimensions.
inline double offsetX = .48;
inline double craft(V p, double nose) {
  double a = nose - p.y, x = abs(p.x - offsetX), z = p.z;
  if (a < -2)
    return -a;
  if (x > 35 || z > 12.5 || a > 42 || z < -2)
    return 2.;
  double d = 50;
  if (x < 5.4) {
    // Use actual loft radii: unlike the ellipsoid pair, the hump tapers off
    // behind station 13. A quadratic cap ensures a continuous leading normal.
    if (a < .65) {
      double mid = 5.875 - .07 * span(a / .65);
      double r2 = square(x) + square((z - mid) * 1.54 / 1.245);
      constexpr double A = 4.21, B = (A * .65 - 1.54 * 1.54) / (.65 * .65);
      d = (r2 - A * a + B * square(a)) / sqrt(4 * r2 + square(A - 2 * B * a));
    } else {
      struct Sec {
        double l, w, b, t;
      };
      static constexpr Sec st[] = {
          {.65, 1.54, 4.56, 7.05},  {1.45, 2.18, 3.99, 7.48},
          {2.6, 2.68, 3.46, 7.92},  {3.5, 2.95, 3.14, 8.65},
          {4.7, 3.14, 2.9, 9.65},   {6, 3.23, 2.77, 10.13},
          {7.6, 3.25, 2.75, 10.34}, {11, 3.25, 2.75, 10.32},
          {13, 3.25, 2.75, 10.17},  {16, 3.25, 2.75, 9.56},
          {18, 3.25, 2.75, 9.29},   {21, 3.25, 2.75, 9.25},
          {44, 3.25, 2.75, 9.25}};
      int j = 1;
      while (a > st[j].l)
        j++;
      Sec A = st[j - 1], B = st[j];
      double f = (a - A.l) / (B.l - A.l);
      auto c = [](Sec s) { return s.l < 2 ? .5 * (s.b + s.t) : 6.; };
      double mid = c(A) + (c(B) - c(A)) * f, w = A.w + (B.w - A.w) * f;
      double h =
          z >= mid ? A.t + (B.t - A.t) * f - mid : mid - A.b - (B.b - A.b) * f;
      d = (sqrt(square(x / w) + square((z - mid) / h)) - 1) * min(w, h);
    }
  }
  if (z < 5.3 && x < 8.) {
    auto gear = [&](double X, double A, double L) {
      double t = max(0., abs(a - A) - L);
      double strut =
          sqrt(t * t + square(x - X) + square(max({1.15 - z, z - 3.54, 0.}))) -
          .18;
      return min(strut,
                 max(abs(x - X) - .41, sqrt(t * t + square(z - .64)) - .674));
    };
    d = min(d, gear(.44, 6., 0));
    d = min(d, gear(2, 29.68, .78));
    d = min(d, gear(5.3, 26.68, .78));
  }
  if (a >= 16 && x < 33.2) {
    double sweep = 18.6 + .59 * x, chord = 11.9 - .292 * x;
    double wing = max({abs(z - 4.34 - .057 * x) - (.59 - .015 * x),
                       (sweep - a) * .86, (a - sweep - chord) * .96, 2 - x});
    d = min(d, wing);
    auto pod = [&](double X, double A, double Z) {
      double rad = sqrt(square(x - X) + square(z - Z));
      double nac =
          max({rad - 1.585 + .22 * max(0., a - A - 2), A - a, a - A - 5.2});
      return min(nac, max({abs(x - X) - .355, A + 1.9 - a, a - A - 6.3,
                           Z + .65 - z, z - (4.45 + .057 * X)}));
    };
    d = min({d, pod(10.5, 21, 2.45), pod(19, 26, 3.18)});
  }
  return d;
}
inline V normal(V p, double y) {
  constexpr double e = .001;
  return V{craft(p + X * e, y) - craft(p - X * e, y),
           craft(p + Y * e, y) - craft(p - Y * e, y),
           craft(p + Z * e, y) - craft(p - Z * e, y)}
      .unit();
}
