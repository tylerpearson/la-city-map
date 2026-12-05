"""San Diego's adapter (pipeline/counties/sd/): the parcel row mapping, the rate book's table, the
state plane conversion, the area names and the parcel file readers, on synthetic rows (no owner
names, no real parcel numbers)."""
import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests import _path  # noqa: F401
import parcels
import stage
from counties.sd import adapter, areas, base_year, config, rates, sources, stateplane

DOC = base_year.Estimate(2005, "doc")  # before PRICED_YEARS: no price test


def row(**over):
    r = dict.fromkeys(config.PARCEL_FIELDS)
    r.update(objectid=1, apn="9990000100", situs_address=1640, situs_fraction="", situs_pre_dir="E",
             situs_street="EXAMPLE", situs_suffix="AVE", situs_post_dir="", situs_suite="",
             situs_community="EL CAJON", situs_zip="92020-8306", overlay_juris="CN",
             asr_land=300_000, asr_impr=200_000, asr_total=500_000, taxstat="T", ownerocc="Y",
             tranum="59093", fractint=1, doctype="1", docdate="061505", nucleus_use_cd="111",
             unitqty=1, total_lvg_area=1500, bedrooms="003", baths="025",
             x_coord=6350492.6689, y_coord=1860788.52469136)
    r.update(over)
    return r


class Registry(unittest.TestCase):
    def test_config(self):
        county = adapter.COUNTY
        self.assertEqual((county.config.id, county.config.census.county), ("sd", "073"))
        self.assertEqual(county.fetch_targets, ("parcels", "rates", "areas"))
        stage.check_config(county.config)

    def test_store_refused(self):
        with self.assertRaises(SystemExit):
            adapter.COUNTY.open(Path("x"))


