"""Bake the staged hangar shot from the project's self-authored rigid-body cache."""

import argparse
import json
from math import sqrt
from pathlib import Path
import sys

import bpy
from mathutils import Quaternion

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path[:0] = [str(SCRIPT_DIR), str(SCRIPT_DIR.parent)]
from build_graybox import aim, box, material
from import_rigid_cache import validate_cache
from render_graybox_preview import render_preview
from sim.scenic_panels import PANELS, panel_center


CARRIER = 'carrier'
NOSE_REACH = 2.75  # Extent of the existing graybox mesh from its root.
DISPLAY_NOSE_AHEAD = 0.27


def stage_panels():
    for name in ('Prop panel', 'Prop case', 'Prop block'):
        bpy.data.objects.remove(bpy.data.objects[name], do_unlink=True)
    for obj in bpy.context.scene.objects:
        if obj.name.startswith(('Hangar', 'Door', 'Cladding seam', 'High window')):
            obj.location.x += 0.20

    stripe = material('Scenic panel marking', 0.22)
    objects = {}
    for name, (size, _, level) in PANELS.items():
        finish = material(name, level)
        panel = box(name, (0, 0, 0), size, finish, bevel=0.018)
        panel.rotation_mode = 'QUATERNION'
        thickness, width, height = size
        box(f'{name} band', (-thickness * 0.5 - 0.005, 0, height * 0.28),
            (0.015, width * 0.88, 0.055), stripe, bevel=0.003, parent=panel)
        objects[name] = panel
    return objects


def place_panel(panel, item, floor_z):
    panel.location = tuple(panel_center(item, floor_z))
    panel.rotation_quaternion = Quaternion(item['rotation'])


def bake_motion(scene, cache):
    aircraft = bpy.data.objects['Aircraft graybox']
    aircraft.animation_data_clear()
    panels = stage_panels()
    radii = {body['id']: body['radius'] for body in cache['bodies']}
    contact_frame = None
    for frame in cache['frames']:
        number = frame['frame'] + 1
        for item in frame['objects']:
            name = item['id']
            if name == CARRIER:
                x, y, z = item['position']
                aircraft.location = (x - NOSE_REACH + DISPLAY_NOSE_AHEAD, y, z - radii[CARRIER])
                aircraft.keyframe_insert(data_path='location', frame=number)
            else:
                panel = panels[name]
                place_panel(panel, item, cache['floor_z'])
                panel.keyframe_insert(data_path='location', frame=number)
                panel.keyframe_insert(data_path='rotation_quaternion', frame=number)
                if name == 'panel_center' and contact_frame is None:
                    if sqrt(sum(value * value for value in item['velocity'])) > 0.1:
                        contact_frame = number

    if contact_frame is None:
        raise ValueError('the center panel did not respond in this cache')
    for obj in (aircraft, *panels.values()):
        for curve in obj.animation_data.action.fcurves:
            for key in curve.keyframe_points:
                key.interpolation = 'LINEAR'
    scene.timeline_markers.clear()
    scene.timeline_markers.new('Approach', frame=1)
    scene.timeline_markers.new('First panel response', frame=contact_frame)
    scene.timeline_markers.new('Aftermath', frame=len(cache['frames']))
    print(f'First panel response at frame {contact_frame}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cache', type=Path)
    parser.add_argument('--output', default=Path('cache/hangar_rigid_shot.blend'), type=Path)
    parser.add_argument('--preview', type=Path)
    parser.add_argument('--fracture', type=Path, help='add the associated fracture cache and night treatment')
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
    cache = json.loads(args.cache.read_text(encoding='utf-8'))
    validate_cache(cache)
    data_ids = {body['id'] for body in cache['bodies']}
    if data_ids != {CARRIER, *PANELS}:
        parser.error('expected the carrier and three scenic panels from the hangar shot configuration')
    scene = bpy.context.scene
    if scene.camera is None or 'Aircraft graybox' not in bpy.data.objects:
        parser.error('load blender/graybox.blend before building this shot')
    bake_motion(scene, cache)

    scene.camera.data.type = 'PERSP'
    scene.camera.data.lens = 36
    scene.camera.location = (-5.7, -11.9, 1.70)
    aim(scene.camera, (-0.10, 0.22, 1.30))
    if args.fracture:
        from hangar_fracture import add_fractures, light_night
        fracture = json.loads(args.fracture.read_text(encoding='utf-8'))
        release = add_fractures(scene, fracture, cache)
        light_night(scene, cache, release)
        scene.camera.data.lens = 34
        scene.camera.location = (-4.4, -10.15, .70)
        aim(scene.camera, (0.42, 0.16, .93))
    scene.render.resolution_x = 960
    scene.render.resolution_y = 432
    scene.render.fps = cache['fps']
    scene.frame_start, scene.frame_end = 1, len(cache['frames'])
    scene.frame_set(scene.frame_start)
    scene.render.filepath = '//hangar_rigid_'
    args.output.parent.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(args.output.resolve()), compress=True)
    if args.preview:
        render_preview(scene, args.preview.resolve())


if __name__ == '__main__':
    main()
