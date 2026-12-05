"""tools/check_build.py: the publish gate refuses data that is not one full multi-region build matching
HEAD."""
import contextlib
import io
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


def figures(houses, value, paid, at_market, comps, over, premium):
    """A region's meta.json figures that the gate's PLAUSIBLE ratios read."""
    return {"totals": {"houses": houses, "paid": paid, "atMarket": at_market, "marketValue": value,
                       "over": {"houses": over}},
            "byKind": {"h": {"count": houses}}, "comps": comps,
            "quality": {"nonMarket": 2, "built": 1}, "premium": premium,
            "billByYear": {"median": [None, 1000, 4000, 10000]}}


LA_FIGURES = figures(1000, 1_300_000_000, 8_200_000, 15_300_000, 73, 58, {"new": 7.45, "old": 1.27})
SF_FIGURES = figures(500, 970_000_000, 6_200_000, 11_400_000, 17, 57, {"new": 9.9, "old": 2.5})
META = {"build": {"id": BID, "dataVersion": 3, "bbox": None, "dirty": False,
                  "regions": {"la": {"stage": "L1"}, "sf": {"stage": "S1"}}},
        "regions": [{"id": "la", "parcels": 10, **LA_FIGURES}, {"id": "sf", "parcels": 5, **SF_FIGURES}]}


def with_la(**changes):
    """META with LA's region figures changed: totals keys merge into totals, others replace."""
    totals = {**LA_FIGURES["totals"], **changes.pop("totals", {})}
    return {**META, "regions": [{**META["regions"][0], "totals": totals, **changes}, META["regions"][1]]}


