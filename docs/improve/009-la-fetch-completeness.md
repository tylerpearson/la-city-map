# Plan 009: The LA fetch proves it is complete; shared fetch helpers with retry

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, report back; do NOT edit
> `docs/improve/README.md` (the owner maintains the index).
>
> **Drift check (run first)**: `git diff --stat c3400e2..HEAD -- pipeline/counties/la/fetch.py pipeline/counties/la/adapter.py pipeline/counties/la/config.py pipeline/counties/sf/fetch.py pipeline/counties/sf/config.py pipeline/counties/base.py pipeline/census.py pipeline/stage.py README.md docs/county-architecture.md tests/test_counties.py`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code; on a mismatch, STOP.

## Status

- **State**: DONE
- **Priority**: P1
- **Effort**: M
- **Risk**: LOW (adds checks; one behaviour change: an LA stage refuses a store until `fetch.py --county la` has checked it once)
- **Depends on**: none
- **Category**: bug (data completeness) + tech-debt (duplicated HTTP code)
- **Planned at**: commit `c3400e2`, 2026-12-04
- **Findings**: audit #1 (LA fetch completeness, both halves: the fetch proves it, the build refuses what is not proven) and #25 (shared fetch helper; the HTTP half only)

## Why this matters

The LA fetch stops paging a stripe when a page has fewer than 1,000 rows. Both LA services
have `maxRecordCount` exactly 1,000 today (checked 2026-12-04), so if the county ever lowers
it, every stripe stops after its first page. Nothing then notices: the fetch never compares
its rows with the service's count, the stage opens the store read-only on purpose so it can run
mid-fetch, never looks at the fetch's `progress` table, and the deploy gate only rejects a
region with zero parcels. An LA build missing most parcels would be published as complete.

The fetch code is also written three times (`la/fetch.py`, `sf/fetch.py`, `census.py`).
`census.py` has no retry and does not check ArcGIS error bodies or counts when it pages
TIGERweb tracts, so a transient failure can kill it or, worse, cache a truncated tract list.

After this plan: one transport module with retry (`pipeline/net.py`), one ArcGIS module
(`pipeline/arcgis.py`) that pages by `exceededTransferLimit`, counts, and rejects error bodies;
the LA fetch records a count check per source in the store; an LA stage refuses a store that is
unfinished or unchecked; and every full stage refuses a region below its configured parcel floor.

## Current state

Files and roles:

- `pipeline/counties/la/fetch.py` — LA downloads: roll and shapes into the SQLite store
  (`data/raw/county.sqlite`), plus fires, dins, areas files.
- `pipeline/counties/la/adapter.py` — LA `Inputs`: opens the store for a stage.
- `pipeline/county_store.py` — read-only `Store` over the LA store (`self.db` is a public attribute).
- `pipeline/counties/sf/fetch.py` — SF downloads (Socrata / sf.gov only, never ArcGIS).
- `pipeline/census.py` — Census Reporter (JSON API) and TIGERweb (ArcGIS) tract downloads, cached.
- `pipeline/counties/base.py` — `CountyConfig` (frozen dataclass).
- `pipeline/stage.py` — `run_stage`, the shared county stage.

`pipeline/counties/la/fetch.py:59` and `:68-81` (the LA HTTP helper; ArcGIS returns HTTP 200
with an `"error"` body, which it retries):

```python
PAGE = 1000
...
def get_json(url, params):
    req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}",
                                 headers={"User-Agent": "same-street-pipeline/1.0"})
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = json.load(resp)
            if "error" in data:
                raise RuntimeError(data["error"])
            return data
        except Exception:
            if attempt == 5:
                raise
            time.sleep(2 ** attempt)
```

`pipeline/counties/la/fetch.py:62-65` and `:127-159` (the paging bug is line 151; line 147
drops features without counting them):

```python
SOURCES = {
    "roll": {"url": ROLL_URL, "where": config.ROLL_WHERE, "fields": ROLL_FIELDS, "geometry": False},
    "shapes": {"url": PARCEL_URL, "where": config.SHAPE_WHERE, "fields": ["AIN"], "geometry": True},
}
...
def run_stripe(db, lock, name, stripe, hi, last, counter):
    ...
        feats = get_json(src["url"], params)["features"]
        rows = []
        for f in feats:
            ...
            if body and props.get("AIN"):
                rows.append((props["AIN"], props["OBJECTID"], zlib.compress(...)))
        if feats:
            last = max((f["properties"] if src["geometry"] else f["attributes"])["OBJECTID"] for f in feats)
        done = len(feats) < PAGE
        with lock:
            db.execute("BEGIN")
            db.executemany(f"INSERT OR REPLACE INTO {table} (ain, oid, data) VALUES (?, ?, ?)", rows)
            db.execute("UPDATE progress SET last=?, done=? WHERE source=? AND stripe=?", (last, int(done), name, stripe))
            db.execute("COMMIT")
            counter[name] += len(rows)
        if done:
            return
```

