"""Sonoma County: roll year, sources and the region's settings (counties.base.CountyConfig).

Every source is the County of Sonoma's. The parcel layer is licensed under Creative Commons
Attribution-ShareAlike 3.0 United States (CC BY-SA 3.0 US,
https://creativecommons.org/licenses/by-sa/3.0/us/legalcode), per its Use Limitations (the parcel
archive's metadata.xml): credit "County of Sonoma" with a license notice, a disclaimer notice, a
link and a note of changes, and Share Alike, so data derived from it (the Sonoma tiles, block
files and search) are published under the same license.
"""
from counties import ID_BASE
from counties.base import CensusSource, CountyConfig

ROLL_YEAR = 2026
FISCAL_YEAR = "2026-27"

RAW = "data/raw/son"
CREDIT = "County of Sonoma"

# ---------- sources (fetch.py --county son --only <target>) ----------

# parcels: the County's public parcel layer (Clerk-Recorder-Assessor data, ISD-GIS steward): polygons
# and the 2026 roll in one layer, one row per polygon. Archived whole by arcgis.snapshot().
GIS = "https://socogis.sonomacounty.ca.gov/map/rest/services"
PARCELS_URL = f"{GIS}/CRAPublic/ParcelsPublic/FeatureServer/0"
PARCELS_DIR = f"{RAW}/parcels"
PARCELS_EDIT_FIELDS = ("last_edited_date", "MegabyteUpdated")

# zips: the County's ZIP code areas (one polygon per ZIP and county side), which give each parcel
# its ZIP: the parcel layer has none.
ZIPS_URL = f"{GIS}/BASEPublic/Zipcodes/FeatureServer/0"
ZIPS_DIR = f"{RAW}/zips"

# rates: the Auditor-Controller-Treasurer-Tax Collector's "Multi-Year Tax Rates" book. Its "Tax Year:
# 2026" is the FY2026-27 bill (report run 2026-09-15), the rates on the 2026 roll's bills.
ACTTC = ("https://sonomacounty.gov/Main%20County%20Site/Administrative%20Support%20%26%20Fiscal%20Services/"
         "ACTTC/Documents/Property%20Tax%20Accounting")
RATES_URL = f"{ACTTC}/Multi-Year%20Tax%20Rates/Multi%20Year%20Tax%20Rates%20FY%202026-2027.pdf"
RATES_FILE = f"{RAW}/rates/multi-year-tax-rates-2026-27.pdf"
RATES_TAX_YEAR = 2026
RATES_FISCAL_YEAR = "2026-27"
ONE_PERCENT = 0.01  # an area the book lacks (none on this roll) pays at least the 1% levy

# ---------- the roll ----------

# BOE inflation factors keyed by roll (lien) year: Letter to Assessors No. 2026/002 (2026-01-13),
# "Final inflation factors for current and prior years", https://www.boe.ca.gov/proptaxes/pdf/lta26002.pdf
# (roll Y is the letter's fiscal year Y-(Y+1)). The same table as counties/sf/config.py INFLATION,
# back to 1976 for sales from 1988.
INFLATION = {
    1976: 1.02, 1977: 1.02, 1978: 1.02, 1979: 1.02, 1980: 1.02, 1981: 1.02, 1982: 1.02, 1983: 1.01,
    1984: 1.02, 1985: 1.02, 1986: 1.02, 1987: 1.02, 1988: 1.02, 1989: 1.02, 1990: 1.02, 1991: 1.02,
    1992: 1.02, 1993: 1.02, 1994: 1.02, 1995: 1.0119, 1996: 1.0111, 1997: 1.02, 1998: 1.02,
    1999: 1.01853, 2000: 1.02, 2001: 1.02, 2002: 1.02, 2003: 1.02, 2004: 1.01867, 2005: 1.02,
    2006: 1.02, 2007: 1.02, 2008: 1.02, 2009: 1.02, 2010: 0.99763, 2011: 1.00753, 2012: 1.02,
    2013: 1.02, 2014: 1.00454, 2015: 1.01998, 2016: 1.01525, 2017: 1.02, 2018: 1.02, 2019: 1.02,
    2020: 1.02, 2021: 1.01036, 2022: 1.02, 2023: 1.02, 2024: 1.02, 2025: 1.02, 2026: 1.02,
}

# ---------- use ----------

