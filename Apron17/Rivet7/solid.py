"""Rivet 7.6 | volume-preserving reconstruction of tempered-glass grain packets.

The stored area is a quadrature weight, *not* an optical diameter. For every
exposure, use exactly one closed volume per original region, or the disjoint
material-space partition of that volume. No shrink phase, decorative extra
particles, thinning, camera-space culling, or deletion of resting glass.
"""
from functools import lru_cache
from pathlib import Path
import numpy as np
from crystal import Granules,unit
from fallout import bed,DEPTH,SOLID,BASE,optics as crest_optics
from skin import sample_rings
from measure import stations


def det(u,v):
    return u[...,0]*v[...,1]-u[...,1]*v[...,0]


def lanes(n):
    off=np.cumsum(n,dtype='i')-n
    owner=np.repeat(np.arange(len(n),dtype='i'),n)
    at=np.arange(len(owner),dtype='i')
    last=n[owner]-1
    local=at-off[owner]
    nxt=np.where(local==last,at-local,at+1)
    prev=np.where(local==0,at+last,at-1)
    return off,owner,at,nxt,prev


def rotate(axis,t,u,v):
    c=np.cos(t)[:,None];s=np.sin(t)[:,None]
    def apply(a):
        return a*c+np.cross(axis,a)*s+axis*((axis*a).sum(1,keepdims=True)*(1.-c))
    return apply(u),apply(v)


def weight(x):
    x=np.clip(x,0.,1.)
    return x*x*(3.-2.*x)


@lru_cache(None)
def loft():
    base=stations()[7:]
    base=np.vstack([base,[[48.,2.90,3.57,9.19],[52.,2.39,4.72,9.08]]])
    a=np.vstack([np.asarray(sample_rings()),np.column_stack([base,np.full(len(base),6.)])])
    return a,np.diff(a[:,1:],axis=0)/np.diff(a[:,0])[:,None]


def skin_contacts(points,nose):
    """Vertex tests against the undeformed annular loft. Gradient in world
    space; correction is a rigid translation of a whole prism, never scaling.
    """
    ix=np.flatnonzero((abs(points[:,0]-.44)<3.26)&(points[:,2]>2.7)&(points[:,2]<10.4)
                      &(points[:,1]<nose)&(points[:,1]>=nose-52.))
    if not len(ix):return ix,None,None
    x,y,z=points[ix].astype('d').T
    x-=.44
    a=nose-y
    tab,db=loft()
    k=np.maximum(0,np.searchsorted(tab[:,0],a)-1)
    w,low,top,m=(tab[k,1:]+db[k]*(a-tab[k,0])[:,None]).T
    h=np.where(z>m,top-m,m-low)
    r2=(x/w)**2+((z-m)/h)**2
    mask=r2<1.
    ix=ix[mask]
    if not len(ix):return ix,None,None
    dw,dl,du,dm=db[k[mask]].T
    dh=np.where(z[mask]>m[mask],du-dm,dm-dl)
    dx=x[mask]/w[mask]**2
    dz=(z[mask]-m[mask])/h[mask]**2
    dy=dx**2*w[mask]*dw+dz**2*h[mask]*dh+dz*dm
    grad=np.column_stack([dx,dy,dz])
    d=(1.-r2[mask])*.5/np.maximum(np.linalg.norm(grad,axis=1),1.e-9)
    push=unit(grad)*(d+.00042)[:,None]
    forward=a[mask]+.00034
    front=(forward<d+.00042)
    push[front]=np.column_stack([forward[front]*0.,forward[front],forward[front]*0.])
    return ix,push,np.minimum(d,forward)


