"""San Bernardino County downloads, under data/raw/sb/ (config.RAW). Each target writes atomically
(".part", then rename) and skips a file that is present and verifies.

Targets (python3 -I pipeline/fetch.py --county sb [--only TARGET]):
  roll             the Assessor's 2026 annual secured roll (zip), and config.ROLL_FIELDS of it as CSV
  characteristics  the Assessor's property characteristics file (zip), config.CHAR_FIELDS as CSV
  parcels          parcel polygons with situs addresses, one line per 9-digit APN (resumable)
  rates            total tax rate and land-only rate by tax rate area, FY2025-26
  areas            cities and unincorporated communities
  values           base year and land and improvement values by APN: the July 2020 parcel layer
                   and the live one (config.VALUE_FIELDS)
"""
import csv
import gzip
import io
import json
import os
import shutil
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import shapes

import arcgis
import net

from . import config

ROOT = Path(__file__).resolve().parents[3]
TARGETS = ("roll", "characteristics", "parcels", "rates", "areas", "values")
PAGE = 1000           # the layers' maxRecordCount
VALUE_PAGE = 2000     # the parcel layers' maxRecordCount without geometry
PARCEL_STRIPES = 3    # parallel OBJECTID stripes for the parcel layer: polite, and about 15 minutes
MIN_FREE_BYTES = 4e9


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def get_json(url, params, timeout=300):
    """An ArcGIS answer (arcgis.query), as f=json unless `params` name another format."""
    return arcgis.query(url, {"f": "json", **params}, timeout=timeout)


def path(relative):
    p = ROOT / relative
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def commit(part, final):
    os.replace(part, final)
    log(f"wrote {final.relative_to(ROOT)}")


def download(url, relative):
    """The file at `url`, saved once to `relative`."""
    final = path(relative)
    if not final.exists():
        part = final.with_name(final.name + ".part")
        part.write_bytes(net.get(url, timeout=900))
        commit(part, final)
    return final


# ---------- the Assessor's tilde-delimited files ----------

def tilde_rows(zip_path):
    """(header, rows) of the one tilde-delimited text file in an Assessor zip; fields keep their
    padding. The files are Latin-1."""
    z = zipfile.ZipFile(zip_path)
    names = z.namelist()
    if len(names) != 1:
        raise SystemExit(f"{zip_path}: expected one file, found {names}")
    f = io.TextIOWrapper(z.open(names[0]), encoding="latin-1", newline="")
    header = f.readline().rstrip("\r\n").split("~")
    return header, (line.rstrip("\r\n").split("~") for line in f)


def slim(zip_path, relative, fields, rows_expected):
    """Write `fields` of an Assessor zip as gzipped CSV, after checking every field is there and the
    row count is the layout's."""
    final = path(relative)
    if final.exists() and count_rows(final) == rows_expected:
        log(f"{final.relative_to(ROOT)} verified")
        return
    header, rows = tilde_rows(zip_path)
    missing = [f for f in fields if f not in header]
    if missing:
        raise SystemExit(f"{zip_path.name}: no field {missing}; the layout changed")
    idx = [header.index(f) for f in fields]
    part = final.with_name(final.name + ".part")
    n = 0
    with gzip.open(part, "wt", newline="") as out:
        w = csv.writer(out)
        w.writerow(fields)
        for r in rows:
            if len(r) < len(header):
                raise SystemExit(f"{zip_path.name}: row {n + 2} has {len(r)} fields, the header {len(header)}")
            w.writerow([r[i].strip() for i in idx])
            n += 1
    if n != rows_expected:
        raise SystemExit(f"{zip_path.name}: {n:,} rows, the layout says {rows_expected:,}")
    commit(part, final)


def count_rows(gz):
    with gzip.open(gz, "rt", newline="") as f:
        return sum(1 for _ in csv.reader(f)) - 1


def fetch_roll():
    slim(download(config.ROLL_URL, config.ROLL_ZIP), config.ROLL_CSV, config.ROLL_FIELDS, config.ROLL_ROWS)


