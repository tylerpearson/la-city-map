"""Check San Diego's stage (data/build/sd/) against its sources and published totals, measure the
estimated base year, and write the figures the site and method page quote to
data/build/sd/validation.json.

Run after `python3 -I pipeline/build.py --county sd` (and `census.py --county sd` for the tract
deciles):
    python3 -I pipeline/counties/sd/validate.py [--seed N]

Exit 1 when a check fails (the report still lists every figure).

The base year has no published truth to test against. What can be measured:
  heldOut     houses dated by a sale deed (src "doc", 2001-2025) with the deed masked: how often the
              value alone finds the deed's year (the "value" path's accuracy where it is easiest);
  bounded     the same, with a later non-sale document the value must predate: a deed year t and a
              document year d drawn from t+1..2026, the estimate held to d-1 (how most "value"
              houses are dated);
  deeds       per document type, the share of dated documents whose value fits a sale that year;
              a quitclaim that fits is usually a transfer of a recent buyer's house, so a fit is
              not proof of a sale.
  priced      the outside test of a sale, per SALE_FIT era from PRICED_YEARS on: the share of
              whole-parcel sale deeds whose value is a round price carried along the factor chain
              (base_year.priced), by level over the year's curve, against the chance rate of
              documents dated at or before the floor tested as the era's sales. It sets each era's
              SALE_FIT and estimates how many deed-dated houses really sold; "transfers" does the
              same for other documents (quitclaims and the like) and sets TRANSFER_FIT.
  factors     the inflation factor each lien date applied, read off the layer: the ratio between
              the round-price peaks of consecutive deed years, against boe.FACTORS.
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
import boe  # noqa: E402
import config as shared  # noqa: E402
import parcels as parcel_records  # noqa: E402
import stage  # noqa: E402
from counties.sd import adapter, base_year, config  # noqa: E402

CFG = config.COUNTY
OUT = stage.stage_dir(CFG.id)

# The 2026 roll as the Assessor announced it (2026-07-14,
# https://www.sdarcc.gov/content/arcc/home/newsroom/newsarticle.1782947681573.html): gross $845B,
# up 4.86%; homeowners' exemptions for 450,209 homeowners and disabled veterans' exemptions for
# 22,817. OWNEROCC "Y" marks both (config.HOX), so the layer's count is checked against their sum. The FY2025-26 secured locally assessed
# land and improvements are the Auditor's Table 3 (av_county.pdf): 388,737,900,884 + 385,156,806,581.
# This year's secured land and improvements are expected near those times 1.0486 (the release's
# growth covers the whole local roll).
PUBLISHED = {
    "hox": 450_209,
    "dv": 22_817,
    "securedLandImpr2025": 388_737_900_884 + 385_156_806_581,
    "growth": 1.0486,
    "release": "https://www.sdarcc.gov/content/arcc/home/newsroom/newsarticle.1782947681573.html",
    "table3": "https://www.sandiegocounty.gov/content/dam/sdc/auditor/trb2526/av_county.pdf",
}
TARGETS = {"hoxPct": 1.0, "landImprPct": 3.0, "zipPct": 98.0, "docSoldPct": 90.0,
           "transferSoldPct": 80.0}
# Every lien date after the first priced year: its factor read off the layer is within this of
# boe.FACTORS.
FACTOR_TOLERANCE = 2e-5
# Under this share of houses dated by a document, the year view would mislead (baseYear "display").
DISPLAY_DATED_PCT = 50.0


def pct(a, b):
    return round(100 * a / b, 1) if b else None


def deciles(values):
    values = sorted(v for v in values if v is not None)
    if len(values) < 10:
        return None
    return [round(v, 2) if isinstance(v, float) else v for v in statistics.quantiles(values, n=10)]


def agreement(pairs):
    """pairs: (estimated year or None, true year) -> exact / within-1 / within-3 shares, with the
    year as the site shows it (at or before the floor reads the floor)."""
    st = Counter()
    for by, true in pairs:
        st["n"] += 1
        if by is None:
            st["none"] += 1
            continue
        d = abs(base_year.base_year(base_year.Estimate(by, "")) - max(true, base_year.FLOOR))
        st["exact"] += d == 0
        st["w1"] += d <= 1
        st["w3"] += d <= 3
        st["earlier"] += by < true
    n = st["n"]
    return {"n": n, "exactPct": pct(st["exact"], n), "within1Pct": pct(st["w1"], n),
            "within3Pct": pct(st["w3"], n), "earlierPct": pct(st["earlier"], n), "nonePct": pct(st["none"], n)}


def held_out(houses, levels, curve, rng):
    """(masked, bounded, by era) agreement for the deed-dated houses (module docstring)."""
    dated = [(r, base_year.doc_year(r["docdate"])) for r in houses
             if adapter.estimate_of(r, levels, curve).src == "doc"]
    masked = [(base_year.value_year(levels[r["apn"]], curve, base_year.LAST), t) for r, t in dated]
    bounded = []
    for r, t in dated:
        if t < base_year.LAST + 1:
            d = rng.randint(t + 1, base_year.LAST + 1)
            bounded.append((base_year.value_year(levels[r["apn"]], curve, min(d - 1, base_year.LAST)), t))
    eras = ((2001, 2007), (2008, 2012), (2013, 2019), (2020, 2025))
    by_era = {f"{lo}-{hi}": agreement([p for p in masked if lo <= p[1] <= hi]) for lo, hi in eras}
    return agreement(masked), agreement(bounded), by_era


def deed_fit(houses, levels, curve):
    """Per DOCTYPE: dated documents (2001-2025) and the share whose value fits a sale that year."""
    out = {}
    for code in sorted({adapter.text(r["doctype"]) for r in houses}):
        n = fit = 0
        for r in houses:
            y = base_year.doc_year(r["docdate"])
            if adapter.text(r["doctype"]) != code or y is None or not base_year.FLOOR < y <= base_year.LAST:
                continue
            lv = levels.get(r["apn"])
            if lv is None or y not in curve:
                continue
            n += 1
            fit += base_year.estimate(y, "1", lv, curve, adapter.assessed(r)).src == "doc"
        if n:
            out[code or "(blank)"] = {"dated": n, "fitsPct": pct(fit, n)}
    return out


BANDS = (0, 0.4, 0.55, 0.65, 0.75, 0.85, 0.95, 1.05, 1.2, 1.4)


def eras():
    """The SALE_FIT eras that can be priced: (first, last) year."""
    starts = sorted(base_year.SALE_FIT) + [base_year.LAST + 1]
    return [(a, b - 1) for a, b in zip(starts, starts[1:]) if a >= min(base_year.PRICED_YEARS)]


def sale_odds(n, hit, chance, top):
    """(share sold, share of the unpriced that sold, share of the priced that sold) of a band of n
    deeds with `hit` priced; None when it can't be told."""
    if not n or top <= chance:
        return None
    s = min(1, max(0, (hit / n - chance) / (top - chance)))
    unpriced = s * (1 - top) / (s * (1 - top) + (1 - s) * (1 - chance)) if s < 1 else 1
    priced = s * top / (s * top + (1 - s) * chance) if s > 0 else 0
    return s, unpriced, priced


