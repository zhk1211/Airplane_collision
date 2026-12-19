// Rivet 7. Elastoplastic material lines, axial block solver, directional
// bending, viscous twist, cohesive hinges and unilateral impulses. V6 masses
// and timing.
#include "aircraft.hpp"
#include "canopy.hpp"
#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <numeric>
#include <set>
#include <string>
struct Pt {
  V x, old, v, rest;
  double m, w;
};
struct Edge {
  int a, b, id;
  V t, r; // material tangent and first director
  double invJ, omega = 0, spin = 0, lambda = 0;
};
struct Bend {                            // between edge i-1 and i
  double px = 0, py = 0, bx = 0, by = 0; // permanent turns & XPBD multipliers
  double phi = 0, T = 0, D = 0, open = 0;
  double strain[4] = {};
  bool cut = false;
};
enum Type { COLUMN, BEAM, ROOF, DOOR };
struct Line {
  int k, n;
  Type type;
  double L, m, EA, EIx, EIy, kx, ky, GJ, rx, ry;
};
struct Joint {
  int a, b;
  double limit, alpha;
  bool broken = false;
  V dl = {};
  double work = 0;
};
struct Options {
  int div = 10, hz = 2400, rounds = 28;
  bool tear = true, twist = true, self = true, anis = true, anchor = true;
  double bearing = 2., seam = 29500, selfFriction = .26;
  bool reciprocal = true;
  double opening = .085, clip = 96500, foot = 700000, friction = .21,
         scale = 1.;
};
struct Tab {
  int i, k;
  double err, alpha, visc, cap, lambda = 0;
};
struct Contact {
  int e;
  double u, alpha, lambda, gap, torque;
  V n, p0, offset, friction;
};
struct Pair {
  int i, j;
  double f, g, gap, lambda;
  V n, old, friction = {};
};
struct Log {
  double maxPen = 0, maxFloor = 0, maxStretch = 0, maxArc = 0, slip = 0,
         maxK = 0, maxV = 0, maxW = 0, pairPen = 0;
  double peakPhi = 0, impulse = 0, angJ = 0, Perr = 0, Merr = 0, maxD = 0,
         frameJ = 0, totalSlide = 0;
  double residual = 0;
  long long contacts = 0, inter = 0;
  int ncut = 0, frame = 0, sub = 0, top = 0;
};
struct Model {
  Options cfg;
  double dt, y = -2.2, speed = 11, clock = 0;
  vector<Pt> p;
  vector<Line> lines;
  vector<Edge> e;
  vector<Bend> h;
  vector<Joint> joints;
  vector<Contact> hit;
  vector<Pair> pairs;
  Log log;
  int cols[9], roof[7], subdiv, edgesSteel = 0;
  V baseMoment[9];
  vector<Tab> tabs;
  vector<Attachment> ties;
  array<Cassette, 7> deck;
  vector<DeckHit> canopyHit;
  vector<Stop> stops;
  int remaining[7] = {2, 2, 2, 2, 2, 2, 2};
  vector<double> support;
  FILE *events = nullptr;
  Model(Options o) : cfg(o), dt(1. / o.hz) {}
  int point(V x, double m) {
    p.push_back({x, x, {}, x, m, m > 0 ? 1. / m : 0});
    return int(p.size()) - 1;
  }
  int line(V a, V b, int n, Type type, double m, double EA, double EIx,
           double EIy, double kx, double ky, double GJ, double rx, double ry) {
    int id = lines.size(), k = e.size();
    V t = (b - a).unit(), r = type == BEAM ? Y : X;
    double l = (b - a).norm() / n;
    int start = p.size();
    for (int j = 0; j <= n; j++)
      point(a + (b - a) * (double(j) / n),
            m / n * ((j == 0 || j == n) ? .5 : 1));
    for (int j = 0; j < n; j++) {
      double polar = m / n * (square(rx) * .32 + square(ry) * .72);
      e.push_back({start + j, start + j + 1, id, t, r,
                   cfg.twist && type <= BEAM ? 1. / polar : 0.});
      h.emplace_back();
    }
    lines.push_back({k, n, type, l, m, EA, EIx, cfg.anis ? EIy : EIx, kx,
                     cfg.anis ? ky : kx, GJ, rx, ry});
    return start;
  }
  void tie(int a, int b, double N, double comp) {
    joints.push_back({a, b, N, comp / (dt * dt)});
  }
  void init() {
    int n = cfg.div;
    subdiv = n * 6;
    double f = cfg.scale;
    constexpr double plinth = .20;
    for (int i = 0; i < 9; i++) {
      double x = (i - 4) * 3.;
      int k = cols[i] =
          line({x, .18, plinth}, {x, .18, 18}, subdiv, COLUMN, 1380, 1.95e9,
               5.25e6 * f, 1.25e6 * f, .021, .036, 115000, .115, .1585);
      if (i == 0 || i == 8)
        for (int j = subdiv * 3 / 5; j <= subdiv; j++)
          p[k + j].w = 0;
    }
    for (int i = 0; i < 8; i++)
      for (int j = 1; j <= 5; j++) {
        double x = (i - 4) * 3., z = plinth + (18. - plinth) * j / 5;
        int k = line({x, .18, z}, {x + 3, .18, z}, n, BEAM, 88, 7.47e8, 635000,
                     473000, .056, .067, 42500, .0685, .085);
        tie(k, cols[i] + subdiv * j / 5, cfg.clip, 6e-8);
        tie(k + n, cols[i + 1] + subdiv * j / 5, cfg.clip, 6e-8);
      }
    edgesSteel = e.size();
    int nr = round(6.8 * n / 3.);
    for (int i = 0; i < 7; i++) {
      double x = (i - 3) * 3.;
      int k = roof[i] = line({x, .18, 18}, {x, 6.98, 18}, nr, ROOF, 530, 1.98e9,
                             1.5e7, 1.5e7, .023, .023, 0, 1.49, .18);
      for (int j = 0; j <= nr; j++)
        p[k + j].w = 0; // virtual mesh stations, no second mass
      deck[i].x = {x, 3.58, 18};
      bool outer = i == 0 || i == 6;
      for (int s : {-1, 1}) {
        V arm{1.08 * s, 3.4, 0};
        bool protectedEnd = i <= 1 || i >= 5;
        ties.push_back({i, -1, (s == 1) + i * 2, arm, deck[i].x + arm,
                        protectedEnd ? 1.e11 : 138000, 1.2e-8, .019});
      }
      if (outer)
        ties.push_back(
            {i, -1, 30 + i, {0, -3.4, 0}, {x, .18, 18}, 1.e11, 1.2e-8, .01});
      tie(k, cols[i + 1] + subdiv, 145000, 2e-8);
    }
    if (cfg.seam > 0)
      for (int i = 0; i < 6; i++)
        for (int j = 0; j < 4; j++) {
          double along = -3.0 + j * 1.82;
          ties.push_back({i,
                          i + 1,
                          i * 4 + j,
                          {1.50, along, 0},
                          {-1.50, along, 0},
                          cfg.seam,
                          6.e-7,
                          .034});
        }
    for (int sign : {-1, 1})
      for (int i = 0; i < 12; i++) {
        double x = sign * (12.75 + 1.5 * i);
        int k = line({x, 0, .12}, {x, 0, 8.52}, 1, DOOR, 155, 1e10, 0, 0, 0, 0,
                     0, .746, .055);
        p[k + 1].w = 0;
      }
    for (int i = 0; i < 9; i++)
      tie(cols[i], point(p[cols[i]].x, 0), cfg.anchor ? cfg.foot : 1e15, 8e-9);
  }
  void event(const char *kind, int idx, V pos, double val) {
    if (events)
      fprintf(events, "%d,%d,%.8f,%s,%d,%.5f,%.5f,%.5f,%.8f\n", log.frame,
              log.sub, clock, kind, idx, pos.x, pos.y, pos.z, val);
  }
  // Linearized stretch solve. A cut splits the tridiagonal matrix into blocks.
  void stretch(const Line &c) {
    double diag[128], rhs[128], sub[128];
    V t[128];
    double al = c.L / (c.EA * dt * dt);
    for (int j = 0; j < c.n; j++) {
      auto &a = e[c.k + j];
      Pt &u = p[a.a], &v = p[a.b];
      V d = v.x - u.x;
      double l = d.norm();
      t[j] = d / max(l, 1e-12);
      diag[j] = u.w + v.w + al;
      rhs[j] = c.L - l - al * a.lambda;
      if (j) {
        sub[j] = h[c.k + j].cut ? 0 : -u.w * t[j].dot(t[j - 1]);
        double r = sub[j] / diag[j - 1];
        diag[j] -= r * sub[j];
        rhs[j] -= r * rhs[j - 1];
      }
    }
    for (int j = c.n - 1; j >= 0; j--) {
      auto &a = e[c.k + j];
      if (j < c.n - 1)
        rhs[j] -= sub[j + 1] * rhs[j + 1];
      rhs[j] /= diag[j];
      a.lambda += rhs[j];
      V d = t[j] * rhs[j];
      p[a.a].x -= d * p[a.a].w;
      p[a.b].x += d * p[a.b].w;
    }
  }
  // Return plastic rotation once per time step. A frozen material basis in a
  // substep avoids a world-axis singularity near an overturned column.
  void flex(const Line &c, int j, bool commit) {
    int i = c.k + j;
    auto &b = h[i];
    if (b.cut)
      return;
    Edge &l = e[i - 1], &r = e[i];
    Pt &a = p[l.a], &m = p[r.a], &z = p[r.b];
    if (!(a.w + m.w + z.w))
      return;
    V u = (m.x - a.x).unit(), v = (z.x - m.x).unit(), axis = u.cross(v);
    double cs = u.dot(v), sn = axis.norm();
    V t = (u + v).unit(), R = carry(l.r, l.t, t);
    if (l.invJ)
      R = roll(R, t, .5 * (b.phi + l.spin + r.spin));
    V S = t.cross(R);
    double k = sn < 1e-8 ? 1. : atan2(sn, cs) / sn;
    double thx = axis.dot(R) * k, thy = axis.dot(S) * k;
    double ex = thx - b.px, ey = thy - b.py;
    double tx = c.kx * c.L, ty = c.ky * c.L;
    if (commit) {
      double yield = hypot(ex / tx, ey / ty);
      if (yield <= 1.)
        return;
      double dx = ex * (1 - 1 / yield), dy = ey * (1 - 1 / yield);
      b.px += dx;
      b.py += dy;
      if (c.type != COLUMN || !m.w)
        return;
      // Outer fibres in material coordinates. Integrate tensile increments,
      // not curvature itself. Regularize post-onset work in displacement units.
      double dp = 0;
      for (int f = 0; f < 4; f++) {
        double eps =
            ((f & 1 ? 1 : -1) * c.ry * dx + (f & 2 ? 1 : -1) * c.rx * dy) / c.L;
        double a0 = b.strain[f];
        b.strain[f] += max(0., eps);
        dp = max(dp, c.L * (max(0., b.strain[f] - .055) - max(0., a0 - .055)));
      }
      b.open += dp;
      b.D = min(1., b.open / cfg.opening);
      log.maxD = max(log.maxD, b.D);
      return;
    }
    double w = (a.w + z.w + m.w * (2 + 2 * cs)) / (c.L * c.L);
    double ax = c.L / (c.EIx * dt * dt), ay = c.L / (c.EIy * dt * dt);
    double factor = cfg.tear ? 1 - .72 * b.D : 1;
    // A spinning anisotropic material frame changes the local components
    // of a bend. Return the reciprocal moment to the two neighbouring spins;
    // omitting it lets free roll pump bending energy into a curved member.
    double I = cfg.reciprocal ? .25 * (l.invJ + r.invJ) : 0.;
    double wx = ax + w + I * thy * thy, wy = ay + w + I * thx * thx,
           cross = -I * thx * thy;
    double X0 = ex - ax * b.bx, Y0 = ey - ay * b.by,
           det = wx * wy - cross * cross;
    double sx = b.bx + (wy * X0 - cross * Y0) / det,
           sy = b.by + (wx * Y0 - cross * X0) / det;
    double ratio = square(sx * ax / tx) + square(sy * ay / ty);
    if (ratio > square(factor)) {
      double q = factor / sqrt(ratio);
      sx *= q;
      sy *= q;
    }
    if (I > 0) {
      double torque = .5 * (thx * (sy - b.by) - thy * (sx - b.bx));
      l.spin += torque * l.invJ;
      r.spin += torque * r.invJ;
    }
    V dl = (R * (sx - b.bx) + S * (sy - b.by)) / c.L;
    b.bx = sx;
    b.by = sy;
    V ha = dl.cross(u), hb = dl.cross(v);
    a.x -= ha * a.w;
    m.x += (ha + hb) * m.w;
    z.x -= hb * z.w;
  }
  void split(int i) {
    auto &b = h[i];
    auto &r = e[i];
    auto &c = lines[r.id];
    int idx = r.a;
    Pt before = p[idx];
    double dm = .5 * c.m / c.n;
    if (before.m <= dm || before.w == 0)
      throw runtime_error("invalid split");
    Pt left = before, right = before;
    left.m -= dm;
    right.m = dm;
    left.w = 1 / left.m;
    right.w = 1 / right.m;
    p[idx] = left;
    r.a = p.size();
    p.push_back(right);
    // Fasteners remain with lower half. They do not inherit column fracture.
    b.cut = true;
    b.phi = 0;
    b.T = 0;
    log.Merr = max(log.Merr, abs(left.m + right.m - before.m));
    log.Perr =
        max(log.Perr,
            (left.v * left.m + right.v * right.m - before.v * before.m).norm());
    log.ncut++;
    event("section", i, before.x, b.open);
  }
  void predictFrames() {
    for (auto &c : lines) {
      if (c.type == ROOF)
        continue;
      for (int j = 0; j < c.n; j++) {
        int i = c.k + j;
        auto &b = h[i];
        auto &l = e[i];
        l.lambda = 0;
        b.bx = b.by = b.T = 0;
        l.spin = l.omega * dt;
        if (j && !b.cut && l.invJ) {
          auto &u = e[i - 1];
          b.phi = angle(carry(u.r, u.t, l.t), l.r, l.t);
          log.peakPhi = max(log.peakPhi, abs(b.phi));
        }
      }
    }
  }
  void twist(const Line &c, int j) {
    int i = c.k + j;
    Bend &b = h[i];
    if (b.cut)
      return;
    Edge &u = e[i - 1], &v = e[i];
    double alpha = c.L / (c.GJ * dt * dt), damp = .0007 / dt;
    double dl = (-(b.phi + (1 + damp) * (v.spin - u.spin)) - alpha * b.T) /
                (alpha + (1 + damp) * (u.invJ + v.invJ));
    b.T += dl;
    u.spin -= dl * u.invJ;
    v.spin += dl * v.invJ;
  }
  void updateFrames() {
    for (auto &c : lines)
      for (int j = 0; j < c.n; j++) {
        if (c.type == ROOF)
          break;
        int i = c.k + j;
        Edge &a = e[i];
        V t = (p[a.b].x - p[a.a].x).unit();
        if (!a.invJ && j && !h[i].cut) {
          Edge &b = e[i - 1];
          a.r = carry(b.r, b.t, t).unit();
        } else
          a.r = roll(carry(a.r, a.t, t), t, a.spin).unit();
        a.r = (a.r - t * t.dot(a.r)).unit();
        a.t = t;
        a.omega = a.spin / dt;
        if (j && !h[i].cut && a.invJ)
          h[i].phi = angle(carry(e[i - 1].r, e[i - 1].t, t), a.r, t);
        // Friction torque from sliding/rolling flange tips in floor contact.
        if (!support.empty() && a.invJ &&
            (p[a.a].x.z <= support[a.a] + .001 ||
             p[a.b].x.z <= support[a.b] + .001)) {
          double bound = .47 * c.m / c.n * G * c.rx * a.invJ * dt;
          a.omega -= clamp(a.omega, -bound, bound);
        }
        log.maxW = max(log.maxW, abs(a.omega));
      }
  }
  // Oriented rectangular stations, sampled along the beam. A station
  // contributes only one multiplier at its deepest support, independent of
  // probe count.
  double aircraft(bool build) {
    double pen = 0;
    if (build)
      hit.clear();
    for (auto &c : lines) {
      if (c.type == ROOF)
        continue;
      int stations = max(1, (int)ceil(c.L / .1500001));
      for (int j = 0; j < c.n; j++) {
        int i = c.k + j;
        Edge &a = e[i];
        V x = p[a.a].x, v = p[a.b].x - x, r = a.r, s = a.t.cross(r);
        double dl = c.L / stations;
        for (int u = 0; u <= stations; u++) {
          if (u == stations && j < c.n - 1 && !h[i + 1].cut)
            continue;
          double f = double(u) / stations;
          V mid = x + v * f;
          double d = craft(mid, y);
          if (d > c.rx + c.ry + .22)
            continue;
          V off{};
          auto test = [&](V o) {
            double q = craft(mid + o, y);
            if (q < d - 1e-8) {
              d = q;
              off = o;
            }
          };
          if (c.type <= BEAM) {
            for (int sy : {-1, 1}) {
              test(s * (c.ry * sy));
              test(r * (c.rx * sy));
              for (int sx : {-1, 1})
                test(r * (c.rx * sx) + s * (c.ry * sy));
            }
          } else
            for (double q : {-.72, .72})
              test(r * q);
          pen = max(pen, -d);
          if (build && d < .11) {
            double scale =
                (u == stations || (u == 0 && (j == 0 || h[i].cut))) ? .5 : 1.;
            V n = normal(mid + off, y);
            if (n.sq() > .9)
              hit.push_back({i,
                             f,
                             1 / (3e8 * dl * scale * dt * dt),
                             0.,
                             d - (c.type == DOOR ? .074 : .045),
                             a.t.dot(off.cross(n)),
                             n,
                             mid,
                             off,
                             {}});
          }
        }
      }
    }
    return pen;
  }
  void project(Contact &q, double y0, double predicted) {
    Edge &l = e[q.e];
    Pt &a = p[l.a], &b = p[l.b];
    double u = q.u, v = 1 - u;
    V n = q.n;
    double w = v * v * a.w + u * u * b.w;
    double gap = q.gap + (a.x * v + b.x * u - q.p0).dot(n) -
                 (y - predicted) * n.y + l.spin * q.torque;
    double z = w + n.y * n.y / M + square(q.torque) * l.invJ;
    double dl = max(-q.lambda, (-gap - q.alpha * q.lambda) / (z + q.alpha));
    q.lambda += dl;
    V dp = n * dl;
    a.x += dp * (a.w * v);
    b.x += dp * (b.w * u);
    y -= dp.y / M;
    l.spin += q.torque * dl * l.invJ;
    if (!cfg.friction || w < 1e-12)
      return;
    V arm = l.t.cross(q.offset);
    V ds = (a.x - a.old) * v + (b.x - b.old) * u - Y * (y - y0) + arm * l.spin;
    V tangent = ds - n * n.dot(ds);
    V perp = arm - n * arm.dot(n);
    V correction = (tangent - perp * (tangent.dot(perp) * l.invJ /
                                      (w + perp.sq() * l.invJ))) /
                   w;
    V next = (q.friction - correction).cap(cfg.friction * q.lambda),
      df = next - q.friction;
    q.friction = next;
    a.x += df * (a.w * v);
    b.x += df * (b.w * u);
    y -= df.y / M;
    l.spin += df.dot(arm) * l.invJ;
  }
  // Sweep-and-prune on x, then closest points of line segments. Exclude initial
  // shared hardware neighbourhoods; proxy radii are smaller than circumspheres.
  struct Box {
    double a, b, c, d, g, h, r;
    int k;
  };
  vector<Box> boxes;
  void nearby() {
    pairs.clear();
    boxes.clear();
    for (int i = 0; i < edgesSteel; i++) {
      auto &k = e[i];
      double R = k.id < 9 ? .131 : .076;
      V a = p[k.a].x, b = p[k.b].x;
      boxes.push_back({min(a.x, b.x) - R, max(a.x, b.x) + R, min(a.y, b.y) - R,
                       max(a.y, b.y) + R, min(a.z, b.z) - R, max(a.z, b.z) + R,
                       R, i});
    }
    sort(boxes.begin(), boxes.end(), [](auto &a, auto &b) {
      return a.a < b.a || (a.a == b.a && a.k < b.k);
    });
    for (int i = 0; i < edgesSteel; i++) {
      Box a = boxes[i];
      Edge &one = e[a.k];
      for (int k = i + 1; k < edgesSteel; k++) {
        Box b = boxes[k];
        if (b.a > a.b)
          break;
        if (b.c > a.d || a.c > b.d || b.g > a.h || a.g > b.h)
          continue;
        Edge &two = e[b.k];
        if (one.id == two.id && abs(a.k - b.k) <= 2)
          continue;
        V x = p[one.a].x, z = p[two.a].x, u = p[one.b].x - x,
          v = p[two.b].x - z;
        V w = x - z;
        double aa = u.sq(), bb = u.dot(v), cc = v.sq(), dd = u.dot(w),
               ee = v.dot(w);
        double det = aa * cc - bb * bb;
        double s = det < 1.e-14 ? 0. : span((bb * ee - cc * dd) / det),
               t = span((bb * s + ee) / cc);
        s = span((bb * t - dd) / aa);
        V delta = w + u * s - v * t;
        double r = a.r + b.r;
        if (delta.sq() >= r * r || delta.sq() < 1.e-16)
          continue;
        // Packets meeting on a fastener share metal by construction. Ignore
        // only the original end lengths that intersect, not the entire beam
        // pair.
        V pa = p[one.a].rest * (1 - s) + p[one.b].rest * s,
          pb = p[two.a].rest * (1 - t) + p[two.b].rest * t;
        if ((pa - pb).sq() < square(r + .052))
          continue;
        double gap = delta.norm() - r;
        log.pairPen = max(log.pairPen, -gap);
        pairs.push_back({a.k, b.k, s, t, gap, 0, delta.unit(), delta});
      }
    }
    log.inter += pairs.size();
  }
  void separate(Pair &q) {
    auto &l = e[q.i], &r = e[q.j];
    Pt &a = p[l.a], &b = p[l.b], &c = p[r.a], &d = p[r.b];
    double u = 1 - q.f, v = 1 - q.g;
    double w = a.w * u * u + b.w * q.f * q.f + c.w * v * v + d.w * q.g * q.g,
           al = 1 / (7.e7 * dt * dt);
    double gap =
        q.gap + q.n.dot(a.x * u + b.x * q.f - c.x * v - d.x * q.g - q.old);
    double dl = max(-q.lambda, (-gap - q.lambda * al) / (al + w));
    q.lambda += dl;
    V dd = q.n * dl;
    a.x += dd * (a.w * u);
    b.x += dd * (b.w * q.f);
    c.x -= dd * (c.w * v);
    d.x -= dd * (d.w * q.g);
    if (w < 1.e-12 || !cfg.selfFriction)
      return;
    // Tangential surface motion includes the lever arm at each capsule.
    V armA = l.t.cross(q.n) * (l.id < 9 ? -.131 : -.076),
      armB = r.t.cross(q.n) * (r.id < 9 ? .131 : .076);
    V du = (a.x - a.old) * u + (b.x - b.old) * q.f - (c.x - c.old) * v -
           (d.x - d.old) * q.g + armA * l.spin - armB * r.spin;
    V tgt = du - q.n * q.n.dot(du);
    V step = solve3(
        [&](V g) {
          return g * w + armA * (armA.dot(g) * l.invJ) +
                 armB * (armB.dot(g) * r.invJ);
        },
        tgt);
    V next = (q.friction - step).cap(cfg.selfFriction * q.lambda),
      df = next - q.friction;
    q.friction = next;
    a.x += df * (a.w * u);
    b.x += df * (b.w * q.f);
    c.x -= df * (c.w * v);
    d.x -= df * (d.w * q.g);
    l.spin += df.dot(armA) * l.invJ;
    r.spin -= df.dot(armB) * r.invJ;
  }
  // Precompute rolling resistance at the intact end-plates. Unlike inter-
  // segment twist, a clip can resist common roll. The column is treated as
  // the prescribed bearing frame for this local torque during one substep.
  void hardware() {
    tabs.clear();
    if (cfg.twist && cfg.bearing > 0) {
      auto hinge = [&](int j, int i, double phi, double K, double damp,
                       double cap) {
        tabs.push_back({j, i, phi, 1 / (K * cfg.bearing * dt * dt),
                        damp / (K * dt), cap * cfg.bearing * dt * dt});
      };
      for (int i = 0; i < 80; i++)
        if (!joints[i].broken) {
          auto &c = lines[9 + i / 2];
          int k = c.k + (i % 2 ? c.n - 1 : 0);
          Edge &m = e[k];
          auto &col = lines[i / 10 + i % 2];
          int node = (i % 10 / 2 + 1) * col.n / 5;
          V up = e[col.k + node - 1].t;
          V normal = up.cross(m.t);
          double f = normal.norm();
          if (f > .08)
            hinge(i, k, angle(normal.unit(), m.r, m.t), 2.6e4 * f, 41 * f,
                  2090 * f);
        }
      for (int i = 0; i < 9; i++)
        if (!joints[87 + i].broken) {
          auto &q = e[lines[i].k];
          hinge(87 + i, lines[i].k, angle(carry(X, Z, q.t), q.r, q.t), 82000,
                260, 12400);
        }
    }
    support.assign(p.size(), 0.);
    for (auto &q : e) {
      auto &c = lines[q.id];
      V s = q.t.cross(q.r);
      double h = c.rx * abs(q.r.z) + c.ry * abs(s.z);
      if (c.type == ROOF)
        continue;
      support[q.a] = max(support[q.a], h);
      support[q.b] = max(support[q.b], h);
    }
  }
  void attachments() {
    for (auto &u : tabs) {
      auto &q = e[u.k];
      double change = -(u.err + (1 + u.visc) * q.spin + u.alpha * u.lambda) /
                      (u.alpha + (1 + u.visc) * q.invJ);
      double next = clamp(u.lambda + change, -u.cap, u.cap);
      q.spin += (next - u.lambda) * q.invJ;
      u.lambda = next;
    }
  }
  // Ground: upper surface of the concrete apron. Columns at the base start
  // flush.
  void ground() {
    for (size_t i = 0; i < p.size(); i++)
      if (p[i].w)
        p[i].x.z = max(p[i].x.z, support[i]);
  }
  // Master cassette state drives the virtual stations stored in the movie.
  void roofState() {
    for (int i = 0; i < 7; i++) {
      auto &d = deck[i];
      d.finish(dt);
      auto &c = lines[49 + i];
      for (int j = 0; j <= c.n; j++) {
        V arm = d.t * (j * c.L - 3.4);
        p[roof[i] + j].x = d.x + arm;
        if (j < c.n) {
          auto &q = e[c.k + j];
          q.r = d.u;
          q.t = d.t;
        }
      }
      log.maxV = max(log.maxV, d.v.norm() + 4 * d.inv(d.L).norm());
    }
  }
  double roofImpact(bool build) {
    if (build)
      canopyHit.clear();
    double penetration = 0;
    for (int i = 0; i < 7; i++) {
      auto &d = deck[i];
      if (d.x.z > 16.5 || d.x.y > y + 4)
        continue;
      for (int j = 0; j <= 34; j++)
        for (int u = -5; u <= 5; u++) {
          for (double height : {-.18, .18, -1.03}) {
            if (height < -.2 && u)
              continue;
            V arm = d.toWorld({1.49 * u / 5, -3.4 + j * .2, height});
            V pos = d.at(arm);
            double sd = craft(pos, y);
            penetration = max(penetration, -sd);
            if (build && sd < .105) {
              V n = normal(pos, y);
              if (n.sq() > .9)
                canopyHit.push_back(
                    {i, arm, n, pos, sd - .055, 1 / (1.6e7 * dt * dt)});
            }
          }
        }
    }
    return penetration;
  }
  void deckProject(DeckHit &q, double y0, double predicted) {
    auto &d = deck[q.id];
    V n = q.normal;
    double gap =
        q.gap + (d.at(q.arm) - q.origin).dot(n) - (y - predicted) * n.y;
    double w = n.dot(d.response(q.arm, n)) + n.y * n.y / M;
    double dl = max(-q.lambda, (-gap - q.alpha * q.lambda) / (q.alpha + w));
    q.lambda += dl;
    d.apply(q.arm, n * dl);
    y -= dl * n.y / M;
    V ds = d.x - d.prev + d.spin.cross(q.arm) - Y * (y - y0);
    V tangent = ds - n * n.dot(ds);
    double len = tangent.norm();
    if (len < 1.e-12)
      return;
    V a = tangent / len;
    double wt = a.dot(d.response(q.arm, a)) + a.y * a.y / M;
    V next = (q.friction - tangent / wt).cap(cfg.friction * q.lambda),
      df = next - q.friction;
    q.friction = next;
    d.apply(q.arm, df);
    y -= df.y / M;
  }
  void roofLinks() {
    // Translational compliance at push-pull rivets and rear bearings.
    for (auto &q : ties)
      if (!q.broken) {
        auto &l = deck[q.left];
        bool pair = q.right >= 0;
        V b = pair ? deck[q.right].at(q.r2) : q.r2;
        double alpha = q.comp / (dt * dt);
        auto applyW = [&](V v) {
          return l.response(q.r1, v) + v * alpha +
                 (pair ? deck[q.right].response(q.r2, v) : V{});
        };
        V dl = solve3(applyW, b - l.at(q.r1) - q.lambda * alpha);
        V next = (q.lambda + dl).cap(q.limit * dt * dt);
        dl = next - q.lambda;
        q.lambda = next;
        l.apply(q.r1, dl);
        if (pair)
          deck[q.right].apply(q.r2, dl * (-1));
      }
    for (int i = 0; i < 7; i++) {
      auto &d = deck[i];
      V arm = d.t * (-3.4);
      auto &q = joints[i + 80];
      if (!q.broken) {
        auto &b = p[q.b];
        auto W = [&](V v) { return d.response(arm, v) + v * (b.w + q.alpha); };
        V dl = solve3(W, b.x - d.at(arm) - q.dl * q.alpha);
        V next = (q.dl + dl).cap(q.limit * dt * dt);
        dl = next - q.dl;
        q.dl = next;
        d.apply(arm, dl);
        b.x -= dl * b.w;
      }
    }
    for (auto &q : stops) {
      auto &d = deck[q.id];
      auto &other = deck[max(0, q.id2)];
      V a = d.at(q.arm), b = q.node >= 0  ? p[q.node].x
                             : q.id2 >= 0 ? other.at(q.other)
                                          : q.other;
      double w = q.n.dot(d.response(q.arm, q.n));
      if (q.node >= 0)
        w += p[q.node].w;
      if (q.id2 >= 0)
        w += q.n.dot(other.response(q.other, q.n));
      double al = 1 / (6.e7 * dt * dt);
      double dl = max(-q.lambda,
                      (q.initial - q.n.dot(a - b) - al * q.lambda) / (al + w));
      q.lambda += dl;
      d.apply(q.arm, q.n * dl);
      if (q.node >= 0)
        p[q.node].x -= q.n * (dl * p[q.node].w);
      if (q.id2 >= 0)
        other.apply(q.other, q.n * (-dl));
    }
  }
  void roofPrepare() {
    stops.clear();
    for (int i = 0; i < 7; i++) {
      auto &d = deck[i];
      d.predict(dt);
      if (i == 1 || i == 5)
        stops.push_back({i, -1, -1, d.t * (-3.4), {}, Z, 13.3});
      if (d.x.z < 5.)
        for (int x : {-1, 1, 0})
          for (int y : {-1, 1}) {
            V arm = d.toWorld(
                {1.49 * x, 3.4 * y, x ? (d.n.z >= 0 ? -.18 : .18) : -1.03});
            if (d.at(arm).z < .05)
              stops.push_back({i, -1, -1, arm, {}, Z, 0.});
          }
    }
    for (auto &q : ties)
      if (!q.broken) {
        q.lambda = {};
        q.r1 = deck[q.left].toWorld(q.arm1);
        q.r2 = q.right >= 0 ? deck[q.right].toWorld(q.arm2) : q.arm2;
      }
    // Face-normal contacts for steel nodes and neighbouring roof corners.
    if (cfg.self)
      for (int i = 0; i < 7; i++) {
        auto &d = deck[i];
        auto check = [&](int k, int id, V arm, V pos, double skin) {
          V u = d.toLocal(pos - d.x);
          if (abs(u.z) > .19 + skin || abs(u.x) > 1.49 + skin ||
              abs(u.y) > 3.4 + skin)
            return;
          V closest{clamp(u.x, -1.49, 1.49), clamp(u.y, -3.4, 3.4),
                    clamp(u.z, -.18, .18)};
          V n = (closest - u);
          if (n.sq() > square(skin + .005))
            return;
          if (n.sq() < 1.e-14) {
            n = Z * (u.z > 0 ? -1. : 1.);
            closest.z = u.z > 0 ? .18 : -.18;
          }
          stops.push_back(
              {i, k, id, d.toWorld(closest), arm, d.toWorld(n.unit()), skin});
        };
        // Don't expel members meeting the canopy at its welded fascia.
        for (int j = 0; j < edgesSteel; j++) {
          int k = e[j].a;
          if (p[k].rest.z > 17.61)
            continue;
          if ((p[k].x - d.x).sq() < 17)
            check(k, -1, {}, p[k].x, j < 9 * subdiv ? .13 : .075);
        }
        for (int k = 0; k < 7; k++)
          if (k != i && (deck[k].x - d.x).sq() < 55.) {
            for (int x : {-1, 1})
              for (int y : {-1, 0, 1})
                for (double z : {-.18, .18}) {
                  V arm = deck[k].toWorld({x * 1.49, y * 3.4, z});
                  check(-1, k, arm, deck[k].at(arm), .003);
                }
          }
      }
  }
  void roofRelease() {
    for (auto &q : ties)
      if (!q.broken) {
        auto &a = deck[q.left];
        V r = a.x + a.toWorld(q.arm1),
          s = q.right < 0 ? q.arm2
                          : deck[q.right].x + deck[q.right].toWorld(q.arm2);
        double travel = (r - s).norm();
        if (travel > q.throwLimit + q.comp * q.limit ||
            (q.right < 0 && q.left >= 2 && q.left <= 4 &&
             a.t.dot(Y) < cos(.78))) {
          q.broken = true;
          if (q.right >= 0)
            event("seam", q.code, r, travel);
          else if (!--remaining[q.left]) {
            event("rear", q.left, r, acos(clamp(a.t.dot(Y), -1., 1.)));
            log.top++;
          } else
            event("hinge", q.code, r, travel);
        }
      }
  }
  void structure() {
    for (int i = 0; i < 9; i++) {
      if (!joints[87 + i].broken) {
        int first = lines[i].k;
        if (h[first + 1].cut)
          continue;
        auto &q = p[cols[i] + 1], &foot = p[cols[i]];
        V d = q.x - foot.x;
        V t{d.x, d.y, 0};
        double L = lines[i].L, alpha = L * L / (4.8e5 * dt * dt);
        V prev = baseMoment[i];
        V next = (prev + (t - prev * alpha) / (alpha + q.w + foot.w))
                     .cap(51500 * dt * dt / L);
        q.x -= (next - prev) * q.w;
        foot.x += (next - prev) * foot.w;
        baseMoment[i] = next;
      }
    }
    for (int i = 56; i < (int)lines.size(); i++) {
      auto &d = p[e[lines[i].k].a];
      d.x.x = d.rest.x;
    }
    for (auto &q : joints)
      if (!q.broken && (&q - joints.data() < 80 || &q - joints.data() >= 87)) {
        Pt &a = p[q.a], &b = p[q.b];
        V dl = (b.x - a.x - q.dl * q.alpha) / (a.w + b.w + q.alpha);
        // Limit the tie traction during the substep. Rupture consumes finite
        // opening work; a blocked piece cannot store an unbounded impulse in a
        // contact conflict.
        V next = (q.dl + dl).cap(q.limit * dt * dt);
        dl = next - q.dl;
        q.dl = next;
        a.x += dl * a.w;
        b.x -= dl * b.w;
      }
  }
  void step() {
    for (auto &q : p)
      if (q.w) {
        q.old = q.x;
        q.v = q.v * exp(-.10 * dt) - Z * (G * dt);
        q.x += q.v * dt;
      }
    double y0 = y;
    y += speed * dt;
    double predicted = y;
    for (auto &q : joints)
      q.dl = {};
    for (auto &v : baseMoment)
      v = {};
    for (int i = 56; i < (int)lines.size(); i++) {
      auto &a = p[e[lines[i].k].a];
      a.x = a.old + (a.x - a.old) * exp(-1.6 * dt);
    }
    predictFrames();
    aircraft(true);
    roofPrepare();
    roofImpact(true);
    nearby();
    hardware();
    for (int iter = 0; iter < cfg.rounds; iter++) {
      structure();
      attachments();
      roofLinks();
      if (cfg.self)
        for (auto &q : pairs)
          separate(q);
      for (auto &q : hit)
        project(q, y0, predicted);
      for (auto &q : canopyHit)
        deckProject(q, y0, predicted);
      ground();
      for (auto &c : lines) {
        if (c.type == ROOF)
          continue;
        for (int j = 1; j < c.n; j++) {
          int k = iter % 2 ? j : c.n - j;
          flex(c, k, false);
          if (e[c.k].invJ)
            twist(c, k);
        }
        stretch(c);
      }
    }
    for (auto &q : p)
      if (q.w) {
        q.v = (q.x - q.old) / dt;
        if (q.x.z <= support[&q - p.data()] + .0001) {
          double s = hypot(q.v.x, q.v.y);
          double d = span(8.5 * dt / max(1e-10, s));
          q.v.x *= 1 - d;
          q.v.y *= 1 - d;
        }
        log.maxV = max(log.maxV, q.v.norm());
        log.maxFloor = max(log.maxFloor, support[&q - p.data()] - q.x.z);
      }
    for (auto &c : lines)
      if (c.type != ROOF)
        for (int j = 1; j < c.n; j++)
          flex(c, j, true);
    updateFrames();
    roofState();
    roofRelease();
    for (int i = 0; i < (int)joints.size(); i++) {
      auto &j = joints[i];
      if (j.broken)
        continue;
      double force = j.dl.norm() / (dt * dt),
             slip = (p[j.a].x - p[j.b].x).norm();
      if (i < 80)
        log.slip = max(log.slip, slip);
      // Traction plateau up to ultimate opening. Record peak excess slip.
      j.work = max(j.work, slip - j.limit * j.alpha * dt * dt);
      if (j.work > (i < 80 ? .009 : i < 87 ? .012 : .006)) {
        j.broken = true;
        event(i < 80 ? "clip" : i < 87 ? "eave" : "foot", i, p[j.a].x, force);
      }
    }
    for (auto &q : pairs) {
      auto &l = e[q.i], &r = e[q.j];
      V delta = p[l.a].x * (1 - q.f) + p[l.b].x * q.f - p[r.a].x * (1 - q.g) -
                p[r.b].x * q.g;
      log.residual = max(log.residual, -q.gap - q.n.dot(delta - q.old));
    }
    if (cfg.tear)
      for (int i = 0; i < edgesSteel; i++)
        if (h[i].D >= 1. && !h[i].cut)
          split(i);
    double J = 0;
    for (auto &q : hit) {
      J += (q.n.y * q.lambda + q.friction.y) / dt;
      if (q.lambda > 0)
        log.contacts++;
      log.angJ += abs(q.torque * q.lambda) / dt;
    }
    for (auto &q : canopyHit) {
      J += (q.normal.y * q.lambda + q.friction.y) / dt;
      if (q.lambda > 0)
        log.contacts++;
    }
    log.impulse += J;
    log.frameJ += J;
    speed -= J / M;
    if (abs((y - y0) / dt - speed) > 1e-5)
      throw runtime_error("impulse residual");
    clock += dt;
    log.maxPen = max({log.maxPen, aircraft(false), roofImpact(false)});
    for (auto &c : lines) {
      double a = 0;
      for (int j = 0; j < c.n; j++) {
        auto &q = e[c.k + j];
        double dl = (p[q.b].x - p[q.a].x).norm();
        if (!isfinite(dl) || !isfinite(speed) || !isfinite(q.r.x) ||
            !isfinite(q.omega))
          throw runtime_error("nonfinite");
        a += dl;
        log.maxStretch = max(log.maxStretch, abs(dl / c.L - 1));
        log.maxK = max(log.maxK, hypot(h[c.k + j].px, h[c.k + j].py) / c.L);
      }
      log.maxArc = max(log.maxArc, abs(a - c.L * c.n));
    }
  }
  void save(FILE *f) {
    double row[] = {y, speed, log.frameJ};
    fwrite(row, 8, 3, f);
    for (int i = 0; i < (int)e.size(); i++) {
      auto &q = e[i];
      V a = p[q.a].x, b = p[q.b].x, r = q.r;
      float s[] = {float(a.x),     float(a.y),      float(a.z),
                   float(b.x),     float(b.y),      float(b.z),
                   float(r.x),     float(r.y),      float(r.z),
                   float(h[i].D),  float(h[i].cut), float(q.omega),
                   float(h[i].phi)};
      fwrite(s, 4, 13, f);
    }
    for (auto &j : joints)
      fputc(j.broken, f);
  }
  void run(string prefix) {
    auto start = chrono::steady_clock::now();
    init();
    FILE *f = fopen((prefix + ".bin").c_str(), "wb");
    events = fopen((prefix + ".csv").c_str(), "wb");
    if (!f || !events)
      throw runtime_error("cannot write trajectory");
    fprintf(events, "frame,substep,time,kind,index,x,y,z,value\n");
    for (int t = 90; t < 330; t++) {
      log.frame = t;
      log.frameJ = 0;
      for (int step = 0; step < (t == 90 ? 0 : cfg.hz / (t <= 96 ? 30 : 75));
           step++) {
        log.sub = step;
        this->step();
      }
      save(f);
    }
    if (fclose(f) || fclose(events))
      throw runtime_error("write error");
    double mass = 0.;
    for (auto &q : p)
      mass += q.m;
    double sec =
        chrono::duration<double>(chrono::steady_clock::now() - start).count();
    cout << setprecision(10) << "{\"segments\":" << e.size()
         << ",\"mass\":" << mass << ",\"cuts\":" << log.ncut
         << ",\"maxD\":" << log.maxD << ",\"maxStretch\":" << log.maxStretch
         << ",\"maxArc\":" << log.maxArc << ",\"maxPen\":" << log.maxPen
         << ",\"maxFloor\":" << log.maxFloor << ",\"maxSlip\":" << log.slip
         << ",\"maxK\":" << log.maxK << ",\"maxW\":" << log.maxW
         << ",\"maxV\":" << log.maxV << ",\"maxPhi\":" << log.peakPhi
         << ",\"contacts\":" << log.contacts << ",\"inter\":" << log.inter
         << ",\"residual\":" << log.residual << ",\"overlap\":" << log.pairPen
         << ",\"y\":" << y << ",\"speed\":" << speed
         << ",\"impulse\":" << log.impulse << ",\"angularAbs\":" << log.angJ
         << ",\"Perr\":" << log.Perr << ",\"Merr\":" << log.Merr
         << ",\"rear\":" << log.top << ",\"seconds\":" << sec << "}\n";
  }
};
#ifndef UNIT_CASE
int main(int argc, char **argv) {
  if (argc != 19) {
    cerr << "rods prefix div hz iterations fracture twist self anis anchor "
            "opening clipN footN EIscale x_offset bearing seamN steel_mu "
            "reciprocal\n";
    return 2;
  }
  Options c;
  c.div = stoi(argv[2]);
  c.hz = stoi(argv[3]);
  c.rounds = stoi(argv[4]);
  c.tear = stoi(argv[5]);
  c.twist = stoi(argv[6]);
  c.self = stoi(argv[7]);
  c.anis = stoi(argv[8]);
  c.anchor = stoi(argv[9]);
  c.opening = stod(argv[10]);
  c.clip = stod(argv[11]);
  c.foot = stod(argv[12]);
  c.scale = stod(argv[13]);
  offsetX = stod(argv[14]);
  c.bearing = stod(argv[15]);
  c.seam = stod(argv[16]);
  c.selfFriction = stod(argv[17]);
  c.reciprocal = stoi(argv[18]);
  if (c.div % 5 || c.div > 20 || c.div <= 0 || c.hz % 150 || c.hz <= 0 ||
      c.rounds <= 0 || c.opening <= 0 || c.clip <= 0 || c.foot <= 0 ||
      c.scale <= 0 || c.selfFriction < 0 || c.bearing < 0 || c.seam < 0)
    return 2;
  Model sim(c);
  sim.run(argv[1]);
}
#endif