`:92-112` `open_store()` creates `roll`, `shapes`, `progress(source, stripe, hi, last, done)` and
`store_meta(key, value)`, and stamps `store_meta.roll_year`. `:115-124` `stripes()` returns the
saved progress rows when any exist (no network), else computes OBJECTID ranges.
`:231-255` `main()` runs the stripes in a pool, then only prints counts:

```python
    for name in names:
        n = db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        print(f"{name}: {n:,} parcels in {STORE.relative_to(ROOT)}", file=sys.stderr)
```

The same file already uses the pattern this plan generalizes, for small layers:
`fetch_dins` (`:192`, `:201`) compares to `returnCountOnly`, and `fetch_areas` (`:219-225`)
reads `exceededTransferLimit`, which `f=geojson` puts under `"properties"`:

```python
    truncated = data.get("exceededTransferLimit") or (data.get("properties") or {}).get("exceededTransferLimit")
```

`pipeline/counties/la/adapter.py:100-107` — the stage only checks the store file exists:

```python
    def __init__(self, store_path):
        self.rates = tra.load_rates(_require(config.TRA_FILE, None))
        self.perimeters = fire.Perimeters.load(_require(config.FIRE_FILE, "fires"), config.FIRES)
        self.areas = areas.Areas.load(_require(config.AREAS_FILE, "areas"))
        if not store_path.is_file():
            raise SystemExit(f"{store_path} is missing: run python3 -I pipeline/fetch.py --county la --only roll"
                             " (and --only shapes)")
        self.store = Store(store_path)
```

`pipeline/county_store.py:13-15`: `# Read-only, so a build can run while fetch.py is still writing.`
`self.db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)`.

`pipeline/stage.py:192-195` keeps only parcels with a shape, with no floor:

```python
    by_pid = {pid: p for pid, p in by_pid.items() if pid in keys}  # only parcels with a shape
    if len(by_pid) >= MAX_PARCELS:
        raise SystemExit(f"{cfg.id}: {len(by_pid):,} parcels overflow the region's id range")
    log(start, f"shapes: {len(by_pid):,} parcels have one")
```

`tools/check_build.py:71` rejects a region only when `not r.get("parcels")`.

`pipeline/counties/sf/fetch.py:30,38-50` (Socrata only; called at `:68`, `:122` with
`timeout=900`, `:161`, `:165`, `:191`, `:209`):

```python
UA = {"User-Agent": "prop13-map-pipeline/1.0"}
...
def http_get(url, params=None, timeout=300):
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers=UA)
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as err:
            if attempt == 5:
                raise SystemExit(f"{url}: {err}") from err
            log(f"  retry {attempt + 1}: {err}")
            time.sleep(2 ** attempt)
```

`pipeline/census.py:60,65-68` (no retry) and `:92-109` (TIGERweb is ArcGIS; no error check,
no count check, stops on a short page):

```python
UA = {"User-Agent": "prop13-map-census/1.0"}
def http_get(url, timeout=120):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()
...
def fetch_tiger(source):
    """Page through every TIGERweb tract in the county."""
    feats, offset = [], 0
    while True:
        q = {"where": f"STATE='{source.state}' AND COUNTY='{source.county}'", "outSR": "4326",
             "outFields": "GEOID,BASENAME,AREALAND", "orderByFields": "GEOID",
             "resultOffset": offset, "resultRecordCount": PAGE, "f": "geojson"}
        page = json.loads(http_get(TIGER_URL + "?" + urllib.parse.urlencode(q)))
        got = page.get("features", [])
        feats += got
        if len(got) < PAGE:
            return {"type": "FeatureCollection", "features": feats}
        offset += PAGE
```

`fetch_acs` (`:88-89`) is `json.loads(http_get(acs_url(source)))`. `cached_json` (`:75-85`)
writes the cache only after `fetch()` returns, so raising inside `fetch()` leaves no cache.

### Facts measured for this plan (2026-12-04; read-only)

