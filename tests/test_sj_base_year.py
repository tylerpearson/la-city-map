"""San Joaquin's estimated base year (pipeline/counties/sj/base_year.py): a round base value floor-
trended to 2026, walked back. Synthetic values only."""
import math
import unittest

from tests import _path  # noqa: F401
from counties.sj import base_year as by


def trended(value, year, last=by.LAST):
    """A base value set in `year`, floor-trended roll by roll to `last` (the county's rule)."""
    for roll in range(year + 1, last + 1):
        value = math.floor(value * by.FACTORS[roll])
    return value


def pair(land, imp, year):
    return trended(land, year), trended(imp, year)


class Factors(unittest.TestCase):
    def test_every_roll_since_prop_13(self):
        self.assertEqual(sorted(by.FACTORS), list(range(by.FIRST + 1, by.LAST + 1)))

    def test_sf_table_agrees(self):
        from counties.sf.config import INFLATION
        self.assertEqual({y: f for y, f in by.FACTORS.items() if y in INFLATION}, INFLATION)


class Walk(unittest.TestCase):
    def test_back_inverts_the_trend(self):
        for value in (145_500, 339_500, 7, 1_234_567):
            for year in (2015, 2019, 2025):
                lo, hi = by.back(trended(value, year), year)
                self.assertLessEqual(lo, value)
                self.assertGreaterEqual(hi, value)

    def test_roundness(self):
        self.assertEqual(by.roundness((485_000, 485_000)), 1000)
        self.assertEqual(by.roundness((145_499, 145_500)), 100)
        self.assertEqual(by.roundness((145_501, 145_509)), 0)
        self.assertEqual(by.roundness((0, 0)), 10 ** 6)  # no improvements


def county(value, year):
    """A base value set in `year` carried to LAST the county's way: before EXACT_FROM by its index
    (base x INDEX[year], rounded) onto the EXACT_FROM roll, then floor-trended."""
    if year >= by.EXACT_FROM:
        return trended(value, year)
    return trended(math.floor(value * by.INDEX[year] / by._SCALE + 0.5), by.EXACT_FROM)


def county_pair(land, imp, year):
    return county(land, year), county(imp, year)


