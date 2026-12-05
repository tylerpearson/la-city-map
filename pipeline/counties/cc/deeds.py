"""Prop 13 arithmetic on a parcel's value: does it show a sale's price, and which base year would that
sale have set?

A sale enrolls the price as the new base value, and each later roll multiplies it by that roll
year's inflation factor (2% at most). Prices are mostly whole thousands, so a value that is a whole
thousand once the factors since the sale are divided out was set by that sale ("priced"); one that
isn't was set by something else (an earlier sale, new construction, or a price at an odd amount).
A value that is itself a whole thousand on a deed at least one roll old is the Assessor's own round
figure: most often a Prop 8 decline-in-value, which tracks the market instead of the base year.

Base years follow the roll-year convention (boe.base_year_of): a sale from July to December counts
toward the next year. A sale with base year B is on B's roll at its price and carries the factors
of rolls B+1 through the roll year: fitted on the snapshot (validate.py, "priceTest"), a sale from
July 2025 to June 2026 (base year 2026) is on the 2026-27 roll at its price, and one from January to
June 2025 (2025) at 1.02 times it. Shifting that by a year drops the match from 30-50% of a
half-year's deeds to 5-10%.

The Assessor truncates each roll's step, so a value falls below its factored price by about DRIFT
dollars a roll (validation.json "priceDrift": 12 rolls on, -14 to -8 dollars), and the test's
window follows it rather than sitting on zero.
"""
from types import SimpleNamespace
from typing import NamedTuple

import boe

# The earliest base year the test is fitted back to (validate.py "priceTest"): sales from July 1994.
FIRST_BASE = 1995
ROUND = 1000            # prices are whole thousands far more often than anything else
WHOLE = 5000            # the coarser price an earlier or crash-era sale must show (price_years): a
                        # whole thousand turns up by chance in some year far too often
DRIFT = 0.75            # dollars a roll the truncated value falls below its factored price
SLACK = 6               # dollars either side of that drift (each roll truncates land and
                        # improvements apart)


class Deed(NamedTuple):
    year: int | None            # the base year the deed would set (base_year); None: no deed on record
    priced: bool | None = None  # the value is this deed's price, factored (None: can't be told)
    decline: bool = False       # a round value on a deed at least a roll old: likely a Prop 8 value
    after_lien: bool = False    # recorded on or after the roll's lien date (1 January of its year)


def base_year(date):
    """The base year a sale on `date` ((year, month, day)) sets (boe.base_year_of)."""
    return boe.base_year_of(SimpleNamespace(year=date[0], month=date[1]))


def factor(date, roll_year):
    """(rolls since the sale, product of their factors) for a sale on `date` on `roll_year`'s roll;
    None when the sale is before the factor table."""
    base = base_year(date)
    if base < FIRST_BASE:
        return None
    return max(0, roll_year - base), boe.trend(base, roll_year)


def is_round(value):
    return value > 0 and value % ROUND == 0


def shows_price(value, base, roll_year, unit=ROUND):
    """Whether `value` is a whole-`unit` price set in base year `base` and carried to `roll_year`,
    within the truncation drift's window; None before the table or without a value."""
    if base < FIRST_BASE or value <= 0:
        return None
    k = max(0, roll_year - base)
    x = value / boe.trend(base, roll_year)
    off = x - round(x / unit) * unit
    return -(DRIFT * k + SLACK) <= off <= min(-DRIFT * k + SLACK, 1)


def priced(value, date, roll_year):
    """Whether `value` is a whole-thousand price on `date` carried to `roll_year`; None before the
    table."""
    return shows_price(value, base_year(date), roll_year)


def price_years(value, roll_year):
    """Every base year from FIRST_BASE to `roll_year` whose whole-WHOLE price `value` shows. A
    single one is a candidate for when the value was set; several say nothing."""
    return tuple(y for y in range(FIRST_BASE, roll_year + 1) if shows_price(value, y, roll_year, WHOLE))


def deed(date, value, roll_year):
    """A parcel's latest deed (`date` as (year, month, day) or None) read against its assessed
    `value` (land plus improvements) on `roll_year`'s roll."""
    if date is None:
        return Deed(None)
    p = priced(value, date, roll_year)
    kf = factor(date, roll_year)
    rolls = kf[0] if kf else None  # None: older than the table, so many rolls
    return Deed(base_year(date), p, decline=bool(is_round(value) and not p and (rolls is None or rolls >= 1)),
                after_lien=date >= (roll_year, 1, 1))
