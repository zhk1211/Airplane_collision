"""Bake a rigid-body JSON cache into a new Blender scene."""

import argparse
import json
from math import isfinite
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_graybox import aim, box, light, material
from render_graybox_preview import render_preview


COLORS = ((0.90, 0.32, 0.045, 1), (0.035, 0.58, 0.49, 1), (0.055, 0.27, 0.80, 1))


def validate_cache(data):
    if not isinstance(data, dict) or data.get('version') != 1:
        raise ValueError('expected a version 1 motion cache')
    fps = data['fps']
    if type(fps) is not int or fps < 1 or not data['frames']:
        raise ValueError('expected a positive fps and at least one frame')
    floor_z = data['floor_z']
    if floor_z is not None and not isfinite(floor_z):
        raise ValueError('floor height must be finite')
    ids = set()
    for body in data['bodies']:
        body_id = body['id']
        radius = body['radius']
        if not isinstance(body_id, str) or not body_id.strip() or body_id in ids:
            raise ValueError('body IDs must be non-empty and unique')
        if not isfinite(radius) or radius <= 0:
            raise ValueError(f'{body_id} has an invalid radius')
        ids.add(body_id)
    if not ids:
        raise ValueError('expected at least one body')
    for index, frame in enumerate(data['frames']):
        objects = frame['objects']
        if frame['frame'] != index or len(objects) != len(ids) or {item['id'] for item in objects} != ids:
            raise ValueError(f'frame {index} must include each body exactly once')
        for item in objects:
            position, rotation = item['position'], item['rotation']
            if len(position) != 3 or len(rotation) != 4 or not all(isfinite(v) for v in (*position, *rotation)):
                raise ValueError(f'frame {index} contains an invalid transform')
            if abs(sum(value * value for value in rotation) - 1) > 1e-4:
                raise ValueError(f'frame {index} contains a non-unit quaternion')


def striped_material(name, color):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = color
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    link = mat.node_tree.links.new
    shader = nodes.get('Principled BSDF')
    shader.inputs['Roughness'].default_value = 0.32
    coords = nodes.new('ShaderNodeTexCoord')
    axes = nodes.new('ShaderNodeSeparateXYZ')
    bands = nodes.new('ShaderNodeValToRGB')
    bands.color_ramp.interpolation = 'CONSTANT'
    bands.color_ramp.elements[0].color = color
    bands.color_ramp.elements[1].position = 0.54
    bands.color_ramp.elements[1].color = (0.91, 0.91, 0.91, 1)
    bands.color_ramp.elements.new(0.66).color = color
    link(coords.outputs['Generated'], axes.inputs[0])
    link(axes.outputs['Z'], bands.inputs[0])
    link(bands.outputs['Color'], shader.inputs['Base Color'])
    return mat


def make_spheres(cache):
    objects = {}
    for index, body in enumerate(cache['bodies']):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=40, ring_count=20, radius=body['radius'])
        obj = bpy.context.object
        body_id = body['id']
        obj.name = body_id
        obj.rotation_mode = 'QUATERNION'
        obj.data.materials.append(striped_material(body_id, COLORS[index % len(COLORS)]))
        for face in obj.data.polygons:
            face.use_smooth = True
        objects[body_id] = obj

    for frame in cache['frames']:
        for item in frame['objects']:
            obj = objects[item['id']]
            obj.location = item['position']
            obj.rotation_quaternion = item['rotation']
            obj.keyframe_insert(data_path='location', frame=frame['frame'] + 1)
            obj.keyframe_insert(data_path='rotation_quaternion', frame=frame['frame'] + 1)
    for obj in objects.values():
        for curve in obj.animation_data.action.fcurves:
            for keyframe in curve.keyframe_points:
                keyframe.interpolation = 'LINEAR'


def add_stage(scene, cache):
    points = [item['position'] for frame in cache['frames'] for item in frame['objects']]
    radii = max(body['radius'] for body in cache['bodies'])
    minimum = [min(point[axis] for point in points) - radii for axis in range(3)]
    maximum = [max(point[axis] for point in points) + radii for axis in range(3)]
    center = [(lo + hi) * 0.5 for lo, hi in zip(minimum, maximum)]
    width = max(4.0, *(hi - lo for lo, hi in zip(minimum, maximum)))
    floor_z = cache['floor_z']
    if floor_z is not None:
        floor = material('Stage floor', 0.28)
        box('Static floor', (center[0], center[1], floor_z - 0.05), (width * 4, width * 4, 0.1), floor, 0)

    bpy.ops.object.camera_add(location=(center[0] + 0.27 * width, center[1] - 1.54 * width,
                                         center[2] + 0.86 * width))
    scene.camera = bpy.context.object
    scene.camera.data.type = 'ORTHO'
    scene.camera.data.ortho_scale = width * 1.28
    aim(scene.camera, center)
    light('Key', (center[0] - 0.65 * width, center[1] - 0.7 * width, center[2] + width),
          72 * width * width, width * 0.7, center)
    light('Rim', (center[0] + 0.42 * width, center[1] + 0.55 * width, center[2] + 0.6 * width),
          42 * width * width, width * 0.6, center)
    scene.world = bpy.data.worlds.new('Studio background')
    scene.world.use_nodes = True
    scene.world.node_tree.nodes['Background'].inputs['Strength'].default_value = 0.35


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cache', type=Path)
    parser.add_argument('--output', type=Path, default=Path('cache/rigid_body_demo.blend'))
    parser.add_argument('--preview', type=Path, help='optional path for an MP4 preview')
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
    try:
        cache = json.loads(args.cache.read_text(encoding='utf-8'))
        validate_cache(cache)
    except (KeyError, TypeError, OSError, ValueError) as error:
        parser.error(f'invalid motion cache: {error}')

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    make_spheres(cache)
    add_stage(scene, cache)
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 16
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 960
    scene.render.resolution_y = 540
    scene.render.fps = cache['fps']
    scene.frame_start, scene.frame_end = 1, len(cache['frames'])
    scene.frame_set(scene.frame_start)
    scene.render.filepath = '//rigid_body_'
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == 'VIEW_3D':
                area.spaces.active.region_3d.view_perspective = 'CAMERA'
    bpy.ops.object.select_all(action='DESELECT')

    args.output.parent.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(args.output.resolve()), compress=True)
    if args.preview:
        render_preview(scene, args.preview.resolve())


if __name__ == '__main__':
    main()
