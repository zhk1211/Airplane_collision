"""Small CPU replay for the exact contact ledger. Does not change frozen trials."""
from pathlib import Path
import tempfile, subprocess as sp, sys, os, numpy as np
from inspect_track import read
from kit import sha,load,atomic
from experiments import params
os.chdir(Path(__file__).resolve().parent)

def validate(path,track="out/trials/hero"):
    raw,meta=read(track)
    q=np.fromfile(path,dtype='<f8').reshape(-1,14)
    if len(q)!=meta["contacts"] or not np.isfinite(q).all():
        raise ValueError("Bad contact ledger")
    f=q[:,0].astype(int)-90
    normal=q[:,7:10]; j=q[:,10]
    lateral=q[:,11:14]
    if np.max(abs(np.linalg.norm(normal,axis=1)-1))>1.e-6:
        raise ValueError("Invalid normal")
    if np.max(np.linalg.norm(lateral,axis=1)-.21*j)>1.e-6:
        raise ValueError("Friction exceeds limit")
    Y=normal[:,1]*j+lateral[:,1]
    result=np.bincount(f,weights=Y,minlength=240)
    residual=np.max(abs(result-raw['J']))
    if residual>1.e-6: raise ValueError("Impulse residual")
    areas={"roof":q[:,3]<0,"column":(q[:,3]>=0)&(q[:,3]<540),
           "girder":(q[:,3]>=540)&(q[:,3]<940),"side_door":q[:,3]>=940}
    def breakdown(mask):
        frameJ=np.bincount(f[mask],weights=Y[mask],minlength=240)
        return dict(records=int(mask.sum()),net_y=float(Y[mask].sum()),
                    normal_sum=float(j[mask].sum()),first=int(f[mask].min()+90),
                    last=int(f[mask].max()+90),peak_frame=int(frameJ.argmax()+90),
                    peak_frame_J=float(frameJ.max()))
    stats=dict(sha256=sha(path),track_hash=sha(str(track)+".bin"),contacts=len(q),
               first_time=float(q[0,2]),residual=float(residual),net_y=float(Y.sum()),
               contributors={k:breakdown(mask) for k,mask in areas.items()},
               aft_19m=breakdown(q[:,5]<-19.))
    return stats

def main():
    root=Path('out/trials')
    path=root/'hero.loads'
    seal=root/'hero.complete'
    if params('hero')!=load(seal)['settings']:
        sys.exit("Only the measured hero settings are supported")
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            stem=Path(tmp)/'pressure'
            sp.run(['clang++','-std=c++17','-O3','pressure.cpp','-o',str(stem)],check=True)
            sp.run([str(stem),str(stem)],check=True,timeout=80)
            for ext in ('.csv','.bin'):
                if sha(stem.with_suffix(ext))!=sha(root/('hero'+ext)):
                    raise ValueError('Replay diverged from hero: '+ext)
            validate(stem.with_suffix('.loads'))
            stem.with_suffix('.loads').rename(path)
    stats=validate(path)
    atomic('evidence/pressure.json',stats)
    print(stats)
if __name__=="__main__":main()
