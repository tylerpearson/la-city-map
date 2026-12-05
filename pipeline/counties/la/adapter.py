"""LA County adapter: the county store (counties/la/fetch.py) as counties.base.RollRecord rows.

Every field mapping lives here; the shared stage never reads an LA roll field. Rows and shapes come
in store order (SQLite rowid), which the shared stage relies on for deterministic comps.
"""
import sys
from collections import Counter
from pathlib import Path

import fire
from county_store import Store
from counties.base import RollRecord

from . import areas, config, reasons, tra
from . import fetch as la_fetch

ROOT = Path(__file__).resolve().parents[3]


def _int_or_none(text):
    """int() of a digit string ("0000" -> 0); None for anything else."""
    return int(text) if (text or "").isdigit() else None


def _year(text):
    """A roll base-year field as an int; None when it is blank, not a number or 0 (the roll's
    placeholder for no year on record)."""
    try:
        return int(text) or None
    except (TypeError, ValueError):
        return None


def base_year(row):
    """The land's base year. The roll records it in the roll-year convention RollRecord follows
    (a transfer recorded July to December carries the next year), so it is passed on as it is."""
    return _year(row["Roll_LandBaseYear"])


def imp_base_year(row):
    """The improvements' own base year (a rebuild or major addition sets it apart from the land's)."""
    return _year(row["Roll_ImpBaseYear"])


def roll_year(row):
    try:
        return int(row.get("RollYear"))
    except (TypeError, ValueError):
        return None


def city(row):
    """SitusCity in title case, without the trailing state ("LOS ANGELES CA" -> "Los Angeles")."""
    words = (row["SitusCity"] or "").split()
    if words and words[-1] == "CA":
        words.pop()
    return " ".join(words).title()


def zip5(row):
    z = (row["SitusZIP5"] or "").strip()
    return z if len(z) == 5 and z.isdigit() else None


def roll_center(row):
    """The roll's (lon, lat), or None when it has none."""
    lon, lat = row["CENTER_LON"], row["CENTER_LAT"]
    return (lon, lat) if lon and lat else None


def wants_reason(row):
    """Whether a roll row is a house whose land base year is recent enough to price its
    neighbours, so its portal reason code decides whether a sale at market set it."""
    year = base_year(row)
    return (row["UseCode"] in config.HOUSE_CODES and year is not None
            and config.COUNTY.recent_sale_from <= year <= config.ROLL_YEAR)


def record(row, rates, reason=None):
    """One roll row (fetch.ROLL_FIELDS) as a RollRecord. `reason` is the portal's land reason
    code (reasons.py) when the row has one: a code in config.NON_MARKET_REASONS was set by no sale
    at market."""
    return RollRecord(
        pid=row["AIN"],
        roll_year=roll_year(row),
        use_group=config.USE_GROUPS.get(row["UseType"], "other"),
        house_use=row["UseCode"] in config.HOUSE_CODES,
        sqft=row["SQFTmain"] or 0,
        land=row["Roll_LandValue"] or 0,
        imp=row["Roll_ImpValue"] or 0,
        net_taxable=row["netTaxableValue"] or 0,
        taxable=row["isTaxableParcel"] == "Y",
        re_exempt=bool(row["Roll_RealEstateExemp"]),  # a fact: netTaxableValue already nets it
        hox=(row["Roll_HomeOwnersExemp"] or 0) > 0,
        units=row["Units"],
        yb=_int_or_none(row["YearBuilt"]),
        eff_yb=_int_or_none(row["EffectiveYearBuilt"]),
        beds=row["Bedrooms"],
        baths=row["Bathrooms"],
        base_year=base_year(row),
        imp_base_year=imp_base_year(row),
        market_reset=reason not in config.NON_MARKET_REASONS,
        house_no=row["SitusHouseNo"],
        fraction=row["SitusFraction"] or "",
        direction=row["SitusDirection"] or "",
        street=row["SitusStreet"] or "",
        unit=row["SitusUnit"] or "",
        city=city(row),
        zip5=zip5(row),
        center=roll_center(row),
        rate=rates.get(row["TaxRateArea"], rates[config.DEFAULT_TRA]) / 100,
    )


