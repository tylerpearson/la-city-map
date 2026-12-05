"""San Joaquin's adapter (pipeline/counties/sj/): the row mapping, the snapshot readers, the areas,
the stdlib PDF text reader and the rate book parser, on synthetic data (no owner fields, no real
parcels)."""
import gzip
import json
import tempfile
import unittest
import zlib
from pathlib import Path

from tests import _path  # noqa: F401
import counties
import parcels
import stage
from counties.sj import adapter, areas, base_year, config, pdftext, snapshot, sources, tra

FLOOR = base_year.Estimate(None, "floor")


def row(**over):
    r = dict.fromkeys(sources.FIELDS)
    r.update(APN="99999001", TRA="001001", VALUE_ROLL_YEAR="2026", LAND_VALUE=145_500, STRUCTURE_VALUE=339_500,
             FIXED_EQUIP_VALUE=0, TREE_VINE_VALUE=0, PERS_PROP_VALUE=0, YEAR_BUILT="1993", BEDROOMS=3,
             BATHROOM_WHOLE=2, BATHROOM_HALF=1, TOTALLIV_AREA=1800, USECODE="10", EXEMPCODE="E01",
             MPTS_TAXABILITY_CODE="000", SITUSNUMBER="123", SITUSDIRECTION="W", SITUSTREET="EXAMPLE",
             SITUSTYPE="LN", SITUSUNIT="", FULL_ADDRESS="123 W EXAMPLE LN MOUNTAIN HOUSE CA 95391")
    r.update(over)
    return r


def rec(r=None, est=FLOOR, rate=0.010623, center=(-121.3, 37.9)):
    return adapter.record("99999001", r or row(), est=est, rate=rate, center=center)


class Registry(unittest.TestCase):
    def test_config(self):
        stage.check_config(config.COUNTY)  # buckets tile 0..9999
        self.assertEqual(config.COUNTY.year_floor, base_year.FLOOR)
        self.assertEqual(config.COUNTY.pre_year, base_year.FLOOR + 1)
        self.assertEqual(config.BUCKETS[0][2], base_year.FLOOR)
        self.assertEqual((config.COUNTY.census.state, config.COUNTY.census.county), ("06", "077"))

    def test_adapter_module(self):
        from counties.sj.adapter import COUNTY
        self.assertIs(COUNTY.config, config.COUNTY)
        self.assertEqual(COUNTY.fetch_targets, ("parcels", "history", "rates", "areas"))

    @unittest.skipUnless("sj" in counties.REGISTRY, "sj is not registered on this branch yet")
    def test_registered(self):
        self.assertIs(counties.get("sj").config, config.COUNTY)


