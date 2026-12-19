"""Frame-exact offline finishing of Rivet 7.6, using previously verified movies only.
python3 -B conform.py impact       # multi-camera, one side of the collision axis
python3 -B conform.py follow       # single RA view with a matched optical insert
Use --preview to write a contact sheet under out/review without encoding.
No Blender, simulation, SSH, source-media edits or resampling of the clock.
"""
from pathlib import Path
import argparse,hashlib,subprocess as sp,tempfile,contextlib
import numpy as np
from PIL import Image
from post import ff,source,stage,load,sha,atomic,frames,label
from angles import find_camera
from screen import verify

# (first F, exclusive end F, source tag, camera), all on one F clock.
CUTS=((90,117,'wide76','FA'),(117,150,'cascade76','PD'),(150,190,'spill76','RB'),
      (190,236,'cascade76','PI'),(236,282,'cascade76','TK'),(282,330,'wide76','FA'))
TRACK=((90,330,'rain76','RA'),)
INSERT=(103,202,'spill76','RA')
OUT={'impact':'impact76','follow':'follow76'}
FILES=('precision.bin','precision.detail','precision.loads','precision.glass','precision.bed',
       'skin.py','solid.py','brush.py')
W,H=1920,1080
FF=ff.get_ffmpeg_exe()
FS=W*H*3//2
OPTICS=(103,114,177,201)

def opacity(f):
    begin,rise,fall,end=OPTICS
    a=min(1.,max(0.,min((f-begin)/(rise-begin),(end-f)/(end-fall))))
    # Never mix across time: both sources represent the SAME exposure.
    return a*a*(3.-2.*a)

def audio_hash(path):
    data=sp.check_output([FF,'-v','error','-xerror','-i',str(path),'-map','0:a:0',
                         '-c:a','copy','-f','hash','-hash','sha256','-'],text=True)
    return data.strip().split('=')[1]

def indices(manifest,segment):
    start,end,tag,view=segment
    if manifest['tag']!=tag or not 90<=start<end<=330:raise ValueError('Invalid segment')
    seq=manifest['timeline']
    try:at=seq.index(['precision',view,start])
    except ValueError:raise ValueError('Missing shot head: '+tag)
    if seq[at:at+(end-start)]!=[['precision',view,f] for f in range(start,end)]:
        raise ValueError('Mismatched exposure in '+tag)
    return at

def segments(kind):
    seq=CUTS if kind=='impact' else TRACK
    if [i for s,e,_,_ in seq for i in range(s,e)]!=list(range(90,330)):
        raise ValueError('Gap or duplicate in the cut')
    if kind=='impact':
        # Signed lateral camera position. No digital reflection of the text,
        # tail marking or geometry when establishing a common direction.
        for start,end,_,view in seq:
            if any(find_camera(view,f,0)[0][0]>=.44 for f in range(start,end)):
                raise ValueError('Camera crosses the collision axis')
    return seq

