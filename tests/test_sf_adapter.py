"""San Francisco's adapter (pipeline/counties/sf/): the roll row mapping, the raw-file readers, the
stdlib XLSX reader and the neighborhood index, on synthetic rows (no owner names, no real parcels)."""
import csv
import gzip
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from tests import _path  # noqa: F401
import counties
import parcels
import stage
import xlsx
from counties.sf import adapter, areas, base_year, config, sources

NO_EVENT = base_year.Estimate(None, "none", False)


def row(**over):
    r = dict.fromkeys(sources.CURRENT_FIELDS, "")
    r.update(PROPLOC="0000 0122 EXAMPLE             ST0000 ", PropertyUse="Residential",
             PropertyType="Single Family Residence", ComplexType="", YRBLT="1925", BATHS="2", BEDS="3",
             UNITS="1", SQFT="1500", OWNRPRCNT="1", EXEMPTYPE="11", TaxableStatus="Taxable", RP1EXMVL1="7000",
             RP1EXMVL2="0", ROLLYEAR="26", RECURRSALD="0", RP1FXTVAL="0", RP1IMPVAL="200000",
             RP1LNDVAL="300000", RP1PPTVAL="0")
    r.update(over)
    return r


def rec(r=None, est=NO_EVENT, legacy_class="D", legacy_area=0, center=(-122.43, 37.75), zip5="94110",
        hox_before=None):
    return adapter.record("9999001", r or row(), est=est, legacy_class=legacy_class, legacy_area=legacy_area,
                          center=center, zip5=zip5, hox_before=hox_before)


class Registry(unittest.TestCase):
    def test_sf(self):
        county = counties.get("sf")
        self.assertEqual((county.config.id, county.config.id_base), ("sf", 100_000_000))
        self.assertEqual(county.fetch_targets, ("rolls", "roll", "shapes", "addresses", "areas"))
        stage.check_config(county.config)  # buckets tile 0..9999

    def test_floor_matches_the_estimate(self):
        self.assertEqual(config.COUNTY.year_floor, base_year.FLOOR)
        self.assertEqual(config.COUNTY.pre_year, base_year.FLOOR + 1)
        self.assertEqual(config.BUCKETS[0][2], base_year.FLOOR)


