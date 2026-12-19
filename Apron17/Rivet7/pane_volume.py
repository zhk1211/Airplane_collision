"""Measure just one original window through fracture, flight and settling.
python3 -B pane_volume.py RA       # 7.6b, full precision clock, no rendering
Writes a UTF-8 data table and metadata in evidence/; projected scatter samples
are transient post-production data retained in out/review/ only.
"""
import argparse,csv,time
from pathlib import Path
import numpy as np
from check_solid import fetch,VOL,DEPTH
from check_rail import SUBJECT
from slab import Packed
from kit import load,sha,atomic
from plan_shots import project

ONE=VOL/40.
STATES=('unbroken','interlocked','free','resting')
ORDER=np.array([0,1,-1,2,3],dtype='i')

def prisms(mesh,prism,counts,states):
    """Independent local check: integrate the triangles of the medial polygon
    against the displacement between end caps. No reference areas are used
    in computing the volume or first moment. Return world centroids.
    """
    v,idx,st,mat,_=mesh
    first=idx[st]
    delta=idx[st+1]-first
    left=np.flatnonzero(delta==1)[prism]
    right=np.flatnonzero(delta==-1)[prism]
    a=first[left]
    b=first[right]+1-counts
    if (not np.array_equal(st[left+1]-st[left],counts)
        or not np.array_equal(st[right+1]-st[right],counts)
        or not np.array_equal(mat[left],2*states)
        or not np.array_equal(mat[right],2*states)):
        raise ValueError('Prism order or phase drift')
    off=counts.cumsum()-counts
    owner=np.repeat(np.arange(len(counts)),counts)
    col=np.arange(len(owner))-off[owner]
    low=v[a[owner]+col].astype('d')
    high=v[b[owner]+col].astype('d')
    axial=high-low
    height=np.add.reduceat(axial,off,axis=0)/counts[:,None]
    if abs(axial-height[owner]).max()>.000006 or abs(np.linalg.norm(height,axis=1)-DEPTH).max()>.000004:
        raise ValueError('Non-parallel caps or wrong thickness')
    mid=(low+high)*.5
    base=mid[off]
    one=mid-base[owner]
    two=np.roll(one,-1,axis=0)
    two[col==counts[owner]-1]=0.
    # Outward orientation of the first cap opposes the axial displacement.
    w=-.5*(np.cross(one,two)*height[owner]).sum(1)
    vol=np.add.reduceat(w,off)
    if not (vol>0).all():raise ValueError('Collapsed prism')
    point=base+np.add.reduceat((one+two)*w[:,None],off,axis=0)/(3.*vol[:,None])
    return point,vol,mid if len(vol)==1 else None

def observe(f,i,panel):
    now=f.clock[i]
    mask=f.panel==panel
    state=f.flag[i]
    mesh=f.mesh(i,False)
    intact=np.flatnonzero(f.birth>now)
    if f.birth[panel]>now:
        group=np.flatnonzero(intact==panel)
        sizes=np.array([4]); expected=np.array([ONE]); phase=np.array([0])
    else:
        split=((state>=3)&(f.breaks<=now))|(state==4)
        parent=np.flatnonzero((state>0)&~split)
        pieces=np.flatnonzero(split[f.parent])
        a=np.flatnonzero(mask[parent])
        b=np.flatnonzero(mask[f.parent[pieces]])
        group=np.r_[a,b+len(parent)]+len(intact)
        whole=parent[a]; child=pieces[b]
        phase=ORDER[state[np.r_[whole,f.parent[child]]]]
        sizes=np.r_[f.num[whole],np.full(len(child),4,dtype='i')]
        expected=np.r_[f.area[whole],f.sub[child]]*DEPTH
        if len(whole)+len(np.unique(f.parent[child]))!=f.per:
            raise ValueError('Incomplete lineage')
    point,vol,outline=prisms(mesh,group,sizes,phase)
    gross=abs(vol-expected).sum()
    if gross>.000025 or abs(vol.sum()-ONE)>.000001:
        raise ValueError(('Incorrect window reconstruction',i,vol.sum(),gross))
    return point,vol,phase,outline,gross