def priced_bands(rows, levels, curve, est):
    """The price test by era and level band (module docstring). Per band: the share of its deeds
    that sold, (priced - chance) / (top - chance) with top the highest priced share from 0.85 up
    (older sales priced less often there: later additions break the chain), and from it the share
    of its unpriced and of its priced deeds that sold; the era's SALE_FIT is the lowest band where
    the unpriced share reaches SOLD_BAR. dated: the deed-dated houses' priced share, and the
    share of them that sold (each counted at its band's priced or unpriced share). "transfers":
    the same for documents that aren't sale deeds, judged at the deeds' top, which sets
    TRANSFER_FIT (the lowest band where SOLD_BAR of the priced ones sold)."""
    old = [adapter.assessed(r) for r in rows if (base_year.doc_year(r["docdate"]) or 9999) <= base_year.FLOOR]
    out = []
    for lo, hi in eras():
        years = range(lo, hi + 1)
        chance = sum(base_year.priced(v, y) for v in old for y in years) / (len(old) * len(years)) if old else 0
        tally = {"deeds": {b: [0, 0] for b in BANDS}, "transfers": {b: [0, 0] for b in BANDS}}
        dated = {"deeds": [], "transfers": []}
        for r in rows:
            y, lv = base_year.doc_year(r["docdate"]), levels.get(r["apn"])
            if y not in years or lv is None or y not in curve:
                continue
            if adapter.text(r["doctype"]) not in base_year.SALE_TYPES:
                kind, src = "transfers", "priced"
            elif adapter.number(r["fractint"]) in base_year.WHOLE:
                kind, src = "deeds", "doc"
            else:
                continue
            hit = base_year.priced(adapter.assessed(r), y)
            band = max(b for b in BANDS if lv / 2.718281828 ** curve[y] >= b)
            tally[kind][band][0] += 1
            tally[kind][band][1] += hit
            if est[r["apn"]].src == src:
                dated[kind].append((band, hit))
        top = max((hit / n for b, (n, hit) in tally["deeds"].items() if b >= 0.85 and n), default=0)
        era = {"era": f"{lo}-{hi}", "chancePct": round(100 * chance, 1), "topPct": round(100 * top, 1),
               "saleFit": base_year.sale_fit(lo), "transferFit": base_year.transfer_fit(lo)}
        for kind in ("deeds", "transfers"):
            # A transfer's band is judged at the deeds' top: a sale in it was enrolled the same way.
            odds = {b: sale_odds(n, hit, chance, top) for b, (n, hit) in tally[kind].items()}
            docs = dated[kind]
            sold = sum(odds[b][2 if hit else 1] for b, hit in docs if odds[b]) / len(docs) if docs else None
            era[kind] = {
                "bands": [{"from": b, "n": n, "pricedPct": pct(hit, n),
                           **({"soldPct": round(100 * odds[b][0], 1), "unpricedSoldPct": round(100 * odds[b][1], 1),
                               "pricedSoldPct": round(100 * odds[b][2], 1)} if odds[b] else {})}
                          for b, (n, hit) in tally[kind].items()],
                "dated": {"n": len(docs), "pricedPct": pct(sum(h for _, h in docs), len(docs)),
                          "soldPct": None if sold is None else round(100 * sold, 1)}}
        bar = 100 * base_year.SOLD_BAR
        era["derivedSaleFit"] = next((r["from"] for r in era["deeds"]["bands"] if r.get("unpricedSoldPct", 0) >= bar), None)
        era["derivedTransferFit"] = next((r["from"] for r in era["transfers"]["bands"]
                                          if r.get("pricedSoldPct", 0) >= bar), None)
        out.append(era)
    return out


