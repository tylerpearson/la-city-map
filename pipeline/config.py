"""Settings shared by every county. A county's own facts live in counties/<id>/config.py."""

# Nearest recent sales used to estimate a parcel's market $/sqft.
COMPS_K = 15

# Fewest recent sales an estimate may rest on: a median of 5 can't be set by one or two outliers
# (a teardown, a luxury sale). Fewer within _nearest's reach (about 1.6 km) and the house gets
# nq "comps".
COMPS_MIN = 5

# Every region, in build order and in the site's order (the region switch, meta.regions): Southern
# California from the default, LA, then the Bay Area from San Francisco out, then the Central Valley.
REGIONS = ("la", "sd", "sb", "sf", "cc", "son", "sj")

# County stages write to BUILD_DIR/<id>/; the merge writes BUILD_DIR/build.json.
BUILD_DIR = "data/build"
