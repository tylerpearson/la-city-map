"""Contra Costa downloads, under data/raw/cc/ (config.RAW). Each target writes atomically (".part",
then rename) and skips a file that is present and verifies.

Targets (python3 -I pipeline/fetch.py --county cc [--only TARGET]):
  snapshot  every row and field of the Assessor's parcel layer, with geometry (snapshot.py)
  rates     the Auditor-Controller's Detail of Tax Rates 2024-25 (PDF, from the Internet Archive)
  areas     the county's City Limits and the Census Bureau's Census Designated Places (GeoJSON)
"""
import json
import os
import shutil
import sys
import urllib.parse
from pathlib import Path

from . import config, snapshot, tra

ROOT = Path(__file__).resolve().parents[3]
TARGETS = ("snapshot", "rates", "areas")


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def path(relative):
    p = ROOT / relative
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def write_atomic(final, data):
    part = final.with_name(final.name + ".part")
    part.write_bytes(data)
    os.replace(part, final)
    log(f"wrote {final.relative_to(ROOT)}")


def fetch_rates():
    final = path(config.RATES_PDF)
    if not final.exists():
        write_atomic(final, snapshot.http_get(config.RATES_URL, timeout=600))
    rates = tra.load_rates(final, config.RATES_TRAS)  # SystemExit on a short or garbled book
    log(f"rates: {len(rates):,} tax rate areas, {config.RATES_FISCAL_YEAR}")


def geojson(url, params, expected=None):
    """Every feature of one query, in EPSG:4326; refuses a truncated or short answer."""
    data = json.loads(snapshot.http_get(f"{url}/query?{urllib.parse.urlencode(params)}"))
    feats = data.get("features") or []
    if data.get("exceededTransferLimit") or data.get("properties", {}).get("exceededTransferLimit"):
        raise SystemExit(f"{url}: truncated answer")
    if expected is not None and len(feats) != expected:
        raise SystemExit(f"{url}: {len(feats)} features, expected {expected}")
    if not feats or any(not f.get("geometry") for f in feats):
        raise SystemExit(f"{url}: a feature without geometry")
    return data


def fetch_areas():
    cities = path(config.CITIES_FILE)
    if not cities.exists():
        data = geojson(config.CITIES_URL, {"where": "1=1", "outFields": "NAME", "outSR": 4326,
                                           "geometryPrecision": 6, "f": "geojson"}, config.CITIES_COUNT)
        write_atomic(cities, json.dumps(data, separators=(",", ":")).encode())
    cdps = path(config.CDP_FILE)
    if not cdps.exists():
        data = geojson(config.CDP_URL, {
            "where": "STATE='06'", "geometry": config.CDP_BBOX, "geometryType": "esriGeometryEnvelope",
            "inSR": 4326, "spatialRel": "esriSpatialRelIntersects", "outFields": "BASENAME,GEOID",
            "outSR": 4326, "geometryPrecision": 6, "f": "geojson"})
        write_atomic(cdps, json.dumps(data, separators=(",", ":")).encode())
    log(f"areas: {config.CITIES_FILE}, {config.CDP_FILE} present")


def main(only=None, workers=1):
    steps = {"snapshot": snapshot.main, "rates": fetch_rates, "areas": fetch_areas}
    for target in [only] if only else TARGETS:
        log(f"== {target}")
        steps[target]()
    log(f"disk free: {shutil.disk_usage(ROOT).free / 1e9:.1f} GB")
