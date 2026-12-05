"""Sonoma County adapter: the County's public parcel layer (the 2026 roll on its polygons) as
counties.base.RollRecord rows.

Sources (fetch.py): the parcel archive (data/raw/son/parcels/), the ZIP code areas and the FY2026-27
Multi-Year Tax Rates book. Every field mapping lives here; the shared stage never reads a Sonoma
field. Records and shapes come in APN order.

A row is a roll record when the layer carries its 2026 values (Value601RollYear 2026), or when it
has no values but an active assessment (AsmtStatus "A") with a non-taxable code (config.NON_TAXABLE):
public land, drawn as exempt. Rows with neither (common areas, gaps, rights of way with no
assessment, 147 taxable-coded parcels with no values yet) are not.
"""
import sys
import time
from pathlib import Path

from counties.base import RollRecord

from . import areas, base_year, config, fetch as son_fetch, rates, sources

ROOT = Path(__file__).resolve().parents[3]


def number(v):
    return int(v) if isinstance(v, (int, float)) else 0


def on_roll(a):
    """The roll year a row's values are from; None when the row is not a roll record."""
    if a.get("Value601RollYear"):
        return a["Value601RollYear"]
    if a.get("AsmtStatus") == "A" and a.get("TaxabilityFull") in config.NON_TAXABLE:
        return config.ROLL_YEAR
    return None


def use_group(a):
    kind, code = a.get("UseCodeType"), a.get("UseCode") or ""
    group = config.USE_GROUPS.get((kind, code))
    if group:
        return group
    return "ci" if kind == "Commercial" and code[:2] in config.CI_CODES else "other"


def is_house_use(a):
    return a.get("UseCodeType") == "Residential" and a.get("UseCode") in config.HOUSE_CODES


def sales(a):
    """The row's priced sales, latest first (base_year.Sale)."""
    out = []
    for when, price, kind, multi in (("SaleRecordingDate", "SaleSalesPrice", "SaleTranserType", "SaleMultiParcel"),
                                     ("SalePriorRecordingDate", "SalePriorSalesPrice", "SalePriorTransferType",
                                      "SalePriorMultiParcel")):
        on = sources.day(a.get(when))
        if on and number(a.get(price)) > 0:
            out.append(base_year.Sale(on, a[price], (a.get(kind) or "").strip().upper(), bool(a.get(multi))))
    return out


def improvements(a):
    """The structure plus real-property fixtures: the improvement value a base value covers."""
    return number(a.get("Value601Structure")) + number(a.get("Value601FixturesRP"))


def building(a):
    """The building and latest document the base-year estimate weighs (base_year.Building)."""
    return base_year.Building(built=year(a.get("BuildingPrimaryYearBuilt")),
                              effective=year(a.get("BuildingPrimaryEffectiveYear")),
                              doc=sources.day(a.get("CurrentDocDate")))


def estimate(a, priced=None):
    """The row's base_year.Estimate, from its priced sales or from `priced` in their place."""
    land = number(a.get("Value601Land"))
    return base_year.estimate(sales(a) if priced is None else priced, land, land + improvements(a),
                              config.ROLL_YEAR, config.INFLATION, building(a))


def units(a):
    primary, second = a.get("BuildingPrimaryUnitCount"), a.get("BuildingSecondaryUnitCount")
    if primary is None and second is None:
        return None
    return number(primary) + number(second)


def baths(a):
    full, half = number(a.get("BuildingPrimaryBaths")), number(a.get("BuildingPrimaryHalfBaths"))
    if not full and not half:
        return None
    return full + half / 2 if half else full


def house_no(text):
    text = (text or "").strip()
    return int(text) if text.isdigit() and int(text) > 0 else None


def street(a):
    return " ".join(p for p in ((a.get("SitusStreetName") or "").strip(), (a.get("SitusStreetType") or "").strip()) if p)


def year(v):
    return v if isinstance(v, int) and v > 0 else None


