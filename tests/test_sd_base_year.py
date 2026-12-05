"""San Diego's estimated base year (pipeline/counties/sd/base_year.py): document dates, the market
curve, each branch of the estimate and the local value level, on synthetic numbers."""
import math
import unittest
import unittest.mock

from tests import _path  # noqa: F401
import boe
from counties.sd import base_year as by
from counties.sd.config import COUNTY

# A market curve: flat to the floor, a 2005 peak, a dip, then up to today.
CURVE = {2000: math.log(0.35), 2005: math.log(0.85), 2010: math.log(0.55), 2015: math.log(0.7),
         2020: math.log(0.85), 2024: math.log(1.15), 2025: math.log(1.15)}


class DocYear(unittest.TestCase):
    def test_century(self):
        self.assertEqual([by.doc_year(t) for t in ("072020", "011599", "123126", "010127")], [2020, 1999, 2026, 1927])

    def test_month(self):
        self.assertEqual(by.doc_date("072020"), by.DocDate(2020, 7))

    def test_blank(self):
        self.assertEqual([by.doc_year(t) for t in ("000000", "", None, "  ", "12345")], [None] * 5)


class ShownYear(unittest.TestCase):
    def test_deed_year_follows_the_roll(self):
        est = by.Estimate(2020, "doc")
        self.assertEqual(by.shown_year(est, by.DocDate(2020, 6), ODD), 2020)
        self.assertEqual(by.shown_year(est, by.DocDate(2020, 7), ODD), 2021)  # July to December: the next
        self.assertEqual(by.shown_year(by.Estimate(2020, "priced"), by.DocDate(2020, 12), ODD), 2021)

    def test_trail_reads_its_chain(self):
        # First factored at the next lien date: base year 2010; one later: 2011.
        self.assertEqual(by.shown_year(by.Estimate(2010, "trail"), by.DocDate(2024, 3), trended(430_000, 2010)), 2010)
        self.assertEqual(by.shown_year(by.Estimate(2010, "trail"), None, trended(430_000, 2010, skip=1)), 2011)

    def test_value_year_and_floor(self):
        self.assertEqual(by.shown_year(by.Estimate(2012, "value"), by.DocDate(2024, 9), ODD), 2012)
        self.assertEqual(by.shown_year(by.Estimate(by.FLOOR, "doc"), by.DocDate(by.FLOOR, 3), ODD), by.FLOOR)


class Curve(unittest.TestCase):
    def test_mode_ignores_the_low_tail(self):
        sales = [(2020, 0.85)] * 60 + [(2020, 0.3)] * 20 + [(2020, 0.9)] * 10
        curve = by.market_curve(sales)
        self.assertAlmostEqual(math.exp(curve[2020]), 0.85, delta=0.08)

    def test_old_years_pool_into_the_floor(self):
        curve = by.market_curve([(1990, 0.3)] * 30 + [(1998, 0.4)] * 30 + [(2026, 1.0)] * 99)
        self.assertEqual(list(curve), [2000])  # 2026 is after LAST; one pooled year

    def test_thin_years_are_left_out(self):
        self.assertEqual(by.market_curve([(2015, 0.7)] * (by.MIN_SALES - 1)), {})


def trended(price, year, skip=0):
    """A price paid in `year` as the layer carries it: each lien date's factor, truncated."""
    value = price
    for lien in range(year + 1 + skip, by.ROLL_LIEN + 1):
        value = math.floor(value * boe.FACTORS[lien])
    return value


PRICE = trended(812_000, 2024)  # a 2024 sale's price after two lien dates
ODD = 812_437


class Priced(unittest.TestCase):
    def test_round_price_along_the_chain(self):
        for price, year in ((812_000, 2024), (1_250_000, 2025), (845_000, 2020), (430_000, 2010), (655_000, 2014)):
            for skip in (0, 1):
                self.assertTrue(by.priced(trended(price, year, skip), year), (price, year, skip))

    def test_untruncated_and_flat_two_percent(self):
        self.assertTrue(by.priced(812_000 * 1.02 ** 2, 2024))
        self.assertTrue(by.priced(812_000, 2025))  # enrolled after the lien date
        # A 2014 sale carried at a flat 2% misses the 2014-16 and 2021 factors.
        self.assertFalse(by.priced(round(655_000 * 1.02 ** 12), 2014))

    def test_odd_values_and_wrong_years(self):
        for value in (ODD, 828_255, 433_871):
            self.assertFalse(by.priced(value, 2024), value)
        self.assertFalse(by.priced(trended(845_000, 2020), 2018))
        self.assertFalse(by.priced(trended(845_000, 2005), 2005))  # not a priced year
        self.assertFalse(by.priced(0, 2024))

    def test_factors_cover_the_chain(self):
        self.assertLessEqual(set(range(by.FLOOR + 1, by.ROLL_LIEN + 1)), set(boe.FACTORS))
        self.assertEqual(by.chain(2025), [(2025, 1, 1.02), (2026, 0, 1.0)])


