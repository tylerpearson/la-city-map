# Design brief: "Same Street, Different Bill"

## 1. Why it reads as bland

- **The basemap and the data cancel each other out.** Positron gray is a mid-value neutral, and a single orange-to-brown ramp sits at a similar value. Nothing reads as the subject. The strongest building-level maps commit to one or the other: data on near-white (NYT "Every Building"), or data glowing on dark (Esri/Nelson).
- **The ramp is muddy.** A single-hue orange-to-brown ramp barely changes lightness in the middle buckets, so most of the city reads as one tan wash. Multi-hue ramps that get steadily lighter or darker (amber to mauve to purple on the NYC age map; magma, cividis, batlow) separate the classes far better.
- **The map shows the cause, not the outcome.** Color is by base year. The story is the bill: the gap between two neighbors, and the subsidy (tax at market minus tax paid). Readers have to work out the injustice in their heads.
- **Every zoom and every parcel gets equal weight.** It is the same flat fill from city to block. Nothing builds up to a reveal, nothing dims around a focus, and the city view looks like confetti.
- **The best part is buried.** The 53x pair and the block-row panel are the story, but they sit in a bottom drawer drawn as generic icons and black bars. There is no human scale (photo, illustration, named neighbor) and no guess-then-reveal.
- **It has no voice.** There is no typographic hierarchy, no neighborhood labels with character, and no basemap identity tied to property tax. It looks like a utility, which is what officialdata.org already is.

## 2. Three directions

### A. "Tax Cliffs": a 3D skyline

- **Core idea:** extrude every parcel so its height is the bill. The $562 bungalow is a stub and the $14,119 one three doors down is a tower. Color stays on base year, so cause (color) and effect (height) share one picture. This is the Urban3 Prop 13 treatment of Redlands and Davis.
- **Basemap:** desaturated near-white, or dark charcoal. Roads drawn as faint gaps, no POIs, only neighborhood labels. Optionally a quiet gray hillshade of the San Rafael Hills for depth.
- **Color:** a multi-hue ramp that runs monotonically in lightness from 2020+ to 1979 or earlier, either amber to magenta to indigo or batlow/cividis, with 5 to 6 sampled stops. Check it for colorblind safety. Reserve one accent (for example cyan) for the selected block.
- **Signature moment:** select a block, the camera eases to pitch 55-60, and the parcels grow from zero height to their tax. A translucent "ghost" extrusion shows tax at market price, so the stub visibly has a tall empty shell above it.
- **Techniques and libraries:** MapLibre `fill-extrusion` with data-driven height and color, `feature-state` hover lift and dimming of non-selected parcels, `setLight`/`setSky`, an optional DEM `hillshade`, a height-exaggeration control and a cap at the 98th percentile. No new dependency.
- **References:**
  - https://archive.strongtowns.org/journal/2018/7/20/mapping-the-effects-of-californias-prop-13 (verified)
  - https://civicmapper.org (verified)
  - https://maplibre.org/maplibre-gl-js/docs/examples/fill-extrusion-rounded-corners/ (verified; the demo runs MapLibre 6.20.0, so confirm the rounded-corner property exists in your pinned 5.x)
- **Effort:** S for the extrusion layer and pitch toggle, M with the ghost layer, outlier handling and polish.
- **Risks:**
  - *Honesty:* height by total tax lets lot and house size dominate (the Urban3 caveat). Default to tax per sqft, or only compare houses of similar size.
  - *Legibility:* tall parcels hide short ones. Keep a 2D toggle and let users rotate the camera.
  - *Accessibility:* 3D is unreadable for screen readers. Mirror the selected block as a data table.
  - *Performance:* extruding the whole city's GeoJSON is heavy. Limit extrusion to zoom 15 and above, or to the selected block plus a buffer.

### B. "Time Capsule": the frozen clock

