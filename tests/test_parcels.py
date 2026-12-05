"""parcels: record helpers, from_record and the market estimate, fed LA roll rows through the LA
adapter (counties/la/adapter.py), so each case also checks the adapter's mapping."""
import dataclasses
import unittest
from types import SimpleNamespace

from tests import _path  # noqa: F401
import fire
import parcels
from counties.la import adapter as la
from counties.la import fetch
from counties.la.config import COUNTY as LA

# The non-market test's one-part form, pinned so these tests do not move with LA's tuning.
ONE_PART = dataclasses.replace(LA, non_market_share=0.25, non_market_hox_share=0.0)

RATES = {"00004": 1.2, "00123": 1.0}


def rec(r):
    return la.record(r, RATES)


def from_row(r, rates=RATES, perimeters=None, center=None):
    return parcels.from_record(la.record(r, rates), LA, perimeters, center)


def address(r):
    return parcels.address(rec(r))


def block_key(r):
    return parcels.block_key(rec(r))


def kind_of(r):
    return parcels.kind_of(rec(r))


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
        self.assertEqual(address(r), "1234 1/2 N Figueroa St #5")

    def test_plain(self):
        self.assertEqual(address(row(SitusHouseNo=12, SitusStreet="ELM ST ")), "12 Elm St")

    def test_ordinal_suffix_lower_case(self):
        self.assertEqual(address(row(SitusHouseNo=400, SitusStreet="6TH ST")), "400 6th St")
        self.assertEqual(address(row(SitusHouseNo=1400, SitusDirection="W", SitusStreet="153RD ST")),
                         "1400 W 153rd St")
        self.assertEqual(address(row(SitusHouseNo=5, SitusStreet="O'NEIL WAY", SitusUnit="2B")),
                         "5 O'Neil Way #2B")

    def test_street_name(self):
        r = row(SitusHouseNo=1234, SitusFraction="1/2", SitusDirection="N",
                SitusStreet="FIGUEROA ST", SitusUnit="5")
        self.assertEqual(parcels.street_name(rec(r)), "N Figueroa St")
        self.assertEqual(parcels.street_name(rec(row(SitusHouseNo=1400, SitusDirection="W", SitusStreet="153RD ST"))),
                         "W 153rd St")
        self.assertEqual(from_row(r).street, "N Figueroa St")

    def test_city(self):
        self.assertEqual(la.city(row(SitusCity="LOS ANGELES CA")), "Los Angeles")
        self.assertEqual(la.city(row()), "")

    def test_zip5(self):
        self.assertEqual(la.zip5(row(SitusZIP5="90041")), "90041")
        self.assertIsNone(la.zip5(row(SitusZIP5="9004")))
        self.assertIsNone(la.zip5(row(SitusZIP5="9004A")))
        self.assertIsNone(la.zip5(row()))


class BlockKey(unittest.TestCase):
    def test_odd(self):
        self.assertEqual(block_key(house()), "lockhaven-ave-4800-odd-90041")

    def test_even(self):
        self.assertEqual(block_key(house(SitusHouseNo=4900)), "lockhaven-ave-4900-even-90041")

    def test_missing_parts(self):
        for field in ("SitusHouseNo", "SitusStreet", "SitusZIP5"):
            with self.subTest(field=field):
                self.assertIsNone(block_key(house(**{field: None})))

    def test_direction_separates_faces(self):
        north = house(SitusHouseNo=100, SitusDirection="N", SitusStreet="DIANTHUS ST", SitusZIP5="90266")
        south = house(SitusHouseNo=100, SitusDirection="S", SitusStreet="DIANTHUS ST", SitusZIP5="90266")
        self.assertNotEqual(block_key(north), block_key(south))

    def test_blank_direction_keeps_old_key(self):
        for d in (" ", None):
            with self.subTest(direction=d):
                self.assertEqual(block_key(house(SitusDirection=d)), "lockhaven-ave-4800-odd-90041")

    def test_direction_prefix(self):
        south = house(SitusHouseNo=120, SitusDirection="S", SitusStreet="DIANTHUS ST", SitusZIP5="90266")
        self.assertEqual(block_key(south), "s-dianthus-st-100-even-90266")

    def test_direction_two_word_street(self):
        west = house(SitusHouseNo=1501, SitusDirection="W", SitusStreet="OLYMPIC BLVD", SitusZIP5="90015")
        self.assertEqual(block_key(west), "w-olympic-blvd-1500-odd-90015")


