"""Check San Joaquin's stage (data/build/sj/) against its sources and the older copies of the layer,
and write the figures the site and method page quote to data/build/sj/validation.json.

Run after `python3 -I pipeline/build.py --county sj` and `python3 -I pipeline/census.py --county sj`:
    python3 -I pipeline/counties/sj/validate.py [--seed N]

The base year has no date to check against. Its ground truth is the two older copies of the layer's
values (config.HISTORY): a parcel whose 2021 (or 2022) values floor-trend exactly to its 2026 values
had no new base since that copy was taken (so its base year is that year or earlier); one whose land
value left the trend was revalued since (its base year is that year or later). Exit 1 when a target
is missed (the report still lists every figure), so a miss is reported with its numbers rather than
tuned around.
"""
import argparse
import json
import math
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "pipeline"))
import boe  # noqa: E402
import parcels as parcel_records  # noqa: E402
import stage  # noqa: E402
from validation import deciles, non_market_ratios, pct, pid_scan, read_ndjson  # noqa: E402
from counties.sj import adapter, base_year, config, sources  # noqa: E402

CFG = config.COUNTY
OUT = stage.stage_dir(CFG.id)

# The Auditor-Controller's 2026-27 Certified Values by Tax Base (printed 2026-09-16), tax code 00001
# PROP 13 MANDATE, value base 7 (net of all exemptions), secured: 250,518 parcels, local
# $123,089,829,365, homeowner's exemptions $595,144,097. https://www.sjgov.org/docs/default-source/
# auditor-controller-documents/property-tax/assessed-values-and-tax-rates/2026-2027/
# 2026-27-auditor-certified-values-by-tax-base.pdf
CERTIFIED = {"parcels": 250_518, "localNet": 123_089_829_365, "hox": 595_144_097}

TARGETS = {
    "houses": (175_947, 0.01),   # comparable houses, +-1% (the stage on 2026-12-04)
    "trendRulePct": 99.0,        # unchanged 2021 values that floor-trend exactly to 2026, minimum
    "recentPrecisionPct": 95.0,  # base years >= the copy's year that are right, minimum
    "recentRecallPct": 75.0,     # parcels revalued since the copy (not now under Prop 8) dated >= its
                                 # year, minimum
    "zipPct": 99.0,              # comparable houses with a ZIP, minimum
    "hoxPct": 3.0,               # E01 x $7,000 within 3% of the certified HOX
    "stepRulePct": 1.0,          # land values a roll step from base_year.RULE_FROM on can't produce,
                                 # maximum; the step before RULE_FROM must miss at least this many
                                 # (chance is 1.5-2.0% a step), or the rule starts earlier
    "indexNullRatio": 20,        # each shown year FLOOR+1..LAST: matches at least this many times
                                 # the null's
}
NULL_OFFSET = 37  # index_null's target: $37 past a multiple of $100
# A clear upward reset (history_check): a land value more than 5% above its trend and a total at
# least 1.1 times its trended total. Lot splits, line adjustments and corrections fall short of it.
RESET_LAND, RESET_TOTAL = 1.05, 1.1


def chain(value, year):
    """value on roll `year` floor-trended to roll base_year.LAST."""
    for roll in range(year + 1, base_year.LAST + 1):
        value = math.floor(value * boe.FACTORS[roll])
    return value


