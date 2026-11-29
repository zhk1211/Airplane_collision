"""Render a lighting study from the graybox without altering the source scene."""

from pathlib import Path
import sys

import bpy

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'blender'))
from build_graybox import aim, box, material


def area(name, location, focus, color, energy, size):
    data = bpy.data.lights.new(name, 'AREA')
    data.color = color
    data.energy = energy
    data.shape = 'DISK'
    data.size = size
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.location = location
    aim(obj, focus)


def bulb(name, location, color, energy, radius):
    data = bpy.data.lights.new(name, 'POINT')
    data.color, data.energy, data.shadow_soft_size = color, energy, radius
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.location = location


def wet_ground():
    mat = bpy.data.materials['Concrete']
    mat.diffuse_color = (.048, .052, .060, 1)
    nodes, link = mat.node_tree.nodes, mat.node_tree.links.new
    bsdf = nodes.get('Principled BSDF')
    bsdf.inputs['Base Color'].default_value = mat.diffuse_color
    bsdf.inputs['Coat Weight'].default_value = .22
    bsdf.inputs['Coat Roughness'].default_value = .13
    coord = nodes.new('ShaderNodeTexCoord')
    scale = nodes.new('ShaderNodeVectorMath')
    scale.operation = 'MULTIPLY'
    scale.inputs[1].default_value = (.8, 1.7, 1)
    link(coord.outputs['Object'], scale.inputs[0])
    patches = nodes.new('ShaderNodeTexNoise')
    patches.inputs['Scale'].default_value = 2.15
    patches.inputs['Detail'].default_value = 2.1
    link(scale.outputs['Vector'], patches.inputs['Vector'])
    roughness = nodes.new('ShaderNodeMapRange')
    roughness.inputs['From Min'].default_value = .29
    roughness.inputs['From Max'].default_value = .7
    roughness.inputs['To Min'].default_value = .09
    roughness.inputs['To Max'].default_value = .32
    link(patches.outputs['Fac'], roughness.inputs['Value'])
    link(roughness.outputs['Result'], bsdf.inputs['Roughness'])
    grain = nodes.new('ShaderNodeTexNoise')
    grain.inputs['Scale'].default_value = 20
    link(coord.outputs['Object'], grain.inputs['Vector'])
    bump = nodes.new('ShaderNodeBump')
    bump.inputs['Strength'].default_value = .19
    bump.inputs['Distance'].default_value = .027
    link(grain.outputs['Fac'], bump.inputs['Height'])
    link(bump.outputs['Normal'], bsdf.inputs['Normal'])


def volume(name, dimensions, center, density, emissive):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, link = mat.node_tree.nodes, mat.node_tree.links.new
    nodes.remove(nodes.get('Principled BSDF'))
    shader = nodes.new('ShaderNodeVolumePrincipled')
    shader.inputs['Color'].default_value = (.30, .16, .09, 1)
    link(shader.outputs['Volume'], nodes.get('Material Output').inputs['Volume'])

    coord = nodes.new('ShaderNodeTexCoord')
    center_coord = nodes.new('ShaderNodeVectorMath')
    center_coord.operation = 'SUBTRACT'
    center_coord.inputs[1].default_value = (.5, .5, .5)
    link(coord.outputs['Generated'], center_coord.inputs[0])
    radius = nodes.new('ShaderNodeVectorMath')
    radius.operation = 'LENGTH'
    link(center_coord.outputs['Vector'], radius.inputs[0])
    noise = nodes.new('ShaderNodeTexNoise')
    noise.inputs['Scale'].default_value = 4.7
    noise.inputs['Detail'].default_value = 4
    noise.inputs['Roughness'].default_value = .66
    link(coord.outputs['Generated'], noise.inputs['Vector'])
    bias = nodes.new('ShaderNodeMath')
    bias.operation = 'MULTIPLY_ADD'
    bias.inputs[1].default_value = .44
    bias.inputs[2].default_value = -.17
    link(noise.outputs['Fac'], bias.inputs[0])
    contour = nodes.new('ShaderNodeMath')
    contour.operation = 'ADD'
    link(radius.outputs['Value'], contour.inputs[0])
    link(bias.outputs[0], contour.inputs[1])
    mask = nodes.new('ShaderNodeMapRange')
    mask.inputs['From Min'].default_value = .19
    mask.inputs['From Max'].default_value = .485
    mask.inputs['To Min'].default_value = 1
    mask.inputs['To Max'].default_value = 0
    link(contour.outputs[0], mask.inputs['Value'])

    for value, socket in ((density, 'Density'), (emissive, 'Emission Strength')):
        gain = nodes.new('ShaderNodeMath')
        gain.operation = 'MULTIPLY'
        gain.inputs[1].default_value = value
        link(mask.outputs['Result'], gain.inputs[0])
        link(gain.outputs[0], shader.inputs[socket])

    tint = nodes.new('ShaderNodeValToRGB')
    tint.color_ramp.elements[0].position = .025
    tint.color_ramp.elements[0].color = (1, .125, .006, 1)
    tint.color_ramp.elements[1].position = .9
    tint.color_ramp.elements[1].color = (1, .76, .24, 1)
    link(mask.outputs['Result'], tint.inputs[0])
    link(tint.outputs[0], shader.inputs['Emission Color'])
    box(name, center, dimensions, mat, bevel=0)


