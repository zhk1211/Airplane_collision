import bpy as b, numpy as np, sys, os, random, time
from mathutils import Vector, Matrix
from math import *
from pathlib import Path

random.seed(173)
R = random.uniform
b.ops.wm.read_factory_settings(use_empty=True)
s = b.context.scene
import csv, json
from pathlib import Path

os.chdir(Path(__file__).resolve().parent)
sys.path.insert(0, str(Path.cwd()))
from kit import load, atomic, valid
from inspect_track import read
from sweep import sweep, smooth_sample

audit = "--audit" in sys.argv
plan = load("manifest.json")
width = plan["width"]
samples = plan["samples"]
fx = plan.get("effects", False)
skin_layer = plan.get("skin",False)
insert = plan.get("chronograph",False)
fine = plan.get("fine_shutter",False)
lips = None
if insert or fine:
    import macro
    if not skin_layer or list(plan["tracks"]) != (["c05"] if insert else ["precision"]):
        raise ValueError("Invalid insert clock")
s.render.engine = "CYCLES"
s.cycles.volume_step_rate = 3.2
if not audit:
    prefs = b.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.refresh_devices()
    target = plan.get("target","gpu5080")
    card = {"gpu5080":"5080","linux5090":"5090"}[target]
    if sys.platform != {"gpu5080":"win32","linux5090":"linux"}[target]:
        raise RuntimeError("Wrong render platform")
    for dev in prefs.devices:
        dev.use = dev.type == "OPTIX" and ("RTX " + card) in dev.name
    if sum(bool(d.use) for d in prefs.devices)!=1:
        raise RuntimeError("Need exactly one matching OptiX GPU: "+card)
    s.cycles.device = "GPU"
    from policy import approved
    approved(plan)
    print("DEVICES", [(d.name, d.type) for d in prefs.devices if d.use], flush=True)
s.cycles.volume_max_steps = 64
s.cycles.transmission_bounces = 2
s.cycles.samples = samples
s.cycles.use_denoising = True
if not audit:
    s.cycles.denoiser = "OPTIX"
s.cycles.max_bounces = 4
s.cycles.diffuse_bounces = 1
s.cycles.glossy_bounces = 2
s.cycles.volume_bounces = 0
s.cycles.transparent_max_bounces = 18 if plan.get("glass") else 8
s.cycles.sample_clamp_indirect = 5.2
s.cycles.sample_clamp_direct=18.0
s.cycles.use_adaptive_sampling = True
s.cycles.adaptive_threshold = plan.get("threshold",.015)
s.cycles.adaptive_min_samples = min(samples, 10)
s.render.resolution_x = width
s.render.resolution_y = round(width * 9 / 16)
s.render.resolution_percentage = 100
s.render.image_settings.file_format = "PNG"
s.render.fps = plan["fps"]
shutter = float(plan.get("shutter", 0.0))
if shutter:
    s.render.use_motion_blur = True
    s.render.motion_blur_shutter = shutter
s.render.use_persistent_data = True
s.view_settings.view_transform = "AgX"
s.view_settings.look = "AgX - Medium High Contrast"
s.view_settings.exposure = plan.get("exposure", -1.32)
s.world = b.data.worlds.new("Polar night")
s.world.use_nodes = True
s.world.node_tree.nodes.get("Background").inputs[0].default_value = (
    0.006,
    0.013,
    0.029,
    1,
)


def horizon():
    # Sparse floodlit sky, deeper overhead. No room-sized scattering volume.
    nt=s.world.node_tree
    new=nt.nodes.new
    link=nt.links.new
    coord=new("ShaderNodeTexCoord")
    xyz=new("ShaderNodeSeparateXYZ")
    link(coord.outputs["Normal"],xyz.inputs[0])
    elev=new("ShaderNodeMath");elev.operation='ABSOLUTE'
    link(xyz.outputs["Z"],elev.inputs[0])
    ramp=new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color=(.043,.084,.144,1.)
    ramp.color_ramp.elements[1].position=.536
    ramp.color_ramp.elements[1].color=(.008,.018,.036,1.)
    link(elev.outputs[0],ramp.inputs[0])
    noise=new("ShaderNodeTexNoise")
    noise.inputs['Scale'].default_value=4.2
    noise.inputs['Detail'].default_value=4.
    link(coord.outputs['Normal'],noise.inputs[0])
    haze=new('ShaderNodeMixRGB')
    haze.blend_type='MULTIPLY'
    haze.inputs[0].default_value=.65
    link(ramp.outputs[0],haze.inputs[1]);link(noise.outputs[0],haze.inputs[2])
    link(haze.outputs[0],nt.nodes.get("Background").inputs[0])


horizon()


def obj(name, data, parent=None):
    o = b.data.objects.new(name, data)
    s.collection.objects.link(o)
    o.parent = parent
    return o


plane = obj("Northstar / 74F", None)
whirls = []
cam = obj("Unit A", b.data.cameras.new("Spherical"))
s.camera = cam
cam.data.clip_end = 600
warm = (1, .566, .166)
ice = (.319, .643, .893)
flame = (1, 0.155, 0.018)


def mat(name, c, m=0, r=0.38, em=0):
    a = b.data.materials.new(name)
    a.use_nodes = True
    n = a.node_tree.nodes.get("Principled BSDF")
    d = n.inputs
    d["Base Color"].default_value = (*c, 1)
    d["Metallic"].default_value = m
    d["Roughness"].default_value = r
    if em:
        d["Emission Color"].default_value = (*c, 1)
        d["Emission Strength"].default_value = em
    return a


def bump(a, scale, dist, strength):
    t = a.node_tree
    ns = t.nodes
    noise = ns.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = 5
    noise.inputs["Roughness"].default_value = 0.63
    t.links.new(ns.new("ShaderNodeTexCoord").outputs["Object"], noise.inputs[0])
    p = ns.new("ShaderNodeBump")
    p.inputs["Distance"].default_value = dist
    p.inputs["Strength"].default_value = strength
    t.links.new(noise.outputs[0], p.inputs["Height"])
    t.links.new(p.outputs[0], ns.get("Principled BSDF").inputs["Normal"])
    return noise


skin = mat("Pearl enamel", (0.59, 0.598, 0.561), 0.24, 0.264)
belly = mat("Belly", (0.122, 0.177, 0.203), 0.63, 0.29)
steel = mat("Alloy", (0.34, 0.39, 0.42), 0.78, 0.26)
chrome = mat("Lip", (.433, .484, .53), .813, .254)
ink = mat("Midnight", (0.015, 0.035, 0.047), 0.37, 0.27)
tire = mat("Rubber", (0.009, 0.009, 0.012), 0, 0.62)
gold = mat("Gold leaf", (0.94, 0.38, 0.041), 0.44, 0.27)
white = mat("Beacon", ice, 0, 0.2, 23)
lamp = mat("Sodium", warm, 0, 0.2, 19)
red = mat("Port", (1, 0.01, 0.002), 0, 0.2, 35)
frame = mat("Frame", (0.16, 0.21, 0.23), 0.55, 0.31)
paint = mat("Powder coat", (0.32, 0.363, 0.37), 0.27, 0.36)
roof = mat("Zinc", (0.115, 0.152, 0.175), 0.55, 0.438)
hazard = mat("Bollard", (0.96, 0.47, 0.024), 0.1)
asphalt = mat("Rain", (0.032, 0.043, 0.056), 0.16, 0.155)
nt = bump(asphalt, 0.61, 0.033, 0.38)
tree = asphalt.node_tree
node = tree.nodes.new("ShaderNodeMapRange")
node.inputs[1].default_value = 0.32
node.inputs[2].default_value = 0.68
node.inputs[3].default_value = 0.08
node.inputs[4].default_value = 0.44
tree.links.new(nt.outputs[0], node.inputs[0])
tree.links.new(node.outputs[0], tree.nodes.get("Principled BSDF").inputs["Roughness"])
# Batch primitives by finish and parent, keeping BVH updates local to moving meshes.
batches = {}
parent = None


def add(m, verts, faces, smooth=False):
    V, H = batches.setdefault((parent, m, smooth), ([], []))
    k = len(V)
    V.extend(verts)
    H.extend(tuple(k + i for i in face) for face in faces)


velocities = {}


def velocity(me, key):
    if key not in velocities:
        return
    v = velocities[key]
    if len(me.vertices) != len(v):
        raise ValueError("Vertex correspondence lost during shutter")
    attribute = me.attributes.new("velocity", "FLOAT_VECTOR", "POINT")
    attribute.data.foreach_set(
        "vector", np.ascontiguousarray(v, dtype=np.float32).reshape(-1)
    )
    me.update()


def flush():
    for (par, m, sm), (vertices, faces) in batches.items():
        me = b.data.meshes.new(m.name)
        me.from_pydata(vertices, [], faces)
        me.materials.append(m)
        o = obj(m.name, me, par)
        velocity(me, (par, m, sm))
        if sm:
            me.polygons.foreach_set("use_smooth", np.ones(len(faces), bool))
    batches.clear()


def box(m, p, d, rot=None):
    x, y, z = [i * 0.5 for i in d]
    pts = [
        (-x, -y, -z),
        (x, -y, -z),
        (x, y, -z),
        (-x, y, -z),
        (-x, -y, z),
        (x, -y, z),
        (x, y, z),
        (-x, y, z),
    ]
    add(
        m,
        [Vector(p) + (rot @ Vector(a) if rot else Vector(a)) for a in pts],
        [
            (3, 2, 1, 0),
            (4, 5, 6, 7),
            (0, 1, 5, 4),
            (1, 2, 6, 5),
            (2, 3, 7, 6),
            (3, 0, 4, 7),
        ],
    )


def rod(m, a, b, r, n=8, r2=None):
    a, b = Vector(a), Vector(b)
    rot = (b - a).to_track_quat("Z", "Y")
    q = [rot @ Vector((cos(t * tau / n), sin(t * tau / n), 0)) for t in range(n)]
    add(
        m,
        [a + u * r for u in q] + [b + u * (r if r2 == None else r2) for u in q],
        [(i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n)],
        True,
    )
    add(
        m,
        [a + u * r for u in q] + [b + u * (r if r2 == None else r2) for u in q],
        [tuple(reversed(range(n))), tuple(range(n, 2 * n))],
    )


def beam(m, a, b, w, d=None):
    u = Vector(b) - Vector(a)
    box(m, Vector(a) + u * 0.5, (w, d or w, u.length), u.to_track_quat("Z", "Y"))


def light(p, c, power, size, aim=None, par=None):
    data = b.data.lights.new("Practical", "AREA" if aim else "POINT")
    data.color = c
    data.energy = power
    o = obj("Practical", data, par)
    o.location = p
    if aim:
        data.shape = "DISK"
        data.size = size
        o.rotation_euler = (Vector(aim) - Vector(p)).to_track_quat("-Z", "Y").to_euler()
    else:
        data.shadow_soft_size = size
    return o


def text(txt, p, size, m, axes=((-0.0, -1.0, 0.0), (0, 0, 1), (-1, 0, 0)), slant=0.0):
    d = b.data.curves.new(txt, "FONT")
    d.body = txt
    d.align_x = "CENTER"
    d.align_y = "CENTER"
    d.size = size
    d.shear = slant
    d.materials.append(m)
    o = obj(txt, d, parent)
    o.location = p
    o.rotation_euler = Matrix(axes).transposed().to_euler()
    return o


# Lofted hull stations: axial distance, half beam, keel and crown.
parent = plane
stations = [
    (0, 0.025, 5.84, 5.91),
    (0.18, 0.85, 5.13, 6.54),
    (0.65, 1.54, 4.56, 7.05),
    (1.45, 2.18, 3.99, 7.48),
    (2.6, 2.68, 3.46, 7.92),
    (3.5, 2.95, 3.14, 8.65),
    (4.7, 3.14, 2.9, 9.65),
    (6, 3.23, 2.77, 10.13),
    (7.6, 3.25, 2.75, 10.34),
    (11, 3.25, 2.75, 10.32),
    (13, 3.25, 2.75, 10.17),
    (16, 3.25, 2.75, 9.56),
    (18, 3.25, 2.75, 9.29),
    (21, 3.25, 2.75, 9.25),
    (40, 3.25, 2.75, 9.25),
    (44, 3.18, 2.98, 9.24),
    (48, 2.9, 3.57, 9.19),
    (52, 2.39, 4.72, 9.08),
    (56, 1.58, 5.91, 8.85),
    (59, 0.78, 6.83, 8.44),
    (60, 0.28, 7.4, 7.98),
]