class Mapping(unittest.TestCase):
    def test_house(self):
        r = rec()
        self.assertEqual((r.roll_year, r.use_group, r.house_use, r.sqft, r.land, r.imp), (2026, "sfr", True, 1500, 300000, 200000))
        self.assertEqual(r.net_taxable, 493000)
        self.assertEqual((r.taxable, r.re_exempt, r.hox, r.units, r.yb, r.eff_yb, r.beds, r.baths),
                         (True, False, True, 1, 1925, None, 3, 2))
        self.assertEqual((r.house_no, r.fraction, r.direction, r.street, r.unit, r.city, r.zip5),
                         (122, "", "", "EXAMPLE ST", "", "San Francisco", "94110"))
        self.assertEqual((r.base_year, r.market_reset, r.rate), (2007, False, config.RATE))
        self.assertTrue(parcels.is_comparable_house(r))
        self.assertEqual(parcels.block_key(r), "example-st-100-even-94110")

    def test_house_needs_the_legacy_dwelling_class(self):
        for klass in ("DBM", "DA", "DD", "DF", "PD", "Z", "TH", ""):
            with self.subTest(klass=klass):
                self.assertFalse(rec(legacy_class=klass).house_use)
        self.assertFalse(rec(row(ComplexType="Condo")).house_use)

    def test_use_groups(self):
        for use, kind, complex_, group in (
                ("Residential", "Single Family Residence", "Condo", "condo"),
                ("Residential", "Single Family Residence", "Co-Op", "condo"),
                ("Residential", "Multi Family Residence", "", "res_income"),
                ("Residential", "Multi Family Residence", "TIC", "res_income"),
                ("Commercial", "Office", "", "ci"), ("Commercial", "Mixed-Unit", "", "ci"),
                ("Commercial", "Timeshare", "", "other"), ("Commercial", "Religious", "", "other"),
                ("Residential", "Vacant", "", "other"), ("Something", "New", "", "other")):
            with self.subTest(kind=kind, complex=complex_):
                self.assertEqual(rec(row(PropertyUse=use, PropertyType=kind, ComplexType=complex_)).use_group, group)

    def test_exemptions_and_status(self):
        church = rec(row(EXEMPTYPE="7", RP1EXMVL1="0", RP1EXMVL2="500000"))
        self.assertEqual((church.re_exempt, church.hox, church.net_taxable), (True, False, 0))
        self.assertFalse(parcels.is_comparable_house(church))
        for status, taxable in (("Taxable", True), ("Taxable Senior Lien", True), ("SBE Assessed", False),
                                ("Non-Taxable Govt", False), ("Non-Taxable Consulate", False)):
            with self.subTest(status=status):
                self.assertEqual(rec(row(TaxableStatus=status)).taxable, taxable)

    def test_net_taxable_counts_fixtures_and_personal_property(self):
        r = rec(row(EXEMPTYPE="", RP1EXMVL1="0", RP1FXTVAL="1000", RP1PPTVAL="500"))
        self.assertEqual(r.net_taxable, 501500)

    def test_sqft_falls_back_to_the_legacy_roll(self):
        self.assertEqual(rec(row(SQFT="0"), legacy_area=1200).sqft, 1200)

    def test_unknowns(self):
        r = rec(row(YRBLT="0", PROPLOC="0000 0000 EXAMPLE             ST0000 ", ROLLYEAR="", BEDS="0", BATHS=""),
                center=None, zip5=None)
        self.assertEqual((r.yb, r.house_no, r.roll_year, r.center, r.zip5, r.beds, r.baths),
                         (None, None, None, None, None, None, None))

    def test_market_reset_needs_the_whole_parcel(self):
        est = base_year.Estimate(2025, "jump+sale", False)
        self.assertTrue(rec(est=est).market_reset)
        self.assertEqual(rec(est=est).base_year, 2025)
        self.assertFalse(rec(row(OWNRPRCNT="0.5"), est=est).market_reset)
        self.assertTrue(rec(row(OWNRPRCNT="1.0"), est=est).market_reset)

    def test_a_pending_sale_shows_its_year_when_the_homeowners_exemption_changed(self):
        est = base_year.Estimate(None, "none", False, 20250821)
        self.assertEqual(rec(est=est).base_year, 2007)                       # no earlier roll to compare
        self.assertEqual(rec(est=est, hox_before=True).base_year, 2007)      # kept it: not confirmed
        self.assertEqual(rec(row(EXEMPTYPE=""), est=est, hox_before=True).base_year, 2026)   # lost it
        self.assertEqual(rec(est=est, hox_before=False).base_year, 2026)     # gained it
        self.assertFalse(rec(est=base_year.Estimate(2024, "jump+sale", False, 20250301)).market_reset)

    def test_history_adds_this_roll(self):
        h = adapter.history_of({2025: (1, 2, 0)}, row(RECURRSALD="250815"))
        self.assertEqual(h, {2025: (1, 2, 0), 2026: (300000, 200000, 20250815)})


