"""Contra Costa adapter: the Assessor's public parcel layer (snapshot.py) as counties.base.RollRecord
rows. Every field mapping lives here; the shared stage never reads a CC layer field. Records and
shapes come in parcel-number order.

Rows on 2026-12-04: 387,980, for 387,620 parcel numbers. The 1,470 rows with no use code have no
value, tax rate area or deed either (placeholder numbers like "560010XXX": roads and slivers off the
roll) and are left out.
"""
import math
import sys
import time
from pathlib import Path

from counties.base import RollRecord

from . import areas, base_year, config, deeds, fetch as cc_fetch, sources, tra

ROOT = Path(__file__).resolve().parents[3]
KX = math.cos(math.radians(config.COUNTY.latitude))
DIRECTIONS = {"N", "S", "E", "W"}

text, number = sources.text, sources.number


def use_code(row):
    return row.get("USE_CODE")


def use_group(row):
    return config.USE_GROUPS.get(use_code(row), "other")


def peer_group(row):
    """The parcels a parcel's value level is measured against: houses, condos, or none."""
    if use_code(row) in config.HOUSE_CODES:
        return "house"
    return "condo" if use_code(row) in config.CONDO_CODES else None


def street_parts(row):
    """(direction, street) from S_STR_NM and S_STR_SUF: a leading N/S/E/W word is the direction
    when more follows ("S BROADWAY" -> ("S", "BROADWAY"))."""
    words = text(row.get("S_STR_NM")).split()
    direction = ""
    if len(words) > 1 and words[0] in DIRECTIONS:
        direction, words = words[0], words[1:]
    return direction, " ".join(words + [text(row.get("S_STR_SUF"))]).strip()


def zip5(value):
    z = str(value) if isinstance(value, int) else text(value)
    return z if len(z) == 5 and z.isdigit() else None


def assessed(row):
    return number(row.get("LAND_VALUE")) + number(row.get("IMP_VAL"))


def ppsf(row):
    sqft = number(row.get("TLA"))
    return assessed(row) / sqft if sqft > 400 and number(row.get("IMP_VAL")) > 0 else None


def year_built(row):
    for field in ("YR_HS_BLT", "YR_BUILT"):
        y = number(row.get(field))
        if 1800 < y <= config.ROLL_YEAR + 1:
            return y
    return None


def exemptions(row):
    """[(code, amount)] of XMP_CODE1/XMP_AMT1 and XMP_CODE2/XMP_AMT2 with an amount."""
    pairs = ((text(row.get("XMP_CODE1")), number(row.get("XMP_AMT1"))),
             (text(row.get("XMP_CODE2")), number(row.get("XMP_AMT2"))))
    return [(code, amount) for code, amount in pairs if amount > 0]


def record(pid, row, *, est, rate, center):
    """One parcel row as a RollRecord."""
    land, imp, personal = number(row.get("LAND_VALUE")), number(row.get("IMP_VAL")), number(row.get("PER_PRPTY"))
    exempt = exemptions(row)
    direction, street = street_parts(row)
    fraction = text(row.get("S_FRAC"))
    return RollRecord(
        pid=pid,
        roll_year=config.ROLL_YEAR,
        use_group=use_group(row),
        house_use=use_code(row) in config.HOUSE_CODES,
        sqft=number(row.get("TLA")),
        land=land,
        imp=imp,
        net_taxable=max(0, land + imp + personal - sum(a for _, a in exempt)),
        taxable=use_code(row) not in config.NOT_TAXABLE and land + imp + personal > 0,
        re_exempt=any(code != config.HOX for code, _ in exempt),  # a fact: net_taxable decides
        hox=any(code == config.HOX for code, _ in exempt),
        units=config.UNITS.get(use_code(row)),
        yb=year_built(row),
        eff_yb=None,
        beds=None,   # the layer has no bedrooms or bathrooms
        baths=None,
        base_year=base_year.base_year(est),
        imp_base_year=base_year.imp_base_year(est),
        market_reset=base_year.market_reset(est),
        pending=base_year.pending(est),
        house_no=number(row.get("S_STR_NBR")) or None,
        fraction=fraction if "/" in fraction else "",  # the field mostly holds stray digits
        direction=direction,
        street=street,
        unit=text(row.get("S_APT_NBR")),
        city=text(row.get("s_city")).title(),
        zip5=zip5(row.get("S_ZIP")),
        center=center,
        rate=rate if rate is not None else 0.0,
    )


def levels(rows, centers):
    """{apn: value level} for every house and condo with a size and a value (base_year.LocalLevel,
    against its own group's LEVEL_YEARS deeds)."""
    out = {}
    for group in ("house", "condo"):
        members = [(apn, centers.get(apn), ppsf(row)) for apn, row in rows.items() if peer_group(row) == group]
        members = [(apn, c, v) for apn, c, v in members if c and v]
        sales = {apn: (c[0], c[1], v) for apn, c, v in members
                 if sources.deed_year(rows[apn]) in base_year.LEVEL_YEARS}
        local = base_year.LocalLevel(list(sales.values()), KX)
        for apn, c, v in members:
            out[apn] = local.level(c, v, skip=sales.get(apn))
    return out


def deed_of(row):
    """The parcel's latest deed read against its value (deeds.Deed)."""
    return deeds.deed(sources.deed_date(row), assessed(row), config.ROLL_YEAR)