def hull(s, t):
    y, w, z, h = s[:4]
    center=s[4] if len(s)==5 else (6. if y>2 else .5*(h+z))
    return (
        w * sin(t),
        -y,
        center+(h-center if cos(t)>0 else center-z)*cos(t),
    )


# Height-referenced underside paint: keeping a constant angular sector created
# a sharp, dark triangle on the radome. This material is only for the loft.
shellcoat=mat('Weathered freight enamel',(.50,.521,.498),.27,.268)
def enamel(m):
    nt=m.node_tree;new=nt.nodes.new;link=nt.links.new
    shader=nt.nodes.get('Principled BSDF')
    loc=new('ShaderNodeTexCoord').outputs['Object']
    xyz=new('ShaderNodeSeparateXYZ');link(loc,xyz.inputs[0])
    def remap(val,source,dest):
        ramp=new('ShaderNodeMapRange');link(val,ramp.inputs[0])
        for i,k in enumerate([*source,*dest]):ramp.inputs[i+1].default_value=k
        return ramp.outputs[0]
    def noise(scale,detail,stretch):
        src=new('ShaderNodeVectorMath');src.operation='MULTIPLY'
        link(loc,src.inputs[0]);src.inputs[1].default_value=stretch
        n=new('ShaderNodeTexNoise');n.inputs['Scale'].default_value=scale;n.inputs['Detail'].default_value=detail;n.inputs['Roughness'].default_value=.56
        link(src.outputs[0],n.inputs[0])
        return n.outputs[0]
    dust=noise(.28,6,(21,13,.83))
    base=noise(.68,4,(1.,1.,1.))
    paintmask=remap(xyz.outputs['Z'],(4.115,4.168),(0.,1.))
    c=new('ShaderNodeMixRGB')
    link(paintmask,c.inputs[0]);c.inputs[1].default_value=(.196,.241,.256,1.);c.inputs[2].default_value=(.481,.506,.483,1.)
    patina=new('ShaderNodeMixRGB');patina.blend_type='MULTIPLY'
    patina.inputs[0].default_value=.52
    link(c.outputs[0],patina.inputs[1]);link(remap(dust,(.26,.68),(.62,1.)),patina.inputs[2])
    color=patina.outputs[0]
    if skin_layer:
        # A continuous witness map in aircraft coordinates. Wear is modulated
        # by measured normal impulse density, not a calibrated energy estimate.
        scuff=new("ShaderNodeAttribute")
        scuff.attribute_name='abrasion'
        rub=new("ShaderNodeMath");rub.operation="MULTIPLY"
        link(scuff.outputs['Fac'],rub.inputs[0])
        link(remap(noise(4.01,5,(.71,1.24,13.)),(.335,.589),(.11,1.)),rub.inputs[1])
        oxide0=new("ShaderNodeMixRGB")
        link(rub.outputs[0],oxide0.inputs[0])
        link(color,oxide0.inputs[1])
        oxide0.inputs[2].default_value=(.086,.096,.092,1.)
        color=oxide0.outputs[0]
    link(color,shader.inputs['Base Color'])
    link(remap(base,(.19,.78),(.225,.384)),shader.inputs['Roughness'])
    link(remap(xyz.outputs['Z'],(4.11,4.18),(.54,.232)),shader.inputs['Metallic'])
    b1=new('ShaderNodeBump');b1.inputs['Distance'].default_value=.0024;b1.inputs['Strength'].default_value=.23
    link(noise(.4,4,(2.,5.,4.)),b1.inputs['Height']);link(b1.outputs[0],shader.inputs['Normal'])
    shader.inputs['Coat Weight'].default_value=.13;shader.inputs['Coat Roughness'].default_value=.195
enamel(shellcoat)
# Extra stations sampled from the parabolic nose cap of the contact proxy.
radomes=[(0,.012,5.86,5.89)]
for f0 in [.012,.032,.069,.113,.18,.26,.357,.45,.547]:
    w0=sqrt(4.21*f0-((4.21*.65-1.54**2)/(.65**2))*f0*f0)
    z0=5.875-.07*f0/.65;h0=w0*1.245/1.54
    radomes.append((f0,w0,z0-h0,z0+h0))
paint_stations=radomes+stations[2:]
if skin_layer:
    import skin as plate
    rings=plate.sample_rings()+[st for st in stations if st[0]>=6]
else:
    rings=paint_stations
ntheta=224 if skin_layer else 160
for j in range(ntheta):
    a=tau*j/ntheta;bb=tau*(j+1)/ntheta
    add(shellcoat,[hull(q,t) for q in rings for t in (a,bb)],
        [(k,k+2,k+3,k+1) for k in range(0,2*len(rings)-2,2)],True)
for q in [rings[0],rings[-1]]:
    add(shellcoat,[hull(q,tau*j/ntheta) for j in range(ntheta)],[tuple(range(ntheta)) if q[0]==0 else tuple(reversed(range(ntheta)))])

flush()
# Weld normals across the loft. Don't accidentally weld cabinet and trim edges.
import bmesh

for o in plane.children:
    if o.type == "MESH":
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.0001)
        bm.normal_update()
        bm.to_mesh(o.data)
        bm.free()

# Coatings and surface finishes. All detail is procedural; no third-party assets.
navy = mat("Arctic blue / freight", (0.008, 0.045, 0.089), 0.32, 0.229)
deckglass = mat("Flight deck tint", (0.004, 0.012, 0.02), 0.58, 0.116)
jointline = mat("Rivet seams", (0.119, 0.151, 0.159), 0.42, 0.38)
whitepaint = mat("Registration", (0.711, 0.736, 0.703), 0.16, 0.33)
rubber = mat("Sidewall", (0.017, 0.018, 0.022), 0.06, 0.49)
oxide = mat("Shop primer", (0.28, 0.071, 0.024), 0.3, 0.51)
cutmetal = mat("Fracture surface", (0.63, 0.525, 0.381), 0.8, 0.29)
flange=mat("Blue-grey steel",(.097,.154,.174),.58,.358)
web=mat("Web / millscale",(.208,.243,.238),.49,.387)
clipsteel = mat("Brushed plate", (0.095, 0.12, 0.128), 0.63, 0.32)
brass = mat("Cadmium bolts", (0.43, 0.285, 0.119), 0.64, 0.225)
dull = mat("Roof insulation", (0.277, 0.257, 0.206), 0.1, 0.55)
rivet = mat("Countersunk rivets", (0.21, 0.242, 0.245), 0.6, 0.24)
amber = mat("Safety stripe", (0.82, 0.33, 0.028), 0.18, 0.37)
outline = mat("Seal", (0.025, 0.035, 0.041), 0.13, 0.45)
tint = mat("Clerestory inset", (0.011, 0.033, 0.059), 0.21, 0.17)
wet = mat("Interior / epoxy", (0.046, 0.060, 0.064), 0.17, 0.268)
silk = mat("Propeller ice", (0.58, 0.623, 0.626), 0.42, 0.34)
panel = mat("Formwork", (0.171, 0.211, 0.216), 0.32, 0.485)
apron = mat("Concrete", (0.156, 0.163, 0.161), 0.06, 0.636)
pearl = mat("Deck window edging", (0.68, 0.697, 0.65), 0.37, 0.22)
for kind, scale, dist, strength in [
    (skin, 4, 0.0016, 0.17),
    (roof, 12, 0.006, 0.37),
    (paint, 7, 0.003, 0.2),
    (web, 31, 0.002, 0.22),
    (flange, 16, 0.003, 0.22),
    (clipsteel, 15, 0.002, 0.19),
    (apron, 3, 0.034, 0.51),
    (panel, 4, 0.009, 0.5),
    (cutmetal, 68, 0.004, 0.8),
    (amber, 25, 0.0018, 0.44),
    (wet, 0.82, 0.007, 0.21),
]:
    bump(kind, scale, dist, strength)


def wear(surface, scale, dims, range_roughness, dark, detail=5):
    """Local-object variation. Avoid high-frequency world-space grain on moving rods."""
    nt=surface.node_tree
    shader=nt.nodes.get("Principled BSDF")
    addnode=nt.nodes.new
    link=nt.links.new
    coord=addnode("ShaderNodeTexCoord")
    stretch=addnode("ShaderNodeVectorMath")
    stretch.operation='MULTIPLY'
    link(coord.outputs["Object"],stretch.inputs[0])
    stretch.inputs[1].default_value=dims
    noise=addnode("ShaderNodeTexNoise")
    noise.inputs['Scale'].default_value=scale
    noise.inputs['Detail'].default_value=detail
    noise.inputs['Roughness'].default_value=.666
    link(stretch.outputs[0],noise.inputs[0])
    rough=addnode("ShaderNodeMapRange")
    for j,value in enumerate((.27,.693,*range_roughness)):
        rough.inputs[j+1].default_value=value
    link(noise.outputs[0],rough.inputs[0])
    link(rough.outputs[0],shader.inputs["Roughness"])
    layers=addnode("ShaderNodeMixRGB")
    base=tuple(shader.inputs["Base Color"].default_value)
    layers.inputs[1].default_value=tuple(x*dark for x in base[:3])+(1.,)
    layers.inputs[2].default_value=base
    link(noise.outputs[0],layers.inputs[0])
    link(layers.outputs[0],shader.inputs["Base Color"])


wear(wet,.59,(1.8,.93,.6),(.181,.537),.45)
wear(apron,3.8,(1.,1.,1.),(.43,.75),.36)
wear(silk,.98,(1.1,4.9,1.),(.245,.43),.48)
wear(steel,2.1,(1.,1.,1.),(.207,.396),.82)
wear(skin,.43,(4.,7.,1.),(.238,.412),.64)
wear(roof,.86,(5.,1.,.28),(.36,.535),.66)
wear(panel,1.6,(6.,1.,.68),(.295,.577),.58)


def rolled_finish(finish):
    """Rolling streaks reconstructed from rest coordinates, with a thin
    exposed primer at accumulated plastic damage. No swimming world texture."""
    nt=finish.node_tree
    new=nt.nodes.new
    link=nt.links.new
    shader=nt.nodes.get('Principled BSDF')
    material=new('ShaderNodeAttribute')
    material.attribute_name='rolling'
    stain=new('ShaderNodeTexNoise')
    stain.inputs['Scale'].default_value=2.3
    stain.inputs['Detail'].default_value=4.75
    link(material.outputs['Vector'],stain.inputs[0])
    base=tuple(shader.inputs['Base Color'].default_value)
    colors=new('ShaderNodeValToRGB')
    for stop,u,tint in zip(colors.color_ramp.elements,(.252,.722),(.66,1.17)):
        stop.position=u
        stop.color=tuple(v*tint for v in base[:3])+(1.,)
    link(stain.outputs[0],colors.inputs[0])
    factor=new("ShaderNodeAttribute")
    factor.attribute_name='cohesion_loss'
    scale=new("ShaderNodeMath");scale.operation='MULTIPLY'
    link(factor.outputs['Fac'],scale.inputs[0])
    link(stain.outputs[0],scale.inputs[1])
    plate=new('ShaderNodeMixRGB')
    plate.inputs[2].default_value=(.24,.104,.049,1.)
    link(scale.outputs[0],plate.inputs[0])
    link(colors.outputs[0],plate.inputs[1])
    link(plate.outputs[0],shader.inputs['Base Color'])
    rg=new("ShaderNodeMapRange")
    for j,value in enumerate((.26,.72,.26,.49)):rg.inputs[j+1].default_value=value
    link(stain.outputs[0],rg.inputs[0]); link(rg.outputs[0],shader.inputs['Roughness'])
    return finish


