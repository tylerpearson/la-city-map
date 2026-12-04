"""San Francisco downloads, under data/raw/sf/ (config.RAW). Every source is DataSF or sf.gov open
data (PDDL). Each target writes atomically (".part", then rename) and skips a file that is present
and verifies.

Targets (python3 -I pipeline/fetch.py --county sf [--only TARGET]):
  rolls      historical secured rolls 2007-2025, one CSV per roll (config.ROLL_COUNTS checks them),
             plus rolls/manifest.json
  roll       the FY2026-27 roll XLSX, and its roll sheet as CSV (config.ROLL_HEADER, ROLL_ROWS)
  shapes     active parcel polygons and centroids, one line per blklot
  addresses  EAS addresses with their parcel numbers and ZIP codes
  areas      Analysis Neighborhoods
"""
import csv
import gzip
import io
import json
import os
import shutil
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import xlsx

from . import config

ROOT = Path(__file__).resolve().parents[3]
PAGE = 50_000
UA = {"User-Agent": "prop13-map-pipeline/1.0"}
TARGETS = ("rolls", "roll", "shapes", "addresses", "areas")


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def http_get(url, params=None, timeout=300):
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers=UA)
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as err:
            if attempt == 5:
                raise SystemExit(f"{url}: {err}") from err
            log(f"  retry {attempt + 1}: {err}")
            time.sleep(2 ** attempt)


def path(relative):
    p = ROOT / relative
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def commit(part, final):
    os.replace(part, final)
    log(f"wrote {final.relative_to(ROOT)}")


def csv_pages(url, params, order):
    """Every row of a Socrata CSV query, header once, paged by `order`."""
    offset, header = 0, None
    while True:
        text = http_get(url, {**params, "$order": order, "$limit": PAGE, "$offset": offset}).decode()
        rows = list(csv.reader(io.StringIO(text)))
        if header is None:
            header = rows[0]
            yield header
        elif rows[0] != header:
            raise SystemExit(f"{url}: the header changed between pages")
        yield from rows[1:]
        if len(rows) - 1 < PAGE:
            return
        offset += PAGE


def count_rows(gz):
    with gzip.open(gz, "rt", newline="") as f:
        return sum(1 for _ in csv.reader(f)) - 1


# ---------- rolls ----------

def roll_path(year):
    return path(f"{config.ROLLS_DIR}/roll-{year}.csv.gz")


def fetch_roll_year(year):
    final = roll_path(year)
    if not final.exists():
        part = final.with_name(final.name + ".part")
        params = {"$select": ",".join(config.ROLL_FIELDS), "$where": f"closed_roll_year='{year}'"}
        with gzip.open(part, "wt", newline="") as out:
            csv.writer(out).writerows(csv_pages(config.ROLLS_URL, params, "parcel_number,row_id"))
        commit(part, final)
    n = count_rows(final)
    if n != config.ROLL_COUNTS[year]:
        raise SystemExit(f"{final.relative_to(ROOT)}: {n:,} rows, expected {config.ROLL_COUNTS[year]:,}."
                         " Move it aside and refetch, or update config.ROLL_COUNTS if DataSF revised the roll.")
    return year, n


def fetch_rolls(workers):
    with ThreadPoolExecutor(min(workers, 4)) as pool:
        counts = dict(pool.map(fetch_roll_year, sorted(config.ROLL_COUNTS)))
    manifest = path(f"{config.ROLLS_DIR}/manifest.json")
    manifest.write_text(json.dumps({"source": config.ROLLS_URL, "fields": config.ROLL_FIELDS,
                                    "rows": {str(y): n for y, n in counts.items()}}, indent=1))
    log(f"rolls: {len(counts)} rolls verified, {sum(counts.values()):,} rows")


# ---------- the FY2026-27 roll ----------

def fetch_current_roll():
    book = path(config.ROLL_XLSX)
    if not book.exists():
        part = book.with_name(book.name + ".part")
        part.write_bytes(http_get(config.ROLL_URL, timeout=900))
        commit(part, book)
    final = path(config.ROLL_CSV)
    if final.exists() and verify_current_roll(final, quiet=True):
        log(f"roll: {final.relative_to(ROOT)} verified")
        return
    part = final.with_name(final.name + ".part")
    with gzip.open(part, "wt", newline="") as out:
        csv.writer(out).writerows(xlsx.rows(book, config.ROLL_SHEET))
    if not verify_current_roll(part):
        raise SystemExit(f"{part.relative_to(ROOT)} doesn't match config.ROLL_HEADER / ROLL_ROWS")
    commit(part, final)


