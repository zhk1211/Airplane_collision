"""Build the visual reference layout for the stylized night shot."""

import bpy
from math import radians

from mathutils import Matrix, Vector

from build_graybox import aim, box, material, mesh
from build_light_study import area


def smooth(value):
    t = max(0.0, min(1.0, value))
    return t * t * (3 - 2 * t)


def sculpt_jumbo_body(carrier, model):
    carrier_inverse = carrier.matrix_world.inverted()
    skin_parts = ('fuselage', 'cockpit', 'glass_cockpit', 'belly_fairing',
                  'door_', 'details', 'lights', 'wheel_bays')
    for obj in model.children_recursive:
        if obj.type != 'MESH' or not obj.name.startswith(skin_parts):
            continue
        to_carrier = carrier_inverse @ obj.matrix_world
        to_mesh = to_carrier.inverted()
        for vertex in obj.data.vertices:
            point = to_carrier @ vertex.co
            width = 1 - smooth((abs(point.y) - .38) / .40)
            point.y *= 1 + .28 * width
            height = point.z - .73
            point.z += height * .08 * width
            deck = smooth((point.x - .18) / 1.02) * smooth((2.71 - point.x) / .47)
            point.z += .30 * deck * smooth((point.z - .62) / .41) * width
            vertex.co = to_mesh @ point
        obj.data.update()


def add_outer_engines(carrier, model):
    from_carrier = model.matrix_world.inverted() @ carrier.matrix_world
    to_carrier = carrier.matrix_world.inverted()
    source_parts = {obj.name: obj for obj in model.children_recursive}
    for side, sign in (('L', 1), ('R', -1)):
        inner_mount = Vector((.036, sign * 1.055, .30))
        outer_mount = Vector((-.48, sign * 1.94, .375))
        offset = Matrix.Translation(outer_mount) @ Matrix.Scale(.87, 4) @ Matrix.Translation(-inner_mount)
        for name in (f'nacelle_{side}', f'fan_{side}_mesh', f'pylon_{side}'):
            source = source_parts[name]
            replica = source.copy()
            replica.name = 'Outer ' + name
            model.users_collection[0].objects.link(replica)
            replica.parent = model
            replica.matrix_parent_inverse.identity()
            replica.matrix_basis = from_carrier @ offset @ to_carrier @ source.matrix_world


def adapt_airliner(carrier, fuselage):
    model = fuselage.parent
    model.name = 'Four-engine scenic airliner'
    sculpt_jumbo_body(carrier, model)
    add_outer_engines(carrier, model)
    for name in ('paint_stripe', 'paint_stripe_2s'):
        paint = bpy.data.materials.get(name)
        if not paint or not paint.use_nodes:
            continue
        shader = next(node for node in paint.node_tree.nodes if node.type == 'BSDF_PRINCIPLED')
        base = shader.inputs['Base Color']
        if base.is_linked:
            link = base.links[0]
            source = link.from_socket
            paint.node_tree.links.remove(link)
            tone = paint.node_tree.nodes.new('ShaderNodeHueSaturation')
            tone.inputs['Saturation'].default_value = .15
            tone.inputs['Value'].default_value = .48
            paint.node_tree.links.new(source, tone.inputs['Color'])
            paint.node_tree.links.new(tone.outputs['Color'], base)
        else:
            base.default_value = (.12, .15, .18, 1)
    bpy.context.view_layer.update()


def finish_material(name, color, roughness, metal=0.0, glow=0.0):
    mat = material(name, color[0], roughness)
    mat.diffuse_color = (*color, 1)
    shader = mat.node_tree.nodes.get('Principled BSDF')
    shader.inputs['Base Color'].default_value = mat.diffuse_color
    shader.inputs['Metallic'].default_value = metal
    shader.inputs['Emission Color'].default_value = (*color, 1)
    shader.inputs['Emission Strength'].default_value = glow
    return mat


def gable(name, x0, x1, y0, y1, eave, ridge, roof):
    roof_x = (x0 + x1) * .5
    vertices = [(x, y, z) for y in (y0, y1)
                for x, z in ((x0, eave), (roof_x, ridge), (x1, eave))]
    faces = [(2, 1, 0), (3, 4, 5), (0, 1, 4, 3), (1, 2, 5, 4), (2, 0, 3, 5)]
    mesh(name, vertices, faces, roof)


