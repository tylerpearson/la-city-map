"""LA regression check: a multi-region build's LA outputs against a reference LA-only build.

Usage: python3 -I tools/regress_la.py REF_ROOT NEW_ROOT [--checks 1,2,...]

REF_ROOT is a checkout holding the last LA-only build (data/build/{parcels,cells}.ndjson, site/data);
NEW_ROOT holds the region build (data/build/la/, site/data). Each check prints its counts, or the
first failure; the exit status is 1 when any check failed. Checks (docs/county-architecture.md):
  1 parcels   every line is the reference line plus "rg":"la" as its last prop
  2 cells     the same, for cells.ndjson
  3 blocks    the same block keys per reference ZIP file; each block is the reference block (key
              order too) plus "rg":"la"; ZIP files the reference lacks hold only "rg":"sf" blocks
  4 search    the entries inside LA's bbox are the reference entries (areas resolved to names),
              and each reference entry is in the shard find_shard names for its label
  5 meta      meta.regions[0] carries the reference's top-level LA figures
  6 fairness  LA's quintiles and minHouses, and LA's tracts, equal the reference's
  7 tiles     the parcel archives are a superset of the reference's
"""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import search_index  # noqa: E402

RG_LA = ',"rg":"la"}}\n'
COMPACT = {"separators": (",", ":")}


class Failed(Exception):
    pass


def ndjson_check(ref_path, new_path):
    n = 0
    with ref_path.open() as ref, new_path.open() as new:
        for n, (a, b) in enumerate(zip(ref, new), start=1):
            if not b.endswith(RG_LA):
                raise Failed(f"{new_path} line {n} does not end in {RG_LA.strip()!r}")
            if b[:-len(RG_LA)] + "}}\n" != a:
                raise Failed(f"{new_path} line {n} differs from the reference beyond rg")
        rest_ref, rest_new = sum(1 for _ in ref), sum(1 for _ in new)
    if rest_ref or rest_new:
        raise Failed(f"line counts differ: reference {n + rest_ref:,}, new {n + rest_new:,}")
    return f"{n:,} lines equal"


def check_parcels(ref, new):
    return ndjson_check(ref / "data/build/parcels.ndjson", new / "data/build/la/parcels.ndjson")


def check_cells(ref, new):
    return ndjson_check(ref / "data/build/cells.ndjson", new / "data/build/la/cells.ndjson")


def dumps(obj):
    return json.dumps(obj, **COMPACT)


def check_blocks(ref, new):
    ref_dir, new_dir = ref / "site/data/blocks", new / "site/data/blocks"
    ref_names = {p.name for p in ref_dir.glob("*.json")}
    files = blocks = 0
    for name in sorted(ref_names):
        path = new_dir / name
        if not path.is_file():
            raise Failed(f"blocks/{name} is missing")
        a, b = json.loads((ref_dir / name).read_text()), json.loads(path.read_text())
        if set(a) != set(b):
            raise Failed(f"blocks/{name}: keys differ ({len(set(a) ^ set(b))} not in both)")
        for key, block in b.items():
            if block.get("rg") != "la":
                raise Failed(f"blocks/{name} {key}: rg is {block.get('rg')!r}")
            if dumps({k: v for k, v in block.items() if k != "rg"}) != dumps(a[key]):
                raise Failed(f"blocks/{name} {key} differs from the reference")
            blocks += 1
        files += 1
    other = 0
    for path in sorted(new_dir.glob("*.json")):
        if path.name in ref_names:
            continue
        bad = [k for k, b in json.loads(path.read_text()).items() if b.get("rg") != "sf"]
        if bad:
            raise Failed(f"blocks/{path.name} is not in the reference but holds non-sf block {bad[0]}")
        other += 1
    return f"{files:,} ZIP files, {blocks:,} blocks equal; {other:,} other ZIP files, all sf"


def resolved_entries(root):
    """{shard: [entry with its area as a name, ...]} of a build's search."""
    search = root / "site/data/search"
    index = json.loads((search / "index.json").read_text())
    areas = index.get("areas", [])
    out = {}
    for shard in index["shards"]:
        rows = []
        for e in json.loads((search / f"{shard}.json").read_text()):
            e = list(e)
            if len(e) > search_index.AREA and e[search_index.AREA] is not None:
                e[search_index.AREA] = areas[e[search_index.AREA]]
            rows.append(dumps(e))
        out[shard] = rows
    return out


