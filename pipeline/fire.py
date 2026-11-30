"""Burned lots: parcels inside the January 2025 fire perimeters (config.FIRES, CAL FIRE FRAP) whose
buildings burned.

A parcel is a burned lot when its roll use has a building (had_building), the roll lists under
BURNED_IMP in building value, and its center falls inside a perimeter. Vacant and other use types
are left out: most of them list no building value anywhere in the county. tools/check_fire.py
checks the rule against CAL FIRE's damage inspections (DINS).

The perimeters are large (Palisades has about 10,500 edges), so each one buckets its edges into
latitude bands and a point is tested against its band's edges only.
"""
import json
from collections import defaultdict

import config
import shapes

# A residential use is a building. Commercial and industrial uses include lots with none (parking,
# storage yards: most rows of their use codes list no building area anywhere in the county), so a
# C/I lot counts only with building area on record. A residential lot's area can't be required: the
# Assessor clears it on some destroyed houses.
RESIDENTIAL_USES = {"SFR", "CND", "R-I"}
BURNED_IMP = 10_000  # improvement value under this = no building left

BAND = 0.002  # degrees of latitude per edge bucket


class Perimeter:
    """One fire's (Multi)Polygon, with its edges bucketed by latitude band."""

    def __init__(self, name, geometry):
        self.name = name
        polys = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
        rings = [ring for poly in polys for ring in poly]
        xs = [x for ring in rings for x, _ in ring]
        ys = [y for ring in rings for _, y in ring]
        self.bbox = (min(xs), min(ys), max(xs), max(ys))
        self.bands = defaultdict(list)
        for ring in rings:
            for edge in shapes.ring_edges(ring):
                y1, y2 = edge[1], edge[3]
                if y1 == y2:  # a horizontal edge never crosses a ray
                    continue
                for band in range(int(min(y1, y2) // BAND), int(max(y1, y2) // BAND) + 1):
                    self.bands[band].append(edge)

    def contains(self, pt):
        x, y = pt
        w, s, e, n = self.bbox
        if not (w <= x <= e and s <= y <= n):
            return False
        return shapes.even_odd(pt, self.bands.get(int(y // BAND), ()))


class Perimeters:
    def __init__(self, perimeters):
        self.perimeters = list(perimeters)

    @classmethod
    def load(cls, path, names=config.FIRES):
        """The perimeters in a fetch.py GeoJSON file, named by `names` ({IRWIN id: display name})."""
        features = json.loads(path.read_text())["features"]
        found = {f["properties"]["IRWINID"]: f["geometry"] for f in features}
        missing = set(names) - set(found)
        if missing:
            raise ValueError(f"{path} has no perimeter for {sorted(missing)}")
        return cls(Perimeter(name, found[irwin]) for irwin, name in names.items())

    def fire_at(self, pt):
        """The display name of the fire whose perimeter holds pt, or None."""
        return next((p.name for p in self.perimeters if p.contains(pt)), None)


def had_building(row):
    """The roll row's use has a building: any residential use, or commercial or industrial with
    building area on record."""
    if row["UseType"] in RESIDENTIAL_USES:
        return True
    return row["UseType"] == "C/I" and (row["SQFTmain"] or 0) > 0


def burned(row, center, perimeters):
    """The fire that burned the building of this roll row, centered at `center` (lon, lat):
    "Eaton", "Palisades" or None."""
    if not had_building(row) or (row["Roll_ImpValue"] or 0) >= BURNED_IMP:
        return None
    return perimeters.fire_at(center)
