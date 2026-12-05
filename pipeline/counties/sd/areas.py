"""San Diego County's areas: where a place is, as one short name ("North Park, San Diego",
"Spring Valley", "Encinitas"), from three SanGIS layers (config.AREA_LAYERS, fetched by
pipeline/fetch.py --county sd --only areas).

A parcel's area follows its center: the city holding it (Municipal Boundaries `code`, the parcel
layer's juris codes); inside the City of San Diego, its community plan area ("{community}, San Diego";
a community whose name already holds the city's stands alone); in the unincorporated county, its
community planning area or group (`cpasg_labe`; a "County Islands" pocket takes its sponsor group's
name, or none). The other 17 cities are named whole."""
import json

import shapes

CITIES = {
    "CB": "Carlsbad", "CO": "Coronado", "CV": "Chula Vista", "DM": "Del Mar", "EC": "El Cajon",
    "EN": "Encinitas", "ES": "Escondido", "IB": "Imperial Beach", "LG": "Lemon Grove", "LM": "La Mesa",
    "NC": "National City", "OC": "Oceanside", "PW": "Poway", "SD": "San Diego", "SM": "San Marcos",
    "SO": "Solana Beach", "ST": "Santee", "VS": "Vista",
}
CITY, UNINCORPORATED = "SD", "CN"
# City of San Diego plan areas that name no community: their parcels read "San Diego".
NOT_COMMUNITIES = {"MILITARY FACILITIES", "RESERVE AREA-Not a community plan"}
SPELLING = {"LOS PENASQUITOS CANYON": "Los Peñasquitos Canyon", "RANCHO PENASQUITOS": "Rancho Peñasquitos",
            "NCFUA SUBAREA II": "North City Future Urbanizing Area", "DOWNTOWN": "Downtown San Diego",
            "OLD TOWN SAN DIEGO": "Old Town San Diego", "MID-CITY:EASTERN AREA": "Mid-City Eastern Area",
            "VIA DE LA VALLE": "Via de la Valle"}
COUNTY_SPELLING = {"Valle De Oro": "Valle de Oro"}
COUNTY_POCKET = "County Islands"


def community_name(cpname):
    """A City of San Diego plan area as the site names it; None for one that names no community."""
    if cpname in NOT_COMMUNITIES:
        return None
    if cpname in SPELLING:
        return SPELLING[cpname]
    name = cpname.split(":", 1)[-1]  # "MID-CITY:CITY HEIGHTS" -> "CITY HEIGHTS"
    return name.title()


def sd_display(cpname):
    name = community_name(cpname)
    if name is None:
        return CITIES[CITY]
    return name if CITIES[CITY] in name else f"{name}, {CITIES[CITY]}"


def county_display(props):
    """An unincorporated planning area or group's name ("Pala - Pauma" -> "Pala-Pauma"); a county
    pocket takes its sponsor group's name, else None."""
    label = (props.get("cpasg_labe") or "").strip()
    if label == COUNTY_POCKET:
        label = (props.get("sponsornam") or "").strip().title()
    label = label.replace(" - ", "-").replace(" / ", "/")
    return COUNTY_SPELLING.get(label, label) or None


class Areas:
    """counties.base.AreaIndex over the three layers."""

    def __init__(self, cities, sd_communities, county_communities):
        self.cities = shapes.RegionIndex(cities)
        self.sd = shapes.RegionIndex(sd_communities)
        self.county = shapes.RegionIndex(county_communities)

    @classmethod
    def load(cls, directory):
        def regions(name, label):
            data = json.loads((directory / f"{name}.geojson").read_text())
            return [shapes.Region(label(f["properties"]), f["geometry"])
                    for f in data["features"] if f.get("geometry")]
        return cls(regions("cities", lambda p: p["code"]),
                   regions("sd_communities", lambda p: sd_display(p["cpname"])),
                   regions("county_communities", county_display))

    def at(self, pt):
        if not pt:
            return None
        code = self.cities.find(pt)
        if code == CITY:
            return self.sd.find(pt) or CITIES[CITY]
        if code == UNINCORPORATED:
            return self.county.find(pt)
        return CITIES.get(code)