# Single-family houses that can be compared side by side (UseCode, under UseCodeType "Residential"):
# a single family dwelling (94,659 on the roll), a detached house in a PUD (3,923) and a rural
# residence with one house (18,031; median lot 1.9 acres). Left out: condos, attached units and duets,
# a house with a granny unit or a second house, manufactured homes, non-conforming and secondary-use
# dwellings, and enforceably restricted (below-market) dwellings.
HOUSE_CODES = frozenset({"0010", "0017", "0051"})

# (UseCodeType, UseCode) -> counties.base.RollRecord.use_group. Residential and MultiFamily codes are
# listed; Commercial codes from 0000 to 0399 (hotels and motels, offices, stores, restaurants,
# industry) are "ci"; everything else (vacant land, common areas, agriculture, clubs, churches,
# utilities, public land) is "other". UseCode 0011 is a condo under Residential and a vacant lot
# zoned for apartments under MultiFamily.
SFR = ("0010", "0013", "0014", "0016", "0017", "0019", "0051", "0056")
CONDO = ("0011", "0015", "0018", "0094", "0096", "0122")  # condo, attached unit, duet, manufactured
                                                          # home condo lots, live/work unit
RES_INCOME = ("0021", "0022", "0023", "0052", "0057")      # duplex, two houses, a house with a
                                                          # granny unit (also rural)
MULTI_FAMILY = ("0031", "0032", "0034", "0035", "0041", "0042", "0043", "0044", "0045", "0046", "0047", "0049")
USE_GROUPS = {
    **{("Residential", c): "sfr" for c in SFR},
    **{("Residential", c): "condo" for c in CONDO},
    **{("Residential", c): "res_income" for c in RES_INCOME},
    **{("MultiFamily", c): "res_income" for c in MULTI_FAMILY},
}
CI_CODES = ("00", "01", "02", "03")  # the first two digits of a Commercial UseCode that is "ci"

# TaxabilityFull codes whose parcels are exempt: public (federal, state, county, city), restricted
# non-taxable and non-taxable timber preserve land, and zero-value property. Not 072 "value to other
# APNs" (2,221 parcels, mostly PUD common areas and private streets): its value is taxed on the
# parcels that share it, so it is drawn as taxable with no tax of its own, not as exempt.
NON_TAXABLE = frozenset({"002", "003", "013", "023", "033", "053", "603"})

# ---------- areas ----------

# The nine incorporated cities. A parcel's place is its situs community (SitusFormatted2, "GUERNEVILLE*
# CA"; the asterisk marks the unincorporated county); an unincorporated parcel whose community is a
# city's name is "Near" that city, as on LA's map.
CITIES = ("Santa Rosa", "Petaluma", "Rohnert Park", "Windsor", "Healdsburg", "Sonoma", "Cloverdale",
          "Sebastopol", "Cotati")
NO_PLACE = frozenset({"", "Unincorp County", "Mh Unincorp County", "Unknown"})  # name no place
SPELLING = {"The Sea Ranch": "Sea Ranch"}  # POCity's name for the situs community "SEA RANCH"
# Places across the county line that Sonoma parcels near it take as their situs community (Franz
# Valley and Knights Valley mail to Calistoga): "Near Calistoga", never the Napa County city itself.
OUT_OF_COUNTY = frozenset({"Calistoga", "Napa", "Middletown"})

# Assessment base-year buckets, oldest first. 1988 means "1988 or earlier" (the first year of the
# layer's sales; base_year.FLOOR).
BUCKETS = (
    ("≤1988", 0, 1988), ("1989–99", 1989, 1999), ("2000s", 2000, 2009), ("2010s", 2010, 2019),
    ("2020s", 2020, 9999),
)

COUNTY = CountyConfig(
    id="son",
    name="Sonoma County",
    roll_year=ROLL_YEAR,
    fiscal_year=FISCAL_YEAR,
    recent_sale_from=2024,
    # "Before 1990" is the long-held tax, as in LA; "1988 or earlier" and 1989 count.
    pre_year=1990,
    year_floor=1988,
    base_year_estimated=True,
    latitude=38.45,
    id_base=ID_BASE["son"],
    buckets=BUCKETS,
    # A 2024+ base year under this share of the median $/sq ft of its COMPS_K nearest sales wasn't
    # set by a sale at market. See validation.json "nonMarket" for Sonoma's histogram of that ratio.
    non_market_share=0.25,
    census=CensusSource(state="06", county="097",
                        acs_cache=f"{RAW}/census/acs_tracts_v2.json",
                        tiger_cache=f"{RAW}/census/tiger_tracts.geojson"),
    min_parcels=170_000,  # the 2026 build draws 187,057
)
