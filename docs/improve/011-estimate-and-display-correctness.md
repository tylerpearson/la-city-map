# Plan 011: Minimum comps for a new buyer's tax, one value definition for recent sales, counted rate-area fallbacks, clean block street names

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, report back; do NOT edit
> `docs/improve/README.md` (the owner maintains the index).
>
> **Drift check (run first)**: `git diff --stat 6f64b7e..HEAD -- pipeline/parcels.py pipeline/quality.py pipeline/blocks.py pipeline/config.py pipeline/counties/la/adapter.py pipeline/counties/la/tra.py pipeline/counties/la/config.py tests/test_parcels.py tests/test_quality.py tests/test_blocks.py tests/test_tra.py tests/test_la_fetch.py DATA_VERSION docs/county-architecture.md site/method.html`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code; on a mismatch, STOP.

## Status

- **State**: DONE
- **Priority**: P1
- **Effort**: M (four small changes, one data version)
- **Risk**: MED (published totals move about 0.6%; 1,063 LA houses lose an estimate; 119 block headers change)
- **Depends on**: none (plan 010's gate must still pass the new figures; measured below, they do)
- **Category**: bug
- **Planned at**: commit `6f64b7e`, 2026-12-04
- **Findings**: audit #4 (no minimum comps), #5 (two definitions of a new buyer's tax), #6 (silent
  rate-area fallback), #11 (block street from the first address)

## Why this matters

The new buyer's tax is the site's central number, and it appears on real addresses. Today it is
built two ways. A house priced from comps gets a gross market value taxed with no exemption, so a
house with the homeowner's exemption shows the exemption's ~$70-85 as part of its Prop 13 "tax
break". A recent buyer with the same exemption shows a break of 0, and its "Est. worth" (shown on
the block receipts, `site/js/block.js:134`) is $7,000 low. Separately, a house with only one or two
recent sales within about 1.6 km gets a market value from those one or two sales, though the method
page promises the median of 15. Both errors feed the county totals.

Two smaller defects ride along. A tax rate area missing from the hand-placed LA rate file silently
gets the City of LA rate, and a levy row with an unreadable rate silently under-sums its area; neither
shows anywhere. And 119 block headers read like "1500 block of 1/2 Otterbein Ave" or "300 block of
31st St #UNIT   A" because the block's street is cut from its first house's address.

When this lands: every new buyer's tax uses one rule (market value less the house's own
exemptions, so a recent sale at market is exactly its own bill), no estimate rests on fewer than 5
sales, the LA stage refuses a roll with unknown rate areas or a rate file with an unreadable rate,
and block streets come from the record's direction and street fields. `DATA_VERSION` goes 7 → 8.

## Current state

### Files

- `pipeline/parcels.py` — display records and the market estimate.
  - `address(rec)` (lines 36–41) builds `"{house_no} {fraction} {direction} {street} #{unit}"`:
    ```python
    def address(rec):
        parts = [str(rec.house_no or ""), rec.fraction.strip(), rec.direction.strip(), rec.street.strip()]
        unit = rec.unit.strip()
        text = " ".join(p for p in parts if p).title()
        text = re.sub(r"(?<=\d)[A-Za-z]+", lambda m: m[0].lower(), text)  # "6Th St" -> "6th St"
        return f"{text} #{unit}" if unit else text
    ```
  - `Parcel` dataclass (lines 65–77, `slots=True`) has `pid props rate sort_key house_no city center
    sale_ppsf assessed comp_sqft area`; `assessed` is "land + improvements, before exemptions";
    `comp_sqft` is "median sq ft of the sales that priced it".
  - `from_record` (80–120): `tax = round(rec.net_taxable * rec.rate)` (89), `props["tv"] =
    rec.net_taxable` (92), `assessed = rec.land + rec.imp` (104), and for a recent house sale
    `sale_ppsf = assessed / sqft` (113–114).
  - `MarketEstimator._nearest` (156–165) widens over reach 1, 2, 4 cells of `CELL = 0.004°` and
    returns `near[: config.COMPS_K]` with **no minimum**:
    ```python
        for reach in (1, 2, 4):
            near = [...]
            if len(near) >= config.COMPS_K:
                break
        near.sort(key=...)
        return near[: config.COMPS_K]
    ```
  - `comps(c)` (171–177) returns `(median $/sqft, median sq ft)` of any non-empty `near`, else None.
  - `apply(parcel)` (179–199), the two definitions:
    ```python
        if parcel.sale_ppsf is not None:
            props["mkt"] = int(round(props["tax"] / parcel.rate, -3))      # net taxable value
            props["mktTax"], props["gap"] = props["tax"], 0                 # exemption inside
        else:
            comps = self.comps(parcel.center)
            if not (comps and comps[0]):
                return
            ppsf, parcel.comp_sqft = comps
            props["mkt"] = int(round(ppsf * props["sqft"], -3))           # gross (before exemptions)
            props["mktTax"] = round(props["mkt"] * parcel.rate)            # no exemption
            props["gap"] = props["mktTax"] - props["tax"]                  # exemption lands in gap
        if props["mktTax"] > 0:
            props["share"] = round(100 * props["tax"] / props["mktTax"])
    ```
