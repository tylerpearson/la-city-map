"""Contra Costa's base year, estimated: the Assessor publishes none, and the public layer is one
snapshot of values, so no jump between rolls can be seen as in San Francisco.

Each parcel has one date: its latest recorded deed (C_DED_DT), with no deed type or price. That is
when the base year was set only when the deed reassessed the parcel, which a sale does and a
transfer into a trust, between spouses or from parent to child mostly does not. Two things in the
value tell them apart:

  price  deeds.py: whether the value is a whole-thousand price carried from the deed's date by
         Prop 13's factors (testable for deeds from July 1994; a sale at an odd price fails it too)
  level  a parcel's assessed $/sq ft over the median of its LOCAL_K nearest peers (houses, or condos
         and townhouses) deeded in LEVEL_YEARS. The market curve is the most common level (log
         mode) of each year's deeds: where a year's sales sit today after Prop 13's 2%/yr

Then, in order:

  old      a deed at or before FLOOR on a house built by then: "1975 or earlier"
  none     no level (no size or no value, or too few peers): no base year
  new      a deed no later than the year after the house was built, whose level is at least FIT of
           its year's curve point: new construction, assessed when finished; max(deed, built)
  built    the same deed failing FIT: the year built
  prior    a deed on or after the lien date (1 January of the roll year) whose value doesn't show
           its price: the roll still holds the previous owner's value, dated by value
  decline  a deed passing FIT on a parcel whose value is itself a round figure at least a roll after
           it (deeds.Deed.decline): likely a Prop 8 value, which says nothing of the base year;
           the deed year is shown
  transfer a deed passing FIT, under MARKET, without its price, in a deed year whose deeds under
           MARKET show their price far less often than those above it (screen): most such deeds
           are transfers, so it is dated by value
  deed     any other deed passing FIT: the deed year ("about" that year on the site)
  value    a deed failing FIT (or no deed): the year whose curve is nearest the level, before the
           deed year and no earlier than the house was built

Houses and condos each have their own curve and screen (adapter): condos fell further in 2008-12.

A recent base year is a sale at market (market_reset: a comparable sale paying the full new-buyer
tax) only when the value shows the deed's price, or for new construction at MARKET or more: an
odd-price sale is left out of the comps rather than let transfers in.

The curve is not monotone (the 1990 and 2005 peaks sit where 1999 and 2009-12 do), so a value-fit
year is coarse. validate.py holds the deed-dated houses out and measures how often the value alone
recovers their year, and reports the price test by year and level; data/build/cc/validation.json.
"""
import bisect
import math
import statistics
from typing import NamedTuple

from .config import ROLL_YEAR

FLOOR = 1975            # a base year at or before this reads "1975 or earlier" (Prop 13's base)
LAST = ROLL_YEAR - 1    # the last deed year wholly in the values: deeds after the lien date
                        # (1 January ROLL_YEAR) mostly still carry the previous owner's value
                        # (validation.json "afterLien"), so they make no curve point
LEVEL_YEARS = (2024, 2025)  # the peers' deeds: the last full years, all of them in the values
LOCAL_K = 15            # peers that set a parcel's local level
MIN_PEERS = 5           # fewer within reach: no level
CELL = 0.01             # degrees, the neighbor grid
FIT = 0.55              # a deed whose level is under this share of its year's curve did not set the
                        # value: about 2 standard deviations of a year's sales (0.30 in log, measured
                        # above each year's mode)
MIN_SALES = 50          # a year with fewer deeds has no curve point (every house year from 1976 has
                        # more)
MARKET = 0.75           # a local level under this is far below the neighborhood's recent sales: in
                        # 2016-25, deeds under it show their price a third as often as those above
                        # it, or less (validation.json "priceByLevel")
MIN_SCREEN = 50         # deeds needed on each side of MARKET for a year's screen
BIN = 0.15              # log half-width of the mode's window


class Estimate(NamedTuple):
    by: int | None      # None: no level to test the deed with
    src: str            # old | none | new | built | prior | decline | transfer | deed | value
    level: float | None = None  # the parcel's local value level, when known
    priced: bool | None = None  # the value shows the deed's price (deeds.priced)


def log_mode(values):
    """The center of the most populated BIN-wide window of log values (0.02 steps); where several
    neighboring windows hold the most, the middle of the first such run."""
    values = sorted(values)
    lo, hi = values[0], values[-1]
    best, first, last, running = -1, lo, lo, False
    for i in range(int((hi - lo) / 0.02) + 1):
        c = lo + i * 0.02
        n = bisect.bisect_left(values, c + BIN) - bisect.bisect_right(values, c - BIN)
        if n > best:
            best, first, last, running = n, c, c, True
        elif n == best and running:
            last = c
        else:
            running = False
    return (first + last) / 2


