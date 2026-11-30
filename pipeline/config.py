"""Inputs that change per area or per roll year."""

ROLL_YEAR = 2026
FISCAL_YEAR = "2026-27"

# Auditor-Controller ad valorem rates by tax rate area for FISCAL_YEAR.
TRA_FILE = "data/raw/tra/x/TRA-2026-2027.csv"

AREA = {
    "name": "LA County",
    # Every parcel on the county roll; null-AIN rows are history duplicates.
    "roll_where": "AIN IS NOT NULL",
    "shape_where": "1=1",
    "center": [-118.3, 34.05],
    "zoom": 10.2,
}

# Downloaded roll rows and shapes (pipeline/fetch.py).
STORE = "data/raw/county.sqlite"

# A parcel counts as a recent sale (its assessment ~= market value) when its land
# base year is at least this recent.
RECENT_SALE_FROM = 2024

# "Before 1990" is the site's long-held tax: a cell's `pre`, the rail's by-kind share and a
# block's newcomer premium all count base years before this one.
PRE_YEAR = 1990

# Nearest recent sales used to estimate a parcel's market $/sqft.
COMPS_K = 15

# The January 2025 fires: CAL FIRE FRAP perimeters, by IRWIN incident id (pipeline/fetch.py --only fires).
# The id is stable across re-editions of the layer; fire names repeat across years.
FIRE_FILE = "data/raw/fire/perimeters-2025.geojson"
FIRES = {
    "{72660ADC-B5EF-4D96-A33F-B4EA3740A4E3}": "Eaton",
    "{A7EA5D21-F882-44B8-BF64-44AB11059DC1}": "Palisades",
}
# CAL FIRE damage inspections (DINS) of the same fires, by fire name: one point per structure.
# Not read by the build; tools/check_fire.py checks the burned-lot rule against it
# (pipeline/fetch.py --only dins).
DINS_FILE = "data/raw/fire/dins-2025.geojson"
DINS_LAYERS = {
    "Eaton": "DINS_2025_Eaton_Public_View",
    "Palisades": "DINS_2025_Palisades_Public_View",
}

# LA County Countywide Statistical Areas (CSA): city, LA/Long Beach community or unincorporated area
# (pipeline/fetch.py --only areas). pipeline/areas.py turns them into display names.
AREAS_FILE = "data/raw/areas/csa.geojson"
