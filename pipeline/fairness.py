"""Who gets the tax break: Prop 13's break per house by neighborhood income and owner age.

Run after build.py and census.py:  python3 -I pipeline/fairness.py
Reads  data/build/parcels.ndjson   houses with a `gap` (new buyer's tax minus today's)
       site/data/tracts.geojson    tracts with income / senior65Pct and reliability flags
Writes site/data/tracts.geojson    adds `houses` and `breakMed` (median break per house)
       site/data/fairness.json     break per house by tract-income and owner-age quintile

Houses are placed in a tract by their parcel's first-ring centroid. Quintiles are over
tracts with a reliable estimate and at least MIN_HOUSES houses, weighted equally per tract.
"""
import json
import statistics
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PARCELS = ROOT / "data/build/parcels.ndjson"
TRACTS = ROOT / "site/data/tracts.geojson"
OUT = ROOT / "site/data/fairness.json"
BUILD_INFO = ROOT / "data/build/build.json"

CELL = 0.02  # degrees; tract bounding-box index
MIN_HOUSES = 20
GROUPS = 5


def build_id():
    """The id of the build.py run parcels.ndjson came from (docs/county-architecture.md)."""
    return json.loads(BUILD_INFO.read_text())["id"] if BUILD_INFO.is_file() else None


def rings(geom):
    polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
    return polys


def centroid(geom):
    ring = rings(geom)[0][0]
    xs, ys = zip(*ring)
    return sum(xs) / len(xs), sum(ys) / len(ys)


def inside(pt, poly):
    """Even-odd test against a polygon's outer ring and holes."""
    x, y = pt
    hit = False
    for ring in poly:
        for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                hit = not hit
    return hit


class TractIndex:
    def __init__(self, feats):
        self.grid = defaultdict(list)
        for i, f in enumerate(feats):
            polys = rings(f["geometry"])
            xs = [p[0] for poly in polys for p in poly[0]]
            ys = [p[1] for poly in polys for p in poly[0]]
            for gx in range(int(min(xs) // CELL), int(max(xs) // CELL) + 1):
                for gy in range(int(min(ys) // CELL), int(max(ys) // CELL) + 1):
                    self.grid[gx, gy].append((i, polys))

    def find(self, pt):
        for i, polys in self.grid.get((int(pt[0] // CELL), int(pt[1] // CELL)), ()):
            if any(inside(pt, poly) for poly in polys):
                return i
        return None


def quintiles(rows, key):
    """Split tracts into GROUPS by `key`; per group, the value range and median break."""
    rows = sorted(rows, key=lambda r: r[key])
    if len(rows) < GROUPS:
        return []
    out = []
    for g in range(GROUPS):
        part = rows[g * len(rows) // GROUPS:(g + 1) * len(rows) // GROUPS]
        breaks = [b for r in part for b in r["breaks"]]
        out.append({"from": part[0][key], "to": part[-1][key], "tracts": len(part),
                    "houses": len(breaks), "breakMed": round(statistics.median(breaks))})
    return out


def main():
    tracts = json.loads(TRACTS.read_text())
    feats = tracts["features"]
    index = TractIndex(feats)
    breaks = defaultdict(list)
    with PARCELS.open() as f:
        for line in f:
            feat = json.loads(line)
            gap = feat["properties"].get("gap")
            if gap is None:
                continue
            i = index.find(centroid(feat["geometry"]))
            if i is not None:
                breaks[i].append(gap)

    rows = []
    for i, f in enumerate(feats):
        p = f["properties"]
        p["houses"] = len(breaks[i])
        p["breakMed"] = round(statistics.median(breaks[i])) if breaks[i] else None
        if len(breaks[i]) >= MIN_HOUSES:
            rows.append({**p, "breaks": breaks[i]})

    TRACTS.write_text(json.dumps(tracts, separators=(",", ":")))
    OUT.write_text(json.dumps({
        "byIncome": quintiles([r for r in rows if r["incomeOk"]], "income"),
        "byOwnerAge": quintiles([r for r in rows if r["seniorOk"]], "senior65Pct"),
        "minHouses": MIN_HOUSES,
        "build": build_id(),
    }, indent=1))
    placed = sum(len(b) for b in breaks.values())
    print(f"{placed:,} houses placed in {len(rows)} tracts with {MIN_HOUSES}+ houses")


if __name__ == "__main__":
    main()
