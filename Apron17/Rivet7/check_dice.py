"""Independent decoded-packet audit: front chronology, area/ID, camera clocks,
moving mesh, local airframe loft and thickness. No network, no Cycles.
"""
from pathlib import Path
import argparse,csv,time
from kit import sha,load,atomic
from crystal import Granules
from dice import ledger
from glazing import TICKS,C_TICKS,W,H
from check_glass import winding
from inspect_track import read
from aft import shape
import numpy as np


def cache(track):
    k='hero' if track=='c05' else track
    version='dice_'+k
    doc=load('evidence/'+version+'.json')
    rows,source=ledger(k)
    path=Path('out/glazing',version,track+'.glass')
    if source!=doc['inputs'] or sha(path)!=doc['files'][track]['sha']:raise ValueError('Not the published sampling')
    for name,val in doc['logs'].items():
        if sha(Path('evidence',name))!=val:raise ValueError('Wrong event ledger')
    f=Granules(path,track=='c05')
    for row in rows:assert int(row['tick'])==f.birth[int(row['pane'])]
    assert np.all(f.release>=f.birth[f.panel])
    return f,doc['files'][track]['sha']


def inspect(track,mesh):
    f,sig=cache(track)
    n=len(f.info)
    areas=f.info[:,2].astype(float)
    parent=np.bincount(f.panel,areas)
    err=abs(parent-4*H*W).max()
    assert err<2.e-6 and np.all(f.info[:,3]>0)
    assert np.max(abs((f.info[:,3]*.83)**2*f.info[:,4]-areas))<1.e-7
    raw,_=read('out/trials/'+track)
    table=shape()
    counts=[];inside=0;peak=0;nt=0;floor=10
    ngrid=[];maxspeed=0.
    for j,t in enumerate(f.clock):
        states=f.flag[j]
        if not(np.array_equal(states>0,t>=f.birth[f.panel]) and
               np.array_equal(states>=3,t>=f.release) and np.isin(states,[0,1,3,4]).all()):
            raise ValueError('Missing packets')
        area=np.bincount(states,areas,minlength=5)
        totals=np.bincount(states,minlength=5)
        if totals[0]%f.per or sum(totals)!=n or abs(sum(area)-40*4*H*W)>1.e-4:raise ValueError('Bad count')
        counts.append(dict(frame=j+90,time_s=round(t/300,7),intact=totals[0]//f.per,
             interlocked=totals[1],flying=totals[3],sleeping=totals[4],
             released_m2=round(area[3]+area[4],5),sleeping_m2=round(area[4],5)))
        if not mesh and j not in [0,8,12,28,39,55,111,153,177,208,239]:continue
        verts,loops,starts,styles,velocity=f.mesh(j)
        assert len(velocity)==len(verts) and len(f.uv)==len(verts)
        assert len(styles)==len(starts) and loops.max()<len(verts)
        if j in (0,8,12,28):winding(loops,starts)
        maxspeed=max(maxspeed,float(np.linalg.norm(velocity,axis=1).max(initial=0.)))
        floor=min(floor,float(verts[:,2].min()))
        nt+=len(verts)
        mask=(abs(verts[:,0]-.44)<3.26)&(verts[:,2]>2.7)&(verts[:,2]<10.4)
        p=verts[mask].astype('d')
        a=raw['y'][j]-p[:,1]
        if len(a) and max(a)>52.:raise ValueError('Beyond loft domain')
        w,b,u,c=[np.interp(a,table[:,0],q) for q in table.T[1:]]
        h=np.where(p[:,2]>c,u-c,c-b)
        depth=np.minimum(a,(1.-np.hypot((p[:,0]-.44)/w,(p[:,2]-c)/h))*np.minimum(h,w))
        inside+=int((depth>0.).sum())
        peak=max(peak,float(np.max(depth,initial=0)))
        if np.any(depth>0.):ngrid.append([j+90,int((depth>0.).sum()),round(float(np.max(depth)),6)])
    report=dict(sha=sig,mesh_sha=sha('crystal.py'),full=mesh,n=n,clocks=len(counts),
        max_pane_area_error_m2=float(err),total_area=float(areas.sum()),mass_kg=float(areas.sum()*22.5),
        vertices=nt,loft_hits=inside,loft_depth_m=peak,frames=ngrid,min_z_m=floor,max_shutter_velocity=maxspeed,
        peak_airborne=int(max(c['flying'] for c in counts)),peak_seated=int(max(c['interlocked'] for c in counts)))
    base='evidence/grain_' if mesh else 'out/dicing/spot_'
    with open(base+track+'.csv','w') as h:
        dst=csv.DictWriter(h,fieldnames=counts[0].keys());dst.writeheader();dst.writerows(counts)
    atomic(base+track+'.json',report)
    print(track,{k:v for k,v in report.items() if k!='frames'},flush=True)
    if floor<-.002 or peak>.02:raise ValueError('Guard failed')


def overlap():
    f,hero=cache('hero');g,c05=cache('c05')
    common,li,ri=np.intersect1d(f.clock,g.clock,return_indices=True)
    assert len(common)==57
    for field in ['info','rim','birth','release']:assert np.array_equal(getattr(f,field),getattr(g,field))
    for k in ['positions','spin','flag','panes']:
        for a,b in zip(li,ri):
            if not np.array_equal(getattr(f,k)[a],getattr(g,k)[b]):raise ValueError('Mismatched packet '+k)
    result=dict(common=57,hero=hero,c05=c05,matched_instances=int((g.flag[ri]>0).sum()),equal=True)
    print(result,flush=True)
    atomic('evidence/grain_common.json',result)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('tracks',nargs='*',default=['precision','hero','c05'])
    p.add_argument('--full',action='store_true',help='Check all exposure meshes and save reports')
    a=p.parse_args()
    for track in a.tracks:
        if track not in ('precision','hero','c05'):p.error('Unknown track')
        inspect(track,a.full)
    if 'hero' in a.tracks and 'c05' in a.tracks:overlap()
