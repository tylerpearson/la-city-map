// Wires data, the shared store and the views together. Views read state; only handlers here
// and inside views call store.set.
import { loadData } from "./data.js";
import { createStore, changed } from "./state.js";
import { DEFAULT_MODE, reconcile } from "./scales.js";
import { createMap, addLayers, render, syncLevel, onFeatureHover, onParcelClick, onCellClick, fitBlock, setCliffs,
  regionAt, PARCEL_ZOOM, STEERED } from "./map.js";
import { createPanel } from "./panel.js";
import { createLegend } from "./legend.js";
import { createRail } from "./rail.js";
import { create3dToggle } from "./toggle3d.js";
import { createSearch } from "./search.js";
import { createTour } from "./tour.js";
import { createRegionSwitch } from "./regionswitch.js";
import { followRegion } from "./regions.js";
import { blockRef } from "./blockref.js";
import { parseHash, hashFor, urlStep } from "./hash.js";
import { tipContent } from "./maptip.js";
import { tipCorner, coverOf } from "./place.js";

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
const opened = parseHash(location.hash, regions.ids);
const sharedBlock = await data.block(opened.block);
const sharedCenter = sharedBlock && await blockCenter(sharedBlock.ref);
const startRegion = sharedBlock ? regions.get(sharedBlock.rg).id : opened.region ?? regions.default;

const store = createStore({ mode: DEFAULT_MODE, level: "cells", block: null, focus: null, place: null,
  range: null, pinned: null, kind: null, cliffs: false, region: startRegion }, reconcile);

// The rail renders first and on its own: a map that fails (no WebGL, a bad style) leaves it whole.
createRail($("#rail-body"), { regions, store });
const blockPanel = createPanel(panel, { page: document.body, blockFor: data.block, regions, store, onClose: dismissPanel });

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

store.subscribe((state, prev) => {
  if (map) render(map, state);
  if (map && changed(state, prev, "cliffs")) {
    blockCenter(state.block).then((center) => {
      if (store.get().cliffs === state.cliffs) setCliffs(map, state.cliffs, { center, covered: mapCover(map) });
    });
  }
  syncUrl(state, prev);
});

// An empty hash drops the "#" from the URL.
const urlFor = (hash) => hash || location.pathname + location.search;

// Replaces the URL with the one that names what the page shows, as when a hash names no block.
function matchUrl() {
  const hash = hashFor(store.get(), regions.default);
  if (location.hash !== hash) history.replaceState(null, "", urlFor(hash));
}

// A shared link to a block this build doesn't have shows the region; the URL says so too.
if (opened.block && !sharedBlock) matchUrl();

// Closing a block is a step of its own, so Back reopens the block instead of landing on an entry
// that looks the same as the one before it. A region the camera follows replaces the entry; the
// switch pushes its own (goToRegion).
function syncUrl(state, prev) {
  const step = urlStep(state, prev, location.hash, regions.default);
  if (step) history[step.push ? "pushState" : "replaceState"](null, "", urlFor(step.hash));
}

// Frames the open block once the panel is up, so the fit clears the part of the map it covers.
async function fitToBlock(ref, { animate }) {
  const [coords] = await Promise.all([data.blockPoints(ref), blockPanel.drawn()]);
  if (map && coords.length && store.get().block === ref) {
    fitBlock(map, coords, mapCover(map), store.get().cliffs, { animate });
  }
}

// Pixels along the map's top and bottom edges that overlays cover: the legend (at the top on
// desktop, the bottom on phones) and the block panel (over the bottom on desktop, above the
// map on phones).
function mapCover(map) {
  // The panel's rect is all zero on phones (display: contents).
  const rects = [$("#legend"), panel].map((el) => (el.hidden ? null : el.getBoundingClientRect()));
  return coverOf(map.getContainer().getBoundingClientRect(), rects);
}

async function blockCenter(ref) {
  const coords = await data.blockPoints(ref);
  if (!coords.length) return null;
  const mid = (i) => coords.reduce((sum, c) => sum + c[i], 0) / coords.length;
  return [mid(0), mid(1)];
}

// ---------- map events ----------

map?.on("load", () => {
  addLayers(map, { ...data.tiles, tractsUrl: "data/tracts.geojson", regions });
  render(map, store.get());
  syncLevel(map, store);
  onFeatureHover(map, showMapTip);
  map.on("movestart", () => showMapTip(null)); // a pan or zoom under a still pointer leaves no stale tip
  onParcelClick(map, (p) => p.blk && openBlock(blockRef(regions.get(p.rg).id, p.blk)));
  // A cell zooms in two levels (two finer grids, or parcels), never past the first parcel zoom.
  onCellClick(map, (center) => map.easeTo({ center, zoom: Math.min(map.getZoom() + 2, PARCEL_ZOOM + 0.5) }));
});

