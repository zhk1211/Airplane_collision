"""Synchronized comparison, 1:1 detail strip. Verified MP4s only. No rendering.
python3 icefilm.py                   # seal the matched 8 s glass comparison
python3 icefilm.py --out glass-final # old single-die vs conserved closed solids
python3 icefilm.py --audit           # no write, check both original cuts
"""
from pathlib import Path
import argparse,csv
import numpy as np
from duel import label, ImageDraw, Image, INK, TEXT, GRID, A, B, PAPER, physical
from post import frames, source, stage, load, sha, atomic, ff
from screen import verify

VIEWS={'WA':(710,22,'上层窗格'), 'PD':(256,245,'机鼻附近'),
       'TG':(573,246,'机背与屋檐'), 'PI':(736,635,'梁脚与地面'),
       'TK':(457,390,'发动机前缘'), 'TC':(700,130,'机身上方')}
VOLUME_VIEWS={**VIEWS,'WA':(555,0,'上层窗格'),'PD':(220,40,'驾驶舱旁'),
              'TK':(355,416,'发动机前缘')}
FIELDS=('width','samples','fps','tracks','timeline','effects','iris','vibration','shutter',
        'exposure','skin','fine_shutter','audio','dust','abrasion')

def volumes(a,b):
    doc=load('evidence/solid_precision.json')
    table=Path('evidence/solid_precision.csv')
    if (doc['measurements_sha']!=sha(table) or doc['frames']!=240 or doc['mode']!='split'
        or not b['glass_style'].get('packing') or a['glass_style'].get('volume')
        or a['glass_style'].get('size')!=1. or a['files']['crystal.py']!=doc['sources']['crystal.py']
        or b['files']['solid.py']!=doc['sources']['solid.py']
        or a['files']['precision.glass']!=b['files']['precision.glass']
        or doc['cache']!=b['files']['precision.glass'] or doc['bed_sha']!=b['files']['precision.bed']):
        raise ValueError('The two meshes must match the independent audit')
    with table.open() as h:rows=list(csv.DictReader(h))
    if [int(r['frame']) for r in rows]!=list(range(90,330)):raise ValueError('Bad audit clock')
    result=[(float(r['previous_m3']),float(r['total_m3']),float(doc['reference_m3']),
             float(r['previous_loose_m3']),float(r['loose_m3'])) for r in rows]
    if max(abs(v[1]/v[2]-1.) for v in result)>1.e-5:raise ValueError('Conservation regression')
    if any(not(0.<=v[j+3]<=v[j]+.000004) for v in result for j in (0,1)):
        raise ValueError('Incorrect loose volume')
    return result


def pair(left,right):
    both=[]
    for tag,group in [(left,'dice_precision' if left=='rime75' else 'aft_precision'), (right,'dice_precision')]:
        p=stage(tag)
        m=load(p/'manifest.json'); q=load('out/review/'+tag+'/quality.json')
        rec=load(p/'receipt.json')['remote']
        if (q['render_signature']!=sha(p/'manifest.json') or q['render_signature']!=rec['signature']
            or q['sha256']!=sha(source(tag)) or q['sha256']!=rec['mp4'] or q['n']!=240):
            raise ValueError('Movie and verified manifest disagree: '+tag)
        if m['glass']!=group or m['files']['precision.glass']!=load('evidence/'+group+'.json')['files']['precision']['sha']:
            raise ValueError('Unexpected glazing cache')
        both.append(m)
    a,b=both
    for k in FIELDS:
        if a[k]!=b[k]: raise ValueError('Unpaired take: '+k)
    for name in ('precision.bin','precision.detail','precision.loads','angles.py','skin.py'):
        if a['files'][name]!=b['files'][name]:raise ValueError('Not the same view or motion: '+name)
    if ([f for k,v,f in b['timeline']]!=list(range(90,330)) or
        {v for k,v,f in b['timeline']}!=set(VIEWS) or not b['glass_style'].get('interlock')):
        raise ValueError('Not the six-angle comparison')
    return b,volumes(a,b) if left=='rime75' else None

