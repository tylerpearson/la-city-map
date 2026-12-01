"""stage.manifest: the build stamp of a stage (data/build/<id>/build.json) and of the merge."""
import re
import unittest
from unittest.mock import patch

from tests import _path  # noqa: F401
import stage as build


class Manifest(unittest.TestCase):
    KEYS = {"id", "dataVersion", "source", "dirty", "builtAt", "bbox"}

    def test_full_build(self):
        m = build.manifest(None)
        self.assertEqual(set(m), self.KEYS)
        self.assertIsNone(m["bbox"])
        self.assertRegex(m["id"], r"^\d{8}T\d{6}Z$")
        self.assertEqual(m["dataVersion"], int((build.ROOT / "DATA_VERSION").read_text()))
        self.assertIsInstance(m["dirty"], bool)

    def test_stage_names_its_county(self):
        self.assertEqual(build.manifest(None, "la")["county"], "la")

    def test_limit_bbox_is_recorded_as_a_list(self):
        m = build.manifest((1, 2, 3, 4))
        self.assertEqual(m["bbox"], [1, 2, 3, 4])

    def test_id_and_built_at_are_the_same_instant(self):
        m = build.manifest(None)
        self.assertEqual(m["id"], re.sub(r"[-:]", "", m["builtAt"]).replace("+0000", "Z"))

    def test_no_git_leaves_source_unknown(self):
        with patch.object(build.subprocess, "run", side_effect=FileNotFoundError("git")):
            m = build.manifest(None)
        self.assertIsNone(m["source"])
        self.assertFalse(m["dirty"])


if __name__ == "__main__":
    unittest.main()
