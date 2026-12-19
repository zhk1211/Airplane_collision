"""Build and verify a portable local screening room without any network calls.
python3 -B screening.py --preview   # preflight subset; out/review/ only
python3 -B screening.py             # publish HTML and a separate, media-only ZIP
python3 -B screening.py --verify    # check every member and source hash
Not a deployment bundle. Includes only verified, original films; no reference media.
"""
import csv,hashlib,json,zipfile,tempfile,subprocess as sp,argparse,os
from pathlib import Path
from offline import ROOT,sha,load,aperture,optical,conform_receipt

os.chdir(ROOT)
# key, clock group, metadata name, category, title, caption
CLIPS=[
 ('impact76','F','impact76','01 / 成片','碰撞剪辑','机鼻顶入后看横梁端板和贯通立柱，再看同侧的碎玻璃、接地和发动机。切镜不改变仿真时间。'),
 ('follow76','RA','follow76','02 / 近景','碎玻璃跟拍','看机身侧面条纹如何被碎玻璃打断。空中片段采用有限折射，前后在相同曝光之间过渡，落地保留更明亮的版本。'),
 ('wide76','F','','03 / 连续','全景一镜','全程不切镜，先观察结构如何局部失稳，再看碎片落向地面。相机随动作升高。'),
 ('glass-final','F','glass-final','04 / 对比','旧版与修正','左：每簇只画一粒。右：按完整区域划分实体。两边钢架、玻璃载体、摄影机和时钟一致；材质也有差别。'),
 ('pane26','RA','pane26','05 / 量测','一格玻璃的去向','看青框标出的第 26 号窗。最初 83.52 L，破碎后总量不变。画内数量会随视角和下落变化。'),
 ('rain76','RA','','06 / 对照','近景原材质','连续跟拍，几何体积已修正。与 02 采用相同的镜头和运动，但没有使用新折射片段。'),
 ('cascade76','F','','07 / 多机位','六机位原剪','保留俯视结构变化的屋檐镜头。与 04 的右侧为同一部原始影片。'),
 ('C05-solid','C','playback76','08 / 慢动作','端板与柱身','另一组基准轨迹。C148 端板先脱开，C225 柱身才断裂。300 Hz 采样，30 fps 源片已是十倍慢放。'),
 ('slow76','C','','09 / 无标注','十倍慢放','同一高速采样窗口，不插帧。与 08 共享 C 时钟，不与前七条的 F 帧号直接换算。'),
 ('connections-ABC','S','triptych','10 / 反例','三种钢架','固定机位。左：柱身不断；中：连接失效同时切柱；右：允许柱身按材料损伤独立断裂。此处不计算玻璃。')]
BASE=Path('Rivet7-Player.html')
TARGET=Path('Rivet7-films.zip')
EXTRA=['Rivet7-Lab.html','evidence/window26.jpg','evidence/interface.jpg']
def movie(key):return Path('movies','Rivet7-'+key+'.mp4')

def build(draft=False):
    optical()
    _,area,rows,_=aperture()
    with open('evidence/solid_precision.csv') as f:allrows=list(csv.DictReader(f))
    if (len(allrows)!=240 or sha('evidence/solid_precision.csv')!=load('evidence/solid_precision.json')['measurements_sha']):
        raise ValueError('Missing volume evidence')
    second=[[float(s['total_l']),float(r['prior_l']),float(s['free_l']),float(s['resting_l'])] for r,s in zip(area,rows)]
    full=[[float(s[t]) for t in ('total_m3','previous_m3','free_m3','asleep_m3')] for s in allrows]
    clips=[]
    for key,group,ed,cat,name,description in CLIPS:
        if draft and key in ('impact76','follow76'):continue
        path=movie(key)
        meta=load(Path('out/review',ed+'.json' if ed else key+'/quality.json'))
        if not (meta['n']==240 and meta['fps']==30 and meta['width']==1920 and meta['height']==1080
                and meta['sha256']==sha(path) and not meta['silent_chunks'] and meta['peak']<=0):
            raise ValueError('Unverified film: '+key)
        if key in ('impact76','follow76'):
            p={t:load('out/deploy/'+t+'/manifest.json') for t in meta['tags']}
            r={t:load('out/deploy/'+t+'/receipt.json')['remote'] for t in meta['tags']}
            conform_receipt(meta,p,r,key)
        clips.append(dict(key=key,path=path.as_posix(),group=group,category=cat,title=name,
                        text=description,sha256=meta['sha256']))
    db=dict(clips=clips,pane=second,all=full)
    src=Path('screening.template.html').read_text(encoding='utf8')
    page=src.replace('%%DATA%%',json.dumps(db,ensure_ascii=False,separators=(',',':')))
    if any(token in page for token in ('%%DATA%%','http://','https://','/Users/','file://')):
        raise ValueError('Non-portable page')
    result=Path('out/review/screening-preview.html') if draft else BASE
    if draft:page=page.replace('<head>','<head><base href="../../">',1)
    temp=result.with_suffix('.new')
    temp.write_text(page,encoding='utf8')
    sp.run(['node','check_screening.cjs',str(temp)],check=True)
    temp.replace(result);print(result,len(clips),'films')
    return result

def files():
    return [str(BASE),*EXTRA,*[movie(e[0]).as_posix() for e in CLIPS]]

def verify(path):
    with zipfile.ZipFile(path) as z:
        if z.namelist()!=['Rivet7/'+f for f in files()]+['Rivet7/SHA256SUMS.txt']:
            raise ValueError('Unexpected film media')
        stamps=z.read('Rivet7/SHA256SUMS.txt').decode().splitlines()
        if len(stamps)!=len(files()):raise ValueError('Wrong receipt count')
        for name,line in zip(files(),stamps):
            h=hashlib.sha256()
            with z.open('Rivet7/'+name) as stream:
                for chunk in iter(lambda:stream.read(1048576),b''):h.update(chunk)
            if line!=h.hexdigest()+'  '+name or h.hexdigest()!=sha(name):
                raise ValueError('Damaged movie package: '+name)
    print(len(files()),'validated entries',path.stat().st_size,sha(path))

def publish():
    build()
    with tempfile.TemporaryDirectory(dir='out') as folder:
        tmp=Path(folder)/'films.zip'
        with zipfile.ZipFile(tmp,'w') as z:
            sums=[]
            for f in files():
                entry=zipfile.ZipInfo('Rivet7/'+f,date_time=(2026,12,19,0,0,0))
                entry.external_attr=0o100644<<16
                data=Path(f).read_bytes()
                z.writestr(entry,data,compress_type=zipfile.ZIP_DEFLATED if f.endswith('.html') else zipfile.ZIP_STORED)
                sums.append(hashlib.sha256(data).hexdigest()+'  '+f)
            z.writestr(zipfile.ZipInfo('Rivet7/SHA256SUMS.txt',date_time=(2026,12,19,0,0,0)),'\n'.join(sums)+'\n')
        verify(tmp);tmp.replace(TARGET)
    print(TARGET)
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--verify',action='store_true')
    group.add_argument('--preview',action='store_true')
    a=parser.parse_args()
    if a.preview:build(True)
    elif a.verify:verify(TARGET)
    else:publish()
