"""San Diego's base year, estimated (the Assessor publishes none, and SanGIS carries one snapshot of
values, so no jump between rolls can be seen as in San Francisco).

Each parcel has one document date: the latest recorded ownership document of any kind (DOCDATE,
DOCTYPE). That date is when the base year was set only when the document reassessed the parcel,
which a sale does and a transfer into a trust, between spouses or from parent to child mostly does
not, though many such transfers are recorded by grant deed too. Two tests tell a sale:

  price  a sale enrolls its price, a round number, and each lien date since has multiplied it by
         that year's inflation factor (FACTORS) and truncated it to the dollar, so the value is
         the price carried along that chain (priced). Deeds of PRICED_YEARS can be tested; a
         transfer is priced by chance 1-3% of the time (validate.py "priced" chancePct).
  level  a parcel's level is its assessed $/sq ft over the median of its LOCAL_K nearest peers
         (same use group) whose LEVEL_YEARS deed is priced; the market curve is the most common
         level (log mode) of every house sold by deed in a year, which is where a year's market
         sales sit today after Prop 13's factors.

Then:
  doc    a sale deed (SALE_TYPES) that is priced and at least FIT of its year's curve, or at least
         its era's SALE_FIT, priced or not: the year of the deed ("about" that year on the site);
  priced any other document whose value is priced for its year and at least TRANSFER_FIT of
         its era's curve: the document's year (a buyer adding a spouse or a trust soon after buying);
  value  otherwise, the year whose curve is nearest the level, no later than LAST and no later
         than the year before the document (the base was set before it);
  old    a document dated at or before FLOOR: the base was set then or earlier.

SALE_FIT comes from the price test (validate.py "priced" byEra): among the sale deeds of an era
and a level band, the priced share net of chance over the era's highest band's gives the share that
sold, and from it the share of the band's unpriced deeds that sold. A comp, a sale at market the
new-buyer tax is priced from, must pass the price test as well (market_reset).

Years up to FLOOR share one level (the curve is flat from 1985 to 2000: a 1990s buyer's value,
trended 2%/yr, sits where the 1990s market did), so they read "FLOOR or earlier". A value-fit year
is coarse (validate.py, data/build/sd/validation.json "heldOut" and "bounded"). A document dated
after the 1 Jan LAST+1 lien date only bounds the estimate: about half of those sales aren't in the
values yet.
"""
import bisect
import math
import statistics
from typing import NamedTuple

FLOOR = 2000            # a base year at or before this reads "2000 or earlier"
LAST = 2025             # the last year whose sales the values hold (lien date 1 Jan 2026)
LEVEL_YEARS = (2024, 2025)
# Deed years whose value can be tested for a price. The 2004-07 buyers' values were cut in the
# 2009-13 decline and restored since at a composite factor a hair (6-10 in 100,000) off the chain,
# and 2001-03 buyers' less consistently, so those deeds aren't tested.
PRICED_YEARS = frozenset(range(2008, LAST + 1))
LOCAL_K = 15            # peers that set a parcel's local level
MIN_PEERS = 5           # fewer within reach: no level
CELL = 0.01             # degrees, the neighbor grid
SALE_TYPES = frozenset({"1", "6"})  # grant deed; trustee's deed (a foreclosure sale)
WHOLE = frozenset({1, 5})           # FRACTINT: single interest; all as joint tenants
FIT = 0.55              # a priced sale whose level is under this share of its year's curve wasn't at
                        # market (about 2 standard deviations of a year's market sales, 0.29 in log)
# An unpriced deed at this share of its year's curve or above is a sale, by era (first year: share).
# Each is the lowest validate.py level band ("priced" byEra) where at least SOLD_BAR of such deeds
# sold. Before PRICED_YEARS no deed can be priced, so the bar applies to every deed of the band.
SALE_FIT = {2001: 0.85, 2008: 0.85, 2013: 0.95, 2020: 1.2, 2024: 1.05}
SOLD_BAR = 0.8
# A non-sale document (a quitclaim, say) whose value is priced for its year, at this share of the
# year's curve or above: a sale that year, the document soon after it (a spouse or trust added).
# By era as SALE_FIT: the lowest band where SOLD_BAR of such priced documents sold (validate.py
# "transfers").
TRANSFER_FIT = {2008: 0.85, 2020: 0.75, 2024: 0.65}
PRICE_UNIT = 1000       # a price is a multiple of this
ROLL_LIEN = LAST + 1    # the lien date of the values
# Each lien date's inflation factor (State Board of Equalization, R&T Code 51(a)(1)(C)): 2% unless
# the California CPI rose less. Every factor from 2001 on is confirmed by the layer itself: the
# ratio between the round-price peaks of consecutive deed years (validate.py "factors").
FACTORS = {**{y: 1.02 for y in range(FLOOR + 1, ROLL_LIEN + 1)},
           2004: 1.01867, 2010: 0.99763, 2011: 1.00753, 2014: 1.00454, 2015: 1.01998, 2016: 1.01525,
           2021: 1.01036}
# Each lien date truncates the factored land and improvements to the dollar, so a trended price
# lands below price x factors by STEP_LOSS dollars per factor, give or take SLACK.
STEP_LOSS = (0.25, 1.25)
SLACK = (1, 3)          # $ above, below
MIN_SALES = 50          # a year with fewer sale deeds takes the pooled curve of the years up to FLOOR
BIN = 0.15              # log half-width of the mode's window


class Estimate(NamedTuple):
    by: int | None      # None: no document and no level
    src: str            # doc | value | old | none


