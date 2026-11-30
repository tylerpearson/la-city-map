import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { tourStep, stepCount } from "../../site/js/tour.js";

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

const tour = JSON.parse(readFileSync(new URL("../../site/content/tour.json", import.meta.url)));

test("the tour has six to eight stops with unique, exact block keys", () => {
  assert.ok(tour.stops.length >= 6 && tour.stops.length <= 8, tour.stops.length);
  const keys = tour.stops.map((s) => s.block);
  assert.equal(new Set(keys).size, keys.length);
  for (const key of keys) assert.match(key, /^[a-z0-9-]+-\d+-(even|odd)-\d{5}$/);
});

test("each stop is a block and one short sentence with no figures", () => {
  for (const stop of tour.stops) {
    assert.deepEqual(Object.keys(stop).sort(), ["block", "line"]);
    const { line } = stop;
    assert.doesNotMatch(line, /[\d$%]/);
    assert.match(line, /^[A-Z][^.!?]*\.$/);
    const words = line.split(/\s+/).length;
    assert.ok(words >= 12 && words <= 20, `${words} words: ${line}`);
  }
});
