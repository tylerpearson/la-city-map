# LA open data: sources and story ideas

Research for visual stories built on Los Angeles open data, none of them about Prop 13 or property tax. Checked live on 2026-11-29.

**How links were checked**
- **[✓]** opened and loaded, or answered a live API query (row counts and date ranges below come from those queries).
- **[S]** seen in search results only.
- **[✗]** could not confirm.

Some sites block scripted fetches: fire.ca.gov, osfm.fire.ca.gov, streets.lacity.gov, maps.conservation.ca.gov and latimes.com return 403, and cde.ca.gov serves a bot check. lahsa.org had an expired TLS certificate. A pipeline will need the ArcGIS REST or data.gov mirrors noted below.

---

## Part 1. Data sources

### Portals

| Portal | What it is | API | License | Notes |
|---|---|---|---|---|
| **data.lacity.org** [✓] | Socrata, 361 datasets | SODA: `https://data.lacity.org/resource/{id}.json` with SoQL; catalog at `api.us.socrata.com/api/catalog/v1?domains=data.lacity.org` | Per dataset. Of the first 200: 139 CC0, 9 CC-BY-4.0, 8 public domain, 43 none | Every newer LADBS "(N)", LAHD and NIBRS dataset has **no license set**. Many catalog hits are saved filters on a parent dataset, and some are frozen. |
| **geohub.lacity.org** [✓] | ArcGIS Hub, City | FeatureServer REST (geojson/pbf); search at `/api/search/v1/collections/all/items?q=` | Planning layers use a custom "as-is" agreement, not CC | Many `maps.lacity.org/lahub` layers were last touched 2018–2020. Check edit dates. |
| **data.lacounty.gov** and **egis-lacounty.hub.arcgis.com** [✓] | Both are now ArcGIS Hub on one org (`RmCCgQtiZLDCtblq`). data.lacounty.gov is no longer Socrata | FeatureServer REST (maxRecordCount about 2000), Hub CSV/FGDB downloads | Generic "informational, as-is" disclaimer, no named license | The sites need JS. Use the item API `arcgis.com/sharing/rest/content/items/<id>?f=json`. |
| **data.ca.gov** / **catalog.data.gov** [✓ via data.gov] | State datasets: CalEnviroScreen, CGS hazards, CAL FIRE | CKAN | Mostly CC-BY or public domain | `lab.data.ca.gov` failed DNS. Use the data.gov mirrors. |

### Sources by topic

**Buildings and land**

- **LADBS building permits** [✓]
  - **Datasets:** 2020–present `pi9x-tg5x` (426k rows), 2010–19 `dyxf-7hc4` (533k), pre-2010 `e67z-kt2n` (640k). Matching "Submitted" sets (`gwh9-jnip`), plus electrical and mechanical permits.
  - **Cadence and grain:** weekly, automated. Address and lat/lon.
  - **Fields:** `apn`, `zone`, `cd`, `ct` (tract), `valuation`, `du_changed`, `adu_changed`, `junior_adu`, `ev`, `solar`.
  - **Gotchas:**
    - The old 2015–present views (`6q2s-9pnn`, `xnhu-aczu`) are filters frozen since May 2023.
    - The (N) datasets carry no license.
- **LADBS inspections and certificates** [✓]
  - Inspections `9w5z-rg2h` (11.9M rows). Certificates of occupancy `3f9m-afei` (71k, CC0, with book/page/parcel).
  - Code enforcement cases: open `u82d-eh7z` (29k), closed `rken-a55j` (830k). These have **no coordinates** (address and parcel id only), so join on address.
- **Zoning** [✓]
  - **Layer:** GeoHub `services5.arcgis.com/7nsPwEMP38bSkCjy/arcgis/rest/services/Zoning/FeatureServer/15`. **The layer id is 15, not 0.** 58,860 polygons with `Zoning` and `CATEGORY`, edited Nov 2026.
  - **Stale copies:** data.lacity.org `jjxn-vhan` and `rryw-49uv` date from 2021.
  - **ZIMAS** (zimas.lacity.org) is a viewer only, with no bulk export.
- **Historic resources**
  - **HCMs** [✓]: GeoHub `…/Historic_Cultural_Monuments/FeatureServer/4`, 1,347 polygons with number, name and designation date.
  - **HPOZs** [✓]: `upvx-bixm` (2021) and on GeoHub.
  - **SurveyLA / HistoricPlacesLA** (historicplacesla.lacity.org, Arches) [✓ loads]: about 25k resources. A 2015 source mentions a CSV/SHP export in the map's Tools menu. **No bulk download or API confirmed** [✗].
