# Which California counties can go on the Prop 13 map

Researched December 4, 2026. Where a second check overturned a finding, this report uses the checked version.

## 1. Short answer

**What a county needs:** each house's assessed value and outline, its square footage (for the new-buyer $/sq ft estimate), some way to work out its base year, and the tax rates.

**No new county has a published base year.** San Bernardino, already in progress, is the only one, and it stays the easiest add. Every county below needs the base year estimated.

**Ranked by houses covered × how ready the data is:**

1. **Sonoma (about 95–117k single-family homes).** Everything is in one free layer: value, sq ft (99.7% filled), homeowner exemption and the last two priced sales. Sale dates go back to 1988, and in a sample 87% of sold homes matched sale price × 2%/yr within 10%. Gaps: about 18% of homes have no sale on record, and the tax rate book needs a request. The layer's description includes boilerplate about some attributes being "internal use ONLY", so confirm with the Assessor-Recorder (CRA) before launch.
2. **San Joaquin (about 180–215k).** This is the biggest fully free county: one layer with value, sq ft (99.9% filled), use code, the homeowners' exemption code and the tax rate area (TRA). The 2026-27 rate book is free. Weakness: there is no sale or deed date at all, so the base year has to come from the same value-fit model being built for San Diego. Start yearly snapshots now.
3. **Sacramento (large; single-family count not checked).** The full roll is free by email request. Its VALUE_DT field may be the base year itself, which would make it the best "estimate" county. Send the request now.
4. **Monterey (about 71k).** It is free and the license allows display. The deed date can stand in for the base year. Sq ft covers only about 66% of homes, and there is no exemption flag. The county website blocks scripts, so download the rate book by hand.
5. **El Dorado (about 60k).** Free: value, sq ft (99.8%), homeowner exemption and the deed number (use only the "R" series as the transfer year). The rate PDF exists but has not been read.
6. **Nevada County (about 42k).** Free: value, sq ft and exemption are clean. There is no transfer date, so year built is only a lower bound and the base year needs the value-fit model. The rate table has not been found.
7. **Tulare (about 109k).** A free layer has value, exemption, tax rate area and deed date, but no sq ft. The Assessor charges $10 per house for characteristics, so ask for a bulk price. This could become #3 once sq ft is in hand.
8. **Fresno (about 180–210k, estimated).** Values and shapes are free. Sq ft and base year cost $15,492, sold only as one county-wide file. This is the biggest county that a purchase alone can unlock.

**Cheap purchases worth asking about first, before paying:** Kern ($220; sq ft not seen in the data), Shasta ($480), San Mateo ($610–915), Trinity ($750), Stanislaus ($775, but publishing needs written consent from the Assessor). In each case, ask for the record layout before buying.

**Skip for now:**
- Ventura: its terms forbid posting.
- Alpine, Modoc, Sierra, Mono, Inyo, Mariposa and other tiny counties: too few houses.
- Lake (about 32k homes): it is free and has a good transfer date, but no sq ft.
- Inyo: same problem, no sq ft, and only about 3.7k homes.

## 2. All 58 counties

**How to read the Status column:**
- **estimate:** free data works, but the base year must be estimated.
- **purchase:** the key fields are only in a paid file.
- **records request:** the data has to be asked for from the Assessor.

"Doc date" means the date of the last recorded deed or document. "Value-fit" means modeling the base year from today's value.

