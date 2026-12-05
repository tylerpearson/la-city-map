"""Contra Costa County: roll year, sources and the region's settings (counties.base.CountyConfig).

Values, use codes, exemptions, living areas, tax rate areas and latest deed dates all come from one
public layer on the county's ArcGIS server, which snapshot.py keeps whole. The county's terms are an
as-is disclaimer (gis.cccounty.us/Downloads/Assessor/Data Disclaimer.pdf); no open license is stated.
"""
from counties import ID_BASE
from counties.base import CensusSource, CountyConfig

RAW = "data/raw/cc"

# The layer has no roll-year field. Its secured taxable value after exemptions ($293.0B: land,
# improvements and personal property less XMP_AMT1/2, leaving out government-owned and State
# Board-assessed parcels, NOT_TAXABLE) is 97.4% of the Assessor's 2026-27 total ($300.8B, which adds
# the unsecured roll; 2025-26: $290.7B with it), and sales carry the 2026-27 roll's factors
# (deeds.py): one from July to December 2025 is on it at its price, one from January to June 2025
# at 1.02 times it. So it is the 2026-27 roll (lien date 1 January 2026). Deeds recorded after the
# lien date mostly still carry the previous owner's value (validation.json "afterLien"): about one
# in eight shows its price.
ROLL_YEAR = 2026
FISCAL_YEAR = "2026-27"

# ---------- sources (fetch.py --county cc --only <target>) ----------

# snapshot: the Assessor's public parcel layer, every field and row with geometry (snapshot.py).
# The county says the layer "Will be replaced with a parcel layer tied to the main table with fields
# hidden". 387,980 rows on 2026-12-04, 387,620 parcel numbers: a parcel in several parts has one
# row per part, each with the same fields.
LAYER_URL = "https://gis.cccounty.us/arcgis/rest/services/CCMAP/Assessment_Parcels_ArcPro/MapServer/0"
SNAPSHOT_DIR = f"{RAW}/snapshot"

# rates: the Auditor-Controller's "Detail of Tax Rates 2024-2025" (October 2024, 513 pages), the
# total rate of every tax rate area. contracosta.ca.gov answers scripts and headless browsers with a
# Cloudflare block, and the Internet Archive holds no 2025-26 or 2026-27 edition (searched
# 2026-12-04: the Publications page's last capture is 2025-06-09, and no tax document among
# DocumentCenter ids 87000-93999), so the archived 2024-25 book is the newest one that can be read.
RATES_FISCAL_YEAR = "2024-25"
RATES_SOURCE = "https://www.contracosta.ca.gov/DocumentCenter/View/84988/Detail-of-Tax-Rates-2024-2025-PDF"
RATES_URL = f"https://web.archive.org/web/20250312003218id_/{RATES_SOURCE}"
RATES_PDF = f"{RAW}/tra/detail-of-tax-rates-2024-25.pdf"
RATES_TRAS = 1_112  # areas in the book's "Tax rates by tax rate area" table (its detail confirms 1,100)

# The book brought forward to the roll's fiscal year (tra.revise). Bonds its district schedule shows
# maturing in 2025-26 come off the areas whose detail carries them: {detail line: schedule name}. A
# book with another bond maturing before the roll's year stops the stage (tra.matured).
RATE_DROPS = {
    "ACALANES BOND 2002": "Acalanes Union 2002",   # 0.0022
    "CITY OF LAFAYETTE": "Lafayette, City of",     # 0.0040
}
# Bonds voters approved in November 2024, after the book, first levied in 2025-26: each goes on the
# areas whose detail carries its district's newest bond line, at the ballot's estimate (a levied
# rate depends on what is issued, so these are estimates, not the Auditor's rates). Byron Union's
# Measure R (55.3% yes) states no rate and is left out.
RATE_ADDS = (
    {"name": "Martinez Unified Measure O (2024)", "line": "MTZ USD 2016 BOND", "rate": 0.0384,
     # "$90 million ... approximately $38.40 per $100,000 of assessed valuation"; 56.1% yes
     "source": "https://pastresults.contracostavote.gov/contests/view/2089"},
    {"name": "Pittsburg Unified Measure P (2024)", "line": "PITTSB UNIF BD2018", "rate": 0.0600,
     # "$140 million ... averaging $60 per $100,000 assessed value"; 71.6% yes
     "source": "https://pastresults.contracostavote.gov/contests/view/2104"},
)

