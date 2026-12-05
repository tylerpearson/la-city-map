"""San Diego County downloads, under data/raw/sd/ (config.RAW). Each target writes atomically
(".part", then rename) and skips a file that is present.

Targets (python3 -I pipeline/fetch.py --county sd [--only TARGET]):
  parcels  every SanGIS parcel (config.PARCEL_FIELDS and its polygon in EPSG:4326, 6 decimals), one
           JSON line per parcel in objectid order, plus parcels.json (the layer's lastEditDate, the
           row count). Fetched in objectid windows of config.PARCELS_PAGE by up to 3 workers; each
           window lands in parcels.part/ and a rerun fetches only the missing ones. Refused when the
           layer was edited during the download or the count is off.
  rates    the FY2025-26 tax rate by tax rate area workbook (config.RATES_URL)
  areas    city boundaries and community plan areas (config.AREA_LAYERS), one GeoJSON each
"""
import gzip
import json
import os
import shutil
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from . import config, rates

ROOT = Path(__file__).resolve().parents[3]
UA = {"User-Agent": "prop13-map-pipeline/1.0"}
TARGETS = ("parcels", "rates", "areas")
MIN_FREE_BYTES = 4e9  # stop before the disk fills


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def http_get(url, params=None, timeout=300):
    """The response body; retried with backoff. An ArcGIS JSON error body counts as a failure."""
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers=UA)
    for attempt in range(7):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read()
            if body[:1] == b"{" and b'"error"' in body[:200] and "error" in json.loads(body):
                raise RuntimeError(json.loads(body)["error"])
            return body
        except Exception as err:
            if attempt == 6:
                raise SystemExit(f"{url}: {err}") from err
            log(f"  retry {attempt + 1}: {err}")
            time.sleep(2 ** attempt)


def get_json(url, params=None):
    return json.loads(http_get(url, params))


def path(relative):
    p = ROOT / relative
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def commit(part, final):
    os.replace(part, final)
    log(f"wrote {final.relative_to(ROOT)}")


# ---------- parcels ----------

def layer_state():
    """(lastEditDate ms, row count) of the parcel layer now."""
    info = get_json(config.PARCELS_URL, {"f": "json"})
    count = get_json(f"{config.PARCELS_URL}/query", {"where": "1=1", "returnCountOnly": "true", "f": "json"})["count"]
    return info["editingInfo"]["lastEditDate"], count


def parcel_line(feature):
    """One stored parcel: its PARCEL_FIELDS and its polygon (None when the layer has none)."""
    props = feature["properties"]
    row = {k: props.get(k) for k in config.PARCEL_FIELDS}
    geom = feature.get("geometry")
    row["shape"] = {"type": geom["type"], "coordinates": geom["coordinates"]} if geom else None
    return json.dumps(row, separators=(",", ":"))


def window_path(pages, lo):
    return pages / f"oid-{lo:09d}.ndjson.gz"


def fetch_window(pages, lo):
    """Parcels with objectid in (lo, lo + PARCELS_PAGE] to their page file. Returns the row count."""
    final = window_path(pages, lo)
    if final.exists():
        with gzip.open(final, "rt") as f:
            return sum(1 for _ in f)
    if shutil.disk_usage(ROOT).free < MIN_FREE_BYTES:
        raise SystemExit("parcels: under 4 GB of disk free; stopping (rerun to resume)")
    page = json.loads(http_get(f"{config.PARCELS_URL}/query", {
        "where": f"objectid>{lo} AND objectid<={lo + config.PARCELS_PAGE}",
        "outFields": ",".join(config.PARCEL_FIELDS), "orderByFields": "objectid",
        "resultRecordCount": config.PARCELS_PAGE, "outSR": 4326, "geometryPrecision": 6, "f": "geojson"},
        timeout=60))
    if page.get("exceededTransferLimit"):
        raise SystemExit(f"parcels: window {lo} was cut short")
    part = final.with_name(final.name + ".part")
    with gzip.open(part, "wt") as out:
        for f in page.get("features", []):
            out.write(parcel_line(f) + "\n")
    os.replace(part, final)
    return len(page.get("features", []))


