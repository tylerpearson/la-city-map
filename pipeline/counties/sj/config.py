"""San Joaquin County: roll year, sources and the region's settings (counties.base.CountyConfig).

Values, use codes, exemption codes, living areas and tax rate areas come from one public layer on the
county's ArcGIS Online organization, which snapshot.py keeps whole. The item is owned by Public
Works (accessInformation "San Joaquin County Department of Public Works") and the layer's
copyrightText credits the Assessor's Office: credit both. The item states no license (licenseInfo is
empty); the county's GIS terms page (sjmap.org/files/SjcGisAgreementP2.pdf) covers GIS products it
sells, as-is with an indemnity, and isn't clearly the terms for this free layer. The layer has no
sale, deed or base-year date: base_year.py estimates the year from the value alone.
"""
from counties import ID_BASE
from counties.base import CensusSource, CountyConfig

RAW = "data/raw/sj"

# VALUE_ROLL_YEAR is "2026" on every valued row: the 2026 roll (lien date 1 Jan 2026), billed in
# FY2026-27.
ROLL_YEAR = 2026
FISCAL_YEAR = "2026-27"

# ---------- sources (fetch.py --county sj --only <target>) ----------

ARCGIS = "https://services2.arcgis.com/GQhSReJEO6f7tsvy/ArcGIS/rest/services"

# parcels: the public Parcels layer, every field and row with geometry (snapshot.py). 253,737 rows
# on 2026-12-04, one per APN.
LAYER_URL = f"{ARCGIS}/Parcels/FeatureServer/0"
SNAPSHOT_DIR = f"{RAW}/snapshot"

# history: two older copies of the same layer's attributes that the county left published, the only
# other values on record (searched 2026-12-04: the organization's other parcel services hold only
# APNs and shapes; the Internet Archive's copies of sjmap.org/gisdata/Parcels.zip, 2015-2017 and
# 2025, carry shapes and APNs only). They are the validation's ground truth (validate.py): a parcel
# whose land value left its 2%/yr trend between the old roll and 2026 was reassessed in between.
#   2021: "CountyParcelsOnly" (edited 2021-09-01), 58,618 rows, the unincorporated county's parcels.
#   2022: "Encroachment_Permit_Parcels" (2022-07-13 values), 10,198 rows near county roads.
HISTORY = {
    2021: (f"{ARCGIS}/CountyParcels_Only/FeatureServer/0", f"{RAW}/history-2021"),
    2022: (f"{ARCGIS}/Encroachment_Permit_Parcels/FeatureServer/0", f"{RAW}/history-2022"),
}

# areas: the county's City Limits (8 cities, Mountain House since 2024) and the Census Bureau's
# Census Designated Places (TIGERweb, current vintage) for the unincorporated communities.
CITIES_URL = f"{ARCGIS}/City_Limits/FeatureServer/0"
CITIES_FILE = f"{RAW}/areas/cities.geojson"
CITIES_COUNT = 8
CDP_URL = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/Places_CouSub_ConCity_SubMCD/MapServer/5"
CDP_FILE = f"{RAW}/areas/cdps.geojson"
CDP_BBOX = "-121.59,37.48,-120.91,38.31"  # the county's extent

# rates: the Auditor-Controller's "Multi-Year Tax Rates", Tax Year 2026 (FY2026-27; printed
# 2026-09-16, 249 pages, 1,105 tax rate areas), linked from
# https://www.sjgov.org/department/aud/program-services/property-tax-assessed
RATES_URL = ("https://www.sjgov.org/docs/default-source/auditor-controller-documents/property-tax/"
             "assessed-values-and-tax-rates/2026-2027/2026-27-property-tax-rates.pdf?sfvrsn=b5c326a7_1")
RATES_PDF = f"{RAW}/tra/2026-27-property-tax-rates.pdf"
RATES_TAX_YEAR = 2026
RATES_FISCAL_YEAR = "2026-27"

# ---------- use ----------

