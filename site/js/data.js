// Loads the pipeline's JSON outputs. Parcel shapes stream as PMTiles and tracts load as
// GeoJSON directly in the map. history.json and states.json are optional.
const getJSON = (url) => fetch(url).then((r) => {
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return r.json();
});

export async function loadData(base = "data") {
  const [blocks, search, meta, history, states] = await Promise.all([
    getJSON(`${base}/blocks.json`),
    getJSON(`${base}/search.json`),
    getJSON(`${base}/meta.json`),
    getJSON(`${base}/history.json`).catch(() => null),
    getJSON(`${base}/states.json`).catch(() => null),
  ]);
  return {
    meta,
    search,
    history,
    states,
    block: (key) => blocks[key] && { key, ...blocks[key] },
  };
}
