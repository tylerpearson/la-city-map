"""Readers for San Francisco's raw files (fetch.py), each into compact per-parcel tables keyed by
parcel number ("0001001": block and lot, the FY2026-27 roll's "0001 001" without the space).

The adapter holds every table for one stage: about 212k parcels, 20 rolls of history each."""
import csv
import gzip
import json
from collections import Counter, defaultdict
from contextlib import contextmanager

from . import config, situs


def number(text):
    """int of a roll number ("27965", "0.0", "1.5" -> 1); 0 when blank or not a number."""
    try:
        return int(float(text))
    except (TypeError, ValueError):
        return 0


def pid_of(text):
    return text.replace(" ", "").strip()


@contextmanager
def rows(path):
    """(header index, row iterator) of a gzipped CSV, closed on exit."""
    with gzip.open(path, "rt", newline="") as f:
        reader = csv.reader(f)
        yield {name: i for i, name in enumerate(next(reader))}, reader


# ---------- the FY2026-27 roll ----------

CURRENT_FIELDS = (
    "PROPLOC", "PropertyUse", "PropertyType", "ComplexType", "YRBLT", "BATHS", "BEDS", "UNITS", "SQFT",
    "OWNRPRCNT", "EXEMPTYPE", "TaxableStatus", "RP1EXMVL1", "RP1EXMVL2", "ROLLYEAR", "RECURRSALD",
    "RP1FXTVAL", "RP1IMPVAL", "RP1LNDVAL", "RP1PPTVAL",
)


def current_roll(path):
    """{pid: {field: text}} for config.ROLL_CSV, CURRENT_FIELDS only."""
    with rows(path) as (col, reader):
        idx = [(name, col[name]) for name in CURRENT_FIELDS]
        pid_col = col["RP1PRCLID"]
        return {pid_of(r[pid_col]): {name: r[i] for name, i in idx} for r in reader}


def yymmdd(text):
    """The XLSX's YYMMDD sale date as yyyymmdd (20YY when YY <= 30); 0 when none."""
    v = number(text)
    if v <= 0:
        return 0
    yy, mmdd = divmod(v, 10000)
    return (2000 + yy if yy <= 30 else 1900 + yy) * 10000 + mmdd


# ---------- the DataSF rolls ----------

def sale_date(text):
    """current_sales_date "YYYY-MM-DDT..." as yyyymmdd; 0 when none."""
    text = (text or "").strip()
    if not text or text.startswith("0") or "-" not in text:
        return 0
    return int(text[:10].replace("-", ""))


def point(text):
    """(lon, lat) of a WKT "POINT (lon lat)"; None otherwise."""
    text = (text or "").strip()
    if not text.startswith("POINT"):
        return None
    lon, lat = text[text.index("(") + 1: text.index(")")].split()
    return float(lon), float(lat)


class Legacy:
    """The last legacy roll's facts the 2026 roll lacks (class code, center and building area), and
    whether it gave the homeowner's exemption."""

    def __init__(self):
        self.klass, self.center, self.area, self.hox = {}, {}, {}, {}


def history(rolls_dir, pids):
    """({pid: {roll_year: (land, imp, sale)}} over every DataSF roll for the parcels in `pids`,
    Legacy for config.LEGACY_ROLL)."""
    hist = defaultdict(dict)
    legacy = Legacy()
    for year in sorted(config.ROLL_COUNTS):
        with rows(rolls_dir / f"roll-{year}.csv.gz") as (col, reader):
            p, land, imp, sale = (col[k] for k in ("parcel_number", "assessed_land_value",
                                                   "assessed_improvement_value", "current_sales_date"))
            last = year == config.LEGACY_ROLL
            if last:
                klass, geom, area = col["property_class_code"], col["the_geom"], col["property_area"]
                hox = col["homeowner_exemption_value"]
            for r in reader:
                pid = r[p].strip()
                if pid not in pids:
                    continue
                hist[pid][year] = (number(r[land]), number(r[imp]), sale_date(r[sale]))
                if last:
                    legacy.klass[pid] = r[klass].strip()
                    legacy.center[pid] = point(r[geom])
                    legacy.area[pid] = number(r[area])
                    legacy.hox[pid] = number(r[hox]) > 0
    return hist, legacy


# ---------- EAS addresses ----------

def zips(path, situses):
    """{pid: zip5} from the EAS addresses: the address whose number and street match the parcel's
    situs (situses: {pid: situs.Situs}), else the parcel's most common ZIP (ties: the lowest)."""
    by_pid = defaultdict(list)
    with rows(path) as (col, reader):
        for r in reader:
            pid = r[col["parcel_number"]].strip()
            z = r[col["zip_code"]].strip()[:5]
            if pid in situses and len(z) == 5 and z.isdigit():
                by_pid[pid].append((number(r[col["address_number"]]),
                                    situs.street(r[col["street_name"]], r[col["street_type"]]), z))
    out = {}
    for pid, found in by_pid.items():
        s = situses[pid]
        match = sorted(z for n, street, z in found if n == s.house_no and street == s.street)
        if match:
            out[pid] = Counter(match).most_common(1)[0][0]
        else:
            counts = Counter(z for _, _, z in found)
            out[pid] = min(counts, key=lambda z: (-counts[z], z))
    return out


# ---------- parcel shapes ----------

def shapes(path, pids):
    """({pid: geometry JSON text}, {pid: centroid (lon, lat)}) for the parcels in `pids`. A parcel's
    geometry is its own row's, else its map lot's (mapblklot), so condo units share their lot's polygon."""
    own, lot_of, centroid = {}, {}, {}
    with gzip.open(path, "rt") as f:
        for line in f:
            row = json.loads(line)
            blklot = row["blklot"]
            if row["shape"]:
                own[blklot] = json.dumps(row["shape"], separators=(",", ":"))
            if blklot in pids:
                lot_of[blklot] = row["mapblklot"]
                if row["center"]:
                    centroid[blklot] = tuple(row["center"])
    geom = {}
    for pid in pids:
        text = own.get(pid) or own.get(lot_of.get(pid))
        if text:
            geom[pid] = text
    return geom, centroid
