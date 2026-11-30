"""Census tract context layer for the map.

Run:  python3 -I pipeline/census.py [--refresh]

Inputs
  data/build/parcels.geojson    built parcels; defines the study area
  Census Reporter API           ACS 5-year tables B25038 + B25003 for all LA
                                County tracts (no API key needed)
  Census TIGERweb (ACS 2024)    tract polygons as GeoJSON

Downloads are cached (untrusted data) in data/raw/census/; --refresh refetches.

Study area: tracts whose centroid lies in the parcel bounding box AND that
contain at least MIN_PARCELS parcel centroids.

Outputs
  site/data/tracts.geojson   one feature per tract with geoid, name, prePct,
                             renterPct, owners, households, preOk, renterOk
  site/data/tracts.meta.json release, tables, fetch date, source URLs

Shares are neighborhood context only:
  prePct     = B25038_008 / B25038_002  (owners who moved in 1989 or earlier)
  renterPct  = B25003_003 / B25003_001  (renter share of occupied households)
A share is "ok" when its denominator >= MIN_DENOM and its CV <= MAX_CV.
"""
import json
import math
import statistics
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PARCELS = ROOT / "data/build/parcels.geojson"
RAW = ROOT / "data/raw/census"
OUT = ROOT / "site/data/tracts.geojson"
META = ROOT / "site/data/tracts.meta.json"

FETCH_DATE = "2026-11-29"
CR_URL = ("https://api.censusreporter.org/1.0/data/show/latest"
          "?table_ids=B25038,B25003&geo_ids=140%7C05000US06037")
TIGER_URL = ("https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/"
             "tigerWMS_ACS2024/MapServer/8/query")
TABLES = ["B25038", "B25003"]
EXPECTED_YEARS = "2020-2024"

MIN_PARCELS = 50
MIN_DENOM = 50
MAX_CV = 30.0
Z90 = 1.645
PAGE = 100
DECIMALS = 5
UA = {"User-Agent": "la-city-map-census/1.0"}


# ---------- download ----------

def http_get(url, timeout=120):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def cached_json(name, fetch, refresh):
    """Return JSON from data/raw/census/<name>, fetching it first if needed."""
    path = RAW / name
    if refresh or not path.exists():
        RAW.mkdir(parents=True, exist_ok=True)
        path.write_bytes(json.dumps(fetch()).encode())
    return json.loads(path.read_text())


def fetch_acs():
    return json.loads(http_get(CR_URL))


def fetch_tiger(bbox):
    """Page through TIGERweb tracts intersecting bbox (minx, miny, maxx, maxy)."""
    feats, offset = [], 0
    while True:
        q = {
            "where": "STATE='06' AND COUNTY='037'",
            "geometry": ",".join(map(str, bbox)),
            "geometryType": "esriGeometryEnvelope",
            "inSR": "4326", "outSR": "4326",
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": "GEOID,BASENAME",
            "orderByFields": "GEOID",
            "resultOffset": offset, "resultRecordCount": PAGE,
            "f": "geojson",
        }
        page = json.loads(http_get(TIGER_URL + "?" + urllib.parse.urlencode(q)))
        got = page.get("features", [])
        feats += got
        if len(got) < PAGE:
            return {"type": "FeatureCollection", "features": feats}
        offset += PAGE


# ---------- geometry ----------

def polygons(geom):
    return [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]


def parcel_points(path):
    """Yield one representative point (vertex mean of outer ring) per parcel."""
    for f in json.loads(path.read_text())["features"]:
        ring = polygons(f["geometry"])[0][0][:-1]
        yield (sum(p[0] for p in ring) / len(ring),
               sum(p[1] for p in ring) / len(ring))


def bbox_of(points):
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs), max(ys)


def in_bbox(pt, bb):
    return bb[0] <= pt[0] <= bb[2] and bb[1] <= pt[1] <= bb[3]


def ring_contains(ring, pt):
    x, y = pt
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][:2]
        xj, yj = ring[j][:2]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def geom_contains(geom, pt):
    for poly in polygons(geom):
        if ring_contains(poly[0], pt) and not any(ring_contains(h, pt) for h in poly[1:]):
            return True
    return False


def centroid(geom):
    """Area-weighted centroid of the outer rings."""
    a_sum = cx = cy = 0.0
    for poly in polygons(geom):
        ring = poly[0]
        for (x0, y0), (x1, y1) in zip(ring, ring[1:]):
            cross = x0 * y1 - x1 * y0
            a_sum += cross
            cx += (x0 + x1) * cross
            cy += (y0 + y1) * cross
    return (cx / (3 * a_sum), cy / (3 * a_sum)) if a_sum else (0.0, 0.0)


def round_ring(ring):
    out = []
    for x, y in ring:
        p = [round(x, DECIMALS), round(y, DECIMALS)]
        if not out or p != out[-1]:
            out.append(p)
    return out


