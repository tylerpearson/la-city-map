// Map view: a warm OSM basemap (style/basemap.json), grid cells summarizing parcels below
// PARCEL_ZOOM (halving in size each zoom, from about 2 km at z7 to 62.5 m at z12; see
// pipeline/grid.py), assessor parcels from regional
// PMTiles at and above it, and Census tracts. `render(map, state)` is the only way the rest of
// the app changes what's drawn; `syncLevel` reports which of cells or parcels is showing.
import { MODES, colorExpression, cellFilter } from "./scales.js";
import { pmtilesSource, regionalSource, warmRegion } from "./tiles.js";
import { parseRef } from "./blockref.js";

const BASEMAP = "style/basemap.json";
const PARCELS = "parcels";
const LAYER = "parcels"; // tippecanoe --layer in pipeline/tiles.sh
const CELLS = "cells";
const CELL_LAYER = "cells";
const TRACTS = "tracts";
export const PARCEL_ZOOM = 13; // parcels draw from here; cells below
// Event data for the page's own camera flights: their move events carry `steered`, so free
// movement can be told apart (main.js follows the region only on that).
export const STEERED = { steered: true };
const INK = "#1f1d1a";

// 3D "tax cliffs": parcels extruded by tax per sq ft, capped at each region's 98th percentile.
const CLIFF_LAYERS = ["cliffs", "cliffs-block", "cliffs-market"];
const PARCEL_PICKABLE = ["parcel-fill", "cliffs", "cliffs-block"]; // parcels the pointer hits, 2D or 3D
const PICKABLE = { parcel: PARCEL_PICKABLE, cell: ["cell-fill"], tract: ["tract-fill"] }; // tooltip type -> layers
const GROW_MS = 1200;
const GHOST_HEADROOM = 2;
const GROW_STEP_MS = 80; // each step re-evaluates the height expressions, so keep them few
const METRES_PER_DOLLAR = 3; // $1 per sq ft a year stands 3 m tall
const TILT = { pitch: 58, bearing: -20 };
let regionList = []; // regions.js list, default first: colors and caps follow each feature's `rg`
let cliffCap = Infinity; // a number, or an expression matching `rg`
let growth = 1; // 0 -> 1 while the cliffs rise
let drawn = null; // last state rendered, for animation frames
let pin = null; // marker on a searched address outside any block
const phone = matchMedia("(max-width: 820px)"); // app.css stacks the page into one column here

export function createMap(container, { center, zoom }) {
  const map = new maplibregl.Map({
    container, style: BASEMAP, center, zoom, minZoom: 6, maxZoom: 19,
    attributionControl: { compact: true }, cooperativeGestures: phone.matches,
  });
  // Compact attribution opens expanded; fold it to its (i) button as soon as it has content.
  const foldAttribution = () => map.getContainer().querySelector(".maplibregl-ctrl-attrib")
    ?.classList.remove("maplibregl-compact-show");
  map.once("load", foldAttribution);
  map.once("idle", foldAttribution);
  fitToScreen(map);
  phone.addEventListener("change", () => fitToScreen(map));
  return map;
}

// Phones pinch to zoom and pan with two fingers, so one finger scrolls the page past the map
// and no zoom buttons are needed. Larger screens get the buttons at the top left.
let zoomButtons = null; // made on first use, so importing this module never needs maplibregl
function fitToScreen(map) {
  zoomButtons ??= new maplibregl.NavigationControl({ showCompass: false });
  if (phone.matches) {
    map.cooperativeGestures.enable();
    if (map.hasControl(zoomButtons)) map.removeControl(zoomButtons);
  } else {
    map.cooperativeGestures.disable();
    if (!map.hasControl(zoomButtons)) map.addControl(zoomButtons, "top-left");
  }
}

// What the map draws at a zoom: "cells" below PARCEL_ZOOM, "parcels" from it.
export const levelAt = (zoom) => (zoom < PARCEL_ZOOM ? "cells" : "parcels");

// Keeps the store's `level` in step with the map now and after every zoom.
export function syncLevel(map, store) {
  const sync = () => store.set({ level: levelAt(map.getZoom()) });
  sync();
  map.on("zoomend", sync);
}

// Two zooms before parcels draw, start reading the headers of the parcel archives in view, so
// the first parcel tiles arrive in one round trip.
const WARM_FROM = PARCEL_ZOOM - 2;
function warmParcelsNear(map) {
  const warm = () => {
    if (map.getZoom() < WARM_FROM) return;
    const b = map.getBounds();
    warmRegion(PARCELS, [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()]);
  };
  map.on("moveend", warm);
  warm();
}

