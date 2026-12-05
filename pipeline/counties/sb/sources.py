"""Readers for San Bernardino County's raw files (fetch.py), into compact per-parcel tables.

A roll parcel is 13 characters: book (4), page (3), line (2), parcel type (1), sequence (3). The
parcel layer keys a polygon by the first 9; type "0" sequence "000" is the parcel itself.
"""
import csv
import gzip
import json
import re
from collections import Counter, defaultdict
from contextlib import contextmanager
from typing import NamedTuple

from . import config


def number(text):
    """int of a roll number ("86937", " 1975", "2.5" -> 2); 0 when blank or not a number."""
    try:
        return int(float(text))
    except (TypeError, ValueError):
        return 0


def count(text):
    """A room count as the file has it ("2", "2.5"), or None when blank or 0 (unknown)."""
    try:
        v = float(text)
    except (TypeError, ValueError):
        return None
    return (int(v) if v.is_integer() else v) or None


@contextmanager
def rows(path):
    """(header index, row iterator) of a gzipped CSV, closed on exit."""
    with gzip.open(path, "rt", newline="") as f:
        reader = csv.reader(f)
        yield {name: i for i, name in enumerate(next(reader))}, reader


# ---------- the roll ----------

def pid_of(row):
    return row["PAR BOOK"] + row["PAR PAGE"] + row["PAR LINE"] + row["PAR TYPE"] + row["PAR SEQ"]


def roll(path):
    """Every roll row as {field: text} (config.ROLL_FIELDS), in file order (book, page, line)."""
    with rows(path) as (col, reader):
        names = list(col)
        for r in reader:
            yield dict(zip(names, r))


def is_parcel(pid):
    """The parcel itself (type 0, sequence 000), which owns the APN's polygon."""
    return pid[9] == config.PARCEL_TYPE and pid[10:] == "000"


# ---------- characteristics ----------

class Building(NamedTuple):
    """One parcel's characteristics, over its building records."""
    sqft: int           # every SFR record's size, summed
    yb: int | None      # the first SFR record's (else the first other building's) year built
    eff_yb: int | None
    beds: object
    baths: object
    units: int | None   # SFR records plus other buildings' units; None when the file lists neither
    value_year: int     # OWNR-VAL-YR, the billed owner's value base year; 0 when blank


def year(text):
    v = number(text)
    return v or None


def characteristics(path):
    """{pid: Building} from config.CHAR_CSV."""
    sfr, other, other_years, value_year = defaultdict(list), Counter(), {}, {}
    with rows(path) as (col, reader):
        g = lambda r, k: r[col[k]]
        for r in reader:
            pid = g(r, "PARCEL-NBR")
            value_year.setdefault(pid, number(g(r, "OWNR-VAL-YR")))
            if number(g(r, "SFRS-SEQ")):
                sfr[pid].append((number(g(r, "SFRS-SEQ")), number(g(r, "SFRS-SIZE")), year(g(r, "SFRS-CONST-YEAR")),
                                 year(g(r, "SFRS-EFF-YEAR")), count(g(r, "SFRS-NBR-BDRM")), count(g(r, "SFRS-NBR-BATH"))))
            if number(g(r, "OTHR-SEQ")):
                other[pid] += number(g(r, "OTHR-NBR-UNITS"))
                other_years.setdefault(pid, (year(g(r, "OTHR-CONST-YEAR")), year(g(r, "OTHR-EFF-YEAR"))))
    out = {}
    for pid, vy in value_year.items():
        houses = sorted(sfr.get(pid, ()))
        units = len(houses) + other.get(pid, 0)
        if houses:
            _, _, yb, eff, beds, baths = houses[0]
        else:
            (yb, eff), beds, baths = other_years.get(pid, (None, None)), None, None
        out[pid] = Building(sum(h[1] for h in houses), yb, eff, beds, baths, units or None, vy)
    return out


# ---------- parcels ----------

SHAPE_KEY = ',"shape":'


class Site(NamedTuple):
    house_no: int | None
    direction: str
    street: str      # "JANE ST", upper case as the layer has it
    city: str        # the layer's situs city, upper case
    zip5: str | None
    center: tuple    # (lon, lat)


def split_line(line):
    """(the record without its shape, the shape's JSON text) of one parcels-file line, whose last
    key is "shape" (fetch.parcel_line)."""
    line = line.rstrip("\n")
    i = line.index(SHAPE_KEY)
    return json.loads(line[:i] + "}"), line[i + len(SHAPE_KEY):-1]


