# Journalist's review: the stories in the LA County Prop 13 data

This review reads the 2026 roll as a data reporter would. It asks what is new, what is true and what could
embarrass us if we published it. Every number below was recomputed from the raw roll and checked against the
site's files. Owner names and AINs are not used anywhere.

## How the numbers were made

- **Base table.** I re-ran the pipeline's own record builder and market estimator, read-only, over
  `data/raw/county.sqlite`. That gave one row per roll parcel with the city (`TaxRateArea_CITY`), use code,
  land and improvement values, homeowner's exemption (HOX), rate and the site's `mkt`, `mktTax` and `gap`.
  - The rebuild skips the shape filter, so it matches `meta.json` to within 0.1%: 1,340,841 houses with an
    estimate against 1,341,468, and a $9.240B gap against $9.233B.
- **Tracts.** Houses are placed in ACS tracts with `pipeline/fairness.py`'s point-in-polygon index, using the
  roll's parcel centers. Only tracts with 50 or more houses are used, and only tracts whose income or 65+ flag
  is reliable (`incomeOk`, `seniorOk`).
- **Blocks.** Block faces come from `site/data/blocks/*.json`. I dropped 3,536 faces that mix N/S or E/W
  halves of a street (a face is mixed when its addresses carry more than one direction token).
- **Scripts.** Copies of the scripts (`build_table.py`, `a1.py` to `a10.py`) are in the session notes folder,
  `…/side-session-notes/local_d24a9062-…/journalist-review-scripts/`. They are not in the repo.
  - To run them: `python3 -I build_table.py table.pkl` (about 1 minute), then `python3 -I aN.py table.pkl`.
- **Definitions.**
  - **Break or gap:** new buyer's tax minus current tax, as on the site.
  - **Discount:** 1 − (sum of current tax ÷ sum of new buyer's tax).

---

## 1. Story angles, ranked

### 1. "Same street, 12 times the bill": newcomers in South LA and the Eastside pay the most relative to their neighbors

**Nut graf.** Across LA County, a house bought since 2024 pays about 5.8 times as much tax per square foot as
a house whose tax was set before 1990. That ratio is highest in the historically Black and Latino
working-class neighborhoods that prices have hit hardest:
- 12–14× in West Adams, Jefferson Park, Mid-City, Hyde Park and Compton;
- about 2× in Palmdale and Lancaster.

Prop 13's split between old and new owners is sharpest where longtime owners have the least cushion. Those
owners are also most likely to be sitting on a paper fortune.

**Key numbers.** These are medians of `tpsf` for houses with base year 2024+, divided by medians for base years
before 1990, by ZIP. A ZIP needs at least 100 old and 50 new houses (`a8.py`).

| ZIP | Area | Newcomer ÷ longtime, $/sq ft | Longtime $/sq ft | Newcomer $/sq ft |
|---|---|---|---|---|
| 90007 | South LA, near USC | 14.0× | $0.49 | $6.84 |
| 90016 | West Adams / Jefferson Park | 13.7× | $0.69 | $9.45 |
| 90019 | Mid-City | 13.5× | $0.71 | $9.60 |
| 90062 | Hyde Park area | 12.4× | $0.53 | $6.59 |
| 90220 | Compton | 12.4× | $0.66 | $8.17 |
| 90063 | City Terrace / East LA | 12.0× | $0.64 | $7.69 |
| 90031 | Lincoln Heights | 11.9× | $0.71 | $8.43 |
| (county) | | 5.8× | | |
| 93551 | Palmdale | 2.2× | $1.52 | $3.29 |
| 93536 | Lancaster | 2.3× | $1.37 | $3.18 |

- **Appreciation in the gentrifying tracts.**
  - Method: in each tract, the median ratio of estimated market value to taxable value for houses whose tax
    was set in 1998–2002.
  - Northeast LA leads: 11 of the top 25 tracts are in 90042 (Highland Park), at 4.5–5.7×. 90065, 90026 and
    90016 follow.
- **"Gentrifying" tracts vs stable affluent ones.**
  - Gentrifying: top-fifth appreciation (3.22× or more) and below-median income (under $91,662). 272 tracts,
    101,791 houses.
  - Stable affluent: bottom 40% appreciation and top 40% income. 436 tracts.

| | Gentrifying | Stable affluent |
|---|---|---|
| Mean break per house | $5,307 | $7,582 |
| Discount | 53% | 43% |
| Break per house ÷ tract median household income | 7.8% | 5.6% |

**Why it matters.**
- It is the human version of the site's premise. It also cuts both ways:
  - Prop 13 has kept many longtime Black and Latino owners from being taxed out.
  - It also makes the newcomer, often a young family or an investor flipping the house, carry the
    neighborhood's share of the bill.
- It sets up the Prop 19 (2021) question: those owners' heirs lose the base year unless they move in.

**Who to call.**
- Longtime homeowner associations in West Adams, View Park or Compton.
- Tenant and anti-displacement groups (SAJE, community land trusts).
- A UCLA Lewis Center or USC Lusk Center housing economist.
- Recent buyers, found through block clubs, never through the roll.
- An LA County Assessor spokesperson on Prop 19 reassessments since 2021.

**Caveats that could sink it.**
- **Flips.** Recent buyers often buy remodeled or expanded houses. Per square foot only partly controls for
  that, since lots and ADUs aren't in `SQFTmain`. (See Dalton Ave 90062: one 2025 house is taxed at $35,077
  on 1,224 sq ft, which is almost certainly an ADU or lot effect.)
