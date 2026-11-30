# Plan 001: Give the pipeline a stdlib test suite and a Python/JS search-shard parity check

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `docs/improve/README.md`.
>
> **Drift check (run first)**: `git diff --stat 764ee2d..HEAD -- pipeline/ site/js/data.js`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition. (`pipeline/grid.py`, `pipeline/tiles.sh`
> and `pipeline/census.py` were already being edited when this plan was written;
> that is expected — only the functions this plan tests matter.)

## Status

- **Priority**: P1
- **Effort**: S
- **Risk**: LOW (adds files only)
- **Depends on**: none
- **Category**: tests
- **Planned at**: commit `764ee2d`, 2026-11-29
- **Status**: DONE. Node 24 treats `node --test tests/js/` as a file path, so the JS command
  is `node --test "tests/js/*.test.mjs"` (README uses it).

## Why this matters

The repo has no tests, no lint and no CI check besides the Pages deploy. The pipeline is
mostly small pure functions (address parsing, block keys, search shards, tile-region math,
TRA rate parsing, quintiles) whose output becomes a published data contract
(`docs/county-architecture.md`) and, for block keys, public URLs. A full build takes a 1–2 GB
store and a long run, so regressions are found by eye on the live map. A fast stdlib test
suite makes every later change (plans 002–005 in this folder) verifiable in seconds. One
contract is duplicated across languages — the search shard rule lives in both
`pipeline/search_index.py:shard_of` and `site/js/data.js:searchShard` — and a mismatch
silently makes addresses unsearchable, so it gets a parity test.

## Current state

- No `tests/` directory; no `pyproject.toml`, `package.json`, or test config. Python 3.12,
  Node 24 are available. The pipeline uses the standard library only.
- Pipeline modules import each other as top-level modules. `pipeline/build.py:23` does:
  ```python
  sys.path.insert(0, str(Path(__file__).resolve().parent))
  import blocks as block_files  # noqa: E402
  import config  # noqa: E402
  ```
  Tests must do the same (insert `pipeline/` on `sys.path`).
- Functions to cover (all pure, no I/O except `tra.load_rates`):
  - `pipeline/search_index.py:12` `shard_of(addr)` — docstring: `'1234 1/2 N Figueroa St #5' -> 'fi'; '12 W 5th St' -> '5t'. None when no street is left.`
  - `pipeline/parcels.py:40` `address(row)`, `:48` `city(row)`, `:73` `zip5(row)`,
    `:78` `block_key(row)`, `:56` `kind_of(row)`, `:101` `from_row(row, rates)`,
    `:136` `MarketEstimator`.
  - `pipeline/blocks.py:7` `block_faces(parcels)` (needs objects with a `.props` dict) and `:26` `by_zip`.
  - `pipeline/split_tiles.py:17` `region_of(z, x, tms_y)` and `:23` `tile_bounds`.
  - `pipeline/tra.py:11` `load_rates(path)` — sums rows per area, skips non-digit areas, zero-pads to 5.
  - `pipeline/summaries.py` `bucket_of`, `percentile`, `bill_by_bucket`.
  - `pipeline/fairness.py:38` `inside(pt, poly)`, `:67` `quintiles(rows, key)`.
- `site/js/data.js:15` is an ES module export:
  ```js
  export function searchShard(text) {
    const words = text.split("#")[0].toLowerCase().split(/\s+/).filter(Boolean);
    while (words.length && /^[0-9/]+$/.test(words[0])) words.shift();
    if (words.length > 1 && DIRECTIONS.has(words[0])) words.shift();
    return words.join("").replace(/[^a-z0-9]/g, "").slice(0, 2) || null;
  }
  ```
  `data.js` has no imports and touches no DOM at module load, so Node can import it directly.
- A roll row (input to `parcels.from_row`) is a dict with the keys in `pipeline/fetch.py:35`
  `ROLL_FIELDS`. Build fixtures as plain dicts; a helper that fills every field with `None`
  and overrides a few is the easiest pattern.
- Conventions: modules have a one-line docstring, short functions, no type hints except
  dataclasses, scripts run as `python3 -I pipeline/<x>.py`.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Python tests | `python3 -m unittest discover -s tests -v` | last line `OK` |
