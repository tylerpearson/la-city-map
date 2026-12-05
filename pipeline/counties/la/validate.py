"""Check LA County's stage (data/build/la/) against its roll, and write the figures the site and
method page quote to data/build/la/validation.json.

Run after `python3 -I pipeline/build.py --county la` (and `census.py --county la` for the tract
deciles):
    python3 -I pipeline/counties/la/validate.py [--seed N]

Exit 1 when a check fails (the report still lists every figure).

What it measures from the roll itself:
  exemptions   parcels the roll taxes in part (an exemption other than the homeowner's, with value
               left to tax), parcels with nothing left to tax, and parcels in rate areas that levy
               nothing (shown as may be exempt);
  baseYear     base years of 0 (no year), improvements with a later base year than their land and
               how many houses show it, and how many leave "before pre_year" by their value-weighted
               year;
  convention   the roll's base year against the month the last transfer was recorded, for houses
               whose recording falls in their base year or the year before: July to December
               recordings carry the next year (the roll-year convention);
  hoxSaving    the homeowner's exemption's $7,000 times each house's rate;
  nonMarket    the non-market histogram (validation.non_market_ratios) and, per 0.05 band, the
               share of recent sales that hold the homeowner's exemption: an owner who already
               lived there, the mark of a transfer that is no sale;
  reasons      recent houses by the portal's land reason code, how many name no sale at market,
               and how many of those the ratio test would have dropped anyway.
"""
import argparse
import dataclasses
import json
import statistics
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "pipeline"))
import parcels as parcel_records  # noqa: E402
import stage  # noqa: E402
from validation import deciles, non_market_ratios, pct, pid_scan, read_ndjson  # noqa: E402
from counties.la import adapter, config  # noqa: E402

CFG = config.COUNTY
OUT = stage.stage_dir(CFG.id)
HOX_AMOUNT = 7_000  # the homeowner's exemption off assessed value (Cal. Const. art. XIII, sec. 3(k))
TARGETS = {"zipPct": 99.0}  # comparable houses with a ZIP, minimum
HOUSE_FIELDS = ("gap", "share", "tpsf", "by")


def spellings(ain):
    """An AIN as 10 digits and hyphenated (1234-567-890)."""
    return ain, f"{ain[:4]}-{ain[4:7]}-{ain[7:]}"


def recorded(row):
    """(year, month) the last transfer was recorded, or None. RecordingDate is epoch ms at local
    midnight, so its UTC date is the same day."""
    ms = row.get("RecordingDate")
    if not isinstance(ms, (int, float)) or ms <= 0:
        return None
    d = datetime.fromtimestamp(ms / 1000, tz=timezone.utc)
    return d.year, d.month


def spread(values):
    """min, 5th percentile, median, 95th percentile, max of `values`, rounded to dollars."""
    values = sorted(values)
    if not values:
        return None
    q = statistics.quantiles(values, n=20)
    return {"min": round(values[0]), "p5": round(q[0]), "median": round(statistics.median(values)),
            "p95": round(q[-1]), "max": round(values[-1])}


def hox_by_band(houses):
    """Per 0.05 band of a recent sale's ratio to its neighbours (MarketEstimator.ratio): how many
    sales, and the share holding the homeowner's exemption."""
    candidates = [p for p in (parcel_records.from_record(r, CFG) for r in houses)
                  if p.sale_ppsf is not None and p.center]
    est = parcel_records.MarketEstimator([], CFG)
    grid = est._grid(candidates)
    bands = {}
    for p in candidates:
        r = est.ratio(grid, p)
        if r is None:
            continue
        n = bands.setdefault(min(int(r / 0.05), 30), [0, 0])
        n[0] += 1
        n[1] += bool(p.props.get("hox"))
    return [{"from": round(b * 0.05, 2), "n": n, "hoxPct": pct(h, n)} for b, (n, h) in sorted(bands.items())]


