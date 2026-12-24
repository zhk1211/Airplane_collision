// Wing / projected, buoyant gas on a fixed world grid. Input geometry is kinematic.
// NVRTC, no host headers. Coordinates are metres; time is structural seconds.
#define N (NX*NY*NZ)
#define PL (NX*NY)
#define TID int i=blockIdx.x*blockDim.x+threadIdx.x;if(i>=N)return; \
 int X=i%NX,Y=(i/NX)%NY,Z=i/PL;
#define WALL (X==0||Y==0||Z==0||X==NX-1||Y==NY-1||Z==NZ-1)
#define xyz float x=X*DX+OX,y=Y*DX+OY,z=Z*DX+OZ;
#define K extern "C" __global__ void
#define D __device__ __forceinline__
typedef float4 V;
D V v(float a=0,float b=0,float c=0,float d=0){return make_float4(a,b,c,d);}
D float sat(float x){return fminf(1.f,fmaxf(0.f,x));}
D float sq(float x){return x*x;}
D float sm(float a){a=sat(a);return a*a*(3-2*a);}
D float mix(float a,float b,float t){return fmaf(t,b-a,a);}
D V mix(V a,V b,float t){return v(mix(a.x,b.x,t),mix(a.y,b.y,t),mix(a.z,b.z,t),mix(a.w,b.w,t));}
D V operator+(V a,V b){return v(a.x+b.x,a.y+b.y,a.z+b.z,a.w+b.w);}
D V operator-(V a,V b){return v(a.x-b.x,a.y-b.y,a.z-b.z,a.w-b.w);}
D V operator*(float t,V a){return v(a.x*t,a.y*t,a.z*t,a.w*t);}
D V lo(V a,V b){return v(fminf(a.x,b.x),fminf(a.y,b.y),fminf(a.z,b.z),fminf(a.w,b.w));}
D V hi(V a,V b){return v(fmaxf(a.x,b.x),fmaxf(a.y,b.y),fmaxf(a.z,b.z),fmaxf(a.w,b.w));}
D float norm(V a){return sqrtf(a.x*a.x+a.y*a.y+a.z*a.z);}
D float rnd(int i){
    unsigned q=(unsigned)i*747796405u+2891336453u;
    unsigned u=((q>>((q>>28u)+4u))^q)*277803737u;
    return float((u>>22u)^u)*4.656612873e-10f-1.f;
}
D float noise(float x,float y,float z){
    int i=__float2int_rd(x),j=__float2int_rd(y),k=__float2int_rd(z);
    x=sm(x-i);y=sm(y-j);z=sm(z-k);
    int a=i+149*j+19849*k,b=a+19849;
    float l=mix(mix(rnd(a),rnd(a+1),x),mix(rnd(a+149),rnd(a+150),x),y);
    return mix(l,mix(mix(rnd(b),rnd(b+1),x),mix(rnd(b+149),rnd(b+150),x),y),z);
}
D float roll(float x,float y,float z){
    float a=noise(.85f*x,1.12f*y,z);
    float b=noise(y*2.7f+.7f,z*2.9f-a,x*2.7f);
    return .92f*a+.42f*b+.26f*noise(z*6.7f+a,x*5.9f,y*6.94f+b);
}
template<bool LIMIT>
D V sample(const V* __restrict__ a,float x,float y,float z,V &l,V &h){
    x=fminf(NX-1.001f,fmaxf(0.f,x));y=fminf(NY-1.001f,fmaxf(0.f,y));z=fminf(NZ-1.001f,fmaxf(0.f,z));
    int u=(int)x,w=(int)y,r=(int)z;int k=u+NX*w+r*PL;
    x-=u;y-=w;z-=r;
    V a0=a[k],a1=a[k+1],a2=a[k+NX],a3=a[k+NX+1],b0=a[k+PL],b1=a[k+PL+1],b2=a[k+PL+NX],b3=a[k+PL+NX+1];
    if(LIMIT){
        l=lo(lo(lo(a0,a1),lo(a2,a3)),lo(lo(b0,b1),lo(b2,b3)));
        h=hi(hi(hi(a0,a1),hi(a2,a3)),hi(hi(b0,b1),hi(b2,b3)));
    }
    return mix(mix(mix(a0,a1,x),mix(a2,a3,x),y),mix(mix(b0,b1,x),mix(b2,b3,x),y),z);
}
D V at(const V* f,float x,float y,float z){V l,h;return sample<false>(f,x,y,z,l,h);}
// First pass backtrace; the backward pass below corrects numerical diffusion.
K predict(const V* vel,const V* q,V* pv,V* pq,const V* marker,V* pm){
    TID
    V a=(DT/DX)*vel[i];
    pv[i]=at(vel,X-a.x,Y-a.y,Z-a.z);
    pq[i]=at(q,X-a.x,Y-a.y,Z-a.z);
    pm[i]=at(marker,X-a.x,Y-a.y,Z-a.z);
}
D V correct(const V* q,const V* p,V a,int i,int X,int Y,int Z,float weight){
    V l,h;
    V u=sample<true>(q,X-a.x,Y-a.y,Z-a.z,l,h);
    V back=at(p,X+a.x,Y+a.y,Z+a.z);
    return hi(l,lo(h,u+weight*(q[i]-back)));
}
// Obstacles: the floor, the moving wing, the adjacent nacelles and hull,
// and the fixed header. This is not a rigid-body force applied to the tape.
D int solid(float x,float y,float z,float nose){
    float s=.44f-x, aft=nose-y;
    if(z<.09f || (s>=12.4f && y>-.48f && y<.25f && z>=8.5f && z<18.2f))return 1;
    if(z>=18.35f && z<18.75f && y>0)return 1;
    if(s<3.45f && sq(s/3.33f)+sq((z-5.45f)/3.54f)<1.f)return 2;
    if(aft>21.f&&aft<26.36f&&sq(s-10.5f)+sq(z-2.45f)<2.32f)return 2;
    if(aft>26.f&&aft<31.36f&&sq(s-19.f)+sq(z-3.18f)<2.32f)return 2;
    float q=(aft-18.6f-.59f*s)/(11.9f-.292f*s);
    if(q>0.f&&q<.985f && fabsf(z-4.34f-.057f*s)<(.59f-.015f*s)*fminf(1.f,(1.09f-q)*2.32f)+.052f)return 2;
    return 0;
}
// Short lived expanding pilot. No source is attached to a rotor or an inlet.
// x,y,z relative to the emitter in the current frame, t is time since ignition.
D void pilot(V &a,V &q,float &expand,float x,float y,float z,float t,int kind,float vy){
    if(t<=1.e-7f)return;
    bool root=kind==2, under=kind==1;
    float size=root?.523f:(under?.577f:.844f);
    if(fabsf(x)>5.5f*size||fabsf(y)>5.7f*size||fabsf(z)>8.f*size)return;
    float sign=under?-1.f:1.f;
    z*=sign;
    float t0=under?.253f:(root?.218f:.237f);
    if(t<t0){
        float r=size*(.267f+3.48f*(1.f-expf(-t*7.01f)));
        float px=x+t*(root?-.9f:2.91f),py=y+t*(root?3.4f:3.62f),
              pz=(z-(under?.38f:.196f)-t*size*(root?0.f:under?9.72f:12.38f))/(under?1.1f:1.06f);
        // The lower sheet initially wraps to the trailing edge, then sheds.
        if(under){px=(x+.29f*z)*1.19f;py=(y+.27f*z)*1.1f;pz=(z-.51f-t*6.64f)*.72f;}
        if(root){px=(px-.186f*z)*.89f;py+=.213f*z;pz*=1.09f;}
        if(!root&&!under){
            px=(px-.116f*z)*.931f;
            py+=.152f*px;
            pz+=.098f*px+.073f*py;
        }
        // A swept hot crescent above the wing and a separate, trailing
        // tongue below it. Break radial symmetry *before* the gas is free.
        float lip=sm(t/.109f);
        float fillet=noise(.63f*px+.31f,.63f*py+.57f,.71f*pz+2.48f);
        px-=lip*pz*(under?-.14f:.23f);
        pz+=lip*(under?.18f:-.23f)*px;
        pz-=lip*(under?.21f:.42f)*fillet;
        px*=1.f-lip*(under?.042f:.13f);
        float dist=sqrtf(px*px+py*py+pz*pz);
        if(dist<1.58f*r){
            float n=roll(px*1.08f+68.41f+kind,py+.195f*kind,pz*.957f+3.65f);
            float rr=fmaxf(.01f,dist/r+.357f*n+.216f*lip*fillet);
            float g=sm((1.024f-rr)*4.05f)*sm((t0-t)/.072f);
            float m=sm((1.3f-rr)*2.54f)*sm((t0-t)/.097f);
            float f=roll(px*1.97f,py*1.41f+7.44f,pz*1.334f-.95f*t);
            float h=fmaxf(.12f,1.f+.43f*f+.23f*n);
            V seed=v(1.f,.973f*h+.077f,1.072f+.418f*f,.136f+.091f*f);
            q=hi(q,g*seed);
            float grow=24.395f*size*expf(-t*7.01f);
            float vr=grow/r;
            float spin=4.71f*n;
            V driver=v((root?.88f:-2.85f)+vr*px+spin,vy-3.06f+vr*py+6.48f*f,
                 sign*((root?1.93f:under?15.7f:11.45f)*size+vr*pz+2.92f*n));
            driver.x+=lip*(under?-2.85f:2.4f)*fillet+lip*(under?-1.92f:1.09f)*pz;
            driver.z+=lip*(under?1.39f:-1.77f)*px;
            a=mix(a,driver,m*sat(DT*47.f));
            expand+=m*fminf(66.f,vr*2.84f);
        }
    }
    // A fed flame at the skin trails the detached head, leaving glowing folds.
    float tail=under?.581f:root?1.62f:.889f;
    // Short directly fed collar, spanning the lower head to the upper cap.
    // Cooling is faster above the seam than at the hot surface.
    if(t<1.45f && z>-.24f && z<4.7f){
        float height=(root?.78f:under?2.1f:3.2f)*sm(t/.246f)*sm((.64f-t)/.363f);
        float slope=under?.437f:(root?-.193f:.215f);
        float radial=sqrtf(sq((x+z*slope)*.93f)+sq((y+.61f*z)*1.14f));
        if(radial<2.27f*size && z<height+.15f){
            float g=roll(x*1.63f+.578f*t,y*1.45f,z*1.63f-5.74f*t);
            float env=sm((height-z)/.723f)*sm((.677f-t)/.341f)*sm(t/.109f);
            float edge=sm((1.152f-radial/size+.681f*g)*2.43f)*env;
            q=hi(q,edge*v(.96f,1.025f+.181f*g,1.28f+.18f*g,.088f));
            a=mix(a,v(-1.86f+g*2.8f,vy-4.73f,sign*(root?1.03f+.84f*g:5.8f+2.3f*g)),sat(DT*14.f*edge));
            expand+=(root?2.4f:4.79f)*edge;
        }
    }
    if(t<tail && z>-.4f && z<2.38f && fabsf(x)<2.32f && fabsf(y)<2.53f){
        float u=roll(x*2.6f+22.f,y*1.85f,z*2.4f-t*4.3f);
        float scale=size*( .449f+.434f*expf(-t*1.81f))*(under?1.42f:1.f);
        float rad=sqrtf(sq(x*.61f)+sq((y+z*.434f)*1.17f)+sq((z-.31f)*.624f));
        float g=sm((1.16f-rad/scale+.6f*u)*2.92f)*sm((tail-t)/.335f)*sm(t/.086f);
        float h=sm((tail-t)/.481f)*sm(t/.132f);
        q=hi(q,g*v(.85f,.326f*h+.37f+.28f*u,1.045f+.29f*u,.121f));
        a=mix(a,v(2.45f*u-.29f,vy-3.26f,sign*size*(root?1.62f+1.21f*u:5.27f+u*2.81f)),sat(DT*32.f*g));
        expand+=7.85f*g;
    }
}
// R11. Separated pockets at the wing skin and a shorter oxygen-poor fold.
// The gas marker and radiative proxies here are artistic dimensionless fields,
// *not* measured fuel loads, pressures or structural damage thresholds.
D void seam(V &a,V &q,V &label,float &expand,float x,float y,float z,float t,float vy){
    if(t<=1.e-7f||t>.58f||fabsf(x)>3.12f||fabsf(y)>2.71f||z>2.1f||z<-.7f)return;
    // Local wing axes near s=5.97, chord=.623. Model surface instead of a
    // horizontal floating source. x negative is outboard; camera is aft.
    float span=5.97f-x;
    float chord=(.623f*(11.9f-.292f*5.97f)+.59f*x-y)/(11.9f-.292f*span);
    float profile=.971f-(chord-.52f)*(.971f-.827f)/(.69f-.52f);
    if(chord>.69f)profile=.827f-(chord-.69f)*.290f/.148f;
    if(chord>.838f)profile=.537f-(chord-.838f)*.43f/.143f;
    float height=z+.057f*x+.88375f*(.59f-.015f*5.97f)-profile*(.59f-.015f*span);
    if(chord<.22f||chord>.98f||height<0.f||height>1.74f)return;
    float r=roll(.98f*x+38.6f,1.07f*y,1.7f*height-1.73f*t);
    float lace=roll(2.36f*x+15.f,2.93f*y-.76f*t,2.74f*height-4.35f*t);
    float s=x-.18f*r;
    float b=y-.42f*x+.31f+.20f*sinf(3.4f*x+.28f)+.122f*r;
    // Three staggered fronts at fixed skin locations; the outboard one
    // catches first. Reach is finite. No moving z centre in any term.
    float age0=t-.007f*fabsf(s+.28f);
    float age1=t-.041f-.034f*fabsf(s+1.48f);
    float age2=t-.093f-.027f*fabsf(s-.82f);
    float g0=sm(age0/.021f)*sm((.161f-age0)/.084f);
    float g1=sm(age1/.043f)*sm((.192f-age1)/.089f);
    float g2=sm(age2/.065f)*sm((.185f-age2)/.091f);
    float arch=sm(1.f-sq((s+.26f)/1.35f)-sq((b-.07f)/.86f));
    float h=height-.349f-.251f*arch-.187f*r-.094f*s;
    float front=sm(t/.139f);
    float g=(.77f+.23f*front);
    float d0=sq((s+.28f)/(.93f*g))+sq(b/(.58f*g))+sq(h/(.795f*g));
    // Narrow, raked lip interleaves with the hot middle. Its support is
    // intentionally long and thin rather than a second round reservoir.
    float d1=sq((s+1.5f+.48f*b-.47f*h)/1.07f)+sq((b-.111f-.31f*h)/.394f)+sq((h-.015f)/.442f);
    float d2=sq((s-.762f-.35f*h)/.489f)+sq((b+.65f)/.638f)+sq((h-.097f)/.654f);
    float mix0=1.f+.385f*r+.241f*lace;
    float l0=g0*sm((mix0-d0)*1.68f),l1=g1*sm((mix0-d1)*1.91f),l2=g2*sm((mix0-d2)*1.64f);
    float very=fmaxf(l0,fmaxf(l1,l2));
    // Soft, finite afterglow on the broken seam. No hot vertical feed.
    float coat=sm((.575f-t)/.216f)*sm((t-.138f)/.113f)*
        sm(2.2f*(.95f+.51f*lace-sq((s+.84f)/1.21f)-sq((b-.13f)/.236f)-sq((height-.325f)/.26f)));
    if(very<.002f&&coat<.002f)return;
    float head=sm((.276f-t)/.163f);
    float air=sat(.5f+.73f*lace-.38f*r);
    float cooler=l1/(l0+l1+l2+.014f);
    float shoulder=l2/(l0+l1+l2+.014f);
    // Fresh central folds burn through dark peripheral material. Use
    // bounded relaxation, not a new high-temperature ball copied every frame.
    float lean=(.121f+.32f*air+.249f*head+.167f*arch)*(1.f-.258f*cooler+.18f*shoulder);
    V source=v(.97f,lean, .83f+.423f*air+.346f*head+.363f*arch-.174f*cooler+.284f*shoulder,
               .217f+.41f*(1.f-air)+.313f*(1.f-head)+.398f*cooler+.521f*coat);
    float relax=sat((157.f*very+42.f*coat)*DT);
    float wrinkle=roll(1.66f*s+.353f,2.33f*b-3.84f*t,1.86f*height-.31f);
    label=mix(label,source.x*v(1.f,wrinkle,shoulder-cooler-.59f*coat,0),relax);
    q=mix(q,source,relax);
    float slip=(x+.53f+.25f*r);
    float lateral=slip*rsqrtf(.271f+slip*slip);
    float sweep=3.67f*head+.83f;
    V target=v(.76f+sweep*lateral+2.86f*lace+.38f*shoulder-2.79f*cooler-2.44f*coat,
               vy-2.58f+2.91f*b+1.82f*r-3.93f*cooler+1.64f*shoulder,
               1.56f+1.31f*lace+1.95f*sm(t/.14f)+2.08f*arch-1.11f*cooler+2.44f*shoulder);
    a=mix(a,target,sat(DT*(42.f*very+12.f*coat)));
    expand+=very*(22.f+63.f*head)*(1.f+.35f*r-.49f*cooler+.316f*shoulder)+2.37f*coat;
}

