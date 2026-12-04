"""LA County downloads: the assessor roll and parcel shapes into one SQLite store, the fire
perimeters (config.FIRES) into config.FIRE_FILE, the fires' damage inspections
(config.DINS_LAYERS) into config.DINS_FILE and the county's statistical areas into
config.AREAS_FILE.

Both LA County services are paged by OBJECTID in parallel stripes; a stripe ends when the server
stops holding rows back (exceededTransferLimit). Progress is saved with every page, so an
interrupted run picks up where it stopped. Each run ends by checking each source against the
service's count and recording it in store_meta (verified_roll, verified_shapes); the stage
refuses a store without them. Rows and shapes are stored
zlib-compressed JSON keyed by AIN. The fire perimeters are one request, fetched only with
--only fires; the damage inspections are fetched only with --only dins, and the areas only with
--only areas.

Usage: python3 -I pipeline/fetch.py --county la [--workers N] [--only roll|shapes|fires|dins|areas]
"""
import json
import shutil
import sqlite3
import sys
import threading
import time
import zlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import arcgis

from . import config

ROOT = Path(__file__).resolve().parents[3]
STORE = ROOT / config.STORE

ROLL_URL = (
    "https://services.arcgis.com/RmCCgQtiZLDCtblq/arcgis/rest/services/"
    f"Assessor%20Parcel%20Data%20Roll%20{config.ROLL_YEAR}/FeatureServer/0/query"
)
PARCEL_URL = (
    "https://public.gis.lacounty.gov/public/rest/services/"
    "LACounty_Cache/LACounty_Parcel/MapServer/0/query"
)
ROLL_FIELDS = [
    "AIN", "RollYear", "TaxRateArea", "TaxRateArea_CITY", "UseType", "UseCode", "YearBuilt",
    "EffectiveYearBuilt", "SQFTmain", "Bedrooms", "Bathrooms", "Units", "RecordingDate",
    "Roll_LandValue", "Roll_LandBaseYear", "Roll_ImpValue", "Roll_ImpBaseYear",
    "Roll_HomeOwnersExemp", "Roll_RealEstateExemp", "netTaxableValue", "isTaxableParcel",
    "SitusHouseNo", "SitusFraction", "SitusDirection", "SitusStreet", "SitusUnit", "SitusCity",
    "SitusZIP5", "CENTER_LAT", "CENTER_LON",
]
# CAL FIRE FRAP, California Fire Perimeters (all).
FIRE_URL = (
    "https://services1.arcgis.com/jUJYIo9tSA7EHvfZ/arcgis/rest/services/"
    "California_Historic_Fire_Perimeters/FeatureServer/0/query"
)
# CAL FIRE damage inspections (DINS), one layer per fire.
DINS_URL = "https://services1.arcgis.com/jUJYIo9tSA7EHvfZ/arcgis/rest/services/{layer}/FeatureServer/0/query"
# LA County Countywide Statistical Areas (CSA): every city, LA and Long Beach community and
# unincorporated area. Layer 23; fetch_areas checks its name, in case the layers are renumbered.
CSA_LAYER = ("https://public.gis.lacounty.gov/public/rest/services/"
             "LACounty_Dynamic/Political_Boundaries/MapServer/23")
CSA_NAME = "Community Boundaries (CSA)"
PAGE = 1000
MIN_FREE_BYTES = 4e9  # stop before the disk fills

# slack: how far the store may differ from the service's count (a share of it) at the check.
SOURCES = {
    # The roll is a fixed yearly snapshot: it must match exactly.
    "roll": {"url": ROLL_URL, "where": config.ROLL_WHERE, "fields": ROLL_FIELDS, "geometry": False, "slack": 0},
    # The parcel layer is edited live: allow a few edits between fetch and check.
    "shapes": {"url": PARCEL_URL, "where": config.SHAPE_WHERE, "fields": ["AIN"], "geometry": True, "slack": 0.001},
}


def objectid_range(url):
    # "min"/"max" are reserved as output names on the parcel MapServer.
    stats = json.dumps([{"statisticType": t, "onStatisticField": "OBJECTID", "outStatisticFieldName": name}
                        for t, name in (("min", "lo"), ("max", "hi"))])
    a = arcgis.query(url, {"outStatistics": stats, "f": "json"})["features"][0]["attributes"]
    return a["lo"], a["hi"]


