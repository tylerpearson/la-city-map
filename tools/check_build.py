"""Check that site/data/ is complete, is one full multi-region build matching the code at HEAD, that
its regions are the site's (site/content/regions.json), and that each region's tour
(site/content/<id>/tour.json) names only that region's blocks.

Usage: python3 -I tools/check_build.py <site/data dir> <DATA_VERSION at HEAD>

Prints each problem and exits 1 when there is one; a dirty build only warns. tools/deploy.sh
runs this before it deploys ("Build manifest" in docs/county-architecture.md).
"""
import json
import sys
from collections import Counter
from pathlib import Path


# fairness.json is checked below, with its build id.
REQUIRED = ("meta.json", "cells.pmtiles", "parcels/index.json", "search/index.json", "tracts.geojson")


def missing_files(data):
    """Required files, and every archive and search shard the indexes name, that are absent."""
    gone = [f for f in REQUIRED if not (data / f).is_file() or not (data / f).stat().st_size]
    if gone:
        return gone
    want = [f"parcels/{a}.pmtiles" for a in json.loads((data / "parcels/index.json").read_text())["archives"]]
    want += [f"search/{s}.json" for s in json.loads((data / "search/index.json").read_text())["shards"]]
    return [w for w in want if not (data / w).is_file()]


def read_build(path):
    """The `build` field of a JSON file (None when it has none)."""
    return json.loads(path.read_text()).get("build")


def tour_errors(data, region_id):
    """Problems with one region's tour (site/content/<id>/tour.json, beside `data`): every stop
    must name, by its exact key, a block this build has, in that region, with no burned lot on it
    (its story is the fire, not the stop's)."""
    rel = f"content/{region_id}/tour.json"
    path = data.parent / rel
    try:
        keys = [str(stop["block"]) for stop in json.loads(path.read_text())["stops"]]
    except (OSError, ValueError, KeyError, TypeError):
        return [f"{rel} is missing or is not {{stops: [{{block, ...}}]}}"]
    errors = []
    for key in keys:
        name = f"blocks/{key.rsplit('-', 1)[-1]}.json"
        zip_file = data / name
        block = json.loads(zip_file.read_text()).get(key) if zip_file.is_file() else None
        if block is None:
            errors.append(f"tour stop {key} is not in {name}; fix site/{rel} or the build")
        elif block.get("rg") != region_id:
            errors.append(f"tour stop {key} is in region {block.get('rg')!r}, not {region_id}; fix site/{rel}")
        elif any(house.get("burned") for house in block.get("houses", [])):
            errors.append(f"tour stop {key} has a burned lot; pick another block in site/{rel}")
    return errors


def region_errors(data, meta):
    """Problems with the build's regions: meta.regions must be content/regions.json's regions, in
    its order, each with parcels and in the merged manifest; fairness.json and tracts.geojson must
    cover each; and each region's tour must check out."""
    try:
        want = [str(r["id"]) for r in json.loads((data.parent / "content/regions.json").read_text())["regions"]]
    except (OSError, ValueError, KeyError, TypeError):
        return ["content/regions.json is missing or is not {regions: [{id, ...}]}"]
    regions = meta.get("regions") or []
    got = [r.get("id") for r in regions]
    if got != want:
        return [f"meta.json regions are {got}, content/regions.json lists {want}; rerun build.py --merge"]
    errors = [f"region {r['id']} has no parcels" for r in regions if not r.get("parcels")]
    staged = (meta.get("build") or {}).get("regions") or {}
    errors += [f"the build manifest has no {rid} stage" for rid in want if rid not in staged]
    fairness = data / "fairness.json"
    if fairness.is_file():
        covered = json.loads(fairness.read_text()).get("regions") or {}
        errors += [f"fairness.json has no {rid} region; rerun pipeline/fairness.py" for rid in want if rid not in covered]
    tracts = Counter(f.get("properties", {}).get("rg")
                     for f in json.loads((data / "tracts.geojson").read_text()).get("features", []))
    errors += [f"tracts.geojson has no {rid} tract; rerun census.py --county {rid} and fairness.py"
               for rid in want if not tracts[rid]]
    for rid in want:
        errors += tour_errors(data, rid)
    return errors


def check(data, want):
    """(errors, warnings) for the site/data directory `data` against DATA_VERSION `want`."""
    errors, warnings = [], []
    missing = missing_files(data)
    if missing:
        more = f" and {len(missing) - 20} more" if len(missing) > 20 else ""
        return [f"site/data is missing {', '.join(missing[:20])}{more}; run the pipeline"], warnings
    meta_path = data / "meta.json"
    meta = json.loads(meta_path.read_text())
    build = meta.get("build")
    if not build:
        return ["meta.json has no build manifest; rerun pipeline/build.py"], warnings
    bid = build["id"]
    if build.get("bbox") is not None:
        errors.append(f"meta.json was built with --limit-bbox {build['bbox']}; run a full build")
    if build.get("dataVersion") != want:
        errors.append(f"dataVersion {build.get('dataVersion')} in meta.json but DATA_VERSION at HEAD is {want}")
    parcels = read_build(data / "parcels/index.json")
    if parcels != bid:
        errors.append(f"parcels/index.json is from build {parcels}, meta.json from build {bid}; rerun pipeline/tiles.sh")
    fairness = data / "fairness.json"
    got = read_build(fairness) if fairness.is_file() else "none (file missing)"
    if got != bid:
        errors.append(f"fairness.json is from build {got}, meta.json from build {bid}; rerun pipeline/fairness.py")
    built = meta_path.stat().st_mtime
    mtime = lambda name: (data / name).stat().st_mtime
    for name, fix in (("cells.pmtiles", "pipeline/tiles.sh"), ("tracts.geojson", "pipeline/fairness.py")):
        if mtime(name) <= built:
            errors.append(f"{name} is older than meta.json; rerun {fix}")
    errors += region_errors(data, meta)
    if build.get("dirty"):
        warnings.append(f"build {bid} was made with uncommitted pipeline changes on {build.get('source')}")
    return errors, warnings


def main(argv):
    errors, warnings = check(Path(argv[1]), int(argv[2]))
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    for e in errors:
        print(e, file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
