"""High-speed insert: a smooth optical rail, and rest-space fracture faces.

Only for the C05 insert. Optics and surface presentation are one-way. In
particular, the material points stored by the solver are never displaced here.
"""
import numpy as np

from sweep import profiles, section_data, unit

# 300 Hz time grid. Goals approximate the framing of both the end plate at
# 7.32 m and the (lower) column cross-section, never a target for the dynamics.
KEYS = np.array([
    [-30,   .24, -.12, 6.29],
    [  0,   .16,  .04, 6.37],
    [ 24,   .07,  .38, 6.42],
    [ 58,  -.09, 1.57, 6.31],
    [ 80,  -.29, 2.12, 5.97],
    [105,  -.83, 2.93, 5.40],
    [135, -1.72, 3.38, 4.77],
    [155, -2.39, 3.72, 4.36],
    [186, -3.19, 3.87, 4.34],
    [220, -3.94, 3.47, 4.47],
    [239, -4.48, 3.06, 4.62],
    [276, -5.35, 2.37, 4.99],
])
SLOPE = np.gradient(KEYS[:, 1:], KEYS[:, 0], axis=0)
OPTICS = {
    # eye, travel, starting/ending focal lengths, target bias
    "MA": ((-8.48, 10.24, 5.27), (-2.87, -.68, -.90), 68., 54., (.03, .00, .00)),
    "MB": ((-5.24, 12.48, 6.49), (-3.07, .18, -1.66), 67., 63., (.14, .00, .00)),
    "MC": ((-11.62, 6.98, 3.28), (-1.49, 2.51, -.21), 72., 58., (-.21, .08, -.04)),
    "MD": ((-7.37, 11.17, 4.78), (-3.13, .00, .05), 59., 49., (.19, .02, -.10)),
    "ME": ((-7.59, 10.82, 4.21), (-3.38, .25, .09), 105., 67., (.02, .00, .03)),
    "MG": ((-3.23, 12.06, 5.21), (-3.82, 1.07, .35), 87., 72., (.33, -.02, -.09)),
    "MH": ((-6.02, 10.71, 3.26), (-3.12, .91, -.39), 80., 57., (.11, -.03, -.08)),
    "MJ": ((-2.37, 10.13, 5.41), (-5.58, 2.66, -.36), 121., 66., (.21, -.03, -.23)),
    "MK": ((-1.11, 12.21, 6.05), (-6.77, .08, -.89), 130., 73., (.19, -.04, -.12)),
    "MF": ((-6.43, 11.61, 6.21), (-2.49, -.31, -1.28), 121., 75., (.12, .00, .09)),
}


def pose(code, frame, y=None):
    i = frame - 90
    if not 0 <= i < 240:
        raise ValueError("C05 time outside the insert")
    k = np.searchsorted(KEYS[:, 0], i, side="right")-1
    h = KEYS[k+1, 0] - KEYS[k, 0]
    s = (i - KEYS[k, 0]) / h
    curve = (1-s)**2 * ((1+2*s)*KEYS[k, 1:] + h*s*SLOPE[k])
    curve += s*s * ((3-2*s)*KEYS[k+1, 1:] - h*(1-s)*SLOPE[k+1])
    eye, move, wide, end, bias = OPTICS[code]
    t = (i+14) / 268
    q = t*t*(3-2*t)
    z = q
    if code in ("ME","MF"):
        # The tight alternatives start at the plate, tilt down along C05
        # and widen only after the lower section has filled the frame.
        x = np.clip((i-50)/76,0.,1.)
        y0 = np.clip((i-128)/60,0.,1.)
        scale = 1. if code=="MF" else .6
        curve[2] += scale*(.30-.59*x*x*(3-2*x)+.27*y0*y0*(3-2*y0))
        z = np.clip((i-126)/119,0.,1.)
        z = z*z*(3-2*z)
    if code in ('MG','MH','MJ','MK'):
        s0=np.clip((i-20)/44,0.,1.);s0=s0*s0*(3-2*s0)
        s1=np.clip((i-70)/62,0.,1.);s1=s1*s1*(3-2*s1)
        s2=np.clip((i-125)/88,0.,1.);s2=s2*s2*(3-2*s2)
        curve[0]+=(1-s0)*(.31 if code in ('MK','MJ') else .09)
        curve[2]+=(s0-s1)*(.51 if code in ('MK','MJ') else .22)-.20*(1-s0)-.12*(s1-s2)
        if code=='MJ':
            # Open up quickly after the first glass front, then hold the fracture.
            z=.38*s0+.62*s2
        if code=='MK':
            z=.22*s0+.78*s2
    return tuple(eye + q*np.array(move)), tuple(curve + bias), wide + z*(end-wide)


