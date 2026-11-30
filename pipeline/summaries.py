"""Area-level summaries the site's rail reads from meta.json."""
import statistics

import config

# Assessment base-year buckets, oldest first. 1975 means "1975 or earlier" (Prop 13 rolled
# every value back to the 1975 roll).
BUCKETS = [
    ("≤1975", 0, 1975), ("1976–79", 1976, 1979), ("1980s", 1980, 1989), ("1990s", 1990, 1999),
    ("2000s", 2000, 2009), ("2010s", 2010, 2019), ("2020s", 2020, 9999),
]

KINDS = {"h": "Houses", "a": "Apartments", "c": "Commercial"}


def bucket_of(year):
    for i, (_, lo, hi) in enumerate(BUCKETS):
        if lo <= year <= hi:
            return i
    return None


def bill_by_bucket(houses):
    """Median house bill and house count per base-year bucket."""
    groups = [[] for _ in BUCKETS]
    for h in houses:
        if h["by"] is not None:
            groups[bucket_of(h["by"])].append(h["tax"])
    return {
        "labels": [b[0] for b in BUCKETS],
        "ranges": [[b[1], b[2]] for b in BUCKETS],
        "median": [round(statistics.median(g)) if g else None for g in groups],
        "count": [len(g) for g in groups],
    }


def by_kind(parcels):
    """Per property kind: parcel count, share locked in before config.PRE_YEAR, and total tax."""
    out = {}
    for kind, label in KINDS.items():
        group = [p for p in parcels if p["kind"] == kind and p["by"] is not None and not p.get("ex")]
        if not group:
            continue
        old = sum(1 for p in group if p["by"] < config.PRE_YEAR)
        out[kind] = {"label": label, "count": len(group), "pre1990Pct": round(100 * old / len(group)),
                     "tax": sum(p["tax"] for p in group)}
    return out


LEVY = 0.01  # the Prop 13 general levy; the rest of a parcel's rate is voter-approved debt


def gap_totals(houses):
    """Totals over houses (Parcels) with a market estimate. gapLevy is the 1% levy's part of
    the gap, the part the county's levy split applies to. The gap is net: houses that pay more
    than their estimate count against it, and `over` gives their count and (negative) sum."""
    priced = [p for p in houses if "gap" in p.props]
    over = [p.props["gap"] for p in priced if p.props["gap"] < 0]
    return {"houses": len(priced), "paid": sum(p.props["tax"] for p in priced),
            "atMarket": sum(p.props["mktTax"] for p in priced),
            "gap": sum(p.props["gap"] for p in priced),
            "gapLevy": round(sum(p.props["gap"] * LEVY / p.rate for p in priced)),
            "marketValue": sum(p.props["mkt"] for p in priced),
            "over": {"houses": len(over), "gap": sum(over)}}


def breakdown(houses):
    """Houses and summed gap by whether the house claims the homeowner's exemption."""
    groups = {"exemption": lambda h: h.get("hox"), "noExemption": lambda h: not h.get("hox")}
    priced = [h for h in houses if "gap" in h]
    out = {}
    for name, test in groups.items():
        group = [h for h in priced if test(h)]
        out[name] = {"houses": len(group), "gap": sum(h["gap"] for h in group)}
    return out


def percentile(values, pct):
    values = sorted(values)
    return values[min(len(values) - 1, round(pct / 100 * (len(values) - 1)))] if values else None


def tpsf_cap(values):
    """Tax per sq ft at the 98th percentile of the drawn parcels' values: the map's 3D heights
    stop growing above it, so a few outliers don't flatten every other parcel."""
    return percentile(values, 98)
