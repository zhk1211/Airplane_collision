"""Rivet 7.6d | Test contrast from material interfaces, not more dust.

The faceted 7.6c geometry, topology, RestGlass UV, velocity, camera exposure
and light cards stay unchanged. For the selected part of primary rays, trace
one dielectric entry, and allow a matching exit at transmission depth one.
All later layers use the existing straight-through approximation. This is a
bounded transport approximation; overlapping solids can confuse exit order.
"""
import numpy as np

PANE=26
# entry probability, roughness. Rough side walls encounter internal reflection
# more often than broad faces. These parameters are optical controls.
PARAMS=((.41,.039),(.78,.117),(.32,.095))
SWATCH=('clear','facets','dielectric')


def identify(f,i,nfaces):
    """Face indices from the original pane, including its side walls.
    Follow slab.Packed's sub-batches, never screen-space selection.
    """
    now=f.clock[i]
    state=f.flag[i]
    live=np.flatnonzero(f.birth>now)
    split=((state>=3)&(f.breaks<=now))|(state==4)
    held=np.flatnonzero((state>0)&~split)
    child=f.parent[f.active]
    if not np.array_equal(f.active,np.flatnonzero(split[f.parent])):
        raise ValueError('Different subdivision clock')
    selected=np.zeros(nfaces,bool)
    base=count=0
    def mark(panel,sizes):
        nonlocal base,count
        n=len(panel)
        if not n:return
        choose=panel==PANE
        count+=int(choose.sum())
        end=base+n*2+int(sizes.sum())
        selected[base:base+n]=choose
        selected[base+n:base+n*2]=choose
        selected[base+n*2:end]=np.repeat(choose,sizes)
        base=end
    mark(live,np.full(len(live),4,'i'))
    mark(f.panel[held],f.num[held])
    for start in range(0,len(child),60000):
        part=child[start:start+60000]
        mark(f.panel[part],np.full(len(part),4,'i'))
    if base!=nfaces or not count:raise ValueError('Unidentified test pane')
    return selected,count


def treatment(plan,j):
    mode=plan['glass_style']['interface']
    if mode=='prism':return 'all'
    if mode!='triplet':raise ValueError('Unknown optical setting')
    schedule=plan['timeline']
    if not (len(schedule)%3==0 and 0<=j<len(schedule) and not plan['audio'] and not plan['vibration']):
        raise ValueError('Incomplete study')
    start=j-j%3
    if (schedule[start:start+3]!=[schedule[j]]*3 or schedule[j][:2]!=['precision','RA']):
        raise ValueError('Unmatched exposure')
    return SWATCH[j%3]


def reassign(original,sel,method):
    if original.min()<0 or original.max()>6:raise ValueError('Not the expected 7 materials')
    ids=original.copy()
    if method=='clear':
        ids[sel]=10
    elif method=='dielectric':
        ids[sel&(original>=4)]+=3
    elif method=='all':
        ids[original>=4]+=3
    elif method!='facets':
        raise ValueError('Unknown optical control')
    return ids


def glass_material(source,weight,rough):
    """Replace only the through/reflect mixture, preserving both light cards."""
    mat=source.copy()
    mat.name='Dielectric / '+source.name
    tree=mat.node_tree
    new=tree.nodes.new
    link=tree.links.new
    body,=[n for n in tree.nodes if n.type=='MIX_SHADER']
    targets=[edge.to_socket for edge in body.outputs[0].links]
    if len(targets)!=1:raise ValueError('Changed surface tree')
    def put(v,socket):
        if isinstance(v,(float,int)):socket.default_value=v
        else:link(v,socket)
    def op(name,a,b):
        n=new('ShaderNodeMath');n.operation=name
        put(a,n.inputs[0]);put(b,n.inputs[1])
        return n.outputs[0]
    def mul(a,b):return op('MULTIPLY',a,b)
    ray=new('ShaderNodeLightPath')
    geo=new('ShaderNodeNewGeometry')
    back=geo.outputs['Backfacing']
    enter=mul(weight,mul(ray.outputs['Is Camera Ray'],op('SUBTRACT',1.,back)))
    depth=ray.outputs['Transmission Depth']
    inside=mul(op('GREATER_THAN',depth,.5),op('LESS_THAN',depth,1.5))
    leave=mul(inside,mul(back,op('SUBTRACT',1.,ray.outputs['Is Shadow Ray'])))
    gate=op('MAXIMUM',enter,leave)
    # Opposite caps share their macro normal. Use it, not the perturbed
    # reflection-card normal: the former gives a physically paired exit.
    real=new('ShaderNodeBsdfGlass')
    real.inputs['Color'].default_value=(.988,.997,.998,1.)
    real.inputs['IOR'].default_value=1.52
    real.inputs['Roughness'].default_value=rough
    mix=new('ShaderNodeMixShader')
    link(gate,mix.inputs[0]);link(body.outputs[0],mix.inputs[1]);link(real.outputs[0],mix.inputs[2])
    link(mix.outputs[0],targets[0])
    if len(targets[0].links)!=1 or targets[0].links[0].from_node!=mix:raise ValueError('Inactive glass closure')
    return mat


def finishes(infill):
    if len(infill.materials)!=7:raise ValueError('Changed glazing palette')
    result=[glass_material(m,*p) for m,p in zip(infill.materials[4:],PARAMS)]
    clear=infill.b.data.materials.new('Diagnostic / transparent control')
    clear.use_nodes=True
    t=clear.node_tree;t.nodes.clear()
    link=t.nodes.new('ShaderNodeBsdfTransparent')
    link.inputs['Color'].default_value=(1.,1.,1.,1.)
    t.links.new(link.outputs[0],t.nodes.new('ShaderNodeOutputMaterial').inputs[0])
    return result+[clear]


def select(infill,plan,j,frame,audit):
    method=treatment(plan,j)
    me=infill.object.children[0].data
    if not hasattr(infill,'interfaces'):infill.interfaces=finishes(infill)
    if len(me.materials)==7:
        for obj in infill.interfaces:me.materials.append(obj)
        original=np.empty(len(me.polygons),'i')
        me.polygons.foreach_get('material_index',original)
        if method=='all':target,count=None,0
        else:target,count=identify(infill.facade,frame-90,len(original))
        infill.restore=(frame,original,target,count)
    f,original,target,count=infill.restore
    if (f!=frame or len(original)!=len(me.polygons) or len(me.materials)!=11):
        raise ValueError('Stale per-frame state')
    ids=reassign(original,target,method)
    me.polygons.foreach_set('material_index',ids)
    me.update()
    if audit:
        returned=np.empty_like(ids)
        me.polygons.foreach_get('material_index',returned)
        if not np.array_equal(returned,ids):raise ValueError('Failed material assignment')
        if target is not None and not np.array_equal(returned[~target],original[~target]):
            raise ValueError('Changed a second window')
        if np.any(returned==10) and method!='clear':raise ValueError('Unexpected hidden material')
        print('INTERFACE',frame,method,count,int((original!=returned).sum()),flush=True)
