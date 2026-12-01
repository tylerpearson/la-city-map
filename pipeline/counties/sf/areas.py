"""San Francisco's areas: the Planning Department's 41 Analysis Neighborhoods (config.AREAS_FILE),
named "{neighborhood}, San Francisco" ("Noe Valley, San Francisco"). A parcel's area is the
neighborhood holding its center (counties.base.AreaIndex)."""
import json

import shapes

from .config import CITY


def display_name(nhood):
    return f"{nhood.strip()}, {CITY}"


class Areas:
    def __init__(self, regions):
        self.index = shapes.RegionIndex(regions)

    @classmethod
    def load(cls, path):
        data = json.loads(path.read_text())
        return cls([shapes.Region(display_name(f["properties"]["nhood"]), f["geometry"])
                    for f in data["features"] if f.get("geometry")])

    def at(self, pt):
        return self.index.find(pt) if pt else None
