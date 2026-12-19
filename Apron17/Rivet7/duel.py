"""Conform a paired E-shot experiment from two verified 8 s MP4s.
No 3-D rendering; layout at 1920x1080, matched frame index. Right track audio.
"""
from pathlib import Path
import numpy as np
from functools import lru_cache
import argparse, csv
from PIL import Image,ImageFont,ImageDraw
from post import frames,source,stage,ff,load,sha,atomic,loud
from inspect_track import read

LEFT='intact_e'
RIGHT='high_e'
PAPER=(14,23,30)
INK=(230,235,232)
TEXT=(153,175,186)
DIM=(87,112,124)
GRID=(39,57,67)
A=(247,180,90)
B=(98,214,209)
TAG=("intact","hero")
STYLES=(
    ("/System/Library/Fonts/Hiragino Sans GB.ttc",0),
    ("/System/Library/Fonts/STHeiti Medium.ttc",1),
    ("/System/Library/Fonts/Supplemental/Arial Bold.ttf",0),
    ("/System/Library/Fonts/Menlo.ttc",0))
@lru_cache(None)
def font(size,f=0):
    name,index=STYLES[f]
    return ImageFont.truetype(name,size,index=index)

def label(d,xy,string,size=22,color=INK,f=0,anchor="lm"):
    d.text(xy,string,font=font(size,f),fill=color,anchor=anchor)

def values():
    data=[]
    for track in TAG:
        prefix='out/trials/'+track
        if sha(prefix+'.bin')!=load(prefix+'.complete')['sha']['.bin']:
            raise ValueError('Frozen data changed')
        r,_=read(prefix)
        data.append(dict(speed=r['v'],clips=r['joins'][:,:80].sum(1),
                     cuts=r['a'][:,:540,10].sum(1).astype(int),
                     J=np.cumsum(r['J'])/1000))
    return data

def pair():
    roots=[stage(LEFT),stage(RIGHT)]
    a,b=[load(p/'manifest.json') for p in roots]
    for p,k,tag,manifest in zip(roots,TAG,[LEFT,RIGHT],[a,b]):
        rec=load(p/'receipt.json')
        if rec['verified_frames']!=240 or rec['remote']['mp4']!=sha(source(tag)):
            raise ValueError('Movie mismatch: '+tag)
        if rec['remote']['signature']!=sha(p/'manifest.json') or manifest['timeline']!=[[k,'E',f] for f in range(90,330)]:
            raise ValueError('Timing mismatch: '+tag)
        if manifest['tracks'][k]['sha256']!=sha('out/trials/'+k+'.bin'):
            raise ValueError('Track mismatch: '+tag)
    def common(m):
        return {k:v for k,v in m.items() if k not in ('files','tag','shots','timeline','tracks')}
    def code(m):
        return {k:v for k,v in m["files"].items() if k.endswith((".py",".ps1"))}
    if common(a)!=common(b) or code(a)!=code(b):
        raise ValueError('The pair does not isolate a physics change')
    settings=[load('out/trials/'+k+'.complete')['settings'] for k in TAG]
    if dict(settings[0],fracture=1)!=settings[1] or settings[0]['fracture']!=0:
        raise ValueError('Not the intended ablation')

