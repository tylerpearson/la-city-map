"""San Francisco's estimated base year (pipeline/counties/sf/base_year.py), one synthetic history per
branch of the rule. A history is {roll_year: (land, imp, sale yyyymmdd)}."""
import unittest

from tests import _path  # noqa: F401
from counties.sf import base_year as by
import boe

IMP = 300_000


def trended(start=500_000, first=2007, last=2026, skip=()):
    """Land on its Prop 13 trend from `first`, no sales."""
    return {y: (round(start * boe.trend(first, y)), IMP, 0) for y in range(first, last + 1) if y not in skip}


def with_sale(h, date):
    """Record a sale dated yyyymmdd on every roll after its year (DataSF's current_sales_date)."""
    year = date // 10000
    return {y: (land, imp, date if y > year else sale) for y, (land, imp, sale) in h.items()}


def reassess(h, roll, factor):
    """Multiply land from `roll` on (a new base value that then trends)."""
    return {y: (round(land * factor) if y >= roll else land, imp, sale) for y, (land, imp, sale) in h.items()}


class Estimate(unittest.TestCase):
    def test_factors_cover_every_roll(self):
        self.assertLessEqual(set(range(by.FIRST + 1, by.LAST + 1)), set(boe.FACTORS))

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

    def test_jump_with_no_sale_is_its_roll(self):
        # A change of ownership before the 2018 lien date: July to December 2017 is base year 2018,
        # and a price that isn't round dates no earlier.
        est = by.estimate(reassess(trended(), 2018, 1.5))
        self.assertEqual((est.by, est.src, est.at), (2018, "jump", 2018))
        self.assertTrue(by.market_reset(est, 1))

    def test_july_to_december_sale_is_the_next_year(self):
        self.assertEqual(by.roll_year_of(20150630), 2015)
        self.assertEqual(by.roll_year_of(20150701), 2016)
        est = by.estimate(with_sale(reassess(trended(), 2016, 1.5), 20150901))
        self.assertEqual((est.by, est.src), (2016, "jump+sale"))

    def test_undated_jump_takes_its_price_age(self):
        # A $1,320,000 price set two fiscal years before the 2026 roll, enrolled late.
        h = trended()
        h[2026] = (round(1_320_000 * boe.trend(2024, 2026)) - IMP, IMP, 0)
        self.assertEqual(by.price_age(h, 2026), 2)
        self.assertEqual(by.estimate(h)[:2], (2024, "jump"))
        h[2026] = (1_320_000 - IMP, IMP, 0)  # this roll's own price
        self.assertEqual(by.estimate(h)[:2], (2026, "jump"))

    def test_staged_jump_keeps_the_first_year(self):
        est = by.estimate(reassess(reassess(trended(), 2018, 1.3), 2019, 1.3))
        self.assertEqual((est.by, est.src), (2018, "jump+staged"))
        self.assertTrue(by.market_reset(est, 1))

    def test_reverted_jump_is_undone(self):
        h = reassess(trended(), 2018, 1.5)
        h = {y: (round(500_000 * boe.trend(2007, y)) if y >= 2019 else v[0], IMP, 0) for y, v in h.items()}
        est = by.estimate(h)
        self.assertEqual((est.by, est.src), (None, "none+reverted"))
        self.assertFalse(by.market_reset(est, 1))
        self.assertEqual(by.base_year(est), 2007)

    def test_jump_back_on_an_earlier_trend_is_undone(self):
        # Land moves up off trend twice (2011, 2012), falls (2013), then is back on its 2010 trend.
        h = trended()
        h[2011] = (round(h[2011][0] * 1.035), IMP - 50_000, 0)
        h[2012] = (round(h[2012][0] * 1.09), IMP, 0)
        h[2013] = (round(h[2013][0] * 0.93), IMP, 0)
        est = by.estimate(h)
        self.assertEqual((est.by, est.at), (None, None))
        self.assertTrue(est.src.endswith("+reverted"))

    def test_a_prop8_value_is_no_base_to_revert_to(self):
        # A Prop 8 cut in 2010, partly recaptured in 2011; a 2011 sale enrolls in 2012 at a price that
        # happens to equal the 2010 Prop 8 value, trended. The sale stands.
        base = trended()
        h = reassess(base, 2010, 0.7)
        h[2011] = (round(base[2011][0] * 0.8), IMP, 0)
        for y in range(2012, 2027):
            h[y] = (round(h[2010][0] * boe.trend(2010, y)), IMP, 20110415)
        est = by.estimate(h)
        self.assertEqual((est.by, est.src, est.at), (2011, "sale-down", 2012))

    def test_prop8_decline_and_recapture_are_not_events(self):
        h = reassess(trended(), 2010, 0.7)         # a Prop 8 cut
        h = reassess(h, 2014, 1.1 / 0.7)           # back up to just above the trended ceiling
        est = by.estimate(h)
        self.assertEqual((est.by, est.prop8), (None, True))

    def test_recapture_stops_at_an_observed_base(self):
        # A 2015 sale enrolls and trends; a Prop 8 cut in 2020; in 2024 land and total rise 30% over
        # that base, trended: a new reassessment, not recapture.
        h = with_sale(reassess(trended(), 2015, 1.6), 20140415)
        h = reassess(h, 2020, 0.7)
        h = {y: (round(v[0] * 1.3 / 0.7) if y >= 2024 else v[0], round(v[1] * 1.3) if y >= 2024 else v[1], v[2])
             for y, v in h.items()}
        est = by.estimate(h)
        self.assertEqual((est.by, est.src, est.prop8), (2024, "jump", True))
        # Back to the base value, trended, it is recapture.
        h = with_sale(reassess(trended(), 2015, 1.6), 20140415)
        h = reassess(reassess(h, 2020, 0.7), 2024, 1 / 0.7)
        self.assertEqual(by.estimate(h)[:2], (2014, "jump+sale"))

    def test_sale_below_the_ceiling(self):
        h = with_sale(reassess(trended(), 2023, 0.9), 20220815)
        est = by.estimate(h)
        self.assertEqual((est.by, est.src), (2023, "sale-down"))
        self.assertTrue(by.market_reset(est, 1))

    def test_new_parcel_number(self):
        est = by.estimate(trended(first=2012))
        self.assertEqual((est.by, est.src), (2012, "new"))
        self.assertFalse(by.market_reset(est, 1))

    def test_new_parcel_number_with_a_sale(self):
        est = by.estimate(with_sale(trended(first=2012), 20100301))
        self.assertEqual((est.by, est.src), (2010, "new+sale"))

    def test_sale_after_the_last_lien_date_is_ignored(self):
        # The FY2026-27 roll is valued at 1 Jan 2026 but lists sales recorded later in 2026.
        h = reassess(trended(), 2026, 1.5)
        h[2026] = (*h[2026][:2], 20260301)
        self.assertEqual(by.estimate(h)[:3], (2026, "jump", False))
        self.assertEqual(by.estimate(h).pending, 0)
        h[2026] = (*h[2026][:2], 20250601)
        self.assertEqual(by.estimate(h)[:2], (2025, "jump+sale"))
        new = trended(first=2026)
        new[2026] = (*new[2026][:2], 20260301)
        self.assertEqual(by.estimate(new)[:2], (2026, "new"))

    def test_same_year_sale_only_for_a_staged_reassessment(self):
        # A jump on the 2020 roll with a sale dated 2020: it can't have set that roll's value unless
        # the next roll rises again (a reassessment staged over two rolls).
        h = reassess(trended(), 2020, 1.5)
        h = {y: (v[0], v[1], 20200310 if y >= 2021 else 0) for y, v in h.items()}
        self.assertEqual(by.estimate(h)[:2], (2020, "jump"))
        h = reassess(h, 2021, 1.2)
        self.assertEqual(by.estimate(h)[:2], (2020, "jump+sale+staged"))

    def test_the_sale_nearest_the_jump_wins(self):
        # A 2023 sale on the rolls before the 2025 jump, and a 2024 one recorded late (2026 roll).
        h = reassess(trended(), 2025, 1.5)
        h = {y: (v[0], v[1], 20230115 if 2023 < y < 2026 else (20240310 if y == 2026 else 0)) for y, v in h.items()}
        self.assertEqual(by.estimate(h)[:2], (2024, "jump+sale"))

    def test_sale_no_roll_has_reassessed_is_pending(self):
        h = with_sale(trended(), 20250821)
        h[2026] = (*h[2026][:2], 20250821)
        est = by.estimate(h)
        self.assertEqual((est.by, est.pending), (None, 20250821))
        self.assertEqual(by.base_year(est), 2007)
        self.assertEqual(by.base_year(est, owner_changed=True), 2026)
        # Reassessed on the roll after it: no longer pending.
        h = with_sale(reassess(trended(), 2025, 1.5), 20240610)
        self.assertEqual(by.estimate(h)[:2] + (by.estimate(h).pending,), (2024, "jump+sale", 0))

    def test_pending_sale_is_no_market_reset(self):
        est = by.Estimate(2024, "jump+sale", False, 20250301, 2024)
        self.assertFalse(by.market_reset(est, 1))

    def test_event_kind(self):
        self.assertEqual(by.event_kind("jump+staged+reverted"), "jump")
        self.assertEqual(by.event_kind("jump+sale"), "jump+sale")

    def test_first_valued(self):
        h = {y: ((0 if y < 2015 else round(400_000 * boe.trend(2015, y))), 0, 0) for y in range(2007, 2027)}
        est = by.estimate(h)
        self.assertEqual((est.by, est.src), (2015, "valued"))

    def test_gap_year_compounds(self):
        est = by.estimate(trended(skip=(2011,)))   # the short 2011 roll
        self.assertEqual((est.by, est.src), (None, "none"))

    def test_gap_year_jump(self):
        est = by.estimate(reassess(trended(skip=(2011,)), 2012, 1.5))
        self.assertEqual(est.by, 2012)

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
