"""The county adapter interface (counties/base.py): the registry, the LA adapter's mapping, and a
synthetic two-county stage and merge (stage.py, merge.py) run end to end in a temporary directory."""
import dataclasses
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from tests import _path  # noqa: F401
import config
import counties
import merge
import search_index
import stage
from counties.base import CountyConfig, RollRecord
from counties.la import adapter as la
from counties.la import fetch as la_fetch
from counties.la.config import COUNTY as LA


class Registry(unittest.TestCase):
    def test_la(self):
        county = counties.get("la")
        self.assertIs(county.config, LA)
        self.assertIn("roll", county.fetch_targets)

    def test_unknown_county(self):
        with self.assertRaises(SystemExit):
            counties.get("nyc")
        with self.assertRaises(SystemExit):
            counties.config_of("nyc")

    def test_registry_is_the_regions_and_each_has_an_id_range(self):
        self.assertEqual(counties.REGISTRY, config.REGIONS)
        self.assertEqual(set(counties.ID_BASE), set(counties.REGISTRY))

    def test_config_of_reads_the_config_alone(self):
        self.assertIs(counties.config_of("la"), LA)

    def test_config_is_frozen(self):
        with self.assertRaises(dataclasses.FrozenInstanceError):
            LA.pre_year = 2000

    def test_la_buckets_tile_every_year(self):
        stage.check_config(LA)  # no SystemExit

    def test_gapped_buckets_refused(self):
        with self.assertRaises(SystemExit):
            stage.check_config(dataclasses.replace(LA, buckets=(("a", 0, 1975), ("b", 1977, 9999))))


def la_row(**over):
    r = dict.fromkeys(la_fetch.ROLL_FIELDS)
    r.update(AIN="5000", RollYear="2026", UseType="SFR", UseCode="0100", SQFTmain=1500, Roll_LandValue=400000,
             Roll_ImpValue=100000, netTaxableValue=493000, isTaxableParcel="Y", Roll_HomeOwnersExemp=7000,
             Roll_RealEstateExemp=0, Units=1, YearBuilt="1950", EffectiveYearBuilt="0000", Bedrooms=3,
             Bathrooms=2, Roll_LandBaseYear="1988", SitusHouseNo=4817, SitusFraction=None, SitusDirection=" ",
             SitusStreet="LOCKHAVEN AVE ", SitusUnit=None, SitusCity="LOS ANGELES CA", SitusZIP5="90041",
             CENTER_LON=-118.2, CENTER_LAT=34.1, TaxRateArea="00123")
    r.update(over)
    return r


class LAMapping(unittest.TestCase):
    RATES = {"00004": 1.2, "00123": 1.1}

    def test_fields(self):
        rec = la.record(la_row(), self.RATES)
        self.assertEqual(rec, RollRecord(
            pid="5000", roll_year=2026, use_group="sfr", house_use=True, sqft=1500, land=400000, imp=100000,
            net_taxable=493000, taxable=True, re_exempt=False, hox=True, units=1, yb=1950, eff_yb=0, beds=3,
            baths=2, base_year=1988, market_reset=True, house_no=4817, fraction="", direction=" ",
            street="LOCKHAVEN AVE ", unit="", city="Los Angeles", zip5="90041", center=(-118.2, 34.1),
            rate=1.1 / 100))

    def test_use_groups(self):
        for use_type, group in (("SFR", "sfr"), ("CND", "condo"), ("R-I", "res_income"), ("C/I", "ci"),
                                ("VAC", "other"), (None, "other")):
            with self.subTest(use_type=use_type):
                self.assertEqual(la.record(la_row(UseType=use_type), self.RATES).use_group, group)

    def test_unknowns(self):
        rec = la.record(la_row(RollYear=None, Roll_LandBaseYear="", YearBuilt=None, SQFTmain=None, SitusZIP5="9004",
                               CENTER_LON=None, TaxRateArea="99999", isTaxableParcel="N", UseCode="010C"),
                        self.RATES)
        self.assertEqual((rec.roll_year, rec.base_year, rec.yb, rec.sqft, rec.zip5, rec.center),
                         (None, None, None, 0, None, None))
        self.assertAlmostEqual(rec.rate, 0.012)  # the default rate area
        self.assertFalse(rec.taxable)
        self.assertFalse(rec.house_use)


