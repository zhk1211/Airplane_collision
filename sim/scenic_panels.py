"""Shared visual geometry for the fictional stage panels."""

from itertools import product

from .rigid_body import Vec3


PANELS = {
    'panel_center': ((0.16, 0.60, 1.00), (-0.15, 0.0, 0.38), 0.60),
    'panel_near': ((0.15, 0.51, 0.69), (-0.10, 0.0, 0.27), 0.43),
    'panel_far': ((0.15, 0.47, 0.79), (-0.10, 0.0, 0.29), 0.48),
}
BACKDROP_FACE = 4.19


def rotated(quaternion, vector):
    w, x, y, z = quaternion
    axis = Vec3(x, y, z)
    tangent = axis.cross(vector) * 2.0
    return vector + tangent * w + axis.cross(tangent)


def clear_backdrop_and_floor(center, orientation, vertices, floor_z):
    corners = [rotated(orientation, Vec3(*vertex)) for vertex in vertices]
    top = center.z if floor_z is None else max(center.z, floor_z - min(corner.z for corner in corners))
    return Vec3(min(center.x, BACKDROP_FACE - max(corner.x for corner in corners)), center.y, top)


def panel_center(item, floor_z=0.0):
    size, offset, _ = PANELS[item['id']]
    orientation = item['rotation']
    center = Vec3(*item['position']) + rotated(orientation, Vec3(*offset))
    corners = product(*[(-n / 2, n / 2) for n in size])
    return clear_backdrop_and_floor(center, orientation, corners, floor_z)