K advect(const V* vel,const V* q,const V* pv,const V* pq,V* un,V* qn,float* src,
         float time,float nose,float vy,float cx,float cy,float cz,float rx,float ry,float rz,
         const V* tag,const V* pt,V* tn){
    TID xyz
    int mask=solid(x,y,z,nose);
    if(mask||WALL){
        un[i]=mask?v(0,(mask==2?vy:0),0,-1):v(-.48f,-.71f,0,0);
        qn[i]=v();tn[i]=v();src[i]=0;return;
    }
    V move=(DT/DX)*vel[i];
    V a=correct(vel,pv,move,i,X,Y,Z,.217f);
    V gas=correct(q,pq,move,i,X,Y,Z,.472f);
    // Tag: source fraction, signed eddy pattern, inboard vs sooty lip,
    // residence time. Transport carrier-weighted moments, not coordinates.
    V label=correct(tag,pt,move,i,X,Y,Z,.459f);
    float expand=0.f;
    a.w=0;
    // q: mass marker, finite combustible, sensible heat, soot.
    float mass=gas.x;
    if(mass>1.e-5f){
        float mixf=sat(gas.y/(mass+.013f)),h=gas.z/(mass+.013f);
        float inv=1.f/(mass+.009f);
        float port0=sat(label.x*inv);
        float slip=2.f*sat(.5f+.5f*label.y*inv)-1.f;
        float lobe=2.f*sat(.5f+.5f*label.z*inv)-1.f;
        float port=port0*sm((time-SECOND-.076f)/.145f);
        // A lean, soot-rich rim: consumption controls the neck, not an
        // animated mask on the image. Leave pockets with slower burning.
        float eddy=0.f;
        if(port>0.f)eddy=noise(x*1.23f,y*1.07f-.59f*time,z*.97f-2.73f*time);
        // Spatial transition avoids a step at the measurement plane.
        float outboard=1.f-port0;
        float rip=noise(1.34f*x+11.7f,1.29f*y-.75f*time,1.14f*z-2.95f*time);
        float after=sm((time-SECOND-.18f)/.22f);
        float mixrate=outboard*(1.031f+.34f*rip+.695f*sm((time-.231f)/.247f))+
            (1.f-outboard)*after*(.693f+.237f*rip);
        float rate=1.056f+mixrate+port*(.657f+.558f*eddy)+.48f*sat(1.f-mass)+.14f*(1.f-mixf);
        float aged=sm((label.w*inv-.097f)/.145f);
        rate*=fmaxf(.48f,1.f+.29f*slip-.23f*lobe+port*aged*(.134f+.32f*eddy));
        float df=fminf(gas.y,DT*rate*mass*sm(h*2.8f));
        gas.y-=df;
        gas.w=gas.w*(1.f-.116f*DT)+df*(.613f+.168f*mixf+.448f*port);
        gas.z=fmaxf(0.f,gas.z*(1.f-DT*(1.54f+.444f*sat(1.f-mass)+outboard*.91f+
                            (1.34f+.52f*rip)*sm((.19f-mixf)/.19f)))+df*1.6f);
        gas.x*=1.f-.161f*DT;
        float tip=port0*sm((time-SECOND-.068f)/.125f);
        a.z+=DT*((17.85f+tip*(27.61f+8.37f*lobe)+4.45f*slip)*gas.z+.28f*gas.w);
        // Heat produces a short free expansion even outside the footprint.
        // Taper as mass/fuel deplete. Not a launch velocity.
        expand+=(.84f+port*1.94f*sm((.571f-time+SECOND)/.376f))*df/DT;
        // The baseline transports concentrations as passive scalars.
        // Approximate dC/dt=-C div(v) in the free reacting neck only.
        // This is not a conservative mass discretisation or a fuel model.
        float dil=1.f/(1.f+port*DT*expand*.215f);
        gas=dil*gas;
        label.w+=DT*mass;
        label=(gas.x/mass)*label;
        float side=port*sat(mass*4.f);
        float shear=sm((z-rz-.72f)/1.44f);
        // A shear layer above the wing. Torque on a finite patch, not a
        // trajectory prescribed to the gas. Pressure solves follow this.
        float tdx=x-rx+.65f,tdz=z-rz-1.46f;
        float turn=12.83f*expf(-.237f*sq(tdx)-.261f*sq(tdz));
        float lip=sm((z-rz-1.15f)/1.78f);
        float pull=4.2f*sat(tdx+.4f);
        a.x+=DT*side*(6.37f*eddy-1.39f+14.24f*shear+turn*tdz+4.54f*slip+.73f*lobe-pull
                        +lip*(5.1f*fmaxf(0.f,-tdx)-6.3f*sat((z-rz-4.4f)*.7f)));
        a.y+=DT*side*(5.81f*eddy+1.19f+5.23f*lobe);
        a.z+=DT*side*(-turn*tdx+aged*(3.87f+8.3f*sat(h-.333f))*lip);
        // The descending sheet hits an impermeable floor. Resolve a broad
        // under-wing wall jet, with greater entrainment at its curling rim.
        // This is a closure for sub-grid mixing, not a second floor emitter.
        if(z<4.92f&&outboard>.01f){
            float ground=outboard*sm((time-.279f)/.205f)*sm((4.92f-z)/2.34f);
            float bx=x-cx+1.07f, by=y-cy+.72f*vy*time;
            float wall=sm((1.17f-z)/1.02f);
            float radius=rsqrtf(.33f+sq(bx)+sq(by));
            float jet=ground*wall*sat(mass*3.f)*radius;
            a.x+=DT*jet*(12.2f+5.4f*rip)*bx;
            a.y+=DT*jet*(14.7f-4.1f*slip)*by;
            a.z+=DT*ground*(gas.z*22.2f+8.53f*sat(mass*3.f)+2.42f*slip);
            float entrain=1.f/(1.f+DT*ground*(.49f+2.57f*wall+.527f*sat(1.f-mass)));
            gas=entrain*gas;label=entrain*label;
        }
        float k=DT*sat(mass*4.f);
        a.x+=k*1.72f*sinf(3.53f*y+1.64f*z-1.3f*time);
        a.y+=k*2.81f*cosf(3.34f*z+1.25f*x-2.285f*time);
        a.z+=k*2.68f*sinf(3.84f*x-1.37f*y+.87f*time);
    }else label=v();
    a=mix(a,v(-.53f,-.87f,0),DT*(.28f+.024f*norm(a)));
    V prev=gas;
    pilot(a,gas,expand,x-cx,y-cy,z-cz,time,0,vy);
    pilot(a,gas,expand,x-cx+.18f,y-cy+.32f,z-cz+.695f,time-.093f,1,vy);
    if(gas.x>prev.x||gas.y>prev.y){
        float g=sat((gas.y-prev.y)/(gas.y+.022f));
        float wrinkle=roll((x-cx)*1.31f,(y-cy)*1.27f-.5f*time,(z-cz)*1.19f-2.81f*time);
        float add=fmaxf(0.f,gas.x-(1.f-g)*prev.x);
        label=(1.f-g)*label+add*v(0,wrinkle,0,0);
    }
    seam(a,gas,label,expand,x-rx,y-ry,z-rz,time-SECOND,vy);
    tn[i]=hi(gas.x*v(0,-1,-1,0),lo(gas.x*v(1,1,1,1.4f),label));
    un[i]=a;qn[i]=gas;src[i]=DX*expand;
}
// Confinement uses curl of the transported velocity and its norm gradient.
K curl(const V* u,V* omega){
    TID
    if(WALL||u[i].w<0){omega[i]=v();return;}
    V x=u[i+1]-u[i-1],y=u[i+NX]-u[i-NX],z=u[i+PL]-u[i-PL];
    V w=.5f*v(y.z-z.y,z.x-x.z,x.y-y.x);
    w.w=norm(w);omega[i]=w;
}
K vort(const V* w,V* u,const V* q){
    TID
    if(WALL||u[i].w<0||q[i].x<.0005f)return;
    V g=v(w[i+1].w-w[i-1].w,w[i+NX].w-w[i-NX].w,w[i+PL].w-w[i-PL].w);
    V a=w[i];
    V f=v(g.y*a.z-g.z*a.y,g.z*a.x-g.x*a.z,g.x*a.y-g.y*a.x);
    u[i]=u[i]+(DT*21.5f*sat(q[i].x*5.f)/(.01f+norm(g)))*f;
}
K divergence(const V* u,float* src){
    TID
    if(WALL||u[i].w<0){src[i]=0;return;}
    // Forward face samples, obstacle faces inherit the corresponding speed.
    V a=u[i],x=u[i+1],y=u[i+NX],z=u[i+PL];
    src[i]=(x.w<0?x.x:a.x)-u[i-1].x+(y.w<0?y.y:a.y)-u[i-NX].y+(z.w<0?z.z:a.z)-u[i-PL].z-src[i];
}
K pressure(const V* u,const float* src,const float* p,float* out,int relax){
    TID
    if(WALL||u[i].w<0){out[i]=0;return;}
    float a=p[i];
    float sum=(u[i-1].w<0?a:p[i-1])+(u[i+1].w<0?a:p[i+1])
             +(u[i-NX].w<0?a:p[i-NX])+(u[i+NX].w<0?a:p[i+NX])
             +(u[i-PL].w<0?a:p[i-PL])+(u[i+PL].w<0?a:p[i+PL]);
    float r=(sum-src[i])*.166666667f;
    out[i]=mix(a,r,.817f)*(relax?.804f:1.f);
}
K project(const V* u,const float* p,V* out){
    TID
    V a=u[i];if(WALL||a.w<0){out[i]=a;return;}
    V x=u[i+1],y=u[i+NX],z=u[i+PL];
    a.x=x.w<0?x.x:a.x-(p[i+1]-p[i]);
    a.y=y.w<0?y.y:a.y-(p[i+NX]-p[i]);
    a.z=z.w<0?z.z:a.z-(p[i+PL]-p[i]);
    out[i]=fminf(1.f,36.f/(.01f+norm(a)))*a;
}
// Two staggered material-noise layers. Each rides the actual velocity for
// 48 ticks (160 ms); a layer is only re-seeded at zero blend weight. This
// avoids both long-term streak stretching and screen-space noise boiling.
// The layers do not change heat, momentum, pressure or source positions.
K detail_back(const V* vel,const V* prev,V* scratch){
    TID
    V u=(DT/DX)*vel[i];
    scratch[i]=at(prev,X-u.x,Y-u.y,Z-u.z);
}
K details(const V* vel,const V* q,const V* next,const V* prev,const V* scratch,V* now,int tick){
    TID
    if(next[i].x<.00032f||WALL){now[i]=v();return;}
    xyz
    V u=(DT/DX)*vel[i];
    V d=correct(prev,scratch,u,i,X,Y,Z,.462f);
    bool fresh=at(q,X-u.x,Y-u.y,Z-u.z).x<.0028f;
    if(tick%48==0||fresh){
        float shift=2.39f*float(tick/48);
        d.x=roll(2.42f*x-32.72f+shift,2.52f*y,2.44f*z);
        d.y=noise(5.2f*z+18.19f,5.6f*x+shift,5.71f*y);
    }
    if(tick%48==24||fresh||tick==0){
        float shift=1.73f*float((tick+24)/48);
        d.z=roll(2.34f*z,2.58f*y-17.24f+shift,2.7f*x);
        d.w=noise(5.83f*y,5.44f*z-6.73f+shift,5.42f*x);
    }
    now[i]=d;
}
// Sparse transport to the VDB stage; no baked 2D sprites.
K pack(const V* q,uint2* list,unsigned* n,float time,const V* tag,const V* folds,int tick){
    TID xyz
    V a=q[i];
    if(!isfinite(a.x+a.y+a.z+a.w+tag[i].x+tag[i].y+tag[i].z+tag[i].w)){atomicAdd(n+1,1u);return;}
    if(a.x<.0047f)return;
    float drift=2.674f;
    float u=x+.73f*time,w=y+.43f*time,r=z-drift*time;
    float flex=roll(u*.94f,w*1.14f,r*.97f);
    float warp=.36f*roll(w*.88f,r*1.13f,u*1.27f);
    float mix0=roll(r*.74f+31.4f,u*1.394f,w*1.28f);
    float c=.5f-.5f*cosf(.130899694f*float(tick%48));
    float c0=c*rsqrtf(c*c+sq(1.f-c)),c1=(1.f-c)*rsqrtf(c*c+sq(1.f-c));
    V d=folds[i];
    if(!isfinite(d.x+d.y+d.z+d.w)){atomicAdd(n+1,1u);return;}
    float mid=c0*d.x+c1*d.z, grain=c0*d.y+c1*d.w;
    // Keep the large-scale solution independent of material layer resets.
    // The sub-grid creases are redistributed locally *after* compaction.
    float ax=X+3.4f*flex,ay=Y-7.33f*warp,az=Z+3.21f*mix0;
    V label=at(tag,ax,ay,az);
    a=at(q,ax,ay,az);
    if(a.x<.0047f)return;
    float inv=1.f/(a.x+.018f);
    float fuel=a.y*inv,heat=a.z*inv;
    float edge=sm((a.x-.014f)*5.4f);
    float root=sat(label.x*inv);
    float streak=label.y*inv;
    float life=label.w*inv;
    float detail=.59f*flex+.84f*streak+.61f*roll(2.18f*u+warp,2.89f*w,2.46f*r+.36f*mix0)
                   +.34f*noise(5.81f*w,6.67f*r+flex,6.48f*u);
    // After burnout, distinguish soot under residual heat from flame.
    // The F high-detail material otherwise remains emissive with no fuel.
    float embers=sm((fuel+.035f+.042f*detail)*6.69f);
    float mixfire=(.29f+.71f*embers)*sm((fuel+.075f+detail*.226f)*3.16f)*sm((heat-.23f+.20f*detail)*2.4f);
    float hot=sat((.68f*heat+.213f*sat(fuel))+.298f*detail);
    float bright=edge*mixfire*sq(hot)*sq(fmaxf(.025f,.599f+.976f*detail));
    float dark=1.09f*sm((.863f-fuel-.355f*detail)*2.148f);
    float den=(a.w*(.631f+dark)+.262f*a.x)*fmaxf(.15f,1.f+.42f*mix0-.23f*detail);
    // Inhomogeneous black rim, luminous folds surviving in the current.
    float knot=label.z*inv;
    den*=(1.f+.417f*root*sm(life/.21f)-.17f*streak-.21f*knot)
        *(1.f-.222f*(1.f-root)*sm((life-.33f)/.4f));
    bright*=(.965f+.27f*streak+.21f*sm(life/.53f))*(1.f-.15f*root+.24f*knot);
    // A broad hot shoulder and a cooler, mixed-in neck. All masks use
    // carrier, age and the advected gas; nothing is attached to a pixel.
    float shoulder=root*sm((life-.26f)/.34f)*sm((heat-.31f)*1.58f);
    float rim=sm((.82f-a.x)*2.2f)*sm((a.x-.018f)*7.5f);
    bright*=1.f+.371f*shoulder+rim*(.137f+.31f*shoulder);
    den*=1.f-.111f*shoulder;
    if(den<.0023f&&bright<.00015f)return;
    unsigned dbits=__float2uint_rn(sqrtf(sat(den*.25f))*2047.f);
    unsigned bbits=__float2uint_rn(sqrtf(sat(bright*.5f))*2047.f);
    unsigned cbits=__float2uint_rn(sat(hot*mixfire)*1023.f);
    unsigned j=atomicAdd(n,1u);
    // N < 2^25. Seven spare bits in the transient transfer store a
    // bounded signal. The host strips these bits *before* writing the tape.
    float fold=tanhf(2.84f*mid+2.52f*grain);
    unsigned micro=__float2uint_rn(63.f*(1.f+fold));
    list[j]=make_uint2(unsigned(i)|(micro<<25),dbits|(bbits<<11)|(cbits<<22));
}
