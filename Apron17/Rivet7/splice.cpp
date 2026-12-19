// Intentionally poor counterfactual: force a vertical splice to release when
// an adjacent horizontal clip goes. Does not alter the measured hero source.
#define UNIT_CASE
#include "rods.cpp"

int main(int argc,char** argv){
  if(argc!=2)return 2;
  string prefix=argv[1];
  Options cfg;
  cfg.tear=true;
  offsetX=.44;
  Model m(cfg);
  m.init();
  FILE* bin=fopen((prefix+".bin").c_str(),"wb");
  FILE* induced=fopen((prefix+".induced").c_str(),"wb");
  m.events=fopen((prefix+".csv").c_str(),"wb");
  if(!bin||!m.events||!induced)throw runtime_error("cannot open splice output");
  fprintf(m.events,"frame,substep,time,kind,index,x,y,z,value\n");
  fprintf(induced,"frame,substep,column,level,segment,clip,damage_before\n");
  int releases=0;
  for(int f=90;f<=329;++f){
    m.log.frame=f;
    m.log.frameJ=0.;
    for(int k=0;k<(f==90?0:cfg.hz/(f<=96?30:75));++k){
      m.log.sub=k;
      m.step();
      for(int idx=0;idx<80;++idx){
        if(!m.joints[idx].broken) continue;
        int col=idx/10+idx%2,level=idx%10/2+1;
        // Exclude crown (no column segment above) and immovable side bracing.
        if(level>=5)continue;
        int j=col*m.subdiv+level*(m.subdiv/5);
        if(m.h[j].cut||!m.p[m.e[j].a].w)continue;
        if(m.e[j].a!=m.joints[idx].b)throw runtime_error("wrong node");
        fprintf(induced,"%d,%d,%d,%d,%d,%d,%.9f\n",f,k,col,level,j,idx,m.h[j].D);
        m.split(j);
        ++releases;
      }
    }
    m.save(bin);
  }
  if(fclose(bin)||fclose(induced)||fclose(m.events))return 3;
  double mass=0;
  for(auto& a:m.p)mass+=a.m;
  cout << setprecision(12) << "{\"segments\":" << m.e.size()
    << ",\"mass\":" << mass << ",\"cuts\":" << m.log.ncut
    << ",\"induced\":" << releases << ",\"maxStretch\":" << m.log.maxStretch
    << ",\"maxPen\":" << m.log.maxPen << ",\"maxFloor\":" << m.log.maxFloor
    << ",\"maxV\":" << m.log.maxV << ",\"maxW\":" << m.log.maxW
    << ",\"residual\":" << m.log.residual << ",\"y\":" << m.y
    << ",\"speed\":" << m.speed << ",\"impulse\":" << m.log.impulse
    << ",\"Merr\":" << m.log.Merr << ",\"Perr\":" << m.log.Perr
    << ",\"rear\":" << m.log.top << "}\n";
}
