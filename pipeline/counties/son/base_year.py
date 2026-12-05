"""Sonoma's base year, estimated: the roll publishes none, but the parcel layer carries the last two
recorded transfers (recording date, price from the documentary transfer tax, transfer type,
multi-parcel flag) back to 1988, and Prop 13 makes a base value grow by exactly the BOE inflation
factors.

A sale set the base value when its price, trended to the roll, reproduces the roll's land plus
improvements. The trend starts from the sale's base year (boe.base_year_of: a sale recorded
January-June is base year Y, one recorded July-December is base year Y+1, as county rolls record
it); 80% of priced house sales match the roll to the dollar that way (validate.py). A transfer
recorded with a $0 price (no transfer tax paid: an inheritance, a gift, a trust or entity transfer)
is an unpriced transfer: it can't fit, but it may have revalued the parcel. Then, for one parcel:

  fit      the last or the prior priced sale (full value, one parcel) reproduces the roll within
           FIT_TOL: its base year, and a sale at market;
  sale     no sale fits, no reset sign below holds: the last priced sale's base year. Under its
           trended price, a Prop 8 or calamity reduction (on record, or a modest drop) or a
           multi-parcel or less-liens price; over it in total only, new construction after the
           sale (it has its own base year; the land keeps the sale's, which is what LA's roll
           reports);
  reset    something revalued the parcel after its last priced sale without a price, or the sale's
           price didn't set its base value (a partial interest, a base value carried over from
           another home), and the layer can't say what the base year is. No year. The signs:
           - an unpriced transfer and no priced sale on record;
           - an unpriced transfer of the parcel alone after the last priced sale, with the roll
             over that sale's trended price (at or under it, nothing was revalued);
           and, for a full-value sale of one parcel:
           - the land alone is over the sale's trended price;
           - the roll is under FAR_UNDER times the trended price with no Prop 8 or calamity
             reduction on record: no market decline since explains so far a drop;
           - the roll is at least RESET_RATIO times it with no construction to explain it (the
             house was built before the sale year and its effective year isn't after it) and a
             later document recorded before the lien date (CurrentDocDate). A later document alone
             says little (most are trust transfers and other exclusions that keep the base year),
             and so does a modest excess (a remodel); together they mark the jump an unpriced
             transfer makes (validate.py counts them);
  floor    no transfer on record since 1988: FLOOR, read "1988 or earlier". That holds for a parcel
           held since before 1988 and not for one revalued later by a transfer the layer has no
           slot for. floor_revalued() reads the one sign left, a house assessed like its
           recent-buyer neighbours (adapter.py runs it once the comps are known): a reset.

A transfer recorded on or after 1 January of the roll year is ignored: the roll is valued at that
lien date, so no value on it reflects that transfer.
"""
from datetime import date
from typing import NamedTuple

import boe

FLOOR = 1988        # the first year of the layer's sales: no transfer since means "1988 or earlier"
FIT_TOL = 0.005     # relative: a fit is the roll value to within 0.5% (DTT prices round to ~$500-900)
RESET_RATIO = 1.25  # the roll over the trended sale price that, with a later document, marks a reset
# The roll under this share of a sale's trended price, with no reduction on record, is a reset. Prop 8
# doesn't explain it: houses with a 2005-2008 base year and a Prop 8 code on record sit at 0.5-0.6x
# of their trended price or above, and values have recovered past every pre-2013 price since.
FAR_UNDER = 0.6
# A floored house assessed at this share of its comps' market value or more was revalued since 1988:
# the 10th percentile of houses whose 2020+ sale fits (0.784 on the 2026 roll), a level under 0.1%
# of houses whose 1988-89 sale fits reach. validate.py measures both again.
RECENT_LEVEL = 0.78
PROP13_BASE = boe.PROP13_BASE  # an older date (a few typos, 1920-1972) trends from it
FULL_VALUE = "FV"   # SaleTranserType: transfer tax on the full value ("LL": less liens, a lower price)


class Sale(NamedTuple):
    on: date
    price: int         # 0: an unpriced transfer
    kind: str          # "FV" | "LL" (upper case)
    multi: bool        # one price for several parcels


class Estimate(NamedTuple):
    by: int | None     # None: revalued after its last sale, year unknown
    src: str           # fit | fit-prior | sale | reset | floor


