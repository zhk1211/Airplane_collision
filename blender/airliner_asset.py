"""Fit the bundled visual airliner to the existing shot carrier."""

from math import pi
from pathlib import Path

import bpy
from mathutils import Matrix, Vector


ASSET = Path(__file__).resolve().parents[1] / 'assets' / 'aircraft' / 'twin-jet.glb'


def attach_airliner(carrier, nose_reach, length=5.4):
    old_parts = tuple(carrier.children_recursive)
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(ASSET))
    imported = set(bpy.data.objects) - before
    roots = [obj for obj in imported if obj.parent is None]
    if len(roots) != 1:
        raise RuntimeError('the bundled airliner must have one root object')
    model, = roots
    fuselage, = (obj for obj in imported if obj.type == 'MESH' and obj.name == 'fuselage')

    turn = Matrix.Rotation(pi / 2, 4, 'Z')
    points = [turn @ obj.matrix_world @ Vector(corner)
              for obj in imported if obj.type == 'MESH' for corner in obj.bound_box]
    rear = min(point.x for point in points)
    nose = max(point.x for point in points)
    ground = min(point.z for point in points)
    scale = length / (nose - rear)
    align = Matrix.Translation((nose_reach - nose * scale, 0, -ground * scale)) @ Matrix.Scale(scale, 4) @ turn
    matrix = model.matrix_world.copy()
    model.parent = carrier
    model.matrix_basis = align @ matrix
    model.name = 'Twin-Jet Airliner'
    for obj in old_parts:
        obj.hide_viewport = True
        obj.hide_render = True
    bpy.context.view_layer.update()
    print(f'Airliner asset fitted with {sum(len(o.data.polygons) for o in imported if o.type == "MESH")} faces')
    return fuselage
