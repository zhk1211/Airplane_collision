"""Conform three *verified* matched E takes on the same timeline.
Offline editing only. No solver, no scene rendering. Output is never replaced.
"""
import argparse
import csv
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from duel import label, physical, pair, PAPER, INK, TEXT, DIM, GRID, A, B
from post import frames, source, stage, ff, load, sha, atomic
from inspect_track import read
from screen import verify

TRACKS = ("intact", "hero", "splice")
TAGS = ("intact_e", "high_e", "splice74e")
PALETTE = (A, B, (239, 142, 151))
STATES = (
    ("A", "不断柱", "可以弯曲，柱身不软化、不断裂"),
    ("B", "独立失效", "梁端可以松脱，柱身按自身损伤断裂"),
    ("C", "连带断柱", "反例：梁端脱开，同时切断同层立柱"),
)
DEST = Path("movies/Rivet7-connections-ABC.mp4")
STATS = Path("out/review/triptych.json")
# x pixels, data channel, intended range and major ticks.
GRAPHS = (
    (30, "roof", "中央檐口高度", "m", [10.,12.,14.,16.,18.]),
    (988, "speed", "飞机纵向速度", "m/s", [9.4,9.8,10.2,10.6,11.]),
)


def setup():
    pair()
    ref = None
    for tag, key in zip(TAGS, TRACKS):
        root = stage(tag)
        doc = load(root/"manifest.json")
        receipt = load(root/"receipt.json")
        ok = (receipt["remote"]["mp4"]==sha(source(tag))
              and receipt["remote"]["signature"]==sha(root/"manifest.json")
              and receipt["verified_frames"]==240 and receipt["remote"]["stage"]=="complete")
        if not ok:
            raise ValueError("Unverified movie "+tag)
        if doc["timeline"] != [[key, "E", f] for f in range(90,330)]:
            raise ValueError("Unmatched camera timing")
        if doc["tracks"][key]["sha256"] != sha(f"out/trials/{key}.bin"):
            raise ValueError("Wrong mechanical trajectory")
        sample = {k:v for k,v in doc.items()
                  if k not in ("tag","tracks","timeline","shots","files","policy")}
        sample["code"]={k:v for k,v in doc["files"].items() if k.endswith(".py") and k not in ("job.py","policy.py")}
        if ref is not None and ref != sample:
            raise ValueError("Imaging, exposure or cadence differs")
        # Scheduling policy changed after A and B finished. Neither the
        # mechanics nor imaging code may change when submitting C.
        if key=="splice":
            from policy import approved
            approved(doc)
        ref=sample
    settings = [load(f"out/trials/{k}.complete")["settings"] for k in TRACKS]
    if (dict(settings[0],fracture=1)!=settings[1]
            or dict(settings[1],linked_release=True)!=settings[2]):
        raise ValueError("Expected just two mechanical switches")


def metrics():
    stats=[]
    for key in TRACKS:
        stem=f"out/trials/{key}"
        seal=load(stem+".complete")
        if any(sha(stem+k)!=v for k,v in seal["sha"].items()):
            raise ValueError("Frozen input changed")
        d, info=read(stem)
        n=seal["settings"]["div"]
        m=94*n+3*round(6.8*n/3)
        with open(stem+".csv") as f:
            rows=list(csv.DictReader(f))
        rear=np.zeros(240,dtype=int)
        for row in rows:
            if row["kind"]=="rear":
                rear[int(row["frame"])-90]+=1
        log=dict(cuts=d["a"][:,:540,10].sum(1).astype(int),
                 rear=rear.cumsum(), roof=d["a"][:,m,2].astype(float),
                 speed=d["v"], J=np.cumsum(d["J"])*.001)
        assert log["rear"][-1]==info["rear"] and log["cuts"][-1]==info["cuts"]
        assert abs(log["J"][-1]*1.e3-info["impulse"])<.01
        stats.append(log)
    return stats


def xpos(x,i):
    return round(x+77+805*i/239)


def ypos(values, value):
    return round(843+(values[-1]-value)/(values[-1]-values[0])*153.)


def background():
    c=Image.new("RGB",(1920,1080),PAPER)
    d=ImageDraw.Draw(c)
    label(d,(28,37),"RIVET  7",25,INK,2)
    d.line((164,20,164,52),fill=DIM,width=2)
    label(d,(190,37),"为什么断口更多，屋顶反而塌得更少？",29,INK,1)
    label(d,(1050,38),"固定机位 E   /   同一时刻   /   声音取自 B",21,TEXT)
    d.line((0,74,1919,74),fill=GRID,width=2)
    for j, ((mark,text,desc),tint) in enumerate(zip(STATES,PALETTE)):
        u=640*j
        d.rectangle((u+29,99,u+63,133),fill=tint)
        label(d,(u+46,117),mark,22,PAPER,2,"mm")
        label(d,(u+79,117),text,27,tint,1)
        label(d,(u+220,117),desc,20,INK)
        for x,title in [(30,"柱断口"),(172,"后座释放"),(331,"檐口高度  m"),(493,"机速  m/s")]:
            label(d,(u+x,638),title,19,TEXT)
        if j:
            d.line((u,618,u,723),fill=GRID,width=2)
    d.line((0,730,1919,730),fill=GRID,width=2)
    for x,key,title,units,v in GRAPHS:
        label(d,(x+2,784),title,25,INK,1)
        label(d,(x+185,785),units,19,TEXT,3)
        for val in v:
            y=ypos(v,val)
            label(d,(x+60,y),f"{val:.1f}",19,TEXT,3,"rm")
            d.line((x+75,y,x+891,y),fill=GRID,width=1)
        for f in [90,125,177,241,279,329]:
            q=xpos(x,f-90)
            d.line((q,842,q,1017),fill=GRID,width=1)
            label(d,(q,1043),f"F{f:03d}",18,TEXT,3,"mm")
    d.line((960,753,960,1053),fill=GRID,width=2)
    return c