- The shared LA store (`data/raw/county.sqlite`, a symlink to the main checkout) has **no
  `store_meta` table** (it predates the roll-year stamp). Its `progress` has 6 stripes per source,
  all `done=1`; max `hi` is 4,856,866 (roll) and 2,433,681 (shapes). It holds 2,428,433 roll rows
  and 2,433,619 shapes. `SELECT COUNT(*)` on each takes about 0.1 s.
- Roll service: `maxRecordCount` 1000; `returnCountOnly` for `AIN IS NOT NULL` = **2,428,433**
  (equal to the store). A 1000-row page carries top-level `exceededTransferLimit: true`.
- Parcel service: `maxRecordCount` 1000; count `1=1` = 2,433,823, of which 142 have
  `OBJECTID > 2433681` (added after the fetch; outside the stripes by design) and 1 has a null
  AIN. So the count bounded by the stripes, `1=1 AND OBJECTID <= 2433681`, is 2,433,681, which
  is 62 (0.003%) more than the store. A geojson page carries the flag under `properties`.
- TIGERweb layer 8: `maxRecordCount` 100000; geojson pages carry the flag under `properties`.
- Current full build (`site/data/meta.json` in the main checkout): LA 2,095,431 parcels,
  SF 154,174.

### Conventions

- Stdlib only; no new dependencies. Fatal errors are `raise SystemExit("message that says the fix")`
  (e.g. `la/fetch.py:110`, `sf/fetch.py:102`).
- Shared modules live flat in `pipeline/` and are imported by bare name (`pipeline/` is put on
  `sys.path`: `pipeline/fetch.py:12`, `tests/_path.py`); county modules import them the same way
  (`la/adapter.py:8-9`: `import fire`, `from county_store import Store`).
- **Do not name the transport module `http.py`**: `pipeline/` is first on `sys.path`, so it
  would shadow the stdlib `http` package that `urllib.request` imports. Use `net.py`.
- No region tests in shared code (`docs/county-architecture.md`: "No shared module reads a
  county's raw fields or constants, and none contains a region test."). County facts go in
  `CountyConfig`.
- Tests: `unittest`, one file per module, `from tests import _path`, temp dirs and
  `unittest.mock.patch` (model after `tests/test_roll_year.py`, which builds temp LA stores with
  `patch.object(fetch, "STORE", store)`).

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Python tests | `python3 -m unittest discover -s tests` | `OK` (263 tests before this plan, more after) |
| JS tests | `node --test "tests/js/"*.test.mjs` | `fail 0` (130 tests) |
| Compile | `python3 -m py_compile pipeline/*.py pipeline/counties/*/*.py` | exit 0 |
| Store state (read-only) | see Step 9 | counts as in "Facts measured" |

## Scope

**In scope** (the only files you should modify or create):
- `pipeline/net.py` (create), `pipeline/arcgis.py` (create)
- `pipeline/counties/la/fetch.py`, `pipeline/counties/la/adapter.py`, `pipeline/counties/la/config.py`
- `pipeline/counties/sf/fetch.py`, `pipeline/counties/sf/config.py`
- `pipeline/census.py`
- `pipeline/counties/base.py`, `pipeline/stage.py`
- `tests/test_net.py`, `tests/test_arcgis.py`, `tests/test_la_fetch.py`, `tests/test_census_fetch.py` (create)
- `tests/test_counties.py` (only `make_config` and one new test)
- `README.md`, `docs/county-architecture.md`

**Out of scope** (do NOT touch):
- `data/raw/` — a symlink to the main checkout's raw data. **Never write to
  `data/raw/county.sqlite`**: do not run `pipeline/fetch.py` in any form (even with every stripe
  done it would open the store read-write, stamp it and write `store_meta`). Open it only with
  `file:...?mode=ro`. Never refetch census or SF caches.
- The main checkout `/Users/tylerpearson/projects/prop13-map` (a full rebuild runs there).
- `tools/check_build.py`, `tools/deploy.sh`, `tools/regress_la.py` — the parcel floor goes in the
  stage (Step 7), where county facts live; see Maintenance notes.
- `pipeline/county_store.py` — unchanged; the adapter reads its public `db`.
- Geometry duplication from finding #25 (`sf/fetch.py:149 round_coords`, `fairness.centroid`,
  `fairness.TractIndex`, `tools/check_fire.py` grid) — deferred; see Maintenance notes.
- `site/`, `DATA_VERSION` (no published output changes).
- Deploy, push, wrangler, `tools/upload_tiles.sh`.

## Git workflow

- Work on the branch and worktree the operator assigned (if none: branch `improve/009-la-fetch-completeness`
  in `~/projects/prop13-map-wt/improve-009`, with `data/raw` symlinked to the main checkout's
  `data/raw`).
