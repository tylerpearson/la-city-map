"""San Bernardino County's base years (pipeline/counties/sb/base_year.py): the roll's value base
year read in the roll-year convention by the price test, and the cases no sale at market set, on
made-up values and parcel numbers."""
import gzip
import json
import tempfile
import unittest
from pathlib import Path

from tests import _path  # noqa: F401
import boe
from counties.sb import base_year, config

APN = "999901101"
PRIOR = 100_000
CARRIED = round(PRIOR * boe.trend(config.PRIOR_ROLL, 2026))  # 113,783: the prior value on the 2026 roll


class Price(unittest.TestCase):
    def test_round_price_carried_by_the_factors(self):
        self.assertEqual(base_year.price(510_000, 2025, 2026), 500_000)
        self.assertEqual(base_year.price(487_500, 2026, 2026), 487_500)
        self.assertIsNone(base_year.price(412_345, 2025, 2026))
        self.assertIsNone(base_year.price(0, 2025, 2026))
        self.assertIsNone(base_year.price(510_000, 2027, 2026))  # after the roll

    def test_each_factor_may_round_a_dollar(self):
        exact = 300_000 * boe.trend(2016, 2026)
        self.assertEqual(base_year.price(round(exact) + 4, 2016, 2026), 300_000)   # 10 factors: 4 dollars
        self.assertIsNone(base_year.price(round(exact) + 8, 2016, 2026))

    def test_roundness(self):
        self.assertEqual([base_year.roundness(p) for p in (500_000, 510_000, 487_500)], [5, 4, 2])


class Convention(unittest.TestCase):
    def test_halves(self):
        self.assertEqual(base_year.convention_year(2025, 487_500, 2026), (2026, True))   # July to December
        self.assertEqual(base_year.convention_year(2025, 497_250, 2026), (2025, True))   # January to June
        self.assertEqual(base_year.convention_year(2025, 412_345, 2026), (2025, False))  # no price: as dated

    def test_both_fit_the_rounder_wins(self):
        # 510,000 is $500,000 factored once or $510,000 enrolled as set: $500,000 is the likelier price
        self.assertEqual(base_year.convention_year(2025, 510_000, 2026), (2025, True))

    def test_roll_year_has_no_next(self):
        self.assertEqual(base_year.convention_year(2026, 487_500, 2026), (2026, True))


class History(unittest.TestCase):
    def history(self, prior=None, live=None):
        return base_year.History(prior or {}, live or {})

    def test_excluded_transfer_keeps_the_prior_year(self):
        h = self.history({APN: (1999, PRIOR)})
        self.assertEqual(h.judge(APN, 2023, CARRIED, 2026), (1999, "excluded"))
        self.assertEqual(h.judge(APN, 2023, CARRIED + 6, 2026), (1999, "excluded"))  # a dollar a factor
        self.assertEqual(h.judge(APN, 2023, CARRIED + 8, 2026), (2023, None))
        self.assertEqual(h.judge(APN, 2023, 300_000, 2026), (2023, None))          # reassessed: a sale
        self.assertEqual(h.judge(APN, 2018, CARRIED, 2026), (2018, None))  # on the prior layer's roll already

    def test_last_year_unsettled_shows_the_prior_year(self):
        self.assertEqual(self.history({APN: (1999, PRIOR)}).judge(APN, 2025, CARRIED, 2026), (1999, "unsettled"))

    def test_prior_year_not_earlier(self):
        h = self.history({APN: (2023, PRIOR)})
        self.assertEqual(h.judge(APN, 2023, CARRIED, 2026), (2023, None))
        self.assertEqual(self.history({APN: (0, PRIOR)}).judge(APN, 2023, CARRIED, 2026), (2023, None))
        self.assertEqual(self.history().judge(APN, 2023, CARRIED, 2026), (2023, None))

    def test_pending_sale(self):
        h = self.history({APN: (1999, PRIOR)}, {APN: (2025, 3 * CARRIED)})
        self.assertEqual(h.judge(APN, 2025, CARRIED, 2026), (1999, "pending"))   # the seller's value's year
        unknown = self.history({}, {APN: (2025, 3 * CARRIED)})
        self.assertEqual(unknown.judge(APN, 2025, CARRIED, 2026), (None, "pending"))  # the seller's, year unknown
        self.assertEqual(h.judge(APN, 2024, CARRIED, 2026), (1999, "excluded"))  # a later year live: no
        same = self.history({}, {APN: (2025, CARRIED)})
        self.assertEqual(same.judge(APN, 2025, CARRIED, 2026), (2025, None))

    def test_load(self):
        with tempfile.TemporaryDirectory() as d:
            paths = []
            for name, values in (("prior", {APN: [1999, 30_000, 70_000]}), ("live", {APN: [2025, 1, 2]})):
                p = Path(d) / f"{name}.json.gz"
                with gzip.open(p, "wt") as f:
                    json.dump({"source": "x", "values": values}, f)
                paths.append(p)
            h = base_year.History.load(*paths)
        self.assertEqual((h.prior, h.live), ({APN: (1999, 100_000)}, {APN: (2025, 3)}))


class BaseYear(unittest.TestCase):
    NONE = base_year.History({}, {})

    def test_priced_is_market(self):
        self.assertEqual(base_year.base_year(2025, 487_500, 2026, self.NONE, APN), (2026, True, "priced", 2025))

    def test_value_is_not(self):
        self.assertEqual(base_year.base_year(2025, 412_345, 2026, self.NONE, APN), (2025, False, "value", 2025))

    def test_floor_and_unknown(self):
        self.assertEqual(base_year.base_year(1974, 12_345, 2026, self.NONE, APN).year, 1975)
        self.assertEqual(base_year.base_year(None, 12_345, 2026, self.NONE, APN), (None, False, "none", None))
        self.assertEqual(base_year.base_year(0, 12_345, 2026, self.NONE, APN), (None, False, "none", None))

    def test_cases_are_not_market(self):
        h = base_year.History({APN: (1999, PRIOR)}, {})
        y = base_year.base_year(2023, CARRIED, 2026, h, APN)
        self.assertEqual((y.market, y.how, y.dated), (False, "excluded", 2023))
        self.assertIn(y.year, (1999, 2000))
        pending = base_year.History({}, {APN: (2025, 1_000_000)})
        self.assertEqual(base_year.base_year(2025, 487_500, 2026, pending, APN), (None, False, "pending", 2025))


if __name__ == "__main__":
    unittest.main()
