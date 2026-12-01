import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import "./fake_dom.mjs";
import { tourStep, stepCount, createTour } from "../../site/js/tour.js";
import { createStore } from "../../site/js/state.js";

const stops = [{ block: "a" }, { block: "b" }, { block: "c" }];

test("a block that is not a stop has no step", () => {
  assert.equal(tourStep(stops, null), null);
  assert.equal(tourStep(stops, "x"), null);
});

test("the first stop has no previous", () => {
  assert.deepEqual(tourStep(stops, "a"), { index: 0, stop: stops[0], prev: null, next: "b" });
});

test("the last stop has no next", () => {
  const step = tourStep(stops, "c");
  assert.equal(step.index, 2);
  assert.equal(step.prev, "b");
  assert.equal(step.next, null);
});

test("a step carries its stop", () => {
  assert.equal(tourStep(stops, "b").stop, stops[1]);
});

test("the count is one-based", () => {
  assert.equal(stepCount(1, 7), "2 of 7");
});

const tourOf = (id) => {
  try {
    return JSON.parse(readFileSync(new URL(`../../site/content/${id}/tour.json`, import.meta.url)));
  } catch (err) {
    if (err.code === "ENOENT") return null;
    throw err;
  }
};
const regionIds = JSON.parse(readFileSync(new URL("../../site/content/regions.json", import.meta.url)))
  .regions.map((r) => r.id);
// Stops per tour: LA's long-standing six to eight; a newer region may run shorter.
const STOPS = { la: [6, 8] };
const DEFAULT_STOPS = [4, 7];

test("LA has a tour", () => {
  assert.ok(tourOf("la"));
});

for (const id of regionIds) {
  const tour = tourOf(id);
  if (!tour) continue;
  const [min, max] = STOPS[id] ?? DEFAULT_STOPS;

  test(`${id}: the tour has ${min} to ${max} stops with unique, exact block keys`, () => {
    assert.ok(tour.stops.length >= min && tour.stops.length <= max, tour.stops.length);
    const keys = tour.stops.map((s) => s.block);
    assert.equal(new Set(keys).size, keys.length);
    for (const key of keys) assert.match(key, /^[a-z0-9-]+-\d+-(even|odd)-\d{5}$/);
  });

  test(`${id}: each stop is a block and one short sentence with no figures`, () => {
    for (const stop of tour.stops) {
      assert.deepEqual(Object.keys(stop).sort(), ["block", "line"]);
      const { line } = stop;
      assert.doesNotMatch(line, /[\d$%]/);
      assert.match(line, /^[A-Z][^.!?]*\.$/);
      const words = line.split(/\s+/).length;
      assert.ok(words >= 12 && words <= 20, `${words} words: ${line}`);
    }
  });
}

// ---------- the card follows the region ----------

const STOPS_BY_REGION = { la: [{ block: "a-1-even-90001", line: "A." }, { block: "b-1-even-90001", line: "B." }],
  sf: [{ block: "c-1-even-94110", line: "C." }], xx: [] };
const card = (region, block = null) => {
  const root = document.createElement("nav");
  const store = createStore({ region, block });
  createTour(root, { stopsFor: (id) => STOPS_BY_REGION[id], store, onStep() {} });
  const start = root.childNodes[0];
  return { root, store, start };
};

test("the start link leads to the region's first stop", () => {
  const { root, start, store } = card("la");
  assert.equal(root.hidden, false);
  assert.equal(start.getAttribute("href"), "#a-1-even-90001");
  store.set({ region: "sf" });
  assert.equal(start.getAttribute("href"), "#c-1-even-94110");
});

test("a region with no stops hides the card, and it comes back with the region", () => {
  const { root, store } = card("xx");
  assert.equal(root.hidden, true);
  store.set({ region: "la" });
  assert.equal(root.hidden, false);
});

test("an open stop shows its line and count in its region's tour", () => {
  const { root, start } = card("sf", "c-1-even-94110");
  assert.equal(start.hidden, true);
  assert.match(root.textContent, /1 of 1/);
  assert.match(root.textContent, /C\./);
});