- One commit per step or logical unit. Style: a plain imperative sentence, no prefix (from
  `git log`: "Show taxable value and estimated worth on block receipts").
- Do NOT push or open a PR.

## Steps

### Step 1: Add `pipeline/net.py`, a GET with retry

Create `pipeline/net.py` (module docstring: one HTTP GET with retry for every pipeline download):

```python
UA = {"User-Agent": "prop13-map-pipeline/1.0"}
TRIES = 6

def get(url, params=None, *, timeout=120, parse=None):
    """The body of GET url?params (bytes, or parse(bytes)). Retries any failure, including one
    `parse` raises, TRIES times with 1, 2, 4... s waits, logging each to stderr; then SystemExit
    naming the URL and the last error."""
```

- Build the full URL as `f"{url}?{urllib.parse.urlencode(params)}"` when `params`, else `url`.
- Call `urllib.request.urlopen(urllib.request.Request(full, headers=UA), timeout=timeout)` as a
  context manager, `body = resp.read()`, `return parse(body) if parse else body`, all inside
  the `try`.
- `except Exception as err:` on the last attempt `raise SystemExit(f"{full}: {err}") from err`;
  otherwise `print(f"  retry {attempt + 1}: {err}", file=sys.stderr, flush=True)` and
  `time.sleep(2 ** attempt)`. (`except Exception` does not catch `SystemExit`; keep it that way.)
- Also `def get_json(url, params=None, *, timeout=120): return get(url, params, timeout=timeout, parse=json.loads)`.
- Reference `urllib.request.urlopen` and `time.sleep` through their modules so tests can patch
  `urllib.request.urlopen` and `net.time.sleep`.

Create `tests/test_net.py` with a fake response class (context manager with `read()`) and
`patch("urllib.request.urlopen")`, `patch("net.time.sleep")`, `patch("sys.stderr")`:
1. returns the body; the request URL has the encoded params and the `User-Agent` header;
2. two failures then success → returns the body, sleeps `[1, 2]`;
3. six failures → `SystemExit` whose message contains the URL; urlopen called 6 times;
4. `parse` raising (e.g. `json.loads` on `b"<html>"`) is retried like a network error;
5. `get_json` returns the parsed dict.

**Verify**: `python3 -m unittest tests.test_net -v` → `OK`, 5 tests.

### Step 2: Add `pipeline/arcgis.py`

Create `pipeline/arcgis.py` (docstring: ArcGIS REST query helpers; ArcGIS reports errors as
HTTP 200 with an `"error"` body and truncation with `exceededTransferLimit`):

```python
def query(url, params, *, timeout=120):
    """The JSON of one ArcGIS request; an "error" body is retried like a failure (net.get)."""
    return net.get(url, params, timeout=timeout, parse=_checked)

def _checked(body):
    data = json.loads(body)
    if "error" in data:
        raise RuntimeError(data["error"])
    return data

def count(url, where):
    """returnCountOnly for `where` on the layer's /query url."""
    return query(url, {"where": where, "returnCountOnly": "true", "f": "json"})["count"]

def exceeded(page):
    """Whether the server held back rows: f=json sets exceededTransferLimit at the top,
    f=geojson under "properties"."""
    return bool(page.get("exceededTransferLimit") or (page.get("properties") or {}).get("exceededTransferLimit"))
```

Create `tests/test_arcgis.py`: `exceeded` for top-level true, properties true, absent, false;
`query` retries an `{"error": ...}` body then returns the good one (patch `urllib.request.urlopen`
with a side_effect list, `net.time.sleep`, `sys.stderr`); `count` sends `returnCountOnly=true`
and returns the int.

**Verify**: `python3 -m unittest tests.test_arcgis -v` → `OK`.

### Step 3: Move SF and census onto the shared helpers

`pipeline/counties/sf/fetch.py`: add `import net` (it already does relative imports; `pipeline/`
is on `sys.path` when run through `pipeline/fetch.py`, as the LA adapter's `import fire` relies
on). Delete `UA` and `http_get`; replace each call with `net.get(...)`, keeping params and
timeouts: default 300 → pass `timeout=300` explicitly at each former default call site,
`timeout=900` at `:122`. Drop imports that become unused (`time`, `urllib.parse`,
`urllib.request`). Keep `log` (still used).

`pipeline/census.py`: add `import arcgis, net` with the other `# noqa: E402` imports. Delete `UA`
and `http_get`. `fetch_acs` → `return net.get_json(acs_url(source))`. Rewrite `fetch_tiger`:

