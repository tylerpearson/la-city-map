import { test } from "node:test";
import assert from "node:assert/strict";
import "./fake_dom.mjs";
import { tipContent } from "../../site/js/maptip.js";
import { regions } from "./region_fixture.mjs";

const lines = (f, mode) => tipContent(f, mode, regions).map((el) => el.textContent);

const parcel = (extra) => ({ type: "parcel", addr: "1 Elm St", kind: "h", tax: 4200, by: 2015, gap: 3000, tpsf: 2.1, ...extra });

test("an LA parcel's year reads as it always has", () => {
  assert.ok(lines(parcel({ rg: "la" }), "year")[0].startsWith("Tax set in 2015"));
  assert.ok(lines(parcel({ rg: "la", by: 1975 }), "year")[0].startsWith("Tax set in 1975 or earlier"));
});

test("a parcel tile cached before regions is read as the default region's", () => {
  assert.deepEqual(lines(parcel({}), "year"), lines(parcel({ rg: "la" }), "year"));
});

test("a San Francisco parcel's year is an estimate, floored at 2007", () => {
  assert.ok(lines(parcel({ rg: "sf" }), "year")[0].startsWith("Tax set in about 2015"));
  assert.ok(lines(parcel({ rg: "sf", by: 2007 }), "year")[0].startsWith("Tax set in 2007 or earlier"));
});

test("a burned lot's year follows its region", () => {
  assert.ok(lines(parcel({ rg: "la", burned: "Eaton", by: 1975 }), "gap").includes("Tax set in 1975 or earlier"));
});

const cell = (extra) => ({ type: "cell", n: 40, pre: 30, gap: 5000, ...extra });

test("a cell's long-held line follows its region", () => {
  assert.equal(lines(cell({ rg: "la" }), "year")[0], "30% tax set before 1990");
  assert.equal(lines(cell({ rg: "sf" }), "year")[0], "30% tax set 2007 or earlier");
});

test("an exempt parcel says whether it is or may be exempt", () => {
  assert.deepEqual(lines(parcel({ rg: "la", kind: "o", ex: true }), "gap"), ["1 Elm St", "Exempt"]);
  assert.deepEqual(lines(parcel({ rg: "sd", kind: "o", ex: "may" }), "gap"), ["1 Elm St", "May be exempt"]);
});
