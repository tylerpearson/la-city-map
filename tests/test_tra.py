"""tra: rates summed per area from the Auditor-Controller CSV."""
import tempfile
import unittest
from pathlib import Path

from tests import _path  # noqa: F401
from counties.la import tra


class LoadRates(unittest.TestCase):
    def test_sums_pads_and_skips_footer(self):
        text = "﻿Area,Rate\n4,1.0\n4,0.25\n123,1.1\nTotal,\n"
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "tra.csv"
            path.write_text(text, encoding="utf-8")
            self.assertEqual(tra.load_rates(path), {"00004": 1.25, "00123": 1.1})

    def test_unreadable_rate_stops(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "tra.csv"
            path.write_text("Area,Rate\n4,1.0\n77,abc\n", encoding="utf-8")
            with self.assertRaises(ValueError) as err:
                tra.load_rates(path)
        self.assertIn("area 77", str(err.exception))


if __name__ == "__main__":
    unittest.main()
