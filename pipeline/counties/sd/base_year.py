"""San Diego's base year, estimated (the Assessor publishes none, and SanGIS carries one snapshot of
values, so no jump between rolls can be seen as in San Francisco).

Each parcel has one document date: the latest recorded ownership document of any kind (DOCDATE,
DOCTYPE). That date is when the base year was set only when the document reassessed the parcel,
which a sale does and a transfer into a trust, between spouses or from parent to child mostly does
not, though many such transfers are recorded by grant deed too. Two tests tell a sale:

  price  a sale enrolls its price, a round number, and each lien date since has multiplied it by
         that year's inflation factor (boe.FACTORS) and truncated it to the dollar, so the value is
         the price carried along that chain (priced). Deeds of PRICED_YEARS can be tested; a
         transfer is priced by chance 1-3% of the time (validate.py "priced" chancePct).
  level  a parcel's level is its assessed $/sq ft over the median of its LOCAL_K nearest peers
         (same use group) whose LEVEL_YEARS deed is priced; the market curve is the most common
         level (log mode) of every house sold by deed in a year, which is where a year's market
         sales sit today after Prop 13's factors.

Then:
  doc    a sale deed (SALE_TYPES) that is priced and at least FIT of its year's curve, or at least
         its era's SALE_FIT, priced or not: the year of the deed ("about" that year on the site).
         So is a sale deed recorded after the lien date (RECORDED) whose value is already a round
         price with no factor applied, at least FIT of LAST's curve: the Assessor enrolled it;
  priced any other document whose value is priced for its year and at least TRANSFER_FIT of
         its era's curve: the document's year (a buyer adding a spouse or a trust soon after buying);
  trail  otherwise, a price trail before the document: the value is a TRAIL_UNIT price carried
         along the chain of one run of adjacent PRICED_YEARS (a sale, then the later transfer that
         didn't reassess it), each within TRAIL_FIT of its year's curve: the run's latest year. A
         sale deed accepted on level alone (unpriced for its year) is tested the same way first:
         a later grant deed that didn't reassess (a trust, a spouse) on an earlier sale's price.
         Its false-match rate is measured on perturbed values (validate.py "trail");
  value  otherwise, the year whose value curve is nearest the level, no later than the document
         (the base was set before it): the value curve is the market curve keyed by the base year
         each deed sets (boe.base_year_of), so a value year is a roll year like every other;
  old    a document dated at or before FLOOR: the base was set then or earlier.

The document tests work in calendar years of documents (the curve, PRICED_YEARS, LAST); the year
shown is the roll's base year (shown_year, boe.base_year_of): a document from July to December
counts toward the next year, a price trail reads the year its chain's first factor follows, and a
value year is read off the value curve, already in roll years.

SALE_FIT comes from the price test (validate.py "priced" byEra): among the sale deeds of an era
and a level band, the priced share net of chance over the era's highest band's gives the share that
sold, and from it the share of the band's unpriced deeds that sold. A comp, a sale at market the
new-buyer tax is priced from, must pass the price test as well, and not be a foreclosure (a
trustee's deed dates a base year but sells below its neighbors) (market_reset).

Years up to FLOOR share one level (the curve is flat from 1985 to 2000: a 1990s buyer's value,
trended 2%/yr, sits where the 1990s market did), so they read "FLOOR or earlier". A value-fit year
is coarse (validate.py, data/build/sd/validation.json "heldOut" and "bounded"). A document dated
after the 1 Jan LAST+1 lien date only bounds the estimate, unless the Assessor has already enrolled
its price (RECORDED): most of those sales aren't in the values yet.
"""
import bisect
import math
import statistics
from typing import NamedTuple

import boe