- **Base year isn't purchase year.** It also moves with heirs (Prop 58 before 2021) and with transfers by
  people 55 and over.
- **Flat charges are excluded.** Real bills for 1975-base houses are a few hundred dollars higher, which
  shrinks the ratios at the bottom. Report "at least" and state that the figure is the ad valorem tax only.

### 2. A third of the break goes to houses where no owner claims to live

**Nut graf.** Prop 13 is defended as protection for homeowners in their homes. Yet $3.42 billion of the
$9.24 billion yearly break, 37%, goes to houses that claim no homeowner's exemption. Among houses whose tax was
set before 1990, 74,376 have no exemption and draw $820 million a year. Many are likely inherited rentals: Prop
58 let children keep a parent's base on rental houses until Prop 19 ended that in 2021.

**Key numbers** (`a1.py`). These cover houses with an estimate. "HOX" means `Roll_HomeOwnersExemp > 0`.
- **Overall.**
  - HOX: 666,580 houses, $5.82B, mean $8,734.
  - No HOX: 674,261 houses, $3.42B, mean $5,069.
- **Pre-1990 base.**
  - HOX: 210,042 houses, $2.62B. This is the classic beneficiary, at 28% of the whole break.
  - No HOX: 74,376 houses, $0.82B, mean $10,991.
- **Most pre-1990 houses with no HOX are in LA city:** 24,172 houses, $296M. Unincorporated areas follow at
  $78M, then Long Beach ($33M), Beverly Hills ($27M, 368 houses) and Malibu (38% of its pre-1990 houses have
  no HOX).
- **HOX rate by base year.** 75% for 1975, 61% for 2000, about 30–37% for 2012–2023, 21% for 2024 and 6% for 2025.

**Why it matters.** It tests the "keep grandma in her home" defense with numbers. It is also the live policy
fight: Prop 19's inheritance rules, and whether investor-owned single-family rentals should get Prop 13
treatment.

**Who to call.**
- The Assessor's exemptions division.
- LAO (it analyzed Prop 19).
- Howard Jarvis Taxpayers Association, for the defense.
- California Tax Reform Association or Evolve California, for the critique.
- A single-family-rental investor trade group.

**Caveats that could sink it. This is the big one.**
- **No HOX doesn't mean landlord.** The roll's HOX count, 891,183 parcels of every kind, matches the county's
  published figure of about 891,000 (2023). But ACS counts 1,567,983 owner-occupied households, so roughly 40%
  of owner-occupiers don't claim the $7,000 exemption, worth about $80 a year.
  - The county has publicized "$35 million in unclaimed" exemption savings.
- **Recent buyers' claims lag badly** (6% for 2025). For base years since 2010, "no HOX" overstates
  non-occupancy the most.
- **The pre-1990 cut is more robust.** 75% of those owners do claim. Lead with "74,000 long-held houses with
  no homeowner's exemption", not with "half of houses are rentals".
- Second homes, trusts and owners in care homes also show up as "no HOX".

### 3. The age gap: same income, twice the break

