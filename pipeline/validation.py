"""Helpers every county's validate.py shares: percentages, deciles, reading a stage's ndjson, the
non-market sale histogram and the scan of a stage's outputs for parcel numbers. What a county
checks, and against which published figures, stays in its own counties/<id>/validate.py."""
import json
import random
import re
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
    """Each recent sale's $/sq ft over the median of its nearest other recent sales
    (MarketEstimator.ratio, COMPS_MIN to COMPS_K of them): the histogram behind
    cfg.non_market_share and cfg.non_market_hox_share (MarketEstimator's test, before it drops
    any), in 0.05 bins, with the emptiest bin from 0.1 to 0.5 (`trough`), where the share belongs.
    `below` counts the sales the test drops."""
    houses = [parcels.from_record(r, cfg) for r in records if parcels.is_comparable_house(r)]
    candidates = [p for p in houses if p.sale_ppsf is not None and p.center]
    est = parcels.MarketEstimator([], cfg)
    grid = est._grid(candidates)
    judged = [(est.ratio(grid, p), p.props.get("hox")) for p in candidates]
    judged = [(r, hox) for r, hox in judged if r is not None]
    hist = Counter(min(int(r / 0.05), 30) for r, _ in judged)
    bins = [{"from": round(i * 0.05, 2), "n": hist.get(i, 0)} for i in range(31)]
    low = [b for b in bins if 0.1 <= b["from"] <= 0.5]
    trough = min(low, key=lambda b: (b["n"], -b["from"]))
    return {"candidates": len(candidates), "judged": len(judged),
            "below": sum(est.is_non_market(r, hox) for r, hox in judged), "share": cfg.non_market_share,
            "hoxShare": cfg.non_market_hox_share, "histogram": bins, "trough": trough["from"]}


# A parcel number stands alone when no letter, digit or "." (a decimal, a hash) touches it. A "-"
# or " " before it does not hide it: "apn-123-456-789" leaks 123-456-789.
_BEFORE, _AFTER = r"(?<![0-9A-Za-z.])", r"(?![0-9A-Za-z])"


def _json_number(text, start, end):
    """Whether text[start:end] sits where a JSON array or object holds a value: after ":", "," or
    "[" and before ",", "]" or "}", whitespace and a minus sign aside."""
    i, j = start - 1, end
    if i >= 0 and text[i] == "-":
        i -= 1
    while i >= 0 and text[i].isspace():
        i -= 1
    while j < len(text) and text[j].isspace():
        j += 1
    return i >= 0 and j < len(text) and text[i] in ":,[" and text[j] in ",]}"


def pid_scan(out_dir, root, pids, seed, spellings, shape, n=1000):
    """Search every file under `out_dir` but validation.json for `n` of `pids`, drawn with `seed`,
    as whole tokens of `shape` (a regex, no anchors) in every one of `spellings(pid)`. A match
    that is a bare JSON number (a value that happens to equal a parcel number's digits) is a
    coincidence, counted apart; a leaked parcel number would be text. Files are named relative to
    `root`."""
    sample = random.Random(seed).sample(sorted(pids), n)
    forms = {f for pid in sample for f in spellings(pid)} - {""}
    token = re.compile(rf"{_BEFORE}(?:{shape}){_AFTER}")
    hits, numeric, files = [], 0, 0
    for path in sorted(out_dir.rglob("*")):
        if not path.is_file() or path.name == "validation.json":
            continue
        files += 1
        text = path.read_text(errors="replace")
        found = 0
        for m in token.finditer(text):
            if m.group() not in forms:
                continue
            if m.group().isdigit() and _json_number(text, m.start(), m.end()):
                numeric += 1
            else:
                found += 1
        if found:
            hits.append({"file": str(path.relative_to(root)), "count": found})
    return {"sampled": len(sample), "files": files, "hits": hits, "numericCoincidences": numeric}
