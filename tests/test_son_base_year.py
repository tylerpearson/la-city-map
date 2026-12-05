"""Sonoma's base-year estimate (pipeline/counties/son/base_year.py) on synthetic sales."""
import unittest
from datetime import date

from tests import _path  # noqa: F401
from counties.son import base_year as B, config

F = config.INFLATION


def sale(on, price, kind="FV", multi=False):
    return B.Sale(on, price, kind, multi)


def roll_value(price, base):
    return round(price * B.trend(base, 2026, F))


class BaseYear(unittest.TestCase):
    def test_half_year(self):
        self.assertEqual(B.sale_base_year(date(2015, 6, 30)), 2015)
        self.assertEqual(B.sale_base_year(date(2015, 7, 1)), 2016)

    def test_trend(self):
        self.assertEqual(B.trend(2026, 2026, F), 1)
        self.assertAlmostEqual(B.trend(2024, 2026, F), 1.02 * 1.02)
        self.assertEqual(B.trend(1920, 2026, F), B.trend(1975, 2026, F))  # Prop 13's base

    def test_fit(self):
        v = roll_value(500_000, 2016)
        self.assertEqual(B.estimate([sale(date(2016, 3, 1), 500_000)], v * 0.4, v, 2026, F), B.Estimate(2016, "fit"))
        v = roll_value(500_000, 2016)  # a July 2015 sale is base year 2016
        self.assertEqual(B.estimate([sale(date(2015, 9, 1), 500_000)], v * 0.4, v, 2026, F).by, 2016)

    def test_prior_fits(self):
        v = roll_value(300_000, 2001)
        est = B.estimate([sale(date(2019, 2, 1), 90_000), sale(date(2001, 2, 1), 300_000)], v * 0.4, v, 2026, F)
        self.assertEqual(est, B.Estimate(2001, "fit-prior"))
        self.assertTrue(B.market_reset(est))

    def test_below_keeps_the_sale(self):
        v = roll_value(800_000, 2006) * 0.7  # a Prop 8 decline
        est = B.estimate([sale(date(2006, 2, 1), 800_000)], v * 0.4, v, 2026, F)
        self.assertEqual(est, B.Estimate(2006, "sale"))
        self.assertFalse(B.market_reset(est))

    def test_far_under_a_recent_price_is_a_reset(self):
        t = roll_value(875_000, 2025)
        s = [sale(date(2025, 3, 1), 875_000)]
        self.assertEqual(B.estimate(s, t * 0.2, t * 0.5, 2026, F), B.Estimate(None, "reset"))
        self.assertEqual(B.estimate(s, t * 0.2, t * 0.7, 2026, F), B.Estimate(2025, "sale"))  # a modest drop
        self.assertEqual(B.estimate([sale(date(2025, 3, 1), 875_000, multi=True)], t * 0.2, t * 0.5, 2026, F).src,
                         "sale")
        t = roll_value(800_000, 2012)  # a sale up to the end of the downturn
        self.assertEqual(B.estimate([sale(date(2012, 2, 1), 800_000)], t * 0.2, t * 0.5, 2026, F),
                         B.Estimate(2012, "sale"))
        t = roll_value(800_000, 2013)  # a July 2012 sale is base year 2013
        self.assertEqual(B.estimate([sale(date(2012, 7, 2), 800_000)], t * 0.2, t * 0.5, 2026, F).src, "reset")

    def test_new_construction_keeps_the_sale(self):
        t = roll_value(200_000, 2010)  # a lot, then a house on it
        self.assertEqual(B.estimate([sale(date(2010, 2, 1), 200_000)], t * 0.9, t * 4, 2026, F), B.Estimate(2010, "sale"))

    def test_land_over_the_price_is_a_reset(self):
        t = roll_value(200_000, 1995)
        est = B.estimate([sale(date(1995, 2, 1), 200_000)], t * 1.5, t * 3, 2026, F)
        self.assertEqual(est, B.Estimate(None, "reset"))
        self.assertIsNone(B.base_year(est))

    def test_unpriced_transfer(self):
        t = roll_value(200_000, 2005)
        s = [sale(date(2005, 2, 1), 200_000)]
        later = B.Building(built=1970, effective=1980, doc=date(2019, 5, 1))
        self.assertEqual(B.estimate(s, t * 0.4, t * 1.3, 2026, F, later), B.Estimate(None, "reset"))
        for b in (later._replace(doc=None), later._replace(doc=date(2004, 1, 1)),  # no later document
                  later._replace(doc=date(2026, 2, 1)),                            # after the lien date
                  later._replace(built=2007),                                      # built after the sale
                  later._replace(effective=2012),                                  # renovated since
                  later._replace(built=None)):
            with self.subTest(b=b):
                self.assertEqual(B.estimate(s, t * 0.4, t * 1.3, 2026, F, b), B.Estimate(2005, "sale"))
        self.assertEqual(B.estimate(s, t * 0.4, t * 1.2, 2026, F, later), B.Estimate(2005, "sale"))  # a remodel
        self.assertEqual(B.estimate([sale(date(2005, 2, 1), 200_000, "LL")], t * 0.4, t * 1.3, 2026, F, later).src,
                         "sale")

    def test_less_liens_and_multi_never_fit_or_reset(self):
        t = roll_value(200_000, 1995)
        for s in (sale(date(1995, 2, 1), 200_000, "LL"), sale(date(1995, 2, 1), 200_000, multi=True)):
            self.assertEqual(B.estimate([s], t * 2, t, 2026, F), B.Estimate(1995, "sale"))

    def test_floor(self):
        self.assertEqual(B.estimate([], 100_000, 200_000, 2026, F), B.Estimate(B.FLOOR, "floor"))
        self.assertEqual(B.base_year(B.Estimate(1990, "sale")), 1990)
        self.assertEqual(B.base_year(B.Estimate(1987, "sale")), B.FLOOR)

    def test_a_sale_after_the_lien_date_is_ignored(self):
        v = roll_value(400_000, 2012)
        est = B.estimate([sale(date(2026, 3, 1), 900_000), sale(date(2012, 3, 1), 400_000)], v * 0.4, v, 2026, F)
        self.assertEqual(est, B.Estimate(2012, "fit"))  # the last sale on the roll
        self.assertEqual(B.estimate([sale(date(2026, 3, 1), 900_000)], 1, 2, 2026, F).src, "floor")


if __name__ == "__main__":
    unittest.main()
