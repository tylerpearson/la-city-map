"""Prop 13 arithmetic on a parcel's latest deed: does its assessed value show that deed's price?

A sale enrolls the price as the new base value, and each later roll multiplies it by that roll
year's inflation factor (2% at most). Prices are mostly whole thousands, so a value that is a whole
thousand once the factors since the sale are divided out was set by that sale ("priced"); one that
isn't was set by something else (an earlier sale, new construction, or a price at an odd amount).
A value that is itself a whole thousand on a deed at least one roll old is the Assessor's own round
figure: most often a Prop 8 decline-in-value, which tracks the market instead of the base year.

Which factors apply was fitted on the snapshot (validate.py, "priceTest"): a sale in fiscal year F
(July F to June F+1) carries the factors of roll years F+2 through the roll year, so a sale from
July 2025 to June 2026 is on the 2026-27 roll at its price, and one from January to June 2025 at
1.02 times it. Shifting that by a year drops the match from 30-50% of a half-year's deeds to 5-10%.
"""
import math
from typing import NamedTuple

# The Board of Equalization's California Consumer Price Index factors (Letters To Assessors), by
# the year a roll year starts. FIRST_FY is the earliest sale fiscal year they cover.
FACTORS = {
    1996: 1.01110, 1997: 1.02, 1998: 1.02, 1999: 1.01853, 2000: 1.02, 2001: 1.02, 2002: 1.02,
    2003: 1.02, 2004: 1.01867, 2005: 1.02, 2006: 1.02, 2007: 1.02, 2008: 1.02, 2009: 1.02,
    2010: 0.99763, 2011: 1.00753, 2012: 1.02, 2013: 1.02, 2014: 1.00454, 2015: 1.01998,
    2016: 1.01525, 2017: 1.02, 2018: 1.02, 2019: 1.02, 2020: 1.02, 2021: 1.01036, 2022: 1.02,
    2023: 1.02, 2024: 1.02, 2025: 1.02, 2026: 1.02,
}
FIRST_FY = min(FACTORS) - 2
ROUND = 1000            # prices are whole thousands far more often than anything else


class Deed(NamedTuple):
    year: int | None            # None: no deed on record
    priced: bool | None = None  # the value is this deed's price, factored (None: can't be told)
    decline: bool = False       # a round value on a deed at least a roll old: likely a Prop 8 value
    after_lien: bool = False    # recorded on or after the roll's lien date (1 January of its year)


def fiscal_year(date):
    """The year a (year, month, day)'s fiscal year starts (July to June)."""
    return date[0] if date[1] >= 7 else date[0] - 1


def factor(date, roll_year):
    """(rolls since the sale, product of their factors) for a sale on `date` on `roll_year`'s roll;
    None when the sale is before the factor table."""
    fy = fiscal_year(date)
    if fy < FIRST_FY:
        return None
    years = range(fy + 2, roll_year + 1)
    return len(years), math.prod(FACTORS[y] for y in years)


def is_round(value):
    return value > 0 and value % ROUND == 0


def priced(value, date, roll_year):
    """Whether `value` is a whole-thousand price on `date` carried to `roll_year` (each roll rounds
    land and improvements apart, so up to a dollar a roll either way); None before the table."""
    kf = factor(date, roll_year)
    if kf is None or value <= 0:
        return None
    k, f = kf
    x = value / f
    return abs(x - round(x / ROUND) * ROUND) <= max(1, k)


def deed(date, value, roll_year):
    """A parcel's latest deed (`date` as (year, month, day) or None) read against its assessed
    `value` (land plus improvements) on `roll_year`'s roll."""
    if date is None:
        return Deed(None)
    p = priced(value, date, roll_year)
    kf = factor(date, roll_year)
    rolls = kf[0] if kf else None  # None: older than the table, so many rolls
    return Deed(date[0], p, decline=bool(is_round(value) and not p and (rolls is None or rolls >= 1)),
                after_lien=date >= (roll_year, 1, 1))
