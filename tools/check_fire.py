"""Check the burned-lot rule (pipeline/fire.py) against CAL FIRE's damage inspections (DINS).

Usage: python3 -I tools/check_fire.py [data/build/la/parcels.ndjson]

Joins each inspected structure (config.DINS_FILE, from pipeline/fetch.py --county la --only dins) to the drawn
parcel that holds it and prints, per fire: how many burned lots were inspected and how many of
those had a destroyed structure, and how many parcels with a destroyed structure are not burned
lots, by kind. Reads only the build output and the raw fire files.
"""
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
from counties.la import config  # noqa: E402
import fire  # noqa: E402
import shapes  # noqa: E402

CELL = 0.002  # degrees: the grid parcels are indexed on
FIRST_POINT = re.compile(r'"coordinates":\[+(-?[\d.]+),(-?[\d.]+)')


def destroyed(damage):
    return damage.startswith("Destroyed")


def polygons(geometry):
    return geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]


def parcels_near(path, bbox):
    """{grid cell: [(props, edges)]} for the drawn parcels with a vertex near bbox."""
    w, s, e, n = bbox
    grid = defaultdict(list)
    with path.open() as lines:
        for line in lines:
            m = FIRST_POINT.search(line)
            if not m or not (w <= float(m[1]) <= e and s <= float(m[2]) <= n):
                continue
            f = json.loads(line)
            rings = [ring for poly in polygons(f["geometry"]) for ring in poly]
            edges = [edge for ring in rings for edge in shapes.ring_edges(ring)]
            xs = [x for ring in rings for x, _ in ring]
            ys = [y for ring in rings for _, y in ring]
            entry = (f["properties"], edges)
            for gx in range(int(min(xs) // CELL), int(max(xs) // CELL) + 1):
                for gy in range(int(min(ys) // CELL), int(max(ys) // CELL) + 1):
                    grid[gx, gy].append(entry)
    return grid


def parcel_at(grid, pt):
    return next((props for props, edges in grid.get((int(pt[0] // CELL), int(pt[1] // CELL)), ())
                 if shapes.even_odd(pt, edges)), None)


def main(path):
    perimeters = fire.Perimeters.load(ROOT / config.FIRE_FILE, config.FIRES)
    boxes = [p.bbox for p in perimeters.perimeters]
    pad = 0.01
    bbox = (min(b[0] for b in boxes) - pad, min(b[1] for b in boxes) - pad,
            max(b[2] for b in boxes) + pad, max(b[3] for b in boxes) + pad)
    grid = parcels_near(path, bbox)

    damage = defaultdict(list)  # id(props) -> the damage of each structure on that parcel
    for f in json.loads((ROOT / config.DINS_FILE).read_text())["features"]:
        props = parcel_at(grid, tuple(f["geometry"]["coordinates"][:2]))
        if props is not None:
            damage[id(props)].append(f["properties"]["DAMAGE"])

    burned, inspected, hit, missed = Counter(), Counter(), Counter(), Counter()
    seen = set()  # a parcel spanning grid cells is listed in each
    for cell in grid.values():
        for props, _ in cell:
            if id(props) in seen:
                continue
            seen.add(id(props))
            name = props.get("burned")
            lost = any(map(destroyed, damage.get(id(props), ())))
            if name:
                burned[name] += 1
                if id(props) in damage:
                    inspected[name] += 1
                    hit[name] += lost
            elif lost:
                missed[props["kind"]] += 1

    for name in config.FIRES.values():
        share = hit[name] / inspected[name] if inspected[name] else 0
        print(f"{name}: {burned[name]:,} burned lots, {inspected[name]:,} inspected, "
              f"{hit[name]:,} with a destroyed structure ({share:.1%})")
    total_i, total_h = sum(inspected.values()), sum(hit.values())
    print(f"all: {total_h:,} of {total_i:,} inspected burned lots had a destroyed structure ({total_h / total_i:.1%})")
    print("parcels with a destroyed structure that are not burned lots, by kind: "
          + ", ".join(f"{k} {v:,}" for k, v in sorted(missed.items())))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data/build/la/parcels.ndjson")
