"""R7.6c: optical substructure on the paired-ring glass.
An exposed 24 mm aggregate may have several different reflective subfaces.
Transport its material coordinates and one director all the way from the
pane to the bed. No time-dependent noise, geometry edits or added mass.
"""
import numpy as np
from slab import Packed
from solid import unit
from fallout import optics as baseline


class Faceted(Packed):
    def mesh(self,i,shutter=True):
        state=self.flag[i]
        t=self.clock[i]
        split=((state>=3)&(self.breaks<=t))|(state==4)
        intact=np.flatnonzero(self.birth>t)
        held=np.flatnonzero((state>0)&~split)
        self.active=np.flatnonzero(split[self.parent])
        count=int(4*len(intact)+self.num[held].sum()+4*len(self.active))
        self.director=np.empty((2*count,3),'f')
        self.head=self.piece=0
        if len(intact):self.put(self.panes[i,intact,1],4)
        if len(held):self.put(self.carrier(i,held)[1],self.num[held])
        data=super().mesh(i,shutter)
        if self.piece!=len(self.active) or self.head!=2*count or len(data[0])!=self.head:
            raise ValueError('Mismatched optical coordinates')
        return data

    def put(self,u,cnt):
        basis=np.repeat(u,cnt,axis=0)
        j=self.head
        n=len(basis)
        self.director[j:j+n]=basis
        self.director[j+n:j+2*n]=basis
        self.head+=2*n

    def children(self,i,split,deposits,append):
        def marked(p,u,v,w,speed,cnt,xy,style,rim,tex,settled,burial):
            sub=self.active[self.piece:self.piece+len(cnt)]
            self.piece+=len(sub)
            self.put(u,4)
            a=self.centre[sub]+self.film[self.parent[sub]]
            texture=np.zeros((len(xy),3),dtype='f')
            texture[:,:2]=(self.chip[sub]+a[:,None,:]).reshape(-1,2)
            append(p,u,v,w,speed,cnt,xy,style,rim,texture,settled,burial)
        super().children(i,split,deposits,marked)


