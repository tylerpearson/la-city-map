# LA County build: data contract

The site covers every parcel on the LA County roll (about 2.43M). This file is the contract
between the pipeline (`pipeline/`), the site (`site/`) and hosting. Field names here are
exact.

## Store (pipeline/fetch.py, done)

`data/raw/county.sqlite`:
- `roll(ain TEXT PK, oid INT, data BLOB)` and `shapes(ain TEXT PK, oid INT, data BLOB)`.
- `data` is zlib-compressed compact JSON.
  - `roll.data`: the `ROLL_FIELDS` dict from `fetch.py`, which includes `TaxRateArea_CITY`,
    `SitusCity`, `SitusZIP5`, `CENTER_LAT` and `CENTER_LON`.
  - `shapes.data`: a GeoJSON geometry in EPSG:4326 with 6 decimals.
- Read with `sqlite3`, and decode with `json.loads(zlib.decompress(blob))`.
- The store can be large (about 1–2 GB). Stream it; don't load all shapes at once.

## Build outputs (pipeline/build.py)

All paths are relative to the repo root. `site/data/` is generated and git-ignored on `main`
(see Hosting).

| File | Contents |
|---|---|
| `data/build/parcels.ndjson` | One GeoJSON Feature per drawn parcel per line, with the tile properties below. `"id"` is an opaque integer (never the AIN). |
| `data/build/cells.ndjson` | One Feature per grid cell (below). |
| `site/data/meta.json` | Same keys as today (`area`, `rollYear`, `fiscalYear`, `recentSaleFrom`, `comps`, `parcels`, `blocks`, `totals`, `billByYear`, `byKind`, `tpsfCap`), now county-wide; later rounds add `breakdown` and `quality`. |
| `site/data/blocks/<zip>.json` | `{ "<blockKey>": block }` for every block face whose key ends in that ZIP. The block shape is unchanged from today's `blocks.json`. |
| `site/data/search/<shard>.json` | An array of `[label, lon, lat, blockKey, kind, tax, by, mktTax, units, nq]`, sorted by label. Trailing nulls are dropped; an exempt parcel has `tax` and `by` null. `blockKey` is set only when that block face has a file. |
| `site/data/search/index.json` | `{ "shards": ["ab", "car", "avenuej", …] }`, listing the shard files that exist. Names are 2 to 8 characters (1 only for a one-character street); see Search label. |

**Tile properties.** `TILE_PROPS`: `kind, addr, by, tax, tpsf, gap, blk, ex, units, hox, nq`
(`hox` and `nq`: see round 3).

**Block key.** `{dir-}{street-slug}-{hundred}-{even|odd}-{zip5}`, where `dir` is the street's
lower-case N/S/E/W prefix and is left out (with its dash) when the roll has none. The ZIP is
always the last `-`-separated part, so the site finds a block's file from its key alone.
A key with no block, such as a link shared before keys carried the direction, opens the
`n-`/`s-`/`e-`/`w-` key in the same ZIP file when exactly one exists (`findBlock` in `site/js/data.js`).

**Search label.**
- Format: `"{address}, {City}"`. For example, `"4817 Lockhaven Ave, Los Angeles"`, where
  `City` is `SitusCity` in title case.
- Street chars: the address with its house number and fraction and then a leading
  single-letter direction (`n`, `s`, `e`, `w`, when more follows) dropped, lower-cased, keeping
  only `[a-z0-9]`. For example, `"1234 N Figueroa St"` → `"figueroast"`.
