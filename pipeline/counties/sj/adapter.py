"""San Joaquin adapter: the county's Parcels layer (snapshot.py) as counties.base.RollRecord rows.

Every field mapping lives here; the shared stage never reads a San Joaquin field. Records and shapes
come in APN order. Counts on 2026-12-04: 253,737 layer rows, 252,580 of them on the roll
(VALUE_ROLL_YEAR 2026) as 252,579 parcels, 179,719 single family dwellings (USECODE 10).
"""
import re
import sys
import time
from pathlib import Path

from counties.base import RollRecord

from . import areas, base_year, config, fetch as sj_fetch, sources, tra

ROOT = Path(__file__).resolve().parents[3]
ADDRESS_TAIL = re.compile(r"\s*(.*?)\s+CA\s+(\d{5})(?:-\d{4})?\s*$")
# SITUSNUMBER: a house number, one with a fraction or letter ("123 1/2", "222 A", "1509A"), or a
# space in a park on leased land ("2Q5" in River Club, Tracy).
HOUSE_NUMBER = re.compile(r"(\d+)(?:\s+(\S+)|([A-Z]))?")
# A community the layer appends to the street, cut off at the field's width on some rows:
# "SARATOGA RD (RIVER CLUB)", "(RIVER CLUB", "(RIVER CLU".
STREET_SUFFIX = re.compile(r"\s*\([^)]*\)?\s*$")


def number(value):
    """An int from the layer's integers and digit strings; 0 for blank or anything else."""
    if isinstance(value, int):
        return value
    text = (value or "").strip()
    return int(text) if text.isdigit() else 0


def year_built(text):
    """YEAR_BUILT as a year; None when blank, zero or not a year."""
    y = number(text)
    return y if 1800 < y <= config.ROLL_YEAR + 1 else None


def situs_number(text):
    """(house number, what follows it, space) from SITUSNUMBER: (123, "", ""), (123, "1/2", ""),
    (1509, "A", ""), or (None, "", "2Q5") for a space; (None, "", "") when blank."""
    text = " ".join((text or "").split())
    m = HOUSE_NUMBER.fullmatch(text)
    if m:
        return int(m.group(1)) or None, m.group(2) or m.group(3) or "", ""
    return None, "", text


def street(row):
    name = STREET_SUFFIX.sub("", (row["SITUSTREET"] or "").strip())
    return " ".join(p for p in (name, (row["SITUSTYPE"] or "").strip()) if p)


def city_zip(row):
    """(display city, ZIP) from FULL_ADDRESS, "6855 W SAINT ANDREWS LN TRACY CA 95377": the postal
    city after the situs, title case. ("", None) when the address doesn't end in "CA" and a ZIP."""
    full = " ".join((row["FULL_ADDRESS"] or "").split())
    situs = " ".join(p for p in ((row["SITUSNUMBER"] or "").strip(), (row["SITUSDIRECTION"] or "").strip(),
                                 (row["SITUSTREET"] or "").strip(), (row["SITUSTYPE"] or "").strip()) if p)
    rest = full[len(situs):] if situs and full.startswith(situs) else full
    m = ADDRESS_TAIL.fullmatch(rest)
    if not m:
        return "", None
    return m.group(1).title(), m.group(2)


def baths(row):
    whole, half = number(row["BATHROOM_WHOLE"]), number(row["BATHROOM_HALF"])
    return (whole + half / 2) if whole or half else None


