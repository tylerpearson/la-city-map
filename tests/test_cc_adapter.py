"""Contra Costa's adapter (pipeline/counties/cc/): the layer row mapping, the snapshot reader, the
geometry conversion, the rate book reader and the area index, on synthetic rows and files (no owner
names, no real parcels)."""
import json
import math
import tempfile
import unittest
import zlib
from pathlib import Path

from tests import _path  # noqa: F401
import parcels
import stage
from counties.cc import adapter, areas, base_year, config, deeds, pdftext, sources, tra

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "cc"
DEED = base_year.Estimate(2015, "deed", 1.0)
SALE = base_year.Estimate(2024, "deed", 1.0, True)


def on_roll(price, date):
    """A price set on `date` as the roll carries it: factored, and truncated a little each roll."""
    k, f = deeds.factor(date, config.ROLL_YEAR)
    return round(price * f - deeds.DRIFT * k)


def row(**over):
    r = {"APN": "900000011", "TRA": "01001", "S_STR_NM": "EXAMPLE", "S_STR_SUF": "DR  ", "S_STR_NBR": "423",
         "S_FRAC": None, "S_APT_NBR": None, "S_ZIP": 94556, "s_city": "MORAGA", "C_DED_DT": "20150318",
         "USE_CODE": 11, "LAND_VALUE": 300000, "IMP_VAL": 200000, "PER_PRPTY": 0, "XMP_CODE1": "HO",
         "XMP_AMT1": 7000, "XMP_CODE2": None, "XMP_AMT2": None, "TLA": "1500", "YR_BUILT": None,
         "YR_HS_BLT": "1966"}
    r.update(over)
    return r


def rec(r=None, est=DEED, rate=0.010505, center=(-122.12, 37.84)):
    r = r or row()
    return adapter.record(r["APN"], r, est=est, rate=rate, center=center)


class Region(unittest.TestCase):
    def test_config(self):
        county = adapter.COUNTY
        self.assertEqual((county.config.id, county.config.id_base), ("cc", 800_000_000))
        self.assertEqual(county.fetch_targets, ("snapshot", "rates", "areas"))
        stage.check_config(county.config)  # buckets tile 0..9999

    def test_store_is_refused(self):
        with self.assertRaises(SystemExit):
            adapter.COUNTY.open(Path("x.sqlite"))


