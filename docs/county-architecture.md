# LA County build: data contract

The site covers every parcel on the LA County roll (about 2.43M). This file is the contract
between the pipeline (`pipeline/`), the site (`site/`) and hosting. Field names here are
exact.

## Store (pipeline/fetch.py, done)

`data/raw/fire/perimeters-2025.geojson` (`config.FIRE_FILE`, `fetch.py --only fires`): the
CAL FIRE FRAP perimeters of `config.FIRES`, as fetched (round 4: fire). `build.py` refuses to run
without it.

`data/raw/areas/csa.geojson` (`config.AREAS_FILE`, `fetch.py --only areas`): LA County's
Countywide Statistical Areas, as fetched (round 5: area). `build.py` refuses to run without it.

`data/raw/fire/dins-2025.geojson` (`config.DINS_FILE`, `fetch.py --only dins`): CAL FIRE's damage
inspection points for `config.DINS_LAYERS`, each tagged with its fire as `FIRE`. Read only by
`tools/check_fire.py`.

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
| `site/data/meta.json` | Same keys as today (`area`, `rollYear`, `fiscalYear`, `recentSaleFrom`, `comps`, `parcels`, `blocks`, `totals`, `billByYear`, `byKind`, `tpsfCap`), now county-wide; later rounds add `breakdown`, `quality`, `preYear` and `premium`. |
| `site/data/blocks/<zip>.json` | `{ "<blockKey>": block }` for every block face whose key ends in that ZIP. The block shape is today's `blocks.json` plus `premium` (round 4). |
| `site/data/search/<shard>.json` | An array of `[label, lon, lat, area, blockKey, kind, tax, by, mktTax, units, nq, burned]`, sorted by label. Trailing nulls are dropped; an exempt parcel has `tax` and `by` null. `area` indexes `index.json`'s `areas` (round 5), null outside every area. `blockKey` is set only when that block face has a file. |
| `site/data/search/index.json` | `{ "shards": ["ab", "car", "avenuej", …], "areas": ["Santa Clarita", …] }`: the shard files that exist, and the area names search entries cite (round 5). Shard names are 2 to 8 characters (1 only for a one-character street); see Search label. |

**Tile properties.** `TILE_PROPS`: `kind, addr, by, tax, tpsf, gap, blk, ex, units, hox, nq, share, burned`
(`hox` and `nq`: see round 3; `share` and `burned`: see round 4).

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
  | about 2 km | `0.02°` × `0.018°` | z6–7 (the county view on a phone needs zooms below 8) |
  | about 1 km | `0.01°` × `0.009°` | z8 |
  | about 500 m | `0.005°` × `0.0045°` | z9 |
  | about 250 m | `0.0025°` × `0.00225°` | z10 |
  | about 125 m | `0.00125°` × `0.001125°` | z11 |
  | about 62.5 m | `0.000625°` × `0.0005625°` | z12 |
- A parcel falls in the cell holding its center. Only cells containing at least one parcel
  are written.