def street_name(text):
    """The layer's SITUS_NAME, spaces collapsed and split ordinals joined ("11 TH" -> "11TH"); "" for a
    placeholder name of zeros ("0", "00001")."""
    name = re.sub(r"\b(\d+) (ST|ND|RD|TH)\b", r"\1\2", " ".join(text.split()))
    return "" if name[:1] == "0" else name


def site(rec):
    n = rec.get("SITUS_NBR") or 0
    name = street_name(rec.get("SITUS_NAME") or "")
    kind = (rec.get("SITUS_TYPE") or "").strip()
    z = (rec.get("SITUS_ZIP") or "").strip()
    return Site(n if n > 0 and name else None, (rec.get("SITUS_PREDIR") or "").strip(),
                f"{name} {kind}".strip() if name else "", " ".join((rec.get("SITUS_CITY") or "").split()),
                z if len(z) == 5 and z.isdigit() and z != "00000" else None, tuple(rec["center"]))


def sites(path):
    """{apn: Site} for every APN in the parcels file, missing ZIPs filled (fill_zips)."""
    out = {}
    with gzip.open(path, "rt") as f:
        for line in f:
            rec, _ = split_line(line)
            out[rec["apn"]] = site(rec)
    return fill_zips(out)


def _hundred(s):
    return (s.city, s.direction, s.street, s.house_no // 100)


def fill_zips(by_apn):
    """The sites with a missing ZIP (the layer has "00000" for about 5% of houses) given the ZIP
    most common among the sites on the same side of town, street and hundred; ties go to the lower
    ZIP. Sites with no neighbor that has one keep None."""
    seen = defaultdict(Counter)
    for s in by_apn.values():
        if s.zip5 and s.house_no:
            seen[_hundred(s)][s.zip5] += 1
    out = {}
    for apn, s in by_apn.items():
        if not s.zip5 and s.house_no and (near := seen.get(_hundred(s))):
            s = s._replace(zip5=min(near, key=lambda z: (-near[z], z)))
        out[apn] = s
    return out


def shapes(path):
    """(apn, geometry JSON text) for every APN in the parcels file, in APN order."""
    with gzip.open(path, "rt") as f:
        for line in f:
            rec, text = split_line(line)
            yield rec["apn"], text


# ---------- rates ----------

class Rates:
    """Tax rates by tax rate area (fetch.fetch_rates), in percent: the total and the part of it
    levied on land only."""

    def __init__(self, total, land_only):
        self.total, self.land_only = total, land_only

    @classmethod
    def load(cls, path):
        data = json.loads(path.read_text())
        if data["rollYear"] != config.RATES_ROLL_YEAR:
            raise SystemExit(f"{path}: rates for roll year {data['rollYear']}, config says {config.RATES_ROLL_YEAR}")
        return cls(data["total"], data["landOnly"])

    def rate(self, tra, land, imp):
        """The parcel's ad valorem rate as a fraction of its net taxable value: the area's rate on
        land and improvements, plus its land-only levy on the land's share of the value."""
        land_only = self.land_only.get(tra, 0.0)
        share = land / (land + imp) if land + imp > 0 else 1.0
        return (self.total[tra] - land_only + land_only * share) / 100

    def stand_ins(self, roll_rows):
        """{tra: known tra} for every area on the roll that has no rate (new since the rates' year):
        the known area most common on the assessor's books (map books) its parcels lie in, weighted
        by how many of its parcels each book holds, among the known areas that share its first three
        digits (its city or district) when any does, else among all; with none on its books, the
        county's most common area of its three digits, else the county's. A new area fills whole map
        pages of a new tract, so its book, not its page, shows the areas around it. (pid, tra) pairs in."""
        book, county, unknown = defaultdict(Counter), Counter(), defaultdict(Counter)
        for pid, tra in roll_rows:
            if tra in self.total:
                book[pid[:4]][tra] += 1
                county[tra] += 1
            else:
                unknown[tra][pid[:4]] += 1
        out = {}
        for tra, books in unknown.items():
            near = Counter()
            for b, n in books.items():
                for known, m in book[b].items():
                    near[known] += n * m
            for pool in (near, county):
                same = Counter({k: v for k, v in pool.items() if k[:4] == tra[:4]})
                pick = same or pool
                if pick:
                    out[tra] = min(pick, key=lambda t: (-pick[t], t))
                    break
        return out
