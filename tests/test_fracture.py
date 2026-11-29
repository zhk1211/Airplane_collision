import json
from math import dist
from pathlib import Path
import unittest

from sim.fracture import area_centroid, simulate_fracture, voronoi_cells
from sim.run import simulate


class FractureTests(unittest.TestCase):
    def test_cells_cover_parent_without_losing_area(self):
        width, height = .60, 1.0
        cells = voronoi_cells(width, height, 4, 4, seed=12)
        self.assertEqual(len(cells), 16)
        self.assertEqual(cells, voronoi_cells(width, height, 4, 4, seed=12))
        areas = []
        for cell in cells:
            self.assertGreaterEqual(len(cell), 3)
            area, (y, z) = area_centroid(cell)
            self.assertGreater(area, 0)
            self.assertLess(abs(y), width / 2)
            self.assertLess(abs(z), height / 2)
            areas.append(area)
        self.assertAlmostEqual(sum(areas), width * height, places=10)

    def test_fragments_release_on_their_panels_first_motion(self):
        scene = Path(__file__).resolve().parents[1] / 'scenes/hangar_rigid_shot.json'
        setup = json.loads(scene.read_text(encoding='utf-8'))
        motion = simulate(setup)
        result = simulate_fracture(setup, motion)
        self.assertEqual(len(result['pieces']), 40)
        self.assertEqual(len({piece['id'] for piece in result['pieces']}), 40)
        for name, release in result['releases'].items():
            for index in (release - 1, release):
                body = next(item for item in motion['frames'][index]['objects'] if item['id'] == name)
                speed_squared = sum(value * value for value in body['velocity'])
                if index == release:
                    self.assertGreater(speed_squared, .1 ** 2)
                else:
                    self.assertLessEqual(speed_squared, .1 ** 2)
        for piece in result['pieces']:
            transforms = piece['transforms']
            self.assertEqual(len(transforms), result['frames'] - piece['release'])
            self.assertGreaterEqual(len(piece['vertices']), 6)
            self.assertGreater(dist(transforms[0][0], transforms[-1][0]), .1)
            self.assertAlmostEqual(sum(value * value for value in transforms[-1][1]), 1.0, places=8)


if __name__ == '__main__':
    unittest.main()
