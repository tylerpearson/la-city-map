"""San Bernardino County's base years: the roll's value base year read in the roll-year convention
(boe.base_year_of), and the base years no sale at market set.

The roll's VAL BASE YR names the first roll (lien date 1 January) that carries a value, so a change
of ownership or a finished house in calendar year Y reads Y + 1 whatever its month: the county's own
layers write Y (config.ROLL_BASE_YEAR_LAG). The convention counts July to December toward Y + 1,
and the Assessor enrolls the two halves apart: a value set from January to June is factored once at
the next lien date, one set from July to December is enrolled as set. So a value that is a round
price carried from Y + 1 (one factor fewer) was set from July to December and reads Y + 1; one carried
from Y reads Y; a value that is neither (new construction, a partial reassessment) keeps Y.

A base year first on a roll after the prior layer's (config.PRIOR_FILE, PRIOR_ROLL), later than the
year that layer gives, is not a sale at market when:
  pending    the live layer (config.LIVE_FILE) holds a value more than PENDING_RISE times the roll's
             with the same base year: a sale whose new value was enrolled after the roll was cut.
             The roll's value, and so its tax, is the seller's: it shows the prior layer's year when
             the value is that layer's carried by the factors, else no year, and is pending
             (counties.base.RollRecord.pending).
  excluded   the roll's value is still the prior layer's carried by the factors since (within
             TREND_SLACK a factor), and the year is before roll year - 1: a transfer the Assessor
             recorded without reassessing (parent and child, a trust). It keeps the prior year.
  unsettled  the same for a base year of roll year - 1, which may yet be reassessed: the value is
             still the prior layer's, so it shows the prior year too.
And a base year whose value is no round price was not set by a sale at market (new construction, a
partial interest), so it never prices its neighbors: Year.market is False.
"""
import gzip
import json
from typing import NamedTuple

import boe

from . import config

PRICE_UNIT = 500     # a price is a multiple of this
PENDING_RISE = 1.2   # a live value this many times the roll's is a sale enrolled after the roll
TREND_SLACK = 1      # dollars a factor: the Assessor rounds each year's value to the dollar


class Year(NamedTuple):
    year: int | None  # the base year in the roll-year convention, at least the floor; None when unknown
    market: bool      # a round price set it, and none of the module docstring's cases applies
    how: str          # "priced" | "value" (neither half fits a price) | "pending" | "excluded" |
                      # "unsettled" | "none"; "pending" is RollRecord.pending
    dated: int | None  # the calendar year the roll dates the value to, before any of this


def price(value, year, roll_year):
    """The round price (a multiple of PRICE_UNIT) that `value` on `roll_year`'s roll is when set in
    base year `year` and factored every roll since (boe.trend), or None. Each factor may round a
    dollar: the slack grows a dollar every three factors."""
    if value <= 0 or year > roll_year or year < boe.PROP13_BASE:
        return None
    steps, mult = roll_year - year, boe.trend(year, roll_year)
    p = round(value / mult / PRICE_UNIT) * PRICE_UNIT
    return p if p and abs(value - p * mult) <= (steps + 3) // 3 else None


def roundness(p):
    """How round a price is: its trailing zeros."""
    return len(str(p)) - len(str(p).rstrip("0"))


def convention_year(calendar_year, value, roll_year):
    """(base year, priced) of a value set in `calendar_year` (VAL BASE YR - 1): calendar_year + 1 when
    the value is a round price enrolled unfactored (July to December), else calendar_year, priced when
    either half fits. When both fit, the rounder price wins; a tie keeps calendar_year."""
    first = price(value, calendar_year, roll_year)
    second = price(value, calendar_year + 1, roll_year) if calendar_year < roll_year else None
    if second and (not first or roundness(second) > roundness(first)):
        return calendar_year + 1, True
    return calendar_year, first is not None


class History:
    """{apn: (base year, land + improvements)} of the prior and live layers (fetch.fetch_values)."""

    def __init__(self, prior, live):
        self.prior, self.live = prior, live

    @staticmethod
    def _values(path):
        data = json.loads(gzip.open(path, "rt").read())
        return {apn: (by, land + imp) for apn, (by, land, imp) in data["values"].items()}

    @classmethod
    def load(cls, prior_path, live_path):
        return cls(cls._values(prior_path), cls._values(live_path))

    def carried(self, apn, value, roll_year):
        """The prior layer's calendar year when the roll's `value` is that layer's value carried by
        the factors since (within TREND_SLACK a factor); else None."""
        prior = self.prior.get(apn)
        if not prior or prior[0] <= 0 or prior[1] <= 0:
            return None
        off = abs(value - prior[1] * boe.trend(config.PRIOR_ROLL, roll_year))
        return prior[0] if off <= TREND_SLACK * (roll_year - config.PRIOR_ROLL) else None

    def judge(self, apn, calendar_year, value, roll_year):
        """(calendar year, case) for a value set in `calendar_year` on the roll: case is "pending"
        (the year is the value's, None when unknown), "excluded" or "unsettled" (both the prior
        layer's year; module docstring), or None."""
        live = self.live.get(apn)
        if live and live[0] == calendar_year and value > 0 and live[1] > PENDING_RISE * value:
            prior = self.carried(apn, value, roll_year)
            return (prior if prior is not None and prior < calendar_year else None), "pending"
        if calendar_year < config.PRIOR_ROLL:
            return calendar_year, None  # a value the prior layer's roll could already carry
        prior = self.carried(apn, value, roll_year)
        if prior is None or prior >= calendar_year:
            return calendar_year, None
        return prior, "unsettled" if calendar_year >= roll_year - 1 else "excluded"


def base_year(calendar_year, value, roll_year, history, apn):
    """Year of a value the roll dates to `calendar_year` (0 or None: unknown)."""
    if not calendar_year:
        return Year(None, False, "none", None)
    judged, case = history.judge(apn, calendar_year, value, roll_year)
    if judged is None:  # pending, the seller's value from an unknown year
        return Year(None, False, case, calendar_year)
    year, priced = convention_year(judged, value, roll_year)
    how = case or ("priced" if priced else "value")
    return Year(max(config.COUNTY.year_floor, year), priced and case is None, how, calendar_year)
