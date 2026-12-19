// R7 supplemental experiment: contact ONLY across a fresh column cut.
// Uses the same init, XPBD constraints, failure, update & save routines as
// rods.cpp. This is an *isolated* fork, not the source of the original films.
// The small explicit substep loop below is mechanically checked against the
// original in tipstudy.py; only three hook lines are allowed to differ.
#define UNIT_CASE
#include "rods.cpp"

struct Frame {
  V u, v, n;
  V map(V a) const {return u*a.x + v*a.y + n*a.z;}
  V inverse(V a) const {return {u.dot(a),v.dot(a),n.dot(a)};}
  Frame inverse(Frame a) const {return {inverse(a.u),inverse(a.v),inverse(a.n)};}
  Frame map(Frame a) const {return {map(a.u),map(a.v),map(a.n)};}
};

Frame axes(const Edge& e) {return {e.r,e.t.cross(e.r),e.t};}

struct Section {
  int seam;
  double born;
  Frame lo, hi;
  bool live = true;
};

struct Vertex { V a, b; double gap; };
struct Piece {
  double xa, xb, ya, yb;
};
constexpr double widthHalf=.115, depthHalf=.1585, web=.0045, inner=.1425;
const vector<Piece> full = {{-widthHalf,widthHalf,-depthHalf,depthHalf}};
const vector<Piece> flanges = {
  {-widthHalf,widthHalf,-depthHalf,-inner},
  {-web,web,-inner,inner},
  {-widthHalf,widthHalf,inner,depthHalf}
};
vector<V> quad(const Piece& c, Frame basis, V origin) {
  auto point = [&](double x, double y) {return origin + basis.u*x + basis.v*y;};
  return {point(c.xa,c.ya),point(c.xb,c.ya),point(c.xb,c.yb),point(c.xa,c.yb)};
}

// Clip in a common projection with the signed distances of the four
// half-spaces. Original points remain on the lower fragment's face.
void intersection(vector<V>& poly, const vector<V>& boundary, V n) {
  vector<V> acc;
  for(int k=0;k<4 && !poly.empty();k++){
    acc.clear();
    V u=boundary[k];
    V inward=n.cross(boundary[(k+1)%4]-u).unit();
    V prev=poly.back();
    double s0=(prev-u).dot(inward);
    for(V v:poly) {
      double s1=(v-u).dot(inward);
      if((s0<0)!=(s1<0))
        acc.push_back(prev + (v-prev)*(s0/(s0-s1)));
      if(s1>=0) acc.push_back(v);
      prev=v; s0=s1;
    }
    poly.swap(acc);
  }
}

vector<Vertex> patch(V a, V b, Frame lo, Frame hi, bool rectangle, V& normal) {
  vector<Vertex> points;
  if((a-b).sq()>.41*.41 || lo.n.dot(hi.n)<.55) return points;
  normal=(lo.n+hi.n).unit();
  auto &parts=rectangle?full:flanges;
  for(auto left:parts)for(auto right:parts) {
    auto poly=quad(left,lo,a);
    intersection(poly,quad(right,hi,b),normal);
    for(auto x:poly) {
      double d=hi.n.dot(b-x)/normal.dot(hi.n);
      V y=x+normal*d;
      bool duplicate=false;
      for(auto q:points) if((q.a-x).sq()<1.e-14){duplicate=true;break;}
      if(!duplicate) points.push_back({x,y,d});
    }
  }
  sort(points.begin(),points.end(),[](const Vertex& p,const Vertex& q){
    return p.gap < q.gap;
  });
  return points;
}

struct ContactPair {
  int index;
  int nodes[4];
  V g[4];
  double spin[2];
  double gap, invMass;
  double lambda=0.;
};

struct Test: Model {
  int mode;
  double constitutive;
  vector<Section> cuts;
  vector<ContactPair> active;
  FILE* diagnostics=nullptr;
  double worstTorque=0, worstBalance=0;
  explicit Test(Options o,int test, double stiffness):Model(o),mode(test),
      constitutive(1./(stiffness*dt*dt)) {}

  vector<Vertex> sample(const Section &c, V &n, bool box) const {
    const Edge &l=e[c.seam-1], &r=e[c.seam];
    return patch(p[l.b].x,p[r.a].x,axes(l).map(c.lo),axes(r).map(c.hi),box,n);
  }

