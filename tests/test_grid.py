"""grid: parcels summarized into cells."""
import unittest
from types import SimpleNamespace

from tests import _path  # noqa: F401
import grid
from counties.la.config import COUNTY as LA

ONE = (grid.Grid(1.0, 1.0, 6, 7),)


def parcel(held_year=None, **props):
    """A parcel whose held year is its `by` unless given."""
    props = {"kind": "h", "by": None, **props}
    return SimpleNamespace(center=(0.5, 0.5), props=props,
                           held_year=props["by"] if held_year is None else held_year)


def summary(parcels):
    [feature] = grid.cell_features(parcels, LA, ONE)
    return feature["properties"]


class Share(unittest.TestCase):
    def test_median_of_house_shares(self):
        self.assertEqual(summary([parcel(share=s, gap=1) for s in (20, 50, 90)])["share"], 50)
        self.assertEqual(summary([parcel(share=s, gap=1) for s in (20, 50)])["share"], 35)

    def test_other_parcels_ignored(self):
        parcels = [parcel(share=20, gap=1), parcel(kind="a", share=90), parcel(gap=1)]
        self.assertEqual(summary(parcels)["share"], 20)

    def test_absent_without_shares(self):
        self.assertNotIn("share", summary([parcel(gap=1), parcel(kind="c")]))


class Burned(unittest.TestCase):
    def test_burned_lots_count_only_in_n_and_burned_pct(self):
        parcels = [parcel(by=1980, gap=500, share=40, tpsf=2.0),
                   parcel(kind="o", by=1975, burned="Eaton"), parcel(kind="a", by=1975, burned="Eaton"),
                   parcel(kind="c", by=1970, burned="Eaton")]
        out = summary(parcels)
        self.assertEqual(out["n"], 4)
        self.assertEqual(out["burnedPct"], 75)
        self.assertEqual(out["by"], 1980)
        self.assertEqual(out["pre"], 100)
        self.assertEqual(out["tpsf"], 2.0)
        self.assertEqual((out["gap"], out["share"]), (500, 40))

    def test_all_burned(self):
        out = summary([parcel(kind="o", by=1975, burned="Palisades") for _ in range(3)])
        self.assertEqual(out, {"burnedPct": 100, "n": 3, "rg": "la"})

    def test_absent_without_burned_lots(self):
        self.assertNotIn("burnedPct", summary([parcel(by=1980)]))


class Pre(unittest.TestCase):
    def test_counts_years_before_pre_year(self):
        parcels = [parcel(by=LA.pre_year - 1), parcel(by=LA.pre_year), parcel(by=1975),
                   parcel(by=2020), parcel(by=1970, ex=True), parcel(by=1975, ex="may")]
        self.assertEqual(summary(parcels)["pre"], 50)

    def test_held_year_not_shown_year(self):
        # A 1975 lot under a house built in 2019: shown 2019, held since about 2016.
        rebuilt = parcel(by=2019, held_year=2016)
        old_lot = parcel(by=1975, held_year=1992)  # a 1975 house with a large 2005 addition
        out = summary([rebuilt, old_lot, parcel(by=1980)])
        self.assertEqual(out["pre"], 33)
        self.assertEqual(out["by"], 1992)


if __name__ == "__main__":
    unittest.main()
