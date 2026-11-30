# Basemap style

`basemap.json` is a MapLibre style derived from OpenFreeMap's
[Positron](https://tiles.openfreemap.org/styles/positron). The vector source,
sprite, glyphs and OSM/OpenMapTiles attribution are unchanged.

## What changed from Positron

- **Land** `#f7f4ee`. **Water** `#cdd5d8`, waterways `#c3ccd0`. Parks, wood and
  residential landuse are within a few percent of land, so they barely show.
- **Buildings** `#efebe3` with a `#e5e0d6` outline, from z15 only.
- **Roads** are white gaps on the cream. Major roads have a `#ece7dd` edge,
  freeways a slightly stronger `#e2dccf`. Rail is `#e3dfd6`.
- **Hillshade** from the keyless AWS Terrain Tiles (Terrarium encoding,
  `elevation-tiles-prod`), neutral gray, exaggeration 0.28 at z10 down to 0.1
  at z17. It sits right above the landcover fills.
- **Removed**: road shields, airport and POI icons, place dots, path labels,
  ice/glacier fills, and hamlet/locality labels.
- **Labels**: suburbs (Eagle Rock, Highland Park) in tracked uppercase
  Noto Sans Bold, `#57534c`. Neighbourhoods and quarters (Glassell Park) in
  tracked uppercase Noto Sans Regular, `#8a857c`. Both fade a little past z16.
  City/town names fade out between z13 and z15. Major road names from z14,
  minor road names from z15. All halos use the land color.
- No warm-hued features, so the parcel ramp is the only strong color.

Layer order is Positron's, so a data layer added before the first `symbol`
layer still sits under every label.

## Preview

```bash
python3 tools/serve.py 5177
```

Then open `http://localhost:5177/style/preview.html#16/34.1393/-118.2114`
(hash is `zoom/lat/lng`).
