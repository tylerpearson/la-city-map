# Shaky Ground: build plan

A standalone plan for a new site, separate from Same Street, Different Bill. Paste this file into
a fresh session as its brief.

## The story

Most Angelenos can't say whether their block sits on a liquefaction zone or a fault trace, or
whether their building was built before the codes that followed LA's big quakes. Shaky Ground
shows every building in LA County in 3D:
- colored by the era it was built in;
- standing on the state's hazard zones;
- with 45 years of earthquakes replayable underneath, and Northridge 1994 as the set piece.

Open a block and its buildings line up in a row against the code milestones.

**Framing rule:** show zones and eras, never verdicts. Saying a building is unsafe is out, and so
is implying that an "unevaluated" area is safe.

## Prior work to reuse

The sibling project `~/projects/la-city-map` (Same Street, Different Bill) already solved most
of the plumbing. Read its `README.md` and `docs/county-architecture.md` first. Copy and adapt;
don't import across repos.

| Need | Reuse from la-city-map |
|---|---|
| Paging a 3M-row ArcGIS FeatureServer into a resumable store | `pipeline/fetch.py` (striped OBJECTID keyset paging, SQLite of zlib JSON, disk guard) |
| County-scale vector tiles under GitHub's limits | `pipeline/tiles.sh` + `pipeline/split_tiles.py` (z10-split regional PMTiles), `site/js/tiles.js` (`regional://` protocol) |
| Low-zoom aggregates | `pipeline/grid.py` (about 250 m cells) |
| Parcel data: year built, use, address, AIN | the `roll` table in `data/raw/county.sqlite` (2.43M rows). Read it from there instead of downloading again. |
| 3D extrusion, camera, hover/pick | `site/js/map.js` (fill-extrusion, `PICKABLE`, stepped grow) |
| Block "row" view, receipts, search | `site/js/block.js`, `search.js`, `pipeline/blocks.py`, `pipeline/search_index.py` |
| Hosting | `tools/publish_data.sh` (orphan `site-data` branch) + `.github/workflows/pages.yml` |

New repo: `~/projects/shaky-ground`. Per the owner's rules, put any branch worktrees in
`~/projects/shaky-ground-wt/<branch>`.

## Data

Every source below needs confirming in the session before you depend on it: open the URL, check
the fields, the license and the row count. [S] means a source was seen but not fully confirmed in
the research.

