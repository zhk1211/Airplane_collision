"""Measure and display old vs corrected normals on matched, decoded MP4s.
Neither solver nor renderer is run. Existing frames only; no image enhancement.
"""
from pathlib import Path
import numpy as np
from post import source,frames,stage,load,sha,atomic,Image,ImageDraw
from duel import label,A,B,INK,DIM,PAPER,TEXT

TAGS=['glassproof74','flat74']
SELECT=[('WA',90),('PC',102),('PD',125),('PH',180)]
TARGET=Path('evidence/plate_pair.jpg')

def get(tag):
    root=stage(tag)
    doc=load(root/'manifest.json')
    receipt=load(root/'receipt.json')
    if (sha(source(tag))!=receipt['remote']['mp4'] or
        sha(root/'manifest.json')!=receipt['remote']['signature'] or
        doc['audio'] or doc['fps']!=30 or list(doc['tracks'])!=['precision']):
        raise ValueError('Not a matched glass test')
    picked={}
    for image,(_,angle,f) in zip(frames(source(tag)),doc['timeline']):
        if (angle,f) in SELECT:picked[(angle,f)]=image
    if len(picked)!=len(SELECT):raise ValueError('Missing proof frames')
    props={k:v for k,v in doc.items() if k not in ('shots','tag','timeline','files','glass')}
    props['code']={k:v for k,v in doc['files'].items() if k not in ('facade.py','precision.glass')}
    return props,picked


if __name__=='__main__':
    c=Image.new('RGB',(1696,2048),PAPER)
    pen=ImageDraw.Draw(c)
    label(pen,(26,47),'幕墙成像  /  相同机位与钢架',30,INK,1)
    label(pen,(1670,47),'RIVET  7     /     1080p     24 spp',23,TEXT,3,'rm')
    settings=None
    changes=load('evidence/aft_profile.json')
    if max(t[1] for t in SELECT)>=changes['first_changed_F']:
        raise ValueError('Different plate motion in this exposure')
    results=[]
    for j,key in enumerate(TAGS):
        h,pairs=get(key)
        if settings is not None and h!=settings:raise ValueError('Trial varies more than the shader')
        settings=h
        x=24+j*832
        label(pen,(x,107),('A   面和窄边共享法线，产生弧面反光','B   分离正面与断边，薄板反射只在入射面结算')[j],25,(A,B)[j],1)
        for i,k in enumerate(SELECT):
            y=144+475*i
            copy=pairs[k].resize((816,459),Image.Resampling.LANCZOS)
            c.paste(copy,(x,y))
            pen.rounded_rectangle((x+10,y+10,x+160,y+50),radius=4,fill=PAPER)
            label(pen,(x+26,y+30),f'{k[0]}   F{k[1]:03d}',21,INK,3)
            pix=np.asarray(pairs[k].convert('L'),dtype=np.float32)
            results.append(dict(tag=key,view=k[0],frame=k[1],mean=float(pix.mean()),
                     bright_area=float((pix>=220).mean()),p99=float(np.percentile(pix,99))))
    c.save(TARGET,quality=95,subsampling=0)
    atomic('evidence/plate_pair.json',dict(inputs={k:sha(source(k)) for k in TAGS},result=results))
    print(TARGET,results)
