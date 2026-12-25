"""Secondary marks and ballistic hardware driven by the frozen structural cache.
These are visual tracers; they never modify the mechanical solution or its mass.
"""

import numpy as np
from math import sqrt, sin, cos
from measure import stations


def witness(raw, n, xoff):
    """Accumulate side-of-fuselage scuff ribbons from *near* steel stations.
    Output is in body coordinates; use contact-proxy proximity, not exact contact forces.
    """
    st = stations()
    steel = raw["a"][:, : 94 * n]
    p = steel[:, :, :3]
    x = p[:, :, 0] - xoff
    a = raw["y"][:, None] - p[:, :, 1]
    z = p[:, :, 2]
    width, bot, top = [np.interp(a, st[:, 0], v) for v in st.T[1:]]
    center = np.interp(a, st[:, 0], np.where(st[:, 0] < 2, st[:, 2:4].mean(1), 6.0))
    height = np.where(z > center, top - center, center - bot)
    cosT = (z - center) / height
    theta = np.arctan2(x / width, cosT)
    dist = (np.hypot(x / width, cosT) - 1) * np.minimum(height, width)
    threshold = np.repeat([0.279, 0.199], [54 * n, 40 * n])
    active = (
        (a > 0.24)
        & (a < 36)
        & (abs(x) > 0.51)
        & (dist < threshold[None, :])
        & (dist > -0.02)
        & (z < 9.84)
    )
    active &= np.arange(steel.shape[1])[None, :] % 3 == 1
    streaks = []
    for f in range(1, len(raw)):
        selected = active[f] & active[f - 1]
        for j in np.flatnonzero(selected):
            p0 = np.array([a[f - 1, j], theta[f - 1, j]])
            p1 = np.array([a[f, j], theta[f, j]])
            length = np.linalg.norm((p1 - p0) * [1.0, 3.0])
            if 0.018 < length < 0.54:
                streaks.append((f + 90, p0, p1, j))
    return streaks


def arc(initial, vel, t, radius):
    # Constant acceleration and up to four damped bounces. Closed-form first
    # crossing prevents fast bolts from tunnelling through the concrete.
    x, y, z = initial
    vx, vy, vz = vel
    g = 9.81
    for _ in range(5):
        h = max(0, z - radius)
        dur = (vz + sqrt(vz * vz + 2 * g * h)) / g
        u = min(t, dur)
        x += vx * u
        y += vy * u
        z += vz * u - g * 0.5 * u * u
        if t <= dur:
            return (x, y, max(z, radius)), (vx, vy, vz - g * u)
        z = radius
        vx *= 0.62
        vy *= 0.62
        vz = (g * dur - vz) * 0.289
        t -= dur
        if vz < 0.09:
            break
    return (x, y, radius), (0, 0, 0)


