"""arcgis: error bodies are retried, counts are read, truncation is seen in both places."""
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from tests import _path  # noqa: F401
import arcgis
from tests.test_net import FakeResponse


class Exceeded(unittest.TestCase):
    def test_top_level(self):
        self.assertTrue(arcgis.exceeded({"exceededTransferLimit": True}))

    def test_under_properties(self):
        self.assertTrue(arcgis.exceeded({"properties": {"exceededTransferLimit": True}}))

    def test_absent(self):
        self.assertFalse(arcgis.exceeded({"features": []}))

    def test_false(self):
        self.assertFalse(arcgis.exceeded({"exceededTransferLimit": False, "properties": {}}))


@patch("sys.stderr")
@patch("net.time.sleep")
@patch("urllib.request.urlopen")
class Query(unittest.TestCase):
    def test_error_body_is_retried(self, urlopen, sleep, _):
        urlopen.side_effect = [FakeResponse(b'{"error": {"code": 500}}'), FakeResponse(b'{"features": []}')]
        self.assertEqual(arcgis.query("https://example.test/query", {"f": "json"}), {"features": []})
        self.assertEqual(urlopen.call_count, 2)

    def test_count(self, urlopen, sleep, _):
        urlopen.return_value = FakeResponse(b'{"count": 42}')
        self.assertEqual(arcgis.count("https://example.test/query", "1=1"), 42)
        sent = parse_qs(urlsplit(urlopen.call_args.args[0].full_url).query)
        self.assertEqual((sent["returnCountOnly"], sent["where"]), (["true"], ["1=1"]))


if __name__ == "__main__":
    unittest.main()
