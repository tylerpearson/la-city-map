"""The LA Assessor portal's reason code for each recent house's land base year.

The roll gives a base year but not why it changed. The portal gives the reason, one parcel per
request: a change in ownership ("T"), a partial-interest transfer ("P"), a base-value transfer
under Props 3, 50, 60, 90 or 110 ("3") and others. The adapter reads them to tell a sale at market
from a reset that carries an older value or reassesses part of the house (config.NON_MARKET_REASONS).

Codes are stored in the county store's `reasons` table, one row per AIN; an AIN the portal does
not know is stored with an empty code. A run skips AINs already stored, so it resumes. When every
AIN asked for is stored it records the check in store_meta (verified_reasons); the stage refuses a
store without it.
"""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import net

from . import config

PORTAL_URL = "https://portal.assessor.lacounty.gov/api/parceldetail"
MAX_WORKERS = 4  # the portal answers in about 0.4 s; 4 at a time is about 10 parcels a second
BATCH = 200
VERIFIED = "verified_reasons"


def ensure_table(db):
    db.execute("CREATE TABLE IF NOT EXISTS reasons (ain TEXT PRIMARY KEY, land TEXT, imp TEXT, land_year INTEGER)")


def parse(body):
    """(land code, improvement code, land base year) from a parceldetail response; ("", "", None)
    for an AIN the portal does not know. SystemExit when the portal shows another roll than
    config.ROLL_YEAR: its codes would not be this roll's."""
    parcel = json.loads(body).get("Parcel") or {}
    if not parcel.get("AIN"):
        return "", "", None
    roll = str(parcel.get("CurrentRoll_BaseYear") or "")
    if roll != str(config.ROLL_YEAR):
        raise SystemExit(f"the Assessor portal shows the {roll or 'unknown'} roll, not {config.ROLL_YEAR}: "
                         "its reason codes are not this roll's")
    year = parcel.get("CurrentRoll_LandBaseYear")
    return ((parcel.get("CurrentRoll_LandReasonCode") or "").strip(),
            (parcel.get("CurrentRoll_ImpReasonCode") or "").strip(),
            int(year) if str(year or "").isdigit() else None)


def lookup(ain):
    return (ain, *net.get(PORTAL_URL, {"ain": ain}, timeout=30, parse=parse))


def fetch(db, ains, workers):
    """Store the reason codes of every AIN in `ains` not stored yet, then record the check."""
    ensure_table(db)
    have = {a for (a,) in db.execute("SELECT ain FROM reasons")}
    todo = [a for a in ains if a not in have]
    print(f"reasons: {len(ains):,} houses, {len(ains) - len(todo):,} stored, {len(todo):,} to fetch",
          file=sys.stderr, flush=True)
    batch, done, start = [], 0, time.time()

    def flush():
        db.execute("BEGIN")
        db.executemany("INSERT OR REPLACE INTO reasons (ain, land, imp, land_year) VALUES (?, ?, ?, ?)", batch)
        db.execute("COMMIT")
        batch.clear()

    with ThreadPoolExecutor(max_workers=max(1, min(workers, MAX_WORKERS))) as pool:
        for row in pool.map(lookup, todo):
            batch.append(row)
            done += 1
            if len(batch) >= BATCH:  # results arrive here, on one thread: only it writes
                flush()
                if done % (BATCH * 25) == 0:
                    rate = done / (time.time() - start)
                    print(f"reasons: {done:,}/{len(todo):,} ({rate:.1f}/s)", file=sys.stderr, flush=True)
        if batch:
            flush()
    verify(db, ains)


def verify(db, ains):
    """Record that every AIN in `ains` has a stored code; SystemExit naming how many don't."""
    stored = {a for (a,) in db.execute("SELECT ain FROM reasons")}
    missing = sum(a not in stored for a in ains)
    if missing:
        raise SystemExit(f"reasons: {missing:,} of {len(ains):,} houses have no stored code; run the fetch again")
    unknown = db.execute("SELECT COUNT(*) FROM reasons WHERE land = ''").fetchone()[0]
    check = {"wanted": len(ains), "stored": len(stored), "unknown": unknown, "rollYear": config.ROLL_YEAR,
             "checked": date.today().isoformat()}
    db.execute("INSERT OR REPLACE INTO store_meta (key, value) VALUES (?, ?)", (VERIFIED, json.dumps(check)))
    print(f"reasons: {len(ains):,} houses stored ({unknown:,} unknown to the portal): complete", file=sys.stderr)


def load(db):
    """{AIN: land reason code} from a store whose fetch finished and was checked; SystemExit
    otherwise. Works on a read-only connection."""
    try:
        found = db.execute("SELECT value FROM store_meta WHERE key=?", (VERIFIED,)).fetchone()
    except Exception:  # a store from before store_meta
        found = None
    if found is None or json.loads(found[0]).get("rollYear") != config.ROLL_YEAR:
        raise SystemExit("the store has no checked reason codes for this roll: "
                         "run python3 -I pipeline/fetch.py --county la --only reasons")
    return dict(db.execute("SELECT ain, land FROM reasons"))
