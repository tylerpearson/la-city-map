"""summaries: base-year buckets, percentiles and bills by bucket."""
import unittest

from tests import _path  # noqa: F401
import summaries


class Summaries(unittest.TestCase):
    def test_bucket_of(self):
        self.assertEqual(summaries.bucket_of(1975), 0)
        self.assertEqual(summaries.bucket_of(1900), 0)
        self.assertEqual(summaries.bucket_of(1976), 1)
        self.assertEqual(summaries.bucket_of(2025), 6)

    def test_percentile(self):
        self.assertIsNone(summaries.percentile([], 98))
        self.assertEqual(summaries.percentile([3, 1, 2], 50), 2)
        self.assertEqual(summaries.percentile(list(range(101)), 98), 98)

    def test_bill_by_bucket_skips_unknown_year(self):
        out = summaries.bill_by_bucket([{"by": 1970, "tax": 1000}, {"by": 1972, "tax": 3000},
                                        {"by": None, "tax": 9999}, {"by": 2021, "tax": 8000}])
        self.assertEqual(out["count"], [2, 0, 0, 0, 0, 0, 1])
        self.assertEqual(out["median"], [2000, None, None, None, None, None, 8000])
        self.assertEqual(len(out["labels"]), len(out["ranges"]))


if __name__ == "__main__":
    unittest.main()
