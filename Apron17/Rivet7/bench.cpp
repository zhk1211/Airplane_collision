#define UNIT_CASE
#include "rods.cpp"
#include <cmath>
// A separate mechanical test jig. Does not call the crash driver.
void check(bool ok, const char *msg) {
  if (!ok)
    throw runtime_error(msg);
}
Model fixture(int n, int hz, int rounds) {
  Options o;
  o.hz = hz;
  o.rounds = rounds;
  Model a(o);
  a.line({0., 0., 3.}, {0., 0., 6.}, n, COLUMN, 230., 1.95e9, 5.25e6, 1.25e6,
         .021, .036, 115000, .115, .1585);
  return a;
}
double deflection(int n, int hz, int rounds, V load, double rotation) {
  // 3m simply supported shaft. Fix lateral displacement at both ends.
  Model a = fixture(n, hz, rounds);
  auto &c = a.lines[0];
  a.p.front().w = a.p.back().w = 0;
  for (auto &e : a.e)
    e.r = roll(e.r, e.t, rotation);
  const double q = 3000;
  for (int i = 0; i < .24 * hz; i++) {
    for (auto &p : a.p)
      if (p.w) {
        p.old = p.x;
        p.x += p.v * (a.dt * exp(-190 * a.dt)) +
               load * (q * 3 / 230. * a.dt * a.dt);
      }
    a.predictFrames();
    for (int it = 0; it < rounds; it++) {
      for (int j = 1; j < n; j++)
        a.flex(c, it % 2 ? j : n - j, false);
      a.stretch(c);
    }
    for (auto &p : a.p)
      if (p.w)
        p.v = (p.x - p.old) / a.dt;
    a.updateFrames();
  }
  return (a.p[n / 2].x - a.p[n / 2].rest).dot(load);
}
void section() {
  Model a = fixture(10, 1200, 28);
  auto c = a.lines[0];
  auto &h = a.h[4];
  auto load = [&](double v) {
    a.p[5].x = a.p[4].x + (Z * cos(v) + Y * sin(v)) * c.L;
    a.flex(c, 4, true);
  };
  load(.005);
  check(h.D == 0 && h.px == 0, "premature plasticity");
  load(.6);
  auto D = h.D, permanent = h.px;
  check(D > .01 && D < 1, "plastic damage");
  load(-permanent);
  for (int i = 0; i < 800; i++)
    load(-permanent);
  check(abs(h.D - D) < 1e-10, "damage while held");
  load(1.7);
  check(h.D >= 1 && a.e[3].b == a.e[4].a, "expected onset of separation");
  a.p[4].v = {2.2, -4.2, 3.8};
  a.split(4);
  check(a.e[3].b != a.e[4].a && h.cut && a.log.Merr < 1e-12 &&
            a.log.Perr < 1e-12,
        "split mismatch");
  a.e[4].spin = .20;
  a.twist(c, 4);
  check(a.e[3].spin == 0, "transmitted torque across fracture");
  auto &v = a.p[4];
  auto save = v.x;
  a.p[a.e[4].a].x += X;
  a.flex(c, 4, false);
  a.stretch(c);
  check((v.x - save).norm() < 1e-8, "ghost bond");
  cout << "{\"held_damage\":" << D << ",\"plastic_angle\":" << permanent
       << ",\"dm\":" << a.log.Merr << ",\"dp\":" << a.log.Perr << "}\n";
}
void twist() {
  Model a = fixture(10, 1200, 28);
  auto c = a.lines[0];
  for (auto &k : a.e)
    k.omega = 1.5;
  for (int i = 0; i < 120; i++) {
    a.predictFrames();
    for (int j = 1; j < c.n; j++)
      a.twist(c, j);
    a.updateFrames();
  }
  for (auto &k : a.e)
    check(abs(k.omega - 1.5) < 1e-8, "unphysical common spin damping");
  const double load = 2700;
  double T = (c.n - 1) * c.L * load / c.GJ;
  for (auto &k : a.e) {
    k.omega = 0;
    k.r = X;
  }
  a.e[0].invJ = 0;
  for (int i = 0; i < 300; i++) {
    a.e.back().omega += a.dt * load * a.e.back().invJ;
    a.predictFrames();
    for (int it = 0; it < a.cfg.rounds; it++)
      for (int j = 1; j < c.n; j++)
        a.twist(c, it % 2 ? j : c.n - j);
    a.updateFrames();
    for (auto &k : a.e)
      k.omega *= exp(-90 * a.dt);
  }
  double phi = angle(X, a.e.back().r, Z);
  cout << "{\"static_twist\":" << phi << ",\"target\":" << T << "}\n";
  check(abs(phi / T - 1) < .01, "torsion compliance");
}
int main() {
  cout << setprecision(10);
  section();
  twist();
  for (auto setup : vector<array<int, 3>>{{10, 1200, 28},
                                          {10, 1200, 56},
                                          {10, 2400, 28},
                                          {10, 2400, 56},
                                          {20, 4800, 28}}) {
    int n = setup[0], hz = setup[1], it = setup[2];
    double wide = deflection(n, hz, it, X, 0),
           strong = deflection(n, hz, it, Y, 0),
           turned = deflection(n, hz, it, X, M_PI / 2);
    double k = 5 * 3000. * 81 / 384.;
    cout << "{\"n\":" << n << ",\"hz\":" << hz << ",\"iterations\":" << it
         << ",\"weak\":" << wide << ",\"strong\":" << strong
         << ",\"swapped\":" << turned << ",\"ratio\":" << wide / strong
         << ",\"weak_ref\":" << k / 1.25e6 << ",\"strong_ref\":" << k / 5.25e6
         << "}\n";
    check(abs(turned / strong - 1) < 1e-6, "axis swap");
  }
}