class Mapping(unittest.TestCase):
    def test_house(self):
        r = rec()
        self.assertEqual((r.roll_year, r.use_group, r.house_use, r.sqft, r.land, r.imp), (2026, "sfr", True, 1800, 145_500, 339_500))
        self.assertEqual(r.net_taxable, 485_000 - 7000)
        self.assertEqual((r.taxable, r.re_exempt, r.hox, r.units, r.yb, r.eff_yb, r.beds, r.baths),
                         (True, False, True, None, 1993, None, 3, 2.5))
        self.assertEqual((r.house_no, r.fraction, r.direction, r.street, r.unit, r.city, r.zip5),
                         (123, "", "W", "EXAMPLE LN", "", "Mountain House", "95391"))
        self.assertEqual((r.base_year, r.market_reset, r.rate), (2008, False, 0.010623))
        self.assertTrue(parcels.is_comparable_house(r))
        self.assertEqual(parcels.block_key(r), "w-example-ln-100-odd-95391")

    def test_estimate_passes_through(self):
        r = rec(est=base_year.Estimate(2025, "exact"))
        self.assertEqual((r.base_year, r.market_reset), (2025, True))
        r = rec(est=base_year.Estimate(None, "prop8"))
        self.assertEqual((r.base_year, r.market_reset), (None, False))

    def test_exemptions(self):
        r = rec(row(EXEMPCODE=""))
        self.assertEqual((r.net_taxable, r.hox, r.re_exempt), (485_000, False, False))
        r = rec(row(EXEMPCODE="E06"))
        self.assertEqual((r.net_taxable, r.hox, r.re_exempt), (485_000, False, True))
        self.assertFalse(parcels.is_comparable_house(r))
        r = rec(row(LAND_VALUE=3000, STRUCTURE_VALUE=0))
        self.assertEqual(r.net_taxable, 0)  # the exemption never goes below zero
        self.assertFalse(rec(row(MPTS_TAXABILITY_CODE="003")).taxable)

    def test_use_groups_and_units(self):
        self.assertEqual(rec(row(USECODE="11")).use_group, "condo")
        self.assertEqual((rec(row(USECODE="21")).use_group, rec(row(USECODE="21")).units), ("res_income", 2))
        self.assertEqual(rec(row(USECODE="110")).use_group, "ci")
        self.assertEqual(rec(row(USECODE="400")).use_group, "other")
        self.assertFalse(rec(row(USECODE="51")).house_use)  # a rural residence on acreage

    def test_situs_edge_cases(self):
        r = rec(row(SITUSNUMBER="2Q3", SITUSDIRECTION="", SITUSTREET="", SITUSTYPE="", FULL_ADDRESS=" STOCKTON CA 95206"))
        self.assertEqual((r.house_no, r.street, r.city, r.zip5), (None, "", "Stockton", "95206"))
        self.assertEqual(adapter.city_zip(row(FULL_ADDRESS="")), ("", None))
        self.assertIsNone(adapter.year_built("0"))
        self.assertIsNone(rec(row(BATHROOM_WHOLE=None, BATHROOM_HALF=0)).baths)
        self.assertEqual(adapter.situs_number("123 1/2"), (123, "1/2", ""))
        self.assertEqual(adapter.situs_number("1509A"), (1509, "A", ""))
        self.assertEqual(adapter.situs_number("0"), (None, "", ""))
        r = rec(row(SITUSNUMBER="123 1/2", FULL_ADDRESS="123 1/2 W EXAMPLE LN STOCKTON CA 95206"))
        self.assertEqual((r.house_no, r.fraction, r.city), (123, "1/2", "Stockton"))
        self.assertEqual(parcels.address(r), "123 1/2 W Example Ln")

    def test_park_space_on_leased_land(self):
        for name in ("SARATOGA RD (RIVER CLUB)", "SARATOGA RD (RIVER CLU"):
            r = rec(row(SITUSNUMBER="2Q5", SITUSDIRECTION="S", SITUSTREET=name, SITUSTYPE="", LAND_VALUE=0,
                        STRUCTURE_VALUE=56_000, FULL_ADDRESS=f"2Q5 S {name} TRACY CA 95304"))
            self.assertEqual((r.house_no, r.street, r.unit, r.city, r.zip5), (None, "SARATOGA RD", "2Q5", "Tracy", "95304"))
            self.assertEqual(parcels.address(r), "S Saratoga Rd #2Q5")
            self.assertFalse(r.house_use)  # no land of its own: not compared with houses on their lots
            self.assertEqual(parcels.kind_of(r), "o")
        self.assertTrue(rec(row(LAND_VALUE=1)).house_use)


def feature(apn, ring, **props):
    return {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]},
            "properties": {**row(APN=apn), **props}}


SQUARE = [[-121.30, 37.90], [-121.29, 37.90], [-121.29, 37.91], [-121.30, 37.91], [-121.30, 37.90]]


class Snapshot(unittest.TestCase):
    def write(self, folder, pages):
        (folder / "pages").mkdir(parents=True)
        listed = []
        for i, feats in enumerate(pages):
            name = snapshot.page_name(i * 10 + 1)
            with gzip.open(folder / "pages" / name, "wt") as f:
                json.dump({"type": "FeatureCollection", "features": feats}, f)
            listed.append({"file": name, "rows": len(feats)})
        (folder / "manifest.json").write_text(json.dumps({"pages": listed}))

    def test_roll(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            moved = [[x + 0.02, y] for x, y in SQUARE]
            self.write(folder, [[feature("1", SQUARE), feature("2", SQUARE, VALUE_ROLL_YEAR=None)],
                                [feature("1", moved)]])
            self.assertTrue(snapshot.complete(folder))
            roll = sources.load_roll(folder)
            self.assertEqual((sorted(roll.rows), roll.unvalued, roll.merged), (["1"], 1, 1))
            self.assertEqual(json.loads(roll.geoms["1"])["type"], "MultiPolygon")
            self.assertNotIn("MAILSTREET", roll.rows["1"])

    def test_center_of_a_sliver(self):
        # about 1 m^2 at real coordinates: about the origin, the shoelace terms cancel to noise
        ring = [[-121.809391, 37.827656], [-121.809391 + 1e-5, 37.827656], [-121.809391 + 1e-5, 37.827656 + 1e-5],
                [-121.809391, 37.827656 + 1e-5], [-121.809391, 37.827656]]
        x, y = sources.center({"type": "Polygon", "coordinates": [ring]})
        self.assertAlmostEqual(x, -121.809386, places=5)
        self.assertAlmostEqual(y, 37.827661, places=5)


class Areas(unittest.TestCase):
    def test_city_then_place(self):
        big = [[-121.4, 37.8], [-121.2, 37.8], [-121.2, 38.0], [-121.4, 38.0], [-121.4, 37.8]]
        index = areas.Areas([areas.shapes.Region("Stockton", {"type": "Polygon", "coordinates": [SQUARE]})],
                            [areas.shapes.Region("Country Club", {"type": "Polygon", "coordinates": [big]})])
        self.assertEqual(index.at((-121.295, 37.905)), "Stockton")
        self.assertEqual(index.at((-121.25, 37.85)), "Country Club")
        self.assertIsNone(index.at((-120.0, 37.0)))
        self.assertEqual(areas.display_name("MOUNTAIN  HOUSE"), "Mountain House")
        self.assertEqual(areas.display_name("Lincoln Village"), "Lincoln Village")


def pdf(content, to_unicode=None):
    """A one-page PDF whose page draws `content` (bytes) with font /F1; an optional ToUnicode CMap."""
    stream = zlib.compress(content)
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
            b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /TrueType /FirstChar 32 /LastChar 126 /Widths 6 0 R"
            + (b" /ToUnicode 7 0 R" if to_unicode else b"") + b" >>",
            b"[" + b" ".join(b"500" for _ in range(95)) + b"]"]
    if to_unicode:
        objs.append(b"<< /Length %d >>\nstream\n" % len(to_unicode) + to_unicode + b"\nendstream")
    out = b"%PDF-1.4\n"
    for i, body in enumerate(objs, start=1):
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    return out + b"trailer\n<< /Root 1 0 R >>\n%%EOF\n"


