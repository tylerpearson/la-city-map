"""shapes: the grid index over named regions."""
import unittest

from tests import _path  # noqa: F401
import shapes


def square(w, s, e, n):
    return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}


class RegionIndex(unittest.TestCase):
    def test_region_spanning_many_cells(self):
        index = shapes.RegionIndex([shapes.Region("Big", square(0, 0, 0.055, 0.035))], cell=0.01)
        for pt in ((0.001, 0.001), (0.027, 0.018), (0.054, 0.034)):
            with self.subTest(pt=pt):
                self.assertEqual(index.find(pt), "Big")
        self.assertIsNone(index.find((0.06, 0.01)))

    def test_point_near_a_cell_edge(self):
        index = shapes.RegionIndex([shapes.Region("West", square(0, 0, 0.01, 0.01)),
                                    shapes.Region("East", square(0.01, 0, 0.02, 0.01))], cell=0.01)
        self.assertEqual(index.find((0.009999, 0.005)), "West")
        self.assertEqual(index.find((0.010001, 0.005)), "East")

    def test_negative_coordinates(self):
        index = shapes.RegionIndex([shapes.Region("LA", square(-118.36, 33.98, -118.32, 34.01))])
        self.assertEqual(index.find((-118.34, 34.0)), "LA")
        self.assertIsNone(index.find((-118.30, 34.0)))

    def test_outside_every_region(self):
        index = shapes.RegionIndex([shapes.Region("A", square(0, 0, 1, 1))])
        self.assertIsNone(index.find((5, 5)))


if __name__ == "__main__":
    unittest.main()
