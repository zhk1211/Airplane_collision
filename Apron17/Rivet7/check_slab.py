"""Validate 7.6b on the full 240-frame precision trajectory. No rendering.
For every frame integrate the actual 3D mesh and audit its paired resting
rings. Independently clip every candidate pair of resting footprints. Write
evidence/slab_precision.{csv,json} only after all frames have passed.
"""
import csv,ctypes,subprocess as sp,tempfile,time
from pathlib import Path
import numpy as np
from check_solid import evaluator,fetch,skin_contacts,NAMES,VOL,BASE,DEPTH
from check_floor import facets
from slab import Packed
from kit import sha,atomic,load

def run():
    start=time.monotonic()
    src,y=fetch('precision')
    doc=load('evidence/solid_precision.json')
    if sha(src.with_suffix('.bed'))!=doc['bed_sha']:raise ValueError('Changed bed')
    f=Packed(src,False,dict(volume='split',packing=True))
    rows=[]
    with tempfile.TemporaryDirectory(dir='out') as tmp, evaluator() as integrate:
        obj=Path(tmp).resolve()/'audit.so'
        sp.run(['clang++','-std=c++17','-O3','-Wall','-Wextra','-fPIC','-shared','footprints.cpp','-o',str(obj)],check=True)
        fn=ctypes.CDLL(str(obj)).inspect
        fn.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_double,ctypes.c_double,ctypes.c_void_p]
        fn.restype=ctypes.c_int
        for i,t in enumerate(f.clock):
            f.nose=y[i]
            mesh=f.mesh(i)
            v=mesh[0]
            table=integrate(mesh)
            amount=table[:,1]
            target=np.bincount(f.flag[i],weights=f.area*DEPTH,minlength=5)[[0,1,3,4]]
            inc,_,_=skin_contacts(v,y[i])
            vol=amount.sum()
            if (abs(vol-VOL)>.000004 or max(abs(amount-target))>.000004 or
               v[:,2].min()<BASE-.000005 or len(inc)):raise ValueError((i,amount,target,len(inc)))
            corners,stats=facets(f,i,mesh,True)
            n=len(corners)
            if stats['count']:raise ValueError('Bed placement error: '+str(stats))
            buf=np.zeros(6,'d')
            err=fn(corners.ctypes.data,n,BASE,DEPTH+.000025,buf.ctypes.data)
            area,layers,pairs,overlap,raised,floating=buf
            if err or pairs or overlap or abs(area*DEPTH-amount[3])>.000003:
                raise ValueError(('Footprint error',i,err,buf))
            row=dict(frame=i+90,tick=int(t),prisms=int(table[:,0].sum()),vertices=len(v),total_m3=vol,
               **dict(zip((name+'_m3' for name in NAMES),amount)),resting_chips=n,raised=int(raised),
               no_exact_support=int(floating),pair_overlaps=int(pairs),peak_rest_error_m=stats['peak_m'],
               peak_layers=int(layers),loft_incursions=len(inc),lowest_m=float(v[:,2].min()))
            rows.append(row)
            del mesh,v,corners
            if not i%40 or i==239:print(row['frame'],n,vol,round(time.monotonic()-start,2),flush=True)
    root=Path('evidence/slab_precision')
    path=root.with_suffix('.csv')
    with path.open('w') as fp:
        w=csv.DictWriter(fp,fieldnames=list(rows[0]))
        w.writeheader();w.writerows(rows)
    report=dict(frames=len(rows),reference_m3=VOL,cache=sha(src),bed_sha=doc['bed_sha'],
        sources={k:sha(k) for k in ('slab.py','solid.py','footprints.cpp','prisms.cpp','check_slab.py',
            'check_solid.py','check_floor.py','crystal.py','fallout.py')},measurements_sha=sha(path),
        vertices=sum(r['vertices'] for r in rows),peak_abs_delta_m3=max(abs(r['total_m3']-VOL) for r in rows),
        peak_rest_error_m=max(r['peak_rest_error_m'] for r in rows),
        pair_overlaps=sum(r['pair_overlaps'] for r in rows),
        loft_incursions=sum(r['loft_incursions'] for r in rows),last=rows[-1])
    for key in ('raised','resting_chips','no_exact_support'):
        report['observations_'+key]=sum(r[key] for r in rows)
    report['support_fraction']=1-report['observations_no_exact_support']/report['observations_raised']
    if report['support_fraction']<.99:raise ValueError('Unexpected loss of vertical support')
    atomic(root.with_suffix('.json'),report)
    print(report,flush=True)

if __name__=='__main__':run()
