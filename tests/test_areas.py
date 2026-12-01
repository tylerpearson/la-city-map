"""areas: CSA display names, the point lookup and the search ids."""
import json
import tempfile
import unittest
from pathlib import Path

from tests import _path  # noqa: F401
import merge
from counties.la import areas


def csa(city, community="", city_type="City"):
    return {"CITY_TYPE": city_type, "LCITY": city, "COMMUNITY": community}


def unincorporated(community):
    return csa("Unincorporated", community, "Unincorporated")


TAKEN = {"Los Angeles", "Long Beach", "Whittier", "Florence-Firestone", "Angeles National Forest"}


def name(props, taken=TAKEN):
    return areas.display_name(props, taken)


class DisplayName(unittest.TestCase):
    def test_unincorporated_area_is_its_own_name(self):
        self.assertEqual(name(unincorporated("Altadena")), "Altadena")
        self.assertEqual(name(unincorporated(" East Los Angeles ")), "East Los Angeles")

    def test_unincorporated_pocket_named_for_a_city_is_near_it(self):
        self.assertEqual(name(unincorporated("Whittier")), "Near Whittier")

    def test_own_name_overrides_near(self):
        self.assertEqual(name(unincorporated("Florence-Firestone")), "Florence-Firestone")
        self.assertEqual(name(unincorporated("Angeles National Forest")), "Angeles National Forest")

    def test_spelling(self):
        for raw, fixed in areas.SPELLING.items():
            with self.subTest(raw=raw):
                self.assertEqual(name(unincorporated(raw)), fixed)
        self.assertEqual(name(csa("Los Angeles", "Silverlake")), "Silver Lake, Los Angeles")

    def test_county_pockets_spelled_like_an_la_community_are_near_it(self):
        taken = TAKEN | {"West Hills", "West Los Angeles"}
        self.assertEqual(name(unincorporated("Westhills"), taken), "Near West Hills")
        self.assertEqual(name(unincorporated("West LA"), taken), "Near West Los Angeles")

    def test_city_spelling(self):
        self.assertEqual(name(csa("La Canada Flintridge")), "La Cañada Flintridge")
        self.assertEqual(name(csa("Industry", " ")), "City of Industry")
        self.assertIn("City of Industry", areas.taken_names([csa("Industry")]))

    def test_city_without_community(self):
        self.assertEqual(name(csa("Beverly Hills", " ")), "Beverly Hills")
        self.assertEqual(name(csa("Beverly Hills", None)), "Beverly Hills")

    def test_not_places_show_the_city(self):
        for community in areas.NOT_PLACES:
            with self.subTest(community=community):
                self.assertEqual(name(csa("Long Beach", community)), "Long Beach")

    def test_long_beach_directions(self):
        for community, fixed in areas.LONG_BEACH.items():
            with self.subTest(community=community):
                self.assertEqual(name(csa("Long Beach", community)), fixed)

    def test_la_city_table(self):
        self.assertEqual(name(csa("Los Angeles", "Central")), "Historic South-Central, Los Angeles")
        self.assertEqual(name(csa("Los Angeles", "Florence-Firestone")), "Florence, Los Angeles")
        self.assertEqual(name(csa("Long Beach", "Bixby Knolls")), "Bixby Knolls, Long Beach")

    def test_community_containing_its_city(self):
        self.assertEqual(name(csa("Los Angeles", "West Los Angeles")), "West Los Angeles")
        self.assertEqual(name(csa("Long Beach", "North Long Beach")), "North Long Beach")

    def test_downtown(self):
        self.assertEqual(name(csa("Los Angeles", "Downtown")), "Downtown Los Angeles")

    def test_community_and_city(self):
        self.assertEqual(name(csa("Los Angeles", "Leimert Park")), "Leimert Park, Los Angeles")

    def test_taken_names(self):
        taken = areas.taken_names([csa("Los Angeles", "Mt. Washington"), csa("Beverly Hills", " "),
                                   unincorporated("Altadena")])
        self.assertEqual(taken, {"Los Angeles", "Mount Washington", "Beverly Hills"})


SQUARE = {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]]}
DONUT = {"type": "Polygon", "coordinates": [
    [[2, 0], [6, 0], [6, 4], [2, 4], [2, 0]], [[3, 1], [5, 1], [5, 3], [3, 3], [3, 1]]]}


FAR = {"type": "Polygon", "coordinates": [[[90, 0], [91, 0], [91, 1], [90, 1], [90, 0]]]}


def every_table_key():
    """One CSA per special-case name in areas.py, far from the test shapes."""
    props = ([csa("Los Angeles", k) for k in areas.SPELLING] + [csa(k) for k in areas.CITY_SPELLING]
             + [csa("Long Beach", k) for k in [*areas.LONG_BEACH, *areas.NOT_PLACES]]
             + [csa("Los Angeles", k) for k in areas.LA_CITY] + [unincorporated(k) for k in areas.OWN_NAME])
    return [{"properties": p, "geometry": FAR} for p in props]


class StaleKeys(unittest.TestCase):
    def test_every_table_key_found(self):
        self.assertEqual(areas.stale_keys(f["properties"] for f in every_table_key()), [])

    def test_a_renamed_csa_is_named(self):
        props = [f["properties"] for f in every_table_key()]
        props = [p for p in props if p["COMMUNITY"] != "Silverlake"]
        self.assertEqual(areas.stale_keys(props), ["Silverlake"])

    def test_keys_are_matched_in_their_own_city(self):
        props = [f["properties"] for f in every_table_key()]
        props = [csa("Pasadena", "Central") if p == csa("Los Angeles", "Central") else p for p in props]
        self.assertEqual(areas.stale_keys(props), ["Central"])


class Load(unittest.TestCase):
    def load(self, features):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "csa.geojson"
            path.write_text(json.dumps({"features": features}))
            return areas.Areas.load(path)

    def test_load(self):
        found = self.load([{"properties": csa("Los Angeles", "Leimert Park"), "geometry": SQUARE}, *every_table_key()])
        self.assertEqual(found.at((0.5, 0.5)), "Leimert Park, Los Angeles")

    def test_stale_tables_refused(self):
        with self.assertRaisesRegex(ValueError, "Silverlake"):
            self.load([f for f in every_table_key() if f["properties"]["COMMUNITY"] != "Silverlake"])

    def test_at(self):
        found = areas.Areas.of([{"properties": csa("Los Angeles", "Leimert Park"), "geometry": SQUARE},
                           {"properties": unincorporated("Altadena"), "geometry": DONUT}])
        self.assertEqual(found.at((0.5, 0.5)), "Leimert Park, Los Angeles")
        self.assertEqual(found.at((2.5, 2)), "Altadena")
        self.assertIsNone(found.at((4, 2)))  # in the hole
        self.assertIsNone(found.at((10, 10)))

    def test_names_use_every_city_in_the_file(self):
        found = areas.Areas.of([{"properties": csa("Whittier"), "geometry": SQUARE},
                           {"properties": unincorporated("Whittier"), "geometry": DONUT}])
        self.assertEqual(found.at((2.5, 2)), "Near Whittier")

    def test_empty_file(self):
        with self.assertRaises(ValueError):
            self.load([])


class Ids(unittest.TestCase):
    def test_most_parcels_first_then_by_name(self):
        names, ids = merge.ids({"B": 5, "A": 5, "C": 9})
        self.assertEqual(names, ["C", "A", "B"])
        self.assertEqual(ids, {"C": 0, "A": 1, "B": 2})


if __name__ == "__main__":
    unittest.main()
