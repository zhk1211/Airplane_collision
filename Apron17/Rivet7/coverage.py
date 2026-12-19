"""One-pane geometric coverage, not pixel colour, transmittance or rendering.
python3 -B coverage.py    # offline, both representations on the same RA camera
Outputs evidence/coverage.{csv,json,grid}; no lights, image renderer or Blender.
The zlib grid of area fractions is ordered as [exposure,old/new,y,x] uint8.
"""
import numpy as np
from pathlib import Path
import tempfile,ctypes,subprocess as sp,time,csv,zlib
from check_solid import fetch
from crystal import Granules
from slab import Packed
from plan_shots import project
from kit import sha,load,atomic
WIDTH,HEIGHT=384,216

def gather(f,i,mode):
    mesh=f.mesh(i,False)
    v,idx,st,mat,_=mesh
    p=26
    state=f.flag[i]
    intact=np.flatnonzero(f.birth>f.clock[i])
    if f.birth[p]>f.clock[i]:
        all_ids=np.flatnonzero(intact==p)
    elif mode=='prior':
        panels=f.panel[np.r_[np.flatnonzero(state==1),np.flatnonzero(state>=3)]]
        all_ids=len(intact)+np.flatnonzero(panels==p)
    else:
        split=((state>=3)&(f.breaks<=f.clock[i]))|(state==4)
        kept=np.flatnonzero((state>0)&~split)
        panels=f.panel[np.r_[kept,f.parent[split[f.parent]]]]
        all_ids=len(intact)+np.flatnonzero(panels==p)
    start=idx[st]
    d=idx[st+1]-start
    lo=np.flatnonzero(d==1)[all_ids]
    hi=np.flatnonzero(d==-1)[all_ids]
    n=st[lo+1]-st[lo]
    if not np.array_equal(n,st[hi+1]-st[hi]):raise ValueError('Unpaired projected caps')
    owner=np.repeat(np.arange(len(n)),n*2)
    sub=np.arange(len(owner))-((2*n).cumsum()-2*n)[owner]
    which=np.where(sub<n[owner],start[lo][owner]+sub,start[hi][owner]+1-2*n[owner]+sub)
    xyz=np.ascontiguousarray(v[which],'d')
    q=project('RA',xyz,i+90,f.nose)
    q[:,:2]*=q[:,2,None]
    return np.ascontiguousarray(q,'d'),np.ascontiguousarray(n,'i'),xyz

def test(fn):
    A=np.array([[.1,.1],[.3,.1],[.3,.6],[.1,.6]],'d')
    B=A+[.1,0.]
    def prism(rect,z,w):
        return np.vstack([np.column_stack([rect*t,np.full(4,t)]) for t in (z,w)])
    n=np.asarray([4,4],'i')
    for u,v,offset,visible,total in [(1.,2.,0.,.15,.2),(-2.,-1.,0.,0.,0.),
                          (.04,.2,0.,.15,.2),(1.,2.,-.3,.05,.05),(1.,2.,1.,0.,0.)]:
        q=np.vstack((prism(A+[offset,0],u,v),prism(B+[offset,0],u,v)))
        area,bins=fn(q,n,1080,True)
        if not np.allclose(area,[visible,total],atol=1.e-9,rtol=0.):
            raise ValueError('Incorrect silhouette integration')
        if max(u,v)>.1 and offset==0. and (bins[75,100]<.99999 or bins[75,180]>0 or bins[5,90]>0):
            raise ValueError('Misregistered bin grid')


