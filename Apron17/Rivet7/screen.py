"""Read existing movies only: timeline QA, loudness and cadence, paired stills.
No scene construction. Usage: python3 screen.py TAG [...]. Metrics in out/review/.
"""
import argparse,csv
from pathlib import Path
from post import ff,stage,source,frames,sha,load,atomic,loud,sp,re,np,Image,ImageDraw,ImageFont,label
from inspect_track import read

def verify(path,n,fps,w,h,audio=True):
    read0=ff.read_frames(str(path))
    meta=next(read0);read0.close()
    if abs(meta["duration"]-n/fps)>.05 or meta["size"]!=(w,h) or abs(meta['fps']-fps)>.01:
        raise ValueError("Unexpected file metadata for "+str(path))
    if audio and meta.get("audio_codec")!="aac":
        raise ValueError("Missing AAC")
    p=sp.run([ff.get_ffmpeg_exe(),"-v","error","-xerror","-i",str(path),"-map","0:v:0","-map","0:a:0?",
              "-f","null","-","-progress","pipe:1"],text=True,check=True,capture_output=True)
    if "progress=end" not in p.stdout or int(re.findall(r"^frame=(\d+)",p.stdout,re.M)[-1])!=n:
        raise ValueError("Incomplete decode: "+str(path))
    result=dict(width=w,height=h,fps=fps,n=n,seconds=meta["duration"],codec=meta["codec"],
                sha256=sha(path),bytes=Path(path).stat().st_size)
    if audio:
        result.update(loud(path))
        wav=sp.check_output([ff.get_ffmpeg_exe(),'-v','error','-i',str(path),'-map','0:a:0',
                  '-ac','2','-ar','48000','-f','f32le','-'])
        snd=np.frombuffer(wav,dtype='<f4').reshape(-1,2)
        if abs(len(snd)/48000-n/fps)>.05 or not np.isfinite(snd).all():
            raise ValueError("Audio duration or data")
        result["audio_channels_rms"]=np.sqrt(np.mean(snd.astype(float)**2,axis=0)).round(6).tolist()
        result["silent_chunks"]=sum(int(np.max(abs(c))<.0002) for c in np.array_split(snd,40))
        if result["peak"]>0 or result["silent_chunks"]:
            raise ValueError("Clipped or missing sound")
    return result

def summarize(tag):
    path=source(tag)
    where=stage(tag)
    plan=load(where/'manifest.json')
    receipt=load(where/'receipt.json')
    if not plan['audio']:raise ValueError("Use a full cut")
    seq=plan['timeline']
    if len(seq)!=240 or [v[2] for v in seq]!=list(range(90,330)):raise ValueError("Non-contiguous cut")
    result=verify(path,240,30,plan['width'],plan['width']*9//16)
    if receipt['remote']['mp4']!=result['sha256'] or receipt["remote"]["signature"]!=sha(where/'manifest.json'):
        raise ValueError("Take and receipt disagree")
    dst=Path("out/review",tag)
    dst.mkdir(parents=True,exist_ok=True)
    hist=[];picks=[]
    for i,image in enumerate(frames(path)):
        k,camera,f=seq[i]
        L=np.asarray(image.resize((384,216),Image.Resampling.BOX).convert('L'),dtype=np.float32)
        if i==0 or seq[i-1][1]!=camera:
            hist.append(dict(angle=camera,start=f,last=f,level=[],change=[],curvature=[],clipped=[]))
            picks.extend([i-1,i] if i else [0])
        record=hist[-1]
        record["last"]=f;record["level"].append(float(L.mean()))
        record["clipped"].append(float(np.mean(L>249)))
        if f>record["start"]:
            record["change"].append(float(np.mean(np.abs(prev-L))))
        if f>=record["start"]+2:
            record["curvature"].append(float(np.mean(np.abs(L-2*prev+prior))))
        prior=prev if i else None
        prev=L
    shots=[]
    for h in hist:
        d=h['change']
        if min(d)<.01:raise ValueError("Duplicated adjacent frame")
        shots.append(dict(view=h['angle'],start=h['start'],end=h['last'],brightness_range=[round(min(h['level']),1),round(max(h['level']),1)],
                 peak_clipping=round(max(h['clipped']),5),interframe_min=round(min(d),3),interframe_max=round(max(d),3),
                 max_shift_frame=h['start']+1+int(np.argmax(d)),curvature_median=round(float(np.median(h['curvature'])),3)))
    result["shots"]=shots
    result["remote_s"]=receipt["remote"]["elapsed"]
    result["cycles_s"]=receipt["remote"]["render_s"]
    result["spp"]=plan["samples"]
    result["render_signature"]=receipt["remote"]["signature"]
    result["track"]=seq[0][0]
    result["clock"]="C / 300 Hz" if plan.get("chronograph") else "F / 30 to 75 Hz"
    atomic(dst/"quality.json",result)
    print(tag,'full decode passed',result["n"], result["peak"],result["lufs"],shots)
    picks=sorted(set(picks+[239]))
    if len(picks)>2:
        w=560;h=315
        pair=Image.new("RGB",(2*w,h*(len(picks)-2)//2))
        for i,img in enumerate(frames(path)):
            if i in picks[1:-1]:
                j=picks.index(i)-1
                q=img.resize((w,h),Image.Resampling.LANCZOS)
                label(q,f"{seq[i][1]}   {('C' if plan.get('chronograph') else 'F')}{seq[i][2]}")
                pair.paste(q,(w*(j%2),h*(j//2)))
        pair.save(dst/"cuts.jpg",quality=96)
    return result

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tags',nargs='+')
    for tag in parser.parse_args().tags:summarize(tag)
