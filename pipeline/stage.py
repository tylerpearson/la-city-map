"""One county's stage: its adapter's records and shapes (counties.base.CountyInputs) turned into
region-scoped outputs under data/build/<id>/, which merge.py combines into site/data.

Writes (docs/county-architecture.md):
  build.json          the stage manifest
  parcels.ndjson      one Feature per drawn parcel, tiled by tiles.sh; props end in "rg"
  cells.ndjson        grid cells for low zooms (grid.GRIDS); props end in "rg"
  blocks/<zip>.json   block faces, one file per ZIP; each block ends in "rg"
  search.ndjson       one search entry per line, [street chars, *search_index.entry], region and area as names
  region.json         the region's meta.regions[] fields plus "areas" ({name: parcel count})
"""
import json
import math
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import blocks as block_files
import config
import counties
import grid
import parcels as parcel_records
import quality
import search_index
import shapes
import summaries

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / config.BUILD_DIR  # stages write BUILD/<id>/
COMPACT = {"separators": (",", ":")}


def log(start, msg):
    print(f"[{time.monotonic() - start:7.1f}s] {msg}", file=sys.stderr, flush=True)


def stage_dir(county_id):
    return BUILD / county_id


# ---------- passes over the inputs ----------

def check_config(cfg):
    """Refuse a CountyConfig the stage can't use: buckets must tile 0..9999 without gaps."""
    edges = [(lo, hi) for _, lo, hi in cfg.buckets]
    ok = edges and edges[0][0] == 0 and edges[-1][1] == 9999 and all(
        lo <= hi for lo, hi in edges) and all(a[1] + 1 == b[0] for a, b in zip(edges, edges[1:]))
    if not ok:
        raise SystemExit(f"{cfg.id}: buckets must run contiguously from 0 to 9999, got {cfg.buckets}")


def load_parcels(inputs, cfg, bbox):
    """Pass over the records: one Parcel per record (inside bbox, when given), keyed by pid, with
    burned lots marked (fire.py). A record with no center is returned apart, as {pid: record}, for
    footprints() to place by its shape (none with a bbox). Every record, inside the bbox or not,
    must be from cfg.roll_year."""
    other, example = 0, None
    out, unplaced = {}, {}
    for rec in inputs.records():
        if rec.roll_year != cfg.roll_year:
            other += 1
            example = example or f"parcel {rec.pid} roll year {rec.roll_year!r}"
        center = rec.center
        if bbox and not (center and bbox[0] <= center[0] <= bbox[2] and bbox[1] <= center[1] <= bbox[3]):
            continue
        if center is None:
            unplaced[rec.pid] = rec
            continue
        p = parcel_records.from_record(rec, cfg, inputs.perimeters)
        out[p.pid] = p
    if other:
        raise SystemExit(f"{other:,} {cfg.id} roll rows are from another roll year than {cfg.roll_year}"
                         f" (e.g. {example}); refetch")
    return out, unplaced


def footprints(inputs, parcels, unplaced, place):
    """First pass over the shapes: a footprint key per parcel that has a shape. A record with no
    center (`unplaced`) becomes a parcel here, at its shape's centroid: place(rec, center) -> Parcel."""
    keys = {}
    for pid, text in inputs.shapes():
        rec = unplaced.get(pid)
        if rec is None and pid not in parcels:
            continue
        geom = json.loads(text)
        keys[pid] = shapes.footprint_key(geom)
        if rec is not None:
            parcels[pid] = place(rec, shapes.ring_centroid(geom))
    return keys


def stack_condos(ordered, keys):
    """Condo units share one stacked polygon: draw each footprint once, for its first parcel in
    id order, with the number of parcels stacked on it. Returns the pids to draw."""
    owner_of, stacked = {}, Counter()
    for p in ordered:
        owner = owner_of.setdefault(keys[p.pid], p.pid)
        if owner != p.pid:
            stacked[owner] += 1
    drawn = set(owner_of.values())
    for p in ordered:
        if p.pid in stacked:
            p.props["units"] = stacked[p.pid] + 1
    return drawn


