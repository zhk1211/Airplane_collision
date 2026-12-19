"""One visual answer to the volume question. No scene construction.
python3 -B window_card.py
Input: verified rain76, audited coverage and RA trace. Output: evidence/window26.{jpg,json}.
"""
from pathlib import Path
import zlib
import numpy as np
from duel import Image,ImageDraw,label,PAPER,INK,TEXT,A,B,GRID
from post import source,frames
from where import match,xy,TAG
from offline import aperture
from kit import load,atomic,sha

PANELS={112:'起裂前一帧',140:'刚脱框，尚未落稳',190:'碎粒下落，镜头靠近',227:'过半落稳，仍有滑移'}
W,H=384,216
G=14;L=24
STEP=H+62

def main():
    meta,area,states,grid=aperture()
    trace=load('evidence/trace_RA.json')
    manifest=match(TAG,trace,False)
    with np.load('out/review/trace_RA.npz',allow_pickle=False) as t:
        if sha('out/review/trace_RA.npz')!=trace['samples_sha']:raise ValueError('Wrong pane outline')
        outline=t['outlines'][112-90]
    mask=np.frombuffer(zlib.decompress(grid),'u1').reshape(meta['grid_shape'])
    canvas=Image.new('RGB',(2*L+W*3+2*G,128+STEP*len(PANELS)+66),PAPER)
    pen=ImageDraw.Draw(canvas)
    label(pen,(L,37),'一格玻璃破碎之后',30,INK,1)
    label(pen,(canvas.width-L,38),'26 号窗     /     同一机位、同一时刻     /     厚 9 mm',20,TEXT,0,'rm')
    pen.line((L,74,canvas.width-L,74),fill=GRID,width=2)
    for j,(title,color) in enumerate([('跟拍画面 · 新版',INK),('旧版投影 · 每簇一粒',A),('新版投影 · 保留整簇体积',B)]):
        label(pen,(L+j*(W+G),100),title,21,color,1)
    seen=[]
    for i,img in enumerate(frames(source(TAG))):
        f=i+90
        if f not in PANELS:continue
        if manifest['timeline'][i]!=['precision','RA',f]:raise ValueError('Wrong exposure')
        top=128+len(seen)*STEP
        seen.append(f)
        canvas.paste(img.resize((W,H),Image.Resampling.LANCZOS),(L,top))
        if f==112:
            pts=xy(outline,(L,top,W,H))
            pen.line(pts+[pts[0]],width=2,fill=B,joint='curve')
        v=top+H+23
        label(pen,(L,v),f'F{f}',20,TEXT,3)
        label(pen,(L+74,v),PANELS[f],19,INK,0)
        for j,(key,color) in enumerate([('prior',A),('packed',B)]):
            x=L+(j+1)*(W+G)
            # Equal area => equal grayscale in both columns, no automatic gain.
            g=mask[i,j,:, :,None].astype('d')/255.
            bg=np.array([5,12,17]);fg=np.array([229,243,250])
            block=Image.fromarray(np.rint(bg+(fg-bg)*g).astype('u1'))
            canvas.paste(block,(x,top))
            fraction=float(area[i][key+'_fraction'])
            volume=float(area[i][key+'_l'])
            label(pen,(x,v),f'{fraction*100:.2f}%',23,color,3)
            label(pen,(x+W,v),f'{volume:.2f} L',22,INK,3,'rm')
        pen.line((L,v+24,canvas.width-L,v+24),fill=GRID,width=1)
    if seen!=list(PANELS):raise ValueError('Incomplete insert')
    label(pen,(L,canvas.height-49),'中、右两列只看这格玻璃。百分比是投影占整幅画面的比例，重叠只算一次；升数包含画外碎块。',18,TEXT)
    label(pen,(L,canvas.height-20),'投影不计外物遮挡和玻璃透光。F140 时，新版全部碎块的质心都在画内，整格质心仍高出地面 5.20 m。',18,TEXT)
    if any((abs(float(states[50]['center_in_frame_l'])-trace['nominal_l'])>.001,
           float(states[50]['resting_l'])!=0,round(float(states[50]['centroid_z_m']),2)!=5.2)):
        raise ValueError('Invalid frame notes')
    dst=Path('evidence/window26.jpg')
    canvas.save(dst,quality=97,subsampling=0)
    stamp=dict(frames=seen,coverage=sha('evidence/coverage.json'),film=sha(source(TAG)),
               script=sha('window_card.py'),jpg=sha(dst))
    atomic(dst.with_suffix('.json'),stamp)
    print(dst,stamp)
if __name__=='__main__':main()
