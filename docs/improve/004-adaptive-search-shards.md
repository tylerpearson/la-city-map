# Plan 004: Split oversized search shards so typing an address never downloads 6 MB

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `docs/improve/README.md`.
>
> **Drift check (run first)**: `git diff --stat 764ee2d..HEAD -- pipeline/search_index.py pipeline/build.py site/js/data.js site/js/search.js docs/county-architecture.md tests/`
> Also run `git status --porcelain site/js/data.js site/js/search.js` in the main checkout: if
> either is being edited by someone else, STOP and report (the site is mid-redesign).

## Status

- **Priority**: P2
- **Effort**: M
- **Risk**: MED (data-contract change spanning pipeline and site; needs a coordinated publish)
- **Depends on**: `001-pipeline-test-baseline.md` (shard parity fixture). Coordinate with `003` if it has landed (bump `DATA_VERSION`).
- **Category**: perf
- **Planned at**: commit `764ee2d`, 2026-11-29
- **Status**: DONE. The first attempt stopped on the STOP condition: with a 4-character
  maximum, `aven` kept 32,441 entries county-wide (the Antelope Valley lettered streets
  "W Avenue J", "E Avenue K" and so on). The owner raised the maximum to 8 characters
  (`MAX_PREFIX`, enough for `avenuej`), keeping every other design decision. County-wide count
  with the final rule (roll read-only, every addressed parcel, no shape filter): 1,934 shards,
  largest `gran` 9,975 entries (~0.9 MB), none over `MAX_SHARD`; longest name 7 characters.

## Why this matters

Search is sharded by the first two characters of the street name. County-wide that leaves
very uneven files: `ca.json` is 6.7 MB (70,754 entries, ~1.4 MB gzipped), `ma.json` 6.5 MB,
`la`, `co`, `sa`, `pa` 4.2–4.7 MB; 72 of 384 shards hold more than 10,000 entries (average
shard: 0.5 MB). Typing "123 Ca…" — or opening any block on a "Ca…"/"Ma…" street, because
`blockPoints` reads the same shard — downloads and parses the whole file and normalizes every
label (`keysOf` in `site/js/search.js`). On a phone that is seconds of network plus a parse
spike, on the most common first interactions. Splitting only the oversized shards by one more
character caps every file at ~10k entries without changing the many small shards.

## Current state

- `pipeline/search_index.py:12-20`:
  ```python
  def shard_of(addr):
      """'1234 1/2 N Figueroa St #5' -> 'fi'; '12 W 5th St' -> '5t'. None when no street is left."""
      words = addr.split("#", 1)[0].lower().split()
      while words and re.fullmatch(r"[0-9/]+", words[0]):  # house number and fraction
          words.pop(0)
      if len(words) > 1 and words[0] in DIRECTIONS:
          words.pop(0)
      chars = re.sub(r"[^a-z0-9]", "", "".join(words))
      return chars[:2] or None
  ```
  `shards(parcels)` (`:42-54`) groups `entry(p)` rows by `shard_of(addr)` and sorts each by label.
- `pipeline/build.py:174-176` writes them:
  ```python
  shards = search_index.shards(ordered)
  write_json_dir(SITE_DATA / "search", shards)
  (SITE_DATA / "search/index.json").write_text(json.dumps({"shards": sorted(shards)}, **COMPACT))
  ```
- `site/js/data.js:15-20` `searchShard(text)` mirrors `shard_of`, and `:47-56` uses it:
  ```js
  const shards = new Set(searchIndex.shards);
  ...
  const searchEntries = (text) => {
    const shard = searchShard(text);
    return shard && shards.has(shard) ? shardEntries(shard) : Promise.resolve([]);
  };
  ```
  `blockPoints` (`:66-70`) calls `searchEntries(b.street)`.
- `site/js/search.js:87`: queries under 2 normalized characters return no results.
- Contract text in `docs/county-architecture.md`, "Search label" bullets: "Shard: the first
  two characters, `[a-z0-9]`, of the normalized street name…".

## Design (decided; follow it)

- Define `street_chars(addr)` = the normalized string `shard_of` computes today *before*
  `[:2]` (house number/fraction and a leading single-letter direction removed, `[^a-z0-9]` stripped).
- `MAX_SHARD = 10_000` entries. Build shards recursively: start from 2-character prefixes; a
  bucket with more than `MAX_SHARD` entries is split by one more character. Entries whose
  `street_chars` equals the prefix exactly (nothing left to split on) stay in a shard named by
  the prefix itself. Stop at `MAX_PREFIX = 8` characters even if still over the cap (owner
  decision, replacing the original 4: `aven` alone held 32,441 entries, and `avenuej` needs 7).
- `index.json` stays `{"shards": [...]}`; names now have length 2–8 (1 only for a
  one-character street, as today).
- **Lookup rule (both languages)**: a text's shard is the *longest* name in the shard set that
  is a prefix of its `street_chars`. None → no results.
- The site keeps a JS `searchShard(text, shards)`; with the old index (all names length 2) the
  rule gives exactly today's answer, so new site code works with old data.
- UX consequence (accepted): for a split prefix like `ca`, results start at the third street
  character. Queries already need 2+ characters; this adds one for the ~70 busiest prefixes.

## Commands you will need

| Purpose | Command | Expected |
|---|---|---|
| Python tests | `python3 -m unittest discover -s tests -v` | `OK` |
| JS tests | `node --test tests/js/` | `# fail 0` |
| Small build (worktree only) | `python3 -I pipeline/build.py --limit-bbox=-118.40,34.00,-118.20,34.15 --store /Users/tylerpearson/projects/la-city-map/data/raw/county.sqlite` | exit 0 |
| Serve site (worktree) | `python3 tools/serve.py 5175` | serves http://localhost:5175 |

