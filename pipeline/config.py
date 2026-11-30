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

# Nearest recent sales used to estimate a parcel's market $/sqft.
COMPS_K = 15