def open_store():
    STORE.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(STORE, check_same_thread=False, isolation_level=None, timeout=120)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE IF NOT EXISTS roll (ain TEXT PRIMARY KEY, oid INTEGER, data BLOB)")
    db.execute("CREATE TABLE IF NOT EXISTS shapes (ain TEXT PRIMARY KEY, oid INTEGER, data BLOB)")
    db.execute("CREATE TABLE IF NOT EXISTS progress (source TEXT, stripe INTEGER, hi INTEGER, last INTEGER,"
               " done INTEGER DEFAULT 0, PRIMARY KEY (source, stripe))")
    db.execute("CREATE TABLE IF NOT EXISTS store_meta (key TEXT PRIMARY KEY, value TEXT)")
    found = db.execute("SELECT value FROM store_meta WHERE key='roll_year'").fetchone()
    if found is None:
        # A store fetched before stamping: stamp the year its rows carry, not the configured one.
        first = db.execute("SELECT data FROM roll LIMIT 1").fetchone()
        year = str(json.loads(zlib.decompress(first[0])).get("RollYear")) if first else str(config.ROLL_YEAR)
        db.execute("INSERT INTO store_meta (key, value) VALUES ('roll_year', ?)", (year,))
        found = (year,)
    if found[0] != str(config.ROLL_YEAR):
        db.close()
        raise SystemExit(f"{STORE} holds the {found[0]} roll but config.ROLL_YEAR is {config.ROLL_YEAR}. "
                         "Move the old store aside (or delete it) and fetch again.")
    return db


def stripes(db, name, workers):
    rows = db.execute("SELECT stripe, hi, last, done FROM progress WHERE source=? ORDER BY stripe", (name,)).fetchall()
    if rows:
        return rows
    lo, hi = objectid_range(SOURCES[name]["url"])
    step = (hi - lo + workers) // workers
    rows = [(i, min(hi, lo - 1 + step * (i + 1)), lo - 1 + step * i, 0) for i in range(workers)]
    db.executemany("INSERT INTO progress (source, stripe, hi, last, done) VALUES (?, ?, ?, ?, ?)",
                   [(name, *r) for r in rows])
    return rows


def run_stripe(db, lock, name, stripe, hi, last, counter):
    src = SOURCES[name]
    table = name
    while True:
        if shutil.disk_usage(STORE.parent).free < MIN_FREE_BYTES:
            raise SystemExit("Less than 4 GB of disk free; stopping. Free some space and run again to resume.")
        params = {"where": f"({src['where']}) AND OBJECTID > {last} AND OBJECTID <= {hi}",
                  "outFields": ",".join(src["fields"] + ["OBJECTID"]), "orderByFields": "OBJECTID",
                  "resultRecordCount": PAGE, "returnGeometry": str(src["geometry"]).lower(),
                  "f": "geojson" if src["geometry"] else "json"}
        if src["geometry"]:
            params.update(outSR=4326, geometryPrecision=6)
        page = arcgis.query(src["url"], params)
        feats = page["features"]
        rows = []
        for f in feats:
            if src["geometry"]:
                props, body = f["properties"], f.get("geometry")
            else:
                props = f["attributes"]
                body = {k: props[k] for k in src["fields"]}
            if body and props.get("AIN"):
                rows.append((props["AIN"], props["OBJECTID"], zlib.compress(json.dumps(body, separators=(",", ":")).encode())))
        if feats:
            last = max((f["properties"] if src["geometry"] else f["attributes"])["OBJECTID"] for f in feats)
        # The server says whether it held rows back; a page shorter than PAGE is not the end when
        # the service's maxRecordCount is lower than PAGE.
        done = not arcgis.exceeded(page)
        if not done and not feats:
            raise SystemExit(f"{name} stripe {stripe}: the server holds rows back after OBJECTID {last} but sent none")
        skipped = len(feats) - len(rows)  # no shape, or no AIN
        with lock:
            db.execute("BEGIN")
            db.executemany(f"INSERT OR REPLACE INTO {table} (ain, oid, data) VALUES (?, ?, ?)", rows)
            db.execute("UPDATE progress SET last=?, done=? WHERE source=? AND stripe=?", (last, int(done), name, stripe))
            db.execute("COMMIT")
            counter[name] += len(rows)
            if skipped:
                counter[f"{name} skipped"] += skipped
        if done:
            return


def verified_key(name):
    return f"verified_{name}"


def verify(db, name):
    """Compare the store's rows for `name` with the service's count over the stripes' OBJECTID
    range (rows added later are outside the stripes by design) and record the check in
    store_meta; SystemExit when they differ by more than the source's slack."""
    src = SOURCES[name]
    top = db.execute("SELECT MAX(hi) FROM progress WHERE source=?", (name,)).fetchone()[0]
    service = arcgis.count(src["url"], f"({src['where']}) AND OBJECTID <= {top}")
    stored = db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
    if abs(service - stored) > int(service * src["slack"]):
        raise SystemExit(f"{name}: the store holds {stored:,} rows, the service counts {service:,} up to OBJECTID "
                         f"{top:,}. Move {STORE.name} aside and fetch again, or raise SOURCES['{name}']['slack'] "
                         "if the county revised the layer.")
    check = {"service": service, "stored": stored, "objectidMax": top, "checked": date.today().isoformat()}
    db.execute("INSERT OR REPLACE INTO store_meta (key, value) VALUES (?, ?)", (verified_key(name), json.dumps(check)))
    print(f"{name}: {stored:,} rows, service {service:,}: complete", file=sys.stderr)


