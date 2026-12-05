"""Check San Bernardino County's stage (data/build/sb/) against its sources, measure what its base
years and estimates rest on, and write the figures the site and method page quote to
data/build/sb/validation.json.

Run after `python3 -I pipeline/build.py --county sb` (and `census.py --county sb` for the tract
deciles):
    python3 -I pipeline/counties/sb/validate.py [--seed N]

Exit 1 when a check fails (the report still lists every figure).

What it measures:
  tax         the rate year against the roll's, the land-only levy, and the tax rate areas new on the
              roll with the area whose rate they take (sources.Rates.stand_ins);
  exemptions  parcels with nothing left to tax, and houses taxed on what a partial exemption leaves
              (a disabled veteran's): the shared stage counts them as houses with their real tax;
  baseYear    each house's year by base_year.py's case: priced (a round price, read in the roll-year
              convention), value (no price fits: new construction, a partial reassessment), pending,
              excluded and unsettled; how many priced values moved to the next year (July to
              December); how far excluded transfers moved back; houses whose improvements have their
              own base year (built after the lot's);
  estimate    leave-one-out: each recent sale at market against the median of its nearest other
              sales (what the map estimates for a house that did not sell), by how many sales priced it;
  tour        each tour stop's block, house by house, as the stage drew it.
"""
import argparse
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "pipeline"))
import config as pipeline_config  # noqa: E402
import parcels as parcel_records  # noqa: E402
import stage  # noqa: E402
from validation import deciles, non_market_ratios, pct, pid_scan, read_ndjson  # noqa: E402
from counties.sb import adapter, base_year, config  # noqa: E402

CFG = config.COUNTY
OUT = stage.stage_dir(CFG.id)
TOUR = ROOT / "site" / "content" / CFG.id / "tour.json"

# The San Bernardino roll's parcel number: book, page, line (the 9-digit APN), parcel type, sequence.
SCAN_SHAPE = CFG.pid_shape


def spellings(pid):
    """A roll parcel as 13 digits, as the 9-digit APN, and hyphenated (BBBB-PPP-LL, BBBB-PPP-LL-T-SSS)."""
    b, p, ln, t, s = pid[:4], pid[4:7], pid[7:9], pid[9], pid[10:]
    return pid, pid[:9], f"{b}-{p}-{ln}", f"{b}-{p}-{ln}-{t}-{s}"


def tra_text(tra):
    """The roll's 7-digit tax rate area as the rate book writes it: "0004093" -> "004-093"."""
    return f"{tra[1:4]}-{tra[4:]}"


def decade(year):
    return f"{year // 10 * 10}s"


def base_years(houses, years):
    """The houses' base years by base_year.py's case (module docstring "baseYear"); `years` is
    adapter.Inputs.years."""
    year = {r.pid: years[r.pid] for r in houses}
    roll_calendar = lambda r: year[r.pid].dated
    cases = Counter(y.how for y in year.values())
    recent = Counter(y.how for y in year.values() if y.year and y.year >= CFG.recent_sale_from)
    priced = [r for r in houses if year[r.pid].how == "priced"]
    # A priced year after the roll's calendar year (VAL BASE YR - lag) moved to the next: July to December.
    moved = Counter(decade(r.base_year) for r in priced if r.base_year and r.base_year > roll_calendar(r))
    by_decade = Counter(decade(r.base_year) for r in priced if r.base_year)
    every = Counter(decade(r.base_year) for r in houses if r.base_year)
    excluded = [r for r in houses if year[r.pid].how == "excluded"]
    back = [roll_calendar(r) - r.base_year for r in excluded if roll_calendar(r)]
    own = [r for r in houses if r.imp_base_year is not None]
    return {
        "cases": dict(cases.most_common()),
        "recentCases": dict(recent.most_common()),
        "pricedPctByDecade": {d: pct(by_decade[d], every[d]) for d in sorted(every)},
        "nextYearPctOfPricedByDecade": {d: pct(moved[d], by_decade[d]) for d in sorted(by_decade)},
        "nextYearPctOfPriced": pct(sum(moved.values()), len(priced)),
        "excluded": {"houses": len(excluded), "yearsBackMedian": statistics.median(back) if back else None,
                     "fromYear": dict(sorted(Counter(roll_calendar(r) for r in excluded).items())),
                     "toDecade": dict(sorted(Counter(decade(r.base_year) for r in excluded).items()))},
        "floorPct": pct(sum(r.base_year == CFG.year_floor for r in houses), len(houses)),
        "noYear": sum(r.base_year is None for r in houses),
        "ownImprovementYear": {
            "houses": len(own),
            "shownAsBuilt": sum(parcel_records.shown_year(r) == r.imp_base_year for r in own),
            "yearsAfterLand": dict(sorted(Counter(min(r.imp_base_year - r.base_year, 10) for r in own).items())),
        },
    }