def record(apn, row, *, est, rate, center):
    """One roll row (sources.FIELDS) as a RollRecord."""
    n = number
    land, imp = n(row["LAND_VALUE"]), n(row["STRUCTURE_VALUE"])
    gross = land + imp + n(row["FIXED_EQUIP_VALUE"]) + n(row["TREE_VINE_VALUE"]) + n(row["PERS_PROP_VALUE"])
    exemption = (row["EXEMPCODE"] or "").strip()
    hox = exemption == config.HOX
    code = (row["USECODE"] or "").strip()
    city, zip5 = city_zip(row)
    house_no, fraction, space = situs_number(row["SITUSNUMBER"])
    name = street(row)
    built = year_built(row["YEAR_BUILT"])
    return RollRecord(
        pid=apn,
        roll_year=n(row["VALUE_ROLL_YEAR"]) or None,
        use_group=config.USE_GROUPS.get(code, "other"),
        # A house on leased land (River Club, Tracy: no land value) is priced without its lot, so it
        # isn't compared with houses on their own lots.
        house_use=code in config.HOUSE_CODES and land > 0,
        sqft=n(row["TOTALLIV_AREA"]),
        land=land,
        imp=imp,
        # The homeowner's exemption is $7,000 (less on a value under it). Other exemptions' amounts
        # aren't in the layer: those parcels keep their gross and may be exempt (exempt_unknown).
        net_taxable=max(0, gross - (min(config.HOX_AMOUNT, gross) if hox else 0)),
        taxable=(row["MPTS_TAXABILITY_CODE"] or "").strip() not in config.NOT_TAXABLE,
        re_exempt=exemption not in ("", config.HOX),
        exempt_unknown=exemption not in ("", config.HOX),
        hox=hox,
        units=config.UNITS.get(code),
        yb=built,
        eff_yb=None,
        beds=n(row["BEDROOMS"]) or None,  # 0 or blank: unknown
        baths=baths(row),
        base_year=base_year.base_year(est),
        market_reset=base_year.market_reset(est, built),
        house_no=house_no,
        fraction=fraction,
        direction=(row["SITUSDIRECTION"] or "").strip(),
        street=name,
        # A park space reads as a unit of its street: "S Saratoga Rd #2Q5".
        unit=(row["SITUSUNIT"] or "").strip() or (space if name else ""),
        city=city,
        zip5=zip5,
        center=center,
        rate=rate,
    )


def _require(relative, target):
    path = ROOT / relative
    if not path.exists():
        raise SystemExit(f"{relative} is missing: run python3 -I pipeline/fetch.py --county sj --only {target}")
    return path


def log(start, msg):
    print(f"  [sj {time.monotonic() - start:5.1f}s] {msg}", file=sys.stderr, flush=True)


class Inputs:
    """counties.base.CountyInputs over the San Joaquin raw files."""

    perimeters = None  # no fire perimeters

    def __init__(self):
        start = time.monotonic()
        snap = _require(config.SNAPSHOT_DIR, "parcels")
        if not (snap / "manifest.json").exists():
            raise SystemExit(f"{config.SNAPSHOT_DIR} is incomplete: run python3 -I pipeline/fetch.py --county sj --only parcels")
        roll = sources.load_roll(snap)
        log(start, f"layer: {len(roll.rows):,} roll parcels, {roll.unvalued:,} rows off the roll, "
                   f"{roll.merged:,} APNs on several rows")
        rates = tra.load_rates(_require(config.RATES_PDF, "rates"), config.RATES_TAX_YEAR)
        self.areas = areas.Areas.load(_require(config.CITIES_FILE, "areas"), _require(config.CDP_FILE, "areas"))
        self.order = sorted(roll.rows)
        self._geoms = roll.geoms
        self.rows = roll.rows
        self.rates = rates  # TRA -> rate, for validate.py
        self.estimates = {}  # APN -> base_year.Estimate, for validate.py
        self._records = []
        missing_rate = 0
        for apn in self.order:
            row = roll.rows[apn]
            est = base_year.estimate(number(row["LAND_VALUE"]), number(row["STRUCTURE_VALUE"]),
                                     (row["MPTS_TAXABILITY_CODE"] or "").strip(), year_built(row["YEAR_BUILT"]))
            self.estimates[apn] = est
            rate = rates.get((row["TRA"] or "").strip())
            missing_rate += rate is None
            self._records.append(record(apn, row, est=est, rate=rate or 0.0, center=roll.centers.get(apn)))
        if missing_rate:
            log(start, f"rates: {missing_rate:,} parcels in a tax rate area the book doesn't list (rate 0)")
        log(start, f"records: {len(self._records):,}")

    def records(self):
        return iter(self._records)

    def shapes(self):
        return ((apn, self._geoms[apn]) for apn in self.order if apn in self._geoms)

    def close(self):
        pass


class SanJoaquin:
    config = config.COUNTY
    fetch_targets = sj_fetch.TARGETS

    def fetch(self, only, workers):
        sj_fetch.main(only, workers)

    def open(self, store=None):
        if store is not None:
            raise SystemExit("--store is an LA store option; San Joaquin reads data/raw/sj/")
        return Inputs()


COUNTY = SanJoaquin()
