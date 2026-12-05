"""San Francisco's base year, estimated from its secured rolls (the rolls publish no base year).

A parcel's land value rises by the BOE inflation factor every year (boe.FACTORS) until a change
in ownership reassesses it, so a land value that jumps off that trend marks a reassessment. The
year comes from a recorded sale near the jump when there is one, and otherwise from the price the
jump enrolled (price_age). Prop 8 declines and their recapture are not events, nor is a jump whose
value later falls back onto the old trend. Parcels with no event since the first roll (2007) read
"2007 or earlier" (FLOOR).

Every year follows the roll-year convention county rolls record (boe.base_year_of): a sale from
July to December counts toward the next year. A jump first on roll y with no sale on record is
year y less its price's age; y itself when the price isn't round.

A sale before the last lien date that no roll has reassessed yet is pending (Estimate.pending):
the FY2026-27 roll lists many 2024-25 sales at their old values.

Measured on the FY2026-27 roll against the base year of each parcel's latest recorded sale dated
2007-2024, pending ones left out (n = 84,981): 95.0% exact, 95.2% within one year (houses 95.5%).
Validation, including the hold-out with every sale date masked: pipeline/counties/sf/validate.py,
which writes data/build/sf/validation.json.

A history is {roll_year: (land, imp, sale)} for one parcel number, sale a yyyymmdd int (0: none).
"""
from itertools import pairwise
from typing import NamedTuple

import boe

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
RECAPTURE_PEAK = 1.25  # ... that stays at or under 125% of the trended prior peak is recapture, while
                       # no event since FIRST tells the ceiling ...
RECAPTURE_CAP = 1.05   # ... and after one, up to 5% over its value, trended, in land or in total (the
                       # Assessor can move value between land and improvements as it recaptures)
REVERT_TOL = 0.003     # the last roll's land within 0.3% of a pre-event roll's, trended: undone
PRICE_ROUND = 1000     # a sale price is a multiple of $1,000 ...
PRICE_TOL = 2          # ... within $2 once untrended (each roll rounds to the dollar)
MAX_PRICE_AGE = 3      # fiscal years price_age looks back
PENDING_FROM = 2023    # sales dated this calendar year or later can still await reassessment
FLOOR = 2007           # a year at or before this, or no event: "2007 or earlier"

# Events that set a new base value at a transfer (a full-interest one can be a sale at market).
REVALUED = frozenset({"jump+sale", "jump", "sale-down", "sale-change"})
SUFFIXES = ("+staged", "+reverted")


class Estimate(NamedTuple):
    by: int | None    # None: no event since FIRST; else the base year (roll-year convention)
    src: str          # how it was dated: none, new, new+sale, valued, valued+sale, jump, jump+sale,
                      # sale-down, sale-change; "+staged" / "+reverted" suffixes
    prop8: bool       # a Prop 8 decline since FIRST
    pending: int = 0  # a sale (yyyymmdd) before the last lien date that no roll has reassessed; 0: none
    at: int | None = None  # the roll whose value set `by`; None with no event


class _State(NamedTuple):
    """The estimate as it stood after one roll."""
    by: int | None
    src: str
    at: int | None   # the roll whose value set `by`
    ceiling: float   # the land's trended Prop 13 ceiling
    low: bool        # under that ceiling (a Prop 8 value)


class _YearMonth(NamedTuple):
    year: int
    month: int


def sale_year(d):
    """The calendar year of a yyyymmdd sale date."""
    return d // 10000


