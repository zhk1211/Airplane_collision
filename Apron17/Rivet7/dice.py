"""Offline transition from plate groups to breakable, interlocked grain packets.
python3 dice.py precision --study; python3 dice.py hero
Numerical only, immutable labels. Writes out/glazing/<label>_<track>/ and evidence/.
"""
from pathlib import Path
import argparse,csv,io,struct,subprocess as sp,time,shutil,tempfile
import numpy as np
from glazing import signature,boundaries,TICKS,C_TICKS,W,H
from kit import load,sha,atomic
from dispatch import ident

NAMES=('per_pane total links load_failures relaxation rim_pullouts craft_contacts steel_contacts floor_contacts '
       'velocity_caps impacts reawakenings released intrusion_count below_ground min_proxy_clearance max_depth '
       'min_floor_clearance max_speed area_error_m2').split()
TYP=np.dtype([('p','<i4',(3,)),('spin','u1'),('flag','u1')])


def parsecells(stem,n):
    blob=io.BytesIO(stem.with_suffix('.cells').read_bytes())
    info=np.empty((n,6),dtype='<f4')
    loops=[]
    for j in range(n):
        x,z,a,d,w,h=struct.unpack('<5fi',blob.read(24))
        info[j]=[x,z,a,d,w,h]
        loops.append(np.frombuffer(blob.read(h*8),'<f4').reshape(h,2))
    if blob.read(1):raise ValueError('Additional cells')
    rim=np.concatenate(loops)
    start=np.r_[0,np.cumsum(info[:,5].astype('i'))[:-1]]
    nxt=np.arange(len(rim))+1
    nxt[np.r_[start[1:],len(rim)]-1]=start
    xy=rim.astype(float)
    areas=.5*np.add.reduceat(xy[:,0]*xy[nxt,1]-xy[:,1]*xy[nxt,0],start)
    if (max(abs(areas-info[:,2]))>2.e-8 or min(areas)<=0 or
       max(abs(areas.reshape(40,-1).sum(1)-4*W*H))>2.e-6):
        raise ValueError('Voronoi integration mismatch')
    return info,rim


def ledger(k):
    ref='aft_precision' if k=='precision' else 'glass_hero'
    path=Path('evidence',ref+'_full.csv')
    meta=load('evidence/'+ref+'.json')
    keys={**signature(k),'aft.cpp':sha('aft.cpp')}
    if any(h!=meta['inputs'][n] for n,h in keys.items() if n!='aft.cpp' or k=='precision'):
        raise ValueError('Input trajectory or solver mismatch')
    if sha(path)!=meta['logs'][path.name]:raise ValueError('Wrong failure ledger')
    with path.open() as h: rows=list(csv.DictReader(h))
    assert sorted(int(x['pane']) for x in rows)==list(range(40))
    src={**keys,str(path):sha(path),'dice.py':sha('dice.py'),'dice.cpp':sha('dice.cpp')}
    return rows,src


def invoke(app,stem,k,bonds,delay):
    start=time.perf_counter()
    sp.run([app,stem,str(int(k=='hero')),str(int(bonds)),str(delay)],timeout=160,check=True)
    vals=stem.with_suffix('.metrics').read_text().split()
    if len(vals)!=len(NAMES):raise ValueError('Metrics lost')
    meta={key:float(v) if i>=15 else int(v) for i,(key,v) in enumerate(zip(NAMES,vals))}
    releases=np.fromfile(stem.with_suffix('.release'),dtype='<i4').reshape(-1,2)
    times=np.empty(meta['total'],dtype='<i2')
    assert len(releases)==len(times) and np.array_equal(np.sort(releases[:,0]),np.arange(len(times)))
    times[releases[:,0]]=releases[:,1]
    if (meta['area_error_m2']>1.e-6 or meta['below_ground'] or meta['min_proxy_clearance']<-.001
        or meta['velocity_caps'] or meta['links']!=meta['load_failures']+meta['relaxation']):
        raise ValueError(meta)
    meta.update(cpu_elapsed_s=round(time.perf_counter()-start,3))
    return meta,times


