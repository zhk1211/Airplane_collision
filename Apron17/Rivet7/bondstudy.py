"""Matched glass ablation: identical random draws and an exact lag clock.
python3 -B bondstudy.py   # precision only, no rendering, no project cache edits
"""
from pathlib import Path
import subprocess as sp,tempfile
import numpy as np
from crystal import Granules
from dice import ledger,boundaries,TICKS,bins,parsecells
from check_solid import fetch
from kit import sha,atomic

SAMPLE=np.dtype([('a','i4'),('b','i4'),('lag','i4'),('t','i4'),('d','f8')])
def quant(d):return np.round(np.percentile(d,[10,50,90,99]),4).tolist()

def observe(app,stem,glass,birth,apply,delay):
    row=sp.check_output([app,stem,str(apply),str(delay)],text=True,timeout=120)
    made,cut,expired,pulled,impacts=map(int,row.split())
    meta=dict(per_pane=glass.per,constructed_links=made,apply_impulses=bool(apply),delay_scale=delay,
              strained=cut,expired=expired,pulled=pulled,impacts=impacts,
              cells=sha(stem.with_suffix('.cells')),timing=sha(stem.with_suffix('.release')),
              trajectory=sha(stem.with_suffix('.bins')))
    info,rim=parsecells(stem,len(glass.num))
    if not (np.array_equal(info,glass.info) and np.array_equal(rim,glass.rim)):
        raise ValueError('Unpaired diameter, area or geometry')
    times=np.fromfile(stem.with_suffix('.release'),'<i4').reshape(-1,2)
    if not np.array_equal(np.sort(times[:,0]),glass.ix):raise ValueError('Release IDs')
    release=times[times[:,0].argsort(),1]
    if delay and not np.array_equal(release,glass.release):raise ValueError('Unpaired release times')
    data=bins(stem,TICKS,birth,meta,release)
    if apply:
        for k,ref in zip(data,(glass.positions,glass.spin,glass.flag)):
            if not np.array_equal(k,ref):raise ValueError('Unmatched published motion')
    del data
    s=np.fromfile(stem.with_suffix('.pairs'),SAMPLE)
    ids=np.arange(len(glass.num)).reshape(40,56,46)
    left=np.r_[ids[:,:,:-1].ravel(),ids[:,:-1,:].ravel()]
    right=np.r_[ids[:,:,1:].ravel(),ids[:,1:,:].ravel()]
    mult=np.int64(200000)
    key=left*mult+right
    order=np.argsort(key)
    key=key[order];left=left[order];right=right[order]
    rows={}
    for lag in (0,3,9,15,30,60):
        q=s[s['lag']==lag]
        keys=q['a'].astype('i8')*mult+q['b']
        ix=keys.argsort()
        if (not np.array_equal(keys[ix],key) or
            not np.array_equal(q['t'][ix]-lag,np.maximum(release[left],release[right]))):
            raise ValueError('Missing pair or lag drift')
        rows[str(round(lag/.3))]=q['d'][ix]*1000.
    meta.update(pairs_per_lag=len(key),exact_lag_ms_to_distance_mm={k:quant(d) for k,d in rows.items()})
    print(apply,delay,meta['hold_ms_p10_50_90'],quant(rows['50']),flush=True)
    return meta,rows,left//glass.per


def main():
    src,_=fetch('precision')
    events,inputs=ledger('precision')
    glass=Granules(src)
    birth=np.asarray([int(x['tick']) for x in sorted(events,key=lambda e:int(e['pane']))])
    if not np.array_equal(birth,glass.birth):raise ValueError('Wrong failure ledger')
    with tempfile.TemporaryDirectory(dir='out') as d:
        tmp=Path(d).resolve()
        app=tmp/'measure';stem=tmp/'boundaries'
        # The immutable solver includes its own command-line main. Expose
        # only the original definitions above it, without editing the source.
        prefix,sep,suffix=Path('dice.cpp').read_bytes().partition(b'\nint main(int argc,char**argv)')
        if not sep or b'dice::simulate' not in suffix or len(suffix)>256:raise ValueError('Unknown solver entry')
        (tmp/'dicelib.hpp').write_bytes(prefix+b'\n')
        sp.run(['clang++','-Wall','-Wextra','-O3','-std=c++17','-I.', '-I'+d,'bondstudy.cpp','-o',app],check=True)
        boundaries('precision',stem.with_suffix('.scene'))
        with stem.with_suffix('.triggers').open('w') as w:
            for e in events:w.write(' '.join(e[x] for x in ('pane','tick','cause','seed_x','seed_z'))+'\n')
        runs={};samples={}
        for k,apply,delay in [('instant',0,0),('cascade',0,1),('network',1,1)]:
            runs[k],samples[k],panel=observe(app,stem,glass,birth,apply,delay)
        if len(set(x['cells'] for x in runs.values()))!=1 or runs['cascade']['timing']!=runs['network']['timing']:
            raise ValueError('Unpaired controls')
        pair={}
        for ms,net in samples['network'].items():
            control=samples['cascade'][ms]
            dp=[np.percentile(net[panel==g],90)-np.percentile(control[panel==g],90) for g in range(40)]
            pair[ms]=dict(delta_percentiles_mm=quant(net-control),lower_p90_panes=sum(int(x<0) for x in dp),
                p90_delta_mm=float(np.percentile(net,90)-np.percentile(control,90)),
                p90_per_pane_delta_mm=np.round(dp,4).tolist(),
                mean_delta_mm=float(np.mean(net-control)))
        report=dict(inputs=inputs,comparison_sources={p:sha(p) for p in ('bondstudy.py','bondstudy.cpp')},
              scene=sha(stem.with_suffix('.scene')),cache=sha(src),matched_publication=True,
              order='p10,p50,p90,p99; network minus delayed unlinked',runs=runs,paired=pair)
        atomic('evidence/bonds.json',report)
        print(pair['50'])

if __name__=='__main__':main()
