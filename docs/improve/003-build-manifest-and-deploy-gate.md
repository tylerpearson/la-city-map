# Plan 003: Stamp every build and refuse to publish or deploy mismatched data

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `docs/improve/README.md`.
>
> **Drift check (run first)**: `git diff --stat 764ee2d..HEAD -- pipeline/build.py pipeline/split_tiles.py pipeline/fairness.py tools/publish_data.sh .github/workflows/pages.yml docs/county-architecture.md README.md`
> On any change to an in-scope file, compare the "Current state" excerpts with the live code; on a mismatch, STOP.

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: LOW–MED (a too-strict check blocks a deploy; it never breaks the live site)
- **Depends on**: none (plan 001's test suite is useful but not required)
- **Category**: bug (deploy correctness)
- **Planned at**: commit `764ee2d`, 2026-11-29
- **Status**: DONE. The Pages gate is enabled, so the next deploy of `main` fails until a full
  stamped build (build.py, tiles.sh, census.py, fairness.py) is published with `publish_data.sh`.
  `split_tiles.py`'s docstring now says `minzoom 13`, matching `tiles.sh`.

## Why this matters

Code and data ship separately: `main` holds the site code, the orphan `site-data` branch
holds the generated data, and `.github/workflows/pages.yml` glues whatever is on each together
on every push to `main`. Nothing records which pipeline version produced the data or checks
it matches the code. Three concrete ways this ships a broken site:

1. **Code/data skew.** The in-progress redesign moves parcels from z14 to z13 and cells from
   z8–13 to z8–12 (`pipeline/tiles.sh` working-tree diff). If that site code reaches `main`
   before matching data is published, the deploy pairs new code with old archives, and z13
   shows neither cells nor parcels. Every future contract change has the same hazard.
2. **A dev build gets published.** `build.py --limit-bbox=…` writes a small-area build into the
   same `site/data/` as the county build. `publish_data.sh` checks only that required files
   exist, so it would happily publish one neighbourhood as "LA County".
3. **Stale stages.** `tracts.geojson`/`fairness.json` come from separate scripts
   (`census.py`, `fairness.py`) and the parcel archives from `tiles.sh`; any of them can be
   left over from an older `build.py` run, and nothing notices.

A build manifest plus two gates (at publish and at deploy) turns each of these into a clear
error message while the previous deploy stays live.

## Current state

- `pipeline/build.py:182-191` writes `site/data/meta.json`:
  ```python
  meta = {"area": {k: config.AREA[k] for k in ("name", "center", "zoom")},
          "rollYear": config.ROLL_YEAR, "fiscalYear": config.FISCAL_YEAR,
          ...
          "tpsfCap": summaries.tpsf_cap(tpsf)}
  (SITE_DATA / "meta.json").write_text(json.dumps(meta, indent=1))
  ```
  `args.limit_bbox` is a tuple or `None` (`build.py:123`). `ROOT`, `BUILD` (`data/build`),
  `SITE_DATA` (`site/data`) are defined at `build.py:34-35`.
- `pipeline/split_tiles.py:70-73` writes `parcels/index.json` (into a temp dir that `tiles.sh` then moves to `site/data/parcels/`):
  ```python
  index = {"zoom": REGION_ZOOM, "minzoom": min(zooms), "maxzoom": max(zooms),
           "bounds": [float(v) for v in metadata["bounds"].split(",")],
           "archives": sorted(regions, key=lambda n: tuple(map(int, n.split("-"))))}
  (out_dir / "index.json").write_text(json.dumps(index, separators=(",", ":")))
  ```
- `pipeline/fairness.py:105-109` writes `fairness.json` from `data/build/parcels.ndjson`.
- `tools/publish_data.sh` (75 lines, `set -euo pipefail`, a `die()` helper, embedded
  `python3 -I - "$DATA" <<'PY'` checks at lines 31–41). It force-pushes one commit to `site-data`
  whose message is `Site data built from $source_rev on …`.
- `.github/workflows/pages.yml` checks out `main`, then `site-data` into `site/data`, runs a
  "Check site size" step, then uploads `site/`. The site loads `data/meta.json` first
  (`site/js/data.js:40`).
- Conventions: pipeline scripts are stdlib-only, run as `python3 -I pipeline/x.py`, log with
  short lines to stderr. Shell scripts use `set -euo pipefail` and a `die` helper.

## Design (decided; follow it)

- New tracked file `DATA_VERSION` at the repo root: a single integer line, starting at `1`.
  Bump it in any commit that changes the data contract (file shapes, tile zooms, layer names,
  props). It is the one number both code and data must agree on.
- `build.py` writes the manifest in two places, with the same `id`:
  `meta.json` → `"build": {"id", "dataVersion", "source", "dirty", "builtAt", "bbox"}` and
  `data/build/build.json` → the same object.
  - `id`: `builtAt` as `YYYYMMDDTHHMMSSZ` (UTC).
  - `source`: `git rev-parse --short HEAD`; `dirty`: true if `git status --porcelain -- pipeline DATA_VERSION` is non-empty.
  - `bbox`: the `--limit-bbox` list or `null`.
- `split_tiles.py` and `fairness.py` copy `build.id` from `data/build/build.json` into their
  outputs (`parcels/index.json` → `"build"`, `fairness.json` → `"build"`). If the file is
  missing they write `null` (they still run).
- `publish_data.sh` refuses unless: `meta.build` exists; `meta.build.bbox` is null;
  `meta.build.dataVersion` equals `DATA_VERSION` at `HEAD`; `parcels/index.json` `build` and
  `fairness.json` `build` equal `meta.build.id`; `cells.pmtiles` and `tracts.geojson` are newer
  than `meta.json` (mtime). It prints `meta.build` in the commit message. A `--force-dirty`
  flag is NOT added; a dirty build only prints a warning.
- `pages.yml` adds a step after checkout that fails unless `site/data/meta.json`'s
  `build.dataVersion` equals the checked-out `DATA_VERSION`.
- No site JS change (the site is being redesigned elsewhere).

## Commands you will need

| Purpose | Command | Expected |
|---|---|---|
| Unit tests (if plan 001 landed) | `python3 -m unittest discover -s tests` | `OK` |
| Shell syntax | `bash -n tools/publish_data.sh` | exit 0 |
| Workflow YAML parses | `ruby -ryaml -e 'YAML.load_file(".github/workflows/pages.yml"); puts "ok"'` | `ok` |
| Small build (worktree only) | `python3 -I pipeline/build.py --limit-bbox=-118.24,34.12,-118.22,34.14 --store /Users/tylerpearson/projects/la-city-map/data/raw/county.sqlite` | exit 0 |

## Scope

**In scope**: `DATA_VERSION` (create), `pipeline/build.py`, `pipeline/split_tiles.py`,
`pipeline/fairness.py`, `tools/publish_data.sh`, `.github/workflows/pages.yml`,
`docs/county-architecture.md` (add a "Build manifest" section), `README.md` (Deploy section, 3–5 lines),
`tests/test_build_manifest.py` (create, only if `tests/` exists).

**Out of scope**: `site/` (being redesigned), `pipeline/tiles.sh` and `pipeline/grid.py`
(being edited by another workstream — the design above deliberately avoids them),
`pipeline/census.py`, the `site-data` branch itself (never push in this plan).

## Git workflow

Branch `advisor/003-build-manifest`, worktree `~/projects/la-city-map-wt/advisor-003-build-manifest`.
Commits per step are fine; style: plain imperative sentences. Do not push, do not run
`publish_data.sh` against `origin` (use a local bare repo, Step 5).

## Steps

### Step 1: `DATA_VERSION` and the manifest in `build.py`

Create `DATA_VERSION` containing `1\n`. In `build.py` add a function near the writers:
```python
def manifest(bbox):
    """Who built this data, from what, and for what area (docs/county-architecture.md)."""
    now = datetime.now(timezone.utc)
    git = lambda *a: subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True).stdout.strip()
    return {"id": now.strftime("%Y%m%dT%H%M%SZ"),
            "dataVersion": int((ROOT / "DATA_VERSION").read_text()),
            "source": git("rev-parse", "--short", "HEAD") or None,
            "dirty": bool(git("status", "--porcelain", "--", "pipeline", "DATA_VERSION")),
            "builtAt": now.isoformat(timespec="seconds"),
            "bbox": list(bbox) if bbox else None}
```
Call it once at the start of `main` (after `parse_args`), add `"build": build_info` as the
first key of `meta`, and write `BUILD / "build.json"` with `json.dumps(build_info, indent=1)`
right after `BUILD.mkdir(...)`.

**Verify** (worktree, after symlinking `data/raw/tra` as in the table's note — `mkdir -p data/raw && ln -s /Users/tylerpearson/projects/la-city-map/data/raw/tra data/raw/tra`): run the small build →
`python3 -I -c "import json; m=json.load(open('site/data/meta.json'))['build']; b=json.load(open('data/build/build.json')); print(m==b, m['bbox'] is not None, m['dataVersion'])"` → `True True 1`.

### Step 2: Stamp `parcels/index.json` and `fairness.json`

In `split_tiles.py`, add `ROOT = Path(__file__).resolve().parent.parent` and a helper:
```python
def build_id():
    path = ROOT / "data/build/build.json"
    return json.loads(path.read_text())["id"] if path.is_file() else None
```
Add `"build": build_id()` to `index`. In `fairness.py`, read the same file the same way and add
`"build": …` to the `fairness.json` object.

**Verify**: `python3 -m py_compile pipeline/split_tiles.py pipeline/fairness.py` → exit 0.
If `tippecanoe` is installed (`which tippecanoe`), run `pipeline/tiles.sh` in the worktree and
check `python3 -I -c "import json; print(json.load(open('site/data/parcels/index.json'))['build'])"`
prints the same id as `data/build/build.json`.

### Step 3: Gate in `publish_data.sh`

After the existing "Every archive and shard the indexes name must exist" block, add a second
embedded Python check (same `python3 -I - "$DATA" "$ROOT" <<'PY' … PY || die "…"` style) that
implements the publish rules from the Design section, printing one line per failure to stderr,
e.g. `meta.json was built with --limit-bbox [...]; run a full build`,
`dataVersion 1 in meta.json but DATA_VERSION at HEAD is 2`,
`parcels/index.json is from build X, meta.json from build Y; rerun pipeline/tiles.sh`,
`fairness.json is from build X …; rerun pipeline/fairness.py`,
`tracts.geojson is older than meta.json; rerun census.py and fairness.py`.
Read `DATA_VERSION` via `git show HEAD:DATA_VERSION` (what will deploy), not the working file.
Print a warning (not an error) when `meta.build.dirty` is true. Change the commit message to
include the build: `-m "Site data build $id (dataVersion $v) from $source_rev"`.

**Verify**: `bash -n tools/publish_data.sh` → exit 0.

### Step 4: Gate in `pages.yml`

After the second checkout, before "Check site size", add:
```yaml
      # Code and data deploy together only when they speak the same data contract.
      - name: Check data version
        run: |
          want=$(cat DATA_VERSION)
          have=$(python3 -c "import json; print(json.load(open('site/data/meta.json')).get('build', {}).get('dataVersion'))")
          echo "code wants dataVersion $want; site-data has $have"
          [ "$want" = "$have" ] || { echo "::error::site-data has dataVersion $have, main needs $want. Publish matching data (tools/publish_data.sh) before deploying."; exit 1; }
```
**Verify**: `ruby -ryaml -e 'YAML.load_file(".github/workflows/pages.yml"); puts "ok"'` → `ok`.

### Step 5: Exercise the publish gate locally (never against origin)

In the worktree, create a throwaway remote in a temp directory:
`git init --bare "$TMPDIR/sitedata-remote.git"` and `git remote add scratch "$TMPDIR/sitedata-remote.git"`.
With the small bbox build from Step 1 in `site/data/`, run `tools/publish_data.sh scratch`.
**Verify**: exits non-zero and prints the `--limit-bbox` message. (It may first fail on a
missing `tracts.geojson`/`cells.pmtiles` — if so, that is also a correct refusal; report which.)
Remove the `scratch` remote and the bare repo afterwards.

### Step 6: Docs

- `docs/county-architecture.md`: add a "## Build manifest" section listing the `meta.build`
  fields, where the id is copied, the `DATA_VERSION` rule ("bump in the commit that changes the
  contract; publish matching data before merging that commit to main"), and both gates.
- `README.md` Deploy section: one sentence on `DATA_VERSION` and the order (publish data, then push code).

**Verify**: `grep -n "DATA_VERSION" README.md docs/county-architecture.md` → ≥ 2 matches.

## Test plan

If `tests/` exists (plan 001), add `tests/test_build_manifest.py`: call `build.manifest(None)`
and `build.manifest((1,2,3,4))` and assert keys, `bbox` handling and that `id` matches
`^\d{8}T\d{6}Z$`. Import `build` via `tests/_path.py`; importing it must not run `main`.

## Done criteria

- [ ] `DATA_VERSION` exists and contains `1`
- [ ] Step 1 verify printed `True True 1`
- [ ] Step 5 publish to the scratch remote was refused with a clear message
- [ ] `bash -n tools/publish_data.sh` and the YAML parse both succeed
- [ ] `git diff --name-only main` ⊆ the in-scope list
- [ ] `docs/improve/README.md` status row updated

## STOP conditions

- `tools/publish_data.sh` or `pages.yml` no longer match the excerpts (someone changed deploy).
- Any step would require editing `pipeline/tiles.sh`, `pipeline/grid.py` or `site/`.
- You are about to push to `origin` or run `gh workflow run` — never do either.
- The real county `site/data/` in the main checkout would be overwritten by anything you run.

## Maintenance notes

- First real use: after this lands, the next full build + `tiles.sh` + `census.py` +
  `fairness.py` + `publish_data.sh` produces data with `dataVersion: 1`. Until then the Pages
  gate fails (old data has no `build`), so **land this together with a data publish**, or
  merge it with the gate step commented out and enable it after the first stamped publish.
  State which you did in the PR.
- The in-flux redesign (z13 parcels, z8–12 cells) is exactly a contract change: whoever lands it
  bumps `DATA_VERSION` to 2.
- Follow-up (deferred, site is mid-redesign): show `meta.build.id` and `rollYear` on
  `method.html`, and have the site warn in the console when `meta.build.dataVersion` differs
  from a constant in `site/js/data.js`.