def project(code, frame, xyz):
    eye, target, focal = pose(code, frame)
    a = unit(np.subtract(target, eye))
    r = unit(np.cross(a, [0., 0., 1.]))
    up = np.cross(r, a)
    delta = np.subtract(xyz, eye)
    dist = delta @ a
    return np.stack([.5+(delta@r)/dist*focal/36.,
                     .5-(delta@up)/dist*focal/20.25, dist], axis=-1)


def directors(a):
    t = unit(a[..., 3:6].astype(float) - a[..., :3])
    u = unit(a[..., 6:9] - np.sum(a[..., 6:9]*t, -1, keepdims=True)*t)
    return np.stack((u, np.cross(t, u), t), axis=-2)


class Lips:
    """Preserve the bent miter rather than replacing it with two square cuts.

    The last common ring is attached in local coordinates to the segment
    above and below the split. The faces retain a few mm of irregular loss,
    and a small *visual* edge crimp develops with the damage before release.
    Neither detail contributes to energy or mass. No blend across the gap.
    """
    def __init__(self, raw, detail=None):
        a = raw["a"]
        self.local = {}
        self.faces = {}
        if detail:
            with np.load(detail,allow_pickle=False) as db:
                self.brackets=db["stations"]
                self.poses=db["y"]
                measured={int(r[0]): r[3:].reshape(2,3,3) for r in db["faces"]}
            if self.brackets.shape!=(478,1125,11):
                raise ValueError("Mismatched shutter cache")
        self.joints = np.flatnonzero(a[-1, :540, 10] > .5)
        for idx in self.joints:
            if idx % 60 == 0:
                raise ValueError("Unexpected cut at end of column")
            i = np.arange(20)
            loss = .0044 + .0026*np.sin(i*3.15 + idx*.29)**2
            if detail:
                # The exact limiting material frames at the substep of split
                # (for the contact-refined study, not the 300 Hz insert).
                self.faces[idx]=measured[idx][:,2,:]
                parts=[]
                for sign,(u,v,t) in zip((-1,1),measured[idx]):
                    lip,_=self.ring(idx,1.,u,v,t)
                    parts.append(lip+sign*loss[:,None]*t)
                self.local[idx]=np.stack(parts)
                continue
            last = int(np.argmax(a[:, idx, 10])) - 1
            _, u, v, t, _, _ = section_data(a[last], 10)
            ring, _ = self.ring(idx, float(a[last,idx,9]), u[idx,0], v[idx,0], t[idx,0])
            # Each lip keeps the pre-cut orientation in its own material frame.
            axes = directors(a[last,idx-1:idx+1])
            self.local[idx] = np.stack([(ring + sign*loss[:,None]*t[idx,0])@R.T
                                        for sign,R in zip((-1,1), axes)])
            self.faces[idx] = axes@t[idx,0]

    def window(self, frame, index):
        """Return a chord in object space, never crossing a fracture event."""
        x = frame[:, :11]
        left = self.brackets[2*index-1] if index>0 else x
        right = self.brackets[2*index] if index<239 else x
        if not np.array_equal(x[:,10],left[:,10]):
            left=x
        if not np.array_equal(x[:,10],right[:,10]):
            right=x
        span=.25*((left is not x)+(right is not x))
        if span <= 0:
            raise ValueError("No compatible motion stencil")
        return left,right,span

    @staticmethod
    def ring(idx, d, u, v, t):
        x0, y0 = profiles(10)
        x = x0[idx, 0]
        y = y0[idx, 0]
        perimeter = np.arange(20)
        # A millimetric curl in the flange and the meandering future edge are
        # attached to material space. The centre-line does not change.
        s = d*d*(3.-2.*d)
        jag = (.0026*np.sin(.63*idx+3.17*perimeter)
               + .00165*np.cos(.8*idx+.91*perimeter))[:,None]
        wave = .0055 * (x/.115)**2 * np.sin(.69*idx + y*11.31)
        return x*u + (y+s*wave)*v + s*jag*t, t

    def apply(self, samples, payload):
        vertices, _, _, _, fields = payload
        rings = vertices.reshape(-1, 3, 20, 3)
        _, rs, ss, ts, _, _ = fields
        # The end plate is 144 mm inboard from the nominal force node. Do
        # not extrude the I-section past that plate through the column web.
        # This is an optical trim, not a modification of the collision model.
        for tips,end,other in ((slice(540,940,10),0,2),(slice(549,940,10),2,0)):
            anchor=rings[tips,end].copy()
            middle=rings[tips,1].copy()
            rings[tips,end]=.04*anchor+.96*middle
            rings[tips,1]=.52*middle+.48*rings[tips,other]
        for j in self.joints:
            if samples[j,10] > .5:
                rot = directors(samples[j-1:j+1])
                move = self.local[j] @ rot
                rings[j-1,2] = samples[j-1,3:6] + move[0]
                rings[j,0] = samples[j,:3] + move[1]
            else:
                ring, _ = self.ring(j, samples[j,9], rs[j,0], ss[j,0], ts[j,0])
                rings[j-1,2] = rings[j,0] = samples[j,:3] + ring
        return payload