rolled_flange=rolled_finish(flange.copy())
rolled_web=rolled_finish(web.copy())


# Connect sampled round frames to form tires, spinner hubs and hollow nacelles.
def lathe(m, c, profile, axis=1, steps=48):
    c = Vector(c)

    def pt(x, r, a):
        t = tau * a / steps
        radial = (r * cos(t), r * sin(t))
        return c + Vector(
            (radial[0], x, radial[1]) if axis == 1 else (x, radial[0], radial[1])
        )

    vs = [pt(x, r, i) for x, r in profile for i in range(steps)]
    fs = []
    for j in range(len(profile) - 1):
        for i in range(steps):
            k = j * steps + i
            l = j * steps + (i + 1) % steps
            fs.append(
                (k, l, l + steps, k + steps)
                if axis == 1
                else (k, k + steps, l + steps, l)
            )
    add(m, vs, fs, True)


def ring(m, q, d, r, width, steps=24):
    pts = [
        Vector(q) + Vector((cos(t * tau / steps) * r, sin(t * tau / steps) * r, 0))
        for t in range(steps)
    ]
    for i in range(steps):
        rod(m, pts[i - 1], pts[i], width, 6)


def line(m, points, r=0.012, N=7):
    for a, c in zip(points, points[1:]):
        rod(m, a, c, r, N)


def rect(u, v, w, h, r=0.04, n=4):
    return [
        (
            u + s * (w / 2 - r) + r * cos((i + j / n) * pi / 2),
            v + t * (h / 2 - r) + r * sin((i + j / n) * pi / 2),
        )
        for i, (s, t) in enumerate([(1, 1), (-1, 1), (-1, -1), (1, -1)])
        for j in range(n + 1)
    ]


u = np.asarray(stations)


def point(side, a, z, depth=0.009):
    w, bot, top = [np.interp(a, u[:, 0], v) for v in u.T[1:]]
    center = np.interp(a, u[:, 0], np.where(u[:, 0] < 2, u[:, 2:4].mean(1), 6.0))
    h = top - center if z > center else center - bot
    return (side * (w * sqrt(max(0.0, 1 - ((z - center) / h) ** 2)) + depth), -a, z)


def strip(side, material, A, B, lower, upper, depth=0.009):
    pts = []
    us = np.unique(
        np.r_[
            np.linspace(A, B, max(3, int((B - A) * 4) + 1)),
            [s[0] for s in stations if A < s[0] < B],
        ]
    )
    for q in us:
        pts.extend([point(side, q, k(q), depth) for k in (lower, upper)])
    add(
        material,
        pts,
        [(k, k + 1, k + 3, k + 2) for k in range(0, len(pts) - 2, 2)],
        True,
    )


# Radome break, circumferential assembly seams.
for a0 in [1.46, 4.7, 7.6, 13, 16, 21, 28, 40, 44]:
    rad, bt, top = [np.interp(a0, u[:, 0], v) for v in u.T[1:]]
    ct = 6 if a0 > 2 else 0.5 * (bt + top)
    pts = [
        (
            (rad + 0.005) * sin(q),
            -a0,
            ct + ((top - ct if cos(q) > 0 else ct - bt) + 0.005) * cos(q),
        )
        for q in np.linspace(0, tau, 97)
    ]
    line(jointline, pts, 0.012 if a0 == 1.46 else 0.004, 5)

