"""search_index: the shard rule (shared with site/js/data.js), entries and shards."""
import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from tests import _path  # noqa: F401
import search_index

CASES = json.loads((Path(__file__).parent / "fixtures/shard_cases.json").read_text())


def parcel(addr, house_no=1, center=(-118.25, 34.05), city="Pasadena", **props):
    base = {"addr": addr, "kind": "h", "tax": 5000, "by": 1990}
    return SimpleNamespace(props={**base, **props}, house_no=house_no, center=center, city=city)


class ShardOf(unittest.TestCase):
    def test_shared_cases(self):
        for inp, expected in CASES:
            with self.subTest(inp=inp):
                self.assertEqual(search_index.shard_of(inp), expected)


class Entry(unittest.TestCase):
    def test_drops_trailing_nones(self):
        e = search_index.entry(parcel("12 Elm St", blk="elm-st-0-even-91101"))
        self.assertEqual(e, ["12 Elm St, Pasadena", -118.25, 34.05, "elm-st-0-even-91101", "h", 5000, 1990])

    def test_exempt_nulls_tax_and_base_year(self):
        e = search_index.entry(parcel("12 Elm St", ex=True, units=4, kind="a"))
        self.assertEqual(e, ["12 Elm St, Pasadena", -118.25, 34.05, None, "a", None, None, None, 4])

    def test_label_without_city(self):
        self.assertEqual(search_index.entry(parcel("12 Elm St", city=""))[0], "12 Elm St")


class Shards(unittest.TestCase):
    def test_sorted_by_label_and_skips_unnumbered(self):
        parcels = [parcel("9 Elm St"), parcel("10 Elm St"), parcel("Elm St", house_no=None),
                   parcel("4 Oak Ave", center=None), parcel("12 W 5th St")]
        out = search_index.shards(parcels)
        self.assertEqual(sorted(out), ["5t", "el"])
        self.assertEqual([e[0] for e in out["el"]], ["10 Elm St, Pasadena", "9 Elm St, Pasadena"])


if __name__ == "__main__":
    unittest.main()