```python
def fetch_tiger(source):
    """Every TIGERweb tract in the county, paged until the server holds none back, then checked
    against its count."""
    where = f"STATE='{source.state}' AND COUNTY='{source.county}'"
    want = arcgis.count(TIGER_URL, where)
    feats = []
    while True:
        page = arcgis.query(TIGER_URL, {"where": where, "outSR": "4326", "outFields": "GEOID,BASENAME,AREALAND",
                                        "orderByFields": "GEOID", "resultOffset": len(feats),
                                        "resultRecordCount": PAGE, "f": "geojson"})
        got = page["features"]
        feats += got
        if not arcgis.exceeded(page):
            break
        if not got:
            raise SystemExit(f"TIGERweb tracts: the server holds rows back but sent none at offset {len(feats):,}")
    if len(feats) != want:
        raise SystemExit(f"TIGERweb tracts: expected {want:,}, got {len(feats):,}; rerun with --refresh")
    return {"type": "FeatureCollection", "features": feats}
```

Drop now-unused imports (`urllib.parse`, `urllib.request`) only if nothing else uses them
(`grep -n "urllib" pipeline/census.py`).

Create `tests/test_census_fetch.py` (patch `census.arcgis.query` and `census.arcgis.count`;
`SimpleNamespace(state="06", county="075")` as the source):
1. two pages (exceeded true with 2 features, then exceeded false with 1) and count 3 → 3 features,
   second call's `resultOffset` is 2;
2. count 5 but pages total 3 → `SystemExit`;
3. exceeded true with zero features → `SystemExit`.

**Verify**: `grep -n "http_get\|urlopen" pipeline/census.py pipeline/counties/sf/fetch.py` → no
matches; `python3 -m unittest discover -s tests` → `OK`.

### Step 4: LA paging follows `exceededTransferLimit` and counts what it skips

In `pipeline/counties/la/fetch.py`:
- `import arcgis` (beside `from . import config`; bare name, see Conventions). Delete `get_json`;
  every call becomes `arcgis.query(url, params)` (`objectid_range`, `run_stripe`, `fetch_fires`,
  `fetch_dins`, `fetch_areas`). In `fetch_dins` and `fetch_areas` use `arcgis.count(url, "1=1")`
  for `want`; in `fetch_areas` replace the `truncated = ...` line with `arcgis.exceeded(data)`.
  Remove unused imports (`urllib.parse`, `urllib.request`; keep `time`, used by `main`).
- In `run_stripe`: `page = arcgis.query(src["url"], params)`, `feats = page["features"]`.
  Replace `done = len(feats) < PAGE` with:

  ```python
        # The server says whether it held rows back; a page shorter than PAGE is not the end when
        # the service's maxRecordCount is lower than PAGE.
        done = not arcgis.exceeded(page)
        if not done and not feats:
            raise SystemExit(f"{name} stripe {stripe}: the server holds rows back after OBJECTID {last} but sent none")
  ```
- Count dropped features: `skipped = len(feats) - len(rows)` and, inside the lock,
  `counter[f"{name} skipped"] += skipped` when `skipped`. Make `main`'s `counter` a
  `collections.Counter` seeded with `{name: 0 for name in names}` so the progress line still
  shows every source; the extra `"... skipped"` keys appear only when something was skipped.

Create `tests/test_la_fetch.py`. Build a temp store with `patch.object(fetch, "STORE", path)` and
`fetch.open_store()` (as `tests/test_roll_year.py` does); insert one `progress` row
`("roll", 0, 10_000, 0, 0)`. Patch `fetch.arcgis.query` with a side_effect list of roll pages
(`{"features": [{"attributes": {**dict.fromkeys(fetch.ROLL_FIELDS), "AIN": str(i), "OBJECTID": i}}, ...], "exceededTransferLimit": ...}`).
Cases:
1. **The regression**: server cap 500 < PAGE — pages of 500 (exceeded true), 500 (true), 200
   (false) → 1,200 roll rows, progress `done=1`, `last=1200`. (The old `len(feats) < PAGE` rule
   stored 500.)
2. exceeded true with zero features → `SystemExit`.
3. a shapes page with one feature whose `geometry` is null → it is not stored and
   `counter["shapes skipped"] == 1` (progress row for `shapes`; geojson feature shape
   `{"properties": {"AIN": "1", "OBJECTID": 1}, "geometry": None}`; flag under `properties`).

Call `fetch.run_stripe(db, threading.Lock(), name, 0, 10_000, 0, counter)` directly.

