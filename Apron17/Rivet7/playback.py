"""Conform a C05 teaching film to the verified original insert. No 3-D rendering.
--layout with a scout uses only already decoded frames, no network or new shots.
"""
from pathlib import Path
import math,csv,argparse
import numpy as np
from PIL import Image,ImageDraw
from post import frames,source,stage,ff,load,sha,atomic
from screen import verify
from inspect_track import read
from duel import label,font,PAPER,INK,TEXT,DIM,GRID,A,B
from macro import project
from chronograph import validate,CLOCK,STEM
from facade import Facade

FRAMES=240
CYAN=B
GOLD=A
BLUE=(140,187,255)
PINK=(239,142,151)


from readout import dataset


def movie(tag,layout):
    root=stage(tag)
    doc=load(root/'manifest.json')
    receipt=load(root/'receipt.json')
    if sha(source(tag))!=receipt['remote']['mp4'] or sha(root/'manifest.json')!=receipt['remote']['signature']:
        raise ValueError('Unverified source video')
    if not (doc.get('chronograph') and doc.get('glass') in ('glass_hero','dice_hero') and not doc.get('vibration')):
        raise ValueError('Expected C05 without camera shake')
    if (doc['width'],doc['fps'],doc['samples'])!=(1920,30,24):
        raise ValueError('Not a matched 1080p shot')
    for key in ['macro.py','c05.bin','c05.glass']:
        if doc['files'][key]!=sha({'c05.bin':'out/trials/c05.bin','c05.glass':'out/glazing/'+doc['glass']+'/c05.glass'}.get(key,key)):
            raise ValueError('Projection or motion changed')
    if not layout:
        if not doc['audio'] or [r[2] for r in doc['timeline']]!=list(range(90,330)):
            raise ValueError('Trial frames do not make a film')
    return doc

L,T,W,H=24,90,1440,810
X=1502;R=1888
PALE=(200,216,222)
BG=(9,17,23)
CARD=(21,33,42)


def xaxis(i):return round(162+1274*i/239)

def chart_y(u):return round(1044-u*106)


def canvas(d):
    page=Image.new('RGB',(1920,1080),PAPER)
    pen=ImageDraw.Draw(page)
    label(pen,(26,43),'RIVET  7',25,INK,2)
    pen.line((164,29,164,57),fill=DIM,width=2)
    label(pen,(193,43),'先脱开的是横梁，还是立柱？',30,INK,1)
    label(pen,(661,44),'中柱 C05    /    基准组    /    10 倍慢动作',22,TEXT)
    label(pen,(R,44),'300 Hz   /   30 fps',21,TEXT,3,'rm')
    pen.line((0,82,1920,82),fill=GRID,width=2)
    # Alignment bars share a single colour with the two motion-tracked tags.
    for y,c,no,title,h in [(257,GOLD,'1','横梁端板','初始高度 7.32 m'),(450,CYAN,'2','立柱截面','初始高度 5.84 m')]:
        pen.rounded_rectangle((1486,y,1904,y+179),radius=10,fill=CARD)
        pen.rounded_rectangle((X,y+15,X+33,y+48),radius=5,fill=c)
        label(pen,(X+17,y+32),no,22,BG,2,'mm')
        label(pen,(X+49,y+32),title,25,c,1)
        label(pen,(R,y+32),h,19,TEXT,0,'rm')
    pen.line((X,783,R,783),fill=GRID,width=2)
    label(pen,(X,808),'幕墙玻璃',22,BLUE,1)
    label(pen,(X,846),'已起裂分格',20,TEXT)
    label(pen,(X,884),'空中颗粒簇' if d['diced'] else '飞行碎片',20,TEXT)
    pen.line((1490,917,1900,917),fill=GRID,width=2)
    label(pen,(X,951),'读图',21,PALE,1)
    label(pen,(X,987),'圆环追踪材料位置，非裂纹特效。',20,TEXT)
    label(pen,(X,1023),'D 是损伤量，达到 1 时断开。',20,TEXT)
    label(pen,(L,941),'立柱损伤',21,CYAN,1)
    label(pen,(L,978),'截面  2',19,TEXT)
    for u in (0.,.5,1.):
        y=chart_y(u)
        pen.line((162,y,1436,y),fill=GRID,width=1)
        label(pen,(149,y),f'{u:.1f}',17,TEXT,3,'rm')
    x0=xaxis((d["ticks"][2]-320)/8);x1=xaxis((d["ticks"][3]-320)/8)
    for x,c,text in [(x0,GOLD,'端板脱开'),(x1,CYAN,'柱身断开')]:
        pen.line((x,925,x,1045),fill=c,width=2)
        label(pen,(x+11,1026),text,20,c,1)
    label(pen,(xaxis(239),1061),'930 ms',17,TEXT,3,'rm')
    label(pen,(162,1061),'133 ms',17,TEXT,3)
    # Pale trace is the whole experiment; vivid portion is already observed.
    xy=[(xaxis(j/8.),chart_y(a)) for j,a in enumerate(d['all']['D'])]
    pen.line(xy,fill=(57,98,105),width=3)
    return page,xy


