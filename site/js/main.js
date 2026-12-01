// Wires data, the shared store and the views together. Views read state; only handlers here
// and inside views call store.set.
import { loadData } from "./data.js";
import { createStore, changed } from "./state.js";
import { DEFAULT_MODE, reconcile, houseMode, isTractMode } from "./scales.js";
import { createMap, addLayers, render, syncLevel, onFeatureHover, onParcelClick, onCellClick, fitBlock, setCliffs,
  PARCEL_ZOOM } from "./map.js";
import { renderBlock } from "./block.js";
import { renderParcel } from "./parcelcard.js";
import { createLegend } from "./legend.js";
import { createRail } from "./rail.js";
import { create3dToggle } from "./toggle3d.js";
import { createSearch } from "./search.js";
import { createTour } from "./tour.js";
import { createRegionSwitch } from "./regionswitch.js";
import { followRegion, parseHash } from "./regions.js";
import { tipContent } from "./maptip.js";
import { tipCorner } from "./place.js";

const PLACE_ZOOM = 17.5;
const BLOCK_ZOOM = 17; // a shared block starts here until it is fitted
const REGION_FLIGHT_MS = 2800;

const $ = (sel) => document.querySelector(sel);
const panel = $("#block");
const mapTip = $("#map-tip");
const phone = matchMedia("(max-width: 820px)"); // app.css stacks the page into one column here
// On phones the page is one column, so the part a pick changes is brought to the top.
const bringUp = (el) => { if (phone.matches) el.scrollIntoView({ behavior: "smooth" }); };

const data = await loadData();
const { regions } = data;

// The page opens on the default region; a shared link opens on its block or region instead.
const opened = parseHash(currentHash(), regions.ids);
const sharedBlock = await data.block(opened.block);
const sharedCenter = sharedBlock && await blockCenter(sharedBlock.key);
const startRegion = sharedBlock ? regions.get(sharedBlock.rg).id : opened.region ?? regions.default;

const store = createStore({ mode: DEFAULT_MODE, level: "cells", block: null, focus: null, place: null,
  range: null, pinned: null, kind: null, cliffs: false, region: startRegion }, reconcile);

// The rail renders first and on its own: a map that fails (no WebGL, a bad style) leaves it whole.
createRail($("#rail-body"), { regions, store });

const map = sharedCenter ? startMap({ center: sharedCenter, zoom: BLOCK_ZOOM })
  : startMap({ center: middle(regions.get(startRegion).home), zoom: 9 }, regions.get(startRegion).home);

// The camera starts at `view`, fitted to `bounds` when given so the region fills any screen.
function startMap(view, bounds) {
  try {
    const map = createMap("map", view);
    createLegend($("#legend"), store, { regions });
    create3dToggle($("#toggle3d"), store);
    if (bounds) map.fitBounds(bounds, { padding: countyPadding(map), animate: false });
    return map;
  } catch (err) {
    console.error(err);
    document.body.classList.add("no-map");
    return null;
  }
}

function middle([w, s, e, n]) {
  return [(w + e) / 2, (s + n) / 2];
}

// Keeps the region clear of the legend.
function countyPadding(map) {
  const { top, bottom } = mapCover(map);
  return { top: top + 12, bottom: bottom + 12, left: 12, right: 12 };
}

// ---------- state -> views ----------

let panelDrawn = Promise.resolve(); // settles once the panel shows the current block or place

store.subscribe((state, prev) => {
  if (map) render(map, state);
  // The map legend keys the row's colors only while it shows the same parcel scale.
  panel.classList.toggle("needs-key", isTractMode(state.mode) || state.level === "cells");
  if (changed(state, prev, "block", "focus", "place") || houseMode(state.mode) !== houseMode(prev.mode)) {
    panelDrawn = drawPanel(state);
  }
  if (map && changed(state, prev, "cliffs")) {
    blockCenter(state.block).then((center) => {
      if (store.get().cliffs === state.cliffs) setCliffs(map, state.cliffs, { center, covered: mapCover(map) });
    });
  }
  syncUrl(state, prev);
});

// The URL names the open block, or else a region other than the default.
const hashFor = ({ block, region }) => (block ? `#${block}` : region !== regions.default ? `#${region}` : "");
const urlFor = (hash) => hash || location.pathname + location.search;

// Closing a block is a step of its own, so Back reopens the block instead of landing on an entry
// that looks the same as the one before it. A region the camera follows replaces the entry; the
// switch pushes its own (goToRegion).
function syncUrl(state, prev) {
  const hash = hashFor(state);
  if (location.hash === hash) return;
  if (!state.block && prev.block) history.pushState(null, "", urlFor(hash));
  else history.replaceState(null, "", urlFor(hash));
}

// The panel shows the open block, or the searched parcel on no block, or nothing. Each is worded
// in its own region, whatever region the rest of the page follows.
async function drawPanel(state) {
  const { place } = state;
  if (place) {
    const region = regions.get(regions.at([place.lon, place.lat]) ?? state.region);
    showPanel(() => renderParcel(panel, place, { onClose: dismissPanel, region }));
  } else await drawBlock(state);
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
    onClose: dismissPanel, focus, mode: houseMode(now.mode), region: regions.get(block.rg) })));
}

// Frames the open block once the panel is up, so the fit clears the part of the map it covers.
async function fitToBlock(key, { animate }) {
  const [coords] = await Promise.all([data.blockPoints(key), panelDrawn]);
  if (map && coords.length && store.get().block === key) {
    fitBlock(map, coords, mapCover(map), store.get().cliffs, { animate });
  }
}

