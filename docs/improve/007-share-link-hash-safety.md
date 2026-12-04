# Plan 007: A malformed share link cannot crash the app; tests for hash, history and search matching

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. Do not edit `docs/improve/README.md`; the owner
> maintains the index.
>
> **Drift check (run first)**: `git diff --stat f71b1d5..HEAD -- site/js/main.js site/js/regions.js site/js/search.js site/js/hash.js tests/js/regions.test.mjs tests/js/hash.test.mjs tests/js/search_match.test.mjs docs/county-architecture.md`
> On any change to an in-scope file, compare the "Current state" excerpts with the live code; on a mismatch, STOP.

## Status

- **Priority**: P2
- **Effort**: S
- **Risk**: LOW (pure functions move or gain exports; the only behavior change is that a hash with a broken percent-escape opens the default view instead of throwing)
- **Depends on**: none
- **Category**: bug + tests
- **Planned at**: commit `f71b1d5`, 2026-12-04
- **Findings**: 7 (a bad percent-escape in a share link crashes the page at load), 19 (hash, history and search-match logic has no tests)

## Why this matters

`site/js/main.js` decodes `location.hash` with a bare `decodeURIComponent` at module top level.
A shared link whose `%` escape was cut or garbled (a chat app trimming a URL, a stray `%` at the
end) throws `URIError` while the only module on the page evaluates, so the rail, map, search,
region switch and tour never start: the visitor sees a broken page. Separately, the rules that
write the hash (which view gets a URL, when Back gets a new entry) and the rule that orders
address suggestions are private to `main.js` and `search.js`, so a regression in either is only
caught by hand. After this plan, the share-link hash lives in one small pure module
(`site/js/hash.js`) that reads, writes and steps the URL and never throws on a bad hash, and
`node --test` covers it and the search ordering.

## Current state

Files:

- `site/js/main.js` — the page's only module entry (`site/index.html:60`, `type="module"`); wires data, store and views. Holds `currentHash`, `hashFor`, `urlFor`, `syncUrl`, `goToRegion`.
- `site/js/regions.js` — the regions model; also holds `parseHash` (lines 57-66).
- `site/js/search.js` — address autocomplete; `norm` and `match` are module-private.
- `tests/js/regions.test.mjs` — tests `parseHash` at lines 87-101 (two tests).
- `docs/county-architecture.md:245-248` — the "URL" bullet documents the hash and history rules.
- `tests/js/*.test.mjs` — `node --test` suite; 130 tests pass at `f71b1d5`.

`site/js/main.js:31-38` (top level, after a top-level `await`):

```js
31 const data = await loadData();
32 const { regions } = data;
33
34 // The page opens on the default region; a shared link opens on its block or region instead.
35 const opened = parseHash(currentHash(), regions.ids);
36 const sharedBlock = await data.block(opened.block);
```

`site/js/main.js:16` imports: `import { followRegion, parseHash } from "./regions.js";`

`site/js/main.js:93-105`:

```js
93  // The URL names the open block, or else a region other than the default.
94  const hashFor = ({ block, region }) => (block ? `#${block}` : region !== regions.default ? `#${region}` : "");
95  const urlFor = (hash) => hash || location.pathname + location.search;
96
97  // Closing a block is a step of its own, so Back reopens the block instead of landing on an entry
98  // that looks the same as the one before it. A region the camera follows replaces the entry; the
99  // switch pushes its own (goToRegion).
100 function syncUrl(state, prev) {
101   const hash = hashFor(state);
102   if (location.hash === hash) return;
103   if (!state.block && prev.block) history.pushState(null, "", urlFor(hash));
104   else history.replaceState(null, "", urlFor(hash));
105 }
```

`site/js/main.js:198-205` and `:212-225`:

```js
198 // The hash names a block, a region, or (empty) the default region.
199 window.addEventListener("hashchange", () => {
200   const { block, region = regions.default } = parseHash(currentHash(), regions.ids);
...
212 // Share links are #<block-key> or #<region>; older links used #b=<block-key>.
213 function currentHash() {
214   return decodeURIComponent(location.hash.slice(1));
215 }
216
217 // The region switch (and a region hash): close the panel, follow the region, fly to its home. A
218 // switch press is a step Back undoes (`push`); a hash change is already in the history.
219 function goToRegion(region, { push = false } = {}) {
220   const hash = hashFor({ region });
221   if (push && location.hash !== hash) history.pushState(null, "", urlFor(hash));
```

Browsers do not re-encode `%` in a fragment, so `#abc%E0`, `#x%zz`, `#...%` or a cut multibyte
escape such as `%E0%A4%A` reach `decodeURIComponent` unchanged and throw `URIError` (checked:
`node -e 'decodeURIComponent("%E0%A4%A")'` throws). A cleanly encoded old link still decodes:
`decodeURIComponent("b%3Dbroadway-100-even-90012")` is `b=broadway-100-even-90012`.

`site/js/regions.js:57-66`:

```js
57 // A URL hash (with or without its "#"): "" opens the default view, a region id that region, and
58 // anything else a block key ("b=<key>" from older links). Block keys always hold a "-".
59 export function parseHash(hash, ids) {
60   const text = hash.replace(/^#/, "");
61   if (!text) return {};
62   if (text.startsWith("b=")) return { block: text.slice(2) };
63   if (!text.includes("-") && ids.includes(text)) return { region: text };
64   return { block: text };
65 }
```

`parseHash` is used only by `main.js` (lines 16, 35, 200) and `tests/js/regions.test.mjs`.

`site/js/search.js:5-26`:

```js
5  const norm = (s) => s.toLowerCase().replace(/[^a-z0-9 ]/g, "").replace(/\s+/g, " ").trim();
6  const LIMIT = 8;
...
15 // Labels that start with the query first, then (from three characters) ones that contain it.
16 function match(entries, q) {
17   const keys = keysOf(entries);
18   const found = [];
19   for (let i = 0; i < keys.length && found.length < LIMIT; i++) if (keys[i].startsWith(q)) found.push(entries[i]);
20   if (q.length >= 3) {
21     for (let i = 0; i < keys.length && found.length < LIMIT; i++) {
22       if (!keys[i].startsWith(q) && keys[i].includes(q)) found.push(entries[i]);
23     }
24   }
25   return found;
26 }
```

`match` takes an already-normalized query (`search.js:86-90`: `const q = norm(query); ... matches = match(entries, q);`).
`keysOf` caches normalized labels in a `WeakMap` keyed by the entries array, so each test should
build its own array. An entry is an array whose first element is the label, e.g.
`["3731 Monteith Dr, Los Angeles", -118.34, 34.0]` (see `site/js/entry.js:1-5`). `search.js`
imports only `./entry.js`, and `createSearch` touches the DOM only when called, so the module
imports cleanly under node.

`docs/county-architecture.md:245-248`:

```markdown
- **URL**: `#<block-key>` for an open block, else `#<id>` for a region other than the default, else
  none. A hash with no `-` that is a region id is a region (`parseHash`); block keys always hold a
  `-`. Closing a block pushes a history entry; a region change alone replaces it. A `#<id>` link opens
  on that region's `home`.
```

Conventions (match them):

- ES modules, no bundler, no npm deps. Pure helpers are exported from small modules and tested with
  `node:test` + `node:assert/strict`; see `tests/js/regions.test.mjs` and `site/js/tour.js`
  (`tourStep` is a pure export beside `createTour`, tested in `tests/js/tour.test.mjs`).
- Comments are short plain sentences above the function saying what it returns or decides.
- No taglines or helper text in UI; this plan adds no UI copy.
- Block keys and region ids are public opaque ids; never put an owner name, AIN or APN in tests.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| JS tests | `node --test "tests/js/"*.test.mjs` | `ℹ fail 0` |
| Python tests | `python3 -m unittest discover -s tests` | `OK` |
| Both | `tools/test.sh` | exit 0 |
| Decode check | `node -e 'try{decodeURIComponent("%")}catch(e){console.log(e.name)}'` | `URIError` |

## Scope

**In scope** (the only files you should modify or create):

- `site/js/hash.js` (create)
- `site/js/main.js`
- `site/js/regions.js` (remove `parseHash` only)
- `site/js/search.js` (export `norm` and `match` only)
- `tests/js/hash.test.mjs` (create)
- `tests/js/regions.test.mjs` (remove the two `parseHash` tests and the import)
- `tests/js/search_match.test.mjs` (create)
- `docs/county-architecture.md` (the "URL" bullet only)

**Out of scope** (do NOT touch):

- Search sharding (`searchShard` in `site/js/data.js`) and the pipeline's `search_index.py`: plan 004 owns them; ranking and LIMIT stay exactly as they are.
- `createSearch`'s DOM behavior, `goToRegion`'s push rule, the `hashchange` handler's open/close logic: only the hash read/write is moved, not changed.
- `DATA_VERSION`, anything under `pipeline/`, `site/data/`, `data/`: no data change.
- A DOM harness for `main.js`: not needed; the logic moves into pure functions instead.
- `docs/improve/README.md`.

## Git workflow

- Work on the current branch of your worktree; do not create, switch or touch other branches.
- One commit per step, or one at the end. Message style from `git log`: an imperative sentence,
  e.g. `Run both test suites and refuse unpushed commits in deploy.sh`, ending with a blank line
  and the `Co-Authored-By:` trailer the operator gives you.
- Do NOT push, deploy, or open a PR.

## Steps

### Step 1: Create `site/js/hash.js` with a `parseHash` that never throws

Create `site/js/hash.js`. It owns the share-link hash: reading it, writing it, and how history
follows it. It imports nothing.

Move `parseHash` here from `site/js/regions.js:57-65` (delete it there, with its comment). It now
takes the hash as `location.hash` gives it, percent-escapes and all, and decodes it itself; a
broken escape opens the default view:

```js
// The share link: the URL hash that names the open block or region, and how history follows it.

// A hash as location.hash gives it (with or without its "#", escapes and all): "" opens the
// default view, a region id that region, and anything else a block key ("b=<key>" from older
// links). Block keys always hold a "-". A hash with a broken %-escape (a link cut or garbled
// in transit) opens the default view.
export function parseHash(hash, ids) {
  let text;
  try {
    text = decodeURIComponent(hash.replace(/^#/, ""));
  } catch {
    return {};
  }
  if (!text) return {};
  if (text.startsWith("b=")) return { block: text.slice(2) };
  if (!text.includes("-") && ids.includes(text)) return { region: text };
  return { block: text };
}
```

Only the `decodeURIComponent` call sits inside the `try`; a non-string `hash` must still throw.

**Verify**: `grep -n "parseHash" site/js/regions.js` → no output; `grep -c "export function parseHash" site/js/hash.js` → `1`.

### Step 2: Move `hashFor` into `hash.js` and add the history rule `urlStep`

Add to `site/js/hash.js`:

```js
// The hash that names a view: the open block, or else a region other than the default, or "".
export function hashFor({ block, region }, defaultId) {
  return block ? `#${block}` : region !== defaultId ? `#${region}` : "";
}

// How the URL follows a state change, given the hash it has now: null when it already names the
// view, else the new hash and whether it is a step of its own. Closing a block pushes, so Back
// reopens the block instead of landing on an entry that looks the same; anything else (a region
// the camera follows, a block opened or swapped) replaces.
export function urlStep(state, prev, current, defaultId) {
  const hash = hashFor(state, defaultId);
  if (current === hash) return null;
  return { hash, push: !state.block && !!prev.block };
}
```

This is exactly the rule in `main.js:100-105` today; do not change it.

**Verify**: `node -e 'import("./site/js/hash.js").then(h=>console.log(JSON.stringify([h.parseHash("#abc%E0",["la"]),h.hashFor({block:null,region:"sf"},"la"),h.urlStep({block:null,region:"la"},{block:"a-1"},"#a-1","la")])))'` (run from the worktree root) → `[{},"#sf",{"hash":"","push":true}]`

### Step 3: Switch `main.js` to `hash.js`

In `site/js/main.js`:

1. Line 16: `import { followRegion } from "./regions.js";` and add `import { parseHash, hashFor, urlStep } from "./hash.js";` beside it.
2. Line 35: `const opened = parseHash(location.hash, regions.ids);`
3. Line 200: `const { block, region = regions.default } = parseHash(location.hash, regions.ids);`
4. Delete `currentHash` and its comment (lines 212-215). The comment's content now lives on `parseHash`.
5. Delete the local `hashFor` and its comment (lines 93-94). Keep `urlFor` (line 95); give it its own one-line comment if it loses context, e.g. `// An empty hash drops the "#" from the URL.`
6. Replace `syncUrl` (lines 97-105) with:

```js
// The switch pushes its own entry (goToRegion).
function syncUrl(state, prev) {
  const step = urlStep(state, prev, location.hash, regions.default);
  if (step) history[step.push ? "pushState" : "replaceState"](null, "", urlFor(step.hash));
}
```

7. In `goToRegion` (line 220): `const hash = hashFor({ region }, regions.default);`

**Verify**: `grep -n "currentHash\|decodeURIComponent\|const hashFor" site/js/main.js` → no output; `grep -n "parseHash\|hashFor\|urlStep" site/js/main.js` → the import line plus uses at the old lines 35, 200, syncUrl and goToRegion; `node --check site/js/main.js` → exit 0 (top-level await in a module: if `--check` rejects it, use `node --input-type=module --check < site/js/main.js`; either exiting 0 is fine).

### Step 4: Move and add the hash tests

1. In `tests/js/regions.test.mjs`, remove `parseHash` from the import on line 3 and delete the two tests `parseHash: empty, a region, a block, an old b= link` and `parseHash: a word that is no region is read as a block (and finds none)` (lines 87-101).
2. Create `tests/js/hash.test.mjs` (pattern: `tests/js/regions.test.mjs`; `import { parseHash, hashFor, urlStep } from "../../site/js/hash.js";`, `const ids = ["la", "sf"];`) with these tests:
   - The two moved tests, assertions unchanged.
   - `parseHash: an escaped hash decodes` — `parseHash("#b%3Dbroadway-100-even-90012", ids)` → `{ block: "broadway-100-even-90012" }`; `parseHash("%73f", ids)` → `{ region: "sf" }`.
   - `parseHash: a broken escape opens the default view` — each of `"%"`, `"#abc%E0"`, `"x%zz"`, `"broadway-100-even-90012%"`, `"%E0%A4%A"` → `{}`.
   - `hashFor: the block, else a region other than the default, else nothing` — `{block:"a-1",region:"sf"}` → `"#a-1"`; `{block:null,region:"sf"}` → `"#sf"`; `{block:null,region:"la"}` → `""` (defaultId `"la"`).
   - `hashFor and parseHash agree` — for each of `{block:"broadway-100-even-90012",region:"la"}`, `{block:null,region:"sf"}`, `{block:null,region:"la"}`: `parseHash(hashFor(v,"la"), ids)` equals `{block}`, `{region:"sf"}`, `{}` respectively.
   - `urlStep: nothing when the URL already names the view` — `urlStep({block:"a-1",region:"la"}, {block:null,region:"la"}, "#a-1", "la")` → `null`.
   - `urlStep: closing a block is a step of its own` — `urlStep({block:null,region:"la"}, {block:"a-1",region:"la"}, "#a-1", "la")` → `{ hash: "", push: true }`; and with region `"sf"` → `{ hash: "#sf", push: true }`.
   - `urlStep: opening or swapping a block replaces` — from `{block:null}` to `{block:"a-1"}` with current `""` → `{ hash: "#a-1", push: false }`; from `"a-1"` to `"b-2"` with current `"#a-1"` → `{ hash: "#b-2", push: false }`.
   - `urlStep: a region the camera follows replaces` — `urlStep({block:null,region:"sf"}, {block:null,region:"la"}, "", "la")` → `{ hash: "#sf", push: false }`.

**Verify**: `node --test tests/js/hash.test.mjs tests/js/regions.test.mjs` → `ℹ fail 0`, and `hash.test.mjs` reports 10 tests.

### Step 5: Export `norm` and `match` from `search.js` and test them

In `site/js/search.js`, change only `const norm` → `export const norm` (line 5) and
`function match` → `export function match` (line 16). Nothing else in the file changes.

Create `tests/js/search_match.test.mjs` (`import { norm, match } from "../../site/js/search.js";`).
Build entries with a helper such as `const entries = (...labels) => labels.map((l) => [l, 0, 0]);`
and call `match(list, norm(query))`, a fresh array per test. Tests:

- `norm lowercases, drops punctuation and folds spaces` — `norm("  123 N. Main  St, Los Angeles ")` → `"123 n main st los angeles"`.
- `labels that start with the query come before ones that contain it` — labels `["9 Elm St, X", "100 Main St, X", "12 Main St, X", "1000 Main Ave, X"]`, query `"100"` → labels in order `["100 Main St, X", "1000 Main Ave, X"]` (only prefixes, since "100" is not inside the others); then query `"main"` with labels `["12 Main St, X", "Main St Market, X"]` → `["Main St Market, X", "12 Main St, X"]`.
- `under three characters only prefixes match` — labels `["12 Elm St, X", "El Monte Ave, X"]`, query `"el"` → `["El Monte Ave, X"]`.
- `a label that starts with the query is not listed twice` — labels `["Main St, X"]`, query `"main"` → exactly one result.
- `at most eight, prefixes first` — 10 labels containing but not starting with `"oak"` (`"1 Oak St, X"` … `"10 Oak St, X"`) followed by 3 starting with it (`"Oak Ln 1, X"` …): query `"oak"` → 8 results, the first three are the `"Oak Ln"` labels.

**Verify**: `node --test tests/js/search_match.test.mjs` → 5 tests, `ℹ fail 0`.

### Step 6: Update the architecture doc and run everything

In `docs/county-architecture.md`, "URL" bullet (lines 245-248): change `(\`parseHash\`)` to
`(\`parseHash\` in \`site/js/hash.js\`)` and append one sentence after "...a region change alone
replaces it.": `A hash with a broken %-escape opens the default view.` Change nothing else.

**Verify**:
- `tools/test.sh` → exit 0; the node run reports `ℹ tests 143` (130 − 2 moved + 10 + 5) and `ℹ fail 0`; unittest prints `OK`.
- `git status --short` lists only the in-scope files.

### Step 7 (optional): Browser check

Only if a full build is available as `site/data/` in this worktree (it is not tracked; do NOT copy
or symlink it from the main checkout while a rebuild runs there). If absent, skip this step and
say so in your report; the node tests are the gate.

Serve with `python3 tools/serve.py <free port>`, then with gstack browse
(`GSTACK_DISABLE_GPU=off ~/.claude/skills/gstack/browse/dist/browse`): `goto
http://127.0.0.1:<port>/#abc%E0`, then `js "document.querySelector('#rail-body').childElementCount"`
→ a number above 0 (the rail rendered). Stop the server and browse afterwards.

## Test plan

- `tests/js/hash.test.mjs` (new, 10 tests): the two moved `parseHash` tests, escaped-hash decoding,
  five broken escapes → `{}`, `hashFor` cases, `hashFor`/`parseHash` round trip, and the four
  `urlStep` rules (no-op, close pushes, open/swap replaces, region follow replaces).
- `tests/js/search_match.test.mjs` (new, 5 tests): `norm`, prefix-before-contains ordering, the
  three-character contains threshold, no duplicates, the limit of 8 with prefixes first.
- Pattern: `tests/js/regions.test.mjs`.
- `tools/test.sh` → both suites pass; node reports 143 tests.

## Done criteria

- [ ] `tools/test.sh` exits 0; node reports `ℹ tests 143` and `ℹ fail 0`
- [ ] `grep -rn "decodeURIComponent" site/js` → only `site/js/hash.js`
- [ ] `grep -n "parseHash" site/js/regions.js tests/js/regions.test.mjs` → no output
- [ ] `grep -n "currentHash\|const hashFor" site/js/main.js` → no output
- [ ] `grep -n "^export const norm\|^export function match" site/js/search.js` → 2 lines
- [ ] `git status --short` shows only in-scope files; no `site/data`, `DATA_VERSION` or `pipeline/` change

## STOP conditions

Stop and report back if:

- `main.js`, `regions.js` or `search.js` don't match the excerpts (lines may shift; content must match).
- `parseHash` has a caller other than `main.js` and `tests/js/regions.test.mjs` (`grep -rn parseHash site tests`).
- Importing `site/js/search.js` under node fails because of a DOM reference at module level.
- Any existing test (other than the two moved ones) changes outcome, or the node count after step 6 is not 143 (report the actual count and why).
- Making a step work seems to need a change to `createSearch`, the `hashchange` open/close logic, `goToRegion`'s push rule, or the search ranking.

## Maintenance notes

- `hash.js` is now the one place that knows the share-link format. A new hash form (say, a
  searched place) goes into `parseHash`/`hashFor` together, with a round-trip test.
- `urlStep` compares against the raw `location.hash`. That works because block keys and region ids
  are plain ASCII with `-`; if keys ever carry characters a browser percent-encodes, compare
  against the encoded hash (`"#" + encodeURIComponent(...)`) instead.
- A broken link falls back to the default view rather than guessing a block; a reviewer should
  confirm that `{}` is preferred over trying the raw text as a key (the raw text would name no block anyway).
- Reviewers: check that `syncUrl`'s push/replace behavior is byte-for-byte the old rule, and that
  `search.js` gained only two `export` keywords.
- Deferred: a DOM-level test of `main.js` startup. Its top-level `await loadData()` and MapLibre
  import make a harness costly; the pure functions above carry the logic instead.