def curves_of(rows, level):
    """{peer group: market curve} from every house, and every condo, deeded before the lien date, by
    the base year its deed would set (base_year.market_curve): each group's levels are against its
    own peers, so each has its own."""
    deeds_by = {"house": [], "condo": []}
    for apn, row in rows.items():
        group = peer_group(row)
        if group and level.get(apn):
            deed = deed_of(row)
            if not deed.after_lien:
                deeds_by[group].append((deed.year, level[apn]))
    return {group: base_year.market_curve(d) for group, d in deeds_by.items()}


def screens_of(rows, level, curves):
    """{peer group: base_year.screen} from the group's deeds that pass FIT and can be priced: before
    the lien date, not new construction and not a decline."""
    samples = {"house": [], "condo": []}
    for apn, row in rows.items():
        group, lv = peer_group(row), level.get(apn)
        if not (group and lv):
            continue
        deed, built = deed_of(row), year_built(row)
        if (deed.year is None or deed.priced is None or deed.decline or deed.after_lien
                or (built is not None and deed.year <= built + 1)
                or not base_year.fits(lv, deed.year, curves[group])):
            continue
        samples[group].append((deed.year, lv, deed.priced))
    return {group: base_year.screen(s) for group, s in samples.items()}


def estimate_of(row, level, curves, screens):
    """Houses and condos only, each on its group's curve and screen: a value level is what tells a
    sale from a transfer, and other uses have no peers to measure it against, so their base year is
    unknown."""
    group = peer_group(row)
    if group is None:
        return base_year.Estimate(None, "none")
    screened = frozenset(y for y, s in screens[group].items() if s["screened"])
    return base_year.estimate(deed_of(row), level, curves[group], year_built(row), screened,
                              deeds.price_years(assessed(row), config.ROLL_YEAR))


def book_rates(path):
    """({area: rate} from the rate book, brought forward to the roll's year; the changes made)."""
    rates, lines, districts = tra.load_book(path, config.RATES_TRAS)
    unnamed = sorted(set(tra.matured(districts, config.FISCAL_YEAR)) - set(config.RATE_DROPS.values()))
    if unnamed:
        raise SystemExit(f"{path.name}: bonds maturing before {config.FISCAL_YEAR} that config.RATE_DROPS "
                         f"doesn't name: {unnamed}")
    return tra.revise(rates, lines, config.RATE_DROPS, config.RATE_ADDS)


def _require(relative, target):
    path = ROOT / relative
    if not path.exists():
        raise SystemExit(f"{relative} is missing: run python3 -I pipeline/fetch.py --county cc --only {target}")
    return path


def log(start, msg):
    print(f"  [cc {time.monotonic() - start:5.1f}s] {msg}", file=sys.stderr, flush=True)


class Inputs:
    """counties.base.CountyInputs over the CC snapshot, rate book and area files."""

    perimeters = None  # no fire layer for Contra Costa

    def __init__(self):
        start = time.monotonic()
        snap = _require(f"{config.SNAPSHOT_DIR}/manifest.json", "snapshot").parent
        rates, self.rate_changes = book_rates(_require(config.RATES_PDF, "rates"))
        self.areas = areas.Areas.load(_require(config.CITIES_FILE, "areas"), _require(config.CDP_FILE, "areas"))
        parcels = sources.parcels(snap, keep=lambda a: a.get("APN") and use_code(a) is not None)
        log(start, f"snapshot: {len(parcels):,} parcels on the roll")
        self.order = sorted(parcels)
        self.rows = {apn: parcels[apn][0] for apn in self.order}
        self._geoms, centers = {}, {}
        for apn in self.order:
            geom, center = sources.geometry(parcels[apn][1])
            if geom:
                self._geoms[apn] = sources.json_text(geom)
                centers[apn] = center
        del parcels
        log(start, f"shapes: {len(self._geoms):,} parcels")
        self.levels = levels(self.rows, centers)
        self.curves = curves_of(self.rows, self.levels)
        self.screens = screens_of(self.rows, self.levels, self.curves)
        log(start, f"levels: {sum(v is not None for v in self.levels.values()):,}; curves "
                   + ", ".join(f"{g} {min(c)}-{max(c)} ({len(c)} years)" for g, c in self.curves.items())
                   + "; screened deed years " + ", ".join(
                       f"{g} {sum(v['screened'] for v in sc.values())}" for g, sc in self.screens.items()))
        area_of = {apn: text(self.rows[apn].get("TRA")) for apn in self.order}
        self.rate_fallbacks = tra.nearest_rates(rates, area_of, centers, KX)
        book = {**rates, **{area: f["rate"] for area, f in self.rate_fallbacks.items()}}
        self.estimates = {}
        self._records = []
        for apn in self.order:
            row = self.rows[apn]
            est = estimate_of(row, self.levels.get(apn), self.curves, self.screens)
            self.estimates[apn] = est
            self._records.append(record(apn, row, est=est, rate=book.get(area_of[apn]), center=centers.get(apn)))
        log(start, f"records: {len(self._records):,}; rate from the nearest listed areas for "
                   f"{sum(f['parcels'] for f in self.rate_fallbacks.values()):,} parcels in "
                   f"{len(self.rate_fallbacks)} areas the book doesn't list")

    def records(self):
        return iter(self._records)

    def shapes(self):
        return ((apn, self._geoms[apn]) for apn in self.order if apn in self._geoms)

    def close(self):
        pass


class ContraCosta:
    config = config.COUNTY
    fetch_targets = cc_fetch.TARGETS

    def fetch(self, only, workers):
        cc_fetch.main(only, workers)

    def open(self, store=None):
        if store is not None:
            raise SystemExit("--store is an LA store option; Contra Costa reads data/raw/cc/")
        return Inputs()


COUNTY = ContraCosta()