def sold_pct(by_era, kind="deeds"):
    """All eras' houses dated by a `kind` document that sold, weighted by count."""
    dated = [e[kind]["dated"] for e in by_era if e[kind]["dated"]["soldPct"] is not None]
    n = sum(d["n"] for d in dated)
    return round(sum(d["n"] * d["soldPct"] for d in dated) / n, 1) if n else None


def implied_factors(rows):
    """{lien year: factor} as the layer applied it (module docstring "factors"): each deed year's
    multiplier is the chain's times the peak of value / (round price x chain) within 4 in 10,000."""
    mult = {base_year.ROLL_LIEN: 1.0}
    for y in range(base_year.FLOOR + 1, base_year.ROLL_LIEN):
        _, chain = base_year.chain(y)[0]
        hist = Counter()
        for r in rows:
            v = adapter.assessed(r)
            if base_year.doc_year(r["docdate"]) != y or adapter.text(r["doctype"]) not in base_year.SALE_TYPES or v <= 0:
                continue
            price = round(v / chain / base_year.PRICE_UNIT) * base_year.PRICE_UNIT
            off = v / (price * chain) - 1 if price else 1
            if abs(off) < 4e-4:
                hist[round(off * 1e6)] += 1
        if hist:
            peak = max(range(-400, 401), key=lambda k: sum(hist[k + j] for j in range(-3, 4)))
            mult[y] = chain * (1 + peak / 1e6)
    return {lien: round(mult[lien - 1] / mult[lien], 5) for lien in range(base_year.FLOOR + 2, base_year.ROLL_LIEN + 1)
            if lien - 1 in mult and lien in mult}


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
    return {"candidates": len(candidates), "judged": len(ratios),
            "below": sum(r < cfg.non_market_share for r in ratios), "share": cfg.non_market_share,
            "histogram": [{"from": round(i * 0.05, 2), "n": hist.get(i, 0)} for i in range(31)]}


