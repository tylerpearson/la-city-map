"""Sonoma's base-year estimate (pipeline/counties/son/base_year.py) on synthetic sales."""
import unittest
from datetime import date

from tests import _path  # noqa: F401
from counties.son import base_year as B



def sale(on, price, kind="FV", multi=False):
    return B.Sale(on, price, kind, multi)


def roll_value(price, base):
    return round(price * B.trend(base, 2026))


class BaseYear(unittest.TestCase):
    def test_trend(self):
        self.assertEqual(B.trend(2026, 2026), 1)
        self.assertAlmostEqual(B.trend(2024, 2026), 1.02 * 1.02)
        self.assertEqual(B.trend(1920, 2026), B.trend(1975, 2026))  # Prop 13's base

    def test_fit(self):
        v = roll_value(500_000, 2016)
        self.assertEqual(B.estimate([sale(date(2016, 3, 1), 500_000)], v * 0.4, v, 2026), B.Estimate(2016, "fit"))
        v = roll_value(500_000, 2016)  # a July 2015 sale is base year 2016
        self.assertEqual(B.estimate([sale(date(2015, 9, 1), 500_000)], v * 0.4, v, 2026).by, 2016)

    def test_prior_fits(self):
        v = roll_value(300_000, 2001)
        est = B.estimate([sale(date(2019, 2, 1), 90_000), sale(date(2001, 2, 1), 300_000)], v * 0.4, v, 2026)
        self.assertEqual(est, B.Estimate(2001, "fit-prior"))
        self.assertTrue(B.market_reset(est))

    def test_below_keeps_the_sale(self):
        v = roll_value(800_000, 2006) * 0.7  # a Prop 8 decline
        est = B.estimate([sale(date(2006, 2, 1), 800_000)], v * 0.4, v, 2026)
        self.assertEqual(est, B.Estimate(2006, "sale"))
        self.assertFalse(B.market_reset(est))

    def test_far_under_the_price_is_a_reset(self):
        t = roll_value(875_000, 2025)
        s = [sale(date(2025, 3, 1), 875_000)]
        self.assertEqual(B.estimate(s, t * 0.2, t * 0.5, 2026), B.Estimate(None, "reset"))
        self.assertEqual(B.estimate(s, t * 0.2, t * 0.7, 2026), B.Estimate(2025, "sale"))  # a modest drop
        self.assertEqual(B.estimate([sale(date(2025, 3, 1), 875_000, multi=True)], t * 0.2, t * 0.5, 2026).src,
                         "sale")
        t = roll_value(1_065_000, 2006)  # a sale before the downturn: values have long recovered past it
        s = [sale(date(2005, 9, 1), 1_065_000)]
        self.assertEqual(B.estimate(s, t * 0.02, t * 0.1, 2026), B.Estimate(None, "reset"))
        # A Prop 8 or calamity reduction on record keeps the sale's year.
        self.assertEqual(B.estimate(s, t * 0.2, t * 0.5, 2026, reduced=True), B.Estimate(2006, "sale"))

    def test_new_construction_keeps_the_sale(self):
        t = roll_value(200_000, 2010)  # a lot, then a house on it
        self.assertEqual(B.estimate([sale(date(2010, 2, 1), 200_000)], t * 0.9, t * 4, 2026), B.Estimate(2010, "sale"))

    def test_land_over_the_price_is_a_reset(self):
        t = roll_value(200_000, 1995)
        est = B.estimate([sale(date(1995, 2, 1), 200_000)], t * 1.5, t * 3, 2026)
        self.assertEqual(est, B.Estimate(None, "reset"))
        self.assertIsNone(B.base_year(est))

    def test_unpriced_transfer(self):
        t = roll_value(200_000, 2005)
        s = [sale(date(2005, 2, 1), 200_000)]
        later = B.Building(built=1970, effective=1980, doc=date(2019, 5, 1))
        self.assertEqual(B.estimate(s, t * 0.4, t * 1.3, 2026, later), B.Estimate(None, "reset"))
        for b in (later._replace(doc=None), later._replace(doc=date(2004, 1, 1)),  # no later document
                  later._replace(doc=date(2026, 2, 1)),                            # after the lien date
                  later._replace(built=2007),                                      # built after the sale
                  later._replace(effective=2012),                                  # renovated since
                  later._replace(built=None)):
            with self.subTest(b=b):
                self.assertEqual(B.estimate(s, t * 0.4, t * 1.3, 2026, b), B.Estimate(2005, "sale"))
        self.assertEqual(B.estimate(s, t * 0.4, t * 1.2, 2026, later), B.Estimate(2005, "sale"))  # a remodel
        self.assertEqual(B.estimate([sale(date(2005, 2, 1), 200_000, "LL")], t * 0.4, t * 1.3, 2026, later).src,
                         "sale")

    def test_less_liens_and_multi_never_fit_or_reset(self):
        t = roll_value(200_000, 1995)
        for s in (sale(date(1995, 2, 1), 200_000, "LL"), sale(date(1995, 2, 1), 200_000, multi=True)):
            self.assertEqual(B.estimate([s], t * 2, t, 2026), B.Estimate(1995, "sale"))

    def test_unpriced_transfer_with_no_priced_sale_is_a_reset(self):
        for kind, multi in (("FV", False), ("LL", False), ("FV", True)):
            with self.subTest(kind=kind, multi=multi):
                self.assertEqual(B.estimate([sale(date(2022, 8, 1), 0, kind, multi)], 100_000, 200_000, 2026),
                                 B.Estimate(None, "reset"))
        # After the lien date, it isn't on the roll: still the floor.
        self.assertEqual(B.estimate([sale(date(2026, 2, 1), 0)], 100_000, 200_000, 2026).src, "floor")

    def test_unpriced_transfer_after_the_last_sale(self):
        t = roll_value(300_000, 2003)
        s = [sale(date(2019, 2, 1), 0), sale(date(2003, 2, 1), 300_000)]
        self.assertEqual(B.estimate(s, t * 0.4, t * 2, 2026), B.Estimate(None, "reset"))
        self.assertEqual(B.estimate(s, t * 0.4, t * 0.95, 2026), B.Estimate(2003, "sale"))  # nothing revalued
        multi = [sale(date(2019, 2, 1), 0, multi=True), s[1]]
        self.assertEqual(B.estimate(multi, t * 0.4, t * 2, 2026), B.Estimate(2003, "sale"))
        before = [sale(date(2003, 2, 1), 300_000), sale(date(1999, 2, 1), 0)]
        self.assertEqual(B.estimate(before, t * 0.4, t * 1.1, 2026), B.Estimate(2003, "sale"))
        # A fit comes first: the transfer kept the base value.
        self.assertEqual(B.estimate(s, t * 0.4, t, 2026), B.Estimate(2003, "fit"))

    def test_floor_revalued(self):
        floor = B.Estimate(B.FLOOR, "floor")
        b = B.Building(built=1960, effective=1975, doc=date(2021, 5, 1))
        self.assertTrue(B.floor_revalued(floor, 0.9, b, 2026))
        for est, level, bb in ((floor, 0.7, b), (floor, None, b),
                               (B.Estimate(2001, "sale"), 0.9, b),
                               (floor, 0.9, b._replace(built=1995)),          # built since
                               (floor, 0.9, b._replace(effective=2005)),      # renovated since
                               (floor, 0.9, b._replace(doc=date(1987, 1, 1))),
                               (floor, 0.9, b._replace(doc=date(2026, 3, 1))),  # after the lien date
                               (floor, 0.9, b._replace(doc=None))):
            with self.subTest(est=est, level=level, b=bb):
                self.assertFalse(B.floor_revalued(est, level, bb, 2026))

    def test_floor(self):
        self.assertEqual(B.estimate([], 100_000, 200_000, 2026), B.Estimate(B.FLOOR, "floor"))
        self.assertEqual(B.base_year(B.Estimate(1990, "sale")), 1990)
        self.assertEqual(B.base_year(B.Estimate(1987, "sale")), B.FLOOR)

    def test_a_sale_after_the_lien_date_is_ignored(self):
        v = roll_value(400_000, 2012)
        est = B.estimate([sale(date(2026, 3, 1), 900_000), sale(date(2012, 3, 1), 400_000)], v * 0.4, v, 2026)
        self.assertEqual(est, B.Estimate(2012, "fit"))  # the last sale on the roll
        self.assertEqual(B.estimate([sale(date(2026, 3, 1), 900_000)], 1, 2, 2026).src, "floor")


if __name__ == "__main__":
    unittest.main()