def mark(tile,point,c,tag,side=1,dy=-42):
    """Callout points in the source camera; only the tag moves to avoid edges."""
    x,y=np.rint(point).astype(int)
    if not (21<x<W-21 and 21<y<H-21):return
    pad=25
    a=x+side*111
    if not (pad<a<W-pad):a=x-side*111
    b=max(25,min(H-25,y+dy))
    pen=ImageDraw.Draw(tile)
    direction=np.array([a-x,b-y],float)
    delta=18*direction/np.linalg.norm(direction)
    line=(x+delta[0],y+delta[1],a,b)
    pen.line(line,fill=BG,width=5)
    pen.line(line,fill=c,width=2)
    for radius,width,color in [(19,6,BG),(17,3,c)]:
        pen.ellipse((x-radius,y-radius,x+radius,y+radius),outline=color,width=width)
    pen.rounded_rectangle((a-20,b-20,a+20,b+20),radius=6,fill=c,outline=BG,width=2)
    label(pen,(a,b),tag,23,BG,2,'mm')


def draw(plate,i,view,im,d):
    base,xy=plate
    result=base.copy()
    pen=ImageDraw.Draw(result)
    if im.size!=(1920,1080):raise ValueError('Resized shot')
    pic=im.resize((W,H),Image.Resampling.LANCZOS)
    r=d['probe'][i]
    m=d['metrics']
    f=i+90
    h=d['raw']['a'][i]
    # Clip 42 is the first end of bay 4 / tier 1. Its plate is set
    # 144 mm back from the ideal force node, exactly as in steelpass().
    # Track it on the moving beam, not the still-continuous column.
    tangent=h[750,3:6]-h[750,:3]
    plate_point=h[750,:3]+.144*tangent/np.linalg.norm(tangent)
    beam,top,bot=project(view,f,np.stack([plate_point,h[259,:3],h[258,3:6]]))[:,:2]*[W,H]
    if i<89:mark(pic,beam,GOLD,'1',-1,-57)
    if i>=139 and np.linalg.norm(top-bot)>45:
        mark(pic,bot,CYAN,'2',-1,49)
    mark(pic,top,CYAN,'2',1,-53 if i>=139 else 55)
    result.paste(pic,(L,T))
    label(pen,(1190,43),f'C{f:03d}  /  329',22,INK,3)
    label(pen,(X,124),'仿真时间',21,TEXT)
    label(pen,(R,126),f"{r['time_s']*1000:7.2f} ms",31,INK,3,'rm')
    a,g,b,c=d['events']
    if i<a:action='机头接近钢架'
    elif i<g:action='机头接触立柱'
    elif i<b:action='玻璃从局部开始破裂'
    elif i<94:action='端板已脱开，立柱仍相连'
    elif i<c:action='立柱在横梁下方继续弯曲'
    elif i<159:action='柱身达到断裂阈值'
    else:action='同一截面分为两个自由端'
    label(pen,(X,199),action,26,INK,1)
    def row(y,what,value,color=INK):
        label(pen,(X,y),what,20,TEXT)
        label(pen,(R,y),value,24,color,3,'rm')
    if i<b:row(333,'当前端板力',f"{r['clip42_force_N']/1000:.1f} kN",GOLD)
    else:row(333,'脱开时刻',f"{m['clip42']['time_s']*1000:.2f} ms",GOLD)
    row(372,'同高柱身损伤 D',f"{r['clip42_host_damage']:.3f}")
    label(pen,(X,411),'仍在传力' if i<b else '端板已脱开',20,INK,1)
    label(pen,(R,410),'42 号连接',19,TEXT,0,'rm')
    row(525,'当前损伤 D',f"{r['D']:.3f}",CYAN)
    if i<c:row(564,'累计塑性位移',f"{1000*r['plastic_opening_m']:.1f} mm")
    else:row(564,'断口中心距',f"{r['gap_m']*1000:.1f} mm" if r['gap_m']<1 else f"{r['gap_m']:.3f} m")
    pen.rounded_rectangle((X,595,R,606),radius=5,fill=GRID)
    if r['D']>.001:pen.rounded_rectangle((X,595,X+round((R-X)*float(r['D'])),606),radius=5,fill=CYAN)
    if i<b:
        label(pen,(X,677),'端板固定在这根立柱上。',22,INK)
        label(pen,(X,720),'相隔约 1.48 m，分别判定失效。',21,TEXT)
    elif i<c:
        label(pen,(X,665),'端板松脱后',20,TEXT)
        label(pen,(X,713),f"+{1000*(r['time_s']-m['clip42']['time_s']):.1f} ms",37,GOLD,3)
        label(pen,(X,759),'松脱时，下方截面 D = 0.258。',19,TEXT)
    else:
        label(pen,(X,665),'柱身比端板晚断开',20,TEXT)
        label(pen,(X,713),f"{m['interval_ms']:.1f} ms",37,CYAN,3)
        label(pen,(X,759),'断在两层横梁之间。',20,INK)
    row(846,'',f"{d['glass'][i][0]} / 40",BLUE)
    row(884,'',f"{d['glass'][i][1]:,}",BLUE)
    if i:pen.line(xy[:8*i+1],fill=CYAN,width=4)
    x,y=xy[8*i]
    pen.line((x,925,x,1045),fill=TEXT,width=1)
    pen.ellipse((x-7,y-7,x+7,y+7),fill=CYAN,outline=BG,width=2)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tag')
    parser.add_argument('--out',choices=['C05-analysis','C05-solid'],help='Preserve older teaching inserts')
    parser.add_argument('--layout',metavar='LENS',help='Only inspect matching sample frames')
    args=parser.parse_args()
    where=Path('out/review',args.tag)
    where.mkdir(exist_ok=True,parents=True)
    doc=movie(args.tag,args.layout)
    solid=bool(doc.get('glass_style',{}).get('packing'))
    name='C05-solid' if solid else 'C05-analysis'
    if args.out and args.out!=name:raise ValueError('This profile does not match the reconstruction')
    dest=Path('movies','Rivet7-'+name+'.mp4')
    report_file='out/review/'+('playback76' if solid else 'playback')+'.json'
    if solid:
        rec=load('evidence/solid_c05.json')
        if (rec['frames']!=240 or doc['files']['c05.bed']!=rec['bed_sha']
            or doc['files']['c05.glass']!=rec['cache']
            or rec['sources']['solid.py']!=doc['files']['solid.py']):
            raise ValueError('No volume record for this insert')
    d=dataset(doc['glass']);base=canvas(d)
    if args.layout:
        if not any(k==args.layout for _,k,_ in doc['timeline']):raise ValueError('Missing lens')
        for src,(_,key,f) in zip(frames(source(args.tag)),doc['timeline']):
            if key!=args.layout or f not in (90,119,132,148,174,212,225,249,317):continue
            img=draw(base,f-90,key,src,d)
            img.save(where/f'caption-{key}-{f}.jpg',quality=93)
        return
    tmp=dest.with_suffix('.partial.mp4')
    if dest.exists() or tmp.exists() or Path(report_file).exists():raise FileExistsError('Keep previous conform')
    writer=ff.write_frames(str(tmp),(1920,1080),fps=30,codec='libx264',pix_fmt_out='yuv420p',
              macro_block_size=1,quality=8,output_params=['-preset','veryfast','-movflags','+faststart'],
              audio_path=str(source(args.tag)),audio_codec='copy')
    writer.send(None)
    try:
        for i,(src,(_,key,f)) in enumerate(zip(frames(source(args.tag)),doc['timeline'])):
            img=draw(base,i,key,src,d)
            writer.send(img.tobytes())
    finally:writer.close()
    report=verify(tmp,240,30,1920,1080)
    report.update(tag=args.tag,source=sha(source(args.tag)),substeps=d['ticks'],indices=d['events'],
                  film_timeline='C090-C329',clock=CLOCK)
    tmp.rename(dest)
    atomic(report_file,report)
    print(dest,report)


if __name__=='__main__':main()
