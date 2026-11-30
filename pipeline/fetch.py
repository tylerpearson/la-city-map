"""Download the assessor roll and parcel shapes for config.AREA into one SQLite store.

Both LA County services are paged by OBJECTID in parallel stripes. Progress is saved with
every page, so an interrupted run picks up where it stopped. Rows and shapes are stored
zlib-compressed JSON keyed by AIN.

Usage: python3 -I pipeline/fetch.py [--workers N] [--only roll|shapes]
"""
import json
import shutil
import sqlite3
import sys
import threading
import time
import urllib.parse
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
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
PAGE = 1000
MIN_FREE_BYTES = 4e9  # stop before the disk fills

SOURCES = {
    "roll": {"url": ROLL_URL, "where": config.AREA["roll_where"], "fields": ROLL_FIELDS, "geometry": False},
    "shapes": {"url": PARCEL_URL, "where": config.AREA["shape_where"], "fields": ["AIN"], "geometry": True},
}


def get_json(url, params):
    req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}",
                                 headers={"User-Agent": "same-street-pipeline/1.0"})
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = json.load(resp)
            if "error" in data:
                raise RuntimeError(data["error"])
            return data
        except Exception:
            if attempt == 5:
                raise
            time.sleep(2 ** attempt)


def objectid_range(url):
    # "min"/"max" are reserved as output names on the parcel MapServer.
    stats = json.dumps([{"statisticType": t, "onStatisticField": "OBJECTID", "outStatisticFieldName": name}
                        for t, name in (("min", "lo"), ("max", "hi"))])
    a = get_json(url, {"outStatistics": stats, "f": "json"})["features"][0]["attributes"]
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
        feats = get_json(src["url"], params)["features"]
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
        done = len(feats) < PAGE
        with lock:
            db.execute("BEGIN")
            db.executemany(f"INSERT OR REPLACE INTO {table} (ain, oid, data) VALUES (?, ?, ?)", rows)
            db.execute("UPDATE progress SET last=?, done=? WHERE source=? AND stripe=?", (last, int(done), name, stripe))
            db.execute("COMMIT")
            counter[name] += len(rows)
        if done:
            return


def main(workers=6, only=None):
    names = [only] if only else list(SOURCES)
    db = open_store()
    lock = threading.Lock()
    counter = {name: 0 for name in names}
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
        n = db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        print(f"{name}: {n:,} parcels in {STORE.relative_to(ROOT)}", file=sys.stderr)


if __name__ == "__main__":
    args = sys.argv[1:]
    main(int(args[args.index("--workers") + 1]) if "--workers" in args else 6,
         args[args.index("--only") + 1] if "--only" in args else None)
