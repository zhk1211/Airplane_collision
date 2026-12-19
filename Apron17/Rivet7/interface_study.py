"""Read an existing 8x3 matched optical control. No network and no 3-D scene.
python3 -B interface_study.py
Inputs: verified paneprobe, coverage.grid, trace and sealed exposure metadata.
Writes only evidence/interface.{json,csv,jpg}. All measures are display-referred.
"""
from pathlib import Path
import csv,zlib,io
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from post import frames,source,stage
from kit import sha,load,atomic
from duel import PAPER,INK,A,B,TEXT,GRID,label
from offline import aperture
from transmit import treatment,SWATCH

TEST='paneprobe'
EXPOSURES=(112,124,130,140,167,190,213,227)
ROWS=(112,140,167,190,227)
SIZE=(1920,1080)
W,H=442,248
THRESHOLD=12.

def verify():
    root=stage(TEST)
    s=sha(root/'manifest.json')
    cfg=load(root/'manifest.json')
    rec=load(root/'receipt.json')
    audit=load('evidence/geometry_'+TEST+'.json')
    if (rec['remote']['signature']!=s or rec['remote']['mp4']!=sha(source(TEST))
        or rec['remote']['stage']!='complete' or rec['verified_frames']!=3*len(EXPOSURES)
        or audit['signature']!=s or audit['trace']!=sha('evidence/trace_RA.json')
        or not audit['geometry_only'] or cfg['samples']!=24 or cfg['width']!=1920
        or cfg['fps']!=30 or cfg['audio'] or cfg['vibration']
        or cfg['glass_style']['interface']!='triplet'
        or cfg['files']['transmit.py']!=sha('transmit.py')
        or cfg['files']['precision.glass']!=load('evidence/trace_RA.json')['glass']
        or cfg['files']['precision.bed']!=load('evidence/trace_RA.json')['bed']):
        raise ValueError('Optics trial is not matched')
    if cfg['timeline']!=[['precision','RA',f] for f in EXPOSURES for _ in range(3)]:
        raise ValueError('Different trial schedule')
    for j,(f,method,n,changed) in enumerate(audit['interface']):
        if (treatment(cfg,j)!=method or int(f)!=cfg['timeline'][j][-1] or not int(n)
            or (method=='facets' and int(changed)) or (j==2 and int(changed))):
            raise ValueError('Unexpected per-frame material')
    return cfg,s

def luma(img):
    # 8-bit Rec.709-style luma proxy from decoded RGB (not physical radiance).
    x=np.asarray(img,dtype='f')
    if x.shape!=(1080,1920,3):raise ValueError('Wrong image size')
    return x[:,:,0]*.2126+x[:,:,1]*.7152+x[:,:,2]*.0722

def groups(x):
    return x.reshape(216,5,384,5).mean(axis=(1,3),dtype='d')

def sample(values,roi):
    return float(np.sum(groups(values)*roi)/roi.sum())

def masks(g):
    if g.shape!=(216,384) or g.dtype!=np.uint8 or not np.max(g):
        raise ValueError('No subject')
    weight=g.astype('d')/255.
    # Discard 6 bins (30 px) around the projected pane for the
    # background check: depth of field and motion blur spread the image.
    outside=(np.asarray(Image.fromarray(g).filter(ImageFilter.MaxFilter(13)))==0)
    if not outside.any():raise ValueError('No background control')
    return weight,outside

def delta(x,y,weight,bg):
    diff=x-y
    a=abs(diff)
    high=a>THRESHOLD
    return dict(mae=sample(a,weight),over12=sample(high,weight),
                dark12=sample(diff < -THRESHOLD,weight),light12=sample(diff > THRESHOLD,weight),
                bg_mae=sample(a,bg),bg_over12=sample(high,bg))

def box(roi):
    y,x=np.indices(roi.shape)
    def origin(u,m,w):
        c=(u*roi).sum()/roi.sum()*5.+2.5
        return min(m-w,max(0,round(c-w*.5)))
    u,v=origin(x,1920,W),origin(y,1080,H)
    return u,v,u+W,v+H

