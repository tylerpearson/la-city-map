# The Tax Next Door: The Prop 13 Gap

Prop 13 property tax across seven California counties (LA, San Diego, San Bernardino, San Francisco,
Contra Costa, Sonoma and San Joaquin), house by house:
https://prop13.typearson.dev

## Build the data

Each county has an adapter under `pipeline/counties/<id>/` (`la`, `sd`, `sb`, `sf`, `cc`, `son`, `sj`). A county stage turns its
roll into region outputs under `data/build/<id>/`; the merge combines every region into `site/data/`.

```bash
python3 -I pipeline/fetch.py --county la                # roll, parcel shapes, recent houses' reason codes -> data/raw/county.sqlite (resumes, then checks the counts)
python3 -I pipeline/fetch.py --county la --only fires   # 2025 fire perimeters -> data/raw/fire/ (the LA stage needs them)
python3 -I pipeline/fetch.py --county la --only areas   # statistical areas -> data/raw/areas/
python3 -I pipeline/fetch.py --county sd --only TARGET  # SD sources -> data/raw/sd/ (parcels, rates, areas)
python3 -I pipeline/fetch.py --county sf --only TARGET  # SF sources -> data/raw/sf/ (targets: --help)
python3 -I pipeline/fetch.py --county sb   # SB roll, characteristics, parcels, rates, areas -> data/raw/sb/
python3 -I pipeline/fetch.py --county cc   # CC layer snapshot, rates, areas -> data/raw/cc/
python3 -I pipeline/fetch.py --county son  # Sonoma parcels, ZIPs, rates -> data/raw/son/
python3 -I pipeline/fetch.py --county sj   # SJ parcels, 2021-22 history, rates, areas -> data/raw/sj/
                                           # (each takes --only TARGET for one source)

python3 -I pipeline/build.py --county ID   # one stage -> data/build/<id>/ (la, sd, sb, sf, cc, son, sj)
python3 -I pipeline/build.py --merge       # meta, blocks, search -> site/data/; manifest -> data/build/build.json
pipeline/tiles.sh                          # every region -> site/data/cells.pmtiles, site/data/parcels/*.pmtiles
python3 -I pipeline/census.py --county ID  # that county's tracts -> data/build/<id>/tracts.geojson
python3 -I pipeline/counties/ID/validate.py  # that county's figures -> data/build/<id>/validation.json (needs its tracts)
python3 -I pipeline/fairness.py            # site/data/{tracts.geojson, tracts.meta.json, fairness.json}
python3 -I tools/check_build.py site/data "$(cat DATA_VERSION)"
```

Each county's `validate.py` exits 1 when the county misses a target. Its deciles set the county's
scales in `site/content/regions.json` (sources cited in `site/content/README.md`), and
`method.html` quotes its figures, so rerun it after every stage or census run of that county.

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
- LA County Assessor Portal, land reason codes of houses with a base year since 2024 (`pipeline/fetch.py --county la --only reasons`)
- LA County Auditor-Controller tax rates by tax rate area, FY 2026-27
- American Community Survey 2020–24 (U.S. Census Bureau)
- Fire perimeters: CAL FIRE FRAP, California Fire Perimeters (Eaton and Palisades, 2025), by IRWIN incident id (`pipeline/fetch.py --county la --only fires`)
- Damage inspections: CAL FIRE DINS, Eaton and Palisades 2025 (`pipeline/fetch.py --county la --only dins`, `tools/check_fire.py`)
- San Diego County: parcels, assessed values, recorded document dates, land use, tax rate areas, cities and community plan areas derived from SanGIS data (SanGIS PARCELS_ALL, hosted by SANDAG; SanGIS GIS Data End User Use Agreement); tax rates and the 1% levy split from the San Diego County Auditor and Controller, Tax Rate Book FY 2025-26; inflation factors from the State Board of Equalization
- San Francisco: Assessor-Recorder secured roll 2026-27; DataSF historical secured rolls 2007-2025, parcels, addresses and Analysis Neighborhoods; Board of Supervisors Resolution No. 524-26 and Ordinance No. 217-19; Controller, Six-Month Budget Status Report FY 2025-26 (excess ERAF)
- San Bernardino County: Assessor 2026 annual secured roll and property characteristics; county GIS Parcels with Property Addresses, and Cities and Communities; Auditor-Controller/Treasurer/Tax Collector rates by tax rate area and 1% levy split, FY 2025-26
- Contra Costa County: Assessor public parcel layer (snapshot of December 4, 2026; base years estimated from deeds and values, `counties/cc/deeds.py`, `base_year.py`); Auditor-Controller Detail of Tax Rates FY 2024-25 (with two bonds ended and two November 2024 school bonds added at their ballot estimates) and Where Your Taxes Go; county city limits and Census designated places
- Sonoma County: County of Sonoma public parcel layer (November 2026 update), licensed CC BY-SA 3.0 US (https://creativecommons.org/licenses/by-sa/3.0/us/legalcode); the Sonoma data this repo publishes derive from it and are offered under the same license. Base years estimated from recorded sale prices back to 1988 (fit, sale, floor, and five reset signs; `counties/son/base_year.py`): 57% of houses match a sale's trended price exactly, 18% keep their last sale's year without a match, about 5% show no year, and 20% read "1988 or earlier"; rates and levy split from the Auditor-Controller-Treasurer-Tax Collector, FY 2026-27
- San Joaquin County: county parcel layer (Assessor values, Public Works GIS) and 2021-22 copies of it (base years read back from round values, `counties/sj/base_year.py`); Auditor-Controller Multi-Year Tax Rates 2026; city limits and Census designated places
- Inflation factors for San Diego, San Francisco, Contra Costa, Sonoma and San Joaquin counties (LA and San Bernardino read base years off their rolls): State Board of Equalization, Letter to Assessors No. 2026/002 (`pipeline/boe.py`)
- Basemap: OpenFreeMap, © OpenMapTiles, © OpenStreetMap contributors
- Hillshade: Terrain Tiles (Mapzen, AWS Open Data)
