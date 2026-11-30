import { test } from "node:test";
import assert from "node:assert/strict";
import { findBlock } from "../../site/js/data.js";

const face = (street) => ({ street, houses: [] });

test("finds a key as given", () => {
  const blocks = { "n-dianthus-st-100-even-90266": face("N Dianthus St") };
  assert.deepEqual(findBlock(blocks, "n-dianthus-st-100-even-90266"),
    { key: "n-dianthus-st-100-even-90266", ...face("N Dianthus St") });
});

test("opens the one direction an old undirected key now has", () => {
  const blocks = { "s-dianthus-st-100-even-90266": face("S Dianthus St") };
  assert.equal(findBlock(blocks, "dianthus-st-100-even-90266").key, "s-dianthus-st-100-even-90266");
});

test("opens nothing when several directions have the face", () => {
  const blocks = { "n-dianthus-st-100-even-90266": face("N Dianthus St"),
    "s-dianthus-st-100-even-90266": face("S Dianthus St") };
  assert.equal(findBlock(blocks, "dianthus-st-100-even-90266"), null);
});

test("an exact undirected key wins over the directions", () => {
  const blocks = { "dianthus-st-100-even-90266": face("Dianthus St"),
    "n-dianthus-st-100-even-90266": face("N Dianthus St") };
  assert.equal(findBlock(blocks, "dianthus-st-100-even-90266").key, "dianthus-st-100-even-90266");
});

test("a street whose name is a direction letter falls back too", () => {
  const blocks = { "n-e-st-100-even-90266": face("N E St") };
  assert.equal(findBlock(blocks, "e-st-100-even-90266").key, "n-e-st-100-even-90266");
});

test("a key no block has opens nothing", () => {
  assert.equal(findBlock({ "s-dianthus-st-100-even-90266": face("S Dianthus St") }, "n-dianthus-st-100-even-90266"), null);
});
