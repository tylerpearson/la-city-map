import { test } from "node:test";
import assert from "node:assert/strict";
import "./fake_dom.mjs";
import { createRegionSwitch } from "../../site/js/regionswitch.js";
import { createStore } from "../../site/js/state.js";
import { createRegions } from "../../site/js/regions.js";
import { regions, LA_ONLY, REGIONS_JSON } from "./region_fixture.mjs";

test("one option per region, named by its label, showing the region in view", () => {
  const select = document.createElement("select");
  const store = createStore({ region: "la" });
  createRegionSwitch(select, { regions, store, onPick() {} });
  assert.equal(select.hidden, false);
  assert.deepEqual(select.childNodes.map((o) => o.textContent), ["Los Angeles", "San Diego", "San Francisco"]);
  assert.deepEqual(select.childNodes.map((o) => o.getAttribute("value")), ["la", "sd", "sf"]);
  assert.equal(select.value, "la");
  store.set({ region: "sf" });
  assert.equal(select.value, "sf");
});

test("picking an option moves there", () => {
  const select = document.createElement("select");
  const picked = [];
  createRegionSwitch(select, { regions, store: createStore({ region: "la" }), onPick: (id) => picked.push(id) });
  select.value = "sd";
  select.dispatch("change");
  assert.deepEqual(picked, ["sd"]);
});

test("every region in regions.json has a label short enough for a phone", () => {
  for (const r of REGIONS_JSON.regions) assert.ok(r.label && r.label.length <= 14, r.id);
});

test("a build with one region has no switch", () => {
  const select = document.createElement("select");
  createRegionSwitch(select, { regions: createRegions(LA_ONLY, REGIONS_JSON), store: createStore({ region: "la" }), onPick() {} });
  assert.equal(select.hidden, true);
  assert.equal(select.childNodes.length, 0);
});
