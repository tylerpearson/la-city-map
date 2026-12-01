// Map legend, one row: the color modes (one button per ungrouped mode, one per group of modes:
// Tax break, Neighborhoods), the active scale with ticks at its swatch boundaries, and its gray. A
// second row appears only when it has something to say: the active group's modes, the
// property-kind filter where it applies, and the 3D height key. The scale, its words, the height
// key's cap and the Burned key follow the region in view (store.region). On a phone (app.css) a group's
// modes stay folded while its first mode shows, until its button is pressed, so the default
// legend keeps to two rows. The buttons are built once and
// only their pressed state and visibility change, so keyboard focus stays on the button just
// pressed.
import { MODES, NO_DATA, BURNED, legendScale, legendButtons, choiceLabel, kindApplies, isTractMode } from "./scales.js";
import { h } from "./dom.js";
import { changed } from "./state.js";

const KINDS = [[null, "All"], ["h", "Houses"], ["a", "Apartments"], ["c", "Commercial"]];
const HEIGHT_TICKS = [1, 5]; // $ per sq ft, plus the cap
const HEIGHT_PX = 22; // the cap's bar

const BUTTONS = legendButtons();
const GROUPED = BUTTONS.filter((b) => b.group);

export function createLegend(root, store, { regions }) {
  // Where each group's button opens: the mode last shown in it.
  const last = Object.fromEntries(GROUPED.map((b) => [b.group, b.modes[0]]));
  // Groups whose button has been pressed: their modes unfold.
  const pressed = new Set();
  const openGroup = (group) => {
    pressed.add(group);
    if (MODES[store.get().mode].group === group) draw(store.get());
    else store.set({ mode: last[group] });
  };
  const modes = seg("Map color", BUTTONS.map((b) => b.group
    ? [b.label, (s) => MODES[s.mode].group === b.group, () => openGroup(b.group)]
    : [b.label, (s) => s.mode === b.mode, () => store.set({ mode: b.mode })]));
  const subs = GROUPED.filter((b) => b.modes.length > 1).map((b) => ({
    group: b.group,
    first: b.modes[0],
    button: BUTTONS.indexOf(b),
    ...seg(b.label, b.modes.map((key) => [choiceLabel(key), (s) => s.mode === key, () => store.set({ mode: key })]), "sub"),
  }));
  const kinds = seg("Property type", KINDS.map(([key, label]) =>
    [label, (s) => s.kind === key, () => store.set({ kind: key })]), "sub");
  let height = h("div");
  let ramp = h("div");
  root.replaceChildren(...[modes.el, ramp, ...subs.map((sub) => sub.el), kinds.el, height]);
  const swap = (old, next) => {
    old.replaceWith(next);
    return next;
  };

  const draw = (state) => {
    const group = MODES[state.mode].group;
    if (group) last[group] = state.mode;
    modes.update(state);
    kinds.update(state);
    for (const sub of subs) {
      sub.update(state);
      sub.el.hidden = sub.group !== group;
      const folded = sub.group === group && !pressed.has(sub.group) && state.mode === sub.first;
      sub.el.classList.toggle("folded", folded);
      modes.el.children[sub.button].classList.toggle("folded", folded);
    }
    kinds.el.hidden = !kindApplies(state.mode, state.level);
    const region = regions.get(state.region);
    height = swap(height, region.tpsfCap ? heightKey(region.tpsfCap) : h("div", { hidden: true }));
    height.hidden = !state.cliffs || !region.tpsfCap;
    ramp = swap(ramp, scale(state.mode, state.level, region));
  };
  store.subscribe((state, prev) => changed(state, prev, "mode", "level", "kind", "cliffs", "region") && draw(state));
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
// which leave out what they can't color) and, in parcel modes of a region with burned lots, the
// Burned key. On the map it is titled only where it measures something other than its button
// says (Year tax set over grid cells, or estimated); the block row's key (block.js) is always
// titled, and shows Burned only on a block that has a burned lot.
export function scale(mode, level, region, {
  titled = legendScale(mode, level, region).label !== MODES[mode].label,
  burned = !isTractMode(mode) && region.burned > 0,
} = {}) {
  const { label, ticks, colors, noData } = legendScale(mode, level, region);
  const key = (color, text) => h("span", {}, h("i", { style: `background:${color}` }), text);
  const gray = noData || burned;
  return h("div", { class: gray ? "scale" : "scale no-gray", role: "img", "aria-label": `${label}: ${ticks.join(", ")}` },
    titled ? h("span", { class: "scale-title" }, label) : null,
    h("div", { class: "scale-ramp" }, colors.map((c) => h("i", { style: `background:${c}` }))),
    h("div", { class: "scale-ticks" }, ticks.map((t, i) =>
      h("span", { style: `left:${(100 * (i + 1)) / colors.length}%` }, t))),
    gray ? h("span", { class: "scale-gray" }, noData ? key(NO_DATA, noData) : null, burned ? key(BURNED, "Burned") : null) : null);
}

// Bars as tall as the map draws $1, $5 and the cap (everything above it stands at the cap).
function heightKey(cap) {
  const ticks = [...HEIGHT_TICKS.filter((v) => v < cap).map((v) => [v, `$${v}`]), [cap, `$${Math.floor(cap)}+`]];
  return h("div", { class: "height-key" },
    h("span", {}, "Height"),
    ticks.map(([v, label]) => h("span", { class: "height-tick" },
      h("i", { style: `height:${Math.max(2, Math.round((v / cap) * HEIGHT_PX))}px` }), label)));
}
