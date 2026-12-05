"""Contra Costa's price test (pipeline/counties/cc/deeds.py): which inflation factors a sale carries
onto the roll, and whether a value shows the deed's price, on synthetic values."""
import unittest

from tests import _path  # noqa: F401
import boe
from counties.cc import deeds


def on_roll(price, date):
    """A price set on `date` as the 2026 roll carries it: factored, and truncated a little each roll."""
    k, f = deeds.factor(date, 2026)
    return round(price * f - deeds.DRIFT * k)


class BaseYear(unittest.TestCase):
    def test_july_to_december_counts_toward_the_next_year(self):
        self.assertEqual(deeds.base_year((2025, 6, 30)), 2025)
        self.assertEqual(deeds.base_year((2025, 7, 1)), 2026)
        self.assertEqual(deeds.deed((2025, 10, 1), 905_000, 2026).year, 2026)
        self.assertEqual(deeds.deed((2025, 3, 1), 905_000, 2026).year, 2025)


class Factor(unittest.TestCase):
    def test_sale_carries_the_factors_from_two_rolls_after_its_fiscal_year(self):
        self.assertEqual(deeds.factor((2025, 8, 1), 2026), (0, 1))
        self.assertEqual(deeds.factor((2026, 3, 1), 2026), (0, 1))
        k, f = deeds.factor((2025, 3, 1), 2026)
        self.assertEqual((k, f), (1, 1.02))
        k, f = deeds.factor((2020, 9, 1), 2026)  # roll years 2022-2026: 2021's 1.036% left out
        self.assertEqual(k, 5)
        self.assertAlmostEqual(f, 1.02 ** 5)
        k, f = deeds.factor((2020, 3, 1), 2026)  # 2021-2026
        self.assertAlmostEqual(f, 1.01036 * 1.02 ** 5)

    def test_before_the_table_is_untestable(self):
        self.assertIsNone(deeds.factor((1994, 6, 30), 2026))
        self.assertIsNotNone(deeds.factor((1994, 7, 1), 2026))
        self.assertIsNone(deeds.priced(500_000, (1990, 1, 1), 2026))


class Priced(unittest.TestCase):
    def test_factored_whole_thousand_is_priced(self):
        value = on_roll(812_000, (2023, 5, 1))
        self.assertTrue(deeds.priced(value, (2023, 5, 1), 2026))
        self.assertTrue(deeds.priced(value - 4, (2023, 5, 1), 2026))  # truncated a little more
        self.assertFalse(deeds.priced(value + 40, (2023, 5, 1), 2026))
        self.assertFalse(deeds.priced(812_000, (2023, 5, 1), 2026))

    def test_window_follows_the_truncation_drift(self):
        date = (2009, 3, 1)  # 17 rolls on: the value sits about $13 under its factored price
        f = deeds.factor(date, 2026)[1]
        self.assertTrue(deeds.priced(on_roll(500_000, date), date, 2026))
        self.assertTrue(deeds.priced(round(500_000 * f - 18), date, 2026))
        self.assertFalse(deeds.priced(round(500_000 * f), date, 2026))  # above the drift: chance
        self.assertFalse(deeds.priced(round(500_000 * f - 30), date, 2026))

    def test_unfactored_sale_must_be_whole(self):
        self.assertTrue(deeds.priced(905_000, (2025, 10, 1), 2026))
        self.assertFalse(deeds.priced(905_003, (2025, 10, 1), 2026))


class PriceYears(unittest.TestCase):
    def test_years_whose_whole_5000_price_the_value_shows(self):
        value = on_roll(650_000, (2005, 9, 1))  # base year 2006
        self.assertIn(2006, deeds.price_years(value, 2026))
        self.assertNotIn(2006, deeds.price_years(value + 2_500, 2026))
        self.assertNotIn(2006, deeds.price_years(on_roll(651_000, (2005, 9, 1)), 2026))  # a whole thousand only
        self.assertEqual(deeds.price_years(0, 2026), ())


class Deed(unittest.TestCase):
    def test_round_value_a_roll_after_the_deed_is_a_decline(self):
        self.assertTrue(deeds.deed((2022, 3, 1), 750_000, 2026).decline)
        self.assertTrue(deeds.deed((1988, 3, 1), 750_000, 2026).decline)  # before the table: many rolls
        self.assertFalse(deeds.deed((2025, 10, 1), 750_000, 2026).decline)  # unfactored: its price
        self.assertTrue(deeds.deed((2025, 10, 1), 750_000, 2026).priced)

    def test_lien_date(self):
        self.assertFalse(deeds.deed((2025, 12, 31), 1, 2026).after_lien)
        self.assertTrue(deeds.deed((2026, 1, 1), 1, 2026).after_lien)

    def test_no_deed(self):
        self.assertEqual(deeds.deed(None, 500_000, 2026), deeds.Deed(None))

    def test_factors_cover_every_roll_the_test_reaches(self):
        self.assertLessEqual(set(range(deeds.FIRST_BASE + 1, 2027)), set(boe.FACTORS))
        self.assertLess(abs(boe.growth(deeds.FIRST_BASE + 1, 2026) - 1.713), 0.001)


if __name__ == "__main__":
    unittest.main()
