"""San Joaquin's base year, estimated from the 2026 values alone: the layer has no sale, deed or
base-year date, and no older roll covers the county.

Prop 13 sets a base value when a property changes hands or is built (the price, split by the
Assessor into land and improvements) and raises it on every later roll by the BOE inflation factor
(FACTORS). The Assessor enrolls a new base value in round dollars (a price like $485,000 split into
$145,500 and $339,500), so the base year is the latest year at which both the land and the
improvement value, walked back to it, hold a round number. Two rules carry a value from its base to
the 2026 roll, and both are inverted exactly, to the range of whole-dollar values that produce it
(no tolerance):

  rolls RULE_FROM..LAST   each roll's value is floor(the last roll's value x the factor). Measured
          step by step on single family dwellings (validate.py, baseYear.stepRule): a 2018 to 2026
          land value that no whole dollar on the roll before could produce is 0.0-0.8%, against
          1.3-2.3% (as many as chance gives) at the 2015, 2016 and 2017 steps. back() walks a value
          back roll by roll to EXACT_FROM (2017).
  rolls ..EXACT_FROM      a value was base x INDEX[base year], rounded to the dollar: an index kept
          per base year, the product of the factors since, truncated to 5 decimals at every roll.
          Walked back from 2017 by the plain product, the 2009-2016 values that are clearly round
          prices (both values off a multiple of $500 by the same fraction) sit 4-39 parts per
          million under them, base year by base year, which is exactly what that truncation gives
          from 1996 on (and nothing simpler does); before 1996 it fits nothing (validate.py,
          baseYear.indexNull), so the walk stops at INDEX_FROM.

A pair is a match at a year when both whole-dollar ranges hold a multiple of ROUND (ROUND_LAND for a
lot with no improvements). A multiple of $5,000 grown one year by 1.02 is still a multiple of $100,
so a match whose year before is rounder moves back to it. validate.py counts the matches the same
walk makes aiming $37 off the round hundreds, year by year: the coincidences.

  exact   a match on a roll EXACT_FROM..LAST.
  index   a match on a roll INDEX_FROM..EXACT_FROM - 1.
  built   no match, and the house was built after FLOOR: the year built (a new house's base value
          is set when it is finished or first sold).
  floor   no match, or a match before FLOOR, on a parcel built by FLOOR: FLOOR, read "FLOOR or
          earlier". Matches thin out in 2005-2007 (houses bought near the peak were cut under Prop 8
          in the crash and their restored values rarely come back round), so an unmatched house
          can't be placed later than 2008; nor can a base value that wasn't enrolled round, or a
          value that left the rule since 2017 (a partial revaluation): whatever its year, it lands
          here.
  prop8   the Assessor holds the parcel at its market value under Prop 8 (taxability code 800 or
          801, 850 or 851 under a land conservation contract), below its trended base, which the
          layer doesn't give: no year.

A match earlier than a year before the year built is a coincidence and is dropped.

The year found is the roll on which the price stands unfactored, which is not always the sale year.
In sale records checked against the layer (MLS and brokers' listings, 2026-12) it is usually the sale
year for a sale from January to June and the year after for one from July to December, but not
always (a December 2020 sale reads 2020): either way within a year, so years read "about". The layer
is the 2026 roll (lien date 1 January 2026): sales during 2026 are not on it, and neither, on some
parcels, is a later sale the Assessor hasn't enrolled yet. A base value carried over from another
home (Prop 19, earlier Props 60 and 90) is not round: such a sale reads as the old year, the year
built or FLOOR. validate.py measures all of this against the two older copies of the layer
(data/build/sj/validation.json).
"""
import math
from typing import NamedTuple

# BOE inflation factors by roll year (roll Y is fiscal year Y-(Y+1)): Letter to Assessors
# No. 2026/002 (2026-01-13), https://www.boe.ca.gov/proptaxes/pdf/lta26002.pdf. Statewide: the same
# table as counties/sf/config.INFLATION, which starts in 2008.
FACTORS = {
    1976: 1.02, 1977: 1.02, 1978: 1.02, 1979: 1.02, 1980: 1.02, 1981: 1.02, 1982: 1.02, 1983: 1.01,
    1984: 1.02, 1985: 1.02, 1986: 1.02, 1987: 1.02, 1988: 1.02, 1989: 1.02, 1990: 1.02, 1991: 1.02,
    1992: 1.02, 1993: 1.02, 1994: 1.02, 1995: 1.0119, 1996: 1.0111, 1997: 1.02, 1998: 1.02,
    1999: 1.01853, 2000: 1.02, 2001: 1.02, 2002: 1.02, 2003: 1.02, 2004: 1.01867, 2005: 1.02,
    2006: 1.02, 2007: 1.02, 2008: 1.02, 2009: 1.02, 2010: 0.99763, 2011: 1.00753, 2012: 1.02,
    2013: 1.02, 2014: 1.00454, 2015: 1.01998, 2016: 1.01525, 2017: 1.02, 2018: 1.02, 2019: 1.02,
    2020: 1.02, 2021: 1.01036, 2022: 1.02, 2023: 1.02, 2024: 1.02, 2025: 1.02, 2026: 1.02,
}
FIRST = 1975          # Prop 13's base year
LAST = 2026           # the roll the layer holds
RULE_FROM = 2018      # from this roll on, a value is floor(the last roll's value x the factor)
EXACT_FROM = RULE_FROM - 1  # so values back to this roll are walked back exactly by back()
INDEX_FROM = 1996     # the first base year the county's old index (INDEX) reproduces
ROUND = 100           # both base values hold a multiple of this
ROUND_LAND = 1000     # a lot with no improvement value: one value, so a stricter test
FLOOR = 2008          # "2008 or earlier" (module docstring)
# MPTS_TAXABILITY_CODE: held at market under Prop 8 (Revenue and Taxation Code 51(b)): 800/801, and
# 850/851 on land under a conservation contract (MPTS's taxability table, as El Dorado County
# publishes it; San Joaquin publishes none).
PROP8 = frozenset({"800", "801", "850", "851"})

