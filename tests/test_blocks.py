"""blocks: block faces from house parcels, and the per-ZIP split."""
import unittest
from types import SimpleNamespace

from tests import _path  # noqa: F401
import blocks
from counties.la.config import COUNTY as LA

KEY = "elm-st-100-odd-91101"


def house(no, key=KEY, *, by=None, tpsf=None, sale_ppsf=None, area=None, addr=None):
    props = {"addr": addr or f"{no} Elm St", "blk": key, "kind": "h", "tax": no, "by": by}
    if tpsf is not None:
        props["tpsf"] = tpsf
    return SimpleNamespace(props=props, sale_ppsf=sale_ppsf, area=area, street="Elm St", held_year=by)


def newcomer(no, tpsf):
    return house(no, by=LA.recent_sale_from, tpsf=tpsf, sale_ppsf=500.0)


def longtime(no, tpsf):
    return house(no, by=LA.pre_year - 10, tpsf=tpsf)


class BlockFaces(unittest.TestCase):
    def test_drops_small_faces(self):
        parcels = [house(n) for n in (101, 103, 105)]
        self.assertEqual(blocks.block_faces(parcels, LA), {})

    def test_face(self):
        parcels = [house(n) for n in (109, 101, 105, 103)] + [SimpleNamespace(props={"addr": "1 Oak"})]
        face = blocks.block_faces(parcels, LA)[KEY]
        self.assertEqual(face["street"], "Elm St")
        self.assertEqual(list(face)[-1], "rg")
        self.assertEqual(face["rg"], "la")
        self.assertEqual(face["hundred"], 100)
        self.assertEqual(face["side"], "odd")
        self.assertEqual([h["addr"] for h in face["houses"]], ["101 Elm St", "103 Elm St", "105 Elm St", "109 Elm St"])
        for h in face["houses"]:
            self.assertNotIn("blk", h)
            self.assertNotIn("kind", h)

    def test_burned_lots_count_toward_min_houses(self):
        burned = SimpleNamespace(props={"addr": "107 Elm St", "blk": KEY, "kind": "o", "tax": 900, "by": 1975,
                                        "sqft": 0, "burned": "Eaton"}, sale_ppsf=None, area=None, held_year=1975,
                                 street="Elm St")
        face = blocks.block_faces([house(n) for n in (101, 103, 105)] + [burned], LA)[KEY]
        self.assertEqual(len(face["houses"]), blocks.MIN_HOUSES)
        self.assertEqual(face["houses"][3]["burned"], "Eaton")
        self.assertNotIn("premium", face)

    def test_direction_prefixed_key(self):
        key = "n-dianthus-st-200-odd-90266"
        parcels = [SimpleNamespace(props={"addr": f"{n} N Dianthus St", "blk": key, "kind": "h"}, sale_ppsf=None, held_year=None,
                                   area=None, street="N Dianthus St")
                   for n in (201, 203, 205, 207)]
        face = blocks.block_faces(parcels, LA)[key]
        self.assertEqual(face["street"], "N Dianthus St")
        self.assertEqual(face["hundred"], 200)
        self.assertEqual(face["side"], "odd")

    def test_street_not_cut_from_first_address(self):
        parcels = [house(101, addr="101 1/2 Elm St #A")] + [house(n) for n in (103, 105, 107)]
        self.assertEqual(blocks.block_faces(parcels, LA)[KEY]["street"], "Elm St")

    def test_by_zip(self):
        out = blocks.by_zip({KEY: 1, "elm-st-200-even-91101": 2, "oak-ave-0-even-90041": 3})
        self.assertEqual(out, {"91101": {KEY: 1, "elm-st-200-even-91101": 2},
                               "90041": {"oak-ave-0-even-90041": 3}})


class FaceArea(unittest.TestCase):
    def test_majority(self):
        parcels = [house(101, area="B"), house(103, area="A"), house(105, area="A"), house(107)]
        self.assertEqual(blocks.face_area(parcels), "A")

    def test_tie_goes_to_the_first_house(self):
        parcels = [house(101, area="B"), house(103, area="A"), house(105, area="A"), house(107, area="B")]
        self.assertEqual(blocks.face_area(parcels), "B")

    def test_none(self):
        self.assertIsNone(blocks.face_area([house(101), house(103)]))

    def test_faces_carry_area(self):
        parcels = [house(n, area="Leimert Park, Los Angeles") for n in (109, 101, 105)] + [house(103, area="X")]
        face = blocks.block_faces(parcels, LA)[KEY]
        self.assertEqual(face["area"], "Leimert Park, Los Angeles")
        for h in face["houses"]:
            self.assertNotIn("area", h)

    def test_tie_is_in_address_order_not_input_order(self):
        parcels = [house(n, area=a) for n, a in ((107, "B"), (105, "B"), (103, "A"), (101, "A"))]
        self.assertEqual(blocks.block_faces(parcels, LA)[KEY]["area"], "A")

    def test_face_without_area_has_no_key(self):
        face = blocks.block_faces([house(n) for n in (101, 103, 105, 107)], LA)[KEY]
        self.assertNotIn("area", face)


