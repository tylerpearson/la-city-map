# Plan 002: Stop merging N/S (and E/W) halves of a street into one block face

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `docs/improve/README.md`.
>
> **Drift check (run first)**: `git diff --stat 764ee2d..HEAD -- pipeline/parcels.py pipeline/blocks.py docs/county-architecture.md tests/`
> If `pipeline/parcels.py` or `pipeline/blocks.py` changed since this plan was written, compare
> the "Current state" excerpts against the live code; on a mismatch, STOP.

## Status

- **Priority**: P1
- **Effort**: S
- **Risk**: MED (changes public block keys for directional streets; see Maintenance notes)
- **Depends on**: `docs/improve/001-pipeline-test-baseline.md` (its expected-failure test becomes a passing test here)
- **Category**: bug
- **Planned at**: commit `764ee2d`, 2026-11-29
- **Status**: DONE. Manhattan Beach bbox build: 669 faces, 0 mixed (63 direction-prefixed keys). Takes effect on the site after a full rebuild, tiles.sh and publish_data.sh.

## Why this matters

A "block face" is the site's core comparison: the houses on one side of one hundred-block,
lined up so a reader sees neighbours paying very different bills. The key that groups houses
ignores the street's direction prefix, so `100 N Dianthus St` and `100 S Dianthus St` in
Manhattan Beach (90266) — two different stretches of road — land on the same "block". In the
published data (built from `764ee2d`), **3,441 of 157,474 block faces (2.2%) mix houses from
two directional halves of a street**, e.g. `aviation-blvd-100-odd-90266`,
`dianthus-st-200-odd-90266` (14 houses, N and S mixed). Those pages compare houses that are
not neighbours and order them by house number as if they were one row.

## Current state

- `pipeline/parcels.py:78-84` builds the key from `SitusStreet` only:
  ```python
  def block_key(row):
      """{street-slug}-{hundred}-{even|odd}-{zip5}; the ZIP is always the last part."""
      n, street, z = row["SitusHouseNo"], (row["SitusStreet"] or "").strip(), zip5(row)
      if not n or not street or not z:
          return None
      side = "even" if n % 2 == 0 else "odd"
      return f"{street.lower().replace(' ', '-')}-{(n // 100) * 100}-{side}-{z}"
  ```
- `SitusDirection` on the roll is `" "` (blank, ~94% of rows), `"N"`, `"S"`, `"E"` or `"W"`
  (sampled from the store). `address()` at `pipeline/parcels.py:40` already includes it in the
  display address, title-cased (`"100 N Dianthus St"`).
- `pipeline/blocks.py:17-19` consumes the key and the address:
  ```python
  houses.sort(key=lambda h: int(h["addr"].split()[0]) if h["addr"].split()[0].isdigit() else 0)
  street = houses[0]["addr"].split(" ", 1)[1]
  hundred, side = key.rsplit("-", 3)[-3:-1]
  ```
  `rsplit("-", 3)` reads hundred/side from the right, so a longer street slug on the left is safe.
- `pipeline/blocks.py:30` `by_zip` takes the ZIP as the key's last `-` part — unaffected.
- The site uses the key opaquely: as the URL hash (`site/js/main.js:149-150`, `#<key>` or
  `#b=<key>`) and to find the ZIP file (`site/js/data.js:34`, last `-` part). No site change is needed.
- Contract text, `docs/county-architecture.md` (section "Block key"):
  `**Block key.** Unchanged: \`{street-slug}-{hundred}-{even|odd}-{zip5}\`. The ZIP is always the last \`-\`-separated part, so the site finds a block's file from its key alone.`

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Unit tests | `python3 -m unittest discover -s tests -v` | ends `OK` |
| Small real build (in your worktree; see Step 3) | `python3 -I pipeline/build.py --limit-bbox=-118.42,33.87,-118.39,33.90 --store /Users/tylerpearson/projects/la-city-map/data/raw/county.sqlite` | exit 0, logs `blocks: N faces` |

## Scope

**In scope**:
- `pipeline/parcels.py` — `block_key` only
- `tests/test_parcels.py` — remove the `expectedFailure` decorator from the direction test; add cases
- `docs/county-architecture.md` — the "Block key" paragraph only

**Out of scope**:
- `site/` (another workstream is redesigning it; the key is opaque to the site).
- `pipeline/blocks.py` — its parsing already tolerates a longer slug. Do not change the
  `street` label logic even though `"1/2 N Main St"` labels are imperfect; that is a separate,
  cosmetic issue.
- `site/data/` in the main checkout — never run `build.py` there with `--limit-bbox`
  (it would overwrite the county-wide data with a small area).
- Search shards, ids, tiles: unaffected.

## Git workflow

- Branch `advisor/002-block-key-direction`, worktree at `~/projects/la-city-map-wt/advisor-002-block-key-direction`.
- One commit, e.g. `Keep N/S halves of a street on separate block faces`.
- Do not push.

