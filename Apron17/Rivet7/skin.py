"""One-way local dynamic skin response to the stored XPBD contact impulses.

A radial chart unfolds the front of the fuselage. Small normal displacements
live on a square plate with a yielding bed and positive hardening. The
stiffener boundary is tapered, and the periphery held. No shell stress claim,
no feedback to the rigid collision envelope. All lengths in metres.
"""
from pathlib import Path
import numpy as np
from measure import stations

N=153
DX=.09375
DT=1./2400.
CENTRE=N//2
RHO=102.     # effective supported areal mass (not bare skin)
T=1.42e5     # in-plane pretension surrogate
B=1100.      # smooth bending support
K=2.74e7     # local backing stiffness
H=1.2e7      # hardening
YIELD=2.2e5  # effective support pressure
DRAG=177.    # damping rate

def loft_table():
    s=stations()
    cap=np.linspace(0,np.sqrt(.65),31)**2
    w=np.sqrt(4.21*cap-(4.21*.65-1.54**2)/(.65**2)*cap**2)
    mid=5.875-.07*cap/.65
    height=w*(1.245/1.54)
    a=np.vstack((np.column_stack([cap,w,mid-height,mid+height]),s[3:9]))
    x=a[:,0]
    centre=np.where(x<2,a[:,2:4].mean(1),6.)
    radius=.5*a[:,1]+.25*(a[:,3]-a[:,2])
    arc=np.r_[0,np.cumsum(np.hypot(np.diff(x),np.diff(radius)))]
    return np.column_stack((a,centre,arc))
TABLE=loft_table()

def sample_rings():
    """Axial refinement without changing the piecewise-linear loft."""
    ring=[]
    for a,b in zip(TABLE[:-1],TABLE[1:]):
        if a[0]>=6.0: break
        count=max(1,int(np.ceil((b[5]-a[5])/.064)))
        for s in np.linspace(0.,1.,count,endpoint=False):
            u=a+(b-a)*s
            if u[0]==0.:
                u[:4]=[0.,.012,5.86,5.89]
            ring.append(tuple(u[:5]))
    return ring


def chart(q):
    """Body coordinates to the radial chart, including the axial nose limit."""
    x,y,z=q.T
    a=np.maximum(0,-y)
    curve=TABLE[:,0]
    interp=lambda v: np.interp(a,curve,v)
    w,low,top,m,arc=[interp(v) for v in TABLE.T[1:]]
    h=np.where(z>m,top-m,m-low)
    c=np.divide(w,h,out=np.ones_like(w)*1.54/1.245,where=h>1.e-7)
    theta=np.arctan2(x,(z-m)*c)
    radius=np.hypot(x,(z-m)*c)
    arc=arc+(radius-w)*np.clip(1.-a/.9,0,1)*.92
    return np.column_stack((np.sin(theta)*arc,np.cos(theta)*arc))


def motion_basis(xyz):
    """Bilinear addresses, outward normals and a soft taper at the boundary."""
    x,y,z=xyz.T
    uv=chart(xyz)
    a=np.clip(-y,0,6.01)
    curve=TABLE[:,0]
    interp=lambda v: np.interp(a,curve,v)
    w,low,top,m,arc=[interp(v) for v in TABLE.T[1:]]
    h=np.where(z>m,top-m,m-low)
    theta=np.arctan2(uv[:,0],uv[:,1])
    sn,cs=np.sin(theta),np.cos(theta)
    def gradient(col):
        return interp(np.gradient(TABLE[:,col],curve))
    dz=gradient(4)
    dheight=np.where(z>m,gradient(3)-dz, dz-gradient(2))
    nx=sn
    nz=cs*np.divide(w,h,out=np.ones_like(w)*1.54/1.245,where=h>1.e-7)
    ny=gradient(1)*sn**2+(dheight*cs+dz)*nz
    cap=a<.64
    nx[cap]=x[cap]
    nz[cap]=(z[cap]-m[cap])*(1.54/1.245)**2
    ny[cap]=2.105-a[cap]*(4.21*.65-1.54**2)/(.65**2)-.07/.65*nz[cap]
    normal=np.column_stack([nx,ny,nz])
    normal/=np.maximum(np.linalg.norm(normal,axis=1)[:,None],1.e-8)
    taper=np.clip((5.52-a)/1.01,0,1)*np.clip((7.91-z)/.41,0,1)*np.clip((z-3.32)/.51,0,1)
    normal*= (taper*taper*(3.-2.*taper))[:,None]
    addr=np.clip(uv/DX+CENTRE,0,N-1.00001)
    x0,z0=addr.astype(np.int32).T
    dx,dz=(addr-np.column_stack([x0,z0])).T
    j=(x0+z0*N)[:,None]+np.array([0,1,N,N+1])
    weights=np.column_stack([(1-dx)*(1-dz),dx*(1-dz),(1-dx)*dz,dx*dz])
    return j,weights,normal


