"""Settings shared by every county. A county's own facts live in counties/<id>/config.py."""

# Nearest recent sales used to estimate a parcel's market $/sqft, all within COMPS_REACH_KM.
COMPS_K = 15
COMPS_REACH_KM = 2.0

# Fewest recent sales an estimate may rest on: a median of 5 can't be set by one or two outliers
# (a teardown, a luxury sale). Fewer within COMPS_REACH_KM, none included, and the house gets nq
# "comps". The non-market test judges a recent sale against as many neighbors, 5 to COMPS_K.
COMPS_MIN = 5

# Every region, in build order and in the site's order (the region switch, meta.regions): Southern
# California from the default, LA, then the Bay Area from San Francisco out, then the Central Valley.
REGIONS = ("la", "sd", "sb", "sf", "cc", "son", "sj")

# County stages write to BUILD_DIR/<id>/; the merge writes BUILD_DIR/build.json.
BUILD_DIR = "data/build"