def simplify_geom(geom):
    polys = [[round_ring(r) for r in poly] for poly in polygons(geom)]
    polys = [[r for r in poly if len(r) >= 4] for poly in polys]
    polys = [p for p in polys if p]
    if len(polys) == 1:
        return {"type": "Polygon", "coordinates": polys[0]}
    return {"type": "MultiPolygon", "coordinates": polys}


# ---------- study area ----------

def select_tracts(tracts, points):
    """Tracts with centroid in the parcel bbox and >= MIN_PARCELS parcel points."""
    bb = bbox_of(points)
    kept = []
    for f in tracts["features"]:
        geom = f["geometry"]
        if not in_bbox(centroid(geom), bb):
            continue
        tb = bbox_of([p for poly in polygons(geom) for p in poly[0]])
        n = sum(1 for p in points if in_bbox(p, tb) and geom_contains(geom, p))
        if n >= MIN_PARCELS:
            kept.append(f)
    return kept


# ---------- ACS statistics ----------

def moe_proportion(x, y, moe_x, moe_y):
    """ACS handbook MOE for a proportion X/Y where X is a subset of Y."""
    p = x / y
    radicand = moe_x ** 2 - p ** 2 * moe_y ** 2
    if radicand < 0:
        radicand = moe_x ** 2 + p ** 2 * moe_y ** 2  # ratio formula fallback
    return math.sqrt(radicand) / y


def share(est, err, num_id, den_id):
    """Return (pct, denominator, ok) for num/den; pct None if den is 0."""
    x, y = est[num_id], est[den_id]
    if not y:
        return None, 0, False
    p = x / y
    if not p:
        return 0, int(y), False  # CV undefined at zero
    moe = moe_proportion(x, y, err[num_id], err[den_id])
    cv = (moe / Z90) / p * 100
    return round(p * 100), int(y), y >= MIN_DENOM and cv <= MAX_CV


def tract_stats(acs_row):
    t38, t03 = acs_row["B25038"], acs_row["B25003"]
    pre, owners, pre_ok = share(t38["estimate"], t38["error"], "B25038008", "B25038002")
    rent, households, rent_ok = share(t03["estimate"], t03["error"], "B25003003", "B25003001")
    return {"prePct": pre, "renterPct": rent, "owners": owners,
            "households": households, "preOk": pre_ok, "renterOk": rent_ok}


# ---------- build ----------

def build_feature(tract, acs):
    p = tract["properties"]
    geoid = p["GEOID"]
    row = acs["data"].get("14000US" + geoid)
    if row is None:
        raise SystemExit(f"No ACS row for tract {geoid}")
    props = {"geoid": geoid, "name": f"Tract {p['BASENAME']}", **tract_stats(row)}
    return {"type": "Feature", "properties": props,
            "geometry": simplify_geom(tract["geometry"])}


def check_release(acs):
    rel = acs["release"]
    if rel.get("years") != EXPECTED_YEARS:
        raise SystemExit(f"Unexpected ACS release: {rel}")
    cols = acs["tables"]["B25038"]["columns"]
    assert cols["B25038008"]["name"] == "Moved in 1989 or earlier"
    assert cols["B25038002"]["name"].startswith("Owner occupied")
    return rel


def summarize(feats):
    for key in ("prePct", "renterPct"):
        v = [f["properties"][key] for f in feats if f["properties"][key] is not None]
        print(f"{key}: min {min(v)} median {statistics.median(v)} max {max(v)}")
    for key in ("preOk", "renterOk"):
        print(f"{key} false: {sum(not f['properties'][key] for f in feats)}")


def main():
    refresh = "--refresh" in sys.argv
    points = list(parcel_points(PARCELS))
    bb = bbox_of(points)
    acs = cached_json("acs_la_tracts.json", fetch_acs, refresh)
    release = check_release(acs)
    tiger = cached_json("tiger_tracts.geojson", lambda: fetch_tiger(bb), refresh)

    chosen = select_tracts(tiger, points)
    feats = [build_feature(t, acs) for t in sorted(chosen, key=lambda t: t["properties"]["GEOID"])]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"type": "FeatureCollection", "features": feats},
                              separators=(",", ":")))
    META.write_text(json.dumps({
        "release": release, "tables": TABLES, "fetched": FETCH_DATE,
        "boundaries": "TIGERweb ACS 2024 vintage, layer 8 (Census Tracts)",
        "sources": [CR_URL, TIGER_URL],
        "rules": {"minDenominator": MIN_DENOM, "maxCvPct": MAX_CV, "z": Z90},
    }, indent=2))
    print(f"{len(feats)} tracts, {OUT.stat().st_size} bytes")
    summarize(feats)


if __name__ == "__main__":
    main()
