"""San Francisco's estimated base year (pipeline/counties/sf/base_year.py), one synthetic history per
branch of the rule. A history is {roll_year: (land, imp, sale yyyymmdd)}."""
import unittest

from tests import _path  # noqa: F401
from counties.sf import base_year as by
from counties.sf.config import INFLATION

IMP = 300_000


def trended(start=500_000, first=2007, last=2026, skip=()):
    """Land on its Prop 13 trend from `first`, no sales."""
    return {y: (round(start * by.trend(first, y)), IMP, 0) for y in range(first, last + 1) if y not in skip}


def with_sale(h, date):
    """Record a sale dated yyyymmdd on every roll after its year (DataSF's current_sales_date)."""
    year = date // 10000
    return {y: (land, imp, date if y > year else sale) for y, (land, imp, sale) in h.items()}


def reassess(h, roll, factor):
    """Multiply land from `roll` on (a new base value that then trends)."""
    return {y: (round(land * factor) if y >= roll else land, imp, sale) for y, (land, imp, sale) in h.items()}


class Estimate(unittest.TestCase):
    def test_factors_cover_every_roll(self):
        self.assertEqual(sorted(INFLATION), list(range(by.FIRST + 1, by.LAST + 1)))

    def test_no_event_is_the_floor(self):
        est = by.estimate(trended())
        self.assertEqual((est.by, est.src, est.prop8), (None, "none", False))
        self.assertEqual(by.base_year(est), 2007)

    def test_jump_dated_by_its_sale(self):
        h = with_sale(reassess(trended(), 2016, 1.5), 20150601)
        est = by.estimate(h)
        self.assertEqual((est.by, est.src), (2015, "jump+sale"))
        self.assertTrue(by.market_reset(est, 1))
        self.assertFalse(by.market_reset(est, 0.5))  # a partial interest

    def test_jump_with_no_sale_is_roll_minus_one(self):
        est = by.estimate(reassess(trended(), 2018, 1.5))
        self.assertEqual((est.by, est.src), (2017, "jump"))
        self.assertTrue(by.market_reset(est, 1))

    def test_staged_jump_keeps_the_first_year(self):
        est = by.estimate(reassess(reassess(trended(), 2018, 1.3), 2019, 1.3))
        self.assertEqual((est.by, est.src), (2017, "jump+staged"))
        self.assertTrue(by.market_reset(est, 1))

    def test_reverted_jump_is_undone(self):
        h = reassess(trended(), 2018, 1.5)
        h = {y: (round(500_000 * by.trend(2007, y)) if y >= 2019 else v[0], IMP, 0) for y, v in h.items()}
        est = by.estimate(h)
        self.assertEqual((est.by, est.src), (None, "none+reverted"))
        self.assertFalse(by.market_reset(est, 1))
        self.assertEqual(by.base_year(est), 2007)

    def test_prop8_decline_and_recapture_are_not_events(self):
        h = reassess(trended(), 2010, 0.7)         # a Prop 8 cut
        h = reassess(h, 2014, 1.1 / 0.7)           # back up to just above the trended ceiling
        est = by.estimate(h)
        self.assertEqual((est.by, est.prop8), (None, True))

    def test_sale_below_the_ceiling(self):
        h = with_sale(reassess(trended(), 2023, 0.9), 20220815)
        est = by.estimate(h)
        self.assertEqual((est.by, est.src), (2022, "sale-down"))
        self.assertTrue(by.market_reset(est, 1))

    def test_new_parcel_number(self):
        est = by.estimate(trended(first=2012))
        self.assertEqual((est.by, est.src), (2011, "new"))
        self.assertFalse(by.market_reset(est, 1))

    def test_new_parcel_number_with_a_sale(self):
        est = by.estimate(with_sale(trended(first=2012), 20100301))
        self.assertEqual((est.by, est.src), (2010, "new+sale"))

    def test_sale_after_the_last_lien_date_is_ignored(self):
        # The FY2026-27 roll is valued at 1 Jan 2026 but lists sales recorded later in 2026.
        h = reassess(trended(), 2026, 1.5)
        h[2026] = (*h[2026][:2], 20260301)
        self.assertEqual(by.estimate(h)[:2], (2025, "jump"))
        h[2026] = (*h[2026][:2], 20250601)
        self.assertEqual(by.estimate(h)[:2], (2025, "jump+sale"))
        new = trended(first=2026)
        new[2026] = (*new[2026][:2], 20260301)
        self.assertEqual(by.estimate(new)[:2], (2025, "new"))

    def test_event_kind(self):
        self.assertEqual(by.event_kind("jump+staged+reverted"), "jump")
        self.assertEqual(by.event_kind("jump+sale"), "jump+sale")

    def test_first_valued(self):
        h = {y: ((0 if y < 2015 else round(400_000 * by.trend(2015, y))), 0, 0) for y in range(2007, 2027)}
        est = by.estimate(h)
        self.assertEqual((est.by, est.src), (2014, "valued"))

    def test_gap_year_compounds(self):
        est = by.estimate(trended(skip=(2011,)))   # the short 2011 roll
        self.assertEqual((est.by, est.src), (None, "none"))

    def test_gap_year_jump(self):
        est = by.estimate(reassess(trended(skip=(2011,)), 2012, 1.5))
        self.assertEqual(est.by, 2011)

    def test_floor_clamp(self):
        h = with_sale(reassess(trended(), 2008, 1.4), 20060301)
        est = by.estimate(h)
        self.assertEqual((est.by, est.src), (2006, "jump+sale"))
        self.assertEqual(by.base_year(est), 2007)

    def test_2026_rounding_inside_tolerance(self):
        h = trended()
        land, imp, sale = h[2026]
        h[2026] = (round(land * 1.0003), imp, sale)
        self.assertEqual(by.estimate(h).by, None)

    def test_market_reset_strips_every_suffix(self):
        for src, want in (("jump+sale+staged+reverted", True), ("jump+sale+reverted+staged", True),
                          ("sale-change", True), ("valued+sale", False), ("new", False), ("none", False)):
            with self.subTest(src=src):
                self.assertEqual(by.market_reset(by.Estimate(2020, src, False), 1), want)


if __name__ == "__main__":
    unittest.main()
