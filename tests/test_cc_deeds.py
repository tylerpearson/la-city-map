"""Contra Costa's price test (pipeline/counties/cc/deeds.py): which inflation factors a sale carries
onto the roll, and whether a value shows the deed's price, on synthetic values."""
import math
import unittest

from tests import _path  # noqa: F401
from counties.cc import deeds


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
        f = deeds.factor((2023, 5, 1), 2026)[1]
        self.assertTrue(deeds.priced(round(812_000 * f), (2023, 5, 1), 2026))
        self.assertTrue(deeds.priced(round(812_000 * f) + 2, (2023, 5, 1), 2026))  # rounding per roll
        self.assertFalse(deeds.priced(round(812_000 * f) + 40, (2023, 5, 1), 2026))
        self.assertFalse(deeds.priced(812_000, (2023, 5, 1), 2026))

    def test_unfactored_sale_must_be_whole(self):
        self.assertTrue(deeds.priced(905_000, (2025, 10, 1), 2026))
        self.assertFalse(deeds.priced(905_003, (2025, 10, 1), 2026))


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

    def test_factor_table_has_every_roll_year(self):
        self.assertEqual(sorted(deeds.FACTORS), list(range(min(deeds.FACTORS), max(deeds.FACTORS) + 1)))
        self.assertTrue(all(0.99 < f <= 1.02 for f in deeds.FACTORS.values()))
        self.assertLess(abs(math.prod(deeds.FACTORS.values()) - 1.713), 0.001)


if __name__ == "__main__":
    unittest.main()