FLOOR = 2000            # a base year at or before this reads "2000 or earlier"
LAST = 2025             # the last year whose sales the values hold (lien date 1 Jan 2026)
RECORDED = LAST + 1     # sales after the lien date the layer already holds at their price, unfactored
LEVEL_YEARS = (2024, 2025)
# Deed years whose value can be tested for a price. The 2004-07 buyers' values were cut in the
# 2009-13 decline and restored since at a composite factor a hair (6-10 in 100,000) off the chain,
# and 2001-03 buyers' less consistently, so those deeds aren't tested.
PRICED_YEARS = frozenset(range(2008, LAST + 1))
LOCAL_K = 15            # peers that set a parcel's local level
MIN_PEERS = 5           # fewer within reach: no level
CELL = 0.01             # degrees, the neighbor grid
SALE_TYPES = frozenset({"1", "6"})  # grant deed; trustee's deed (a foreclosure sale)
FORECLOSURE = "6"       # a sale, but not at market: never a comp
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
# A price trail (module docstring: trail) needs the rounder price most sales have (78% of priced
# sales are multiples of $5,000) and a level within one standard deviation of the year's curve.
TRAIL_UNIT = 5000
TRAIL_FIT = 0.29        # log half-width
ROLL_LIEN = LAST + 1    # the lien date of the values
# Each lien date's inflation factor is boe.FACTORS. Every factor from 2001 on is confirmed by the
# layer itself: the ratio between the round-price peaks of consecutive deed years (validate.py
# "factors").
# Each lien date truncates the factored land and improvements to the dollar, so a trended price
# lands below price x factors by STEP_LOSS dollars per factor, give or take SLACK.
STEP_LOSS = (0.25, 1.25)
SLACK = (1, 3)          # $ above, below
MIN_SALES = 50          # a year with fewer sale deeds takes the pooled curve of the years up to FLOOR
BIN = 0.15              # log half-width of the mode's window


class Estimate(NamedTuple):
    by: int | None      # None: no document and no level
    src: str            # doc | priced | trail | value | old | none


class DocDate(NamedTuple):
    year: int
    month: int


def doc_date(text):
    """DOCDATE "MMDDYY" as a DocDate (20YY when YY <= 26, else 19YY); None when blank or zero."""
    text = (text or "").strip()
    if len(text) != 6 or not text.isdigit() or text == "000000":
        return None
    yy = int(text[4:])
    return DocDate(2000 + yy if yy <= 26 else 1900 + yy, int(text[:2]))


def doc_year(text):
    date = doc_date(text)
    return None if date is None else date.year


class Link(NamedTuple):
    roll: int           # the roll base year: the chain's first factor is the next lien date's
    steps: int          # factors applied
    mult: float


def chain(year):
    """[Link] a price paid in `year` carries at ROLL_LIEN: the factor of every lien date after the
    sale (a January to June change of ownership, base year `year`), or of every one but the first
    (July to December, base year `year` + 1; or recorded after the lien date it fell before)."""
    return [Link(roll, max(0, ROLL_LIEN - roll), boe.growth(roll + 1, ROLL_LIEN)) for roll in (year, year + 1)]


def price_rolls(assessed, year, unit=PRICE_UNIT):
    """The roll base years (the year before the chain's first factor) at which the value is a price
    paid in `year` (one of PRICED_YEARS), a multiple of `unit`, trended to ROLL_LIEN."""
    if year not in PRICED_YEARS or assessed <= 0:
        return []
    out = []
    for roll, steps, mult in chain(year):
        price = round(assessed / mult / unit) * unit
        off = assessed - price * mult
        if price and -(STEP_LOSS[1] * steps + SLACK[1]) <= off <= SLACK[0] - STEP_LOSS[0] * steps:
            out.append(roll)
    return out


def priced(assessed, year, unit=PRICE_UNIT):
    """The value is a price paid in `year` (one of PRICED_YEARS), a multiple of `unit`, trended to
    ROLL_LIEN."""
    return bool(price_rolls(assessed, year, unit))


def enrolled(assessed):
    """The value is a round price with no factor applied: a RECORDED sale already enrolled."""
    return assessed > 0 and assessed % PRICE_UNIT == 0


def price_holds(assessed, year):
    """The value passes the price test of a sale in `year`, where one can be made."""
    if year == RECORDED:
        return enrolled(assessed)
    return year not in PRICED_YEARS or priced(assessed, year)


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


