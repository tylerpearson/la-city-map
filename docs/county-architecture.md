# Multi-region build: data contract

The site covers seven California counties on one map: LA (about 2.43M parcels on the roll), San
Diego (about 1.09M on the parcel layer), San Bernardino, San Francisco (City and County), Contra
Costa, Sonoma and San Joaquin. This file is the contract between the county adapters
(`pipeline/counties/<id>/`), the shared pipeline (`pipeline/`), the site (`site/`) and hosting.
Field names here are exact. `DATA_VERSION` 6 is the first multi-region contract.

## Regions

`pipeline/config.py` `REGIONS = ("la", "sd", "sb", "sf", "cc", "son", "sj")` is the build order
and the site's order (`meta.regions`, the region switch, `site/content/regions.json`): Southern
California from the default region, LA, then San Diego and San Bernardino; then the Bay Area from
San Francisco out (Contra Costa, Sonoma); then the Central Valley (San Joaquin). A region's id is
written as `rg` on its parcel tile props, cell props, block objects and tract features, and as an
index into `search/index.json`'s `regions` on each search entry. Block house records carry none: a
house record's region is its block's.

County boxes overlap (San Bernardino's holds Chino Hills' LA neighbors, Contra Costa's part of San
Francisco), so nothing is placed in a region by its point: a block or address takes its region
from its data. Boxes serve only `followRegion`, which picks the region the camera has moved into.

