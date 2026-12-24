"""World-space smoke, hot gas, tracked light transport proxies and hot debris."""
from pathlib import Path
import math
import numpy as np
import openvdb as vdb
from flow import DX,O,NX,NY,NZ,datafile
from wing import surface,MAIN,ROOT,RATE,age,physical
from kit import sha,load

def gas(b):
    mat=b.data.materials.new("Wing / smoke and incandescent reaction")
    mat.use_nodes=True
    graph=mat.node_tree
    graph.nodes.clear()
    new=graph.nodes.new;link=graph.links.new
    def put(port,value):
        if isinstance(value,(str,float,tuple,int)):port.default_value=value
        else:link(value,port)
    def field(name):
        a=new('ShaderNodeAttribute');a.attribute_name=name
        return a.outputs['Fac']
    def op(name,x,y):
        a=new('ShaderNodeMath');a.operation=name
        put(a.inputs[0],x);put(a.inputs[1],y)
        return a.outputs[0]
    def mul(x,y):return op('MULTIPLY',x,y)
    def add(x,y):return op('ADD',x,y)
    def scale(x,lo,hi,a,c):
        m=new('ShaderNodeMapRange')
        for port,val in zip(m.inputs,(x,lo,hi,a,c)):put(port,val)
        m.clamp=True
        return m.outputs[0]
    def tex(v,s,d,r,warp):
        n=new('ShaderNodeTexNoise')
        for k,q in [('Vector',v),('Scale',s),('Detail',d),('Roughness',r),('Distortion',warp)]:
            put(n.inputs[k],q)
        return n.outputs['Fac']
    pos=new('ShaderNodeTexCoord').outputs['Object']
    translate=new('ShaderNodeVectorMath');translate.operation='ADD'
    put(translate.inputs[0],pos)
    p=translate.outputs[0]
    large=tex(p,3.86,3.51,.645,.275)
    fract=large
    fuel=field('radiance');hot=field('incandescence');ash=field('density')
    folds=scale(fract,.328,.673,.256,1.54)
    variation=scale(fract,.31,.66,.38,1.52)
    dens=mul(2.66,mul(ash,variation))
    lum=mul(fuel,op('POWER',folds,2.36))
    scaleout=new('ShaderNodeValue')
    scaleout.outputs[0].default_value=37.
    glow=mul(scaleout.outputs[0],op('DIVIDE',lum,add(1.,mul(.212,lum))))
    palette=new('ShaderNodeValToRGB')
    ramp=palette.color_ramp;ramp.interpolation='EASE'
    colors=[(0.,(.47,.017,.0001,1.)),(.19,(.87,.061,.00005,1.)),(.351,(1.,.088,.00004,1.)),
            (.565,(1.,.17,.00008,1.)),(.74,(1.,.274,.00013,1.)),(.914,(1.,.444,.00059,1.)),
            (1.,(1.,.625,.0051,1.))]
    ramp.elements[0].color=colors[0][1];ramp.elements[1].color=colors[-1][1]
    for t,c in colors[1:-1]:ramp.elements.new(t).color=c
    pigment=add(mul(.588,hot),mul(.395,op('POWER',lum,.52)))
    put(palette.inputs[0],pigment)
    # One low-order in-scatter approximation computed from the actual
    # cloudy medium. No singularities or hidden light bulbs in smoke.
    def rgb(what,x,y,scalar=False):
        a=new('ShaderNodeVectorMath');a.operation=what
        put(a.inputs[0],x);put(a.inputs['Scale'] if scalar else a.inputs[1],y)
        return a.outputs['Vector']
    def times(rgbval,fac):return rgb('SCALE',rgbval,fac,True)
    energy=times(palette.outputs[0],glow)
    low=times((1.,.232,.026),mul(field('bounce'),variation))
    sky=times((.59,.78,1.),mul(field('sky'),variation))
    light=rgb('ADD',rgb('ADD',energy,low),sky)
    vol=new('ShaderNodeVolumePrincipled')
    for name,val in [('Color',(.213,.225,.245,1.)),('Anisotropy',.194),
        ('Density Attribute',''),('Temperature Attribute',''),('Color Attribute',''),
        ('Density',dens),('Emission Strength',1.),('Emission Color',light)]:
        put(vol.inputs[name],val)
    link(vol.outputs[0],new('ShaderNodeOutputMaterial').inputs['Volume'])
    return mat,translate.inputs[1],scaleout.outputs[0]

