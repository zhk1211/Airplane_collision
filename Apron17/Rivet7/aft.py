"""One-way aft contact study; preserve the original glass and steel samples.
python3 aft.py              verifies or builds out/glazing/aft_precision/
python3 aft.py --audit      additionally compares all poses, area and loft
No Blender. No network. A different compiler may require a new project copy.
"""
import argparse, tempfile, shutil, subprocess as sp
from pathlib import Path
import numpy as np
from glazing import signature,boundaries,run,parse,pack,TICKS
from facade import Facade
from kit import sha,load,atomic
from inspect_track import read
from check_glass import inspect,open_track
from skin import sample_rings
from measure import stations

TAG='aft_precision'
SOURCE=Path('out/glazing',TAG)
ROOT=Path('evidence')
STAMP=ROOT/(TAG+'.json')
EVENTS=ROOT/(TAG+'_full.csv')
FILE=SOURCE/'precision.glass'


def get():
    code={**signature('precision'),'aft.cpp':sha('aft.cpp'),'aft.py':sha('aft.py')}
    if STAMP.is_file():
        doc=load(STAMP)
        if (doc['inputs']!=code or sha(EVENTS)!=doc['logs'][EVENTS.name]
             or sha(FILE)!=doc['files']['precision']['sha']):
            raise ValueError('Frozen calibration changed; do not overwrite')
        print('Verified, no solve',STAMP)
        return doc
    if SOURCE.exists() or EVENTS.exists():raise FileExistsError('Partial study: inspect before retrying')
    with tempfile.TemporaryDirectory(dir='out') as d:
        path=Path(d).resolve()
        app=path/'test'
        sp.run(['clang++','-O3','-Wall','-Wextra','-std=c++17','aft.cpp','-o',app],check=True)
        stem=path/'scene'
        boundaries('precision',stem.with_suffix('.scene'))
        metrics,log=run(app,stem,'precision','full')
        if log!=(ROOT/'glass_precision_full.csv').read_bytes():
            raise ValueError('The aft shape changed initial failure times')
        if metrics['area_error_m2']>1.e-6 or metrics['basis_error']>1.e-5 or metrics['below_ground_m']>.01:
            raise ValueError('Failed glass quality checks')
        result=pack(parse(stem),TICKS,path/'precision.glass')
        SOURCE.mkdir()
        EVENTS.write_bytes(log)
        shutil.move(path/'precision.glass',FILE)
        doc=dict(inputs=code,files=dict(precision=result),logs={EVENTS.name:sha(EVENTS)},runs=dict(full=metrics))
        atomic(STAMP,doc)
        return doc


def shape():
    # Match the undeformed skin loft, including the denser parabolic radome.
    # This is not a test of a deformed triangle mesh or the finite shutter.
    a=stations()[7:]
    a=np.vstack((a,[[48.,2.90,3.57,9.19],[52.,2.39,4.72,9.08]]))
    return np.vstack((np.array(sample_rings()),np.column_stack((a,np.full(len(a),6.)))))


def coverage(key,cache):
    raw,_=read('out/trials/'+key)
    table=shape()
    count=n=0;deepest=far=0.
    for j in range(240):
        verts=cache.mesh(j,False)[0]
        n+=len(verts)
        x=verts[:,0]-.44
        mask=(abs(x)<3.26)&(verts[:,2]>2.7)&(verts[:,2]<10.4)
        p=verts[mask].astype('d')
        a=raw['y'][j]-p[:,1]
        far=max(far,float(np.max(a,initial=0)))
        w,b,t,c=[np.interp(a,table[:,0],v) for v in table.T[1:]]
        h=np.where(p[:,2]>c,t-c,c-b)
        depth=np.minimum(a,(1.-np.hypot((p[:,0]-.44)/w,(p[:,2]-c)/h))*np.minimum(h,w))
        count+=int(np.sum(depth>0))
        deepest=max(deepest,float(np.max(depth,initial=0)))
    if far>=52.:raise ValueError('Glazing exits aft calibration domain')
    return dict(tested=n,hits=count,max_m=deepest,last_station_m=far)


def audit(doc):
    base,_=open_track('precision')
    revised=Facade(FILE)
    study=inspect('precision',revised,doc,'aft_check_')
    old,new=coverage('precision',base),coverage('precision',revised)
    matches=np.array_equal(base.info,revised.info) and np.array_equal(base.rim,revised.rim)
    assert matches and np.array_equal(base.ids,revised.ids) and np.array_equal(base.state,revised.state)
    changed=(base.pos!=revised.pos).any(axis=1)|(base.rot!=revised.rot).any(axis=(1,2))
    first=int(np.searchsorted(base.index,np.argmax(changed),side='right')+89)
    ids=np.unique(base.ids[changed]).tolist()
    report=dict(steel=doc['inputs']['out/trials/precision.bin'],source=study['source'],old=old,new=new,
                same_polygons=matches,first_changed_F=first,changed_ids=ids,changed_pose_count=int(changed.sum()))
    assert first>=280 and new['hits']<old['hits'] and study['loft_inside']==0
    del base,revised
    for key in ('hero','c05'):
        f,_=open_track(key)
        report[key]=coverage(key,f)
    print(report)
    atomic(ROOT/'aft_profile.json',report)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audit',action='store_true')
    args=parser.parse_args()
    doc=get()
    if args.audit:audit(doc)