class KindOf(unittest.TestCase):
    def test_house(self):
        self.assertEqual(kind_of(house()), "h")

    def test_apartments(self):
        self.assertEqual(kind_of(row(UseCode="0500", UseType="R-I")), "a")

    def test_commercial(self):
        self.assertEqual(kind_of(row(UseCode="1100", UseType="C/I")), "c")

    def test_other(self):
        self.assertEqual(kind_of(row(UseCode="8800", UseType="MISC")), "o")

    def test_house_disqualifiers(self):
        for over in ({"SQFTmain": 400}, {"Roll_ImpValue": 0}, {"isTaxableParcel": "N"},
                     {"Roll_RealEstateExemp": 300000, "netTaxableValue": 0}, {"Units": 2}, {"UseCode": "010C"}):
            with self.subTest(**over):
                self.assertNotEqual(kind_of(house(**over)), "h")


class FromRow(unittest.TestCase):
    def test_house(self):
        p = from_row(house(), RATES)
        self.assertEqual(p.props["tax"], 3000)
        self.assertEqual(p.props["tv"], 300000)  # netTaxableValue: tv × rate is tax
        self.assertEqual(p.props["tpsf"], 2.5)
        self.assertEqual(p.props["blk"], "lockhaven-ave-4800-odd-90041")
        self.assertNotIn("ex", p.props)
        self.assertEqual(p.city, "Los Angeles")
        self.assertEqual(p.center, (-118.2, 34.1))
        self.assertIsNone(p.sale_ppsf)

    def test_not_taxable_is_exempt(self):
        p = from_row(house(isTaxableParcel="N"), RATES)
        self.assertTrue(p.props["ex"])
        self.assertNotIn("tpsf", p.props)

    def test_partly_exempt_house_is_a_taxed_house(self):
        # A disabled veteran's exemption that leaves value to tax: a house with its real tax.
        p = from_row(house(Roll_LandValue=400000, Roll_RealEstateExemp=180671, netTaxableValue=219329))
        self.assertEqual(p.props["kind"], "h")
        self.assertNotIn("ex", p.props)
        self.assertEqual((p.props["tax"], p.props["tv"]), (2193, 219329))
        self.assertIn("tpsf", p.props)

    def test_exempt_when_exemptions_take_all_the_value(self):
        p = from_row(house(Roll_LandValue=400000, Roll_RealEstateExemp=500000, netTaxableValue=0))
        self.assertIs(p.props["ex"], parcels.EXEMPT)
        self.assertNotEqual(p.props["kind"], "h")

    def test_no_value_is_not_exempt(self):
        r = rec(row(AIN="5", UseType="MISC", isTaxableParcel="Y", TaxRateArea="00123", netTaxableValue=0))
        self.assertIsNone(parcels.exempt_state(r))

    def test_may_be_exempt_shows_no_tax(self):
        r = dataclasses.replace(rec(house()), exempt_unknown=True)
        p = parcels.from_record(r, LA)
        self.assertEqual(p.props["ex"], parcels.MAY_BE_EXEMPT)
        self.assertNotEqual(p.props["kind"], "h")
        self.assertIsNone(p.props["tax"])
        self.assertIsNone(p.props["tv"])
        self.assertNotIn("tpsf", p.props)
        self.assertNotIn("tax", parcels.tile_props(p.props, "la"))

    def test_rate_area_with_no_rate_may_be_exempt(self):
        p = from_row(house(TaxRateArea="09938"), {**RATES, "09938": 0.0})
        self.assertEqual(p.props["ex"], parcels.MAY_BE_EXEMPT)
        self.assertNotEqual(p.props["kind"], "h")

    def test_unknown_tra_uses_default(self):
        p = from_row(house(TaxRateArea="99999"), RATES)
        self.assertAlmostEqual(p.rate, 0.012)
        self.assertEqual(p.props["tax"], 3600)

    def test_tpsf_only_above_400_sqft(self):
        p = from_row(row(AIN="2", UseType="MISC", SQFTmain=400, isTaxableParcel="Y",
                                 TaxRateArea="00123", netTaxableValue=100000), RATES)
        self.assertNotIn("tpsf", p.props)

    def test_recent_sale_ppsf(self):
        p = from_row(house(Roll_LandBaseYear=str(LA.recent_sale_from),
                                   Roll_LandValue=500000, Roll_ImpValue=100000), RATES)
        self.assertEqual(p.sale_ppsf, 500)

    def test_assessed(self):
        p = from_row(house(Roll_LandValue=500000, Roll_ImpValue=100000), RATES)
        self.assertEqual(p.assessed, 600000)
        self.assertEqual(from_row(house(Roll_LandValue=None, Roll_ImpValue=None), RATES).assessed, 0)

    def test_hox_prop(self):
        self.assertEqual(from_row(house(Roll_HomeOwnersExemp=7000), RATES).props["hox"], 1)
        self.assertNotIn("hox", from_row(house(Roll_HomeOwnersExemp=0), RATES).props)
        self.assertIn("hox", parcels.TILE_PROPS)
        self.assertIn("nq", parcels.TILE_PROPS)
        self.assertIn("share", parcels.TILE_PROPS)
        self.assertNotIn("tv", parcels.TILE_PROPS)  # in block house records and search only


