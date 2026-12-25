"""Optional post-process on the measured steel only (no change to XPBD).
Resolve short folds on the compressed side of a damaged section, leave
the opposite side stretched and tear the two edges along a common line.
Use the same inserted material points for the centre and shutter endpoints.
"""
import numpy as np
from macro import directors
from sweep import profiles
from inspect_track import read

def check(q,msg):
    if not q:raise ValueError(msg)

def plane():
    x,y=profiles(10)
    coarse=np.column_stack((x[0,0,:,0],y[0,0,:,0]))
    # 20 original edges. Match the outer and inner lips at roughly the same
    # lateral sampling rate. Long web faces need samples too.
    pieces=np.tile([16,1,2,1,7,1,17,1,7,1],2)
    start=pieces.cumsum()-pieces
    k=np.repeat(np.arange(20),pieces)
    frac=(np.arange(len(k))-start[k])/pieces[k]
    fine=coarse[k]+(coarse[(k+1)%20]-coarse[k])*frac[:,None]
    return fine,k,frac,start,pieces

def triangulate(xy):
    """Ear clipping only for the *rest* profile. Cap connectivity is fixed
    even as the torn end rotates, instead of re-tessellating a moving ngon.
    """
    def side(a,b,c):
        x,y=(b-a).T;u,v=(c-a).T
        return x*v-y*u
    index=list(range(len(xy)));tri=[]
    while len(index)>3:
        p=xy[index];before=np.roll(p,1,axis=0);after=np.roll(p,-1,axis=0)
        area=side(before,p,after)
        score=area/np.maximum(1.e-10,((before-after)**2).sum(1))
        for j in np.argsort(-score):
            if area[j]<=1.e-10:continue
            a,b,c=before[j],p[j],after[j]
            if ((side(a,b,p)>=-1.e-10)&(side(b,c,p)>=-1.e-10)&(side(c,a,p)>=-1.e-10)).sum()==3:break
        else:raise ValueError('Degenerate profile')
        tri.append([index[j-1],index[j],index[(j+1)%len(index)]])
        del index[j]
    tri.append(index)
    t=np.array(tri,'i')
    check(side(*xy[t.T]).min()>1.e-10 and len(t)==len(xy)-2,'Cap orientation')
    return t

def unit(v):return v/np.maximum(1.e-10,np.linalg.norm(v,axis=-1,keepdims=True))