- **County building outlines** [✓]
  - Versions for 2014, 2017 and 2020 (`…/Countywide_Building_Outlines_(2020)/FeatureServer`): 3M+ polygons with `HEIGHT`, `ELEV` and `AREA`.
  - The 2023 version is for LARIAC members only.
  - No public bulk LiDAR or imagery was found [✗].
- **County address points (CAMS)** [✓]: `eGIS_Addressing_ADDRESS_POINTSv2`, with AIN, parsed address and unit. Updated 2026-11-23.
- **EBEWE building energy and water benchmarking** [✓]
  - `9yda-i4ya`: 96k rows, program years 2016–2025, by APN, with EUI, GHG and **water use**. Updated daily.
  - Covers buildings over 20k sq ft only.

**Housing**

- **LAHD eviction notices** [✓]
  - `2u8b-eyuu`: 333k rows. Received dates run 2023-01-17 to 2026-10-25. Quarterly, manual updates.
  - **Gotchas:**
    - APN and address only, **no coordinates**.
    - These are notices filed with LAHD under the 2023 just-cause rules, **not court filings**: 329k are "At-Fault" and 3.6k "No-Fault".
    - `notice_date` has junk values (2002, future dates).
- **LAHD tenant buyouts** [✓]: `ci3m-f23k`, 8.9k rows for 2017–Sep 2026, with `compensation_amount`.
- **Other LAHD datasets** [✓]: violations `cr8f-uc4j` (94k), investigation and enforcement `eagk-wq48` (123k), foreclosures 2025 and 2026, affordable housing projects `mymu-zi3s`.
- **RSO property list** [✗]: **no bulk dataset**. housing2.lacity.org/rso looks up one APN at a time, and GeoHub has only "RSO Service Areas". The usual proxy is the assessor roll: multifamily, 2+ units, built before Oct 1978. That isn't exact (exemptions, condos).
- **Eviction court filings:** not open data. The Anti-Eviction Mapping Project publishes ZIP-level filings for 2018–2025 [✓ antievictionmap.com/la-evictions].
- **LAHSA homeless count**
  - lahsa.org was **unreachable** (expired certificate) [✗].
  - Economic Roundtable's data library [✓ economicrt.org/publication/los-angeles-county-homeless-count-data-library/]: counts for 2007–2025 (no 2021), street counts by tract, mostly XLSX. Shapefiles only for 2020 and 2022.
  - Tract vintages change (2000 tracts before 2016, 2010 after).
  - Excludes Glendale, Pasadena and Long Beach.
  - The 2026 count was released 2026-07-24; no tract download confirmed [✗].
- **Measure ULA transactions** [✓]: `jqan-regh`, one row per sale with zip, council district, use, value bracket and revenue. No address. Updated 2026-06.

**Public safety**

- **LAPD crime**
  - **Legacy:** Crime Data 2020–2024 `2nrs-mtv8` [✓] is **frozen**: the legacy UCR system was retired and the last date is 2024-12-30. 2010–19 is `63jg-8b9z`.
  - **Replacement:** **NIBRS Offenses** `k7nn-b2ep` [✓].
    - 525k rows, biweekly, manual updates, no license. Latest date 2026-11-14.
    - Hundred-block lat/lon, with homeless, gang, hate and domestic-violence flags.
  - **Gotchas:**
    - NIBRS counts every offense in an incident, so it **can't be stitched to the UCR series** for trends.
    - Junk dates (back to 1800).
    - 2,240 legacy rows at (0,0).
  - Victims `gqf2-vm2j` has no location.
- **LAPD arrests** [✓]: `amvf-fr72` (through 2025-04-30) is frozen, and the NIBRS arrest set is "in development". **No current arrest data.**
- **LAPD calls for service** [✓]: `xjgu-z4ju`, 4.34M rows for 2024–2026-11-21, weekly. **No coordinates**, only area and reporting district.
- **LASD crime** [✓ lasd.org/transparency/part1and2crimedata/]
  - **Files:** CSV for the last 30 days (daily), year-to-date (monthly), and one file per year for 2005–2025 (50–100 MB each).
  - **Fields:** lat/lon truncated to 3 decimals, address rounded to the hundred block.
  - **Gotchas:**
    - Covers unincorporated areas and contract cities only.
    - Preliminary, so it won't match UCR.
    - Served over http only from `shq.lasdnews.net`.
  - Calls for service: not published [✗].
- **RIPA stop data** [✓]: LASD files on the county hub, statewide at openjustice.doj.ca.gov (LA in quarterly files).
- **LAFD response times** [✓]
  - Raw `n44u-wxe4`: 8.57M unit-dispatch rows, CC0, last updated 2026-02-10.
    - **No location and no date column.** Only time-of-day stamps and the first-in fire station district; the year sits inside `randomized_incident_number`.
    - Coverage years unconfirmed.
  - Citywide monthly summary `kcsj-s69p` (2016–).
  - FireStatLA not opened [✗].