# ---------- a synthetic county ----------

def square(x, y, d=0.0002):
    return json.dumps({"type": "Polygon", "coordinates": [[[x, y], [x + d, y], [x + d, y + d], [x, y + d], [x, y]]]},
                      separators=(",", ":"))


# Parcels each county's 2026 stage draws (region.json "parcels"), for the id range check.
PARCELS_2026 = {"la": 2_095_431, "sf": 154_174, "sd": 748_136, "sb": 837_988, "son": 187_057,
                "sj": 252_579, "cc": 378_278}


class IdRanges(unittest.TestCase):
    def test_every_county_reads_its_base_from_the_table(self):
        for cid in counties.REGISTRY:
            with self.subTest(cid):
                self.assertEqual(counties.get(cid).config.id_base, counties.ID_BASE[cid])

    def test_every_county_has_a_count(self):
        self.assertEqual(set(PARCELS_2026), set(counties.REGISTRY))

    def test_ranges_do_not_overlap(self):
        spans = sorted((counties.ID_BASE[c] + 1, counties.ID_BASE[c] + n, c) for c, n in PARCELS_2026.items())
        for (_, hi, a), (lo, _, b) in zip(spans, spans[1:]):
            self.assertLess(hi, lo, (a, b))

    def test_each_county_fits_its_span(self):
        bases = sorted(counties.ID_BASE.values())
        for a, b in zip(bases, bases[1:]):
            self.assertGreaterEqual(b - a, counties.ID_SPAN)
        for cid, n in PARCELS_2026.items():
            with self.subTest(cid):
                self.assertLess(n, counties.ID_SPAN)
                self.assertLessEqual(counties.get(cid).config.min_parcels, n)  # today's roll passes its floor

    def test_ids_fit_a_signed_32_bit_integer(self):
        self.assertLess(max(counties.ID_BASE.values()) + counties.ID_SPAN, 2 ** 31)


def make_config(cid, id_base):
    return dataclasses.replace(LA, id=cid, name=cid.upper(), id_base=id_base, latitude=0.0, min_parcels=0)


class Areas:
    def at(self, pt):
        return "Eastside" if pt[0] > 0.001 else "Westside"


class Inputs:
    perimeters = None
    areas = Areas()

    def __init__(self, recs, shapes):
        self.recs, self.shape_rows = recs, shapes

    def records(self):
        return iter(self.recs)

    def shapes(self):
        return iter(self.shape_rows)

    def close(self):
        pass


class County:
    fetch_targets = ()

    def __init__(self, cfg, x0, zip5):
        self.config = cfg
        recs, shapes = [], []
        # Six houses on the odd side of the 100 block, one condo pair sharing a lot, and one record
        # without a center (placed at its shape's centroid).
        for i, n in enumerate((101, 103, 105, 107, 109, 111)):
            recs.append(house(f"{cfg.id}-{n}", n, (x0 + i * 0.0003, 0.0001), zip5, by=1980 + i))
            shapes.append((f"{cfg.id}-{n}", square(x0 + i * 0.0003, 0.0)))
        for unit in ("1", "2"):
            pid = f"{cfg.id}-c{unit}"
            recs.append(dataclasses.replace(house(pid, 200, (x0, 0.01), zip5, by=2024), use_group="condo",
                                            house_use=False, unit=unit))
            shapes.append((pid, square(x0, 0.0099)))
        recs.append(house(f"{cfg.id}-nocenter", 300, None, zip5, by=2000))
        shapes.append((f"{cfg.id}-nocenter", square(x0, 0.02)))
        self.inputs = Inputs(recs, shapes)

    def fetch(self, only, workers):
        pass

    def open(self, store=None):
        return self.inputs