**Nut graf.** In neighborhoods where older owners dominate, the average house gets nearly twice the break of
houses where younger owners dominate, even though household incomes are the same. Prop 13 moves money by age
more cleanly than by income.

**Key numbers** (`a4.py`). Tracts are split into fifths by `senior65Pct`, the share of owner households headed
by someone 65+. Only tracts flagged `seniorOk` with 50+ houses are used: 1,548 tracts.

| 65+ share of owners | Houses | Mean break | Pre-1990 share | Median tract income | Share of county break |
|---|---|---|---|---|---|
| 8–27% | 232,750 | $5,008 | 17% | $96,458 | 14% |
| 27–32% | 231,057 | $6,157 | 21% | $103,822 | 17% |
| 32–37% | 232,399 | $7,125 | 22% | $101,941 | 20% |
| 37–43% | 245,102 | $7,781 | 24% | $102,742 | 23% |
| 43–83% | 215,612 | $9,763 | 25% | $102,810 | 25% |

- Median income barely moves across the groups: $96K to $103K.

**Why it matters.** It separates the age story from the wealth story. That is a fairer framing than "rich
people win", and it is new for LA.

**Who to call.**
- A demographer (USC Population Dynamics).
- AARP California.
- A younger-homeowner or YIMBY group.
- The Assessor, on 55+ base-year transfers under Prop 19.

**Caveats.**
- This is tract-level (ecological). We can't say an individual house's owner is 65+.
- Older-owner tracts also have more houses bought long ago. That is the mechanism, not a confounder, but say so.
- ACS 2020–24 margins of error apply. Unreliable tracts are already dropped.

### 4. Dollars flow up, percentages flow down

**Nut graf.**
- **Dollars.** The richest fifth of neighborhoods takes 42% of the county's break. The poorest fifth takes 6%.
  A house in the top group saves about $9,000 a year, twice the $4,555 in the bottom group.
- **Percentages.** The pattern flips. Houses in the poorest neighborhoods pay 49% of what a new buyer would.
  Houses in the richest pay 57%.
- **Share of income.** The break is about 6–8% of the local median household income everywhere.

Both sides of the Prop 13 debate are right, depending on the denominator.

**Key numbers** (`a4.py`). Tract income fifths cover 2,048 tracts with reliable income and 50+ houses.

| Tract median income | Houses | Mean break | Discount | Share of county break | Break ÷ median income |
|---|---|---|---|---|---|
| $28.7K–66.6K | 107,479 | $4,555 | 51% | 6% | 7.9% |
| $66.6K–84.0K | 189,939 | $5,009 | 50% | 11% | 6.6% |
| $84.0K–101K | 256,263 | $5,536 | 49% | 17% | 6.0% |
| $101K–126K | 324,832 | $6,369 | 47% | 24% | 5.7% |
| $126K–249K | 393,644 | $9,015 | 43% | 42% | 6.0% |

- The site's own `fairness.json` medians, $4,157 to $6,890, show the same gradient.
- Part of the 6%-vs-42% split is simply that rich tracts have 3.7 times as many houses. Per house, the ratio
  is about 2×. Report both.
- **Long-held houses in the richest areas.** Top-decile income tracts (median income $151K+) hold 16,454 houses
  with a 1975 base year.
  - Their median bill is $1,645, against a median new buyer's tax of $19,127. Their mean break is $21,029, and
    79% claim the HOX.
  - The bottom decile's 1975 houses: 3,502 houses, median bill $591, mean break $8,393.

**Why it matters.** It gives readers the honest version of a claim both campaigns make.

**Who to call.**
- PPIC or LAO on incidence.
- A public-finance economist (Berkeley, UCLA).
- Advocates on both sides.

**Caveats.**
- Tract income is for all households, renters included. Homeowners in poor tracts are usually better off than
  their neighbors.
- In tracts that are mostly apartments, break ÷ income looks huge (30% in one Beverly Hills tract) because the
  income belongs to renters. Don't publish that per-tract ratio.

### 5. Beverly Hills' 5,300 houses get more than 74,000 in Lancaster and Palmdale

**Nut graf.** The break is extremely concentrated:
- Beverly Hills' 5,303 houses collect $217 million a year, an average of $40,844 each.
- Lancaster and Palmdale's 74,163 houses together collect $177 million, about $2,400 each.
- Countywide, the top 10% of houses take 37% of the break.