def history_check(year, folder, rows, estimates, house_pids):
    """The trend rule and the base-year estimate against one older copy (module docstring)."""
    old = sources.load_history(ROOT / folder, year)
    rule, truth, reset = Counter(), Counter(), Counter()
    for apn, (land, imp, tax, use) in old.items():
        row = rows.get(apn)
        if not row or not land or not imp or tax != "000":
            continue
        land2, imp2 = adapter.number(row["LAND_VALUE"]), adapter.number(row["STRUCTURE_VALUE"])
        same_land, same_imp = land2 == chain(land, year), imp2 == chain(imp, year)
        growth = boe.growth(year + 1, base_year.LAST)
        if abs(land2 - land * growth) <= max(3, 2e-4 * land):  # on its trend: does the rule reproduce it?
            rule["n"] += 1
            rule["exact"] += same_land
        if apn not in house_pids:
            continue
        est = estimates[apn]
        state = "same" if same_land and same_imp else ("revalued" if not same_land else "improved")
        if est.src in ("prop8", "floor"):
            outcome = est.src
        else:
            outcome = est.src + (">" if est.by > year else "=" if est.by == year else "<")
        truth[(state, outcome)] += 1
        trend_land, trend_imp = chain(land, year), chain(imp, year)
        if (state == "revalued" and outcome != "prop8" and land2 > RESET_LAND * trend_land
                and land2 + imp2 >= RESET_TOTAL * (trend_land + trend_imp)):
            reset[outcome] += 1
    t = {f"{s}|{o}": n for (s, o), n in sorted(truth.items())}

    def count(state=None, outcomes=()):
        return sum(n for (s, o), n in truth.items() if (state is None or s == state) and o in outcomes)
    later = ("exact>", "index>")          # dated after the copy: a claim that it was revalued since
    since = later + ("exact=", "index=")  # the copy's own year holds values posted by its date too
    outcomes = {o for _, o in truth}
    earlier = {o for o in outcomes if o == "floor" or o.endswith("<")}  # a year before the copy's
    revalued, same = count("revalued", outcomes - {"prop8"}), count("same", outcomes)
    resets = sum(reset.values())
    return {
        "rows": len(old),
        "trendRule": {**rule, "exactPct": pct(rule["exact"], rule["n"])},
        "houses": sum(truth.values()),
        "truth": t,
        "recentPrecisionPct": pct(count("revalued", later), count(None, later)),
        "recentRecallPct": pct(count("revalued", since), revalued),
        "revaluedReadsFloorPct": pct(count("revalued", ("floor",)), revalued),
        "revaluedReadsEarlierPct": pct(count("revalued", earlier), revalued),
        # The same among clear upward resets (RESET_LAND, RESET_TOTAL): misses, not lot splits.
        "clearReset": {"houses": resets, "readsFloorPct": pct(reset["floor"], resets),
                       "readsEarlierPct": pct(sum(reset[o] for o in earlier), resets)},
        # Houses dated to the copy's own year that already had that value on the copy's roll (lien
        # date 1 January): a sale from July to December of the year before, which the base-year
        # convention (boe.base_year_of) counts toward the copy's year. A reported figure, no target.
        "copyYearOnRollPct": pct(count("same", ("exact=",)) + count("improved", ("exact=",)),
                                 count(None, ("exact=",))),
        "revaluedNowProp8": count("revalued", ("prop8",)),  # no year by design: left out above
        "sameDatedLaterPct": pct(count("same", later + ("built>",)), same),
    }


def step_rule(rows):
    """Per roll step 2011-2026, the percent of single family dwellings' land values (taxability 000)
    that no whole-dollar value on the roll before floor-trends to, walking back from 2026 until the
    first such step: where base_year's exact walk holds (RULE_FROM on) and where it doesn't."""
    reach, miss = Counter(), Counter()
    for row in rows.values():
        if (row["USECODE"] or "").strip() not in config.HOUSE_CODES:
            continue
        if (row["MPTS_TAXABILITY_CODE"] or "").strip() != "000":
            continue
        land = adapter.number(row["LAND_VALUE"])
        for roll in range(base_year.LAST, 2010, -1):
            reach[roll] += 1
            span = base_year.back(land, roll - 1, roll) if land else None
            if span is None:
                miss[roll] += bool(land)
                break
            land = span[0]
    return {str(r): {"n": reach[r], "missPct": pct(miss[r], reach[r])} for r in range(base_year.LAST, 2010, -1)}