def house(pid, n, center, zip5, by):
    return RollRecord(pid=pid, roll_year=2026, use_group="sfr", house_use=True, sqft=1000, land=200000, imp=100000,
                      net_taxable=300000, taxable=True, re_exempt=False, hox=n % 4 == 1, units=1, yb=1950, eff_yb=None,
                      beds=2, baths=1, base_year=by, market_reset=True, house_no=n, fraction="", direction="",
                      street="ELM ST", unit="", city="Testville", zip5=zip5, center=center, rate=0.01)


class StageAndMerge(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.build, self.site = tmp / "build", tmp / "site"
        self.patches = [patch.object(stage, "BUILD", self.build), patch.object(merge, "SITE_DATA", self.site)]
        for p in self.patches:
            p.start()
        self.aa = County(make_config("aa", 0), 0.0, "11111")
        self.bb = County(make_config("bb", 1000), 1.0, "22222")
        with patch("sys.stderr"):
            stage.run_stage(self.aa)
            stage.run_stage(self.bb)

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self._tmp.cleanup()

    def merged(self, ids=("aa", "bb")):
        with patch("sys.stderr"):
            return merge.merge(ids)

    def test_stage_outputs_carry_the_region(self):
        d = self.build / "aa"
        feats = [json.loads(line) for line in (d / "parcels.ndjson").read_text().splitlines()]
        self.assertEqual(len(feats), 8)  # 9 parcels, the condo pair stacked on one footprint
        self.assertTrue(all(list(f["properties"])[-1] == "rg" and f["properties"]["rg"] == "aa" for f in feats))
        self.assertEqual(sorted(f["id"] for f in feats)[0], 1)
        cells = [json.loads(line) for line in (d / "cells.ndjson").read_text().splitlines()]
        self.assertTrue(all(list(c["properties"])[-1] == "rg" for c in cells))
        blocks = json.loads((d / "blocks/11111.json").read_text())
        self.assertEqual(list(blocks), ["elm-st-100-odd-11111"])
        block = blocks["elm-st-100-odd-11111"]
        self.assertEqual(list(block)[-1], "rg")
        self.assertTrue(all("rg" not in h for h in block["houses"]))

    def test_no_pid_in_any_output(self):
        for path in self.build.rglob("*"):
            if path.is_file():
                self.assertNotIn("aa-1", path.read_text(), path)

    def test_region_json(self):
        region = json.loads((self.build / "bb/region.json").read_text())
        self.assertEqual(region["id"], "bb")
        self.assertEqual(region["parcels"], 8)
        self.assertEqual(region["burned"], 0)
        self.assertEqual(region["areas"], {"Eastside": 9})
        self.assertEqual(region["bbox"], [1.0, 0.0001, 1.0015, 0.0201])  # the unplaced one at its centroid
        self.assertIn("prePct", region["byKind"]["h"])
        self.assertEqual(json.loads((self.build / "bb/build.json").read_text())["county"], "bb")

    def test_ids_are_offset_by_region(self):
        ids = [json.loads(line)["id"] for line in (self.build / "bb/parcels.ndjson").read_text().splitlines()]
        self.assertTrue(all(1000 < i < 1100 for i in ids))

    def test_merge(self):
        meta = self.merged()
        self.assertEqual([r["id"] for r in meta["regions"]], ["aa", "bb"])
        self.assertNotIn("areas", meta["regions"][0])
        self.assertEqual(set(meta["build"]["regions"]), {"aa", "bb"})
        self.assertIsNone(meta["build"]["bbox"])
        self.assertEqual(sorted(str(p.relative_to(self.site / "blocks")) for p in (self.site / "blocks").rglob("*.json")),
                         ["aa/11111.json", "bb/22222.json"])
        index = json.loads((self.site / "search/index.json").read_text())
        self.assertEqual(index["areas"], ["Eastside", "Westside"])  # tie on count: by name
        self.assertEqual(index["regions"], ["aa", "bb"])
        entries = json.loads((self.site / "search/el.json").read_text())
        self.assertEqual(len(entries), 18)
        self.assertEqual(entries, sorted(entries, key=lambda e: e[0]))
        self.assertEqual(Counter(e[3] for e in entries), Counter({0: 9, 1: 9}))  # each entry's region
        self.assertEqual(Counter(e[4] for e in entries), Counter({0: 11, 1: 7}))  # Eastside: 9 in bb, 2 in aa
        self.assertEqual(search_index.find_shard("101 Elm St", set(index["shards"])), "el")
        manifest = json.loads((self.build / "build.json").read_text())
        self.assertEqual(manifest["id"], meta["build"]["id"])

    def test_blocks_are_linked_not_rewritten(self):
        self.merged()
        a, b = self.build / "aa/blocks/11111.json", self.site / "blocks/aa/11111.json"
        self.assertEqual(a.read_text(), b.read_text())
        with patch("sys.stderr"):
            stage.run_stage(self.aa)  # a rebuilt stage leaves the merged copy alone until the next merge
        self.assertEqual(json.loads(b.read_text()).keys(), json.loads(a.read_text()).keys())

    def test_merge_refuses_a_missing_stage(self):
        with self.assertRaises(SystemExit):
            self.merged(("aa", "cc"))

    def test_merge_refuses_another_data_version(self):
        path = self.build / "bb/build.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), "dataVersion": 1}))
        with self.assertRaises(SystemExit):
            self.merged()

    def test_regions_can_share_a_zip_and_a_block_key(self):
        with patch("sys.stderr"):
            stage.run_stage(County(make_config("bb", 1000), 1.0, "11111"))
        self.merged()
        a, b = (json.loads((self.site / f"blocks/{rid}/11111.json").read_text()) for rid in ("aa", "bb"))
        self.assertEqual(list(a), ["elm-st-100-odd-11111"])
        self.assertEqual(list(a), list(b))
        self.assertEqual((a["elm-st-100-odd-11111"]["rg"], b["elm-st-100-odd-11111"]["rg"]), ("aa", "bb"))

    def test_merge_drops_old_block_files(self):
        stale = self.site / "blocks/99999.json"
        stale.parent.mkdir(parents=True)
        stale.write_text("{}")
        self.merged()
        self.assertFalse(stale.exists())

    def test_merge_refuses_a_block_in_another_regions_file(self):
        path = self.build / "bb/blocks/22222.json"
        path.write_text(json.dumps({k: {**v, "rg": "aa"} for k, v in json.loads(path.read_text()).items()}))
        with self.assertRaises(SystemExit) as err:
            self.merged()
        self.assertIn("blocks/bb/22222.json", str(err.exception))

    def test_merge_refuses_a_region_twice(self):
        with self.assertRaises(SystemExit) as err:
            self.merged(("aa", "aa"))
        self.assertIn("more than once", str(err.exception))

    def test_merge_refuses_overlapping_ids(self):
        with patch("sys.stderr"):
            stage.run_stage(County(make_config("bb", 0), 1.0, "22222"))
        with self.assertRaises(SystemExit) as err:
            self.merged()
        self.assertIn("overlap", str(err.exception))

    def test_a_full_stage_below_its_parcel_floor_stops(self):
        short = County(dataclasses.replace(make_config("aa", 0), min_parcels=100), 0.0, "11111")
        with patch("sys.stderr"), self.assertRaises(SystemExit) as err:
            stage.run_stage(short)
        self.assertIn("min_parcels", str(err.exception))

    def test_roll_year_mismatch_refused(self):
        bad = County(make_config("aa", 0), 0.0, "11111")
        bad.inputs.recs[0] = dataclasses.replace(bad.inputs.recs[0], roll_year=2025)
        with self.assertRaises(SystemExit), patch("sys.stderr"):
            stage.run_stage(bad)


if __name__ == "__main__":
    unittest.main()
