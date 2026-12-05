// "Places to start": a short tour of blocks worth opening first, one per region, from
// content/<id>/tour.json ({ stops: [{ block, line }] }), each stop's block given to it as a
// reference (blockref.js). A stop is a plain #<reference> link, so the browser keeps the history
// and main.js opens it like any shared link. The block panel names the
// stop's area (block.js), so the card doesn't. The card holds no state of its own: it shows the
// region in view's tour (store.region), a stop whenever the open block is one, however it was
// opened, and the start link otherwise.
import { h } from "./dom.js";
import { changed } from "./state.js";

// Where the open block sits in the tour: { index, stop, prev, next }, prev and next being the
// neighboring stops' block references (null at either end). Null when the block is not a stop.
export function tourStep(stops, ref) {
  const index = stops.findIndex((stop) => stop.block === ref);
  if (index < 0) return null;
  return { index, stop: stops[index], prev: stops[index - 1]?.block ?? null, next: stops[index + 1]?.block ?? null };
}

export const stepCount = (index, total) => `${index + 1} of ${total}`;

// Draws the card into `root` and keeps it in step with store.region and store.block.
// `stopsFor(regionId)` gives a region's stops. `onStep` runs when the reader follows one of the
// card's links. `root` is hidden while the region has no stops.
export function createTour(root, { stopsFor, store, onStep }) {
  const link = (attrs, text) =>
    h("a", { ...attrs, onclick: (e) => e.currentTarget.hasAttribute("href") && onStep() }, text);
  const start = link({ class: "tour-start" }, "Places to start");
  const place = h("span", { class: "tour-place" }, "Places to start");
  const count = h("span", { class: "tour-count" });
  const prev = link({ class: "tour-step back", role: "link", "aria-label": "Previous place" });
  const next = link({ class: "tour-step", role: "link", "aria-label": "Next place" });
  const line = h("p", { class: "tour-line" });
  const stop = h("div", { class: "tour-stop", "aria-live": "polite" },
    h("div", { class: "tour-bar" }, place, count, prev, next), line);
  root.append(start, stop);

  // A step link with no href is the disabled end of the tour.
  const aim = (a, key) => {
    if (key) a.setAttribute("href", `#${key}`);
    else a.removeAttribute("href");
    a.setAttribute("aria-disabled", String(!key));
  };
  const live = (a) => a.hasAttribute("href") && !a.closest("[hidden]");

  const draw = ({ block, region }) => {
    const stops = stopsFor(region);
    root.hidden = !stops.length;
    if (!stops.length) return;
    start.setAttribute("href", `#${stops[0].block}`);
    const step = tourStep(stops, block);
    const held = root.contains(document.activeElement) ? document.activeElement : null;
    start.hidden = !!step;
    stop.hidden = !step;
    if (step) {
      count.textContent = stepCount(step.index, stops.length);
      line.textContent = step.stop.line;
      aim(prev, step.prev);
      aim(next, step.next);
    }
    // Keyboard focus stays in the card when the link it was on goes away.
    if (held) [held, next, prev, start].find(live)?.focus();
  };
  store.subscribe((state, was) => changed(state, was, "block", "region") && draw(state));
  draw(store.get());
}