- **Core idea:** Prop 13 is about when the clock stopped. Animate base year from 1975 to 2026. Each parcel flashes bright in the year it was last reassessed, then settles into a dim ramp. The 1970s-80s parcels stay visible as a frozen layer under a city of 2020s bills.
- **Basemap:** dark, nearly empty (Protomaps "black" flavor, or OpenFreeMap restyled in Maputnik). Neighborhood names in tracked small caps, fading out as you zoom in.
- **Color:** a magma/inferno-like ramp on dark. The current year is the brightest value, as in the Esri NYC construction map. Optional glow (blurred line copies) on the two extreme buckets only.
- **Signature moment:** a scrubber with a play button (not autoplay alone; one reviewer of that NYC map found play-only counterintuitive), with a live counter such as "Homes still taxed at 1970s values: N". The legend is a clickable base-year histogram that filters the map.
- **Techniques and libraries:** MapLibre `filter`/`step` expressions or `feature-state` driven by a range input, a glow line layer, Protomaps flavors or Maputnik, a histogram legend in SVG or Observable Plot.
- **References:**
  - https://nyc-building-age.vercel.app/ (verified)
  - https://www.6sqft.com/map-watch-1-million-nyc-buildings-being-constructed-since-1880/ (verified)
  - https://www.esri.com/arcgis-blog/products/arcgis-pro/mapping/how-to-make-features-illuminate-an-underlying-basemap (verified; specific settings come from search snippets)
  - https://docs.protomaps.com/basemaps/flavors (verified)
- **Effort:** M. The animation and histogram legend are new code. Protomaps needs PMTiles hosting; Maputnik on OpenFreeMap avoids that.
- **Risks:**
  - *Honesty:* base year is not always the purchase year. Prop 58/19 parent-child transfers and partial reassessments keep old bases. Label it "assessment base year", not "year bought".
  - *Legibility:* the animation shows the cause well but never shows dollars. It needs the bill somewhere on screen.
  - *Accessibility:* respect `prefers-reduced-motion`. Dark-on-dark low-contrast classes can disappear.
  - *Performance:* glow layers are expensive, so keep them to 2 or 3 classes.

### C. "The Assessor's Ledger": story-first on paper

- **Core idea:** make it a story, not a map tool. The page opens on one Eagle Rock street, with illustrations or photos of the two bungalows and two paper tax receipts side by side ($562 vs $14,119, base year, assessed value, "at today's price"). Then the camera flies out to the city and you search for your own street.
- **Basemap:** cream paper with thin ink parcel lines, muted streets, and hand-set block or neighborhood labels: the look of an assessor's book page.
- **Color:** most parcels in quiet paper neutrals. Saturate only the story metric: subsidy per parcel (tax at market minus tax paid) on a sequential ramp. Subsidy is almost always zero or positive, so a diverging ramp would be dishonest. For a diverging layer, use deviation from the tract median tax per sqft, centered at zero, with a colorblind-safe blue-orange pair rather than red-green.
- **Signature moment:** guess, then reveal. "How many times more does the neighbor pay?" Slide a guess from 1x to 100x, then the receipts print and the 53x lands. Then a swipe curtain over the same block: tax paid on one side, tax at market on the other.
- **Techniques and libraries:** Scrollama (MIT) or IntersectionObserver driving MapLibre `flyTo` chapters, a Maputnik-restyled OpenFreeMap style, a swipe implemented with two synchronized maps or a clipped layer, receipt components in HTML/CSS reused as build-time og:image share cards, and shareable URL state.
- **References:**
  - https://projects.scpr.org/prop-13/ (verified; the closest prior art, though its map styling is unconfirmed)
  - https://maplibre.org/maplibre-gl-js/docs/examples/fly-to-a-location-based-on-scroll-position/ (verified)
  - https://regrid.com/reports/detroit-assessment-gauge (verified; the deviation-from-local-norm encoding)
  - https://nationalpriorities.org/interactive-data/taxday/ (receipt metaphor; layout unverified)
- **Effort:** M overall: copy, illustration and scroll choreography. The map changes themselves are S.
- **Risks:**
  - *Honesty:* the tax figures are estimates. A methodology note is required, along with the caveats on transfers, exemptions and why "base year" is not "year bought". Don't present the receipts as real bills, and don't identify real owners by name (use "the house at No. X" or invented personas clearly labeled).
  - *Legibility:* a paper basemap at low contrast can look washed out on mobile.
  - *Accessibility:* receipts and the guess slider must be keyboard- and screen-reader-friendly.
  - *Performance:* light. Prerendered share images add a build step.