for side in [-1, 1]:

    def P(x, y, z):
        return (side * x, -y, z)

    axes = ((0, side, 0), (0, 0, 1), (side, 0, 0))

    def wind(q, t):
        z = 7.999 + 0.72 * t - 0.168 * q
        y0 = np.interp(7.999 + 0.72 * t, u[:7, -1], u[:7, 0])
        a = y0 + q**1.83 * (6.09 - y0) + 0.0002
        x1,y1,z1=point(side,a,z,.013)
        return x1,y1+.049,z1+.045

    for l, r in [(0, 0.405), (0.405, 0.711), (0.711, 1)]:
        qs = np.linspace(l, r, 11)
        ts = np.linspace(0, 1, 6)
        for a, c in zip(qs, qs[1:]):
            for e, g in zip(ts, ts[1:]):
                add(
                    deckglass,
                    [wind(a, e), wind(a, g), wind(c, g), wind(c, e)],
                    [(0, 1, 2, 3)],
                )
            for t in (0, 1):
                rod(outline, wind(a, t), wind(c, t), 0.026, 7)
        for t, k in zip(ts, ts[1:]):
            rod(pearl, wind(l, t), wind(l, k), 0.054, 10)
            if r == 1:
                rod(pearl, wind(r, t), wind(r, k), 0.038, 10)
    # Wipers across windscreen and pitot heads on the radome.
    line(
        outline, [wind(q, 0.13 + 0.61 * q) for q in np.linspace(0.09, 0.375, 7)], 0.017
    )
    for z in [6.24, 6.48]:
        p1 = Vector(point(side, 2.7, z))
        p2 = Vector(point(side, 2.59, z, 0.165))
        rod(steel, p1, p2, 0.031, 7)
        rod(steel, p2, p2 + Vector((0, 0.24, 0.017)), 0.025, 7, 0.012)
    for j in range(12):
        y = 6.9 + 0.548 * j
        for m, w, h, d in [
            (steel, 0.307, 0.426, 0.013),
            (deckglass, 0.257, 0.367, 0.026),
        ]:
            v = [point(side, a, z, d) for a, z in rect(y, 8.11, w, h, 0.106)]
            add(m, v, [tuple(range(len(v)))])
    for y in [6.5, 17, 38, 43]:
        v = [point(side, a, z, 0.029) for a, z in rect(y, 6.12, 1.008, 1.67, 0.156)]
        line(jointline, v + [v[0]], 0.016)
        line(
            steel,
            [point(side, y - 0.25, 6.16, 0.047), point(side, y - 0.078, 6.16, 0.047)],
            0.022,
        )
        box(gold, point(side, y - 0.238, 6.31, 0.026), (0.024, 0.23, 0.038))
    if side < 0:
        v = [point(side, a, z, 0.036) for a, z in rect(35.4, 6.09, 3.98, 2.88, 0.27, 9)]
        line(jointline, v + [v[0]], 0.016)
        for y in np.linspace(33.9, 36.9, 8):
            box(steel, point(side, y, 7.51, 0.026), (0.037, 0.193, 0.055))
    stripe = lambda d: 5.48 + 0.38 * ((d - 12) / 32) ** 2 - 0.48 * exp(-0.38 * (d - 3))
    strip(side, navy, 3.1, 47, lambda d: stripe(d) - 0.198, stripe, 0.016)
    strip(
        side,
        gold,
        3.1,
        47,
        lambda d: stripe(d) - 0.287,
        lambda d: stripe(d) - 0.218,
        0.018,
    )
    strip(side, jointline, 5.1, 42, lambda d: 4.47, lambda d: 4.48, 0.01)
    for j in range(135):
        y = 6 + 0.259 * j
        rod(rivet, point(side, y, 5.74), point(side, y, 5.74, 0.026), 0.008, 5)
    text("N O R T H S T A R", P(3.287, 23.24, 6.525), 1.325, navy, axes, 0.175)
    text(
        "F   R   E   I   G   H   T",
        P(3.275, 23.20, 5.902),
        0.335,
        jointline,
        axes,
        0.175,
    )
    text("N  7  1  4  N  S", P(3.269, 39.82, 6.42), 0.315, navy, axes)
    text("74F", P(3.265, 8.15, 6.05), 0.289, navy, axes)
    # Curved, tessellated chevrons. A flat quad through the curved hull
    # disappears in its centre; sample both the width and the vertical arc.
    for j in range(3):
        q0=11.11+.835*j;dye=(gold,navy,navy)[j]
        for offset in range(7):
            a=offset/7;b0=(offset+1)/7
            add(dye,[point(side,q0+k+.842*t,6.03+t*1.21,.025)
                  for k,t in [(0,a),(.707,a),(.707,b0),(0,b0)]],[(0,1,2,3)],True)
    # Door lock plates, access panels, registration marks and air data ports.
    for a,z,w,h in [(4.61,6.37,.327,.258),(9.52,4.86,.521,.336),(14.6,4.78,.915,.343),
                    (15.84,4.78,.915,.343),(28.6,6.265,.61,.41),(32.36,5.86,1.11,.368)]:
        v=[point(side,y,z0,.012) for y,z0 in rect(a,z,w,h,min(.054,h/4))]
        line(steel,v+[v[0]],.0068,6)
        for x0 in [-1,1]:
            rod(steel,point(side,a+x0*w*.32,z+.02,.014),point(side,a+x0*w*.32,z+.02,.03),.013,7)
    for a in [4.1,4.35,4.59]:
        v=point(side,a,5.83,.012)
        rod(clipsteel,v,point(side,a,5.83,.032),.025,10)
    for a in [6.5,17,38,43]:
        for z in [5.52,6.77]:
            line(brass,[point(side,a-.455,z,.04),point(side,a-.55,z,.04)],.017)
        for j in range(3):
            y0=a+.32
            line(jointline,[point(side,y0,5.86+.038*j,.023),point(side,y0-.22,5.86+.038*j,.021)],.012)
        line(oxide,[point(side,a+.056,6.21,.046),point(side,a+.212,6.21,.046)],.014)
    for a in [8,12,16,19,22,25,28,31,34,37,40]:
        v=[point(side,a,z,.005) for z in np.linspace(4.223,5.12,12)]
        line(steel,v,.0045,5)
    # Fastener rows around the radome, and a subtler shadow seam.
    for q in np.linspace(.15,3.0,34):
        rad=2.192
        mid=5.735
        p=Vector((side*rad*sin(q),-1.466,mid+1.754*cos(q)))
        d=Vector((side*sin(q),.42,cos(q)))
        rod(jointline,p,p+d*.012,.0095,5)
    # Low-profile lightning diverters conform to this side of the cap and
    # stop just before the radome break. Not raised wires crossing the tip.
    for q in [.878,1.608,2.21,2.7]:
        rads=paint_stations[4:12]
        pts=[]
        for st in rads:
            for da in (-.009,.009):
                aa=q+da/st[1]
                p0=Vector(hull(st,side*aa))
                pts.append(p0+Vector((side*sin(aa),.71,cos(aa))).normalized()*.0041)
        add(pearl,pts,[(k,k+2,k+3,k+1) for k in range(0,len(pts)-2,2)],True)
    # Removable upper service panels, static pressure sensing and intake vents.
    for z in [4.67,7.36]:
        coords=[point(side,a,z,.005) for a in np.linspace(3.28,7.1,42)]
        line(jointline,coords,.004,5)
        for a in np.arange(3.31,7.12,.148):
            rod(rivet,point(side,a,z+.024,.004),point(side,a,z+.024,.01),.0064,5)
    for j in range(9):
        y=5.17+j*.04
        line(jointline,[point(side,y,5.13,.006),point(side,y-.028,5.26,.006)],.0085,5)
    # Stencil and closing lever. Small enough to function as scale cues, not titles.
    for y in [6.5,17,38,43]:
        text("LIFT",point(side,y-.18,6.253,.045),.068,oxide,axes)
        for i in range(4):
            s0=y+.06*i-.105
            rod(rivet,point(side,s0,6.881,.03),point(side,s0,6.881,.045),.009,6)
    for y in (3.77,4.35):
        for z in (5.55,5.71):
            rod(jointline,point(side,y,z,.003),point(side,y,z,.019),.022,10)
    for j in range(6):
        for g in [6.51,7.034]:
            a0=2.221+.067*j
            rod(jointline,point(side,a0,g,.005),point(side,a0,g,.012),.008,5)

    # Swept leading-edge, flaps, slat actuators and fairings.
    def wing(x, t, dz=0):
        return P(x, 18.6 + x * 0.59 + t * (11.9 - 0.292 * x), 4.34 + 0.057 * x + dz)

    for i, k in [
        (2, 6.8),
        (6.8, 10.5),
        (10.5, 14.4),
        (14.4, 19),
        (19, 23.5),
        (23.5, 27),
        (27, 30.5),
        (30.5, 33),
    ]:
        # Round slat nose, tapered trailing surfaces, and separate inspection
        # panels. All points stay within the solver's swept wing envelope.
        top_profile=[(0,.067),(.002,.242),(.006,.419),(.014,.617),(.028,.784),
                     (.048,.874),(.092,.942),(.151,.995),(.216,1.),(.52,.971),
                     (.69,.827),(.838,.537),(.981,.107)]
        def surface(x,q,d=1,raise_by=0.):
            a0,b0=zip(*top_profile)
            return wing(x,q,d*((.59-.015*x)*np.interp(q,a0,b0)+raise_by))
        for lo,hi,m in [(0,5,chrome),(5,7,steel),(7,10,silk),(10,11,belly),(11,12,steel)]:
            for sign in (-1,1):
                pts=[surface(x,q,sign) for q,h in top_profile[lo:hi+1] for x in (i,k)]
                cc=[(j,j+1,j+3,j+2) for j in range(0,len(pts)-2,2)]
                if sign==side:
                    cc=[a[::-1] for a in cc]
                add(m,pts,cc,True)
        for q in [0,.981]:
            add(steel,[surface(x,q,d) for x,d in [(i,-1),(i,1),(k,1),(k,-1)]],[(0,1,2,3)])
        if k==33:
            pts=[surface(k,q,sign) for q,h in top_profile for sign in (-1,1)]
            add(steel,pts,[(j,j+1,j+3,j+2) for j in range(0,len(pts)-2,2)])
        for sign in (-1,1):
            for q in [.048,.152,.216,.471,.69,.838]:
                line(jointline,[surface(x,q,sign,.004) for x in np.linspace(i,k,5)],.008,6)
            for x in [k,(i+k)*.5]:
                line(jointline,[surface(x,q,sign,.004) for q,h in top_profile],.009,6)
            for x in [i*.73+k*.27,i*.31+k*.69]:
                # Individual spoiler hinges and flush elliptical inspection port.
                a=[surface(x+.142*cos(q),.308+.027*sin(q),sign,.006) for q in np.linspace(0,tau,19)]
                line(steel,a,.009,5)
                for d0 in [-.27,.27]:
                    rod(clipsteel,surface(x+d0,.675,sign,.004),surface(x+d0,.695,sign,.004),.027,7)
            if i>=6.8 and i<19:
                # Paired narrow wing walk boundaries follow the inboard panels.
                for f0 in [.184,.592]:
                    beam(jointline,surface(i,f0,sign,.009),surface(k,f0,sign,.009),.021)
        rod(steel, wing(k, 0.66), wing(k, 1.16, -0.28), 0.18, 12, 0.035)
    add(
        navy,
        [wing(33, 0.0), wing(33, 0.92), P(33.75, 40.5, 8.6), P(33.75, 39.2, 8.6)],
        [(0, 1, 2, 3)],
    )
    box(red if side < 0 else white, wing(33, 0.12), (0.18, 0.26, 0.14))
    for x, y, z in [(10.5, 21, 2.45), (19, 26, 3.18)]:
        beam(belly, P(x, y + 2, z + 0.95), P(x, y + 6, z + 2.32), 0.58, 1.34)
        center = P(x, y, z)
        lathe(
            chrome,
            center,
            [
                (0.02, 1.30),
                (0, 1.347),
                (-0.012, 1.423),
                (-0.062, 1.49),
                (-0.16, 1.539),
                (-0.335, 1.573),
            ],
            steps=80,
        )
        lathe(
            skin,
            center,
            [
                (-0.33, 1.573),
                (-1.1, 1.605),
                (-1.98, 1.576),
                (-2.87, 1.49),
                (-3.23, 1.386),
            ],
            steps=80,
        )
        lathe(
            frame,
            center,
            [(-3.23, 1.387), (-3.421, 1.28), (-3.42, 1.08), (-3.16, 1.02)],
            steps=80,
        )
        lathe(
            outline,
            center,
            [(0.021, 1.304), (-0.19, 1.267), (-0.5, 1.282), (-1.1, 1.335)],
            steps=72,
        )
        lathe(
            belly,
            center,
            [(-3.18, 1.075), (-4.37, 0.89), (-4.66, 0.794), (-4.68, 0.66)],
        )
        lathe(steel, center, [(-4.41, 0.671), (-5.3, 0.34), (-5.38, 0.03)])
        for dy, rad in [(-0.39, 1.578), (-1.41, 1.616), (-2.874, 1.494)]:
            lathe(jointline, center, [(dy, rad), (dy - 0.022, rad)], steps=80)
        # Fan cowl latches, circumferential fastener rows and a pylon fairing.
        for q in np.linspace(0,tau,49)[:-1]:
            normal=Vector((cos(q),0,sin(q)))
            for dy,rad in [(-.351,1.575),(-1.417,1.598),(-2.828,1.5)]:
                p0=Vector(center)+normal*rad+Vector((0,dy,0))
                rod(rivet,p0-normal*.01,p0+normal*.011,.012,6)
        for q in (.48,2.69,4.03,5.44):
            line(jointline,[(center[0]+rad*cos(q),center[1]+dy,center[2]+rad*sin(q))
                            for dy,rad in [(-.34,1.58),(-1.1,1.612),(-1.98,1.581),(-2.87,1.497)]],.008)
        for ev in (.68,1.02,1.88,2.16):
            box(steel,P(x+1.50,y+ev,z-.51),(.104,.154,.059))
        for ev in (1.84,1.91,1.98):
            box(oxide,P(x+1.543,y+ev,z+.353),(.018,.049,.097))
        for j in range(7):
            dy=1.046+.062*j
            box(frame,P(x+1.487,y+dy,z-.61),(.041,.032,.124))
        beam(clipsteel,P(x,y+.67,z+1.46),P(x,y+3.26,z+1.683),.242,.348)
        rod(tire, P(x, y + 1.26, z), P(x, y + 1.36, z), 1.385, 48)
        rotor = obj("Fan", None, plane)
        rotor.location = center
        whirls.append((rotor, 1, 2.6))
        parent = rotor
        for j in range(29):
            a = tau * j / 29
            pts = []
            for rad, t in [(0.21, 0), (0.62, 0.10), (0.97, 0.253), (1.313, 0.49)]:
                for q in [0, 0.205]:
                    pts.append(
                        (
                            cos(a + t + q) * rad,
                            -0.68 - rad * 0.19 + q * 0.695,
                            sin(a + t + q) * rad,
                        )
                    )
            add(
                steel if j % 2 else frame,
                pts,
                [(i, i + 1, i + 3, i + 2) for i in range(0, len(pts) - 2, 2)],
                True,
            )
        lathe(
            clipsteel,
            (0, 0, 0),
            [(-0.21, 0.016), (-0.28, 0.14), (-0.5, 0.257), (-0.87, 0.294)],
        )
        line(
            whitepaint,
            [
                (0.18 * f * cos(f * 6), -0.21 - 0.142 * f, 0.18 * f * sin(f * 6))
                for f in np.linspace(0, 1, 16)
            ],
            0.016,
        )
        parent = plane
        text("N S   /   1 7", P(x + 1.614, y + 1.51, z), 0.354, navy, axes, 0.17)
    # Oleo strut, torque links, brake hubs, drums and paired wheels.
    for x, y, n in [(0.44, 6, 1), (2, 29, 2), (5.3, 26, 2)]:
        rod(chrome, P(x, y, 0.64), P(x, y, 4.16), 0.129, 18)
        rod(belly, P(x, y, 1.72), P(x, y, 4.42), 0.187, 18)
        rod(steel, P(x, y, 1.25), P(x * 0.57, y + 1.95, 3.87), 0.086)
        line(steel, [P(x, y, 2.07), P(x, y + 0.393, 1.42), P(x, y, 1.0)], 0.066)
        for z in [0.92, 1.65, 1.79, 1.98, 2.33, 2.47]:
            rod(steel, P(x, y, z), P(x, y, z + 0.065), 0.22, 15)
        for j in range(n):
            for a in ([0] if n == 1 else [-0.48, 0.48]):
                yy = y + 1.36 * j
                xx = x + a
                wheel = obj("Tyre", None, plane)
                wheel.location = P(xx, yy, 0.66)
                whirls.append((wheel, 0, -1 / 0.66))
                parent = wheel
                origin = (0, 0, 0)
                lathe(
                    tire,
                    origin,
                    [
                        (-0.24, 0.311),
                        (-0.276, 0.472),
                        (-0.244, 0.58),
                        (-0.19, 0.644),
                        (-0.124, 0.663),
                        (0.124, 0.663),
                        (0.19, 0.644),
                        (0.244, 0.58),
                        (0.276, 0.472),
                        (0.24, 0.311),
                    ],
                    0,
                )
                for off in [-0.088, 0, 0.088]:
                    lathe(
                        rubber, origin, [(off - 0.016, 0.665), (off + 0.016, 0.665)], 0
                    )
                for u0 in [-1, 1]:
                    rod(steel, (0.21 * u0, 0, 0), (0.26 * u0, 0, 0), 0.339, 32)
                    rod(clipsteel, (0.263 * u0, 0, 0), (0.283 * u0, 0, 0), 0.252, 32)
                    rod(belly, (0.284 * u0, 0, 0), (0.324 * u0, 0, 0), 0.122, 24)
                    for q in np.linspace(0, tau, 11)[:-1]:
                        v = (0.194 * cos(q), 0.194 * sin(q))
                        rod(chrome, (0.283 * u0, *v), (0.303 * u0, *v), 0.026, 6)
                parent = plane
    add(
        belly,
        [P(1, 49, 7), P(12, 56, 8.4), P(12, 58.2, 8.4), P(1, 57, 7)],
        [(0, 1, 2, 3)],
    )
    add(
        navy,
        [
            P(0.39, 46, 8.6),
            P(0.085, 55.3, 18.9),
            P(0.085, 58.45, 18.9),
            P(0.35, 57.6, 8.12),
        ],
        [(0, 1, 2, 3)],
    )
    add(
        gold,
        [P(0.44, 49, 9), P(0.13, 55.7, 17.3), P(0.13, 57.2, 17.3), P(0.44, 52, 9)],
        [(0, 1, 2, 3)],
    )
    box(white, P(0.68, 6, 2.21), (0.31, 0.18, 0.16))
    light(P(0.68, 5.75, 2.18), ice, 395, 0.48, P(1, 0, 0), plane)
box(red, (0, -20, 9.29), (0.19, 0.24, 0.11))
beacon = light((0, -20, 9.43), (1, 0.042, 0.012), 20, 0.53, par=plane)
flush()
parent = None

# Project the large wordmark onto the barrel so it never casts a floating shadow.
b.context.view_layer.update()
for lettering in list(plane.children):
    if lettering.type != "FONT" or abs(lettering.location.x) > 4:
        continue
    ev = lettering.evaluated_get(b.context.evaluated_depsgraph_get())
    me = b.data.meshes.new_from_object(ev)
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.triangulate(bm, faces=list(bm.faces))
    large = [edge for edge in bm.edges if edge.calc_length() > 0.18]
    if large:
        bmesh.ops.subdivide_edges(bm, edges=large, cuts=3, use_grid_fill=True)
    for vertex in bm.verts:
        pos = lettering.matrix_local @ vertex.co
        vertex.co = point(1 if pos.x > 0 else -1, -pos.y, pos.z, 0.018)
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()
    inked = obj("Stencilled / " + lettering.name, me, plane)
    if not me.materials:
        me.materials.append(lettering.data.materials[0])
    lettering.hide_render = True