class Mapping(unittest.TestCase):
    def test_house(self):
        r = rec()
        self.assertEqual((r.roll_year, r.use_group, r.house_use, r.sqft, r.land, r.imp), (2026, "sfr", True, 1500, 300000, 200000))
        self.assertEqual(r.net_taxable, 493000)
        self.assertEqual((r.taxable, r.re_exempt, r.hox, r.units, r.yb, r.eff_yb, r.beds, r.baths),
                         (True, False, True, None, 1966, None, None, None))
        self.assertEqual((r.house_no, r.fraction, r.direction, r.street, r.unit, r.city, r.zip5),
                         (423, "", "", "EXAMPLE DR", "", "Moraga", "94556"))
        self.assertEqual((r.base_year, r.market_reset, r.rate), (2015, False, 0.010505))
        self.assertTrue(parcels.is_comparable_house(r))
        self.assertEqual(parcels.block_key(r), "example-dr-400-odd-94556")

    def test_no_homeowners_exemption(self):
        r = rec(row(XMP_CODE1=None, XMP_AMT1=0))
        self.assertEqual((r.net_taxable, r.hox, r.re_exempt), (500000, False, False))

    def test_partly_exempt_house_is_a_comparable_house(self):
        # A disabled veteran's exemption leaves value to tax: the house is taxed on it.
        r = rec(row(XMP_CODE1="DV", XMP_AMT1=180000))
        self.assertEqual((r.net_taxable, r.hox, r.re_exempt), (320000, False, True))
        self.assertTrue(parcels.is_comparable_house(r))

    def test_second_exemption_and_personal_property(self):
        r = rec(row(PER_PRPTY=1000, XMP_CODE2="WE", XMP_AMT2=600000))
        self.assertEqual((r.net_taxable, r.hox, r.re_exempt), (0, True, True))

    def test_government_and_state_assessed_are_not_taxable(self):
        self.assertFalse(rec(row(USE_CODE=79)).taxable)
        self.assertFalse(rec(row(USE_CODE=83)).taxable)
        self.assertFalse(rec(row(LAND_VALUE=0, IMP_VAL=0)).taxable)
        self.assertTrue(rec(row(USE_CODE=86)).taxable)

    def test_use_groups_and_units(self):
        self.assertEqual([rec(row(USE_CODE=c)).use_group for c in (19, 13, 16, 29, 21, 25, 31, 53, 17, 79)],
                         ["sfr", "sfr", "condo", "condo", "res_income", "res_income", "ci", "ci", "other", "other"])
        self.assertEqual(rec(row(USE_CODE=23)).units, 4)
        self.assertFalse(rec(row(USE_CODE=13)).house_use)  # two or more houses
        self.assertTrue(rec(row(USE_CODE=19)).house_use)   # detached, with an HOA's common area

    def test_small_or_unbuilt_is_not_a_comparable_house(self):
        self.assertFalse(parcels.is_comparable_house(rec(row(TLA="380"))))
        self.assertFalse(parcels.is_comparable_house(rec(row(TLA=None))))
        self.assertFalse(parcels.is_comparable_house(rec(row(IMP_VAL=0))))

    def test_situs(self):
        r = rec(row(S_STR_NM="S BROADWAY", S_STR_SUF=None, S_APT_NBR="B  ", S_FRAC="1/2", S_STR_NBR="0012"))
        self.assertEqual((r.house_no, r.fraction, r.direction, r.street, r.unit), (12, "1/2", "S", "BROADWAY", "B"))
        self.assertEqual(rec(row(S_STR_NM="E", S_STR_SUF="ST")).street, "E ST")  # a one-letter street
        self.assertEqual(rec(row(S_FRAC="47")).fraction, "")                     # stray digits, not a fraction
        self.assertEqual((rec(row(S_STR_NBR=None)).house_no, rec(row(S_ZIP=None)).zip5), (None, None))

    def test_year_built(self):
        self.assertEqual(rec(row(YR_HS_BLT=None, YR_BUILT="1999")).yb, 1999)
        self.assertIsNone(rec(row(YR_HS_BLT="0000")).yb)

    def test_no_rate_is_zero(self):
        self.assertEqual(rec(rate=None).rate, 0.0)

    def test_estimates_only_houses_and_condos_each_on_its_curve(self):
        curves = {"house": {2015: math.log(0.8)}, "condo": {2015: math.log(2.0)}}
        screens = {"house": {}, "condo": {}}
        sold = row(LAND_VALUE=on_roll(500_000, (2015, 3, 18)) - 200_000)
        self.assertEqual(adapter.estimate_of(sold, 0.8, curves, screens), base_year.Estimate(2015, "deed", 0.8, True))
        self.assertEqual(adapter.estimate_of(row(), 0.8, curves, screens).src, "decline")
        self.assertEqual(adapter.estimate_of(row(USE_CODE=29), 0.8, curves, screens).src, "value")
        self.assertEqual(adapter.estimate_of(row(USE_CODE=31), 0.8, curves, screens), base_year.Estimate(None, "none"))

    def test_recent_sale_showing_its_price_is_a_comp(self):
        r = rec(est=SALE)
        self.assertTrue(r.market_reset)

    def test_house_on_an_earlier_lot_has_two_base_years(self):
        r = rec(est=base_year.Estimate(2015, "new", 1.0, imp_by=2024))
        self.assertEqual((r.base_year, r.imp_base_year, r.market_reset), (2015, 2024, False))
        self.assertIsNone(rec().imp_base_year)

    def test_curves_leave_out_deeds_after_the_lien_date(self):
        rows = {f"h{i}": row(C_DED_DT="20260210") for i in range(base_year.MIN_SALES)}
        self.assertEqual(adapter.curves_of(rows, {apn: 0.8 for apn in rows})["house"], {})

    def test_deed_is_read_against_the_value(self):
        # 2015-03-18: fiscal 2014-15, so the factors of roll years 2016-17 .. 2026-27
        price = 500_000
        value = on_roll(price, (2015, 3, 18))
        d = adapter.deed_of(row(LAND_VALUE=value - 200_000, IMP_VAL=200_000))
        self.assertEqual((d.year, d.priced, d.decline, d.after_lien), (2015, True, False, False))
        self.assertTrue(adapter.deed_of(row()).decline)  # 500,000 even, a decade after the deed
        self.assertTrue(adapter.deed_of(row(C_DED_DT="20260210")).after_lien)
        self.assertEqual(adapter.deed_of(row(C_DED_DT="20150918")).year, 2016)  # July on: the next year

    def test_screens_use_priced_deeds_that_pass(self):
        rows = {f"h{i}": row(C_DED_DT="20230510", LAND_VALUE=300_001 + i) for i in range(base_year.MIN_SCREEN)}
        level = {apn: 0.6 for apn in rows}
        got = adapter.screens_of(rows, level, {"house": {2023: math.log(0.8)}, "condo": {}})
        self.assertEqual(got["house"][2023]["under"], base_year.MIN_SCREEN)
        self.assertEqual(got["condo"], {})

    def test_curves_are_per_peer_group(self):
        rows = {f"h{i}": row() for i in range(base_year.MIN_SALES)}
        rows.update({f"c{i}": row(USE_CODE=29) for i in range(base_year.MIN_SALES)})
        level = {apn: 0.8 if apn[0] == "h" else 0.5 for apn in rows}
        curves = adapter.curves_of(rows, level)
        self.assertAlmostEqual(math.exp(curves["house"][2015]), 0.8, delta=0.05)
        self.assertAlmostEqual(math.exp(curves["condo"][2015]), 0.5, delta=0.05)
        self.assertIsNone(rec(est=base_year.Estimate(None, "none")).base_year)