class Building(NamedTuple):
    """What the roll says about the parcel's building and its latest recorded document."""
    built: int | None = None       # year built
    effective: int | None = None   # effective year (later than built after a major remodel)
    doc: date | None = None        # the latest recorded document of any kind (CurrentDocDate)


def sale_year(sale):
    """The base year a sale sets (boe.base_year_of): July to December counts toward the next year."""
    return boe.base_year_of(sale.on.year, sale.on.month)


def trend(base, roll_year):
    """The compounded inflation factor from a base year (1975 at the earliest) to the roll year."""
    return boe.trend(max(base, PROP13_BASE), roll_year)


def trended(sale, roll_year):
    return sale.price * trend(sale_year(sale), roll_year)


def fits(sale, value, roll_year):
    """True when the sale is a priced full-value sale of one parcel whose trended price is `value`."""
    return (sale.price > 0 and sale.kind == FULL_VALUE and not sale.multi
            and abs(value / trended(sale, roll_year) - 1) <= FIT_TOL)


def lien(sales, roll_year):
    """The transfers the roll reflects: those recorded before its 1 January lien date."""
    return [s for s in sales if s.on < date(roll_year, 1, 1)]


def priced(sales):
    return [s for s in sales if s.price > 0]


def unpriced_after(sales, last):
    """The unpriced transfers of this parcel alone recorded after the priced sale `last`."""
    return [s for s in sales if s.price <= 0 and not s.multi and s.on > last.on]


def unpriced_transfer(last, value, roll_year, building):
    """True when the roll is RESET_RATIO times the last sale's trended price or more, the building
    stood before the sale and wasn't renovated since, and a later document came before the lien
    date: a revaluation with no price, not an addition."""
    built, effective, doc = building
    return (value >= RESET_RATIO * trended(last, roll_year)
            and built is not None and built < last.on.year
            and not (effective is not None and effective > last.on.year)
            and doc is not None and last.on < doc < date(roll_year, 1, 1))


def far_under(last, value, roll_year, reduced=False):
    """True when the roll is under FAR_UNDER times the sale's trended price and no Prop 8 or
    calamity reduction is on record (`reduced`): the price didn't set the base value, or something
    reset it since."""
    return not reduced and value < FAR_UNDER * trended(last, roll_year)


def estimate(sales, land, value, roll_year, building=Building(), reduced=False):
    """One parcel's Estimate. `sales`: its transfers, priced and unpriced, latest first; `land` and
    `value` (land plus improvements) from the roll; `building`: a Building; `reduced`: a Prop 8 or
    calamity reduction on record."""
    sales = lien(sales, roll_year)
    with_price = priced(sales)
    for i, s in enumerate(with_price):
        if value > 0 and fits(s, value, roll_year):
            return Estimate(sale_year(s), "fit" if i == 0 else "fit-prior")
    if not with_price:
        return Estimate(None, "reset") if sales else Estimate(FLOOR, "floor")
    last = with_price[0]
    if unpriced_after(sales, last) and value > trended(last, roll_year) * (1 + FIT_TOL):
        return Estimate(None, "reset")
    if last.kind == FULL_VALUE and not last.multi and (
            land > trended(last, roll_year) * (1 + FIT_TOL)
            or far_under(last, value, roll_year, reduced)
            or unpriced_transfer(last, value, roll_year, building)):
        return Estimate(None, "reset")
    return Estimate(sale_year(last), "sale")


def floor_revalued(est, level, building, roll_year):
    """True when a floor estimate's house was revalued since 1988 by a transfer the layer has no
    slot for: assessed at RECENT_LEVEL of its comps' market value or more (`level`; None: too few
    comps), standing since 1988 with no renovation after (construction would explain the level),
    and a document recorded after 1988, before the lien date."""
    built, effective, doc = building
    return (est.src == "floor" and level is not None and level >= RECENT_LEVEL
            and built is not None and built <= FLOOR
            and not (effective is not None and effective > FLOOR)
            and doc is not None and doc.year > FLOOR and doc < date(roll_year, 1, 1))


def base_year(est):
    """The year the site shows: FLOOR for "1988 or earlier"."""
    return None if est.by is None else max(est.by, FLOOR)


def market_reset(est):
    """A sale whose price set the value can be a sale at market."""
    return est.src in ("fit", "fit-prior")
