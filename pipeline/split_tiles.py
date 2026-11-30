"""Split one tippecanoe .mbtiles into regional archives by each tile's z11 ancestor.

Usage: python3 -I pipeline/split_tiles.py SOURCE.mbtiles OUT_DIR
Writes OUT_DIR/<x>-<y>.mbtiles per region (XYZ x/y at REGION_ZOOM) and OUT_DIR/index.json:
  { "zoom": 11, "minzoom": 13, "maxzoom": 15, "bounds": [w,s,e,n], "archives": ["<x>-<y>", ...],
    "build": "<id from data/build/build.json, or null>" }
tiles.sh converts each regional .mbtiles to .pmtiles.
"""
import json
import math
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGION_ZOOM = 11  # small enough that every archive fits Cloudflare's 25 MiB asset limit


def build_id():
    """The id of the build.py run this archive came from (docs/county-architecture.md)."""
    path = ROOT / "data/build/build.json"
    return json.loads(path.read_text())["id"] if path.is_file() else None


def region_of(z, x, tms_y):
    y = (1 << z) - 1 - tms_y  # MBTiles rows are TMS; regions are named in XYZ
    shift = z - REGION_ZOOM
    return x >> shift, y >> shift


def tile_bounds(z, x, y):
    """[w, s, e, n] of an XYZ tile."""
    def lon(tx):
        return tx / (1 << z) * 360 - 180

    def lat(ty):
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * ty / (1 << z)))))
    return [lon(x), lat(y + 1), lon(x + 1), lat(y)]


def region_metadata(metadata, rx, ry):
    """The source metadata with bounds and center clipped to one region."""
    whole = [float(v) for v in metadata["bounds"].split(",")]
    tile = tile_bounds(REGION_ZOOM, rx, ry)
    w, s, e, n = max(whole[0], tile[0]), max(whole[1], tile[1]), min(whole[2], tile[2]), min(whole[3], tile[3])
    minzoom = metadata.get("minzoom", "0")
    return {**metadata, "bounds": f"{w:.6f},{s:.6f},{e:.6f},{n:.6f}",
            "center": f"{(w + e) / 2:.6f},{(s + n) / 2:.6f},{minzoom}"}


def open_region(path, metadata):
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE metadata (name TEXT, value TEXT)")
    db.execute("CREATE TABLE tiles (zoom_level INTEGER, tile_column INTEGER, tile_row INTEGER, tile_data BLOB)")
    db.execute("CREATE UNIQUE INDEX tile_index ON tiles (zoom_level, tile_column, tile_row)")
    db.executemany("INSERT INTO metadata VALUES (?, ?)", metadata.items())
    return db


def split(source, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    metadata = dict(src.execute("SELECT name, value FROM metadata"))
    zooms = [z for (z,) in src.execute("SELECT DISTINCT zoom_level FROM tiles ORDER BY 1")]
    if min(zooms) < REGION_ZOOM:
        raise SystemExit(f"tiles below z{REGION_ZOOM} have no single regional ancestor")
    regions = {}
    rows = src.execute("SELECT zoom_level, tile_column, tile_row, tile_data FROM tiles")
    for z, x, row, data in rows:
        rx, ry = region_of(z, x, row)
        name = f"{rx}-{ry}"
        if name not in regions:
            regions[name] = open_region(out_dir / f"{name}.mbtiles", region_metadata(metadata, rx, ry))
        regions[name].execute("INSERT INTO tiles VALUES (?, ?, ?, ?)", (z, x, row, data))
    for db in regions.values():
        db.commit()
        db.close()
    index = {"zoom": REGION_ZOOM, "minzoom": min(zooms), "maxzoom": max(zooms),
             "bounds": [float(v) for v in metadata["bounds"].split(",")],
             "archives": sorted(regions, key=lambda n: tuple(map(int, n.split("-")))),
             "build": build_id()}
    (out_dir / "index.json").write_text(json.dumps(index, separators=(",", ":")))
    print(f"{len(regions)} regions", file=sys.stderr)


if __name__ == "__main__":
    split(Path(sys.argv[1]), Path(sys.argv[2]))
