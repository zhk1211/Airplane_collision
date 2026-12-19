"""One mesh per exposure for the physically partitioned window infill.
No bpy import is needed for independent geometry and clock checks.
"""
from pathlib import Path
import numpy as np


def unit(x):
    return x/np.maximum(np.linalg.norm(x,axis=-1,keepdims=True),1.e-9)


class Facade:
    def __init__(self,path,insert=False):
        with np.load(path,allow_pickle=False) as d:
            ticks=d['ticks']
            if not np.array_equal(ticks, np.arange(40,280) if insert else
                                  np.r_[np.arange(0,61,10),np.arange(64,993,4)]):
                raise ValueError('Incompatible glazing clock')
            self.info=d['info']
            self.rim=d['rim']
            self.index=d['counts']
            self.ids=d['ids']
            self.state=d['state']
            self.pos=d['pos']
            self.rot=d['R']
        self.num=self.info[:,3].astype('i')
        self.base=np.cumsum(self.num)-self.num
        if sum(self.num)!=len(self.rim) or len(self.index)!=241 or self.index[-1]!=len(self.ids):
            raise ValueError('Incorrect plate topology')
        last=np.zeros((len(self.info),3),dtype='<i4')
        prev=np.zeros((len(self.info),2,3),dtype='<i2')
        for start,end in zip(self.index[:-1],self.index[1:]):
            ids=self.ids[start:end]
            self.pos[start:end]+=last[ids]
            self.rot[start:end]+=prev[ids]
            last[ids]=self.pos[start:end]
            prev[ids]=self.rot[start:end]

    def rows(self,i):
        if not 0<=i<240:raise ValueError('Outside the film')
        return slice(self.index[i],self.index[i+1])

    def data(self,i):
        sel=self.rows(i)
        ids=self.ids[sel]
        pos=self.pos[sel].astype('f')*.00025
        r=self.rot[sel].astype('f')/32760.
        u=unit(r[:,0])
        n=unit(np.cross(r[:,1],u))
        z=np.cross(u,n)
        return ids,self.state[sel],pos,u,z,n

    def mesh(self,i,shutter=True):
        ids,state,p,u,v,n=self.data(i)
        # One packed vertex loop at either surface and a thickness rim.
        # In a continuing panel there is no cosmetic crack before front arrival.
        cnt=self.num[ids]
        ext=np.cumsum(cnt,dtype='i')
        h=int(ext[-1])
        block=np.repeat(np.arange(len(cnt),dtype='i'),cnt)
        local=np.arange(h,dtype='i')-(ext-cnt)[block]
        rim=self.rim[self.base[ids][block]+local]
        lost=np.where(state==0,1.,.9976).astype('f')
        a=(rim[:,0]*lost[block])[:,None]
        b=(rim[:,1]*lost[block])[:,None]
        thickness=np.full((len(ids),1),.0045,dtype='f')
        def shape(p,u,v,n):
            body=p[block]+u[block]*a+v[block]*b
            face=(n*thickness)[block]
            return np.concatenate([body-face,body+face])
        verts=shape(p,u,v,n)
        velocity=None
        if shutter:
            samples=[]
            for j in (max(0,i-1),min(239,i+1)):
                other,_,pp,uu,vv,nn=self.data(j)
                lookup=np.full(len(self.info),-1,dtype='i')
                lookup[other]=np.arange(len(other))
                r=lookup[ids]
                ok=(r>=0)&(j!=i)
                coords=[np.where(ok[:,None],y[r],x) for x,y in zip((p,u,v,n),(pp,uu,vv,nn))]
                samples.append((ok,shape(*coords)))
            lo,hi=samples
            den=np.maximum(1,lo[0].astype('i')+hi[0])[block]
            velocity=((hi[1]-lo[1])*(30./np.tile(den,2))[:,None]).astype('f')
        idx=np.arange(h,dtype='i')
        stop=local+1==cnt[block]
        nxt=np.where(stop,idx-local,idx+1)
        rear=idx+cnt[block]-1-2*local
        walls=np.column_stack([idx,idx+h,nxt+h,nxt]).ravel()
        loops=np.concatenate([idx,rear+h,walls]).astype('i')
        counts=np.concatenate([cnt,cnt,np.full(h,4,dtype='i')])
        starts=np.cumsum(counts,dtype='i')-counts
        small=self.info[ids,4]<.0038
        hull=np.where(state==0,0,np.where(small,3,1))
        side=np.where(ids<40,4,np.where(state==0,5,np.where(state==1,6,2)))
        materials=np.concatenate([hull,hull,side[block]]).astype('i')
        if not (np.isfinite(verts).all() and (velocity is None or np.isfinite(velocity).all())):
            raise ValueError('Invalid glazing motion')
        return verts,loops,starts,materials,velocity


