"""Check that site/data/ is complete, is one full multi-region build matching the code at HEAD, that
its regions are the site's (site/content/regions.json), and that each region's tour
(site/content/<id>/tour.json) names only that region's blocks; that each region's figures are
plausible and each county with a validate.py passed it for the deployed stage; and that public
block and search files hold only allowlisted keys, and they and the tiles' parcel props
(<build dir>/<id>/parcels.ndjson) nothing shaped like a parcel number.

Usage: python3 -I tools/check_build.py <site/data dir> <DATA_VERSION at HEAD> [--accept ID[,ID]]
       [--build-dir DIR]

Prints each problem and exits 1 when there is one; a dirty build only warns, as do an accepted
region's figure and validation failures. tools/deploy.sh runs this before it deploys ("Build
manifest" in docs/county-architecture.md).
"""
import argparse
import importlib.util
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import blocks  # noqa: E402
import config  # noqa: E402
import counties  # noqa: E402
import parcels  # noqa: E402
import quality  # noqa: E402
import search_index  # noqa: E402

BUILD_DIR = Path(__file__).resolve().parent.parent / config.BUILD_DIR


# fairness.json is checked below, with its build id.
REQUIRED = ("meta.json", "cells.pmtiles", "parcels/index.json", "search/index.json", "tracts.geojson")

# Each county declares its parcel number's shape (CountyConfig.pid_shape), and a region's public
# strings are checked against its own: an LA unit number of eight digits is not an SJ parcel
# number, and SF's 7-character block-lot numbers would match LA addresses. SF is also checked
# exactly by counties/sf/validate.py (pidScan), required below. Area names, shared by every region
# in search/index.json, are checked against every region's shape.
# An integer of 8 digits or more is parcel-number-shaped in any region, except in a dollar prop
# (parcels.DOLLAR_PROPS): a large building's taxable value runs to 10 digits. Feature ids (up to 9
# digits) are the tiles' feature ids, never a prop.
PARCEL_DIGITS = 8

# Slugs: block keys and the `blk` prop that names one, hyphen-joined words ending in the hundred,
# side and ZIP. A slug's hyphens are its own, so a parcel number in one is either written whole
# ("1234567890") or with every hyphen ("apn-1234-567-890"); its mixed forms would read a street
# number and hundred ("hwy-395-12300", San Joaquin's 3-3-2) as a parcel number.
SLUG_FIELDS = frozenset({"blk"})

# Bands for a region's published figures (meta.regions[]), as ratios that hold for any California
# county; meanValue is the one absolute, a statewide band that catches every dollar figure being
# rescaled together. LA and SF on the 2026 roll sit well inside each band (LA, SF in each comment).
PLAUSIBLE = {
    "rate": (0.0095, 0.025),       # bill at market / market value: 1% levy plus local debt (.0118, .0118)
    "priced": (0.95, 1.05),        # houses with an estimate / houses (.9994, .9994)
    "paidShare": (0.25, 0.90),     # bills paid / bills at market: long-held houses pay well under (.54, .54)
    "comps": (0.005, 0.30),        # recent market sales / houses: recent buyers are a minority (.073, .033)
    "over": (0.0, 0.30),           # houses paying over market / houses (.058, .114)
    "noEstimate": (0.0, 0.05),     # houses flagged with no estimate / houses (.0018, .0009)
    "premium": (1.2, 50),          # newcomer / longtime median tax per sq ft (5.87, 3.96)
    "billRise": (1.5, 100),        # newest / oldest base-year bucket's median bill (10.0, 3.8)
    "meanValue": (50e3, 20e6),     # market value per house, dollars ($1.29M, $1.94M)
}

# The most problems of one kind a message lists before "... and N more".
LIST_MAX = 20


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
        name = f"blocks/{region_id}/{key.rsplit('-', 1)[-1]}.json"
        zip_file = data / name
        block = json.loads(zip_file.read_text()).get(key) if zip_file.is_file() else None
        if block is None:
            errors.append(f"tour stop {key} is not in {name}; fix site/{rel} or the build")
        elif block.get("rg") != region_id:
            errors.append(f"tour stop {key} is in region {block.get('rg')!r}, not {region_id}; fix site/{rel}")
        elif any(house.get("burned") for house in block.get("houses", [])):
            errors.append(f"tour stop {key} has a burned lot; pick another block in site/{rel}")
    return errors


