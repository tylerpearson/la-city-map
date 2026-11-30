"""Roll-year guards: fetch.open_store stamps the store's year; build.load_parcels checks rows."""
import json
import tempfile
import zlib
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

from tests import _path  # noqa: F401
import build
import config
import fetch


class StoreYear(unittest.TestCase):
    def test_store_is_stamped_and_refuses_another_year(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "county.sqlite"
            with patch.object(fetch, "STORE", store):
                fetch.open_store().close()
                db = fetch.open_store()  # same year: opens again
                stamped = db.execute("SELECT value FROM store_meta WHERE key='roll_year'").fetchone()[0]
                db.close()
                self.assertEqual(stamped, str(config.ROLL_YEAR))
                with patch.object(config, "ROLL_YEAR", config.ROLL_YEAR + 1):
                    with self.assertRaises(SystemExit) as err:
                        fetch.open_store()
                self.assertIn(f"holds the {config.ROLL_YEAR} roll", str(err.exception))

    def test_unstamped_store_is_stamped_with_its_rows_year(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "county.sqlite"
            with patch.object(fetch, "STORE", store):
                db = fetch.open_store()
                db.execute("DELETE FROM store_meta")
                body = zlib.compress(json.dumps({"AIN": "1", "RollYear": str(config.ROLL_YEAR)}).encode())
                db.execute("INSERT INTO roll VALUES ('1', 1, ?)", (body,))
                db.close()
                with patch.object(config, "ROLL_YEAR", config.ROLL_YEAR + 1):
                    with self.assertRaises(SystemExit) as err:
                        fetch.open_store()
                self.assertIn(f"holds the {config.ROLL_YEAR} roll", str(err.exception))

    def test_url_follows_config(self):
        self.assertIn(f"Roll%20{config.ROLL_YEAR}/", fetch.ROLL_URL)


class FakeStore:
    def __init__(self, rows):
        self.rows = rows

    def roll(self):
        return iter(self.rows)


def row(year, ain="1234567890"):
    r = dict.fromkeys(fetch.ROLL_FIELDS)
    r.update(AIN=ain, TaxRateArea="00004", RollYear=year, isTaxableParcel="Y")
    return r


class RowYear(unittest.TestCase):
    RATES = {"00004": 1.1}

    def test_rows_from_another_year_stop_the_build(self):
        with self.assertRaises(SystemExit) as err:
            build.load_parcels(FakeStore([row("2025")]), self.RATES, None)
        self.assertIn("1 roll rows", str(err.exception))

    def test_missing_roll_year_is_a_mismatch(self):
        with self.assertRaises(SystemExit):
            build.load_parcels(FakeStore([row(None)]), self.RATES, None)

    def test_rows_outside_the_bbox_are_still_checked(self):
        with self.assertRaises(SystemExit):
            build.load_parcels(FakeStore([row("2025")]), self.RATES, (0, 0, 0, 0))

    def test_rows_from_the_configured_year_load(self):
        out, unplaced = build.load_parcels(FakeStore([row(str(config.ROLL_YEAR))]), self.RATES, None)
        self.assertEqual((list(out), list(unplaced)), ([], ["1234567890"]))  # no roll center

    def test_rows_with_a_center_load(self):
        r = row(str(config.ROLL_YEAR))
        r.update(CENTER_LON=-118.2, CENTER_LAT=34.1)
        out, unplaced = build.load_parcels(FakeStore([r]), self.RATES, None)
        self.assertEqual((list(out), unplaced), (["1234567890"], {}))


class Footprints(unittest.TestCase):
    """A row with no roll center becomes a parcel at its shape's centroid."""

    SQUARE = '{"type":"Polygon","coordinates":[[[0,0],[2,0],[2,2],[0,2],[0,0]]]}'

    def test_unplaced_row_is_placed_by_its_shape(self):
        store = SimpleNamespace(shapes=lambda: iter([("1", self.SQUARE), ("2", self.SQUARE), ("9", self.SQUARE)]))
        parcels = {"1": "placed"}
        placed = []
        keys = build.footprints(store, parcels, {"2": {"AIN": "2"}},
                                lambda r, c: placed.append((r["AIN"], c)) or "new")
        self.assertEqual(sorted(keys), ["1", "2"])
        self.assertEqual(parcels, {"1": "placed", "2": "new"})
        self.assertEqual(placed, [("2", (0.8, 0.8))])  # vertex mean, closing vertex included


if __name__ == "__main__":
    unittest.main()
