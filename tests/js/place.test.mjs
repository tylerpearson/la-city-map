import { test } from "node:test";
import assert from "node:assert/strict";
import { tipCorner, anchorShift } from "../../site/js/place.js";

const box = { width: 375, height: 300 };
const tip = { width: 200, height: 120 };

test("a tip sits below and right of the point when it fits", () => {
  assert.deepEqual(tipCorner({ x: 20, y: 30 }, tip, box), { x: 34, y: 44 });
});

test("a tip near the right or bottom edge flips to the other side", () => {
  assert.deepEqual(tipCorner({ x: 300, y: 250 }, tip, box), { x: 86, y: 116 });
});

test("a tip wider than the room on either side is clamped inside the box", () => {
  const wide = { width: 340, height: 40 };
  const { x } = tipCorner({ x: 180, y: 10 }, wide, box);
  assert.ok(x >= 0 && x + wide.width <= box.width, `x=${x}`);
});

test("a tip wider than the box starts at its left edge", () => {
  assert.equal(tipCorner({ x: 100, y: 10 }, { width: 500, height: 20 }, box).x, 0);
});

test("the chart tip's shift follows its anchor and stays within 0-1", () => {
  assert.equal(anchorShift(0.1), 0.1);
  assert.equal(anchorShift(-0.2), 0);
  assert.equal(anchorShift(1.3), 1);
});