def main():
    if not bpy.data.filepath or 'Aircraft graybox' not in bpy.data.objects:
        raise RuntimeError('Open blender/graybox.blend before building the lighting study.')

    scene = bpy.context.scene
    scene.frame_set(73)
    for obj in list(scene.objects):
        if obj.type == 'LIGHT':
            bpy.data.objects.remove(obj, do_unlink=True)
        elif obj.name.startswith(('Hangar', 'Door', 'Cladding', 'High window')):
            obj.location.y += 5.6
            obj.location.x -= 9.6
        elif obj.name.startswith('Prop'):
            obj.hide_render = True

    scene.camera.data.type = 'PERSP'
    scene.camera.data.lens = 26
    scene.camera.data.clip_start = .03
    scene.camera.location = (4.0, -4.02, .24)
    aim(scene.camera, (.26, -.05, 1.03))
    scene.world.node_tree.nodes.get('Background').inputs[0].default_value = (.16, .20, .31, 1)
    scene.world.node_tree.nodes.get('Background').inputs[1].default_value = .115

    wet_ground()
    shell = bpy.data.materials['Aircraft shell'].node_tree.nodes.get('Principled BSDF')
    shell.inputs['Roughness'].default_value = .33
    shell.inputs['Coat Weight'].default_value = .25
    shadow = material('Small window insets', .045, .32)
    plane = bpy.data.objects['Aircraft graybox']
    for i in range(13):
        box('Study window', (-1.26 + .202 * i, -.406 - .0007 * i, 1.34),
            (.072, .023, .092), shadow, .009, plane)

    area('Low cold key', (4, -5.0, 5), (1, 0, .8), (.34, .51, 1), 55, 4)
    area('Cool rim', (3, 4.0, 5), (1, 0, 1), (.39, .52, 1), 110, 5)
    area('Amber spill onto airframe', (-.65, -1.78, 1.83), (1.1, -.10, 1.20), (1, .53, .095), 400, 1.3)
    area('Warm bounce on fuselage', (1.0, -2.9, 1.90), (1.2, -.02, 1.15), (1, .55, .13), 115, 2.2)
    bulb('Amber spill onto wet apron', (-.6, -1.72, 1.60), (1, .42, .052), 410, .45)
    bulb('Warm background bounce', (-1.2, 1.1, 2.25), (1, .48, .13), 145, .65)
    fixture = material('Fixture glass', .58)
    glass = fixture.node_tree.nodes.get('Principled BSDF')
    glass.inputs['Emission Color'].default_value = (.48, .58, 1, 1)
    glass.inputs['Emission Strength'].default_value = 8
    for x, y in ((-2.6, 4.0), (1.9, 3.85), (6.0, 4.45)):
        bulb('Cold apron fixture', (x, y, 3.15), (.53, .65, 1), 70, .11)
        box('Apron fixture lens', (x, y, 3.21), (.14, .10, .06), fixture, .016)

    volume('Bright low plume', (1.55, 1.32, 1.42), (-.45, -1.62, 1.31), 1.15, 17)
    volume('Rising amber plume', (1.36, 1.09, 1.43), (-.62, -1.54, 1.88), .90, 15)
    volume('Plume lobe', (.81, .99, .83), (-.94, -1.42, 2.27), .75, 13)
    volume('Upper smoke', (1.12, 1.35, 1.26), (-.87, -1.13, 2.61), .62, .10)
    volume('Lower spill haze', (1.6, 1.0, .75), (-.55, -1.53, .68), .32, .36)

    scene.use_nodes = True
    nodes = scene.node_tree.nodes
    nodes.clear()
    raw = nodes.new('CompositorNodeRLayers')
    glare = nodes.new('CompositorNodeGlare')
    glare.glare_type = 'FOG_GLOW'
    glare.quality = 'HIGH'
    output = nodes.new('CompositorNodeComposite')
    scene.node_tree.links.new(raw.outputs['Image'], glare.inputs['Image'])
    scene.node_tree.links.new(glare.outputs['Image'], output.inputs['Image'])

    scene.cycles.samples = 44
    scene.cycles.use_denoising = True
    scene.cycles.volume_step_rate = .55
    scene.render.resolution_x = 1060
    scene.render.resolution_y = 460
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.filepath = '//../renders/light_study_'

    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(REPO / 'blender' / 'light_study.blend'), compress=True)
    output_dir = REPO / 'docs' / 'lookdev'
    output_dir.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(output_dir / 'light-study.png')
    bpy.ops.render.render(write_still=True)


if __name__ == '__main__':
    main()
