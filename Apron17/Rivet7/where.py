"""Track one physical window in the locked RA shot, from an existing MP4.
python3 where.py --layout       # captions using 13 sparse lens proof frames
python3 where.py                # a verified cut with actual 7.6b observations
No 3-D rendering; run pane_volume.py RA first. One source, one soundtrack.
"""
from pathlib import Path
import csv,argparse
import numpy as np
from duel import Image,ImageDraw,label,PAPER,INK,TEXT,GRID,A,B
from kit import load,atomic,sha
from post import frames,stage,source,ff
from screen import verify
from pane_volume import STATES,ONE

COLORS=((161,188,221),(177,157,237),A,B)
LABELS=('完整窗格','已裂、仍挂在框内','脱框后仍在运动','在地面静止')
TAG='rain76'
NAME='Rivet7-pane26.mp4'
OUT=Path('out/review')
CROP=(24,80,1408,792)
TRACE=(1460,133,432,243)
INK2=(207,220,227)

def read():
    base=Path('evidence/trace_RA')
    doc=load(base.with_suffix('.json'))
    table=base.with_suffix('.csv')
    temp=OUT/'trace_RA.npz'
    if (doc['panel']!=26 or doc['frames']!=240 or sha(table)!=doc['measurements_sha'] or
       doc['peak_abs_error_l']>.001 or doc['samples_sha']!=sha(temp) or
       any(sha(k)!=h for k,h in doc['sources'].items()) or
       doc['geometry']!=sha('evidence/slab_precision.json')):raise ValueError('Unverified trace')
    with np.load(temp,allow_pickle=False) as d:samples,offsets,rings=d['samples'],d['offsets'],d['outlines']
    with table.open() as h:rows=[{k:float(v) for k,v in r.items()} for r in csv.DictReader(h)]
    if (len(rows)!=240 or len(offsets)!=241 or offsets[-1]!=len(samples) or
       [int(r['frame']) for r in rows]!=list(range(90,330))):raise ValueError('Wrong clock')
    for i,row in enumerate(rows):
        s=samples[offsets[i]:offsets[i+1]]
        if (abs(float(s[:,3].sum(dtype='d'))*1000-row['center_in_frame_l'])>.001
           or abs(sum(row[k+'_l'] for k in STATES)-row['total_l'])>.00001
           or abs(row['total_l']-ONE*1000)>.001):raise ValueError('Bad volume record')
    return doc,rows,samples,offsets,rings

def match(tag,doc,layout):
    manifest=stage(tag)/'manifest.json'
    m=load(manifest)
    rec=load(stage(tag)/'receipt.json')
    if (rec['remote']['mp4']!=sha(source(tag)) or rec['remote']['signature']!=sha(manifest) or
        m.get('vibration') or m['files']['angles.py']!=sha('angles.py') or
        m['files']['precision.glass']!=doc['glass'] or m['files']['precision.bed']!=doc['bed']
        or m['files']['precision.bin']!=sha('out/trials/precision.bin') or
        m['fps']!=30 or m['width']!=1920):raise ValueError('Video and trace do not match')
    if not layout:
        q=load(OUT/tag/'quality.json')
        if (not m['audio'] or m['timeline']!=[['precision','RA',i] for i in range(90,330)]
           or m['glass_style'].get('rings')!=2 or m['files']['slab.py']!=sha('slab.py')
           or q['n']!=240 or q['sha256']!=rec['remote']['mp4']):raise ValueError('Unverified production take')
    return m

def xy(uv,shape):
    x,y,w,h=shape
    return [(x+float(u*w),y+float(v*h)) for u,v,*_ in uv]

