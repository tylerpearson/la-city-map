"""split_tiles: regional ancestor and tile bounds."""
import unittest

from tests import _path  # noqa: F401
import split_tiles


def tms(z, y):
    return (1 << z) - 1 - y


class RegionOf(unittest.TestCase):
    def test_region_zoom_maps_to_itself(self):
        z = split_tiles.REGION_ZOOM
        self.assertEqual(split_tiles.region_of(z, 351, tms(z, 817)), (351, 817))

    def test_z15_maps_to_region_ancestor(self):
        shift = 15 - split_tiles.REGION_ZOOM
        x, y = (351 << shift) + 3, (817 << shift) + (1 << shift) - 1
        self.assertEqual(split_tiles.region_of(15, x, tms(15, y)), (351, 817))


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
