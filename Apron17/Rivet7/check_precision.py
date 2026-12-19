"""Check the final I-sections, measured faces, shutter and collar clearance.

Reads only frozen numerical data. No scene renderer or network. Measures the
loft, not all accessories, and only on the reported samples.
"""
import numpy as np

from audit import director_singularities
from inspect_track import read
from kit import load, sha, atomic
from macro import Lips, directors
from measure import loft
from sweep import sweep, transport, unit, dot
from precision import OUT


def angular(a,b):
    A=directors(a)
    B=directors(b)
    carried=transport(A[:,0],A[:,2],B[:,2])
    s=dot(np.cross(carried,B[:,0]),B[:,2])
    c=dot(carried,B[:,0])
    return np.abs(np.arctan2(s,c)).ravel()


def check():
    frozen=load("evidence/precision.json")
    assert all(sha(OUT.with_suffix(e))==v for e,v in frozen["sha"].items())
    data,_=read(str(OUT))
    raw=data["a"]
    caps=Lips(data,OUT.with_suffix(".detail"))
    fps=30
    one=[]
    sizes=[]
    clipped=0
    initial_min=0.
    deepest=0.
    samples=0
    before=[]
    after=[]
    min_cos=1.
    thetas=[]
    min_area=1.e6
    max_ratio=0.
    for i, frame in enumerate(raw):
        left,right,span=caps.window(frame,i)
        assert (left[:,10]==frame[:,10]).all() and (right[:,10]==frame[:,10]).all()
        if span==.25:one.append(i+90)
        new=angular(left[:940],right[:940])
        thetas.append(new)
        prev=frame if i==0 or (raw[i-1,:,10]!=frame[:,10]).any() else raw[i-1]
        nxt=frame if i==239 or (raw[i+1,:,10]!=frame[:,10]).any() else raw[i+1]
        oldspan=int(prev is not frame)+int(nxt is not frame)
        if oldspan:
            before.append(angular(prev[:940],nxt[:940])*(fps/oldspan))
            after.append(new*(fps/span))
        v,faces,ends,mats,fields=caps.apply(frame,sweep(frame))
        if not np.isfinite(v).all():raise ValueError("Nonfinite")
        cells=v.reshape(940,3,20,3)
        for j in caps.joints:
            if not frame[j,10]:
                assert np.array_equal(cells[j-1,2],cells[j,0])
        markers=frame[540:940:10,:3]
        dist=np.linalg.norm(cells[540:940:10,0].mean(axis=1)-markers,axis=1)
        max_ratio=max(max_ratio,float(np.max(abs(dist/.144-1.))))
        active=faces.reshape(940,40,4)[np.r_[caps.joints,caps.joints-1,540:940:10,549:940:10]]
        q=v[active.reshape(-1,4)]
        n0=np.cross(q[:,1]-q[:,0],q[:,2]-q[:,0])
        n1=np.cross(q[:,2]-q[:,0],q[:,3]-q[:,0])
        min_cos=min(min_cos,float(dot(unit(n0),unit(n1)).min()))
        min_area=min(min_area,float(np.linalg.norm(n0,axis=-1).min()),float(np.linalg.norm(n1,axis=-1).min()))
        sd=loft(v,data["y"][i],.44)
        deepest=max(deepest,float(sd.max()))
        clipped+=int((sd>0).sum())
        samples+=len(v)
        initial_min=min(initial_min,float(v[:,2].min()))
        if i==0 or np.any(frame[:,10]!=raw[i-1,:,10]):
            sizes.append([i+90,len(ends)])
            z=np.vstack([np.column_stack([p.ravel(),np.roll(p,-1,axis=1).ravel()])
                         for p in (faces,ends)]).astype(np.int64)
            u=np.sort(z[:,0]*len(v)+z[:,1])
            w=np.sort(z[:,1]*len(v)+z[:,0])
            assert np.array_equal(u,w) and np.min(np.diff(u))>0
    assert max_ratio<.002
    assert samples==13536000 and len(sizes)==8 and sizes[-1][1]==112
    summary=dict(track=sha(OUT.with_suffix(".bin")),vertex_checks=samples,
            deepest_loft_m=deepest, inside=clipped, min_floor_m=initial_min, closures=sizes,
            smallest_quad_normal_cosine=min_cos, min_twice_triangle_area_m2=min_area,
            max_trim_length_deviation_m=max_ratio*.144, one_sided_frames=one,
            max_bracket_angle_deg=float(np.degrees(np.max(thetas))),
            max_secant_whole_frame_rad_s=float(np.max(before)),
            max_secant_measured_window_rad_s=float(np.max(after)),
            centre_to_centre=director_singularities(raw,10))
    print(summary,flush=True)
    if min_cos<.25 or np.max(thetas)>1.5 or deepest>.015 or initial_min<-.025:
        raise ValueError("Inspect the geometry before release")
    atomic("evidence/precision_surface.json",summary)
    atomic(OUT.with_suffix(".surface.json"),summary)


if __name__=="__main__":
    check()
