"""Run a JSON scene at a fixed step and write a Blender motion cache."""

import argparse
import json
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile

from .rigid_body import Floor, Plane, Sphere, Vec3, World


def number(value, label):
    if type(value) not in (int, float) or not isfinite(value):
        raise ValueError(f'{label} must be a finite number')
    return float(value)


def vector(values, label):
    if not isinstance(values, list) or len(values) != 3:
        raise ValueError(f'{label} must contain three numbers')
    return Vec3(*(number(value, label) for value in values))


def positive_integer(data, key):
    value = data[key]
    if type(value) is not int or value < 1:
        raise ValueError(f'{key} must be a positive integer')
    return value


def load_scene(data):
    if not isinstance(data, dict):
        raise ValueError('the scene must be a JSON object')
    fps = positive_integer(data, 'fps')
    frames = positive_integer(data, 'frames')
    substeps = positive_integer(data, 'substeps')
    gravity = vector(data.get('gravity', [0, 0, -9.81]), 'gravity')
    floor_data = data.get('floor', {})
    floor = None
    if floor_data is not None:
        if not isinstance(floor_data, dict):
            raise ValueError('floor must be an object or null')
        floor = Floor(number(floor_data.get('height', 0), 'floor height'),
                      number(floor_data.get('restitution', 0.4), 'floor restitution'),
                      number(floor_data.get('friction', 0.6), 'floor friction'))

    planes_data = data.get('planes', [])
    if not isinstance(planes_data, list):
        raise ValueError('planes must be an array')
    planes = []
    for plane in planes_data:
        if not isinstance(plane, dict):
            raise ValueError('each plane must be an object')
        planes.append(Plane(vector(plane['normal'], 'plane normal'),
                            number(plane['offset'], 'plane offset'),
                            number(plane.get('restitution', 0.4), 'plane restitution'),
                            number(plane.get('friction', 0.6), 'plane friction')))

    bodies = data['bodies']
    if not isinstance(bodies, list) or not bodies:
        raise ValueError('bodies must be a non-empty array')
    spheres = []
    ids = set()
    for body in bodies:
        if not isinstance(body, dict):
            raise ValueError('each body must be an object')
        body_id = body['id']
        if not isinstance(body_id, str) or not body_id.strip() or body_id in ids:
            raise ValueError('body IDs must be non-empty and unique')
        ids.add(body_id)
        spheres.append(Sphere(
            id=body_id,
            radius=number(body['radius'], f'{body_id} radius'),
            mass=number(body['mass'], f'{body_id} mass'),
            position=vector(body['position'], f'{body_id} position'),
            velocity=vector(body.get('velocity', [0, 0, 0]), f'{body_id} velocity'),
            angular_velocity=vector(body.get('angular_velocity', [0, 0, 0]), f'{body_id} angular velocity'),
            restitution=number(body.get('restitution', 0.5), f'{body_id} restitution'),
            friction=number(body.get('friction', 0.45), f'{body_id} friction'),
        ))
    return World(spheres, gravity, floor, planes), fps, frames, substeps


def simulate(data):
    world, fps, frames, substeps = load_scene(data)
    dt = 1.0 / (fps * substeps)
    samples = []
    for frame in range(frames):
        samples.append({'frame': frame, 'objects': [
            {'id': body.id, 'position': list(body.position), 'rotation': list(body.orientation),
             'velocity': list(body.velocity), 'angular_velocity': list(body.angular_velocity)}
            for body in world.spheres]})
        if frame < frames - 1:
            for _ in range(substeps):
                world.step(dt)

    return {'version': 1, 'fps': fps, 'floor_z': world.floor.height if world.floor else None,
            'bodies': [{'id': body.id, 'radius': body.radius} for body in world.spheres], 'frames': samples}


def write_cache(cache, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False)
    temporary = Path(handle.name)
    try:
        with handle:
            json.dump(cache, handle, allow_nan=False, separators=(',', ':'))
            handle.write('\n')
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scene', type=Path, help='JSON scene configuration')
    parser.add_argument('--output', type=Path, default=Path('cache/rigid_body_demo.json'), help='motion cache')
    args = parser.parse_args()
    try:
        data = json.loads(args.scene.read_text(encoding='utf-8'))
        cache = simulate(data)
        write_cache(cache, args.output)
    except (KeyError, OSError, ValueError, OverflowError) as error:
        parser.exit(1, f'Cannot generate the rigid-body cache: {error}\n')
    print(f"Saved {len(cache['frames'])} frames at {cache['fps']} fps to {args.output}")


if __name__ == '__main__':
    main()