def paint(crops,records):
    margin=26; gap=10;top=133;step=H+51
    canvas=Image.new('RGB',(margin*2+3*W+gap*2,top+len(ROWS)*step+74),PAPER)
    d=ImageDraw.Draw(canvas)
    label(d,(margin,37),'同一格玻璃，在机身前能不能看清？',30,INK,1)
    label(d,(canvas.width-margin,37),'26 号窗     /     24 spp     /     同曝光原像素裁切',19,TEXT,0,'rm')
    d.line((margin,72,canvas.width-margin,72),fill=GRID,width=2)
    for j,(k,c) in enumerate([('背景对照 · 仅该窗透明',INK),('薄片近似 · 随体微面',A),('随体微面 + 有限折射',B)]):
        label(d,(margin+j*(W+gap),102),k,22,c,1)
    for row,f in enumerate(ROWS):
        y=top+row*step
        r=records[EXPOSURES.index(f)]
        for j,img in enumerate(crops[f]):
            x=margin+j*(W+gap)
            canvas.paste(img,(x,y))
            if j==0:
                label(d,(x,y+H+20),f'F{f}    /    {(f-90)/30:.2f} s',20,TEXT,3)
            else:
                k=SWATCH[j]
                label(d,(x,y+H+20),f"差值均值  {r[k+'_mae']:.2f}     超过阈值  {r[k+'_over12']*100:.1f}%",19,A if j==1 else B)
    y=canvas.height-74
    d.line((margin,y,canvas.width-margin,y),fill=GRID,width=2)
    label(d,(margin,y+24),'统计范围为整幅中该窗的几何投影，按覆盖率加权，并非只测裁切小图。阈值为亮度绝对差大于 12（满量程 255）。',18,TEXT)
    label(d,(margin,y+51),'F112 尚未脱框，两种材质应相同。压缩、采样、遮挡与景深均会影响差值，数值不代表透光率、质量或人的辨识概率。',18,TEXT)
    return canvas

def study():
    cfg,sig=verify()
    meta,area,state,data=aperture()
    grid=np.frombuffer(zlib.decompress(data),'u1').reshape(meta['grid_shape'])
    reader=iter(frames(source(TEST)))
    rows=[];crops={}
    # 4 x 8 atlas for the offline loupe. Columns 0..2 are 1:1 crops;
    # the final column is the full shot with the sampled rectangle.
    atlas=Image.new('RGB',(640*4,360*len(EXPOSURES)))
    for i,f in enumerate(EXPOSURES):
        trio=[next(reader) for _ in range(3)]
        mask,back=masks(grid[f-90,1])
        region=box(mask)
        x0=min(1280,max(0,region[0]-(640-W)//2))
        y0=min(720,max(0,region[1]-(360-H)//2))
        for j,img in enumerate(trio):
            atlas.paste(img.crop((x0,y0,x0+640,y0+360)),(640*j,360*i))
        full=trio[2].resize((640,360),Image.Resampling.LANCZOS)
        ImageDraw.Draw(full).rectangle((x0//3,y0//3,(x0+639)//3,(y0+359)//3),outline=B,width=2)
        atlas.paste(full,(1920,360*i))
        if f in ROWS:crops[f]=[im.crop(region) for im in trio]
        row=dict(frame=f,exposure=i*3,x=region[0],y=region[1],detail_x=x0,detail_y=y0,area=float(area[f-90]['packed_fraction']),
                 bg_fraction=float(np.mean(back)),free_l=float(state[f-90]['free_l']))
        ref,a,b=map(luma,trio)
        for key,x,y in (('facets',a,ref),('dielectric',b,ref),('paired',b,a)):
            row.update({key+'_'+k:v for k,v in delta(x,y,mask,back).items()})
        if not all(np.isfinite(q) for q in row.values()):raise ValueError('Nonfinite optical measurement')
        rows.append(row)
        print(f,*[(k,round(row[k+'_mae'],2),round(100*row[k+'_over12'],2),round(row[k+'_bg_mae'],2)) for k in ('facets','dielectric','paired')])
    if next(reader,None) is not None:raise ValueError('Additional exposure')
    path=Path('evidence/interface')
    jpg=path.with_suffix('.jpg')
    csvfile=path.with_suffix('.csv')
    buf=io.StringIO()
    data=csv.DictWriter(buf,fieldnames=list(rows[0]))
    data.writeheader();data.writerows(rows)
    pic=paint(crops,rows)
    temp=jpg.with_suffix('.tmp')
    pic.save(temp,format='JPEG',quality=97,subsampling=0)
    temp.replace(jpg)
    temp.write_bytes(buf.getvalue().encode('utf8'));temp.replace(csvfile)
    atlas_file=Path('evidence/interface_atlas.jpg')
    atlas.save(temp,format='JPEG',quality=97,subsampling=0)
    temp.replace(atlas_file)
    info=dict(tag=TEST,signature=sig,mp4=sha(source(TEST)),frames=EXPOSURES,
        atlas=sha(atlas_file),atlas_size=atlas.size,
        subjects=SWATCH,coverage=sha('evidence/coverage.json'),geometry=sha('evidence/geometry_'+TEST+'.json'),
        sources={k:sha(k) for k in ('interface_study.py','transmit.py','grainlight.py')},
        threshold=THRESHOLD,weighted_differences=True,control_padding_px=30,geometry_mask_only=True,
        crop_size=[W,H],jpg=sha(jpg),csv=sha(csvfile),
        baseline_mae=rows[0]['paired_mae'],
        increased_mae_after_crack=sum(q['dielectric_mae']>q['facets_mae'] for q in rows[1:]),
        increased_over12_after_crack=sum(q['dielectric_over12']>q['facets_over12'] for q in rows[1:]))
    atomic(path.with_suffix('.json'),info)
    print(info)

if __name__=='__main__':study()