def bins(stem,master,birth,m,release):
    per=m['per_pane']
    b=np.repeat(birth,per)
    counts=(master[:,None]>=birth).sum(1)*per
    index=np.r_[0,np.cumsum(counts)]
    blob=np.memmap(stem.with_suffix('.bins'),mode='r',dtype=TYP)
    if len(blob)!=index[-1]:raise ValueError('Truncated trajectory')
    # Data are contiguous in pane order; a gallery of weighed centroids, not
    # a random subset that is resampled on each exposure.
    pose=np.zeros((len(master),len(b),3),dtype='<i4')
    spin=np.zeros((len(master),len(b)),dtype='u1')
    flags=np.zeros_like(spin)
    for j,t in enumerate(master):
        pick=b<=t;data=blob[index[j]:index[j+1]]
        pose[j,pick]=data['p'];spin[j,pick]=data['spin'];flags[j,pick]=data['flag']
        if not (np.array_equal(flags[j]>0,pick) and np.array_equal(flags[j]>=3,release<=t)):
            raise ValueError('Inconsistent seating clock')
    m['hold_ms_p10_50_90']=np.percentile((release-b)/.3,[10,50,90]).round(3).tolist()
    m['sleeping_at_end']=int((flags[-1]==4).sum())
    m['max_airborne']=int(np.max((flags==3).sum(1)))
    m['max_seated_broken']=int(np.max((flags==1).sum(1)))
    # Nearest-axial-pair separation 50 ms after their simultaneous release
    # (or after whichever particle is last to leave), excluding later cuts.
    z=56;x=46
    ids=np.arange(len(b)).reshape(40,z,x)
    a=np.r_[ids[:,:,1:].ravel(),ids[:,1:,:].ravel()]
    c=np.r_[ids[:,:,:-1].ravel(),ids[:,:-1,:].ravel()]
    j=np.searchsorted(master,np.maximum(release[a],release[c])+15)
    assert j.max()<len(master)
    d=np.linalg.norm((pose[j,a]-pose[j,c])/4.,axis=1)
    m['adjacent_centres_mm_after_50ms_p50_90_99']=np.percentile(d,[50,90,99]).round(3).tolist()
    m['pairs']=len(a)
    return pose,spin,flags


def compress(stem,k,clock,ids,all_data,m,birth,released,cell,taps,transforms,target):
    pose,rot,s=all_data
    p=pose[ids]
    f=s[ids];spin=rot[ids]
    step=np.diff(p,axis=0,prepend=p[:1])
    # Birth positions are not deltas. Avoid implicit int16 rollover at 12 m.
    initial=p[np.searchsorted(clock,np.minimum(birth,clock[-1])).repeat(m['per_pane']),np.arange(m['total'])]
    spawned=np.diff((f>0).astype('i1'),axis=0,prepend=np.zeros_like(f[:1]))>0
    step[spawned]=0
    if abs(step).max()>=32760:raise ValueError('Delta out of range')
    test=step.copy()
    test[spawned]=initial[np.nonzero(spawned)[1]]
    assert np.array_equal(np.cumsum(test,axis=0,dtype='i4'),p)
    del test
    sound=taps[(taps[:,0]>=clock[0])&(taps[:,0]<=clock[-1])]
    with target.open('wb') as file:
        np.savez_compressed(file,dice=np.array(1),ticks=clock.astype('<i4'),birth=birth,release=released,
            info=cell[0],rim=cell[1],poses=transforms[clock],audio=sound,flags=f,spin=spin,
            origin=initial,delta=step.astype('<i2'))
    rec=dict(sha=sha(target),mb=round(target.stat().st_size/1e6,3),packets=m['total'],
             peak_airborne=int(np.max((f==3).sum(1))),peak_cohesive=int(np.max((f==1).sum(1))),
             taps=len(sound),panes=int((birth<=clock[-1]).sum()),last_airborne=int((f[-1]==3).sum()))
    print(k,rec,flush=True)
    return rec