class RecordRules(unittest.TestCase):
    def test_no_market_reset_is_no_comp(self):
        r = rec(house(Roll_LandBaseYear=str(LA.recent_sale_from), Roll_LandValue=500000, Roll_ImpValue=100000))
        self.assertEqual(parcels.from_record(r, LA).sale_ppsf, 500)
        r = dataclasses.replace(r, market_reset=False)
        self.assertIsNone(parcels.from_record(r, LA).sale_ppsf)

    def test_rebuild_shows_its_improvement_year(self):
        # Land from 1975, a house built in 2019 that carries most of the value.
        r = dataclasses.replace(rec(house(Roll_LandBaseYear="1975", Roll_LandValue=94000, Roll_ImpValue=2_340_000,
                                          YearBuilt="2019")), imp_base_year=2019)
        p = parcels.from_record(r, LA)
        self.assertEqual(p.props["by"], 2019)
        self.assertEqual(p.held_year, round((94000 * 1975 + 2_340_000 * 2019) / 2_434_000))

    def test_addition_to_an_old_house_keeps_the_land_year(self):
        # Improvements over half the value, but the 1950 house was not rebuilt in 2019.
        r = dataclasses.replace(rec(house(Roll_LandBaseYear="1975", Roll_LandValue=100000, Roll_ImpValue=150000,
                                          YearBuilt="1950", EffectiveYearBuilt="1960")), imp_base_year=2019)
        self.assertEqual(parcels.from_record(r, LA).props["by"], 1975)
        # Its effective year moved with the work: a rebuild.
        r = dataclasses.replace(r, eff_yb=2018)
        self.assertEqual(parcels.from_record(r, LA).props["by"], 2019)

    def test_an_earlier_improvement_year_is_ignored(self):
        r = dataclasses.replace(rec(house(Roll_LandBaseYear="2010", Roll_LandValue=500000, Roll_ImpValue=500000)),
                                imp_base_year=1990)
        p = parcels.from_record(r, LA)
        self.assertEqual((p.props["by"], p.held_year), (2010, 2010))

    def test_pending_sale_has_no_held_year_and_is_no_comp(self):
        r = dataclasses.replace(rec(house(Roll_LandBaseYear="2025")), pending=True)
        p = parcels.from_record(r, LA)
        self.assertEqual((p.props["by"], p.held_year, p.pending, p.sale_ppsf), (2025, None, True, None))

    def test_years_after_the_roll_read_the_roll_year_and_are_no_comps(self):
        r = rec(house(Roll_LandBaseYear=str(LA.roll_year + 1)))
        p = parcels.from_record(r, LA)
        self.assertEqual((p.props["by"], p.held_year, p.sale_ppsf), (LA.roll_year, LA.roll_year, None))

    def test_placeholder_value_the_homeowners_exemption_takes_is_not_exempt(self):
        r = dataclasses.replace(rec(house()), land=5, imp=5, net_taxable=0, hox=True, re_exempt=False)
        self.assertIsNone(parcels.exempt_state(r))
        self.assertIs(parcels.exempt_state(dataclasses.replace(r, re_exempt=True)), parcels.EXEMPT)
        self.assertIs(parcels.exempt_state(dataclasses.replace(r, hox=False)), parcels.EXEMPT)

    def test_small_addition_keeps_the_land_year(self):
        r = dataclasses.replace(rec(house(Roll_LandBaseYear="1975", Roll_LandValue=500000, Roll_ImpValue=400000)),
                                imp_base_year=2010)
        p = parcels.from_record(r, LA)
        self.assertEqual(p.props["by"], 1975)
        self.assertEqual(p.held_year, 1991)  # (500k × 1975 + 400k × 2010) / 900k ≈ 1990.6

    def test_without_improvement_year_both_are_the_land_year(self):
        r = rec(house(Roll_LandBaseYear="1980", Roll_LandValue=500000))
        self.assertEqual((parcels.shown_year(r), parcels.held_year(r)), (1980, 1980))
        r = dataclasses.replace(r, imp_base_year=1970)  # an earlier improvement year never shows
        self.assertEqual(parcels.shown_year(r), 1980)

    def test_rebuild_is_no_sale(self):
        # A recent improvement year on old land is a rebuild, not a sale at market: no comp.
        r = dataclasses.replace(rec(house(Roll_LandBaseYear="1980", Roll_LandValue=100000, Roll_ImpValue=900000,
                                          YearBuilt=str(LA.recent_sale_from + 1))),
                                imp_base_year=LA.recent_sale_from + 1)
        p = parcels.from_record(r, LA)
        self.assertEqual(p.props["by"], LA.recent_sale_from + 1)
        self.assertIsNone(p.sale_ppsf)

    def test_tile_props_end_in_region(self):
        props = parcels.tile_props(from_row(house()).props, "la")
        self.assertEqual(list(props)[-1], "rg")
        self.assertEqual(props["rg"], "la")
        self.assertNotIn("sqft", props)

    def test_props_order(self):
        p = from_row(house(Roll_HomeOwnersExemp=7000, YearBuilt="1950", EffectiveYearBuilt="1990"))
        self.assertEqual(list(p.props), ["kind", "addr", "by", "tax", "tv", "sqft", "yb", "bd", "ba", "tpsf", "hox",
                                         "blk", "remod"])
        self.assertTrue(p.props["remod"])

    def test_sort_key_uses_the_raw_street(self):
        p = from_row(house(SitusStreet="ELM ST ", SitusHouseNo=12, AIN="77"))
        self.assertEqual(p.sort_key, ("ELM ST ", 12, "77"))
        self.assertEqual(p.props["addr"], "12 Elm St")


