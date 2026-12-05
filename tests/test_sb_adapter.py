"""San Bernardino County's adapter (pipeline/counties/sb/): the roll row mapping, the base-year
fallback, rates with a land-only levy, the raw-file readers and the area names, on synthetic rows
and the small fixtures in tests/fixtures/sb/ (made-up parcels, no owner names)."""
import csv
import gzip
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from tests import _path  # noqa: F401
import parcels
import stage
from counties.sb import adapter, areas, base_year, config, fetch, sources

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "sb"
PID = "9999011010000"


def row(**over):
    r = dict.fromkeys(config.ROLL_FIELDS, "")
    r.update({"PAR BOOK": "9999", "PAR PAGE": "011", "PAR LINE": "01", "PAR TYPE": "0", "PAR SEQ": "000",
              "ROLL YEAR": "2026", "ROLL TYPE": "SEC", "TAX STAT": "1", "USE CODE": "0510", "TRA": "0004091",
              "VAL BASE YR": "2016", "LAND VALUE": "86937", "IMPR VALUE": "202857", "IMPR PEN": "0",
              "PER PRO VAL": "0", "PER PRO PEN": "0", "EX1 AMT": "0", "EX2 AMT": "0", "HOX AMT": "7000"})
    r.update(over)
    return r


BUILDING = sources.Building(1500, 1956, 1970, 3, 2.5, 1, 2015)
SITE = sources.Site(1234, "N", "EXAMPLE AVE", "RANCHO CUCAMONGA", "91701", (-117.6, 34.12))


NO_HISTORY = base_year.History({}, {})


def rec(r=None, building=BUILDING, site=SITE, rate=0.012401, history=NO_HISTORY):
    r = r or row()
    year, _ = adapter.base_year(r, building, 2026, history)
    return adapter.record(sources.pid_of(r), r, building=building, site=site, rate=rate, year=year)


class Config(unittest.TestCase):
    def test_config(self):
        c = config.COUNTY
        self.assertEqual((c.id, c.roll_year, c.fiscal_year, c.year_floor, c.base_year_estimated),
                         ("sb", 2026, "2025-26", 1975, False))
        self.assertEqual((c.census.state, c.census.county), ("06", "071"))
        stage.check_config(c)  # buckets tile 0..9999

    def test_targets(self):
        self.assertEqual(adapter.COUNTY.fetch_targets,
                         ("roll", "characteristics", "parcels", "rates", "areas", "values"))
        with self.assertRaises(SystemExit):
            adapter.COUNTY.open("some.sqlite")


class Mapping(unittest.TestCase):
    def test_house(self):
        r = rec()
        self.assertEqual(r.pid, PID)
        self.assertEqual((r.roll_year, r.use_group, r.house_use, r.sqft, r.land, r.imp, r.net_taxable),
                         (2026, "sfr", True, 1500, 86937, 202857, 282794))
        self.assertEqual((r.taxable, r.re_exempt, r.hox, r.units, r.yb, r.eff_yb, r.beds, r.baths),
                         (True, False, True, 1, 1956, 1970, 3, 2.5))
        # 289,794 is $289,500 bought from July to December 2015, enrolled on the 2016 roll unfactored
        self.assertEqual((r.base_year, r.market_reset, r.imp_base_year), (2016, True, None))
        self.assertEqual((r.house_no, r.direction, r.street, r.unit, r.city, r.zip5, r.center),
                         (1234, "N", "EXAMPLE AVE", "", "Rancho Cucamonga", "91701", (-117.6, 34.12)))
        self.assertTrue(parcels.is_comparable_house(r))
        self.assertEqual(parcels.block_key(r), "n-example-ave-1200-even-91701")
        self.assertEqual(parcels.address(r), "1234 N Example Ave")

    def test_use_groups(self):
        self.assertEqual([adapter.use_group(c) for c in ("0510", "0530", "0531", "0536", "0603", "0210", "0000",
                                                          "0522", "0514")],
                         ["sfr", "condo", "condo", "condo", "res_income", "ci", "other", "other", "other"])
        self.assertFalse(rec(row(**{"USE CODE": "0536"})).house_use)
        self.assertFalse(rec(row(**{"USE CODE": "0531"})).house_use)
        self.assertTrue(rec(row(**{"USE CODE": "0532"})).house_use)

    def test_exempt_and_penalties(self):
        r = rec(row(**{"EX1 TYPE": "10", "EX1 AMT": "150000", "HOX AMT": "0", "IMPR PEN": "100"}))
        self.assertEqual((r.re_exempt, r.hox, r.net_taxable), (True, False, 86937 + 202857 + 100 - 150000))
        self.assertFalse(rec(row(**{"EX1 TYPE": "10", "EX1 AMT": "0"})).re_exempt)  # a type with no amount
        self.assertFalse(rec(row(**{"TAX STAT": "2"})).taxable)
        self.assertEqual(rec(row(**{"EX1 AMT": "999999"})).net_taxable, 0)

    def test_no_site_or_building(self):
        r = rec(building=None, site=None)
        self.assertEqual((r.sqft, r.units, r.yb, r.house_no, r.street, r.city, r.zip5, r.center),
                         (0, None, None, None, "", "", None, None))


