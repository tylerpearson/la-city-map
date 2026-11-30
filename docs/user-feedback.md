# User feedback pass: Same Street, Different Bill

Site: https://tylerpearson.github.io/la-city-map/. Walked on 2026-11-29 with five simulated first-time visitors who know little about Prop 13.

- **Widths:** desktop at 1440×900. The news reader and the renter were also walked at phone size (390×844).
- **What was tried:**
  - search, opening a block, the receipts and the N× number
  - all five legend modes and the property filter
  - 3D and the time-lapse
  - hovering the house row and the bill chart
  - the "What is Prop 13?" and Method pages
- **Checked against:** the definitions in `site/method.html` and `site/prop13.html`.

Fixes follow the owner's rule: no new taglines or helper text. Where a screen needs words to make sense, change the label or the layout.

---

## 1. Renter, 20s, Highland Park (phone + desktop)

**Goal:** "Does my landlord get a tax break, and is that why my rent is what it is?"

- **Headline "$270M less tax a year than new buyers would pay".**
  - *"So someone owes $270M? Or the city loses it?"* They read it as money missing from the city budget.
  - "New buyers" isn't a group they know about. *"Buyers of what, new houses?"*
- **Search.** They typed their street ("Avenue 57") and picked their building, 1002 N Avenue 57, an apartment.
  - Nothing opened and no pin dropped. On phone the page didn't even scroll to the map.
  - The only change was the headline, which quietly became "$764k … 67 houses · in view". *"Did it find my building? Why are there 67 houses now?"*
  - They gave up on their own building. This is the most important goal for this persona, and it fails.
- **Renters mode.** The tooltip reads "Tract 1835.10 / Renters: 33%".
  - *"What's tract 1835.10? Is that my neighborhood?"*
  - They wanted "Highland Park, north of York" or similar.
- **Tax break + Apartments filter.** The map went almost empty and washed out, with no reason given. *"So apartments don't get the break? Good?"* That's a misread: the site just has no estimate for apartments.
- **Would want explained:** whether apartment buildings have Prop 13 too. They do; the Method page says the estimate is for houses only.
- **Would share:** the Addison Way receipts ("$562 vs $29,887"), to a friend who owns.

## 2. Retired long-time homeowner, Eagle Rock (desktop)

**Goal:** "Am I one of the people this map is calling out?"

- **"Year tax set: ≤1975".** They read it as "you bought before 1975".
  - They inherited the house from a parent in 1998. *"I got it in '98, so why am I in the 1975 color?"*
  - The base-year transfer to heirs is in Method but not on screen. The label "Tax set in ≤1975" needs to read as the year the *value* was set, not the purchase.
- **Tax break mode.** Their parcel shows a dark "$15k+".
  - *"$15,000 less than what? I've paid every bill."* The word "break" read as an accusation. "Less than a new buyer would pay" in the tooltip helped, but only on hover.
- **N× on their block.** The receipts compare their house to a 2,000+ sq ft remodel.
  - *"Of course they pay more, that house is twice the size."*
  - From that point on they discounted every number on the site.
- **3D.** *"So tall means more expensive house?"* Height is actually tax per sq ft, and nothing on screen says so.
- **Time-lapse.** They read it as houses being *built* or *sold* over time. *"There were only 3,050 houses in 1975?"*
  - The label "houses still taxed on a 1975-or-earlier value" was too much to parse while it animated.
- **Would want explained:** what changes for their kids if they inherit. That's on the Prop 13 page ("later changes", Prop 19), but they never scrolled to the bottom of the sidebar to find the link.
- **Would share:** nothing. They felt targeted.

## 3. Recent buyer, Glassell Park (desktop)

**Goal:** "How much more am I paying than my neighbors?"

- **Search "Drew St".** The first matches were apartments (3150 Drew St). The map panned, but no panel opened, with no pin, and the headline changed to "$904k … 129 houses · in view".
  - *"Is $904k my neighbors' break? Or the block's?"*
  - Picking a single-family house on a block does open the panel, with "Pays now / Block typical / New buyer would pay".
- **Their own row.** They bought in 2022, and the "New buyer's tax" sometimes contradicts their real bill:
  - 2336 Addison Way (tax set 2022) pays $14,119, but its "new buyer's tax" is $8,965.
  - 2262 Cove Ave (tax set 2022) pays $35,054 against a new buyer's $46,579. That's an ~$11.5k "tax break" on a house bought four years ago.
  - *"I'm literally a new buyer. Which number is right?"*
  - The Method page calls the estimate "a rough guide, not an appraisal", but the panel shows it to the dollar.