class StubPerimeters:
    """Every point is inside the Eaton fire."""

    def fire_at(self, pt):
        return "Eaton"


class Burned(unittest.TestCase):
    def burned_house(self, **over):
        fields = dict(UseType="SFR", Roll_ImpValue=0, Roll_LandValue=500000, Roll_HomeOwnersExemp=7000,
                      YearBuilt="1947", Bedrooms=3, Bathrooms=2)
        return from_row(house(**{**fields, **over}), RATES, StubPerimeters())

    def test_burned_house_lot(self):
        p = self.burned_house(Roll_LandBaseYear=str(LA.recent_sale_from + 1))
        self.assertEqual(p.props["kind"], "o")
        self.assertEqual(p.props["burned"], "Eaton")
        self.assertEqual(p.props["sqft"], 0)
        self.assertNotIn("tpsf", p.props)
        for key in ("yb", "bd", "ba"):
            self.assertIsNone(p.props[key])
        self.assertEqual(p.props["blk"], "lockhaven-ave-4800-odd-90041")
        self.assertEqual(p.props["hox"], 1)
        self.assertEqual(p.props["tax"], 3000)
        self.assertIsNone(p.sale_ppsf)  # a 2025 base year on a burned lot is never a comp

    def test_burned_with_a_little_building_value_is_not_a_house(self):
        p = self.burned_house(Roll_ImpValue=fire.BURNED_IMP - 1)
        self.assertEqual(p.props["kind"], "o")
        self.assertTrue(parcels.is_comparable_house(rec(house(Roll_ImpValue=fire.BURNED_IMP - 1))))

    def test_burned_apartments_keep_their_kind(self):
        p = from_row(row(AIN="3", UseCode="0500", UseType="R-I", Units=4, Roll_ImpValue=0,
                                 SQFTmain=3000, isTaxableParcel="Y", TaxRateArea="00123", netTaxableValue=100000,
                                 CENTER_LON=-118.1, CENTER_LAT=34.2), RATES, StubPerimeters())
        self.assertEqual(p.props["kind"], "a")
        self.assertEqual(p.props["burned"], "Eaton")
        self.assertEqual(p.props["units"], 4)
        self.assertNotIn("blk", p.props)
        self.assertNotIn("tpsf", p.props)

    def test_tested_at_the_given_center(self):
        seen = []
        stub = SimpleNamespace(fire_at=lambda pt: seen.append(pt) or "Eaton")
        p = from_row(house(Roll_ImpValue=0, CENTER_LON=None, CENTER_LAT=None), RATES, stub, (-118.1, 34.2))
        self.assertEqual((p.props["burned"], p.center, seen), ("Eaton", (-118.1, 34.2), [(-118.1, 34.2)]))

    def test_no_center_is_not_tested(self):
        p = from_row(house(Roll_ImpValue=0, CENTER_LON=None, CENTER_LAT=None), RATES, StubPerimeters())
        self.assertNotIn("burned", p.props)

    def test_standing_house_inside_is_not_burned(self):
        p = from_row(house(), RATES, StubPerimeters())
        self.assertEqual(p.props["kind"], "h")
        self.assertNotIn("burned", p.props)

    def test_never_a_comp(self):
        lots = [self.burned_house(AIN=str(i), Roll_LandBaseYear=str(LA.recent_sale_from)) for i in range(20)]
        est = parcels.MarketEstimator(lots, LA)
        self.assertEqual(est.count, 0)

    def test_burned_is_a_tile_prop(self):
        self.assertIn("burned", parcels.TILE_PROPS)


