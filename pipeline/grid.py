"""Low-zoom grid: parcels summarized into ~250 m cells with the same props as parcel tiles."""
import math
import statistics
from collections import defaultdict

LON_STEP, LAT_STEP = 0.0025, 0.00225


class _Cell:
    __slots__ = ("gaps", "years", "tpsfs", "n")

    def __init__(self):
        self.gaps, self.years, self.tpsfs, self.n = [], [], [], 0


def cell_features(parcels):
    """One GeoJSON Feature per cell holding at least one parcel, keyed by parcel center."""
    cells = defaultdict(_Cell)
    for p in parcels:
        if not p.center:
            continue
        lon, lat = p.center
        cell = cells[(math.floor(lon / LON_STEP), math.floor(lat / LAT_STEP))]
        props = p.props
        cell.n += 1
        if props["kind"] == "h" and "gap" in props:
            cell.gaps.append(props["gap"])
        if props["by"] is not None and not props.get("ex"):
            cell.years.append(props["by"])
        if "tpsf" in props:
            cell.tpsfs.append(props["tpsf"])
    for (x, y), cell in sorted(cells.items()):
        yield {"type": "Feature", "geometry": _square(x, y), "properties": _summary(cell)}


def _summary(cell):
    out = {}
    if cell.gaps:
        out["gap"] = round(statistics.median(cell.gaps))
        out["houses"] = len(cell.gaps)
        out["gapSum"] = sum(cell.gaps)
    if cell.years:
        out["by"] = round(statistics.median(cell.years))
    if cell.tpsfs:
        out["tpsf"] = round(statistics.median(cell.tpsfs), 2)
    out["n"] = cell.n
    return out


def _square(x, y):
    w, s = round(x * LON_STEP, 6), round(y * LAT_STEP, 6)
    e, n = round((x + 1) * LON_STEP, 6), round((y + 1) * LAT_STEP, 6)
    return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}
