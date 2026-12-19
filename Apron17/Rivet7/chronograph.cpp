// Rivet 7: very high speed readout of the original model. No extra impulses.
// Sampling and event measurements must not change a single common state.
#define UNIT_CASE
#include "rods.cpp"

int main(int argc, char **argv) {
  if (argc != 2) return 2;
  const string stem = argv[1];
  constexpr int start = 320, stride = 8, last = start + 239 * stride;
  constexpr int clip = 42, section = 259;
  Options cfg;
  offsetX = .44;
  Model m(cfg);
  m.init();
  auto create = [&](const char *ext) {
    FILE *p = fopen((stem + ext).c_str(), "wb");
    if (!p) throw runtime_error("cannot create readout");
    return p;
  };
  FILE *motion = create(".bin"), *ref = create(".parent");
  FILE *data = create(".probe");
  m.events = create(".events");
  fprintf(m.events, "frame,substep,time,kind,index,x,y,z,value\n");
  fprintf(data, "tick,time_s,clip42_detached,clip42_force_N,clip42_gap_m,"
          "clip42_host_damage,D,cut,gap_m,plastic_x_rad,plastic_y_rad,"
          "twist_rad,plastic_opening_m,corner0,corner1,corner2,corner3,"
          "moment_x_Nm,moment_y_Nm\n");
  if (m.joints[clip].b != m.e[264].a || m.e[section].id != 4 ||
      m.e[section].a != m.e[section - 1].b || cfg.hz != 2400)
    throw runtime_error("probe topology changed");
  int tick = 0;
  double previous = 0.;
  for (int f = 90; f <= 151; ++f) {
    m.log.frame = f;
    m.log.frameJ = 0.;
    int count = f == 90 ? 0 : cfg.hz / (f <= 96 ? 30 : 75);
    for (int k = 0; k < count; ++k) {
      m.log.sub = k;
      m.step();
      ++tick;
      if (tick < start || tick > last) continue;
      auto &j = m.joints[clip];
      auto &b = m.h[section];
      double gap = (m.p[m.e[section].a].x - m.p[m.e[section-1].b].x).norm();
      double travel = (m.p[j.a].x - m.p[j.b].x).norm();
      const double h2 = m.dt * m.dt;
      // The multiplier in the step of release is its last carried load;
      // it vanishes on the first *subsequent* step.
      fprintf(data, "%d,%.12f,%d,%.8f,%.10f,%.10f,%.10f,%d,%.10f,"
              "%.10f,%.10f,%.10f,%.10f,%.10f,%.10f,%.10f,%.10f,%.7f,%.7f\n",
              tick, m.clock, int(j.broken), j.dl.norm() / h2, travel,
              m.h[264].D, b.D, int(b.cut), gap, b.px, b.py, b.phi, b.open,
              b.strain[0], b.strain[1], b.strain[2], b.strain[3],
              b.bx / h2, b.by / h2);
      if ((tick - start) % stride == 0) {
        // Only the exported impulse bucket changes (8, not 32, substeps).
        double hold = m.log.frameJ;
        m.log.frameJ = tick == start ? 0. : m.log.impulse - previous;
        m.save(motion);
        m.log.frameJ = hold;
        previous = m.log.impulse;
      }
    }
    m.save(ref);
  }
  if (fclose(m.events) || fclose(motion) || fclose(ref) || fclose(data)) return 3;
  return 0;
}