if skin_layer:
    ledger_path=next(iter(plan["tracks"]))+".loads"
    plate_hist=plate.tape(ledger_path, high_speed=insert)
    # There is no engine contact in the first 0.93 physical seconds.
    rim_hist=(np.zeros((240,len(plate.PODS),plate.ANGLES,2),dtype='f') if insert
              else plate.rim_trace(ledger_path))
    patches=[]
    # Keep bonded trim on its carrier skin. Vertices are indexed once in the
    # rest pose. Each sampled time is absolute; restart/cuts can jump freely.
    for item in plane.children:
        if item.type!='MESH': continue
        me=item.data
        pos=np.zeros((len(me.vertices),3),dtype='f')
        me.vertices.foreach_get("co",pos.ravel())
        keep=(pos[:,1]>-5.53)&(pos[:,2]>3.31)&(pos[:,2]<7.92)&(abs(pos[:,0])<3.51)
        inlet=plate.rim_basis(pos)
        if not keep.any() and not inlet: continue
        basis=plate.motion_basis(pos[keep].astype(float))
        abrasion=None
        if me.materials[0]==shellcoat:
            abrasion=me.attributes.new("abrasion","FLOAT","POINT")
        patches.append((me,pos,keep,basis,abrasion,inlet))


def seat_skin(idx):
    u,wear_impulse=plate_hist[idx]
    for me,pos,keep,basis,attr,inlet in patches:
        pts=plate.press_rim(pos,inlet,rim_hist[idx])
        pts[keep]-=plate.at(u,basis)[:,None]*basis[2]
        me.vertices.foreach_set('co',pts.ravel())
        if attr is not None:
            mask=np.zeros(len(pos),dtype='f')
            wear=plate.at(wear_impulse,basis)
            mask[keep]=(.64*(1.-np.exp(-wear/11300.))**.84)*np.linalg.norm(basis[2],axis=1)
            attr.data.foreach_set("value",mask)
        me.update()

# R17. Wide-span maintenance bay with a stepped clerestory. All piers and
# scenery are outside the dynamic envelope. No fixed wall through the wing.
front = ((1, 0, 0), (0, 0, 1), (0, -1, 0))
back = ((-1, 0, 0), (0, 0, 1), (0, 1, 0))
floorAxes = ((1, 0, 0), (0, 1, 0), (0, 0, 1))
icewhite = mat("Fluorescent", (0.63, 0.889, 1.0), 0.05, 0.23, 13)
amberlight = mat("Tungsten", (1, 0.51, 0.107), 0.05, 0.23, 9)
aqua = mat("Threshold beacon", (0.034, 0.65, 0.713), 0.16, 0.19, 18)
pavement = mat("Sealant", (0.024, 0.031, 0.034), 0.21, 0.38)
lino = mat("Aged yellow", (0.66, 0.341, 0.036), 0.06, 0.39)
wear(lino,3.0,(1.3,1.,1.),(.28,.65),.23)
box(asphalt, (0, -75, -0.151), (340, 230, 0.30))
box(wet, (0, 28, -0.056), (94, 56, 0.116))
for x in [-23.8, -23.53, 0, 23.53, 23.8]:
    box(lino, (x, -64, 0.002), (0.145, 128, 0.004))
for x in [-29, -22, -12.1, 12.1, 22, 29]:
    box(lino, (x, 26, 0.004), (0.091, 52, 0.003))
for x in [-7, 7]:
    box(paint, (x, 26, 0.004), (0.084, 52, 0.004))
    for j in range(3, 53, 4):
        box(lino, (x, j, 0.005), (0.52, 0.095, 0.003))
for y in [1.46, 21.5, 35.6, 42.4, 49]:
    box(lino, (0, y, 0.0035), (58, 0.109, 0.002))
for y in [4.1, 15.2, 28.2, 41.2]:
    for x in [-18, 18]:
        text("B A Y   /   1 7", (x, y, 0.013), 0.937, lino, floorAxes)
for y in range(-134, 0, 5):
    for side in (-1, 1):
        box(paint, (side * 14, y, 0.002), (0.17, 2, 0.004))
        box(aqua, (side * 41, y, 0.032), (0.114, 0.162, 0.071))
    box(pavement, (0, y, 0.002), (92, 0.017, 0.002))
for y in range(5, 51, 5):
    box(pavement, (0, y, 0.003), (82, 0.016, 0.001))
for x in range(-42, 45, 6):
    box(pavement, (x, 26, 0.003), (0.019, 52, 0.001))
for x in [-11.3, -1.58, 1.58, 11.3]:
    for j in range(20):
        box(
            amber,
            (x, -2.58 + 0.28 * j, 0.006),
            (0.78, 0.112, 0.006),
            Matrix.Rotation(0.69, 3, "Z"),
        )
for x in [-14, 14]:
    box(clipsteel, (x, 13, 0.006), (0.33, 25, 0.016))
    for j in range(169):
        box(frame, (x, 0.63 + j * 0.147, 0.021), (0.32, 0.048, 0.045))
# Wheel rub and ring-down stains. These are dry geometric scuffs in the
# reflective apron, never part of the structural collision model.
rubbermark=mat("Scuffed epoxy",(.033,.041,.045),.065,.421)
wear(rubbermark,2.73,(7.,1.,.34),(.217,.61),.65)
rub=random.Random(479)
for _ in range(63):
    x=rub.choice([-8.12,-6.47,-5.24,-3.22,-.49,.49,3.5,4.98,6.43,8.35])+rub.uniform(-.31,.31)
    y=rub.uniform(.63,31.0)
    L=rub.uniform(.73,5.51)
    w=rub.uniform(.028,.193)
    angle=rub.uniform(-.094,.094)
    for g in range(2):
        x1=x+g*.055
        pts=[]
        for j in range(13):
            c0=x1+angle*j*L/12
            half_mark=w*(.024+abs(sin(pi*j/12)))*.42*rub.uniform(.48,1.)
            pts.extend([(c0+d*half_mark,y+L*j/12,.00252) for d in (-1,1)])
        add(rubbermark,pts,[(k,k+1,k+3,k+2) for k in range(0,24,2)])
for sx in [-1,1]:
    # Recessed strip on each side of the door headers; guide lights on the sill.
    for j in range(8):
        x=sx*(2.25+3*j)
        box(clipsteel,(x,.39,.002),(1.54,.184,.023))
        for a in range(18):
            box(ink,(x-.708+a*.083,.39,.014),(.049,.145,.009))
        box(steel,(x+.898,.39,.005),(.202,.204,.031))
        box(amberlight,(x+.898,.39,.024),(.124,.091,.012))
    for j in range(4):
        xx=sx*(4.5+3*j)
        text(f"B{j+3:02}",(xx,2.22,.011),.402,lino,floorAxes)
        box(lino,(xx,2.55,.006),(.96,.028,.002))
    for x in [9.5,18.3]:
        for y in [6.8,24.1,36.7]:
            box(clipsteel,(sx*x,y,.003),(.468,.444,.015))
            for dx in [-.166,.166]:
                for dy in [-.164,.164]:
                    rod(steel,(sx*x+dx,y+dy,.012),(sx*x+dx,y+dy,.021),.021,6)
            ring(brass,(sx*x,y,.014),0,.085,.011,14)
# Cast shoes; each base plate is part of the column, the foundation remains.
for i in range(-4, 5):
    x = i * 3.0
    box(apron, (x, 0.18, 0.076), (0.66, 0.69, 0.152))
    box(clipsteel, (x, 0.18, 0.159), (0.531, 0.57, 0.028))
    for dx in [-0.189, 0.189]:
        for dy in [-0.212, 0.212]:
            rod(brass, (x + dx, 0.18 + dy, 0.176), (x + dx, 0.18 + dy, 0.215), 0.026, 6)
# Low horizon punctuated with clustered apron lighting and sequenced guide lights.
for j in range(75):
    x = R(-124, 124)
    y = R(-161, -112)
    h = R(2, 7)
    box(ink, (x, y, h / 2), (9, 6, h))
    for q in range(random.randint(1, 6)):
        box(lamp if j % 3 else white, (x - 3 + q, y + 3, h - 0.52), (0.53, 0.12, 0.17))
# A distant service road, low hangars and a few thin obstruction masts.
farrng=random.Random(44)
dimred=mat('Aerial lights',(.84,.032,.011),.01,.26,7.2)
dimlamp=mat('Distant terminal',(.97,.53,.26),.12,.33,4.6)
for j in range(113):
    x=-135.+j*2.35
    y=farrng.uniform(-109,-98)
    hh=farrng.uniform(1.05,2.38)
    box(ink,(x,y,hh*.5),(2.32,1.28,hh))
    for k in range(farrng.randint(1,5)):
        box(dimlamp if k%2 else icewhite,(x-.86+k*.41,y+.669,hh-.43),(.119,.077,.081))
    if j%19==0:
        high=farrng.uniform(14,32)
        rod(ink,(x,y,0),(x,y,high),.19,7,.068)
        for marker in (.52,1.):
            box(dimred,(x,y+.093,high*marker),(.18,.18,.264))
for j in range(8):
    x = -73 + j * 21
    y = -79 - R(0, 20)
    rod(frame, (x, y, 0), (x, y, 18), 0.161, 12, 0.083)
    beam(steel, (x - 1.6, y, 18), (x + 1.6, y, 18), 0.15)
    for k in (-1.1, -0.35, 0.35, 1.1):
        box(icewhite, (x + k, y + 0.14, 17.92), (0.5, 0.4, 0.32))
    light((x, y + 0.4, 17.5), ice, 3650, 2.38, (x, y + 14, 0))
