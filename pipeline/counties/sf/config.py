"""San Francisco (City and County): roll year, sources and the region's settings
(counties.base.CountyConfig). Every source is DataSF or sf.gov open data under the PDDL."""
from counties import ID_BASE
from counties.base import CensusSource, CountyConfig

ROLL_YEAR = 2026
FISCAL_YEAR = "2026-27"

RAW = "data/raw/sf"

# ---------- sources (fetch.py --county sf --only <target>) ----------

# rolls: Assessor Historical Secured Property Tax Rolls, one CSV per closed roll year. They carry the
# sale dates and the values the base-year estimate reads, and (2025) the last legacy class codes.
ROLLS_URL = "https://data.sf.gov/resource/wv5m-vpq2.csv"
ROLLS_DIR = f"{RAW}/rolls"
ROLL_FIELDS = (
    "closed_roll_year", "parcel_number", "property_location", "use_code", "property_class_code",
    "year_property_built", "number_of_units", "number_of_bedrooms", "property_area", "lot_area",
    "percent_of_ownership", "exemption_code", "status_code", "homeowner_exemption_value",
    "misc_exemption_value", "current_sales_date", "assessed_improvement_value", "assessed_land_value",
    "assessed_fixtures_value", "tax_rate_area_code", "the_geom",
)
# Rows per closed roll (one per parcel number), as DataSF served them on 2026-11-30. The 2011 roll is
# about 10k short; the base-year estimate compounds the factors across the gap.
ROLL_COUNTS = {
    2007: 197_778, 2008: 200_182, 2009: 200_901, 2010: 203_053, 2011: 193_758, 2012: 204_113,
    2013: 205_509, 2014: 206_816, 2015: 208_927, 2016: 210_729, 2017: 208_041, 2018: 212_779,
    2019: 213_531, 2020: 209_695, 2021: 210_698, 2022: 211_551, 2023: 212_206, 2024: 212_653,
    2025: 211_547,
}
LEGACY_ROLL = 2025  # the last roll with the legacy use and class codes (retired after FY2025-26)

# roll: the FY2026-27 secured roll (current values and the new property-type taxonomy). No base year
# and no coordinates; its sale-date columns are nearly empty (REPRISDATE blank, RECURRSALD on ~9.5k rows).
ROLL_URL = "https://api.sf.gov/documents/63537/2026.09.15_SF_ASR_Secured_Roll_Data_2026-2027.xlsx"
ROLL_XLSX = f"{RAW}/xlsx/roll-2026.xlsx"
ROLL_CSV = f"{RAW}/xlsx/roll-2026.csv.gz"
ROLL_SHEET = "Roll Data 2026-2027"
ROLL_ROWS = 212_228
ROLL_HEADER = (
    "PROPLOC", "RP1PRCLID", "RP1NBRCDE", "RP1VOLUME", "PropertyUse", "PropertyType", "PropertySubType",
    "ComplexType", "YRBLT", "BATHS", "BEDS", "ROOMS", "STOREYNO", "UNITS", "ZONE", "ConstructionType",
    "DEPTH", "FRONT", "SQFT", "FBA", "LAREA", "LOTCODE", "REPRISDATE", "TRACode", "OWNRPRCNT", "EXEMPTYPE",
    "TaxableStatus", "RP1EXMVL2", "RP1EXMVL1", "ROLLYEAR", "RECURRSALD", "RP1FXTVAL", "RP1IMPVAL",
    "RP1LNDVAL", "RP1PPTVAL",
)

# shapes: Parcels - Active and Retired, active rows. Condo units are their own blklot rows with no
# geometry of their own; they share their lot's (mapblklot) polygon.
SHAPES_URL = "https://data.sf.gov/resource/acdm-wktn.json"
SHAPES_FILE = f"{RAW}/parcels.ndjson.gz"

# addresses: Enterprise Addressing System addresses with units, joined to parcels (ZIP codes).
ADDRESSES_URL = "https://data.sf.gov/resource/ramy-di5m.csv"
ADDRESSES_FILE = f"{RAW}/addresses.csv.gz"
ADDRESS_FIELDS = ("parcel_number", "address_number", "street_name", "street_type", "unit_number", "zip_code")

# areas: Analysis Neighborhoods (41), the Planning Department's neighborhoods for data.
AREAS_URL = "https://data.sf.gov/resource/j2bu-swwd.geojson"
AREAS_FILE = f"{RAW}/areas/neighborhoods.geojson"
AREAS_COUNT = 41

# ---------- tax ----------

# FY2026-27 combined ad valorem rate, one rate for every tax rate area: Board of Supervisors
# Resolution No. 524-26 (File 260971, adopted 2026-09-22), https://media.api.sf.gov/documents/r0524-26.pdf
# "levying property taxes at a combined rate of $1.18162182 on each $100 valuation ... for the
# Fiscal Year (FY) ending June 30, 2027".
RATE = 0.0118162182

