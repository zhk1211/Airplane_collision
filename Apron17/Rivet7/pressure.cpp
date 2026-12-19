// Read-back only. Use the original solver implementation unchanged and stream
// its final XPBD multipliers after *all* iterations, never per iteration.
// Model::save lets the caller check every byte of the original motion cache.
#define UNIT_CASE
#include "rods.cpp"
int main(int argc, char **argv) {
  if(argc!=2) return 2;
  string prefix=argv[1];
  Options cfg;
  cfg.tear=true;
  offsetX=.44;
  Model sim(cfg);
  sim.init();
  auto open=[&](string ext){
    FILE *f=fopen((prefix+ext).c_str(),"wb");
    if(!f) throw runtime_error("cannot write diagnostic");
    return f;
  };
  FILE *motion=open(".bin"), *loads=open(".loads");
  sim.events=open(".csv");
  fprintf(sim.events,"frame,substep,time,kind,index,x,y,z,value\n");
  for(int f=90; f<330; ++f){
    sim.log.frame=f;
    sim.log.frameJ=0;
    for(int k=0;k<(f==90?0:cfg.hz/(f<=96?30:75));++k){
      sim.log.sub=k;
      double predicted=sim.y+sim.speed*sim.dt;
      sim.step();
      // xyz is the *probe* in the aircraft frame at detection, including
      // the collision margin, not an actual 3D scan of contact patches.
      auto sample=[&](int i,V point,V normal,double l,V friction){
        if(l<=0) return;
        V p=point-V{offsetX,predicted,0}, jt=friction/sim.dt;
        double seq[]={double(f),double(k),sim.clock,double(i),
                      p.x,p.y,p.z,normal.x,normal.y,normal.z,
                      l/sim.dt,jt.x,jt.y,jt.z};
        if(fwrite(seq,sizeof(seq),1,loads)!=1) throw runtime_error("pressure output");
      };
      for(auto &q:sim.hit) sample(q.e,q.p0+q.offset,q.n,q.lambda,q.friction);
      for(auto &q:sim.canopyHit) sample(-1-q.id,q.origin,q.normal,q.lambda,q.friction);
    }
    sim.save(motion);
  }
  if(fclose(motion)||fclose(loads)||fclose(sim.events)) return 3;
}
