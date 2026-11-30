"""Clip the visual nose into scenic chunks and build a readable cutaway."""

from itertools import product
from math import exp
import json
from pathlib import Path
from random import Random

import bmesh
import bpy
from mathutils import Matrix, Vector, geometry

from build_graybox import material
from hangar_fracture import rest_flat, switch_visibility
from sim.rigid_body import Sphere, Vec3
from sim.run import load_scene
from sim.scenic_panels import clear_backdrop_and_floor


BASE_CUT = Vector((1.88, 0.0, .56))
CUT_NORMAL = Vector((1.0, .14, .21)).normalized()
NOSE_PIECES = 15


def fragment_sites(mesh, seed, size, count=NOSE_PIECES):
    rng = Random(seed)
    points = [Vector(point) for point in sorted({tuple(v.co) for v in mesh.vertices})]
    sites = [rng.choice(points)]
    for _ in range(min(6, count - 1)):
        sites.append(max(points, key=lambda p: min((p - site).length_squared for site in sites)))
    while len(sites) < count:
        pool = [p for p in points if min((p - site).length_squared for site in sites) > (.050 * size) ** 2]
        if not pool:
            raise ValueError('not enough distinct surface positions for the configured fragment count')
        sites.append(rng.choice(pool))
    return sites


def cell_planes(sites, site):
    neighbors = sorted((other for other in sites if other != site),
                       key=lambda other: (other - site).length_squared)
    return [((site + other) * .5, (site - other).normalized(), True) for other in neighbors]


def clip_mesh(source, planes):
    bm = bmesh.new()
    try:
        bm.from_mesh(source)
        for point, normal, keep_forward in planes:
            bmesh.ops.bisect_plane(
                bm, geom=[*bm.verts, *bm.edges, *bm.faces], dist=1e-6,
                plane_co=point, plane_no=normal,
                clear_inner=keep_forward, clear_outer=not keep_forward,
            )
            if not bm.faces:
                return None
        bm.normal_update()
        result = source.copy()
        bm.to_mesh(result)
        result.update()
        return result
    finally:
        bm.free()


def link_mesh(name, mesh, collection, parent):
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj.parent = parent
    return obj


def split_nose(carrier, fuselage, frame, cut):
    forward_meshes = []
    rim_points = []
    root = fuselage.parent
    collection = root.users_collection[0]
    carrier_space = carrier.matrix_world.inverted()
    for source in root.children_recursive:
        if source.type != 'MESH' or source.hide_render:
            continue
        transform = carrier_space @ source.matrix_world
        sides = [CUT_NORMAL.dot(transform @ Vector(p) - cut) for p in source.bound_box]
        if max(sides) <= 0:
            continue

        mesh = source.data.copy()
        mesh.transform(transform)
        kept = clip_mesh(mesh, [(cut, CUT_NORMAL, False)]) if min(sides) < 0 else None
        nose = clip_mesh(mesh, [(cut, CUT_NORMAL, True)]) if kept else mesh
        switch_visibility(source, frame, False)

        if kept:
            tail = link_mesh(f'Remaining {source.name}', kept, collection, carrier)
            switch_visibility(tail, frame, True)
            if source == fuselage:
                rim_points = [v.co.copy() for v in kept.vertices
                              if abs(CUT_NORMAL.dot(v.co - cut)) < .0003]
        if nose:
            forward_meshes.append((source.name, nose))
        if mesh != nose:
            bpy.data.meshes.remove(mesh)

    if len(rim_points) < 6 or not forward_meshes:
        raise ValueError('the visual cut did not cross the airliner fuselage')
    return collection, forward_meshes, rim_points


def add_cutaway(carrier, collection, points, frame, cut, size):
    axis_y = Vector((0, 1, 0))
    u = (axis_y - CUT_NORMAL * CUT_NORMAL.dot(axis_y)).normalized()
    v = CUT_NORMAL.cross(u)
    outline = [(u.dot(p - cut), v.dot(p - cut)) for p in points]
    hull = geometry.convex_hull_2d(outline)
    outer = [cut + u * outline[i][0] + v * outline[i][1] for i in hull]
    count = len(outer)
    center = sum(outer, Vector()) / count
    rng = Random(31)
    lip = [center + (p - center) * rng.uniform(.81, .93) + CUT_NORMAL * rng.uniform(-.015, .025) * size
           for p in outer]
    inner = [center + (p - center) * .79 - CUT_NORMAL * .13 * size for p in outer]
    faces = []
    for current in range(count):
        following = (current + 1) % count
        faces.append((current, following, following + count, current + count))
        faces.append((current + count, following + count, following + count * 2, current + count * 2))
    faces.append(tuple(range(count * 2, count * 3)))
    mesh = bpy.data.meshes.new('Scenic open cutaway')
    mesh.from_pydata(outer + lip + inner, [], faces)
    mesh.update()
    mesh.materials.append(material('Cutaway rolled metal', .29, .44))
    mesh.materials.append(material('Cutaway inside shade', .105, .67))
    mesh.materials.append(material('Cutaway rear darkness', .028, .77))
    for polygon in mesh.polygons[:-1]:
        polygon.material_index = polygon.index % 2
    mesh.polygons[-1].material_index = 2
    obj = link_mesh('Airliner open cutaway', mesh, collection, carrier)
    switch_visibility(obj, frame, True)