def market_curve(sales, last=LAST):
    """{year: log level} from (year, level) of sale deeds: each year from FLOOR+1 to `last` with
    MIN_SALES sales, plus FLOOR for the pooled years up to it. The calendar curve keys deeds by
    their calendar year up to LAST; the value curve by the base year they set, up to ROLL_LIEN."""
    by_year = {}
    for year, level in sales:
        if level and year is not None and year <= last:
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


def recorded_sale(year, doctype, level, curve, assessed):
    """A sale deed recorded after the lien date whose price the layer already holds (module
    docstring: RECORDED)."""
    return year == RECORDED and doctype in SALE_TYPES and enrolled(assessed) and level is not None \
        and LAST in curve and math.log(level) - curve[LAST] >= math.log(FIT)


def trail(assessed, level, curve, latest):
    """The year of the one price trail the value carries from PRICED_YEARS up to `latest`, or None
    (module docstring: trail). A price paid in P and first factored at P+2 is the same value as
    one paid in P+1, so adjacent years are one run, read as its latest year."""
    if level is None:
        return None
    lv = math.log(level)
    years = [y for y in sorted(PRICED_YEARS) if y <= latest and y in curve
             and abs(lv - curve[y]) < TRAIL_FIT and priced(assessed, y, TRAIL_UNIT)]
    runs = sum(1 for i, y in enumerate(years) if i == 0 or y != years[i - 1] + 1)
    return years[-1] if runs == 1 else None


def estimate(year, doctype, level, curve, assessed, value_curve):
    """One parcel's Estimate from its document year and type, its level (None when unknown) and
    its assessed value (land plus improvements). `curve` is the calendar market curve the document
    tests read, `value_curve` the roll-year one a value year is read from (market_curve)."""
    if year is not None and year <= FLOOR:
        return Estimate(FLOOR, "old")
    if recorded_sale(year, doctype, level, curve, assessed):
        return Estimate(RECORDED, "doc")
    known = year if year is not None and year <= LAST else None
    if known is not None and sale(known, doctype, level, curve, assessed):
        if known in PRICED_YEARS and not priced(assessed, known):
            # Accepted on level alone: an earlier sale's price trail outranks it.
            earlier = trail(assessed, level, curve, known - 1)
            if earlier is not None:
                return Estimate(earlier, "trail")
        return Estimate(known, "doc")
    if known is not None and transfer_after_sale(known, level, curve, assessed):
        return Estimate(known, "priced")
    if level is None:
        return Estimate(None, "none")
    latest = min(year - 1, LAST) if year is not None else LAST
    return undocumented(level, curve, assessed, latest, value_curve)


def undocumented(level, curve, assessed, latest, value_curve):
    """The Estimate of a base year no document dates, set no later than calendar year `latest`: its
    price trail, else its value's year off the value curve, no later than the base year a sale in
    December of `latest` sets."""
    earlier = trail(assessed, level, curve, latest)
    if earlier is not None:
        return Estimate(earlier, "trail")
    return Estimate(value_year(level, value_curve, boe.base_year_of(latest, 12)), "value")


def shown_year(est, date, assessed):
    """The base year an Estimate shows, as the roll records it (module docstring): None when
    unknown, FLOOR for any year at or before it. `date` is the parcel's DocDate (or None)."""
    if est.by is None:
        return None
    year = est.by
    if est.src in ("doc", "priced"):
        year = boe.base_year_of(date.year, date.month)
    elif est.src == "trail":
        year = max(price_rolls(assessed, est.by, TRAIL_UNIT))
    return max(year, FLOOR)


def market_reset(est, fractint, assessed, doctype):
    """A sale of the whole parcel dated by its deed, priced when its year can be tested and not a
    foreclosure, can be a sale at market. A price trail can't: some match by chance (validate.py
    "trail" falsePct), and a false one would price its neighbors. Nor can a sale recorded after the
    lien date (RECORDED): the comps stop at the lien date in every region."""
    if fractint not in WHOLE or est.by == RECORDED:
        return False
    return est.src == "doc" and doctype != FORECLOSURE and price_holds(assessed, est.by)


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
