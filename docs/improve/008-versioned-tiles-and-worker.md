# Plan 008: Per-build versioned tile archives in R2, edge caching, worker hardening and tests

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. Do not edit `docs/improve/README.md`; the owner
> maintains the index. Never deploy, push, run `tools/deploy.sh`, `tools/upload_tiles.sh`,
> `tools/prune_tiles.sh` against the real bucket, or any wrangler command that writes: every
> script in this plan is exercised only through tests that put a fake `npx` on `PATH`.
>
> **Drift check (run first)**: `git diff --stat 5f4184b..HEAD -- worker/ wrangler.jsonc site/js/tiles.js site/js/data.js site/js/map.js site/js/main.js tools/serve.py tools/upload_tiles.sh tools/deploy.sh tests/ README.md docs/county-architecture.md`
> On any change to an in-scope file, compare the "Current state" excerpts with the live code; on a mismatch, STOP.

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: MED (changes the R2 key layout, the Worker's routing and the URLs the site builds for
  every archive; no pipeline or data-contract change)
- **Depends on**: none (plan 006, DONE, supplies `tools/test.sh`, `tools/wrangler.sh` and `tests/test_deploy.py`)
- **Category**: bug (deploy consistency) + perf + security (hardening) + tests
- **Planned at**: commit `5f4184b`, 2026-12-04
- **Findings**: 2 (with its duplicates 13 and 20: R2 archives are overwritten in place, so a deploy
  mixes builds), 14 (no edge cache in the Worker), 9 (Worker edge cases: bad escape, wrong 304,
  ranges past the end), 18 (no tests for the Worker's range handling or `tiles.js` key math)

## Why this matters

The map's tiles live in R2 under fixed keys (`parcels/351-817.pmtiles`, `cells.pmtiles`) and
`tools/deploy.sh` overwrites them before `wrangler deploy` swaps the static JSON and code. So
during every data deploy, and forever after a failed deploy or a `wrangler rollback`, old code and
old `parcels/index.json`, blocks and search read new tiles: a parcel's tile tax can disagree with
its receipt, a new `blk` opens no receipt, and any open tab keeps the header and directory pmtiles
cached in memory and reads byte offsets from a replaced file (garbled or blank parcels until
reload). Nothing detects this, because `tiles.js`'s custom source never returns an ETag. After this
plan every build's archives sit under their own prefix `v/<build id>/` that is never overwritten;
the site builds tile URLs from `meta.json`'s `build.id`, so a deploy switches code, JSON and tiles
together; old tabs and rollbacks keep reading their own build; versioned archives are served
`immutable` and cached whole at Cloudflare's edge; the Worker answers malformed requests with
400/404/412/416 instead of exceptions; and both the Worker and the tile key math have tests.

## Current state

Files (all read at `5f4184b`):

- `worker/index.js` — the only Worker code: serves `*.pmtiles` from R2 by byte range.
- `wrangler.jsonc` — routes `*.pmtiles` paths to the Worker (`run_worker_first`).
- `tools/upload_tiles.sh` — uploads changed archives to R2 under fixed keys; called by `deploy.sh`.
- `tools/deploy.sh` — the deploy gate; uploads tiles, then `wrangler deploy` (lines 59-64).
- `tools/wrangler.sh` — defines `wrangler()` at the pinned version; sourced by the tools scripts.
- `site/js/tiles.js` — `ArchiveSource` (pmtiles `Source`), `RegionalSet` (z11-split parcel archives).
- `site/js/data.js` — `loadData()`; loads `data/meta.json` (which carries `build.id`).
- `site/js/map.js` — `addLayers(map, { parcelsDir, cellsUrl, tractsUrl, regions })`.
- `site/js/main.js` — calls `addLayers` with hard-coded archive paths (line 163).
- `tools/serve.py` — local dev server with Range support; serves `site/` as-is.
- `pipeline/split_tiles.py` — names parcel archives `<x>-<y>` by z11 ancestor (`region_of`).
- `tests/test_deploy.py` — hermetic deploy-gate test with a fake `npx`; the pattern for new shell-script tests.
- `tests/js/*.test.mjs` — `node --test` suites that import `site/js/*.js` directly (no package.json; Node 24 detects ESM).

### The Worker today

`worker/index.js:7-38`:

```js
const CACHE = "public, max-age=3600";

export default {
  async fetch(request, env) {
    if (request.method !== "GET" && request.method !== "HEAD") {
      return new Response(null, { status: 405, headers: { allow: "GET, HEAD" } });
    }
    const { pathname } = new URL(request.url);
    const key = decodeURIComponent(pathname.replace(/^\/data\//, ""));   // line 15: URIError on a bad escape -> 500
    if (!key.endsWith(".pmtiles") || key.includes("..")) return new Response("Not found", { status: 404 });

    const object = await env.DATA.get(key, { range: request.headers, onlyIf: request.headers });  // line 18
    if (object === null) return new Response("Not found", { status: 404 });

    const headers = new Headers();
    object.writeHttpMetadata(headers);
    headers.set("etag", object.httpEtag);
    headers.set("accept-ranges", "bytes");
    headers.set("cache-control", CACHE);
    // A failed precondition (If-None-Match and friends) returns metadata without a body.
    if (!("body" in object)) return new Response(null, { status: 304, headers });   // line 27: If-Match failures too
    ...
```

`worker/index.js:40-49` (`byteRange`, not exported, no check for `start >= size`):

```js
function byteRange(range, size) {
  if (!range) return null;
  // The object carries every key, unset ones as undefined.
  if (range.suffix !== undefined) return { start: Math.max(0, size - range.suffix), end: size - 1 };
  const start = range.offset ?? 0;
  const length = range.length ?? size - start;
  if (start === 0 && length >= size) return null;
  return { start, end: Math.min(size, start + length) - 1 };
}
```

There is no `caches.default` use: every tile read at every zoom (cells below z13, parcels from z13)
is an R2 read from the bucket's home region. Worker responses on a custom domain are not cached by
the CDN, because the Worker runs in front of it.

`wrangler.jsonc:9-13`:

```jsonc
  "assets": {
    "directory": "./site",
    "not_found_handling": "none",
    "run_worker_first": ["/data/*.pmtiles", "/data/parcels/*.pmtiles"]
  },
```

### The upload and the deploy order

`tools/upload_tiles.sh:21-35` (keys are the bare path under `site/data/`; the record
`data/build/r2-uploaded.txt` holds `key md5` lines, today 69 of them: `cells.pmtiles` plus 68 parcel archives):

```bash
(cd site/data && find . -name '*.pmtiles' | sed 's|^\./||' | sort) | while read -r key; do
  sum=$(md5 -q "site/data/$key" 2>/dev/null || md5sum "site/data/$key" | cut -d' ' -f1)
  grep -qxF "$key $sum" "$RECORD" || echo "$key $sum" >> "$todo"
done
...
put() {
  local key=$1 sum=$2
  wrangler r2 object put "$BUCKET/$key" --file "site/data/$key" \
    --content-type application/octet-stream --remote >/dev/null 2>&1 \
    && echo "$key $sum"
}
```

`tools/deploy.sh:59-64`:

```bash
if [ -n "$dry_run" ]; then
  wrangler deploy --dry-run
else
  tools/upload_tiles.sh
  wrangler deploy
fi
```

### The site

`site/js/main.js:162-164`:

```js
map?.on("load", () => {
  addLayers(map, { parcelsDir: "data/parcels", cellsUrl: "data/cells.pmtiles", tractsUrl: "data/tracts.geojson",
    regions });
```

`site/js/map.js:100-108`:

```js
export function addLayers(map, { parcelsDir, cellsUrl, tractsUrl, regions }) {
  ...
  map.addSource(PARCELS, {
    type: "vector", url: regionalSource(PARCELS, parcelsDir),
    ...
  map.addSource(CELLS, { type: "vector", url: pmtilesSource(cellsUrl) });
```

`site/js/data.js:60-64` and `:101` (`main.js:32` does `const data = await loadData();` before the map starts):

```js
export async function loadData({ dataDir = "data", contentDir = "content" } = {}) {
  const [meta, searchIndex, regionsJson, fairness] = await Promise.all([
    getJSON(`${dataDir}/meta.json`),
  ...
  return { meta, regions, areas: searchIndex.areas ?? [], block, blockPoints, searchEntries };
```

`site/js/tiles.js:17-41` (`ArchiveSource`; `getBytes` ignores pmtiles' 4th `etag` argument and returns no `etag`):

```js
class ArchiveSource {
  constructor(url) { this.url = url; this.whole = null; }
  getKey() { return this.url; }
  async getBytes(offset, length, signal) {
    if (!this.whole) {
      const r = await fetch(this.url, { signal, headers: { Range: `bytes=${offset}-${offset + length - 1}` } });
      if (!r.ok) throw new Error(`${this.url}: ${r.status}`);
      if (r.status === 206) return { data: await r.arrayBuffer() };
      // Another read may have started the whole download while this one waited.
      this.whole ??= r.arrayBuffer().catch((err) => { this.whole = null; throw err; });
    }
    const buf = await this.whole;
    return { data: buf.slice(offset, offset + length) };
  }
}
```

(The real file spreads the constructor and the `catch` over several lines; the logic is as shown.)

`site/js/tiles.js:63-99`: `RegionalSet(name, dir)` fetches `index.json` from `dir` (line 72) and
opens archives at `new URL(\`${key}.pmtiles\`, this.dir)` (line 88). The archive key is line 95:
`` const key = `${x >> (z - zoom)}-${y >> (z - zoom)}`; `` (XYZ y). `tileAt` (lines 113-120) is
private. `regionalSource(name, dir)` is at lines 125-137.

`pipeline/split_tiles.py:25-28` (the Python side of the same key; takes a **TMS** y and flips it):

```python
def region_of(z, x, tms_y):
    y = (1 << z) - 1 - tms_y  # MBTiles rows are TMS; regions are named in XYZ
    shift = z - REGION_ZOOM
    return x >> shift, y >> shift
```

`tools/serve.py` (`DevHandler`, usage `python3 tools/serve.py [port] [directory]`) serves files by
their path under the directory; it has no path rewriting.

### Data facts the design relies on

- `meta.json` already carries `build.id`, format `YYYYMMDDTHHMMSSZ` (UTC), e.g. `20261204T182316Z`
  (docs/county-architecture.md "Build manifest"). `tools/check_build.py` (run by `deploy.sh`)
  refuses unless `parcels/index.json` carries the same build id as `meta.json`.
- Archives: `site/data/cells.pmtiles` (largest, about 21 MB) and `site/data/parcels/<x>-<y>.pmtiles`
  (each at most about 16 MB; about 280 MB in all).
- `docs/county-architecture.md:217-219` documents the workaround this plan removes:
  "**Tile change is additive.** R2 keys are unversioned, so tiles only gain `rg`; …"

### External facts (checked against the docs on 2026-12-04; cite them in code comments where noted)

- **pmtiles 4.5.0** (`site/index.html:23`, `src/index.ts`): `Source.getBytes(offset, length, signal?, etag?)`
  returns `RangeResponse { data, etag?, expires?, cacheControl? }`. pmtiles passes the header's etag as
  the 4th argument on every directory and tile read, and it is the **source** that must detect a
  change: its own `FetchSource` ignores weak (`W/`) etags, and on `resp.status === 416 || (etag &&
  newEtag && newEtag !== etag)` sets `this.mustReload = true` and throws `EtagMismatch`; later fetches
  use `cache: "reload"`. `PMTiles.getZxy` catches `EtagMismatch`, invalidates its cache for the
  source and retries once. pmtiles deliberately does not send `If-Match`. `EtagMismatch` is an exported
  class, so the UMD build exposes it as `pmtiles.EtagMismatch`.
- **Cloudflare Cache API** (https://developers.cloudflare.com/workers/runtime-apis/cache/):
  `cache.put` throws on a `206 Partial Content` response and on `Vary: *`, never stores a response
  with `Set-Cookie`, and only takes GET requests. `cache.match` on a request with a `Range` header
  "results in a `206` response if a matching response with a Content-Length header is found", and
  answers `If-None-Match` with 304 when the stored ETag matches. The cache is per data center
  ("contents of the cache do not replicate outside of the originating data center"). It works on
  custom domains (this site's only route; `workers_dev` is false).
- **Workers limits** (https://developers.cloudflare.com/workers/platform/limits/): Cache API max
  object size 512 MB; 50 Cache API calls per request on the free plan; `waitUntil()` extends work
  up to 30 s after the response.
- **`run_worker_first`** (https://developers.cloudflare.com/workers/static-assets/binding/): glob
  patterns "with `*` for deep matching" and `!` negation; at most 100 entries.

## Design (decided; do not re-decide)

1. **Key layout.** Each build's archives go to R2 under `v/<build id>/`, keeping the existing rule
   "R2 key = the URL path under `/data/`": URL `/data/v/20261204T182316Z/parcels/351-817.pmtiles`
   is key `v/20261204T182316Z/parcels/351-817.pmtiles`. No pipeline change: `site/data/` keeps its
   layout; only the upload and the URLs gain the prefix.
2. **Site URLs.** `site/data/parcels/index.json` stays a static asset (it ships atomically with the
   code). The archive URLs are built from `meta.build.id` by one pure function in `data.js`
   (`tileUrls`), and `RegionalSet` takes the index URL and the archive directory separately.
3. **Deploy order (unchanged in `deploy.sh`, now safe):** `upload_tiles.sh` first, under the new
   prefix — harmless, because the live code never reads a prefix it does not know — then
   `wrangler deploy` switches code, `meta.json`, `index.json`, blocks and search at once. Tabs
   already open keep their old `meta.build.id` and read the old prefix, which is still in R2.
   `wrangler rollback` restores code that names the previous prefix, which is still in R2.
4. **Retention.** Keep the two newest builds' prefixes. The current unversioned keys count as the
   oldest "build": they are never written again after this plan, so tabs open across the first
   versioned deploy stay consistent, and they are pruned at the second versioned deploy.
   `tools/prune_tiles.sh` lists (default) or deletes (`--delete`) the rest, from the upload record
   (wrangler has no R2 list command).
5. **Worker routing.** The Worker matches the raw path against an allowlist regex; nothing is
   URL-decoded (build ids and archive names never contain escapes), which removes the `URIError`.
   Versioned keys are served `public, max-age=31536000, immutable`; legacy unversioned keys keep
   `public, max-age=3600` and are never edge-cached (they were mutable).
6. **Edge cache: whole objects only.** Never `cache.put` a 206 (the Cache API throws). On a GET for
   a versioned key, `caches.default.match` a canonical request (origin + pathname, no query string,
   with the client's headers so `Range` and `If-None-Match` apply); Cloudflare slices the stored
   200 into a 206 itself. On a miss, answer from R2 exactly as today, and if the read started at
   byte 0 (pmtiles' first read of an archive is its header at offset 0, so this fires once per
   client per archive rather than on every tile), fill the cache in `ctx.waitUntil` with the whole
   archive as a 200 carrying `content-length`, `etag` and the immutable cache-control. The fill reads
   the body with `arrayBuffer()` so the stored response has a definite length (the Cache API needs
   `Content-Length` to answer ranges), skips objects over 64 MiB, and an isolate-level `Set` stops
   two fills of the same key running at once. HEAD and legacy keys never touch the cache. Because
   the keys are immutable, a cached object can never be stale; eviction is Cloudflare's LRU.
7. **Precondition and range errors.** A failed `onlyIf` is 304 only when the request sent
   `If-None-Match` or `If-Modified-Since`; otherwise 412. A range whose start is at or past the
   object size answers `416` with `content-range: bytes */<size>`. Because R2's behavior for such a
   range is unverified (it may throw, or return an object whose range starts past the end), handle
   both: if `get` throws, `head` the key and answer 416 (or 404 when the key is gone); if `byteRange`
   yields `start >= size`, answer 416.
8. **ETag in the browser.** `ArchiveSource.getBytes` returns the response's strong ETag and mirrors
   pmtiles' own `FetchSource`: on a 416 or a strong-ETag mismatch with the etag pmtiles passed, set
   `mustReload` and throw `pmtiles.EtagMismatch`; later fetches use `cache: "reload"`. With immutable
   keys this should never fire; it is the safety net if a prefix is ever re-uploaded with different
   bytes (`upload_tiles.sh --all` after a local rebuild that kept the same id cannot happen, since
   every merge mints a new id, but the net costs four lines).

## Commands you will need

| Purpose | Command (from the worktree root) | Expected on success |
|---|---|---|
| Python tests | `python3 -m unittest discover -s tests` | `OK` (some skips allowed) |
| JS tests | `node --test "tests/js/"*.test.mjs` | `# fail 0` |
| Both | `tools/test.sh` | exit 0 |
| One JS file | `node --test tests/js/worker.test.mjs` | `# fail 0` |
| One Python file | `python3 -m unittest tests.test_tiles_r2 -v` | `OK` |
| Syntax check | `node --check worker/index.js && node --check site/js/tiles.js` | exit 0 |
| Shell syntax | `bash -n tools/upload_tiles.sh && bash -n tools/prune_tiles.sh` | exit 0 |

## Suggested executor toolkit

- If available, the `cloudflare:workers-best-practices` skill when writing Step 2 (Cache API,
  `waitUntil`).
- For the browser check (Step 9) use gstack browse only:
  `GSTACK_DISABLE_GPU=off ~/.claude/skills/gstack/browse/dist/browse` (commands `viewport`, `goto`,
  `js`, `screenshot`, `stop`). Never use claude-in-chrome tools.

## Scope

**In scope** (the only files you should modify or create):
- `worker/index.js`
- `wrangler.jsonc`
- `site/js/tiles.js`, `site/js/data.js`, `site/js/map.js`, `site/js/main.js`
- `tools/upload_tiles.sh`, `tools/prune_tiles.sh` (create), `tools/serve.py`
- `tools/deploy.sh` (header comment only)
- `tests/js/worker.test.mjs` (create), `tests/js/tiles.test.mjs` (create)
- `tests/fixtures/archive_keys.json` (create), `tests/test_split_tiles.py`
- `tests/test_tiles_r2.py` (create), `tests/test_serve.py` (create)
- `README.md` (Deploy section), `docs/county-architecture.md` (Tiles, Site, Hosting, the
  "Tile change is additive" paragraph)

**Out of scope** (do NOT touch):
- `pipeline/` — the design needs no pipeline change; `site/data/` keeps its layout.
- `DATA_VERSION` — no file shape, zoom, layer or prop changes. Do not bump it.
- `site/.assetsignore` — the archives still never ship as static assets.
- `tools/check_build.py`, `tools/wrangler.sh`, `tests/test_deploy.py` — unchanged; `deploy.sh`
  keeps its order (upload, then `wrangler deploy`) and its test keeps passing as is.
- `Cache-Control` for static JSON (`site/_headers`) — static assets switch atomically with the
  deploy and revalidate by ETag; immutable static data would need hashed file names. Deferred.
- Removing the legacy unversioned route and keys — a later change, after the second versioned
  deploy (Maintenance notes).
- `docs/improve/README.md`.
- The main checkout `/Users/tylerpearson/projects/prop13-map` (read only) and `data/raw`.

## Git workflow

- Work on the worktree's branch `improve-site`; do not create or touch other branches.
- One commit per step or logical unit. Message style: a plain imperative sentence, no prefix, e.g.
  `Move the share-link hash into hash.js so a broken escape opens the default view`; end each
  message with a blank line and `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Do NOT push, deploy or open a PR.

## Steps

### Step 1: Restructure and harden `worker/index.js` (no cache yet)

Rewrite `worker/index.js` to this shape (keep the file's header comment, updated for the new key
layout):

```js
const IMMUTABLE = "public, max-age=31536000, immutable";
const MUTABLE = "public, max-age=3600"; // unversioned keys from before per-build prefixes

// /data/<key>: v/<build id>/cells.pmtiles or v/<build id>/parcels/<x>-<y>.pmtiles, or the same
// without the v/<build id>/ prefix (keys from before per-build prefixes, until pruned).
const ARCHIVE = /^\/data\/((v\/\d{8}T\d{6}Z\/)?(?:cells|parcels\/\d+-\d+)\.pmtiles)$/;

export default {
  fetch: (request, env, ctx) => serve(request, env, ctx, caches.default),
};

export async function serve(request, env, ctx, cache) { ... }
export function byteRange(range, size) { ... }   // unchanged logic, now exported
```

`serve` in this step:
1. Method other than GET/HEAD → 405 with `allow: GET, HEAD` (as today).
2. `const match = ARCHIVE.exec(new URL(request.url).pathname)`; no match → 404 `Not found`.
   `key = match[1]`, `versioned = Boolean(match[2])`. Delete the `decodeURIComponent` and `..` lines.
3. `let object; try { object = await env.DATA.get(key, { range: request.headers, onlyIf: request.headers }); } catch { return unsatisfiable(env, key, cacheControl); }`
   where `unsatisfiable` does `const head = await env.DATA.head(key)` and returns 404 when `head`
   is null, else `416` with `content-range: bytes */${head.size}` and the cache-control header.
4. `object === null` → 404.
5. Headers as today, with `cache-control` = `versioned ? IMMUTABLE : MUTABLE`. Factor the header
   building into a small `archiveHeaders(object, cacheControl)` helper; Step 2 reuses it.
6. `!("body" in object)` → status `request.headers.has("if-none-match") || request.headers.has("if-modified-since") ? 304 : 412`.
7. `const range = byteRange(object.range, object.size)`; if `range && range.start >= object.size`
   → 416 with `content-range: bytes */${object.size}`; otherwise the 200/206 branches as today.

Create `tests/js/worker.test.mjs` (pattern: `tests/js/hash.test.mjs`; `import { serve, byteRange } from "../../worker/index.js";`).
Write a small fake R2 in the test file: `fakeBucket({ [key]: Uint8Array })` with
`get(key, { range, onlyIf })` and `head(key)`. The fake parses `range.get("range")` for the three
forms `bytes=a-b`, `bytes=a-`, `bytes=-n` into `{ offset, length }` / `{ offset }` / `{ suffix }`
(the shape R2 returns, unset keys `undefined`), throws when `offset >= size` (to exercise the catch
path), honors `if-none-match` / `if-match` against a fixed `httpEtag` `"\"e1\""` by returning an
object without `body`, and returns objects with `size`, `httpEtag`, `range`, `body` and
`writeHttpMetadata(h) { h.set("content-type", "application/octet-stream"); }`. Pass
`ctx = { waitUntil() {} }` and `cache = { match: async () => undefined, put: async () => {} }`.

Cases (one `test` each):
- `byteRange`: `null` range → null; whole-file `{offset:0,length:size}` → null; `{offset:0}` → null;
  `{offset:10,length:5}` → `{start:10,end:14}`; length past the end is clamped; `{suffix:4}` →
  last 4 bytes; `{suffix: size+5}` → `{start:0,...}`.
- 405 for POST; 404 for `/data/x.json`, `/data/parcels/../cells.pmtiles`,
  `/data/%E0%A4%A.pmtiles` (no throw), `/data/v/notanid/cells.pmtiles`.
- versioned GET `Range: bytes=0-3` → 206, `content-range: bytes 0-3/<size>`, `content-length: 4`,
  `cache-control` IMMUTABLE, body equals the first 4 bytes.
- legacy GET `/data/parcels/1-2.pmtiles` → 200 whole, `cache-control` MUTABLE.
- HEAD with range → 206 with headers and null body.
- `If-None-Match: "e1"` → 304; `If-Match: "other"` → 412.
- `Range: bytes=<size>-` → 416 with `content-range: bytes */<size>`; key missing and get throws → 404.

**Verify**: `node --check worker/index.js && node --test tests/js/worker.test.mjs` → `# fail 0`, at least 9 tests.

### Step 2: Edge-cache versioned archives in the Worker

Add to `serve`, for `request.method === "GET" && versioned` only:

```js
const canonical = new URL(request.url);
canonical.search = "";
const hit = await cache.match(new Request(canonical.href, { headers: request.headers }));
if (hit) return hit;
```

then the R2 path from Step 1. After building a successful 200/206 response for a versioned GET
whose range starts at 0 (`!object.range || (object.range.offset ?? 0) === 0` and no `suffix`), call
`ctx.waitUntil(fill(env, key, canonical.href, cache))` before returning. `fill`:

```js
// Whole archives only: cache.put rejects 206, and cache.match slices a stored 200 into a 206 for
// a Range request when it has a Content-Length
// (https://developers.cloudflare.com/workers/runtime-apis/cache/). Keys under v/<build>/ are
// never overwritten, so a stored copy is never stale.
const MAX_FILL = 64 * 1024 * 1024;
const filling = new Set();
async function fill(env, key, url, cache) {
  if (filling.has(key)) return;
  filling.add(key);
  try {
    const object = await env.DATA.get(key);
    if (!object || object.size > MAX_FILL) return;
    const body = await object.arrayBuffer(); // a definite length for Content-Length
    const headers = archiveHeaders(object, IMMUTABLE);
    headers.set("content-length", String(object.size));
    await cache.put(url, new Response(body, { status: 200, headers }));
  } catch {
    // A failed fill only means the next read comes from R2 again.
  } finally {
    filling.delete(key);
  }
}
```

(Give the fake R2 object an `arrayBuffer()` method.) Add to `tests/js/worker.test.mjs`, with a
recording fake cache and a `ctx` that collects `waitUntil` promises (await them before asserting):
- versioned GET `bytes=0-3`, cache miss → exactly one `put`, URL without query string, status 200,
  `cache-control` IMMUTABLE, `content-length` = full size, body = whole object.
- versioned GET `bytes=10-13` (not at 0) → no `put`.
- versioned GET with `?x=1` → the `match` request URL has no query string.
- cache hit → returns the cached Response object unchanged and never calls `DATA.get`.
- legacy GET and versioned HEAD → `match` and `put` never called.
- a `put` that throws → the client response is still 206.

**Verify**: `node --test tests/js/worker.test.mjs` → `# fail 0`, at least 15 tests.

### Step 3: Route the versioned paths to the Worker

`wrangler.jsonc`: `"run_worker_first": ["/data/v/*", "/data/*.pmtiles", "/data/parcels/*.pmtiles"]`.
Update the file's header comment: versioned paths `data/v/<build id>/…` come from R2 under the same
key; the last two patterns serve the unversioned keys until they are pruned. Mention the
`/data/v/*` pattern also in `worker/index.js`'s header comment.

**Verify**: `node -e 'const t=require("fs").readFileSync("wrangler.jsonc","utf8"); if(!t.includes("\"/data/v/*\"")) process.exit(1)'` → exit 0.

### Step 4: ETag and testable key math in `site/js/tiles.js`

1. `ArchiveSource`:
   - Add `this.mustReload = false` in the constructor.
   - `async getBytes(offset, length, signal, etag)`. In the fetch path:
     `const r = await fetch(this.url, { signal, cache: this.mustReload ? "reload" : undefined, headers: { Range: … } });`
     `const got = strongEtag(r.headers.get("etag"));` (helper: `null` for missing or `W/` values).
     If `r.status === 416 || (etag && got && got !== etag)`: `this.mustReload = true; this.whole = null;`
     and `throw new pmtiles.EtagMismatch(\`${this.url}: archive changed\`)`. Then the `!r.ok` check
     as today. 206 → `return { data: await r.arrayBuffer(), etag: got ?? undefined };`.
   - The whole-file fallback stores `{ data, etag }`: `this.whole ??= r.arrayBuffer().then((data) => ({ data, etag: got ?? undefined }), …)`,
     and the final return is `{ data: whole.data.slice(offset, offset + length), etag: whole.etag }`.
   - Comment: mirrors pmtiles' own FetchSource, which detects a changed archive in the source and
     lets `getZxy` retry once.
   - `export` the class.
2. Extract and export `archiveKey(z, x, y, zoom)` returning `` `${x >> (z - zoom)}-${y >> (z - zoom)}` ``
   (XYZ y; comment: must match `pipeline/split_tiles.py` `region_of`, which takes TMS y). Use it in
   `RegionalSet.tile` and `RegionalSet.warm`. `export` `tileAt`.
3. `RegionalSet` takes `(name, indexUrl, dir)`: `this.indexUrl = absolute(indexUrl)`; `load()`
   fetches `this.indexUrl` (error text uses it). `regionalSource(name, indexUrl, dir)` passes both.
   Update the file's header comment (`regionalSource(name, index, dir)`: index.json URL, archives under dir).

Create `tests/fixtures/archive_keys.json`, rows `[z, x, xyzY, "<rx>-<ry>"]` at zoom 11:

```json
[[11, 351, 817, "351-817"], [13, 1405, 3271, "351-817"], [15, 5621, 13084, "351-817"],
 [15, 5247, 12656, "327-791"], [15, 5262, 12671, "328-791"]]
```

(5621 = 351·16+5, 13084 = 817·16+12; 5247 = 327·16+15, 12656 = 791·16; 5262 = 328·16+14, 12671 = 791·16+15.)

Add to `tests/test_split_tiles.py` a `test_shared_fixture` in `RegionOf` that loads the fixture
(`ROOT / "tests/fixtures/archive_keys.json"` via `from tests._path import ROOT`) and asserts
`split_tiles.region_of(z, x, tms(z, y)) == (rx, ry)` for every row.

Create `tests/js/tiles.test.mjs`. Before importing, set `globalThis.pmtiles = { EtagMismatch: class EtagMismatch extends Error {} }`
and `globalThis.location = { href: "http://test/" }` (then `await import("../../site/js/tiles.js")`).
Cases:
- `archiveKey` for every fixture row equals its name.
- `tileAt`: `(-118.2437, 34.0522, 11)` → `[351, 817]`; `(-122.4194, 37.7749, 11)` → `[327, 791]`;
  `(0, 0, 1)` → `[1, 1]`; `(-180, 90, 11)` → `[0, 3]` (latitude clamps to 85);
  `(180, -90, 11)` → `[2047, 2044]`.
- `ArchiveSource` with a stubbed `globalThis.fetch`:
  206 with `etag: "\"a\""` → `{ data, etag: "\"a\"" }` and the request had `Range: bytes=10-19`;
  weak etag `W/"a"` → `etag` undefined;
  passed etag `"\"a\""` and response `"\"b\""` → rejects with `pmtiles.EtagMismatch`, and the next
  fetch is made with `cache: "reload"`;
  status 416 → rejects with `EtagMismatch`;
  a 200 (host ignores Range) → later reads slice the same buffer with one fetch only, and carry its etag;
  404 → rejects with an `Error` naming the URL.

**Verify**: `node --test tests/js/tiles.test.mjs` → `# fail 0`; `python3 -m unittest tests.test_split_tiles -v` → `OK`.

### Step 5: Build archive URLs from the build id

1. `site/js/data.js`: add and export

   ```js
   // The PMTiles archives of one build: R2 holds each build's under data/v/<build id>/, so the code,
   // JSON and tiles a deploy switches always match (docs/county-architecture.md "Hosting").
   export function tileUrls(dataDir, build) {
     if (!build?.id) throw new Error("meta.json has no build id");
     const dir = `${dataDir}/v/${encodeURIComponent(build.id)}`;
     return { parcelsIndex: `${dataDir}/parcels/index.json`, parcelsDir: `${dir}/parcels`, cellsUrl: `${dir}/cells.pmtiles` };
   }
   ```

   and return `tiles: tileUrls(dataDir, meta.build)` from `loadData` (line 101).
2. `site/js/map.js` `addLayers(map, { parcelsIndex, parcelsDir, cellsUrl, tractsUrl, regions })`;
   `regionalSource(PARCELS, parcelsIndex, parcelsDir)`.
3. `site/js/main.js:163`: `addLayers(map, { ...data.tiles, tractsUrl: "data/tracts.geojson", regions });`
   (keep the existing line wrapping style).
4. Add to `tests/js/tiles.test.mjs` (import `tileUrls` from `../../site/js/data.js`):
   `tileUrls("data", { id: "20261204T182316Z" })` deep-equals
   `{ parcelsIndex: "data/parcels/index.json", parcelsDir: "data/v/20261204T182316Z/parcels", cellsUrl: "data/v/20261204T182316Z/cells.pmtiles" }`;
   `tileUrls("data", undefined)` and `tileUrls("data", {})` throw.

**Verify**: `node --test "tests/js/"*.test.mjs` → `# fail 0`; `grep -n '"data/cells.pmtiles"\|"data/parcels"' site/js/*.js` → no matches.

### Step 6: Let the dev server answer versioned paths

`tools/serve.py`: add a module-level function and use it in `DevHandler.translate_path`:

```python
VERSIONED = re.compile(r"^/data/v/[^/]+/")


def local_path(url_path):
    """data/v/<build id>/X is R2's per-build copy of data/X (worker/index.js); locally there is one build."""
    return VERSIONED.sub("/data/", url_path)


class DevHandler(...):
    def translate_path(self, path):
        return super().translate_path(local_path(path))
```

Create `tests/test_serve.py` that loads `tools/serve.py` with `importlib.util.spec_from_file_location`
(path `ROOT / "tools/serve.py"`) and asserts: `/data/v/20261204T182316Z/cells.pmtiles` →
`/data/cells.pmtiles`; `/data/v/x/parcels/1-2.pmtiles` → `/data/parcels/1-2.pmtiles`;
`/data/meta.json` and `/index.html` unchanged.

**Verify**: `python3 -m unittest tests.test_serve -v` → `OK`.

### Step 7: Upload under the build prefix; add the prune script

1. `tools/upload_tiles.sh`:
   - After `cd "$ROOT"`, read the id:
     `build=$(python3 -I -c 'import json, sys; print(json.load(open(sys.argv[1]))["build"]["id"])' site/data/meta.json 2>/dev/null) || build=`
     and `[[ $build =~ ^[0-9]{8}T[0-9]{6}Z$ ]] || { echo "upload_tiles: site/data/meta.json has no build id" >&2; exit 1; }`.
     `prefix="v/$build/"`.
   - The record and the todo list use the R2 key `"$prefix$rel"`; `put` uploads
     `--file "site/data/${key#"$prefix"}"` (export `prefix` with `BUCKET`). Keep the MD5 skip (it now
     matters only for re-running a failed upload of the same build) and `--all`.
   - Header comment: archives go to `v/<build id>/<path under site/data>`, never overwriting a
     live key; older builds are removed with `tools/prune_tiles.sh`.
2. Create `tools/prune_tiles.sh` (executable, `set -euo pipefail`, same preamble as
   `upload_tiles.sh`: `ROOT`, `cd`, `. tools/wrangler.sh`, `BUCKET`, `RECORD`):
   - Usage `tools/prune_tiles.sh [--delete]`; any other argument → usage on stderr, exit 1.
   - Builds in the record: the distinct `<id>` of keys `v/<id>/…`, sorted; if any key does not
     start with `v/`, a pseudo-build for the unversioned keys sorts before all of them.
   - Keep the two newest builds; print every key of the other builds, one per line, on stdout.
   - With `--delete`: for each such key run `wrangler r2 object delete "$BUCKET/$key" --remote`
     (stop at the first failure), then rewrite the record without the deleted keys.
   - Header comment: run it only after a successful deploy; the record is the only inventory.
3. `tools/deploy.sh`: update only the header comment line 3 to say the archives go to R2 under the
   build's id (`tools/upload_tiles.sh`) before `wrangler deploy` switches the code and JSON to it.
4. Create `tests/test_tiles_r2.py`, modeled on `tests/test_deploy.py` (temp git repo, copies of
   the real `tools/upload_tiles.sh`, `tools/prune_tiles.sh`, `tools/wrangler.sh`; a fake `npx` on
   `PATH` that appends `npx $*` to `$CALLS`; `skipUnless` git and bash). Cases:
   - upload with `site/data/meta.json` `{"build": {"id": "20261204T182316Z"}}`, `site/data/cells.pmtiles`
     and `site/data/parcels/1-2.pmtiles` → two `r2 object put prop13-map-data/v/20261204T182316Z/…`
     calls with `--file site/data/cells.pmtiles` / `--file site/data/parcels/1-2.pmtiles`; the record
     holds both prefixed keys; a second run makes no calls.
   - upload with no `build` in `meta.json` → exit 1, no calls.
   - prune with a record of two unversioned keys and one build → prints nothing.
   - prune with unversioned keys + builds A < B → prints exactly the unversioned keys; no calls.
   - prune with builds A < B < C → prints A's keys; `--delete` calls
     `r2 object delete prop13-map-data/v/A/… --remote` for each, and the record then holds only B's
     and C's lines.
   - prune `--bogus` → exit 1.

**Verify**: `bash -n tools/upload_tiles.sh && bash -n tools/prune_tiles.sh && python3 -m unittest tests.test_tiles_r2 tests.test_deploy -v` → `OK`.

### Step 8: Update the docs

- `docs/county-architecture.md`:
  - Replace the "**Tile change is additive.**" paragraph (lines 217-219): each build's archives live
    in R2 under `v/<build id>/` and the site reads only its own build's, so tiles change with
    `DATA_VERSION` like any other file; keep the sentence that site code reads `rg` with a fallback
    to the default region only if it is still true of the code (it is: `map.js` `RG`).
  - Tiles table / Site section: parcel archives are read at `data/v/<build id>/parcels/<x>-<y>.pmtiles`,
    cells at `data/v/<build id>/cells.pmtiles`; `index.json` stays at `data/parcels/index.json`;
    `tools/serve.py` maps `data/v/<id>/` to `data/` locally.
  - Hosting: the key layout; versioned archives `immutable` and cached whole per data center
    (`caches.default`); unversioned keys `max-age=3600`, not edge-cached, until pruned; the deploy
    order and why it is safe; retention (two newest builds; `tools/prune_tiles.sh`, list by default,
    `--delete` after a successful deploy).
- `README.md` Deploy section: one sentence on the per-build prefix and one line for
  `tools/prune_tiles.sh --delete` after a deploy. No taglines or helper prose beyond that.

**Verify**: `grep -n "unversioned" docs/county-architecture.md` → only lines about the legacy keys
and their pruning; `grep -n "prune_tiles" README.md docs/county-architecture.md` → at least one match in each.

### Step 9: Full tests and a local browser check

1. `tools/test.sh` → exit 0.
2. Browser check (read-only use of the main checkout's data). If
   `/Users/tylerpearson/projects/prop13-map/site/data/meta.json` does not exist or has no
   `build.id` (a rebuild may be running), skip this sub-step and say so in your report.
   Otherwise build a scratch serve root in your scratchpad: a directory holding a symlink to each
   entry of the worktree's `site/` and `data -> /Users/tylerpearson/projects/prop13-map/site/data`
   (never write into that target). Pick a free port and run
   `python3 tools/serve.py <port> <scratch root>` in the background. With gstack browse
   (`GSTACK_DISABLE_GPU=off ~/.claude/skills/gstack/browse/dist/browse`): `viewport 1280x800`,
   `goto http://127.0.0.1:<port>/#la`, wait, then
   `js "performance.getEntriesByType('resource').map(e=>e.name).filter(n=>n.includes('.pmtiles')).slice(0,5)"`
   → every URL contains `/data/v/<build id>/`; `js "typeof pmtiles.EtagMismatch"` → `"function"`;
   take a screenshot at a parcel zoom (`goto http://127.0.0.1:<port>/#<a tour block key from site/content/la/tour.json>`)
   and confirm parcels draw. `stop` the browser, stop the server, delete the scratch root.

**Verify**: `tools/test.sh` → exit 0; the browse checks as listed.

## Test plan

- `tests/js/worker.test.mjs` (new): `byteRange` cases; routing allowlist (bad escape, traversal,
  wrong prefix → 404, never a throw); 206/200/HEAD; 304 vs 412; 416 both ways; edge-cache fill
  only for versioned offset-0 GETs, whole 200 with `content-length`, canonical URL; hit bypasses
  R2; legacy and HEAD bypass the cache; a failing `put` does not fail the response.
- `tests/js/tiles.test.mjs` (new): `archiveKey` against the shared fixture; `tileAt` incl. clamps;
  `ArchiveSource` etag pass-through, weak etag, mismatch and 416 → `EtagMismatch` + reload, whole-file
  fallback, error status; `tileUrls`.
- `tests/fixtures/archive_keys.json` (new) asserted by both `tests/js/tiles.test.mjs` and
  `tests/test_split_tiles.py` (the TMS/XYZ flip is exactly where the two could drift).
- `tests/test_serve.py` (new): `local_path`.
- `tests/test_tiles_r2.py` (new): upload prefix and record, missing build id, prune listing and delete.
- Patterns: `tests/js/hash.test.mjs` (JS), `tests/test_deploy.py` (shell scripts with fake `npx`).
- Verification: `tools/test.sh` → exit 0 with all new tests passing.

## Done criteria

- [ ] `python3 -m unittest discover -s tests` → `OK`; `node --test "tests/js/"*.test.mjs` → `# fail 0`
- [ ] `tests/js/worker.test.mjs`, `tests/js/tiles.test.mjs`, `tests/test_tiles_r2.py`, `tests/test_serve.py`, `tests/fixtures/archive_keys.json` exist
- [ ] `grep -n "decodeURIComponent" worker/index.js` → no matches
- [ ] `grep -n "caches.default" worker/index.js` → one match (the default export)
- [ ] `grep -n "cache.put" worker/index.js` → only inside `fill`
- [ ] `grep -n '"/data/v/\*"' wrangler.jsonc` → one match
- [ ] `grep -n "EtagMismatch" site/js/tiles.js` → at least one match
- [ ] `grep -rn '"data/cells.pmtiles"' site/js` → no matches
- [ ] `git diff --stat 5f4184b..HEAD -- pipeline DATA_VERSION site/.assetsignore tools/check_build.py tools/wrangler.sh tests/test_deploy.py docs/improve/README.md` → empty
- [ ] `git status --short` → clean; only in-scope files changed across the commits
- [ ] No deploy, push or remote wrangler command was run

## STOP conditions

Stop and report back (do not improvise) if:

- The code at the locations in "Current state" does not match the excerpts.
- `meta.build.id` in the main checkout's `site/data/meta.json` (when present) does not match
  `^\d{8}T\d{6}Z$` — the Worker's allowlist and the upload's check assume that format.
- `typeof pmtiles.EtagMismatch` is not `"function"` in the browser check (the UMD global does not
  expose it): report; do not vendor or reimplement pmtiles' class.
- The design needs a pipeline change, a `DATA_VERSION` bump, or a change to `tools/check_build.py`
  or `tests/test_deploy.py` to pass.
- Testing the Worker seems to require a real R2 bucket, `wrangler dev`, or any wrangler command:
  the fakes in this plan are the only test path.
- A step's verification fails twice after a reasonable fix attempt.

## Maintenance notes

- **Owner checks after the first versioned deploy** (not for the executor): `curl -sI -H 'Range: bytes=0-16383' https://prop13.typearson.dev/data/v/<id>/cells.pmtiles`
  → 206, `cache-control: public, max-age=31536000, immutable`, a strong `etag`; repeat a few
  seconds later (served from the colo's cache; same headers and bytes); the map loads with tiles
  from `/data/v/<id>/` in the network panel. Then the old unversioned keys must still answer
  (open tabs): `curl -sI https://prop13.typearson.dev/data/cells.pmtiles` → 200.
- **Retention**: run `tools/prune_tiles.sh` (list) then `--delete` only after a deploy succeeds.
  At the second versioned deploy it removes the unversioned keys; after that, a follow-up change
  should drop the two legacy `run_worker_first` patterns, the optional group in `ARCHIVE` and
  `MUTABLE`. R2 holds up to three builds (about 0.9 GB) between upload and prune.
- **Rollback**: `wrangler rollback` is now real for tiles too, but only to a build whose prefix is
  still in R2 (the previous one).
- Every deploy of a new build uploads every archive (about 280 MB), since the MD5 skip is per key.
- `caches.default` is per data center and not purged by a deploy; that is safe only because keys
  under `v/` are never rewritten. Never upload different bytes under an existing `v/<id>/` prefix.
- A reviewer should scrutinize: the `ARCHIVE` regex (it is the whole access control), that no
  206 ever reaches `cache.put`, that `fill` runs only for versioned offset-0 GETs, and that
  `deploy.sh` still uploads before `wrangler deploy`.
- Deferred: `site/_headers` for static JSON (needs hashed file names to be immutable); the cell
  archive could be split like parcels if it outgrows the 64 MiB fill cap.