def at(field,basis):
    j,w,n=basis
    return (field.ravel()[j]*w).sum(axis=1)


def spread(q):
    # Centre of detection is just outside the rigid body. Use the actual
    # substep probe normal to project through the 45 mm contact allowance.
    xyz=q[:,4:7]-.045*q[:,7:10]
    uv=chart(xyz)/DX+CENTRE
    x,z=uv.T
    k,j=np.mgrid[-5:6,-5:6].reshape(2,-1)
    xx=np.rint(x).astype(int)[:,None]+k
    zz=np.rint(z).astype(int)[:,None]+j
    squared=(xx-x[:,None])**2+(zz-z[:,None])**2
    A=np.exp(-.5*squared/1.33**2)
    valid=(xx>1)&(xx<N-2)&(zz>1)&(zz<N-2)
    A*=valid
    A/=np.maximum(1.e-12,A.sum(axis=1)[:,None])
    return np.clip(xx+zz*N,0,N*N-1),A*q[:,10,None]


def lap(x):
    out=-4.*x
    out[1:]+=x[:-1];out[:-1]+=x[1:]
    out[:,1:]+=x[:,:-1];out[:,:-1]+=x[:,1:]
    return out/(DX*DX)


def tape(path,steps=2,high_speed=False):
    dt=DT/steps
    cfl=dt*((T*8/DX**2+B*64/DX**4+K)/RHO)**.5
    if not 0<cfl<1.8: raise ValueError(f"Unstable plate timestep: {cfl:.3f}")
    hits=np.fromfile(path,dtype='<f8').reshape(-1,14)
    q=hits[(hits[:,5]>=-5.56)&(hits[:,6]>3.32)&(hits[:,6]<7.92)&(hits[:,3]>=0)&(hits[:,3]<940)]
    idx,load=spread(q)
    # The master begins contact at F097. C05 instead samples every eight
    # steps starting at F094. Integrate exactly the same physical clock.
    if high_speed:
        assert q[:,0].min() >= 111 and q[:,0].max() <= 329
        stride, first, count = 8, 91, 239
    else:
        assert q[:,0].min() >= 97 and int(q[:,0].max()) < 200
        stride, first, count = 32, 97, int(q[-1,0])+11-96
    tick=((q[:,0]-first)*stride+q[:,1]).astype(int)
    assert tick[0] >= 0 and np.all(np.diff(tick) >= 0)
    u=np.zeros((N,N));v=u.copy();plastic=u.copy();wear=u.copy()
    result=[(u.copy(),wear.copy())]*(first-90)
    cursor=0
    for step in range(count*stride):
        while cursor<len(tick) and tick[cursor]==step:
            j=idx[cursor]
            v.ravel()[j]+=load[cursor]/(DX**2*RHO)
            wear.ravel()[j]+=load[cursor]/DX**2
            cursor+=1
        for _ in range(steps):
            L=lap(u)
            drive=T*L-B*lap(L)-K*(u-plastic)
            v=(v+drive*(dt/RHO))/(1.+DRAG*dt)
            u+=v*dt
            # Unilateral plastic indentation, elastic recovery above a hardened bed.
            yield_excess=K*(u-plastic)-H*plastic-YIELD
            plastic+=np.maximum(0.,yield_excess)/(K+H)
        if step%stride==stride-1:
            result.append((u.astype('f'),wear.astype('f')))
    if cursor!=len(tick) or not np.isfinite(u).all():
        raise ValueError("Invalid skin history")
    return result+[result[-1]]*(240-len(result))

if __name__=="__main__":
    import time
    start=time.monotonic()
    t=tape("out/trials/hero.loads")
    for f in (96,97,102,108,115,125,133,145,329):
        u,w=t[f-90];print(f,round(float(u.min()),5),round(float(u.max()),5),
            round(float(np.max(abs(np.gradient(u)[1]/DX))),3),round(float(w.max()),1))
    print("Elapsed",time.monotonic()-start)