class BaseYear(unittest.TestCase):
    """adapter.base_year picks the value's calendar year; base_year.py (tests/test_sb_base_year.py)
    reads it in the roll-year convention."""

    def year(self, building=BUILDING, **over):
        y, source = adapter.base_year(row(**over), building, 2026, NO_HISTORY)
        return y.year, source

    def test_roll_field_first(self):
        self.assertEqual(self.year(**{"LAND VALUE": "100000", "IMPR VALUE": "212345"}), (2015, "roll"))

    def test_roll_field_is_the_next_roll(self):
        """VAL BASE YR is the first roll carrying the value: the year it was set is one earlier, and
        the Prop 13 base roll (1976 on the roll) is the 1975 floor. A value that is no round price
        keeps that year."""
        by = lambda v: self.year(**{"VAL BASE YR": v, "LAND VALUE": "100000", "IMPR VALUE": "212345"})[0]
        self.assertEqual([by(v) for v in ("1975", "1976", "1977", "2026")], [1975, 1975, 1976, 2025])

    def test_second_half_reads_the_next_year(self):
        # $487,500 enrolled on the 2026 roll as set: bought July to December 2025
        self.assertEqual(self.year(**{"VAL BASE YR": "2026", "LAND VALUE": "150000", "IMPR VALUE": "337500"}),
                         (2026, "roll"))
        # the same price bought January to June 2025, factored once
        self.assertEqual(self.year(**{"VAL BASE YR": "2026", "LAND VALUE": "150000", "IMPR VALUE": "347250"}),
                         (2025, "roll"))

    def test_characteristics_when_zero_or_blank(self):
        for blank in ("0", "", "0000"):
            self.assertEqual(self.year(**{"VAL BASE YR": blank, "IMPR VALUE": "212345"}), (2015, "characteristics"))

    def test_characteristics_year_as_is(self):
        old = BUILDING._replace(value_year=1975)
        self.assertEqual(self.year(old, **{"VAL BASE YR": ""}), (1975, "characteristics"))

    def test_none(self):
        late = BUILDING._replace(value_year=2027)  # after the roll's lien date: not this roll's value
        self.assertEqual(self.year(late, **{"VAL BASE YR": "0"}), (None, "none"))
        self.assertEqual(self.year(None, **{"VAL BASE YR": "0"}), (None, "none"))
        self.assertFalse(rec(row(**{"VAL BASE YR": "0"}), building=None).market_reset)

    def test_history_reaches_the_record(self):
        apn = PID[:9]
        moved = row(**{"VAL BASE YR": "2023", "LAND VALUE": "30000", "IMPR VALUE": "83783"})  # 100,000 x 1.13783
        r = rec(moved, history=base_year.History({apn: (1999, 100000)}, {}))
        self.assertEqual((r.base_year, r.market_reset), (1999, False))

    def test_owner_built_house(self):
        """A house built after its lot's base year has its own base year: the year built."""
        built = BUILDING._replace(yb=2022)
        r = rec(row(**{"VAL BASE YR": "2019", "LAND VALUE": "44385", "IMPR VALUE": "403609"}), building=built)
        self.assertEqual((r.base_year, r.imp_base_year, parcels.shown_year(r)), (2018, 2022, 2022))
        self.assertIsNone(adapter.imp_base_year(2022, built, 2026))      # bought with the house
        self.assertIsNone(adapter.imp_base_year(2018, BUILDING._replace(yb=2027), 2026))
        self.assertIsNone(adapter.imp_base_year(None, built, 2026))
        self.assertIsNone(adapter.imp_base_year(2018, None, 2026))