def read_ndjson(path):
    with path.open() as f:
        for line in f:
            yield json.loads(line)


def pid_scan(pids, seed):
    """Search every file under data/build/sd/ for 1,000 random APNs, as 10 digits, as the 8-digit
    APN_8 and hyphenated (BBB-PPP-PP-PP), as whole tokens. A bare JSON number match is counted
    apart as a coincidence; a leaked APN would be text."""
    sample = random.Random(seed).sample(sorted(pids), 1000)
    forms = set()
    for p in sample:
        forms |= {p, p[:8], f"{p[:3]}-{p[3:6]}-{p[6:8]}-{p[8:]}", f"{p[:3]}-{p[3:6]}-{p[6:8]}"}
    token = re.compile(r"(?<![0-9A-Za-z.-])[0-9]{3}-?[0-9]{3}-?[0-9]{2}(?:-?[0-9]{2})?(?![0-9A-Za-z])")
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


def bucket(year):
    return next(label for label, lo, hi in CFG.buckets if lo <= year <= hi)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=20261204)
    args = ap.parse_args(argv)
    region = json.loads((OUT / "region.json").read_text())
    rng = random.Random(args.seed)

    inputs = adapter.Inputs()
    records = list(inputs.records())
    rows = inputs.rows
    levels, curve, est = inputs.levels, inputs.curve, inputs.estimates
    houses = [r for r in records if parcel_records.is_comparable_house(r)]
    house_ids = {r.pid for r in houses}
    house_rows = [r for r in rows if r["apn"] in house_ids]
    condo_rows = [r for r in rows if adapter.peer_group(r) == "condo"]

    masked, bounded, by_era = held_out(house_rows, levels, curve, rng)
    priced = priced_bands(house_rows, levels, curve, est)
    condo_priced = priced_bands(condo_rows, levels, curve, est)
    factors = implied_factors(house_rows)
    condo_masked, condo_bounded, _ = held_out(condo_rows, levels, curve, rng)
    src = Counter(est[r.pid].src for r in houses)
    dated = src["doc"] + src["priced"] + src["old"]
    dated_house_years = [r.base_year for r in houses if r.base_year is not None]

    tiles = list(read_ndjson(OUT / "parcels.ndjson"))
    house_props = [f["properties"] for f in tiles if f["properties"]["kind"] == "h"]
    cells, pre_by_tier = Counter(), {}
    for f in read_ndjson(OUT / "cells.ndjson"):
        z = f["tippecanoe"]["minzoom"]
        cells[z] += 1
        pre_by_tier.setdefault(z, []).append(f["properties"].get("pre"))
    tracts_path = OUT / "tracts.geojson"
    tracts = json.loads(tracts_path.read_text())["features"] if tracts_path.exists() else None

    taxable = [r for r in records if r.taxable]
    land_impr = sum(r.land + r.imp for r in taxable)
    expected = PUBLISHED["securedLandImpr2025"] * PUBLISHED["growth"]
    hox = sum(r.hox for r in records)
    manifest = json.loads((ROOT / config.RAW / "parcels.json").read_text())

    report = {
        "build": json.loads((OUT / "build.json").read_text())["id"],
        "source": {"lastEdit": manifest.get("lastEdit"), "fetched": manifest.get("fetched"),
                   "rows": manifest.get("rows"), "noApn": inputs.file.no_apn,
                   "repeatedApn": {"apns": len(inputs.file.repeats), "rows": sum(inputs.file.repeats.values())},
                   "credit": config.CREDIT},
        "rows": len(records),
        "parcels": {"drawn": region["parcels"], "noCenter": sum(r.center is None for r in records),
                    "withArea": sum(region["areas"].values())},
        "byKind": {k: v["count"] for k, v in region["byKind"].items()},
        "byUseGroup": dict(Counter(r.use_group for r in records).most_common()),
        "houses": len(houses),
        "houseUse": sum(r.house_use for r in records),
        "planUnits": sum(r["plan_unit"] for r in rows),
        "unrated": inputs.unrated,
        "baseYear": {
            "curve": {str(y): round(2.718281828 ** v, 3) for y, v in curve.items()},
            "houseSources": dict(src.most_common()),
            "datedPct": pct(dated, len(houses)),
            "valuePct": pct(src["value"], len(houses)),
            "noYearPct": pct(src["none"], len(houses)),
            "floorPct": pct(sum(y == base_year.FLOOR for y in dated_house_years), len(houses)),
            "houseBuckets": {k: pct(v, len(houses)) for k, v in Counter(bucket(y) for y in dated_house_years).items()},
            "deeds": deed_fit(house_rows, levels, curve),
            "priced": priced,
            "docSoldPct": sold_pct(priced),
            "condoPriced": condo_priced,
            "condoDocSoldPct": sold_pct(condo_priced),
            "transferSoldPct": sold_pct(priced, "transfers"),
            "factors": {str(k): {"layer": v, "used": boe.FACTORS[k]} for k, v in factors.items()},
            "heldOut": masked, "heldOutByEra": by_era, "bounded": bounded,
            "condos": {"heldOut": condo_masked, "bounded": condo_bounded},
            # The shown year is right at most this often: every deed-dated and old-document house
            # counted right (unverifiable), value-dated ones at the bounded hold-out's rates.
            "shownRightAtMostPct": pct(dated + src["value"] * bounded["exactPct"] / 100, len(houses)),
            "shownWithin1AtMostPct": pct(dated + src["value"] * bounded["within1Pct"] / 100, len(houses)),
        },
        "recentSales": {"comps": region["comps"], "nonMarket": region["quality"]["nonMarket"],
                        "unpriced": sum(r.market_reset and r.base_year >= CFG.recent_sale_from
                                        and not base_year.priced(r.land + r.imp, r.base_year) for r in houses),
                        "byYear": dict(sorted(Counter(r.base_year for r in houses if r.market_reset
                                                      and r.base_year >= CFG.recent_sale_from).items()))},
        "nonMarket": non_market_ratios(records, CFG),
        "hox": {"layer": hox, "published": PUBLISHED["hox"], "dv": PUBLISHED["dv"],
                "diffPct": round(100 * (hox / (PUBLISHED["hox"] + PUBLISHED["dv"]) - 1), 1)},
        "levy": {"securedLandImpr": land_impr, "expected": round(expected),
                 "diffPct": round(100 * (land_impr / expected - 1), 2),
                 "netTaxable": sum(r.net_taxable for r in taxable),
                 "tax": sum(round(r.net_taxable * r.rate) for r in taxable),
                 "ratesFiscalYear": config.RATES_FISCAL_YEAR,
                 "sources": [PUBLISHED["release"], PUBLISHED["table3"]]},
        "zip": {"housesPct": pct(sum(r.zip5 is not None for r in houses), len(houses)),
                "allPct": pct(sum(r.zip5 is not None for r in records), len(records))},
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
        "premium": region["premium"],
    }
    report["baseYear"]["display"] = report["baseYear"]["datedPct"] >= DISPLAY_DATED_PCT
    report["pidScan"] = pid_scan(inputs.pids, args.seed)
    checks = {
        "hoxPct": abs(report["hox"]["diffPct"]) <= TARGETS["hoxPct"],
        "landImprPct": abs(report["levy"]["diffPct"]) <= TARGETS["landImprPct"],
        "zipPct": report["zip"]["housesPct"] >= TARGETS["zipPct"],
        "docSoldPct": all((e["deeds"]["dated"]["soldPct"] or 0) >= TARGETS["docSoldPct"] for e in priced),
        "transferSoldPct": report["baseYear"]["transferSoldPct"] >= TARGETS["transferSoldPct"],
        "saleFitDerived": all(e["saleFit"] == e["derivedSaleFit"] for e in priced),
        "transferFitDerived": all(e["transferFit"] == e["derivedTransferFit"] for e in priced),
        "factors": all(abs(f["layer"] / f["used"] - 1) <= FACTOR_TOLERANCE for k, f in report["baseYear"]["factors"].items()
                       if int(k) > min(base_year.PRICED_YEARS)),
        "compsPriced": report["recentSales"]["unpriced"] == 0,
        "pidScanClean": not report["pidScan"]["hits"],
    }
    report["checks"] = checks
    (OUT / "validation.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
    print(json.dumps({k: report[k] for k in ("houses", "checks")}, indent=1))
    print(f"wrote {(OUT / 'validation.json').relative_to(ROOT)}", file=sys.stderr)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