def record(pid, a, *, est, rate, zip5):
    """One parcel row (its attributes) as a RollRecord."""
    lon, lat = a.get("Long"), a.get("Lat")
    return RollRecord(
        pid=pid,
        roll_year=on_roll(a),
        use_group=use_group(a),
        house_use=is_house_use(a),
        sqft=number(a.get("BuildingPrimarySize")),
        land=number(a.get("Value601Land")),
        imp=improvements(a),
        net_taxable=number(a.get("Value601NetValue")),  # every value less the homeowner's and other exemptions
        taxable=a.get("TaxabilityFull") not in config.NON_TAXABLE,
        re_exempt=number(a.get("Value601ExemptionOther")) > 0,
        hox=number(a.get("Value601ExemptionHomeowner")) > 0,
        units=units(a),
        yb=year(a.get("BuildingPrimaryYearBuilt")),
        eff_yb=year(a.get("BuildingPrimaryEffectiveYear")),
        beds=number(a.get("BuildingPrimaryBedRooms")) or None,  # 0 or blank: unknown
        baths=baths(a),
        base_year=base_year.base_year(est),
        market_reset=base_year.market_reset(est),
        house_no=house_no(a.get("SitusStreetNo")),
        fraction="",
        direction=(a.get("SitusDirection") or "").strip(),
        street=street(a),
        unit=(a.get("SitusUnitNumber") or "").strip().lstrip("#").strip(),
        city=areas.situs_city(a.get("SitusFormatted2"), a.get("POCity")),
        zip5=zip5,
        center=(lon, lat) if isinstance(lon, float) and isinstance(lat, float) else None,
        rate=rate,
    )


def _require(relative, target):
    path = ROOT / relative
    if not path.exists() or (path.is_dir() and not (path / "manifest.json").exists()):
        raise SystemExit(f"{relative} is missing: run python3 -I pipeline/fetch.py --county son --only {target}")
    return path


def log(start, msg):
    print(f"  [son {time.monotonic() - start:5.1f}s] {msg}", file=sys.stderr, flush=True)


class Inputs:
    """counties.base.CountyInputs over the Sonoma raw files."""

    perimeters = None  # the 2017-2020 fires are rebuilt or vacant on this roll; no burned-lot marks

    def __init__(self):
        start = time.monotonic()
        rows, self._geoms = sources.parcels(_require(config.PARCELS_DIR, "parcels"))
        log(start, f"parcels: {len(rows):,} APNs, {len(self._geoms):,} with a shape")
        table = rates.load(_require(config.RATES_FILE, "rates"), config.RATES_TAX_YEAR)
        zips = sources.Zips(_require(config.ZIPS_DIR, "zips"))
        self.rows = {pid: a for pid, a in rows.items() if on_roll(a) is not None}
        self.order = list(self.rows)
        self.estimates = {}  # pid -> base_year.Estimate, for validate.py
        self._records = []
        named = []
        missing_rate = 0
        for pid in self.order:
            a = self.rows[pid]
            est = self.estimates[pid] = estimate(a)
            rate = table.get(a.get("TaxRateArea") or "")
            if rate is None:
                missing_rate += 1
                rate = config.ONE_PERCENT
            rec = record(pid, a, est=est, rate=rate, zip5=zips.at((a.get("Long"), a.get("Lat"))))
            self._records.append(rec)
            named.append((rec.center, areas.place(a.get("CityType") == "Incorporated",
                                                  a.get("SitusFormatted2"), a.get("POCity"))))
        self.missing_rate = missing_rate
        self.areas = areas.Areas(named)
        log(start, f"records: {len(self._records):,} ({len(rows) - len(self._records):,} rows not on the roll;"
                   f" {missing_rate:,} with no rate in the book)")

    def records(self):
        return iter(self._records)

    def shapes(self):
        return ((pid, self._geoms[pid]) for pid in self.order if pid in self._geoms)

    def close(self):
        pass


class Sonoma:
    config = config.COUNTY
    fetch_targets = son_fetch.TARGETS

    def fetch(self, only, workers):
        son_fetch.main(only, workers)

    def open(self, store=None):
        if store is not None:
            raise SystemExit("--store is an LA store option; Sonoma reads data/raw/son/")
        return Inputs()


COUNTY = Sonoma()