class Snapshot(unittest.TestCase):
    def test_rows_group_by_parcel_and_skip_off_roll(self):
        got = sources.parcels(FIXTURES / "snapshot", keep=lambda a: a.get("APN") and a.get("USE_CODE") is not None)
        self.assertEqual(list(got), ["900000011", "900000029"])
        self.assertEqual(len(got["900000011"][1]), 2)

    def test_parts_become_a_multipolygon_and_holes_stay_holes(self):
        got = sources.parcels(FIXTURES / "snapshot", keep=lambda a: True)
        two, _ = sources.geometry(got["900000011"][1])
        self.assertEqual(two["type"], "MultiPolygon")
        holed, center = sources.geometry(got["900000029"][1])
        self.assertEqual((holed["type"], len(holed["coordinates"])), ("Polygon", 2))
        want = sources.to_lonlat(-13600500 + 20, 4550000 + 20)  # the outer square's middle
        self.assertAlmostEqual(center[0], want[0], places=6)
        self.assertAlmostEqual(center[1], want[1], places=6)

    def test_mercator(self):
        r = sources.R
        self.assertEqual(sources.to_lonlat(0, 0), (0.0, 0.0))
        lon, lat = sources.to_lonlat(-r * math.pi / 2, r * math.log(math.tan(math.pi / 4 + math.radians(37.9) / 2)))
        self.assertAlmostEqual(lon, -90.0, places=9)
        self.assertAlmostEqual(lat, 37.9, places=9)

    def test_no_rings(self):
        self.assertEqual(sources.geometry([None, {"rings": []}]), (None, None))

    def test_deed_date(self):
        self.assertEqual([sources.deed_date({"C_DED_DT": t}) for t in ("20150318", "20151318", None)],
                         [(2015, 3, 18), None, None])

    def test_deed_year(self):
        self.assertEqual([sources.deed_year({"C_DED_DT": t}) for t in ("20150318", "", None, "2015", "00000000")],
                         [2015, None, None, None, None])


