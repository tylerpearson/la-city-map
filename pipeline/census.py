"""Census tract context layer for one county's region.

Run:  python3 -I pipeline/census.py --county ID [--refresh]

Inputs (the county's CountyConfig.census: state and county FIPS, cache paths)
  Census Reporter API           ACS 5-year tables B25038, B25003, B25007 and
                                B19013 for every tract in the county (no API key needed)
  Census TIGERweb (ACS 2024)    the county's tract polygons as GeoJSON

Downloads are cached (untrusted data) at the config's cache paths. A cache that exists is never
refetched unless --refresh is passed.

Coverage: every tract in the county with land. Water-only tracts (no land area,
no households) are left out so the ocean isn't drawn as "no data".

Outputs (fairness.py combines every region's into site/data/)
  data/build/<id>/tracts.geojson   one feature per tract with geoid, name, prePct,
                                   renterPct, owners, households, preOk, renterOk,
                                   senior65Pct, seniorOk, income, incomeOk, rg;
                                   geometry simplified to TOLERANCE and rounded
  data/build/<id>/tracts.meta.json release, tables, fetch date, source URLs

Shares are neighborhood context only:
  prePct     = B25038_008 / B25038_002  (owners who moved in 1989 or earlier)
  renterPct  = B25003_003 / B25003_001  (renter share of occupied households)
  senior65Pct = B25007_009..011 / B25007_002  (owner householders aged 65+)
  income     = B19013_001  (median household income, dollars)
A share is "ok" when its denominator >= MIN_DENOM and its CV <= MAX_CV; the median
income is "ok" when its CV <= MAX_CV.
"""
import argparse
import datetime
import json
import math
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import arcgis  # noqa: E402
import config  # noqa: E402
import counties  # noqa: E402
import net  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

TABLES = ["B25038", "B25003", "B25007", "B19013"]  # bump the configs' acs_cache names when this changes
CR_URL = ("https://api.censusreporter.org/1.0/data/show/latest"
          "?table_ids={tables}&geo_ids=140%7C05000US{state}{county}")
TIGER_URL = ("https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/"
             "tigerWMS_ACS2024/MapServer/8/query")
EXPECTED_YEARS = "2020-2024"

MIN_DENOM = 50
MAX_CV = 30.0
Z90 = 1.645
PAGE = 500
DECIMALS = 5        # ~1 m
TOLERANCE = 0.00005  # degrees, ~5 m: below what a tract fill shows


# ---------- download ----------

def acs_url(source):
    return CR_URL.format(tables=",".join(TABLES), state=source.state, county=source.county)


def cached_json(relative, fetch, refresh):
    """Return (JSON, fetch date) from the repo-relative cache path, fetching it first if it is
    missing (or with refresh)."""
    path = ROOT / relative
    if refresh or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".part")
        tmp.write_bytes(json.dumps(fetch()).encode())
        tmp.replace(path)
    fetched = datetime.date.fromtimestamp(path.stat().st_mtime).isoformat()
    return json.loads(path.read_text()), fetched


def fetch_acs(source):
    return net.get_json(acs_url(source))


def fetch_tiger(source):
    """Every TIGERweb tract in the county, paged until the server holds none back, then checked
    against its count."""
    where = f"STATE='{source.state}' AND COUNTY='{source.county}'"
    want = arcgis.count(TIGER_URL, where)
    feats = []
    while True:
        page = arcgis.query(TIGER_URL, {"where": where, "outSR": "4326", "outFields": "GEOID,BASENAME,AREALAND",
                                        "orderByFields": "GEOID", "resultOffset": len(feats),
                                        "resultRecordCount": PAGE, "f": "geojson"})
        got = page["features"]
        feats += got
        if not arcgis.exceeded(page):
            break
        if not got:
            raise SystemExit(f"TIGERweb tracts: the server holds rows back but sent none at offset {len(feats):,}")
    if len(feats) != want:
        raise SystemExit(f"TIGERweb tracts: expected {want:,}, got {len(feats):,}; rerun with --refresh")
    return {"type": "FeatureCollection", "features": feats}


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


def build_feature(tract, acs, region_id):
    p = tract["properties"]
    geoid = p["GEOID"]
    row = acs["data"].get("14000US" + geoid)
    if row is None:
        raise SystemExit(f"No ACS row for tract {geoid}")
    props = {"geoid": geoid, "name": f"Tract {p['BASENAME']}", **tract_stats(row), "rg": region_id}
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


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--county", required=True, choices=counties.REGISTRY)
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args(argv)
    cfg = counties.get(args.county).config
    source = cfg.census
    acs, acs_date = cached_json(source.acs_cache, lambda: fetch_acs(source), args.refresh)
    release = check_release(acs)
    tiger, tiger_date = cached_json(source.tiger_cache, lambda: fetch_tiger(source), args.refresh)

    feats = [build_feature(t, acs, cfg.id) for t in land_tracts(tiger)]
    out_dir = ROOT / config.BUILD_DIR / cfg.id
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "tracts.geojson"
    out.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, separators=(",", ":")))
    (out_dir / "tracts.meta.json").write_text(json.dumps({
        "release": release, "tables": TABLES, "fetched": max(acs_date, tiger_date),
        "boundaries": "TIGERweb ACS 2024 vintage, layer 8 (Census Tracts)",
        "sources": [acs_url(source), TIGER_URL],
        "rules": {"minDenominator": MIN_DENOM, "maxCvPct": MAX_CV, "z": Z90},
    }, indent=2))
    print(f"{cfg.id}: {len(tiger['features'])} county tracts, {len(feats)} with land, "
          f"{out.stat().st_size} bytes")
    summarize(feats)


if __name__ == "__main__":
    main()
