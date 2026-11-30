"""Areas: where a place is, as one short name ("Leimert Park, Los Angeles", "Altadena"), from the LA
County Countywide Statistical Areas (CSA, config.AREAS_FILE, fetched by pipeline/fetch.py
--only areas).

A CSA is a whole city, a community of a city that has them (Los Angeles, Long Beach and a few
others), or an unincorporated area. display_name() turns one into the name the site shows; a
parcel's area is the CSA holding its center (Areas.at), and a block face's is the most common
area among its houses (blocks.face_area).
"""
import json

import shapes

# The CSA's spelling of a community, where it differs from the usual one.
SPELLING = {"Silverlake": "Silver Lake", "Mt. Washington": "Mount Washington", "Mid-city": "Mid-City",
            "St Elmo Village": "St. Elmo Village", "Playa Del Rey": "Playa del Rey",
            "View Park/Windsor Hills": "View Park-Windsor Hills",  # the Census place name
            "Covina (Charter Oak)": "Charter Oak",
            "Westhills": "West Hills", "West LA": "West Los Angeles"}  # county pockets: "Near" the LA ones
CITY_SPELLING = {"La Canada Flintridge": "La Cañada Flintridge", "Industry": "City of Industry"}
# Long Beach communities named for a direction: the city's name makes them places.
LONG_BEACH = {"Central": "Central Long Beach", "Downtown": "Downtown Long Beach",
              "Eastside": "East Long Beach", "Westside": "West Long Beach", "Southeast": "Southeast Long Beach"}
LA_CITY = {"Central": "Historic South-Central",  # LA's "Central" CSA (around Washington Blvd and Central Ave)
           "Florence-Firestone": "Florence"}      # LA's part; the unincorporated area beside it keeps the name
NOT_PLACES = {"Pier", "Water", "Breakwater"}      # Long Beach's non-land CSAs: show the city
OWN_NAME = {"Florence-Firestone", "Angeles National Forest"}  # unincorporated areas that are the place itself


def _parts(props):
    city = (props.get("LCITY") or "").strip()
    community = (props.get("COMMUNITY") or "").strip()
    return CITY_SPELLING.get(city, city), SPELLING.get(community, community)


def stale_keys(features_props):
    """The special-case names above that no CSA in the file carries any more (the county renamed or
    fixed it), so its rule would silently stop applying. Empty when every table still matches."""
    raw_cities, raw_communities, spelled = set(), set(), set()
    for props in features_props:
        city, community = (props.get("LCITY") or "").strip(), (props.get("COMMUNITY") or "").strip()
        raw_cities.add(city)
        raw_communities.add(community)
        spelled.add((props.get("CITY_TYPE"), *_parts(props)))
    city_rows = lambda city: {c for t, ci, c in spelled if t == "City" and ci == city}
    unincorporated = {c for t, _, c in spelled if t == "Unincorporated"}
    wanted = [(SPELLING, raw_communities), (CITY_SPELLING, raw_cities),
              (LONG_BEACH, city_rows("Long Beach")), (NOT_PLACES, city_rows("Long Beach")),
              (LA_CITY, city_rows("Los Angeles")), (OWN_NAME, unincorporated)]
    return sorted(k for table, found in wanted for k in table if k not in found)


def taken_names(features_props):
    """Every city's name and every city community's name: an unincorporated area that shares one
    is a county pocket beside that place, not in it."""
    out = set()
    for props in features_props:
        if props.get("CITY_TYPE") == "City":
            city, community = _parts(props)
            out |= {n for n in (city, community) if n}
    return out


def display_name(props, taken):
    """The name the site shows for one CSA (its GeoJSON properties); `taken` is taken_names()."""
    city, community = _parts(props)
    if props.get("CITY_TYPE") == "Unincorporated":
        return f"Near {community}" if community in taken and community not in OWN_NAME else community
    if not community or community in NOT_PLACES:
        return city
    if city == "Long Beach" and community in LONG_BEACH:
        return LONG_BEACH[community]
    if city == "Los Angeles" and community in LA_CITY:
        return f"{LA_CITY[community]}, Los Angeles"
    if city in community:
        return community
    if community == "Downtown":
        return f"Downtown {city}"
    return f"{community}, {city}"


class Areas:
    def __init__(self, regions):
        self.index = shapes.RegionIndex(regions)

    @classmethod
    def load(cls, path):
        """The named CSA regions of a fetch.py GeoJSON file."""
        features = [f for f in json.loads(path.read_text())["features"] if f.get("geometry")]
        if not features:
            raise ValueError(f"{path} has no areas")
        stale = stale_keys(f["properties"] for f in features)
        if stale:
            raise ValueError(f"{path}: no CSA is named {', '.join(map(repr, stale))} any more; "
                             "update the tables in pipeline/areas.py")
        return cls.of(features)

    @classmethod
    def of(cls, features):
        """The named regions of CSA GeoJSON features (each with properties and a geometry)."""
        taken = taken_names(f["properties"] for f in features)
        return cls(shapes.Region(display_name(f["properties"], taken), f["geometry"]) for f in features)

    def at(self, pt):
        """The name of the area holding pt (lon, lat), or None."""
        return self.index.find(pt)


def ids(counts):
    """(names, {name: index}) for {name: parcel count}: most parcels first, then by name, so the
    names search entries cite most often get the shortest ids."""
    names = sorted(counts, key=lambda n: (-counts[n], n))
    return names, {n: i for i, n in enumerate(names)}
