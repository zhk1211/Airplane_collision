"""Pre-fracture decorative panels and simulate the released rigid pieces."""

import argparse
import json
from math import sqrt
from pathlib import Path
from random import Random

from .rigid_body import Sphere, Vec3, World
from .run import load_scene, write_cache
from .scenic_panels import PANELS, clear_backdrop_and_floor, panel_center, rotated


def clip_polygon(poly, nx, ny, limit):
    clipped = []
    start = poly[-1]
    distance = nx * start[0] + ny * start[1] - limit
    for end in poly:
        next_distance = nx * end[0] + ny * end[1] - limit
        if (distance <= 0) != (next_distance <= 0):
            t = distance / (distance - next_distance)
            clipped.append(tuple(a + t * (b - a) for a, b in zip(start, end)))
        if next_distance <= 0:
            clipped.append(end)
        start, distance = end, next_distance
    return clipped


def voronoi_cells(width, height, cols, rows, seed):
    rng = Random(seed)
    sites = [((col + rng.uniform(.15, .85)) * width / cols - width / 2,
              (row + rng.uniform(.15, .85)) * height / rows - height / 2)
             for row in range(rows) for col in range(cols)]
    rectangle = [(-width / 2, -height / 2), (width / 2, -height / 2),
                 (width / 2, height / 2), (-width / 2, height / 2)]
    cells = []
    for sy, sz in sites:
        cell = rectangle
        for ty, tz in sites:
            if (sy, sz) == (ty, tz):
                continue
            ny, nz = ty - sy, tz - sz
            boundary = (ty * ty + tz * tz - sy * sy - sz * sz) / 2
            cell = clip_polygon(cell, ny, nz, boundary)
        cells.append(cell)
    return cells


def area_centroid(polygon):
    edges = zip(polygon, polygon[1:] + polygon[:1])
    cross, center_y, center_z = 0.0, 0.0, 0.0
    for (ay, az), (by, bz) in edges:
        term = ay * bz - by * az
        cross += term
        center_y += (ay + by) * term
        center_z += (az + bz) * term
    return cross / 2, (center_y / (3 * cross), center_z / (3 * cross))


def make_pieces(source, parent, frame, floor_z, grid, rng):
    panel_id = source['id']
    (thickness, width, height), _, _ = PANELS[panel_id]
    q = tuple(source['rotation'])
    center = panel_center(source, floor_z)
    velocity = Vec3(*source['velocity'])
    omega = Vec3(*source['angular_velocity'])
    for index, cell in enumerate(voronoi_cells(width, height, *grid, rng.randrange(2**31))):
        area, (cy, cz) = area_centroid(cell)
        # Keep collision proxies within their tessellated faces at release.
        distances = [abs((ay - cy) * (bz - cz) - (az - cz) * (by - cy)) /
                     sqrt((by - ay)**2 + (bz - az)**2)
                     for (ay, az), (by, bz) in zip(cell, cell[1:] + cell[:1])]
        radius = min(thickness / 2, *distances) * .92
        vertices = [(x, .97 * (y - cy), .97 * (z - cz))
                    for x in (-thickness / 2, thickness / 2) for y, z in cell]
        arm = rotated(q, Vec3(0.0, cy, cz))
        position = center + arm
        spread = rotated(q, Vec3(rng.uniform(-.72, -.27), .80 * cy, .55 * cz))
        spin = Vec3(*(rng.uniform(-4.4, 4.4) for _ in range(3)))
        piece = Sphere(
            f'{panel_id}_{index:02d}', radius, parent.mass * area / (width * height), position,
            velocity + omega.cross(arm) + spread, 0.28, 0.52, omega + spin, q,
        )
        yield piece, {'id': piece.id, 'panel': panel_id, 'release': frame,
                      'vertices': vertices, 'transforms': []}


def simulate_fracture(shot, cache):
    world, fps, frame_count, substeps = load_scene(shot)
    if cache['fps'] != fps or len(cache['frames']) != frame_count:
        raise ValueError('the primary cache does not match the shot time range')
    floor_z = world.floor.height if world.floor else None
    physics = World([], world.gravity, floor=None, planes=world.planes)
    parents = {body.id: body for body in world.spheres}
    grids = {'panel_center': (4, 4), 'panel_near': (4, 3), 'panel_far': (4, 3)}
    releases = {}
    pieces = []
    rng = Random(146)
    dt = 1.0 / (fps * substeps)
    for index, frame in enumerate(cache['frames']):
        for source in frame['objects']:
            name = source['id']
            if name not in grids or name in releases:
                continue
            velocity = Vec3(*source['velocity'])
            if velocity.dot(velocity) <= .1 ** 2:
                continue
            releases[name] = index
            born = list(make_pieces(source, parents[name], index, floor_z, grids[name], rng))
            pieces.extend(born)
            physics.spheres += tuple(body for body, _ in born)

        for body, record in pieces:
            center = clear_backdrop_and_floor(body.position, body.orientation, record['vertices'], floor_z)
            record['transforms'].append([list(center), list(body.orientation)])
        if index < frame_count - 1:
            for _ in range(substeps):
                physics.step(dt)

    if set(releases) != set(grids):
        raise ValueError('the cache does not contain a release for each scenic panel')
    return {'version': 1, 'fps': fps, 'frames': frame_count, 'releases': releases,
            'pieces': [record for _, record in pieces]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('shot', type=Path)
    parser.add_argument('motion_cache', type=Path)
    parser.add_argument('--output', type=Path, default=Path('cache/hangar_fracture.json'))
    args = parser.parse_args()
    try:
        shot = json.loads(args.shot.read_text(encoding='utf-8'))
        motion = json.loads(args.motion_cache.read_text(encoding='utf-8'))
        cache = simulate_fracture(shot, motion)
        write_cache(cache, args.output)
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f'Cannot build fracture cache: {error}\n')
    print(f"Wrote {len(cache['pieces'])} fragments to {args.output}")


if __name__ == '__main__':
    main()
