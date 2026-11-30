// Map view: a warm OSM basemap (style/basemap.json, served from data/ by pipeline/basemap.py),
// assessor parcels from PMTiles, and Census tracts. `render(map, state)` is the only way
// the rest of the app changes what's drawn.
import { MODES, NOT_YET, colorExpression } from "./scales.js";
import { loadStyle, pmtilesSource } from "./tiles.js";

const BASEMAP = "style/basemap.json";
const PARCELS = "parcels";
const LAYER = "parcels"; // tippecanoe --layer in pipeline/tiles.sh
const TRACTS = "tracts";
const INK = "#1f1d1a";

// 3D "tax cliffs": parcels extruded by tax per sq ft, capped at the area's 98th percentile.
const CLIFF_LAYERS = ["cliffs", "cliffs-block", "cliffs-market"];
const PICKABLE = ["parcel-fill", "cliffs", "cliffs-block"]; // what the pointer hits, 2D or 3D
const GROW_MS = 1200;
const GHOST_HEADROOM = 2;
const GROW_STEP_MS = 80; // each step re-evaluates the height expressions, so keep them few
const METRES_PER_DOLLAR = 3; // $1 per sq ft a year stands 3 m tall
const TILT = { pitch: 58, bearing: -20 };
let cliffCap = Infinity;
let growth = 1; // 0 -> 1 while the cliffs rise
let drawn = null; // last state rendered, for animation frames

export async function createMap(container, { center, zoom }) {
  const map = new maplibregl.Map({
    container, style: await loadStyle(BASEMAP), center, zoom, minZoom: 11, maxZoom: 19,
    attributionControl: { compact: true },
  });
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  return map;
}

const firstSymbolLayer = (map) => map.getStyle().layers.find((l) => l.type === "symbol")?.id;

export function addLayers(map, { parcelsUrl, tractsUrl, tpsfCap }) {
  cliffCap = tpsfCap ?? Infinity;
  const before = firstSymbolLayer(map);
  map.addSource(PARCELS, {
    type: "vector", url: pmtilesSource(parcelsUrl),
    attribution: "Parcels: LA County Assessor",
  });
  map.addSource(TRACTS, { type: "geojson", data: tractsUrl, attribution: "ACS 2020–24, U.S. Census Bureau" });

  const parcel = (layer) => map.addLayer({ source: PARCELS, "source-layer": LAYER, ...layer }, before);
  parcel({ id: "parcel-fill", type: "fill", paint: { "fill-color": colorExpression("gap") } });
  // Surface-colored seams between lots once they're big enough to read individually.
  parcel({
    id: "parcel-seam", type: "line", minzoom: 14,
    paint: { "line-color": "#f7f4ee", "line-width": ["interpolate", ["linear"], ["zoom"], 14, 0.2, 17, 1.2] },
  });
  // Time-lapse: lots whose value was reset in the current year.
  parcel({ id: "parcel-flash", type: "line", filter: ["==", ["get", "by"], -1],
    paint: { "line-color": INK, "line-width": ["interpolate", ["linear"], ["zoom"], 12, 0.6, 16, 2] } });
  parcel({ id: "block-outline", type: "line", filter: ["==", ["get", "blk"], ""],
    paint: { "line-color": INK, "line-width": ["interpolate", ["linear"], ["zoom"], 14, 1.5, 18, 3] } });
  parcel({ id: "parcel-hover", type: "line",
    paint: { "line-color": INK, "line-width": 2,
      "line-opacity": ["case", ["boolean", ["feature-state", "hover"], false], 1, 0] } });

  // Cliffs: every parcel the active mode colors; the open block also gets a translucent ghost
  // of its height at today's prices.
  const cliff = (id, paint, filter) => parcel({ id, type: "fill-extrusion", minzoom: 13, ...(filter && { filter }),
    layout: { visibility: "none" }, paint: { "fill-extrusion-vertical-gradient": true, ...paint } });
  cliff("cliffs", { "fill-extrusion-opacity": 0.92 });
  cliff("cliffs-block", { "fill-extrusion-opacity": 0.95 }, ["==", ["get", "blk"], ""]);
  cliff("cliffs-market", { "fill-extrusion-color": INK, "fill-extrusion-opacity": 0.13 }, ["==", ["get", "blk"], ""]);

  map.addLayer({ id: "tract-fill", type: "fill", source: TRACTS, layout: { visibility: "none" },
    paint: { "fill-color": colorExpression("renters"), "fill-opacity": 0.82 } }, before);
  map.addLayer({ id: "tract-line", type: "line", source: TRACTS, layout: { visibility: "none" },
    paint: { "line-color": "#fcfcfb", "line-width": 1.5 } }, before);
}

