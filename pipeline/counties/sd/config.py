"""San Diego County: roll year, sources and the region's settings (counties.base.CountyConfig).

Parcels, values, document dates, use codes and rate areas are SanGIS data (the SanGIS GIS Data End
User Use Agreement and Disclaimer for Data Released to the Public, 2015: free, as is, attribution
"derived from SanGIS data"; the outputs are derived figures, never presented as a SanGIS product).
Tax rates are the County Auditor and Controller's tax rate book."""
from counties import ID_BASE
from counties.base import CensusSource, CountyConfig

RAW = "data/raw/sd"

# ---------- sources (fetch.py --county sd --only <target>) ----------

# parcels: SanGIS PARCELS_ALL as SANDAG hosts it, one feature per tax parcel (stacked: every condo,
# possessory-interest (76x) and mobile-home (77x) parcel repeats its parent lot's polygon). Its
# Assessor fields are refreshed weekly from the Master Property Record (MPR), so a download is the
# MPR as of the layer's lastEditDate, not a closed roll (see ROLL_YEAR). Paged by objectid.
PARCELS_URL = "https://geo.sandag.org/server/rest/services/Hosted/Parcels/FeatureServer/0"
PARCELS_FILE = f"{RAW}/parcels.ndjson.gz"
PARCELS_PAGE = 500  # the layer allows 2000, but its 5 MB pages often stall or arrive cut short
PARCEL_FIELDS = (
    "objectid", "apn", "parcelid", "sub_type",
    "situs_address", "situs_fraction", "situs_pre_dir", "situs_street", "situs_suffix", "situs_post_dir",
    "situs_suite", "situs_community", "situs_zip", "situs_juris", "overlay_juris",
    "asr_land", "asr_impr", "asr_total", "taxstat", "ownerocc", "tranum", "fractint",
    "doctype", "docdate", "nucleus_use_cd", "unitqty", "total_lvg_area", "bedrooms", "baths",
    "x_coord", "y_coord",
)

# rates: the Auditor and Controller's tax rate book, Table "Tax Rate by Tax Rate Area": each TRA's
# combined ad valorem rate in percent (1% plus voter-approved debt; no fixed charges or Mello-Roos).
# FY2025-26 is the newest book the county has published (trb2627 was not posted on 2026-12-04).
RATES_FISCAL_YEAR = "2025-26"
RATES_URL = "https://www.sandiegocounty.gov/content/dam/sdc/auditor/trb2526/tralist.xlsx"
RATES_PAGE = "https://www.sandiegocounty.gov/content/sdc/auditor/trb2526.html"
RATES_XLSX = f"{RAW}/tra/tralist-2025-26.xlsx"
RATES_SHEET = "Tax Rates"

# areas: the place a parcel is in. Cities from SanGIS Municipal Boundaries (`code`, the parcel
# layer's juris codes); the City of San Diego's community plan areas (`cpname`) and the county's
# unincorporated community planning areas and groups (`cpasg_labe`).
AREA_LAYERS = {
    "cities": "https://geo.sandag.org/server/rest/services/Hosted/Municipal_Boundaries/FeatureServer/0",
    "sd_communities": "https://geo.sandag.org/server/rest/services/Hosted/Community_Plan_SD/FeatureServer/0",
    "county_communities": "https://geo.sandag.org/server/rest/services/Hosted/Community_Plan_CN/FeatureServer/0",
}
AREAS_DIR = f"{RAW}/areas"

CREDIT = "derived from SanGIS data"

# ---------- roll ----------

# The values are the Master Property Record as of the download (parcels.json "lastEdit"): the 2026
# roll (lien date 1 Jan 2026, fiscal year 2026-27) plus the changes the Assessor has processed since,
# mostly 2026 sales (many recorded in early 2026 are already revalued, later ones less often). Every
# parcel is stamped ROLL_YEAR.
ROLL_YEAR = 2026
FISCAL_YEAR = "2026-27"