- **Strip "Pays now / Block typical / New buyer would pay".** It doesn't show the house's own year tax set, so they couldn't tell why their number sat where it did.
- **Two California rows** in the states list ("California 0.70% $294M" and "California (Prop 13) $229M").
  - *"Which one is me?"* California's statewide average already includes Prop 13, so neither row reads as "what we'd pay without it".
- **Would want explained:** the 2% yearly cap. Will their bill rise to match the neighbors'? It won't.
- **Would share:** the N× receipt, but only after flipping it: "my neighbor pays 1/50th of what I do".

## 4. News reader from a shared link, `#cove-ave-2200-even-90039` (phone)

**Goal:** "Show me the thing the article was about."

- **Landing.** The page opens on the area stats: the $270M headline, the bar chart and the states list.
  - The map starts ~1,830px down and the Cove Ave panel ~2,360px down, about three screens.
  - The map was blank for ~10 s on first paint. *"Broken link?"* They nearly bounced.
- **Receipts.** "2238 Cove · $477" vs "2262 Cove · $35,054", "73× more".
  - On phone the receipts drop Built and Size. On desktop they show 608 vs 2,988 sq ft, a house five times bigger. Per sq ft the gap is ~15×, not 73×.
  - *"73 times! For the same house!"* That's the headline they'd repeat, and it's wrong.
- **"$86,931 a year less than new buyers would pay".** Read as this one block's total, which is correct. But they couldn't say who "new buyers" are.
- **Legend** is hidden while the panel is open. Closed, it covers about a third of the map. Attribution takes another strip.
- **Would want explained:** "What is Prop 13?" in one line. The term first appears halfway down the sidebar, and the explainer link is at the very bottom.
- **Would share:** the receipt pair, as a screenshot. There's no share button on the panel, so they copied the URL from the address bar.

## 5. Skeptical small landlord (desktop)

**Goal:** "Find the flaw."

- **N×** is undefined in Method and in the Prop 13 explainer. It's `round(highest bill ÷ lowest bill)` on one side of a block, ignoring size, so 53× on Addison compares 1,016 sq ft with 2,262 sq ft.
  - *"Cherry-picked extremes, different houses."* This is their winning argument, and it's valid.
- **The Prop 13 page's "On one street"** uses a different pair on the same block ($562 vs $14,119, ~25×) from the map's default receipts ($562 vs $29,887, 53×).
  - *"Which is it, 25 or 53?"*
- **"Tax break" for recent buyers** (see persona 3): a 2022 buyer shown an $11.5k break is proof, to them, that the estimate is junk.
- **Tax break + Apartments / Commercial.** The empty map read as "you hid the rentals". In fact there's no estimate for them.
  - Year tax set + Apartments works and shows the share of apartments taxed before 1990 (23%). That's the stat they actually wanted, and it's buried.
- **Tax per sq ft mode.** The tooltip still shows the bill and the break, never the $/sq ft the colors encode. *"What am I looking at?"*
- **Legend direction flips by mode.**
  - Tax break and the census modes run low → high.
  - Year tax set runs new → old.
  - Tax per sq ft runs high → low.
  - The same palette carries five meanings. In the block chart the houses are colored by year tax set even while the map shows tax break.
- **Gray** means "Not a single-family house" in Tax break and "Exempt or no data" in Year tax set.
- **Would want explained:** the source and the formula, which Method has. They found it only after scrolling the whole sidebar.
- **Would share:** a screenshot of the 2022 house with a "tax break", to discredit the site.

---

## Top 10 confusions and problems (ranked)