| County | Status | Base year path | Sq ft | Cost / terms | Key source |
|---|---|---|---|---|---|
| Los Angeles | live | — | — | — | — |
| San Francisco | live | — | — | — | — |
| San Diego | in progress | Estimated: doc date plus value-fit (weak for long-held homes) | Yes, free | Free; SanGIS end-user agreement | geo.sandag.org Hosted/Parcels |
| San Bernardino | in progress | **Published** BaseYear field | Yes | Free; disclaimer only | arc.sbcounty.gov/property-information |
| Contra Costa | in progress | Doc date plus value-fit (11–16% of deeds were not reassessed) | Yes | Free; layer may lose fields soon, so snapshot it now | gis.cccounty.us CCMAP/Assessment_Parcels |
| Sonoma | estimate | Last priced sale (1988 on); about 18% have none | Yes, 99.7% | Free; credit "County of Sonoma"; confirm the "internal use" wording | socogis…/CRAPublic/ParcelsPublic |
| San Joaquin | estimate | None: value-fit or own snapshots | Yes, 99.9% | Free; as-is terms | services2.arcgis.com/GQhSReJEO6f7tsvy/…/Parcels |
| Monterey | estimate | Doc date | About 66% | Free; as-is license, no display ban | maps.co.monterey.ca.us Land_Records |
| El Dorado | estimate | Doc number (R series) | Yes, 99.8% | Free; no license stated | gis.eldoradocounty.ca.gov Property/Parcel |
| Nevada | estimate | None: year built or value-fit | Yes, 98% | Free; terms unclear | maps.nevadacountyca.gov …/MapServer/200 |
| Alameda | estimate | 8 free annual rolls: detect value jumps | Paid only (about $20k) | Free rolls; no license | services5.arcgis.com/ROBnTHSNjoZ2Wm1P |
| Lake | estimate (no sq ft) | Last transfer date (good) | **No** | Free; Cloudflare challenge on bulk pulls | gis.lakecountyca.gov Parcels/MapServer/0 |
| Inyo | estimate (no sq ft) | Sale date on 51% of homes | **No** (footprints only) | Free; drop owner fields | gis.inyo.gov Parcels_by_Tax_Rate_Area |
| Amador | estimate | Transfer history (noisy) | Yes | Free; but up to 5 unlabeled value rows per parcel | services9…/ParcelData_Public |
| Sacramento | records request (free) | VALUE_DT may be the base year | Unverified | Free roll by email; turnaround unknown | assessor.saccounty.gov fee schedule |
| Orange | records request | — | — | Records request | — |
| Tulare | records request | Doc date | **No**: $10 per house from Assessor | Free layer; unofficial-looking host | services2…bYBANhmQGwSSLC0l/Public_Parcels |
| Humboldt | records request | None | 44% (free LIS file) | Values need a request | humboldtgov.org/2495 |
| Del Norte | records request | None | No | Free 2024 values; email Assessor-Data@co.del-norte.ca.us | services3…/Parcels_20241105 |
| Yolo | records request | None | No | Free values and TRA rates | gis.yolocounty.gov Parcels_Public |
| Mendocino | records request | Transfer date in a 2023 third-party copy only | No | Free shapes only | services5…/Parcels_Public_ |
| Napa | records request | None | Footprints only | Price unknown; assessor@countyofnapa.org | gis.napacounty.gov Parcels_Public |
| Marin | records request | None | No | Unknown; site blocks scripts | services6…/Parcels |
| Santa Barbara | records request | Transfer date (per-parcel page only) | Per-parcel page only | "Characteristics for purchase", price unknown | sbcvote.com assessor |
| San Benito | records request | None | No | Unknown | services2…/Open_Data_Parcels |
| Merced | records request | $180 transfer list | Probably the $5,000/yr product | $500 extended roll | countyofmerced.com/210 |
| Imperial | records request | None | No | Phone request only | assessor.imperialcounty.org |
| Mono | records request | None | No | Free shapes; roll price unknown | gis.mono.ca.gov Cadastral |
| Sutter | records request | None | No | Unknown | sutter.gov assessor |
| Yuba | records request | None | No | "May be purchased", no price | yuba.gov assessor |
| Butte | records request | None | No | Unknown | services.arcgis.com/3t3QfTXFRFX44zo8 |
| Tehama | records request | None | No | Unknown | tehama.gov assessor |
| Plumas | records request | None | No | Staff-time fees | plumascounty.us/2192 |
| Lassen | records request | None | Per-parcel only | Free rate PDFs; roll by request | lassencounty.gov/180 |
| Tuolumne | records request | None | No | Free shapes only | services3…afQpMaliVrwHS7Ud |
| Mariposa | records request | Sales stop in Oct 2023 | Modeled (FEMA estimates) | Free but stale (2023) | services2…wEula7SYiezXcdRv |
| Alpine | records request | None | No | Counter service only | alpinecountyca.gov/95 |
| Siskiyou | records request | None | Per-parcel request form | ParcelQuest quote | services3…/Siskiyou_Parcels_Public |
| Fresno | purchase | Paid Base Year field, or 5 free rolls for jumps | Paid | **$15,492** characteristics file; free rolls and shapes | fresnocountyca.gov Assessment-Roll |
| Kern | purchase | Buy archived rolls and detect jumps | Not seen | **$220** GIS dataset (price via search summary) | kerncounty.com GIS data |
| Placer | purchase | None free | No | Request For Data; price unknown | services6…/Public_Parcels |
| San Mateo | purchase | Sales history file | Unverified | **$610–915** | smcacre.gov assessment-data-fees |
| Santa Clara | purchase | Sales file plus earlier rolls | Yes | **$3,070+**; no reposting "in the form received" | asr.santaclaracounty.gov bulk-data |
| Santa Cruz | purchase | Transfer list (2014 on) | Paid file | Prices unposted; mail-in form | assessor.santacruzcountyca.gov BulkDataPurchases |
| San Luis Obispo | purchase | Unknown | Unknown | **$1,500 / $2,000** roll; shapes licensed via ParcelQuest | slocounty.ca.gov Schedule B |
| Stanislaus | purchase | Sales file / doc date | Likely in roll | **$375 + $400**; characteristics $15.5k–25.5k; **consent needed to publish** | stancounty.com/assessor |
| Solano | purchase | Unknown | Unknown | Vendor about $250; no county product found | regis.solanocounty.com |
| Shasta | purchase | Doc date (free layer) | Unknown | **$480** roll (via search snippet) | gis.shastacounty.gov OpenData |
| Madera | purchase | Unknown | Unknown | **$1,750–2,000** roll + $250 | maderacounty.com fee schedule |
| Kings | purchase | Subscription has history | Unknown | Subscription, price unposted | countyofkingsca.gov assessor |
| Trinity | purchase | None | Unknown | **$750** roll; free values are from 2024 | trinitycounty.org/638 |
| Colusa | purchase | None | No (needs ParcelQuest) | ParcelQuest quote; roll by request | services5…/Colusa_County_Tax_Parcels |
| Calaveras | purchase | None | No | Free values are 2023 only; price unknown | gisportal.calaverascounty.gov PARCELS |
| Glenn | purchase | None | No | ParcelQuest or vendor | countyofglenn.net |
| Modoc | purchase | ParcelQuest sales | ParcelQuest | Custom quote; $300 shapes | parcelquest.com |
| Sierra | purchase | None | No | **$500** shapes only | sierracounty.ca.gov/153 |
| Riverside | unclear | PRIME_BASE_YEAR field (may be stale since 2023) | Unknown | "Public Use", but scripted access is blocked | gis.countyofriverside.us OpenData/Assessor |
| Ventura | not workable | — | — | Terms forbid posting | — |

