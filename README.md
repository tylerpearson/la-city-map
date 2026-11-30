# Same Street, Different Bill

Prop 13 property tax in Northeast LA, house by house.

## Build the data

```bash
for z in 90041 90042 90065 90039 90032 90031; do python3 -I pipeline/fetch.py $z data/raw/$z; done
python3 -I pipeline/build.py      # blocks, search, meta; data/build/parcels.geojson
pipeline/tiles.sh                 # site/data/parcels.pmtiles
python3 -I pipeline/census.py     # site/data/tracts.geojson
python3 -I pipeline/basemap.py    # basemap and terrain tiles, label glyphs
```

`pipeline/config.py` holds the area, roll year, tax rates by tax rate area, and comp settings.
`pipeline/basemap.py` needs `pmtiles` and `tile-join` (tippecanoe) on the path.

## Run the site

```bash
python3 tools/serve.py
```

Then open http://localhost:5174. `site/` is fully static and serves its own basemap, so it can
be deployed as-is to any static host. Range requests are used when the host supports them.

## Publish as a claude.ai artifact

```bash
python3 -I tools/package_artifact.py
```

This writes `dist/artifact/`: `index.html` without its document wrapper, stylesheets inlined, and
tile archives and glyphs packed as base64 text. `dist/artifact/files.json` lists the files to
publish alongside the page.

## Sources

- LA County Assessor Parcel Data Roll 2026 and parcel boundaries (County of Los Angeles eGIS)
- LA County Auditor-Controller tax rates by tax rate area, FY 2026-27
- American Community Survey 2020–24 (U.S. Census Bureau)
- Basemap: OpenFreeMap, © OpenMapTiles, © OpenStreetMap contributors
- Hillshade: Terrain Tiles (Mapzen, AWS Open Data)
