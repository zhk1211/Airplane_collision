"""Check the 300 Hz readout, one-way plate solver and torn-tip continuity."""
from pathlib import Path
import numpy as np
from audit import director_singularities
from inspect_track import read
from kit import sha, atomic, load
from measure import loft
from sweep import sweep, unit
from macro import OPTICS, pose, project, Lips, directors
from skin import tape
from chronograph import validate, STEM


def optical_clearance(data, key):
    ixs = np.arange(240)
    # The freed upper piece and lower stub; host fitting and facing beam seat.
    a = data['a']
    pts = np.stack([a[:,259,:3], a[:,258,3:6], a[:,264,:3], a[:,750,:3]], axis=1)
    cam = np.array([pose(key,90+i)[0] for i in ixs])
    samples = np.linspace(.01,.993,96)
    ray = cam[:,None,None,:]+(pts-cam[:,None,:])[:,:,None,:]*samples[None,None,:,None]
    seen = loft(ray, data['y'][:,None,None], .44).max(axis=2) < .005
    coords = np.stack([project(key, i+90, x) for i,x in enumerate(pts)])
    valid = (coords[:,:,0]>.04)&(coords[:,:,0]<.96)&(coords[:,:,1]>.05)&(coords[:,:,1]<.95)
    assert (coords[:,:,2]>0).all()
    fraction = np.logical_and(valid,seen)
    return dict(seen_fracture_pair=int(fraction[:,0:2].all(axis=1).sum()),
                seen_clip_pair_first_82=int(fraction[:82,2:4].all(axis=1).sum()),
                projected_centre_delta_after_20ms_px_1080=round(float(np.linalg.norm(
                    (coords[141,0,:2]-coords[141,1,:2])*[1920,1080])),2),
                aperture_depth_min_m=float(np.min(coords[:,:2,2])))


def replay_test():
    a = tape("out/trials/hero.loads")
    b = tape("out/trials/c05.loads", high_speed=True)
    common = [(0,4), (10,5)] + list(zip(range(20,240,4),range(6,61)))
    assert len(a) == len(b) == 240
    err = [max(float(abs(a[f][ch]-b[i][ch]).max()) for i,f in common) for ch in [0,1]]
    assert err == [0., 0.]
    return dict(frames=len(common), displacement_m=err[0], wear_error=err[1])


def clearance(normal, points):
    a = points[258,2]
    b = points[259,0]
    return np.min(b@normal)-np.max(a@normal)


def surface(raw):
    lips = Lips(raw)
    gaps = []
    default = []
    x = raw["a"]
    j = 259
    k = int(np.argmax(x[:,j,10]))
    inside = 0
    peak = 0.
    counts = 0
    new_front = []
    # Measure local front/back *cross-section* separation, not an assertion
    # of full-scene collision freedom. C06 is on the hidden side of the nose.
    for i,a in enumerate(x):
        b = sweep(a)
        if k <= i < k+16:
            axes = directors(a[j-1:j+1])
            normal = unit(np.einsum('sj,sjk->sk',lips.faces[j],axes).mean(axis=0))
            default.append(clearance(normal, b[0].reshape(-1,3,20,3)))
        v, faces, caps, mats, fields = lips.apply(a,b)
        assert np.isfinite(v).all()
        d = loft(v, raw["y"][i], .44)
        peak = max(peak,float(d.max()))
        inside += int((d>0).sum())
        counts += len(d)
        ring = v.reshape(-1,3,20,3)
        if k <= i < k+16:
            gaps.append(clearance(normal, ring))
        for idx in lips.joints:
            if not a[idx,10]:
                assert np.array_equal(ring[idx-1,2],ring[idx,0])
            # Every visible side quad around the new edges must still have
            # positive area and both triangles facing the same hemisphere.
            for seg in (idx-1,idx):
                q = v[faces[40*seg:40*(seg+1)]]
                n0 = np.cross(q[:,1]-q[:,0], q[:,2]-q[:,0])
                n1 = np.cross(q[:,2]-q[:,0], q[:,3]-q[:,0])
                assert np.min((unit(n0)*unit(n1)).sum(axis=1)) > .3
        if i == 0 or np.any(a[:,10]!=x[i-1,:,10]):
            new_front.append([i,len(caps)])
            z = np.vstack([np.column_stack([p.ravel(), np.roll(p,-1,axis=1).ravel()])
                           for p in (faces,caps)]).astype(np.int64)
            u = np.sort(z[:,0]*len(v)+z[:,1])
            w = np.sort(z[:,1]*len(v)+z[:,0])
            assert np.array_equal(u,w) and np.min(np.diff(u))>0
        assert mats.shape == (len(caps)+len(faces),)
    assert min(gaps)>0.
    return dict(vertex_tests=counts, intrusion_vertices=inside, worst_loft_m=peak,
                cut_topology=new_front, first_pair_indices=[k,k+15],
                default_axis_margin_mm=np.round(np.array(default)*1000,3).tolist(),
                miter_axis_margin_mm=np.round(np.array(gaps)*1000,3).tolist(),
                continuity=director_singularities(x,10))


def main():
    validate(STEM)
    info = load("evidence/chrono.json")
    if any(sha(STEM.with_suffix(e))!=stamp for e,stamp in info["sha"].items()):
        raise ValueError("High-speed output not verified")
    data, _ = read(str(STEM))
    stats = dict(sha256=sha(STEM.with_suffix(".bin")),
                 camera={key:optical_clearance(data,key) for key in OPTICS},
                 surface=surface(data), skin=replay_test())
    print(stats)
    atomic("evidence/chrono_surface.json",stats)


if __name__ == "__main__":
    main()