| JS parity test | `node --test tests/js/` | `# fail 0` |
| Byte-compile | `python3 -m py_compile pipeline/*.py` | exit 0 |

## Scope

**In scope** (create only):
- `tests/__init__.py` (empty)
- `tests/_path.py` — inserts `pipeline/` on `sys.path`
- `tests/test_search_index.py`, `tests/test_parcels.py`, `tests/test_blocks.py`,
  `tests/test_split_tiles.py`, `tests/test_tra.py`, `tests/test_summaries.py`,
  `tests/test_fairness.py`
- `tests/fixtures/shard_cases.json` — shared input/expected pairs for both languages
- `tests/js/search_shard.test.mjs`
- `README.md` — add a short "Test" section (3–4 lines) after "Build the data"

**Out of scope** (do NOT touch):
- Any file under `pipeline/`, `site/`, `tools/`, `data/`. This plan only observes behavior.
  If a test exposes a bug, record the test with `@unittest.expectedFailure` and a one-line
  comment naming the bug, and mention it in your report. Plan 002 fixes the known one
  (block keys ignore street direction).
- `pipeline/grid.py` — under active redesign by another workstream; don't test it yet.
- Adding pytest, a `pyproject.toml`, npm, or any dependency.

## Git workflow

- Branch: `advisor/001-pipeline-tests` off `main` (worktree in `~/projects/la-city-map-wt/advisor-001-pipeline-tests`).
- One commit; message in the repo's style (plain imperative sentence, e.g. `Add pipeline unit tests and search-shard parity check`).
- Do not push or open a PR unless told to.

## Steps

### Step 1: Scaffold

Create `tests/__init__.py` (empty) and `tests/_path.py`:
```python
"""Put pipeline/ on sys.path, as pipeline/build.py does, so tests import modules by name."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
```
Each test module starts with `from tests import _path  # noqa: F401` and then imports
pipeline modules by name (`import search_index`).

**Verify**: `python3 -m unittest discover -s tests -v` → `Ran 0 tests` and `OK` (or `NO TESTS RAN`, exit 5, before any test exists — acceptable at this step).

### Step 2: Shared shard fixture + Python test

Write `tests/fixtures/shard_cases.json` as a list of `[input, expected]` pairs (expected may
be `null`). Include at least: `["1234 N Figueroa St", "fi"]`, `["1234 1/2 N Figueroa St #5", "fi"]`,
`["12 W 5th St", "5t"]`, `["N", "n"]` (a lone direction is kept because nothing follows),
`["123", null]`, `["", null]`, `["4817 Lockhaven Ave, Los Angeles", "lo"]`,
`["O'Neil Ave", "on"]`, `["  E  Colorado Blvd ", "co"]`, `["St Andrews Pl", "st"]`.
Derive each expected value by running the current Python function, not by guessing:
`python3 -I -c "import sys; sys.path.insert(0,'pipeline'); import search_index as s; print(s.shard_of('O\'Neil Ave'))"`.

`tests/test_search_index.py`: load the fixture and assert `shard_of(inp) == expected` for each
(use `self.subTest`). Also test `entry()` drops trailing `None`s and nulls `tax`/`by` for an
exempt parcel (use `types.SimpleNamespace(props=..., center=(lon, lat), city="Pasadena")`),
and that `shards()` sorts entries by label and skips parcels with no `house_no`.

**Verify**: `python3 -m unittest tests.test_search_index -v` → all pass.

### Step 3: JS parity test

`tests/js/search_shard.test.mjs`:
```js
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { searchShard } from "../../site/js/data.js";

const cases = JSON.parse(readFileSync(new URL("../fixtures/shard_cases.json", import.meta.url)));
for (const [input, expected] of cases) {
  test(`searchShard(${JSON.stringify(input)})`, () => assert.equal(searchShard(input), expected));
}
```

**Verify**: `node --test tests/js/` → `# fail 0`. If Node refuses to import `data.js` as a
module, STOP and report — do not copy the function into the test or add a `package.json`.

> Note: Node 22+ detects ES module syntax in `.js` files automatically; Node 24 is installed,
> so the direct import is expected to work.

### Step 4: Parcels, blocks, tiles, TRA, summaries, fairness

