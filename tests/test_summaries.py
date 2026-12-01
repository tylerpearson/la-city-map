"""summaries: base-year buckets, percentiles and bills by bucket."""
import unittest
from types import SimpleNamespace

from tests import _path  # noqa: F401
import summaries
from counties.la.config import COUNTY as LA

B = LA.buckets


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
        out = summaries.bill_by_bucket([{"by": 1970, "tax": 1000}, {"by": 1972, "tax": 3000},
                                        {"by": None, "tax": 9999}, {"by": 2021, "tax": 8000}], B)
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
        parcels = [{"kind": "h", "by": LA.pre_year - 1, "tax": 1}, {"kind": "h", "by": LA.pre_year, "tax": 2},
                   {"kind": "h", "by": 1975, "tax": 3}, {"kind": "h", "by": 2020, "tax": 4},
                   {"kind": "h", "by": 1970, "tax": 5, "ex": True}, {"kind": "a", "by": None, "tax": 6}]
        self.assertEqual(summaries.by_kind(parcels, LA),
                         {"h": {"label": "Houses", "count": 4, "prePct": 50, "tax": 10}})


if __name__ == "__main__":
    unittest.main()
