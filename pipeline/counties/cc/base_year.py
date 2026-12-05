"""Contra Costa's base year, estimated: the Assessor publishes none, and the public layer is one
snapshot of values, so no jump between rolls can be seen as in San Francisco.

Each parcel has one date: its latest recorded deed (C_DED_DT), with no deed type or price. That is
when the base year was set only when the deed reassessed the parcel, which a sale does and a
transfer into a trust, between spouses or from parent to child mostly does not. A deed's year is
the base year it would set (deeds.base_year: July to December counts toward the next year). Two
things in the value tell a sale from a transfer:

  price  deeds.py: whether the value is a whole-thousand price carried from the deed's date by
         Prop 13's factors (testable for deeds from July 1994; a sale at an odd price fails it
         too), and which earlier years' whole-$5,000 price it shows (deeds.price_years)
  level  a parcel's assessed $/sq ft over the median of its LOCAL_K nearest peers (houses, or condos
         and townhouses) deeded in LEVEL_YEARS. The market curve is the most common level (log
         mode) of each base year's deeds before the lien date: where a year's sales sit today
         after Prop 13's 2%/yr

Then, in order:

  old      a deed at or before FLOOR on a house built by then: "1975 or earlier"
  none     no level (no size or no value, or too few peers): no base year
  new      a deed no later than the year after the house was built, whose level is at least FIT of
           its year's curve point: new construction, assessed when finished; max(deed, built). A
           lot deeded more than a year before the house went up keeps the deed's year for its
           land, and the house's year is the improvements' (imp_base_year)
  built    the same deed failing FIT: the year built
  prior    a deed on or after the lien date (1 January of the roll year) whose value doesn't show
           its price: the roll still holds the previous owner's value, which the next roll is
           likely to replace. No base year, and pending (counties.base.RollRecord.pending): no new
           buyer's tax, and neither long-held nor recently bought
  decline  a deed passing FIT on a parcel whose value is itself a round figure at least a roll after
           it (deeds.Deed.decline): likely a Prop 8 value, which says nothing of the base year;
           the deed year is shown
  earlier  a deed passing FIT without its price, whose value shows a whole-$5,000 price in exactly
           one base year from FIRST_BASE to EARLIER_GAP years before the deed: that sale's year
           (the later deed was a transfer)
  transfer a deed passing FIT, under MARKET, without its price, in a deed year whose deeds under
           MARKET show their price far less often than those above it (screen): most such deeds
           are transfers, so it is dated by value
  deed     any other deed passing FIT: the deed year ("about" that year on the site)
  price    a deed failing FIT whose value shows its whole-$5,000 price: the deed year (a price
           match is stronger evidence than the county-wide curve), but no sale at market
  value    a deed failing FIT (or no deed): dated by value, before the deed year and no earlier
           than the house was built

Dated by value (transfer, value) means, in order:

  crash    the value shows a whole-$5,000 price in exactly one base year it could have been set
           in, and that year is in CRASH: a purchase in the 2008-13 trough, when local prices fell
           well below the county curve's mode and read as a 1970s-80s value. Elsewhere a single
           match is little better than chance, so it is not used
  unsure   the curve year nearest the level is before EARLY_END, but a CRASH year's point is
           within AMBIGUOUS of it as well: the value can't tell a 1990s base from a 2008-13
           purchase, so no year
  (src)    else the year whose curve point is nearest the level

Houses and condos each have their own curve and screen (adapter): condos fell further in 2008-12.

A recent base year is a sale at market (market_reset: a comparable sale paying the full new-buyer
tax) only when the value shows the deed's price, or for new construction at MARKET or more on land
deeded with it: an odd-price sale is left out of the comps rather than let transfers in.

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
LAST = ROLL_YEAR        # the last base year with a curve point: its deeds from July to December
                        # are in the values; deeds after the lien date (1 January ROLL_YEAR) mostly
                        # still carry the previous owner's value (validation.json "afterLien"), so
                        # they make no curve point (adapter.curves_of)
LEVEL_YEARS = (2024, 2025)  # the peers' deeds, by calendar year: the last two before the lien date,
                            # all of them in the values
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
EARLIER_GAP = 2         # an earlier price at least this many years before the deed (a year or two
                        # apart is mostly the same sale's rounding)
CRASH = range(2008, 2014)  # base years whose single whole-$5,000 price matches beat chance several
                           # times over (validation.json "crashPrice"): fiscal 2007-08 to 2012-13
EARLY_END = 1999        # a value year before this can be confused with a CRASH year (curve 0.5-0.6)
AMBIGUOUS = 0.03        # log distance within which a CRASH point is as near the level as the
                        # nearest one


class Estimate(NamedTuple):
    by: int | None      # the land's base year; None: unknown (none, prior, unsure)
    src: str            # old | none | new | built | prior | decline | earlier | transfer | deed |
                        # price | value | crash | unsure
    level: float | None = None  # the parcel's local value level, when known
    priced: bool | None = None  # the value shows the deed's price (deeds.priced)
    imp_by: int | None = None   # the improvements' base year, when later than the land's (new)
    after_lien: bool = False    # dated by a deed on or after the lien date (deeds.Deed.after_lien)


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


def single(years):
    return years[0] if len(years) == 1 else None


def by_value(level, curve, latest, earliest, prices, src):
    """An Estimate dated by value, `src` ("transfer" or "value") when the curve decides: a single
    whole-$5,000 price in CRASH from `earliest` (the year built) to `latest` (crash), else the curve
    year nearest the level, unless a CRASH year is as near (unsure)."""
    lo = max(earliest, FLOOR) if earliest is not None else FLOOR
    match = single([y for y in prices if lo <= y <= latest])
    if match in CRASH:
        return Estimate(match, "crash", level)
    year = value_year(level, curve, latest, earliest)
    if year < EARLY_END and year in curve:
        lv = math.log(level)
        crash = [abs(curve[y] - lv) for y in CRASH if y in curve and lo <= y <= latest]
        if crash and min(crash) <= abs(curve[year] - lv) + AMBIGUOUS:
            return Estimate(None, "unsure", level)
    return Estimate(year, src, level)


def estimate(deed, level, curve, built=None, screened=frozenset(), prices=()):
    """One parcel's Estimate from its deed (deeds.Deed), its level (None when unknown), its group's
    curve, its year built, its group's screened deed years and the base years whose whole-$5,000
    price its value shows (deeds.price_years)."""
    year, priced = deed.year, deed.priced
    if year is not None and year <= FLOOR and (built is None or built <= FLOOR):
        return Estimate(FLOOR, "old", level, priced)
    if level is None:
        return Estimate(None, "none")
    if year is not None and built is not None and year <= built + 1:
        # new construction: the base is set when the house is finished, not before
        first = min(max(year, built), ROLL_YEAR)
        if not fits(level, min(first, LAST), curve):
            return Estimate(min(built, ROLL_YEAR), "built", level, priced)
        if year < built - 1:  # the lot's deed set the land's base; the house added its own
            return Estimate(max(year, FLOOR), "new", level, priced, imp_by=first)
        return Estimate(first, "new", level, priced, after_lien=deed.after_lien)
    if deed.after_lien and not priced:
        return Estimate(None, "prior", level, priced)
    if year is not None and fits(level, min(year, LAST), curve):
        if deed.after_lien:  # its price is in the value: the year, but never a comp
            return Estimate(year, "deed", level, priced, after_lien=True)
        if deed.decline:
            return Estimate(year, "decline", level, priced)
        if priced is False:
            earlier = single([y for y in prices if y <= year - EARLIER_GAP])
            if earlier is not None:
                return Estimate(earlier, "earlier", level, priced)
            if level < MARKET and year in screened:
                return by_value(level, curve, year - 1, built, prices, "transfer")._replace(priced=priced)
        return Estimate(year, "deed", level, priced)
    if year is not None and year in prices:
        return Estimate(year, "price", level, priced)
    latest = min(year - 1, LAST) if year is not None else LAST
    return by_value(level, curve, latest, built, prices, "value")._replace(priced=priced)


def base_year(est):
    return None if est.by is None else max(est.by, FLOOR)


def imp_base_year(est):
    return est.imp_by


def pending(est):
    """A deed after the lien date that the value doesn't reflect yet (prior)."""
    return est.src == "prior"


def market_reset(est):
    """A base year a sale at market set: the value shows the deed's price, or new construction at
    MARKET of its neighbors or more, sold with its land (builders' prices are seldom whole
    thousands). The layer doesn't say how much of the parcel a deed conveyed. A deed after the lien
    date is none: the comps stop at the lien date in every region."""
    if est.after_lien:
        return False
    if est.src == "deed":
        return est.priced is True
    return est.src == "new" and est.imp_by is None and est.level >= MARKET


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
