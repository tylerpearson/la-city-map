"""San Bernardino County: roll year, sources and the region's settings (counties.base.CountyConfig).

Every source is free and public. The Assessor's files and the county's GIS layers carry a
no-warranty, no-liability disclaimer and no license terms; the Assessor withholds names and
addresses from its own files (Gov Code 7928.205). Credit: "San Bernardino County Assessor-Recorder-
County Clerk; San Bernardino County GIS; Auditor-Controller/Treasurer/Tax Collector".
"""
from counties import ID_BASE
from counties.base import CensusSource, CountyConfig

ROLL_YEAR = 2026
# The newest tax rates by tax rate area are the Auditor-Controller/Treasurer/Tax Collector's for
# FY2025-26 (ROLL_YEAR 2025 in its layer). No FY2026-27 table or rate book was posted by
# 2026-12-04, so the 2026 roll's values are taxed at last year's rates, and the region says so.
FISCAL_YEAR = "2025-26"
RATES_ROLL_YEAR = 2025

RAW = "data/raw/sb"

# ---------- sources (fetch.py --county sb --only <target>) ----------

ASSESSOR = "https://arc.sbcounty.gov/wp-content/uploads/sites/70/arcforms"

# roll: the Assessor's annual secured roll, roll year 2026 (NPP891 "Public Parcel Roll File", July
# 2026), from https://arc.sbcounty.gov/property-information/. Tilde-delimited, one header row; 800,443
# secured and 74,177 tax-exempt records. The fetch keeps ROLL_FIELDS only (no owner or mailing fields).
ROLL_URL = f"{ASSESSOR}/npp.cdrom_.publicuc.sec_.a.zip"
ROLL_LAYOUT_URL = f"{ASSESSOR}/NPP891-SecuredPublicRollWLegal.pdf"
ROLL_ZIP = f"{RAW}/zips/roll-2026.zip"
ROLL_CSV = f"{RAW}/roll-2026.csv.gz"
ROLL_ROWS = 874_620
ROLL_FIELDS = (
    "PAR BOOK", "PAR PAGE", "PAR LINE", "PAR TYPE", "PAR SEQ", "ROLL YEAR", "ROLL TYPE", "TAX STAT",
    "USE CODE", "TRA", "VAL BASE YR", "LAND VALUE", "IMPR VALUE", "IMPR PEN", "PER PRO VAL", "PER PRO PEN",
    "EX1 TYPE", "EX1 AMT", "EX2 TYPE", "EX2 AMT", "HOX AMT",
)

# characteristics: the Assessor's Property Characteristics file (NP450, 17 June 2026). One row per
# building record (SFRS-SEQ, OTHR-SEQ), several for some parcels. The fetch keeps CHAR_FIELDS only.
CHAR_URL = f"{ASSESSOR}/PIMSPropertyCharacteristics_20260617_7928_205.zip"
CHAR_LAYOUT_URL = f"{ASSESSOR}/Characteristic_Layout_Info_WithGovtCode.pdf"
CHAR_ZIP = f"{RAW}/zips/characteristics-2026.zip"
CHAR_CSV = f"{RAW}/characteristics-2026.csv.gz"
CHAR_ROWS = 914_759
CHAR_FIELDS = (
    "PARCEL-NBR", "USE-CODE", "OWNR-VAL-YR", "SFRS-SEQ", "SFRS-SIZE", "SFRS-CONST-YEAR", "SFRS-EFF-YEAR",
    "SFRS-NBR-BATH", "SFRS-NBR-BDRM", "OTHR-SEQ", "OTHR-NBR-UNITS", "OTHR-CONST-YEAR", "OTHR-EFF-YEAR",
)

# parcels: the county's "Parcels with Property Addresses" layer (ArcGIS item
# d0b9da2bfac9435992104be4069a182f, San Bernardino County, public): one polygon per 9-digit APN
# (a few APNs have several pieces), with the situs address the Assessor's own files leave blank.
# The county's open-data layer "Parcels with Redacted Owner Name" (9ca3e6b812d1473fb42eafd412a16139)
# has the same polygons but no addresses.
PARCELS_URL = ("https://services.arcgis.com/aA3snZwJfFkVyDuP/arcgis/rest/services/"
               "Internal_SB_County_Parcels_ForPublicView/FeatureServer/0")
