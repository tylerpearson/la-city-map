"""Check Sonoma's stage (data/build/son/) against its sources, measure the base-year estimate, and
write the figures the site and method page quote to data/build/son/validation.json.

Run after `python3 -I pipeline/build.py --county son` and `python3 -I pipeline/census.py --county son`:
    python3 -I pipeline/counties/son/validate.py [--seed N]

The base year (base_year.py) is the year of a priced sale. What can be measured:
  fit        how many houses' roll values a priced sale reproduces to 0.5% (the year is then exact,
             short of a coincidence: `chanceFit` counts how often the OTHER sale on record fits too);
  heldOut    recent sales held out: drop the last sale of houses it fits, as if it had no price, and
             see what the estimate says instead (its exact-year and same-display shares, and how
             often it shows no year rather than a wrong one);
  floor      houses with no priced sale since 1988 read "1988 or earlier": how many of them are
             assessed like long-held houses and how many like recent buyers (their assessed $/sq ft
             over the market estimate, against the same ratio for fit houses of known year), and
             how many have a document recorded since 1988 (nearly all do, so a later document can't
             single out a floored house revalued by an unpriced transfer);
  reset      which sign base_year.py read: the land over the sale's trended price, the roll under
             0.6x the price of a sale since the 2008-2012 downturn, or an unpriced transfer (the roll
             1.25x the trended price or more, no construction, a later document);
  saleNotFit why the sales that set a "sale" year don't fit: below the price (Prop 8, or by how far
             and whether before the downturn's end) or above it (construction, or a later document).
Exit 1 when a target is missed (the report still lists every figure).
"""
import argparse
import json
import random
import re
import statistics
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "pipeline"))
import config as shared  # noqa: E402
import parcels as parcel_records  # noqa: E402
import stage  # noqa: E402
from counties.son import adapter, base_year, config, rates  # noqa: E402

CFG = config.COUNTY
OUT = stage.stage_dir(CFG.id)

# The FY2026-27 roll as the Auditor-Controller certified it: "Auditor Certified Values by Tax Base
# 2026-27" (report of 2026-07-23, Tax Year 2026), tax code 00001 PROP 13 TAX RATE, value base 7 (net
# of all exemptions), secured: parcel count 187,482; LOCAL 127,675,219,057; PLUS HOX 478,264,402.
# The parcel layer is refreshed monthly (this archive: the County's November 2026 update, fetched
# 2026-12-04), so roll corrections, appeals and exemption changes since July move it a little.
PUBLISHED = {"securedParcels": 187_482, "securedLocalNet": 127_675_219_057, "securedHox": 478_264_402,
             "url": f"{config.ACTTC}/Certified%20Values%20By%20Tax%20Base/Certified%20Values%20by%20Tax%20Base%202026-27.pdf"}

TARGETS = {
    "houses": (112_000, 0.02),   # comparable houses with a shape, +-2%
    "fitPct": 70.0,              # of houses with a priced sale before the lien date, minimum
    "chanceFitPct": 1.0,         # a second sale that also fits, maximum
    "zipPct": 99.0,              # comparable houses with a ZIP, minimum
    "levyPct": 3.0,              # secured net within 3% of the certified roll
}

PROP8 = frozenset({"800", "801", "812", "820", "850", "870", "871", "880", "881"})  # TaxabilityFull


def pct(a, b):
    return round(100 * a / b, 1) if b else None


def deciles(values):
    values = sorted(v for v in values if v is not None)
    if len(values) < 10:
        return None
    return [round(v, 2) if isinstance(v, float) else v for v in statistics.quantiles(values, n=10)]


def shown(by):
    """The year as the site words it: the floor and anything before it read the same."""
    return None if by is None else max(by, base_year.FLOOR)


def read_ndjson(path):
    with path.open() as f:
        for line in f:
            yield json.loads(line)


def lien_sales(a):
    return [s for s in adapter.sales(a) if s.on < date(CFG.roll_year, 1, 1)]


def value_of(a):
    return adapter.number(a.get("Value601Land")) + adapter.improvements(a)


