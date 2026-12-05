// The region switch in the rail's head: one button per region, named by its short label, pressed
// for the region in view (store.region). `onPick(id)` moves there (main.js). Hidden with one region.
import { h } from "./dom.js";
import { changed } from "./state.js";

export function createRegionSwitch(root, { regions, store, onPick }) {
  root.hidden = regions.list.length < 2;
  if (root.hidden) return;
  const buttons = regions.list.map((r) => [r.id, h("button", { onclick: () => onPick(r.id) }, r.label)]);
  root.append(...buttons.map(([, b]) => b));
  const draw = ({ region }) => buttons.forEach(([id, b]) => b.setAttribute("aria-pressed", String(id === region)));
  store.subscribe((state, prev) => changed(state, prev, "region") && draw(state));
  draw(store.get());
}