- **Traffic collisions**
  - City `d5tf-ez2w` [✓]: 622k rows, CC0, but **stale since 2025-03-08**, the same records-system cutover.
  - **TIMS / SWITRS** [✓ tims.berkeley.edu]: free registration. 2024 final and 2025–26 provisional added Sep 2026.
  - **Vision Zero High Injury Network:** 2024 and 2025 HIN score datasets on data.gov [S].

**City services**

- **MyLA311** [✓]
  - **Legacy schema, 2015–2025:** yearly sets, e.g. 2024 `b7dx-7gc3` with 1.44M rows. 2025 `h73f-gn57` stops at 2025-11-03.
  - **New "MyLA311 Cases" schema:** Mar–Dec 2025 `73a2-6ar5`; 2026 `2cy6-i7zn` (2.16M rows, through today).
  - **Common to both:** CC0, daily, lat/lon, council district, neighborhood council.
  - **Gotchas:**
    - 2025 overlaps across both schemas, so deduplicate.
    - The new schema renames request types and adds "Information-Only" calls (504k in 2026).
    - "Closed" means closed in the system, not necessarily fixed.
  - **2024 mix:** bulky items 675k, graffiti 317k, metal/appliances 119k, illegal dumping 114k, encampments 86k.
- **Parking citations** [✓]
  - `4f5p-udkv`: **26.2M rows**, CC0, daily. Fields include location, violation, fine, make, plate state and VIN.
  - **Gotchas:**
    - The docs say lat/lon are Web Mercator, but the `loc_lat` and `loc_long` columns actually hold WGS84 degrees.
    - 63k rows are null or out of range.
    - Some issue years are junk (1950, 2034).
    - The archive `wjz9-h9np` (17M rows, to Sep 2023) uses **State Plane Zone 5 feet**.
    - **Never publish plates or VINs.**
- **Bikeways** [✓]: LADOT `services1.arcgis.com/tp9wqSVX1AitKgjd/.../LA_City_Bikeways/FeatureServer/0`, 7,393 segments with class, **install date** and retired fields.
- **Walk and bike counts** [✓]: 2019, 2021, 2023 and 2025 (`hiwe-xzrt`).
- **Street trees** [✓]
  - StreetsLA "Street Trees Master – Public View" `services1.arcgis.com/PTh9WC0Sf2WS7AAq/.../FeatureServer/0`: **884k points** with species, DBH, height and parcel, edited Nov 2026.
  - Superseded: the older GeoHub "Trees (BSS)" layer (636k, 2020) and Socrata `vt5t-mscf` (1990s).
- **Pavement and sidewalks**
  - **No current numeric segment-level PCI was confirmed** [✗]. "PCI Jan 2022" has status only, and "Pavement_Condition_Score" has 1,011 hotspot polygons.
  - Sidewalk layers are 2020-era.
- **Fire hydrants** [✓]: `maps.lacity.org/lahub/rest/services/Fire_Department/MapServer/0`, 60k points.
- **Businesses** [✓]: Active Businesses `6rrh-rzua` (634k rows, weekly) and All Businesses `r4uk-afju`, which includes closed ones and start/end dates.
- **Campaign finance** [✓]: contributions `m6g2-gc6c` (430k rows), expenditures `5mrt-4zhe`, statements `br3a-db9a`. Daily.
- **City payroll:** not in the Socrata catalog. It may be on controllerdata.lacity.org [✗].
- **Film permits:** **no City open dataset** [✗]. The only one is a stale Port of LA set from 2014 (`geed-7eey`). FilmLA publishes summary reports only. West Hollywood publishes its own [S].
- **LADWP use:** **no zip-level water or power consumption found** [✗]. Only stale aggregates (`r95y-gwez` outages 2018, `qyvz-diiw` supply 2019). EBEWE covers building-level water. The UCLA Energy Atlas is restricted.

**Transit**

- **Metro GTFS** [✓]
  - Bus: `gitlab.com/LACMTA/gtfs_bus`, updated at service changes (last 2026-10-11).
  - Rail: `gitlab.com/LACMTA/gtfs_rail`, roughly nightly.
  - No license stated.
- **Metro realtime** [✓ loads, ✗ endpoint]: `api.metro.net` advertises GTFS-rt vehicle positions every minute, but no working path was found and key rules are unknown.
  - Caltrans' California Transit Speed Maps are built from GTFS-rt [S]. LA coverage unconfirmed.
