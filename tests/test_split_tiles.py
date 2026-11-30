"""split_tiles: regional ancestor and tile bounds."""
import unittest

from tests import _path  # noqa: F401
import split_tiles


def tms(z, y):
    return (1 << z) - 1 - y


class RegionOf(unittest.TestCase):
    def test_region_zoom_maps_to_itself(self):
        self.assertEqual(split_tiles.region_of(10, 175, tms(10, 408)), (175, 408))

    def test_z15_maps_to_z10_ancestor(self):
        x, y = 175 * 32 + 17, 408 * 32 + 31
        self.assertEqual(split_tiles.region_of(15, x, tms(15, y)), (175, 408))


class TileBounds(unittest.TestCase):
    def test_world(self):
        for got, want in zip(split_tiles.tile_bounds(0, 0, 0), [-180, -85.0511, 180, 85.0511]):
            self.assertAlmostEqual(got, want, places=4)

    def test_quadrant(self):
        w, s, e, n = split_tiles.tile_bounds(1, 1, 0)
        self.assertEqual((w, e), (0, 180))
        self.assertAlmostEqual(s, 0)
        self.assertAlmostEqual(n, 85.0511, places=4)


if __name__ == "__main__":
    unittest.main()
