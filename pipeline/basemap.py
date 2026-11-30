"""Download the basemap the site serves itself: OpenMapTiles vector tiles (from OpenFreeMap),
terrarium elevation for the hillshade (AWS Terrain Tiles) and the glyphs its labels use.

The site then has no runtime dependency on a tile server, which also lets it run where
only same-origin fetches are allowed. Output goes to site/data/; the style that reads it
is site/style/basemap.json.

Usage: python3 -I pipeline/basemap.py   (after pipeline/build.py)
"""
import gzip
import json
import math
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PARCELS = ROOT / "data/build/parcels.geojson"
STYLE = ROOT / "site/style/basemap.json"
OUT = ROOT / "site/data"

VECTOR_TILEJSON = "https://tiles.openfreemap.org/planet"
VECTOR_ZOOMS = range(11, 15)  # the map's minZoom is 11; OpenMapTiles stops at 14 and overzooms
TERRAIN = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
TERRAIN_ZOOMS = range(9, 13)  # hillshade starts at z9; beyond 12 the relief barely changes here
GLYPHS = "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf"
GLYPH_RANGES = ["0-255", "256-511", "8192-8447"]  # Latin, Latin Extended, punctuation

# Label fields basemap.json reads; every other translated name is dropped to keep tiles small.
NAME_FIELDS = {"name", "name_en", "name_int", "name:latin", "name:nonlatin"}

PAD = 0.04  # degrees of basemap around the parcels, so panning past the edge isn't blank
ATTRIBUTION = {
    "openmaptiles": '<a href="https://openfreemap.org" target="_blank">OpenFreeMap</a> '
                    '<a href="https://www.openmaptiles.org/" target="_blank">&copy; OpenMapTiles</a> '
                    'Data from <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a>',
    "terrain": '<a href="https://registry.opendata.aws/terrain-tiles/" target="_blank">Terrain Tiles</a> '
               '(Mapzen, AWS Open Data)',
}


def get(url, tries=4):
    req = urllib.request.Request(url, headers={"User-Agent": "same-street-basemap/1.0"})
    for i in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(2 ** i)


def area_bounds():
    """Bounds of the parcels, trimmed of the few stray far-off lots, plus PAD."""
    xs, ys = [], []
    for f in json.loads(PARCELS.read_text())["features"]:
        geom = f["geometry"]
        ring = geom["coordinates"][0] if geom["type"] == "Polygon" else geom["coordinates"][0][0]
        xs.append(ring[0][0])
        ys.append(ring[0][1])
    xs.sort()
    ys.sort()
    lo, hi = int(len(xs) * 0.001), int(len(xs) * 0.999)
    return [xs[lo] - PAD, ys[lo] - PAD, xs[hi] + PAD, ys[hi] + PAD]


def tile_range(bounds, z):
    w, s, e, n = bounds
    def xy(lon, lat):
        k = 2 ** z
        x = int((lon + 180) / 360 * k)
        y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * k)
        return x, y
    x0, y0 = xy(w, n)
    x1, y1 = xy(e, s)
    return [(z, x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]


def write_pmtiles(path, tiles, metadata, layers=(), exclude=()):
    """tiles: {(z, x, y): bytes}. Packs an MBTiles file and converts it to PMTiles. For vector
    tiles, keeps only `layers` and drops the `exclude` attributes (via tile-join)."""
    with tempfile.TemporaryDirectory() as tmp:
        mb = Path(tmp) / "tiles.mbtiles"
        db = sqlite3.connect(mb)
        db.execute("CREATE TABLE metadata (name TEXT, value TEXT)")
        db.execute("CREATE TABLE tiles (zoom_level INTEGER, tile_column INTEGER, tile_row INTEGER, tile_data BLOB)")
        db.executemany("INSERT INTO metadata VALUES (?, ?)", [(k, str(v)) for k, v in metadata.items()])
        db.executemany("INSERT INTO tiles VALUES (?, ?, ?, ?)",
                       [(z, x, 2 ** z - 1 - y, data) for (z, x, y), data in tiles.items()])
        db.commit()
        db.close()
        if layers or exclude:
            args = [f"--layer={name}" for name in layers] + [a for field in exclude for a in ("-x", field)]
            subprocess.run(["tile-join", "-f", "-q", "-pk", "-o", str(path), *args, str(mb)], check=True)
        else:
            subprocess.run(["pmtiles", "convert", str(mb), str(path)], check=True, capture_output=True)
    print(f"{path.relative_to(ROOT)}: {len(tiles)} tiles, {path.stat().st_size / 1e6:.1f} MB")


def fetch_all(template, keys):
    tiles = {}
    for i, (z, x, y) in enumerate(keys, 1):
        tiles[(z, x, y)] = get(template.format(z=z, x=x, y=y))
        if i % 100 == 0:
            print(f"  {i}/{len(keys)}", file=sys.stderr)
    return tiles


def meta(bounds, zooms, fmt, **extra):
    w, s, e, n = bounds
    return {"format": fmt, "minzoom": zooms.start, "maxzoom": zooms.stop - 1,
            "bounds": f"{w},{s},{e},{n}", "center": f"{(w + e) / 2},{(s + n) / 2},{zooms.start}", **extra}


def style_layers():
    """Source layers basemap.json draws; the rest of OpenMapTiles is left out."""
    style = json.loads(STYLE.read_text())
    return sorted({l["source-layer"] for l in style["layers"] if l.get("source") == "openmaptiles"})


def vector(bounds):
    tilejson = json.loads(get(VECTOR_TILEJSON))
    keys = [t for z in VECTOR_ZOOMS for t in tile_range(bounds, z)]
    tiles = fetch_all(tilejson["tiles"][0], keys)
    # MBTiles vector tiles are stored gzipped.
    tiles = {k: v if v[:2] == b"\x1f\x8b" else gzip.compress(v) for k, v in tiles.items()}
    fields = {f for layer in tilejson["vector_layers"] for f in layer["fields"]}
    unused = sorted(f for f in fields if f.startswith(("name:", "name_")) and f not in NAME_FIELDS)
    write_pmtiles(OUT / "basemap.pmtiles", tiles, meta(
        bounds, VECTOR_ZOOMS, "pbf", name="OpenMapTiles", attribution=ATTRIBUTION["openmaptiles"],
        json=json.dumps({"vector_layers": tilejson["vector_layers"]})), layers=style_layers(), exclude=unused)


def terrain(bounds):
    keys = [t for z in TERRAIN_ZOOMS for t in tile_range(bounds, z)]
    write_pmtiles(OUT / "terrain.pmtiles", fetch_all(TERRAIN, keys), meta(
        bounds, TERRAIN_ZOOMS, "png", name="Terrarium", attribution=ATTRIBUTION["terrain"]))


def glyphs():
    style = json.loads(STYLE.read_text())
    stacks = {", ".join(l["layout"]["text-font"]) for l in style["layers"] if "text-font" in l.get("layout", {})}
    for stack in sorted(stacks):
        folder = OUT / "fonts" / stack
        folder.mkdir(parents=True, exist_ok=True)
        for r in GLYPH_RANGES:
            (folder / f"{r}.pbf").write_bytes(get(GLYPHS.format(fontstack=urllib.parse.quote(stack), range=r)))
    print(f"site/data/fonts: {len(stacks)} font stacks x {len(GLYPH_RANGES)} ranges")


if __name__ == "__main__":
    b = area_bounds()
    print("bounds", [round(v, 4) for v in b])
    vector(b)
    terrain(b)
    glyphs()
