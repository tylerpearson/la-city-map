"""Combine the county stages (data/build/<id>/, stage.py) into the site's data.

Writes:
  site/data/meta.json            {"build": the merged manifest, "regions": [region.json minus "areas"]}
  site/data/blocks/<rg>/<zip>.json  each stage's block files under its region, hard-linked (copied
                                 when linking fails). Regions can share a ZIP (San Bernardino and
                                 LA do), so a block is named by its region and key together.
  site/data/search/<shard>.json  every stage's search entries, sharded together (search_index)
  site/data/search/index.json    the shard list, and the region ids and area names entries cite
  data/build/build.json          the merged manifest, read by split_tiles.py, tiles.sh and fairness.py
"""
import json
import os
import shutil
import sys
from collections import Counter

import config
import search_index
import stage

ROOT = stage.ROOT
SITE_DATA = ROOT / "site/data"
COMPACT = {"separators": (",", ":")}


def ids(counts):
    """(names, {name: index}) for {name: parcel count}: most parcels first, then by name, so the
    names search entries cite most often get the shortest ids."""
    names = sorted(counts, key=lambda n: (-counts[n], n))
    return names, {n: i for i, n in enumerate(names)}


def read_stage(county_id, want_version):
    """(build.json, region.json) of one stage; SystemExit when it is missing or from another
    DATA_VERSION."""
    d = stage.stage_dir(county_id)
    try:
        info = json.loads((d / "build.json").read_text())
        region = json.loads((d / "region.json").read_text())
    except (OSError, ValueError):
        raise SystemExit(f"no complete {county_id} stage in {d}: "
                         f"run python3 -I pipeline/build.py --county {county_id}")
    if info.get("dataVersion") != want_version:
        raise SystemExit(f"the {county_id} stage is dataVersion {info.get('dataVersion')}, DATA_VERSION is "
                         f"{want_version}: rebuild it")
    if region.get("id") != county_id:
        raise SystemExit(f"{d}/region.json is for {region.get('id')!r}")
    return info, region


def id_range(county_id):
    """(lowest, highest) feature id in a stage's parcels.ndjson."""
    lo = hi = None
    with (stage.stage_dir(county_id) / "parcels.ndjson").open() as f:
        for line in f:
            i = int(line[line.index('"id":') + 5:line.index(',"geometry"')])
            lo = i if lo is None else min(lo, i)
            hi = i if hi is None else max(hi, i)
    return lo, hi


def block_files(region_ids):
    """{(region, ZIP): its stage's block file} over the stages, in region order. Block files are
    region-scoped, so two regions may each have a ZIP's file; each (region, ZIP) has one."""
    return {(rid, path.stem): path for rid in region_ids
            for path in sorted((stage.stage_dir(rid) / "blocks").glob("*.json"))}


def check_disjoint(region_ids):
    """Refuse a region listed twice, a stage block file whose blocks are another region's, and
    stages whose feature id ranges overlap. A block is named by (region, key), and its key ends in
    its ZIP, so distinct (region, ZIP) files mean distinct blocks."""
    repeated = sorted(r for r, n in Counter(region_ids).items() if n > 1)
    if repeated:
        raise SystemExit(f"regions listed more than once: {', '.join(repeated)}")
    for (rid, zip5), path in block_files(region_ids).items():
        for key, block in json.loads(path.read_text()).items():
            if block.get("rg") != rid or not key.endswith(f"-{zip5}"):
                raise SystemExit(f"{path}: block {key} (region {block.get('rg')!r}) does not belong in "
                                 f"blocks/{rid}/{zip5}.json")
    ranges = [(id_range(rid), rid) for rid in region_ids]
    spans = sorted((r, rid) for r, rid in ranges if r[0] is not None)
    for (a, ra), (b, rb) in zip(spans, spans[1:]):
        if b[0] <= a[1]:
            raise SystemExit(f"the {ra} and {rb} stages' feature ids overlap ({a}, {b})")


def link_blocks(region_ids):
    """Replace site/data/blocks/ with each stage's block files at blocks/<rg>/<zip>.json."""
    out = SITE_DATA / "blocks"
    if out.exists():
        shutil.rmtree(out)
    files = block_files(region_ids)
    for (rid, zip5), path in files.items():
        target = out / rid / f"{zip5}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(path, target)
        except OSError:
            shutil.copyfile(path, target)
    return len(files)


def merge_search(region_ids, regions):
    """Shard every stage's search.ndjson together, in region order, with region and area names
    as ids: index.json "regions" lists the region ids in merge order, "areas" the area names."""
    counts = Counter()
    for region in regions:
        counts.update(region["areas"])
    names, area_ids = ids(counts)
    region_index = {rid: i for i, rid in enumerate(region_ids)}

    def keyed():
        for rid in region_ids:
            with (stage.stage_dir(rid) / "search.ndjson").open() as f:
                for line in f:
                    chars, *entry = json.loads(line)
                    if entry[search_index.RG] != rid:
                        raise SystemExit(f"the {rid} stage's search.ndjson has a {entry[search_index.RG]!r} entry")
                    yield chars, search_index.to_ids(entry, region_index, area_ids)

    shards = search_index.shards(keyed())
    stage.write_json_dir(SITE_DATA / "search", shards)
    index = {"shards": sorted(shards), "regions": list(region_ids), "areas": names}
    (SITE_DATA / "search/index.json").write_text(json.dumps(index, **COMPACT))
    return sum(map(len, shards.values())), len(shards)


def merged_manifest(infos):
    """The site build's manifest: its own id and source, plus each stage's."""
    out = stage.manifest(None)
    out["dirty"] = out["dirty"] or any(i.get("dirty") for i in infos.values())
    boxes = {rid: i.get("bbox") for rid, i in infos.items()}
    out["bbox"] = None if all(b is None for b in boxes.values()) else boxes
    out["regions"] = {rid: {"stage": i["id"], "source": i.get("source"), "dirty": i.get("dirty")}
                      for rid, i in infos.items()}
    return out


def merge(region_ids=config.REGIONS):
    """Merge the stages of `region_ids`, in that order, into site/data. Returns meta.json's data."""
    region_ids = tuple(region_ids)
    want = int((ROOT / "DATA_VERSION").read_text())
    infos, regions = {}, []
    for rid in region_ids:
        infos[rid], region = read_stage(rid, want)
        regions.append(region)
    check_disjoint(region_ids)

    build_info = merged_manifest(infos)
    blocks = link_blocks(region_ids)
    print(f"blocks: {blocks:,} region ZIP files", file=sys.stderr)
    entries, n_shards = merge_search(region_ids, regions)
    print(f"search: {entries:,} addresses in {n_shards} shards", file=sys.stderr)

    meta = {"build": build_info, "regions": [{k: v for k, v in r.items() if k != "areas"} for r in regions]}
    (SITE_DATA / "meta.json").write_text(json.dumps(meta, indent=1))
    (stage.BUILD / "build.json").write_text(json.dumps(build_info, indent=1))
    print(f"meta.json: build {build_info['id']}, regions {', '.join(region_ids)}", file=sys.stderr)
    return meta
