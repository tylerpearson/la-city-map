# Full City of LA: plan

Today: Northeast LA, 6 ZIPs, ~50k parcels. Target: the City of Los Angeles, about 806k roll rows
(`TaxRateArea_CITY = 'LOS ANGELES'`), about 790k parcel shapes and 427k single-family houses.
That's roughly 16× the current data.

## What breaks at 16×

| Piece | Now | City, as built today | Problem |
|---|---|---|---|
| Area membership | ZIP list | ZIP list | ZIPs straddle cities, and some roll rows carry the wrong ZIP. That's where the Long Beach-area strays come from. |
| `parcels.pmtiles` | 12 MB | ~200 MB | Over GitHub's 100 MB per-file limit. Every parcel is also drawn at z11. |
| `blocks.json` | 4.7 MB | ~75 MB | Loaded whole on page open |
| `search.json` | 3.4 MB | ~55 MB | Loaded whole on page open |
| Basemap tiles | 4.4 MB | ~30 MB | Fine |
| Built data in git | ~27 MB | ~250 MB per rebuild | Each rebuild adds its full size to the repo history |

## Changes

1. **Area by tax rate area, not ZIP.** `config.AREA` gets a `where` clause, and `fetch.py` pages the
   whole city once (about 800 requests each for the roll and the shapes, roughly 30–60 min),
   with resume. This also removes the stray far-off parcels.
2. **Two map layers by zoom.**
   - Below z14: a grid of about 250 m cells (≈20k cells). Each cell carries the median of each
     map mode, plus counts. It's a small PMTiles layer drawn with the same color modes, so the
     whole city reads at a glance.
   - z14 and up: individual parcels.

   Parcel tiles stop at z15, which still gives sub-metre detail at lot scale and lets the map
   zoom in further on that detail. The tile address field moves to the search index to save
   bytes. Target: parcels under 100 MB, or split into 2–4 regional archives if it isn't.
3. **Blocks and search load on demand.**
   - Blocks: one file per ZIP, `data/blocks/<zip>.json`, fetched when a block opens.
   - Search:
     - Loaded up front: a street list, about 15k names, a few hundred KB.
     - Fetched when needed: per-street files with house number, location and block key,
       loaded once a street is picked.

   `data.js`'s `block(key)` and `search.js` become async.
4. **Built data stays out of `main`.** The pipeline writes `site/data/`, and a script
   force-pushes it to an orphan `site-data` branch. The Pages workflow checks out `main` plus
   `site-data`, so the repo history doesn't grow with each rebuild.
5. **Rail and defaults.**
   - Totals become city-wide; "in view" stays local.
   - Area name: "Los Angeles". The map opens on the whole city, and the featured block stays.
   - Census tracts expand to the city (~1,000 tracts).
6. **Basemap and terrain** cover the city's bounds (about 30 MB).

## Order (riskiest first)

1. Fetch the city roll and shapes (runs in the background while the rest is built).
2. Tiling budget: a low-zoom grid plus z14–15 parcels, then measure.
3. Chunked blocks and search, plus the async data layer.
4. Orphan data branch and the Pages workflow.
5. Rebuild census tracts, basemap and meta, then verify on desktop and phone and deploy.

## Not changing

The comps method, the tax math, the color modes, 3D, receipts and the time-lapse. The
time-lapse colors parcels the same way; at the city view it colors grid cells by their median
year the tax was set.