**Verify**: `python3 -m unittest tests.test_la_fetch -v` → `OK`;
`grep -n "len(feats) < PAGE\|def get_json" pipeline/counties/la/fetch.py` → no matches.

### Step 5: The LA fetch checks each source against the service's count

In `pipeline/counties/la/fetch.py`:
- Add `"slack"` to each `SOURCES` entry: roll `0` (the roll is a fixed yearly snapshot; it
  matched exactly on 2026-12-04), shapes `0.001` (the parcel layer is edited live; the store was
  62 short of the bounded count, 0.003%). Comment both reasons in one line each.
- Add a key helper and two functions:

  ```python
  def verified_key(name):
      return f"verified_{name}"

  def verify(db, name):
      """Compare the store's rows for `name` with the service's count over the stripes' OBJECTID
      range (rows added later are outside the stripes by design) and record the check in
      store_meta; SystemExit when they differ by more than the source's slack."""
  ```
  `verify`: `top = MAX(hi) FROM progress WHERE source=?`;
  `service = arcgis.count(src["url"], f"({src['where']}) AND OBJECTID <= {top}")`;
  `stored = COUNT(*) FROM {name}`; if `abs(service - stored) > int(service * src["slack"])`:
  `raise SystemExit(f"{name}: the store holds {stored:,} rows, the service counts {service:,} up to OBJECTID {top:,}. Move {STORE.name} aside and fetch again, or raise SOURCES['{name}']['slack'] if the county revised the layer.")`.
  Otherwise `INSERT OR REPLACE INTO store_meta` the key `verified_key(name)` with
  `json.dumps({"service": service, "stored": stored, "objectidMax": top, "checked": date.today().isoformat()})`
  and print `"{name}: {stored:,} rows, service {service:,}: complete"` to stderr.

  ```python
  def store_problems(db):
      """Why the store can't be built from (empty when it can): a source whose stripes are not all
      done, that was never checked by verify(), or whose row count changed since. No network;
      works on a read-only connection and on a store from before store_meta existed."""
  ```
  For each name in `SOURCES`: `n, done = SELECT COUNT(*), COALESCE(SUM(done), 0) FROM progress WHERE source=?`;
  if `n == 0 or done < n` → `f"{name}: the fetch has not finished"`, continue. Read
  `store_meta` for `verified_key(name)`, catching `sqlite3.OperationalError` (no table) as
  "absent"; absent → `f"{name}: never checked against the service's count"`. Else compare its
  `"stored"` with `COUNT(*)` → `f"{name}: {now:,} rows, {was:,} when checked"` on a difference.
- In `main()`, after the pool block and before the existing count prints (replace those prints;
  `verify` prints the count), `for name in names: verify(db, name)`.

Note: with every stripe done, `main()` does no paging (`stripes()` returns the saved rows) and
only runs `verify` — two count queries. That is how the owner stamps the existing store once
(Maintenance notes). **You must not run it.**

Add to `tests/test_la_fetch.py` (patch `fetch.arcgis.count`):
4. roll with 3 rows, progress done, count 3 → `store_problems(db) == ["shapes: the fetch has not finished"]`-style:
   assert no problem string starts with `"roll"`, and `store_meta` holds `verified_roll` with `"stored": 3`;
5. roll count 4 vs 3 rows, slack 0 → `SystemExit` naming both numbers;
6. shapes 999 rows vs count 1000, slack 0.001 → passes (`int(1000*0.001) == 1`);
7. `store_problems`: a stripe with `done=0` → "has not finished"; done but no meta → "never
   checked"; a row inserted after `verify` → "when checked";
8. a legacy store: a sqlite file with only `roll`, `shapes`, `progress` (no `store_meta`, all
   done), opened `?mode=ro` → problems say "never checked", no exception.
9. the count `where` sent to `arcgis.count` is `"(AIN IS NOT NULL) AND OBJECTID <= <max hi>"` for roll.

**Verify**: `python3 -m unittest tests.test_la_fetch -v` → `OK`.

### Step 6: An LA stage refuses an unfinished or unchecked store

In `pipeline/counties/la/adapter.py` `Inputs.__init__`, after `self.store = Store(store_path)`:

```python
        problems = la_fetch.store_problems(self.store.db)
        if problems:
            self.store.close()
            raise SystemExit(f"{store_path} is not a finished, checked fetch ({'; '.join(problems)}): "
                             "run python3 -I pipeline/fetch.py --county la (it resumes, then checks the counts)")
```

