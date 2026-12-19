"""Mechanically driven infill study. Read frozen frame poses, never solve steel.
A new run is local, numerical and one-way. --study adds independent controls.
Only the compressed geometry/poses and acoustic events go into a render job.
"""
import argparse, csv, io, json, os, shutil, struct, subprocess as sp, tempfile, time
from pathlib import Path
import numpy as np
from inspect_track import read
from kit import sha,load,atomic
os.chdir(Path(__file__).resolve().parent)
W,H=1.376,1.686
TICKS=np.r_[np.arange(0,61,10),np.arange(64,993,4)]
C_TICKS=np.arange(40,280)
NAMES="primary children secondary_breaks released retained sleeping caps ground_tests craft_tests bar_tests area_error_m2 max_speed_ms max_spin_rad_s peak_correction_m below_ground_m basis_error intrusion_m".split()
SOURCES=['glass.cpp','aircraft.hpp','math.hpp','glazing.py']

def samples(k):
    prefix='out/trials/'+k
    raw,_=read(prefix)
    xp=TICKS.astype(float)
    y=raw['y'].astype(float);bars=raw['a'][:,:940,:6]
    if k=='precision':
        with np.load(prefix+'.detail',allow_pickle=False) as db:
            x=(TICKS[:-1,None]+np.diff(TICKS)[:,None]*[.25,.75]).ravel()
            xp=np.r_[xp,x]
            y=np.r_[y,db['y']]
            bars=np.concatenate([bars,db['stations'][:,:940,:6]])
    if k=='hero':
        c,_=read('out/trials/c05')
        mask=~np.isin(C_TICKS,TICKS)
        xp=np.r_[xp,C_TICKS[mask]]
        y=np.r_[y,c['y'][mask]]
        bars=np.concatenate([bars,c['a'][mask,:940,:6]])
    order=np.argsort(xp)
    xp=xp[order];y=y[order];bars=bars[order]
    x=np.arange(993)
    i=np.minimum(np.searchsorted(xp,x,'right'),len(xp)-1)
    t=((x-xp[i-1])/(xp[i]-xp[i-1]))[:,None,None].astype('f')
    goal=(1-t)*bars[i-1]+t*bars[i]
    pos=np.interp(x,xp,y)
    assert np.max(abs(goal[TICKS]-raw['a'][:,:940,:6]))<2e-6
    return pos,goal

def boundaries(k,output):
    y,q=samples(k)
    frames=0.5*(q[:,:,:3]+q[:,:,3:6])
    record=np.empty((len(q),40,13),dtype='<f4')
    for b in range(8):
        for l in range(5):
            n=(5*b+l)
            base=60*b+l*12
            top=540+n*10
            edges=[frames[:,base:base+12],frames[:,base+60:base+72],frames[:,top:top+10]]
            edges.append(frames[:,top-10:top] if l else
                np.broadcast_to(frames[0,top:top+10]*[1,1,0]+[0,0,.2],(len(q),10,3)))
            pts=np.concatenate(edges,1).astype(float)
            center=pts.mean(axis=1,keepdims=True)
            fixed=pts[0]-center[0]
            # Rotation, not a local shear, accounts for moving/tilting glazing.
            a,s,basis=np.linalg.svd(fixed.T@(pts-center))
            a[:,:,2]*=np.sign(np.linalg.det(a@basis))[:,None]
            rot=a@basis
            displacement=(pts-center)@rot.transpose(0,2,1)-fixed
            shear=np.linalg.norm(displacement[:,:,[0,2]],axis=2)
            warp=np.abs(displacement[:,:,1])
            maximum=np.argmax((shear/.063)**2+(warp/.066)**2,axis=1)
            rec=np.column_stack([center[:,0,:]-.039*rot[:,1],rot[:,0],rot[:,2],
                    fixed[maximum,0],fixed[maximum,2],shear.max(1),warp.max(1)])
            record[:,n,:]=rec
    data=np.column_stack([y,np.gradient(y)*300,record.reshape(len(q),-1),q.reshape(len(q),-1)])
    assert data.shape==(993,2+13*40+6*940) and np.isfinite(data).all()
    data.astype('<f4').tofile(output)