- **Metro ridership** [✓ opa.metro.net/MetroRidership/]: by line and month from 2009, posted about 15 days after month end. No stop-level data or clean download, so it's scrape-only.
- **Metro Bike Share** [✓ bikeshare.metro.net/about/data/]: quarterly trip CSVs for 2016 Q3 – 2026 Q3, with station lat/lon, plus a GBFS feed. Trips under a minute are removed.

**Environment and hazards**

- **CalEnviroScreen 5.0** [✓]: **final July 1, 2026**, superseding 4.0.
  - Tract grain. Adds diabetes and small air-toxic sites.
  - Sources: catalog.data.gov/dataset/calenviroscreen-5-0-8e575, data.ca.gov/dataset/calenviroscreen-5-0, and FeatureServer `services1.arcgis.com/PCHfdHz4GlDNAhBb/.../calenviroscreen50results_F_070126_gdb/FeatureServer/2`.
  - License not stated.
- **Air quality**
  - **EPA AQS API** [✓]: free key, 10 requests/min, one year per query, data lags 6+ months. Regulatory grade.
  - **AirNow** [✓]: key required, preliminary data, and its docs say not to use it for trends.
  - **OpenAQ v3** [✓]: key required, licensed per upstream source, attribution required.
  - **PurpleAir** [✓ pricing]: paid points (1M free, then about $10 per 1M). Redistribution is restricted ("Powered by PurpleAir"); the ToS page did not render [✗].
  - **SCAQMD** [✓] historical downloads from 1980.
- **Earthquakes**
  - **USGS ComCat** [✓] `earthquake.usgs.gov/fdsnws/event/1/`: no key, CSV/GeoJSON, 20k events per query.
  - **SCEDC FDSN** [✓], plus the Hauksson–Yang–Shearer relocated catalog for 1981–2025 [✓].
  - **USGS Quaternary faults:** public domain, KMZ or GIS zip [S; site timed out].
- **CGS Earthquake Zones of Required Investigation** (Alquist-Priolo, liquefaction, landslide) [S]: SHP/GeoJSON, CC-BY, on data.ca.gov, updated about Dec 2025. **"Unevaluated" does not mean safe.** The viewer at conservation.ca.gov loads [✓].
- **Soft-story and non-ductile concrete retrofit lists:** LADBS publishes these as orders and lists, not a clean dataset [✗]. The LA Times compiled about 6,000 unretrofitted buildings in 2023 [S].
- **CAL FIRE Fire Hazard Severity Zones** [S]
  - The 2025 recommended LRA maps for LA County were issued 2025-03-24, with local adoption by ordinance.
  - County REST layer: `arcgis.gis.lacounty.gov/arcgis/rest/services/LACounty_Dynamic/Hazards/MapServer/18`.
  - Effective dates unconfirmed.
- **FRAP fire perimeters** [S]: firep25_1 covers 1878–2025, released Apr 2026, GDB or SQLite on data.ca.gov. Older perimeters are incomplete.
- **DINS damage inspection** [S]: statewide CSV/GeoJSON on data.ca.gov, plus county "DINS 2025 Eaton/Palisades Public View" layers and `2025_Parcels_with_DINS_data`. Damage was judged from outside the structure.
- **Tree canopy**
  - County 2024 canopy [✓] `image.gis.lacounty.gov/image/rest/services/LARIAC7/TREE_CANOPY_2024/ImageServer`: 1 m binary raster (NDVI plus lidar height), urban areas only. Pull it with `exportImage`; there is no file download.
  - A 2006-vs-2024 comparison is also available.
  - **Tree Equity Score** [✓]: block groups, "All Rights Reserved" with no license.
- **Heat**
  - **CalEPA Urban Heat Island Index** [✓]: tract grain, from 2015, never updated.
  - **County heat illness dashboard** (May 2026, by SPA) [✓]: no raw download.
  - Hub layers [✓]: "Excess ER Visits on High Heat Days" and extreme-heat projections.
  - **Heat Watch LA 2021** (CAPA) [✗].

**People and places**

- **Census / ACS** [S]
  - ACS 2020–24 5-year released 2026-01-29; 2025 1-year about 2026-10-29.
  - 2021–25 5-year expected about Dec 2026 – Jan 2027 [✗].
- **LEHD LODES8** [✓]: CA origin–destination files for 2002–2024 on 2020 blocks.
- **Schools**
  - **CDE downloadable files** [✓ index]: enrollment, absenteeism, discipline, graduation, FRPM, directory. Scripted fetches hit a bot check.
  - **CAASPP research files** [✓]: 2014-15 to 2025-26 (no 2019-20), suppressed under 11 students. Filter on Type ID or you'll double count.
  - **LAUSD GIS** [✓] `maps.lacity.org/lahub/rest/services/LAUSD_Schools/MapServer`: school points, campuses, elementary/middle/high **attendance boundaries**.
