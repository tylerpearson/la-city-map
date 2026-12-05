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
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "pipeline"))
import parcels as parcel_records  # noqa: E402
import stage  # noqa: E402
from validation import deciles, non_market_ratios, pct, pid_scan, read_ndjson  # noqa: E402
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
    "floorPct": (49.6, 0.5),           # "2007 or earlier", parcels with land > 0, +-0.5 points (50.8
                                       # before round 10's pending sales, reverts and recapture cap)
    "saleExactPct": 93.0,              # agreement with the latest sale year 2007-2024, minimum
    "zipPct": 99.0,                    # comparable houses with a ZIP, minimum
    "levyPct": 0.5,                    # secured gross within 0.5% of the published figure
}


# Recent-sale events dated by a recorded sale; "jump" is a reassessment with no sale date on any roll.
WITH_SALE = frozenset({"jump+sale", "sale-down", "sale-change"})


def latest_sale(h):
    """The latest sale on any roll, yyyymmdd, or 0."""
    return max((v[2] for v in h.values() if v[2]), default=0)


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


# Block and lot, each with a letter on some ("0047C001"); the roll writes them with a space
# ("0001 001", "0047C 001").
BLOCK_LOT = re.compile(r"([0-9]{4}[A-Z]?)([0-9]{3}[A-Z]?)")
SCAN_SHAPE = r"[0-9]{4}[A-Z]? ?[0-9]{3}[A-Z]?"


def spellings(pid):
    """A roll parcel number as "0001001" and as the roll's "0001 001", the block with its letter
    ("0047C 001")."""
    m = BLOCK_LOT.fullmatch(pid)
    return (pid, f"{m[1]} {m[2]}") if m else (pid,)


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


def pending_report(records, houses, est, current, hox_before):
    """Sales before the lien date no roll has reassessed (base_year.Estimate.pending): how many, by
    sale year, how many the homeowner's exemption confirms (adapter.owner_changed: these show the
    sale's year), and how often the exemption changed for them against houses with no event since."""
    house_pids = {r.pid for r in houses}
    pend = [r for r in records if est[r.pid].pending]
    pend_houses = [r for r in pend if r.pid in house_pids]

    def flips(group):
        had = [r for r in group if hox_before.get(r.pid) is True]
        lacked = [r for r in group if hox_before.get(r.pid) is False]
        return {"had": len(had), "lostPct": pct(sum(not r.hox for r in had), len(had)),
                "lacked": len(lacked), "gainedPct": pct(sum(r.hox for r in lacked), len(lacked))}
    quiet = [r for r in houses if not est[r.pid].pending and est[r.pid].at is None]
    confirmed = [r for r in pend_houses if adapter.owner_changed(current[r.pid], hox_before.get(r.pid))]
    return {
        "parcels": len(pend), "houses": len(pend_houses),
        "housesBySaleYear": dict(sorted(Counter(str(base_year.sale_year(est[r.pid].pending))
                                                for r in pend_houses).items())),
        "housesConfirmed": len(confirmed),
        "housesConfirmedByYear": dict(sorted(Counter(str(r.base_year) for r in confirmed).items())),
        "housesUnconfirmedFloor": sum(r.base_year == base_year.FLOOR for r in pend_houses) - sum(
            r.base_year == base_year.FLOOR for r in confirmed),
        "hoxChange": {"pending": flips(pend_houses), "noEventHouses": flips(quiet)},
    }


def price_age_report(histories, est, house_pids):
    """The price age (base_year.price_age) of every house whose base year is a reassessment with no
    sale on record, by the roll it first shows on; and, to check that the age counts fiscal years,
    a cross-tab over houses dated by a sale on the DataSF rolls: the sale's lag (first roll less its
    base year) against the age its price shows."""
    undated, check = {}, {}
    for pid in house_pids:
        e = est[pid]
        if e.at is None:
            continue
        kind = base_year.event_kind(e.src)
        if kind == "jump":
            k = base_year.price_age(histories[pid], e.at)
            undated.setdefault(str(e.at), Counter())[str(k)] += 1
        elif kind == "jump+sale" and e.at < base_year.LAST and e.by is not None:
            k = base_year.price_age(histories[pid], e.at)
            check.setdefault(str(e.at - e.by), Counter())[str(k)] += 1
    agree = sum(c[lag] for lag, c in check.items())
    rounded = sum(n for c in check.values() for k, n in c.items() if k != "None")
    return {"undatedByRoll": {y: dict(sorted(c.items())) for y, c in sorted(undated.items())},
            "datedLagByAge": {lag: dict(sorted(c.items())) for lag, c in sorted(check.items(), key=lambda t: int(t[0]))},
            "datedAgeIsLagPct": pct(agree, rounded)}


def exemption_report(records):
    """Exempt parcels (parcels.exempt_state: not taxable, or nothing left to tax), and those the roll
    taxes with an exemption besides the homeowner's that leaves some value taxed, with their tax."""
    taxed = [r for r in records if r.taxable and r.re_exempt]
    partly = [r for r in taxed if parcel_records.exempt_state(r) is None]
    return {"notTaxable": sum(not r.taxable for r in records),
            "exempt": sum(parcel_records.exempt_state(r) is parcel_records.EXEMPT for r in records),
            "partlyExempt": len(partly), "partlyExemptTax": round(sum(r.net_taxable * r.rate for r in partly))}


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
        """(estimated year, the base year of the latest sale dated 2007-2024), both in the roll-year
        convention, leaving out a sale still pending."""
        for r in valued:
            s = latest_sale(histories[r.pid])
            if s and 2007 <= base_year.sale_year(s) <= 2024 and est[r.pid].pending != s and keep(r):
                yield estimate(r.pid).by, base_year.roll_year_of(s)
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
    report["pending"] = pending_report(records, houses, est, current, inputs.legacy.hox)
    report["priceAge"] = price_age_report(histories, est, house_pids)
    report["exemptions"] = exemption_report(records)
    report["hoxByYear"] = {str(y): pct(sum(r.hox for r in houses if r.base_year == y),
                                       sum(r.base_year == y for r in houses))
                           for y in (base_year.FLOOR, CFG.roll_year - 1, CFG.roll_year)}
    report["pidScan"] = pid_scan(OUT, ROOT, current.keys(), args.seed, spellings, SCAN_SHAPE)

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