def run(app,stem,k,mode):
    t0=time.monotonic()
    sp.run([str(app),str(stem),mode,str(int(k=='hero'))],check=True,timeout=140)
    dt=time.monotonic()-t0
    data=stem.with_suffix('.metrics').read_text().split()
    if len(data)!=len(NAMES):raise ValueError('Bad metrics')
    meta={key:(int(x) if i<10 else float(x)) for i,(key,x) in enumerate(zip(NAMES,data))}
    csvfile=stem.with_suffix('.events')
    with csvfile.open() as f: rows=list(csv.DictReader(f))
    seen=[int(v['pane']) for v in rows]
    if len(set(seen))!=len(seen) or not all(0<=v<40 for v in seen):raise ValueError('Overlapping panels')
    meta['panes']=len(seen)
    meta['timeline']={str(i):sum(int(v['frame'])<=i for v in rows) for i in [96,97,105,110,125,134,176,224,242,250,275,300,329]}
    meta['causes']={a:sum(int(r['cause'])==j for r in rows) for j,a in enumerate(['direct','shear','warp'],1)}
    meta['cpu_seconds']=round(dt,3)
    print(mode,meta,flush=True)
    return meta,csvfile.read_bytes()

def parse(stem):
    src=io.BytesIO(stem.with_suffix('.poly').read_bytes())
    # negative body IDs refer to still-intact parent panels
    table=[[j,-1,-1,4,4*W*H] for j in range(40)]
    vertices=[[-W,-H],[W,-H],[W,H],[-W,H]]*40
    while src.tell()<src.getbuffer().nbytes:
        i,p,g,parent,n,area=struct.unpack('<5if',src.read(24))
        assert i+40==len(table) and 3<=n<=36
        table.append([p,g,parent+40 if parent>=0 else -1,n,area])
        vertices.extend(np.frombuffer(src.read(8*n),'<f4').reshape(n,2).tolist())
    info=np.array(table,dtype='<f4')
    rim=np.array(vertices,dtype='<f4')
    poses=np.fromfile(stem.with_suffix('.pose'),dtype=[('tick','<i4'),('piece','<i4'),('state','<i4'),('pose','<f4',(3,3))])
    taps=np.fromfile(stem.with_suffix('.hits'),dtype='<f4').reshape(-1,7)
    return info,rim,poses,taps

def pack(data,clock,path):
    info,rim,poses,taps=data
    assert np.isfinite(poses['pose']).all() and np.isfinite(taps).all()
    indices=np.searchsorted(poses['tick'],clock)
    stops=np.searchsorted(poses['tick'],clock,side='right')
    active=[];traces=[];stat=[]
    for i,j in zip(indices,stops):
        f=poses[i:j]
        ids=f['piece']
        ids=np.where(ids<0,-ids-1,ids+40)
        assert len(np.unique(ids))==len(ids) and np.max(ids)<len(info) and np.min(ids)>=0
        left=info[ids,0].astype(int)
        area=np.bincount(left,info[ids,4],minlength=40)
        if max(abs(area-4*W*H))>2.e-5:raise ValueError("Area budget at tick "+str(f[0]['tick']))
        stat.append((len(f),int(np.sum(f['state']==3)),int(np.sum(f['state']==4)),float(np.sum(info[ids[f['state']==0],4]))))
        active.append(np.column_stack([ids,f['state']]))
        traces.append(f['pose'])
    counts=np.r_[0,np.cumsum(stops-indices)].astype('<i4')
    codes=np.concatenate(active)
    xyz=np.concatenate(traces)
    # Lossless identity and rest geometry; pose grid .25 mm, 16-bit directions.
    pos=np.rint(xyz[:,0].astype(float)*4000).astype('<i4')
    R=np.rint(xyz[:,1:].astype(float)*32760).astype('<i2')
    assert np.max(np.abs(xyz[:,1:]-R/32760.))<.000016
    assert np.max(np.abs(xyz[:,0]-pos/4000.))<.000126
    assert len(info)<65535
    mask=(taps[:,0]>=clock[0])&(taps[:,0]<=clock[-1])
    audio=taps[mask]
    # Delta-predict within an ID: sleeping poses become literal zeros.
    # No prediction through a split or a change of time base.
    last=np.zeros((len(info),3),dtype='<i4')
    prev=np.zeros((len(info),2,3),dtype='<i2')
    for start,stop in zip(counts[:-1],counts[1:]):
        ids=codes[start:stop,0]
        p0=pos[start:stop].copy();r0=R[start:stop].copy()
        pos[start:stop]-=last[ids];R[start:stop]-=prev[ids]
        last[ids]=p0;prev[ids]=r0
    with open(path,'wb') as file:
        np.savez_compressed(file,ticks=clock.astype('<i4'),info=info,rim=rim,counts=counts,
              ids=codes[:,0].astype('<u2'),state=codes[:,1].astype('u1'),pos=pos,R=R,audio=audio)
    summary=dict(sha=sha(path),mb=round(path.stat().st_size/1e6,3),plates=len(info)-40,
                 max_draw=max(a[0] for a in stat),max_air=max(a[1] for a in stat),
                 taps=len(audio),steps=[list(stat[i]) for i in [0,20,50,79,98,136,188,239]])
    print(path,summary,flush=True)
    return summary

