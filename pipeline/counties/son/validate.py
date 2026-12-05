"""Check Sonoma's stage (data/build/son/) against its sources, measure the base-year estimate, and
write the figures the site and method page quote to data/build/son/validation.json.

Run after `python3 -I pipeline/build.py --county son` and `python3 -I pipeline/census.py --county son`:
    python3 -I pipeline/counties/son/validate.py [--seed N]

The base year (base_year.py) is the year of a priced sale. What can be measured:
  fit        how many houses' roll values a priced sale reproduces to 0.5% (the year is then exact,
             short of a coincidence: `chanceFit` counts how often the OTHER sale on record fits too);
  heldOut    recent sales held out from houses they fit, two ways: "dropped" (as if not on record)
             and "unpriced" (on record with a $0 price, as the layer lists some transfers); what the
             estimate says instead (its exact-year and same-display shares, and how often it shows
             no year rather than a wrong one);
  floor      houses with no transfer since 1988 read "1988 or earlier": how many of them are
             assessed like long-held houses and how many like recent buyers (their assessed $/sq ft
             over the market estimate, against the same ratio for fit houses of known year); how
             many base_year.floor_revalued resets, how many fit houses of known old year the same
             rule would reset (the control), and the "1988 or earlier" bucket's median assessed
             $/sq ft with and without them;
  reset      which sign base_year.py read: an unpriced transfer (with no priced sale, or after the
             last one), the land over the sale's trended price, the roll under 0.6x the price (by
             base year, to and after the 2008-2012 downturn), the roll 1.25x the price or more with
             a later document, or a floor house assessed like a recent buyer;
  saleNotFit why the sales that set a "sale" year don't fit: below the price (a reduction on
             record, or by how far and whether before the downturn's end) or above it
             (construction, or a later document).
It also counts the exemptions (fully exempt, partly exempt houses by code and the tax they pay)
and checks the secured roll against the certified one, county-wide and outside the two school
districts the layer is known to be short in.
Exit 1 when a target is missed (the report still lists every figure).
"""
import argparse
import json
import statistics
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "pipeline"))
import boe  # noqa: E402
import parcels as parcel_records  # noqa: E402
import stage  # noqa: E402
from validation import deciles, non_market_ratios, pct, pid_scan, read_ndjson  # noqa: E402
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

# Most of the layer's shortfall against that total sits in two north-county school districts: the
# secured LOCAL value of a bond each levies across the district (same report; tax code: name,
# parcels, value). The layer has nearly every parcel there but about 29% less value, so a few
# high-value assessments in each have no row in the layer. The levy check also compares the rest
# of the county, where a real drift can't hide inside the districts' gap.
KNOWN_GAPS = {"36310": ("Cloverdale Unified 2010 bond", 4_799, 3_483_453_891),
              "38808": ("Geyserville Unified 2008 bond", 1_482, 1_846_176_431)}

DOWNTURN_END = 2012  # Sonoma's last market decline (2008-2012): splits the below-price sales by era

TARGETS = {
    "houses": (112_000, 0.02),   # comparable houses with a shape, +-2%
    "fitPct": 70.0,              # of houses with a priced sale before the lien date, minimum
    "chanceFitPct": 1.0,         # a second sale that also fits, maximum
    "zipPct": 99.0,              # comparable houses with a ZIP, minimum
    "levyPct": 3.0,              # secured net within 3% of the certified roll
    "levyRestPct": 1.0,          # and within 1% outside KNOWN_GAPS
}


def shown(by):
    """The year as the site words it: the floor and anything before it read the same."""
    return None if by is None else max(by, base_year.FLOOR)


def lien_sales(a):
    """The row's transfers the roll reflects, priced and unpriced, latest first."""
    return base_year.lien(adapter.sales(a), CFG.roll_year)


def priced_sales(a):
    return base_year.priced(lien_sales(a))


def era(sale):
    return "to 2012" if boe.base_year_of(sale.on) <= DOWNTURN_END else "since 2013"


def value_of(a):
    return adapter.number(a.get("Value601Land")) + adapter.improvements(a)


