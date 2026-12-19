#pragma once
#include "math.hpp"
// Rigid, riveted roof cassette. Angular momentum is carried in world space.
// dtheta is a world rotation increment linearized during the XPBD sweeps.
// Global X/Y/Z initial axes correspond to width, span and roof normal.
struct Cassette {
  static constexpr double mass = 530., hx = 1.49, hy = 3.40, hz = .18;
  static constexpr double im = 1. / mass;
  // Include the underside Warren truss in the section's rotary inertia.
  static constexpr V I{mass * (hy * hy + .34 * .34) / 3,
                       mass * (hx * hx + .34 * .34) / 3,
                       mass * (hx * hx + hy * hy) / 3};
  V x, v, L, u = X, t = Y, n = Z, prev, spin, freeSpin;
  V toWorld(V a) const { return u * a.x + t * a.y + n * a.z; }
  V toLocal(V a) const { return {u.dot(a), t.dot(a), n.dot(a)}; }
  V inv(V a) const {
    return u * (u.dot(a) / I.x) + t * (t.dot(a) / I.y) + n * (n.dot(a) / I.z);
  }
  V inertia(V a) const {
    return u * (u.dot(a) * I.x) + t * (t.dot(a) * I.y) + n * (n.dot(a) * I.z);
  }
  V at(V arm) const { return x + arm + spin.cross(arm); }
  V response(V arm, V f) const { return f * im + inv(arm.cross(f)).cross(arm); }
  void apply(V arm, V dp) {
    x += dp * im;
    spin += inv(arm.cross(dp));
  }
  void predict(double dt) {
    prev = x;
    v = v * exp(-.10 * dt) - Z * (G * dt);
    x += v * dt;
    L = L * exp(-.19 * dt);
    freeSpin = spin = inv(L) * dt;
  }
  void finish(double dt) {
    v = (x - prev) / dt;
    L += inertia(spin - freeSpin) / dt;
    double theta = spin.norm();
    if (theta > 1.e-12) {
      V axis = spin / theta;
      auto rotate = [&](V a) {
        return a * cos(theta) + axis.cross(a) * sin(theta) +
               axis * (axis.dot(a) * (1 - cos(theta)));
      };
      t = rotate(t).unit();
      u = rotate(u);
      n = u.cross(t).unit();
      u = t.cross(n);
    }
    spin = {};
  }
};
struct Attachment {
  int left, right, code;
  V arm1, arm2;
  double limit, comp, throwLimit;
  bool broken = false;
  V lambda{}, r1{}, r2{};
};
struct DeckHit {
  int id;
  V arm, normal, origin;
  double gap, alpha, lambda = 0;
  V friction{};
};
struct Stop {
  int id, node, id2;
  V arm, other, n;
  double initial, lambda = 0;
};
template <class Op> inline V solve3(Op f, V rhs) {
  V a = f(X), b = f(Y), c = f(Z);
  V d = b.cross(c);
  double det = d.dot(a);
  if (abs(det) < 1.e-23)
    throw runtime_error("singular connection");
  return V{d.dot(rhs), c.cross(a).dot(rhs), a.cross(b).dot(rhs)} / det;
}
