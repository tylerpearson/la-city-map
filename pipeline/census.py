"""Census tract context layer for the map.

Run:  python3 -I pipeline/census.py [--refresh]

Inputs
  Census Reporter API           ACS 5-year tables B25038, B25003, B25007 and
                                B19013 for all LA
                                County tracts (no API key needed)
  Census TIGERweb (ACS 2024)    LA County (FIPS 06037) tract polygons as GeoJSON

Downloads are cached (untrusted data) in data/raw/census/; --refresh refetches.

Coverage: every LA County tract with land. Water-only tracts (no land area,
no households) are left out so the ocean isn't drawn as "no data".

Outputs
  site/data/tracts.geojson   one feature per tract with geoid, name, prePct,
                             renterPct, owners, households, preOk, renterOk,
                             senior65Pct, seniorOk, income, incomeOk;
                             geometry simplified to TOLERANCE and rounded
  site/data/tracts.meta.json release, tables, fetch date, source URLs

Shares are neighborhood context only:
  prePct     = B25038_008 / B25038_002  (owners who moved in 1989 or earlier)
  renterPct  = B25003_003 / B25003_001  (renter share of occupied households)
  senior65Pct = B25007_009..011 / B25007_002  (owner householders aged 65+)
  income     = B19013_001  (median household income, dollars)
A share is "ok" when its denominator >= MIN_DENOM and its CV <= MAX_CV; the median
income is "ok" when its CV <= MAX_CV.
"""
import datetime
import json
import math
import statistics
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data/raw/census"
ACS_CACHE = "acs_la_tracts_v2.json"  # bump when TABLES changes
TIGER_CACHE = "tiger_county_tracts.geojson"
OUT = ROOT / "site/data/tracts.geojson"
META = ROOT / "site/data/tracts.meta.json"

STATE_FIPS, COUNTY_FIPS = "06", "037"
TABLES = ["B25038", "B25003", "B25007", "B19013"]
CR_URL = ("https://api.censusreporter.org/1.0/data/show/latest"
          f"?table_ids={','.join(TABLES)}&geo_ids=140%7C05000US{STATE_FIPS}{COUNTY_FIPS}")
TIGER_URL = ("https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/"
             "tigerWMS_ACS2024/MapServer/8/query")
EXPECTED_YEARS = "2020-2024"

MIN_DENOM = 50
MAX_CV = 30.0
Z90 = 1.645
PAGE = 500
DECIMALS = 5        # ~1 m
TOLERANCE = 0.00005  # degrees, ~5 m: below what a tract fill shows
UA = {"User-Agent": "la-city-map-census/1.0"}


# ---------- download ----------

def http_get(url, timeout=120):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def cached_json(name, fetch, refresh):
    """Return (JSON, fetch date) from data/raw/census/<name>, fetching it first if needed."""
    path = RAW / name
    if refresh or not path.exists():
        RAW.mkdir(parents=True, exist_ok=True)
        path.write_bytes(json.dumps(fetch()).encode())
    fetched = datetime.date.fromtimestamp(path.stat().st_mtime).isoformat()
    return json.loads(path.read_text()), fetched


def fetch_acs():
    return json.loads(http_get(CR_URL))