def sale_detail(a, est):
    """Why a "sale" estimate didn't fit: below or above the trended price, and what explains it."""
    s = priced_sales(a)[0]
    ratio = value_of(a) / base_year.trended(s, CFG.roll_year)
    if s.multi:
        return "multi-parcel sale"
    if s.kind != base_year.FULL_VALUE:
        return "less-liens price"
    if ratio < 1:
        if adapter.reduced(a):
            return "below: Prop 8 or calamity on record"
        band = "under 0.6x" if ratio < base_year.FAR_UNDER else "0.6x+"
        return f"below {band}: base year {era(s)}"
    b = adapter.building(a)
    if b.built and b.built >= s.on.year:
        return "above: built after the sale"
    if b.effective and b.effective > s.on.year:
        return "above: renovated after the sale"
    band = "1.25x+" if ratio >= base_year.RESET_RATIO else "under 1.25x"
    later = b.doc is not None and s.on < b.doc < date(CFG.roll_year, 1, 1)
    return f"above {band}: " + ("later document" if later else "no later document")


def reset_detail(a):
    """Which sign marked a reset, in base_year.estimate's order (then adapter.py's second pass)."""
    sales = lien_sales(a)
    if not sales:
        return "floor assessed like a recent buyer"
    with_price = base_year.priced(sales)
    if not with_price:
        return "unpriced transfer, no priced sale"
    s, value = with_price[0], value_of(a)
    trended = base_year.trended(s, CFG.roll_year)
    if base_year.unpriced_after(sales, s) and value > trended * (1 + base_year.FIT_TOL):
        return "unpriced transfer after the sale"
    if adapter.number(a.get("Value601Land")) > trended * (1 + base_year.FIT_TOL):
        return "land over the price"
    if base_year.far_under(s, value, CFG.roll_year, adapter.reduced(a)):
        return f"far under the price: base year {era(s)}"
    return "over 1.25x with a later document"


def held_out(houses, inputs, unpriced):
    """Hold out the fitting last sale of houses whose fit base year is recent_sale_from-5 or later:
    drop it, or (`unpriced`) keep it with a $0 price."""
    st = Counter()
    for r in houses:
        est = inputs.estimates[r.pid]
        if est.src != "fit" or est.by < CFG.recent_sale_from - 5:
            continue
        a = inputs.rows[r.pid]
        sales = lien_sales(a)
        fitted = base_year.priced(sales)[0]
        rest = [s._replace(price=0) if s is fitted else s for s in sales] if unpriced else \
            [s for s in sales if s is not fitted]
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
        sales = priced_sales(inputs.rows[r.pid])
        if len(sales) < 2:
            continue
        n += 1
        both += base_year.fits(sales[1], value_of(inputs.rows[r.pid]), CFG.roll_year)
    return {"withPrior": n, "priorAlsoFits": both, "pct": pct(both, n)}


def assessed_level(houses, inputs):
    """Each comparable house's assessed value over its market estimate (adapter.assessed_levels),
    by how its base year was estimated before the floor pass: floored houses against fit houses of
    known year. Then the floor pass: how many it reset, how many fit houses of known old year the
    same rule would reset (the control), and the "1988 or earlier" bucket's median assessed $/sq ft
    with and without the houses it reset."""
    ratios = {"floor": [], "fit<=1992": [], "fit1993-2009": [], "fit2010-19": [], "fit2020+": []}
    floor_docs = []  # (a document recorded after 1988, ratio) per floored house
    control = Counter()
    floor_ppsf, kept_ppsf = [], []
    for r in houses:
        a = inputs.rows[r.pid]
        first = adapter.estimate(a)  # before the floor pass
        if first.src == "floor":
            ppsf = (r.land + r.imp) / r.sqft
            floor_ppsf.append(ppsf)
            if inputs.estimates[r.pid].src == "floor":
                kept_ppsf.append(ppsf)
        ratio = inputs.levels.get(r.pid)
        if ratio is None:
            continue
        b = adapter.building(a)
        if first.src == "floor":
            ratios["floor"].append(ratio)
            floor_docs.append((b.doc is not None and b.doc.year > base_year.FLOOR, ratio))
        elif first.src == "fit":
            key = ("fit<=1992" if first.by <= 1992 else "fit1993-2009" if first.by <= 2009 else
                   "fit2010-19" if first.by <= 2019 else "fit2020+")
            ratios[key].append(ratio)
            if first.by <= 1992:
                as_floor = base_year.floor_revalued(base_year.Estimate(base_year.FLOOR, "floor"), ratio, b,
                                                    CFG.roll_year)
                control["n"] += 1
                control["reset"] += as_floor
                if first.by <= 1989:
                    control["n88"] += 1
                    control["reset88"] += as_floor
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
    out["cuts"] = {"longHeldP90": round(old_hi, 3), "recentP10": round(recent_lo, 3),
                   "resetAt": base_year.RECENT_LEVEL}
    out["saleAboveFitP95"] = sale_above_fits(houses, inputs)
    out["revalued"] = {
        "houses": len(floor_ppsf) - len(kept_ppsf),
        "records": inputs.floor_revalued,
        # The same rule on fit houses whose known base year is 1992 or earlier (1989 or earlier):
        # how often it would reset a house that was not revalued.
        "controlPct": pct(control["reset"], control["n"]),
        "control1988to89Pct": pct(control["reset88"], control["n88"]),
        "floorMedianPpsf": {"before": round(statistics.median(floor_ppsf), 1),
                            "after": round(statistics.median(kept_ppsf), 1)},
    }
    return out


