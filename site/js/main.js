// Wires data, the shared store and the views together. Views read state; only handlers here
// and inside views call store.set.
import { loadData } from "./data.js";
import { createStore, changed } from "./state.js";
import { DEFAULT_MODE, reconcileKind, houseMode } from "./scales.js";
import { createMap, addLayers, render, onFeatureHover, onParcelClick, onCellClick, fitBlock, setCliffs,
  PARCEL_ZOOM } from "./map.js";
import { renderBlock } from "./block.js";
import { renderParcel } from "./parcelcard.js";
import { createLegend } from "./legend.js";
import { createRail } from "./rail.js";
import { create3dToggle } from "./toggle3d.js";
import { createSearch } from "./search.js";
import { tipContent } from "./maptip.js";

const FEATURED_BLOCK = "addison-way-2300-even-90041";
const PLACE_ZOOM = 17.5;

const $ = (sel) => document.querySelector(sel);
const panel = $("#block");
const mapTip = $("#map-tip");
const phone = matchMedia("(max-width: 820px)"); // app.css stacks the map below the rail here

const data = await loadData();
const store = createStore({ mode: DEFAULT_MODE, block: null, focus: null, place: null,
  range: null, pinned: null, kind: null, cliffs: false }, reconcileKind);

const map = createMap("map", data.meta.area);
createRail($("#rail-body"), { meta: data.meta, history: data.history, states: data.states,
  revenue: data.revenue, fairness: data.fairness, store });
createLegend($("#legend"), store, { tpsfCap: data.meta.tpsfCap });
create3dToggle($("#toggle3d"), store);

// ---------- state -> views ----------

store.subscribe((state, prev) => {
  render(map, state);
  if (changed(state, prev, "block", "focus", "place") || houseMode(state.mode) !== houseMode(prev.mode)) {
    drawPanel(state);
  }
  if (changed(state, prev, "cliffs")) {
    blockCenter(state.block).then((center) => {
      if (store.get().cliffs === state.cliffs) setCliffs(map, state.cliffs, { center, covered: panelOverMap() });
    });
  }
  history.replaceState(null, "", state.block ? `#${state.block}` : location.pathname + location.search);
});

// The panel shows the open block, or the searched parcel on no block, or nothing.
function drawPanel(state) {
  if (state.place) showPanel(() => renderParcel(panel, state.place, { onClose: () => store.set({ place: null }) }));
  else drawBlock(state);
}

function showPanel(draw) {
  panel.hidden = !draw;
  document.body.classList.toggle("block-open", !!draw);
  draw?.();
}

// Blocks are loaded before they're opened, so this resolves from the cache.
async function drawBlock({ block: key, focus }) {
  const block = await data.block(key);
  const now = store.get();
  if (now.block !== key || now.focus !== focus || now.place) return; // superseded meanwhile
  showPanel(block && (() => renderBlock(panel, block, {
    onClose: () => store.set({ block: null, focus: null }), focus, mode: houseMode(now.mode),
    compare: data.states?.states.filter((st) => ["TX", "FL"].includes(st.code)) ?? [] })));
}

async function flyToBlock(key) {
  const coords = await data.blockPoints(key);
  if (coords.length && store.get().block === key) fitBlock(map, coords, panelOverMap(), store.get().cliffs);
}

// Pixels of the map's bottom edge the block panel covers (none on phones, where it sits below).
function panelOverMap() {
  if (panel.hidden) return 0;
  return Math.max(0, map.getContainer().getBoundingClientRect().bottom - panel.getBoundingClientRect().top);
}

async function blockCenter(key) {
  const coords = await data.blockPoints(key);
  if (!coords.length) return null;
  const mid = (i) => coords.reduce((sum, c) => sum + c[i], 0) / coords.length;
  return [mid(0), mid(1)];
}

// ---------- map events ----------

map.on("load", () => {
  addLayers(map, { parcelsDir: "data/parcels", cellsUrl: "data/cells.pmtiles", tractsUrl: "data/tracts.geojson",
    tpsfCap: data.meta.tpsfCap });
  render(map, store.get());
  onFeatureHover(map, showMapTip);
  onParcelClick(map, (p) => p.blk && openBlock(p.blk, { fly: true }));
  onCellClick(map, (center) => map.easeTo({ center, zoom: PARCEL_ZOOM + 0.5 }));
  if (store.get().block || opening) return; // a search opened a block while the map loaded
  const shared = blockFromHash();
  if (shared) openBlock(shared, { fly: true });
  else openBlock(FEATURED_BLOCK, { fly: false });
});

// ---------- inputs ----------

createSearch($("#q"), $("#q-list"), data.searchEntries, (entry) => {
  if (entry.block) openBlock(entry.block, { fly: true, focus: entry.addr });
  else showPlace(entry);
  if (phone.matches) $(".stage").scrollIntoView({ behavior: "smooth" });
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

// Opens a block once its ZIP file has loaded; a later call wins over one still loading.
let opening = 0;
async function openBlock(key, { fly, focus = null }) {
  const ticket = ++opening;
  if (!(await data.block(key)) || ticket !== opening) return;
  store.set({ block: key, focus, place: null });
  if (fly) flyToBlock(key);
}

// A searched address outside any block: close the open block and pin the address.
function showPlace(place) {
  opening++; // supersedes a block still loading
  store.set({ block: null, focus: null, place });
  map.flyTo({ center: [place.lon, place.lat], zoom: PLACE_ZOOM });
}

function showMapTip(f, point) {
  if (!f) {
    mapTip.hidden = true;
    return;
  }
  mapTip.replaceChildren(...tipContent(f, store.get().mode));
  mapTip.style.transform = `translate(${point.x + 14}px, ${point.y + 14}px)`;
  mapTip.hidden = false;
}