# The homeowners' exemption: $7,000 off the assessed value. The layer's asr_total is land plus
# improvements before any exemption (it equals asr_land + asr_impr on every parcel), and OWNEROCC
# "Y" marks the owner-occupied parcels: 472,466 taxable Y on the layer against 450,209 homeowners'
# exemptions plus 22,817 disabled veterans' exemptions on the 2026 roll (Assessor's release,
# 2026-07-14), 473,026. So about 22.8k Y homes carry a disabled veterans' exemption ($175k and up)
# in place of the $7,000, which the layer doesn't show: they get $7,000 off here, a bill about $2k
# too high each. Other exemptions (welfare, church) are not on the layer either: TAXSTAT "N"
# parcels are exempt whole, an institutional one (INSTITUTIONAL) may be exempt, and any other
# partial one is taxed at its full value here (validate.py "exemptions" sizes what that leaves).
HOX = 7000
# NUCLEUS_USE_CD 7xx: institutional (churches 710, colleges 760, hospitals 770, schools 780). Most
# are exempt in whole or part by the welfare or church exemption, with no amount on the layer, so
# a taxable one shows "may be exempt" with no tax (RollRecord.exempt_unknown).
INSTITUTIONAL = "7"
GENERAL_LEVY = 0.01  # the rate of a parcel whose TRA isn't in the rate book (the 1% general levy)

# NUCLEUS_USE_CD (the metadata's 225 codes) -> counties.base.RollRecord.use_group; else "other"
# (vacant land, mobile homes 090-099, agriculture, institutional, recreational, government).
USE_GROUPS = {
    **{c: "sfr" for c in ("109", "110", "111", "112", "113", "114", "115", "116", "117", "118", "119")},
    **{c: "condo" for c in ("170", "171", "172", "173", "175", "176", "180", "182")},
    **{c: "res_income" for c in ("120", "130", "140", "150", "152", "153", "160", "162", "163", "174")},
    **{str(c): "ci" for c in range(200, 500)},
}
# Single-family houses that can be compared side by side: SFR generic (110), SFR (111), gated (113),
# detached PUD (115), shared water system (116), with ag buildings (117). Left out: with an ADU (109)
# or granny flat (112), attached/PUD (114), age-restricted (118, 119).
HOUSE_CODES = {"110", "111", "113", "115", "116", "117"}
TAXABLE = "T"
OWNER_OCCUPIED = "Y"

# Base-year buckets, oldest first. 2000 means "2000 or earlier" (base_year.FLOOR).
BUCKETS = (
    ("≤2000", 0, 2000), ("2001–07", 2001, 2007), ("2008–12", 2008, 2012), ("2013–17", 2013, 2017),
    ("2018–21", 2018, 2021), ("2022+", 2022, 9999),
)

COUNTY = CountyConfig(
    id="sd",
    name="San Diego County",
    roll_year=ROLL_YEAR,
    fiscal_year=FISCAL_YEAR,
    recent_sale_from=2024,
    # "2000 or earlier" is the long-held tax: by < 2001 is by == year_floor.
    pre_year=2001,
    year_floor=2000,
    base_year_estimated=True,
    latitude=32.9,
    id_base=ID_BASE["sd"],
    buckets=BUCKETS,
    # A 2024+ base year under this share of the median $/sq ft of its COMPS_K nearest sales, or
    # under the hox share with the homeowner's exemption, wasn't set by a sale at market (the
    # method page's rule). validation.json "nonMarket" has SD's histogram of that ratio.
    non_market_share=0.4,
    non_market_hox_share=0.6,
    census=CensusSource(state="06", county="073",
                        acs_cache=f"{RAW}/census/acs_tracts_v2.json",
                        tiger_cache=f"{RAW}/census/tiger_tracts.geojson"),
    min_parcels=700_000,  # the 2026 build draws 748,136
    pid_shape=r"[0-9]{3}-?[0-9]{3}-?[0-9]{2}-?[0-9]{2}",  # APN 123-456-78-90
)
