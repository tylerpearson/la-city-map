"""Roll-year guards: the LA fetch stamps its store's year; stage.load_parcels checks every record."""
import json
import tempfile
import zlib
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

from tests import _path  # noqa: F401
import stage
from counties.la import adapter as la
from counties.la import config
from counties.la import fetch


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


RATES = {"00004": 1.1}


class FakeInputs:
    """counties.base.CountyInputs over LA roll rows."""
    perimeters = None

    def __init__(self, rows):
        self.rows = rows

    def records(self):
        return (la.record(r, RATES) for r in self.rows)


def row(year, ain="1234567890"):
    r = dict.fromkeys(fetch.ROLL_FIELDS)
    r.update(AIN=ain, TaxRateArea="00004", RollYear=year, isTaxableParcel="Y")
    return r


def load(rows, bbox=None):
    return stage.load_parcels(FakeInputs(rows), config.COUNTY, bbox)


class RowYear(unittest.TestCase):
    def test_rows_from_another_year_stop_the_build(self):
        with self.assertRaises(SystemExit) as err:
            load([row("2025")])
        self.assertIn("1 la roll rows", str(err.exception))

    def test_missing_roll_year_is_a_mismatch(self):
        with self.assertRaises(SystemExit):
            load([row(None)])

    def test_rows_outside_the_bbox_are_still_checked(self):
        with self.assertRaises(SystemExit):
            load([row("2025")], (0, 0, 0, 0))

    def test_rows_from_the_configured_year_load(self):
        out, unplaced = load([row(str(config.ROLL_YEAR))])
        self.assertEqual((list(out), list(unplaced)), ([], ["1234567890"]))  # no roll center

    def test_rows_with_a_center_load(self):
        r = row(str(config.ROLL_YEAR))
        r.update(CENTER_LON=-118.2, CENTER_LAT=34.1)
        out, unplaced = load([r])
        self.assertEqual((list(out), unplaced), (["1234567890"], {}))


class Footprints(unittest.TestCase):
    """A row with no roll center becomes a parcel at its shape's centroid."""

    SQUARE = '{"type":"Polygon","coordinates":[[[0,0],[2,0],[2,2],[0,2],[0,0]]]}'

    def test_unplaced_row_is_placed_by_its_shape(self):
        inputs = SimpleNamespace(shapes=lambda: iter([("1", self.SQUARE), ("2", self.SQUARE), ("9", self.SQUARE)]))
        parcels = {"1": "placed"}
        placed = []
        keys = stage.footprints(inputs, parcels, {"2": SimpleNamespace(pid="2")},
                                lambda r, c: placed.append((r.pid, c)) or "new")
        self.assertEqual(sorted(keys), ["1", "2"])
        self.assertEqual(parcels, {"1": "placed", "2": "new"})
        self.assertEqual(placed, [("2", (0.8, 0.8))])  # vertex mean, closing vertex included


if __name__ == "__main__":
    unittest.main()