- **Public Health life expectancy** [✓]: `…/Life_Expectancy/FeatureServer`, by city, council district, City neighborhood and SPA. **No tract level**; unstable estimates are suppressed.
- **Restaurant and market inspections** [✓]
  - Rolling 3-year CSVs (10/2023–9/2026, quarterly): inspections `19b6607ac82c4512b10811870975dbdc` and violations `5eaea9f89b7549ee841da7617d3a9cba`, joined on serial number.
  - Lat/lon comes from the Inventory FeatureServer.
  - Excludes Pasadena, Long Beach and Vernon. Older years drop off.
- **Elections** [✓]: lavote.gov has contest totals (JSON 2013–2026) and SOV PDFs. Precinct results and shapes come from the **UC Berkeley Statewide Database** (precinct → 2020 block conversions).
- **Other county datasets** [✓]: jail population snapshots and releases (monthly), Countywide Statistical Areas, parks, hate crimes 2018–22, Service Planning Areas.

---

## Part 2. Pitches

The existing toolkit: MapLibre + PMTiles, parcel polygons and points at county scale, a block-level "row of houses" view, per-feature receipts, search, a time slider and 3D extrusion. "Reuse" below says how much of that carries over.

### 1. Shade Street

- **Hook:** Every street tree in LA, counted in front of your house. Some blocks have 40 and others have none.
- **Core visual:**
  - A citywide map of the 884k trees as points, colored by species and sized by trunk diameter.
  - Zoom out and it becomes a hex map of trees per 100 feet of curb, with the 2024 canopy raster as a second layer.
  - Opening a block gives the **row of houses with their trees drawn in front**, to scale by height. The receipt reads: species, trunk size, an estimate of shade cast at 3 pm in August, and a "missing tree" marker at each empty parkway wide enough for one.
  - A side chart plots canopy % against CalEnviroScreen 5 percentile by neighborhood.
- **Data and joins:**
  - Street Trees Master joined to parcels on its parcel field (or a nearest-parcel snap).
  - County 2024 canopy raster, summarized per block and tract.
  - CalEnviroScreen 5 and the county "Excess ER visits on high heat days" by tract.
  - Curb length from street centerlines.
- **Why it lands:** Everyone can check their own block. Canopy inequality (Huntington Park under 10%, Los Feliz near 40%) is well known, but only as a tract average. At the tree level it becomes specific: *this* parkway, *this* species, *this* empty spot.
- **Feasibility:** **M.**
  - Clean, current data (edited Nov 2026), about 900k points, well within PMTiles.
  - The raster needs tiling with `exportImage`.
  - The block row is a direct reuse.
- **Risks:**
  - The inventory is street trees only, not yard trees. The canopy raster fills that gap, but say which number is which.
  - The canopy-vs-heat correlation is confounded by income and density.
  - Missing-tree spots are a guess unless the inventory records vacant sites (check).