class Mapping(unittest.TestCase):
    def test_house(self):
        r = adapter.record(row(), est=DOC, rate=0.0117108)
        self.assertEqual((r.roll_year, r.use_group, r.house_use, r.sqft, r.land, r.imp),
                         (2026, "sfr", True, 1500, 300_000, 200_000))
        self.assertEqual((r.net_taxable, r.taxable, r.hox, r.re_exempt), (493_000, True, True, False))
        self.assertEqual((r.units, r.yb, r.beds, r.baths), (1, None, 3, 2.5))
        self.assertEqual((r.house_no, r.direction, r.street, r.unit, r.city, r.zip5),
                         (1640, "E", "EXAMPLE AVE", "", "El Cajon", "92020"))
        self.assertEqual((r.base_year, r.market_reset, r.rate), (2005, True, 0.0117108))
        self.assertTrue(parcels.is_comparable_house(r))
        self.assertEqual(parcels.block_key(r), "e-example-ave-1600-even-92020")
        # A 2015 deed can be priced: 500,000 is no 2015 price carried to 2026, so not a comp.
        self.assertFalse(adapter.record(row(), est=base_year.Estimate(2015, "doc"), rate=0.01).market_reset)

    def test_no_exemption_unless_owner_occupied_and_taxable(self):
        self.assertEqual(adapter.record(row(ownerocc=None), est=DOC, rate=0.01).net_taxable, 500_000)
        r = adapter.record(row(taxstat="N"), est=DOC, rate=0.01)
        self.assertEqual((r.taxable, r.hox, r.net_taxable), (False, False, 500_000))
        self.assertEqual(adapter.record(row(asr_land=4000, asr_impr=0), est=DOC, rate=0.01).net_taxable, 0)

    def test_institutional_may_be_exempt(self):
        r = adapter.record(row(nucleus_use_cd="770"), est=DOC, rate=0.0117108)
        self.assertTrue(r.exempt_unknown)
        self.assertEqual(parcels.exempt_state(r), parcels.MAY_BE_EXEMPT)
        self.assertFalse(parcels.is_comparable_house(r))
        # Exempt whole on the roll: exempt, not "may be".
        r = adapter.record(row(nucleus_use_cd="710", taxstat="N"), est=DOC, rate=0.01)
        self.assertEqual(parcels.exempt_state(r), parcels.EXEMPT)
        self.assertFalse(adapter.record(row(nucleus_use_cd="170"), est=DOC, rate=0.01).exempt_unknown)

    def test_foreclosure_is_no_comp(self):
        self.assertFalse(adapter.record(row(doctype="6"), est=DOC, rate=0.01).market_reset)

    def test_use_groups(self):
        cases = {"109": ("sfr", False), "114": ("sfr", False), "110": ("sfr", True), "171": ("condo", False),
                 "174": ("res_income", False), "130": ("res_income", False), "213": ("ci", False),
                 "091": ("other", False), "000": ("other", False), None: ("other", False)}
        for code, want in cases.items():
            r = adapter.record(row(nucleus_use_cd=code), est=DOC, rate=0.01)
            self.assertEqual((r.use_group, r.house_use), want, code)

    def test_peer_groups(self):
        self.assertEqual([adapter.peer_group(row(nucleus_use_cd=c)) for c in ("111", "109", "172", "130")],
                         ["house", None, "condo", None])
        self.assertEqual(adapter.estimate_of(row(nucleus_use_cd="213"), {}, {}, {}), base_year.Estimate(None, "none"))

    def test_condo_plan_unit(self):
        r = adapter.record(row(plan_unit=True), est=DOC, rate=0.01)
        self.assertEqual((r.use_group, r.house_use), ("condo", False))
        self.assertEqual(adapter.peer_group(row(plan_unit=True)), "condo")

    def test_plan_units(self):
        lot, unit = square(0, 0), square(5, 5)
        rows = [row(apn="1", nucleus_use_cd="111"), row(apn="2", nucleus_use_cd="171"),
                row(apn="3", nucleus_use_cd="111"), row(apn="4", nucleus_use_cd="000")]
        keys = {r["apn"]: k for r, s in zip(rows, (unit, unit, lot, lot)) if (k := adapter.footprint(r, s))}
        self.assertEqual(set(keys), {"1", "2", "3"})  # vacant land needs no key
        self.assertEqual(adapter.plan_units(rows, keys), {"1"})

    def test_fraction(self):
        self.assertEqual([adapter.fraction(v) for v in ("1/2", " 3/4 ", "09", "(N)", "A", None)],
                         ["1/2", "3/4", "", "", "", ""])
        self.assertEqual(parcels.address(adapter.record(row(situs_fraction="09"), est=DOC, rate=0.01)),
                         parcels.address(adapter.record(row(), est=DOC, rate=0.01)))

    def test_direction(self):
        self.assertEqual([adapter.direction(v) for v in ("E", " ne", "N.", "_E", "`", "LA", "PP", None)],
                         ["E", "NE", "N", "E", "", "", "", ""])
        self.assertEqual(adapter.record(row(situs_pre_dir="N."), est=DOC, rate=0.01).direction, "N")

    def test_blank_situs(self):
        r = adapter.record(row(situs_address=0, situs_street=None, situs_suffix=None, situs_community=None,
                               situs_zip="", x_coord=None), est=DOC, rate=0.01)
        self.assertEqual((r.house_no, r.street, r.city, r.zip5, r.center), (None, "", "", None, None))
        self.assertIsNone(parcels.block_key(r))


class StatePlane(unittest.TestCase):
    def test_origin_and_a_known_point(self):
        # The projection's origin: 2,000,000 m E, 500,000 m N at 32°10'N, 116°15'W.
        lon, lat = stateplane.to_lonlat(2_000_000 / stateplane.FT, 500_000 / stateplane.FT)
        self.assertAlmostEqual(lon, -116.25, places=6)
        self.assertAlmostEqual(lat, 32 + 10 / 60, places=5)
        lon, lat = stateplane.to_lonlat(6350492.6689, 1860788.5247)  # a parcel's centroid, El Cajon
        self.assertAlmostEqual(lon, -116.9370, places=3)
        self.assertAlmostEqual(lat, 32.7704, places=3)


class Rates(unittest.TestCase):
    ROWS = [["TAX RATE BY TAX RATE AREA", ""], ["FISCAL YEAR 2025-26", ""], ["TRA", "RATE", "TRA", "RATE"],
            ["1", "2.02239", "1051", "1.18748"], ["95", "2.02239", "", ""],
            ["", "", "1173", "1.13781"]]  # a stray cell below the table

    def test_table_stops_at_the_first_blank_row(self):
        self.assertEqual(list(rates.pairs(self.ROWS)), [("1", 2.02239), ("1051", 1.18748), ("95", 2.02239)])

    def test_load(self):
        with patch.object(rates, "MIN_AREAS", 3), patch.object(rates.xlsx, "rows", return_value=self.ROWS):
            self.assertEqual(rates.load(Path("t.xlsx")), {"00001": 0.0202239, "01051": 0.0118748, "00095": 0.0202239})

    def test_wrong_year_refused(self):
        rows = [["FISCAL YEAR 2024-25"]] + self.ROWS[2:]
        with patch.object(rates, "MIN_AREAS", 1), patch.object(rates.xlsx, "rows", return_value=rows):
            with self.assertRaises(SystemExit):
                rates.load(Path("t.xlsx"))