_SCALE = 100_000      # the index's 5 decimals


def _index(year):
    """The county's index from base year `year` to roll EXACT_FROM, in 1/_SCALE: the factors since,
    multiplied in roll by roll and truncated to 5 decimals at each."""
    i = _SCALE
    for roll in range(year + 1, EXACT_FROM + 1):
        i = i * round(FACTORS[roll] * _SCALE) // _SCALE
    return i


INDEX = {year: _index(year) for year in range(FIRST, EXACT_FROM)}


class Estimate(NamedTuple):
    by: int | None    # the matched year (exact, index) or the year built (built); None otherwise
    src: str          # exact | index | built | floor | prop8


def back(value, year, last=LAST):
    """(lo, hi): the whole-dollar values at `year` (EXACT_FROM or later) that floor-trend to `value`
    on roll `last`; None when none does (the value didn't come by the yearly step)."""
    lo, hi = value, value
    for roll in range(last, year, -1):
        f = FACTORS[roll]
        lo, hi = math.ceil(lo / f), math.ceil((hi + 1) / f) - 1
        if lo > hi:
            return None
    return lo, hi


def index_back(span, year):
    """(lo, hi): the whole-dollar base values set in `year` (before EXACT_FROM) that the index
    carries into `span` on roll EXACT_FROM (round(base x INDEX[year]) in it); None when none does."""
    lo, hi = span
    i2 = 2 * INDEX[year]
    a = -(-(2 * lo - 1) * _SCALE // i2)
    b = -(-(2 * hi + 1) * _SCALE // i2) - 1
    return (a, b) if a <= b else None


def roundness(span, offset=0):
    """The largest of 10, 100 ... 1,000,000 with a positive multiple in the range span, moved down by
    `offset` (0 when none, or no range); a zero value (no improvements) is round at every size."""
    if span is None:
        return 0
    lo, hi = span
    if hi == 0:
        return 10 ** 6
    lo, hi = lo - offset, hi - offset
    best, m = 0, 10
    while m <= 10 ** 6 and (hi // m) * m >= max(lo, 1):
        best, m = m, m * 10
    return best


class _Walk:
    """One value's whole-dollar ranges year by year, back from LAST."""

    def __init__(self, value):
        self.value = value
        self.at_exact = back(value, EXACT_FROM)

    def span(self, year):
        if year >= EXACT_FROM:
            return back(self.value, year)
        return index_back(self.at_exact, year) if self.at_exact else None


def match_year(land, imp, offset=0, first=INDEX_FROM):
    """The latest year first..LAST at which both values walk back to round numbers (ROUND, or
    ROUND_LAND for a lot alone), moved back while the year before is rounder; None when there is
    none. The walk ends where a value left the rule since EXACT_FROM. `offset` moves the target off
    the round numbers (validate.py's null count); `first` reaches further back (likewise)."""
    if not land and not imp:
        return None
    walks = _Walk(land), _Walk(imp)
    if any(w.at_exact is None for w in walks):
        first = EXACT_FROM  # a value left the rule: the 2017 range is unknown

    def r(year):
        spans = [w.span(year) for w in walks]
        if year >= EXACT_FROM and None in spans:
            return None
        return min(roundness(s, offset) for s in spans)

    need = ROUND if imp else ROUND_LAND
    for year in range(LAST, first - 1, -1):
        found = r(year)
        if found is None:
            return None
        if found >= need:
            while year - 1 >= first and (r(year - 1) or 0) > found:
                year -= 1
                found = r(year)
            return year
    return None


def estimate(land, imp, taxability, built=None):
    """One parcel's Estimate from its 2026 land and improvement values, its taxability code and its
    year built (None when unknown)."""
    if taxability in PROP8:
        return Estimate(None, "prop8")
    year = match_year(land, imp)
    if year is not None and (built is None or year >= built - 1):
        return Estimate(year, "exact" if year >= EXACT_FROM else "index")
    if built is not None and built > FLOOR:
        return Estimate(min(built, LAST), "built")
    return Estimate(None, "floor")


def base_year(est):
    """The year the site shows: the estimate, FLOOR for "FLOOR or earlier", None under Prop 8."""
    if est.src == "prop8":
        return None
    return FLOOR if est.by is None else max(est.by, FLOOR)


def market_reset(est, built=None):
    """A round base value was enrolled: a price, or a new building's value, at market then. The
    layer doesn't say how much of the parcel changed hands. A house built in the roll year (LAST) is
    not one: on the lien date it can be assessed part built (code-10 houses built 2026: median $122
    of improvements per sq ft, against about $215 for 2022-25)."""
    return est.src in ("exact", "index") and (built is None or built < LAST)
