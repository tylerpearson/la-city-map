// Map legend, one row: the color modes (the three parcel modes plus Neighborhoods), the active
// scale with ticks at its swatch boundaries, and its gray. A second row appears only when it
// has something to say: the four neighborhood modes while one is on, the property-kind filter
// where it applies, and the 3D height key. The buttons are built once and only their pressed
// state and visibility change, so keyboard focus stays on the button just pressed.
import { MODES, NO_DATA, legendScale, isTractMode, kindApplies } from "./scales.js";
import { h } from "./dom.js";
import { changed } from "./state.js";

const KINDS = [[null, "All"], ["h", "Houses"], ["a", "Apartments"], ["c", "Commercial"]];
const HEIGHT_TICKS = [1, 5]; // $ per sq ft, plus the cap
const HEIGHT_PX = 22; // the cap's bar

const entries = Object.entries(MODES);
const PARCEL_MODES = entries.filter(([key]) => !isTractMode(key));
const TRACT_MODES = entries.filter(([key]) => isTractMode(key));

export function createLegend(root, store, { tpsfCap }) {
  let tractMode = TRACT_MODES[0][0]; // where Neighborhoods opens: the last one shown
  const modes = seg("Map color", [
    ...PARCEL_MODES.map(([key, m]) => [m.label, (s) => s.mode === key, () => store.set({ mode: key })]),
    ["Neighborhoods", (s) => isTractMode(s.mode), () => store.set({ mode: tractMode })],
  ]);
  const tracts = seg("Neighborhood measure", TRACT_MODES.map(([key, m]) =>
    [m.label, (s) => s.mode === key, () => store.set({ mode: key })]), "sub");
  const kinds = seg("Property type", KINDS.map(([key, label]) =>
    [label, (s) => s.kind === key, () => store.set({ kind: key })]), "sub");
  const height = tpsfCap ? heightKey(tpsfCap) : null;
  let ramp = h("div");
  root.replaceChildren(...[modes.el, ramp, tracts.el, kinds.el, height].filter(Boolean));

  const draw = (state) => {
    const onTracts = isTractMode(state.mode);
    if (onTracts) tractMode = state.mode;
    modes.update(state);
    tracts.update(state);
    kinds.update(state);
    tracts.el.hidden = !onTracts;
    kinds.el.hidden = !kindApplies(state.mode, state.level);
    if (height) height.hidden = !state.cliffs;
    const next = scale(state.mode, state.level);
    ramp.replaceWith(next);
    ramp = next;
  };
  store.subscribe((state, prev) => changed(state, prev, "mode", "level", "kind", "cliffs") && draw(state));
  draw(store.get());
}

// A segmented control from [label, isPressed(state), onclick] triples; `update` sets each
// button's pressed state.
function seg(name, buttons, variant) {
  const made = buttons.map(([label, , onclick]) => h("button", { onclick }, label));
  return {
    el: h("div", { class: variant ? `seg ${variant}` : "seg", role: "group", "aria-label": name }, made),
    update: (state) => made.forEach((b, i) => b.setAttribute("aria-pressed", String(buttons[i][1](state)))),
  };
}

// The ramp with a tick at each boundary between swatches, then the gray (none over grid cells,
// which leave out what they can't color). On the map it is titled only where it measures
// something other than its button says (Year tax set over grid cells); the block row's key
// (block.js) is always titled.
export function scale(mode, level, { titled = legendScale(mode, level).label !== MODES[mode].label } = {}) {
  const { label, ticks, colors, noData } = legendScale(mode, level);
  return h("div", { class: "scale", role: "img", "aria-label": `${label}: ${ticks.join(", ")}` },
    titled ? h("span", { class: "scale-title" }, label) : null,
    h("div", { class: "scale-ramp" }, colors.map((c) => h("i", { style: `background:${c}` }))),
    h("div", { class: "scale-ticks" }, ticks.map((t, i) =>
      h("span", { style: `left:${(100 * (i + 1)) / colors.length}%` }, t))),
    h("span", { class: "scale-gray" }, noData ? [h("i", { style: `background:${NO_DATA}` }), noData] : []));
}

// Bars as tall as the map draws $1, $5 and the cap (everything above it stands at the cap).
function heightKey(cap) {
  const ticks = [...HEIGHT_TICKS.filter((v) => v < cap).map((v) => [v, `$${v}`]), [cap, `$${Math.floor(cap)}+`]];
  return h("div", { class: "height-key" },
    h("span", {}, "Height"),
    ticks.map(([v, label]) => h("span", { class: "height-tick" },
      h("i", { style: `height:${Math.max(2, Math.round((v / cap) * HEIGHT_PX))}px` }), label)));
}