class Index(unittest.TestCase):
    def test_truncated_to_five_decimals_each_roll(self):
        self.assertEqual(by.INDEX[2016], 102_000)
        self.assertEqual(by.INDEX[2015], 101_525 * 102_000 // 100_000)  # 1.035555 -> 1.03555
        self.assertLess(by.INDEX[2010], round(math.prod(by.FACTORS[r] for r in range(2011, 2018)) * 1e5))

    def test_index_back_inverts_the_index(self):
        for value in (55_000, 168_000, 239_500):
            for year in (1996, 2009, 2010, 2015):
                lo, hi = by.index_back(by.back(county(value, year), by.EXACT_FROM), year)
                self.assertLessEqual(lo, value)
                self.assertGreaterEqual(hi, value)


class Estimate(unittest.TestCase):
    def test_exact_years(self):
        for year in range(by.EXACT_FROM, by.LAST + 1):
            land, imp = pair(145_500, 339_500, year)
            self.assertEqual(by.estimate(land, imp, "000"), by.Estimate(year, "exact"), year)

    def test_carry_moves_to_the_rounder_year(self):
        # 150,000 x 1.02 = 153,000: still a multiple of $100 a year later.
        land, imp = pair(150_000, 785_000, 2017)
        self.assertEqual(by.match_year(land, imp), 2017)

    def test_index_years(self):
        for year in range(by.INDEX_FROM, by.EXACT_FROM):
            land, imp = county_pair(127_500, 237_500, year)
            self.assertEqual(by.estimate(land, imp, "000"), by.Estimate(year, "index"), year)

    def test_carry_moves_back_past_the_exact_walk(self):
        # A 2016 price in multiples of $5,000 is still a multiple of $100 on the 2017 roll.
        land, imp = county_pair(120_000, 260_000, 2016)
        self.assertEqual(by.estimate(land, imp, "000"), by.Estimate(2016, "index"))
        # A 2017 price that only multiples of $100 is not moved.
        land, imp = pair(122_400, 265_300, 2017)
        self.assertEqual(by.estimate(land, imp, "000"), by.Estimate(2017, "exact"))

    def test_plain_product_is_not_the_rule(self):
        # A 2010 base carried by the untruncated product of the factors lands a few dollars above
        # the index's value on 2017, and doesn't walk back round.
        product = math.prod(by.FACTORS[r] for r in range(2011, by.EXACT_FROM + 1))
        land, imp = (trended(round(v * product), by.EXACT_FROM) for v in (56_000, 168_000))
        self.assertNotEqual(by.match_year(land, imp), 2010)
        self.assertEqual(by.match_year(*county_pair(56_000, 168_000, 2010)), 2010)

    def test_no_index_walk_once_a_value_left_the_rule(self):
        land, imp = county_pair(120_000, 260_000, 2011)
        k = next(k for k in range(1, 200) if by.back(land + k, by.EXACT_FROM) is None)
        self.assertIsNone(by.match_year(land + k, imp))
        self.assertEqual(by.estimate(land + k, imp, "000", built=1980), by.Estimate(None, "floor"))

    def test_walk_stops_at_index_from(self):
        land, imp = county_pair(40_000, 61_000, by.INDEX_FROM - 3)
        self.assertNotEqual(by.match_year(land, imp), by.INDEX_FROM - 3)
        self.assertEqual(by.match_year(land, imp, first=by.FIRST), by.INDEX_FROM - 3)

    def test_old_match_reads_the_floor(self):
        land, imp = county_pair(40_000, 61_000, 1999)
        est = by.estimate(land, imp, "000")
        self.assertEqual(est, by.Estimate(1999, "index"))
        self.assertEqual(by.base_year(est), by.FLOOR)

    def test_offset_moves_the_target(self):
        land, imp = county_pair(127_500, 237_500, 2012)
        self.assertNotEqual(by.match_year(land, imp, offset=37), 2012)
        land, imp = county_pair(127_537, 237_537, 2012)
        self.assertEqual(by.match_year(land, imp, offset=37), 2012)

    def test_prop8_under_a_conservation_contract(self):
        self.assertEqual(by.estimate(250_000, 480_000, "850"), by.Estimate(None, "prop8"))

    def test_prop8_has_no_year(self):
        est = by.estimate(250_000, 480_000, "800")
        self.assertEqual(est, by.Estimate(None, "prop8"))
        self.assertIsNone(by.base_year(est))
        self.assertFalse(by.market_reset(est))

    def test_unmatched_reads_the_floor_or_the_year_built(self):
        land, imp = 123_457, 312_389  # walks back to round numbers in no year
        self.assertIsNone(by.match_year(land, imp))
        self.assertEqual(by.estimate(land, imp, "000", built=1972), by.Estimate(None, "floor"))
        self.assertEqual(by.base_year(by.Estimate(None, "floor")), by.FLOOR)
        self.assertEqual(by.estimate(land, imp, "000", built=2019), by.Estimate(2019, "built"))
        self.assertFalse(by.market_reset(by.Estimate(2019, "built")))

    def test_match_before_the_year_built_is_dropped(self):
        land, imp = county_pair(120_500, 260_500, 2011)
        self.assertEqual(by.estimate(land, imp, "000", built=2020), by.Estimate(2020, "built"))
        self.assertEqual(by.estimate(land, imp, "000", built=2012).src, "index")  # a year early is allowed

    def test_lot_with_no_improvements_needs_round_thousands(self):
        self.assertEqual(by.match_year(trended(85_000, 2019), 0), 2019)
        self.assertNotEqual(by.match_year(trended(85_100, 2019), 0), 2019)  # $100 isn't enough alone

    def test_market_reset(self):
        self.assertTrue(by.market_reset(by.Estimate(2025, "exact")))
        self.assertTrue(by.market_reset(by.Estimate(2025, "exact"), built=2025))
        self.assertFalse(by.market_reset(by.Estimate(2026, "exact"), built=by.LAST))  # part built
        self.assertTrue(by.market_reset(by.Estimate(2011, "index")))
        self.assertFalse(by.market_reset(by.Estimate(None, "floor")))


class SaleRecords(unittest.TestCase):
    """2026 values of houses whose sale is on record (MLS and brokers' listings, checked 2026-12):
    the year read is the roll the price stands on unfactored, usually the sale year for a sale from
    January to June and the year after for one from July to December (base_year's module
    docstring)."""

    def test_first_half_sales(self):
        # June 2024, $607,500: x 1.02 on the 2025 roll and again on 2026.
        self.assertEqual(by.estimate(156_060, 475_983, "000", built=1999), by.Estimate(2024, "exact"))
        # June 2016, $365,000 = $127,500 + $237,500 (a $500 split).
        self.assertEqual(by.estimate(153_949, 286_769, "000", built=1994), by.Estimate(2016, "index"))
        # April 2010, $224,000 = $56,000 + $168,000, through the county's index.
        self.assertEqual(by.estimate(73_724, 221_181, "000", built=1996), by.Estimate(2010, "index"))

    def test_second_half_sales(self):
        # August 2025, $300,000: unfactored on the 2026 roll.
        self.assertEqual(by.estimate(90_000, 210_000, "000", built=1955), by.Estimate(2026, "exact"))
        # November 2011, $230,000: $57,000 + $173,000 on the 2012 roll.
        self.assertEqual(by.estimate(73_021, 221_636, "000", built=1978), by.Estimate(2012, "index"))


if __name__ == "__main__":
    unittest.main()