PARCEL_FIELDS = ("APN", "SITUS_NBR", "SITUS_PREDIR", "SITUS_NAME", "SITUS_TYPE", "SITUS_CITY", "SITUS_ZIP")
PARCELS_FILE = f"{RAW}/parcels.ndjson.gz"

# rates: the Auditor-Controller/Treasurer/Tax Collector's "GIS Property Tax Dashboards" layer 2025_TRA
# (ArcGIS org atcsbc): table 2 has each tax rate area's total rate in percent (TAX_RATE, the rate
# book's "All Rates"), table 1 each area's levies by agency. A bond named "(Land Only)" (Mojave Water
# Agency, 0.1125%) is levied on land alone. Checked against the FY2025-26 Tax Rate Book ("Code Area
# Tax Rates 2025-2026", https://downloads.ctfassets.net/wrl7z79vuuk1/3jjPtwSNSeRzsObPJySmgq/
# 4d41f949f1bf79c030c00ad06b45fbff/FY2025-26_Tax_Rate_Book_-_Print_Proof_v2_ADS.pdf).
RATES_URL = "https://services6.arcgis.com/YNLmFMSyAk1IznTd/arcgis/rest/services/2025_TRA/FeatureServer"
RATES_TOTAL_TABLE = 2
RATES_AGENCY_TABLE = 1
LAND_ONLY = "(Land Only)"
RATES_FILE = f"{RAW}/rates-2025.json"

# values: the value base year and assessed land and improvements of every APN, from two layers of the
# county's parcel GIS. base_year.py reads them to tell a base year set by a sale at market from one
# the Assessor moved without reassessing (an excluded transfer: the value kept its old trend) and
# from a 2025 sale whose new value was enrolled after the roll was cut. Each layer's BASE_YEAR is
# the roll's VAL BASE YR - 1 (ROLL_BASE_YEAR_LAG).
#   prior: "SBC Historic Parcels 07/06/2020" (ArcGIS item 0e5f0cb3966b413d9a18623d92c63973), the
#          county's parcel layer as of July 2020. Its values are PRIOR_ROLL's: the ratio of 2026 roll
#          value to the layer's for houses whose base year did not change peaks at 1.1378 (1.01036 x
#          1.02^6), the factors of rolls 2020 through 2026, within $6 for 252k of 316k houses.
#   live:  the parcels layer above (PARCELS_URL), edited daily; the fetch records its last edit.
VALUE_FIELDS = ("APN", "BASE_YEAR", "LAND_VALUE", "IMPR_VALUE")
PRIOR_URL = ("https://services.arcgis.com/aA3snZwJfFkVyDuP/arcgis/rest/services/"
             "SBC_Parcels_07_06_2020/FeatureServer/0")
PRIOR_FILE = f"{RAW}/values-2020-07-06.json.gz"
PRIOR_ROLL = 2019  # the roll the prior layer's values are on
LIVE_FILE = f"{RAW}/values-live.json.gz"

# areas: the county's "Cities and Communities" layer (ArcGIS item 5ab6375cea9a4f799d53699b73bc6358,
# current as of July 2026): 24 incorporated cities and towns, 108 unincorporated communities.
AREAS_URL = ("https://services.arcgis.com/aA3snZwJfFkVyDuP/arcgis/rest/services/"
             "Cities_and_Communities/FeatureServer/0")
AREAS_FILE = f"{RAW}/areas/cities-communities.geojson"

# ---------- roll ----------

# VAL BASE YR is the first 1 January roll that carries a value, a year after the value was set: the
# county's own GIS BaseYear (OWNR-VAL-YR) is VAL BASE YR - 1, a house built in 2020 reads 2021, and the
# Prop 13 base roll shows as 1976 (8.7k houses, against 1.8k at 1977). adapter.base_year subtracts it.
ROLL_BASE_YEAR_LAG = 1