def unpack(f):
    raw=np.fromfile(datafile(f),'<u4').reshape(-1,2)
    j=raw[:,0];bits=raw[:,1]
    if len(j)==0 or int(j.max())>=NX*NY*NZ:raise ValueError('Gas extent')
    ids=np.column_stack([j%NX,(j//NX)%NY,j//(NX*NY)]).astype('i')
    low=ids.min(0);dim=ids.max(0)+1-low
    den=4.*np.square((bits&2047).astype('f')*(1./2047.))
    light=2.*np.square(((bits>>11)&2047).astype('f')*(1./2047.))
    glow=(bits>>22).astype('f')*(1./1023.)
    return ids,low,dim,den,light,glow

def scatter(ids,den,light):
    """Approximate low-frequency warm in-scatter and cool rim in world space.
    Samples are cell averages on a 30 cm auxiliary grid. No per-shot 2D
    masks. Keep it independent of the VDB split. This is not a full RTE.
    """
    size=4
    shape=tuple((a+size-1)//size for a in (NX,NY,NZ))
    idx=(ids//size).T
    keys=np.ravel_multi_index(tuple(idx),shape)
    def pool(a):
        return np.bincount(keys,weights=a,minlength=math.prod(shape)).reshape(shape).astype('f')/(size**3)
    rho=pool(den);rad=pool(light)
    def blur(a):
        for i in range(3):
            v=np.swapaxes(a,0,i)
            u=.5*v
            u[1:]+=.25*v[:-1];u[:-1]+=.25*v[1:]
            a=np.swapaxes(u,i,0)
        return a
    # Directional cool light and ambient occlusion from above and the
    # apron. Use column-integrated extinction, not distance from a point.
    def sky(a,axis,reverse):
        if reverse:a=np.flip(a,axis=axis)
        depth=(np.cumsum(a,axis=axis)-.5*a)*(2.66*DX*size)
        value=np.exp(-np.minimum(14.,.674*depth))
        return np.flip(value,axis=axis) if reverse else value
    cool=blur(.54*sky(rho,2,True)+.31*sky(rho,1,False)+.15*sky(rho,0,False))
    # Each diffusion iteration is attenuated by local optical thickness.
    # The long-scale term is deliberately weak to preserve shadowed lobes.
    absorb=np.exp(-rho*(1.16*DX*size))
    warm=rad
    for k in range(8):
        warm=absorb*blur(warm)
        if k==1:short=warm
    sun=(2.65*short+4.29*warm)
    env=.0067+.065*cool
    def gather(a):
        # Trilinear prolongation in bounded blocks, cell-centred both ways.
        l=np.empty(len(ids),'f')
        f=np.pad(a,1)
        for t in range(0,len(ids),160000):
            interval=slice(t,t+160000)
            v=(ids[interval].astype('f')+.5)/size+.5
            m=np.floor(v).astype('i')
            off=np.ravel_multi_index(tuple(m.T),f.shape)
            x,y,z=(v-m.astype('f')).T
            flat=f.ravel()
            def at(k):
                return flat[k]+z*(flat[k+1]-flat[k])
            def line(k):
                return (1.-y)*at(k)+y*at(k+f.shape[2])
            l[interval]=(1.-x)*line(off)+x*line(off+f.shape[1]*f.shape[2])
        return l
    warm=den*np.minimum(1.34,gather(sun))
    cool=den*gather(env)
    if not (np.isfinite(warm+cool).all() and warm.min()>=0 and cool.min()>=0):
        raise ValueError('Bad in-scatter')
    return warm,cool

def tile(path,ids,den,light,glow,warm,sky):
    low=ids.min(0);dim=ids.max(0)+1-low
    q=tuple((ids-low).T)
    x,y,z=O
    tx=vdb.createLinearTransform([[DX,0.,0.,0.],[0.,DX,0.,0.],[0.,0.,DX,0.],[x,y,z,1.]])
    fields=[]
    for key,val in (('density',den),('radiance',light),('incandescence',glow),('bounce',warm),('sky',sky)):
        grid=vdb.FloatGrid()
        grid.name=key;grid.transform=tx;grid.gridClass=vdb.GridClass.FOG_VOLUME
        a=np.zeros(tuple(dim),'f');a[q]=val
        grid.copyFromArray(a,ijk=tuple(map(int,low)),tolerance=.000004)
        fields.append(grid)
        del a
    tmp=path.with_suffix('.next.vdb')
    vdb.write(str(tmp),grids=fields);tmp.replace(path)

def grids(f,path):
    ids,low,dim,den,light,glow=unpack(f)
    warm,sky=scatter(ids,den,light)
    print('SCATTER',f,len(warm),round(float(warm.sum(dtype='d')*DX**3),6),
          round(float(sky.sum(dtype='d')*DX**3),6),flush=True)
    # Choose the widest empty x gap in a band *between* our two sites.
    # The velocity solve, radiance integrals and camera remain in world space.
    # X support must be disjoint even for trilinear texture filtering.
    nx=np.bincount(ids[:,0],minlength=NX)
    occupied=np.flatnonzero(nx)
    dx=np.diff(occupied)
    mid=O[0]+DX*(occupied[:-1]+.5*dx)
    permitted=(mid>-11.5)&(mid<-7.4)&(dx>=4)
    if f>=ROOT and np.any(permitted):
        i=int(np.argmax(dx*permitted))
        side=ids[:,0]<=occupied[i]
        boxes=[(path,side),(path.with_name(path.stem+'_seam.vdb'),~side)]
    else:boxes=[(path,slice(None))]
    total=0
    for target,keep in boxes:
        tile(target,ids[keep],den[keep],light[keep],glow[keep],warm[keep],sky[keep])
        total+=len(ids[keep])
    if total!=len(ids):raise ValueError('VDB packing lost a voxel')
    paths=[k for k,_ in boxes]
    print('BOXES',f,total,len(boxes),flush=True)
    # Triaged heating lobes: cap, undersurface, root. Integrate the actual
    # luminous field; do not set a global colour grade as a function of time.
    pts=np.array(O,dtype='f')+ids.astype('f')*DX
    parts=np.where(pts[:,0]>-9.3,2,np.where(pts[:,2]<5.02,1,0))
    centers=[]
    for k in range(3):
        weights=(parts==k)*light
        power=weights.sum(dtype='d')
        center=(pts*weights[:,None]).sum(axis=0,dtype='d')/max(1.e-8,power)
        centers.append((float(power*DX**3),center))
    return centers,float(den.sum(dtype='d')*DX**3),len(ids),paths

def flecks(raw):
    rng=np.random.default_rng(77304)
    for idx,frame,num in ((0,MAIN,487),(1,ROOT,206)):
        for j in range(num):
            late=rng.random()<.42
            birth=frame+(rng.uniform(.43,2.942) if late else rng.exponential(.081))*RATE
            if birth>=329:continue
            y=np.interp(birth,np.arange(90,330),raw['y'])
            p=np.array(surface(idx,y))
            vy=float(np.interp(birth,np.arange(90,330),raw['v']))
            theta=rng.uniform(0,2*math.pi)
            below=not idx and rng.random()<.46
            strength=rng.uniform(6.22,19.13)*(.643 if late else 1.)*(.78 if idx else 1.)
            h=rng.uniform(-.12,.96)
            r=math.sqrt(1-h*h)
            p+=np.array([rng.normal(0,.29),rng.normal(0,.23),-1.012 if below else .14])
            v=np.array([strength*r*math.cos(theta)-.6,strength*r*math.sin(theta)+vy-1.87,
                        (-1 if below else 1.)*(3.42+h*strength)])
            yield birth,p,v,rng.uniform(.443,1.36),rng.uniform(.007,.0251)*(.94 if late else 1.)
    # A small directed fan of faster fragments. Seed each handful at the
    # skin once, then let drag, inertia and gravity separate them. No
    # individual frame coordinates and no salvos into an engine inlet.
    for k,f,t,span,heading,elev,n in (
            (0,MAIN,.041,.067,2.88,.84,36),
            (0,MAIN,.082,.038,-.32,.42,21),
            (0,MAIN,.176,.059,-2.61,-.77,29),
            (1,ROOT,.054,.06,2.42,.51,17),
            (1,ROOT,.187,.052,2.99,.91,12)):
        for _ in range(n):
            birth=f+max(0.,rng.normal(t,span*.57))*RATE
            nose=float(np.interp(birth,np.arange(90,330),raw['y']))
            vy=float(np.interp(birth,np.arange(90,330),raw['v']))
            p=np.array(surface(k,nose))
            p+=np.array([rng.normal(-.11,.22),rng.normal(-.17,.23),-1.09 if elev<0 else .22])
            az=rng.normal(heading,.19);angle=rng.normal(elev,.29)
            speed=rng.uniform(14.55,27.82)*(.713 if k else 1.)
            v=np.array([speed*math.cos(az)*math.cos(angle),
                        speed*math.sin(az)*math.cos(angle)+vy-3.68,speed*math.sin(angle)])
            yield birth,p,v,rng.uniform(.355,.927),rng.uniform(.011,.026)

class Jet:
    def __init__(self,b,obj,light,style,raw):
        self.b=b;self.obj=obj;self.style=style
        self.dir=Path('medium').resolve()
        if self.dir.parent!=Path.cwd():raise ValueError('Wrong air staging directory')
        self.dir.mkdir(exist_ok=True)
        self.material,self.shift,self.emission=gas(b)
        self.rec=load('flow.json')
        self.clouds=[];self.lights=[]
        for k in range(3):
            source=light((0,0,0),(1.,.317,.041),0.,1.)
            # Reflection proxies are for surfaces only. The gas already emits
            # its own light via radiance and should not reveal a proxy bulb.
            source.data.volume_factor=0.
            source.visible_volume_scatter=False
            self.lights.append(source)
        # Broad, indirect response from the illuminated mist; no shadowless
        # emitter at the camera, no modifications to the original materials.
        self.spill=light((0,0,0),(1.,.306,.018),0.,3.91)
        self.spill.data.volume_factor=0.
        self.spill.visible_volume_scatter=False
        self.sparks=list(flecks(raw))

    def update(self,f,x,y,rod,flush,colors):
        if f<MAIN:return
        b=self.b
        for cloud in self.clouds:
            data=cloud.data
            b.data.objects.remove(cloud,do_unlink=True)
            data.grids.unload()
            b.data.volumes.remove(data)
        self.clouds.clear()
        if sha(datafile(f))!=self.rec['frames'][str(f)]:raise ValueError('Unexpected gas cache')
        points,density,active,paths=grids(f,self.dir/f'wing_{f:03d}.vdb')
        for path in paths:
            data=b.data.volumes.new(f'R11 gas {f}')
            data.filepath=str(path)
            data.is_sequence=False
            data.render.clipping=.000045
            data.render.step_size=.054
            data.grids.load()
            if set(data.grids.keys())!={'density','radiance','incandescence','bounce','sky'}:
                raise ValueError(data.grids.error_message)
            data.materials.append(self.material)
            self.clouds.append(self.obj('Flightline / turbulent air',data))
        t=age(f)
        self.shift.default_value=(.746*t,.51*t,-2.93*t)
        self.emission.default_value=23.2+10.84*math.exp(-((t-.282)/.445)**2)
        record=[]
        for k,(e,pos) in enumerate(points):
            lamp=self.lights[k]
            # Finite emitters only. No auxiliary light on the camera.
            lamp.location=pos
            power=(123000.,87200.,62500.)[k]*(1.-math.exp(-e/(34.,22.,13.)[k]))
            lamp.data.energy=power*(2.32 if k<2 else 1.29)
            heat=1.-math.exp(-e/22.)
            lamp.data.color=(1.,.154+.219*heat,.001+.004*heat)
            lamp.data.shadow_soft_size=.93+2.18*(1.-math.exp(-e/34.))
            record.extend((round(e,4),round(lamp.data.energy,1),*[round(float(v),3) for v in pos]))
        self.spill.location=np.array(surface(0,y))+[-.55,-2.85,-.815]
        self.spill.data.energy=116000.*(1.-math.exp(-points[0][0]/39.))*math.exp(-((t-.473)/.859)**2)
        n=0
        for birth,p,v,life,rad in self.sparks:
            age_s=physical(f)-physical(birth)
            if age_s<0 or age_s>=life:continue
            def flight(a):
                return p+v*((1.-math.exp(-1.38*a))/1.38)-[0.,0.,4.68*a*a]
            head=flight(age_s);tail=flight(max(0.,age_s-.0053))
            if head[2]<.038 or np.linalg.norm(head-tail)<.001:continue
            ratio=age_s/life;r=rad*(1.-ratio)**.581
            rod(colors[2 if ratio<.147 else 1 if ratio<.66 else 0],head,tail,r,5,r*.104)
            n+=1
        if n:flush()
        print('WING',f,active,round(density,3),n,*record,flush=True)
