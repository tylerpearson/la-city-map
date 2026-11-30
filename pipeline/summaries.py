"""Area-level summaries the site's rail and time-lapse read from meta.json."""
import statistics
from collections import Counter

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
    """Per property kind: parcel count, share locked in before 1990, and total tax."""
    out = {}
    for kind, label in KINDS.items():
        group = [p for p in parcels if p["kind"] == kind and p["by"] is not None and not p.get("ex")]
        if not group:
            continue
        old = sum(1 for p in group if p["by"] < 1990)
        out[kind] = {"label": label, "count": len(group), "pre1990Pct": round(100 * old / len(group)),
                     "tax": sum(p["tax"] for p in group)}
    return out


def houses_by_year(houses):
    """House count per exact base year, for the time-lapse counter."""
    counts = Counter(h["by"] for h in houses if h["by"] is not None)
    return {str(y): n for y, n in sorted(counts.items())}


def gap_totals(houses):
    priced = [h for h in houses if "gap" in h]
    return {"houses": len(priced), "paid": sum(h["tax"] for h in priced),
            "atMarket": sum(h["mktTax"] for h in priced), "gap": sum(h["gap"] for h in priced),
            "marketValue": sum(h["mkt"] for h in priced)}


def percentile(values, pct):
    values = sorted(values)
    return values[min(len(values) - 1, round(pct / 100 * (len(values) - 1)))] if values else None


def tpsf_cap(features):
    """Tax per sq ft at the 98th percentile: the map's 3D heights stop growing above it, so a
    few outliers don't flatten every other parcel."""
    return percentile([f["properties"]["tpsf"] for f in features if "tpsf" in f["properties"]], 98)