  void measureFaces() {
    if(int(cuts.size())<log.ncut) {
      for(int idx=1;idx<9*subdiv;idx++) {
        if(!h[idx].cut)continue;
        bool known=false;
        for(auto &c:cuts) if(c.seam==idx)known=true;
        if(known)continue;
        auto &l=e[idx-1], &r=e[idx];
        V n=(l.t+r.t).unit();
        V u=(carry(l.r,l.t,n)+carry(r.r,r.t,n)).unit();
        Frame aligned{u,n.cross(u),n};
        cuts.push_back({idx,clock,axes(l).inverse(aligned),axes(r).inverse(aligned)});
      }
    }
    for(auto &c:cuts) if(c.live) {
      V n;
      auto tips=sample(c,n,false);
      auto envelope=sample(c,n,true);
      double impulse=0, minLambda=0;
      int contacts=0;
      for(auto &q:active) if(q.index==c.seam) {
        impulse+=q.lambda/dt;
        minLambda=min(minLambda,q.lambda);
        if(q.lambda>0) contacts++;
      }
      int age=int(round((clock-c.born)/dt));
      if(minLambda<0)throw runtime_error("tension across an open cut");
      fprintf(diagnostics,"%d,%d,%d,%d,%d,%.10f,%d,%.10f,%.10f,%d\n",
              log.frame,log.sub,c.seam,age,int(tips.size()),
              tips.empty()?0.:tips.front().gap,int(envelope.size()),
              envelope.empty()?0.:envelope.front().gap,impulse,contacts);
      // No attraction or restoring forces. This experiment addresses the
      // *initial* detachment only, not secondary impacts after separation.
      if(age>=144 || envelope.empty() || envelope.front().gap>.030)
        c.live=false;
    }
  }

  void clipContacts() {
    active.clear();
    if(!mode)return;
    for(auto &c:cuts) if(c.live) {
      auto &l=e[c.seam-1], &r=e[c.seam];
      // Use the previous state. The current substep prediction is evaluated
      // by the gradient, just like the accumulated spin during projection.
      V n;
      auto set=patch(p[l.b].old,p[r.a].old,axes(l).map(c.lo),
                     axes(r).map(c.hi),mode==2,n);
      // At most four spatially distinct witnesses, selected deterministically
      // by depth and spread, instead of making force grow with tessellation.
      vector<V> chosen;
      for(int k=0;k<4;k++){
        int pick=-1;
        double best=-1.;
        for(int m=0;m<int(set.size());m++){
          auto &v=set[m];
          if(v.gap>.009)continue;
          double distance=1.;
          for(auto x:chosen)distance=min(distance,(x-v.a).sq());
          if(distance<.028*.028)continue;
          double score=distance/(.001+v.gap-set.front().gap);
          if(score>best){best=score;pick=m;}
        }
        if(pick<0) break;
        Vertex v=set[pick];
        chosen.push_back(v.a);
        // Virtual work at each face point: translation of the end, swing
        // from the two endpoint displacements, plus spin about the tangent.
        V ml=(v.a-p[l.b].old).cross(n), mr=(v.b-p[r.a].old).cross(n);
        V gl=ml.cross(l.t)/(p[l.b].old-p[l.a].old).norm();
        V gr=mr.cross(r.t)/(p[r.b].old-p[r.a].old).norm();
        ContactPair q{c.seam,{l.a,l.b,r.a,r.b},{gl,n*(-1)-gl,n-gr,gr},
                      {-ml.dot(l.t),mr.dot(r.t)},v.gap,0.};
        V balance{}, torque{};
        for(int i=0;i<4;i++) {
          auto &z=p[q.nodes[i]];
          q.invMass+=q.g[i].sq()*z.w;
          balance+=q.g[i];
          torque+=z.old.cross(q.g[i]);
        }
        q.invMass+=square(q.spin[0])*l.invJ+square(q.spin[1])*r.invJ;
        torque+=l.t*q.spin[0]+r.t*q.spin[1];
        worstBalance=max(worstBalance,balance.norm());
        worstTorque=max(worstTorque,torque.norm());
        active.push_back(q);
      }
    }
  }