def pdf(pages):
    """A minimal PDF whose pages draw each cell with Tm and TJ, as the rate book does."""
    out = [b"%PDF-1.7\n"]
    for cells in pages:
        body = b"".join(b"BT\n/F1 9 Tf\n1 0 0 1 %d %d Tm\n[(%s)-3()] TJ\nET\n" % (x, y, t.encode()) for x, y, t in cells)
        z = zlib.compress(body)
        out.append(b"1 0 obj\n<</Length %d/Filter/FlateDecode>>stream\n%s\nendstream\nendobj\n" % (len(z), z))
    return b"".join(out)


TABLE = [(60, 700, "2024-2025 TAX RATES BY TAX RATE AREA"), (60, 680, "01001"), (140, 680, "1.0505"),
         (200, 680, "01006"), (280, 680, "1.1180"), (60, 666, "07001"), (140, 666, "1.1114"),
         (200, 666, "07002"), (280, 666, "1.1114")]
DETAIL = [(60, 700, "2024-2025 DETAIL OF TAX RATES"), (60, 680, "01001"), (110, 680, "1.0505"),
          (180, 680, "COUNTYWIDE TAX"), (60, 600, "01006"), (110, 600, "1.1180"), (180, 600, "COUNTYWIDE TAX"),
          (60, 560, "07001"), (110, 560, "1.1114"), (180, 560, "COUNTYWIDE TAX"),
          (60, 520, "07002"), (110, 520, "1.1114"), (180, 520, "COUNTYWIDE TAX")]


