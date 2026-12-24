#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <stdexcept>
#include <vector>
using namespace std;
struct V {
  double x = 0, y = 0, z = 0;
  V operator+(V a) const { return {x + a.x, y + a.y, z + a.z}; }
  V operator-(V a) const { return {x - a.x, y - a.y, z - a.z}; }
  V operator*(double k) const { return {x * k, y * k, z * k}; }
  V operator/(double k) const { return *this * (1 / k); }
  V &operator+=(V a) { return *this = *this + a; }
  V &operator-=(V a) { return *this = *this - a; }
  double dot(V a) const { return x * a.x + y * a.y + z * a.z; }
  V cross(V a) const {
    return {y * a.z - z * a.y, z * a.x - x * a.z, x * a.y - y * a.x};
  }
  double sq() const { return dot(*this); }
  double norm() const { return sqrt(sq()); }
  V unit() const { return *this / max(1e-14, norm()); }
  V cap(double d) const { return sq() > d * d ? unit() * d : *this; }
};
constexpr V X{1, 0, 0}, Y{0, 1, 0}, Z{0, 0, 1};
// Shortest-arc quaternion [1+a.b, a cross b], in vector form. For a half-turn
// choose the existing transverse director instead of a fixed world up axis.
inline V carry(V d, V a, V b) {
  double w = 1 + a.dot(b);
  if (w < 1e-8)
    return (d - b * d.dot(b)).unit();
  V k = a.cross(b);
  return d + k.cross(d) + k.cross(k.cross(d)) / w;
}
inline V roll(V u, V n, double angle) {
  return u * cos(angle) + n.cross(u) * sin(angle);
}
inline double angle(V a, V b, V n) {
  return atan2(a.cross(b).dot(n), a.dot(b));
}
inline double span(double x) { return min(1., max(0., x)); }
inline double square(double x) { return x * x; }
constexpr double G = 9.81, M = 320000;