def write_parcel_features(inputs, path, ids, by_pid, drawn, region_id):
    """Second pass over the shapes: stream each drawn parcel's Feature to ndjson. Returns the
    drawn parcels' tpsf values."""
    tpsf = []
    with path.open("w") as out:
        for pid, text in inputs.shapes():
            if pid not in drawn:
                continue
            props = parcel_records.tile_props(by_pid[pid].props, region_id)
            if "tpsf" in props:
                tpsf.append(props["tpsf"])
            out.write(f'{{"type":"Feature","id":{ids[pid]},"geometry":{text},'
                      f'"properties":{json.dumps(props, **COMPACT)}}}\n')
    return tpsf


# ---------- writers ----------

def write_ndjson(path, rows):
    with path.open("w") as out:
        for row in rows:
            out.write(json.dumps(row, **COMPACT) + "\n")


def write_json_dir(directory, files):
    """Replace every .json in directory with files ({name: data}). Old files are unlinked before
    the new ones are written, so a hard link to an old file (merge.py) keeps the old contents."""
    directory.mkdir(parents=True, exist_ok=True)
    for old in directory.glob("*.json"):
        old.unlink()
    for name, data in files.items():
        (directory / f"{name}.json").write_text(json.dumps(data, **COMPACT))


def git(*args):
    try:
        return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True).stdout.strip()
    except OSError:  # no git, e.g. a stripped container
        return ""


def manifest(bbox, county_id=None):
    """Who built this data, from what (docs/county-architecture.md). A stage manifest also names
    its county."""
    now = datetime.now(timezone.utc)
    out = {"id": now.strftime("%Y%m%dT%H%M%SZ"),
           "dataVersion": int((ROOT / "DATA_VERSION").read_text()),
           "source": git("rev-parse", "--short", "HEAD") or None,
           "dirty": bool(git("status", "--porcelain", "--", "pipeline", "DATA_VERSION")),
           "builtAt": now.isoformat(timespec="seconds"),
           "bbox": list(bbox) if bbox else None}
    if county_id is not None:
        out["county"] = county_id
    return out


def center_bbox(parcels):
    """[w, s, e, n] over the parcels' centers, floored and ceiled to 4 decimals (None when none)."""
    centers = [p.center for p in parcels if p.center]
    if not centers:
        return None
    lons, lats = [c[0] for c in centers], [c[1] for c in centers]
    down, up = (lambda v: math.floor(v * 1e4) / 1e4), (lambda v: math.ceil(v * 1e4) / 1e4)
    return [down(min(lons)), down(min(lats)), up(max(lons)), up(max(lats))]


# ---------- the stage ----------

