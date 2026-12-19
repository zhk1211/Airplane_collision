"""R7.5 | reconstruction of a weighted granular sheet for Cycles.
The large cells are integration domains. A cell is *never* drawn as a flying
polygon. Intact: parallel plate. Interlocked: granular transmissive fabric.
Released: compact, tumbling glass dice; no random resampling between frames.
"""
from pathlib import Path
import numpy as np


def unit(v):
    return v/np.maximum(np.linalg.norm(v,axis=-1,keepdims=True),1.e-8)


class Granules:
    def __init__(self,path,insert=False,style=None):
        style=style or {}
        with np.load(path,allow_pickle=False) as d:
            self.clock=d['ticks']
            if int(d['dice'])!=1 or not np.array_equal(self.clock,np.arange(40,280) if insert else
                    np.r_[np.arange(0,61,10),np.arange(64,993,4)]):
                raise ValueError('Wrong packet format or timebase')
            self.panes=d['poses'].reshape(240,40,3,3)
            self.birth=d['birth']
            self.release=d['release']
            self.info=d['info'];self.rim=d['rim'];self.flag=d['flags']
            self.spin=d['spin']
            self.origin=d['origin']
            delta=d['delta']
        n=len(self.info)
        if n%40 or self.flag.shape!=(240,n):raise ValueError('Wrong number of quadrature points')
        self.per=n//40
        self.ix=np.arange(n,dtype='i')
        self.panel=self.ix//self.per
        start=np.searchsorted(self.clock,self.birth,side='left')[self.panel]
        ok=start<240
        data=delta.astype('i')
        del delta
        data[start[ok],self.ix[ok]]=self.origin[ok]
        self.positions=np.cumsum(data,axis=0,out=data,dtype='i')
        self.num=self.info[:,5].astype('i')
        self.offset=np.cumsum(self.num,dtype='i')-self.num
        if self.num.sum()!=len(self.rim):raise ValueError('Bad interlocked surface')
        # Fixed physical IDs, stable 3-D spin and proportions. No screen-space jitter.
        rng=np.random.default_rng(73911)
        self.axis=unit(rng.normal(size=(n,3))).astype('f')
        self.roll=rng.uniform(0,np.pi*2,size=n).astype('f')
        self.width=(self.info[:,3]*float(style.get('size',1.))).astype('f')
        self.seed=rng.uniform(.0,1.,size=n).astype('f')
        self.film=np.column_stack((self.panel//5*3.,self.panel%5*3.56)).astype('f')
        self.film+=self.info[:,:2]
        self.angle=rng.uniform(-.26,.26,size=(n,5)).astype('f')+np.arange(5,dtype='f')*(2*np.pi/5)
        self.rad=rng.uniform(.442,.545,size=(n,5)).astype('f')
        self.jitter=rng.uniform(-1,1,size=(n,2)).astype('f')
        self.taper=rng.uniform(.73,.985,size=(n,1)).astype('f')
        self.half=np.clip(self.width*.343,.00225,.00452)

    def pos(self,i,idx):
        return self.positions[i,idx].astype('f')*.00025

    def translation(self,i,idx):
        A=max(0,i-1);B=min(239,i+1)
        hasA=(self.flag[A,idx]>0)&(A!=i)
        hasB=(self.flag[B,idx]>0)&(B!=i)
        p=self.positions[i,idx]
        v=np.where(hasB[:,None],self.positions[B,idx],p)-np.where(hasA[:,None],self.positions[A,idx],p)
        return (v.astype('f')*(.00025*30.))/np.maximum(1,hasA.astype('f')+hasB)[:,None]

    def axis_frame(self,i,ids):
        # Axis-angle transport of each compact prism. No samples on an
        # undamaged pane contribute motion to a newly released particle.
        axis=self.axis[ids]
        turn=self.spin[i,ids].astype('f')*(np.pi/128)
        ca=np.cos(turn)[:,None];sa=np.sin(turn)[:,None]
        o=self.roll[ids]
        p=np.cos(o);q=np.sin(o);z=p*0
        def rot(v):
            return ca*v+sa*np.cross(axis,v)+(axis*((axis*v).sum(1)*(1.-ca[:,0]))[:,None])
        u=rot(np.stack([p,z,q],1))
        v=rot(np.stack([-q,z,p],1))
        n=unit(np.cross(v,u))
        return u,v,n

    def mesh(self,i,shutter=True):
        points=[];faces=[];counts=[];materials=[];speeds=[];uv=[]
        state=self.flag[i]
        vertex_count=0
        def shell(lo,hi,cnt,body,edge,motion,coords):
            nonlocal vertex_count
            h=len(lo)
            if not h:return
            ix=np.arange(h,dtype='i')
            tail=np.cumsum(cnt,dtype='i')
            block=np.repeat(np.arange(len(cnt),dtype='i'),cnt)
            local=ix-(tail-cnt)[block]
            last=cnt[block]-1
            nxt=np.where(local==last,ix-local,ix+1)
            back=ix+last-2*local
            side=np.column_stack([ix,ix+h,nxt+h,nxt]).ravel()
            faces.append(np.concatenate([ix,back+h,side]).astype('i')+vertex_count)
            counts.extend((cnt,cnt,np.full(h,4,dtype='i')))
            materials.extend((body,body,edge[block]))
            points.extend((lo,hi))
            if shutter:
                if isinstance(motion,tuple):speeds.extend(motion)
                else:speeds.extend((motion[block],motion[block]))
            uv.extend((coords,coords))
            vertex_count+=2*h

        intact=np.flatnonzero(self.birth>self.clock[i])
        if len(intact):
            q=self.panes[i,intact]
            base=np.array([[-1.376,-1.686],[1.376,-1.686],[1.376,1.686],[-1.376,1.686]],dtype='f')
            def shape(j):
                p,u,v=self.panes[j,intact].transpose(1,0,2)
                center=p[:,None,:]+u[:,None,:]*base[:,0,None]+v[:,None,:]*base[:,1,None]
                ht=np.cross(v,u)[:,None,:]*.0045
                return (center-ht).reshape(-1,3),(center+ht).reshape(-1,3)
            z=np.zeros(len(intact),dtype='i')
            A=max(i-1,0);B=min(i+1,239)
            motion=tuple((b-a)*(30./(B-A)) for a,b in zip(shape(A),shape(B))) if shutter else None
            shell(*shape(i),z+4,z,z+1,motion,np.zeros((len(z)*4,3),dtype='f'))

        # The interlocked part is a continuous sheet with the actual cell
        # outline. Fine scattering follows material coordinates, not world XYZ.
        ids=np.flatnonzero(state==1)
        if len(ids):
            cnt=self.num[ids]
            at=np.cumsum(cnt,dtype='i')-cnt
            block=np.repeat(np.arange(len(ids),dtype='i'),cnt)
            local=np.arange(len(block),dtype='i')-at[block]
            rim=self.rim[self.offset[ids][block]+local]
            remaining=np.maximum(self.release[ids]-self.clock[i],0).astype('f')
            elapsed=self.clock[i]-self.birth[self.panel[ids]]
            pulse=(.146+.71*np.exp(-remaining/7.2)+.27*np.exp(-elapsed/3.85)).astype('f')
            coords=np.column_stack([self.film[ids[block]]+rim,pulse[block]])
            tri=self.panes[i,self.panel[ids]]
            u,v=tri[:,1],tri[:,2]
            n=unit(np.cross(v,u))
            p=self.pos(i,ids)
            # Adjacent points should not look like separate large plates.
            # Colour variation comes from the mm-scale crack field instead.
            # When a patch loses lateral engagement, the clear area between
            # the exposed dice opens over the final 10 ms. Do not carry the
            # entire 60 mm integration domain on the tiny contact sphere
            # until the last tick (it can clip the curved nose at its corners).
            t=np.clip(remaining/3.,0.,1.)
            engaged=.53+.47*t*t*(3.-2.*t)
            free_rim=rim*engaged[block,None]
            pt=p[block]+u[block]*free_rim[:,0,None]+v[block]*free_rim[:,1,None]
            ht=n[block]*.00445
            z=np.zeros(len(ids),dtype='i')
            shell(pt-ht,pt+ht,cnt,z+2,z+3,self.translation(i,ids) if shutter else None,coords)

        ids=np.flatnonzero(state>=3)
        if len(ids):
            p=self.pos(i,ids)
            u,v,n=self.axis_frame(i,ids)
            r=self.rad[ids]*self.width[ids,None];alpha=self.angle[ids]
            local=u[:,None,:]*(r*np.cos(alpha))[:,:,None]+v[:,None,:]*(r*np.sin(alpha))[:,:,None]
            ht=n[:,None,:]*self.half[ids,None,None]
            lower=local-ht;upper=local*self.taper[ids,None,:]+ht
            lo=(p[:,None,:]+lower).reshape(-1,3)
            hi=(p[:,None,:]+upper).reshape(-1,3)
            motion=None
            if shutter:
                base=self.translation(i,ids)[:,None,:]
                # Spin is not inferred across a release or through a parked
                # interval; use same-ID, wrapped angular increments only.
                j=max(0,i-1);k=min(239,i+1)
                a=(self.flag[j,ids]>=3)&(j!=i)
                b=(self.flag[k,ids]>=3)&(k!=i)
                def turn(t):
                    return ((self.spin[t,ids].astype('i')-self.spin[i,ids]+128)%256-128).astype('f')
                omega=(turn(k)*b-turn(j)*a)*(np.pi*30./128)/np.maximum(1.,a.astype('f')+b)
                omega*=state[ids]!=4
                w=self.axis[ids,None,:]*omega[:,None,None]
                motion=tuple((base+np.cross(w,m)).reshape(-1,3) for m in (lower,upper))
            z=np.zeros(len(ids),dtype='i')
            mat=np.where(state[ids]==4,6,4).astype('i')
            shell(lo,hi,z+5,mat,np.where(state[ids]==4,6,5).astype('i'),motion,np.zeros_like(lo))
        cnt=np.concatenate(counts)
        starts=np.cumsum(cnt,dtype='i')-cnt
        points=np.concatenate(points).astype('f',copy=False)
        loops=np.concatenate(faces)
        self.uv=np.concatenate(uv).astype('f',copy=False)
        speed=np.concatenate(speeds).astype('f',copy=False) if shutter else None
        if not np.isfinite(points).all() or (speed is not None and not np.isfinite(speed).all()):
            raise ValueError('Non-finite glass state')
        return points,loops,starts,np.concatenate(materials),speed


def optics(b,mat,style,initial):
    """Optics at subpixel scale. Keep angular glints but avoid outlining
    every edge or baking an opaque white fill into transparent fragments.
    """
    flash=float(style.get('strip',1.))
    rim=float(style.get('edge',1.))
    bloom=float(style.get('bloom',1.))
    def make(name,transmit,rough,real,level,highlight,sheet=False):
        m=mat('Dice / '+name,(.763,.842,.867),.76,rough)
        tree=m.node_tree;new=tree.nodes.new;link=tree.links.new
        spec=tree.nodes.get('Principled BSDF')
        out=tree.nodes.get('Material Output').inputs[0]
        geo=new('ShaderNodeNewGeometry')
        path=new('ShaderNodeLightPath')
        def plug(x,slot):
            if isinstance(x,(int,float,tuple)):slot.default_value=x
            else:link(x,slot)
        def op(op,a,b):
            n=new('ShaderNodeMath');n.operation=op
            plug(a,n.inputs[0]);plug(b,n.inputs[1]);return n.outputs[0]
        def vec(op,a,b=None):
            n=new('ShaderNodeVectorMath');n.operation=op
            plug(a,n.inputs[0])
            if b is not None:plug(b,n.inputs['Scale' if op=='SCALE' else 1])
            return n.outputs['Value' if op=='DOT_PRODUCT' else 'Vector']
        mul=lambda x,y:op('MULTIPLY',x,y)
        add=lambda x,y:op('ADD',x,y)
        incoming=geo.outputs['Incoming']
        normal=geo.outputs['Normal']
        front=mul(path.outputs['Is Camera Ray'],op('SUBTRACT',1.,geo.outputs['Backfacing']))
        # An irregular network is part of the still-seated sheet only. It
        # resolves to a brief milky granular band rather than radial triangles.
        scatter=1.
        if sheet:
            x=new('ShaderNodeAttribute');x.attribute_name='RestGlass'
            def cell(mode,rate):
                r=new('ShaderNodeTexVoronoi');r.voronoi_dimensions='2D'
                r.feature=mode;r.inputs['Scale'].default_value=rate
                link(x.outputs['Vector'],r.inputs['Vector'])
                return r
            a=cell('DISTANCE_TO_EDGE',126.)
            c=cell('F1',126.)
            random=c.outputs['Color']
            border=op('MAXIMUM',0.,op('SUBTRACT',1.,mul(7.5,a.outputs['Distance'])))
            sep=new('ShaderNodeSeparateXYZ')
            link(x.outputs['Vector'],sep.inputs[0])
            intensity=sep.outputs['Z']
            # Correlated normals close to the moving edge, a few millimetric
            # fissures catching the strip highlights well ahead of that edge.
            jitter=new('ShaderNodeTexNoise');jitter.noise_dimensions='2D'
            jitter.inputs['Scale'].default_value=1.86
            jitter.inputs['Roughness'].default_value=.55
            jitter.inputs['Detail'].default_value=2.8
            link(x.outputs['Vector'],jitter.inputs['Vector'])
            band=op('POWER',jitter.outputs['Fac'],2.2)
            scatter=mul(add(.12,mul(1.69,intensity)),
                        add(.13,mul(add(.55,mul(1.64,band)),add(mul(1.22,border),mul(.55,random)))))
            ripple=vec('SCALE',vec('SUBTRACT',jitter.outputs['Color'],(.5,.5,.5)),1.87)
            local=vec('SCALE',vec('SUBTRACT',random,(.5,.5,.5)),add(.22,intensity))
            normal=vec('NORMALIZE',vec('ADD',normal,vec('ADD',local,ripple)))
            link(normal,spec.inputs['Normal'])
        tint=new('ShaderNodeBsdfTransparent')
        tint.inputs[0].default_value=(*transmit,1.)
        mix=new('ShaderNodeMixShader')
        link(mul(real,front),mix.inputs[0])
        link(tint.outputs[0],mix.inputs[1]);link(spec.outputs[0],mix.inputs[2])
        ray=vec('REFLECT',vec('SCALE',incoming,-1.),normal)
        def lobe(axis,scale):
            return op('POWER',op('MAXIMUM',0.,vec('DOT_PRODUCT',ray,tuple(unit(np.array(axis))))),scale)
        # Fixed key/fill strips. Directional sweeps, no random frame seed,
        # no emission modulation driven by the frame index.
        peak=op('MAXIMUM',lobe((.57,.57,.59),74.),lobe((-.69,-.61,.39),103.))
        peak=op('MAXIMUM',peak,lobe((.36,-.18,.92),85.))
        strength=mul(front,mul(scatter,add(level,mul(highlight,peak))))
        emit=new('ShaderNodeEmission');emit.inputs[0].default_value=(.835,.929,1.,1.)
        link(strength,emit.inputs[1])
        layer=new('ShaderNodeAddShader')
        link(mix.outputs[0],layer.inputs[0]);link(emit.outputs[0],layer.inputs[1])
        link(layer.outputs[0],out)
        m.cycles.emission_sampling='NONE'
        return m
    return (initial[0],initial[4],
            make('interlocked ice',(.966,.981,.987),.158,.103,.172*bloom,4.18*bloom,True),
            initial[5],
            make('silica face',(.959,.982,.981),.085,.134,.048*rim,3.73*flash),
            make('chip rim',(.938,.975,.978),.149,.176,.083*rim,2.59*flash),
            make('spent',(.891,.93,.933),.204,.236,.053*rim,.53*flash))
