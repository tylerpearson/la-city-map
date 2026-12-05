"""summaries: base-year buckets, percentiles and bills by bucket."""
import unittest
from types import SimpleNamespace

from tests import _path  # noqa: F401
import summaries
from counties.la.config import COUNTY as LA

B = LA.buckets


def parcel(by, tax, kind="h", held_year=None, **props):
    """A Parcel-like record whose held year is its `by` unless given."""
    return SimpleNamespace(props={"kind": kind, "by": by, "tax": tax, **props},
                           held_year=by if held_year is None else held_year)


class Summaries(unittest.TestCase):
    def test_bucket_of(self):
        self.assertEqual(summaries.bucket_of(1975, B), 0)
        self.assertEqual(summaries.bucket_of(1900, B), 0)
        self.assertEqual(summaries.bucket_of(1976, B), 1)
        self.assertEqual(summaries.bucket_of(2025, B), 6)

    def test_percentile(self):
        self.assertIsNone(summaries.percentile([], 98))
        self.assertEqual(summaries.percentile([3, 1, 2], 50), 2)
        self.assertEqual(summaries.percentile(list(range(101)), 98), 98)

    def test_bill_by_bucket_skips_unknown_year(self):
        out = summaries.bill_by_bucket([parcel(1970, 1000), parcel(1972, 3000),
                                        parcel(None, 9999), parcel(2021, 8000)], B)
        self.assertEqual(out["count"], [2, 0, 0, 0, 0, 0, 1])
        self.assertEqual(out["median"], [2000, None, None, None, None, None, 8000])
        self.assertEqual(len(out["labels"]), len(out["ranges"]))


    def test_gap_totals_net_with_over(self):
        def p(gap, rate=0.01):
            return SimpleNamespace(props={"tax": 1000, "mktTax": 1000 + gap, "gap": gap, "mkt": 100000}, rate=rate)
        houses = [p(500), p(-200), p(-100), SimpleNamespace(props={"tax": 50})]
        out = summaries.gap_totals(houses)
        self.assertEqual(out["houses"], 3)
        self.assertEqual(out["gap"], 200)
        self.assertEqual(out["over"], {"houses": 2, "gap": -300})

    def test_breakdown_by_exemption(self):
        out = summaries.breakdown([{"gap": 100, "hox": 1}, {"gap": 50}, {"gap": 20}, {"tax": 9}])
        self.assertEqual(out, {"exemption": {"houses": 1, "gap": 100}, "noExemption": {"houses": 2, "gap": 70}})

    def test_by_kind_pre_year(self):
        parcels = [parcel(LA.pre_year - 1, 1), parcel(LA.pre_year, 2), parcel(1975, 3), parcel(2020, 4),
                   parcel(1970, 5, ex=True), parcel(1970, None, ex="may"), parcel(None, 6, kind="a")]
        self.assertEqual(summaries.by_kind(parcels, LA),
                         {"h": {"label": "Houses", "count": 4, "prePct": 50, "tax": 10},
                          "a": {"label": "Apartments", "count": 1, "prePct": None, "tax": 6}})

    def test_by_kind_counts_houses_with_no_year(self):
        # The same houses gap_totals draws from; the long-held share is over those with a year.
        parcels = [parcel(1975, 1), parcel(None, 2), parcel(2020, 3)]
        self.assertEqual(summaries.by_kind(parcels, LA)["h"], {"label": "Houses", "count": 3, "prePct": 50, "tax": 6})

    def test_buckets_and_pre_year_use_the_held_year(self):
        # Shown 2019 (the house), held since 2016 (land and house weighted by value).
        rebuilt = parcel(2019, 9000, held_year=2016)
        self.assertEqual(summaries.bill_by_bucket([rebuilt], B)["count"], [0, 0, 0, 0, 0, 1, 0])
        old_lot = parcel(1975, 4000, held_year=1992)
        self.assertEqual(summaries.by_kind([old_lot, parcel(1980, 1000)], LA)["h"]["prePct"], 50)


if __name__ == "__main__":
    unittest.main()
