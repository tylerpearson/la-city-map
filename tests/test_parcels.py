"""parcels: roll-row helpers, from_row and the market estimate."""
import unittest
from types import SimpleNamespace

from tests import _path  # noqa: F401
import config
import fetch
import parcels

RATES = {"00004": 1.2, "00123": 1.0}


def row(**over):
    """A roll row with every ROLL_FIELDS key None, then `over`."""
    r = dict.fromkeys(fetch.ROLL_FIELDS)
    r.update(over)
    return r


def house(**over):
    base = dict(AIN="1", UseCode="0100", UseType="R-I", SQFTmain=1200, Roll_ImpValue=100000,
                Roll_RealEstateExemp=0, Units=1, isTaxableParcel="Y", TaxRateArea="00123",
                netTaxableValue=300000, Roll_LandBaseYear="1980", SitusHouseNo=4817,
                SitusStreet="LOCKHAVEN AVE", SitusZIP5="90041", SitusCity="LOS ANGELES CA",
                CENTER_LON=-118.2, CENTER_LAT=34.1)
    return row(**{**base, **over})


class Address(unittest.TestCase):
    def test_fraction_direction_unit(self):
        r = row(SitusHouseNo=1234, SitusFraction="1/2", SitusDirection="N",
                SitusStreet="FIGUEROA ST", SitusUnit="5")
        self.assertEqual(parcels.address(r), "1234 1/2 N Figueroa St #5")

    def test_plain(self):
        self.assertEqual(parcels.address(row(SitusHouseNo=12, SitusStreet="ELM ST ")), "12 Elm St")

    def test_city(self):
        self.assertEqual(parcels.city(row(SitusCity="LOS ANGELES CA")), "Los Angeles")
        self.assertEqual(parcels.city(row()), "")

    def test_zip5(self):
        self.assertEqual(parcels.zip5(row(SitusZIP5="90041")), "90041")
        self.assertIsNone(parcels.zip5(row(SitusZIP5="9004")))
        self.assertIsNone(parcels.zip5(row(SitusZIP5="9004A")))
        self.assertIsNone(parcels.zip5(row()))


class BlockKey(unittest.TestCase):
    def test_odd(self):
        self.assertEqual(parcels.block_key(house()), "lockhaven-ave-4800-odd-90041")

    def test_even(self):
        self.assertEqual(parcels.block_key(house(SitusHouseNo=4900)), "lockhaven-ave-4900-even-90041")

    def test_missing_parts(self):
        for field in ("SitusHouseNo", "SitusStreet", "SitusZIP5"):
            with self.subTest(field=field):
                self.assertIsNone(parcels.block_key(house(**{field: None})))

    def test_direction_separates_faces(self):
        north = house(SitusHouseNo=100, SitusDirection="N", SitusStreet="DIANTHUS ST", SitusZIP5="90266")
        south = house(SitusHouseNo=100, SitusDirection="S", SitusStreet="DIANTHUS ST", SitusZIP5="90266")
        self.assertNotEqual(parcels.block_key(north), parcels.block_key(south))

    def test_blank_direction_keeps_old_key(self):
        for d in (" ", None):
            with self.subTest(direction=d):
                self.assertEqual(parcels.block_key(house(SitusDirection=d)), "lockhaven-ave-4800-odd-90041")

    def test_direction_prefix(self):
        south = house(SitusHouseNo=120, SitusDirection="S", SitusStreet="DIANTHUS ST", SitusZIP5="90266")
        self.assertEqual(parcels.block_key(south), "s-dianthus-st-100-even-90266")

    def test_direction_two_word_street(self):
        west = house(SitusHouseNo=1501, SitusDirection="W", SitusStreet="OLYMPIC BLVD", SitusZIP5="90015")
        self.assertEqual(parcels.block_key(west), "w-olympic-blvd-1500-odd-90015")


class KindOf(unittest.TestCase):
    def test_house(self):
        self.assertEqual(parcels.kind_of(house()), "h")

    def test_apartments(self):
        self.assertEqual(parcels.kind_of(row(UseCode="0500", UseType="R-I")), "a")

    def test_commercial(self):
        self.assertEqual(parcels.kind_of(row(UseCode="1100", UseType="C/I")), "c")

    def test_other(self):
        self.assertEqual(parcels.kind_of(row(UseCode="8800", UseType="MISC")), "o")

    def test_house_disqualifiers(self):
        for over in ({"SQFTmain": 400}, {"Roll_ImpValue": 0}, {"Roll_RealEstateExemp": 7000},
                     {"Units": 2}, {"UseCode": "010C"}):
            with self.subTest(**over):
                self.assertNotEqual(parcels.kind_of(house(**over)), "h")


class FromRow(unittest.TestCase):
    def test_house(self):
        p = parcels.from_row(house(), RATES)
        self.assertEqual(p.props["tax"], 3000)
        self.assertEqual(p.props["tpsf"], 2.5)
        self.assertEqual(p.props["blk"], "lockhaven-ave-4800-odd-90041")
        self.assertNotIn("ex", p.props)
        self.assertEqual(p.city, "Los Angeles")
        self.assertEqual(p.center, (-118.2, 34.1))
        self.assertIsNone(p.sale_ppsf)

    def test_not_taxable_is_exempt(self):
        p = parcels.from_row(house(isTaxableParcel="N"), RATES)
        self.assertTrue(p.props["ex"])
        self.assertNotIn("tpsf", p.props)

    def test_unknown_tra_uses_default(self):
        p = parcels.from_row(house(TaxRateArea="99999"), RATES)
        self.assertAlmostEqual(p.rate, 0.012)
        self.assertEqual(p.props["tax"], 3600)

    def test_tpsf_only_above_400_sqft(self):
        p = parcels.from_row(row(AIN="2", UseType="MISC", SQFTmain=400, isTaxableParcel="Y",
                                 TaxRateArea="00123", netTaxableValue=100000), RATES)
        self.assertNotIn("tpsf", p.props)

    def test_recent_sale_ppsf(self):
        p = parcels.from_row(house(Roll_LandBaseYear=str(config.RECENT_SALE_FROM),
                                   Roll_LandValue=500000, Roll_ImpValue=100000), RATES)
        self.assertEqual(p.sale_ppsf, 500)


def sale(i, ppsf=500.0):
    center = (-118.2 + (i % 5) * 0.0005, 34.1 + (i // 5) * 0.0005)
    return SimpleNamespace(sale_ppsf=ppsf, center=center)


def subject(by):
    props = {"kind": "h", "by": by, "tax": 3000, "sqft": 1000}
    return SimpleNamespace(props=props, center=(-118.199, 34.1005), rate=0.01)


class Market(unittest.TestCase):
    def setUp(self):
        self.est = parcels.MarketEstimator([sale(i) for i in range(15)])

    def test_counts_sales(self):
        self.assertEqual(self.est.count, 15)

    def test_old_base_year(self):
        p = subject(1980)
        self.est.apply(p)
        self.assertEqual(p.props["mkt"], 500000)
        self.assertEqual(p.props["mktTax"], 5000)
        self.assertEqual(p.props["gap"], 2000)

    def test_recent_base_year_has_no_gap(self):
        p = subject(config.RECENT_SALE_FROM)
        self.est.apply(p)
        self.assertEqual(p.props["gap"], 0)
        self.assertEqual(p.props["mktTax"], 3000)

    def test_skips_non_houses(self):
        p = subject(1980)
        p.props["kind"] = "a"
        self.est.apply(p)
        self.assertNotIn("mkt", p.props)


if __name__ == "__main__":
    unittest.main()