class PdfText(unittest.TestCase):
    def test_cells_and_kerned_pieces(self):
        content = (b"BT /F1 10 Tf 1 0 0 1 24 700 Tm (000-5) Tj ET "
                   b"BT /F1 10 Tf 1 0 0 1 49 700 Tm (11) Tj ET "  # starts where "000-5" ends: one cell
                   b"BT /F1 10 Tf 1 0 0 1 120 700 Tm [(1.0)-20(5)] TJ ET "
                   b"BT /F1 10 Tf 1 0 0 1 24 680 Tm (next) Tj 0 -20 Td (line) Tj ET")
        self.assertEqual(list(pdftext.pages(pdf(content))), [[["000-511", "1.05"], ["next"], ["line"]]])

    def test_to_unicode(self):
        cmap = b"begincmap 1 begincodespacerange <20> <7e> endcodespacerange\n2 beginbfrange\n" \
               b"<41> <42> <0054>\n<43> <43> <0052>\nendbfrange\n1 beginbfchar\n<44> <0041>\nendbfchar endcmap"
        content = b"BT /F1 9 Tf 1 0 0 1 10 10 Tm (ACD) Tj ET"  # A->T, C->R, D->A
        self.assertEqual(list(pdftext.pages(pdf(content, cmap))), [[["TRA"]]])


BOOK = (b"BT /F1 9 Tf 1 0 0 1 20 760 Tm (Tax Year: 2026) Tj ET "
        b"BT /F1 9 Tf 1 0 0 1 20 740 Tm (001-001) Tj 70 0 Td (00001) Tj 60 0 Td (7) Tj 60 0 Td (1.000000) Tj"
        b" 60 0 Td (PROP 13 MANDATE) Tj ET "
        b"BT /F1 9 Tf 1 0 0 1 20 725 Tm (001-001) Tj 70 0 Td (08161) Tj 60 0 Td (7) Tj 60 0 Td (.062300) Tj"
        b" 60 0 Td (A BOND) Tj ET "
        b"BT /F1 9 Tf 1 0 0 1 20 705 Tm (TRA) Tj 30 0 Td (001-001) Tj 100 0 Td (7) Tj 60 0 Td (1.062300) Tj"
        b" 60 0 Td (Net of All) Tj ET "
        b"BT /F1 9 Tf 1 0 0 1 20 680 Tm (TOTAL TRA'S WITH TAXRATE) Tj 300 0 Td (%s) Tj ET")


class RateBook(unittest.TestCase):
    def load(self, stated=b"1", year=2026):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "book.pdf"
            path.write_bytes(pdf(BOOK % stated))
            return tra.load_rates(path, year)

    def test_rates(self):
        self.assertEqual(self.load(), {"001001": 0.010623})

    def test_refuses_a_book_that_doesnt_check_out(self):
        with self.assertRaises(SystemExit):
            self.load(stated=b"2")
        with self.assertRaises(SystemExit):
            self.load(year=2025)


if __name__ == "__main__":
    unittest.main()