def draw(i,view,a,b,count,volume=None):
    page=Image.new('RGB',(1920,1080),PAPER)
    d=ImageDraw.Draw(page)
    x,y,where=(VOLUME_VIEWS if volume else VIEWS)[view]
    label(d,(24,30),'RIVET  7',24,INK,2)
    label(d,(178,30),'玻璃碎掉后去了哪里？' if volume else '同机位玻璃对照',23,INK,1)
    label(d,(466 if volume else 394,31),'同一运动、机位和曝光     /     全场玻璃实体体积，含画外部分' if volume else '相同钢架轨迹、曝光与剪辑     /     声音来自右侧',20,TEXT)
    label(d,(1889,30),f'{view}    F{i+90:03d}   /   {physical(i):.3f} s',23,INK,3,'rm')
    d.line((22,57,1898,57),fill=GRID,width=2)
    for offset,img,tone,key,title,desc in [
        (0,a,A,'A','旧版 · 单粒' if volume else '径向大薄片','一次片等面积边长中位数  203 mm'),
        (960,b,B,'B','新版 · 整簇' if volume else '咬合颗粒簇','代表粒径中位数  12 mm')]:
        page.paste(img.resize((960,540),Image.Resampling.LANCZOS),(offset,110))
        page.paste(img.crop((x,y,x+960,y+364)),(offset,697))
        d.rectangle((offset+24,70,offset+51,97),fill=tone)
        label(d,(offset+38,84),key,20,PAPER,2,'mm')
        label(d,(offset+68,83),title,25,tone,1)
        if volume:
            value=volume[offset//960]
            fraction=min(1.,value/volume[2])
            label(d,(offset+355,84),f'{value*1000:,.1f} L',22,INK,3,'rm')
            label(d,(offset+482,84),f'{fraction*100:6.2f}%',21,tone,3,'rm')
            d.rounded_rectangle((offset+512,78,offset+927,89),5,fill=GRID)
            d.rounded_rectangle((offset+512,78,offset+512+round(415*fraction),89),5,fill=tone)
        else:label(d,(offset+244,84),desc,20,TEXT)
        label(d,(offset+23,673),'1 : 1',20,tone,3)
        label(d,(offset+117,673),where,21,INK,1)
        if volume:
            label(d,(offset+323,673),'已脱框（含落地）',19,TEXT)
            label(d,(offset+670,673),f'{volume[3+offset//960]*1000:,.1f} L',21,tone,3,'rm')
        if offset:
            label(d,(1888,673),f'已起裂窗格  {count:02d} / 40',20,TEXT,0,'rm')
        for dx,dy in ((0,0),(480,0),(0,182),(480,182)):
            u=offset+x//2+dx;v=110+y//2+dy
            d.line((u+(12 if dx==0 else -12),v,u,v,u,v+(12 if dy==0 else -12)),fill=tone,width=2)
    d.line((959,110,959,1061),fill=PAPER,width=3)
    d.rectangle((0,1074,1919,1079),fill=GRID)
    d.rectangle((0,1074,8*i+7,1079),fill=B)
    return page

def main(left,right,out,audit):
    plan,quantities=pair(left,right)
    with np.load('out/glazing/dice_precision/precision.glass') as data:
        count=(data['ticks'][:,None]>=data['birth'][None,:]).sum(axis=1)
    if audit:
        print('Matched',len(count),'frames; first and last broken counts:',count[0],count[-1])
        return
    result=Path('movies','Rivet7-'+out+'.mp4')
    tmp=result.with_suffix('.partial.mp4')
    if result.exists() or tmp.exists():raise FileExistsError(result)
    writer=ff.write_frames(str(tmp),(1920,1080),fps=30,codec='libx264',pix_fmt_out='yuv420p',
        macro_block_size=1,quality=8,output_params=['-preset','veryfast','-movflags','+faststart'],
        audio_path=str(source(right)),audio_codec='copy')
    writer.send(None)
    try:
        for i,(a,b) in enumerate(zip(frames(source(left)),frames(source(right)))):
            writer.send(draw(i,plan['timeline'][i][1],a,b,int(count[i]),
                             quantities[i] if quantities else None).tobytes())
    finally:
        writer.close()
    stats=verify(tmp,240,30,1920,1080)
    stats.update(tags=[left,right],inputs=[sha(source(t)) for t in (left,right)],windows=VIEWS)
    if quantities:stats.update(volume_source=sha('evidence/solid_precision.csv'),final_volumes=quantities[-1][:3],
                               final_loose=quantities[-1][3:],windows=VOLUME_VIEWS)
    tmp.rename(result)
    atomic('out/review/'+out+'.json',stats)
    print(result,stats['sha256'],stats['lufs'])

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--audit',action='store_true')
    p.add_argument('--right')
    p.add_argument('--out',choices=['glass-AB','glass-final'],default='glass-AB')
    args=p.parse_args()
    if args.out=='glass-final':
        main('rime75',args.right or 'cascade76',args.out,args.audit)
    else:main('fullglass74',args.right or 'rime75',args.out,args.audit)