const ready = (map) => !!map.getLayer("parcel-fill");

// Draw the map for a state: color mode, time-lapse year, chart range, property kind, block.
export function render(map, state) {
  if (!ready(map)) return;
  const tracts = MODES[state.mode].source === "tracts";
  const show = (id, on) => map.setLayoutProperty(id, "visibility", on ? "visible" : "none");
  ["tract-fill", "tract-line"].forEach((id) => show(id, tracts));
  ["parcel-fill", "parcel-seam", "parcel-flash"].forEach((id) => show(id, !tracts));

  const cliffs = state.cliffs && !tracts;
  CLIFF_LAYERS.forEach((id) => show(id, cliffs));

  if (tracts) {
    map.setPaintProperty("tract-fill", "fill-color", colorExpression(state.mode));
  } else {
    map.setPaintProperty("parcel-fill", "fill-color", parcelColor(state));
    map.setPaintProperty("parcel-fill", "fill-opacity", parcelOpacity(state));
    map.setFilter("parcel-flash", ["==", ["get", "by"], state.year ?? -1]);
  }
  map.setFilter("block-outline", ["==", ["get", "blk"], state.block || ""]);
  if (cliffs && !drawn?.cliffs) growth = reducedMotion() ? 1 : 0; // rise from the ground
  drawn = state;
  if (cliffs) paintCliffs(map, state);
}

const byYear = ["coalesce", ["get", "by"], 0];

// The active color mode; during the time-lapse, parcels not yet reset are blank.
function parcelColor(state) {
  const color = colorExpression(state.year != null ? "year" : state.mode);
  return state.year != null ? ["case", [">", byYear, state.year], NOT_YET, color] : color;
}

// Parcels outside the chart's highlighted range or the isolated property kind recede: they
// fade in 2D and drop flat in 3D.
function inFocus({ range, kind }) {
  const tests = [];
  if (range) tests.push([">=", byYear, range[0]], ["<=", byYear, range[1]]);
  if (kind) tests.push(["==", ["get", "kind"], kind]);
  return tests.length ? ["all", ...tests] : null;
}

function parcelOpacity(state) {
  const focus = inFocus(state);
  return focus ? ["case", focus, 0.92, 0.12] : ["interpolate", ["linear"], ["zoom"], 12, 0.85, 15, 0.92, 18, 0.8];
}

// Extrusion height in metres for a tax-per-sq-ft expression, scaled by the rise animation.
// Only parcels the active mode colors rise; the rest stay flat.
function cliffHeight(state, tpsf, cap = cliffCap) {
  const mode = state.year != null ? "year" : state.mode;
  const shown = ["all", ["!", ["has", "ex"]], ["has", MODES[mode].prop], ...(inFocus(state) ? [inFocus(state)] : [])];
  let height = ["case", shown, ["*", growth * METRES_PER_DOLLAR, ["min", tpsf, cap]], 0];
  if (state.year != null) height = ["case", [">", byYear, state.year], 0, height];
  return height;
}