def stage_reference_hangar():
    before = set(bpy.context.scene.objects)
    siding = finish_material('Hangar warm gray cladding', (.31, .285, .234), .70)
    panel = finish_material('Hangar door panels', (.17, .176, .171), .57)
    mullion = finish_material('Atrium dark metal frame', (.14, .15, .15), .45, .20)
    cap = finish_material('Hangar fascia and joints', (.22, .213, .194), .50)
    wall = finish_material('Atrium backing', (.07, .076, .079), .63)
    shades = (
        finish_material('Cool glazed pane', (.061, .089, .110), .20, .27, .014),
        finish_material('Warm glazed pane', (.17, .114, .062), .27, .19, .21),
        finish_material('Dark glazed pane', (.046, .066, .083), .23, .24, 0),
    )
    lamps = finish_material('Steady wall fixtures', (.81, .86, .92), .32, 0, 3.5)

    # Left metal hangar and a lower service wing frame the glazed center bay.
    for name, x0, x1, front, height in (
        ('Left hangar wing', -11.8, -5.05, 3.10, 2.65),
        ('Right service wing', 3.35, 9.10, 5.52, 1.95),
    ):
        depth = 2.4
        box(name, ((x0 + x1) * .5, front + depth * .5, height * .5),
            (x1 - x0, depth, height), siding, .025)
        gable(name + ' low roof', x0 - .1, x1 + .1, front - .12, front + depth + .12, height, height + .37, cap)
        for i in range(1, 5):
            x = x0 + (x1 - x0) * i / 5
            box(name + ' vertical cladding joint', (x, front - .015, height * .5),
                (.026, .033, height * .96), cap, .003)
        for x in (x0 + .68, x1 - .68):
            z = height - .21
            box(name + ' lamp', (x, front - .052, z), (.14, .066, .064), lamps, .012)
            area(name + ' steady wash', (x, front - .57, z), (x, front, z - 1),
                 (.70, .80, 1), 35, .42)

    box('Left segmented service door', (-8.55, 3.062, .89), (2.92, .07, 1.78), panel, .012)
    for z in (.40, .81, 1.22, 1.64):
        box('Left door seam', (-8.55, 3.018, z), (2.87, .021, .018), cap, .004)

    box('Low connecting bay', (-4.07, 5.64, .92), (2.14, 1.53, 1.84), siding, .018)
    box('Connecting bay fascia', (-4.07, 5.61, 1.86), (2.18, 1.68, .10), cap, .010)

    x0, x1, front = -3.10, 3.48, 4.90
    width, depth, height = x1 - x0, 1.62, 3.24
    center = (x0 + x1) / 2
    box('Central hall rear wall', (center, front + depth, height * .5),
        (width, .14, height), wall, .02)
    for x in (x0, x1):
        box('Central hall side wall', (x, front + depth * .5, height * .5),
            (.14, depth, height), wall, .02)
    box('Central hall interior floor', (center, front + depth * .5, .07),
        (width, depth, .14), panel, .01)
    box('Central hall roof fascia', (center, front + .66, height), (width + .24, 1.84, .13), cap, .012)
    box('Glazed hall low plinth', (center, front, .20), (width, .30, .40), siding, .015)

    columns, rows = 8, 4
    glass_base, glass_top = .48, 3.12
    span, rise = width / columns, (glass_top - glass_base) / rows
    panes = {}
    vertical = {}
    horizontal = {}
    for col in range(columns):
        for row in range(rows):
            x = x0 + (col + .5) * span
            z = glass_base + (row + .5) * rise
            shade = shades[(col * 7 + row * 11) % len(shades)]
            panes[col, row] = box(f'Atrium glazing {col + 1}/{row + 1}',
                                  (x, front - .012, z), (span - .043, .043, rise - .042), shade, .005)
        if col % 3 == 1:
            x = x0 + (col + .5) * span
            box('Interior steady light', (x, front -.043, 2.54), (span * .51, .023, .022), lamps, .004)
    for col in range(columns + 1):
        for row in range(rows):
            vertical[col, row] = box(f'Atrium vertical frame {col + 1}/{row + 1}',
                                     (x0 + col * span, front - .042, glass_base + (row + .5) * rise),
                                     (.049, .075, rise - .04), mullion, .006)
    for col in range(columns):
        for row in range(rows + 1):
            horizontal[col, row] = box(f'Atrium horizontal frame {col + 1}/{row + 1}',
                                       (x0 + (col + .5) * span, front - .043, glass_base + row * rise),
                                       (span, .075, .051), mullion, .007)
    box('Main glazed entrance surround', (2.55, front - .08, .90), (1.12, .11, 1.79), panel, .018)
    box('Main glazed entrance glass', (2.55, front - .15, .88), (.94, .063, 1.64), shades[1], .012)
    box('Main glazed entrance central frame', (2.55, front - .186, .88), (.033, .036, 1.64), mullion, .005)
    area('Warm atrium apron wash', (.58, 3.97, 2.68), (1.2, -.3, .10), (1, .74, .49), 135, 3.1)
    for obj in set(bpy.context.scene.objects) - before:
        obj.location.x -= 1.50
    return panes, vertical, horizontal


def nose_tip_in_carrier_space(carrier, fuselage):
    transform = carrier.matrix_world.inverted() @ fuselage.matrix_world
    points = [transform @ vertex.co for vertex in fuselage.data.vertices]
    front = max(point.x for point in points)
    tip = [point for point in points if point.x >= front - .004]
    return sum(tip, Vector()) / len(tip)


def stage_foreground_approach(scene, carrier, nose_tip, pane, contact_frame):
    scene.frame_set(contact_frame)
    target = pane.location.copy()
    target.y -= pane.dimensions.y * .5
    target.z = 0
    nose_at_contact = carrier.location + nose_tip
    nose_at_contact.z = 0
    shot = bpy.data.objects.new('Approach display rig', None)
    scene.collection.objects.link(shot)
    heading = radians(52)
    turn = Matrix.Rotation(heading, 3, 'Z')
    shot.rotation_euler.z = heading
    shot.location = target - turn @ nose_at_contact
    roots = [carrier, *[obj for obj in scene.objects if obj.get('scenic_nose_fragment')]]
    for root in roots:
        root.parent = shot
        root.matrix_parent_inverse.identity()

    # Stretch the early poses in screen time, then catch up at the contact marker.
    span = contact_frame - 1
    if span > 0:
        for curve in carrier.animation_data.action.fcurves:
            for key in curve.keyframe_points:
                if 1 < key.co.x < contact_frame:
                    old_time = key.co.x
                    new_time = 1 + span * ((old_time - 1) / span) ** .68
                    shift = new_time - old_time
                    key.co.x = new_time
                    key.handle_left.x += shift
                    key.handle_right.x += shift
            curve.update()


def lock_facade_camera(camera):
    camera.name = 'Fixed hangar camera'
    camera.animation_data_clear()
    camera.data.animation_data_clear()
    camera.data.type = 'PERSP'
    camera.data.clip_start = .06
    camera.data.lens = 25
    camera.location = (1.98, -7.20, .17)
    aim(camera, (-1.30, 4.80, 1.15))
