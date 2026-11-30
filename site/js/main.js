// Wires data, the shared store and the views together. Views read state; only handlers here
// and inside views call store.set.
import { loadData } from "./data.js";
import { createStore, changed } from "./state.js";
import { DEFAULT_MODE } from "./scales.js";
import { createMap, addLayers, render, onFeatureHover, onParcelClick, gapInView, fitBlock, setCliffs } from "./map.js";
import { renderBlock } from "./block.js";
import { createLegend } from "./legend.js";
import { createRail } from "./rail.js";
import { createTimelapse } from "./timelapse.js";
import { create3dToggle } from "./toggle3d.js";
import { createSearch } from "./search.js";
import { money } from "./format.js";
import { h } from "./dom.js";

const FEATURED_BLOCK = "addison-way-2300-even-90041";
const AREA_ZOOM = 13.2; // below this, the stat names the whole area

const $ = (sel) => document.querySelector(sel);
const panel = $("#block");
const mapTip = $("#map-tip");

const data = await loadData();
const store = createStore({ mode: DEFAULT_MODE, block: null, focus: null, year: null,
  range: null, pinned: null, kind: null, cliffs: false });

const map = await createMap("map", data.meta.area);
const centroid = new Map(data.search.map(([addr, lon, lat]) => [addr, [lon, lat]]));
const rail = createRail($("#rail-body"), { meta: data.meta, history: data.history, states: data.states, store });
createLegend($("#legend"), store);
createTimelapse($("#timelapse"), { meta: data.meta, store });
create3dToggle($("#toggle3d"), store);

// ---------- state -> views ----------

store.subscribe((state, prev) => {
  render(map, state);
  if (changed(state, prev, "block", "focus")) drawBlock(state);
  if (changed(state, prev, "cliffs")) {
    setCliffs(map, state.cliffs, { center: blockCenter(state.block), covered: panelOverMap() });
  }
  history.replaceState(null, "", state.block ? `#${state.block}` : location.pathname + location.search);
});

function drawBlock({ block: key, focus }) {
  const block = key && data.block(key);
  panel.hidden = !block;
  document.body.classList.toggle("block-open", !!block);
  if (block) renderBlock(panel, block, { onClose: () => store.set({ block: null, focus: null }), focus,
    compare: data.states?.states.filter((st) => ["TX", "FL"].includes(st.code)) ?? [] });
}

const blockCoords = (key) => data.block(key)?.houses.map((x) => centroid.get(x.addr)).filter(Boolean) ?? [];

function flyToBlock(key) {
  const coords = blockCoords(key);
  if (coords.length) fitBlock(map, coords, panelOverMap(), store.get().cliffs);
}

// Pixels of the map's bottom edge the block panel covers (none on phones, where it sits below).
function panelOverMap() {
  if (panel.hidden) return 0;
  return Math.max(0, map.getContainer().getBoundingClientRect().bottom - panel.getBoundingClientRect().top);
}

function blockCenter(key) {
  const coords = blockCoords(key);
  if (!coords.length) return null;
  const mid = (i) => coords.reduce((sum, c) => sum + c[i], 0) / coords.length;
  return [mid(0), mid(1)];
}

const updateTotal = () => {
  const view = map.getZoom() < AREA_ZOOM ? null : gapInView(map);
  rail.setTotal(view, view ? "in view" : data.meta.area.name);
};

// ---------- map events ----------

map.on("load", () => {
  addLayers(map, { parcelsUrl: "data/parcels.pmtiles", tractsUrl: "data/tracts.geojson", tpsfCap: data.meta.tpsfCap });
  render(map, store.get());
  onFeatureHover(map, showMapTip);
  onParcelClick(map, (p) => p.blk && openBlock(p.blk, { fly: true }));
  if (store.get().block) return; // a search finished while the map loaded
  const shared = blockFromHash();
  if (shared) openBlock(shared, { fly: true });
  else openBlock(FEATURED_BLOCK, { fly: false });
});
map.on("idle", updateTotal);
updateTotal();

// ---------- inputs ----------

createSearch($("#q"), $("#q-list"), data.search, ({ addr, lon, lat, block }) => {
  if (block) openBlock(block, { fly: true, focus: addr });
  else map.flyTo({ center: [lon, lat], zoom: 17.5 });
});

window.addEventListener("hashchange", () => {
  const key = blockFromHash();
  if (key && key !== store.get().block) openBlock(key, { fly: true });
});

// Share links are #<block-key>; older links used #b=<block-key>.
function blockFromHash() {
  const hash = decodeURIComponent(location.hash.slice(1));
  return hash.startsWith("b=") ? hash.slice(2) : hash || null;
}

function openBlock(key, { fly, focus = null }) {
  if (!data.block(key)) return;
  store.set({ block: key, focus });
  if (fly) flyToBlock(key);
}

function showMapTip(f, point) {
  if (!f) {
    mapTip.hidden = true;
    return;
  }
  mapTip.replaceChildren(...(f.type === "tract" ? tractTip(f) : parcelTip(f)));
  mapTip.style.transform = `translate(${point.x + 14}px, ${point.y + 14}px)`;
  mapTip.hidden = false;
}

const KIND_LABEL = { h: "House", a: "Apartments", c: "Commercial", o: "Other" };

function parcelTip(p) {
  if (p.ex) return [h("strong", {}, p.addr || "—"), h("span", {}, "Exempt")];
  const year = p.by == null ? "—" : p.by <= 1975 ? "1975 or earlier" : p.by;
  const units = `${KIND_LABEL[p.kind] ?? ""}${p.units > 1 ? `, ${p.units} units` : ""}`;
  return [
    h("strong", {}, money(p.tax), h("span", {}, ` a year · tax set in ${year}`)),
    h("span", {}, `${p.addr || "—"} · ${units}`),
    p.gap != null ? h("span", {}, p.gap >= 0 ? `${money(p.gap)} less than a new buyer would pay`
      : `${money(-p.gap)} more than a new buyer would pay`) : null,
  ].filter(Boolean);
}

function tractTip(t) {
  return [
    h("strong", {}, t.name),
    h("span", {}, `Renters: ${t.renterOk ? `${t.renterPct}%` : "too few to say"}`),
    h("span", {}, `Owners since before 1990: ${t.preOk ? `${t.prePct}%` : "too few to say"}`),
  ];
}
