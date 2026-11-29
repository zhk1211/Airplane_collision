"""Build the editable camera study and render its three storyboard frames."""

from math import cos, pi, radians, sin
from pathlib import Path

import bpy
from mathutils import Vector


REPO = Path(__file__).resolve().parent.parent
STORYBOARD = (
    (1, 'Opening', '01-opening.png'),
    (73, 'Contact', '02-contact.png'),
    (169, 'Settling', '03-settling.png'),
)


def material(name, gray, roughness=0.65):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (gray, gray, gray, 1)
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get('Principled BSDF')
    shader.inputs['Base Color'].default_value = mat.diffuse_color
    shader.inputs['Roughness'].default_value = roughness
    return mat


def finish(obj, name, mat, parent=None):
    obj.name = name
    obj.data.materials.append(mat)
    obj.parent = parent
    return obj


def box(name, location, dimensions, mat, bevel=0.03, parent=None):
    bpy.ops.mesh.primitive_cube_add(size=1, location=location)
    obj = bpy.context.object
    obj.dimensions = dimensions
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel:
        modifier = obj.modifiers.new('Soft edges', 'BEVEL')
        modifier.width = bevel
        modifier.segments = 2
        obj.modifiers.new('Weighted normals', 'WEIGHTED_NORMAL')
    return finish(obj, name, mat, parent)


def mesh(name, vertices, faces, mat, parent=None):
    data = bpy.data.meshes.new(name)
    data.from_pydata(vertices, [], faces)
    data.update()
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    return finish(obj, name, mat, parent)


def slab(name, outline, thickness, mat, parent):
    count = len(outline)
    vertices = [(x, y, z + offset) for offset in (0, thickness) for x, y, z in outline]
    faces = [tuple(reversed(range(count))), tuple(range(count, 2 * count))]
    for i in range(count):
        following = (i + 1) % count
        faces.append((i, following, following + count, i + count))
    obj = mesh(name, vertices, faces, mat, parent)
    bevel = obj.modifiers.new('Soft edges', 'BEVEL')
    bevel.width = 0.025
    bevel.segments = 2
    return obj


def cylinder(name, location, radius, depth, rotation, mat, parent):
    bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=radius, depth=depth,
                                        location=location, rotation=rotation)
    obj = finish(bpy.context.object, name, mat, parent)
    for face in obj.data.polygons:
        face.use_smooth = len(face.vertices) == 4
    return obj


def airplane(shell, trim, dark):
    root = bpy.data.objects.new('Aircraft graybox', None)
    bpy.context.collection.objects.link(root)
    # Cross sections of an original, stylized fuselage in scene units.
    sections = [(-2.65, .07, .08), (-2.21, .22, .48), (-1.40, .43, .94),
                (1.58, .45, 1), (2.19, .37, .86), (2.55, .24, .57), (2.75, .08, .19)]
    segments = 32
    vertices = [(x, radius * cos(2 * pi * i / segments),
                 1.13 + 0.48 * height * sin(2 * pi * i / segments))
                for x, radius, height in sections for i in range(segments)]
    faces = [tuple(reversed(range(segments)))]
    for ring in range(len(sections) - 1):
        left = ring * segments
        right = left + segments
        for i in range(segments):
            following = (i + 1) % segments
            faces.append((left + i, left + following, right + following, right + i))
    faces.append(tuple(range(len(vertices) - segments, len(vertices))))
    fuselage = mesh('Fuselage', vertices, faces, shell, root)
    for face in fuselage.data.polygons:
        face.use_smooth = len(face.vertices) == 4

    for sign, side in ((-1, 'near'), (1, 'far')):
        wing = [(0.92, 0.29, 1.0), (-0.55, 2.75, 1.16),
                (-1.10, 2.82, 1.16), (-0.56, 0.29, 1.0)]
        tailplane = [(-1.61, .12, 1.16), (-2.34, 1.13, 1.23),
                     (-2.61, 1.18, 1.23), (-2.42, .12, 1.16)]
        for name, shape in [('Wing', wing), ('Tailplane', tailplane)]:
            outline = [(x, sign * y, z) for x, y, z in shape]
            if sign < 0:
                outline.reverse()
            slab(f'{name} {side}', outline, 0.12, trim, root)
        cylinder(f'Engine {side}', (0.03, sign * 1.18, .79), .24, .89,
                 (0, pi / 2, 0), shell, root)
        cylinder(f'Engine inset {side}', (.48, sign * 1.18, .79), .17, .018,
                 (0, pi / 2, 0), dark, root)
        cylinder(f'Main wheel {side}', (-.52, sign * .37, .20), .21, .14,
                 (pi / 2, 0, 0), dark, root)
        box(f'Main strut {side}', (-.52, sign * .33, .51), (.11, .09, .52), trim, parent=root)

    fin = [(-1.59, 0, 1.38), (-2.33, 0, 2.39), (-2.58, 0, 2.39), (-2.55, 0, 1.30)]
    vertices = [(x, offset, z) for offset in (-.055, .055) for x, _, z in fin]
    mesh('Vertical fin', vertices, [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1),
                                   (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)], trim, root)
    cylinder('Nose wheel', (1.71, 0, .15), .16, .16, (pi / 2, 0, 0), dark, root)
    box('Nose strut', (1.71, 0, .48), (.11, .09, .50), trim, parent=root)
    for sign in (-1, 1):
        window = box('Cockpit inset', (2.06, sign * .30, 1.41),
                     (.36, .036, .15), dark, .015, root)
        window.rotation_euler.z = radians(-sign * 20)
    return root