def reasons_report(houses, codes):
    """The portal's land reason codes ({AIN: code}) of recent comparable houses, how many name no
    sale at market (config.NON_MARKET_REASONS) and how many of those the ratio test
    (MarketEstimator.is_non_market) would have dropped anyway, judging every recent house as the
    build did before it read the codes. `ratioOnly`: houses the ratio test drops whose code names a
    sale (a family transfer the portal codes as one, or a sale at a low price)."""
    before = (parcel_records.from_record(dataclasses.replace(r, market_reset=True), CFG) for r in houses)
    candidates = [p for p in before if p.sale_ppsf is not None and p.center]
    est = parcel_records.MarketEstimator([], CFG)
    grid = est._grid(candidates)
    by_code, flagged, caught, ratio_only = Counter(), 0, 0, 0
    for p in candidates:
        code = codes.get(p.pid)
        by_code[code or "none"] += 1
        dropped = est.is_non_market(est.ratio(grid, p), p.props.get("hox"))
        if code in config.NON_MARKET_REASONS:
            flagged += 1
            caught += dropped
        else:
            ratio_only += dropped
    return {"recent": len(candidates), "byCode": dict(by_code.most_common()),
            "nonMarketCodes": sorted(config.NON_MARKET_REASONS), "flagged": flagged,
            "alsoUnderRatio": caught, "ratioOnly": ratio_only}


class Tally:
    """One pass over the roll: the figures that need the raw row as well as its record."""

    def __init__(self, rates, reasons):
        self.rates = rates
        self.reasons = reasons
        self.c = Counter()
        self.zero_rate = Counter()
        self.partly_tax = 0
        self.partly_house_tax = 0
        self.convention = {"janJun": Counter(), "julDec": Counter()}
        self.hox_saving = []
        self.houses = []
        self.pids = []

    def add(self, row):
        rec = adapter.record(row, self.rates, self.reasons.get(row["AIN"]))
        c = self.c
        self.pids.append(rec.pid)
        c["rows"] += 1
        house = parcel_records.is_comparable_house(rec)
        state = parcel_records.exempt_state(rec)
        c[f"ex:{state}"] += 1
        if state == parcel_records.MAY_BE_EXEMPT and rec.rate <= 0:
            self.zero_rate[row["TaxRateArea"]] += 1
            c["zeroRateHouseUse"] += rec.house_use
        if state is None and rec.re_exempt:
            c["partlyExempt"] += 1
            self.partly_tax += round(rec.net_taxable * rec.rate)
            if house:
                c["partlyExemptHouses"] += 1
                self.partly_house_tax += round(rec.net_taxable * rec.rate)
        if rec.house_use and rec.base_year is None:  # the roll's 0, or blank
            c["houseUseNoYear"] += 1
            c["houseUseNoYearTaxed"] += state is None and rec.net_taxable > 0
        if not house:
            return
        self.houses.append(rec)
        c["houses"] += 1
        c["zip"] += rec.zip5 is not None
        shown = parcel_records.shown_year(rec)
        c["noYear"] += shown is None
        if rec.imp_base_year and rec.base_year and rec.imp_base_year > rec.base_year:
            c["impLater"] += 1
            c["showsImpYear"] += shown == rec.imp_base_year
            held = parcel_records.held_year(rec)
            c["leftLongHeld"] += rec.base_year < CFG.pre_year <= held
        if rec.hox:
            self.hox_saving.append(HOX_AMOUNT * rec.rate)
        when = recorded(row)
        if when and rec.base_year in (when[0], when[0] + 1):
            half = self.convention["julDec" if when[1] >= 7 else "janJun"]
            half["n"] += 1
            half["next"] += rec.base_year == when[0] + 1