# areas: the county's City Limits (19 cities) and the Census Bureau's Census Designated Places
# (TIGERweb, 1 Jan 2026 vintage) for the unincorporated communities, GeoJSON in EPSG:4326.
CITIES_URL = "https://gis.cccounty.us/arcgis/rest/services/AUTHORATIVE/BASE_DATA_DCD_ArcPro/MapServer/3"
CITIES_FILE = f"{RAW}/areas/cities.geojson"
CITIES_COUNT = 19
CDP_URL = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/Places_CouSub_ConCity_SubMCD/MapServer/5"
CDP_FILE = f"{RAW}/areas/cdps.geojson"
CDP_BBOX = "-122.44,37.71,-121.53,38.11"  # the county's extent; CDPs across the line hold no parcels

# ---------- use ----------

# USE_CODE -> counties.base.RollRecord.use_group (the layer's Description; rows on 2026-12-04).
# Anything not listed (vacant, rural and farm land, government, schools, churches, common areas,
# private roads, State Board-assessed, no code) is "other".
USE_GROUPS = {
    11: "sfr",   # Single Family, 1 residence on 1 site (222,806)
    12: "sfr",   # Single Family, 1 residence on 2 or more sites (975)
    13: "sfr",   # Single Family, 2 or more residences (2,829)
    14: "sfr",   # Single Family on other than single family land (8,504)
    19: "sfr",   # Single Family detached with major common area, cluster homes (45,544)
    16: "condo",  # Townhouses, attached PUDs, duets (21,877)
    29: "condo",  # Condominiums and cooperatives, commercial condos included (35,606)
    88: "condo",  # Manufactured homes, floating homes (2,097)
    **{code: "res_income" for code in range(21, 29)},  # duplex (21) .. apartments of 60+ units (28)
    **{code: "ci" for code in (31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47,
                               48, 49, 51, 52, 53, 54, 55, 56)},  # stores .. light/heavy industry
}
UNITS = {21: 2, 22: 3, 23: 4}  # the layer has no unit count; these codes name one

# Single-family houses that can be compared side by side: one detached house on its lot or lots,
# with or without an HOA's common area. Leaves out 13 (two or more houses), townhouses, condos,
# manufactured homes and 61 ("Rural, residential improved, 1 acre up to 10 acres", 1,259 parcels):
# a house on acreage, whose land is valued as rural land rather than a house lot, like LA's filter,
# which keeps its single-family residence codes (0100, 0101) only.
HOUSE_CODES = frozenset({11, 12, 14, 19})
# Condos and townhouses: their value level is measured against each other (base_year.py).
CONDO_CODES = frozenset({16, 29})

HOX = "HO"  # XMP_CODE1: the homeowner's exemption ($7,000; less for a part year or a part interest)
NOT_TAXABLE = frozenset({79, 83})  # government-owned; State Board-assessed (not on the local roll)

# Assessment base-year buckets, oldest first; 1975 reads "1975 or earlier", as in LA.
BUCKETS = (
    ("≤1975", 0, 1975), ("1976–89", 1976, 1989), ("1990s", 1990, 1999), ("2000s", 2000, 2009),
    ("2010s", 2010, 2019), ("2020s", 2020, 9999),
)

COUNTY = CountyConfig(
    id="cc",
    name="Contra Costa County",
    roll_year=ROLL_YEAR,
    fiscal_year=FISCAL_YEAR,
    recent_sale_from=2024,
    pre_year=1990,
    year_floor=1975,
    base_year_estimated=True,
    latitude=37.92,
    # 800M (counties.ID_BASE): Contra Costa's 9-digit parcel numbers start with every digit but 6 and
    # 8, so its public ids (800,000,001 on) can't read as a real parcel number (validate.py "idsAsApns").
    id_base=ID_BASE["cc"],
    buckets=BUCKETS,
    # A 2024+ base year under a quarter of its comps' median $/sq ft wasn't set by a sale at market.
    # CC's recent base years are screened before this: only a deed whose value shows its price, or
    # new construction sold with its land, is a sale at market (base_year.market_reset), so the
    # homeowner's-exemption test (non_market_hox_share) stays off.
    # validate.py writes CC's histogram of the ratio ("nonMarket").
    non_market_share=0.25,
    census=CensusSource(state="06", county="013",
                        acs_cache=f"{RAW}/census/acs_tracts_v2.json",
                        tiger_cache=f"{RAW}/census/tiger_tracts.geojson"),
    min_parcels=350_000,  # the 2026 build draws 378,278
    pid_shape=r"[0-9]{3}-?[0-9]{3}-?[0-9]{3}",  # APN 123-456-789
)