def sale_detail(a, est):
    """Why a "sale" estimate didn't fit: below or above the trended price, and what explains it."""
    s = lien_sales(a)[0]
    ratio = value_of(a) / base_year.trended(s, CFG.roll_year, config.INFLATION)
    if s.multi:
        return "multi-parcel sale"
    if s.kind != base_year.FULL_VALUE:
        return "less-liens price"
    if ratio < 1:
        if a.get("TaxabilityFull") in PROP8:
            return "below: Prop 8 on record"
        band = "under 0.6x" if ratio < base_year.FAR_UNDER else "0.6x+"
        era = "to 2012" if base_year.sale_base_year(s.on) <= base_year.DOWNTURN_END else "since 2013"
        return f"below {band}: base year {era}"
    b = adapter.building(a)
    if b.built and b.built >= s.on.year:
        return "above: built after the sale"
    if b.effective and b.effective > s.on.year:
        return "above: renovated after the sale"
    band = "1.25x+" if ratio >= base_year.RESET_RATIO else "under 1.25x"
    later = b.doc is not None and s.on < b.doc < date(CFG.roll_year, 1, 1)
    return f"above {band}: " + ("later document" if later else "no later document")


def reset_detail(a):
    """Which sign marked a reset: the land alone over the trended price, the roll far under a price
    since the downturn, or an unpriced transfer (base_year.estimate's order)."""
    s = lien_sales(a)[0]
    land = adapter.number(a.get("Value601Land"))
    if land > base_year.trended(s, CFG.roll_year, config.INFLATION) * (1 + base_year.FIT_TOL):
        return "land over the price"
    if base_year.far_under(s, value_of(a), CFG.roll_year, config.INFLATION):
        return "far under a recent price"
    return "unpriced transfer"


def held_out(houses, inputs):
    """Drop the fitting last sale of houses whose fit base year is recent_sale_from-5 or later."""
    st = Counter()
    for r in houses:
        est = inputs.estimates[r.pid]
        if est.src != "fit" or est.by < CFG.recent_sale_from - 5:
            continue
        a = inputs.rows[r.pid]
        rest = lien_sales(a)[1:]
        again = adapter.estimate(a, rest)
        st["n"] += 1
        st[again.src] += 1
        if again.by == est.by:
            st["exact"] += 1
        if shown(again.by) == shown(est.by):
            st["sameDisplay"] += 1
        elif again.by is not None:
            st["wrongYear"] += 1
    n = st["n"]
    return {"n": n, "exactPct": pct(st["exact"], n), "sameDisplayPct": pct(st["sameDisplay"], n),
            "noYearPct": pct(st["reset"], n), "wrongYearPct": pct(st["wrongYear"], n),
            "asPriorSalePct": pct(st["sale"], n), "asFloorPct": pct(st["floor"], n),
            "fitAgainPct": pct(st["fit"] + st["fit-prior"], n)}


def chance_fit(houses, inputs):
    """Houses whose last sale fits: how often their prior sale (a different, earlier price) fits
    too. A second fit would mean a fit can happen by chance."""
    n = both = 0
    for r in houses:
        if inputs.estimates[r.pid].src != "fit":
            continue
        sales = lien_sales(inputs.rows[r.pid])
        if len(sales) < 2:
            continue
        n += 1
        both += base_year.fits(sales[1], value_of(inputs.rows[r.pid]), CFG.roll_year, config.INFLATION)
    return {"withPrior": n, "priorAlsoFits": both, "pct": pct(both, n)}


def assessed_level(records, inputs):
    """Each comparable house's assessed value over its market estimate (the stage's comps), by
    how its base year was estimated: floored houses against fit houses of known year."""
    houses = [parcel_records.from_record(r, CFG) for r in records if parcel_records.is_comparable_house(r)]
    est = parcel_records.MarketEstimator(houses, CFG)
    ratios = {"floor": [], "fit<=1992": [], "fit1993-2009": [], "fit2010-19": [], "fit2020+": []}
    floor_docs = []  # (a document recorded after 1988, ratio) per floored house
    for p in houses:
        est.apply(p)
        mkt = p.props.get("mkt")
        if not mkt:
            continue
        e = inputs.estimates[p.pid]
        ratio = p.assessed / mkt
        if e.src == "floor":
            ratios["floor"].append(ratio)
            doc = adapter.building(inputs.rows[p.pid]).doc
            floor_docs.append((doc is not None and doc.year > base_year.FLOOR, ratio))
        elif e.src == "fit":
            key = ("fit<=1992" if e.by <= 1992 else "fit1993-2009" if e.by <= 2009 else
                   "fit2010-19" if e.by <= 2019 else "fit2020+")
            ratios[key].append(ratio)
    out = {k: {"n": len(v), "deciles": deciles(v)} for k, v in ratios.items()}
    old_hi = statistics.quantiles(ratios["fit<=1992"], n=10)[8]   # 90th percentile of long-held
    recent_lo = statistics.quantiles(ratios["fit2020+"], n=10)[0]  # 10th percentile of recent buyers
    floor = ratios["floor"]
    out["floorLikeLongHeldPct"] = pct(sum(r <= old_hi for r in floor), len(floor))
    out["floorLikeRecentPct"] = pct(sum(r >= recent_lo for r in floor), len(floor))
    out["floorLikeRecent"] = sum(r >= recent_lo for r in floor)
    # Of those, how many have a document recorded since 1988: a transfer with no price could have
    # revalued them (the rest have no document on record since then to explain a recent value).
    out["floorLikeRecentWithLaterDoc"] = sum(p for p, r in floor_docs if r >= recent_lo)
    out["floorWithLaterDocPct"] = pct(sum(p for p, _ in floor_docs), len(floor_docs))
    out["cuts"] = {"longHeldP90": round(old_hi, 3), "recentP10": round(recent_lo, 3)}
    return out


