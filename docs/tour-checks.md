# Tour checks, 2026-12-04

This file is not published (site/ is; docs/ is not), because it names single houses. The
published `site/content/README.md` points here.

Re-check each line against the block's Table view after every rebuild. Every stop below was
checked house by house on 2026-12-04 against `site/data/blocks/` of merged build 20261205T025057Z
(`DATA_VERSION` 10, roll-year base years), LA's again on 2026-12-05 after its reason codes; none has a burned lot. Place names: city for
incorporated cities, the LA Times Mapping L.A. neighborhood inside Los Angeles, the census place
for unincorporated View Park.

| # | Place | Block | What the line claims | Houses that carry it (2026 roll) |
|---|---|---|---|---|
| 1 | Manhattan Beach | `6th-st-400-even-90266` | Neighbors, many times apart | 11 houses. 440 (tax set 2021) pays $66,279. 420, 424, 428, 432, 436 (all 1975) pay $1,426 to $2,422. Per sq ft, 440 pays 14× the lowest (15.99 against 1.13). |
| 2 | View Park | `monteith-dr-3700-odd-90043` | Size does not set the tax | 10 houses. Largest is 3775 (2,578 sq ft, 1975): $1,396. Latest tax set is 3731 (2025, 2,088 sq ft, a partial-interest transfer, not a comp): $15,322. Without 3775, the next largest (2,539 sq ft, $11,616) still pays less. |
| 3 | Mount Washington | `sunny-heights-dr-1900-even-90065` | Same floor area, later sale pays many times more | The receipts show 1950 (set 2018, 2,362 sq ft, $14,795) against 1936 (set 1975, 2,362 sq ft, $1,544): same floor area. 1928 is a third 2,362 sq ft house (1975, $1,772), so the line still holds. The line names no build year or bedrooms, which differ (1964 vs 1965; 4 vs 3 bd). |
| 4 | Boyle Heights | `e-5th-st-3400-odd-90063` | Later dates mostly mean higher tax | 12 houses, tax set 1975 (three), 1983, 1995, 1997, 1998, 2003, 2015, 2017, 2020, 2024. Tax on value runs $426 to $11,104, rising with the year as a trend, not strictly (1983 $2,112 vs 1998 $1,716; 2017 $7,622 vs 2020 $6,519), hence "mostly". "This decade" holds through 2029. |
| 5 | Compton | `w-153rd-st-1400-odd-90220` | Newcomers carry the block | 14 houses. The three newest (2024, 2024, 2023) pay $29,964 together; the other eleven pay $22,416. |
| 6 | Santa Fe Springs | `danby-ave-9300-odd-90670` | A whole block frozen | 10 of 11 houses have tax set in 1975, 1976 or 1979. The block pays 22% of new-buyer tax. |
| 7 | Lancaster | `firenze-st-41700-even-93536` | Control: no gap | All 17 houses built 2004, tax set 2004 to 2024. The block pays 90% of new-buyer tax, 41% to 126% per house; 41734 (2024) is a partial-interest transfer, no longer a comp. |

Alternates if a stop is lost in a rebuild: `s-genesee-ave-3700-odd-90016` and
`range-view-ave-5000-odd-90042` (pick the neighborhood label; Range View can reuse the Boyle
Heights line).

## San Francisco (`site/content/sf/tour.json`), 2026-12-04

Every SF year is an estimate (`pipeline/counties/sf/base_year.py`), and "2007 or earlier" is the
floor, so no line names a sale or a year, and lines carry no figures (`tests/js` checks). Place names are the Planning Department's
Analysis Neighborhoods. SF has no burned lots.

| # | Place | Block | What the line claims | Houses that carry it (FY2026-27 roll) |
|---|---|---|---|---|
| 1 | Glen Park | `arbor-st-0-odd-94131` | Houses not reset in almost two decades (floor: 2007 or earlier, 19+ years on the 2026 roll) a few doors from recently reassessed houses paying many times more | 13 houses. 79 (tax set ~2024, 1,068 sq ft) pays $35,651; 73 (2007 or earlier, 865 sq ft) $1,003, 63 (2007 or earlier) $2,510 and 93 (2007 or earlier) $431. Houses reassessed 2022–25 pay $16,051 to $39,010; 37 (~2025) is a reassessment with no sale date on the roll, so the line says "reassessed", not "buyers". 83 is pending (no estimate). |
| 2 | Haight Ashbury | `belvedere-st-400-odd-94117` | Largest house pays far less than a newer buyer's house half its size | 13 houses. Largest is 425 (3,938 sq ft, 2007 or earlier): $1,293. 477 (~2017, 1,980 sq ft, 50% of 425's area): $53,523. |
| 3 | Potrero Hill | `rhode-island-st-500-odd-94107` | Same floor area, later tax set, many times more | 531 (~2020, 1,275 sq ft) $24,761 against 519 (2007 or earlier, 1,275 sq ft) $487. 513 is also 1,275 sq ft (2007 or earlier, $20,074), so the line says "the one whose tax was set later", not "the newer one pays more than the others". |
| 4 | Bernal Heights | `wool-st-100-odd-94110` | Three newest buyers pay more than all their neighbors combined | 12 houses. The three newest (~2022, ~2021, ~2021) pay $93,634 together; the other nine pay $40,054. |
| 5 | Inner Sunset | `15th-ave-1500-odd-94122` | No house reset in almost two decades (all 2007 or earlier); block pays a small share | All 15 houses (built 1977–78) read 2007 or earlier. The block pays 16% of new-buyer tax. |
| 6 | Lakeshore | `summit-way-0-even-94132` | Control: every tax set in the last ten years, about new-buyer tax | 12 houses, tax set ~2017 (five), ~2018 (four), ~2020, ~2023, ~2024. The block pays 102% of new-buyer tax. "The last ten years" holds through the FY2027-28 roll. |