def fetch_characteristics():
    slim(download(config.CHAR_URL, config.CHAR_ZIP), config.CHAR_CSV, config.CHAR_FIELDS, config.CHAR_ROWS)


# ---------- parcels ----------

def oid_range(url):
    stats = json.dumps([{"statisticType": t, "onStatisticField": "OBJECTID", "outStatisticFieldName": n}
                        for t, n in (("min", "lo"), ("max", "hi"))])
    a = get_json(f"{url}/query", {"where": "1=1", "outStatistics": stats})["features"][0]["attributes"]
    return a["lo"], a["hi"]


def stripe_paths(final, i):
    return final.with_name(f"{final.name}.part{i}"), final.with_name(f"{final.name}.part{i}.last")


def fetch_stripe(final, i, lo, hi, counter):
    """Append every feature with lo < OBJECTID <= hi to the stripe's part file, one GeoJSON feature
    per line, saving the last OBJECTID after each page so a rerun resumes."""
    part, mark = stripe_paths(final, i)
    last = int(mark.read_text()) if mark.exists() else lo
    while True:
        if shutil.disk_usage(final.parent).free < MIN_FREE_BYTES:
            raise SystemExit("Less than 4 GB of disk free; stopping. Free some space and run again to resume.")
        feats = get_json(f"{config.PARCELS_URL}/query", {
            "where": f"OBJECTID > {last} AND OBJECTID <= {hi}", "outFields": ",".join(("OBJECTID",) + config.PARCEL_FIELDS),
            "orderByFields": "OBJECTID", "resultRecordCount": PAGE, "returnGeometry": "true",
            "outSR": 4326, "geometryPrecision": 6, "f": "geojson"}, timeout=120)["features"]
        with gzip.open(part, "at") as out:
            for f in feats:
                out.write(json.dumps(f, separators=(",", ":")) + "\n")
        if feats:
            last = max(f["properties"]["OBJECTID"] for f in feats)
            mark.write_text(str(last))
        counter[i] += len(feats)
        if len(feats) < PAGE:
            return


def merge_pieces(geoms):
    """One geometry for an APN's pieces: the piece itself, or a MultiPolygon of every polygon."""
    if len(geoms) == 1:
        return geoms[0]
    polys = []
    for g in geoms:
        polys += g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
    return {"type": "MultiPolygon", "coordinates": polys}


def parcel_line(apn, props, geoms):
    """The parcels file's record for one APN: situs fields as the layer has them, the center (vertex
    mean of the first outer ring) and the shape."""
    geom = merge_pieces(geoms)
    lon, lat = shapes.ring_centroid(geom)
    return {"apn": apn, **{k: props.get(k) for k in config.PARCEL_FIELDS if k != "APN"},
            "center": [round(lon, 6), round(lat, 6)], "shape": geom}


def fetch_parcels():
    final = path(config.PARCELS_FILE)
    if final.exists():
        log(f"parcels: {final.relative_to(ROOT)} present")
        return
    expected = get_json(f"{config.PARCELS_URL}/query", {"where": "1=1", "returnCountOnly": "true"})["count"]
    lo, hi = oid_range(config.PARCELS_URL)
    step = (hi - lo + PARCEL_STRIPES) // PARCEL_STRIPES
    bounds = [(lo - 1 + step * i, min(hi, lo - 1 + step * (i + 1))) for i in range(PARCEL_STRIPES)]
    counter = [0] * PARCEL_STRIPES
    with ThreadPoolExecutor(PARCEL_STRIPES) as pool:
        jobs = [pool.submit(fetch_stripe, final, i, a, b, counter) for i, (a, b) in enumerate(bounds)]
        while any(not j.done() for j in jobs):
            time.sleep(15)
            log(f"  parcels +{sum(counter):,} this run")
        for j in jobs:
            j.result()
    pieces, props, seen = {}, {}, set()
    for i in range(PARCEL_STRIPES):
        with gzip.open(stripe_paths(final, i)[0], "rt") as f:
            for line in f:
                feat = json.loads(line)
                oid = feat["properties"]["OBJECTID"]
                if oid in seen:  # a page written again after an interrupted run
                    continue
                seen.add(oid)
                apn, geom = (feat["properties"].get("APN") or "").strip(), feat.get("geometry")
                if not apn or not geom:
                    continue
                pieces.setdefault(apn, []).append(geom)
                props.setdefault(apn, feat["properties"])
    n = len(seen)
    if n != expected:
        raise SystemExit(f"parcels: {n:,} features in the part files, the layer counts {expected:,}."
                         f" Delete {final.name}.part* and fetch again.")
    part = final.with_name(final.name + ".part")
    with gzip.open(part, "wt") as out:
        for apn in sorted(pieces):
            out.write(json.dumps(parcel_line(apn, props[apn], pieces[apn]), separators=(",", ":")) + "\n")
    commit(part, final)
    for i in range(PARCEL_STRIPES):
        for p in stripe_paths(final, i):
            p.unlink()
    log(f"parcels: {n:,} features, {len(pieces):,} APNs")


