import hashlib, json, sys, math, time, argparse
from pathlib import Path
import numpy as np
def digest(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1<<20),b''): h.update(b)
    return h.hexdigest()
def need(c,why):
    if not c:raise ValueError(why)
def q(x):
    return round(float(x),5)
def summarize(raw,shape,dx,offset,site):
    """Luminance-weighted 5--95 span and height in wing-relative coordinates.
    Width, height and lift refer to the 3D field, not silhouettes in screen space.
    A fixed world plane is only a proxy for source membership after mixing.
    """
    nx,ny,nz=shape
    j=raw[:,0].astype('i')
    cell=dx**3
    need(j.min()>=0 and j.max()<nx*ny*nz,'bad indices')
    i=j%nx
    pos=i*dx+offset[0]
    mask=pos>-9.3
    # Compare this with the three radiance sums recorded at VDB conversion.
    b=raw[:,1]
    w=2.*np.square(((b>>11)&2047).astype('d')/2047.)
    lower=(j//(nx*ny))*dx+offset[2]<5.02
    total=[q(w[(~mask)&~lower].sum()*cell),q(w[(~mask)&lower].sum()*cell),q(w[mask].sum()*cell)]
    result={'light':total,'active':int(len(j))}
    j=j[mask];b=b[mask];w=w[mask]
    if len(j)<4 or w.sum()*cell<.000005:return result
    i=i[mask];l=j//nx%ny;k=j//(nx*ny)
    so=4.*np.square((b&2047).astype('d')/2047.)
    X=i*dx+offset[0]-site[0];Y=l*dx+offset[1]-site[1];Z=k*dx+offset[2]-site[2]
    # Narrow moving-band measurement independent of the fixed sector.
    near=(Z>=-.12)&(Z<.72)&(abs(X)<2.25)&(abs(Y)<2.25)
    wet=(w>.035)&(so>.012)
    def profile(n,it,m):
        p=np.bincount(it,weights=m,minlength=n)
        c=np.cumsum(p)
        left,right=np.searchsorted(c,[.05*c[-1],.95*c[-1]])
        return p,int(left),int(right)
    px,xl,xh=profile(nx,i,w)
    pz,zl,zh=profile(nz,k,w)
    width=(xh-xl+1)*dx
    height=(zh-zl+1)*dx
    h=np.arange(nz)*dx+offset[2]-site[2]
    # 15 cm low-pass. Dark neck = little light, not proof of geometric separation.
    neck=np.convolve(pz,np.array([.25,.5,.25]),'same')
    cap=(h>.75)&(h<8.)
    idx=np.argmax(neck*cap)
    above=neck[idx]
    bridge=neck[(h>=.22)&(h<=h[idx])]
    gap=(bridge<.03*above) if len(bridge) else np.array([])
    spans=np.flatnonzero(np.diff(np.r_[False,gap,False]))
    gap_m=0 if not len(spans) else np.diff(spans)[::2].max()*dx
    extent=so.sum()
    nearE=cell*w[near].sum()
    qf=lambda v:q((v*w).sum()/w.sum())
    # First moments of the top and bottom quartiles. Split weights at
    # the boundary voxel plane, so net tilt is not a staircase artefact.
    # Independent from rendering, exposure or camera. No contour threshold.
    xx=np.bincount(k,weights=X*w,minlength=nz)
    yy=np.bincount(k,weights=Y*w,minlength=nz)
    def band(top):
        order=slice(None,None,-1 if top else 1)
        p=pz[order];total=.25*p.sum()
        frac=np.clip((total-(np.cumsum(p)-p))/np.maximum(p,1.e-13),0.,1.)
        return [float((t[order]*frac).sum()/total) for t in (xx,yy,pz*h)]
    lo3,hi3=band(False),band(True)
    offset=np.subtract(hi3,lo3)
    result.update(quartile_dx=q(offset[0]),quartile_dy=q(offset[1]),quartile_dz=q(offset[2]),
        tilt_deg=q(math.degrees(math.atan2(offset[0],offset[2]))),
        xbar=qf(X),ybar=qf(Y),lift=qf(Z),top95=q(h[zh]),bottom05=q(h[zl]),
        width90=q(width),height90=q(height),aspect=q(width/height),base_light=q(nearE),
        base_light_pct=q(100.*w[near].sum()/w.sum()),base_density=q(cell*so[near].sum()),
        density=q(extent*cell),dark_density_pct=q(100.*so[w<.016].sum()/max(1.e-8,extent)),
        gap_m=q(gap_m),cap_z=q(h[idx]),has_cap=bool(above*cell>.001),
        hot_m3=q(wet.sum()*cell),high_y_border_pct=q(100.*so[l>=(ny-3)].sum()/max(extent,1.e-8)))
    return result