def make_pieces(carrier, collection, forward_meshes, frame, cut, size, seed):
    rng = Random(seed + 1)
    origin = carrier.matrix_world.translation
    skin = next(mesh for name, mesh in forward_meshes if name == 'fuselage')
    sites = fragment_sites(skin, seed, size)
    for index, site in enumerate(sites):
        planes = cell_planes(sites, site)
        chunks = [(name, mesh) for name, source in forward_meshes
                  if (mesh := clip_mesh(source, planes)) is not None]
        if not chunks:
            raise ValueError('fragment site did not produce visible geometry')

        limits = list(zip(*(vertex.co for _, mesh in chunks for vertex in mesh.vertices)))
        low = Vector(tuple(min(axis) for axis in limits))
        high = Vector(tuple(max(axis) for axis in limits))
        pivot = (low + high) * .5
        extent = high - low
        corners = list(product(*[(a, b) for a, b in zip(low - pivot, high - pivot)]))
        name = f'Nose fragment {index + 1:02d}'
        group = bpy.data.objects.new(name, None)
        collection.objects.link(group)
        group.empty_display_size = .05
        group.rotation_mode = 'QUATERNION'
        group['scenic_nose_fragment'] = True
        delay = 0 if index == 0 else rng.randint(0, 5)
        group['release_frame'] = frame + delay
        for source_name, mesh in chunks:
            mesh.transform(Matrix.Translation(-pivot))
            part = link_mesh(f'{name} | {source_name}', mesh, collection, group)
            switch_visibility(part, frame, True)

        length = max(.10, extent.length)
        quickness = max(.72, min(1.62, .58 / length))
        fore = rng.uniform(-.24, .56) + .24 * (pivot.x - cut.x)
        across = (-1 if pivot.y < 0 else 1) * rng.uniform(.4, 1.15) - .24
        spread = Vec3(fore, across, rng.uniform(.10, .80)) * quickness
        spin = Vec3(*(rng.uniform(-3.7, 3.7) for _ in range(3))) * quickness
        body = Sphere(name, min(.22, max(.043, length * .20)), .05 + length * .23,
                      Vec3(*(origin + pivot)), spread, .24, .56, spin)
        yield body, group, corners

    for _, source in forward_meshes:
        bpy.data.meshes.remove(source)


def add_aircraft_debris(scene, carrier, fuselage, cache, release, size, nose_reach, seed):
    anchor = Vector((nose_reach, 0, 0))
    cut = anchor + (BASE_CUT - anchor) * size
    frame = release + 1
    scene.frame_set(frame)
    bpy.context.view_layer.update()
    collection, geometry_parts, rim_points = split_nose(carrier, fuselage, frame, cut)
    add_cutaway(carrier, collection, rim_points, frame, cut, size)
    pieces = list(make_pieces(carrier, collection, geometry_parts, frame, cut, size, seed))
    track = [next(item for item in sample['objects'] if item['id'] == 'carrier') for sample in cache['frames']]
    origin = Vec3(*track[release]['position'])
    initial_positions = {body.id: body.position for body, _, _ in pieces}

    setup = Path(__file__).resolve().parents[1] / 'scenes' / 'hangar_rigid_shot.json'
    world, fps, frame_count, substeps = load_scene(json.loads(setup.read_text(encoding='utf-8')))
    if (fps, frame_count) != (cache['fps'], len(cache['frames'])):
        raise ValueError('the aircraft breakup setup does not match the scene cache')
    world.spheres = ()
    dt = 1 / (fps * substeps)
    floor_z = cache['floor_z']
    rolling = exp(-2.25 * dt)
    resting = {body.id: 0 for body, _, _ in pieces}
    thin_axes = {}
    for body, _, corners in pieces:
        dimensions = [max(axis) - min(axis) for axis in zip(*corners)]
        axis = min(range(3), key=lambda index: dimensions[index])
        thin_axes[body.id] = Vector(tuple(float(i == axis) for i in range(3)))
    for number in range(frame, frame_count + 1):
        state = track[number - 1]
        shift = Vec3(*state['position']) - origin
        for body, obj, corners in pieces:
            launch = min(obj['release_frame'], frame_count)
            if number <= launch:
                body.position = initial_positions[body.id] + shift
            if number == launch:
                obj['release_frame'] = launch
                body.velocity = body.velocity + Vec3(*state['velocity'])
                world.spheres += (body,)
            orientation = body.orientation
            if number > launch and floor_z is not None and body.position.z <= floor_z + body.radius + .035:
                resting[body.id] += 1
                settled = min(1.0, max(0.0, (resting[body.id] - 4) / (fps * .8)))
                # Thin scenic skins ease onto their broad face once the proxy is resting.
                if settled:
                    orientation = rest_flat(orientation, thin_axes[body.id], settled)
            else:
                resting[body.id] = 0
            center = clear_backdrop_and_floor(body.position, orientation, corners, floor_z)
            obj.location = tuple(center)
            obj.rotation_quaternion = orientation
            obj.keyframe_insert(data_path='location', frame=number)
            obj.keyframe_insert(data_path='rotation_quaternion', frame=number)
        if number < frame_count:
            for _ in range(substeps):
                world.step(dt)
                if floor_z is not None:
                    for body in world.spheres:
                        if body.position.z <= floor_z + body.radius + .012:
                            v = body.velocity
                            body.velocity = Vec3(v.x * rolling, v.y * rolling, v.z)
                            body.angular_velocity = body.angular_velocity * rolling
    for _, obj, _ in pieces:
        for curve in obj.animation_data.action.fcurves:
            for key in curve.keyframe_points:
                key.interpolation = 'LINEAR'
    scene.timeline_markers.new('Nose breakaway', frame=frame)
    print(f'{len(pieces)} visual nose fragments released at frame {frame}')
    return frame