# ---------- values ----------

def value_rows(url, lo, hi, oid):
    """config.VALUE_FIELDS of every feature with lo < `oid` <= hi, paged by `oid`."""
    out, last = [], lo
    while True:
        feats = get_json(f"{url}/query", {
            "where": f"{oid} > {last} AND {oid} <= {hi}", "outFields": ",".join((oid,) + config.VALUE_FIELDS),
            "orderByFields": oid, "resultRecordCount": VALUE_PAGE, "returnGeometry": "false"}, timeout=120)["features"]
        out += [f["attributes"] for f in feats]
        if not feats:
            return out
        last = max(f["attributes"][oid] for f in feats)


def amount(v):
    """A layer's value (a number, or text with thousands commas in the live layer: "86,937") as
    int dollars; 0 when blank."""
    try:
        return int(float(str(v).replace(",", "")))
    except (TypeError, ValueError):
        return 0


def fetch_values_of(url, relative):
    """{apn: [base year, land, improvements]} of one parcel layer, with its last edit and the fetch
    date, gzipped. An APN drawn in several pieces has one entry (the pieces repeat its values)."""
    final = path(relative)
    if final.exists():
        log(f"values: {final.relative_to(ROOT)} present")
        return
    layer = get_json(url, {})
    oid = layer["objectIdField"]
    expected = get_json(f"{url}/query", {"where": "1=1", "returnCountOnly": "true"})["count"]
    stats = json.dumps([{"statisticType": t, "onStatisticField": oid, "outStatisticFieldName": n}
                        for t, n in (("min", "lo"), ("max", "hi"))])
    a = get_json(f"{url}/query", {"where": "1=1", "outStatistics": stats})["features"][0]["attributes"]
    step = (a["hi"] - a["lo"] + PARCEL_STRIPES) // PARCEL_STRIPES
    bounds = [(a["lo"] - 1 + step * i, min(a["hi"], a["lo"] - 1 + step * (i + 1))) for i in range(PARCEL_STRIPES)]
    with ThreadPoolExecutor(PARCEL_STRIPES) as pool:
        rows = [r for part in pool.map(lambda b: value_rows(url, *b, oid), bounds) for r in part]
    if len(rows) != expected:
        raise SystemExit(f"values: {len(rows):,} features from {url}, the layer counts {expected:,}")
    values = {}
    for r in rows:
        apn = (r["APN"] or "").strip()
        if apn:
            values.setdefault(apn, [r["BASE_YEAR"] or 0, amount(r["LAND_VALUE"]), amount(r["IMPR_VALUE"])])
    part = final.with_name(final.name + ".part")
    with gzip.open(part, "wt") as out:
        json.dump({"source": url, "lastEdit": (layer.get("editingInfo") or {}).get("dataLastEditDate"),
                   "fetched": time.strftime("%Y-%m-%d"), "features": len(rows), "values": values},
                  out, separators=(",", ":"))
    commit(part, final)
    log(f"values: {len(rows):,} features, {len(values):,} APNs")