def region_list_error(data, meta):
    """The problem with the build's region list, or None: meta.regions must be
    content/regions.json's regions, in its order."""
    try:
        want = [str(r["id"]) for r in json.loads((data.parent / "content/regions.json").read_text())["regions"]]
    except (OSError, ValueError, KeyError, TypeError):
        return "content/regions.json is missing or is not {regions: [{id, ...}]}"
    got = [r.get("id") for r in meta.get("regions") or []]
    if got != want:
        return f"meta.json regions are {got}, content/regions.json lists {want}; rerun build.py --merge"
    return None


def region_errors(data, meta):
    """Problems with the build's regions, once their list is right (region_list_error): each must
    have parcels and be in the merged manifest; fairness.json and tracts.geojson must cover each;
    and each region's tour must check out."""
    regions = meta["regions"]
    want = [r["id"] for r in regions]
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
    searched = json.loads((data / "search/index.json").read_text()).get("regions")
    if searched != want:
        errors.append(f"search/index.json regions are {searched}, meta.json lists {want}; rerun build.py --merge")
    for rid in want:
        errors += tour_errors(data, rid)
    return errors


def _ratio(num, den):
    return num / den if isinstance(num, (int, float)) and isinstance(den, (int, float)) and den else None


def region_stats(region):
    """{name: value} for each PLAUSIBLE ratio of one meta.regions[] entry; None when a figure is
    missing or a denominator is zero. premium is left out when the region has none."""
    totals = region.get("totals") or {}
    houses = ((region.get("byKind") or {}).get("h") or {}).get("count")
    counts = region.get("quality")  # quality.REASONS counts, and counts of houses that keep an estimate
    flagged = sum(counts.get(k, 0) for k in quality.REASONS) if isinstance(counts, dict) else None
    medians = [m for m in ((region.get("billByYear") or {}).get("median") or []) if m is not None]
    stats = {
        "rate": _ratio(totals.get("atMarket"), totals.get("marketValue")),
        "priced": _ratio(totals.get("houses"), houses),
        "paidShare": _ratio(totals.get("paid"), totals.get("atMarket")),
        "comps": _ratio(region.get("comps"), houses),
        "over": _ratio((totals.get("over") or {}).get("houses"), totals.get("houses")),
        "noEstimate": _ratio(flagged, houses),
        "billRise": _ratio(medians[-1], medians[0]) if medians else None,
        "meanValue": _ratio(totals.get("marketValue"), totals.get("houses")),
    }
    if region.get("premium") is not None:
        stats["premium"] = _ratio(region["premium"].get("new"), region["premium"].get("old"))
    return {name: stats[name] for name in PLAUSIBLE if name in stats}


def stats_errors(region):
    """One message per PLAUSIBLE ratio of a region that can't be computed or is outside its band."""
    rid = region.get("id")
    errors = []
    for name, value in region_stats(region).items():
        lo, hi = PLAUSIBLE[name]
        if value is None:
            errors.append(f"region {rid}: {name} can't be computed from meta.json")
        elif not lo <= value <= hi:
            errors.append(f"region {rid}: {name} {value:.4g} is outside {lo:g}-{hi:g}; "
                          f"check the build, or deploy with PROP13_ACCEPT={rid}")
    return errors


def has_validate(rid):
    """Whether county `rid` ships a validate.py (False for an id with no county package)."""
    try:
        return importlib.util.find_spec(f"counties.{rid}.validate") is not None
    except ModuleNotFoundError:
        return False