def run_stage(county, bbox=None, store=None):
    """Build data/build/<id>/ for `county` (counties.base.County). Returns the region record."""
    cfg = county.config
    check_config(cfg)
    build_info = manifest(bbox, cfg.id)
    start = time.monotonic()
    inputs = county.open(store)
    out_dir = stage_dir(cfg.id)

    by_pid, unplaced = load_parcels(inputs, cfg, bbox)
    log(start, f"{cfg.id} roll: {len(by_pid) + len(unplaced):,} parcels, {len(unplaced):,} with no roll center")
    keys = footprints(inputs, by_pid, unplaced,
                      lambda rec, center: parcel_records.from_record(rec, cfg, inputs.perimeters, center))
    del unplaced
    by_pid = {pid: p for pid, p in by_pid.items() if pid in keys}  # only parcels with a shape
    if len(by_pid) >= counties.ID_SPAN:
        raise SystemExit(f"{cfg.id}: {len(by_pid):,} parcels overflow the region's id range")
    if bbox is None and len(by_pid) < cfg.min_parcels:
        raise SystemExit(f"{cfg.id}: {len(by_pid):,} parcels have a shape, fewer than min_parcels "
                         f"{cfg.min_parcels:,}. Check the fetch, or lower min_parcels in the county's config.py "
                         "if the roll really shrank.")
    log(start, f"shapes: {len(by_pid):,} parcels have one")
    for p in by_pid.values():
        p.area = inputs.areas.at(p.center)
    log(start, f"area: {sum(p.area is None for p in by_pid.values()):,} parcels outside every area")
    burned = Counter(p.props["burned"] for p in by_pid.values() if "burned" in p.props)
    log(start, "fire: burned lots " + (", ".join(f"{name} {n:,}" for name, n in sorted(burned.items())) or "none"))

    market = parcel_records.MarketEstimator(by_pid.values(), cfg)
    for p in by_pid.values():
        market.apply(p)
    log(start, f"market: {market.count:,} comps, {market.non_market:,} recent base years not at market")
    # Before anything reads the estimates: condos, blocks, cells, search and meta.
    flags = quality.flag(by_pid.values(), cfg)
    few = quality.few_comps(by_pid.values())
    log(start, "quality: no estimate for " + ", ".join(f"{flags[k]:,} ({k})" for k in quality.REASONS)
        + f"; {few:,} priced from fewer than {config.COMPS_K} sales")
    exempt = Counter(p.props["ex"] for p in by_pid.values() if "ex" in p.props)
    log(start, f"exempt: {exempt[parcel_records.EXEMPT]:,} exempt, "
               f"{exempt[parcel_records.MAY_BE_EXEMPT]:,} may be exempt")

    # Public ids are opaque sequence numbers, never the roll's parcel id.
    ordered = sorted(by_pid.values(), key=lambda p: p.sort_key)
    ids = {p.pid: cfg.id_base + i for i, p in enumerate(ordered, start=1)}
    drawn = stack_condos(ordered, keys)
    del keys

    # Block faces need MIN_HOUSES houses; a house on a shorter face keeps no block key, so the
    # site never links to a block that has no file.
    faces = block_files.block_faces(ordered, cfg)
    for p in ordered:
        if p.props.get("blk") not in faces:
            p.props.pop("blk", None)

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "build.json").write_text(json.dumps(build_info, indent=1))
    tpsf = write_parcel_features(inputs, out_dir / "parcels.ndjson", ids, by_pid, drawn, cfg.id)
    inputs.close()
    log(start, f"parcels.ndjson: {len(drawn):,} features")

    write_ndjson(out_dir / "cells.ndjson", grid.cell_features(ordered, cfg))
    log(start, "cells.ndjson")

    write_json_dir(out_dir / "blocks", block_files.by_zip(faces))
    log(start, f"blocks: {len(faces):,} faces")

    entries = 0
    with (out_dir / "search.ndjson").open("w") as out:
        for chars, entry in search_index.keyed(ordered, cfg.id):
            out.write(json.dumps([chars, *entry], **COMPACT) + "\n")
            entries += 1
    log(start, f"search: {entries:,} addresses")

    house_parcels = [p for p in ordered if p.props["kind"] == "h"]
    houses = [p.props for p in house_parcels]
    region = {"id": cfg.id, "name": cfg.name,
              "rollYear": cfg.roll_year, "fiscalYear": cfg.fiscal_year,
              "recentSaleFrom": cfg.recent_sale_from, "preYear": cfg.pre_year, "yearFloor": cfg.year_floor,
              "baseYearEstimated": cfg.base_year_estimated, "bbox": center_bbox(ordered),
              "comps": market.count, "parcels": len(drawn), "blocks": len(faces), "burned": sum(burned.values()),
              "totals": summaries.gap_totals(house_parcels),
              "premium": block_files.premium(house_parcels, cfg),
              "breakdown": summaries.breakdown(houses),
              "quality": {"nonMarket": market.non_market, "fewComps": few,
                          **{k: flags[k] for k in quality.REASONS}},
              "billByYear": summaries.bill_by_bucket(house_parcels, cfg.buckets),
              "byKind": summaries.by_kind(ordered, cfg),
              "tpsfCap": summaries.tpsf_cap(tpsf),
              "areas": dict(Counter(p.area for p in ordered if p.area))}
    (out_dir / "region.json").write_text(json.dumps(region, indent=1))
    log(start, "region.json")
    print(json.dumps({k: region[k] for k in ("id", "parcels", "blocks", "totals", "byKind")}), file=sys.stderr)
    return region
