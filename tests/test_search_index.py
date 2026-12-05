"""search_index: the shard rule (shared with site/js/data.js), entries and shards."""
import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from tests import _path  # noqa: F401
import search_index

CASES = json.loads((Path(__file__).parent / "fixtures/shard_cases.json").read_text())




def parcel(addr, house_no=1, center=(-118.25, 34.05), city="Pasadena", area="Pasadena", **props):
    base = {"addr": addr, "kind": "h", "tax": 5000, "tv": 420000, "by": 1990}
    return SimpleNamespace(props={**base, **props}, house_no=house_no, center=center, city=city, area=area)


def entry(p):
    return search_index.entry(p, "la", p.area)


class FindShard(unittest.TestCase):
    def test_shared_cases(self):
        for inp, names, expected in CASES:
            with self.subTest(inp=inp, names=names):
                self.assertEqual(search_index.find_shard(inp, set(names)), expected)

    def test_street_chars(self):
        self.assertEqual(search_index.street_chars("1234 1/2 N Figueroa St #5"), "figueroast")
        self.assertEqual(search_index.street_chars("43210 W Avenue J"), "avenuej")


class Entry(unittest.TestCase):
    def test_drops_trailing_nones(self):
        e = entry(parcel("12 Elm St", blk="elm-st-0-even-91101"))
        self.assertEqual(e, ["12 Elm St, Pasadena", -118.25, 34.05, "la", "Pasadena", "elm-st-0-even-91101", "h", 5000, 420000, 1990])

    def test_exempt_nulls_tax_taxable_value_and_base_year(self):
        e = entry(parcel("12 Elm St", ex=True, units=4, kind="a", area="Altadena"))
        self.assertEqual(e, ["12 Elm St, Pasadena", -118.25, 34.05, "la", "Altadena", None, "a", None, None, None, None, 4,
                             None, None, True])

    def test_may_be_exempt_is_the_last_field(self):
        e = entry(parcel("1 College Ave", ex="may", kind="o"))
        self.assertEqual(e[7:10], [None, None, None])
        self.assertEqual((len(e), e[-1]), (len(search_index.ENTRY_FIELDS), "may"))

    def test_taxable_value_follows_tax(self):
        self.assertEqual(entry(parcel("12 Elm St"))[7:10], [5000, 420000, 1990])

    def test_region_then_area_follow_the_point(self):
        self.assertEqual(entry(parcel("12 Elm St", area="Altadena"))[3:5], ["la", "Altadena"])

    def test_no_area_keeps_its_slot(self):
        e = entry(parcel("12 Elm St", area=None))
        self.assertEqual(e[4:7], [None, None, "h"])

    def test_carries_no_estimate_reason(self):
        e = entry(parcel("12 Elm St", nq="built"))
        self.assertEqual(e[-1], "built")
        self.assertIsNone(e[10])

    def test_burned_follows_nq(self):
        e = entry(parcel("12 Elm St", kind="o", burned="Eaton"))
        self.assertEqual(len(e), 14)
        self.assertEqual(e[-1], "Eaton")
        self.assertEqual(e[10:13], [None, None, None])

    def test_full_entry_follows_entry_fields(self):
        e = entry(parcel("12 Elm St", blk="elm-st-0-even-91101", mktTax=9000, units=2, nq="built", burned="Eaton",
                         ex=True))
        self.assertEqual(len(e), len(search_index.ENTRY_FIELDS))
        self.assertEqual(e[search_index.ENTRY_FIELDS.index("burned")], "Eaton")
        self.assertIs(e[-1], True)

    def test_label_without_city(self):
        self.assertEqual(entry(parcel("12 Elm St", city=""))[0], "12 Elm St")


