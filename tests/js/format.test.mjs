import { test } from "node:test";
import assert from "node:assert/strict";
import { countWords } from "../../site/js/format.js";

test("counts of a million or more read in millions", () => {
  assert.equal(countWords(1341274), "1.34 million");
});

test("smaller counts keep their digits, and a missing count is a dash", () => {
  assert.equal(countWords(913), "913");
  assert.equal(countWords(null), "—");
});
