import { test } from "node:test";
import assert from "node:assert/strict";
import { parseEntry } from "../../site/js/entry.js";

const names = { regions: ["la", "sb"], areas: ["Santa Clarita", "View Park-Windsor Hills"] };

test("parseEntry names the entry's area", () => {
  const e = parseEntry(["3731 Monteith Dr, Los Angeles", -118.34, 34.0, 0, 1, "monteith-dr-3700-odd-90043", "h", 900, 1975], names);
  assert.equal(e.rg, "la");
  assert.equal(e.area, "View Park-Windsor Hills");
  assert.equal(e.addr, "3731 Monteith Dr");
  assert.equal(e.city, "Los Angeles");
  assert.equal(e.block, "monteith-dr-3700-odd-90043");
  assert.equal(e.tax, 900);
});

test("an area index of 0 is an area", () => {
  assert.equal(parseEntry(["1 Elm St, Santa Clarita", 0, 0, 0, 0], names).area, "Santa Clarita");
});

test("parseEntry names the entry's region, whatever its point", () => {
  // Chino Hills sits inside LA County's box; its entry says San Bernardino.
  assert.equal(parseEntry(["1 Elm St, Chino Hills", -117.73, 33.99, 1, 0], names).rg, "sb");
});

test("an entry outside every area, or with its fields dropped, has none", () => {
  const e = parseEntry(["1 Elm St, Avalon", 0, 0, 0, null, null, "a", 100, 2000], names);
  assert.equal(e.area, null);
  assert.equal(e.kind, "a");
  const short = parseEntry(["1 Elm St, Avalon", 0, 0]);
  assert.equal(short.area, null);
  assert.equal(short.block, null);
  assert.equal(short.rg, null);
});

test("parseEntry reads the taxable value after the tax", () => {
  const e = parseEntry(["1 Elm St, Avalon", 0, 0, 0, null, null, "a", 9035, 765000, 2021, null, 12], names);
  assert.deepEqual([e.tax, e.tv, e.by, e.units], [9035, 765000, 2021, 12]);
});

test("parseEntry reads the exemption state last", () => {
  const e = parseEntry(["1 College Ave, Avalon", 0, 0, 0, null, null, "o", null, null, null, null, null, null, null, "may"],
    names);
  assert.equal(e.ex, "may");
  assert.equal(parseEntry(["1 Elm St, Avalon", 0, 0], names).ex, undefined);
});