def generate(k,tag,study):
    events,code=ledger(k)
    out=Path('out/glazing',tag)
    stamp=Path('evidence',tag+'.json')
    if stamp.exists():
        d=load(stamp)
        if d['inputs']!=code or (study and len(d['runs'])<3):raise ValueError('Use a new label')
        for key,v in d['files'].items():assert sha(out/(key+'.glass'))==v['sha']
        for key,val in d['logs'].items():assert sha(Path('evidence',key))==val
        print('Verified, no solve',stamp);return
    if out.exists():raise FileExistsError('Unknown existing cache')
    birth=np.array([int(r['tick']) for r in sorted(events,key=lambda r:int(r['pane']))],dtype='<i2')
    with tempfile.TemporaryDirectory(dir='out') as d:
        tmp=Path(d).resolve();app=tmp/'dice';stem=tmp/'panes'
        sp.run(['clang++','-Wall','-Wextra','-O3','-std=c++17','dice.cpp','-o',app],check=True)
        boundaries(k,stem.with_suffix('.scene'))
        transforms=np.fromfile(stem.with_suffix('.scene'),dtype='<f4').reshape(993,-1)[:,2:522].reshape(993,40,13)[:,:,:9]
        with stem.with_suffix('.triggers').open('w') as w:
            for e in events:w.write(' '.join(e[x] for x in ('pane','tick','cause','seed_x','seed_z'))+'\n')
        master=np.union1d(TICKS,C_TICKS) if k=='hero' else TICKS
        modes=[('instant',False,0),('cascade',False,1)] if study else []
        runs={}
        for name,bonds,delay in modes+[('network',True,1)]:
            meta,release=invoke(app,stem,k,bonds,delay)
            data=bins(stem,master,birth,meta,release)
            runs[name]=meta
            print(name,meta,flush=True)
            if name!='network':del data
        cell=parsecells(stem,meta['total'])
        sizes=cell[0][:,3].astype(float)*1.e3
        meta['sample_diameter_mm_p05_50_95']=np.percentile(sizes,[5,50,95]).round(3).tolist()
        meta['max_sample_diameter_mm']=float(sizes.max())
        taps=np.fromfile(stem.with_suffix('.hits'),dtype='<f4').reshape(-1,7)
        assert np.isfinite(taps).all() and np.array_equal(np.sort(taps[taps[:,1]==0,0]),np.sort(birth))
        files={}
        for key,times in [(k,TICKS)]+([('c05',C_TICKS)] if k=='hero' else []):
            files[key]=compress(stem,key,times,np.searchsorted(master,times),data,meta,birth,release,cell,taps,transforms,tmp/(key+'.glass'))
        file=Path('evidence',tag+'_full.csv')
        if file.exists():raise FileExistsError(file)
        out.mkdir()
        for key in files:shutil.move(tmp/(key+'.glass'),out/(key+'.glass'))
        with file.open('w') as w:
            writer=csv.DictWriter(w,fieldnames=['pane','tick','frame','cause','seed_x','seed_z','packets','first_free_tick','median_free_tick','last_free_tick'])
            writer.writeheader()
            for row in events:
                times=release.reshape(40,-1)[int(row['pane'])]
                writer.writerow({**{v:row[v] for v in writer.fieldnames[:6]},'packets':len(times),
                 'first_free_tick':times.min(),'median_free_tick':np.median(times),'last_free_tick':times.max()})
        atomic(stamp,dict(inputs=code,runs=runs,format='interlock1',logs={file.name:sha(file)},files=files))
        print(stamp)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('track',choices=['precision','hero'])
    parser.add_argument('--study',action='store_true')
    parser.add_argument('--label',default='dice')
    a=parser.parse_args()
    generate(a.track,ident(a.label+'_'+a.track),a.study)
