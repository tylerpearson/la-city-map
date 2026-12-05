"""The statewide BOE inflation factor table (pipeline/boe.py) every county trends values by."""
import unittest

from tests import _path  # noqa: F401
import boe


class Table(unittest.TestCase):
    def test_every_roll_since_prop_13(self):
        self.assertEqual(sorted(boe.FACTORS), list(range(boe.PROP13_BASE + 1, boe.LAST + 1)))

    def test_factors_are_at_most_two_percent(self):
        self.assertTrue(all(0.99 < f <= 1.02 for f in boe.FACTORS.values()))

    def test_letter_values(self):
        # Letter to Assessors No. 2026/002: the years the CPI rose less than 2%.
        lower = {y: f for y, f in boe.FACTORS.items() if f != 1.02}
        self.assertEqual(lower, {1983: 1.01, 1995: 1.0119, 1996: 1.0111, 1999: 1.01853, 2004: 1.01867,
                                 2010: 0.99763, 2011: 1.00753, 2014: 1.00454, 2015: 1.01998,
                                 2016: 1.01525, 2021: 1.01036})


class Trend(unittest.TestCase):
    def test_growth(self):
        self.assertEqual(boe.growth(2027, 2026), 1)
        self.assertEqual(boe.growth(2026, 2026), 1.02)
        self.assertAlmostEqual(boe.growth(2010, 2011), 0.99763 * 1.00753)
        with self.assertRaises(KeyError):
            boe.growth(1970, 1980)

    def test_trend_and_back(self):
        self.assertAlmostEqual(boe.trend(500_000, 2024, 2026), 500_000 * 1.02 * 1.02)
        self.assertEqual(boe.trend(500_000, 2026, 2026), 500_000)
        self.assertAlmostEqual(boe.untrend(boe.trend(812_000, 2008, 2026), 2008, 2026), 812_000)


if __name__ == "__main__":
    unittest.main()
