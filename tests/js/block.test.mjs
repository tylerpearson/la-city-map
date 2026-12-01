import { test } from "node:test";
import assert from "node:assert/strict";
import "./fake_dom.mjs";
import { receiptPair, headLines } from "../../site/js/block.js";
import { la, sf } from "./region_fixture.mjs";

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

const face = (extra = {}) => ({ street: "Monteith Dr", hundred: 3700, side: "odd", houses: [], ...extra });

test("headLines starts with the block's area", () => {
  const lines = headLines(face({ area: "View Park-Windsor Hills" }), [house("3731 Monteith Dr", 900, 1000)], la);
  assert.equal(lines[0].getAttribute("class"), "area");
  assert.equal(lines[0].textContent, "View Park-Windsor Hills");
});

test("headLines has no area line for a block without one", () => {
  const lines = headLines(face(), [house("3731 Monteith Dr", 900, 1000)], la);
  assert.ok(lines.every((line) => line.getAttribute("class") !== "area"));
});

const premium = { new: 7.45, old: 1.27 };
const newcomer = (region) => headLines(face({ premium }), [house("3731 Monteith Dr", 900, 1000)], region).at(-1).textContent;

test("the newcomer line names LA's cutoffs as it always has", () => {
  assert.equal(newcomer(la), "Tax set since 2024: $7.45 per sq ft; before 1990: $1.27");
});

test("in San Francisco the newcomer line's old side is the estimate's floor", () => {
  assert.equal(newcomer(sf), "Tax set since 2024: $7.45 per sq ft; 2007 or earlier: $1.27");
});
