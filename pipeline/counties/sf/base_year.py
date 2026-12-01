"""San Francisco's base year, estimated from its secured rolls (the rolls publish no base year).

A parcel's land value rises by the BOE inflation factor every year (config.INFLATION) until a change
in ownership reassesses it, so a land value that jumps off that trend marks a reassessment. The
year comes from a recorded sale near the jump when there is one, and otherwise is the roll year of
the jump minus 1. Prop 8 declines and their recapture are not events. Parcels with no event since
the first roll (2007) read "2007 or earlier" (FLOOR).

Measured on the FY2026-27 roll against each parcel's latest recorded sale dated 2007-2024
(n = 86,853): 93.5% exact and 93.7% within one year (class D houses 94.0%, Prop 8 parcels 94.3%).
Validation, including the hold-out with every sale date masked: pipeline/counties/sf/validate.py,
which writes data/build/sf/validation.json.

A history is {roll_year: (land, imp, sale)} for one parcel number, sale a yyyymmdd int (0: none).
"""
from itertools import pairwise
from math import prod
from typing import NamedTuple

from .config import INFLATION

FIRST, LAST = 2007, 2026  # the rolls the estimate reads: DataSF 2007-2025, the FY2026-27 XLSX
TOL = 0.005            # relative off-trend threshold; roll rounding is < 0.05% (2026: +0.01-0.03%)
MAX_STEP = 1.02        # a rise of up to 2%/yr is never a reassessment signal (some parcels grow 2% even
                       # in years whose factor is lower)
MIN_DELTA = 500        # dollars: ignore tiny absolute changes on tiny values
SALE_LAG = 3           # a jump at roll y takes a sale dated y-3..y-1 (measured: 59.5% at lag 1, 10.3% at
                       # lag 2, 4.2% at lag 3; beyond that about 1.2%/yr, noise)
DOWN_LAG = 2           # a fall or near-trend change counts only with a NEW sale dated y-2..y-1
LOOKAHEAD = 2          # deeds can first appear on a roll up to 2 years late
RECAPTURE_WINDOW = 8   # a no-sale rise within 8 rolls of a Prop 8 cut ...
RECAPTURE_PEAK = 1.25  # ... that stays at or under 125% of the trended prior peak is recapture
FLOOR = 2007           # a year at or before this, or no event: "2007 or earlier"

# Events that set a new base value at a transfer (a full-interest one can be a sale at market).
REVALUED = frozenset({"jump+sale", "jump", "sale-down", "sale-change"})
SUFFIXES = ("+staged", "+reverted")


class Estimate(NamedTuple):
    by: int | None   # None: no event since FIRST
    src: str         # how it was dated: none, new, new+sale, valued, valued+sale, jump, jump+sale,
                     # sale-down, sale-change; "+staged" / "+reverted" suffixes
    prop8: bool      # a Prop 8 decline since FIRST


def trend(p, y):
    """The compounded inflation factor from roll p to roll y."""
    return prod(INFLATION[t] for t in range(p + 1, y + 1))


def sale_year(d):
    return d // 10000


def _sales_seen(h, y0, y1):
    return {h[t][2] for t in range(y0, y1 + 1) if t in h and h[t][2]}


def _sale_in(h, y, lo, hi, exclude=()):
    """The latest sale dated lo..hi recorded on rolls y-SALE_LAG..y; failing that, the earliest such
    sale first recorded on rolls y+1..y+LOOKAHEAD (late-recorded deeds). 0 when none."""
    hi = min(hi, LAST - 1)  # the last roll's lien date is 1 Jan LAST: a later sale is on no roll's values

    def ok(d):
        return lo <= sale_year(d) <= hi and d not in exclude
    found = [d for d in _sales_seen(h, y - SALE_LAG, y) if ok(d)]
    if found:
        return max(found)
    found = [d for d in _sales_seen(h, y + 1, min(y + LOOKAHEAD, LAST)) if ok(d)]
    return min(found) if found else 0


