"""Stage the irregular shards and night lighting in the hangar shot."""

import bpy

from build_graybox import material
from build_light_study import area, wet_ground
from sim.scenic_panels import PANELS, panel_center


def switch_visibility(obj, frame, hidden_before):
    for prop in ('hide_render', 'hide_viewport'):
        setattr(obj, prop, hidden_before)
        obj.keyframe_insert(data_path=prop, frame=1)
        setattr(obj, prop, not hidden_before)
        obj.keyframe_insert(data_path=prop, frame=frame)


def make_shard(piece, shell, edge):
    name = piece['id']
    vertices = piece['vertices']
    count = len(vertices) // 2
    faces = [tuple(reversed(range(count))), tuple(range(count, count * 2))]
    for i in range(count):
        next_i = (i + 1) % count
        faces.append((i, next_i, next_i + count, i + count))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    mesh.materials.append(shell)
    mesh.materials.append(edge)
    for face in mesh.polygons[2:]:
        face.material_index = 1
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.rotation_mode = 'QUATERNION'
    bevel = obj.modifiers.new('Fractured rim', 'BEVEL')
    bevel.width = .006
    bevel.segments = 2
    return obj


def add_fractures(scene, cache, shot):
    if (cache['version'] != 1 or cache['fps'] != shot['fps']
            or cache['frames'] != len(shot['frames']) or set(cache['releases']) != set(PANELS)):
        raise ValueError('the fracture cache does not belong to this shot')
    edge = material('Fractured edge', 0.115, roughness=0.90)
    for name, release in cache['releases'].items():
        panel = bpy.data.objects[name]
        switch_visibility(panel, release + 1, False)
        for child in panel.children:
            switch_visibility(child, release + 1, False)
    for piece in cache['pieces']:
        parent = bpy.data.objects[piece['panel']]
        start_frame = cache['releases'][piece['panel']]
        if piece['release'] != start_frame or len(piece['transforms']) != cache['frames'] - start_frame:
            raise ValueError(f"invalid animation range for {piece['id']}")
        shard = make_shard(piece, parent.data.materials[0], edge)
        for frame, (position, rotation) in enumerate(piece['transforms'], start_frame + 1):
            shard.location = position
            shard.rotation_quaternion = rotation
            shard.keyframe_insert(data_path='location', frame=frame)
            shard.keyframe_insert(data_path='rotation_quaternion', frame=frame)
        for curve in shard.animation_data.action.fcurves:
            for key in curve.keyframe_points:
                key.interpolation = 'LINEAR'
        switch_visibility(shard, start_frame + 1, True)
    first_release = min(cache['releases'].values())
    scene.timeline_markers.new('Fracture and light', frame=first_release + 1)
    return first_release


def light_night(scene, shot, release):
    wet_ground()
    scene.world.node_tree.nodes.get('Background').inputs[0].default_value = (.22, .29, .49, 1)
    scene.world.node_tree.nodes.get('Background').inputs[1].default_value = .16
    for obj in scene.objects:
        if obj.type == 'LIGHT':
            obj.data.energy *= .18
            obj.data.color = (.43, .58, 1)
    area('Cool night fill', (-2.0, -4.8, 4.1), (1, 0, 1), (.47, .65, 1), 280, 4)
    area('Hangar wall light', (4.0, -1.65, 3.75), (4.18, -.28, 1.1), (.93, .84, .68), 110, 1.6)

    item = next(body for body in shot['frames'][release]['objects'] if body['id'] == 'panel_center')
    center = panel_center(item, shot['floor_z'])
    data = bpy.data.lights.new('Warm fracture flash', 'POINT')
    data.color = (1, .37, .070)
    data.shadow_soft_size = .62
    obj = bpy.data.objects.new(data.name, data)
    bpy.context.collection.objects.link(obj)
    obj.location = (center.x - .95, center.y - .80, center.z + .83)
    for delay, power in ((-2, 0), (0, 84), (2, 1080), (6, 700), (12, 290), (24, 38), (48, 12)):
        data.energy = power
        data.keyframe_insert(data_path='energy', frame=max(1, release + 1 + delay))
    for curve in data.animation_data.action.fcurves:
        for key in curve.keyframe_points:
            key.interpolation = 'LINEAR'