// Free movement: the page follows the region the camera is in, from the data drawn at the center
// when there is some. The page's own flights (STEERED) already set their region, and one cut
// short by the next would follow wherever it stopped; a resize in mid-flight would follow
// wherever the flight had got to.
map?.on("moveend", ({ steered }) => {
  if (steered || map.isEasing()) return;
  const center = map.getCenter();
  const [[w, s], [e, n]] = map.getBounds().toArray();
  const here = regionAt(map, map.project(center));
  store.set({ region: followRegion(store.get().region, [center.lng, center.lat], regions, [w, s, e, n], here) });
});

// ---------- inputs ----------

// The field keeps a picked address while the panel shows what the pick opened, and empties once
// it shows anything else.
// A pick opens in the region its entry names: county boxes overlap, so its point can't tell.
let searched = null; // the block reference or place the last pick opened
const search = createSearch($("#q"), $("#q-list"), data.searchEntries, (entry) => {
  const ref = entry.block && entry.rg ? blockRef(entry.rg, entry.block) : null;
  searched = ref ?? entry;
  if (ref) openBlock(ref, { focus: entry.addr });
  else showPlace(entry);
  bringUp($(".stage"));
}, { names: data.names });
store.subscribe((state, prev) => {
  if (searched && changed(state, prev, "block", "place") && (state.block ?? state.place) !== searched) {
    searched = null;
    search.clear();
  }
});

createRegionSwitch($("#region"), { regions, store, onPick: (region) => goToRegion(region, { push: true }) });

// Tour stops are plain #<region>/<block-key> links: the browser adds the history entry and the
// hashchange handler below opens the block, so stepping, Back and a shared link all take one path.
// A region's tour.json names its stops by key alone.
const tour = $("#tour");
const stops = new Map(regions.list.map((r) =>
  [r.id, (r.tour?.stops ?? []).map((stop) => ({ ...stop, block: blockRef(r.id, stop.block) }))]));
createTour(tour, { stopsFor: (id) => stops.get(id) ?? [], store, onStep: () => bringUp(tour) });

// The hash names a block, a region, or (empty) the default region.
window.addEventListener("hashchange", () => {
  const { block, region = regions.default } = parseHash(location.hash, regions.ids);
  if (block) {
    if (block !== store.get().block) openBlock(block);
  } else if (region !== store.get().region) goToRegion(region);
  else closePanel();
});

// Escape closes the panel, except while the search field has it (it closes the suggestions).
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !panel.hidden && !e.target.closest?.(".search")) dismissPanel();
});

// The region switch (and a region hash): close the panel, follow the region, fly to its home. A
// switch press is a step Back undoes (`push`); a hash change is already in the history. The
// flight is framed once the panel is gone, so neither the padding nor the map's size counts it.
async function goToRegion(region, { push = false } = {}) {
  const hash = hashFor({ region }, regions.default);
  if (push && location.hash !== hash) history.pushState(null, "", urlFor(hash));
  closePanel({ region });
  await blockPanel.drawn();
  if (!map || store.get().region !== region) return; // another pick since
  map.resize(STEERED); // on phones the map just grew back, before its resize observer ran
  map.fitBounds(regions.get(region).home, { padding: countyPadding(map),
    duration: matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : REGION_FLIGHT_MS }, STEERED);
}

// Opens a block (a blockref.js reference) once its ZIP file has loaded and frames it; a later call
// wins over one still loading. The page follows the block's region at once.
let opening = 0;
async function openBlock(ref, { focus = null, animate = true } = {}) {
  const ticket = ++opening;
  const block = await data.block(ref);
  if (ticket !== opening) return;
  if (!block) return matchUrl(); // a hash that names no block
  store.set({ block: block.ref, focus, place: null, region: regions.get(block.rg).id });
  fitToBlock(block.ref, { animate });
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

// A searched address outside any block: close the open block and pin the address, in its region.
function showPlace(place) {
  opening++; // supersedes a block still loading
  store.set({ block: null, focus: null, place, region: regions.byId(place.rg)?.id ?? store.get().region });
  map?.flyTo({ center: [place.lon, place.lat], zoom: PLACE_ZOOM }, STEERED);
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

if (sharedBlock) openBlock(sharedBlock.ref, { animate: false });