def debris(raw, events, n, hz=75, timed=False):
    rng = np.random.default_rng(1909)
    seeds = []
    counts = dict(section=32, clip=4, foot=17, seam=4, eave=8, rear=9, hinge=3)
    for row in events:
        k = row["kind"]
        f = int(row["frame"])
        birth=(round(2400.*float(row["time"]))+1)/2400. if timed else f
        idx = int(row["index"])
        p = np.array([float(row[c]) for c in "xyz"])
        if k == "section":
            i = idx
        elif k == "clip":
            i = 54 * n + (idx // 2) * n + (idx % 2) * (n - 1)
        elif k == "foot":
            i = (idx - 87) * 6 * n
        else:
            i = None
        vel = (
            (raw["a"][f - 90, i, :3] - raw["a"][f - 91, i, :3]) * hz
            if i is not None
            else np.zeros(3)
        )
        vel = vel / max(1, np.linalg.norm(vel) / 12)
        for j in range(counts[k]):
            mode = "bolt" if j == 0 and k != "section" else "flake"
            if k == "foot" and j > 1:
                mode = "grit"
            r = 0.026 if mode == "bolt" else rng.uniform(0.009, 0.042)
            delta = rng.normal(size=3) * [0.069, 0.072, 0.054]
            v = rng.normal(size=3) * [1.9, 1.31, 1.8] + vel * 0.59
            if k == "foot":
                v[2] = abs(v[2]) + 0.67
            if k == "section":
                v[1] += 2
            color = int(rng.integers(6))
            seeds.append(
                (mode, birth, p + delta, v, r, float(rng.uniform(-16.0, 16.0)), color, 4.0)
            )
        if k in ("section", "foot"):
            for j in range(14 if k == "section" else 6):
                v = vel * 0.56 + rng.normal(size=3) * [3.42, 2.38, 1.61]
                v[2] += 1.26 if k == "foot" else -0.5
                seeds.append(
                    (
                        "ember",
                        f,
                        p,
                        v,
                        rng.uniform(0.004, 0.009),
                        0.0,
                        0,
                        rng.uniform(0.055, 0.242),
                    )
                )
    # Short glints along the underside only at high horizontal sliding speeds.
    points = raw["a"][:, : 94 * n, :3]
    v = np.diff(points, axis=0) * float(hz)
    hot = (points[1:, :, 2] < 0.145) & (np.linalg.norm(v[:, :, :2], axis=2) > 7)
    for i, j in zip(*np.where(hot)):
        if rng.random() > 0.108:
            continue
        for _ in range(3):
            u = v[i, j] * 0.58 + rng.normal(size=3) * [1.3, 1.3, 0.52]
            u[2] = abs(u[2]) + 0.13
            seeds.append(
                (
                    "ember",
                    91 + i,
                    points[i + 1, j],
                    u,
                    rng.uniform(0.005, 0.011),
                    0.0,
                    0,
                    rng.uniform(0.062, 0.21),
                )
            )
    return seeds


def spall(raw,ledger,xoff,steps=32,timed=False):
    """Sparse secondary paint and zinc flakes weighted by *measured* tangential
    contact. Sample impulse, not the count of solver iterations. This is a
    one-way visual layer, distinct from the physically detached steel members.
    """
    hits=np.fromfile(ledger,dtype='<f8').reshape(-1,14)
    rng=np.random.default_rng(5508)
    J=hits[:,10]
    JT=np.linalg.norm(hits[:,11:],axis=1)
    fired=(rng.random(len(J))<np.minimum(.28,JT*.0032))&(J>6.0)
    # Include the onset of a strong local shear pulse even if the random sample
    # missed it. No points without a positive contact multiplier.
    for f in np.unique(hits[:,0]):
        ids=np.flatnonzero(hits[:,0]==f)
        j=ids[JT[ids].argmax()]
        if JT[j]>19:fired[j]=True
    seeds=[]
    for j in np.flatnonzero(fired):
        h=hits[j];f=int(h[0]);i=f-90
        a=h[1]/steps
        y=(1.-a)*raw['y'][i-1]+a*raw['y'][i]
        normal=h[7:10]
        slip=h[11:14]/max(1.e-6,JT[j])
        p=h[4:7]+[xoff,y,0.]+normal*.027
        strength=min(1.,np.sqrt(JT[j]/39.))
        # Velocity at the sliding contact plus a gentle outward ejection.
        launch=np.array([0.,raw["v"][i]*.81,0.])+normal*(2.+2.67*strength)-slip*2.7
        vel=launch+rng.normal(size=3)*[1.82,1.52,1.68]
        size=float(rng.uniform(.0051,.021)*(.73+.73*strength))
        appearance=int(rng.choice([2,4,5,6,6,6,7,8]))
        seeds.append(('flake',float(h[2]) if timed else f,p,vel,size,float(rng.uniform(-22,22)),appearance,4.0))
        # A few short glints at ferrous hardware in contact with an inlet rim.
        # Avoid fire, trails from open air, and showers from every clip.
        if JT[j]>14. and abs(h[4])>7.5 and -h[5]>19 and h[6]>1. and rng.random()<.27:
            for _ in range(2):
                v=launch+normal*rng.uniform(1.,4.)+rng.normal(size=3)*[1.9,1.6,2.1]
                seeds.append(('ember',f,p,v,float(rng.uniform(.003,.006)),0.,0,float(rng.uniform(.044,.144))))
    return seeds


def scoring(ledger,steps=32):
    """Trace sliding steel in the barrel's curved material coordinates. Match
    contact stations by member and proximity; never connect distant hits."""
    hits=np.fromfile(ledger,dtype='<f8').reshape(-1,14)
    x,y,z=hits[:,4:7].T-.045*hits[:,7:10].T
    a=-y
    st=stations()
    w,low,top=[np.interp(a,st[:,0],h) for h in st.T[1:]]
    h=np.where(z>6.,top-6.,6.-low)
    fy=x/w;fx=(z-6.)/h
    radius=np.hypot(fy,fx)
    theta=np.arctan2(fy,fx)
    shear=np.linalg.norm(hits[:,11:],axis=1)
    good=(a>5.52)&(a<35.)&(abs(radius-1)<.022)&(shear>.35)&(z>3.81)
    tracks={}
    for i in np.flatnonzero(good):
        f,k,_,edge=hits[i,:4]
        tick=int((f-97)*steps+k)
        uv=np.array([a[i],theta[i]])
        candidates=tracks.setdefault(edge,[])
        closest=None
        dist=.30
        for trace in reversed(candidates):
            t0,u0,_,_=trace[-1]
            if tick<=t0 or tick-t0>67:continue
            u,v=uv-u0
            L=np.hypot(u,v*3.25)
            if L<dist:
                closest=trace;dist=L
        if closest is None:
            closest=[];candidates.append(closest)
        closest.append((tick,uv,int(f),shear[i]))
    out=[]
    for edge,groups in tracks.items():
        for trace in groups:
            if len(trace)<2:continue
            first=trace[0][1]
            accum=0.
            for tick,uv,f,strength in trace[1:]:
                accum+=strength
                u,v=uv-first
                if np.hypot(u,v*3.25)<.048:continue
                if accum>4. and abs(u)>.016:
                    out.append((f,first,uv,int(edge)))
                first=uv;accum=0.
    return sorted(out,key=lambda item:item[0])
