# Same Street, Different Bill

Prop 13 property tax across LA County, house by house: https://prop13.typearson.dev

## Build the data

```bash
python3 -I pipeline/fetch.py      # roll + parcel shapes -> data/raw/county.sqlite (resumable)
python3 -I pipeline/fetch.py --only fires  # 2025 fire perimeters -> data/raw/fire/ (build.py needs them)
python3 -I pipeline/build.py      # meta, blocks, search -> site/data/; parcels + cells -> data/build/
pipeline/tiles.sh                 # site/data/cells.pmtiles, site/data/parcels/*.pmtiles
python3 -I pipeline/census.py     # site/data/tracts.geojson (every LA County tract)
python3 -I pipeline/fairness.py   # site/data/fairness.json; adds the break per house to tracts
```

To check the burned-lot rule against CAL FIRE's damage inspections after a build:

```bash
python3 -I pipeline/fetch.py --only dins  # damage inspections -> data/raw/fire/ (not read by the build)
python3 -I tools/check_fire.py            # share of inspected burned lots with a destroyed building
```

`fairness.py` adds to `tracts.geojson` in place, so run it again after every `census.py` run.

`pipeline/config.py` holds the area, roll year, tax rates by tax rate area, and comp settings.
The data-quality rules (non-market base years in `parcels.py`, houses with no estimate in
`pipeline/quality.py`) have their constants beside them; `site/method.html` explains each.
`pipeline/tiles.sh` needs `tippecanoe` and `pmtiles` on the path. `docs/county-architecture.md`
describes every output file.

The store is 1–2 GB and the tile build streams through it, so leave a few GB of disk free.

### New roll year

Set `ROLL_YEAR`, `FISCAL_YEAR`, `TRA_FILE` and `RECENT_SALE_FROM` in `pipeline/config.py`, move
`data/raw/county.sqlite` aside, then fetch again. `fetch.py` refuses a store from another year
and `build.py` refuses rows from another year.

## Test

```bash
python3 -m unittest discover -s tests
node --test "tests/js/*.test.mjs"
```

## Run the site

```bash
python3 tools/serve.py
```

Then open http://localhost:5174. The basemap, glyphs and terrain load from OpenFreeMap and AWS.

## Deploy

The site runs on Cloudflare at https://prop13.typearson.dev (`wrangler.jsonc`). `site/` is served
as static assets, except the PMTiles archives: static assets can't answer byte-range requests,
so `tools/upload_tiles.sh` puts the archives in the R2 bucket `prop13-map-data` and
`worker/index.js` serves them from there:

```bash
tools/deploy.sh                   # checks the build and Cloudflare's limits, then wrangler deploy
```

It needs `npx wrangler login` once. `site/data/` is generated and not tracked; the deploy sends
the local build with the committed code. It refuses when `site/data/` is incomplete or is not
one full build stamped with the `DATA_VERSION` at `HEAD` (`tools/check_build.py`, "Build
manifest" in docs/county-architecture.md), when the site code has uncommitted changes, or when a
static file is over Cloudflare's 25 MiB limit.

## Sources

- LA County Assessor Parcel Data Roll 2026 and parcel boundaries (County of Los Angeles eGIS)
- LA County Auditor-Controller tax rates by tax rate area, FY 2026-27
- American Community Survey 2020–24 (U.S. Census Bureau)
- Fire perimeters: CAL FIRE FRAP, California Fire Perimeters (Eaton and Palisades, 2025), by IRWIN incident id (`pipeline/fetch.py --only fires`)
- Damage inspections: CAL FIRE DINS, Eaton and Palisades 2025 (`pipeline/fetch.py --only dins`, `tools/check_fire.py`)
- Basemap: OpenFreeMap, © OpenMapTiles, © OpenStreetMap contributors
- Hillshade: Terrain Tiles (Mapzen, AWS Open Data)
