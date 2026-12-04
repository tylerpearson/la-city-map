// Loads the site's JSON. Generated pipeline outputs live in data/ (docs/county-architecture.md);
// hand-built, cited content lives in content/, per region under content/<id>/. meta and the
// search index load up front, and the optional files (content, the tours among them, and
// fairness) resolve to null when missing. Regions (regions.js) join meta with their content.
// Blocks load one ZIP file at a time and search one shard at a time, each fetched on first need
// and cached.
// Parcel and cell shapes stream as tiles in the map.
import { parseEntry } from "./entry.js";
import { createRegions } from "./regions.js";

const getJSON = (url) => fetch(url).then((r) => {
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return r.json();
});

// The search shard for an address, street name or typed query, as pipeline/search_index.py
// (find_shard) assigns it. Street chars: drop the house number (and fraction), then a
// single-letter direction when more follows, and keep the letters and digits. The shard is the
// longest name in `shards` (a Set of 2 to MAX_PREFIX characters, shorter only for a street that
// short) that is a prefix of the street chars, or null.
const DIRECTIONS = new Set(["n", "s", "e", "w"]);
const MIN_PREFIX = 2;
const MAX_PREFIX = 8;
export function searchShard(text, shards) {
  const words = text.split("#")[0].toLowerCase().split(/\s+/).filter(Boolean);
  while (words.length && /^[0-9/]+$/.test(words[0])) words.shift();
  if (words.length > 1 && DIRECTIONS.has(words[0])) words.shift();
  const chars = words.join("").replace(/[^a-z0-9]/g, "");
  for (let n = Math.min(chars.length, MAX_PREFIX); n >= Math.min(chars.length, MIN_PREFIX) && n > 0; n--) {
    if (shards.has(chars.slice(0, n))) return chars.slice(0, n);
  }
  return null;
}

// Memoizes an async loader by key; a failed load is forgotten so it can be retried.
function cached(load) {
  const cache = new Map();
  return (key) => {
    if (!cache.has(key)) cache.set(key, load(key).catch((err) => {
      cache.delete(key);
      throw err;
    }));
    return cache.get(key);
  };
}

const zipOf = (blockKey) => blockKey.slice(blockKey.lastIndexOf("-") + 1);

// The block `key` names in one ZIP file's blocks, as { key, ...block }, or null. Keys carry the
// street's direction (n-dianthus-st-...); a key without one, from a link shared before they did,
// opens the one direction that has that face, and nothing when none or several do.
export function findBlock(blocks, key) {
  if (blocks[key]) return { key, ...blocks[key] };
  const found = [...DIRECTIONS].map((d) => `${d}-${key}`).filter((k) => blocks[k]);
  return found.length === 1 ? { key: found[0], ...blocks[found[0]] } : null;
}

const optional = (url) => getJSON(url).catch(() => null);

// The PMTiles archives of one build: R2 holds each build's under data/v/<build id>/, so the code,
// JSON and tiles a deploy switches always match (docs/county-architecture.md "Hosting").
export function tileUrls(dataDir, build) {
  if (!build?.id) throw new Error("meta.json has no build id");
  const dir = `${dataDir}/v/${encodeURIComponent(build.id)}`;
  return { parcelsIndex: `${dataDir}/parcels/index.json`, parcelsDir: `${dir}/parcels`, cellsUrl: `${dir}/cells.pmtiles` };
}

export async function loadData({ dataDir = "data", contentDir = "content" } = {}) {
  const [meta, searchIndex, regionsJson, fairness] = await Promise.all([
    getJSON(`${dataDir}/meta.json`),
    getJSON(`${dataDir}/search/index.json`),
    optional(`${contentDir}/regions.json`),
    optional(`${dataDir}/fairness.json`),
  ]);
  const perRegion = Object.fromEntries(await Promise.all((meta.regions ?? []).map(async ({ id }) => {
    const [tour, revenue] = await Promise.all([
      optional(`${contentDir}/${id}/tour.json`),
      optional(`${contentDir}/${id}/revenue.json`),
    ]);
    return [id, { tour, revenue, fairness: fairness?.regions?.[id] ?? null }];
  })));
  const regions = createRegions(meta, regionsJson, perRegion);
  const shards = new Set(searchIndex.shards);

  const zipBlocks = cached((zip) => getJSON(`${dataDir}/blocks/${zip}.json`));
  const shardEntries = cached((shard) => getJSON(`${dataDir}/search/${shard}.json`));

  // Search entries (entry.js) that could match `text`, or [] when no shard does.
  const searchEntries = (text) => {
    const shard = searchShard(text, shards);
    return shard ? shardEntries(shard) : Promise.resolve([]);
  };

  // One side of one hundred-block, or null when the key names none (or its ZIP won't load).
  // The block's own `key` can differ from the one asked for (findBlock).
  const block = async (key) => {
    if (!key) return null;
    return zipBlocks(zipOf(key)).then((blocks) => findBlock(blocks, key), () => null);
  };

  // [lon, lat] of each house on a block, from the search entries that point at it.
  const blockPoints = async (key) => {
    const b = await block(key);
    if (!b) return [];
    return (await searchEntries(b.street)).map((e) => parseEntry(e)).filter((e) => e.block === b.key)
      .map((e) => [e.lon, e.lat]);
  };

  return { meta, regions, tiles: tileUrls(dataDir, meta.build), areas: searchIndex.areas ?? [], block, blockPoints,
    searchEntries };
}
