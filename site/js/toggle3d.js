// The 3D button: tilts the map so each parcel stands as tall as its tax per square foot.
// Parcel modes only; neighborhood (tract) modes have nothing to raise.
import { h } from "./dom.js";
import { changed } from "./state.js";
import { MODES } from "./scales.js";

export function create3dToggle(root, store) {
  const button = h("button", { class: "tool", "aria-pressed": "false", "aria-label": "3D: tax per sq ft",
    onclick: () => store.set({ cliffs: !store.get().cliffs }) });
  root.append(button);
  const draw = (state) => {
    const parcels = MODES[state.mode].source === "parcels";
    const on = state.cliffs && parcels;
    button.hidden = !parcels;
    button.setAttribute("aria-pressed", String(on));
    button.textContent = on ? "3D: tax per sq ft" : "3D";
  };
  store.subscribe((state, prev) => changed(state, prev, "cliffs", "mode") && draw(state));
  draw(store.get());
}
