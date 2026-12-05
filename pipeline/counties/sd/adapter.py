"""San Diego County adapter: the SanGIS parcel layer as counties.base.RollRecord rows.

Sources (fetch.py): the SanGIS parcel layer (values, document date and type, use, size, situs, rate
area and polygon of every parcel), the Auditor and Controller's FY2025-26 rates by tax rate area,
and SanGIS city and community plan boundaries (areas). Every field mapping lives here; the shared
stage never reads an SD field. Records and shapes come in the layer's objectid order.
"""
import math
import re
import sys
import time
from pathlib import Path

import boe
import shapes as shared_shapes
from counties.base import RollRecord

from . import areas, base_year, config, fetch as sd_fetch, rates, sources, stateplane

ROOT = Path(__file__).resolve().parents[3]
KX = math.cos(math.radians(config.COUNTY.latitude))


def number(value):
    """int of a layer number or digit string ("003" -> 3); 0 when blank or not a number."""
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def text(value):
    return (value or "").strip()


def is_house(row):
    """A single-family house code, unless the parcel is a unit of a condo plan: drawn on the same
    stacked polygon as condo units (row "plan_unit", set by Inputs)."""
    return text(row["nucleus_use_cd"]) in config.HOUSE_CODES and not row.get("plan_unit")


def institutional(row):
    """An institutional use (config.INSTITUTIONAL): a church, school, college or hospital, often
    exempt whole by the welfare exemption, which the layer doesn't carry."""
    return text(row["nucleus_use_cd"]).startswith(config.INSTITUTIONAL)


def use_group(row):
    if row.get("plan_unit"):
        return "condo"
    return config.USE_GROUPS.get(text(row["nucleus_use_cd"]), "other")


def peer_group(row):
    """The parcels a parcel's value level is measured against: houses, condos, or none."""
    if is_house(row):
        return "house"
    return "condo" if use_group(row) == "condo" else None


def footprint(row, shape):
    """The polygon's footprint key for a condo or house-coded parcel (plan_units); else None."""
    if shape and (use_group(row) == "condo" or text(row["nucleus_use_cd"]) in config.HOUSE_CODES):
        return shared_shapes.footprint_key(shape)
    return None


def plan_units(rows, keys):
    """{apn} of the house-coded parcels whose polygon is also a condo unit's. keys: {apn: footprint}."""
    condo = {keys[r["apn"]] for r in rows if r["apn"] in keys and use_group(r) == "condo"}
    return {r["apn"] for r in rows if r["apn"] in keys and use_group(r) != "condo" and keys[r["apn"]] in condo}


def street(row):
    """Street name, type and post-direction as the layer spells them ("CHASE LN", "C ST")."""
    return " ".join(p for p in (text(row["situs_street"]), text(row["situs_suffix"]), text(row["situs_post_dir"])) if p)


def fraction(value):
    """SITUS_FRACTION when it is a fraction ("1/2"); the field also holds stray digits and letters."""
    value = text(value)
    return value if re.fullmatch(r"[0-9]+/[0-9]+", value) else ""


DIRECTIONS = frozenset({"N", "S", "E", "W", "NE", "NW", "SE", "SW"})


def direction(value):
    """SITUS_PRE_DIR as a compass direction ("N." and "_E" read N and E); "" for anything else (the
    field also holds "LA", "PP", "`")."""
    value = re.sub(r"[^A-Z]", "", text(value).upper())
    return value if value in DIRECTIONS else ""


def zip5(value):
    z = text(value)[:5]
    return z if len(z) == 5 and z.isdigit() else None


def center(row):
    x, y = row["x_coord"], row["y_coord"]
    return stateplane.to_lonlat(x, y) if x and y else None


def baths(value):
    """BATHS has an implied decimal ("025" is 2.5); None when 0 or blank."""
    n = number(value)
    return n / 10 if n else None


def assessed(row):
    return number(row["asr_land"]) + number(row["asr_impr"])


def ppsf(row):
    sqft = number(row["total_lvg_area"])
    return assessed(row) / sqft if sqft > 400 and number(row["asr_impr"]) > 0 else None


def record(row, *, est, rate):
    """One parcel row (config.PARCEL_FIELDS) as a RollRecord."""
    land, imp = number(row["asr_land"]), number(row["asr_impr"])
    taxable = row["taxstat"] == config.TAXABLE
    hox = taxable and row["ownerocc"] == config.OWNER_OCCUPIED
    house_no = number(row["situs_address"]) or None
    return RollRecord(
        pid=row["apn"],
        roll_year=config.ROLL_YEAR,
        use_group=use_group(row),
        house_use=is_house(row),
        sqft=number(row["total_lvg_area"]),
        land=land,
        imp=imp,
        net_taxable=max(0, land + imp - (config.HOX if hox else 0)),
        taxable=taxable,
        re_exempt=False,  # the layer carries no partial exemptions (config.HOX)
        exempt_unknown=taxable and institutional(row),
        hox=hox,
        units=number(row["unitqty"]) or None,
        yb=None,          # the layer has no year built (YEAR_EFFECTIVE is a 2-digit cut-form date)
        eff_yb=None,
        beds=number(row["bedrooms"]) or None,
        baths=baths(row["baths"]),
        base_year=shown_year(row, est),
        market_reset=base_year.market_reset(est, row["fractint"], assessed(row), text(row["doctype"])),
        house_no=house_no,
        fraction=fraction(row["situs_fraction"]),
        direction=direction(row["situs_pre_dir"]),
        street=street(row),
        unit=text(row["situs_suite"]),
        city=text(row["situs_community"]).title() or areas.CITIES.get(text(row["overlay_juris"]), ""),
        zip5=zip5(row["situs_zip"]),
        center=center(row),
        rate=rate,
    )


