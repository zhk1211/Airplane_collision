"""Portable, non-deploying archive. Copies verified inputs and reports only.
python3 bundle.py --tags high_e intact_e master76 --draft
Use --verify independently, or omit --draft to seal the local release ZIP.
"""
from pathlib import Path
import os,json,tempfile,sys,subprocess as sp,zipfile,hashlib,argparse
from offline import ROOT,TRACKS,INFILLS,LAUNCH,sha,load,safe,inputs

os.chdir(ROOT)
DRAFT=Path('out/package-draft.zip')
FINAL=Path('Rivet7-source.zip')
VERSION='R7.6d'
PROOFS=('glassproof74','flat74','brush74','flag74','intake74','glint74','microtest74',
        'microsheen','crystalbase','ice01','ice02','ice03','icedetail03',
        'block76a','split76a','split76b','split76c','rails76','frost76','paneprobe')
EDITS={'Rivet7-fracture-AB.mp4':'duel','Rivet7-connections-ABC.mp4':'triptych',
       'Rivet7-C05-analysis.mp4':'playback','Rivet7-C05-solid.mp4':'playback76',
       'Rivet7-glass-AB.mp4':'glass-AB','Rivet7-glass-final.mp4':'glass-final',
       'Rivet7-pane26.mp4':'pane26','Rivet7-impact76.mp4':'impact76',
       'Rivet7-follow76.mp4':'follow76'}
EXT={'.cpp','.hpp','.py','.html','.md','.cjs','.ps1'}
BANNED=['/Users/'+'chen', 'BEGIN '+'OPENSSH PRIVATE', '100.'+'67.211.', 'id_'+'ed25519',
        'seeta'+'cloud.com','ssh'+'pass -p','roo'+'t@connect.','R7_REMOTE'+'=','R7_SOCKET'+'=']


def files(tags):
    contents={}
    def keep(src,dst=None):
        src=safe(src)
        key=dst or str(src)
        if key in contents and contents[key]!=src:
            if sha(contents[key])!=sha(src):raise ValueError('Inconsistent dependencies '+key)
        else:contents[key]=src
        return key
    for p in Path('.').iterdir():
        if p.suffix in EXT and p.name!='Rivet7-Player.html':keep(p)
    for p in Path('evidence').iterdir():
        if p.suffix in ('.json','.csv','.jpg','.md'):keep(p)
    for p in inputs():keep(p)
    for n in ('bench.json','environment.json'):keep(Path('out/trials',n))
    index=dict(version=VERSION,takes={},edits={})
    for tag in sorted(set(tags)|set(PROOFS)):
        from dispatch import stage
        root=stage(tag)
        manifest=root/'manifest.json'
        doc=load(manifest)
        receipt=load(root/'receipt.json')
        movie=Path('movies','Rivet7-'+tag+'.mp4')
        sig=sha(manifest)
        if (receipt['remote']['signature']!=sig or receipt['remote']['stage']!='complete' or
            sha(movie)!=receipt['remote']['mp4'] or receipt['verified_frames']!=len(doc['timeline'])):
            raise ValueError('Unverified plate '+tag)
        top='archive/'+tag+'/'
        keep(manifest,top+'manifest.json')
        keep(Path('jobs',tag+'.json'),top+'shot.json')
        if doc.get('audio'):
            quality=Path('out/review',tag,'quality.json')
            if load(quality)['sha256']!=sha(movie):raise ValueError('Run screen.py '+tag)
            keep(quality,top+'quality.json')
        entry=dict(mp4=sha(movie),frames=receipt['verified_frames'],signature=sig,inputs={},
                   seconds=receipt['remote']['render_s'],target=doc.get('target','gpu5080'))
        for filename,h in doc['files'].items():
            file=root/filename
            if sha(file)!=h:raise ValueError('Changed shot payload '+tag+' '+filename)
            if filename in LAUNCH:continue
            if filename.endswith('.py'):
                target=filename if sha(filename)==h else keep(file,'archive/imaging/'+h+'.py.txt')
            elif filename.endswith(('.glass','.bed')):
                target=str(Path('out/glazing',doc['glass'],filename))
            else:target='out/trials/'+filename
            if target not in contents or sha(contents[target])!=h:
                raise ValueError('Unmapped dependency '+target)
            entry['inputs'][filename]=target
        index['takes'][tag]=entry
    for name,key in EDITS.items():
        film=Path('movies',name)
        if film.is_file():
            item=load('out/review/'+key+'.json')
            if item['sha256']!=sha(film):raise ValueError('Unverified edit '+name)
            for tag,hashed in zip(item.get('tags',[]),item.get('inputs',[])):
                if tag not in index['takes'] or index['takes'][tag]['mp4']!=hashed:
                    raise ValueError('Missing paired take '+tag)
            if item.get('tag') and index['takes'].get(item['tag'],{}).get('mp4')!=item['source']:
                raise ValueError('Missing insert source')
            index['edits'][name]=item['sha256']
            keep(Path('out/review',key+'.json'),'archive/'+key+'.json')
    contents['archive/takes.json']=json.dumps(index,sort_keys=True,indent=2).encode()
    return contents


