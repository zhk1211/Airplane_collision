"""Visual hardware tied to the frozen, reduced-order steel solution.
No extra force or mass is transferred to the steel, aircraft or glass.
Lengths in metres, secondary particle ages in physical seconds.
"""
from functools import lru_cache
import numpy as np
from witness import debris,spall

BORES=tuple((x,y) for x in (-.045,.045) for y in (-.035,.035))

@lru_cache(None)
def plate():
    """Closed 150 x 170 x 10 mm end plate with 4 through bores.
    The cells share edges, including the central vertex. The 1.3 mm
    dressed entrance is a separate finish, not a decal on a solid wall.
    """
    vertices=[];index={};faces=[];rims=[]
    def vert(x):
        key=tuple(np.round(x,10))
        if key not in index:
            index[key]=len(vertices);vertices.append(key)
        return index[key]
    count=16
    def join(l,h,sink,reverse=False):
        for j in range(count):
            k=(j+1)%count
            q=(l[j],l[k],h[k],h[j])
            sink.append(q[::-1] if reverse else q)
    exposed={}
    for x,y in BORES:
        lo=np.minimum(0.,[np.sign(x)*.075,np.sign(y)*.085])
        hi=np.maximum(0.,[np.sign(x)*.075,np.sign(y)*.085])
        rect=np.array([lo,[hi[0],lo[1]],hi,[lo[0],hi[1]]])
        h=np.arange(4)[:,None]*.25
        outside=np.concatenate([(1.-h)*a+h*b for a,b in zip(rect,np.roll(rect,-1,axis=0))])
        # Radial ordering at the corners permits off-centre drilling.
        # Use equal-angle bore vertices, not rays to the corner subdivisions.
        angles=np.arange(count)*2.*np.pi/count-3.*np.pi/4.
        directions=np.column_stack([np.cos(angles),np.sin(angles)])
        ring=lambda r,t:[vert((a,b,t)) for a,b in [x,y]+r*directions]
        outer=[];inner=[]
        for sign in (-1,1):
            face=[vert((a,b,.005*sign)) for a,b in outside]
            mouth=ring(.0123,.005*sign)
            bore=ring(.011,.0037*sign)
            join(face,mouth,faces,sign<0)
            join(mouth,bore,rims,sign<0)
            outer.append(face);inner.append(bore)
        join(*inner,faces,True)
        low,high=outer
        for j in range(count):
            k=(j+1)%count
            if (low[k],low[j]) in exposed:del exposed[low[k],low[j]]
            else:exposed[low[j],low[k]]=(low[j],low[k],high[k],high[j])
    faces.extend(exposed.values())
    return np.array(vertices),np.array(faces,'i'),np.array(rims,'i')

def batches(raw,rows,n,path,offset):
    # Every emitter uses the same master steel clock in either edit. Remove
    # *all* decorative sparks; the timed iron ledger is the only hot source.
    parts=debris(raw,rows,n,75,timed=True)+spall(raw,path,offset,32,timed=True)
    hardware=[p for p in parts if p[0] in ('bolt','grit')]
    chips=Coating([p for p in parts if p[0]=='flake'])
    return hardware,chips

def clock(frame,first=None):
    return (first+frame-90)/300. if first is not None else (
        (frame-90)/30. if frame<=96 else .2+(frame-96)/75.)