def fetch_parcels(workers):
    final = path(config.PARCELS_FILE)
    manifest = final.with_name("parcels.json")
    if final.exists() and manifest.exists():
        log(f"parcels: {final.relative_to(ROOT)} present")
        return
    pages = final.with_name("parcels.part")
    pages.mkdir(exist_ok=True)
    state_file = pages / "state.json"
    edited, count = layer_state()
    top = get_json(f"{config.PARCELS_URL}/query", {
        "where": "1=1", "f": "json", "outStatistics": json.dumps([
            {"statisticType": "max", "onStatisticField": "objectid", "outStatisticFieldName": "top"}])})
    top = top["features"][0]["attributes"]["top"]
    state = json.loads(state_file.read_text()) if state_file.exists() else {
        "lastEditDate": edited, "count": count, "top": top}
    if state["lastEditDate"] != edited:
        raise SystemExit(f"parcels: the layer was edited since this download started; delete "
                         f"{pages.relative_to(ROOT)} and fetch again")
    state.setdefault("top", top)
    state_file.write_text(json.dumps(state))
    windows = range(0, state["top"], config.PARCELS_PAGE)
    done = 0
    with ThreadPoolExecutor(min(workers, 3)) as pool:  # a few requests at a time: SANDAG's server
        for i, n in enumerate(pool.map(lambda lo: fetch_window(pages, lo), windows)):
            done += n
            if i % 200 == 0:
                log(f"  parcels {done:,}/{state['count']:,}")
    edited_after, count_after = layer_state()
    if edited_after != state["lastEditDate"] or done != state["count"] or count_after != state["count"]:
        raise SystemExit(f"parcels: got {done:,} rows of {state['count']:,} (now {count_after:,}); layer edit "
                         f"{state['lastEditDate']} -> {edited_after}. Delete {pages.relative_to(ROOT)} and fetch again")
    part = final.with_name(final.name + ".part")
    with part.open("wb") as out:  # gzip members concatenate into one valid gzip stream
        for lo in windows:
            with window_path(pages, lo).open("rb") as f:
                shutil.copyfileobj(f, out)
    commit(part, final)
    manifest.write_text(json.dumps({
        "source": config.PARCELS_URL, "fields": config.PARCEL_FIELDS, "rows": done,
        "lastEditDate": state["lastEditDate"],
        "lastEdit": datetime.fromtimestamp(state["lastEditDate"] / 1000, timezone.utc).isoformat(timespec="seconds"),
        "fetched": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "credit": config.CREDIT}, indent=1))
    shutil.rmtree(pages)


# ---------- rates ----------

def fetch_rates():
    final = path(config.RATES_XLSX)
    if not final.exists():
        part = final.with_name(final.name + ".part")
        part.write_bytes(http_get(config.RATES_URL))
        commit(part, final)
    table = rates.load(final)  # refuses a workbook that isn't the expected table
    log(f"rates: {len(table):,} tax rate areas, FY{config.RATES_FISCAL_YEAR}")


# ---------- areas ----------

def fetch_areas():
    for name, url in config.AREA_LAYERS.items():
        final = path(f"{config.AREAS_DIR}/{name}.geojson")
        if final.exists():
            log(f"areas: {final.relative_to(ROOT)} present")
            continue
        count = get_json(f"{url}/query", {"where": "1=1", "returnCountOnly": "true", "f": "json"})["count"]
        data = get_json(f"{url}/query", {"where": "1=1", "outFields": "*", "outSR": 4326,
                                         "geometryPrecision": 6, "f": "geojson"})
        if len(data.get("features", [])) != count or data.get("exceededTransferLimit"):
            raise SystemExit(f"areas {name}: got {len(data.get('features', []))} features, the layer counts {count}")
        part = final.with_name(final.name + ".part")
        part.write_text(json.dumps(data, separators=(",", ":")))
        commit(part, final)


def main(only=None, workers=3):
    """Parcels are fetched by up to 3 workers; everything else one request at a time."""
    steps = {"parcels": lambda: fetch_parcels(workers), "rates": fetch_rates, "areas": fetch_areas}
    for target in [only] if only else TARGETS:
        log(f"== {target}")
        steps[target]()
    log(f"disk free: {shutil.disk_usage(ROOT).free / 1e9:.1f} GB")