def trace(cam):
    t0=time.monotonic()
    panel=SUBJECT[cam][0]
    src,y=fetch('precision')
    audit=load('evidence/slab_precision.json')
    if (audit['cache']!=sha(src) or audit['bed_sha']!=sha(src.with_suffix('.bed'))
        or any(sha(p)!=h for p,h in audit['sources'].items())
        or load('evidence/rails.json')['angles']!=sha('angles.py')):
        raise ValueError('Changed glass, camera or bed')
    f=Packed(src,False,dict(volume='split',packing=True))
    rows=[];all_data=[];offsets=[0];outlines=np.zeros((240,4,3),'f')
    for i,t in enumerate(f.clock):
        f.nose=y[i]
        p,vol,phase,outline,gross=observe(f,i,panel)
        uv=project(cam,p,i+90,y[i])
        onscreen=((uv[:,2]>.10)&(uv[:,0]>0)&(uv[:,0]<1)&(uv[:,1]>0)&(uv[:,1]<1))
        count=np.bincount(phase,minlength=4)
        values=np.bincount(phase,weights=vol,minlength=4)
        if outline is not None:outlines[i]=project(cam,outline,i+90,y[i])
        samples=np.column_stack([uv[onscreen,:2],phase[onscreen],vol[onscreen],p[onscreen,2]]).astype('f')
        all_data.append(samples);offsets.append(offsets[-1]+len(samples))
        rec=dict(frame=i+90,tick=int(t),time_s=round(float(t)/300.,8),prisms=len(vol),
                 total_l=float(vol.sum()*1000),**{s+'_l':float(v*1000) for s,v in zip(STATES,values)},
                 **{s+'_count':int(v) for s,v in zip(STATES,count)},centroid_z_m=float(np.average(p[:,2],weights=vol)),
                 center_in_frame_l=float(vol[onscreen].sum()*1000),sum_abs_errors_l=float(gross*1000))
        rows.append(rec)
        if i%45==0 or i==239:
            print(i+90,rec['prisms'],round(rec['total_l'],5),round(rec['resting_l'],3),round(time.monotonic()-t0,1),flush=True)
    path=Path('out/review/trace_'+cam+'.npz')
    path.parent.mkdir(parents=True,exist_ok=True)
    np.savez_compressed(path,samples=np.vstack(all_data),offsets=np.asarray(offsets),outlines=outlines)
    root=Path('evidence/trace_'+cam)
    with root.with_suffix('.csv').open('w') as fp:
        w=csv.DictWriter(fp,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    first=lambda test:next((r['frame'] for r in rows if test(r)),None)
    report=dict(camera=cam,panel=panel,nominal_l=ONE*1000,frames=len(rows),
        glass=sha(src),bed=sha(src.with_suffix('.bed')),geometry=sha('evidence/slab_precision.json'),
        sources={k:sha(k) for k in ('angles.py','check_rail.py','plan_shots.py','pane_volume.py','slab.py')},
        samples_sha=sha(path),measurements_sha=sha(root.with_suffix('.csv')),
        first_crack=first(lambda r:not r['unbroken_count']),first_free=first(lambda r:r['free_count']),
        half_released=first(lambda r:r['free_l']+r['resting_l']>=ONE*500),
        all_free=first(lambda r:r['free_count'] and not r['interlocked_count']),
        first_rest=first(lambda r:r['resting_count']),half_rest=first(lambda r:r['resting_l']>=ONE*500),
        peak_abs_error_l=max(abs(r['total_l']-ONE*1000) for r in rows),
        max_prisms=max(r['prisms'] for r in rows),last=rows[-1])
    atomic(root.with_suffix('.json'),report)
    print(report,flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('camera',choices=sorted(SUBJECT))
    trace(p.parse_args().camera)
