// A matched-pair measurement driver, not a fourth glass solver.
// dicelib.hpp is the byte-for-byte prefix of the frozen dice.cpp before
// its CLI main. The full network is always *constructed*. Only its dynamic
// impulses and the independently controlled release delay can be disabled.
#include "dicelib.hpp"
namespace dice {
constexpr int delays[]={0,3,9,15,30,60};
struct Sample {int first,second,lag,t; double distance;};
static_assert(sizeof(Sample)==24);
vector<int> freed[993];

int measure(string file,int apply,double hold){
    offsetX=.44;bondedMode=true;seatScale=hold;
    ifstream scene(file+".scene",ios::binary),triggers(file+".triggers");
    ofstream pairs(file+".pairs",ios::binary);
    for(int i=0;i<40;i++){
        int g,t,c;double x,z;
        if(!(triggers>>g>>t>>c>>x>>z)||g<0||g>=40||panel[g].birth!=-1||t<1||t>992)return 4;
        auto &b=panel[g];b.birth=t;b.kind=c;b.seed={x,z};
    }
    table.open(file+".cells",ios::binary);
    frames.open(file+".bins",ios::binary);
    taps.open(file+".hits",ios::binary);
    timing.open(file+".release",ios::binary);
    for(int g=0;g<40;g++)partition(g);
    auto get=[&](){float a=0;scene.read((char*)&a,4);return double(a);};
    auto point=[&](){return V{get(),get(),get()};};
    for(tick=0;tick<=tickEnd;tick++){
        nose=get();planeSpeed=get();
        for(auto &f:fits){f.frame={point(),point(),point()};f.hot={get(),get()};f.inPlane=get();f.warp=get();}
        for(int i=0;i<countSteel;i++)edge(i)={point(),point()};
        if(!scene)return 5;
        int active=0;
        for(int g=0;g<40;g++)if(tick>=panel[g].birth){
            if(tick==panel[g].birth)nucleate(g);
            for(int j=g*per;j<(g+1)*per;j++)if(grains[j].loose<0){
                freeSeat(j);
                if(grains[j].loose==tick)freed[tick].push_back(j);
            }
            if(apply&&tick-panel[g].birth<240)couples(panel[g]);
            active=g+1;
        }
        if(active){
            grid();
            for(int g=0;g<active;g++)if(tick>=panel[g].birth)
                for(int i=g*per;i<(g+1)*per;i++)if(grains[i].loose>=0)fly(i);
        }
        if(tick<=60?tick%10==0:tick%4==0)expose(active*per);
        // A pair is sampled exactly L steps after its later departure.
        // In a tie only the smaller ID schedules the observation.
        for(int lag:delays)if(tick>=lag)for(int i:freed[tick-lag]){
            int row=(i%per)/cols,col=i%cols;
            auto add=[&](int j){
                int t=grains[j].loose;
                if(t<0||t>tick-lag||(t==tick-lag&&j<i))return;
                Sample s{min(i,j),max(i,j),lag,tick,(grains[i].pos-grains[j].pos).norm()};
                pairs.write((char*)&s,sizeof(s));
            };
            if(row>0)add(i-cols);
            if(row+1<rows)add(i+cols);
            if(col>0)add(i-1);
            if(col+1<cols)add(i+1);
        }
        for(int i=0;i<40;i++)bays[i].old=fits[i].frame;
    }
    frames.flush();taps.flush();timing.flush();table.flush();pairs.flush();
    if(!frames||!taps||!timing||!table||!pairs||scene.peek()!=EOF)return 6;
    if(L.below||L.touched||L.caps||L.detached!=N||L.maxError>1e-6)return 7;
    if(apply && L.locks!=L.strained+L.expired)return 8;
    cout<<L.locks<<" "<<L.strained<<" "<<L.expired<<" "<<L.unseated<<" "<<L.impacted<<"\n";
    return 0;
}
}
int main(int argc,char**argv){
    if(argc!=4)return 2;
    return dice::measure(argv[1],atoi(argv[2]),atof(argv[3]));
}