def sale(i, ppsf=500.0, sqft=1000):
    center = (-118.2 + (i % 5) * 0.0005, 34.1 + (i // 5) * 0.0005)
    return SimpleNamespace(sale_ppsf=ppsf, center=center, props={"sqft": sqft})


def subject(by, sale_ppsf=None, assessed=300_000, tv=300_000):
    props = {"kind": "h", "by": by, "tax": 3000, "tv": tv, "sqft": 1000}
    return SimpleNamespace(props=props, center=(-118.199, 34.1005), rate=0.01, sale_ppsf=sale_ppsf,
                           assessed=assessed, comp_sqft=None, comp_count=None)


class Market(unittest.TestCase):
    def setUp(self):
        self.est = parcels.MarketEstimator([sale(i) for i in range(15)], LA)

    def test_counts_sales(self):
        self.assertEqual(self.est.count, 15)

    def test_old_base_year(self):
        p = subject(1980)
        self.est.apply(p)
        self.assertEqual(p.props["mkt"], 500000)
        self.assertEqual(p.props["mktTax"], 5000)
        self.assertEqual(p.props["gap"], 2000)
        self.assertEqual(p.props["share"], 60)  # round(100 * 3000 / 5000)

    def test_exemption_carries_to_new_buyer(self):
        p = subject(1980, tv=300_000 - 7_000)
        self.est.apply(p)
        self.assertEqual(p.props["mkt"], 500000)
        self.assertEqual(p.props["mktTax"], round((500_000 - 7_000) * 0.01))
        self.assertEqual(p.props["gap"], 1930)

    def test_deduction_above_estimate(self):
        p = subject(1980, assessed=900_000, tv=100_000)
        self.est.apply(p)
        self.assertEqual(p.props["mktTax"], 0)
        self.assertNotIn("share", p.props)

    def test_recent_sale_worth_is_assessed(self):
        p = subject(LA.recent_sale_from, sale_ppsf=607.4, assessed=607_400, tv=600_400)
        p.props["tax"] = 6004
        self.est.apply(p)
        self.assertEqual(p.props["mkt"], 607000)
        self.assertEqual(p.props["mktTax"], 6004)
        self.assertEqual(p.props["gap"], 0)
        self.assertEqual(p.props["share"], 100)

    def test_share_rounds(self):
        p = subject(1980)
        p.props["tax"] = 1234
        self.est.apply(p)
        self.assertEqual(p.props["share"], round(100 * 1234 / 5000))

    def test_recent_base_year_has_no_gap(self):
        p = subject(LA.recent_sale_from, sale_ppsf=300)
        self.est.apply(p)
        self.assertEqual(p.props["gap"], 0)
        self.assertEqual(p.props["mktTax"], 3000)
        self.assertEqual(p.props["share"], 100)

    def test_no_center_no_share(self):
        no_center = subject(1980)
        no_center.center = None
        self.est.apply(no_center)
        for key in parcels.ESTIMATE_KEYS:
            self.assertNotIn(key, no_center.props)

    def test_comp_sqft_recorded(self):
        p = subject(1980)
        self.est.apply(p)
        self.assertEqual(p.comp_sqft, 1000)
        self.assertEqual(p.comp_count, 15)

    def test_few_sales_counted_and_estimated(self):
        # apply records how many sales priced it; quality.flag decides whether that is enough.
        est = parcels.MarketEstimator([sale(i) for i in range(4)], LA)
        p = subject(1980)
        est.apply(p)
        self.assertEqual(p.comp_count, 4)
        self.assertEqual(p.props["mkt"], 500000)

    def test_no_sale_in_reach_counts_zero(self):
        p = subject(1980)
        p.center = (-118.0, 34.3)  # about 27 km from every sale
        self.est.apply(p)
        self.assertEqual(p.comp_count, 0)
        self.assertNotIn("mkt", p.props)

    def test_sales_past_the_reach_left_out(self):
        near = [sale(i) for i in range(5)]
        # 0.025 degrees east at 34.1°: about 2.3 km, past COMPS_REACH_KM.
        far = [SimpleNamespace(sale_ppsf=5000.0, center=(-118.175 + i * 0.0001, 34.1), props={"sqft": 1000})
               for i in range(10)]
        est = parcels.MarketEstimator(near + far, LA)
        p = subject(1980)
        p.center = (-118.199, 34.1)
        est.apply(p)
        self.assertEqual((p.comp_count, p.props["mkt"]), (5, 500000))

    def test_no_non_market_among_alike_sales(self):
        self.assertEqual(self.est.non_market, 0)

    def test_skips_non_houses(self):
        p = subject(1980)
        p.props["kind"] = "a"
        self.est.apply(p)
        self.assertNotIn("mkt", p.props)


class NonMarket(unittest.TestCase):
    """A 2024+ base year far below its nearest sales (a base-value or family transfer) is no comp."""

    def test_non_market_sale_dropped(self):
        low = sale(15, ppsf=100.0)
        est = parcels.MarketEstimator([sale(i) for i in range(15)] + [low], LA)
        self.assertEqual(est.count, 15)
        self.assertEqual(est.non_market, 1)
        self.assertIsNone(low.sale_ppsf)
        # It is estimated like any other house, from the kept sales.
        p = subject(LA.recent_sale_from + 1, sale_ppsf=low.sale_ppsf)
        est.apply(p)
        self.assertEqual(p.props["mkt"], 500000)
        self.assertGreater(p.props["gap"], 0)
        # Its neighbors are priced from the kept sales only.
        beside = subject(1980)
        beside.center = low.center
        est.apply(beside)
        self.assertEqual(beside.props["mkt"], 500000)

    def test_sparse_sale_judged_against_its_neighbors(self):
        # Six neighbors, fewer than COMPS_K but at least COMPS_MIN: still tested.
        low = sale(6, ppsf=100.0)
        est = parcels.MarketEstimator([sale(i) for i in range(6)] + [low], LA)
        self.assertEqual((est.count, est.non_market), (6, 1))

    def test_homeowner_below_the_hox_share_dropped(self):
        cfg = dataclasses.replace(LA, non_market_share=0.4, non_market_hox_share=0.6)
        owner, buyer = sale(15, ppsf=250.0), sale(16, ppsf=250.0)  # each 0.5 of its neighbors
        owner.props["hox"] = 1
        est = parcels.MarketEstimator([sale(i) for i in range(15)] + [owner, buyer], cfg)
        self.assertEqual(est.non_market, 1)
        self.assertIsNone(owner.sale_ppsf)
        self.assertEqual(buyer.sale_ppsf, 250.0)

    def test_hox_share_off_at_zero(self):
        owner = sale(15, ppsf=150.0)
        owner.props["hox"] = 1
        est = parcels.MarketEstimator([sale(i) for i in range(15)] + [owner], ONE_PART)
        self.assertEqual(est.non_market, 0)

    def test_too_few_neighbors_kept(self):
        low = sale(3, ppsf=100.0)
        est = parcels.MarketEstimator([sale(i) for i in range(3)] + [low], LA)
        self.assertEqual((est.count, est.non_market), (4, 0))
        self.assertEqual(low.sale_ppsf, 100.0)

    def test_low_market_sale_kept(self):
        low = sale(15, ppsf=130.0)  # 0.26 of its neighbors
        est = parcels.MarketEstimator([sale(i) for i in range(15)] + [low], ONE_PART)
        self.assertEqual(est.count, 16)
        self.assertEqual(est.non_market, 0)
        self.assertEqual(low.sale_ppsf, 130.0)

    def test_judged_against_every_candidate(self):
        # Two low sales among many: each is judged against all others, whatever the order.
        sales = [sale(i, ppsf=100.0) if i in (3, 11) else sale(i) for i in range(20)]
        for order in (sales, sales[::-1]):
            fresh = [sale(i, ppsf=s.sale_ppsf) for i, s in enumerate(order)]
            est = parcels.MarketEstimator(fresh, LA)
            self.assertEqual((est.count, est.non_market), (18, 2))


if __name__ == "__main__":
    unittest.main()