for side in [-1, 1]:
    # The moving door leaves occupy the lower 8.52 m from x=12 to x=30.
    x = side * 21.0
    box(panel, (x, -0.15, 13.4), (18, 0.38, 9.76))
    box(roof, (side * 55, 27.5, 9.0), (50, 55, 18))
    box(panel, (side * 30.12, 27, 9.8), (0.28, 54, 19.6))
    for j in range(72):
        xx = side * (12.08 + j * 0.25)
        box(frame, (xx, -0.372, 13.39), (0.049, 0.119, 9.69))
        box(frame, (xx, 0.107, 13.39), (0.049, 0.119, 9.69))
    for j in range(1, 5):
        xx = side * (23 + j * 12)
        box(ink, (xx, -0.14, 4.59), (10.1, 0.16, 9.18))
        box(frame, (xx, -0.28, 4.53), (9.46, 0.17, 9.06))
        for k in range(22):
            box(roof, (xx, -0.39, 0.396 * k + 0.32), (9.36, 0.04, 0.053))
        for a in [-4.7, 4.7]:
            rod(hazard, (xx + a, -1, 0), (xx + a, -1, 1.46), 0.102)
        box(icewhite, (xx, -0.44, 15.67), (1.4, 0.44, 0.22))
        light((xx, -1.17, 15.48), ice, 1820, 1.7, (xx, -3, 0))
    for xx in [12.26, 16.98, 21.63, 26.28, 29.9]:
        box(flange, (side * xx, -0.11, 13.46), (0.37, 0.84, 9.88))
    for z in [8.64, 13.29, 17.91]:
        box(clipsteel, (x, -0.16, z), (18, 0.94, 0.29))
        box(hazard, (x, 0.334, z), (17.65, 0.048, 0.073))
        box(steel, (x, -0.646, z), (17.68, 0.041, 0.067))
    box(paint, (side * 15.54, -0.58, 13.56), (5.5, 0.18, 4.85))
    text("1 7", (side * 15.54, -0.724, 13.66), 3.49, navy, front)
    text(
        "F R E I G H T   /   A P R O N",
        (side * 15.54, -0.734, 11.95),
        0.292,
        navy,
        front,
    )
    box(ink, (side * 14.77, 0.41, 11.23), (4.34, 0.08, 2.22))
    text("R  /  1 7", (side * 14.77, 0.49, 11.23), 1.32, whitepaint, back)
    for xx in [12.45, 18.42, 25.44, 29.21]:
        box(white, (side * xx, -0.66, 18.11), (0.73, 0.36, 0.158))
        box(amberlight, (side * xx, 0.52, 8.85), (0.53, 0.18, 0.077))
        light((side * xx, -1.12, 18.0), ice, 760, 0.89, (side * xx, -1.0, 3.2))
    # Fire lanes and small service doors on side walls.
    for j in range(9):
        y = 2.5 + j * 6
        xx = side * 29.31
        box(paint, (xx, y, 9.5), (0.48, 0.49, 19))
        box(ink, (xx, y, 1.05), (0.57, 0.61, 2.1))
        box(hazard, (xx, y, 2.24), (0.62, 0.67, 0.23))
        beam(steel, (xx, y, 14.18), (xx - side * 4.3, y, 18.53), 0.319)
        for z in [5, 10, 14]:
            box(frame, (xx, y + 2, z), (0.18, 6, 0.22))
        if j % 2 == 1:
            box(ink, (side * 29.86, y - 2, 1.5), (0.173, 2.31, 3))
            box(steel, (side * 29.74, y - 2, 1.4), (0.106, 2.18, 2.8))
            box(aqua, (side * 29.59, y - 2, 3.1), (0.1, 0.47, 0.19))
            light((side * 28.83, y - 2, 3.6), ice, 163, 0.91)
        # Utility lines and conduit bundles.
        for dz in [10.26, 10.48, 10.69]:
            rod(
                oxide if dz < 10.4 else frame,
                (side * 28.9, y - 2.6, dz),
                (side * 28.9, y + 3.4, dz),
                0.073,
                10,
            )
    # Freight containers and railings clear of the actual impact.
    for j in range(17):
        xx = side * R(23.7, 27.5)
        y = 3.16 * j + 2.7
        h = R(1.7, 2.59)
        box(panel, (xx, y, h * 0.5), (2.3, 2.78, h))
        for z in [0.13, h - 0.14]:
            box(steel, (xx, y, z), (2.43, 2.81, 0.11))
        for q in [-1, 1]:
            box(frame, (xx + q * 1.08, y, h * 0.5), (0.097, 2.89, h))
            box(hazard, (xx + 0.74 * q, y - 1.419, h * 0.49), (0.48, 0.038, 0.29))
        for k in range(6):
            box(
                roof, (xx - 0.9 + 0.36 * k, y - 1.407, h * 0.5), (0.06, 0.029, h * 0.81)
            )
    for j in range(7):
        y = 10.4 + j * 6.0
        for xx in [side * 7.7, side * 17, side * 25.8]:
            rod(ink, (xx, y, 16.57), (xx, y, 19.8), 0.025)
            rod(frame, (xx, y, 16.22), (xx, y, 16.73), 0.52, 18, 0.125)
            rod(lamp, (xx, y, 16.139), (xx, y, 16.228), 0.431, 20)
            light((xx, y, 15.97), warm, 950, 1.32)
# Recess the central roof behind the pivot line. The first 7 m are the
# simulated cassettes, not a moving sheet drawn on top of a permanent ceiling.
for side in [-1, 1]:
    box(roof, (side * 20.25, 3.5, 18.19), (19.49, 7, 0.38))
    box(flange, (side * 20.25, 0.04, 17.91), (19.49, 0.27, 0.39))
    for x in np.arange(10.65, 29.5, 0.625):
        box(frame, (side * x, 3.6, 17.89), (0.113, 7, 0.197))
    for yy in [1.4, 5.6]:
        box(icewhite, (side * 19, yy, 17.57), (7.7, 0.11, 0.08))
        light((side * 18.0, yy, 17.27), warm, 1158, 2.7, (side * 16.0, yy, 8.55))
box(roof, (0, 30.52, 20.06), (60.7, 47, 0.52))
box(belly, (0, 7.17, 19.02), (60.22, 0.31, 2.29))
for x in range(-30, 31, 2):
    box(frame, (x, 7.04, 18.91), (0.134, 0.39, 2.33))
    box(frame, (x, 30.4, 19.74), (0.097, 46.8, 0.162))
for y in np.arange(8.7, 54, 6.0):
    for z in [18.06, 19.62]:
        box(paint, (0, y, z), (60.21, 0.24, 0.247))
    for x in range(-30, 30, 2):
        a, bz = (18.13, 19.53) if x % 4 else (19.53, 18.13)
        beam(paint, (x, y, a), (x + 2, y, bz), 0.136)
        if x % 8 == 0:
            box(clipsteel, (x, y, 18.12), (0.42, 0.29, 0.45))
    for z in [17.6, 17.82]:
        rod(oxide, (-29.3, y + 0.21, z), (29.3, y + 0.21, z), 0.057, 10)
box(roof, (0, 54, 10), (60, 0.48, 20))
for x in range(-27, 28, 6):
    box(paint, (x, 53.42, 10), (0.45, 0.54, 20))
    for z in [7, 11, 15]:
        box(tint, (x + 3, 53.61, z), (5.36, 0.43, 2.8))
        box(icewhite, (x + 3, 53.24, z + 0.4), (2.65, 0.094, 0.069))
    box(amberlight, (x, 53.22, 5), (0.67, 0.28, 0.19))
    light((x, 52.8, 5.0), warm, 500, 0.71)
# Soft cartographic key for a nocturnal exterior, practical pools in the hall.
light((-21, -34, 29), ice, 21500, 19, (0, -30, 5))
light((17, -21, 22), ice, 18600, 14, (0, -23, 6))
light((-19, -2, 14), warm, 5100, 10, (0, -16, 6))
light((-11, 15, 12), warm, 3150, 8, (0, 10, 5))
light((5, 36, 14), warm, 7300, 9, (0, 15, 5))
light((0, -9, 15), ice, 5700, 9, (0, 1, 6))
light((9, 4, 10), ice, 1810, 8, (0, 1, 7))
light((-9, 2, 14), warm, 4300, 7, (0, 2, 6))
light((2, 2, 28), ice, 13200, 12, (0, 2, 13))
light((-3, 10, 12), warm, 2230, 5, (0, 4, 4))
light((22, 8, 7.5), (0.989, 0.42, 0.159), 3450, 6, (5, 2, 6))
light((-21, 8, 8), ice, 2240, 5, (-5, 1, 6))
# Long practical reflections across the curved airframe, motivated by the two
# recessed worklight rows above the first service bay.
for side in [-1,1]:
    for jy in [13.28,19.28]:
        for off in (-.11,.11):
            box(icewhite,(side*6.67,jy+off,17.92),(4.87,.091,.065))
        fill=light((side*6.68,jy,17.76),(.615,.767,.899),825,4.87,(side*4.25,4,6))
        fill.data.shape="RECTANGLE";fill.data.size_y=.46
    for xx in (12.74,16.75):
        rod(clipsteel,(xx*side,.81,12.86),(xx*side,.81,11.09),.043)
        box(amberlight,(xx*side,.86,12.85),(.445,.309,.098))
        light((xx*side,.917,12.62),warm,153,.61,(xx*side,.81,9.49))
flush()

# The structural pass is reconstructed from material directors. Plates on one
# side of a fastener move with the girder; the column cleat stays on its side.
metal = obj("01 / load bearing steel", None)
decor = obj("02 / secondary particles", None)
scrapes = obj("03 / witness marks", None, plane)
bright = mat("Spark core", (1, 0.395, 0.068), 0.18, 0.21, 39.0)
hot = mat("Spark tail", (1, 0.115, 0.014), 0.16, 0.25, 12.0)
blacksteel = mat("Fracture oxide", (0.082, 0.051, 0.035), 0.38, 0.47)


def clear(par):
    for ob in list(par.children):
        old = ob.data
        b.data.objects.remove(ob, do_unlink=True)
        if old is not None and not old.users:
            b.data.meshes.remove(old)


