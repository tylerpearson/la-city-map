# Plan 005: Make next year's roll refresh fail loudly instead of silently mixing years

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `docs/improve/README.md`.
>
> **Drift check (run first)**: `git diff --stat 764ee2d..HEAD -- pipeline/config.py pipeline/fetch.py pipeline/build.py pipeline/parcels.py README.md`
> On a mismatch with the excerpts below, STOP.

## Status

- **State**: DONE (store stamped with its roll year; build checks every row's RollYear; 2026 store passes)
- **Priority**: P2
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none. If plan 003 has landed, `build.py` already has a `manifest()`; add nothing to it.
- **Category**: bug (latent; triggers at the 2027 roll)
- **Planned at**: commit `764ee2d`, 2026-11-29

## Why this matters

The roll year is set in two unrelated places: `config.ROLL_YEAR = 2026` (written into
`meta.json` and shown to readers) and a hard-coded `…Assessor%20Parcel%20Data%20Roll%202026…`
URL in `fetch.py`. The store has no record of which year it holds, and `fetch.py` resumes from
its `progress` table, so after a completed fetch a rerun downloads nothing. When the 2027 roll
comes out, the natural edit — bump `config.ROLL_YEAR`, `FISCAL_YEAR`, `TRA_FILE` — produces a
site labelled 2027 built from the 2026 roll, with no error. Every roll row already carries a
`RollYear` field (`"2026"` for all sampled rows), so the check is cheap.

## Current state

- `pipeline/config.py:3-7`:
  ```python
  ROLL_YEAR = 2026
  FISCAL_YEAR = "2026-27"
  # Auditor-Controller ad valorem rates by tax rate area for FISCAL_YEAR.
  TRA_FILE = "data/raw/tra/x/TRA-2026-2027.csv"
  ```
  and `STORE = "data/raw/county.sqlite"` (`:19`).
- `pipeline/fetch.py:27-30`:
  ```python
  ROLL_URL = (
      "https://services.arcgis.com/RmCCgQtiZLDCtblq/arcgis/rest/services/"
      "Assessor%20Parcel%20Data%20Roll%202026/FeatureServer/0/query"
  )
  ```
  `open_store()` (`:76-84`) creates `roll`, `shapes`, `progress` tables; `stripes()` (`:87-96`)
  returns saved progress rows if any exist, so a finished source is never re-fetched.
  `"RollYear"` is in `ROLL_FIELDS` (`:36`); values are strings.
- `pipeline/build.py:45-53` `load_parcels(store, rates, bbox)` loops `store.roll()` rows.
  `build.py:139` logs `roll: N parcels` via `log(start, msg)`.
- Conventions: stdlib only; fatal errors use `raise SystemExit("message")` (see `fetch.py:104`,
  `split_tiles.py:58`).

## Commands you will need

| Purpose | Command | Expected |
|---|---|---|
| Compile | `python3 -m py_compile pipeline/*.py` | exit 0 |
| Tests (if `tests/` exists) | `python3 -m unittest discover -s tests -v` | `OK` |
| Small build (worktree only) | `python3 -I pipeline/build.py --limit-bbox=-118.24,34.12,-118.22,34.14 --store /Users/tylerpearson/projects/la-city-map/data/raw/county.sqlite` | exit 0 |

For the small build, first `mkdir -p data/raw && ln -s /Users/tylerpearson/projects/la-city-map/data/raw/tra data/raw/tra` in the worktree.

## Scope

**In scope**: `pipeline/config.py`, `pipeline/fetch.py`, `pipeline/build.py`, `README.md`
(a short "New roll year" subsection), `tests/test_roll_year.py` (create, only if `tests/` exists).

**Out of scope**: running `fetch.py` against the network (never in this plan); modifying the
real store `data/raw/county.sqlite` (open it read-only only); `site/`; `pipeline/grid.py`,
`pipeline/tiles.sh`, `pipeline/census.py` (other workstreams).

## Git workflow

Branch `advisor/005-roll-year-guard`, worktree `~/projects/la-city-map-wt/advisor-005-roll-year-guard`.
Plain imperative commit messages. Do not push.

## Steps

### Step 1: One source of truth for the year

In `fetch.py`, build the URL from config:
```python
ROLL_URL = (
    "https://services.arcgis.com/RmCCgQtiZLDCtblq/arcgis/rest/services/"
    f"Assessor%20Parcel%20Data%20Roll%20{config.ROLL_YEAR}/FeatureServer/0/query"
)
```
**Verify**: `python3 -I -c "import sys; sys.path.insert(0,'pipeline'); import fetch; print(fetch.ROLL_URL)"`
→ URL containing `Roll%202026`. (Importing `fetch` must not hit the network; it doesn't today.)

### Step 2: The store remembers its year

In `fetch.py:open_store()`, add `CREATE TABLE IF NOT EXISTS store_meta (key TEXT PRIMARY KEY, value TEXT)`.
Then, still in `open_store()`:
- read `SELECT value FROM store_meta WHERE key='roll_year'`;
- if absent, insert `str(config.ROLL_YEAR)`;
- if present and different from `str(config.ROLL_YEAR)`, `raise SystemExit(f"{STORE} holds the {stored} roll but config.ROLL_YEAR is {config.ROLL_YEAR}. Move the old store aside (or delete it) and fetch again.")`.

Do NOT run `fetch.py` to test this. Test `open_store` against a temp path by monkeypatching
`fetch.STORE` in a unit test (Step 4).

**Verify**: `python3 -m py_compile pipeline/fetch.py` → exit 0.

### Step 3: Build checks the rows' own year

In `build.py:load_parcels`, count rows whose `row["RollYear"]` is not `str(config.ROLL_YEAR)`
(compare as strings; rows with a missing `RollYear` count as mismatches). After the loop, if
any mismatched, `raise SystemExit(f"{n:,} roll rows are from another roll year than config.ROLL_YEAR={config.ROLL_YEAR} (e.g. {example}); refetch the store")`.
Do the count before the bbox filter so a dev build checks the same rows as a full one.
(`store.roll()` yields every row, so this costs one string compare per row.)

**Verify**: small build in the worktree → exit 0 and log line `roll: N parcels` as before.
Then `python3 -I -c "import sys; sys.path.insert(0,'pipeline'); import config; print(config.ROLL_YEAR)"` → `2026`.

### Step 4: Tests (only if `tests/` exists)

`tests/test_roll_year.py`:
- `open_store` on a temp path writes `roll_year`; calling it again with `config.ROLL_YEAR`
  patched to another value raises `SystemExit` (use `unittest.mock.patch.object(fetch, "STORE", tmp)` and `patch.object(config, "ROLL_YEAR", 2027)`).
- `build.load_parcels` with a fake store whose `roll()` yields one row with `RollYear "2025"`
  raises `SystemExit`. Build the row with every key in `fetch.ROLL_FIELDS` set to `None`
  plus the few `parcels.from_row` needs (`TaxRateArea "00004"`, `RollYear`, `isTaxableParcel "Y"`).
  Use `rates={"00004": 1.1}`.

**Verify**: `python3 -m unittest discover -s tests -v` → `OK`.

### Step 5: README

Add under "Build the data":
```markdown
### New roll year

Set `ROLL_YEAR`, `FISCAL_YEAR`, `TRA_FILE` and `RECENT_SALE_FROM` in `pipeline/config.py`, move
`data/raw/county.sqlite` aside, then fetch again. `fetch.py` refuses a store from another year
and `build.py` refuses rows from another year.
```
**Verify**: `grep -n "New roll year" README.md` → 1 match.

## Done criteria

- [ ] `grep -n "Roll%202026" pipeline/fetch.py` → no match (the year comes from config)
- [ ] Small build exits 0 with the real 2026 store
- [ ] Tests pass (if `tests/` exists)
- [ ] `git diff --name-only main` ⊆ in-scope list; `data/raw/county.sqlite` untouched (`git status` can't show it — confirm you never opened it writable)
- [ ] `docs/improve/README.md` row updated

## STOP conditions

- The real store's `RollYear` is not uniformly `"2026"` (the build in Step 3 fails on real data) — report the counts; don't loosen the check.
- Anything would open `data/raw/county.sqlite` for writing (`open_store()` does — never call it on the real path).

## Maintenance notes

- The existing 2026 store has no `store_meta` table; the first `fetch.py` run after this lands
  stamps it with the configured year. That is correct for 2026 and still safe next year because
  `build.py` checks the rows themselves.
- `RECENT_SALE_FROM` (recent-sale cutoff) should move with the roll year; consider deriving it
  as `ROLL_YEAR - 2` — deferred because it is a methodology choice for the owner.
