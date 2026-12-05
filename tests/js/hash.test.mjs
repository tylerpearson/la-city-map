import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHash, hashFor, urlStep } from "../../site/js/hash.js";

const ids = ["la", "sf"];

test("parseHash: empty, a region, a block, an old b= link", () => {
  assert.deepEqual(parseHash("", ids), {});
  assert.deepEqual(parseHash("#", ids), {});
  assert.deepEqual(parseHash("sf", ids), { region: "sf" });
  assert.deepEqual(parseHash("#la", ids), { region: "la" });
  assert.deepEqual(parseHash("broadway-100-even-90012", ids), { block: "broadway-100-even-90012" });
  assert.deepEqual(parseHash("n-dianthus-st-1200-odd-90266", ids), { block: "n-dianthus-st-1200-odd-90266" });
  assert.deepEqual(parseHash("b=broadway-100-even-90012", ids), { block: "broadway-100-even-90012" });
});

test("parseHash: a word that is no region is read as a block (and finds none)", () => {
  assert.deepEqual(parseHash("sf", ["la"]), { block: "sf" });
  assert.deepEqual(parseHash("nyc", ["la", "sf"]), { block: "nyc" });
});

test("parseHash: an escaped hash decodes", () => {
  assert.deepEqual(parseHash("#b%3Dbroadway-100-even-90012", ids), { block: "broadway-100-even-90012" });
  assert.deepEqual(parseHash("%73f", ids), { region: "sf" });
});

test("parseHash: a broken escape opens the default view", () => {
  for (const h of ["%", "#abc%E0", "x%zz", "broadway-100-even-90012%", "%E0%A4%A"]) {
    assert.deepEqual(parseHash(h, ids), {}, h);
  }
});

test("hashFor: the block, else a region other than the default, else nothing", () => {
  assert.equal(hashFor({ block: "a-1", region: "sf" }, "la"), "#a-1");
  assert.equal(hashFor({ block: null, region: "sf" }, "la"), "#sf");
  assert.equal(hashFor({ block: null, region: "la" }, "la"), "");
});

test("hashFor and parseHash agree", () => {
  const cases = [
    [{ block: "broadway-100-even-90012", region: "la" }, { block: "broadway-100-even-90012" }],
    [{ block: null, region: "sf" }, { region: "sf" }],
    [{ block: null, region: "la" }, {}],
  ];
  for (const [view, want] of cases) assert.deepEqual(parseHash(hashFor(view, "la"), ids), want);
});

test("urlStep: nothing when the URL already names the view", () => {
  assert.equal(urlStep({ block: "a-1", region: "la" }, { block: null, region: "la" }, "#a-1", "la"), null);
});

test("urlStep: closing a block is a step of its own", () => {
  assert.deepEqual(urlStep({ block: null, region: "la" }, { block: "a-1", region: "la" }, "#a-1", "la"), { hash: "", push: true });
  assert.deepEqual(urlStep({ block: null, region: "sf" }, { block: "a-1", region: "sf" }, "#a-1", "la"), { hash: "#sf", push: true });
});

test("urlStep: opening or swapping a block replaces", () => {
  assert.deepEqual(urlStep({ block: "a-1", region: "la" }, { block: null, region: "la" }, "", "la"), { hash: "#a-1", push: false });
  assert.deepEqual(urlStep({ block: "b-2", region: "la" }, { block: "a-1", region: "la" }, "#a-1", "la"), { hash: "#b-2", push: false });
});

test("urlStep: a region the camera follows replaces", () => {
  assert.deepEqual(urlStep({ block: null, region: "sf" }, { block: null, region: "la" }, "", "la"), { hash: "#sf", push: false });
});
