// Diagnostic variant. The centreline extends to the end plate attachment.
// Its collision capsule need not run through the host column as well.
// Compare a trimmed steel terminal to suppressing by instantaneous rest gap.
#define main specimen_main
#include "tipstudy.cpp"
#undef main

struct Seat : Test {
  using Test::Test;
  vector<pair<int,int>> neighbours;
  bool end(int j) const {
    const Line& c=lines[e[j].id];
    return c.type==BEAM && (j==c.k || j==c.k+c.n-1);
  }
  void knownPairs() {
    // Original rest pre-filter can only suppress the two column stations
    // arriving at a shared seat and the opposing beam end (30 cm spacing).
    for (int i=0;i<80;++i){
      int col=i/10+i%2,level=i%10/2+1;
      const Line& beam=lines[9+i/2];
      int tip=beam.k+(i%2)*(beam.n-1);
      int joint=lines[col].k+level*subdiv/5;
      neighbours.push_back({joint-1,tip});
      if(level<5)neighbours.push_back({joint,tip});
      if(i%2 && col<8)neighbours.push_back({tip,lines[9+i/2+5].k});
    }
    if(neighbours.size()!=179) throw runtime_error("unexpected hardware graph");
  }
  void clipped(int i,int j) {
    auto &a=e[i], &b=e[j];
    auto interval=[&](int k){
      auto &line=lines[e[k].id];
      if(line.type!=BEAM) return array<double,2>{0,1};
      // Centre of hemispherical cap: .131 column radius + .076 beam
      // radius + .004 tolerance, stopping .135 m before the seam.
      double u=.211/line.L;
      return array<double,2>{k==line.k?u:0.,k==line.k+line.n-1?1.-u:1.};
    };
    auto A=interval(i),B=interval(j);
    V x=p[a.a].x,z=p[b.a].x,u=p[a.b].x-x,v=p[b.b].x-z;
    V w=x-z;
    double aa=u.sq(),bb=u.dot(v),cc=v.sq(),dd=u.dot(w),ee=v.dot(w);
    double det=aa*cc-bb*bb;
    double s=det<1.e-14?A[0]:clamp((bb*ee-cc*dd)/det,A[0],A[1]);
    double t=clamp((bb*s+ee)/cc,B[0],B[1]);
    s=clamp((bb*t-dd)/aa,A[0],A[1]);
    V delta=w+u*s-v*t;
    double rad=(a.id<9?.131:.076)+(b.id<9?.131:.076);
    if(delta.sq()>=square(rad) || delta.sq()<1.e-16)return;
    pairs.push_back({i,j,s,t,delta.norm()-rad,0,delta.unit(),delta});
  }
  vector<Pair> initial;
  void broadAndTrim() {
    auto prior=log.inter;
    double priorGap=log.pairPen;
    Model::nearby();
    initial.clear();
    pairs.swap(initial);
    for(auto &q:initial){
      if(!end(q.i) && !end(q.j))pairs.push_back(q);
      else {
        // Every end-to-seat pair is resolved once, below.
        bool same=false;
        auto &a=e[q.i], &b=e[q.j];
        for(int k:{a.a,a.b})for(int l:{b.a,b.b})
          if((p[k].rest-p[l].rest).sq()<1.e-8)same=true;
        if(!same)clipped(q.i,q.j);
      }
    }
    for(auto &q:neighbours)clipped(q.first,q.second);
    log.inter=prior+pairs.size();
    log.pairPen=priorGap;
    for(auto &q:pairs)log.pairPen=max(log.pairPen,-q.gap);
  }

  void stepWithSeats() {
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
    broadAndTrim();
    hardware();
    clipContacts();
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
      for (auto &c : active) solveTip(c);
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
    measureFaces();
  }
};

int main(int argc, char** argv) {
  if (argc!=3) return 2;
  string path=argv[1];
  Options cfg;
  offsetX=.44;
  Seat m(cfg,stoi(argv[2]),1.2e8);
  m.init();
  m.knownPairs();
  m.diagnostics=fopen((path+".gaps").c_str(),"wb");
  m.events=fopen((path+".csv").c_str(),"wb");
  FILE *fp=fopen((path+".bin").c_str(),"wb");
  if(!fp || !m.events || !m.diagnostics) return 3;
  fprintf(m.diagnostics,"frame,k,seam,age,points,metal_gap_m,box_points,box_gap_m,impulse_Ns,contacts\n");
  fprintf(m.events,"frame,substep,time,kind,index,x,y,z,value\n");
  int ended=0, peakFrame=-1, peakNode=-1, peakStep=-1;
  for(int f=90; f<=329; f++){
    m.log.frame=f;
    m.log.frameJ=0;
    for(int k=0;k<(f==90?0:cfg.hz/(f<=96?30:75));k++) {
      m.log.sub=k;
      double prior=m.log.maxV;
      m.stepWithSeats();
      for(auto &c:m.cuts) if(c.live) {
        V n;
        if(m.sample(c,n,false).empty()){
          c.live=false;
          ended++;
        }
      }
      if(m.log.maxV>prior) {
        peakStep=k;peakFrame=f;peakNode=-1;
        for(int i=0;i<int(m.p.size());i++)
          if(abs(m.p[i].v.norm()-m.log.maxV)<1.e-8)peakNode=i;
      }
    }
    m.save(fp);
  }
  if(fclose(fp)||fclose(m.events)||fclose(m.diagnostics)) return 4;
  double mass=0.;
  for(auto &q:m.p)mass+=q.m;
  cout<<setprecision(13)<<"{\"segments\":"<<m.e.size()
    <<",\"mass\":"<<mass<<",\"cuts\":"<<m.log.ncut
    <<",\"maxStretch\":"<<m.log.maxStretch<<",\"maxV\":"<<m.log.maxV
    <<",\"maxPen\":"<<m.log.maxPen<<",\"residual\":"<<m.log.residual
    <<",\"Merr\":"<<m.log.Merr<<",\"Perr\":"<<m.log.Perr
    <<",\"rear\":"<<m.log.top<<",\"impulse\":"<<m.log.impulse
    <<",\"speed\":"<<m.speed<<",\"imbalance\":"<<m.worstBalance
    <<",\"peakFrame\":"<<peakFrame<<",\"peakNode\":"<<peakNode
    <<",\"peakStep\":"<<peakStep<<",\"retired\":"<<ended
    <<",\"torque\":"<<m.worstTorque<<"}\n";
}