class ToIds(unittest.TestCase):
    def test_region_and_area_names_become_their_indexes(self):
        e = entry(parcel("12 Elm St", area="Altadena"))
        self.assertEqual(search_index.to_ids(e, {"sf": 0, "la": 1}, {"Pasadena": 0, "Altadena": 1})[3:5], [1, 1])

    def test_unknown_or_missing_area_is_null(self):
        e = entry(parcel("12 Elm St", area=None))
        self.assertIsNone(search_index.to_ids(e, {"la": 0}, {"Pasadena": 0})[4])

    def test_unknown_region_refused(self):
        with self.assertRaises(KeyError):
            search_index.to_ids(entry(parcel("12 Elm St")), {"sf": 0}, {})

    def test_trailing_nulls_dropped(self):
        self.assertEqual(search_index.to_ids(["a", 1, 2, "la", None], {"la": 0}, {}), ["a", 1, 2, 0])


class Shards(unittest.TestCase):
    def test_sorted_by_label_and_skips_unnumbered(self):
        parcels = [parcel("9 Elm St"), parcel("10 Elm St"), parcel("Elm St", house_no=None),
                   parcel("4 Oak Ave", center=None), parcel("12 W 5th St")]
        out = search_index.shards(search_index.keyed(parcels, "la"))
        self.assertEqual(sorted(out), ["5t", "el"])
        self.assertEqual([e[0] for e in out["el"]], ["10 Elm St, Pasadena", "9 Elm St, Pasadena"])

    def assert_partition(self, addrs, out):
        """Every address is in exactly one shard, the one find_shard names for it."""
        labels = {name: [e[0] for e in entries] for name, entries in out.items()}
        for addr in addrs:
            with self.subTest(addr=addr):
                homes = [name for name, ls in labels.items() if f"{addr}, Pasadena" in ls]
                self.assertEqual(homes, [search_index.find_shard(addr, set(out))])
        self.assertEqual(sum(map(len, out.values())), len(addrs))

    def test_bucket_under_cap_keeps_two_chars(self):
        addrs = ["1 Elm St", "2 Elm St", "3 Elk Ave"]
        out = search_index.shards(search_index.keyed([parcel(a) for a in addrs], "la"), max_shard=3)
        self.assertEqual(sorted(out), ["el"])

    def test_bucket_over_cap_splits_by_one_char(self):
        addrs = ["1 Carmona Ave", "2 Carmona Ave", "3 Cabrillo Ave", "4 Casiano Rd"]
        out = search_index.shards(search_index.keyed([parcel(a) for a in addrs], "la"), max_shard=3)
        self.assertEqual(sorted(out), ["cab", "car", "cas"])
        self.assert_partition(addrs, out)

    def test_exact_prefix_keeps_the_prefix(self):
        addrs = ["1 Ca", "2 Carmona Ave", "3 Carmona Ave", "4 Cabrillo Ave"]
        out = search_index.shards(search_index.keyed([parcel(a) for a in addrs], "la"), max_shard=3)
        self.assertEqual(sorted(out), ["ca", "cab", "car"])
        self.assertEqual([e[0] for e in out["ca"]], ["1 Ca, Pasadena"])
        self.assert_partition(addrs, out)

    def test_avenues_split_past_four_chars(self):
        addrs = ([f"{n} W Avenue J" for n in range(1, 5)] + [f"{n} E Avenue K" for n in range(1, 5)]
                 + ["9 Avenue 33", "8 Avenida Cesar Chavez", "7 Ave 64"])
        out = search_index.shards(search_index.keyed([parcel(a) for a in addrs], "la"), max_shard=3)
        self.assertEqual(sorted(out), ["ave6", "aveni", "avenue3", "avenuej", "avenuek"])
        self.assertEqual(search_index.find_shard("avenue j", set(out)), "avenuej")
        self.assert_partition(addrs, out)

    def test_splitting_stops_at_max_prefix(self):
        addrs = [f"{n} Avenue J-8" for n in range(1, 5)] + [f"{n} Avenue J-9" for n in range(1, 3)]
        out = search_index.shards(search_index.keyed([parcel(a) for a in addrs], "la"), max_shard=3)
        self.assertEqual(sorted(out), ["avenuej8", "avenuej9"])
        self.assertEqual(len(out["avenuej8"]), 4)  # over the cap, but 8 characters is the limit
        self.assert_partition(addrs, out)


if __name__ == "__main__":
    unittest.main()