In the Antelope Valley, most houses were bought recently and pay close to market. Prop 13 barely matters there.

**Key numbers** (`a1.py`, `a6.py`; city = `TaxRateArea_CITY`).

| City | Houses | Total break | Mean break | Pre-1990 share | Paid ÷ new buyer's tax |
|---|---|---|---|---|---|
| Beverly Hills | 5,303 | $216.6M | $40,844 | 24% | 57% |
| Malibu | 2,867 | $80.7M | $28,155 | 18% | 70% |
| Santa Monica | 6,815 | $172.0M | $25,238 | 27% | 50% |
| Manhattan Beach | 8,178 | $173.1M | $21,164 | 25% | 51% |
| City of LA | 417,860 | $3,275M | $7,838 | 21% | 56% |
| Palmdale | 37,133 | $99.6M | $2,683 | 4% | 62% |
| Lancaster | 37,030 | $76.9M | $2,078 | 5% | 65% |

- **Concentration.** The top 1% of houses get 9.7% of the break. 7,703 houses have a break of $50K+ ($643M in
  total). 1,576 have $100K+ ($238M).
- **Largest proportional discounts** (cities with 1,000+ houses): Rosemead (houses pay 44% of the new buyer's
  tax), then Inglewood, Baldwin Park, El Monte, Maywood, Bell Gardens and San Fernando (about 46% each). These
  are working-class cities where prices have climbed. Irwindale's 29% is an artifact; see section 3.

**Why it matters.** It is a clean, mappable contrast, and city officials will have views on it.

**Who to call.**
- Beverly Hills and Lancaster finance directors.
- The county Auditor-Controller, on how the 1% levy is shared.
- A local real estate agent on the Antelope Valley's turnover.

**Caveats.**
- The top-end estimate is weakest. Beachfront and trophy estates are priced off inland comps. 18% of Malibu
  houses and 11% of Beverly Hills houses show a negative break, so the true break there could be larger or
  smaller.
- Per-house figures in Beverly Hills partly reflect very large houses. Quote "per house", not "per family".

### 6. On a typical block, similar houses pay 7 times as much per square foot as each other

**Nut graf.** Take a block face, keep the houses within about a third of the block's median size, and compare
the highest and lowest tax per square foot. On the median block in LA County the gap is 7.5×. On a third of
blocks it's 10× or more. The site's "N×" receipts aren't cherry-picked; they're typical.

**Key numbers** (`a5.py`).
- 55,299 eligible faces. A face needs 8+ houses with an estimate and 6+ within 0.75–1.33× of the median size.
  Mixed-direction faces are excluded.
- Median spread 7.5×. 63% of faces are at 5× or more, and 36% at 10× or more.
- Blocks with the most 1975 houses (7 of 10–12) pay just 20–30% of the new buyer's tax: Monteith Dr (Baldwin Hills/Leimert), Danby Ave (Santa Fe Springs), Latimer Rd (Santa Monica Canyon) and Sunny Heights Dr (Mount Washington
  area).

**Why it matters.** It's the reader-facing proof for the whole project, and every block page can be checked.

**Who to call.** Residents of a chosen block, approached as a block. Always ask before naming anyone.

**Caveats.**
- The extreme ratios (100× and up) are almost all artifacts: a tiny bill on a near-zero assessment, or
  calamity-reduced or exempt-looking values. Cap the claim at the median and the share at 10× or more.
  - Example: Sea Lane Dr in Malibu shows 1,737× because one house pays $198.
  - Example: 48th St in 90011 shows 382× because one house pays $14.
- The comparison uses houses of similar size but doesn't control for lot size or condition.

### 7. Myth check: commercial property is no more "frozen" than houses, at least on paper

**Nut graf.** Prop 15 (2020) argued that businesses benefit from never being reassessed. On the land base year
the roll records, commercial and industrial parcels are no more locked in than houses:
- 6.8% have a 1975 base, against 8.2% of houses;
- 18% were set before 1990, against 21%.

The real gap the measure targeted, ownership changes through legal-entity transfers that never trigger a
reassessment, can't be seen in this data.

**Key numbers** (`a2.py`; non-exempt parcels by `Roll_LandBaseYear`).

