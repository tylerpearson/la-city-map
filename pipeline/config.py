"""Inputs that change per area or per roll year."""

ROLL_YEAR = 2026
FISCAL_YEAR = "2026-27"

# Auditor-Controller ad valorem rates by tax rate area for FISCAL_YEAR.
TRA_FILE = "data/raw/tra/x/TRA-2026-2027.csv"

AREA = {
    "name": "Northeast LA",
    # Eagle Rock, Highland Park/Garvanza, Glassell Park/Mt Washington/Cypress Park,
    # Atwater Village, El Sereno, Lincoln Heights/Montecito Heights.
    "zips": ["90041", "90042", "90065", "90039", "90032", "90031"],
    "center": [-118.215, 34.11],
    "zoom": 12.6,
}

# A parcel counts as a recent sale (its assessment ~= market value) when its land
# base year is at least this recent.
RECENT_SALE_FROM = 2024

# Nearest recent sales used to estimate a parcel's market $/sqft.
COMPS_K = 15