def check_search(ref, new):
    meta = json.loads((new / "site/data/meta.json").read_text())
    la = next(r for r in meta["regions"] if r["id"] == "la")
    w, s, e, n = la["bbox"]
    ref_shards, new_shards = resolved_entries(ref), resolved_entries(new)
    ref_all = Counter(x for rows in ref_shards.values() for x in rows)
    new_la = Counter()
    for rows in new_shards.values():
        for x in rows:
            lon, lat = json.loads(x)[1:3]
            if w <= lon <= e and s <= lat <= n:
                new_la[x] += 1
    if ref_all != new_la:
        missing, extra = ref_all - new_la, new_la - ref_all
        raise Failed(f"entries in LA's bbox differ: {sum(missing.values()):,} missing, {sum(extra.values()):,} extra"
                     f" (e.g. {next(iter(missing or extra))})")
    names = set(new_shards)
    homes = {(shard, x) for shard, rows in new_shards.items() for x in rows}
    for x in ref_all:
        label = json.loads(x)[0]
        addr = label.rsplit(", ", 1)[0]  # the street chars come from the address, not the city
        shard = search_index.find_shard(addr, names)
        if (shard, x) not in homes:
            raise Failed(f"{label!r} resolves to shard {shard!r}, which lacks its entry")
    return f"{sum(ref_all.values()):,} entries equal, {len(ref_shards)} reference shards, {len(new_shards)} new"


META_KEYS = ("rollYear", "fiscalYear", "recentSaleFrom", "preYear", "comps", "parcels", "blocks", "totals",
             "premium", "breakdown", "quality", "billByYear", "tpsfCap")


def check_meta(ref, new):
    a = json.loads((ref / "site/data/meta.json").read_text())
    b = json.loads((new / "site/data/meta.json").read_text())["regions"][0]
    if b.get("id") != "la":
        raise Failed(f"regions[0] is {b.get('id')!r}")
    for key in META_KEYS:
        if a[key] != b.get(key):
            raise Failed(f"{key}: reference {a[key]!r}, new {b.get(key)!r}")
    by_kind = {k: {("prePct" if f == "pre1990Pct" else f): v for f, v in kind.items()} for k, kind in a["byKind"].items()}
    if by_kind != b.get("byKind"):
        raise Failed(f"byKind: reference {by_kind}, new {b.get('byKind')}")
    if b.get("yearFloor") != 1975 or b.get("baseYearEstimated") is not False:
        raise Failed(f"yearFloor {b.get('yearFloor')!r}, baseYearEstimated {b.get('baseYearEstimated')!r}")
    return f"{len(META_KEYS) + 1} fields equal, yearFloor 1975, not estimated"


def check_fairness(ref, new):
    a = json.loads((ref / "site/data/fairness.json").read_text())
    b = json.loads((new / "site/data/fairness.json").read_text())
    la = b["regions"]["la"]
    for key in ("byIncome", "byOwnerAge"):
        if a[key] != la[key]:
            raise Failed(f"fairness {key} differs")
    if a["minHouses"] != b["minHouses"]:
        raise Failed("fairness minHouses differs")
    ref_feats = json.loads((ref / "site/data/tracts.geojson").read_text())["features"]
    new_feats = [f for f in json.loads((new / "site/data/tracts.geojson").read_text())["features"]
                 if f["properties"].get("rg") == "la"]
    if len(ref_feats) != len(new_feats):
        raise Failed(f"tracts: reference {len(ref_feats)}, new la {len(new_feats)}")
    for i, (x, y) in enumerate(zip(ref_feats, new_feats)):
        props = {k: v for k, v in y["properties"].items() if k != "rg"}
        if x["geometry"] != y["geometry"] or x["properties"] != props:
            raise Failed(f"tract {i} ({x['properties'].get('geoid')}) differs")
    return f"quintiles equal; {len(ref_feats):,} tracts equal"


def check_tiles(ref, new):
    a = set(json.loads((ref / "site/data/parcels/index.json").read_text())["archives"])
    b = set(json.loads((new / "site/data/parcels/index.json").read_text())["archives"])
    if not a <= b:
        raise Failed(f"archives missing: {sorted(a - b)[:10]}")
    return f"{len(a)} reference archives present; {len(b - a)} more"


CHECKS = {1: ("parcels", check_parcels), 2: ("cells", check_cells), 3: ("blocks", check_blocks),
          4: ("search", check_search), 5: ("meta", check_meta), 6: ("fairness", check_fairness),
          7: ("tiles", check_tiles)}


def main(argv):
    args = argv[1:]
    which = list(CHECKS)
    if "--checks" in args:
        i = args.index("--checks")
        which = [int(c) for c in args[i + 1].split(",")]
        del args[i:i + 2]
    if len(args) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    ref, new = map(Path, args)
    failed = 0
    for n in which:
        name, check = CHECKS[n]
        try:
            print(f"{n} {name}: ok, {check(ref, new)}", flush=True)
        except (Failed, OSError, KeyError, ValueError) as err:
            failed += 1
            print(f"{n} {name}: FAIL, {err}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
