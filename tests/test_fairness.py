"""fairness: point-in-polygon and tract quintiles."""
import unittest

from tests import _path  # noqa: F401
import fairness

SQUARE = [[(0, 0), (10, 0), (10, 10), (0, 10)], [(4, 4), (6, 4), (6, 6), (4, 6)]]


class Inside(unittest.TestCase):
    def test_square_with_hole(self):
        self.assertTrue(fairness.inside((1, 1), SQUARE))
        self.assertFalse(fairness.inside((5, 5), SQUARE))
        self.assertFalse(fairness.inside((11, 5), SQUARE))


class Quintiles(unittest.TestCase):
    def test_too_few(self):
        self.assertEqual(fairness.quintiles([{"inc": i, "breaks": [1]} for i in range(4)], "inc"), [])

    def test_groups(self):
        rows = [{"inc": i, "breaks": [i * 10, i * 10 + 2]} for i in range(10, 0, -1)]
        out = fairness.quintiles(rows, "inc")
        self.assertEqual(len(out), 5)
        self.assertEqual([(g["from"], g["to"]) for g in out], [(1, 2), (3, 4), (5, 6), (7, 8), (9, 10)])
        self.assertEqual(out[0], {"from": 1, "to": 2, "tracts": 2, "houses": 4, "breakMed": 16})


if __name__ == "__main__":
    unittest.main()