Add a test to `tests/test_la_fetch.py` that builds `la.Inputs(path)` on a temp store with an
unfinished stripe and expects `SystemExit` containing `"fetch.py --county la"`. Patch away the
raw-file loads: `patch.object(adapter, "_require", lambda rel, target: Path(rel))`,
`patch.object(adapter.tra, "load_rates", return_value={})`,
`patch.object(adapter.fire.Perimeters, "load", return_value=None)`,
`patch.object(adapter.areas.Areas, "load", return_value=None)`.

**Verify**:
- `python3 -m unittest discover -s tests` → `OK`.
- The live store is not yet checked, so a small LA stage must now refuse it without writing:
  `python3 -I pipeline/build.py --county la --limit-bbox=-118.24,34.12,-118.22,34.14; echo exit=$?`
  → message contains `never checked against the service's count` for roll and shapes, `exit=1`.
  Then `ls data/build 2>/dev/null` → nothing new (delete `data/build/la` in the worktree if it appeared).

### Step 7: A full stage refuses a region below its parcel floor

- `pipeline/counties/base.py` `CountyConfig`: add a last field
  `min_parcels: int = 0  # 2_000_000 | 140_000: a full stage with fewer drawn parcels stops (a short fetch)`.
- `pipeline/counties/la/config.py` `COUNTY`: `min_parcels=2_000_000` with a comment "the
  2026 build draws 2,095,431". `pipeline/counties/sf/config.py` `COUNTY`: `min_parcels=140_000`
  ("draws 154,174").
- `pipeline/stage.py` `run_stage`, right after the `MAX_PARCELS` check:

  ```python
    if bbox is None and len(by_pid) < cfg.min_parcels:
        raise SystemExit(f"{cfg.id}: {len(by_pid):,} parcels have a shape, fewer than min_parcels "
                         f"{cfg.min_parcels:,}. Check the fetch, or lower min_parcels in the county's config.py "
                         "if the roll really shrank.")
  ```
- `tests/test_counties.py` `make_config` replaces `LA`, so add `min_parcels=0` to its
  `dataclasses.replace(...)`. Add one test in `StageAndMerge`:
  `stage.run_stage(County(dataclasses.replace(make_config("aa", 0), min_parcels=100), 0.0, "11111"))`
  under `patch("sys.stderr")` → `SystemExit` containing `"min_parcels"`.

**Verify**: `python3 -m unittest discover -s tests` → `OK`.

### Step 8: Documentation

- `pipeline/counties/la/fetch.py` module docstring: add that a stripe ends when the server stops
  holding rows back (`exceededTransferLimit`), and that each run ends by checking each source
  against the service's count and recording it in `store_meta` (`verified_roll`, `verified_shapes`);
  the stage refuses a store without them.
- `docs/county-architecture.md`:
  - `CountyConfig` table: add a row `min_parcels` (a full stage with fewer drawn parcels stops) |
    2,000,000 | 140,000.
  - LA "Store." paragraph: add `progress` and `store_meta` (`roll_year`, `verified_<source>` =
    `{service, stored, objectidMax, checked}`), and that `Inputs` refuses a store whose stripes are
    not all done, or that is unchecked or changed since its check.
  - "Stage" section: add "A full stage stops below the config's `min_parcels`."
  - Add one line near the adapters: shared downloads go through `pipeline/net.py` (retry) and
    `pipeline/arcgis.py` (error bodies, `exceededTransferLimit`, counts).
- `README.md` "Build the data": change the first fetch comment to say it resumes and checks the
  counts, and under "The LA store is 1–2 GB…" add one sentence: an LA stage refuses a store until
  `fetch.py --county la` has finished and checked it.

**Verify**: `grep -n "min_parcels\|verified_" docs/county-architecture.md README.md` → matches in
both files' new lines (README only needs the store sentence).

### Step 9: Read-only live check and final run

Confirm the new count queries agree with the shared store, without writing to it:

```bash
python3 -I - <<'EOF'
import sqlite3, sys
sys.path.insert(0, "pipeline")
import arcgis
from counties.la import fetch
db = sqlite3.connect("file:data/raw/county.sqlite?mode=ro", uri=True)
for name, src in fetch.SOURCES.items():
    top = db.execute("SELECT MAX(hi) FROM progress WHERE source=?", (name,)).fetchone()[0]
    service = arcgis.count(src["url"], f"({src['where']}) AND OBJECTID <= {top}")
    stored = db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
    print(name, service, stored, abs(service - stored) <= int(service * src["slack"]))
print(fetch.store_problems(db))
EOF
```

Expected: `roll 2428433 2428433 True`; `shapes ~2433681 2433619 True` (the service number may
move slightly); then two "never checked" problems. Then:

