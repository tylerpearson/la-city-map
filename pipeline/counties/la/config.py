"""LA County: roll year, sources and the county's settings (counties.base.CountyConfig)."""
from counties import ID_BASE
from counties.base import CensusSource, CountyConfig

ROLL_YEAR = 2026
FISCAL_YEAR = "2026-27"

# Auditor-Controller ad valorem rates by tax rate area for FISCAL_YEAR.
TRA_FILE = "data/raw/tra/x/TRA-2026-2027.csv"
DEFAULT_TRA = "00004"  # City of Los Angeles, used when a parcel's rate area is unknown
# Roll rows a build may give DEFAULT_TRA's rate because their rate area is not in TRA_FILE. 0: a new
# fiscal year's file must list every area on the roll. Raise it only for a year whose file lags new
# areas, knowing those parcels show the City of LA's rate.
UNKNOWN_TRA_MAX = 0

# Every parcel on the county roll; null-AIN rows are history duplicates.
ROLL_WHERE = "AIN IS NOT NULL"
SHAPE_WHERE = "1=1"

# Downloaded roll rows and shapes (counties/la/fetch.py).
STORE = "data/raw/county.sqlite"

# The Assessor portal's land reason codes (counties/la/reasons.py) for a base year no sale at market
# set: an older value carried to this house, or only the share transferred reassessed. These houses
# are not comps and not new buyers (RollRecord.market_reset); the portal's other codes are.
# On the 2026 roll, recent houses' $/sq ft over their neighbours' median: "T" (86,359) 1.03,
# "P" (7,003) 0.81, "3" (6,393) 0.43, "6" (278) 0.96; the ratio test alone dropped 5% of "P"
# and 55% of "3".
NON_MARKET_REASONS = {
    "3": "Propositions 3, 50, 60, 90, 110",  # a base-value transfer
    "P": "Partial Interest Transfer",
}

# Single-family houses that can be compared side by side. Other 01xx codes include
# condos (010C) and variants the Assessor hasn't documented publicly.
HOUSE_CODES = {"0100", "0101"}

# The roll's UseType, as the shared use groups (counties.base.RollRecord.use_group).
USE_GROUPS = {"SFR": "sfr", "CND": "condo", "R-I": "res_income", "C/I": "ci"}

# The January 2025 fires: CAL FIRE FRAP perimeters, by IRWIN incident id (fetch.py --county la --only fires).
# The id is stable across re-editions of the layer; fire names repeat across years.
FIRE_FILE = "data/raw/fire/perimeters-2025.geojson"
FIRES = {
    "{72660ADC-B5EF-4D96-A33F-B4EA3740A4E3}": "Eaton",
    "{A7EA5D21-F882-44B8-BF64-44AB11059DC1}": "Palisades",
}
# CAL FIRE damage inspections (DINS) of the same fires, by fire name: one point per structure.
# Not read by the build; tools/check_fire.py checks the burned-lot rule against it
# (fetch.py --county la --only dins).
DINS_FILE = "data/raw/fire/dins-2025.geojson"
DINS_LAYERS = {
    "Eaton": "DINS_2025_Eaton_Public_View",
    "Palisades": "DINS_2025_Palisades_Public_View",
}

# LA County Countywide Statistical Areas (CSA): city, LA/Long Beach community or unincorporated area
# (fetch.py --county la --only areas). counties/la/areas.py turns them into display names.
AREAS_FILE = "data/raw/areas/csa.geojson"

# Assessment base-year buckets, oldest first. 1975 means "1975 or earlier" (Prop 13 rolled
# every value back to the 1975 roll).
BUCKETS = (
    ("≤1975", 0, 1975), ("1976–79", 1976, 1979), ("1980s", 1980, 1989), ("1990s", 1990, 1999),
    ("2000s", 2000, 2009), ("2010s", 2010, 2019), ("2020s", 2020, 9999),
)

COUNTY = CountyConfig(
    id="la",
    name="LA County",
    roll_year=ROLL_YEAR,
    fiscal_year=FISCAL_YEAR,
    # Years are roll years, as the roll records them: a transfer recorded July to December
    # carries the next year. A parcel counts as a recent sale (its assessment ~= market value)
    # when its land base year is at least this recent: "tax set in 2024 or later", a transfer
    # recorded from July 2023 on.
    recent_sale_from=2024,
    # "Before 1990" is the site's long-held tax: a cell's `pre`, the rail's by-kind share and a
    # block's newcomer premium all count held years (parcels.held_year) before this one.
    pre_year=1990,
    year_floor=1975,
    base_year_estimated=False,
    latitude=34.1,
    id_base=ID_BASE["la"],
    buckets=BUCKETS,
    # A 2024+ base year under non_market_share of the median $/sq ft of its nearest sales, or
    # under non_market_hox_share with the homeowner's exemption, wasn't set by a sale at market (a
    # Prop 19 family transfer, a 55+ base-value transfer, a partial interest). The ratio's
    # histogram has no clean trough between its two modes (validation.json "nonMarket": a shallow
    # dip of about 330 sales a 0.05 bin at 0.15-0.25, against about 600 below it and rising above),
    # so the cuts follow the homeowner's exemption instead, which a new buyer rarely holds yet: about
    # 9% of sales hold it from 0.75 up, 36-47% under 0.4 (mostly not sales, held or not), and
    # 14-29% at 0.4-0.6 (sales and transfers mixed: only the ones that hold it are dropped).
    non_market_share=0.4,
    non_market_hox_share=0.6,
    census=CensusSource(state="06", county="037",
                        acs_cache="data/raw/census/acs_la_tracts_v2.json",
                        tiger_cache="data/raw/census/tiger_county_tracts.geojson"),
    min_parcels=2_000_000,  # the 2026 build draws 2,095,431
    pid_shape=r"[0-9]{4}-?[0-9]{3}-?[0-9]{3}",  # AIN 1234-567-890
)
