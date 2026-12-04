import { test } from "node:test";
import assert from "node:assert/strict";
import "./fake_dom.mjs";
import { createRegionSwitch } from "../../site/js/regionswitch.js";
import { createStore } from "../../site/js/state.js";
import { createRegions } from "../../site/js/regions.js";
import { regions, LA_ONLY, REGIONS_JSON } from "./region_fixture.mjs";

test("one button per region, named by its label, pressed for the region in view", () => {
  const root = document.createElement("div");
  const store = createStore({ region: "la" });
  createRegionSwitch(root, { regions, store, onPick() {} });
  assert.equal(root.hidden, false);
  assert.deepEqual(root.childNodes.map((b) => b.textContent), ["LA", "San Diego", "SF"]);
  assert.deepEqual(root.childNodes.map((b) => b.getAttribute("aria-pressed")), ["true", "false", "false"]);
  store.set({ region: "sf" });
  assert.deepEqual(root.childNodes.map((b) => b.getAttribute("aria-pressed")), ["false", "false", "true"]);
});

test("a build with one region has no switch", () => {
  const root = document.createElement("div");
  createRegionSwitch(root, { regions: createRegions(LA_ONLY, REGIONS_JSON), store: createStore({ region: "la" }), onPick() {} });
  assert.equal(root.hidden, true);
  assert.equal(root.childNodes.length, 0);
});
