"""A/B sheets made solely from two existing verified proof movies. Common
exposure index, lens and steel trajectory. No optical resizing within a pair.
"""
import argparse
from pathlib import Path
from duel import label,ImageDraw,Image,INK,TEXT,A,B,GRID,PAPER
from post import frames,source,stage,load,sha,atomic
import numpy as np

PICKS=[('WA',102,(740,30,1580,435),'框内起裂'),
       ('PD',125,(276,266,1116,671),'机鼻与端板'),
       ('TK',254,(445,281,1285,686),'发动机进气口')]


SOLID=[('WA',107,(578,0,1418,405),'上层窗格：碎块成团离框'),
       ('PD',125,(220,40,1060,445),'驾驶舱旁：沿机鼻分流'),
       ('TK',254,(365,416,1205,821),'发动机前：向地面落下')]


def get(tag,selected):
    root=stage(tag)
    plan=load(root/'manifest.json');rec=load(root/'receipt.json')
    if (sha(root/'manifest.json')!=rec['remote']['signature'] or
        rec['remote']['mp4']!=sha(source(tag)) or rec['verified_frames']!=len(plan['timeline'])):
        raise ValueError('Mismatched proof')
    picks={(angle,f):crop for angle,f,crop,_ in selected}
    out={}
    for img,(track,angle,f) in zip(frames(source(tag)),plan['timeline']):
        if (angle,f) in picks:out[angle,f]=img.crop(picks[angle,f])
    if set(picks)!=set(out):raise ValueError('Missing camera/time pair')
    return out,plan,rec['remote']['mp4']


def figure(left,right,name):
    solid=left=='rime75'
    selected=SOLID if solid else PICKS
    l,a,h1=get(left,selected)
    r,b,h2=get(right,selected)
    if solid:
        if (a['files']['precision.glass']!=b['files']['precision.glass']
            or b['glass_style'].get('volume')!='split'):raise ValueError('Mismatched glass')
    elif a['timeline']!=b['timeline']:raise ValueError('Mismatched proof')
    for k in ('tracks','width','samples','fps','shutter','fine_shutter','iris','exposure','vibration'):
        if a.get(k)!=b.get(k):raise ValueError('Not a pair: '+k)
    if a['files']['angles.py']!=b['files']['angles.py'] or not b['glass_style'].get('interlock'):raise ValueError('Unknown lighting')
    w,h=840,405
    page=Image.new('RGB',(2*w+60,3*(h+60)+116),PAPER)
    pen=ImageDraw.Draw(page)
    label(pen,(24,38),'RIVET  7',26,INK,2)
    label(pen,(190,38),'玻璃破碎    /    同一钢架轨迹，同一机位和时刻',27,INK,1)
    label(pen,(page.width-22,38),'1080p    /    24 spp    /    1 : 1',20,TEXT,3,'rm')
    pen.line((24,74,page.width-24,74),fill=GRID,width=2)
    label(pen,(24,110),'A     旧版    /    每簇只画一粒' if solid else 'A     径向大薄片    /    一次片等面积边长中位数 203 mm',25,A,1)
    label(pen,(876,110),'B     新版    /    保留整簇体积，再分成小粒' if solid else 'B     咬合颗粒簇    /    代表粒径中位数 12 mm',25,B,1)
    for j,(angle,f,crop,text) in enumerate(selected):
        y=146+j*(h+53)
        page.paste(l[angle,f],(24,y));page.paste(r[angle,f],(876,y))
        label(pen,(24,y+h+24),angle+'   F'+str(f),19,TEXT,3)
        label(pen,(177,y+h+23),text,20,INK)
    if not name.replace('_','').isalnum():raise ValueError('Bad output name')
    where=Path('evidence',name+'.jpg')
    if where.exists() or where.with_suffix('.json').exists():raise FileExistsError(where)
    page.save(where,quality=97,subsampling=0)
    atomic(where.with_suffix('.json'),dict(left=left,right=right,movies=[h1,h2],picks=selected,sha=sha(where)))
    print(where)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('right')
    p.add_argument('--left',default='crystalbase')
    p.add_argument('--name',default='ice_pair')
    a=p.parse_args()
    figure(a.left,a.right,a.name)
