"""quality: houses whose estimate the roll can't support (placeholder value, size on record,
assessed below market when built). Cases follow the journalist review's examples, as synthetic
records."""
import unittest
from types import SimpleNamespace

from tests import _path  # noqa: F401
import quality
from counties.la.config import COUNTY as LA

ASSESSED = 887_511
RATIOS = {1975: 2.0, 2007: 1.0, 1990: 1.0}


def house(*, sqft=1500, comp_sqft=1500.0, comp_count=15, excess=1.0, by=1975, yb=1957, bd=3, ba=2,
          assessed=ASSESSED):
    """A comp-priced house whose estimate is `excess` times typical for its base year."""
    mkt = round(excess * RATIOS.get(by, 1.0) * assessed)
    props = {"kind": "h", "by": by, "yb": yb, "sqft": sqft, "bd": bd, "ba": ba, "tax": 1000,
             "tpsf": round(1000 / sqft, 2), "mkt": mkt, "mktTax": mkt // 100, "gap": mkt // 100 - 1000,
             "share": round(100 * 1000 / max(1, mkt // 100))}
    return SimpleNamespace(props=props, comp_sqft=comp_sqft, comp_count=comp_count, assessed=assessed,
                           held_year=by, pending=False)


def cohort(by):
    """Typical houses of base year `by`, so flag() finds the ratio RATIOS gives it."""
    return [house(by=by, yb=None) for _ in range(5)]


class YearRatios(unittest.TestCase):
    def test_median_per_year(self):
        houses = [house(by=1980, excess=e) for e in (1.0, 2.0, 4.0)] + [house(by=1990)]
        houses.append(house(by=1980, excess=100.0, assessed=10))  # a placeholder: not in the cohort
        ratios = quality.year_ratios(houses)
        self.assertAlmostEqual(ratios[1980], 2.0, places=4)
        self.assertAlmostEqual(ratios[1990], 1.0, places=4)

    def test_market_sales_set_recent_level(self):
        # Recent sales at market (their own estimate) outnumber the transfers priced from comps,
        # so a 2025 house is measured against market level, not the transfers'.
        sales = [house(by=2025, yb=None, excess=1.0, comp_sqft=None) for _ in range(5)]
        transfers = [house(by=2025, yb=None, excess=8.0) for _ in range(3)]
        self.assertAlmostEqual(quality.year_ratios(sales + transfers)[2025], 1.0, places=3)


class Assessed(unittest.TestCase):
    def test_placeholder_flagged(self):
        # Land $5 and improvements $5: tax $0 against a full estimate.
        p = house(assessed=10, by=2023, yb=2004)
        p.props.update(mkt=2_500_000, mktTax=25_000, gap=25_000, tax=0, tpsf=0.0)
        counts = quality.flag([p] + cohort(2023), LA)
        self.assertEqual(counts["assessed"], 1)
        self.assertEqual(p.props["nq"], "assessed")
        for key in ("mkt", "mktTax", "gap", "share"):
            self.assertNotIn(key, p.props)
        self.assertIn("tpsf", p.props)

    def test_at_floor_kept(self):
        self.assertIsNone(quality.reason(house(assessed=quality.ASSESSED_FLOOR), RATIOS, LA.year_floor))

    def test_market_sale_never_flagged(self):
        self.assertIsNone(quality.reason(house(assessed=10, comp_sqft=None), RATIOS, LA.year_floor))


class Comps(unittest.TestCase):
    def test_four_sales_flagged(self):
        self.assertEqual(quality.reason(house(comp_count=4), RATIOS, LA.year_floor), "comps")

    def test_five_sales_kept(self):
        self.assertIsNone(quality.reason(house(comp_count=5), RATIOS, LA.year_floor))

    def test_placeholder_wins(self):
        self.assertEqual(quality.reason(house(comp_count=4, assessed=10), RATIOS, LA.year_floor), "assessed")

    def test_no_sale_in_reach_flagged(self):
        p = house(comp_count=0, comp_sqft=None)
        for key in ("mkt", "mktTax", "gap", "share"):
            del p.props[key]
        counts = quality.flag([p] + cohort(1975), LA)
        self.assertEqual((counts["comps"], p.props["nq"]), (1, "comps"))

    def test_few_comps_counts_estimates_from_under_comps_k(self):
        houses = [house(comp_count=n) for n in (4, 5, 14, 15)] + [house(comp_count=None, comp_sqft=None)]
        quality.flag(houses + cohort(1975), LA)  # the 4 loses its estimate
        self.assertEqual(quality.few_comps(houses), 2)

    def test_flag_counts_comps(self):
        p = house(comp_count=4)
        counts = quality.flag([p] + cohort(1975), LA)
        self.assertEqual(counts["comps"], 1)
        self.assertEqual(p.props["nq"], "comps")
        for key in ("mkt", "mktTax", "gap", "share"):
            self.assertNotIn(key, p.props)
        self.assertIn("tpsf", p.props)


class Size(unittest.TestCase):
    def test_mistyped_size_flagged(self):
        # A 1957 house recorded at 78,280 sq ft, priced at $72M against $887,511 assessed.
        p = house(sqft=78_280, comp_sqft=1500.0, bd=3, ba=2)
        p.props.update(mkt=72_000_000, mktTax=720_000, gap=710_000)
        self.assertEqual(quality.reason(p, RATIOS, LA.year_floor), "size")
        counts = quality.flag([p] + cohort(1975), LA)
        self.assertEqual(counts["size"], 1)
        for key in ("mkt", "mktTax", "gap", "share", "tpsf"):
            self.assertNotIn(key, p.props)
        self.assertEqual(p.props["nq"], "size")

    def test_large_house_with_rooms_kept(self):
        p = house(sqft=12_000, comp_sqft=1500.0, excess=10.0, bd=6, ba=8)  # 857 sq ft per room
        self.assertIsNone(quality.reason(p, RATIOS, LA.year_floor))

    def test_supported_by_assessment_kept(self):
        self.assertIsNone(quality.reason(house(sqft=78_280, excess=4.9), RATIOS, LA.year_floor))

    def test_under_three_times_comps_kept(self):
        self.assertIsNone(quality.reason(house(sqft=4350, comp_sqft=1500.0, excess=40.0, bd=1, ba=1), RATIOS, LA.year_floor))

    def test_no_rooms_on_record_flagged(self):
        self.assertEqual(quality.reason(house(sqft=9000, excess=6.0, bd=None, ba=0), RATIOS, LA.year_floor), "size")

    def test_fraction_of_house_on_record_flagged(self):
        # 610 sq ft against comps of 2,197, assessed $27.23M, estimated at $1.09M: the size on
        # record is a guest house's.
        p = house(sqft=610, comp_sqft=2197.0, assessed=27_230_000)
        p.props.update(mkt=1_090_000, mktTax=12_900, gap=11_900)
        self.assertEqual(quality.reason(p, RATIOS, LA.year_floor), "size")
        quality.flag([p] + cohort(1975), LA)
        for key in ("mkt", "mktTax", "gap", "share", "tpsf"):
            self.assertNotIn(key, p.props)
        self.assertEqual(p.props["nq"], "size")

    def test_small_house_priced_near_its_assessment_kept(self):
        # Under half its comps' size, but its estimate is over half its assessed value.
        p = house(sqft=700, comp_sqft=2000.0)
        p.props["mkt"] = round(0.6 * ASSESSED)
        self.assertIsNone(quality.reason(p, RATIOS, LA.year_floor))

    def test_half_comps_size_or_more_kept(self):
        p = house(sqft=1000, comp_sqft=2000.0)
        p.props["mkt"] = round(0.3 * ASSESSED)
        self.assertIsNone(quality.reason(p, RATIOS, LA.year_floor))


class Built(unittest.TestCase):
    def test_price_restricted_new_house_flagged(self):
        # Built 2006, first assessed 2007 at a fraction of what its base year implies.
        p = house(by=2007, yb=2006, excess=7.6)
        counts = quality.flag([p] + cohort(2007), LA)
        self.assertEqual(counts["built"], 1)
        self.assertEqual(p.props["nq"], "built")
        for key in ("mkt", "mktTax", "gap", "share"):
            self.assertNotIn(key, p.props)
        self.assertIn("tpsf", p.props)

    def test_not_first_assessment_kept(self):
        self.assertIsNone(quality.reason(house(by=2007, yb=2004, excess=7.6), RATIOS, LA.year_floor))

    def test_1975_base_kept(self):
        self.assertIsNone(quality.reason(house(by=1975, yb=1974, excess=7.6), RATIOS, LA.year_floor))

    def test_below_cutoff_kept(self):
        self.assertIsNone(quality.reason(house(by=2007, yb=2006, excess=2.9), RATIOS, LA.year_floor))

    def test_base_year_before_built_kept(self):
        self.assertIsNone(quality.reason(house(by=2007, yb=2009, excess=7.6), RATIOS, LA.year_floor))

    def test_large_house_size_bias_kept(self):
        # 2.2 times its comps: the estimate runs about 1.41 times high, so 3.1 is about 2.2.
        self.assertIsNone(quality.reason(house(by=2007, yb=2006, sqft=3300, excess=3.1), RATIOS, LA.year_floor))
        self.assertEqual(quality.reason(house(by=2007, yb=2006, sqft=3300, excess=4.4), RATIOS, LA.year_floor), "built")

    def test_small_house_size_bias_flagged(self):
        # Half its comps' size: the estimate runs about 0.71 times low, so 2.5 is about 3.5.
        self.assertEqual(quality.reason(house(by=2007, yb=2006, sqft=750, excess=2.5), RATIOS, LA.year_floor), "built")

    def test_recent_new_house_against_market_level(self):
        # Built 2023, base year 2024, improvements a fraction of the house: measured against
        # the 2024 market sales (ratio 1), not the transfers priced from comps (ratio 8).
        sales = [house(by=2024, yb=None, excess=1.0, comp_sqft=None) for _ in range(5)]
        transfers = [house(by=2024, yb=None, excess=8.0) for _ in range(3)]
        p = house(by=2024, yb=2023, excess=5.0)
        counts = quality.flag(sales + transfers + [p], LA)
        self.assertEqual(p.props["nq"], "built")
        self.assertEqual(counts["built"], 1)


class NeverFlagged(unittest.TestCase):
    def test_market_sale(self):
        p = house(sqft=78_280, excess=40.0, comp_sqft=None)
        self.assertIsNone(quality.reason(p, RATIOS, LA.year_floor))

    def test_unknown_base_year(self):
        p = house(sqft=78_280, excess=40.0)
        p.props["by"] = p.held_year = None
        self.assertIsNone(quality.reason(p, RATIOS, LA.year_floor))
        self.assertEqual(quality.flag([p], LA), {})

    def test_unflagged_keeps_estimate(self):
        p = house()
        quality.flag([p] + cohort(1975), LA)
        self.assertNotIn("nq", p.props)
        for key in ("mkt", "mktTax", "gap", "share"):
            self.assertIn(key, p.props)


class Pending(unittest.TestCase):
    def test_pending_sale_loses_its_estimate(self):
        p = house()
        p.pending = True
        self.assertEqual(quality.flag([p], LA), {"pending": 1})
        self.assertEqual(p.props["nq"], "pending")
        self.assertNotIn("gap", p.props)


class HeldYear(unittest.TestCase):
    def test_rebuild_on_an_old_lot_is_measured_by_its_held_year(self):
        # Shown 2019 (the house), held 2007: measured against 2007's ratio, not 2019's sales.
        p = house(by=2019, yb=2019, excess=3.5)
        p.held_year = 2007
        ratios = {**RATIOS, 2019: 0.5}
        self.assertIsNone(quality.reason(p, ratios, LA.year_floor))


if __name__ == "__main__":
    unittest.main()