## 3. Paid and records-request options with prices

| County | What to buy or request | Price | Gets you | Check before paying |
|---|---|---|---|---|
| Fresno | Property Characteristics file | $15,491.85 (whole county only) | Sq ft, use code, units, base year | Whether "Area" means living area; redistribution terms |
| Kern | Assessor GIS dataset (plus archives back to 2004) | $220; vendor kerndata.com sells extracts at $350 | Values, use code, exemption, TRA | Whether it has sq ft (none seen); the price came from a search summary, so call 661-868-6400 |
| Shasta | Secured roll file | $480 | Values | Sq ft and use code |
| San Mateo | Roll plus sales history | $610–915 | Values and sales | Record layouts; license terms |
| Trinity | Secured roll file | $750 | Current values | Sq ft and base year |
| Stanislaus | Secured roll ($375) plus sales ($400); characteristics $15.5k–25.5k | $775 and up | Values, sq ft (probably), HOX, sales | **Written consent to publish** |
| Merced | Extended roll ($500), transfer list ($180), characteristics ($5,000/yr) | $680–5,680 | Values, exemption, transfers | The 2023 fee list may be out of date |
| Madera | Secured roll plus GIS base file | about $2,000–2,250 | Values (fields unknown) | Whole layout |
| San Luis Obispo | Roll with use codes | $2,000 | Values (fields unknown) | Sq ft; shapes license (ParcelQuest) |
| Santa Clara | Master file ($2,485) plus sales ($585) | $3,070+ | Values, use codes, sales | Fine for derived figures, not raw reposting |
| Alameda | Characteristics file | about $20k | Sq ft | — |
| Tulare | Residential characteristics | $10 per house (about $1.1M at list price) | Sq ft, year built | Ask for a bulk price |
| Sierra | Shapefiles | $500 | Shapes only | — |
| Santa Cruz, Kings, Placer, Colusa, Napa, Santa Barbara | Roll and characteristics | Unposted | — | Ask for prices |
| Sacramento, Orange, Del Norte, Humboldt, Yolo, Marin, Lassen and other small counties | Public Records Act or data request | Free to unknown | Roll; sometimes characteristics | Sq ft may be refused (the Assessor may withhold characteristics) |
| Any county | ParcelQuest bulk | Custom quote | Values, sq ft, sales | Copyright and redistribution terms |
| Any county | ReportAllUSA / Land Records | $175–300 | Shapes plus some values | Usually no sq ft or base year; terms unknown |

## 4. What is uncertain

- **Base year everywhere:** outside San Bernardino, every county above relies on deed dates, sale dates or value-fit modeling. Deed dates include transfers that did not reset the value (trusts, spouses, parent-child), so each county needs the value-fit check. Accuracy has been tested on sample data only in Sonoma.
- **Terms for showing per-house figures:** these are unstated almost everywhere. Only Ventura (forbids posting) and Stanislaus (needs consent) are explicit. Ask the Sonoma Assessor-Recorder (CRA) about its "internal use" wording before launch.
- **Tax rate books:** not found or not read for Sonoma (debt rates), Nevada, Monterey, El Dorado, Inyo, Amador, Kern and several small counties. Fallback: 1% plus an estimated add-on for voter-approved debt.
- **Paid file contents:** for most purchases (Kern, Shasta, Trinity, Madera, San Luis Obispo, Merced) it is unknown whether the file has sq ft or a sale date. Get the record layout first.
- **Blocked county sites:** many county sites (Marin, Solano, Placer, Kings, Madera, Sutter, Glenn and others) returned 403 errors to scripts. Prices and fields there come from search snippets and are worth checking once in a browser.
- **Free layers that may change or vanish:** Contra Costa (fields to be hidden), Tulare (an unofficial-looking host with editing enabled) and Lake (bot challenge). Snapshot any county you plan to use now.
- **Sacramento's VALUE_DT:** if it turns out to be the base year, Sacramento moves to the top of the list.
- **Single-family counts:** several are estimates (Fresno, Kern, Sacramento, Napa, Marin, Solano, Stanislaus and the small counties).