def optics(b,mat,style,initial):
    old=baseline(b,mat,style,initial)
    # Keep all unbroken and still-interlocked materials unchanged.
    def finish(name,kind):
        rim=kind=='edge'
        floor=kind=='bed'
        obj=mat(name,(.907,.962,.976),1.,.144 if rim else .108 if floor else .069)
        tree=obj.node_tree;new=tree.nodes.new;link=tree.links.new
        mirror=tree.nodes.get('Principled BSDF')
        out=tree.nodes.get('Material Output').inputs[0]
        def put(a,slot):
            if isinstance(a,(tuple,float,int)):slot.default_value=a
            else:link(a,slot)
        def math(op,a,c):
            n=new('ShaderNodeMath');n.operation=op
            put(a,n.inputs[0]);put(c,n.inputs[1])
            return n.outputs[0]
        def vec(op,a,c=None):
            n=new('ShaderNodeVectorMath');n.operation=op
            put(a,n.inputs[0])
            if c is not None:put(c,n.inputs['Scale' if op=='SCALE' else 1])
            return n.outputs['Value' if op=='DOT_PRODUCT' else 'Vector']
        def attribute(key):
            n=new('ShaderNodeAttribute');n.attribute_name=key
            return n.outputs['Vector']
        mul=lambda a,c:math('MULTIPLY',a,c)
        add=lambda a,c:math('ADD',a,c)
        inv=lambda a:math('SUBTRACT',1.,a)
        pos=lambda a:math('MAXIMUM',0.,a)
        dot=lambda a,c:vec('DOT_PRODUCT',a,c)
        scale=lambda a,c:vec('SCALE',a,c)
        plus=lambda a,c:vec('ADD',a,c)
        norm=lambda a:vec('NORMALIZE',a)
        geo=new('ShaderNodeNewGeometry')
        front=mul(inv(geo.outputs['Backfacing']),new('ShaderNodeLightPath').outputs['Is Camera Ray'])
        n=geo.outputs['Normal']; ray=geo.outputs['Incoming']
        rest=attribute('RestGlass')
        director=attribute('GrainU')
        def tessellation(mode):
            tile=new('ShaderNodeTexVoronoi')
            tile.voronoi_dimensions='2D'
            tile.feature=mode
            tile.inputs['Scale'].default_value=110.
            link(rest,tile.inputs['Vector'])
            return tile
        split=new('ShaderNodeSeparateXYZ')
        link(tessellation('F1').outputs['Color'],split.inputs[0])
        r,g,seed=split.outputs[0],split.outputs[1],split.outputs[2]
        edge=pos(inv(mul(18.,tessellation('DISTANCE_TO_EDGE').outputs['Distance'])))
        # Tilt expressed in the rotating prism frame. At risk of a parallel U
        # on a thin side, let its projected tangent vanish, never renormalize
        # a zero-length vector in host code.
        v=vec('CROSS_PRODUCT',n,director)
        u=vec('CROSS_PRODUCT',v,n)
        jitter=plus(scale(u,add(r,-.5)),scale(v,add(g,-.5)))
        strength=add(.33 if floor else .52 if rim else .27,mul(edge,.37))
        micro=norm(plus(n,scale(jitter,strength)))
        link(micro,mirror.inputs['Normal'])
        cos=math('MINIMUM',1.,math('ABSOLUTE',dot(ray,micro),0.))
        fr=add(.0426,mul(.9574,math('POWER',inv(cos),5.)))
        # Parallel slab response with a specular tail; broken edges scatter
        # more than the faces. No stochastic refraction through many layers.
        plate=math('DIVIDE',mul(2.,fr),add(1.,fr))
        glossy=add(mul(.68 if floor else .54 if rim else .43,plate),
                   mul(.083 if floor else .062,edge))
        if floor:glossy=add(.058,glossy)
        tint=(.893,.955,.958,1.) if floor else (.946,.987,.986,1.) if rim else (.983,.997,.998,1.)
        dye=new('ShaderNodeMixRGB')
        dye.inputs[1].default_value=(1.,1.,1.,1.);dye.inputs[2].default_value=tint
        link(front,dye.inputs[0])
        through=new('ShaderNodeBsdfTransparent')
        link(dye.outputs[0],through.inputs[0])
        body=new('ShaderNodeMixShader')
        link(mul(front,glossy),body.inputs[0])
        link(through.outputs[0],body.inputs[1]);link(mirror.outputs[0],body.inputs[2])
        # Directional lamp images. Narrow enough for individual bright glints
        # without turning the whole 6 cm packet into a white square.
        reflection=vec('REFLECT',scale(ray,-1.),micro)
        def lamp(direction,sharp):
            return math('POWER',pos(dot(reflection,tuple(unit(np.array(direction))))),sharp)
        cool=math('MAXIMUM',lamp((.57,.57,.59),164.),lamp((-.68,-.61,.39),188.))
        hot=math('MAXIMUM',lamp((.38,-.16,.91),155.),lamp((-.11,.8,.58),217.))
        energy=mul(style.get('strip',1.)*(.98 if floor else 1.18 if rim else 1.47),
                   mul(add(.64,mul(.65,seed)),add(.74,mul(1.43,plate))))
        scatter=mul(style.get('edge',1.),add(.027 if floor else .014 if rim else .001,
                    mul(edge,add(.036,mul(.10,seed)))))
        def card(base,color,value):
            em=new('ShaderNodeEmission')
            em.inputs[0].default_value=(*color,1.)
            link(mul(front,value),em.inputs[1])
            out=new('ShaderNodeAddShader')
            link(base,out.inputs[0]);link(em.outputs[0],out.inputs[1])
            return out.outputs[0]
        light=card(body.outputs[0],(.688,.928,1.),add(scatter,mul(energy,cool)))
        link(card(light,(1.,.763,.512),mul(energy,hot)),out)
        obj.cycles.emission_sampling='NONE'
        return obj
    return old[:4]+(finish('Cullet / broken face','face'),finish('Cullet / rim','edge'),finish('Cullet / bed','bed'))
