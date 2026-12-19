"""One-way mortar/chalking dust advection. No density grid for the steel.
Spawns from measured clips, fuses, scraped feet and the first impulse.
"""
import numpy as np
from measure import stations

def puffs(raw,events,n,offset):
    rng=np.random.default_rng(413)
    # Bare steel fasteners don't shed billowing clouds at altitude. Keep the
    # source at masonry anchors, dragged feet and the tire contact patches.
    counts={'foot':215,'section':48}
    seeds=[]
    for row in events:
        k=row['kind'];f=int(row['frame'])-90;idx=int(row['index'])
        p=np.array([float(row[c]) for c in 'xyz'])
        if k not in counts or p[2]>1.88: continue
        j={'section':idx,'foot':(idx-87)*6*n}.get(k)
        v=np.zeros(3) if j is None else (raw['a'][f,j,:3]-raw['a'][f-1,j,:3])*75
        v=v/max(1,np.linalg.norm(v)/8.5)
        qty=counts[k]
        seeds.append((f,k,p,v,qty))
    # Pick up the fine layer of apron grit from the front tyre contact patch.
    for i in np.flatnonzero((raw['y']>5.3)&(raw['y']<9.3))[::2]:
        for side in (-1,1):
            seeds.append((i,'tyre',np.array([offset+side*.44,raw['y'][i]-6,.08]),np.array([side*1.,3.,1.]),5))
    for j in range(9):
        foot=raw['a'][:,6*n*j,:3].astype(float)
        v=np.diff(foot,axis=0)*75
        skim=(foot[1:,2]<.268)&(np.linalg.norm(v[:,:2],axis=1)>2)
        for i in np.flatnonzero(skim)[::3]:
            seeds.append((int(i+1),'trail',foot[i+1],np.clip(v[i],-7,7),11))
    groups=[]
    if not seeds:
        return [(np.empty((0,3)),np.empty((0,))) for _ in raw]
    for f,k,p,v,N in seeds:
        age=np.maximum(0,np.rint(rng.gamma(1.11,2.1,N))).astype(int)
        pos=p+rng.normal(size=(N,3))*[.119,.114,.068]
        vel=rng.normal(size=(N,3))*[1.87,1.96,1.16]+v*.396
        ground=k in ('foot','tyre','trail')
        if ground:
            vel[:,2]=abs(vel[:,2])*.65+.39
            vel[:,1]+=1.
            vel[:,0]*=1.75
        else:vel[:,2]-=1.2
        lifetime=rng.uniform(.35,1.22,N)*(1.35 if ground else .82)
        radius=rng.uniform(.083,.218,N)*(1.12 if ground else .74)
        groups.append(np.column_stack([age+f,pos,vel,lifetime,radius]))
    sources=np.concatenate(groups)
    birth=sources[:,0].astype(int)
    q=sources[:,1:4].copy()
    speed=sources[:,4:7].copy()
    age=np.zeros(len(q));span=sources[:,7];radius=sources[:,8]
    tape=[]
    dt=1/75.
    surface=stations()
    for f,r in enumerate(raw):
        active=(f>=birth)&(age<span)
        if not active.any():
            tape.append((np.empty((0,3)),np.empty((0,))));continue
        pos=q[active];v=speed[active]
        x,y,z=pos.T
        t=f*dt
        # Divergence-free trigonometric cross flow plus a decaying forward wake.
        ax=x-offset;behind=r['y']-y
        proximity=np.exp(-np.maximum(0,np.abs(ax)-2.)*.55-np.maximum(0,-behind)*.41-abs(z-4.)*.14)
        gust=.64*np.sin(.76*x+2.25*t)+.43*np.sin(1.72*z-1.11*t)
        eddy=np.column_stack([.57*np.sin(1.2*z+.43*t)+.41*np.sin(.75*y-1.19*t),gust,
                    .4*np.cos(.62*y+.76*t)+.27*np.cos(.83*x-1.42*t)])
        forward=np.column_stack([2.58*proximity*np.tanh(ax*1.6),proximity*r['v']*.64+.56,proximity*.94-.31])
        v+=(eddy+forward-v)*(dt*2.15)
        v[:,2]-=.49*dt
        pos+=v*dt
        # Exterior-only coupling: keep passive dust out of the solid loft.
        x,y,z=pos.T;a=r['y']-y
        W,B,T=[np.interp(a,surface[:,0],h) for h in surface.T[1:]]
        mid=np.interp(a,surface[:,0],np.where(surface[:,0]<2,surface[:,2:4].mean(1),6.))
        H=np.where(z>mid,T-mid,mid-B);distance=np.hypot((x-offset)/(W+.16),(z-mid)/(H+.16))
        mask=(distance<1)&(a>=0)&(a<42)
        ratio=1/np.maximum(distance[mask],.01)
        x[mask]=offset+(x[mask]-offset)*ratio;z[mask]=mid[mask]+(z[mask]-mid[mask])*ratio
        v[mask,1]=np.maximum(v[mask,1],.36*r['v'])
        v[z<.042,2]=abs(v[z<.042,2])*.18;z[:]=np.clip(z,.044,18.16)
        q[active]=pos;speed[active]=v
        age[active]+=dt
        pct=np.minimum(1,age[active]/span[active])
        rad=radius[active]*(.42+1.69*np.sqrt(pct))*np.minimum(1.,(1-pct)*3.2)
        tape.append((pos.copy(),rad.copy()))
    return tape

if __name__=='__main__':
    from inspect_track import read
    import csv,time
    cache,_=read('out/trials/hero');s=time.monotonic()
    t=puffs(cache,list(csv.DictReader(open('out/trials/hero.csv'))),10,.44)
    assert len(t)==240 and all(np.isfinite(p).all() for p,r in t)
    for f in [105,125,155,190,228,246,272,310,329]:
        p,r=t[f-90]
        if len(p):print(f,len(p),round(float(r.mean()),2),p.min(0).round(2),p.max(0).round(2))
    print('advection',time.monotonic()-s)
