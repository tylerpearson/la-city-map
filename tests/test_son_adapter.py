"""Sonoma's adapter (pipeline/counties/son/): the parcel-row mapping, areas, the rate book reader,
the Esri polygon conversion and the PDF text decoding, on synthetic rows (no real parcels)."""
import unittest

from tests import _path  # noqa: F401
import counties
import parcels
import stage
from counties.son import adapter, areas, base_year, config, pdf, rates, snapshot, sources

JAN_2016 = 1451635200000  # 2016-01-01 08:00 UTC, midnight Pacific
JUL_2020 = 1593586800000  # 2020-07-01 07:00 UTC, midnight Pacific daylight time


def row(**over):
    a = {"APN": "999-999-999", "Value601RollYear": 2026, "AsmtStatus": "A", "TaxabilityFull": "000",
         "UseCodeType": "Residential", "UseCode": "0010", "BuildingPrimarySize": 1500,
         "Value601Land": 300000, "Value601Structure": 200000, "Value601FixturesRP": 0,
         "Value601NetValue": 493000, "Value601ExemptionHomeowner": 7000, "Value601ExemptionOther": 0,
         "BuildingPrimaryUnitCount": 1, "BuildingSecondaryUnitCount": None,
         "BuildingPrimaryYearBuilt": 1960, "BuildingPrimaryEffectiveYear": 1975,
         "BuildingPrimaryBedRooms": 3, "BuildingPrimaryBaths": 2, "BuildingPrimaryHalfBaths": 1,
         "SitusStreetNo": "122", "SitusDirection": "", "SitusStreetName": "EXAMPLE", "SitusStreetType": "ST",
         "SitusUnitNumber": "", "SitusFormatted2": "SANTA ROSA CA", "POCity": "Santa Rosa",
         "CityType": "Incorporated", "Long": -122.7, "Lat": 38.44, "TaxRateArea": "004000",
         "SaleRecordingDate": None, "SaleSalesPrice": None, "SaleTranserType": None, "SaleMultiParcel": None,
         "SalePriorRecordingDate": None, "SalePriorSalesPrice": None, "SalePriorTransferType": None,
         "SalePriorMultiParcel": None}
    a.update(over)
    return a


def rec(a=None):
    a = a or row()
    return adapter.record("999-999-999", a, est=adapter.estimate(a), rate=0.0112, zip5="95404")


class Registry(unittest.TestCase):
    @unittest.skipUnless("son" in counties.REGISTRY, "needs \"son\" in counties.REGISTRY")
    def test_son(self):
        county = counties.get("son")
        self.assertEqual((county.config.id, county.config.id_base), ("son", 600_000_000))
        self.assertEqual(county.fetch_targets, ("parcels", "zips", "rates"))
        stage.check_config(county.config)

    def test_floor_matches_the_estimate(self):
        self.assertEqual(config.COUNTY.year_floor, base_year.FLOOR)
        self.assertEqual(config.BUCKETS[0][2], base_year.FLOOR)
        self.assertEqual(config.COUNTY.census.county, "097")