def fetch_values():
    fetch_values_of(config.PRIOR_URL, config.PRIOR_FILE)
    fetch_values_of(config.PARCELS_URL, config.LIVE_FILE)


# ---------- rates ----------

def all_rows(url, where, fields):
    """Every row of an ArcGIS table, paged by offset."""
    out = []
    while True:
        page = get_json(f"{url}/query", {"where": where, "outFields": fields, "orderByFields": "OBJECTID",
                                         "resultOffset": len(out), "resultRecordCount": PAGE,
                                         "returnGeometry": "false"})["features"]
        out += [f["attributes"] for f in page]
        if len(page) < PAGE:
            return out


def fetch_rates():
    """{"total": {tra: percent}, "landOnly": {tra: percent}} for config.RATES_ROLL_YEAR, TRA as the
    roll writes it (7 digits, "009-001" -> "0009001")."""
    final = path(config.RATES_FILE)
    if final.exists():
        log(f"rates: {final.relative_to(ROOT)} present")
        return
    year = config.RATES_ROLL_YEAR
    base = config.RATES_URL
    totals = all_rows(f"{base}/{config.RATES_TOTAL_TABLE}", f"ROLL_YEAR={year}", "TRA,ROLL_YEAR,TAX_RATE")
    bonds = all_rows(f"{base}/{config.RATES_AGENCY_TABLE}", f"ROLL_YR={year} AND Type='Bonds'",
                     "TRA,ROLL_YR,Type,AGCY_NAME_L1,PercentAmount")
    want = get_json(f"{base}/{config.RATES_TOTAL_TABLE}/query",
                    {"where": f"ROLL_YEAR={year}", "returnCountOnly": "true"})["count"]
    if len(totals) != want or not totals:
        raise SystemExit(f"rates: {len(totals):,} tax rate areas, the table counts {want:,}")
    total = {roll_tra(r["TRA"]): r["TAX_RATE"] for r in totals if r["TAX_RATE"] is not None}
    land_only = {}
    for r in bonds:
        if config.LAND_ONLY in (r["AGCY_NAME_L1"] or ""):
            tra = roll_tra(r["TRA"])
            land_only[tra] = round(land_only.get(tra, 0) + r["PercentAmount"], 6)
    part = final.with_name(final.name + ".part")
    part.write_text(json.dumps({"rollYear": year, "source": base, "total": total, "landOnly": land_only},
                               indent=0, sort_keys=True))
    commit(part, final)
    log(f"rates: {len(total):,} tax rate areas, {len(land_only):,} with a land-only levy")


def roll_tra(text):
    """The rate tables' "009-001" as the roll's 7-digit TRA, "0009001"."""
    return text.replace("-", "").strip().zfill(7)


# ---------- areas ----------

def fetch_areas():
    final = path(config.AREAS_FILE)
    if final.exists():
        log(f"areas: {final.relative_to(ROOT)} present")
        return
    url = f"{config.AREAS_URL}/query"
    want = get_json(url, {"where": "1=1", "returnCountOnly": "true"})["count"]
    data = get_json(url, {"where": "1=1", "outFields": "CITY,CITY_NAME,UNINC", "outSR": 4326,
                          "geometryPrecision": 6, "f": "geojson"})
    truncated = data.get("exceededTransferLimit") or (data.get("properties") or {}).get("exceededTransferLimit")
    if truncated or len(data["features"]) != want:
        raise SystemExit(f"areas: expected {want:,} features in one request, got {len(data['features']):,}")
    part = final.with_name(final.name + ".part")
    part.write_text(json.dumps(data, separators=(",", ":")))
    commit(part, final)


def main(only=None, workers=None):
    steps = {"roll": fetch_roll, "characteristics": fetch_characteristics, "parcels": fetch_parcels,
             "rates": fetch_rates, "areas": fetch_areas, "values": fetch_values}
    for target in [only] if only else TARGETS:
        log(f"== {target}")
        steps[target]()
    log(f"disk free: {shutil.disk_usage(ROOT).free / 1e9:.1f} GB")