def index_null(houses):
    """Per base year FIRST..LAST: comparable houses (not under Prop 8) the walk dates there, against
    those the same walk dates there aiming NULL_OFFSET past the round hundreds (coincidences), with
    the walk reaching back past INDEX_FROM to show where the county's index stops fitting."""
    real, null = Counter(), Counter()
    for r in houses:
        if r.base_year is None:  # Prop 8
            continue
        real[base_year.match_year(r.land, r.imp, first=base_year.FIRST)] += 1
        null[base_year.match_year(r.land, r.imp, offset=NULL_OFFSET, first=base_year.FIRST)] += 1
    return {str(y): {"n": real[y], "null": null[y]} for y in range(base_year.FIRST, base_year.LAST + 1)}


def estimate_check(records, estimates):
    """The market estimate against the two prices the roll gives. Comps: each recent sale priced
    from its other neighbours (leave one out). Prop 8 houses: the Assessor holds them at market
    value, so their assessed value is a price the estimate never sees. Both: the percent within 20%,
    the median and the total (sum of estimates over sum of assessed values); Prop 8 also by size
    against the comps' median size, and its gap as a percent of its tax."""
    houses = [parcel_records.from_record(r, CFG) for r in records if parcel_records.is_comparable_house(r)]
    market = parcel_records.MarketEstimator(houses, CFG)

    def summary(pairs):  # (estimate, assessed)
        ratios = [e / a for e, a in pairs]
        return {"n": len(pairs), "within20Pct": pct(sum(abs(x - 1) <= 0.2 for x in ratios), len(ratios)),
                "median": round(statistics.median(ratios), 3) if ratios else None,
                "total": round(sum(e for e, _ in pairs) / sum(a for _, a in pairs), 4) if pairs else None}

    loo = []
    for p in houses:
        if p.sale_ppsf is None or not p.center:
            continue
        r = market.ratio(market.grid, p)
        if r:
            loo.append((p.assessed / r, p.assessed))
    prop8, by_size, tax, gap = [], {}, 0, 0
    sizes = ((0, 0.75, "<0.75"), (0.75, 1.33, "0.75-1.33"), (1.33, 2, "1.33-2"), (2, math.inf, ">=2"))
    for p in houses:
        if estimates[p.pid].src != "prop8" or p.sale_ppsf is not None:
            continue
        market.apply(p)
        if "mkt" not in p.props or p.comp_sqft is None or p.assessed <= 0:
            continue
        pair = (p.props["mkt"], p.assessed)
        prop8.append(pair)
        times = p.props["sqft"] / p.comp_sqft
        by_size.setdefault(next(label for lo, hi, label in sizes if lo <= times < hi), []).append(pair)
        tax += p.props["tax"]
        gap += p.props["gap"]
    return {"comps": summary(loo), "prop8": summary(prop8),
            "prop8BySize": {label: summary(by_size.get(label, [])) for *_, label in sizes},
            "prop8GapPctOfTax": pct(gap, tax)}


def copy_facts(inputs, records, houses, house_props):
    """Figures the method page's San Joaquin text cites."""
    rows, est = inputs.rows, inputs.estimates
    exempt_codes = Counter((rows[r.pid]["EXEMPCODE"] or "").strip() for r in records
                           if (rows[r.pid]["USECODE"] or "").strip() in config.HOUSE_CODES and r.exempt_unknown)
    hox_by_year = {}
    for p in house_props:
        if p.get("by") is not None:
            hox_by_year.setdefault(p["by"], []).append(bool(p.get("hox")))
    prop8_built = Counter(r.yb for r in houses if est[r.pid].src == "prop8" and r.yb and r.yb > base_year.FLOOR)
    rates = [r.rate for r in records if r.rate > 0]
    shares = [p["share"] for p in house_props if p.get("share") is not None]
    return {
        "houseCodes": sorted(config.HOUSE_CODES),
        "landFreeHouseRows": sum((rows[r.pid]["USECODE"] or "").strip() in config.HOUSE_CODES
                                 and r.land == 0 and r.imp > 0 for r in records),
        "houseCodeExemptUnknownByCode": dict(exempt_codes.most_common()),
        "hoxAmount": config.HOX_AMOUNT,
        "rates": {"areasInBook": len(inputs.rates), "minPct": round(100 * min(rates), 4),
                  "maxPct": round(100 * max(rates), 4), "fiscalYear": config.RATES_FISCAL_YEAR},
        "houseShareMedian": statistics.median(shares) if shares else None,
        "hoxPctByShownYear": {str(y): {"n": len(v), "hoxPct": pct(sum(v), len(v))}
                              for y, v in sorted(hox_by_year.items())},
        "prop8Houses": sum(est[r.pid].src == "prop8" for r in houses),
        "prop8HousesBuiltAfterFloor": {str(y): prop8_built[y] for y in sorted(prop8_built)},
        "recentSaleFrom": CFG.recent_sale_from,
        "nonMarketShare": CFG.non_market_share,
    }


