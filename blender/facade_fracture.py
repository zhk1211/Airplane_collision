"""Break the glass and trim of the fictional hangar set for the night shot."""

from math import exp, pi
from random import Random

from mathutils import Quaternion, Vector

from hangar_fracture import make_shard, rest_flat, switch_visibility
from reference_layout import finish_material
from sim.fracture import area_centroid, voronoi_cells
from sim.rigid_body import Floor, Sphere, Vec3, World


FACADE_ROTATION = Quaternion((0, 0, 1), pi / 2)
FACE_NORMAL = Vector((1, 0, 0))


def facade_piece(source, cell, index, edge, frame):
    area, (u, z) = area_centroid(cell)
    thickness = source.dimensions.y
    vertices = [(side * thickness / 2, width - u, height - z)
                for side in (-1, 1) for width, height in cell]
    name = f'{source.name} shard {index + 1:02d}'
    obj = make_shard({'id': name, 'vertices': vertices}, source.data.materials[0], edge)
    obj.modifiers[0].width = min(.004, thickness / 5)
    obj.location = source.location + FACADE_ROTATION @ Vector((0, u, z))
    obj.rotation_quaternion = FACADE_ROTATION
    obj['facade_source'] = source.name
    switch_visibility(obj, frame, True)
    return obj, area, tuple(Vector(v) for v in vertices)


def add_facade_debris(scene, shot, contact, panes, trim):
    glass_edge = finish_material('Chipped glazing rim', (.20, .39, .52), .24, .37, .15)
    metal_edge = finish_material('Scuffed frame cut', (.35, .33, .27), .34, .47)
    rng = Random(104)
    pieces = []
    sources = [*[(source, glass_edge, (3, 3)) for source in panes],
               *[(source, metal_edge, (1, 2) if source.dimensions.z > source.dimensions.x else (2, 1))
                 for source in trim]]
    for index, (source, edge, grid) in enumerate(sources):
        frame = contact + (0, 1, 2, 4, 2, 3)[index]
        switch_visibility(source, frame, False)
        source['facade_release_frame'] = frame
        width, _, height = source.dimensions
        cells = voronoi_cells(width, height, *grid, rng.randrange(2**31))
        fragments = [facade_piece(source, cell, i, edge, frame) for i, cell in enumerate(cells)]
        # Leave small pieces attached at the rim of each pane.
        if source in panes:
            longest = sorted(fragments, key=lambda item: (item[0].location - source.location).length_squared)
            fragments = longest[:-2]
        for obj, area, vertices in fragments:
            obj['facade_release_frame'] = frame
            origin = obj.location
            drift = -0.8 if origin.x < panes[0].location.x else .25
            velocity = Vec3(drift + rng.uniform(-1.40, 1.40),
                            rng.uniform(-3.05, -1.05), rng.uniform(.45, 2.10))
            spin = Vec3(*(rng.uniform(-7.5, 7.5) for _ in range(3)))
            body = Sphere(obj.name, min(.075, max(.024, area ** .5 * .20)),
                          .012 + area * .25, Vec3(*origin), velocity, .16, .58,
                          spin, tuple(FACADE_ROTATION))
            pieces.append((frame, body, obj, vertices))

    fps = shot['fps']
    floor = shot['floor_z']
    world = World([], floor=Floor(floor, .20, .74))
    rest_frames = {body.id: 0 for _, body, _, _ in pieces}
    dt = 1 / (fps * 4)
    floor_damping = exp(-4 * dt)
    for frame in range(contact, len(shot['frames']) + 1):
        world.spheres += tuple(body for start, body, _, _ in pieces if start == frame)
        for start, body, obj, vertices in pieces:
            if start > frame:
                continue
            floor_contact = body.position.z <= floor + body.radius + .016
            rest_frames[body.id] = rest_frames[body.id] + 1 if floor_contact else 0
            ease = min(1., rest_frames[body.id] / (fps * .40))
            rotation = rest_flat(body.orientation, FACE_NORMAL, ease)
            low = min((rotation @ vertex).z for vertex in vertices)
            x, y, z = body.position
            obj.location = x, y, max(z, floor - low)
            obj.rotation_quaternion = rotation
            obj.keyframe_insert(data_path='location', frame=frame)
            obj.keyframe_insert(data_path='rotation_quaternion', frame=frame)
        for _ in range(4):
            world.step(dt)
            for body in world.spheres:
                if body.position.z <= floor + body.radius + .012:
                    v = body.velocity
                    body.velocity = Vec3(v.x * floor_damping, v.y * floor_damping, v.z)
                    body.angular_velocity = body.angular_velocity * floor_damping

    for _, _, obj, _ in pieces:
        for curve in obj.animation_data.action.fcurves:
            for key in curve.keyframe_points:
                key.interpolation = 'LINEAR'
    scene.timeline_markers.new('First facade contact', frame=contact)
    print(f'{len(pieces)} moving facade shards from {len(panes)} panes and {len(trim)} frame sections')