def region_validation_errors(rid, stage, build_dir):
    """Problems with region `rid`'s validation when its county ships a validate.py:
    build_dir/<id>/validation.json must exist, be for `stage` and have every check true."""
    if not has_validate(rid):
        return []
    try:
        report = json.loads((Path(build_dir) / rid / "validation.json").read_text())
        got, checks = report["build"], report["checks"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return [f"no {rid} validation; run python3 -I pipeline/counties/{rid}/validate.py"]
    if got != stage:
        return [f"{rid} validation is from stage {got}, the build has stage {stage}; rerun validate.py"]
    failed = [name for name, ok in checks.items() if not ok]
    return [f"{rid} validation failed: {', '.join(failed)}"] if failed else []


def stage_of(meta, rid):
    """Region `rid`'s stage id in the build manifest, or None."""
    return (((meta.get("build") or {}).get("regions") or {}).get(rid) or {}).get("stage")


def validation_errors(meta, build_dir):
    """region_validation_errors for every region of the build."""
    return [e for r in meta.get("regions") or []
            for e in region_validation_errors(r.get("id"), stage_of(meta, r.get("id")), build_dir)]


def _listed(problems):
    more = [f"... and {len(problems) - LIST_MAX} more"] if len(problems) > LIST_MAX else []
    return problems[:LIST_MAX] + more


def scalars(value, field=None):
    """(field, scalar) for every string, number and dict key in `value`, however deeply nested: a
    dict's values take their key as their field, a list's items their list's field."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield field, k
            yield from scalars(v, k)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from scalars(v, field)
    else:
        yield field, value


def _digits_apart(alternatives, flags=0):
    """A regex for any of `alternatives` with no digit on either side."""
    return re.compile(rf"(?<![0-9])(?:{'|'.join(alternatives)})(?![0-9])", flags)


class ParcelShapes:
    """The parcel numbers of some counties, as found in a string (`in_text`) or a slug
    (`in_slug`, SLUG_FIELDS)."""

    def __init__(self, shapes):
        self._text = _digits_apart(shapes)
        # pid_shape marks each optional hyphen "-?": a slug's are all there or none are.
        self._slug = _digits_apart([s.replace("-?", sep) for s in shapes for sep in ("", "-")], re.IGNORECASE)

    def in_text(self, text):
        return self._text.search(text) is not None

    def in_slug(self, slug):
        return self._slug.search(slug) is not None


def parcel_shapes(region_ids):
    """The ParcelShapes of `region_ids`' counties; SystemExit for a region with no county or no
    pid_shape."""
    shapes = []
    for rid in region_ids:
        shape = counties.config_of(rid).pid_shape
        if not shape:
            raise SystemExit(f"counties/{rid}/config.py declares no pid_shape")
        shapes.append(shape)
    return ParcelShapes(shapes)


def parcel_shaped(field, value, shapes):
    """A string holding one of `shapes` (a slug when its field is in SLUG_FIELDS), or an integer of
    PARCEL_DIGITS digits or more outside parcels.DOLLAR_PROPS."""
    if isinstance(value, str):
        return shapes.in_slug(value) if field in SLUG_FIELDS else shapes.in_text(value)
    if isinstance(value, int) and not isinstance(value, bool):
        return field not in parcels.DOLLAR_PROPS and len(str(abs(value))) >= PARCEL_DIGITS
    return False


def any_parcel_shaped(value, shapes, field=None):
    return any(parcel_shaped(f, v, shapes) for f, v in scalars(value, field))


def published_errors(data, region_ids):
    """Problems with what public block and search files hold: a block file outside the build's
    region directories, block keys outside blocks.FACE_KEYS, house keys outside
    blocks.HOUSE_PROPS, search entries longer than search_index.ENTRY_FIELDS or citing no region
    of search/index.json, and any value shaped like a parcel number of its region (never printed)."""
    shapes = {rid: parcel_shapes([rid]) for rid in region_ids}
    problems = [f"blocks/{p.name} is outside a region's directory; rerun build.py --merge"
                for p in sorted((data / "blocks").glob("*.json"))]
    for path in sorted((data / "blocks").glob("*/*.json")):
        rid = path.parent.name
        name = f"blocks/{rid}/{path.name}"
        if rid not in shapes:
            problems.append(f"{name}: {rid} is not a region of this build; rerun build.py --merge")
            continue
        for key, block in json.loads(path.read_text()).items():
            problems += [f"{name}: {key} has key {k!r}, not in blocks.FACE_KEYS"
                         for k in block if k not in blocks.FACE_KEYS]
            for house in block.get("houses") or []:
                problems += [f"{name}: {key} has house key {k!r}, not in blocks.HOUSE_PROPS"
                             for k in house if k not in blocks.HOUSE_PROPS]
            if shapes[rid].in_slug(key):
                problems.append(f"{name}: a parcel-number-shaped block key")
            elif any_parcel_shaped(block, shapes[rid]):
                problems.append(f"{name}: a parcel-number-shaped value in {key}")
    index = json.loads((data / "search/index.json").read_text())
    if region_ids and any_parcel_shaped(index.get("areas") or [], parcel_shapes(region_ids)):
        problems.append("search/index.json: a parcel-number-shaped area name")
    cited = [shapes.get(rid) for rid in index.get("regions") or []]
    width = len(search_index.ENTRY_FIELDS)
    for shard in index["shards"]:
        name = f"search/{shard}.json"
        for entry in json.loads((data / name).read_text()):
            if len(entry) > width:
                problems.append(f"{name}: an entry has {len(entry)} fields; search_index.ENTRY_FIELDS has {width}")
            at = entry[search_index.RG] if len(entry) > search_index.RG else None
            region_shapes = cited[at] if isinstance(at, int) and 0 <= at < len(cited) else None
            if region_shapes is None:
                problems.append(f"{name}: an entry cites no region of this build")
            elif any(any_parcel_shaped(v, region_shapes, f) for f, v in zip(search_index.ENTRY_FIELDS, entry)):
                problems.append(f"{name}: a parcel-number-shaped value in an entry")
    return _listed(problems)


def tile_errors(build_dir, region_ids):
    """Problems with the tiles' parcel props: each region's <build_dir>/<id>/parcels.ndjson, which
    tiles.sh tiles, must be there and hold no value shaped like a parcel number of its region
    (never printed). A parcel with no house number has no search entry or block, so its `addr`
    (street and unit) is public only here."""
    problems = []
    for rid in region_ids:
        path = Path(build_dir) / rid / "parcels.ndjson"
        if not path.is_file():
            problems.append(f"no {rid} parcels.ndjson in {build_dir}; the tiles can't be checked")
            continue
        shapes = parcel_shapes([rid])
        with path.open() as f:
            for n, line in enumerate(f, 1):
                if any_parcel_shaped(json.loads(line).get("properties") or {}, shapes):
                    problems.append(f"{rid} parcels.ndjson line {n}: a parcel-number-shaped tile prop")
    return _listed(problems)


def check(data, want, build_dir=BUILD_DIR, accept=()):
    """(errors, warnings) for the site/data directory `data` against DATA_VERSION `want`, with
    county validations under `build_dir`. A region in `accept` has its figure and validation
    failures as warnings ("accepted: ..."); key and parcel-number failures are always errors."""
    errors, warnings = [], []
    missing = missing_files(data)
    if missing:
        more = f" and {len(missing) - LIST_MAX} more" if len(missing) > LIST_MAX else ""
        return [f"site/data is missing {', '.join(missing[:LIST_MAX])}{more}; run the pipeline"], warnings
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
    known = [r.get("id") for r in meta.get("regions") or [] if r.get("id") in counties.REGISTRY]
    errors += published_errors(data, known)
    errors += tile_errors(build_dir, known)
    listed = region_list_error(data, meta)
    if listed:
        errors.append(listed)
    else:
        errors += region_errors(data, meta)
        for region in meta["regions"]:
            rid = region["id"]
            found = stats_errors(region) + region_validation_errors(rid, stage_of(meta, rid), build_dir)
            if rid in accept:
                warnings += [f"accepted: {e}" for e in found]
            else:
                errors += found
    if build.get("dirty"):
        warnings.append(f"build {bid} was made with uncommitted pipeline changes on {build.get('source')}")
    return errors, warnings


def main(argv):
    parser = argparse.ArgumentParser(description="Check site/data before a deploy.")
    parser.add_argument("data", type=Path)
    parser.add_argument("version", type=int)
    parser.add_argument("--accept", default="", metavar="ID[,ID]",
                        help="regions whose figure and validation failures only warn")
    parser.add_argument("--build-dir", type=Path, default=BUILD_DIR)
    args = parser.parse_args(argv[1:])
    accept = tuple(a for a in args.accept.split(",") if a)
    errors, warnings = check(args.data, args.version, args.build_dir, accept)
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    for e in errors:
        print(e, file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
