"""The LA adapter's roll facts as the shared stage reads them: base years (0 is none, the
improvements' own year), exemptions netted by the roll, and rate areas that levy nothing."""
import io
import unittest
from contextlib import redirect_stderr

from tests import _path  # noqa: F401
import parcels
from counties.la import adapter
from counties.la import fetch as la_fetch
from counties.la.config import COUNTY as LA

RATES = {"00004": 1.2, "00123": 1.1, "09938": 0.0}


def row(**over):
    r = dict.fromkeys(la_fetch.ROLL_FIELDS)
    r.update(AIN="5000", RollYear="2026", UseType="SFR", UseCode="0100", SQFTmain=1500, Roll_LandValue=400000,
             Roll_ImpValue=300000, netTaxableValue=693000, isTaxableParcel="Y", Roll_HomeOwnersExemp=7000,
             Roll_RealEstateExemp=0, Units=1, YearBuilt="1950", EffectiveYearBuilt="1950",
             Roll_LandBaseYear="1988", Roll_ImpBaseYear="1988", SitusHouseNo=4817, SitusStreet="LOCKHAVEN AVE",
             SitusCity="LOS ANGELES CA", SitusZIP5="90041", CENTER_LON=-118.2, CENTER_LAT=34.1,
             TaxRateArea="00123")
    r.update(over)
    return r


def parcel(**over):
    return parcels.from_record(adapter.record(row(**over), RATES), LA)


class BaseYears(unittest.TestCase):
    def test_zero_blank_and_text_are_no_year(self):
        for text in ("0", "0000", "", None, "n/a"):
            with self.subTest(text=text):
                rec = adapter.record(row(Roll_LandBaseYear=text, Roll_ImpBaseYear=text), RATES)
                self.assertIsNone(rec.base_year)
                self.assertIsNone(rec.imp_base_year)

    def test_base_year_zero_is_not_shown_as_the_floor(self):
        self.assertIsNone(parcel(Roll_LandBaseYear="0", Roll_ImpBaseYear="0").props["by"])

    def test_improvement_year_is_read(self):
        rec = adapter.record(row(Roll_LandBaseYear="1975", Roll_ImpBaseYear="2019"), RATES)
        self.assertEqual((rec.base_year, rec.imp_base_year), (1975, 2019))

    def test_rebuild_shows_the_improvement_year_and_is_not_long_held(self):
        p = parcel(Roll_LandBaseYear="1975", Roll_LandValue=94000, Roll_ImpBaseYear="2019",
                   Roll_ImpValue=2_340_000, netTaxableValue=2_427_000, YearBuilt="2019")
        self.assertEqual(p.props["by"], 2019)
        self.assertGreaterEqual(p.held_year, LA.pre_year)
        self.assertIsNone(p.sale_ppsf)  # a rebuild is no sale

    def test_small_addition_keeps_the_land_year(self):
        p = parcel(Roll_LandBaseYear="1975", Roll_LandValue=600000, Roll_ImpBaseYear="2019",
                   Roll_ImpValue=100000, netTaxableValue=693000)
        self.assertEqual(p.props["by"], 1975)
        self.assertLess(p.held_year, LA.pre_year)


class Exemptions(unittest.TestCase):
    def test_partly_exempt_house_is_a_house_with_its_tax(self):
        # The disabled veterans' basic exemption leaves most of the value taxed.
        p = parcel(Roll_HomeOwnersExemp=0, Roll_RealEstateExemp=180671, netTaxableValue=519329)
        self.assertEqual(p.props["kind"], "h")
        self.assertNotIn("ex", p.props)
        self.assertEqual(p.props["tax"], round(519329 * 0.011))

    def test_nothing_left_to_tax_is_exempt(self):
        p = parcel(Roll_HomeOwnersExemp=0, Roll_RealEstateExemp=700000, netTaxableValue=0)
        self.assertIs(p.props["ex"], parcels.EXEMPT)
        self.assertEqual(p.props["kind"], "o")

    def test_roll_flag_not_taxable_is_exempt(self):
        self.assertIs(parcel(isTaxableParcel="N").props["ex"], parcels.EXEMPT)

    def test_zero_rate_area_may_be_exempt(self):
        p = parcel(TaxRateArea="09938", netTaxableValue=31_290_303)
        self.assertEqual(p.props["ex"], parcels.MAY_BE_EXEMPT)
        self.assertNotEqual(p.props["kind"], "h")
        self.assertIsNone(p.props["tax"])

    def test_zero_rate_areas_are_reported(self):
        err = io.StringIO()
        with redirect_stderr(err):
            adapter.report_zero_rate({"09938": 3, "09950": 2})
        self.assertIn("5 roll rows", err.getvalue())
        self.assertIn("09938, 09950", err.getvalue())
        err = io.StringIO()
        with redirect_stderr(err):
            adapter.report_zero_rate({})
        self.assertEqual(err.getvalue(), "")


class NonMarket(unittest.TestCase):
    def test_two_part_test_is_on(self):
        self.assertEqual((LA.non_market_share, LA.non_market_hox_share), (0.4, 0.6))
        est = parcels.MarketEstimator([], LA)
        self.assertTrue(est.is_non_market(0.39, None))
        self.assertFalse(est.is_non_market(0.5, None))
        self.assertTrue(est.is_non_market(0.5, 1))
        self.assertFalse(est.is_non_market(0.6, 1))
        self.assertFalse(est.is_non_market(None, 1))


if __name__ == "__main__":
    unittest.main()
