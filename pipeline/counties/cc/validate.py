"""Check Contra Costa's stage (data/build/cc/) and its estimated base years, and write the figures the
site and method page quote to data/build/cc/validation.json.

Run after `python3 -I pipeline/build.py --county cc` and `python3 -I pipeline/census.py --county cc`:
    python3 -I pipeline/counties/cc/validate.py [--seed N]

The base year has no ground truth in Contra Costa, so the estimate is checked three ways:
  heldOut        houses whose deed set their value (src "deed"), split in two by parcel number: the
                 curve is rebuilt from one half, and the other half's year is estimated from its
                 value alone, as for a house whose deed failed the test. Overall, by the real
                 year's decade, and weighted to the levels of the houses actually dated by value
                 (most of them are long-held, so the overall figure flatters them);
  heldOutPriced  the same for the deed-dated houses whose value shows their deed's price, the
                 surest base years there are (deeds from July 1994 on);
  laterTransfer  the same held-out houses given a pretend later deed g years on: the share the FIT
                 test would wrongly accept (the base year it would show is g years late; the price
                 screen catches some of these in the years it applies to, not counted here);
  price          the price test itself (deeds.py): the factor table against the same shifted a year
                 ("priceTest"), how often passing deeds show their price by era and level
                 ("priceByLevel"), the screen per deed year, and deeds after the lien date;
  acs            owner-occupied homes with a homeowner's exemption and a base year before 1990,
                 against the ACS share of owners who moved in 1989 or earlier, county-wide and by
                 tract (a move-in year is not a base year: a check of scale, not of each house).
Exit 1 when a target is missed (the report still lists every figure).
"""
import argparse
import dataclasses
import json
import math
import random
import re
import statistics
import sys
import zlib
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "pipeline"))
import config as shared  # noqa: E402
import parcels as parcel_records  # noqa: E402
import shapes  # noqa: E402
import stage  # noqa: E402
import summaries  # noqa: E402
from counties.cc import adapter, base_year, config, deeds, sources, tra  # noqa: E402

CFG = config.COUNTY
OUT = stage.stage_dir(CFG.id)

# The Assessor's 2026-27 roll (contracosta.news, 2026-07-03, the Assessor's release): "net assessed
# value of nearly $300.80 billion", up $10.14B (3.48%), 383,191 assessments. It includes the
# unsecured roll, which the release doesn't break out, so the layer's secured figure is reported
# beside it for information.
PUBLISHED = {"totalNet": 300.80e9, "parcels": 383_191,
             "url": "https://contracosta.news/2026/07/03/contra-costa-county-assessor-delivers-2026-2027-assessment-roll-reflecting-historic-growth/"}

TARGETS = {
    "deedSharePct": 75.0,       # houses whose displayed year is their deed's or the year built, minimum
    "heldOutWithin5Pct": 60.0,  # value-only years within 5 of the held-out deed year, minimum
    "zipPct": 99.0,             # comparable houses with a ZIP, minimum
    "areaPct": 98.0,            # parcels inside a city or a Census place, minimum
    "acsPre1990Points": 5.0,    # homeowner-exempt homes based before 1990 vs ACS owners moved in
                                # before 1990, percentage points apart, maximum
}
GAPS = (2, 5, 10, 15, 20, 25, 30)
DEED_SOURCES = ("deed", "new", "decline", "built", "old")  # the shown year is the deed's or the house's


def pct(a, b):
    return round(100 * a / b, 1) if b else None


def deciles(values):
    values = sorted(v for v in values if v is not None)
    if len(values) < 10:
        return None
    return [round(v, 2) if isinstance(v, float) else v for v in statistics.quantiles(values, n=10)]


def read_ndjson(path):
    with path.open() as f:
        for line in f:
            yield json.loads(line)


def half(pid):
    return zlib.crc32(pid.encode()) % 2


def accuracy(diffs):
    n = len(diffs)
    return {"n": n, "exactPct": pct(sum(d == 0 for d in diffs), n),
            "within1Pct": pct(sum(d <= 1 for d in diffs), n),
            "within2Pct": pct(sum(d <= 2 for d in diffs), n),
            "within5Pct": pct(sum(d <= 5 for d in diffs), n),
            "medianError": statistics.median(diffs) if diffs else None}


LEVEL_BIN = 0.1  # log width of the level bins heldOut.levelWeighted weights by


def level_bin(level):
    return math.floor(math.log(level) / LEVEL_BIN)


