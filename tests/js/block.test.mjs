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

import { receipt, houseTable } from "../../site/js/block.js";

const year = (by) => String(by);
const lines = (node) => {
  const out = [];
  const walk = (n) => {
    const cls = n.getAttribute?.("class");
    if (cls === "line" || cls === "total" || cls === "est") out.push(n.childNodes.map((c) => c.textContent));
    else n.childNodes?.forEach(walk);
  };
  walk(node);
  return out;
};

test("a receipt works taxable value × rate = tax on value, ÷ size, then the estimate apart", () => {
  const x = house("3731 Monteith Dr", 4845, 1850, { by: 1998, tv: 412300, mkt: 1_640_000 });
  assert.deepEqual(lines(receipt(x, year)), [
    ["Tax set in", "1998"],
    ["Taxable value", "$412,300"],
    ["× Rate", "1.175%"],
    ["= Tax on value", "$4,845"],
    ["÷ Size", "1,850 sq ft"],
    ["= Per sq ft", "$2.62"],
    ["Est. worth", "~$1.6M"],
  ]);
});

test("a house with no estimate has no estimate line", () => {
  const x = house("1 Elm St", 4845, 1850, { by: 1998, tv: 412300, nq: "built" });
  assert.ok(lines(receipt(x, year)).every(([k]) => k !== "Est. worth"));
});

test("a large taxable value stays in whole dollars, so the sum checks", () => {
  const x = house("2845 Broadway", 452_801, 13_278, { by: 2014, tv: 38_320_052, mkt: 34_000_000 });
  const rows = Object.fromEntries(lines(receipt(x, year)));
  assert.equal(rows["Taxable value"], "$38,320,052");
  assert.equal(Math.round((38_320_052 * parseFloat(rows["× Rate"])) / 100), 452_801);
  assert.equal(rows["Est. worth"], "~$34M");
});

test("a house with no tax on its value has no rate line and is not compared", () => {
  const zero = house("1 Elm St", 0, 1850, { by: 1998, tv: 412300 });
  assert.deepEqual(lines(receipt(zero, year)).map(([k]) => k), ["Tax set in", "Tax on value", "÷ Size", "= Per sq ft"]);
  const a = house("2 Elm St", 4845, 1850, { by: 1998, tv: 412300 });
  const b = house("3 Elm St", 9690, 1850, { by: 2020, tv: 824600 });
  const pair = receiptPair([zero, a, b]);
  assert.equal(pair.low, a);
  assert.equal(pair.high, b);
});

test("a receipt with no taxable value keeps the old sum", () => {
  const rows = lines(receipt(house("1 Elm St", 4845, 1850, { by: 1998 }), year));
  assert.deepEqual(rows.map(([k]) => k), ["Tax set in", "Tax on value", "÷ Size", "= Per sq ft"]);
});

test("the table carries taxable value and estimated worth", () => {
  const x = house("1 Elm St", 4845, 1850, { by: 1998, tv: 412300, mkt: 1_640_000 });
  const table = houseTable([x], null, year);
  const text = table.textContent;
  assert.ok(text.includes("Taxable value") && text.includes("Est. worth"));
  assert.ok(text.includes("$412,300") && text.includes("~$1.6M"));
});