// Pixels along the map's top and bottom edges that overlays cover: the legend (at the top on
// desktop, the bottom on phones) and the block panel (over the bottom on desktop, above the
// map on phones).
function mapCover(map) {
  const box = map.getContainer().getBoundingClientRect();
  const cover = { top: 0, bottom: 0 };
  for (const el of [$("#legend"), panel]) {
    const r = el.getBoundingClientRect(); // all zero for the panel on phones (display: contents)
    if (el.hidden || !r.height || r.bottom <= box.top || r.top >= box.bottom) continue;
    if (r.top + r.bottom < box.top + box.bottom) cover.top = Math.max(cover.top, r.bottom - box.top);
    else cover.bottom = Math.max(cover.bottom, box.bottom - r.top);
  }
  return cover;
}

async function blockCenter(key) {
  const coords = await data.blockPoints(key);
  if (!coords.length) return null;
  const mid = (i) => coords.reduce((sum, c) => sum + c[i], 0) / coords.length;
  return [mid(0), mid(1)];
}

// ---------- map events ----------

map?.on("load", () => {
  addLayers(map, { parcelsDir: "data/parcels", cellsUrl: "data/cells.pmtiles", tractsUrl: "data/tracts.geojson",
    regions });
  render(map, store.get());
  syncLevel(map, store);
  onFeatureHover(map, showMapTip);
  map.on("movestart", () => showMapTip(null)); // a pan or zoom under a still pointer leaves no stale tip
  onParcelClick(map, (p) => p.blk && openBlock(p.blk));
  // A cell zooms in two levels (two finer grids, or parcels), never past the first parcel zoom.
  onCellClick(map, (center) => map.easeTo({ center, zoom: Math.min(map.getZoom() + 2, PARCEL_ZOOM + 0.5) }));
});

// Free movement: the page follows the region the camera is in.
map?.on("moveend", () => {
  const { lng, lat } = map.getCenter();
  const [[w, s], [e, n]] = map.getBounds().toArray();
  store.set({ region: followRegion(store.get().region, [lng, lat], regions, [w, s, e, n]) });
});

// ---------- inputs ----------

createSearch($("#q"), $("#q-list"), data.searchEntries, (entry) => {
  if (entry.block) openBlock(entry.block, { focus: entry.addr });
  else showPlace(entry);
  bringUp($(".stage"));
}, { areas: data.areas });

createRegionSwitch($("#region"), { regions, store, onPick: (region) => goToRegion(region, { push: true }) });

// Tour stops are plain #block-key links: the browser adds the history entry and the hashchange
// handler below opens the block, so stepping, Back and a shared link all take one path.
const tour = $("#tour");
createTour(tour, { stopsFor: (id) => regions.get(id).tour?.stops ?? [], store, onStep: () => bringUp(tour) });

// The hash names a block, a region, or (empty) the default region.
window.addEventListener("hashchange", () => {
  const { block, region = regions.default } = parseHash(currentHash(), regions.ids);
  if (block) {
    if (block !== store.get().block) openBlock(block);
  } else if (region !== store.get().region) goToRegion(region);
  else closePanel();
});

// Escape closes the panel, except while the search field has it (it closes the suggestions).
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !panel.hidden && !e.target.closest?.(".search")) dismissPanel();
});

// Share links are #<block-key> or #<region>; older links used #b=<block-key>.
function currentHash() {
  return decodeURIComponent(location.hash.slice(1));
}

// The region switch (and a region hash): close the panel, follow the region, fly to its home. A
// switch press is a step Back undoes (`push`); a hash change is already in the history.
function goToRegion(region, { push = false } = {}) {
  const hash = hashFor({ region });
  if (push && location.hash !== hash) history.pushState(null, "", urlFor(hash));
  closePanel({ region });
  map?.fitBounds(regions.get(region).home, { padding: countyPadding(map),
    duration: matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : REGION_FLIGHT_MS });
}

// Opens a block once its ZIP file has loaded and frames it; a later call wins over one still
// loading. The page follows the block's region at once.
let opening = 0;
async function openBlock(key, { focus = null, animate = true } = {}) {
  const ticket = ++opening;
  const block = await data.block(key);
  if (!block || ticket !== opening) return;
  store.set({ block: block.key, focus, place: null, region: regions.get(block.rg).id });
  fitToBlock(block.key, { animate });
}

// Closes the panel, block or searched place, with any state in `also` in the same update;
// supersedes a block still loading.
function closePanel(also = {}) {
  opening++;
  store.set({ block: null, focus: null, place: null, ...also });
}

// The reader's own close (×, Escape). Focus that was in the panel goes to the head of the rail,
// where the tour's start link has just come back (the search field when there is no tour).
function dismissPanel() {
  const hadFocus = panel.contains(document.activeElement);
  closePanel();
  if (!hadFocus) return;
  const lead = tour.hidden ? null : tour.querySelector("a[href]:not([hidden])");
  (lead ?? $("#q")).focus();
}

// A searched address outside any block: close the open block and pin the address.
function showPlace(place) {
  opening++; // supersedes a block still loading
  store.set({ block: null, focus: null, place, region: regions.at([place.lon, place.lat]) ?? store.get().region });
  map?.flyTo({ center: [place.lon, place.lat], zoom: PLACE_ZOOM });
}

function showMapTip(f, point) {
  if (!f) {
    mapTip.hidden = true;
    return;
  }
  mapTip.replaceChildren(...tipContent(f, store.get().mode, regions));
  mapTip.hidden = false;
  // Kept inside the map: a tip past its edge widens the whole page on phones.
  const frame = mapTip.parentElement;
  const { x, y } = tipCorner(point, { width: mapTip.offsetWidth, height: mapTip.offsetHeight },
    { width: frame.clientWidth, height: frame.clientHeight });
  mapTip.style.transform = `translate(${x}px, ${y}px)`;
}

if (sharedBlock) openBlock(sharedBlock.key, { animate: false });
