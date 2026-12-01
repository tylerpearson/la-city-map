"""Check San Francisco's stage (data/build/sf/) against its sources and the spec's targets, and write
the figures the site and method page quote to data/build/sf/validation.json.

Run after `python3 -I pipeline/build.py --county sf`:
    python3 -I pipeline/counties/sf/validate.py [--seed N]

Exit 1 when a target is missed (the report still lists every figure), so a miss is reported with
its numbers rather than tuned around.
"""
import argparse
import json
import random
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "pipeline"))
import config as shared  # noqa: E402
import parcels as parcel_records  # noqa: E402
import stage  # noqa: E402
from counties.sf import adapter, base_year, config, sources  # noqa: E402

CFG = config.COUNTY
OUT = stage.stage_dir(CFG.id)

# The FY2026-27 roll as the Assessor-Recorder announced it (press release, 2026-07-17,
# https://www.sf.gov/news-assessor-recorder-joaquin-torres-releases-2026-2027-assessment-roll):
# total local roll "approximately $361.1 billion ... after exemptions"; "exemptions totaling
# approximately $23.15 billion"; unsecured "a total assessed value of $23.3 billion" before
# exemptions. Secured gross = 361.1 + 23.15 - 23.3 = $360.95B, which the roll's land, improvement,
# fixture and personal property values must match (the release rounds to $0.05-0.1B, about 0.03%).
# Secured net can't be checked as tightly: the release doesn't split exemptions between the secured
# and unsecured rolls, so total net minus unsecured gross is reported for information only.
PUBLISHED = {"totalNet": 361.1e9, "exemptions": 23.15e9, "unsecuredGross": 23.3e9,
             "url": "https://www.sf.gov/news-assessor-recorder-joaquin-torres-releases-2026-2027-assessment-roll"}

TARGETS = {
    "houses": (94_390, 0.01),          # comparable houses, +-1%
    "floorPct": (50.8, 0.5),           # "2007 or earlier", parcels with land > 0, +-0.5 points
    "saleExactPct": 93.0,              # agreement with the latest sale year 2007-2024, minimum
    "zipPct": 99.0,                    # comparable houses with a ZIP, minimum
    "levyPct": 0.5,                    # secured gross within 0.5% of the published figure
}


# Recent-sale events dated by a recorded sale; "jump" is a reassessment with no sale date on any roll.
WITH_SALE = frozenset({"jump+sale", "sale-down", "sale-change"})


def pct(a, b):
    return round(100 * a / b, 1) if b else None


def deciles(values):
    values = sorted(v for v in values if v is not None)
    if len(values) < 10:
        return None
    return [round(v, 2) if isinstance(v, float) else v for v in statistics.quantiles(values, n=10)]


def latest_sale(h):
    dates = [v[2] for v in h.values() if v[2]]
    return base_year.sale_year(max(dates)) if dates else None


def agreement(pairs):
    """pairs: (estimated year or None, sale year) -> exact / within-1 shares."""
    st = Counter()
    for by, sale in pairs:
        st["n"] += 1
        if by is None:
            st["none"] += 1
        elif by == sale:
            st["exact"] += 1
        elif abs(by - sale) == 1:
            st["pm1"] += 1
        else:
            st["earlier" if by < sale else "later"] += 1
    n = st["n"]
    return {"n": n, "exactPct": pct(st["exact"], n), "within1Pct": pct(st["exact"] + st["pm1"], n),
            "earlierPct": pct(st["earlier"], n), "laterPct": pct(st["later"], n), "nonePct": pct(st["none"], n)}


def masked(h):
    return {y: (land, imp, 0) for y, (land, imp, _) in h.items()}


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
    low = [b for b in bins if 0.1 <= b["from"] <= 0.5]
    trough = min(low, key=lambda b: (b["n"], -b["from"]))
    return {"candidates": len(candidates), "judged": len(ratios),
            "below": sum(r < cfg.non_market_share for r in ratios), "share": cfg.non_market_share,
            "histogram": bins, "trough": trough["from"]}


def read_ndjson(path):
    with path.open() as f:
        for line in f:
            yield json.loads(line)


def pid_scan(pids, seed):
    """Search every file under data/build/sf/ for 1,000 random roll parcel numbers (both the
    "0001001" and the roll's "0001 001" spelling) as whole tokens. A match that is a bare JSON number
    (a tax of $1,621,021 against parcel 1621021) is a coincidence, counted apart; a parcel number
    leaked into an output would be text."""
    sample = random.Random(seed).sample(sorted(pids), 1000)
    forms = {p for pid in sample for p in (pid, f"{pid[:4]} {pid[4:]}")}
    token = re.compile(r"(?<![0-9A-Za-z.])[0-9]{4} ?[0-9]{3}[A-Z]?(?![0-9A-Za-z])")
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
            if before in ":,[" and after in ",]}" and " " not in m.group():
                numeric += 1
            else:
                found += 1
        if found:
            hits.append({"file": str(path.relative_to(ROOT)), "count": found})
    return {"sampled": len(sample), "files": files, "hits": hits, "numericCoincidences": numeric}


