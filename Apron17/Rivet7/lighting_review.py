"""Review two contact-ledger color tests (completed MP4s, never Cycles)."""
from post import source,frames,stage,load,sha,atomic,Image,ImageDraw,np
from duel import label,A,B,INK,DIM,PAPER,TEXT

def extract(tag,which):
    root=stage(tag)
    doc=load(root/'manifest.json')
    receipt=load(root/'receipt.json')
    if sha(source(tag))!=receipt['remote']['mp4'] or sha(root/'manifest.json')!=receipt['remote']['signature']:
        raise ValueError('Mismatched take')
    selected={}
    for image,(_,k,f) in zip(frames(source(tag)),doc['timeline']):
        if (k,f) in which:selected[(k,f)]=image
    if len(selected)!=len(which):raise ValueError('Missing reference exposures')
    payload={k:v for k,v in doc.items() if k not in ('files','tag','timeline','shots')}
    payload['files']={k:v for k,v in doc['files'].items() if k!='facade.py'}
    return payload,selected


def highlights(img):
    rgb=np.asarray(img).astype('f')
    red,g,b=np.moveaxis(rgb,2,0)
    # This is a color diagnostic, NOT the number of visible sparks.
    hot=(red>218)&(g>75)&(g<195)&(b<96)&(red-g>48)
    return int(np.sum(hot))


def compare():
    which=[('PC',90),('PD',125),('PH',180),('WE',252)]
    c=Image.new('RGB',(1696,2048),PAPER)
    pen=ImageDraw.Draw(c)
    label(pen,(26,47),'把补光灯移出玻璃反射',30,INK,1)
    label(pen,(1670,47),'RIVET  7     /     1080p     24 spp',23,TEXT,3,'rm')
    settings=None;rows=[]
    for j,key in enumerate(['brush74','flag74']):
        h,pairs=extract(key,which)
        if settings is not None and h!=settings:raise ValueError('Not a matched lighting test')
        settings=h
        x=24+j*832
        label(pen,(x,107),('A   圆形补光灯参与玻璃反射','B   只排除大面积补光，保留真实灯具和环境')[j],25,(A,B)[j],1)
        for i,k in enumerate(which):
            y=144+475*i
            copy=pairs[k].resize((816,459),Image.Resampling.LANCZOS)
            c.paste(copy,(x,y))
            pen.rounded_rectangle((x+10,y+10,x+160,y+50),radius=4,fill=PAPER)
            label(pen,(x+26,y+30),f'{k[0]}   F{k[1]:03d}',21,INK,3)
            pix=np.asarray(pairs[k].convert('L'),dtype=np.float32)
            rows.append(dict(tag=key,view=k[0],frame=k[1],mean=float(pix.mean()),
                     bright_area=float((pix>=220).mean()),p99=float(np.percentile(pix,99)),warm=highlights(pairs[k])))
    c.save('evidence/lighting_pair.jpg',quality=95,subsampling=0)
    atomic('evidence/lighting_pair.json',dict(inputs={k:sha(source(k)) for k in ('brush74','flag74')},result=rows))
    print(rows)


if __name__=='__main__':compare()
