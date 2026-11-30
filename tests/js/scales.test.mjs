import { test } from "node:test";
import assert from "node:assert/strict";
import {
  MODES, RAMP, BURNED, BURNED_CELL, NO_DATA, colorFor, colorExpression, cellFilter, houseColor, scaleFor,
  legendScale, legendButtons, choiceLabel, kindApplies, houseMode, isTractMode, hiddenProps,
} from "../../site/js/scales.js";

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