- `pipeline/config.py` — `COMPS_K = 15` ("Nearest recent sales used to estimate a parcel's market $/sqft").
- `pipeline/quality.py` — `REASONS = ("assessed", "size", "built")` (15); `reason(p, ratios,
  year_floor)` (63–84) returns None when `p.comp_sqft is None or "mkt" not in props` (67), then
  `"assessed"` when `p.assessed < ASSESSED_FLOOR` (69–70), then the size and built rules; `flag`
  (87–101) pops `ESTIMATE_KEYS` and sets `props["nq"] = why`, returning a `Counter` by reason.
- `pipeline/stage.py:257` — `"quality": {"nonMarket": market.non_market, **{k: flags[k] for k in quality.REASONS}}`,
  so a new reason appears in `region.json`/`meta.json` with no stage change.
- `pipeline/blocks.py:69–70`:
  ```python
        faces.sort(key=_house_number)
        street = faces[0].props["addr"].split(" ", 1)[1]
  ```
- `pipeline/counties/la/adapter.py:85` — `rate=rates.get(row["TaxRateArea"], rates[config.DEFAULT_TRA]) / 100,`
  inside `record(row, rates)`; `Inputs.records()` (114–116) is `for row in self.store.roll(): yield record(row, self.rates)`.
- `pipeline/counties/la/tra.py:11–22` — `load_rates` skips a row whose `Area` is not digits
  (footers) **and** silently skips a digit-area row whose `Rate` won't parse (`except ValueError: continue`).
- `pipeline/counties/la/config.py:8–9` — `TRA_FILE = "data/raw/tra/x/TRA-2026-2027.csv"`,
  `DEFAULT_TRA = "00004"  # City of Los Angeles, used when a parcel's rate area is unknown`.
- `site/js/format.js:13–20` — any truthy `nq` reads "Not estimated"; the site needs no change for a
  new reason. `site/js/block.js:134` shows `mkt` as "Est. worth" on block receipts.
