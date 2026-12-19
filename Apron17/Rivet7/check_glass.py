"""Audit the fixed glazing caches, decoded meshes and high-speed time alignment.
Only reads accepted caches. Writes evidence/glazing_*.{json,csv}, not the clocks.
"""
from pathlib import Path
import numpy as np
import csv,os
from kit import load,atomic,sha
from facade import Facade
from glazing import TICKS,C_TICKS,W,H,signature
from inspect_track import read
from measure import loft
from evidence import savecsv

os.chdir(Path(__file__).resolve().parent)
MASS=22.5


def open_track(k):
    parent='hero' if k=='c05' else k
    tag='glass_'+parent
    source=Path('out/glazing',tag,k+'.glass')
    record=load('evidence/'+tag+'.json')
    assert record['inputs']==signature(parent)
    assert record['files'][k]['sha']==sha(source)
    for name,val in record['logs'].items():assert sha(Path('evidence',name))==val
    return Facade(source,k=='c05'),record


def winding(loops,starts):
    ends=np.roll(starts,-1)-1
    v=loops.astype('i8')
    other=np.roll(v,-1)
    other[ends]=v[starts]
    mul=int(v.max())+1
    direct=np.sort(v*mul+other)
    reverse=np.sort(other*mul+v)
    if not(np.array_equal(direct,reverse) and np.min(np.diff(direct))>0):
        raise ValueError('Open or double-sided edge')


def inspect(k,f,doc,stem="glazing_"):
    raw,_=read('out/trials/'+k)
    info=f.info
    ids=info[:,0].astype(int)
    generation=info[:,1].astype(int)
    parents=info[:,2].astype(int)
    children=parents!=-1
    assert (generation[children]==1).all()
    assert (generation[parents[children]]==0).all()
    assert np.array_equal(ids[children],ids[parents[children]])
    family=np.bincount(parents[children],info[children,4],minlength=len(ids))
    family_err=np.max(abs(family[family>0]-info[family>0,4]))
    assert family_err<2.e-7
    base=f.base
    nxt=np.arange(len(f.rim))+1
    nxt[base+f.num-1]=base
    xy=f.rim.astype(float)
    term=xy[:,0]*xy[nxt,1]-xy[:,1]*xy[nxt,0]
    areas=np.add.reduceat(term,base)/2
    assert min(areas)>0 and max(abs(areas-info[:,4]))<1.e-6
    assert np.max(abs(np.bincount(ids[generation==0],areas[generation==0])-4*W*H))<1.e-6
    deactivated=np.zeros(len(ids),bool)
    history=np.zeros(len(ids),bool)
    max_err=0.;peak_ref=0.;floor=100.;checked=0;worst=0.;tested=0
    data=[]
    for j in range(240):
        ix,state,p,u,v,n=f.data(j)
        if len(np.unique(ix))!=len(ix) or np.any(deactivated[ix]):raise ValueError('Stale or repeated glass IDs')
        if np.any(np.isin(parents[ix][parents[ix]>=0],ix)):
            raise ValueError('Overlapping parent and child')
        seen=np.zeros(len(ids),bool);seen[ix]=True
        deactivated|=history&~seen
        history|=seen
        error=float(abs(np.bincount(ids[ix],areas[ix],minlength=40)-4*W*H).max())
        max_err=max(max_err,error)
        A=np.stack([u,n,v],axis=1)
        peak_ref=max(peak_ref,float(np.max(abs(A@A.transpose(0,2,1)-np.eye(3)))))
        verts,loops,starts,m,speed=f.mesh(j)
        if j in (0,10,20,43,123,158,213,239):winding(loops,starts)
        assert np.isfinite(verts).all() and np.isfinite(speed).all()
        floor=min(floor,float(verts[:,2].min()))
        r=verts[(np.abs(verts[:,0]-.44)<3.27)&(verts[:,1]<=raw['y'][j]+.04)&(verts[:,2]>2.7)&(verts[:,2]<10.4)]
        check=loft(r,raw['y'][j],.44)
        if len(check):worst=max(worst,float(check.max()))
        checked+=int(np.sum(check>0))
        tested+=len(verts)
        def select(mask):return float(areas[ix[mask]].sum())
        data.append(dict(frame=90+j,physical_s=round((C_TICKS if k=='c05' else TICKS)[j]/300.,7),
            intact=int((ix<40).sum()),flying=int((state==3).sum()),bonded=int((state==1).sum()),
            sleeping=int((state==4).sum()),active=len(ix),released_m2=round(select(state>=3),6),
            lying_m2=round(select(state==4),6),secondary_m2=round(select(generation[ix]==1),6),
            intact_m2=round(select(ix<40),6),above_2m=int(((p[:,2]>2)&(state==3)).sum())))
    # Primary pieces may be born AND broken within one 75 Hz interval.
    # Require every missing ID to have an observed set of area-matched
    # children. A truncated time interval cannot make the end-state claim.
    if k!='c05':
        assert np.all(generation[~history]==0)
        assert np.isin(np.flatnonzero(~history),parents[history]).all()
        assert history[children].all()
    assert max_err<2.e-6 and peak_ref<2.e-6 and floor>0
    def describe(g):
        q=np.sqrt(areas[generation==g])*1000
        return dict(n=len(q),length_mm_quantile_05_50_95=np.percentile(q,[5,50,95]).round(3).tolist(),
                    sub_30mm=int((q<30).sum()))
    result=dict(source=doc['files'][k]['sha'],samples=240,primary=describe(0),children=describe(1),
                mass_kg=MASS*4*W*H*40,max_pane_area_error_m2=max_err,
                max_family_error_m2=float(family_err),max_basis_error=peak_ref,
                min_ground_m=floor,exposure_vertices=tested,loft_inside=checked,
                peak_loft_inside_m=worst,peak_active=max(q['active'] for q in data),
                outside_published_ticks=int(np.sum(~history)),last=data[-1])
    print(k,result,flush=True)
    savecsv('evidence/'+stem+k+'.csv',data)
    atomic('evidence/'+stem+k+'.json',result)
    return result


def check_overlap(a,b):
    # The insert is the very same shot sampled in 1/300 s increments, not
    # another realization with the same seed. Compare integer poses directly.
    common,li,ri=np.intersect1d(TICKS,C_TICKS,return_indices=True)
    assert len(common)==57
    tested=0
    for i,j in zip(li,ri):
        sa,sb=a.rows(i),b.rows(j)
        for key in ('ids','state','pos','rot'):
            assert np.array_equal(getattr(a,key)[sa],getattr(b,key)[sb])
        tested+=len(a.ids[sa])
    assert np.array_equal(a.rim,b.rim) and np.array_equal(a.info,b.info)
    result=dict(common=len(common),matched_plate_instances=tested,
                times_s=(common/300).round(7).tolist(),equal_quantized_geometry=True)
    print('matched',len(common),tested)
    atomic('evidence/glazing_common.json',result)


if __name__=='__main__':
    f,doc=open_track('precision')
    inspect('precision',f,doc)
    del f
    a,ha=open_track('hero')
    b,hb=open_track('c05')
    check_overlap(a,b)
    inspect('hero',a,ha)
    inspect('c05',b,hb)