class Rates(unittest.TestCase):
    def setUp(self):
        self.rates = sources.Rates.load(FIXTURES / "rates.json")

    def test_plain_area(self):
        self.assertAlmostEqual(self.rates.rate("0004091", 100, 300), 0.012401)

    def test_land_only_levy_on_the_land_share(self):
        # 1.2308% in all, 0.1125% of it on land only: a quarter land pays 1.1183% + 0.1125% / 4
        self.assertAlmostEqual(self.rates.rate("0009001", 100, 300), (1.2308 - 0.1125 + 0.1125 / 4) / 100)
        self.assertAlmostEqual(self.rates.rate("0009001", 0, 0), 0.012308)

    def test_wrong_year_refused(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.json"
            p.write_text(json.dumps({"rollYear": 2019, "total": {}, "landOnly": {}}))
            with self.assertRaises(SystemExit):
                sources.Rates.load(p)

    def test_stand_ins(self):
        pairs = [("9999011010000", "0004091"), ("9999011020000", "0004091"), ("9999012030000", "0009001"),
                 ("9999012040000", "0009001"), ("9999012050000", "0009001"),
                 ("9999013010000", "0004093"),   # new area: its book's most common known one of its city (004)
                 ("8888022010000", "0009001"),
                 ("8888033010000", "0007254"),   # no 007 on its book: the book's most common
                 ("7777011010000", "0004095")]   # nothing known on its book: the county's most common 004
        self.assertEqual(self.rates.stand_ins(pairs), {"0004093": "0004091", "0007254": "0009001",
                                                       "0004095": "0004091"})

    def test_roll_tra(self):
        self.assertEqual(fetch.roll_tra("009-001"), "0009001")

    def test_layer_amounts(self):
        self.assertEqual([fetch.amount(v) for v in ("86,937", 86937.0, "", None)], [86937, 86937, 0, 0])


class Readers(unittest.TestCase):
    def test_pid(self):
        self.assertEqual(sources.pid_of(row()), PID)
        self.assertTrue(sources.is_parcel(PID))
        self.assertFalse(sources.is_parcel("999901101T001"))
        self.assertFalse(sources.is_parcel("9999011010001"))

    def test_characteristics(self):
        with tempfile.TemporaryDirectory() as d:
            gz = Path(d) / "c.csv.gz"
            with gzip.open(gz, "wt") as out:
                out.write((FIXTURES / "characteristics.csv").read_text())
            b = sources.characteristics(gz)
        self.assertEqual(b["9999011010000"], sources.Building(1500, 1956, 1970, 3, 2.5, 1, 2014))
        self.assertEqual(b["9999011020000"], sources.Building(1600, 1940, 1940, 2, 1, 2, 0))  # two houses
        self.assertEqual(b["9999011030000"], sources.Building(0, 1972, 1980, None, None, 8, 1990))

    def test_parcels_file(self):
        with tempfile.TemporaryDirectory() as d:
            gz = Path(d) / "p.ndjson.gz"
            with gzip.open(gz, "wt") as out:
                out.write((FIXTURES / "parcels.ndjson").read_text())
            sites = sources.sites(gz)
            shapes = list(sources.shapes(gz))
        self.assertEqual(sites["999901101"], SITE._replace(center=(-117.6, 34.12)))
        self.assertEqual(sites["999901102"], sources.Site(None, "", "", "", None, (-117.59, 34.12)))
        self.assertEqual([apn for apn, _ in shapes], ["999901101", "999901102"])
        self.assertEqual(json.loads(shapes[0][1])["type"], "Polygon")

    def test_situs_street(self):
        site = lambda name, kind="ST": sources.site({"SITUS_NBR": 239, "SITUS_NAME": name, "SITUS_TYPE": kind,
                                                     "SITUS_CITY": "COLTON", "SITUS_ZIP": "92324", "center": [0, 0]})
        self.assertEqual((site("11 TH", "AVE").house_no, site("11 TH", "AVE").street), (239, "11TH AVE"))
        self.assertEqual(site("2 MILE", "RD").street, "2 MILE RD")
        self.assertEqual(site("21").street, "21 ST")
        for placeholder in ("0", "00001"):
            self.assertEqual((site(placeholder).house_no, site(placeholder).street), (None, ""))

    def test_fill_zips(self):
        s = lambda no, z, street="JANE ST": sources.Site(no, "N", street, "ONTARIO", z, (0, 0))
        filled = sources.fill_zips({"a": s(101, "91762"), "b": s(105, "91764"), "c": s(109, "91764"),
                                    "d": s(111, None), "e": s(205, None), "f": s(113, None, "OAK ST"),
                                    "g": s(None, None)})
        self.assertEqual({k: v.zip5 for k, v in filled.items()},
                         {"a": "91762", "b": "91764", "c": "91764", "d": "91764", "e": None, "f": None, "g": None})

    def test_parcel_line_round_trip(self):
        a = {"type": "Polygon", "coordinates": [[[0, 0], [2, 0], [2, 2], [0, 0]]]}
        b = {"type": "Polygon", "coordinates": [[[5, 5], [6, 5], [6, 6], [5, 5]]]}
        line = fetch.parcel_line("999901101", {"SITUS_NBR": 7, "SITUS_NAME": "A"}, [a, b])
        self.assertEqual(line["shape"]["type"], "MultiPolygon")
        self.assertEqual(len(line["shape"]["coordinates"]), 2)
        self.assertEqual(list(line)[-1], "shape")  # sources.split_line relies on it
        head, text = sources.split_line(json.dumps(line, separators=(",", ":")) + "\n")
        self.assertEqual((head["apn"], json.loads(text)), ("999901101", line["shape"]))

    def test_slim(self):
        header = ["PAR BOOK", "BILL OWNER", "USE CODE"]
        with tempfile.TemporaryDirectory() as d:
            z = Path(d) / "x.zip"
            with zipfile.ZipFile(z, "w") as zf:
                zf.writestr("roll.txt", "~".join(header) + "\r\n" + "0108~SOMEONE~0510 \r\n0109~~0000\r\n")
            with patch.object(fetch, "ROOT", Path(d)):
                fetch.slim(z, "out.csv.gz", ("PAR BOOK", "USE CODE"), 2)
                with gzip.open(Path(d) / "out.csv.gz", "rt", newline="") as f:
                    self.assertEqual(list(csv.reader(f)), [["PAR BOOK", "USE CODE"], ["0108", "0510"], ["0109", "0000"]])
                with self.assertRaises(SystemExit):
                    fetch.slim(z, "bad.csv.gz", ("PAR BOOK", "NOT A FIELD"), 2)
                with self.assertRaises(SystemExit):
                    fetch.slim(z, "short.csv.gz", ("PAR BOOK",), 3)


class AreaNames(unittest.TestCase):
    def test_names(self):
        name = lambda city, uninc: areas.display_name({"CITY_NAME": city, "UNINC": uninc})
        self.assertEqual(name("CITY OF RANCHO CUCAMONGA", "N"), "Rancho Cucamonga")
        self.assertEqual(name("TOWN OF APPLE VALLEY", "N"), "Apple Valley")
        self.assertEqual(name("FONTANA AREA", "Y"), "Near Fontana")
        self.assertEqual(name("CRESTLINE", "Y"), "Crestline")
        self.assertEqual(name("VALLEY OF ENCHANTMENT", "Y"), "Valley of Enchantment")
        self.assertEqual(name("BIG BEAR LAKE CITY", "Y"), "Near Big Bear Lake")
        self.assertIsNone(name("LOS ANGELES COUNTY", "Y"))

    def test_situs_city(self):
        self.assertEqual([areas.situs_city(c) for c in ("29 PALMS", "CHINO OUTSIDE", "REDLANDS OUT EAST",
                                                         "YUCAIPA OUT", "RANCHO  CUCAMONGA", "VLY OF ENCHANTMENT")],
                         ["Twentynine Palms", "Chino", "Redlands", "Yucaipa", "Rancho Cucamonga",
                          "Valley of Enchantment"])

    def test_index(self):
        square = {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]]}
        idx = areas.Areas.of([{"properties": {"CITY_NAME": "CITY OF REDLANDS", "UNINC": "N"}, "geometry": square},
                              {"properties": {"CITY_NAME": "LOS ANGELES COUNTY", "UNINC": "Y"}, "geometry": square}])
        self.assertEqual(idx.at((0.5, 0.5)), "Redlands")
        self.assertIsNone(idx.at((2, 2)))
        self.assertIsNone(idx.at(None))


if __name__ == "__main__":
    unittest.main()