Alternates: `putnam-st-200-even-94110` (Bernal Heights; check its $140 house before using it) and
`gold-mine-dr-400-odd-94131` (Glen Park, 88% of houses 2007 or earlier, 21% of new-buyer tax).

## San Diego County (`site/content/sd/tour.json`), 2026-12-04

Every SD year is an estimate (`pipeline/counties/sd/base_year.py`), "2000 or earlier" is the floor,
and the year display is an open decision, so no line names a year and only Beaumont's leans on one
(a base year of 2024, which is a priced comp). Lines carry no figures. Place names are SanGIS
cities and City of San Diego community plan areas. SD has no burned lots.

| # | Place | Block | What the line claims | Houses that carry it (2026 roll as of 2026-12-01) |
|---|---|---|---|---|
| 1 | Clairemont Mesa, San Diego | `moraga-ave-4100-odd-92117` | Four same-size houses, more than tenfold apart | Four at 1,109 sq ft: 4125 $719, 4173 $6,548, 4143 $7,680, 4191 $13,057 (18×). |
| 2 | La Mesa | `jackson-dr-6100-even-91942` | Houses of nearly the same size, more than ten times apart | 6132 (1,068 sq ft) $581 against 6136 (1,101 sq ft) $6,159 and 6144 (1,101 sq ft) $8,250. |
| 3 | La Jolla, San Diego | `beaumont-ave-5600-odd-92037` | A long-held house pays a small fraction of a smaller, recently bought one | 5641 (1,430 sq ft, 2000 or earlier) $1,792 against 5667 (1,197 sq ft, 2024, a comp) $24,644. 5661 (1,429 sq ft, $42,572) pays above its estimate, so the line doesn't lean on it. |
| 4 | Chula Vista | `date-st-300-odd-91911` | A house half the size of the largest pays more than any of them | 345 (924 sq ft) $9,266 and 375 (1,136 sq ft) $9,437 against the four 2,210 sq ft houses (379–385) at $4,422 to $6,310. |
| 5 | Escondido | `avenida-amorosa-3500-even-92029` | Three identical-size houses, modest to very large | Three at 2,693 sq ft: 3526 $1,010, 3514 $5,312, 3558 $19,357. |

The tour opens on the two blocks whose receipts' N× holds without their lowest house (Moraga
37× → 23×, Jackson 18× → 15×). On the others one house sits far below the next-lowest old-base
house, so the receipts' N× rests on it: Beaumont 24× → 7.3× (and its high receipt is 5661), Date
St 27× → 5.0× (353 at $0.37/sq ft against $2.00), Avenida Amorosa 22× → 4.3× ($0.38 against
$1.97). A value that low can be a restricted one (a Mills Act contract, say) rather than Prop 13:
check those houses against the Assessor before relying on the lines.

Dropped: `pentuckett-ave-1700-even-92104` (North Park), whose 46× rests on 1784 ($22,858
taxable, about $0.33/sq ft against $1.65 for the next-lowest; 9.1× without it). North Park has
many Mills Act houses; don't bring it back until 1784 is checked.

## Contra Costa County (`site/content/cc/tour.json`), 2026-12-04

Every CC year is an estimate (`pipeline/counties/cc/base_year.py`).

| # | Place | Block | What the line claims | Houses that carry it |
|---|---|---|---|---|
| 1 | Orinda | `moraga-via-0-even-94563` | One house still taxed on a seventies value (line reworded 2026-12-04: no "Prop 13" figure) | 64 Moraga Via (tax set 1975 or earlier, 2,346 sq ft) pays $1,906. The other 19 houses pay $7,166 to $35,114, base years 2006 to 2025, except one of the two 62 Moraga Via entries (no year, $9,062). |
| 2 | San Ramon | `sedgefield-ave-7300-odd-94583` | Largest house pays far less than a newer, half-size one | 7331 (2,732 sq ft, 1978) pays $2,855; 7383 (2023, 1,488 sq ft, 54%) pays $18,300. |
| 3 | Concord | `chestnut-ave-4000-odd-94519` | Same floor area, later tax many times more | Two at 1,060 sq ft: 4055 (1975 or earlier) $632, 4049 (2007) $7,456. |
| 4 | Richmond | `32nd-st-800-odd-94804` | Two houses recorded as small, tax set recently, pay nearly what the largest pays | 847 and 879 (2022, 923 and 910 sq ft) pay $12,578 and $12,538; 801 (2,738 sq ft, 2021) pays $12,906. Both small houses pay well over their estimate (172% and 166%), so their recorded size may be short; the line says "recorded as small". |
| 5 | Brentwood | `orfanos-ranch-dr-1900-odd-94513` | Control: no gap | 25 houses built 2021-22, base years 2022-2026; 1939 was deeded after the lien date (pending, no year), still in this decade. The block pays 93% of new-buyer tax. |

