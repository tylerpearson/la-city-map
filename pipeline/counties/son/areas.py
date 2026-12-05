"""Sonoma's areas: each parcel's place as the roll names it, a city ("Petaluma"), an unincorporated
community ("Guerneville", "Sea Ranch") or the county beside a city ("Near Santa Rosa"), as on LA's
map; a community across the county line ("Calistoga") is "Near" it too. The roll gives every parcel
its situs community, so the index holds named points (parcel centers) and a point's area is its own
parcel's (the stage asks at each parcel's center) or else the nearest one's within REACH
(counties.base.AreaIndex).
"""
import math

from .config import CITIES, NO_PLACE, OUT_OF_COUNTY, SPELLING

REACH = 0.005  # degrees (~500 m): farther from every named parcel, no area
CELL = 0.01


def community(situs_line):
    """SitusFormatted2 ("GUERNEVILLE* CA", "SONOMA CA 95476", "AREA DUNCANS MILLS CA") as
    (title-cased community, unincorporated mark)."""
    words = (situs_line or "").replace("*", " * ").split()
    starred = "*" in words
    words = [w for w in words if w != "*" and not w.isdigit()]
    if words and words[-1] == "CA":
        words = words[:-1]
    if words and words[0] == "AREA":
        words = words[1:]
    return " ".join(words).title(), starred


def place(incorporated, situs_line, po_city):
    """The area name of one parcel: CityType "Incorporated" or not, its SitusFormatted2, its POCity."""
    name, _ = community(situs_line)
    if name in NO_PLACE:
        name = (po_city or "").strip()
    name = SPELLING.get(name, name)
    if incorporated:
        if name in CITIES:
            return name
        return po_city if po_city in CITIES else None
    if not name:
        return None
    return f"Near {name}" if name in CITIES or name in OUT_OF_COUNTY else name


def situs_city(situs_line, po_city):
    """The city of an address label: the situs community as the post office writes it, else POCity."""
    name, _ = community(situs_line)
    name = (po_city or "").strip() if name in NO_PLACE else name
    return SPELLING.get(name, name)


class Areas:
    def __init__(self, points):
        """points: [((lon, lat), name)]."""
        self.grid, self.exact = {}, {}
        for pt, name in points:
            if pt and name:
                self.grid.setdefault(self._cell(pt), []).append((pt, name))
                self.exact.setdefault(tuple(pt), name)

    @staticmethod
    def _cell(pt):
        return int(math.floor(pt[0] / CELL)), int(math.floor(pt[1] / CELL))

    def at(self, pt):
        if not pt:
            return None
        if tuple(pt) in self.exact:
            return self.exact[tuple(pt)]
        cx, cy = self._cell(pt)
        best, name = REACH * REACH, None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for (x, y), n in self.grid.get((cx + dx, cy + dy), ()):
                    d = (x - pt[0]) ** 2 + (y - pt[1]) ** 2
                    if d <= best:
                        best, name = d, n
        return name
