import json
from math import dist
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from sim.rigid_body import Floor, Plane, Sphere, Vec3, World
from sim.run import simulate, write_cache


class RigidBodyTests(unittest.TestCase):
    def test_free_fall_converges_as_step_shrinks(self):
        errors = []
        for steps in (60, 120):
            sphere = Sphere('falling', 0.5, 1.0, Vec3(0, 0, 10))
            world = World([sphere], floor=None)
            for _ in range(steps):
                world.step(1.0 / steps)
            errors.append(abs(sphere.position.z - (10 - 0.5 * 9.81)))
            self.assertAlmostEqual(sphere.velocity.z, -9.81, places=10)
        self.assertLess(errors[1], 0.51 * errors[0])

    def test_elastic_collision_moves_both_bodies_and_conserves_momentum(self):
        a = Sphere('a', 0.5, 1, Vec3(-1.5), Vec3(3), restitution=1)
        b = Sphere('b', 0.5, 3, Vec3(0), restitution=1)
        world = World([a, b], gravity=Vec3(), floor=None)
        for _ in range(120):
            world.step(1 / 120)
        self.assertAlmostEqual(a.velocity.x, -1.5, places=9)
        self.assertAlmostEqual(b.velocity.x, 1.5, places=9)
        self.assertAlmostEqual(a.mass * a.velocity.x + b.mass * b.velocity.x, 3.0, places=9)
        self.assertAlmostEqual(a.mass * a.velocity.dot(a.velocity) + b.mass * b.velocity.dot(b.velocity), 9.0)

    def test_vertical_plane_reverses_motion_and_keeps_sphere_clear(self):
        sphere = Sphere('proxy', 0.5, 1, Vec3(1), Vec3(2), restitution=1)
        plane = Plane(Vec3(-1), -2, restitution=1)
        world = World([sphere], gravity=Vec3(), floor=None, planes=[plane])
        max_x = sphere.position.x
        for _ in range(120):
            world.step(1.0 / 120)
            max_x = max(max_x, sphere.position.x)
        self.assertLessEqual(max_x, 1.5001)
        self.assertAlmostEqual(sphere.velocity.x, -2.0, places=8)

    def test_hangar_shot_slows_carrier_and_moves_each_scenic_panel(self):
        repo = Path(__file__).resolve().parents[1]
        setup = json.loads((repo / 'scenes/hangar_rigid_shot.json').read_text(encoding='utf-8'))
        cache = simulate(setup)
        self.assertEqual((cache['fps'], len(cache['frames'])), (24, 145))
        frames = [{body['id']: body for body in frame['objects']} for frame in cache['frames']]
        radii = {body['id']: body['radius'] for body in cache['bodies']}
        self.assertLess(max(frame['carrier']['position'][0] for frame in frames) + radii['carrier'], 4.131)
        first_contact = next(i for i, frame in enumerate(frames)
                             if dist(frame['panel_center']['velocity'], (0, 0, 0)) > 0.1)
        self.assertLess(45, first_contact)
        self.assertLess(first_contact, 80)
        self.assertLess(frames[first_contact]['carrier']['velocity'][0], frames[0]['carrier']['velocity'][0])
        for name in ('panel_center', 'panel_near', 'panel_far'):
            self.assertGreater(dist(frames[0][name]['position'], frames[-1][name]['position']), 0.5)

    def test_inelastic_floor_contact_settles(self):
        sphere = Sphere('falling', 0.5, 1.0, Vec3(0, 0, 2), restitution=0)
        world = World([sphere], floor=Floor())
        for _ in range(360):
            world.step(1 / 120)
        self.assertAlmostEqual(sphere.position.z, sphere.radius, delta=0.0001)
        self.assertAlmostEqual(sphere.velocity.z, 0.0, places=8)

    def test_floor_friction_turns_sliding_into_roll(self):
        sphere = Sphere('roller', 0.5, 1.0, Vec3(0, 0, 0.5), Vec3(2), friction=0.8)
        world = World([sphere], floor=Floor(friction=0.8))
        for _ in range(120):
            world.step(1 / 120)
        self.assertLess(sphere.velocity.x, 2.0)
        self.assertGreater(sphere.angular_velocity.y, 0.0)
        self.assertAlmostEqual(sphere.velocity_at(Vec3(0, 0, -0.5)).x, 0.0, places=8)
        self.assertAlmostEqual(sum(value ** 2 for value in sphere.orientation), 1.0, places=10)

    def test_coincident_spheres_separate_with_finite_results(self):
        spheres = [Sphere(name, 0.5, 1.0, Vec3()) for name in ('a', 'b')]
        world = World(spheres, gravity=Vec3(), floor=None)
        for _ in range(4):
            world.step(1 / 120)
        separation = spheres[0].position - spheres[1].position
        self.assertGreater(separation.dot(separation), 0.999)
        self.assertEqual(spheres[0].velocity, Vec3())
        self.assertEqual(spheres[1].velocity, Vec3())

    def test_demo_cache_is_reproducible_and_frame_zero_is_the_initial_state(self):
        repo = Path(__file__).resolve().parents[1]
        data = json.loads((repo / 'scenes/rigid_body_demo.json').read_text(encoding='utf-8'))
        first = simulate(data)
        self.assertEqual(first, simulate(data))
        self.assertEqual([frame['frame'] for frame in first['frames']], list(range(97)))
        self.assertEqual(first['frames'][0]['objects'][0]['position'], data['bodies'][0]['position'])
        with TemporaryDirectory() as directory:
            target = Path(directory) / 'cache.json'
            write_cache(first, target)
            self.assertEqual(json.loads(target.read_text(encoding='utf-8')), first)
            with self.assertRaises(ValueError):
                write_cache({'invalid': float('nan')}, target)
            self.assertEqual(json.loads(target.read_text(encoding='utf-8')), first)


if __name__ == '__main__':
    unittest.main()