def verify(path):
    # Disposable extraction, offline. Never recreate a deployment or touch a working cache.
    with tempfile.TemporaryDirectory(dir='out') as temp,zipfile.ZipFile(path) as z:
        names=z.namelist()
        if len(set(names))!=len(names) or any(not name.startswith('Rivet7/') or '..' in Path(name).parts
             or '\\' in name or '/out/deploy/' in name or name.endswith(('.log','.wav','.exe','.partial')) for name in names):
            raise ValueError('Archive path rejected')
        if z.testzip() is not None:raise ValueError('Archive CRC failure')
        z.extractall(temp)
        wd=(Path(temp)/'Rivet7').resolve()
        sp.run([sys.executable,'-B','offline.py','--movies',str(ROOT/'movies')],cwd=wd,check=True)
        result=sp.run([sys.executable,'-B','check_ops.py'],cwd=wd,text=True,capture_output=True)
        if result.returncode:print(result.stdout[-1500:],result.stderr[-1600:])
        result.check_returncode()
        print(result.stderr[-120:])
        sp.run(['node','check_lab.cjs'],cwd=wd,check=True)
        return len(names)


def bundle(tags,draft):
    selected=files(tags)
    target=DRAFT if draft else FINAL
    if not draft and not ('archive/cascade76/quality.json' in selected and
                          'archive/glass-final.json' in selected and
                          'archive/playback76.json' in selected and
                          'archive/rain76/quality.json' in selected and
                          'archive/wide76/quality.json' in selected and
                          'archive/paneprobe/manifest.json' in selected and
                          'evidence/interface_atlas.jpg' in selected and
                          'archive/pane26.json' in selected and
                          'evidence/window26.json' in selected and
                          'Tempered.md' in selected):
        raise ValueError('Missing conserved film, pane tracking or paired edits, use --draft')
    with tempfile.TemporaryDirectory(dir='out') as temp:
        tmp=Path(temp)/'source.zip'
        with zipfile.ZipFile(tmp,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=5) as z:
            def put(key,body,store=False):
                item=zipfile.ZipInfo('Rivet7/'+key,date_time=(2026,12,19,0,0,0))
                item.external_attr=(0o100755 if key in ('dispatch.py','autodl.py') else 0o100644)<<16
                z.writestr(item,body,compress_type=zipfile.ZIP_STORED if store else zipfile.ZIP_DEFLATED,compresslevel=5)
            records={}
            for key,p in sorted(selected.items()):
                body=p if isinstance(p,bytes) else p.read_bytes()
                if any(s.encode() in body for s in BANNED):raise ValueError('Private path or key: '+key)
                records[key]=hashlib.sha256(body).hexdigest()
                put(key,body,key.endswith(('.glass','.jpg','.detail','.bed','.grid')))
            put('SHA256SUMS.txt',''.join(f'{d}  {key}\n' for key,d in records.items()).encode())
        n=verify(tmp)
        tmp.replace(target)
    print(target,n,target.stat().st_size,sha(target))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tags',nargs='+',default=['high_e','intact_e','splice74e','master76',
          'fullglass74','rime75','slow75','crane75','cascade76','slow76','rain76','wide76']+
          (['spill76'] if Path('out/deploy/spill76/receipt.json').exists() else []))
    parser.add_argument('--draft',action='store_true')
    parser.add_argument('--verify',action='store_true')
    a=parser.parse_args()
    if a.verify:print('files',verify(DRAFT if a.draft else FINAL))
    else:bundle(a.tags,a.draft)
