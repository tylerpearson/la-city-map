"""San Bernardino County adapter: the Assessor's 2026 annual secured roll as counties.base.RollRecord
rows.

Sources (fetch.py): the roll (values, exemptions, use code, tax rate area, value base year), the
property characteristics file (size, year built, rooms, units, the owner's value base year), the
county's parcel layer (polygons, situs addresses), the prior and live parcel layers' base years and
values (base_year.py: which base years a sale at market set), the Tax Collector's rates by tax rate
area and the county's cities and communities. Every field mapping lives here; the shared stage never
reads an SB field. Records come in roll order (book, page, line); shapes in APN order.

Only the parcel itself (type 0) has a polygon. Other parcel types on the same APN, mostly
manufactured homes in parks (type 6) and timeshare interests (T), have none, so the stage leaves
them out.
"""
import sys
import time
from collections import Counter
from pathlib import Path

from counties.base import RollRecord

from . import areas, base_year as years, config, fetch as sb_fetch, sources

ROOT = Path(__file__).resolve().parents[3]


def use_group(code):
    if code in config.USE_GROUPS:
        return config.USE_GROUPS[code]
    return "ci" if code[:2] in config.CI_PREFIXES else "other"


def base_year(row, building, roll_year, history):
    """(base_year.Year, source) of a roll row: the value's calendar year from the roll's value base
    year ("roll"), less config.ROLL_BASE_YEAR_LAG; when that is 0 or blank, the billed owner's value
    base year from the characteristics file ("characteristics", if it is not after the roll year),
    already a calendar year; else unknown ("none"). base_year.base_year reads it in the roll-year
    convention and judges whether a sale at market set it. Transfer and document dates are never
    used: many transfers don't reassess.

    VAL BASE YR is the first 1 January roll that carries the value: a house bought or built in 2015
    reads 2016, and Prop 13's 1975 base roll reads 1976. OWNR-VAL-YR is already the calendar year."""
    n = sources.number
    value = n(row["LAND VALUE"]) + n(row["IMPR VALUE"])
    val = n(row["VAL BASE YR"])
    apn = sources.pid_of(row)[:9]
    if val > 0:
        return years.base_year(val - config.ROLL_BASE_YEAR_LAG, value, roll_year, history, apn), "roll"
    vy = building.value_year if building else 0
    if 0 < vy <= roll_year:
        return years.base_year(vy, value, roll_year, history, apn), "characteristics"
    return years.base_year(None, value, roll_year, history, apn), "none"


def imp_base_year(land_year, building, roll_year):
    """The improvements' own base year: the year the house was built when that is after the land's
    base year and no later than the roll, since finishing a house sets its value apart from the lot's
    (an owner-built house on a lot bought years before). None otherwise: the land's year covers both.
    The roll gives no month, so the year is the calendar year built."""
    yb = building.yb if building else None
    if land_year is None or not yb or not land_year < yb <= roll_year:
        return None
    return yb


def net_taxable(row):
    """Land, improvements and personal property (with their penalties), less every exemption."""
    n = sources.number
    gross = (n(row["LAND VALUE"]) + n(row["IMPR VALUE"]) + n(row["IMPR PEN"]) + n(row["PER PRO VAL"])
             + n(row["PER PRO PEN"]))
    return max(0, gross - n(row["EX1 AMT"]) - n(row["EX2 AMT"]) - n(row["HOX AMT"]))


def record(pid, row, *, building, site, rate, year):
    """One roll row (config.ROLL_FIELDS) as a RollRecord. `building` (sources.Building) and `site`
    (sources.Site) may be None; `year` is base_year()'s base_year.Year."""
    n = sources.number
    code = row["USE CODE"]
    b = building or sources.Building(0, None, None, None, None, None, 0)
    return RollRecord(
        pid=pid,
        roll_year=n(row["ROLL YEAR"]) or None,
        use_group=use_group(code),
        house_use=code in config.HOUSE_CODES,
        sqft=b.sqft,
        land=n(row["LAND VALUE"]),
        imp=n(row["IMPR VALUE"]),
        net_taxable=net_taxable(row),
        taxable=row["TAX STAT"] == config.TAXABLE_STATUS,
        re_exempt=n(row["EX1 AMT"]) > 0 or n(row["EX2 AMT"]) > 0,
        hox=n(row["HOX AMT"]) > 0,
        units=b.units,
        yb=b.yb,
        eff_yb=b.eff_yb,
        beds=b.beds,
        baths=b.baths,
        base_year=year.year,
        market_reset=year.market,
        pending=year.how == "pending",
        house_no=site.house_no if site else None,
        fraction="",
        direction=site.direction if site else "",
        street=site.street if site else "",
        unit="",
        city=areas.situs_city(site.city) if site else "",
        zip5=site.zip5 if site else None,
        center=site.center if site else None,
        rate=rate,
        imp_base_year=imp_base_year(year.year, building, config.ROLL_YEAR),
    )


