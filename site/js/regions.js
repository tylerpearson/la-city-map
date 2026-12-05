// The map's regions (the counties config.REGIONS lists). A region joins its data,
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
    // A place or block takes its region from its data, never from its point: county boxes
    // overlap (San Bernardino's holds part of LA County, Contra Costa's part of San Francisco).
    get: (id) => byId(id) ?? list[0],
  };
}

const inBox = ([w, s, e, n], [lon, lat]) => lon >= w && lon <= e && lat >= s && lat <= n;

const FOLLOW_PAD = 0.1; // share of a region's box added on every side

const overlaps = ([w, s, e, n], [vw, vs, ve, vn]) => w <= ve && e >= vw && s <= vn && n >= vs;

const area = ([w, s, e, n]) => (e - w) * (n - s);

const pad = ([w, s, e, n]) => {
  const dx = (e - w) * FOLLOW_PAD;
  const dy = (n - s) * FOLLOW_PAD;
  return [w - dx, s - dy, e + dx, n + dy];
};

// The smallest box of `list` holding `center`, or null. Boxes nest and overlap (San Francisco's
// sits inside Contra Costa's), and the smaller one is the likelier.
const smallest = (list, box, center) =>
  list.filter((r) => inBox(box(r), center)).sort((a, b) => area(a.bbox) - area(b.bbox))[0] ?? null;

// The region the camera is in after free movement. `here` is the region of the data drawn at the
// center (map.js regionAt), and wins whenever the build has it: boxes only guess. With none (open
// water, a road, the gaps between counties), the boxes: the smallest that holds the center; else
// the current region while its padded box still does; else the smallest padded box that does.
// Between regions, with the view's [w, s, e, n] given, the only region in view once the current
// one has left it; else the current.
export function followRegion(currentId, center, regions, view = null, here = null) {
  if (regions.byId(here)) return here;
  const inside = smallest(regions.list, (r) => r.bbox, center);
  if (inside) return inside.id;
  const current = regions.byId(currentId);
  if (current && inBox(pad(current.bbox), center)) return currentId;
  const near = smallest(regions.list, (r) => pad(r.bbox), center);
  if (near) return near.id;
  if (!view || (current && overlaps(current.bbox, view))) return currentId;
  const inView = regions.list.filter((r) => overlaps(r.bbox, view));
  return inView.length === 1 ? inView[0].id : currentId;
}

// A region's year words, from its numbers: `floor` for a base year at the floor, `pre` for the
// long-held cutoff ("before 1990"; where the cutoff sits right above the floor it is the floor).
export function yearLabels({ yearFloor, preYear }) {
  const floor = `${yearFloor} or earlier`;
  return { floor, pre: preYear - 1 === yearFloor ? floor : `before ${preYear}` };
}
