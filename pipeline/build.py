"""Turn the downloaded roll and shapes (config.STORE) into the site's data files.

Usage: python3 -I pipeline/build.py [--limit-bbox=W,S,E,N] [--store PATH]

Writes (see docs/county-architecture.md):
  data/build/parcels.ndjson      one Feature per drawn parcel, tiled by tiles.sh
  data/build/cells.ndjson        grid cells for low zooms, 2 km to 62.5 m by zoom (grid.GRIDS)
  site/data/blocks/<zip>.json    block faces, one file per ZIP
  site/data/search/<shard>.json  address index, one file per street-name prefix
  site/data/search/index.json    the shard list and the area names search entries cite
  site/data/meta.json            build manifest, area, roll year, county-wide summaries
  data/build/build.json          the build manifest alone, read by split_tiles.py and fairness.py

--limit-bbox keeps only parcels whose roll center falls inside the box, for quick dev runs
(write it with "=", since the box starts with a minus sign: --limit-bbox=-118.24,34.12,-118.18,34.15).
"""
import argparse
import json
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import areas as area_names  # noqa: E402
import blocks as block_files  # noqa: E402
import config  # noqa: E402
import fire  # noqa: E402
import grid  # noqa: E402
import parcels as parcel_records  # noqa: E402
import quality  # noqa: E402
import search_index  # noqa: E402
import shapes  # noqa: E402
import summaries  # noqa: E402
import tra  # noqa: E402
from county_store import Store  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BUILD, SITE_DATA = ROOT / "data/build", ROOT / "site/data"
COMPACT = {"separators": (",", ":")}


def log(start, msg):
    print(f"[{time.monotonic() - start:7.1f}s] {msg}", file=sys.stderr, flush=True)


# ---------- passes over the store ----------

def load_perimeters():
    path = ROOT / config.FIRE_FILE
    if not path.is_file():
        raise SystemExit(f"{config.FIRE_FILE} is missing: run python3 -I pipeline/fetch.py --only fires")
    return fire.Perimeters.load(path)


def load_areas():
    path = ROOT / config.AREAS_FILE
    if not path.is_file():
        raise SystemExit(f"{config.AREAS_FILE} is missing: run python3 -I pipeline/fetch.py --only areas")
    return area_names.Areas.load(path)


def load_parcels(store, rates, bbox, perimeters=None):
    """Pass over the roll: one Parcel per row (inside bbox, when given), keyed by AIN, with burned
    lots marked (fire.py). A row the roll gives no center is returned apart, as {AIN: row}, for
    footprints() to place by its shape (none with a bbox). Every row, inside the bbox or not, must
    be from config.ROLL_YEAR."""
    year, other, example = str(config.ROLL_YEAR), 0, None
    out, unplaced = {}, {}
    for row in store.roll():
        if str(row.get("RollYear")) != year:  # a missing RollYear is "None", a mismatch
            other += 1
            example = example or f"AIN {row.get('AIN')} RollYear {row.get('RollYear')!r}"
        center = parcel_records.roll_center(row)
        if bbox and not (center and bbox[0] <= center[0] <= bbox[2] and bbox[1] <= center[1] <= bbox[3]):
            continue
        if center is None:
            unplaced[row["AIN"]] = row
            continue
        p = parcel_records.from_row(row, rates, perimeters)
        out[p.ain] = p
    if other:
        raise SystemExit(f"{other:,} roll rows are from another roll year than config.ROLL_YEAR={config.ROLL_YEAR}"
                         f" (e.g. {example}); refetch the store")
    return out, unplaced


def footprints(store, parcels, unplaced, place):
    """First pass over the shapes: a footprint key per parcel that has a shape. A roll row with no
    center (`unplaced`) becomes a parcel here, at its shape's centroid: place(row, center) -> Parcel."""
    keys = {}
    for ain, text in store.shapes():
        row = unplaced.get(ain)
        if row is None and ain not in parcels:
            continue
        geom = json.loads(text)
        keys[ain] = shapes.footprint_key(geom)
        if row is not None:
            parcels[ain] = place(row, shapes.ring_centroid(geom))
    return keys


def stack_condos(ordered, keys):
    """Condo units share one stacked polygon: draw each footprint once, for its first parcel in
    id order, with the number of parcels stacked on it. Returns the AINs to draw."""
    owner_of, stacked = {}, Counter()
    for p in ordered:
        owner = owner_of.setdefault(keys[p.ain], p.ain)
        if owner != p.ain:
            stacked[owner] += 1
    drawn = set(owner_of.values())
    for p in ordered:
        if p.ain in stacked:
            p.props["units"] = stacked[p.ain] + 1
    return drawn


def write_parcel_features(store, path, ids, by_ain, drawn):
    """Second pass over the shapes: stream each drawn parcel's Feature to ndjson. Returns the
    drawn parcels' tpsf values."""
    tpsf = []
    with path.open("w") as out:
        for ain, text in store.shapes():
            if ain not in drawn:
                continue
            props = parcel_records.tile_props(by_ain[ain].props)
            if "tpsf" in props:
                tpsf.append(props["tpsf"])
            out.write(f'{{"type":"Feature","id":{ids[ain]},"geometry":{text},'
                      f'"properties":{json.dumps(props, **COMPACT)}}}\n')
    return tpsf


# ---------- writers ----------

def write_ndjson(path, features):
    with path.open("w") as out:
        for f in features:
            out.write(json.dumps(f, **COMPACT) + "\n")


def write_json_dir(directory, files):
    """Replace every .json in directory with files ({name: data})."""
    directory.mkdir(parents=True, exist_ok=True)
    for old in directory.glob("*.json"):
        old.unlink()
    for name, data in files.items():
        (directory / f"{name}.json").write_text(json.dumps(data, **COMPACT))