class Mapping(unittest.TestCase):
    def test_house(self):
        r = rec()
        self.assertEqual((r.roll_year, r.use_group, r.house_use, r.sqft, r.land, r.imp, r.net_taxable),
                         (2026, "sfr", True, 1500, 300000, 200000, 493000))
        self.assertEqual((r.taxable, r.re_exempt, r.hox, r.units, r.yb, r.eff_yb, r.beds, r.baths),
                         (True, False, True, 1, 1960, 1975, 3, 2.5))
        self.assertEqual((r.house_no, r.direction, r.street, r.unit, r.city, r.zip5, r.center),
                         (122, "", "EXAMPLE ST", "", "Santa Rosa", "95404", (-122.7, 38.44)))
        self.assertEqual((r.base_year, r.market_reset), (base_year.FLOOR, False))
        self.assertTrue(parcels.is_comparable_house(r))
        self.assertEqual(parcels.block_key(r), "example-st-100-even-95404")

    def test_fit_sale(self):
        r = rec(row(SaleRecordingDate=JAN_2016, SaleSalesPrice=round(500000 / base_year.trend(2016, 2026)),
                    SaleTranserType="fv", SaleMultiParcel=0))
        self.assertEqual((r.base_year, r.market_reset), (2016, True))

    def test_daylight_dates(self):
        self.assertEqual(str(sources.day(JUL_2020)), "2020-07-01")  # not June 30: base year 2021
        self.assertEqual(str(sources.day(JAN_2016)), "2016-01-01")
        self.assertIsNone(sources.day(None))
        # The server applies today's daylight rule to every year: these pre-2007 dates fall outside
        # the daylight time of their own year but inside today's window, so they come at 07:00 UTC.
        self.assertEqual(str(sources.day(941266800000)), "1999-10-30")  # 07:00 UTC
        self.assertEqual(str(sources.day(923036400000)), "1999-04-02")  # 07:00 UTC
        self.assertEqual(str(sources.day(942220800000)), "1999-11-10")  # 08:00 UTC
        self.assertEqual(str(sources.day(1583568000000)), "2020-03-07")  # before the switch, 08:00
        self.assertEqual(str(sources.day(1583737200000)), "2020-03-09")  # after it, 07:00
        r = rec(row(SaleRecordingDate=JUL_2020, SaleSalesPrice=round(500000 / base_year.trend(2021, 2026)),
                    SaleTranserType="FV", SaleMultiParcel=0))
        self.assertEqual(r.base_year, 2021)

    def test_unpriced_transfer_is_a_reset(self):
        price = round(500000 / base_year.trend(2016, 2026) / 1.4)  # the roll is 1.4x it, the land under it
        sold = dict(SaleRecordingDate=JAN_2016, SaleSalesPrice=price, SaleTranserType="FV", SaleMultiParcel=0)
        self.assertEqual(rec(row(**sold)).base_year, 2016)  # no later document: an addition, say
        r = rec(row(**sold, CurrentDocDate=JUL_2020))
        self.assertEqual((r.base_year, r.market_reset), (None, False))

    def test_use_groups(self):
        for kind, code, group in (("Residential", "0011", "condo"), ("MultiFamily", "0011", "other"),
                                  ("Residential", "0023", "res_income"), ("MultiFamily", "0034", "res_income"),
                                  ("Commercial", "0110", "ci"), ("Commercial", "0062", "ci"),
                                  ("Commercial", "0940", "other"), ("Agricultural", "0423", "other")):
            with self.subTest(code=code):
                self.assertEqual(adapter.use_group({"UseCodeType": kind, "UseCode": code}), group)
        self.assertFalse(rec(row(UseCode="0023")).house_use)
        self.assertTrue(rec(row(UseCode="0051")).house_use)

    def test_unpriced_transfers(self):
        a = row(SaleRecordingDate=JUL_2020, SaleSalesPrice=0, SaleTranserType="fv", SaleMultiParcel=0)
        self.assertEqual(adapter.sales(a), [base_year.Sale(sources.day(JUL_2020), 0, "FV", False)])
        self.assertEqual((rec(a).base_year, rec(a).market_reset), (None, False))  # not "1988 or earlier"

    def test_prop8_keeps_the_sale_year(self):
        price = round(500000 / base_year.trend(2016, 2026) / 0.4)  # the roll is 0.4x the price
        sold = dict(SaleRecordingDate=JAN_2016, SaleSalesPrice=price, SaleTranserType="FV", SaleMultiParcel=0)
        self.assertIsNone(rec(row(**sold)).base_year)
        self.assertEqual(rec(row(**sold, TaxabilityFull="870")).base_year, 2016)

    def test_units_and_exemptions(self):
        self.assertEqual(rec(row(BuildingSecondaryUnitCount=1)).units, 2)
        veteran = rec(row(Value601ExemptionOther=180671, Value601NetValue=312329, Value601ExemptionCodeOther="E06"))
        self.assertTrue(veteran.re_exempt)
        self.assertIsNone(parcels.exempt_state(veteran))  # partly exempt: taxed on what is left
        self.assertTrue(parcels.is_comparable_house(veteran))
        full = rec(row(Value601ExemptionOther=493000, Value601NetValue=0, Value601ExemptionCodeOther="E79"))
        self.assertIs(parcels.exempt_state(full), parcels.EXEMPT)
        unknown = rec(row(Value601ExemptionCodeOther="E08"))  # a code with no amount
        self.assertTrue(unknown.exempt_unknown)
        self.assertEqual(parcels.exempt_state(unknown), parcels.MAY_BE_EXEMPT)
        self.assertFalse(rec().exempt_unknown)
        self.assertFalse(rec(row(TaxabilityFull="023")).taxable)
        common = rec(row(TaxabilityFull="072", UseCode="0080", Value601Land=0, Value601Structure=0,
                         Value601NetValue=0, Value601ExemptionHomeowner=0))
        self.assertEqual((common.taxable, common.net_taxable), (True, 0))  # value taxed on other APNs

    def test_on_roll(self):
        self.assertEqual(adapter.on_roll(row()), 2026)
        self.assertEqual(adapter.on_roll(row(Value601RollYear=None, TaxabilityFull="033")), 2026)
        self.assertIsNone(adapter.on_roll(row(Value601RollYear=None, TaxabilityFull="000")))
        self.assertIsNone(adapter.on_roll(row(Value601RollYear=None, AsmtStatus=None, TaxabilityFull="033")))