Write the remaining modules. Required cases:
- `test_parcels.py`: `address` with fraction, direction and unit (`"1234 1/2 N Figueroa St #5"` shape, title-cased);
  `city("LOS ANGELES CA") == "Los Angeles"`; `zip5` rejects `"9004"` and `"9004A"`;
  `block_key` for an even and odd house (`"lockhaven-ave-4800-odd-90041"` shape) and `None`
  when house number, street or ZIP is missing; `kind_of` → `h` for UseCode `0100` with
  sqft 1200, imp value > 0, no exemption, units 1; `a` for UseType `R-I`; `c` for `C/I`;
  `o` otherwise. `from_row` sets `ex` for `isTaxableParcel != "Y"`, uses the `00004` rate
  when the TRA is unknown, and sets `tpsf` only when sqft > 400.
  `MarketEstimator`: with 15 synthetic recent sales at $500/sqft around a point, `apply` on a
  1,000 sqft house with base year 1980 gives `mkt == 500000`; a house with base year ≥
  `config.RECENT_SALE_FROM` gets `gap == 0`.
  Add one test, decorated `@unittest.expectedFailure` with comment `# block keys ignore SitusDirection; see docs/improve/002`,
  asserting that `block_key` for `100 N Dianthus St, 90266` differs from `100 S Dianthus St, 90266`.
- `test_blocks.py`: `block_faces` drops faces with fewer than `MIN_HOUSES` (4) houses, orders
  houses by house number, removes `blk` and `kind` from house records, parses `hundred` and
  `side` from the key; `by_zip` groups by the last key part.
- `test_split_tiles.py`: `region_of(10, 175, tms)` maps to itself; a z15 tile maps to its z10
  ancestor using XYZ y (`tms_y = 2**z - 1 - y`); `tile_bounds(0,0,0)` ≈ `[-180, -85.0511, 180, 85.0511]`.
- `test_tra.py`: write a CSV with `tempfile` containing a header `Area,Rate`, two rows for
  area `4`, one for `123`, and a footer line `Total,`; expect `{"00004": sum, "00123": rate}`.
  Include a UTF-8 BOM to cover `utf-8-sig`.
- `test_summaries.py`: `bucket_of(1975) == 0`, `bucket_of(1976) == 1`, `bucket_of(2025) == 6`;
  `percentile([], 98) is None`; `bill_by_bucket` skips `by is None`.
- `test_fairness.py`: `inside` for a unit square with a hole (point in the hole → False);
  `quintiles` returns `[]` for fewer than 5 rows and 5 groups otherwise with correct `from`/`to`.

**Verify**: `python3 -m unittest discover -s tests -v` → `OK (expected failures=1)`.

### Step 5: Document

Add to `README.md` after the "Build the data" section:
```markdown
## Test

```bash
python3 -m unittest discover -s tests
node --test tests/js/
```
```

**Verify**: `git status --porcelain` lists only `README.md` and new files under `tests/`.

## Test plan

This plan *is* the test plan. Totals: ≥ 30 Python test cases, ≥ 10 JS cases, exactly one
expected failure (the block-direction bug).

## Done criteria

- [ ] `python3 -m unittest discover -s tests` exits 0, output ends `OK (expected failures=1)`
- [ ] `node --test tests/js/` exits 0
- [ ] `git status --porcelain` shows only `README.md` modified and `tests/` added
- [ ] `docs/improve/README.md` status row updated

## STOP conditions

- Any pipeline function's real behavior differs from what this plan says it does (other
  than the direction bug) — record the observed behavior in your report; do not "fix" the test
  to match a guess and do not edit `pipeline/`.
- Importing a pipeline module has side effects (network, file writes). None should.
- `node --test` cannot import `site/js/data.js` unchanged.

## Maintenance notes

- `tests/fixtures/shard_cases.json` is the contract for search sharding. Plan 004 (adaptive
  shards) extends it; any change to `shard_of` or `searchShard` must update both and this file.
- When the design overhaul settles `pipeline/grid.py`, add a `test_grid.py` (cell assignment
  by center, `pre` share, zoom tags per grid).
- A GitHub Actions job running both commands is a cheap follow-up; it is deferred so this
  plan adds no workflow while `pages.yml` is the only one.
