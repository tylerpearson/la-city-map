// Time-lapse control: scrub or play base years 1975 → today. Parcels appear in the year
// their value was last reset; the counter tracks houses still on an assessment that old.
import { h } from "./dom.js";
import { count } from "./format.js";
import { changed } from "./state.js";

const FIRST = 1975;
const STEP_MS = 160;

export function createTimelapse(root, { meta, store }) {
  const last = meta.rollYear;
  const byYear = Object.entries(meta.housesByYear).map(([y, n]) => [Number(y), n]);
  const upTo = (year) => byYear.reduce((sum, [y, n]) => (y <= year ? sum + n : sum), 0);
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let timer = null;

  const play = h("button", { class: "tl-play", "aria-label": "Play time-lapse" }, "▶");
  const slider = h("input", { type: "range", min: FIRST, max: last, step: 1, value: FIRST,
    "aria-label": "Base year" });
  const year = h("strong", { class: "tl-year-now" });
  const counter = h("span", { class: "tl-count" });
  const close = h("button", { class: "close", "aria-label": "Close time-lapse" }, "×");
  const panel = h("div", { class: "tl-panel", hidden: true }, play, slider, h("div", { class: "tl-read" }, year, counter), close);
  const open = h("button", { class: "tl-open" }, "Time-lapse");
  root.append(open, panel);

  const stop = () => {
    clearInterval(timer);
    timer = null;
    play.textContent = "▶";
    play.setAttribute("aria-label", "Play time-lapse");
  };
  const start = () => {
    if (Number(slider.value) >= last) store.set({ year: FIRST });
    play.textContent = "❚❚";
    play.setAttribute("aria-label", "Pause time-lapse");
    timer = setInterval(() => {
      const next = store.get().year + 1;
      if (next > last) return stop();
      store.set({ year: next });
    }, reduceMotion ? STEP_MS * 4 : STEP_MS);
  };

  open.addEventListener("click", () => store.set({ year: FIRST }));
  close.addEventListener("click", () => {
    stop();
    store.set({ year: null });
  });
  play.addEventListener("click", () => (timer ? stop() : start()));
  slider.addEventListener("input", () => {
    stop();
    store.set({ year: Number(slider.value) });
  });

  store.subscribe((state, prev) => {
    if (!changed(state, prev, "year")) return;
    const on = state.year != null;
    panel.hidden = !on;
    open.hidden = on;
    if (!on) return stop();
    slider.value = state.year;
    year.textContent = state.year <= FIRST ? "1975" : String(state.year);
    counter.textContent = `${count(upTo(state.year))} houses still taxed on a ${state.year <= FIRST ? "1975" : state.year}-or-earlier value`;
  });
}