def held_out(inputs, houses):
    """Value-only years for half the deed-dated houses, from a curve built on the other half; and
    the FIT test against pretend later deeds."""
    rows, level = inputs.rows, inputs.levels
    train = {apn: row for apn, row in rows.items() if half(apn) == 0}
    curve = adapter.curves_of(train, level)["house"]
    test = [r for r in houses if half(r.pid) == 1 and inputs.estimates[r.pid].src == "deed"
            and base_year.FLOOR < sources.deed_year(rows[r.pid]) <= base_year.LAST]
    diffs, priced_diffs, bucket_same = [], [], 0
    by_decade, by_level = {}, {}
    later = {g: Counter() for g in GAPS}
    for r in test:
        year, lv = sources.deed_year(rows[r.pid]), level[r.pid]
        guess = base_year.value_year(lv, curve, base_year.LAST, adapter.year_built(rows[r.pid]))
        diffs.append(abs(guess - year))
        if inputs.estimates[r.pid].priced:
            priced_diffs.append(abs(guess - year))
        by_decade.setdefault(f"{year // 10 * 10}s", []).append(abs(guess - year))
        by_level.setdefault(level_bin(lv), []).append(abs(guess - year))
        bucket_same += bucket(guess) == bucket(year)
        for g in GAPS:
            if year + g <= base_year.LAST and year + g in curve:
                later[g]["n"] += 1
                later[g]["accepted"] += base_year.estimate(deeds.Deed(year + g), lv, curve).src == "deed"
    # weighted to the houses dated by value: each level bin's within-5 share, by how many of them
    fitted = Counter(level_bin(e.level) for r in houses
                     if (e := inputs.estimates[r.pid]).src in ("value", "transfer", "prior"))
    weighted = {key: 0.0 for key in ("exactPct", "within2Pct", "within5Pct")}
    covered = sum(n for b, n in fitted.items() if b in by_level)
    for b, n in fitted.items():
        if b in by_level:
            stats = accuracy(by_level[b])
            for key in weighted:
                weighted[key] += stats[key] * n / covered
    return {
        "heldOut": {**accuracy(diffs), "sameBucketPct": pct(bucket_same, len(diffs)),
                    "byRealDecade": {d: accuracy(v) for d, v in sorted(by_decade.items())},
                    "levelWeighted": {**{k: round(v, 1) for k, v in weighted.items()},
                                      "valueFitted": sum(fitted.values()), "covered": covered}},
        "heldOutPriced": accuracy(priced_diffs),
        "laterTransfer": {str(g): {"n": c["n"], "acceptedPct": pct(c["accepted"], c["n"])} for g, c in later.items()},
    }


ERAS = ((1995, 2007), (2008, 2015), (2016, base_year.LAST))
LEVEL_BANDS = (0.55, 0.65, 0.75, 0.85, 0.95, 1.05, 1.15, 1.3, 1.6)


def price_by_level(inputs, houses):
    """How often a house's value shows its deed's price, by deed era and level band: the deeds that
    passed FIT and can be priced (the screen's sample: no new construction, decline or post-lien
    deed), and for comparison the deeds that failed it (dated by value), whose rate is chance."""
    out = {}
    for lo, hi in ERAS:
        bands, failed = {}, Counter()
        for r in houses:
            e, d = inputs.estimates[r.pid], adapter.deed_of(inputs.rows[r.pid])
            if d.year is None or not lo <= d.year <= hi or d.priced is None:
                continue
            if e.src == "value":
                failed["n"] += 1
                failed["priced"] += d.priced
            elif e.src in ("deed", "transfer"):
                band = next((b for b in reversed(LEVEL_BANDS) if e.level >= b), 0)
                c = bands.setdefault(band, Counter())
                c["n"] += 1
                c["priced"] += d.priced
        out[f"{lo}-{hi}"] = {"passing": [{"from": b, "n": bands[b]["n"], "pricedPct": pct(bands[b]["priced"], bands[b]["n"])}
                                         for b in sorted(bands)],
                             "failedFit": {"n": failed["n"], "pricedPct": pct(failed["priced"], failed["n"])}}
    return out