const firstSymbolLayer = (map) => map.getStyle().layers.find((l) => l.type === "symbol")?.id;

// A feature's region id in an expression; "" on a tile cached before features carried one.
const RG = ["to-string", ["get", "rg"]];

// Each region's 3D cap (meta tpsfCap) for its own parcels; a parcel without `rg` takes the
// default region's.
function capExpression(list) {
  const cap = (r) => r.tpsfCap ?? 1e9;
  const [first, ...rest] = list;
  return rest.length ? ["match", RG, ...rest.flatMap((r) => [r.id, cap(r)]), cap(first)] : cap(first);
}

// `regions` is regions.js's createRegions result.
export function addLayers(map, { parcelsIndex, parcelsDir, cellsUrl, tractsUrl, regions }) {
  regionList = regions.list;
  cliffCap = capExpression(regionList);
  const before = firstSymbolLayer(map);
  map.addSource(PARCELS, { type: "vector", url: regionalSource(PARCELS, parcelsIndex, parcelsDir) });
  map.addSource(CELLS, { type: "vector", url: pmtilesSource(cellsUrl) });
  warmParcelsNear(map);
  map.addSource(TRACTS, { type: "geojson", data: tractsUrl, attribution: "ACS 2020–24, U.S. Census Bureau" });

  map.addLayer({ id: "cell-fill", type: "fill", source: CELLS, "source-layer": CELL_LAYER, maxzoom: PARCEL_ZOOM,
    paint: { "fill-color": colorExpression("gap", "cells"), "fill-outline-color": "rgba(0, 0, 0, 0)" } }, before);

  const parcel = (layer) => map.addLayer({ source: PARCELS, "source-layer": LAYER, minzoom: PARCEL_ZOOM, ...layer }, before);
  parcel({ id: "parcel-fill", type: "fill", paint: { "fill-color": colorExpression("gap", "parcels") } });
  // Surface-colored seams between lots once they're big enough to read individually.
  parcel({
    id: "parcel-seam", type: "line",
    paint: { "line-color": "#f7f4ee", "line-width": ["interpolate", ["linear"], ["zoom"], 13, 0, 14, 0.2, 17, 1.2] },
  });
  parcel({ id: "block-outline", type: "line", filter: ["==", ["get", "blk"], ""],
    paint: { "line-color": INK, "line-width": ["interpolate", ["linear"], ["zoom"], 13, 1, 14, 1.5, 18, 3] } });
  parcel({ id: "parcel-hover", type: "line",
    paint: { "line-color": INK, "line-width": 2,
      "line-opacity": ["case", ["boolean", ["feature-state", "hover"], false], 1, 0] } });

  // Cliffs: every parcel the active mode colors; the open block also gets a translucent ghost
  // of its height at today's prices.
  const cliff = (id, paint, filter) => parcel({ id, type: "fill-extrusion", ...(filter && { filter }),
    layout: { visibility: "none" }, paint: { "fill-extrusion-vertical-gradient": true, ...paint } });
  cliff("cliffs", { "fill-extrusion-opacity": 0.92 });
  cliff("cliffs-block", { "fill-extrusion-opacity": 0.95 }, ["==", ["get", "blk"], ""]);
  cliff("cliffs-market", { "fill-extrusion-color": INK, "fill-extrusion-opacity": 0.13 }, ["==", ["get", "blk"], ""]);

  map.addLayer({ id: "tract-fill", type: "fill", source: TRACTS, layout: { visibility: "none" },
    paint: { "fill-color": colorExpression("renters"), "fill-opacity": 0.82 } }, before);
  map.addLayer({ id: "tract-line", type: "line", source: TRACTS, layout: { visibility: "none" },
    paint: { "line-color": "#fcfcfb", "line-width": 1.5 } }, before);

  // Each region's credit, at every zoom while it is the region in view: the attribution control
  // lists a source's credit only while a shown layer uses it, so each rides an empty source whose
  // layer render() shows for its region alone.
  for (const r of regionList.filter((r) => r.attribution)) {
    map.addSource(creditOf(r.id), { type: "geojson", data: { type: "FeatureCollection", features: [] },
      attribution: r.attribution });
    map.addLayer({ id: creditOf(r.id), type: "fill", source: creditOf(r.id), layout: { visibility: "none" } });
  }
}

const creditOf = (id) => `credit-${id}`;

const ready = (map) => !!map.getLayer("parcel-fill");