def _require(relative, target):
    path = ROOT / relative
    if not path.is_file():
        raise SystemExit(f"{relative} is missing: run python3 -I pipeline/fetch.py --county sb --only {target}")
    return path


def log(start, msg):
    print(f"  [sb {time.monotonic() - start:5.1f}s] {msg}", file=sys.stderr, flush=True)


class Inputs:
    """counties.base.CountyInputs over the SB raw files."""

    perimeters = None  # no fire perimeters in San Bernardino County

    def __init__(self):
        start = time.monotonic()
        roll_path = _require(config.ROLL_CSV, "roll")
        self.parcels_path = _require(config.PARCELS_FILE, "parcels")
        self.rates = rates = sources.Rates.load(_require(config.RATES_FILE, "rates"))
        self.areas = areas.Areas.load(_require(config.AREAS_FILE, "areas"))
        buildings = sources.characteristics(_require(config.CHAR_CSV, "characteristics"))
        log(start, f"characteristics: {len(buildings):,} parcels")
        sites = sources.sites(self.parcels_path)
        log(start, f"parcels: {len(sites):,} APNs")
        self.stand_in = stand_in = rates.stand_ins((sources.pid_of(r), r["TRA"]) for r in sources.roll(roll_path))
        history = years.History.load(_require(config.PRIOR_FILE, "values"), _require(config.LIVE_FILE, "values"))
        self.base_year_paths = Counter()  # house records by base_year() source
        self.base_year_cases = Counter()  # house records by base_year.Year.how
        self.years = {}                   # base_year.Year of every record with a house use code, by pid
        self.stand_in_rates = Counter()   # records taxed at a stand-in area's rate, by their own area
        self.tra = {}                     # every record's tax rate area as taxed (a stand-in's for a new one)
        self.new_area = {}                # the records taxed at a stand-in's rate: their own (new) area
        self._records, self._parcel_pids = [], {}
        for r in sources.roll(roll_path):
            pid = sources.pid_of(r)
            if sources.is_parcel(pid):
                self._parcel_pids[pid[:9]] = pid
            b = buildings.get(pid)
            year, source = base_year(r, b, config.ROLL_YEAR, history)
            if r["USE CODE"] in config.HOUSE_CODES:
                self.years[pid] = year
                if sources.is_parcel(pid):
                    self.base_year_paths[source] += 1
                    self.base_year_cases[year.how] += 1
            tra = r["TRA"]
            if tra not in rates.total:
                self.stand_in_rates[tra] += 1
                self.new_area[pid] = tra
                tra = stand_in[tra]
            self.tra[pid] = tra
            site = sites.get(pid[:9]) if sources.is_parcel(pid) else None
            self._records.append(record(
                pid, r, building=b, site=site, year=year,
                rate=rates.rate(tra, sources.number(r["LAND VALUE"]), sources.number(r["IMPR VALUE"]))))
        log(start, f"roll {config.ROLL_YEAR}: {len(self._records):,} rows; house base years by source "
                   + ", ".join(f"{k} {v:,}" for k, v in sorted(self.base_year_paths.items()))
                   + "; by case " + ", ".join(f"{k} {v:,}" for k, v in sorted(self.base_year_cases.items())))
        log(start, f"rates FY{config.FISCAL_YEAR}: {sum(self.stand_in_rates.values()):,} rows in "
                   f"{len(self.stand_in_rates)} new tax rate areas take a neighbor's rate: "
                   + ", ".join(f"{t} ({n:,}) as {stand_in[t]}" for t, n in self.stand_in_rates.most_common()))

    def records(self):
        return iter(self._records)

    @property
    def parcel_pids(self):
        """The roll pids that own a polygon (type 0, sequence 000)."""
        return set(self._parcel_pids.values())

    def shapes(self):
        for apn, text in sources.shapes(self.parcels_path):
            pid = self._parcel_pids.get(apn)
            if pid:
                yield pid, text

    def close(self):
        pass


class SanBernardino:
    config = config.COUNTY
    fetch_targets = sb_fetch.TARGETS

    def fetch(self, only, workers):
        sb_fetch.main(only, workers)

    def open(self, store=None):
        if store is not None:
            raise SystemExit("--store is an LA store option; SB reads data/raw/sb/")
        return Inputs()


COUNTY = SanBernardino()
