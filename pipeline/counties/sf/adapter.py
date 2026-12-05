"""San Francisco adapter: the FY2026-27 secured roll as counties.base.RollRecord rows.

Sources (fetch.py): the FY2026-27 XLSX roll (current values and the new property-type taxonomy), the
DataSF historical rolls 2007-2025 (sale dates and land values for the base-year estimate; the 2025
roll's legacy class codes, centers, building areas and homeowner's exemptions), EAS addresses (ZIP codes), DataSF parcels
(shapes) and the Analysis Neighborhoods (areas). Every field mapping lives here; the shared stage
never reads an SF roll field. Records and shapes come in parcel-number order.

Counts on the FY2026-27 roll (212,228 rows): use groups in config.USE_GROUPS; house_use 96,312
"Single Family Residence" with no complex type, 94,968 of them class D on the 2025 roll
(house_use), 94,414 comparable houses after the size, value, exemption and unit tests.
"""
import sys
import time
from pathlib import Path

from counties.base import RollRecord

from . import areas, base_year, config, fetch as sf_fetch, situs, sources

ROOT = Path(__file__).resolve().parents[3]


def ownership(text):
    """OWNRPRCNT as a share (1 for the whole parcel; the roll writes 0.33333000000000002)."""
    try:
        return round(float(text), 4)
    except (TypeError, ValueError):
        return 0.0


def use_group(row):
    return config.USE_GROUPS.get((row["PropertyUse"], row["PropertyType"], row["ComplexType"]), "other")


def is_house_use(row, legacy_class):
    """Dwelling (class D) on the last legacy roll and a single family residence with no complex type
    on this one (config.HOUSE_CLASSES, HOUSE_TYPE)."""
    return legacy_class in config.HOUSE_CLASSES and (row["PropertyType"], row["ComplexType"]) == config.HOUSE_TYPE


def history_of(hist, row):
    """The parcel's {roll_year: (land, imp, sale)}, this roll included."""
    return {**hist, config.ROLL_YEAR: (sources.number(row["RP1LNDVAL"]), sources.number(row["RP1IMPVAL"]),
                                       sources.yymmdd(row["RECURRSALD"]))}


def owner_changed(row, hox_before):
    """Whether the homeowner's exemption came on or went off since the last legacy roll (hox_before:
    that roll's; None when the parcel wasn't on it): the mark of a new owner."""
    return hox_before is not None and hox_before != (row["EXEMPTYPE"].strip() == config.HOX)


def record(pid, row, *, est, legacy_class, legacy_area, center, zip5, hox_before=None):
    """One FY2026-27 roll row (sources.CURRENT_FIELDS) as a RollRecord."""
    n = sources.number
    land, imp = n(row["RP1LNDVAL"]), n(row["RP1IMPVAL"])
    exemption = row["EXEMPTYPE"].strip()
    where = situs.parse(row["PROPLOC"])
    yb = n(row["YRBLT"])
    roll = n(row["ROLLYEAR"])
    return RollRecord(
        pid=pid,
        roll_year=2000 + roll if roll else None,
        use_group=use_group(row),
        house_use=is_house_use(row, legacy_class),
        sqft=n(row["SQFT"]) or legacy_area or 0,
        land=land,
        imp=imp,
        net_taxable=max(0, land + imp + n(row["RP1FXTVAL"]) + n(row["RP1PPTVAL"])
                        - n(row["RP1EXMVL1"]) - n(row["RP1EXMVL2"])),  # EXMVL1 homeowner's, EXMVL2 misc
        taxable=row["TaxableStatus"] in config.TAXABLE,
        re_exempt=exemption not in ("", config.HOX),
        hox=exemption == config.HOX,
        units=n(row["UNITS"]),
        yb=yb or None,
        eff_yb=None,
        beds=n(row["BEDS"]) or None,  # 0 or blank: unknown, not "no bedrooms"
        baths=n(row["BATHS"]) or None,
        base_year=base_year.base_year(est, owner_changed(row, hox_before)),
        market_reset=base_year.market_reset(est, ownership(row["OWNRPRCNT"])),
        house_no=where.house_no,
        fraction="",
        direction="",
        street=where.street,
        unit=where.unit,
        city=config.CITY,
        zip5=zip5,
        center=center,
        rate=config.RATE,
    )


def _require(relative, target):
    path = ROOT / relative
    if not path.is_file():
        raise SystemExit(f"{relative} is missing: run python3 -I pipeline/fetch.py --county sf --only {target}")
    return path


def log(start, msg):
    print(f"  [sf {time.monotonic() - start:5.1f}s] {msg}", file=sys.stderr, flush=True)


class Inputs:
    """counties.base.CountyInputs over the SF raw files."""

    perimeters = None  # no fire perimeters in SF

    def __init__(self):
        start = time.monotonic()
        for year in config.ROLL_COUNTS:
            _require(f"{config.ROLLS_DIR}/roll-{year}.csv.gz", "rolls")
        current = sources.current_roll(_require(config.ROLL_CSV, "roll"))
        log(start, f"roll {config.FISCAL_YEAR}: {len(current):,} rows")
        hist, legacy = sources.history(ROOT / config.ROLLS_DIR, current.keys())
        log(start, f"rolls {min(config.ROLL_COUNTS)}-{max(config.ROLL_COUNTS)}: {len(hist):,} parcels with history")
        geoms, centroids = sources.shapes(_require(config.SHAPES_FILE, "shapes"), current.keys())
        log(start, f"shapes: {len(geoms):,} parcels")
        situses = {pid: situs.parse(row["PROPLOC"]) for pid, row in current.items()}
        zips = sources.zips(_require(config.ADDRESSES_FILE, "addresses"), situses)
        log(start, f"addresses: ZIP for {len(zips):,} parcels")
        self.areas = areas.Areas.load(_require(config.AREAS_FILE, "areas"))
        self.order = sorted(current)
        self._geoms = geoms
        self._records = []
        self.estimates = {}  # pid -> base_year.Estimate, for validate.py
        for pid in self.order:
            row = current[pid]
            est = base_year.estimate(history_of(hist.pop(pid, {}), row))
            self.estimates[pid] = est
            self._records.append(record(
                pid, row, est=est, legacy_class=legacy.klass.get(pid, ""), legacy_area=legacy.area.get(pid, 0),
                center=legacy.center.get(pid) or centroids.get(pid), zip5=zips.get(pid),
                hox_before=legacy.hox.get(pid)))
        self.current = current
        self.legacy = legacy
        log(start, f"records: {len(self._records):,}")

    def records(self):
        return iter(self._records)

    def shapes(self):
        return ((pid, self._geoms[pid]) for pid in self.order if pid in self._geoms)

    def close(self):
        pass


class SanFrancisco:
    config = config.COUNTY
    fetch_targets = sf_fetch.TARGETS

    def fetch(self, only, workers):
        sf_fetch.main(only, workers)

    def open(self, store=None):
        if store is not None:
            raise SystemExit("--store is an LA store option; SF reads data/raw/sf/")
        return Inputs()


COUNTY = SanFrancisco()
