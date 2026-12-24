// Re-read the successful "seatonce" experiment. Log small time brackets,
// true fracture frames, and impulses. Neither hooks nor the model are edited.
// Keep standard headers outside the namespace of the existing executable.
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
namespace plate_study {
#include "seatstudy.cpp"
}
int main(int argc,char** argv){
  if(argc!=2)return 2;
  string base=argv[1];
  auto binary=[&](string ext){
    FILE *file=fopen((base+ext).c_str(),"wb");
    if(!file)throw runtime_error("failed to open diagnostic");
    return file;
  };
  plate_study::Options cfg;
  offsetX=.44;
  plate_study::Seat m(cfg,1,1.2e8);
  m.init();
  m.knownPairs();
  FILE *cache=binary(".bin"), *loads=binary(".loads"), *ends=binary(".ends"),
       *shutter=binary(".slices");
  m.events=binary(".csv");
  m.diagnostics=binary(".gaps");
  fprintf(m.diagnostics,"frame,k,seam,age,points,metal_gap_m,box_points,box_gap_m,impulse_Ns,contacts\n");
  fprintf(m.events,"frame,substep,time,kind,index,x,y,z,value\n");
  int seams=0;
  for(int f=90;f<=329;f++) {
    m.log.frame=f;
    m.log.frameJ=0;
    int count=f==90?0:cfg.hz/(f<=96?30:75);
    for(int k=0;k<count;k++){
      m.log.sub=k;
      double predicted=m.y+m.speed*m.dt;
      m.stepWithSeats();
      for(auto &c:m.cuts) if(c.live){
        V n;
        if(m.sample(c,n,false).empty())c.live=false;
      }
      while(seams<int(m.cuts.size())){
        auto &c=m.cuts[seams++];
        double start[]={double(c.seam),double(f),double(k)};
        fwrite(start,sizeof(start),1,ends);
        for(auto F:{c.lo,c.hi})for(auto d:{F.u,F.v,F.n}) {
          double coords[]={d.x,d.y,d.z};
          fwrite(coords,sizeof(coords),1,ends);
        }
      }
      auto capture=[&](int id,V point,V n,double lambda,V friction){
        if(lambda<=0)return;
        V p=point-V{offsetX,predicted,0.}, ft=friction/m.dt;
        double item[]={double(f),double(k),m.clock,double(id),p.x,p.y,p.z,
                       n.x,n.y,n.z,lambda/m.dt,ft.x,ft.y,ft.z};
        fwrite(item,sizeof(item),1,loads);
      };
      for(auto &q:m.hit)capture(q.e,q.p0+q.offset,q.n,q.lambda,q.friction);
      for(auto &q:m.canopyHit)capture(-1-q.id,q.origin,q.normal,q.lambda,q.friction);
      // Sample before and after each central state, at +/-1/4 output frame.
      if(k+1==count/4 || k+1==3*count/4)m.save(shutter);
    }
    m.save(cache);
  }
  for(auto f:{cache,loads,ends,shutter,m.events,m.diagnostics}){
    if(ferror(f) || fclose(f))return 3;
  }
  cout<<m.log.contacts<<" load samples; "<<seams<<" splits\n";
  return 0;
}
