"""Area-level summaries the site's rail reads from meta.json. Year buckets and the long-held share
test each parcel's held_year (parcels.held_year), the base year of its value as a whole."""
import statistics

KINDS = {"h": "Houses", "a": "Apartments", "c": "Commercial"}


def bucket_of(year, buckets):
    for i, (_, lo, hi) in enumerate(buckets):
        if lo <= year <= hi:
            return i
    return None


def bill_by_bucket(houses, buckets):
    """Median house bill and house count per base-year bucket (CountyConfig.buckets), over house
    Parcels."""
    groups = [[] for _ in buckets]
    for h in houses:
        if h.held_year is not None:
            groups[bucket_of(h.held_year, buckets)].append(h.props["tax"])
    return {
        "labels": [b[0] for b in buckets],
        "ranges": [[b[1], b[2]] for b in buckets],
        "median": [round(statistics.median(g)) if g else None for g in groups],
        "count": [len(g) for g in groups],
    }


def by_kind(parcels, cfg):
    """Per property kind, over Parcels that are not or may not be exempt: parcel count and total
    tax over all of them (the same houses gap_totals draws from), and the share locked in before
    cfg.pre_year over those with a held year."""
    out = {}
    for kind, label in KINDS.items():
        group = [p for p in parcels if p.props["kind"] == kind and not p.props.get("ex")]
        if not group:
            continue
        dated = [p.held_year for p in group if p.held_year is not None]
        old = sum(1 for y in dated if y < cfg.pre_year)
        out[kind] = {"label": label, "count": len(group),
                     "prePct": round(100 * old / len(dated)) if dated else None,
                     "tax": sum(p.props["tax"] or 0 for p in group)}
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
