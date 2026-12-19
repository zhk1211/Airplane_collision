"""R7.6 | Surface reconstruction for the same conserved dicing cache.
Only a point representing loose glass can cast a flying facet. An independent
height/coverage field reconstructs the bed thickness under settled packets.
All fields can be evaluated out of order or after a restart. No bpy import.
"""
import numpy as np
from crystal import unit

PITCH=.060
DEPTH=.009
SOLID=.64
BASE=.0069


def bed(xy,area,pitch=PITCH):
    """Quadratic B-spline, 3x3 support. The map is on a fixed world lattice;
    cropping it to active cells is a memory optimization only. Returns the
    dimensionless number of sheet layers, not a second collision surface.
    """
    if not (len(xy)==len(area)>0 and pitch>0 and (area>0).all() and np.isfinite(xy).all()):
        raise ValueError('Invalid deposit')
    t=xy.astype('d')/pitch
    ij=np.floor(t+.5).astype('i')
    base=ij.min(0)-4
    ij-=base
    size=ij.max(0)+5
    if np.prod(size)>4_000_000:raise ValueError('Unbounded floor field')
    d=t-(base+ij)
    weights=(.5*(.5-d)**2,.75-d*d,.5*(.5+d)**2)
    x,y=ij.T;stride=size[0]
    key=y*stride+x
    layer=np.zeros(int(np.prod(size)),dtype='d')
    for j,w in enumerate(weights):
        for k,r in enumerate(weights):
            np.add.at(layer,key+stride*(j-1)+k-1,area*w[:,1]*r[:,0])
    layer=layer.reshape(size[::-1])/(pitch*pitch)
    # A compact repose footprint: one conservative separable spreading pass.
    # This is reconstruction, not an angle-of-repose or grain-contact solve.
    for axis in (0,1):
        layer=.5*layer+.25*(np.roll(layer,1,axis)+np.roll(layer,-1,axis))
    err=abs(float(np.sum(layer)*pitch*pitch)-float(area.astype('d').sum()))
    if err>max(1.e-8,area.sum()*1.e-7):raise ValueError('Lost packet area')
    return base,layer,key,err