def aim(obj, target):
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()


def light(name, location, power, size, target):
    data = bpy.data.lights.new(name, 'AREA')
    data.energy = power
    data.shape = 'DISK'
    data.size = size
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.location = location
    aim(obj, target)


def pose(obj, frame, location, rotation=(0, 0, 0)):
    obj.location = location
    obj.rotation_euler = tuple(radians(angle) for angle in rotation)
    obj.keyframe_insert(data_path='location', frame=frame)
    obj.keyframe_insert(data_path='rotation_euler', frame=frame)


def build_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    concrete = material('Concrete', .29)
    hangar = material('Hangar cladding', .33)
    trim = material('Frame and wing', .43)
    paint = material('Paint markings', .55)
    dark = material('Door and aircraft insets', .075)
    shell = material('Aircraft shell', .68, .47)
    prop = material('Movable stage props', .58)

    box('Apron', (0, 0, -.12), (52, 45, .22), concrete, 0)
    box('Hangar shell', (6.45, 3.05, 2.2), (4.7, 8.2, 4.4), hangar)
    box('Hangar roof cap', (6.45, 3.05, 4.42), (4.9, 8.35, .16), trim)
    box('Hangar door', (4.06, 1.66, 1.79), (.12, 3.76, 3.53), dark)
    box('Door lintel', (3.99, 1.66, 3.62), (.16, 4.05, .16), trim)
    for y in (-.30, 3.62):
        box('Door jamb', (3.99, y, 1.79), (.16, .15, 3.59), trim)
    for z in (.47, .95, 1.43, 1.91, 2.39, 2.87, 3.35):
        box('Door rib', (3.981, 1.66, z), (.035, 3.68, .045), trim, .006)
    for x in (4.31, 5.45, 6.59, 7.73, 8.68):
        box('Cladding seam', (x, -1.06, 2.13), (.03, .04, 4.20), trim, 0)
    for x in (4.82, 5.92, 7.02, 8.12):
        box('High window', (x, -1.08, 3.28), (.72, .06, .38), dark, .012)

    box('Apron edge stripe', (-.26, -4.1, .007), (15.7, .08, .014), paint, 0)
    for x in (-5.5, -3.3, -1.1, 1.1, 3.3):
        box('Apron dash', (x, -2.85, .009), (.97, .07, .017), paint, 0)

    plane = airplane(shell, trim, dark)
    pose(plane, 1, (-4.30, .05, 0))
    pose(plane, 73, (.75, .05, 0))
    pose(plane, 169, (.70, .05, 0))

    panel = box('Prop panel', (3.62, -.26, .70), (.17, .94, 1.40), prop)
    case = box('Prop case', (3.65, -1.01, .24), (.61, .49, .48), trim)
    block = box('Prop block', (3.54, -1.53, .14), (.34, .32, .28), prop)
    pose(panel, 1, (3.62, -.26, .70))
    pose(case, 1, (3.65, -1.01, .24))
    pose(block, 1, (3.54, -1.53, .14))
    pose(panel, 73, (3.62, -.38, .68), (-15, 19, -12))
    pose(case, 73, (3.59, -1.11, .25), (0, 8, -10))
    pose(block, 73, (3.52, -1.58, .15), (0, 0, -8))
    pose(panel, 169, (3.42, -1.45, .085), (0, 90, -35))
    pose(case, 169, (2.85, -2.29, .24), (0, 0, -35))
    pose(block, 169, (4.18, -2.49, .14), (0, 0, 27))

    bpy.ops.object.camera_add(location=(-6.5, -18.6, 7.45))
    scene.camera = bpy.context.object
    scene.camera.name = 'Fixed storyboard camera'
    scene.camera.data.type = 'ORTHO'
    scene.camera.data.ortho_scale = 16.3
    aim(scene.camera, (-.18, .27, 1.47))
    light('Key softbox', (-4.5, -6, 8.2), 1900, 6, (0, 0, 0))
    light('Rear softbox', (1.6, 5.0, 7.7), 1650, 5, (0, 0, 0))
    light('Prop fill', (6.8, -5.1, 4.0), 470, 3, (3.6, -1, 0))
    scene.world = bpy.data.worlds.new('Neutral gray ambient')
    scene.world.use_nodes = True
    background = scene.world.node_tree.nodes.get('Background')
    background.inputs['Color'].default_value = (.31, .31, .31, 1)
    background.inputs['Strength'].default_value = .32
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 16
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 800
    scene.render.resolution_y = 450
    scene.render.resolution_percentage = 100
    scene.render.fps = 24
    scene.render.image_settings.file_format = 'PNG'
    scene.render.filepath = '//../renders/graybox_'
    scene.frame_start = STORYBOARD[0][0]
    scene.frame_end = STORYBOARD[-1][0]
    for frame, marker, _ in STORYBOARD:
        scene.timeline_markers.new(marker, frame=frame)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == 'VIEW_3D':
                area.spaces.active.region_3d.view_perspective = 'CAMERA'
    bpy.ops.object.select_all(action='DESELECT')
    return scene


def main():
    scene = build_scene()
    scene.frame_set(STORYBOARD[0][0])
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(REPO / 'blender' / 'graybox.blend'), compress=True)

    output = REPO / 'docs' / 'storyboard'
    output.mkdir(parents=True, exist_ok=True)
    for frame, _, filename in STORYBOARD:
        scene.frame_set(frame)
        scene.render.filepath = str(output / filename)
        bpy.ops.render.render(write_still=True)


if __name__ == '__main__':
    main()
