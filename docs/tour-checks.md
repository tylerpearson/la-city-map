# Tour checks, 2026-11-30

This file is not published (site/ is; docs/ is not), because it names single houses. The
published `site/content/README.md` points here.

Re-check each line against the block's Table view after every rebuild. Place names: city for
incorporated cities, the LA Times Mapping L.A. neighborhood inside Los Angeles, the census place
for unincorporated View Park.

| # | Place | Block | What the line claims | Houses that carry it (2026 roll) |
|---|---|---|---|---|
| 1 | Manhattan Beach | `6th-st-400-even-90266` | Neighbors, many times apart | 11 houses. 440 (tax set 2021) pays $66,279. 420, 424, 428, 432, 436 (all 1975) pay $1,426 to $2,422. Per sq ft, 440 pays 14.2× the lowest. |
| 2 | View Park | `monteith-dr-3700-odd-90043` | Size does not set the tax | 10 houses. Largest is 3775 (2,578 sq ft, 1975): $1,396. Newest buyer is 3731 (2025, 2,088 sq ft): $15,322. Without 3775, the next largest (2,539 sq ft, $11,616) still pays less. |
| 3 | Mount Washington | `sunny-heights-dr-1900-even-90065` | Same floor area, later sale pays many times more | The receipts show 1950 (set 2018, 2,362 sq ft, $14,795) against 1936 (set 1975, 2,362 sq ft, $1,544): same floor area. The line names no build year or bedrooms, which differ (1964 vs 1965; 4 vs 3 bd). |
| 4 | Boyle Heights | `e-5th-st-3400-odd-90063` | Later dates mostly mean higher tax | 12 houses, tax set 1975 (three), 1983, 1995, 1997, 1998, 2003, 2015, 2017, 2020, 2024. Tax on value runs $426 to $11,104, rising with the year as a trend, not strictly (1983 $2,112 vs 1998 $1,716; 2017 $7,622 vs 2020 $6,519), hence "mostly". "This decade" holds through 2029. |
| 5 | Compton | `w-153rd-st-1400-odd-90220` | Newcomers carry the block | 14 houses. The three newest (2024, 2024, 2023) pay $29,964 together; the other eleven pay $22,416. |
| 6 | Santa Fe Springs | `danby-ave-9300-odd-90670` | A whole block frozen | 10 of 11 houses have tax set in 1975, 1976 or 1979. The block pays 22% of new-buyer tax. |
| 7 | Lancaster | `firenze-st-41700-even-93536` | Control: no gap | All 16 houses built 2004, tax set 2004 to 2024. The block pays 99% of new-buyer tax (about 97% after the data-quality rebuild). |

Alternates if a stop is lost in a rebuild: `s-genesee-ave-3700-odd-90016` and
`range-view-ave-5000-odd-90042` (pick the neighborhood label; Range View can reuse the Boyle
Heights line).

## San Francisco (`site/content/sf/tour.json`), 2026-11-30

Every SF year is an estimate (`pipeline/counties/sf/base_year.py`), and "2007 or earlier" is the
floor, so no line names a sale or a year, and lines carry no figures (`tests/js` checks). Place names are the Planning Department's
Analysis Neighborhoods. SF has no burned lots.

