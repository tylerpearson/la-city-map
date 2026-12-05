# Plan 010: Deploy gate checks published numbers are plausible and only allowlisted keys reach public files

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, report back; do NOT edit
> `docs/improve/README.md` (the owner maintains the index).
>
> **Drift check (run first)**: `git diff --stat f6c7f4c..HEAD -- tools/check_build.py tools/deploy.sh pipeline/blocks.py pipeline/search_index.py tests/test_check_build.py tests/test_blocks.py tests/test_search_index.py README.md docs/county-architecture.md`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code; on a mismatch, STOP.

## Status

- **State**: DONE
- **Priority**: P1
- **Effort**: M
- **Risk**: LOW (adds checks; the one pipeline change keeps today's block output byte-identical)
- **Depends on**: none
- **Category**: tests (data plausibility) + security (privacy contract)
- **Planned at**: commit `f6c7f4c`, 2026-12-04
- **Findings**: audit #12 (no plausibility gate on published numbers) and #8 (block files publish every prop by denylist; the gate never checks which keys go public)

## Why this matters

The deploy gate (`tools/check_build.py`, run by `tools/deploy.sh`) proves a build is complete and
matches the code. It never asks whether the numbers make sense. Column renames already fail at
fetch. What gets through is a change in meaning while the schema stays the same: a value rescaled
(tax in cents, a rate in percent), a field that goes null and is read as 0
(`pipeline/counties/la/adapter.py` uses `row[...] or 0`), or a sale-date format change that makes
every house look recently bought. Any of these would put wrong bills on real addresses. SF has real
checks (`pipeline/counties/sf/validate.py`), but deploy doesn't require them. LA has none.

Separately, block files publish every parcel prop except `blk` and `kind`. That is a denylist, so
any prop added later (a debug field, a roll field) ships to the public with no review. The project
rule is that no owner names, AIN or APN appear in anything public.

When this lands: the gate fails a build whose region-level ratios fall outside bands that hold for
any California county. It fails when a public block or search file carries a key outside an explicit
allowlist, or a string shaped like an LA AIN. It fails when a county that ships a `validate.py`
has no passing validation for the stage being deployed. Only the number checks can be overridden,
per region, by the owner.

## Current state

### Files

- `tools/check_build.py` — the deploy gate. `check(data, want)` (lines 87–119) returns
  `(errors, warnings)`; `region_errors` (59–84) only tests region ids, parcels > 0, manifest stages,
  fairness/tracts coverage and tours. `main(argv)` (122–128) takes positional
  `<site/data> <DATA_VERSION>`.
- `tools/deploy.sh` — line 24–25 runs the gate:
  ```bash
  python3 -I tools/check_build.py site/data "$want_version" \
    || die "site/data is not one full build matching HEAD; nothing deployed"
  ```
- `pipeline/blocks.py` — `block_faces` builds the public block records. The denylist, lines 49 and 57:
  ```python
  drop = {"blk", "kind"}
  ...
  out[key] = {"street": street, "hundred": int(hundred), "side": side,
              "houses": [{k: v for k, v in p.props.items() if k not in drop} for p in faces]}
  ```
  then adds `premium` (60), `area` (63), `rg` (64), in that order.
- `pipeline/parcels.py:15` — tiles already use an allowlist:
  ```python
  TILE_PROPS = ("kind", "addr", "by", "tax", "tpsf", "gap", "blk", "ex", "units", "hox", "nq", "share", "burned")
  ```
  Props are set in `from_record` (lines 91–112: `kind addr by tax tv sqft yb bd ba`, then `burned`,
  `units`, `ex`, `tpsf`, `hox`, `blk`, `remod`), `MarketEstimator.apply` (188–199: `mkt mktTax gap
  share`), `quality.flag` (`pipeline/quality.py:99`: `nq`) and `stage.stack_condos`
  (`pipeline/stage.py:106`: `units`).
- `pipeline/search_index.py:47-58` — `entry(p, area_name)` builds a positional list, documented as
  `[label, lon, lat, area, blockKey, kind, tax, tv, by, mktTax, units, nq, burned]`, trailing nulls
  dropped. There is no named constant for the field list.
- `pipeline/counties/sf/validate.py` — writes `data/build/sf/validation.json` with
  `"build"` (the SF stage id) and `"checks"` (bools incl. `levyPct`, `pidScanClean`; lines
  291–298) and exits 1 on a miss. `pid_scan` (then lines 118–143; now
  `pipeline/validation.pid_scan`, called with SF's spellings) searches every SF stage output for
  1,000 real roll parcel numbers. README.md:22 lists it as a manual step; deploy does not require it.
- `pipeline/counties/__init__.py` — `REGISTRY = ("la", "sf")`; a county is the package
  `counties/<id>/`. Only `sf` has a `validate.py` today.
- `pipeline/config.py` — `BUILD_DIR = "data/build"`; `REGIONS = ("la", "sf")`.
- `tests/test_check_build.py` — `Gate` fixture: a temp dir with `data/` and `content/`;
  `META` (line 18) has regions `[{"id": "la", "parcels": 10}, {"id": "sf", "parcels": 5}]` and no
  stats. `check_build.check(self.data, 3)` is called directly in `errors()` (63) and in three tests
  (`test_one_full_build_passes`, `test_other_data_version`, `test_dirty_build_only_warns`).
- `tests/test_counties.py:189` — `test_no_pid_in_any_output` scans a fixture build for the pid
  `"aa-1"`; it runs only on fixture data.

### Facts measured for this plan (2026-12-04, read-only, main checkout `site/data`, build `20261204T182316Z` from `c3400e2`)

Every key on every block (167,186 faces): `street hundred side houses area rg premium`.
Every key on every block house (1,269,142): `addr by tax tv sqft yb bd ba tpsf remod mkt mktTax gap
share hox nq units burned ex` (`ex` on 33, `burned` on 7,623, `units` on 253, `nq` on 405).
Search entries are 6 to 13 long.

ID-shaped strings in every public string (block keys, street, area, addr, burned, search labels,
area names):
- LA AIN form `(?<![0-9])[0-9]{4}-?[0-9]{3}-?[0-9]{3}(?![0-9])`: **0 hits**.
- SF blklot form (7 digits plus optional letter): 3 false positives, all real LA addresses
  (`... Gale Avenue #0000000B`, `... Golden State Hwy -2102202`). So the gate scans only the AIN
  form; SF parcel numbers stay with the exact `pid_scan` (now `pipeline/validation.pid_scan`),
  which the gate will now require.

Region ratios in `meta.json` (`meta.regions[]`, written by `pipeline/stage.py:249-261`; the merge
copies them, no change needed):

| Ratio (from `meta.regions[]` fields) | LA | SF | Band |
|---|---|---|---|
| `rate` = totals.atMarket / totals.marketValue | 0.0118 | 0.0118 | 0.0095–0.025 |
| `priced` = totals.houses / byKind.h.count | 0.9994 | 0.9994 | 0.95–1.05 |
| `paidShare` = totals.paid / totals.atMarket | 0.54 | 0.54 | 0.25–0.90 |
| `comps` = comps / byKind.h.count | 0.073 | 0.033 | 0.005–0.30 |
| `over` = totals.over.houses / totals.houses | 0.058 | 0.114 | 0–0.30 |
| `noEstimate` = sum(quality values) / byKind.h.count | 0.0018 | 0.0009 | 0–0.05 |
| `premium` = premium.new / premium.old (skip when premium is null) | 5.87 | 3.96 | 1.2–50 |
| `billRise` = newest non-empty billByYear.median / oldest non-empty | 10.0 | 3.8 | 1.5–100 |
| `meanValue` = totals.marketValue / totals.houses | $1.29M | $1.94M | $50k–$20M |

All but `meanValue` are dimensionless and hold for any California county: the Prop 13 rate is 1%
plus local debt; under Prop 13, long-held houses pay well under market; recent sales are a minority.
`meanValue` is the only absolute: it is a statewide band (not LA's figure) and is the only check
that catches every dollar figure being rescaled together (in cents, everything is 100×). What each
catches: rate in percent → `rate`; tax in cents but values not → `paidShare`; a null or zero rate
(`parcels.py:185` skips the estimate) or null sqft → `priced`; every house "recent" → `comps`,
`paidShare`, `billRise`; broken comps → `over`, `noEstimate`, `premium`.

### Conventions

- Pipeline and tools are Python stdlib only; tools put `pipeline/` on `sys.path` explicitly
  (`tools/regress_la.py:23`: `sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))`),
  because `python3 -I` does not add the script's directory.
- Gate messages are one line, say what is wrong and how to fix it
  (`"fairness.json is from build {got}, meta.json from build {bid}; rerun pipeline/fairness.py"`).
- Docstrings are plain sentences; constants carry a comment that says why.
- Tests are `unittest`, one class per module under test; `tests/_path.py` puts `pipeline/` on the path.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Python tests | `python3 -m unittest discover -s tests` | `OK` (288 tests at f6c7f4c, more after) |
| JS tests | `node --test tests/js/*.test.mjs` | `fail 0` (130 at f6c7f4c) |
| One module | `python3 -m unittest tests.test_check_build -v` | all `ok` |
| Live read-only scan | see Step 6 | prints `[]` |

## Scope

**In scope** (the only files you should modify):
- `pipeline/blocks.py`
- `pipeline/search_index.py`
- `tools/check_build.py`
- `tools/deploy.sh` (the gate call and its usage comment only)
- `tests/test_blocks.py`, `tests/test_search_index.py`, `tests/test_check_build.py`
- `README.md` (deploy and check paragraphs), `docs/county-architecture.md` ("Build manifest"
  gate paragraph; the round 7 sentence about block house records)

**Out of scope** (do NOT touch):
- `DATA_VERSION`: no file shape changes; block house records keep the same keys in the same order.
- `pipeline/counties/sf/validate.py` and its `TARGETS`: the gate only reads its output.
- Tile contents (`pipeline/parcels.py` `TILE_PROPS` is already an allowlist; reading MVT in the gate
  is not stdlib-cheap).
- `meta.json` fields and `pipeline/stage.py`/`pipeline/merge.py`: the stats needed are already there.
- Comparing with the last deployed build, or snapshotting tour-stop numbers (see Maintenance notes).
- Anything under the main checkout `/Users/tylerpearson/projects/prop13-map` except the read-only
  scan in Step 6; anything under `data/raw`.
- Never run `tools/deploy.sh`, `tools/upload_tiles.sh` or wrangler.

## Git workflow

- Work on the branch and worktree the operator assigned (if none: branch
  `improve/010-published-data-guards` in `~/projects/prop13-map-wt/improve-010`, with `data/raw`
  symlinked to the main checkout's `data/raw`).
- One commit per step or logical unit. Style: a plain imperative sentence, no prefix (from
  `git log`: "Stop a full stage below the county's parcel floor").
- Do NOT push or open a PR.

## Steps

### Step 1: Block house records come from an allowlist

In `pipeline/blocks.py`, add after `LONGTIME_MIN`:

```python
# The keys a block file may hold, at the face and on each house. A house record is its parcel's
# props in props order, keeping only HOUSE_PROPS; FACE_ONLY props are implied by the face. A prop
# in neither stops the build: a new prop goes public only when it is added here.
FACE_KEYS = ("street", "hundred", "side", "houses", "premium", "area", "rg")
HOUSE_PROPS = ("addr", "by", "tax", "tv", "sqft", "yb", "bd", "ba", "tpsf", "hox", "remod",
               "mkt", "mktTax", "gap", "share", "nq", "units", "burned", "ex")
FACE_ONLY = ("blk", "kind")
```

Add `house_record(props)`: returns `{k: v for k, v in props.items() if k in HOUSE_PROPS}` after
raising `ValueError(f"prop {k!r} is in neither blocks.HOUSE_PROPS nor FACE_ONLY")` for the first
key in neither tuple. Replace the `drop` set and the dict comprehension in `block_faces` with
`[house_record(p.props) for p in faces]`. Keep props order (do not iterate `HOUSE_PROPS`): today's
output stays byte-identical, so `DATA_VERSION` does not change.

In `tests/test_blocks.py`, add: a house's record keeps props order and drops `blk` and `kind`;
`tv` is kept; a prop named `"pid"` (or `"debug"`) raises `ValueError`.

**Verify**: `python3 -m unittest tests.test_blocks tests.test_counties` → `OK` (the existing block
and pid tests still pass).

### Step 2: Name the search entry fields

In `pipeline/search_index.py`, above `entry`, add:

```python
# An entry's fields, in order (entry()); trailing nulls are dropped, so an entry may be shorter.
ENTRY_FIELDS = ("label", "lon", "lat", "area", "blk", "kind", "tax", "tv", "by", "mktTax",
                "units", "nq", "burned")
```

Set `AREA = ENTRY_FIELDS.index("area")` in place of the literal `3` (line 67), and point `entry`'s
docstring at `ENTRY_FIELDS` instead of repeating the list. In `tests/test_search_index.py`, add a
test that a parcel with every field set gives an entry of length `len(ENTRY_FIELDS)` whose
`ENTRY_FIELDS.index("tv")` element is the `tv` prop and whose last element is `burned`.

**Verify**: `python3 -m unittest tests.test_search_index` → `OK`.

### Step 3: The gate rejects unlisted keys and AIN-shaped strings

In `tools/check_build.py`, put `pipeline/` on `sys.path` the way `tools/regress_la.py:23` does,
then `import blocks` and `import search_index`. Add:

```python
# An LA AIN, with or without dashes (1234-567-890). SF parcel numbers (7 digits) also match real
# LA addresses, so SF's are checked exactly by counties/sf/validate.py (pidScan), required below.
AIN = re.compile(r"(?<![0-9])[0-9]{4}-?[0-9]{3}-?[0-9]{3}(?![0-9])")
```

and `published_errors(data)`: read every `blocks/*.json` and every shard named in
`search/index.json`, plus `index.json`'s `areas`. Errors for: a block key not in
`blocks.FACE_KEYS`; a house key not in `blocks.HOUSE_PROPS`; a search entry longer than
`len(search_index.ENTRY_FIELDS)`; any string (block key, street, area, every string house value,
every string entry element, area names) matching `AIN`. Report at most 20 problems, then
`"... and N more"`, in the style of `check`'s missing-files message. Example messages:
`"blocks/90001.json: elm-st-100-odd-90001 has house key 'pid', not in blocks.HOUSE_PROPS"`,
`"search/el.json: an entry has 14 fields; search_index.ENTRY_FIELDS has 13"`,
`"blocks/90001.json: an AIN-shaped string in elm-st-100-odd-90001"` (never print the matched
value itself). Call it from `check` after `region_errors`. These errors are never overridable.

Tests in `tests/test_check_build.py`: a house with `"pid"` is refused; a block with key `"debug"`
is refused; a 14-field search entry is refused; an addr `"1234-567-890 Elm St"` is refused and the
message does not contain `1234`; a house carrying `tv` passes.

**Verify**: `python3 -m unittest tests.test_check_build` → `OK`.

### Step 4: The gate checks each region's numbers, with a per-region override

In `tools/check_build.py` add a table and two functions:

```python
# Bands for a region's published figures (meta.regions[]), as ratios that hold for any California
# county; meanValue is the one absolute, a statewide band that catches every dollar figure being
# rescaled together. LA and SF on the 2026 roll sit well inside each band.
PLAUSIBLE = {
    "rate": (0.0095, 0.025),         # bill at market / market value: 1% levy plus local debt
    ...                               # every row of the table in "Current state"
}
```

- `region_stats(region)` → `{name: value}` for the nine ratios, computed exactly as the table
  says. `premium` is left out when `region["premium"]` is null. `billRise` uses the first and last
  buckets whose `median` is not null. A zero or missing denominator gives `None`.
- `stats_errors(region)` → one message per ratio that is `None` or outside its band:
  `f"region {rid}: {name} {value:.4g} is outside {lo:g}-{hi:g}; check the build, or deploy with PROP13_ACCEPT={rid}"`
  (for `None`: `f"region {rid}: {name} can't be computed from meta.json"`).

Change `check(data, want)` to `check(data, want, build_dir=BUILD_DIR, accept=())`, where
`BUILD_DIR = Path(__file__).resolve().parent.parent / config.BUILD_DIR` (import `config` from
`pipeline/`). For each region in `meta["regions"]`, `stats_errors` go to `errors`, or to
`warnings` prefixed `"accepted: "` when the region id is in `accept`. Run this only when the region
ids already match (`region_errors` returned nothing about region lists), so one root cause gives one
message.

Change `main` to `argparse`: positional `data`, `version`; `--accept ID[,ID]` (split on commas);
`--build-dir` (default `BUILD_DIR`). Update the module docstring's Usage line.

In `tests/test_check_build.py`: give `META`'s two regions plausible stats (copy the needed fields
with LA-like and SF-like values: `totals` with `houses paid atMarket marketValue over`, `byKind.h.count`,
`comps`, `quality`, `premium`, `billByYear.median`) so `test_one_full_build_passes` still returns
`([], [])`. Add a helper that calls `check_build.check(self.data, version, build_dir=self.build)`
and use it everywhere `check` is called (Step 5 adds `self.build`). New tests:
- rate in percent (atMarket 100× the LA-like value) → `"region la: rate"` refused;
- every house recent (`comps` = byKind count, `paid` = `atMarket`) → `comps` and `paidShare` refused;
- all dollars 100× → `meanValue` refused while `rate`, `paidShare` pass;
- null `premium` → no premium error;
- `accept=("la",)` turns LA's stats errors into warnings starting `"accepted: "` and leaves SF's
  and key/validation errors as errors;
- `main([... , "--accept", "la"])` parses.

**Verify**: `python3 -m unittest tests.test_check_build` → `OK`.

### Step 5: A county with a validate.py needs a passing, current validation

In `tools/check_build.py` add `validation_errors(meta, build_dir)`: for each region id in
`meta["regions"]` where `importlib.util.find_spec(f"counties.{rid}.validate")` is not None, read
`build_dir / rid / "validation.json"`. Errors:
- missing or unreadable → `f"no {rid} validation; run python3 -I pipeline/counties/{rid}/validate.py"`;
- its `build` != `meta["build"]["regions"][rid]["stage"]` → `f"{rid} validation is from stage {got}, the build has stage {want}; rerun validate.py"`;
- any false value in `checks` → `f"{rid} validation failed: {', '.join(failed names)}"`.
These go to warnings with `"accepted: "` when `rid` is in `accept` (next year's roll legitimately
misses `validate.py`'s 2026 TARGETS until they are updated). Call it from `check`.

In the test fixture, set `self.build = Path(tmp) / "build"`, set `META["build"]["regions"]["sf"] =
{"stage": "S1"}`, and write `build/sf/validation.json` = `{"build": "S1", "checks": {"levyPct": true}}`.
New tests: missing validation refused; stale `build` refused; a false check refused and named;
`la` (no `validate.py`) needs no file.

**Verify**: `python3 -m unittest tests.test_check_build` → `OK`, and
`python3 -I -c "import sys; sys.path.insert(0,'pipeline'); import importlib.util as u; print([r for r in ('la','sf') if u.find_spec(f'counties.{r}.validate')])"` → `['sf']`.

### Step 6: Wire the override into deploy; check against today's real data, read-only

`tools/deploy.sh`: change the gate call to

```bash
python3 -I tools/check_build.py site/data "$want_version" ${PROP13_ACCEPT:+--accept "$PROP13_ACCEPT"} \
  || die "site/data is not one full build matching HEAD; nothing deployed"
```

and add to the usage comment: `PROP13_ACCEPT=la,sf tools/deploy.sh` deploys a region whose figures
or validation fail the gate, after the owner has checked them. Do not run `deploy.sh`.

Then, from the worktree, run the new checks against the main checkout's live data **read-only**
(the main checkout may be mid-rebuild; if a file is missing or half-written, wait and retry once,
then STOP and report):

```bash
python3 -I -c "
import json, sys; sys.path.insert(0, 'tools'); import check_build as c
from pathlib import Path
d = Path('/Users/tylerpearson/projects/prop13-map/site/data')
meta = json.loads((d / 'meta.json').read_text())
print([e for r in meta['regions'] for e in c.stats_errors(r)] + c.published_errors(d)
      + c.validation_errors(meta, Path('/Users/tylerpearson/projects/prop13-map/data/build')))
for r in meta['regions']: print(r['id'], {k: round(v, 4) for k, v in c.region_stats(r).items()})"
```

**Verify**: the first line is `[]`; the per-region values match the "Current state" table to
two significant figures (if the rebuild has moved them, they must still be inside every band).
`bash -n tools/deploy.sh` → exit 0.

### Step 7: Documentation

- `docs/county-architecture.md`, "Build manifest", the gate paragraph: add three bullets — the
  region figures in `meta.regions` fall inside `tools/check_build.py` `PLAUSIBLE` (name the nine
  ratios in one line); block files hold only `blocks.FACE_KEYS` / `blocks.HOUSE_PROPS`, search
  entries at most `search_index.ENTRY_FIELDS`, and no public string is shaped like an AIN; a county
  with `counties/<id>/validate.py` has a `data/build/<id>/validation.json` for the deployed stage
  with every check true. Add: `--accept ID` (`PROP13_ACCEPT` in `deploy.sh`) turns that region's
  figure and validation failures into warnings; key and AIN failures can't be accepted.
- Same file, round 7 section: replace "(they are the props minus `blk` and `kind`)" with
  "(`blocks.HOUSE_PROPS`)".
- `README.md` deploy paragraph (around line 91): add that it also refuses implausible region
  figures, unlisted keys in public files and a missing or failed county validation, and that
  `PROP13_ACCEPT=<id>` accepts a region's figures after checking them. Keep it to one or two
  sentences; no new headings.

**Verify**: `grep -n "HOUSE_PROPS\|PROP13_ACCEPT\|PLAUSIBLE" README.md docs/county-architecture.md`
→ at least one hit in each file.

## Test plan

- `tests/test_blocks.py`: allowlisted record keeps props order; `blk`/`kind` dropped; `tv` kept;
  an unknown prop raises.
- `tests/test_search_index.py`: full entry length equals `ENTRY_FIELDS`; `tv` and `burned` positions.
- `tests/test_check_build.py` (pattern: the existing `Gate` class and `assertRefused`): unlisted
  house and face keys; long search entry; AIN string (message hides the value); each of the rate,
  all-recent and all-rescaled scenarios; null premium; `accept` downgrades only stats and
  validation; validation missing, stale, failed, and not needed for `la`; `main` parses `--accept`.
- Full run: `python3 -m unittest discover -s tests` → `OK`; `node --test tests/js/*.test.mjs` →
  `fail 0`.

## Done criteria

- [ ] `python3 -m unittest discover -s tests` prints `OK`, with the new tests above
- [ ] `node --test tests/js/*.test.mjs` reports `fail 0`
- [ ] `grep -n 'drop = {"blk", "kind"}' pipeline/blocks.py` returns nothing
- [ ] The Step 6 read-only scan prints `[]` against the main checkout's data
- [ ] `DATA_VERSION` unchanged (`git diff f6c7f4c -- DATA_VERSION` empty)
- [ ] `git status` shows changes only to in-scope files

## STOP conditions

Stop and report back (do not improvise) if:

- The excerpts in "Current state" don't match the live code.
- The Step 6 scan reports any error on the real data: a ratio outside its band, a house key outside
  `HOUSE_PROPS`, an AIN-shaped string, or a failed/stale SF validation. Report the exact message
  and value; do not widen a band or add a key to make it pass.
- Keeping props order in Step 1 would change any existing test's expected block output.
- `importlib.util.find_spec("counties.<id>.validate")` imports heavy modules or has side effects
  (it should only import the `counties` and `counties.<id>` packages).
- A new county on another branch (San Diego, San Bernardino) has landed in `REGISTRY` and its
  figures fall outside a band: report the values; the owner decides the band.
- Any step seems to need `meta.json`, `stage.py`, `merge.py` or `validate.py` changes.

## Maintenance notes

- Adding a prop that block files should carry now means adding it to `blocks.HOUSE_PROPS`
  (or `FACE_ONLY`); the stage stops otherwise. Adding a search field means extending
  `ENTRY_FIELDS`. Both are the review point for the privacy rule; a reviewer should ask whether
  the new key is safe to publish.
- When a new county lands, run Step 6's scan on its full build and record its ratios next to LA's
  and SF's in the `PLAUSIBLE` comment. If a band has to widen, widen it for a documented reason.
- `validate.py`'s `TARGETS` are for the 2026 roll. On the 2027 roll the gate will fail SF until
  they are updated; `PROP13_ACCEPT=sf` is the stopgap, updating the targets is the fix.
- Deferred: comparing each region's figures with the last deployed build's (needs `deploy.sh` to
  keep a copy of the deployed `meta.json`, e.g. `data/build/deployed-meta.json`), and snapshotting
  the tour-stop houses' numbers. Both catch smaller drifts than fixed bands; worth doing once
  year-over-year builds exist.
- Tiles are not scanned; `TILE_PROPS` is the allowlist there, and `test_no_pid_in_any_output`
  covers fixture builds.