class Estimate(unittest.TestCase):
    def test_sale_that_fits_is_its_year(self):
        est = by.estimate(2005, "1", 0.9, CURVE, ODD, CURVE)
        self.assertEqual(est, by.Estimate(2005, "doc"))
        self.assertTrue(by.market_reset(est, 1, ODD, "1"))   # no price test before PRICED_YEARS
        self.assertTrue(by.market_reset(est, 5, ODD, "1"))   # joint tenants: the whole parcel
        self.assertFalse(by.market_reset(est, 2, ODD, "1"))  # multiple interests
        self.assertFalse(by.market_reset(est, 1, ODD, by.FORECLOSURE))  # dated, but not at market

    def test_sale_fit_by_era(self):
        self.assertEqual([by.sale_fit(y) for y in (2001, 2007, 2008, 2013, 2020, 2023, 2024, 2025)],
                         [0.85, 0.85, 0.85, 0.95, 1.2, 1.2, 1.05, 1.05])
        level = 0.7 * 1.0  # 1.0 of the 2015 curve
        self.assertEqual(by.estimate(2015, "1", level, CURVE, ODD, CURVE).src, "doc")
        self.assertEqual(by.estimate(2015, "1", 0.7 * 0.9, CURVE, ODD, CURVE).src, "value")  # under 0.95, unpriced
        self.assertEqual(by.estimate(2015, "1", 0.7 * 0.6, CURVE, trended(500_000, 2015), CURVE), by.Estimate(2015, "doc"))

    def test_deed_below_sale_fit_is_a_transfer(self):
        # 0.4 of 0.55 sits nearer the floor's level than the year's: an old base carried over.
        self.assertEqual(by.estimate(2010, "1", 0.42, CURVE, ODD, CURVE).src, "value")
        self.assertEqual(by.estimate(2005, "1", 0.6, CURVE, ODD, CURVE).src, "value")

    def test_recent_deed_priced_or_at_market(self):
        self.assertEqual(by.estimate(2024, "1", 0.75, CURVE, PRICE, CURVE), by.Estimate(2024, "doc"))  # priced, >= FIT
        self.assertEqual(by.estimate(2024, "1", 0.75, CURVE, ODD, CURVE).src, "value")               # neither test
        est = by.estimate(2024, "1", 1.3, CURVE, ODD, CURVE)  # at market but no price: a year, not a comp
        self.assertEqual(est, by.Estimate(2024, "doc"))
        self.assertFalse(by.market_reset(est, 1, ODD, "1"))
        self.assertTrue(by.market_reset(by.estimate(2024, "1", 1.3, CURVE, PRICE, CURVE), 1, PRICE, "1"))

    def test_sale_far_below_its_year_is_dated_by_value(self):
        est = by.estimate(2024, "1", 0.37, CURVE, PRICE, CURVE)
        self.assertEqual(est, by.Estimate(2000, "value"))
        self.assertFalse(by.market_reset(est, 1, PRICE, "1"))

    def test_quitclaim_is_before_the_document_unless_priced_that_year(self):
        est = by.estimate(2024, "2", 1.15, CURVE, ODD, CURVE)
        self.assertEqual(est.src, "value")
        self.assertLessEqual(est.by, 2024)  # the base came before the document: at most its roll year
        # Priced for its own year: a buyer added a spouse or a trust soon after buying.
        est = by.estimate(2024, "2", 1.15, CURVE, PRICE, CURVE)
        self.assertEqual(est, by.Estimate(2024, "priced"))
        self.assertFalse(by.market_reset(est, 1, PRICE, "2"))  # a sale, but not on a deed: no comp
        self.assertEqual([by.transfer_fit(y) for y in (2008, 2019, 2020, 2024)], [0.85, 0.85, 0.75, 0.65])
        # Priced but under TRANSFER_FIT: an older base carried over, as when unpriced.
        self.assertEqual(by.estimate(2024, "2", 0.7, CURVE, PRICE, CURVE), by.Estimate(2015, "value"))  # 0.61 of 2024

    def test_old_document_is_the_floor(self):
        self.assertEqual(by.estimate(1987, "2", None, CURVE, ODD, CURVE), by.Estimate(by.FLOOR, "old"))
        self.assertEqual(by.shown_year(by.Estimate(by.FLOOR, "old"), by.DocDate(1987, 3), ODD), COUNTY.year_floor)

    def test_document_after_the_lien_date_is_only_a_bound(self):
        est = by.estimate(2026, "1", 1.15, CURVE, ODD, CURVE)
        self.assertEqual(est, by.Estimate(2025, "value"))

    def test_sale_recorded_after_the_lien_date_already_enrolled(self):
        est = by.estimate(2026, "1", 1.15, CURVE, 1_400_000, CURVE)  # a round price, no factor
        self.assertEqual(est, by.Estimate(by.RECORDED, "doc"))
        self.assertEqual(by.shown_year(est, by.DocDate(2026, 3), 1_400_000), 2026)
        self.assertEqual(by.shown_year(est, by.DocDate(2026, 8), 1_400_000), 2027)  # July on: the next
        self.assertFalse(by.market_reset(est, 1, 1_400_000, "1"))  # after the lien date: no comp
        # Not a sale deed: a 2025 sale enrolled unfactored, then a transfer: its trail, capped.
        self.assertEqual(by.estimate(2026, "2", 1.15, CURVE, 1_400_000, CURVE), by.Estimate(by.LAST, "trail"))
        self.assertFalse(by.market_reset(by.estimate(2026, "2", 1.15, CURVE, 1_401_000, CURVE), 1, 1_401_000, "2"))
        # Far under the market: not a sale at market.
        self.assertNotEqual(by.estimate(2026, "1", 0.5, CURVE, 400_000, CURVE).by, by.RECORDED)


