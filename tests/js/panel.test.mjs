import { test } from "node:test";
import assert from "node:assert/strict";
import "./fake_dom.mjs";
import { createPanel } from "../../site/js/panel.js";
import { createStore } from "../../site/js/state.js";
import { regions } from "./region_fixture.mjs";

const classes = () => {
  const on = new Set();
  return { toggle: (c, force) => (force ? on.add(c) : on.delete(c)), remove: (c) => on.delete(c), contains: (c) => on.has(c) };
};

function setup(blockFor) {
  const el = document.createElement("section");
  el.hidden = true;
  el.dataset = {};
  el.classList = classes();
  const page = { classList: classes() };
  const store = createStore({ mode: "gap", level: "parcels", block: null, focus: null, place: null, region: "la" });
  const panel = createPanel(el, { page, blockFor, regions, store, onClose() {} });
  return { el, page, store, panel };
}

const place = { addr: "1 Elm St", lon: -118.3, lat: 34.05, kind: "a", tax: 9035, tv: 765000, by: 2021 };

test("a searched parcel shows at once", () => {
  const { el, page, store } = setup(async () => null);
  store.set({ place });
  assert.equal(el.hidden, false);
  assert.ok(page.classList.contains("block-open"));
  assert.match(el.textContent, /1 Elm St/);
});

// main.js frames a region flight right after a close: the panel must be gone by then, or its
// height pads the flight.
test("closing hides the panel before anything loads, and a block still loading never shows", async () => {
  let release;
  const { el, page, store, panel } = setup(() => new Promise((resolve) => { release = resolve; }));
  store.set({ place });
  store.set({ place: null, block: "a-st-100-even-90001" }); // a block opens and starts loading
  store.set({ block: null, region: "sd" }); // the region switch closes it
  assert.equal(el.hidden, true);
  assert.equal(page.classList.contains("block-open"), false);
  release({ key: "a-st-100-even-90001", rg: "la", houses: [] });
  await panel.drawn();
  await new Promise((resolve) => setTimeout(resolve));
  assert.equal(el.hidden, true);
});