def non_market_ratios(records):
    """Each recent sale's $/sq ft over the median of its COMPS_K nearest other recent sales: the
    histogram behind CFG.non_market_share (as counties/sf/validate.py)."""
    houses = [parcel_records.from_record(r, CFG) for r in records if parcel_records.is_comparable_house(r)]
    candidates = [p for p in houses if p.sale_ppsf is not None and p.center]
    est = parcel_records.MarketEstimator([], CFG)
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
            "below": sum(r < CFG.non_market_share for r in ratios), "share": CFG.non_market_share,
            "histogram": bins, "trough": trough["from"]}


def pid_scan(rows, seed):
    """Search every file under data/build/son/ for 1,000 random APNs in each spelling the layer has
    ("001-011-004", "001011004", the assessment "001011004000") as whole tokens. A hit that is a bare
    JSON number is a coincidence (a value that happens to equal the digits), counted apart."""
    sample = random.Random(seed).sample(sorted(rows), 1000)
    forms = set()
    for apn in sample:
        digits = apn.replace("-", "")
        forms |= {apn, digits, (rows[apn].get("Asmt") or "").strip()}
    forms.discard("")
    token = re.compile(r"(?<![0-9A-Za-z.\-])[0-9]{3}-?[0-9]{3}-?[0-9]{3}(?:[0-9]{3})?(?![0-9A-Za-z\-])")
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


