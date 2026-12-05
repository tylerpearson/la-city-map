"""San Bernardino County's areas: the county's Cities and Communities (config.AREAS_FILE), as one
short name. A city or town is its name ("CITY OF RANCHO CUCAMONGA" -> "Rancho Cucamonga"); an
unincorporated community keeps its own ("Crestline"), and the county land around a city, which the
layer calls "<CITY> AREA", is "Near <City>", as in LA. A parcel's area is the one holding its center
(counties.base.AreaIndex)."""
import json

import shapes

PREFIXES = ("CITY OF ", "TOWN OF ")
# The layer's spelling where it differs from the place's, or None for a piece that is not a place.
SPELLING = {
    "BIG BEAR LAKE CITY": "Near Big Bear Lake",  # an unincorporated piece named for the city
    "MT BALDY": "Mt. Baldy",
    "LOS ANGELES COUNTY": None,                  # a sliver along the county line
}
SMALL_WORDS = {"of", "the"}

# The parcel layer's situs city where it is abbreviated, misspelled or cut off. "<CITY> OUTSIDE" and
# "<CITY> OUT" (county land around a city) are the city's mail name.
SITUS_CITY = {
    "29 PALMS": "Twentynine Palms",
    "ARROW BEAR PK": "Arrow Bear Park",
    "CEDERPINES PARK": "Cedarpines Park",
    "FT. IRWIN": "Fort Irwin",
    "GOFF'S": "Goffs",
    "MT BALDY": "Mt. Baldy",
    "MTN HOME VILLAGE": "Mountain Home Village",
    "SILVER LAKES (HELEND": "Silver Lakes",
    "VLY OF ENCHANTMENT": "Valley of Enchantment",
}
OUTSIDE = (" OUTSIDE", " OUT EAST", " OUT")


def title(text):
    words = text.lower().split()
    return " ".join(w if i and w in SMALL_WORDS else w.capitalize() for i, w in enumerate(words))


def situs_city(text):
    """The parcel layer's situs city ("29 PALMS", "CHINO OUTSIDE") as the site shows it."""
    name = " ".join(text.split())
    if name in SITUS_CITY:
        return SITUS_CITY[name]
    for suffix in OUTSIDE:
        if name.endswith(suffix):
            name = name[:-len(suffix)]
            break
    return title(name)


def display_name(props):
    """The name the site shows for one feature's properties (CITY_NAME, UNINC), or None."""
    name = " ".join((props.get("CITY_NAME") or "").split())
    if name in SPELLING:
        return SPELLING[name]
    if props.get("UNINC") == "N":
        for prefix in PREFIXES:
            if name.startswith(prefix):
                name = name[len(prefix):]
        return title(name)
    if name.endswith(" AREA"):
        return f"Near {title(name[:-5])}"
    return title(name) or None


class Areas:
    def __init__(self, regions):
        self.index = shapes.RegionIndex(regions)

    @classmethod
    def load(cls, path):
        features = [f for f in json.loads(path.read_text())["features"] if f.get("geometry")]
        if not features:
            raise ValueError(f"{path} has no areas")
        return cls.of(features)

    @classmethod
    def of(cls, features):
        named = ((display_name(f["properties"]), f["geometry"]) for f in features)
        return cls(shapes.Region(name, geom) for name, geom in named if name)

    def at(self, pt):
        return self.index.find(pt) if pt else None