**Verify**: `python3 -m unittest discover -s tests` → `OK`; `node --test "tests/js/"*.test.mjs` →
`fail 0`; `python3 -m py_compile pipeline/*.py pipeline/counties/*/*.py` → exit 0.

## Test plan

New files: `tests/test_net.py` (5), `tests/test_arcgis.py` (~6), `tests/test_census_fetch.py` (3),
`tests/test_la_fetch.py` (~10), plus one test in `tests/test_counties.py`. They cover: retry and
give-up; ArcGIS error body retried; `exceededTransferLimit` in both places; **paging past a page
shorter than PAGE when the server caps lower** (the bug); empty page with rows held back; skipped
features counted; count check pass/fail/slack; `store_problems` for unfinished, unchecked,
changed and legacy stores; the adapter refusing; TIGER truncation; the parcel floor. No test
touches the network or `data/raw`. Pattern: `tests/test_roll_year.py`.

## Done criteria

- [ ] `python3 -m unittest discover -s tests` → `OK`, with the new test files present
- [ ] `node --test "tests/js/"*.test.mjs` → `fail 0`
- [ ] `grep -rn "def http_get\|def get_json(url, params)\|len(feats) < PAGE" pipeline/` → no matches
- [ ] `grep -rn "urlopen" pipeline/` → only `pipeline/net.py`
- [ ] Step 6's small LA stage exits 1 naming "never checked", and Step 9's live check prints `True` twice
- [ ] `data/raw/county.sqlite` unchanged: `ls -l data/raw/county.sqlite` still dated 29 Nov 22:16, and it still has no `store_meta` table
- [ ] `git status` shows only in-scope files; no `data/build` left in the worktree
- [ ] `DATA_VERSION` unchanged

## STOP conditions

Stop and report (do not improvise) if:

- Any excerpt in "Current state" does not match the code.
- The live roll count (Step 9) differs from the store's 2,428,433, or the shapes difference
  exceeds 0.1%: the slack values are then wrong, and choosing new ones is the owner's call.
- The live services no longer return `exceededTransferLimit` on a full page (check with one
  `resultRecordCount=1000` query): the paging rule would then end every stripe after one page.
- Anything would open `data/raw/county.sqlite` read-write, or you find yourself about to run
  `pipeline/fetch.py`.
- `import net` or `import arcgis` resolves to something other than `pipeline/net.py` /
  `pipeline/arcgis.py` (`python3 -I -c "import sys; sys.path.insert(0,'pipeline'); import net, arcgis; print(net.__file__, arcgis.__file__)"`).
- A step needs changes to `tools/check_build.py`, `tools/deploy.sh`, `county_store.py` or `site/`.
- A verification fails twice after a reasonable fix.

## Maintenance notes

- **One owner step after merge**: the shared store predates `store_meta`, so every LA stage will
  refuse it until the owner runs `python3 -I pipeline/fetch.py --county la` once. With every
  stripe done it downloads nothing: it stamps `roll_year`, runs two count queries and writes
  `verified_roll` / `verified_shapes`. Do this before the next LA build, not during one.
- The shapes slack (0.1%) absorbs live edits to the parcel layer between fetch and check; the
  roll's 0 means a county revision of the roll layer stops the fetch with a message saying to
  refetch or raise the slack.
- Parcel floors live in `CountyConfig.min_parcels`, checked by the stage, not in
  `tools/check_build.py`: the deploy gate reads only merged outputs and has no county facts, and
  every merged stage already passed its floor with code at the same `DATA_VERSION`. A third
  county sets its own floor. If the owner also wants the deploy gate to compare against the last
  deployed build, that needs a record of the last deploy; plan separately.
- SF's downloads already check counts against `config.ROLL_COUNTS`/`ROLL_ROWS` and the dataset
  counts; they only gained the shared retry here.
- Deferred from finding #25: `round_coords` (`sf/fetch.py:149` vs `shapes.py:10`), `fairness.centroid`
  (`fairness.py:49`, repeats `shapes.ring_centroid`), and the bbox-grid indexes in
  `fairness.TractIndex` and `tools/check_fire.py`. The even-odd test is already shared
  (`shapes.even_odd`, `shapes.ring_edges`), so this is maintenance cost only; fold it into the
  next change to fairness or check_fire, verified by `tools/regress_la.py` checks 6.
- Reviewers: check that `net.get` never catches `SystemExit`, that `verify` runs only after every
  stripe finished, and that `store_problems` works on a read-only connection.
