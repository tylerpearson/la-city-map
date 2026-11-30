# Same Street, Different Bill

Prop 13 property tax in LA, house by house. Prototype covers Eagle Rock (ZIP 90041).

## Build the data

```bash
python3 -I pipeline/fetch.py 90041 data/raw/90041
python3 -I pipeline/build.py data/raw/90041 site/data
```

`pipeline/config.py` holds the roll year, tax rates by tax rate area, and comp settings.

## Run the site

```bash
python3 tools/serve.py
```

Then open http://localhost:5174. `site/` is fully static and can be deployed as-is.

## Sources

- LA County Assessor Parcel Data Roll 2026 and parcel boundaries (County of Los Angeles eGIS)
- LA County Auditor-Controller tax rates by tax rate area, FY 2026-27
- Basemap: OpenFreeMap, © OpenStreetMap contributors