def compose(base,seq,index,images):
    canvas=base.copy()
    d=ImageDraw.Draw(canvas)
    f=90+index
    label(d,(1552,38),f"F{f:03d}",24,INK,3)
    label(d,(1662,38),"物理时间",19,TEXT)
    label(d,(1888,38),f"{physical(index):.3f} s",24,INK,3,"rm")
    for i,(im,log,tint) in enumerate(zip(images,seq,PALETTE)):
        x=640*i
        # Same left-anchored 80% crop on all three pictures. The opposite
        # edge in this fixed shot is the empty floor, not the failed bay.
        if im is not None:
            if im.size!=(1920,1080):
                raise ValueError("Unexpected source resolution")
            canvas.paste(im.crop((0,0,1536,1080)).resize((640,450),Image.Resampling.LANCZOS),(x,155))
        else:
            label(d,(x+320,376),"版式检查   /   尚未读取影片",22,TEXT,0,"mm")
        if i:
            d.line((x,155,x,604),fill=PAPER,width=3)
        for left,v in [(30,str(log["cuts"][index])),(172,str(log["rear"][index])+" / 7"),
                       (331,f'{log["roof"][index]:.2f}'),(493,f'{log["speed"][index]:.3f}')]:
            label(d,(x+left,685),v,33,tint,3)
    first,second = "3 块中部屋面可脱开，记录中央前缘标高", "初速 11 m/s，机体质量 320 t"
    if f>=105: first="C：脱开梁端时，强制切断同层立柱"
    if f>=125: first="B：中央柱在两层横梁之间断开"
    if f>=177: first="B：中央屋面失去后支承"
    if f>=241: second="发动机、机翼和侧门开始参与冲击"
    if f>=279: first="B：两侧相邻屋面也开始失去支承"
    if f>=299:
        diff=seq[2]["roof"][index]-seq[1]["roof"][index]
        first=f"C 的中央檐口比 B 高 {diff:.2f} m"
        second=f"A 比 B 多承受 {seq[0]['J'][index]-seq[1]['J'][index]:.1f} kN·s 纵向冲量"
    for (x,key,_,_,v),subtitle in zip(GRAPHS,(first,second)):
        label(d,(x+891,784),subtitle,20,INK,0,"rm")
        now=xpos(x,index)
        d.line((now,834,now,1015),fill=DIM,width=2)
        for j,(rec,tint) in enumerate(zip(seq,PALETTE)):
            coords=[(xpos(x,t),ypos(v,val)) for t,val in enumerate(rec[key][:index+1])]
            if index:
                d.line(coords,fill=tint,width=7-j*2,joint="curve")
            px,py=coords[-1]
            r=8-j
            d.ellipse((px-r,py-r,px+r,py+r),fill=tint)
    return canvas


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--layout",action="store_true",help="Draft only, missing inputs shown blank")
    opt=p.parse_args()
    base=background()
    data=metrics()
    if opt.layout:
        imgs=[]
        for tag in TAGS:
            item=None
            if source(tag).is_file():
                for item in frames(source(tag)):
                    pass
            imgs.append(item)
        draft=Path("out/review/triptych-layout.jpg")
        draft.parent.mkdir(parents=True,exist_ok=True)
        compose(base,data,239,imgs).save(draft,quality=95)
        print(draft)
        return
    setup()
    tmp=DEST.with_suffix(".partial.mp4")
    if DEST.exists() or tmp.exists():
        raise FileExistsError("Inspect the previous output instead of overwriting it")
    writer=ff.write_frames(str(tmp),(1920,1080),fps=30,codec="libx264",pix_fmt_out="yuv420p",
        macro_block_size=1,quality=8,output_params=["-preset","veryfast","-movflags","+faststart"],
        audio_path=str(source(TAGS[1])),audio_codec="copy")
    writer.send(None)
    count=0
    try:
        for i,images in enumerate(zip(*(frames(source(tag)) for tag in TAGS))):
            writer.send(compose(base,data,i,images).tobytes())
            count+=1
    finally:
        writer.close()
    if count!=240:raise ValueError("Missing video data")
    report=verify(tmp,240,30,1920,1080)
    report.update(sources={tag:sha(source(tag)) for tag in TAGS},sound="high_e")
    tmp.rename(DEST)
    atomic(STATS, report)
    print(DEST, report)


if __name__=="__main__":
    main()
