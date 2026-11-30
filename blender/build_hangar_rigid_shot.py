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
from airliner_asset import attach_airliner
from build_graybox import aim, box, material
from import_rigid_cache import validate_cache
from render_graybox_preview import render_preview
from sim.scenic_panels import PANELS, panel_center


CARRIER = 'carrier'
NOSE_REACH = 2.75  # Extent of the existing graybox mesh from its root.
DISPLAY_NOSE_AHEAD = 0.27
GRAYBOX_LENGTH = 5.4
HERO_LENGTH = 7.0


def stage_panels(hero_layout):
    for name in ('Prop panel', 'Prop case', 'Prop block'):
        bpy.data.objects.remove(bpy.data.objects[name], do_unlink=True)
    for obj in list(bpy.context.scene.objects):
        if obj.name.startswith(('Hangar', 'Door', 'Cladding seam', 'High window')):
            if hero_layout:
                bpy.data.objects.remove(obj, do_unlink=True)
            else:
                obj.location.x += .20

    if hero_layout:
        for mark in bpy.context.scene.objects:
            if mark.name.startswith(('Apron dash', 'Apron edge stripe')):
                mark.location.z = -.009
                mark.scale.z = .09
        return {}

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


def bake_motion(scene, cache, hero_layout=False):
    aircraft = bpy.data.objects['Aircraft graybox']
    aircraft.animation_data_clear()
    panels = stage_panels(hero_layout)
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
                if name in panels:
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
    if not hero_layout:
        scene.timeline_markers.new('First panel response', frame=contact_frame)
        print(f'First panel response at frame {contact_frame}')
    scene.timeline_markers.new('Aftermath', frame=len(cache['frames']))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cache', type=Path)
    parser.add_argument('--output', default=Path('cache/hangar_rigid_shot.blend'), type=Path)
    parser.add_argument('--preview', type=Path)
    parser.add_argument('--debris-seed', type=int, default=51, help='repeatable nose-fragment layout')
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
    length = HERO_LENGTH if args.fracture else GRAYBOX_LENGTH
    bake_motion(scene, cache, hero_layout=bool(args.fracture))
    carrier = bpy.data.objects['Aircraft graybox']
    fuselage = attach_airliner(carrier, NOSE_REACH, length)

    scene.camera.data.type = 'PERSP'
    scene.camera.data.lens = 36
    scene.camera.location = (-5.7, -11.9, 1.70)
    aim(scene.camera, (-0.10, 0.22, 1.30))
    if args.fracture:
        from aircraft_debris import add_aircraft_debris
        from facade_fracture import add_facade_debris
        from hangar_fracture import fracture_start_frame, light_night
        from reference_layout import (adapt_airliner, lock_facade_camera, nose_tip_in_carrier_space,
                                      stage_foreground_approach, stage_reference_hangar)

        fracture = json.loads(args.fracture.read_text(encoding='utf-8'))
        contact = fracture_start_frame(fracture, cache)
        light_night(scene)
        adapt_airliner(carrier, fuselage)
        nose_tip = nose_tip_in_carrier_space(carrier, fuselage)
        panes, vertical, horizontal = stage_reference_hangar()
        last = len(cache['frames'])
        scene.frame_set(contact)
        nose_height = carrier.location.z + nose_tip.z
        col = 5
        row = min((r for c, r in panes if c == col),
                  key=lambda r: abs(panes[col, r].location.z - nose_height))
        target = panes[col, row]
        add_aircraft_debris(scene, carrier, fuselage, cache, min(contact + 1, last - 1),
                            length / GRAYBOX_LENGTH, NOSE_REACH, args.debris_seed)
        stage_foreground_approach(scene, carrier, nose_tip, target, contact)
        neighbor = row + 1 if (col, row + 1) in panes else row - 1
        add_facade_debris(
            scene, cache, contact,
            (target, panes[col - 1, row], panes[col, neighbor], panes[col - 1, neighbor]),
            (vertical[col, row], horizontal[col, max(row, neighbor)]),
        )
        lock_facade_camera(scene.camera)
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
