// Map legend: color modes grouped (parcels / neighborhoods), the active scale, and the
// property-type filter.
import { MODES, RAMP, NO_DATA } from "./scales.js";
import { h } from "./dom.js";
import { changed } from "./state.js";

const KINDS = [[null, "All"], ["h", "Houses"], ["a", "Apartments"], ["c", "Commercial"]];

export function createLegend(root, store) {
  const draw = (state) => {
    const groups = Object.groupBy(Object.entries(MODES), ([, m]) => m.group);
    const active = state.year != null ? "year" : state.mode;
    const m = MODES[active];
    root.replaceChildren(...[
      ...Object.entries(groups).map(([group, entries]) =>
        h("div", { class: "seg", role: "tablist", "aria-label": group },
          entries.map(([key, mode]) => h("button", {
            role: "tab", "aria-selected": String(key === active),
            onclick: () => store.set({ mode: key, year: null }),
          }, mode.label)))),
      h("div", { class: "scale" },
        RAMP.map((c, i) => h("div", {}, h("i", { style: `background:${c}` }), h("span", {}, m.ticks[i])))),
      h("div", { class: "scale-note" }, h("i", { style: `background:${NO_DATA}` }), m.noData),
      m.source === "parcels"
        ? h("div", { class: "seg kinds", role: "tablist", "aria-label": "Property type" },
          KINDS.map(([key, label]) => h("button", {
            role: "tab", "aria-selected": String(state.kind === key),
            onclick: () => store.set({ kind: key }),
          }, label)))
        : null,
    ].filter(Boolean));
  };
  store.subscribe((state, prev) => changed(state, prev, "mode", "year", "kind") && draw(state));
  draw(store.get());
}