class RateBook(unittest.TestCase):
    def write(self, pages):
        f = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
        f.write(pdf(pages))
        f.close()
        self.addCleanup(Path(f.name).unlink)
        return Path(f.name)

    def test_lines(self):
        page = next(pdftext.pages(pdf([TABLE])))
        self.assertEqual(page[1], ["01001", "1.0505", "01006", "1.1180"])

    def test_escapes(self):
        self.assertEqual(pdftext.unescape(rb"A\(B\)\\C\101"), "A(B)\\CA")

    def test_rates(self):
        rates = tra.load_rates(self.write([TABLE, DETAIL]), expected=4)
        self.assertEqual(rates, {"01001": 0.010505, "01006": 0.01118, "07001": 0.011114, "07002": 0.011114})

    def test_disagreement_or_wrong_count_is_refused(self):
        bad = [c if c[2] != "1.1180" or c[0] != 110 else (110, 600, "1.1181") for c in DETAIL]
        with self.assertRaises(SystemExit):
            tra.load_rates(self.write([TABLE, bad]))
        with self.assertRaises(SystemExit):
            tra.load_rates(self.write([TABLE, DETAIL]), expected=5)

    def test_detail_lines_and_schedule(self):
        lines = [(60, 680, "01001"), (110, 680, "1.0505"), (180, 680, "COUNTYWIDE TAX"), (300, 680, "1.0000"),
                 (60, 666, "CITY OF EXAMPLE"), (110, 666, "0.0040"), (60, 652, "BART"), (110, 652, "0.0465"),
                 (60, 600, "01006"), (110, 600, "1.1180"), (180, 600, "COUNTYWIDE TAX"),
                 (60, 586, "BART"), (110, 586, "0.1180")]
        sched = [(60, 700, "District"), (200, 700, "2024/25 Tax Rate"), (300, 700, "Maturity"),
                 (60, 680, "Example, City of"), (200, 680, "0.0040"), (300, 680, "2025-26"),
                 (60, 666, "Old Bond"), (200, 666, "0.0000"), (300, 666, "2024-25"),
                 (60, 652, "BART 2016"), (200, 652, "0.0101"), (300, 652, "TBD")]
        pages = list(pdftext.pages(pdf([sched, lines])))
        got = tra.area_lines(pages)
        self.assertEqual(got, {"01001": {"CITY OF EXAMPLE": 0.004, "BART": 0.0465}, "01006": {"BART": 0.118}})
        districts = tra.schedule(pages)
        self.assertEqual(len(districts), 3)
        self.assertEqual(tra.matured(districts, "2026-27"), ["Example, City of"])  # a zero rate levies nothing
        self.assertEqual(tra.matured(districts, "2025-26"), [])

    def test_revise_drops_matured_and_adds_new_bonds(self):
        rates = {"01001": 0.010505, "01006": 0.01118}
        lines = {"01001": {"CITY OF EXAMPLE": 0.004}, "01006": {"EX USD 2016": 0.05}}
        adds = [{"name": "Ex Measure Z", "line": "EX USD 2016", "rate": 0.06, "source": "https://example.org"}]
        got, report = tra.revise(rates, lines, {"CITY OF EXAMPLE": "Example, City of"}, adds)
        self.assertEqual(got, {"01001": 0.010465, "01006": 0.01178})
        self.assertEqual(report["Example, City of"]["areas"], 1)
        self.assertEqual(report["Ex Measure Z"]["areas"], 1)

    def test_config_names_every_bond_the_book_shows_maturing(self):
        self.assertLessEqual(set(config.RATE_DROPS.values()), {"Acalanes Union 2002", "Lafayette, City of"})
        self.assertTrue(all(a["source"].startswith("https://") for a in config.RATE_ADDS))

    def test_unlisted_area_takes_its_neighbors_rate(self):
        rates = {"07001": 0.011114, "07002": 0.010992}
        # the series' most common rate is 07001's (many parcels far away); 07106 sits inside 07002
        area_of = {f"a{i}": "07001" for i in range(40)} | {f"b{i}": "07002" for i in range(20)}
        centers = {f"a{i}": (-121.90 + i * 1e-4, 38.02) for i in range(40)}
        centers |= {f"b{i}": (-121.80 + (i % 5) * 1e-4, 38.02 + (i // 5) * 1e-4) for i in range(20)}
        area_of |= {"n1": "07106", "n2": "07106", "x": "99001"}
        centers |= {"n1": (-121.8002, 38.0201), "n2": (-121.8001, 38.0202)}
        got = tra.nearest_rates(rates, area_of, centers, 0.79, k=10)
        self.assertEqual(set(got), {"07106", "99001"})
        self.assertEqual((got["07106"]["rate"], got["07106"]["parcels"]), (0.010992, 2))
        self.assertIsNone(got["99001"]["rate"])  # no located parcel


class Areas(unittest.TestCase):
    def test_city_first_then_place(self):
        square = lambda x, y: {"type": "Polygon", "coordinates": [[[x, y], [x + 1, y], [x + 1, y + 1], [x, y + 1], [x, y]]]}
        with tempfile.TemporaryDirectory() as d:
            cities, places = Path(d) / "c.geojson", Path(d) / "p.geojson"
            cities.write_text(json.dumps({"features": [{"properties": {"NAME": "Walnut Creek"}, "geometry": square(0, 0)}]}))
            places.write_text(json.dumps({"features": [
                {"properties": {"BASENAME": "Saranap"}, "geometry": square(0.5, 0)},
                {"properties": {"BASENAME": " "}, "geometry": square(5, 5)}]}))
            index = areas.Areas.load(cities, places)
        self.assertEqual([index.at(p) for p in ((0.2, 0.5), (0.7, 0.5), (1.2, 0.5), (3, 3), None)],
                         ["Walnut Creek", "Walnut Creek", "Saranap", None, None])


if __name__ == "__main__":
    unittest.main()