| # | Place | Block | What the line claims | Houses that carry it (FY2026-27 roll) |
|---|---|---|---|---|
| 1 | Glen Park | `arbor-st-0-odd-94131` | Houses not reset in almost two decades (floor: 2007 or earlier, 19+ years on the 2026 roll) a few doors from recently reassessed houses paying many times more | 13 houses. 79 (tax set ~2024, 1,068 sq ft) pays $35,651; 73 (2007 or earlier, 865 sq ft) $1,003 and 63 (2007 or earlier) $2,510. Houses reassessed 2023–25 pay $16,051 to $35,651; 37 (~2025) is a reassessment with no sale date on the roll, so the line says "reassessed", not "buyers". |
| 2 | Haight Ashbury | `belvedere-st-400-odd-94117` | Largest house pays far less than a newer buyer's house half its size | 13 houses. Largest is 425 (3,938 sq ft, 2007 or earlier): $1,293. 477 (~2017, 1,980 sq ft, 50% of 425's area): $53,523. |
| 3 | Potrero Hill | `rhode-island-st-500-odd-94107` | Same floor area, later tax set, many times more | 531 (~2020, 1,275 sq ft) $24,761 against 519 (2007 or earlier, 1,275 sq ft) $487. 513 is also 1,275 sq ft (2007 or earlier, $20,074), so the line says "the one whose tax was set later", not "the newer one pays more than the others". |
| 4 | Bernal Heights | `wool-st-100-odd-94110` | Three newest buyers pay more than all their neighbors combined | 12 houses. The three newest (~2022, ~2021, ~2021) pay $93,634 together; the other nine pay $40,054. |
| 5 | Inner Sunset | `15th-ave-1500-odd-94122` | No house reset in almost two decades (all 2007 or earlier); block pays a small share | All 15 houses (built 1977–78) read 2007 or earlier. The block pays 15% of new-buyer tax. |
| 6 | Lakeshore | `summit-way-0-even-94132` | Control: every tax set in the last ten years, about new-buyer tax | 12 houses, tax set ~2017 (nine), ~2020, ~2023 (two). The block pays 102% of new-buyer tax. "The last ten years" holds through the FY2027-28 roll. |

Alternates: `putnam-st-200-even-94110` (Bernal Heights; check its $140 house before using it) and
`gold-mine-dr-400-odd-94131` (Glen Park, 88% of houses 2007 or earlier, 21% of new-buyer tax).

## San Diego County (`site/content/sd/tour.json`), 2026-12-04

Every SD year is an estimate (`pipeline/counties/sd/base_year.py`), "2000 or earlier" is the floor,
and the year display is an open decision, so no line names a year and only Beaumont's leans on one
(a base year of 2024, which is a priced comp). Lines carry no figures. Place names are SanGIS
cities and City of San Diego community plan areas. SD has no burned lots. Checked against
`data/build/sd/blocks/` of stage 20261204T231631Z.

| # | Place | Block | What the line claims | Houses that carry it (2026 roll as of 2026-12-01) |
|---|---|---|---|---|
| 1 | Clairemont Mesa, San Diego | `moraga-ave-4100-odd-92117` | Four same-size houses, more than tenfold apart | Four at 1,109 sq ft: 4125 $719, 4173 $6,548, 4143 $7,680, 4191 $13,057 (18×). |
| 2 | La Mesa | `jackson-dr-6100-even-91942` | Houses of nearly the same size, more than ten times apart | 6132 (1,068 sq ft) $581 against 6136 (1,101 sq ft) $6,159 and 6144 (1,101 sq ft) $8,250. |
| 3 | La Jolla, San Diego | `beaumont-ave-5600-odd-92037` | A long-held house pays a small fraction of a smaller, recently bought one | 5641 (1,430 sq ft, 2000 or earlier) $1,792 against 5667 (1,197 sq ft, 2024, a comp) $24,644. 5661 (1,429 sq ft, $42,572) pays above its estimate, so the line doesn't lean on it. |
| 4 | Chula Vista | `date-st-300-odd-91911` | A house half the size of the largest pays more than any of them | 345 (924 sq ft) $9,266 and 375 (1,136 sq ft) $9,437 against the four 2,210 sq ft houses (379–385) at $4,422 to $6,310. |
| 5 | Escondido | `avenida-amorosa-3500-even-92029` | Three identical-size houses, modest to very large | Three at 2,693 sq ft: 3526 $1,010, 3514 $5,312, 3558 $19,357. |

The tour opens on the two blocks whose receipts' N× holds without their lowest house (Moraga
37× → 22×, Jackson 18× → 15×). On the others one house sits far below the next-lowest old-base
house, so the receipts' N× rests on it: Beaumont 24× → 7.3× (and its high receipt is 5661), Date
St 27× → 5.0× (353 at $0.37/sq ft against $2.00), Avenida Amorosa 23× → 4.3× ($0.38 against
$1.97). A value that low can be a restricted one (a Mills Act contract, say) rather than Prop 13:
check those houses against the Assessor before relying on the lines.

Dropped: `pentuckett-ave-1700-even-92104` (North Park), whose 46× rests on 1784 ($22,858
taxable, about $0.33/sq ft against $1.65 for the next-lowest; 9.1× without it). North Park has
many Mills Act houses; don't bring it back until 1784 is checked.