class Areas(unittest.TestCase):
    def test_place(self):
        self.assertEqual(areas.place(True, "SANTA ROSA CA", "Santa Rosa"), "Santa Rosa")
        self.assertEqual(areas.place(False, "SANTA ROSA* CA", "Santa Rosa"), "Near Santa Rosa")
        self.assertEqual(areas.place(False, "GUERNEVILLE* CA", "Guerneville"), "Guerneville")
        self.assertEqual(areas.place(False, "UNINCORP COUNTY CA", "The Sea Ranch"), "Sea Ranch")
        self.assertEqual(areas.place(False, "AREA DUNCANS MILLS CA", "Monte Rio"), "Duncans Mills")
        self.assertEqual(areas.place(True, "SONOMA CA 95476", None), "Sonoma")
        self.assertEqual(areas.place(False, "CALISTOGA* CA", "Calistoga"), "Near Calistoga")
        self.assertEqual(areas.situs_city("GUERNEVILLE* CA", "Guerneville"), "Guerneville")

    def test_nearest(self):
        idx = areas.Areas([((-122.70, 38.44), "Santa Rosa"), ((-122.80, 38.40), "Sebastopol")])
        self.assertEqual(idx.at((-122.70, 38.44)), "Santa Rosa")
        self.assertEqual(idx.at((-122.701, 38.441)), "Santa Rosa")
        self.assertIsNone(idx.at((-122.75, 38.42)))


class Rates(unittest.TestCase):
    def page(self, total="1.169000"):
        return [["TaxYear: 2026"],
                ["001-000", "00001", "7", "1.000000", "PROP 13 TAX RATE"],
                ["001-000", "06700", "7", ".169000", "SOME BOND"],
                ["TRA 001-000", "7", total, "Net ofAll"],
                ["000-511", ".000000"], ["TRA 000-511", ".000000"],
                ["TOTAL TRA'S WITH TAXRATE", "1"]]

    def test_parse(self):
        totals, sums, count, years = rates.parse([self.page()])
        self.assertEqual((totals["001-000"], round(sums["001-000"], 6), count, years), (1.169, 1.169, 1, {"2026"}))

    def test_disagreement_is_refused(self):
        totals, sums, _, _ = rates.parse([self.page("1.170000")])
        self.assertNotAlmostEqual(totals["001-000"], sums["001-000"])


class Geometry(unittest.TestCase):
    def test_rings(self):
        outer = [[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]                 # clockwise: outer (Esri)
        hole = [[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8], [0.2, 0.2]]  # counter-clockwise: hole
        other = [[5, 5], [5, 6], [6, 6], [6, 5], [5, 5]]
        g = snapshot.geojson_geometry({"rings": [outer, hole]})
        self.assertEqual(g["type"], "Polygon")
        self.assertEqual(len(g["coordinates"]), 2)
        self.assertGreater(snapshot.signed_area([tuple(p) for p in g["coordinates"][0]]), 0)  # RFC 7946
        self.assertEqual(snapshot.geojson_geometry({"rings": [outer, other]})["type"], "MultiPolygon")
        self.assertIsNone(snapshot.geojson_geometry({"rings": []}))


class Pdf(unittest.TestCase):
    def test_to_unicode(self):
        cmap = (b"begincodespacerange <00> <FF> endcodespacerange\n2 beginbfchar <01> <0041> <02> <0042> endbfchar\n"
                b"1 beginbfrange <10> <12> <0030> endbfrange")
        width, table = pdf.to_unicode(cmap)
        self.assertEqual((width, table[1], table[2], table[0x10], table[0x12]), (1, "A", "B", "0", "2"))

    def test_lines(self):
        self.assertEqual(pdf.lines([(10, 100, "b"), (0, 100.5, "a"), (0, 80, "c")]), [["a", "b"], ["c"]])


if __name__ == "__main__":
    unittest.main()
