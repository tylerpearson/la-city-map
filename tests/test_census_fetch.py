"""census.fetch_tiger pages until the server holds nothing back, then checks the count."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tests import _path  # noqa: F401
import census

SOURCE = SimpleNamespace(state="06", county="075")


def page(n, exceeded):
    return {"features": [{"properties": {"GEOID": str(i)}} for i in range(n)],
            "properties": {"exceededTransferLimit": exceeded}}


class FetchTiger(unittest.TestCase):
    def test_pages_until_nothing_is_held_back(self):
        with patch.object(census.arcgis, "count", return_value=3), \
             patch.object(census.arcgis, "query", side_effect=[page(2, True), page(1, False)]) as query:
            out = census.fetch_tiger(SOURCE)
        self.assertEqual(len(out["features"]), 3)
        self.assertEqual(query.call_args_list[1].args[1]["resultOffset"], 2)

    def test_short_of_the_count_stops(self):
        with patch.object(census.arcgis, "count", return_value=5), \
             patch.object(census.arcgis, "query", side_effect=[page(2, True), page(1, False)]):
            with self.assertRaises(SystemExit):
                census.fetch_tiger(SOURCE)

    def test_rows_held_back_but_none_sent_stops(self):
        with patch.object(census.arcgis, "count", return_value=5), \
             patch.object(census.arcgis, "query", return_value=page(0, True)):
            with self.assertRaises(SystemExit):
                census.fetch_tiger(SOURCE)


if __name__ == "__main__":
    unittest.main()