def manifest(bbox):
    """Who built this data, from what, and for what area (docs/county-architecture.md)."""
    now = datetime.now(timezone.utc)

    def git(*args):
        try:
            return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True).stdout.strip()
        except OSError:  # no git, e.g. a stripped container
            return ""

    return {"id": now.strftime("%Y%m%dT%H%M%SZ"),
            "dataVersion": int((ROOT / "DATA_VERSION").read_text()),
            "source": git("rev-parse", "--short", "HEAD") or None,
            "dirty": bool(git("status", "--porcelain", "--", "pipeline", "DATA_VERSION")),
            "builtAt": now.isoformat(timespec="seconds"),
            "bbox": list(bbox) if bbox else None}


# ---------- main ----------

def parse_args(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit-bbox", metavar="W,S,E,N",
                    type=lambda s: tuple(float(v) for v in s.split(",")))
    ap.add_argument("--store", type=Path, default=ROOT / config.STORE)
    args = ap.parse_args(argv)
    if args.limit_bbox and len(args.limit_bbox) != 4:
        ap.error("--limit-bbox takes four numbers: W,S,E,N")
    return args


def main(argv=None):
    args = parse_args(argv)
    build_info = manifest(args.limit_bbox)
    start = time.monotonic()
    rates = tra.load_rates(ROOT / config.TRA_FILE)
    perimeters = load_perimeters()
    areas = load_areas()
    store = Store(args.store)

    by_ain, unplaced = load_parcels(store, rates, args.limit_bbox, perimeters)
    log(start, f"roll: {len(by_ain) + len(unplaced):,} parcels, {len(unplaced):,} with no roll center")
    keys = footprints(store, by_ain, unplaced,
                      lambda row, center: parcel_records.from_row(row, rates, perimeters, center))
    del unplaced
    by_ain = {ain: p for ain, p in by_ain.items() if ain in keys}  # only parcels with a shape
    log(start, f"shapes: {len(by_ain):,} parcels have one")
    for p in by_ain.values():
        p.area = areas.at(p.center)
    log(start, f"area: {sum(p.area is None for p in by_ain.values()):,} parcels outside every area")
    burned = Counter(p.props["burned"] for p in by_ain.values() if "burned" in p.props)
    log(start, "fire: burned lots " + ", ".join(f"{name} {burned[name]:,}" for name in config.FIRES.values()))

    market = parcel_records.MarketEstimator(by_ain.values())
    for p in by_ain.values():
        market.apply(p)
    log(start, f"market: {market.count:,} comps, {market.non_market:,} recent base years not at market")
    # Before anything reads the estimates: condos, blocks, cells, search and meta.
    flags = quality.flag(by_ain.values())
    log(start, "quality: no estimate for " + ", ".join(f"{flags[k]:,} ({k})" for k in quality.REASONS))

    # Public ids are opaque sequence numbers, never the AIN.
    ordered = sorted(by_ain.values(), key=lambda p: p.sort_key)
    ids = {p.ain: i for i, p in enumerate(ordered, start=1)}
    drawn = stack_condos(ordered, keys)
    del keys

    # Block faces need MIN_HOUSES houses; a house on a shorter face keeps no block key, so the
    # site never links to a block that has no file.
    faces = block_files.block_faces(ordered)
    for p in ordered:
        if p.props.get("blk") not in faces:
            p.props.pop("blk", None)

    BUILD.mkdir(parents=True, exist_ok=True)
    (BUILD / "build.json").write_text(json.dumps(build_info, indent=1))
    SITE_DATA.mkdir(parents=True, exist_ok=True)
    tpsf = write_parcel_features(store, BUILD / "parcels.ndjson", ids, by_ain, drawn)
    store.close()
    log(start, f"parcels.ndjson: {len(drawn):,} features")

    write_ndjson(BUILD / "cells.ndjson", grid.cell_features(ordered))
    log(start, "cells.ndjson")

    write_json_dir(SITE_DATA / "blocks", block_files.by_zip(faces))
    log(start, f"blocks: {len(faces):,} faces")

    names, area_ids = area_names.ids(Counter(p.area for p in ordered if p.area))
    shards = search_index.shards(ordered, area_ids)
    write_json_dir(SITE_DATA / "search", shards)
    (SITE_DATA / "search/index.json").write_text(json.dumps({"shards": sorted(shards), "areas": names}, **COMPACT))
    log(start, f"search: {sum(map(len, shards.values())):,} addresses in {len(shards)} shards")

    records = [p.props for p in ordered]
    house_parcels = [p for p in ordered if p.props["kind"] == "h"]
    houses = [p.props for p in house_parcels]
    meta = {"build": build_info,
            "area": {k: config.AREA[k] for k in ("name", "center", "zoom")},
            "rollYear": config.ROLL_YEAR, "fiscalYear": config.FISCAL_YEAR,
            "recentSaleFrom": config.RECENT_SALE_FROM, "preYear": config.PRE_YEAR, "comps": market.count,
            "parcels": len(drawn), "blocks": len(faces),
            "totals": summaries.gap_totals(house_parcels),
            "premium": block_files.premium(house_parcels),
            "breakdown": summaries.breakdown(houses),
            "quality": {"nonMarket": market.non_market, **{k: flags[k] for k in quality.REASONS}},
            "billByYear": summaries.bill_by_bucket(houses),
            "byKind": summaries.by_kind(records),
            "tpsfCap": summaries.tpsf_cap(tpsf)}
    (SITE_DATA / "meta.json").write_text(json.dumps(meta, indent=1))
    log(start, "meta.json")
    print(json.dumps({k: meta[k] for k in ("parcels", "blocks", "totals", "byKind")}), file=sys.stderr)


if __name__ == "__main__":
    main()
