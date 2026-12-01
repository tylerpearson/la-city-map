"""tools/check_build.py: the publish gate refuses data that is not one full multi-region build matching
HEAD."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from tests._path import ROOT

sys.path.insert(0, str(ROOT / "tools"))
import check_build  # noqa: E402

BID = "20261130T000000Z"
STOP = "n-elm-st-100-even-90001"
SF_STOP = "pine-st-100-odd-94109"
META = {"build": {"id": BID, "dataVersion": 3, "bbox": None, "dirty": False, "regions": {"la": {}, "sf": {}}},
        "regions": [{"id": "la", "parcels": 10}, {"id": "sf", "parcels": 5}]}


class Gate(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        site = Path(self._tmp.name)
        self.data = site / "data"
        self.content = site / "content"
        self.tour = self.content / "la" / "tour.json"
        for d in (self.data / "parcels", self.data / "blocks", self.data / "search", self.tour.parent,
                  self.content / "sf"):
            d.mkdir(parents=True)
        (self.content / "regions.json").write_text(json.dumps({"regions": [{"id": "la"}, {"id": "sf"}]}))
        self.clock = 1_000_000
        # The documented order: build, tiles, census, fairness.
        self.write("meta.json", META)
        self.write("search/index.json", {"shards": ["elm"]})
        self.write("search/elm.json", [])
        self.write("parcels/1-2.pmtiles", b"x")
        self.write("parcels/index.json", {"build": BID, "archives": ["1-2"]})
        self.write("cells.pmtiles", b"x")
        self.write("tracts.geojson", {"features": [{"properties": {"rg": "la"}}, {"properties": {"rg": "sf"}}]})
        self.write("fairness.json", {"build": BID, "regions": {"la": {}, "sf": {}}})
        self.write("blocks/90001.json", {STOP: {"rg": "la"}})
        self.write("blocks/94109.json", {SF_STOP: {"rg": "sf"}})
        self.write_tour([STOP])
        (self.content / "sf" / "tour.json").write_text(json.dumps({"stops": [{"block": SF_STOP}]}))

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, name, body):
        path = self.data / name
        if isinstance(body, bytes):
            path.write_bytes(body)
        else:
            path.write_text(json.dumps(body))
        self.clock += 10
        os.utime(path, (self.clock, self.clock))

    def write_tour(self, keys):
        self.tour.write_text(json.dumps({"stops": [{"block": key} for key in keys]}))

    def errors(self):
        return check_build.check(self.data, 3)[0]

    def assertRefused(self, text):
        errors = self.errors()
        self.assertTrue(any(text in e for e in errors), errors)

    def test_one_full_build_passes(self):
        self.assertEqual(check_build.check(self.data, 3), ([], []))

    def test_tour_stop_with_a_burned_lot(self):
        self.write("blocks/90001.json", {STOP: {"rg": "la", "houses": [{"addr": "1 Elm St"},
                                                                         {"addr": "3 Elm St", "burned": "Eaton"}]}})
        self.assertRefused(f"tour stop {STOP} has a burned lot")

    def test_missing_required_file(self):
        (self.data / "cells.pmtiles").unlink()
        self.assertRefused("missing cells.pmtiles")

    def test_missing_archive_or_shard(self):
        (self.data / "parcels/1-2.pmtiles").unlink()
        (self.data / "search/elm.json").unlink()
        self.assertRefused("missing parcels/1-2.pmtiles, search/elm.json")

    def test_no_manifest(self):
        self.write("meta.json", {})
        self.assertRefused("no build manifest")

    def test_bbox_build(self):
        self.write("meta.json", {**META, "build": {**META["build"], "bbox": [0, 0, 1, 1]}})
        self.assertRefused("--limit-bbox")

    def test_other_data_version(self):
        self.assertEqual(check_build.check(self.data, 4)[0][0],
                         "dataVersion 3 in meta.json but DATA_VERSION at HEAD is 4")

    def test_parcels_from_another_build(self):
        self.write("parcels/index.json", {"build": "other", "archives": ["1-2"]})
        self.assertRefused("parcels/index.json is from build other")

    def test_fairness_missing_or_from_another_build(self):
        self.write("fairness.json", {"build": "other"})
        self.assertRefused("fairness.json is from build other")
        (self.data / "fairness.json").unlink()
        self.assertRefused("fairness.json is from build none (file missing)")

    def test_tiles_older_than_meta(self):
        os.utime(self.data / "cells.pmtiles", (0, 0))
        self.assertRefused("cells.pmtiles is older than meta.json")

    def test_regions_must_match_the_site_regions(self):
        self.write("meta.json", {**META, "regions": META["regions"][:1]})
        self.assertRefused("meta.json regions are ['la'], content/regions.json lists ['la', 'sf']")

    def test_regions_json_required(self):
        (self.content / "regions.json").unlink()
        self.assertRefused("content/regions.json is missing")

    def test_region_with_no_parcels(self):
        self.write("meta.json", {**META, "regions": [{"id": "la", "parcels": 10}, {"id": "sf", "parcels": 0}]})
        self.assertRefused("region sf has no parcels")

    def test_region_missing_from_the_manifest(self):
        self.write("meta.json", {**META, "build": {**META["build"], "regions": {"la": {}}}})
        self.assertRefused("the build manifest has no sf stage")

    def test_region_missing_from_fairness_and_tracts(self):
        self.write("tracts.geojson", {"features": [{"properties": {"rg": "la"}}]})
        self.write("fairness.json", {"build": BID, "regions": {"la": {}}})
        self.assertRefused("fairness.json has no sf region")
        self.assertRefused("tracts.geojson has no sf tract")

    def test_tour_stop_in_another_region(self):
        (self.content / "sf" / "tour.json").write_text(json.dumps({"stops": [{"block": STOP}]}))
        self.assertRefused(f"tour stop {STOP} is in region 'la', not sf")

    def test_each_region_needs_a_tour(self):
        (self.content / "sf" / "tour.json").unlink()
        self.assertRefused("content/sf/tour.json is missing or is not")

    def test_dirty_build_only_warns(self):
        self.write("meta.json", {**META, "build": {**META["build"], "dirty": True, "source": "abc"}})
        for name in ("parcels/index.json", "cells.pmtiles", "tracts.geojson", "fairness.json"):
            os.utime(self.data / name, (self.clock + 10, self.clock + 10))
        errors, warnings = check_build.check(self.data, 3)
        self.assertEqual(errors, [])
        self.assertIn("uncommitted pipeline changes on abc", warnings[0])

    def test_tour_stop_not_in_its_zip_file(self):
        self.write("blocks/90001.json", {"s-elm-st-100-even-90001": {"rg": "la"}})
        self.assertRefused(f"tour stop {STOP} is not in blocks/90001.json")

    def test_tour_stop_needs_its_exact_key(self):
        self.write_tour(["elm-st-100-even-90001"])
        self.assertRefused("tour stop elm-st-100-even-90001 is not in blocks/90001.json")

    def test_tour_stop_in_a_zip_with_no_file(self):
        self.write_tour(["n-elm-st-100-even-90002"])
        self.assertRefused("is not in blocks/90002.json")

    def test_tour_missing_or_malformed(self):
        for body in ("{", "[]", '{"stops": [{}]}'):
            with self.subTest(body=body):
                self.tour.write_text(body)
                self.assertRefused("content/la/tour.json is missing or is not")
        self.tour.unlink()
        self.assertRefused("content/la/tour.json is missing or is not")


if __name__ == "__main__":
    unittest.main()
