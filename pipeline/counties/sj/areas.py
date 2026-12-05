"""San Joaquin's areas: its 8 cities (the county's City Limits, names in capitals there: "Stockton",
"Mountain House") and, outside them, the Census Designated Places that name the unincorporated
communities ("Lincoln Village", "Country Club", "French Camp"). A parcel's area is the city holding
its center, else the place holding it, else none (farmland outside every place).
counties.base.AreaIndex.

The same rule as Contra Costa's (counties/cc/areas.py on its branch): both could share one module.
"""
import json

import shapes


def display_name(text):
    """"MOUNTAIN HOUSE" -> "Mountain House"; a name already in mixed case is kept."""
    text = " ".join(text.split())
    return text.title() if text.isupper() else text


def load_regions(path, field):
    data = json.loads(path.read_text())
    return [shapes.Region(display_name(f["properties"][field]), f["geometry"])
            for f in data["features"] if f.get("geometry") and (f["properties"].get(field) or "").strip()]


class Areas:
    def __init__(self, cities, places):
        self.cities = shapes.RegionIndex(cities)
        self.places = shapes.RegionIndex(places)

    @classmethod
    def load(cls, cities_path, places_path):
        return cls(load_regions(cities_path, "NAME"), load_regions(places_path, "BASENAME"))

    def at(self, pt):
        if not pt:
            return None
        return self.cities.find(pt) or self.places.find(pt)