## Sonoma County (`site/content/son/tour.json`), 2026-12-04

Every Sonoma year is an estimate; "1988 or earlier" is the floor. Stops 1-3 rest on houses at the
floor.

| # | Block | Houses that carry it |
|---|---|---|
| 1 | `sherbrook-dr-3800-even-95404` | Three at 1989 or earlier: 3832 and 3836 (floor) pay $1,008 and $1,072, 3828 (1989) $3,867. Newer houses pay $5,486 to $11,506, the newest, 3800 (2024), $11,506. |
| 2 | `caldwell-st-100-even-95425` | 110 (1,925 sq ft, floor) pays $1,053; 118 (900 sq ft, 2003) $4,313. 114 shows no year. |
| 3 | `ramona-ln-1200-even-94954` | 1294 (floor) $632 against 1274 (2023) $7,557, both 1,200 sq ft. |
| 4 | `greens-dr-400-even-95448` | 400 (2022), 412 (2025) and 424 (2024) pay $57,615 together, against $53,910 for the other seven. 404 and 436 show no year; at $10,243 and $1,339 neither is a newer buyer. |
| 5 | `helene-ct-900-even-94928` | 7 of 10 houses are 1989 or earlier. The block pays 34% of new-buyer tax. |
| 6 | `soleil-way-2100-odd-95403` | 12 houses built 2017-2021. The block pays 106% of new-buyer tax, 92% to 132% per house. |

## San Joaquin County (`site/content/sj/tour.json`), 2026-12-04

Every SJ year is an estimate ("about"); "2008 or earlier" is the floor.

| # | Block | Houses that carry it |
|---|---|---|
| 1 | `e-seventh-st-1600-odd-95206` | The three smallest, all 893 sq ft: 1625 (2008 or earlier) pays $312; 1637 (~2012) $464; 1653 (~2023) $4,292. Line reworded 2026-12-04: the block has a second same-size trio (986 sq ft: 1601 and 1605 at 2008 or earlier, 1609 ~2009), where the latest pays least, so the line names the smallest. |
| 2 | `coral-ct-1000-odd-95336` | 1073 (1,548 sq ft, 2008 or earlier) pays $891; 1033 (~2021, 853 sq ft) $4,196. |
| 3 | `e-eleventh-st-2100-even-95206` | The three newest (~2022, ~2022, ~2018) pay $12,335; the other seven $4,470. |
| 4 | `sonora-av-400-even-95240` | All 8 houses read 2008 or earlier. The block pays 32% of new-buyer tax. |
| 5 | `workman-av-3200-even-95330` | 10 houses built 2025, tax set 2025 (nine) and 2026. The block pays 100% of new-buyer tax. |

## San Bernardino County (`site/content/sb/tour.json`), 2026-12-04

Years are the roll's. Two lines were reworded on 2026-12-04 to meet the tour rules (no figures,
12-20 words): "seventies values" for "1975 values" and "first assessed lately".

| # | Place | Block | Houses that carry it |
|---|---|---|---|
| 1 | Chino | `lincoln-ave-4800-odd-91710` | 4833 (1975, 1,100 sq ft) pays $594 and 4861 (1975, 1,092 sq ft) $532; same-size 4815 (2017, 1,100) $4,885, 4887 (2017, 1,100) $5,318, 4879 (2015, 1,092) $4,682 and 4823 (2024, 1,092) $6,991. |
| 2 | Redlands | `robinhood-ln-800-odd-92373` | The two longest held, 843 (1975) and 847 (1977), pay $837 and $1,451; the recent buyers 819 and 827 (2023) and 835 (2025) pay $7,932 to $8,644. |
| 3 | Ontario | `e-harvard-pl-900-odd-91764` | The biggest, 915 (2,573 sq ft, 2001), pays $3,657; 925 (2018, 944 sq ft) pays $4,370 and 949 (2021, 1,207 sq ft) $6,067. 903 (2022, 1,256 sq ft) pays $2,268, so the line says "two". |
| 4 | Hesperia | `hercules-st-14100-even-92345` | 10 houses; nine built 2022-23 with tax set 2022-23 pay $5,312 to $6,508. 14128 (built 2008, tax set 2016) pays $3,312. The block pays 105% of new-buyer tax. |
