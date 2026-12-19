"""One-way abrasion lights and grit for the contact-ledger films.

Use the actual sliding stations, time stamps and lateral impulses. The
calibration is optical: computed slip work is an *estimate*, not a thermal
energy or ignition model. Never emit a light from a glass failure.
"""
import numpy as np


def time_grid(insert):
    return ((40+np.arange(240)) if insert else
            np.r_[np.arange(0,61,10),np.arange(64,993,4)])/300.


def launches(raw,ledger,offset,insert):
    hits=np.fromfile(ledger,dtype='<f8').reshape(-1,14)
    # Restrict to material feetwork, studs and edges. Wing/station contacts
    # are eligible; reactions on the roof sheets are not used as steel grit.
    hits=hits[(hits[:,3]>=0)&(hits[:,3]<940)]
    idx=hits[:,0].astype(int)-90
    seg=hits[:,3].astype(int)
    tm=time_grid(insert)
    stamp=hits[:,2]
    interp=(stamp-tm[idx-1])/(tm[idx]-tm[idx-1])
    if interp.min()<-.0001 or interp.max()>1.0001:raise ValueError('Wrong abrasion clock')
    p0=raw['a'][idx-1,seg,:6].astype(float).reshape(-1,2,3)
    p1=raw['a'][idx,seg,:6].astype(float).reshape(-1,2,3)
    mid=p0+(p1-p0)*interp[:,None,None]
    y=raw['y'][idx-1]+interp*(raw['y'][idx]-raw['y'][idx-1])
    pos=hits[:,4:7].copy()
    pos[:,0]+=offset;pos[:,1]+=y
    axis=mid[:,1]-mid[:,0]
    dot=lambda a,b:np.sum(a*b,axis=-1)
    frac=np.clip(dot(pos-mid[:,0],axis)/dot(axis,axis),0.,1.)
    velocity=(p1-p0)/(tm[idx]-tm[idx-1])[:,None,None]
    vel=velocity[:,0]+(velocity[:,1]-velocity[:,0])*frac[:,None]
    impulse=hits[:,11:]
    tangent=np.linalg.norm(impulse,axis=1)
    normal=hits[:,7:10]
    plane=np.zeros_like(vel);plane[:,1]=raw['v'][idx]
    work=np.clip(dot(impulse,plane-vel),0.,680.)
    # Lower limit on local sliding avoids showers at a static seat.
    work[(tangent<2.1)|(work<3.1*tangent)]=0.
    # Density follows dissipation, suppressed over the light alloy radome.
    duct=(np.abs(hits[:,4])>7.5)&(hits[:,5]<-19.)&(hits[:,6]<5.1)
    k=np.where(duct,785.,1390.)
    rng=np.random.default_rng(746)
    seeds=np.flatnonzero(rng.random(len(hits))<(-np.expm1(-work/k)))
    result=[]
    for i in seeds:
        direction=impulse[i]/tangent[i]
        n=normal[i]
        strength=(work[i]/680)**.35
        count=rng.integers(2,7)
        for j in range(count):
            incident=vel[i]+(plane[i]-vel[i])*.63
            jitter=rng.normal(size=3)*[2.26,1.66,2.19]
            speed=incident+direction*rng.uniform(1.,5.8)+n*rng.uniform(1.7,4.7)+jitter
            # One-sided ejection. Keep sparks out of the parent surface.
            speed+=n*max(0.,2.05-(speed-plane[i])@n)
            speed=speed/max(1,np.linalg.norm(speed)/23.)
            scale=rng.uniform(.0033,.0075)*(.8+.55*strength)
            span=rng.uniform(.042,.137)*(.72+.58*strength)
            result.append((stamp[i],pos[i]+n*.007,speed,scale,span))
    return result,dict(incidents=len(seeds),sparks=len(result),sliding_indicator=float(work.sum()))