def plan(kind):
    seq=segments(kind)
    all_segments=seq if kind=='impact' else seq+(INSERT,)
    tags=list(dict.fromkeys(segment[2] for segment in all_segments))
    docs={};music=set();signatures={}
    for tag in tags:
        folder=stage(tag)
        doc=load(folder/'manifest.json')
        sig=sha(folder/'manifest.json')
        signatures[tag]=sig
        ack=load(folder/'receipt.json')
        audit=load('evidence/geometry_'+tag+'.json')
        if not (ack['remote']['stage']=='complete' and sig==ack['remote']['signature']==audit['signature']
            and audit['geometry_only'] and len(doc['timeline'])==ack['verified_frames']==audit['frames']
            and sha(source(tag))==ack['remote']['mp4'] and doc['width']==W
            and doc['fps']==30 and doc['samples']==24 and doc['glass']=='dice_precision'
            and doc['fine_shutter'] and doc['glass_style']['packing']
            and doc['glass_style']['size']==1. and doc['glass_style']['volume']=='split'
            and list(doc['tracks'])==['precision']):
            raise ValueError('Unverified shot '+tag)
        if doc.get('audio'):
            q=load('out/review/'+tag+'/quality.json')
            if q['sha256']!=ack['remote']['mp4'] or q['render_signature']!=sig or q['n']!=240:
                raise ValueError('Invalid source proof')
            music.add(audio_hash(source(tag)))
        if tag=='spill76':
            if not(doc['glass_style']['interface']=='prism' and doc['glass_style']['facets']
                    and doc['files']['transmit.py']==sha('transmit.py')
                    and len(audit['interface'])==len(doc['timeline']) and
                    all(x[1]=='all' and int(x[0])==q[2] for x,q in zip(audit['interface'],doc['timeline']))):
                raise ValueError('Wrong optical control')
        docs[tag]=doc
    if not docs[tags[0]]['audio'] or len(music)!=1:
        raise ValueError('Unmatched sound')
    for field in FILES:
        if len({d['files'][field] for d in docs.values()})!=1:raise ValueError('Mixed solver data: '+field)
    if kind=='follow':
        first,second=(docs[t] for t in tags)
        for k in ('effects','width','iris','shutter','dust','abrasion','vibration','exposure','tracks'):
            if first[k]!=second[k]:raise ValueError('Different insert calibration: '+k)
        for k in ('slab.py','angles.py','motes.py','fallout.py','macro.py'):
            if first['files'][k]!=second['files'][k]:raise ValueError('Different camera or bed')
        if {k:v for k,v in second['glass_style'].items() if k not in ('facets','interface')}!=first['glass_style']:
            raise ValueError('Different exposure style')
    offsets={s:indices(docs[s[2]],s) for s in all_segments}
    info=dict(tags=tags,inputs=[sha(source(t)) for t in tags],signatures=signatures,
        audio_tag=tags[0],aac=next(iter(music)),clock='precision F090..F329',
        shared_files={k:docs[tags[0]]['files'][k] for k in FILES},script=sha('conform.py'),
        shots=[dict(first=s[0],end_exclusive=s[1],tag=s[2],angle=s[3],source_index=offsets[s]) for s in seq])
    if kind=='follow':info.update(overlay=dict(tag=INSERT[2],angle=INSERT[3],first=INSERT[0],
             end_exclusive=INSERT[1],source_index=offsets[INSERT],smoothstep=OPTICS))
    return info

@contextlib.contextmanager
def raw(path,at,n,gray=False):
    # Frame numbers, not approximate seek timestamps; avoid RGB conversions.
    fmt='gray' if gray else 'yuv420p'
    size=W*H if gray else FS
    with sp.Popen([FF,'-loglevel','error','-xerror','-i',str(path),'-map','0:v:0','-an',
                   '-vf',f'trim=start_frame={at}:end_frame={at+n},setpts=PTS-STARTPTS',
                   '-fps_mode','passthrough','-pix_fmt',fmt,'-threads','2','-f','rawvideo','pipe:1'],stdout=sp.PIPE) as p:
        def stream():
            for _ in range(n):
                buf=p.stdout.read(size)
                while buf and len(buf)<size:
                    add=p.stdout.read(size-len(buf))
                    if not add:break
                    buf+=add
                if len(buf)!=size:raise ValueError('Truncated movie')
                yield np.frombuffer(buf,dtype='u1')
        data=stream()
        try:
            yield data
            if p.stdout.read(1) or p.wait()!=0:raise ValueError('Short or additional footage')
        finally:
            if p.poll() is None:p.terminate()

def combine(kind,info):
    for segment in info['shots']:
        start=segment['first']
        length=segment['end_exclusive']-start
        with contextlib.ExitStack() as cx:
            read=cx.enter_context(raw(source(segment['tag']),segment['source_index'],length))
            if kind=='follow':
                o=info['overlay']
                overlay=cx.enter_context(raw(source(o['tag']),o['source_index'],o['end_exclusive']-o['first']))
            for i in range(length):
                f=i+start
                x=next(read)
                if kind=='follow' and INSERT[0]<=f<INSERT[1]:
                    y=next(overlay);a=opacity(f)
                    if a>=1.:x=y
                    elif a>0.:
                        x=np.rint(x.astype('f')*(1.-a)+y.astype('f')*a).astype('u1')
                yield f,segment['angle'],x

