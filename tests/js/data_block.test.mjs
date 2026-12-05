// data.block: blocks load from their region's ZIP file, so two regions can share a ZIP and a key.
import { test } from "node:test";
import assert from "node:assert/strict";
import { loadData } from "../../site/js/data.js";

const KEY = "elm-st-100-odd-91709";
const FILES = {
  "data/meta.json": { build: { id: "20261204T000000Z" }, regions: [{ id: "la", name: "LA County" }, { id: "sb", name: "San Bernardino" }] },
  "data/search/index.json": { shards: ["el"], regions: ["la", "sb"], areas: [] },
  "data/search/el.json": [["101 Elm St, Pomona", -117.75, 34.05, 0, null, KEY], ["101 Elm St, Chino", -117.7, 34.0, 1, null, KEY]],
  "data/blocks/la/91709.json": { [KEY]: { street: "Elm St", houses: [], rg: "la" } },
  "data/blocks/sb/91709.json": { [KEY]: { street: "Elm St", houses: [], rg: "sb" } },
  "data/blocks/sb/92397.json": { "oak-st-100-odd-92397": { street: "Oak St", houses: [], rg: "sb" } },
  "content/regions.json": { regions: [{ id: "la" }, { id: "sb", levySplit: false }] },
  "content/la/revenue.json": { shares: [{ key: "schools", label: "Schools", pct: 100 }] },
};
const asked = [];
globalThis.fetch = async (url) => {
  asked.push(url);
  const body = FILES[url];
  return { ok: body !== undefined, status: body === undefined ? 404 : 200, json: async () => body };
};
const data = await loadData();

test("a reference opens its own region's block", async () => {
  const sb = await data.block(`sb/${KEY}`);
  assert.equal(sb.rg, "sb");
  assert.equal(sb.ref, `sb/${KEY}`);
  assert.equal((await data.block(`la/${KEY}`)).rg, "la");
});

test("a bare key opens the first region in order that has it", async () => {
  assert.equal((await data.block(KEY)).ref, `la/${KEY}`);
  assert.equal((await data.block("oak-st-100-odd-92397")).ref, "sb/oak-st-100-odd-92397");
  assert.equal(await data.block("pine-st-100-odd-92397"), null);
});

test("a reference to a region the build lacks names no block, and fetches nothing", async () => {
  const before = asked.length;
  assert.equal(await data.block(`sf/${KEY}`), null);
  assert.equal(asked.length, before);
});

test("a key whose last part isn't a ZIP fetches nothing", async () => {
  const before = asked.length;
  assert.equal(await data.block("la/elm-st-100-odd-..%2F..%2Fmeta"), null);
  assert.equal(await data.block("elm-st-100-odd-9170"), null);
  assert.equal(asked.length, before);
});

test("a block's houses are the entries of its own region", async () => {
  assert.deepEqual(await data.blockPoints(`sb/${KEY}`), [[-117.7, 34.0]]);
  assert.deepEqual(await data.blockPoints(`la/${KEY}`), [[-117.75, 34.05]]);
});

test("a region with no levy split asks for no revenue.json", () => {
  assert.ok(asked.includes("content/la/revenue.json"));
  assert.ok(!asked.includes("content/sb/revenue.json"));
  assert.equal(data.regions.byId("sb").revenue, null);
  assert.equal(data.regions.byId("la").revenue.shares.length, 1);
});