def sale_above_fits(houses, inputs):
    """"sale" houses assessed above the 95th percentile of fit houses of the same year (5% by
    chance): revalued since their sale without a sign base_year.py can read. No rule tried singles
    them out (a lower RESET_RATIO resets mostly houses at their fit peers' level), so they keep the
    sale's year; this measures how many likely don't."""
    fits = {}
    for r in houses:
        e, level = inputs.estimates[r.pid], inputs.levels.get(r.pid)
        if e.src == "fit" and level is not None and e.by < CFG.recent_sale_from:
            fits.setdefault(e.by, []).append(level)
    p95 = {y: statistics.quantiles(v, n=20)[18] for y, v in fits.items() if len(v) >= 50}
    n = above = 0
    for r in houses:
        e, level = inputs.estimates[r.pid], inputs.levels.get(r.pid)
        if e.src == "sale" and level is not None and e.by in p95:
            n += 1
            above += level > p95[e.by]
    return {"n": n, "above": above, "pct": pct(above, n), "overChance": above - round(0.05 * n)}


def exemptions(records, houses, rows):
    """Exempt and may-be-exempt parcels, and the partly exempt ones (an exemption besides the
    homeowner's that leaves value to tax): they keep their tax and taxable value."""
    states = Counter(parcel_records.exempt_state(r) for r in records)
    partly = [r for r in records if r.re_exempt and parcel_records.exempt_state(r) is None]
    house_ids = {r.pid for r in houses}
    partly_houses = [r for r in partly if r.pid in house_ids]
    return {
        "exempt": states[parcel_records.EXEMPT],
        "mayBeExempt": states[parcel_records.MAY_BE_EXEMPT],
        "partly": len(partly),
        "partlyHouses": len(partly_houses),
        "partlyHouseCodes": dict(Counter((rows[r.pid].get("Value601ExemptionCodeOther") or "").strip()
                                         for r in partly_houses).most_common()),
        "partlyHouseTax": sum(round(r.net_taxable * r.rate) for r in partly_houses),
        "partlyOtherTax": sum(round(r.net_taxable * r.rate) for r in partly if r.pid not in house_ids),
    }


def transfers(houses, inputs):
    """Houses with a transfer recorded at $0 before the lien date, and what their estimate is."""
    unpriced = [r for r in houses if any(s.price <= 0 for s in lien_sales(inputs.rows[r.pid]))]
    return {"housesWithUnpriced": len(unpriced),
            "noPricedSale": sum(not priced_sales(inputs.rows[r.pid]) for r in unpriced),
            "estimates": dict(Counter(inputs.estimates[r.pid].src for r in unpriced).most_common())}


def recent_sales(houses, inputs, region):
    """The recent sales at market (the comps' candidates), when they were recorded, and the houses
    whose base year is recent but whose sale didn't fit (estimated from comps instead)."""
    recorded = Counter()
    candidates = 0
    for r in houses:
        if r.base_year is None or r.base_year < CFG.recent_sale_from or not r.market_reset:
            continue
        candidates += 1
        sale = next(s for s in priced_sales(inputs.rows[r.pid]) if boe.base_year_of(s.on) == r.base_year)
        recorded[f"{sale.on.year}-{'H2' if sale.on.month >= 7 else 'H1'}"] += 1
    return {"candidates": candidates, "comps": region["comps"], "nonMarket": region["quality"]["nonMarket"],
            "recorded": dict(sorted(recorded.items())),
            "recentNotAtMarket": sum(r.base_year is not None and r.base_year >= CFG.recent_sale_from
                                     and not r.market_reset for r in houses)}


