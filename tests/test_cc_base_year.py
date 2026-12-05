"""Contra Costa's estimated base year (pipeline/counties/cc/base_year.py): the market curve, each
branch of the estimate and the local value level, on synthetic numbers."""
import math
import unittest

from tests import _path  # noqa: F401
from counties.cc import base_year as by
from counties.cc.deeds import Deed
from counties.cc.config import BUCKETS, COUNTY

# A market curve: rising to 1990, a dip, a 2005 peak, a 2011 trough, then up to today.
CURVE = {1975: math.log(0.12), 1985: math.log(0.39), 1990: math.log(0.57), 1996: math.log(0.41),
         2005: math.log(1.02), 2011: math.log(0.55), 2015: math.log(0.81), 2020: math.log(0.96),
         2024: math.log(1.11)}


class Config(unittest.TestCase):
    def test_floor_matches_the_region(self):
        self.assertEqual(COUNTY.year_floor, by.FLOOR)
        self.assertEqual(BUCKETS[0][2], by.FLOOR)
        self.assertTrue(COUNTY.base_year_estimated)
        self.assertEqual(COUNTY.roll_year, by.LAST)


class Curve(unittest.TestCase):
    def test_mode_ignores_the_low_tail(self):
        deeds = [(2020, 0.96)] * 60 + [(2020, 0.3)] * 25 + [(2020, 1.0)] * 10
        self.assertAlmostEqual(math.exp(by.market_curve(deeds)[2020]), 0.97, delta=0.08)

    def test_years_before_the_floor_pool_into_it(self):
        curve = by.market_curve([(1960, 0.1)] * 30 + [(1974, 0.14)] * 30)
        self.assertEqual(list(curve), [by.FLOOR])

    def test_deeds_after_the_last_full_year_make_no_point(self):
        self.assertEqual(list(by.market_curve([(by.LAST, 1.0)] * 60 + [(by.LAST + 1, 0.9)] * 60)), [by.LAST])

    def test_thin_years_and_blanks_are_left_out(self):
        self.assertEqual(by.market_curve([(2015, 0.8)] * (by.MIN_SALES - 1) + [(None, 1.0)] * 99 + [(2016, None)] * 99), {})