- **Prior art:**
  - [Tree Equity Score](https://www.treeequityscore.org/), block groups, national.
  - "Los Angeles confronts its shady divide", *National Geographic*, 2021 [S].
  - Nothing at the single-tree level for LA was found.

### 2. Every Ticket

- **Hook:** 26 million parking tickets: which blocks pay, at what hour, and for what.
- **Core visual:**
  - A curb-level heat map with a 24-hour **clock scrubber**. Watch street-sweeping waves roll across the Valley at 8 am and meter enforcement light up downtown at noon.
  - Each block opens a receipt: tickets and dollars per year, the top violation, the busiest hour, and a strip of the 52 weeks.
  - A "top 500 blocks" leaderboard.
  - An "after the meter rate changed" small-multiples chart.
- **Data and joins:** citations `4f5p-udkv` plus archive `wjz9-h9np` (reproject State Plane). Snap to street centerline segments. Street-sweeping routes are on GeoHub if needed.
- **Why it lands:** Everyone in LA has a parking ticket. NBC4's 2016 finding that about 500 blocks wrote about 20% of tickets got wide pickup and hasn't been redone at this scale or interactively.
- **Feasibility:** **M.**
  - Big but simple data. Aggregate to segment × hour × violation offline, so the tiles stay small.
  - Clean up junk years and out-of-range coordinates.
- **Risks:**
  - **Plates and VINs must never leave the pipeline.**
  - Ticket density follows enforcement deployment as much as behavior, so frame it as "where the city tickets," not "where people park badly."
- **Prior art:**
  - [LAist / NBC4 parking-ticket map](https://laist.com/news/parking-ticket-map), 2016 [✓].
  - [Crosstown citation rankings](https://xtown.la/2025/03/24/pacific-palisades-avoids-parking-pain-as-ticketing-in-los-angeles-remains-below-pre-pandemic-levels/), 2025 [S].

### 3. Burned Before

- **Hook:** 150 years of wildfire perimeters laid over today's houses. Some blocks in the new fire zones have burned four times.
- **Core visual:**
  - A time-lapse from 1878 to 2025: each fire perimeter fades in by year over parcels, building up a "times burned" count per parcel.
  - Toggles for the 2025 FHSZ zones (old vs new) and the Eaton/Palisades DINS damage points.
  - Opening a block shows a row of houses with year built against each fire that crossed the lot. For example, "built 1952 · burned 1993, 2025".
  - A chart shows homes built inside past perimeters, by decade.
- **Data and joins:**
  - FRAP perimeters (firep25_1), intersected with parcels.
  - FHSZ 2025 county layer and DINS 2025.
  - Year built from the county building or assessor data the project already holds, with **no tax fields**.
- **Why it lands:**
  - After January 2025 everyone wants to know whether their area has burned before and whether the new map put them in a zone.
  - Fire history in the same places as new rebuild permits is the story.
- **Feasibility:** **M.**
  - Perimeters are small, and the parcel overlay is a one-time geoprocess.
  - The CAL FIRE sites block scripts; use the data.ca.gov mirrors.
- **Risks:**
  - This is a sensitive, recent loss. DINS points are address-level; show damage at block grain, not house by house.
  - Insurance implications.
  - Old perimeters are coarse and incomplete, so "never burned" is not "safe".
  - Treat FHSZ as hazard, not risk.
- **Prior art:**
  - [LA Times damage mapping](https://www.latimes.com/california/story/2025-01-16/mapping-los-angeles-damage-from-the-eaton-and-palisades-fires-altadena-pasadena), 2025 [S].
  - [OSFM FHSZ viewer](https://osfm.fire.ca.gov/FHSZ) [S].
  - Neither looks back across history.

### 4. Backyard Boom

- **Hook:** LA built a city's worth of ADUs in backyards. Watch it happen lot by lot since 2017.
- **Core visual:**
  - A parcel time-lapse lighting up each lot when an ADU or JADU permit is issued.
  - A small-multiples chart of ADUs per 1,000 single-family lots by neighborhood.
  - Opening a block shows the row with a little back-house drawn behind each lot that added one.
  - A second mode: all net new units (`du_changed`), split into big projects vs backyards.
- **Data and joins:** LADBS permits 2010–present with the `adu_changed` and `junior_adu` flags, on APN, joined to parcels; certificates of occupancy for completions; zoning for "where it was allowed."
- **Why it lands:** ADUs are a large share of LA's new housing and are invisible from the street. The Valley-heavy geography (Sun Valley, Reseda, Van Nuys) surprises people.
- **Feasibility:** **S–M.**
  - Clean weekly data with APN and lat/lon.
  - Reuses the parcel layer almost entirely.
- **Risks:**
  - Permitted ≠ built; check certificates of occupancy.
  - The ADU flags may be inconsistent before 2017.
  - Pre-2017 data predates state law changes, so don't compare naively.
- **Prior art:**
  - [Crosstown](https://xtown.la/2025/05/21/adu-los-angeles-housing/), 2025, static [✓].
  - [Accessory Dwellings statewide map](https://accessorydwellings.org/2021/06/10/the-three-facts-of-californias-adu-boom/) [S].

### 5. Shaky Ground

- **Hook:** Which buildings sit on liquefaction zones or fault traces, and how old they are.
- **Core visual:**
  - A 3D extrusion of every building (county outlines with HEIGHT), colored by era. The CGS liquefaction and Alquist-Priolo zones sit as translucent ground layers.
  - A quake replay: a slider through the relocated 1981–2025 catalog, with Northridge 1994 as the set piece.
  - Opening a block gives a row of buildings with construction era against code milestones (1933, 1971, 1994).
- **Data and joins:**
  - Building outlines 2020, CGS zones, ComCat/SCEDC.
  - Year built.
  - LADBS soft-story retrofit permits (filter permit descriptions for "soft story" / Ordinance 183893).
- **Why it lands:** Most Angelenos can't say whether their block is in a liquefaction zone. Seeing it, and the 1994 aftershock swarm, is visceral.
- **Feasibility:** **M–L.** There is no clean list of unretrofitted buildings, so the retrofit layer is inference from permit text.
- **Risks:**
  - It could read as an unsafe-building list, so frame it as zones and eras, not verdicts.
  - "Unevaluated" ≠ safe.
- **Prior art:**
  - [LA Times retrofit lookup](https://www.latimes.com/projects/does-my-building-need-earthquake-retrofit-los-angeles-map/), 2023 [S].
  - [Built:LA](https://cityhubla.github.io/LA_Building_Age/), 2015 [✓].

### 6. Notice to Quit

- **Hook:** Since 2023 every LA eviction notice has to be filed with the city: 333k notices, and which buildings keep sending them.
- **Core visual:**
  - A block-grain map of notices per rental unit, with a timeline.
  - A building leaderboard by ownership-agnostic APN.
  - A buyouts layer showing compensation paid.
  - The receipt is building-level (aggregate only): notices per year, at-fault reasons, buyouts.
- **Data and joins:** LAHD eviction notices and buyouts on APN, joined to parcels; unit counts from the assessor or roll; the RSO approximation.
- **Why it lands:** This dataset is barely used, and AEMP maps court filings by ZIP only. Building-level repeat patterns are new.
- **Feasibility:** **M.** APN joins are easy; the date cleanup and the at-fault/no-fault definitions need care.
- **Risks:**
  - **High privacy risk.** Small buildings could identify a tenant, so suppress buildings under N units and show counts, not addresses, for the smallest.
  - Notices ≠ evictions.
  - Owner names aren't in the data; don't add them without legal review.
- **Prior art:** [Anti-Eviction Mapping Project LA](https://antievictionmap.com/la-evictions) [✓], [SAJE](https://www.saje.net/new-map-reveals-eviction-filing-trends-across-los-angeles-county/) [S].

### 7. The 9 MPH Bus

- **Hook:** How fast your bus is scheduled to go, segment by segment, and how ridership on each line has changed since 2009.
- **Core visual:**
  - Every Metro bus segment colored by scheduled speed. Toggle AM peak vs midday.
  - A line picker opens a ridership sparkline for 2009–2026.
  - A "lines that got slower" slope chart compares GTFS snapshots.
- **Data and joins:**
  - GTFS bus feeds; historic feeds via GitLab history or transitfeeds/Mobility Database archives.
  - Ridership scraped from opa.metro.net.
  - Bus lanes from LADOT if available.
- **Why it lands:** Speed is the variable riders feel. Bus lanes are a live political fight.
- **Feasibility:** **M.**
  - Scheduled speed is easy.
  - Real speed needs GTFS-rt, whose endpoint wasn't confirmed.
- **Risks:**
  - Scheduled ≠ actual.
  - The ridership scrape is fragile.
- **Prior art:**
  - [LA Bus Map](https://black-tea.github.io/documents/TRB2015_LABusMap_Paper.pdf), UCLA 2015 [S].
  - [Caltrans Transit Speed Maps](https://analysis.dds.dot.ca.gov/rt/README.html) [S].

### 8. The 311 Clock

- **Hook:** You reported the couch. How long it stayed on the sidewalk depends on where you live.
- **Core visual:**
  - A hex map of median days to close, by request type: bulky items, graffiti, dumping.
  - Beeswarm of individual requests by neighborhood.
  - A "your block" receipt with requests per year and median wait.
- **Data and joins:** MyLA311 legacy 2015–2025 plus the new Cases schema for 2025–26, deduplicated and with request types mapped across schemas.
- **Why it lands:** Measurable, local service equity.
- **Feasibility:** **M.** The schema change is the main work.
- **Risks:**
  - "Closed" ≠ fixed.
  - Reporting volume follows who uses 311, not need.
  - Encampment requests carry people-related sensitivity; leave them out or treat them with care.
- **Prior art:** [Crosstown illegal dumping](https://xtown.la/2024/10/14/illegal-dumping-in-los-angeles-hits-highest-level-in-three-years/) [S].

### 9. Dangerous Crossings

- **Hook:** The intersections where people walking die, and what changed after the city marked them.
- **Core visual:**
  - The High Injury Network as a line map.
  - Fatal and severe collisions as dots with a year slider.
  - Opening an intersection gives a receipt of collisions over time, with dates of any safety project.
- **Data and joins:** TIMS/SWITRS (registration required), Vision Zero HIN, and LADOT project dates.
- **Feasibility:** **M.** The City dataset is stale, so TIMS is the source.
- **Risks:**
  - Victim privacy at the point level.
  - Before/after attribution is a regression-to-the-mean trap.
- **Prior art:** [Crosstown dangerous intersections](https://xtown.la/2025/10/15/most-dangerous-intersections-in-los-angeles/), 2025 [✓].

### 10. Energy Report Card

- **Hook:** Every big building's energy and water use, graded.
- **Core visual:** 3D outlines extruded by EUI with a percentile color, a receipt showing the building against peers of the same type, and a trend for 2016–2025.
- **Data and joins:** EBEWE on APN, joined to parcels and building outlines.
- **Feasibility:** **S.**
- **Risks:**
  - Self-reported data.
  - Use mix confounds the comparison.
  - Narrower audience.
- **Prior art:** NYC's energy benchmarking map. No LA equivalent was found.

### 11. Grade A City

- **Hook:** 96% of restaurants get an A, so where are the Bs and Cs?
- **Core visual:** A map of the non-A inspections, plus a violation-type explorer.
- **Data:** county inspections and violations joined to the Inventory for coordinates.
- **Feasibility:** **S.** It's a rolling 3-year window, so history is lost.
- **Risks:**
  - It's thin as a story.
  - Small businesses get named.
- **Prior art:** none found beyond hobby maps.

### Not feasible now

- **Film shoots:** no open city permit data.
- **LADWP water by neighborhood:** no open consumption data.
- **LAFD response-time map:** the raw data has no location.
- **Arrest trends:** the arrest data is frozen.

---

## Part 3. Ranking

Story strength and feasibility are each scored 1–5. Rank = product.

| Rank | Idea | Story | Feasibility | Score | Reuse of current toolkit |
|---|---|---|---|---|---|
| 1 | Shade Street | 5 | 4.5 | 22.5 | High (block row, parcels) |
| 2 | Every Ticket | 4.5 | 4.5 | 20.3 | Medium (segments, not parcels) |
| 3 | Burned Before | 4.5 | 4 | 18 | High (parcels, time slider) |
| 4 | Backyard Boom | 4 | 4.5 | 18 | Very high |
| 5 | Shaky Ground | 4.5 | 3.5 | 15.8 | High (3D) |
| 6 | Notice to Quit | 4.5 | 3.5 | 15.8 | High, but privacy limits |
| 7 | The 9 MPH Bus | 4 | 3.5 | 14 | Low |
| 8 | The 311 Clock | 3.5 | 4 | 14 | Medium |
| 9 | Dangerous Crossings | 3.5 | 3.5 | 12.3 | Low |
| 10 | Energy Report Card | 3 | 4 | 12 | Medium (3D) |
| 11 | Grade A City | 2.5 | 4 | 10 | Low |

Burned Before edges out Backyard Boom on story. Backyard Boom is the cheapest build, so it's the fallback if fire feels too raw.

## Top 3 build plans

### 1. Shade Street (about 2–3 weeks)

1. **Fetch.** Page the Street Trees Master FeatureServer (884k points, about 450 pages at 2000). Pull the 2024 canopy raster via `exportImage` in tiles. Get CalEnviroScreen 5 and the county heat-ER tracts.
2. **Clean.** Snap each tree to its parcel and street segment. Compute trees per 100 ft of curb per block face, and canopy % per block and tract. Find vacant planting sites if the inventory flags them.
3. **Tiles.**
   - Trees as points (species and DBH attributes) in PMTiles, z12+.
   - Hexes for low zoom.
   - Canopy raster as a PMTiles raster.
4. **UI.**
   - Reuse the block row: draw trees in front of each house to scale.
   - Receipt shows species and size.
   - Legend modes: trees per block, canopy %, CalEnviroScreen.
5. **Check.** Spot-check 20 blocks against Street View. Verify species names. Write method notes on street trees vs canopy.

### 2. Every Ticket (about 2 weeks)

1. **Fetch.** Socrata bulk CSV export of `4f5p-udkv` (26M rows, a few GB), plus the archive. Reproject the archive from EPSG:2229.
2. **Clean.** Drop rows with bad coordinates or years. **Drop plate, VIN and make at ingest.** Snap to centerline segments. Aggregate by segment × hour of day × weekday × violation × year.
3. **Tiles.** Segment lines carrying hour arrays as attributes, so the clock scrubber restyles client-side without refetching.
4. **UI.**
   - A clock scrubber and year picker.
   - A segment receipt.
   - A top-blocks list wired to search.
5. **Check.** Reconcile citywide totals with LADOT's published annual citation counts. Make sure there's no row-level data in the shipped files.

### 3. Burned Before (about 2–3 weeks)

1. **Fetch.** FRAP firep25_1 from the data.ca.gov mirror, the county FHSZ layer (MapServer 18), DINS 2025 Eaton and Palisades, and year built.
2. **Process.** Clip the perimeters to LA County. Intersect with parcels to get the list of fire-years per parcel. Aggregate DINS to block.
3. **Tiles.**
   - Perimeters with a year attribute for the time-lapse.
   - Parcels with `times_burned` and `last_fire`.
   - FHSZ old and new.
4. **UI.**
   - The time-lapse reuses the existing time slider pattern.
   - Block row with a fire timeline per house.
   - Search by address.
5. **Check.** Run a sensitivity read with someone from an affected area. Add method caveats on perimeter accuracy and hazard vs risk. No house-level damage display.