def preview(kind,info):
    seq=info['shots']
    if kind=='follow':
        pick=[90,103,110,113,118,124,130,140,150,160,167,171,178,184,190,196,201,206,214,226,238,250,276,329]
        cols=3
    else:
        pick=[f for s in seq for f in (s['first'],(s['first']+s['end_exclusive'])//2,s['end_exclusive']-1)]
        cols=3
    canv=Image.new('RGB',(480*cols,270*(len(pick)//cols)),(13,22,30))
    for f,view,data in combine(kind,info):
        if f in pick:
            buf=sp.check_output([FF,'-v','error','-f','rawvideo','-pixel_format','yuv420p','-video_size','1920x1080',
                '-i','pipe:0','-vframes','1','-vf','scale=480:270:flags=lanczos:in_color_matrix=bt709',
                '-pix_fmt','rgb24','-f','rawvideo','-'],input=data.tobytes())
            im=Image.frombytes('RGB',(480,270),buf)
            label(im,f'{view}  /  F{f:03}')
            j=pick.index(f);canv.paste(im,(480*(j%cols),270*(j//cols)))
    path=Path('out/review',OUT[kind]+'-layout.jpg')
    canv.save(path,quality=96,subsampling=0);print(path)

def finish(kind,info):
    tag=OUT[kind]
    path=source(tag)
    stamp=Path('out/review',tag+'.json')
    if path.exists() or stamp.exists():raise FileExistsError('Never overwrite an existing master')
    with tempfile.TemporaryDirectory(dir='out') as d:
        tmp=Path(d)/'film.mp4'
        # Copy the continuous, verified AAC mix. No audio cut at angle changes.
        cmd=[FF,'-v','error','-xerror','-f','rawvideo','-pix_fmt','yuv420p','-s:v','1920x1080',
             '-r','30','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709',
             '-color_range','tv','-i','pipe:0','-i',str(source(info['audio_tag'])),'-map','0:v:0','-map','1:a:0',
             '-c:v','libx264','-threads','6','-preset','fast','-crf','12','-pix_fmt','yuv420p',
             '-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-color_range','tv',
             '-c:a','copy','-movflags','+faststart',str(tmp)]
        ref=[];pic=hashlib.sha256();f=89
        with sp.Popen(cmd,stdin=sp.PIPE) as enc:
            for num,view,x in combine(kind,info):
                if num!=f+1:raise ValueError('Broken timeline')
                f=num
                pic.update(x)
                ref.append(x[:W*H].reshape(216,5,384,5).mean(axis=(1,3),dtype='f'))
                enc.stdin.write(x)
            enc.stdin.close()
            if enc.wait() or f!=329:raise ValueError('Short conform')
        meta=verify(tmp,240,30,W,H)
        if audio_hash(tmp)!=info['aac']:raise ValueError('Lost AAC alignment')
        starts={r['first'] for r in info['shots']}
        err=[];dif=[];change=[];previous=None
        with raw(tmp,0,240) as decode:
            for i,frame in enumerate(decode):
                p=frame[:W*H].reshape(216,5,384,5).mean(axis=(1,3),dtype='f')
                err.append(float(abs(p-ref[i]).mean()))
                if previous is not None:
                    delta=float(abs(p-previous).mean())
                    if i+90 not in starts:dif.append(delta)
                    else:change.append([i+90,round(delta,4)])
                previous=p
        print('Residual',sorted(enumerate(err,90),key=lambda x:x[1])[-5:],flush=True)
        if max(err)>.9 or min(dif)<.05:raise ValueError(('Timing or decode regression',max(err),min(dif)))
        meta.update(info,input_yuv_sha256=pic.hexdigest(),peak_5px_luma_residual=max(err),
                 median_5px_luma_residual=float(np.median(err)),min_interframe_luma=min(dif),
                 max_interframe_luma=max(dif),cut_luma_steps=change)
        tmp.rename(path)
        atomic(stamp,meta)
        print(path,meta['sha256'],meta['bytes'],meta['lufs'],meta['peak'],max(err),min(dif),change)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind',choices=sorted(OUT))
    parser.add_argument('--preview',action='store_true')
    opt=parser.parse_args()
    (preview if opt.preview else finish)(opt.kind,plan(opt.kind))