def price_test(houses, rows):
    """Per half-year of deeds from 2009: the share of houses whose value is the deed's price under
    deeds.py's factors, against the same with the sale moved a year earlier or later (one roll's
    factor more or less): the table fits where the share peaks."""
    out = {}
    for r in houses:
        date = sources.deed_date(rows[r.pid])
        if not date or date[0] < 2009:
            continue
        value = r.land + r.imp
        c = out.setdefault(f"{date[0]}{'a' if date[1] < 7 else 'b'}", Counter())
        c["n"] += 1
        c["asIs"] += bool(deeds.priced(value, date, CFG.roll_year))
        c["rollMore"] += bool(deeds.priced(value, (date[0] - 1,) + date[1:], CFG.roll_year))
        c["rollLess"] += bool(deeds.priced(value, (date[0] + 1,) + date[1:], CFG.roll_year))
    return {k: {"n": c["n"], "pricedPct": pct(c["asIs"], c["n"]), "oneRollMorePct": pct(c["rollMore"], c["n"]),
                "oneRollLessPct": pct(c["rollLess"], c["n"])} for k, c in sorted(out.items())}


def after_lien(inputs, houses):
    """Houses deeded on or after the lien date, by month: how many show their price (a whole
    thousand, unfactored), and how each was dated."""
    out = {}
    for r in houses:
        date = sources.deed_date(inputs.rows[r.pid])
        if not date or date < (CFG.roll_year, 1, 1):
            continue
        c = out.setdefault(f"{date[0]}-{date[1]:02d}", Counter())
        c["n"] += 1
        c["priced"] += bool(inputs.estimates[r.pid].priced)
        c[inputs.estimates[r.pid].src] += 1
    return {m: {"n": c["n"], "pricedPct": pct(c["priced"], c["n"]),
                "sources": {k: v for k, v in c.items() if k not in ("n", "priced")}} for m, c in sorted(out.items())}


def recent_levels(inputs, houses):
    """Local levels of houses whose 2024+ deed set their base year, in 0.05 bins, with how many of
    each bin show their price."""
    hist = {}
    for r in houses:
        e = inputs.estimates[r.pid]
        if e.src in ("deed", "new") and e.by >= CFG.recent_sale_from:
            c = hist.setdefault(min(int(e.level / 0.05), 30), Counter())
            c["n"] += 1
            c["priced"] += bool(e.priced)
    return [{"from": round(i * 0.05, 2), "n": hist.get(i, Counter())["n"], "priced": hist.get(i, Counter())["priced"]}
            for i in range(31)]


def gap_range(records, estimates, cfg):
    """The house totals (summaries.gap_totals) with the published comps, and with every 2024+ deed
    passing FIT at MARKET or more taken as a sale, priced or not (the rule before the price test,
    which lets in transfers: a lower bound on the gap). Recomputed here the way stage.py does it,
    so the first matches region.json's totals."""
    def totals(reset):
        houses = [parcel_records.from_record(dataclasses.replace(r, market_reset=reset(r)), cfg)
                  for r in records if parcel_records.is_comparable_house(r)]
        market = parcel_records.MarketEstimator(houses, cfg)
        for p in houses:
            market.apply(p)
        t = summaries.gap_totals(houses)
        return {"comps": market.count, "gap": t["gap"], "marketValue": t["marketValue"], "atMarket": t["atMarket"]}

    def unpriced_too(r):
        e = estimates[r.pid]
        return base_year.market_reset(e) or (e.src == "deed" and e.level >= base_year.MARKET)
    return {"published": totals(lambda r: r.market_reset), "unpricedDeedsToo": totals(unpriced_too)}


def ids_as_apns(count, apns):
    """Public feature ids (id_base + 1 .. id_base + count, one per parcel with a shape) that read as
    a real parcel number."""
    return sum(str(CFG.id_base + i) in apns for i in range(1, count + 1))


def bucket(year):
    return next(label for label, lo, hi in CFG.buckets if lo <= max(year, CFG.year_floor) <= hi)


def fit_by_year(inputs, houses):
    """Per deed year: houses, and the shares dated by value (failing FIT, a screened transfer, or a
    deed after the lien date without its price), by the year built, shown as a decline, and whose
    value shows the deed's price."""
    out = {}
    for r in houses:
        year = sources.deed_year(inputs.rows[r.pid])
        est = inputs.estimates[r.pid]
        if year is None or year <= base_year.FLOOR or est.src in ("none", "old"):
            continue
        c = out.setdefault(year, Counter())
        c["n"] += 1
        c[est.src] += 1
        c["priced"] += bool(est.priced)
    return {str(y): {"n": c["n"], "valuePct": pct(c["value"], c["n"]), "transferPct": pct(c["transfer"], c["n"]),
                     "priorPct": pct(c["prior"], c["n"]), "builtPct": pct(c["built"], c["n"]),
                     "declinePct": pct(c["decline"], c["n"]), "pricedPct": pct(c["priced"], c["n"])}
            for y, c in sorted(out.items())}


