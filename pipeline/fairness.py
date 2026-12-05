"""Who gets the tax break: Prop 13's break per house by neighborhood income and owner age, per region.

Run after build.py --merge and census.py --county ID for every region:  python3 -I pipeline/fairness.py
Reads  data/build/build.json             the merged manifest: its regions and build id
       data/build/<id>/parcels.ndjson    houses with a `gap` (new buyer's tax minus today's)
       data/build/<id>/tracts.geojson    tracts with income / senior65Pct and reliability flags
Writes site/data/tracts.geojson          every region's tracts (config.REGIONS order), each with
                                         `houses` and `breakMed` (median break per house)
       site/data/tracts.meta.json        {regions: {id: census meta}}
       site/data/fairness.json           {build, minHouses, regions: {id: {byIncome, byOwnerAge}}}

Houses are placed in a tract by their parcel's first-ring centroid. Quintiles are within a region,
over tracts with a reliable estimate and at least MIN_HOUSES houses, weighted equally per tract.
"""
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402
import shapes  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / config.BUILD_DIR
SITE_DATA = ROOT / "site/data"

CELL = 0.02  # degrees; tract bounding-box index
MIN_HOUSES = 20
GROUPS = 5


def merged_manifest():
    path = BUILD / "build.json"
    if not path.is_file():
        raise SystemExit(f"{path.relative_to(ROOT)} is missing: run python3 -I pipeline/build.py --merge")
    info = json.loads(path.read_text())
    if not info.get("regions"):
        raise SystemExit(f"{path.relative_to(ROOT)} is a stage manifest, not a merge: run build.py --merge")
    return info


def rings(geom):
    polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
    return polys


def centroid(geom):
    ring = rings(geom)[0][0]
    xs, ys = zip(*ring)
    return sum(xs) / len(xs), sum(ys) / len(ys)


def inside(pt, poly):
    """Even-odd test against a polygon's outer ring and holes."""
    return shapes.even_odd(pt, (e for ring in poly for e in shapes.ring_edges(ring)))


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
    """Split tracts into GROUPS by `key`; per group, the value range and median break. Tracts tied
    on `key` are split by geoid, so the groups don't depend on the tracts' order."""
    rows = sorted(rows, key=lambda r: (r[key], r.get("geoid") or ""))
    if len(rows) < GROUPS:
        return []
    out = []
    for g in range(GROUPS):
        part = rows[g * len(rows) // GROUPS:(g + 1) * len(rows) // GROUPS]
        breaks = [b for r in part for b in r["breaks"]]
        out.append({"from": part[0][key], "to": part[-1][key], "tracts": len(part),
                    "houses": len(breaks), "breakMed": round(statistics.median(breaks))})
    return out


def region_breaks(parcels_path, feats):
    """{tract index: [gap, ...]} for the houses in parcels_path, placed in feats."""
    index = TractIndex(feats)
    breaks = defaultdict(list)
    with parcels_path.open() as f:
        for line in f:
            feat = json.loads(line)
            gap = feat["properties"].get("gap")
            if gap is None:
                continue
            i = index.find(centroid(feat["geometry"]))
            if i is not None:
                breaks[i].append(gap)
    return breaks


def region_fairness(feats, breaks):
    """Add houses and breakMed to each tract (in place); the region's quintiles."""
    rows = []
    for i, f in enumerate(feats):
        p = f["properties"]
        p["houses"] = len(breaks[i])
        p["breakMed"] = round(statistics.median(breaks[i])) if breaks[i] else None
        if len(breaks[i]) >= MIN_HOUSES:
            rows.append({**p, "breaks": breaks[i]})
    return rows, {"byIncome": quintiles([r for r in rows if r["incomeOk"]], "income"),
                  "byOwnerAge": quintiles([r for r in rows if r["seniorOk"]], "senior65Pct")}


def main():
    info = merged_manifest()
    region_ids = [r for r in config.REGIONS if r in info["regions"]]
    inputs = {}
    for rid in region_ids:
        d = BUILD / rid
        for name, fix in (("parcels.ndjson", f"build.py --county {rid}"), ("tracts.geojson", f"census.py --county {rid}")):
            if not (d / name).is_file():
                raise SystemExit(f"{(d / name).relative_to(ROOT)} is missing: run python3 -I pipeline/{fix}")
        inputs[rid] = d
    all_feats, metas, regions = [], {}, {}
    for rid, d in inputs.items():
        feats = json.loads((d / "tracts.geojson").read_text())["features"]
        breaks = region_breaks(d / "parcels.ndjson", feats)
        rows, regions[rid] = region_fairness(feats, breaks)
        all_feats += feats
        metas[rid] = json.loads((d / "tracts.meta.json").read_text())
        placed = sum(len(b) for b in breaks.values())
        print(f"{rid}: {placed:,} houses placed in {len(rows)} tracts with {MIN_HOUSES}+ houses")

    SITE_DATA.mkdir(parents=True, exist_ok=True)
    (SITE_DATA / "tracts.meta.json").write_text(json.dumps({"regions": metas}, indent=2))
    (SITE_DATA / "tracts.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": all_feats}, separators=(",", ":")))
    (SITE_DATA / "fairness.json").write_text(json.dumps({
        "build": info["id"], "minHouses": MIN_HOUSES, "regions": regions,
    }, indent=1))


if __name__ == "__main__":
    main()