| Layer | Source | Notes |
|---|---|---|
| Building footprints + height | LA County Building Outlines 2020 (`Countywide_Building_Outlines_(2020)/FeatureServer` on the county ArcGIS hub) | 3M+ polygons with `HEIGHT`, `ELEV`, `AREA`. The 2023 version is for LARIAC members only, so don't use it. |
| Year built, use, units | LA County Assessor roll 2026 (already in la-city-map's store, or the same FeatureServer) | Join footprints to parcels by point-in-polygon (footprint centroid in parcel). A parcel can have several buildings; give them all the parcel's year built, and note this in Method. |
| Liquefaction, landslide, Alquist-Priolo fault zones | CGS Earthquake Zones of Required Investigation, data.ca.gov, CC-BY [S] | Updated about Dec 2025. Areas CGS hasn't evaluated must read as "not evaluated", never as safe. |
| Fault traces | USGS Quaternary Fault and Fold Database, public domain [S] | The site timed out during research; try the GIS zip again. |
| Earthquakes | USGS ComCat FDSN (`earthquake.usgs.gov/fdsnws/event/1/`), no key, 20k events per query | Query by year or month windows in a bbox around the county, M ≥ 2.0 (check the count; drop to 2.5 if too dense). |
| Relocated catalog (better locations) | SCEDC Hauksson–Yang–Shearer 1981–2025 | Prefer it to ComCat for the replay if the format is workable. |
| Retrofit activity (City of LA only) | LADBS permits on data.lacity.org: `pi9x-tg5x` (2020–), `dyxf-7hc4` (2010–19), `e67z-kt2n` (pre-2010) | Filter the work description for soft-story / non-ductile concrete retrofit wording and ordinance numbers. Confirm the numbers: soft-story is believed to be 183893 and non-ductile concrete 183894. Join on `apn`. This only infers that a retrofit was permitted, not that it was completed or required. |

**Not available:** a clean public list of unretrofitted buildings. LADBS publishes orders and
lists, not a dataset. Don't scrape the LA Times' list (copyright). Say plainly in Method that the
site can't tell anyone whether their building needs a retrofit, and link the City's official
lookup.

## Code milestones (verify each against a primary source before publishing)

- **1933:** the Long Beach earthquake. This ended new unreinforced masonry in California
  (Field Act for schools; local codes followed).
- **1971:** the San Fernando (Sylmar) earthquake. Major code changes followed, including
  ductile concrete detailing (about 1976 UBC).
- **1994:** Northridge, M6.7, Jan 17. Steel moment-frame welds were revised, and soft-story
  wood buildings were recognized as a risk.
- **2015:** the City of LA's mandatory soft-story and non-ductile concrete retrofit ordinances.

Era buckets for color: before 1934, 1934–1971, 1972–1994, 1995–2015, 2016+. Validate the ramp
with the dataviz skill's `validate_palette.js --ordinal` against the map surface. Era is
ordinal, so use a single-hue sequential ramp, not categorical colors.

## Pipeline (Python, stdlib + tippecanoe + pmtiles)

1. `fetch_buildings.py`: page the 2020 outlines into `data/raw/buildings.sqlite`, the same
   pattern as la-city-map's `fetch.py`. Keep only footprints inside the county; round geometry
   to 6 decimals.
2. `join.py`: footprint centroid → parcel (from la-city-map's store) → `yb`, `use`, `units`,
   `addr`.
   - Hazard flags per footprint: `liq`, `slide`, `ap` (in an Alquist-Priolo zone), plus
     `noeval` where CGS hasn't evaluated.
   - `retro` (a soft-story/NDC retrofit permit, City of LA only).
   - Output `data/build/buildings.ndjson` with opaque integer ids. Never put AIN in tiles or
     URLs.
3. `quakes.py`: catalog → `site/data/quakes.json`, a columnar typed layout (time, lon, lat,
   depth, mag), sorted by time. If it's over about 10 MB, split it by decade.
4. `zones.py`: CGS zones and faults → simplified GeoJSON or PMTiles layers.
5. `grid.py`: cells with building counts by era and the share in each hazard zone, for zooms
   below 14.
6. `blocks.py` / `search_index.py`: per-ZIP block files, here buildings on one side of a
   hundred-block, and sharded address search, as in la-city-map.
7. `tiles.sh`: building tiles z14–16 split by z10, cells z8–13, zones z8–16. Every archive must
   be under 90 MB and the whole site under 1 GB.

## Site

- **Map:** basemap and terrain as in la-city-map (OpenFreeMap + AWS terrarium).
  - Buildings are a fill-extrusion with height = `HEIGHT`, colored by era.
  - Hazard zones are translucent ground fills, with a toggle per zone type.
  - Fault traces are thin dark lines.
- **Quake replay:** a time slider from 1981 to 2025 under the map, with a play button.
  - Each quake is a circle sized by magnitude that fades over a few seconds.
  - A "Northridge" chip jumps to Jan 17, 1994 and plays the aftershock swarm at a slower
    speed.
  - Draw from a typed array into one GeoJSON source per frame. Throttle redraws; don't add a
    layer per quake.
- **Block panel:** the row of buildings in address order. Each bar is the building height,
  colored by era, with the era milestones as vertical rules on a "year built" axis.
  - Receipts: oldest vs newest building on the block, with year built, zone flags and the
    retrofit permit if any.
- **Search:** any address, giving the block panel, or a single-building card when the address
  has no block.
- **Rail:**
  - a headline (share of the county's buildings older than 1972 that sit in a liquefaction
    zone);
  - buildings by era;
  - zones by city;
  - the history of the four milestones.
- **Method page:** every source, the joins, what "not evaluated" means, why year built is
  per parcel, and why retrofit permits are only an inference.
- Follow the owner's CLAUDE.md design rules: no taglines or helper text, and fix the layout
  instead.

## Milestones and what "done" looks like

1. **Data spike (1–2 days):**
   - all five sources fetched and checked;
   - a small notebook-free script prints row counts, field lists and one joined sample for
     Eagle Rock;
   - stop and report if building outlines or CGS zones aren't usable.
2. **Pipeline (3–4 days):** a full county build; tiles under the size limits; a bbox dev mode
   (`--limit-bbox=W,S,E,N`) for quick runs.
3. **Map + replay (3–4 days):** 3D buildings by era, zone layers, fault lines, and the quake
   slider with the Northridge chip, smooth on a laptop.
4. **Block panel, search, rail, Method (3–4 days).**
5. **Check:** desktop and phone (390 px, no horizontal scroll), keyboard and screen-reader
   labels, then a design review and an adversarial accuracy review of every number and
   claim.
6. **Deploy:** a public GitHub repo with Pages from Actions, data on an orphan branch, as in
   la-city-map. Ask the owner before making anything public.

## Risks

- **Reading as a list of unsafe buildings.** Mitigate with zone-and-era framing, no "unsafe"
  wording, and the official City lookup linked for retrofit status.
- **"Not evaluated" read as safe.** Give it its own hatch pattern and legend entry.
- **Building-to-parcel joins.** Multi-building parcels, condos and footprints that cross parcel
  lines. Report the match rate in Method.
- **Size.** 3M footprints with height may push the tiles past 1 GB. Drop tiny footprints
  (under 20 m²) below z15, or start z14 tiles at a lower detail.
- **Catalog density.** Hundreds of thousands of small quakes. Set the magnitude floor by what
  reads well, not by completeness.
