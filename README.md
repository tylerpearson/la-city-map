# Same Street, Different Bill

Prop 13 property tax across LA County, house by house.

## Build the data

```bash
python3 -I pipeline/fetch.py      # roll + parcel shapes -> data/raw/county.sqlite (resumable)
python3 -I pipeline/build.py      # meta, blocks, search -> site/data/; parcels + cells -> data/build/
pipeline/tiles.sh                 # site/data/cells.pmtiles, site/data/parcels/*.pmtiles
python3 -I pipeline/census.py     # site/data/tracts.geojson (every LA County tract)
python3 -I pipeline/fairness.py   # site/data/fairness.json; adds the break per house to tracts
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

It needs `npx wrangler login` once. Static files must be under 25 MiB. A copy also runs on GitHub Pages, which publishes from `main` and the
`site-data` branch (`site/data/` is generated and not tracked on `main`):

```bash
tools/publish_data.sh             # one commit of site/data/, force-pushed to origin site-data
gh workflow run pages.yml         # deploy main + site-data to GitHub Pages
```

Both scripts refuse to run when `site/data/` is incomplete (`tools/check_build.py`).
`publish_data.sh` also refuses a file over GitHub's 100 MB limit, or a `site/` over the 1 GB
Pages limit. Pushes to `main` deploy to Pages on their own with the last published data. Pages must be set to deploy from GitHub Actions.

Code and data must agree on `DATA_VERSION`. `publish_data.sh` publishes only a full build
stamped with the `DATA_VERSION` at `HEAD`, and the Pages deploy fails if the published data's
version differs from `main`'s. So when a change bumps `DATA_VERSION`, publish its data first,
then push the code (see "Build manifest" in docs/county-architecture.md).

## Sources

- LA County Assessor Parcel Data Roll 2026 and parcel boundaries (County of Los Angeles eGIS)
- LA County Auditor-Controller tax rates by tax rate area, FY 2026-27
- American Community Survey 2020–24 (U.S. Census Bureau)
- Basemap: OpenFreeMap, © OpenMapTiles, © OpenStreetMap contributors
- Hillshade: Terrain Tiles (Mapzen, AWS Open Data)
