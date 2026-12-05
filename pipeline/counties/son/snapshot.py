"""An archive copy of one public ArcGIS feature layer: every field of every row with its geometry,
kept as the server answered, so a later build reads the same data the first one did.

Written without any Sonoma constant: it takes a layer URL and a directory, so it can move to a
shared module (docs/improve/012-shared-arcgis-snapshot.md). Requests go through pipeline/arcgis.py.

Layout under `out`:
  layer.json, service.json, metadata.xml   the layer's and the service's descriptions as served
  pages/oid-NNNNNNNNN.json.gz              one Esri JSON query answer per OBJECTID window
  manifest.json                            the fetch times, the server's returnCountOnly, each page

A page already on disk that parses and holds its window's row count is kept, so a rerun resumes.
Once manifest.json is written and its pages are on disk, snapshot() returns without touching the
network: an archive is never refreshed in place (move it aside to take a new one). The layer's
newest edit stamps (`edit_fields`) are read before and after; a change in between refuses the
archive, since its pages would mix two versions.
"""
import gzip
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import arcgis
import net

PAUSE = 0.5   # seconds between requests: one request at a time, politely
RETRY = {"timeout": 300, "tries": 7, "wait": 2}  # net.get's: 2, 4, 8... s between tries


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def count(layer, where="1=1"):
    return arcgis.count(f"{layer}/query", where, **RETRY)


def stats(layer, specs):
    return arcgis.stats(f"{layer}/query", specs, **RETRY)


def page_path(out, lo):
    return out / "pages" / f"oid-{lo:09d}.json.gz"


def page_rows(p):
    try:
        with gzip.open(p, "rt") as f:
            return len(json.load(f)["features"])
    except Exception:
        return None


def complete(out):
    """True when manifest.json exists and every page it lists is on disk."""
    manifest = out / "manifest.json"
    if not manifest.exists():
        return False
    return all((out / "pages" / p["file"]).exists() for p in json.loads(manifest.read_text())["pages"])


def fetch(layer, out, *, page=2000, out_sr=4326, edit_fields=(), extra=None):
    """Archive every row of `layer` (a .../FeatureServer/N URL) under `out` (a Path). Rows come
    `page` OBJECTIDs at a time (the layer's maxRecordCount), geometry in `out_sr` at the server's
    full precision. `extra` is merged into the manifest (credit, terms read)."""
    if complete(out):
        log(f"snapshot: {out} complete (manifest.json); not refetched")
        return json.loads((out / "manifest.json").read_text())
    (out / "pages").mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    info = arcgis.query(layer, {"f": "json"}, **RETRY)
    service = arcgis.query(layer.rsplit("/", 1)[0], {"f": "json"}, **RETRY)
    (out / "layer.json").write_text(json.dumps(info, indent=1, ensure_ascii=False))
    (out / "service.json").write_text(json.dumps(service, indent=1, ensure_ascii=False))
    (out / "metadata.xml").write_bytes(net.get(f"{layer.rsplit('/', 1)[0]}/info/metadata", {"f": "json"}, **RETRY))
    oid = info["objectIdField"]
    specs = [("min", oid, "oid_min"), ("max", oid, "oid_max")] + [("max", f, f"max_{f}") for f in edit_fields]
    before = stats(layer, specs)
    total = count(layer)
    log(f"snapshot: {total:,} rows, {oid} {before['oid_min']}..{before['oid_max']}")
    pages, n = [], 0
    for lo in range(before["oid_min"], before["oid_max"] + 1, page):
        hi = min(lo + page - 1, before["oid_max"])
        where = f"{oid} >= {lo} AND {oid} <= {hi}"
        p = page_path(out, lo)
        expected = count(layer, where)
        rows = page_rows(p) if p.exists() else None
        if rows != expected:
            time.sleep(PAUSE)
            data = arcgis.query(f"{layer}/query", {"where": where, "outFields": "*", "returnGeometry": "true",
                                                   "outSR": out_sr, "orderByFields": oid, "f": "json"},
                                post=True, **RETRY)
            if data.get("exceededTransferLimit") or len(data["features"]) != expected:
                raise SystemExit(f"snapshot: {where} returned {len(data['features'])} rows, expected {expected}")
            part = p.with_name(p.name + ".part")
            with gzip.open(part, "wt") as f:
                json.dump(data, f, separators=(",", ":"))
            os.replace(part, p)
            rows = expected
        pages.append({"file": p.name, "oid_from": lo, "oid_to": hi, "rows": rows})
        n += rows
        time.sleep(PAUSE)
        if len(pages) % 10 == 0:
            log(f"  {n:,}/{total:,}")
    after = stats(layer, specs)
    if n != total or count(layer) != total or after != before:
        raise SystemExit(f"snapshot: {n:,} rows on disk, the layer counts {total:,}; stamps {before} -> {after}."
                         f" Delete {out}/pages and fetch again")
    manifest = {
        "source": layer, "fetched_started": started,
        "fetched_finished": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "returnCountOnly": total, "rows": n, "outSR": out_sr,
        "nativeSpatialReference": info.get("extent", {}).get("spatialReference"),
        "editStamps": {k: v for k, v in before.items() if k.startswith("max_")},
        "fields": [{k: f.get(k) for k in ("name", "type", "alias", "length")} for f in info["fields"]],
        **(extra or {}),
        "pages": pages,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
    log(f"snapshot: {n:,} rows verified against returnCountOnly")
    return manifest


def features(out):
    """Every archived feature ({"attributes", "geometry"}), page by page in OBJECTID order."""
    manifest = json.loads((Path(out) / "manifest.json").read_text())
    for p in manifest["pages"]:
        with gzip.open(Path(out) / "pages" / p["file"], "rt") as f:
            yield from json.load(f)["features"]


# ---------- Esri JSON polygons as GeoJSON ----------

def signed_area(ring):
    """Twice the ring's signed area: positive counter-clockwise (lon/lat axes)."""
    return sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]))


def _inside(pt, ring):
    x, y = pt
    hit = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def geojson_geometry(esri, nd=6):
    """An Esri JSON polygon ({"rings": [...]}) as a GeoJSON Polygon or MultiPolygon with coordinates
    rounded to `nd` decimals, rings wound as RFC 7946 has them (outer counter-clockwise). Esri winds
    outer rings clockwise and holes counter-clockwise; a hole joins the outer ring that holds its
    first vertex. None for an empty geometry."""
    rings = [[(round(x, nd), round(y, nd)) for x, y, *_ in ring] for ring in (esri or {}).get("rings", [])]
    rings = [r for r in rings if len(r) >= 4]
    outers = [r for r in rings if signed_area(r) < 0]
    holes = [r for r in rings if signed_area(r) >= 0]
    if not outers:  # wound the other way throughout: treat every ring as an outer ring
        outers, holes = holes, []
    polys = [[o[::-1]] for o in outers]
    for h in holes:
        home = next((p for p in polys if _inside(h[0], p[0])), None)
        if home is None:
            polys.append([h])  # a stray counter-clockwise ring: an outer ring of its own
        else:
            home.append(h[::-1])
    coords = [[[list(pt) for pt in ring] for ring in poly] for poly in polys]
    if not coords:
        return None
    return {"type": "Polygon", "coordinates": coords[0]} if len(coords) == 1 else \
        {"type": "MultiPolygon", "coordinates": coords}