def doc_year(text):
    """DOCDATE "MMDDYY" as a year (20YY when YY <= 26, else 19YY); None when blank or zero."""
    text = (text or "").strip()
    if len(text) != 6 or not text.isdigit() or text == "000000":
        return None
    yy = int(text[4:])
    return 2000 + yy if yy <= 26 else 1900 + yy


def chain(year):
    """[(factors, multiplier)] a price paid in `year` carries at ROLL_LIEN: the factor of every lien
    date after the sale, or of every one but the first (the layer holds both: the recording and
    the change of ownership can fall either side of a lien date)."""
    out = []
    for first in (year + 1, year + 2):
        mult = 1.0
        for lien in range(first, ROLL_LIEN + 1):
            mult *= FACTORS[lien]
        out.append((max(0, ROLL_LIEN + 1 - first), mult))
    return out


def priced(assessed, year):
    """The value is a round price paid in `year` (one of PRICED_YEARS), trended to ROLL_LIEN."""
    if year not in PRICED_YEARS or assessed <= 0:
        return False
    for steps, mult in chain(year):
        price = round(assessed / mult / PRICE_UNIT) * PRICE_UNIT
        off = assessed - price * mult
        if price and -(STEP_LOSS[1] * steps + SLACK[1]) <= off <= SLACK[0] - STEP_LOSS[0] * steps:
            return True
    return False


def log_mode(values):
    """The center of the most populated BIN-wide window of log values (0.02 steps)."""
    values = sorted(values)
    lo, hi = values[0], values[-1]
    best, at = -1, lo
    for i in range(int((hi - lo) / 0.02) + 1):
        c = lo + i * 0.02
        n = bisect.bisect_left(values, c + BIN) - bisect.bisect_right(values, c - BIN)
        if n > best:
            best, at = n, c
    return at


def market_curve(sales):
    """{year: log level} from (year, level) of sale deeds: each year from FLOOR+1 to LAST with
    MIN_SALES sales, plus FLOOR for the pooled years up to it."""
    by_year = {}
    for year, level in sales:
        if level and year is not None and year <= LAST:
            by_year.setdefault(max(year, FLOOR), []).append(math.log(level))
    return {y: round(log_mode(v), 3) for y, v in sorted(by_year.items()) if len(v) >= MIN_SALES}


def value_year(level, curve, latest):
    """The curve year nearest `level` no later than `latest` (FLOOR when that is all that's left)."""
    years = [y for y in curve if y <= latest] or [FLOOR]
    if level is None:
        return None
    lv = math.log(level)
    return min(years, key=lambda y: (abs(curve.get(y, lv) - lv), -y))


def by_era(table, year):
    """The value of `table` ({first year of an era: value}) for the era `year` is in."""
    return table[max(y for y in table if y <= year)]


def sale_fit(year):
    return by_era(SALE_FIT, year)


def transfer_fit(year):
    return by_era(TRANSFER_FIT, year)


def sale(year, doctype, level, curve, assessed):
    """The deed reads as a sale in its year (module docstring: doc)."""
    if doctype not in SALE_TYPES or level is None or year not in curve:
        return False
    fit = math.log(level) - curve[year]
    return fit >= math.log(sale_fit(year)) or (fit >= math.log(FIT) and priced(assessed, year))


def transfer_after_sale(year, level, curve, assessed):
    """A document that isn't a sale deed, priced for its year at its era's TRANSFER_FIT or above."""
    return year in PRICED_YEARS and level is not None and year in curve \
        and math.log(level) - curve[year] >= math.log(transfer_fit(year)) and priced(assessed, year)


def estimate(year, doctype, level, curve, assessed):
    """One parcel's Estimate from its document year and type, its level (None when unknown) and
    its assessed value (land plus improvements)."""
    if year is not None and year <= FLOOR:
        return Estimate(FLOOR, "old")
    known = year if year is not None and year <= LAST else None
    if known is not None and sale(known, doctype, level, curve, assessed):
        return Estimate(known, "doc")
    if known is not None and transfer_after_sale(known, level, curve, assessed):
        return Estimate(known, "priced")
    if level is None:
        return Estimate(None, "none")
    latest = min(year - 1, LAST) if year is not None else LAST
    return Estimate(value_year(level, curve, latest), "value")


def base_year(est):
    return None if est.by is None else max(est.by, FLOOR)


def market_reset(est, fractint, assessed):
    """A deed-dated sale of the whole parcel, priced when its year can be tested, can be a sale at
    market."""
    return est.src == "doc" and fractint in WHOLE and (est.by not in PRICED_YEARS or priced(assessed, est.by))


class LocalLevel:
    """Each parcel's assessed $/sq ft over the median of its LOCAL_K nearest peers sold by a priced
    deed in LEVEL_YEARS. Points are (lon, lat); kx scales longitude by cos(latitude)."""

    def __init__(self, sales, kx):
        """sales: [(lon, lat, ppsf)]."""
        self.kx = kx
        self.grid = {}
        for s in sales:
            self.grid.setdefault(self._cell(s), []).append(s)

    @staticmethod
    def _cell(p):
        return int(p[0] // CELL), int(p[1] // CELL)

    def level(self, pt, ppsf, skip=None):
        cx, cy = self._cell(pt)
        for reach in (1, 2, 4):
            near = [s for dx in range(-reach, reach + 1) for dy in range(-reach, reach + 1)
                    for s in self.grid.get((cx + dx, cy + dy), ()) if s is not skip]
            if len(near) >= LOCAL_K:
                break
        if len(near) < MIN_PEERS:
            return None
        near.sort(key=lambda s: ((s[0] - pt[0]) * self.kx) ** 2 + (s[1] - pt[1]) ** 2)
        return ppsf / statistics.median(s[2] for s in near[:LOCAL_K])
