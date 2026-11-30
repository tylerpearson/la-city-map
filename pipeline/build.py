"""Turn raw assessor downloads into the site's data files.

Usage: python3 -I pipeline/build.py
Reads data/raw/<zip>/ for every ZIP in config.AREA and writes:
  data/build/parcels.geojson   every parcel with the attributes the map needs (tiled by tiles.sh)
  site/data/blocks.json        block faces: houses on one side of one hundred-block, in address order
  site/data/search.json        address index for the search box
  site/data/meta.json          area, roll year and build counts
"""
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import config  # noqa: E402
import summaries  # noqa: E402
import tra  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW, BUILD, SITE_DATA = ROOT / "data/raw", ROOT / "data/build", ROOT / "site/data"

# Single-family houses that can be compared side by side. Other 01xx codes include
# condos (010C) and variants the Assessor hasn't documented publicly.
HOUSE_CODES = {"0100", "0101"}

# Attributes carried into the map tiles; everything else lives in blocks.json.
TILE_PROPS = ("kind", "addr", "by", "tax", "tpsf", "gap", "blk", "ex", "units")


# ---------- row helpers ----------

def is_comparable_house(row):
    return (row["UseCode"] in HOUSE_CODES and (row["SQFTmain"] or 0) > 400
            and (row["Roll_ImpValue"] or 0) > 0 and not row["Roll_RealEstateExemp"]
            and (row["Units"] or 1) <= 1)


def remodeled(row):
    yb, eff = row["YearBuilt"] or "", row["EffectiveYearBuilt"] or ""
    return yb.isdigit() and eff.isdigit() and int(eff) > int(yb) + 10


def base_year(row):
    try:
        return int(row["Roll_LandBaseYear"])
    except (TypeError, ValueError):
        return None


def address(row):
    parts = [str(row["SitusHouseNo"] or ""), (row["SitusFraction"] or "").strip(),
             (row["SitusDirection"] or "").strip(), (row["SitusStreet"] or "").strip()]
    unit = (row["SitusUnit"] or "").strip()
    text = " ".join(p for p in parts if p).title()
    return f"{text} #{unit}" if unit else text


def kind_of(row):
    """h: comparable house, a: apartments, c: commercial/industrial, o: everything else."""
    if is_comparable_house(row):
        return "h"
    return {"R-I": "a", "C/I": "c"}.get(row["UseType"], "o")


def assessed(row):
    return (row["Roll_LandValue"] or 0) + (row["Roll_ImpValue"] or 0)


def block_key(row):
    n, street = row["SitusHouseNo"], (row["SitusStreet"] or "").strip()
    if not n or not street:
        return None
    side = "even" if n % 2 == 0 else "odd"
    return f"{street.lower().replace(' ', '-')}-{(n // 100) * 100}-{side}-{row['SitusZIP5']}"


# ---------- geometry helpers ----------

def ring_centroid(geom):
    ring = geom["coordinates"][0] if geom["type"] == "Polygon" else geom["coordinates"][0][0]
    xs, ys = zip(*ring)
    return sum(xs) / len(xs), sum(ys) / len(ys)


def round_coords(obj, nd=6):
    if isinstance(obj, (int, float)):
        return round(obj, nd)
    return [round_coords(o, nd) for o in obj]


# ---------- inputs ----------

def load_area(zips):
    """Merge roll rows and parcel shapes across ZIP downloads, keyed by AIN."""
    roll, geoms = {}, {}
    for z in zips:
        for r in json.loads((RAW / z / "roll.json").read_text()):
            roll[r["AIN"]] = r
        for f in json.loads((RAW / z / "parcels.geojson").read_text())["features"]:
            if f.get("geometry"):
                geoms[f["properties"]["AIN"]] = f["geometry"]
    ains = [a for a in geoms if a in roll]
    return [roll[a] for a in ains], {a: geoms[a] for a in ains}


# ---------- market estimate ----------

