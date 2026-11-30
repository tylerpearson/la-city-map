"""tools/check_build.py: the publish gate refuses data that is not one full build matching HEAD."""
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


class Gate(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data = Path(self._tmp.name)
        (self.data / "parcels").mkdir()
        self.clock = 1_000_000
        # The documented order: build, tiles, census, fairness.
        self.write("meta.json", {"build": {"id": BID, "dataVersion": 3, "bbox": None, "dirty": False}})
        self.write("parcels/index.json", {"build": BID})
        self.write("cells.pmtiles", b"")
        self.write("tracts.geojson", {})
        self.write("fairness.json", {"build": BID})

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

    def errors(self):
        return check_build.check(self.data, 3)[0]

    def assertRefused(self, text):
        errors = self.errors()
        self.assertTrue(any(text in e for e in errors), errors)

    def test_one_full_build_passes(self):
        self.assertEqual(check_build.check(self.data, 3), ([], []))

    def test_no_manifest(self):
        self.write("meta.json", {})
        self.assertRefused("no build manifest")

    def test_bbox_build(self):
        self.write("meta.json", {"build": {"id": BID, "dataVersion": 3, "bbox": [0, 0, 1, 1]}})
        self.assertRefused("--limit-bbox")

    def test_other_data_version(self):
        self.assertEqual(check_build.check(self.data, 4)[0][0],
                         "dataVersion 3 in meta.json but DATA_VERSION at HEAD is 4")

    def test_parcels_from_another_build(self):
        self.write("parcels/index.json", {"build": "other"})
        self.assertRefused("parcels/index.json is from build other")

    def test_fairness_missing_or_from_another_build(self):
        self.write("fairness.json", {"build": "other"})
        self.assertRefused("fairness.json is from build other")
        (self.data / "fairness.json").unlink()
        self.assertRefused("fairness.json is from build none (file missing)")

    def test_tiles_older_than_meta(self):
        os.utime(self.data / "cells.pmtiles", (0, 0))
        self.assertRefused("cells.pmtiles is older than meta.json")

    def test_census_after_fairness(self):
        self.write("tracts.geojson", {})
        self.assertRefused("census.py ran after fairness.py")

    def test_dirty_build_only_warns(self):
        self.write("meta.json", {"build": {"id": BID, "dataVersion": 3, "bbox": None, "dirty": True, "source": "abc"}})
        for name in ("parcels/index.json", "cells.pmtiles", "tracts.geojson", "fairness.json"):
            os.utime(self.data / name, (self.clock + 10, self.clock + 10))
        errors, warnings = check_build.check(self.data, 3)
        self.assertEqual(errors, [])
        self.assertIn("uncommitted pipeline changes on abc", warnings[0])


if __name__ == "__main__":
    unittest.main()