# The inlet lip is an annular, damped line resting on the cowling.
# Independent normal and axial responses. Never change the stored rigid-body
# speed, or move the fan, pylon or wing with one patch of the front casing.
PODS = ((-10.5,21.,2.45),(10.5,21.,2.45),(-19.,26.,3.18),(19.,26.,3.18))
ANGLES = 128
LIP = 1.49
DS = LIP*2*np.pi/ANGLES

def rim_trace(path):
    hits=np.fromfile(path,dtype='<f8').reshape(-1,14)
    # dynamic line mass and effective elastic support per metre
    mass=68.
    k=1.77e7
    hard=1.67e7
    yield0=2.86e5
    tension=1.24e5
    EI=710.
    drag=206.
    # Work in body coordinates; filter for the outer inlet rim, not probes
    # crossing the empty disk or the supports of the engine.
    count=len(PODS)
    P=np.zeros((90*32,count,ANGLES,2),dtype='f')
    for i,(X,A,Z) in enumerate(PODS):
        x=hits[:,4]-X
        z=hits[:,6]-Z
        u=-hits[:,5]-A
        r=np.hypot(x,z)
        radial=(x*hits[:,7]+z*hits[:,9])/np.maximum(r,.1)
        good=(u>-.115)&(u<.72)&(r>1.17)&(r<1.69)&(hits[:,0]>=240)
        step=(hits[good,0].astype(int)-240)*32+hits[good,1].astype(int)
        alpha=np.arctan2(z[good],x[good])
        ring=np.arange(ANGLES)*2*np.pi/ANGLES
        weight=np.exp((np.cos(alpha[:,None]-ring)-1)*105)
        weight/=weight.sum(axis=1)[:,None]
        j=hits[good,10]*np.exp(-np.maximum(u[good],0)/.312)*np.clip((r[good]-1.17)/.214,0,1)
        for k0,impulse in enumerate((np.maximum(radial[good],0),np.maximum(hits[good,8],0))):
            np.add.at(P[:,i,:,k0],step,weight*(j*impulse)[:,None])
    result=np.zeros((240,count,ANGLES,2),dtype='f')
    u=np.zeros_like(P[0],dtype=np.float64)
    v=u.copy()
    p=u.copy()
    dt=DT*.5
    cfl=dt*((tension*4/DS**2+EI*16/DS**4+k)/mass)**.5
    assert cfl<1.8
    for step in range(90*32):
        v+=P[step]/(DS*mass)
        for sub in range(2):
            # Central difference with periodic boundaries in theta.
            a=(np.roll(u,1,1)+np.roll(u,-1,1)-2*u)/(DS**2)
            b=(np.roll(a,1,1)+np.roll(a,-1,1)-2*a)/(DS**2)
            force=tension*a-EI*b-k*(u-p)
            v=(v+force*(dt/mass))/(1.+drag*dt)
            u+=dt*v
            p+=np.maximum(0.,k*(u-p)-hard*p-yield0)/(k+hard)
        if step%32==31:result[150+step//32]=u
    if not np.isfinite(result).all():
        raise ValueError("Invalid nacelle history")
    return result


def rim_basis(q):
    items=[]
    for i,(X,A,Z) in enumerate(PODS):
        x,y,z=q.T
        dx=x-X
        dz=z-Z
        a=-y-A
        r=np.hypot(dx,dz)
        mask=(r>1.13)&(r<1.66)&(a>=-.051)&(a<1.15)
        if not mask.any():continue
        radial=np.column_stack([dx[mask]/r[mask],np.zeros(mask.sum()),dz[mask]/r[mask]])
        alpha=(np.arctan2(dz[mask],dx[mask])*(ANGLES/(np.pi*2)))%ANGLES
        idx=np.floor(alpha).astype(int)
        frac=(alpha-idx)[:,None]
        scale=np.clip(1.-(a[mask]-.031)/1.119,0.,1.)
        scale=scale*scale*(3-2*scale)
        items.append((mask,i,idx%ANGLES,(idx+1)%ANGLES,frac,scale[:,None],radial))
    return items


def press_rim(pos,basis,history):
    out=pos.copy()
    for mask,i,lo,hi,frac,weight,radial in basis:
        disp=((1.-frac)*history[i,lo]+frac*history[i,hi])*weight
        shift=radial*disp[:,0,None]
        shift[:,1]+=disp[:,1]
        out[mask]-=shift
    return out