SCAN_SHAPE = r"[0-9]{3}-?[0-9]{3}-?[0-9]{2,3}"


def spellings(apn):
    """An APN as 8 digits and as 3-3-2 with dashes."""
    return apn, f"{apn[:3]}-{apn[3:6]}-{apn[6:]}"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=20261204)
    args = ap.parse_args(argv)
    region = json.loads((OUT / "region.json").read_text())

    inputs = adapter.Inputs()
    records = list(inputs.records())
    est = inputs.estimates
    houses = [r for r in records if parcel_records.is_comparable_house(r)]
    house_pids = {r.pid for r in houses}

    # ---------- base year ----------
    src_all = Counter(e.src for e in est.values())
    src_houses = Counter(est[r.pid].src for r in houses)
    shown = Counter(r.base_year for r in houses)
    bucket = Counter(next((label for label, lo, hi in CFG.buckets if lo <= (r.base_year or -1) <= hi), "none")
                     for r in houses)
    dropped = 0
    for r in houses:  # matches dropped as before the year built
        if est[r.pid].src in ("built", "floor") and r.yb:
            y = base_year.match_year(r.land, r.imp)
            dropped += y is not None and y < r.yb - 1
    history = {str(year): history_check(year, folder, inputs.rows, est, house_pids)
               for year, (_, folder) in sorted(config.HISTORY.items())}

    # ---------- outputs ----------
    tiles = list(read_ndjson(OUT / "parcels.ndjson"))
    house_props = [f["properties"] for f in tiles if f["properties"]["kind"] == "h"]
    share_by_year = {}
    for p in house_props:
        if p.get("share") is not None and p.get("by") is not None:
            share_by_year.setdefault(p["by"], []).append(p["share"])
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

    rows = inputs.rows
    n = adapter.number
    gross = sum(n(r["LAND_VALUE"]) + n(r["STRUCTURE_VALUE"]) + n(r["FIXED_EQUIP_VALUE"]) + n(r["TREE_VINE_VALUE"])
                + n(r["PERS_PROP_VALUE"]) for r in rows.values())
    hox = sum(min(config.HOX_AMOUNT, r.land + r.imp) for r in records if r.hox)
    net = sum(r.net_taxable for r in records if r.taxable and not r.re_exempt)

    report = {
        "build": json.loads((OUT / "build.json").read_text())["id"],
        "rows": len(records),
        "parcels": {"drawn": region["parcels"], "outsideAreas": region["parcels"] - sum(region["areas"].values()),
                    "noZip": sum(r.zip5 is None for r in records), "rateMissing": sum(r.rate <= 0 for r in records)},
        "byKind": {k: v["count"] for k, v in region["byKind"].items()},
        "byUseGroup": dict(Counter(r.use_group for r in records).most_common()),
        "houses": len(houses),
        "houseUse": sum(r.house_use for r in records),
        "houseSqftPct": pct(sum(r.sqft > 400 for r in records if r.house_use), sum(r.house_use for r in records)),
        "baseYear": {
            "sources": dict(src_all.most_common()),
            "houseSources": dict(src_houses.most_common()),
            "houseSourcesPct": {k: pct(v, len(houses)) for k, v in src_houses.most_common()},
            "houseBuckets": {k: pct(bucket[k], len(houses)) for k in [b[0] for b in CFG.buckets] + ["none"]},
            "housesByShownYear": {str(y): shown[y] for y in sorted(shown, key=lambda v: (v is None, v or 0))},
            "droppedBeforeBuilt": dropped,
            "stepRule": step_rule(inputs.rows),
            "indexNull": index_null(houses),
            "history": history,
            # Tax as a percent of the bill at the estimated market value, by base year: the market
            # level a value-fit estimate would read. 2009-13 sits with the 1990s, 2005-08 with today.
            "shareByYear": {str(y): {"n": len(v), "median": statistics.median(v)}
                            for y, v in sorted(share_by_year.items())},
        },
        "recentSales": {"comps": region["comps"], "nonMarket": region["quality"]["nonMarket"]},
        "nonMarket": non_market_ratios(records, CFG),
        "zip": {"housesPct": pct(sum(r.zip5 is not None for r in houses), len(houses)),
                "allPct": pct(sum(r.zip5 is not None for r in records), len(records))},
        "levy": {"layerGross": gross, "layerHox": hox, "certifiedHox": CERTIFIED["hox"],
                 "hoxDiffPct": round(100 * (hox - CERTIFIED["hox"]) / CERTIFIED["hox"], 2),
                 "layerNetNotExempt": net, "certifiedLocalNet": CERTIFIED["localNet"],
                 "netDiffPct": round(100 * (net - CERTIFIED["localNet"]) / CERTIFIED["localNet"], 2),
                 "note": "the layer has no amount for exemptions other than the homeowner's: re_exempt "
                         "parcels are left out of layerNetNotExempt, so it sits below the certified net"},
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
        "cells": {str(z): c for z, c in sorted(cells.items())},
        "blocks": {"faces": len(blocks), "withPremium": sum("premium" in b for b in blocks.values())},
        "premium": region["premium"],
        "estimate": estimate_check(records, est),
        "copy": copy_facts(inputs, records, houses, house_props),
    }
    report["pidScan"] = pid_scan(OUT, ROOT, rows.keys(), args.seed, spellings, SCAN_SHAPE)

    target, tol = TARGETS["houses"]
    h21 = report["baseYear"]["history"]["2021"]
    steps = report["baseYear"]["stepRule"]
    nulls = report["baseYear"]["indexNull"]
    checks = {
        "houses": abs(report["houses"] - target) <= target * tol,
        "trendRule": h21["trendRule"]["exactPct"] >= TARGETS["trendRulePct"],
        "stepRule": (all(steps[str(r)]["missPct"] < TARGETS["stepRulePct"]
                         for r in range(base_year.RULE_FROM, base_year.LAST + 1))
                     and steps[str(base_year.RULE_FROM - 1)]["missPct"] >= TARGETS["stepRulePct"]),
        "indexNull": all(nulls[str(y)]["n"] >= TARGETS["indexNullRatio"] * max(1, nulls[str(y)]["null"])
                         for y in range(base_year.FLOOR + 1, base_year.LAST + 1)),
        "recentPrecision": all(h["recentPrecisionPct"] >= TARGETS["recentPrecisionPct"]
                               for h in report["baseYear"]["history"].values()),
        "recentRecall": all(h["recentRecallPct"] >= TARGETS["recentRecallPct"]
                            for h in report["baseYear"]["history"].values()),
        "zipPct": report["zip"]["housesPct"] >= TARGETS["zipPct"],
        "hox": abs(report["levy"]["hoxDiffPct"]) <= TARGETS["hoxPct"],
        "rates": report["parcels"]["rateMissing"] == 0,
        "pidScanClean": not report["pidScan"]["hits"],
    }
    report["checks"] = checks
    (OUT / "validation.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
    print(json.dumps({k: report[k] for k in ("houses", "checks")}, indent=1))
    print(f"wrote {(OUT / 'validation.json').relative_to(ROOT)}", file=sys.stderr)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