class Trail(unittest.TestCase):
    # A 2010 sale at $430,000, then a quitclaim in 2024: the value still carries the 2010 price.
    TRAILED = trended(430_000, 2010)

    def test_price_trail_dates_a_later_transfer(self):
        est = by.estimate(2024, "2", 0.55, CURVE, self.TRAILED, CURVE)
        self.assertEqual(est, by.Estimate(2010, "trail"))
        self.assertFalse(by.market_reset(est, 1, self.TRAILED, "2"))  # a year, never a comp

    def test_trail_needs_the_rounder_price_and_the_level(self):
        odd = trended(431_000, 2010)  # a $1,000 price: priced, but no trail
        self.assertTrue(by.priced(odd, 2010))
        self.assertIsNone(by.trail(odd, 0.55, CURVE, 2023))
        self.assertIsNone(by.trail(self.TRAILED, 0.55 * 1.5, CURVE, 2023))  # 0.41 in log off 2010's curve

    def test_adjacent_years_are_one_run_read_as_its_latest(self):
        # Paid in 2010 and first factored in 2012 is the same value as paid in 2011.
        value = trended(430_000, 2010, skip=1)
        curve = {**CURVE, 2011: math.log(0.55)}
        self.assertTrue(by.priced(value, 2010) and by.priced(value, 2011))
        self.assertEqual(by.trail(value, 0.55, curve, 2023), 2011)

    def test_two_runs_are_no_trail(self):
        curve = {2010: math.log(0.55), 2014: math.log(0.55)}
        with unittest.mock.patch.object(by, "priced", lambda v, y, unit=by.PRICE_UNIT: y in (2010, 2014)):
            self.assertIsNone(by.trail(1, 0.55, curve, 2023))

    def test_unpriced_sale_deed_on_an_earlier_price(self):
        # A 2015 grant deed at market level but carrying the 2010 price: a trust or a spouse added.
        curve = {**CURVE, 2015: math.log(0.5)}
        self.assertEqual(by.estimate(2015, "1", 0.55, curve, self.TRAILED, CURVE), by.Estimate(2010, "trail"))
        # Priced for its own year: the deed is the sale.
        value = trended(500_000, 2015)
        self.assertEqual(by.estimate(2015, "1", 0.55, curve, value, CURVE), by.Estimate(2015, "doc"))

    def test_no_level_no_year(self):
        self.assertEqual(by.estimate(2015, "1", None, CURVE, ODD, CURVE), by.Estimate(None, "none"))
        self.assertIsNone(by.shown_year(by.Estimate(None, "none"), by.DocDate(2015, 3), ODD))

    def test_value_year_prefers_the_later_of_equals(self):
        self.assertEqual(by.value_year(0.85, CURVE, 2025), 2020)
        self.assertEqual(by.value_year(0.85, CURVE, 2019), 2005)

    def test_config_matches_the_floor(self):
        self.assertEqual(COUNTY.year_floor, by.FLOOR)
        self.assertEqual(COUNTY.pre_year, by.FLOOR + 1)
        self.assertTrue(COUNTY.base_year_estimated)


class LocalLevel(unittest.TestCase):
    def test_ratio_to_the_median_of_nearest_sales(self):
        sales = [(-117.1 + i * 1e-4, 32.7, 500.0 + i) for i in range(20)]
        local = by.LocalLevel(sales, math.cos(math.radians(32.9)))
        self.assertAlmostEqual(local.level((-117.1, 32.7), 253.5), 0.5)  # nearest 15: median 507

    def test_too_few_sales(self):
        local = by.LocalLevel([(-117.1, 32.7, 500.0)] * (by.MIN_PEERS - 1), 0.84)
        self.assertIsNone(local.level((-117.1, 32.7), 300))

    def test_skips_itself(self):
        own = (-117.1, 32.7, 9_999.0)
        sales = [own] + [(-117.1, 32.7 + i * 1e-4, 400.0) for i in range(15)]
        self.assertAlmostEqual(by.LocalLevel(sales, 0.84).level(own[:2], 400, skip=own), 1.0)


if __name__ == "__main__":
    unittest.main()