def trace(raw,ledger,offset,insert=False):
    """Analytic 3D flight with linear drag. Stop at first ground impact.
    A short trail integrates the camera response; the leading tip fades
    through white-hot, orange and deep red over a single finite lifetime.
    """
    starts,stats=launches(raw,ledger,offset,insert)
    bins=[[] for _ in raw]
    tm=time_grid(insert)
    for birth,p,v,r,life in starts:
        air=np.array([0.,1.4,-9.81/4.2])
        def at(t):return p+air*t+(v-air)*(-np.expm1(-4.2*t)/4.2)
        for f in range(np.searchsorted(tm,birth-1e-8),np.searchsorted(tm,birth+life)):
            t=max(0.,float(tm[f]-birth));age=t/life
            point=at(t)
            if point[2]<r:break
            tail=at(max(-.0001,t-(.0038 if insert else .0105)))
            if np.linalg.norm(point-tail)<.0006:continue
            radius=r*max(.06,1.-age**1.25)
            bins[f].append((point,tail,radius,age))
    stats.update(lit_frames=sum(bool(f) for f in bins),peak_draw=max(map(len,bins)))
    return bins,stats


def footprint(taps,cell=.50,window=9):
    """Local impulse budget, ~0.5 m patch and 30 ms. Emit only after
    the last impact in a bin; the sum is not an impulse applied to steel.
    """
    rows=taps[taps[:,1]==3]
    if not len(rows):return rows
    if not (np.isfinite(rows).all() and (rows[:,6]>0).all() and cell>0 and window>0):
        raise ValueError('Bad ground impacts')
    addr=np.floor(rows[:,[0,3,4]]/[window,cell,cell]).astype('i')
    _,group=np.unique(addr,axis=0,return_inverse=True)
    group=group.ravel()
    impulses=np.bincount(group,weights=rows[:,6])
    out=np.zeros((len(impulses),7),dtype='d')
    np.maximum.at(out[:,0],group,rows[:,0])
    out[:,1]=3
    out[:,2]=-1
    for k in (3,4,5):out[:,k]=np.bincount(group,weights=rows[:,k]*rows[:,6])/impulses
    out[:,6]=impulses
    return out


def grit(path,pooled=False):
    """Pick up preexisting fine floor dust only at energetic shard impacts.
    Read the recorded contact position, not a random subset of the entire room.
    """
    with np.load(path,allow_pickle=False) as g:
        taps=g['audio'].astype('d')
    rng=np.random.default_rng(8531)
    patches=footprint(taps) if pooled else taps[taps[:,1]==3]
    points=patches[patches[:,6]>3.5]
    points=points[(rng.random(len(points))<np.minimum(.45,(points[:,6]-3.5)*(.0092 if pooled else .0046)))]
    tm=time_grid(False)
    out=[[] for _ in tm]
    stats=dict(impacts=len(points))
    for tick,_,_,x,y,z,j in points:
        birth=tick/300.
        gain=min(1.,(j/20.)**.5)
        for _ in range(3):
            point=np.array([x,y,.046])+rng.normal(size=3)*[.08,.063,.006]
            v=rng.normal(size=3)*[1.2,1.45,.37]+[.4*np.tanh(x/3.),1.8,.51]
            v[2]=abs(v[2])+.31*gain
            b=birth+rng.uniform(0.,.03)
            life=rng.uniform(.31,.81)
            size=rng.uniform(.104,.225)*(.5+gain*.6)*(1.36 if pooled else 1.)
            for i in range(np.searchsorted(tm,b),np.searchsorted(tm,b+life)):
                t=tm[i]-b;u=t/life
                p=point+v*(-np.expm1(-2.2*t)/2.2)
                p[2]=max(.04,p[2]-.43*t*t)
                radius=size*(.55+1.01*np.sqrt(u))*min(1.,3.1*(1.-u))
                out[i].append([*p,radius])
    stats.update(live_frames=sum(bool(f) for f in out),peak_draw=max(map(len,out)))
    return [np.asarray(d).reshape(-1,4) for d in out],stats


if __name__=='__main__':
    from inspect_track import read
    from kit import atomic,sha
    report={}
    for k in ('precision','hero','c05'):
        key='out/trials/'+k
        raw,_=read(key)
        trail,measures=trace(raw,key+'.loads',.44,k=='c05')
        assert len(trail)==240 and all(np.isfinite([p,q]).all() and p[2]>=r and r>0 and 0<=u<=1 for frame in trail for p,q,r,u in frame)
        item=dict(slip=measures,contact_sha=sha(key+'.loads'))
        if k!='c05':
            source='out/glazing/'+('aft_precision' if k=='precision' else 'glass_hero')+'/'+k+'.glass'
            dust,meta=grit(source)
            assert all(np.isfinite(d).all() and (d[:,2]>0).all() for d in dust)
            item.update(floor=meta,glass=sha(source))
        print(k,item)
        report[k]=item
    atomic('evidence/brush.json',report)