def finishes(b,mat,style):
    # External reflection of a thin parallel slab. Both faces are in the
    # geometry; account for front+back at entry and simply pass the exit.
    # Applying glass->air Fresnel on an *unbent* camera ray at the second
    # surface would create false total internal reflection above ~41 degrees.
    def film(name,color,roughness,ior,perturb):
        m=mat(name,(.942,.973,1.),1.,roughness)
        nt=m.node_tree;link=nt.links.new;new=nt.nodes.new
        mirror=nt.nodes.get('Principled BSDF')
        tint=new('ShaderNodeBsdfTransparent')
        tint.inputs[0].default_value=(*color,1.)
        out=nt.nodes.get('Material Output').inputs[0]
        if ior==1.:
            link(tint.outputs[0],out)
            return m
        def math(op,x,y=None):
            node=new('ShaderNodeMath')
            node.operation=op
            for i,k in enumerate((x,y)):
                if k is None:continue
                if isinstance(k,(float,int)):node.inputs[i].default_value=k
                else:link(k,node.inputs[i])
            return node.outputs[0]
        geo=new('ShaderNodeNewGeometry')
        path=new('ShaderNodeLightPath')
        fresnel=new('ShaderNodeFresnel')
        fresnel.inputs[0].default_value=ior
        if perturb:
            tex=new('ShaderNodeTexNoise')
            tex.inputs['Scale'].default_value=.82
            tex.inputs['Detail'].default_value=2.
            bump=new('ShaderNodeBump')
            bump.inputs['Distance'].default_value=.0026
            bump.inputs['Strength'].default_value=.51
            link(geo.outputs['Position'],tex.inputs['Vector'])
            link(tex.outputs['Fac'],bump.inputs['Height'])
            link(bump.outputs['Normal'],mirror.inputs['Normal'])
            link(bump.outputs['Normal'],fresnel.inputs['Normal'])
        # Incoherent multiple reflections in a parallel lossless plate:
        # R = r+(1-r)^2 r/(1-r^2) = 2r/(1+r). Absorption is modelled on
        # through paths only, once per interface, not in this summation.
        r=fresnel.outputs['Fac']
        weight=math('DIVIDE',math('MULTIPLY',2.,r),math('ADD',1.,r))
        bypass=math('MAXIMUM',geo.outputs['Backfacing'],
                    math('MAXIMUM',path.outputs['Is Shadow Ray'],path.outputs['Is Glossy Ray']))
        mix=new('ShaderNodeMixShader')
        link(math('MULTIPLY',weight,math('SUBTRACT',1.,bypass)),mix.inputs[0])
        link(tint.outputs[0],mix.inputs[1]);link(mirror.outputs[0],mix.inputs[2])
        lift=float(style.get('strip',0.))
        if lift and not perturb:
            # Deterministic elongated reflection cards for released facets.
            # Approximate strip lights at fixed directions in world space;
            # no illumination of neighbouring meshes, no timed random flashes.
            # With 24 samples, a tiny overhead source would be very noisy.
            def vector(op,x,y=None,dot=False):
                node=new('ShaderNodeVectorMath')
                node.operation=op
                link(x,node.inputs[0])
                if isinstance(y,tuple):node.inputs[1].default_value=y
                elif y is not None:link(y,node.inputs[1])
                return node.outputs['Value' if dot else 'Vector']
            # Incoming points towards the camera, so reflect(-Incoming,N).
            incoming=vector('SCALE',geo.outputs['Incoming'])
            incoming.node.inputs['Scale'].default_value=-1.
            ray=vector('REFLECT',incoming,geo.outputs['Normal'])
            cards=[]
            for xyz,width,height in (((.57,.57,.59),.42,.119),
                                     ((-.69,-.61,.39),.48,.096),
                                     ((.36,-.18,.92),.64,.103)):
                a=np.asarray(xyz);a/=np.linalg.norm(a)
                u=np.cross(a,[0.,0.,1.]);u/=np.linalg.norm(u)
                v=np.cross(a,u)
                def direction(axis):
                    return vector('DOT_PRODUCT',ray,tuple(axis),True)
                def rolloff(axis,width):
                    return math('DIVIDE',math('ABSOLUTE',direction(axis)),width)
                x=rolloff(u,width);y=rolloff(v,height)
                e=math('ADD',math('MULTIPLY',x,x),math('MULTIPLY',y,y))
                mask=math('MAXIMUM',0.,math('SUBTRACT',1.,e))
                cards.append(math('MULTIPLY',mask,math('GREATER_THAN',direction(a),0.)))
            factor=math('MAXIMUM',math('MAXIMUM',cards[0],cards[1]),cards[2])
            front=math('MULTIPLY',path.outputs['Is Camera Ray'],math('SUBTRACT',1.,geo.outputs['Backfacing']))
            emiss=new('ShaderNodeEmission')
            emiss.inputs[0].default_value=(.668,.854,1.,1.)
            link(math('MULTIPLY',math('MULTIPLY',front,factor),math('MULTIPLY',lift,
                    math('ADD',.5,math('MULTIPLY',3.,weight)))),emiss.inputs[1])
            both=new('ShaderNodeAddShader')
            link(mix.outputs[0],both.inputs[0])
            link(emiss.outputs[0],both.inputs[1])
            link(both.outputs[0],out)
            m.cycles.emission_sampling='NONE'
        else:link(mix.outputs[0],out)
        return m
    boost=float(style.get('edge',1.))
    density=float(style.get('color',1.))
    def dye(c):return tuple(1.-(1.-k)*density for k in c)
    clear=film('Infill / intact optical skin',dye((.917,.964,.976)),.062,1.52,True)
    chip=film('Infill / released glass',dye((.926,.968,.983)),.076,1.48,False)
    edge=mat('Infill / broken edge',(.235,.511,.558),.43,.197,.173*boost)
    micro=film('Infill / small splinters',dye((.848,.923,.962)),.123,1.64,False)
    boot=mat('Infill / perimeter',(.016,.028,.031),.14,.42)
    hide=film('Infill / still fused',(1.,1.,1.),0.,1.,False)
    crack=mat('Infill / advancing front',(.52,.81,.82),.24,.249,.84*boost)
    return (clear,chip,edge,micro,boot,hide,crack)