class Premium(unittest.TestCase):
    """Median tax per sq ft of houses bought at market recently, and of houses with tax set before
    LA.pre_year, with at least three of each."""

    OLD = [(103, 1.0), (105, 2.0), (107, 3.0)]

    def face(self, parcels):
        return blocks.block_faces(parcels, LA)[KEY]

    def longtime3(self):
        return [longtime(n, t) for n, t in self.OLD]

    def newcomers(self, *tpsfs):
        return [newcomer(201 + 2 * i, t) for i, t in enumerate(tpsfs)]

    def test_premium(self):
        face = self.face(self.newcomers(6.0, 8.0, 40.0) + self.longtime3())
        self.assertEqual(face["premium"], {"new": 8.0, "old": 2.0})

    def test_one_outlier_sale_does_not_set_it(self):
        self.assertEqual(blocks.premium(self.newcomers(6.0, 8.0, 900.0) + self.longtime3(), LA)["new"], 8.0)

    def test_too_few_newcomers(self):
        face = self.face(self.newcomers(6.0, 8.0) + self.longtime3())
        self.assertNotIn("premium", face)

    def test_too_few_longtime(self):
        face = self.face(self.newcomers(6.0, 8.0, 9.0) + [longtime(103, 1.0), longtime(105, 2.0), house(107)])
        self.assertNotIn("premium", face)

    def test_non_market_recent_base_year_not_a_newcomer(self):
        transfer = house(299, by=LA.recent_sale_from + 1, tpsf=8.0)  # sale_ppsf None: not at market
        face = self.face(self.newcomers(6.0, 8.0) + [transfer] + self.longtime3())
        self.assertNotIn("premium", face)

    def test_houses_without_tpsf_not_counted(self):
        unsized_new = house(299, by=LA.recent_sale_from, sale_ppsf=500.0)
        face = self.face(self.newcomers(6.0, 8.0) + [unsized_new] + self.longtime3())
        self.assertNotIn("premium", face)
        face = self.face(self.newcomers(6.0, 8.0, 9.0) + [longtime(103, 1.0), longtime(105, 2.0),
                                                           house(107, by=1980), house(109, by=1975)])
        self.assertNotIn("premium", face)

    def test_zero_longtime_median(self):
        face = self.face(self.newcomers(6.0, 8.0, 9.0) + [longtime(103, 0.0), longtime(105, 0.0), longtime(107, 3.0)])
        self.assertNotIn("premium", face)

    def test_even_counts_round_to_the_cent(self):
        got = blocks.premium(self.newcomers(7.0, 7.02, 7.04, 7.1) + [longtime(n, 0.9) for n in (103, 105, 107, 109)], LA)
        self.assertEqual(got, {"new": 7.03, "old": 0.9})

    def test_houses_carry_no_parcel_fields(self):
        face = self.face(self.newcomers(6.0, 8.0, 9.0) + self.longtime3())
        for h in face["houses"]:
            self.assertNotIn("sale_ppsf", h)
        self.assertNotIn(None, face.values())


class HouseRecord(unittest.TestCase):
    def test_keeps_props_order_and_drops_face_props(self):
        props = {"tv": 1, "addr": "1 Elm St", "blk": KEY, "kind": "h", "tax": 2}
        self.assertEqual(list(blocks.house_record(props)), ["tv", "addr", "tax"])

    def test_unlisted_prop_stops_the_build(self):
        for name in ("pid", "debug"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                blocks.house_record({"addr": "1 Elm St", name: "x"})

    def test_faces_use_it(self):
        parcels = [house(n) for n in (101, 103, 105, 107)]
        parcels[0].props["pid"] = "x"
        with self.assertRaises(ValueError):
            blocks.block_faces(parcels, LA)


if __name__ == "__main__":
    unittest.main()
