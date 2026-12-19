"""Counterfactual: a lost beam clip also cuts its host column at that level.
Not an old project's replay or a real mechanical connector design.
"""
from pathlib import Path
import csv,os,subprocess as sp,tempfile,json,numpy as np
from kit import load,sha,atomic
from experiments import params,validate,FILES
from inspect_track import read
os.chdir(Path(__file__).resolve().parent)

def supplemental():
    name='out/trials/splice'
    stamp=Path(name+'.complete')
    cache=['.csv','.induced','.bin','.json']
    code={p:sha(p) for p in FILES+['splice.cpp']}
    if not stamp.is_file():
        if any(Path(name+e).exists() for e in cache):raise ValueError("Partial splice trial")
        with tempfile.TemporaryDirectory(dir='out/trials') as tmp:
            path=Path(tmp)/'slice'
            sp.run(['clang++','-O3','-std=c++17','splice.cpp','-o',str(path)],check=True)
            r=json.loads(sp.check_output([str(path),str(path)],timeout=65,text=True))
            atomic(str(path)+'.json',r)
            for e in cache:path.with_suffix(e).rename(name+e)
        atomic(stamp,dict(settings=dict(params('hero'),linked_release=True),code=code,
                          sha={e:sha(name+e) for e in cache}))
    info=load(stamp)
    if info['code']!=code or any(sha(name+k)!=v for k,v in info['sha'].items()):
        raise ValueError("Invalid counterfactual seal")
    metrics=validate(name,params('hero'))
    seq,_=read(name)
    base,_=read('out/trials/hero')
    links=list(csv.DictReader(open(name+'.induced')))
    if not links or len(links)!=metrics['induced']:raise ValueError("Missing cause table")
    f0=int(links[0]['frame'])
    assert np.array_equal(seq[:f0-90],base[:f0-90])
    for evt in links:
        j=int(evt['segment']);i=int(evt['frame'])-90
        assert seq['a'][i,j,10]==1 and seq['joins'][i,int(evt['clip'])]==1
        assert j%12==0 and 0<=float(evt['damage_before'])<1
    metrics.update(first_splice=f0,damage_lt_tenth=sum(float(r['damage_before'])<.1 for r in links),
                   natural=metrics['cuts']-metrics['induced'])
    print(metrics)
    atomic('evidence/splice.json',dict(**info,metrics=metrics))
    Path('evidence/splice.csv').write_bytes(Path(name+'.induced').read_bytes())
if __name__=='__main__':supplemental()