# USECODE (the layer's DESCRIPTION; rows on 2026-12-04) -> counties.base.RollRecord.use_group.
# Anything not listed (vacant land, farms and ranches, government, schools, churches, common areas,
# State Board-assessed, mobile-home spaces) is "other".
USE_GROUPS = {
    "10": "sfr",   # single family dwelling (179,719)
    "13": "sfr",   # SFR with secondary residence sq ft (1,189)
    "14": "sfr",   # SFD with a secondary use, barber shop etc. (41)
    "15": "sfr",   # zero lot line residence (568)
    "16": "sfr",   # residential lot with a mobile home (423)
    "51": "sfr",   # rural residence, 1 residence (8,063)
    "56": "sfr",   # rural residence with a mobile home (93)
    "11": "condo",  # condominium unit (4,997)
    "12": "condo",  # planned unit residential development, median lot 2,936 sq ft (997)
    "17": "condo",  # single family with a common wall: duet, half-plex (1,418)
    "94": "condo",  # mobile home condominium lot (1)
    **{code: "res_income" for code in (
        "21", "22", "31", "32", "34", "35", "41", "42", "43", "44", "45", "46", "47", "48",
        "52", "59", "78", "90", "91", "92", "93")},  # duplexes .. 100+ units, rural 2+ residences,
                                                      # care homes, rooming houses, mobile home parks
    **{code: "ci" for code in (
        *(str(c) for c in range(110, 200)), *(str(c) for c in range(201, 300)),
        *(str(c) for c in range(310, 390)), "391", "392", "393",
        "60", "61", "62", "63", "64", "65", "68", "70", "71")},  # stores .. industry, motels, hotels
}
# Unit counts the codes name (the layer's NUMBER_UNITS is blank on every residential row).
UNITS = {"21": 2, "22": 2, "31": 3, "32": 3, "34": 4, "35": 4}

# Single-family houses that can be compared side by side: a single family dwelling on its own lot.
# Leaves out zero-lot-line, PUD and common-wall houses, a second residence, and rural residences on
# acreage (median lot 2 acres).
HOUSE_CODES = frozenset({"10"})

# EXEMPCODE: E01 is the homeowner's exemption ($7,000). No legend is published; E01 is on 83,532
# valued rows, and 83,532 x $7,000 = $584.7M against the Auditor's certified secured HOX of $595.1M
# (2026-27 Certified Values by Tax Base, tax code 00001; partial-year and unsecured HOX make up the
# rest). Every other code (E06 2,068, E08 308, E22 280 ...) is a non-homeowner exemption whose amount
# the layer doesn't give. E06 (1,886 single family dwellings) is unverified: if it were a homeowner's
# variant, E01 + E06 would land 0.7% over the certified HOX, against 1.76% under with E01 alone.
HOX = "E01"
HOX_AMOUNT = 7000

# MPTS_TAXABILITY_CODE of parcels on no local tax bill, by MPTS's taxability table (San Joaquin
# publishes none; El Dorado County, also on MPTS, publishes the same codes): 002 (744 rows, $7.1M),
# 003 (4,263, government-owned; $4.9M), 040 (1,303, State Board-assessed; $0 on this roll), 053
# (18, $0), 070 and 071 (1,197 common areas, $1.5M). 000 and 001 (business ownership) are taxable;
# 800/801 and 850/851 are Prop 8 (base_year.PROP8).
NOT_TAXABLE = frozenset({"002", "003", "040", "053", "070", "071"})

# Assessment base-year buckets, oldest first. 2008 reads "2008 or earlier" (base_year.FLOOR).
BUCKETS = (
    ("≤2008", 0, 2008), ("2009–13", 2009, 2013), ("2014–17", 2014, 2017), ("2018–20", 2018, 2020),
    ("2021–23", 2021, 2023), ("2024+", 2024, 9999),
)

COUNTY = CountyConfig(
    id="sj",
    name="San Joaquin County",
    roll_year=ROLL_YEAR,
    fiscal_year=FISCAL_YEAR,
    recent_sale_from=2024,
    # "2008 or earlier" is the long-held tax: by < 2009 is by == year_floor.
    pre_year=2009,
    year_floor=2008,
    base_year_estimated=True,
    latitude=37.95,
    id_base=ID_BASE["sj"],
    buckets=BUCKETS,
    # A 2024+ base year under 40% of its neighbours' median $/sq ft wasn't set by a sale at market.
    # San Joaquin's histogram of that ratio (validate.py, "nonMarket") falls smoothly to 0.4 and is
    # a flat tail of 1 to 6 sales per 0.05 below it (long-held houses whose small values walk back
    # round by chance, and transfers below market). Sales with the homeowner's exemption have the
    # same tail as those without (0.9% and 1.1% under 0.6), so there is no separate test for them.
    non_market_share=0.4,
    census=CensusSource(state="06", county="077",
                        acs_cache=f"{RAW}/census/acs_tracts_v2.json",
                        tiger_cache=f"{RAW}/census/tiger_tracts.geojson"),
    min_parcels=230_000,  # the 2026 build draws 252,579
    pid_shape=r"[0-9]{3}-?[0-9]{3}-?[0-9]{2}",  # APN 123-456-78
)