class Estimate(unittest.TestCase):
    def test_deed_that_fits_is_its_year(self):
        est = by.estimate(Deed(2015), 0.78, CURVE)
        self.assertEqual(est, by.Estimate(2015, "deed", 0.78))
        self.assertFalse(by.market_reset(est))  # no price to show it was a sale

    def test_only_a_priced_deed_is_a_sale_at_market(self):
        self.assertTrue(by.market_reset(by.estimate(Deed(2024, priced=True), 0.65, CURVE)))
        self.assertFalse(by.market_reset(by.estimate(Deed(2024, priced=False), 1.3, CURVE)))
        self.assertEqual(by.estimate(Deed(2024, priced=False), 1.3, CURVE).src, "deed")

    def test_unpriced_deed_under_market_in_a_screened_year_is_a_transfer(self):
        est = by.estimate(Deed(2024, priced=False), by.MARKET * 0.99, CURVE, screened={2024})
        self.assertEqual(est, by.Estimate(2015, "transfer", by.MARKET * 0.99, False))
        self.assertFalse(by.market_reset(est))
        # unscreened year, a priced deed, or a level at MARKET: still the deed
        self.assertEqual(by.estimate(Deed(2024, priced=False), 0.74, CURVE).src, "deed")
        self.assertEqual(by.estimate(Deed(2024, priced=True), 0.74, CURVE, screened={2024}).src, "deed")
        self.assertEqual(by.estimate(Deed(2024, priced=False), by.MARKET, CURVE, screened={2024}).src, "deed")
        self.assertEqual(by.estimate(Deed(2024), 0.74, CURVE, screened={2024}).src, "deed")  # can't be priced

    def test_round_value_is_a_decline_and_no_sale(self):
        est = by.estimate(Deed(2020, priced=False, decline=True), 0.9, CURVE, screened={2020})
        self.assertEqual(est, by.Estimate(2020, "decline", 0.9, False))
        self.assertFalse(by.market_reset(est))

    def test_deed_after_the_lien_date_without_its_price_has_no_year(self):
        # the roll still holds the previous owner's value, which the next roll likely replaces
        est = by.estimate(Deed(by.LAST, priced=False, after_lien=True), 0.96, CURVE, prices=(2020,))
        self.assertEqual(est, by.Estimate(None, "prior", 0.96, False))
        self.assertIsNone(by.base_year(est))
        self.assertFalse(by.market_reset(est))
        est = by.estimate(Deed(by.LAST + 1, priced=True, after_lien=True), 1.1, {**CURVE, by.LAST: math.log(1.1)})
        self.assertEqual((est.by, est.src), (by.LAST + 1, "deed"))
        self.assertFalse(by.market_reset(est))  # after the lien date: no comp

    def test_unpriced_deed_showing_one_earlier_price_is_that_sale(self):
        est = by.estimate(Deed(2020, priced=False), 0.9, CURVE, prices=(2006,))
        self.assertEqual(est, by.Estimate(2006, "earlier", 0.9, False))
        self.assertFalse(by.market_reset(est))
        # before the transfer screen, at any level
        self.assertEqual(by.estimate(Deed(2024, priced=False), 0.7, CURVE, screened={2024}, prices=(2011,)).src, "earlier")
        # several, or none at least EARLIER_GAP before the deed: still the deed
        self.assertEqual(by.estimate(Deed(2020, priced=False), 0.9, CURVE, prices=(2006, 2012)).src, "deed")
        self.assertEqual(by.estimate(Deed(2020, priced=False), 0.9, CURVE, prices=(2019,)).src, "deed")
        # a priced deed or one that can't be priced is not searched
        self.assertEqual(by.estimate(Deed(2020, priced=True), 0.9, CURVE, prices=(2006,)).src, "deed")
        self.assertEqual(by.estimate(Deed(2020), 0.9, CURVE, prices=(2006,)).src, "deed")

    def test_deed_failing_fit_with_its_whole_price_is_its_year_but_no_sale(self):
        est = by.estimate(Deed(2024, priced=True), 0.40, CURVE, prices=(2024,))
        self.assertEqual(est, by.Estimate(2024, "price", 0.40, True))
        self.assertFalse(by.market_reset(est))

    def test_value_showing_one_crash_era_price_is_dated_there(self):
        est = by.estimate(Deed(2024), 0.30, CURVE, prices=(2011,))
        self.assertEqual(est, by.Estimate(2011, "crash", 0.30))
        self.assertEqual(by.estimate(Deed(None), 0.30, CURVE, prices=(2011,)).src, "crash")
        # outside the trough, or with a second match, or before the house: the curve
        self.assertEqual(by.estimate(Deed(2024), 0.30, CURVE, prices=(2001,)), by.Estimate(1985, "value", 0.30))
        self.assertEqual(by.estimate(Deed(2024), 0.30, CURVE, prices=(2001, 2011)).src, "value")
        self.assertEqual(by.estimate(Deed(2024), 0.30, CURVE, built=2015, prices=(2011,)).src, "value")

    def test_level_as_near_a_crash_year_as_an_early_one_has_no_year(self):
        est = by.estimate(Deed(None), 0.56, CURVE)  # 1990 (0.57) and 2011 (0.55) alike
        self.assertEqual(est, by.Estimate(None, "unsure", 0.56))
        self.assertIsNone(by.base_year(est))
        self.assertEqual(by.estimate(Deed(None), 0.56, CURVE, built=1995).by, 2011)  # no early year to confuse
        self.assertEqual(by.estimate(Deed(2000), 0.56, CURVE).by, 1990)  # no crash year before the deed

    def test_fit_is_a_floor_not_a_window(self):
        self.assertEqual(by.estimate(Deed(2011), 2.0, CURVE).src, "deed")  # a remodel or a big lot: still its sale
        self.assertEqual(by.estimate(Deed(2011), 0.55 * by.FIT * 1.01, CURVE).src, "deed")
        self.assertEqual(by.estimate(Deed(2011), 0.55 * by.FIT * 0.99, CURVE).src, "value")

    def test_deed_far_below_its_year_is_dated_by_value_before_it(self):
        est = by.estimate(Deed(2024), 0.40, CURVE)
        self.assertEqual(est, by.Estimate(1996, "value", 0.40))
        self.assertFalse(by.market_reset(est))

    def test_value_year_never_reaches_the_deed_year(self):
        self.assertEqual(by.estimate(Deed(2024), 0.30, CURVE, built=None).by, 1985)
        est = by.estimate(Deed(1990), 0.12, CURVE)
        self.assertEqual(est, by.Estimate(1975, "value", 0.12))

    def test_year_built_bounds_the_value_year(self):
        self.assertEqual(by.estimate(Deed(2024), 0.40, CURVE, built=2000), by.Estimate(2011, "value", 0.40))
        self.assertEqual(by.estimate(Deed(2024), 0.10, CURVE, built=2012).by, 2015)  # nearest year from 2012

    def test_deed_in_the_year_built_is_new_construction(self):
        self.assertEqual(by.estimate(Deed(2020), 0.96, CURVE, built=2020), by.Estimate(2020, "new", 0.96))
        self.assertFalse(by.market_reset(by.estimate(Deed(2024), 0.7, CURVE, built=2024)))
        self.assertTrue(by.market_reset(by.estimate(Deed(2024), by.MARKET, CURVE, built=2024)))
        est = by.estimate(Deed(2020), 0.30, CURVE, built=2020)  # fails FIT: never a year before the house
        self.assertEqual(est, by.Estimate(2020, "built", 0.30))
        self.assertFalse(by.market_reset(est))
        self.assertEqual(by.estimate(Deed(2021), 0.30, CURVE, built=2020).by, 2020)  # the year after: still new

    def test_lot_deeded_before_the_house_keeps_its_year_for_the_land(self):
        est = by.estimate(Deed(2015), 1.11, CURVE, built=2024)
        self.assertEqual(est, by.Estimate(2015, "new", 1.11, imp_by=2024))
        self.assertEqual(by.imp_base_year(est), 2024)
        self.assertFalse(by.market_reset(est))  # the land's value is no 2024 price
        self.assertEqual(by.estimate(Deed(1968), 1.11, CURVE, built=2024), by.Estimate(by.FLOOR, "new", 1.11, imp_by=2024))
        self.assertEqual(by.estimate(Deed(2015), 0.30, CURVE, built=2024), by.Estimate(2024, "built", 0.30))
        self.assertEqual(by.estimate(Deed(1968), 0.30, CURVE, built=1990).by, 1990)  # land deeded before 1975

    def test_value_year_is_never_before_the_year_built(self):
        self.assertEqual(by.value_year(0.12, CURVE, 2023, 2021), 2021)  # no curve year in 2021-23
        self.assertEqual(by.value_year(0.12, CURVE, 2026, 1950), 1975)

    def test_old_deed_is_the_floor(self):
        self.assertEqual(by.estimate(Deed(1968), None, CURVE), by.Estimate(by.FLOOR, "old"))
        self.assertEqual(by.estimate(Deed(1968), 0.2, CURVE, built=1960), by.Estimate(by.FLOOR, "old", 0.2))
        self.assertEqual(by.base_year(by.Estimate(by.FLOOR, "old")), COUNTY.year_floor)

    def test_no_level_is_no_year(self):
        est = by.estimate(Deed(2015), None, CURVE)
        self.assertEqual(est, by.Estimate(None, "none"))
        self.assertIsNone(by.base_year(est))

    def test_no_deed_is_dated_by_value(self):
        self.assertEqual(by.estimate(Deed(None), 1.0, CURVE), by.Estimate(2005, "value", 1.0))

    def test_deed_year_off_the_curve_is_dated_by_value(self):
        self.assertEqual(by.estimate(Deed(2016), 0.81, CURVE), by.Estimate(2015, "value", 0.81))

    def test_tie_takes_the_later_year(self):
        self.assertEqual(by.value_year(math.sqrt(0.39 * 0.57), {1985: math.log(0.39), 1990: math.log(0.57)}, 2026), 1990)

    def test_no_curve_year_early_enough_is_the_floor(self):
        self.assertEqual(by.value_year(0.5, {2020: 0.0}, 2010), by.FLOOR)