# ACS B25038 owner move-in periods (2020-2024 5-year columns) and the same periods of base years.
MOVED_IN = (("B25038008", 0, 1989), ("B25038007", 1990, 1999), ("B25038006", 2000, 2009),
            ("B25038005", 2010, 2019), ("B25038004", 2020, 2022), ("B25038003", 2023, 9999))


def periods(years):
    """Shares (percent) of `years` in each MOVED_IN period, keyed "lo-hi"."""
    years = [y for y in years if y is not None]
    return {f"{lo}-{hi}": pct(sum(lo <= y <= hi for y in years), len(years)) for _, lo, hi in MOVED_IN}


def acs_check(records, rows):
    """Homeowner's-exemption houses and condos by base-year period, against the periods ACS owners
    moved in, county-wide; and the share before pre_year per tract (tracts with 50+ such homes and
    preOk). The ACS years end in 2024, the snapshot's deeds in 2026, so the last periods differ."""
    acs = json.loads((ROOT / CFG.census.acs_cache).read_text())["data"]
    total = {col: sum(t["B25038"]["estimate"][col] for t in acs.values()) for col, _, _ in MOVED_IN}
    owners = sum(t["B25038"]["estimate"]["B25038002"] for t in acs.values())
    moved = total["B25038008"]
    tracts = json.loads((OUT / "tracts.geojson").read_text())["features"]
    index = shapes.RegionIndex([shapes.Region(f["properties"]["geoid"], f["geometry"]) for f in tracts])
    props = {f["properties"]["geoid"]: f["properties"] for f in tracts}
    homes = [r for r in records if r.hox and r.base_year is not None and r.use_group in ("sfr", "condo")]
    per = {}
    for r in homes:
        geoid = index.find(r.center) if r.center else None
        if geoid:
            c = per.setdefault(geoid, Counter())
            c["n"] += 1
            c["pre"] += r.base_year < CFG.pre_year
    pairs = [(100 * c["pre"] / c["n"], props[g]["prePct"]) for g, c in per.items()
             if c["n"] >= 50 and props[g]["preOk"] and props[g]["prePct"] is not None]
    deed_pre = sum((sources.deed_year(rows[r.pid]) or 9999) < CFG.pre_year for r in homes)
    return {"acsOwnersMovedInBefore1990Pct": pct(moved, owners),
            "acsMovedIn": {f"{lo}-{hi}": pct(total[col], owners) for col, lo, hi in MOVED_IN},
            "hoxBaseYear": periods(r.base_year for r in homes),
            "hoxDeedYear": periods(sources.deed_year(rows[r.pid]) for r in homes),
            "hoxHomesBasePre1990Pct": pct(sum(r.base_year < CFG.pre_year for r in homes), len(homes)),
            "hoxHomesDeedPre1990Pct": pct(deed_pre, len(homes)),  # the latest deed's year, untested
            "hoxHomes": len(homes), "tracts": len(pairs),
            "tractCorrelation": round(statistics.correlation(*zip(*pairs)), 3) if len(pairs) > 2 else None,
            "tractMeanDiff": round(statistics.fmean(a - b for a, b in pairs), 1) if pairs else None}


def non_market_ratios(records, cfg):
    """Each recent sale's $/sq ft over the median of its COMPS_K nearest other recent sales: the
    histogram behind cfg.non_market_share (MarketEstimator's test, before it drops any)."""
    houses = [parcel_records.from_record(r, cfg) for r in records if parcel_records.is_comparable_house(r)]
    candidates = [p for p in houses if p.sale_ppsf is not None and p.center]
    est = parcel_records.MarketEstimator([], cfg)
    grid = est._grid(candidates)
    ratios = []
    for p in candidates:
        near = est._nearest(grid, p.center, skip=p)
        if len(near) >= shared.COMPS_K:
            ratios.append(p.sale_ppsf / statistics.median(q.sale_ppsf for q in near))
    hist = Counter(min(int(r / 0.05), 30) for r in ratios)
    bins = [{"from": round(i * 0.05, 2), "n": hist.get(i, 0)} for i in range(31)]
    return {"candidates": len(candidates), "judged": len(ratios),
            "below": sum(r < cfg.non_market_share for r in ratios), "share": cfg.non_market_share,
            "histogram": bins}


