"""Contra Costa's areas: its 19 cities (the county's City Limits) and, outside them, the Census
Designated Places that name the unincorporated communities ("Alamo", "Bay Point", "Kensington"). A
parcel's area is the city holding its center, else the place holding it, else none (rural land
outside every place). counties.base.AreaIndex."""
import json

import shapes


def load_regions(path, field):
    data = json.loads(path.read_text())
    return [shapes.Region(f["properties"][field].strip(), f["geometry"])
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