class Screen(unittest.TestCase):
    def test_year_whose_low_deeds_rarely_show_a_price_is_screened(self):
        n = by.MIN_SCREEN
        low = [(2021, 0.6, i < n // 10) for i in range(n)]            # 10% priced under MARKET
        high = [(2021, 1.0, i < n * 6 // 10) for i in range(n)]       # 60% above
        flat = [(2010, 0.6, i % 2 == 0) for i in range(n)] + [(2010, 1.0, i % 2 == 0) for i in range(n)]
        got = by.screen(low + high + flat)
        self.assertTrue(got[2021]["screened"])
        self.assertEqual((got[2021]["underPricedPct"], got[2021]["abovePricedPct"]), (10.0, 60.0))
        self.assertFalse(got[2010]["screened"])  # as often priced either side: sales at low levels

    def test_few_deeds_are_never_screened(self):
        got = by.screen([(2021, 0.6, False)] * by.MIN_SCREEN + [(2021, 1.0, True)] * (by.MIN_SCREEN - 1))
        self.assertFalse(got[2021]["screened"])


class Level(unittest.TestCase):
    def test_level_is_ppsf_over_nearest_peers(self):
        sales = [(-122.0 + i * 0.0001, 37.9, 500.0) for i in range(20)] + [(-121.0, 37.9, 50.0)] * 20
        local = by.LocalLevel(sales, math.cos(math.radians(37.9)))
        self.assertAlmostEqual(local.level((-122.0, 37.9), 250.0), 0.5)

    def test_own_sale_is_skipped_and_too_few_peers_is_none(self):
        sales = [(-122.0, 37.9, 100.0)] + [(-122.0001, 37.9, 400.0)] * (by.MIN_PEERS - 1)
        local = by.LocalLevel(sales, 1.0)
        self.assertIsNone(local.level((-122.0, 37.9), 100.0, skip=sales[0]))
        self.assertAlmostEqual(local.level((-122.0, 37.9), 100.0), 100.0 / 400.0)


class AfterLien(unittest.TestCase):
    def test_a_priced_deed_after_the_lien_date_dates_the_house_but_is_no_comp(self):
        curve = {y: 0.0 for y in range(1976, by.LAST + 1)}
        est = by.estimate(Deed(by.LAST, True, after_lien=True), 1.0, curve)
        self.assertEqual((est.by, est.src, est.after_lien), (by.LAST, "deed", True))
        self.assertFalse(by.market_reset(est))
        self.assertTrue(by.market_reset(by.estimate(Deed(by.LAST, True), 1.0, curve)))


if __name__ == "__main__":
    unittest.main()
