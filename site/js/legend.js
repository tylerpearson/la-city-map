// Map legend: color modes grouped (parcels / neighborhoods), the active scale with its gray
// swatches, the 3D height key, and the property-type filter.
import { MODES, RAMP, NO_DATA, NOT_HOUSE } from "./scales.js";
import { h } from "./dom.js";
import { changed } from "./state.js";

const KINDS = [[null, "All"], ["h", "Houses"], ["a", "Apartments"], ["c", "Commercial"]];
const HEIGHT_TICKS = [1, 5]; // $ per sq ft, plus the cap
const HEIGHT_PX = 22; // the cap's bar

export function createLegend(root, store, { tpsfCap }) {
  const groups = Object.groupBy(Object.entries(MODES), ([, m]) => m.group);
  const draw = (state) => {
    const m = MODES[state.mode];
    const parcels = m.source === "parcels";
    const grays = [...(m.housesOnly ? [[NOT_HOUSE, "Not a house"]] : []), [NO_DATA, m.noData]];
    root.replaceChildren(...[
      ...Object.entries(groups).map(([group, entries]) =>
        h("div", { class: "seg", role: "group", "aria-label": group },
          entries.map(([key, mode]) => h("button", {
            "aria-pressed": String(key === state.mode),
            onclick: () => store.set({ mode: key }),
          }, mode.label)))),
      h("div", { class: "scale" },
        RAMP.map((c, i) => h("div", {}, h("i", { style: `background:${c}` }), h("span", {}, m.ticks[i])))),
      h("div", { class: "scale-note" },
        grays.map(([c, label]) => h("span", {}, h("i", { style: `background:${c}` }), label))),
      state.cliffs && parcels && tpsfCap ? heightKey(tpsfCap) : null,
      parcels
        ? h("div", { class: "seg kinds", role: "group", "aria-label": "Property type" },
          KINDS.map(([key, label]) => h("button", {
            "aria-pressed": String(state.kind === key),
            onclick: () => store.set({ kind: key }),
          }, label)))
        : null,
    ].filter(Boolean));
  };
  store.subscribe((state, prev) => changed(state, prev, "mode", "kind", "cliffs") && draw(state));
  draw(store.get());
}

// Bars as tall as the map draws $1, $5 and the cap (everything above it stands at the cap).
function heightKey(cap) {
  const ticks = [...HEIGHT_TICKS.filter((v) => v < cap).map((v) => [v, `$${v}`]), [cap, `$${Math.floor(cap)}+`]];
  return h("div", { class: "height-key" },
    h("span", {}, "Height"),
    ticks.map(([v, label]) => h("span", { class: "height-tick" },
      h("i", { style: `height:${Math.max(2, Math.round((v / cap) * HEIGHT_PX))}px` }), label)));
}