**Feature ids.** `counties.ID_BASE` is the one table of id ranges: la 0, sf 100M, sd 300M, sb 400M,
son 600M, sj 700M, cc 800M. A county's ids are `ID_BASE[id] + 1 …`, its config reads its base from
the table, and a stage with `counties.ID_SPAN` (100M) parcels or more stops, so ranges never
overlap (tests/test_counties.py checks each county's 2026 count; the merge checks the real ids).

No shared module reads a county's raw fields or constants, and none contains a region test. County
facts reach the shared code in two ways: per record (`RollRecord`) and per region (`CountyConfig`).

## County adapters (`pipeline/counties/`)

- `counties/base.py` defines the interface: `CensusSource`, `CountyConfig`, `RollRecord`,
  `AreaIndex`, `CountyInputs` and `County`.
- `counties/__init__.py`: `REGISTRY` and `get(id)`, which imports `counties.<id>.adapter` only when
  asked for it and returns its `COUNTY`. One county's half-built adapter can't break another's
  build.
- A county package holds `config.py` (its `CountyConfig` as `COUNTY`, plus its sources),
  `adapter.py` (`COUNTY`: fetch targets, `fetch(only, workers)`, `open(store)`), and whatever it
  needs to read its sources.
- Every download goes through `pipeline/net.py` (GET or form POST, with retry; a county may ask
  for more tries or longer waits) and, for ArcGIS services, `pipeline/arcgis.py` (error bodies,
  `exceededTransferLimit`, counts, statistics, raw answers for an archive). Contra Costa, San
  Joaquin and Sonoma each still page their own layer archive (`snapshot.py`) on top of these;
  folding them into one is `docs/improve/012-shared-arcgis-snapshot.md`.

**`CountyConfig`** (one per region; see `base.py` for the field comments):

| Field | LA | SD | SB | SF | CC | SON | SJ |
|---|---|---|---|---|---|---|---|
| `id` | `la` | `sd` | `sb` | `sf` | `cc` | `son` | `sj` |
| `name` | LA County | San Diego County | San Bernardino County | San Francisco | Contra Costa County | Sonoma County | San Joaquin County |
| `roll_year` | 2026 | 2026 | 2026 | 2026 | 2026 | 2026 | 2026 |
| `fiscal_year` | 2026-27 | 2026-27 | 2025-26 (its rates) | 2026-27 | 2026-27 | 2026-27 | 2026-27 |
| `recent_sale_from` | 2024 | 2024 | 2024 | 2024 | 2024 | 2024 | 2024 |
| `pre_year` (long-held: `by < pre_year`) | 1990 | 2001 | 1990 | 2008 | 1990 | 1990 | 2009 |
| `year_floor` (`by == year_floor` reads "or earlier") | 1975 | 2000 | 1975 | 2007 | 1975 | 1988 | 2008 |
| `base_year_estimated` | false | true | false | true | true | true | true |
| `latitude` (comps x-scale) | 34.1 | 32.9 | 34.1 | 37.76 | 37.92 | 38.45 | 37.95 |
| `id_base` (`counties.ID_BASE`) | 0 | 300M | 400M | 100M | 800M | 600M | 700M |
| `buckets` (`billByYear`, contiguous 0–9999) | ≤1975 … 2020s | ≤2000 … 2022+ | ≤1975 … 2020s | ≤2007 … 2023+ | ≤1975 … 2020s | ≤1988 … 2020s | ≤2008 … 2024+ |
| `non_market_share` | 0.4 | 0.4 | 0.15 | 0.25 | 0.25 | 0.4 | 0.4 |
| `non_market_hox_share` (default 0: off) | 0.6 | 0.6 | 0 | 0 | 0 | 0.6 | 0 |
| `census` (06 / county) | 037 | 073 | 071 | 075 | 013 | 097 | 077 |
| `min_parcels` (a full stage with fewer drawn parcels stops) | 2,000,000 | 700,000 | 780,000 | 140,000 | 350,000 | 170,000 | 230,000 |
| `pid_shape` (the deploy gate's parcel number) | 1234-567-890 | 123-456-78-90 | 0123-456-78(-0-000) | block-lot | 123-456-789 | 123-456-789 | 123-456-78 |

**`RollRecord`**: one per roll row, in a deterministic order, as raw facts. `pid` is the roll's
parcel id (AIN, SF parcel number). It never reaches an output. Base years follow the roll-year
convention (`boe.base_year_of`: July to December counts toward the next year) and are None when
unknown, never 0. The shared rules (`parcels.py`) read only these fields:

- exemption state (`ex`, `parcels.exempt_state`): `true` (exempt) when `not taxable`, or
  `net_taxable <= 0` with `land + imp > 0` and either `re_exempt` or no `hox` (a value the
  homeowner's exemption alone takes is a placeholder, not an exemption); else `"may"` (may be exempt) when `exempt_unknown` or
  `rate <= 0`; else none. `re_exempt` is a fact only and decides nothing;
- comparable house: `house_use and sqft > 400 and imp > 0`, no exemption state,
  `(units or 1) <= 1`, and not burned;
- kind: comparable house `h`, else `res_income` → `a`, `ci` → `c`, else `o`;
- tax: `round(net_taxable × rate)`; null, with `tv`, when may be exempt;
- shown year (`by`, `parcels.shown_year`): `imp_base_year` when later than `base_year`,
  `imp >= land` and `yb` or `eff_yb` within `REBUILD_YEARS` (2) of it (a rebuild), else
  `base_year`; held year (`Parcel.held_year`, `parcels.held_year`): with a later `imp_base_year`
  the two weighted by `land` and `imp`, rounded, else `base_year`; None when `pending`. It is
  every year bucket's, the long-held tests' and quality's year. Both are capped at `roll_year`;
- pending (`pending`): a change of ownership the roll's value doesn't reflect yet (SF sales no
  roll has reassessed, SB sales the live layer enrolled after the roll, CC deeds after the lien
  date). `base_year` stays the value's year (None when unknown), the house gets `nq: "pending"`
  (no new buyer's tax or gap) and no held year, so it is in no year bucket, long-held share or
  newcomer premium;
- recent sale at market (a comp): kind `h`, `recent_sale_from <= base_year <= roll_year` (the
  land's, never the improvements'; the same window, to the lien date, in every region),
  `market_reset` and not `pending`;
- remodeled: `eff_yb > yb + 10`;
- had a building (fire): `use_group` sfr, condo or res_income, or ci with `sqft > 0`;
- public id order: `(street, house_no or 0, pid)`, on the situs strings as the roll has them.

**`CountyInputs`** (`County.open(store)`; SystemExit naming the missing
`fetch.py --county X --only Y`): `records()`, `shapes()` (`(pid, geometry JSON text)`, iterable
twice in the same order), `areas.at((lon, lat))` → area name or None, `perimeters`
(`fire.Perimeters` or None) and `close()`.

### LA adapter (`counties/la/`)

`config.py` (sources, `HOUSE_CODES`, `NON_MARKET_REASONS`, `USE_GROUPS`, `FIRES`, `BUCKETS`, `COUNTY`),
`adapter.py` (the field mapping), `fetch.py` (targets `roll`, `shapes`, `fires`, `dins`, `areas`),
`reasons.py` (target `reasons`: the Assessor portal's land reason code per recent house), `areas.py`
(CSA names) and `tra.py` (rates by tax rate area). Mapping:

| Field | LA source |
|---|---|
| `use_group` | `UseType`: SFR→sfr, CND→condo, R-I→res_income, C/I→ci, else other |
| `house_use` | `UseCode` 0100 or 0101 |
| `sqft`, `land`, `imp`, `net_taxable` | `SQFTmain`, `Roll_LandValue`, `Roll_ImpValue`, `netTaxableValue` (None → 0) |
| `taxable`, `re_exempt`, `hox` | `isTaxableParcel == "Y"`, `Roll_RealEstateExemp` truthy, `Roll_HomeOwnersExemp > 0` |
| `units`, `beds`, `baths` | `Units`, `Bedrooms`, `Bathrooms` |
| `yb`, `eff_yb` | `YearBuilt`, `EffectiveYearBuilt` when all digits |
| `base_year`, `market_reset` | `Roll_LandBaseYear`; false when the portal's land reason code is in `NON_MARKET_REASONS` (a base-value or partial-interest transfer) |
| `house_no`, `fraction`, `direction`, `street`, `unit` | `SitusHouseNo`, `SitusFraction`, `SitusDirection`, `SitusStreet`, `SitusUnit` (None → "") |
| `city`, `zip5`, `center` | `SitusCity` in title case without "CA", `SitusZIP5`, `CENTER_LON`/`CENTER_LAT` |
| `rate` | the `TaxRateArea`'s total rate / 100; a roll with more than `config.UNKNOWN_TRA_MAX` (0) rows whose area is missing from the TRA file, or a TRA row with an unreadable rate, stops the stage (`DEFAULT_TRA` 00004 for rows let through) |

`records()` and `shapes()` follow store order (SQLite rowid), which keeps comps deterministic.

**Store.** `data/raw/county.sqlite`: `roll(ain TEXT PK, oid INT, data BLOB)` and
`shapes(ain TEXT PK, oid INT, data BLOB)`, `data` zlib-compressed compact JSON (the `ROLL_FIELDS`
dict; a GeoJSON geometry in EPSG:4326 with 6 decimals), `progress(source, stripe, hi, last, done)`
(the fetch's OBJECTID stripes) and `store_meta(key, value)`: `roll_year`, and `verified_<source>` =
`{service, stored, objectidMax, checked}`, the fetch's count check. `reasons(ain TEXT PK, land, imp,
land_year)` holds the portal's reason codes for every house with `UseCode` 0100/0101 and a land base
year from `recent_sale_from` to the roll year (about 104,000; "" when the portal doesn't know the
AIN), one request each, 4 at a time; `verified_reasons` = `{wanted, stored, unknown, rollYear,
checked}`. `Inputs` refuses a store whose stripes are not all done, that is unchecked or changed since
its check, or whose reason codes are unchecked or for another roll. `county_store.py` reads it. LA raw files:
`data/raw/fire/perimeters-2025.geojson`, `data/raw/fire/dins-2025.geojson`,
`data/raw/areas/csa.geojson`, `data/raw/tra/x/TRA-2026-2027.csv`, `data/raw/census/`.

### SF adapter (`counties/sf/`)

`config.py` (sources, `RATE`, `USE_GROUPS`, the house classes, `BUCKETS`, `COUNTY`),
`adapter.py` (the field mapping), `sources.py` (raw-file readers), `fetch.py`, `situs.py` (`PROPLOC`), `base_year.py` (the estimate), `areas.py`
(neighborhoods) and `validate.py` (`data/build/sf/validation.json`, run after the SF stage and `census.py --county sf`).

**Sources** (all DataSF or sf.gov, PDDL), under `data/raw/sf/`, fetched by
`fetch.py --county sf --only TARGET`; each write is atomic and a verified file is skipped:

| Target | Source | Writes |
|---|---|---|
| `rolls` | Assessor Historical Secured Property Tax Rolls `wv5m-vpq2`, closed rolls 2007–2025 (21 fields, `$order=parcel_number,row_id`) | `rolls/roll-Y.csv.gz`, `rolls/manifest.json`; row counts checked against `config.ROLL_COUNTS` |
| `roll` | the FY2026-27 secured roll XLSX (sf.gov), sheet "Roll Data 2026-2027" chosen by name | `xlsx/roll-2026.xlsx`, `xlsx/roll-2026.csv.gz` (212,228 rows, header checked) |
| `shapes` | Parcels – Active and Retired `acdm-wktn`, active rows | `parcels.ndjson.gz` (`blklot`, `mapblklot`, centroid, shape at 6 decimals) |
| `addresses` | EAS Addresses with Units `ramy-di5m` | `addresses.csv.gz` (parcel number, number, street, type, unit, ZIP) |
| `areas` | Analysis Neighborhoods `j2bu-swwd` (41) | `areas/neighborhoods.geojson` |

**Base year** (`base_year.py`; the rolls publish none). Each parcel's history is
`{roll_year: (land, imp, sale)}` from the DataSF rolls 2007–2025 (`current_sales_date`) and the
FY2026-27 roll (`RP1LNDVAL`, `RP1IMPVAL`, `RECURRSALD`). Land trends by the BOE factor
(`boe.trend` over `boe.FACTORS` in `pipeline/boe.py`, Letter to Assessors 2026/002); a rise off that trend is a reassessment, dated
by a recorded sale near it (`SALE_LAG`, `LOOKAHEAD`) or else the roll year minus 1. Prop 8 cuts and
their recapture are not events; a staged second step keeps the first year; a jump that returns to
the old trend is undone; a sale with an off-trend fall is an event (`sale-down`); a new parcel
number starts at its sale or its creation year minus 1. A sale dated in or after 2026 is ignored:
the last roll is valued at its 1 Jan 2026 lien date, so no roll reflects it. `base_year = max(by, 2007)`,
2007 reading "2007 or earlier". `market_reset` is a revaluing event (`jump+sale`, `jump`, `sale-down`,
`sale-change`, any `+staged`/`+reverted`) on a parcel one owner of record holds whole (`OWNRPRCNT` 1;
the roll doesn't say how much the transfer covered). Most recent ones (2025 above all) are `jump`s
with no sale date on any roll: `validation.json → recentSales.bySource/byYear`.

| Field | SF source |
|---|---|
| `use_group` | (`PropertyUse`, `PropertyType`, `ComplexType`) through `config.USE_GROUPS`; else other |
| `house_use` | 2025 roll `property_class_code` D **and** 2026 Single Family Residence with no complex type |
| `sqft` | `SQFT`, else the 2025 `property_area` |
| `land`, `imp` | `RP1LNDVAL`, `RP1IMPVAL` |
| `net_taxable` | max(0, land + imp + `RP1FXTVAL` + `RP1PPTVAL` − `RP1EXMVL1` (homeowner's) − `RP1EXMVL2` (misc)) |
| `taxable` | `TaxableStatus` Taxable or Taxable Senior Lien |
| `hox`, `re_exempt` | `EXEMPTYPE` 11; `EXEMPTYPE` other than blank and 11 |
| `units`, `yb`, `eff_yb`, `beds`, `baths` | `UNITS`, `YRBLT` (0 → None), None, `BEDS`, `BATHS` |
| `base_year`, `market_reset` | the estimate (above) |
| `house_no`, `street`, `unit` | `PROPLOC` (`situs.py`): the second number; street with its type spelled as EAS does (`AV` → `AVE`), ordinals unpadded; the 4-character unit without leading zeros. `fraction`, `direction` "" |
| `city`, `zip5` | "San Francisco"; the EAS ZIP of the address matching the situs, else the parcel's most common |
| `center` | the 2025 roll's `the_geom`, else the Parcels centroid, else None (shape centroid) |
| `rate`, `roll_year` | `config.RATE` (1.18162182%, Resolution No. 524-26, every rate area); 2000 + `ROLLYEAR` |

`records()` and `shapes()` follow parcel-number order. `shapes()` gives each roll parcel its own
`blklot` polygon, else its `mapblklot` lot's, so condo units stack on their lot. `areas.at()` names
the Analysis Neighborhood holding the center, `"{nhood}, San Francisco"`. `perimeters` is None.

`validate.py` writes the counts, base-year agreement with recorded sales, the levy check against the
Assessor-Recorder's published roll, deciles for the site's scales and a scan of every stage file for
1,000 random parcel numbers; it exits 1 on a missed target.

### SD adapter (`counties/sd/`)

`config.py` (sources, `HOUSE_CODES`, `USE_GROUPS`, `HOX`, `BUCKETS`, `COUNTY`), `adapter.py` (the
field mapping), `sources.py` (raw-file readers), `fetch.py` (targets `parcels`, `rates`, `areas`),
`rates.py` (the rate book, read with the shared `pipeline/xlsx.py`), `areas.py` (cities and community
plan areas), `stateplane.py` (the layer's CA zone VI feet to lon/lat), `base_year.py` (the estimate)
and `validate.py` (`data/build/sd/validation.json`, run after the SD stage and
`census.py --county sd`; exits 1 on a missed check).

**Sources.** Parcels, values, document dates, use codes, situs and rate areas: SanGIS PARCELS_ALL as
SANDAG hosts it (`geo.sandag.org/.../Hosted/Parcels/FeatureServer/0`), paged by objectid to
`data/raw/sd/parcels.ndjson.gz`; the layer has no owner names. Areas: SanGIS Municipal Boundaries,
Community Plan SD and Community Plan CN, to `data/raw/sd/areas/`. SanGIS data is used under its 2015
End User Use Agreement; the required credit, "derived from SanGIS data", is in `regions.json`'s
attribution and on the method page. Rates: the Auditor and Controller's Tax Rate Book FY2025-26
(`tralist.xlsx`, sheet "Tax Rates"), the newest published, so 2026-27 values are taxed at 2025-26
rates (`validation.json` `levy.ratesFiscalYear`; swap `config.RATES_*` once trb2627 is posted).

The layer is the Assessor's Master Property Record as of its last edit, not a closed roll: the 2026
roll plus changes processed since (mostly 2026 sales). Every parcel is stamped `ROLL_YEAR` 2026.
Rows with no APN are dropped and repeated APNs merged. Condo, possessory-interest and mobile-home
parcels repeat their lot's polygon; a house-coded parcel whose polygon is also a condo unit's is a
unit of a condo plan and counts as a condo (`adapter.plan_units`, about 1,040).

| Field | SD source |
|---|---|
| `use_group` | `NUCLEUS_USE_CD` through `config.USE_GROUPS` (109–119 sfr, 170–182 condo, 120–174 res_income, 200–499 ci); a plan unit is condo; else other |
| `house_use` | `NUCLEUS_USE_CD` in 110, 111, 113, 115, 116, 117, and not a plan unit |
| `sqft`, `land`, `imp` | `TOTAL_LVG_AREA`, `ASR_LAND`, `ASR_IMPR` |
| `net_taxable` | max(0, land + imp − $7,000 when `hox`) |
| `taxable`, `hox`, `re_exempt` | `TAXSTAT` T; taxable and `OWNEROCC` Y; always false (the layer carries no partial exemptions) |
| `units`, `beds`, `baths` | `UNITQTY`, `BEDROOMS`, `BATHS` (implied decimal: "025" is 2.5) |
| `yb`, `eff_yb` | None (the layer has no year built) |
| `base_year`, `market_reset` | the estimate (below) |
| `house_no`, `fraction`, `direction`, `street`, `unit` | `SITUS_ADDRESS`; `SITUS_FRACTION` when a fraction; `SITUS_PRE_DIR` as N/S/E/W/NE/NW/SE/SW, else ""; street, suffix and post-direction; `SITUS_SUITE` |
| `city`, `zip5` | `SITUS_COMMUNITY` in title case, else the city of `OVERLAY_JURIS`; `SITUS_ZIP` |
| `center`, `rate` | `X_COORD`/`Y_COORD` through `stateplane.py`; the `TRANUM` area's combined rate, else the 1% levy |

`OWNEROCC` Y counts homeowners' and disabled veterans' exemptions together (472,466 against
450,209 + 22,817 on the 2026 roll): about 22.8k disabled veterans' homes are taxed here with $7,000
off, a bill about $2k too high each.

**Base year** (`base_year.py`; the layer publishes none and has no past rolls). The one date is the
parcel's latest recorded document (`DOCDATE`, `DOCTYPE`). A sale enrolls a round $1,000 price, and
each lien date since multiplies it by that year's BOE inflation factor (`boe.FACTORS`, `pipeline/boe.py`) and truncates to
the dollar; `priced(assessed, year)` tests whether the value is a round price times the factors of
every lien date after the sale (n) or every one but the first (n − 1), within a window that grows
with n. The test runs for documents from 2008 to 2025 (`PRICED_YEARS`); 2001–07 values sit a small
proportional offset off the chain and are not tested. A value's level is its $/sq ft over the
median of its nearest priced-deed peers, compared with the market curve (the log mode of house deed
levels by year). Then:

- `doc`: a sale deed that is priced and at least `FIT` (0.55) of its year's curve, or at least its
  era's `SALE_FIT` (0.85 from 2001, 0.85 from 2008, 0.95 from 2013, 1.2 from 2020, 1.05 from 2024);
- `priced`: a non-sale document (a quitclaim) priced for its year and at least its era's
  `TRANSFER_FIT` (0.85 from 2008, 0.75 from 2020, 0.65 from 2024); never a comp;
- `trail`: otherwise, a whole-$5,000 price carried along one run of adjacent `PRICED_YEARS` before
  the document, each within `TRAIL_FIT` of its year's curve (an earlier sale, then a transfer that
  didn't reassess it): the run's latest year; never a comp;
- `old`: a document dated 2000 or earlier, `base_year` 2000 ("2000 or earlier");
- `value`: otherwise, the nearest value-curve year before the document.

Every threshold comes from one bar, the lowest level band where at least 80% of deeds sold, and
`validate.py` checks each constant against what it derives (`baseYear.priced`), along with each
factor against the layer. `market_reset` is a `doc` sale of the whole parcel (`FRACTINT`), priced
where its year can be tested, so every comp is priced. Measured (`validation.json` `baseYear`, stage
20261205T023153Z): 48.6% of houses are dated by a document (39.8%) or a price trail (8.8%; 8.3% of
trail matches are chance); deed-dated houses that really sold 96.4% (2008–12 90.7%, 2024–25 99.1%);
value-dated houses exact 12.1%, within 3 years 47.2% (`bounded`); at most 54.1% of shown years
exactly right. `baseYear.display` is false (48.6% dated, under the 50% bar): whether the site shows
SD's years is an open decision.

### SB adapter (`counties/sb/`)

`config.py`, `adapter.py`, `sources.py` (raw-file readers), `fetch.py` (targets `roll`,
`characteristics`, `parcels`, `rates`, `areas`), `areas.py`, `base_year.py` and `validate.py`
(`data/build/sb/validation.json`).

**Sources.** The Assessor's 2026 annual secured roll (values, exemptions, use code, tax rate area,
`VAL BASE YR`) and property characteristics file (size, year built, rooms, units, the owner's value
base year); the county GIS Parcels with Property Addresses (polygons and situs: the Assessor files
withhold addresses); the Auditor-Controller/Treasurer/Tax Collector's FY2025-26 rates by tax rate
area, applied to the 2026 values (`fiscal_year` 2025-26 until the 2026-27 rates are posted); the
county's Cities and Communities. Records come in roll order (book, page, line), shapes in APN order.

- **Base year** (`base_year.py`) is on the roll, as LA's is: `VAL BASE YR` is the first 1 January
  roll carrying the value, one year after it was set (`config.ROLL_BASE_YEAR_LAG`); when it is
  blank, the characteristics file's owner value year. In the roll-year convention a value that is a
  round price enrolled unfactored was set from July to December and reads that roll's year; one
  factored once reads the year before; one that is neither keeps the calendar year (`how`
  "priced" or "value"; `validation.json` `baseYear.cases`). A base year later than the July 2020
  prior layer's is `excluded` (or `unsettled` for roll year − 1) when the value is still that
  layer's carried by the factors: a transfer recorded without reassessment keeps the prior year. A
  live-layer value more than 1.2 times the roll's is `pending`. `market_reset` is a round price
  (`Year.market`) with none of those cases.
- **Parcels.** Only the parcel itself (type 0, sequence 000) has a polygon: manufactured homes in
  parks, timeshares and other interests on the same APN are left out.
- **Houses**: single-family residence, a house in a planned development with little common area, or
  a zero-lot-line house, with one house on the parcel.
- **Tax.** Most of the High Desert levies one water bond on land only, charged on the land's share
  of the value. 389 rows in 8 rate areas newer than the rate book take the nearest known area's rate.
  A partly exempt parcel (a disabled veteran's) keeps its real tax.
- **ZIP.** A missing situs ZIP is filled from the most common ZIP on the same street, direction and
  hundred.
- **Areas**: cities, and "Near <City>" for the layer's "<CITY> AREA" communities, as in LA.

### CC adapter (`counties/cc/`)

`config.py`, `adapter.py`, `snapshot.py` (a full paged copy of the Assessor's layer, saved before
the county hides its fields), `sources.py`, `fetch.py` (targets `snapshot`, `rates`, `areas`),
`tra.py` and `pdftext.py` (the Detail of Tax Rates PDF), `areas.py`, `deeds.py` (the price test),
`base_year.py` and `validate.py` (`data/build/cc/validation.json`).

**Sources.** The Assessor's public parcel layer, saved in full on 2026-12-04: values, use codes,
exemptions, living area, tax rate area and the latest deed date. The Auditor-Controller's FY2024-25
Detail of Tax Rates (the 2025-26 and 2026-27 books can't be read automatically), with two bonds the
book shows ending in 2025-26 dropped and two November 2024 school bonds (Martinez Unified Measure
O, Pittsburg Unified Measure P) added at their ballot estimates (`validation.json` `rates.revisions`);
an area missing from the book takes the most common rate among its 15 nearest listed-area parcels. Areas: city limits and Census designated places.
Rows with no use code (placeholder parcel numbers for roads and slivers) are left out.

**Price test** (`deeds.py`). A sale enrolls its price, and each roll multiplies it by its factor
(`boe.FACTORS`): a sale in fiscal year F (July F to June F+1) carries roll years F+2 through the roll
year. A value that is a whole thousand once those factors are divided out (within a dollar a roll)
was set by the deed ("priced"). Fitted on the snapshot back to deeds of July 1994 (`FIRST_FY`;
`validation.json` `priceTest`: 30-47% of each half-year's deeds since 2009 match, 3-12% with the
sale moved a year).

**Base year** (`base_year.py`; deed years in the roll-year convention), each house labeled: `old`
(a deed at or before 1975), `none`, `new` and `built` (deeded around the year built), `deed` (the
deed set it), `price` (a deed failing the level test whose value shows its price), `prior` (deeded
after the 1 January lien date and the value doesn't show the price: no year, `pending`), `decline`
(a round value at least a roll after its deed: likely Prop 8; the deed year shows, never a comp),
`earlier` (a passing deed without its price whose value shows one earlier year's whole-$5,000 price:
that year), `transfer` (a deed under 0.75 of its neighbors' level without its price, in years where
such deeds show their price much less often than those above; the screen runs separately for
houses and condos) and `value` (dated by its level against each year's sales curve, before the deed
and never before the year built). A value-dated house whose one whole-$5,000 price falls in 2008-13
is `crash` (that year); one whose level fits both a 1990s year and a 2008-13 one is `unsure` (no
year). `market_reset` is a price-confirmed deed or new construction at a level of 0.75 or more.

### SON adapter (`counties/son/`)

`config.py`, `adapter.py`, `snapshot.py` (the layer's paged archive), `sources.py`, `fetch.py`
(targets `parcels`, `zips`, `rates`), `rates.py` and `pdf.py` (the Multi-Year Tax Rates book),
`areas.py`, `base_year.py` and `validate.py` (`data/build/son/validation.json`).

**Sources.** The County of Sonoma's public parcel layer (CRAPublic/ParcelsPublic, the November 2026
update), licensed CC BY-SA 3.0 US: the site credits it and publishes the Sonoma data under the same
license (method.html, `regions.json` attribution). ZIP code areas; the ACTTC's FY2026-27 rate book.
A row is on the roll when it carries 2026 values (`Value601RollYear`), or has none but an active
assessment with a non-taxable code (public land, drawn exempt). Code 072 is drawn taxable with no
tax. Dates are epoch milliseconds the server writes with today's daylight rule for every year
(`dateFieldsTimeReference.respectsDaylightSaving`), which `sources.day()` inverts. Places outside
the cities are named by `POCity`; across the county line, "Near X".

**Base year** (`base_year.py`) from the layer's last two priced sales (`Sale*`, `SalePrior*`) back to
1988 and `CurrentDocDate`, with the building's year built and effective year: `fit` (a full-value
one-parcel sale whose price, trended by `boe.FACTORS` from its base year (a January-June sale is that
year, July-December the next), is the roll value within 0.5%); `fit-prior`; `sale` (no fit and no
reset sign: the last sale's year); `reset` (no year) when the land alone is over the trended price,
the roll is under 0.6 times the price with no Prop 8 or calamity reduction on record, the roll is
1.25 times it or more with no construction since and a later document before the lien date, or an
unpriced ($0) transfer revalued the parcel; `floor` (no transfer since 1988: "1988 or earlier"),
reset when the house is assessed at 0.78 or more of its comps' market value. A partly exempt parcel
keeps its real tax. `market_reset` is `fit` or `fit-prior`.

### SJ adapter (`counties/sj/`)

`config.py`, `adapter.py`, `snapshot.py`, `sources.py`, `fetch.py` (targets `parcels`, `history`,
`rates`, `areas`), `tra.py` and `pdftext.py` (the rate book), `areas.py`, `base_year.py` and
`validate.py` (`data/build/sj/validation.json`).

**Sources.** The county's Parcels layer (Assessor values and Public Works GIS), with two older copies
(2021, 2022) used only by `validate.py`; the Auditor-Controller's Multi-Year Tax Rates 2026; city
limits and Census designated places. A row is on the roll when `VALUE_ROLL_YEAR` is 2026. Houses are
use code 10 (single family dwelling on its own lot).

**Base year** (`base_year.py`), read back from the values: since roll 2018 each roll's value is the
last one times its factor, floored to the dollar (`back()` inverts it exactly); base years 1996-2016
were carried by the county's index, the product of the factors truncated to five decimals each roll
(`INDEX`, `index_back()`). The year is the roll on which land and improvements were last round
(`roundness`, `match_year`): `exact` or `index`; `built` (a house built after 2008 with no match
reads its year built); `floor` (no match: "2008 or earlier"); `prop8` (taxability codes 800, 801, 850,
851: assessed at market, no year). `market_reset` is a year read from a round value, leaving out
houses still being built on the lien date.

## Pipeline

```
python3 -I pipeline/build.py --county ID [--limit-bbox=W,S,E,N] [--store PATH]   # stage
python3 -I pipeline/build.py --merge [--regions la,sf]                           # merge
pipeline/tiles.sh
python3 -I pipeline/census.py --county ID
python3 -I pipeline/fairness.py
```

### Stage (`stage.py`) → `data/build/<id>/`

Every record's `roll_year` must equal the config's, or the stage stops. A record with no center is
placed at its shape's vertex mean; only parcels with a shape are kept. Then areas, fires, the
market estimate and the quality flags; parcels sorted by the public id order get ids
`id_base + 1…`; stacked condos; block faces. A full stage stops below the config's `min_parcels`.

| File | Contents |
|---|---|
| `build.json` | `{id, dataVersion, source, dirty, builtAt, bbox, county}` |
| `parcels.ndjson` | one Feature per drawn parcel: `"id"` (opaque integer), geometry, the tile props with `"rg"` last |
| `cells.ndjson` | one Feature per grid cell (below), props ending in `"rg"` |
| `blocks/<zip>.json` | `{blockKey: block}`; each block ends in `"rg"` |
| `search.ndjson` | one array per line, in id order: `[streetChars, label, lon, lat, regionId, areaName, blockKey, kind, tax, tv, by, mktTax, units, nq, burned]`, trailing nulls dropped |
| `region.json` | the region's `meta.regions[]` record plus `"areas": {name: parcel count}` |
| `tracts.geojson`, `tracts.meta.json` | written by `census.py --county ID` |

### Merge (`merge.py`)

Refuses a missing stage, a stage whose `dataVersion` isn't `DATA_VERSION`, a region listed twice,
a stage block file holding another region's block, and overlapping feature id ranges
(`check_disjoint`). Regions may share a ZIP (San Bernardino and LA share 91709, 91759, 91766 and
92397) and even a block key: a block is named by `(region, key)`, and its file by `(region, ZIP)`.

- `site/data/blocks/<rg>/<zip>.json`: each stage's files under its region, hard-linked (copied
  when a link fails); the merge replaces the whole directory. A stage unlinks before it rewrites,
  so a rebuilt stage never changes the merged copy.
- `site/data/search/`: area names are counted over every region (`merge.ids`: most parcels first,
  then by name) and replaced by their index, and each entry's region id by its index in merge
  order; every region's entries are sharded together, in region order, and each shard is sorted
  by label (stable).
- `site/data/meta.json`: `{"build": the merged manifest, "regions": [region.json minus "areas", …]}`
  in `REGIONS` order.
- `data/build/build.json`: the merged manifest.

### `meta.regions[i]`

```json
{"id":"sf","name":"San Francisco","rollYear":2026,"fiscalYear":"2026-27","recentSaleFrom":2024,
 "preYear":2008,"yearFloor":2007,"baseYearEstimated":true,"bbox":[w,s,e,n],
 "comps":0,"parcels":0,"blocks":0,"burned":0,
 "totals":{...},"premium":{...}|null,"breakdown":{...},"quality":{...},
 "billByYear":{"labels":[],"ranges":[],"median":[],"count":[]},
 "byKind":{"h":{"label","count","prePct","tax"},...},"tpsfCap":0.0}
```

- `bbox`: over every parcel center, floored/ceiled to 4 decimals. Regions' boxes can overlap.
- `parcels`: drawn features. `burned`: burned lots. `comps`: recent sales kept as comps.
- `byKind[k].prePct`: the share of that kind's non-exempt parcels with `by < preYear` (was
  `pre1990Pct`).
- `totals`, `premium`, `breakdown`, `quality`, `billByYear`, `tpsfCap`: as in the rounds below,
  over the region.

### Tiles, census, fairness

- `tiles.sh` reads the region ids from `data/build/build.json` and runs one tippecanoe over every
  region's `cells.ndjson` and one over every `parcels.ndjson`; `--layer` puts each set in one layer.
- `census.py --county ID` reads the config's FIPS and cache paths. A cache that exists is never
  refetched unless `--refresh`. Its features carry `"rg"`.
- `fairness.py` (no arguments): for each region in the merged manifest it places houses in that
  region's tracts and computes quintiles within the region. It writes `site/data/tracts.geojson`
  (every region's tracts, in `REGIONS` order, each with `houses` and `breakMed`),
  `site/data/tracts.meta.json` (`{regions: {id: meta}}`) and `site/data/fairness.json`
  (`{build, minHouses, regions: {id: {byIncome, byOwnerAge}}}`).

**Tiles change with the build.** Each build's archives live in R2 under `v/<build id>/` and the
site reads only its own build's (Hosting), so tiles change with `DATA_VERSION` like any other file.
Site code reads `rg` with `["to-string",["get","rg"]]` and falls back to the default region.

## Site regions

A region on the site is `meta.regions[i]` (the data) joined with its entry in
`site/content/regions.json` (`home`, `attribution`, `scales`; see `site/content/README.md`) and its
content, `site/content/<id>/{tour,revenue}.json` and `fairness.json`'s `regions[id]`
(`site/js/regions.js` `createRegions`). Regions come in meta's order and only when meta has them,
so a build missing a region drops it from the page, and the switch hides with one region. No view
tests a region's id: every difference comes from these fields.

- **`state.region`** is the region the rail (headline, neighborhoods, money split, chart), the
  legend (scale, words, height cap, Burned key) and the tour describe. A switch press, a search pick
  (the entry's region) and an opened block (`block.rg`) set it at once; otherwise it follows
  the camera on `moveend` (`followRegion`: the current region while its box, padded 10%, holds the
  center, else the region whose padded box does). A region change clears the chart's range and pin,
  and never closes the panel by itself.
- **The panel and the map tip use the feature's own region**, `block.rg`, the tile's `rg` (absent
  on tiles cached before regions: the default region), or a searched entry's region, so they never
  show another region's years or cutoffs.
- **Years** are worded from the region's numbers (`yearLabels`, `format.taxYear`): at or below
  `yearFloor` "<floor> or earlier"; in a `baseYearEstimated` region "about <year>"; the long-held
  cutoff "before <preYear>", or the floor's words where `preYear - 1 == yearFloor`.
- **Colors** (`scales.colorExpression(mode, level, regions)`): one expression where no region
  overrides the mode's breaks, else `["match", ["to-string", ["get", "rg"]], id, expr, …,
  default-region expr]`. The 3D cap matches `rg` the same way.
- **URL**: `#<id>/<block-key>` for an open block (its reference, `site/js/blockref.js`), else
  `#<id>` for a region other than the default, else none. A hash with no `-` that is a region id is
  a region (`parseHash` in `site/js/hash.js`); block keys always hold a `-`. A bare `#<block-key>`,
  shared before blocks were region-scoped, opens the first region in order whose ZIP file has the
  key (`data.block`), and the URL then names its region. Closing a block pushes a history entry; a region change alone replaces it. A
  hash with a broken %-escape opens the default view. A `#<id>` link opens on that region's `home`.
- **Switch**: a `<select>` (`.region`) in `.rail-head`, between the search and the tour, one
  option per region named by its `label`; one control at every width. A pick closes the panel,
  sets the region and flies to its `home`.

## Block key, search label and grid cells

**Block key.** `{dir-}{street-slug}-{hundred}-{even|odd}-{zip5}`, where `dir` is the street's
lower-case N/S/E/W prefix and is left out (with its dash) when the roll has none. The ZIP is
always the last `-`-separated part, so the site finds a block's file from its key alone. A key can
have as few as 4 parts (`broadway-100-even-90012`).
A key with no block, such as a link shared before keys carried the direction, opens the
`n-`/`s-`/`e-`/`w-` key in the same ZIP file when exactly one exists (`findBlock` in `site/js/data.js`).

**Search files.** `site/data/search/<shard>.json`: an array of `[label, lon, lat, rg, area,
blockKey, kind, tax, tv, by, mktTax, units, nq, burned]`, sorted by label, trailing nulls dropped;
an exempt parcel has `tax`, `tv` and `by` null. `rg` indexes `index.json`'s `regions`, `area` its
`areas` (null outside every area). `blockKey` is set only when that block face has a file, in the
entry's region. `search/index.json` is `{ "shards": [...], "regions": [...], "areas": [...] }`.

**Search label.**
- Format: `"{address}, {City}"`. For example, `"4817 Lockhaven Ave, Los Angeles"`.
- Street chars: the address with its house number and fraction and then a leading
  single-letter direction (`n`, `s`, `e`, `w`, when more follows) dropped, lower-cased, keeping
  only `[a-z0-9]`. For example, `"1234 N Figueroa St"` → `"figueroast"`.
- Shard: a prefix of the street chars. Shards start as 2-character prefixes; one with more than
  `MAX_SHARD` (10,000) entries is split by one more character, up to `MAX_PREFIX` (8) characters
  (`"avenuej"` for the Antelope Valley's "W Avenue J"). An entry whose street chars equal the
  prefix stays in a shard named by the prefix. `search_index.py` builds them.
- Lookup: a text's shard is the longest name in `index.json` that is a prefix of its street
  chars (at least 2 characters, unless the street chars are shorter), or none. The site applies
  it to the typed query (`searchShard` in `site/js/data.js`), and `find_shard` in
  `search_index.py` is the same rule; `tests/fixtures/shard_cases.json` keeps them identical.

**Grid cells (`cells.ndjson`, `pipeline/grid.py`).**
- Six resolutions (`grid.GRIDS`), each half the last, shared by every region. Each feature carries
  `"tippecanoe": {"minzoom", "maxzoom"}` for the zooms it draws at:

  | Cell | Grid (lon × lat) | Zooms |
  |---|---|---|
  | about 2 km | `0.02°` × `0.018°` | z6–7 |
  | about 1 km | `0.01°` × `0.009°` | z8 |
  | about 500 m | `0.005°` × `0.0045°` | z9 |
  | about 250 m | `0.0025°` × `0.00225°` | z10 |
  | about 125 m | `0.00125°` × `0.001125°` | z11 |
  | about 62.5 m | `0.000625°` × `0.0005625°` | z12 |

  The steps are about square at 34°; at SF's 37.8° a cell is about 5% less square.
- A parcel falls in the cell holding its center. Only cells containing at least one parcel
  are written.
- Properties: `gap`, `share`, `by` (median base year of non-exempt parcels), `pre` (share, 0–100,
  of those with `by < preYear`), `tpsf`, `burnedPct` (left out when 0), `houses`, `gapSum`, `n`,
  then `rg`. A mode prop with no inputs is left out.

## Tiles (pipeline/tiles.sh)

| Archive | Zooms | Notes |
|---|---|---|
| `site/data/cells.pmtiles` | z6–12 | layer `cells`, from `cells.ndjson`; each cell only at its own zooms; no feature drops |
| `site/data/parcels/<z11x>-<z11y>.pmtiles` | z13–15 | layer `parcels`; split by each tile's z11 ancestor |
| `site/data/parcels/index.json` | – | `{ "zoom": 11, "minzoom": 13, "maxzoom": 15, "bounds": [w,s,e,n], "archives": ["<x>-<y>", …], "build": "<id>" }` |

The site reads the archives at `data/v/<build id>/cells.pmtiles` and
`data/v/<build id>/parcels/<x>-<y>.pmtiles` (`tileUrls` in `site/js/data.js`, from `meta.build.id`);
`index.json` stays at `data/parcels/index.json`. Locally, `tools/serve.py` maps `data/v/<id>/` to
`data/`.

To build the parcel archives:
1. Run tippecanoe once over `parcels.ndjson` into a temporary `.mbtiles`.
2. Split its rows by z11 ancestor (`x >> (z-11)`, `y >> (z-11)`, using XYZ y) into one
   `.mbtiles` per region, then `pmtiles convert` each.
3. Every archive must be under 300 MB (`wrangler r2 object put`'s limit). The archives live in
   R2 and `worker/index.js` serves them by byte range.
4. Delete the temporary files.

Disk is tight (about 12 GB free), so stream data and clean up as you go.

## Site

- **Parcel tiles** come from one MapLibre vector source. Its URL is `regional://parcels`, and
  a custom protocol in `site/js/tiles.js` routes each `z/x/y` to the archive named by its z11
  ancestor. It reads `data/parcels/index.json` first, then the build's archives under
  `data/v/<build id>/parcels/`. A tile outside every archive returns empty.
- **Cells** are a second vector source (`pmtiles://…/data/v/<build id>/cells.pmtiles`). Cell layers draw
  below z13 (`PARCEL_ZOOM`) and parcel layers from z13. Each is colored by
  `colorExpression(mode, level, regions)` for its level, `"cells"` or `"parcels"`; the map keeps the
  store's `level` in step with its zoom (`syncLevel` in `site/js/map.js`).
- **Blocks** load with `data.block(ref)` (a `blockref.js` reference, `<rg>/<key>`). It fetches
  `data/blocks/<rg>/<zip>.json` once per region and ZIP and caches it.
- **Search** loads `search/index.json` up front. Each shard file is fetched on first need and
  cached.
- **Headline**: the region total from `meta.regions[i].totals` for the region in view; the
  block panel carries local totals. (The "in view" total was dropped, so cells need no feature id.)
- **Basemap**: OpenFreeMap tiles, glyphs and sprite over the network, plus AWS terrain tiles,
  as in the original style. The self-hosted basemap, `pipeline/basemap.py`, the artifact
  packager and the packed-asset path all go away. The site is hosted on Cloudflare (see Hosting), not
  as a claude.ai artifact.

## Hosting

- https://prop13.typearson.dev is one Cloudflare Worker (`wrangler.jsonc`). `site/` is served as
  static assets (each file under 25 MiB, at most 20,000 files).
- Static assets ignore `Range` headers, so archive paths (`/data/v/*`, plus the two unversioned
  `*.pmtiles` patterns) run `worker/index.js` first. It reads the archive from the R2 bucket
  `prop13-map-data` (key: the path under `data/`, matched against an allowlist, never decoded)
  with the request's range and answers 206. `site/.assetsignore` keeps the archives and dotfiles
  out of the static upload.
- **Key layout.** Each build's archives sit under `v/<build id>/` (e.g.
  `v/20261204T182316Z/parcels/351-817.pmtiles`) and are never overwritten. They are served
  `public, max-age=31536000, immutable`, and the Worker caches each whole archive per data center
  (`caches.default`, filled on a read from byte 0, archives up to 64 MiB); the cache slices it
  into 206s itself. The unversioned keys from before per-build prefixes are served
  `public, max-age=3600` and never edge-cached, until pruned.
- `site/data/` is git-ignored. `tools/deploy.sh` runs `tools/test.sh`, checks the build, uploads
  the build's archives under its prefix (`tools/upload_tiles.sh`, MD5 record in
  `data/build/r2-uploaded.txt`, a line written as each put succeeds; failed puts are retried for
  three rounds and the upload fails only if some remain), then runs `wrangler deploy` at the version in
  `tools/wrangler.sh`. The upload is harmless to the live site, which never reads a prefix it does
  not know; the deploy then switches code, `meta.json`, `index.json`, blocks and search together.
  Open tabs keep reading their own build's prefix, and `wrangler rollback` returns to code that
  names the previous one.
- **Retention.** R2 keeps the two newest builds (the unversioned keys count as the oldest).
  `tools/prune_tiles.sh` lists the rest from the upload record; `--delete` removes them, only
  after a successful deploy.

## Build manifest

Every stage stamps `data/build/<id>/build.json`, and the merge stamps the site build in
`meta.json` as `"build"` and in `data/build/build.json`:

- `id`: the build time as `YYYYMMDDTHHMMSSZ` (UTC); the build's identity.
- `dataVersion`: the integer in `DATA_VERSION` at the repo root.
- `source`: `git rev-parse --short HEAD`; `dirty`: true when `pipeline/` or `DATA_VERSION`
  had uncommitted changes (for the merge: or any stage was dirty).
- `builtAt`: ISO 8601 UTC time.
- `bbox`: a stage's `--limit-bbox` list or `null`; the merge's is `null` when every stage's is,
  else `{id: bbox}`.
- A stage adds `county`; the merge adds `regions: {id: {stage, source, dirty}}`, where `stage` is
  that stage's `id`.

`split_tiles.py` (via `tiles.sh`) and `fairness.py` copy the merged `id` from `data/build/build.json`
into `parcels/index.json` and `fairness.json` as `"build"`.

`DATA_VERSION` is the data contract between the site code and the data: bump it in the commit
that changes file shapes, tile zooms, layer names or props, and rebuild before deploying it.

The gate (`tools/check_build.py`, run by `tools/deploy.sh`) refuses unless `meta.build` exists,
`bbox` is `null`, `dataVersion` equals `DATA_VERSION` at `HEAD`, `parcels/index.json` and
`fairness.json` carry the same build id, `cells.pmtiles` and `tracts.geojson` are newer than
`meta.json`, and the regions check out:
- `site/content/regions.json` exists, and `meta.regions` lists its ids in its order, each with
  parcels and a stage in `meta.build.regions`;
- `fairness.json.regions` has every region, and `tracts.geojson` at least one tract of each;
- every stop in `site/content/<id>/tour.json` names, by its exact key, a block in
  `site/data/blocks/<id>/` whose `rg` is that region and which has no burned lot;
- `search/index.json` `regions` lists `meta.regions` in order, and every entry cites one;
- each region's figures in `meta.regions` fall inside `PLAUSIBLE` in `tools/check_build.py`: rate,
  priced, paidShare, comps, over, noEstimate, premium, billRise and meanValue;
- block files sit in a region's directory and hold only `blocks.FACE_KEYS` and
  `blocks.HOUSE_PROPS`, search entries at most `search_index.ENTRY_FIELDS`, and no public value
  (block files, search shards, and the tile props in each `data/build/<id>/parcels.ndjson`) is
  shaped like a parcel number: a string holding its county's `CountyConfig.pid_shape` (LA
  1234-567-890, SD 123-456-78-90, SB 0123-456-78(-0-000), CC and Sonoma 123-456-789, SJ
  123-456-78, SF block and lot; dashes optional, with no digit on either side), a block key or
  `blk` slug holding one whole or with every dash, or, anywhere nested, an integer of 8 digits or
  more outside `parcels.DOLLAR_PROPS` (`tax`, `tv`, `mkt`, `mktTax`, `gap`);
- a county with `counties/<id>/validate.py` has a `data/build/<id>/validation.json` for the
  deployed stage with every check true.

`--accept ID` (`PROP13_ACCEPT` in `deploy.sh`) turns that region's figure and validation failures
into warnings, once the owner has checked them; key and parcel-number failures can't be accepted.

A dirty build only warns. `deploy.sh` also refuses when `site/`, `worker/` or `wrangler.jsonc`
have uncommitted changes, and when `HEAD` is not on `origin/main` (`--allow-unpushed`
overrides), so the live code is always a pushed commit.

**LA regression** (`tools/regress_la.py REF_ROOT NEW_ROOT`): checks a region build's LA outputs
against an LA-only reference build: parcels and cells byte-equal but for the trailing `rg`, blocks
(`blocks/la/`) equal but for `rg`, the same search entries once LA's are taken without their region, `meta.regions[0]` equal to the old top-level figures,
the same fairness quintiles and tracts, and a superset of the parcel archives.

## History

The rounds below built the LA County site, one county per build (`DATA_VERSION` 1–5). Their
rules still hold per region; where they name `config.RECENT_SALE_FROM`, `config.PRE_YEAR` or 1990,
read the region's `recentSaleFrom` and `preYear`; where they name an LA roll field, read the
`RollRecord` field it maps to (LA adapter, above); top-level `meta.json` fields are now
`meta.regions[i]` fields, and `pre1990Pct` is `prePct`.

## Additions (round 2)

**Parcel tile props** (houses only; omitted when false or unknown):
- `oo: 1`: the roll's homeowner's exemption is > 0 (renamed `hox` in round 3).
- No transfer flag: `RecordingDate` also moves on refinances and other recorded documents
  (it spikes in the 2020–21 refinance boom, and a quarter of houses have one before their base
  year), so it can't identify inherited houses or transfers without a reset.

**Block house records** in `blocks/<zip>.json` carry the same `oo` (`hox` from round 3).

**New buyer's tax for recent buyers.** A house whose base year is at or after
`config.RECENT_SALE_FROM` already pays about a new buyer's tax, so its `mktTax` equals its
`tax`, its `gap` is 0 and its `mkt` is its assessed value (round 8).

**meta.json** adds:
- `totals.gapLevy`: the summed gap at the 1% levy only, Σ gap × 1% ÷ the parcel's rate, for
  the revenue split.
- `breakdown`, shaped
  `{ "ownerOccupied": {houses, gap}, "notOwnerOccupied": {houses, gap} }`
  with summed gaps over houses that have a gap (keys renamed in round 3).
- `housesByYear` is removed, along with the time-lapse.

**New files.**
- `site/data/fairness.json` (`pipeline/fairness.py`):
  `{ byIncome: [{from, to, tracts, houses, breakMed}×5], byOwnerAge: [...], minHouses }`.
- `site/content/` is hand-built and tracked: `revenue.json`, plus `history.json` and
  `states.json`, which the site no longer loads (kept as sourced reference data).
  - `revenue.json`: `{ fiscalYear, levy, shares: [{key, label, pct}], note, source: {name, url} }`.
  - `tour.json`: `{ stops: [{ block, line }] }`, the "Places to start" stops; loaded by
    `data.js`, drawn by `site/js/tour.js`. (A stop's `place` was dropped in round 5: the block
    panel shows the face's `area`.)
  - The site loads these from `content/`, not `data/`.

**Tracts** (`tracts.geojson`) add:
- `senior65Pct` and `seniorOk`;
- `income` and `incomeOk`;
- after `fairness.py`: `houses` and `breakMed`.

## Additions (round 3: data quality, `DATA_VERSION` 3)

**Comps: recent base years not set by a sale at market.** A house whose base year is at or after
`config.RECENT_SALE_FROM` counts as a sale at market (a comp, with `gap` 0) only if its assessed
$/sq ft is at least `parcels.NON_MARKET_SHARE` (0.25) of the median of its `COMPS_K` (15)
nearest other recent sales. Every recent sale is judged against all of them in one pass. One
below that (a base-value transfer, a family or disaster transfer) is left out of the comps and
estimated like any other house. A sale with fewer than `COMPS_K` other recent sales within reach
is kept: too few to judge it by. `MarketEstimator.non_market` counts the rejected ones.

**Houses with no estimate** (`pipeline/quality.py`, run after the estimate and before blocks,
cells, search and meta). For a house estimated from comps, its excess is (`mkt` ÷ land +
improvements) ÷ the median of that ratio over every house with an estimate and the same held year
(recent sales at market included, so a 2024+ house is measured against market level, about 1).
- `nq: "pending"`: a pending change of ownership (`RollRecord.pending`): the gap would be the
  seller's. It has no `mkt`, `mktTax` or `gap`; it keeps `tpsf`.
- `nq: "assessed"`: land + improvements under $1,000, a placeholder on the roll. It has no
  `mkt`, `mktTax` or `gap`; it keeps `tpsf`.
- `nq: "comps"` (round 8): fewer than `config.COMPS_MIN` (5) recent sales within reach priced it.
  It has no `mkt`, `mktTax` or `gap`; it keeps `tpsf`.
- `nq: "size"`: the house is at least 3× the median sq ft of the sales that priced it, its excess
  is at least 5, and its record lists at least 1,000 sq ft per bedroom and bathroom, or none; or
  (round 7) it is under 0.5× that median sq ft and its `mkt` is under 0.5× its own assessed value.
  It has no `mkt`, `mktTax`, `gap` or `tpsf`.
- `nq: "built"`: base year after 1975 and 0–2 years after the year built, with an excess of at
  least 3 (price-restricted, or assessed before it was finished) after dividing out the
  estimate's size bias, min(sq ft ÷ comps' median sq ft, 2) ^ 0.5, measured by leave-one-out over
  the recent sales. It has no `mkt`, `mktTax` or
  `gap`; it keeps `tpsf`.

**Parcel tile props and block house records:**
- `hox: 1` replaces `oo`: the roll's homeowner's exemption is > 0. Left out when false. The site
  says "Homeowner's exemption", never that the owner lives there.
- `nq`: `"pending"`, `"assessed"`, `"comps"`, `"size"` or `"built"`, above. Left out otherwise.
- Search entries carry `nq` as a tenth field, so a house with no block face says why it has no
  new buyer's tax.

**meta.json:**
- `totals.gap` is net: houses that pay more than their estimate count against it.
  `totals.over` is `{houses, gap}` for those houses (`gap` is their negative sum).
- `quality`: `{nonMarket, assessed, comps, size, built}`, the counts of the rules above.
- `breakdown` is `{ "exemption": {houses, gap}, "noExemption": {houses, gap} }`.

## Additions (round 4, `DATA_VERSION` 4)

**Tile props and block house records.** `share`: an integer, `round(100 * tax / mktTax)`, on
houses with a new buyer's tax (`mktTax > 0`). It is part of the estimate
(`parcels.ESTIMATE_KEYS`: `mkt`, `mktTax`, `gap`, `share`), set by `MarketEstimator.apply` and
dropped with the rest by `quality.flag`, so a house with `nq` has none.
- A recent sale at market has `share` 100.
- It exceeds 100 when a house pays more than its estimate, and is not capped: the color scale's
  top step takes those.
- Block house records carry it too (`blocks.HOUSE_PROPS`).

**Block field.** `premium`: `{"new": float, "old": float}` (`blocks.premium`), each to the cent:
the median `tpsf` of the face's houses bought at market since `config.RECENT_SALE_FROM`
(`Parcel.sale_ppsf` set, so a recent base year the estimator rejected as not at market doesn't
count), and the median `tpsf` of its houses with tax set before `config.PRE_YEAR` (1990).
- Present only when the face has at least `blocks.NEWCOMER_MIN` (3) such recent sales and
  `blocks.LONGTIME_MIN` (3) such longtime houses, each with a `tpsf`, and the longtime median is
  above 0. Left out otherwise, never null.
- Three, because with one or two recent sales a single lot or teardown sale set the figure
  (median of two is their mean). About 900 faces qualify.
- The block panel shows the two medians in dollars, not as a multiple, so it never reads as a
  second N× beside the receipts'.

**Cells.** `share`: median `share` of the cell's houses that have one; left out when none do.
`houses` still counts houses with a gap, the same set.

**Config.** `config.PRE_YEAR` (1990) replaces `grid.PRE_YEAR` and the 1990 in
`summaries.by_kind`.

**meta.json:** new `preYear` (`config.PRE_YEAR`) beside `recentSaleFrom`; the block panel reads
both cutoffs from meta. New `premium`: `blocks.premium` over every house in the county, the
figures method.html quotes. Search entries unchanged.

## Additions (round 4: fire)

Same `DATA_VERSION` (4) as the round 4 additions above: both landed before a build carried 4.

**Source.** CAL FIRE FRAP, California Fire Perimeters (all), layer 0 of
`services1.arcgis.com/jUJYIo9tSA7EHvfZ/.../California_Historic_Fire_Perimeters/FeatureServer`,
queried by IRWIN incident id (`config.FIRES`: Eaton `{72660ADC-…}`, Palisades `{A7EA5D21-…}`), which
stays the same across re-editions of the layer. One request, written atomically to
`config.FIRE_FILE`; the fetch checks each id comes back exactly once.

**Burned lot** (`pipeline/fire.py`): a use with a building (`fire.had_building`: `UseType` SFR, CND or
R-I, or C/I with `SQFTmain` over 0), `Roll_ImpValue` under `fire.BURNED_IMP` ($10,000), and the
parcel's center inside a perimeter (even-odd, `shapes.even_odd`). C/I needs building area on record
because many of its use codes have no building (parking lots, `2700`: 97% list none county-wide);
residential uses don't, because the Assessor cleared the area on some destroyed houses. The center
is the roll's `CENTER_LON`/`CENTER_LAT`; `build.load_parcels` sets a row without one apart, and
`build.footprints` makes it a parcel at its shape's centroid, so every drawn parcel is tested.

**Damage check** (`tools/check_fire.py`): joins CAL FIRE's damage inspections (DINS, one point per
structure; `config.DINS_LAYERS`, fetched with `pipeline/fetch.py --only dins` to `config.DINS_FILE`)
to the drawn parcels in `data/build/parcels.ndjson`, and prints how many inspected burned lots had a
destroyed structure. The build doesn't read DINS.

**Parcel props** (`parcels.from_row(row, rates, perimeters, center)`):
- `burned`: the fire's display name, `"Eaton"` or `"Palisades"`, from `config.FIRES`. A tile prop,
  in block house records, and the 11th search field. The site has no fire table.
- A burned lot keeps no building facts: `sqft` 0, `yb`/`bd`/`ba` null, so no `tpsf`. It keeps
  `tax`, `tv`, `by`, `ex`, `units`.
- It is never a comparable house (`is_comparable_house(row, burned)`): a burned SFR is kind `o`,
  burned R-I and C/I keep `a` and `c` (so `byKind` counts their land tax). No estimate, no
  `sale_ppsf`, so never a comp.
- A burned lot with a house use code (0100, 0101) keeps `blk` and `hox`, so it sits on its block
  face and counts toward `MIN_HOUSES`. It is never in a face's `premium` (no `tpsf`).

**Cells.** `burnedPct` (above). `gap`, `share`, `by`, `pre` and `tpsf` describe standing parcels.

**Site.** `scales.BURNED` (`#8c8f94`) is the first case of every parcel mode's color expression;
a cell draws `BURNED` when `burnedPct >= scales.BURNED_CELL` (50) and is drawn then even with no
mode prop. Burned lots stay flat in 3D. Tract modes are unchanged.

**tools/check_build.py** refuses a tour stop whose block has a burned lot.

**meta.json:** unchanged; the build log carries the burned counts per fire.

## Additions (round 5: area, `DATA_VERSION` 5)

**Source.** LA County Countywide Statistical Areas (CSA): layer 23, "Community Boundaries (CSA)", of
`public.gis.lacounty.gov/.../LACounty_Dynamic/Political_Boundaries/MapServer` (county eGIS, the
parcel shapes' host). 374 polygons: every city, the communities of Los Angeles, Long Beach and a few
other cities, and every unincorporated area. `fetch.py --only areas` checks the layer's name, gets
every feature in one request (refusing a short or truncated one) and writes `config.AREAS_FILE`.
The service credits the LA County Registrar-Recorder/County Clerk and states no license; it is public
county GIS on the same host as the parcel shapes. `Areas.load` refuses a file in which any name in
the special-case tables below no longer occurs (`areas.stale_keys`), so a county rename fails the
build instead of silently dropping a rule.

**Name** (`areas.display_name`). `LCITY` and `COMMUNITY` are stripped and `COMMUNITY` respelled
(`areas.SPELLING`: "Silverlake" → "Silver Lake", "View Park/Windsor Hills" →
"View Park-Windsor Hills", "Westhills" → "West Hills", …) and `LCITY` too (`areas.CITY_SPELLING`:
"La Cañada Flintridge", "City of Industry"). `taken` is every city CSA's city and community name. Then:
1. Unincorporated: `"Near {COMMUNITY}"` when `COMMUNITY` is taken (a county pocket named for a
   place it isn't in) and not in `areas.OWN_NAME` (Florence-Firestone, Angeles National Forest);
   `COMMUNITY` otherwise ("Altadena", "East Los Angeles"). The respelled "Westhills" and "West LA"
   pockets become "Near West Hills" and "Near West Los Angeles".
2. A city CSA with no community, or a Long Beach pier, water or breakwater: the city.
3. Long Beach's direction-named communities: `areas.LONG_BEACH` ("Eastside" → "East Long Beach").
4. `areas.LA_CITY`: LA's "Central" is "Historic South-Central, Los Angeles", and LA's part of
   Florence-Firestone is "Florence, Los Angeles" (the unincorporated rest keeps "Florence-Firestone").
5. A community containing its city's name: the community ("West Los Angeles").
6. "Downtown": `"Downtown {city}"`.
7. Otherwise `"{COMMUNITY}, {city}"` ("Leimert Park, Los Angeles").

356 distinct names; the longest is "San Francisquito Canyon/Bouquet Canyon".

**Assignment.**
- A parcel's area (`Parcel.area`, never a prop, so not in tiles or house records) is the CSA holding
  its center (`shapes.RegionIndex`, the same banded `shapes.Region` test the fire perimeters use).
  About 86 centers fall outside every CSA (beach lots, Catalina's Isthmus); they have none. There is
  no nearest-area fallback.
- A block face's area (`blocks.face_area`) is the most common area among its houses; on a tie, the
  tied area of the first house in address order. About 0.4% of faces (about 700 counting every
  roll row) straddle two areas, sometimes a city and an unincorporated area with different tax rates
  (Compton / East Rancho Dominguez, Altadena / Pasadena); the panel names only the majority. A later
  option is to name both when the minority is about 30% or more.

**Known limits.** The name says where a place is, not which jurisdiction taxes it. CSA lines and tax
rate area cities disagree for about 1,660 parcels, mostly vacant Antelope Valley land named
"Lancaster"; among houses, for example, some San Pedro condos in LA read "Rancho Palos Verdes" and
some unincorporated homes near Calabasas read "Calabasas". Unincorporated "North Lancaster",
"East Lancaster" and "East Covina" keep the county's names.

**Block field.** `area`: the face's area name. Left out when none, never null.

**Search entries.** `area` is the 4th field (index 3), before `blockKey`: an integer index into
`search/index.json`'s new `areas` (names by parcel count, most first, then by name), or null.
Putting it early keeps it from padding the trailing nulls of most entries.

**Site.** Entries are parsed in `js/entry.js` (shared by search.js and data.js). The block panel and the searched-parcel card show the area in one line under the title
(the card falls back to the city). The search suggestions keep the `"{address}, {City}"` label,
which is what the input shows on pick. Tour stops lose `place`: the block panel names the area.

**meta.json, tiles, cells:** unchanged.

## Additions (round 7: taxable value, `DATA_VERSION` 7)

**Prop.** `tv`: an integer, the record's `RollRecord.net_taxable`, the value the rate is applied to,
so `tax` is `round(tv × rate)`. Set by `parcels.from_record` on every parcel, after `tax`. It is
not a tile prop (`parcels.TILE_PROPS`); block house records carry it
(`blocks.HOUSE_PROPS`), burned lots included. Each county's adapter already fills `net_taxable` (LA:
`netTaxableValue`; SF: the sum in the SF table above), so nothing county-specific changes.

**Search entries.** `tv` is index 7 in a site shard (index 8 in a stage's `search.ndjson`, which
leads with `streetChars`), after `tax` and before `by`; null on an exempt
parcel, like `tax` and `by`. Every later field moves up one: `burned` is the 13th. Putting it
beside `tax` adds no null padding: an entry that has a tax has a `tv`. The shards grow by about
the width of one integer per entry. Search entries carry no `mkt`: only a house on no block face
would show it, and that is too few to pay for a field on every house.

**Site.** The block receipts read Tax set in / Taxable value / × Rate / = Tax on value / ÷ Size /
= Per sq ft, then "Est. worth" (the house's `mkt`, rounded, `format.worth`) apart from the sum,
left out for a house with no `mkt` (`nq`; burned lots are never on a receipt). Taxable value and
tax are whole dollars. The rate is `tax ÷ tv`, the house's own, to the fewest decimals (3 to 6)
that make taxable value × the shown rate round to the tax (`format.ratePct`); a house with
`tax` 0 (a rate area that lists no rate, or a value of a few dollars) has no rate line and is not compared per square foot. The estimate
is rounded to two significant figures ("~$310k", "~$1.6M", "~$34M"): a typical estimate misses
by 17-18%. On a 390 px phone a line holds about 23 characters, so a taxable value of $10 million
or more, or a tax of $1 million or more, drops under its label. The block table
adds Taxable value and Est. worth; the searched-parcel card adds Taxable value.

**Quality.** `quality.reason` gains the mirror of the `size` rule: a house under `SMALL_TIMES`
(0.5) times its comps' median size whose estimate is under `SMALL_VALUE` (0.5) of its own assessed
value gets `nq: "size"`, since Prop 13 keeps an assessment at or below market (its size on record
is part of the house, such as a guest house). Under 0.05% of houses; region quality counts change.

**meta.json, tiles, cells:** unchanged.

## Additions (round 8: estimate rules, `DATA_VERSION` 8)

**Minimum comps.** `config.COMPS_MIN` (5): a house priced from fewer recent sales within
`_nearest`'s reach (about 1.6 km) gets `nq: "comps"` from `quality.reason`, checked after
`"assessed"` and before `"size"` and `"built"`. `MarketEstimator.comps` returns the count with the
medians and `apply` keeps it as `Parcel.comp_count`. The non-market test still skips a sale with
fewer than `COMPS_K` neighbours, so a sparse-area transfer can be one of an estimate's 5 or more comps.

**One new buyer's tax.** A new buyer keeps the house's own exemptions:
`mktTax = round(max(0, mkt − (assessed − tv)) × rate)`, where `assessed − tv` is the homeowner's
$7,000 where the house has it, 0 otherwise, and is negative where fixtures are added. A recent sale
at market has `mkt` = its assessed value (land + improvements, before exemptions) and `mktTax` =
its `tax`, so its gap is exactly 0 and its share 100.

**Rate areas.** The LA stage counts roll rows whose `TaxRateArea` is missing from the TRA file and
stops when there are more than `config.UNKNOWN_TRA_MAX` (0); rows let through under a higher limit
use `DEFAULT_TRA`'s rate and are reported on stderr. `tra.load_rates` stops on an area row whose
rate isn't a number instead of skipping it.

**Block streets.** A block face's `street` is `parcels.street_name` of its first house (direction
and street, as addresses show them), kept as `Parcel.street`, never cut from the address, so a
fraction or unit no longer leaks into the header. House `addr` strings are unchanged.

**Measured effect** (2026-12-04, before the rebuild): LA loses an estimate on 1,063 houses and its
net gap falls 0.63% ($9.367B → $9.308B); SF loses none and its gap falls 0.43% ($996.9M →
$992.7M); the typical LA share goes 49% → 50%. 119 block streets change (LA 116, SF 3).

**meta.json:** `quality` gains `comps`. **Tiles, cells, search:** same fields.

## Additions (round 9: seven regions, `DATA_VERSION` 9)

**Region-scoped blocks.** The merge writes `site/data/blocks/<rg>/<zip>.json` (was
`blocks/<zip>.json`): San Bernardino shares four ZIPs with LA. The site names a block by
`<rg>/<key>` (`site/js/blockref.js`) in the store, the URL and tour links.

**Search entries** gain `rg` (index 3, before `area`): the region's index in `search/index.json`'s
new `regions`. A pick takes its region from it, never from its point.

**Feature ids** come from `counties.ID_BASE`; each new county has a parcel floor (`min_parcels`)
and a parcel number shape (`pid_shape`) for the deploy gate.

## Additions (round 10: accuracy, `DATA_VERSION` 10)

**Exemption state.** A parcel is exempt only when nothing on it is taxable (`exempt_state` above):
a partly exempt house (a disabled veteran's) is a house with its real tax, and its new buyer's tax
nets its own exemptions as before. `RollRecord.exempt_unknown` (default false) marks a parcel the
roll taxes but whose exemption it gives no amount for, or whose use is usually wholly exempt
(San Diego's 7xx institutional codes, San Joaquin's exemption codes other than the homeowner's).
Such a parcel, and one in a rate area that levies nothing, has `ex: "may"`, no `tax` or `tv`, and
stays out of the house set, `byKind`, cells' years and tax per sq ft. The map tip and parcel card
read "May be exempt".

**Years.** `RollRecord.imp_base_year` (default None; LA's `Roll_ImpBaseYear`). `by` is the shown
year and `Parcel.held_year` the value-weighted one (above): `billByYear`, `byKind.prePct`, cell
`by` and `pre`, and the block premium's old group read `held_year`. `boe.base_year_of(date)` turns a
dated change of ownership into its roll base year; every county that dates a sale uses it.

**Non-market test.** `CountyConfig.non_market_hox_share` (default 0, off): a recent base year
under it that holds the homeowner's exemption is not a sale at market, beside `non_market_share`.
`MarketEstimator.ratio` judges a sale against its nearest other sales when there are at least
`COMPS_MIN`; `is_non_market(ratio, hox)` applies both shares. `validation.non_market_ratios`
reports `hoxShare` and counts in `below` what the test drops.

**Comps.** Every comp lies within `config.COMPS_REACH_KM` (2.0) of the house. A house with no sale
in reach gets `comp_count` 0 and `nq: "comps"`, like one with 1 to 4.

**meta.json:** `quality` gains `fewComps` (houses still priced from fewer than `COMPS_K` sales).
The gate's `noEstimate` counts only `quality.REASONS`. **Tiles:** `ex` is `true` or `"may"`.
**Search entries** gain `ex` (index 14, last). **Blocks, cells:** same fields.