def signature(k):
    src={f:sha(f) for f in SOURCES}
    d=load('out/trials/'+k+'.complete')
    for suffix in (('.bin','.detail') if k=='precision' else ('.bin',)):
        base='out/trials/'+k+suffix
        assert d['sha'][suffix]==sha(base)
        src[base]=sha(base)
    if k=='hero':
        ref=load('evidence/chrono.json')
        assert src['out/trials/hero.bin']==ref['parent']['.bin']
        src['out/trials/c05.bin']=sha('out/trials/c05.bin')
        assert src['out/trials/c05.bin']==ref['sha']['.bin']
    return src

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("track",choices=['hero','precision'])
    parser.add_argument('--study',action='store_true',help='Add direct, no secondary breakup and no steel-contact controls')
    parser.add_argument('--test',action='store_true',help='No permanent cache or evidence, print metrics only')
    parser.add_argument('--label',default='glass',help='Use a new label to isolate a calibration experiment')
    a=parser.parse_args()
    k=a.track
    import re
    if not re.fullmatch('[a-z][a-z0-9_]{0,20}',a.label):parser.error('Invalid label')
    sig=signature(k)
    label=a.label+'_'+k
    stamp=Path('evidence',label+'.json')
    root=Path('out/glazing',label)
    if not a.test and stamp.exists():
        doc=load(stamp)
        if sig!=doc['inputs'] or (a.study and len(doc['runs'])!=4):
            raise ValueError('Frozen calibration, choose a new label')
        for tag,item in doc['files'].items():assert sha(root/(tag+'.glass'))==item['sha']
        for tag,v in doc['logs'].items():assert sha(Path('evidence',tag))==v
        print('Verified, no solve',stamp)
        return
    if not a.test and root.exists():raise FileExistsError(root)
    with tempfile.TemporaryDirectory(dir='out') as folder:
        tmp=Path(folder).resolve()
        app=tmp/'run';stem=tmp/'glazing'
        sp.run(['clang++','-std=c++17','-O3','-Wall','-Wextra','glass.cpp','-o',str(app)],check=True)
        boundaries(k,stem.with_suffix('.scene'))
        runs={};logs={}
        for mode in (['direct','primary','bare'] if a.study else [])+['full']:
            runs[mode],logs[label+'_'+mode+'.csv']=run(app,stem,k,mode)
        if a.test:return
        m=runs['full']
        if m['area_error_m2']>1.e-6 or m['basis_error']>1.e-5 or m['below_ground_m']>.01:
            raise ValueError('Failed glass quality checks')
        data=parse(stem)
        clocks={k:TICKS}
        if k=='hero':clocks['c05']=C_TICKS
        files={key:pack(data,clock,tmp/(key+'.glass')) for key,clock in clocks.items()}
        for name in logs:
            if Path('evidence',name).exists():raise FileExistsError(name)
        root.mkdir(parents=True)
        for key in files:shutil.move(tmp/(key+'.glass'),root/(key+'.glass'))
        for name,value in logs.items():Path('evidence',name).write_bytes(value)
        atomic(stamp,dict(inputs=sig,runs=runs,files=files,logs={n:sha(Path('evidence',n)) for n in logs}))
        print('Sealed',stamp)

if __name__=='__main__':main()