def damp_normal(centres,nose):
    """The relative motion of the *whole cluster* is restricted to the
    tangent plane as it approaches the aircraft. Apply the same linear map
    to every child: a zero first moment stays zero. The final finite-prism
    clearance pass handles the residual, including the thin nose cap.
    """
    out=np.zeros_like(centres)
    x,y,z=centres.T
    idx=np.flatnonzero((abs(x-.44)<3.54)&(z>2.42)&(z<10.68)&
                       (y<nose+.32)&(y>nose-52.))
    if not len(idx):return out
    x,y,z=centres[idx].astype('d').T
    a=nose-y
    tab,db=loft()
    k=np.maximum(0,np.searchsorted(tab[:,0],a)-1)
    w,low,top,m=(tab[k,1:]+db[k]*np.maximum(0.,a-tab[k,0])[:,None]).T
    dw,dl,du,dm=db[k].T
    h=np.where(z>m,top-m,m-low)
    dh=np.where(z>m,du-dm,dm-dl)
    dx=(x-.44)/w**2; dz=(z-m)/h**2
    dy=dx**2*w*dw+dz**2*h*dh+dz*dm
    gradient=np.column_stack([dx,dy,dz])
    r2=(x-.44)*dx+(z-m)*dz
    gap=(r2-1.)*.5/np.maximum(np.linalg.norm(gradient,axis=1),1.e-9)
    head=a<=0.
    gradient[head]=[0.,1.,0.]
    gap[head]=np.hypot(np.maximum(gap[head],0.),a[head])
    out[idx]=unit(gradient)*np.sqrt(weight((.22-gap)/.193))[:,None]
    return out


def separate(p,owner,nose):
    # A contact sphere for the parent may be smaller than its true rim.
    # Only unseat the few vertices that require a finite thickness buffer.
    n=int(owner[-1])+1
    ids,moves,depth=skin_contacts(p,nose)
    if not len(ids):return 0,0.
    total=np.zeros((n,3),dtype='f')
    for _ in range(6):
        group=owner[ids]
        order=np.argsort(depth)
        move=np.zeros((n,3),dtype='f')
        move[group[order]]=moves[order]
        total+=move
        p+=move[owner]
        ids,moves,depth=skin_contacts(p,nose)
        if not len(ids):break
    if len(ids) and depth.max()>.0001:raise ValueError('Unresolved aircraft clearance')
    return int(np.count_nonzero(np.any(total!=0,axis=1))),float(np.linalg.norm(total,axis=1).max())


def partition(num,rim):
    """Split each polygon at its centre and the midpoint of every edge.
    The children are irregular closed quads, no planar triangle billboards.
    """
    off,owner,at,nxt,prev=lanes(num)
    p=rim.astype('d')
    h=.5*(p+p[nxt])
    cells=np.stack((np.zeros_like(p),h[prev],p,h),axis=1)
    follow=np.roll(cells,-1,axis=1)
    w=det(cells,follow)
    area=.5*w.sum(1)
    c=np.sum((cells+follow)*w[:,:,None],axis=1)/(6.*area[:,None])
    if not (area>0).all():raise ValueError('Nonpositive subcell')
    return owner,c.astype('f'),(cells-c[:,None]).astype('f'),area


def clean(num,rim,area):
    """An edge <0.1 mm can collapse to one float32 world vertex. Merge
    these sub-pixel edges, restore the parent's exact area and centroid.
    """
    off,owner,at,nxt,prev=lanes(num)
    short=np.linalg.norm(rim[nxt]-rim,axis=1)<.0001
    keep=np.ones(len(rim),bool)
    for i in np.flatnonzero(short):
        if not keep[i] or num[owner[i]]<=3:continue
        keep[i]=False;num[owner[i]]-=1
    p=rim[keep].astype('d')
    off,owner,at,nxt,prev=lanes(num)
    cross=det(p,p[nxt])
    a=np.add.reduceat(cross,off)*.5
    m=np.add.reduceat((p+p[nxt])*cross[:,None],off,axis=0)/(6.*a[:,None])
    p=(p-m[owner])*np.sqrt(area/a)[owner,None]
    return num,p.astype('f'),int((~keep).sum())