def levy(records, rows, levy_areas):
    """The layer's secured net against the certified roll, county-wide and outside KNOWN_GAPS."""
    taxable = [r for r in records if r.taxable and r.roll_year == CFG.roll_year]
    secured_net = sum(r.net_taxable for r in taxable)
    hox = sum(adapter.number(rows[r.pid].get("Value601ExemptionHomeowner")) for r in records)
    gaps, gap_net, gap_published = {}, 0, 0
    for code, (name, parcels, value) in KNOWN_GAPS.items():
        areas = levy_areas[code]
        inside = [r for r in taxable if (rows[r.pid].get("TaxRateArea") or "") in areas]
        net = sum(r.net_taxable for r in inside)
        gaps[code] = {"name": name, "records": len(inside), "publishedParcels": parcels, "securedNet": net,
                      "published": value, "diffPct": round(100 * (net - value) / value, 2)}
        gap_net += net
        gap_published += value
    rest, rest_published = secured_net - gap_net, PUBLISHED["securedLocalNet"] - gap_published
    return {"securedNet": secured_net, "published": PUBLISHED["securedLocalNet"],
            "diffPct": round(100 * (secured_net - PUBLISHED["securedLocalNet"]) / PUBLISHED["securedLocalNet"], 2),
            "knownGaps": gaps,
            "knownGapShare": round((gap_net - gap_published) / (secured_net - PUBLISHED["securedLocalNet"]), 3),
            "restDiffPct": round(100 * (rest - rest_published) / rest_published, 2),
            "hox": hox, "publishedHox": PUBLISHED["securedHox"],
            "hoxDiffPct": round(100 * (hox - PUBLISHED["securedHox"]) / PUBLISHED["securedHox"], 2),
            "taxableRecords": len(taxable), "publishedParcels": PUBLISHED["securedParcels"],
            "source": PUBLISHED["url"]}


# The assessment number ("001011004000") is the APN's 9 digits and 3 more.
SCAN_SHAPE = r"[0-9]{3}-?[0-9]{3}-?[0-9]{3}(?:[0-9]{3})?"


def spellings_of(rows):
    """Each spelling of an APN the layer has: "001-011-004", "001011004" and its assessment
    "001011004000"."""
    return lambda apn: (apn, apn.replace("-", ""), (rows[apn].get("Asmt") or "").strip())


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
    sold = [r for r in houses if priced_sales(rows[r.pid])]
    fit = sum(est[r.pid].src in ("fit", "fit-prior") for r in sold)
    fit_by_year = {}
    for r in sold:
        y = boe.base_year_of(priced_sales(rows[r.pid])[0].on)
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
            "heldOut": {"dropped": held_out(houses, inputs, unpriced=False),
                        "unpriced": held_out(houses, inputs, unpriced=True)},
            "floor": assessed_level(houses, inputs),
            "transfers": transfers(houses, inputs),
        },
        "exemptions": exemptions(records, houses, rows),
        "recentSales": recent_sales(houses, inputs, region),
        "nonMarket": non_market_ratios(records, CFG),
        "zip": {"housesPct": pct(sum(r.zip5 is not None for r in houses), len(houses)),
                "allPct": pct(sum(r.zip5 is not None for r in records), len(records))},
        "rates": {"areas": len(table), "fiscalYear": config.RATES_FISCAL_YEAR,
                  "missing": inputs.missing_rate,
                  "housePctRate": deciles(round(100 * r.rate, 4) for r in houses), "source": config.RATES_URL},
        "levy": levy(records, rows, rates.load_levy_areas(ROOT / config.RATES_FILE)),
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
    report["pidScan"] = pid_scan(OUT, ROOT, rows, args.seed, spellings_of(rows), SCAN_SHAPE)

    lo, tol = TARGETS["houses"]
    by = report["baseYear"]
    checks = {
        "houses": abs(report["houses"] - lo) <= lo * tol,
        "fitPct": by["fit"]["fitPct"] >= TARGETS["fitPct"],
        "chanceFit": by["chanceFit"]["pct"] <= TARGETS["chanceFitPct"],
        "zipPct": report["zip"]["housesPct"] >= TARGETS["zipPct"],
        "levyPct": abs(report["levy"]["diffPct"]) <= TARGETS["levyPct"],
        "levyRestPct": abs(report["levy"]["restDiffPct"]) <= TARGETS["levyRestPct"],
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
