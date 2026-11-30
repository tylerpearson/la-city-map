// Map view: a warm OSM basemap (style/basemap.json, built on OpenFreeMap tiles), assessor
// parcels streamed from PMTiles, and Census tracts. `render(map, state)` is the only way
// the rest of the app changes what's drawn.
import { MODES, NOT_YET, colorExpression } from "./scales.js";

const BASEMAP = new URL("style/basemap.json", location.href).href;
const PARCELS = "parcels";
const LAYER = "parcels"; // tippecanoe --layer in pipeline/tiles.sh
const TRACTS = "tracts";
const INK = "#1f1d1a";

let protocolAdded = false;

export function createMap(container, { center, zoom }) {
  if (!protocolAdded) {
    maplibregl.addProtocol("pmtiles", new pmtiles.Protocol().tile);
    protocolAdded = true;
  }
  const map = new maplibregl.Map({
    container, style: BASEMAP, center, zoom, minZoom: 11, maxZoom: 19,
    attributionControl: { compact: true },
  });
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  return map;
}

const firstSymbolLayer = (map) => map.getStyle().layers.find((l) => l.type === "symbol")?.id;

export function addLayers(map, { parcelsUrl, tractsUrl }) {
  const before = firstSymbolLayer(map);
  map.addSource(PARCELS, {
    type: "vector", url: `pmtiles://${new URL(parcelsUrl, location.href)}`,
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

  if (tracts) {
    map.setPaintProperty("tract-fill", "fill-color", colorExpression(state.mode));
  } else {
    const color = colorExpression(state.year != null ? "year" : state.mode);
    map.setPaintProperty("parcel-fill", "fill-color", state.year != null
      ? ["case", [">", ["coalesce", ["get", "by"], 0], state.year], NOT_YET, color]
      : color);
    map.setPaintProperty("parcel-fill", "fill-opacity", parcelOpacity(state));
    map.setFilter("parcel-flash", ["==", ["get", "by"], state.year ?? -1]);
  }
  map.setFilter("block-outline", ["==", ["get", "blk"], state.block || ""]);
}

// Parcels outside the chart's highlighted range or the isolated property kind fade back.
function parcelOpacity({ range, kind }) {
  const base = ["interpolate", ["linear"], ["zoom"], 12, 0.85, 15, 0.92, 18, 0.8];
  const tests = [];
  if (range) tests.push(["all", [">=", ["coalesce", ["get", "by"], 0], range[0]], ["<=", ["coalesce", ["get", "by"], 0], range[1]]]);
  if (kind) tests.push(["==", ["get", "kind"], kind]);
  if (!tests.length) return base;
  return ["case", ["all", ...tests], 0.92, 0.12];
}

export function onFeatureHover(map, handler) {
  let hovered = null;
  const set = (id, on) => id != null && map.setFeatureState({ source: PARCELS, sourceLayer: LAYER, id }, { hover: on });
  map.on("mousemove", "parcel-fill", (e) => {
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
  map.on("mouseleave", "parcel-fill", leave);
  map.on("mouseleave", "tract-fill", leave);
}

export function onParcelClick(map, handler) {
  map.on("click", "parcel-fill", (e) => handler(e.features[0].properties));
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

export function fitBlock(map, coords, padding) {
  const bounds = coords.reduce((b, c) => b.extend(c), new maplibregl.LngLatBounds(coords[0], coords[0]));
  map.fitBounds(bounds, { padding: { top: 80, left: 60, right: 60, bottom: padding + 40 }, maxZoom: 17.5, duration: 900 });
}