// Draw the map for a state: color mode, chart range, property kind, block, searched place.
export function render(map, state) {
  if (!ready(map)) return;
  const tracts = MODES[state.mode].source === "tracts";
  const show = (id, on) => map.setLayoutProperty(id, "visibility", on ? "visible" : "none");
  ["tract-fill", "tract-line"].forEach((id) => show(id, tracts));
  ["cell-fill", "parcel-fill", "parcel-seam"].forEach((id) => show(id, !tracts));

  const cliffs = state.cliffs && !tracts;
  CLIFF_LAYERS.forEach((id) => show(id, cliffs));
  regionList.filter((r) => r.attribution).forEach((r) => show(creditOf(r.id), r.id === state.region));

  if (tracts) {
    map.setPaintProperty("tract-fill", "fill-color", colorExpression(state.mode, "parcels", regionList));
  } else {
    map.setPaintProperty("parcel-fill", "fill-color", colorExpression(state.mode, "parcels", regionList));
    map.setPaintProperty("parcel-fill", "fill-opacity", parcelOpacity(state));
    map.setPaintProperty("cell-fill", "fill-color", colorExpression(state.mode, "cells", regionList));
    // A cell with nothing to say in this mode (no houses for the break) is left out, not gray,
    // unless it is mostly burned lots.
    map.setFilter("cell-fill", cellFilter(state.mode));
    map.setPaintProperty("cell-fill", "fill-opacity", parcelOpacity(state, { kinds: false }));
  }
  map.setFilter("block-outline", onBlock(state.block));
  drawPin(map, state.place);
  if (cliffs && !drawn?.cliffs) growth = reducedMotion() ? 1 : 0; // rise from the ground
  drawn = state;
  if (cliffs) paintCliffs(map, state);
}

const byYear = ["coalesce", ["get", "by"], 0];

// Parcels on the block a reference (blockref.js) names: its key in its region, since regions can
// share a key. None for no block.
function onBlock(ref) {
  if (!ref) return ["==", ["get", "blk"], ""];
  const { rg, key } = parseRef(ref);
  return ["all", ["==", ["get", "blk"], key], ["==", ["get", "rg"], rg]];
}

function drawPin(map, place) {
  if (!place) {
    pin?.remove();
    pin = null;
    return;
  }
  pin ??= new maplibregl.Marker({ color: INK });
  pin.setLngLat([place.lon, place.lat]).addTo(map);
}

// Parcels outside the chart's highlighted range or the isolated property kind recede: they
// fade in 2D and drop flat in 3D. Cells mix kinds, so only the range applies to them.
function inFocus({ range, kind }, { kinds = true } = {}) {
  const tests = [];
  if (range) tests.push([">=", byYear, range[0]], ["<=", byYear, range[1]]);
  if (kind && kinds) tests.push(["==", ["get", "kind"], kind]);
  return tests.length ? ["all", ...tests] : null;
}

function parcelOpacity(state, options) {
  const focus = inFocus(state, options);
  return focus ? ["case", focus, 0.92, 0.12] : ["interpolate", ["linear"], ["zoom"], 12, 0.85, 15, 0.92, 18, 0.8];
}

// Extrusion height in metres for a tax-per-sq-ft expression, scaled by the rise animation.
// Only parcels the active mode colors rise; the rest, burned lots included, stay flat.
function cliffHeight(state, tpsf, cap = cliffCap) {
  const shown = ["all", ["!", ["has", "ex"]], ["!", ["has", "burned"]], ["has", MODES[state.mode].prop],
    ...(inFocus(state) ? [inFocus(state)] : [])];
  return ["case", shown, ["*", growth * METRES_PER_DOLLAR, ["min", tpsf, cap]], 0];
}

function paintCliffs(map, state) {
  const tpsf = ["coalesce", ["get", "tpsf"], 0];
  // Tax per sq ft at today's prices scales today's by (tax + gap) / tax.
  const atMarket = ["*", tpsf, ["/", ["+", ["get", "tax"], ["get", "gap"]], ["max", ["get", "tax"], 1]]];
  const block = onBlock(state.block);
  const color = colorExpression(state.mode, "parcels", regionList);
  map.setFilter("cliffs", state.block ? ["!", block] : null);
  map.setFilter("cliffs-block", block);
  map.setFilter("cliffs-market", ["all", block, ["has", "gap"]]);
  map.setPaintProperty("cliffs", "fill-extrusion-color", color);
  map.setPaintProperty("cliffs-block", "fill-extrusion-color", color);
  map.setPaintProperty("cliffs", "fill-extrusion-height", cliffHeight(state, tpsf));
  map.setPaintProperty("cliffs-block", "fill-extrusion-height", cliffHeight(state, tpsf));
  // The ghost gets more headroom than the cap on today's bills, so a big gap still shows.
  map.setPaintProperty("cliffs-market", "fill-extrusion-height", cliffHeight(state, atMarket, ["*", cliffCap, GHOST_HEADROOM]));
}