def fetch_tiger():
    """Page through every TIGERweb tract in the county."""
    feats, offset = [], 0
    while True:
        q = {
            "where": f"STATE='{STATE_FIPS}' AND COUNTY='{COUNTY_FIPS}'",
            "outSR": "4326",
            "outFields": "GEOID,BASENAME,AREALAND",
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


def seg_dist2(p, a, b):
    """Squared distance from point p to segment ab."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx == dy == 0:
        return (p[0] - a[0]) ** 2 + (p[1] - a[1]) ** 2
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return (p[0] - a[0] - t * dx) ** 2 + (p[1] - a[1] - t * dy) ** 2


def douglas_peucker(points, tol):
    """Keep the endpoints and every vertex farther than tol from the simplified line."""
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack, tol2 = [(0, len(points) - 1)], tol * tol
    while stack:
        lo, hi = stack.pop()
        best, idx = tol2, None
        for i in range(lo + 1, hi):
            d = seg_dist2(points[i], points[lo], points[hi])
            if d > best:
                best, idx = d, i
        if idx is not None:
            keep[idx] = True
            stack += [(lo, idx), (idx, hi)]
    return [p for p, k in zip(points, keep) if k]


def light_ring(ring):
    """Simplify a closed ring, then round and drop repeated vertices.
    Returns None when the ring collapses below a closed triangle."""
    out = []
    for x, y in douglas_peucker([tuple(p[:2]) for p in ring], TOLERANCE):
        p = [round(x, DECIMALS), round(y, DECIMALS)]
        if not out or p != out[-1]:
            out.append(p)
    return out if len(out) >= 4 else None


def light_geom(geom):
    """Lighter copy of a tract geometry. A polygon whose outer ring collapses is
    dropped with its holes; a collapsed hole is just dropped."""
    polys = []
    for poly in polygons(geom):
        outer = light_ring(poly[0])
        if outer:
            polys.append([outer] + [h for h in map(light_ring, poly[1:]) if h])
    if len(polys) == 1:
        return {"type": "Polygon", "coordinates": polys[0]}
    return {"type": "MultiPolygon", "coordinates": polys}


# ---------- ACS statistics ----------

def moe_proportion(x, y, moe_x, moe_y):
    """ACS handbook MOE for a proportion X/Y where X is a subset of Y."""
    p = x / y
    radicand = moe_x ** 2 - p ** 2 * moe_y ** 2
    if radicand < 0:
        radicand = moe_x ** 2 + p ** 2 * moe_y ** 2  # ratio formula fallback
    return math.sqrt(radicand) / y


def share(est, err, num_ids, den_id):
    """Return (pct, denominator, ok) for sum(num_ids)/den; pct None if den is 0. The MOE of
    a sum of estimates is the root of the summed squared MOEs (ACS handbook)."""
    num_ids = [num_ids] if isinstance(num_ids, str) else num_ids
    x, y = sum(est[i] for i in num_ids), est[den_id]
    if not y:
        return None, 0, False
    p = x / y
    if not p:
        return 0, int(y), False  # CV undefined at zero
    moe_x = math.sqrt(sum(err[i] ** 2 for i in num_ids))
    moe = moe_proportion(x, y, moe_x, err[den_id])
    cv = (moe / Z90) / p * 100
    return round(p * 100), int(y), y >= MIN_DENOM and cv <= MAX_CV


def median_value(est, err, col):
    """Return (value, ok) for an ACS median; value None when suppressed."""
    v, moe = est.get(col), err.get(col)
    if v is None or v <= 0:
        return None, False
    return int(v), moe is not None and moe >= 0 and (moe / Z90) / v * 100 <= MAX_CV


def tract_stats(acs_row):
    t38, t03, t07, t13 = (acs_row[t] for t in TABLES)
    pre, owners, pre_ok = share(t38["estimate"], t38["error"], "B25038008", "B25038002")
    rent, households, rent_ok = share(t03["estimate"], t03["error"], "B25003003", "B25003001")
    senior, _, senior_ok = share(t07["estimate"], t07["error"],
                                 ["B25007009", "B25007010", "B25007011"], "B25007002")
    income, income_ok = median_value(t13["estimate"], t13["error"], "B19013001")
    return {"prePct": pre, "renterPct": rent, "owners": owners,
            "households": households, "preOk": pre_ok, "renterOk": rent_ok,
            "senior65Pct": senior, "seniorOk": senior_ok, "income": income, "incomeOk": income_ok}


# ---------- build ----------

def land_tracts(tiger):
    """County tracts with land, sorted by GEOID."""
    kept = [f for f in tiger["features"] if f["properties"]["AREALAND"]]
    return sorted(kept, key=lambda f: f["properties"]["GEOID"])


def build_feature(tract, acs):
    p = tract["properties"]
    geoid = p["GEOID"]
    row = acs["data"].get("14000US" + geoid)
    if row is None:
        raise SystemExit(f"No ACS row for tract {geoid}")
    props = {"geoid": geoid, "name": f"Tract {p['BASENAME']}", **tract_stats(row)}
    return {"type": "Feature", "properties": props, "geometry": light_geom(tract["geometry"])}


def check_release(acs):
    rel = acs["release"]
    if rel.get("years") != EXPECTED_YEARS:
        raise SystemExit(f"Unexpected ACS release: {rel}")
    cols = acs["tables"]["B25038"]["columns"]
    assert cols["B25038008"]["name"] == "Moved in 1989 or earlier"
    assert cols["B25038002"]["name"].startswith("Owner occupied")
    age = acs["tables"]["B25007"]["columns"]
    assert age["B25007002"]["name"].startswith("Owner occupied")
    assert [age[c]["name"] for c in ("B25007009", "B25007010", "B25007011")] == [
        "Householder 65 to 74 years", "Householder 75 to 84 years", "Householder 85 years and over"], age
    assert "B19013001" in acs["tables"]["B19013"]["columns"]
    return rel


def summarize(feats):
    for key in ("prePct", "renterPct", "senior65Pct", "income"):
        v = [f["properties"][key] for f in feats if f["properties"][key] is not None]
        print(f"{key}: min {min(v)} median {statistics.median(v)} max {max(v)}")
    for key in ("preOk", "renterOk", "seniorOk", "incomeOk"):
        print(f"{key} false: {sum(not f['properties'][key] for f in feats)}")


def main():
    refresh = "--refresh" in sys.argv
    acs, acs_date = cached_json(ACS_CACHE, fetch_acs, refresh)
    release = check_release(acs)
    tiger, tiger_date = cached_json(TIGER_CACHE, fetch_tiger, refresh)

    feats = [build_feature(t, acs) for t in land_tracts(tiger)]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"type": "FeatureCollection", "features": feats},
                              separators=(",", ":")))
    META.write_text(json.dumps({
        "release": release, "tables": TABLES, "fetched": max(acs_date, tiger_date),
        "boundaries": "TIGERweb ACS 2024 vintage, layer 8 (Census Tracts)",
        "sources": [CR_URL, TIGER_URL],
        "rules": {"minDenominator": MIN_DENOM, "maxCvPct": MAX_CV, "z": Z90},
    }, indent=2))
    print(f"{len(tiger['features'])} county tracts, {len(feats)} with land, "
          f"{OUT.stat().st_size} bytes")
    summarize(feats)


if __name__ == "__main__":
    main()