def dots(s,ring):
    _,_,w,h=TRACE
    base=(7,16,23)
    a=Image.new('RGB',(w,h),base)
    pen=ImageDraw.Draw(a)
    for u in range(1,4):pen.line((u*w//4,0,u*w//4,h),fill=(24,40,50))
    for v in range(1,3):pen.line((0,v*h//3,w,v*h//3),fill=(24,40,50))
    if ring[:,2].min()>0:
        pen.polygon(xy(ring,(0,0,w,h)),fill=(62,89,118),outline=COLORS[0],width=2)
    elif len(s):
        # Splat projected prism centroids with volume as the quadrature
        # weight. No depth test: glass behind steel remains in the scope.
        x=np.minimum(w-1,(s[:,0]*w).astype('i'))
        y=np.minimum(h-1,(s[:,1]*h).astype('i'))
        mass=np.zeros((h,w,4),'f')
        np.add.at(mass,(y,x,s[:,2].astype('i')),s[:,3]*1.e6)
        mass=np.pad(mass,((1,1),(1,1),(0,0)))
        k=mass[1:-1,1:-1]*.34
        for i in range(3):
            for j in range(3):
                k+=mass[i:i+h,j:j+w]*(.13 if i==1 or j==1 else .065)
        val=k.sum(-1,keepdims=True)
        c=(k[:,:,:,None]*np.array(COLORS)[None,None,:,:]).sum(2)/np.maximum(val,.00001)
        fade=1-np.exp(-val*.23)
        a=Image.fromarray((c*fade+np.asarray(a)*(1-fade)).astype('u1'))
    ImageDraw.Draw(a).rectangle((0,0,w-1,h-1),outline=GRID,width=1)
    return a

def stage_note(f):
    if f<113:return '只跟踪框出的这一格'
    if f<124:return '先出现裂纹，边缘仍有牵连'
    if f<154:return '玻璃从局部开始脱框'
    if f<203:return '整格已离框，碎块正在下落'
    if f<227:return '一部分落稳，其余还在运动'
    if f<248:return '超过一半的玻璃已落稳'
    if f<275:return '镜头转向发动机，玻璃仍在地面'
    return '部分碎粒再次移动，贴地滑行'

def backdrop(rows):
    page=Image.new('RGB',(1920,1080),PAPER)
    d=ImageDraw.Draw(page)
    label(d,(24,36),'RIVET  7',25,INK,2)
    d.line((156,21,156,49),fill=GRID,width=2)
    label(d,(182,36),'一格玻璃的去向',26,INK,1)
    label(d,(420,36),'26 号窗   /   第 6 跨 · 第 2 层       2.752 × 3.372 m     厚 9 mm',21,TEXT)
    d.line((24,66,1896,66),fill=GRID,width=2)
    label(d,(1460,102),'26 号窗投影',24,INK,1)
    label(d,(1892,104),'同一机位 · 不判断遮挡',18,TEXT,0,'rm')
    label(d,(1460,408),'质心投到画内的玻璃',20,TEXT)
    d.line((1460,444,1892,444),fill=GRID,width=2)
    label(d,(1460,481),'整格玻璃实体体积',22,INK,1)
    for j,(name,color) in enumerate(zip(LABELS,COLORS)):
        y=558+j*54
        d.rounded_rectangle((1460,y-7,1475,y+8),2,fill=color)
        label(d,(1490,y),name,21,INK2)
    d.line((1460,759,1892,759),fill=GRID,width=2)
    label(d,(1460,798),'整体质心高度',20,TEXT)
    label(d,(1460,850),'闭合几何体数量',20,TEXT)
    label(d,(24,909),'实体体积分布',21,INK,1)
    label(d,(1431,909),'播放时间   /   秒',19,TEXT,0,'rm')
    x0,x1=24,1431
    y0,y1=944,1034
    a=np.array([[r[k+'_l'] for k in STATES] for r in rows])
    levels=np.cumsum(a/a.sum(1,keepdims=True),axis=1)
    levels[:,-1]=1.
    # Distinct stacks, even on a rapid change of topology.
    for x in range(x0,x1+1):
        k=min(239.,(x-x0)/(x1-x0)*240)
        i=int(k)
        q=(1-(k-i))*levels[i]+(k-i)*levels[min(i+1,239)]
        y=y0
        for c,v in zip(COLORS,q):
            end=round(y0+v*(y1-y0))
            if end>y:d.line((x,y,x,end-1),fill=tuple(round(z*.78) for z in c))
            y=end
    for sec in range(9):
        x=x0+round((x1-x0)*sec/8)
        d.line((x,y1+2,x,y1+7),fill=TEXT,width=1)
        label(d,(x,1058),str(sec),17,TEXT,3,'mm')
    label(d,(1460,909),'怎样读图',20,INK,1)
    label(d,(1460,953),'投影只画这一格的碎粒质心。',19,TEXT)
    label(d,(1460,990),'左侧画面还包含其他窗格和扬尘。',19,TEXT)
    label(d,(1460,1027),'镜头移开，体积统计仍保留画外碎粒。',19,TEXT)
    return page

def draw(frame,i,base,data):
    doc,rows,pts,offs,ring=data
    r=rows[i];f=i+90
    page=base.copy()
    x,y,w,h=CROP
    page.paste(frame.resize((w,h),Image.Resampling.LANCZOS),(x,y))
    d=ImageDraw.Draw(page)
    if ring[i,:,2].min()>0:
        p=xy(ring[i],CROP)
        d.line(p+[p[0]],fill=COLORS[0],width=3,joint='curve')
        a,b=p[2]
        d.rounded_rectangle((a+6,b+8,a+130,b+48),4,fill=PAPER)
        label(d,(a+18,b+28),'26 号窗',21,INK,1)
    page.paste(dots(pts[offs[i]:offs[i+1]],ring[i]),TRACE[:2])
    label(d,(1891,36),f"RA    F{f:03d}     /     仿真时间  {r['time_s']:.3f} s",21,TEXT,0,'rm')
    def value(y,text,color,size=25):
        label(d,(1892,y),text,size,color,3,'rm')
    value(408,f"{r['center_in_frame_l']:.2f} L",INK,23)
    value(482,f"{r['total_l']:.2f} L",INK,33)
    total=0.
    for j,(s,c) in enumerate(zip(STATES,COLORS)):
        v=r[s+'_l']
        value(558+j*54,f"{v:.2f} L",c)
        q=total+v/r['total_l']*432.
        if round(q)>round(total):d.rectangle((1460+round(total),516,1459+round(q),523),fill=c)
        total=q
    value(798,f"{r['centroid_z_m']:.3f} m",INK,24)
    value(850,f"{int(r['prisms']):,}",INK,24)
    label(d,(223,909),stage_note(f),22,INK2,1)
    xx=24+round(1407*i/240)
    d.line((xx,937,xx,1039),fill=PAPER,width=6)
    d.line((xx,937,xx,1039),fill=INK,width=3)
    d.polygon([(xx-7,934),(xx+7,934),(xx,942)],fill=INK)
    return page

def main(layout):
    data=read();base=backdrop(data[1])
    tag='rails76' if layout else TAG
    cfg=match(tag,data[0],layout)
    src=source(tag)
    if layout:
        for img,(_,key,f) in zip(frames(src),cfg['timeline']):
            if key=='RA':draw(img,f-90,base,data).save(OUT/('layout26-%d.jpg'%f),quality=95)
        print('Caption proof written to out/review/layout26-*.jpg')
        return
    dest=Path('movies',NAME)
    tmp=dest.with_suffix('.partial.mp4')
    out=OUT/'pane26.json'
    if any(p.exists() for p in (dest,tmp,out)):raise FileExistsError('Previous conform')
    writer=ff.write_frames(str(tmp),(1920,1080),fps=30,codec='libx264',pix_fmt_out='yuv420p',
        macro_block_size=1,quality=8,output_params=['-preset','veryfast','-movflags','+faststart'],
        audio_path=str(src),audio_codec='copy')
    writer.send(None)
    try:
        for i,im in enumerate(frames(src)):writer.send(draw(im,i,base,data).tobytes())
    finally:writer.close()
    stats=verify(tmp,240,30,1920,1080)
    stats.update(tag=tag,source=sha(src),trace=sha('evidence/trace_RA.json'),panel=26,script=sha('where.py'))
    tmp.rename(dest)
    atomic(out,stats)
    print(dest,stats)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--layout',action='store_true')
    main(p.parse_args().layout)
