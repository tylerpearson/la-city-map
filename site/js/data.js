// Loads the site's JSON. Generated pipeline outputs live in data/ (docs/county-architecture.md);
// hand-built, cited content lives in content/. meta and the search index load up front, and
// the optional files (content, fairness) resolve to null when missing. Blocks load one ZIP
// file at a time and search one shard at a time, each fetched on first need and cached.
// Parcel and cell shapes stream as tiles in the map.
const getJSON = (url) => fetch(url).then((r) => {
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return r.json();
});

// The search shard for an address, street name or typed query, as pipeline/search_index.py
// assigns it: drop the house number (and fraction), then a single-letter direction when more
// follows, and take the next two letters or digits.
const DIRECTIONS = new Set(["n", "s", "e", "w"]);
export function searchShard(text) {
  const words = text.split("#")[0].toLowerCase().split(/\s+/).filter(Boolean);
  while (words.length && /^[0-9/]+$/.test(words[0])) words.shift();
  if (words.length > 1 && DIRECTIONS.has(words[0])) words.shift();
  return words.join("").replace(/[^a-z0-9]/g, "").slice(0, 2) || null;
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

export async function loadData({ dataDir = "data", contentDir = "content" } = {}) {
  const [meta, searchIndex, revenue, fairness] = await Promise.all([
    getJSON(`${dataDir}/meta.json`),
    getJSON(`${dataDir}/search/index.json`),
    optional(`${contentDir}/revenue.json`),
    optional(`${dataDir}/fairness.json`),
  ]);
  const shards = new Set(searchIndex.shards);

  const zipBlocks = cached((zip) => getJSON(`${dataDir}/blocks/${zip}.json`));
  const shardEntries = cached((shard) => getJSON(`${dataDir}/search/${shard}.json`));

  // [label, lon, lat, blockKey] entries that could match `text`, or [] when no shard does.
  const searchEntries = (text) => {
    const shard = searchShard(text);
    return shard && shards.has(shard) ? shardEntries(shard) : Promise.resolve([]);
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
    return (await searchEntries(b.street)).filter((e) => e[3] === b.key).map((e) => [e[1], e[2]]);
  };

  return { meta, revenue, fairness, block, blockPoints, searchEntries };
}