def pid_scan(pids, seed):
    """Search every file under data/build/cc/ for 1,000 random parcel numbers ("257322013") and
    their dashed form ("257-322-013") as whole tokens. A match that is a bare JSON number (a value
    that happens to equal a parcel number) is a coincidence, counted apart."""
    sample = random.Random(seed).sample(sorted(pids), 1000)
    forms = {p for pid in sample for p in (pid, f"{pid[:3]}-{pid[3:6]}-{pid[6:]}")}
    token = re.compile(r"(?<![0-9A-Za-z.])[0-9]{3}-?[0-9]{3}-?[0-9]{3}(?![0-9A-Za-z])")
    hits, numeric, files = [], 0, 0
    for path in sorted(OUT.rglob("*")):
        if not path.is_file() or path.name == "validation.json":
            continue
        files += 1
        text = path.read_text(errors="replace")
        found = 0
        for m in token.finditer(text):
            if m.group() not in forms:
                continue
            before, after = text[m.start() - 1: m.start()], text[m.end(): m.end() + 1]
            if before in ":,[" and after in ",]}" and "-" not in m.group():
                numeric += 1
            else:
                found += 1
        if found:
            hits.append({"file": str(path.relative_to(ROOT)), "count": found})
    return {"sampled": len(sample), "files": files, "hits": hits, "numericCoincidences": numeric}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=20261204)
    args = ap.parse_args(argv)
    region = json.loads((OUT / "region.json").read_text())

    inputs = adapter.Inputs()
    records = list(inputs.records())
    houses = [r for r in records if parcel_records.is_comparable_house(r)]
    est = inputs.estimates
    house_src = Counter(est[r.pid].src for r in houses)
    by_bucket = Counter(bucket(r.base_year) for r in houses if r.base_year is not None)
    deed_bucket = Counter(bucket(sources.deed_year(inputs.rows[r.pid])) for r in houses
                          if sources.deed_year(inputs.rows[r.pid]))
    checks_by = held_out(inputs, houses)

    tiles = list(read_ndjson(OUT / "parcels.ndjson"))
    house_props = [f["properties"] for f in tiles if f["properties"]["kind"] == "h"]
    cells, pre_by_tier = Counter(), {}
    for f in read_ndjson(OUT / "cells.ndjson"):
        z = f["tippecanoe"]["minzoom"]
        cells[z] += 1
        pre_by_tier.setdefault(z, []).append(f["properties"].get("pre"))
    tracts = json.loads((OUT / "tracts.geojson").read_text())["features"]

    with_shape = sum(1 for _ in inputs.shapes())
    taxable = [r for r in records if r.taxable]
    secured_net = sum(r.net_taxable for r in taxable)
    report = {
        "build": json.loads((OUT / "build.json").read_text())["id"],
        "snapshot": json.loads((ROOT / config.SNAPSHOT_DIR / "manifest.json").read_text())["fetched_finished"],
        "rows": len(records),
        "parcels": {"drawn": region["parcels"], "withShape": with_shape,
                    "stacked": with_shape - region["parcels"],
                    "outsideAreas": with_shape - sum(region["areas"].values())},
        "byKind": {k: v["count"] for k, v in region["byKind"].items()},
        "byUseGroup": dict(Counter(r.use_group for r in records).most_common()),
        "houses": len(houses),
        "houseUse": sum(r.house_use for r in records),
        "baseYear": {
            "curves": {g: {str(y): round(math.exp(v), 3) for y, v in c.items()} for g, c in inputs.curves.items()},
            "houseSources": dict(house_src.most_common()),
            "deedSharePct": pct(sum(house_src[k] for k in DEED_SOURCES), len(houses)),
            "pricedDeedSharePct": pct(sum(est[r.pid].src in ("deed", "new") and bool(est[r.pid].priced)
                                          for r in houses), len(houses)),
            "screens": {g: {str(y): v for y, v in sc.items()} for g, sc in inputs.screens.items()},
            "priceTest": price_test(houses, inputs.rows),
            "priceByLevel": price_by_level(inputs, houses),
            "afterLien": after_lien(inputs, houses),
            "declineByDeedYear": {str(y): n for y, n in sorted(Counter(
                sources.deed_year(inputs.rows[r.pid]) for r in houses if est[r.pid].src == "decline").items())},
            "builtBeforeBase": sum(r.base_year is not None and r.yb is not None and r.base_year < r.yb - 1
                                   and r.yb > CFG.year_floor + 1 for r in houses),
            "recentLevels": recent_levels(inputs, houses),
            "valueSharePct": pct(sum(house_src[k] for k in ("value", "transfer", "prior")), len(houses)),
            "houseBuckets": {k: pct(by_bucket[k], len(houses)) for k, _, _ in CFG.buckets},
            "deedYearBuckets": {k: pct(deed_bucket[k], len(houses)) for k, _, _ in CFG.buckets},
            "byDeedYear": fit_by_year(inputs, houses),
            **checks_by,
            "acs": acs_check(records, inputs.rows),
        },
        "nonMarket": non_market_ratios(records, CFG),
        "rates": {"fiscalYear": config.RATES_FISCAL_YEAR, "source": config.RATES_SOURCE,
                  "fallbackMethod": "an area the book doesn't list takes the most common rate among the "
                                    f"{tra.NEAR_K} nearest listed-area parcels of each of its parcels",
                  "fallbackParcels": sum(f["parcels"] for f in inputs.rate_fallbacks.values()),
                  "fallbacks": {a: {**f, "rate": None if f["rate"] is None else round(f["rate"] * 100, 4)}
                                for a, f in inputs.rate_fallbacks.items()},
                  "houseRateDeciles": deciles(r.rate * 100 for r in houses)},
        "zip": {"housesPct": pct(sum(r.zip5 is not None for r in houses), len(houses)),
                "allPct": pct(sum(r.zip5 is not None for r in records), len(records))},
        "levy": {"securedNet": secured_net, "tax": round(sum(r.net_taxable * r.rate for r in taxable)),
                 "publishedTotalNet": PUBLISHED["totalNet"],
                 "securedOverPublishedPct": round(100 * secured_net / PUBLISHED["totalNet"], 1),
                 "hoxExemptions": sum(r.hox for r in records), "source": PUBLISHED["url"]},
        "totals": region["totals"],
        "deciles": {
            "houseGap": deciles(p.get("gap") for p in house_props),
            "houseShare": deciles(p.get("share") for p in house_props),
            "houseTpsf": deciles(p.get("tpsf") for p in house_props),
            "housesByYear": deciles(p.get("by") for p in house_props),
            "cellPre": {str(z): deciles(v) for z, v in sorted(pre_by_tier.items())},
            "tractIncome": deciles(f["properties"].get("income") for f in tracts),
            "tractSenior65Pct": deciles(f["properties"].get("senior65Pct") for f in tracts),
            "tractPrePct": deciles(f["properties"].get("prePct") for f in tracts),
        },
        "cells": {str(z): n for z, n in sorted(cells.items())},
        "premium": region["premium"],
        "gapRange": gap_range(records, est, CFG),
        "idsAsApns": ids_as_apns(with_shape, set(inputs.rows)),
    }
    report["pidScan"] = pid_scan(inputs.rows.keys(), args.seed)

    checks = {
        "deedSharePct": report["baseYear"]["deedSharePct"] >= TARGETS["deedSharePct"],
        "heldOutWithin5Pct": report["baseYear"]["heldOut"]["within5Pct"] >= TARGETS["heldOutWithin5Pct"],
        "zipPct": report["zip"]["housesPct"] >= TARGETS["zipPct"],
        "areaPct": pct(with_shape - report["parcels"]["outsideAreas"], with_shape) >= TARGETS["areaPct"],
        "acsPre1990": abs(report["baseYear"]["acs"]["hoxHomesBasePre1990Pct"]
                          - report["baseYear"]["acs"]["acsOwnersMovedInBefore1990Pct"]) <= TARGETS["acsPre1990Points"],
        "pidScanClean": not report["pidScan"]["hits"],
        "idsAreNoApns": report["idsAsApns"] == 0,
        "gapRecomputed": abs(report["gapRange"]["published"]["gap"] - region["totals"]["gap"]) <= 0.005 * region["totals"]["gap"],
    }
    report["checks"] = checks
    (OUT / "validation.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
    print(json.dumps({k: report[k] for k in ("houses", "checks")}, indent=1))
    print(json.dumps({k: report["baseYear"][k] for k in ("deedSharePct", "pricedDeedSharePct", "valueSharePct", "heldOut", "heldOutPriced", "acs")}, indent=1))
    print(f"wrote {(OUT / 'validation.json').relative_to(ROOT)}", file=sys.stderr)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