def store_problems(db):
    """Why the store can't be built from (empty when it can): a source whose stripes are not all
    done, that was never checked by verify(), or whose row count changed since. No network;
    works on a read-only connection and on a store from before store_meta existed."""
    problems = []
    for name in SOURCES:
        n, done = db.execute("SELECT COUNT(*), COALESCE(SUM(done), 0) FROM progress WHERE source=?",
                             (name,)).fetchone()
        if n == 0 or done < n:
            problems.append(f"{name}: the fetch has not finished")
            continue
        try:
            found = db.execute("SELECT value FROM store_meta WHERE key=?", (verified_key(name),)).fetchone()
        except sqlite3.OperationalError:  # a store from before store_meta
            found = None
        if found is None:
            problems.append(f"{name}: never checked against the service's count")
            continue
        was = json.loads(found[0])["stored"]
        now = db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        if now != was:
            problems.append(f"{name}: {now:,} rows, {was:,} when checked")
    return problems


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")))
    tmp.replace(path)


def fetch_fires():
    """Write the perimeters of config.FIRES to config.FIRE_FILE, after checking each id came back
    exactly once."""
    ids = ",".join(f"'{i}'" for i in config.FIRES)
    data = arcgis.query(FIRE_URL, {"where": f"IRWINID IN ({ids})", "outFields": "FIRE_NAME,YEAR_,IRWINID,GIS_ACRES",
                               "outSR": 4326, "geometryPrecision": 6, "f": "geojson"})
    found = [f["properties"]["IRWINID"] for f in data["features"]]
    if sorted(found) != sorted(config.FIRES):
        raise SystemExit(f"fire perimeters: expected one feature per id in config.FIRES, got {found}")
    path = ROOT / config.FIRE_FILE
    write_atomic(path, data)
    for f in data["features"]:
        p = f["properties"]
        print(f"{config.FIRES[p['IRWINID']]}: {p['GIS_ACRES']:,} acres", file=sys.stderr)
    print(f"fires: {path.relative_to(ROOT)}", file=sys.stderr)


def fetch_dins():
    """Write every damage-inspection point of config.DINS_LAYERS to config.DINS_FILE, each with its
    fire's name as FIRE, after checking each layer's count came back."""
    features = []
    for name, layer in config.DINS_LAYERS.items():
        url = DINS_URL.format(layer=layer)
        want = arcgis.count(url, "1=1")
        got = []
        while len(got) < want:
            page = arcgis.query(url, {"where": "1=1", "outFields": "DAMAGE,STRUCTURETYPE", "orderByFields": "OBJECTID",
                                  "resultOffset": len(got), "resultRecordCount": 4 * PAGE,
                                    "outSR": 4326, "geometryPrecision": 6, "f": "geojson"})["features"]
            if not page:
                break
            got += page
        if len(got) != want:
            raise SystemExit(f"damage inspections, {name}: expected {want:,} points, got {len(got):,}")
        for f in got:
            f["properties"]["FIRE"] = name
        features += got
        print(f"{name}: {want:,} inspected structures", file=sys.stderr)
    path = ROOT / config.DINS_FILE
    write_atomic(path, {"type": "FeatureCollection", "features": features})
    print(f"dins: {path.relative_to(ROOT)}", file=sys.stderr)


def fetch_areas():
    """Write every CSA polygon to config.AREAS_FILE in one request, after checking the layer is the
    CSA layer and that every feature came back."""
    name = arcgis.query(CSA_LAYER, {"f": "json"})["name"]
    if name != CSA_NAME:
        raise SystemExit(f"areas: layer {CSA_LAYER} is {name!r}, not {CSA_NAME!r}; find the layer again")
    url = f"{CSA_LAYER}/query"
    want = arcgis.count(url, "1=1")
    data = arcgis.query(url, {"where": "1=1", "outFields": "CSA_ID,CITY_TYPE,LCITY,COMMUNITY,LABEL,Feat_Type",
                              "outSR": 4326, "geometryPrecision": 6, "f": "geojson"})
    if arcgis.exceeded(data) or len(data["features"]) != want:
        raise SystemExit(f"areas: expected {want:,} features in one request, got {len(data['features']):,}")
    path = ROOT / config.AREAS_FILE
    write_atomic(path, data)
    print(f"areas: {want:,} statistical areas in {path.relative_to(ROOT)}", file=sys.stderr)


def main(workers=6, only=None):
    if only == "fires":
        return fetch_fires()
    if only == "dins":
        return fetch_dins()
    if only == "areas":
        return fetch_areas()
    names = [only] if only else list(SOURCES)
    db = open_store()
    lock = threading.Lock()
    counter = Counter({name: 0 for name in names})
    jobs = []
    with ThreadPoolExecutor(max_workers=workers * len(names)) as pool:
        for name in names:
            for stripe, hi, last, done in stripes(db, name, workers):
                if not done:
                    jobs.append(pool.submit(run_stripe, db, lock, name, stripe, hi, last, counter))
        while any(not j.done() for j in jobs):
            time.sleep(15)
            print(" · ".join(f"{k} +{v:,}" for k, v in counter.items()), file=sys.stderr, flush=True)
        for j in jobs:
            j.result()  # surface any worker error
    for name in names:
        verify(db, name)
