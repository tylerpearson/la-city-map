"""Burned lots: parcels inside the January 2025 fire perimeters (config.FIRES, CAL FIRE FRAP) whose
buildings burned.

A parcel is a burned lot when its roll use has a building (had_building), the roll lists under
BURNED_IMP in building value, and its center falls inside a perimeter. Vacant and other use types
are left out: most of them list no building value anywhere in the county. tools/check_fire.py
checks the rule against CAL FIRE's damage inspections (DINS).

Each perimeter is a shapes.Region.
"""
import json

import config
import shapes

# A residential use is a building. Commercial and industrial uses include lots with none (parking,
# storage yards: most rows of their use codes list no building area anywhere in the county), so a
# C/I lot counts only with building area on record. A residential lot's area can't be required: the
# Assessor clears it on some destroyed houses.
RESIDENTIAL_USES = {"SFR", "CND", "R-I"}
BURNED_IMP = 10_000  # improvement value under this = no building left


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
        return cls(shapes.Region(name, found[irwin]) for irwin, name in names.items())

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
