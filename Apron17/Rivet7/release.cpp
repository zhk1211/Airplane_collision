// One pre-specified follow-up to tipstudy.cpp: stop the local split-face
// test as soon as actual metal footprints lose overlap. A returning corner
// requires a different side-contact normal; it may not resurrect this one.
#define main comparison_main
#include "tipstudy.cpp"
#undef main

int main(int argc, char** argv) {
  if (argc!=2) return 2;
  string path=argv[1];
  Options cfg;
  offsetX=.44;
  Test m(cfg,1,1.2e8);
  m.init();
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
      m.execute();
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