function paintCliffs(map, state) {
  const tpsf = ["coalesce", ["get", "tpsf"], 0];
  // Tax per sq ft at today's prices scales today's by (tax + gap) / tax.
  const atMarket = ["*", tpsf, ["/", ["+", ["get", "tax"], ["get", "gap"]], ["max", ["get", "tax"], 1]]];
  const block = ["==", ["get", "blk"], state.block || ""];
  const color = parcelColor(state);
  map.setFilter("cliffs", state.block ? ["!", block] : null);
  map.setFilter("cliffs-block", block);
  map.setFilter("cliffs-market", ["all", block, ["has", "gap"]]);
  map.setPaintProperty("cliffs", "fill-extrusion-color", color);
  map.setPaintProperty("cliffs-block", "fill-extrusion-color", color);
  map.setPaintProperty("cliffs", "fill-extrusion-height", cliffHeight(state, tpsf));
  map.setPaintProperty("cliffs-block", "fill-extrusion-height", cliffHeight(state, tpsf));
  // The ghost gets more headroom than the cap on today's bills, so a big gap still shows.
  map.setPaintProperty("cliffs-market", "fill-extrusion-height", cliffHeight(state, atMarket, cliffCap * GHOST_HEADROOM));
}

// Tilts the camera into (or out of) the 3D view and raises the cliffs from the ground.
// `center` lands mid-way across the map above `covered` pixels of panel at its bottom.
const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const tilt = (on) => (on ? TILT : { pitch: 0, bearing: 0 });

export function setCliffs(map, on, { center, covered = 0 } = {}) {
  const reduceMotion = reducedMotion();
  map.easeTo({ ...tilt(on), ...(center && { center }),
    offset: [0, -covered / 2],
    zoom: on ? Math.min(Math.max(map.getZoom(), 15.4), 16.4) : map.getZoom(), duration: reduceMotion ? 0 : 1100 });
  if (!on || reduceMotion) return;
  const start = performance.now();
  const step = () => {
    const t = Math.min(1, (performance.now() - start) / GROW_MS);
    growth = 1 - (1 - t) ** 3;
    if (drawn?.cliffs && ready(map)) paintCliffs(map, drawn);
    if (t < 1) setTimeout(step, GROW_STEP_MS);
  };
  growth = 0;
  step();
}

export function onFeatureHover(map, handler) {
  let hovered = null;
  const set = (id, on) => id != null && map.setFeatureState({ source: PARCELS, sourceLayer: LAYER, id }, { hover: on });
  map.on("mousemove", PICKABLE, (e) => {
    const f = e.features[0];
    if (f.id !== hovered) {
      set(hovered, false);
      hovered = f.id;
      set(hovered, true);
    }
    map.getCanvas().style.cursor = "pointer";
    handler({ type: "parcel", ...f.properties }, e.point);
  });
  map.on("mousemove", "tract-fill", (e) => handler({ type: "tract", ...e.features[0].properties }, e.point));
  const leave = () => {
    set(hovered, false);
    hovered = null;
    map.getCanvas().style.cursor = "";
    handler(null);
  };
  map.on("mouseleave", PICKABLE, leave);
  map.on("mouseleave", "tract-fill", leave);
}

export function onParcelClick(map, handler) {
  map.on("click", PICKABLE, (e) => handler(e.features[0].properties));
}

// Sum of the Prop 13 gap over comparable houses currently drawn on screen.
export function gapInView(map) {
  if (!ready(map) || map.getLayoutProperty("parcel-fill", "visibility") === "none") return null;
  const seen = new Set();
  let gap = 0;
  let houses = 0;
  for (const f of map.queryRenderedFeatures({ layers: ["parcel-fill"] })) {
    if (seen.has(f.id) || f.properties.gap == null) continue;
    seen.add(f.id);
    gap += f.properties.gap;
    houses += 1;
  }
  return { gap, houses };
}

// Frames a block above `covered` pixels of panel at the map's bottom, at the 3D tilt if on.
export function fitBlock(map, coords, covered, cliffs) {
  const bounds = coords.reduce((b, c) => b.extend(c), new maplibregl.LngLatBounds(coords[0], coords[0]));
  map.fitBounds(bounds, { padding: { top: 80, left: 60, right: 60, bottom: covered + 40 }, maxZoom: 17.5,
    duration: 900, ...tilt(cliffs) });
}
