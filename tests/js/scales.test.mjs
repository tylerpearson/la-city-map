import { test } from "node:test";
import assert from "node:assert/strict";
import {
  MODES, RAMP, BURNED, BURNED_CELL, NO_DATA, colorFor, colorExpression, cellFilter, houseColor, scaleFor,
  legendScale, legendButtons, choiceLabel, kindApplies, houseMode, isTractMode, hiddenProps, reconcile,
} from "../../site/js/scales.js";
import { la, sf, regions } from "./region_fixture.mjs";

test("share: a low share is the darkest color, at and above 90% the lightest", () => {
  assert.equal(colorFor("share", 10), RAMP.at(-1));
  assert.equal(colorFor("share", 95), RAMP[0]);
  assert.equal(colorFor("share", 250), RAMP[0]);
});

test("share over cells uses its own breaks and has no gray", () => {
  assert.equal(colorFor("share", 42, "cells"), RAMP.toReversed()[1]);
  assert.equal(colorFor("share", 42), RAMP.toReversed()[2]);
  assert.equal(scaleFor("share", "cells").noData, null);
  assert.equal(scaleFor("share", "cells").prop, "share");
});

const rampOf = (expr) => expr.find((e) => Array.isArray(e) && e[0] === "step");
const stepsOf = (expr) => rampOf(expr).slice(3).filter((_, i) => i % 2 === 0);

test("share's color expressions step at the parcel and cell breaks", () => {
  assert.deepEqual(stepsOf(colorExpression("share")), [20, 35, 50, 70, 90]);
  assert.deepEqual(stepsOf(colorExpression("share", "cells")), [40, 45, 50, 55, 65]);
});

test("the share legend stays untitled: its button names it", () => {
  assert.equal(legendScale("share").label, MODES.share.label);
  assert.equal(legendScale("share", "cells").label, MODES.share.label);
});

test("legend buttons: one per ungrouped mode and one per group, in MODES order", () => {
  const buttons = legendButtons();
  assert.deepEqual(buttons.map((b) => b.label), ["Tax break", "Year tax set", "Tax per sq ft", "Neighborhoods"]);
  assert.deepEqual(buttons[0], { group: "break", label: "Tax break", modes: ["gap", "share"] });
  assert.deepEqual(buttons[3].modes, ["income", "seniors", "longtime", "renters"]);
  const every = buttons.flatMap((b) => b.modes ?? [b.mode]);
  assert.deepEqual(every.toSorted(), Object.keys(MODES).toSorted());
});

test("sub-buttons name grouped modes by their choice, else their label", () => {
  assert.equal(choiceLabel("gap"), "Dollars");
  assert.equal(choiceLabel("share"), "Share of new buyer's tax");
  assert.equal(choiceLabel("income"), "Income");
});

test("share is a houses-only parcel mode", () => {
  assert.equal(kindApplies("share"), false);
  assert.equal(houseMode("share"), "share");
  assert.equal(isTractMode("share"), false);
});

const PARCEL_MODES = Object.keys(MODES).filter((m) => !isTractMode(m));
const burnedCell = [">=", ["coalesce", ["get", "burnedPct"], 0], BURNED_CELL];

test("burned lots are the first case in every parcel mode, at both levels", () => {
  assert.ok(PARCEL_MODES.includes("share"));
  for (const mode of PARCEL_MODES) {
    assert.deepEqual(colorExpression(mode).slice(0, 3), ["case", ["has", "burned"], BURNED], mode);
    assert.deepEqual(colorExpression(mode, "cells").slice(0, 3), ["case", burnedCell, BURNED], mode);
  }
});

test("exempt parcels still draw gray after the burned case", () => {
  assert.deepEqual(colorExpression("gap").slice(3, 5), [["has", "ex"], NO_DATA]);
});

test("tract modes have no burned class", () => {
  for (const mode of Object.keys(MODES).filter(isTractMode)) {
    assert.ok(!JSON.stringify(colorExpression(mode)).includes("burned"), mode);
  }
});

test("cells draw where the mode has a value or the cell is mostly burned", () => {
  assert.deepEqual(cellFilter("year"), ["any", ["has", "pre"], burnedCell]);
  assert.deepEqual(cellFilter("share"), ["any", ["has", "share"], burnedCell]);
});

test("houseColor: ash for a burned lot, else the mode's color for its value", () => {
  assert.equal(houseColor("year", { by: 1975, burned: "Eaton" }), BURNED);
  assert.equal(houseColor("share", { burned: "Palisades" }), BURNED);
  assert.equal(houseColor("share", { share: 10 }), colorFor("share", 10));
  assert.equal(houseColor("gap", {}), NO_DATA);
});

test("BURNED is neither a ramp step nor the gray", () => {
  assert.ok(!RAMP.includes(BURNED));
  assert.notEqual(BURNED, NO_DATA);
});

test("a tooltip shows one fact per mode group: the active mode's, else the group's first", () => {
  assert.deepEqual([...hiddenProps("gap")].filter((p) => p === "gap" || p === "share"), ["share"]);
  assert.deepEqual([...hiddenProps("share")].filter((p) => p === "gap" || p === "share"), ["gap"]);
  assert.deepEqual([...hiddenProps("year")].filter((p) => p === "gap" || p === "share"), ["share"]);
  assert.ok(!hiddenProps("year").has("by") && !hiddenProps("year").has("tpsf"));
});