  void solveTip(ContactPair& q) {
    auto &l=e[q.index-1], &r=e[q.index];
    double gap=q.gap+q.spin[0]*l.spin+q.spin[1]*r.spin;
    for(int i=0;i<4;i++){
      auto &a=p[q.nodes[i]];
      gap+=q.g[i].dot(a.x-a.old);
    }
    double before=q.lambda;
    double correction=(-gap-constitutive*before)/(q.invMass+constitutive);
    q.lambda=max(0.,before+correction);
    double dl=q.lambda-before;
    for(int i=0;i<4;i++){
      auto &a=p[q.nodes[i]];
      a.x+=q.g[i]*(a.w*dl);
    }
    l.spin+=q.spin[0]*l.invJ*dl;
    r.spin+=q.spin[1]*r.invJ*dl;
  }

  void execute() {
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

int specimen() {
  Frame axes0{X,Y,Z};
  V n;
  auto flat=patch({},Z*.001,axes0,axes0,false,n);
  assert(flat.size()>=8);
  for(auto &v:flat)assert(abs(v.gap-.001)<1.e-9);
  // Empty flange-to-web corridors: envelopes overlap, real metal does not.
  assert(patch({},{.16,.08,-.002},axes0,axes0,false,n).empty());
  assert(!patch({},{.16,.08,-.002},axes0,axes0,true,n).empty());
  assert(patch({},{.26,0.,0.},axes0,axes0,true,n).empty());
  Frame slope{roll(X,Y,.12),Y,roll(Z,Y,.12)};
  auto crossing=patch({},{},axes0,slope,false,n);
  assert(!crossing.empty() && crossing.front().gap<0 && crossing.back().gap>0);
  for(auto &v:crossing) {
    assert(abs(v.a.z)<1.e-9 && abs(v.b.dot(slope.n))<1.e-9);
    assert((v.b-v.a-n*v.gap).norm()<1.e-10);
  }
  cout<<"contact patch checks passed\n";
  return 0;
}

int main(int argc, char** argv) {
  if(argc==2 && string(argv[1])=="check")return specimen();
  if(argc!=4) return 2;
  int mode=stoi(argv[2]);
  double stiffness=stod(argv[3]);
  if(mode<0 || mode>2 || !(stiffness>0)) return 2;
  string stem=argv[1];
  Options base;
  offsetX=.44;
  Test m(base,mode,stiffness);
  m.init();
  auto open=[&](string ext) {
    auto fd=fopen((stem+ext).c_str(),"wb");
    if(!fd) throw runtime_error("cannot create study output");
    return fd;
  };
  m.diagnostics=open(".gaps");
  m.events=open(".csv");
  FILE* raw=open(".bin");
  fprintf(m.diagnostics,"frame,k,seam,age,points,metal_gap_m,box_points,box_gap_m,impulse_Ns,contacts\n");
  fprintf(m.events,"frame,substep,time,kind,index,x,y,z,value\n");
  for(int f=90;f<=329;f++){
    m.log.frame=f;
    m.log.frameJ=0;
    for(int k=0;k<(f==90?0:base.hz/(f<=96?30:75));k++){
      m.log.sub=k;
      m.execute();
    }
    m.save(raw);
  }
  if(fclose(raw)||fclose(m.diagnostics)||fclose(m.events))return 3;
  double mass=0.;
  for(auto &p:m.p)mass+=p.m;
  cout<<setprecision(13)<<"{\"segments\":"<<m.e.size()
    <<",\"mass\":"<<mass<<",\"cuts\":"<<m.log.ncut
    <<",\"maxStretch\":"<<m.log.maxStretch<<",\"maxV\":"<<m.log.maxV
    <<",\"maxPen\":"<<m.log.maxPen<<",\"residual\":"<<m.log.residual
    <<",\"Merr\":"<<m.log.Merr<<",\"Perr\":"<<m.log.Perr
    <<",\"rear\":"<<m.log.top<<",\"impulse\":"<<m.log.impulse
    <<",\"speed\":"<<m.speed<<",\"imbalance\":"<<m.worstBalance
    <<",\"torque\":"<<m.worstTorque<<"}\n";
}
