import { test } from "node:test";
import assert from "node:assert/strict";
import { receiptPair } from "../../site/js/block.js";

const house = (addr, tax, sqft, extra = {}) => ({ addr, tax, sqft, tpsf: tax / sqft, ...extra });
const burned = (addr, tax) => ({ addr, tax, sqft: 0, burned: "Eaton" });

test("receiptPair compares the lowest and highest tax per sq ft", () => {
  const a = house("1 Elm St", 1000, 1000);
  const b = house("3 Elm St", 9000, 1000);
  const pair = receiptPair([b, house("5 Elm St", 4000, 1000), a]);
  assert.equal(pair.low, a);
  assert.equal(pair.high, b);
  assert.equal(pair.ratio, 9);
});

test("receiptPair ignores burned lots", () => {
  const a = house("1 Elm St", 1000, 1000);
  const b = house("3 Elm St", 2000, 1000);
  const pair = receiptPair([burned("5 Elm St", 100), a, burned("7 Elm St", 50000), b]);
  assert.equal(pair.low, a);
  assert.equal(pair.high, b);
});

test("receiptPair has no pair with fewer than two standing houses", () => {
  assert.equal(receiptPair([burned("1 Elm St", 100), burned("3 Elm St", 200), house("5 Elm St", 1000, 1000)]), null);
  assert.equal(receiptPair([burned("1 Elm St", 100), burned("3 Elm St", 200)]), null);
});

test("receiptPair falls back to bills among standing houses without sizes", () => {
  const a = { addr: "1 Elm St", tax: 900 };
  const b = { addr: "3 Elm St", tax: 3000 };
  const pair = receiptPair([b, burned("5 Elm St", 10), a]);
  assert.deepEqual([pair.low, pair.high, pair.ratio], [a, b, null]);
});
