"""Controlled comparisons from decoded trial clips at matched 1080p.
Numbers measure differences in the final pictures, not error to ground truth.
"""
from quality_trials import PROFILES
from post import *
import csv
from PIL import ImageChops
from collections import OrderedDict

def main():
    names=['q1080a','q1080b','q1440']
    data={}
    stats={}
    anchor=None
    for name in names:
        root=stage(name)
        plan=load(root/"manifest.json")
        stamp=load(root/"receipt.json")
        if stamp['remote']['signature']!=sha(root/"manifest.json") or stamp['remote']['mp4']!=sha(source(name)):
            raise ValueError(name)
        check={k:v for k,v in plan.items() if k not in ('width','samples','required_mib','tag')}
        if anchor is not None and check!=anchor:raise ValueError("Not matched")
        anchor=check
        images=[im.resize((1920,1080),Image.Resampling.LANCZOS) for im in frames(source(name))]
        assert len(images)==7
        data[name]=images
        stats[name]=dict(width=plan['width'],spp=plan['samples'],seconds=stamp['remote']['render_s'],
                         mean_s=round(stamp['remote']['render_s']/7,3),sha=stamp['remote']['mp4'])
    compared={}
    for a,b in [(names[0],names[1]),(names[0],names[2]),(names[1],names[2])]:
        rows=[]
        for s,t,(_,cam,frame) in zip(data[a],data[b],plan['timeline']):
            v=np.asarray(s.convert("L"),dtype='f')-np.asarray(t.convert("L"),dtype='f')
            rows.append(dict(view=cam,frame=frame,mae=round(float(abs(v).mean()),4),
                             p95=float(np.percentile(abs(v),95)),p99=float(np.percentile(abs(v),99)),
                             gt12=round(float((abs(v)>12).mean()),6)))
        compared[a+" vs "+b]=dict(mae_8bit=round(sum(s['mae'] for s in rows)/7,4),frames=rows)
    target=Path("out/review/quality")
    target.mkdir(exist_ok=True,parents=True)
    sheet=Image.new("RGB",(3*496,4*304))
    for i,(j,x,y) in enumerate([(2,778,520),(3,732,243),(5,908,448),(6,715,360)]):
        for k,tag in enumerate(names):
            thumb=data[tag][j].crop((x,y,x+496,y+304))
            label(thumb,f"{stats[tag]['width']} px / {stats[tag]['spp']} spp   /   F{plan['timeline'][j][-1]}",.94)
            sheet.paste(thumb,(496*k,304*i))
    sheet.save(target/"crops.png")
    for j in [1,2,5]:
        data['q1440'][j].save(target/f"full{j}.png")
    atomic("evidence/sampling.json",dict(settings=stats,comparisons=compared))
    print(stats,{k:v['mae_8bit'] for k,v in compared.items()})
if __name__=="__main__":main()
