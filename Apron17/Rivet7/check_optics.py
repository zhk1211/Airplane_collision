"""Check that enabling optical subfacets changes no physical mesh or velocity.
python3 -B check_optics.py [--full]  # CPU array checks only, no Cycles
"""
from pathlib import Path
import argparse,time
import numpy as np
from check_solid import fetch
from slab import Packed
from grainlight import Faceted
from kit import load,atomic,sha

def audit(full):
    src,y=fetch('precision')
    link=Path('evidence/slab_precision.json')
    base=load(link)
    if (base['cache']!=sha(src) or base['bed_sha']!=sha(src.with_suffix('.bed'))
        or any(sha(k)!=h for k,h in base['sources'].items())):raise ValueError('Changed volume audit')
    f=Faceted(src,False,dict(volume='split',packing=True))
    geo=Packed(src,False,dict(volume='split',packing=True))
    tic=time.monotonic()
    peak=0.;nv=0;nc=0
    indices=list(range(240)) if full else [0,8,17,35,61,103,124,157,198,239]
    for i in indices:
        f.nose=y[i]
        geo.nose=y[i]
        a=geo.mesh(i)
        b=f.mesh(i)
        if not all(np.array_equal(x,z) for x,z in zip(a,b)):raise ValueError('Changed motion at F'+str(90+i))
        err=float(abs(np.sum(f.director*f.director,axis=-1)-1.).max())
        peak=max(err,peak)
        if err>1.e-5 or not np.isfinite(f.uv).all():raise ValueError('Optical coordinate drift')
        # First corners and paired caps. Cell membership is stable even
        # as batches change and child indices become noncontiguous.
        v,idx,st,material,_=b
        first=idx[st]
        delta=idx[st+1]-first
        left=np.flatnonzero(delta==1)
        right=np.flatnonzero(delta==-1)
        n=st[left+1]-st[left]
        if (not np.array_equal(f.uv[first[left]],f.uv[first[right]+1-n]) or
            not np.array_equal(f.director[first[left]],f.director[first[right]+1-n])):
            raise ValueError('Opposite faces have different light maps')
        if len(f.active):
            lead=first[left[-len(f.active):]]
            reference=f.film[f.parent[f.active]]+f.centre[f.active]+f.chip[f.active,0]
            if not np.array_equal(f.uv[lead,:2],reference):raise ValueError('Wrong facet lineage')
        if not np.array_equal(f.uv[first[left[material[left]==2]]],geo.uv[first[left[material[left]==2]]]):
            raise ValueError('Attached crack mask changed')
        nv+=len(v);nc+=len(f.active)
        del a,b,v,idx,st,material
        if not i%40 or i==239:print(i+90,round(time.monotonic()-tic,1),flush=True)
    report=dict(frames=len(indices),geometry_sha=sha(link),glass=sha(src),bed=sha(src.with_suffix('.bed')),
             sources={k:sha(k) for k in ('slab.py','grainlight.py','solid.py','check_optics.py')},
             matched_vertices=nv,checked_children=nc,identical_mesh_and_velocity=True,
             max_axis_norm_squared_error=peak)
    if full:
        if nv!=base['vertices']:raise ValueError('Wrong full take count')
        atomic('evidence/subfacet.json',report)
    print(report)
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--full',action='store_true')
    audit(parser.parse_args().full)