TAXABLE_STATUS = "1"  # TAX STAT 1: assessed by the county (2 exempt, 3 assessed by the SBE, 4 common area)
PARCEL_TYPE = "0"     # the parcel itself; other types (6 manufactured home in a park, T timeshare, W, Z, 7...)
                      # are interests on the type-0 parcel's land, which keeps the polygon

# USE CODE (characteristics layout, Appendix B) -> counties.base.RollRecord.use_group. Counts are
# 2026 roll rows. Anything not listed (vacant 0000, public 04xx, agriculture 07xx, common areas 09xx,
# timeshares 0533, manufactured homes in parks 0522, a residence on commercially zoned land 0514, 3.4k) is
# "other": 0514 is counted neither as a house nor as a business.
USE_GROUPS = {
    **{code: "sfr" for code in (
        "0510",  # SFR, 476k
        "0511",  # recreational cabin, 4.5k
        "0513",  # parsonage
        "0520",  # manufactured home on fee land, 3.9k
        "0525",  # manufactured home in a manufactured-home subdivision, 1.8k
        "0526",  # manufactured home on a permanent foundation, 6.7k
        "0532",  # PUD de minimis, 11k (mostly detached houses in a tract with an HOA)
        "0534",  # attached SFR (common wall), 1k
        "0535",  # zero lot line SFR
    )},
    "0530": "condo",  # 31.6k
    "0531": "condo",  # PUD, 22.6k (town houses and some detached houses)
    "0536": "condo",  # detached condo, 4.9k, mostly new tracts; not in the 2018 code list, named by the
                      # county's parcel layer. Left out of the houses like the other condos.
    **{code: "res_income" for code in (
        "0600", "0601", "0602", "0603", "0604", "0605",  # two to four houses, duplex, triplex, quad
        "0610", "0611", "0612", "0613", "0620", "0621", "0622", "0623",  # 5+ units
        "0630", "0631", "0650",  # condos used as apartments, assisted apartments, manufactured-home park
    )},
}
CI_PREFIXES = ("01", "02", "03")  # industrial, office, commercial

# Single-family houses that can be compared side by side: SFR, PUD de minimis (a house on its own lot
# in a tract with little common area: median lot 5,445 sq ft) and zero lot line SFR. Condos, PUDs
# (median lot 4,037 sq ft, a third under 3,500), attached SFRs and manufactured homes are left out.
HOUSE_CODES = {"0510", "0532", "0535"}

# Assessment base-year buckets, oldest first. 1975 means "1975 or earlier" (Prop 13's base roll).
BUCKETS = (
    ("≤1975", 0, 1975), ("1976–79", 1976, 1979), ("1980s", 1980, 1989), ("1990s", 1990, 1999),
    ("2000s", 2000, 2009), ("2010s", 2010, 2019), ("2020s", 2020, 9999),
)

COUNTY = CountyConfig(
    id="sb",
    name="San Bernardino County",
    roll_year=ROLL_YEAR,
    fiscal_year=FISCAL_YEAR,
    recent_sale_from=2024,
    pre_year=1990,
    year_floor=1975,
    base_year_estimated=False,
    latitude=34.1,
    id_base=ID_BASE["sb"],
    buckets=BUCKETS,
    # Measured on the 2026 roll (validate.py "nonMarket"), among the recent base years that are a round
    # price (base_year.py): 33,038 sales judged against their neighbors fall off smoothly below 0.5,
    # with no second hump; the emptiest 0.05 bin from 0.1 to 0.5 is 0.15 (7 sales). Holders of the
    # homeowner's exemption are no likelier to sit low (0.5% under 0.5, against 1.1% of the rest), so
    # the second test stays off.
    non_market_share=0.15,
    non_market_hox_share=0.0,
    census=CensusSource(state="06", county="071",
                        acs_cache=f"{RAW}/census/acs_tracts_v2.json",
                        tiger_cache=f"{RAW}/census/tiger_tracts.geojson"),
    min_parcels=780_000,  # the 2026 build draws 837,988
    # APN 0123-456-78; with its type and sequence, 0123-456-78-0-000
    pid_shape=r"[0-9]{4}-?[0-9]{3}-?[0-9]{2}(?:-?[0-9]-?[0-9]{3})?",
)