- Properties, matching the parcel mode props so the same color expressions work:
  - `gap`: median gap of houses that have one;
  - `share`: median `share` of houses that have one (round 4);
  - `by`: median base year of non-exempt parcels;
  - `pre`: share (0–100, rounded) of those non-exempt parcels whose base year is before 1990.
    The map colors Year tax set by `pre` on cells, because a cell's median year regresses
    to the 1990s–2000s everywhere;
  - `tpsf`: median tax per sq ft;
  - `burnedPct`: share (0–100, rounded) of the cell's parcels that are burned lots, left out
    when 0 (round 4: fire). Burned lots count in `n` and nowhere else;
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
  - `tour.json`: `{ stops: [{ block, line }] }`, the "Places to start" stops; loaded by
    `data.js`, drawn by `site/js/tour.js`. (A stop's `place` was dropped in round 5: the block
    panel shows the face's `area`.)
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

## Additions (round 4, `DATA_VERSION` 4)

**Tile props and block house records.** `share`: an integer, `round(100 * tax / mktTax)`, on
houses with a new buyer's tax (`mktTax > 0`). It is part of the estimate
(`parcels.ESTIMATE_KEYS`: `mkt`, `mktTax`, `gap`, `share`), set by `MarketEstimator.apply` and
dropped with the rest by `quality.flag`, so a house with `nq` has none.
- A recent sale at market has `share` 100.
- It exceeds 100 when a house pays more than its estimate, and is not capped: the color scale's
  top step takes those.
- Block house records are the props minus `blk` and `kind`, so they carry it too.

**Block field.** `premium`: `{"new": float, "old": float}` (`blocks.premium`), each to the cent:
the median `tpsf` of the face's houses bought at market since `config.RECENT_SALE_FROM`
(`Parcel.sale_ppsf` set, so a recent base year the estimator rejected as not at market doesn't
count), and the median `tpsf` of its houses with tax set before `config.PRE_YEAR` (1990).
- Present only when the face has at least `blocks.NEWCOMER_MIN` (3) such recent sales and
  `blocks.LONGTIME_MIN` (3) such longtime houses, each with a `tpsf`, and the longtime median is
  above 0. Left out otherwise, never null.
- Three, because with one or two recent sales a single lot or teardown sale set the figure
  (median of two is their mean). About 900 faces qualify.
- The block panel shows the two medians in dollars, not as a multiple, so it never reads as a
  second N× beside the receipts'.

**Cells.** `share`: median `share` of the cell's houses that have one; left out when none do.
`houses` still counts houses with a gap, the same set.

**Config.** `config.PRE_YEAR` (1990) replaces `grid.PRE_YEAR` and the 1990 in
`summaries.by_kind`.

**meta.json:** new `preYear` (`config.PRE_YEAR`) beside `recentSaleFrom`; the block panel reads
both cutoffs from meta. New `premium`: `blocks.premium` over every house in the county, the
figures method.html quotes. Search entries unchanged.

## Additions (round 4: fire)

Same `DATA_VERSION` (4) as the round 4 additions above: both landed before a build carried 4.

**Source.** CAL FIRE FRAP, California Fire Perimeters (all), layer 0 of
`services1.arcgis.com/jUJYIo9tSA7EHvfZ/.../California_Historic_Fire_Perimeters/FeatureServer`,
queried by IRWIN incident id (`config.FIRES`: Eaton `{72660ADC-…}`, Palisades `{A7EA5D21-…}`), which
stays the same across re-editions of the layer. One request, written atomically to
`config.FIRE_FILE`; the fetch checks each id comes back exactly once.

**Burned lot** (`pipeline/fire.py`): a use with a building (`fire.had_building`: `UseType` SFR, CND or
R-I, or C/I with `SQFTmain` over 0), `Roll_ImpValue` under `fire.BURNED_IMP` ($10,000), and the
parcel's center inside a perimeter (even-odd, `shapes.even_odd`). C/I needs building area on record
because many of its use codes have no building (parking lots, `2700`: 97% list none county-wide);
residential uses don't, because the Assessor cleared the area on some destroyed houses. The center
is the roll's `CENTER_LON`/`CENTER_LAT`; `build.load_parcels` sets a row without one apart, and
`build.footprints` makes it a parcel at its shape's centroid, so every drawn parcel is tested.

**Damage check** (`tools/check_fire.py`): joins CAL FIRE's damage inspections (DINS, one point per
structure; `config.DINS_LAYERS`, fetched with `pipeline/fetch.py --only dins` to `config.DINS_FILE`)
to the drawn parcels in `data/build/parcels.ndjson`, and prints how many inspected burned lots had a
destroyed structure. The build doesn't read DINS.

**Parcel props** (`parcels.from_row(row, rates, perimeters, center)`):
- `burned`: the fire's display name, `"Eaton"` or `"Palisades"`, from `config.FIRES`. A tile prop,
  in block house records, and the 11th search field. The site has no fire table.
- A burned lot keeps no building facts: `sqft` 0, `yb`/`bd`/`ba` null, so no `tpsf`. It keeps
  `tax`, `by`, `ex`, `units`.
- It is never a comparable house (`is_comparable_house(row, burned)`): a burned SFR is kind `o`,
  burned R-I and C/I keep `a` and `c` (so `byKind` counts their land tax). No estimate, no
  `sale_ppsf`, so never a comp.
- A burned lot with a house use code (0100, 0101) keeps `blk` and `hox`, so it sits on its block
  face and counts toward `MIN_HOUSES`. It is never in a face's `premium` (no `tpsf`).

**Cells.** `burnedPct` (above). `gap`, `share`, `by`, `pre` and `tpsf` describe standing parcels.

**Site.** `scales.BURNED` (`#8c8f94`) is the first case of every parcel mode's color expression;
a cell draws `BURNED` when `burnedPct >= scales.BURNED_CELL` (50) and is drawn then even with no
mode prop. Burned lots stay flat in 3D. Tract modes are unchanged.