def market_curve(deeds):
    """{year: log level} from (deed year, level) of one peer group: each year from FLOOR+1 to LAST
    with MIN_SALES deeds, plus FLOOR for every year up to it pooled."""
    by_year = {}
    for year, level in deeds:
        if level and year is not None and year <= LAST:
            by_year.setdefault(max(year, FLOOR), []).append(math.log(level))
    return {y: round(log_mode(v), 3) for y, v in sorted(by_year.items()) if len(v) >= MIN_SALES}


def screen(samples):
    """{deed year: stats} from (deed year, level, priced) of one peer group's deeds that passed FIT
    and can be priced (not new construction or a decline). A year is screened when its deeds under
    MARKET show their price so much less often than those above that most of its unpriced ones are
    transfers: with p the share priced above (taken as all sales) and q under, the sales under are
    at most q/p of them, and fewer than half of the unpriced ones when q/p < 1/(2-p)."""
    counts = {}
    for year, level, is_priced in samples:
        c = counts.setdefault(year, [0, 0, 0, 0])  # under, under priced, above, above priced
        side = 0 if level < MARKET else 2
        c[side] += 1
        c[side + 1] += bool(is_priced)
    out = {}
    for year, (n_lo, p_lo, n_hi, p_hi) in sorted(counts.items()):
        lo = p_lo / n_lo if n_lo else None
        hi = p_hi / n_hi if n_hi else None
        enough = n_lo >= MIN_SCREEN and n_hi >= MIN_SCREEN and hi
        out[year] = {"under": n_lo, "underPricedPct": None if lo is None else round(100 * lo, 1),
                     "above": n_hi, "abovePricedPct": None if hi is None else round(100 * hi, 1),
                     "screened": bool(enough and lo / hi < 1 / (2 - hi))}
    return out


def value_year(level, curve, latest, earliest=None):
    """The curve year nearest `level` from `earliest` (the year built) to `latest` (the later one on
    a tie). With no curve year in that span: `earliest` when there is one (never a year before the
    house), else FLOOR."""
    lo = max(earliest, FLOOR) if earliest is not None else FLOOR
    years = [y for y in curve if lo <= y <= latest]
    if not years:
        return min(max(lo, FLOOR), LAST) if earliest is not None else FLOOR
    lv = math.log(level)
    return min(years, key=lambda y: (abs(curve[y] - lv), -y))


def fits(level, year, curve):
    """Whether `level` is at least FIT of `year`'s curve point (False for a year off the curve)."""
    return year in curve and math.log(level) >= curve[year] + math.log(FIT)


def estimate(deed, level, curve, built=None, screened=frozenset()):
    """One parcel's Estimate from its deed (deeds.Deed), its level (None when unknown), its group's
    curve, its year built and its group's screened deed years."""
    year, priced = deed.year, deed.priced
    if year is not None and year <= FLOOR and (built is None or built <= FLOOR):
        return Estimate(FLOOR, "old", level, priced)
    if level is None:
        return Estimate(None, "none")
    if year is not None and built is not None and year <= built + 1:
        # new construction: the base is set when the house is finished, not before
        first = min(max(year, built), ROLL_YEAR)
        if fits(level, min(first, LAST), curve):
            return Estimate(first, "new", level, priced)
        return Estimate(min(built, ROLL_YEAR), "built", level, priced)
    if deed.after_lien and not priced:
        return Estimate(value_year(level, curve, LAST, built), "prior", level, priced)
    if year is not None and fits(level, min(year, LAST), curve):
        if deed.decline:
            return Estimate(year, "decline", level, priced)
        if priced is False and level < MARKET and year in screened:
            return Estimate(value_year(level, curve, year - 1, built), "transfer", level, priced)
        return Estimate(year, "deed", level, priced)
    latest = min(year - 1, LAST) if year is not None else LAST
    return Estimate(value_year(level, curve, latest, built), "value", level, priced)


def base_year(est):
    return None if est.by is None else max(est.by, FLOOR)


def market_reset(est):
    """A base year a sale at market set: the value shows the deed's price, or new construction at
    MARKET of its neighbors or more (builders' prices are seldom whole thousands). The layer
    doesn't say how much of the parcel a deed conveyed."""
    if est.src == "deed":
        return est.priced is True
    return est.src == "new" and est.level >= MARKET


class LocalLevel:
    """Each parcel's assessed $/sq ft over the median of its LOCAL_K nearest peers deeded in
    LEVEL_YEARS. Points are (lon, lat); kx scales longitude by cos(latitude)."""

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
