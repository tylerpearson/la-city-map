import { test } from "node:test";
import assert from "node:assert/strict";
import { norm, match } from "../../site/js/search.js";

const entries = (...labels) => labels.map((l) => [l, 0, 0]);
const labels = (list, query) => match(list, norm(query)).map((e) => e[0]);

test("norm lowercases, drops punctuation and folds spaces", () => {
  assert.equal(norm("  123 N. Main  St, Los Angeles "), "123 n main st los angeles");
});

test("labels that start with the query come before ones that contain it", () => {
  const a = entries("9 Elm St, X", "100 Main St, X", "12 Main St, X", "1000 Main Ave, X");
  assert.deepEqual(labels(a, "100"), ["100 Main St, X", "1000 Main Ave, X"]);
  const b = entries("12 Main St, X", "Main St Market, X");
  assert.deepEqual(labels(b, "main"), ["Main St Market, X", "12 Main St, X"]);
});

test("under three characters only prefixes match", () => {
  assert.deepEqual(labels(entries("12 Elm St, X", "El Monte Ave, X"), "el"), ["El Monte Ave, X"]);
});

test("a label that starts with the query is not listed twice", () => {
  assert.equal(labels(entries("Main St, X"), "main").length, 1);
});

test("at most eight, prefixes first", () => {
  const contain = Array.from({ length: 10 }, (_, i) => `${i + 1} Oak St, X`);
  const prefix = ["Oak Ln 1, X", "Oak Ln 2, X", "Oak Ln 3, X"];
  const found = labels(entries(...contain, ...prefix), "oak");
  assert.equal(found.length, 8);
  assert.deepEqual(found.slice(0, 3), prefix);
});