- `site/method.html` — line 49 (New buyer's tax: "…the 15 nearest houses reassessed since 2024, taxed
  at the house's own rate…"), 54 (Estimated worth: "…or, for a house whose tax was set by such a
  sale, its own taxable value"), 56–62 (No estimate list), 69 (SF "$995 million"), 72 ("Across the
  county the typical house pays 49%").
- `docs/county-architecture.md` — line 84 (LA `rate` row: "the `TaxRateArea`'s total rate (default
  00004) / 100"), 424–427 (round 2: recent buyer's "`mkt` is its taxable value (`tax / rate`)"),
  463–489 (round 3 quality reasons, `nq` values, `quality` keys), last section is "Additions (round 7…)".
- `DATA_VERSION` — contains `7`.
- `tools/check_build.py:40–50` (plan 010) — `PLAUSIBLE` bands; `noEstimate` = sum of
  `meta.regions[].quality` values / houses, band 0–0.05. The new `comps` reason is counted there,
  correctly (they are houses with no estimate).

### Facts measured for this plan (2026-12-04, read-only, in memory, over the main checkout's raw data)

The measurement ran the real pipeline functions in memory (records → shapes filter → areas →
estimate → `quality.flag` → `summaries`), reproducing the live `meta.json` exactly at baseline
(LA gap $9,366,986,998, SF $996,935,789). Then the proposed rules:

**#4 comp counts.** Of LA's houses estimated from comps, 1,239,870 had the full 15; 3,078 had fewer
(1 sale: 278, 2: 295, 3: 219, 4: 281, 5–14: 2,005). SF: 4 had fewer (5, 5, 7, 12).

| Floor | LA houses losing an estimate | LA net gap change | Top areas |
|---|---|---|---|
| 3 | 565 | −$3.2M | Hi Vista, Santa Monica Mountains, West Antelope Valley |
| **5** | **1,063** | **−$4.9M** | Hi Vista 194, West Antelope Valley 136, Santa Monica Mountains 117, Llano 100, Roosevelt 96 |
| 8 | 1,650 | −$8.8M | |
| 15 | 3,078 | −$19.3M | adds Agua Dulce 296, Malibu 260 |

Chosen: `COMPS_MIN = 5` — a median of 5 cannot be set by one or two outlier sales, and it leaves
ordinary hillside and coastal areas (Malibu, Agua Dulce) estimated. SF loses none at 5.

**#5 deduction.** Of LA's 1,341,759 houses, `assessed − tv` is 0 on 674,811, exactly 7,000 on
666,574, other positive on 165, negative (fixtures/personal property added) on 209. SF (94,394):
0 on 41,688, 7,000 on 51,915, other 494, negative 297. The rule "new buyer's taxable value = market
value − (assessed − tv)" therefore subtracts the homeowner's exemption where the house has it and
nothing otherwise, generically for both counties.

**Combined effect (floor 5 + one value definition)**, `meta.regions[].totals` before → after:

| | LA before | LA after | SF before | SF after |
|---|---|---|---|---|
| houses (with estimate) | 1,340,911 | 1,339,848 | 94,333 | 94,333 |
| paid | 10,995,059,409 | 10,989,288,927 | 1,168,807,993 | 1,168,807,993 |
| atMarket | 20,362,046,407 | 20,296,836,163 | 2,165,743,782 | 2,161,485,662 |
| gap | 9,366,986,998 | 9,307,547,236 (−0.63%) | 996,935,789 | 992,677,669 (−0.43%) |
| marketValue | 1,725,545,052,000 | 1,724,697,520,000 | 183,285,759,000 | 183,289,263,000 |
| over.houses / over.gap | 78,169 / −279,729,145 | 79,301 / −281,408,833 | 10,798 / −57,928,302 | 10,875 / −58,262,417 |
| breakdown.exemption | 666,530 / 5,887,367,489 | 666,167 / 5,830,691,633 | 52,407 / 635,858,201 | 52,407 / 631,575,654 |
| quality, sum of reasons | 522 | 1,585 (incl. `comps`) | 61 | 61 (`comps` 0) |
| median share over houses | 49 | 50 | 44 | 44 |

Plan 010 gate ratios stay inside their bands (e.g. LA `noEstimate` 1,585 / 1,341,759 = 0.0012).

**#6.** All 2,428,433 LA roll rows have a `TaxRateArea` in the rate file (13,396 areas): 0 fallbacks
today. The file has 79,929 digit-area rows, all with a parseable rate, and 2 footer rows
(`"(79929 rows affected)"`, `"Completion time: …"`). 49 rows sit in a zero-rate area (handled:
`apply` skips `rate <= 0`). Neither strict rule below fails on today's data.

**#11.** Block faces whose street changes: LA 116 of 159,324 (63 fraction, 53 unit), SF 3 of 7,862
(unit), e.g. `e-106th-st-1700-even-90002` "1/2 E 106th St" → "E 106th St",
`w-140th-st-4700-even-90250` "W 140th St #APT 000H" → "W 140th St", `anza-st-2900-even-94121`
"Anza St #3" → "Anza St". On every parcel the proposed `street_name(rec)` is a suffix-free part of
`address(rec)` (0 mismatches), so house `addr` strings stay byte-identical.

**Environment note.** The main checkout's `data/raw/county.sqlite` predates plan 009's count stamp,
so `pipeline/build.py --county la` (even with `--limit-bbox`) refuses it ("not a finished, checked
fetch"). Do not refetch. Step 6 checks LA in memory with that one check patched out, read-only.

### Conventions

- Python stdlib only. Constants carry a comment saying why. Docstrings are plain sentences.
- Tests: `unittest`, one class per behaviour, `tests/_path.py` puts `pipeline/` on the path;
  parcel-like fixtures are `SimpleNamespace` (see `tests/test_parcels.py:268–275`, `tests/test_quality.py:15–21`,
  `tests/test_blocks.py:12–16`).
- Commit style: plain imperative sentence, no prefix, ending with a blank line and
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` (see `git log`).
- Site copy: no taglines or helper text; state the rule.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Python tests | `python3 -m unittest discover -s tests` | `OK` |
| JS tests | `node --test "tests/js/"*.test.mjs` | `fail 0` |
| One module | `python3 -m unittest tests.test_parcels tests.test_quality -v` | all `ok` |
| In-memory check | Step 6 script | the numbers in Step 6 |

## Scope

**In scope** (the only files you should modify):
- `pipeline/config.py`, `pipeline/parcels.py`, `pipeline/quality.py`, `pipeline/blocks.py`
- `pipeline/counties/la/adapter.py`, `pipeline/counties/la/tra.py`, `pipeline/counties/la/config.py`
- `tests/test_parcels.py`, `tests/test_quality.py`, `tests/test_blocks.py`, `tests/test_tra.py`,
  `tests/test_la_fetch.py` (only to add tests)
- `DATA_VERSION`, `docs/county-architecture.md`, `site/method.html`

**Out of scope** (do NOT touch):
- The non-market test (`_non_market`, skipped below `COMPS_K`) — unchanged; a house priced by ≥5
  sales may still include an untested sparse-area sale. Note it, don't fix it.
- `site/js/*` — `nq` is generic, `mkt`/`mktTax` keep their meaning.
- `tools/check_build.py` bands, `pipeline/stage.py`, `pipeline/summaries.py`, `pipeline/merge.py`,
  `pipeline/counties/sf/*` (SF's rate is one constant; `validate.py` targets are unaffected).
- Putting a rate-fallback count into `meta.json`: it would be summed into the gate's `noEstimate`
  and is 0 on every publishable build. The stage log and the refusal are the record.
- `docs/improve/README.md`; anything in the main checkout; anything under `data/raw`.
- Never run `tools/deploy.sh`, `tools/upload_tiles.sh`, `tools/publish_data.sh` or wrangler; never
  run a full build or a fetch.

## Git workflow

- Work in `/Users/tylerpearson/projects/prop13-map-wt/improve-pipeline` on its current branch
  (or the worktree the operator assigns).
- One commit per step. Messages, e.g. "Leave a house unestimated with fewer than five sales",
  "Price a new buyer's tax after the house's own exemptions", "Refuse unknown LA rate areas and
  unreadable rates", "Take a block's street from its record", "Bump DATA_VERSION to 8 and document
  the estimate rules".
- Do NOT push or open a PR.

## Steps

### Step 1: A minimum of five sales for an estimate (#4)

`pipeline/config.py`, after `COMPS_K`:

```python
# Fewest recent sales an estimate may rest on: a median of 5 can't be set by one or two outliers
# (a teardown, a luxury sale). Fewer within _nearest's reach (about 1.6 km) and the house gets
# nq "comps".
COMPS_MIN = 5
```

`pipeline/parcels.py`:
- `Parcel`: add `comp_count: int | None = None  # how many sales priced it` after `comp_sqft`.
- `MarketEstimator.comps(c)`: return `(median $/sqft, median sq ft, len(near))`; update the docstring.
- `apply`: `ppsf, parcel.comp_sqft, parcel.comp_count = comps`. Leave the "no comps at all" return
  as is (such a house gets no estimate and no `nq`, as today).

`pipeline/quality.py`:
- `import config`; `REASONS = ("assessed", "comps", "size", "built")`.
- Module docstring: add `"comps": fewer than config.COMPS_MIN recent sales nearby`.
- In `reason`, right after the `"assessed"` check:
  ```python
    if p.comp_count is not None and p.comp_count < config.COMPS_MIN:
        return "comps"
  ```
  (`is not None` keeps the test fixtures and any caller without a count unaffected.)

Tests:
- `tests/test_parcels.py` `Market`: a house with 4 sales in reach gets `comp_count == 4` and an
  estimate from `apply` (apply does not drop it); with the 15-sale fixture `comp_count == 15`.
  Fix any test unpacking `comps()` as a 2-tuple (`grep -n "comps(" tests/`).
- `tests/test_quality.py`: give the `house()` helper a `comp_count=15` keyword and attribute;
  `comp_count=4` → `reason` is `"comps"`; `comp_count=5` → None; placeholder `assessed=10` with
  `comp_count=4` → `"assessed"`; `flag` drops `ESTIMATE_KEYS`, keeps `tpsf`, and counts `comps`.

**Verify**: `python3 -m unittest tests.test_parcels tests.test_quality` → `OK`.

### Step 2: One definition of a new buyer's tax (#5)

Rule: **a new buyer's taxable value is the market value less the house's own exemptions,
`mkt − (assessed − tv)`**, floored at 0; a recent sale at market has `mkt = assessed`, so its new
buyer's tax is exactly its tax (gap 0, share 100) and its estimated worth is its assessed value
before exemptions.

In `MarketEstimator.apply`:

```python
        props = parcel.props
        ...
        exempt = parcel.assessed - props["tv"]  # the roll's exemptions net of fixtures; a new owner gets the same
        if parcel.sale_ppsf is not None:
            props["mkt"] = int(round(parcel.assessed, -3))
            props["mktTax"], props["gap"] = props["tax"], 0
        else:
            ...
            props["mkt"] = int(round(ppsf * props["sqft"], -3))
            props["mktTax"] = round(max(0, props["mkt"] - exempt) * parcel.rate)
            props["gap"] = props["mktTax"] - props["tax"]
```

(Compute `exempt` only where used if you prefer; keep `recent sale → mktTax = tax` exact rather than
recomputing it.) Update `apply`'s docstring: "its market value is its assessed value; every new
buyer's tax is the market value less the house's own exemptions (`assessed − tv`), times its rate."

Tests in `tests/test_parcels.py` `Market` (the `subject()` helper needs `assessed` and `props["tv"]`;
default `assessed=300_000`, `tv=300_000` so existing expectations hold):
- `test_old_base_year` unchanged (no exemption): mkt 500,000, mktTax 5,000, gap 2,000.
- new: `tv = assessed − 7000` → mktTax `round((500_000 − 7_000) × 0.01)` = 4,930, gap 1,930.
- new: recent sale with `assessed=607_400`, `tv=600_400`, tax 6,004 → mkt 607,000, mktTax 6,004, gap 0, share 100.
- new: deduction larger than the estimate → mktTax 0 and no `share`.

**Verify**: `python3 -m unittest tests.test_parcels tests.test_quality` → `OK`.

### Step 3: Refuse unknown LA rate areas and unreadable rates (#6)

`pipeline/counties/la/tra.py` `load_rates`: keep skipping non-digit `Area` rows (footers). For a
digit-area row whose `Rate` does not parse, raise
`ValueError(f"{path}: area {area} has rate {rate!r}, not a number; fix or replace the TRA file")`
instead of `continue`. Update the module docstring.

`pipeline/counties/la/config.py`, beside `DEFAULT_TRA`:

```python
# Roll rows a build may give DEFAULT_TRA's rate because their rate area is not in TRA_FILE. 0: a new
# fiscal year's file must list every area on the roll. Raise it only for a year whose file lags new
# areas, knowing those parcels show the City of LA's rate.
UNKNOWN_TRA_MAX = 0
```

`pipeline/counties/la/adapter.py`:
- `from collections import Counter`; add

  ```python
  def check_rate_areas(unknown, limit=config.UNKNOWN_TRA_MAX):
      """Refuse a roll with more than `limit` rows whose rate area ({area: rows}) isn't in the TRA
      file; report any that are let through."""
  ```
  Over `limit`: `SystemExit(f"{n:,} roll rows have a rate area missing from {config.TRA_FILE} (e.g. {first five areas}); update the file")`.
  `0 < n <= limit`: print one line to stderr naming the count and that they use `DEFAULT_TRA`'s rate.
- `Inputs.records()`: count `row["TaxRateArea"]` not in `self.rates` in a `Counter` while yielding,
  then call `check_rate_areas(unknown)` after the loop. (`records()` reads every roll row even under
  `--limit-bbox`, so the count is county-wide.) `record()` keeps its `rates.get(..., DEFAULT_TRA)`.

Tests:
- `tests/test_tra.py`: a digit-area row with rate `"abc"` raises `ValueError` naming the area; the
  existing footer test still passes.
- `tests/test_la_fetch.py` (or `test_parcels.py`, beside `test_unknown_tra_uses_default`, which
  stays): `check_rate_areas(Counter(), 0)` returns None; `Counter({"99999": 2})` with limit 0
  raises `SystemExit` mentioning `99999`; with limit 2 it returns None.

**Verify**: `python3 -m unittest tests.test_tra tests.test_la_fetch tests.test_parcels` → `OK`; and
`python3 -I -c "import sys; sys.path.insert(0,'pipeline'); from counties.la import tra; print(len(tra.load_rates('data/raw/tra/x/TRA-2026-2027.csv')))"` → `13396`.

### Step 4: A block's street from its record (#11)

`pipeline/parcels.py`:
- Add `street_name(rec)` above `address`: direction and street, title case, ordinals lower
  (`"W 6th St"`), the same text `address` produces after the house number and fraction:
  ```python
  def street_name(rec):
      """The street as addresses show it: direction and street, title case ("W 6th St")."""
      text = " ".join(p for p in (rec.direction.strip(), rec.street.strip()) if p).title()
      return re.sub(r"(?<=\d)[A-Za-z]+", lambda m: m[0].lower(), text)  # "6Th St" -> "6th St"
  ```
- Rewrite `address` to join `str(rec.house_no or "")`, `rec.fraction.strip()` (title-cased) and
  `street_name(rec)`, then the unit — output must be byte-identical (existing `Address` tests pin it).
- `Parcel`: add `street: str = ""  # street_name(rec); never in props or tiles`; set it in `from_record`.

`pipeline/blocks.py:70`: `street = faces[0].street` (every face's houses share the key's direction and
street). Update `block_faces`' docstring if it mentions the address.

Tests:
- `tests/test_parcels.py` `Address`: `street_name` of the `1234 1/2 N FIGUEROA ST #5` row is
  `"N Figueroa St"`; of `1400 W 153RD ST` is `"W 153rd St"`; `from_record(...).street` is set.
- `tests/test_blocks.py`: helpers gain `street="Elm St"` (and `"N Dianthus St"` in
  `test_direction_prefixed_key`); new test: first house `"101 1/2 Elm St #A"` → face street `"Elm St"`.

**Verify**: `python3 -m unittest tests.test_parcels tests.test_blocks tests.test_counties` → `OK`.

### Step 5: DATA_VERSION and the written rules

- `DATA_VERSION`: `8`.
- `docs/county-architecture.md`:
  - LA mapping table, `rate` row: "the `TaxRateArea`'s total rate / 100; a roll with more than
    `config.UNKNOWN_TRA_MAX` (0) rows whose area is missing from the TRA file, or a TRA row with an
    unreadable rate, stops the stage (`DEFAULT_TRA` 00004 for rows let through)".
  - Round 2 recent-buyer sentence: change "its `mkt` is its taxable value (`tax / rate`)" to "its
    `mkt` is its assessed value (round 8)".
  - Round 3: list `nq: "comps"` with the others; `quality` keys become `{nonMarket, assessed, comps, size, built}`.
  - New last section `## Additions (round 8: estimate rules, DATA_VERSION 8)`: the `COMPS_MIN` (5) floor
    and `nq: "comps"`; the one definition (`mktTax = round(max(0, mkt − (assessed − tv)) × rate)`;
    a recent sale's `mkt` is its assessed value, `mktTax` its tax); the rate-area refusal; block
    `street` from `parcels.street_name`. Then the measured effect from this plan's table (LA: 1,063
    houses lose an estimate, gap −0.63%; SF: gap −0.43%; 119 block streets change). End with
    "**meta.json:** `quality` gains `comps`. **Tiles, cells, search:** same fields."
- `site/method.html`:
  - New buyer's tax (49): "…square footage times the median assessed value per square foot of the
    15 nearest houses reassessed since 2024, less the house's own exemptions such as the homeowner's
    $7,000, taxed at the house's own rate." Keep the rest.
  - Estimated worth (54): "…or, for a house whose tax was set by such a sale, its own assessed value."
  - No estimate list: add first-level item `<li><strong>Too few sales.</strong> Fewer than 5 houses
    reassessed since 2024 within about 1.6 km.</li>` after Placeholder value.
  - 69: "$995 million" → "$993 million"; 72: "49%" → "50%". Leave the quintile figures (44%, 54%;
    SF 41%, 52%) for the owner (Maintenance notes).

**Verify**: `cat DATA_VERSION` → `8`; `grep -c "Too few sales\|own assessed value\|own exemptions" site/method.html` → `3`;
`grep -n "round 8" docs/county-architecture.md` → at least 2 hits.

### Step 6: Check the real data in memory, read-only

Write this script to your scratch directory (not the repo) and run it from the worktree root for
`sf`, then `la` (LA takes ~3 minutes and ~3.5 GB). It only reads `data/raw`; the LA store's
count-stamp check is patched out in memory because that store predates plan 009 (see Current state).

```python
import importlib, json, sys
from pathlib import Path
sys.path.insert(0, "pipeline")
import blocks, parcels as P, quality, shapes, summaries
cid = sys.argv[1]
ad = importlib.import_module(f"counties.{cid}.adapter")
if cid == "la":
    ad.la_fetch.store_problems = lambda db: []   # read-only check; the store predates the stamp
cfg, inputs = ad.COUNTY.config, ad.COUNTY.open()
by, un = {}, {}
for rec in inputs.records():
    (by if rec.center else un)[rec.pid] = rec
keep = {}
for pid, text in inputs.shapes():
    if pid in by: keep[pid] = P.from_record(by[pid], cfg, inputs.perimeters)
    elif pid in un: keep[pid] = P.from_record(un[pid], cfg, inputs.perimeters, shapes.ring_centroid(json.loads(text)))
del by, un
ps = list(keep.values())
for p in ps: p.area = inputs.areas.at(p.center)
m = P.MarketEstimator(ps, cfg)
for p in ps: m.apply(p)
flags = quality.flag(ps, cfg)
houses = [p for p in ps if p.props["kind"] == "h"]
faces = blocks.block_faces(sorted(ps, key=lambda p: p.sort_key), cfg)
print(json.dumps({"totals": summaries.gap_totals(houses), "quality": dict(flags),
                  "badStreets": sum(("/" in f["street"]) or ("#" in f["street"]) for f in faces),
                  "faces": len(faces)}))
```

**Verify** (exact, from this plan's measurement):
- `sf`: totals `houses` 94,333, `atMarket` 2,161,485,662, `gap` 992,677,669, `marketValue`
  183,289,263,000, `over` {10,875, −58,262,417}; quality `comps` 0, `size` 60, `built` 1;
  `badStreets` 0; `faces` 7,862.
- `la`: totals `houses` 1,339,848, `paid` 10,989,288,927, `atMarket` 20,296,836,163, `gap`
  9,307,547,236, `marketValue` 1,724,697,520,000, `over` {79,301, −281,408,833}; quality values sum
  to 1,585 with `assessed` 12 (the split between `comps`, `size` and `built` may differ slightly from
  1,063/392/118 because `comps` is checked before size and built); `badStreets` 0; `faces` 159,324;
  no SystemExit about rate areas.
Delete the scratch script afterwards.

### Step 7: Full test run

**Verify**: `python3 -m unittest discover -s tests` → `OK`; `node --test "tests/js/"*.test.mjs` → `fail 0`.

## Test plan

- `tests/test_parcels.py`: `comp_count` recorded; exemption-consistent `mktTax`/`gap` (no exemption,
  $7,000 exemption, deduction above estimate); recent sale `mkt = assessed`, gap 0, share 100;
  `street_name` cases; `from_record` sets `street`; `address` output unchanged.
- `tests/test_quality.py`: `comps` reason at 4, none at 5, `assessed` wins over `comps`, `flag` counts it.
- `tests/test_blocks.py`: face street from `Parcel.street`, fraction/unit first house.
- `tests/test_tra.py`: unreadable rate raises. `check_rate_areas`: 0 ok, over limit raises, at limit ok.
- Pattern: existing classes in each file (`Market`, `Address`, `BlockFaces`, `LoadRates`).

## Done criteria

- [ ] `python3 -m unittest discover -s tests` prints `OK`; `node --test "tests/js/"*.test.mjs` reports `fail 0`
- [ ] Step 6 prints the expected SF and LA figures
- [ ] `cat DATA_VERSION` → `8` (bumped once)
- [ ] `grep -n 'split(" ", 1)\[1\]' pipeline/blocks.py` → nothing
- [ ] `grep -n "tax\"\] / parcel.rate" pipeline/parcels.py` → nothing
- [ ] `grep -n "except ValueError" pipeline/counties/la/tra.py` → nothing (or only re-raising)
- [ ] `git status` shows changes only to in-scope files; no scratch outputs left

## STOP conditions

Stop and report back (do not improvise) if:

- The excerpts in "Current state" don't match the live code.
- Step 6 differs from the expected figures by more than rounding in a way you cannot trace to the
  `comps`-before-`size` ordering (report both outputs), or LA raises the rate-area SystemExit.
- Rewriting `address` changes any existing `Address` test or any house `addr` (Step 6's face count
  or a test would show it).
- A test outside the in-scope list fails because of the new `Parcel` fields or the 3-tuple from
  `comps()`, and fixing it needs a non-test file outside scope.
- `tools/check_build.py`'s `PLAUSIBLE` bands would reject the Step 6 figures.
- The owner's rule turns out to be "no exemption for a new buyer" (gross both ways): that is a
  different Step 2; stop rather than mixing.

## Maintenance notes

- The full rebuild and publish happen with the owner: `DATA_VERSION` 8 means every stage must be
  rebuilt before merge. After it, refresh the method page's quintile figures (LA 44%/54%, SF
  41%/52%) and re-check "50%" and "$993 million" against the new `meta.json`/`fairness.json`.
- Reviewer: check that the recent-sale branch keeps `mktTax == tax` exactly, and that `comps` is
  counted in `region.quality` (it joins the gate's `noEstimate`, which is intended).
- `UNKNOWN_TRA_MAX = 0` will stop a future fiscal-year build whose TRA file lacks new areas; that is
  the point. The TRA file's footer states its row count (`(79929 rows affected)`); checking it would
  catch a truncated download — deferred, small.
- Deferred: the non-market test still skips sales with fewer than 15 neighbours, so a sparse-area
  family transfer can be one of an estimate's ≥5 comps.
- The SF `situs` unit text that leaked into 3 SF block headers is now fixed by the same rule; no
  SF adapter change.