| | Houses | Apartments | Commercial |
|---|---|---|---|
| Yearly tax | $11.02B | $3.77B | $5.72B |
| Parcels on a 1975 base | 8.2% | 7.1% | 6.8% |
| Taxable value on a 1975 base | 1.3% | 1.1% | 1.4% |
| Parcels set before 1990 | 21.2% | 21.0% | 18.3% |

- New construction reassesses the improvements but not the land. A major Burbank studio lot has a 1975 land
  base year but pays $5.7M a year on $517M of taxable value. An El Segundo refinery-type parcel pays $2.0M.
- **Apartments.** 20% of LA County apartment units sit on parcels whose base was set before 1990, and 6.7% on
  a 1975 base. That overlaps heavily with rent-stabilized stock, which is a separate story.

**Why it matters.** It's a corrective that both sides will contest. It points reporters to the right records:
BOE legal-entity change filings, not the roll.

**Who to call.**
- BOE's Legal Entity Ownership Program.
- LAO.
- Business groups (CalChamber, the LA Area Chamber).
- The Prop 15 campaign alumni (Evolve, SEIU).

**Caveats.**
- The land base year is the wrong tool for commercial property. A low bill per square foot can reflect old
  land under new buildings.
- There is no market estimate for commercial parcels, so no commercial "gap" can be published from this data.

### 8. After the fires: thousands of burned lots, and the base years that survive them

**Nut graf.**
- On the 2026 roll, 30% of single-family parcels around Altadena and 36% around Pacific Palisades carry zero
  building value, against 1% countywide. Those are the lots the January 2025 fires left empty.
- Most kept a pre-2024 base year: 94% in Altadena and 86% in the Palisades. Owners who rebuild keep it, and
  under Prop 19 they can carry it to a replacement home.
- So which neighbors return to old bills and which newcomers pay full price is the next "same street" story.

**Key numbers** (`a7.py`; rough bounding boxes, not fire perimeters).

| | SFR parcels | Zero improvement value | Pre-1990 base among them | HOX among them |
|---|---|---|---|---|
| Altadena box | 14,513 | 4,389 (30%) | 25% | 57% |
| Palisades box | 10,472 | 3,817 (36%) | 22% | 50% |

**Why it matters.** It is timely and local. It also exposes a site gap: burned houses silently drop out of the
map (`imp = 0` fails `is_comparable_house`).

**Who to call.**
- The Assessor's disaster relief (calamity) unit.
- Altadena and Palisades rebuild coalitions.
- Eaton fire survivors' groups.
- Prop 19 replacement-home experts at BOE.

**Caveats.**
- Use real fire perimeters (CAL FIRE) before publishing counts. The boxes include unburned parcels and miss
  some burned ones.
- Fire-zone estimates are contaminated (see section 3).

---

## 2. Where to dig

All links open the block on the live site. These are aggregate block views; don't single out a household.
Mixed-direction faces were excluded, and each block was checked house by house in `site/data/blocks/`.