def levels(rows):
    """{apn: value level} for every house and condo with a size and a value (base_year.LocalLevel,
    against its own group's priced LEVEL_YEARS sale deeds)."""
    out = {}
    for group in ("house", "condo"):
        members = [(r, center(r), ppsf(r)) for r in rows if peer_group(r) == group]
        members = [(r, c, v) for r, c, v in members if c and v]
        sales = {r["apn"]: (c[0], c[1], v) for r, c, v in members
                 if base_year.doc_year(r["docdate"]) in base_year.LEVEL_YEARS and text(r["doctype"]) in base_year.SALE_TYPES
                 and base_year.priced(assessed(r), base_year.doc_year(r["docdate"]))}
        local = base_year.LocalLevel(list(sales.values()), KX)
        for r, c, v in members:
            out[r["apn"]] = local.level(c, v, skip=sales.get(r["apn"]))
    return out


def _house_sales(rows, level):
    """(DocDate, level) of every house sold by deed with a level."""
    return [(base_year.doc_date(r["docdate"]), level[r["apn"]]) for r in rows
            if peer_group(r) == "house" and text(r["doctype"]) in base_year.SALE_TYPES and level.get(r["apn"])]


def curve_of(rows, level):
    """The calendar market curve from every house sold by deed (base_year.market_curve)."""
    return base_year.market_curve((d and d.year, lv) for d, lv in _house_sales(rows, level))


def value_curve_of(rows, level):
    """The value curve: the same deeds dated before the lien date, keyed by the base year each sets."""
    return base_year.market_curve(((boe.base_year_of(d.year, d.month), lv) for d, lv in _house_sales(rows, level)
                                   if d and d.year <= base_year.LAST), base_year.ROLL_LIEN)


def estimate_of(row, level, curve, value_curve):
    """Houses and condos only: a value level is what tells a sale from a transfer, and other uses
    have no peers to measure it against, so their base year is unknown (None)."""
    if peer_group(row) is None:
        return base_year.Estimate(None, "none")
    return base_year.estimate(base_year.doc_year(row["docdate"]), text(row["doctype"]), level.get(row["apn"]), curve,
                              assessed(row), value_curve)


def shown_year(row, est):
    """The base year the parcel shows (base_year.shown_year)."""
    return base_year.shown_year(est, base_year.doc_date(row["docdate"]), assessed(row))


def _require(relative, target):
    path = ROOT / relative
    if not path.exists():
        raise SystemExit(f"{relative} is missing: run python3 -I pipeline/fetch.py --county sd --only {target}")
    return path


def log(start, msg):
    print(f"  [sd {time.monotonic() - start:5.1f}s] {msg}", file=sys.stderr, flush=True)


class Inputs:
    """counties.base.CountyInputs over the SD raw files."""

    perimeters = None  # no fire perimeters in SD

    def __init__(self):
        start = time.monotonic()
        self.rates = rates.load(_require(config.RATES_XLSX, "rates"))
        self.areas = areas.Areas.load(_require(config.AREAS_DIR, "areas"))
        self.file = sources.ParcelFile(_require(config.PARCELS_FILE, "parcels"))
        _require(f"{config.RAW}/parcels.json", "parcels")
        keep = set(config.PARCEL_FIELDS)
        rows, keys = [], {}
        for row, shape in self.file.rows():
            row = {k: v for k, v in row.items() if k in keep}
            rows.append(row)
            if key := footprint(row, shape):
                keys[row["apn"]] = key
        units = plan_units(rows, keys)
        del keys
        for row in rows:
            row["plan_unit"] = row["apn"] in units
        log(start, f"parcels: {len(rows):,}; {self.file.no_apn:,} rows with no APN, "
                   f"{sum(self.file.repeats.values()):,} repeating one; {len(units):,} house-coded condo plan units")
        self.levels = levels(rows)
        self.curve = curve_of(rows, self.levels)
        self.value_curve = value_curve_of(rows, self.levels)
        log(start, f"levels: {sum(v is not None for v in self.levels.values()):,}; curve "
                   + " ".join(f"{y}:{math.exp(v):.2f}" for y, v in self.curve.items()))
        self.estimates = {}
        self._records = []
        self.unrated = 0
        for row in rows:
            est = estimate_of(row, self.levels, self.curve, self.value_curve)
            self.estimates[row["apn"]] = est
            rate = self.rates.get(text(row["tranum"]).zfill(5))
            if rate is None:
                self.unrated += 1
                rate = config.GENERAL_LEVY
            self._records.append(record(row, est=est, rate=rate))
        self.rows = rows
        self.pids = {r.pid for r in self._records}
        log(start, f"records: {len(self._records):,}; {self.unrated:,} with a rate area not in the rate book")

    def records(self):
        return iter(self._records)

    def shapes(self):
        return self.file.shapes(self.pids)

    def close(self):
        pass


class SanDiego:
    config = config.COUNTY
    fetch_targets = sd_fetch.TARGETS

    def fetch(self, only, workers):
        sd_fetch.main(only, workers)

    def open(self, store=None):
        if store is not None:
            raise SystemExit("--store is an LA store option; SD reads data/raw/sd/")
        return Inputs()


COUNTY = SanDiego()
