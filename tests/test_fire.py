"""fire: the band-indexed region test (shapes.Region) and the burned-lot rule."""
import json
import tempfile
import unittest
from pathlib import Path

from tests import _path  # noqa: F401
import fire
import shapes
from counties.la import adapter as la
from counties.la import fetch

# Two unit squares, side by side with a gap: (0..1, 0..1) and (2..3, 0..1).
TWO_PARTS = {"type": "MultiPolygon", "coordinates": [
    [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]],
    [[[2, 0], [3, 0], [3, 1], [2, 1], [2, 0]]],
]}


def row(**over):
    """An LA roll row as a RollRecord (through the LA adapter)."""
    r = dict.fromkeys(fetch.ROLL_FIELDS)
    r.update(UseType="SFR", Roll_ImpValue=0)
    r.update(over)
    return la.record(r, {"00004": 1.0})


INSIDE, OUTSIDE = (0.5, 0.5), (1.5, 0.5)


def perimeters():
    return fire.Perimeters([shapes.Region("Eaton", TWO_PARTS)])


class Contains(unittest.TestCase):
    def test_both_parts_of_a_multipolygon(self):
        p = shapes.Region("Eaton", TWO_PARTS)
        self.assertTrue(p.contains((0.5, 0.5)))
        self.assertTrue(p.contains((2.5, 0.5)))
        self.assertFalse(p.contains((1.5, 0.5)))  # between the parts, inside the bbox

    def test_point_on_a_band_boundary(self):
        p = shapes.Region("Eaton", TWO_PARTS)
        self.assertTrue(p.contains((0.5, 100 * shapes.BAND)))

    def test_outside_the_bbox(self):
        p = shapes.Region("Eaton", TWO_PARTS)
        self.assertFalse(p.contains((0.5, 1.5)))
        self.assertFalse(p.contains((-0.5, 0.5)))

    def test_hole(self):
        donut = {"type": "Polygon", "coordinates": [
            [[0, 0], [4, 0], [4, 4], [0, 4], [0, 0]], [[1, 1], [3, 1], [3, 3], [1, 3], [1, 1]]]}
        p = shapes.Region("Eaton", donut)
        self.assertTrue(p.contains((0.5, 2)))
        self.assertFalse(p.contains((2, 2)))


class Load(unittest.TestCase):
    def test_names_by_irwin_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fires.geojson"
            path.write_text(json.dumps({"features": [
                {"properties": {"IRWINID": "{A}"}, "geometry": TWO_PARTS}]}))
            self.assertEqual(fire.Perimeters.load(path, {"{A}": "Eaton"}).fire_at((0.5, 0.5)), "Eaton")
            with self.assertRaises(ValueError):
                fire.Perimeters.load(path, {"{A}": "Eaton", "{B}": "Palisades"})


class Burned(unittest.TestCase):
    def test_house_with_no_building_inside(self):
        self.assertEqual(fire.burned(row(), INSIDE, perimeters()), "Eaton")

    def test_improvement_cutoff(self):
        self.assertEqual(fire.burned(row(Roll_ImpValue=fire.BURNED_IMP - 1), INSIDE, perimeters()), "Eaton")
        self.assertIsNone(fire.burned(row(Roll_ImpValue=fire.BURNED_IMP), INSIDE, perimeters()))

    def test_every_residential_use(self):
        for use in ("SFR", "CND", "R-I"):
            with self.subTest(use=use):
                self.assertEqual(fire.burned(row(UseType=use, SQFTmain=0), INSIDE, perimeters()), "Eaton")

    def test_commercial_needs_building_area_on_record(self):
        self.assertEqual(fire.burned(row(UseType="C/I", SQFTmain=1200), INSIDE, perimeters()), "Eaton")
        self.assertIsNone(fire.burned(row(UseType="C/I", UseCode="2700", SQFTmain=0), INSIDE, perimeters()))
        self.assertIsNone(fire.burned(row(UseType="C/I", SQFTmain=None), INSIDE, perimeters()))

    def test_vacant_is_not_burned(self):
        self.assertIsNone(fire.burned(row(UseType="VAC"), INSIDE, perimeters()))

    def test_outside(self):
        self.assertIsNone(fire.burned(row(), OUTSIDE, perimeters()))


if __name__ == "__main__":
    unittest.main()