def verify_current_roll(gz, quiet=False):
    with gzip.open(gz, "rt", newline="") as f:
        rows = csv.reader(f)
        header = tuple(next(rows))
        n = sum(1 for _ in rows)
    ok = header == config.ROLL_HEADER and n == config.ROLL_ROWS
    if not ok and not quiet:
        log(f"roll: {n:,} rows (expected {config.ROLL_ROWS:,}); header {'matches' if header == config.ROLL_HEADER else header}")
    return ok


# ---------- shapes, addresses, areas ----------

def round_coords(obj):
    if isinstance(obj, (int, float)):
        return round(obj, 6)
    return [round_coords(o) for o in obj]


def fetch_shapes():
    final = path(config.SHAPES_FILE)
    if final.exists():
        log(f"shapes: {final.relative_to(ROOT)} present")
        return
    part = final.with_name(final.name + ".part")
    expected = int(json.loads(http_get(config.SHAPES_URL, {"$select": "count(*)", "$where": "active='true'"}))[0]["count"])
    n, offset = 0, 0
    with gzip.open(part, "wt") as out:
        while True:
            page = json.loads(http_get(config.SHAPES_URL, {
                "$select": "blklot,mapblklot,shape,centroid_latitude,centroid_longitude",
                "$where": "active='true'", "$order": "blklot", "$limit": PAGE, "$offset": offset}))
            for row in page:
                shape = row.get("shape")
                lat, lon = row.get("centroid_latitude"), row.get("centroid_longitude")
                out.write(json.dumps({
                    "blklot": row["blklot"], "mapblklot": row.get("mapblklot"),
                    "center": [round(float(lon), 6), round(float(lat), 6)] if lat and lon else None,
                    "shape": {"type": shape["type"], "coordinates": round_coords(shape["coordinates"])} if shape else None,
                }, separators=(",", ":")) + "\n")
            n += len(page)
            log(f"  shapes {n:,}/{expected:,}")
            if len(page) < PAGE:
                break
            offset += PAGE
    if n != expected:
        raise SystemExit(f"shapes: got {n:,} rows, the dataset counts {expected:,}")
    commit(part, final)


def fetch_addresses():
    final = path(config.ADDRESSES_FILE)
    if final.exists():
        log(f"addresses: {final.relative_to(ROOT)} present")
        return
    expected = int(json.loads(http_get(config.ADDRESSES_URL.replace(".csv", ".json"), {"$select": "count(*)"}))[0]["count"])
    part = final.with_name(final.name + ".part")
    n = -1
    with gzip.open(part, "wt", newline="") as out:
        w = csv.writer(out)
        for row in csv_pages(config.ADDRESSES_URL, {"$select": ",".join(config.ADDRESS_FIELDS)}, "eas_fullid"):
            w.writerow(row)
            n += 1
    if n != expected:
        raise SystemExit(f"addresses: got {n:,} rows, the dataset counts {expected:,}")
    commit(part, final)


def fetch_areas():
    final = path(config.AREAS_FILE)
    if final.exists():
        log(f"areas: {final.relative_to(ROOT)} present")
        return
    data = json.loads(http_get(config.AREAS_URL, {"$limit": 1000}))
    names = {f["properties"].get("nhood") for f in data["features"]}
    if len(data["features"]) != config.AREAS_COUNT or len(names) != config.AREAS_COUNT or None in names:
        raise SystemExit(f"areas: {len(data['features'])} features, {len(names)} names; expected {config.AREAS_COUNT}")
    part = final.with_name(final.name + ".part")
    part.write_text(json.dumps(data, separators=(",", ":")))
    commit(part, final)


def main(only=None, workers=4):
    steps = {"rolls": lambda: fetch_rolls(workers), "roll": fetch_current_roll, "shapes": fetch_shapes,
             "addresses": fetch_addresses, "areas": fetch_areas}
    for target in [only] if only else TARGETS:
        log(f"== {target}")
        steps[target]()
    free = shutil.disk_usage(ROOT).free
    log(f"disk free: {free / 1e9:.1f} GB")