// ---------- regions ----------

test("LA keeps the shared breaks and labels", () => {
  assert.deepEqual(scaleFor("year", "parcels", la).breaks, MODES.year.breaks);
  assert.equal(legendScale("year", "parcels", la).label, "Year tax set");
  assert.equal(legendScale("year", "cells", la).label, "Tax set before 1990");
  assert.deepEqual(scaleFor("year", "cells", la).breaks, MODES.year.cells.breaks);
});

test("San Francisco's year scale cuts at 2007 and says it is estimated", () => {
  assert.deepEqual(scaleFor("year", "parcels", sf).breaks, [2008, 2012, 2016, 2020, 2023]);
  assert.deepEqual(legendScale("year", "parcels", sf).ticks, ["2008", "2012", "2016", "2020", "2023"]);
  assert.equal(legendScale("year", "parcels", sf).label, "Estimated year tax set");
  assert.equal(legendScale("year", "cells", sf).label, "Tax set 2007 or earlier, estimated");
  assert.deepEqual(scaleFor("year", "cells", sf).breaks, sf.scales.year.cells.breaks);
  assert.equal(scaleFor("year", "cells", sf).prop, "pre");
});

test("modes San Francisco doesn't override keep the shared breaks there", () => {
  for (const mode of ["gap", "share", "tpsf", "seniors", "longtime", "renters"]) {
    assert.deepEqual(scaleFor(mode, "parcels", sf).breaks, MODES[mode].breaks, mode);
  }
  assert.deepEqual(scaleFor("share", "cells", sf).breaks, MODES.share.cells.breaks);
});

test("San Francisco's income scale is its own; LA's is the shared one", () => {
  assert.deepEqual(scaleFor("income", "parcels", sf).breaks, [100000, 125000, 150000, 175000, 200000]);
  assert.deepEqual(legendScale("income", "parcels", sf).ticks, ["$100k", "$125k", "$150k", "$175k", "$200k"]);
  assert.deepEqual(scaleFor("income", "parcels", la).breaks, MODES.income.breaks);
});

test("colorFor and houseColor use the region's breaks", () => {
  // 2010: past LA's 2000 break, below SF's 2012
  assert.equal(colorFor("year", 2010, "parcels", la), RAMP.toReversed()[4]);
  assert.equal(colorFor("year", 2010, "parcels", sf), RAMP.toReversed()[1]);
  assert.equal(houseColor("year", { by: 2010 }, sf), RAMP.toReversed()[1]);
  assert.equal(houseColor("year", { by: 2010, burned: "Eaton" }, sf), BURNED);
});

test("a mode no region overrides is one expression, the same as without regions", () => {
  assert.deepEqual(colorExpression("gap", "parcels", regions.list), colorExpression("gap"));
  assert.deepEqual(colorExpression("share", "cells", regions.list), colorExpression("share", "cells"));
  assert.deepEqual(colorExpression("renters", "parcels", regions.list), colorExpression("renters"));
});

test("an overridden mode matches each feature's rg, the default region taking the rest", () => {
  for (const [mode, level] of [["year", "parcels"], ["year", "cells"], ["income", "parcels"]]) {
    const expr = colorExpression(mode, level, regions.list);
    assert.deepEqual(expr.slice(0, 2), ["match", ["to-string", ["get", "rg"]]]);
    assert.deepEqual([expr[2], expr[4]], ["sd", "sf"]);
    assert.deepEqual(stepsOf(expr[3]), scaleFor(mode, level, regions.byId("sd")).breaks);
    assert.deepEqual(stepsOf(expr[5]), scaleFor(mode, level, sf).breaks);
    assert.deepEqual(expr[6], colorExpression(mode, level));
    assert.equal(expr.length, 7);
  }
  assert.deepEqual(colorExpression("income", "parcels", regions.list)[3], colorExpression("income"));
});

test("San Diego's years, floored at 2000, use the whole ramp: the floor alone is darkest", () => {
  const sd = regions.byId("sd");
  const { colors } = scaleFor("year", "parcels", sd);
  assert.equal(colorFor("year", 2000, "parcels", sd), colors[0]);
  assert.equal(colorFor("year", 2001, "parcels", sd), colors[1]);
  assert.equal(colorFor("year", 2025, "parcels", sd), colors[5]);
});

test("with one region an override still applies, with no match", () => {
  assert.deepEqual(colorExpression("year", "parcels", [la]), colorExpression("year"));
});

test("a region change clears the chart's range and pin", () => {
  const prev = { mode: "gap", level: "cells", region: "la", range: [0, 1975], pinned: [0, 1975] };
  assert.deepEqual(reconcile({ ...prev, region: "sf" }, prev), { ...prev, region: "sf", range: null, pinned: null });
  assert.deepEqual(reconcile({ ...prev, range: [1976, 1979] }, prev), { ...prev, range: [1976, 1979] });
});
