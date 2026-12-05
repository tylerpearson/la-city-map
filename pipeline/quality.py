"""Houses whose estimate the roll can't support: they get no new buyer's tax, gap or share, and props["nq"]
says why ("pending": a change of ownership the roll's value doesn't reflect yet, so the gap would
be the seller's; "assessed": the roll lists a placeholder value; "comps": fewer than
config.COMPS_MIN recent sales within config.COMPS_REACH_KM, none included; "size": the size on
record; "built": assessed below market when built).

The size and built rules compare a house's estimate with its own assessment. Its excess is
(mkt / assessed) divided by the median of that ratio over every house with an estimate and the
same held year (parcels.held_year, the base year of the value as a whole: a rebuild on an old lot is
not measured against that year's sales), so a long-held house isn't flagged for the gap Prop 13 itself makes. A recent sale at
market is its own estimate (ratio about 1), so a 2024+ house is measured against market level.
"""
import statistics
from collections import Counter, defaultdict

import config
from parcels import ESTIMATE_KEYS

REASONS = ("pending", "assessed", "comps", "size", "built")  # every value nq takes

# "assessed": land plus improvements under ASSESSED_FLOOR is a placeholder on the roll, not an
# assessment (the county's lowest are $10 to $23, then $911; real values start near $3,000).
ASSESSED_FLOOR = 1000

# "size": the house is SIZE_TIMES the median size of the sales that priced it (so its size on
# record drives the estimate), its excess is at least SIZE_EXCESS (its assessment doesn't support
# that size), and its record lists at least ROOM_SQFT sq ft per bedroom and bathroom, or none.
SIZE_TIMES, SIZE_EXCESS, ROOM_SQFT = 3, 5, 1000

# "size", the other way: the house is under SMALL_TIMES the median size of its comps and its
# estimate is under SMALL_VALUE of its own assessed value. Prop 13 keeps an assessment at or below
# market, so the size on record is a fraction of the house (a guest house's or ADU's footage).
SMALL_TIMES, SMALL_VALUE = 0.5, 0.5

# "built": first assessed as new (base year within BUILT_YEARS of the year built, after the
# region's year_floor) at
# an excess of BUILT_EXCESS or more, net of the estimate's size bias. Prop 13 can't put a new
# house's first assessment below its base year's level; price restriction or an assessment before
# it was finished can.
BUILT_YEARS, BUILT_EXCESS = 2, 3

# The estimate prices every sq ft alike, so it overstates houses larger than their comps and
# understates smaller ones. Leave-one-out over the county's recent sales: the median overstatement
# is about (sqft / comp sqft) ** SIZE_BIAS_POWER, flat past SIZE_BIAS_CAP times the comps
# (0.79 at 0.5-0.75x, 1.06 at 1-1.33x, 1.31 at 1.5-2x, 1.39 at 2-3x, 1.43 at 3-5x).
SIZE_BIAS_POWER, SIZE_BIAS_CAP = 0.5, 2


def _ratio(p):
    return p.props["mkt"] / p.assessed


def year_ratios(parcels):
    """{held year: median mkt / assessed} over houses with an estimate and a real assessment."""
    ratios = defaultdict(list)
    for p in parcels:
        if "mkt" in p.props and p.assessed >= ASSESSED_FLOOR and p.held_year is not None:
            ratios[p.held_year].append(_ratio(p))
    return {year: statistics.median(values) for year, values in ratios.items()}


def size_bias(p):
    """How much the estimate overstates a house of its size relative to its comps."""
    return min(p.props["sqft"] / p.comp_sqft, SIZE_BIAS_CAP) ** SIZE_BIAS_POWER


def reason(p, ratios, year_floor):
    """"pending", "assessed", "comps", "size", "built" or None. A pending change of ownership is
    always flagged; otherwise only houses estimated from comps, or with no sale in reach to
    estimate from (comp_count 0), can be: a recent sale at market is its own estimate."""
    props = p.props
    if p.pending and props["kind"] == "h":
        return "pending"
    if p.comp_count == 0:
        return "comps"
    if p.comp_sqft is None or "mkt" not in props:
        return None
    if p.assessed < ASSESSED_FLOOR:
        return "assessed"
    if p.comp_count is not None and p.comp_count < config.COMPS_MIN:
        return "comps"
    if props["sqft"] < SMALL_TIMES * p.comp_sqft and props["mkt"] < SMALL_VALUE * p.assessed:
        return "size"
    by = p.held_year
    if by is None or not ratios.get(by):
        return None
    excess = _ratio(p) / ratios[by]
    sqft = props["sqft"]
    rooms = (props.get("bd") or 0) + (props.get("ba") or 0)
    if sqft >= SIZE_TIMES * p.comp_sqft and excess >= SIZE_EXCESS and (not rooms or sqft / rooms >= ROOM_SQFT):
        return "size"
    yb = props.get("yb")
    if yb and by > year_floor and 0 <= by - yb <= BUILT_YEARS and excess / size_bias(p) >= BUILT_EXCESS:
        return "built"
    return None


def few_comps(parcels):
    """How many houses keep an estimate priced from fewer than config.COMPS_K sales."""
    return sum(1 for p in parcels if "mkt" in p.props and p.comp_count is not None
               and p.comp_count < config.COMPS_K)


def flag(parcels, cfg):
    """Drop the estimate of every house the roll can't support and say why. Returns the counts
    by reason."""
    parcels = list(parcels)
    ratios = year_ratios(parcels)
    counts = Counter()
    for p in parcels:
        why = reason(p, ratios, cfg.year_floor)
        if not why:
            continue
        for key in ESTIMATE_KEYS + (("tpsf",) if why == "size" else ()):
            p.props.pop(key, None)
        p.props["nq"] = why
        counts[why] += 1
    return counts