def steelpass(a, joins, n, positions_only=False):
    global parent
    if not positions_only:
        clear(metal)
    parent = metal
    swept = sweep(a, n)
    if insert or fine:
        swept = lips.apply(a, swept)
    verts, faces, caps, material, frames = swept
    if not positions_only:
        mesh = b.data.meshes.new("Continuous rolled sections")
        mesh.from_pydata(verts.tolist(), [], faces.tolist() + caps.tolist())
        for m in (rolled_flange, rolled_web, steel, cutmetal, paint, rolled_web):
            mesh.materials.append(m)
        # Perimeter coordinate, longitudinal rest coordinate and a per-member
        # offset stay fixed to the section as it turns, yields and splits.
        index=np.arange(94*n)
        post=index<54*n
        edge=np.where(post,index%(6*n),index%n)
        label0=np.where(post,index//(6*n),9+(index-54*n)//n)
        longitudinal=(edge[:,None]+np.array([0.,.5,1.]))*np.where(post[:,None],17.8/(6*n),3./n)
        attr=np.empty((94*n,3,20,3),dtype='f')
        # Cyclic coordinates avoid a large jump at the perimeter seam.
        angles=tau*np.arange(20)/20
        attr[:,:,:,0]=np.sin(angles)*.91
        attr[:,:,:,1]=np.cos(angles)*.81+label0[:,None,None]*2.33
        attr[:,:,:,2]=longitudinal[:,:,None]*.61
        mesh.attributes.new('rolling','FLOAT_VECTOR','POINT').data.foreach_set("vector",attr.ravel())
        damage=a[:94*n,9]
        d=np.column_stack([damage,(damage+np.r_[damage[1:],0])*.5,np.r_[damage[1:],0]])
        mesh.attributes.new('cohesion_loss','FLOAT','POINT').data.foreach_set("value",np.repeat(d.astype('f'),20))
        mesh.polygons.foreach_set("material_index", material)
        mesh.update()
        shape = obj("Columns and purlins", mesh, parent)
        velocity(mesh, "I")
    xyz, rs, ss, ts, first, last = frames
    for j in range(9):
        idx = j * 6 * n
        r, w, t = [Vector(q[idx, 0]) for q in (rs, ss, ts)]
        B = Matrix((r, w, t)).transposed()
        pt = Vector(xyz[idx, 0])
        box(flange, pt - t * 0.008, (0.481, 0.52, 0.039), B)
        for h in [-1, 1]:
            box(web, pt + r * h * 0.083 + t * 0.086, (0.024, 0.28, 0.159), B)
        for label in [1, 2, 3, 4, 5]:
            # 5 pickup points but no artificial collars between them.
            i = idx + int(6 * n * label / 5) - 1
            q = Vector(xyz[i, 2])
            r, w, t = [Vector(v[i, 2]) for v in (rs, ss, ts)]
            B = Matrix((r, w, t)).transposed()
            box(clipsteel, q, (0.018, 0.289, 0.293), B)
            for x in [-1, 1]:
                if (x == 1 and j == 8) or (x == -1 and j == 0):
                    continue
                box(steel, q + r * (0.081 * x), (0.146, 0.019, 0.223), B)
                box(clipsteel, q + r * (0.015 * x), (0.018, 0.21, 0.23), B)
                for z in [-0.062, 0.062]:
                    bolt = q + r * (0.121 * x) + t * z
                    rod(brass, bolt - w * 0.047, bolt + w * 0.047, 0.023, 6)
    for k in range(80):
        idx = 54 * n + (k // 2) * n + (n - 1) * (k % 2)
        j = (k % 2) * 2
        sign = 1 if j == 0 else -1
        q = Vector(xyz[idx, j])
        r, w, t = [Vector(v[idx, j]) for v in (rs, ss, ts)]
        B = Matrix((r, w, t)).transposed()
        center = q + t * sign * 0.144
        box(clipsteel, center, (0.165, 0.214, 0.028), B)
        for side in (-1, 1):
            box(
                steel,
                center + t * sign * 0.061 + r * side * 0.021,
                (0.023, 0.156, 0.118),
                B,
            )
            if not joins[k]:
                for z in [-0.049, 0.049]:
                    p = center + t * 0.068 * sign + w * z
                    rod(brass, p - r * 0.044, p + r * 0.044, 0.021, 6)
    nb = 94 * n
    nr = round(n * 6.8 / 3)
    for i in range(7):
        idx = nb + i * nr
        q = Vector(a[idx, :3])
        h = Vector(a[idx + nr - 1, 3:6])
        mid = (q + h) * 0.5
        t = (h - q).normalized()
        r = Vector(a[idx, 6:9]).normalized()
        w = t.cross(r).normalized()
        B = Matrix((r, w, t)).transposed()
        box(roof, mid - w * 0.092, (2.981, 0.152, 6.8), B)
        for x in [-1.449, -0.977, -0.486, 0, 0.486, 0.977, 1.449]:
            box(panel, mid + r * x - w * 0.18, (0.052, 0.042, 6.795), B)
        for x in [-1.442, 1.442]:
            box(flange, mid + r * x, (0.062, 0.159, 6.8), B)
            for step in (1,3,5):
                tag=q+r*x+t*(step*6.8/6)
                box(clipsteel,tag-w*.086,(.094,.193,.181),B)
                rod(brass,tag-w*.191,tag-w*.211,.026,6)
        for x in [-.941,.941]:
            box(web,mid+r*x+w*.049,(.107,.127,6.51),B)
        for j in range(5):
            box(dull, q + t * (0.68 + 1.36 * j) + w * 0.025, (2.898, 0.035, 1.333), B)
        for j in range(7):
            p = q + t * (j * 6.8 / 6)
            box(steel, p + w * 0.073, (2.97, 0.115, 0.081), B)
        for d in [0, 0.947]:
            box(flange, mid + w * d, (0.16, 0.146, 6.8), B)
        for j in range(6):
            a0 = q + t * (j * 6.8 / 6) + w * (0.947 if j % 2 else 0)
            b0 = q + t * ((j + 1) * 6.8 / 6) + w * (0 if j % 2 else 0.947)
            beam(web, a0, b0, 0.109)
            box(steel, a0, (0.217, 0.167, 0.174), B)
            if j % 2:
                for x in [-1.3, 1.3]:
                    beam(flange, a0, a0 + r * x - w * 0.906, 0.057)
        # Double channel, lip, black-yellow markings and a pair of roof bolts.
        box(steel, q, (2.992, 0.414, 0.181), B)
        for sign in (-1, 1):
            box(amber, q - w * 0.052 + t * sign * 0.1, (2.947, 0.114, 0.037), B)
            box(flange, q + w * 0.172 + t * sign * 0.091, (2.988, 0.082, 0.041), B)
            box(clipsteel, h + r * (1.08 * sign), (0.168, 0.349, 0.23), B)
        for cross0 in [.621,1.033]:
            box(clipsteel,q+t*cross0-w*.17,(2.86,.047,.061),B)
        for k in range(9):
            pt = q + r * (k * 0.33 - 1.32)
            rod(brass, pt - t * 0.112, pt - t * 0.085, 0.027, 6)
    for idx in range(len(a) - 24, len(a)):
        q = Vector(a[idx, :3])
        h = Vector(a[idx, 3:6])
        mid = (q + h) * 0.5
        t = (h - q).normalized()
        r = Vector(a[idx, 6:9]).normalized()
        w = t.cross(r).normalized()
        B = Matrix((r, w, t)).transposed()
        box(panel, mid, (1.491, 0.073, 8.398), B)
        for x in (-0.708, -0.471, -0.237, 0, 0.237, 0.471, 0.708):
            box(frame, mid + r * x - w * 0.048, (0.052, 0.068, 8.38), B)
            box(panel, mid + r * x + w * 0.05, (0.052, 0.047, 8.38), B)
        for x in (-1, 1):
            box(amber, q + t * 0.331 + w * x * 0.079, (1.466, 0.033, 0.194), B)
            box(ink, q + t * 0.105 + w * x * 0.06, (1.486, 0.041, 0.19), B)
        for j in range(1, 5):
            box(steel, q + t * 1.68 * j, (1.471, 0.131, 0.044), B)
        box(clipsteel, h, (1.48, 0.25, 0.19), B)
        for sign in (-1,1):
            box(flange,mid+r*(.723*sign),( .04,.191,8.38),B)
            for j in [1.01,4.85,7.44]:
                base=q+r*(.69*sign)+t*j
                box(steel,base,(.114,.226,.173),B)
                rod(clipsteel,base-w*.119,base+w*.119,.03,6)
            if idx%3==0:
                # Two-sided service strip and hazard label on the nearest leaves.
                base=q+t*1.78+w*.098*sign
                box(ink,base,(.493,.03,.277),B)
                box(amber,base+w*.018*sign,(.454,.013,.224),B)
                for j in [-1,0,1]:
                    box(ink,base+t*.044*j+w*.03*sign,(.286+.055*j,.009,.017),B)
                a0=q+t*1.09+w*.096*sign+r*.522
                box(clipsteel,a0,(.119,.046,.37),B)
                box(steel,a0+w*.065*sign,(.051,.045,.268),B)
                for k in [-1,1]:
                    box(steel,a0+w*.04*sign+t*.135*k,(.051,.092,.047),B)
    if positions_only:
        result = {
            key: np.asarray([tuple(v) for v in group[0]], dtype=np.float64)
            for key, group in batches.items()
        }
        result["I"] = verts
        batches.clear()
        parent = None
        return result
    flush()
    parent = None


from witness import witness, debris, arc, scoring, spall

secondary = {}
cloud = None
dust_cache = {}
scuff_cache = {}
scuff_strength = plan.get('abrasion',0.)
if scuff_strength:
    # Very small iron flecks, with hotter tips and darker trailing edges.
    cold0=mat("Grit / dull red",(1.,.049,.005),.06,.31,5.51*scuff_strength)
    warm0=mat("Grit / cooling",(1.,.176,.015),.08,.22,31.*scuff_strength)
    tip0=mat("Grit / initial",(1.,.471,.116),.12,.25,92.*scuff_strength)



def dust_shape():
    """A sparse, single-scattering volume generated only where the frame sheds grit."""
    layer=b.data.materials.new("04 / disturbed dust")
    layer.use_nodes=True
    nt=layer.node_tree
    nt.nodes.clear()
    shader=nt.nodes.new("ShaderNodeVolumePrincipled")
    shader.inputs['Color'].default_value=(.47,.412,.362,1.)
    shader.inputs['Anisotropy'].default_value=.18
    shader.inputs['Density Attribute'].default_value='density'
    # Fine, non-repeating modulation breaks up spherical outlines without
    # asking Cycles to integrate tiny voxels everywhere in the hangar.
    ntnew=nt.nodes.new
    detail=ntnew("ShaderNodeTexNoise")
    detail.inputs["Scale"].default_value=2.27
    detail.inputs["Detail"].default_value=3.0
    detail.inputs["Roughness"].default_value=.612
    nt.links.new(ntnew("ShaderNodeTexCoord").outputs['Object'],detail.inputs[0])
    strength=ntnew("ShaderNodeMapRange")
    for j,value in enumerate((.27,.64,.055*plan['dust'],1.32*plan['dust'])):
        strength.inputs[1+j].default_value=value
    nt.links.new(detail.outputs[0],strength.inputs[0])
    nt.links.new(strength.outputs[0],shader.inputs["Density"])
    nt.links.new(shader.outputs[0],nt.nodes.new('ShaderNodeOutputMaterial').inputs["Volume"])
    geo=b.data.node_groups.new('Silt advection','GeometryNodeTree')
    for in_out in ['INPUT','OUTPUT']:
        geo.interface.new_socket(name="Particles", in_out=in_out, socket_type='NodeSocketGeometry')
    link=geo.links.new
    new=geo.nodes.new
    inp=new('NodeGroupInput')
    rad=new('GeometryNodeInputNamedAttribute')
    rad.data_type='FLOAT'
    rad.inputs["Name"].default_value="puff"
    pts=new('GeometryNodeMeshToPoints')
    link(inp.outputs[0],pts.inputs['Mesh'])
    link(rad.outputs['Attribute'],pts.inputs['Radius'])
    volume=new('GeometryNodePointsToVolume')
    volume.inputs['Resolution Mode'].default_value='Size'
    volume.inputs['Voxel Size'].default_value=plan.get('voxel',.098)
    volume.inputs['Density'].default_value=1.
    link(pts.outputs['Points'],volume.inputs['Points'])
    link(new("GeometryNodeInputRadius").outputs[0],volume.inputs["Radius"])
    assign=new('GeometryNodeSetMaterial')
    assign.inputs["Material"].default_value=layer
    link(volume.outputs[0],assign.inputs[0])
    link(assign.outputs[0],new('NodeGroupOutput').inputs[0])
    o=obj("Dislodged dust", b.data.meshes.new("Dust seeds"))
    o.data.materials.append(layer)
    o.modifiers.new("Sparse dust", "NODES").node_group=geo
    return o


def airborne(track,raw,rows,n,index,offset):
    from motes import puffs
    global cloud
    if cloud is None:
        cloud=dust_shape()
    if track not in dust_cache:
        baseline=puffs(raw,rows,n,offset)
        if scuff_strength:
            from brush import grit
            mote,metrics=grit(track+'.glass',bool(plan.get('glass_style',{}).get('deposit')))
            print("GRIT",track,metrics,flush=True)
            baseline=[(np.concatenate((p,g[:,:3])),np.r_[r,g[:,3]]) for (p,r),g in zip(baseline,mote)]
        dust_cache[track]=baseline
    xyz,r=dust_cache[track][index-90]
    keep=r>.052
    cloud.hide_render=not np.any(keep)
    if cloud.hide_render:
        return
    mesh=cloud.data
    mesh.clear_geometry()
    mesh.vertices.add(int(keep.sum()))
    mesh.vertices.foreach_set('co',np.ascontiguousarray(xyz[keep],dtype=np.float32).reshape(-1))
    radius=mesh.attributes.get("puff") or mesh.attributes.new('puff','FLOAT','POINT')
    radius.data.foreach_set('value',np.ascontiguousarray(r[keep],dtype=np.float32))
    mesh.update()


def traces(track, raw, rows, n, index, offset):
    global parent
    clear(decor)
    clear(scrapes)
    if track not in secondary:
        parts=debris(raw, rows, n, 300 if insert else 75)
        if skin_layer:
            parts+=spall(raw,track+'.loads',offset,8 if insert else 32)
            grooves=scoring(track+'.loads',8 if insert else 32)
        else:
            grooves=witness(raw,n,offset)
        secondary[track]=grooves,parts
    marks, chips = secondary[track]
    parent = decor
    if scuff_strength:
        if track not in scuff_cache:
            from brush import trace
            lights,metrics=trace(raw,track+'.loads',offset,insert)
            print("FERROUS",track,metrics,flush=True)
            scuff_cache[track]=lights
        for lead,tail,r,t in scuff_cache[track][index-90]:
            a,c=Vector(lead),Vector(tail)
            mid=a.lerp(c,.34)
            rod(tip0 if t<.33 else warm0 if t<.76 else cold0,a,mid,r,5,r*.84)
            rod(warm0 if t<.4 else cold0,mid,c,r*.84,4,r*.057)
    for mode, f, p, v, r, spin, kind, lifetime in chips:
        dt = (index - f + 0.38) / (300 if insert else 75)
        if not 0 <= dt <= lifetime:
            continue
        xyz, speed = arc(p, v, dt, r)
        if mode == "ember":
            if sum(k * k for k in speed) < 0.3:
                continue
            u0 = Vector(xyz)
            v0 = Vector(speed) * (0.004 if insert else 0.016)
            size = r * (1.0 - dt / lifetime) ** 0.5
            rod(
                bright if dt < lifetime * 0.49 else hot,
                u0,
                u0 - v0,
                size,
                4,
                size * 0.36,
            )
        else:
            angle = spin * dt if sum(k * k for k in speed) > 0.001 else 0
            A = Matrix.Rotation(angle, 3, "Y") @ Matrix.Rotation(spin, 3, "Z")
            m = [web, amber, clipsteel, paint, rivet, blacksteel, skin, steel, jointline][kind]
            if mode == "bolt":
                d = A @ Vector((1, 0, 0))
                q = Vector(xyz)
                rod(brass, q - d * 0.023, q + d * 0.023, 0.016, 6)
                rod(steel, q + d * 0.018, q + d * 0.039, 0.026, 6)
            elif mode == "grit":
                box(apron, xyz, (r, r * 1.52, r * 0.7), A)
            else:
                box(m, xyz, (r, r * 1.91, r * 0.22), A)
    flush()
    parent = scrapes

    # Stay with the fuselage after the steel has swept by. Only a narrow
    # witness line, no painted-on holes or pre-animated fuselage deformation.
    def scar(a, t, d):
        j = min(len(stations) - 2, int(np.searchsorted(u[:, 0], a)) - 1)
        A = stations[j]
        B = stations[j + 1]
        k = (a - A[0]) / (B[0] - A[0])
        return Vector(hull(A, t)).lerp(Vector(hull(B, t)), float(k)) + Vector(
            (sin(t) * d, 0, cos(t) * d)
        )

    for f, a, h, j in marks:
        if f > index:
            break
        if skin_layer and min(a[0],h[0])<5.52:
            continue
        d = 0.025 + (0.003 if j % 5 == 1 else 0)
        t = 0.0021 + 0.00133 * (j % 4)
        ps = [scar(s[0], s[1] + offset0, d) for s in [a, h] for offset0 in [-t, t]]
        add(jointline if j % 4 else steel, ps, [(0, 1, 3, 2)])
        if skin_layer and j%2==0:
            more = [scar(p[0],p[1]+offset0,d+.0021) for p in (a,h) for offset0 in (-.77*t,-.12*t)]
            add(chrome,more,[(0,1,3,2)])
    flush()
    parent = None


from angles import find_camera


def tremor(raw,rows):
    """A small inertial response in camera space, derived only from impact data."""
    m=np.minimum(1.34,np.sqrt(abs(raw["J"])/6100.))
    for r in rows:
        j=int(r['frame'])-90
        amount={'section':.57,'foot':.28,'rear':.31,'eave':.102}.get(r['kind'],0.)
        m[j]+=amount
    tau0=np.arange(21)
    a=np.exp(-tau0*.22)
    signal=np.column_stack([np.convolve(m,a*np.cos(tau0*1.12))[:len(m)],
                            np.convolve(m,a*np.sin(tau0*1.41+.97))[:len(m)]])
    return np.tanh(signal)*.00136


shifts={}


def cam_pose(code, f, y):
    eye, target, lens = (macro.pose if insert else find_camera)(code, f, y)
    target = Vector(target)
    if plan.get("vibration", False):
        key=next(iter(plan['tracks']))
        if key not in shifts:
            shifts[key]=tremor(tracks[key][0],tracks[key][2])
        axis=target-Vector(eye)
        p=axis.cross(Vector((0,0,1.))).normalized()
        q=p.cross(axis).normalized()
        sx,sy=shifts[key][f-90]
        target+=axis.length*36/lens*(p*sx+q*sy)
    cam.location = eye
    cam.rotation_euler = (target - Vector(eye)).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = lens
    cam.data.sensor_width = 36
    cam.data.dof.use_dof=bool(plan.get("iris"))
    if cam.data.dof.use_dof:
        cam.data.dof.aperture_fstop=plan["iris"]
        cam.data.dof.aperture_blades=8
        # Keep steel foreground in focus rather than the hangar lettering.
        # A falling-facet study focuses on the tracked release, not the
        # foreground post. Older optics keep their exact distance offset.
        shift=.06 if insert or code in ('RA','RB','RCG') else .63
        cam.data.dof.focus_distance=max(3.21,(target-Vector(eye)).length-shift)
    return Vector(eye)


def expose(raw, i, n, joins):
    # A velocity per mesh vertex, in metres per SCREEN second. Rebuild only
    # positions under the *current* face/bolt topology at either neighbour.
    # A cut changes two end rings: choose a one-sided stencil at topology events.
    if fine:
        left,right,span=lips.window(raw["a"][i],i)
        p=steelpass(left, joins, n, True)
        q=steelpass(right, joins, n, True)
        for k in p:
            value=(q[k]-p[k])*(30./span)
            if not np.isfinite(value).all():
                raise ValueError("Nonfinite subframe derivative")
            velocities[k]=value
        return
    delta = max(1, 30 // plan["fps"])
    lo = max(0, i - delta)
    hi = min(len(raw) - 1, i + delta)
    start = raw["a"][i, :, 10]
    if not np.array_equal(start, raw["a"][lo, :, 10]):
        lo = i
    if not np.array_equal(start, raw["a"][hi, :, 10]):
        hi = i
    if lo == hi:
        return
    p = steelpass(raw[lo]["a"], joins, n, True)
    q = steelpass(raw[hi]["a"], joins, n, True)
    for k in p:
        v = (q[k] - p[k]) * (30.0 / (hi - lo))
        if not np.isfinite(v).all():
            raise ValueError("Bad shutter velocity")
        velocities[k] = v


def place(i, raw, offset):
    y = float(raw["y"][i])
    # Keyframes only sample the cached translations. No artist-defined
    # velocities or offsets are fed back to the mechanics.
    if shutter:
        delta = max(1, 30 // plan["fps"])
        for shift in (-1, 1, 0):
            j = min(len(raw) - 1, max(0, i + shift * delta))
            step = float(raw["y"][j])
            if i + shift * delta < 0:
                step = y - (float(raw["y"][1]) - y) * delta
            if i + shift * delta >= len(raw):
                step = y + (y - float(raw["y"][i - 1])) * delta
            plane.location = (offset, step, 0.0)
            plane.keyframe_insert(data_path="location", index=1, frame=10 + shift)
            for rot, axis, k in whirls:
                rot.rotation_euler[axis] = k * step
                rot.keyframe_insert(
                    data_path="rotation_euler", index=axis, frame=10 + shift
                )
        s.frame_set(10)
    else:
        plane.location = (offset, y, 0.0)
        for rot, axis, k in whirls:
            rot.rotation_euler[axis] = k * y


infill=None

def build(track, index):
    global lips,infill
    if track not in tracks:
        raw, meta = read(track)
        if insert:
            if meta.get('chronograph') != {'hz':2400,'first_tick':320,'steps':8,'frames':240}:
                raise ValueError("Unexpected high-speed cadence")
            lips = macro.Lips(raw)
        elif fine:
            lips = macro.Lips(raw,track+'.detail')
        rows = list(csv.DictReader(open(track + ".csv")))
        n = round((meta["segments"] - 24) / (9 * 6 + 40 + 7 * (6.8 / 3)))
        tracks[track] = (raw, meta, rows, n)
    raw, meta, rows, n = tracks[track]
    f = raw[index - 90]
    y = float(f["y"])
    x = plan["tracks"][track]["offset"]
    place(index - 90, raw, x)
    if skin_layer:
        seat_skin(index-90)
    if shutter:
        expose(raw, index - 90, n, f["joins"])
    beacon_frame = (4+(index-90)*.1 if index<110 else 6+(index-110)*.25) if insert else index-90
    beacon.data.energy = 17 + 144 * max(0.0, cos(beacon_frame * tau / 69)) ** 26
    steelpass(f["a"], f["joins"], n)
    velocities.clear()
    if plan.get('glass'):
        if infill is None:
            from facade import WindowMesh
            infill=WindowMesh(b,mat,obj,track+'.glass',insert,plan.get('glass_style',{}))
        if hasattr(infill.facade,'nose'):infill.facade.nose=y
        infill.update(index-90,shutter,audit)
    if fx:
        traces(track, raw, rows, n, index, x)
        if plan.get("dust"):
            airborne(track,raw,rows,n,index,x)
    return y


tracks = {}


def thermals(j, count, start):
    """Stay resident but give the GPU a cooling break between completed frames."""
    import subprocess as sp
    from policy import POLICY, FIELDS

    while True:
        try:
            values = sp.check_output(
                [
                    "nvidia-smi",
                    "--query-gpu=" + FIELDS,
                    "--format=csv,noheader,nounits",
                ],
                text=True,
                creationflags=sp.CREATE_NO_WINDOW if os.name=="nt" else 0,
                stdin=sp.DEVNULL,
            ).strip()
            util, temp, used, total, free = map(float, values.split(","))
        except Exception as e:
            raise RuntimeError(
                "Thermal telemetry unavailable; stop at checkpoint"
            ) from e
        if not (0 < temp < 105 and 0 <= free <= total):
            raise ValueError("Unknown GPU health")
        if plan.get('target')=='linux5090' and free<4096:
            raise RuntimeError("VRAM headroom below 4 GiB, stop at a completed frame")
        if temp <= POLICY["max_temp"]:
            return {"temp": temp, "free_mib": free}
        atomic(
            "render_progress.json",
            dict(
                phase="cooling",
                done=j,
                total=count,
                temp=temp,
                seconds=round(time.monotonic() - start, 2),
            ),
        )
        time.sleep(8.0)


def main():
    if width != plan["width"] or s.render.resolution_x != width or samples != plan["samples"]:
        raise ValueError("A scene primitive changed the output settings")
    if not audit and (s.render.engine!="CYCLES" or s.cycles.device!="GPU" or
                      not s.cycles.use_denoising or s.cycles.denoiser!="OPTIX" or
                      s.render.resolution_y!=1080 or s.render.resolution_percentage!=100 or
                      s.render.fps!=30 or s.cycles.samples!=24):
        raise ValueError("R7.4: unexpected image profile")
    start = time.monotonic()
    last = None
    timeline = plan["timeline"]
    if not audit:
        Path("frames").mkdir(exist_ok=True)
    for j, (track, angle, frame) in enumerate(timeline):
        path = Path(f"frames/frame_{j:04d}.png")
        if not audit and valid(path, width, width * 9 // 16, strict=True):
            continue
        if not audit:
            health = thermals(j, len(timeline), start)
        if last != (track, frame):
            y = build(track, frame)
            last = (track, frame)
        eye = cam_pose(angle, frame, y)
        if 'interface' in plan.get('glass_style',{}):
            # Per-exposure assignment, including the first frame after a resume.
            from transmit import select
            select(infill, plan, j, frame, audit)
        b.context.view_layer.update()
        if audit:
            # Geometry-only audit; this branch never calls a render or saves an image.
            if abs(plane.location.y - y) > 1.0e-4:
                raise ValueError("Motion displaces evaluated pose")
            if not np.isfinite(np.array(cam.matrix_world)).all() or cam.data.lens<=0.:
                raise ValueError("Nonfinite camera pose")
            if skin_layer:
                for me,_,_,_,_attr,_inlet in patches:
                    data=np.empty(len(me.vertices)*3,dtype=np.float32)
                    me.vertices.foreach_get("co",data)
                    if not np.isfinite(data).all():
                        raise ValueError("Nonfinite skin motion")
            if (s.cycles.volume_bounces or s.cycles.volume_step_rate<2.5
                or s.cycles.volume_max_steps>64):
                raise ValueError("Unsafe volume settings")
            for o in metal.children:
                if shutter and not o.data.attributes.get("velocity"):
                    raise ValueError("Missing velocity: " + o.name)
                if o.data.validate(verbose=True):
                    raise ValueError("Repaired geometry: " + o.name)
            print(
                "AUDIT",
                frame,
                angle,
                round(y, 3),
                len(s.objects),
                sum(len(o.data.polygons) for o in s.objects if o.type == "MESH"),
                round(time.monotonic() - start, 3),
                flush=True,
            )
            continue
        s.render.filepath = str(Path("next.png").resolve())
        if "FINISHED" not in b.ops.render.render(write_still=True):
            raise RuntimeError("Cycles aborted")
        if not valid("next.png", width, width * 9 // 16):
            raise ValueError("Bad new frame")
        Path("next.png").replace(path)
        atomic(
            "render_progress.json",
            dict(
                **health,
                track=track,
                view=angle,
                frame=frame,
                done=j + 1,
                total=len(timeline),
                seconds=round(time.monotonic() - start, 3),
            ),
        )
    print("FINISHED", len(timeline), time.monotonic() - start, flush=True)


main()
