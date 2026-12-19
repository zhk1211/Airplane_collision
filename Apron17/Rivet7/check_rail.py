"""Non-rendering camera clearance and glass tracking survey, precision frames.
Use 'python3 check_rail.py' before committing a new low shot. Coordinates of
centres are screened; this is not a pixel-visibility or a ray-tracing test.
"""
from pathlib import Path
from angles import RAILS,find_camera
from inspect_track import read
from plan_shots import project,line_of_sight,field
from crystal import Granules
from kit import sha,atomic,load
import numpy as np

SUBJECT={'RA':(26,113,219),'RB':(11,124,230),'RCG':(30,109,212)}


def survey(data,dice,key):
    rows=[]
    panel,first,last=SUBJECT[key]
    group=np.flatnonzero(dice.panel==panel)
    for i,row in enumerate(data):
        frame=i+90;y=row['y']
        eye,aim,lens=find_camera(key,frame,y)
        p=np.asarray(eye);direction=aim-p;focus=np.linalg.norm(direction)
        seg=row['a'][:940]
        a=seg[:,:3];delta=seg[:,3:6]-a
        s=np.clip(((p-a)*delta).sum(1)/np.maximum((delta**2).sum(1),1.e-8),0,1)
        steel=float(np.min(np.linalg.norm(a+s[:,None]*delta-p,axis=1)-np.repeat([.20,.11],[540,400])))
        # Generous full cylinder for the inner nacelle, both sets of gear
        # struts with a conservative box; eye above 4 m only early on.
        u=abs(p[0]-.44);back=y-p[1]
        pod=max(21-back,back-26.2,np.hypot(u-10.5,p[2]-2.45)-1.59)
        strut=max(abs(u-5.3)-.45,abs(back-26.68)-1.55,p[2]-3.8)
        wing=max(18.6+.59*u-back,abs(p[2]-4.34-.057*u)-.62)
        air=min(pod,strut,wing,u-3.3)
        ids=np.flatnonzero(dice.flag[i]==3)
        closest=np.min(np.linalg.norm(dice.pos(i,ids)-p,axis=1),initial=99.)
        record=dict(frame=frame,focus_m=focus,steel_m=steel,airframe_m=air,glass_m=closest,
                    z=p[2],lens=lens)
        if first<=frame<=last:
            points=dice.pos(i,group)
            uv=project(key,points,frame,y)
            valid=field(uv)&line_of_sight(key,points,frame,y,.44)
            area=dice.info[group,2].astype('d')
            record['framed_fraction']=float(area[valid].sum()/area.sum())
        rows.append(record)
    scores=np.array([q['framed_fraction'] for q in rows if 'framed_fraction' in q])
    mins={k:float(min(row[k] for row in rows)) for k in ('focus_m','steel_m','airframe_m','glass_m','z')}
    worst={k:int(np.argmin([row[k] for row in rows]))+90 for k in mins}
    report=dict(panel=panel,first=first,last=last,mean=float(scores.mean()),min=float(scores.min()),
                worst_f=int(np.argmin(scores))+first,clearance_m=mins,closest_frame=worst)
    if min(mins['airframe_m'],mins['steel_m'],mins['z'])<=.08:raise ValueError((key,report))
    return report


if __name__=='__main__':
    path=Path('out/glazing/dice_precision/precision.glass')
    data,_=read('out/trials/precision')
    assert sha(path)==load('evidence/dice_precision.json')['files']['precision']['sha']
    f=Granules(path)
    all_rigs={}
    for key in RAILS:
        all_rigs[key]=survey(data,f,key)
        print(key,all_rigs[key],flush=True)
    atomic('evidence/rails.json',dict(angles=sha('angles.py'),cache=sha(path),rigs=all_rigs))
