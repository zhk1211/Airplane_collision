"""Quantify overlapping and unsupported pieces in the stationary bed only.
Ablation: same mesh and same incoming quads, approximate layer field vs
explicit packing. Uses no rendering, input is the exported solid geometry.
"""
import argparse,tempfile,ctypes,subprocess as sp
import numpy as np
from pathlib import Path
from kit import sha,load,atomic
from check_solid import fetch,evaluator,VOL
from solid import Solid,DEPTH,BASE
from slab import Packed

def facets(f,i,mesh,packed):
    v,idx,start,m,_=mesh
    ids=np.flatnonzero((f.flag[i]==4)[f.parent])
    start=start[m==6]
    first=start[idx[start+1]==idx[start]+1]
    top=start[idx[start+1]==idx[start]-1]
    if len(ids)!=len(first) or len(ids)!=len(top):
        raise ValueError('Wrong number of resting rings')
    lower=v[idx[first[:,None]+np.arange(4)]].copy()
    upper=v[idx[top[:,None]+np.arange(3,-1,-1)]]
    if (not np.array_equal(lower[:,:,:2],upper[:,:,:2]) or
            abs(upper[:,:,2]-lower[:,:,2]-DEPTH).max(initial=0.)>2.e-6):
        raise ValueError('Nonrigid or inverted resting die')
    if packed:
        xy,level=f.landed(i,ids)
        if len(ids):
            # Independent check of the association between rest faces and
            # the stable material-space id (also catches wrong order).
            k=f.chip[ids]
            expected=(f.flat_u[ids,None,:2]*k[:,:,0,None]+f.flat_v[ids,None,:2]*k[:,:,1,None])+xy[:,None]
            if abs(expected-lower[:,:,:2]).max()>5.e-6:raise ValueError('Wrong rest ID')
    else:level=f.level[i,f.parent[ids]].astype('f')*DEPTH
    diff=lower[:,0,2].astype('d')-BASE-level
    bad=np.flatnonzero(abs(diff)>.000002)
    delta=dict(count=len(bad),peak_m=float(abs(diff).max(initial=0.)),
        affected_m3=float(f.sub[ids[bad]].sum()*DEPTH),
        details=[dict(id=int(ids[j]),xyz_m=lower[j,0].tolist(),dz_m=float(diff[j])) for j in bad])
    return lower,delta

def measure(fn,f,nose,i,packed,integrate):
    f.nose=nose[i]
    old=Solid.mesh(f,i,False)
    original,previous=facets(f,i,old,packed)
    current=f.mesh(i,False)
    corners,now=facets(f,i,current,packed)
    n=len(corners)
    if not n or now['count']:raise ValueError('Layer drift: '+str(now))
    if (not all(np.array_equal(x,y) for x,y in zip(current[1:4],old[1:4]))
        or not np.array_equal(original[:,:,:2],corners[:,:,:2])):
        raise ValueError('Unexpected topology or rest XY change')
    delta=abs(integrate(current)[:,1].sum()-VOL)
    if delta>.000004:raise ValueError('Volume drift')
    del old,current
    result=np.zeros(6,dtype='d')
    step=DEPTH+.000025 if packed else DEPTH
    error=fn(corners.ctypes.data,n,BASE,step,result.ctypes.data)
    if error:raise ValueError('Not a horizontal bed: '+str(error))
    area,levels,pairs,overlap,raised,floating=result
    ref=f.area[f.flag[i]==4].sum()
    if abs(ref-area)>.0003:raise ValueError('Incorrect resting volume')
    return dict(chips=n,resting_m3=area*DEPTH,peak_m=(levels-1)*step+DEPTH,layers=int(levels),
                original_export=previous,corrected_peak_error_m=now['peak_m'],volume_error_m3=delta,
                pair_overlaps=int(pairs),pair_area_m2=overlap,raised=int(raised),
                no_exact_support=int(floating),support_fraction=1.-floating/max(raised,1.))

def check(track):
    src,nose=fetch(track)
    with tempfile.TemporaryDirectory(dir='out') as tmp, evaluator() as integrate:
        obj=Path(tmp).resolve()/'audit.so'
        sp.run(['clang++','-std=c++17','-O3','-Wall','-Wextra','-fPIC','-shared','footprints.cpp','-o',str(obj)],check=True)
        fn=ctypes.CDLL(str(obj)).inspect
        fn.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_double,ctypes.c_double,ctypes.c_void_p]
        fn.restype=ctypes.c_int
        records={}
        for packed in (False,True):
            f=Packed(src,False,dict(volume='split',packing=packed))
            key='packed' if packed else 'field'
            rows={}
            for frame in (160,190,215,242,270,295,312,329):
                data=measure(fn,f,nose,frame-90,packed,integrate)
                if packed and (data['pair_overlaps'] or data['support_fraction']<.98):raise ValueError(data)
                rows[frame]=data
            records[key]=rows
            print(track,key,rows[329],flush=True)
            del f
    atomic('evidence/floor_'+track+'.json',dict(source=sha(src),bed=sha(src.with_suffix('.bed')),
           cpp=sha('footprints.cpp'),geometry=sha('solid.py'),slab=sha('slab.py'),**records))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('track',nargs='?',choices=['precision','hero'],default='precision')
    check(p.parse_args().track)
