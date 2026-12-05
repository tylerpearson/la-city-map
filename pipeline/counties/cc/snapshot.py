"""Archive copy of Contra Costa's public Assessor parcel layer, under data/raw/cc/snapshot/.

The county marks the layer "Legacy ... Will be replaced with a parcel layer tied to the main table with
fields hidden", so this keeps every field of every row with its geometry, as the server serves it
(Esri JSON, the layer's native Web Mercator). One gzipped page per OBJECTID range; a page already on
disk that parses and holds its range's row count is kept, so a rerun resumes. manifest.json records
the fetch time, the server's row count and each page; layer.json and service.json are the metadata
(field list, description) as served that day. Once manifest.json is written and its pages are all
on disk, main() returns without touching the network: the archive is never refreshed in place
(move it aside to take a new one).

The service has this one layer and no tables. Of the server's other folders, Assessor and SOFiscal
need a token, and none of the public ones holds values, deed dates, use codes, building areas or
exemptions (RELATED, written to the manifest).
"""
import gzip
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from . import config

ROOT = Path(__file__).resolve().parents[3]
UA = {"User-Agent": "prop13-map-pipeline/1.0"}
PAGE = 2000          # the layer's maxRecordCount
PAUSE = 0.5          # seconds between requests
RELATED = ("Searched 2026-12-04: CCMAP/Assessment_Parcels_ArcPro has only layer 0 and no tables. "
           "Folders Assessor and SOFiscal answer 'Token Required'. The public INTERNET/BASE_DATA_ArcPro "
           "(address points with APN), AUTHORATIVE/BASE_DATA_DCD_ArcPro (boundaries, general plan, "
           "zoning), _Authoritative and Hosted hold no assessment values, deed dates, use codes, "
           "building areas or exemptions.")


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def http_get(url, params=None, timeout=300, check=None):
    """The body of a GET, retried with backoff; `check(body)` raises to retry a bad answer."""
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers=UA)
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read()
            if check:
                check(body)
            return body
        except Exception as err:
            if attempt == 5:
                raise SystemExit(f"{url}: {err}") from err
            log(f"  retry {attempt + 1}: {err}")
            time.sleep(2 ** attempt * 2)


def _arcgis_ok(body):
    data = json.loads(body)
    if "error" in data:
        raise ValueError(data["error"])


def http_json(url, params=None, timeout=300):
    return json.loads(http_get(url, params, timeout, check=_arcgis_ok))


def count(where):
    return http_json(f"{config.LAYER_URL}/query", {"where": where, "returnCountOnly": "true", "f": "json"})["count"]


def page_path(lo):
    return ROOT / config.SNAPSHOT_DIR / "pages" / f"oid-{lo:07d}.json.gz"


def page_rows(p):
    try:
        with gzip.open(p, "rt") as f:
            return len(json.load(f)["features"])
    except Exception:
        return None


def oid_range():
    stats = [{"statisticType": s, "onStatisticField": "OBJECTID", "outStatisticFieldName": f"oid_{s}"} for s in ("min", "max")]
    a = http_json(f"{config.LAYER_URL}/query", {"where": "1=1", "outStatistics": json.dumps(stats), "f": "json"})
    a = a["features"][0]["attributes"]
    return a["oid_min"], a["oid_max"]


def complete(out):
    """True when manifest.json exists and every page it lists is on disk."""
    manifest = out / "manifest.json"
    if not manifest.exists():
        return False
    pages = json.loads(manifest.read_text())["pages"]
    return all((out / "pages" / p["file"]).exists() for p in pages)


def main():
    out = ROOT / config.SNAPSHOT_DIR
    if complete(out):
        log(f"snapshot: {config.SNAPSHOT_DIR} complete (manifest.json); not refetched")
        return
    (out / "pages").mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    layer = http_json(config.LAYER_URL, {"f": "json"})
    service = http_json(config.LAYER_URL.rsplit("/", 1)[0], {"f": "json"})
    (out / "layer.json").write_text(json.dumps(layer, indent=1))
    (out / "service.json").write_text(json.dumps(service, indent=1))
    total = count("1=1")
    lo_oid, hi_oid = oid_range()
    log(f"snapshot: {total:,} rows, OBJECTID {lo_oid}..{hi_oid}")
    pages, n = [], 0
    for lo in range(lo_oid, hi_oid + 1, PAGE):
        hi = lo + PAGE - 1
        where = f"OBJECTID >= {lo} AND OBJECTID <= {hi}"
        p = page_path(lo)
        rows = page_rows(p) if p.exists() else None
        expected = hi - lo + 1 if hi <= hi_oid and total == hi_oid - lo_oid + 1 else None
        if rows is None or (expected is not None and rows != expected):
            if expected is None:
                expected = count(where)
                time.sleep(PAUSE)
            data = http_json(f"{config.LAYER_URL}/query", {
                "where": where, "outFields": "*", "returnGeometry": "true", "orderByFields": "OBJECTID",
                "f": "json"})
            if data.get("exceededTransferLimit") or len(data["features"]) != expected:
                raise SystemExit(f"snapshot: {where} returned {len(data['features'])} rows, expected {expected}")
            part = p.with_name(p.name + ".part")
            with gzip.open(part, "wt") as f:
                json.dump(data, f, separators=(",", ":"))
            os.replace(part, p)
            rows = expected
            time.sleep(PAUSE)
        pages.append({"file": p.name, "oid_from": lo, "oid_to": min(hi, hi_oid), "rows": rows})
        n += rows
        if len(pages) % 10 == 0:
            log(f"  {n:,}/{total:,}")
    if n != total:
        raise SystemExit(f"snapshot: {n:,} rows on disk, the layer counts {total:,}")
    manifest = {
        "source": config.LAYER_URL, "fetched_started": started,
        "fetched_finished": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "returnCountOnly": total, "rows": n, "spatialReference": layer.get("extent", {}).get("spatialReference"),
        "fields": [{k: f.get(k) for k in ("name", "type", "alias", "length")} for f in layer["fields"]],
        "related_layers_or_tables": {"layers": [l["name"] for l in service.get("layers", [])],
                                     "tables": service.get("tables", []), "searched": RELATED},
        "pages": pages,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    log(f"snapshot: {n:,} rows verified against returnCountOnly")