def square(x, y, d=1.0):
    return {"type": "Polygon", "coordinates": [[[x, y], [x + d, y], [x + d, y + d], [x, y + d], [x, y]]]}


class Areas(unittest.TestCase):
    def test_names(self):
        self.assertEqual(areas.sd_display("NORTH PARK"), "North Park, San Diego")
        self.assertEqual(areas.sd_display("MID-CITY:CITY HEIGHTS"), "City Heights, San Diego")
        self.assertEqual(areas.sd_display("DOWNTOWN"), "Downtown San Diego")
        self.assertEqual(areas.sd_display("SOUTHEASTERN SAN DIEGO"), "Southeastern San Diego")
        self.assertEqual(areas.sd_display("MILITARY FACILITIES"), "San Diego")
        self.assertEqual(areas.county_display({"cpasg_labe": "Pala - Pauma"}), "Pala-Pauma")
        self.assertEqual(areas.county_display({"cpasg_labe": "County Islands", "sponsornam": "LINCOLN ACRES"}), "Lincoln Acres")
        self.assertIsNone(areas.county_display({"cpasg_labe": "County Islands", "sponsornam": " "}))

    def test_lookup(self):
        layers = {
            "cities": [({"code": "SD"}, square(0, 0)), ({"code": "CN"}, square(1, 0)), ({"code": "VS"}, square(2, 0))],
            "sd_communities": [({"cpname": "LA JOLLA"}, square(0, 0, 0.5))],
            "county_communities": [({"cpasg_labe": "Spring Valley"}, square(1, 0))],
        }
        with tempfile.TemporaryDirectory() as tmp:
            for name, feats in layers.items():
                (Path(tmp) / f"{name}.geojson").write_text(json.dumps({"features": [
                    {"properties": p, "geometry": g} for p, g in feats]}))
            idx = areas.Areas.load(Path(tmp))
        self.assertEqual([idx.at(p) for p in ((0.2, 0.2), (0.7, 0.7), (1.5, 0.5), (2.5, 0.5), (5, 5), None)],
                         ["La Jolla, San Diego", "San Diego", "Spring Valley", "Vista", None, None])


class Sources(unittest.TestCase):
    def test_parcels_and_shapes(self):
        lines = [row(apn="9990000100"), row(apn=None, objectid=2), row(apn="9990000300", objectid=3),
                 row(apn="9990000100", objectid=4), row(apn="9990000200", objectid=5),
                 row(apn="9990000300", objectid=6)]
        shapes = [square(0, 0), square(1, 1), square(3, 3), square(2, 2), None, square(3, 3)]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.ndjson.gz"
            with gzip.open(path, "wt") as f:
                for r, s in zip(lines, shapes):
                    f.write(json.dumps({**r, "shape": s}) + "\n")
            pf = sources.ParcelFile(path)
            got = list(pf.rows())
            self.assertEqual([(r["apn"], r["objectid"], s is not None) for r, s in got],
                             [("9990000100", 1, True), ("9990000300", 3, True), ("9990000200", 5, False)])
            self.assertEqual((pf.no_apn, pf.repeats), (1, {"9990000100": 1, "9990000300": 1}))
            keep = {"9990000100", "9990000200", "9990000300"}
            merged = {"type": "MultiPolygon", "coordinates": [square(0, 0)["coordinates"], square(2, 2)["coordinates"]]}
            want = [("9990000100", merged), ("9990000300", square(3, 3))]  # at their last row; equal parts once
            self.assertEqual([(a, json.loads(g)) for a, g in pf.shapes(keep)], want)
            self.assertEqual([(a, json.loads(g)) for a, g in sources.ParcelFile(path).shapes(keep)], want)


if __name__ == "__main__":
    unittest.main()
