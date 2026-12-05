import { test } from "node:test";
import assert from "node:assert/strict";
import { countWords, taxYear } from "../../site/js/format.js";
import { la, sf } from "./region_fixture.mjs";

test("counts of a million or more read in millions", () => {
  assert.equal(countWords(1341274), "1.34 million");
});

test("smaller counts keep their digits, and a missing count is a dash", () => {
  assert.equal(countWords(913), "913");
  assert.equal(countWords(null), "—");
});

test("LA years read as they always have", () => {
  assert.equal(taxYear(1975, { region: la }), "1975 or earlier");
  assert.equal(taxYear(1962, { region: la }), "1975 or earlier");
  assert.equal(taxYear(1975, { short: true, region: la }), "≤1975");
  assert.equal(taxYear(1998, { region: la }), "1998");
  assert.equal(taxYear(1998, { short: true, region: la }), "1998");
  assert.equal(taxYear(null, { region: la }), "—");
});

test("San Francisco's estimated years read as about, at its 2007 floor or earlier", () => {
  assert.equal(taxYear(2007, { region: sf }), "2007 or earlier");
  assert.equal(taxYear(2007, { short: true, region: sf }), "≤2007");
  assert.equal(taxYear(2015, { region: sf }), "about 2015");
  assert.equal(taxYear(2015, { short: true, region: sf }), "~2015");
});

test("taxYear needs a region", () => {
  assert.throws(() => taxYear(1998, {}));
});

import { shortYears } from "../../site/js/rail.js";

test("chart year labels shorten to two digits; decades stay whole", () => {
  assert.deepEqual(["≤1975", "1976–79", "1980s", "1990s", "2000s", "2010s", "2020s"].map(shortYears),
    ["≤’75", "’76–79", "1980s", "1990s", "2000s", "2010s", "2020s"]);
  assert.deepEqual(["≤2007", "2008–11", "2012–15", "2016–19", "2020–22", "2023+"].map(shortYears),
    ["≤’07", "’08–11", "’12–15", "’16–19", "’20–22", "’23+"]);
});

import { groupEdges } from "../../site/js/rail.js";

test("neighborhood groups are labeled by the bounds between them", () => {
  // San Francisco's income quintiles: five brackets as wide as "176–202k" don't fit under five
  // columns, so the axis carries six bounds instead.
  const sf = [[30486, 121563], [121855, 152097], [152917, 175201], [175524, 201786], [201827, 247500]]
    .map(([from, to]) => ({ from, to }));
  assert.deepEqual(groupEdges(sf).map((v) => Math.round(v / 1000)), [30, 122, 153, 175, 202, 248]);
  assert.deepEqual(groupEdges([{ from: 8, to: 27 }, { from: 27, to: 32 }]), [8, 27, 32]);
});

import { worth, ratePct } from "../../site/js/format.js";

test("the rate is tax over taxable value, to as few decimals as make the sum check", () => {
  assert.equal(ratePct(4845, 412300), "1.175%");
  assert.equal(ratePct(7101, 600924), "1.1817%");
  assert.equal(ratePct(100, 0), "—");
  assert.equal(ratePct(0, 412300), "—");
  assert.equal(ratePct(null, 412300), "—");
});

test("taxable value × the shown rate comes to the tax, to the dollar", () => {
  // LA rate areas list rates to six decimals of a percent; San Francisco's is 1.18162182%.
  for (const rate of [0.01181682, 0.0118162182, 0.01173211, 0.01024567, 0.01434002]) {
    for (const tv of [7000, 412_300, 600_924, 1_305_983, 9_999_999, 38_320_052, 85_000_000]) {
      const tax = Math.round(tv * rate);
      const shown = parseFloat(ratePct(tax, tv));
      assert.equal(Math.round((tv * shown) / 100), tax, `${tv} at ${rate}: ${shown}%`);
    }
  }
});

test("estimated worth is rounded to two figures and marked, or says why there is none", () => {
  assert.equal(worth({ mkt: 312_000 }), "~$310k");
  assert.equal(worth({ mkt: 987_000 }), "~$990k");
  assert.equal(worth({ mkt: 996_000 }), "~$1.0M");
  assert.equal(worth({ mkt: 1_640_000 }), "~$1.6M");
  assert.equal(worth({ mkt: 9_960_000 }), "~$10M");
  assert.equal(worth({ mkt: 34_000_000 }), "~$34M");
  assert.equal(worth({ mkt: 72_400_000 }), "~$72M");
  assert.equal(worth({ nq: "size" }), "Not estimated");
  assert.equal(worth({ burned: "Eaton" }), "Burned");
  assert.equal(worth({}), "—");
});

import { levySource } from "../../site/js/rail.js";

test("levySource names the fiscal year only when the source gives one", () => {
  const source = { name: "LA County Auditor-Controller, 1% Property Tax Revenue Allocation Summary" };
  assert.equal(levySource({ source, fiscalYear: "2025-26" }), "Levy split: LA County Auditor-Controller, 2025-26");
  assert.equal(levySource({ source }), "Levy split: LA County Auditor-Controller");
  assert.equal(levySource({ source, fiscalYear: null }), "Levy split: LA County Auditor-Controller");
});