def write_gz_csv(path, header, rows):
    with gzip.open(path, "wt", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


class Sources(unittest.TestCase):
    def test_dates_and_points(self):
        self.assertEqual(sources.yymmdd("250815"), 20250815)
        self.assertEqual(sources.yymmdd("991231"), 19991231)
        self.assertEqual(sources.yymmdd("0"), 0)
        self.assertEqual(sources.sale_date("2015-06-01T00:00:00.000"), 20150601)
        self.assertEqual(sources.sale_date(""), 0)
        self.assertEqual(sources.point("POINT (-122.42 37.81)"), (-122.42, 37.81))
        self.assertIsNone(sources.point(""))
        self.assertEqual((sources.number("0.0"), sources.number("27965"), sources.number("")), (0, 27965, 0))
        self.assertEqual(sources.pid_of("0001 001"), "0001001")

    def test_zip_prefers_the_situs_address(self):
        from counties.sf import situs
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.csv.gz"
            write_gz_csv(path, config.ADDRESS_FIELDS, [
                ("9999001", "10", "OTHER", "ST", "", "94112"), ("9999001", "12", "OTHER", "ST", "", "94112"),
                ("9999001", "122", "EXAMPLE", "ST", "", "94110"),
                ("9999002", "5", "OTHER", "ST", "", "94115"), ("9999002", "7", "OTHER", "ST", "", "94109"),
                ("9999003", "1", "X", "ST", "", ""),
            ])
            situses = {pid: situs.parse(p) for pid, p in (
                ("9999001", "0000 0122 EXAMPLE             ST0000"), ("9999002", "0000 0001 NONE                ST0000"),
                ("9999003", "0000 0001 X                   ST0000"))}
            self.assertEqual(sources.zips(path, situses), {"9999001": "94110", "9999002": "94109"})

    def test_condo_units_share_their_lot(self):
        lot = {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.ndjson.gz"
            with gzip.open(path, "wt") as f:
                for r in ({"blklot": "9999001", "mapblklot": "9999001", "center": [0.5, 0.4], "shape": lot},
                          {"blklot": "9999101", "mapblklot": "9999001", "center": [0.5, 0.4], "shape": None},
                          {"blklot": "9999200", "mapblklot": "9999200", "center": None, "shape": None}):
                    f.write(json.dumps(r) + "\n")
            geom, centers = sources.shapes(path, {"9999001", "9999101", "9999200", "9999300"})
            self.assertEqual(set(geom), {"9999001", "9999101"})
            self.assertEqual(geom["9999001"], geom["9999101"])
            self.assertEqual(centers, {"9999001": (0.5, 0.4), "9999101": (0.5, 0.4)})


SHEET = ('<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
         '<sheetData>{}</sheetData></worksheet>')


def workbook(path):
    """Two sheets, the wanted one second, with shared and inline strings and a skipped cell."""
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {ns} xmlns:r="{rel}"><sheets>'
                   '<sheet name="Key" sheetId="1" r:id="rId1"/><sheet name="Roll Data" sheetId="2" r:id="rId2"/>'
                   '</sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
                   '<Relationship Id="rId2" Target="worksheets/sheet9.xml"/></Relationships>')
        z.writestr("xl/sharedStrings.xml", f'<sst {ns}><si><t>PROPLOC</t></si><si><t>UNITS</t></si>'
                   '<si><r><t>0000 0122 </t></r><r><t>EXAMPLE</t></r></si></sst>')
        z.writestr("xl/worksheets/sheet1.xml", SHEET.format('<row r="1"><c r="A1" t="inlineStr"><is><t>key</t></is></c></row>'))
        z.writestr("xl/worksheets/sheet9.xml", SHEET.format(
            '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="s"><v>1</v></c></row>'
            '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2" t="inlineStr"><is><t>x</t></is></c><c r="C2"><v>4</v></c></row>'))


class Xlsx(unittest.TestCase):
    def test_sheet_by_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "w.xlsx"
            workbook(path)
            self.assertEqual(list(xlsx.rows(path, "Roll Data")),
                             [["PROPLOC", "", "UNITS"], ["0000 0122 EXAMPLE", "x", "4"]])
            self.assertEqual(list(xlsx.rows(path, "Key")), [["key"]])
            with self.assertRaises(SystemExit):
                list(xlsx.rows(path, "Roll Data 2026-2027"))

    def test_column(self):
        self.assertEqual((xlsx.column("A1"), xlsx.column("Z9"), xlsx.column("AB12")), (0, 25, 27))


class Areas(unittest.TestCase):
    def test_neighborhood_names(self):
        square = {"type": "MultiPolygon", "coordinates": [[[[-122.44, 37.74], [-122.42, 37.74], [-122.42, 37.76],
                                                            [-122.44, 37.76], [-122.44, 37.74]]]]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "n.geojson"
            path.write_text(json.dumps({"features": [{"properties": {"nhood": "Noe Valley"}, "geometry": square}]}))
            index = areas.Areas.load(path)
        self.assertEqual(index.at((-122.43, 37.75)), "Noe Valley, San Francisco")
        self.assertIsNone(index.at((-122.40, 37.75)))
        self.assertIsNone(index.at(None))


if __name__ == "__main__":
    unittest.main()
