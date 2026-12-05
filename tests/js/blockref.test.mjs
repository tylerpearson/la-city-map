import { test } from "node:test";
import assert from "node:assert/strict";
import { blockRef, parseRef } from "../../site/js/blockref.js";

test("a reference is the region and the key", () => {
  assert.equal(blockRef("sb", "elm-st-100-odd-91709"), "sb/elm-st-100-odd-91709");
  assert.deepEqual(parseRef("sb/elm-st-100-odd-91709"), { rg: "sb", key: "elm-st-100-odd-91709" });
});

test("a bare key from an older link has no region", () => {
  assert.deepEqual(parseRef("elm-st-100-odd-90001"), { rg: null, key: "elm-st-100-odd-90001" });
});