1. [Beverly Dr 900, even side, Beverly Hills](https://tylerpearson.github.io/prop13-map/#beverly-dr-900-even-90210):
   the county's biggest block break, $1.72M a year across 13 houses. Five have a 1975 base and pay $7K–$10K,
   where a new buyer would pay about $120K–$210K.
2. [Latimer Rd 500, even side, Santa Monica Canyon (LA city)](https://tylerpearson.github.io/prop13-map/#latimer-rd-500-even-90402):
   7 of 11 houses have a 1975 base, and the block pays 27% of the new buyer's tax. A 2021 buyer pays $47,842;
   a 1975 neighbor with a similar house pays $1,621.
3. [6th St 400, even side, Manhattan Beach](https://tylerpearson.github.io/prop13-map/#6th-st-400-even-90266):
   6 of 11 houses have a 1975 base and pay about $1,400–$2,400 each. The block's break is $414K a year.
4. [Monteith Dr 3700, odd side, Baldwin Hills/Leimert area (LA city)](https://tylerpearson.github.io/prop13-map/#monteith-dr-3700-odd-90043):
   7 of 10 houses have a 1975 base and pay about $1,200–$1,500. A 2025 buyer pays $15,322. This is the
   longtime Black middle-class homeowner story.
5. [Sunny Heights Dr 1900, even side, Glassell Park/Mount Washington](https://tylerpearson.github.io/prop13-map/#sunny-heights-dr-1900-even-90065):
   7 of 12 houses have a 1975 base. Identical 2,362 sq ft houses pay $1,544, $1,772 and $14,795. 11 of 12
   claim the HOX.
6. [Range View Ave 5000, odd side, Highland Park](https://tylerpearson.github.io/prop13-map/#range-view-ave-5000-odd-90042):
   in 90042, which holds 11 of the county's 25 highest-appreciation tracts, a 1975 house pays $542 and a 2024 buyer nearby pays
   $20,767 on a smaller house.
7. [Genesee Ave 3700, odd side, West Adams](https://tylerpearson.github.io/prop13-map/#genesee-ave-3700-odd-90016):
   9 of 12 houses were set before 1990, and the block pays 20% of the new buyer's tax. One 2023 buyer pays
   $16,120; the 1975 neighbors pay about $900–$1,700.
8. [Chesapeake Ave 3000, odd side, West Adams](https://tylerpearson.github.io/prop13-map/#chesapeake-ave-3000-odd-90016):
   four 1975 houses pay $316–$1,066 beside a 2024 buyer at $14,188. This is ZIP 90016, with a 13.7× newcomer
   premium.
9. [153rd St 1400, odd side, Compton](https://tylerpearson.github.io/prop13-map/#153rd-st-1400-odd-90220):
   three 1975 houses pay $420–$640 next to two 2024 buyers paying about $10K, on smaller houses.
10. [5th St 3400, odd side, City Terrace](https://tylerpearson.github.io/prop13-map/#5th-st-3400-odd-90063):
    1975 houses pay $426–$820, and a 2024 buyer pays $11,104. An Eastside version of story 1.
11. [Vernon Ave 900, even side, Venice, in or near Oakwood](https://tylerpearson.github.io/prop13-map/#vernon-ave-900-even-90291):
    a historically Black enclave on the coast. 1975–78 houses pay about $1,000–$3,000 beside a 2025 buyer at
    $41,729 for a 924 sq ft house.
12. [Danby Ave 9300, odd side, Santa Fe Springs](https://tylerpearson.github.io/prop13-map/#danby-ave-9300-odd-90670):
    a postwar tract where 7 of 11 houses keep a 1975 base and pay $680–$860. The block pays 22% of the new
    buyer's tax. This is the original-owner suburb.
13. [Firenze St 41700, even side, Lancaster](https://tylerpearson.github.io/prop13-map/#firenze-st-41700-even-93536):
    the control case. All 16 houses were set in 2004 or later, and the block pays 99% of the new buyer's tax.
    Prop 13 barely matters here.

**Avoid as examples.**
- Dalton Ave 3900 odd (90062), where one recent house's $35K bill points to a lot or ADU effect.
- Malibu Colony and Pacific Coast Hwy blocks, because of the estimator.
- Any block in the Altadena or Palisades burn areas until the fire caveat is handled.
- Irwindale blocks (see below).
- Any block whose low receipt is under $300.

---

## 3. Numbers to double-check before publishing

1. **The $9.2B is net of $294M in negative gaps.** 81,187 houses pay more than the estimate.
   - Positive gaps alone sum to $9.53B.
   - Negative gaps cluster at the top end: 18% of houses in Malibu and 11% in Beverly Hills. Many sit on
     beachfront Pacific Coast Hwy priced off inland comps, which shows the estimator undervalues trophy
     property.
   - State which total you use.
2. **Bad square footage drives the single biggest "breaks".** The county's top individual gaps include houses
   recorded at 37,600–80,400 sq ft whose taxable values imply ordinary houses. One built in 1957 is listed at
   78,280 sq ft with a $10K bill and a "$72M" estimate. Since the estimate is $/sq ft × sq ft, these errors
   carry straight through.
   - 30 houses of 10,000+ sq ft have an estimate above 10× their taxable value ($7.6M of gap).
   - All houses of 10,000+ sq ft account for 0.7% of the total, so the headline holds, but never publish a
     "biggest single break" list without checking the record.
3. **Irwindale (and similar) deed-restricted homes.** Irwindale's houses pay 29% of the new buyer's tax, the
   lowest in the county. It isn't Prop 13.
   - Blocks such as Alice Rodriguez Cir were all built in 2006 and assessed in 2007 at about $75/sq ft,
     against an estimated $690/sq ft. That looks like price-restricted affordable housing, assessed at
     restricted value.
   - Exclude such parcels or confirm with the Assessor.
4. **Fire-zone comps.**
   - 149 of 701 recent "sales" used as comps in the Altadena box, and 184 of 580 in the Palisades box, have
     improvement value under 15% of land. That points to burned-lot sales that still carry the old house's
     square footage.
   - That pushes down the estimated new buyer's tax for surviving neighbors.
   - Countywide, 10,003 of 99,933 comps (10%) have improvement value under 15% of land. Some are legitimate
     coastal land values, but many are teardowns.
5. **Owner-occupancy is undercounted.**
   - The roll's 891K exemptions match the county's own count, but ACS has 1.57M owner households.
   - HOX claims lag for recent buyers: 6% of 2025 base years claim one.
   - Any "not owner-occupied" figure must be called "no homeowner's exemption claimed".
6. **Tiny bills.**
   - 1,967 houses are billed under $300, and 487 have a taxable value under $20K (378 of them with a 1975 base).
   - The raw roll confirms they aren't another exemption: net taxable equals land + improvement − HOX in every
     case. Most are probably genuine tiny 1975 assessments.
   - But real bills add flat charges of several hundred dollars, so "pays $14 a year" is false as a bill. Use
     "is taxed on a value of …" or avoid the extremes.
7. **Base year means land base year.** On remodeled houses the improvements can carry newer values. This
   explains some "old base, mid-size bill" houses.
8. **Mixed-direction block faces.** My count is 3,536; plan 002 says 3,441. A face counts as mixed when its
   addresses carry more than one direction token, so the two tests differ slightly. Re-check any block before
   quoting it until plan 002 ships.
9. **City names.**
   - `SitusCity` is a postal name. For example, Whittier's postal area holds 36,141 houses, but the city of
     Whittier has 16,161.
   - Use `TaxRateArea_CITY` for any "city of X" claim. This review does.
10. **Tract incomes in apartment-heavy tracts.** Break ÷ income looks huge where houses are a minority. Don't
    publish per-tract ratios without a floor on houses as a share of households.

---

## 4. Ideas for the site (at most five)

1. **A "newcomer premium" line on each block and ZIP.** For example, "Bought since 2024: N× the tax per sq ft of
   owners since before 1990." It is story 1 in one number, and it's computable from data the site already ships.
2. **A "share of a new buyer's tax" color mode** next to the dollar break. Proportional discounts are highest
   in working-class areas, so the dollars-only map hides half the story (story 4).
3. **A fire-zone notice.** Show burned parcels (zero building value inside the fire perimeters) as their own
   class instead of letting them vanish. Drop low-improvement sales from the comps.
4. **A "long-held, no exemption" filter:** houses with a base year before 1990 and no HOX. Label it carefully
   ("no homeowner's exemption claimed"), with the underclaiming caveat in the method.
5. **"Places to start": a short curated tour** of 6–8 of the blocks above, each with a one-line why. The site
   currently drops readers at the county view with no entry point.

---

## Summary: the top 3 stories

1. **Newcomers in South LA and the Eastside pay 12–14 times what longtime neighbors pay per square foot**, against
   5.8× countywide and about 2× in the Antelope Valley. Prop 13's split between old and new owners is widest in
   the gentrifying Black and Latino neighborhoods, where it both protects longtime owners and loads the bill
   onto newcomers.
2. **$3.4 billion a year, 37% of the break, goes to houses with no homeowner's exemption.** That includes
   $820M on 74,000 houses whose tax was set before 1990, many of them likely inherited rentals. This must be
   framed around underclaiming of the exemption.
3. **Age beats income.** Houses in neighborhoods with the most 65+ owners get nearly twice the break ($9,763
   against $5,008) of houses where owners are youngest, at the same median income. Meanwhile, by income,
   dollars flow up (the richest fifth takes 42%) while the percentage discount flows down.

Sources for outside figures:
- LA County roll releases (about 891,000 homeowners' exemptions in 2023 and about 925,000 in 2024):
  https://content.govdelivery.com/accounts/CALACOUNTY/bulletins/2572ea8
- County bulletin on unclaimed exemptions: https://content.govdelivery.com/accounts/CALACOUNTY/bulletins/2270aa2
- ACS owner households are from `site/data/tracts.geojson`, summed.