| # | Problem | Exact element | Concrete fix |
|---|---|---|---|
| 1 | **N× compares houses of very different sizes, and it isn't defined anywhere.** Addison: 53× for 1,016 vs 2,262 sq ft (≈24× per sq ft). Cove: 73× for 608 vs 2,988 sq ft (≈15×). It's the most-shared number and the easiest to debunk. | Block panel, the "N× more" between the two receipts (`block.js:70`) | Compute N× on tax per sq ft, or pair the lowest bill with the most similar-size recent house. Keep the sq ft line on both receipts at every width, including phone. Add a sentence to Method defining N×. |
| 2 | **Shared block links land three screens down on phone**, behind a map that's blank for ~10 s. | Phone layout when the URL has a block hash | With a hash, put the map and block panel first and the area stats below. Consider a static receipt image or skeleton while the tiles load. |
| 3 | **Searching an apartment or commercial address does nothing visible.** The old panel stays, no pin drops, the phone doesn't scroll, and only the headline quietly changes. Renters can't find their own building. | Search results whose block has no single-family houses (`search.js` → `map.flyTo` only) | On every pick, close the stale panel, drop a pin and show that parcel's own card: bill, year tax set, type. On phone, scroll to the map. |
| 4 | **"New buyer's tax" contradicts real recent buyers.** 2336 Addison (2022) pays $14,119 against an estimate of $8,965. 2262 Cove (2022) pays $35,054 against an estimate of $46,579, so a 2022 buyer shows an ~$11.5k break. | Bill-chart tooltip and table "New buyer's tax"; map tooltip "$X less than a new buyer would pay" | For houses with a recent base year (e.g. 2020+), show no break, or use the actual bill as the new buyer's tax. Round the estimate (e.g. "~$9k") so it doesn't claim to-the-dollar accuracy. |
| 5 | **One palette carries 5+ meanings and the legend direction flips.** In the block chart the houses are colored by year tax set while the map shows tax break. 3D height (tax per sq ft) has no label. Gray means different things in different modes. | Legend ramp; block-chart house fills; 3D button | Make every ramp run low → high. Color the block chart by the active mode. When 3D is on, the button reads "3D: tax per sq ft". Give "Not a house" and "No data" separate swatches. |
| 6 | **"Prop 13" and its explainer are buried.** The term first appears halfway down the sidebar, and the What is Prop 13? and Method links sit at the very bottom. | Sidebar title and footer links | Put "Prop 13" in the headline unit (e.g. "$270M less tax under Prop 13 than new buyers would pay"). Move the two links up next to the title. |
| 7 | **Tax break + Apartments/Commercial shows an empty map without saying why.** Readers think the rentals were hidden. | Property-type filter in Tax break mode | In Tax break mode, disable the Apartments/Commercial buttons, or switch to Year tax set when one is picked, since that mode works for them. |
| 8 | **Two California rows** in the states list ("California 0.70%" and "California (Prop 13)"). Neither reads as "without Prop 13". | "These houses' yearly tax at other states' rates" | Rename them "California today (Prop 13)" and "California at today's prices", or drop the 0.70% row. Mark the actual bill. |
| 9 | **The headline total switches scope without notice**, from "33,083 houses · Northeast LA" to "69 houses · in view" when you pan or search. The other stats stay area-wide. | Headline `$…` (`updateTotal` on map idle) | Keep the headline area-wide and let the block panel carry local totals. Or move every stat to "in view" together. Don't mix the two. |
| 10 | **Tooltips and labels people can't decode.** "Tract 1835.10". The map tooltip ignores the active mode (no $/sq ft in Tax per sq ft mode). The time-lapse silently switches mode and ends on "still taxed on a 2026-or-earlier value". The bill-chart y-axis reads "10K/20K" with no $. The highest-bill house is off-screen in the row. The rightmost tooltip clips. | Tract tooltips; map tooltip; time-lapse label; bill chart | Replace tract numbers with neighborhood names. Lead the tooltip with the active mode's value. The time-lapse should keep the mode, or switch it visibly, and use the label "1975: 3,050 houses' tax set by then". Format the axis as "$10k". Fit the row to the panel. Clamp tooltips inside the panel. |

## Quick wins vs. bigger changes

**Quick wins** (label, format or a small logic change)

- #8: rename or drop the second California row.
- #10, partly: put $ on the bill-chart axis, clamp tooltips, keep the mode during the time-lapse and fix its last-frame wording, lead the map tooltip with the active mode's value.
- #6: move the What is Prop 13? and Method links next to the title, and put "Prop 13" in the headline sentence.
- #7: disable Apartments/Commercial in Tax break mode.
- #5, partly: label the 3D button with its height meaning, and run every legend ramp in the same direction.
- #1, partly: keep sq ft on the phone receipts, and define N× in Method.
- #9: keep the headline area-wide.

**Bigger changes** (new logic, data or layout)

- #1: a size-fair N× (per sq ft, or a size-matched pair). Also make the Prop 13 page's example match the map's default receipts.
- #2: a phone layout that leads with the map and block when the URL has a hash, plus faster first paint.
- #3: a per-parcel card for any searched address, with pin and scroll.
- #4: handle recent base years in the new-buyer estimate, and round it.
- #5: color the block chart by the active mode, and separate the "not a house" and "no data" swatches.
- #10: a tract → neighborhood name lookup for the census modes.