class WindowMesh:
    def __init__(self,b,mat,obj,path,insert,style):
        self.b=b
        if style.get('interlock'):
            if style.get('volume'):
                from solid import Solid as Granules, optics
                if style.get('rings')==2:
                    from slab import Packed as Granules
                if style.get('facets'):
                    from grainlight import Faceted as Granules, optics
            else:
                from crystal import Granules,optics
            self.facade=Granules(path,insert,style)
            self.materials=optics(b,mat,style,finishes(b,mat,dict(color=style.get('color',1.))))
        else:
            self.facade=Facade(path,insert)
            self.materials=finishes(b,mat,style)
        self.object=obj('04 / glazing',None)
        self.obj=obj
        # The big round key/fill lights illuminate metal but have no physical
        # fixture in the shot. Exclude only the dynamic pane mesh from these
        # emitters. Reflected hangar geometry, emissive lamp housings, the sky
        # and slender real task lights remain visible in the glass. This is
        # not a visibility override on the camera or on steel.
        self.excluded=None
        if style.get('flags',True):
            self.excluded=b.data.collections.new('Lighting / flag softboxes off glazing')
            self.flags=[]
            for ob in b.context.scene.objects:
                if ob.type!='LIGHT':continue
                lamp=ob.data
                soft=(lamp.type=='AREA' and lamp.shape=='DISK' and lamp.size>=.84)
                fill=(lamp.type=='POINT' and lamp.shadow_soft_size>.69)
                if soft or fill:
                    ob.light_linking.receiver_collection=self.excluded
                    self.flags.append(ob)
            if not self.flags:raise ValueError('No softboxes in the scene')

    def update(self,idx,shutter,audit):
        b=self.b
        for ob in list(self.object.children):
            old=ob.data
            b.data.objects.remove(ob,do_unlink=True)
            if not old.users:b.data.meshes.remove(old)
        p,indices,starts,mat,vel=self.facade.mesh(idx,shutter)
        me=b.data.meshes.new('R17 • glass / physical plates')
        me.vertices.add(len(p));me.vertices.foreach_set('co',p.ravel())
        me.loops.add(len(indices));me.loops.foreach_set('vertex_index',indices)
        me.polygons.add(len(starts));me.polygons.foreach_set('loop_start',starts)
        for m in self.materials:me.materials.append(m)
        me.polygons.foreach_set('material_index',mat)
        # foreach_set constructs smooth faces by default, unlike from_pydata.
        # The outer panes and the 9 mm rims share vertices, NOT shading normals.
        me.polygons.foreach_set('use_smooth',np.zeros(len(starts),dtype=np.bool_))
        me.update(calc_edges=True)
        if hasattr(self.facade,'uv'):
            attr=me.attributes.new('RestGlass','FLOAT_VECTOR','POINT')
            attr.data.foreach_set('vector',self.facade.uv.ravel())
            if audit and len(attr.data)!=len(p):raise ValueError('Broken material coordinates')
        if hasattr(self.facade,'director'):
            attr=me.attributes.new('GrainU','FLOAT_VECTOR','POINT')
            attr.data.foreach_set('vector',self.facade.director.ravel())
            if audit and (len(attr.data)!=len(p) or not np.isfinite(self.facade.director).all()):
                raise ValueError('Wrong optical director')
        if shutter:
            attr=me.attributes.new('velocity','FLOAT_VECTOR','POINT')
            attr.data.foreach_set('vector',vel.ravel())
        if audit:
            if me.normals_domain!='FACE':raise ValueError('Smoothed plate or rim')
            for k in {0,len(starts)//2,len(starts)-1}:
                poly=me.polygons[k]
                if poly.use_smooth or me.corner_normals[poly.loop_start].vector.dot(poly.normal)<.999:
                    raise ValueError('Plate and rim share a rounded normal')
            if me.validate(verbose=True):raise ValueError('Invalid splinter topology')
            if len(me.polygons)!=len(mat):raise ValueError('Incorrect face count')
            if shutter and not me.attributes.get('velocity'):raise ValueError('Missing splinter velocities')
        exposed=self.obj('Infill / exposed facets',me,self.object)
        if self.excluded is not None:
            self.excluded.objects.link(exposed)
            self.excluded.collection_objects[0].light_linking.link_state='EXCLUDE'
            if audit and (len(self.excluded.objects)!=1 or
                          self.excluded.collection_objects[0].light_linking.link_state!='EXCLUDE' or
                          any(o.light_linking.receiver_collection!=self.excluded for o in self.flags)):
                raise ValueError('An exposure lost its light linking')