def audit():
    src,y=fetch('precision')
    record=load('evidence/trace_RA.json')
    if (record['glass']!=sha(src) or record['geometry']!=sha('evidence/slab_precision.json')
        or record['measurements_sha']!=sha('evidence/trace_RA.csv')
        or any(sha(k)!=v for k,v in record['sources'].items())):raise ValueError('Stale aperture')
    with open('evidence/trace_RA.csv') as t:trace=list(csv.DictReader(t))
    prev=Granules(src)
    curr=Packed(src,False,dict(volume='split',packing=True))
    t0=time.monotonic()
    with tempfile.TemporaryDirectory(dir='out') as d:
        path=Path(d).resolve()/'union.so'
        sp.run(['clang++','-std=c++17','-Wall','-Wextra','-O3','-shared','-fPIC','union.cpp','-o',path],check=True)
        lib=ctypes.CDLL(str(path))
        fn=lib.projected
        P,I=ctypes.c_void_p,ctypes.c_int
        fn.argtypes=[P,P,I,I,I,P,I,I,P]
        fn.restype=ctypes.c_int
        lib.litres.argtypes=[P,P,I,I]
        lib.litres.restype=ctypes.c_double
        def call(q,n,m,grid=False):
            area=np.zeros(2,dtype='d')
            bins=np.zeros((HEIGHT,WIDTH) if grid else (1,1),dtype='d')
            err=fn(q.ctypes.data,n.ctypes.data,len(n),len(q),m,area.ctypes.data,
                    bins.shape[1],bins.shape[0],bins.ctypes.data)
            if err or not 0<=area[0]<=1.000001 or area[0]>area[1]+1.e-6:raise ValueError((err,area))
            if (not np.isfinite(bins).all() or bins.min()<-1e-8 or bins.max()>1.+1e-8 or
                abs(bins.mean()-area[0])>1.e-9):raise ValueError('Bins do not integrate to the union')
            return area,bins
        test(call)
        rows=[]
        grid=np.empty((240,2,HEIGHT,WIDTH),'u1')
        delta=0.
        for i in range(240):
            row=dict(frame=i+90)
            for col,(name,f) in enumerate([('prior',prev),('packed',curr)]):
                f.nose=y[i];q,n,xyz=gather(f,i,name)
                if name=='packed' and len(n)!=int(trace[i]['prisms']):raise ValueError('Wrong number of facets')
                litres=lib.litres(xyz.ctypes.data,n.ctypes.data,len(n),len(xyz))
                if (not 0.<litres<84. or ((name=='packed' or i<23) and
                   abs(litres-float(trace[i]['total_l']))>.001)):raise ValueError(('Invalid geometric volume',i,litres))
                coarse=call(q,n,2160)[0][0]
                (fine,all_area),bins=call(q,n,4320,True)
                grid[i,col]=np.rint(bins*255.).astype('u1')
                delta=max(delta,abs(fine-grid[i,col].mean()/255.))
                row.update({name+'_fraction':fine,name+'_summed':all_area,
                            name+'_n':len(n),name+'_step_delta':abs(fine-coarse),name+'_l':litres})
            if i<23 and abs(row['prior_fraction']-row['packed_fraction'])>1e-6:raise ValueError('Unmatched initial pose')
            rows.append(row)
            if i%50==0 or i==239:print(i+90,row,round(time.monotonic()-t0,1),flush=True)
    peak=max(max(r['prior_step_delta'],r['packed_step_delta']) for r in rows)
    if peak>.001 or delta>.00025:raise ValueError('Refine cross-section spacing')
    file=Path('evidence/coverage.csv')
    if file.exists():
        with file.open() as fp:prior=list(csv.DictReader(fp))
        if len(prior)!=len(rows) or any(abs(row[k]-float(x))>1.e-8
             for a,row in zip(prior,rows) for k,x in a.items()):
            raise ValueError('Inconsistent with archived union measure')
    tmp=file.with_suffix('.partial')
    with tmp.open('w') as fp:
        w=csv.DictWriter(fp,fieldnames=list(rows[0]))
        w.writeheader();w.writerows(rows)
    tmp.replace(file)
    out=file.with_suffix('.grid')
    tmp.write_bytes(zlib.compress(grid.tobytes(),6))
    tmp.replace(out)
    report=dict(panel=26,view='RA',frames=len(rows),geometry_only=True,vertical_intervals=4320,
                grid_shape=list(grid.shape),grid_sha=sha(out),max_bin_rounding_delta=delta,
                max_gate_fraction_change_on_refinement=peak,commands='python3 -B coverage.py',
                trace=sha('evidence/trace_RA.json'),sources={k:sha(k) for k in
                ('coverage.py','union.cpp','slab.py','solid.py','crystal.py','angles.py','plan_shots.py')},
                measurements_sha=sha(file))
    atomic('evidence/coverage.json',report)
    print(report)
if __name__=='__main__':audit()
