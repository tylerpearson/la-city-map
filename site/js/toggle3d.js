// The 3D button: tilts the map so each parcel stands as tall as its tax per square foot, colored
// by its tax break. Shown only where there are parcels to raise: at parcel zoom, in a parcel mode.
import { h } from "./dom.js";
import { changed } from "./state.js";
import { isTractMode } from "./scales.js";

const MODE_3D = "gap"; // height is tax per sq ft, so color shows the break

export function create3dToggle(root, store) {
  const button = h("button", { class: "tool", "aria-pressed": "false", "aria-label": "3D: tax per sq ft",
    onclick: () => store.set(store.get().cliffs ? { cliffs: false } : { cliffs: true, mode: MODE_3D }) });
  button.textContent = "3D";
  root.append(button);
  const draw = (state) => {
    const available = state.level === "parcels" && !isTractMode(state.mode);
    button.hidden = !available;
    button.setAttribute("aria-pressed", String(state.cliffs && available));
  };
  store.subscribe((state, prev) => changed(state, prev, "cliffs", "mode", "level") && draw(state));
  draw(store.get());
}