def situs_agreement(current, seed):
    """Share of parcels whose PROPLOC number and street match one of their EAS addresses, over
    every joined parcel and over a random 200."""
    from counties.sf import situs
    eas = {}
    with sources.rows(ROOT / config.ADDRESSES_FILE) as (col, reader):
        for r in reader:
            pid = r[col["parcel_number"]].strip()
            if pid in current:
                eas.setdefault(pid, set()).add((sources.number(r[col["address_number"]]),
                                                situs.street(r[col["street_name"]], r[col["street_type"]])))
    joined = sorted(pid for pid in eas if situs.parse(current[pid]["PROPLOC"]).house_no)

    def ok(pid):
        s = situs.parse(current[pid]["PROPLOC"])
        return (s.house_no, s.street) in eas[pid]
    sample = random.Random(seed).sample(joined, 200)
    return {"joined": len(joined), "matchPct": pct(sum(map(ok, joined)), len(joined)),
            "sample200Pct": pct(sum(map(ok, sample)), 200)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=20261130)
    args = ap.parse_args(argv)
    region = json.loads((OUT / "region.json").read_text())

    inputs = adapter.Inputs()
    records = list(inputs.records())
    current = inputs.current
    hist, _ = sources.history(ROOT / config.ROLLS_DIR, current.keys())
    histories = {pid: adapter.history_of(hist.get(pid, {}), current[pid]) for pid in current}
    with_shape = {pid for pid, _ in inputs.shapes()}
    valued = [r for r in records if r.land > 0]
    houses = [r for r in records if parcel_records.is_comparable_house(r)]

    # ---------- base year ----------
    est = inputs.estimates
    floor = sum(r.base_year == base_year.FLOOR for r in valued)
    by_bucket = Counter(CFG.buckets[i][0] for i in (
        next(j for j, (_, lo, hi) in enumerate(CFG.buckets) if lo <= r.base_year <= hi) for r in valued))
    house_bucket = Counter(CFG.buckets[i][0] for i in (
        next(j for j, (_, lo, hi) in enumerate(CFG.buckets) if lo <= r.base_year <= hi) for r in houses))
    src = Counter(e.src for pid, e in est.items())

    def sale_pairs(keep, estimate=lambda pid: est[pid]):
        for r in valued:
            s = latest_sale(histories[r.pid])
            if s is not None and 2007 <= s <= 2024 and keep(r):
                yield estimate(r.pid).by, s
    house_pids = {r.pid for r in houses}
    recent = [r for r in houses if r.base_year >= CFG.recent_sale_from and r.market_reset]
    held_out = {r.pid: base_year.estimate(masked(histories[r.pid])) for r in valued}
    same_display = sum(base_year.base_year(held_out[r.pid]) == r.base_year for r in valued)

    # ---------- outputs ----------
    tiles = list(read_ndjson(OUT / "parcels.ndjson"))
    house_props = [f["properties"] for f in tiles if f["properties"]["kind"] == "h"]
    cells = Counter()
    pre_by_tier = {}
    for f in read_ndjson(OUT / "cells.ndjson"):
        z = f["tippecanoe"]["minzoom"]
        cells[z] += 1
        pre_by_tier.setdefault(z, []).append(f["properties"].get("pre"))
    blocks = {}
    for path in (OUT / "blocks").glob("*.json"):
        blocks.update(json.loads(path.read_text()))
    tracts_path = OUT / "tracts.geojson"
    tracts = json.loads(tracts_path.read_text())["features"] if tracts_path.exists() else None

    taxable = [r for r in records if r.taxable]
    secured_net = sum(r.net_taxable for r in taxable)
    n = sources.number
    secured_gross = sum(n(row["RP1LNDVAL"]) + n(row["RP1IMPVAL"]) + n(row["RP1FXTVAL"]) + n(row["RP1PPTVAL"])
                        for row in current.values())
    published_gross = PUBLISHED["totalNet"] + PUBLISHED["exemptions"] - PUBLISHED["unsecuredGross"]
    published_net = PUBLISHED["totalNet"] - PUBLISHED["unsecuredGross"]

    report = {
        "build": json.loads((OUT / "build.json").read_text())["id"],
        "rows": len(records),
        "parcels": {"withShape": len(with_shape), "drawn": region["parcels"],
                    "stacked": len(with_shape) - region["parcels"],
                    "noShape": len(records) - len(with_shape),
                    "noCenter": sum(r.center is None for r in records),
                    "outsideAreas": len(with_shape) - sum(region["areas"].values())},
        "byKind": {k: v["count"] for k, v in region["byKind"].items()},
        "byUseGroup": dict(Counter(r.use_group for r in records).most_common()),
        "byPropertyType": dict(Counter(row["PropertyType"] or "(blank)" for row in current.values()).most_common()),
        "houses": len(houses),
        "houseUse": sum(r.house_use for r in records),
        "baseYear": {
            "valued": len(valued),
            "floor": floor, "floorPct": pct(floor, len(valued)),
            "buckets": {k: pct(by_bucket[k], len(valued)) for k, _, _ in CFG.buckets},
            "houseBuckets": {k: pct(house_bucket[k], len(houses)) for k, _, _ in CFG.buckets},
            "sources": dict(src.most_common()),
            "prop8": sum(e.prop8 for e in est.values()),
            "vsLatestSale": {
                "all": agreement(sale_pairs(lambda r: True)),
                "houses": agreement(sale_pairs(lambda r: r.pid in house_pids)),
                "prop8": agreement(sale_pairs(lambda r: est[r.pid].prop8)),
            },
            "heldOut": {**agreement(sale_pairs(lambda r: True, lambda pid: held_out[pid])),
                        "sameDisplayPct": pct(same_display, len(valued))},
        },
        "recentSales": {
            "candidates": len(recent),
            "withSaleDate": sum(base_year.event_kind(est[r.pid].src) in WITH_SALE for r in recent),
            "bySource": dict(Counter(base_year.event_kind(est[r.pid].src) for r in recent).most_common()),
            "byYear": {str(y): dict(Counter(base_year.event_kind(est[r.pid].src) for r in recent
                                            if r.base_year == y).most_common())
                       for y in sorted({r.base_year for r in recent})},
            "beforeOwnership": sum(r.base_year >= CFG.recent_sale_from and
                                   base_year.market_reset(est[r.pid], 1) for r in houses),
            "comps": region["comps"], "nonMarket": region["quality"]["nonMarket"],
        },
        "nonMarket": non_market_ratios(records, CFG),
        "zip": {"housesWithZip": sum(r.zip5 is not None for r in houses),
                "housesPct": pct(sum(r.zip5 is not None for r in houses), len(houses)),
                "allPct": pct(sum(r.zip5 is not None for r in records), len(records))},
        "situs": situs_agreement(current, args.seed),
        "levy": {"rate": config.RATE,
                 "securedGross": secured_gross, "publishedSecuredGross": published_gross,
                 "diffPct": round(100 * (secured_gross - published_gross) / published_gross, 2),
                 "securedNet": secured_net, "tax": round(secured_net * config.RATE),
                 "publishedNetLessUnsecuredGross": published_net,
                 "netDiffPct": round(100 * (secured_net - published_net) / published_net, 2),
                 "source": PUBLISHED["url"]},
        "totals": region["totals"],
        "deciles": {
            "houseGap": deciles(p.get("gap") for p in house_props),
            "houseShare": deciles(p.get("share") for p in house_props),
            "houseTpsf": deciles(p.get("tpsf") for p in house_props),
            "housesByYear": deciles(p.get("by") for p in house_props),
            "cellPre": {str(z): deciles(v) for z, v in sorted(pre_by_tier.items())},
            "tractIncome": deciles(f["properties"].get("income") for f in tracts) if tracts else None,
            "tractSenior65Pct": deciles(f["properties"].get("senior65Pct") for f in tracts) if tracts else None,
        },
        "cells": {str(z): n for z, n in sorted(cells.items())},
        "blocks": {"faces": len(blocks), "withPremium": sum("premium" in b for b in blocks.values())},
        "premium": region["premium"],
    }
    report["pidScan"] = pid_scan(current.keys(), args.seed)

    lo, tol = TARGETS["houses"]
    floor_target, floor_tol = TARGETS["floorPct"]
    checks = {
        "houses": abs(report["houses"] - lo) <= lo * tol,
        "floorPct": abs(report["baseYear"]["floorPct"] - floor_target) <= floor_tol,
        "saleExactPct": report["baseYear"]["vsLatestSale"]["all"]["exactPct"] >= TARGETS["saleExactPct"],
        "zipPct": report["zip"]["housesPct"] >= TARGETS["zipPct"],
        "levyPct": abs(report["levy"]["diffPct"]) <= TARGETS["levyPct"],
        "situs98": report["situs"]["sample200Pct"] >= 98.0,
        "pidScanClean": not report["pidScan"]["hits"],
    }
    report["checks"] = checks
    (OUT / "validation.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
    print(json.dumps({k: report[k] for k in ("houses", "checks")}, indent=1))
    print(f"wrote {(OUT / 'validation.json').relative_to(ROOT)}", file=sys.stderr)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
