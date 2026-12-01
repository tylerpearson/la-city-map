"""Burned lots: parcels inside a county's fire perimeters (CAL FIRE FRAP; the LA adapter loads the
January 2025 fires) whose buildings burned.

A parcel is a burned lot when its roll use has a building (had_building), the roll lists under
BURNED_IMP in building value, and its center falls inside a perimeter. Vacant and other use types
are left out: most of them list no building value anywhere in the county. tools/check_fire.py
checks the rule against CAL FIRE's damage inspections (DINS).

Each perimeter is a shapes.Region. Rules read counties.base.RollRecord fields.
"""
import json

import shapes

# A residential use is a building. Commercial and industrial uses include lots with none (parking,
# storage yards: most rows of their use codes list no building area anywhere in the county), so a
# C/I lot counts only with building area on record. A residential lot's area can't be required: the
# Assessor clears it on some destroyed houses.
RESIDENTIAL_USES = {"sfr", "condo", "res_income"}
BURNED_IMP = 10_000  # improvement value under this = no building left


class Perimeters:
    def __init__(self, perimeters):
        self.perimeters = list(perimeters)

    @classmethod
    def load(cls, path, names):
        """The perimeters in a fetched GeoJSON file, named by `names` ({IRWIN id: display name})."""
        features = json.loads(path.read_text())["features"]
        found = {f["properties"]["IRWINID"]: f["geometry"] for f in features}
        missing = set(names) - set(found)
        if missing:
            raise ValueError(f"{path} has no perimeter for {sorted(missing)}")
        return cls(shapes.Region(name, found[irwin]) for irwin, name in names.items())

    def fire_at(self, pt):
        """The display name of the fire whose perimeter holds pt, or None."""
        return next((p.name for p in self.perimeters if p.contains(pt)), None)


def had_building(rec):
    """The record's use has a building: any residential use, or commercial or industrial with
    building area on record."""
    if rec.use_group in RESIDENTIAL_USES:
        return True
    return rec.use_group == "ci" and rec.sqft > 0


def burned(rec, center, perimeters):
    """The fire that burned the building of this record (counties.base.RollRecord), centered at
    `center` (lon, lat), by its display name, or None."""
    if not had_building(rec) or rec.imp >= BURNED_IMP:
        return None
    return perimeters.fire_at(center)
