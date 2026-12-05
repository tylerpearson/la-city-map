"""LA fetch completeness: stripes page until the server holds nothing back, each source is checked
against the service's count, and a stage refuses a store that is unfinished or unchecked."""
import json
import sqlite3
import tempfile
import threading
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from tests import _path  # noqa: F401
from counties.la import adapter
from counties.la import fetch
from counties.la import reasons


def roll_page(first, n, exceeded):
    feats = [{"attributes": {**dict.fromkeys(fetch.ROLL_FIELDS), "AIN": str(i), "OBJECTID": i}}
             for i in range(first, first + n)]
    return {"features": feats, "exceededTransferLimit": exceeded}


class TempStore(unittest.TestCase):
    """A fresh LA store in a temp dir, with fetch.STORE pointed at it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "county.sqlite"
        patcher = patch.object(fetch, "STORE", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.db = fetch.open_store()
        self.addCleanup(self.db.close)

    def progress(self, name, stripe=0, hi=10_000, last=0, done=0):
        self.db.execute("INSERT INTO progress VALUES (?, ?, ?, ?, ?)", (name, stripe, hi, last, done))

    def rows(self, name, n, first=1):
        self.db.executemany(f"INSERT INTO {name} VALUES (?, ?, ?)", [(str(i), i, b"") for i in range(first, first + n)])

    def run_stripe(self, name, pages):
        counter = Counter({name: 0})
        with patch.object(fetch.arcgis, "query", side_effect=pages):
            fetch.run_stripe(self.db, threading.Lock(), name, 0, 10_000, 0, counter)
        return counter


class Paging(TempStore):
    def test_pages_past_a_server_cap_below_page(self):
        # The old rule (len(feats) < PAGE) stopped after the first 500.
        self.progress("roll")
        self.run_stripe("roll", [roll_page(1, 500, True), roll_page(501, 500, True), roll_page(1001, 200, False)])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM roll").fetchone()[0], 1200)
        self.assertEqual(self.db.execute("SELECT last, done FROM progress WHERE source='roll'").fetchone(), (1200, 1))

    def test_rows_held_back_but_none_sent_stops(self):
        self.progress("roll")
        with self.assertRaises(SystemExit):
            self.run_stripe("roll", [roll_page(1, 0, True)])

    def test_a_feature_without_a_shape_is_counted_as_skipped(self):
        self.progress("shapes")
        page = {"features": [{"properties": {"AIN": "1", "OBJECTID": 1}, "geometry": None}],
                "properties": {"exceededTransferLimit": False}}
        counter = self.run_stripe("shapes", [page])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM shapes").fetchone()[0], 0)
        self.assertEqual(counter["shapes skipped"], 1)


class Verify(TempStore):
    def test_a_matching_count_is_recorded(self):
        self.progress("roll", done=1)
        self.rows("roll", 3)
        with patch.object(fetch.arcgis, "count", return_value=3), patch("sys.stderr"):
            fetch.verify(self.db, "roll")
        problems = fetch.store_problems(self.db)
        self.assertFalse([p for p in problems if p.startswith("roll")])
        check = json.loads(self.db.execute("SELECT value FROM store_meta WHERE key='verified_roll'").fetchone()[0])
        self.assertEqual(check["stored"], 3)

    def test_a_short_roll_stops(self):
        self.progress("roll", done=1)
        self.rows("roll", 3)
        with patch.object(fetch.arcgis, "count", return_value=4):
            with self.assertRaises(SystemExit) as err:
                fetch.verify(self.db, "roll")
        self.assertIn("3 rows", str(err.exception))
        self.assertIn("counts 4", str(err.exception))

    def test_shapes_within_slack_pass(self):
        self.progress("shapes", done=1)
        self.rows("shapes", 999)
        with patch.object(fetch.arcgis, "count", return_value=1000), patch("sys.stderr"):
            fetch.verify(self.db, "shapes")

    def test_count_is_bounded_by_the_stripes(self):
        self.progress("roll", stripe=0, hi=500, done=1)
        self.progress("roll", stripe=1, hi=900, done=1)
        with patch.object(fetch.arcgis, "count", return_value=0) as count, patch("sys.stderr"):
            fetch.verify(self.db, "roll")
        self.assertEqual(count.call_args.args[1], f"({fetch.config.ROLL_WHERE}) AND OBJECTID <= 900")


class StoreProblems(TempStore):
    def test_unfinished_unchecked_and_changed(self):
        self.progress("roll", done=0)
        self.progress("shapes", done=1)
        self.rows("shapes", 2)
        self.assertEqual(fetch.store_problems(self.db), ["roll: the fetch has not finished",
                                                         "shapes: never checked against the service's count"])
        with patch.object(fetch.arcgis, "count", return_value=2), patch("sys.stderr"):
            fetch.verify(self.db, "shapes")
        self.rows("shapes", 1, first=3)  # a row inserted after the check
        self.assertIn("shapes: 3 rows, 2 when checked", fetch.store_problems(self.db))

    def test_a_store_from_before_store_meta(self):
        legacy = self.path.with_name("legacy.sqlite")
        db = sqlite3.connect(legacy)
        db.execute("CREATE TABLE roll (ain TEXT PRIMARY KEY, oid INTEGER, data BLOB)")
        db.execute("CREATE TABLE shapes (ain TEXT PRIMARY KEY, oid INTEGER, data BLOB)")
        db.execute("CREATE TABLE progress (source TEXT, stripe INTEGER, hi INTEGER, last INTEGER, done INTEGER)")
        db.executemany("INSERT INTO progress VALUES (?, 0, 10, 10, 1)", [("roll",), ("shapes",)])
        db.commit()
        db.close()
        ro = sqlite3.connect(f"file:{legacy}?mode=ro", uri=True)
        self.addCleanup(ro.close)
        problems = fetch.store_problems(ro)
        self.assertEqual(len(problems), 2)
        self.assertTrue(all("never checked" in p for p in problems))


class AdapterRefuses(TempStore):
    def test_an_unfinished_store_stops_the_stage(self):
        self.progress("roll", done=0)
        with patch.object(adapter, "_require", lambda rel, target: Path(rel)), \
             patch.object(adapter.tra, "load_rates", return_value={}), \
             patch.object(adapter.fire.Perimeters, "load", return_value=None), \
             patch.object(adapter.areas.Areas, "load", return_value=None):
            with self.assertRaises(SystemExit) as err:
                adapter.Inputs(self.path)
        self.assertIn("fetch.py --county la", str(err.exception))


class ReasonCodes(TempStore):
    def test_a_portal_on_another_roll_stops(self):
        body = json.dumps({"Parcel": {"AIN": "1", "CurrentRoll_BaseYear": "2027",
                                      "CurrentRoll_LandReasonCode": "T"}}).encode()
        with self.assertRaises(SystemExit):
            reasons.parse(body)

    def test_an_unfinished_fetch_stops_the_stage(self):
        reasons.ensure_table(self.db)
        with self.assertRaises(SystemExit):
            reasons.load(self.db)
        self.db.execute("INSERT INTO reasons VALUES ('1', 'P', 'P', 2025)")
        with self.assertRaises(SystemExit):
            reasons.verify(self.db, ["1", "2"])
        with self.assertRaises(SystemExit):
            reasons.load(self.db)
        reasons.verify(self.db, ["1"])
        self.assertEqual(reasons.load(self.db), {"1": "P"})


class CheckRateAreas(unittest.TestCase):
    def test_none_unknown(self):
        self.assertIsNone(adapter.check_rate_areas(Counter(), 0))

    def test_over_limit_stops(self):
        with self.assertRaises(SystemExit) as err:
            adapter.check_rate_areas(Counter({"99999": 2}), 0)
        self.assertIn("99999", str(err.exception))

    def test_at_limit_let_through(self):
        with patch("sys.stderr"):
            self.assertIsNone(adapter.check_rate_areas(Counter({"99999": 2}), 2))


if __name__ == "__main__":
    unittest.main()
