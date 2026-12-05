// The region switch in the rail's head: a select with one option per region, named by its short
// label, showing the region in view (store.region). `onPick(id)` moves there (main.js). One control
// at every width, however many regions. Hidden with one region.
import { h } from "./dom.js";
import { changed } from "./state.js";

export function createRegionSwitch(select, { regions, store, onPick }) {
  select.hidden = regions.list.length < 2;
  if (select.hidden) return;
  select.append(...regions.list.map((r) => h("option", { value: r.id }, r.label)));
  select.addEventListener("change", () => onPick(select.value));
  const draw = ({ region }) => { select.value = region; };
  store.subscribe((state, prev) => changed(state, prev, "region") && draw(state));
  draw(store.get());
}