- Shard: a prefix of the street chars. Shards start as 2-character prefixes; one with more than
  `MAX_SHARD` (10,000) entries is split by one more character, up to `MAX_PREFIX` (8) characters
  (`"avenuej"` for the Antelope Valley's "W Avenue J"). An entry whose street chars equal the
  prefix stays in a shard named by the prefix. `search_index.py` builds them.
- Lookup: a text's shard is the longest name in `index.json` that is a prefix of its street
  chars (at least 2 characters, unless the street chars are shorter), or none. The site applies
  it to the typed query (`searchShard` in `site/js/data.js`), and `find_shard` in
  `search_index.py` is the same rule; `tests/fixtures/shard_cases.json` keeps them identical.
  For a split prefix, results start once the query reaches the split: `"123 ca"` finds nothing
  county-wide, `"123 carm"` finds Carmona Ave.

**Grid cells (`cells.ndjson`, `pipeline/grid.py`).**
- Six resolutions (`grid.GRIDS`), each half the last, so every zoom step refines the map
  instead of only enlarging it. Each feature carries `"tippecanoe": {"minzoom", "maxzoom"}` for
  the zooms it draws at:

  | Cell | Grid (lon × lat) | Zooms |
  |---|---|---|
  | about 4 km | `0.04°` × `0.036°` | z6–7 (the county view on a phone needs zooms below 8) |
  | about 2 km | `0.02°` × `0.018°` | z8 |
  | about 1 km | `0.01°` × `0.009°` | z9 |
  | about 500 m | `0.005°` × `0.0045°` | z10 |
  | about 250 m | `0.0025°` × `0.00225°` | z11 |
  | about 125 m | `0.00125°` × `0.001125°` | z12 |
- A parcel falls in the cell holding its center. Only cells containing at least one parcel
  are written.
- Properties, matching the parcel mode props so the same color expressions work:
  - `gap`: median gap of houses that have one;
  - `by`: median base year of non-exempt parcels;
  - `pre`: share (0–100, rounded) of those non-exempt parcels whose base year is before 1990.
    The map colors Year tax set by `pre` on cells, because a cell's median year regresses
    to the 1990s–2000s everywhere;
  - `tpsf`: median tax per sq ft;
  - `houses`: number of houses that have a gap;
  - `gapSum`: summed gap of those houses;
  - `n`: parcel count.
- Omit a mode prop when it has no inputs.

## Tiles (pipeline/tiles.sh)

| Archive | Zooms | Notes |
|---|---|---|
| `site/data/cells.pmtiles` | z6–12 | layer `cells`, from `cells.ndjson`; each cell only at its own zooms; no feature drops |
| `site/data/parcels/<z11x>-<z11y>.pmtiles` | z13–15 | layer `parcels`; split by each tile's z11 ancestor |
| `site/data/parcels/index.json` | – | `{ "zoom": 11, "minzoom": 13, "maxzoom": 15, "bounds": [w,s,e,n], "archives": ["<x>-<y>", …], "build": "<id>" }` |

To build the parcel archives:
1. Run tippecanoe once over `parcels.ndjson` into a temporary `.mbtiles`.
2. Split its rows by z11 ancestor (`x >> (z-11)`, `y >> (z-11)`, using XYZ y) into one
   `.mbtiles` per region, then `pmtiles convert` each.
3. Every archive must be under 300 MB (`wrangler r2 object put`'s limit). The archives live in
   R2 and `worker/index.js` serves them by byte range.
4. Delete the temporary files.

Disk is tight (about 12 GB free), so stream data and clean up as you go.

## Site

- **Parcel tiles** come from one MapLibre vector source. Its URL is `regional://parcels`, and
  a custom protocol in `site/js/tiles.js` routes each `z/x/y` to the archive named by its z11
  ancestor. It reads `data/parcels/index.json` first. A tile outside every archive returns
  empty.
- **Cells** are a second vector source (`pmtiles://…/data/cells.pmtiles`). Cell layers draw
  below z13 (`PARCEL_ZOOM`) and parcel layers from z13. Each is colored by
  `colorExpression(mode, level)` for its level, `"cells"` or `"parcels"`; the map keeps the
  store's `level` in step with its zoom (`syncLevel` in `site/js/map.js`).
- **Blocks** load with `data.block(key)`, which becomes `async`. It fetches
  `data/blocks/<zip>.json` once per ZIP and caches it.
- **Search** loads `search/index.json` up front. Each shard file is fetched on first need and
  cached.
- **Headline**: always the county total from `meta.totals`; the block panel carries local
  totals. (The "in view" total was dropped, so cells need no feature id.)
- **Basemap**: OpenFreeMap tiles, glyphs and sprite over the network, plus AWS terrain tiles,
  as in the original style. The self-hosted basemap, `pipeline/basemap.py`, the artifact
  packager and the packed-asset path all go away. The site is hosted on Cloudflare (see Hosting), not
  as a claude.ai artifact.

## Hosting

- https://prop13.typearson.dev is one Cloudflare Worker (`wrangler.jsonc`). `site/` is served as
  static assets (each file under 25 MiB, at most 20,000 files).
- Static assets ignore `Range` headers, so `*.pmtiles` paths run `worker/index.js` first. It
  reads the archive from the R2 bucket `prop13-map-data` (key: the path under `data/`) with the
  request's range and answers 206. `site/.assetsignore` keeps the archives and dotfiles out of
  the static upload.
- `site/data/` is git-ignored. `tools/deploy.sh` checks the build, uploads changed archives
  (`tools/upload_tiles.sh`, MD5 record in `data/build/r2-uploaded.txt`), then runs
  `wrangler deploy`.

## Build manifest

`build.py` stamps every build with one manifest, written to `meta.json` as `"build"` and to
`data/build/build.json`:

- `id`: the build time as `YYYYMMDDTHHMMSSZ` (UTC); the build's identity.
- `dataVersion`: the integer in `DATA_VERSION` at the repo root.
- `source`: `git rev-parse --short HEAD`; `dirty`: true when `pipeline/` or `DATA_VERSION`
  had uncommitted changes.
- `builtAt`: ISO 8601 UTC time; `bbox`: the `--limit-bbox` list, or `null` for a full build.

`split_tiles.py` (via `tiles.sh`) and `fairness.py` copy `id` from `data/build/build.json` into
`parcels/index.json` and `fairness.json` as `"build"` (`null` when there is no manifest).

`DATA_VERSION` is the data contract between the site code and the data: bump it in the commit
that changes file shapes, tile zooms, layer names or props, and rebuild before deploying it.

The gate: `tools/deploy.sh` refuses unless `meta.build` exists, `bbox` is `null`, `dataVersion`
  equals `DATA_VERSION` at `HEAD`, `parcels/index.json` and `fairness.json` carry the same
  build id, `cells.pmtiles` and `tracts.geojson` are newer than `meta.json`, and
  `tracts.geojson` is no newer than `fairness.json` (a `census.py` run after `fairness.py` drops
  the tracts' fairness fields), and every stop in `site/content/tour.json` names, by its exact
  key, a block in `site/data/blocks/`. A dirty build only warns. The checks live in
  `tools/check_build.py`. It also refuses when `site/`, `worker/` or `wrangler.jsonc` have
  uncommitted changes, so the live code is always a commit.

## Additions (round 2)

**Parcel tile props** (houses only; omitted when false or unknown):
- `oo: 1`: the roll's homeowner's exemption is > 0 (renamed `hox` in round 3).
- No transfer flag: `RecordingDate` also moves on refinances and other recorded documents
  (it spikes in the 2020–21 refinance boom, and a quarter of houses have one before their base
  year), so it can't identify inherited houses or transfers without a reset.

**Block house records** in `blocks/<zip>.json` carry the same `oo` (`hox` from round 3).

**New buyer's tax for recent buyers.** A house whose base year is at or after
`config.RECENT_SALE_FROM` already pays about a new buyer's tax, so its `mktTax` equals its
`tax`, its `gap` is 0 and its `mkt` is its taxable value (`tax / rate`).

**meta.json** adds:
- `totals.gapLevy`: the summed gap at the 1% levy only, Σ gap × 1% ÷ the parcel's rate, for
  the revenue split.
- `breakdown`, shaped
  `{ "ownerOccupied": {houses, gap}, "notOwnerOccupied": {houses, gap} }`
  with summed gaps over houses that have a gap (keys renamed in round 3).
- `housesByYear` is removed, along with the time-lapse.

**New files.**
- `site/data/fairness.json` (`pipeline/fairness.py`):
  `{ byIncome: [{from, to, tracts, houses, breakMed}×5], byOwnerAge: [...], minHouses }`.
- `site/content/` is hand-built and tracked: `revenue.json`, plus `history.json` and
  `states.json`, which the site no longer loads (kept as sourced reference data).
  - `revenue.json`: `{ fiscalYear, levy, shares: [{key, label, pct}], note, source: {name, url} }`.
  - `tour.json`: `{ stops: [{ block, place, line }] }`, the "Places to start" stops; loaded by
    `data.js`, drawn by `site/js/tour.js`.
  - The site loads these from `content/`, not `data/`.

**Tracts** (`tracts.geojson`) add:
- `senior65Pct` and `seniorOk`;
- `income` and `incomeOk`;
- after `fairness.py`: `houses` and `breakMed`.

## Additions (round 3: data quality, `DATA_VERSION` 3)

**Comps: recent base years not set by a sale at market.** A house whose base year is at or after
`config.RECENT_SALE_FROM` counts as a sale at market (a comp, with `gap` 0) only if its assessed
$/sq ft is at least `parcels.NON_MARKET_SHARE` (0.25) of the median of its `COMPS_K` (15)
nearest other recent sales. Every recent sale is judged against all of them in one pass. One
below that (a base-value transfer, a family or disaster transfer) is left out of the comps and
estimated like any other house. A sale with fewer than `COMPS_K` other recent sales within reach
is kept: too few to judge it by. `MarketEstimator.non_market` counts the rejected ones.

**Houses with no estimate** (`pipeline/quality.py`, run after the estimate and before blocks,
cells, search and meta). For a house estimated from comps, its excess is (`mkt` ÷ land +
improvements) ÷ the median of that ratio over every house with an estimate and the same base year
(recent sales at market included, so a 2024+ house is measured against market level, about 1).
- `nq: "assessed"`: land + improvements under $1,000, a placeholder on the roll. It has no
  `mkt`, `mktTax` or `gap`; it keeps `tpsf`.
- `nq: "size"`: the house is at least 3× the median sq ft of the sales that priced it, its excess
  is at least 5, and its record lists at least 1,000 sq ft per bedroom and bathroom, or none. It
  has no `mkt`, `mktTax`, `gap` or `tpsf`.
- `nq: "built"`: base year after 1975 and 0–2 years after the year built, with an excess of at
  least 3 (price-restricted, or assessed before it was finished) after dividing out the
  estimate's size bias, min(sq ft ÷ comps' median sq ft, 2) ^ 0.5, measured by leave-one-out over
  the recent sales. It has no `mkt`, `mktTax` or
  `gap`; it keeps `tpsf`.

**Parcel tile props and block house records:**
- `hox: 1` replaces `oo`: the roll's homeowner's exemption is > 0. Left out when false. The site
  says "Homeowner's exemption", never that the owner lives there.
- `nq`: `"assessed"`, `"size"` or `"built"`, above. Left out otherwise.
- Search entries carry `nq` as a tenth field, so a house with no block face says why it has no
  new buyer's tax.

**meta.json:**
- `totals.gap` is net: houses that pay more than their estimate count against it.
  `totals.over` is `{houses, gap}` for those houses (`gap` is their negative sum).
- `quality`: `{nonMarket, assessed, size, built}`, the counts of the rules above.
- `breakdown` is `{ "exemption": {houses, gap}, "noExemption": {houses, gap} }`.
