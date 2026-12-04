import { test } from "node:test";
import assert from "node:assert/strict";
import { createRegions, followRegion, parseHash, yearLabels } from "../../site/js/regions.js";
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
  assert.deepEqual(regions.list.map((r) => r.label), ["LA", "San Diego", "SF"]);
});

test("San Diego's attribution credits SanGIS", () => {
  assert.match(regions.byId("sd").attribution, /derived from SanGIS data/);
});

test("the regions' boxes are disjoint, so a point names one region", () => {
  assert.equal(regions.at([-117.16, 32.72]), "sd");
  assert.equal(regions.at([-118.24, 34.05]), "la");
  assert.equal(regions.at([-122.42, 37.77]), "sf");
});

test("LA's home is the mainland county the page opened on before regions", () => {
  assert.deepEqual(la.home, [-118.944703, 33.7, -117.646386, 34.823304]);
});

test("presentation order follows meta's region order", () => {
  assert.deepEqual(REGIONS_JSON.regions.map((r) => r.id), META.regions.map((r) => r.id));
});

test("a build with one region has only that region, and content for others is ignored", () => {
  const one = createRegions(LA_ONLY, REGIONS_JSON, { sf: { tour: { stops: [] } } });
  assert.deepEqual(one.ids, ["la"]);
  assert.equal(one.byId("sf"), null);
  assert.equal(one.at([-122.42, 37.77]), null);
});

test("a region missing from regions.json gets its bbox as home", () => {
  const bare = createRegions(META, null);
  assert.deepEqual(bare.byId("sf").home, META.regions[2].bbox);
  assert.equal(bare.byId("sf").attribution, "");
  assert.equal(bare.byId("sf").label, "San Francisco");
});

test("at: the region whose box holds a point, exactly", () => {
  assert.equal(regions.at([-118.25, 34.05]), "la");
  assert.equal(regions.at([-122.42, 37.77]), "sf");
  assert.equal(regions.at([-120, 36]), null);
  assert.equal(regions.at([-122.5149, 37.7081]), "sf");
  assert.equal(regions.at([-122.5150, 37.7081]), null);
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

test("parseHash: empty, a region, a block, an old b= link", () => {
  const ids = ["la", "sf"];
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

test("yearLabels: LA says before 1990, SF's cutoff is its floor", () => {
  assert.deepEqual(yearLabels(la), { floor: "1975 or earlier", pre: "before 1990" });
  assert.deepEqual(yearLabels(sf), { floor: "2007 or earlier", pre: "2007 or earlier" });
});
