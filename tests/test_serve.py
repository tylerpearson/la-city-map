"""tools/serve.py: per-build archive paths map to the one local build."""
import importlib.util
import unittest

from tests._path import ROOT

spec = importlib.util.spec_from_file_location("serve", ROOT / "tools/serve.py")
serve = importlib.util.module_from_spec(spec)
spec.loader.exec_module(serve)


class LocalPath(unittest.TestCase):
    def test_versioned_archives_map_to_data(self):
        self.assertEqual(serve.local_path("/data/v/20261204T182316Z/cells.pmtiles"), "/data/cells.pmtiles")
        self.assertEqual(serve.local_path("/data/v/x/parcels/1-2.pmtiles"), "/data/parcels/1-2.pmtiles")

    def test_other_paths_unchanged(self):
        self.assertEqual(serve.local_path("/data/meta.json"), "/data/meta.json")
        self.assertEqual(serve.local_path("/index.html"), "/index.html")


if __name__ == "__main__":
    unittest.main()