def estimate_error(houses):
    """Leave-one-out (module docstring "estimate"): |sale / neighbors' median - 1| in percent,
    median and 90th percentile, for all sales and by how many neighbors priced them."""
    plist = [parcel_records.from_record(r, CFG) for r in houses]
    est = parcel_records.MarketEstimator(plist, CFG)
    kept = [p for p in plist if p.sale_ppsf is not None and p.center]
    groups = {"all": [], "15": [], "5-14": []}
    for p in kept:
        near = est._nearest(est.grid, p.center, skip=p)
        if len(near) < pipeline_config.COMPS_MIN:
            continue
        err = 100 * abs(p.sale_ppsf / statistics.median(q.sale_ppsf for q in near) - 1)
        groups["all"].append(err)
        groups["15" if len(near) >= pipeline_config.COMPS_K else "5-14"].append(err)
    out = {}
    for k, v in groups.items():
        v.sort()
        out[k] = {"n": len(v), "medianPct": round(statistics.median(v), 1) if v else None,
                  "p90Pct": round(v[int(0.9 * (len(v) - 1))], 1) if v else None}
    return out


def tour():
    """Each stop's block as drawn: its houses' shown year, tax, size and share."""
    out = []
    for stop in json.loads(TOUR.read_text())["stops"]:
        key = stop["block"]
        path = OUT / "blocks" / f"{key.rsplit('-', 1)[1]}.json"
        block = json.loads(path.read_text()).get(key) if path.exists() else None
        out.append({"block": key, "line": stop["line"], "found": block is not None,
                    "houses": [{k: h.get(k) for k in ("by", "tax", "sqft", "tpsf", "share")}
                               for h in (block or {}).get("houses", [])]})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=20261204)
    args = ap.parse_args(argv)
    region = json.loads((OUT / "region.json").read_text())

    inputs = adapter.Inputs()
    records = list(inputs.records())
    houses = [r for r in records if parcel_records.is_comparable_house(r)]

    tiles = list(read_ndjson(OUT / "parcels.ndjson"))
    props = [f["properties"] for f in tiles]
    house_props = [p for p in props if p["kind"] == "h"]
    cells, pre_by_tier = Counter(), {}
    for f in read_ndjson(OUT / "cells.ndjson"):
        z = f["tippecanoe"]["minzoom"]
        cells[z] += 1
        pre_by_tier.setdefault(z, []).append(f["properties"].get("pre"))
    tracts_path = OUT / "tracts.geojson"
    tracts = json.loads(tracts_path.read_text())["features"] if tracts_path.exists() else None

    new_houses = Counter(inputs.new_area[r.pid] for r in houses if r.pid in inputs.new_area)
    new_areas = [{"tra": tra_text(t), "rows": n, "houses": new_houses[t], "standIn": tra_text(inputs.stand_in[t]),
                  "ratePct": inputs.rates.total[inputs.stand_in[t]]}
                 for t, n in inputs.stand_in_rates.most_common()]
    land_only = set(inputs.rates.land_only)
    taxable = [r for r in records if r.taxable]
    hox_by_year = {str(y): pct(sum(bool(r.hox) for r in houses if r.base_year == y),
                               sum(r.base_year == y for r in houses))
                   for y in (CFG.year_floor, CFG.roll_year - 1, CFG.roll_year)}
    shares = [p["share"] for p in house_props if p.get("share") is not None]

    report = {
        "build": json.loads((OUT / "build.json").read_text())["id"],
        "credit": "San Bernardino County Assessor-Recorder-County Clerk; San Bernardino County GIS; "
                  "Auditor-Controller/Treasurer/Tax Collector",
        "rows": len(records),
        "parcels": {"drawn": region["parcels"], "noCenter": sum(r.center is None for r in records),
                    "withArea": sum(region["areas"].values())},
        "byKind": {k: v["count"] for k, v in region["byKind"].items()},
        "byUseGroup": dict(Counter(r.use_group for r in records).most_common()),
        "houses": len(houses),          # comparable houses on the roll, drawn or not (a non-parcel row has no shape)
        "housesDrawn": region["byKind"]["h"]["count"],
        "houseUse": sum(r.house_use for r in records),
        "houseCodes": sorted(config.HOUSE_CODES),
        "tax": {
            "rollYear": CFG.roll_year, "ratesFiscalYear": config.FISCAL_YEAR, "ratesRollYear": config.RATES_ROLL_YEAR,
            "rateSource": config.RATES_URL,
            "landOnlyAreas": len(land_only),
            "landOnlyHouses": sum(inputs.tra[r.pid] in land_only for r in houses),
            "newAreas": new_areas,
            "newAreaRows": sum(inputs.stand_in_rates.values()),
            "houseRateDeciles": deciles(round(100 * r.rate, 4) for r in houses),
            "netTaxable": sum(r.net_taxable for r in taxable),
            "tax": sum(round(r.net_taxable * r.rate) for r in taxable),
            "homeownersExemption": 7000,
        },
        "exemptions": {
            "exempt": sum(p.get("ex") is True for p in props),
            "mayBeExempt": sum(p.get("ex") == parcel_records.MAY_BE_EXEMPT for p in props),
            "partlyExemptHouses": sum(r.re_exempt for r in houses),
            "partlyExemptHouseUse": sum(r.re_exempt and r.house_use and r.net_taxable > 0 for r in records),
            "hoxPctByYear": hox_by_year,
            "hoxHouses": sum(bool(r.hox) for r in houses),
        },
        "baseYear": base_years(houses, inputs.years),
        "recentSales": {"comps": region["comps"], "nonMarket": region["quality"]["nonMarket"],
                        "fewComps": region["quality"]["fewComps"], "noComps": region["quality"]["comps"],
                        "byYear": dict(sorted(Counter(r.base_year for r in houses if r.market_reset
                                                      and r.base_year >= CFG.recent_sale_from).items()))},
        "nonMarket": non_market_ratios(records, CFG),
        "estimate": estimate_error(houses),
        "zip": {"housesPct": pct(sum(r.zip5 is not None for r in houses), len(houses)),
                "allPct": pct(sum(r.zip5 is not None for r in records), len(records))},
        "totals": region["totals"],
        "breakdown": region["breakdown"],
        "billByYear": region["billByYear"],
        "premium": region["premium"],
        "shareMedian": statistics.median(shares) if shares else None,
        "deciles": {
            "houseGap": deciles(p.get("gap") for p in house_props),
            "houseShare": deciles(shares),
            "houseTpsf": deciles(p.get("tpsf") for p in house_props),
            "housesByYear": deciles(p.get("by") for p in house_props),
            "cellPre": {str(z): deciles(v) for z, v in sorted(pre_by_tier.items())},
            "tractIncome": deciles(f["properties"].get("income") for f in tracts) if tracts else None,
            "tractSenior65Pct": deciles(f["properties"].get("senior65Pct") for f in tracts) if tracts else None,
        },
        "cells": {str(z): n for z, n in sorted(cells.items())},
        "tour": tour(),
    }
    report["pidScan"] = pid_scan(OUT, ROOT, inputs.parcel_pids, args.seed, spellings, SCAN_SHAPE)
    checks = {
        "pidScanClean": not report["pidScan"]["hits"],
        "tourBlocks": all(s["found"] for s in report["tour"]),
        "standIns": all(t in inputs.stand_in for t in inputs.stand_in_rates),
        "nonMarketTrough": report["nonMarket"]["trough"] == CFG.non_market_share,
        "conventionSplit": 25 <= (report["baseYear"]["nextYearPctOfPriced"] or 0) <= 75,
        "housesDrawn": region["byKind"]["h"]["count"] >= 0.99 * len(houses),
    }
    report["checks"] = checks
    (OUT / "validation.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
    print(json.dumps({k: report[k] for k in ("houses", "checks")}, indent=1))
    print(f"wrote {(OUT / 'validation.json').relative_to(ROOT)}", file=sys.stderr)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