# BOE inflation factors keyed by roll (lien) year: Letter to Assessors No. 2026/002 (2026-01-13),
# "Final inflation factors for current and prior years", https://www.boe.ca.gov/proptaxes/pdf/lta26002.pdf
# (roll Y is the letter's fiscal year Y-(Y+1)). Every value checked against the letter's table and
# against the modal year-over-year land ratio on SF's rolls.
INFLATION = {
    2008: 1.02, 2009: 1.02, 2010: 0.99763, 2011: 1.00753, 2012: 1.02, 2013: 1.02, 2014: 1.00454,
    2015: 1.01998, 2016: 1.01525, 2017: 1.02, 2018: 1.02, 2019: 1.02, 2020: 1.02, 2021: 1.01036,
    2022: 1.02, 2023: 1.02, 2024: 1.02, 2025: 1.02, 2026: 1.02,
}

# ---------- use ----------

# (PropertyUse, PropertyType, ComplexType) of the FY2026-27 roll -> counties.base.RollRecord.use_group.
# Counts on the FY2026-27 roll in comments; anything not listed (Timeshare 2,589, Vacant 5,567,
# Religious 507, Education 364, Specialty/Entertainment 237, Medical 180, Residential Parking 468,
# Government) is "other".
USE_GROUPS = {
    ("Residential", "Single Family Residence", ""): "sfr",            # 96,312
    ("Residential", "Single Family Residence", "Condo"): "condo",     # 60,539 (town houses included)
    ("Residential", "Single Family Residence", "Co-Op"): "condo",     # 1,580
    ("", "Single Family Residence", "Co-Op"): "condo",                # 1
    ("Residential", "Single Family Residence", "TIC"): "res_income",  # 0 this roll
    ("Residential", "Multi Family Residence", ""): "res_income",      # 30,540
    ("Residential", "Multi Family Residence", "TIC"): "res_income",   # 583
    ("Residential", "Multi Family Residence", "Co-Op"): "res_income", # 14
    ("Residential", "Mixed-Unit", ""): "res_income",                  # 2,878 flats or apartments over stores
    ("Commercial", "Retail", ""): "ci",                               # 3,009
    ("Commercial", "Retail", "Condo"): "ci",                          # 1,130
    ("Commercial", "Industrial", ""): "ci",                           # 2,096
    ("Commercial", "Industrial", "Condo"): "ci",                      # 138
    ("Commercial", "Office", ""): "ci",                               # 1,416
    ("Commercial", "Office", "Condo"): "ci",                          # 357
    ("Commercial", "Accommodations", ""): "ci",                       # 756
    ("Commercial", "Parking", ""): "ci",                              # 682
    ("Commercial", "Parking", "Condo"): "ci",                         # 22
    ("Commercial", "Mixed-Unit", ""): "ci",                           # 263
}

# Single-family houses that can be compared side by side: the legacy class "D" (Dwelling) on the
# 2025 roll AND a 2026 "Single Family Residence" with no complex type. That leaves out condos,
# co-ops and town houses (Z, ZBM, ZEU, LZ, LZBM, TH, THBM, COS, CO), BMR dwellings (DBM: the new
# taxonomy can't tell them apart), single family with an additional unit (DA, DD, DF), PUDs (PD) and
# converted multi-family (DCON). A parcel new since the 2025 roll has no class and is not a house.
HOUSE_CLASSES = {"D"}
HOUSE_TYPE = ("Single Family Residence", "")  # (PropertyType, ComplexType)

TAXABLE = {"Taxable", "Taxable Senior Lien"}  # SBE-assessed (137) and consulates (32) are not
HOX = "11"                                     # EXEMPTYPE: Home Owners

CITY = "San Francisco"

# Assessment base-year buckets, oldest first. 2007 means "2007 or earlier" (the first roll the
# estimate reads).
BUCKETS = (
    ("≤2007", 0, 2007), ("2008–11", 2008, 2011), ("2012–15", 2012, 2015), ("2016–19", 2016, 2019),
    ("2020–22", 2020, 2022), ("2023+", 2023, 9999),
)

COUNTY = CountyConfig(
    id="sf",
    name="San Francisco",
    roll_year=ROLL_YEAR,
    fiscal_year=FISCAL_YEAR,
    recent_sale_from=2024,
    # "2007 or earlier" is the long-held tax: by < 2008 is by == year_floor.
    pre_year=2008,
    year_floor=2007,
    base_year_estimated=True,
    latitude=37.76,
    id_base=ID_BASE["sf"],
    buckets=BUCKETS,
    # A 2024+ base year under this share of the median $/sq ft of its COMPS_K nearest sales wasn't
    # set by a sale at market. See validation.json "nonMarket" for SF's histogram of that ratio.
    non_market_share=0.25,
    census=CensusSource(state="06", county="075",
                        acs_cache=f"{RAW}/census/acs_tracts_v2.json",
                        tiger_cache=f"{RAW}/census/tiger_tracts.geojson"),
    min_parcels=140_000,  # the 2026 build draws 154,174
)
