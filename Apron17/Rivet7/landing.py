"""Create or verify a deterministic support-aware packed bed for resting dice.
python3 landing.py precision [--check]
python3 landing.py hero       # shared physical arrivals on the hero/C05 union
No network or rendering. Never modifies the glass caches. C++ is built in out/
in a temporary directory; only .bed and a small audit record are retained.
"""
from pathlib import Path
import numpy as np
import argparse,subprocess as sp,tempfile,struct
from solid import Solid,DEPTH
from kit import sha,load,atomic

EVENT=np.dtype([('tick','<i4'),('id','<i4'),('xy','<f4',(2,))])
CHANGE=np.dtype([('key','<i4'),('xy','<f4',(2,)),('z','<i4')])

def input_paths(track):
    names=[track]+(['c05'] if track=='hero' else [])
    root=Path('out/glazing/dice_'+track)
    files={k:root/(k+'.glass') for k in names}
    ref=load('evidence/dice_'+track+'.json')
    for k,v in files.items():
        if sha(v)!=ref['files'][k]['sha']:raise ValueError('Not a verified glass cache')
    return files

def geometry(f):
    p=f.chip
    # The downward V axis reverses orientation in floor XY. The SAT
    # routine requires CCW vertices, so reverse the order (not the mapping).
    return (f.flat_u[:,None,:2]*p[:,:,0,None]+f.flat_v[:,None,:2]*p[:,:,1,None])[:,::-1].copy()

def events(src,records):
    streams={k:Solid(path,k=='c05',dict(volume='split')) for k,path in src.items()}
    samples={}
    for k,f in streams.items():
        for i,t in enumerate(f.clock):
            if t in samples:
                other,j=samples[t]
                assert np.array_equal(f.flag[i],other.flag[j])
            else:samples[t]=(f,i)
    f=next(iter(streams.values()))
    n=len(f.parent)
    prev=np.zeros(len(f.flag[0]),bool)
    total=exits=0
    with records.open('wb') as h:
        h.write(struct.pack('<i',n))
        geometry(f).tofile(h)
        for t,(stream,i) in sorted(samples.items()):
            now=stream.flag[i]==4
            if np.array_equal(now,prev):continue
            gone=np.flatnonzero((~now&prev)[stream.parent])
            enter=np.flatnonzero((now&~prev)[stream.parent])
            at=np.zeros(len(gone)+len(enter),dtype=EVENT)
            at['tick']=t;at['id'][:len(gone)]=-1-gone;at['id'][len(gone):]=enter
            at['xy'][len(gone):]=stream.target(i,enter)
            at.tofile(h)
            total+=len(enter);exits+=len(gone)
            prev=now
    return n,total,exits,len(samples)


def validate(track):
    data=load('evidence/landing_'+track+'.json')
    src=input_paths(track)
    if data['sources']!={k:sha(k) for k in data['sources']}:
        raise ValueError('Changed packing code or cache')
    for k,path in src.items():
        file=path.with_suffix('.bed')
        if sha(file)!=data['files'][k]:raise ValueError('Unverified packing')
        f=Solid(path,k=='c05',dict(volume='split',packing=True))
        seen=0
        for j,t in enumerate(f.clock):
            ids=np.flatnonzero((f.flag[j]==4)[f.parent])
            if len(ids):
                _,heights=f.landed(j,ids)
                seen+=len(ids)
                if heights.max()>.8:raise ValueError('Implausible deposition')
        print(k,'verified',seen,'resting poses',flush=True)
        del f
    return data

def bake(track,check=False):
    src=input_paths(track)
    report=Path('evidence/landing_'+track+'.json')
    outputs={k:v.with_suffix('.bed') for k,v in src.items()}
    if check or report.exists():return validate(track)
    if any(p.exists() for p in outputs.values()):raise FileExistsError('Unknown existing packing')
    code=['landing.cpp','landing.py','solid.py','fallout.py','crystal.py']+[str(path) for path in src.values()]
    with tempfile.TemporaryDirectory(dir='out') as tmp:
        wd=Path(tmp).resolve()
        app=wd/'land';inp=wd/'entry';out=wd/'rest'
        sp.run(['clang++','-std=c++17','-Wall','-Wextra','-O3','landing.cpp','-o',app],check=True)
        n,total,exits,ticks=events(src,inp)
        info=sp.check_output([app,inp,out],text=True,timeout=180).split()
        if tuple(map(int,info[:2]))!=(total,exits):raise ValueError('Incorrect entry/exit accounting')
        changes=np.fromfile(out,dtype=CHANGE)
        changes=changes[np.argsort(changes['key'])]
        if (np.diff(changes['key'])<=0).any():raise ValueError('Duplicate floor event')
        files={}
        for k,v in outputs.items():
            target=wd/v.name
            with target.open('wb') as h:
                np.savez_compressed(h,version=1,source=sha(src[k]),chips=n,
                    keys=changes['key'],points=changes['xy'],levels=changes['z'].astype('u1'))
            files[k]=sha(target)
        report_data=dict(sources={p:sha(p) for p in code},files=files,physical_ticks=ticks,
            entries=total,wakes=exits,falls=int(info[2]),tested=int(info[3]),
            peak_layers=int(info[4]),peak_ever_m=(int(info[4])-1)*(DEPTH+.000025)+DEPTH,
            rms_horizontal_adjustment_m=float(info[5]),peak_horizontal_adjustment_m=float(info[6]),
            updates=len(changes),entry_stream=sha(inp),support_checks=True,collision_checks=True)
        for v in outputs.values():(wd/v.name).rename(v)
        atomic(report,report_data)
    return validate(track)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('track',choices=['precision','hero'])
    p.add_argument('--check',action='store_true')
    args=p.parse_args()
    print(bake(args.track,args.check))