def backdrop():
    canvas=Image.new("RGB",(1920,1080),PAPER)
    d=ImageDraw.Draw(canvas)
    label(d,(31,35),"RIVET  7",25,INK,2)
    d.line((168,22,168,48),fill=DIM,width=2)
    label(d,(197,35),"机位 E   /   钢柱断裂对照",25,INK,1)
    label(d,(523,36),"初速 11 m/s     质量 320 t     横梁端均可脱开",21,TEXT)
    d.line((0,70,1920,70),fill=GRID,width=2)
    for x,c,k,s1,s2 in [(0,A,'A','连续柱','允许塑性弯曲，不允许柱身断开'),(960,B,'B','可断柱','逐步软化，损伤达到阈值后断开')]:
        d.rectangle((x+30,91,x+58,119),fill=c)
        label(d,(x+44,106),k,20,PAPER,2,'mm')
        label(d,(x+76,105),s1,27,c,1)
        label(d,(x+193,106),s2,21,TEXT)
        for dx,t in [(34,"柱身断口"),(203,"脱开梁端"),(421,"机速  m/s"),(664,"累计纵向冲量  kN·s")]:
            label(d,(x+dx,711),t,20,TEXT)
        d.line((x+30,791,x+930,791),fill=GRID,width=2)
    label(d,(32,827),"机速变化",24,INK,1)
    label(d,(179,827),"m/s",20,TEXT,3)
    label(d,(1886,826),"同一时刻  /  声音取自右侧",19,TEXT,0,'rm')
    d.line((960,677,960,781),fill=GRID,width=2)
    for v in [9.5,10,10.5,11]:
        y=y0(v)
        label(d,(99,y),f'{v:.1f}',20,TEXT,3,'rm')
        d.line((117,y,1860,y),fill=GRID,width=1)
    for f in [90,125,177,246,287,329]:
        x=x0(f-90)
        d.line((x,861,x,1020),fill=GRID,width=1)
        label(d,(x,1044),f'F{f}',18,TEXT,3,'mm')
    return canvas

def x0(i): return round(117+1743*i/239)
def y0(v): return round(866+(11.-v)*87)
def physical(i):return min(6,i)/30+max(0,i-6)/75

def page(base,i,data,a,b):
    sheet=base.copy()
    d=ImageDraw.Draw(sheet)
    for x,im in [(0,a),(960,b)]:
        sheet.paste(im.resize((960,540),Image.Resampling.LANCZOS),(x,139))
    d.line((959,139,959,678),fill=PAPER,width=3)
    label(d,(1396,36),f'F{i+90:03d} / 329',23,INK,3)
    label(d,(1621,36),'物理时间',20,TEXT)
    label(d,(1888,36),f'{physical(i):.3f} s',24,INK,3,'rm')
    event="初次接触前"
    for f,story in ((97,"机头开始传递冲量"),(105,"横梁端板开始脱开"),(125,"右侧：中柱在两个接头之间断开"),
                    (141,"右侧：相邻立柱也出现断口"),(177,"右侧：中央屋盖后支座释放"),
                    (242,"发动机与机翼相继撞入"),(279,"右侧：相邻屋盖释放，机速逐渐拉开")):
        if i+90>=f:event=story
    label(d,(960,826),event,23,INK,1,'mm')
    d.line((x0(i),859,x0(i),1021),fill=DIM,width=2)
    for x,c,log in zip((0,960),(A,B),data):
        for off,val in [(34,str(log['cuts'][i])),(203,f"{log['clips'][i]}/80"),
                        (421,f"{log['speed'][i]:.3f}"),(664,f"{log['J'][i]:.2f}")]:
            label(d,(x+off,754),val,37,c,3)
        coords=[(x0(j),y0(y)) for j,y in enumerate(log["speed"][:i+1])]
        if i:d.line(coords,fill=c,width=6 if x==0 else 3,joint="curve")
        ax,ay=coords[-1]
        r=8 if x==0 else 6
        d.ellipse((ax-r,ay-r,ax+r,ay+r),fill=c)
    return sheet

def assemble():
    pair()
    data=values()
    output=Path("movies/Rivet7-fracture-AB.mp4")
    if output.exists(): raise FileExistsError(output)
    tmp=output.with_suffix('.partial.mp4')
    base=backdrop()
    writer=ff.write_frames(str(tmp),(1920,1080),fps=30,codec="libx264",pix_fmt_out="yuv420p",
        macro_block_size=1,quality=8,output_params=["-preset","veryfast","-movflags","+faststart"],
        audio_path=str(source(RIGHT)),audio_codec="copy")
    writer.send(None)
    for i,(l,r) in enumerate(zip(frames(source(LEFT)),frames(source(RIGHT)))):
        image=page(base,i,data,l,r)
        writer.send(image.tobytes())
    writer.close()
    n=sum(1 for frame in frames(tmp))
    if n!=240:raise ValueError("Short encode")
    stats=dict(sha256=sha(tmp),frames=n,tags=[LEFT,RIGHT],**loud(tmp))
    tmp.rename(output)
    atomic("out/review/duel.json",stats)
    print(output,stats)
if __name__=="__main__":assemble()