def optics(b,mat,style,initial):
    amount=style.get('bloom',1.)
    def broken(name,kind):
        m=mat(name,(.9,.926,.946),.99,dict(crest=.073,face=.058,rim=.103,floor=.164)[kind])
        tree=m.node_tree; new=tree.nodes.new; link=tree.links.new
        spec=tree.nodes.get('Principled BSDF')
        out=tree.nodes.get('Material Output').inputs[0]
        geo=new('ShaderNodeNewGeometry')
        path=new('ShaderNodeLightPath')
        def plug(x,slot):
            if isinstance(x,(tuple,float,int)):slot.default_value=x
            else:link(x,slot)
        def op(mode,a,c):
            node=new('ShaderNodeMath');node.operation=mode
            plug(a,node.inputs[0]);plug(c,node.inputs[1]);return node.outputs[0]
        def vec(mode,a,c=None):
            node=new('ShaderNodeVectorMath');node.operation=mode
            plug(a,node.inputs[0])
            if c is not None:plug(c,node.inputs['Scale' if mode=='SCALE' else 1])
            return node.outputs['Value' if mode=='DOT_PRODUCT' else 'Vector']
        mul=lambda a,c:op('MULTIPLY',a,c)
        add=lambda a,c:op('ADD',a,c)
        inv=lambda a:op('SUBTRACT',1.,a)
        power=lambda a,c:op('POWER',op('MAXIMUM',0.,a),c)
        n=geo.outputs['Normal']
        incoming=geo.outputs['Incoming']
        front=mul(path.outputs['Is Camera Ray'],inv(geo.outputs['Backfacing']))
        tint=new('ShaderNodeBsdfTransparent')
        if kind=='crest':
            coord=new('ShaderNodeAttribute');coord.attribute_name='RestGlass'
            sep=new('ShaderNodeSeparateXYZ')
            link(coord.outputs['Vector'],sep.inputs[0])
            layer=sep.outputs['Z']
            def cells(feature):
                v=new('ShaderNodeTexVoronoi')
                v.voronoi_dimensions='2D';v.feature=feature
                v.inputs['Scale'].default_value=110.
                link(coord.outputs['Vector'],v.inputs['Vector'])
                return v
            tile=cells('F1')
            rgb=tile.outputs['Color']
            channel=new('ShaderNodeSeparateXYZ')
            link(rgb,channel.inputs[0])
            border=op('MAXIMUM',0.,inv(mul(12.6,cells('DISTANCE_TO_EDGE').outputs['Distance'])))
            rand=channel.outputs[2]
            normals=vec('SUBTRACT',rgb,(.5,.5,.5))
            texture=new('ShaderNodeTexNoise');texture.noise_dimensions='2D'
            texture.inputs['Scale'].default_value=4.26
            texture.inputs['Roughness'].default_value=.59
            texture.inputs['Detail'].default_value=1.85
            link(coord.outputs['Vector'],texture.inputs['Vector'])
            tilt=vec('ADD',vec('SCALE',normals,add(.104,mul(layer,1.3))),
               vec('SCALE',vec('SUBTRACT',texture.outputs['Color'],(.5,.5,.5)),add(.14,mul(layer,1.09))))
            strength=mul(amount,add(.056,mul(1.82,layer)))
            normal=vec('NORMALIZE',vec('ADD',n,tilt))
            link(normal,spec.inputs['Normal'])
            tint.inputs[0].default_value=(.94,.97,.979,1.)
            spec_weight=add(.074,mul(layer,.073))
            shape=mul(front,mul(strength,add(.11,add(mul(border,.95),mul(.62,rand)))))
            base,gain=.21,4.5
        else:
            # Thin dielectrics at full coverage: avoid squaring absorption
            # and specular contrast on every entry/exit. Use a single front
            # lobe with an angle-dependent tail, neutral grazing transmission.
            normal=n
            grazing=power(inv(op('MINIMUM',1.,op('ABSOLUTE',vec('DOT_PRODUCT',n,incoming),0.))),4.)
            base,gain,spec0,falloff=({'face':(.004,1.75,.034,.195),
                'rim':(.019,1.27,.064,.186),'floor':(.036,.83,.23,.22)})[kind]
            stain=(.983,.996,.999,1.) if kind!='floor' else (.891,.956,.962,1.)
            mixcolor=new('ShaderNodeMixRGB')
            mixcolor.inputs[1].default_value=(1.,1.,1.,1.)
            mixcolor.inputs[2].default_value=stain
            link(front,mixcolor.inputs[0]);link(mixcolor.outputs[0],tint.inputs[0])
            spec_weight=add(spec0,mul(falloff,grazing))
            shape=mul(front,add(.94,mul(.7,grazing)))
            gain*=style.get('strip',1.)
            base*=style.get('edge',1.)
        mix=new('ShaderNodeMixShader')
        link(mul(front,spec_weight),mix.inputs[0])
        link(tint.outputs[0],mix.inputs[1]);link(spec.outputs[0],mix.inputs[2])
        ray=vec('REFLECT',vec('SCALE',incoming,-1.),normal)
        def lobe(axis,sharpness):
            return power(vec('DOT_PRODUCT',ray,tuple(unit(np.array(axis)))),sharpness)
        cool=op('MAXIMUM',lobe((.57,.57,.59),134.),lobe((-.68,-.61,.39),112.))
        gold=op('MAXIMUM',lobe((.38,-.16,.91),82.),lobe((-.11,.8,.58),130.))
        body=new('ShaderNodeAddShader')
        link(mix.outputs[0],body.inputs[0])
        def highlight(color,gain):
            h=new('ShaderNodeEmission')
            h.inputs[0].default_value=(*color,1.)
            link(mul(shape,gain),h.inputs[1])
            return h.outputs[0]
        both=new('ShaderNodeAddShader')
        link(highlight((.75,.91,1.),add(base,mul(gain,cool))),both.inputs[0])
        link(highlight((1.,.693,.363),mul(gain*1.17,gold)),both.inputs[1])
        link(both.outputs[0],body.inputs[1])
        link(body.outputs[0],out)
        m.cycles.emission_sampling='NONE'
        return m
    return (initial[0],initial[4],broken('Release front','crest'),initial[5],
            broken('Flying packet / core','face'),broken('Flying packet / rim','rim'),
            broken('Settled fragment','floor'))