class Fold:
    # One band from a segment midpoint to a failed or yielding station.
    steps=8
    def __init__(self,track,gain,contacts=None):
        a=read(str(track))[0]['a'][:,:,:11]
        with np.load(str(track)+'.detail',allow_pickle=False) as d:
            quarters=d['stations']
            lips={int(r[0]):r[3:].reshape(2,3,3) for r in d['faces']}
        check(a.shape==(240,1125,11) and quarters.shape==(478,1125,11) and 0<gain<=1.,'Use precision steel')
        self.gain=gain
        self.xy,self.key,self.w,self.starts,self.pieces=plane()
        self.tri=triangulate(self.xy)
        self.k=np.flatnonzero(np.max(a[:,:540,9],axis=0)>.12)
        self.count=len(self.k);self.n=len(self.key)
        check(self.count and not np.any(self.k%60==0),'Not an internal column station')
        self.side=np.stack((self.k-1,self.k),axis=1)
        self.tips=np.stack((2*self.k-1,2*self.k),axis=1)
        self.basis=np.array([lips[i] if i in lips else np.stack((np.eye(3),np.eye(3))) for i in self.k])
        # Geometry on both sides of each of the thirteen bands is known at
        # 240 centre samples and 478 subframe samples. Compression is measured
        # along corresponding flange fibres, before the two parts fly apart.
        q=np.empty((718,self.count,2,11),'d')
        q[::3]=a[:,self.side]
        q[np.arange(718)%3!=0]=quarters[:,self.side]
        self.d=q[:,:,1,9];cut=q[:,:,1,10]>.5
        check(np.min(np.diff(self.d,axis=0))>=-1.e-6 and np.all(self.d<=1.00001),'Non-monotone damage clock')
        B=directors(q)
        # Difference of two section centre positions + change in director.
        # Material shortening includes twist; a pure rigid turn gives zero.
        mid=.5*(q[:,:,:,:3]+q[:,:,:,3:6])
        d=mid[:,:,1]-mid[:,:,0]
        dr=B[:,:,1,:2]-B[:,:,0,:2]
        edge=d[:,:,None,:]+np.einsum('nj,tkjb->tknb',self.xy,dr)
        length=np.linalg.norm(edge,axis=-1)
        self.reference=np.linalg.norm(d[0],axis=1)
        check(np.allclose(self.reference,17.8/60.,atol=2.e-6),'Wrong station spacing')
        strain=np.where(cut[:,:,None],0.,length/self.reference[None,:,None]-1.)
        self.short=np.maximum.accumulate(np.maximum(0.,-strain),axis=0)
        self.pull=np.maximum.accumulate(np.maximum(0.,strain),axis=0)
        self.control=[]
        for i in range(self.count):
            # Damage may hold while the chord unloads. Retain the buckle
            # that had developed when each damage value was FIRST attained.
            tab,index=np.unique(self.d[:,i],return_index=True)
            self.control.append((tab,index))
        # Fracture follows a matching, non-periodic profile on both lips.
        # This is surface relief, much less than the measured cut separation.
        r=np.random.default_rng(91028)
        self.line=r.uniform(-1.,1.,(self.count,self.n))
        self.line=.75*self.line+.25*np.roll(self.line,1,axis=1)
        self.phase=r.uniform(-1.,1.,(self.count,1))
        self.s=np.linspace(0.,1.,self.steps+1)[1:][None,None,:,None]
        # Freeze contact restrictions in *material* space. In particular,
        # a piece does not unfold because its former other half hits a tyre
        # in a later frame. The paired terminal ring stays shared.
        self.mask=None
        if contacts is not None:self.restrict(contacts)

    def restrict(self,contacts):
        shape=(self.count,2,self.steps,self.n)
        n=int(np.prod(shape))
        bits=np.frombuffer(bytes.fromhex(contacts),dtype='u1')
        check(len(bits)*8==n,'Incorrect number of contact bits')
        avoid=np.unpackbits(bits).reshape(shape).astype(bool)
        # Nearest restricted material point, in the undeformed 3D section.
        # Keep the guard continuous across both flange faces and at the web.
        # Separable squared-distance transform: first the axial coordinate,
        # then a 108 x 108 table of all transverse distances.
        u=(1.-self.s[0,0,:,0])*.5*self.reference[0]
        z=np.r_[-u,u]
        dist=(z[:,None]-z[None,:])**2
        transverse=np.sum((self.xy[:,None]-self.xy[None,:])**2,axis=2)
        root=avoid.reshape(self.count,len(z),self.n)
        dz=np.where(root[:,None,:,:],dist[None,:,:,None],1.).min(axis=2)
        rad=np.sqrt((dz[:,:,:,None]+transverse[None,None,:,:]).min(axis=2))
        t=np.minimum(1.,rad/.152).reshape(shape)
        self.mask=t*t*(3.-2.*t)
        check(not np.any(self.mask[avoid]) and np.array_equal(self.mask[:,0,-1],self.mask[:,1,-1]),
              'Separated mask on shared lip')
    def envelope(self,d):
        j=np.empty(self.count,'i');h=j.copy();w=np.zeros((self.count,1))
        for i,(tab,index) in enumerate(self.control):
            b=min(len(tab)-1,int(np.searchsorted(tab,d[i])))
            a=max(b-1,0)
            j[i],h[i]=index[a],index[b]
            if b!=a:w[i]=np.clip((d[i]-tab[a])/(tab[b]-tab[a]),0.,1.)
        def mix(data):
            k=np.arange(self.count)
            return data[j,k]*(1.-w)+data[h,k]*w
        return mix(self.short),mix(self.pull)

    def lift(self,a,fields):
        damage=np.clip(a[self.k,9].astype('d'),0.,1.)
        cut=(a[self.k,10]>.5)
        comp,pull=self.envelope(damage)
        _,r,s,t,*_=fields
        dst=np.stack([r[self.k,0],s[self.k,0],t[self.k,0]],axis=1)
        dirs=np.repeat(dst[:,None],2,axis=1)
        if np.any(cut):
            dirs[cut]=np.einsum('ksij,ksjh->ksih',self.basis[cut],directors(a[self.side[cut]]))
        # Local visual post-buckling mode. The ideal sine half-wave
        # length excess is approximately pi^2 A^2/(4 L). Only a bounded
        # share of shortening is assigned to this mode. No energy feedback.
        x,y=self.xy.T
        wing=np.minimum(1.,np.maximum(0.,(np.abs(x)-.005)/.11))
        web=np.maximum(0.,1.-(np.abs(y)/.1375)**2)
        k=np.clip((damage-.12)/.88,0.,1.)
        d=(k*k*(3.-2.*k))[:,None]
        shorten=np.maximum(0.,comp-.026)
        height=.148*2./np.pi*np.sqrt(.51*shorten)
        height=np.minimum(.041,height)*self.gain*d
        # Surface normals follow the free lips. Give the web a smaller
        # lateral buckle. At the web toe enforce continuity.
        curl=height*(.034+.966*wing**1.3)*np.sign(y)
        ripple=height*web*.51*np.sign(self.phase)
        u=self.s
        # One major and one shallower return. Identical values from either
        # side at the shared ring, no global-axis bias when a column turns.
        sign=np.array([-1.,1.])[None,:,None,None]
        mode=np.sin(2.38*u)**2+sign*(.28+.11*self.phase[:,None,None,:])*np.sin(np.pi*u)**2
        slip=np.clip((.011*pull+.0036)*self.line*d*self.gain,-.0038,.0038)
        # Tension thins the free flange, it does NOT mirror the buckle on
        # the compressed side. A small amount of longitudinal shear shifts
        # BOTH lips the same way. Never open an artificial gap with this.
        pull_tip=np.clip((pull-.052)/.236,0.,1.)*d*self.gain
        frac=np.clip((np.abs(y)-.1375)/.005,0.,1.)
        thinning=np.clip((np.abs(y)-.1505)/.008,-1.,1.)
        neck=-.00206*thinning*frac*np.sign(y)*pull_tip
        bend=.00265*wing**2*pull_tip*np.sign(y)
        shear=.00682*np.sin(31.*x+3.1*self.phase+4.8*y)*frac*pull_tip
        dx=mode*ripple[:,None,None,:]
        dy=mode*curl[:,None,None,:]+u**3.2*(neck+bend)[:,None,None,:]
        dz=u**4*slip[:,None,None,:]+u**2.1*shear[:,None,None,:]
        dz=np.broadcast_to(dz,dy.shape)
        delta=np.einsum('ksmni,ksij->ksmnj',np.stack((dx,dy,dz),-1),dirs)
        check(np.all(np.isfinite(delta)) and np.max(abs(delta[~cut,0,-1]-delta[~cut,1,-1]),initial=0.)<1.e-9,
              'Open crease before fracture')
        strain=np.maximum(comp,pull)
        chip=np.clip(d*(np.maximum(0.,strain-.025)*3.8+.14),0.,1.)
        return delta,chip

    def interpolate(self,attr,faces):
        # faces: (band, side, coarse 20, corner 4). Outline in ascending
        # order on both sides; centre to end on side 0, the reverse on 1.
        root=faces[:,:,:,0].copy();tip=faces[:,:,:,3].copy()
        root[:,1],tip[:,1]=tip[:,1].copy(),root[:,1].copy()
        def refine(grid):
            x=attr[grid];u=x[:,:,self.key];v=x[:,:,(self.key+1)%20]
            return u+(v-u)*self.w[None,None,:,None]
        p=refine(root);q=refine(tip)
        return p[:,:,None]+self.s[...,None]*(q[:,:,None]-p[:,:,None])

    def guard(self,source,nose):
        check(self.mask is not None and source.shape[:-1]==self.mask.shape and np.isfinite(nose),
              'Missing audited material mask')
        return self.mask[...,None]

    def apply(self,a,payload,nose,attrib=None):
        verts,faces,caps,mat,fields=payload
        zone=faces.reshape(-1,20,4)[self.tips]
        offset,chip=self.lift(a,fields)
        base=self.interpolate(verts,zone)
        points=base+self.guard(base,nose)*offset
        out=np.concatenate((verts,points.reshape(-1,3)))
        if attrib is None:return out
        extra=self.interpolate(attrib,zone)
        extra[...,3]*=(.28+.72*self.s)
        coat=self.s**2.14*chip[:,None,None,:]
        extra[...,4]=coat
        extra[...,5]=self.s**5.25*(a[self.k,10]>.5)[:,None,None,None]
        ext=np.vstack((attrib,extra.reshape((-1,attrib.shape[1]))))
        cut=a[self.k,10]>.5
        f,m=self.connect(len(verts),faces,caps,mat,cut)
        return out,f,m,ext

    def connect(self,nv,faces,caps,mat,cut):
        active=np.ones(len(faces)//20,bool);active[self.tips]=False
        zone=faces.reshape(-1,20,4)[self.tips]
        retained=faces.reshape(-1,20,4)[active].reshape(-1,4)
        parts=[retained.tolist()]
        materials=[mat[:len(faces)].reshape(-1,20)[active].ravel()]
        # Adjacent bands share all original indices along the base. Across
        # an unbroken station also share the entire refined terminal ring.
        ids=nv+np.arange(self.count*2*self.steps*self.n,dtype='i').reshape(self.count,2,self.steps,self.n)
        ids[~cut,1,-1]=ids[~cut,0,-1]
        base=zone[:,:,:,0].copy();base[:,1]=zone[:,1,:,3]
        surface=mat[:len(faces)].reshape(-1,20)[self.tips]
        for sign in (0,1):
            ring=ids[:,sign];i=ring[:,:-1];j=ring[:,1:]
            mesh=np.stack((i,np.roll(i,-1,axis=2),np.roll(j,-1,axis=2),j),axis=-1)
            if sign:mesh=mesh[...,::-1]
            parts.append(mesh.reshape(-1,4).tolist())
            panel=surface[:,sign,self.key]
            materials.append(np.broadcast_to(panel[:,None],mesh.shape[:-1]).ravel())
            q=ring[:,0];p=base[:,sign]
            # Each old edge meets its corresponding new chain. Include the
            # two original end vertices exactly once; no hidden T-junctions.
            vi=self.starts+self.pieces//2
            tri=np.stack([p,np.roll(p,-1,axis=1),q[:,vi]],-1)
            use=self.key+(np.arange(self.n)>=vi[self.key])
            edge=np.stack([p[:,use%20],np.roll(q,-1,axis=1),q],-1)
            for group,style in ((tri,surface[:,sign]),(edge,panel)):
                if sign:group=group[...,::-1]
                parts.append(group.reshape(-1,3).tolist());materials.append(style.ravel())
        torn=mat[len(faces):]==3
        check(torn.sum()==2*sum(cut),'Torn end mismatch')
        parts.append(caps[~torn].tolist());materials.append(mat[len(faces):][~torn])
        for side in (0,1):
            tri=ids[cut,side,-1][:,self.tri]
            if side:tri=tri[...,::-1]
            parts.append(tri.reshape(-1,3).tolist())
            materials.append(np.full(tri.size//3,3,'i'))
        allfaces=[f for group in parts for f in group]
        indices=np.concatenate(materials).astype('i')
        check(len(allfaces)==len(indices),'Missing material labels')
        return allfaces,indices

def flaking(mat):
    """Paint and exposed silver at the torn lips, anchored in unrolled
    coordinates. No emission; the reflections depend on the actual lights.
    """
    nt=mat.node_tree;make=nt.nodes.new;link=nt.links.new
    gate=nt.nodes.get('Material Output').inputs[0]
    base=gate.links[0].from_socket
    def put(s,v):
        if isinstance(v,(tuple,float,int)):s.default_value=v
        else:link(v,s)
    def op(k,a,b):
        node=make('ShaderNodeMath');node.operation=k
        put(node.inputs[0],a);put(node.inputs[1],b)
        return node.outputs[0]
    def attrib(name,s):
        a=make('ShaderNodeAttribute');a.attribute_name=name
        return a.outputs[s]
    paint=attrib('ruined','Fac')
    cut=attrib('exposed','Fac')
    uv=attrib('rolling','Vector')
    noise=make('ShaderNodeTexNoise')
    put(noise.inputs[0],uv);put(noise.inputs['Scale'],38.3)
    put(noise.inputs['Roughness'],.72);put(noise.inputs['Detail'],3.45)
    scale=lambda a,b:op('MULTIPLY',a,b)
    add=lambda a,b:op('ADD',a,b)
    grit=make('ShaderNodeTexNoise')
    put(grit.inputs[0],uv);put(grit.inputs['Scale'],139.)
    put(grit.inputs['Roughness'],.69);put(grit.inputs['Detail'],2.5)
    chip=add(paint,scale(.51,cut))
    hand=add(add(scale(.75,noise.outputs['Fac']),scale(.25,grit.outputs['Fac'])),scale(.217,chip))
    edge=make('ShaderNodeMapRange')
    for k,v in enumerate((hand,.611,.696,0.,1.)):put(edge.inputs[k],v)
    edge.clamp=True
    fraction=op('MINIMUM',1.,scale(chip,edge.outputs[0]))
    gloss=make('ShaderNodeBsdfPrincipled')
    put(gloss.inputs['Base Color'],(.379,.39,.386,1.))
    put(gloss.inputs['Metallic'],.76)
    put(gloss.inputs['Roughness'],add(.239,scale(.26,noise.outputs['Fac'])))
    bump=make('ShaderNodeBump');put(bump.inputs['Strength'],.29);put(bump.inputs['Distance'],.00087)
    put(bump.inputs['Height'],grit.outputs['Fac']);put(gloss.inputs['Normal'],bump.outputs[0])
    mix=make('ShaderNodeMixShader')
    for h,v in zip(mix.inputs,(fraction,base,gloss.outputs[0])):put(h,v)
    link(mix.outputs[0],gate)