// Tilts the camera into (or out of) the 3D view at the current zoom and raises the cliffs from
// the ground. Turning on, `center` lands mid-way across the part of the map that `covered`
// ({ top, bottom } pixels under overlays) leaves clear; turning off untilts in place.
const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const tilt = (on) => (on ? TILT : { pitch: 0, bearing: 0 });

export function setCliffs(map, on, { center, covered = { top: 0, bottom: 0 } } = {}) {
  const reduceMotion = reducedMotion();
  map.easeTo({ ...tilt(on), ...(on && center && { center, offset: [0, (covered.top - covered.bottom) / 2] }),
    duration: reduceMotion ? 0 : 1100 });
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

// Calls handler({ type: "parcel" | "cell" | "tract", ...props }, point) as the pointer moves
// over a feature, and handler(null) when it leaves. Hovered parcels get an outline.
export function onFeatureHover(map, handler) {
  let hovered = null;
  const outline = (id, on) => id != null && map.setFeatureState({ source: PARCELS, sourceLayer: LAYER, id }, { hover: on });
  const hover = (id) => {
    if (id === hovered) return;
    outline(hovered, false);
    hovered = id;
    outline(hovered, true);
  };
  for (const [type, layers] of Object.entries(PICKABLE)) {
    map.on("mousemove", layers, (e) => {
      const f = e.features[0];
      hover(type === "parcel" ? f.id : null);
      if (type === "parcel") map.getCanvas().style.cursor = "pointer";
      handler({ type, ...f.properties }, e.point);
    });
    map.on("mouseleave", layers, () => {
      hover(null);
      if (type === "parcel") map.getCanvas().style.cursor = "";
      handler(null);
    });
  }
}

// The region most of the data drawn around `point` (a screen point) belongs to, from the features'
// own `rg`, or null when none is drawn there. Cells, parcels and tracts all carry it.
const REGIONAL = ["cell-fill", "parcel-fill", "tract-fill"];
const AROUND_PX = 24;
export function regionAt(map, { x, y }) {
  if (!ready(map)) return null;
  const counts = new Map();
  for (const f of map.queryRenderedFeatures([[x - AROUND_PX, y - AROUND_PX], [x + AROUND_PX, y + AROUND_PX]],
    { layers: REGIONAL })) {
    const rg = f.properties?.rg;
    if (rg) counts.set(rg, (counts.get(rg) ?? 0) + 1);
  }
  return [...counts].sort((a, b) => b[1] - a[1])[0]?.[0] ?? null;
}

export function onParcelClick(map, handler) {
  map.on("click", PARCEL_PICKABLE, (e) => handler(e.features[0].properties));
}

export function onCellClick(map, handler) {
  map.on("click", "cell-fill", (e) => handler(e.lngLat));
  map.on("mouseenter", "cell-fill", () => { map.getCanvas().style.cursor = "zoom-in"; });
  map.on("mouseleave", "cell-fill", () => { map.getCanvas().style.cursor = ""; });
}

// A flight lasts FLIGHT_MS within a neighborhood and longer the farther the block is, so a
// jump across the county can be followed.
const FLIGHT_MS = 900;
const FLIGHT_MS_PER_KM = 25;
const FLIGHT_MS_MAX = 2800;
const flightMs = (map, to) =>
  Math.min(FLIGHT_MS_MAX, FLIGHT_MS + (map.getCenter().distanceTo(to) / 1000) * FLIGHT_MS_PER_KM);

// Frames a block in the part of the map that `covered` ({ top, bottom } pixels under the legend
// and panel) leaves clear, at the 3D tilt if on. `animate: false` jumps there (for the first view).
export function fitBlock(map, coords, covered, cliffs, { animate = true } = {}) {
  const bounds = coords.reduce((b, c) => b.extend(c), new maplibregl.LngLatBounds(coords[0], coords[0]));
  map.resize(STEERED); // on phones the map just shrank for the panel, before its resize observer ran
  const margin = phone.matches ? 16 : 40;
  map.fitBounds(bounds, { padding: { top: covered.top + margin, left: margin, right: margin,
    bottom: covered.bottom + margin }, maxZoom: 17.5,
    duration: animate && !reducedMotion() ? flightMs(map, bounds.getCenter()) : 0, ...tilt(cliffs) }, STEERED);
}