def drawn(path):
    """(exemption states of every drawn parcel, HOUSE_FIELDS of each drawn house, years of 0)."""
    ex, houses, zero = Counter(), [], 0
    for f in read_ndjson(path):
        p = f["properties"]
        ex[str(p.get("ex"))] += 1
        zero += p.get("by") == 0
        if p["kind"] == "h":
            houses.append(tuple(p.get(k) for k in HOUSE_FIELDS))
    return ex, houses, zero


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=20261204)
    args = ap.parse_args(argv)
    region = json.loads((OUT / "region.json").read_text())

    inputs = adapter.Inputs(ROOT / config.STORE)
    tally = Tally(inputs.rates, inputs.reasons)
    for row in inputs.store.roll():
        tally.add(row)
    inputs.close()
    c, houses = tally.c, tally.houses

    shown_ex, house_props, shown_zero = drawn(OUT / "parcels.ndjson")
    field = {k: i for i, k in enumerate(HOUSE_FIELDS)}
    tracts_path = OUT / "tracts.geojson"
    tracts = json.loads(tracts_path.read_text())["features"] if tracts_path.exists() else None

    report = {
        "build": json.loads((OUT / "build.json").read_text())["id"],
        "rows": c["rows"],
        "parcels": {"drawn": region["parcels"], "withArea": sum(region["areas"].values())},
        "byKind": {k: v["count"] for k, v in region["byKind"].items()},
        "houses": c["houses"],
        "exemptions": {
            # Parcels in the roll, by parcels.exempt_state.
            "exempt": c[f"ex:{parcel_records.EXEMPT}"],
            "mayBeExempt": c[f"ex:{parcel_records.MAY_BE_EXEMPT}"],
            "partlyExempt": {"parcels": c["partlyExempt"], "tax": tally.partly_tax,
                             "houses": c["partlyExemptHouses"], "houseTax": tally.partly_house_tax},
            "zeroRate": {"areas": sorted(tally.zero_rate), "rows": sum(tally.zero_rate.values()),
                         "houseUse": c["zeroRateHouseUse"]},
            # Drawn parcels, as the map shows them.
            "drawn": {"exempt": shown_ex["True"], "mayBeExempt": shown_ex["may"]},
        },
        "baseYear": {
            "convention": "roll year: a transfer recorded July-December carries the next year",
            "houseUseNoYear": c["houseUseNoYear"], "houseUseNoYearTaxed": c["houseUseNoYearTaxed"],
            "housesNoYear": c["noYear"],
            "impLater": c["impLater"], "showsImpYear": c["showsImpYear"],
            "leftLongHeld": c["leftLongHeld"],
            "recorded": {half: {"n": t["n"], "nextYearPct": pct(t["next"], t["n"])}
                         for half, t in tally.convention.items()},
            "housesByYear": deciles(p[field["by"]] for p in house_props),
            # Shown as "1975 or earlier" (format.js), like the floor itself.
            "belowFloor": sum((p[field["by"]] or CFG.year_floor) < CFG.year_floor for p in house_props),
            "shownZero": shown_zero,
        },
        "hoxSaving": {"houses": len(tally.hox_saving), "amount": HOX_AMOUNT, **(spread(tally.hox_saving) or {})},
        "recentSales": {"comps": region["comps"], "nonMarket": region["quality"]["nonMarket"],
                        "fewComps": region["quality"].get("fewComps")},
        "nonMarket": {**non_market_ratios(houses, CFG), "hoxByBand": hox_by_band(houses)},
        "reasons": reasons_report(houses, tally.reasons),
        "quality": region["quality"],
        "zip": {"housesPct": pct(c["zip"], c["houses"])},
        "totals": region["totals"],
        "breakdown": region.get("breakdown"),
        "premium": region["premium"],
        "billByYear": region.get("billByYear"),
        "deciles": {
            "houseGap": deciles(p[field["gap"]] for p in house_props),
            "houseShare": deciles(p[field["share"]] for p in house_props),
            "houseTpsf": deciles(p[field["tpsf"]] for p in house_props),
            "tractIncome": deciles(f["properties"].get("income") for f in tracts) if tracts else None,
            "tractSenior65Pct": deciles(f["properties"].get("senior65Pct") for f in tracts) if tracts else None,
        },
    }
    report["pidScan"] = pid_scan(OUT, ROOT, tally.pids, args.seed, spellings, CFG.pid_shape)
    checks = {
        "zipPct": report["zip"]["housesPct"] >= TARGETS["zipPct"],
        "noYearZero": report["baseYear"]["shownZero"] == 0,
        "zeroRateMayBeExempt": report["exemptions"]["zeroRate"]["rows"] <= report["exemptions"]["mayBeExempt"],
        "pidScanClean": not report["pidScan"]["hits"],
    }
    report["checks"] = checks
    (OUT / "validation.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
    print(json.dumps({k: report[k] for k in ("houses", "exemptions", "checks")}, indent=1))
    print(f"wrote {(OUT / 'validation.json').relative_to(ROOT)}", file=sys.stderr)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
