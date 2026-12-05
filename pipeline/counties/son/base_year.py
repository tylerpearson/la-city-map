"""Sonoma's base year, estimated: the roll publishes none, but the parcel layer carries the last two
priced sales (recording date, price from the documentary transfer tax, transfer type, multi-parcel
flag) back to 1988, and Prop 13 makes a base value grow by exactly the BOE inflation factors.

A sale set the base value when its price, trended to the roll, reproduces the roll's land plus
improvements. The trend starts from the sale's base year: a sale recorded January-June is base year
Y (its first factor is Y+1's), one recorded July-December is base year Y+1, as on LA's roll; 80% of
priced house sales match the roll to the dollar that way (validate.py). Then, for one parcel:

  fit      the last or the prior priced sale (full value, one parcel) reproduces the roll within
           FIT_TOL: its base year, and a sale at market;
  sale     no sale fits, no reset sign below holds: the last sale's base year. Under its trended
           price, a Prop 8 decline (a sale before the 2008-2012 downturn) or a modest drop since, or
           a multi-parcel or less-liens price; over it in
           total only, new construction after the sale (it has its own base year; the land keeps
           the sale's, which is what LA's roll reports);
  reset    something revalued the parcel after its last sale without a price (an inheritance, a
           gift, a Prop 19 transfer, a lot change), or the sale's price didn't set its base value
           (a partial interest), and the layer can't say what the base year is. No year. Three
           signs, for a full-value sale of one parcel: the land alone is over the sale's trended
           price; the roll is under FAR_UNDER times the price of a sale with a base year after
           DOWNTURN_END, a drop no market decline since explains; or the roll is at least
           RESET_RATIO times it with no construction to explain it
           (the house was built before the sale year and its effective year isn't after it) and a
           later document recorded before the lien date (CurrentDocDate). A later document alone
           says little (most are trust transfers and other exclusions that keep the base year), and
           so does a modest excess (a remodel); together they mark the jump an unpriced transfer
           makes (validate.py counts them);
  floor    no priced sale since 1988: FLOOR, read "1988 or earlier". That holds for a parcel held
           since before 1988 and not for one revalued later by a transfer with no price, which the
           layer can't tell apart (validate.py measures how many floored houses are assessed like
           recent buyers).

A sale recorded on or after 1 January of the roll year is ignored: the roll is valued at that lien
date, so no value on it reflects that sale.
"""
from datetime import date
from math import prod
from typing import NamedTuple

FLOOR = 1988        # the first year of the layer's sales: no priced sale since means "1988 or earlier"
FIT_TOL = 0.005     # relative: a fit is the roll value to within 0.5% (DTT prices round to ~$500-900)
RESET_RATIO = 1.25  # the roll over the trended sale price that, with a later document, marks a reset
FAR_UNDER = 0.6     # the roll under this share of the trended price of a sale after DOWNTURN_END: a reset
DOWNTURN_END = 2012 # Sonoma's last market decline (2008-2012): a later sale's price has not fallen since
PROP13_BASE = 1975  # Prop 13's base year: an older date (a few typos, 1920-1972) trends from it
FULL_VALUE = "FV"   # SaleTranserType: transfer tax on the full value ("LL": less liens, a lower price)


class Sale(NamedTuple):
    on: date
    price: int
    kind: str          # "FV" | "LL" (upper case)
    multi: bool        # one price for several parcels


class Estimate(NamedTuple):
    by: int | None     # None: revalued after its last sale, year unknown
    src: str           # fit | fit-prior | sale | reset | floor


def sale_base_year(on):
    """The base year a change in ownership on `on` takes (July-December counts toward next year)."""
    return on.year + (on.month >= 7)


def trend(base, roll_year, factors):
    """The compounded inflation factor from a base year (1975 at the earliest) to the roll year."""
    return prod(factors[y] for y in range(max(base, PROP13_BASE) + 1, roll_year + 1))


def trended(sale, roll_year, factors):
    return sale.price * trend(sale_base_year(sale.on), roll_year, factors)


def fits(sale, value, roll_year, factors):
    """True when the sale is a full-value sale of one parcel whose trended price is `value`."""
    return (sale.kind == FULL_VALUE and not sale.multi
            and abs(value / trended(sale, roll_year, factors) - 1) <= FIT_TOL)


class Building(NamedTuple):
    """What the roll says about the parcel's building and its latest recorded document."""
    built: int | None = None       # year built
    effective: int | None = None   # effective year (later than built after a major remodel)
    doc: date | None = None        # the latest recorded document of any kind (CurrentDocDate)


def unpriced_transfer(last, value, roll_year, factors, building):
    """True when the roll is RESET_RATIO times the last sale's trended price or more, the building
    stood before the sale and wasn't renovated since, and a later document came before the lien
    date: a revaluation with no price, not an addition."""
    built, effective, doc = building
    return (value >= RESET_RATIO * trended(last, roll_year, factors)
            and built is not None and built < last.on.year
            and not (effective is not None and effective > last.on.year)
            and doc is not None and last.on < doc < date(roll_year, 1, 1))


def far_under(last, value, roll_year, factors):
    """True when the last sale came after the last downturn and the roll is under FAR_UNDER times
    its trended price: the price didn't set the base value (a partial interest), or something reset
    it since."""
    return (sale_base_year(last.on) > DOWNTURN_END
            and value < FAR_UNDER * trended(last, roll_year, factors))


def estimate(sales, land, value, roll_year, factors, building=Building()):
    """One parcel's Estimate. `sales`: its priced sales, latest first; `land` and `value` (land plus
    improvements) from the roll; `factors`: {roll year: BOE inflation factor}; `building`: a
    Building."""
    sales = [s for s in sales if s.on < date(roll_year, 1, 1) and s.price > 0]
    if not sales:
        return Estimate(FLOOR, "floor")
    for i, s in enumerate(sales):
        if value > 0 and fits(s, value, roll_year, factors):
            return Estimate(sale_base_year(s.on), "fit" if i == 0 else "fit-prior")
    last = sales[0]
    if last.kind == FULL_VALUE and not last.multi and (
            land > trended(last, roll_year, factors) * (1 + FIT_TOL)
            or far_under(last, value, roll_year, factors)
            or unpriced_transfer(last, value, roll_year, factors, building)):
        return Estimate(None, "reset")
    return Estimate(sale_base_year(last.on), "sale")


def base_year(est):
    """The year the site shows: FLOOR for "1988 or earlier"."""
    return None if est.by is None else max(est.by, FLOOR)


def market_reset(est):
    """A sale whose price set the value can be a sale at market."""
    return est.src in ("fit", "fit-prior")
