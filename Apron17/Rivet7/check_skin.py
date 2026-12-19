"""Audit optional local impact skin without opening Blender or connecting to the GPU."""
import numpy as np
from skin import tape, at, motion_basis, DT, T, B, DX, K, RHO, sample_rings, N, H, YIELD
from kit import sha,load,atomic
from pathlib import Path
from pressure import validate

def area_vector(ring):
    a=ring[:-1]
    b=ring[1:]
    c=np.roll(b,-1,axis=1)
    d=np.roll(a,-1,axis=1)
    return np.stack((np.cross(b-a,c-a),np.cross(c-a,d-a)),axis=0)

def test(track="hero"):
    prefix='out/trials/'+track
    filename=prefix+'.loads'
    info=validate(filename,prefix)
    record=(load("evidence/precision.json")["ledger"] if track=="precision"
            else load("evidence/pressure.json"))
    if info!=record:
        raise ValueError("Contact file mismatch")
    hist=tape(filename)
    finer=tape(filename,4)
    if len(hist)!=240 or len(finer)!=240: raise ValueError("Bad timeline")
    rings=np.array(sample_rings())[:,:,None]
    theta=np.arange(224)*np.pi*2/224
    y,w,bot,top,mid=rings.transpose(1,0,2)
    q=np.stack((w*np.sin(theta),np.broadcast_to(-y,(len(rings),224)),
                 mid+np.where(np.cos(theta)>0,top-mid,mid-bot)*np.cos(theta)),axis=-1)
    basis=motion_basis(q.reshape(-1,3))
    area=area_vector(q)
    cosine=1.; ratio=1.;low=high=error=0.
    wear0=0.;last=None
    for i,((u,w),(fine,_)) in enumerate(zip(hist,finer)):
        if not (np.isfinite(u).all() and np.isfinite(w).all() and (w>=wear0).all()):
            raise ValueError("Nonmonotone accumulated witness map")
        if i<7 and (u.any() or w.any()):raise ValueError("Unexpected pre-impact response")
        wear0=w
        if last is u:continue
        last=u
        displacement=(at(u,basis)[:,None]*basis[2]).reshape(q.shape)
        now=q-displacement
        deformed=area_vector(now)
        norm0=np.linalg.norm(area,axis=-1)
        norm1=np.linalg.norm(deformed,axis=-1)
        cosine=min(cosine,float(np.min((area*deformed).sum(axis=-1)/norm0/norm1)))
        ratio=min(ratio,float(np.min(norm1/norm0)))
        low=min(low,float(u.min()))
        high=max(high,float(u.max()))
        error=max(error,float(abs(fine-u).max()))
    summary=dict(plate_grid=N,dx_m=DX,frequency=2/DT,areal_mass=RHO,tension=T,bending=B,
                 foundation=K,hardening=H,yielding=YIELD,source=info["sha256"],
                 max_inward_m=high,max_outward_m=-low,residual_m=float(hist[-1][0].max()),
                 min_normals_cos=cosine,min_area_fraction=ratio,
                 frame_peak_error_9600Hz_m=error,face_count=len(area.reshape(-1,3)))
    print(summary)
    if not (cosine>.85 and ratio>.5 and high<.16 and -low<.015 and error<.012):
        raise ValueError("Skin quality gates")
    from skin import rim_trace, DS, rim_basis, press_rim, PODS
    trace=rim_trace(filename)
    assert trace.shape==(240,4,128,2) and (trace[:151]==0.).all()
    slopes=np.max(abs((np.roll(trace,-1,axis=2)-trace)/DS))
    assert slopes<.45 and np.max(np.abs(trace))<.12
    summary['inlet']=dict(centres=PODS,channels=['inward','aft'],
            peaks_m=trace.max(axis=(0,2)).tolist(),residual_m=trace[-1].max(axis=1).tolist(),
            max_section_slope=float(slopes))
    sample=np.array([[-10.5,-21.,2.45],[-19.0,-26.,1.745],[-19.,-27.55,1.745],[.5,-21.,2.]])
    new=press_rim(sample,rim_basis(sample),trace[-1])
    assert np.array_equal(new[[0,2,3]],sample[[0,2,3]])
    atomic('evidence/precision_skin.json' if track=="precision" else 'evidence/skin.json',summary)

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("track",nargs="?",choices=("hero","precision"),default="hero")
    test(parser.parse_args().track)
