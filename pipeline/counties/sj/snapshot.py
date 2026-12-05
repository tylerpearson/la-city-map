"""Archive copy of a public ArcGIS feature layer: every field of every row, with its geometry.

Nothing here is San Joaquin's: `main(layer_url, out_dir)` takes the layer and the folder, so the
module can move to a shared place when another county needs it (Contra Costa keeps a similar one).

The rows are fetched as GeoJSON in EPSG:4326 (the server reprojects; geometry otherwise untouched),
one gzipped page per OBJECTID window of the layer's maxRecordCount. A page already on disk that
parses and holds its window's row count is kept, so a rerun resumes. manifest.json records the
fetch times, the server's returnCountOnly, the layer's editingInfo, the field list and each page;
layer.json and service.json are the metadata as served that day. Once manifest.json is written and
its pages are all on disk, main() returns without touching the network: an archive is never
refreshed in place (move it aside to take a new one). The layer must not be edited during the
fetch (its dataLastEditDate is read before and after), or the fetch is refused.
"""
import gzip
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

UA = {"User-Agent": "prop13-map-pipeline/1.0"}
PAUSE = 0.5  # seconds between requests: one request at a time, politely


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def http_get(url, params=None, timeout=300, check=None):
    """The body of a GET, retried with backoff; `check(body)` raises to retry a bad answer."""
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers=UA)
    for attempt in range(7):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read()
            if check:
                check(body)
            return body
        except Exception as err:
            if attempt == 6:
                raise SystemExit(f"{url}: {err}") from err
            log(f"  retry {attempt + 1}: {err}")
            time.sleep(2 ** attempt * 2)


def _arcgis_ok(body):
    data = json.loads(body)
    if isinstance(data, dict) and "error" in data:
        raise ValueError(data["error"])


def http_json(url, params=None, timeout=300):
    return json.loads(http_get(url, params, timeout, check=_arcgis_ok))


def count(layer_url, where="1=1"):
    return http_json(f"{layer_url}/query", {"where": where, "returnCountOnly": "true", "f": "json"})["count"]


def oid_range(layer_url, oid):
    stats = [{"statisticType": s, "onStatisticField": oid, "outStatisticFieldName": f"oid_{s}"} for s in ("min", "max")]
    a = http_json(f"{layer_url}/query", {"where": "1=1", "outStatistics": json.dumps(stats), "f": "json"})
    a = a["features"][0]["attributes"]
    return a["oid_min"], a["oid_max"]


def page_name(lo):
    return f"oid-{lo:07d}.geojson.gz"


def page_rows(p):
    """Rows in a page on disk; None when it is missing or doesn't parse."""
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
    pages = json.loads(manifest.read_text())["pages"]
    return all((out / "pages" / p["file"]).exists() for p in pages)


def features(out):
    """Every archived feature (GeoJSON dicts), page by page in OBJECTID order."""
    manifest = json.loads((out / "manifest.json").read_text())
    for p in manifest["pages"]:
        with gzip.open(out / "pages" / p["file"], "rt") as f:
            yield from json.load(f)["features"]


def main(layer_url, out, label="snapshot"):
    """Archive `layer_url` under the folder `out` (a Path); see the module docstring."""
    if complete(out):
        log(f"{label}: {out} complete (manifest.json); not refetched")
        return
    (out / "pages").mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    layer = http_json(layer_url, {"f": "json"})
    service = http_json(layer_url.rsplit("/", 1)[0], {"f": "json"})
    (out / "layer.json").write_text(json.dumps(layer, indent=1))
    (out / "service.json").write_text(json.dumps(service, indent=1))
    oid, size = layer["objectIdField"], layer["maxRecordCount"]
    edited = layer.get("editingInfo", {}).get("dataLastEditDate")
    total = count(layer_url)
    lo_oid, hi_oid = oid_range(layer_url, oid)
    dense = total == hi_oid - lo_oid + 1  # every OBJECTID in the range is a row
    log(f"{label}: {total:,} rows, {oid} {lo_oid}..{hi_oid}, {size} per page")
    pages, n = [], 0
    for lo in range(lo_oid, hi_oid + 1, size):
        hi = min(lo + size - 1, hi_oid)
        where = f"{oid} >= {lo} AND {oid} <= {hi}"
        p = out / "pages" / page_name(lo)
        expected = hi - lo + 1 if dense else None
        rows = page_rows(p) if p.exists() else None
        if rows is None or (expected is not None and rows != expected):
            if expected is None:
                expected = count(layer_url, where)
                time.sleep(PAUSE)
            body = http_get(f"{layer_url}/query", {
                "where": where, "outFields": "*", "returnGeometry": "true", "outSR": 4326,
                "orderByFields": oid, "f": "geojson"}, check=_arcgis_ok)
            data = json.loads(body)
            got = len(data.get("features") or [])
            if data.get("properties", {}).get("exceededTransferLimit") or got != expected:
                raise SystemExit(f"{label}: {where} returned {got} rows, expected {expected}")
            part = p.with_name(p.name + ".part")
            with gzip.open(part, "wb") as f:
                f.write(body)
            os.replace(part, p)
            rows = got
            time.sleep(PAUSE)
        pages.append({"file": p.name, "oid_from": lo, "oid_to": hi, "rows": rows})
        n += rows
        if len(pages) % 10 == 0:
            log(f"  {n:,}/{total:,}")
    after = http_json(layer_url, {"f": "json"}).get("editingInfo", {}).get("dataLastEditDate")
    if after != edited:
        raise SystemExit(f"{label}: the layer was edited during the fetch ({edited} -> {after});"
                         f" move {out} aside and fetch again")
    if n != total or count(layer_url) != total:
        raise SystemExit(f"{label}: {n:,} rows on disk, the layer counts {total:,}")
    manifest = {
        "source": layer_url, "fetched_started": started,
        "fetched_finished": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "format": "GeoJSON FeatureCollection pages, outSR 4326, outFields *",
        "returnCountOnly": total, "rows": n,
        "editingInfo": layer.get("editingInfo"),
        "nativeSpatialReference": layer.get("extent", {}).get("spatialReference"),
        "copyrightText": layer.get("copyrightText"),
        "fields": [{k: f.get(k) for k in ("name", "type", "alias", "length")} for f in layer["fields"]],
        "pages": pages,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    log(f"{label}: {n:,} rows verified against returnCountOnly")