def topology(cnt):
    off,b,ix,nxt,_=lanes(cnt)
    h=len(ix)
    back=ix+cnt[b]-1-2*(ix-off[b])
    sides=np.column_stack([ix,ix+h,nxt+h,nxt])
    idx=np.concatenate([ix,back+h,sides.ravel()])
    starts=np.concatenate([off,off+h,np.arange(h,dtype='i')*4+2*h])
    return b,idx,starts


class Solid(Granules):
    def __init__(self,path,insert=False,style=None):
        super().__init__(path,insert,style)
        style=style or {}
        self.nose=None
        self.mode=style['volume']
        if self.mode not in ('block','split') or style.get('size',1)!=1:raise ValueError('Closed volumes cannot be scaled')
        self.deposit=style.get('deposit',True)
        self.area=self.info[:,2].astype('d')
        self.num,self.rim,self.cleaned=clean(self.num.copy(),self.rim,self.area)
        self.offset=np.cumsum(self.num,dtype='i')-self.num
        # Freeze at the last common 75 Hz orientation at or before release.
        # Never use a future panel pose or change bases on the C05 insert.
        k=np.minimum(len(self.clock)-1,np.searchsorted(self.clock,self.release//4*4))
        self.base=self.panes[k,self.panel,1:]
        # Per-physical-second derivatives become per-screen-second velocities.
        # The cached translation and carrier spin already have screen units.
        self.dt=.1 if insert else .4
        first=np.full(len(self.num),10000,dtype='i')
        with np.load(path,allow_pickle=False) as g:
            t=g['audio']
        t=t[t[:,1]>0]
        np.minimum.at(first,t[:,2].astype('i'),t[:,0].astype('i'))
        rng=np.random.default_rng(7061)
        # Resolve loss of interlock either upon the first recorded hit of
        # the packet, or as the remaining small residual ties relax in flight.
        delay=(7+45*self.seed**1.65).astype('i')
        self.breaks=np.maximum(self.release,np.minimum(self.release+delay,first+2))
        if self.mode=='split':
            self.parent,self.centre,self.chip,self.sub=partition(self.num,self.rim)
            s=np.add.reduceat(self.sub,self.offset)
            if np.max(abs(s-self.area))>2.e-8:raise ValueError('Discontinuous volume at secondary separation')
            m=len(self.parent)
            self.local_axis=unit(rng.normal(size=(m,3))).astype('f')
            self.rate=rng.uniform(-47.,47.,m).astype('f')
            # Quadrature-neutral dispersal, with a planar radial component.
            # No extra translation of the packet centre before contact.
            v=rng.normal(size=(m,3))*[.23,.33,.23]
            v[:,[0,2]]+=self.centre*10.6
            weighted=np.add.reduceat(v*self.sub[:,None],self.offset,axis=0)/s[:,None]
            v=(v-weighted[self.parent])*rng.uniform(.52,1.48,len(s))[self.parent,None]
            peak=np.maximum.reduceat(np.linalg.norm(v,axis=1),self.offset)
            self.drag=4.8
            gain=np.minimum(.83,.156*self.drag/np.maximum(1.e-10,peak))
            self.scatter=(v*gain[self.parent,None]).astype('f')
            self.azimuth=rng.uniform(0.,np.pi*2,m).astype('f')
            c=np.cos(self.azimuth);s=np.sin(self.azimuth)
            self.flat_u=np.stack([c,s,c*0],1)
            self.flat_v=np.stack([s,-c,c*0],1)
        self.settle()
        self.pack=None
        if style.get('packing'):
            if self.mode!='split' or not self.deposit:raise ValueError('Packed bed needs progressive split')
            self.pack=self.read_floor(Path(path))
        self.stats={}

    def read_floor(self,path):
        from kit import sha
        with np.load(path.with_suffix('.bed'),allow_pickle=False) as z:
            if str(z['source'])!=sha(path) or int(z['version'])!=1 or int(z['chips'])!=len(self.parent):
                raise ValueError('Incorrect landing reconstruction')
            keys,points,levels=z['keys'],z['points'],z['levels']
        if (keys.ndim!=1 or not len(keys) or points.shape!=(len(keys),2) or
            levels.shape!=keys.shape or not np.all(np.diff(keys)>0) or
            not np.isfinite(points).all() or levels.max()>150 or levels.min()<0):
            raise ValueError('Invalid packed floor')
        return keys,points,levels

    def target(self,i,ids):
        """Lateral positions at first sleep, before finite-footprint packing."""
        k=self.parent[ids]
        pos,u,v,_,_=self.carrier(i,k)
        a=self.centre[ids]
        offset=u*a[:,0,None]+v*a[:,1,None]
        age=self.age[i,k].astype('f')/300.
        d=self.scatter[ids]*((1.-np.exp(-age*self.drag))/self.drag)[:,None]
        return (pos+offset+d)[:,:2]

    def landed(self,i,ids):
        keys,xy,layer=self.pack
        at=np.searchsorted(keys,ids*1024+self.clock[i],side='right')-1
        if np.any(at<0) or not np.array_equal(keys[at]//1024,ids):
            raise ValueError('Missing settled die')
        return xy[at],layer[at].astype('f')*(DEPTH+.000025)

    def settle(self):
        """Track the age of free dispersal and the deposit level at arrival.
        Old grains must not float up as fresh ones land. The height field is
        an estimate, not individual chip-chip contact. A shared physical
        sampling lattice keeps the 75 and 300 Hz cuts in register.
        """
        n=len(self.num)
        self.age=np.zeros(self.flag.shape,dtype='i2')
        self.level=np.zeros(self.flag.shape,dtype='u1')
        self.layers=[]
        last_tick=0
        paused=np.zeros(n,dtype='i')
        prev=np.zeros(n,bool)
        height=np.zeros(n,dtype='u1')
        for i,t in enumerate(self.clock):
            shared=t%4==0
            rest=self.flag[i]==4
            frozen=rest&prev
            held=paused+frozen*np.maximum(0,t-np.maximum(last_tick,self.breaks))
            self.age[i]=np.maximum(0,t-self.breaks-held)
            top=err=0.
            if self.deposit and rest.any():
                ids=np.flatnonzero(rest)
                xy=self.pos(i,ids)[:,:2]
                _,field,key,err=bed(xy,self.area[ids],.096)
                top=float(field.max()*DEPTH/SOLID)
                # Quantize to integer layers, with a bias toward contact
                # with the concrete in sparse regions. Never scale the die.
                new=~prev[ids]
                count=field.ravel()[key[new]]/SOLID
                dest=ids[new]
                z=np.maximum(0,np.floor(count-.94+self.seed[dest]))
                if z.max(initial=0)>254:raise ValueError('Unbounded glass bed')
                self.level[i,ids]=height[ids]
                self.level[i,dest]=z
            self.layers.append((top,err))
            if shared:
                paused=held;prev=rest;last_tick=t
                height=self.level[i]

    def carrier(self,i,ids):
        """Packet position, orientation and angular velocity from shared cache."""
        pos=self.pos(i,ids)
        h=self.flag[i,ids]
        seated=h==1
        spin=self.spin[i,ids].astype('f')*(np.pi/128)
        u,v=self.base[ids].transpose(1,0,2)
        u,v=rotate(self.axis[ids],spin,u,v)
        if seated.any():
            u[seated],v[seated]=self.panes[i,self.panel[ids[seated]],1:].transpose(1,0,2)
        prev=max(0,i-1);nxt=min(239,i+1)
        x=(self.flag[prev,ids]>=3)&(i!=prev)
        y=(self.flag[nxt,ids]>=3)&(i!=nxt)
        def delta(f):
            return ((self.spin[f,ids].astype('i')-self.spin[i,ids]+128)%256-128).astype('f')
        omega=(delta(nxt)*y-delta(prev)*x)*(np.pi*30./128)/np.maximum(1.,x.astype('f')+y)
        omega*=h==3
        return pos,u,v,self.axis[ids]*omega[:,None],self.translation(i,ids)

    def mesh(self,i,shutter=True):
        if self.nose is None:raise ValueError('Need a matched aircraft position')
        t=self.clock[i]
        state=self.flag[i]
        exposed=state>0
        split=(((state>=3)&(self.breaks<=t))|(state==4)) if self.mode=='split' else np.zeros(len(state),bool)
        # Each of the four state sets is disjoint. Resting particles remain
        # real closed solids, rather than a texture replacing forgotten mass.
        intact=np.flatnonzero(self.birth>t)
        ids=np.flatnonzero(exposed&~split)
        sleeping=np.flatnonzero(state==4)
        self.stats=dict(intact=len(intact),attached=int((state==1).sum()),air=int((state==3).sum()),
                        parked=len(sleeping),split=int(split.sum()),children=0,corrected=0,max_correction_m=0.,
                        max_layer_m=0.,area_error_m2=0.)
        deposits=self.level[i].astype('f')*DEPTH
        self.stats.update(max_layer_m=self.layers[i][0],area_error_m2=self.layers[i][1])
        vv=[];ii=[];ss=[];mm=[];jj=[];uv=[]
        nv=nl=0
        def append(pos,u,v,omega,vel,cnt,xy,style,rim,tex,settled,burial):
            nonlocal nv,nl
            if not len(pos):return
            b,idx,starts=topology(cnt)
            n=unit(np.cross(v,u))
            centre=u[b]*xy[:,0,None]+v[b]*xy[:,1,None]
            ht=n[b]*np.float32(.5*DEPTH)
            loc=np.concatenate([centre-ht,centre+ht])
            owner=np.tile(b,2)
            points=pos[owner]+loc
            z=np.minimum.reduceat(points[:,2],np.cumsum(cnt)-cnt)
            z=np.minimum(z,np.minimum.reduceat(points[len(b):,2],np.cumsum(cnt)-cnt))
            dz=np.where(settled,BASE+burial-z,np.maximum(.0,BASE-z))
            points[:,2]+=dz[owner]
            if not settled.all():
                count,amount=separate(points,owner,self.nose)
                self.stats['corrected']+=count
                self.stats['max_correction_m']=max(self.stats['max_correction_m'],amount)
            if shutter:jj.append(vel[owner]+np.cross(omega[owner],loc))
            if tex is None:tex=np.zeros_like(centre)
            uv.extend((tex,tex))
            vv.append(points.astype('f',copy=False)); ii.append(idx+nv);ss.append(starts+nl)
            mm.extend((style,style,rim[b]))
            nv+=len(points);nl+=len(idx)

        if len(intact):
            p,u,v=self.panes[i,intact].transpose(1,0,2)
            j,k=max(0,i-1),min(239,i+1)
            vel=(self.panes[k,intact,0]-self.panes[j,intact,0])*(30./(k-j))
            z=np.zeros(len(p),dtype='i')
            base=np.array([[-1.376,-1.686],[1.376,-1.686],[1.376,1.686],[-1.376,1.686]],dtype='f')
            append(p,u,v,np.zeros_like(u),vel,z+4,np.tile(base,(len(p),1)),z,z+1,None,z>0,z*0.)
        if len(ids):
            p,u,v,w,spd=self.carrier(i,ids)
            stay=state[ids]==1
            rest=state[ids]==4
            if rest.any():
                o=self.roll[ids[rest]]
                c,s=np.cos(o),np.sin(o)
                u[rest]=np.stack([c,s,c*0],1)
                v[rest]=np.stack([s,-c,c*0],1)
            cnt=self.num[ids]
            at=np.cumsum(cnt,dtype='i')-cnt
            b=np.repeat(np.arange(len(ids),dtype='i'),cnt)
            xy=self.rim[self.offset[ids][b]+np.arange(len(b))-at[b]]
            left=np.maximum(0.,self.release[ids].astype('f')-t)
            age=t-self.birth[self.panel[ids]]
            ridge=.021+.89*np.exp(-left/6.7)+.095*np.exp(-age/2.5)
            coord=np.column_stack([self.film[ids[b]]+xy,ridge[b]]).astype('f')
            style=np.select([stay,rest],[2,6],default=4).astype('i')
            rim=np.select([stay,rest],[3,6],default=5).astype('i')
            spd[rest]=0.
            append(p,u,v,w,spd,cnt,xy,style,rim,coord,rest,deposits[ids])

        if split.any():
            self.children(i,split,deposits,append)
        self.uv=np.concatenate(uv).astype('f',copy=False)
        out=(np.concatenate(vv),np.concatenate(ii).astype('i',copy=False),
             np.concatenate(ss).astype('i',copy=False),np.concatenate(mm).astype('i',copy=False),
             np.concatenate(jj).astype('f',copy=False) if shutter else None)
        if len(self.uv)!=nv or len(out[2])!=len(out[3]) or not np.isfinite(out[0]).all():
            raise ValueError('Invalid solid geometry')
        return out

    def children(self,i,split,deposits,append):
        active=np.flatnonzero(split)
        pos,u,v,w,speed=self.carrier(i,active)
        damp=damp_normal(pos,self.nose)
        ix=np.flatnonzero(split[self.parent])
        self.stats['children']=len(ix)
        lookup=np.empty(len(self.num),dtype='i')
        lookup[active]=np.arange(len(active),dtype='i')
        # Chunk arithmetic to bound host-side memory without reducing volume.
        for start in range(0,len(ix),60000):
            sub=ix[start:start+60000]
            k=self.parent[sub]
            j=lookup[k]
            age=self.age[i,k].astype('f')/300.
            hold=np.exp(-age*self.drag)
            a=self.centre[sub]
            rest=self.flag[i,k]==4
            # A local micro-jet using an analytic, drag-damped relative
            # velocity. The aggregate supplies contact response and gravity.
            # Adjustments at the floor and fuselage are geometric, not an
            # assertion of an independent rigid-body solve per subcell.
            offset=u[j]*a[:,0,None]+v[j]*a[:,1,None]
            jet=self.scatter[sub]
            gain=damp[j]
            jet-=gain*np.sum(jet*gain,axis=1,keepdims=True)
            rise=(1.-hold)/self.drag
            d=jet*rise[:,None]
            p=pos[j]+offset+d
            axis=self.local_axis[sub]
            angle=self.rate[sub]*((1.-np.exp(-.84*age))/.84)
            U,V=rotate(axis,angle,u[j],v[j])
            # Child orientation is R_relative R_carrier: rotate the
            # carrier's angular velocity into the child's world frame.
            ang=w[j]
            rot=np.cross(axis,ang)
            omega=ang+rot*np.sin(angle)[:,None]+np.cross(axis,rot)*(1.-np.cos(angle))[:,None]
            omega+=axis*(self.rate[sub]*np.exp(-.84*age)*self.dt)[:,None]
            vel=speed[j]+np.cross(w[j],offset)+jet*(hold*self.dt)[:,None]
            # As the carrier settles, retain lateral dispersion and turn each
            # child onto a broad face rather than planting it upright.
            floor=weight((.17-pos[j,2])/.14)
            p[:,2]-=d[:,2]*floor
            below=deposits[k]
            if rest.any():
                ids=sub[rest]
                U[rest]=self.flat_u[ids]
                V[rest]=self.flat_v[ids]
                if self.pack is not None:
                    p[rest,:2],below[rest]=self.landed(i,ids)
                omega[rest]=0.
                vel[rest]=0.
            style=np.where(rest,6,4).astype('i')
            rim=np.where(rest,6,5).astype('i')
            cnt=np.full(len(k),4,dtype='i')
            append(p,U,V,omega,vel,cnt,self.chip[sub].reshape(-1,2),style,rim,None,rest,below)


def optics(b,mat,style,initial):
    # With all glass present, the old per-particle gains would obscure the
    # whole scene. Only a narrow solid angle returns the overhead highlights.
    return crest_optics(b,mat,style,initial)
