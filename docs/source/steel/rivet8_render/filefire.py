"""Iron-friction pass, seeded only at solved sliding bar/airframe contacts.
No glass event table. Time resolution of the inputs: 2400 Hz for impulses,
75 Hz for the enclosing steel pose. Optical widths are unresolved radiance
footprints, not diameters of individual metal fragments.
"""
from pathlib import Path
import numpy as np
from brush import time_grid

def sliding(raw,ledger,offset):
    a=np.fromfile(ledger,dtype='<f8').reshape(-1,14)
    a=a[(a[:,3]>=0)&(a[:,3]<940)]
    j=a[:,0].astype(int)-90
    seg=a[:,3].astype(int)
    clock=time_grid(False)
    dt=clock[j]-clock[j-1]
    if j.min()<1 or j.max()>=240 or len(raw)!=240:raise ValueError('Contact outside reel')
    u=(a[:,2]-clock[j-1])/dt
    if not((u>=-1.e-6)&(u<=1.00001)).all():raise ValueError('Mismatched stroke')
    A=raw['a'][j-1,seg,:6].astype(float).reshape(-1,2,3)
    B=raw['a'][j,seg,:6].astype(float).reshape(-1,2,3)
    C=A+(B-A)*u[:,None,None]
    p=a[:,4:7].copy()
    p[:,0]+=offset;p[:,1]+=raw['y'][j-1]+(raw['y'][j]-raw['y'][j-1])*u
    dot=lambda a,b:np.einsum('ij,ij->i',a,b)
    axis=C[:,1]-C[:,0]
    f=np.clip(dot(p-C[:,0],axis)/np.maximum(1.e-8,dot(axis,axis)),0.,1.)
    vel=(B-A)/dt[:,None,None]
    bar=vel[:,0]+(vel[:,1]-vel[:,0])*f[:,None]
    body=np.zeros_like(bar);body[:,1]=raw['v'][j-1]+(raw['v'][j]-raw['v'][j-1])*u
    n=a[:,7:10];normal=a[:,10];jt=a[:,11:14]
    if not np.allclose(dot(n,n),1.,atol=.0004):raise ValueError('Invalid normal')
    slip=body-bar
    slip-=n*dot(slip,n)[:,None]
    speed=np.linalg.norm(slip,axis=1)
    mag=np.linalg.norm(jt,axis=1)
    along=dot(slip,jt)
    # Energy-like visual weight only. Endpoint velocities cannot resolve a
    # rapidly spinning severed tip, so do not extrapolate its work unbounded.
    work=np.minimum(np.maximum(0.,along),14.*mag)
    lam=along/np.maximum(1.e-8,speed*mag)
    station=-a[:,5];x=np.abs(a[:,4]);z=p[:,2]
    nacelle=(x>8.02)&(station>19.95)&(station<27.3)&(z<4.22)
    wing=(x>3.05)&(station>19.3)&(z>=3.68)
    window=(station<6.4)&(z>7.46)
    radome=station<2.63
    # No heat from rubber, windscreen, non-metal nose cover or glass shards.
    metal=(z>1.51)&~radome&~window
    good=metal&(lam>.55)&(speed>3.36)&(mag>.82)&(normal>4.7)&(work>3.2)
    patches={}
    for i in np.flatnonzero(good):
        k=(seg[i],int(a[i,2]*83.333333))
        patches.setdefault(k,[]).append(i)
    return a,p,n,body,bar,slip,speed,work,nacelle,wing,patches

def seeds(raw,ledger,offset,rate=1.):
    a,p,n,body,bar,slip,speed,work,nacelle,wing,patches=sliding(raw,ledger,offset)
    rng=np.random.default_rng(493187)
    births=[];bands=[];classes=np.zeros(3,int);jitter=np.random.default_rng(7286)
    for (_,bucket),indices in sorted(patches.items(),key=lambda x:x[1][0]):
        ids=np.array(indices)
        amount=work[ids].sum()
        q=ids[work[ids].argmax()]
        group=0 if nacelle[q] else 1 if wing[q] else 2
        # Fade over the softer fuselage finish. A large event may emit many
        # small sparks at a single contact but never one flash per solver tick.
        minimum=(14.,26.,40.)[group]
        intensity=max(0.,amount-minimum)
        prob=-np.expm1(-rate*intensity/(139.,264.,442.)[group])
        if rng.random()>prob:continue
        pick=int(rng.choice(ids,p=work[ids]/amount))
        factor=min(1.,(intensity/520.)**.58)
        size=1+int(rng.poisson((3.9+10.1*factor)*(1.16,.87,.65)[group]))
        members=rng.choice(ids,size=size,replace=True,p=work[ids]/amount)
        classes[group]+=1
        bands.append([a[pick,2],*p[pick],*n[pick],factor,size,int(a[pick,3]),group,amount])
        for i in members:
            # Average motion at contact plus a narrow tangent-biased spray.
            # The cross-stream component is sampled once at birth.
            norm=n[i];tan=slip[i]/speed[i]
            cross=np.cross(norm,tan)
            v0=bar[i]+.63*(body[i]-bar[i])
            v=v0+tan*jitter.uniform(1.4,8.3)+cross*jitter.normal(0,2.62)
            outward=jitter.uniform(1.08,4.95)
            v+=norm*(outward-(v-body[i])@norm)
            v*=min(1.,25./max(1.e-6,np.linalg.norm(v)))
            r=jitter.uniform(.00286,.00665)*(.72+.51*factor)
            lifetime=jitter.uniform(.042,.156)*(.74+.61*factor)
            k=jitter.uniform(2.8,7.3)
            split=jitter.random() < .063*(.46+.54*factor)
            births.append((a[i,2],p[i]+norm*.011,v,r,lifetime,k,split))
    stats=dict(patches=len(patches),incidents=len(bands),families=len(births),
            nacelle=int(classes[0]),wing=int(classes[1]),skin=int(classes[2]))
    return births,np.array(bands).reshape(-1,12),stats