def check_rate_areas(unknown, limit=config.UNKNOWN_TRA_MAX):
    """Refuse a roll with more than `limit` rows whose rate area ({area: rows}) isn't in the TRA
    file; report any that are let through."""
    n = sum(unknown.values())
    if n > limit:
        examples = ", ".join(area for area, _ in unknown.most_common(5))
        raise SystemExit(f"{n:,} roll rows have a rate area missing from {config.TRA_FILE} (e.g. {examples}); "
                         "update the file")
    if n:
        print(f"{n:,} roll rows have a rate area missing from {config.TRA_FILE}; they use "
              f"{config.DEFAULT_TRA}'s rate", file=sys.stderr)


def report_zero_rate(zero):
    """Name the rate areas ({area: rows}) whose rate in the TRA file is 0. The roll still taxes
    their parcels; the shared stage shows them as may be exempt, with no tax."""
    if zero:
        areas = ", ".join(sorted(zero))
        print(f"{sum(zero.values()):,} roll rows are in rate areas that levy nothing in {config.TRA_FILE} "
              f"({areas}); they show as may be exempt", file=sys.stderr)


def _require(relative, target):
    path = ROOT / relative
    if not path.is_file():
        fix = f"run python3 -I pipeline/fetch.py --county la --only {target}" if target else "add it by hand"
        raise SystemExit(f"{relative} is missing: {fix}")
    return path


class Inputs:
    """counties.base.CountyInputs over the LA store."""

    def __init__(self, store_path):
        self.rates = tra.load_rates(_require(config.TRA_FILE, None))
        self.perimeters = fire.Perimeters.load(_require(config.FIRE_FILE, "fires"), config.FIRES)
        self.areas = areas.Areas.load(_require(config.AREAS_FILE, "areas"))
        if not store_path.is_file():
            raise SystemExit(f"{store_path} is missing: run python3 -I pipeline/fetch.py --county la --only roll"
                             " (and --only shapes)")
        self.store = Store(store_path)
        problems = la_fetch.store_problems(self.store.db)
        if problems:
            self.store.close()
            raise SystemExit(f"{store_path} is not a finished, checked fetch ({'; '.join(problems)}): "
                             "run python3 -I pipeline/fetch.py --county la (it resumes, then checks the counts)")
        try:
            self.reasons = reasons.load(self.store.db)
        except SystemExit:
            self.store.close()
            raise

    def records(self):
        unknown, zero, uncoded = Counter(), Counter(), 0
        for row in self.store.roll():
            area = row["TaxRateArea"]
            if area not in self.rates:
                unknown[area] += 1
            elif self.rates[area] <= 0:
                zero[area] += 1
            reason = self.reasons.get(row["AIN"])
            if reason is None and wants_reason(row):
                uncoded += 1
            yield record(row, self.rates, reason)
        check_rate_areas(unknown)
        report_zero_rate(zero)
        if uncoded:
            raise SystemExit(f"{uncoded:,} recent houses have no reason code in the store: "
                             "run python3 -I pipeline/fetch.py --county la --only reasons")

    def shapes(self):
        return self.store.shapes()

    def close(self):
        self.store.close()


def fetch_reasons(workers):
    """Fetch the portal reason code of every house wants_reason picks from the stored roll."""
    db = la_fetch.open_store()
    try:
        problems = la_fetch.store_problems(db)
        if any(p.startswith("roll:") for p in problems):
            raise SystemExit(f"the roll fetch is not finished and checked ({'; '.join(problems)}): "
                             "run python3 -I pipeline/fetch.py --county la --only roll first")
        roll = Store(la_fetch.STORE)
        try:
            ains = [row["AIN"] for row in roll.roll() if wants_reason(row)]
        finally:
            roll.close()
        reasons.fetch(db, ains, workers)
    finally:
        db.close()


class LACounty:
    config = config.COUNTY
    fetch_targets = ("roll", "shapes", "reasons", "fires", "dins", "areas")

    def fetch(self, only, workers):
        """The roll and shapes, then the reason codes of the roll's recent houses (with no --only);
        or one target."""
        if only != "reasons":
            la_fetch.main(workers, only)
        if only in (None, "reasons"):
            fetch_reasons(workers)

    def open(self, store=None):
        return Inputs(Path(store) if store else ROOT / config.STORE)


COUNTY = LACounty()