def roll_year_of(d):
    """The base year a sale dated yyyymmdd sets (boe.base_year_of): July to December is the next year."""
    return boe.base_year_of(_YearMonth(d // 10000, d // 100 % 100))


def price_age(h, y):
    """How many fiscal years before roll y the price that roll's value enrolled was set: the smallest
    k up to MAX_PRICE_AGE for which land plus improvements, untrended by k rolls' factors, is a round
    price. None when none is. A lower bound: an older price can happen to be round sooner."""
    total = h[y][0] + h[y][1]
    for k in range(MAX_PRICE_AGE + 1):
        price = total / boe.trend(y - k, y)
        if abs(price - round(price / PRICE_ROUND) * PRICE_ROUND) <= PRICE_TOL:
            return k
    return None


def undated_year(h, y):
    """The base year of a reassessment first on roll y with no sale on record: y less its price's age."""
    return y - (price_age(h, y) or 0)


def _sales_seen(h, y0, y1):
    return {h[t][2] for t in range(y0, y1 + 1) if t in h and h[t][2]}


def _sale_in(h, y, lo, hi, exclude=()):
    """The latest sale dated lo..hi recorded on rolls y-SALE_LAG..y+LOOKAHEAD (deeds can first appear
    on a roll late): the one nearest a jump at roll y. 0 when none."""
    hi = min(hi, LAST - 1)  # the last roll's lien date is 1 Jan LAST: a later sale is on no roll's values
    found = [d for d in _sales_seen(h, y - SALE_LAG, min(y + LOOKAHEAD, LAST))
             if lo <= sale_year(d) <= hi and d not in exclude]
    return max(found, default=0)


def _rises(h, p, y):
    """Whether land rises off its Prop 13 trend from roll p to roll y."""
    if p not in h or y not in h or h[p][0] <= 0:
        return False
    Lp, L = h[p][0], h[y][0]
    step = max(boe.trend(p, y), MAX_STEP ** (y - p))
    return L > Lp * step * (1 + TOL) and L - Lp * step > MIN_DELTA


def _same_year_sale(h, y, used):
    """A sale dated in roll y's own year, for a reassessment staged over rolls y and y+1 (the next
    roll rises again): a closed roll can carry a transfer processed after its lien date. A jump the
    next roll leaves on trend predates any sale of its own year."""
    return _sale_in(h, y, y, y, used) if _rises(h, y, y + 1) else 0


def estimate(h):
    """The estimated base year of one parcel's history."""
    ys = sorted(h)
    y0 = ys[0]
    by, src, at, used = None, "none", None, set()
    base = None  # the roll whose value is the current base (a staged reassessment's last step)
    if y0 > FIRST:  # a parcel number created after the first roll (split, merge, condo map)
        s = _sale_in(h, y0, 1900, y0)
        # not marked used: its first full valuation may follow
        by, src, at = (roll_year_of(s), "new+sale", y0) if s else (y0, "new", y0)
        base = y0
    T = h[y0][0]  # the land value's Prop 13 ceiling, trended
    low = staged = prop8 = False
    last_low = last_jump = undo = None  # undo: (ceiling before, by, src, at, base) to restore if a jump reverts
    states = {y0: _State(by, src, at, T, low)}
    for p, y in pairwise(ys):
        f = boe.trend(p, y)
        T *= f
        if undo:
            undo = (undo[0] * f, *undo[1:])
        (L, I), (Lp, Ip) = h[y][:2], h[p][:2]
        if L <= 0:
            states[y] = _State(by, src, at, T, low)
            continue
        if Lp <= 0 or T <= 0:  # first valued (leaves an exemption, a new condo)
            s = _sale_in(h, y, y - SALE_LAG, y)
            by, src = (roll_year_of(s), "valued+sale") if s else (y, "valued")
            T, low, undo, at, base = L, False, None, y, y
            states[y] = _State(by, src, at, T, low)
            continue
        step = max(f, MAX_STEP) ** (y - p)
        land_up = L > Lp * step * (1 + TOL) and L - Lp * step > MIN_DELTA
        total_up = L + I > (Lp + Ip) * step * (1 + TOL)  # rules out land/improvement reallocations
        off = abs(L / (Lp * f) - 1) > TOL and abs(L - Lp * f) > MIN_DELTA
        down = L < Lp * f * (1 - TOL) and Lp * f - L > MIN_DELTA
        new_sale = _sale_in(h, y, y - DOWN_LAG, y - 1, used)
        if undo and not new_sale and abs(L / undo[0] - 1) <= TOL:  # back on the old trend: undone
            T, (by, src, at, base) = undo[0], (undo[1], undo[2] + "+reverted", *undo[3:])
            undo, low = None, False
            states[y] = _State(by, src, at, T, low)
            continue
        above = L > T * (1 + TOL)
        s = (_sale_in(h, y, y - SALE_LAG, y - 1, used) or _same_year_sale(h, y, used)) if land_up and above else 0
        if s:  # reassessed at a recorded sale
            undo, by, src, staged = None, roll_year_of(s), "jump+sale", False
            used.add(s)
            T, low, last_jump, at, base = L, False, y, y, y
        elif land_up and total_up and above:  # reassessed, no sale on record
            if last_low is not None and y - last_low <= RECAPTURE_WINDOW and _recapture(h, ys, y, base):
                T, low = L, False  # Prop 8 recapture above a mis-tracked ceiling
                states[y] = _State(by, src, at, T, low)
                continue
            if last_jump is not None and y - last_jump <= 2 and not staged:
                staged = True  # the second step of the same reassessment keeps its year
                src += "+staged"
            else:
                undo = (T, by, src, at, base)  # T: the ceiling before, Prop 8 or not
                by, src, staged, at = undated_year(h, y), "jump", False, y
            T, low, last_jump, base = L, False, y, y
        elif off and new_sale:  # a sale below (or near) the Prop 13 ceiling
            undo, by = None, roll_year_of(new_sale)
            src = "sale-down" if down else "sale-change"
            used.add(new_sale)
            T, low, last_jump, at, base = L, False, y, y, y
        elif down:
            low = prop8 = True
            last_low = y
        elif land_up:
            if L >= T * (1 - TOL):
                low, T = False, L
        elif not low or L >= T * (1 - TOL):
            low, T = False, L
        states[y] = _State(by, src, at, T, low)
    by, src, at = _undone(h, ys, states, by, src, at)
    return Estimate(by, src, prop8, _pending(h, at, used), at)


def _on_trend(h, ys, q):
    """Whether roll q's land carries to the next roll by the factor alone: q's value is a Prop 13 base,
    not a Prop 8 value (2009-13 sales often enrolled already reduced)."""
    later = [t for t in ys if t > q]
    if not later or h[q][0] <= 0:
        return False
    return abs(h[later[0]][0] / (h[q][0] * boe.trend(q, later[0])) - 1) <= TOL


def _recapture(h, ys, y, base):
    """Whether a no-sale rise on roll y after a Prop 8 cut is recapture. While no base roll is known to
    be on its Prop 13 trend (`base` None or _on_trend false), the ceiling is unknown: up to
    RECAPTURE_PEAK times the trended prior peak. Otherwise up to the base's value, trended, with
    RECAPTURE_CAP's margin in land or in total; above both is a new reassessment."""
    L, I = h[y][:2]
    if base is None or base >= y or not _on_trend(h, ys, base):
        return L <= max(h[q][0] * boe.trend(q, y) for q in ys if q < y) * RECAPTURE_PEAK
    f = boe.trend(base, y) * RECAPTURE_CAP
    Lb, Ib = h[base][:2]
    return L <= Lb * f or L + I <= (Lb + Ib) * f


def _undone(h, ys, states, by, src, at):
    """(by, src, at) rolled back past every event whose value didn't hold: the last roll's land is an
    earlier roll's land, trended, and that roll was on its own Prop 13 trend (a Prop 8 value that a
    later price happens to match is no base). The estimate goes back to where it stood then."""
    last = h[ys[-1]][0]

    def held(q):
        st, Lq = states[q], h[q][0]
        return (Lq > 0 and not st.low and Lq >= st.ceiling * (1 - TOL)
                and abs(last / (Lq * boe.trend(q, ys[-1])) - 1) <= REVERT_TOL)
    while at is not None:
        q = next((q for q in reversed(ys) if q < at and held(q)), None)
        if q is None:
            break
        st = states[q]
        by, at = st.by, st.at
        src = st.src if st.src.endswith("+reverted") else st.src + "+reverted"
    return by, src, at


def _pending(h, at, used):
    """The latest sale dated PENDING_FROM or later, before the last lien date, that no event used and
    no roll after it reassessed (the last event's roll `at` is no later than its year). 0 when none."""
    sales = [d for d in _sales_seen(h, FIRST, LAST) if PENDING_FROM <= sale_year(d) < LAST and d not in used]
    if not sales:
        return 0
    d = max(sales)
    return d if at is None or at <= sale_year(d) else 0


def base_year(est, owner_changed=False):
    """The year the site shows: FLOOR for "2007 or earlier" (no event, or one at or before FLOOR).
    A pending sale that `owner_changed` confirms (the homeowner's exemption came on or off since the
    last roll) shows the year it sets."""
    by = roll_year_of(est.pending) if est.pending and owner_changed else est.by
    return FLOOR if by is None else max(by, FLOOR)


def event_kind(src):
    """src without its "+staged" / "+reverted" suffixes."""
    while src.endswith(SUFFIXES):
        src = src.rsplit("+", 1)[0]
    return src


def market_reset(est, ownership):
    """True when the base year was set by a revaluation and one owner of record holds the whole
    parcel, so it can be a sale at market (a parcel held in shares may have been revalued for only
    the share transferred). The roll doesn't say how much the transfer itself covered. A parcel with
    a pending sale is none: its value is not that sale's."""
    return event_kind(est.src) in REVALUED and ownership == 1 and not est.pending