class MarketEstimator:
    """Median assessed $/sqft of the K nearest recent house sales, on a coarse grid."""

    CELL = 0.004  # degrees, roughly 400 m

    def __init__(self, rows, centroids):
        self.grid = defaultdict(list)
        self.count = 0
        for r in rows:
            by = base_year(r)
            if is_comparable_house(r) and by and by >= config.RECENT_SALE_FROM:
                c = centroids[r["AIN"]]
                self.grid[self._cell(c)].append((c, assessed(r) / r["SQFTmain"]))
                self.count += 1
        self.kx = math.cos(math.radians(34.1))

    def _cell(self, c):
        return int(c[0] // self.CELL), int(c[1] // self.CELL)

    def ppsf(self, c):
        cx, cy = self._cell(c)
        for reach in (1, 2, 4):
            near = [p for dx in range(-reach, reach + 1) for dy in range(-reach, reach + 1)
                    for p in self.grid.get((cx + dx, cy + dy), ())]
            if len(near) >= config.COMPS_K:
                break
        if not near:
            return None
        near.sort(key=lambda p: ((c[0] - p[0][0]) * self.kx) ** 2 + (c[1] - p[0][1]) ** 2)
        return statistics.median(v for _, v in near[: config.COMPS_K])


# ---------- build ----------

def build_records(rows, geoms, rates):
    """One display record per parcel, plus tile features, block faces and the search index."""
    centroids = {a: ring_centroid(g) for a, g in geoms.items()}
    market = MarketEstimator(rows, centroids)

    def rate_of(row):
        return rates.get(row["TaxRateArea"], rates["00004"]) / 100

    # Condo units share one stacked polygon. Draw each shape once with the unit count.
    first_with_shape, stacked = {}, {}
    for r in rows:
        key = json.dumps(round_coords(geoms[r["AIN"]]["coordinates"], 5))
        owner = first_with_shape.setdefault(key, r["AIN"])
        if owner != r["AIN"]:
            stacked[owner] = stacked.get(owner, 1) + 1
    drawn = set(first_with_shape.values())

    # Public ids are opaque sequence numbers, never the AIN.
    rows = sorted(rows, key=lambda r: (r["SitusStreet"] or "", r["SitusHouseNo"] or 0, r["AIN"]))

    records, features, blocks, search = [], [], defaultdict(list), []
    for i, r in enumerate(rows, start=1):
        ain, sqft = r["AIN"], r["SQFTmain"] or 0
        tax = round((r["netTaxableValue"] or 0) * rate_of(r))
        props = {"kind": kind_of(r), "addr": address(r), "by": base_year(r), "tax": tax, "sqft": sqft,
                 "yb": int(r["YearBuilt"]) if (r["YearBuilt"] or "").isdigit() else None,
                 "bd": r["Bedrooms"], "ba": r["Bathrooms"]}
        if ain in stacked:
            props["units"] = stacked[ain]
        elif props["kind"] == "a" and (r["Units"] or 0) > 1:
            props["units"] = r["Units"]
        if r["isTaxableParcel"] != "Y" or r["Roll_RealEstateExemp"]:
            props["ex"] = True
        elif sqft > 400:
            props["tpsf"] = round(tax / sqft, 2)  # any building, not just comparable houses
        if props["kind"] == "h":
            props["remod"] = remodeled(r)
            ppsf = market.ppsf(centroids[ain])
            if ppsf:
                props["mkt"] = int(round(ppsf * sqft, -3))
                props["mktTax"] = round(props["mkt"] * rate_of(r))
                props["gap"] = props["mktTax"] - tax
            key = block_key(r)
            if key:
                props["blk"] = key
                blocks[key].append(props)
        records.append(props)
        if ain in drawn:
            features.append({"type": "Feature", "id": i,
                             "geometry": {"type": geoms[ain]["type"],
                                          "coordinates": round_coords(geoms[ain]["coordinates"])},
                             "properties": {k: props[k] for k in TILE_PROPS if props.get(k) is not None}})
        if props["addr"] and r["SitusHouseNo"]:
            lon, lat = centroids[ain]
            search.append([props["addr"], round(lon, 6), round(lat, 6), props.get("blk")])
    return records, features, block_faces(blocks), sorted(search), market.count


def block_faces(blocks):
    """Keep sides of a block with at least 4 comparable houses, in address order."""
    out = {}
    for key, houses in blocks.items():
        if len(houses) < 4:
            continue
        houses.sort(key=lambda h: int(h["addr"].split()[0]) if h["addr"].split()[0].isdigit() else 0)
        street = houses[0]["addr"].split(" ", 1)[1]
        hundred, side = key.rsplit("-", 3)[-3:-1]
        drop = {"blk", "kind"}
        out[key] = {"street": street, "hundred": int(hundred), "side": side,
                    "houses": [{k: v for k, v in h.items() if k not in drop} for h in houses]}
    return out


def main():
    rates = tra.load_rates(ROOT / config.TRA_FILE)
    rows, geoms = load_area(config.AREA["zips"])
    records, features, blocks, search, n_comps = build_records(rows, geoms, rates)
    houses = [p for p in records if p["kind"] == "h"]

    meta = {"area": config.AREA, "rollYear": config.ROLL_YEAR, "fiscalYear": config.FISCAL_YEAR,
            "recentSaleFrom": config.RECENT_SALE_FROM, "comps": n_comps,
            "parcels": len(features), "blocks": len(blocks),
            "totals": summaries.gap_totals(houses),
            "billByYear": summaries.bill_by_bucket(houses),
            "byKind": summaries.by_kind(records),
            "housesByYear": summaries.houses_by_year(houses),
            "tpsfCap": summaries.tpsf_cap(features)}

    BUILD.mkdir(parents=True, exist_ok=True)
    SITE_DATA.mkdir(parents=True, exist_ok=True)
    compact = {"separators": (",", ":")}
    (BUILD / "parcels.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": features}, **compact))
    (SITE_DATA / "blocks.json").write_text(json.dumps(blocks, **compact))
    (SITE_DATA / "search.json").write_text(json.dumps(search, **compact))
    (SITE_DATA / "meta.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps({k: meta[k] for k in ("parcels", "blocks", "totals", "byKind")}), file=sys.stderr)
    print(json.dumps(meta["billByYear"]), file=sys.stderr)


if __name__ == "__main__":
    main()