def trace(raw,ledger,offset,shutter,rate=1.):
    starts,marks,stats=seeds(raw,ledger,offset,rate)
    tm=time_grid(False)
    bins=[[] for _ in tm]
    by_frame=[[] for _ in tm]
    for t,x,y,z,nx,ny,nz,heat,count,seg,group,amount in marks:
        for j in range(np.searchsorted(tm,t),np.searchsorted(tm,t+.029)):
            age=tm[j]-t
            q=np.array([x,y,z])+np.array([nx,ny,nz])*.061+np.array([0.,raw['v'][j]*age,0.])
            by_frame[j].append(((heat+.29)*np.exp(-age*102.)*count,q))
    rng=np.random.default_rng(12304)
    born=0;split_events=0;returns=0;momentum_err=0
    def path(birth,p,v,r,life,k,fork,bounce=True):
        nonlocal born,split_events,returns,momentum_err
        born+=1
        terminal=np.array([0.,1.09,-9.81/k])
        def at(t):return p+terminal*t+(v-terminal)*(-np.expm1(-t*k)/k)
        end=life*rng.uniform(.298,.645) if fork else life
        impact=False
        if at(end)[2]<r:
            lo=0.;hi=end
            for _ in range(18):
                m=.5*(lo+hi)
                if at(m)[2]<r:hi=m
                else:lo=m
            end=lo;impact=True
        # Centred box exposure on the mechanical clock (not 30 Hz physical).
        half=.5*shutter/75.
        for j in range(np.searchsorted(tm,birth-half),np.searchsorted(tm,birth+end+half)):
            age=tm[j]-birth
            a=max(0.,age-half);b=min(end,age+half)
            if b<=a:continue
            t=.5*(a+b)/life
            lead=at(b);tail=at(a)
            if np.linalg.norm(lead-tail)<.00005:continue
            size=r*(max(.021,1.-t*t)**.691)*np.sqrt(.5*(b-a)/half)
            bins[j].append((lead,tail,size,t))
        last=at(end);dv=terminal+(v-terminal)*np.exp(-k*end)
        if impact:
            if bounce and life-end>.016 and dv[2]<-.94:
                returns+=1
                dv*=np.array([.67,.67,-.24])
                path(birth+end,last,dv,.62*r,(life-end)*.58,k*1.3,False,False)
        elif fork:
            split_events+=1
            a=np.cross(dv,rng.normal(size=3));a*=rng.uniform(1.2,3.5)/max(.0001,np.linalg.norm(a))
            momentum_err=max(momentum_err,np.linalg.norm(.5*(dv+a)+.5*(dv-a)-dv))
            for w in (dv+a,dv-a):path(birth+end,last,w,r*.68,(life-end)*.843,k*1.37,False)
    for row in starts:path(*row)
    stats.update(traces=born,forks=split_events,ground_returns=returns,split_error=float(momentum_err),
        lit_frames=sum(bool(f) for f in bins),peak_draw=max(map(len,bins),default=0))
    return bins,stats,by_frame,marks

if __name__=='__main__':
    from inspect_track import read
    from kit import sha,load,atomic
    from dispatch import ident
    import argparse,csv,io
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('tag',type=ident)
    parser.add_argument('--rate',type=float,default=1.);parser.add_argument('--shutter',type=float,default=.265)
    a=parser.parse_args()
    base='out/trials/precision'
    raw,_=read(base)
    table=base+'.loads'
    assert sha(table)==load('evidence/precision.json')['sha']['.loads']
    bins,stats,sources,events=trace(raw,table,.44,a.shutter,a.rate)
    assert len(bins)==240 and stats['split_error']<1.e-11 and stats['incidents']>0
    assert all(np.isfinite([x,y]).all() and min(x[2],y[2])>0 and 0<r<=.012 and 0<=t<1
        for row in bins for x,y,r,t in row)
    assert np.all((events[:,9]>=0)&(events[:,9]<940)) and np.all(events[:,3]>1.51)
    times=time_grid(False)
    buf=io.StringIO();w=csv.writer(buf)
    w.writerow(['frame','time','streaks','fresh_contacts','mm_peak_width','mean_exposure_mm'])
    for i,(f,s) in enumerate(zip(bins,sources)):
        widths=[r*2e3 for _,_,r,_ in f]
        length=[np.linalg.norm(x-y)*1e3 for x,y,_,_ in f]
        w.writerow([i+90,times[i],len(f),len(s),max(widths,default=0.),float(np.mean(length)) if f else 0.])
    doc=dict(inputs={k:sha(k) for k in (base+'.bin',table,'brush.py','filefire.py')},options=vars(a),summary=stats)
    target=Path('evidence',a.tag+'_abrasion.json')
    data=target.with_suffix('.csv')
    if target.exists():
        if data.read_bytes()!=buf.getvalue().encode() or dict(**doc,table=sha(data))!=load(target):
            raise FileExistsError(target)
    else:
        with data.open('xb') as fd:fd.write(buf.getvalue().encode())
        atomic(target,dict(**doc,table=sha(data)))
    print(stats)
    print('peak frames',np.argsort(list(map(len,bins)))[-9:]+90)