class Gate(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        site = Path(self._tmp.name)
        self.build = site / "build"
        (self.build / "sf").mkdir(parents=True)
        (self.build / "la").mkdir()
        self.write_tiles("la", [{"addr": "1 Elm St", "tax": 900, "rg": "la"}])
        self.write_tiles("sf", [{"addr": "1 Pine St", "rg": "sf"}])
        self.validate({"build": "S1", "checks": {"levyPct": True}})
        self.validate({"build": "L1", "checks": {"zips": True}}, rid="la")
        self.data = site / "data"
        self.content = site / "content"
        self.tour = self.content / "la" / "tour.json"
        for d in (self.data / "parcels", self.data / "blocks/la", self.data / "blocks/sf", self.data / "search", self.tour.parent,
                  self.content / "sf"):
            d.mkdir(parents=True)
        (self.content / "regions.json").write_text(json.dumps({"regions": [{"id": "la"}, {"id": "sf"}]}))
        self.clock = 1_000_000
        # The documented order: build, tiles, census, fairness.
        self.write("meta.json", META)
        self.write("search/index.json", {"shards": ["elm"], "regions": ["la", "sf"]})
        self.write("search/elm.json", [])
        self.write("parcels/1-2.pmtiles", b"x")
        self.write("parcels/index.json", {"build": BID, "archives": ["1-2"]})
        self.write("cells.pmtiles", b"x")
        self.write("tracts.geojson", {"features": [{"properties": {"rg": "la"}}, {"properties": {"rg": "sf"}}]})
        self.write("fairness.json", {"build": BID, "regions": {"la": {}, "sf": {}}})
        self.write("blocks/la/90001.json", {STOP: {"rg": "la"}})
        self.write("blocks/sf/94109.json", {SF_STOP: {"rg": "sf"}})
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

    def write_figures(self, meta):
        """Rewrite meta.json without making it newer than the files built after it."""
        self.write("meta.json", meta)
        os.utime(self.data / "meta.json", (1, 1))

    def write_tiles(self, rid, props):
        """The region's parcels.ndjson, one Feature per props."""
        (self.build / rid / "parcels.ndjson").write_text("".join(
            json.dumps({"type": "Feature", "id": i, "geometry": None, "properties": p}) + "\n"
            for i, p in enumerate(props, 1)))

    def validate(self, report, rid="sf"):
        (self.build / rid / "validation.json").write_text(json.dumps(report))

    def check(self, version=3, accept=()):
        return check_build.check(self.data, version, build_dir=self.build, accept=accept)

    def errors(self):
        return self.check()[0]

    def assertNotRefused(self, text):
        errors = self.errors()
        self.assertFalse(any(text in e for e in errors), errors)

    def assertRefused(self, text):
        errors = self.errors()
        self.assertTrue(any(text in e for e in errors), errors)

    def test_one_full_build_passes(self):
        self.assertEqual(self.check(), ([], []))

    def test_tour_stop_with_a_burned_lot(self):
        self.write("blocks/la/90001.json", {STOP: {"rg": "la", "houses": [{"addr": "1 Elm St"},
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
        self.assertEqual(self.check(4)[0][0],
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
        self.assertRefused(f"tour stop {STOP} is not in blocks/sf/90001.json")
        self.write("blocks/sf/90001.json", {STOP: {"rg": "la"}})
        self.assertRefused(f"tour stop {STOP} is in region 'la', not sf")

    def test_each_region_needs_a_tour(self):
        (self.content / "sf" / "tour.json").unlink()
        self.assertRefused("content/sf/tour.json is missing or is not")

    def test_dirty_build_only_warns(self):
        self.write("meta.json", {**META, "build": {**META["build"], "dirty": True, "source": "abc"}})
        for name in ("parcels/index.json", "cells.pmtiles", "tracts.geojson", "fairness.json"):
            os.utime(self.data / name, (self.clock + 10, self.clock + 10))
        errors, warnings = self.check()
        self.assertEqual(errors, [])
        self.assertIn("uncommitted pipeline changes on abc", warnings[0])

    def test_tour_stop_not_in_its_zip_file(self):
        self.write("blocks/la/90001.json", {"s-elm-st-100-even-90001": {"rg": "la"}})
        self.assertRefused(f"tour stop {STOP} is not in blocks/la/90001.json")

    def test_tour_stop_needs_its_exact_key(self):
        self.write_tour(["elm-st-100-even-90001"])
        self.assertRefused("tour stop elm-st-100-even-90001 is not in blocks/la/90001.json")

    def test_tour_stop_in_a_zip_with_no_file(self):
        self.write_tour(["n-elm-st-100-even-90002"])
        self.assertRefused("is not in blocks/la/90002.json")

    def test_tour_missing_or_malformed(self):
        for body in ("{", "[]", '{"stops": [{}]}'):
            with self.subTest(body=body):
                self.tour.write_text(body)
                self.assertRefused("content/la/tour.json is missing or is not")
        self.tour.unlink()
        self.assertRefused("content/la/tour.json is missing or is not")


    # What public block and search files may hold.

    def test_unlisted_house_key(self):
        self.write("blocks/la/90001.json", {STOP: {"rg": "la", "houses": [{"addr": "1 Elm St", "pid": "x"}]}})
        self.assertRefused(f"blocks/la/90001.json: {STOP} has house key 'pid', not in blocks.HOUSE_PROPS")

    def test_unlisted_block_key(self):
        self.write("blocks/la/90001.json", {STOP: {"rg": "la", "debug": 1}})
        self.assertRefused(f"blocks/la/90001.json: {STOP} has key 'debug', not in blocks.FACE_KEYS")

    def test_long_search_entry(self):
        self.write("search/elm.json", [["1 Elm St", 0, 0, 0, 1, None, "h", 1, 2, 3, 4, 5, 6, 7, 8, 9]])
        self.assertRefused("search/elm.json: an entry has 16 fields; search_index.ENTRY_FIELDS has 15")

    def test_parcel_number_in_a_string_is_refused_unprinted(self):
        self.write("blocks/la/90001.json", {STOP: {"rg": "la", "houses": [{"addr": "1234-567-890 Elm St"}]}})
        self.assertRefused(f"blocks/la/90001.json: a parcel-number-shaped value in {STOP}")
        self.assertFalse(any("1234" in e for e in self.errors()))
        self.write("blocks/la/90001.json", {STOP: {"rg": "la"}})
        self.write("search/elm.json", [["1234567890 Elm St", 0, 0, 0]])
        self.assertRefused("search/elm.json: a parcel-number-shaped value in an entry")

    def test_every_county_parcel_number_shape(self):
        pids = {"la": ("1234-567-890", "1234567890"), "sf": ("3512-001", "3512A-001B", "3512001"),
                "sd": ("498-260-39-00", "4982603900"),
                "sb": ("0108-291-07", "010829107", "0108-291-07-0-000", "0108291070000"),
                "cc": ("123-456-789", "123456789"), "son": ("010-123-045", "010123045"),
                "sj": ("123-456-78", "12345678")}
        self.assertEqual(set(pids), set(check_build.counties.REGISTRY))
        for rid, shapes in pids.items():
            pattern = check_build.parcel_shapes([rid])
            for pid in shapes:
                with self.subTest(rid=rid, pid=pid):
                    self.assertTrue(check_build.parcel_shaped("addr", f"10 Elm St #{pid}", pattern))
                    self.assertTrue(check_build.parcel_shaped("addr", pid, pattern))

    def test_legit_strings_pass(self):
        every = check_build.parcel_shapes(check_build.counties.REGISTRY)
        for text in ("12345 Ventura Blvd, Los Angeles", "1640 Chase Ln B, El Cajon", "92020-8306",
                     "2024-01-15", "1 1/2 Main St", "Near Fontana", "123456 Rd 7"):
            with self.subTest(text=text):
                self.assertFalse(check_build.parcel_shaped("addr", text, every))

    def test_legit_slugs_pass(self):
        # A street number then the hundred: San Joaquin's 3-3-2 reads "395-12300" as a mixed form.
        every = check_build.parcel_shapes(check_build.counties.REGISTRY)
        for slug in ("n-elm-st-12300-even-91709", "hwy-395-12300-odd-92301", "21st-st-3400-even-94110"):
            with self.subTest(slug=slug):
                self.assertFalse(every.in_slug(slug))
                self.assertFalse(check_build.parcel_shaped("blk", slug, every))

    def test_parcel_number_after_a_hyphen(self):
        la = check_build.parcel_shapes(["la"])
        for text in ("APN-1234-567-890", "foo-1234567890", "12-1234-567-890"):
            with self.subTest(text=text):
                self.assertTrue(check_build.parcel_shaped("addr", text, la))
        for slug in ("apn-1234-567-890", "foo-1234567890-odd-90001", "12-1234-567-890"):
            with self.subTest(slug=slug):
                self.assertTrue(check_build.parcel_shaped("blk", slug, la))

    def test_parcel_number_in_a_block_key_or_label(self):
        key = "apn-1234-567-890-st-100-even-90001"
        self.write("blocks/la/90001.json", {STOP: {"rg": "la"}, key: {"rg": "la"}})
        self.assertRefused("blocks/la/90001.json: a parcel-number-shaped block key")
        self.assertFalse(any("1234" in e for e in self.errors()))
        self.write("blocks/la/90001.json", {STOP: {"rg": "la"}})
        self.write("search/elm.json", [["100 Apn-1234-567-890 St", 0, 0, 0]])
        self.assertRefused("search/elm.json: a parcel-number-shaped value in an entry")
        self.write("search/elm.json", [["100 Elm St", 0, 0, 0, None, key]])
        self.assertRefused("search/elm.json: a parcel-number-shaped value in an entry")

    def test_parcel_number_in_a_tile_prop(self):
        self.write_tiles("la", [{"addr": "1 Elm St", "rg": "la"}, {"addr": "Elm St #1234-567-890", "rg": "la"}])
        self.assertRefused("la parcels.ndjson line 2: a parcel-number-shaped tile prop")
        self.assertFalse(any("1234" in e for e in self.errors()))
        self.write_tiles("la", [{"addr": "Elm St", "units": 12345678, "rg": "la"}])
        self.assertRefused("la parcels.ndjson line 1")
        self.write_tiles("la", [{"addr": "Elm St", "tax": 12_345_678, "gap": 10_000_000, "rg": "la"}])
        self.assertNotRefused("parcels.ndjson")

    def test_tiles_must_be_there_to_check(self):
        (self.build / "la" / "parcels.ndjson").unlink()
        self.assertRefused("no la parcels.ndjson in")

    def test_a_number_is_checked_by_its_own_countys_shape(self):
        # An eight-digit unit number reads as an SJ parcel number, not an LA one.
        self.assertFalse(check_build.parcel_shaped("addr", "1 Mayfield Ave #12345678", check_build.parcel_shapes(["la"])))
        self.assertTrue(check_build.parcel_shaped("addr", "1 Mayfield Ave #12345678", check_build.parcel_shapes(["sj"])))

    def test_long_integers_outside_dollar_fields(self):
        la = check_build.parcel_shapes(["la"])
        self.assertTrue(check_build.parcel_shaped("sqft", 4982603900, la))
        self.assertTrue(check_build.parcel_shaped(None, 12345678, la))
        self.assertFalse(check_build.parcel_shaped("tv", 1_990_702_332, la))  # a tower's taxable value
        self.assertFalse(check_build.parcel_shaped("tax", 123_456_789, la))   # a bill in cents would pass too
        self.assertFalse(check_build.parcel_shaped("hundred", 41700, la))
        self.assertFalse(check_build.parcel_shaped("lon", -118.123456, la))
        self.assertFalse(check_build.parcel_shaped("hox", True, la))
        self.assertFalse(check_build.parcel_shaped("mkt", 13_251_000, la))  # a $13M house
        self.assertTrue(check_build.parcel_shaped("units", 12_345_678, la))
        self.assertTrue(check_build.parcel_shaped("by", 12_345_678, la))

    def test_every_published_dollar_prop_is_exempt(self):
        # The dollar props each schema publishes; anything else in whole dollars must join them.
        published = set(check_build.blocks.HOUSE_PROPS) | set(check_build.search_index.ENTRY_FIELDS)
        self.assertEqual(published & {"tax", "tv", "mkt", "mktTax", "gap"}, set(check_build.parcels.DOLLAR_PROPS))

    def test_nested_and_integer_parcel_numbers_are_refused(self):
        self.write("blocks/la/90001.json", {STOP: {"rg": "la", "premium": {"new": 1.0, "old": [4982603900]}}})
        self.assertRefused(f"blocks/la/90001.json: a parcel-number-shaped value in {STOP}")
        self.write("blocks/la/90001.json", {STOP: {"rg": "la", "houses": [{"addr": "1 Elm St", "yb": 123456789}]}})
        self.assertRefused(f"blocks/la/90001.json: a parcel-number-shaped value in {STOP}")
        self.write("blocks/la/90001.json", {STOP: {"rg": "la"}})
        self.write("search/elm.json", [["1 Elm St", 0, 0, 0, None, None, "h", 900, 75000, 1975, None, 12345678]])
        self.assertRefused("search/elm.json: a parcel-number-shaped value in an entry")

    def test_large_dollar_values_pass(self):
        self.write("blocks/la/90001.json", {STOP: {"rg": "la", "houses": [
            {"addr": "1 Elm St", "tv": 1_990_702_332, "tax": 23_000_000, "gap": 10_000_000},
            {"addr": "100 N Hudson Ave", "tv": 2_400_000, "mkt": 13_251_000, "mktTax": 160_000}]}})
        self.write("search/elm.json", [["1 Elm Tower, Los Angeles", -118.25, 34.05, 0, 3, None, "c", 23_000_000,
                                         1_990_702_332, 2019, 25_000_000]])
        self.assertEqual(self.check(), ([], []))

    def test_entry_citing_no_region(self):
        self.write("search/elm.json", [["1 Elm St", 0, 0, 2]])
        self.assertRefused("search/elm.json: an entry cites no region of this build")
        self.write("search/elm.json", [["1 Elm St", 0, 0]])
        self.assertRefused("search/elm.json: an entry cites no region of this build")

    def test_block_directory_of_no_region(self):
        (self.data / "blocks/sd").mkdir()
        self.write("blocks/sd/92101.json", {})
        self.assertRefused("blocks/sd/92101.json: sd is not a region of this build")

    def test_block_file_outside_a_region_directory(self):
        self.write("blocks/90001.json", {STOP: {"rg": "la"}})
        self.assertRefused("blocks/90001.json is outside a region's directory")

    def test_search_regions_must_be_the_builds(self):
        self.write("search/index.json", {"shards": ["elm"], "regions": ["sf", "la"]})
        self.assertRefused("search/index.json regions are ['sf', 'la'], meta.json lists ['la', 'sf']")

    def test_tour_stop_in_another_regions_directory(self):
        self.write("blocks/sf/90001.json", {STOP: {"rg": "sf"}})
        (self.data / "blocks/la/90001.json").unlink()
        self.assertRefused(f"tour stop {STOP} is not in blocks/la/90001.json")

    def test_listed_house_keys_pass(self):
        self.write("blocks/la/90001.json", {STOP: {"rg": "la", "street": "N Elm St",
                                                 "houses": [{"addr": "101 N Elm St", "tv": 420000}]}})
        self.assertEqual(self.check(), ([], []))

    # Each region's figures.

    def test_rate_in_percent(self):
        self.write_figures(with_la(totals={"atMarket": 100 * LA_FIGURES["totals"]["atMarket"],
                                                "paid": 100 * LA_FIGURES["totals"]["paid"]}))
        self.assertRefused("region la: rate 1.177 is outside 0.0095-0.025; check the build, or deploy with PROP13_ACCEPT=la")

    def test_every_house_recent(self):
        self.write_figures(with_la(comps=1000, totals={"paid": LA_FIGURES["totals"]["atMarket"]}))
        self.assertRefused("region la: comps 1 is outside")
        self.assertRefused("region la: paidShare 1 is outside")

    def test_every_dollar_rescaled(self):
        totals = {k: 100 * LA_FIGURES["totals"][k] for k in ("paid", "atMarket", "marketValue")}
        self.write_figures(with_la(totals=totals))
        self.assertRefused("region la: meanValue 1.3e+08 is outside")
        self.assertNotRefused("region la: rate")
        self.assertNotRefused("region la: paidShare")

    def test_no_estimate_counts_only_the_reasons(self):
        # nonMarket and fewComps houses keep an estimate: 1 of 1,000 houses has none, not 1,002.
        self.write_figures(with_la(quality={"nonMarket": 30, "fewComps": 900, "built": 1}))
        self.assertEqual(self.errors(), [])
        self.write_figures(with_la(quality={"nonMarket": 0, "comps": 60}))
        self.assertRefused("region la: noEstimate 0.06 is outside")

    def test_no_premium_needs_no_premium_check(self):
        self.write_figures(with_la(premium=None))
        self.assertEqual(self.errors(), [])

    def test_missing_figures(self):
        self.write_figures(with_la(byKind={}))
        self.assertRefused("region la: priced can't be computed from meta.json")

    def test_accept_turns_only_that_regions_figures_into_warnings(self):
        meta = with_la(comps=1000)
        meta["regions"][1] = {**meta["regions"][1], "comps": 500}
        self.write_figures(meta)
        self.write("blocks/la/90001.json", {STOP: {"rg": "la", "debug": 1}})
        self.validate({"build": "S1", "checks": {"levyPct": False}})
        errors, warnings = self.check(accept=("la",))
        self.assertTrue(any(w.startswith("accepted: region la: comps") for w in warnings), warnings)
        self.assertFalse(any("region la:" in e for e in errors), errors)
        self.assertTrue(any("region sf: comps" in e for e in errors), errors)
        self.assertTrue(any("sf validation failed" in e for e in errors), errors)
        self.assertTrue(any("'debug'" in e for e in errors), errors)

    def test_accept_turns_a_validation_failure_into_a_warning(self):
        self.validate({"build": "S1", "checks": {"levyPct": False}})
        self.assertEqual(self.check(accept=("sf",)), ([], ["accepted: sf validation failed: levyPct"]))

    def test_main_parses_accept(self):
        self.write_figures(with_la(comps=1000))
        args = ["check_build.py", str(self.data), "3", "--build-dir", str(self.build)]
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(check_build.main(args), 1)
            self.assertEqual(check_build.main(args + ["--accept", "la,sf"]), 0)

    # A county's validation.

    def test_validation_missing(self):
        (self.build / "sf" / "validation.json").unlink()
        self.assertRefused("no sf validation; run python3 -I pipeline/counties/sf/validate.py")

    def test_validation_from_another_stage(self):
        self.validate({"build": "S0", "checks": {"levyPct": True}})
        self.assertRefused("sf validation is from stage S0, the build has stage S1; rerun validate.py")

    def test_validation_failed(self):
        self.validate({"build": "S1", "checks": {"levyPct": True, "pidScanClean": False}})
        self.assertRefused("sf validation failed: pidScanClean")

    def test_a_county_without_validate_needs_no_validation(self):
        # Every shipped county has a validate.py; an id with none stands in for a new county.
        self.assertEqual(check_build.region_validation_errors("xx", "X1", self.build), [])


if __name__ == "__main__":
    unittest.main()