## 3. Recommendation: hybrid of C and A ("Ledger + Cliffs")

Use C as the frame, because a story is what the site lacks and what separates it from officialdata.org. Make A the signature moment, because height turns 53x into something you see instead of read. Keep B's timeline as a v2 layer.

First 5 changes, in priority order:

1. **Restyle the basemap** in Maputnik from OpenFreeMap positron: warm near-white or cream land, roads as faint gaps, no POIs, neighborhood labels only, labels set beneath the parcel layer. Make it a custom `style.json`. (S)
2. **Replace the ramp** with a 5-6 stop multi-hue ramp that runs monotonically in lightness (sample from batlow/cividis, or amber to magenta to indigo), checked for colorblind safety. Add one accent color for the selected block, and on selection dim every other parcel via `feature-state`. (S)
3. **Add a 3D "Tax Cliffs" mode** for the selected block and the area around it: `fill-extrusion` with height = tax per sqft (default) or annual tax, a translucent ghost layer for tax at market, `easeTo({pitch: 55})` with a grow-from-zero animation, a cap at the 98th percentile, and a 2D toggle. Extrude only at zoom 15+. (S-M)
4. **Rebuild the bottom panel as two receipts** for the hero pair, with the 53x in large type, above the existing house row. Show the block total ("this block pays $X less than at market"). Reuse the receipt as a prerendered og:image per featured block. (M)
5. **Add a 4-chapter scroll intro plus a guess-then-reveal:** LA wide, Eagle Rock, the street, the two bungalows (guess slider, then the extrusion grows), then "find your street" with search as the hero and URL state. Then add a subsidy layer, and later a tract-deviation layer, to the metric switcher. (M)

## 4. Ten best inspiration links

1. https://projects.scpr.org/prop-13/ : the closest prior art, one block with neighbor stories; beat it with a visual comparison (verified).
2. https://archive.strongtowns.org/journal/2018/7/20/mapping-the-effects-of-californias-prop-13 : Urban3's Prop 13 maps, height = value and color = base year; the Davis close-up is your story (verified).
3. https://nyc-building-age.vercel.app/ : multi-hue age ramp, timeline playback, dots that become footprints, guided tours (verified).
4. https://civicmapper.org : parcels extruded by value, with height-scale and outlier-trim controls (verified).
5. https://maplibre.org/maplibre-gl-js/docs/examples/fill-extrusion-rounded-corners/ : native recipe for soft 3D blocks; check the 5.x vs 6.x property (verified).
6. https://regrid.com/reports/detroit-assessment-gauge : a diverging score showing deviation from the local norm per home, plus comps (verified).
7. https://www.nytimes.com/interactive/2018/10/12/us/map-of-every-building-in-america.html : restraint, with figure-ground black on white (UNVERIFIED, page not fetched).
8. https://pudding.cool/2018/12/3d-cities-story/ : height as drama on a tilted camera (verified).
9. https://www.joshuastevens.net/cartography/make-a-bivariate-choropleth-map/ : if you want base year x subsidy in one color, 3x3 maximum (verified; hex values only in images).
10. https://stamen.com/shadows-on-maps-are-getting-a-lot-more-exciting-and-heres-why/ : data as shaded terrain, including Underwood's "Topography of Wealth in L.A." (verified).

Honorable mentions: https://maplibre.org/maplibre-gl-js/docs/examples/fly-to-a-location-based-on-scroll-position/ (verified, scroll chapters), https://docs.protomaps.com/basemaps/flavors (verified, data-viz basemaps), https://www.govtech.com/civic/Interactive-Map-Compares-Californians-Property-Taxes.html (verified, coverage of the officialdata.org competitor).

**Unverified or not found:** Bloomberg, Reuters, FT and Economist housing maps did not turn up in any sweep, so none are cited. Visual details for the NYT, Washington Post and LA Times pieces come from secondary sources only.
