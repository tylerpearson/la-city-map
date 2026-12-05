"""The helpers every county's validate.py shares (pipeline/validation.py)."""
import unittest

from tests import _path  # noqa: F401
import validation


class Helpers(unittest.TestCase):
    def test_pct(self):
        self.assertEqual(validation.pct(1, 3), 33.3)
        self.assertIsNone(validation.pct(1, 0))

    def test_deciles(self):
        self.assertIsNone(validation.deciles([1, 2, None]))
        self.assertEqual(len(validation.deciles(range(100))), 9)
        self.assertEqual(validation.deciles([0.123] * 10), [0.12] * 9)

    def test_non_market_ratios_with_no_sales(self):
        from counties.la.config import COUNTY
        got = validation.non_market_ratios([], COUNTY)
        self.assertEqual((got["candidates"], got["judged"], got["below"]), (0, 0, 0))
        self.assertEqual(len(got["histogram"]), 31)
        self.assertEqual(got["trough"], 0.5)


if __name__ == "__main__":
    unittest.main()
