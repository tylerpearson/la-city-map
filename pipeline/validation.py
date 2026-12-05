"""Helpers every county's validate.py shares: percentages, deciles, reading a stage's ndjson, and
the non-market sale histogram. What a county checks, and against which published figures, stays
in its own counties/<id>/validate.py."""
import json
import statistics
from collections import Counter

import config
import parcels


def pct(a, b):
    """a as a percent of b, to one place; None when b is 0."""
    return round(100 * a / b, 1) if b else None


def deciles(values):
    """The nine decile cuts of the non-None `values` (floats to two places), or None with fewer
    than ten."""
    values = sorted(v for v in values if v is not None)
    if len(values) < 10:
        return None
    return [round(v, 2) if isinstance(v, float) else v for v in statistics.quantiles(values, n=10)]


def read_ndjson(path):
    with path.open() as f:
        for line in f:
            yield json.loads(line)


def non_market_ratios(records, cfg):
    """Each recent sale's $/sq ft over the median of its COMPS_K nearest other recent sales: the
    histogram behind cfg.non_market_share (MarketEstimator's test, before it drops any), in 0.05
    bins, with the emptiest bin from 0.1 to 0.5 (`trough`), where the share belongs."""
    houses = [parcels.from_record(r, cfg) for r in records if parcels.is_comparable_house(r)]
    candidates = [p for p in houses if p.sale_ppsf is not None and p.center]
    est = parcels.MarketEstimator([], cfg)
    grid = est._grid(candidates)
    ratios = []
    for p in candidates:
        near = est._nearest(grid, p.center, skip=p)
        if len(near) >= config.COMPS_K:
            ratios.append(p.sale_ppsf / statistics.median(q.sale_ppsf for q in near))
    hist = Counter(min(int(r / 0.05), 30) for r in ratios)
    bins = [{"from": round(i * 0.05, 2), "n": hist.get(i, 0)} for i in range(31)]
    low = [b for b in bins if 0.1 <= b["from"] <= 0.5]
    trough = min(low, key=lambda b: (b["n"], -b["from"]))
    return {"candidates": len(candidates), "judged": len(ratios),
            "below": sum(r < cfg.non_market_share for r in ratios), "share": cfg.non_market_share,
            "histogram": bins, "trough": trough["from"]}
