import { test } from "node:test";
import assert from "node:assert/strict";
import { createRegions, followRegion, yearLabels } from "../../site/js/regions.js";
import { META, LA_ONLY, REGIONS_JSON, regions, la, sf } from "./region_fixture.mjs";

test("regions come in meta's order, the first being the default", () => {
  assert.deepEqual(regions.ids, ["la", "sd", "sf"]);
  assert.equal(regions.default, "la");
  assert.equal(regions.list[0], la);
});

test("a region joins its data, its presentation and its content", () => {
  assert.equal(sf.yearFloor, 2007);
  assert.deepEqual(sf.home, [-122.5144, 37.7081, -122.3593, 37.8285]);
  assert.equal(sf.scales.year.breaks[0], 2008);
  assert.equal(sf.tour.stops.length, 1);
  assert.equal(sf.revenue, null);
  assert.deepEqual(la.scales, {});
});

test("each region has a short label for the switch", () => {
  assert.deepEqual(regions.list.map((r) => r.label), ["Los Angeles", "San Diego", "San Francisco"]);
});

test("San Diego's attribution credits SanGIS", () => {
  assert.match(regions.byId("sd").attribution, /derived from SanGIS data/);
});

test("a point names no region: county boxes overlap, so places take theirs from data", () => {
  assert.equal(regions.at, undefined);
});

test("LA's home is the mainland county the page opened on before regions", () => {
  assert.deepEqual(la.home, [-118.944703, 33.7, -117.646386, 34.823304]);
});

test("presentation order follows meta's region order", () => {
  const ids = REGIONS_JSON.regions.map((r) => r.id);
  const at = META.regions.map((r) => ids.indexOf(r.id));
  assert.ok(at.every((i) => i >= 0));
  assert.deepEqual(at, [...at].sort((a, b) => a - b));
});

test("a build with one region has only that region, and content for others is ignored", () => {
  const one = createRegions(LA_ONLY, REGIONS_JSON, { sf: { tour: { stops: [] } } });
  assert.deepEqual(one.ids, ["la"]);
  assert.equal(one.byId("sf"), null);
});

test("a region missing from regions.json gets its bbox as home", () => {
  const bare = createRegions(META, null);
  assert.deepEqual(bare.byId("sf").home, META.regions[2].bbox);
  assert.equal(bare.byId("sf").attribution, "");
  assert.equal(bare.byId("sf").label, "San Francisco");
});

test("get falls back to the default region; byId does not", () => {
  assert.equal(regions.get("sf"), sf);
  assert.equal(regions.get(undefined), la);
  assert.equal(regions.get("nope"), la);
  assert.equal(regions.byId("nope"), null);
});

test("followRegion keeps the region while the center stays in its padded box", () => {
  assert.equal(followRegion("la", [-118.25, 34.05], regions), "la");
  // just past SF's box, inside its 10% pad
  assert.equal(followRegion("sf", [-122.52, 37.77], regions), "sf");
});

test("followRegion moves to the region the center is in", () => {
  assert.equal(followRegion("la", [-122.42, 37.77], regions), "sf");
  assert.equal(followRegion("sf", [-118.25, 34.05], regions), "la");
  // inside SF's pad, coming from LA
  assert.equal(followRegion("la", [-122.52, 37.77], regions), "sf");
});

test("followRegion holds the current region between regions", () => {
  assert.equal(followRegion("la", [-120, 36], regions), "la");
  assert.equal(followRegion("sf", [-120, 36], regions), "sf");
});

test("followRegion, between regions, takes the only region left in view", () => {
  // centered off Santa Barbara at about z7: LA fills the right of the view, SF is out of it
  const view = [-122.2, 32.9, -117.8, 35.3];
  assert.equal(followRegion("sf", [-120, 34.1], regions, view), "la");
  // SF still in view: held
  assert.equal(followRegion("sf", [-120, 36], regions, [-123, 33.8, -117, 38]), "sf");
  // both in view, from neither: held
  assert.equal(followRegion("la", [-120, 36], regions, [-123, 33.8, -117, 38]), "la");
  // nothing in view: held
  assert.equal(followRegion("la", [-125, 30], regions, [-126, 29, -124, 31]), "la");
});

// Contra Costa's box holds San Francisco's whole; San Bernardino's holds part of LA County.
const nested = createRegions({ regions: [
  { id: "la", name: "LA County", bbox: [-118.9404, 32.8044, -117.6522, 34.8231] },
  { id: "sb", name: "San Bernardino County", bbox: [-117.8227, 33.8708, -114.1312, 35.8093] },
  { id: "sf", name: "San Francisco", bbox: [-122.5149, 37.7081, -122.357, 37.8324] },
  { id: "cc", name: "Contra Costa County", bbox: [-122.4405, 37.7186, -121.5340, 38.1004] },
] }, null);

test("followRegion takes the region of the data drawn at the center", () => {
  assert.equal(followRegion("cc", [-122.42, 37.77], nested, null, "sf"), "sf");
  assert.equal(followRegion("la", [-117.75, 34.05], nested, null, "sb"), "sb");
  assert.equal(followRegion("sb", [-117.75, 34.05], nested, null, "la"), "la");
  // a region the build lacks is no answer
  assert.equal(followRegion("cc", [-122.0, 37.9], nested, null, "zz"), "cc");
});

test("followRegion, with no data at the center, takes the smallest box that holds it", () => {
  // panning into San Francisco from Contra Costa, whose box holds the whole city
  assert.equal(followRegion("cc", [-122.42, 37.77], nested), "sf");
  // Pasadena, inside San Bernardino's padded box
  assert.equal(followRegion("sb", [-118.14, 34.15], nested), "la");
  assert.equal(followRegion("sf", [-122.0, 37.9], nested), "cc");
});

test("yearLabels: LA says before 1990, SF's cutoff is its floor", () => {
  assert.deepEqual(yearLabels(la), { floor: "1975 or earlier", pre: "before 1990" });
  assert.deepEqual(yearLabels(sf), { floor: "2007 or earlier", pre: "2007 or earlier" });
});
