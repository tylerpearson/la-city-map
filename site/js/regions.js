// The map's regions (LA County, San Diego County, San Francisco). A region joins its data,
// `meta.regions[i]` from the pipeline (docs/county-architecture.md), with its presentation,
// `content/regions.json`: `label` (the switch's short name), `home` (the bounds the switch flies
// to), `attribution` and `scales` (per-mode break overrides, see scales.js). Its per-region content
// (`tour`, `revenue`, `fairness`) rides along. Every difference the site draws between regions
// comes from these fields; no view tests a region's id.

// `meta` is data/meta.json, `regionsJson` content/regions.json (null when missing), `perRegion`
// { [id]: { tour, revenue, fairness } }. Regions come in meta's order and only when meta has them,
// so a build that lacks a region leaves it out of the switch and everything else.
export function createRegions(meta, regionsJson, perRegion = {}) {
  const shown = new Map((regionsJson?.regions ?? []).map((r) => [r.id, r]));
  const list = (meta.regions ?? []).map((data) => {
    const look = shown.get(data.id) ?? {};
    return { ...data, label: look.label ?? data.name, home: look.home ?? data.bbox,
      attribution: look.attribution ?? "", scales: look.scales ?? {},
      tour: null, revenue: null, fairness: null, ...perRegion[data.id] };
  });
  if (!list.length) throw new Error("meta.json lists no regions");
  const byIdMap = new Map(list.map((r) => [r.id, r]));
  const byId = (id) => byIdMap.get(id) ?? null;
  return {
    list,
    ids: list.map((r) => r.id),
    default: list[0].id,
    byId,
    // A feature's region: its own `rg`, or the default region for tiles cached before they had one.
    get: (id) => byId(id) ?? list[0],
    // The region whose box holds [lon, lat], or null. The boxes are disjoint.
    at: (pt) => list.find((r) => inBox(r.bbox, pt))?.id ?? null,
  };
}

const inBox = ([w, s, e, n], [lon, lat]) => lon >= w && lon <= e && lat >= s && lat <= n;

const FOLLOW_PAD = 0.1; // share of a region's box added on every side

const overlaps = ([w, s, e, n], [vw, vs, ve, vn]) => w <= ve && e >= vw && s <= vn && n >= vs;

// The region the camera is in after free movement: the current one while its padded box still
// holds the center, else another whose padded box does. Between regions, with the view's
// [w, s, e, n] given, the only region in view once the current one has left it; else the current.
export function followRegion(currentId, center, regions, view = null) {
  const pad = ([w, s, e, n]) => {
    const dx = (e - w) * FOLLOW_PAD;
    const dy = (n - s) * FOLLOW_PAD;
    return [w - dx, s - dy, e + dx, n + dy];
  };
  const holds = (r) => inBox(pad(r.bbox), center);
  const current = regions.byId(currentId);
  if (current && holds(current)) return currentId;
  const entered = regions.list.find(holds);
  if (entered) return entered.id;
  if (!view || (current && overlaps(current.bbox, view))) return currentId;
  const inView = regions.list.filter((r) => overlaps(r.bbox, view));
  return inView.length === 1 ? inView[0].id : currentId;
}

// A URL hash (with or without its "#"): "" opens the default view, a region id that region, and
// anything else a block key ("b=<key>" from older links). Block keys always hold a "-".
export function parseHash(hash, ids) {
  const text = hash.replace(/^#/, "");
  if (!text) return {};
  if (text.startsWith("b=")) return { block: text.slice(2) };
  if (!text.includes("-") && ids.includes(text)) return { region: text };
  return { block: text };
}

// A region's year words, from its numbers: `floor` for a base year at the floor, `pre` for the
// long-held cutoff ("before 1990"; where the cutoff sits right above the floor it is the floor).
export function yearLabels({ yearFloor, preYear }) {
  const floor = `${yearFloor} or earlier`;
  return { floor, pre: preYear - 1 === yearFloor ? floor : `before ${preYear}` };
}