def estimate(h):
    """The estimated base year of one parcel's history."""
    ys = sorted(h)
    y0 = ys[0]
    by, src, used = None, "none", set()
    if y0 > FIRST:  # a parcel number created after the first roll (split, merge, condo map)
        s = _sale_in(h, y0, 1900, y0)
        # not marked used: its first full valuation may follow
        by, src = (sale_year(s), "new+sale") if s else (y0 - 1, "new")
    T = h[y0][0]  # the land value's Prop 13 ceiling, trended
    low = staged = prop8 = False
    last_low = last_jump = undo = None  # undo: (ceiling before, by, src) to restore if a jump reverts
    for p, y in pairwise(ys):
        f = trend(p, y)
        T *= f
        if undo:
            undo = (undo[0] * f, undo[1], undo[2])
        (L, I), (Lp, Ip) = h[y][:2], h[p][:2]
        if L <= 0:
            continue
        if Lp <= 0 or T <= 0:  # first valued (leaves an exemption, a new condo)
            s = _sale_in(h, y, y - SALE_LAG, y)
            by, src = (sale_year(s), "valued+sale") if s else (y - 1, "valued")
            T, low, undo = L, False, None
            continue
        step = max(f, MAX_STEP) ** (y - p)
        land_up = L > Lp * step * (1 + TOL) and L - Lp * step > MIN_DELTA
        total_up = L + I > (Lp + Ip) * step * (1 + TOL)  # rules out land/improvement reallocations
        off = abs(L / (Lp * f) - 1) > TOL and abs(L - Lp * f) > MIN_DELTA
        down = L < Lp * f * (1 - TOL) and Lp * f - L > MIN_DELTA
        new_sale = _sale_in(h, y, y - DOWN_LAG, y - 1, used)
        if undo and not new_sale and abs(L / undo[0] - 1) <= TOL:  # back on the old trend: undone
            T, by, src = undo[0], undo[1], undo[2] + "+reverted"
            undo, low = None, False
            continue
        above = L > T * (1 + TOL)
        s = (_sale_in(h, y, y - SALE_LAG, y - 1, used) or _sale_in(h, y, y, y, used)) if land_up and above else 0
        if s:  # reassessed at a recorded sale
            undo, by, src, staged = None, sale_year(s), "jump+sale", False
            used.add(s)
            T, low, last_jump = L, False, y
        elif land_up and total_up and above:  # reassessed, no sale on record
            peak = max(h[q][0] * trend(q, y) for q in ys if q < y)
            if last_low is not None and y - last_low <= RECAPTURE_WINDOW and L <= peak * RECAPTURE_PEAK:
                T, low = L, False  # Prop 8 recapture above a mis-tracked ceiling
                continue
            if last_jump is not None and y - last_jump <= 2 and not staged:
                staged = True  # the second step of the same reassessment keeps its year
                src += "+staged"
            else:
                undo = (Lp * f, by, src)
                by, src, staged = y - 1, "jump", False
            T, low, last_jump = L, False, y
        elif off and new_sale:  # a sale below (or near) the Prop 13 ceiling
            undo, by = None, sale_year(new_sale)
            src = "sale-down" if down else "sale-change"
            used.add(new_sale)
            T, low, last_jump = L, False, y
        elif down:
            low = prop8 = True
            last_low = y
        elif land_up:
            if L >= T * (1 - TOL):
                low, T = False, L
        elif not low or L >= T * (1 - TOL):
            low, T = False, L
    return Estimate(by, src, prop8)


def base_year(est):
    """The year the site shows: FLOOR for "2007 or earlier" (no event, or one at or before FLOOR)."""
    return FLOOR if est.by is None else max(est.by, FLOOR)


def event_kind(src):
    """src without its "+staged" / "+reverted" suffixes."""
    while src.endswith(SUFFIXES):
        src = src.rsplit("+", 1)[0]
    return src


def market_reset(est, ownership):
    """True when the base year was set by a revaluation and one owner of record holds the whole
    parcel, so it can be a sale at market (a parcel held in shares may have been revalued for only
    the share transferred). The roll doesn't say how much the transfer itself covered."""
    return event_kind(est.src) in REVALUED and ownership == 1