def bucket_of(by):
    return next(label for label, lo, hi in CFG.buckets if lo <= by <= hi)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=20261204)
    args = ap.parse_args(argv)
    region = json.loads((OUT / "region.json").read_text())

    inputs = adapter.Inputs()
    records = list(inputs.records())
    rows = inputs.rows
    with_shape = {pid for pid, _ in inputs.shapes()}
    houses = [r for r in records if parcel_records.is_comparable_house(r) and r.pid in with_shape]
    valued = [r for r in records if r.land > 0]
    est = inputs.estimates

    # ---------- base year ----------
    src_all = Counter(est[r.pid].src for r in valued)
    src_houses = Counter(est[r.pid].src for r in houses)
    sold = [r for r in houses if lien_sales(rows[r.pid])]
    fit = sum(est[r.pid].src in ("fit", "fit-prior") for r in sold)
    fit_by_year = {}
    for r in sold:
        y = base_year.sale_base_year(lien_sales(rows[r.pid])[0].on)
        c = fit_by_year.setdefault(y, Counter())
        c["n"] += 1
        c["fit"] += est[r.pid].src in ("fit", "fit-prior")
    detail = Counter(sale_detail(rows[r.pid], est[r.pid]) for r in houses if est[r.pid].src == "sale")
    resets = Counter(reset_detail(rows[r.pid]) for r in houses if est[r.pid].src == "reset")
    dated = [r for r in houses if r.base_year is not None]

    # ---------- outputs ----------
    tiles = list(read_ndjson(OUT / "parcels.ndjson"))
    house_props = [f["properties"] for f in tiles if f["properties"]["kind"] == "h"]
    cells, pre_by_tier = Counter(), {}
    for f in read_ndjson(OUT / "cells.ndjson"):
        z = f["tippecanoe"]["minzoom"]
        cells[z] += 1
        pre_by_tier.setdefault(z, []).append(f["properties"].get("pre"))
    blocks = {}
    for path in (OUT / "blocks").glob("*.json"):
        blocks.update(json.loads(path.read_text()))
    tracts_path = OUT / "tracts.geojson"
    tracts = json.loads(tracts_path.read_text())["features"] if tracts_path.exists() else None

    taxable = [r for r in records if r.taxable and r.roll_year == CFG.roll_year]
    secured_net = sum(r.net_taxable for r in taxable)
    hox = sum(adapter.number(rows[r.pid].get("Value601ExemptionHomeowner")) for r in records)
    table = rates.load(ROOT / config.RATES_FILE, config.RATES_TAX_YEAR)

    report = {
        "build": json.loads((OUT / "build.json").read_text())["id"],
        "source": {"manifest": json.loads((ROOT / config.PARCELS_DIR / "manifest.json").read_text())
                   ["fetched_finished"], "layer": config.PARCELS_URL},
        "rows": {"records": len(records),
                 "noValuesExempt": sum(not rows[r.pid].get("Value601RollYear") for r in records)},
        "parcels": {"withShape": len(with_shape), "drawn": region["parcels"],
                    "stacked": len(with_shape) - region["parcels"],
                    "outsideAreas": len(with_shape) - sum(region["areas"].values())},
        "byKind": {k: v["count"] for k, v in region["byKind"].items()},
        "byUseGroup": dict(Counter(r.use_group for r in records).most_common()),
        "houseCodes": dict(Counter(rows[r.pid]["UseCode"] for r in houses).most_common()),
        "houses": len(houses),
        "houseUse": sum(r.house_use for r in records),
        "baseYear": {
            "valued": len(valued),
            "sources": dict(src_all.most_common()),
            "houseSources": dict(src_houses.most_common()),
            "houseSourcePct": {k: pct(v, len(houses)) for k, v in src_houses.most_common()},
            "floorPct": pct(sum(r.base_year == base_year.FLOOR for r in valued), len(valued)),
            "houseBuckets": {k: pct(sum(bucket_of(r.base_year) == k for r in dated), len(dated))
                             for k, _, _ in CFG.buckets},
            "housesNoYear": len(houses) - len(dated),
            "fit": {"soldHouses": len(sold), "fit": fit, "fitPct": pct(fit, len(sold)),
                    "byBaseYear": {str(y): pct(c["fit"], c["n"]) for y, c in sorted(fit_by_year.items())
                                   if c["n"] >= 50}},
            "chanceFit": chance_fit(houses, inputs),
            "saleNotFit": dict(detail.most_common()),
            "reset": dict(resets.most_common()),
            "heldOut": held_out(houses, inputs),
            "floor": assessed_level(records, inputs),
        },
        "recentSales": {"candidates": sum(r.base_year is not None and r.base_year >= CFG.recent_sale_from
                                          and r.market_reset for r in houses),
                        "comps": region["comps"], "nonMarket": region["quality"]["nonMarket"]},
        "nonMarket": non_market_ratios(records),
        "zip": {"housesPct": pct(sum(r.zip5 is not None for r in houses), len(houses)),
                "allPct": pct(sum(r.zip5 is not None for r in records), len(records))},
        "rates": {"areas": len(table), "fiscalYear": config.RATES_FISCAL_YEAR,
                  "missing": inputs.missing_rate,
                  "housePctRate": deciles(round(100 * r.rate, 4) for r in houses), "source": config.RATES_URL},
        "levy": {"securedNet": secured_net, "published": PUBLISHED["securedLocalNet"],
                 "diffPct": round(100 * (secured_net - PUBLISHED["securedLocalNet"]) / PUBLISHED["securedLocalNet"], 2),
                 "hox": hox, "publishedHox": PUBLISHED["securedHox"],
                 "hoxDiffPct": round(100 * (hox - PUBLISHED["securedHox"]) / PUBLISHED["securedHox"], 2),
                 "taxableRecords": len(taxable), "publishedParcels": PUBLISHED["securedParcels"],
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
    report["pidScan"] = pid_scan(rows, args.seed)

    lo, tol = TARGETS["houses"]
    by = report["baseYear"]
    checks = {
        "houses": abs(report["houses"] - lo) <= lo * tol,
        "fitPct": by["fit"]["fitPct"] >= TARGETS["fitPct"],
        "chanceFit": by["chanceFit"]["pct"] <= TARGETS["chanceFitPct"],
        "zipPct": report["zip"]["housesPct"] >= TARGETS["zipPct"],
        "levyPct": abs(report["levy"]["diffPct"]) <= TARGETS["levyPct"],
        "ratesComplete": inputs.missing_rate == 0,
        "pidScanClean": not report["pidScan"]["hits"],
    }
    report["checks"] = checks
    (OUT / "validation.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
    print(json.dumps({k: report[k] for k in ("houses", "checks")}, indent=1))
    print(f"wrote {(OUT / 'validation.json').relative_to(ROOT)}", file=sys.stderr)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