class Coating:
    """Cold secondary flakes: persistent ragged profiles on a damped trajectory.
    Spin about arbitrary axes, not all edge-on thin rectangles. Compute an
    analytic position/velocity pair on either playback clock, no birth before
    the corresponding structural substep. Ignore fly-back onto other bodies.
    """
    n=7
    def __init__(self,records):
        k=len(records)
        if not k:raise ValueError('Missing steel coating samples')
        rng=np.random.default_rng(389113)
        _,birth,p,v,r,spin,kind,_=zip(*records)
        self.birth=np.array(birth)
        self.p=np.array(p)
        self.v=np.array(v)
        self.kind=np.array(kind)
        self.relax=rng.uniform(.237,.679,k)
        self.spin=np.array(spin)*1.82
        self.axis=rng.standard_normal((k,3))
        self.axis/=np.linalg.norm(self.axis,axis=1,keepdims=True)
        self.tilt=rng.uniform(-2.8,2.8,k)
        # Seven fixed sectors with independent radial cuts and a pressed
        # centre. The thin back face shares the same jagged silhouette.
        s=np.arange(self.n)[None,:]
        theta=(s+rng.uniform(-.27,.27,(k,self.n)))*2*np.pi/self.n
        size=rng.uniform(.27,.62,(k,1))*np.asarray(r)[:,None]
        radius=size*rng.uniform(.46,1.,(k,self.n))
        x=radius*np.cos(theta)*rng.uniform(.41,.92,(k,1))
        y=radius*np.sin(theta)
        z=size*(rng.uniform(-.077,.077,(k,self.n))+.194*np.abs(np.cos(theta+.87)))
        ring=np.stack([x,y,z],axis=2)
        surf=np.concatenate((ring,np.zeros((k,1,3))),axis=1)
        self.points=np.concatenate((surf,surf.copy()),axis=1)
        self.points[:,self.n+1:,2]-=np.minimum(.00065,.062*size)
        self.radius=np.linalg.norm(self.points,axis=2).max(1)
        self.p[:,2]=np.maximum(self.p[:,2],self.radius)
        self.g=np.array([0.,0.,-9.81])
        self.velocity=self.relax[:,None]*self.g
        self.speed=self.v-self.velocity
        # First floor crossing of the bounding sphere. The initial lift
        # can briefly be positive. The descending root is unique. Capture
        # the final, dry fleck on the floor rather than deleting it.
        lo=np.zeros(k);hi=np.full(k,20.)
        for _ in range(40):
            h=.5*(lo+hi)
            z0=self.p[:,2]-self.radius-self.relax*np.expm1(-h/self.relax)*self.speed[:,2]+h*self.velocity[:,2]
            lo=np.where(z0>0,h,lo);hi=np.where(z0>0,hi,h)
        self.stop=hi
        if np.max(hi)>=20.:raise ValueError('Unbounded chip flight')
        self.profile=[]
        t=self.n+1
        for i in range(self.n):
            j=(i+1)%self.n
            self.profile.extend([[t-1,i,j],[2*t-1,t+j,t+i],[j,i,i+t],[j,i+t,j+t]])
        self.profile=np.array(self.profile,'i')

    def pose(self,when):
        t=when-self.birth
        # Linear drag is a low-order visual model. Settle on first impact;
        # test signed altitude analytically, not at a fixed frame count.
        a=np.clip(t,0.,self.stop)
        k=np.exp(-a/self.relax)
        pos=self.p+(self.relax*(1.-k))[:,None]*self.speed+a[:,None]*self.velocity
        settled=t>=self.stop
        inds=np.flatnonzero(t>=0.)
        if not len(inds):return inds,None,None
        P=self.points[inds]
        axis=self.axis[inds,None,:]
        angle=(self.tilt+self.spin*self.relax*(1.-k))[inds,None,None]
        c=np.cos(angle);s=np.sin(angle)
        r=P*c+np.cross(axis,P)*s+axis*((P*axis).sum(-1,keepdims=True)*(1.-c))
        omega=(self.spin*k)[inds,None,None]
        derivative=(self.velocity[inds]+self.speed[inds]*k[inds,None])[:,None,:]+np.cross(axis,r)*omega
        rest=settled[inds]
        if rest.any():
            r[rest]=P[rest]
            pos[inds[rest],2]=.00008-r[rest,:,2].min(1)
            derivative[rest]=0.
        return inds,r+pos[inds,None,:],derivative

    def meshes(self,when,dt):
        ids,xyz,d=self.pose(when)
        colors=self.kind[ids]
        for kind in np.unique(colors):
            sel=kind==colors
            stride=self.points.shape[1]
            faces=self.profile[None,:,:]+(np.arange(sel.sum())*stride)[:,None,None]
            yield int(kind),xyz[sel].reshape(-1,3),faces.reshape(-1,3),d[sel].reshape(-1,3)*(dt*30.)
