"""Settings shared by every county. A county's own facts live in counties/<id>/config.py."""

# Nearest recent sales used to estimate a parcel's market $/sqft.
COMPS_K = 15

# Every region, in build order and in the site's order (the region switch, meta.regions).
REGIONS = ("la", "sd", "sf")

# County stages write to BUILD_DIR/<id>/; the merge writes BUILD_DIR/build.json.
BUILD_DIR = "data/build"
