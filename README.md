# Same Street, Different Bill

Prop 13 property tax across LA County, house by house: https://prop13.typearson.dev

## Build the data

Each county has an adapter under `pipeline/counties/<id>/` (`la`, `sf`). A county stage turns its
roll into region outputs under `data/build/<id>/`; the merge combines every region into `site/data/`.

```bash
python3 -I pipeline/fetch.py --county la                # roll + parcel shapes -> data/raw/county.sqlite (resumes, then checks the counts)
python3 -I pipeline/fetch.py --county la --only fires   # 2025 fire perimeters -> data/raw/fire/ (the LA stage needs them)
python3 -I pipeline/fetch.py --county la --only areas   # statistical areas -> data/raw/areas/
python3 -I pipeline/fetch.py --county sf --only TARGET  # SF sources -> data/raw/sf/ (targets: --help)

python3 -I pipeline/build.py --county la   # LA stage -> data/build/la/
python3 -I pipeline/build.py --county sf   # SF stage -> data/build/sf/
python3 -I pipeline/build.py --merge       # meta, blocks, search -> site/data/; manifest -> data/build/build.json
pipeline/tiles.sh                          # every region -> site/data/cells.pmtiles, site/data/parcels/*.pmtiles
python3 -I pipeline/census.py --county la  # LA tracts -> data/build/la/tracts.geojson
python3 -I pipeline/census.py --county sf  # SF tracts -> data/build/sf/tracts.geojson
python3 -I pipeline/counties/sf/validate.py  # SF figures -> data/build/sf/validation.json (needs SF tracts)
python3 -I pipeline/fairness.py            # site/data/{tracts.geojson, tracts.meta.json, fairness.json}
python3 -I tools/check_build.py site/data "$(cat DATA_VERSION)"
```

`validate.py` exits 1 when San Francisco misses a target. Its deciles set the SF scales in
`site/content/regions.json` (sources cited in `site/content/README.md`), and `method.html` quotes
its figures, so rerun it after every SF stage or SF census run.

`python3 -I pipeline/build.py` with no arguments runs every stage and then the merge. A stage
takes `--limit-bbox=W,S,E,N` for quick runs; `--merge --regions la` merges only the regions
named, for a build before every county has a stage.

To check the burned-lot rule against CAL FIRE's damage inspections after an LA stage:

```bash
python3 -I pipeline/fetch.py --county la --only dins  # damage inspections -> data/raw/fire/ (not read by the build)
python3 -I tools/check_fire.py                        # share of inspected burned lots with a destroyed building
```

To check that LA's outputs match a reference LA build (another checkout's `data/build` and
`site/data`):

```bash
python3 -I tools/regress_la.py REF_ROOT .   # [--checks 1,2,...]
```

`pipeline/config.py` holds what every region shares (comps, region order). Each county's
`counties/<id>/config.py` holds its `CountyConfig` (roll year, cutoffs, buckets, census FIPS) and
its sources. The data-quality rules (non-market base years in `parcels.py`, houses with no
estimate in `pipeline/quality.py`) have their constants beside them; `site/method.html` explains
each. `pipeline/tiles.sh` needs `tippecanoe` and `pmtiles` on the path.
`docs/county-architecture.md` describes the adapter interface and every output file.

The LA store is 1–2 GB and the stage streams through it, so leave a few GB of disk free.
An LA stage refuses a store until `fetch.py --county la` has finished and checked it.

### New roll year

LA: set `ROLL_YEAR`, `FISCAL_YEAR` and `TRA_FILE` (and `recent_sale_from`) in
`pipeline/counties/la/config.py`, move `data/raw/county.sqlite` aside, then fetch again. The LA
fetch refuses a store from another year and every stage refuses rows from another year.

## Test

```bash
tools/test.sh
```

It runs `python3 -m unittest discover -s tests` and `node --test "tests/js/*.test.mjs"`.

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
tools/deploy.sh                   # tests, the build and Cloudflare's limits, then wrangler deploy
tools/prune_tiles.sh --delete     # after a deploy: drop all but the two newest builds' archives
```

Each build's archives go to R2 under `v/<build id>/`, so a deploy switches code, JSON and tiles together.

It needs `wrangler login` once; the wrangler version is pinned in `tools/wrangler.sh`. `site/data/` is generated and not tracked; the deploy sends
the local build with the committed code. It refuses when `site/data/` is incomplete or is not
one full build stamped with the `DATA_VERSION` at `HEAD` (`tools/check_build.py`, "Build
manifest" in docs/county-architecture.md), when a test fails, when the site code has uncommitted changes, when (except `--dry-run`) `HEAD`
is not on `origin/main` (`--allow-unpushed` overrides), or when a static file is over Cloudflare's
25 MiB limit. It also refuses implausible region figures, keys outside the allowlists in public
block and search files, and a missing or failed county validation; `PROP13_ACCEPT=<id> tools/deploy.sh`
accepts a region's figures after checking them.

## Sources

- LA County Assessor Parcel Data Roll 2026 and parcel boundaries (County of Los Angeles eGIS)
- LA County Auditor-Controller tax rates by tax rate area, FY 2026-27
- American Community Survey 2020–24 (U.S. Census Bureau)
- Fire perimeters: CAL FIRE FRAP, California Fire Perimeters (Eaton and Palisades, 2025), by IRWIN incident id (`pipeline/fetch.py --county la --only fires`)
- Damage inspections: CAL FIRE DINS, Eaton and Palisades 2025 (`pipeline/fetch.py --county la --only dins`, `tools/check_fire.py`)
- Basemap: OpenFreeMap, © OpenMapTiles, © OpenStreetMap contributors
- Hillshade: Terrain Tiles (Mapzen, AWS Open Data)