**tools/check_build.py** refuses a tour stop whose block has a burned lot.

**meta.json:** unchanged; the build log carries the burned counts per fire.

## Additions (round 5: area, `DATA_VERSION` 5)

**Source.** LA County Countywide Statistical Areas (CSA): layer 23, "Community Boundaries (CSA)", of
`public.gis.lacounty.gov/.../LACounty_Dynamic/Political_Boundaries/MapServer` (county eGIS, the
parcel shapes' host). 374 polygons: every city, the communities of Los Angeles, Long Beach and a few
other cities, and every unincorporated area. `fetch.py --only areas` checks the layer's name, gets
every feature in one request (refusing a short or truncated one) and writes `config.AREAS_FILE`.
The service credits the LA County Registrar-Recorder/County Clerk and states no license; it is public
county GIS on the same host as the parcel shapes. `Areas.load` refuses a file in which any name in
the special-case tables below no longer occurs (`areas.stale_keys`), so a county rename fails the
build instead of silently dropping a rule.

**Name** (`areas.display_name`). `LCITY` and `COMMUNITY` are stripped and `COMMUNITY` respelled
(`areas.SPELLING`: "Silverlake" → "Silver Lake", "View Park/Windsor Hills" →
"View Park-Windsor Hills", "Westhills" → "West Hills", …) and `LCITY` too (`areas.CITY_SPELLING`:
"La Cañada Flintridge", "City of Industry"). `taken` is every city CSA's city and community name. Then:
1. Unincorporated: `"Near {COMMUNITY}"` when `COMMUNITY` is taken (a county pocket named for a
   place it isn't in) and not in `areas.OWN_NAME` (Florence-Firestone, Angeles National Forest);
   `COMMUNITY` otherwise ("Altadena", "East Los Angeles"). The respelled "Westhills" and "West LA"
   pockets become "Near West Hills" and "Near West Los Angeles".
2. A city CSA with no community, or a Long Beach pier, water or breakwater: the city.
3. Long Beach's direction-named communities: `areas.LONG_BEACH` ("Eastside" → "East Long Beach").
4. `areas.LA_CITY`: LA's "Central" is "Historic South-Central, Los Angeles", and LA's part of
   Florence-Firestone is "Florence, Los Angeles" (the unincorporated rest keeps "Florence-Firestone").
5. A community containing its city's name: the community ("West Los Angeles").
6. "Downtown": `"Downtown {city}"`.
7. Otherwise `"{COMMUNITY}, {city}"` ("Leimert Park, Los Angeles").

356 distinct names; the longest is "San Francisquito Canyon/Bouquet Canyon".

**Assignment.**
- A parcel's area (`Parcel.area`, never a prop, so not in tiles or house records) is the CSA holding
  its center (`shapes.RegionIndex`, the same banded `shapes.Region` test the fire perimeters use).
  About 86 centers fall outside every CSA (beach lots, Catalina's Isthmus); they have none. There is
  no nearest-area fallback.
- A block face's area (`blocks.face_area`) is the most common area among its houses; on a tie, the
  tied area of the first house in address order. About 0.4% of faces (about 700 counting every
  roll row) straddle two areas, sometimes a city and an unincorporated area with different tax rates
  (Compton / East Rancho Dominguez, Altadena / Pasadena); the panel names only the majority. A later
  option is to name both when the minority is about 30% or more.

**Known limits.** The name says where a place is, not which jurisdiction taxes it. CSA lines and tax
rate area cities disagree for about 1,660 parcels, mostly vacant Antelope Valley land named
"Lancaster"; among houses, for example, some San Pedro condos in LA read "Rancho Palos Verdes" and
some unincorporated homes near Calabasas read "Calabasas". Unincorporated "North Lancaster",
"East Lancaster" and "East Covina" keep the county's names.

**Block field.** `area`: the face's area name. Left out when none, never null.

**Search entries.** `area` is the 4th field (index 3), before `blockKey`: an integer index into
`search/index.json`'s new `areas` (names by parcel count, most first, then by name), or null.
Putting it early keeps it from padding the trailing nulls of most entries.

**Site.** Entries are parsed in `js/entry.js` (shared by search.js and data.js). The block panel and the searched-parcel card show the area in one line under the title
(the card falls back to the city). The search suggestions keep the `"{address}, {City}"` label,
which is what the input shows on pick. Tour stops lose `place`: the block panel names the area.

**meta.json, tiles, cells:** unchanged.