## Steps

### Step 1: Include the direction in the slug

Change `block_key` so a non-blank `SitusDirection` is prefixed to the street slug:
```python
def block_key(row):
    """{dir-}{street-slug}-{hundred}-{even|odd}-{zip5}; dir is the street's N/S/E/W prefix when it
    has one. The ZIP is always the last part."""
    n, street, z = row["SitusHouseNo"], (row["SitusStreet"] or "").strip(), zip5(row)
    if not n or not street or not z:
        return None
    direction = (row["SitusDirection"] or "").strip().lower()
    slug = "-".join(p for p in (direction, street.lower().replace(" ", "-")) if p)
    side = "even" if n % 2 == 0 else "odd"
    return f"{slug}-{(n // 100) * 100}-{side}-{z}"
```
A blank direction yields exactly today's key, so ~94% of keys (and links to them) don't change.

**Verify**: `python3 -I -c "import sys; sys.path.insert(0,'pipeline'); import parcels as p; r={'SitusHouseNo':120,'SitusStreet':'DIANTHUS ST','SitusDirection':'N','SitusZIP5':'90266'}; print(p.block_key(r)); r['SitusDirection']=' '; print(p.block_key(r))"`
→ `n-dianthus-st-100-even-90266` then `dianthus-st-100-even-90266`.

### Step 2: Tests

In `tests/test_parcels.py`: remove `@unittest.expectedFailure` from the direction test. Add:
blank direction `" "` and `None` give the old key; `"S"` gives `s-…`; a two-word street with
a direction (`"W"`, `"OLYMPIC BLVD"`) gives `w-olympic-blvd-…`. In `tests/test_blocks.py`, add
a case where a key `n-dianthus-st-200-odd-90266` parses to `hundred == 200`, `side == "odd"`.

**Verify**: `python3 -m unittest discover -s tests -v` → `OK` with no expected failures.

### Step 3: Real-data check on a small area (worktree only)

In your worktree (never the main checkout): `mkdir -p data/raw && ln -s /Users/tylerpearson/projects/la-city-map/data/raw/tra data/raw/tra`,
then run the small build from the table above (Manhattan Beach). Then:
```bash
python3 -I - <<'PY'
import json, glob, re
mixed = total = 0
for f in glob.glob("site/data/blocks/*.json"):
    for k, b in json.load(open(f)).items():
        total += 1
        dirs = set()
        for h in b["houses"]:
            w = [x for x in h["addr"].split()[1:] if not re.fullmatch(r"[0-9/]+", x)]
            dirs.add(w[0] if w and w[0] in ("N", "S", "E", "W") else "")
        mixed += len(dirs) > 1
print(total, mixed)
PY
```
**Verify**: second number is `0`; first is > 0. Then delete the worktree's `site/data/` and `data/build/` and the symlink.

### Step 4: Update the contract

Replace the "Block key" paragraph in `docs/county-architecture.md` with:
`**Block key.** \`{dir-}{street-slug}-{hundred}-{even|odd}-{zip5}\`, where \`dir\` is the street's lower-case N/S/E/W prefix and is left out (with its dash) when the roll has none. The ZIP is always the last \`-\`-separated part, so the site finds a block's file from its key alone.`

**Verify**: `grep -n "dir-" docs/county-architecture.md` → one match in the Block key paragraph.

## Done criteria

- [ ] `python3 -m unittest discover -s tests` → `OK`, zero expected failures
- [ ] Step 3 script printed `<n> 0`
- [ ] `git diff --name-only main` lists only `pipeline/parcels.py`, `tests/test_parcels.py`, `tests/test_blocks.py`, `docs/county-architecture.md`
- [ ] `docs/improve/README.md` status row updated

## STOP conditions

- Plan 001's tests don't exist — STOP (this plan needs them).
- `SitusDirection` holds values other than blank/N/S/E/W in the bbox build (print a
  `collections.Counter` if Step 3 output looks off) — report the values.
- Step 3 still shows mixed faces — there is another merge path; report examples.
- The site turns out to parse the block key beyond "last `-` part is the ZIP" (`grep -rn "split(\"-\")\|lastIndexOf(\"-\")" site/js`) — report before changing anything.

## Maintenance notes

- **Shared links**: block URLs for directional streets (`#dianthus-st-200-odd-90266`) stop
  resolving after the next published build; they become `#n-…`/`#s-…`. The site launched
  recently, so this is accepted. If the owner wants old links to keep working, the follow-up is
  a site-side fallback (on a missing key, try the `n-`/`s-`/`e-`/`w-` variants in the same ZIP
  file and open the one that exists) — deferred because `site/` is mid-redesign.
- The fix takes effect only after a full `build.py` → `tiles.sh` (parcel tiles carry `blk`) →
  `publish_data.sh` run.
- Reviewer: confirm the blank-direction key is byte-identical to the old one.