For the small build, first `mkdir -p data/raw && ln -s /Users/tylerpearson/projects/la-city-map/data/raw/tra data/raw/tra` in the worktree. Never run `build.py` in the main checkout.

## Scope

**In scope**: `pipeline/search_index.py`, `pipeline/build.py` (only the 3 lines above, if
needed), `site/js/data.js` (`searchShard` and `searchEntries` only), `tests/test_search_index.py`,
`tests/js/search_shard.test.mjs`, `tests/fixtures/shard_cases.json`, `docs/county-architecture.md`
("Search label" bullets), `DATA_VERSION` (bump by 1, only if the file exists).

**Out of scope**: `site/js/search.js` matching/ranking, any CSS/HTML, block files, tiles,
`pipeline/grid.py`, `pipeline/tiles.sh`.

## Git workflow

Branch `advisor/004-adaptive-search-shards`, worktree `~/projects/la-city-map-wt/advisor-004-adaptive-search-shards`.
Plain imperative commit messages. Do not push or publish data.

## Steps

### Step 1: Python — split `shard_of` into `street_chars` + lookup

In `search_index.py`: add `street_chars(addr)` (today's body, returning `chars`), keep
`shard_of(addr)` as `chars[:2] or None` for compatibility, and add
`find_shard(addr, names)` implementing the longest-prefix rule (try lengths 8 down to 2).

**Verify**: `python3 -m unittest tests.test_search_index -v` → existing cases still pass.

### Step 2: Python — adaptive `shards()`

Rewrite `shards(parcels)` to bucket by `street_chars` then split recursively per the Design.
Keep each shard's entries sorted by label. Module constant `MAX_SHARD = 10_000`; let
`shards(parcels, max_shard=MAX_SHARD)` take it as a parameter for tests. Update the module
docstring to describe variable-length shard names.

Tests to add in `tests/test_search_index.py` (use `max_shard=3` with tiny synthetic parcels
built with `types.SimpleNamespace(props={"addr": ..., "kind": "h", "tax": 1, "by": 2000}, house_no=1, center=(0, 0), city="X")`):
- a bucket under the cap keeps its 2-char name;
- a bucket over the cap is split into 3-char names and no 2-char name remains unless an
  entry's `street_chars` is exactly the prefix;
- every input parcel appears in exactly one shard and `find_shard(addr, names)` returns that shard;
- splitting stops at `MAX_PREFIX` (8) characters, and an Avenue shard needs more than 4.

**Verify**: `python3 -m unittest discover -s tests -v` → `OK`.

### Step 3: JS — longest-prefix lookup

In `site/js/data.js`, change `searchShard(text)` to `searchShard(text, shards)` where
`shards` is a `Set`; compute the street chars exactly as today, then return the longest of
`chars.slice(0, 8)` … `slice(0, 2)` that `shards.has()`, else `null`. Update
`searchEntries` to `const shard = searchShard(text, shards); return shard ? shardEntries(shard) : Promise.resolve([]);`.
Update the comment above it to state the rule. `grep -rn "searchShard" site/js` must show no
other caller; if one exists, STOP.

Extend `tests/fixtures/shard_cases.json` to `[input, shardNames, expected]` triples (keep old
2-char cases by passing a names list of all their 2-char answers), add split cases
(`["123 Carmona Ave", ["ca","car","cas"], "car"]`, `["1 Ca", ["car"], null]`) and Avenue cases
(`"43210 W Avenue J, Lancaster"` and the typed query `"avenue j"` → `avenuej`), and update
both the Python and JS tests to use `find_shard` / `searchShard(text, new Set(names))`.

**Verify**: `node --test tests/js/` → `# fail 0`; Python tests → `OK`.

### Step 4: Real-data check

Small build (table). Then
`python3 -I -c "import json,glob,os; s=[(len(json.load(open(f))),f) for f in glob.glob('site/data/search/*.json') if not f.endswith('index.json')]; print(max(s))"`
→ max entry count ≤ 10,000 (or an 8-char shard; report it). Serve the worktree site, type
`123 Ca` then `123 Carm` in the search box (or, without a browser, check in Node that
`searchShard("123 Carmona Ave", names)` resolves to a file that exists) and confirm a result
list appears for the 4+ character query.

### Step 5: Contract + version

Update the "Search label" shard bullets in `docs/county-architecture.md` to the Design's
rule (names 2–8 chars, `MAX_SHARD`, `MAX_PREFIX`, longest-prefix lookup). If `DATA_VERSION` exists, bump it.

**Verify**: `grep -n "longest" docs/county-architecture.md` → ≥ 1 match.

## Done criteria

- [ ] Python and JS tests pass
- [ ] Step 4: largest shard ≤ 10,000 entries in the small build
- [ ] `git diff --name-only main` ⊆ in-scope list
- [ ] `docs/improve/README.md` row updated

## STOP conditions

- `site/js/data.js` or `site/js/search.js` has uncommitted edits in the main checkout or differs from the excerpts.
- A full-county count shows an 8-char shard still > 30,000 entries (would need a different scheme).
- The change seems to need edits to `search.js` ranking or UI.

## Maintenance notes

- Deploy order: new site code is backward-compatible with old data, so merge code first, then
  publish new data. Old site code with new data loses results for split prefixes.
- `blocks/<zip>.json` has the same shape of problem (largest 3.0 MB for 90650; opening any block
  in that ZIP loads it). Deferred: splitting by ZIP+street-prefix is a site change and the block
  panel is mid-redesign.
- Reviewer: check the lookup is identical in both languages (the shared fixture is the guard).
